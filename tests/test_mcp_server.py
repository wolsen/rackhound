# SPDX-License-Identifier: AGPL-3.0-only
"""The MCP server over the SDK's in-memory transport."""

from __future__ import annotations

import asyncio
from pathlib import Path

from mcp import Client
from mcp.server import MCPServer

from rackhound.mcp.config import McpSettings
from rackhound.mcp.server import build_server


def settings_for(catalog_path: Path, *, sql: bool | None = False) -> McpSettings:
    return McpSettings(transport="stdio", db_path=catalog_path, sql=sql)


def run(server: MCPServer, body) -> None:
    async def main() -> None:
        async with Client(server) as client:
            await body(client)

    asyncio.run(main())


def test_tools_are_read_only_and_sql_is_absent_by_default(catalog_path):
    server = build_server(settings_for(catalog_path))
    seen: dict = {}

    async def body(client: Client) -> None:
        listing = await client.list_tools()
        seen["tools"] = {tool.name: tool for tool in listing.tools}

    run(server, body)
    assert set(seen["tools"]) == {
        "find_machines",
        "machine_detail",
        "catalog_status",
        "locations",
        "device_summary",
    }
    for tool in seen["tools"].values():
        annotations = tool.annotations
        assert annotations is not None
        assert annotations.read_only_hint is True
        assert annotations.destructive_hint is False


def test_sql_is_registered_only_when_enabled(catalog_path):
    server = build_server(settings_for(catalog_path, sql=True))
    seen: dict = {}

    async def body(client: Client) -> None:
        listing = await client.list_tools()
        seen["names"] = {tool.name for tool in listing.tools}

    run(server, body)
    assert "run_sql" in seen["names"]


def test_find_machines_through_the_protocol(catalog_path):
    server = build_server(settings_for(catalog_path))
    seen: dict = {}

    async def body(client: Client) -> None:
        result = await client.call_tool("find_machines", {"min_threads": 32})
        seen["payload"] = result.structured_content
        seen["text"] = "".join(getattr(block, "text", "") for block in result.content)

    run(server, body)
    payload = seen["payload"]
    assert payload["count"] == 2
    assert payload["catalog_built_at"]
    assert "202410-35902" in seen["text"]


def test_resources_and_prompt(catalog_path):
    server = build_server(settings_for(catalog_path))
    seen: dict = {}

    async def body(client: Client) -> None:
        status = await client.read_resource("rackhound://status")
        seen["status"] = status.contents[0].text
        prompts = await client.list_prompts()
        seen["prompts"] = {prompt.name for prompt in prompts.prompts}

    run(server, body)
    assert '"catalog_built_at"' in seen["status"]
    assert '"counts"' in seen["status"]
    assert "pick_a_machine" in seen["prompts"]


def test_unreachable_catalog_is_an_error(tmp_path):
    server = build_server(settings_for(tmp_path / "missing.sqlite"))
    seen: dict = {}

    async def body(client: Client) -> None:
        result = await client.call_tool("find_machines", {})
        seen["is_error"] = result.is_error

    run(server, body)
    assert seen["is_error"] is True
