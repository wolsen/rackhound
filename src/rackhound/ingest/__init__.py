"""Build-time import of local device, link and placement ledgers.

Rows are validated one at a time and reported with their line number. A row is
never dropped silently: an unusable value becomes a recorded error and the build
fails (ADR-0007).
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rackhound.text import normalise_pattern
from rackhound.units import SizeError, parse_bytes, parse_int

MEDIA = {
    "nvme",
    "ssd",
    "rotational",
    "hybrid",
    "persistent-memory",
    "unknown",
}
CATEGORIES = {
    "storage",
    "accelerator",
    "network",
    "memory",
    "cpu",
    "board",
    "enclosure",
    "power",
    "usb",
    "raid",
    "video",
    "audio",
    "other",
    "unknown",
}
CSV_COLUMNS = (
    "record",
    "canonical_id",
    "device_id",
    "category",
    "subsystem",
    "bus",
    "vendor",
    "model",
    "identifier",
    "subsystem_identifier",
    "serial",
    "firmware",
    "size_bytes",
    "media",
    "rotational",
    "count",
    "firmware_version",
    "as_of",
    "generated_at",
    "source",
    "notes",
)


class IngestError(RuntimeError):
    """One or more ledger rows could not be used."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(
            f"{len(problems)} problem(s) in the ledger:\n"
            + "\n".join(f"  {problem}" for problem in problems[:20])
            + ("\n  ..." if len(problems) > 20 else "")
        )


@dataclass
class IngestResult:
    rows: int = 0
    devices: int = 0
    links: int = 0
    connectivity: int = 0
    placements: int = 0
    machines_created: int = 0
    possible_duplicates: list[str] = field(default_factory=list)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _media(value: Any, bus: str | None, subsystem: str | None) -> str:
    text = (_text(value) or "").lower()
    if text in MEDIA:
        return text
    if text and text != "unknown":
        raise ValueError(f"media must be one of {sorted(MEDIA)}, got {value!r}")
    haystack = f"{bus or ''} {subsystem or ''}".lower()
    if "nvme" in haystack:
        return "nvme"
    if "ssd" in haystack:
        return "ssd"
    if "hdd" in haystack or "rotational" in haystack:
        return "rotational"
    return "unknown"


def _rotational(value: Any) -> int | None:
    text = _text(value)
    if text is None:
        return None
    lowered = text.lower()
    if lowered in {"1", "true", "yes", "y"}:
        return 1
    if lowered in {"0", "false", "no", "n"}:
        return 0
    raise ValueError(f"rotational must be true/false, got {value!r}")


def _category(value: Any) -> str:
    text = (_text(value) or "unknown").lower()
    if text not in CATEGORIES:
        raise ValueError(f"category must be one of {sorted(CATEGORIES)}, got {value!r}")
    return text


def _count(value: Any) -> int:
    parsed = parse_int(value, field="count")
    if parsed is None:
        return 1
    if parsed < 1:
        raise ValueError(f"count must be at least 1, got {parsed}")
    return parsed


def ensure_machine(
    connection: Any, canonical_id: str, source: str, result: IngestResult
) -> None:
    row = connection.execute(
        "SELECT 1 FROM machine WHERE canonical_id = ?", (canonical_id,)
    ).fetchone()
    if row:
        return
    connection.execute(
        """
        INSERT INTO machine (canonical_id, source, first_seen_at, last_seen_at)
        VALUES (?, ?, datetime('now'), datetime('now'))
        """,
        (canonical_id, source),
    )
    connection.execute(
        "INSERT OR IGNORE INTO machine_source_id (machine_id, source, key) "
        "VALUES (?, ?, ?)",
        (canonical_id, source, canonical_id),
    )
    connection.execute(
        "INSERT INTO data_issue (kind, machine_id, detail, detected_at) "
        "VALUES ('machine-not-in-source', ?, ?, datetime('now'))",
        (canonical_id, f"{source} knows a machine the primary source did not return"),
    )
    result.machines_created += 1


