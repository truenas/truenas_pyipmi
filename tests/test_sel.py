from __future__ import annotations

from datetime import datetime

from conftest import FakeBmc
from fake_storage import FakeStorage, event
import platforms
import pytest

from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.sdr.records import SensorRecord, parse_record
from truenas_pyipmi.sel import (
    SelEvent,
    SelRecord,
    clear_log,
    decode_record,
    read_allocation,
    read_info,
    read_records,
    refresh_records,
)


@pytest.fixture
def storage(bmc: FakeBmc) -> FakeStorage:
    fake = FakeStorage(bmc)
    fake.sel = [event(number) for number in range(100, 120)]
    return fake


def read_all(storage: FakeStorage) -> tuple[SelRecord, ...]:
    records = tuple(read_records(storage.bmc.fd))
    storage.bmc.requests.clear()
    return records


def data_of(records: tuple[SelRecord, ...]) -> list[bytes]:
    return [record.data for record in records]


def test_read_records(storage: FakeStorage) -> None:
    assert data_of(tuple(read_records(storage.bmc.fd))) == storage.sel
    assert data_of(tuple(read_records(storage.bmc.fd, 115))) == storage.sel[15:]


def test_read_records_of_an_empty_log(storage: FakeStorage) -> None:
    storage.sel = []
    assert tuple(read_records(storage.bmc.fd)) == ()
    assert refresh_records(storage.bmc.fd, ()) == ()


def test_read_records_stops_when_the_log_makes_a_loop(storage: FakeStorage) -> None:
    storage.sel += [storage.sel[3], storage.sel[4]]
    with pytest.raises(ReplyError):
        list(read_records(storage.bmc.fd))


def test_refresh_reads_two_records_when_nothing_changed(storage: FakeStorage) -> None:
    records = read_all(storage)
    assert refresh_records(storage.bmc.fd, records) is records
    assert storage.sel_reads() == 2


def test_refresh_reads_only_the_new_records(storage: FakeStorage) -> None:
    records = read_all(storage)
    storage.sel += [event(120), event(121)]
    assert data_of(refresh_records(storage.bmc.fd, records)) == storage.sel
    assert storage.sel_reads() == 4


def test_refresh_drops_the_records_that_the_bmc_overwrote(storage: FakeStorage) -> None:
    records = read_all(storage)
    storage.sel = [*storage.sel[3:], event(120), event(121), event(1)]
    assert data_of(refresh_records(storage.bmc.fd, records)) == storage.sel
    assert storage.sel_reads() == 5


def test_refresh_drops_old_records_when_the_log_has_no_new_records(storage: FakeStorage) -> None:
    records = read_all(storage)
    del storage.sel[:2]
    assert data_of(refresh_records(storage.bmc.fd, records)) == storage.sel


@pytest.mark.parametrize(
    "log",
    [
        [],
        [event(1), event(2)],
        # The BMC gave the same record IDs to other events after the erase.
        [event(number, 1_800_000_000) for number in range(100, 125)],
        [event(90, 1_800_000_000), *[event(number) for number in range(110, 120)]],
        [*[event(number) for number in range(100, 119)], event(119, 1_800_000_000)],
    ],
)
def test_refresh_reads_the_log_again_after_an_erase(storage: FakeStorage, log: list[bytes]) -> None:
    records = read_all(storage)
    storage.sel = log
    assert data_of(refresh_records(storage.bmc.fd, records)) == log


@pytest.mark.parametrize("code", [0x81, 0xC0])
def test_refresh_does_not_read_the_log_again_when_the_bmc_is_busy(storage: FakeStorage, code: int) -> None:
    records = read_all(storage)
    storage.bmc.replies[(0x0A, 0x43, b"\0\0\x77\0\0\xff")] = bytes([code])
    with pytest.raises(CompletionError):
        refresh_records(storage.bmc.fd, records)
    assert storage.sel_reads() == 1


@pytest.mark.parametrize("rivals", [0, 3])
def test_clear_log(storage: FakeStorage, monkeypatch: pytest.MonkeyPatch, rivals: int) -> None:
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    storage.rivals = rivals
    clear_log(storage.bmc.fd)
    assert storage.sel == []
    assert storage.erasing == -1


