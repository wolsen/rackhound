"""Build-time catalog generation.

This module is not part of the installed CLI (ADR-0019). It is invoked from the
snap build, reads the source API and local ledgers, and writes a single SQLite
file atomically.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rackhound import arch, db
from rackhound.config import ConfigError, Settings
from rackhound.ingest import IngestError, ingest_ledgers, normalise_media
from rackhound.locations import ensure_location
from rackhound.models import (
    LabResourceRow,
    MachineRow,
    PortRow,
    RelationRow,
    ReportRow,
    ViewRow,
    as_list,
    canonical_id_of,
    first_dict,
    name_of,
)
from rackhound.progress import Progress
from rackhound.sources import allowlist
from rackhound.sources.c3 import C3Client, C3Error
from rackhound.sources.cache import HttpCache
from rackhound.units import SizeError, parse_bytes, parse_int

REPORT_MODES = ("none", "summary", "full")
_REPORT_MODE_ALIASES = {"list": "summary", "slim": "full"}


def report_mode(value: str) -> str:
    """Canonical report depth, accepting the old implementation-shaped names."""

    lowered = str(value).strip().lower()
    lowered = _REPORT_MODE_ALIASES.get(lowered, lowered)
    if lowered not in REPORT_MODES:
        raise ConfigError(f"reports mode must be one of {REPORT_MODES}, got {value!r}")
    return lowered


# C3 device class -> (catalog category, subsystem hint).
_C3_CATEGORY = {
    "disk": "storage",
    "raid": "raid",
    "usb": "usb",
    "network": "network",
    "video": "video",
    "audio": "audio",
    "wireless": "network",
    "board": "board",
    "processing accelerator": "accelerator",
    "other": "other",
    "": "unknown",
}

_GPU_VENDORS = ("nvidia", "advanced micro devices", "amd", "ati")


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Profile:
    name: str = "default"
    filter: dict[str, Any] = field(default_factory=dict)
    max_machines: int | None = None
    reports: str = "summary"
    max_reports: int | None = None
    relations: bool = False
    ports: bool = False
    pacing: float = 0.0
    keep_raw: bool = True


def load_profile(path: Path | None) -> Profile:
    if path is None:
        return Profile()
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python 3.10
        import tomli as tomllib

    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    profile = Profile(name=str(raw.get("name", path.stem)))
    profile.filter = dict(raw.get("filter", {}))
    selection = raw.get("selection", {})
    profile.max_machines = _optional_int(selection.get("max_machines"))
    reports = raw.get("reports", {})
    profile.reports = report_mode(str(reports.get("mode", "summary")))
    profile.max_reports = _optional_int(reports.get("max"))
    extras = raw.get("extras", {})
    profile.relations = bool(extras.get("relations", False))
    profile.ports = bool(extras.get("ports", False))
    profile.pacing = float(reports.get("pacing", 0.0))
    return profile


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def normalise_filters(raw: dict[str, Any]) -> dict[str, str]:
    """Convert human values into exactly what the API accepts."""

    filters: dict[str, str] = {}
    for key, value in raw.items():
        if value is None or value == [] or value == "":
            continue
        if key in ("memory_gte", "memory_lte"):
            try:
                parsed = parse_bytes(value)
            except SizeError as exc:
                raise ConfigError(f"filter {key}: {exc}") from exc
            if parsed is None:
                continue
            filters[key] = str(parsed)
        elif key in ("cpu_thread_count_gte", "cpu_thread_count_lte"):
            try:
                parsed = parse_int(value, field=key)
            except SizeError as exc:
                raise ConfigError(f"filter {key}: {exc}") from exc
            if parsed is None:
                continue
            filters[key] = str(parsed)
        elif isinstance(value, (list, tuple)):
            filters[key] = ",".join(str(item) for item in value)
        else:
            filters[key] = str(value)
    return filters


def chunks(items: Sequence[str], size: int) -> Iterator[list[str]]:
    for start in range(0, len(items), size):
        yield list(items[start : start + size])


def _bundle(
    connection: sqlite3.Connection,
    *,
    kind: str,
    source: str,
    generated_at: str | None = None,
    digest: str | None = None,
    counts: dict[str, int] | None = None,
) -> int:
    cursor = connection.execute(
        """
        INSERT INTO source_bundle
            (kind, source, sha256, generated_at, host, record_counts_json,
             ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            kind,
            source,
            digest,
            generated_at,
            os.uname().nodename if hasattr(os, "uname") else None,
            json.dumps(counts, sort_keys=True) if counts else None,
            utcnow(),
        ),
    )
    return int(cursor.lastrowid or 0)


