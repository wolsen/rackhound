"""The installed, read-only command line interface."""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import typer

from rackhound import __version__, db
from rackhound.config import ConfigError, Settings
from rackhound.dump import dump_all
from rackhound.provenance import provenance
from rackhound.queries import (
    FindSpec,
    MachineMatch,
    counts,
    resolve_machine,
    run_find,
    show_machine,
)
from rackhound.render import render_machine
from rackhound.units import SizeError, format_bytes, parse_bytes

app = typer.Typer(
    add_completion=False,
    help="Offline catalog of datacenter machines.",
    no_args_is_help=True,
)

OUTPUTS = ("text", "json", "jsonl", "csv")


def _settings(database: Path | None) -> Settings:
    settings = Settings()
    if database is not None:
        settings.db_path = database
    return settings


def _open(database: Path | None) -> tuple[sqlite3.Connection, Settings]:
    settings = _settings(database)
    connection = db.connect_catalog(settings.database)
    return connection, settings


def _fail(message: str) -> None:
    typer.echo(f"rackhound: {message}", err=True)
    raise typer.Exit(code=1)


def _memory_bytes(value: str | None) -> int | None:
    """Bare numbers on the command line mean GiB; units are explicit otherwise."""

    if not value:
        return None
    text = value.strip()
    return parse_bytes(f"{text}GiB" if text.isdigit() else text)


_NIC_PAIR = re.compile(r"^(\d+)[xX](\d+)$")


def _nic_args(
    values: list[str],
) -> tuple[int | None, int | None, tuple[tuple[str, int], ...]]:
    """Parse NIC arguments: cards, CARDSxPORTS, or model[=cards]."""

    cards: int | None = None
    ports: int | None = None
    patterns: list[tuple[str, int]] = []
    for value in values:
        text = value.strip()
        if not text:
            continue
        pair = _NIC_PAIR.match(text)
        if pair:
            cards = max(cards or 0, int(pair.group(1)))
            ports = max(ports or 0, int(pair.group(2)))
            continue
        if text.isdigit():
            cards = max(cards or 0, int(text))
            continue
        name, separator, number = text.rpartition("=")
        if separator:
            if not name.strip() or not number.isdigit() or int(number) < 1:
                raise typer.BadParameter(
                    f"{value!r}: use MODEL=CARDS, for example connectx6=2"
                )
            patterns.append((name.strip(), int(number)))
        else:
            patterns.append((text, 1))
    return cards, ports, tuple(patterns)


def _count_and_patterns(
    values: list[str],
) -> tuple[int | None, tuple[tuple[str, int], ...]]:
    """A numeric argument is a class count; ``model=N`` adds a per-model floor.

    Bare text requires at least one match. Repeated arguments are ANDed, so
    ``--nic 4 --nic connectx6=2`` means four wired NICs, two of them ConnectX-6.
    """

    count: int | None = None
    patterns: list[tuple[str, int]] = []
    for value in values:
        text = value.strip()
        if not text:
            continue
        if text.isdigit():
            count = max(count or 0, int(text))
            continue
        name, separator, number = text.rpartition("=")
        if separator:
            if not name.strip() or not number.isdigit() or int(number) < 1:
                raise typer.BadParameter(
                    f"{value!r}: use MODEL=MIN, for example connectx6=2"
                )
            patterns.append((name.strip(), int(number)))
        else:
            patterns.append((text, 1))
    return count, tuple(patterns)


def _rows_as_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _meta_line(meta: dict[str, Any], count: int) -> dict[str, Any]:
    return {
        "kind": "meta",
        "as_of": meta["catalog_built_at"],
        "catalog_built_at": meta["catalog_built_at"],
        "age_days": meta["age_days"],
        "count": count,
    }


