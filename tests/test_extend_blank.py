"""Adding days (equity.extend): a site that answers "no results" when it has some.

A page that broke, a site that has had enough and an index that is some days behind all look like
days without a document. None may be recorded as read."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from equity import extend, refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.lake_sync import pull_state, push
from tests.test_extend import CLERK, FIRST, RULE, SRC, County, Site, day
from tests.test_extend import county as county
from tests.test_extend_stops import ONLY, stored, through
from tests.test_lake_sync import make_store

WIDE = refresh.Rule(("*",), (), RULE.every, extend.MODE, None, max_new=40, reread_days=14)
Answer = Callable[[int], str | Exception]


def answers(c: County, patch: pytest.MonkeyPatch, how: Answer) -> None:
    """how(n) -> "ok", "blank" or an exception, for the n-th request of a run (from 0)."""
    fetch = Site.fetch

    def fetched(self: Site, request: FetchRequest) -> Fetched:
        what, docs = how(len(c.clerk.asked)), c.clerk.docs
        if isinstance(what, Exception):
            c.clerk.asked.append("error")
            raise what
        if what == "blank":
            c.clerk.docs = {}
        try:
            return fetch(self, request)
        finally:
            c.clerk.docs = docs

    patch.setattr(Site, "fetch", fetched)


def lost(c: County) -> list[str]:
    """The documents of days recorded as read that are not stored."""
    have, read = set(c.documents()), set()
    for params in c.state()["_plan.json"]:
        window = extend.window(params)
        assert window is not None
        read |= {str(d) for d in extend._days(window)}
    return sorted(n for n, (at, _) in c.clerk.docs.items() if at in read and n not in have)


def fill(c: County, days: Any, each: int, first_day: date) -> None:
    """Another court: these days have documents, and it was first loaded on `first_day`."""
    c.clerk.docs.clear()
    c.bucket.objects.clear()
    c.clerk.today = first_day
    c.clerk.record(*days, each=each)
    c.first_load()


def by_week(c: County, patch: pytest.MonkeyPatch) -> None:
    def partitions(self: Site) -> Any:
        first, today = FIRST, CLERK[0].today
        while first < today:
            last = min(first + timedelta(days=6), today - timedelta(days=1))
            yield {"from": first.isoformat(), "to": last.isoformat()}
            first = last + timedelta(days=1)

    def fetch(self: Site, request: FetchRequest) -> Fetched:
        clerk, (a, b) = CLERK[0], (request.params["from"], request.params["to"])
        clerk.asked.append(a)
        rows = {n: k for n, (at, k) in clerk.docs.items() if a <= at <= b}
        at = datetime(clerk.today.year, clerk.today.month, clerk.today.day, 6, tzinfo=UTC)
        page = json.dumps({"day": a, "rows": rows}).encode()
        return Fetched(SRC, f"mem://clerk?{a}&{clerk.today}", at, 200, page, "json")

    patch.setattr(Site, "partitions", partitions)
    patch.setattr(Site, "fetch", fetch)
    fill(c, range(200), 15, date(2026, 3, 12))


@pytest.mark.parametrize("then", ["blank", "error", "the end of the run's time"])
def test_a_blank_week_is_not_read(
    county: County, monkeypatch: pytest.MonkeyPatch, then: str
) -> None:
    by_week(county, monkeypatch)
    had = county.state()["_plan.json"]
    stop = RuntimeError("HTTP 403: stands for the end") if then[0] == "t" else ValueError("page")
    answers(county, monkeypatch, lambda n: "blank" if n < 1 or then == "blank" else stop)
    for n in range(3):
        assert county.run(date(2026, 3, 19) + timedelta(days=n), WIDE) is None
    assert county.state()["_plan.json"] == had


def test_a_week_the_index_has_not_come_to_is_asked_for_again(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_week(county, monkeypatch)
    had, docs = county.state()["_plan.json"], county.clerk.docs
    county.clerk.docs = {k: v for k, v in docs.items() if v[0] < "2026-03-12"}
    assert county.run(date(2026, 3, 19), WIDE) is None
    county.clerk.docs = docs
    assert county.run(date(2026, 3, 26), WIDE) is not None
    assert len(county.state()["_plan.json"]) == len(had) + 2 and not lost(county)


def test_the_last_days_of_an_index_that_is_behind_wait_for_the_next_run(county: County) -> None:
    """Its other new days have documents. The days it has not come to are not failures: they do
    not make the source due every day, and hold back the date it is read through."""
    fill(county, range(28), 30, FIRST + timedelta(days=28))
    county.clerk.record(*range(28, 32), each=30)
    rec = county.run(FIRST + timedelta(days=36), WIDE)
    assert rec is not None and through(stored(county)) == date.fromisoformat(day(31))
    assert rec["early"] == rec["left"] == [{"day": day(n)} for n in range(32, 36)]
    county.clerk.record(*range(32, 60), each=30)
    rec = county.run(FIRST + timedelta(days=43), WIDE)
    assert rec is not None and "left" not in rec and not lost(county)
    assert through(stored(county)) == date.fromisoformat(day(42))


def test_a_small_court_that_is_blank_for_good_is_never_believed(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A document every fourth day, and time for three days a run."""
    fill(county, range(0, 200, 4), 1, date(2026, 3, 2))
    had, stop = county.plan(), RuntimeError("HTTP 403: stands for the end of the run's time")
    answers(county, monkeypatch, lambda n: "blank" if n < 3 else stop)
    for n in range(4):
        county.run(date(2026, 4, 20) + timedelta(days=n), WIDE)
    assert not lost(county) and county.plan()[: len(had)] == had


