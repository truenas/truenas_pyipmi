from __future__ import annotations

import ctypes
import os
from pathlib import Path

from conftest import FakeBmc
import pytest

from truenas_pyipmi.constants import IPMICTL_RECEIVE_MSG_TRUNC, IPMICTL_SEND_COMMAND
from truenas_pyipmi.errors import BmcTimeoutError, CompletionError, ReplyError
from truenas_pyipmi.transport import IpmiAddr, IpmiRecv, IpmiReq, open_bmc, send_command

ASYNC_EVENT = 2
RESPONSE = 1


def ioctl_number(direction: int, number: int, size: int) -> int:
    """_IOC from include/uapi/asm-generic/ioctl.h."""
    return direction << 30 | size << 16 | ord("i") << 8 | number


def test_ioctl_numbers_match_the_structures() -> None:
    assert ioctl_number(2, 13, ctypes.sizeof(IpmiReq)) == IPMICTL_SEND_COMMAND
    assert ioctl_number(3, 11, ctypes.sizeof(IpmiRecv)) == IPMICTL_RECEIVE_MSG_TRUNC
    assert ctypes.sizeof(IpmiAddr) == 40


def test_send_command_returns_the_data_after_the_completion_code(bmc: FakeBmc) -> None:
    bmc.replies[(0x0A, 0x43, b"\0\0\xff\xff\0\xff")] = b"\0\x01\x02\0"
    assert send_command(bmc.fd, 0x0A, 0x43, b"\0\0\xff\xff\0\xff") == b"\x01\x02\0"
    assert bmc.addresses == [(0x0C, 0x0F, 0)]


def test_send_command_without_data(bmc: FakeBmc) -> None:
    bmc.replies[(0x06, 0x01, b"")] = b"\0\x20"
    assert send_command(bmc.fd, 0x06, 0x01) == b"\x20"


def test_send_command_raises_the_completion_code(bmc: FakeBmc) -> None:
    bmc.replies[(0x04, 0x2D, b"\x05")] = b"\xcb"
    with pytest.raises(CompletionError) as error:
        send_command(bmc.fd, 0x04, 0x2D, b"\x05")
    assert (error.value.netfn, error.value.command, error.value.code) == (0x04, 0x2D, 0xCB)


def test_send_command_drops_messages_that_are_not_its_reply(bmc: FakeBmc) -> None:
    bmc.add_message(RESPONSE, 1, b"\0late")
    bmc.add_message(ASYNC_EVENT, 2, b"event")
    bmc.replies[(0x06, 0x01, b"")] = b"\0new"
    assert send_command(bmc.fd, 0x06, 0x01) == b"new"
    assert bmc.queue == []


def test_send_command_drops_an_event_that_has_its_number(bmc: FakeBmc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.monotonic_ns", lambda: 7)
    bmc.add_message(ASYNC_EVENT, 7, b"\0event")
    bmc.replies[(0x06, 0x01, b"")] = b"\0new"
    assert send_command(bmc.fd, 0x06, 0x01) == b"new"


def test_send_command_raises_when_no_reply_arrives(bmc: FakeBmc) -> None:
    bmc.add_message(RESPONSE, 1, b"\0late")
    with pytest.raises(BmcTimeoutError):
        send_command(bmc.fd, 0x06, 0x01, timeout=0.05)


def test_send_command_raises_for_an_empty_reply(bmc: FakeBmc) -> None:
    bmc.replies[(0x06, 0x01, b"")] = b""
    with pytest.raises(ReplyError):
        send_command(bmc.fd, 0x06, 0x01)


def test_open_bmc_closes_the_file_descriptor(tmp_path: Path) -> None:
    path = tmp_path / "ipmi0"
    path.touch()
    with open_bmc(str(path)) as fd:
        os.fstat(fd)
    with pytest.raises(OSError):
        os.fstat(fd)
