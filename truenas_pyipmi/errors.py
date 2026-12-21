from __future__ import annotations

__all__ = ("BmcTimeoutError", "CompletionError", "IpmiError", "ReplyError")


class IpmiError(Exception):
    """Base class of the errors of this library."""


class CompletionError(IpmiError):
    """The BMC refused a request."""

    def __init__(self, netfn: int, command: int, code: int) -> None:
        super().__init__(f"The BMC refused command {command:#04x} of netfn {netfn:#04x} with code {code:#04x}")
        self.netfn = netfn
        self.command = command
        self.code = code


class BmcTimeoutError(IpmiError):
    """The BMC did not reply in time."""


class ReplyError(IpmiError):
    """The reply of the BMC is too short or has data that is not valid."""
