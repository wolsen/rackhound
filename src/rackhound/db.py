"""SQLite access: schema creation for the build, read-only opens elsewhere.

The build writes into a temporary file and renames it into place, so a failed
build never leaves a half-written catalog. Everything else opens the file
``mode=ro`` with ``PRAGMA query_only`` (ADR-0004, ADR-0016).
"""

from __future__ import annotations

import sqlite3
from importlib import resources
from pathlib import Path
from urllib.parse import quote

SCHEMA_VERSION = 7

BUILD_PRAGMAS = (
    "PRAGMA journal_mode = WAL",
    "PRAGMA synchronous = NORMAL",
    "PRAGMA cache_size = -64000",
    "PRAGMA foreign_keys = ON",
    "PRAGMA temp_store = MEMORY",
)


class CatalogError(RuntimeError):
    """The catalog is missing, unreadable or from an incompatible version."""


def schema_sql() -> str:
    return resources.files("rackhound").joinpath("schema.sql").read_text("utf-8")


def connect_build(path: Path) -> sqlite3.Connection:
    """Create (or replace) a catalog at *path* and apply the schema."""

    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    for pragma in BUILD_PRAGMAS:
        connection.execute(pragma)
    connection.executescript(schema_sql())
    set_meta(connection, "schema_version", str(SCHEMA_VERSION))
    return connection


def connect_catalog(path: Path) -> sqlite3.Connection:
    """Open an existing catalog read-only and verify its schema version."""

    if not path.is_file():
        raise CatalogError(
            f"no catalog at {path}. The catalog ships with the package; "
            "build one with `python -m rackhound.build` (ADR-0019)."
        )
    uri = f"file:{quote(str(path.resolve()))}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.OperationalError as exc:  # pragma: no cover - permissions
        raise CatalogError(f"cannot open {path}: {exc}") from exc
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA foreign_keys = ON")

    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        connection.close()
        raise CatalogError(
            f"catalog schema version {version} does not match this build "
            f"({SCHEMA_VERSION}); rebuild the catalog"
        )
    return connection


def get_meta(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def rebuild_fts(connection: sqlite3.Connection) -> None:
    """Rebuild the full-text index from the relational rows."""

    connection.execute("DELETE FROM machine_fts")
    connection.execute(
        """
        INSERT INTO machine_fts (canonical_id, make, model, label, device_id, devices)
        SELECT
            m.canonical_id,
            coalesce(m.make, ''),
            coalesce(m.model, ''),
            coalesce(m.label, ''),
            coalesce(m.device_id, ''),
            coalesce((
                SELECT group_concat(
                    coalesce(dm.vendor, '') || ' ' || coalesce(dm.model, ''),
                    ' '
                )
                FROM device_instance di
                JOIN device_model dm ON dm.id = di.device_model_id
                WHERE di.machine_id = m.canonical_id
            ), '')
        FROM machine m
        """
    )
