from __future__ import annotations

from ipaddress import IPv4Address
import time
import traceback

from conftest import FakeBmc
from fake_lan import FakeLan
import platforms
import pytest

from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.lan import (
    IpSource,
    LanConfig,
    StaticAddress,
    enable_access,
    enable_arp,
    enable_user,
    read_channels,
    read_config,
    set_password,
    write_auth_types,
    write_config,
)

ADDRESS = StaticAddress(
    ip_address=IPv4Address("192.0.2.77"),
    subnet_mask=IPv4Address("255.255.255.0"),
    gateway=IPv4Address("192.0.2.254"),
)
STATIC_WRITES = [(4, b"\x01"), (3, b"\xc0\x00\x02\x4d"), (6, b"\xff\xff\xff\x00"), (12, b"\xc0\x00\x02\xfe")]


@pytest.fixture
def lan(bmc: FakeBmc, clock: None) -> FakeLan:
    return FakeLan(bmc, platforms.load("m30").lan)


@pytest.mark.parametrize(
    ("name", "channels"),
    [("f60", (1, 8)), ("h30", (1,)), ("m30", (1,)), ("r30", (1, 7, 8)), ("r60", (1,)), ("v160", (1,))],
)
def test_read_channels(bmc: FakeBmc, name: str, channels: tuple[int, ...]) -> None:
    for number, reply in enumerate(platforms.load(name).channels):
        bmc.replies[(0x06, 0x42, bytes([number]))] = reply
    assert read_channels(bmc.fd) == channels
    assert len(bmc.requests) == 12


def test_read_channels_ignores_the_reserved_bit(bmc: FakeBmc) -> None:
    bmc.handler = lambda netfn, command, data: b"\0" + data + (b"\x84" if data == b"\x03" else b"\x86")
    assert read_channels(bmc.fd) == (3,)
    bmc.handler = lambda netfn, command, data: b"\0\x01"
    with pytest.raises(ReplyError):
        read_channels(bmc.fd)


@pytest.mark.parametrize("code", [0x82, 0xC0, 0xC3, 0xD1, 0xD2])
def test_read_channels_does_not_leave_out_a_channel_when_the_bmc_is_not_ready(bmc: FakeBmc, code: int) -> None:
    for number, reply in enumerate(platforms.load("f60").channels):
        bmc.replies[(0x06, 0x42, bytes([number]))] = reply
    bmc.replies[(0x06, 0x42, b"\x08")] = bytes([code])
    with pytest.raises(CompletionError):
        read_channels(bmc.fd)


def test_read_config(bmc: FakeBmc) -> None:
    FakeLan(bmc, platforms.load("f60").lan)
    assert read_config(bmc.fd, 1) == LanConfig(
        ip_source=IpSource.STATIC,
        ip_address=IPv4Address("192.0.2.10"),
        mac_address="02:00:00:00:00:01",
        subnet_mask=IPv4Address("255.255.240.0"),
        default_gateway=IPv4Address("192.0.2.1"),
        default_gateway_mac="02:00:00:00:00:02",
        backup_gateway=IPv4Address("0.0.0.0"),
        backup_gateway_mac="00:00:00:00:00:00",
        vlan_id=0,
        vlan_enabled=False,
        vlan_priority=0,
    )


