"""On-disk cache for source API responses.

The catalog is rebuilt often while iterating, and every build used to re-fetch
the same pages and reports. Responses are cached per request key, with a TTL and
ETag/Last-Modified revalidation so a warm build makes almost no requests.

The cache holds the same confidential material as the catalog (ADRs 15 and 28):
it is created 0700 with 0600 files, lives in the cache directory, and is never
inside the repository.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CacheEntry:
    body: bytes
    stored_at: float
    etag: str | None = None
    last_modified: str | None = None


class HttpCache:
    def __init__(
        self,
        directory: Path,
        ttl: float,
        *,
        refresh: bool = False,
        clock=time.time,
    ) -> None:
        self.directory = Path(directory)
        self.ttl = ttl
        self.refresh = refresh
        self.clock = clock
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with contextlib.suppress(OSError):  # filesystem without chmod
            self.directory.chmod(0o700)
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(path: str, params: Mapping[str, object] | None) -> str:
        values: Mapping[str, object] = params if params is not None else {}
        query = "&".join(f"{name}={values[name]}" for name in sorted(values))
        return hashlib.sha256(f"GET {path}?{query}".encode()).hexdigest()

    def _paths(self, key: str) -> tuple[Path, Path]:
        return self.directory / f"{key}.meta.json", self.directory / f"{key}.body"

    def load(self, key: str) -> CacheEntry | None:
        if self.refresh:
            return None
        meta_path, body_path = self._paths(key)
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
            body = body_path.read_bytes()
        except (OSError, ValueError):
            return None
        return CacheEntry(
            body=body,
            stored_at=float(meta.get("stored_at", 0)),
            etag=meta.get("etag"),
            last_modified=meta.get("last_modified"),
        )

    def fresh(self, entry: CacheEntry) -> bool:
        return self.clock() - entry.stored_at <= self.ttl

    def store(
        self,
        key: str,
        body: bytes,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> None:
        meta_path, body_path = self._paths(key)
        for path, data in (
            (body_path, body),
            (
                meta_path,
                json.dumps(
                    {
                        "stored_at": self.clock(),
                        "etag": etag,
                        "last_modified": last_modified,
                    }
                ).encode(),
            ),
        ):
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_bytes(data)
            temporary.chmod(0o600)
            os.replace(temporary, path)

    def touch(self, key: str, *, entry: CacheEntry) -> None:
        """Record a successful revalidation without rewriting the body."""

        meta_path, _body = self._paths(key)
        meta_path.write_text(
            json.dumps(
                {
                    "stored_at": self.clock(),
                    "etag": entry.etag,
                    "last_modified": entry.last_modified,
                }
            ),
            encoding="utf-8",
        )
        meta_path.chmod(0o600)
