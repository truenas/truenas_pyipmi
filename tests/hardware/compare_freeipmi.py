from __future__ import annotations

from collections import Counter
import subprocess
import sys
import time

from truenas_pyipmi import sdr, sel
from truenas_pyipmi.sel.records import SYSTEM_EVENT_RECORD
from truenas_pyipmi.transport import open_bmc

IPMI_SEL = (
    "ipmi-sel",
    "-v",
    "--no-header-output",
    "--comma-separated-output",
    "--non-abbreviated-units",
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


def compare_log(fd: int) -> int:
    """Print the differences between the log and `ipmi-sel` and return the number of records that differ."""
    sensors = sdr.read_records(fd)
    start = time.monotonic()
    records = tuple(sel.read_records(fd))
    full = time.monotonic() - start
    lines = subprocess.run(IPMI_SEL, capture_output=True, text=True, check=True).stdout.splitlines()

    start = time.monotonic()
    assert sel.refresh_records(fd, records) is records, "The log changed during the check"
    unchanged = time.monotonic() - start
    start = time.monotonic()
    assert sel.refresh_records(fd, records[:-10] or records[:1]) == records
    print(f"{len(sensors)} sensors, {len(records)} records, read {full:.2f} s, no change {unchanged:.3f} s,", end=" ")
    print(f"10 new records {time.monotonic() - start:.3f} s")

    bad = abs(len(lines) - len(records))
    texts: Counter[tuple[str, str]] = Counter()
    for record, line in zip(records, lines, strict=False):
        if record.record_type != SYSTEM_EVENT_RECORD:
            continue
        item = sel.decode_record(record, sensors)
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
        sys.exit(1 if compare_log(device) else 0)
