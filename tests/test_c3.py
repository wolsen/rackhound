"""The HTTP layer is GET-only, host-pinned, paginated and redacted."""

from __future__ import annotations

import json
import lzma

import httpx
import pytest

from rackhound.sources import allowlist
from rackhound.sources.allowlist import ParamError
from rackhound.sources.c3 import (
    C3AccessError,
    C3AuthError,
    C3Client,
    C3Error,
    C3ServerError,
)


def make(handler, **kwargs) -> C3Client:
    client = C3Client(
        base_url="https://c3.example",
        session_id="sekrit-session",
        sleep=lambda _seconds: None,
        **kwargs,
    )
    client._http.close()
    client._http = httpx.Client(
        base_url="https://c3.example",
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
        headers={"Cookie": "sessionid=sekrit-session", "Accept": "application/json"},
    )
    return client


def test_pagination_uses_offset_and_stops_on_short_page():
    calls: list[dict] = []
    rows = [{"canonical_id": str(index)} for index in range(3)]

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append(params)
        offset = int(params["offset"])
        limit = int(params["limit"])
        return httpx.Response(
            200, json={"count": 3, "results": rows[offset : offset + limit]}
        )

    client = make(handler, page_limit=2)
    collected = list(
        client.paginate(
            allowlist.MACHINES, "/api/v2/machines/", {"canonical_id__in": "a,b"}
        )
    )
    assert [row["canonical_id"] for row in collected] == ["0", "1", "2"]
    assert [call["offset"] for call in calls] == ["0", "2"]
    assert all(call["pagination"] == "limitoffset" for call in calls)
    assert calls[0]["canonical_id__in"] == "a,b"


def test_pagination_reports_the_server_count():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 7, "results": [{"i": 1}]})

    client = make(handler)
    seen: list[int] = []
    list(client.paginate(allowlist.VIEW, "/api/v2/", on_total=seen.append))
    assert seen == [7]


def test_reported_total_respects_the_item_cap():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 1000, "results": [{"i": 1}]})

    client = make(handler)
    seen: list[int] = []
    list(
        client.paginate(
            allowlist.VIEW, "/api/v2/", max_items=50, on_total=seen.append
        )
    )
    assert seen == [50]


def test_keyed_results_are_normalised():
    """linked-labresources returns results as an object keyed by canonical_id."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": {
                    "M1": {"id": 1, "role": "DUT"},
                    "M2": {"id": 2, "role": "DUT", "canonical_id": "M2"},
                },
            },
        )

    client = make(handler)
    rows = list(client.paginate(allowlist.LABRESOURCES, "/api/v2/linked-labresources/"))
    assert [row["canonical_id"] for row in rows] == ["M1", "M2"]


def test_max_items_stops_early():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 100, "results": [{"i": 1}, {"i": 2}]})

    client = make(handler, page_limit=2)
    assert (
        len(list(client.paginate(allowlist.MACHINES, "/api/v2/machines/", max_items=1)))
        == 1
    )


def test_ignored_parameter_is_refused_before_the_request():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no request should be made")

    client = make(handler)
    with pytest.raises(ParamError, match="physicalmachinesview"):
        client.get_page(allowlist.MACHINES, "/api/v2/machines/", {"category": "server"})


def test_redirect_means_dead_session():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "/login/?next=/"})

    client = make(handler)
    with pytest.raises(C3AuthError, match="session ID is expired"):
        client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")


@pytest.mark.parametrize("status", [401, 403])
def test_auth_failures_are_not_retried(status):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(status)

    client = make(handler)
    error = C3AccessError if status == 403 else C3AuthError
    with pytest.raises(error):
        client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    assert calls["n"] == 1


def test_numeric_filter_500_becomes_a_parameter_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500, text="invalid literal for int() with base 10: '64GB'"
        )

    client = make(handler)
    with pytest.raises(ParamError, match="integers"):
        client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")


def test_transient_errors_are_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"count": 0, "results": []})

    client = make(handler, max_retries=3)
    response = client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")
    assert response == {"count": 0, "results": []}
    assert calls["n"] == 3


def test_retries_are_bounded():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    client = make(handler, max_retries=1)
    with pytest.raises(C3ServerError):
        client.get_page(allowlist.VIEW, "/api/v2/physicalmachinesview/")


def test_cookie_is_never_sent_off_origin():
    client = make(lambda request: httpx.Response(200, json={}))
    with pytest.raises(C3Error, match="refusing"):
        client.get_page(allowlist.VIEW, "https://elsewhere.example/api/v2/")


def test_repr_does_not_leak_the_session():
    client = C3Client(base_url="https://c3.example", session_id="top-secret")
    try:
        assert "top-secret" not in repr(client)
    finally:
        client.close()


def test_json_slim_is_decompressed():
    payload = {"devices": [{"category": "DISK"}], "raw-devices-dmi": []}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["type"] == "json_slim"
        return httpx.Response(200, content=lzma.compress(json.dumps(payload).encode()))

    client = make(handler)
    assert client.fetch_json_slim(42) == payload
