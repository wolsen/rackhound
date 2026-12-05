"""Location tree helpers (ADR-0010)."""

from __future__ import annotations

import sqlite3
from typing import Any

KINDS = ("site", "datacenter", "room", "rack", "frame", "shelf", "unit", "unknown")


def ensure_location(
    connection: sqlite3.Connection,
    name: str,
    *,
    kind: str = "unknown",
    parent_id: int | None = None,
) -> int:
    """Return the id of a location, creating it when absent."""

    text = name.strip()
    if not text:
        raise ValueError("location name is empty")
    if kind not in KINDS:
        raise ValueError(f"unknown location kind {kind!r}")

    row = connection.execute(
        "SELECT id FROM location WHERE kind = ? AND name = ? AND parent_id IS ?",
        (kind, text, parent_id),
    ).fetchone()
    if row:
        return int(row["id"] or 0)

    cursor = connection.execute(
        "INSERT INTO location (name, kind, parent_id) VALUES (?, ?, ?)",
        (text, kind, parent_id),
    )
    return int(cursor.lastrowid or 0)


def location_path(
    connection: sqlite3.Connection, location_id: int | None
) -> str | None:
    """Render a location as ``datacenter / rack / frame``."""

    if location_id is None:
        return None
    row = connection.execute(
        """
        WITH RECURSIVE chain(id, name, parent_id, depth) AS (
            SELECT id, name, parent_id, 0 FROM location WHERE id = ?
            UNION ALL
            SELECT l.id, l.name, l.parent_id, chain.depth + 1
            FROM location l JOIN chain ON chain.parent_id = l.id
        )
        SELECT group_concat(name, ' / ') AS path
        FROM (SELECT name FROM chain ORDER BY depth DESC)
        """,
        (location_id,),
    ).fetchone()
    return row["path"] if row else None


def descendant_ids(connection: sqlite3.Connection, name: str) -> list[int]:
    """Every location id whose name matches, plus everything beneath it."""

    rows = connection.execute(
        """
        WITH RECURSIVE seeds(id) AS (
            SELECT id FROM location WHERE name = ?
        ), tree(id) AS (
            SELECT id FROM seeds
            UNION
            SELECT l.id FROM location l JOIN tree ON l.parent_id = tree.id
        )
        SELECT id FROM tree
        """,
        (name,),
    ).fetchall()
    return [int(row["id"]) for row in rows]


def matching_ids(
    connection: sqlite3.Connection, pattern: str, *, kind: str | None = None
) -> list[int]:
    """Ids of locations whose name matches, plus everything beneath them."""

    rows = connection.execute(
        "SELECT id, name FROM location WHERE name LIKE ? AND (? IS NULL OR kind = ?)",
        (f"%{pattern}%", kind, kind),
    ).fetchall()
    found: list[int] = []
    for row in rows:
        found.extend(descendant_ids(connection, row["name"]))
    return sorted(set(found))


def placement_of(connection: Any, canonical_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM placement WHERE machine_id = ? ORDER BY id DESC LIMIT 1",
        (canonical_id,),
    ).fetchone()
    return dict(row) if row else None
