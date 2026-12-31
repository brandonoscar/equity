"""Adding days (equity.extend) on a machine that keeps its disk and is stopped half way, and what
a day that failed does to the date a source is read through. Found by a second review."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import extend, lake, refresh, source_dates
from equity.lake_sync import Store, pull_state, push

from .test_extend import FIRST, RULE, SRC, County, Site, day
from .test_extend import county as county
from .test_lake_sync import make_store

ONLY = frozenset({SRC})
RULE_WIDE = refresh.Rule(("*",), (), RULE.every, extend.MODE, None, max_new=40, reread_days=3)


class Stop(BaseException):
    pass


def begun(c: County, n: int, broken: int | None = None) -> tuple[Path, Store, datetime]:
    """Day `n`: state pulled, new days planned and built, not finished."""
    c.clerk.record(*[k for k in range(10, n) if k != broken])
    c.clerk.broken = {day(broken)} if broken else set()
    c.clerk.today = FIRST + timedelta(days=n)
    now = datetime.combine(c.clerk.today, datetime.min.time(), UTC) + timedelta(hours=9)
    folder, store = c.machine(), make_store(c.bucket)
    pull_state(store, folder / "lake")
    refresh.pull_tails(store, folder / "lake", [SRC], [RULE])
    refresh.start(SRC, folder / "lake", now, RULE)
    c.build(folder)
    return folder, store, now


def stopped(patch: pytest.MonkeyPatch, where: Path, now: datetime) -> None:
    """finish is stopped as it writes the counts: the plan is already without the failed day."""
    real = Path.replace

    def bomb(self: Path, *a: Any) -> Path:
        if self.name == "_counts.json.tmp" and "lake" in self.parts:
            raise Stop
        return real(self, *a)

    with patch.context() as m:
        m.setattr(Path, "replace", bomb)
        with pytest.raises(Stop):
            refresh.finish(SRC, where, now, RULE)


def through(state: dict[str, str], since: date = FIRST) -> date | None:
    return source_dates.read_through(state, since)


def stored(c: County) -> dict[str, str]:
    state: dict[str, str] = json.loads(c.bucket.objects[f"{SRC}/_state.json"])
    return state


@pytest.mark.parametrize("again", ["finish", "start build finish"])
def test_a_failed_day_is_still_named_after_a_stop(
    county: County, monkeypatch: pytest.MonkeyPatch, again: str
) -> None:
    folder, store, now = begun(county, 15, broken=11)
    where = folder / "lake"
    stopped(monkeypatch, where, now)
    if "start" in again:
        refresh.start(SRC, where, now, RULE)
        county.build(folder)
    refresh.finish(SRC, where, now, RULE)
    push(store, where, mirror=True, only=ONLY)
    assert day(11) not in county.plan()
    assert through(stored(county)) == date.fromisoformat(day(10))


def test_a_failed_day_counts_before_the_run_is_finished(county: County) -> None:
    county.clerk.record(10, 11)
    county.run(FIRST + timedelta(days=12))
    folder, _, _ = begun(county, 19, broken=14)
    state = source_dates.reader(folder / "lake")(SRC)
    assert through(dict(state)) == date.fromisoformat(day(13))


def test_a_failed_day_before_the_asked_ones_hides_nothing(county: County) -> None:
    county.clerk.record(*range(10, 30))
    county.clerk.broken = {day(11)}
    rule = refresh.Rule(("*",), (), RULE.every, extend.MODE, max_new=40, reread_days=3)
    for n in (20, 30):
        county.run(FIRST + timedelta(days=n), rule)
    assert through(stored(county)) == date.fromisoformat(day(10))
    since = date.fromisoformat(day(20))
    assert through(stored(county), since) == date.fromisoformat(day(29))


def test_a_failed_day_is_named_by_a_run_that_reads_nothing(county: County) -> None:
    county.clerk.record(*range(10, 17))
    county.clerk.broken = {day(11)}
    county.run(FIRST + timedelta(days=17))
    where = county.root / f"run{county.runs}" / "lake"
    refresh.carry(SRC, where, datetime(2026, 1, 25, tzinfo=UTC), RULE, {})
    assert through(dict(source_dates.reader(where)(SRC))) == date.fromisoformat(day(10))


def test_a_stop_while_empty_days_are_refused_does_not_end_the_source(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, store, now = begun(county, 11)
    where = folder / "lake"
    marker = where / SRC / "_parts" / "00010.json"
    marker.write_text(json.dumps({**json.loads(marker.read_text()), "counts": {}}))
    real = extend.set_aside

    def then_stop(*a: Any) -> None:
        real(*a)
        raise Stop

    with monkeypatch.context() as m:
        m.setattr(extend, "_expected", lambda *a: 60.0)
        m.setattr(extend, "set_aside", then_stop)
        with pytest.raises(Stop):
            refresh.finish(SRC, where, now, RULE)
    monkeypatch.setattr(refresh, "rules", lambda trial=False: [RULE])
    for week in (1, 2):  # the workflow's commands
        at = now + timedelta(days=7 * week)
        county.clerk.today = at.date()
        pull_state(store, where)
        words = ["--lake", str(where), "--now", at.isoformat()]
        refresh.main([*words, "start", SRC])
        if not (where / SRC / "_counts.json").exists():
            county.build(folder)
        refresh.main([*words, "finish", SRC])
        push(store, where, mirror=True, only=ONLY)
    assert len(county.plan()) > 10


def test_what_was_staged_for_a_deleted_copy_is_dropped(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, store, now = begun(county, 15, broken=11)
    where = folder / "lake"
    stopped(monkeypatch, where, now)
    shutil.rmtree(where / SRC)
    county.clerk.record(*range(15, 25))
    county.run(FIRST + timedelta(days=22))  # another machine
    was = {k: v for k, v in county.bucket.objects.items() if "/_parts/" in k or "/instrument/" in k}
    for name, path in (("LAKE", where), ("WORK", folder / "work")):
        monkeypatch.setattr(lake, name, path)
    at = now + timedelta(days=14)
    county.clerk.today = at.date()
    pull_state(store, where)
    refresh.pull_tails(store, where, [SRC], [RULE])
    refresh.start(SRC, where, at, RULE)
    county.build(folder)
    refresh.finish(SRC, where, at, RULE)
    push(store, where, mirror=True, only=ONLY)
    assert {k: county.bucket.objects.get(k) for k in was} == was


# 3. One day must not keep the others out ----------------------------------------------------------


def test_a_day_that_ends_every_run_is_asked_for_last(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refusal for one day stops a build. It cost the source every day after it, for good."""
    fetch = Site.fetch

    def refusing(self: Site, request: Any) -> Any:
        if request.params["day"] == day(10):
            raise RuntimeError("HTTP 403 for the page")
        return fetch(self, request)

    monkeypatch.setattr(Site, "fetch", refusing)
    county.clerk.record(*range(10, 18))
    assert county.run(date(2026, 1, 16)) is None
    assert county.run(date(2026, 1, 17)) is not None
    assert county.plan() == [day(n) for n in (*range(10), *range(11, 16))]
    left = county.state()["_refreshed.json"]
    assert left["left"] == left["tried"] == [{"day": day(10)}]
    monkeypatch.setattr(Site, "fetch", fetch)
    assert county.run(date(2026, 1, 18)) is not None
    assert county.plan()[-2:] == [day(16), day(10)]
    assert "left" not in county.state()["_refreshed.json"]


