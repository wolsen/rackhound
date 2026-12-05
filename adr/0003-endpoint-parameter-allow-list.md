# 0003 - Per-endpoint parameter allow-list, probe-verified

- Status: Accepted

## Context

The advanced-search parameters are attached to a view by decorator, not by
capability: `get_advanced_search_query_params()` adds every key in
`KEYS_DESCRIPTION` to whichever view it decorates. A parameter that a view
cannot honour is therefore not rejected, it is ignored. Sending
`?category=server` to `/api/v2/machines/` returns every machine, including
laptops, with a 200.

Silently dropped filters produce a confident, wrong catalog. That is worse than
an error.

Separately, `memory_gte` and `cpu_thread_count_gte` are applied as a raw
`int()` against report fields, so a unit suffix (`64GiB`) or a space (`64 GB`)
raises a 500 or, with a space, silently becomes `64` bytes and matches
everything. This project cannot deploy a server-side fix, so the client
normalizes locally.

## Decision

Maintain an explicit, per-endpoint allow-list of parameters the endpoint is
known to honour, and validate before the request.

- A parameter outside the list is refused locally with a message naming the
  endpoint that *can* express it. `category` on `machines/` suggests
  `physicalmachinesview/`.
- Values for the memory and thread parameters are parsed into integers before
  they leave the process; a human unit is converted, never forwarded.
- The allow-list is checked against a recorded live probe. When C3 gains or
  removes support, a test fails rather than a query silently changing meaning.

## Consequences

- A build fails loudly and early instead of cataloguing the wrong machines.
- The client carries a small amount of server knowledge that must be
  maintained. That is deliberate: the knowledge already exists, it is just
  currently implicit in the server code.
- Units are part of the user interface (`--memory-gte 64GiB`), and the
  conversion is tested: `64GiB`, `64 GiB`, `64G`, `68719476736`.
