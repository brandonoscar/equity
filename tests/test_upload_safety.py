"""What the review of the upload rules found (docs of 2026-12-28), one test a fault: old copies,
stopped pushes, false refusals and pushes that overlap. See also tests/test_loader_simulation.py."""

from __future__ import annotations

import contextlib
import json
import sys
import threading
import urllib.error
from collections.abc import Callable
from pathlib import Path

import pytest

from equity import lake_sync
from equity.lake_sync import pull_state, push

from .test_lake_sync import FakeBucket, make_store

SRC = "xx.made_up.recorder"
ONLY = frozenset({SRC})


def copy(root: Path, who: str, days: list[str], done: int | None = None, build: str | None = None,
         at: str = "", tables: str = "instrument") -> Path:  # fmt: skip
    """A lake folder. build=None: written by the code before this PR (no fetch ids)."""
    src = root / who / "lake" / SRC
    for t in tables.split():
        (src / t).mkdir(parents=True, exist_ok=True)
    (src / "_parts").mkdir(exist_ok=True)
    (src / "_plan.json").write_text(json.dumps([{"day": d} for d in days]))
    done = len(days) if done is None else done
    for i in range(done):
        part(src, i, days[i], who, build, tables)
    if done == len(days):
        (src / "_counts.json").write_text(json.dumps({t: done for t in tables.split()}))
    if at:
        (src / "_refreshed.json").write_text(json.dumps({"at": at, "mode": "rebuild"}))
    return src


def part(src: Path, i: int, day: str, who: str, build: str | None = None,
         tables: str = "instrument") -> None:  # fmt: skip
    for t in tables.split():
        (src / t / f"{i:05d}.parquet").write_text(f"{day} as {who} read it")
    m: dict[str, object] = {"params": {"day": day}, "counts": {t: 1 for t in tables.split()}}
    if build:
        m["build"] = build
    (src / "_parts" / f"{i:05d}.json").write_text(json.dumps(m, sort_keys=True))


def state(bucket: FakeBucket) -> dict[str, str]:
    out: dict[str, str] = json.loads(bucket.objects[f"{SRC}/_state.json"])
    return out


def data(bucket: FakeBucket, table: str = "instrument") -> list[str]:
    return [v.decode() for k, v in sorted(bucket.objects.items()) if f"/{table}/" in k]


# 1. Legacy copies ---------------------------------------------------------------------------------

OLD, NEW = "2026-12-01T00:00:00+00:00", "2026-12-27T00:00:00+00:00"


@pytest.mark.parametrize("pull_first", [False, True])
def test_a_stale_legacy_copy_does_not_replace_a_newer_stored_refresh(
    tmp_path: Path, pull_first: bool
) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "refresh_job", ["d0", "d1"], at=NEW).parent)
    stale = copy(tmp_path, "old_session", ["d0", "d1"], at=OLD)
    if pull_first:
        pull_state(make_store(bucket), stale.parent)
    push(make_store(bucket), stale.parent)
    assert data(bucket) == ["d0 as refresh_job read it", "d1 as refresh_job read it"]
    assert json.loads(state(bucket)["_refreshed.json"])["at"] == NEW


def test_a_mirror_refused_as_behind_can_go_on_after_a_pull_state(tmp_path: Path) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "refresh_job", ["d0", "d1"], at=NEW).parent)
    stale = copy(tmp_path, "old_session", ["d0", "d1"], at=OLD)
    for _ in range(3):
        pull_state(make_store(bucket), stale.parent)
        r = push(make_store(bucket), stale.parent, only=ONLY, mirror=True)
    assert getattr(r, "behind", {}) == {}


def test_a_plain_push_of_an_old_refreshed_copy_deletes_no_longer_build(tmp_path: Path) -> None:
    """Storage was stored by hand with more days and no refresh date; an older whole copy, that
    has a date and was never level (no _base.json), is taken for a newer rebuild."""
    bucket = FakeBucket()
    old = copy(tmp_path, "old_session", ["d0", "d1"], at=OLD)
    push(make_store(bucket), copy(tmp_path, "loader", ["d0", "d1", "d2", "d3"], build="b").parent)
    push(make_store(bucket), old.parent)  # no --mirror
    assert "d3 as loader read it" in data(bucket)