def test_old_days_without_a_document_are_believed_where_the_site_still_answers(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Days two weeks old are no index that is behind; an old list still read shows that the
    page works. A page that shows nothing at all is not believed."""
    monkeypatch.setattr(extend, "EXPECTED", 1)
    assert county.run(date(2026, 1, 13)) is None
    assert county.state()["_refresh_failed.json"]["reason"] == "empty"
    docs, county.clerk.docs = county.clerk.docs, {}
    assert county.run(date(2026, 2, 10)) is None
    assert county.state()["_refresh_failed.json"]["reason"] == "empty"
    county.clerk.docs = docs
    assert county.run(date(2026, 2, 10)) is not None
    assert county.plan() == [day(n) for n in range(20)]


def test_a_sunday_is_compared_with_sundays(tmp_path: Path) -> None:
    (tmp_path / "_parts").mkdir()
    for n in range(28):
        weekend = date.fromisoformat(day(n)).weekday() >= 5
        counts = {} if weekend else {"instrument": 30, "party": 90, "source_record": 30}
        (tmp_path / "_parts" / f"{n:05d}.json").write_text(json.dumps({"counts": counts}))
    found = extend.windows([{"day": day(n)} for n in range(35)])
    assert not isinstance(found, str)
    by_day = {found[n].last.weekday(): n for n in range(28, 35)}
    assert extend._expected(tmp_path, found, 28, [by_day[5], by_day[6]]) == 0
    assert (
        extend._expected(tmp_path, found, 28, [by_day[4], by_day[6]]) == 30
    )  # documents, not rows


def test_days_that_never_answer_take_turns(county: County, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three failures in a row end a build. Of six days that failed two answer again: they must get
    their turn behind the four that never will."""
    dead = {day(n) for n in (10, 12, 14, 22)}
    county.clerk.record(*range(10, 60))
    county.clerk.broken = {*dead, day(16), day(18)}
    for n in range(24, 34):
        county.run(FIRST + timedelta(days=n), RULE_WIDE)
        if n == 25:
            county.clerk.broken = dead
    assert {day(16), day(18)} <= set(county.plan())
    left = county.state()["_refreshed.json"]["left"]
    assert {p["day"] for p in left} == dead


# 4. A page without rows ---------------------------------------------------------------------------


def goes_blank(c: County, monkeypatch: pytest.MonkeyPatch, after: int) -> None:
    """After so many requests of a run the site answers "no results" to everything."""
    fetch = Site.fetch

    def blank(self: Site, request: Any) -> Any:
        docs = c.clerk.docs
        if len(c.clerk.asked) >= after:
            c.clerk.docs = {}
        try:
            return fetch(self, request)
        finally:
            c.clerk.docs = docs

    monkeypatch.setattr(Site, "fetch", blank)


@pytest.mark.parametrize("today", [date(2026, 1, 21), date(2026, 3, 1)])
@pytest.mark.parametrize("after", [0, 1, 4])
def test_days_after_the_site_went_blank_are_not_read(
    county: County, monkeypatch: pytest.MonkeyPatch, after: int, today: date
) -> None:
    """However old the days are, and however few documents they usually have."""
    county.clerk.record(*range(10, 60))
    goes_blank(county, monkeypatch, after)
    rec = county.run(today)
    assert (rec is not None) == (after > 0)
    assert county.plan() == [day(n) for n in range(10 + after)]
    assert through(stored(county)) == date.fromisoformat(day(9 + after))


def test_a_run_that_saw_only_empty_days_asks_for_fewer_and_then_looks_back(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Time for three days a run, and the next three are holidays: nothing tells them from a page
    that broke. The next run asks for two and reads a finished day after them."""
    fetch = Site.fetch

    def slow(self: Site, request: Any) -> Any:
        if len(county.clerk.asked) == 3:
            raise RuntimeError("HTTP 403: stands for the end of the run's time")
        return fetch(self, request)

    monkeypatch.setattr(Site, "fetch", slow)
    county.clerk.record(*range(13, 60))
    assert county.run(date(2026, 3, 1)) is None
    assert county.state()["_refresh_failed.json"]["room"] == 2
    assert county.run(date(2026, 3, 2)) is not None
    assert county.plan() == [day(n) for n in range(12)]


def test_after_two_empty_weeks_an_older_day_is_read_again(county: County) -> None:
    """None of the last days has a document: the newest one that has shows whether the site
    answers."""
    assert county.run(date(2026, 2, 20), RULE) is not None  # ten empty days
    county.clerk.asked.clear()
    assert county.run(date(2026, 2, 27), RULE) is not None
    assert day(9) in county.clerk.asked
    assert county.plan() == [day(n) for n in range(30)]


# 5. `finish` stopped, or run twice ----------------------------------------------------------------


@pytest.mark.parametrize("kth", [1, 5, 9])
def test_a_stopped_finish_is_not_undone_by_a_second_reading(
    county: County, monkeypatch: pytest.MonkeyPatch, kth: int
) -> None:
    """Both readings are built under the source's name. The unfinished second one took the new
    parts that were waiting to be put in place for its own, and threw them away."""
    county.clerk.broken = {day(9)}  # a day of the second reading: so that one is unfinished
    county.clerk.record(*range(10, 40))
    folder, store, now = begun(county, 15, broken=11)
    county.clerk.broken = {day(9), day(11)}
    shutil.rmtree(folder / "reread" / SRC / "_parts")
    (folder / "reread" / SRC / "_counts.json").unlink(missing_ok=True)
    replace, seen = Path.replace, [0]

    def stopped(self: Path, to: Any) -> Any:
        if self.suffix == ".tmp" and self.is_relative_to(folder / "lake" / SRC):
            seen[0] += self.parent.name in ("_parts", "instrument", "source_record", "fetch_log")
            if seen[0] == kth:
                raise Stop
        return replace(self, to)

    with monkeypatch.context() as m:
        m.setattr(Path, "replace", stopped)
        with pytest.raises(Stop):
            refresh.finish(SRC, folder / "lake", now, RULE)
    lake.build_reread(SRC)
    assert refresh.finish(SRC, folder / "lake", now, RULE) is not None
    push(store, folder / "lake", mirror=True, only=ONLY)
    assert county.plan() == [day(n) for n in (*range(11), 12, 13, 14)]
    markers = [json.loads(v)["params"]["day"] for k, v in sorted(county.data().items())
               if "/_parts/" in k]  # fmt: skip
    assert markers == county.plan()
    assert through(stored(county)) == date.fromisoformat(day(10))


def test_finish_run_twice_changes_nothing(county: County) -> None:
    folder, _, now = begun(county, 15, broken=11)
    where = folder / "lake"
    assert refresh.finish(SRC, where, now, RULE) is not None
    record = (where / SRC / "_refreshed.json").read_bytes()
    assert refresh.finish(SRC, where, now, RULE) is None
    assert (where / SRC / "_refreshed.json").read_bytes() == record
