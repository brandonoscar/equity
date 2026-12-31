"""Ways for two loads to read one site, or for a busy site to look like a fault (equity.site_lease),
from the review of 2026-12-28. Offline: the bucket, the clock and the sites are made up."""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import alarms, lake, lake_sync, refresh, site_lease, source_lock
from equity.lake_sync import LockedError, Store
from equity.site_lease import Group, acquire

from .test_lake_sync import make_store
from .test_site_lease import NEBRASKA, Bucket, Clock

COUNTIES = ["ne.adams.recorder_index", "ne.antelope.recorder_index", "ne.banner.recorder_index"]


# 1. The lease when storage hangs -----------------------------------------------------------------


def test_storage_that_hangs_does_not_outlast_the_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real transport waits 600 s a try and Store tries six times, in the thread that is meant
    to stop the load: it must still say Lost before another loader can take the site."""
    bucket, clock = Bucket(), Clock()
    lease = acquire(make_store(bucket), NEBRASKA, "one", clock)

    def hang(req: Any, timeout: float, context: Any) -> Any:
        clock.on(seconds=timeout)
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", hang)
    lease.store = Store(base_url="https://s.test/storage/v1", log=lambda m: None,
                        sleep=lambda s: clock.on(seconds=s))  # fmt: skip
    clock.on(minutes=5)
    lapse = datetime.fromisoformat(lease.locks[0].until)
    with contextlib.suppress(site_lease.Lost):
        lease.tick()
    late = (clock.at - lapse).total_seconds() / 60
    assert clock.at < lapse, f"tick came back {late:.0f} min after the lease had lapsed"


def test_a_take_whose_answer_is_lost_leaves_no_lease() -> None:
    """Storage made the file, the answer did not arrive: nobody loads, and nobody else may."""
    bucket, clock = Bucket(), Clock()
    store = make_store(bucket)

    def cut(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        answer = bucket(method, url, data, headers)
        if headers.get("x-upsert") == "false":
            raise OSError("connection reset")
        return answer

    store.transport = cut
    lease = acquire(store, NEBRASKA, "one", clock)  # the file is there and is its own
    with pytest.raises(LockedError, match="one"):
        acquire(make_store(bucket), NEBRASKA, "two", clock)
    lease.release()
    acquire(make_store(bucket), NEBRASKA, "two", clock)


@pytest.mark.parametrize("taken", [True, False], ids=["another loader took it", "nobody did"])
def test_a_take_that_never_arrived_leaves_the_site_to_others(taken: bool) -> None:
    bucket, clock, tries = Bucket(), Clock(), [0]
    store = make_store(bucket)

    def cut(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        if headers.get("x-upsert") == "false":
            tries[0] += 1
            if taken and tries[0] == 1:
                acquire(make_store(bucket), NEBRASKA, "two", clock)  # at that very moment
            raise OSError("connection reset")
        return bucket(method, url, data, headers)

    store.transport = cut
    if taken:  # busy, not a fault: the build is tried again
        with pytest.raises(LockedError, match="taken by another loader"):
            acquire(store, NEBRASKA, "one", clock)
        with pytest.raises(LockedError, match="two"):
            acquire(make_store(bucket), NEBRASKA, "three", clock)
    else:
        with pytest.raises(OSError, match="reset"):
            acquire(store, NEBRASKA, "one", clock)
        acquire(make_store(bucket), NEBRASKA, "three", clock)
    assert tries[0] == 3


def test_a_load_is_stopped_in_time_while_storage_hangs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The renewal never comes back: the clock is looked at all the same."""
    bucket, clock, stopped, hung = Bucket(), Clock(), threading.Event(), threading.Event()
    monkeypatch.setattr(site_lease, "LOOK_S", 0.01)
    monkeypatch.setattr(site_lease, "ANSWER_S", 0.01)
    monkeypatch.setattr(source_lock, "_now", clock)
    store = make_store(bucket)
    with site_lease.hold(store, COUNTIES[0], "one", stopped.set):
        store.transport = lambda *a: (bool(hung.wait(5)) and b"") or b""
        clock.on(minutes=6)
        time.sleep(0.1)
        clock.on(minutes=23)
        assert stopped.wait(2)
    hung.set()


