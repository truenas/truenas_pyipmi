from __future__ import annotations

from truenas_pyipmi.events.generic import GENERIC_EVENTS
from truenas_pyipmi.events.specific import ACPI_POWER_STATES, SPECIFIC_EVENTS

__all__ = (
    "AUXILIARY_LOG_ACTIONS",
    "AUXILIARY_LOG_TYPES",
    "DEACTIVATION_CAUSES",
    "FIRMWARE_ERRORS",
    "FIRMWARE_PROGRESS",
    "FRU_STATE_CAUSES",
    "PEF_ACTIONS",
    "POWER_SUPPLY_ERRORS",
    "RESTART_CAUSES",
    "SLOT_TYPES",
    "VERSION_CHANGES",
    "WATCHDOG_INTERRUPTS",
    "WATCHDOG_USES",
    "data2_text",
    "data3_text",
    "entry",
    "join",
)

# IPMI 2.0 table 42-3, except RESTART_CAUSES, which is from table 28-11.
FIRMWARE_ERRORS = (
    "Unspecified",
    "No system memory is physically installed",
    "No usable system memory",
    "Unrecoverable hard-disk/ATAPI/IDE device failure",
    "Unrecoverable system-board failure",
    "Unrecoverable diskette subsystem failure",
    "Unrecoverable hard-disk controller failure",
    "Unrecoverable PS/2 or USB keyboard failure",
    "Removable boot media not found",
    "Unrecoverable video controller failure",
    "No video device detected",
    "Firmware (BIOS) ROM corruption detected",
    "CPU voltage mismatch",
    "CPU speed matching failure",
)
FIRMWARE_PROGRESS = (
    "Unspecified",
    "Memory initialization",
    "Hard-disk initialization",
    "Secondary processor(s) initialization",
    "User authentication",
    "User-initiated system setup",
    "USB resource configuration",
    "PCI resource configuration",
    "Option ROM initialization",
    "Video initialization",
    "Cache initialization",
    "SM Bus initialization",
    "Keyboard controller initialization",
    "Embedded controller/management controller initialization",
    "Docking station attachment",
    "Enabling docking station",
    "Docking station ejection",
    "Disabling docking station",
    "Calling operating system wake-up vector",
    "Starting operating system boot process",
    "Baseboard or motherboard initialization",
    None,
    "Floppy initialization",
    "Keyboard test",
    "Pointing device test",
    "Primary processor initialization",
)
AUXILIARY_LOG_ACTIONS = (
    "Entry added",
    "Entry added because event did not map to standard IPMI event",
    "Entry added along with one or more corresponding SEL entries",
    "Log cleared",
    "Log disabled",
    "Log enabled",
)
AUXILIARY_LOG_TYPES = ("MCA Log", "OEM 1", "OEM 2")
PEF_ACTIONS = ("Alert", "Power off", "Reset", "Power cycle", "OEM action", "Diagnostic Interrupt (NMI)")
RESTART_CAUSES = (
    "Unknown",
    "Chassis Control command",
    "Reset via pushbutton",
    "Power-up via power pushbutton",
    "Watchdog expiration",
    "OEM",
    "Automatic power-up due to always restore policy",
    "Automatic power-up due to restore previous power state policy",
    "Reset via PEF",
    "Power-cycle via PEF",
    "Soft reset",
    "Power-up via RTC wakeup",
)
SLOT_TYPES = (
    "PCI",
    "Drive Array",
    "External Peripheral Connector",
    "Docking",
    "Other standard internal expansion slot",
    "Slot associated with entity specified by Entity ID for sensor",
    "AdvancedTCA",
    "DIMM/memory device",
    "Fan",
    "PCI Express",
    "SCSI (parallel)",
    "SATA/SAS",
)
WATCHDOG_INTERRUPTS = ("None", "SMI", "NMI", "Messaging Interrupt")
WATCHDOG_USES = (None, "BIOS FRB2", "BIOS/POST", "OS Load", "SMS/OS", "OEM")
VERSION_CHANGES = (
    "Unspecified",
    "Management controller device ID",
    "Management controller firmware revision",
    "Management controller device revision",
    "Management controller manufacturer ID",
    "Management controller IPMI version",
    "Management controller auxiliary firmware ID",
    "Management controller firmware boot block",
    "Other management controller firmware",
    "System firmware (EFI/BIOS) change",
    "SMBIOS change",
    "Operating system change",
    "Operating system loader change",
    "Service or diagnostic partition change",
    "Management software agent change",
    "Management software application change",
    "Management software middleware change",
    "Programmable hardware change",
    "Board/FRU module change",
    "Board/FRU component change",
    "Board/FRU replaced with equivalent version",
    "Board/FRU replaced with newer version",
    "Board/FRU replaced with older version",
    "Board/FRU hardware configuration change",
)
FRU_STATE_CAUSES = (
    "Normal State Change",
    "Change Commanded by software external to FRU",
    "State Change due to operator changing a Handle latch",
    "State Change due to operator pressing the hot swap push button",
    "State Change due to FRU programmatic action",
    "Communication Lost",
    "Communication Lost due to local failure",
    "State Change due to unexpected extraction",
    "State Change due to operator intervention/update",
    "Unable to compute IPMB address",
    "Unexpected Deactivation",
    None,
    None,
    None,
    None,
    "State Change, Cause Unknown",
)
POWER_SUPPLY_ERRORS = (
    "Vendor mismatch",
    "Revision mismatch",
    "Processor missing",
    "Power Supply rating mismatch",
    "Voltage rating mismatch",
)
DEACTIVATION_CAUSES = (
    "Session deactivation cause unspecified",
    "Session deactivated by Close Session command",
    "Session deactivated by timeout",
    "Session deactivated by configuration change",
)