def test_a_legacy_state_with_a_shorter_plan_keeps_its_data(tmp_path: Path) -> None:
    """A state the old code could store: markers past the end of its plan, their data stored."""
    bucket = FakeBucket()
    first = copy(tmp_path, "first", ["d0", "d1", "d2", "d3"], done=3)
    (first / "_plan.json").write_text(json.dumps([{"day": "d0"}, {"day": "d1"}]))
    lake_sync.write_bundle(first)
    for p in first.rglob("*"):
        if p.is_file():
            bucket.objects[f"{SRC}/{p.relative_to(first).as_posix()}"] = p.read_bytes()
    other = tmp_path / "other" / "lake" / SRC
    pull_state(make_store(bucket), other.parent)
    # equity.lake.build of a rolling plan writes the longer plan, then stops at part 2 ("finished
    # as d2, but the plan here has d9"). d1's file is here; d2's is only in storage.
    (other / "_plan.json").write_text(json.dumps([{"day": "d0"}, {"day": "d1"}, {"day": "d9"}]))
    (other / "instrument").mkdir()
    (other / "instrument" / "00001.parquet").write_text("d1 as first read it")
    push(make_store(bucket), other.parent)
    assert "d2 as first read it" in data(bucket)


# 3. False refusals --------------------------------------------------------------------------------


class Multipart(FakeBucket):
    """S3 gives a file sent in several pieces an eTag that is no MD5 (lake_sync.list_files says
    so): here any file over `piece` bytes."""

    piece = 300

    def __call__(self, method: str, url: str, data: lake_sync.Body,
                 headers: dict[str, str]) -> bytes:  # fmt: skip
        out = super().__call__(method, url, data, headers)
        if "/object/list/" in url:
            rows = json.loads(out)
            for r in rows:
                if r["metadata"] and r["metadata"]["size"] > self.piece:
                    r["metadata"]["eTag"] = r["metadata"]["eTag"].strip('"')[::-1] + "-2"
            return json.dumps(rows).encode()
        return out


def test_a_large_state_file_can_be_pushed_again(tmp_path: Path) -> None:
    bucket = Multipart()
    src = copy(tmp_path, "one", ["d0", "d1", "d2", "d3", "d4", "d5"], done=4, build="b1")
    assert getattr(push(make_store(bucket), src.parent), "behind", {}) == {}
    part(src, 4, "d4", "one", "b2")
    seen = []
    for _ in range(3):
        seen.append(getattr(push(make_store(bucket), src.parent), "behind", {}))
        pull_state(make_store(bucket), src.parent)
    assert seen == [{}, {}, {}]
    assert "_parts/00004.json" in state(bucket)


# 2. Stopped pushes --------------------------------------------------------------------------------


class Fails(FakeBucket):
    left = 10**9

    def __call__(self, method: str, url: str, data: lake_sync.Body,
                 headers: dict[str, str]) -> bytes:  # fmt: skip
        if method == "DELETE" or (method == "POST" and "/object/list/" not in url):
            if self.left <= 0:
                raise urllib.error.HTTPError(url, 500, "Server Error", {}, None)  # type: ignore[arg-type]
            self.left -= 1
        return super().__call__(method, url, data, headers)


def test_a_refresh_push_that_failed_is_told_from_a_first_load(tmp_path: Path) -> None:
    """Stopped at any request, the stored state is a finished build, or says what it withdrew:
    equity.refresh can then try again instead of waiting for a person."""
    for stop in range(14):
        bucket = Fails()
        root = tmp_path / str(stop)
        push(make_store(bucket), copy(root, "first", ["d0", "d1"], at=OLD).parent)
        again = copy(root, "again", ["d1", "d2"], build="n", at=NEW)  # the list moved by a day
        bucket.left = stop
        with contextlib.suppress(urllib.error.HTTPError):
            push(make_store(bucket), again.parent, only=ONLY, mirror=True)
        bucket.left = 10**9
        runner = root / "next_run" / "lake" / SRC
        pull_state(make_store(bucket), runner.parent)
        finished = (runner / "_counts.json").exists()
        assert finished != (runner / "_withdrawn.json").exists(), stop
        push(make_store(bucket), again.parent, only=ONLY, mirror=True)
        assert "_counts.json" in state(bucket) and "_withdrawn.json" not in state(bucket)
        assert data(bucket) == ["d1 as again read it", "d2 as again read it"]


