from __future__ import annotations

from truenas_pyipmi.constants import CMD_SET_USER_PASSWORD, NETFN_APP
from truenas_pyipmi.transport import send_command

__all__ = (
    "ENABLE_USER",
    "LONG_PASSWORD",
    "LONG_PASSWORD_LENGTH",
    "PASSWORD_LENGTH",
    "SET_PASSWORD",
    "USER_IDS",
    "enable_user",
    "set_password",
)

# IPMI 2.0 table 22-35
USER_IDS = range(1, 64)
ENABLE_USER = 1
SET_PASSWORD = 2
LONG_PASSWORD = 0x80
PASSWORD_LENGTH = 16
LONG_PASSWORD_LENGTH = 20


def set_password(fd: int, user_id: int, password: str) -> None:
    """Change the password of a BMC user.

    A user with a password of more than 16 characters cannot log in with IPMI 1.5.
    """
    if user_id not in USER_IDS:
        raise ValueError(f"The user ID {user_id} is not from {USER_IDS[0]} to {USER_IDS[-1]}")
    # The errors must not contain the password. An error from encode() would contain it.
    if not password or not password.isascii() or not password.isprintable():
        raise ValueError("The password is empty or has characters that are not printable ASCII")
    if len(password) > LONG_PASSWORD_LENGTH:
        raise ValueError(f"The password has more than {LONG_PASSWORD_LENGTH} characters")
    if len(password) > PASSWORD_LENGTH:
        data = bytes([user_id | LONG_PASSWORD, SET_PASSWORD]) + password.encode().ljust(LONG_PASSWORD_LENGTH, b"\0")
    else:
        data = bytes([user_id, SET_PASSWORD]) + password.encode().ljust(PASSWORD_LENGTH, b"\0")
    send_command(fd, NETFN_APP, CMD_SET_USER_PASSWORD, data)


def enable_user(fd: int, user_id: int) -> None:
    """Let a BMC user log in."""
    if user_id not in USER_IDS:
        raise ValueError(f"The user ID {user_id} is not from {USER_IDS[0]} to {USER_IDS[-1]}")
    # The BMC ignores the password here, and the specification lets us leave it out. ipmitool sends it as zeros.
    send_command(fd, NETFN_APP, CMD_SET_USER_PASSWORD, bytes([user_id, ENABLE_USER]) + bytes(PASSWORD_LENGTH))
