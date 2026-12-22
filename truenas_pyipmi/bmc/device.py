from __future__ import annotations

from dataclasses import dataclass
from enum import IntFlag

from truenas_pyipmi.constants import CMD_GET_DEVICE_ID, NETFN_APP
from truenas_pyipmi.errors import ReplyError
from truenas_pyipmi.transport import send_command

__all__ = ("DeviceInfo", "DeviceSupport", "parse_device", "read_device")


class DeviceSupport(IntFlag):
    """The functions that a BMC has. IPMI 2.0 table 20-2."""

    SENSORS = 0x01
    SDR_REPOSITORY = 0x02
    SEL = 0x04
    FRU_INVENTORY = 0x08
    IPMB_EVENT_RECEIVER = 0x10
    IPMB_EVENT_GENERATOR = 0x20
    BRIDGE = 0x40
    CHASSIS = 0x80


@dataclass(frozen=True, slots=True, kw_only=True)
class DeviceInfo:
    """The reply to Get Device ID.

    `available` is false while the BMC starts or updates its firmware. `manufacturer_id` is an IANA enterprise number.
    The vendor decides the meaning of `auxiliary_firmware`, which is `None` when the BMC does not send it.
    """

    device_id: int
    device_revision: int
    device_sdrs: bool
    available: bool
    firmware_version: str
    ipmi_version: str
    support: DeviceSupport
    manufacturer_id: int
    product_id: int
    auxiliary_firmware: bytes | None


def parse_device(reply: bytes) -> DeviceInfo:
    if len(reply) < 11:
        raise ReplyError(f"The reply to Get Device ID has only {len(reply)} bytes")
    return DeviceInfo(
        device_id=reply[0],
        device_revision=reply[1] & 0x0F,
        device_sdrs=bool(reply[1] & 0x80),
        available=not reply[2] & 0x80,
        # The minor version is BCD, so its hexadecimal digits are the decimal digits.
        firmware_version=f"{reply[2] & 0x7F}.{reply[3]:02x}",
        ipmi_version=f"{reply[4] & 0x0F}.{reply[4] >> 4}",
        support=DeviceSupport(reply[5]),
        manufacturer_id=int.from_bytes(reply[6:9], "little") & 0xFFFFF,
        product_id=int.from_bytes(reply[9:11], "little"),
        auxiliary_firmware=reply[11:15] if len(reply) >= 15 else None,
    )


def read_device(fd: int) -> DeviceInfo:
    """Read the identity and the firmware version of the BMC."""
    return parse_device(send_command(fd, NETFN_APP, CMD_GET_DEVICE_ID))
