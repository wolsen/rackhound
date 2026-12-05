# SPDX-License-Identifier: AGPL-3.0-only
"""The operations behind the MCP tools, without a transport."""

from __future__ import annotations

import sqlite3

import pytest

from rackhound.mcp import tools
from rackhound.mcp.caps import Capabilities, use


def test_find_machines_carries_provenance(catalog: sqlite3.Connection):
    result = tools.find_machines(catalog, min_threads=32)
    assert result["catalog_built_at"]
    assert result["age_days"] is not None
    assert result["count"] == 2
    assert {row["canonical_id"] for row in result["machines"]} == {
        "202410-35902",
        "202310-00001",
    }


def test_min_memory_is_gib(catalog: sqlite3.Connection):
    result = tools.find_machines(catalog, min_memory_gib=64)
    assert {row["canonical_id"] for row in result["machines"]} == {
        "202410-35902",
        "202310-00001",
    }


def test_nic_cards_and_ports(catalog: sqlite3.Connection):
    result = tools.find_machines(catalog, nic_cards=2, nic_ports_per_card=2)
    assert [row["canonical_id"] for row in result["machines"]] == ["202410-35902"]


def test_machine_detail_omits_serials(catalog: sqlite3.Connection):
    result = tools.machine_detail(catalog, "202410-35902")
    assert result["found"] is True
    assert result["machine"]["location_path"] == "TOR3 / R12"
    assert all("serial" not in device for device in result["machine"]["devices"])


def test_machine_detail_reports_a_miss(catalog: sqlite3.Connection):
    result = tools.machine_detail(catalog, "nope")
    assert result["found"] is False
    assert result["canonical_id"] == "nope"


def test_catalog_status(catalog: sqlite3.Connection):
    result = tools.catalog_status(catalog)
    assert result["counts"]["machine"] == 4
    assert result["catalog_built_at"]
    assert isinstance(result["data_issues"], list)


def test_locations_have_paths(catalog: sqlite3.Connection):
    result = tools.locations(catalog)
    paths = {node["path"] for node in result["locations"]}
    assert "TOR3 / R12" in paths


def test_device_summary(catalog: sqlite3.Connection):
    result = tools.device_summary(catalog)
    assert result["count"] > 0
    assert all("machine_count" in device for device in result["devices"])


def test_run_sql_needs_capability(catalog: sqlite3.Connection):
    with pytest.raises(PermissionError):
        tools.run_sql(catalog, "SELECT count(*) FROM machine")


def test_run_sql_reads_when_allowed(catalog: sqlite3.Connection):
    with use(Capabilities(name="test", sql=True)):
        result = tools.run_sql(catalog, "SELECT count(*) AS n FROM machine")
    assert result["rows"] == [{"n": 4}]
    assert result["columns"] == ["n"]


def test_run_sql_rejects_writes(catalog: sqlite3.Connection):
    with use(Capabilities(name="test", sql=True)):
        with pytest.raises(ValueError):
            tools.run_sql(catalog, "DELETE FROM machine")
        with pytest.raises(ValueError):
            tools.run_sql(catalog, "SELECT 1; SELECT 2")


def test_machine_detail_accepts_a_name(catalog: sqlite3.Connection):
    result = tools.machine_detail(catalog, "devastator")
    assert result["found"] is True
    assert result["canonical_id"] == "202410-35902"
    assert result["machine"]["canonical_id"] == "202410-35902"
