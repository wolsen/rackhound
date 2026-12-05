# SPDX-License-Identifier: AGPL-3.0-only
"""Server settings, with the same ``RACKHOUND_*`` override style as the CLI."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from rackhound.config import Settings, xdg_path


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RACKHOUND_MCP_", extra="ignore")

    transport: Literal["stdio", "http"] = "stdio"
    host: str = "127.0.0.1"
    port: int = 8010

    # Bearer tokens for the HTTP transport. Required, never optional.
    token_file: Path = (
        xdg_path("XDG_CONFIG_HOME", ".config") / "rackhound" / "mcp.tokens"
    )

    # Whether the SQL escape hatch exists at all. None means: on for HTTP
    # (tokens still decide who may use it), off for stdio.
    sql: bool | None = None

    db_path: Path | None = None

    @field_validator("token_file", "db_path")
    @classmethod
    def _expand(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None

    @property
    def database(self) -> Path:
        return self.db_path or Settings().database

    @property
    def sql_enabled(self) -> bool:
        return self.sql if self.sql is not None else self.transport == "http"

    @property
    def loopback(self) -> bool:
        return self.host in {"127.0.0.1", "::1", "localhost"}