def _apply_machine_name(
    connection: Any, canonical_id: str, mapping: dict[str, Any]
) -> None:
    name = _text(mapping.get("device_id") or mapping.get("hostname"))
    if name:
        connection.execute(
            "UPDATE machine SET device_id = coalesce(device_id, ?) "
            "WHERE canonical_id = ?",
            (name, canonical_id),
        )


def upsert_device_model(
    connection: Any,
    *,
    category: str,
    subsystem: str | None,
    bus: str | None,
    media: str,
    vendor: str | None,
    model: str | None,
) -> int:
    key = "|".join(
        part.lower().strip() if part else ""
        for part in (category, subsystem, media, vendor, model)
    )
    connection.execute(
        """
        INSERT INTO device_model
            (normalized_key, category, subsystem, bus, media, vendor, model,
             search_key)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(normalized_key) DO UPDATE SET
            bus = coalesce(device_model.bus, excluded.bus),
            media = CASE
                WHEN device_model.media = 'unknown' THEN excluded.media
                ELSE device_model.media
            END,
            search_key = excluded.search_key
        """,
        (
            key,
            category,
            subsystem,
            bus,
            media,
            vendor,
            model,
            normalise_pattern(f"{vendor or ''} {model or ''}"),
        ),
    )
    return int(
        connection.execute(
            "SELECT id FROM device_model WHERE normalized_key = ?", (key,)
        ).fetchone()["id"]
    )


def _device_from_mapping(
    connection: Any,
    mapping: dict[str, Any],
    *,
    bundle_id: int,
    source: str,
    result: IngestResult,
) -> None:
    canonical_id = _text(mapping.get("canonical_id"))
    if not canonical_id:
        raise ValueError("missing canonical_id")

    bus = _text(mapping.get("bus"))
    subsystem = _text(mapping.get("subsystem"))
    category = _category(mapping.get("category"))
    media = _media(mapping.get("media"), bus, subsystem)
    vendor = _text(mapping.get("vendor"))
    model = _text(mapping.get("model"))

    try:
        size_bytes = parse_bytes(mapping.get("size_bytes"))
    except SizeError as exc:
        raise ValueError(str(exc)) from exc

    ensure_machine(connection, canonical_id, source, result)
    _apply_machine_name(connection, canonical_id, mapping)
    model_id = upsert_device_model(
        connection,
        category=category,
        subsystem=subsystem,
        bus=bus,
        media=media,
        vendor=vendor,
        model=model,
    )
    connection.execute(
        """
        INSERT INTO device_instance
            (machine_id, device_model_id, bundle_id, count, size_bytes,
             rotational, serial, firmware, identifier, subsystem_identifier,
             notes, as_of, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(machine_id, device_model_id, identifier, source) DO UPDATE SET
            bundle_id = excluded.bundle_id,
            count = excluded.count,
            size_bytes = excluded.size_bytes,
            rotational = excluded.rotational,
            serial = excluded.serial,
            firmware = excluded.firmware,
            subsystem_identifier = excluded.subsystem_identifier,
            notes = excluded.notes,
            as_of = excluded.as_of
        """,
        (
            canonical_id,
            model_id,
            bundle_id,
            _count(mapping.get("count")),
            size_bytes,
            _rotational(mapping.get("rotational")),
            _text(mapping.get("serial")),
            _text(mapping.get("firmware") or mapping.get("firmware_version")),
            _text(mapping.get("identifier")) or "",
            _text(mapping.get("subsystem_identifier")),
            _text(mapping.get("notes")),
            _text(mapping.get("as_of")),
            source,
        ),
    )
    result.devices += 1


