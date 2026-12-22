from __future__ import annotations

from conftest import FakeBmc
import platforms
import pytest

from truenas_pyipmi.bmc import (
    DeviceInfo,
    DeviceSupport,
    IdentifyState,
    PowerEvent,
    RestorePolicy,
    read_chassis,
    read_device,
    set_identify,
)
from truenas_pyipmi.bmc.chassis import parse_chassis
from truenas_pyipmi.bmc.device import parse_device
from truenas_pyipmi.errors import CompletionError, ReplyError


def test_read_device(bmc: FakeBmc) -> None:
    bmc.replies[(0x06, 0x01, b"")] = b"\0" + platforms.load("m30").device
    assert read_device(bmc.fd) == DeviceInfo(
        device_id=32,
        device_revision=1,
        device_sdrs=False,
        available=True,
        firmware_version="6.71",
        ipmi_version="2.0",
        support=~DeviceSupport.BRIDGE,
        manufacturer_id=10876,
        product_id=2369,
        auxiliary_firmware=b"\x20\0\0\0",
    )


@pytest.mark.parametrize(
    ("name", "firmware", "manufacturer", "product", "device_sdrs"),
    [
        ("f60", "11.99", 9237, 257, True),
        ("h30", "6.00", 10876, 7247, False),
        ("r20", "1.71", 10876, 2398, False),
        ("r30", "1.02", 2623, 4243, True),
        ("r60", "95.01", 15370, 4163, True),
        ("v160", "89.01", 15370, 4165, True),
    ],
)
def test_device_of_each_platform(name: str, firmware: str, manufacturer: int, product: int, device_sdrs: bool) -> None:
    info = parse_device(platforms.load(name).device)
    assert (info.firmware_version, info.manufacturer_id, info.product_id) == (firmware, manufacturer, product)
    assert info.device_sdrs == device_sdrs


def test_device_ignores_reserved_bits_and_splits_the_versions() -> None:
    info = parse_device(bytes.fromhex("20 f2 86 05 51 40 ffffff 0201"))
    assert (info.device_revision, info.available, info.firmware_version) == (2, False, "6.05")
    assert (info.ipmi_version, info.support, info.manufacturer_id) == ("1.5", DeviceSupport.BRIDGE, 0xFFFFF)
    assert info.auxiliary_firmware is None


@pytest.mark.parametrize("bit", range(8))
def test_support_bits(bit: int) -> None:
    names = (
        DeviceSupport.SENSORS,
        DeviceSupport.SDR_REPOSITORY,
        DeviceSupport.SEL,
        DeviceSupport.FRU_INVENTORY,
        DeviceSupport.IPMB_EVENT_RECEIVER,
        DeviceSupport.IPMB_EVENT_GENERATOR,
        DeviceSupport.BRIDGE,
        DeviceSupport.CHASSIS,
    )
    assert parse_device(bytes(5) + bytes([1 << bit]) + bytes(5)).support == names[bit]


@pytest.mark.parametrize(
    ("name", "policy", "event", "identify", "disable_allowed"),
    [
        ("f60", RestorePolicy.POWER_ON, PowerEvent.AC_FAILED, IdentifyState.OFF, True),
        ("h30", RestorePolicy.PREVIOUS_STATE, PowerEvent(0), IdentifyState.OFF, None),
        ("m30", RestorePolicy.POWER_ON, PowerEvent(0), IdentifyState.OFF, None),
        ("r20", RestorePolicy.POWER_ON, PowerEvent(0), IdentifyState.OFF, None),
        ("r30", RestorePolicy.POWER_ON, PowerEvent.AC_FAILED, IdentifyState.OFF, True),
        ("r60", RestorePolicy.POWER_ON, PowerEvent.AC_FAILED, IdentifyState.ON, False),
        ("v160", RestorePolicy.POWER_ON, PowerEvent.AC_FAILED, IdentifyState.OFF, False),
    ],
)
def test_read_chassis(
    bmc: FakeBmc,
    name: str,
    policy: RestorePolicy,
    event: PowerEvent,
    identify: IdentifyState,
    disable_allowed: bool | None,
) -> None:
    bmc.replies[(0x00, 0x01, b"")] = b"\0" + platforms.load(name).chassis
    status = read_chassis(bmc.fd)
    assert (status.power_on, status.restore_policy, status.last_power_event) == (True, policy, event)
    assert status.identify == identify
    assert (status.buttons and status.buttons.reset_disable_allowed) == disable_allowed


CHASSIS_BITS = (
    ("power_on", "power_overload", "interlock", "power_fault", "power_control_fault"),
    (),
    ("intrusion", "front_panel_lockout", "drive_fault", "fan_fault"),
)


@pytest.mark.parametrize(
    ("index", "bit", "name"),
    [(index, bit, name) for index, names in enumerate(CHASSIS_BITS) for bit, name in enumerate(names)],
)
def test_each_chassis_bit_sets_one_field(index: int, bit: int, name: str) -> None:
    reply = bytearray(3)
    reply[index] = 1 << bit
    status = parse_chassis(bytes(reply))
    assert [item for names in CHASSIS_BITS for item in names if getattr(status, item)] == [name]


BUTTON_FIELDS = (
    "power_off_disabled",
    "reset_disabled",
    "diagnostic_interrupt_disabled",
    "standby_disabled",
    "power_off_disable_allowed",
    "reset_disable_allowed",
    "diagnostic_interrupt_disable_allowed",
    "standby_disable_allowed",
)


@pytest.mark.parametrize(("bit", "name"), list(enumerate(BUTTON_FIELDS)))
def test_each_button_bit_sets_one_field(bit: int, name: str) -> None:
    buttons = parse_chassis(bytes([0, 0, 0, 1 << bit])).buttons
    assert [item for item in BUTTON_FIELDS if getattr(buttons, item)] == [name]


def test_power_events_and_policy() -> None:
    assert parse_chassis(b"\0\xf2\0").last_power_event == PowerEvent.OVERLOAD | PowerEvent.ON_BY_IPMI
    assert parse_chassis(b"\0\x0c\0").last_power_event == PowerEvent.INTERLOCK | PowerEvent.POWER_FAULT
    assert parse_chassis(b"\x80\0\0").restore_policy == RestorePolicy.STAY_OFF
    assert parse_chassis(b"\xe0\0\0").restore_policy == RestorePolicy.UNKNOWN


@pytest.mark.parametrize(
    ("state", "identify"),
    [
        (0x40, IdentifyState.OFF),
        (0x50, IdentifyState.TIMED),
        (0x60, IdentifyState.ON),
        (0x70, None),
        (0x00, None),
        (0x20, None),
    ],
)
def test_identify_state(state: int, identify: IdentifyState | None) -> None:
    assert parse_chassis(bytes([0, 0, state])).identify == identify


def test_replies_that_are_too_short() -> None:
    with pytest.raises(ReplyError):
        parse_chassis(bytes(2))
    with pytest.raises(ReplyError):
        parse_device(bytes(10))


@pytest.mark.parametrize(("enabled", "data"), [(True, b"\x00\x01"), (False, b"\x00")])
def test_set_identify(bmc: FakeBmc, enabled: bool, data: bytes) -> None:
    bmc.replies[(0x00, 0x04, data)] = b"\0"
    set_identify(bmc.fd, enabled)
    assert bmc.requests == [(0x00, 0x04, data)]


def test_set_identify_that_the_bmc_refuses(bmc: FakeBmc) -> None:
    bmc.replies[(0x00, 0x04, b"\x00\x01")] = b"\xc7"
    with pytest.raises(CompletionError):
        set_identify(bmc.fd, True)
