"""A push that is overtaken or stopped leaves no day of two fetches, and an old copy replaces
nothing: the third round of attempts to break the uploader (2026-12-30)."""

from __future__ import annotations

import contextlib
import json
import shutil
import threading
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake_sync, refresh
from equity.lake_sync import pull_state, push

from .test_lake_sync import FakeBucket, make_store
from .test_upload_overlap import Turns, unsound
from .test_upload_safety import NEW, OLD, ONLY, SRC, Fails, Meanwhile, copy, data, part, state

MID = "2026-12-20T00:00:00+00:00"
LATER = datetime(2026, 12, 29, tzinfo=UTC)
RULE = refresh.Rule(("*",), (), timedelta(days=7), "rebuild", None)
BOTH = "instrument party"


@pytest.fixture(autouse=True)
def looks_before_every_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake_sync, "LOOK_AGAIN_S", 0.0, raising=False)


class Both(Meanwhile, Fails):
    pass


def level(bucket: FakeBucket, root: Path, who: str, days: list[str], tables: str) -> Path:
    src = root / who / "lake" / SRC
    pull_state(make_store(bucket), src.parent)
    for t in tables.split():
        (src / t).mkdir(exist_ok=True)
    for d in days:
        part(src, int(d[1:]), d, who, who, tables)
    return src


def mixed(bucket: FakeBucket, who: dict[str, str]) -> list[str]:
    """Parts the state calls one fetch whose files are not all that fetch's. who: build -> name"""
    out = []
    for k, v in state(bucket).items():
        if k.startswith("_parts/"):
            m = json.loads(v)
            for t, n in m["counts"].items():
                got = bucket.objects[f"{SRC}/{t}/{k[7:12]}.parquet"].decode()
                if n and got != f"{m['params']['day']} as {who[m['build']]} read it":
                    out.append(f"{k} is {m['build']}, {t}: {got}")
    return out


def failed_elsewhere(bucket: FakeBucket, root: Path) -> Callable[[], object]:
    """A machine whose own refresh was not accepted stores only its record of the failed try."""
    src = root / "held" / "lake" / SRC
    pull_state(make_store(bucket), src.parent)
    (src / "_unaccepted").write_text("rebuild")
    (src / "_refresh_failed.json").write_text('{"tries": 1}')
    return lambda: push(make_store(bucket), src.parent, only=ONLY, mirror=True)


def test_a_loader_that_stops_half_way_leaves_no_day_of_two_fetches(tmp_path: Path) -> None:
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], 1, "f", tables=BOTH).parent)
    a, b = (level(bucket, tmp_path, who, ["d1"], BOTH) for who in "ab")
    bucket.then = lambda: push(make_store(bucket), b.parent)
    push(make_store(bucket), a.parent)
    assert mixed(bucket, {x: x for x in "abf"}) == []


def test_a_refresh_stopped_by_a_failure_record_leaves_no_mixed_day(tmp_path: Path) -> None:
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD,
                                  tables=BOTH).parent)  # fmt: skip
    job = tmp_path / "job" / "lake" / SRC
    pull_state(make_store(bucket), job.parent)
    copy(tmp_path, "job", ["d0", "d1"], build="job", at=NEW, tables=BOTH)
    bucket.then = failed_elsewhere(bucket, tmp_path)
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    assert mixed(bucket, {"f": "f", "job": "job"}) == []


@pytest.mark.parametrize("what", ["failure record", "another day"])
def test_days_read_are_stored_when_a_harmless_state_came_meanwhile(
    tmp_path: Path, what: str
) -> None:
    """One push, then its machine is gone (a runner's last push)."""
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    plan = [f"d{i}" for i in range(6)]
    push(make_store(bucket), copy(tmp_path, "f", plan, 1, "f").parent)
    a = level(bucket, tmp_path, "a", ["d1", "d2", "d3", "d4"], "instrument")
    b = level(bucket, tmp_path, "b", ["d5"], "instrument")
    bucket.then = (failed_elsewhere(bucket, tmp_path) if what == "failure record"
                   else lambda: push(make_store(bucket), b.parent))  # fmt: skip
    push(make_store(bucket), a.parent)
    fresh = tmp_path / "fresh" / "lake"
    pull_state(make_store(bucket), fresh)
    got = {json.loads(p.read_text())["params"]["day"] for p in (fresh / SRC / "_parts").iterdir()}
    assert got >= {"d0", "d1", "d2", "d3", "d4"}


