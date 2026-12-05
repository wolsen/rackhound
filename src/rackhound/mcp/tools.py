# SPDX-License-Identifier: AGPL-3.0-only
"""The read-only operations behind the MCP tools.

These are plain functions over a read-only connection, so they can be tested
without a transport. Every result carries the catalog's provenance (ADR-0029).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from rackhound import export
from rackhound.locations import location_path
from rackhound.mcp.caps import current as current_capabilities
from rackhound.provenance import provenance
from rackhound.queries import (
    FindSpec,
    counts,
    resolve_machine,
    run_find,
    show_machine,
)

_READ_ONLY_STATEMENTS = {"select", "with", "pragma", "explain"}


def _memory_bytes(gib: int | None) -> int | None:
    if gib is None:
        return None
    if gib < 1:
        raise ValueError("min_memory_gib must be at least 1")
    return gib * 1024**3


def find_machines(
    connection: sqlite3.Connection,
    *,
    category: list[str] | None = None,
    arch: list[str] | None = None,
    min_threads: int | None = None,
    min_cores: int | None = None,
    min_memory_gib: int | None = None,
    make: str | None = None,
    model: str | None = None,
    datacenter: list[str] | None = None,
    rack: str | None = None,
    location: str | None = None,
    nic_cards: int | None = None,
    nic_ports_per_card: int | None = None,
    nic_model: str | None = None,
    gpu_min: int | None = None,
    gpu_model: str | None = None,
    nvme_min: int | None = None,
    nvme_model: str | None = None,
    rotational_min: int | None = None,
    device: str | None = None,
    text: str | None = None,
    host: str | None = None,
    limit: int = 25,
    order: str = "memory",
) -> dict[str, Any]:
    """Filter the catalog. Every filter is a minimum, never an exact match."""

    spec = FindSpec(
        category=tuple(category or ()),
        arch=tuple(arch or ()),
        threads_gte=min_threads,
        cores_gte=min_cores,
        memory_gte=_memory_bytes(min_memory_gib),
        make=make,
        model=model,
        datacenter=tuple(datacenter or ()),
        rack=rack,
        location=location,
        nic=nic_cards,
        nic_ports=nic_ports_per_card,
        gpu=gpu_min,
        nvme_gte=nvme_min,
        rotational_gte=rotational_min,
        nic_models=((nic_model, 1),) if nic_model else (),
        gpu_models=((gpu_model, 1),) if gpu_model else (),
        nvme_models=((nvme_model, 1),) if nvme_model else (),
        device_models=(device,) if device else (),
        text=text,
        host=host,
        limit=max(1, min(limit, 500)),
        order=order,
    )
    rows = run_find(connection, spec)
    result: dict[str, Any] = provenance(connection)
    result["count"] = len(rows)
    result["machines"] = [dict(row) for row in rows]
    return result


def machine_detail(connection: sqlite3.Connection, identifier: str) -> dict[str, Any]:
    """Everything known about one machine, by canonical ID or name."""

    result: dict[str, Any] = provenance(connection)
    match, candidates = resolve_machine(connection, identifier)
    if match is None:
        result["found"] = False
        result["canonical_id"] = identifier
        if candidates:
            result["candidates"] = [candidate.canonical_id for candidate in candidates]
        return result
    record = show_machine(connection, match.canonical_id)
    if record is None:  # pragma: no cover - the row exists if it resolved
        result["found"] = False
        result["canonical_id"] = identifier
        return result
    result["found"] = True
    result["canonical_id"] = match.canonical_id
    result["machine"] = export.scrub_machine(record)
    return result


def catalog_status(connection: sqlite3.Connection) -> dict[str, Any]:
    """Catalog age, build provenance, counts and data-quality findings."""

    issues = [
        dict(row)
        for row in connection.execute(
            "SELECT kind, count(*) AS count FROM data_issue "
            "GROUP BY kind ORDER BY count DESC"
        )
    ]
    result: dict[str, Any] = provenance(connection)
    result["counts"] = counts(connection)
    result["data_issues"] = issues
    return result


def locations(connection: sqlite3.Connection) -> dict[str, Any]:
    """The location tree, with a readable path per node."""

    rows = connection.execute(
        "SELECT id, name, kind, parent_id FROM location ORDER BY id"
    ).fetchall()
    nodes = [
        {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "parent_id": row["parent_id"],
            "path": location_path(connection, row["id"]),
        }
        for row in rows
    ]
    result: dict[str, Any] = provenance(connection)
    result["count"] = len(nodes)
    result["locations"] = nodes
    return result


def device_summary(
    connection: sqlite3.Connection, *, limit: int = 50
) -> dict[str, Any]:
    """Which device models are in the fleet, and how many machines carry them."""

    rows = connection.execute(
        """
        SELECT dm.category, coalesce(dm.vendor, '') AS vendor,
               coalesce(dm.model, '') AS model,
               count(DISTINCT di.machine_id) AS machine_count,
               sum(di.count) AS total_count
        FROM device_instance di
        JOIN device_model dm ON dm.id = di.device_model_id
        GROUP BY dm.category, dm.vendor, dm.model
        ORDER BY machine_count DESC, total_count DESC, dm.category, dm.model
        LIMIT ?
        """,
        (max(1, min(limit, 500)),),
    ).fetchall()
    result: dict[str, Any] = provenance(connection)
    result["count"] = len(rows)
    result["devices"] = [dict(row) for row in rows]
    return result


def run_sql(
    connection: sqlite3.Connection, query: str, *, limit: int = 100
) -> dict[str, Any]:
    """One read-only statement, for callers whose token allows it."""

    if not current_capabilities().sql:
        raise PermissionError("this token is read-only; SQL is not enabled for it")
    statement = query.strip()
    if not statement:
        raise ValueError("empty query")
    first = statement.split(None, 1)[0].lower()
    if first not in _READ_ONLY_STATEMENTS:
        raise ValueError(
            f"only {', '.join(sorted(_READ_ONLY_STATEMENTS))} statements are allowed"
        )
    if ";" in statement.rstrip().rstrip(";"):
        raise ValueError("one statement per call")
    rows = connection.execute(statement.rstrip().rstrip(";")).fetchmany(
        max(1, min(limit, 1000))
    )
    result: dict[str, Any] = provenance(connection)
    result["count"] = len(rows)
    result["columns"] = list(rows[0].keys()) if rows else []
    result["rows"] = [dict(row) for row in rows]
    return result
