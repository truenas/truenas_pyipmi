from __future__ import annotations

from truenas_pyipmi.events.codes import EventType
from truenas_pyipmi.events.data import entry
from truenas_pyipmi.events.generic import GENERIC_EVENTS
from truenas_pyipmi.events.specific import SPECIFIC_EVENTS

__all__ = ("event_text",)


def event_text(sensor_type: int, event_type: int, offset: int) -> str | None:
    """Return the text of an event, or `None` when the specification has no text for it."""
    if event_type == EventType.SENSOR_SPECIFIC:
        return entry(SPECIFIC_EVENTS.get(sensor_type, ()), offset)
    return entry(GENERIC_EVENTS.get(event_type, ()), offset)
