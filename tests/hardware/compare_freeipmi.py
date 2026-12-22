from __future__ import annotations

from collections import Counter
import subprocess
import sys
import time

from truenas_pyipmi import sdr, sel, sensors
from truenas_pyipmi.sel.records import SYSTEM_EVENT_RECORD
from truenas_pyipmi.transport import open_bmc

IPMI_SEL = (
    "ipmi-sel",
    "-v",
    "--no-header-output",
    "--comma-separated-output",
    "--non-abbreviated-units",
)
IPMI_SENSORS = (
    "ipmi-sensors",
    "--comma-separated",
    "--no-header-output",
    "--non-abbreviated-units",
    "--output-sensor-state",
    "--output-sensor-thresholds",
)
# FreeIPMI uses its own names for these sensor types.
TYPE_NAMES = {
    "System Boot Initiated": "System Boot/Restart Initiated",
    "OS Boot": "Base OS Boot/Installation Status",
    "OS Critical Stop": "OS Stop/Shutdown",
    "Other Fru": "Other FRU",
    "Add In Card": "Add-in Card",
    "Other Units Based Sensor": "Other Units-based Sensor",
}


def number(text: str) -> float | None:
    return None if text == "N/A" else float(text)


def close(first: float | None, second: float | None) -> bool:
    """Compare two numbers. FreeIPMI rounds to two decimals and rounds some numbers down."""
    if first is None or second is None:
        return first is second
    return abs(first - second) < 0.0101


def compare_sensors(fd: int) -> int:
    """Print the differences between the sensors and `ipmi-sensors` and return the number of sensors that differ."""
    records = sdr.read_records(fd)
    start = time.monotonic()
    limits = sensors.read_thresholds(fd, records)
    limits_time = time.monotonic() - start
    start = time.monotonic()
    before = sensors.read_sensors(fd, records)
    readings_time = time.monotonic() - start
    start = time.monotonic()
    lines = subprocess.run(IPMI_SENSORS, capture_output=True, text=True, check=True).stdout.splitlines()
    tool_time = time.monotonic() - start
    after = sensors.read_sensors(fd, records)
    print(f"{len(before)} sensors, readings {readings_time:.2f} s, thresholds {limits_time:.2f} s,", end=" ")
    print(f"ipmi-sensors {tool_time:.2f} s")

    bad = abs(len(lines) - len(before))
    moved = 0
    texts: Counter[tuple[str, str]] = Counter()
    for first, second, line in zip(before, after, lines, strict=False):
        record_id, name, kind, state, value, unit, *thresholds, events = line.split(",", 12)
        limit = limits.get(first.record_id)
        ours = (
            limit
            and (
                limit.lower_non_recoverable,
                limit.lower_critical,
                limit.lower_non_critical,
                limit.upper_non_critical,
                limit.upper_critical,
                limit.upper_non_recoverable,
            )
        ) or (None,) * 6
        same = (str(first.record_id), first.name, first.sensor_type_name) == (
            record_id,
            name,
            TYPE_NAMES.get(kind, kind),
        )
        same &= all(map(close, ours, map(number, thresholds)))
        same &= (first.value is None) == (value == "N/A") and (first.status is None) == (events == "N/A")
        same &= unit in ("N/A", first.unit)
        if not same:
            bad += 1
            print("DIFFERENT", first, limit, line)
        elif not close(first.value, number(value)) and not close(second.value, number(value)):
            moved += 1
        our_state = "N/A" if first.state is None else first.state.name.capitalize()
        our_text = f"{our_state} {', '.join(first.events) or 'OK'}"
        if (first.status, our_text) != (None, "N/A OK") and our_text != f"{state} {events.strip(chr(39))}":
            texts[(our_text, f"{state} {events}")] += 1
    print(f"{bad} sensors differ, {moved} readings changed during the check, {len(texts)} states or texts differ")
    for (our_text, text), count in texts.most_common(40):
        print(f"  {count:5} {our_text!r} for {text!r}")
    return bad


def compare_log(fd: int) -> int:
    """Print the differences between the log and `ipmi-sel` and return the number of records that differ."""
    sensor_records = sdr.read_records(fd)
    start = time.monotonic()
    records = tuple(sel.read_records(fd))
    full = time.monotonic() - start
    lines = subprocess.run(IPMI_SEL, capture_output=True, text=True, check=True).stdout.splitlines()

    start = time.monotonic()
    assert sel.refresh_records(fd, records) is records, "The log changed during the check"
    unchanged = time.monotonic() - start
    start = time.monotonic()
    assert sel.refresh_records(fd, records[:-10] or records[:1]) == records
    print(f"{len(records)} records, read {full:.2f} s, no change {unchanged:.3f} s,", end=" ")
    print(f"10 new records {time.monotonic() - start:.3f} s")

    bad = abs(len(lines) - len(records))
    texts: Counter[tuple[str, str]] = Counter()
    for record, line in zip(records, lines, strict=False):
        if record.record_type != SYSTEM_EVENT_RECORD:
            continue
        item = sel.decode_record(record, sensor_records)
        record_id, date, clock, name, kind, direction, text = line.split(",", 6)
        theirs = (record_id, name, TYPE_NAMES.get(kind, kind), direction)
        ours = (
            str(item.record_id),
            item.sensor_name,
            item.sensor_type_name,
            "Assertion Event" if item.asserted else "Deassertion Event",
        )
        same_time = date in ("PostInit", "Unspec.")
        if item.time:
            same_time = (item.time.strftime("%b-%d-%Y"), item.time.strftime("%H:%M:%S")) == (date, clock)
        if ours != theirs or not same_time:
            bad += 1
            print("DIFFERENT", ours, item.time, theirs, date, clock)
        our_text = " ; ".join((item.text, *item.details))
        if our_text != text:
            texts[(our_text, text)] += 1
    print(f"{bad} records differ, {len(texts)} texts differ")
    for (our_text, text), count in texts.most_common(40):
        print(f"  {count:5} {our_text!r} for {text!r}")
    return bad


if __name__ == "__main__":
    with open_bmc() as device:
        failed = compare_sensors(device)
        if "--sensors" not in sys.argv:
            failed += compare_log(device)
    sys.exit(1 if failed else 0)
