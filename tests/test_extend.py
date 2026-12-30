"""Finished indexes kept up to date (equity.extend): a made-up county clerk that indexes some
documents late, corrects one and takes one off. Build, refresh and storage code are the real one."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import duckdb
import pytest

from equity import extend, lake, refresh
from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.recorder_platform import day_partitions
from equity.adapters.registry import REGISTRY
from equity.adapters.rows import RecordContext
from equity.lake_sync import pull_state, push

from .test_ingest import Tiny
from .test_lake_sync import FakeBucket, make_store

SRC = "test.clerk"
FIRST = date(2026, 1, 1)
RULE = refresh.Rule(("*",), (), timedelta(days=7), extend.MODE, None, max_new=10, reread_days=3)


def day(n: int) -> str:
    return (FIRST + timedelta(days=n)).isoformat()


@dataclass
class Clerk:
    """The county's site: documents by number, each with its recording day and its type."""

    today: date
    docs: dict[str, tuple[str, str]] = field(default_factory=dict)
    broken: set[str] = field(default_factory=set)  # days the site cannot answer
    asked: list[str] = field(default_factory=list)
    lag: int = 1

    def record(self, *days: int, each: int = 2) -> None:
        for n in days:
            for i in range(each):
                self.docs[f"{day(n)}-{i}"] = (day(n), "MORTGAGE")


CLERK: list[Clerk] = []


