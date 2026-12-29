"""Two loaders can never lose, overwrite or block each other's data (tests/loader_sim.py).

The simulation runs a few hundred made-up histories. To search further, for example ten thousand
histories of three machines:

    LOADER_SIM_SEEDS=10000 uv run pytest tests/test_loader_simulation.py -k holds --no-cov
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake, lake_sync, source_lock
from equity.lake_sync import Store, pull_state, push

from .loader_sim import play
from .test_lake_sync import FakeBucket, make_store

SEEDS = int(os.environ.get("LOADER_SIM_SEEDS", "60"))
NO_REFRESH = frozenset({"load", "push", "prune", "pull"})
SRC = "xx.made_up.recorder"


@pytest.mark.parametrize(
    ("mode", "machines", "commands"),
    [
        ("locks", 3, None),
        ("apart", 2, None),
        ("apart", 3, None),
        # Without locks, two pushes at the same moment are safe for loads. Two refreshes are not:
        # that needs LAKE_LOCKS=1 (see test_overlapping_refreshes_need_the_locks).
        ("racing", 3, NO_REFRESH),
    ],
)
def test_no_history_breaks_a_rule_and_all_three_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    mode: str, machines: int, commands: frozenset[str] | None,
) -> None:  # fmt: skip
    assert play(monkeypatch, tmp_path, range(SEEDS), machines, mode, commands) == ""


def test_overlapping_refreshes_need_the_locks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the locks are for, and what this file does not promise without them."""
    assert play(monkeypatch, tmp_path, range(60), 2, "racing") != ""


# The simulation must be able to find the faults it is there for. Each old behavior is put back,
# and has to be caught. ---------------------------------------------------------------------------


def push_by_name(self: lake_sync._SourcePush) -> None:
    """The push of 2026-12-25: every changed file in the order of its name, `_parts` first."""
    name, folder = self.src.name, self.src
    lake_sync.write_bundle(folder)
    for p in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = p.relative_to(folder)
        if p.name in lake_sync.LOCAL_ONLY or p.suffix == ".tmp":
            continue
        stored, _ = self.store.list_files(f"{name}/{rel.parent.as_posix()}/".replace("/./", "/"))
        if not lake_sync._same(p, p.stat().st_size, stored.get(p.name)):
            self.store.upload(f"{name}/{rel.as_posix()}", p)


def pull_what_the_state_names(
    store: Store, folder: Path, only: frozenset[str] | None = None
) -> int:
    """The pull-state before: the stored state's files, where this copy has none."""
    n = 0
    for name in only or ():
        if lake_sync.BUNDLE not in store.list_dir(f"{name}/")[0]:
            continue
        for rel, text in json.loads(store.download(f"{name}/{lake_sync.BUNDLE}")).items():
            if not (folder / name / rel).exists():
                (folder / name / rel).parent.mkdir(parents=True, exist_ok=True)
                (folder / name / rel).write_text(text)
                n += 1
    return n


@pytest.mark.parametrize(
    ("target", "old", "rule"),
    [
        ("_SourcePush.run", push_by_name, "marker before data"),
        ("_SourcePush.run", push_by_name, "lost"),
        ("_missing", lambda copy, stored: [], "lost"),
        ("another_fetch", lambda marker, other: False, "lost"),
        ("pull_state", pull_what_the_state_names, "stuck"),
    ],
)
def test_the_simulation_catches_the_old_faults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str, old: object, rule: str
) -> None:
    monkeypatch.setattr(f"equity.lake_sync.{target}", old)
    only = "order" if rule == "marker before data" else rule
    found = play(monkeypatch, tmp_path, range(200), 2, "apart", NO_REFRESH, rules=(only,))
    assert f": {rule}" in found.splitlines()[0]


# The faults that happened or were found, one by one. ----------------------------------------------


def machine(tmp_path: Path, name: str, days: int, done: int, tables: str = "instrument") -> Path:
    """A lake folder in which `done` of `days` partitions were fetched here."""
    src = tmp_path / name / SRC
    for table in tables.split():
        (src / table).mkdir(parents=True)
    write_plan(src, [f"d{i}" for i in range(days)])
    for i in range(done):
        fetch(src, i, f"d{i}", tables)
    if done == days:
        (src / "_counts.json").write_text(json.dumps({t: days for t in tables.split()}))
    return src


def write_plan(src: Path, days: list[str]) -> None:
    (src / "_plan.json").write_text(json.dumps([{"day": d} for d in days]))


