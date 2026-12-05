"""Tolerant models for the source API.

Every model ignores unknown fields: the server may add or rename fields, and a
catalog build must not fail because a document is richer than this client
expected. Values that are never persisted (``secure_id``) still exist here so
they can be parsed and immediately dropped (ADR-0015).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class ViewRow(ApiModel):
    """A row from ``/api/v2/physicalmachinesview/``.

    The view emits several rows per machine through its left joins, so callers
    deduplicate by ``canonical_id`` (ADR-0013).
    """

    canonical_id: str
    category: str | None = None
    arch: str | None = None
    make: str | None = None
    model: str | None = None
    cert_level: str | None = None
    cert_status: str | None = None
    enablement_status: str | None = None
    completed: str | None = None
    resource_uri: str | None = None


class MachineRow(ApiModel):
    """A row from ``/api/v2/machines/``."""

    canonical_id: str
    arch_name: str | None = None
    location_name: str | None = None
    is_confidential: bool = False
    status: str | None = None
    ownership: str | None = None
    canonical_label: str | None = None
    serial_number: str | None = None
    device_id: str | None = None
    maas_node_id: str | None = None
    cpu_codename: str | None = None
    # Parsed so it is visible in a snapshot, never written to the catalog.
    secure_id: str | None = Field(default=None, exclude=True)


class LabResourceRow(ApiModel):
    """A row from ``/api/v2/linked-labresources/``."""

    canonical_id: str
    role: str | None = None
    datacenter: Any = Field(default=None, alias="datacentre")
    locations: Any = None
    outlets: Any = None
    ports: Any = None
    ip_address: str | None = None
    bmc_ip: str | None = None


class ReportRow(ApiModel):
    """A row from ``/api/v2/machinereports/``."""

    canonical_id: str | None = None
    submission: int
    memory: dict[str, Any] | None = None
    cpu: dict[str, Any] | None = None
    kernel_version: str | None = None
    devices: Any = None


class RelationRow(ApiModel):
    """A row from ``/api/v2/machines/{canonical_id}/relations/``."""

    machine: Any = None
    related_machine: Any = None
    relation_type: str | None = None


class PortRow(ApiModel):
    """A row from ``/api/v2/machines/{canonical_id}/ports/``."""

    name: str | None = None
    hardware_address: str | None = None
    port_type: str | None = None
    speed: int | None = None
    mode: str | None = None
    use: str | None = None
    ciphersuite: str | None = None


def name_of(value: Any) -> str | None:
    """Extract a display name from a string or a nested serialiser object."""

    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        for key in ("name", "canonical_id", "label", "id"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def canonical_id_of(value: Any) -> str | None:
    """Extract a canonical ID from a relation endpoint value."""

    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        for key in ("canonical_id", "id"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def as_list(value: Any) -> list[Any]:
    """Normalise a field that may be a list, a dict, or absent."""

    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def first_dict(values: Any) -> dict[str, Any]:
    """Return the first mapping in a possibly-nested collection."""

    for item in as_list(values):
        if isinstance(item, dict):
            return item
    return {}