@pytest.mark.parametrize("pull_first", [False, True])
def test_a_day_read_again_since_is_not_replaced_by_an_older_dated_copy(
    tmp_path: Path, pull_first: bool
) -> None:
    """d0 was read again and stored after the old copy's refresh; a repair does not date."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD).parent)
    fix = level(bucket, tmp_path, "fix", ["d0"], "instrument")
    assert push(make_store(bucket), fix.parent).behind == {}
    old = copy(tmp_path, "old", ["d0", "d1"], build="old", at=MID)  # no _base.json
    if pull_first:
        pull_state(make_store(bucket), old.parent)
    push(make_store(bucket), old.parent)
    assert data(bucket)[0] == "d0 as fix read it"


def test_an_older_refresh_does_not_replace_one_whose_upload_stopped(tmp_path: Path) -> None:
    bucket = Fails()
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD).parent)
    job = copy(tmp_path, "job", ["d1", "d2"], build="job", at=NEW)
    bucket.left = 7  # withdrawal, deletion, data, markers; not the state
    with contextlib.suppress(urllib.error.HTTPError):
        push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    bucket.left = 10**9
    assert "_counts.json" not in state(bucket)
    before = data(bucket)
    assert before == ["d1 as job read it", "d2 as job read it"]
    old = copy(tmp_path, "old", ["d1", "d2"], build="old", at=MID)
    push(make_store(bucket), old.parent)
    assert data(bucket) == before


@pytest.mark.parametrize("carried", [True, False])
def test_a_store_without_markers_keeps_its_changed_table(tmp_path: Path, carried: bool) -> None:
    """One store, two tables; elsewhere refreshed: party changed, instrument did not. A machine
    that kept its files: pull-state, (carry,) push --mirror."""
    bucket = FakeBucket()
    lakes = {}
    for who, at in (("kept", OLD), ("job", NEW)):
        src = tmp_path / who / "lake" / SRC
        if who == "job":
            pull_state(make_store(bucket), src.parent)
        copy(tmp_path, who, ["w0"], at=at, tables=BOTH)
        (src / "instrument" / "00000.parquet").write_text("same")
        shutil.rmtree(src / "_parts")
        push(make_store(bucket), src.parent, only=ONLY, mirror=True)
        lakes[who] = src.parent
    assert data(bucket, "party") == ["w0 as job read it"]
    (lakes["kept"] / SRC / "_base.json").unlink()  # stored by the code before _base.json
    pull_state(make_store(bucket), lakes["kept"])
    if carried:
        assert refresh.carry(SRC, lakes["kept"], LATER, RULE, {}) is not None
    push(make_store(bucket), lakes["kept"], only=ONLY, mirror=True)
    assert len(data(bucket, "party")) == 1, "the stored table is gone"
    assert data(bucket, "party") == ["w0 as job read it"]


def test_a_loader_and_a_refresh_do_not_both_give_up(tmp_path: Path) -> None:
    bucket = FakeBucket()
    days = [f"d{i}" for i in range(30)]
    push(make_store(bucket), copy(tmp_path, "f", days, build="f", at=OLD).parent)
    a = level(bucket, tmp_path, "a", days, "instrument")
    job = tmp_path / "job" / "lake" / SRC
    pull_state(make_store(bucket), job.parent)
    shutil.rmtree(job / "_parts")
    copy(tmp_path, "job", ["d0", "d1", "d2", "e3", "e4"], build="job", at=NEW)
    turns, reports = Turns(bucket), {}

    def go(i: int) -> None:
        try:
            if i == 0:
                reports[i] = push(turns.store(0), a.parent).behind
            else:
                reports[i] = push(turns.store(1), job.parent, only=ONLY, mirror=True).behind
        finally:
            turns.leave(i)

    threads = [threading.Thread(target=go, args=(i,)) for i in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert unsound(bucket) == []
    print(
        "STATE finished:",
        "_counts.json" in state(bucket),
        "push again:",
        push(make_store(bucket), job.parent, only=ONLY, mirror=True).behind,
    )
    assert {} in reports.values()


def test_days_added_to_the_stored_plan_are_not_dropped(tmp_path: Path) -> None:
    bucket = FakeBucket()
    f = copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD)
    push(make_store(bucket), f.parent)
    copy(tmp_path, "f", ["d0", "d1", "d2", "d3"], 2, "f", at=OLD)
    (f / "_counts.json").unlink()
    assert push(make_store(bucket), f.parent).behind == {}
    old = copy(tmp_path, "old", ["d0", "d1"], build="old", at=MID)
    push(make_store(bucket), old.parent)
    assert len(json.loads(state(bucket)["_plan.json"])) == 4


def test_a_file_that_no_marker_counts_is_not_deleted(tmp_path: Path) -> None:
    """Links added beside the parts (equity.deed_links writes one file for the whole source)."""
    bucket = FakeBucket()
    f = copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD)
    (f / "instrument_parcel").mkdir()
    (f / "instrument_parcel" / "deed_links.parquet").write_text("links")
    push(make_store(bucket), f.parent)
    old = copy(tmp_path, "old", ["d0", "d1"], build="old", at=MID)
    push(make_store(bucket), old.parent)
    assert data(bucket, "instrument_parcel") == ["links"]


def test_a_day_whose_first_table_an_earlier_try_stored_is_one_fetch(tmp_path: Path) -> None:
    bucket = Both()
    bucket.when = "/party/"
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], 1, "f", tables=BOTH).parent)
    a, b = (level(bucket, tmp_path, who, ["d1"], BOTH) for who in "ab")
    bucket.left = 1
    with contextlib.suppress(urllib.error.HTTPError):
        push(make_store(bucket), a.parent)
    bucket.left = 10**9
    bucket.then = lambda: push(make_store(bucket), b.parent)
    push(make_store(bucket), a.parent)
    assert mixed(bucket, {x: x for x in "abf"}) == []


def test_links_made_on_pulled_parts_outlive_a_pull_state(tmp_path: Path) -> None:
    """pull-parts, equity.deed_links (one file for the source), pull-state, push."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD).parent)
    here = tmp_path / "here" / "lake" / SRC
    here.parent.mkdir(parents=True)
    lake_sync.pull_parts(make_store(bucket), here.parent, [SRC])
    (here / "instrument_parcel").mkdir()
    (here / "instrument_parcel" / "deed_links.parquet").write_text("links")
    pull_state(make_store(bucket), here.parent)
    push(make_store(bucket), here.parent, only=ONLY)
    assert data(bucket, "instrument_parcel") == ["links"]


