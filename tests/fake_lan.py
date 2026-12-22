from __future__ import annotations

import time

from conftest import FakeBmc

__all__ = ("FakeLan",)


class FakeLan:
    """The LAN commands of a BMC with one LAN channel. It applies a write after `delay` reads of the parameter."""

    def __init__(self, bmc: FakeBmc, parameters: dict[int, bytes]) -> None:
        self.parameters = dict(parameters)
        self.writes: list[tuple[int, bytes]] = []
        self.progress: list[int] = []
        # The completion codes that the next writes of a parameter give.
        self.refusals: dict[int, list[int]] = {}
        # The completion codes that the next reads of a parameter give. The BMC does not reply for `None`.
        self.read_refusals: dict[int, list[int | None]] = {}
        # The BMC does not reply to the optional commit.
        self.silent_commit = False
        # The BMC clears the VLAN ID when the VLAN is off.
        self.clears_vlan_id = False
        # Bits that the BMC does not store.
        self.dropped: dict[int, int] = {}
        self.delay = 0
        # A write of the VLAN restarts the network for this time. The IP address is zero until the end.
        self.restart_time = 0
        self.restart_end = 0.0
        self.pending: dict[int, tuple[int, bytes]] = {}
        self.access = {0x40: bytes([0x28, 0x03]), 0x80: bytes([0x10, 0x02])}
        self.access_writes: list[bytes] = []
        bmc.handler = self.handle

    def handle(self, netfn: int, command: int, data: bytes) -> bytes | None:
        match netfn, command:
            case 0x0C, 0x01:
                return self.write(data[0], data[1], data[2:])
            case 0x0C, 0x02:
                assert data[2:] == b"\0\0"
                return self.read(data[0], data[1])
            case 0x06, 0x41:
                return b"\0" + self.access[data[1]]
            case 0x06, 0x40:
                self.access_writes.append(data)
                return b"\0"
        return b"\xc1"

    def write(self, channel: int, parameter: int, data: bytes) -> bytes | None:
        assert channel == 1
        if parameter == 0:
            self.progress.append(data[0])
            if self.silent_commit and data[0] == 2:
                time.sleep(10)
                return None
            # Many BMCs do not have the optional commit.
            return b"\xcc" if data[0] == 2 else b"\0"
        self.writes.append((parameter, data))
        assert parameter != 3 or time.monotonic() >= self.restart_end
        if parameter == 20:
            self.restart_end = time.monotonic() + self.restart_time
        if codes := self.refusals.get(parameter):
            code = codes.pop(0)
            if code != 0xFF:
                return bytes([code])
        else:
            code = 0
        data = bytes(value & ~self.dropped.get(parameter, 0) for value in data)
        if parameter == 20 and self.clears_vlan_id and not data[1] & 0x80:
            data = bytes(2)
        self.pending[parameter] = (self.delay, data)
        return bytes([code])

    def read(self, channel: int, parameter: int) -> bytes | None:
        assert channel == 1
        if codes := self.read_refusals.get(parameter):
            if (code := codes.pop(0)) is not None:
                return bytes([code])
            time.sleep(10)
            return None
        if parameter in self.pending:
            count, data = self.pending.pop(parameter)
            if count:
                self.pending[parameter] = (count - 1, data)
            else:
                self.parameters[parameter] = data
        if parameter not in self.parameters:
            return b"\x80"
        if parameter == 3 and time.monotonic() < self.restart_end:
            return b"\0\x11" + bytes(4)
        return b"\0\x11" + self.parameters[parameter]
