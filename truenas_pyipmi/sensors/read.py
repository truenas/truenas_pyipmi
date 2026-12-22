from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from truenas_pyipmi.constants import (
    BMC_ADDRESS,
    CMD_GET_SENSOR_READING,
    CMD_GET_SENSOR_THRESHOLDS,
    NETFN_SENSOR,
    NOT_READY_CODES,
)
from truenas_pyipmi.errors import CompletionError, ReplyError
from truenas_pyipmi.events.codes import EventType
from truenas_pyipmi.events.types import sensor_type_text
from truenas_pyipmi.sdr.records import EVENT_ONLY_RECORD, SensorRecord
from truenas_pyipmi.sensors.state import State, possible_states, status_events, status_state
from truenas_pyipmi.transport import send_command

__all__ = (
    "SCANNING_ENABLED",
    "STATUS_UNAVAILABLE",
    "SensorReading",
    "Thresholds",
    "belongs_to_bmc",
    "make_reading",
    "parse_thresholds",
    "read_sensor",
    "read_sensors",
    "read_thresholds",
)

# IPMI 2.0 table 35-15
SCANNING_ENABLED = 0x40
STATUS_UNAVAILABLE = 0x20


@dataclass(frozen=True, slots=True, kw_only=True)
class SensorReading:
    """The present reading of a sensor.

    `value` is `None` when the sensor has no number to give. `status` has one bit for each active event, and it is
    `None` when the sensor has no reading at all, such as the sensor of an empty slot. `error` has the completion
    code when the BMC refused the read.
    """

    record_id: int
    sensor_number: int
    name: str
    sensor_type: int
    sensor_type_name: str
    event_type: int
    unit: str | None
    value: float | None
    status: int | None
    state: State | None
    events: tuple[str, ...]
    error: int | None

    def has_event(self, offset: int) -> bool:
        """Tell if an event is active. The offset of a sensor with thresholds is a `ThresholdStatus`."""
        return self.status is not None and bool(self.status >> offset & 1)


@dataclass(frozen=True, slots=True, kw_only=True)
class Thresholds:
    """The thresholds of a sensor in its unit. A threshold that the sensor does not have is `None`."""

    lower_non_critical: float | None
    lower_critical: float | None
    lower_non_recoverable: float | None
    upper_non_critical: float | None
    upper_critical: float | None
    upper_non_recoverable: float | None


def belongs_to_bmc(record: SensorRecord) -> bool:
    """Tell if the BMC can read the sensor itself. The library does not read the sensors of other controllers."""
    return record.owner_id == BMC_ADDRESS and record.owner_lun == 0


def read_sensors(fd: int, sensor_records: Iterable[SensorRecord]) -> tuple[SensorReading, ...]:
    """Read each sensor. A sensor that the BMC cannot read is in the result without a reading."""
    return tuple(
        read_sensor(fd, record, record.sensor_number + index)
        for record in sensor_records
        if record.record_type != EVENT_ONLY_RECORD
        for index in range(record.share_count)
    )


def read_sensor(fd: int, record: SensorRecord, sensor_number: int) -> SensorReading:
    if not belongs_to_bmc(record):
        return make_reading(record, sensor_number)
    try:
        reply = send_command(fd, NETFN_SENSOR, CMD_GET_SENSOR_READING, bytes([sensor_number]))
    except CompletionError as error:
        return make_reading(record, sensor_number, error=error.code)
    if len(reply) < 2:
        raise ReplyError(f"The reply for the sensor {sensor_number} has only {len(reply)} bytes")
    if reply[1] & STATUS_UNAVAILABLE or not reply[1] & SCANNING_ENABLED:
        return make_reading(record, sensor_number)
    # A BMC can leave out the status bytes. The top bit of the last byte is reserved.
    status = int.from_bytes(reply[2:4], "little") & 0x7FFF
    if record.event_type == EventType.THRESHOLD:
        status &= 0x3F
    else:
        status &= possible_states(record.sensor_type, record.event_type, record.readable_states)
    return make_reading(record, sensor_number, raw=reply[0], status=status)


def make_reading(
    record: SensorRecord,
    sensor_number: int,
    *,
    raw: int = 0,
    status: int | None = None,
    error: int | None = None,
) -> SensorReading:
    value = state = None
    events: tuple[str, ...] = ()
    if status is not None:
        events = status_events(record.sensor_type, record.event_type, status)
        state = status_state(record.sensor_type, record.event_type, status)
        if record.conversion and record.event_type == EventType.THRESHOLD:
            value = record.conversion.convert(raw)
    return SensorReading(
        record_id=record.record_id,
        sensor_number=sensor_number,
        name=record.sensor_name(sensor_number),
        sensor_type=record.sensor_type,
        sensor_type_name=sensor_type_text(record.sensor_type),
        event_type=record.event_type,
        unit=record.unit,
        value=value,
        status=status,
        state=state,
        events=events,
        error=error,
    )


def read_thresholds(fd: int, sensor_records: Iterable[SensorRecord]) -> dict[int, Thresholds]:
    """Read the thresholds of the sensors and return them by record ID.

    A sensor that has no thresholds is not in the result. A BMC can also refuse to give the thresholds of a sensor
    that is not installed.
    """
    thresholds = {}
    for record in sensor_records:
        if record.event_type != EventType.THRESHOLD or not record.thresholds_readable or not belongs_to_bmc(record):
            continue
        try:
            reply = send_command(fd, NETFN_SENSOR, CMD_GET_SENSOR_THRESHOLDS, bytes([record.sensor_number]))
        except CompletionError as error:
            if error.code in NOT_READY_CODES:
                raise
            continue
        thresholds[record.record_id] = parse_thresholds(record, reply)
    return thresholds


def parse_thresholds(record: SensorRecord, reply: bytes) -> Thresholds:
    """Return the thresholds in a reply. IPMI 2.0 table 35-9."""
    if len(reply) < 7:
        raise ReplyError(f"The thresholds of the sensor {record.sensor_number} have only {len(reply)} bytes")

    def threshold(index: int) -> float | None:
        if not reply[0] >> index & 1 or record.conversion is None:
            return None
        return record.conversion.convert(reply[1 + index])

    return Thresholds(
        lower_non_critical=threshold(0),
        lower_critical=threshold(1),
        lower_non_recoverable=threshold(2),
        upper_non_critical=threshold(3),
        upper_critical=threshold(4),
        upper_non_recoverable=threshold(5),
    )
