from __future__ import annotations

from dataclasses import dataclass
import math

__all__ = ("RATES", "RPM", "UNITS", "Conversion", "signed", "unit_text")

# IPMI 2.0 table 43-15
UNITS = (
    "unspecified",
    "degrees C",
    "degrees F",
    "degrees K",
    "Volts",
    "Amps",
    "Watts",
    "Joules",
    "Coulombs",
    "VA",
    "Nits",
    "lumen",
    "lux",
    "Candela",
    "kPa",
    "PSI",
    "Newton",
    "CFM",
    "RPM",
    "Hz",
    "microsecond",
    "millisecond",
    "second",
    "minute",
    "hour",
    "day",
    "week",
    "mil",
    "inches",
    "feet",
    "cu in",
    "cu feet",
    "mm",
    "cm",
    "m",
    "cu cm",
    "cu m",
    "liters",
    "fluid ounce",
    "radians",
    "steradians",
    "revolutions",
    "cycles",
    "gravities",
    "ounce",
    "pound",
    "ft-lb",
    "oz-in",
    "gauss",
    "gilberts",
    "henry",
    "millihenry",
    "farad",
    "microfarad",
    "ohms",
    "siemens",
    "mole",
    "becquerel",
    "PPM (parts/million)",
    "reserved",
    "Decibels",
    "DbA",
    "DbC",
    "gray",
    "sievert",
    "color temp deg K",
    "bit",
    "kilobit",
    "megabit",
    "gigabit",
    "byte",
    "kilobyte",
    "megabyte",
    "gigabyte",
    "word (data)",
    "dword",
    "qword",
    "line (re. mem. line)",
    "hit",
    "miss",
    "retry",
    "reset",
    "overrun / overflow",
    "underrun",
    "collision",
    "packets",
    "messages",
    "characters",
    "error",
    "correctable error",
    "uncorrectable error",
    "fatal error",
    "grams",
)
RPM = 18
# IPMI 2.0 table 43-1, byte 21
RATES = ("", "per uS", "per ms", "per s", "per minute", "per hour", "per day", "")


def signed(value: int, bits: int) -> int:
    """Return the 2's complement number in the low `bits` bits of `value`."""
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


@dataclass(frozen=True, slots=True, kw_only=True)
class Conversion:
    """The factors that change a raw reading into a value. IPMI 2.0 section 36.3."""

    data_format: int
    linearization: int
    m: int
    b: int
    b_exponent: int
    r_exponent: int

    def convert(self, raw: int) -> float | None:
        """Return the value of a raw reading, or `None` when it has no value."""
        match self.data_format:
            case 0:
                number = raw
            case 1:
                number = raw - 0xFF if raw & 0x80 else raw
            case 2:
                number = signed(raw, 8)
            case _:
                return None
        value = (number * self.m + self.b * 10.0**self.b_exponent) * 10.0**self.r_exponent
        try:
            return self.linearize(value)
        except (ValueError, ZeroDivisionError, OverflowError):
            return None

    def linearize(self, value: float) -> float | None:
        match self.linearization:
            case 0:
                return value
            case 1:
                return math.log(value)
            case 2:
                return math.log10(value)
            case 3:
                return math.log2(value)
            case 4:
                return math.exp(value)
            case 5:
                return math.pow(10, value)
            case 6:
                return math.exp2(value)
            case 7:
                return 1 / value
            case 8:
                return value**2
            case 9:
                return value**3
            case 10:
                return math.sqrt(value)
            case 11:
                return math.cbrt(value)
        return None


def unit_text(unit1: int, base: int, modifier: int) -> str | None:
    """Return the unit of a sensor, or `None` when it has no unit."""
    names = [UNITS[code] if code < len(UNITS) else "unspecified" for code in (base, modifier)]
    rate = unit1 >> 3 & 7
    if base == 0:
        text = ""
    elif rate and not (base == RPM and RATES[rate] == "per minute"):
        text = f"{names[0]} {RATES[rate]}".rstrip()
    elif modifier and (operator := {1: "/", 2: "*"}.get(unit1 >> 1 & 3)):
        text = f"{names[0]} {operator} {names[1]}"
    else:
        text = names[0]
    if unit1 & 1:
        text = f"% {text}".rstrip()
    return text or None