def _link_from_mapping(
    connection: Any,
    mapping: dict[str, Any],
    *,
    bundle_id: int,
    source: str,
    result: IngestResult,
) -> None:
    canonical_id = _text(mapping.get("canonical_id"))
    related = _text(mapping.get("related_canonical_id"))
    kind = _text(mapping.get("kind"))
    if not canonical_id or not related or not kind:
        raise ValueError("link needs canonical_id, related_canonical_id and kind")

    known = connection.execute(
        "SELECT symmetric FROM link_kind WHERE key = ?", (kind,)
    ).fetchone()
    if known is None:
        raise ValueError(f"unknown link kind {kind!r}; add it to link_kind")

    directed = mapping.get("directed")
    directed_flag = 1 if directed in (None, True, "true", "1", 1) else 0
    if known["symmetric"]:
        directed_flag = 0
        pair = sorted((canonical_id, related))
        canonical_id, related = pair

    ensure_machine(connection, canonical_id, source, result)
    ensure_machine(connection, related, source, result)
    _apply_machine_name(connection, canonical_id, mapping)
    connection.execute(
        """
        INSERT INTO machine_link
            (machine_id, related_machine_id, kind, directed, notes, as_of,
             source, bundle_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(machine_id, related_machine_id, kind, source) DO UPDATE SET
            bundle_id = excluded.bundle_id,
            notes = excluded.notes,
            as_of = excluded.as_of
        """,
        (
            canonical_id,
            related,
            kind,
            directed_flag,
            _text(mapping.get("notes")),
            _text(mapping.get("as_of")),
            source,
            bundle_id,
        ),
    )
    result.links += 1