def entry(table: tuple[str | None, ...], index: int) -> str | None:
    """Return the text at `index`, or `None` when the table has no text for it."""
    return table[index] if index < len(table) else None


def join(*parts: str | None) -> str | None:
    """Join the texts that are present."""
    return ", ".join(part for part in parts if part) or None


def data2_text(sensor_type: int, offset: int, data2: int) -> str | None:
    """Return the text for a sensor-specific event data 2 byte, or `None` when table 42-3 has no text for it."""
    match sensor_type, offset:
        case 0x05, 4:
            return f"Network controller {data2}"
        case 0x0F, 0:
            return entry(FIRMWARE_ERRORS, data2)
        case 0x0F, 1 | 2:
            return entry(FIRMWARE_PROGRESS, data2)
        case 0x10, 0:
            return f"Memory module {data2}"
        case 0x10, 1:
            return f"Event type {data2:#04x}"
        case 0x10, 6:
            return f"Processor {data2}"
        case 0x12, 3:
            return join(entry(AUXILIARY_LOG_ACTIONS, data2 >> 4), entry(AUXILIARY_LOG_TYPES, data2 & 0x0F))
        case 0x12, 4:
            return join(*(text for bit, text in enumerate(PEF_ACTIONS) if data2 >> bit & 1))
        case 0x12, 5:
            clock = entry(("SEL Timestamp Clock updated", "SDR Timestamp Clock updated"), data2 & 0x0F)
            return join("Second of pair" if data2 & 0x80 else "First of pair", clock)
        case 0x19, 0:
            text = entry(ACPI_POWER_STATES, data2)
            return f"Requested power state: {text}" if text else None
        case 0x1D, 7:
            return entry(RESTART_CAUSES, data2 & 0x0F)
        case 0x21, _:
            return entry(SLOT_TYPES, data2 & 0x7F)
        case 0x23, _:
            interrupt = entry(WATCHDOG_INTERRUPTS, data2 >> 4)
            use = entry(WATCHDOG_USES, data2 & 0x0F)
            return join(interrupt and f"Interrupt type: {interrupt}", use and f"Timer use: {use}")
        case 0x28, 0 | 4:
            return f"Sensor number {data2}"
        case 0x28, 5:
            device = "Logical FRU device" if data2 & 0x80 else "Device is not a logical FRU device"
            return f"{device}, LUN {data2 >> 3 & 3}, private bus {data2 & 7}"
        case 0x2A, _:
            return f"User ID {data2 & 0x3F}" if data2 & 0x3F else "User ID unspecified"
        case 0x2B, _:
            return entry(VERSION_CHANGES, data2)
        case 0x2C, _:
            previous = entry(SPECIFIC_EVENTS[0x2C], data2 & 0x0F)
            return join(entry(FRU_STATE_CAUSES, data2 >> 4), previous and f"Previous state: {previous}")
    return None


def data3_text(sensor_type: int, offset: int, data2: int, data3: int) -> str | None:
    """Return the text for a sensor-specific event data 3 byte, or `None` when table 42-3 has no text for it."""
    match sensor_type, offset:
        case 0x08, 6:
            return entry(POWER_SUPPLY_ERRORS, data3 & 0x0F)
        case 0x0C, _:
            return f"Memory module {data3}"
        case 0x10, 1:
            if data3 & 0x20:
                return "All events of the type"
            event = entry(GENERIC_EVENTS.get(data2, ()), data3 & 0x0F) or f"Event offset {data3 & 0x0F}"
            return f"{event}, {'assertion' if data3 & 0x10 else 'deassertion'}"
        case 0x10, 5:
            return f"{data3}% full" if data3 <= 100 else None
        case 0x10, 6:
            return "Vendor-specific processor number" if data3 & 0x80 else "Entity Instance number"
        case 0x19, 0:
            text = "Unknown" if data3 == 0x0D else entry(ACPI_POWER_STATES, data3)
            return f"Power state at time of request: {text}" if text else None
        case 0x1D, 7:
            return f"Channel {data3}"
        case 0x21, _:
            return f"Slot/Connector {data3}"
        case 0x28, 5:
            return f"FRU device ID {data3}" if data2 & 0x80 else f"FRU address {data3 & 0xFE:#04x}"
        case 0x2A, _:
            return f"{DEACTIVATION_CAUSES[data3 >> 4 & 3]}, channel {data3 & 0x0F}"
    return None
