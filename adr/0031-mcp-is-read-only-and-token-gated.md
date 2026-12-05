# 0031 - The MCP server is read-only and token-gated on a network

- Status: Accepted

## Context

An agent with a tool that writes is an agent that can damage a lab. The
catalog is a snapshot and the CLI is read-only by construction (ADR-0004).
The MCP server should inherit that, not weaken it.

The server can also be shared over HTTP, where the catalog is as sensitive as
the file itself: serials, lab layout, and every machine the builder could see.

## Decision

- Every tool the server exposes is read-only. There is no tool that changes
  the catalog or contacts a source.
- The SQL escape hatch is off by default for stdio. Over HTTP it is registered
  only when SQL is enabled, and each token decides whether it may be used.
- Tools are advertised with `readOnlyHint: true`, `destructiveHint: false`,
  `idempotentHint: true` and `openWorldHint: false`.
- The HTTP transport always requires a bearer token from a `0600` TOML file.
  It refuses to bind without one, loopback or not.
- Responses pass through one redaction module (`rackhound.export`), which drops
  serial numbers. The dump and the JSON surfaces use the same rule.
- The server reports `catalog_built_at` and `age_days` on every result, and its
  instructions tell the caller to include them (ADR-0029).
- The stdio transport opens no socket: a client launches it, and anything that
  can run it can already run `rackhound find`.

## Consequences

- An agent cannot install software, reserve a machine, or change a row.
- A leaked URL without a token returns 401 and nothing else.
- The SQL tool is a conscious, per-token widening, not a default.
- Serial numbers never leave the process, in any transport.
