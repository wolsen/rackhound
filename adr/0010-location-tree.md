# 0010 - Location hierarchy is a tree queried with CTEs

- Status: Accepted

## Context

Deployment planning needs to know where a machine physically is: datacenter,
room, rack, frame, shelf, and sometimes a U position. C3 supplies a flat
`location_name` plus lab-resource fields (`frame`, `shelf`, `partition`,
`pdu_*`, `switch_*`). A local scan may supply a rack and a unit height.

The same physical name can mean different things at different depths ("frame 3"
in two datacenters), so a flat string cannot be joined reliably.

## Decision

Model locations as a self-referencing tree.

- `location(id, name, kind, parent_id)` where `kind` is one of `site`,
  `datacenter`, `room`, `rack`, `frame`, `shelf`, `unit`, `unknown`.
- `placement` attaches a machine to a location and carries the flat
  lab-resource fields (PDU, outlet, switch, port) alongside the tree node.
- Traversals use recursive CTEs: "everything below this datacenter" is one
  query, and so is the rack fill.
- A location name that cannot be parsed into a kind is stored as `unknown` with
  its raw name, rather than dropped or guessed.

## Consequences

- Rack fill and "machines in this datacenter" are correct even when names
  repeat across datacenters.
- The tree may be shallow for C3-only data (datacenter plus a flat name); that
  is acceptable and explicit. A later parser can split the flat name without
  re-fetching, because the raw record is retained (ADR-0008).
- Recursive CTEs are supported by the SQLite version shipped with the target
  Python (3.45 here), so no closure table is needed.
