from __future__ import annotations

import time

from conftest import FakeBmc
import pytest

from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.i2c import read_register, store_register, transfer, write_register


class FakeDevice:
    """A device on bus 7 with registers. It gives the old value of a register for `delay` reads after a write."""

    def __init__(self, bmc: FakeBmc) -> None:
        self.registers = {0x42: 0x01}
        self.refusals: list[int] = []
        self.delay = 0
        self.stores = True
        # A different device uses the bus until this time.
        self.busy_end = 0.0
        self.writes = 0
        self.old: list[int] = []
        bmc.handler = self.handle

    def handle(self, netfn: int, command: int, data: bytes) -> bytes:
        assert (netfn, command, data[:2]) == (0x06, 0x52, b"\x07\xc0")
        count, register = data[2], data[3]
        if count:
            return bytes([0, self.old.pop() if self.old else self.registers[register]])
        self.writes += 1
        if time.monotonic() < self.busy_end:
            return b"\x81"
        if self.refusals:
            return bytes([self.refusals.pop()])
        self.old = [self.registers[register]] * self.delay
        if self.stores:
            self.registers[register] = data[4]
        return b"\0"


@pytest.fixture
def device(bmc: FakeBmc, monkeypatch: pytest.MonkeyPatch) -> FakeDevice:
    """The clock moves 10 milliseconds each time that the library reads it."""
    now = [1000.0]

    def monotonic() -> float:
        now[0] += 0.01
        return now[0]

    monkeypatch.setattr(time, "monotonic", monotonic)
    monkeypatch.setattr(time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    return FakeDevice(bmc)


def test_transfer(bmc: FakeBmc) -> None:
    bmc.replies[(0x06, 0x52, b"\x0b\xb2\x02\x00")] = b"\0\x3c\x26"
    assert transfer(bmc.fd, 0x0B, 0xB2, b"\0", read_count=2) == b"\x3c\x26"
    bmc.replies[(0x06, 0x52, b"\x0b\xb2\x02\x00")] = b"\0\x3c"
    with pytest.raises(ReplyError):
        transfer(bmc.fd, 0x0B, 0xB2, b"\0", read_count=2)


def test_registers(bmc: FakeBmc, device: FakeDevice) -> None:
    write_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert read_register(bmc.fd, 7, 0xC0, 0x42) == 0x24


def test_store_waits_for_the_new_value(bmc: FakeBmc, device: FakeDevice) -> None:
    device.delay = 3
    store_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert device.writes == 1
    assert device.old == []


def test_store_writes_again_after_a_refusal(bmc: FakeBmc, device: FakeDevice) -> None:
    device.refusals = [0xFF, 0x82]
    store_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert (device.writes, device.registers[0x42]) == (3, 0x24)


def test_store_gives_a_busy_bus_time(bmc: FakeBmc, device: FakeDevice) -> None:
    device.busy_end = time.monotonic() + 0.3
    store_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert device.registers[0x42] == 0x24


def test_store_stops_after_some_attempts(bmc: FakeBmc, device: FakeDevice) -> None:
    device.stores = False
    with pytest.raises(BmcTimeoutError):
        store_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert device.writes == 5
    device.refusals = [0x83] * 5
    with pytest.raises(BmcTimeoutError) as caught:
        store_register(bmc.fd, 7, 0xC0, 0x42, 0x24)
    assert isinstance(caught.value.__cause__, CompletionError)
