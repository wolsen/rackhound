"""Size and integer parsing shared by the build and the query surface.

The C3 filter takes memory in bytes and applies a raw ``int()``. A unit suffix
in the query string produces an HTTP 500 and a space produces a silently wrong
match, so values are converted locally before they ever reach the API
(ADR-0003).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

BINARY = {
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "tib": 1024**4,
    "pib": 1024**5,
}
DECIMAL = {
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
    "tb": 1000**4,
    "pb": 1000**5,
}
# A bare "G" is traditionally a binary gigabyte in memory sizing.
BARE = {"k": BINARY["kib"], "m": BINARY["mib"], "g": BINARY["gib"], "t": BINARY["tib"]}

SIZE = re.compile(
    r"^\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>[a-z]{1,3})?\s*$", re.IGNORECASE
)


class SizeError(ValueError):
    """A size could not be interpreted."""


def parse_bytes(value: object) -> int | None:
    """Return *value* as a number of bytes, or ``None`` when it is unknown.

    Accepts ints, floats and strings with optional binary or decimal units.
    A value with no unit is already bytes, matching the API contract.
    """

    if value is None:
        return None
    if isinstance(value, bool):
        raise SizeError("a boolean is not a size")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not value.is_integer():
            raise SizeError(f"fractional bytes: {value!r}")
        parsed = int(value)
        return parsed if parsed >= 0 else None
    if not isinstance(value, str):
        raise SizeError(f"not a size: {value!r}")

    text = value.strip()
    if not text:
        return None
    match = SIZE.match(text)
    if not match:
        raise SizeError(f"not a size: {value!r}")

    number = Decimal(match.group("number"))
    unit = (match.group("unit") or "").lower()
    try:
        if not unit:
            multiplier = 1
        elif unit in BINARY:
            multiplier = BINARY[unit]
        elif unit in DECIMAL:
            multiplier = DECIMAL[unit]
        elif unit in BARE:
            multiplier = BARE[unit]
        else:
            raise SizeError(f"unknown unit {unit!r} in {value!r}")
        result = number * multiplier
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise SizeError(f"not a size: {value!r}") from exc

    if result != result.to_integral_value():
        raise SizeError(f"not a whole number of bytes: {value!r}")
    return int(result)


def format_bytes(value: int | None) -> str:
    """Render bytes with a binary unit, or ``unknown``."""

    if value is None:
        return "unknown"
    if value < 1024:
        return f"{value} B"
    for suffix, factor in (
        ("TiB", BINARY["tib"]),
        ("GiB", BINARY["gib"]),
        ("MiB", BINARY["mib"]),
        ("KiB", BINARY["kib"]),
    ):
        if value >= factor:
            scaled = value / factor
            if scaled == int(scaled):
                return f"{int(scaled)} {suffix}"
            return f"{scaled:.1f} {suffix}"
    return f"{value} B"  # pragma: no cover - covered by the KiB branch


def parse_int(value: object, *, field: str = "value") -> int | None:
    """Parse a thread or core count, accepting ``32`` and ``"32"``."""

    if value is None:
        return None
    if isinstance(value, bool):
        raise SizeError(f"{field} is not an integer: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit():
            return int(text)
    raise SizeError(f"{field} is not an integer: {value!r}")
