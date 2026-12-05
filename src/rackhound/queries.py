"""Query construction for the read-only surface.

Structured flags become parameterised SQL. ``--sql`` is the escape hatch and is
executed on the same read-only connection (ADR-0004).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from rackhound import arch
from rackhound.text import normalise_pattern


@dataclass
class FindSpec:
    category: tuple[str, ...] = ()
    arch: tuple[str, ...] = ()
    threads_gte: int | None = None
    cores_gte: int | None = None
    memory_gte: int | None = None
    make: str | None = None
    model: str | None = None
    datacenter: tuple[str, ...] = ()
    rack: str | None = None
    location: str | None = None
    media: tuple[str, ...] = ()
    nvme_gte: int | None = None
    rotational_gte: int | None = None
    gpu: int | None = None
    nic: int | None = None
    nic_ports: int | None = None
    nvme_models: tuple[str | tuple[str, int], ...] = ()
    rotational_models: tuple[str | tuple[str, int], ...] = ()
    gpu_models: tuple[str | tuple[str, int], ...] = ()
    nic_models: tuple[str | tuple[str, int], ...] = ()
    device_models: tuple[str | tuple[str, int], ...] = ()
    text: str | None = None
    host: str | None = None
    link_kind: str | None = None
    limit: int = 50
    order: str = "memory"
    sql: str | None = None
    sql_params: Sequence[Any] = field(default_factory=tuple)


_DEVICE_CTE = """
WITH dev AS (
    SELECT
        di.machine_id,
        SUM(CASE WHEN dm.category = 'storage' AND dm.media = 'nvme'
                 THEN di.count ELSE 0 END) AS nvme,
        SUM(CASE WHEN dm.category = 'storage' AND dm.media = 'rotational'
                 THEN di.count ELSE 0 END) AS rotational,
        SUM(CASE WHEN dm.category = 'storage' AND dm.media = 'ssd'
                 THEN di.count ELSE 0 END) AS ssd,
        SUM(CASE WHEN dm.subsystem = 'gpu'
                      AND dm.category IN ('accelerator', 'video')
                 THEN di.count ELSE 0 END) AS gpu,
        SUM(CASE WHEN dm.category = 'network'
                      AND coalesce(dm.subsystem, '') <> 'wireless'
                 THEN di.count ELSE 0 END) AS nic_ports
    FROM device_instance di
    JOIN device_model dm ON dm.id = di.device_model_id
    GROUP BY di.machine_id
),
nic AS (
    SELECT
        di.machine_id,
        CASE
            WHEN di.pci_slot <> '' THEN di.pci_slot
            WHEN coalesce(di.serial, '') <> '' THEN 'serial:' || di.serial
            ELSE 'instance:' || di.id
        END AS card_key,
        dm.id AS model_id,
        dm.search_key AS search_key,
        SUM(di.count) AS ports
    FROM device_instance di
    JOIN device_model dm ON dm.id = di.device_model_id
    WHERE dm.category = 'network'
      AND coalesce(dm.subsystem, '') <> 'wireless'
    GROUP BY di.machine_id, card_key, dm.id
),
nic_cards AS (
    SELECT machine_id, count(*) AS cards FROM nic GROUP BY machine_id
)
"""

_BASE = """
SELECT
    m.canonical_id,
    m.device_id,
    m.label,
    m.make,
    m.model,
    m.arch_canonical AS arch,
    m.category,
    m.cpu_threads,
    m.memory_total_bytes AS memory,
    m.cpu_model,
    coalesce(p.datacenter, l.name) AS location,
    p.rack,
    coalesce(d.nvme, 0) AS nvme,
    coalesce(d.rotational, 0) AS rotational,
    coalesce(d.ssd, 0) AS ssd,
    coalesce(d.gpu, 0) AS gpu,
    coalesce(nc.cards, 0) AS nic
