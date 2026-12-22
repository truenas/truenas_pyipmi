from __future__ import annotations

from conftest import FakeBmc
from fake_storage import FakeStorage
import platforms
import pytest

from truenas_pyipmi.errors import CompletionError, ReplyError
from truenas_pyipmi.sdr import Conversion, SensorRecord, read_records
from truenas_pyipmi.sdr.convert import unit_text
from truenas_pyipmi.sdr.read import read_raw_records
from truenas_pyipmi.sdr.records import decode_name, letters, parse_record


@pytest.fixture
def storage(bmc: FakeBmc) -> FakeStorage:
    fake = FakeStorage(bmc)
    fake.sdr = list(platforms.load("m30").sdr)
    return fake


def sensors(name: str) -> dict[str, SensorRecord]:
    records = (parse_record(data) for data in platforms.load(name).sdr)
    return {record.name: record for record in records if record}


@pytest.mark.parametrize("largest_read", [255, 40, 16])
def test_read_uses_a_size_that_the_bmc_accepts(storage: FakeStorage, largest_read: int) -> None:
    storage.largest_read = largest_read
    assert list(read_raw_records(storage.bmc.fd)) == storage.sdr


def test_read_raises_when_the_bmc_accepts_no_size(storage: FakeStorage) -> None:
    storage.largest_read = 15
    with pytest.raises(CompletionError):
        read_raw_records(storage.bmc.fd)


def test_read_of_entire_records_needs_no_reservation(storage: FakeStorage) -> None:
    storage.rivals = 1_000_000
    assert list(read_raw_records(storage.bmc.fd)) == storage.sdr
    assert {command for _, command, _ in storage.bmc.requests} == {0x23}
    assert len(storage.bmc.requests) == len(storage.sdr)


def test_read_in_parts_when_the_bmc_shortens_an_entire_record(storage: FakeStorage) -> None:
    storage.shortened = True
    assert list(read_raw_records(storage.bmc.fd)) == storage.sdr