def test_clear_log_raises_when_the_erase_does_not_complete(storage: FakeStorage) -> None:
    storage.erase_polls = 1_000_000
    with pytest.raises(BmcTimeoutError):
        clear_log(storage.bmc.fd, timeout=0.25)


@pytest.mark.parametrize("command", [0x40, 0x42, 0x47])
@pytest.mark.parametrize("code", [0x81, 0xC0, 0xC3])
def test_clear_log_waits_while_the_bmc_is_not_ready(storage: FakeStorage, clock: None, command: int, code: int) -> None:
    storage.refusals[command] = [code] * 3
    clear_log(storage.bmc.fd)
    assert storage.sel == []
    assert storage.erasing == -1


def test_clear_log_continues_when_the_bmc_is_busy_after_the_start(storage: FakeStorage, clock: None) -> None:
    handle = storage.handle

    def busy_after_start(netfn: int, command: int, data: bytes) -> bytes:
        reply = handle(netfn, command, data)
        if data[-1:] == b"\xaa":
            storage.refusals = {0x42: [0xC0], 0x47: [0xC0]}
        return reply

    storage.bmc.handler = busy_after_start
    clear_log(storage.bmc.fd)
    assert storage.erasing == -1


def test_clear_log_raises_when_the_bmc_refuses(storage: FakeStorage, clock: None) -> None:
    storage.refusals[0x47] = [0xD4]
    with pytest.raises(CompletionError):
        clear_log(storage.bmc.fd)


def test_clear_log_waits_for_a_slow_start_of_the_erase(storage: FakeStorage, clock: None) -> None:
    storage.erase_time = 12
    clear_log(storage.bmc.fd)
    assert storage.erasing == -1
    storage.erasing = None
    with pytest.raises(BmcTimeoutError):
        clear_log(storage.bmc.fd, timeout=11)


def test_read_info(bmc: FakeBmc) -> None:
    bmc.replies[(0x0A, 0x40, b"")] = b"\0" + platforms.load("r20").sel_info
    info = read_info(bmc.fd)
    assert (info.version, info.entries, info.free_bytes, info.last_erase) == ("1.5", 512, 0, 0)
    assert (info.overflow, info.delete_supported, info.partial_add_supported) == (True, False, False)
    assert (info.reserve_supported, info.allocation_supported) == (True, True)
    bmc.replies[(0x0A, 0x40, b"")] = b"\0\x51\0"
    with pytest.raises(ReplyError):
        read_info(bmc.fd)


def test_read_allocation(bmc: FakeBmc) -> None:
    bmc.replies[(0x0A, 0x41, b"")] = b"\0" + platforms.load("m30").sel_allocation
    allocation = read_allocation(bmc.fd)
    assert (allocation.units, allocation.unit_bytes, allocation.free_units) == (512, 20, 486)
    assert (allocation.largest_free_block, allocation.largest_record) == (486, 20)
    bmc.replies[(0x0A, 0x41, b"")] = b"\0\0"
    with pytest.raises(ReplyError):
        read_allocation(bmc.fd)


def test_record_raises_for_a_wrong_length() -> None:
    with pytest.raises(ReplyError):
        SelRecord(event(1)[:15])


def decode_platform(name: str) -> dict[int, SelEvent]:
    platform = platforms.load(name)
    sensors = [record for data in platform.sdr if (record := parse_record(data))]
    return {item.record_id: item for data in platform.sel for item in [decode_record(SelRecord(data), sensors)]}


@pytest.mark.parametrize("name", platforms.NAMES)
def test_decode_gives_a_name_to_the_type_of_each_platform_event(name: str) -> None:
    for item in decode_platform(name).values():
        assert item.sensor_type_name
        assert item.text


def test_decode_system_event() -> None:
    item = decode_platform("m30")[23]
    assert item == SelEvent(
        record_id=23,
        time=datetime(2024, 10, 10, 13, 6, 14),
        text="Power Supply Failure detected",
        sensor_name="PS2 Status",
        sensor_type_name="Power Supply",
        asserted=False,
        sensor_type=0x08,
        event_type=0x6F,
        offset=1,
    )


