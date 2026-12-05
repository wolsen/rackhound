# 0005 - Name and identity rules

- Status: Accepted

## Context

The project began as a C3 query tool (`c3cat`). It is now expected to hold more
than a C3 inventory: device ledgers from local scans, relationships, rack
placement, and eventually drift between sources. A name that encodes the current
source or the current shape of the data would become wrong as the tool grows.

## Decision

The project and its binary are `rackhound`.

- The name describes the object, never the source: no "c3" in the name, the
  environment prefix or the data directories.
- One word, one binary: `rackhound`. No alias and no abbreviation.
- Sources are adapters under `rackhound.sources`, not top-level concepts. C3 is
  an adapter, and adding MAAS or local scans costs no renames.
- Identity is pinned as:

  | Surface | Value |
  | --- | --- |
  | Distribution name | `rackhound` |
  | Binary | `rackhound` |
  | Environment prefix | `RACKHOUND_` (`RACKHOUND_SESSION_ID`, `RACKHOUND_DB_PATH`, ...) |
  | Configuration | `~/.config/rackhound/` |
  | Data | `~/.local/share/rackhound/`, or the snap's data directory |
  | Cache | `~/.cache/rackhound/` |
  | Secrets | `~/.config/rackhound/session`, `0600` (build hosts only) |

  Every path is overridable with `RACKHOUND_*`, which the snap uses to point at
  its own directories.

## Consequences

- A future source or a future primary use does not force a rename.
- Snap packaging names the app `rackhound`, the command `rackhound`, and the
  data directory `$SNAP_COMMON/rackhound`, so the same rules hold inside a snap.
