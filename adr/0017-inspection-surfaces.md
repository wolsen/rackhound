# 0017 - Inspection surfaces: SQLite plus a derived dump

- Status: Accepted

## Context

Two different wishes appeared, and they are not the same wish:

- **Search it visually**: browse tables, click rows, sort, facet. This is what a
  database does well and a text file does not.
- **Search it through a text editor**: `rg`, `jq`, `git diff`, review a change
  as a readable diff. This is what line-oriented text does well and what a
  binary SQLite file does badly: pages are reused, freelists retain old copies,
  and FTS pages are tokenised, so grep over the file is unreliable.

Choosing one format forces a choice between "cannot browse" and "cannot grep".

## Decision

Keep both surfaces, with one authority.

- **SQLite is the store and the machine surface.** Queries, joins, FTS5 and
  recursive CTEs run there.
- **`rackhound dump` writes a derived JSONL tree** to
  `~/.cache/rackhound/dump/`: one directory per entity, files in a stable order
  (`ORDER BY` explicit) with a fixed key order. Stable order is a requirement,
  not a preference, because otherwise a diff between two builds is noise.
- The dump is **never authoritative**. Nothing reads it back; it is regenerated
  in seconds.
- The dump is **allow-listed by column**, and `source_record.raw` is never
  dumped (ADR-0015).
- Visual browsing is available without a daemon: `python3 -m sqlite3
  catalog.sqlite` with no install, or `rackhound browse` which shells out to
  Datasette when installed.
- The SQLite file is **not a text file**. Documentation says so explicitly:
  grep the dump, do not grep the database.

## Consequences

- Both wishes are satisfied without a second source of truth.
- Checked-in test fixtures are dump files, so a normaliser regression shows as a
  readable diff rather than a byte change.
- The dump doubles as the exchange format between installs built from different
  profiles, and `source_record` means nothing is lost when two catalogs
  disagree.
