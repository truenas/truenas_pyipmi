from __future__ import annotations

import pytest

from truenas_pyipmi.events import data2_text, data3_text, event_text, sensor_type_text
from truenas_pyipmi.events.generic import GENERIC_EVENTS
from truenas_pyipmi.events.specific import SPECIFIC_EVENTS


# The last row of each group in IPMI 2.0 tables 42-2 and 42-3. A missing row would move it.
@pytest.mark.parametrize(
    ("sensor_type", "event_type", "offset", "text"),
    [
        (0x01, 0x01, 0x0B, "Upper Non-recoverable - going high"),
        (0x01, 0x07, 0x08, "Informational"),
        (0x01, 0x0A, 0x08, "Install Error"),
        (0x01, 0x0B, 0x07, "Redundancy Degraded from Non-redundant"),
        (0x05, 0x6F, 0x06, "Fan area intrusion"),
        (0x06, 0x6F, 0x05, "Out-of-band Access Password Violation"),
        (0x07, 0x6F, 0x0C, "Correctable Machine Check Error"),
        (0x08, 0x6F, 0x07, "Power Supply Inactive (in standby state)"),
        (0x09, 0x6F, 0x07, "Predictive Failure"),
        (0x0C, 0x6F, 0x0A, "Critical Overtemperature"),
        (0x0D, 0x6F, 0x08, "Rebuild/Remap Aborted"),
        (0x10, 0x6F, 0x06, "Correctable Machine Check Error Logging Disabled"),
        (0x11, 0x6F, 0x07, "OS Watchdog pre-timeout Interrupt, non-NMI"),
        (0x12, 0x6F, 0x05, "Timestamp Clock Synch"),
        (0x13, 0x6F, 0x0B, "Bus Degraded"),
        (0x1D, 0x6F, 0x07, "System Restart"),
        (0x1F, 0x6F, 0x0A, "Base OS/Hypervisor Installation failed"),
        (0x20, 0x6F, 0x05, "Agent Not Responding"),
        (0x21, 0x6F, 0x09, "Slot holds spare device"),
        (0x22, 0x6F, 0x0C, "Legacy OFF state"),
        (0x22, 0x6F, 0x0D, None),
        (0x22, 0x6F, 0x0E, "Unknown"),
        (0x23, 0x6F, 0x07, None),
        (0x23, 0x6F, 0x08, "Timer interrupt"),
        (0x28, 0x6F, 0x05, "FRU failure"),
        (0x2B, 0x6F, 0x07, "Software or firmware change was successful"),
        (0x2C, 0x6F, 0x07, "FRU Communication Lost"),
        (0x08, 0x6F, 0x08, None),
        (0x0A, 0x6F, 0x00, None),
        (0x08, 0x70, 0x00, None),
    ],
)
def test_event_text(sensor_type: int, event_type: int, offset: int, text: str | None) -> None:
    assert event_text(sensor_type, event_type, offset) == text


def test_sensor_type_text() -> None:
    assert [sensor_type_text(code) for code in (0x08, 0x25, 0x2C, 0x2D, 0xBF, 0xC0)] == [
        "Power Supply",
        "Entity Presence",
        "FRU State",
        "Reserved",
        "Reserved",
        "OEM Reserved",
    ]


def test_texts_are_ascii_and_have_no_space_at_an_end() -> None:
    texts = [text for table in (GENERIC_EVENTS, SPECIFIC_EVENTS) for row in table.values() for text in row if text]
    assert all(text.isascii() and text == text.strip() for text in texts)


@pytest.mark.parametrize(
    ("sensor_type", "offset", "data2", "text"),
    [
        (0x0F, 0, 0x0D, "CPU speed matching failure"),
        (0x0F, 2, 0x15, None),
        (0x0F, 2, 0x19, "Primary processor initialization"),
        (0x19, 0, 0x0C, "Requested power state: Legacy OFF state"),
        (0x19, 0, 0x0D, None),
        (0x1D, 7, 0x0B, "Power-up via RTC wakeup"),
        (0x21, 0, 0x0B, "SATA/SAS"),
        (0x2B, 0, 0x17, "Board/FRU hardware configuration change"),
        (0x2C, 0, 0xFF, "State Change, Cause Unknown"),
        (0x2C, 0, 0xBF, None),
        (0x01, 0, 0x00, None),
    ],
)
def test_data2_text(sensor_type: int, offset: int, data2: int, text: str | None) -> None:
    assert data2_text(sensor_type, offset, data2) == text


@pytest.mark.parametrize("sensor_type", range(256))
def test_data_texts_accept_each_byte(sensor_type: int) -> None:
    for offset in range(16):
        for value in range(256):
            assert data2_text(sensor_type, offset, value) != ""
            assert data3_text(sensor_type, offset, 1, value) != ""
