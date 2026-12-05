# 0019 - The catalog is built at snap build time

- Status: Accepted

## Context

The installed tool must work with no network, no service and no credentials.
The data it needs comes from C3 and from local hardware scans that are run on a
build host.

An earlier design exposed `rackhound sync` to the user. That implies a live
credential on every installed machine, a refresh path that has to be explained,
and an application that can drift from its own data between runs.

## Decision

The catalog is generated during the snap build.

- The build entry point is `python -m rackhound.build` (wrapped by
  `scripts/build_catalog.py`), invoked from `snapcraft.yaml`. It is **not** part
  of the `rackhound` CLI and has no user-facing subcommand.
- Inputs are a profile file, optional device/link/placement ledgers, and the
  session ID (ADR-0001). Output is a single SQLite file placed in the snap's
  data directory, plus build metadata in `meta`.
- The installed `rackhound` is query-only: `find`, `show`, `status`, `dump`,
  `sql`, `browse`. There is no command that fetches or generates data.
- A build is reproducible and auditable: the profile, the filters and the
  counts are recorded in `build_run`; the source bundles carry a content hash.
- Refreshing the data means building and releasing a new snap, or a snap built
  for a fleet's own profile. No in-place refresh exists.

## Consequences

- Installed machines hold no credential, no GitHub token and no C3 session.
- Data freshness is tied to the release cadence, so the staleness guard
  (ADR-0013) remains valuable: an old snap is still old.
- Different fleets can ship different catalogs from different profiles without
  a code change.
- Local scan data is merged at build time via `--device-ledger` (and the JSONL
  link/placement ledgers), which keeps the runtime free of ingest code paths
  the user could invoke by accident.
