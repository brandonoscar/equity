"""More faults a second reader found in the upload rules, one test each: copies whose state is older
than their files, dated-again copies, plans extended here, and two refreshes at once."""

from __future__ import annotations

import contextlib
import json
import random
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake_sync, refresh
from equity.lake_sync import pull_parts, pull_state, push

from .test_lake_sync import FakeBucket, make_store
from .test_upload_overlap import unsound
from .test_upload_safety import NEW, OLD, ONLY, SRC, Fails, copy, data, state

LATER = datetime(2026, 12, 29, tzinfo=UTC)
RULE = refresh.Rule(("*",), (), timedelta(days=7), "rebuild", None)


def test_pull_parts_brings_the_files_of_a_copy_with_only_an_old_state(tmp_path: Path) -> None:
    """The state was pulled before a refresh elsewhere; no Parquet was ever here."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD).parent)
    here = tmp_path / "here" / "lake"
    pull_state(make_store(bucket), here)
    job = copy(tmp_path, "job", ["d0", "d1"], build="n", at=NEW)
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    assert pull_parts(make_store(bucket), here, [SRC]) == 2


@pytest.mark.parametrize("days", [["d0", "d1"], ["d1", "d2"]])
@pytest.mark.parametrize("pull_first", [False, True])
def test_a_rebuild_accepted_then_carried_is_stored(
    tmp_path: Path, pull_first: bool, days: list[str]
) -> None:
    """The push of an accepted rebuild failed; the next run finds the source unchanged."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1"], build="a", at=OLD)
    push(make_store(bucket), a.parent)
    copy(tmp_path, "a", days, build="n", at=NEW)
    for i, day in enumerate(days):
        (a / "instrument" / f"{i:05d}.parquet").write_text(f"{day} as read again")
    assert refresh.carry(SRC, a.parent, LATER, RULE, {}) is not None
    if pull_first:
        pull_state(make_store(bucket), a.parent)
    push(make_store(bucket), a.parent, only=ONLY, mirror=True)
    assert data(bucket) == [f"{day} as read again" for day in days]


