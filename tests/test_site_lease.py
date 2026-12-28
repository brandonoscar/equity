"""One loader per website across sessions and GitHub jobs (equity.site_lease). Offline: the bucket,
the clock and the sites are made up."""

from __future__ import annotations

import io
import json
import os
import random
import signal
import subprocess
import threading
import time
import urllib.error
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import lake, lake_sync, site_lease, source_lock
from equity.lake_sync import LockedError, Store
from equity.site_lease import Group, acquire, groups, groups_of

from .test_lake_sync import FakeBucket, make_store

T0 = datetime(2026, 1, 10, tzinfo=UTC)
NEBRASKA = [Group("site.www.nebraskadeedsonline.us")]


class Bucket(FakeBucket):
    """Refuses to create a file that exists, as the real storage is documented to."""

    down = False

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if self.down:
            raise urllib.error.URLError("unreachable")
        key = url.partition("/object/lake/")[2]
        if headers.get("x-upsert") == "false" and key in self.objects:
            raise urllib.error.HTTPError(url, 409, "Conflict", {}, io.BytesIO(b""))  # type: ignore[arg-type]
        return super().__call__(method, url, data, headers)


@dataclass
class Clock:
    at: datetime = T0

    def __call__(self) -> datetime:
        return self.at

    def on(self, **by: float) -> None:
        self.at += timedelta(**by)


# What a source needs ------------------------------------------------------------------------------


def test_sources_of_one_website_need_the_same_thing() -> None:
    assert groups("ne.adams.recorder_index") == groups("ne.york.recorder_index") == NEBRASKA


def test_every_tyler_county_is_in_the_group_of_its_state() -> None:
    """Owner ruling 2026-12-17: two Tyler loads at once in all, one of them in Texas. Wichita runs
    another Tyler program on Tyler's servers, and counts."""
    from equity.adapters.registry import REGISTRY

    texas, other = Group("group.tyler.tx"), Group("group.tyler.other")
    assert groups("tx.ector.recorder_index")[1:] == [texas]
    assert groups("tx.wichita.recorder_index")[1:] == [texas]
    assert groups("id.ada.recorder_index")[1:] == [other]
    tyler = [c.source_id for c in REGISTRY
             if any(k.__name__ == "TylerSelfService" for k in c.__mro__)]  # fmt: skip
    assert len(tyler) > 50
    for sid in tyler:
        assert groups(sid)[1:] == [texas if sid.startswith("tx.") else other]


def test_a_port_and_capitals_make_a_name_storage_takes() -> None:
    (site,) = groups_of("tx.a.recorder_index", "Records.County.org:8008", frozenset(), [])
    assert source_lock.SOURCE.fullmatch(site.name) and site.name == "site.records.county.org_8008"


# One lease ----------------------------------------------------------------------------------------


def test_a_second_loader_is_refused_and_told_who_has_the_site() -> None:
    bucket, clock = Bucket(), Clock()
    lease = acquire(make_store(bucket), NEBRASKA, "GitHub run 812", clock)
    with pytest.raises(LockedError, match="GitHub run 812"):
        acquire(make_store(bucket), NEBRASKA, "a session", clock)
    lease.release()
    acquire(make_store(bucket), NEBRASKA, "a session", clock)


def test_a_refused_loader_keeps_nothing() -> None:
    """It got its own website, then found the vendor's group full."""
    bucket, clock = Bucket(), Clock()
    texas = Group("group.tyler.tx")
    acquire(make_store(bucket), [Group("site.a"), texas], "one", clock)
    with pytest.raises(LockedError):
        acquire(make_store(bucket), [Group("site.b"), texas], "two", clock)
    acquire(make_store(bucket), [Group("site.b")], "three", clock)


def test_a_group_of_two_takes_two() -> None:
    bucket, clock, pair = Bucket(), Clock(), [Group("group.x.other", 2)]
    first = acquire(make_store(bucket), pair, "one", clock)
    acquire(make_store(bucket), pair, "two", clock)
    with pytest.raises(LockedError):
        acquire(make_store(bucket), pair, "three", clock)
    first.release()
    acquire(make_store(bucket), pair, "three", clock)