# 4. Overlap ---------------------------------------------------------------------------------------


class Meanwhile(FakeBucket):
    then: Callable[[], object] | None = None
    when = "_parts/"

    def __call__(self, method: str, url: str, data: lake_sync.Body,
                 headers: dict[str, str]) -> bytes:  # fmt: skip
        if self.then and method == "POST" and "/object/list/" not in url and self.when in url:
            then, self.then = self.then, None
            then()
        return super().__call__(method, url, data, headers)


def test_one_refresh_beside_an_idle_push_keeps_its_data(tmp_path: Path) -> None:
    """No second refresh: another machine that has the old build whole pushes with nothing new."""
    bucket = Meanwhile()
    idle = copy(tmp_path, "idle", ["d0", "d1"], build="old", at=OLD)
    push(make_store(bucket), idle.parent)
    job = copy(tmp_path, "job", ["d0", "d1"], build="new", at=NEW)
    bucket.then = lambda: push(make_store(bucket), idle.parent)
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    assert json.loads(state(bucket)["_parts/00000.json"])["build"] == "new"
    assert data(bucket) == ["d0 as job read it", "d1 as job read it"]


def test_two_loads_at_once_do_not_mix_one_day(tmp_path: Path) -> None:
    """The PR: 'Loads are safe without them' (the locks)."""
    bucket = Meanwhile()
    bucket.when = "/party/"
    a = copy(tmp_path, "a", ["d0", "d1"], done=1, build="a", tables="instrument party")
    b = copy(tmp_path, "b", ["d0", "d1"], done=1, build="b", tables="instrument party")
    bucket.then = lambda: push(make_store(bucket), b.parent)
    push(make_store(bucket), a.parent)
    got = {t: data(bucket, t)[0] for t in ("instrument", "party")}
    named = json.loads(state(bucket)["_parts/00000.json"])["build"]
    assert got == {t: f"d0 as {named} read it" for t in got}


# 5. Requests --------------------------------------------------------------------------------------


@pytest.mark.parametrize("what", ["pull-state", "push, state only, no base", "push, state only",
                                  "push, whole, no base", "push, whole"])  # fmt: skip
def test_requests_per_source(tmp_path: Path, what: str) -> None:
    bucket = FakeBucket()
    src = copy(tmp_path, "one", ["d0", "d1"], at=OLD)
    push(make_store(bucket), src.parent)
    if "state only" in what:
        src = tmp_path / "two" / "lake" / SRC
        pull_state(make_store(bucket), src.parent)
    if "no base" in what:
        (src / "_base.json").unlink(missing_ok=True)
    bucket.calls.clear()
    if what == "pull-state":
        pull_state(make_store(bucket), tmp_path / "three" / "lake")
    else:
        push(make_store(bucket), src.parent)
    kinds = ["list" if "/list/" in u else {"GET": "download", "POST": "upload"}.get(m, m)
             for m, u, _ in bucket.calls]  # fmt: skip
    print(f"\nREQ {what}: { {k: kinds.count(k) for k in sorted(set(kinds))} }")


def test_requests_of_a_long_recorder(tmp_path: Path) -> None:
    """3,650 days in the state, and 200 markers the state does not name and never will."""
    bucket = FakeBucket()
    src = copy(tmp_path, "one", [f"d{i}" for i in range(3650)], done=3000)
    push(make_store(bucket), src.parent)
    for i in range(3000, 3200):  # an old push was stopped: markers without their data
        bucket.objects[f"{SRC}/_parts/{i:05d}.json"] = json.dumps(
            {"params": {"day": f"d{i}"}, "counts": {"instrument": 1}}).encode()  # fmt: skip
    bucket.calls.clear()
    pull_state(make_store(bucket), tmp_path / "two" / "lake")
    lists = sum("/list/" in u for _, u, _ in bucket.calls)
    gets = sum(m == "GET" for m, _, _ in bucket.calls)
    print(f"\nREQ long recorder pull-state: {lists} lists, {gets} downloads")


