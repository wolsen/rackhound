# 0025 - Location filters follow the source's hierarchy

- Status: Accepted

## Context

Deployment planning needs "everything in this datacenter" and, ideally,
"everything in this rack".

What C3 exposes through the lab-resource endpoint is a datacenter name and a
`LocationUnit` triple of `frame`, `shelf` and `partition`. The database also has
a `rack_mount` relationship, but the REST serializer does not expose it, so a
rack identifier and rack-unit position are not reachable through the API.

A local placement ledger can supply a rack and a unit position, and the machine
itself carries a free-text `location_name` such as `Taipei - QA Lab` or
`TOR5-DH3`.

## Decision

Three filters, each with a defined source, rather than one overloaded one.

- `--datacenter NAME` (alias `--dc`) matches the lab resource's datacenter or a
  location subtree rooted at that name. It does not parse `location_name` to
  guess a datacenter: `Taipei - QA Lab` stays a location, not a datacenter.
- `--rack NAME` matches a placement's rack or a location of kind `rack`. Those
  rows come from a local ledger today, because the API does not expose them.
- `--location TEXT` is a substring match over the datacenter, rack, frame,
  shelf, slot and the machine's own location name. It is the escape hatch for
  the data C3 does have.
- A name that cannot be placed in the hierarchy stays `unknown` (ADR-0010); a
  filter simply does not match it.

## Consequences

- `--datacenter TEL-L10` works for machines with a linked lab resource and
  returns nothing for machines that only have a free-text location. `--location
  Taipei` is the correct query for those, and the difference is visible rather
  than papered over.
- `--rack` returns nothing on a C3-only catalog. Once a scan ledger carries rack
  and unit, the same flag starts answering, with no query change.
- Using a frame identifier such as `F12` is a `--location` query, not `--rack`,
  which keeps "rack" meaning the thing the site calls a rack.
