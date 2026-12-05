#!/usr/bin/env python3
"""Snap build entry point for the catalog.

This is the wrapper the packaging calls. The real work lives in
``rackhound.build`` so it is testable; nothing here is exposed through the
installed ``rackhound`` command (ADR-0019).

Example::

    RACKHOUND_SESSION_ID=... python3 scripts/build_catalog.py \
        --profile profiles/default.toml \
        --device-ledger /srv/scans/devices.csv \
        --out "$CRAFT_PART_INSTALL/share/rackhound/catalog.sqlite"
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from rackhound.build import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
