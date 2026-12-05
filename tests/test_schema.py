"""The schema creates, seeds and enforces read-only access."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from rackhound import db


def test_catalog_opens_read_only(catalog_path: Path):
    connection = db.connect_catalog(catalog_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute("INSERT INTO meta (key, value) VALUES ('nope', 'x')")
    finally:
        connection.close()


def test_missing_catalog_is_explained(tmp_path: Path):
    with pytest.raises(db.CatalogError, match="build one"):
        db.connect_catalog(tmp_path / "absent.sqlite")


def test_schema_version_is_recorded(catalog: sqlite3.Connection):
    assert db.get_meta(catalog, "schema_version") == str(db.SCHEMA_VERSION)
    assert catalog.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_link_kinds_are_seeded(catalog: sqlite3.Connection):
    kinds = {row["key"] for row in catalog.execute("SELECT key FROM link_kind")}
    assert {"hosts", "hosted_by", "peer_of", "in_chassis", "contains"} <= kinds


def test_inverse_kinds_are_consistent(catalog: sqlite3.Connection):
    rows = catalog.execute(
        "SELECT key, inverse_key FROM link_kind WHERE inverse_key IS NOT NULL"
    ).fetchall()
    for row in rows:
        inverse = catalog.execute(
            "SELECT inverse_key FROM link_kind WHERE key = ?", (row["inverse_key"],)
        ).fetchone()
        assert inverse is not None, row["key"]
        assert inverse["inverse_key"] == row["key"]


def test_unknown_schema_version_is_rejected(catalog_path: Path):
    raw = sqlite3.connect(catalog_path)
    raw.execute("PRAGMA user_version = 99")
    raw.commit()
    raw.close()
    with pytest.raises(db.CatalogError, match="schema version"):
        db.connect_catalog(catalog_path)
