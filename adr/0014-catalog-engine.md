# 0014 - SQLite is the catalog engine; the benchmark is evidence

- Status: Accepted

## Context

The catalog is small by database standards: thousands of machines, tens of
thousands of device instances, a few hundred thousand rows at the absolute
worst. It is single-user, single-process, read-only at run time and shipped as a
file.

Three engines were compared:

- **SQLite** ships in Python's standard library. The target runtime (3.45.1
  here) has FTS5, JSON1, WAL and recursive CTEs. No daemon, no install step, no
  native build.
- **DuckDB** is faster for wide analytical scans but is an extra wheel that has
  to resolve on every install target and architecture, and it is weak at the
  upsert/refresh path the build uses.
- **PostgreSQL** is for concurrent writers and network serving. This tool is
  neither, and the deployment target is a snap that must install without a
  service.

Inspection matters as much as speed: the user wants to browse the data visually
and read a text form in an editor.

## Decision

SQLite is the catalog engine.

- One file, opened read-only at run time with `PRAGMA query_only`.
- WAL is enabled during the build, `synchronous=NORMAL`, a 64 MiB cache, and
  covering indexes on the columns the query surface filters.
- FTS5 backs `--text`; JSON1 remains available for the few semi-structured
  fields but nothing the query layer filters on is stored only as JSON.
- DuckDB is parked as a possible *read-only overlay* over the same file. It is
  built only if a measurement demands it, never as the store.
- The decision rule, written before the measurement: stay on SQLite unless a
  required query exceeds 50 ms at p95 on a fleet-sized catalog (the census and
  rack-fill queries), or the build upsert path exceeds two minutes. Performance
  at equal speed is not a criterion: the stdlib-only install wins.

## Consequences

- Installing the tool requires no native dependency; this is what makes
  "install it wherever it is needed" true.
- The analytical fallback exists and costs nothing until enabled.
- The benchmark, when run at fleet scale, is recorded as evidence alongside this
  ADR rather than being used to re-open the decision.
