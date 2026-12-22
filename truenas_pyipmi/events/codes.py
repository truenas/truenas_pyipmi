from __future__ import annotations

from enum import IntEnum

__all__ = (
    "CableEvent",
    "EventType",
    "FirmwareEvent",
    "MemoryEvent",
    "PowerSupplyEvent",
    "PowerUnitEvent",
    "ProcessorEvent",
    "RedundancyEvent",
    "SensorType",
    "SystemEvent",
)


class EventType(IntEnum):
    """The kind of the events of a sensor. IPMI 2.0 tables 42-1 and 42-2."""

    THRESHOLD = 0x01
    USAGE = 0x02
    STATE = 0x03
    PREDICTIVE_FAILURE = 0x04
    LIMIT = 0x05
    PERFORMANCE = 0x06
    SEVERITY = 0x07
    DEVICE_PRESENCE = 0x08
    DEVICE_ENABLED = 0x09
    AVAILABILITY = 0x0A
    REDUNDANCY = 0x0B
    ACPI_POWER_STATE = 0x0C
    # The sensor type decides the meaning of the offset.
    SENSOR_SPECIFIC = 0x6F


class SensorType(IntEnum):
    """What a sensor measures. IPMI 2.0 table 42-3."""

    RESERVED = 0x00
    TEMPERATURE = 0x01
    VOLTAGE = 0x02
    CURRENT = 0x03
    FAN = 0x04
    PHYSICAL_SECURITY = 0x05
    PLATFORM_SECURITY = 0x06
    PROCESSOR = 0x07
    POWER_SUPPLY = 0x08
    POWER_UNIT = 0x09
    COOLING_DEVICE = 0x0A
    OTHER_UNITS = 0x0B
    MEMORY = 0x0C
    DRIVE_SLOT = 0x0D
    POST_MEMORY_RESIZE = 0x0E
    SYSTEM_FIRMWARE = 0x0F
    EVENT_LOGGING = 0x10
    WATCHDOG_1 = 0x11
    SYSTEM_EVENT = 0x12
    CRITICAL_INTERRUPT = 0x13
    BUTTON = 0x14
    MODULE = 0x15
    MICROCONTROLLER = 0x16
    ADD_IN_CARD = 0x17
    CHASSIS = 0x18
    CHIP_SET = 0x19
    OTHER_FRU = 0x1A
    CABLE = 0x1B
    TERMINATOR = 0x1C
    SYSTEM_BOOT = 0x1D
    BOOT_ERROR = 0x1E
    OS_BOOT = 0x1F
    OS_STOP = 0x20
    SLOT = 0x21
    ACPI_POWER_STATE = 0x22
    WATCHDOG_2 = 0x23
    PLATFORM_ALERT = 0x24
    ENTITY_PRESENCE = 0x25
    MONITOR_ASIC = 0x26
    LAN = 0x27
    MANAGEMENT_SUBSYSTEM = 0x28
    BATTERY = 0x29
    SESSION_AUDIT = 0x2A
    VERSION_CHANGE = 0x2B
    FRU_STATE = 0x2C


class RedundancyEvent(IntEnum):
    """The offsets of `EventType.REDUNDANCY`. IPMI 2.0 table 42-2."""

    FULLY_REDUNDANT = 0
    LOST = 1
    DEGRADED = 2
    SUFFICIENT_FROM_REDUNDANT = 3
    SUFFICIENT_FROM_INSUFFICIENT = 4
    INSUFFICIENT = 5
    DEGRADED_FROM_FULLY_REDUNDANT = 6
    DEGRADED_FROM_NON_REDUNDANT = 7


# The offsets of `EventType.SENSOR_SPECIFIC` for the sensor types that report a hardware failure. IPMI 2.0 table 42-3.


class ProcessorEvent(IntEnum):
    IERR = 0
    THERMAL_TRIP = 1
    FRB1_FAILURE = 2
    FRB2_FAILURE = 3
    FRB3_FAILURE = 4
    CONFIGURATION_ERROR = 5
    UNCORRECTABLE_ERROR = 6
    PRESENCE = 7
    DISABLED = 8
    TERMINATOR_PRESENCE = 9
    THROTTLED = 10
    UNCORRECTABLE_MACHINE_CHECK = 11
    CORRECTABLE_MACHINE_CHECK = 12


class PowerSupplyEvent(IntEnum):
    PRESENCE = 0
    FAILURE = 1
    PREDICTIVE_FAILURE = 2
    INPUT_LOST = 3
    INPUT_LOST_OR_OUT_OF_RANGE = 4
    INPUT_OUT_OF_RANGE = 5
    CONFIGURATION_ERROR = 6
    INACTIVE = 7


class PowerUnitEvent(IntEnum):
    POWER_OFF = 0
    POWER_CYCLE = 1
    POWER_DOWN_240VA = 2
    INTERLOCK_POWER_DOWN = 3
    INPUT_LOST = 4
    SOFT_POWER_CONTROL_FAILURE = 5
    FAILURE = 6
    PREDICTIVE_FAILURE = 7


class MemoryEvent(IntEnum):
    CORRECTABLE_ERROR = 0
    UNCORRECTABLE_ERROR = 1
    PARITY = 2
    SCRUB_FAILED = 3
    DEVICE_DISABLED = 4
    CORRECTABLE_ERROR_LIMIT = 5
    PRESENCE = 6
    CONFIGURATION_ERROR = 7
    SPARE = 8
    THROTTLED = 9
    CRITICAL_OVERTEMPERATURE = 10


class FirmwareEvent(IntEnum):
    ERROR = 0
    HANG = 1
    PROGRESS = 2


class SystemEvent(IntEnum):
    RECONFIGURED = 0
    OEM_BOOT = 1
    UNDETERMINED_HARDWARE_FAILURE = 2
    AUXILIARY_LOG_ENTRY = 3
    PEF_ACTION = 4
    CLOCK_SYNC = 5


class CableEvent(IntEnum):
    CONNECTED = 0
    CONFIGURATION_ERROR = 1
