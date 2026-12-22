from __future__ import annotations

from dataclasses import replace

from conftest import FakeBmc
import platforms
import pytest

from truenas_pyipmi.errors import CompletionError, ReplyError
from truenas_pyipmi.events.codes import EventType
from truenas_pyipmi.events.generic import GENERIC_EVENTS
from truenas_pyipmi.events.specific import SPECIFIC_EVENTS
from truenas_pyipmi.sdr import SensorRecord
from truenas_pyipmi.sdr.records import parse_record
from truenas_pyipmi.sensors import (
    SensorReading,
    State,
    Thresholds,
    ThresholdStatus,
    read_sensors,
    read_thresholds,
)
from truenas_pyipmi.sensors.state import GENERIC_STATES, SPECIFIC_STATES, status_events, status_state


def record(name: str, platform: str = "m30") -> SensorRecord:
    records = (parse_record(data) for data in platforms.load(platform).sdr)
    return next(item for item in records if item and item.name == name)


def read(bmc: FakeBmc, sensor: SensorRecord, reply: bytes) -> SensorReading:
    bmc.replies[(0x04, 0x2D, bytes([sensor.sensor_number]))] = reply
    (reading,) = read_sensors(bmc.fd, [sensor])
    return reading


def test_read_threshold_sensor(bmc: FakeBmc) -> None:
    fan = record("FAN1")
    reading = read(bmc, fan, b"\0\x4a\xc0\xc0")
    assert (reading.record_id, reading.name, reading.sensor_type_name) == (607, "FAN1", "Fan")
    assert (reading.value, reading.unit, reading.status, reading.events) == (7400, "RPM", 0, ())
    assert (reading.state, reading.error) == (State.NOMINAL, None)
    reading = read(bmc, fan, b"\0\x03\xc0\xc3")
    assert (reading.value, reading.state) == (300, State.CRITICAL)
    assert reading.events == ("At or below lower critical threshold",)


def test_has_event(bmc: FakeBmc) -> None:
    fan = record("FAN1")
    reading = read(bmc, fan, b"\0\x03\xc0\xc3")
    assert [bit for bit in ThresholdStatus if reading.has_event(bit)] == [
        ThresholdStatus.LOWER_NON_CRITICAL,
        ThresholdStatus.LOWER_CRITICAL,
    ]
    reading = read(bmc, fan, b"\0\xff\xc0\xd8")
    assert not reading.has_event(ThresholdStatus.LOWER_CRITICAL)
    assert reading.has_event(ThresholdStatus.UPPER_CRITICAL)
    assert not read(bmc, fan, b"\xcb").has_event(ThresholdStatus.LOWER_CRITICAL)


def test_read_discrete_sensor(bmc: FakeBmc) -> None:
    supply = record("PS2 Status")
    reading = read(bmc, supply, b"\0\0\xc0\x01\x80")
    assert (reading.value, reading.status, reading.state) == (None, 1, State.NOMINAL)
    assert reading.events == ("Presence detected",)
    reading = read(bmc, supply, b"\0\0\xc0\x03\x80")
    assert reading.events == ("Presence detected", "Power Supply Failure detected")
    assert reading.state == State.CRITICAL


def test_read_discrete_sensor_that_has_conversion_factors(bmc: FakeBmc) -> None:
    battery = replace(record("FAN1"), sensor_type=0x29, event_type=0x6F)
    assert battery.conversion
    assert battery.conversion.convert(5) == 500
    reading = read(bmc, battery, b"\0\x05\xc0\x04\0")
    assert (reading.value, reading.state) == (None, State.NOMINAL)


@pytest.mark.parametrize("platform", ["m30", "h30", "r20"])
def test_read_drops_the_states_that_the_battery_does_not_have(bmc: FakeBmc, platform: str) -> None:
    battery = record("VBAT", platform)
    assert battery.readable_states == 0x0007
    reading = read(bmc, battery, b"\0\0\xc0\x04\xff")
    assert (reading.status, reading.state, reading.events) == (0x04, State.NOMINAL, ("Battery presence detected",))
    assert read(bmc, battery, b"\0\0\xc0\x02\xff").state == State.CRITICAL


