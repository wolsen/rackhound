# 0028 - Source responses are cached on the build host

- Status: Accepted

## Context

Iterating on queries or ingest rules means rebuilding the catalog repeatedly.
Each build re-fetched the same selection pages, machine details and report
downloads, which is slow and discourteous to a shared service: some endpoints
make live calls to GitHub or object storage on the server side.

The catalog is built on one host (ADR-0019), so a per-host response cache is a
natural fit.

## Decision

Cache source responses on disk during builds.

- The key is the request: `GET`, path, and sorted query parameters.
- The TTL is expressed in **minutes**, because the useful scale is hours. The
  default is 1440 minutes (one day); a cached response within the TTL is served
  without a request.
- Stale entries are revalidated with `If-None-Match` / `If-Modified-Since`.
  A 304 refreshes the timestamp and reuses the body, so politeness does not cost
  correctness.
- `--refresh` bypasses the TTL and revalidates everything; `--no-cache` neither
  reads nor writes; `--cache-dir` and `--cache-ttl` override the defaults.
- The cache lives under `~/.cache/rackhound/http` (or the snap's cache), is
  created `0700`, and every entry is `0600`. It holds the same confidential
  material as the catalog and is never inside the repository (ADR-0015).
- The installed CLI never reads the cache: it is a build-time optimisation.
- The build records `http_requests` and `http_cache_hits` in its counts, so a
  warm build is visibly different from a cold one.

## Consequences

- A warm rebuild of the same profile makes almost no requests and finishes in
  the time it takes to write SQLite.
- A cached response can be up to the TTL old. That is bounded and visible, and
  the catalog already records when it was built.
- Deleting the cache directory is always safe; the next build is cold.
- A release build should start from a clean cache, or use `--refresh`, so a
  shipped catalog never mixes an old page with a new one.
