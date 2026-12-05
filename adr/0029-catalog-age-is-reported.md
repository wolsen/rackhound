# 0029 - Catalog age is reported, never refused

- Status: Accepted
- Supersedes: 0013

## Context

ADR-0013 refused `find`, `show`, `dump` and `sql` on a catalog older than seven
days unless the caller passed `--allow-stale`.

The catalog ships inside the snap (ADR-0019), so its age is the age of the
installed revision. A catalog a week old is normal operation, not a fault: the
only remedy is `snap refresh`, which is a delivery action rather than a query
one. A guard that fires on a healthy install, and whose escape hatch must be
passed every time, is a tax rather than a safety mechanism.

The thing worth preserving was never the refusal. It was that nobody mistakes a
snapshot for live data.

## Decision

- Remove the age gate, `--allow-stale`, and the `stale_after_days` setting.
- `find`, `show`, `sql` and `dump` answer at any age.
- The build time travels with the answer:
  - `--format json` is an envelope with `as_of` (the instant the data was
    true), `catalog_built_at`, `age_days`, `count` and `rows`.
  - `--format jsonl` starts with one `meta` record carrying the same facts.
  - The dump writes `meta.jsonl` first, with the build time and schema
    version but no age, so the tree stays byte-identical for the same catalog.
  - `status` reports age, and the snap revision and channel when set.
- `csv` and the table output stay plain data; a metadata comment line would
  break every CSV reader.

## Consequences

- A six-month-old snap still answers, and answers as six months old.
- A script comparing a catalog against live C3 can read `age_days` instead of
  guessing from the timestamp.
- The dump remains diffable, because age is a property of reading it rather
  than of the file.
- The `--format json` shape changes from a bare array to an envelope. Nothing
  consumed it yet.
