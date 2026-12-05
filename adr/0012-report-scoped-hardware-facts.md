# 0012 - Memory, CPU and DIMM facts are report-scoped

- Status: Accepted

## Context

"Memory" is not one number in C3.

- The search filter `memory_gte`/`memory_lte` reads `MachineReport.memory_total`
  as a raw integer number of bytes, and returns a 500 for a unit suffix and a
  wrong match for a space-separated value.
- The submitted checkbox report contains its own `memory.total`, as a human
  string.
- The report's DMI records carry per-module detail (size, locator, bank,
  speed, part number), which is the installed layout rather than a total.
- CPU thread counts exist twice: as a search-time criterion
  (`cpu_thread_count_gte`, computed server-side) and as
  `processor_thread_count` in the report's DMI data.

The two memory numbers can disagree after a module swap, and the two thread
counts can disagree when SMT is toggled in firmware. Storing one and discarding
the other destroys exactly the evidence a drift report needs.

## Decision

Store each fact with its scope, and keep both sides of a disagreement.

- `machine.memory_total_bytes` is the filter-authoritative number (from
  `MachineReport.memory_total` when available). `machine.memory_max_bytes`
  records the maximum seen.
- The checkbox report's total is stored separately in `source_record` and
  exposed as the report-scoped value; it is not allowed to overwrite the filter
  number.
- Installed DIMMs are rows in `memory_module`, which yields the installed total
  as `SUM(size_bytes)` and the slot topology.
- CPU model, core count and thread count are stored on `machine`; the report's
  DMI `processor_thread_count` is the stored value, and the search criterion is
  not stored as if it were a measurement.
- An unknown value is `NULL`. Never `0`: zero bytes of memory is a fact, "we do
  not know" is not.

## Consequences

- `--memory-gte` answers from the same number the server filters on, so a local
  query and a server query agree for the same build.
- `rackhound status` can report "memory unknown" counts honestly.
- A machine showing `memory_total_bytes` different from the sum of its modules
  is a detectable condition, not a silent overwrite.