def _render(
    rows: list[sqlite3.Row],
    output_format: str,
    meta: dict[str, Any] | None = None,
) -> None:
    records = _rows_as_dicts(rows)
    if output_format == "json":
        payload = {
            "as_of": meta["catalog_built_at"] if meta else None,
            "catalog_built_at": meta["catalog_built_at"] if meta else None,
            "age_days": meta["age_days"] if meta else None,
            "count": len(records),
            "rows": records,
        }
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        return
    if output_format == "jsonl":
        if meta is not None:
            typer.echo(json.dumps(_meta_line(meta, len(records)), ensure_ascii=False))
        for record in records:
            typer.echo(json.dumps(record, ensure_ascii=False, default=str))
        return
    if output_format == "csv":
        if not records:
            return
        writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
        return

    if not records:
        typer.echo("no matching machines")
        return
    columns = [
        ("canonical_id", "machine", 15),
        ("device_id", "name", 16),
        ("make", "make", 12),
        ("model", "model", 24),
        ("arch", "arch", 7),
        ("cpu_threads", "thr", 4),
        ("memory", "memory", 10),
        ("location", "location", 20),
        ("nvme", "nvme", 4),
        ("rotational", "hdd", 3),
        ("gpu", "gpu", 3),
        ("nic", "nic", 3),
    ]
    present = [column for column in columns if column[0] in records[0]]
    header = "  ".join(name.ljust(width) for _, name, width in present)
    typer.echo(header)
    typer.echo("  ".join("-" * width for _, _, width in present))
    for record in records:
        cells = []
        for key, _name, width in present:
            value = record.get(key)
            if key == "memory":
                text = format_bytes(value)
            elif key == "location":
                text = value or "-"
            else:
                text = "" if value is None else str(value)
            cells.append(text[:width].ljust(width))
        typer.echo("  ".join(cells))


@app.command()
def version() -> None:
    """Print the version."""

    typer.echo(f"rackhound {__version__}")


