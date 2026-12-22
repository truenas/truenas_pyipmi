from __future__ import annotations

import struct
import time

from conftest import FakeBmc

__all__ = ("FakeStorage", "event")

NOT_PRESENT = b"\xcb"
RESERVATION_CANCELED = b"\xc5"
CANNOT_RETURN_BYTES = b"\xca"


def event(record_id: int, timestamp: int = 1_793_145_726, data: str = "200004c8ff6fa0ffff") -> bytes:
    return struct.pack("<HBI", record_id, 2, timestamp) + bytes.fromhex(data)


class FakeStorage:
    """The storage commands of a BMC with a set of sensor data records and a log."""

    def __init__(self, bmc: FakeBmc) -> None:
        self.bmc = bmc
        self.sdr: list[bytes] = []
        self.sel: list[bytes] = []
        self.largest_read = 255
        # The BMC sends only the first bytes of an entire record and gives no error.
        self.shortened = False
        self.reservation = 0
        # The number of times that a different program takes the reservation.
        self.rivals = 0
        self.erase_polls = 2
        self.erasing: int | None = None
        # The time until the BMC replies to the start of an erase.
        self.erase_time = 0
        # The completion codes that the next requests of a command give.
        self.refusals: dict[int, list[int]] = {}
        bmc.handler = self.handle

    def sel_reads(self) -> int:
        return sum(1 for _, command, _ in self.bmc.requests if command == 0x43)

    def handle(self, netfn: int, command: int, data: bytes) -> bytes:
        assert netfn == 0x0A
        if codes := self.refusals.get(command):
            return bytes([codes.pop(0)])
        match command:
            case 0x22 | 0x42:
                self.reservation += 1
                return b"\0" + struct.pack("<H", self.reservation)
            case 0x23:
                return self.get_sdr(*struct.unpack("<HHBB", data))
            case 0x40:
                return b"\0" + struct.pack("<BHHIIB", 0x51, len(self.sel), 0, 0, 0, 0x02)
            case 0x43:
                return self.get_sel(*struct.unpack("<HHBB", data))
            case 0x47:
                return self.clear(data)
        return b"\xc1"

    def find(self, records: list[bytes], record_id: int) -> int | None:
        if records and record_id in (0, 0xFFFF):
            return 0 if record_id == 0 else len(records) - 1
        ids = [struct.unpack("<H", record[:2])[0] for record in records]
        return ids.index(record_id) if record_id in ids else None

    def next_id(self, records: list[bytes], index: int) -> bytes:
        return records[index + 1][:2] if index + 1 < len(records) else b"\xff\xff"

    def get_sdr(self, reservation: int, record_id: int, offset: int, length: int) -> bytes:
        if self.rivals and offset:
            self.rivals -= 1
            self.reservation += 1
        if (index := self.find(self.sdr, record_id)) is None:
            return NOT_PRESENT
        if offset and reservation != self.reservation:
            return RESERVATION_CANCELED
        if length > self.largest_read:
            return CANNOT_RETURN_BYTES
        if length == 255 and self.shortened:
            length = 20
        return b"\0" + self.next_id(self.sdr, index) + self.sdr[index][offset : offset + length]

    def get_sel(self, reservation: int, record_id: int, offset: int, length: int) -> bytes:
        assert (reservation, offset, length) == (0, 0, 0xFF)
        if (index := self.find(self.sel, record_id)) is None:
            return NOT_PRESENT
        return b"\0" + self.next_id(self.sel, index) + self.sel[index]

    def clear(self, data: bytes) -> bytes:
        reservation, magic, action = struct.unpack("<H3sB", data)
        assert magic == b"CLR"
        if self.rivals:
            self.rivals -= 1
            self.reservation += 1
        if reservation != self.reservation:
            return RESERVATION_CANCELED
        if action == 0xAA:
            assert self.erasing is None
            self.erasing = self.erase_polls
            self.sel = []
            time.sleep(self.erase_time)
        assert self.erasing is not None
        self.erasing -= 1
        return b"\0\x01" if self.erasing < 0 else b"\0\0"
