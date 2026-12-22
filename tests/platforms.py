from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

__all__ = ("NAMES", "Platform", "load")

NAMES = ("f60", "h30", "m30", "r20", "r30", "r60", "v160")


@dataclass(frozen=True, slots=True, kw_only=True)
class Platform:
    """The replies that the BMC of a TrueNAS system gave."""

    device: bytes
    chassis: bytes
    # The replies with the completion code for each channel number.
    channels: tuple[bytes, ...]
    # The parameters of LAN channel 1 without the revision.
    lan: dict[int, bytes]
    sel_info: bytes
    sel_allocation: bytes
    sdr: tuple[bytes, ...]
    sel: tuple[bytes, ...]


def load(name: str) -> Platform:
    data = json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text())
    return Platform(
        device=bytes.fromhex(data["device"]),
        chassis=bytes.fromhex(data["chassis"]),
        channels=tuple(map(bytes.fromhex, data["channels"])),
        lan={int(number): bytes.fromhex(value) for number, value in data["lan"].items()},
        sel_info=bytes.fromhex(data["sel_info"]),
        sel_allocation=bytes.fromhex(data["sel_allocation"]),
        sdr=tuple(map(bytes.fromhex, data["sdr"])),
        sel=tuple(map(bytes.fromhex, data["sel"])),
    )
