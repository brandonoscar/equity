"""The R2 store for the shared search index: requests it makes, retries, listing, config, and
copying an export between stores (offline, with a fake transport)."""

from __future__ import annotations

import hashlib
import io
import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from equity.r2_store import API, MAX_PUT_BYTES, R2Store, index_store
from equity.search_index import SHARE_PREFIX, copy_index


class Fake:
    def __init__(self, replies: list[Any] | None = None) -> None:
        self.calls: list[tuple[str, str, Any, dict[str, str]]] = []
        self.replies = list(replies or [])

    def __call__(self, method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        self.calls.append((method, url, data, headers))
        reply = self.replies.pop(0) if self.replies else b""
        if isinstance(reply, BaseException):
            raise reply
        return bytes(reply)


def _store(fake: Fake, token: str | None = "tok") -> R2Store:  # noqa: S107
    return R2Store(account="acct", bucket="equity-index", token=token, transport=fake,
                   sleep=lambda _s: None, log=lambda _m: None)  # fmt: skip


def _http(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))  # type: ignore[arg-type]


def test_upload_and_download_use_the_objects_endpoint_with_a_bearer_token() -> None:
    fake = Fake([b"{}", b"PARQUET"])
    s = _store(fake)
    s.upload("_search_index/names/data_0.parquet", b"abc")
    assert s.download("_search_index/names/data_0.parquet") == b"PARQUET"
    put, get = fake.calls
    base = f"{API}/accounts/acct/r2/buckets/equity-index/objects/_search_index/names/"
    assert put[:3] == ("PUT", base + "data_0.parquet", b"abc")
    assert put[3]["Authorization"] == "Bearer tok"
    assert get[:2] == ("GET", base + "data_0.parquet")


def test_without_a_token_the_proxy_placeholder_is_sent() -> None:
    fake = Fake([b"x"])
    _store(fake, token=None).download("k")
    assert fake.calls[0][3]["Authorization"] == "Bearer proxy-injected"


def test_a_missing_object_is_not_retried_but_a_server_error_is() -> None:
    fake = Fake([_http(404)])
    with pytest.raises(urllib.error.HTTPError):
        _store(fake).download("_search_index/manifest.json")
    assert len(fake.calls) == 1
    fake = Fake([_http(500), OSError("reset"), b"ok"])
    assert _store(fake).download("k") == b"ok"
    assert len(fake.calls) == 3


def test_an_upload_over_the_api_limit_is_refused_before_sending(tmp_path: Path) -> None:
    big = tmp_path / "big.bin"
    with big.open("wb") as f:
        f.truncate(MAX_PUT_BYTES + 1)
    fake = Fake()
    with pytest.raises(ValueError, match="limit"):
        _store(fake).upload("k", big)
    assert fake.calls == []


def test_list_dir_pages_through_the_cursor_and_splits_files_from_folders() -> None:
    page1 = {"result": [{"key": "_search_index/manifest.json", "size": 10}],
             "result_info": {"is_truncated": True, "cursor": "c1",
                             "delimited": ["_search_index/names/"]}}  # fmt: skip
    page2 = {"result": [], "result_info": {"is_truncated": False,
                                           "delimited": ["_search_index/owners/"]}}  # fmt: skip
    fake = Fake([json.dumps(page1).encode(), json.dumps(page2).encode()])
    files, dirs = _store(fake).list_dir("_search_index")
    assert files == {"manifest.json": 10} and dirs == ["names", "owners"]
    assert "prefix=_search_index%2F" in fake.calls[0][1] and "delimiter=%2F" in fake.calls[0][1]
    assert "cursor=c1" in fake.calls[1][1]


def test_index_store_follows_the_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.lake_sync import Store

    cfg = tmp_path / "index_store.yaml"
    cfg.write_text("backend: supabase\n")
    assert isinstance(index_store(cfg), Store)
    assert isinstance(index_store(tmp_path / "missing.yaml"), Store)
    cfg.write_text("backend: r2\naccount_id: acct\nbucket: equity-index\n")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    s = index_store(cfg)
    assert isinstance(s, R2Store)
    assert (s.account, s.bucket, s.token) == ("acct", "equity-index", "t")


def test_the_checked_in_config_is_valid() -> None:
    s = index_store(Path("config/index_store.yaml"))
    assert hasattr(s, "upload") and hasattr(s, "download")


def test_copy_index_moves_every_part_adds_hashes_and_writes_the_manifest_last() -> None:
    class Mem:
        def __init__(self) -> None:
            self.objects: dict[str, bytes] = {}
            self.order: list[str] = []

        def upload(self, key: str, data: bytes) -> None:
            self.objects[key] = data
            self.order.append(key)

        def download(self, key: str) -> bytes:
            return self.objects[key]

    src, dst = Mem(), Mem()
    src.upload(f"{SHARE_PREFIX}/names/data_0.parquet", b"n0")
    src.upload(f"{SHARE_PREFIX}/owners/data_0.parquet", b"o0")
    src.upload(f"{SHARE_PREFIX}/manifest.json", json.dumps(
        {"exported_at": "x", "tables": {"names": ["data_0.parquet"],
                                         "owners": ["data_0.parquet"]}}).encode())  # fmt: skip
    assert copy_index(src, dst, log=lambda _m: None) == 2
    assert dst.order[-1] == f"{SHARE_PREFIX}/manifest.json"
    m = json.loads(dst.objects[f"{SHARE_PREFIX}/manifest.json"])
    assert m["sha256"]["names/data_0.parquet"] == hashlib.sha256(b"n0").hexdigest()
    assert m["exported_at"] == "x" and dst.objects[f"{SHARE_PREFIX}/owners/data_0.parquet"] == b"o0"