@app.command()
def find(
    category: list[str] = typer.Option(
        [], "--category", "-c", help="server, laptop, ..."
    ),
    arch: list[str] = typer.Option([], "--arch", "-a", help="amd64, arm64, ..."),
    cpu: int | None = typer.Option(
        None, "--cpu", help="at least this many CPU threads (alias of --threads)"
    ),
    threads: int | None = typer.Option(None, "--threads", help="at least this many"),
    cores: int | None = typer.Option(None, "--cores", help="at least this many"),
    memory: str | None = typer.Option(
        None,
        "--memory",
        help="at least this much: 64GiB, 512G, or a bare number of GiB",
    ),
    make: str | None = typer.Option(None, "--make"),
    model: str | None = typer.Option(None, "--model"),
    datacenter: list[str] = typer.Option([], "--datacenter", "--dc"),
    rack: str | None = typer.Option(
        None, "--rack", help="rack name (from placement data); substring match"
    ),
    location: str | None = typer.Option(None, "--location", help="substring match"),
    media: list[str] = typer.Option([], "--media", help="nvme, ssd, rotational"),
    nvme: list[str] = typer.Option(
        [], "--nvme", help="count or model pattern: '2' or 'pm9a3'"
    ),
    rotational: list[str] = typer.Option(
        [], "--rotational", help="count or model pattern"
    ),
    gpu: list[str] = typer.Option(
        [], "--gpu", help="count or model pattern: '1' or 'a100'"
    ),
    nic: list[str] = typer.Option(
        [],
        "--nic",
        help="cards, CARDSxPORTS, or model: '2', '2x2', 'connectx7'",
    ),
    device: list[str] = typer.Option(
        [], "--device", help="model pattern in any device class"
    ),
    text: str | None = typer.Option(None, "--text", help="full-text search"),
    host: str | None = typer.Option(
        None, "--host", help="match the device ID or label (substring)"
    ),
    link_kind: str | None = typer.Option(None, "--link-kind"),
    limit: int = typer.Option(50, "--limit", "-n"),
    order: str = typer.Option(
        "memory", "--order", help="memory, threads, id, location"
    ),
    sql_query: str | None = typer.Option(
        None, "--sql", help="read-only SQL escape hatch"
    ),
    output_format: str = typer.Option(
        "text", "--format", "-f", help="text, json, jsonl, csv"
    ),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Filter machines in the catalog."""

    if output_format == "table":  # the old name for text
        output_format = "text"
    if output_format not in OUTPUTS:
        _fail(f"unknown format {output_format!r}; use {', '.join(OUTPUTS)}")
    try:
        memory_bytes = _memory_bytes(memory)
    except SizeError as exc:
        _fail(str(exc))
        return  # pragma: no cover - _fail exits

    connection, _ = _open(database)
    try:
        nvme_count, nvme_models = _count_and_patterns(nvme)
        rotational_count, rotational_models = _count_and_patterns(rotational)
        gpu_count, gpu_models = _count_and_patterns(gpu)
        nic_count, nic_ports, nic_models = _nic_args(nic)
        thread_floor = max(
            (value for value in (cpu, threads) if value is not None), default=None
        )

        spec = FindSpec(
            category=tuple(category),
            arch=tuple(arch),
            threads_gte=thread_floor,
            cores_gte=cores,
            memory_gte=memory_bytes,
            make=make,
            model=model,
            datacenter=tuple(datacenter),
            rack=rack,
            location=location,
            media=tuple(media),
            nvme_gte=nvme_count,
            rotational_gte=rotational_count,
            gpu=gpu_count,
            nic=nic_count,
            nic_ports=nic_ports,
            nvme_models=nvme_models,
            rotational_models=rotational_models,
            gpu_models=gpu_models,
            nic_models=nic_models,
            device_models=tuple(value for value in device if value.strip()),
            text=text,
            host=host,
            link_kind=link_kind,
            limit=limit,
            order=order,
            sql=sql_query,
        )
        rows = run_find(connection, spec)
        meta = provenance(connection)
    except sqlite3.Error as exc:
        _fail(f"query failed: {exc}")
        return  # pragma: no cover
    finally:
        connection.close()
    _render(rows, output_format, meta)


def _ambiguous(identifier: str, candidates: tuple[MachineMatch, ...]) -> str:
    lines = [
        f"  {match.canonical_id}  {match.device_id or match.label or ''}".rstrip()
        for match in candidates
    ]
    return f"{identifier!r} matches {len(candidates)} machines:\n" + "\n".join(lines)


@app.command()
def show(
    identifier: str = typer.Argument(..., help="canonical ID or machine name"),
    output_format: str = typer.Option(
        "text", "--format", "-f", help="text, json, jsonl"
    ),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Show one machine, by canonical ID or name."""

    connection, _ = _open(database)
    try:
        match, candidates = resolve_machine(connection, identifier)
        if match is None:
            if candidates:
                _fail(_ambiguous(identifier, candidates))
            _fail(f"no machine {identifier!r} in the catalog")
            return  # pragma: no cover
        record = show_machine(connection, match.canonical_id)
        meta = provenance(connection)
    finally:
        connection.close()

    if record is None:
        _fail(f"no machine {identifier!r} in the catalog")
        return  # pragma: no cover

    if output_format not in ("text", "json", "jsonl"):
        _fail(f"unknown format {output_format!r}; use text, json, jsonl")
    if output_format == "text":
        typer.echo(render_machine(record))
        return
    if output_format == "jsonl":
        typer.echo(json.dumps(_meta_line(meta, 1), ensure_ascii=False))
        typer.echo(json.dumps(record, ensure_ascii=False, default=str))
    else:
        payload = {
            "as_of": meta["catalog_built_at"],
            "catalog_built_at": meta["catalog_built_at"],
            "age_days": meta["age_days"],
            "machine": record,
        }
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


@app.command()
def status(
    as_json: bool = typer.Option(False, "--json"),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Report catalog age, build metadata, counts and data issues."""

    connection, settings = _open(database)
    try:
        inventory = counts(connection)
        catalog = provenance(connection)
        age = catalog["age_days"]
        meta = {
            row["key"]: row["value"]
            for row in connection.execute("SELECT key, value FROM meta")
        }
        issues = [
            dict(row)
            for row in connection.execute(
                "SELECT kind, count(*) AS count FROM data_issue "
                "GROUP BY kind ORDER BY count DESC"
            )
        ]
        report: dict[str, Any] = {
            "catalog": str(settings.database),
            "version": __version__,
            "age_days": age,
            "build": {
                "profile": meta.get("build.profile"),
                "finished_at": meta.get("build.finished_at"),
                "filters": meta.get("build.filters"),
                "raw_records": meta.get("build.raw_records"),
            },
            "counts": inventory,
            "data_issues": issues,
            "snap": {
                "revision": os.environ.get("SNAP_REVISION"),
                "channel": os.environ.get("SNAP_CHANNEL"),
            },
        }
    finally:
        connection.close()

    if as_json:
        typer.echo(json.dumps(report, indent=2, ensure_ascii=False))
        return

    typer.echo(f"catalog   : {report['catalog']}")
    typer.echo(f"version   : {report['version']}")
    if age is not None:
        typer.echo(f"age       : {age:.1f} days")
    else:
        typer.echo("age       : unknown")
    typer.echo(f"profile   : {report['build']['profile']}")
    typer.echo(f"built     : {report['build']['finished_at']}")
    if report["snap"]["revision"]:
        typer.echo(
            f"snap      : revision {report['snap']['revision']}"
            f" ({report['snap']['channel'] or 'unknown channel'})"
        )
    typer.echo("counts    : " + ", ".join(f"{k}={v}" for k, v in inventory.items()))
    if issues:
        typer.echo("issues    :")
        for issue in issues:
            typer.echo(f"  {issue['kind']}: {issue['count']}")


@app.command()
def dump(
    out: Path | None = typer.Option(None, "--out", help="directory for the JSONL tree"),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Write a stably ordered JSONL dump for grep, jq and git diff."""

    connection, settings = _open(database)
    target = out or (settings.cache_dir / "dump")
    try:
        written = dump_all(connection, target)
    finally:
        connection.close()

    typer.echo(f"dumped to {target}")
    for name, count in written.items():
        typer.echo(f"  {name}: {count}")


@app.command(name="sql")
def sql_query(
    query: str = typer.Argument(..., help="read-only SQL"),
    output_format: str = typer.Option("table", "--format", "-f"),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Run one read-only query against the catalog."""

    connection, _ = _open(database)
    try:
        rows = connection.execute(query).fetchall()
        meta = provenance(connection)
    except sqlite3.Error as exc:
        _fail(f"query failed: {exc}")
        return  # pragma: no cover
    finally:
        connection.close()
    _render(rows, output_format, meta)


mcp_app = typer.Typer(
    add_completion=False,
    help="Serve the catalog over the Model Context Protocol.",
    no_args_is_help=True,
)
app.add_typer(mcp_app, name="mcp")


@mcp_app.command("serve")
def mcp_serve(
    transport: str = typer.Option(
        "stdio", "--transport", help="stdio (a local client) or http (a service)"
    ),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8010, "--port"),
    database: Path | None = typer.Option(None, "--db"),
    sql: bool | None = typer.Option(
        None,
        "--sql/--no-sql",
        help="enable the SQL escape hatch (default: on for http, off for stdio)",
    ),
) -> None:
    """Serve the catalog read-only over MCP."""

    try:
        from rackhound.mcp.config import McpSettings
        from rackhound.mcp.server import serve
    except ImportError:
        _fail(
            "the MCP server is a separate install: "
            "`uv tool install rackhound-mcp`, or `uv sync --extra dev` "
            "in a checkout"
        )
        return  # pragma: no cover
    if transport not in ("stdio", "http"):
        _fail(f"unknown transport {transport!r}; use stdio or http")
    settings = McpSettings(transport=transport, host=host, port=port, sql=sql)  # type: ignore[arg-type]
    if database is not None:
        settings.db_path = database
    try:
        serve(settings)
    except ConfigError as exc:
        _fail(str(exc))


@app.command()
def browse(
    port: int = typer.Option(8001, "--port"),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Serve the catalog read-only with Datasette, when installed."""

    executable = shutil.which("datasette")
    if executable is None:
        _fail("datasette is not installed; install it with `uv tool install datasette`")
        return  # pragma: no cover
    settings = _settings(database)
    if not settings.database.is_file():
        _fail(f"no catalog at {settings.database}")
        return  # pragma: no cover
    command = [
        executable,
        str(settings.database),
        "--immutable",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    typer.echo(f"serving {settings.database} on http://127.0.0.1:{port}/")
    subprocess.run(command, check=False)


def main() -> None:
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
