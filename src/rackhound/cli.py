"""The installed, read-only command line interface."""

from __future__ import annotations

import csv
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import typer

from rackhound import __version__, db
from rackhound.config import Settings
from rackhound.dump import dump_all
from rackhound.queries import (
    FindSpec,
    StaleCatalog,
    catalog_age_days,
    counts,
    ensure_fresh,
    run_find,
    show_machine,
)
from rackhound.units import SizeError, format_bytes, parse_bytes

app = typer.Typer(
    add_completion=False,
    help="Offline catalog of datacentre machines.",
    no_args_is_help=True,
)

OUTPUTS = ("table", "json", "jsonl", "csv")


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


def _render(rows: list[sqlite3.Row], output_format: str) -> None:
    records = _rows_as_dicts(rows)
    if output_format == "json":
        typer.echo(json.dumps(records, indent=2, ensure_ascii=False, default=str))
        return
    if output_format == "jsonl":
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
    datacentre: list[str] = typer.Option([], "--datacentre", "--dc"),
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
        "table", "--format", "-f", help="table, json, jsonl, csv"
    ),
    database: Path | None = typer.Option(None, "--db"),
    allow_stale: bool = typer.Option(False, "--allow-stale"),
) -> None:
    """Filter machines in the catalog."""

    if output_format not in OUTPUTS:
        _fail(f"unknown format {output_format!r}; use {', '.join(OUTPUTS)}")
    try:
        memory_bytes = _memory_bytes(memory)
    except SizeError as exc:
        _fail(str(exc))
        return  # pragma: no cover - _fail exits

    connection, settings = _open(database)
    try:
        ensure_fresh(
            connection,
            days=settings.stale_after_days,
            allow_stale=allow_stale,
        )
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
            datacentre=tuple(datacentre),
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
    except StaleCatalog as exc:
        _fail(str(exc))
        return  # pragma: no cover
    except sqlite3.Error as exc:
        _fail(f"query failed: {exc}")
        return  # pragma: no cover
    finally:
        connection.close()
    _render(rows, output_format)


@app.command()
def show(
    canonical_id: str = typer.Argument(..., help="machine canonical ID"),
    output_format: str = typer.Option("json", "--format", "-f", help="json, jsonl"),
    database: Path | None = typer.Option(None, "--db"),
    allow_stale: bool = typer.Option(False, "--allow-stale"),
) -> None:
    """Show everything known about one machine."""

    connection, settings = _open(database)
    try:
        ensure_fresh(
            connection, days=settings.stale_after_days, allow_stale=allow_stale
        )
        record = show_machine(connection, canonical_id)
    except StaleCatalog as exc:
        _fail(str(exc))
        return  # pragma: no cover
    finally:
        connection.close()

    if record is None:
        _fail(f"no machine {canonical_id!r} in the catalog")
        return  # pragma: no cover

    if output_format == "jsonl":
        typer.echo(json.dumps(record, ensure_ascii=False, default=str))
    else:
        typer.echo(json.dumps(record, indent=2, ensure_ascii=False, default=str))


@app.command()
def status(
    as_json: bool = typer.Option(False, "--json"),
    database: Path | None = typer.Option(None, "--db"),
) -> None:
    """Report catalog age, build metadata, counts and data issues."""

    connection, settings = _open(database)
    try:
        inventory = counts(connection)
        age = catalog_age_days(connection)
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
            "age_days": round(age, 2) if age is not None else None,
            "stale_after_days": settings.stale_after_days,
            "build": {
                "profile": meta.get("build.profile"),
                "finished_at": meta.get("build.finished_at"),
                "filters": meta.get("build.filters"),
                "raw_records": meta.get("build.raw_records"),
            },
            "counts": inventory,
            "data_issues": issues,
        }
    finally:
        connection.close()

    if as_json:
        typer.echo(json.dumps(report, indent=2, ensure_ascii=False))
        return

    typer.echo(f"catalog   : {report['catalog']}")
    typer.echo(f"version   : {report['version']}")
    if age is not None:
        typer.echo(
            f"age       : {age:.1f} days (refuses to answer after "
            f"{settings.stale_after_days})"
        )
    else:
        typer.echo("age       : unknown")
    typer.echo(f"profile   : {report['build']['profile']}")
    typer.echo(f"built     : {report['build']['finished_at']}")
    typer.echo("counts    : " + ", ".join(f"{k}={v}" for k, v in inventory.items()))
    if issues:
        typer.echo("issues    :")
        for issue in issues:
            typer.echo(f"  {issue['kind']}: {issue['count']}")


@app.command()
def dump(
    out: Path | None = typer.Option(None, "--out", help="directory for the JSONL tree"),
    database: Path | None = typer.Option(None, "--db"),
    allow_stale: bool = typer.Option(False, "--allow-stale"),
) -> None:
    """Write a stably ordered JSONL dump for grep, jq and git diff."""

    connection, settings = _open(database)
    target = out or (settings.cache_dir / "dump")
    try:
        ensure_fresh(
            connection, days=settings.stale_after_days, allow_stale=allow_stale
        )
        written = dump_all(connection, target)
    except StaleCatalog as exc:
        _fail(str(exc))
        return  # pragma: no cover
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
    allow_stale: bool = typer.Option(False, "--allow-stale"),
) -> None:
    """Run one read-only query against the catalog."""

    connection, settings = _open(database)
    try:
        ensure_fresh(
            connection, days=settings.stale_after_days, allow_stale=allow_stale
        )
        rows = connection.execute(query).fetchall()
    except StaleCatalog as exc:
        _fail(str(exc))
        return  # pragma: no cover
    except sqlite3.Error as exc:
        _fail(f"query failed: {exc}")
        return  # pragma: no cover
    finally:
        connection.close()
    _render(rows, output_format)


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