def test_read_keeps_a_known_state_that_the_record_leaves_out(bmc: FakeBmc) -> None:
    supply = replace(record("PS2 Status"), readable_states=0)
    reading = read(bmc, supply, b"\0\0\xc0\x09\xff")
    assert (reading.status, reading.state) == (0x09, State.CRITICAL)


def test_read_keeps_each_bit_of_an_oem_state(bmc: FakeBmc) -> None:
    fault = replace(record("PSU2_FAULT_SEN", "f60"), readable_states=0)
    assert read(bmc, fault, b"\0\0\xc0\x80\x40").status == 0x4080


@pytest.mark.parametrize("flags", [0xE0, 0x80, 0x00])
def test_read_sensor_that_has_no_reading(bmc: FakeBmc, flags: int) -> None:
    reading = read(bmc, record("FAN3"), bytes([0, 0x4A, flags, 0xC3]))
    assert (reading.value, reading.status, reading.state, reading.events) == (None, None, None, ())


def test_read_sensor_that_the_bmc_refuses(bmc: FakeBmc) -> None:
    reading = read(bmc, record("FAN3"), b"\xcb")
    assert (reading.value, reading.status, reading.state, reading.error) == (None, None, None, 0xCB)


def test_read_sensor_without_status_bytes(bmc: FakeBmc) -> None:
    assert read(bmc, record("FAN1"), b"\0\x4a\xc0").status == 0
    with pytest.raises(ReplyError):
        read(bmc, record("FAN1"), b"\0\x4a")


def test_read_does_not_ask_the_bmc_for_other_sensors(bmc: FakeBmc) -> None:
    data = bytearray(next(item for item in platforms.load("m30").sdr if item[3] == 1))
    data[5] = 0x2C
    other_owner = parse_record(bytes(data))
    data[5:7] = (0x20, 0x01)
    other_lun = parse_record(bytes(data))
    event_only = next(item for item in map(parse_record, platforms.load("m30").sdr) if item and item.record_type == 3)
    assert other_owner
    assert other_lun
    readings = read_sensors(bmc.fd, [other_owner, other_lun, event_only])
    assert [reading.status for reading in readings] == [None, None]
    assert read_thresholds(bmc.fd, [other_owner, other_lun]) == {}
    assert bmc.requests == []


def test_read_each_sensor_of_a_shared_record(bmc: FakeBmc) -> None:
    data = bytearray(next(item for item in platforms.load("v160").sdr if item[3] == 2))
    data[7], data[23], data[24] = 40, 0x03, 1
    shared = parse_record(bytes(data))
    assert shared
    for number in (40, 41, 42):
        bmc.replies[(0x04, 0x2D, bytes([number]))] = b"\0\0\xc0\0\x80"
    readings = read_sensors(bmc.fd, [shared])
    assert [reading.sensor_number for reading in readings] == [40, 41, 42]
    assert [reading.name for reading in readings] == [f"{shared.name}{number}" for number in (1, 2, 3)]


def test_read_thresholds(bmc: FakeBmc) -> None:
    fan, supply = record("FAN1"), record("PS1 Status")
    bmc.replies[(0x04, 0x27, bytes([fan.sensor_number]))] = b"\0\x3b\x07\x05\x03\xfd\xfe\xff"
    assert read_thresholds(bmc.fd, [fan, supply]) == {
        607: Thresholds(
            lower_non_critical=700,
            lower_critical=500,
            lower_non_recoverable=None,
            upper_non_critical=25300,
            upper_critical=25400,
            upper_non_recoverable=25500,
        )
    }
    assert len(bmc.requests) == 1