def test_what_an_old_code_push_dropped_from_the_state_is_found_again(tmp_path: Path) -> None:
    """A session still on main stores its shorter state over a longer one."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "new", ["d0", "d1", "d2"], build="n").parent)
    old = copy(tmp_path, "old", ["d0", "d1", "d2"], done=1)
    lake_sync.write_bundle(old)
    bucket.objects[f"{SRC}/_state.json"] = (old / "_state.json").read_bytes()
    for rel in ("_parts/00000.json", "instrument/00000.parquet"):
        bucket.objects[f"{SRC}/{rel}"] = (old / rel).read_bytes()
    fresh = tmp_path / "fresh" / "lake"
    pull_state(make_store(bucket), fresh)
    assert len(list((fresh / SRC / "_parts").glob("*.json"))) == 3
    assert push(make_store(bucket), fresh).uploaded > 0
    assert len([k for k in state(bucket) if k.startswith("_parts/")]) == 3


def test_many_sources_pushed_at_once_do_not_trip_over_each_other(tmp_path: Path) -> None:
    """All sources of a push share one table of stored files, and each walks the whole table while
    the others add to it: "dictionary changed size during iteration", now and then."""
    turn = threading.Lock()  # the fake storage itself must take one request at a time

    def one_at_a_time(bucket: FakeBucket) -> lake_sync.Transport:
        def call(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
            with turn:
                return bucket(method, url, data, headers)

        return call

    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        for n in range(20):
            lake = tmp_path / str(n)
            for i in range(40):
                src = lake / f"s{i:02d}.parcels"
                for table in ("parcel", "party", "source"):
                    (src / table).mkdir(parents=True)
                    (src / table / "00000.parquet").write_bytes(b"P")
                (src / "_parts").mkdir()
                (src / "_parts" / "00000.json").write_text('{"counts": {"parcel": 1}}')
                (src / "_plan.json").write_text("[{}]")
            store = make_store(FakeBucket())
            store.transport = one_at_a_time(FakeBucket())
            lake_sync.push(store, lake)
    finally:
        sys.setswitchinterval(before)


# 6. What the fixes must not do --------------------------------------------------------------------


@pytest.mark.parametrize("stop", range(16))
def test_an_old_copy_stopped_anywhere_loses_no_stored_day(tmp_path: Path, stop: int) -> None:
    """Old copies of every kind, pushed (or mirrored after a pull-state) and stopped at each
    request: what storage held stays, file by file."""
    days = ["d0", "d1", "d2", "d3"]
    for n, (at, mirror) in enumerate([(OLD, False), (OLD, True), ("", False)]):
        for ids in ("n", None):
            bucket, root = Fails(), tmp_path / f"{n}{ids}"
            push(make_store(bucket), copy(root, "job", days, build=ids, at=NEW).parent)
            before = data(bucket)
            old = copy(root, "old", days[:2], at=at)
            bucket.left = stop
            for _ in range(2):
                with contextlib.suppress(urllib.error.HTTPError):
                    push(make_store(bucket), old.parent, only=ONLY, mirror=mirror)
                pull_state(make_store(bucket), old.parent)
            bucket.left = 10**9
            assert push(make_store(bucket), old.parent, only=ONLY, mirror=mirror).behind == {}
            assert data(bucket) == before
            assert json.loads(state(bucket)["_refreshed.json"])["at"] == NEW
            aside = [p.read_text() for p in (root / "old" / "set_aside").rglob("*.parquet")]
            assert sorted(aside) == ["d0 as old read it", "d1 as old read it"]


def test_an_older_rebuild_does_not_replace_a_newer_one_by_mirror(tmp_path: Path) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "job", ["d0", "d1"], build="n", at=NEW).parent)
    old = copy(tmp_path, "old", ["d0", "d1"], at=OLD)
    before = dict(bucket.objects)
    assert SRC in push(make_store(bucket), old.parent, only=ONLY, mirror=True).behind
    assert bucket.objects == before


def test_a_poll_since_does_not_move_this_copys_files(tmp_path: Path) -> None:
    """A poll dates the source again and only adds rows: the files here are still storage's."""
    bucket = FakeBucket()
    first = copy(tmp_path, "first", ["d0"], build="b")
    (first / "_refreshed.json").write_text(json.dumps({"at": OLD, "mode": "append"}))
    push(make_store(bucket), first.parent)
    other = tmp_path / "other" / "lake" / SRC
    pull_state(make_store(bucket), other.parent)
    lake_sync.pull_parts(make_store(bucket), other.parent, [SRC])
    (first / "_plan.json").write_text(json.dumps([{"day": "d0"}, {"day": "d1"}]))
    part(first, 1, "d1", "first", "b2")
    (first / "_refreshed.json").write_text(json.dumps({"at": NEW, "mode": "append"}))
    push(make_store(bucket), first.parent)
    pull_state(make_store(bucket), other.parent)
    assert (other / "instrument" / "00000.parquet").exists()
    assert push(make_store(bucket), other.parent).behind == {}
    assert len(data(bucket)) == 2


