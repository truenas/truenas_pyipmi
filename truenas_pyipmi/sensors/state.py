from __future__ import annotations

from enum import IntEnum
from types import MappingProxyType

from truenas_pyipmi.events.codes import EventType
from truenas_pyipmi.events.text import event_text

__all__ = (
    "GENERIC_STATES",
    "OEM_EVENT_TYPES",
    "SPECIFIC_STATES",
    "THRESHOLD_STATUS",
    "State",
    "ThresholdStatus",
    "discrete_events",
    "discrete_state",
    "possible_states",
    "status_events",
    "status_state",
    "threshold_events",
)


class State(IntEnum):
    NOMINAL = 0
    WARNING = 1
    CRITICAL = 2


class ThresholdStatus(IntEnum):
    """The bits of the status of a sensor with thresholds. IPMI 2.0 table 35-15."""

    LOWER_NON_CRITICAL = 0
    LOWER_CRITICAL = 1
    LOWER_NON_RECOVERABLE = 2
    UPPER_NON_CRITICAL = 3
    UPPER_CRITICAL = 4
    UPPER_NON_RECOVERABLE = 5


OEM_EVENT_TYPES = range(0x70, 0x80)

# The lower and the upper thresholds, with the worst one first.
THRESHOLD_STATUS = (
    (
        (ThresholdStatus.LOWER_NON_RECOVERABLE, "At or below lower non-recoverable threshold", State.CRITICAL),
        (ThresholdStatus.LOWER_CRITICAL, "At or below lower critical threshold", State.CRITICAL),
        (ThresholdStatus.LOWER_NON_CRITICAL, "At or below lower non-critical threshold", State.WARNING),
    ),
    (
        (ThresholdStatus.UPPER_NON_RECOVERABLE, "At or above upper non-recoverable threshold", State.CRITICAL),
        (ThresholdStatus.UPPER_CRITICAL, "At or above upper critical threshold", State.CRITICAL),
        (ThresholdStatus.UPPER_NON_CRITICAL, "At or above upper non-critical threshold", State.WARNING),
    ),
)

# The specification does not give a severity to an event, so these tables are a decision of this library. Each value
# has the offsets that are a warning and the offsets that are critical. The other offsets are nominal.
GENERIC_STATES = MappingProxyType(
    {
        0x02: ((), ()),
        0x03: ((1,), ()),
        0x04: ((1,), ()),
        0x05: ((), (1,)),
        0x06: ((1,), ()),
        0x07: ((1, 4, 7), (2, 3, 5, 6)),
        0x08: ((0,), ()),
        0x09: ((), ()),
        0x0A: ((6,), (8,)),
        0x0B: ((2, 3, 4, 6, 7), (1, 5)),
        0x0C: ((), ()),
    }
)
SPECIFIC_STATES = MappingProxyType(
    {
        0x05: ((), (0, 1, 2, 3, 4, 5, 6)),
        0x06: ((), (0, 1, 2, 3, 4, 5)),
        0x07: ((8, 10, 12), (0, 1, 2, 3, 4, 5, 6, 11)),
        0x08: ((2,), (1, 3, 4, 5, 6)),
        0x09: ((2, 3, 7), (4, 5, 6)),
        0x0C: ((0, 5, 9), (1, 2, 3, 4, 7, 10)),
        0x0D: ((2,), (1, 5, 6, 8)),
        0x0F: ((), (0, 1)),
        0x10: ((0, 1, 5, 6), (3, 4)),
        0x11: ((6, 7), (0, 1, 2, 3, 4, 5)),
        0x12: ((), (2,)),
        0x13: ((3, 7, 11), (0, 1, 2, 4, 5, 6, 8, 9, 10)),
        0x14: ((3,), ()),
        0x19: ((), (0, 1)),
        0x1B: ((), (1,)),
        0x1D: ((), ()),
        0x1E: ((4,), (0, 1, 2, 3)),
        0x1F: ((9,), (10,)),
        0x20: ((5,), (0, 1)),
        0x21: ((), (0,)),
        0x22: ((), ()),
        0x23: ((0, 8), (1, 2, 3)),
        0x24: ((), ()),
        0x25: ((1, 2), ()),
        0x27: ((0,), ()),
        0x28: ((0, 1, 2), (3, 4, 5)),
        0x29: ((0,), (1,)),
        0x2A: ((2, 3), ()),
        0x2B: ((), (2, 3, 4, 5)),
        0x2C: ((), (7,)),
    }
)


def threshold_events(status: int) -> list[tuple[str, State]]:
    """Return the worst lower event and the worst upper event of a threshold sensor."""
    active = (next((item for item in side if status >> item[0] & 1), None) for side in THRESHOLD_STATUS)
    return [(text, state) for _, text, state in filter(None, active)]


def discrete_events(sensor_type: int, event_type: int, status: int) -> list[tuple[int, str | None]]:
    """Return the offset and the text of each active event of a discrete sensor."""
    return [(offset, event_text(sensor_type, event_type, offset)) for offset in range(15) if status >> offset & 1]


def possible_states(sensor_type: int, event_type: int, readable_states: int) -> int:
    """Return the bits of the status of a discrete sensor that can have a meaning.

    A record can leave out a state that its sensor has, so this also has each event that the specification has. The
    specification does not have the events of an OEM event type, so all their bits stay.
    """
    if event_type in OEM_EVENT_TYPES:
        return 0x7FFF
    events = discrete_events(sensor_type, event_type, 0x7FFF)
    return readable_states | sum(1 << offset for offset, text in events if text)


def discrete_state(sensor_type: int, event_type: int, offset: int) -> State:
    table = SPECIFIC_STATES if event_type == EventType.SENSOR_SPECIFIC else GENERIC_STATES
    warning, critical = table.get(sensor_type if event_type == EventType.SENSOR_SPECIFIC else event_type, ((), ()))
    if offset in critical:
        return State.CRITICAL
    return State.WARNING if offset in warning else State.NOMINAL


def status_events(sensor_type: int, event_type: int, status: int) -> tuple[str, ...]:
    """Return the texts of the active events of a sensor."""
    if event_type == EventType.THRESHOLD:
        return tuple(text for text, _ in threshold_events(status))
    if event_type in OEM_EVENT_TYPES:
        return (f"OEM state {status:#06x}",) if status else ()
    events = discrete_events(sensor_type, event_type, status)
    return tuple(text or f"Event offset {offset:#04x}" for offset, text in events)


def status_state(sensor_type: int, event_type: int, status: int) -> State | None:
    """Return the worst state of the active events of a sensor.

    The state is `None` when no known event is bad and the sensor has an event that the specification does not have.
    """
    if event_type == EventType.THRESHOLD:
        return max((state for _, state in threshold_events(status)), default=State.NOMINAL)
    if event_type in OEM_EVENT_TYPES:
        return None
    events = discrete_events(sensor_type, event_type, status)
    states = [discrete_state(sensor_type, event_type, offset) for offset, text in events if text]
    worst = max(states, default=State.NOMINAL)
    if worst == State.NOMINAL and len(states) < len(events):
        return None
    return worst
