#!/usr/bin/env python3
"""Fail a pull request whose total coverage fell more than N points.

Reads two ``coverage json`` reports, prints a short summary, and appends it to
the GitHub step summary when that is available. A missing baseline (the base
branch could not run its tests) is reported but not treated as a failure.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def total(path: Path) -> float:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return float(payload["totals"]["percent_covered"])


def summarise(lines: list[str]) -> None:
    for line in lines:
        print(line)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if not target:
        return
    with open(target, "a", encoding="utf-8") as handle:
        handle.write("### Coverage\n\n")
        handle.write("| | |\n| --- | --- |\n")
        for line in lines:
            name, _, value = line.partition(": ")
            handle.write(f"| {name} | {value} |\n")
        handle.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("head", type=Path)
    parser.add_argument("--max-drop", type=float, default=2.0)
    args = parser.parse_args(argv)

    if not args.head.is_file():
        print(f"error: no coverage report at {args.head}", file=sys.stderr)
        return 1

    head = total(args.head)
    if not args.base.is_file():
        summarise([f"this branch: {head:.2f}%", "baseline: unavailable"])
        print("no baseline coverage; skipping the comparison")
        return 0

    base = total(args.base)
    drop = base - head
    verdict = "ok" if drop <= args.max_drop else f"too low (allowed drop {args.max_drop:.1f})"
    summarise(
        [
            f"base branch: {base:.2f}%",
            f"this branch: {head:.2f}%",
            f"change: {head - base:+.2f} points",
            f"verdict: {verdict}",
        ]
    )
    if drop > args.max_drop:
        print(
            f"error: coverage fell {drop:.2f} points ({base:.2f}% -> {head:.2f}%); "
            f"the limit is {args.max_drop:.2f}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
