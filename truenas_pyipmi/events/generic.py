from __future__ import annotations

from types import MappingProxyType

from truenas_pyipmi.events.codes import EventType

__all__ = ("GENERIC_EVENTS",)

# IPMI 2.0 table 42-2. The key is the event type and the position in the tuple is the offset.
GENERIC_EVENTS: MappingProxyType[int, tuple[str, ...]] = MappingProxyType(
    {
        EventType.THRESHOLD: (
            "Lower Non-critical - going low",
            "Lower Non-critical - going high",
            "Lower Critical - going low",
            "Lower Critical - going high",
            "Lower Non-recoverable - going low",
            "Lower Non-recoverable - going high",
            "Upper Non-critical - going low",
            "Upper Non-critical - going high",
            "Upper Critical - going low",
            "Upper Critical - going high",
            "Upper Non-recoverable - going low",
            "Upper Non-recoverable - going high",
        ),
        EventType.USAGE: ("Transition to Idle", "Transition to Active", "Transition to Busy"),
        EventType.STATE: ("State Deasserted", "State Asserted"),
        EventType.PREDICTIVE_FAILURE: ("Predictive Failure deasserted", "Predictive Failure asserted"),
        EventType.LIMIT: ("Limit Not Exceeded", "Limit Exceeded"),
        EventType.PERFORMANCE: ("Performance Met", "Performance Lags"),
        EventType.SEVERITY: (
            "Transition to OK",
            "Transition to Non-critical from OK",
            "Transition to Critical from less severe",
            "Transition to Non-recoverable from less severe",
            "Transition to Non-critical from more severe",
            "Transition to Critical from Non-recoverable",
            "Transition to Non-recoverable",
            "Monitor",
            "Informational",
        ),
        EventType.DEVICE_PRESENCE: ("Device Removed/Device Absent", "Device Inserted/Device Present"),
        EventType.DEVICE_ENABLED: ("Device Disabled", "Device Enabled"),
        EventType.AVAILABILITY: (
            "Transition to Running",
            "Transition to In Test",
            "Transition to Power Off",
            "Transition to On Line",
            "Transition to Off Line",
            "Transition to Off Duty",
            "Transition to Degraded",
            "Transition to Power Save",
            "Install Error",
        ),
        EventType.REDUNDANCY: (
            "Fully Redundant",
            "Redundancy Lost",
            "Redundancy Degraded",
            "Non-redundant: Sufficient Resources from Redundant",
            "Non-redundant: Sufficient Resources from Insufficient Resources",
            "Non-redundant: Insufficient Resources",
            "Redundancy Degraded from Fully Redundant",
            "Redundancy Degraded from Non-redundant",
        ),
        EventType.ACPI_POWER_STATE: ("D0 Power State", "D1 Power State", "D2 Power State", "D3 Power State"),
    }
)
