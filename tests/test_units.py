"""Sizes and counts are parsed locally, never forwarded as units."""

from __future__ import annotations

import pytest

from rackhound.units import SizeError, format_bytes, parse_bytes, parse_int


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (34359738368, 34359738368),
        ("34359738368", 34359738368),
        ("32GiB", 34359738368),
        ("32 GiB", 34359738368),
        ("32G", 34359738368),
        ("32g", 34359738368),
        ("32GB", 32_000_000_000),
        ("1TiB", 1024**4),
        ("512MiB", 512 * 1024**2),
        ("0", 0),
        ("", None),
        (None, None),
    ],
)
def test_parse_bytes(value, expected):
    assert parse_bytes(value) == expected


@pytest.mark.parametrize("value", ["64 GB extra", "many", "12XiB", True])
def test_parse_bytes_rejects(value):
    with pytest.raises(SizeError):
        parse_bytes(value)


def test_format_bytes():
    assert format_bytes(34359738368) == "32 GiB"
    assert format_bytes(1_920_000_000_000) == "1.7 TiB"
    assert format_bytes(None) == "unknown"
    assert format_bytes(512) == "512 B"


def test_parse_int():
    assert parse_int(32) == 32
    assert parse_int("32") == 32
    assert parse_int("") is None
    with pytest.raises(SizeError):
        parse_int("32 threads")
