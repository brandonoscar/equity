"""Cloudflare R2 object storage for the shared search index, over Cloudflare's REST API.

R2 charges nothing for downloads, so the index export (about 34 GB, pulled by every machine
that needs it) lives here instead of the Supabase lake bucket, whose egress is billed. The
lake itself stays in Supabase.

Where the index lives is set in config/index_store.yaml. The API token (account permission
"Workers R2 Storage Write", or Read for a machine that only pulls: a token for one bucket's
objects works only with R2's S3 API, not this one) comes from CLOUDFLARE_API_TOKEN.
When it is unset, requests go out with a placeholder that a proxy which injects the token, as in
the cloud session, replaces.

API (developers.cloudflare.com/api/resources/r2/subresources/buckets/subresources/objects):
GET and PUT /accounts/{account}/r2/buckets/{bucket}/objects/{key} (PUT takes at most 300 MB;
index parts are at most 40 MB), and GET .../objects?prefix=&delimiter=/&cursor= to list.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from equity.lake_sync import Body, Transport, urllib_transport

API = "https://api.cloudflare.com/client/v4"
CONFIG = Path("config/index_store.yaml")
MAX_PUT_BYTES = 300_000_000


@dataclass
class R2Store:
    account: str
    bucket: str
    token: str | None = None
    transport: Transport = urllib_transport
    retries: int = 5
    sleep: Callable[[float], None] = time.sleep
    log: Callable[[str], None] = field(default=print)
    pace: Callable[[], None] = field(default=lambda: None)  # called before every request

    def _url(self, key: str = "") -> str:
        base = f"{API}/accounts/{self.account}/r2/buckets/{self.bucket}/objects"
        return f"{base}/{urllib.parse.quote(key, safe='/')}" if key else base

    def _call(self, method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
        auth = {"Authorization": f"Bearer {self.token or 'proxy-injected'}", **headers}
        for attempt in range(self.retries + 1):
            self.pace()
            try:
                return self.transport(method, url, data, auth)
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 401, 403, 404) or attempt == self.retries:
                    raise  # a missing key or a refused token does not get better by retrying
                self.log(f"retry {method} {url}: {exc}")
            except OSError as exc:
                if attempt == self.retries:
                    raise
                self.log(f"retry {method} {url}: {exc}")
            self.sleep(2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def upload(self, key: str, data: bytes | Path) -> None:
        size = data.stat().st_size if isinstance(data, Path) else len(data)
        if size > MAX_PUT_BYTES:
            raise ValueError(f"{key}: {size:,} bytes is over the API's {MAX_PUT_BYTES:,} limit")
        self._call("PUT", self._url(key), data, {"Content-Type": "application/octet-stream"})

    def download(self, key: str) -> bytes:
        return self._call("GET", self._url(key), None, {})

    def list_all(self, prefix: str) -> dict[str, tuple[int, str]]:
        """{key: (size, eTag)} of every object whose key starts with prefix. The eTag is the MD5
        of what was uploaded."""
        found: dict[str, tuple[int, str]] = {}
        cursor = ""
        while True:
            q = {"prefix": prefix, "per_page": "1000"} | ({"cursor": cursor} if cursor else {})
            body = json.loads(self._call("GET", f"{self._url()}?{urllib.parse.urlencode(q)}",
                                         None, {}))  # fmt: skip
            for obj in body.get("result") or []:
                found[obj["key"]] = (int(obj.get("size") or 0), str(obj.get("etag") or ""))
            info = body.get("result_info") or {}
            cursor = info.get("cursor") or ""
            if not info.get("is_truncated") or not cursor:
                return found

    def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
        """({file name: size}, [sub-folder names]) directly under prefix, as Store.list_dir."""
        pre = prefix.rstrip("/") + "/" if prefix else ""
        files: dict[str, int] = {}
        dirs: set[str] = set()
        cursor = ""
        while True:
            q = {"prefix": pre, "delimiter": "/", "per_page": "1000"}
            if cursor:
                q["cursor"] = cursor
            body = json.loads(self._call("GET", f"{self._url()}?{urllib.parse.urlencode(q)}",
                                         None, {}))  # fmt: skip
            for obj in body.get("result") or []:
                files[obj["key"][len(pre) :]] = int(obj.get("size") or 0)
            info = body.get("result_info") or {}
            dirs.update(d[len(pre) :].rstrip("/") for d in info.get("delimited") or [])
            cursor = info.get("cursor") or ""
            if not info.get("is_truncated") or not cursor:
                return files, sorted(dirs)


def index_store(config: Path = CONFIG, log: Callable[[str], None] = print) -> Any:
    """The object store the shared search index is exported to and pulled from: R2 when the
    config says so, else the Supabase lake bucket (where it was until 2026-12)."""
    cfg = yaml.safe_load(config.read_text()) if config.exists() else {}
    if (cfg or {}).get("backend") == "r2":
        return R2Store(account=str(cfg["account_id"]), bucket=str(cfg["bucket"]),
                       token=os.environ.get("CLOUDFLARE_API_TOKEN") or None, log=log)  # fmt: skip
    from equity.lake_sync import DEFAULT_URL, Store

    return Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                 key=os.environ.get("SUPABASE_SECRET_KEY") or None, log=log)  # fmt: skip
