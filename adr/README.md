# Architecture Decision Records

This directory records notable architecture decisions for this repository.

## Index

| #    | Title                                                        | Status   | Superseded by |
| ---- | ------------------------------------------------------------ | -------- | ------------- |
| [0001](0001-session-cookie-authentication.md) | Session-cookie authentication, build time only | Accepted | — |
| [0002](0002-openapi-is-advisory.md) | The OpenAPI document is advisory | Accepted | — |
| [0003](0003-endpoint-parameter-allow-list.md) | Per-endpoint parameter allow-list, probe-verified | Accepted | — |
| [0004](0004-read-only-by-construction.md) | Read-only by construction | Accepted | — |
| [0005](0005-name-and-identity.md) | Name and identity rules | Accepted | — |
| [0006](0006-source-neutral-schema.md) | Source-neutral catalog schema; sources are adapters | Accepted | — |
| [0007](0007-interchange-format.md) | Interchange is typed JSONL, with a CSV device ledger | Accepted | — |
| [0008](0008-retain-raw-records.md) | Retain raw source records; derive the relational view | Accepted | — |
| [0009](0009-relationships-as-edges.md) | Relationships are edges with a kind registry | Accepted | — |
| [0010](0010-location-tree.md) | Location hierarchy is a tree queried with CTEs | Accepted | — |
| [0011](0011-devices-are-model-and-instance.md) | Devices are a model plus instances; media is not bus | Accepted | — |
| [0012](0012-report-scoped-hardware-facts.md) | Memory, CPU and DIMM facts are report-scoped | Accepted | — |
| [0013](0013-bounded-requests-and-staleness.md) | Bounded requests, provenance and a staleness guard | Deprecated | [0029](0029-catalog-age-is-reported.md) |
| [0014](0014-catalog-engine.md) | SQLite is the catalog engine; the benchmark is evidence | Accepted | — |
| [0015](0015-catalog-is-confidential.md) | The local catalog copy is confidential | Accepted | — |
| [0016](0016-distribution-and-portability.md) | Distribution and portability | Accepted | — |
| [0017](0017-inspection-surfaces.md) | Inspection surfaces: SQLite plus a derived dump | Accepted | — |
| [0018](0018-commit-provenance.md) | Commit provenance and git identity | Accepted | — |
| [0019](0019-catalog-built-at-snap-build-time.md) | The catalog is built at snap build time | Accepted | — |
| [0020](0020-arch-canonicalization.md) | Architecture names are canonicalized on write | Accepted | — |
| [0021](0021-query-flags-name-facts.md) | Query flags name the fact, not the comparison | Accepted | — |
| [0022](0022-build-progress.md) | The build reports progress and an estimate | Accepted | — |
| [0023](0023-machine-names.md) | Machine names are recorded as found | Accepted | — |
| [0024](0024-device-type-filters.md) | Device filters accept a count or a model pattern | Accepted | — |
| [0025](0025-location-filters.md) | Location filters follow the source's hierarchy | Accepted | — |
| [0027](0027-nic-card-counts.md) | NIC counts are cards derived from PCI addresses | Accepted | — |
| [0028](0028-response-cache.md) | Source responses are cached on the build host | Accepted | — |
| [0029](0029-catalog-age-is-reported.md) | Catalog age is reported, never refused | Accepted | — |
| [0030](0030-mcp-server-is-a-separate-distribution.md) | The MCP server is a separate AGPL distribution | Accepted | — |
| [0031](0031-mcp-is-read-only-and-token-gated.md) | The MCP server is read-only and token-gated on a network | Accepted | — |

## Conventions

- One file per decision, named `NNNN-<adr-name>.md` (e.g. `0001-session-cookie-authentication.md`),
  where `NNNN` is a zero-padded, incrementing number.
- Keep each ADR concise: Context, Decision, Consequences.
- Statuses: `Accepted`, `Deprecated`. An ADR is `Accepted` once its PR merges.
- A `Deprecated` ADR sets exactly one of: `Superseded by: NNNN` (when replaced by
  a newer ADR) or `Deprecation reason: <why>` (when retired without a successor).
  The superseding ADR carries a symmetric `Supersedes: NNNN`.
- Add a row to the index above when creating a new ADR; fill `Superseded by` only
  once the ADR is deprecated by a successor.
- Dates are not tracked here; git history is the record.

## References

- [Michael Nygard's ADR template](https://github.com/joelparkerhenderson/architecture-decision-record)
- [ADR GitHub Organization](https://adr.github.io/)