def _raw(
    connection: sqlite3.Connection,
    bundle_id: int,
    entity: str,
    key: str,
    payload: Any,
) -> None:
    connection.execute(
        "INSERT INTO source_record (bundle_id, entity, key, raw, ingested_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            bundle_id,
            entity,
            key,
            json.dumps(payload, sort_keys=True, ensure_ascii=False),
            utcnow(),
        ),
    )


def _issue(
    connection: sqlite3.Connection, kind: str, machine_id: str | None, detail: str
) -> None:
    connection.execute(
        "INSERT INTO data_issue (kind, machine_id, detail, detected_at) "
        "VALUES (?, ?, ?, ?)",
        (kind, machine_id, detail, utcnow()),
    )


def _upsert_machine(
    connection: sqlite3.Connection,
    *,
    canonical_id: str,
    view: ViewRow,
    machine: MachineRow | None,
    memory_total: int | None,
    memory_max: int | None,
    cpu_model: str | None,
    cpu_threads: int | None,
    cpu_cores: int | None,
    location_id: int | None,
    now: str,
) -> None:
    arch_raw = (machine.arch_name if machine else None) or view.arch
    arch_canonical = arch.canonical(arch_raw)
    if arch_canonical and not arch.is_known(arch_canonical):
        _issue(
            connection,
            "unknown-arch",
            canonical_id,
            f"architecture {arch_raw!r} is not in the alias table",
        )

    connection.execute(
        """
        INSERT INTO machine
            (canonical_id, label, device_id, make, model, arch_raw, arch_canonical,
             category, state, ownership, is_confidential, memory_total_bytes,
             memory_max_bytes, cpu_model, cpu_threads, cpu_cores, location_id,
             source, first_seen_at, last_seen_at, stale)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'c3', ?, ?, 0)
        ON CONFLICT(canonical_id) DO UPDATE SET
            label = coalesce(excluded.label, machine.label),
            device_id = coalesce(excluded.device_id, machine.device_id),
            make = coalesce(excluded.make, machine.make),
            model = coalesce(excluded.model, machine.model),
            arch_raw = coalesce(excluded.arch_raw, machine.arch_raw),
            arch_canonical = coalesce(excluded.arch_canonical, machine.arch_canonical),
            category = coalesce(excluded.category, machine.category),
            state = coalesce(excluded.state, machine.state),
            ownership = coalesce(excluded.ownership, machine.ownership),
            is_confidential = excluded.is_confidential,
            memory_total_bytes = coalesce(
                excluded.memory_total_bytes, machine.memory_total_bytes
            ),
            memory_max_bytes = coalesce(
                excluded.memory_max_bytes, machine.memory_max_bytes
            ),
            cpu_model = coalesce(excluded.cpu_model, machine.cpu_model),
            cpu_threads = coalesce(excluded.cpu_threads, machine.cpu_threads),
            cpu_cores = coalesce(excluded.cpu_cores, machine.cpu_cores),
            location_id = coalesce(excluded.location_id, machine.location_id),
            last_seen_at = excluded.last_seen_at
        """,
        (
            canonical_id,
            machine.canonical_label if machine else None,
            machine.device_id if machine else None,
            view.make,
            view.model,
            arch_raw,
            arch_canonical,
            view.category,
            machine.status if machine else None,
            machine.ownership if machine else None,
            1 if (machine and machine.is_confidential) else 0,
            memory_total,
            memory_max,
            cpu_model,
            cpu_threads,
            cpu_cores,
            location_id,
            now,
            now,
        ),
    )
    connection.execute(
        "INSERT OR IGNORE INTO machine_source_id (machine_id, source, key, url) "
        "VALUES (?, 'c3', ?, ?)",
        (
            canonical_id,
            canonical_id,
            f"https://certification.canonical.com/machines/{canonical_id}/",
        ),
    )


def _memory_of(report: ReportRow | None) -> int | None:
    if report is None or not report.memory:
        return None
    try:
        return parse_bytes(report.memory.get("total"))
    except SizeError:
        return None


def _cpu_of(report: ReportRow | None) -> tuple[str | None, int | None, int | None]:
    if report is None:
        return None, None, None
    model = None
    if report.cpu:
        model = str(report.cpu.get("model") or "").strip() or None
    threads = cores = None
    devices = report.devices
    if isinstance(devices, dict):
        for rows in devices.values():
            for row in as_list(rows):
                if not isinstance(row, dict):
                    continue
                for key in ("threads", "thread_count", "processor_thread_count"):
                    if threads is None and row.get(key):
                        try:
                            threads = parse_int(row.get(key), field=key)
                        except SizeError:
                            threads = None
                for key in ("cores", "core_count", "processor_core_count"):
                    if cores is None and row.get(key):
                        try:
                            cores = parse_int(row.get(key), field=key)
                        except SizeError:
                            cores = None
    return model, threads, cores


