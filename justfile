set shell := ["bash", "-euo", "pipefail", "-c"]

# List recipes.
default:
    @just --list

# Install development dependencies into .venv.
setup:
    uv sync --extra dev

# Run the test suite.
test *ARGS:
    uv run pytest {{ARGS}}

# Run the linters.
lint:
    uv run ruff check src tests
    uv run ruff format --check src tests
    uv run mypy src

# Apply formatting.
format:
    uv run ruff format src tests
    uv run ruff check --fix src tests

# Build both wheels (core GPL-3.0-only, MCP server AGPL-3.0-only).
wheels:
    rm -rf dist
    uv build --wheel --out-dir dist
    uv build --wheel --out-dir dist packaging/rackhound-mcp

# Build the catalog from a profile (needs RACKHOUND_SESSION_ID).
# Example: just build-catalog profiles/default.toml
build-catalog profile:
    uv run python -m rackhound.build --profile {{profile}}

# Answer the original question against a local catalog.
find *ARGS:
    uv run rackhound find {{ARGS}}

# Show catalog age and data-quality findings.
status:
    uv run rackhound status

# Write a human-readable JSONL dump of the catalog.
dump *ARGS:
    uv run rackhound dump {{ARGS}}
