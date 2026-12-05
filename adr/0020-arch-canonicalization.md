# 0020 - Architecture names are canonicalized on write

- Status: Accepted

## Context

C3 stores architecture names in `Arch.name`, and the same architecture appears
under several spellings. The model documents the aliases explicitly:

```text
amd64/x86_64   i386/i686   arm64/aarch64   armhf/armv7l
ppc64el/ppc64le   powerpc/ppc
```

The server's own filters expand aliases, so `arch_name__in=x86_64` matches a
machine stored as `amd64`. That makes the *query* work and the *result* lie: a
machine observed as `amd64` while the filter asked for `x86_64` is returned with
its raw name, so a local `GROUP BY arch_name` splits one fleet into two rows and
a local `WHERE arch = 'amd64'` silently omits half of it.

A new architecture that is not in the alias table (`riscv64`, for example)
arrives as a singleton, which is correct but must be visible.

## Decision

Store both forms, and query only the canonical one.

- `machine.arch_raw` is what the source said.
- `machine.arch_canonical` is computed at write time from a copy of the server's
  alias groups, kept as data in `rackhound.arch`.
- Every query surface (`find --arch`, censuses, dumps) uses
  `arch_canonical`.
- A raw name that matches no known group is canonicalized to its own lowercased
  form and recorded as a data issue, so an unknown architecture is visible in
  `status` rather than silently grouped.

## Consequences

- "How many amd64 servers do we have?" returns one row and the correct count.
- The alias table is a small piece of server knowledge that is tested against
  the recorded values; adding an architecture is a data change.
- The raw spelling survives, so a future correction of the mapping can be
  applied to existing rows without a re-fetch.
