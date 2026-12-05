# SPDX-License-Identifier: AGPL-3.0-only
"""Bearer tokens and the HTTP guard."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from rackhound.config import ConfigError
from rackhound.mcp import caps
from rackhound.mcp.config import McpSettings
from rackhound.mcp.http import BearerAuth, build_http_app
from rackhound.mcp.server import build_server
from rackhound.mcp.tokens import load_tokens, resolve

TOKENS = """\
[tokens.laptop]
token = "laptop-secret"
sql = false

[tokens.desktop]
token = "desktop-secret"
sql = true
"""


def write_tokens(path: Path, mode: int = 0o600) -> Path:
    path.write_text(TOKENS)
    path.chmod(mode)
    return path


def test_load_and_resolve_tokens(tmp_path: Path):
    tokens = load_tokens(write_tokens(tmp_path / "mcp.tokens"))
    assert {token.name for token in tokens} == {"laptop", "desktop"}
    assert resolve(tokens, "desktop-secret").sql is True
    assert resolve(tokens, "laptop-secret").sql is False
    assert resolve(tokens, "wrong") is None


def test_world_readable_token_file_is_refused(tmp_path: Path):
    path = write_tokens(tmp_path / "mcp.tokens", mode=0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        load_tokens(path)


def test_missing_token_file_is_refused(tmp_path: Path):
    with pytest.raises(ConfigError, match="no token file"):
        load_tokens(tmp_path / "mcp.tokens")


def test_token_needs_a_secret(tmp_path: Path):
    path = tmp_path / "mcp.tokens"
    path.write_text('[tokens.short]\ntoken = "abc"\n')
    path.chmod(0o600)
    with pytest.raises(ConfigError, match="at least 8"):
        load_tokens(path)


async def call_app(app, headers: dict[str, str]) -> list[dict]:
    events: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b""}

    async def send(message: dict) -> None:
        events.append(message)

    scope = {
        "type": "http",
        "headers": [
            (key.encode("latin-1"), value.encode("latin-1"))
            for key, value in headers.items()
        ],
    }
    await app(scope, receive, send)
    return events


def test_missing_token_is_a_401(tmp_path: Path):
    seen: dict = {}

    async def inner(scope, receive, send) -> None:
        seen["called"] = True

    app = BearerAuth(inner, load_tokens(write_tokens(tmp_path / "mcp.tokens")))
    events = asyncio.run(call_app(app, {}))
    assert events[0]["status"] == 401
    assert "called" not in seen


def test_token_sets_the_capabilities(tmp_path: Path):
    seen: dict = {}

    async def inner(scope, receive, send) -> None:
        seen.update(caps.current().__dict__)

    app = BearerAuth(inner, load_tokens(write_tokens(tmp_path / "mcp.tokens")))
    asyncio.run(call_app(app, {"authorization": "Bearer desktop-secret"}))
    assert seen == {"name": "desktop", "sql": True}

    seen.clear()
    asyncio.run(call_app(app, {"authorization": "Bearer laptop-secret"}))
    assert seen == {"name": "laptop", "sql": False}


def test_http_requires_a_token_file(catalog_path):
    settings = McpSettings(
        transport="http",
        db_path=catalog_path,
        token_file=catalog_path.parent / "absent.tokens",
    )
    server = build_server(settings)
    with pytest.raises(ConfigError):
        build_http_app(server, settings)