def test_a_whole_build_by_hand_after_a_carry_can_be_mirrored(tmp_path: Path) -> None:
    """Built again by `lake build`, which leaves _refreshed.json as it is."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1"], build="a", at=OLD)
    push(make_store(bucket), a.parent)
    refresh.carry(SRC, a.parent, LATER, RULE, {})
    push(make_store(bucket), a.parent, only=ONLY, mirror=True)
    copy(tmp_path, "a", ["d1", "d2"], build="hand")
    assert push(make_store(bucket), a.parent, only=ONLY, mirror=True).behind == {}
    assert data(bucket) == ["d1 as a read it", "d2 as a read it"]


@pytest.mark.parametrize("state_first", [False, True])
def test_links_of_a_single_store_source_can_be_stored(tmp_path: Path, state_first: bool) -> None:
    """The commands in equity.deed_links' docstring, for fl.hernando.or (single_store, listed in
    config/deed_links.yaml): pull-parts, run, push."""
    bucket = FakeBucket()
    src = copy(tmp_path, "job", ["d0"])
    (src / "_parts" / "00000.json").unlink()
    push(make_store(bucket), src.parent)
    here = tmp_path / "here" / "lake" / SRC
    if state_first:
        pull_state(make_store(bucket), here.parent)
    pull_parts(make_store(bucket), here.parent, [SRC])
    (here / "instrument_parcel").mkdir()
    (here / "instrument_parcel" / "deed_links.parquet").write_text("links")
    (here / "_counts.json").write_text('{"instrument": 1, "instrument_parcel": 1}')
    for _ in range(2):
        push(make_store(bucket), here.parent, only=ONLY)
        pull_state(make_store(bucket), here.parent)
    assert data(bucket, "instrument_parcel") == ["links"]


def test_pull_state_does_not_finish_a_plan_extended_here(tmp_path: Path) -> None:
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1"], build="a")
    push(make_store(bucket), a.parent)
    (a / "_plan.json").write_text(json.dumps([{"day": d} for d in ("d0", "d1", "d2")]))
    (a / "_counts.json").unlink()
    pull_state(make_store(bucket), a.parent)
    assert not (a / "_counts.json").exists()


def test_counts_cover_a_day_finished_only_here(tmp_path: Path) -> None:
    """d2 is finished here and not stored when a refresh of d0 and d1 is pulled."""
    bucket = FakeBucket()
    a = copy(tmp_path, "a", ["d0", "d1"], build="a", at=OLD)
    push(make_store(bucket), a.parent)
    copy(tmp_path, "a", ["d0", "d1", "d2"], build="a", at=OLD)
    job = copy(tmp_path, "job", ["d0", "d1"], build="n", at=NEW)
    pull_state(make_store(bucket), tmp_path / "job2" / "lake")
    (job / "_base.json").write_text(
        (tmp_path / "job2" / "lake" / SRC / "_base.json").read_text())  # fmt: skip
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    pull_state(make_store(bucket), a.parent)
    push(make_store(bucket), a.parent)
    s = state(bucket)
    n = sum(json.loads(v)["counts"]["instrument"] for k, v in s.items() if "_parts/" in k)
    assert "_counts.json" not in s or json.loads(s["_counts.json"]) == {"instrument": n}


def test_an_old_withdrawal_is_not_stored_again(tmp_path: Path) -> None:
    """A machine pulled the state while a rebuild was half stored; it was finished since. Its
    next, unfinished, longer plan must not pass for a refresh whose upload stopped."""
    bucket = Fails()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD).parent)
    job = copy(tmp_path, "job", ["d1", "d2"], build="n", at=NEW)
    bucket.left = 2
    with contextlib.suppress(OSError):
        push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    bucket.left = 10**9
    a = tmp_path / "a" / "lake" / SRC
    pull_state(make_store(bucket), a.parent)
    push(make_store(bucket), job.parent, only=ONLY, mirror=True)
    pull_state(make_store(bucket), a.parent)
    assert (a / "_counts.json").exists()
    (a / "_plan.json").write_text(json.dumps([{"day": d} for d in ("d1", "d2", "d3")]))
    (a / "_counts.json").unlink()
    push(make_store(bucket), a.parent)
    assert "_withdrawn.json" not in state(bucket)


class Mixed:
    """Pushes whose requests come in a seeded order, one at a time."""

    def __init__(self, bucket: FakeBucket, seed: int, n: int) -> None:
        self.bucket, self.rng, self.live = bucket, random.Random(seed), set(range(n))  # noqa: S311
        self.cond, self.turn = threading.Condition(), 0

    def store(self, me: int) -> lake_sync.Store:
        def call(method: str, url: str, body: lake_sync.Body, headers: dict[str, str]) -> bytes:
            with self.cond:
                assert self.cond.wait_for(lambda: self.turn == me, 20)
                out = self.bucket(method, url, body, headers)
                self.turn = self.rng.choice(sorted(self.live))
                self.cond.notify_all()
                return out

        s = make_store(self.bucket)
        s.transport = call
        return s

    def leave(self, me: int) -> None:
        with self.cond:
            self.live.discard(me)
            if self.live and self.turn == me:
                self.turn = min(self.live)
            self.cond.notify_all()


def test_a_refresh_that_gives_way_names_no_file_it_deleted(tmp_path: Path) -> None:
    """Refresh x (one day) deletes what it does not have, then finds the state of y (two days)
    stored meanwhile, and leaves it naming the files x deleted."""
    bucket = FakeBucket()
    push(make_store(bucket), copy(tmp_path, "first", ["d0", "d1"], build="f", at=OLD).parent)
    lakes = []
    for who, days in (("x", ["d0"]), ("y", ["d0", "d1"])):
        src = tmp_path / who / "lake" / SRC
        pull_state(make_store(bucket), src.parent)
        for old in (src / "_parts").glob("*"):
            old.unlink()
        lakes.append(copy(tmp_path, who, days, build=who, at=NEW).parent)
    done: list[object] = []

    def call(method: str, url: str, body: lake_sync.Body, headers: dict[str, str]) -> bytes:
        if method == "DELETE" and "instrument/00001" in str(body) and not done:
            done.append(push(make_store(bucket), lakes[1], only=ONLY, mirror=True).behind)
        return bucket(method, url, body, headers)

    store = make_store(bucket)
    store.transport = call
    push(store, lakes[0], only=ONLY, mirror=True)
    assert done == [{}]
    assert unsound(bucket) == []


def test_overlapping_refreshes_leave_a_true_state(tmp_path: Path) -> None:
    """Two refreshes of one source, their requests mixed at random. Only the locks (LAKE_LOCKS=1,
    Guard) rule out every overlap; without them this is how often one goes wrong: main was untrue in
    142 of the 400. An untrue state must stay rare, and an unfinished one must always say why."""
    bad: dict[str, list[int]] = {}
    for seed in range(400):
        rng = random.Random(seed)  # noqa: S311
        bucket, root = FakeBucket(), tmp_path / str(seed)
        push(make_store(bucket), copy(root, "first", ["d0", "d1"], build="f", at=OLD).parent)
        lakes = []
        for who in ("x", "y"):
            src = root / who / "lake" / SRC
            pull_state(make_store(bucket), src.parent)
            first, tables = rng.randint(0, 1), rng.choice(["instrument", "instrument party"])
            for old in (src / "_parts").glob("*"):
                old.unlink()
            lakes.append(copy(root, who, [f"d{first + i}" for i in range(rng.randint(1, 3))],
                              build=who, at=NEW, tables=tables).parent)  # fmt: skip
        mixed, reports = Mixed(bucket, seed, 2), {}

        def go(i: int, mixed: Mixed = mixed, reports: dict = reports, lakes: list = lakes) -> None:  # type: ignore[type-arg]
            try:
                reports[i] = push(mixed.store(i), lakes[i], only=ONLY, mirror=True).behind
            finally:
                mixed.leave(i)

        threads = [threading.Thread(target=go, args=(i,)) for i in (0, 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if unsound(bucket):
            bad.setdefault("unsound", []).append(seed)
        if {} not in reports.values():
            bad.setdefault("both refused", []).append(seed)
        if "_counts.json" not in state(bucket) and "_withdrawn.json" not in state(bucket):
            bad.setdefault("unfinished, and nothing says why", []).append(seed)
    assert len(bad.pop("unsound", [])) <= 8
    assert len(bad.pop("both refused", [])) <= 10  # withdrawn, so refreshed again
    assert bad == {}
