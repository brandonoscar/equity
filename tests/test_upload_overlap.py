"""Faults a second reader found in the upload rules, one test each: pushes that overlap, copies
dated again, re-cut plans and pull-parts over days built here. See tests/test_upload_safety.py."""

from __future__ import annotations

import contextlib
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake_sync, refresh
from equity.lake_sync import pull_state, push

from .test_lake_sync import FakeBucket, make_store
from .test_upload_safety import NEW, OLD, ONLY, SRC, Fails, copy, data, part, state


def unsound(bucket: FakeBucket) -> list[str]:
    """What the stored state says that the stored files do not bear out."""
    out = []
    for name, text in state(bucket).items():
        if not name.startswith("_parts/"):
            continue
        m = json.loads(text)
        for t, n in m["counts"].items():
            blob = bucket.objects.get(f"{SRC}/{t}/{name[7:12]}.parquet")
            if n and blob is None:
                out.append(f"{name}: {t} missing")
            elif n and blob and not blob.decode().startswith(m["params"]["day"] + " "):
                out.append(f"{name}: {t} is of another day")
    return out


class AtLastLook(FakeBucket):
    """Runs `then` before the last listing of the source's folder that precedes a state: the
    n-th listing of the top folder."""

    then: Callable[[], object] | None = None
    skip = 0

    def __call__(self, method: str, url: str, data: lake_sync.Body,
                 headers: dict[str, str]) -> bytes:  # fmt: skip
        if (
            self.then
            and "/object/list/" in url
            and isinstance(data, bytes)
            and json.loads(data)["prefix"] == f"{SRC}/"
        ):
            if self.skip == 0:
                then, self.then = self.then, None
                then()
            else:
                self.skip -= 1
        return super().__call__(method, url, data, headers)


@pytest.mark.parametrize("skip", range(1, 6))
def test_giving_way_leaves_the_state_true(tmp_path: Path, skip: int) -> None:
    """A loader and a refresh overlap. The refresh ends (data, deletions, state) between two
    requests of the loader, which then edits the refresh's state from what it wrote before."""
    bad = []
    for tables, days in (("instrument", ["d0", "d1"]), ("instrument party", ["d1", "d2"])):
        root = tmp_path / tables.replace(" ", "")
        bucket = AtLastLook()
        push(make_store(bucket), copy(root, "first", ["d0", "d1"], build="f", at=OLD,
                                      tables="instrument party").parent)  # fmt: skip
        a = root / "a" / "lake" / SRC
        pull_state(make_store(bucket), a.parent)
        job = root / "job" / "lake" / SRC
        pull_state(make_store(bucket), job.parent)
        copy(root, "job", days, build="job", at=NEW, tables=tables)
        # rows changed here without new markers, as equity.ref_links does, or a replay
        (a / "instrument").mkdir()
        (a / "party").mkdir()
        part(a, 0, "d0", "a", "f", "instrument party")
        bucket.skip = skip
        bucket.then = lambda b=bucket, j=job: push(make_store(b), j.parent, only=ONLY, mirror=True)
        push(make_store(bucket), a.parent)
        if bucket.then is not None:
            continue
        s = state(bucket)
        if json.loads(s["_refreshed.json"])["at"] == NEW:
            bad += unsound(bucket)
            # Unfinished only where the loader did write over a file of the refresh, and it says so.
            if "_counts.json" not in s and (
                "_withdrawn.json" not in s
                or not any(b" as a " in v for v in bucket.objects.values())
            ):
                bad.append("the refresh's finished build is called unfinished")
    assert bad == []


def test_pull_state_brings_the_new_counts_of_a_refresh(tmp_path: Path) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD).parent)
    kept = tmp_path / "kept" / "lake" / SRC
    pull_state(make_store(bucket), kept.parent)
    job = copy(tmp_path, "job", ["d0", "d1"], build="n", at=NEW)
    (job / "_counts.json").write_text('{"instrument": 500}')
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    pull_state(make_store(bucket), kept.parent)
    push(make_store(bucket), kept.parent)
    assert json.loads(state(bucket)["_counts.json"]) == {"instrument": 500}


