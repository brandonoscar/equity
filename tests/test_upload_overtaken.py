"""Pushes that overlap and old copies that come back: the tests of the other fix of the same
review (PR 462), carried over. Each guards a fault that this version had too, or once had."""

from __future__ import annotations

import contextlib
import json
import shutil
import urllib.error
from pathlib import Path

import pytest

from equity import lake_sync
from equity.lake_sync import pull_parts, pull_state, push

from .test_lake_sync import FakeBucket, make_store
from .test_upload_safety import NEW, OLD, SRC, Fails, Meanwhile, copy, data, part, state

ONLY = frozenset({SRC})
NEWER = "2026-12-28T00:00:00+00:00"


@pytest.fixture(autouse=True)
def looks_before_every_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake_sync, "LOOK_AGAIN_S", 0.0)


class Both(Meanwhile, Fails):
    pass


def level(bucket: FakeBucket, root: Path, who: str, days: list[str], tables: str) -> Path:
    """A machine level with storage that then reads these further days."""
    src = root / who / "lake" / SRC
    pull_state(make_store(bucket), src.parent)
    for t in tables.split():
        (src / t).mkdir()
    for d in days:
        part(src, int(d[1:]), d, who, who, tables)
    return src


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


def test_a_later_rebuild_on_a_machine_with_an_old_copy_needs_mirror(tmp_path: Path) -> None:
    """Its date says when the source was read, not that no day was stored anew since (a repair
    leaves the date): PR 462 stored it on a plain push."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="a", at=OLD).parent)
    job = copy(tmp_path, "job", ["d0", "d1"], build="b", at=NEW)  # no _base.json
    assert push(make_store(bucket), job.parent).behind
    assert data(bucket) == ["d0 as first read it", "d1 as first read it"]
    assert push(make_store(bucket), job.parent, only=ONLY, mirror=True).behind == {}
    assert data(bucket) == ["d0 as job read it", "d1 as job read it"]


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


@pytest.mark.parametrize("first", [2, 3], ids=["shorter", "longer"])
def test_an_older_refresh_that_ends_last_changes_nothing(tmp_path: Path, first: int) -> None:
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    days = ["d0", "d1", "d2"]
    push(make_store(bucket), copy(tmp_path, "first", days[:first], build="f", at=OLD).parent)
    older = copy(tmp_path, "a", days[:2], build="a", at=NEW)
    newer = copy(tmp_path, "b", days, build="b", at=NEWER)
    bucket.then = lambda: push(make_store(bucket), newer.parent, only=ONLY, mirror=True)
    assert push(make_store(bucket), older.parent, only=ONLY, mirror=True).behind
    assert json.loads(state(bucket)["_refreshed.json"])["at"] == NEWER
    assert data(bucket)[1:] == ["d1 as b read it", "d2 as b read it"]


def test_a_load_overtaken_half_way_leaves_the_other_ones_days(tmp_path: Path) -> None:
    """b's whole push (days 1 and 2) ends while a uploads day 1."""
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    plan = ["d0", "d1", "d2", "d3"]
    push(make_store(bucket), copy(tmp_path, "first", plan, done=1, build="f").parent)
    a, b = (level(bucket, tmp_path, who, ["d1", "d2"], "instrument") for who in "ab")
    bucket.then = lambda: push(make_store(bucket), b.parent)
    assert push(make_store(bucket), a.parent).behind
    assert data(bucket)[2] == "d2 as b read it"


def test_a_table_stored_by_an_earlier_try_is_looked_at_again(tmp_path: Path) -> None:
    """a's first try stopped after one table. While a goes on, b stores that table and stops."""
    bucket, tables = Both(), "instrument party"
    bucket.when = "/party/"
    first = copy(tmp_path, "first", ["d0", "d1"], done=1, build="f", tables=tables)
    push(make_store(bucket), first.parent)
    a, b = (level(bucket, tmp_path, who, ["d1"], tables) for who in "ab")

    def stopped(src: Path) -> None:
        bucket.left = 1
        with contextlib.suppress(urllib.error.HTTPError):
            push(make_store(bucket), src.parent)
        bucket.left = 10**9

    stopped(a)
    bucket.then = lambda: stopped(b)
    assert push(make_store(bucket), a.parent).behind == {}
    assert [data(bucket, t)[1] for t in tables.split()] == ["d1 as a read it"] * 2


def test_a_first_push_does_not_replace_the_plan_of_another(tmp_path: Path) -> None:
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    a = copy(tmp_path, "a", ["w1", "w2", "w3"], done=1, build="a")
    b = copy(tmp_path, "b", ["v1", "v2", "v3"], build="b", at=NEW)
    bucket.then = lambda: push(make_store(bucket), b.parent)
    assert push(make_store(bucket), a.parent).behind
    assert json.loads(state(bucket)["_plan.json"]) == [{"day": f"v{i}"} for i in (1, 2, 3)]


def without_markers(src: Path) -> Path:
    shutil.rmtree(src / "_parts")
    return src


@pytest.mark.parametrize("pull_first", [False, True])
def test_parts_pulled_to_be_read_do_not_replace_a_newer_refresh(
    tmp_path: Path, pull_first: bool
) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), without_markers(copy(tmp_path, "first", ["w0"], at=OLD)).parent)
    mine = tmp_path / "mine" / "lake"
    mine.mkdir(parents=True)
    pull_parts(make_store(bucket), mine, [SRC])
    job = without_markers(copy(tmp_path, "job", ["w0"], at=NEW))
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    if pull_first:
        pull_state(make_store(bucket), mine)
    push(make_store(bucket), mine)
    assert data(bucket) == ["w0 as job read it"]


def test_days_cleared_and_cut_anew_by_hand_wait_until_all_are_read(tmp_path: Path) -> None:
    """Markers cleared here look like a damaged copy: the stored days stay until the new cut is
    whole and is stored with --mirror. PR 462 stored it at once, over the only copy of them."""
    bucket = FakeBucket()
    src = copy(tmp_path, "m", ["01", "02"], build="b")
    push(make_store(bucket), src.parent)
    for p in [*(src / "_parts").iterdir(), *(src / "instrument").iterdir(), src / "_counts.json"]:
        p.unlink()
    days = ["01a", "01b", "02a", "02b"]
    copy(tmp_path, "m", days, done=3, build="n")
    assert push(make_store(bucket), src.parent).behind
    assert data(bucket) == ["01 as m read it", "02 as m read it"]
    copy(tmp_path, "m", days, build="n")
    assert push(make_store(bucket), src.parent, only=ONLY, mirror=True).behind == {}
    assert data(bucket) == [f"{d} as m read it" for d in days]


@pytest.mark.parametrize("days", [["d0"], ["d0", "d9"]])
def test_a_later_date_alone_does_not_replace_a_build_with_other_days(
    tmp_path: Path, days: list[str]
) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="a", at=OLD).parent)
    job = copy(tmp_path, "job", days, build="b", at=NEW)  # never level with storage
    assert push(make_store(bucket), job.parent).behind
    assert data(bucket) == ["d0 as first read it", "d1 as first read it"]
