"""The installed CLI: bare-noun flags, honest failures and read-only access."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from typer.testing import CliRunner

from rackhound.cli import app

runner = CliRunner()


def invoke(*args: str):
    return runner.invoke(app, list(args))


def rows_of(result) -> list[dict]:
    return json.loads(result.output)["rows"]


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
    records = rows_of(result)
    assert {record["canonical_id"] for record in records} == {
        "202410-35902",
        "202310-00001",
    }


def test_media_and_nvme_flags(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--nvme", "2", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [record["canonical_id"] for record in rows_of(result)] == ["202410-35902"]


def test_host_flag(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--host", "dl380", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    records = rows_of(result)
    assert [record["canonical_id"] for record in records] == ["202310-00001"]
    assert records[0]["device_id"] == "dl380-01"


def test_gpu_and_nic_flags(catalog_path):
    gpus = invoke("find", "--db", str(catalog_path), "--gpu", "2", "--format", "json")
    assert gpus.exit_code == 0, gpus.output
    assert [record["canonical_id"] for record in rows_of(gpus)] == ["202410-35902"]

    nics = invoke("find", "--db", str(catalog_path), "--nic", "1", "--format", "json")
    assert nics.exit_code == 0, nics.output
    assert {record["canonical_id"] for record in rows_of(nics)} == {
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
    records = rows_of(result)
    assert [record["canonical_id"] for record in records] == ["202410-35902"]


def test_rack_filter(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--rack", "R12", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in rows_of(result)] == ["202410-35902"]


def test_compound_hardware_query(catalog_path):
    result = invoke(
        "find",
        "--db",
        str(catalog_path),
        "--nic",
        "2x2",
        "--nic",
        "connectx6",
        "--format",
        "json",
    )
    assert result.exit_code == 0, result.output
    assert [row["canonical_id"] for row in rows_of(result)] == ["202410-35902"]

    too_many = invoke(
        "find", "--db", str(catalog_path), "--nic", "3x2", "--format", "json"
    )
    assert too_many.exit_code == 0, too_many.output
    assert rows_of(too_many) == []


def test_invalid_model_minimum_is_a_usage_error(catalog_path):
    result = invoke("find", "--db", str(catalog_path), "--nic", "connectx6=lots")
    assert result.exit_code != 0


def test_bare_memory_number_means_gib(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--memory", "64", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert {row["canonical_id"] for row in rows_of(result)} == {
        "202410-35902",
        "202310-00001",
    }


def test_model_pattern_ignores_separators(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--nic", "connectx-7", "--format", "json"
    )
    assert result.exit_code == 0, result.output
    assert {row["canonical_id"] for row in rows_of(result)} == {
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


def test_old_catalog_still_answers(catalog_path):
    old = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    writable = sqlite3.connect(catalog_path)
    writable.execute(
        "UPDATE meta SET value = ? WHERE key = 'build.finished_at'", (old,)
    )
    writable.commit()
    writable.close()

    result = invoke("find", "--db", str(catalog_path), "--format", "json")
    assert result.exit_code == 0, result.output
    assert rows_of(result)


def test_sql_is_read_only(catalog_path):
    result = invoke("sql", "DELETE FROM machine", "--db", str(catalog_path))
    assert result.exit_code != 0


def test_dump_writes_jsonl(catalog_path, tmp_path):
    out = tmp_path / "dump"
    result = invoke("dump", "--db", str(catalog_path), "--out", str(out))
    assert result.exit_code == 0, result.output
    assert (out / "machines.jsonl").is_file()
    assert (out / "devices.jsonl").is_file()


def test_json_envelope_reports_catalog_age(catalog_path):
    result = invoke("find", "--db", str(catalog_path), "--format", "json")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["count"] == len(payload["rows"]) == 4
    assert payload["as_of"] == payload["catalog_built_at"]
    assert payload["age_days"] is not None
    assert payload["age_days"] < 1


def test_jsonl_starts_with_a_meta_record(catalog_path):
    result = invoke(
        "find", "--db", str(catalog_path), "--format", "jsonl", "--limit", "2"
    )
    assert result.exit_code == 0, result.output
    lines = [json.loads(line) for line in result.output.splitlines()]
    assert lines[0]["kind"] == "meta"
    assert lines[0]["count"] == 2
    assert lines[0]["catalog_built_at"] == lines[0]["as_of"]
    assert all("canonical_id" in line for line in lines[1:])


def test_show_wraps_the_machine_in_an_envelope(catalog_path):
    result = invoke(
        "show", "202410-35902", "--db", str(catalog_path), "--format", "json"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["machine"]["canonical_id"] == "202410-35902"
    assert payload["catalog_built_at"]
    assert payload["age_days"] is not None


def test_dump_meta_has_no_age(catalog_path, tmp_path):
    out = tmp_path / "dump"
    result = invoke("dump", "--db", str(catalog_path), "--out", str(out))
    assert result.exit_code == 0, result.output
    text = (out / "meta.jsonl").read_text()
    meta = json.loads(text)
    assert meta["kind"] == "meta"
    assert meta["machines"] == 4
    assert meta["schema_version"] == 7
    assert "age_days" not in meta


def test_show_defaults_to_a_text_summary(catalog_path):
    result = invoke("show", "202410-35902", "--db", str(catalog_path))
    assert result.exit_code == 0, result.output
    assert "202410-35902  devastator" in result.output
    assert "Dell PowerEdge R760" in result.output
    assert "128 GiB" in result.output
    assert '"devices"' not in result.output


def test_show_groups_peripherals_by_model(catalog_path):
    result = invoke("show", "202410-35902", "--db", str(catalog_path))
    assert result.exit_code == 0, result.output
    # Two ConnectX-7 rows, four rotational disks: one line each.
    assert "2x Mellanox ConnectX-7" in result.output
    assert "4x Seagate Exos X16 (rotational" in result.output
    assert "2x NVIDIA A100" in result.output
    assert "2x Samsung PM9A3 (nvme" in result.output
    # A USB stick is not a NIC or a disk.
    assert "1x SanDisk Ultra (usb)" in result.output


def test_show_rejects_unknown_formats(catalog_path):
    result = invoke(
        "show", "202410-35902", "--db", str(catalog_path), "--format", "csv"
    )
    assert result.exit_code != 0


def test_find_still_accepts_the_old_table_name(catalog_path):
    result = invoke("find", "--db", str(catalog_path), "--format", "table")
    assert result.exit_code == 0, result.output
    assert "machine" in result.output


def test_show_accepts_a_machine_name(catalog_path):
    by_name = invoke("show", "devastator", "--db", str(catalog_path))
    by_id = invoke("show", "202410-35902", "--db", str(catalog_path))
    assert by_name.exit_code == 0, by_name.output
    assert by_name.output == by_id.output


def test_show_explains_an_ambiguous_name(catalog_path):
    writable = sqlite3.connect(catalog_path)
    writable.execute(
        "UPDATE machine SET device_id = 'devastator' "
        "WHERE canonical_id = '202310-00001'"
    )
    writable.commit()
    writable.close()

    result = invoke("show", "devastator", "--db", str(catalog_path))
    assert result.exit_code != 0
    assert "matches 2 machines" in result.output
    assert "202410-35902" in result.output
    assert "202310-00001" in result.output
