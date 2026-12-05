# 0002 - The OpenAPI document is advisory

- Status: Accepted

## Context

C3 publishes an OpenAPI document for the V2 API. It is generated from view
decorators rather than from the implementation, and we found places where it
does not describe what the running service does:

- `GET /api/v2/machines/` documents `category`, but `category` is not a field
  on `PhysicalMachine` and no filter backend on that view reads it, so the
  parameter is silently ignored and every machine, laptops included, is
  returned.
- `GET /api/v2/machinereports/` documents `category`, `make`, `model`, `vendor`,
  `status` and `level`, none of which exist on `MachineReport`.
- The hardware list endpoints are documented as returning a bare array. They
  return a pagination envelope (`count`, `next`, `previous`, `results`), and the
  pagination parameters (`page`, `pagination=limitoffset`, `limit`, `offset`)
  are undocumented.
- `/api/v2/linked-labresources/` is documented as an array of `LabResource`
  inside the usual envelope. Its `results` is an **object keyed by
  canonical_id** instead. A client that assumes a list fails on the first
  request.
- `GET /api/v2/machines/{canonical_id}/manifest/` is documented as returning
  "No response body"; the implementation returns parsed JSON.
- The per-machine `manifest.json` is a checkboxes *test plan*, not discovered
  hardware, despite the name (see `scripts/import_manifests.py` upstream).

## Decision

Never derive a parameter allow-list, a field type, or a response shape from the
OpenAPI document alone.

- Support matrices live in code (`rackhound.sources.allowlist`) and are
  verified by probe.
- Parsed responses are checked in under `tests/fixtures/` as snapshots taken
  from the live API, key names only where values are sensitive (ADR-0015).
- A fixture may be refreshed deliberately; a test fails when the live shape no
  longer matches the recorded one.

## Consequences

- The document remains useful for discovery: it found endpoints we would not
  have guessed, and it names the two auth schemes correctly.
- Every new endpoint costs one probe and one recorded snapshot before it can be
  used in the build.
- The `manifest` endpoint is excluded entirely: it is a plan, it requires a
  per-machine `secure_id`, and it calls GitHub with a deployment-wide shared
  token, so fleet-wide use would consume someone else's rate limit.
