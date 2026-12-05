# 0030 - The MCP server is a separate AGPL distribution

- Status: Accepted

## Context

Agents need to query the catalog, and the Model Context Protocol is the common
way to give them tools. The server that speaks MCP can listen on a network,
which puts it under the AGPL's section 13, while the catalog builder and the
`rackhound` CLI are GPL-3.0-only (ADR-0016).

Putting both licences in one distribution would make the whole artifact AGPL.
Two distributions keep each artifact honest.

## Decision

- The code lives at `src/rackhound/mcp/`, inside the `rackhound` package, so
  there is one source tree and one test run.
- The core wheel (`rackhound`, GPL-3.0-only) excludes `rackhound/mcp`.
- `rackhound-mcp` (AGPL-3.0-only) ships only `rackhound/mcp`, depends on
  `rackhound` at runtime, and is built from `packaging/rackhound-mcp/`.
  Building it is build metadata in a folder with no source; the package layout
  itself stays `rackhound.mcp`.
- `import rackhound.mcp` works when both wheels are installed. A core-only
  install fails that import, and `rackhound mcp serve` says to install the
  add-on rather than raising a traceback.
- Both wheels are built together with `just wheels`, and the version is bumped
  in both `pyproject.toml` files at the same time.
- The snap ships both, so the snap is an AGPL-3.0-only artifact and its licence
  field says so.
- Every file under `rackhound/mcp` carries an
  `SPDX-License-Identifier: AGPL-3.0-only` header.

## Consequences

- A user who installs only `rackhound` has a GPL-3.0-only program and no
  network service.
- The MCP SDK and its HTTP stack (`starlette`, `uvicorn`) are installed only
  with the add-on, not in a plain CLI install.
- Uninstalling one distribution leaves the other's files in place, as with any
  namespace-sharing plugin.
- A networked, modified build of the server must offer its source to remote
  users. The public repository satisfies that for an unmodified build.
