# Contributing to rackhound

Thanks for taking a look. Issues and pull requests are both useful, and so are
plain reports about data that surprised you.

## Ways to help

- Report a machine or device that the catalog gets wrong, with the source you
  expected to say otherwise.
- Send a ledger row that does not ingest.
- Improve a query, a message, or a test.
- Fix something in the documentation that confused you.

You do not need to write code to contribute. A report that says "this machine
shows four NICs but has two cards" is worth its weight.

## Before you start

- Python 3.10 or newer.
- [uv](https://docs.astral.sh/uv/) for dependency management.
- `just` if you want the shortcuts. `uv run ...` works without it.
- A C3 session ID only if you are building a catalog. Most changes do not need
  one.

## Set up

```console
$ git clone git@github.com:wolsen/rackhound.git
$ cd rackhound
$ just setup          # or: uv sync --extra dev
$ just test           # or: uv run pytest
$ just lint           # or: uv run ruff check src tests && uv run mypy src
```

Enable the commit-message hook once per checkout:

```console
$ git config --local core.hooksPath hooks
```

It checks the commit format and trailer order described below. It runs before
the commit is created, so a malformed message is cheap to fix.

## Building a catalog

You only need this when changing the build, the schema, or an ingest path.

```console
$ export RACKHOUND_SESSION_ID="<your C3 session cookie>"
$ uv run python -m rackhound.build \
    --profile profiles/default.toml \
    --device-ledger /path/to/devices.csv \
    --out /tmp/rackhound-catalog.sqlite \
    --progress plain
```

Keep `--max-machines` small while iterating, and let the response cache do its
job. `--refresh` forces a revalidation when you actually want fresh data.

A catalog under `/tmp` is fine for testing. Do not commit one, a dump, a cache,
or a session file; they carry serials and site layout.

## Where the code lives

```text
src/rackhound/sources/c3.py   HTTP adapter. One verb, pinned host, no retries on auth
src/rackhound/build.py        build pipeline and report parsing
src/rackhound/ingest/         CSV and JSONL ledger readers
src/rackhound/queries.py      structured flags to SQL
src/rackhound/schema.sql      the catalog schema
src/rackhound/dump.py         the human-readable JSONL export
src/rackhound/mcp/            the MCP server (AGPL, separate distribution)
packaging/rackhound-mcp/      build metadata for that distribution
tests/                        pytest suite, with recorded shapes
adr/                          design decisions
```

Read the ADR that covers the area before changing its behaviour. If a change
contradicts an existing decision, write a new ADR rather than quietly editing
the old one. The index is in [`adr/README.md`](adr/README.md).

## Two distributions

The core wheel is GPL-3.0-only and excludes `rackhound/mcp`. The MCP server is
AGPL-3.0-only and ships as `rackhound-mcp`, built from
`packaging/rackhound-mcp/`. Keep the version in both `pyproject.toml` files the
same, and give every file under `src/rackhound/mcp/` an
`SPDX-License-Identifier: AGPL-3.0-only` header. `just wheels` builds both;
install them together to check that the namespace split works.

## Tests

Run the whole suite before opening a pull request:

```console
$ uv run pytest
$ uv run ruff check src tests
$ uv run mypy src
```

Tests use a small catalog built in a fixture, so they do not need a session or
the network. The MCP tests talk to the server over the SDK's in-memory
transport, so they need no port either. If you add a query, add a test with a machine that should match
and one that should not. If you change the schema, update the fixture and the
schema version at the same time.

## Continuous integration

Every pull request runs `.github/workflows/ci.yml`:

- ruff, the format check and mypy;
- the test suite with coverage, printed to the job log and the step summary;
- a coverage comparison. The base branch is checked out into a worktree, its
  tests run the same way, and the pull request fails if total coverage falls
  more than two points below it. A missing baseline (the base branch did not
  run) is reported and skipped, not failed;
- a snap build. CI stages the fixture catalog from `tests/conftest.py` with
  `scripts/ci_catalog.py`, because the real one needs a C3 session that CI must
  not have.

If the repository has a `SNAPCRAFT_STORE_CREDENTIALS` secret, the revision is
published to the hidden branch `latest/edge/pr-<number>`. Install it with:

```console
$ snap install rackhound --channel=latest/edge/pr-123
```

Without the secret the snap is built but not uploaded, which is the case for
pull requests from forks.

## Commits

Commits follow [Conventional Commits](https://www.conventionalcommits.org/):
`type(scope): description`, for example `fix(query): count cards, not ports`.

Every commit is signed and carries a DCO sign-off. Work written with a model
also carries an `Assisted-by` trailer above the sign-off:

```text
feat(query): add a rack filter

Match a placement's rack and location nodes of kind rack.

Assisted-by: <model name>
Signed-off-by: Your Name <you@example.com>
```

The model name is the bare name, without a provider prefix or quantization
suffix. If two models wrote parts of a commit, add one `Assisted-by` per model.
The hook checks the shape; only you know which model was involved.

Signing uses SSH keys. A key that is not listed in your host's
`gpg.ssh.allowedSignersFile` produces commits that look signed but do not
verify. `git log --show-signature` should say "Good signature".

## Pull requests

- Keep the change focused. A schema change and a README rewrite are two
  pull requests.
- Say what you ran. "Tested with a 200-machine build against C3" is more useful
  than "tests pass".
- Do not include generated catalogs, dumps, caches, or credentials.
- For a new filter, show one query that matches and one that should not.

## Reporting a bug

Include:

- `rackhound version` and the output of `rackhound status`.
- The exact command, with any credential removed.
- What you expected, and what happened.
- If it involves a specific machine, its canonical ID is enough. Do not paste
  `secure_id`, serials, or a session cookie.

If the problem looks like a security issue, contact the maintainers privately
rather than opening a public issue.

## License

By contributing, you agree that your work is licensed under the same terms as
the part you changed: GPL-3.0-only for the catalog and CLI, AGPL-3.0-only for
`src/rackhound/mcp/`.