# 2. A run ----------------------------------------------------------------------------------------


@pytest.fixture
def leased_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """lake run with builds that take real leases on a made-up bucket; returns what loaded."""

    def go(sources: list[str], killed: str) -> list[str]:
        bucket, clock, tick = Bucket(), Clock(), [0.0]
        loaded: list[str] = []

        class Program:
            def __init__(self, command: list[str], **_: Any) -> None:
                self.sid, self.left = command[-1], 3
                self.returncode = 0
                try:
                    self.lease = acquire(make_store(bucket), NEBRASKA, self.sid, clock)
                except LockedError:
                    self.returncode, self.left = site_lease.BUSY, 1

            def poll(self) -> int | None:
                self.left -= 1
                if self.left > 0:
                    return None
                if self.sid == killed:
                    self.returncode = -9  # out of memory: nothing is given back
                elif self.returncode == 0:
                    self.lease.release()
                    loaded.append(self.sid)
                return self.returncode

        def sleep(s: float) -> None:
            tick[0] += s
            clock.on(seconds=s)

        monkeypatch.setattr(lake, "DATA", tmp_path)
        monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
        monkeypatch.setattr(lake, "build_catalog", lambda: [])
        monkeypatch.setattr(subprocess, "Popen", Program)
        monkeypatch.setattr(time, "sleep", sleep)
        monkeypatch.setattr(time, "monotonic", lambda: tick[0])
        lake.run_all(1, 0.0, sources)
        print(f"run ended after {tick[0]:.0f} s; loaded {loaded}")
        return loaded

    return go


def test_one_killed_build_does_not_end_the_run_for_its_site(
    leased_run: Callable[..., list[str]],
) -> None:
    """Its lease lapses in 30 minutes; a hosted job has five hours."""
    assert leased_run(COUNTIES, killed=COUNTIES[0]) == COUNTIES[1:]


def test_a_busy_site_is_no_failure_to_the_alarms() -> None:
    log = "".join(f"start {s} on h (free 9 GB)\ndone {s} rc={site_lease.BUSY}\nbusy {s}: x\n"
                  for s in COUNTIES)  # fmt: skip
    work = alarms.count_work("build", log)
    assert (work.done, work.failed, work.unfinished) == (0, 0, 0)


def test_a_busy_site_is_no_failed_refresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """refresh start, `lake run` answers busy, refresh finish: as in refresh.yml."""
    monkeypatch.setenv("SITE_LEASE", "1")
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    bucket = Bucket()
    monkeypatch.setattr(lake, "_store", lambda: make_store(bucket))
    other = acquire(make_store(bucket), NEBRASKA, "another loader")
    src = tmp_path / "ne.adams.recorder_index"
    (src / "_parts").mkdir(parents=True)
    (src / "_plan.json").write_text('[{"day": "1"}]')
    (src / lake_sync.UNACCEPTED).write_text("rebuild")
    rule = next(r for r in refresh.rules() if r.mode != "append")
    now = datetime(2026, 1, 10, tzinfo=UTC)
    for n in range(4):
        assert lake.main(["build", src.name]) == site_lease.BUSY
        assert refresh.finish(src.name, tmp_path, now + timedelta(days=n), rule) is None
        assert refresh.failed_try(src) is None
    other.release()
    monkeypatch.setattr(lake, "build", lambda sid: 1 / 0)
    assert lake.main(["build", src.name]) == 1  # the site was free, and the build did not finish
    assert refresh.finish(src.name, tmp_path, now, rule) is None
    assert (refresh.failed_try(src) or {})["tries"] == 1


# 3. Websites -------------------------------------------------------------------------------------


def test_sources_of_one_website_share_its_lease() -> None:
    from equity.adapters.registry import REGISTRY

    keys: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for cls in REGISTRY:
        url = getattr(cls, "layer_url", "") or getattr(cls, "url", "")
        if not isinstance(url, str) or not url:
            url = str(cls().source_row().get("base_url") or "")
        if isinstance(cls.__dict__.get("url"), property) or not isinstance(
            getattr(cls, "url", ""), str):  # fmt: skip
            url = str(cls().url)
        if host := urllib.parse.urlsplit(url).netloc:
            keys[host][site_lease.groups(cls.source_id)[0].name].append(cls.source_id)
    split = {h: dict(v) for h, v in keys.items() if len(v) > 1}
    assert split == {}


