"""The federal court feeds are read whatever else a refresh run has to do: each lists about one
day of filings. On 2026-12-30 four Pennsylvania lists of 3,669 days each took all four places for
the whole run, and 103 of 104 feeds were not read."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from equity import lake, refresh

SLOW = ["pa.cumberland.civil_judgments", "pa.dauphin.civil_judgments",
        "pa.greene.civil_judgments", "pa.lancaster.civil_judgments",
        "oh.meigs.judgment_liens", "wv.statewide.parcels"]  # fmt: skip


class TimeIsUp(Exception):
    """The workflow's `timeout 50m`."""


def test_every_feed_is_read_although_slow_lists_fill_every_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds = [s for s in refresh.registered() if s.endswith(".rss")]
    assert len(feeds) > 100
    clock, read = [0], []

    class Build:
        """A feed takes one turn, a slow list never ends."""

        def __init__(self, argv: list[str], **kw: object) -> None:
            self.sid, self.started = argv[-1], clock[0]

        @property
        def returncode(self) -> int:
            return 0

        def poll(self) -> int | None:
            if self.sid in SLOW or clock[0] == self.started:
                return None
            read.append(self.sid)
            return 0

    def turn(seconds: float) -> None:
        clock[0] += 1
        if clock[0] == 600:  # 50 minutes of 5 seconds
            raise TimeIsUp

    monkeypatch.setattr(lake.subprocess, "Popen", Build)
    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake.time, "sleep", turn)
    with pytest.raises(TimeIsUp):
        lake.run_all(4, 0, [*SLOW, *feeds])
    assert sorted(read) == feeds


def test_a_feed_that_was_not_reached_keeps_its_place_in_the_first_lane(tmp_path: Path) -> None:
    ids = ["us.madeupd.rss", "pa.greene.civil_judgments"]
    for sid in ids:
        (tmp_path / sid).mkdir()
        refresh.record_failure(tmp_path / sid, datetime(2026, 12, 30, tzinfo=UTC),
                               "build not finished", "0 of 1 parts built")  # fmt: skip
    assert refresh.lanes(tmp_path, ids) == (ids[:1], ids[1:])
