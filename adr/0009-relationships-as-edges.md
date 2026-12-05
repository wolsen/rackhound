# 0009 - Relationships are edges with a kind registry

- Status: Accepted

## Context

Machines are related in several ways: one hosts another, a node belongs to a
chassis, machines are peers, a spare replaces a failed unit, a cable connects
two ports. C3 records three kinds (`hosts`, `supported_by`, `peer_of`) in
`PhysicalMachineRelation`. Local knowledge includes more.

Hard-coding the kinds as an enum means every new relationship is a schema
migration and a release.

## Decision

Store relationships as directed edges with a kind registry.

- `link_kind(key, label, inverse_key, symmetric)` is data. New kinds are rows,
  not code changes.
- `machine_link(machine_id, related_machine_id, kind, ...)` stores one edge per
  fact. For symmetric kinds (`peer_of`, `same_platform`) the edge is stored
  once.
- For directed kinds the inverse is derived, never stored twice. `hosts` and
  `hosted_by` are the same fact seen from either end; a query joins through
  `inverse_key` instead of duplicating rows.
- Every edge records `source` and `bundle_id`, so a C3 relation is
  distinguishable from a locally known cabling fact.
- The C3 adapter maps `relation_type` verbatim into the registry.

## Consequences

- "What is inside this chassis?" and "what does this host support?" are queries
  over one table.
- A relation removed upstream is removed by rebuilding that bundle, not by an
  ad-hoc delete.
- Unregistered kinds are rejected at write time, which keeps the registry
  honest without blocking new kinds.