def test_a_plan_shorter_than_its_parts_is_read_as_the_longer_one(tmp_path: Path) -> None:
    """The days of the parts past its end are put back, so a day added later gets a number of its
    own instead of a stored day's."""
    bucket = FakeBucket()
    first = copy(tmp_path, "first", ["d0", "d1", "d2"], done=3)
    (first / "_plan.json").write_text(json.dumps([{"day": "d0"}]))
    lake_sync.write_bundle(first)
    for p in first.rglob("*"):
        if p.is_file():
            bucket.objects[f"{SRC}/{p.relative_to(first).as_posix()}"] = p.read_bytes()
    other = tmp_path / "other" / "lake" / SRC
    pull_state(make_store(bucket), other.parent)
    plan = json.loads((other / "_plan.json").read_text())
    assert [p["day"] for p in plan] == ["d0", "d1", "d2"]
    (other / "_plan.json").write_text(json.dumps([*plan, {"day": "d3"}]))
    (other / "_counts.json").unlink(missing_ok=True)
    (other / "instrument").mkdir()
    part(other, 3, "d3", "other", "b")
    assert push(make_store(bucket), other.parent).behind == {}
    assert len(data(bucket)) == 4


def test_a_large_state_of_the_same_length_is_stored_again(tmp_path: Path) -> None:
    """Only its size was compared once its tag is no MD5: a new date in it was never stored."""
    bucket = Multipart()
    src = copy(tmp_path, "one", ["d0", "d1", "d2", "d3"], build="b1", at=OLD)
    push(make_store(bucket), src.parent)
    (src / "_refreshed.json").write_text(json.dumps({"at": NEW, "mode": "rebuild"}))
    push(make_store(bucket), src.parent)
    assert json.loads(state(bucket)["_refreshed.json"])["at"] == NEW


@pytest.mark.parametrize("theirs", [["d0", "d1"], ["d7", "d8"]])
def test_a_state_stored_meanwhile_stands(tmp_path: Path, theirs: list[str]) -> None:
    """Another push of the same source ends while this one stores its data. Its state stays, with
    the parts written over named as what they now are, or as not read when the day is another."""
    bucket = Meanwhile()
    bucket.when = "/party/"
    a = copy(tmp_path, "a", ["d0", "d1"], done=1, build="a", tables="instrument party")
    b = copy(tmp_path, "b", theirs, build="b", tables="instrument party")
    bucket.then = lambda: push(make_store(bucket), b.parent)
    assert SRC in push(make_store(bucket), a.parent).behind
    kept = {k: json.loads(v) for k, v in state(bucket).items() if k.startswith("_parts/")}
    assert "_parts/00001.json" in kept
    assert ("_parts/00000.json" in kept) == (theirs[0] == "d0")
    for name, marker in kept.items():
        for table in ("instrument", "party"):
            got = bucket.objects[f"{SRC}/{table}/{name[7:12]}.parquet"].decode()
            assert got == f"{marker['params']['day']} as {marker['build']} read it"
