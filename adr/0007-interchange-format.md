# 0007 - Interchange is typed JSONL, with a CSV device ledger

- Status: Accepted

## Context

Facts about machines come from a generator the user controls (a local scan) and
must cross into the catalog. The options are a flat CSV, a SQLite bundle, or
tagged line records.

A single CSV is a schema pretending to be a file once the second fact type
appears: links are a second file to join by hand, and nested facts (namespaces,
per-port VLANs, cabling) have nowhere to go. A SQLite bundle mirrors the catalog
but is opaque, does not diff, and couples the generator to our schema.

Thousands of device rows are far below the scale where the format affects query
cost: all paths land in the same tables, so this is an authorability decision,
not a performance one.

## Decision

- The interchange format is one typed JSON object per line:
  `{"record": "device", ...}`, `{"record": "link", ...}`,
  `{"record": "placement", ...}`, `{"record": "connectivity", ...}`.
- A CSV device ledger is accepted as a flat mode, because that is what the
  existing generator emits. Its header is:

  ```text
  record,canonical_id,device_id,category,subsystem,bus,vendor,model,identifier,subsystem_identifier,serial,firmware,size_bytes,media,rotational,count,firmware_version,as_of,generated_at,source,notes
  ```

- A SQLite bundle import is deferred; if it arrives it is another reader over
  the same normalizer.
- Every row is validated independently. A bad row is reported with its line
  number and the run fails; a row is never silently dropped.
- `media` and `bus` are separate facts. `bus=scsi` with `media=nvme` is a
  normal, correct combination and must not be folded into one field.
- Unknown values are stored as `unknown`, not omitted, so a census can say "we
  do not know" rather than under-count.

## Consequences

- The generator's contract is readable, diffable and testable per line.
- Re-ingesting the same file replaces only that bundle's rows, so a corrected
  scan is a repeat run rather than a database surgery.
- Because the catalog is built at snap build time (ADR-0019), ledgers are
  passed to the build (`--device-ledger`), not ingested at run time.
