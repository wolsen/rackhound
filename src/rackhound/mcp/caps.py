# SPDX-License-Identifier: AGPL-3.0-only
"""Per-request capabilities.

The catalog is read-only by construction, so a credential can never change it
(ADR-0004). Capabilities only decide whether the SQL escape hatch exists.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Capabilities:
    name: str = "local"
    sql: bool = False


_current: ContextVar[Capabilities | None] = ContextVar(
    "rackhound_mcp_capabilities", default=None
)


def current() -> Capabilities:
    return _current.get() or Capabilities()


@contextmanager
def use(capabilities: Capabilities) -> Iterator[Capabilities]:
    token = _current.set(capabilities)
    try:
        yield capabilities
    finally:
        _current.reset(token)
