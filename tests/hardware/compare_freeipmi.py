from __future__ import annotations

from collections import Counter
import subprocess
import sys
import time

from truenas_pyipmi import bmc, lan, sdr, sel, sensors
from truenas_pyipmi.constants import BMC_ADDRESS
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


RESTORE_POLICIES = {
    bmc.RestorePolicy.STAY_OFF: "Always off",
    bmc.RestorePolicy.PREVIOUS_STATE: "Restore",
    bmc.RestorePolicy.POWER_ON: "Always on",
    bmc.RestorePolicy.UNKNOWN: "unknown",
}
# FreeIPMI shows only the first of these events that is set.
POWER_EVENTS = (
    (bmc.PowerEvent.AC_FAILED, "ac failed"),
    (bmc.PowerEvent.OVERLOAD, "power down due to power overload"),
    (bmc.PowerEvent.INTERLOCK, "power down due to Activation of interlock switch"),
    (bmc.PowerEvent.POWER_FAULT, "power down due to power fault"),
    (bmc.PowerEvent.ON_BY_IPMI, "power on via ipmi command"),
)
IP_SOURCES = {
    lan.IpSource.UNSPECIFIED: "Unspecified",
    lan.IpSource.STATIC: "Static",
    lan.IpSource.DHCP: "Use_DHCP",
    lan.IpSource.BIOS: "Use_BIOS",
    lan.IpSource.OTHER: "Use_Others",
}
IDENTIFY_STATES = {
    bmc.IdentifyState.OFF: "off",
    bmc.IdentifyState.TIMED: "Timed on",
    bmc.IdentifyState.ON: "Indefinite on",
}


def run_tool(*command: str) -> dict[str, str]:
    """Run a FreeIPMI tool that prints one name and value on each line."""
    lines = subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()
    pairs = (line.split(":", 1) for line in lines if line.strip())
    return {name.strip(): value.strip() for name, value in pairs}


def device_fields(info: bmc.DeviceInfo) -> dict[str, str]:
    support = {
        "Sensor Device": bmc.DeviceSupport.SENSORS,
        "SDR Repository Device": bmc.DeviceSupport.SDR_REPOSITORY,
        "SEL Device": bmc.DeviceSupport.SEL,
        "FRU Inventory Device": bmc.DeviceSupport.FRU_INVENTORY,
        "IPMB Event Receiver": bmc.DeviceSupport.IPMB_EVENT_RECEIVER,
        "IPMB Event Generator": bmc.DeviceSupport.IPMB_EVENT_GENERATOR,
        "Bridge": bmc.DeviceSupport.BRIDGE,
        "Chassis Device": bmc.DeviceSupport.CHASSIS,
    }
    fields = {
        "Device ID": str(info.device_id),
        "Device Revision": str(info.device_revision),
        "Device SDRs": "supported" if info.device_sdrs else "unsupported",
        "Firmware Revision": info.firmware_version,
        "Device Available": "yes" if info.available else "no",
        "IPMI Version": info.ipmi_version,
        "Manufacturer ID": str(info.manufacturer_id),
        "Product ID": str(info.product_id),
    }
    fields |= {name: "supported" if flag in info.support else "unsupported" for name, flag in support.items()}
    if info.auxiliary_firmware is not None:
        # FreeIPMI shows these bytes in the opposite order.
        fields["Auxiliary Firmware Revision Information"] = f"{info.auxiliary_firmware[::-1].hex().upper()}h"
    return fields


def chassis_fields(status: bmc.ChassisStatus) -> dict[str, str]:
    def fault(value: bool) -> str:
        return "true" if value else "false"

    def active(value: bool) -> str:
        return "active" if value else "inactive"

    fields = {
        "System Power": "on" if status.power_on else "off",
        "Power overload": fault(status.power_overload),
        "Interlock": active(status.interlock),
        "Power fault": fault(status.power_fault),
        "Power control fault": fault(status.power_control_fault),
        "Power restore policy": RESTORE_POLICIES[status.restore_policy],
        "Last Power Event": next((text for flag, text in POWER_EVENTS if flag in status.last_power_event), "unknown"),
        "Chassis intrusion": active(status.intrusion),
        "Front panel lockout": active(status.front_panel_lockout),
        "Drive Fault": fault(status.drive_fault),
        "Cooling/fan fault": fault(status.fan_fault),
    }
    if status.identify is not None:
        fields["Chassis Identify state"] = IDENTIFY_STATES[status.identify]
    if status.buttons:
        for button in ("Power off", "Reset", "Diagnostic interrupt", "Standby"):
            name = button.lower().replace(" ", "_")
            # FreeIPMI writes this one name in two ways.
            title = "Diagnostic Interrupt" if name == "diagnostic_interrupt" else button
            disabled = getattr(status.buttons, f"{name}_disabled")
            allowed = getattr(status.buttons, f"{name}_disable_allowed")
            fields[f"{title} button"] = "disabled" if disabled else "enabled"
            fields[f"{button} button disable"] = "allowed" if allowed else "unallowed"
    return fields