def _newest_report(reports: Iterable[ReportRow]) -> ReportRow | None:
    ordered = sorted(reports, key=lambda report: report.submission, reverse=True)
    return ordered[0] if ordered else None


def _all_memory(reports: Iterable[ReportRow]) -> int | None:
    values = [value for value in (_memory_of(report) for report in reports) if value]
    return max(values) if values else None


def _first_int(value: Any) -> int | None:
    """Read a leading integer from a hardware field such as ``3200 MT/s``."""

    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = re.match(r"\s*(\d+)", str(value))
    return int(match.group(1)) if match else None


def _cpu_from_dmi(
    payload: dict[str, Any] | None,
) -> tuple[str | None, int | None, int | None]:
    """Sum per-socket core and thread counts from the DMI processor records."""

    if not payload:
        return None, None, None
    model: str | None = None
    cores = 0
    threads = 0
    found = False
    for record in as_list(payload.get("raw-devices-dmi")):
        if not isinstance(record, dict):
            continue
        categories = record.get("category") or []
        if not isinstance(categories, list):
            categories = [categories]
        if "PROCESSOR" not in categories:
            continue
        found = True
        model = model or str(record.get("processor_version") or "").strip() or None
        cores += _first_int(record.get("processor_core_count")) or 0
        threads += _first_int(record.get("processor_thread_count")) or 0
    if not found:
        return None, None, None
    return model, (cores or None), (threads or None)