def test_a_stop_mark_is_not_dropped_by_an_older_copy(tmp_path: Path) -> None:
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1", "d2"], done=1, build="a")
    push(make_store(bucket), a.parent)
    b = tmp_path / "b" / "lake" / SRC
    pull_state(make_store(bucket), b.parent)
    (b / "_stopped.json").write_text('{"error": "ChallengeError"}')
    push(make_store(bucket), b.parent)
    part(a, 1, "d1", "a", "a2")
    push(make_store(bucket), a.parent)
    assert "_stopped.json" in state(bucket)


def test_a_replan_of_parts_without_params_is_stored(tmp_path: Path) -> None:
    """Old markers say no day; a re-cut plan that is shorter has the part under a lower number."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1", "d2", "d3"], done=0)
    part(a, 3, "d3", "a")
    (a / "_parts" / "00003.json").write_text('{"counts": {"instrument": 1}}')
    push(make_store(bucket), a.parent)
    (a / "instrument" / "00003.parquet").rename(a / "instrument" / "00000.parquet")
    (a / "_parts" / "00003.json").rename(a / "_parts" / "00000.json")
    (a / "_plan.json").write_text(json.dumps([{"day": "d3"}, {"day": "d0-d2"}]))
    assert push(make_store(bucket), a.parent).behind == {}


def test_an_accepted_refresh_put_aside_leaves_no_new_date_on_old_data(tmp_path: Path) -> None:
    """The copy storage was made from, by the code before _base.json, refreshed here since. The
    push is refused and says to run pull-state, which puts the new files away and keeps the new
    date: the next push then stores the old days as refreshed today."""
    bucket = FakeBucket()
    first = copy(tmp_path, "one", ["d0", "d1"], at=OLD)
    push(make_store(bucket), first.parent)
    (first / "_base.json").unlink()
    copy(tmp_path, "one", ["d0", "d1"], build="n", at=NEW)
    for i in range(2):
        (first / "instrument" / f"{i:05d}.parquet").write_text(f"d{i} as read again")
    push(make_store(bucket), first.parent)
    pull_state(make_store(bucket), first.parent)
    push(make_store(bucket), first.parent)
    date = json.loads(state(bucket)["_refreshed.json"])["at"]
    assert (date == NEW) == (data(bucket) == ["d0 as read again", "d1 as read again"])


def test_a_pull_state_after_a_replan_leaves_a_copy_that_can_build(tmp_path: Path) -> None:
    """equity.lake.replan gave part 3 the number 0; pull-state before the push."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1", "d2", "d3"], done=0)
    part(a, 3, "d3", "a", "x")
    push(make_store(bucket), a.parent)
    (a / "instrument" / "00003.parquet").rename(a / "instrument" / "00000.parquet")
    (a / "_parts" / "00003.json").rename(a / "_parts" / "00000.json")
    (a / "_plan.json").write_text(json.dumps([{"day": d} for d in ("d3", "d0", "d1", "d2")]))
    for _ in range(2):
        pull_state(make_store(bucket), a.parent)
        push(make_store(bucket), a.parent)
    plan = json.loads((a / "_plan.json").read_text())
    for m in (a / "_parts").glob("*.json"):  # lake.build refuses a marker of another day
        assert json.loads(m.read_text())["params"] == plan[int(m.stem)]


@pytest.mark.parametrize("kind", ["single_store", "undated"])
def test_an_old_undated_copy_without_markers_replaces_nothing(tmp_path: Path, kind: str) -> None:
    bucket = FakeBucket()
    at = NEW if kind == "single_store" else ""
    for who, when in (("job", at), ("old", "")):
        src = copy(tmp_path, who, ["d0"], at=when)
        (src / "_parts" / "00000.json").unlink()
        (src / "_parts").rmdir()
        if who == "job":
            (src / "_counts.json").write_text('{"instrument": 9}')
            push(make_store(bucket), src.parent)
    push(make_store(bucket), src.parent)
    assert bucket.objects[f"{SRC}/instrument/00000.parquet"] == b"d0 as job read it"