def compare_bmc(fd: int) -> int:
    """Print the differences with `bmc-info` and `ipmi-chassis` and return the number of fields that differ."""
    start = time.monotonic()
    ours = device_fields(bmc.read_device(fd)) | chassis_fields(bmc.read_chassis(fd))
    our_time = time.monotonic() - start
    start = time.monotonic()
    theirs = run_tool("bmc-info", "--get-device-id") | run_tool("ipmi-chassis", "--get-chassis-status")
    tool_time = time.monotonic() - start
    # FreeIPMI adds the name of the manufacturer and a reason to these values.
    theirs["Manufacturer ID"] = theirs["Manufacturer ID"].rsplit("(", 1)[-1].rstrip(")")
    theirs["Device Available"] = theirs["Device Available"].split(" ", 1)[0]
    different = [name for name in sorted(ours.keys() | theirs.keys()) if ours.get(name) != theirs.get(name)]
    for name in different:
        print("DIFFERENT", name, ours.get(name), theirs.get(name))
    print(f"{len(ours)} BMC fields, {len(different)} differ, read {our_time:.3f} s, tools {tool_time:.2f} s")
    return len(different)


def tool_channels() -> tuple[int, ...]:
    lines = subprocess.run(("bmc-info", "--get-channel-info"), capture_output=True, text=True, check=True).stdout
    channels = []
    number = -1
    for line in lines.splitlines():
        name, _, value = line.partition(":")
        if name.strip() == "Channel Number":
            number = int(value)
        elif name.strip() == "Medium Type" and value.strip() == "802.3 LAN":
            channels.append(number)
    return tuple(channels)


def tool_config(channel: int) -> dict[str, str]:
    section = "Lan_Conf" if channel == 1 else f"Lan_Conf_Channel_{channel}"
    # On an F60 this gives the correct output and the exit status 1.
    command = ("ipmi-config", "--checkout", f"--section={section}", "--verbose")
    lines = subprocess.run(command, capture_output=True, text=True).stdout.splitlines()
    pairs = (line.split() for line in lines if line.startswith("\t") and not line.startswith("\t#"))
    return {pair[0]: pair[1] for pair in pairs}


def config_fields(config: lan.LanConfig) -> dict[str, str]:
    values = {
        "IP_Address_Source": None if config.ip_source is None else IP_SOURCES[config.ip_source],
        "IP_Address": config.ip_address,
        "MAC_Address": config.mac_address.upper(),
        "Subnet_Mask": config.subnet_mask,
        "Default_Gateway_IP_Address": config.default_gateway,
        "Default_Gateway_MAC_Address": config.default_gateway_mac and config.default_gateway_mac.upper(),
        "Backup_Gateway_IP_Address": config.backup_gateway,
        "Backup_Gateway_MAC_Address": config.backup_gateway_mac and config.backup_gateway_mac.upper(),
        "Vlan_id": config.vlan_id,
        "Vlan_Id_Enable": None if config.vlan_enabled is None else "Yes" if config.vlan_enabled else "No",
        "Vlan_Priority": config.vlan_priority,
    }
    return {name: str(value) for name, value in values.items() if value is not None}


def compare_lan(fd: int) -> int:
    """Print the differences with `bmc-info` and `ipmi-config` and return the number of differences."""
    start = time.monotonic()
    ours = {channel: config_fields(lan.read_config(fd, channel)) for channel in lan.read_channels(fd)}
    our_time = time.monotonic() - start
    start = time.monotonic()
    theirs = {channel: tool_config(channel) for channel in tool_channels()}
    tool_time = time.monotonic() - start
    if ours.keys() != theirs.keys():
        print("DIFFERENT channels", tuple(ours), tuple(theirs))
        return 1
    bad = 0
    for channel, fields in ours.items():
        for name in sorted(fields.keys() | theirs[channel].keys()):
            if fields.get(name) != theirs[channel].get(name):
                bad += 1
                print("DIFFERENT channel", channel, name, fields.get(name), theirs[channel].get(name))
    print(f"LAN channels {tuple(ours)}, {sum(map(len, ours.values()))} fields, {bad} differ,", end=" ")
    print(f"read {our_time:.3f} s, tools {tool_time:.2f} s")
    return bad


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
        # FreeIPMI can use the name of a BMC sensor with the same number for the event of a different controller.
        their_name = name if record.data[7] == BMC_ADDRESS else item.sensor_name
        theirs = (record_id, their_name, TYPE_NAMES.get(kind, kind), direction)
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
        failed = compare_bmc(device) + compare_lan(device) + compare_sensors(device)
        if "--sensors" not in sys.argv:
            failed += compare_log(device)
    sys.exit(1 if failed else 0)