def _dimm_rows(payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for record in as_list(payload.get("raw-devices-dmi")):
        if not isinstance(record, dict):
            continue
        if "device_locator" not in record or "device_size" not in record:
            continue
        size = record.get("device_size")
        if not isinstance(size, (int, float)) and str(size).strip() in {
            "",
            "No Module Installed",
            "Not Installed",
            "Unknown",
        }:
            continue
        yield record


def _dimms_from_payload(
    connection: sqlite3.Connection,
    machine_id: str,
    payload: dict[str, Any],
    *,
    bundle_id: int,
    source: str,
) -> int:
    count = 0
    for record in _dimm_rows(payload):
        try:
            size = parse_bytes(record.get("device_size"))
        except SizeError:
            size = None
        speed = _first_int(
            record.get("device_configured_memory_speed") or record.get("device_speed")
        )
        rank = _first_int(record.get("device_rank"))
        connection.execute(
            """
            INSERT INTO memory_module
                (machine_id, locator, bank_locator, size_bytes, speed_mts,
                 part_number, rank, form_factor, bundle_id, as_of, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                machine_id,
                record.get("device_locator"),
                record.get("device_bank_locator"),
                size,
                speed,
                record.get("device_part_number"),
                rank,
                record.get("device_type_detail"),
                bundle_id,
                None,
                source,
            ),
        )
        count += 1
    return count


def _device_subsystem(
    raw_category: str, vendor: str | None, model: str | None
) -> str | None:
    """Classify a device below its category.

    ``video`` covers both discrete GPUs and BMC display controllers, so the
    vendor decides. ``processing accelerator`` is the checkbox class for GPUs
    and other accelerators.
    """

    text = f"{vendor or ''} {model or ''}".lower()
    is_gpu = any(name in text for name in _GPU_VENDORS) or "arc" in text
    if raw_category == "wireless":
        return "wireless"
    if raw_category == "processing accelerator":
        # The checkbox class also covers ZIP and crypto engines.
        return "gpu" if is_gpu else "accelerator"
    if raw_category == "video":
        return "gpu" if is_gpu else "display"
    return None


_PCI_PATH = re.compile(r"/([0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2})\.([0-7])$")


def _pci_from_path(path: Any) -> tuple[str, int]:
    """Return (slot, function) from a sysfs path, or ("", -1)."""

    match = _PCI_PATH.search(str(path or ""))
    if not match:
        return "", -1
    return match.group(1).lower(), int(match.group(2))


def _device_identifier(item: dict[str, Any]) -> str:
    """Return a PCI ``vendor:device`` identity, lowercased for stability."""

    product = str(item.get("product_id") or "").strip().lower()
    vendor = str(item.get("vendor_id") or "").strip().lower()
    if product and vendor:
        return f"{vendor}:{product}"
    if product:
        return product
    return str(item.get("identifier") or "").strip().lower()


def _device_subsystem_identifier(item: dict[str, Any]) -> str | None:
    product = str(item.get("subproduct_id") or "").strip().lower()
    vendor = str(item.get("subvendor_id") or "").strip().lower()
    if product and vendor:
        return f"{vendor}:{product}"
    return product or None


def _device_groups(payload: dict[str, Any] | list[Any] | None) -> dict[tuple, int]:
    grouped: dict[tuple, int] = {}
    if payload is None:
        return grouped
    if isinstance(payload, dict):
        items: list[dict[str, Any]] = []
        for category, rows in payload.items():
            for row in as_list(rows):
                if isinstance(row, dict):
                    items.append({**row, "_category": category})
    else:
        items = [row for row in payload if isinstance(row, dict)]

    for item in items:
        raw_category = (
            str(item.get("_category") or item.get("category") or "").strip().lower()
        )
        category = _C3_CATEGORY.get(raw_category, "other")
        bus = str(item.get("bus") or "").strip().lower() or None
        interface = str(item.get("interface") or "").strip().lower() or None
        vendor = str(item.get("vendor") or "").strip() or None
        model = str(item.get("product") or item.get("name") or "").strip() or None
        media = normalise_media(None, bus, interface)
        subsystem = _device_subsystem(raw_category, vendor, model)
        identifier = _device_identifier(item)
        subsystem_identifier = _device_subsystem_identifier(item)
        pci_slot, port_index = _pci_from_path(item.get("path"))
        key = (
            category,
            subsystem,
            media,
            vendor,
            model,
            identifier,
            subsystem_identifier,
            bus,
            pci_slot,
            port_index,
        )
        grouped[key] = grouped.get(key, 0) + 1
    return grouped


def _write_device_groups(
    connection: sqlite3.Connection,
    machine_id: str,
    groups: dict[tuple, int],
    *,
    bundle_id: int,
    source: str,
) -> int:
    from rackhound.ingest import upsert_device_model

    written = 0
    for (
        category,
        subsystem,
        media,
        vendor,
        model,
        identifier,
        subsystem_identifier,
        bus,
        pci_slot,
        port_index,
    ), count in groups.items():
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
                (machine_id, device_model_id, bundle_id, count, identifier,
                 subsystem_identifier, pci_slot, port_index, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(
                machine_id, device_model_id, identifier, pci_slot, port_index, source
            ) DO UPDATE SET
                count = excluded.count
            """,
            (
                machine_id,
                model_id,
                bundle_id,
                count,
                identifier or "",
                subsystem_identifier,
                pci_slot,
                port_index,
                source,
            ),
        )
        written += 1
    return written


def _location_for_flat_name(
    connection: sqlite3.Connection, name: str | None
) -> int | None:
    if not name:
        return None
    try:
        return ensure_location(connection, name, kind="unknown")
    except ValueError:
        return None


def _placement_from_labresource(
    connection: sqlite3.Connection,
    machine_id: str,
    lab: LabResourceRow | None,
    *,
    bundle_id: int,
) -> None:
    if lab is None:
        return
    datacentre = name_of(lab.datacentre)
    dc_id = (
        ensure_location(connection, datacentre, kind="datacentre")
        if datacentre
        else None
    )

    location_id = dc_id
    location_unit = first_dict(lab.locations)
    for key, kind in (("frame", "frame"), ("shelf", "shelf"), ("partition", "unit")):
        value = location_unit.get(key)
        name = name_of(value)
        if name:
            location_id = ensure_location(
                connection, name, kind=kind, parent_id=location_id
            )

    outlet = first_dict(lab.outlets)
    port = first_dict(lab.ports)
    connection.execute(
        """
        INSERT INTO placement
            (machine_id, location_id, datacentre, rack, frame, shelf, slot,
             pdu_make, pdu_ip, outlet, switch_make, switch_ip, switch_port,
             source, bundle_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'c3', ?)
        """,
        (
            machine_id,
            location_id,
            datacentre,
            name_of(location_unit.get("rack")),
            name_of(location_unit.get("frame")),
            name_of(location_unit.get("shelf")),
            name_of(location_unit.get("partition")),
            outlet.get("pdu_make"),
            outlet.get("pdu_ip"),
            str(outlet.get("outlet") or "") or None,
            port.get("switch_make"),
            port.get("switch_ip"),
            str(port.get("port") or "") or None,
            bundle_id,
        ),
    )
    for name, address in (("bmc", lab.bmc_ip), ("primary", lab.ip_address)):
        if address:
            connection.execute(
                """
                INSERT INTO network_port
                    (machine_id, name, hardware_address, source, bundle_id)
                VALUES (?, ?, ?, 'c3', ?)
                """,
                (machine_id, name, address, bundle_id),
            )


def run_build(
    settings: Settings,
    profile: Profile,
    *,
    ledgers: Sequence[Path] = (),
    out: Path | None = None,
    keep_raw: bool = True,
    log: Any = print,
    progress_mode: str = "auto",
) -> Path:
    """Build a catalog and return its path."""

    target = Path(out) if out else settings.database
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".building")
    temporary.unlink(missing_ok=True)

    profile.reports = report_mode(profile.reports)
    filters = normalise_filters(profile.filter)
    session = settings.resolve_session_id()
    started = utcnow()

    progress = Progress(mode=progress_mode)
    steps = 3  # selecting, machines, labresources
    steps += 1 if profile.reports != "none" else 0
    steps += 1  # processing
    steps += 1 if profile.reports == "full" else 0
    steps += 1 if (profile.relations or profile.ports) else 0
    steps += 1 if ledgers else 0
    progress.set_steps(steps)
    connection = db.connect_build(temporary)
    try:
        connection.execute(
            """
            INSERT INTO build_run
                (started_at, profile, base_url, filters_json)
            VALUES (?, ?, ?, ?)
            """,
            (
                started,
                profile.name,
                settings.base_url,
                json.dumps(filters, sort_keys=True),
            ),
        )
        build_id = int(connection.execute("SELECT last_insert_rowid()").fetchone()[0])
        db.set_meta(connection, "build.started_at", started)
        db.set_meta(connection, "build.profile", profile.name)
        db.set_meta(connection, "build.base_url", settings.base_url)
        db.set_meta(connection, "build.filters", json.dumps(filters, sort_keys=True))
        db.set_meta(connection, "catalog.created_by", "rackhound.build")

        counts = _pull(
            settings,
            profile,
            filters,
            session,
            connection,
            build_id,
            log,
            keep_raw,
            progress,
        )

        if ledgers:
            progress.start("Importing local ledgers", len(ledgers))
            for path in ledgers:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                bundle_id = _bundle(
                    connection,
                    kind="ledger",
                    source="local-scan",
                    digest=digest,
                    generated_at=utcnow(),
                )
                result = ingest_ledgers(
                    connection, [path], bundle_id=bundle_id, source="local-scan"
                )
                counts["ledger_rows"] = counts.get("ledger_rows", 0) + result.rows
                counts["ledger_devices"] = (
                    counts.get("ledger_devices", 0) + result.devices
                )
                counts["ledger_links"] = counts.get("ledger_links", 0) + result.links
                counts["ledger_placements"] = (
                    counts.get("ledger_placements", 0) + result.placements
                )
                progress.note(f"ledger {path.name}: {result.rows} rows")
                progress.advance()
            progress.finish()

        _finalise(connection, counts, build_id, keep_raw)
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        # Deliver a self-contained rollback-journal file: a read-only open must
        # not need a -shm file (ADR-0016).
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.close()

        temporary.chmod(0o600)
        os.replace(temporary, target)
        target.chmod(0o600)
        size = target.stat().st_size / 1024**2
        progress.note(
            "build complete: "
            + ", ".join(
                f"{key}={value}"
                for key, value in sorted(counts.items())
                if key.startswith(
                    (
                        "machines",
                        "reports",
                        "report_devices",
                        "memory_modules",
                        "ledger",
                    )
                )
            )
        )
        progress.note(f"catalog written to {target} ({size:.1f} MiB)")
        return target

    except BaseException:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise


def _pull(
    settings: Settings,
    profile: Profile,
    filters: dict[str, str],
    session: str,
    connection: sqlite3.Connection,
    build_id: int,
    log: Any,
    keep_raw: bool,
    progress: Progress,
) -> dict[str, int]:
    counts: dict[str, int] = {}
    now = utcnow()

    cache = (
        HttpCache(
            settings.http_cache_path,
            ttl=settings.http_cache_ttl_minutes * 60,
            refresh=settings.http_cache_refresh,
        )
        if settings.http_cache
        else None
    )
    with C3Client(
        base_url=settings.base_url,
        session_id=session,
        timeout=settings.request_timeout,
        page_limit=settings.page_limit,
        cache=cache,
    ) as client:
        progress.start("Discovering machines")
        client.check()

        view_rows: list[ViewRow] = []
        seen: dict[str, ViewRow] = {}
        duplicates = 0
        for raw in client.paginate(
            allowlist.VIEW,
            "/api/v2/physicalmachinesview/",
            filters,
            max_items=profile.max_machines,
            on_total=progress.set_total,
        ):
            # The unit of work is a returned row, not a unique machine: the
            # server's count includes the duplicate rows the view produces.
            progress.advance()
            row = ViewRow.model_validate(raw)
            canonical_id = (row.canonical_id or "").strip()
            if not canonical_id:
                _issue(connection, "blank-canonical-id", None, "view row without an id")
                continue
            if canonical_id in seen:
                duplicates += 1
                continue
            seen[canonical_id] = row
            view_rows.append(row)
        progress.finish()

        counts["machines"] = len(view_rows)
        counts["redundant_view_rows"] = duplicates
        progress.note(
            f"selected {len(view_rows)} machines "
            f"({duplicates} redundant view rows collapsed)"
        )

        selection_bundle = _bundle(
            connection,
            kind="c3-selection",
            source="c3",
            generated_at=now,
            counts={"machines": len(view_rows), "redundant_rows": duplicates},
        )

        ids = [row.canonical_id for row in view_rows]

        machines: dict[str, MachineRow] = {}
        progress.start("Reading machine details", len(ids))
        for chunk in chunks(ids, settings.id_chunk):
            for raw in client.paginate(
                allowlist.MACHINES,
                "/api/v2/machines/",
                {"canonical_id__in": ",".join(chunk)},
            ):
                machine = MachineRow.model_validate(raw)
                machines[machine.canonical_id] = machine
            progress.advance(len(chunk))
        progress.finish()

        labresources: dict[str, LabResourceRow] = {}
        progress.start("Locating machines", len(ids))
        for chunk in chunks(ids, settings.id_chunk):
            for raw in client.paginate(
                allowlist.LABRESOURCES,
                "/api/v2/linked-labresources/",
                {"canonical_ids": ",".join(chunk)},
            ):
                lab = LabResourceRow.model_validate(raw)
                labresources.setdefault(lab.canonical_id, lab)
            progress.advance(len(chunk))
        progress.finish()

        reports: dict[str, list[ReportRow]] = {}
        if profile.reports != "none":
            progress.start("Collecting device information", len(ids))
            for chunk in chunks(ids, settings.id_chunk):
                for raw in client.paginate(
                    allowlist.REPORTS,
                    "/api/v2/machinereports/",
                    {"physical_machine__canonical_id__in": ",".join(chunk)},
                ):
                    report = ReportRow.model_validate(raw)
                    key = (report.canonical_id or "").strip()
                    if not key:
                        continue
                    reports.setdefault(key, []).append(report)
                    if keep_raw:
                        _raw(connection, selection_bundle, "report", key, raw)
                progress.advance(len(chunk))
            progress.finish()
            progress.note(
                f"found {sum(len(value) for value in reports.values())} reports "
                f"for {len(reports)} machines"
            )

        progress.start("Building the catalog", len(view_rows))
        for row in view_rows:
            canonical_id = row.canonical_id
            machine_row = machines.get(canonical_id)
            all_reports = reports.get(canonical_id, [])
            newest = _newest_report(all_reports)

            memory_total = _memory_of(newest)
            memory_max = _all_memory(all_reports)
            cpu_model, cpu_threads, cpu_cores = _cpu_of(newest)
            if memory_total is None:
                _issue(
                    connection,
                    "memory-unknown",
                    canonical_id,
                    "no report memory total; filter value is NULL",
                )
            if cpu_threads is None:
                _issue(
                    connection,
                    "threads-unknown",
                    canonical_id,
                    "no thread count in the report",
                )

            location_id = _location_for_flat_name(
                connection,
                (machine_row.location_name if machine_row else None),
            )
            _upsert_machine(
                connection,
                canonical_id=canonical_id,
                view=row,
                machine=machine_row,
                memory_total=memory_total,
                memory_max=memory_max,
                cpu_model=cpu_model,
                cpu_threads=cpu_threads,
                cpu_cores=cpu_cores,
                location_id=location_id,
                now=now,
            )
            _placement_from_labresource(
                connection,
                canonical_id,
                labresources.get(canonical_id),
                bundle_id=selection_bundle,
            )

            if newest is not None and newest.devices:
                groups = _device_groups(newest.devices)
                _write_device_groups(
                    connection,
                    canonical_id,
                    groups,
                    bundle_id=selection_bundle,
                    source="c3-summary",
                )
            progress.advance()
        progress.finish()

        full_used = 0
        full_devices = 0
        full_dimms = 0
        candidates = [
            (canonical_id, reports[canonical_id])
            for canonical_id in ids
            if reports.get(canonical_id)
        ]
        if profile.reports == "full":
            budget = profile.max_reports
            total = len(candidates) if budget is None else min(len(candidates), budget)
            progress.start("Collecting detailed device data", total)
            for canonical_id, all_reports in candidates:
                if budget is not None and full_used >= budget:
                    break
                newest = _newest_report(all_reports)
                if newest is None:
                    progress.advance()
                    continue
                dimms, devices = _apply_full_report(
                    connection,
                    client,
                    canonical_id,
                    newest.submission,
                    bundle_id=selection_bundle,
                    keep_raw=keep_raw,
                )
                full_used += 1
                full_dimms += dimms
                full_devices += devices
                progress.advance()
                if profile.pacing:
                    time.sleep(profile.pacing)
            progress.finish()
            progress.note(
                f"read {full_used} full reports: {full_devices} device groups, "
                f"{full_dimms} DIMMs"
            )

        if profile.relations or profile.ports:
            progress.start("Reading relationships and ports", len(ids))
            for canonical_id in ids:
                _per_machine(
                    connection, client, canonical_id, profile, selection_bundle
                )
                progress.advance()
            progress.finish()

        counts["http_requests"] = client.requests
        counts["http_cache_hits"] = client.cache_hits
        counts["reports"] = sum(len(value) for value in reports.values())
        counts["reports_full"] = full_used
        counts["report_devices"] = full_devices
        counts["memory_modules"] = full_dimms
        counts["labresources"] = len(labresources)
        return counts