FROM machine m
LEFT JOIN dev d ON d.machine_id = m.canonical_id
LEFT JOIN nic_cards nc ON nc.machine_id = m.canonical_id
LEFT JOIN location l ON l.id = m.location_id
LEFT JOIN (
    SELECT machine_id, max(datacenter) AS datacenter, max(rack) AS rack,
           max(frame) AS frame, max(shelf) AS shelf, max(slot) AS slot
    FROM placement GROUP BY machine_id
) p ON p.machine_id = m.canonical_id
"""

_ORDERS = {
    "memory": "memory DESC NULLS LAST, m.canonical_id",
    "threads": "cpu_threads DESC NULLS LAST, m.canonical_id",
    "id": "m.canonical_id",
    "location": "location, m.canonical_id",
}


def _fts_query(text: str) -> str:
    words = [word for word in text.replace('"', " ").split() if word]
    return " ".join(f'"{word}"' for word in words) or '""'


_DEVICE_MATCH = """
EXISTS (
    SELECT 1
    FROM device_instance di_m
    JOIN device_model dm_m ON dm_m.id = di_m.device_model_id
    WHERE di_m.machine_id = m.canonical_id
      AND dm_m.search_key LIKE ?
      {extra}
    GROUP BY di_m.machine_id
    HAVING SUM(di_m.count) >= ?
)
"""


def _device_patterns(
    where: list[str], params: list[Any], patterns: tuple[Any, ...], extra: str
) -> None:
    """Require a minimum number of matching devices per pattern.

    A bare string means at least one; ``(pattern, minimum)`` sets the floor.
    Repeated patterns are ANDed.
    """

    for entry in patterns:
        if isinstance(entry, str):
            pattern, minimum = entry, 1
        else:
            pattern, minimum = entry
        needle = normalise_pattern(pattern)
        if not needle:
            continue
        where.append(_DEVICE_MATCH.format(extra=extra))
        params.extend([f"%{needle}%", max(1, int(minimum))])


def build_find(
    spec: FindSpec, connection: sqlite3.Connection | None = None
) -> tuple[str, list[Any]]:
    if spec.sql:
        return spec.sql, list(spec.sql_params)

    where: list[str] = []
    params: list[Any] = []
    join = ""

    if spec.category:
        # The source capitalises these ("Server"), the CLI does not.
        where.append(
            "lower(m.category) IN (" + ",".join("?" * len(spec.category)) + ")"
        )
        params.extend(name.lower() for name in spec.category)
    if spec.arch:
        canonical = sorted({arch.canonical(name) or name for name in spec.arch})
        where.append("m.arch_canonical IN (" + ",".join("?" * len(canonical)) + ")")
        params.extend(canonical)
    if spec.threads_gte is not None:
        where.append("m.cpu_threads >= ?")
        params.append(spec.threads_gte)
    if spec.cores_gte is not None:
        where.append("m.cpu_cores >= ?")
        params.append(spec.cores_gte)
    if spec.memory_gte is not None:
        where.append("m.memory_total_bytes >= ?")
        params.append(spec.memory_gte)
    if spec.make:
        where.append("m.make LIKE ?")
        params.append(f"%{spec.make}%")
    if spec.model:
        where.append("m.model LIKE ?")
        params.append(f"%{spec.model}%")
    if spec.rack:
        from rackhound.locations import matching_ids

        if connection is None:
            raise ValueError("rack filtering needs a connection")
        clause = "p.rack LIKE ?"
        params.append(f"%{spec.rack}%")
        rack_ids = matching_ids(connection, spec.rack, kind="rack")
        if rack_ids:
            clause += " OR m.location_id IN (" + ",".join("?" * len(rack_ids)) + ")"
            params.extend(rack_ids)
        where.append(f"({clause})")
    if spec.location:
        where.append(
            "(l.name LIKE ? OR p.rack LIKE ? OR p.datacenter LIKE ? "
            "OR p.frame LIKE ? OR p.shelf LIKE ? OR p.slot LIKE ?)"
        )
        params.extend([f"%{spec.location}%"] * 6)
    if spec.datacenter:
        from rackhound.locations import descendant_ids

        if connection is None:
            raise ValueError("datacenter filtering needs a connection")
        placeholders = ",".join("?" * len(spec.datacenter))
        location_ids: list[int] = []
        for name in spec.datacenter:
            location_ids.extend(descendant_ids(connection, name))
        clause = f"p.datacenter IN ({placeholders})"
        params.extend(spec.datacenter)
        if location_ids:
            clause += " OR m.location_id IN (" + ",".join("?" * len(location_ids)) + ")"
            params.extend(location_ids)
        where.append(f"({clause})")

    if spec.media:
        clauses = []
        for name in spec.media:
            lowered = name.lower()
            if lowered == "nvme":
                clauses.append("coalesce(d.nvme, 0) > 0")
            elif lowered in ("rotational", "hdd", "spinning"):
                clauses.append("coalesce(d.rotational, 0) > 0")
            elif lowered in ("ssd", "solid"):
                clauses.append("coalesce(d.ssd, 0) > 0")
            else:
                raise ValueError(f"unknown media {name!r}")
        where.append("(" + " OR ".join(clauses) + ")")
    if spec.nvme_gte is not None:
        where.append("coalesce(d.nvme, 0) >= ?")
        params.append(spec.nvme_gte)
    if spec.rotational_gte is not None:
        where.append("coalesce(d.rotational, 0) >= ?")
        params.append(spec.rotational_gte)
    if spec.gpu is not None:
        where.append("coalesce(d.gpu, 0) >= ?")
        params.append(spec.gpu)
    if spec.nic_ports is not None:
        where.append(
            "(SELECT count(*) FROM nic WHERE nic.machine_id = m.canonical_id "
            "AND nic.ports >= ?) >= ?"
        )
        params.extend([spec.nic_ports, max(1, spec.nic or 1)])
    elif spec.nic is not None:
        where.append("coalesce(nc.cards, 0) >= ?")
        params.append(spec.nic)
    _device_patterns(
        where,
        params,
        spec.nvme_models,
        "AND dm_m.category = 'storage'",
    )
    _device_patterns(
        where,
        params,
        spec.rotational_models,
        "AND dm_m.category = 'storage' AND di_m.rotational = 1",
    )
    _device_patterns(
        where,
        params,
        spec.gpu_models,
        "AND dm_m.subsystem = 'gpu' AND dm_m.category IN ('accelerator', 'video')",
    )
    for entry in spec.nic_models:
        if isinstance(entry, str):
            pattern, minimum = entry, 1
        else:
            pattern, minimum = entry
        needle = normalise_pattern(pattern)
        if not needle:
            continue
        where.append(
            "(SELECT count(*) FROM nic WHERE nic.machine_id = m.canonical_id "
            "AND nic.search_key LIKE ?) >= ?"
        )
        params.extend([f"%{needle}%", max(1, int(minimum))])
    _device_patterns(where, params, spec.device_models, "")
    if spec.host:
        where.append("(m.device_id LIKE ? OR m.label LIKE ?)")
        params.extend([f"%{spec.host}%", f"%{spec.host}%"])
    if spec.text:
        join = " JOIN machine_fts f ON f.canonical_id = m.canonical_id "
        where.append("machine_fts MATCH ?")
        params.append(_fts_query(spec.text))
    if spec.link_kind:
        where.append(
            "EXISTS (SELECT 1 FROM machine_link ml "
            "WHERE ml.machine_id = m.canonical_id AND ml.kind = ?)"
        )
        params.append(spec.link_kind)

    sql = _DEVICE_CTE + _BASE + join
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY " + _ORDERS.get(spec.order, _ORDERS["memory"])
    sql += " LIMIT ?"
    params.append(max(1, spec.limit))
    return sql, params


def run_find(connection: sqlite3.Connection, spec: FindSpec) -> list[sqlite3.Row]:
    sql, params = build_find(spec, connection)
    cursor = connection.execute(sql, params)
    return cursor.fetchall()


def counts(connection: sqlite3.Connection) -> dict[str, int]:
    result: dict[str, int] = {}
    for table in (
        "machine",
        "location",
        "placement",
        "device_model",
        "device_instance",
        "memory_module",
        "network_port",
        "machine_link",
        "source_record",
        "data_issue",
    ):
        result[table] = int(
            connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        )
    return result


@dataclass(frozen=True)
class MachineMatch:
    canonical_id: str
    device_id: str | None
    label: str | None


def resolve_machine(
    connection: sqlite3.Connection, identifier: str
) -> tuple[MachineMatch | None, tuple[MachineMatch, ...]]:
    """Resolve a canonical ID, device ID or label to a machine.

    Returns the match and, when a name is shared, an empty match with every
    candidate so the caller can list them. A canonical ID wins outright; names
    are recorded as found (ADR-0023) and are not guaranteed unique.
    """

    def as_match(row: sqlite3.Row) -> MachineMatch:
        return MachineMatch(
            canonical_id=row["canonical_id"],
            device_id=row["device_id"],
            label=row["label"],
        )

    row = connection.execute(
        "SELECT canonical_id, device_id, label FROM machine WHERE canonical_id = ?",
        (identifier,),
    ).fetchone()
    if row is not None:
        return as_match(row), ()

    rows = connection.execute(
        "SELECT canonical_id, device_id, label FROM machine "
        "WHERE lower(device_id) = lower(?) OR lower(label) = lower(?) "
        "ORDER BY canonical_id",
        (identifier, identifier),
    ).fetchall()
    matches = tuple(as_match(candidate) for candidate in rows)
    if len(matches) == 1:
        return matches[0], ()
    return None, matches


def show_machine(
    connection: sqlite3.Connection, canonical_id: str
) -> dict[str, Any] | None:
    machine = connection.execute(
        "SELECT * FROM machine WHERE canonical_id = ?", (canonical_id,)
    ).fetchone()
    if machine is None:
        return None

    from rackhound.locations import location_path

    result: dict[str, Any] = dict(machine)
    result["location_path"] = location_path(connection, machine["location_id"])
    result["placements"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM placement WHERE machine_id = ? ORDER BY id",
            (canonical_id,),
        )
    ]
    result["devices"] = [
        dict(row)
        for row in connection.execute(
            """
            SELECT dm.category, dm.subsystem, dm.bus, dm.media, dm.vendor,
                   dm.model, dm.form_factor, di.count, di.size_bytes,
                   di.rotational, di.serial, di.firmware, di.identifier,
                   di.subsystem_identifier, di.pci_slot, di.port_index, di.source
            FROM device_instance di
            JOIN device_model dm ON dm.id = di.device_model_id
            WHERE di.machine_id = ?
            ORDER BY dm.category, dm.vendor, dm.model, di.identifier
            """,
            (canonical_id,),
        )
    ]
    result["memory_modules"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM memory_module WHERE machine_id = ? "
            "ORDER BY bank_locator, locator, size_bytes DESC",
            (canonical_id,),
        )
    ]
    result["ports"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM network_port WHERE machine_id = ? ORDER BY name",
            (canonical_id,),
        )
    ]
    result["links"] = [
        dict(row)
        for row in connection.execute(
            """
            SELECT l.kind, l.related_machine_id, l.directed, l.notes, l.source,
                   r.make AS related_make, r.model AS related_model
            FROM machine_link l
            LEFT JOIN machine m ON m.canonical_id = l.machine_id
            LEFT JOIN machine r ON r.canonical_id = l.related_machine_id
            WHERE l.machine_id = ?
            ORDER BY l.kind, l.related_machine_id
            """,
            (canonical_id,),
        )
    ]
    result["source_ids"] = [
        dict(row)
        for row in connection.execute(
            "SELECT source, key, url FROM machine_source_id WHERE machine_id = ?",
            (canonical_id,),
        )
    ]
    return result
