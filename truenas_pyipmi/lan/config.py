from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from ipaddress import IPv4Address

from truenas_pyipmi.constants import CC_BUSY, CC_TIMEOUT, NOT_READY_CODES
from truenas_pyipmi.errors import CompletionError
from truenas_pyipmi.lan.parameters import (
    ARP_CONTROL,
    AUTH_TYPE_ENABLES,
    BACKUP_GATEWAY,
    BACKUP_GATEWAY_MAC,
    DEFAULT_GATEWAY,
    DEFAULT_GATEWAY_MAC,
    IP_ADDRESS,
    IP_SOURCE,
    MAC_ADDRESS,
    SUBNET_MASK,
    VLAN_ENABLED,
    VLAN_ID,
    VLAN_PRIORITY,
    read_parameter,
    store_parameters,
    wait_for_network,
    write_parameter,
)

__all__ = (
    "ARP_GRATUITOUS",
    "ARP_RESPONSES",
    "AUTH_MD2",
    "AUTH_MD5",
    "VLAN_IDS",
    "IpSource",
    "LanConfig",
    "StaticAddress",
    "enable_arp",
    "read_config",
    "read_optional",
    "write_auth_types",
    "write_config",
    "write_vlan",
)

# IPMI 2.0 table 23-4
AUTH_MD2 = 0x02
AUTH_MD5 = 0x04
ARP_GRATUITOUS = 0x01
ARP_RESPONSES = 0x02
# IEEE 802.1Q reserves 0 and 4095.
VLAN_IDS = range(1, 4095)


class IpSource(IntEnum):
    """The origin of the IP address. IPMI 2.0 table 23-4."""

    UNSPECIFIED = 0
    STATIC = 1
    DHCP = 2
    BIOS = 3
    OTHER = 4


@dataclass(frozen=True, slots=True, kw_only=True)
class LanConfig:
    """The configuration of a LAN channel.

    A gateway or VLAN field is `None` when the BMC does not have it. `ip_source` is `None` when the BMC gives a
    reserved value. The BMC keeps the VLAN ID while the VLAN is disabled.
    """

    ip_source: IpSource | None
    ip_address: IPv4Address
    mac_address: str
    subnet_mask: IPv4Address
    default_gateway: IPv4Address | None
    default_gateway_mac: str | None
    backup_gateway: IPv4Address | None
    backup_gateway_mac: str | None
    vlan_id: int | None
    vlan_enabled: bool | None
    vlan_priority: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class StaticAddress:
    ip_address: IPv4Address
    subnet_mask: IPv4Address
    gateway: IPv4Address


def read_optional(fd: int, channel: int, parameter: int, length: int) -> bytes | None:
    try:
        return read_parameter(fd, channel, parameter, length)
    except CompletionError as error:
        if error.code in NOT_READY_CODES:
            raise
        return None


def read_config(fd: int, channel: int) -> LanConfig:
    """Read the configuration of a LAN channel."""
    source = read_parameter(fd, channel, IP_SOURCE, 1)[0] & 0x0F
    ip_address = IPv4Address(read_parameter(fd, channel, IP_ADDRESS, 4))
    mac_address = read_parameter(fd, channel, MAC_ADDRESS, 6).hex(":")
    subnet_mask = IPv4Address(read_parameter(fd, channel, SUBNET_MASK, 4))
    gateway = read_optional(fd, channel, DEFAULT_GATEWAY, 4)
    gateway_mac = read_optional(fd, channel, DEFAULT_GATEWAY_MAC, 6)
    backup = read_optional(fd, channel, BACKUP_GATEWAY, 4)
    backup_mac = read_optional(fd, channel, BACKUP_GATEWAY_MAC, 6)
    vlan = read_optional(fd, channel, VLAN_ID, 2)
    priority = read_optional(fd, channel, VLAN_PRIORITY, 1)
    return LanConfig(
        ip_source=IpSource(source) if source <= IpSource.OTHER else None,
        ip_address=ip_address,
        mac_address=mac_address,
        subnet_mask=subnet_mask,
        default_gateway=IPv4Address(gateway) if gateway else None,
        default_gateway_mac=gateway_mac.hex(":") if gateway_mac else None,
        backup_gateway=IPv4Address(backup) if backup else None,
        backup_gateway_mac=backup_mac.hex(":") if backup_mac else None,
        vlan_id=int.from_bytes(vlan, "little") & 0x0FFF if vlan else None,
        vlan_enabled=bool(vlan[1] & VLAN_ENABLED) if vlan else None,
        vlan_priority=priority[0] & 0x07 if priority else None,
    )


def write_config(fd: int, channel: int, address: StaticAddress | None, vlan_id: int | None) -> None:
    """Change the address and the VLAN of a LAN channel.

    The BMC uses DHCP when `address` is `None` and no VLAN when `vlan_id` is `None`. The function writes one parameter
    at a time and the VLAN first, so the earlier parameters stay changed when the BMC refuses a later one.
    """
    if vlan_id is not None and vlan_id not in VLAN_IDS:
        raise ValueError(f"The VLAN ID {vlan_id} is not from {VLAN_IDS[0]} to {VLAN_IDS[-1]}")
    # The VLAN is first because an M30 has no address for much longer when the VLAN is last.
    write_vlan(fd, channel, vlan_id)
    wait_for_network(fd, channel)
    if address is None:
        store_parameters(fd, channel, ((IP_SOURCE, bytes([IpSource.DHCP])),))
    else:
        values = (
            (IP_SOURCE, bytes([IpSource.STATIC])),
            (IP_ADDRESS, address.ip_address.packed),
            (SUBNET_MASK, address.subnet_mask.packed),
            (DEFAULT_GATEWAY, address.gateway.packed),
        )
        store_parameters(fd, channel, values)


def write_vlan(fd: int, channel: int, vlan_id: int | None) -> None:
    if vlan_id is not None:
        data = bytes([vlan_id & 0xFF, vlan_id >> 8 | VLAN_ENABLED])
    else:
        current = read_optional(fd, channel, VLAN_ID, 2)
        if not current:
            return
        data = bytes([current[0], current[1] & 0x0F])
    store_parameters(fd, channel, ((VLAN_ID, data),))


def write_auth_types(fd: int, channel: int) -> None:
    """Let each privilege level from callback to administrator log in only with MD2 or MD5.

    This applies to IPMI 1.5 sessions. It does not check the result, because a BMC can leave out a type that it does not
    support.
    """
    current = read_parameter(fd, channel, AUTH_TYPE_ENABLES, 5)
    data = bytes([AUTH_MD2 | AUTH_MD5] * 4) + current[4:]
    write_parameter(fd, channel, AUTH_TYPE_ENABLES, data)


def enable_arp(fd: int, channel: int) -> None:
    """Let the BMC answer ARP requests and send gratuitous ARPs.

    Each of the two is optional in the specification, so a BMC that refuses one of them is not an error.
    """
    current = read_optional(fd, channel, ARP_CONTROL, 1)
    if current is None:
        return
    # A BMC can give the old value after a write, so do not read the flags again.
    flags = current[0]
    for flag in (ARP_RESPONSES, ARP_GRATUITOUS):
        try:
            write_parameter(fd, channel, ARP_CONTROL, bytes([flags | flag]))
        except CompletionError as error:
            if error.code in (CC_BUSY, CC_TIMEOUT):
                raise
        else:
            flags |= flag
