"""The derived JSONL dump: the human-readable inspection surface (ADR-0017).

Nothing reads this back. Columns are allow-listed: serials and raw source
records are deliberately absent (ADR-0015).
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rackhound.locations import location_path
from rackhound.provenance import provenance

# (file name, SQL, ordered column names). The SQL order is explicit so two
# builds produce a diffable file.
ENTITIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "machines.jsonl",
        """
        SELECT canonical_id, label, device_id, make, model, arch_raw, arch_canonical,
               category, state, ownership, is_confidential,
               memory_total_bytes, memory_max_bytes, cpu_model, cpu_threads,
               cpu_cores, location_id, first_seen_at, last_seen_at
        FROM machine ORDER BY canonical_id
        """,
        (
            "canonical_id",
            "label",
            "device_id",
            "make",
            "model",
            "arch_raw",
            "arch_canonical",
            "category",
            "state",
            "ownership",
            "is_confidential",
            "memory_total_bytes",
            "memory_max_bytes",
            "cpu_model",
            "cpu_threads",
            "cpu_cores",
            "location_id",
            "location_path",
            "first_seen_at",
            "last_seen_at",
        ),
    ),
    (
        "devices.jsonl",
        """
        SELECT di.machine_id, dm.category, dm.subsystem, dm.bus, dm.media,
               dm.vendor, dm.model, dm.form_factor, di.count, di.size_bytes,
               di.rotational, di.identifier, di.subsystem_identifier,
               di.pci_slot, di.port_index, di.source
        FROM device_instance di
        JOIN device_model dm ON dm.id = di.device_model_id
        ORDER BY di.machine_id, dm.category, dm.vendor, dm.model, di.identifier
        """,
        (
            "machine_id",
            "category",
            "subsystem",
            "bus",
            "media",
            "vendor",
            "model",
            "form_factor",
            "count",
            "size_bytes",
            "rotational",
            "identifier",
            "subsystem_identifier",
            "pci_slot",
            "port_index",
            "source",
        ),
    ),
    (
        "memory_modules.jsonl",
        """
        SELECT machine_id, locator, bank_locator, size_bytes, speed_mts,
               part_number, rank, form_factor, source
        FROM memory_module
        ORDER BY machine_id, bank_locator, locator, size_bytes DESC
        """,
        (
            "machine_id",
            "locator",
            "bank_locator",
            "size_bytes",
            "speed_mts",
            "part_number",
            "rank",
            "form_factor",
            "source",
        ),
    ),
    (
        "placements.jsonl",
        """
        SELECT machine_id, datacenter, rack, frame, shelf, slot, pdu_make,
               pdu_ip, outlet, switch_make, switch_ip, switch_port, source
        FROM placement ORDER BY machine_id, id
        """,
        (
            "machine_id",
            "datacenter",
            "rack",
            "frame",
            "shelf",
            "slot",
            "pdu_make",
            "pdu_ip",
            "outlet",
            "switch_make",
            "switch_ip",
            "switch_port",
            "source",
        ),
    ),
    (
        "locations.jsonl",
        """
        SELECT id, name, kind, parent_id FROM location ORDER BY id
        """,
        ("id", "name", "kind", "parent_id"),
    ),
    (
        "links.jsonl",
        """
        SELECT machine_id, related_machine_id, kind, directed, notes, source
        FROM machine_link ORDER BY machine_id, kind, related_machine_id
        """,
        (
            "machine_id",
            "related_machine_id",
            "kind",
            "directed",
            "notes",
            "source",
        ),
    ),
    (
        "network_ports.jsonl",
        """
        SELECT machine_id, name, hardware_address, port_type, speed, use,
               switch_make, switch_ip, switch_port, outlet, source
        FROM network_port ORDER BY machine_id, name, id
        """,
        (
            "machine_id",
            "name",
            "hardware_address",
            "port_type",
            "speed",
            "use",
            "switch_make",
            "switch_ip",
            "switch_port",
            "outlet",
            "source",
        ),
    ),
    (
        "data_issues.jsonl",
        """
        SELECT kind, machine_id, detail, detected_at
        FROM data_issue ORDER BY kind, machine_id, detail
        """,
        ("kind", "machine_id", "detail", "detected_at"),
    ),
)


def _record(
    connection: sqlite3.Connection, row: sqlite3.Row, columns: tuple[str, ...]
) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for column in columns:
        if column == "location_path":
            record[column] = location_path(connection, row["location_id"])
        else:
            record[column] = row[column]
    return record


def iter_entity(connection: sqlite3.Connection, index: int) -> Iterator[dict[str, Any]]:
    _name, sql, columns = ENTITIES[index]
    for row in connection.execute(sql):
        yield _record(connection, row, columns)


def meta_record(connection: sqlite3.Connection) -> dict[str, Any]:
    """Stable provenance for the dump tree.

    Deliberately has no age: the dump is byte-identical for the same catalog,
    and age belongs to the moment the file is read (ADR-0029).
    """

    record: dict[str, Any] = {"kind": "meta"}
    record.update(provenance(connection, include_age=False))
    record["machines"] = int(
        connection.execute("SELECT count(*) FROM machine").fetchone()[0]
    )
    record["source_bundles"] = int(
        connection.execute("SELECT count(*) FROM source_bundle").fetchone()[0]
    )
    return record


def dump_all(connection: sqlite3.Connection, out: Path) -> dict[str, int]:
    """Write the whole catalog as JSONL and return per-file record counts."""

    out.mkdir(parents=True, exist_ok=True)
    written: dict[str, int] = {}
    (out / "meta.jsonl").write_text(
        json.dumps(meta_record(connection), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    written["meta.jsonl"] = 1
    for index, (name, _sql, _columns) in enumerate(ENTITIES):
        count = 0
        target = out / name
        temporary = out / (name + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            for record in iter_entity(connection, index):
                handle.write(
                    json.dumps(record, ensure_ascii=False, sort_keys=False) + "\n"
                )
                count += 1
        os.replace(temporary, target)
        written[name] = count
    return written
