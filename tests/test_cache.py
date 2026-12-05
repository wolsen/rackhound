"""The response cache avoids re-fetching during iteration."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from rackhound.sources import allowlist
from rackhound.sources.c3 import C3Client
from rackhound.sources.cache import HttpCache


def make(handler, **kwargs) -> C3Client:
    client = C3Client(
        base_url="https://c3.example",
        session_id="secret",
        sleep=lambda _seconds: None,
        **kwargs,
    )
    client._http.close()
    client._http = httpx.Client(
        base_url="https://c3.example",
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
        headers={"Cookie": "sessionid=secret", "Accept": "application/json"},
    )
    return client


def page(rows=1) -> dict:
    return {"count": rows, "results": [{"i": n} for n in range(rows)]}


def test_second_read_is_served_from_cache(tmp_path: Path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json=page(), headers={"ETag": '"v1"'})

    client = make(handler, cache=HttpCache(tmp_path, ttl=60))
    first = client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    second = client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    assert first == second
    assert calls["n"] == 1
    assert client.requests == 1
    assert client.cache_hits == 1


def test_expired_entry_revalidates_with_etag(tmp_path: Path):
    calls = {"n": 0}
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        seen.append(request.headers.get("If-None-Match"))
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, json=page(), headers={"ETag": '"v1"'})

    client = make(handler, cache=HttpCache(tmp_path, ttl=-1))
    client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    again = client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    assert again == page()
    assert calls["n"] == 2
    assert seen == [None, '"v1"']
    assert client.cache_hits == 1


def test_refresh_skips_the_cached_body(tmp_path: Path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json=page(calls["n"]))

    cache = HttpCache(tmp_path, ttl=3600)
    client = make(handler, cache=cache)
    client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")

    cache.refresh = True
    refreshed = client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    assert refreshed["count"] == 2
    assert calls["n"] == 2


def test_cache_entries_are_private(tmp_path: Path):
    cache = HttpCache(tmp_path / "http", ttl=60)
    key = cache.key("/api/v2/x/", {"b": 2, "a": 1})
    cache.store(key, json.dumps({"ok": True}).encode(), etag='"x"')
    assert (tmp_path / "http").stat().st_mode & 0o777 == 0o700
    for path in (tmp_path / "http").iterdir():
        assert path.stat().st_mode & 0o777 == 0o600


def test_cache_key_ignores_parameter_order():
    first = HttpCache.key("/api/v2/x/", {"a": 1, "b": 2})
    second = HttpCache.key("/api/v2/x/", {"b": 2, "a": 1})
    assert first == second
