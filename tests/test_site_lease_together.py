"""The one-loader-per-site lease next to the two things that came after it: adding days to a
finished index (equity.extend), and the federal court feeds going first (equity.lake)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from equity import lake, refresh, site_lease
from equity.lake_sync import Store, pull_state, push

from .test_extend import FIRST, RULE, SRC, County, day
from .test_extend import county as county
from .test_lake_sync import make_store


def started(c: County) -> tuple[Path, Store, datetime]:
    """Two days later: the state is pulled and the new days are planned, not built."""
    c.clerk.record(10, 11)
    c.clerk.today = FIRST + timedelta(days=12)
    now = datetime.combine(c.clerk.today, datetime.min.time(), UTC) + timedelta(hours=9)
    folder, store = c.machine(), make_store(c.bucket)
    pull_state(store, folder / "lake")
    refresh.pull_tails(store, folder / "lake", [SRC], [RULE])
    refresh.start(SRC, folder / "lake", now, RULE)
    return folder, store, now


@pytest.mark.parametrize("lost", ["before the first day", "after a day was asked for"])
def test_an_index_whose_site_is_busy_is_due_again_and_has_not_failed(
    county: County, lost: str
) -> None:
    before = county.data()
    folder, store, now = started(county)
    where = folder / "lake"
    if lost.startswith("after"):  # the site was taken over: no new day was read
        county.clerk.broken = {day(10), day(11)}
        county.build(folder)
        county.clerk.broken = set()
    site_lease.busy_note(where, SRC).touch()
    assert refresh.finish(SRC, where, now, RULE) is None
    assert refresh.failed_try(where / SRC) is None  # no try is counted, so no wait before the next
    assert not site_lease.busy_note(where, SRC).exists()
    push(store, where, mirror=True, only=frozenset({SRC}))
    assert county.data() == before
    assert "busy_at" in county.state()[refresh.FAILED]
    assert county.run(date.fromisoformat(day(12))) is not None
    assert county.plan() == [day(n) for n in range(12)]


def test_days_read_before_the_site_was_lost_are_kept(county: County) -> None:
    folder, store, now = started(county)
    where = folder / "lake"
    county.build(folder)
    site_lease.busy_note(where, SRC).touch()
    assert refresh.finish(SRC, where, now, RULE) is not None
    push(store, where, mirror=True, only=frozenset({SRC}))
    assert county.plan() == [day(n) for n in range(12)]
    assert not site_lease.busy_note(where, SRC).exists()


def test_the_build_program_marks_a_turn_only_when_it_has_the_site(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.extend import began

    folder, _, _ = started(county)
    monkeypatch.setattr(site_lease, "is_on", lambda: True)
    monkeypatch.setattr(lake, "_store", lambda: None)
    monkeypatch.setattr(site_lease, "guarded", lambda *a: site_lease.BUSY)
    began(folder / "lake", SRC).unlink(missing_ok=True)
    assert lake.main(["build", SRC, "--no-storage-check"]) == site_lease.BUSY
    assert not began(folder / "lake", SRC).exists()
    monkeypatch.setattr(site_lease, "guarded", lambda store, sid, load, kept: load())
    monkeypatch.setattr("equity.lake.build.__defaults__", (folder / "raw", None))
    assert lake.main(["build", SRC, "--no-storage-check"]) == 0
    assert began(folder / "lake", SRC).exists()


@pytest.mark.parametrize("second", [False, True], ids=["one try", "a second try is stopped"])
def test_a_stop_while_the_site_is_asked_for_keeps_the_busy_note(
    county: County, monkeypatch: pytest.MonkeyPatch, second: bool
) -> None:
    """The first try had the site, lost it before a day was read, and the run ended while the
    second one was asking for it."""
    folder, _, now = started(county)
    where = folder / "lake"
    monkeypatch.setattr(site_lease, "is_on", lambda: True)
    monkeypatch.setattr(lake, "_store", lambda: None)

    def taken_over(store: object, sid: str, load: Callable[[], int], kept: Path) -> int:
        county.clerk.broken = {day(10), day(11)}
        load()
        return site_lease.BUSY

    def stopped(*a: object) -> int:
        raise SystemExit(143)

    monkeypatch.setattr(site_lease, "guarded", taken_over)
    county.build(folder)
    if second:
        monkeypatch.setattr(site_lease, "guarded", stopped)
        with pytest.raises(SystemExit):
            county.build(folder)
    refresh.finish(SRC, where, now, RULE)
    assert refresh.failed_try(where / SRC) is None


def test_new_days_that_came_back_empty_are_not_hidden_as_busy(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The days were read and had no document: a fault of the index, whoever has the site now."""
    folder, _, now = started(county)
    where = folder / "lake"
    county.clerk.docs.clear()
    county.build(folder)
    site_lease.busy_note(where, SRC).touch()
    monkeypatch.setattr(refresh, "rules", lambda *a, **k: [RULE])
    argv = ["--lake", str(where), "--now", now.isoformat(), "finish", SRC]
    assert refresh.main(argv) == 1
    rec = refresh.failed_try(where / SRC)
    assert rec is not None and (rec["reason"], rec["tries"]) == ("empty", 1)
    assert "refresh not accepted" in capsys.readouterr().out