def fetch(src: Path, i: int, day: str, tables: str = "instrument") -> None:
    for table in tables.split():
        (src / table / f"{i:05d}.parquet").write_text(f"{day} as {src.parent.name} read it")
    lake.mark_part(src, f"{i:05d}", {"day": day}, {t: 1 for t in tables.split()})


def finished(bucket: FakeBucket) -> list[str]:
    state = json.loads(bucket.objects[f"{SRC}/_state.json"])
    return sorted(json.loads(v)["params"]["day"] for k, v in state.items() if "_parts/" in k)


def body(bucket: FakeBucket, key: str) -> str:
    return bucket.objects[f"{SRC}/{key}"].decode()


def test_a_queue_restarted_from_nothing_replaces_no_stored_day(tmp_path: Path) -> None:
    """2026-12-25: a new container built six sources from day one and stored them over the rest.
    A copy as long as the stored one is caught too: PR 359 compared the numbers only."""
    bucket, store_of = FakeBucket(), make_store
    push(store_of(bucket), machine(tmp_path, "first", 3, 2).parent)
    before = dict(bucket.objects)
    for name, done in (("shorter", 1), ("as_long", 2), ("longer", 3)):
        r = push(store_of(bucket), machine(tmp_path, name, 3, done).parent)
        assert "00000.json" in r.behind[SRC]
        assert bucket.objects == before


def test_a_push_stopped_before_its_state_blocks_nobody(tmp_path: Path) -> None:
    """The first stuck case of PR 359: markers stored, state not. No machine could push again."""
    bucket = FakeBucket()
    first = machine(tmp_path, "first", 3, 1)
    push(make_store(bucket), first.parent)
    state = bucket.objects[f"{SRC}/_state.json"]
    fetch(first, 1, "d1")
    push(make_store(bucket), first.parent)
    bucket.objects[f"{SRC}/_state.json"] = state  # as if stopped just before it
    other = tmp_path / "other" / SRC
    pull_state(make_store(bucket), other.parent)
    assert sorted(p.name for p in (other / "_parts").iterdir()) == ["00000.json", "00001.json"]
    (other / "instrument").mkdir()
    fetch(other, 2, "d2")
    r = push(make_store(bucket), other.parent)
    assert r.behind == {} and finished(bucket) == ["d0", "d1", "d2"]
    assert body(bucket, "instrument/00001.parquet") == "d1 as first read it"


def test_a_rebuild_with_fewer_parts_blocks_nobody(tmp_path: Path) -> None:
    """The second stuck case: the old build's last markers stayed stored, for a day the new plan
    does not have, and every later push was refused for lacking them."""
    bucket = FakeBucket()
    push(make_store(bucket), machine(tmp_path, "first", 3, 3).parent)
    again = machine(tmp_path, "again", 2, 2)
    push(make_store(bucket), again.parent, only=frozenset({SRC}), mirror=True)
    assert finished(bucket) == ["d0", "d1"]
    assert f"{SRC}/_parts/00002.json" not in bucket.objects
    assert f"{SRC}/instrument/00002.parquet" not in bucket.objects
    # An old push may have left such a marker already: it counts for nothing.
    bucket.objects[f"{SRC}/_parts/00002.json"] = b'{"params": {"day": "d2"}, "counts": {}}'
    other = tmp_path / "other" / SRC
    pull_state(make_store(bucket), other.parent)
    assert not (other / "_parts" / "00002.json").exists()
    assert lake_sync.stored_ahead(make_store(bucket), other) == []
    assert push(make_store(bucket), other.parent).behind == {}


class Stops(FakeBucket):
    """A bucket whose client dies after `left` more changes."""

    left = 10**9

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if method == "DELETE" or (method == "POST" and "/object/list/" not in url):
            if self.left <= 0:
                raise KeyboardInterrupt
            self.left -= 1
        return super().__call__(method, url, data, headers)


def test_a_rebuild_stopped_anywhere_never_passes_one_day_for_another(tmp_path: Path) -> None:
    """A rebuild cut into other days writes its files over the old ones of the same number."""
    for stop in range(12):
        bucket, root = Stops(), tmp_path / str(stop)
        push(make_store(bucket), machine(root, "first", 3, 3, "instrument party").parent)
        again = machine(root, "again", 2, 0, "instrument party")
        write_plan(again, ["d1", "d2"])
        for i, day in enumerate(("d1", "d2")):
            fetch(again, i, day, "instrument party")
        (again / "_counts.json").write_text('{"instrument": 2, "party": 2}')
        bucket.left = stop
        with contextlib.suppress(KeyboardInterrupt):
            push(make_store(bucket), again.parent, only=frozenset({SRC}), mirror=True)
        state = json.loads(body(bucket, "_state.json"))
        for key in (k for k in state if k.startswith("_parts/")):
            day = json.loads(state[key])["params"]["day"]
            for table in ("instrument", "party"):
                assert body(bucket, f"{table}/{key[7:12]}.parquet").startswith(day), stop
        bucket.left = 10**9
        push(make_store(bucket), again.parent, only=frozenset({SRC}), mirror=True)
        assert finished(bucket) == ["d1", "d2"]


