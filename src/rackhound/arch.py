"""Architecture name canonicalization.

C3 stores the same architecture under several spellings (``amd64`` and
``x86_64``). Its filters expand aliases, so a query matches, but the raw value
that comes back splits a local ``GROUP BY``. The alias groups below are copied
from ``Arch.ALIAS_GROUPS`` in the source application and are treated as data
(ADR-0020).
"""

from __future__ import annotations

ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("amd64", "x86_64"),
    ("i386", "i686"),
    ("arm64", "aarch64"),
    ("armhf", "armv7l"),
    ("ppc64el", "ppc64le"),
    ("powerpc", "ppc"),
)

_ALIASES: dict[str, str] = {
    alias: group[0] for group in ALIAS_GROUPS for alias in group
}


def canonical(name: str | None) -> str | None:
    """Return the canonical spelling of *name*.

    An unknown name is returned lowercased and stripped, so it groups with
    itself and is flagged separately instead of being merged into another
    architecture.
    """

    if name is None:
        return None
    text = name.strip().lower()
    if not text:
        return None
    return _ALIASES.get(text, text)


def is_known(name: str | None) -> bool:
    """Whether *name* belongs to a documented alias group."""

    if name is None:
        return False
    return name.strip().lower() in _ALIASES


def aliases(name: str | None) -> tuple[str, ...]:
    """Every known spelling of *name*, or just *name* when unknown."""

    text = canonical(name)
    if text is None:
        return ()
    for group in ALIAS_GROUPS:
        if group[0] == text:
            return group
    return (text,)
