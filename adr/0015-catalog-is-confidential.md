# 0015 - The local catalog copy is confidential

- Status: Accepted

## Context

The catalog is a model of a datacentre: which servers exist, where they are,
what is inside them, and their serial numbers. Losing it leaks a map.

The source makes this worse in two ways that were verified rather than assumed:

- `ReadPhysicalMachineSerializer` exposes each machine's `secure_id`, a 22
  character per-machine secret. The list endpoint hands it to a read-only
  credential, and it is also the credential accepted by the submission and
  manifest endpoints. Reading the fleet therefore reads every machine's device
  credential.
- The submitted report contains `system_serial`, `board_serial`,
  `chassis_serial`, `processor_serial` and `device_serial`, and device `path`
  values of the form `/dev/disk/by-id/...`, which can embed a drive serial.

## Decision

The catalog file must be safe to lose, and secrets must never enter it.

- `secure_id` is never stored in the catalog, never in a dump, never in a log.
  It is not needed for any supported query.
- The catalog is `0600`, created under the user's own directory or the snap's
  data directory, and never synced to a cloud service.
- `dump` is allow-listed by column and never writes `source_record.raw`, which
  is what would carry the raw serials and paths.
- Bulk "export everything" helpers are not offered; `sql` output is the user's
  responsibility and is documented as confidential.
- Report output is stamped confidential, and `build` prints the raw-record
  volume so the decision to keep it is conscious.

## Consequences

- A lost laptop loses a map, not a set of device credentials.
- A dump is useful (grep, `jq`, editor) without being a credential leak, which
  is a narrower target than "scrub everything".
- If a future query genuinely needs `secure_id`, it is read on demand from the
  API at build time and never materialised.
