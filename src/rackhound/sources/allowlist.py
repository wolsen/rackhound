"""Per-endpoint parameter allow-lists.

The C3 OpenAPI document attaches every advanced-search parameter to whichever
view it decorates, whether or not that view can honour it. A parameter that a
view ignores produces a 200 and a wrong answer, so the client validates before
the request and names the endpoint that can express the filter (ADR-0003).
"""

from __future__ import annotations

from collections.abc import Iterable

VIEW = "physicalmachinesview"
MACHINES = "machines"
REPORTS = "machinereports"
LABRESOURCES = "linked-labresources"
RELATIONS = "relations"
PORTS = "ports"

# C3 spells these parameters with a British "re". They are the server's
# names, not ours, so they stay exactly as the API expects.

# Parameters the client itself adds to every list request.
PAGINATION = frozenset({"pagination", "limit", "offset", "page", "ordering"})

# Only what this client actually sends, verified by probe.
SUPPORTED: dict[str, frozenset[str]] = {
    VIEW: frozenset(
        {
            "category",
            "category__in",
            "arch",
            "arch__in",
            "arch_name__in",
            "arch_name__iexact",
            "canonical_id",
            "canonical_id__in",
            "cpu_thread_count_gte",
            "cpu_thread_count_lte",
            "memory_gte",
            "memory_lte",
            "make",
            "make__iexact",
            "model",
            "model__iexact",
            "cert_level",
            "cert_status",
            "enablement_status",
            "cpu_model",
            "completed__year",
        }
    ),
    MACHINES: frozenset(
        {
            "canonical_id",
            "canonical_id__in",
            "canonical_id__iexact",
            "canonical_id__icontains",
            "location__name",
            "location__name__in",
            "location__name__icontains",
            "labresource__datacentre__name",
            "labresource__datacentre__name__in",
            "arch__name",
            "arch__name__in",
            "parent__canonical_id",
            "parent__canonical_id__in",
        }
    ),
    REPORTS: frozenset(
        {
            "physical_machine__canonical_id",
            "physical_machine__canonical_id__in",
            "physical_machine__canonical_id__icontains",
            "canonical_id",
            "location",
        }
    ),
    LABRESOURCES: frozenset(
        {
            "canonical_ids",
            "datacentre__name",
            "datacentre__name__in",
            "datacentre__name__iexact",
            "datacentre__name__icontains",
        }
    ),
    RELATIONS: frozenset({"canonical_id"}),
    PORTS: frozenset({"canonical_id"}),
}

# A parameter that exists elsewhere, with the endpoint that honours it. These
# are the documented-but-ignored cases that motivated this ADR.
ELSEWHERE: dict[tuple[str, str], str] = {
    (MACHINES, "category"): VIEW,
    (MACHINES, "category__in"): VIEW,
    (MACHINES, "memory_gte"): VIEW,
    (MACHINES, "memory_lte"): VIEW,
    (MACHINES, "cpu_thread_count_gte"): VIEW,
    (MACHINES, "cpu_thread_count_lte"): VIEW,
    (MACHINES, "make"): VIEW,
    (MACHINES, "model"): VIEW,
    (REPORTS, "category"): VIEW,
    (REPORTS, "make"): VIEW,
    (REPORTS, "model"): VIEW,
    (REPORTS, "vendor"): VIEW,
    (REPORTS, "status"): VIEW,
    (REPORTS, "level"): VIEW,
    (REPORTS, "memory_gte"): VIEW,
    (REPORTS, "cpu_thread_count_gte"): VIEW,
}


class ParamError(ValueError):
    """A filter would be silently ignored by the endpoint."""


def validate(endpoint: str, params: Iterable[str]) -> None:
    """Raise :class:`ParamError` if *endpoint* cannot honour a parameter."""

    supported = SUPPORTED.get(endpoint)
    if supported is None:  # pragma: no cover - programmer error
        raise ParamError(f"unknown endpoint {endpoint!r}")

    problems: list[str] = []
    for name in params:
        if name in PAGINATION or name in supported:
            continue
        elsewhere = ELSEWHERE.get((endpoint, name))
        if elsewhere:
            problems.append(
                f"{name!r} is not honoured by /{endpoint}/; use /{elsewhere}/"
            )
        else:
            problems.append(
                f"{name!r} is not in the verified allow-list for /{endpoint}/"
            )
    if problems:
        raise ParamError("; ".join(problems))
