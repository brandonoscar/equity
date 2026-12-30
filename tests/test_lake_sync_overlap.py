"""Old copies, stopped pushes and pushes that overlap, against equity.lake_sync. Written by the
review of the uploader of 2026-12-28 (docs/reviews/2026-12-28 on its branch); each failed before
the fix it now guards, except the last two."""

from __future__ import annotations

import contextlib
import json
import sys
import threading
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake, lake_sync, refresh
from equity.lake_sync import pull_state, push

from .test_ingest import Tiny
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
    assert r.behind == {}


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
    assert push(make_store(bucket), src.parent).behind == {}
    part(src, 4, "d4", "one", "b2")
    seen = []
    for _ in range(3):
        seen.append(push(make_store(bucket), src.parent).behind)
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


def test_a_refresh_push_that_failed_is_still_refreshed_by_the_schedule(tmp_path: Path) -> None:
    rule = refresh.Rule(("*",), (), timedelta(hours=1), "listing", "instrument")
    lost = []
    for stop in range(14):
        bucket = Fails()
        root = tmp_path / str(stop)
        push(make_store(bucket), copy(root, "first", ["d0", "d1"], at=OLD).parent)
        again = copy(root, "again", ["d1", "d2"], build="n", at=NEW)  # the list moved by a day
        bucket.left = stop
        with contextlib.suppress(urllib.error.HTTPError):
            push(make_store(bucket), again.parent, only=ONLY, mirror=True)
        bucket.left = 10**9
        runner = root / "next_run" / "lake"
        pull_state(make_store(bucket), runner)
        if not refresh.due(runner, datetime(2027, 3, 1, tzinfo=UTC), [rule], [SRC]):
            lost.append(stop)
    assert lost == []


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


# 5. What a second review found in the first fix ---------------------------------------------------


def named(bucket: FakeBucket) -> dict[str, str]:
    """{part: the fetch the state says it is}"""
    return {k[7:12]: json.loads(v)["build"] for k, v in state(bucket).items()
            if k.startswith("_parts/")}  # fmt: skip


def test_a_push_that_was_overtaken_writes_over_nothing(tmp_path: Path) -> None:
    """Storage has day 0; two machines level with it both read day 1, and one push finishes
    inside the other."""
    bucket = Meanwhile()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], done=1, build="f").parent)
    a, b = (tmp_path / who / "lake" / SRC for who in "ab")
    for m in (a, b):
        pull_state(make_store(bucket), m.parent)
        (m / "instrument").mkdir()
        part(m, 1, "d1", m.parent.parent.name, m.parent.parent.name)
    bucket.then = lambda: push(make_store(bucket), b.parent)
    assert push(make_store(bucket), a.parent).behind
    assert data(bucket)[1] == f"d1 as {named(bucket)['00001']} read it"


def test_a_push_overtaken_by_a_refresh_leaves_the_refresh_whole(tmp_path: Path) -> None:
    bucket = Meanwhile()
    old = copy(tmp_path, "old", ["d0", "d1"], build="old", at=OLD)
    push(make_store(bucket), old.parent)
    job = copy(tmp_path, "job", ["d0", "d1"], build="new", at=NEW)
    (old / "instrument" / "00001.parquet").write_text("d1 as replayed")
    m = json.loads((old / "_parts" / "00001.json").read_text())
    (old / "_parts" / "00001.json").write_text(json.dumps({**m, "counts": {"instrument": 2}}))
    bucket.then = lambda: push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    push(make_store(bucket), old.parent)
    assert set(named(bucket).values()) == {"new"}
    assert data(bucket) == ["d0 as job read it", "d1 as job read it"]


@pytest.mark.parametrize("pull_first", [False, True])
def test_an_old_copy_without_markers_never_takes_the_new_date(
    tmp_path: Path, pull_first: bool
) -> None:
    bucket = FakeBucket()
    for who, at in (("job", NEW), ("old", OLD)):
        src = copy(tmp_path, who, ["w0"], at=at)
        for marker in (src / "_parts").iterdir():
            marker.unlink()
    lakes = {who: tmp_path / who / "lake" for who in ("job", "old")}
    push(make_store(bucket), lakes["job"])
    if not pull_first:
        assert push(make_store(bucket), lakes["old"]).behind
    pull_state(make_store(bucket), lakes["old"])
    push(make_store(bucket), lakes["old"])
    assert data(bucket) == ["w0 as job read it"]


@pytest.mark.parametrize("pull_first", [False, True])
def test_a_later_rebuild_on_a_machine_with_an_old_copy_is_stored(
    tmp_path: Path, pull_first: bool
) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="a", at=OLD).parent)
    job = copy(tmp_path, "job", ["d0", "d1"], build="b", at=NEW)  # no _base.json
    if pull_first:
        pull_state(make_store(bucket), job.parent)
    assert push(make_store(bucket), job.parent).behind == {}
    assert data(bucket) == ["d0 as job read it", "d1 as job read it"]


