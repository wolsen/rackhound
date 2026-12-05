# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only MCP server for the catalog, distributed separately (ADR-0030)."""

from __future__ import annotations

from rackhound.mcp.server import main

__all__ = ["main"]
