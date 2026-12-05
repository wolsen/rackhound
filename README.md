# rackhound

Offline catalog and query tool for datacentre machines.

`rackhound` answers questions like *"which servers in TOR3 have at least 64 GiB of
memory, 32 CPU threads and two NVMe drives?"* from a SQLite catalog that ships
with the snap. It does not talk to the network at run time: the catalog is
built when the snap is built (see `adr/0019-catalog-built-at-snap-build-time.md`).

```console
$ rackhound find --category server --threads 32 --memory 64GiB \
      --media nvme --nvme 2 --nic 2 --gpu 1 --datacentre TOR3
$ rackhound find --cpu 32 --memory 64 --nic connectx7 --nic bluefield2
$ rackhound show 202410-35902
$ rackhound status
$ rackhound dump --out ~/.cache/rackhound/dump
```

## Install

```console
$ uv tool install .
```

The runtime needs no service, no daemon and no database server: the catalog is a
single SQLite file read with Python's stdlib `sqlite3`.

## Building the catalog

The catalog is generated at snap build time, not by the installed CLI:

```console
$ RACKHOUND_SESSION_ID=... python -m rackhound.build \
      --profile profiles/default.toml \
      --device-ledger devices.csv \
      --out ~/.local/share/rackhound/catalog.sqlite
```

`scripts/build_catalog.py` is the entry point used by the snap build. It accepts
the same arguments and writes the catalog into the snap's data directory. See
`adr/0019-catalog-built-at-snap-build-time.md`.

The session cookie is a **live login** and is only used during the build. It is
read from `RACKHOUND_SESSION_ID` or a `0600` file, is never written to the
catalog, and is never printed. See `adr/0001-session-cookie-authentication.md`.

## Build phases

The build reports what it is doing in terms of the job, not the endpoint:

| Phase | What it is doing | Cost |
| --- | --- | --- |
| Discovering machines | Selecting machines that match the profile | Paginated |
| Reading machine details | Inventory: label, location, architecture, status | One call per 100 machines |
| Locating machines | Rack, frame, shelf, PDU and switch placement | One call per 100 machines |
| Collecting device information | Device summaries, memory and CPU from submitted test runs | One call per 100 machines |
| Building the catalog | Deriving rows, deduplicating, canonicalizing names | Local |
| Collecting detailed device data | Per-machine report contents: disks, DIMMs, GPUs, threads | One request per machine |
| Reading relationships and ports | Opt-in extras (`relations`, `ports`) | One request per machine each |
| Importing local ledgers | Your own device, link and placement files | Local |

### What device information is collected

| Class | Source | Notes |
| --- | --- | --- |
| Storage (`storage`) | Full reports | `DISK` entries; capacity and media still come from your ledger |
| RAID (`raid`) | Full reports | Container class, never counted as a drive |
| USB (`usb`) | Full reports | Excluded from storage censuses |
| Network (`network`) | Both | Vendor, model, PCI IDs; `wireless` is a subsystem |
| GPUs and accelerators | Both | `PROCESSING ACCELERATOR` and discrete `VIDEO` devices |
| Display controllers | Both | BMC video is `video`/`display`, not a GPU |
| Audio, board | Summary | Vendor and model |
| DIMMs, CPU cores/threads | Full reports | Per-slot layout and per-socket counts |

### Machine names

There is no reliable hostname field. What exists is:

- `device_id` — Testflinger's device identifier, historically migrated from the
  lab resource's hostname. On some machines it is a real hostname
  (`devastator`); on others it is just the canonical ID or empty.
- `canonical_label` — a label for the hardware *configuration*, not a hostname.

Both are stored as found and shown by `find` and `show`. `--host` matches
either one as a substring, and full-text search includes them. A local ledger
may supply `device_id` for machines C3 does not name. The catalog never
invents a hostname by guessing from other fields.

Disks, RAID members and USB are only in the full report. A summary gives
vendor, model and identifier; a full report adds bus, interface and PCI IDs,
and for GPUs and NICs it lets `--gpu` and `--nic` count them.

`--reports` controls the last two C3 steps:

