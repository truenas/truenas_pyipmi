from __future__ import annotations

from dataclasses import dataclass
import string

from truenas_pyipmi.errors import ReplyError
from truenas_pyipmi.sdr.convert import Conversion, signed, unit_text

__all__ = (
    "BCD_PLUS",
    "COMPACT_RECORD",
    "EVENT_ONLY_RECORD",
    "FULL_RECORD",
    "HEADER_LENGTH",
    "NAME_OFFSETS",
    "SensorRecord",
    "decode_name",
    "letters",
    "parse_record",
)

HEADER_LENGTH = 5
FULL_RECORD = 0x01
COMPACT_RECORD = 0x02
EVENT_ONLY_RECORD = 0x03
# The offset of the ID string type/length byte in each record type. IPMI 2.0 tables 43-1, 43-2 and 43-3.
NAME_OFFSETS = ((FULL_RECORD, 47), (COMPACT_RECORD, 31), (EVENT_ONLY_RECORD, 16))
BCD_PLUS = "0123456789 -.:,_"


@dataclass(frozen=True, slots=True, kw_only=True)
class SensorRecord:
    """A sensor data record of type 01h, 02h or 03h."""

    record_id: int
    record_type: int
    owner_id: int
    owner_lun: int
    sensor_number: int
    sensor_type: int
    event_type: int
    name: str
    # Some records describe more than one sensor. The numbers of these sensors follow `sensor_number`.
    share_count: int
    name_letters: bool
    name_offset: int
    thresholds_readable: bool
    # One bit for each event that a discrete sensor can have as its state.
    readable_states: int
    unit: str | None
    conversion: Conversion | None

    def describes(self, owner_id: int, sensor_number: int) -> bool:
        """Tell if the record describes a sensor."""
        return self.owner_id == owner_id and 0 <= sensor_number - self.sensor_number < self.share_count

    def sensor_name(self, sensor_number: int) -> str:
        """Return the name of one of the sensors of the record."""
        if self.share_count == 1:
            return self.name
        number = self.name_offset + sensor_number - self.sensor_number
        return f"{self.name}{letters(number) if self.name_letters else number}"


def letters(number: int) -> str:
    """Return the base 26 text of a number, where 0 is A, 25 is Z and 26 is AA."""
    text = ""
    number += 1
    while number:
        number, index = divmod(number - 1, 26)
        text = string.ascii_uppercase[index] + text
    return text


def decode_name(type_length: int, data: bytes) -> str:
    """Return the text of an ID string. IPMI 2.0 section 43.15."""
    length = type_length & 0x1F
    match type_length >> 6:
        case 1:
            digits = [BCD_PLUS[nibble] for byte in data for nibble in (byte >> 4, byte & 0x0F)]
            text = "".join(digits[:length])
        case 2:
            bits = int.from_bytes(data, "little")
            text = "".join(chr(0x20 + (bits >> 6 * i & 0x3F)) for i in range(min(length, len(data) * 8 // 6)))
        case _:
            text = data[:length].decode("latin-1")
    return text.split("\0")[0].rstrip()


def parse_record(data: bytes) -> SensorRecord | None:
    """Return the sensor that a sensor data record describes, or `None` for a record that is not for a sensor."""
    if len(data) < HEADER_LENGTH:
        raise ReplyError(f"A sensor data record has only {len(data)} bytes")
    record_type = data[3]
    name_offset = dict(NAME_OFFSETS).get(record_type)
    if name_offset is None:
        return None
    if len(data) <= name_offset:
        raise ReplyError(f"A sensor data record of type {record_type:#04x} has only {len(data)} bytes")

    sensor_type, event_type = data[10:12] if record_type == EVENT_ONLY_RECORD else data[12:14]
    sharing = b"\x01\0"
    if record_type == COMPACT_RECORD:
        sharing = data[23:25]
    elif record_type == EVENT_ONLY_RECORD:
        sharing = data[12:14]
    conversion = None
    if record_type == FULL_RECORD:
        conversion = Conversion(
            data_format=data[20] >> 6,
            linearization=data[23] & 0x7F,
            m=signed(data[24] | (data[25] & 0xC0) << 2, 10),
            b=signed(data[26] | (data[27] & 0xC0) << 2, 10),
            r_exponent=signed(data[29] >> 4, 4),
            b_exponent=signed(data[29], 4),
        )
    return SensorRecord(
        record_id=int.from_bytes(data[:2], "little"),
        record_type=record_type,
        owner_id=data[5],
        owner_lun=data[6] & 3,
        sensor_number=data[7],
        sensor_type=sensor_type,
        event_type=event_type,
        name=decode_name(data[name_offset], data[name_offset + 1 :]),
        # A BMC can report 0 for a record that describes one sensor.
        share_count=max(sharing[0] & 0x0F, 1),
        name_letters=sharing[0] >> 4 & 3 == 1,
        name_offset=sharing[1] & 0x7F,
        # IPMI 2.0 table 43-1, byte 12. A record of type 03h has no such byte.
        thresholds_readable=record_type != EVENT_ONLY_RECORD and data[11] >> 2 & 3 in (1, 2),
        # The same two bytes have a different meaning for a sensor with thresholds.
        readable_states=0 if record_type == EVENT_ONLY_RECORD else int.from_bytes(data[18:20], "little") & 0x7FFF,
        unit=None if record_type == EVENT_ONLY_RECORD else unit_text(data[20], data[21], data[22]),
        conversion=conversion,
    )
