from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from truenas_pyipmi.events.data import data2_text, data3_text
from truenas_pyipmi.events.generic import GENERIC_EVENTS, SEVERITY_EVENT_TYPE, THRESHOLD_EVENT_TYPE
from truenas_pyipmi.events.specific import SPECIFIC_EVENT_TYPE
from truenas_pyipmi.events.text import event_text
from truenas_pyipmi.events.types import sensor_type_text
from truenas_pyipmi.sdr.records import SensorRecord
from truenas_pyipmi.sel.records import OEM_RECORD, OEM_RECORD_WITHOUT_TIME, SYSTEM_EVENT_RECORD, SelRecord
from truenas_pyipmi.timestamps import decode_timestamp

__all__ = ("UNSPECIFIED_BYTE", "SelEvent", "analog_text", "decode_record", "details", "previous_state_text")

UNSPECIFIED_BYTE = 0xFF


@dataclass(frozen=True, slots=True, kw_only=True)
class SelEvent:
    """A record of the log as text.

    `text` has the event and `details` has the texts of the two extra data bytes. The codes are for a program that
    compares events, because the texts can change. A record that is not a system event has no sensor and no codes.
    """

    record_id: int
    time: datetime | None
    text: str
    details: tuple[str, ...] = ()
    sensor_name: str | None = None
    sensor_type_name: str | None = None
    asserted: bool | None = None
    sensor_type: int | None = None
    event_type: int | None = None
    offset: int | None = None


def decode_record(record: SelRecord, sensor_records: Iterable[SensorRecord]) -> SelEvent:
    """Return a record of the log as text. The names of the sensors come from `sensor_records`."""
    data = record.data
    time = None if record.timestamp is None else decode_timestamp(record.timestamp)
    if record.record_type != SYSTEM_EVENT_RECORD:
        start = 3 if not OEM_RECORD <= record.record_type < OEM_RECORD_WITHOUT_TIME else 7
        text = f"Record type {record.record_type:#04x} with data {data[start:].hex(' ')}"
        return SelEvent(record_id=record.record_id, time=time, text=text)

    owner_id, sensor_type, number = data[7], data[10], data[11]
    event_type, offset = data[12] & 0x7F, data[13] & 0x0F
    sensor = next((sensor for sensor in sensor_records if sensor.describes(owner_id, number)), None)
    return SelEvent(
        record_id=record.record_id,
        time=time,
        text=event_text(sensor_type, event_type, offset) or f"Event offset {offset:#04x}",
        details=details(sensor_type, event_type, data[13:16], sensor),
        sensor_name=sensor.sensor_name(number) if sensor else f"Sensor #{number}",
        sensor_type_name=sensor_type_text(sensor_type),
        asserted=not data[12] & 0x80,
        sensor_type=sensor_type,
        event_type=event_type,
        offset=offset,
    )


def details(sensor_type: int, event_type: int, data: bytes, sensor: SensorRecord | None) -> tuple[str, ...]:
    """Return the texts of event data 2 and event data 3. IPMI 2.0 table 29-6."""
    offset, use2, use3 = data[0] & 0x0F, data[0] >> 6, data[0] >> 4 & 3
    data2, data3 = data[1], data[2]
    text2 = text3 = None
    if event_type == THRESHOLD_EVENT_TYPE:
        # FFh is a valid reading here, because the two top bits tell if the byte is used.
        text2 = analog_text("Sensor reading", data2, sensor) if use2 == 1 else None
        text3 = analog_text("Threshold", data3, sensor) if use3 == 1 else None
    elif use2 == 1:
        text2 = previous_state_text(sensor_type, event_type, data2)

    if use2 == 2 and data2 != UNSPECIFIED_BYTE:
        text2 = f"OEM data 2 {data2:#04x}"
    elif use2 == 3 and data2 != UNSPECIFIED_BYTE:
        text2 = data2_text(sensor_type, offset, data2) if event_type == SPECIFIC_EVENT_TYPE else None
        text2 = text2 or f"Event data 2 {data2:#04x}"
    if use3 == 2 and data3 != UNSPECIFIED_BYTE:
        text3 = f"OEM data 3 {data3:#04x}"
    elif use3 == 3 and data3 != UNSPECIFIED_BYTE:
        text3 = data3_text(sensor_type, offset, data2, data3) if event_type == SPECIFIC_EVENT_TYPE else None
        text3 = text3 or f"Event data 3 {data3:#04x}"
    return tuple(text for text in (text2, text3) if text)


def analog_text(label: str, raw: int, sensor: SensorRecord | None) -> str:
    value = None
    if sensor and sensor.conversion and sensor.event_type == THRESHOLD_EVENT_TYPE:
        value = sensor.conversion.convert(raw)
    if sensor is None or value is None:
        return f"{label} {raw:#04x}"
    return f"{label} {value:.2f} {sensor.unit or ''}".rstrip()


def previous_state_text(sensor_type: int, event_type: int, data2: int) -> str | None:
    texts = []
    if (state := data2 & 0x0F) != 0x0F:
        texts.append(f"Previous state {event_text(sensor_type, event_type, state) or f'{state:#04x}'}")
    if (severity := data2 >> 4) < len(GENERIC_EVENTS[SEVERITY_EVENT_TYPE]):
        texts.append(f"Severity {GENERIC_EVENTS[SEVERITY_EVENT_TYPE][severity]}")
    return ", ".join(texts) or None
