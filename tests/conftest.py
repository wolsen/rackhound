"""Shared fixtures: a small, deterministic catalog."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rackhound import db
from rackhound.text import normalise_pattern


def _execute(connection: sqlite3.Connection, sql: str, params=()) -> None:
    connection.execute(sql, params)


def populate(connection: sqlite3.Connection) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    db.set_meta(connection, "build.finished_at", now)
    db.set_meta(connection, "build.profile", "test")

    connection.execute(
        "INSERT INTO location (id, name, kind) VALUES (1, 'TOR3', 'datacentre')"
    )
    connection.execute(
        "INSERT INTO location (id, name, kind, parent_id) VALUES (2, 'R12', 'rack', 1)"
    )

    machines = [
        # id, make, model, arch_raw, arch_canonical, category, threads, memory, location
        (
            "202410-35902",
            "Dell",
            "PowerEdge R760",
            "amd64",
            "amd64",
            "server",
            64,
            137438953472,
            2,
        ),
        (
            "202310-00001",
            "HPE",
            "ProLiant DL380",
            "x86_64",
            "amd64",
            "server",
            32,
            68719476736,
            None,
        ),
        (
            "202310-00002",
            "Lenovo",
            "ThinkSystem SR650",
            "aarch64",
            "arm64",
            "server",
            16,
            None,
            None,
        ),
        (
            "202001-99999",
            "Dell",
            "XPS 13",
            "amd64",
            "amd64",
            "laptop",
            8,
            17179869184,
            None,
        ),
    ]
    for (
        canonical_id,
        make,
        model,
        arch_raw,
        arch_canonical,
        category,
        threads,
        memory,
        location,
    ) in machines:
        connection.execute(
            """
            INSERT INTO machine
                (canonical_id, label, make, model, arch_raw, arch_canonical,
                 category, state, ownership, is_confidential, memory_total_bytes,
                 memory_max_bytes, cpu_model, cpu_threads, cpu_cores, location_id,
                 source, first_seen_at, last_seen_at, stale)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Unknown', 'canonical', 0, ?, ?, ?, ?,
                    ?, ?, 'c3', ?, ?, 0)
            """,
            (
                canonical_id,
                f"{make} {model}",
                make,
                model,
                arch_raw,
                arch_canonical,
                category,
                memory,
                memory,
                "Xeon Gold 6348" if category == "server" else "Core i7",
                threads,
                threads // 2,
                location,
                now,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO machine_source_id (machine_id, source, key) "
            "VALUES (?, 'c3', ?)",
            (canonical_id, canonical_id),
        )

    connection.execute(
        "UPDATE machine SET device_id = 'devastator' "
        "WHERE canonical_id = '202410-35902'"
    )
    connection.execute(
        "UPDATE machine SET device_id = 'dl380-01' WHERE canonical_id = '202310-00001'"
    )

    connection.execute(
        """
        INSERT INTO placement
            (machine_id, location_id, datacentre, rack, frame, shelf, slot,
             pdu_make, pdu_ip, outlet, switch_make, switch_ip, switch_port,
             source)
        VALUES ('202410-35902', 2, 'TOR3', 'R12', 'F03', 'S07', 'U12',
                'APC', '10.0.0.9', '14', 'Arista', '10.0.0.2', 'Gi1/0/7', 'c3')
        """
    )

    models = [
        (
            1,
            "storage|nvme-ssd|nvme|nvme|Samsung|PM9A3",
            "storage",
            "nvme-ssd",
            "nvme",
            "nvme",
            "Samsung",
            "PM9A3",
        ),
        (
            2,
            "storage|sata-hdd|sata|rotational|Seagate|Exos X16",
            "storage",
            "sata-hdd",
            "sata",
            "rotational",
            "Seagate",
            "Exos X16",
        ),
        (
            3,
            "storage|sata-ssd|sata|ssd|Intel|S4510",
            "storage",
            "sata-ssd",
            "sata",
            "ssd",
            "Intel",
            "S4510",
        ),
        (
            4,
            "usb|flash|usb|unknown|SanDisk|Ultra",
            "usb",
            "flash",
            "usb",
            "unknown",
            "SanDisk",
            "Ultra",
        ),
        (
            5,
            "accelerator|gpu|unknown|NVIDIA|A100",
            "accelerator",
            "gpu",
            "pci",
            "unknown",
            "NVIDIA",
            "A100",
        ),
        (
            6,
            "network||unknown|Mellanox|ConnectX-6",
            "network",
            None,
            "pci",
            "unknown",
            "Mellanox",
            "ConnectX-6",
        ),
        (
            7,
            "video|display|unknown|ASPEED|AST2600",
            "video",
            "display",
            "pci",
            "unknown",
            "ASPEED",
            "AST2600",
        ),
        (
            8,
            "network|wireless|unknown|Intel|AX210",
            "network",
            "wireless",
            "pci",
            "unknown",
            "Intel",
            "AX210",
        ),
        (
            9,
            "network||unknown|Mellanox|ConnectX-7",
            "network",
            None,
            "pci",
            "unknown",
            "Mellanox",
            "ConnectX-7",
        ),
        (
            10,
            "network||unknown|Mellanox|BlueField-2",
            "network",
            None,
            "pci",
            "unknown",
            "Mellanox",
            "BlueField-2",
        ),
    ]
    for model_id, key, category, subsystem, bus, media, vendor, model in models:
        connection.execute(
            """
            INSERT INTO device_model
                (id, normalized_key, category, subsystem, bus, media, vendor,
                 model, search_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                model_id,
                key,
                category,
                subsystem,
                bus,
                media,
                vendor,
                model,
                normalise_pattern(f"{vendor} {model}"),
            ),
        )

    instances = [
        ("202410-35902", 1, 2, 3_840_000_000_000, 0, "S6B0NX0T1", "local-scan"),
        ("202410-35902", 2, 4, 16_000_000_000_000, 1, "ZA1B2C3D", "local-scan"),
        ("202410-35902", 4, 1, 64_000_000_000, 0, None, "local-scan"),
        ("202310-00001", 2, 8, 8_000_000_000_000, 1, None, "local-scan"),
        ("202310-00002", 3, 2, 1_920_000_000_000, 0, None, "local-scan"),
        ("202410-35902", 5, 2, None, None, None, "c3-report"),
        ("202410-35902", 6, 2, None, None, None, "c3-report"),
        ("202410-35902", 7, 1, None, None, None, "c3-report"),
        ("202310-00001", 6, 1, None, None, None, "c3-report"),
        ("202310-00001", 8, 1, None, None, None, "c3-report"),
        ("202410-35902", 9, 1, None, None, None, "c3-report"),
        ("202410-35902", 10, 1, None, None, None, "c3-report"),
        ("202310-00001", 9, 1, None, None, None, "c3-report"),
    ]
    for machine_id, model_id, count, size, rotational, serial, source in instances:
        connection.execute(
            """
            INSERT INTO device_instance
                (machine_id, device_model_id, count, size_bytes, rotational,
                 serial, identifier, source)
            VALUES (?, ?, ?, ?, ?, ?, '', ?)
            """,
            (machine_id, model_id, count, size, rotational, serial, source),
        )

    connection.execute(
        "INSERT INTO memory_module (machine_id, locator, bank_locator, size_bytes, "
        "speed_mts, part_number, source) VALUES ('202410-35902', 'DIMM_A1', "
        "'BANK 0', 68719476736, 3200, 'M393A8G40AB2', 'c3-report')"
    )

    connection.execute(
        """
        INSERT INTO machine_link
            (machine_id, related_machine_id, kind, directed, source)
        VALUES ('202410-35902', '202310-00001', 'hosts', 1, 'c3')
        """
    )

    checks = [
        ("202410-35902", "internet", 1, "curl", 12.5),
        ("202410-35902", "cluster-peers", 1, "ping", 0.4),
        ("202310-00001", "internet", 0, "curl", None),
    ]
    for machine_id, target, ok, method, latency in checks:
        connection.execute(
            """
            INSERT INTO connectivity_check
                (machine_id, target, ok, method, latency_ms, source)
            VALUES (?, ?, ?, ?, ?, 'local-scan')
            """,
            (machine_id, target, ok, method, latency),
        )

    db.rebuild_fts(connection)
    connection.commit()


@pytest.fixture()
def catalog_path(tmp_path: Path) -> Path:
    path = tmp_path / "catalog.sqlite"
    connection = db.connect_build(path)
    try:
        populate(connection)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA journal_mode = DELETE")
    finally:
        connection.close()
    return path


@pytest.fixture()
def catalog(catalog_path: Path) -> sqlite3.Connection:
    connection = db.connect_catalog(catalog_path)
    yield connection
    connection.close()
