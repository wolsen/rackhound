"""The installed CLI: bare-noun flags, honest failures and read-only access."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from typer.testing import CliRunner

from rackhound.cli import app

runner = CliRunner()


def invoke(*args: str):
    return runner.invoke(app, list(args))


def test_find_uses_bare_noun_flags(catalog_path):
    result = invoke(
        "find",
        "--db",
        str(catalog_path),
        "--threads",
        "32",
        "--memory",
        "64GiB",
        "--format",
        "json",
    )
    assert result.exit_code == 0, result.output
    records = json.loads(result.output)
    assert {record["canonical_id"] for record in records} == {
        "202410-35902",
        "202310-00001",
    }


def test_media_and_nvme_flags(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--nvme", "2", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [record["canonical_id"] for record in json.loads(result.output)] == [
        "202410-35902"
    ]


def test_host_flag(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--host", "dl380", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    records = json.loads(result.output)
    assert [record["canonical_id"] for record in records] == ["202310-00001"]
    assert records[0]["device_id"] == "dl380-01"


def test_gpu_and_nic_flags(catalog_path):
    gpus = invoke("find", "--db", str(catalog_path), "--gpu", "2", "--format", "json")
    assert gpus.exit_code == 0, gpus.output
    assert [record["canonical_id"] for record in json.loads(gpus.output)] == [
        "202410-35902"
    ]

    nics = invoke("find", "--db", str(catalog_path), "--nic", "1", "--format", "json")
    assert nics.exit_code == 0, nics.output
    assert {record["canonical_id"] for record in json.loads(nics.output)} == {
        "202410-35902",
        "202310-00001",
    }


def test_hardware_type_query(catalog_path):
    result = invoke(
        "find",
        "--db",
        str(catalog_path),
        "--cpu",
        "32",
        "--memory",
        "64GiB",
        "--nic",
        "connectx7",
        "--nic",
        "bluefield2",
        "--format",
        "json",
    )
    assert result.exit_code == 0, result.output
    records = json.loads(result.output)
    assert [record["canonical_id"] for record in records] == ["202410-35902"]


def test_reaches_flag(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--reaches", "internet", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in json.loads(result.output)] == [
        "202410-35902"
    ]


def test_provisioning_port_flag(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--provisioning-port", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in json.loads(result.output)] == [
        "202410-35902"
    ]


def test_rack_filter(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--rack", "R12", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in json.loads(result.output)] == [
        "202410-35902"
    ]


def test_compound_hardware_query(catalog_path):
    result = invoke(
        "find",
        "--db",
        str(catalog_path),
        "--nic",
        "4",
        "--nic",
        "connectx6=2",
        "--format",
        "json",
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in json.loads(result.output)] == [
        "202410-35902"
    ]


def test_invalid_model_minimum_is_a_usage_error(catalog_path):
    result = invoke("find", "--db", str(catalog_path), "--nic", "connectx6=lots")
    assert result.exit_code != 0


def test_bare_memory_number_means_gib(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--memory", "64", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert {row["canonical_id"] for row in json.loads(result.output)} == {
        "202410-35902",
        "202310-00001",
    }


def test_model_pattern_ignores_separators(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--nic", "connectx-7", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert {row["canonical_id"] for row in json.loads(result.output)} == {
        "202410-35902",
        "202310-00001",
    }


def test_old_qualified_flag_is_a_usage_error(catalog_path):
    result = invoke("find", "--db", str(catalog_path), "--threads-gte", "32")
    assert result.exit_code != 0


def test_status_reports_build_and_counts(catalog_path):
    result = invoke("status", "--db", str(catalog_path), "--json")
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["counts"]["machine"] == 4
    assert report["build"]["profile"] == "test"


def test_stale_catalog_is_refused(catalog_path):
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    writable = sqlite3.connect(catalog_path)
    writable.execute(
        "UPDATE meta SET value = ? WHERE key = 'build.finished_at'", (old,)
    )
    writable.commit()
    writable.close()

    refused = invoke("find", "--db", str(catalog_path))
    assert refused.exit_code != 0

    allowed = invoke("find", "--db", str(catalog_path), "--allow-stale")
    assert allowed.exit_code == 0, allowed.output


def test_sql_is_read_only(catalog_path):
    result = invoke("sql", "DELETE FROM machine", "--db", str(catalog_path))
    assert result.exit_code != 0


def test_dump_writes_jsonl(catalog_path, tmp_path):
    out = tmp_path / "dump"
    result = invoke("dump", "--db", str(catalog_path), "--out", str(out))
    assert result.exit_code == 0, result.output
    assert (out / "machines.jsonl").is_file()
    assert (out / "devices.jsonl").is_file()
