"""Human-readable output for the text format.

`show` is for a person deciding whether a machine is the one they want, so it
summarises peripherals by model instead of printing every instance.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from rackhound.units import format_bytes

_SECTIONS = ("network", "wireless", "storage", "gpu", "other")

_MAX_OTHER = 6


def _classify(device: dict[str, Any]) -> str:
    category = device.get("category") or ""
    subsystem = device.get("subsystem") or ""
    if category == "network":
        return "wireless" if subsystem == "wireless" else "network"
    if category == "storage":
        return "storage"
    if subsystem == "gpu" and category in ("accelerator", "video"):
        return "gpu"
    return "other"


def _group(devices: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Collapse instances of the same device, keeping storage size distinct."""

    sections: dict[str, dict[tuple, dict[str, Any]]] = {
        name: OrderedDict() for name in _SECTIONS
    }
    for device in devices:
        section = _classify(device)
        key = (
            device.get("vendor") or "",
            device.get("model") or "",
            device.get("media") if section == "storage" else None,
            device.get("size_bytes") if section == "storage" else None,
            device.get("category") if section == "other" else None,
        )
        entry = sections[section].setdefault(
            key,
            {
                "vendor": device.get("vendor") or "",
                "model": device.get("model") or "",
                "media": device.get("media"),
                "size": device.get("size_bytes"),
                "category": device.get("category"),
                "count": 0,
            },
        )
        entry["count"] += int(device.get("count") or 0)
    return {name: list(entries.values()) for name, entries in sections.items()}


def _label(entry: dict[str, Any], section: str) -> str:
    name = " ".join(part for part in (entry["vendor"], entry["model"]) if part)
    name = name or "unknown"
    text = f"{entry['count']}x {name}"
    if section == "storage":
        details = [entry["media"] or "unknown"]
        if entry["size"]:
            details.append(format_bytes(entry["size"]))
        text += f" ({', '.join(details)})"
    elif section == "other" and entry["category"]:
        text += f" ({entry['category']})"
    return text


def _field(label: str, lines: list[str]) -> list[str]:
    if not lines:
        return []
    result = [f"  {label:<10} : {lines[0]}"]
    result.extend(" " * 15 + line for line in lines[1:])
    return result


def _memory(record: dict[str, Any]) -> str | None:
    total = record.get("memory_total_bytes")
    if not total:
        return None
    text = format_bytes(total)
    modules = record.get("memory_modules") or []
    if modules:
        speeds = {
            module.get("speed_mts") for module in modules if module.get("speed_mts")
        }
        detail = f"{len(modules)} DIMM" + ("" if len(modules) == 1 else "s")
        if speeds:
            detail += f", {', '.join(str(speed) for speed in sorted(speeds))} MT/s"
        text += f" ({detail})"
    return text


def _cpu(record: dict[str, Any]) -> str | None:
    model = record.get("cpu_model")
    threads = record.get("cpu_threads")
    cores = record.get("cpu_cores")
    if not model and not threads and not cores:
        return None
    parts = [model] if model else []
    counts = []
    if threads:
        counts.append(f"{threads} threads")
    if cores:
        counts.append(f"{cores} cores")
    if counts:
        parts.append(" / ".join(counts))
    return ", ".join(parts)


def _placement(record: dict[str, Any]) -> str | None:
    if not record.get("placements"):
        return None
    placement = record["placements"][0]
    parts = [
        f"{name} {placement[key]}"
        for key, name in (
            ("rack", "rack"),
            ("frame", "frame"),
            ("shelf", "shelf"),
            ("slot", "unit"),
        )
        if placement.get(key)
    ]
    return ", ".join(parts) or None


def render_machine(record: dict[str, Any]) -> str:
    name = record.get("device_id") or record.get("label")
    header = record.get("canonical_id", "")
    if name and name != header:
        header = f"{header}  {name}"

    lines = [header]
    make_model = " ".join(
        part for part in (record.get("make"), record.get("model")) if part
    )
    fields: list[tuple[str, str | None]] = [
        ("make/model", make_model or None),
        ("category", record.get("category")),
        ("arch", record.get("arch_canonical") or record.get("arch_raw")),
        ("cpu", _cpu(record)),
        ("memory", _memory(record)),
        ("location", record.get("location_path")),
        ("placement", _placement(record)),
    ]
    for label, value in fields:
        if value:
            lines.append(f"  {label:<10} : {value}")

    sections = _group(record.get("devices") or [])
    for section in ("network", "wireless", "storage", "gpu"):
        entries = sections[section]
        if entries:
            labels = [_label(entry, section) for entry in entries]
            labels.sort()
            lines.extend(_field(section, labels))

    other = sections["other"]
    if other:
        labels = sorted(_label(entry, "other") for entry in other)
        if len(labels) > _MAX_OTHER:
            hidden = len(labels) - _MAX_OTHER
            labels = [*labels[:_MAX_OTHER], f"... and {hidden} more"]
        lines.extend(_field("other", labels))

    links = record.get("links") or []
    if links:
        lines.extend(
            _field(
                "links",
                [f"{link['kind']} {link['related_machine_id']}" for link in links],
            )
        )

    return "\n".join(lines)
