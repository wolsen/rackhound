# SPDX-License-Identifier: AGPL-3.0-only
"""The MCP server: read-only tools over the catalog (ADR-0030)."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from rackhound import __version__, db
from rackhound.mcp import tools
from rackhound.mcp.caps import Capabilities, use
from rackhound.mcp.config import McpSettings
from rackhound.mcp.http import serve_http

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

INSTRUCTIONS = """\
rackhound answers questions about physical machines in a datacenter from a
local catalog. It does not see live state: nothing here tells you whether a
machine is powered on, cabled, or idle.

Filters are minimums. A bare number for memory is GiB. NIC counts are physical
cards, not PCI functions: nic_cards=2 with nic_ports_per_card=4 means two
four-port cards. Model patterns ignore case and punctuation, so "connectx7"
matches "ConnectX-7".

Before reporting a set of machines, check catalog_status and include its
catalog_built_at and age_days in your answer. The catalog is a snapshot, and
the person reading your answer needs to know how old it is.

Some facts are deliberately incomplete. Storage media is only known when a
local hardware ledger supplied it, so nvme_min may miss machines. Rack
positions come from a placement ledger and are often absent. Hostnames are
best effort: device_id is a Testflinger identifier, sometimes a hostname and
sometimes just the canonical ID. If a filter returns nothing, say so rather
than guessing that the machines do not exist.
"""


def _connect(settings: McpSettings) -> sqlite3.Connection:
    return db.connect_catalog(settings.database)


def build_server(settings: McpSettings) -> MCPServer:
    server = MCPServer(
        name="rackhound",
        version=__version__,
        instructions=INSTRUCTIONS,
        # The SDK's own INFO lines are noise in a daemon's log.
        log_level="WARNING",
    )

    @server.tool(annotations=READ_ONLY)
    def find_machines(
        category: list[str] | None = None,
        arch: list[str] | None = None,
        min_threads: int | None = None,
        min_cores: int | None = None,
        min_memory_gib: int | None = None,
        make: str | None = None,
        model: str | None = None,
        datacenter: list[str] | None = None,
        rack: str | None = None,
        location: str | None = None,
        nic_cards: int | None = None,
        nic_ports_per_card: int | None = None,
        nic_model: str | None = None,
        gpu_min: int | None = None,
        gpu_model: str | None = None,
        nvme_min: int | None = None,
        nvme_model: str | None = None,
        rotational_min: int | None = None,
        device: str | None = None,
        text: str | None = None,
        host: str | None = None,
        limit: int = 25,
        order: str = "memory",
    ) -> dict[str, Any]:
        """Find machines. All hardware filters are minimums.

        min_memory_gib is in GiB. nic_cards counts cards; nic_ports_per_card
        requires that many ports on each card. order is memory, threads, id or
        location. Use catalog_status first if you need the catalog's age.
        """

        connection = _connect(settings)
        try:
            return tools.find_machines(
                connection,
                category=category,
                arch=arch,
                min_threads=min_threads,
                min_cores=min_cores,
                min_memory_gib=min_memory_gib,
                make=make,
                model=model,
                datacenter=datacenter,
                rack=rack,
                location=location,
                nic_cards=nic_cards,
                nic_ports_per_card=nic_ports_per_card,
                nic_model=nic_model,
                gpu_min=gpu_min,
                gpu_model=gpu_model,
                nvme_min=nvme_min,
                nvme_model=nvme_model,
                rotational_min=rotational_min,
                device=device,
                text=text,
                host=host,
                limit=limit,
                order=order,
            )
        finally:
            connection.close()

    @server.tool(annotations=READ_ONLY)
    def machine_detail(identifier: str) -> dict[str, Any]:
        """One machine's placement, devices, DIMMs and links.

        identifier is a canonical ID or a machine name such as "hidon".
        """

        connection = _connect(settings)
        try:
            return tools.machine_detail(connection, identifier)
        finally:
            connection.close()

    @server.tool(annotations=READ_ONLY)
    def catalog_status() -> dict[str, Any]:
        """Catalog age, build provenance, counts and data-quality findings."""

        connection = _connect(settings)
        try:
            result = tools.catalog_status(connection)
        finally:
            connection.close()
        result["snap"] = {
            "name": os.environ.get("SNAP_NAME"),
            "revision": os.environ.get("SNAP_REVISION"),
            "channel": os.environ.get("SNAP_CHANNEL"),
        }
        return result

    @server.tool(annotations=READ_ONLY)
    def locations() -> dict[str, Any]:
        """The location tree, with a readable path per node."""

        connection = _connect(settings)
        try:
            return tools.locations(connection)
        finally:
            connection.close()

    @server.tool(annotations=READ_ONLY)
    def device_summary(limit: int = 50) -> dict[str, Any]:
        """Device models in the fleet, ordered by how many machines carry them."""

        connection = _connect(settings)
        try:
            return tools.device_summary(connection, limit=limit)
        finally:
            connection.close()

    @server.resource("rackhound://status", mime_type="application/json")
    def status_resource() -> str:
        """The catalog's provenance and counts."""

        connection = _connect(settings)
        try:
            return json.dumps(tools.catalog_status(connection), default=str)
        finally:
            connection.close()

    @server.resource("rackhound://locations", mime_type="application/json")
    def locations_resource() -> str:
        """The location tree."""

        connection = _connect(settings)
        try:
            return json.dumps(tools.locations(connection), default=str)
        finally:
            connection.close()

    @server.prompt()
    def pick_a_machine(requirement: str = "a server with lots of RAM") -> str:
        """How to turn a plain requirement into catalog filters."""

        return (
            "Call catalog_status first and note catalog_built_at and age_days.\n"
            "Then call find_machines with minimums derived from: "
            f"{requirement}\n"
            "Use min_memory_gib for memory, min_threads for CPU threads, "
            "nic_cards with nic_ports_per_card for cards of ports, and\n"
            "datacenter or location for place. If you need one machine's "
            "details, call machine_detail with its canonical ID or name.\n"
            "Report the catalog age with the answer, and say which filters "
            "returned nothing rather than guessing."
        )

    if settings.sql_enabled:
        _register_sql(server, settings)

    return server


def _register_sql(server: MCPServer, settings: McpSettings) -> None:
    @server.tool(annotations=READ_ONLY)
    def run_sql(query: str, limit: int = 100) -> dict[str, Any]:
        """Run one read-only SQL statement. Requires a token that allows SQL."""

        connection = _connect(settings)
        try:
            return tools.run_sql(connection, query, limit=limit)
        finally:
            connection.close()


def serve(settings: McpSettings) -> None:
    capabilities = Capabilities(name="local", sql=settings.sql_enabled)
    with use(capabilities):
        server = build_server(settings)
        if settings.transport == "http":
            # Tokens are required; serve_http refuses without them before it
            # binds, so a public interface never comes up unauthenticated.
            serve_http(server, settings)
            return
        server.run(transport="stdio")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="rackhound-mcp",
        description="Read-only MCP server for a rackhound catalog.",
    )
    parser.add_argument("--transport", choices=("stdio", "http"), default=None)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--db", default=None, help="path to the catalog")
    parser.add_argument("--token-file", default=None)
    parser.add_argument("--sql", action="store_true", default=None)
    args = parser.parse_args(argv)

    settings = McpSettings()
    if args.transport:
        settings.transport = args.transport
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    if args.db:
        settings.db_path = Path(args.db)
    if args.token_file:
        settings.token_file = Path(args.token_file)
    if args.sql:
        settings.sql = True

    serve(settings)