def test_read_config_with_a_vlan_and_reserved_bits(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters |= {4: b"\xf2", 20: b"\x34\xf2", 21: b"\xfd"}
    config = read_config(bmc.fd, 1)
    assert (config.ip_source, config.vlan_id, config.vlan_enabled, config.vlan_priority) == (
        IpSource.DHCP,
        0x234,
        True,
        5,
    )
    lan.parameters |= {4: b"\x05", 20: b"\x01\x02"}
    config = read_config(bmc.fd, 1)
    assert (config.ip_source, config.vlan_id, config.vlan_enabled) == (None, 0x201, False)


def test_read_config_without_the_optional_parameters(bmc: FakeBmc, lan: FakeLan) -> None:
    for parameter in (12, 13, 14, 15, 20, 21):
        del lan.parameters[parameter]
    config = read_config(bmc.fd, 1)
    assert config.ip_address == IPv4Address("192.0.2.10")
    assert (config.default_gateway, config.default_gateway_mac, config.backup_gateway) == (None, None, None)
    assert (config.backup_gateway_mac, config.vlan_id, config.vlan_enabled, config.vlan_priority) == (None,) * 4
    del lan.parameters[3]
    with pytest.raises(CompletionError):
        read_config(bmc.fd, 1)


@pytest.mark.parametrize("parameter", [12, 13, 14, 15, 20, 21])
def test_read_config_does_not_leave_out_a_value_when_the_bmc_is_not_ready(
    bmc: FakeBmc, lan: FakeLan, parameter: int
) -> None:
    lan.read_refusals[parameter] = [0xC0]
    with pytest.raises(CompletionError):
        read_config(bmc.fd, 1)


def test_read_config_with_a_short_reply(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[3] = b"\xc0\x00\x02"
    with pytest.raises(ReplyError):
        read_config(bmc.fd, 1)


def test_write_static_address(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.delay = 2
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES
    assert lan.progress == [1, 2, 0] * 4
    config = read_config(bmc.fd, 1)
    assert (config.ip_address, config.default_gateway) == (ADDRESS.ip_address, ADDRESS.gateway)


def test_write_does_not_send_an_address_while_the_bmc_restarts_its_network(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.restart_end = time.monotonic() + 11
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES
    assert read_config(bmc.fd, 1).ip_address == ADDRESS.ip_address


@pytest.mark.parametrize(("vlan_id", "data"), [(100, b"\x64\x80"), (None, b"\x63\x00")])
def test_write_sends_the_address_after_the_restart_that_a_vlan_causes(
    bmc: FakeBmc, lan: FakeLan, vlan_id: int | None, data: bytes
) -> None:
    lan.parameters[20] = b"\x63\x80"
    lan.restart_time = 21
    write_config(bmc.fd, 1, ADDRESS, vlan_id)
    assert lan.writes == [(20, data), *STATIC_WRITES]
    assert read_config(bmc.fd, 1).ip_address == ADDRESS.ip_address


def test_write_changes_nothing_when_the_bmc_has_the_values(bmc: FakeBmc, lan: FakeLan) -> None:
    write_config(bmc.fd, 1, ADDRESS, 100)
    lan.writes.clear()
    write_config(bmc.fd, 1, ADDRESS, 100)
    assert lan.writes == []
    # The mask can come from a DHCP lease, so one difference writes all the values again.
    lan.parameters[4] = b"\x02"
    write_config(bmc.fd, 1, ADDRESS, 100)
    assert lan.writes == STATIC_WRITES


def test_write_sends_the_values_when_the_bmc_refuses_to_give_one(bmc: FakeBmc, lan: FakeLan) -> None:
    write_config(bmc.fd, 1, ADDRESS, None)
    lan.writes.clear()
    del lan.parameters[12]
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES


def test_write_does_not_wait_for_a_first_dhcp_lease(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters |= {3: bytes(4), 4: b"\x02"}
    start = time.monotonic()
    write_config(bmc.fd, 1, ADDRESS, None)
    assert time.monotonic() == start


def test_write_stops_waiting_for_an_address_that_does_not_come(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[3] = bytes(4)
    write_config(bmc.fd, 1, None, 100)
    assert lan.writes == [(20, b"\x64\x80"), (4, b"\x02")]


def test_write_dhcp_and_vlan(bmc: FakeBmc, lan: FakeLan) -> None:
    write_config(bmc.fd, 1, None, 0x234)
    assert lan.writes == [(20, b"\x34\x82"), (4, b"\x02")]


def test_turn_vlan_off_keeps_the_id(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[20] = b"\x34\x82"
    write_config(bmc.fd, 1, None, None)
    assert lan.writes == [(20, b"\x34\x02"), (4, b"\x02")]


def test_turn_vlan_off_when_the_bmc_has_no_vlan(bmc: FakeBmc, lan: FakeLan) -> None:
    del lan.parameters[20]
    write_config(bmc.fd, 1, None, None)
    assert lan.writes == [(4, b"\x02")]


def test_turn_vlan_off_raises_when_the_bmc_is_not_ready(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[20] = b"\x64\x80"
    lan.read_refusals[20] = [0xC0]
    with pytest.raises(CompletionError):
        write_config(bmc.fd, 1, None, None)
    assert lan.writes == []


def test_turn_vlan_off_when_the_bmc_clears_the_id(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[20] = b"\x64\x80"
    lan.clears_vlan_id = True
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == [(20, b"\x64\x00"), *STATIC_WRITES]
    lan.writes.clear()
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == []


@pytest.mark.parametrize("dropped", [0x01, 0x80])
def test_write_checks_the_id_and_the_state_of_the_vlan(bmc: FakeBmc, lan: FakeLan, dropped: int) -> None:
    lan.dropped[20] = dropped
    with pytest.raises(BmcTimeoutError):
        write_config(bmc.fd, 1, None, 0x101)


def test_write_ignores_reserved_bits(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters |= {4: b"\xf2", 20: b"\x64\xf0"}
    write_config(bmc.fd, 1, None, 100)
    assert lan.writes == []


@pytest.mark.parametrize("parameter", [3, 4])
@pytest.mark.parametrize("code", [0xC0, 0x82, None])
def test_write_sends_the_address_when_the_bmc_is_not_ready_after_the_vlan(
    bmc: FakeBmc, lan: FakeLan, parameter: int, code: int | None
) -> None:
    lan.read_refusals[parameter] = [code, code]
    lan.restart_time = 15
    write_config(bmc.fd, 1, ADDRESS, 100)
    assert lan.writes == [(20, b"\x64\x80"), *STATIC_WRITES]
    assert read_config(bmc.fd, 1).ip_address == ADDRESS.ip_address


@pytest.mark.parametrize("code", [0xC0, None])
def test_write_reads_the_value_again_when_the_bmc_is_not_ready(bmc: FakeBmc, lan: FakeLan, code: int | None) -> None:
    lan.read_refusals[12] = [code, code]
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES


def test_write_continues_when_the_bmc_does_not_reply_to_the_commit(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.silent_commit = True
    write_config(bmc.fd, 1, ADDRESS, 100)
    assert lan.writes == [(20, b"\x64\x80"), *STATIC_WRITES]
    assert lan.progress == [1, 2, 0] * 5
    lan.refusals[2] = [0xD4]
    with pytest.raises(CompletionError):
        write_auth_types(bmc.fd, 1)


@pytest.mark.parametrize("vlan_id", [-1, 0, 4095, 4096])
def test_write_config_refuses_a_wrong_vlan_before_it_changes_anything(bmc: FakeBmc, lan: FakeLan, vlan_id: int) -> None:
    with pytest.raises(ValueError):
        write_config(bmc.fd, 1, ADDRESS, vlan_id)
    assert bmc.requests == []


@pytest.mark.parametrize("code", [0xCC, 0xC0, 0xC3])
def test_write_repeats_the_request_while_the_bmc_is_not_ready(bmc: FakeBmc, lan: FakeLan, code: int) -> None:
    lan.refusals[3] = [code, code]
    write_config(bmc.fd, 1, ADDRESS, None)
    assert [parameter for parameter, _ in lan.writes] == [4, 3, 3, 3, 6, 12]


def test_write_checks_the_value_after_an_unspecified_error(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.refusals[3] = [0xFF]
    write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES


@pytest.mark.parametrize(("codes", "writes"), [([0x82], 1), ([0xCC] * 50, 41)])
def test_write_that_the_bmc_refuses(bmc: FakeBmc, lan: FakeLan, codes: list[int], writes: int) -> None:
    lan.refusals[3] = codes
    with pytest.raises(CompletionError):
        write_config(bmc.fd, 1, ADDRESS, None)
    assert [parameter for parameter, _ in lan.writes] == [4] + [3] * writes
    assert lan.progress[-2:] == [2, 0]


def test_write_that_the_bmc_does_not_store(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.dropped[3] = 0xFF
    with pytest.raises(BmcTimeoutError):
        write_config(bmc.fd, 1, ADDRESS, None)
    assert lan.writes == STATIC_WRITES
    assert lan.progress[-2:] == [2, 0]


def test_enable_access_keeps_the_other_bits(bmc: FakeBmc, lan: FakeLan) -> None:
    enable_access(bmc.fd, 1)
    assert lan.access_writes == [b"\x01\x6a\x44", b"\x01\x92\x84"]
    lan.access[0x40] = b"\x02"
    with pytest.raises(ReplyError):
        enable_access(bmc.fd, 1)


def test_write_auth_types_does_not_wait_for_a_type_that_the_bmc_drops(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.dropped[2] = 0x02
    write_auth_types(bmc.fd, 1)
    assert lan.writes == [(2, b"\x06\x06\x06\x06\x16")]
    assert lan.progress == [1, 2, 0]
    lan.refusals[2] = [0xCC]
    with pytest.raises(CompletionError):
        write_auth_types(bmc.fd, 1)
    assert len(lan.writes) == 2


@pytest.mark.parametrize("delay", [0, 1])
def test_enable_arp(bmc: FakeBmc, lan: FakeLan, delay: int) -> None:
    lan.parameters[10] = b"\x00"
    lan.delay = delay
    enable_arp(bmc.fd, 1)
    assert lan.writes == [(10, b"\x02"), (10, b"\x03")]


def test_enable_arp_when_the_bmc_refuses_one_or_both(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.parameters[10] = b"\x00"
    lan.refusals[10] = [0xCC]
    enable_arp(bmc.fd, 1)
    assert lan.writes == [(10, b"\x02"), (10, b"\x01")]
    del lan.parameters[10]
    del lan.pending[10]
    enable_arp(bmc.fd, 1)
    assert len(lan.writes) == 2


def test_enable_arp_raises_when_the_bmc_is_not_ready(bmc: FakeBmc, lan: FakeLan) -> None:
    lan.read_refusals[10] = [0xC0]
    with pytest.raises(CompletionError):
        enable_arp(bmc.fd, 1)
    lan.refusals[10] = [0xC0]
    with pytest.raises(CompletionError):
        enable_arp(bmc.fd, 1)


@pytest.mark.parametrize(
    ("password", "data"),
    [
        ("Abc 123!", b"\x02\x02Abc 123!" + bytes(8)),
        ("x" * 16, b"\x02\x02" + b"x" * 16),
        ("x" * 17, b"\x82\x02" + b"x" * 17 + bytes(3)),
        ("x" * 20, b"\x82\x02" + b"x" * 20),
    ],
)
def test_set_password(bmc: FakeBmc, password: str, data: bytes) -> None:
    bmc.replies[(0x06, 0x47, data)] = b"\0"
    set_password(bmc.fd, 2, password)
    assert bmc.requests == [(0x06, 0x47, data)]


@pytest.mark.parametrize("password", ["", "secret" * 4, "secret\n", "secret\0", "secr\u00e9t"])
def test_set_password_refuses_a_wrong_password(bmc: FakeBmc, password: str) -> None:
    with pytest.raises(ValueError) as caught:
        set_password(bmc.fd, 2, password)
    assert bmc.requests == []
    assert type(caught.value) is ValueError
    assert "secr" not in "".join(traceback.format_exception_only(caught.value))


def test_the_error_of_a_refused_password_does_not_contain_it(bmc: FakeBmc) -> None:
    bmc.handler = lambda netfn, command, data: b"\xcc"
    with pytest.raises(CompletionError) as caught:
        set_password(bmc.fd, 2, "secret")
    assert "secret" not in f"{caught.value!r} {caught.value} {vars(caught.value)}"


def test_enable_user(bmc: FakeBmc) -> None:
    bmc.handler = lambda netfn, command, data: b"\0"
    enable_user(bmc.fd, 2)
    assert bmc.requests == [(0x06, 0x47, b"\x02\x01" + bytes(16))]


@pytest.mark.parametrize("user_id", [0, 64])
def test_wrong_user_id(bmc: FakeBmc, user_id: int) -> None:
    with pytest.raises(ValueError):
        set_password(bmc.fd, user_id, "secret")
    with pytest.raises(ValueError):
        enable_user(bmc.fd, user_id)
    assert bmc.requests == []
