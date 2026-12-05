#!/usr/bin/env python3
"""Write a small, deterministic catalog for packaging checks.

The real catalog needs a C3 session and the network (ADR-0019). The snap build
only needs *a* catalog to prove that the packaging works, so CI stages this one
at build/catalog.sqlite and snapcraft reuses it.

This is not part of the installed tools.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import conftest  # noqa: E402  (after the path setup)

from rackhound import db  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = Path(args[0]) if args else ROOT / "build" / "catalog.sqlite"
    connection = db.connect_build(out)
    try:
        conftest.populate(connection)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("PRAGMA journal_mode = DELETE")
    finally:
        connection.close()
    print(f"wrote fixture catalog to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
