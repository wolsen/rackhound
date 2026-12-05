# 0006 - Source-neutral catalog schema; sources are adapters

- Status: Accepted

## Context

Facts arrive from several sources with different ideas about the same machine:

- C3 knows inventory, location, relations and the contents of submitted
  reports (including a device array with `DISK` and `RAID` classes, and DIMM
  records).
- A local hardware scan knows device capacity, serials, rotational media and
  firmware, which C3's report does not carry.
- Later sources (MAAS, a rack spreadsheet) will know placement or naming.

If the schema mirrors C3's tables, every other source has to be translated into
C3's vocabulary, and the tool becomes a C3 client with extra steps.

## Decision

The catalog models the domain, and each source is an adapter that writes into it.

- Core entities are `machine`, `location`, `placement`, `device_model`,
  `device_instance`, `memory_module`, `network_port`, `machine_link`.
- C3 column names never appear in the schema. `source` and `bundle_id` record
  where a fact came from; `machine_source_id` records each source's own key for
  the machine.
- Disagreement between sources is data, not an error: both facts are stored and
  reported side by side, which is what makes `drift` possible.
- The schema is created by `src/rackhound/schema.sql`, and only `rackhound.build`
  writes to it.

## Consequences

- A new source implements a writer, not a rename exercise.
- The catalog can answer questions no single source can, such as "C3 says two
  disks, the scan says four".
- Some fields are nullable by design: an absent fact is `NULL`, never a
  zero or an empty string that would look like a measurement.