class Meanwhile(FakeBucket):
    """A bucket during whose first upload something else happens on the machine."""

    then: Callable[[], None] | None = None

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if self.then and method == "POST" and "/object/list/" not in url:
            then, self.then = self.then, None
            then()
        return super().__call__(method, url, data, headers)


def test_a_part_finished_during_a_push_is_not_deleted_unstored(tmp_path: Path) -> None:
    """Found by the simulation, once in 10,000 histories. The build finished its last day while
    `push --prune-finished` was storing the day before. Storage had a file of that number and
    size left from an older build, so the new day's file was deleted here as stored."""
    bucket = Meanwhile()
    bucket.objects[f"{SRC}/instrument/00001.parquet"] = b"d9 as first read it"
    src = machine(tmp_path, "first", 2, 1)

    def last_day() -> None:
        fetch(src, 1, "d1")
        (src / "_counts.json").write_text('{"instrument": 2}')

    bucket.then = last_day
    assert push(make_store(bucket), src.parent, prune_finished=True).pruned == []
    assert (src / "instrument" / "00001.parquet").read_text() == "d1 as first read it"
    assert push(make_store(bucket), src.parent, prune_finished=True).pruned == [SRC]
    assert body(bucket, "instrument/00001.parquet") == "d1 as first read it"


def test_a_mirror_does_not_replace_what_another_push_was_storing(tmp_path: Path) -> None:
    """Found by the simulation, once in 10,000 histories: the state had not changed, but another
    machine had stored two days beside it before it was stopped."""
    bucket = FakeBucket()
    first = machine(tmp_path, "first", 2, 0)
    push(make_store(bucket), first.parent)
    state = bucket.objects[f"{SRC}/_state.json"]
    push(make_store(bucket), machine(tmp_path, "other", 2, 2).parent)
    bucket.objects[f"{SRC}/_state.json"] = state  # as if stopped just before it
    for i in range(2):
        fetch(first, i, f"d{i}")
    (first / "_counts.json").write_text('{"instrument": 2}')
    before = dict(bucket.objects)
    r = push(make_store(bucket), first.parent, only=frozenset({SRC}), mirror=True)
    assert SRC in r.behind and bucket.objects == before
    pull_state(make_store(bucket), first.parent)
    assert push(make_store(bucket), first.parent).behind == {}
    assert finished(bucket) == ["d0", "d1"]
    assert body(bucket, "instrument/00000.parquet") == "d0 as other read it"


def test_a_marker_deleted_by_a_stopped_push_is_still_in_the_state(tmp_path: Path) -> None:
    """Found by the simulation, three times in 8,100 histories. A push that was to store a rebuild
    deleted a day's marker and was stopped. Another machine's push, level with the state, then
    wrote the state without that day, whose data was there."""
    bucket = FakeBucket()
    push(make_store(bucket), machine(tmp_path, "first", 3, 3).parent)
    level = machine(tmp_path, "level", 3, 0)
    pull_state(make_store(bucket), level.parent)
    del bucket.objects[f"{SRC}/_parts/00002.json"]
    (level / "_quality.json").write_text("{}")
    push(make_store(bucket), level.parent)
    assert finished(bucket) == ["d0", "d1", "d2"]


def test_a_mirror_of_an_old_rebuild_does_not_replace_what_came_after(tmp_path: Path) -> None:
    """Found by the simulation, once in 8,100 histories. Storage had moved on from the rebuild this
    copy made, to a build that says nothing of a refresh."""
    bucket = FakeBucket()
    first = machine(tmp_path, "first", 2, 2)
    (first / "_refreshed.json").write_text('{"at": "2026-01-10T00:15:24+00:00", "mode": "rebuild"}')
    push(make_store(bucket), first.parent, only=frozenset({SRC}), mirror=True)
    by_hand = machine(tmp_path, "by_hand", 2, 2)
    push(make_store(bucket), by_hand.parent, only=frozenset({SRC}), mirror=True)
    before = dict(bucket.objects)
    assert body(bucket, "instrument/00000.parquet") == "d0 as by_hand read it"
    r = push(make_store(bucket), first.parent, only=frozenset({SRC}), mirror=True)
    assert SRC in r.behind and bucket.objects == before


