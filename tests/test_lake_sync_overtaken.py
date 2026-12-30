"""Two pushes of one source at once, without locks, and refreshes whose upload was stopped: what
a second adversarial review found on 2026-12-30. A push that was overtaken stores, deletes and
hides nothing of the other's, and is told so."""

from __future__ import annotations

import contextlib
import json
import shutil
import urllib.error
from pathlib import Path

import pytest

from equity import lake_sync, refresh
from equity.lake_sync import pull_parts, pull_state, push

from .test_ingest import Tiny
from .test_lake_sync import FakeBucket, make_store
from .test_lake_sync_overlap import (
    DAYS,
    LATER,
    NEW,
    OLD,
    ONLY,
    SRC,
    WEEKLY,
    Fails,
    Meanwhile,
    copy,
    data,
    part,
    site,  # noqa: F401
    state,
)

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


def counted(src: Path, rows: int, at: str = OLD) -> Path:
    (src / "_refreshed.json").write_text(
        json.dumps({"at": at, "mode": "rebuild", "counts": {"instrument": rows}})
    )
    return src


def test_a_dated_copy_does_not_delete_a_longer_build_made_by_hand(tmp_path: Path) -> None:
    """Built further by hand, a source keeps the date of its last refresh."""
    bucket, days = FakeBucket(), ["d0", "d1", "d2", "d3"]
    src = counted(copy(tmp_path, "loader", days[:2], build="f"), 2)
    push(make_store(bucket), src.parent)
    copy(tmp_path, "loader", days, build="g")
    push(make_store(bucket), src.parent, only=ONLY, mirror=True)
    mid = copy(tmp_path, "session", days[:2], build="s", at="2026-12-10T00:00:00+00:00")
    push(make_store(bucket), mid.parent)
    assert data(bucket) == [f"{d} as loader read it" for d in days]


def test_a_refresh_being_built_here_is_not_started_again(
    tmp_path: Path,
    site: None,  # noqa: F811
) -> None:
    src = copy(tmp_path, "m", DAYS, build="o", at=OLD)
    refresh.start(SRC, src.parent, LATER, WEEKLY)
    (src / "instrument").mkdir()
    part(src, 0, DAYS[0], "m", "n")
    assert refresh.due(src.parent, LATER, [WEEKLY], [SRC]) == []
    assert refresh.start(SRC, src.parent, LATER, WEEKLY) == "not built yet"
    assert (src / "_parts" / "00000.json").exists()


def test_a_longer_load_under_way_is_left_alone(tmp_path: Path, site: None) -> None:  # noqa: F811
    """Refreshed once with 3 rows; 5 of 6 days of a longer load are stored since."""
    src = counted(copy(tmp_path, "m", [*DAYS, "e1", "e2", "e3"], done=5, build="f"), 3)
    assert refresh.due(src.parent, LATER, [WEEKLY], [SRC]) == []


def test_a_file_that_comes_back_blank_is_noticed_in_a_half_stored_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = [{"file": "f0"}, {"file": "f1"}]
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Tiny)
    monkeypatch.setattr("equity.ingest.partitions", lambda a: plan)
    monkeypatch.setattr(refresh.fill, "of_build", lambda src, counts: {})

    def build(rows: list[int]) -> Path:
        src = copy(tmp_path, "m", ["f0", "f1"], build="b")
        (src / "_plan.json").write_text(json.dumps(plan))
        for i, n in enumerate(rows):
            (src / "_parts" / f"{i:05d}.json").write_text(
                json.dumps({"params": plan[i], "counts": {"instrument": n} if n else {}})
            )
        (src / "_counts.json").write_text(json.dumps({"instrument": sum(rows)}))
        return src

    src = counted(build([100, 100]), 200)
    (src / "_counts.json").unlink()  # its upload was stopped
    assert "re-planned" in refresh.start(SRC, src.parent, LATER, WEEKLY)
    build([200, 0])
    assert refresh.finish(SRC, src.parent, LATER, WEEKLY) is None
