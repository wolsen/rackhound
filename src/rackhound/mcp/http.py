# SPDX-License-Identifier: AGPL-3.0-only
"""The HTTP transport, behind bearer tokens.

Every request needs a token from the token file. The server refuses to build
without one, so a public interface never comes up unauthenticated.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from rackhound.mcp.caps import Capabilities, use
from rackhound.mcp.config import McpSettings
from rackhound.mcp.tokens import Token, load_tokens, resolve

ASGIApp = Callable[..., Awaitable[None]]


async def _reply(send: ASGIApp, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class BearerAuth:
    """ASGI middleware: one token per caller, and its capabilities."""

    def __init__(self, app: ASGIApp, tokens: tuple[Token, ...]) -> None:
        self.app = app
        self.tokens = tokens

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        authorization = headers.get("authorization", "")
        presented = (
            authorization[7:].strip()
            if authorization.lower().startswith("bearer ")
            else ""
        )
        token = resolve(self.tokens, presented) if presented else None
        if token is None:
            await _reply(send, 401, {"error": "unauthorized"})
            return

        with use(Capabilities(name=token.name, sql=token.sql)):
            await self.app(scope, receive, send)


def build_http_app(server: MCPServer, settings: McpSettings) -> ASGIApp:
    """Wrap the MCP app in bearer auth. Raises if no token file is usable."""

    tokens = load_tokens(settings.token_file)
    security = None
    if not settings.loopback:
        security = TransportSecuritySettings(
            allowed_hosts=[
                settings.host,
                f"{settings.host}:{settings.port}",
                "127.0.0.1",
                f"127.0.0.1:{settings.port}",
                "localhost",
                f"localhost:{settings.port}",
            ],
        )
    app = server.streamable_http_app(host=settings.host, transport_security=security)
    return BearerAuth(app, tokens)


def serve_http(server: MCPServer, settings: McpSettings) -> None:
    import uvicorn

    uvicorn.run(
        build_http_app(server, settings),
        host=settings.host,
        port=settings.port,
        log_level="warning",
    )
