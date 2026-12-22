from __future__ import annotations

from collections.abc import Sequence
from contextlib import suppress
import time

from truenas_pyipmi.constants import (
    CC_INVALID_DATA,
    CC_UNSPECIFIED,
    CMD_GET_LAN_PARAMETER,
    CMD_SET_LAN_PARAMETER,
    NETFN_TRANSPORT,
)
from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.transport import send_command

__all__ = (
    "ARP_CONTROL",
    "AUTH_TYPE_ENABLES",
    "BACKUP_GATEWAY",
    "BACKUP_GATEWAY_MAC",
    "DEFAULT_GATEWAY",
    "DEFAULT_GATEWAY_MAC",
    "IP_ADDRESS",
    "IP_SOURCE",
    "MAC_ADDRESS",
    "PROGRESS",
    "SET_COMMIT",
    "SET_COMPLETE",
    "SET_IN_PROGRESS",
    "STATIC_SOURCE",
    "STORE_TIMEOUT",
    "SUBNET_MASK",
    "VLAN_ID",
    "VLAN_PRIORITY",
    "has_value",
    "read_parameter",
    "set_progress",
    "store_parameters",
    "wait_for_network",
    "wait_for_value",
    "write_parameter",
    "write_until_accepted",
)

# IPMI 2.0 table 23-4. PROGRESS is a parameter with one of the three values below it.
PROGRESS = 0
SET_COMPLETE = 0
SET_IN_PROGRESS = 1
SET_COMMIT = 2
AUTH_TYPE_ENABLES = 2
IP_ADDRESS = 3
IP_SOURCE = 4
MAC_ADDRESS = 5
SUBNET_MASK = 6
ARP_CONTROL = 10
DEFAULT_GATEWAY = 12
DEFAULT_GATEWAY_MAC = 13
BACKUP_GATEWAY = 14
BACKUP_GATEWAY_MAC = 15
VLAN_ID = 20
VLAN_PRIORITY = 21
STATIC_SOURCE = 1

STORE_TIMEOUT = 40.0


def read_parameter(fd: int, channel: int, parameter: int, length: int) -> bytes:
    """Return the first `length` bytes of a LAN parameter."""
    reply = send_command(fd, NETFN_TRANSPORT, CMD_GET_LAN_PARAMETER, bytes([channel, parameter, 0, 0]))
    # The first byte is the revision of the parameter.
    if len(reply) < length + 1:
        raise ReplyError(f"The reply for LAN parameter {parameter} has only {len(reply)} bytes")
    return reply[1 : length + 1]


def write_parameter(fd: int, channel: int, parameter: int, data: bytes) -> None:
    """Write a LAN parameter without a check of the result."""
    set_progress(fd, channel, SET_IN_PROGRESS)
    try:
        send_command(fd, NETFN_TRANSPORT, CMD_SET_LAN_PARAMETER, bytes([channel, parameter]) + data)
    finally:
        set_progress(fd, channel, SET_COMMIT)
        set_progress(fd, channel, SET_COMPLETE)


def set_progress(fd: int, channel: int, state: int) -> None:
    # The state only informs other programs, and a BMC can refuse it.
    with suppress(CompletionError):
        send_command(fd, NETFN_TRANSPORT, CMD_SET_LAN_PARAMETER, bytes([channel, PROGRESS, state]))


def store_parameters(fd: int, channel: int, values: Sequence[tuple[int, bytes]]) -> None:
    """Write LAN parameters and return when the BMC gives all the new values back.

    Write nothing when the BMC already has all the values, because a write can restart its network.
    Raise `BmcTimeoutError` when it still gives a different value after `STORE_TIMEOUT` seconds.
    """
    if all(has_value(fd, channel, parameter, data) for parameter, data in values):
        return
    for parameter, data in values:
        write_until_accepted(fd, channel, parameter, data)
    deadline = time.monotonic() + STORE_TIMEOUT
    for parameter, data in values:
        wait_for_value(fd, channel, parameter, data, deadline)


def write_until_accepted(fd: int, channel: int, parameter: int, data: bytes) -> None:
    deadline = time.monotonic() + STORE_TIMEOUT
    # ipmitool also continues after these two codes. It repeats the request after the first and checks the value after
    # the second.
    while True:
        try:
            write_parameter(fd, channel, parameter, data)
            return
        except CompletionError as error:
            if error.code == CC_UNSPECIFIED:
                return
            if error.code != CC_INVALID_DATA or time.monotonic() >= deadline:
                raise
        time.sleep(1)


def has_value(fd: int, channel: int, parameter: int, data: bytes) -> bool:
    try:
        return read_parameter(fd, channel, parameter, len(data)) == data
    except CompletionError:
        return False


def wait_for_value(fd: int, channel: int, parameter: int, data: bytes, deadline: float) -> None:
    while not has_value(fd, channel, parameter, data):
        if time.monotonic() >= deadline:
            raise BmcTimeoutError(f"The BMC did not store LAN parameter {parameter} of channel {channel}")
        time.sleep(1)


def wait_for_network(fd: int, channel: int) -> None:
    """Return when a BMC with a static address reports it, or after `STORE_TIMEOUT` seconds.

    An M30 restarts its network after a change of the VLAN and reports zeros for its IP address until this ends. This
    took 4 seconds, and 21 seconds when it also got an address just before.
    """
    if read_parameter(fd, channel, IP_SOURCE, 1)[0] & 0x0F != STATIC_SOURCE:
        # A BMC that has no DHCP lease also reports zeros.
        return
    deadline = time.monotonic() + STORE_TIMEOUT
    while not any(read_parameter(fd, channel, IP_ADDRESS, 4)) and time.monotonic() < deadline:
        time.sleep(1)
