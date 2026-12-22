from __future__ import annotations

from collections.abc import Iterator
import struct
import time

from truenas_pyipmi.constants import (
    CC_BUSY,
    CC_ERASE_IN_PROGRESS,
    CC_RESERVATION_CANCELED,
    CC_TIMEOUT,
    CMD_CLEAR_SEL,
    CMD_GET_SEL_ALLOCATION_INFO,
    CMD_GET_SEL_ENTRY,
    CMD_GET_SEL_INFO,
    CMD_RESERVE_SEL,
    FIRST_RECORD,
    LAST_RECORD,
    NETFN_STORAGE,
)
from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.sel.records import SelAllocation, SelInfo, SelRecord, parse_allocation, parse_info
from truenas_pyipmi.transport import send_command

__all__ = (
    "ERASE_COMPLETED",
    "ERASE_START",
    "ERASE_STATUS",
    "clear_log",
    "read_allocation",
    "read_info",
    "read_record",
    "read_records",
    "refresh_records",
)

# IPMI 2.0 table 31-9
ERASE_START = 0xAA
ERASE_STATUS = 0x00
ERASE_COMPLETED = 0x01


def read_info(fd: int) -> SelInfo:
    return parse_info(send_command(fd, NETFN_STORAGE, CMD_GET_SEL_INFO))


def read_allocation(fd: int) -> SelAllocation:
    return parse_allocation(send_command(fd, NETFN_STORAGE, CMD_GET_SEL_ALLOCATION_INFO))


def read_record(fd: int, record_id: int) -> tuple[int, SelRecord]:
    """Read one record and return the ID of the next record and the record."""
    reply = send_command(fd, NETFN_STORAGE, CMD_GET_SEL_ENTRY, struct.pack("<HHBB", 0, record_id, 0, 0xFF))
    return int.from_bytes(reply[:2], "little"), SelRecord(reply[2:])


def read_records(fd: int, start: int = FIRST_RECORD) -> Iterator[SelRecord]:
    """Read the records from the record ID `start` to the end of the log."""
    if start == FIRST_RECORD and read_info(fd).entries == 0:
        return
    seen: set[int] = set()
    record_id = start
    while record_id != LAST_RECORD:
        if record_id in seen:
            raise ReplyError(f"The log record {record_id:#06x} is in the log two times")
        seen.add(record_id)
        record_id, record = read_record(fd, record_id)
        yield record


def refresh_records(fd: int, records: tuple[SelRecord, ...]) -> tuple[SelRecord, ...]:
    """Bring the result of an earlier read up to date and return it.

    The function reads only the new records when the log still has the last record of `records`, and it returns
    `records` when nothing changed. It drops the records that the BMC overwrote. It does not see that a program
    deleted one record from the middle of the log.
    """
    if not records:
        return tuple(read_records(fd))
    try:
        tail = tuple(read_records(fd, records[-1].record_id))
        first = read_record(fd, FIRST_RECORD)[1]
    except CompletionError as error:
        if error.code in (CC_BUSY, CC_ERASE_IN_PROGRESS):
            raise
        return tuple(read_records(fd))
    if tail[0] != records[-1]:
        return tuple(read_records(fd))
    if len(tail) == 1 and first == records[0]:
        return records
    merged = records + tail[1:]
    try:
        return merged[merged.index(first) :]
    except ValueError:
        return tuple(read_records(fd))


def clear_log(fd: int, *, timeout: float = 60.0) -> None:
    """Erase all the records of the log and wait until the BMC completes the erase."""
    deadline = time.monotonic() + timeout
    info: SelInfo | None = None
    action = ERASE_START
    while time.monotonic() < deadline:
        try:
            info = info or read_info(fd)
            reservation = send_command(fd, NETFN_STORAGE, CMD_RESERVE_SEL)[:2] if info.reserve_supported else b"\0\0"
            request = reservation + b"CLR" + bytes([action])
            # The specification does not say how fast the BMC replies to the start of an erase, so use all the time.
            remaining = max(deadline - time.monotonic(), 0)
            reply = send_command(fd, NETFN_STORAGE, CMD_CLEAR_SEL, request, timeout=remaining)
        except CompletionError as error:
            if error.code not in (CC_RESERVATION_CANCELED, CC_ERASE_IN_PROGRESS, CC_BUSY, CC_TIMEOUT):
                raise
            reply = b""
        else:
            action = ERASE_STATUS
        if reply and reply[0] & 0x0F == ERASE_COMPLETED:
            return
        time.sleep(0.1)
    raise BmcTimeoutError(f"The BMC did not erase the log in {timeout} seconds")