def test_what_a_copy_held_is_set_aside_not_deleted(tmp_path: Path) -> None:
    """Two machines read the same days; the second gives way and keeps its files on disk."""
    bucket = FakeBucket()
    push(make_store(bucket), machine(tmp_path, "first", 3, 2).parent)
    late = machine(tmp_path, "late", 3, 3)
    pull_state(make_store(bucket), late.parent)
    kept = sorted(p.read_text() for p in (tmp_path / "set_aside").rglob("*.parquet"))
    assert kept == ["d0 as late read it", "d1 as late read it"]
    assert push(make_store(bucket), late.parent).behind == {}
    assert finished(bucket) == ["d0", "d1", "d2"]
    assert body(bucket, "instrument/00001.parquet") == "d1 as first read it"
    assert body(bucket, "instrument/00002.parquet") == "d2 as late read it"


def test_a_part_too_big_for_storage_is_not_called_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bucket = FakeBucket()
    src = machine(tmp_path, "first", 2, 2)
    monkeypatch.setattr(lake_sync, "MAX_BYTES", 400)
    (src / "instrument" / "00001.parquet").write_text("d1" * 400)
    r = push(make_store(bucket), src.parent)
    assert r.too_big == [f"{SRC}/instrument/00001.parquet"]
    assert finished(bucket) == ["d0"]
    assert f"{SRC}/_parts/00001.json" not in bucket.objects


def test_a_refresh_date_and_the_finished_record_are_not_dropped(tmp_path: Path) -> None:
    """A copy pulled while a refresh was being stored had its days but not that it was finished,
    and stored the source as unfinished and never refreshed."""
    bucket = FakeBucket()
    first = machine(tmp_path, "first", 2, 2)
    push(make_store(bucket), first.parent)
    other = tmp_path / "other" / SRC
    pull_state(make_store(bucket), other.parent)
    (other / "_counts.json").unlink()
    (first / "_refreshed.json").write_text('{"at": "2026-12-28T00:00:00+00:00", "counts": {}}')
    push(make_store(bucket), first.parent)
    assert push(make_store(bucket), other.parent).behind == {
        SRC: ["_counts.json", "_refreshed.json"]
    }
    pull_state(make_store(bucket), other.parent)
    assert push(make_store(bucket), other.parent).behind == {}
    assert {"_counts.json", "_refreshed.json"} <= json.loads(body(bucket, "_state.json")).keys()


def test_two_real_builds_of_one_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With the real equity.lake.build: its markers tell two fetches of one day apart, and a
    replay of the kept raw files is still the same fetch."""
    from .test_ingest import Planned

    bucket = FakeBucket()
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Planned)
    for name in ("one", "two"):
        monkeypatch.setattr(lake, "LAKE", tmp_path / name)
        monkeypatch.setattr(lake, "WORK", tmp_path / "work")
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    push(make_store(bucket), tmp_path / "one")
    r = push(make_store(bucket), tmp_path / "two")
    assert r.behind == {"test.tiny": ["00000.json", "00001.json"]}
    monkeypatch.setattr(lake, "LAKE", tmp_path / "one")
    lake.replay("test.tiny", raw_dir=tmp_path / "raw")
    assert push(make_store(bucket), tmp_path / "one").behind == {}


def test_a_machine_that_slept_looks_at_its_lock_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The time since the last look was read from a clock that stands still while a machine is
    suspended, so a loader that slept past its lock went on storing."""
    now = [datetime(2026, 1, 10, tzinfo=UTC)]
    looks: list[datetime] = []
    lock = source_lock.Lock(SRC, 1, "me", "t", "", "")
    monkeypatch.setattr(source_lock, "_now", lambda: now[0])
    monkeypatch.setattr(source_lock, "keep", lambda *a: looks.append(now[0]) or lock)
    (tmp_path / SRC).mkdir()
    guard = lake_sync.Guard(make_store(FakeBucket()), tmp_path / SRC, "me")
    guard.hold()
    now[0] += timedelta(minutes=9)
    guard.hold()
    assert len(looks) == 1
    now[0] += timedelta(hours=4)  # asleep: no program ran, and no other clock moved
    guard.hold()
    assert len(looks) == 2
