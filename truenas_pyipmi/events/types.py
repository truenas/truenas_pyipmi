from __future__ import annotations

__all__ = ("OEM_SENSOR_TYPE", "SENSOR_TYPES", "sensor_type_text")

# IPMI 2.0 table 42-3
SENSOR_TYPES = (
    "Reserved",
    "Temperature",
    "Voltage",
    "Current",
    "Fan",
    "Physical Security",
    "Platform Security Violation Attempt",
    "Processor",
    "Power Supply",
    "Power Unit",
    "Cooling Device",
    "Other Units-based Sensor",
    "Memory",
    "Drive Slot",
    "POST Memory Resize",
    "System Firmware Progress",
    "Event Logging Disabled",
    "Watchdog 1",
    "System Event",
    "Critical Interrupt",
    "Button/Switch",
    "Module/Board",
    "Microcontroller/Coprocessor",
    "Add-in Card",
    "Chassis",
    "Chip Set",
    "Other FRU",
    "Cable/Interconnect",
    "Terminator",
    "System Boot/Restart Initiated",
    "Boot Error",
    "Base OS Boot/Installation Status",
    "OS Stop/Shutdown",
    "Slot/Connector",
    "System ACPI Power State",
    "Watchdog 2",
    "Platform Alert",
    "Entity Presence",
    "Monitor ASIC/IC",
    "LAN",
    "Management Subsystem Health",
    "Battery",
    "Session Audit",
    "Version Change",
    "FRU State",
)
OEM_SENSOR_TYPE = 0xC0


def sensor_type_text(sensor_type: int) -> str:
    """Return the name of a sensor type."""
    if sensor_type < len(SENSOR_TYPES):
        return SENSOR_TYPES[sensor_type]
    return "OEM Reserved" if sensor_type >= OEM_SENSOR_TYPE else "Reserved"
