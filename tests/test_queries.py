"""Structured filters build correct SQL over the fixture catalog."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from rackhound.queries import (
    FindSpec,
    StaleCatalog,
    catalog_age_days,
    ensure_fresh,
    run_find,
    show_machine,
)


def ids(rows) -> set[str]:
    return {row["canonical_id"] for row in rows}


def test_threads_and_memory(catalog: sqlite3.Connection):
    rows = run_find(catalog, FindSpec(threads_gte=32, memory_gte=64 * 1024**3))
    assert ids(rows) == {"202410-35902", "202310-00001"}


def test_arch_alias_matches_both_spellings(catalog: sqlite3.Connection):
    rows = run_find(catalog, FindSpec(arch=("x86_64",)))
    assert ids(rows) == {"202410-35902", "202310-00001", "202001-99999"}


def test_arch_arm(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(arch=("arm64",)))) == {"202310-00002"}


def test_media_nvme(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(media=("nvme",)))) == {"202410-35902"}


def test_media_ssd_is_not_nvme(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(media=("ssd",)))) == {"202310-00002"}


def test_usb_is_not_storage(catalog: sqlite3.Connection):
    rows = run_find(catalog, FindSpec(category=("server",)))
    for row in rows:
        if row["canonical_id"] == "202410-35902":
            assert row["nvme"] == 2
            assert row["ssd"] == 0


def test_nvme_count_threshold(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(nvme_gte=2))) == {"202410-35902"}
    assert run_find(catalog, FindSpec(nvme_gte=3)) == []


def test_gpu_count_excludes_display_controllers(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(gpu=2))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(gpu=3))) == set()


def test_nic_count_excludes_wireless(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(nic=1))) == {
        "202410-35902",
        "202310-00001",
    }
    assert ids(run_find(catalog, FindSpec(nic=3))) == {"202410-35902"}


def test_nic_model_requirements_are_anded(catalog: sqlite3.Connection):
    spec = FindSpec(nic_models=("connectx7", "bluefield2"))
    assert ids(run_find(catalog, spec)) == {"202410-35902"}

    single = run_find(catalog, FindSpec(nic_models=("connectx-7",)))
    assert ids(single) == {"202410-35902", "202310-00001"}


def test_model_minimum_within_a_class_count(catalog: sqlite3.Connection):
    # Four wired NICs in total, at least two of them ConnectX-6.
    spec = FindSpec(nic=4, nic_models=(("connectx6", 2),))
    assert ids(run_find(catalog, spec)) == {"202410-35902"}

    # A floor that the machine cannot meet.
    too_many = FindSpec(nic=4, nic_models=(("connectx6", 3),))
    assert run_find(catalog, too_many) == []

    # The second machine has one ConnectX-6, not two.
    two_of_two = FindSpec(nic=2, nic_models=(("connectx6", 2),))
    assert ids(run_find(catalog, two_of_two)) == {"202410-35902"}


def test_gpu_and_storage_model_patterns(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(gpu_models=("a100",)))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(nvme_models=("pm9a3",)))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(device_models=("bluefield2",)))) == {
        "202410-35902"
    }
    assert run_find(catalog, FindSpec(device_models=("astra",))) == []


def test_datacentre(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(datacentre=("TOR3",)))) == {"202410-35902"}


def test_provisioning_port_filter(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(provisioning=True))) == {"202410-35902"}


def test_reachability_is_a_scan_fact(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(reaches=("internet",)))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(reaches=("internet", "cluster-peers")))) == {
        "202410-35902"
    }
    assert run_find(catalog, FindSpec(reaches=("internet", "gpu-fabric"))) == []


def test_rack_and_location_filters(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(rack="R12"))) == {"202410-35902"}
    assert run_find(catalog, FindSpec(rack="R99")) == []
    assert ids(run_find(catalog, FindSpec(location="F03"))) == {"202410-35902"}


def test_text_search(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(text="PM9A3"))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(text="Dell"))) == {
        "202410-35902",
        "202001-99999",
    }


def test_unknown_memory_does_not_match(catalog: sqlite3.Connection):
    rows = run_find(catalog, FindSpec(memory_gte=1))
    assert "202310-00002" not in ids(rows)


def test_host_filter_matches_device_id(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(host="devast"))) == {"202410-35902"}
    assert ids(run_find(catalog, FindSpec(host="dl380"))) == {"202310-00001"}
    assert ids(run_find(catalog, FindSpec(text="devastator"))) == {"202410-35902"}


def test_link_kind(catalog: sqlite3.Connection):
    assert ids(run_find(catalog, FindSpec(link_kind="hosts"))) == {"202410-35902"}


def test_order_and_limit(catalog: sqlite3.Connection):
    rows = run_find(catalog, FindSpec(limit=2))
    assert [row["canonical_id"] for row in rows] == [
        "202410-35902",
        "202310-00001",
    ]


def test_sql_escape_hatch(catalog: sqlite3.Connection):
    rows = run_find(
        catalog, FindSpec(sql="SELECT canonical_id FROM machine ORDER BY canonical_id")
    )
    assert next(row["canonical_id"] for row in rows) == "202001-99999"


def test_show_machine(catalog: sqlite3.Connection):
    record = show_machine(catalog, "202410-35902")
    assert record is not None
    assert record["memory_total_bytes"] == 137438953472
    assert record["location_path"] == "TOR3 / R12"
    assert len(record["devices"]) == 8
    assert record["links"][0]["related_machine_id"] == "202310-00001"


def test_staleness_guard(catalog: sqlite3.Connection, catalog_path):
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    writable = sqlite3.connect(catalog_path)
    writable.execute(
        "UPDATE meta SET value = ? WHERE key = 'build.finished_at'", (old,)
    )
    writable.commit()
    writable.close()
    assert catalog_age_days(catalog) > 29
    with pytest.raises(StaleCatalog):
        ensure_fresh(catalog, days=7, allow_stale=False)
    ensure_fresh(catalog, days=7, allow_stale=True)
