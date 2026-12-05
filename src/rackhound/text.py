"""Text normalisation for device model matching.

People type `connectx7` and `bluefield2`; the inventory stores `ConnectX-7`
and `BlueField-2`. Comparisons therefore run on a normalised form with case,
spaces and common punctuation removed.
"""

from __future__ import annotations

SEPARATORS = frozenset("-_. /()[],:+*")


def normalise_pattern(text: str | None) -> str:
    if not text:
        return ""
    return "".join(ch for ch in text.lower() if ch not in SEPARATORS)
