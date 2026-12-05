"""Ledger ingest reports line numbers and never drops a row."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rackhound import db
from rackhound.ingest import IngestError, ingest_devices_csv, ingest_jsonl

HEADER = (
    "record,canonical_id,category,subsystem,bus,vendor,model,identifier,"
    "subsystem_identifier,serial,firmware,size_bytes,media,rotational,count,"
    "firmware_version,as_of,generated_at,source,notes\n"
)


@pytest.fixture()
def connection(tmp_path: Path):
    catalog = db.connect_build(tmp_path / "catalog.sqlite")
    bundle = catalog.execute(
        "INSERT INTO source_bundle (kind, source, ingested_at) "
        "VALUES ('ledger', 'local-scan', datetime('now'))"
    ).lastrowid
    yield catalog, int(bundle)
    catalog.close()


def test_csv_device_row(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "devices.csv"
    path.write_text(
        HEADER + "device,M1,storage,nvme-ssd,nvme,Samsung,PM9A3,144d:a80a,,S1,FW1,"
        "3.84TB,nvme,false,2,,2026-01-01,2026-01-01,scan,root mirror\n"
    )
    result = ingest_devices_csv(catalog, path, bundle_id=bundle)
    assert result.devices == 1
    assert result.machines_created == 1

    row = catalog.execute(
        """
        SELECT dm.media, dm.bus, dm.vendor, dm.model, di.count, di.size_bytes,
               di.rotational, di.identifier
        FROM device_instance di JOIN device_model dm ON dm.id = di.device_model_id
        """
    ).fetchone()
    assert row["media"] == "nvme"
    assert row["bus"] == "nvme"
    assert row["count"] == 2
    assert row["size_bytes"] == 3_840_000_000_000
    assert row["rotational"] == 0
    assert row["identifier"] == "144d:a80a"


def test_csv_bad_row_has_line_number(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "devices.csv"
    path.write_text(
        HEADER
        + "device,M1,storage,nvme-ssd,nvme,Samsung,PM9A3,,,S1,,3TiB,nvme,false,1,,,,\n"
        + "device,M1,storage,nvme-ssd,nvme,Samsung,PM9A3,,,S2,,3TiB,"
        + "floppy,false,1,,,,\n"
    )
    with pytest.raises(IngestError) as error:
        ingest_devices_csv(catalog, path, bundle_id=bundle)
    assert "devices.csv:3" in str(error.value)
    assert "floppy" in str(error.value)


def test_csv_missing_header_is_rejected(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "devices.csv"
    path.write_text("canonical_id,category\nM1,storage\n")
    with pytest.raises(IngestError, match="header is missing"):
        ingest_devices_csv(catalog, path, bundle_id=bundle)


def test_media_inferred_from_bus(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "devices.csv"
    path.write_text(
        HEADER + "device,M1,storage,,nvme,Vendor,Model,,,S,,1TiB,,true,1,,,,\n"
    )
    ingest_devices_csv(catalog, path, bundle_id=bundle)
    row = catalog.execute("SELECT media FROM device_model").fetchone()
    assert row["media"] == "nvme"
    rotational = catalog.execute("SELECT rotational FROM device_instance").fetchone()
    assert rotational["rotational"] == 1


def test_jsonl_link_and_placement(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "facts.jsonl"
    records = [
        {
            "record": "link",
            "canonical_id": "N2",
            "related_canonical_id": "C1",
            "kind": "in_chassis",
        },
        {
            "record": "link",
            "canonical_id": "P1",
            "related_canonical_id": "P2",
            "kind": "peer_of",
        },
        {
            "record": "placement",
            "canonical_id": "C1",
            "datacentre": "TOR3",
            "rack": "R12",
            "slot": "U12",
        },
    ]
    path.write_text("\n".join(json.dumps(record) for record in records) + "\n")
    result = ingest_jsonl(catalog, path, bundle_id=bundle)
    assert result.links == 2
    assert result.placements == 1

    linked = catalog.execute(
        "SELECT machine_id, related_machine_id, directed FROM machine_link "
        "WHERE kind = 'peer_of'"
    ).fetchone()
    assert linked["directed"] == 0
    assert linked["machine_id"] < linked["related_machine_id"]

    location = catalog.execute(
        "SELECT name, kind FROM location WHERE kind = 'rack'"
    ).fetchone()
    assert location["name"] == "R12"


def test_jsonl_connectivity_record(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "facts.jsonl"
    path.write_text(
        json.dumps(
            {
                "record": "connectivity",
                "canonical_id": "M1",
                "target": "internet",
                "ok": True,
                "method": "curl",
                "latency_ms": 8.5,
                "as_of": "2026-01-01",
            }
        )
        + "\n"
    )
    result = ingest_jsonl(catalog, path, bundle_id=bundle)
    assert result.connectivity == 1
    row = catalog.execute("SELECT * FROM connectivity_check").fetchone()
    assert row["target"] == "internet"
    assert row["ok"] == 1
    assert row["latency_ms"] == 8.5


def test_jsonl_unknown_kind_is_reported(connection, tmp_path: Path):
    catalog, bundle = connection
    path = tmp_path / "facts.jsonl"
    path.write_text(
        json.dumps(
            {
                "record": "link",
                "canonical_id": "A",
                "related_canonical_id": "B",
                "kind": "invented",
            }
        )
        + "\n"
    )
    with pytest.raises(IngestError) as error:
        ingest_jsonl(catalog, path, bundle_id=bundle)
    assert "facts.jsonl:1" in str(error.value)
    assert "link_kind" in str(error.value)
