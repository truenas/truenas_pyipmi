from __future__ import annotations

from datetime import datetime, timedelta

__all__ = ("INITIALIZATION_END", "UNSPECIFIED", "decode_timestamp")

# IPMI 2.0 section 37.1
UNSPECIFIED = 0xFFFFFFFF
INITIALIZATION_END = 0x20000000


def decode_timestamp(timestamp: int) -> datetime | None:
    """Return the time of the BMC clock without a time zone, or `None` when the clock was not set."""
    if timestamp <= INITIALIZATION_END or timestamp == UNSPECIFIED:
        return None
    return datetime(1970, 1, 1) + timedelta(seconds=timestamp)
