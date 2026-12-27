"""Two loaders of one source: the second is refused and told who holds it. Offline."""

from __future__ import annotations

import io
import json
import threading
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake_sync, source_lock
from equity.lake_sync import LockedError, Store, push
from tests.test_lake_sync import FakeBucket

SRC = "xx.made_up.liens"
T0 = datetime(2026, 1, 10, tzinfo=UTC)


class Bucket(FakeBucket):
    """Storage as it documents itself: x-upsert false refuses a file that exists."""

    def __init__(self) -> None:
        super().__init__()
        self.one = threading.Lock()

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        with self.one:
            key = url.rpartition("/object/lake/")[2]
            if headers.get("x-upsert") == "false" and key in self.objects:
                body = io.BytesIO(b'{"statusCode":"409","error":"Duplicate"}')
                raise urllib.error.HTTPError(url, 400, "Bad Request", {}, body)  # type: ignore[arg-type]
            return super().__call__(method, url, data, headers)


@pytest.fixture
def store() -> Store:
    return Store(transport=Bucket(), sleep=lambda _: None, log=lambda _: None)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def test_a_second_loader_is_refused_and_told_who(store: Store) -> None:
    lock = source_lock.take(store, SRC, "refresh 812", now=lambda: at(0))
    with pytest.raises(LockedError, match="being loaded by refresh 812"):
        source_lock.take(store, SRC, "hand load", now=lambda: at(1))
    source_lock.take(store, "xx.other.liens", "hand load", now=lambda: at(1))
    source_lock.release(store, lock)
    assert source_lock.take(store, SRC, "hand load", now=lambda: at(1)).number == 2


@pytest.mark.parametrize("lapsed_first", [False, True])
def test_of_many_at_once_exactly_one_gets_it(store: Store, lapsed_first: bool) -> None:
    if lapsed_first:
        source_lock.take(store, SRC, "died", now=lambda: at(-9))
    gate = threading.Barrier(8)

    def load(n: int) -> bool:
        gate.wait()
        try:
            source_lock.take(store, SRC, f"loader {n}", now=lambda: at(0))
        except LockedError:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(load, range(8))) == 1


def test_a_lapsed_lock_is_lost_and_its_holder_finds_out(store: Store) -> None:
    old = source_lock.take(store, SRC, "slept", hours=1, now=lambda: at(0))
    old = source_lock.renew(store, old, hours=1, now=lambda: at(0.9))
    source_lock.check(store, old, now=lambda: at(1.5))
    with pytest.raises(LockedError, match="no longer holds"):
        source_lock.renew(store, old, now=lambda: at(2))
    new = source_lock.take(store, SRC, "next", now=lambda: at(2))
    with pytest.raises(LockedError, match="next has it"):
        source_lock.check(store, old, now=lambda: at(2))
    source_lock.release(store, old)  # late, and it does not free the new holder's lock
    source_lock.check(store, new, now=lambda: at(2))


def test_hold_gives_the_source_up_even_after_a_failure(store: Store) -> None:
    with pytest.raises(RuntimeError, match="load failed"), source_lock.hold(store, SRC, "a"):
        raise RuntimeError("load failed")
    with source_lock.hold(store, SRC, "b") as lock:
        assert lock.number == 2


def test_another_storage_error_is_not_taken_for_a_lock(store: Store) -> None:
    def broken(*_: object) -> bytes:
        raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b"invalid key"))  # type: ignore[arg-type]

    with pytest.raises(urllib.error.HTTPError):
        source_lock.create(Store(transport=broken), "k", b"")
    with pytest.raises(ValueError, match="bad source name"):
        source_lock.current(store, "../x")


def build(lake: Path, data: bytes, finished: bool = True) -> Path:
    src = lake / SRC
    (src / "party").mkdir(parents=True, exist_ok=True)
    (src / "party" / "00000.parquet").write_bytes(data)
    if finished:
        (src / "_counts.json").write_text("{}")
    return src


def stored(store: Store) -> bytes:
    return store.download(f"{SRC}/party/00000.parquet")


def test_push_refuses_a_source_another_loader_is_storing(store: Store, tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    src = build(a, b"first", finished=False)
    assert push(store, a, holder="loader a", keep_locks=True).locked == []
    build(b, b"other")
    r = push(store, b, holder="loader b", prune_finished=True)
    assert "being loaded by loader a" in r.locked[0] and (r.uploaded, r.pruned) == (0, [])
    assert stored(store) == b"first" and (b / SRC / "party" / "00000.parquet").exists()
    build(a, b"first, whole")  # the same loader goes on, and gives the source up when finished
    assert push(store, a, holder="loader a", keep_locks=True).locked == []
    assert not (src / lake_sync.LOCK).exists()
    assert push(store, b, holder="loader b").locked == [] and stored(store) == b"other"
    assert not any(lake_sync.LOCK in k for k in store.transport.objects)  # type: ignore[attr-defined]


def test_push_stops_when_its_lock_lapsed_and_another_loaded_since(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    clock = [T0]
    monkeypatch.setattr(source_lock, "_now", lambda: clock[0])
    monkeypatch.setattr(source_lock.take, "__defaults__", (3.0, lambda: clock[0]))
    monkeypatch.setattr(source_lock.renew, "__defaults__", (3.0, lambda: clock[0]))
    monkeypatch.setattr(source_lock.check, "__defaults__", (lambda: clock[0],))
    build(a, b"first", finished=False)
    push(store, a, holder="loader a", keep_locks=True)
    clock[0] = at(4)
    build(a, b"second", finished=False)
    assert push(store, a, holder="loader a", keep_locks=True).locked == []  # nobody came: go on
    clock[0] = at(8)
    build(b, b"other")
    push(store, b, holder="loader b")
    build(a, b"stale")
    assert "was taken by loader b" in push(store, a, holder="loader a").locked[0]
    assert stored(store) == b"other"


def test_mirror_deletes_nothing_without_the_lock(store: Store, tmp_path: Path) -> None:
    build(tmp_path, b"new")
    store.upload(f"{SRC}/party/00000.parquet", b"new")
    store.upload(f"{SRC}/_counts.json", b"{}")
    store.upload(f"{SRC}/old/00001.parquet", b"old")
    source_lock.take(store, SRC, "loader b")
    r = push(store, tmp_path, only=frozenset({SRC}), mirror=True, holder="loader a")
    assert r.locked and not r.deleted and store.download(f"{SRC}/old/00001.parquet") == b"old"


def test_the_command_locks_only_when_asked(
    store: Store,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    build(tmp_path, b"x")
    monkeypatch.setattr(lake_sync, "Store", lambda **_: store)
    source_lock.take(store, SRC, "loader b")
    args = ["--lake", str(tmp_path), "push", "--only", SRC]
    monkeypatch.setenv("LAKE_LOCKS", "1")
    monkeypatch.setenv("GITHUB_RUN_ID", "812")
    assert lake_sync.main(args) == 1
    assert "not stored: " in capsys.readouterr().out
    monkeypatch.delenv("LAKE_LOCKS")
    assert lake_sync.main(args) == 0
    assert json.loads(store.download(f"_locks/{SRC}/00000001.json"))["holder"] == "loader b"