def _apply_full_report(
    connection: sqlite3.Connection,
    client: C3Client,
    canonical_id: str,
    report_id: int,
    *,
    bundle_id: int,
    keep_raw: bool,
) -> tuple[int, int]:
    """Read one submitted report and fold its devices and DIMMs in."""

    try:
        payload = client.fetch_report(report_id)
    except C3Error as exc:
        _issue(connection, "report-unavailable", canonical_id, str(exc))
        return 0, 0
    if not isinstance(payload, dict):
        return 0, 0

    if keep_raw:
        _raw(connection, bundle_id, "report-slim", canonical_id, payload)

    # The full report is the same submission with complete device records, so
    # it replaces the summary-derived rows rather than duplicating them (the
    # two use different vendor spellings and identifiers).
    connection.execute(
        "DELETE FROM device_instance WHERE machine_id = ? AND source = 'c3-summary'",
        (canonical_id,),
    )

    dimms = _dimms_from_payload(
        connection,
        canonical_id,
        payload,
        bundle_id=bundle_id,
        source="c3-report",
    )
    devices = _write_device_groups(
        connection,
        canonical_id,
        _device_groups(payload.get("devices")),
        bundle_id=bundle_id,
        source="c3-report",
    )

    dmi_model, dmi_cores, dmi_threads = _cpu_from_dmi(payload)
    if dmi_model or dmi_cores or dmi_threads:
        connection.execute(
            """
            UPDATE machine SET
                cpu_model = coalesce(cpu_model, ?),
                cpu_cores = coalesce(cpu_cores, ?),
                cpu_threads = coalesce(cpu_threads, ?)
            WHERE canonical_id = ?
            """,
            (dmi_model, dmi_cores, dmi_threads, canonical_id),
        )
        if dmi_threads:
            connection.execute(
                "DELETE FROM data_issue WHERE kind = 'threads-unknown' "
                "AND machine_id = ?",
                (canonical_id,),
            )

    row = connection.execute(
        "SELECT memory_total_bytes FROM machine WHERE canonical_id = ?",
        (canonical_id,),
    ).fetchone()
    installed = connection.execute(
        "SELECT sum(size_bytes) AS total FROM memory_module "
        "WHERE machine_id = ? AND size_bytes IS NOT NULL",
        (canonical_id,),
    ).fetchone()["total"]
    if row is not None and row["memory_total_bytes"] is None and installed:
        connection.execute(
            "UPDATE machine SET memory_total_bytes = ?, "
            "memory_max_bytes = coalesce(memory_max_bytes, ?) "
            "WHERE canonical_id = ?",
            (installed, installed, canonical_id),
        )
        connection.execute(
            "DELETE FROM data_issue WHERE kind = 'memory-unknown' AND machine_id = ?",
            (canonical_id,),
        )
    return dimms, devices