- `none` — no report data. Memory and thread counts stay unknown, so
  `--memory` and `--threads` match nothing.
- `summary` — memory and CPU per machine. Cheap; enough for `--memory`.
- `full` — additionally one download per machine, which is the only source of
  CPU thread counts, DIMM layout, and the disk/RAID/USB device list. Required
  for `--threads`.

Disks still cannot be classified as NVMe or rotational from the report: C3
records them as SCSI devices with no media flag. That classification comes from
your local device ledger.

## Querying

Device flags take a class count, a model pattern, or a pattern with a floor
(`model=N`). Numbers are minimums; text is a case- and punctuation-insensitive
match on vendor and model. Repeated patterns are ANDed, so each must be present:

```console
$ rackhound find --cpu 32 --memory 64 --nic connectx7 --nic bluefield2
$ rackhound find --nic 4 --nic connectx6=2     # 4 NICs, 2 of them ConnectX-6
$ rackhound find --gpu a100 --nvme pm9a3
$ rackhound find --device bluefield2
```

A bare `--memory` number means GiB. `--cpu` is an alias for `--threads`.

Counts are PCI network **functions**, not physical cards: a four-port card is
four devices.

`--provisioning-port` selects machines with a recorded switch port. That means
the machine can be provisioned, *not* that it can reach the internet or a peer:

```console
$ rackhound find --nic 2 --provisioning-port
```

Reachability is only reported when a local scan proves it, as a connectivity
check with a target name:

```json
{"record":"connectivity","canonical_id":"202612-39833","target":"internet",
 "ok":true,"method":"curl","latency_ms":12.5,"as_of":"2026-12-04"}
```

```console
$ rackhound find --reaches internet --reaches gpu-fabric
```

Repeated targets are ANDed. On a C3-only catalog `--reaches` returns nothing:
the report has no network state, and a switch port is not evidence of egress.
The report also has no per-NIC link state or speed; nominal capability is in the
model string (`ConnectX-6`, `25/10GE`).

## Locations

```console
$ rackhound find --datacentre TEL-L10
$ rackhound find --rack R12
$ rackhound find --location F12
```

`--datacentre` uses the lab resource's datacentre (or a location subtree);
`--location` is a substring match over datacentre, rack, frame, shelf, slot and
the machine's own location name.

C3 does **not** expose a rack through its API. It provides a datacentre and a
`frame`/`shelf`/`partition` triple, so on a C3-only catalog `--rack` returns
nothing and a frame is found with `--location F12`. Rack rows appear as soon as
a local placement ledger supplies them.


The runtime CLI is read-only and has one HTTP verb removed from the codebase
entirely: there is no sync command (ADR-0004).

| Command | Purpose |
| --- | --- |
| `find` | Filter machines by category, architecture, CPU, memory, device models, location, text |
| `show` | Everything known about one machine, top to bottom |
| `status` | Catalog age, build metadata, counts and data-quality findings |
| `dump` | Write a stably ordered JSONL dump for `rg`, `jq`, `git diff` |
| `sql` | Read-only SQL escape hatch |
| `browse` | Serve the catalog read-only with Datasette, when installed |

`find --sql` and `sql` both set `PRAGMA query_only` on the connection, so a
typo cannot modify the catalog.

## Layout

```text
adr/                 architecture decisions, one file per decision
hooks/               git commit-msg validation (trailers, conventional commits)
scripts/             snap build entry points
src/rackhound/       package
  sources/c3.py      the C3 adapter: GET-only, host-pinned, paginated
  build.py           build-time catalog generation
  ingest/            device/link ledgers (CSV and JSONL)
  queries.py         structured flags to SQL
tests/               unit and integration tests with recorded fixtures
```

## Development

```console
$ just setup       # uv sync with dev extras
$ just test        # pytest
$ just lint        # ruff + mypy
```

## Signing

Every commit is SSH-signed and carries a DCO sign-off with an `Assisted-by`
trailer naming the model that wrote it (ADR-0018). The signing key must exist in
the host's `allowed_signers` file; see `hooks/README.md`.
