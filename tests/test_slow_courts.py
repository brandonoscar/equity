"""Courts read day by day since 2016, too slow to be read whole in one run. On 2026-12-28 to 30 the
refresh built 8 to 306 of about 3,669 days of seven of them and threw them away, run after run.
Here a made-up court answers a few days a run; the steps are the commands of refresh.yml."""

from __future__ import annotations

import contextlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from equity import extend, refresh
from equity.config import CONFIG_DIR
from equity.lake_sync import pull_state, push
from equity.paused import paused

from .test_extend import RULE as ADD_DAYS
from .test_extend import SRC, County, Site, day
from .test_extend import county as county
from .test_lake_sync import make_store

WEEKLY = refresh.Rule(("*",), (), timedelta(days=7), "rebuild")
SLOW = ("pa.bradford", "pa.butler", "pa.cumberland", "pa.dauphin", "pa.greene", "pa.lancaster",
        "pa.york", "oh.allen", "oh.auglaize", "oh.crawford", "oh.meigs", "oh.washington",
        "tx.williamson", "tx.harris.jp")  # fmt: skip


class TimeIsUp(BaseException):
    """The workflow's time limit kills the build."""


def scheduled_run(
    county: County, patch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    now: datetime, rule: refresh.Rule, days: int,
) -> list[str]:  # fmt: skip
    """One run of the workflow on a new machine that reads `days` days before its time is up.
    Returns the days it asked the court for."""
    clerk, folder, store = county.clerk, county.machine(), make_store(county.bucket)
    clerk.today = now.date()
    clerk.asked.clear()
    patch.setattr(refresh, "rules", lambda trial=False: [rule])
    patch.setattr(refresh, "registered", lambda: [SRC])
    patch.setattr(refresh, "Store", lambda **_: store)
    patch.setattr(refresh, "last_fill", lambda *a: {})  # reads the ends of stored files
    fetch = Site.fetch

    def slow(self: Site, request: extend.Any) -> extend.Any:
        if len(clerk.asked) >= days:
            raise TimeIsUp
        return fetch(self, request)

    def command(*words: str) -> str:
        capsys.readouterr()
        refresh.main(["--lake", str(folder / "lake"), "--now", now.isoformat(), *words])
        return capsys.readouterr().out

    pull_state(store, folder / "lake")
    if not (due := command("due", "--mode", "rebuild", "--limit", "6").split()):
        return []
    due = command("gate", *due).splitlines()[-1].split()
    command("start", *due)
    first, retry = (command("lane", lane, *due).split() for lane in ("first", "retry"))
    assert sorted(first + retry) == due
    with patch.context() as p:
        p.setattr(Site, "fetch", slow)
        with contextlib.suppress(TimeIsUp):
            county.build(folder)
    command("finish", *due)
    push(store, folder / "lake", mirror=True, only=frozenset(due))
    return list(clerk.asked)


