"""The federal court feeds are read whatever else a refresh run has to do: each lists about one
day of filings. On 2026-12-30 four Pennsylvania lists of 3,669 days each took all four places for
the whole run, and 103 of 104 feeds were not read."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from equity import lake, refresh

SLOW = ["pa.cumberland.civil_judgments", "pa.dauphin.civil_judgments",
        "pa.greene.civil_judgments", "pa.lancaster.civil_judgments",
        "oh.meigs.judgment_liens", "wv.statewide.parcels"]  # fmt: skip


class TimeIsUp(Exception):
    """The workflow's `timeout 50m`."""


class Runner:
    """A made-up machine and clock: how long each source takes, None when it never ends."""

    def __init__(self, patch: pytest.MonkeyPatch, tmp_path: Path, takes: dict[str, float | None],
                 minutes: int = 50) -> None:  # fmt: skip
        self.now, self.read, self.stopped = 0.0, list[str](), list[str]()
        runner = self

        class Build:
            returncode: int | None = None

            def __init__(self, argv: list[str], **kw: object) -> None:
                self.sid, self.started = argv[-1], runner.now

            def poll(self) -> int | None:
                needs = takes[self.sid]
                if self.returncode is None and needs is not None and (
                        runner.now - self.started >= needs):  # fmt: skip
                    self.returncode = 0
                    runner.read.append(self.sid)
                return self.returncode

            def kill(self) -> None:
                self.returncode = -9
                runner.stopped.append(self.sid)

            def wait(self) -> int:
                assert self.returncode is not None
                return self.returncode

        def sleep(seconds: float) -> None:
            self.now += seconds
            if self.now >= minutes * 60:
                raise TimeIsUp

        patch.setattr(lake.subprocess, "Popen", Build)
        patch.setattr(lake, "DATA", tmp_path)
        patch.setattr(lake, "LAKE", tmp_path / "lake")
        patch.setattr(lake, "build_catalog", list)
        patch.setattr(lake, "paused", dict)  # every feed, whichever are paused today
        patch.setattr(lake.time, "sleep", sleep)
        patch.setattr(lake.time, "monotonic", lambda: self.now)
        with contextlib.suppress(TimeIsUp):
            lake.run_all(4, 0, list(takes))


FEEDS = [s for s in refresh.registered() if s.endswith(".rss")]


def test_every_feed_is_read_although_slow_lists_fill_every_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert len(FEEDS) > 100
    run = Runner(monkeypatch, tmp_path, dict.fromkeys(SLOW) | dict.fromkeys(FEEDS, 15.0))
    assert sorted(run.read) == FEEDS and run.stopped == []


@pytest.mark.parametrize("dead", [4, len(FEEDS)])
def test_courts_that_never_answer_hold_up_neither_the_lists_nor_the_other_feeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dead: int
) -> None:
    takes = dict.fromkeys(SLOW, 60.0) | dict.fromkeys(FEEDS[:dead]) | {
        s: 15.0 for s in FEEDS[dead:]}  # fmt: skip
    run = Runner(monkeypatch, tmp_path, takes)
    assert set(run.read) == {*SLOW, *FEEDS[dead:]}
    assert set(run.stopped) <= set(FEEDS[:dead])


def test_every_court_down_at_once_still_leaves_most_of_the_run_to_the_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen, lists = set[str](), list[str]()
    for s in lake.parcel_sources():
        if s.endswith(".parcels") and (host := lake._host(s)) not in seen:
            seen.add(host)
            lists.append(s)
    lists = lists[:120]
    run = Runner(monkeypatch, tmp_path, dict.fromkeys(lists, 60.0) | dict.fromkeys(FEEDS))
    assert len(set(run.read) & set(lists)) > 90


def test_a_court_that_answers_at_the_last_try_is_still_read() -> None:
    from equity.adapters.http import PoliteClient

    now, asked = [0.0], [0]

    def answer(url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        asked[0] += 1
        if asked[0] < 4:
            now[0] += timeout
            raise TimeoutError
        return 200, b"<rss/>", ""

    client = PoliteClient(min_interval_s=5.0, transport=answer, monotonic=lambda: now[0],
                          sleep=lambda s: now.__setitem__(0, now[0] + s))  # fmt: skip
    assert client.get("https://ecf.example.gov/rss").status == 200
    assert now[0] < lake.FEED_LIMIT_S - 30


def test_a_feed_that_was_not_reached_keeps_its_place_in_the_first_lane(tmp_path: Path) -> None:
    ids = ["us.madeupd.rss", "pa.greene.civil_judgments"]
    for sid in ids:
        (tmp_path / sid).mkdir()
        refresh.record_failure(tmp_path / sid, datetime(2026, 12, 30, tzinfo=UTC),
                               "build not finished", "0 of 1 parts built")  # fmt: skip
    assert refresh.lanes(tmp_path, ids) == (ids[:1], ids[1:])
