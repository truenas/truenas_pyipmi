from __future__ import annotations

import random
import struct
import time

from truenas_pyipmi.constants import (
    CC_NOT_PRESENT,
    CC_RESERVATION_CANCELED,
    CMD_GET_SDR,
    CMD_RESERVE_SDR_REPOSITORY,
    FIRST_RECORD,
    LAST_RECORD,
    NETFN_STORAGE,
)
from truenas_pyipmi.errors import CompletionError, ReplyError
from truenas_pyipmi.sdr.records import HEADER_LENGTH, SensorRecord, parse_record
from truenas_pyipmi.transport import send_command

__all__ = (
    "CHUNK_SIZES",
    "ENTIRE_RECORD",
    "RESERVATION_ATTEMPTS",
    "RESERVATION_DELAY",
    "read_in_parts",
    "read_raw_record",
    "read_raw_records",
    "read_records",
    "read_with_reservation",
)

ENTIRE_RECORD = 0xFF
RESERVATION_ATTEMPTS = 50
RESERVATION_DELAY = 0.05
# A BMC refuses a read that is larger than its buffer, so a read that fails is tried with the next size.
CHUNK_SIZES = (64, 32, 16)


def read_records(fd: int) -> tuple[SensorRecord, ...]:
    """Read the sensor data records and return the sensors that they describe."""
    records = (parse_record(data) for data in read_raw_records(fd))
    return tuple(record for record in records if record is not None)


def read_raw_records(fd: int) -> tuple[bytes, ...]:
    """Read the bytes of each sensor data record."""
    records: list[bytes] = []
    seen: set[int] = set()
    record_id = FIRST_RECORD
    while record_id != LAST_RECORD:
        if record_id in seen:
            raise ReplyError(f"The sensor data record {record_id:#06x} is in the list two times")
        seen.add(record_id)
        try:
            record_id, data = read_raw_record(fd, record_id)
        except CompletionError as error:
            if record_id == FIRST_RECORD and error.code == CC_NOT_PRESENT:
                break
            raise
        records.append(data)
    return tuple(records)


def read_raw_record(fd: int, record_id: int) -> tuple[int, bytes]:
    """Read one record and return the ID of the next record and the bytes of the record.

    A read of the entire record needs no reservation, so programs that read at the same time do not disturb each other.
    A BMC that cannot send an entire record gives an error. IPMI 2.0 section 33.12 says to read it in parts then.
    """
    request = struct.pack("<HHBB", 0, record_id, 0, ENTIRE_RECORD)
    try:
        reply = send_command(fd, NETFN_STORAGE, CMD_GET_SDR, request)
    except CompletionError:
        return read_in_parts(fd, record_id)
    data = reply[2:]
    if len(data) < HEADER_LENGTH or len(data) != HEADER_LENGTH + data[4]:
        return read_in_parts(fd, record_id)
    return int.from_bytes(reply[:2], "little"), data


def read_in_parts(fd: int, record_id: int) -> tuple[int, bytes]:
    """Read one record like `read_raw_record`, but with a reservation and one request for each part.

    A program that asks for a reservation cancels the reservation of each other program. The read then starts again with
    a new reservation.
    """
    sizes = list(CHUNK_SIZES)
    attempts = 0
    while True:
        reservation = send_command(fd, NETFN_STORAGE, CMD_RESERVE_SDR_REPOSITORY)[:2]
        try:
            return read_with_reservation(fd, reservation, record_id, sizes[0])
        except CompletionError as error:
            if error.code == CC_RESERVATION_CANCELED:
                attempts += 1
                if attempts == RESERVATION_ATTEMPTS:
                    raise
                # Two programs that start again at the same time would cancel each other again.
                time.sleep(random.uniform(0, RESERVATION_DELAY))
            elif error.code == CC_NOT_PRESENT or len(sizes) == 1:
                raise
            else:
                del sizes[0]


def read_with_reservation(fd: int, reservation: bytes, record_id: int, size: int) -> tuple[int, bytes]:
    def read(offset: int, length: int) -> bytes:
        request = reservation + struct.pack("<HBB", record_id, offset, length)
        reply = send_command(fd, NETFN_STORAGE, CMD_GET_SDR, request)
        if len(reply) != 2 + length:
            raise ReplyError(f"The sensor data record {record_id:#06x} has {len(reply)} bytes and not {2 + length}")
        return reply

    reply = read(0, HEADER_LENGTH)
    next_id = int.from_bytes(reply[:2], "little")
    data = reply[2:]
    end = HEADER_LENGTH + data[4]
    while len(data) < end:
        data += read(len(data), min(size, end - len(data)))[2:]
    return next_id, data
