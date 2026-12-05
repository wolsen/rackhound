# 0013 - Bounded requests, provenance and a staleness guard

- Status: Accepted

## Context

The catalog is a snapshot. Nothing in it is live, so a stale catalog is
indistinguishable from a current one unless age is recorded and checked.

The source API has footguns: `limit=0` means "one hundred million rows", the
selection view emits several rows per machine, and per-machine endpoints cost
one request each.

## Decision

- Paginate with `pagination=limitoffset`, `limit` between 1 and 200, and stop
  when a page is short. Follow neither `next` URLs nor redirects.
- Batch enrichment with `canonical_id__in` in chunks of at most 100.
- Per-machine endpoints (`relations`, `ports`, full `json_slim` reports) are
  opt-in build flags with an explicit cap and pacing, because each one is a
  request.
- Every build writes a `build_run` row with the profile, filters, counts and
  error, and a `source_bundle` row with its origin and content hash.
- `status` reports catalog age from the build metadata. `find`, `show` and
  `dump` refuse to present a catalog older than seven days without
  `--allow-stale`.
- Retries use bounded attempts with jittered exponential backoff; a 4xx is not
  retried, and an authentication failure is not retried at all.

## Consequences

- A build is reproducible and auditable: which filters produced which counts.
- A six-month-old snap cannot quietly answer as if current.
- The cap makes the cost of "thorough" visible: a flag is a decision, not a
  hidden default.