def test_a_dead_machine_holds_the_site_for_half_an_hour() -> None:
    bucket, clock = Bucket(), Clock()
    acquire(make_store(bucket), NEBRASKA, "killed", clock)
    clock.on(minutes=29)
    with pytest.raises(LockedError):
        acquire(make_store(bucket), NEBRASKA, "next", clock)
    clock.on(minutes=1)
    acquire(make_store(bucket), NEBRASKA, "next", clock)


def test_a_long_load_keeps_the_site() -> None:
    bucket, clock = Bucket(), Clock()
    lease = acquire(make_store(bucket), NEBRASKA, "long", clock)
    for _ in range(100):
        clock.on(minutes=4)
        lease.tick()
        with pytest.raises(LockedError):
            acquire(make_store(bucket), NEBRASKA, "next", clock)


def test_a_load_gives_up_before_its_lease_can_be_anothers() -> None:
    bucket, clock = Bucket(), Clock()
    lease = acquire(make_store(bucket), NEBRASKA, "cut off", clock)
    bucket.down = True
    for _ in range(27):
        clock.on(minutes=1)
        lease.tick()  # storage does not answer: there is still time
    clock.on(minutes=1)
    with pytest.raises(site_lease.Lost):
        lease.tick()
    bucket.down = False
    with pytest.raises(LockedError):
        acquire(make_store(bucket), NEBRASKA, "next", clock)


# Sessions and GitHub jobs together ----------------------------------------------------------------

SITES = {
    "ne.adams": ("deeds.test", frozenset[str]()),
    "ne.york": ("deeds.test", frozenset[str]()),
    "tx.ector": ("ector.tylerhost.net", frozenset({"TylerSelfService"})),
    "tx.potter": ("potter.tylerhost.net", frozenset({"TylerSelfService"})),
    "co.mesa": ("mesa.tylerhost.net", frozenset({"TylerSelfService"})),
    "ut.juab": ("juab.county.test", frozenset({"TylerSelfService"})),
}


@dataclass
class Loader:
    """One load on some machine, in its own thread, moving one request at a time."""

    name: str
    go: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(0))
    done: bool = False
    dies: bool = False
    reading: str = ""  # the source whose site it asks things of
    asleep_until: datetime = T0
    error: BaseException | None = None


class Killed(BaseException):
    pass


class World:
    """Loaders that start, are killed and are suspended at any request to storage or to a site."""

    def __init__(self, seed: int, leased: bool = True) -> None:
        self.rng, self.leased = random.Random(seed), leased  # noqa: S311
        self.bucket, self.clock = Bucket(), Clock()
        self.back = threading.Semaphore(0)
        self.loaders: list[Loader] = []
        self.finished = 0

    def turn_of(self, me: Loader) -> None:
        self.back.release()
        me.go.acquire()
        if me.dies:
            raise Killed

    def load(self, me: Loader, sid: str) -> None:
        def transport(*request: Any) -> bytes:
            self.turn_of(me)
            return self.bucket(*request)

        store = Store(base_url="https://s.test", transport=transport, sleep=lambda s: None,
                      log=lambda m: None)  # fmt: skip
        host, adapters = SITES[sid]
        needs = groups_of(sid, host, adapters, site_lease.limits())
        lease = acquire(store, needs, me.name, self.clock) if self.leased else None
        try:
            for _ in range(self.rng.randint(1, 40)):
                if lease:
                    lease.tick()
                me.reading = sid
                self.turn_of(me)  # a request to the site
                self.check()
            self.finished += 1
        finally:
            me.reading = ""
            if lease and not me.dies:
                lease.release()

    def check(self) -> None:
        busy = [s for m in self.loaders if (s := m.reading) and not m.done
                and m.asleep_until <= self.clock.at]  # fmt: skip
        sites = Counter(SITES[s][0] for s in busy)
        tyler = Counter(s[:3] == "tx." for s in busy if SITES[s][1])
        assert max(sites.values(), default=0) <= 1, f"two loaders on one site: {busy}"
        assert max(tyler.values(), default=0) <= 1, f"too many Tyler loads: {busy}"

    def start(self) -> None:
        me = Loader(f"loader {len(self.loaders)}")
        self.loaders.append(me)
        sid = self.rng.choice(sorted(SITES))

        def run() -> None:
            me.go.acquire()
            try:
                self.load(me, sid)
            except BaseException as exc:
                me.error = exc
            me.done = True
            me.reading = ""
            self.back.release()

        threading.Thread(target=run, daemon=True).start()

    def play(self, steps: int = 400) -> None:
        try:
            for _ in range(steps):
                self.clock.on(seconds=self.rng.choice((2, 20, 60)))
                awake = [m for m in self.loaders if not m.done
                         and m.asleep_until <= self.clock.at]  # fmt: skip
                roll = self.rng.random()
                if roll < 0.1 and len(awake) < 6:
                    self.start()
                elif awake:
                    self.move(self.rng.choice(awake), roll)
        finally:
            for me in self.loaders:
                me.dies = True
                while not me.done:
                    me.go.release()
                    self.back.acquire()

    def move(self, me: Loader, roll: float) -> None:
        if roll > 0.995:
            # Suspended: it reads nothing meanwhile. On waking the lease's own thread looks at the
            # clock before the load has gone far, which `reading` stands for.
            me.asleep_until = self.clock.at + timedelta(minutes=self.rng.choice((5, 40, 300)))
            me.reading = ""
            return
        me.dies = roll > 0.985
        me.go.release()
        self.back.acquire()
        if me.done and isinstance(me.error, AssertionError):
            raise me.error