@pytest.fixture
def delays(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    delays: list[float] = []
    monkeypatch.setattr("time.sleep", delays.append)
    return delays


def test_read_continues_when_a_different_program_takes_the_reservation(
    storage: FakeStorage, delays: list[float]
) -> None:
    storage.largest_read = 64
    storage.rivals = 45
    assert list(read_raw_records(storage.bmc.fd)) == storage.sdr
    assert storage.rivals == 0
    # Equal delays would let two programs cancel each other again.
    assert len(set(delays)) > 1


def test_read_stops_when_a_different_program_always_takes_the_reservation(
    storage: FakeStorage, delays: list[float]
) -> None:
    storage.largest_read = 64
    storage.rivals = 1_000_000
    with pytest.raises(CompletionError) as error:
        read_raw_records(storage.bmc.fd)
    assert error.value.code == 0xC5


def test_read_of_no_records(storage: FakeStorage) -> None:
    storage.sdr = []
    assert read_records(storage.bmc.fd) == ()


def test_read_stops_when_the_records_make_a_loop(storage: FakeStorage) -> None:
    storage.sdr.append(storage.sdr[1])
    storage.sdr.append(storage.sdr[2])
    with pytest.raises(ReplyError):
        read_raw_records(storage.bmc.fd)


@pytest.mark.parametrize(
    ("platform", "count"),
    [("f60", 80), ("h30", 40), ("m30", 43), ("r20", 42), ("r30", 78), ("r60", 42), ("v160", 38)],
)
def test_parse_finds_the_sensors_of_each_platform(platform: str, count: int) -> None:
    records = [parse_record(data) for data in platforms.load(platform).sdr]
    assert sum(record is not None for record in records) == count


def test_parse_full_record() -> None:
    record = sensors("m30")["CPU Temp"]
    assert (record.record_id, record.sensor_type, record.event_type, record.unit) == (4, 0x01, 0x01, "degrees C")
    assert record.conversion
    assert record.conversion.convert(34) == 34


def test_parse_reads_the_factors_with_their_signs() -> None:
    data = bytearray(platforms.load("m30").sdr[0])
    assert data[3] == 1
    # M is -300, B is -400, the exponent of the result is 1 and the exponent of B is -2.
    data[24:28] = (-300 & 0xFF, (-300 & 0x300) >> 2 | 0x3F, -400 & 0xFF, (-400 & 0x300) >> 2 | 0x3F)
    data[29] = 0x1E
    record = parse_record(bytes(data))
    assert record
    assert record.conversion
    factors = record.conversion
    assert (factors.m, factors.b, factors.r_exponent, factors.b_exponent) == (-300, -400, 1, -2)


def test_convert_uses_the_factors_of_the_record() -> None:
    volts = sensors("m30")["12V"].conversion
    assert volts
    # `ipmi-sensors` gave 12.96 V for the upper non-critical threshold of this sensor.
    assert any(f"{volts.convert(raw):.2f}" == "12.96" for raw in range(256))
    fan = sensors("m30")["FAN1"]
    assert fan.unit == "RPM"
    assert fan.conversion
    assert fan.conversion.convert(76) == 7600


@pytest.mark.parametrize(
    ("data_format", "raw", "value"),
    [(0, 0xFF, 255), (1, 0xFF, 0), (1, 0x80, -127), (1, 0x7F, 127), (2, 0xFF, -1), (2, 0x80, -128), (3, 1, None)],
)
def test_convert_number_formats(data_format: int, raw: int, value: float | None) -> None:
    conversion = Conversion(data_format=data_format, linearization=0, m=1, b=0, b_exponent=0, r_exponent=0)
    assert conversion.convert(raw) == value


def test_convert_formula() -> None:
    conversion = Conversion(data_format=0, linearization=0, m=-3, b=5, b_exponent=2, r_exponent=-1)
    assert conversion.convert(10) == pytest.approx(47.0)


@pytest.mark.parametrize(
    ("linearization", "value"), [(1, 1.3862944), (3, 2), (6, 16), (7, 0.25), (8, 16), (9, 64), (10, 2), (0x70, None)]
)
def test_convert_linearization(linearization: int, value: float | None) -> None:
    conversion = Conversion(data_format=0, linearization=linearization, m=1, b=0, b_exponent=0, r_exponent=0)
    assert conversion.convert(4) == (value if value is None else pytest.approx(value))


@pytest.mark.parametrize("linearization", [1, 2, 3, 7])
def test_convert_gives_no_value_outside_the_domain(linearization: int) -> None:
    conversion = Conversion(data_format=0, linearization=linearization, m=1, b=0, b_exponent=0, r_exponent=0)
    assert conversion.convert(0) is None


@pytest.mark.parametrize(
    ("unit1", "base", "modifier", "text"),
    [
        (0, 1, 0, "degrees C"),
        (0, 0, 0, None),
        (1, 0, 0, "%"),
        (4 << 3, 18, 0, "RPM"),
        (3 << 3, 17, 0, "CFM per s"),
        (1 << 1, 70, 22, "byte / second"),
        (2 << 1, 4, 5, "Volts * Amps"),
        (0, 250, 0, "unspecified"),
    ],
)
def test_unit_text(unit1: int, base: int, modifier: int, text: str | None) -> None:
    assert unit_text(unit1, base, modifier) == text


@pytest.mark.parametrize(
    ("type_length", "data", "text"),
    [
        (0xC8, b"CPU Temp", "CPU Temp"),
        (0xC8, b"FAN1\0\0\0\0", "FAN1"),
        (0xC3, b"FAN1", "FAN"),
        (0x84, b"\x29\xdc\xa6", "IPMI"),
        (0x44, b"\x12\xc3", "12.3"),
        (0x04, b"Temp", "Temp"),
    ],
)
def test_decode_name(type_length: int, data: bytes, text: str) -> None:
    assert decode_name(type_length, data) == text


def test_letters() -> None:
    assert [letters(number) for number in (0, 25, 26, 27, 51, 52, 701, 702)] == [
        "A",
        "Z",
        "AA",
        "AB",
        "AZ",
        "BA",
        "ZZ",
        "AAA",
    ]


def event_only_record(sharing: bytes) -> bytes:
    body = b"\x20\x00\x0a\x07\x01\x01\x6f" + sharing + b"\0\0\xc4Temp"
    return b"\x09\x00\x51\x03" + bytes([len(body)]) + body


def test_shared_record() -> None:
    record = parse_record(event_only_record(b"\x03\x05"))
    assert record
    assert [record.describes(0x20, number) for number in (9, 10, 12, 13)] == [False, True, True, False]
    assert not record.describes(0x22, 10)
    assert [record.sensor_name(number) for number in (10, 11, 12)] == ["Temp5", "Temp6", "Temp7"]
    record = parse_record(event_only_record(b"\x13\x1a"))
    assert record
    assert record.sensor_name(11) == "TempAB"


def test_parse_raises_for_a_short_record() -> None:
    data = platforms.load("m30").sdr
    for record in data:
        if parse_record(record):
            with pytest.raises(ReplyError):
                parse_record(record[:16])
    with pytest.raises(ReplyError):
        parse_record(b"\1\0\x51")
