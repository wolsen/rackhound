# 0016 - Distribution and portability

- Status: Accepted

## Context

The tool is installed on whatever machine needs it, on several architectures,
and updated independently. It must not require a database server, a daemon,
root privileges or a native build step. The catalog is data that travels with the
package.

## Decision

- The store is Python's stdlib `sqlite3`. No wheels with native extensions are
  required for the runtime.
- The package installs with `uv tool install` / `pipx`, and inside the snap as a
  normal Python part.
- The catalog is one portable file. Its schema version is recorded in
  `meta.schema_version`; a build refuses to write a catalog with an unexpected
  version rather than migrating silently.
- Runtime opens the file read-only. Any future in-place migration must write a
  timestamped backup beside the file first.
- DuckDB is excluded from the store layer on this ground (ADR-0014).

## Consequences

- One install command, no system state, no post-install step.
- Updating the tool and updating the data are the same operation, because the
  data is built with the snap (ADR-0019).
- A catalog built by an older version is rejected with a clear message, not
  half-read.
