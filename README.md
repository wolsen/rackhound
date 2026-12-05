# rackhound

Find the machine you need without clicking through an inventory site.

rackhound keeps a local copy of a datacenter's hardware inventory in a SQLite
file. You can ask it questions offline, as often as you like, and get an answer
in milliseconds.

```console
$ rackhound find --cpu 32 --memory 64 --nic 2x2
```

That asks for a server with 32 CPU threads, at least 64 GiB of RAM, and two
network cards with two ports each. Add `--nic connectx7` and it narrows to
machines carrying that card.

The catalog is built when the snap is built, using data from Canonical's
certification site (C3) plus any hardware scans you supply. The installed tool
is read-only and makes no network requests.

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [Searching](#searching)
- [What the catalog knows](#what-the-catalog-knows)
- [Building the catalog](#building-the-catalog)
- [Keeping data private](#keeping-data-private)
- [Giving an agent access](#giving-an-agent-access)
- [Commands](#commands)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)

## Install

On Ubuntu, install the snap. It carries a catalog built when the revision was
published, so there is nothing to fetch afterwards:

```console
$ sudo snap install rackhound
```

From source, install the package and build a catalog once:

```console
$ uv tool install git+https://github.com/wolsen/rackhound.git
```

The source install has no catalog. Build one (see [Building the
catalog](#building-the-catalog)) or point `RACKHOUND_DB_PATH` at one you
already have.

Either way there is no service, no daemon, and no database server. The whole
store is one SQLite file, read with Python's standard library.

## Quick start

```console
$ rackhound status
$ rackhound find --category server --threads 32 --memory 64GiB
$ rackhound show 202410-35902
```

`status` tells you how old the catalog is and whether it found any problems in
the data. `find` lists matching machines. `show` prints a summary of one
machine: what it is, where it lives, and which NICs, disks, GPUs and memory it
has, grouped by model rather than listed device by device. Show it by canonical
ID or by name: `rackhound show 202311-32290` and `rackhound show hidon` print
the same machine.

Both commands print text by default and take `--format json`, `jsonl` or (for
`find`) `csv` when you want the full record. Every format reports the catalog's
build time and age.

## Searching

Filters are minimums, and you can combine as many as you need.

```console
$ rackhound find --category server --arch amd64 --cpu 32 --memory 64
$ rackhound find --datacenter TEL-L10 --rack R12
$ rackhound find --text "PowerEdge R760"
```

Device flags accept a count, a model pattern, or both:

```console
$ rackhound find --nic 2                       # at least two network cards
$ rackhound find --nic connectx7               # some card matching connectx7
$ rackhound find --nic 4 --nic connectx6=2     # 4 cards, 2 of them ConnectX-6
$ rackhound find --gpu a100 --nvme pm9a3
```

NIC counts are physical cards, not PCI functions. `NxM` means N cards with at
least M ports each:

```console
$ rackhound find --nic 2x2      # two cards, two ports per card
$ rackhound find --nic 2x4      # two cards, four ports per card
```

Patterns ignore case and punctuation, so `connectx7`, `ConnectX-7` and
`connect-x-7` all match. Repeated patterns are ANDed: every one has to be
present, though not necessarily on the same card.

Two small conveniences: `--cpu` is an alias for `--threads`, and a bare
`--memory` number means GiB.

Use `--format json` (or `jsonl`, `csv`) when feeding another tool.

## What the catalog knows

| Class | Where it comes from |
| --- | --- |
| CPU model, cores, threads | Submitted test reports |
| Memory total, DIMM layout | Reports and DMI records |
| Storage, RAID, USB devices | Full reports, plus your scan ledger |
| Network cards and GPUs | Reports, plus your scan ledger |
| Datacentre, frame, shelf | C3 lab resources |
| Rack and unit position | Placement ledger |
| Relationships | C3 relations and your own links |
| Hostnames | Best effort, see below |

Some honest limits:

- **Storage media is your data.** C3 reports disks as SCSI, without saying
  whether a drive is NVMe or spinning. That classification only exists in a
  local scan ledger.
- **No link state or egress.** A NIC record tells you the card exists and how
  many ports it has. It does not say whether a cable is plugged in, what speed
  it negotiated, or whether the machine can reach anything.
- **Rack is usually missing.** C3 exposes a datacenter and a frame/shelf/
  partition triple. Racks and unit positions come from your placement ledger;
  until then, `--rack` has nothing to match.
- **Hostnames are unreliable.** `device_id` is Testflinger's identifier,
  sometimes a hostname and sometimes just the canonical ID. `--host` searches
  it and the configuration label, and the catalog never invents a name.

These gaps are deliberate. A filter that guessed would be worse than one that
returns nothing.

## Building the catalog

Builds run on a machine with access to C3, not on the machine running the
queries. The entry point is separate from the installed CLI on purpose.

```console
$ export RACKHOUND_SESSION_ID="<the sessionid cookie from C3>"
$ python -m rackhound.build \
    --profile profiles/default.toml \
    --device-ledger devices.csv \
    --out ~/.local/share/rackhound/catalog.sqlite
```

The session ID is a live login, so treat it like one. It is read from the
environment or a `0600` file and never written to the catalog.

A build moves through a few phases: discovering machines, reading their
details, locating them, collecting device information from report summaries,
then optionally downloading each full report for disks, DIMMs and thread
counts. `--reports summary` is usually enough; `--reports full` is the only way
to get CPU thread counts. `--reports none` skips report data entirely.

Responses are cached for 24 hours under `~/.cache/rackhound/http`, so a rebuild
does not re-fetch everything. `--cache-ttl` is in minutes, `--refresh`
revalidates, and `--no-cache` turns the cache off.

### Building the snap

The snap looks for a catalog at `build/catalog.sqlite` first. If it is there,
the pack reuses it; otherwise it runs the build. That makes packaging changes
quick to test without re-fetching the fleet each time:

```console
$ RACKHOUND_SESSION_ID="<cookie>" uv run python -m rackhound.build \
    --out build/catalog.sqlite --max-machines 20 --reports none
$ snapcraft pack --use-lxd
```

`build/` is gitignored, and the staged catalog is checked against the current
schema version before it is copied into the snap. Delete the file to build a
fresh one; pass `RACKHOUND_CATALOG=/path/to/catalog.sqlite` to use another.

## Keeping data private

The catalog is a map of a datacenter: machine serials, rack positions, and what
is inside each box. It is created `0600` and should stay that way.

- No machine secrets are stored. In particular, `secure_id` is never written to
  the catalog or to a dump.
- `rackhound dump` writes a human-readable copy for `rg`, `jq` and `git diff`,
  with an explicit column allow-list. Raw source records are never exported.
- The response cache holds the same kind of material as the catalog and is kept
  private for the same reason.
- Do not commit catalogs, dumps or caches. They are in `.gitignore`, but the
  rule matters more than the file.

## Giving an agent access

`rackhound-mcp` exposes the catalog as read-only MCP tools, so an assistant can
answer "find me a server with two ConnectX-7 cards" without writing SQL. It is a
separate package with its own licence (ADR-0030).

### Install

The snap already contains the server and a catalog:

```console
$ sudo snap install rackhound
```

From a checkout, the add-on is the `rackhound.mcp` package in this repository:

```console
$ git clone git@github.com:wolsen/rackhound.git
$ cd rackhound
$ uv sync --extra dev
$ export RACKHOUND_DB_PATH=~/.local/share/rackhound/catalog.sqlite
```

Check that the server starts before wiring it into anything:

```console
$ snap run rackhound.rackhound-mcp --help     # snap
$ uv run rackhound-mcp --help                 # checkout
```

### Local, over stdio

Standard input/output is the default and the simplest form: the client starts
the server, it opens no socket, and it reads the catalog that ships with the
snap. Point the client at the command.

With OpenCode, add it from the project that should use it, or with `--global`
for every project:

```console
$ opencode mcp add rackhound --global -- snap run rackhound.rackhound-mcp
$ opencode mcp list
```

`mcp list` should show `rackhound` as connected. The same thing by hand in
`opencode.jsonc` (project) or `~/.config/opencode/opencode.jsonc` (global):

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "rackhound": {
        "type": "local",
        "command": ["snap", "run", "rackhound.rackhound-mcp"]
      }
    }
  }
}
```

For a checkout the command is
`["uv", "run", "--directory", "/path/to/rackhound", "rackhound-mcp"]`, and if
the catalog is not in the default place add its path:

```jsonc
"environment": { "RACKHOUND_DB_PATH": "/path/to/catalog.sqlite" }
```

OpenCode prefixes tool names with the server, so the agent sees
`rackhound_find_machines` and friends (or `tools.rackhound.find_machines` under
Code Mode). Try:

```text
Which machines have at least two ConnectX-7 cards and 512 GiB of memory?
Include the catalog's build time and age in the answer.
```

### Shared, over HTTP

Run one daemon and let several people or agents use it. This form always
requires a bearer token, written `0600`. For the snap, the daemon reads it from
`$SNAP_COMMON`:

```console
$ printf '[tokens.laptop]\ntoken = "%s"\nsql = false\n' "$(openssl rand -hex 24)" \
    | sudo tee /var/snap/rackhound/common/mcp.tokens >/dev/null
$ sudo chmod 600 /var/snap/rackhound/common/mcp.tokens
$ sudo snap start rackhound.rackhound-mcp-http
```

For a source install, write `~/.config/rackhound/mcp.tokens` the same way and
run `rackhound-mcp --transport http --host 127.0.0.1 --port 8010`.

Then point OpenCode at the URL. The token stays in the environment, never in
the config file:

```console
$ export RACKHOUND_MCP_TOKEN="<the token from the file>"
```

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "rackhound": {
        "type": "remote",
        "url": "http://127.0.0.1:8010/mcp",
        "oauth": false,
        "headers": {
          "Authorization": "Bearer {env:RACKHOUND_MCP_TOKEN}"
        }
      }
    }
  }
}
```

`opencode mcp list` should show `rackhound` connected. A request without the
token gets `401`, and the server refuses to bind without a token file, loopback
or not.

### What the agent gets

| Tool | What it does |
| --- | --- |
| `find_machines` | Filter by hardware minimums, place and text |
| `machine_detail` | One machine, by canonical ID or name |
| `catalog_status` | Build time, age, counts, data issues |
| `locations` | The location tree with readable paths |
| `device_summary` | Device models and how many machines carry them |

Every result carries `catalog_built_at` and `age_days`, and serial numbers are
stripped. `run_sql` is not registered by default; add `--sql` (or
`RACKHOUND_MCP_SQL=1`) and set `sql = true` on a token to expose it.

If you serve a modified build to other people, the AGPL asks you to offer them
the source.

## Commands

| Command | What it does |
| --- | --- |
| `find` | Filter machines by hardware, location and text |
| `show` | Show one machine, by canonical ID or name |
| `status` | Catalog age, build metadata, counts and data issues |
| `dump` | Write a stably ordered JSONL tree for text tools |
| `sql` | Run one read-only SQL query |
| `browse` | Serve the catalog with Datasette, if installed |
| `mcp serve` | Serve the catalog over MCP (`rackhound-mcp` does the same) |

The catalog ships inside the snap, so its age is the age of the installed
revision. `status` and every machine result report the build time, and
`snap refresh` (or `snap refresh --hold`) is the way to change it. The database
is opened read-only and with `PRAGMA query_only`, so a stray statement cannot
change it.

## Development

```console
$ just setup
$ just test
$ just lint
```

The code is under `src/rackhound`. The parts worth knowing:

```text
sources/c3.py    the C3 adapter: GET only, pinned host, paginated
build.py         build-time catalog generation
ingest/          CSV and JSONL ledgers
queries.py       flags to SQL
schema.sql       the catalog schema
mcp/             the MCP server (AGPL; ships as rackhound-mcp)
provenance.py    build time and age, shared by every surface
export.py        the redaction allow-list
```

`just wheels` builds both distributions.

Design decisions live in [`adr/`](adr/README.md). Read the relevant one before
changing how the schema or a filter behaves.

## Contributing

Bug reports, data-shape reports and pull requests are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md) for setup, tests and commit rules.

## License

The catalog and the `rackhound` CLI are GPL-3.0-only (ADR-0016). The MCP server
is AGPL-3.0-only (ADR-0030), because it can accept network connections. The
snap ships both, so the snap is AGPL-3.0-only. The full texts are in
[LICENSE](LICENSE) and
[packaging/rackhound-mcp/LICENSE](packaging/rackhound-mcp/LICENSE).
