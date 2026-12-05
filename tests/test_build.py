"""The build composes API pages into a source-neutral catalog."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from rackhound import build, db
from rackhound.config import Settings
from rackhound.sources.allowlist import LABRESOURCES, MACHINES, REPORTS, VIEW

VIEW_ROWS = [
    {
        "canonical_id": "202410-35902",
        "category": "server",
        "arch": "x86_64",
        "make": "Dell",
        "model": "PowerEdge R760",
    },
    # The view emits several rows per machine through its left joins.
    {
        "canonical_id": "202410-35902",
        "category": "server",
        "arch": "x86_64",
        "make": "Dell",
        "model": "PowerEdge R760",
    },
    {
        "canonical_id": "202310-00001",
        "category": "server",
        "arch": "aarch64",
        "make": "HPE",
        "model": "ProLiant DL380",
    },
]

MACHINE_ROWS = {
    "202410-35902": {
        "canonical_id": "202410-35902",
        "arch_name": "x86_64",
        "location_name": "TOR3-DH1",
        "is_confidential": False,
        "status": "Unknown",
        "device_id": "devastator",
        "secure_id": "do-not-store-me",
    },
    "202310-00001": {
        "canonical_id": "202310-00001",
        "arch_name": "aarch64",
        "location_name": "LON1-R04",
        "is_confidential": False,
        "status": "In Use",
    },
}

LAB_ROWS = [
    {
        "canonical_id": "202410-35902",
        "role": "DUT",
        # The API spells this key with a British "re"; the catalog does not.
        "datacentre": "TOR3",
        "locations": {"frame": "F03", "shelf": "S07", "partition": "U12"},
        "outlets": {"pdu_make": "APC", "pdu_ip": "10.0.0.9", "outlet": "14"},
        "ports": {"switch_make": "Arista", "switch_ip": "10.0.0.2", "port": "Gi1/0/7"},
        "ip_address": "10.1.1.5",
        "bmc_ip": "10.1.1.6",
    }
]

REPORT_FIXTURES = {
    "202410-35902": [
        {
            "canonical_id": "202410-35902",
            "submission": 1,
            "memory": {"total": "64GiB"},
            "cpu": {"model": "Xeon Gold 6348"},
            "devices": {
                "network": [
                    {
                        "vendor": "Mellanox",
                        "product": "ConnectX-6",
                        "identifier": "15b3:101b",
                    }
                ]
            },
        },
        {
            "canonical_id": "202410-35902",
            "submission": 2,
            "memory": {"total": "128GiB"},
            "cpu": {"model": "Xeon Gold 6348"},
            "devices": {
                "network": [
                    {
                        "vendor": "Mellanox",
                        "product": "ConnectX-6",
                        "identifier": "15b3:101b",
                    }
                ]
            },
        },
    ]
}

SLIM = {
    "devices": [
        {
            "category": "DISK",
            "vendor": "Samsung",
            "product": "PM9A3",
            "bus": "nvme",
            "product_id": "a80a",
            "subproduct_id": "a801",
        },
        {
            "category": "DISK",
            "vendor": "Samsung",
            "product": "PM9A3",
            "bus": "nvme",
            "product_id": "a80a",
            "subproduct_id": "a801",
        },
        {"category": "RAID", "vendor": "Broadcom", "product": "MegarAID 9560"},
        {"category": "USB", "vendor": "SanDisk", "product": "Ultra"},
        {
            "category": "NETWORK",
            "vendor": "Mellanox Technologies",
            "product": "ConnectX-6",
            "bus": "pci",
            "vendor_id": "15b3",
            "product_id": "101b",
            "path": "/devices/pci0000:00/0000:3b:00.0",
        },
        {
            "category": "NETWORK",
            "vendor": "Mellanox Technologies",
            "product": "ConnectX-6",
            "bus": "pci",
            "vendor_id": "15b3",
            "product_id": "101b",
            "path": "/devices/pci0000:00/0000:3b:00.1",
        },
    ],
    "raw-devices-dmi": [
        {
            "category": ["DEVICE"],
            "device_locator": "DIMM_A1",
            "device_bank_locator": "BANK 0",
            "device_size": "64 GB",
            "device_configured_memory_speed": "3200 MT/s",
            "device_part_number": "M393A8G40AB2",
            "device_rank": 2,
            "device_type_detail": "Synchronous Registered (Buffered)",
        },
        {
            "category": ["PROCESSOR"],
            "processor_version": "Xeon Gold 6348",
            "processor_core_count": "64",
            "processor_thread_count": "128",
        },
    ],
}


class FakeClient:
    def __init__(self, **kwargs) -> None:
        self.requests = 0
        self.cache_hits = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        return None

    def check(self) -> None:
        return None

    def paginate(self, endpoint, path, params=None, *, max_items=None, on_total=None):
        params = params or {}
        if endpoint == VIEW:
            yield from VIEW_ROWS[: max_items or None]
        elif endpoint == MACHINES:
            for canonical_id in str(params.get("canonical_id__in", "")).split(","):
                if canonical_id in MACHINE_ROWS:
                    yield MACHINE_ROWS[canonical_id]
        elif endpoint == LABRESOURCES:
            for row in LAB_ROWS:
                if row["canonical_id"] in str(params.get("canonical_ids", "")):
                    yield row
        elif endpoint == REPORTS:
            for canonical_id, reports in REPORT_FIXTURES.items():
                if canonical_id in str(
                    params.get("physical_machine__canonical_id__in", "")
                ):
                    yield from reports

    def get_page(self, endpoint, path, params=None):
        return []

    def fetch_report(self, report_id):
        assert report_id == 2
        return SLIM


@pytest.fixture()
def built(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(build, "C3Client", FakeClient)
    settings = Settings(
        base_url="https://c3.example",
        session_id=SecretStr("test-session"),
        db_path=tmp_path / "catalog.sqlite",
        http_cache=False,
    )
    profile = build.Profile(
        name="test",
        filter={"category": "server", "memory_gte": "64GiB"},
        reports="full",
    )
    build.run_build(settings, profile, log=lambda *_args: None, progress_mode="none")
    return settings.database


def test_build_deduplicates_and_canonicalises(built: Path):
    connection = db.connect_catalog(built)
    try:
        machines = connection.execute(
            "SELECT * FROM machine ORDER BY canonical_id"
        ).fetchall()
        assert len(machines) == 2
        assert machines[0]["arch_canonical"] == "arm64"
        assert machines[1]["arch_canonical"] == "amd64"
        assert machines[1]["arch_raw"] == "x86_64"
        assert machines[1]["memory_total_bytes"] == 128 * 1024**3
        assert machines[1]["memory_max_bytes"] == 128 * 1024**3
        # Thread and core counts come from the DMI processor records.
        assert machines[1]["cpu_threads"] == 128
        assert machines[1]["cpu_cores"] == 64
        assert machines[1]["cpu_model"] == "Xeon Gold 6348"
        assert machines[1]["device_id"] == "devastator"
        counts = json.loads(db.get_meta(connection, "build.counts"))
        assert counts["machines"] == 2
        assert counts["redundant_view_rows"] == 1
    finally:
        connection.close()


def test_build_stores_placement_and_ports(built: Path):
    connection = db.connect_catalog(built)
    try:
        placement = connection.execute("SELECT * FROM placement").fetchone()
        assert placement["datacenter"] == "TOR3"
        assert placement["rack"] is None
        assert placement["outlet"] == "14"
        ports = connection.execute(
            "SELECT name FROM network_port ORDER BY name"
        ).fetchall()
        assert [row["name"] for row in ports] == ["bmc", "primary"]
    finally:
        connection.close()


def test_build_maps_devices_and_never_stores_secure_id(built: Path):
    connection = db.connect_catalog(built)
    try:
        devices = connection.execute(
            """
            SELECT dm.category, dm.media, dm.vendor, dm.model, di.count
            FROM device_instance di JOIN device_model dm ON dm.id = di.device_model_id
            ORDER BY dm.category, dm.model
            """
        ).fetchall()
        by_category = {(row["category"], row["model"]): row for row in devices}
        assert by_category[("storage", "PM9A3")]["count"] == 2
        assert by_category[("storage", "PM9A3")]["media"] == "nvme"
        assert ("raid", "MegarAID 9560") in by_category
        assert ("usb", "Ultra") in by_category
        network = by_category[("network", "ConnectX-6")]
        assert network["count"] == 1
        # The full report replaced the summary-derived duplicate.
        assert (
            connection.execute(
                "SELECT count(*) FROM device_instance WHERE source = 'c3-summary'"
            ).fetchone()[0]
            == 0
        )

        blob = "".join(
            row["value"] for row in connection.execute("SELECT value FROM meta")
        )
        assert "do-not-store-me" not in blob
        assert (
            connection.execute(
                "SELECT count(*) FROM source_record WHERE raw LIKE '%do-not-store-me%'"
            ).fetchone()[0]
            == 0
        )
    finally:
        connection.close()


def test_build_stores_dimm_layout(built: Path):
    connection = db.connect_catalog(built)
    try:
        modules = connection.execute("SELECT * FROM memory_module").fetchall()
        assert len(modules) == 1
        assert modules[0]["locator"] == "DIMM_A1"
        assert modules[0]["size_bytes"] == 64_000_000_000
        assert modules[0]["speed_mts"] == 3200
        assert modules[0]["rank"] == 2
    finally:
        connection.close()


def test_normalise_filters_never_forwards_units():
    filters = build.normalise_filters(
        {
            "memory_gte": "64GiB",
            "cpu_thread_count_gte": "32",
            "arch_name__in": ["x86_64", "arm64"],
            "category": "server",
        }
    )
    assert filters == {
        "memory_gte": str(64 * 1024**3),
        "cpu_thread_count_gte": "32",
        "arch_name__in": "x86_64,arm64",
        "category": "server",
    }


def test_bad_unit_is_a_config_error():
    from rackhound.config import ConfigError

    with pytest.raises(ConfigError):
        build.normalise_filters({"memory_gte": "lots"})