def _per_machine(
    connection: sqlite3.Connection,
    client: C3Client,
    canonical_id: str,
    profile: Profile,
    bundle_id: int,
) -> None:
    if profile.relations:
        path = f"/api/v2/machines/{canonical_id}/relations/"
        try:
            payload = client.get_page(allowlist.RELATIONS, path)
        except C3Error:
            payload = []
        for raw in as_list(payload):
            if not isinstance(raw, dict):
                continue
            relation = RelationRow.model_validate(raw)
            kind = (relation.relation_type or "").strip()
            related = canonical_id_of(relation.related_machine)
            other = canonical_id_of(relation.machine)
            if kind and related and other:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO machine_link
                        (machine_id, related_machine_id, kind, directed,
                         source, bundle_id)
                    VALUES (?, ?, ?, 1, 'c3', ?)
                    """,
                    (other, related, kind, bundle_id),
                )

    if profile.ports:
        path = f"/api/v2/machines/{canonical_id}/ports/"
        try:
            payload = client.get_page(allowlist.PORTS, path)
        except C3Error:
            payload = []
        connection.execute(
            "DELETE FROM network_port WHERE machine_id = ? AND source = 'c3-ports'",
            (canonical_id,),
        )
        for raw in as_list(payload):
            if not isinstance(raw, dict):
                continue
            port = PortRow.model_validate(raw)
            connection.execute(
                """
                INSERT INTO network_port
                    (machine_id, name, hardware_address, port_type, speed,
                     use, source, bundle_id)
                VALUES (?, ?, ?, ?, ?, ?, 'c3-ports', ?)
                """,
                (
                    canonical_id,
                    port.name,
                    port.hardware_address,
                    port.port_type,
                    port.speed,
                    port.use or port.mode,
                    bundle_id,
                ),
            )


def _finalise(
    connection: sqlite3.Connection,
    counts: dict[str, int],
    build_id: int,
    keep_raw: bool,
) -> None:
    db.rebuild_fts(connection)
    connection.execute(
        "UPDATE build_run SET finished_at = ?, counts_json = ? WHERE id = ?",
        (utcnow(), json.dumps(counts, sort_keys=True), build_id),
    )
    db.set_meta(connection, "build.finished_at", utcnow())
    db.set_meta(connection, "build.counts", json.dumps(counts, sort_keys=True))

    rows = connection.execute("SELECT count(*) FROM source_record").fetchone()[0]
    db.set_meta(connection, "build.raw_records", str(rows))
    if not keep_raw:
        connection.execute("DELETE FROM source_record")

    for issue in connection.execute(
        "SELECT kind, count(*) AS n FROM data_issue GROUP BY kind"
    ).fetchall():
        counts[f"issue:{issue['kind']}"] = issue["n"]
    db.set_meta(connection, "build.counts", json.dumps(counts, sort_keys=True))
    connection.execute("PRAGMA optimize")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m rackhound.build",
        description="Build a rackhound catalog (snap build step, ADR-0019).",
    )
    parser.add_argument("--profile", type=Path, help="profile TOML")
    parser.add_argument("--out", type=Path, help="catalog path")
    parser.add_argument("--base-url", help="override the C3 base URL")
    parser.add_argument(
        "--device-ledger",
        action="append",
        default=[],
        type=Path,
        metavar="PATH",
        help="CSV or JSONL device ledger (repeatable)",
    )
    parser.add_argument(
        "--link-ledger",
        action="append",
        default=[],
        type=Path,
        metavar="PATH",
        help="JSONL link or placement ledger (repeatable)",
    )
    parser.add_argument(
        "--reports",
        choices=(*REPORT_MODES, "list", "slim"),
        help="report depth: none, summary (memory and CPU), full (devices and DIMMs)",
    )
    parser.add_argument("--max-machines", type=int)
    parser.add_argument("--max-reports", type=int)
    parser.add_argument("--relations", action="store_true", default=None)
    parser.add_argument("--ports", action="store_true", default=None)
    parser.add_argument("--pacing", type=float)
    parser.add_argument(
        "--no-raw",
        action="store_true",
        help="do not retain raw source records (ADR-0008)",
    )
    parser.add_argument(
        "--progress",
        choices=("auto", "plain", "none"),
        default="auto",
        help="progress on a terminal, plain timed lines, or silent",
    )
    parser.add_argument(
        "--cache-ttl",
        type=int,
        metavar="MINUTES",
        help="reuse cached responses younger than this (default 1440, one day)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        metavar="PATH",
        help="where to keep cached responses",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="neither read nor write the response cache",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="revalidate cached responses instead of trusting the TTL",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    if args.out:
        settings.db_path = args.out
    if args.base_url:
        settings.base_url = args.base_url

    try:
        profile = load_profile(args.profile) if args.profile else Profile()
        if args.reports:
            profile.reports = report_mode(args.reports)
        if args.max_machines is not None:
            profile.max_machines = args.max_machines
        if args.max_reports is not None:
            profile.max_reports = args.max_reports
        if args.relations is not None:
            profile.relations = args.relations
        if args.ports is not None:
            profile.ports = args.ports
        if args.pacing is not None:
            profile.pacing = args.pacing
        if args.cache_ttl is not None:
            settings.http_cache_ttl_minutes = args.cache_ttl
        if args.cache_dir is not None:
            settings.http_cache_dir = args.cache_dir
        if args.no_cache:
            settings.http_cache = False
        if args.refresh:
            settings.http_cache_refresh = True
        profile.keep_raw = not args.no_raw

        run_build(
            settings,
            profile,
            ledgers=[*args.device_ledger, *args.link_ledger],
            out=args.out,
            progress_mode=args.progress,
        )
    except (ConfigError, C3Error, IngestError, SizeError, db.CatalogError) as exc:
        print(f"rackhound build: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
