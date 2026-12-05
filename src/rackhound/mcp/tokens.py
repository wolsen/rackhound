# SPDX-License-Identifier: AGPL-3.0-only
"""Bearer tokens for the HTTP transport.

The token file is TOML and must be readable only by its owner: it is a
credential, not configuration. Each entry names a caller and whether that
caller may run SQL.

    [tokens.laptop]
    token = "..."
    sql = false

    [tokens.workstation]
    token = "..."
    sql = true
"""

from __future__ import annotations

import secrets
import tomllib
from dataclasses import dataclass
from pathlib import Path

from rackhound.config import ConfigError


@dataclass(frozen=True)
class Token:
    name: str
    secret: str
    sql: bool = False


def _check_mode(path: Path) -> None:
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise ConfigError(
            f"{path} is readable by other users (mode {mode:o}); run `chmod 600` on it"
        )


def load_tokens(path: Path) -> tuple[Token, ...]:
    if not path.is_file():
        raise ConfigError(
            f"no token file at {path}. The HTTP transport requires one; write "
            '`[tokens.NAME]` sections with `token = "..."` and mode 0600.'
        )
    _check_mode(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc

    entries = raw.get("tokens", {})
    if not isinstance(entries, dict) or not entries:
        raise ConfigError(f"{path} has no [tokens.NAME] sections")

    tokens: list[Token] = []
    for name, value in entries.items():
        if not isinstance(value, dict):
            raise ConfigError(f"{path}: token {name!r} must be a table")
        secret = value.get("token")
        if not isinstance(secret, str) or len(secret) < 8:
            raise ConfigError(
                f"{path}: token {name!r} needs a `token` of at least 8 characters"
            )
        tokens.append(
            Token(name=name, secret=secret, sql=bool(value.get("sql", False)))
        )
    return tuple(tokens)


def resolve(tokens: tuple[Token, ...], presented: str) -> Token | None:
    """Find the token matching *presented*, in constant time per candidate."""

    for token in tokens:
        if secrets.compare_digest(token.secret, presented):
            return token
    return None
