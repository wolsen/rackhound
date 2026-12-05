"""When the catalog's answers were true (ADR-0029).

The catalog ships inside the snap, so a week-old file is normal operation. Age
is reported with every answer; it is never a reason to refuse one.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any


def catalog_built_at(connection: sqlite3.Connection) -> str | None:
    """The instant the catalog's data was true, from the build metadata."""

    row = connection.execute(
        "SELECT value FROM meta WHERE key = 'build.finished_at'"
    ).fetchone()
    stamp = row["value"] if row else None
    if not stamp:
        row = connection.execute(
            "SELECT max(last_seen_at) AS value FROM machine"
        ).fetchone()
        stamp = row["value"] if row else None
    return stamp or None


def catalog_age_days(connection: sqlite3.Connection) -> float | None:
    stamp = catalog_built_at(connection)
    if not stamp:
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return (datetime.now(UTC) - moment).total_seconds() / 86400


def provenance(
    connection: sqlite3.Connection, *, include_age: bool = True
) -> dict[str, Any]:
    """The catalog's provenance, for envelopes and the dump's meta record.

    ``include_age`` is false for the dump, which must stay byte-identical for
    the same catalog: age belongs to the moment of reading, not to the file.
    """

    built = catalog_built_at(connection)
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    result: dict[str, Any] = {
        "catalog_built_at": built,
        "schema_version": version,
    }
    if include_age:
        age = catalog_age_days(connection)
        result["age_days"] = round(age, 2) if age is not None else None
    return result