def test_www_is_the_same_website() -> None:
    from equity.adapters.registry import REGISTRY

    names = {site_lease.groups(c.source_id)[0].name for c in REGISTRY}
    both = sorted(n for n in names if "site.www." + n.removeprefix("site.") in names)
    assert both == []


# 4. Data -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("single", [False, True])
def test_a_stop_at_any_line_of_a_build_leaves_no_half_part(
    single: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lease ends a load with SystemExit, raised wherever the main thread is. Raised here at
    the first and the last pass of every line that builds, exports or marks a part."""
    import duckdb

    from .test_ingest import Planned

    class Source(Planned):
        single_store = single

    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Source)
    names = {"build", "load", "export_part", "mark_part", "write_whole", "_build_single_store",
             "run"}  # fmt: skip
    files = {lake.__file__, lake_sync.__file__, sys.modules["equity.ingest"].__file__}

    def build(at: tuple[str, int, int] | None, seen: dict[tuple[str, int], int], n: int) -> Path:
        root = tmp_path / str(n)
        monkeypatch.setattr(lake, "LAKE", root / "lake")
        monkeypatch.setattr(lake, "WORK", root / "work")
        fired = False

        def trace(frame: Any, event: str, arg: Any) -> Any:
            nonlocal fired
            if frame.f_code.co_filename not in files or frame.f_code.co_name not in names:
                return None
            if event == "line" and not fired:
                key = (frame.f_code.co_filename, frame.f_lineno)
                seen[key] = seen.get(key, 0) + 1
                if at and key == at[:2] and seen[key] == at[2]:
                    fired = True
                    raise SystemExit(143)
            return trace

        before = sys.gettrace()  # the coverage report's, which counts the tests after this one
        sys.settrace(trace)
        try:
            lake.build("test.tiny", raw_dir=root / "raw")
        except SystemExit:
            pass
        finally:
            sys.settrace(before)
        return root / "lake" / "test.tiny"

    def rows(out: Path) -> dict[str, int]:
        con = duckdb.connect()
        return {
            d.name: con.execute(f"SELECT count(*) FROM '{d}/*.parquet'").fetchall()[0][0]
            for d in out.iterdir()
            if d.is_dir() and list(d.glob("*.parquet"))
        }

    lines: dict[tuple[str, int], int] = {}
    whole = build(None, lines, 0)
    want, counts = rows(whole), json.loads((whole / "_counts.json").read_text())
    stops = sorted({(f, ln, k) for (f, ln), last in lines.items() for k in (1, last)})
    bad = []
    for n, stop in enumerate(stops, 1):
        out = build(stop, {}, n)
        where = f"{Path(stop[0]).name}:{stop[1]}#{stop[2]}"
        for m in (out / "_parts").glob("*.json"):
            for table, k in json.loads(m.read_text())["counts"].items():
                f = out / table / f"{m.stem}.parquet"
                if not f.exists() or rows(out)[table] < k:
                    bad.append(f"{where}: marker {m.name} without {table}")
        done = out / "_counts.json"
        if done.exists() and (not done.read_text() or rows(out) != want):
            bad.append(f"{where}: _counts.json of a part that is not whole")
        if not done.exists():
            try:
                again = lake.build("test.tiny", raw_dir=tmp_path / str(n) / "raw")
            except Exception as exc:
                bad.append(f"{where}: next build fails: {exc!r}")
                continue
            if again != counts or rows(out) != want:
                bad.append(f"{where}: next build differs")
    print(f"{len(stops)} stops")
    assert bad == []


def test_release_after_a_takeover_leaves_the_new_holder() -> None:
    bucket, clock = Bucket(), Clock()
    pair = [Group("site.a"), Group("group.tyler.tx")]
    old = acquire(make_store(bucket), pair, "old", clock)
    clock.on(minutes=31)
    acquire(make_store(bucket), pair, "new", clock)
    with pytest.raises(site_lease.Lost):
        old.tick()
    old.release()
    for group in pair:
        with pytest.raises(LockedError, match="new"):
            source_lock.take(make_store(bucket), group.name, "third", 1, clock)
