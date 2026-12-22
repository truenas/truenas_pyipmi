from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import fcntl
import math
import os
import select
import time

from truenas_pyipmi.constants import (
    IPMI_BMC_CHANNEL,
    IPMI_MAX_MSG_LENGTH,
    IPMI_RESPONSE_RECV_TYPE,
    IPMI_SYSTEM_INTERFACE_ADDR_TYPE,
    IPMICTL_RECEIVE_MSG_TRUNC,
    IPMICTL_SEND_COMMAND,
)
from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError

__all__ = (
    "IpmiAddr",
    "IpmiMsg",
    "IpmiRecv",
    "IpmiReq",
    "IpmiSystemInterfaceAddr",
    "open_bmc",
    "receive_message",
    "send_command",
)


class IpmiAddr(ctypes.Structure):
    """struct ipmi_addr from include/uapi/linux/ipmi.h."""

    _fields_ = (
        ("addr_type", ctypes.c_int),
        ("channel", ctypes.c_short),
        ("data", ctypes.c_char * 32),
    )


class IpmiSystemInterfaceAddr(ctypes.Structure):
    """struct ipmi_system_interface_addr from include/uapi/linux/ipmi.h."""

    _fields_ = (
        ("addr_type", ctypes.c_int),
        ("channel", ctypes.c_short),
        ("lun", ctypes.c_ubyte),
    )


class IpmiMsg(ctypes.Structure):
    """struct ipmi_msg from include/uapi/linux/ipmi.h."""

    _fields_ = (
        ("netfn", ctypes.c_ubyte),
        ("cmd", ctypes.c_ubyte),
        ("data_len", ctypes.c_ushort),
        ("data", ctypes.c_void_p),
    )


class IpmiReq(ctypes.Structure):
    """struct ipmi_req from include/uapi/linux/ipmi.h."""

    _fields_ = (
        ("addr", ctypes.c_void_p),
        ("addr_len", ctypes.c_uint),
        ("msgid", ctypes.c_long),
        ("msg", IpmiMsg),
    )


class IpmiRecv(ctypes.Structure):
    """struct ipmi_recv from include/uapi/linux/ipmi.h."""

    _fields_ = (
        ("recv_type", ctypes.c_int),
        ("addr", ctypes.c_void_p),
        ("addr_len", ctypes.c_uint),
        ("msgid", ctypes.c_long),
        ("msg", IpmiMsg),
    )


@contextmanager
def open_bmc(path: str = "/dev/ipmi0") -> Iterator[int]:
    """Open the device of the local BMC and give its file descriptor."""
    fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    try:
        yield fd
    finally:
        os.close(fd)


def send_command(fd: int, netfn: int, command: int, data: bytes = b"", *, timeout: float = 10.0) -> bytes:
    """Send a request to the BMC and return the data that follows the completion code of the reply.

    Two threads must not use the same `fd` at the same time. Raise `CompletionError` when the BMC refuses the
    request and `BmcTimeoutError` when no reply arrives in `timeout` seconds.
    """
    # A new number for each request identifies the late reply to a request that timed out.
    msgid = time.monotonic_ns()
    address = IpmiSystemInterfaceAddr(addr_type=IPMI_SYSTEM_INTERFACE_ADDR_TYPE, channel=IPMI_BMC_CHANNEL)
    payload = ctypes.create_string_buffer(data, max(len(data), 1))
    message = IpmiMsg(netfn=netfn, cmd=command, data_len=len(data), data=ctypes.addressof(payload))
    request = IpmiReq(
        addr=ctypes.addressof(address),
        addr_len=ctypes.sizeof(address),
        msgid=msgid,
        msg=message,
    )
    deadline = time.monotonic() + timeout
    fcntl.ioctl(fd, IPMICTL_SEND_COMMAND, request)

    poller = select.poll()
    poller.register(fd, select.POLLIN)
    while (remaining := deadline - time.monotonic()) > 0:
        if not poller.poll(math.ceil(remaining * 1000)):
            continue
        received_id, reply = receive_message(fd)
        if received_id != msgid:
            continue
        if not reply:
            raise ReplyError(f"The BMC sent an empty reply to command {command:#04x} of netfn {netfn:#04x}")
        if reply[0] != 0:
            raise CompletionError(netfn, command, reply[0])
        return reply[1:]
    request_text = f"command {command:#04x} of netfn {netfn:#04x}"
    raise BmcTimeoutError(f"The BMC did not reply to {request_text} in {timeout:.1f} seconds")


def receive_message(fd: int) -> tuple[int | None, bytes]:
    """Take one message from the queue of `fd` and return its number and its data.

    The number is `None` when the message is not a reply to a request.
    """
    address = IpmiAddr()
    buffer = ctypes.create_string_buffer(IPMI_MAX_MSG_LENGTH)
    received = IpmiRecv(
        addr=ctypes.addressof(address),
        addr_len=ctypes.sizeof(address),
        msg=IpmiMsg(data_len=len(buffer), data=ctypes.addressof(buffer)),
    )
    fcntl.ioctl(fd, IPMICTL_RECEIVE_MSG_TRUNC, received)
    msgid = received.msgid if received.recv_type == IPMI_RESPONSE_RECV_TYPE else None
    return msgid, buffer.raw[: received.msg.data_len]
