"""The C3 source adapter.

Read-only by construction: this module can build exactly one HTTP verb. There
is no ``method`` argument anywhere, redirects are not followed, the cookie is
attached only to the pinned origin, and authentication cannot be retried
(ADR-0001, ADR-0004).
"""

from __future__ import annotations

import json
import lzma
import random
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from rackhound.sources import allowlist
from rackhound.sources.allowlist import ParamError
from rackhound.sources.cache import HttpCache


class C3Error(RuntimeError):
    """Any failure talking to C3."""


class C3AuthError(C3Error):
    """The session ID is missing, expired or rejected."""


class C3AccessError(C3Error):
    """The session is valid but this account may not read the resource."""


class C3NotFound(C3Error):
    """The resource does not exist."""


class C3ServerError(C3Error):
    """C3 returned a server error after retries."""


class C3BadRequest(C3Error):
    """C3 rejected the request."""


_DEAD_SESSION = (
    "the C3 session ID is expired or rejected. Log in to "
    "https://certification.canonical.com/me/ in a private window and copy the "
    "`sessionid` cookie into RACKHOUND_SESSION_ID (or "
    "~/.config/rackhound/session with mode 0600)"
)

_RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass
class C3Client:
    base_url: str
    session_id: str = field(repr=False)
    timeout: float = 30.0
    page_limit: int = 200
    max_retries: int = 3
    sleep: Callable[[float], None] = time.sleep
    user_agent: str = "rackhound/0.1 (+build)"
    cache: HttpCache | None = None

    _http: httpx.Client = field(init=False, repr=False)
    requests: int = field(init=False, default=0)
    cache_hits: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        origin = urlsplit(self.base_url)
        if origin.scheme not in ("http", "https") or not origin.netloc:
            raise C3Error(f"invalid base URL: {self.base_url!r}")
        if not 1 <= self.page_limit <= 200:
            raise C3Error("page_limit must be between 1 and 200")
        self._http = httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout,
            follow_redirects=False,
            headers={
                "Cookie": f"sessionid={self.session_id}",
                "Accept": "application/json",
                "User-Agent": self.user_agent,
            },
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> C3Client:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- request plumbing ---------------------------------------------------

    def _get(
        self,
        endpoint: str,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        params = dict(params or {})
        allowlist.validate(endpoint, params.keys())

        target = self.base_url + path
        origin = urlsplit(target)
        pinned = urlsplit(self.base_url)
        if (origin.scheme, origin.netloc) != (pinned.scheme, pinned.netloc):
            # Defence in depth: a caller cannot smuggle the cookie elsewhere.
            raise C3Error(f"refusing to send credentials to {target!r}")

        key = self.cache.key(path, params) if self.cache else None
        entry = self.cache.load(key) if (self.cache and key) else None
        if entry is not None and self.cache is not None and self.cache.fresh(entry):
            self.cache_hits += 1
            return json.loads(entry.body)

        extra_headers: dict[str, str] = {}
        if entry is not None:
            if entry.etag:
                extra_headers["If-None-Match"] = entry.etag
            if entry.last_modified:
                extra_headers["If-Modified-Since"] = entry.last_modified

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.requests += 1
            try:
                response = self._http.get(
                    path,
                    params=params,  # type: ignore[arg-type]
                    headers=extra_headers,
                )
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    self._backoff(attempt)
                    continue
                raise C3ServerError(f"request failed: {exc}") from exc

            status = response.status_code
            if status == 304 and entry is not None and self.cache and key:
                self.cache.touch(key, entry=entry)
                self.cache_hits += 1
                return json.loads(entry.body)
            if status in (301, 302, 303, 307, 308):
                raise C3AuthError(f"redirected, not followed; {_DEAD_SESSION}")
            if status == 401:
                raise C3AuthError(_DEAD_SESSION)
            if status == 403:
                raise C3AccessError(
                    f"this account may not read the requested resource ({path})"
                )
            if status == 404:
                raise C3NotFound(f"not found: {path}")
            if status >= 500:
                body = response.text[:200]
                if "invalid literal for int" in body:
                    raise ParamError(
                        "the server rejected a numeric filter; values must be "
                        "integers (memory in bytes, thread counts as digits)"
                    )
                if status in _RETRY_STATUS and attempt < self.max_retries:
                    self._backoff(attempt)
                    continue
                raise C3ServerError(
                    f"{status} from {path} after {self.max_retries + 1} attempts"
                )
            if status == 429 and attempt < self.max_retries:
                self._backoff(attempt)
                continue
            if status >= 300:  # pragma: no cover - defensive
                raise C3Error(f"unexpected {status} from {path}")
            if status == 400:
                raise C3BadRequest(f"400 from {path}: {response.text[:200]}")
            if status >= 300:  # pragma: no cover - defensive
                raise C3Error(f"unexpected {status} from {path}")

            if self.cache and key:
                self.cache.store(
                    key,
                    response.content,
                    etag=response.headers.get("ETag"),
                    last_modified=response.headers.get("Last-Modified"),
                )
            try:
                return response.json()
            except json.JSONDecodeError as exc:
                raise C3Error(f"non-JSON response from {path}") from exc

        raise C3ServerError(f"request failed: {last_error}")  # pragma: no cover

    def _backoff(self, attempt: int) -> None:
        delay = min(30.0, 0.5 * (2**attempt))
        self.sleep(delay * (0.5 + random.random()))

    # -- public reads -------------------------------------------------------

    def get_page(
        self,
        endpoint: str,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> object:
        return self._get(endpoint, path, params)

    def paginate(
        self,
        endpoint: str,
        path: str,
        params: Mapping[str, object] | None = None,
        *,
        max_items: int | None = None,
        on_total: Callable[[int], None] | None = None,
    ) -> Iterator[dict[str, object]]:
        """Yield rows from a list endpoint using offset pagination only.

        ``on_total`` receives the server's ``count`` as soon as the first page
        reports it. That is what lets a caller show a percentage and a
        meaningful estimate instead of an open-ended counter.
        """

        offset = 0
        seen = 0
        limit = self.page_limit
        while True:
            page_params = dict(params or {})
            page_params.update(
                {"pagination": "limitoffset", "limit": limit, "offset": offset}
            )
            payload = self._get(endpoint, path, page_params)
            if isinstance(payload, dict):
                rows = payload.get("results")
                total = payload.get("count")
            else:
                rows = payload
                total = None

            # `/api/v2/linked-labresources/` returns `results` as an object
            # keyed by canonical_id, not as an array (ADR-0002).
            if isinstance(total, int) and on_total is not None:
                on_total(total if max_items is None else min(total, max_items))

            if isinstance(rows, dict):
                keyed = []
                for key, value in rows.items():
                    if not isinstance(value, dict):
                        raise C3Error(f"unexpected row shape from {path}")
                    item = dict(value)
                    item.setdefault("canonical_id", key)
                    keyed.append(item)
                rows = keyed

            if not isinstance(rows, list):
                raise C3Error(f"unexpected page shape from {path}")

            for row in rows:
                if not isinstance(row, dict):
                    raise C3Error(f"unexpected row shape from {path}")
                yield row
                seen += 1
                if max_items is not None and seen >= max_items:
                    return

            if len(rows) < limit:
                return
            if isinstance(total, int) and offset + len(rows) >= total:
                return
            offset += limit

    def fetch_report(self, report_id: int) -> object:
        """Download one full submitted report as JSON.

        The wire format is ``json_slim``: a plain database read on the server,
        so it touches neither Swift nor a per-machine secret. The response is
        xz compressed.
        """

        path = f"/api/v2/submissions/{report_id}/download/"
        params = {"type": "json_slim"}
        key = self.cache.key(path, params) if self.cache else None
        entry = self.cache.load(key) if (self.cache and key) else None
        if entry is not None and self.cache is not None and self.cache.fresh(entry):
            self.cache_hits += 1
            return self._parse_report(report_id, entry.body)

        extra_headers: dict[str, str] = {}
        if entry is not None:
            if entry.etag:
                extra_headers["If-None-Match"] = entry.etag
            if entry.last_modified:
                extra_headers["If-Modified-Since"] = entry.last_modified

        self.requests += 1
        response = self._http.get(path, params=params, headers=extra_headers)
        if response.status_code == 304 and entry is not None and self.cache and key:
            self.cache.touch(key, entry=entry)
            self.cache_hits += 1
            return self._parse_report(report_id, entry.body)
        if response.status_code in (301, 302, 303, 307, 308):
            raise C3AuthError(f"redirected, not followed; {_DEAD_SESSION}")
        if response.status_code == 401:
            raise C3AuthError(_DEAD_SESSION)
        if response.status_code in (403, 404):
            raise C3NotFound(f"report {report_id} is not downloadable")
        if response.status_code >= 400:
            raise C3ServerError(
                f"{response.status_code} downloading report {report_id}"
            )

        body = response.content
        if self.cache and key:
            self.cache.store(
                key,
                body,
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
            )
        return self._parse_report(report_id, body)

    @staticmethod
    def _parse_report(report_id: int, body: bytes) -> object:
        if body[:6] == b"\xfd7zXZ\x00":
            try:
                body = lzma.decompress(body)
            except lzma.LZMAError as exc:
                raise C3Error(f"report {report_id} is not valid xz") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise C3Error(f"report {report_id} is not JSON") from exc

    def check(self) -> None:
        """Prove the session can read the selection endpoint."""

        self.get_page(
            allowlist.VIEW,
            "/api/v2/physicalmachinesview/",
            {"limit": 1, "pagination": "limitoffset"},
        )