def test_days_cleared_and_cut_anew_by_hand_are_stored(tmp_path: Path) -> None:
    bucket = FakeBucket()
    src = copy(tmp_path, "m", ["01", "02"], build="b")
    push(make_store(bucket), src.parent)
    for p in [*(src / "_parts").iterdir(), *(src / "instrument").iterdir(), src / "_counts.json"]:
        p.unlink()
    copy(tmp_path, "m", ["01a", "01b", "02a", "02b"], done=3, build="n")
    assert push(make_store(bucket), src.parent).behind == {}
    assert data(bucket) == ["01a as m read it", "01b as m read it", "02a as m read it"]


def test_an_old_copy_of_a_polled_feed_keeps_its_files(tmp_path: Path) -> None:
    bucket = FakeBucket()
    feed = copy(tmp_path, "job", ["p0", "p1"], at=OLD)
    mine = copy(tmp_path, "mine", ["p0", "p1"], at=OLD)
    for src in (feed, mine):
        (src / "_refreshed.json").write_text(json.dumps({"at": OLD, "mode": "append"}))
    push(make_store(bucket), feed.parent)
    copy(tmp_path, "job", ["p0", "p1", "p2"])
    (feed / "_refreshed.json").write_text(json.dumps({"at": NEW, "mode": "append"}))
    push(make_store(bucket), feed.parent)
    pull_state(make_store(bucket), mine.parent)
    assert (mine / "instrument" / "00000.parquet").exists()
    assert (mine / "_parts" / "00002.json").exists()


def test_a_file_read_again_beside_a_push_waits_for_the_next_one(tmp_path: Path) -> None:
    """A replay has replaced one table's file and not yet the other, nor the marker."""
    bucket = Meanwhile()
    src = copy(tmp_path, "m", ["d0"], build="b", tables="instrument party")
    bucket.then = lambda: (src / "instrument" / "00000.parquet").write_text("half replayed")
    push(make_store(bucket), src.parent)
    assert data(bucket) == ["d0 as m read it"]


# A refresh whose upload was stopped, read again ---------------------------------------------------

DAYS = ["d0", "d1", "d9"]  # today's plan; the first build's was d0 d1 d2
WEEKLY = refresh.Rule(("*",), (), timedelta(hours=168), "rebuild")
LATER = datetime(2027, 3, 1, tzinfo=UTC)


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Tiny)
    monkeypatch.setattr("equity.ingest.partitions", lambda a: [{"day": d} for d in DAYS])
    monkeypatch.setattr(refresh, "file_rows", lambda src: {})
    monkeypatch.setattr(refresh.fill, "of_build", lambda src, counts: {})


def test_a_stopped_upload_is_made_whole_by_one_reading(tmp_path: Path, site: None) -> None:
    halves = 0
    for stop in range(14):
        bucket, root = Fails(), tmp_path / str(stop)
        push(make_store(bucket), copy(root, "first", ["d0", "d1", "d2"], build="o", at=OLD).parent)
        bucket.left = stop
        with contextlib.suppress(urllib.error.HTTPError):
            push(make_store(bucket), copy(root, "again", DAYS, build="n", at=NEW).parent,
                 only=ONLY, mirror=True)  # fmt: skip
        bucket.left = 10**9
        lake_dir = root / "next" / "lake"
        pull_state(make_store(bucket), lake_dir)
        halves += not (lake_dir / SRC / "_counts.json").exists()
        assert refresh.due(lake_dir, LATER, [WEEKLY], [SRC]) == [SRC]
        refresh.start(SRC, lake_dir, LATER, WEEKLY)
        src = copy(root, "next", DAYS, build="x")
        assert refresh.finish(SRC, src.parent, LATER, WEEKLY)
        push(make_store(bucket), lake_dir, only=ONLY, mirror=True)
        assert data(bucket) == [f"{d} as next read it" for d in DAYS], stop
        assert set(named(bucket).values()) == {"x"}
    assert halves > 5


def test_a_half_stored_source_is_still_checked_and_waits_after_a_failed_try(
    tmp_path: Path, site: None
) -> None:
    src = copy(tmp_path, "m", DAYS, done=1, at=OLD)
    (src / "_refreshed.json").write_text(
        json.dumps({"at": OLD, "mode": "rebuild", "counts": {"instrument": 900}}))  # fmt: skip
    refresh.start(SRC, src.parent, LATER, WEEKLY)
    (src / "_counts.json").write_text("{}")
    assert refresh.finish(SRC, src.parent, LATER, WEEKLY) is None  # 900 rows, now none
    assert refresh.due(src.parent, LATER + timedelta(hours=1), [WEEKLY], [SRC]) == []


def test_a_half_stored_source_has_one_loader(tmp_path: Path) -> None:
    sid = "al.houston.tax_liens"
    src = copy(tmp_path, "m", DAYS, done=2, at=OLD)
    src = src.rename(src.parent / sid)
    assert any(sid in g["sources"].split() for g in lake.host_groups(src.parent))
    assert refresh.due(src.parent, LATER, refresh.rules(), [sid]) == []
    other = src.rename(src.parent / SRC)
    (other / "_stopped.json").write_text("{}")  # its site refused us
    assert refresh.due(src.parent, LATER, [WEEKLY], [SRC]) == []
