from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, IntFlag

from truenas_pyipmi.constants import CMD_CHASSIS_IDENTIFY, CMD_GET_CHASSIS_STATUS, NETFN_CHASSIS
from truenas_pyipmi.errors import ReplyError
from truenas_pyipmi.transport import send_command

__all__ = (
    "IDENTIFY_OFF",
    "IDENTIFY_ON",
    "ChassisStatus",
    "FrontPanelButtons",
    "IdentifyState",
    "PowerEvent",
    "RestorePolicy",
    "parse_buttons",
    "parse_chassis",
    "read_chassis",
    "set_identify",
)

# IPMI 2.0 table 28-6. The first byte is a time in seconds and the second byte turns the light on without a limit.
IDENTIFY_OFF = b"\x00"
IDENTIFY_ON = b"\x00\x01"


class RestorePolicy(IntEnum):
    """What the system does when the power returns. IPMI 2.0 table 28-3."""

    STAY_OFF = 0
    PREVIOUS_STATE = 1
    POWER_ON = 2
    UNKNOWN = 3


class PowerEvent(IntFlag):
    """The causes of the last power changes. IPMI 2.0 table 28-3."""

    AC_FAILED = 0x01
    OVERLOAD = 0x02
    INTERLOCK = 0x04
    POWER_FAULT = 0x08
    ON_BY_IPMI = 0x10


class IdentifyState(IntEnum):
    """The state of the identify light. IPMI 2.0 table 28-3."""

    OFF = 0
    TIMED = 1
    ON = 2


@dataclass(frozen=True, slots=True, kw_only=True)
class FrontPanelButtons:
    """The buttons that are disabled and the buttons that software can disable."""

    power_off_disabled: bool
    reset_disabled: bool
    diagnostic_interrupt_disabled: bool
    standby_disabled: bool
    power_off_disable_allowed: bool
    reset_disable_allowed: bool
    diagnostic_interrupt_disable_allowed: bool
    standby_disable_allowed: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ChassisStatus:
    """The reply to Get Chassis Status.

    `identify` is `None` when the BMC does not report the state of the light. `buttons` is `None` when the BMC does not
    send this optional byte.
    """

    power_on: bool
    power_overload: bool
    interlock: bool
    power_fault: bool
    power_control_fault: bool
    restore_policy: RestorePolicy
    last_power_event: PowerEvent
    intrusion: bool
    front_panel_lockout: bool
    drive_fault: bool
    fan_fault: bool
    identify: IdentifyState | None
    buttons: FrontPanelButtons | None


def parse_chassis(reply: bytes) -> ChassisStatus:
    if len(reply) < 3:
        raise ReplyError(f"The reply to Get Chassis Status has only {len(reply)} bytes")
    power, last_event, state = reply[:3]
    identify = state >> 4 & 0x03
    # The value 3 is reserved.
    identify_known = state & 0x40 and identify != 3
    return ChassisStatus(
        power_on=bool(power & 0x01),
        power_overload=bool(power & 0x02),
        interlock=bool(power & 0x04),
        power_fault=bool(power & 0x08),
        power_control_fault=bool(power & 0x10),
        restore_policy=RestorePolicy(power >> 5 & 0x03),
        last_power_event=PowerEvent(last_event & 0x1F),
        intrusion=bool(state & 0x01),
        front_panel_lockout=bool(state & 0x02),
        drive_fault=bool(state & 0x04),
        fan_fault=bool(state & 0x08),
        identify=IdentifyState(identify) if identify_known else None,
        buttons=parse_buttons(reply[3]) if len(reply) > 3 else None,
    )


def parse_buttons(value: int) -> FrontPanelButtons:
    return FrontPanelButtons(
        power_off_disabled=bool(value & 0x01),
        reset_disabled=bool(value & 0x02),
        diagnostic_interrupt_disabled=bool(value & 0x04),
        standby_disabled=bool(value & 0x08),
        power_off_disable_allowed=bool(value & 0x10),
        reset_disable_allowed=bool(value & 0x20),
        diagnostic_interrupt_disable_allowed=bool(value & 0x40),
        standby_disable_allowed=bool(value & 0x80),
    )


def read_chassis(fd: int) -> ChassisStatus:
    """Read the state of the power, the chassis and the identify light."""
    return parse_chassis(send_command(fd, NETFN_CHASSIS, CMD_GET_CHASSIS_STATUS))


def set_identify(fd: int, enabled: bool) -> None:
    """Turn the identify light on until it is turned off, or turn it off.

    Raise `CompletionError` when the BMC cannot keep the light on without a time limit, because this is optional.
    """
    send_command(fd, NETFN_CHASSIS, CMD_CHASSIS_IDENTIFY, IDENTIFY_ON if enabled else IDENTIFY_OFF)
