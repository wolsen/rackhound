# 0008 - Retain raw source records; derive the relational view

- Status: Accepted

## Context

Every parsed API response and every ingest line carries more than the columns we
chose to model. If the schema changes, or a parsing rule turns out to be wrong,
re-fetching everything may be expensive or impossible: the session ID expires,
and a report may be re-submitted or superseded.

The raw report is also the only place where device classes beyond the five the
API exposes are visible (`DISK`, `RAID`, `USB`).

## Decision

Persist the raw record, and derive the relational rows from it.

- `source_record(entity, key, raw, bundle_id)` keeps the unmodified JSON.
- Rows in `machine`, `device_instance`, `memory_module` and friends are derived
  and can be rebuilt from `source_record` without another request.
- Raw records are **never exported** by `dump` (ADR-0017), because they contain
  serials, and the `path` values can contain a drive model and serial.
- The volume is bounded rather than ignored: one `json_slim` report is about
  20 KiB compressed (183 KiB decompressed). Keeping raw for a large fleet is
  therefore a real cost, so retention is a build option with a default that
  matches the profile subset, not "everything forever".
- `canonical_id` is treated as an assumption to check: it is indexed but not
  unique and can be blank in the source. Blank or duplicate IDs are recorded as
  data issues and surfaced by `rackhound status`, with `machine_source_id`
  carrying the fallback identity.

## Consequences

- A parsing fix is a local rebuild, not a re-fetch.
- Storage grows with the profile, not with history. The build prints the raw
  volume so an operator can decide.
- `status` is the place where data-quality problems are visible; they are not
  hidden at write time.