def test_read_thresholds_does_not_ask_for_thresholds_that_are_not_readable(bmc: FakeBmc) -> None:
    data = bytearray(next(item for item in platforms.load("m30").sdr if item[3] == 1))
    for access, readable in ((0, False), (1, True), (2, True), (3, False)):
        data[11] = data[11] & 0xF3 | access << 2
        sensor = parse_record(bytes(data))
        assert sensor
        assert sensor.thresholds_readable is readable
        if not readable:
            assert read_thresholds(bmc.fd, [sensor]) == {}
    assert bmc.requests == []


def test_read_thresholds_that_the_bmc_refuses(bmc: FakeBmc) -> None:
    fan = record("FAN1")
    request = (0x04, 0x27, bytes([fan.sensor_number]))
    bmc.replies[request] = b"\xcb"
    assert read_thresholds(bmc.fd, [fan]) == {}
    for code in (0x82, 0xC0, 0xC3):
        bmc.replies[request] = bytes([code])
        with pytest.raises(CompletionError):
            read_thresholds(bmc.fd, [fan])
    bmc.replies[request] = b"\0\x3f\1\2"
    with pytest.raises(ReplyError):
        read_thresholds(bmc.fd, [fan])


@pytest.mark.parametrize(
    ("status", "state", "events"),
    [
        (0x00, State.NOMINAL, ()),
        (0x01, State.WARNING, ("At or below lower non-critical threshold",)),
        (0x07, State.CRITICAL, ("At or below lower non-recoverable threshold",)),
        (0x08, State.WARNING, ("At or above upper non-critical threshold",)),
        (0x18, State.CRITICAL, ("At or above upper critical threshold",)),
        (0x20, State.CRITICAL, ("At or above upper non-recoverable threshold",)),
    ],
)
def test_threshold_status(status: int, state: State, events: tuple[str, ...]) -> None:
    assert status_state(0x01, EventType.THRESHOLD, status) == state
    assert status_events(0x01, EventType.THRESHOLD, status) == events


@pytest.mark.parametrize(
    ("sensor_type", "event_type", "status", "state", "events"),
    [
        (0x08, 0x6F, 0b0, State.NOMINAL, ()),
        (0x08, 0x6F, 0b101, State.WARNING, ("Presence detected", "Predictive Failure")),
        (0x29, 0x6F, 0x7F04, None, ("Battery presence detected", *(f"Event offset {n:#04x}" for n in range(8, 15)))),
        # A bad event is more important than an event that the specification does not have.
        (0x29, 0x6F, 0x0802, State.CRITICAL, ("Battery failed", "Event offset 0x0b")),
        (0x04, 0x0B, 0b1, State.NOMINAL, ("Fully Redundant",)),
        (0x04, 0x0B, 0b10, State.CRITICAL, ("Redundancy Lost",)),
        (0xC0, 0x70, 0x01FF, None, ("OEM state 0x01ff",)),
        (0xC0, 0x70, 0, None, ()),
        (0xC8, 0x6F, 0b1, None, ("Event offset 0x00",)),
    ],
)
def test_discrete_status(
    sensor_type: int, event_type: int, status: int, state: State | None, events: tuple[str, ...]
) -> None:
    assert status_state(sensor_type, event_type, status) == state
    assert status_events(sensor_type, event_type, status) == events


def test_state_tables_have_each_event_table() -> None:
    assert GENERIC_STATES.keys() == GENERIC_EVENTS.keys() - {EventType.THRESHOLD}
    assert SPECIFIC_STATES.keys() == SPECIFIC_EVENTS.keys()


@pytest.mark.parametrize("tables", [(GENERIC_STATES, GENERIC_EVENTS), (SPECIFIC_STATES, SPECIFIC_EVENTS)])
def test_state_tables_have_only_offsets_with_a_text(
    tables: tuple[dict[int, tuple[tuple[int, ...], tuple[int, ...]]], dict[int, tuple[str | None, ...]]],
) -> None:
    states, texts = tables
    for code, (warning, critical) in states.items():
        assert not set(warning) & set(critical)
        assert all(texts[code][offset] for offset in warning + critical)
