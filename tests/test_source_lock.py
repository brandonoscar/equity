"""Two loaders of one source: the second is refused and told who holds it. Offline."""

from __future__ import annotations

import io
import json
import runpy
import sys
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


def test_a_run_takes_over_what_an_ended_run_of_its_workflow_left(store: Store) -> None:
    name = source_lock.github_holder
    source_lock.take(store, SRC, name("lake", "812", "1"))
    for other in (name("refresh", "813", "1"), name("lake", "812", "1"), "a load on x"):
        with pytest.raises(LockedError, match=r"being loaded by GitHub lake run 812\.1"):
            source_lock.take(store, SRC, other)
    assert source_lock.take(store, SRC, name("lake", "812", "2")).number == 2
    assert source_lock.take(store, SRC, name("lake", "813", "1")).number == 3


@pytest.mark.parametrize("arrived", [False, True])
def test_a_passing_error_while_taking_the_lock_is_tried_again(store: Store, arrived: bool) -> None:
    real = store.transport
    failed: list[str] = []

    def flaky(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        if headers.get("x-upsert") == "false" and not failed:
            failed.append(url)
            if arrived:  # the lock was stored and only the answer was lost
                real(method, url, data, headers)
            raise ConnectionResetError
        return real(method, url, data, headers)

    store.transport = flaky
    lock = source_lock.take(store, SRC, "loader a")
    assert failed and lock.number == 1
    source_lock.check(store, lock)


@pytest.mark.parametrize("reached_storage", [False, True])
def test_a_push_killed_while_taking_the_lock_goes_on_in_the_next(
    store: Store, tmp_path: Path, reached_storage: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    build(tmp_path, b"x")
    real = source_lock.create

    def killed(store: Store, key: str, data: bytes) -> bool:
        if reached_storage:
            real(store, key, data)
        raise KeyboardInterrupt

    monkeypatch.setattr(source_lock, "create", killed)
    with pytest.raises(KeyboardInterrupt):
        push(store, tmp_path, holder="run")
    monkeypatch.setattr(source_lock, "create", real)
    assert push(store, tmp_path, holder="run").locked == [] and stored(store) == b"x"
    last = source_lock.current(store, SRC)
    assert last and last.released


def test_a_lapsed_loader_refused_at_the_last_moment_stays_refused(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its parts may be older than what the other loader stored, also once that one is done."""
    src = build(tmp_path, b"stale")
    old = source_lock.take(store, SRC, "loader a", hours=-1)
    (src / lake_sync.LOCK).write_text(old.dump().decode())
    real = source_lock.create
    theirs: list[source_lock.Lock] = []

    def beaten(store: Store, key: str, data: bytes) -> bool:
        if not theirs:
            lock = source_lock.Lock(**{**json.loads(data), "holder": "loader b", "token": "b"})
            theirs.append(lock)
            assert real(store, key, lock.dump())
        return real(store, key, data)

    monkeypatch.setattr(source_lock, "create", beaten)
    assert "a moment ago" in push(store, tmp_path, holder="loader a").locked[0]
    source_lock.release(store, theirs[0])
    assert "was taken by loader b" in push(store, tmp_path, holder="loader a").locked[0]


def test_a_lock_asked_for_and_never_got_does_not_shut_its_loader_out(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def killed(*_: object) -> bool:
        raise KeyboardInterrupt

    build(tmp_path, b"x")
    monkeypatch.setattr(source_lock, "create", killed)
    with pytest.raises(KeyboardInterrupt):
        push(store, tmp_path, holder="loader a")
    monkeypatch.undo()
    source_lock.release(store, source_lock.take(store, SRC, "loader b"))
    assert push(store, tmp_path, holder="loader a").locked == [] and stored(store) == b"x"
    assert not (tmp_path / SRC / lake_sync.ASKED).exists()
    assert not any(lake_sync.ASKED in k for k in store.transport.objects)  # type: ignore[attr-defined]


def test_the_last_push_waits_for_a_loader_that_is_nearly_done(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build(tmp_path, b"x")
    lock = source_lock.take(store, SRC, "loader b")
    waited: list[float] = []

    def sleep(seconds: float) -> None:
        waited.append(seconds)
        source_lock.release(store, lock)

    store.sleep = sleep
    monkeypatch.setattr(lake_sync, "Store", lambda **_: store)
    monkeypatch.setenv("LAKE_LOCKS", "1")
    assert lake_sync.main(["--lake", str(tmp_path), "push", "--only", SRC]) == 0
    assert waited == [lake_sync.LOCK_WAITS[0]] and stored(store) == b"x"


def test_the_command_itself_reports_a_held_source_and_stores_the_others(
    store: Store,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """As the workflows run it, `python -m equity.lake_sync`: a refusal must not end the command."""
    source_lock.take(store, SRC, "loader b")
    build(tmp_path, b"y").rename(tmp_path / "xx.other.liens")
    build(tmp_path, b"x")
    monkeypatch.setattr(lake_sync, "Store", lambda **_: store)
    monkeypatch.setenv("LAKE_LOCKS", "1")
    monkeypatch.setattr(sys, "argv", ["lake_sync", "--lake", str(tmp_path), "push"])
    with pytest.raises(SystemExit) as end:
        runpy.run_module("equity.lake_sync", run_name="__main__")
    assert end.value.code == 1
    assert f"not stored: {SRC} is being loaded by loader b" in capsys.readouterr().out
    assert store.download("xx.other.liens/party/00000.parquet") == b"y"


def test_a_refresh_that_waited_still_judges_all_its_sources(
    store: Store,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """One source behind and one held for a moment: the first is skipped with a warning, the second
    stored. A source that stays held is not counted among the stored ones."""

    def source(lake: Path, name: str, parts: int) -> None:
        src = lake / name
        (src / "party").mkdir(parents=True)
        (src / "_parts").mkdir()
        (src / "_plan.json").write_text(json.dumps([{"day": str(i)} for i in range(3)]))
        for i in range(parts):
            (src / "party" / f"{i:05d}.parquet").write_text(f"{lake.name} {i}")
            done = {"params": {"day": str(i)}, "counts": {"party": 1}, "build": lake.name}
            (src / "_parts" / f"{i:05d}.json").write_text(json.dumps(done))
        if parts == 3:
            (src / "_counts.json").write_text(json.dumps({"party": 3}))

    counted: list[tuple[set[str], set[str]]] = []
    monkeypatch.setattr(
        lake_sync,
        "count_overtaken",
        lambda _, stored, skipped: counted.append((set(stored), set(skipped))),
    )
    theirs, ours = tmp_path / "theirs", tmp_path / "ours"
    source(theirs, "aa.behind", 3)
    push(store, theirs)
    for name, parts in (("aa.behind", 1), ("bb.held", 3), ("cc.free", 3)):
        source(ours, name, parts)
    lock = source_lock.take(store, "bb.held", "loader b")
    store.sleep = lambda _: source_lock.release(store, lock)
    monkeypatch.setattr(lake_sync, "Store", lambda **_: store)
    monkeypatch.setenv("LAKE_LOCKS", "1")
    args = ["--lake", str(ours), "push", "--mirror", "--only", "aa.behind", "bb.held", "cc.free"]
    assert lake_sync.main(args) == 0
    out = capsys.readouterr().out
    assert "waiting: bb.held" in out and "not stored: " not in out
    assert "::warning::aa.behind: skipped" in out
    assert counted.pop() == ({"bb.held", "cc.free"}, {"aa.behind"})
    source_lock.take(store, "bb.held", "loader c")
    store.sleep = lambda _: None
    assert lake_sync.main(args) == 1
    assert "not stored: bb.held" in capsys.readouterr().out
    assert counted.pop() == ({"cc.free"}, {"aa.behind"})