class Site(Tiny):
    source_id: ClassVar[str] = SRC

    def partitions(self) -> Iterator[dict[str, str]]:
        yield from day_partitions(SRC, FIRST, CLERK[0].today, CLERK[0].lag)

    def fetch(self, request: FetchRequest) -> Fetched:
        clerk = CLERK[0]
        asked = request.params["day"]
        clerk.asked.append(asked)
        if asked in clerk.broken:
            raise ValueError("the site shows an error page")
        rows = {n: kind for n, (at, kind) in sorted(clerk.docs.items()) if at == asked}
        now = datetime(clerk.today.year, clerk.today.month, clerk.today.day, 6, tzinfo=UTC)
        return Fetched(SRC, f"mem://clerk?{asked}&{clerk.today}", now, 200,
                       json.dumps({"day": asked, "rows": rows}).encode(), "json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        page = json.loads(fetched.content)
        for number, kind in page["rows"].items():
            ctx = RecordContext(fetched, "99001", number, "row", {"n": number, "kind": kind})
            yield ctx.source_record()
            yield ctx.fact("instrument", instrument_uid=f"99001-{number}", instrument_number=number,
                           doc_type="MORTGAGE", doc_type_raw=kind,
                           recorded_on=date.fromisoformat(page["day"]))  # fmt: skip


@dataclass
class County:
    root: Path
    bucket: FakeBucket
    clerk: Clerk
    patch: pytest.MonkeyPatch
    runs: int = 0

    def machine(self) -> Path:
        """A new hosted runner: nothing on it but what it downloads."""
        self.runs += 1
        folder = self.root / f"run{self.runs}"
        for name, path in (("LAKE", folder / "lake"), ("WORK", folder / "work")):
            self.patch.setattr(lake, name, path)
        return folder

    def build(self, folder: Path) -> None:
        """The build program, without its question to the real storage."""
        assert folder / "lake" == lake.LAKE
        self.patch.setattr("equity.lake.build.__defaults__", (folder / "raw", None))
        lake.main(["build", SRC, "--no-storage-check"])

    def first_load(self) -> None:
        folder = self.machine()
        self.build(folder)
        push(make_store(self.bucket), folder / "lake")

    def run(self, today: date, rule: refresh.Rule = RULE) -> dict[str, Any] | None:
        """One scheduled run on a new runner: the steps of the refresh workflow."""
        self.clerk.today = today
        self.clerk.asked.clear()
        folder, store = self.machine(), make_store(self.bucket)
        where, now = folder / "lake", datetime(today.year, today.month, today.day, 9, tzinfo=UTC)
        pull_state(store, where)
        refresh.pull_tails(store, where, [SRC], [rule])
        self.said = refresh.start(SRC, where, now, rule)
        if self.said != "no new days":
            self.build(folder)
        record = refresh.finish(SRC, where, now, rule)
        push(store, where, mirror=True, only=frozenset({SRC}))
        return record

    def state(self) -> dict[str, Any]:
        raw = json.loads(self.bucket.objects[f"{SRC}/_state.json"])
        return {k: json.loads(v) for k, v in raw.items()}

    def plan(self) -> list[str]:
        return [p["day"] for p in self.state()["_plan.json"]]

    def data(self) -> dict[str, bytes]:
        """The stored parts and their markers."""
        folders = tuple(f"{SRC}/{t}/" for t in ("_parts", "instrument", "source_record"))
        return {k: v for k, v in self.bucket.objects.items() if k.startswith(folders)}

    def documents(self) -> list[str]:
        """Every stored document, twice if it is stored twice."""
        out = self.root / "check"
        out.mkdir(exist_ok=True)
        for k, v in self.bucket.objects.items():
            if k.startswith(f"{SRC}/instrument/"):
                (out / k.rpartition("/")[2]).write_bytes(v)
        rows = duckdb.connect().execute(
            f"SELECT instrument_uid[7:] FROM read_parquet('{out}/*.parquet') ORDER BY 1"
        )
        return [r[0] for r in rows.fetchall()]

    def rereads(self) -> list[dict[str, Any]]:
        return [json.loads(v) for k, v in sorted(self.bucket.objects.items())
                if k.startswith(f"{SRC}/_reread/") and k.endswith(".json")]  # fmt: skip


LOADED: dict[str, bytes] = {}


@pytest.fixture
def county(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> County:
    clerk = Clerk(today=date(2026, 1, 11))
    clerk.record(*range(10))
    CLERK[:] = [clerk]
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Site)
    made = County(tmp_path, FakeBucket(), clerk, monkeypatch)
    if not LOADED:  # the same first load for every test here: built once, about 6 seconds
        made.first_load()
        LOADED.update(made.bucket.objects)
    made.bucket.objects.update(LOADED)
    clerk.asked.clear()
    assert made.plan() == [day(n) for n in range(10)]
    return made


def test_new_days_are_added_and_finished_days_are_left_alone(county: County) -> None:
    before = county.data()
    county.clerk.record(*range(10, 17))
    rec = county.run(date(2026, 1, 18))
    assert rec is not None and rec["mode"] == "extend" and rec["reread"] == {}
    assert county.said == "7 new partitions, 3 read again"
    assert county.plan() == [day(n) for n in range(17)]
    assert {k: v for k, v in county.data().items() if k in before} == before
    assert county.documents() == sorted(county.clerk.docs)
    assert sorted(set(county.clerk.asked)) == [day(n) for n in range(7, 17)]  # 3 again, 7 new
    assert county.state()["_counts.json"]["instrument"] == 34
    assert county.rereads() == []


def test_a_column_the_table_gained_since_is_no_change(county: County, tmp_path: Path) -> None:
    """A row's fact_hash covers its table's columns: rows stored before a column was added have
    another one, though they say the same. A real correction is still found."""
    for key in [k for k in county.data() if k.startswith(f"{SRC}/instrument/")]:
        old, new = tmp_path / "old.parquet", tmp_path / "new.parquet"
        old.write_bytes(county.bucket.objects[key])
        duckdb.connect().execute(
            f"COPY (SELECT * EXCLUDE (book, fact_hash), 'before' AS fact_hash "
            f"FROM read_parquet('{old}')) TO '{new}' (FORMAT parquet)"
        )
        county.bucket.objects[key] = new.read_bytes()
    county.clerk.record(*range(10, 17))
    rec = county.run(date(2026, 1, 18))
    assert rec is not None and rec["reread"] == {}
    number = next(n for n, (at, _) in county.clerk.docs.items() if at == day(16))
    county.clerk.docs[number] = (day(16), "RELEASE")
    rec = county.run(date(2026, 1, 25))
    assert rec is not None and rec["reread"] == {
        "instrument": {"added": 0, "changed": 1, "gone": 0}
    }


def test_a_second_run_adds_nothing(county: County) -> None:
    county.clerk.record(*range(10, 17))
    county.clerk.docs[f"{day(8)}-late"] = (day(8), "MORTGAGE")
    county.run(date(2026, 1, 18))
    data, aside = county.data(), county.rereads()
    assert len(aside) == 1
    county.run(date(2026, 1, 18))
    assert county.said == "no new days" and county.clerk.asked == []
    assert county.data() == data and county.rereads() == aside


def test_late_changed_and_removed_documents_are_set_aside(county: County) -> None:
    before = county.data()
    clerk = county.clerk
    clerk.record(*range(10, 12))
    clerk.docs[f"{day(8)}-late"] = (day(8), "MORTGAGE")
    clerk.docs[f"{day(9)}-0"] = (day(9), "DEED OF TRUST")
    del clerk.docs[f"{day(9)}-1"]
    clerk.docs[f"{day(2)}-late"] = (day(2), "MORTGAGE")  # older than the days read again
    rec = county.run(date(2026, 1, 13))
    assert rec is not None
    assert rec["reread"]["instrument"] == {"added": 1, "changed": 1, "gone": 1}
    (found,) = county.rereads()
    assert found["tables"]["instrument"]["gone_keys"] == [[f"99001-{day(9)}-1"]]
    aside = [k for k in county.bucket.objects if k.startswith(f"{SRC}/_reread/")]
    (kept,) = [k for k in aside if k.endswith("/instrument.parquet")]
    copy = county.root / "aside.parquet"
    copy.write_bytes(county.bucket.objects[kept])
    rows = duckdb.connect().execute(
        f"SELECT instrument_uid[7:], doc_type_raw FROM '{copy}' ORDER BY 1"
    )
    assert rows.fetchall() == [(f"{day(8)}-late", "MORTGAGE"), (f"{day(9)}-0", "DEED OF TRUST")]
    assert {k: v for k, v in county.data().items() if k in before} == before


def test_the_same_differences_are_reported_once(county: County) -> None:
    rule = refresh.Rule(("*",), (), RULE.every, extend.MODE, None, max_new=10, reread_days=40)
    county.clerk.docs[f"{day(8)}-late"] = (day(8), "MORTGAGE")
    county.clerk.record(10)
    county.run(date(2026, 1, 12), rule)
    county.clerk.record(11)
    county.run(date(2026, 1, 13), rule)
    assert len(county.rereads()) == 1
    del county.clerk.docs[f"{day(8)}-late"]  # taken off again: the list is empty, and says so
    county.clerk.record(12)
    county.run(date(2026, 1, 14), rule)
    assert [bool(r["tables"]) for r in county.rereads()] == [True, False]


def test_a_day_the_site_cannot_answer_is_read_at_the_next_run(county: County) -> None:
    county.clerk.record(*range(10, 15))
    county.clerk.broken = {day(11)}
    county.clerk.docs[f"{day(8)}-late"] = (day(8), "MORTGAGE")
    rec = county.run(date(2026, 1, 16))
    assert rec is not None
    assert rec["reread"]["instrument"]["added"] == 1  # a day that never answers hides nothing
    assert county.plan() == [day(n) for n in (*range(11), 12, 13, 14)]
    assert "_counts.json" in county.state()
    assert f"{day(11)}-0" not in county.documents()
    county.clerk.broken = set()
    county.clerk.record(15)
    county.run(date(2026, 1, 17))
    assert county.plan() == [day(n) for n in (*range(11), 12, 13, 14, 15, 11)]
    assert county.documents() == sorted(set(county.clerk.docs) - {f"{day(8)}-late"})
    numbers = [int(k[-10:-5]) for k in county.state() if k.startswith("_parts/")]
    assert sorted(numbers) == list(range(16))


def test_a_run_that_reads_nothing_leaves_the_finished_source_as_it_was(county: County) -> None:
    before = county.data()
    county.clerk.record(*range(10, 13))
    county.clerk.broken = {day(n) for n in range(10, 13)}
    assert county.run(date(2026, 1, 14)) is None
    assert county.data() == before and county.plan() == [day(n) for n in range(10)]
    assert county.state()["_counts.json"]["instrument"] == 20
    assert county.state()["_refresh_failed.json"]["reason"] == "build not finished"
    county.clerk.broken = set()
    assert county.run(date(2026, 1, 14)) is not None
    assert county.documents() == sorted(county.clerk.docs)
    assert "_refresh_failed.json" not in county.state()


def test_an_index_that_answers_with_nothing_is_not_believed(county: County) -> None:
    """A changed page often still answers, with no rows. Ten empty days are no quiet weeks."""
    before = county.data()
    rule = refresh.Rule(("*",), (), RULE.every, extend.MODE, None, max_new=10, reread_days=0)
    assert county.run(date(2026, 1, 21), rule) is None
    assert county.state()["_refresh_failed.json"]["reason"] == "empty"
    assert county.data() == before and "_counts.json" in county.state()
    county.clerk.record(*range(10, 20))
    assert county.run(date(2026, 1, 21), rule) is not None
    assert county.documents() == sorted(county.clerk.docs)


def test_a_county_far_behind_catches_up_over_several_runs(county: County) -> None:
    county.clerk.record(*range(10, 35))
    seen = []
    for _ in range(4):
        county.run(date(2026, 2, 5))
        seen.append(len(county.plan()))
    assert seen == [20, 30, 35, 35]
    assert county.documents() == sorted(county.clerk.docs)


def test_a_refresh_stopped_half_way_goes_on(county: County, tmp_path: Path) -> None:
    """A machine that keeps its disk is stopped after two of the new days."""
    county.clerk.record(*range(10, 15))
    county.clerk.today = date(2026, 1, 16)
    folder, store = county.machine(), make_store(county.bucket)
    where, now = folder / "lake", datetime(2026, 1, 16, 9, tzinfo=UTC)
    stored = dict(county.bucket.objects)
    pull_state(store, where)
    refresh.start(SRC, where, now, RULE)
    county.clerk.broken = {day(n) for n in range(12, 15)}
    county.build(folder)
    push(store, where)  # a loader's --watch: nothing of it is stored yet
    assert county.bucket.objects == stored
    assert refresh.due(where, now, [RULE], [SRC]) == [SRC]
    assert refresh.start(SRC, where, now, RULE) == "new days pending"
    county.clerk.broken = set()
    county.build(folder)
    assert refresh.finish(SRC, where, now, RULE) is not None
    push(store, where)
    assert county.documents() == sorted(county.clerk.docs)


def test_a_rebuild_is_never_stored_by_adding_days_to_it(county: County) -> None:
    """Found by the simulation: a rebuild left half way on a machine and finished by a plain
    `lake build` was extended, accepted as an extension, and replaced every stored day."""
    folder = county.machine()
    where, now = folder / "lake", datetime(2026, 1, 12, tzinfo=UTC)
    pull_state(make_store(county.bucket), where)
    weekly = refresh.Rule(("*",), (), timedelta(days=7), "rebuild")
    refresh.start(SRC, where, now, weekly)
    county.clerk.today = date(2026, 1, 12)
    county.build(folder)
    with pytest.raises(RuntimeError, match="never accepted"):
        refresh.start(SRC, where, now, RULE)
    county.patch.setattr(refresh, "blanked", lambda *a: None)
    assert refresh.finish(SRC, where, now, weekly) is not None
    county.clerk.today = date(2026, 1, 15)
    with pytest.raises(RuntimeError, match="not stored yet"):
        refresh.start(SRC, where, now + timedelta(days=3), RULE)


def test_a_source_its_site_refused_is_not_asked_again(county: County) -> None:
    folder = county.machine()
    pull_state(make_store(county.bucket), folder / "lake")
    (folder / "lake" / SRC / "_stopped.json").write_text("{}")
    now = datetime(2026, 2, 1, tzinfo=UTC)
    assert refresh.due(folder / "lake", now, [RULE], [SRC]) == []
    with pytest.raises(RuntimeError, match="refused the loader"):
        refresh.start(SRC, folder / "lake", now, RULE)


# Which days are new -------------------------------------------------------------------------------

TODAY = date(2027, 1, 30)


def spans(*pairs: tuple[str, str], first: str = "day") -> list[dict[str, str]]:
    return [{first: a, "to": b} for a, b in pairs]


def test_a_last_window_cut_short_goes_on_the_day_after() -> None:
    """The first load of a county read by quarters ended part-way through one."""
    old = spans(("2026-07-01", "2026-09-30"), ("2026-10-01", "2026-12-14"))
    fresh = spans(("2026-07-01", "2026-09-30"), ("2026-10-01", "2026-12-31"),
                  ("2027-01-01", "2027-01-16"))  # fmt: skip
    found = extend.extension(old, fresh, TODAY)
    assert found.new == spans(("2026-12-15", "2026-12-31"), ("2027-01-01", "2027-01-16"))
    assert extend.extension(old + found.new, fresh, TODAY).new == []


def test_a_window_whose_to_is_the_day_after_keeps_that_meaning() -> None:
    old = spans(("2026-12-01", "2026-12-08"), ("2026-12-08", "2026-12-12"), first="from")
    fresh = spans(("2026-12-01", "2026-12-08"), ("2026-12-08", "2026-12-15"), first="from")
    assert extend.extension(old, fresh, TODAY).new == spans(("2026-12-12", "2026-12-15"),
                                                            first="from")  # fmt: skip


def test_months_are_counted_as_months_and_each_kind_on_its_own() -> None:
    old = [{"group": g, "month": "2026-11"} for g in ("land", "judgments")]
    fresh = [*old, {"group": "land", "month": "2026-12"}]
    assert extend.extension(old, fresh, TODAY).new == [{"group": "land", "month": "2026-12"}]


def test_a_plan_listed_newest_first_gets_its_new_days_at_the_end() -> None:
    old = [{"day": day(n)} for n in (2, 1, 0)]
    fresh = [{"day": day(n)} for n in (4, 3, 2, 1, 0)]
    assert extend.extension(old, fresh, TODAY).new == [{"day": day(3)}, {"day": day(4)}]


@pytest.mark.parametrize(
    ("old", "fresh", "why"),
    [
        ([], [{"day": day(0)}], "no finished plan"),
        ([{"file": "all"}], [{"file": "all"}], "not a window of days"),
        ([{"day": "2027-01-30"}], [{"day": "2027-01-30"}], "was not over yet"),
        ([{"month": "2027-01"}], [{"month": "2027-01"}], "was not over yet"),
        (spans((day(0), day(8))), spans((day(0), day(8))), "cannot be told"),
        ([{"day": day(0)}], [{"day": day(0)}, {"day": day(1), "book": "OR"}], "of a kind"),
        ([{"day": day(0)}], [{"when": day(1)}], "more than one way"),
        ([{"day": "2026-11-05"}], [{"month": "2026-11"}], "partly read"),
    ],
)  # fmt: skip
def test_a_plan_that_cannot_be_extended_is_refused(
    old: list[dict[str, str]], fresh: list[dict[str, str]], why: str
) -> None:
    found = extend.extension(old, fresh, TODAY)
    assert why in found.refused and found.new == []


def test_a_finished_source_with_parts_missing_here_is_not_extended(county: County) -> None:
    """Its build would read those days from the site again."""
    folder = county.machine()
    pull_state(make_store(county.bucket), folder / "lake")
    (folder / "lake" / SRC / "_parts" / "00004.json").unlink()
    county.clerk.today = date(2026, 1, 20)
    with pytest.raises(RuntimeError, match="1 finished parts have no marker"):
        refresh.start(SRC, folder / "lake", datetime(2026, 1, 20, tzinfo=UTC), RULE)


# The setting --------------------------------------------------------------------------------------


def test_it_is_switched_off() -> None:
    assert [r for r in refresh.rules() if r.mode == extend.MODE] == []
    (rule,) = [r for r in refresh.rules(trial=True) if r.mode == extend.MODE]
    assert rule.max_new > 0 and rule.reread_days > 0


def test_every_index_the_setting_names_is_read_by_days(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real adapters' plans, today's against one of 33 days ago: none is refused, and each
    day is planned once."""
    from equity.adapters.registry import by_source_id
    from equity.ingest import partitions

    trial = refresh.rules(trial=True)
    named = [c.source_id for c in REGISTRY
             if (r := refresh.rule_for(c.source_id, trial)) and r.mode == extend.MODE]  # fmt: skip
    assert len(named) > 300
    today = datetime.now(UTC).date()
    refused = {}
    for sid in named:
        plan = list(partitions(by_source_id(sid)()))
        found = extend.windows(plan)
        if isinstance(found, str):
            refused[sid] = found
            continue
        newest = max(w.last for w in found)
        both = [(p, w) for p, w in zip(plan, found, strict=True)
                if w.last > newest - timedelta(days=150)]  # fmt: skip
        plan = [p for p, _ in both]
        old = [p for p, w in both if w.last <= newest - timedelta(days=33)]
        new = extend.extension(old, plan, today)
        if new.refused or extend.extension(old + new.new, plan, today).new:
            refused[sid] = new.refused or "its new days are planned again"
    assert refused == {}