def _ok(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = (_text(value) or "").lower()
    if text in {"1", "true", "yes", "pass", "ok", "reachable"}:
        return True
    if text in {"0", "false", "no", "fail", "unreachable"}:
        return False
    raise ValueError(f"ok must be true or false, got {value!r}")


def _connectivity_from_mapping(
    connection: Any,
    mapping: dict[str, Any],
    *,
    bundle_id: int,
    source: str,
    result: IngestResult,
) -> None:
    canonical_id = _text(mapping.get("canonical_id"))
    target = _text(mapping.get("target"))
    if not canonical_id or not target:
        raise ValueError("connectivity needs canonical_id and target")
    ensure_machine(connection, canonical_id, source, result)
    _apply_machine_name(connection, canonical_id, mapping)
    connection.execute(
        """
        INSERT INTO connectivity_check
            (machine_id, target, ok, method, latency_ms, detail, as_of,
             source, bundle_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            canonical_id,
            target,
            1 if _ok(mapping.get("ok")) else 0,
            _text(mapping.get("method")),
            mapping.get("latency_ms"),
            _text(mapping.get("detail")),
            _text(mapping.get("as_of")),
            source,
            bundle_id,
        ),
    )
    result.connectivity += 1


def _placement_from_mapping(
    connection: Any,
    mapping: dict[str, Any],
    *,
    bundle_id: int,
    source: str,
    result: IngestResult,
) -> None:
    from rackhound.locations import ensure_location  # local import: avoids cycle

    canonical_id = _text(mapping.get("canonical_id"))
    if not canonical_id:
        raise ValueError("missing canonical_id")
    ensure_machine(connection, canonical_id, source, result)
    _apply_machine_name(connection, canonical_id, mapping)

    location_id = None
    datacentre = _text(mapping.get("datacentre"))
    if datacentre:
        dc_id = ensure_location(connection, datacentre, kind="datacentre")
        rack = _text(mapping.get("rack"))
        location_id = (
            ensure_location(connection, rack, kind="rack", parent_id=dc_id)
            if rack
            else dc_id
        )

    connection.execute(
        """
        INSERT INTO placement
            (machine_id, location_id, datacentre, rack, frame, shelf, slot,
             pdu_make, pdu_ip, outlet, switch_make, switch_ip, switch_port,
             as_of, source, bundle_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            canonical_id,
            location_id,
            datacentre,
            _text(mapping.get("rack")),
            _text(mapping.get("frame")),
            _text(mapping.get("shelf")),
            _text(mapping.get("slot")),
            _text(mapping.get("pdu") or mapping.get("pdu_make")),
            _text(mapping.get("pdu_ip")),
            _text(mapping.get("outlet")),
            _text(mapping.get("switch") or mapping.get("switch_make")),
            _text(mapping.get("switch_ip")),
            _text(mapping.get("switch_port")),
            _text(mapping.get("as_of")),
            source,
            bundle_id,
        ),
    )
    result.placements += 1


def ingest_devices_csv(
    connection: Any,
    path: Path,
    *,
    bundle_id: int,
    source: str = "local-scan",
) -> IngestResult:
    """Read the flat device ledger described in ADR-0007."""

    problems: list[str] = []
    result = IngestResult()
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        missing = [
            name
            for name in ("record", "canonical_id", "category")
            if name not in header
        ]
        if missing:
            expected = ",".join(CSV_COLUMNS)
            raise IngestError(
                [f"{path}: header is missing {', '.join(missing)}; expected {expected}"]
            )
        for line_number, row in enumerate(reader, start=2):
            record = (row.get("record") or "device").strip().lower()
            if record != "device":
                problems.append(f"{path}:{line_number}: unexpected record {record!r}")
                continue
            try:
                _device_from_mapping(
                    connection, row, bundle_id=bundle_id, source=source, result=result
                )
                result.rows += 1
            except ValueError as exc:
                problems.append(f"{path}:{line_number}: {exc}")

    if problems:
        raise IngestError(problems)
    return result


def ingest_jsonl(
    connection: Any,
    path: Path,
    *,
    bundle_id: int,
    source: str = "local-scan",
) -> IngestResult:
    """Read typed JSONL records: device, link, placement, machine."""

    problems: list[str] = []
    result = IngestResult()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                problems.append(f"{path}:{line_number}: invalid JSON: {exc}")
                continue
            if not isinstance(record, dict):
                problems.append(f"{path}:{line_number}: expected an object")
                continue
            kind = str(record.get("record", "")).strip().lower()
            try:
                if kind == "device":
                    _device_from_mapping(
                        connection,
                        record,
                        bundle_id=bundle_id,
                        source=source,
                        result=result,
                    )
                    result.devices += 1
                elif kind == "link":
                    _link_from_mapping(
                        connection,
                        record,
                        bundle_id=bundle_id,
                        source=source,
                        result=result,
                    )
                elif kind == "placement":
                    _placement_from_mapping(
                        connection,
                        record,
                        bundle_id=bundle_id,
                        source=source,
                        result=result,
                    )
                elif kind == "connectivity":
                    _connectivity_from_mapping(
                        connection,
                        record,
                        bundle_id=bundle_id,
                        source=source,
                        result=result,
                    )
                elif kind == "machine":
                    canonical_id = _text(record.get("canonical_id"))
                    if not canonical_id:
                        raise ValueError("machine record needs canonical_id")
                    ensure_machine(connection, canonical_id, source, result)
                    _apply_machine_name(connection, canonical_id, record)
                    for column in (
                        "make",
                        "model",
                        "label",
                        "device_id",
                        "arch_raw",
                        "category",
                    ):
                        value = _text(record.get(column))
                        if value:
                            connection.execute(
                                f"UPDATE machine SET {column} = coalesce({column}, ?) "
                                "WHERE canonical_id = ?",
                                (value, canonical_id),
                            )
                else:
                    raise ValueError(f"unknown record type {kind!r}")
                result.rows += 1
            except ValueError as exc:
                problems.append(f"{path}:{line_number}: {exc}")

    if problems:
        raise IngestError(problems)
    return result


def ingest_ledgers(
    connection: Any, paths: Iterable[Path], *, bundle_id: int, source: str
) -> IngestResult:
    """Ingest each path according to its suffix."""

    total = IngestResult()
    for path in paths:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            part = ingest_devices_csv(
                connection, path, bundle_id=bundle_id, source=source
            )
        elif suffix in (".jsonl", ".ndjson", ".json"):
            part = ingest_jsonl(connection, path, bundle_id=bundle_id, source=source)
        else:
            raise IngestError([f"{path}: unsupported ledger format {suffix!r}"])
        total.rows += part.rows
        total.devices += part.devices
        total.links += part.links
        total.placements += part.placements
        total.connectivity += part.connectivity
        total.machines_created += part.machines_created
    return total


# The device-class rules are shared with the C3 report reader.
normalise_media = _media
