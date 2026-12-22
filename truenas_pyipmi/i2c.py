from __future__ import annotations

import time

from truenas_pyipmi.constants import CMD_MASTER_WRITE_READ, NETFN_APP
from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.transport import send_command

__all__ = (
    "REFUSAL_DELAY",
    "STORE_ATTEMPTS",
    "STORE_TIMEOUT",
    "read_register",
    "store_register",
    "transfer",
    "write_register",
)

STORE_ATTEMPTS = 5
# The LED controller of an R30 gives the old value of a register for up to 16 milliseconds after a write.
STORE_TIMEOUT = 0.2
# IPMI 2.0 table 22-14 has a code for a bus that a different device uses, so give that device time to finish.
REFUSAL_DELAY = 0.1


def transfer(
    fd: int, bus: int, address: int, data: bytes = b"", *, read_count: int = 0, timeout: float = 10.0
) -> bytes:
    """Write `data` to a device on an I2C bus of the BMC, and then read `read_count` bytes from it and return them.

    `bus` and `address` are the first two bytes of IPMI 2.0 table 22-14. Bit 0 of `bus` is 1 for a private bus and the
    three bits above it have the number of this bus. A write to a wrong address can change a different device, so take
    both values from the documentation of the board.
    """
    request = bytes([bus, address, read_count]) + data
    reply = send_command(fd, NETFN_APP, CMD_MASTER_WRITE_READ, request, timeout=timeout)
    if len(reply) < read_count:
        raise ReplyError(f"The I2C device {address:#04x} sent {len(reply)} bytes and not {read_count}")
    return reply[:read_count]


def read_register(fd: int, bus: int, address: int, register: int) -> int:
    return transfer(fd, bus, address, bytes([register]), read_count=1)[0]


def write_register(fd: int, bus: int, address: int, register: int, value: int) -> None:
    """Write a register without a check of the result."""
    transfer(fd, bus, address, bytes([register, value]))


def store_register(fd: int, bus: int, address: int, register: int, value: int) -> None:
    """Write a register and return when the device gives the new value back.

    Write it again when the device refuses it or gives a different value for `STORE_TIMEOUT` seconds. Raise
    `BmcTimeoutError` after `STORE_ATTEMPTS` attempts.
    """
    refused: CompletionError | None = None
    for _ in range(STORE_ATTEMPTS):
        try:
            write_register(fd, bus, address, register, value)
            deadline = time.monotonic() + STORE_TIMEOUT
            while time.monotonic() < deadline:
                if read_register(fd, bus, address, register) == value:
                    return
        except CompletionError as error:
            refused = error
            time.sleep(REFUSAL_DELAY)
    raise BmcTimeoutError(f"The I2C device {address:#04x} did not store register {register:#04x}") from refused