@pytest.mark.parametrize("mirror", [False, True])
def test_a_carried_copy_deletes_no_day_added_since(tmp_path: Path, mirror: bool) -> None:
    """refresh.carry dates a copy again without reading anything. On a machine that kept its
    files, that passes for a newer rebuild: the day another machine added since is deleted."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1"], build="a", at=OLD)
    push(make_store(bucket), a.parent)
    b = tmp_path / "b" / "lake" / SRC
    pull_state(make_store(bucket), b.parent)
    (b / "_plan.json").write_text(json.dumps([{"day": d} for d in ("d0", "d1", "d2")]))
    (b / "instrument").mkdir()
    part(b, 2, "d2", "b", "b")
    assert push(make_store(bucket), b.parent).behind == {}
    rule = refresh.Rule(("*",), (), timedelta(days=7), "rebuild", None)
    assert refresh.carry(SRC, a.parent, datetime(2026, 12, 28, tzinfo=UTC), rule, {}) is not None
    pull_state(make_store(bucket), a.parent)
    push(make_store(bucket), a.parent, only=ONLY, mirror=mirror)
    assert "d2 as b read it" in data(bucket)


class Turns:
    """Two pushes that take turns, one request each, until one ends."""

    def __init__(self, bucket: FakeBucket) -> None:
        self.bucket, self.turn, self.gone = bucket, 0, set[int]()
        self.cond = threading.Condition()

    def store(self, me: int) -> lake_sync.Store:
        def call(method: str, url: str, body: lake_sync.Body, headers: dict[str, str]) -> bytes:
            with self.cond:
                self.cond.wait_for(lambda: self.turn == me or 1 - me in self.gone, 20)
                out = self.bucket(method, url, body, headers)
                self.turn = 1 - me
                self.cond.notify_all()
                return out

        s = make_store(self.bucket)
        s.transport = call
        return s

    def leave(self, me: int) -> None:
        with self.cond:
            self.gone.add(me)
            self.cond.notify_all()


def test_two_refreshes_at_once_do_not_both_give_up(tmp_path: Path) -> None:
    """One of two refreshes stored at the same moment must stand, as on main."""
    bucket = FakeBucket()
    first = copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD)
    push(make_store(bucket), first.parent)
    turns, reports = Turns(bucket), {}
    lakes = []
    for who in ("x", "y"):
        src = tmp_path / who / "lake" / SRC
        pull_state(make_store(bucket), src.parent)
        # the list moved by a day
        lakes.append(copy(tmp_path, who, ["d1", "d2"], build=who, at=NEW).parent)

    def go(i: int) -> None:
        try:
            reports[i] = push(turns.store(i), lakes[i], only=ONLY, mirror=True).behind
        finally:
            turns.leave(i)

    threads = [threading.Thread(target=go, args=(i,)) for i in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert unsound(bucket) == []
    assert {} in reports.values()
    assert "_counts.json" in state(bucket)


def test_pull_parts_does_not_overwrite_a_day_built_here(tmp_path: Path) -> None:
    """A refresh stopped after its withdrawal left the old files under the new plan's numbers. A
    machine that built one of those numbers since, not pushed yet, runs pull-parts."""
    bucket = Fails()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD).parent)
    job = copy(tmp_path, "job", ["d2", "d3"], build="n", at=NEW)
    bucket.left = 2
    with contextlib.suppress(OSError):
        push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    bucket.left = 10**9
    a = tmp_path / "a" / "lake" / SRC
    pull_state(make_store(bucket), a.parent)
    (a / "instrument").mkdir()
    (a / "_parts").mkdir(exist_ok=True)
    part(a, 0, "d2", "another machine", "a")
    lake_sync.pull_parts(make_store(bucket), a.parent, [SRC])
    push(make_store(bucket), a.parent)
    kept = [p.read_text() for p in (tmp_path / "a").rglob("*.parquet")]
    assert "d2 as another machine read it" in kept
    assert unsound(bucket) == []