def test_days_read_after_the_last_good_one_are_not_believed_for_their_place_in_the_plan(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After three failures in a row a build tries the last day. It answers, and then the site
    shows nothing any more: every day between was read after it."""
    county.clerk.record(*range(10, 60), each=30)
    with monkeypatch.context() as m:
        answers(
            county, m, lambda n: ValueError("503") if 2 <= n < 5 else "ok" if n < 6 else "blank"
        )
        county.run(date(2026, 1, 31), WIDE)
    assert not lost(county) and through(stored(county)) == date.fromisoformat(day(11))
    county.run(date(2026, 2, 7), WIDE)
    assert not lost(county) and through(stored(county)) == date(2026, 2, 6)


def test_a_second_reading_of_an_earlier_build_is_no_evidence(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stopped before `finish`; on the same disk the next build asks only for the day that had
    failed, and the site is blank by then."""
    county.clerk.record(*range(10, 60), each=30)
    county.clerk.today, now = date(2026, 1, 18), datetime(2026, 1, 18, 9, tzinfo=UTC)
    folder, store = county.machine(), make_store(county.bucket)
    where = folder / "lake"
    for again in (False, True):
        pull_state(store, where)
        refresh.pull_tails(store, where, [SRC], [WIDE])
        refresh.start(SRC, where, now, WIDE)
        county.clerk.broken = set() if again else {day(11)}
        if again:
            answers(county, monkeypatch, lambda n: "blank")
        county.build(folder)
    refresh.finish(SRC, where, now, WIDE)
    push(store, where, mirror=True, only=ONLY)
    assert not lost(county) and day(11) not in county.plan()


def test_without_the_finished_parts_a_blank_page_is_not_believed(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_answer(*_: Any) -> int:
        raise OSError("HTTP 500")

    county.clerk.record(*range(10, 40), each=2)
    monkeypatch.setattr(extend, "pull_tail", no_answer)
    answers(county, monkeypatch, lambda n: "blank")
    assert county.run(date(2026, 1, 18), WIDE) is None
    assert county.plan() == [day(n) for n in range(10)]


def test_one_finished_day_that_never_answers_again_does_not_hold_a_court_up(
    county: County,
) -> None:
    """Five weeks without a filing, and the last day that had one shows an error page since."""
    fill(county, [*range(45), *range(80, 200)], 2, date(2026, 3, 2))
    county.clerk.broken = {day(44)}
    for n in range(2):
        assert county.run(date(2026, 3, 9) + timedelta(days=7 * n), WIDE) is not None
    assert county.plan()[-1] == "2026-03-15" and not lost(county)
