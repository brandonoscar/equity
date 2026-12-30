"""Ways to lose, misplace or hide days when a finished index is extended (equity.extend), from the
review of 2026-12-28: each was reproduced on the first version."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import extend, lake, refresh, source_dates
from equity.lake_sync import pull_state, push

from . import frozen_clock
from .test_extend import CLERK, FIRST, RULE, SRC, Clerk, County, Site, county, day  # noqa: F401
from .test_lake_sync import FakeBucket, make_store


def bundle(c: County) -> dict[str, str]:
    found: dict[str, str] = json.loads(c.bucket.objects[f"{SRC}/_state.json"])
    return found


# 1. The hole a failed day leaves is invisible to "checked through" ----------------------------


def test_a_failed_day_is_not_reported_as_read(county: County) -> None:  # noqa: F811
    county.clerk.record(*range(10, 15))
    county.clerk.broken = {day(11)}
    assert county.run(date(2026, 1, 16)) is not None
    assert day(11) not in county.plan()
    through = source_dates.read_through(bundle(county), FIRST)
    assert through == date.fromisoformat(day(10)), f"says read through {through}; {day(11)} is not"


def test_a_window_source_is_not_reported_as_read_through_the_run_date(
    county: County,  # noqa: F811
) -> None:
    """The same for the 101 sources planned as from/to: the date is that of the run."""
    plan = [{"from": "2026-11-29", "to": "2026-12-05"}, {"from": "2026-12-06", "to": "2026-12-12"}]
    rec = {"at": "2026-12-28T06:00:00+00:00", "mode": "extend"}
    state = {"_plan.json": json.dumps(plan), "_refreshed.json": json.dumps(rec),
             "_parts/00000.json": "", "_parts/00001.json": ""}  # fmt: skip
    assert source_dates.read_through(state, FIRST) == date(2026, 12, 12)


# 2. A window of one day makes the source impossible to extend, for good -----------------------


def real_plan(monkeypatch: pytest.MonkeyPatch, sid: str, at: datetime) -> list[dict[str, str]]:
    from equity.adapters.registry import by_source_id
    from equity.ingest import partitions

    adapter = by_source_id(sid)
    monkeypatch.setattr(frozen_clock.Frozen, "at", at)
    frozen_clock.install(monkeypatch)
    return list(partitions(adapter()))


@pytest.mark.parametrize(
    ("sid", "first_load"),
    [("tn.davidson.circuit_judgments", date(2026, 12, 28)),
     ("ga.dougherty.recorder_index", date(2027, 1, 15)),
     ("ga.newton.recorder_index", date(2027, 1, 15))],
)  # fmt: skip
def test_weekly_runs_keep_a_real_county_going(
    monkeypatch: pytest.MonkeyPatch, sid: str, first_load: date
) -> None:
    def at(d: date) -> datetime:
        return datetime(d.year, d.month, d.day, 12, tzinfo=UTC)

    plan, today = real_plan(monkeypatch, sid, at(first_load)), first_load
    for week in range(1, 9):
        today += timedelta(days=7)
        found = extend.extension(plan, real_plan(monkeypatch, sid, at(today)), today)
        assert not found.refused, f"week {week} ({today}): {found.refused}"
        plan += found.new


# 3. finish stopped while it renumbers ---------------------------------------------------------


def stopped(c: County, step: str, nth: int, rebuild: bool) -> None:
    """A machine that keeps its disk is stopped at the nth file operation of `step`, and the
    same commands are given again."""
    c.clerk.record(*range(10, 15))
    c.clerk.broken = {day(11)}
    c.clerk.today = date(2026, 1, 16)
    folder, store = c.machine(), make_store(c.bucket)
    where, now = folder / "lake", datetime(2026, 1, 16, 9, tzinfo=UTC)
    pull_state(store, where)
    refresh.pull_tails(store, where, [SRC], [RULE])
    left = [nth]

    class Stop(BaseException):
        pass

    def bomb(real: Any) -> Any:
        def call(self: Path, *a: Any, **k: Any) -> Any:
            if left[0] == 0:
                raise Stop
            left[0] -= 1
            return real(self, *a, **k)

        return call

    def guarded(work: Any) -> None:
        with pytest.MonkeyPatch.context() as m:
            for op in ("rename", "replace", "unlink"):
                m.setattr(Path, op, bomb(getattr(Path, op)))
            try:
                work()
            except Stop:
                return
        pytest.skip("fewer steps than that")

    def start() -> None:
        refresh.start(SRC, where, now, RULE)

    def finish() -> None:
        refresh.finish(SRC, where, now, RULE)

    if step == "start":
        guarded(start)
    else:
        start()
        c.build(folder)
        guarded(finish)
    if rebuild:
        start()
        c.build(folder)
    finish()
    push(store, where, mirror=True, only=frozenset({SRC}))


def wrong_parts(c: County) -> list[str]:
    """Stored parts whose documents are not of the day the plan gives them, or are missing."""
    plan, out = c.plan(), []
    state = c.state()
    assert "_counts.json" in state
    for i, d in enumerate(plan):
        key = f"{SRC}/instrument/{i:05d}.parquet"
        copy = c.root / "one.parquet"
        copy.write_bytes(c.bucket.objects.get(key, b""))
        days = set()
        if key in c.bucket.objects:
            days = {str(r[0]) for r in duckdb.connect().execute(
                f"SELECT DISTINCT recorded_on FROM '{copy}'").fetchall()}  # fmt: skip
        made = state[f"_parts/{i:05d}.json"]["params"]["day"]
        if days != {d} or made != d:
            out.append(f"part {i}: the plan says {d}, its marker {made}, its rows {sorted(days)}")
    return out


@pytest.mark.parametrize("rebuild", [False, True], ids=["finish", "start-build-finish"])
@pytest.mark.parametrize("nth", range(24))
def test_finish_stopped_anywhere_mixes_up_no_days(
    county: County,  # noqa: F811
    nth: int,
    rebuild: bool,
) -> None:
    stopped(county, "finish", nth, rebuild)
    assert wrong_parts(county) == []


@pytest.mark.parametrize("nth", range(8))
def test_ok_start_stopped_anywhere(county: County, nth: int) -> None:  # noqa: F811
    stopped(county, "start", nth, True)
    assert wrong_parts(county) == []


# 4. The second reading is dropped without a word ----------------------------------------------


def test_one_failed_day_does_not_hide_the_whole_second_reading(
    county: County,  # noqa: F811
) -> None:
    county.clerk.record(*range(10, 17))
    county.clerk.docs[f"{day(9)}-late"] = (day(9), "MORTGAGE")
    county.clerk.broken = {day(7)}  # finished long ago; only the second reading asks for it
    rec = county.run(date(2026, 1, 18))
    assert rec is not None
    late = [r["tables"] for r in county.rereads()]
    said = rec.get("reread")
    assert late or said, "a late document was read again, and neither set aside nor mentioned"


# 5. An evening run reads a day that is not over where the county is ---------------------------


@pytest.mark.parametrize("sid", ["nv.clark.justice_civil_judgments", "oh.warren.judgment_liens"])
def test_a_day_not_over_in_the_county_is_not_read(
    monkeypatch: pytest.MonkeyPatch, sid: str
) -> None:
    """The workflow runs at 00:47 UTC: 16:47 in Las Vegas, 19:47 in Ohio, the day before."""
    now = datetime(2026, 12, 29, 0, 47, tzinfo=UTC)
    old = real_plan(monkeypatch, sid, now - timedelta(days=7))
    found = extend.extension(old, real_plan(monkeypatch, sid, now), extend.today_in(sid, now))
    assert not found.refused
    last = max(w.last for p in found.new if (w := extend.window(p)))
    assert last < date(2026, 12, 28), f"{last} is planned while it is still {last} there"


# 6. Emptiness is judged by the oldest days when the plan is newest first ----------------------


class NewestFirst(Site):
    def partitions(self) -> Iterator[dict[str, str]]:
        yield from reversed(list(super().partitions()))


def test_empty_new_days_of_a_plan_listed_newest_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clerk = Clerk(today=FIRST + timedelta(days=81))
    clerk.record(*range(65, 80), each=20)  # the index is thin in its first years
    CLERK[:] = [clerk]
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: NewestFirst)
    c = County(tmp_path, FakeBucket(), clerk, monkeypatch)
    c.first_load()
    rule = refresh.Rule(("*",), (), RULE.every, extend.MODE, None, max_new=10, reread_days=0)
    rec = c.run(FIRST + timedelta(days=88), rule)
    assert rec is None, "7 days with no document were believed; the week before had 20 a day"


def test_second_reading_that_lost_every_document_stops_the_run(
    county: County,  # noqa: F811
) -> None:
    """The site answers with nothing for old and new days alike. Under 20 expected documents the
    new days are believed, though the second reading shows that the site is not answering."""
    county.clerk.docs.clear()
    rec = county.run(date(2026, 1, 18))
    assert rec is None, f"accepted as empty: {rec and rec['reread']}"


# 7. A window that was open when it was first read ---------------------------------------------


def test_a_month_read_half_way_through_is_not_taken_for_whole() -> None:
    """extend's docstring: such a source is refused. It is judged by today's date only."""
    old = [{"month": "2026-11"}, {"month": "2026-12"}]  # read on 2026-12-14
    assert extend.extension(old, old, date(2026, 12, 28)).refused
    found = extend.extension(old, old, date(2027, 1, 5))
    assert found.refused, "December 15-31 were never read and are now taken for read"


# Claims that hold -----------------------------------------------------------------------------


def test_ok_reread_is_not_counted_nor_deleted(county: County) -> None:  # noqa: F811
    county.clerk.record(*range(10, 17))
    county.clerk.docs[f"{day(8)}-late"] = (day(8), "MORTGAGE")
    county.run(date(2026, 1, 18))
    where = county.root / f"run{county.runs}" / "lake"
    store = make_store(county.bucket)
    aside = {k for k in county.bucket.objects if "/_reread/" in k}
    assert any(k.endswith("instrument.parquet") for k in aside)
    from equity.lake_sync import pull_parts

    pull_parts(store, where, [SRC])
    lake.build_catalog(where, county.root / "cat.duckdb")
    con = duckdb.connect(str(county.root / "cat.duckdb"), read_only=True)
    n = con.execute("SELECT count(*), count(DISTINCT instrument_uid) FROM instrument").fetchone()
    assert n == (34, 34)
    push(store, where, prune_finished=True, mirror=True, only=frozenset({SRC}))
    assert aside <= set(county.bucket.objects)
    assert county.documents().count(f"{day(8)}-0") == 1


def test_ok_extending_a_plan_listed_newest_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clerk = Clerk(today=date(2026, 1, 11))
    clerk.record(*range(17))
    CLERK[:] = [clerk]
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: NewestFirst)
    c = County(tmp_path, FakeBucket(), clerk, monkeypatch)
    c.first_load()
    c.run(date(2026, 1, 18))
    assert c.plan() == [day(n) for n in (*range(9, -1, -1), *range(10, 17))]
    assert wrong_parts(c) == []
    assert c.documents() == sorted(clerk.docs)


def test_ok_a_pruned_source_is_extended(county: County) -> None:  # noqa: F811
    county.bucket.objects.clear()
    county.first_load()
    folder, store = county.root / f"run{county.runs}", make_store(county.bucket)
    push(store, folder / "lake", prune_finished=True)
    assert f"{SRC}/_offloaded" in county.bucket.objects
    county.clerk.record(*range(10, 17), each=0)
    county.clerk.record(12)  # and most new days are empty
    county.run(date(2026, 1, 18))
    assert county.documents() == sorted(county.clerk.docs)
    assert len(county.plan()) == 17


def test_ok_switched_off_everywhere(tmp_path: Path) -> None:
    src = tmp_path / "nj.burlington.recorder_index"
    src.mkdir()
    (src / "_counts.json").write_text("{}")
    now = datetime(2027, 6, 1, tzinfo=UTC)
    assert refresh.due(tmp_path, now, refresh.rules(), [src.name]) == []
    assert refresh.due(tmp_path, now, refresh.rules(trial=True), [src.name]) == [src.name]