def test_a_feed_that_found_its_site_busy_goes_before_the_lists_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, begun = [0.0], list[tuple[float, str]]()
    feed = next(s for s in refresh.registered() if s.endswith(".rss"))
    seen, lists = set[str](), list[str]()
    for s in lake.parcel_sources():
        if s.endswith(".parcels") and (host := lake._host(s)) not in seen:
            seen.add(host)
            lists.append(s)

    class Build:
        returncode: int | None = None

        def __init__(self, argv: list[str], **kw: object) -> None:
            self.sid, self.at = argv[-1], now[0]
            begun.append((now[0], self.sid))

        def poll(self) -> int | None:
            if now[0] - self.at >= (5 if self.sid == feed else 60):
                self.returncode = site_lease.BUSY if self.sid == feed and now[0] < 60 else 0
            return self.returncode

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "build_catalog", list)
    monkeypatch.setattr(lake, "paused", dict)
    monkeypatch.setattr(lake.subprocess, "Popen", Build)
    monkeypatch.setattr(lake.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lake.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    lake.run_all(4, 0.0, [feed, *lists[:100]])
    order = [s for _, s in begun]
    assert order.count(feed) == 2
    assert order[::-1].index(feed) > 50  # most of the lists start after its second try


def test_feeds_use_the_place_of_a_list_that_waits_for_its_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One place is left free of feeds for something that can start, not for a list that waits
    for another machine to finish with its site."""
    now, most = [0.0], [0]
    feeds = [s for s in refresh.registered() if s.endswith(".rss")][:12]
    running: set[str] = set()

    class Build:
        returncode: int | None = None

        def __init__(self, argv: list[str], **kw: object) -> None:
            self.sid, self.at = argv[-1], now[0]
            running.add(self.sid)
            most[0] = max(most[0], len(running & set(feeds)))

        def poll(self) -> int | None:
            if now[0] - self.at >= 15:
                self.returncode = 0 if self.sid in feeds else site_lease.BUSY
                running.discard(self.sid)
            return self.returncode

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "build_catalog", list)
    monkeypatch.setattr(lake, "paused", dict)
    monkeypatch.setattr(lake.subprocess, "Popen", Build)
    monkeypatch.setattr(lake.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lake.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    lake.run_all(4, 0.0, [*feeds, "ne.adams.recorder_index"])
    assert most[0] == 4


def test_a_feed_stopped_for_time_counts_as_a_build_that_kept_its_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    now = [0.0]
    feed = next(s for s in refresh.registered() if s.endswith(".rss"))

    class Build:
        returncode: int | None = None

        def __init__(self, argv: list[str], **kw: object) -> None:
            self.pid = 0

        def poll(self) -> int | None:
            return self.returncode

        def kill(self) -> None:
            self.returncode = -9

        def wait(self) -> int:
            return -9

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "build_catalog", list)
    monkeypatch.setattr(lake, "paused", dict)
    monkeypatch.setattr(lake.subprocess, "Popen", Build)
    monkeypatch.setattr(lake.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lake.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    lake.run_all(4, 0.0, [feed])  # ends: a stopped feed is not asked for again in this run
    assert capsys.readouterr().out.count(f"start {feed} ") == 1
    failed = json.dumps((tmp_path / "logs" / lake.FAILED_BUILDS).read_text())
    assert feed in failed
