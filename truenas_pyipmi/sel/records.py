from __future__ import annotations

from dataclasses import dataclass
import struct

from truenas_pyipmi.errors import ReplyError

__all__ = (
    "OEM_RECORD",
    "OEM_RECORD_WITHOUT_TIME",
    "RECORD_LENGTH",
    "SYSTEM_EVENT_RECORD",
    "SelAllocation",
    "SelInfo",
    "SelRecord",
    "parse_allocation",
    "parse_info",
)

RECORD_LENGTH = 16
# IPMI 2.0 tables 32-1, 32-2 and 32-3
SYSTEM_EVENT_RECORD = 0x02
OEM_RECORD = 0xC0
OEM_RECORD_WITHOUT_TIME = 0xE0


@dataclass(frozen=True, slots=True, kw_only=True)
class SelInfo:
    """The reply to Get SEL Info. A free size of 65535 means that this many bytes or more are free."""

    version: str
    entries: int
    free_bytes: int
    last_addition: int
    last_erase: int
    overflow: bool
    delete_supported: bool
    partial_add_supported: bool
    reserve_supported: bool
    allocation_supported: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SelAllocation:
    """The reply to Get SEL Allocation Info. The sizes of the free space and of a record are in units."""

    units: int
    unit_bytes: int
    free_units: int
    largest_free_block: int
    largest_record: int


@dataclass(frozen=True, slots=True)
class SelRecord:
    """The bytes of one record of the log."""

    data: bytes

    def __post_init__(self) -> None:
        if len(self.data) != RECORD_LENGTH:
            raise ReplyError(f"A log record has {len(self.data)} bytes and not {RECORD_LENGTH}")

    @property
    def record_id(self) -> int:
        return int.from_bytes(self.data[:2], "little")

    @property
    def record_type(self) -> int:
        return self.data[2]

    @property
    def timestamp(self) -> int | None:
        """The number that the BMC gave to the record. `decode_timestamp` changes it into a time."""
        if self.record_type >= OEM_RECORD_WITHOUT_TIME:
            return None
        return int.from_bytes(self.data[3:7], "little")


def parse_info(reply: bytes) -> SelInfo:
    if len(reply) < 14:
        raise ReplyError(f"The reply to Get SEL Info has only {len(reply)} bytes")
    version, entries, free_bytes, last_addition, last_erase, support = struct.unpack("<BHHIIB", reply[:14])
    return SelInfo(
        version=f"{version & 0x0F}.{version >> 4}",
        entries=entries,
        free_bytes=free_bytes,
        last_addition=last_addition,
        last_erase=last_erase,
        overflow=bool(support & 0x80),
        delete_supported=bool(support & 0x08),
        partial_add_supported=bool(support & 0x04),
        reserve_supported=bool(support & 0x02),
        allocation_supported=bool(support & 0x01),
    )


def parse_allocation(reply: bytes) -> SelAllocation:
    if len(reply) < 9:
        raise ReplyError(f"The reply to Get SEL Allocation Info has only {len(reply)} bytes")
    units, unit_bytes, free_units, largest_free_block, largest_record = struct.unpack("<HHHHB", reply[:9])
    return SelAllocation(
        units=units,
        unit_bytes=unit_bytes,
        free_units=free_units,
        largest_free_block=largest_free_block,
        largest_record=largest_record,
    )