def test_what_is_mixed_is_made_whole_by_the_next_push(tmp_path: Path) -> None:
    """The refresh was stopped by a failure record; its machine lives on and pushes again."""
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], build="f", at=OLD,
                                  tables=BOTH).parent)  # fmt: skip
    job = tmp_path / "job" / "lake" / SRC
    pull_state(make_store(bucket), job.parent)
    copy(tmp_path, "job", ["d0", "d1"], build="job", at=NEW, tables=BOTH)
    bucket.then = failed_elsewhere(bucket, tmp_path)
    assert push(make_store(bucket), job.parent, only=ONLY, mirror=True).behind
    assert push(make_store(bucket), job.parent, only=ONLY, mirror=True).behind == {}
    assert mixed(bucket, {"f": "f", "job": "job"}) == []


def test_a_mixed_day_is_made_whole_after_a_pull_state(tmp_path: Path) -> None:
    """The loader that gave way does as it is told: pull-state, push."""
    bucket = Meanwhile()
    bucket.when = "/instrument/"
    push(make_store(bucket), copy(tmp_path, "f", ["d0", "d1"], 1, "f", tables=BOTH).parent)
    a, b = (level(bucket, tmp_path, who, ["d1"], BOTH) for who in "ab")
    bucket.then = lambda: push(make_store(bucket), b.parent)
    push(make_store(bucket), a.parent)
    pull_state(make_store(bucket), a.parent)
    push(make_store(bucket), a.parent)
    assert mixed(bucket, {x: x for x in "abf"}) == []


def test_a_poll_not_stored_yet_stays(tmp_path: Path) -> None:
    bucket = FakeBucket()
    f = copy(tmp_path, "f", ["p0"], build="f")
    (f / "_refreshed.json").write_text(json.dumps({"at": OLD, "mode": "append"}))
    push(make_store(bucket), f.parent)
    mine = level(bucket, tmp_path, "mine", [], "instrument")
    (mine / "_plan.json").write_text(json.dumps([{"day": "p0"}, {"day": "p1"}]))
    part(mine, 1, "p1", "mine", "mine")
    (f / "_refreshed.json").write_text(json.dumps({"at": NEW, "mode": "append"}))
    push(make_store(bucket), f.parent)
    pull_state(make_store(bucket), mine.parent)
    assert (mine / "instrument" / "00001.parquet").exists()
    assert push(make_store(bucket), mine.parent).behind == {}
    assert len(data(bucket)) == 2


@pytest.mark.parametrize("n", [1, 2])
def test_the_same_at_the_real_five_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, n: int
) -> None:
    """A loader and a refresh with LOOK_AGAIN_S as it is: a file takes 2 seconds, the other's push
    ends while the fourth of 20 days is stored."""
    monkeypatch.setattr(lake_sync, "LOOK_AGAIN_S", 5.0, raising=False)
    clock = [1000.0]
    monkeypatch.setattr(lake_sync.time, "monotonic", lambda: clock[0])
    days = [f"d{i}" for i in range(20)]

    class Slow(Meanwhile):
        def __call__(self, method: str, url: str, data: lake_sync.Body,
                     headers: dict[str, str]) -> bytes:  # fmt: skip
            clock[0] += 2.0 if "/instrument/" in url and "/list/" not in url else 0.0
            return super().__call__(method, url, data, headers)

    bucket = Slow()
    bucket.when = "/instrument/00003"
    if n == 1:
        push(make_store(bucket), copy(tmp_path, "f", days, 1, "f", tables=BOTH).parent)
        a, b = (level(bucket, tmp_path, who, days[1:], BOTH) for who in "ab")
        bucket.then = lambda: push(make_store(bucket), b.parent)
        push(make_store(bucket), a.parent)
    else:
        push(make_store(bucket), copy(tmp_path, "f", days, build="f", at=OLD, tables=BOTH).parent)
        a = level(bucket, tmp_path, "a", [], BOTH)
        copy(tmp_path, "a", days, build="a", at=NEW, tables=BOTH)
        bucket.then = failed_elsewhere(bucket, tmp_path)
        push(make_store(bucket), a.parent, only=ONLY, mirror=True)
    bad = mixed(bucket, {x: x for x in "abf"})
    print("MIXED", n, len(bad), "finished:", "_counts.json" in state(bucket))
    assert bad == []
