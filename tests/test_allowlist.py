"""A parameter the endpoint would ignore must fail before the request."""

from __future__ import annotations

import pytest

from rackhound.sources import allowlist


def test_accepts_supported_parameters():
    allowlist.validate(
        allowlist.VIEW,
        ["category", "memory_gte", "cpu_thread_count_gte", "arch_name__in"],
    )
    allowlist.validate(allowlist.MACHINES, ["canonical_id__in", "location__name"])
    allowlist.validate(allowlist.LABRESOURCES, ["canonical_ids"])


def test_pagination_is_always_allowed():
    allowlist.validate(allowlist.MACHINES, ["limit", "offset", "pagination"])


def test_category_on_machines_points_at_the_view():
    with pytest.raises(allowlist.ParamError) as error:
        allowlist.validate(allowlist.MACHINES, ["category"])
    message = str(error.value)
    assert "not honoured" in message
    assert "physicalmachinesview" in message


def test_memory_on_reports_is_refused():
    with pytest.raises(allowlist.ParamError):
        allowlist.validate(allowlist.REPORTS, ["memory_gte"])


def test_unknown_parameter_is_refused():
    with pytest.raises(allowlist.ParamError):
        allowlist.validate(allowlist.VIEW, ["nvme_gte"])
