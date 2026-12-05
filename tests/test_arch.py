"""Architecture spellings collapse to one canonical value (ADR-0020)."""

from __future__ import annotations

import pytest

from rackhound.arch import ALIAS_GROUPS, aliases, canonical, is_known


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("amd64", "amd64"),
        ("x86_64", "amd64"),
        ("X86_64", "amd64"),
        ("aarch64", "arm64"),
        ("arm64", "arm64"),
        ("ppc64le", "ppc64el"),
        ("riscv64", "riscv64"),
        (None, None),
        ("", None),
    ],
)
def test_canonical(raw, expected):
    assert canonical(raw) == expected


def test_known():
    assert is_known("x86_64")
    assert not is_known("riscv64")


def test_aliases_are_symmetric():
    for group in ALIAS_GROUPS:
        for name in group:
            assert canonical(name) == group[0]
            assert set(aliases(name)) == set(group)