def test_a_slow_court_gains_days_on_every_run_and_never_starts_over(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    finished, now = county.data(), datetime(2026, 2, 9, 1, tzinfo=UTC)
    county.clerk.record(*range(10, 60))
    asked: list[str] = []
    had = county.plan()
    for _ in range(9):
        asked += scheduled_run(county, monkeypatch, capsys, now, ADD_DAYS, days=4)
        plan = county.plan()
        assert plan[: len(had)] == had and len(plan) == len(had) + 4
        assert {k: v for k, v in county.data().items() if k in finished} == finished
        had, finished, now = plan, county.data(), now + timedelta(days=1)
    assert asked == [day(n) for n in range(10, 46)]  # each day once, none of the finished ones
    assert len(county.documents()) == len(set(county.documents())) == 46 * 2


def test_read_whole_the_same_court_never_gains_a_day(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """What happened before."""
    county.clerk.record(*range(10, 60))
    now, had = datetime(2026, 2, 9, 1, tzinfo=UTC), county.data()
    for _ in range(3):
        asked = scheduled_run(county, monkeypatch, capsys, now, WEEKLY, days=4)
        assert asked == [day(n) for n in range(4)]
        assert county.data() == had
        now += timedelta(days=8)


def test_an_up_to_date_court_waits_a_week(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    county.clerk.record(*range(10, 60))
    now = datetime(2026, 1, 18, 12, tzinfo=UTC)
    assert scheduled_run(county, monkeypatch, capsys, now, ADD_DAYS, days=99)
    assert not scheduled_run(
        county, monkeypatch, capsys, now + timedelta(days=6), ADD_DAYS, days=99
    )
    assert scheduled_run(county, monkeypatch, capsys, now + timedelta(days=7), ADD_DAYS, days=99)


def test_no_list_of_ten_years_of_days_is_rebuilt_on_a_schedule() -> None:
    """Both ways of adding days are off until the owner switches them on: then these are kept."""
    rules, trial = refresh.rules(), refresh.rules(trial=True)
    ends = (".civil_judgments", ".judgment_liens", ".jp_civil_judgments")
    slow = [s for s in refresh.registered() if s.rpartition(".")[0] in SLOW and s.endswith(ends)]
    assert len(slow) == len(SLOW)
    for sid in slow:
        assert refresh.rule_for(sid, rules) is None
        assert (r := refresh.rule_for(sid, trial)) is not None and r.mode == extend.MODE


def test_half_months_newest_first_gain_the_rest_of_the_open_one() -> None:
    """tx.harris.jp.civil_judgments: halves of each month, the newest cut short by the day it was
    read, so its bounds differ from today's plan."""
    half = [("2025-12-05", "2025-12-08"), ("2025-12-01", "2025-12-04"),
            ("2025-11-16", "2025-11-30"), ("2025-11-01", "2025-11-15")]  # fmt: skip
    today = [("2025-12-16", "2025-12-30"), ("2025-12-01", "2025-12-15"), *half[2:]]
    old, fresh = ([{"from": a, "to": b} for a, b in plan] for plan in (half, today))
    added = extend.extension(old, fresh, date(2025, 12, 31))
    assert not added.refused
    assert added.new == [{"from": "2025-12-09", "to": "2025-12-15"},
                         {"from": "2025-12-16", "to": "2025-12-30"}]  # fmt: skip


def test_a_stored_duplicate_takes_no_place_in_a_refresh() -> None:
    """On 2026-12-31 tx.harris.jp.judgments held one of four places for 50 minutes and got 95 of
    444 half months, although no matching run reads it."""
    from .test_court_sources_wired import DUPLICATES

    assert {s: r.mode for s in DUPLICATES if (r := refresh.rule_for(s, refresh.rules()))} == {}


def test_sources_that_gain_days_do_not_take_the_places_of_the_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lists, courts = [f"aa.l{n}.list" for n in range(9)], [f"aa.c{n}.court" for n in range(20)]
    for sid in lists + courts:
        (tmp_path / sid).mkdir()
        (tmp_path / sid / "_counts.json").write_text("{}")
    rules = [refresh.Rule(("*.list",), (), timedelta(days=7), "rebuild"),
             refresh.Rule(("*.court",), (), timedelta(days=7), extend.MODE)]  # fmt: skip
    monkeypatch.setattr(refresh, "rules", lambda trial=False: rules)
    monkeypatch.setattr(refresh, "registered", lambda: courts + lists)
    refresh.main(["--lake", str(tmp_path), "due", "--mode", "rebuild", "--limit", "6"])
    due = capsys.readouterr().out.split()
    assert sum(s in lists for s in due) == 6
    assert sum(s in courts for s in due) == refresh.places()


def test_a_court_with_days_left_gives_the_lists_the_first_places(tmp_path: Path) -> None:
    for sid, left in (("aa.done.court", []), ("aa.behind.court", [{"part": "00009"}])):
        (tmp_path / sid).mkdir()
        rec = {"at": "2026-02-09T00:00:00+00:00", "mode": extend.MODE, "left": left}
        (tmp_path / sid / refresh.REFRESHED).write_text(json.dumps(rec))
    first, retry = refresh.lanes(tmp_path, ["aa.behind.court", "aa.done.court", "aa.new.list"])
    assert (first, retry) == (["aa.done.court", "aa.new.list"], ["aa.behind.court"])


def _first(config: Path, **ext: object) -> Path:
    """A refresh.yaml that adds days, with these changes to what main has."""
    raw = yaml.safe_load((CONFIG_DIR / "refresh.yaml").read_text())
    raw[extend.MODE] = {k: v for k, v in raw[extend.MODE].items() if k is not True} | ext
    (config / "refresh.yaml").write_text(yaml.safe_dump(raw))
    return config


STARTS = ["pa.dauphin.recorder_index", "pa.butler.recorder_index"]
FIRST = {"per_run": 1, "sources": STARTS}


def test_switched_on_for_the_first_counties_it_leaves_every_other_index_alone(
    tmp_path: Path,
) -> None:
    config = _first(tmp_path, on=True, first=FIRST)
    rules = refresh.rules(config)
    added = {s for s in refresh.registered()
             if (r := refresh.rule_for(s, rules)) and r.mode == extend.MODE}  # fmt: skip
    assert added == set(STARTS) and refresh.places(config) == 1
    assert refresh.rule_for("pa.chester.recorder_index", rules) is None
    # By hand, any index can still be tried.
    by_hand = refresh.rule_for("pa.chester.recorder_index", refresh.rules(config, trial=True))
    assert by_hand is not None and by_hand.mode == extend.MODE
    # All of them only when it says so; a list that is missing or empty adds to none.
    config = _first(tmp_path, on=True, first={"per_run": 1, "sources": "all"}, per_run=14)
    every = refresh.rule_for("pa.chester.recorder_index", refresh.rules(config))
    assert every is not None and every.mode == extend.MODE and refresh.places(config) == 14
    # As it is written by hand: a bare `on`, which YAML reads as true.
    path = tmp_path / "refresh.yaml"
    path.write_text(path.read_text().replace("'on': true", "on: true"))
    assert True in refresh._load("refresh.yaml", tmp_path)[extend.MODE]
    assert refresh.rule_for("pa.chester.recorder_index", refresh.rules(tmp_path)) is not None
    # Off is off, whatever is listed; and a name it does not cover is a mistake, not a no-op.
    off = refresh.rules(_first(tmp_path, on=False, first=FIRST))
    assert refresh.rule_for("pa.dauphin.recorder_index", off) is None
    for wrong in ("pa.dauphin.parcels", "*.recorder_index", "nv.humboldt.recorder_index"):
        config = _first(tmp_path, on=True, first={"per_run": 1, "sources": [wrong]})
        with pytest.raises(ValueError, match=re.escape(wrong)):
            refresh.rules(config)


@pytest.mark.parametrize("first", [None, {}, {"per_run": 4}, {"sources": None}, {"sources": []}])
def test_a_lost_list_switches_nothing_on(tmp_path: Path, first: object) -> None:
    config = _first(tmp_path, on=True, first=first)
    assert not any(r.match for r in refresh.rules(config) if r.mode == extend.MODE)
    assert refresh.places(config) > 0


def test_the_first_counties_are_registered_covered_and_read_once_a_week(tmp_path: Path) -> None:
    first = refresh._load("refresh.yaml")[extend.MODE]["first"]
    ids, rules = first["sources"], refresh.rules(_first(tmp_path, on=True))
    assert len(ids) == len(set(ids)) and set(ids) <= set(refresh.registered())
    assert not set(ids) & (refresh.held() | set(paused()))
    for sid in ids:
        assert (r := refresh.rule_for(sid, rules)) is not None and r.mode == extend.MODE, sid
    assert refresh.places() * 4 * 7 >= len(ids)


def test_a_week_of_runs_reaches_every_index() -> None:
    trial = refresh.rules(trial=True)
    added = [s for s in refresh.registered()
             if (r := refresh.rule_for(s, trial)) and r.mode == extend.MODE]  # fmt: skip
    assert refresh._load("refresh.yaml")[extend.MODE]["per_run"] * 4 * 7 >= len(added)


def test_one_day_that_never_answers_does_not_make_a_court_due_every_day(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    county.clerk.record(*range(10, 60))
    county.clerk.broken = {day(12)}
    now = datetime(2026, 1, 18, 12, tzinfo=UTC)
    assert day(12) in scheduled_run(county, monkeypatch, capsys, now, ADD_DAYS, days=99)
    for days in (1, 6):
        at = now + timedelta(days=days)
        assert not scheduled_run(county, monkeypatch, capsys, at, ADD_DAYS, days=99)
    asked = scheduled_run(county, monkeypatch, capsys, now + timedelta(days=7), ADD_DAYS, days=99)
    assert day(12) in asked and day(23) in county.plan()  # asked for again, after the new ones


def test_a_court_with_more_days_than_one_run_may_add_is_due_again_the_next_day(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    county.clerk.record(*range(10, 60))
    now = datetime(2026, 2, 9, 1, tzinfo=UTC)
    for run in (1, 2):
        assert scheduled_run(county, monkeypatch, capsys, now, ADD_DAYS, days=99)
        assert len(county.plan()) == 10 + run * (ADD_DAYS.max_new or 0)
        now += timedelta(days=1)


def test_a_slow_court_gets_past_weeks_without_a_filing(
    county: County, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Three days a run, and four empty weeks to pass: a run that sees only empty days cannot tell
    a closed court from a broken page, and must not ask for the same days for good."""
    county.clerk.record(*range(38, 120))
    now = datetime(2026, 4, 20, 1, tzinfo=UTC)
    for _ in range(60):
        scheduled_run(county, monkeypatch, capsys, now, ADD_DAYS, days=3)
        now += timedelta(hours=24)
    assert county.plan()[:41] == [day(n) for n in range(41)]
    assert len(county.documents()) == len(set(county.documents()))


def test_a_court_whose_index_is_behind_is_not_due_every_day(tmp_path: Path) -> None:
    (tmp_path / SRC).mkdir()
    days = [{"day": day(n)} for n in range(3)]
    record = {"mode": "extend", "left": days, "tried": days[:1], "early": days[1:]}
    (tmp_path / SRC / "_refreshed.json").write_text(json.dumps(record))
    assert not refresh._days_left(tmp_path / SRC)
    (tmp_path / SRC / "_refreshed.json").write_text(json.dumps({**record, "early": days[1:2]}))
    assert refresh._days_left(tmp_path / SRC)
