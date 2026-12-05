"""What may leave the catalog (ADR-0015).

The catalog holds serial numbers and lab layout. The dump, machine results and
the MCP server all read the same rows, so the redaction rule lives in one place
rather than in each surface.
"""

from __future__ import annotations

from typing import Any

# Serial numbers identify a physical machine and are not needed to pick one.
SECRET_FIELDS = frozenset({"serial"})


def scrub(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key not in SECRET_FIELDS}


def scrub_machine(machine: dict[str, Any]) -> dict[str, Any]:
    """Redact a machine detail record and every list nested inside it."""

    result = scrub(machine)
    for key, value in result.items():
        if isinstance(value, list):
            result[key] = [
                scrub(item) if isinstance(item, dict) else item for item in value
            ]
    return result
