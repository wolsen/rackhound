# rackhound-mcp

A read-only [Model Context Protocol](https://modelcontextprotocol.io/) server for
a `rackhound` catalog. It lets an agent ask which machines exist, what they
contain, and where they are, without SQL and without network access.

The code is part of the [rackhound repository](https://github.com/wolsen/rackhound)
and is built from the same source tree; this package ships only
`rackhound.mcp`. The core catalog and CLI stay `GPL-3.0-only`; this server is
`AGPL-3.0-only` because it can listen on a network.

## Install

```console
$ uv tool install rackhound-mcp
```

That pulls in `rackhound` and the MCP SDK. A catalog must already exist, either
from the `rackhound` snap or a local build.

## Run

As a local stdio server, for a client that launches it:

```console
$ rackhound-mcp            # same as --transport stdio
```

As an HTTP service (bearer tokens are mandatory):

```console
$ rackhound-mcp --transport http --host 127.0.0.1 --port 8010
```

Token file, `~/.config/rackhound/mcp.tokens`, mode `0600`:

```toml
[tokens.laptop]
token = "a long random string"
sql = false

[tokens.workstation]
token = "another long random string"
sql = true
```

Every request needs `Authorization: Bearer <token>`. The SQL escape hatch is
registered only when `--sql` (or `RACKHOUND_MCP_SQL=1`) is set, and a token with
`sql = false` cannot call it even then.

## Tools

| Tool | What it does |
| --- | --- |
| `find_machines` | Filter by hardware minimums, place and text |
| `machine_detail` | Everything about one machine, without serial numbers |
| `catalog_status` | Build time, age, counts, data issues |
| `locations` | The location tree with readable paths |
| `device_summary` | Device models and how many machines carry them |
| `run_sql` | One read-only statement, when enabled |

Every result carries `catalog_built_at` and `age_days`. The catalog is a
snapshot in a snap, so age is a fact to report, not an error.

## Licence

AGPL-3.0-only. See [LICENSE](LICENSE).
