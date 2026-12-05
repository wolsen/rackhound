"""The dump is stably ordered and excludes secrets (ADR-0015, ADR-0017)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from rackhound.dump import dump_all


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_dump_entities(catalog: sqlite3.Connection, tmp_path: Path):
    out = tmp_path / "dump"
    written = dump_all(catalog, out)
    assert written["machines.jsonl"] == 4
    assert written["devices.jsonl"] == 13
    assert written["links.jsonl"] == 1
    assert written["memory_modules.jsonl"] == 1
    assert written["connectivity.jsonl"] == 3

    machines = read(out / "machines.jsonl")
    assert machines[1]["device_id"] == "dl380-01"
    assert [row["canonical_id"] for row in machines] == sorted(
        row["canonical_id"] for row in machines
    )
    assert machines[0]["location_path"] in (None, "TOR3 / R12")


def test_dump_excludes_serials_and_raw_records(
    catalog: sqlite3.Connection, tmp_path: Path
):
    out = tmp_path / "dump"
    dump_all(catalog, out)
    for path in out.iterdir():
        text = path.read_text()
        assert "S6B0NX0T1" not in text
        assert "ZA1B2C3D" not in text
        assert "source_record" not in text
    devices = read(out / "devices.jsonl")
    assert devices
    assert all("serial" not in row for row in devices)


def test_dump_is_deterministic(catalog: sqlite3.Connection, tmp_path: Path):
    first = tmp_path / "a"
    second = tmp_path / "b"
    dump_all(catalog, first)
    dump_all(catalog, second)
    for path in first.iterdir():
        assert path.read_bytes() == (second / path.name).read_bytes()