def test_no_two_loaders_ever_read_one_site(tmp_path: Path) -> None:
    done = 0
    for seed in range(int(os.environ.get("SITE_LEASE_SEEDS", "150"))):
        world = World(seed)
        world.play()
        done += world.finished
    assert done > 150  # and the limits do not stop the work


def test_the_simulation_sees_two_loaders_without_the_lease() -> None:
    found = set()
    for seed in range(20):
        try:
            World(seed, leased=False).play()
        except AssertionError as exc:
            found.add(str(exc).partition(":")[0])
    assert found == {"two loaders on one site", "too many Tyler loads"}


# The programs -------------------------------------------------------------------------------------


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> Bucket:
    made = Bucket()
    monkeypatch.setattr(lake, "_store", lambda: make_store(made))
    monkeypatch.setattr(site_lease, "groups", lambda sid: NEBRASKA)
    monkeypatch.setattr(lake, "storage_ahead", lambda sid: [])
    return made


def test_it_is_switched_off(bucket: Bucket, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SITE_LEASE", raising=False)
    monkeypatch.setattr(lake, "build", lambda sid: {})
    assert lake.main(["build", "ne.adams.recorder_index"]) == 0
    assert bucket.objects == {}
    workflows = Path(__file__).parents[1] / ".github" / "workflows"
    assert not any("SITE_LEASE" in f.read_text() for f in workflows.glob("*.yml"))


def test_a_build_takes_the_site_and_gives_it_back(
    bucket: Bucket, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SITE_LEASE", "1")
    asked: list[str] = []

    def build(sid: str) -> dict[str, int]:
        with pytest.raises(LockedError):
            acquire(make_store(bucket), NEBRASKA, "another")
        asked.append(sid)
        return {}

    monkeypatch.setattr(lake, "build", build)
    assert lake.main(["build", "ne.adams.recorder_index"]) == 0
    other = acquire(make_store(bucket), NEBRASKA, "another")
    assert lake.main(["build", "ne.york.recorder_index"]) == site_lease.BUSY
    other.release()
    assert asked == ["ne.adams.recorder_index"]


def test_no_lease_no_request(bucket: Bucket, monkeypatch: pytest.MonkeyPatch) -> None:
    """Storage cannot be asked who is reading the site: the site is not asked for anything."""
    monkeypatch.setenv("SITE_LEASE", "1")
    monkeypatch.setattr(lake, "build", lambda sid: pytest.fail("read the site"))
    bucket.down = True
    with pytest.raises(urllib.error.URLError):
        lake.main(["build", "ne.adams.recorder_index"])


def test_a_load_that_lost_its_site_is_stopped(
    bucket: Bucket, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The machine slept past the lapse and another loader took the site."""
    monkeypatch.setenv("SITE_LEASE", "1")
    monkeypatch.setattr(site_lease, "LOOK_S", 0.01)
    clock = Clock()
    monkeypatch.setattr(source_lock, "_now", clock)
    woke = []

    def build(sid: str) -> dict[str, int]:
        clock.on(hours=2)
        woke.append(sid)
        time.sleep(30)  # the rest of a long load, cut short
        pytest.fail("went on reading")

    monkeypatch.setattr(lake, "build", build)
    began = time.monotonic()
    assert lake.main(["build", "ne.adams.recorder_index"]) == site_lease.BUSY
    assert woke and time.monotonic() - began < 20


def test_a_terminated_load_gives_the_site_back(
    bucket: Bucket, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The workflow ends its builds with `pkill`. The next run need not wait for the lapse."""
    monkeypatch.setenv("SITE_LEASE", "1")

    def build(sid: str) -> dict[str, int]:
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(30)
        return {}

    monkeypatch.setattr(lake, "build", build)
    with pytest.raises(SystemExit) as end:
        lake.main(["build", "ne.adams.recorder_index"])
    assert end.value.code == 128 + signal.SIGTERM
    acquire(make_store(bucket), NEBRASKA, "next run")


# One run ------------------------------------------------------------------------------------------


class Builds:
    """Stands in for the `lake build` programs of a run: each takes three looks to end."""

    def __init__(self, codes: dict[str, list[int]]) -> None:
        self.codes, self.running, self.together = codes, set[str](), list[set[str]]()

    def __call__(self, command: list[str], **_: Any) -> Any:
        sid, left = command[-1], [3]
        self.running.add(sid)
        self.together.append(set(self.running))
        code = self.codes.get(sid, [0]).pop(0) if self.codes.get(sid) else 0

        class Program:
            returncode = code

            def poll(program) -> int | None:
                left[0] -= 1
                if left[0] > 0:
                    return None
                self.running.discard(sid)
                return code

        return Program()


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Builds]:
    def go(sources: list[str], codes: dict[str, list[int]] | None = None) -> Builds:
        builds, clock = Builds(codes or {}), [0.0]
        monkeypatch.setattr(lake, "DATA", tmp_path)
        monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
        monkeypatch.setattr(lake, "build_catalog", lambda: [])
        monkeypatch.setattr(subprocess, "Popen", builds)
        monkeypatch.setattr(time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
        monkeypatch.setattr(time, "monotonic", lambda: clock[0])
        lake.run_all(6, 0.0, sources)
        return builds

    return go


def test_one_run_starts_two_tyler_counties_at_most(run: Callable[..., Builds]) -> None:
    """Each has its own website, so six ran at once before."""
    names = ("tx.ector", "tx.potter", "tx.randall", "id.blaine", "id.ada", "pa.beaver")
    counties = [f"{c}.recorder_index" for c in names]
    builds = run([*counties, "ne.adams.recorder_index"])
    assert sorted({s for t in builds.together for s in t}) == sorted(
        [*counties, "ne.adams.recorder_index"])  # fmt: skip
    for together in builds.together:
        assert sum(s in counties for s in together) <= 2
        assert sum(s.startswith("tx.") for s in together) <= 1


def test_a_site_someone_else_reads_is_left_and_is_no_failure(
    run: Callable[..., Builds], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(["ne.adams.recorder_index"], {"ne.adams.recorder_index": [site_lease.BUSY] * 9})
    out = capsys.readouterr().out
    assert "busy ne.adams.recorder_index" in out and "stopping: other loaders" in out
    assert (tmp_path / "logs" / lake.FAILED_BUILDS).read_text() == ""


def test_the_limits_file_is_whole() -> None:
    for limit in site_lease.limits():
        assert limit["split"]["other"] >= 1 and (limit.get("hosts") or limit.get("adapters"))
    assert json.dumps(site_lease.limits())
