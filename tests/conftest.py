from __future__ import annotations

from collections.abc import Callable, Iterator
import ctypes
import fcntl
import os
import time

import pytest

from truenas_pyipmi.constants import IPMI_RESPONSE_RECV_TYPE, IPMICTL_RECEIVE_MSG_TRUNC, IPMICTL_SEND_COMMAND
from truenas_pyipmi.transport import IpmiRecv, IpmiReq, IpmiSystemInterfaceAddr


class FakeBmc:
    """Takes the place of the ioctls of /dev/ipmi0. A byte in the pipe makes `fd` readable for each queued message."""

    def __init__(self) -> None:
        self.fd, self.write_fd = os.pipe()
        self.replies: dict[tuple[int, int, bytes], bytes] = {}
        # The BMC does not reply when this returns `None`.
        self.handler: Callable[[int, int, bytes], bytes | None] | None = None
        self.requests: list[tuple[int, int, bytes]] = []
        self.addresses: list[tuple[int, int, int]] = []
        self.queue: list[tuple[int, int, bytes]] = []

    def add_message(self, recv_type: int, msgid: int, data: bytes) -> None:
        self.queue.append((recv_type, msgid, data))
        os.write(self.write_fd, b"\0")

    def ioctl(self, fd: int, number: int, argument: IpmiReq | IpmiRecv) -> int:
        assert fd == self.fd
        if number == IPMICTL_SEND_COMMAND:
            assert isinstance(argument, IpmiReq)
            address = IpmiSystemInterfaceAddr.from_address(argument.addr)
            self.addresses.append((address.addr_type, address.channel, address.lun))
            message = argument.msg
            data = ctypes.string_at(message.data, message.data_len) if message.data_len else b""
            self.requests.append((message.netfn, message.cmd, data))
            reply = self.replies.get(self.requests[-1])
            if reply is None and self.handler:
                reply = self.handler(*self.requests[-1])
            if reply is not None:
                self.add_message(IPMI_RESPONSE_RECV_TYPE, argument.msgid, reply)
        else:
            assert number == IPMICTL_RECEIVE_MSG_TRUNC
            assert isinstance(argument, IpmiRecv)
            os.read(self.fd, 1)
            argument.recv_type, argument.msgid, data = self.queue.pop(0)
            assert len(data) <= argument.msg.data_len
            ctypes.memmove(argument.msg.data, data, len(data))
            argument.msg.data_len = len(data)
        return 0


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """A clock that moves only when the library or a fake BMC sleeps."""
    now = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))


@pytest.fixture
def bmc(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeBmc]:
    fake = FakeBmc()
    monkeypatch.setattr(fcntl, "ioctl", fake.ioctl)
    yield fake
    os.close(fake.fd)
    os.close(fake.write_fd)
