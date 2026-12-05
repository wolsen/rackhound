"""Configuration and runtime paths.

Every path is overridable through ``RACKHOUND_*`` so the snap can point at its
own directories (ADR-0005).
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_BASE_URL = "https://certification.canonical.com"


class ConfigError(RuntimeError):
    """Configuration is missing or unusable."""


def _xdg(env_var: str, fallback: str) -> Path:
    value = os.environ.get(env_var)
    return Path(value).expanduser() if value else Path.home() / fallback


class Settings(BaseSettings):
    """Build and runtime configuration."""

    model_config = SettingsConfigDict(env_prefix="RACKHOUND_", extra="ignore")

    base_url: str = DEFAULT_BASE_URL
    session_id: SecretStr | None = None

    config_dir: Path = _xdg("XDG_CONFIG_HOME", ".config") / "rackhound"
    data_dir: Path = _xdg("XDG_DATA_HOME", ".local/share") / "rackhound"
    cache_dir: Path = _xdg("XDG_CACHE_HOME", ".cache") / "rackhound"

    db_path: Path | None = None

    page_limit: int = 200
    id_chunk: int = 100
    request_timeout: float = 30.0
    stale_after_days: int = 7

    # Build-host HTTP cache: warm rebuilds make almost no requests.
    http_cache: bool = True
    # Minutes: a build host keeps responses for a day by default.
    http_cache_ttl_minutes: int = 1440
    http_cache_dir: Path | None = None
    http_cache_refresh: bool = False

    @field_validator("config_dir", "data_dir", "cache_dir", "db_path", "http_cache_dir")
    @classmethod
    def _expand(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None

    @property
    def session_file(self) -> Path:
        return self.config_dir / "session"

    @property
    def http_cache_path(self) -> Path:
        return self.http_cache_dir or (self.cache_dir / "http")

    @property
    def database(self) -> Path:
        return self.db_path or (self.data_dir / "catalog.sqlite")

    def resolve_session_id(self) -> str:
        """Return the session cookie value, or explain how to supply one."""

        if self.session_id is not None:
            value = self.session_id.get_secret_value().strip()
            if value:
                return value
        path = self.session_file
        if path.is_file():
            mode = path.stat().st_mode & 0o777
            if mode & 0o077:
                raise ConfigError(
                    f"{path} is readable by other users (mode {mode:o}); "
                    "run `chmod 600` on it"
                )
            value = path.read_text(encoding="utf-8").strip()
            if value:
                return value
        raise ConfigError(
            "no C3 session ID. Export RACKHOUND_SESSION_ID=<sessionid cookie>, "
            f"or write it to {path} with mode 0600.\n"
            "Copy the value of the `sessionid` cookie from the browser session "
            "that is logged in to https://certification.canonical.com/me/"
        )