def test_decode_does_not_use_the_name_of_a_sensor_of_a_different_controller() -> None:
    # The controller 0x40 of the R60 has its own sensors for the drive slots, and the BMC also has a sensor 1.
    events = [item for item in decode_platform("r60").values() if item.sensor_type_name == "Drive Slot"]
    assert {item.sensor_name for item in events} == {f"Sensor #{number}" for number in range(1, 13)}
    sensors = [record for data in platforms.load("r60").sdr if (record := parse_record(data))]
    assert next(record.name for record in sensors if record.sensor_number == 1) == "CPU0_TEMP"


def decode(data: str, sensors: tuple[SensorRecord, ...] = (), timestamp: int = 1_793_145_726) -> SelEvent:
    return decode_record(SelRecord(event(7, timestamp, data)), sensors)


def test_decode_event_that_the_specification_does_not_have() -> None:
    item = decode("200004c8ff6fa0ffff")
    assert (item.sensor_name, item.sensor_type_name, item.text) == ("Sensor #255", "OEM Reserved", "Event offset 0x00")
    assert item.details == ()


@pytest.mark.parametrize("timestamp", [0, 0x20000000, 0xFFFFFFFF])
def test_decode_event_from_before_the_clock_was_set(timestamp: int) -> None:
    assert decode("200004c8ff6fa0ffff", timestamp=timestamp).time is None


def test_decode_threshold_event_has_the_reading_and_the_threshold() -> None:
    fan = next(record for data in platforms.load("m30").sdr if (record := parse_record(data)) and record.name == "FAN1")
    data = f"20000404{fan.sensor_number:02x}01520305"
    assert decode(data, (fan,)).details == ("Sensor reading 300.00 RPM", "Threshold 500.00 RPM")
    assert decode(data).details == ("Sensor reading 0x03", "Threshold 0x05")
    assert decode(data, (fan,)).text == "Lower Critical - going low"


@pytest.mark.parametrize(
    ("data", "details"),
    [
        ("20000408c56f360100", ("Vendor mismatch",)),
        ("20000408c56f36ff09", ("Event data 3 0x09",)),
        ("20000408c56f310000", ("Event data 3 0x00",)),
        ("20000408c56fa15a01", ("OEM data 2 0x5a", "OEM data 3 0x01")),
        ("20000408c56fa1ffff", ()),
        ("20000408c56f011122", ()),
        ("200004010107420100", ("Previous state Transition to Non-critical from OK, Severity Transition to OK",)),
        ("200004010107422fff", ("Severity Transition to Critical from less severe",)),
        ("20000401010742ffff", ()),
        ("200004010103c10500", ("Event data 2 0x05",)),
        ("20000412ff6fc309ff", ("Entry added",)),
        ("20000412ff6fc40aff", ("Power off, Power cycle",)),
        ("20000412ff6fc581ff", ("Second of pair, SDR Timestamp Clock updated",)),
        ("20000423ff6fc0f1ff", ("Timer use: BIOS FRB2",)),
        ("20000410ff6ff10129", ("Event type 0x01", "All events of the type")),
        ("20000410ff6ff10112", ("Event type 0x01", "Lower Critical - going low, assertion")),
        ("20000428ff6ff58007", ("Logical FRU device, LUN 0, private bus 0", "FRU device ID 7")),
        ("2000042aff6ff10223", ("User ID 2", "Session deactivated by timeout, channel 3")),
        ("2000042cff6fc451ff", ("Communication Lost, Previous state: FRU Inactive",)),
    ],
)
def test_decode_details(data: str, details: tuple[str, ...]) -> None:
    assert decode(data).details == details


def test_decode_oem_records() -> None:
    data = event(7)
    item = decode_record(SelRecord(data[:2] + b"\xc1" + data[3:]), ())
    assert (item.time, item.asserted) == (datetime(2026, 10, 28, 0, 2, 6), None)
    assert item.text == "Record type 0xc1 with data 20 00 04 c8 ff 6f a0 ff ff"
    item = decode_record(SelRecord(data[:2] + b"\xe0" + data[3:]), ())
    assert item.time is None
    assert item.text == "Record type 0xe0 with data 7e 3b e1 6a 20 00 04 c8 ff 6f a0 ff ff"
