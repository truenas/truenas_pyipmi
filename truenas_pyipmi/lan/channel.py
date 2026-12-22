from __future__ import annotations

from truenas_pyipmi.constants import (
    CMD_GET_CHANNEL_ACCESS,
    CMD_GET_CHANNEL_INFO,
    CMD_SET_CHANNEL_ACCESS,
    NETFN_APP,
    NOT_READY_CODES,
)
from truenas_pyipmi.errors import CompletionError, ReplyError
from truenas_pyipmi.transport import send_command

__all__ = (
    "ACCESS_ALWAYS",
    "CHANNELS",
    "MEDIUM_LAN",
    "PRIVILEGE_ADMINISTRATOR",
    "STORED",
    "VOLATILE",
    "enable_access",
    "read_channels",
)

# IPMI 2.0 table 6-1. The other channels are reserved or are the system interface.
CHANNELS = range(0x0C)
# IPMI 2.0 table 6-3
MEDIUM_LAN = 4
# IPMI 2.0 table 22-27
STORED = 0x40
VOLATILE = 0x80
ACCESS_ALWAYS = 2
PRIVILEGE_ADMINISTRATOR = 4


def read_channels(fd: int) -> tuple[int, ...]:
    """Return the numbers of the LAN channels."""
    channels = []
    for channel in CHANNELS:
        try:
            reply = send_command(fd, NETFN_APP, CMD_GET_CHANNEL_INFO, bytes([channel]))
        except CompletionError as error:
            if error.code in NOT_READY_CODES:
                raise
            # A BMC refuses the number of a channel that it does not have.
            continue
        if len(reply) < 2:
            raise ReplyError(f"The reply to Get Channel Info has only {len(reply)} bytes")
        if reply[1] & 0x7F == MEDIUM_LAN:
            channels.append(channel)
    return tuple(channels)


def enable_access(fd: int, channel: int) -> None:
    """Let users log in through the channel at all times with a privilege up to administrator.

    This changes the stored setting and the setting that is in use now.
    """
    for copy in (STORED, VOLATILE):
        reply = send_command(fd, NETFN_APP, CMD_GET_CHANNEL_ACCESS, bytes([channel, copy]))
        if len(reply) < 2:
            raise ReplyError(f"The reply to Get Channel Access has only {len(reply)} bytes")
        # Keep the bits for alerts and authentication.
        access = copy | reply[0] & 0x38 | ACCESS_ALWAYS
        data = bytes([channel, access, copy | PRIVILEGE_ADMINISTRATOR])
        send_command(fd, NETFN_APP, CMD_SET_CHANNEL_ACCESS, data)
