"""Ways a load can lose or repeat records while calling itself finished.

A finished part is never read again, so each of these is silent: nothing fails, and the records
are gone. Tests marked xfail are faults in the code today, each reproduced here. The marks are
strict: the test starts failing when its fault is fixed, and then only the mark has to go.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import gc
import json
import shutil
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import duckdb
import pytest

import equity
from equity import lake
from equity.adapters.base import Adapter, Fetched, FetchRequest, NormalizedRow
from equity.adapters.day_index import DayIndexAdapter
from equity.adapters.http import Response
from equity.adapters.recorder_platform import us_date
from equity.adapters.registry import REGISTRY
from equity.adapters.rows import RecordContext
from equity.lake_sync import pull_parts, pull_state, push

from .test_ingest import Planned, Tiny
from .test_lake_sync import FakeBucket, make_store

SID = "test.tiny"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "adapters"
ADAPTERS = Path(equity.__file__).parent / "adapters"


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """machine("a", Adapter): work on computer "a", loading with that adapter. Returns its lake."""

    def use(name: str, adapter: type[Adapter]) -> Path:
        monkeypatch.setattr(lake, "LAKE", tmp_path / name / "lake")
        monkeypatch.setattr(lake, "WORK", tmp_path / name / "work")
        (tmp_path / name / "work").mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: adapter)
        return tmp_path / name / "lake"

    return use


def build(where: Path) -> dict[str, int]:
    return lake.build(SID, raw_dir=where.parent / "raw")


def parcels(where: Path, column: str = "parid_raw") -> list[str]:
    """What a reader of this lake sees: every Parquet file, whether or not a marker names it."""
    files = [p.as_posix() for p in sorted((where / SID / "parcel").glob("*.parquet"))]
    if not files:
        return []
    sql = f"SELECT {column} FROM read_parquet({files}) ORDER BY retrieved_at, {column}"
    return [str(r[0]) for r in duckdb.sql(sql).fetchall()]


# --- a build stopped part-way ------------------------------------------------------------------


class Killed(BaseException):
    """The process ends here: nothing after this line runs."""


def kill_at(m: pytest.MonkeyPatch, step: int, torn: bool) -> list[str]:
    """Stop at the step-th change to a file; torn: half of a text file is written first."""
    seen: list[str] = []

    def guard(owner: Any, name: str) -> None:
        real = getattr(owner, name)

        def call(*args: Any, **kw: Any) -> Any:
            seen.append(name)
            if len(seen) == step:
                if torn and name == "write_text":
                    real(args[0], args[1][: len(args[1]) // 2])
                raise Killed
            return real(*args, **kw)

        m.setattr(owner, name, call)

    for name in ("write_text", "replace", "unlink"):
        guard(Path, name)
    guard(shutil, "copyfile")
    return seen


def test_a_build_killed_at_any_step_resumes_to_the_same_records(
    machine: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The job limit can end a build anywhere. The next run must end with the same records, or
    fail out loud (a half-written marker); it must never finish with others."""
    # Running the migrations is most of a small build's time: make the empty database once.
    empty = tmp_path / "empty.duckdb"
    con = lake.connect(str(empty))
    lake.migrate(con, lake.system_clock)
    con.close()
    blank, connect = empty.read_bytes(), lake.connect

    def ready(path: str) -> duckdb.DuckDBPyConnection:
        with open(path, "wb") as fh:
            fh.write(blank)
        return connect(path)

    monkeypatch.setattr(lake, "connect", ready)
    monkeypatch.setattr(lake, "migrate", lambda con, clock: None)
    resumed, refused, step, torn = 0, 0, 1, False
    while True:
        where = machine(f"m{step}{torn}", Planned)
        with monkeypatch.context() as m:
            seen = kill_at(m, step, torn)
            with contextlib.suppress(Killed):
                build(where)
        if len(seen) < step:
            break  # the build has no such step: every one has been tried
        gc.collect()  # a real kill closes the scratch database; here its last reference does
        try:
            build(where)
        except json.JSONDecodeError:
            assert torn
            refused += 1
        else:
            assert parcels(where) == ["1", "2", "3"], f"killed at step {step} ({seen[-1]})"
            resumed += 1
        # Each write is tried twice: killed before it, and half-way through it.
        torn = seen[-1] == "write_text" and not torn
        step += not torn
    assert step > 10 and resumed > refused


def test_an_upload_that_fails_anywhere_never_promises_a_part_it_lacks(
    machine: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Storage answers HTTP 500 for good after the n-th upload, for every n. Another computer
    must find the records of every part that storage calls finished."""

    class Failing(FakeBucket):
        left = 10_000

        def __call__(self, method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
            if method == "POST" and "/object/list/" not in url:
                if self.left == 0:
                    raise OSError("HTTP 500")
                self.left -= 1
            return super().__call__(method, url, data, headers)

    down = {"2,3"}

    class Stops(Planned):
        def fetch(self, request: FetchRequest) -> Fetched:
            if request.params["ids"] in down:
                raise RuntimeError("the job ended")
            return super().fetch(request)

    where = machine("builder", Stops)
    with pytest.raises(RuntimeError, match="job ended"):
        build(where)
    first = FakeBucket()
    push(make_store(first), where)
    down.clear()
    build(where)
    for n in range(100):
        bucket = Failing()
        bucket.objects, bucket.left = dict(first.objects), n
        try:
            push(make_store(bucket), where)
            whole = True
        except OSError:
            whole = False
        bucket.left = 10_000
        reader = where.parent / f"reader{n}"
        pull_state(make_store(bucket), reader)
        pull_parts(make_store(bucket), reader, [SID])
        promised = {m.stem for m in (reader / SID / "_parts").glob("*.json")}
        held = {p.stem for p in (reader / SID / "parcel").glob("*.parquet")}
        assert promised <= held, f"after {n} uploads"
        if whole:
            assert promised == {"00000", "00001"} and n > 5
            return
    raise AssertionError("the push never finished")


# --- a finished marker that does not mean what it says -----------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="build() skips a finished part number without comparing "
    "the partition its marker names with the plan's",
)
def test_a_marker_for_another_day_does_not_finish_this_one(
    machine: Callable[..., Path],
) -> None:
    """Part numbers are places in the plan. Computer B planned the source a day later (newest
    first, as Harris County's justice courts plan), then fetched A's markers: B's own new day
    takes the number of a part A finished, and is never read. (pull-state keeps B's plan.)"""

    class DayLater(Tiny):
        def partitions(self) -> Iterator[dict[str, str]]:
            yield {"ids": "9"}
            yield from Planned().partitions()

    a = machine("a", Planned)
    build(a)
    (a / SID / "_counts.json").unlink()  # as if still being built
    bucket = FakeBucket()
    push(make_store(bucket), a)
    b = machine("b", DayLater)
    (b / SID).mkdir(parents=True)
    (b / SID / "_plan.json").write_text(json.dumps(list(DayLater().partitions())))
    pull_state(make_store(bucket), b)
    pull_parts(make_store(bucket), b, [SID])
    try:
        build(b)
    except Exception:
        return  # refusing to go on is right too
    assert sorted(parcels(b)) == ["1", "2", "3", "9"]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="replan() renumbers the markers of finished parts whose "
    "Parquet is only in storage, under the old numbers",
)
def test_replan_on_a_computer_without_the_parts_loses_none(machine: Callable[..., Path]) -> None:
    """A new part is stored over a finished one's file, and the finished one's records are gone."""
    down = {"1", "3"}

    class Down(RuntimeError):
        pass

    class Counties(Tiny):
        skip_errors = (Down,)

        def partitions(self) -> Iterator[dict[str, str]]:
            yield from ({"county_fips": c, "ids": c} for c in "1234")

        def split_partition(self, params: dict[str, str]) -> list[dict[str, str]]:
            return [{**params, "oid_min": "0"}]

        def fetch(self, request: FetchRequest) -> Fetched:
            if request.params["ids"] in down:
                raise Down
            return super().fetch(request)

    bucket = FakeBucket()
    a = machine("a", Counties)
    with pytest.raises(lake.PartitionsLeft):
        build(a)
    push(make_store(bucket), a)
    down.clear()
    b = machine("b", Counties)
    pull_state(make_store(bucket), b)
    try:
        lake.replan(SID)
    except Exception:
        return  # refusing without the parts is right too
    build(b)
    push(make_store(bucket), b)
    reader = b.parent / "reader"
    pull_state(make_store(bucket), reader)
    pull_parts(make_store(bucket), reader, [SID])
    assert sorted(parcels(reader)) == ["1", "2", "3", "4"]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="_build_single_store() deletes the last good Parquet "
    "before the new build has passed its checks",
)
def test_a_failed_rebuild_keeps_the_last_good_build(
    machine: Callable[..., Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hillsborough, Hernando and the Harris clerk and district sources are rebuilt whole."""

    class Whole(Planned):
        single_store: ClassVar[bool] = True

    def refuse(*args: Any) -> None:
        raise lake.QualityError("a fact without its source record")

    where = machine("a", Whole)
    build(where)
    monkeypatch.setattr(lake, "check_part", refuse)
    with pytest.raises(lake.QualityError):
        build(where)
    finished = (where / SID / "_counts.json").exists()
    assert parcels(where) == ["1", "2", "3"] or not finished


# --- records that stay, repeat or never arrive -------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="export_part() passes over a table that is now empty "
    "before it deletes that table's old file",
)
def test_replaying_a_part_removes_the_rows_it_no_longer_makes(
    machine: Callable[..., Path],
) -> None:
    """`lake replay` after a fix that drops wrong rows leaves them all in place."""
    fixed = {"now": False}

    class Fixed(Planned):
        def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
            for r in super().normalize(fetched):
                if not (fixed["now"] and r.table == "parcel"):
                    yield r

    where = machine("a", Fixed)
    build(where)
    fixed["now"] = True
    assert "parcel" not in lake.replay(SID, raw_dir=where.parent / "raw")
    assert parcels(where) == []


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="drop_known() compares a poll with every earlier part, "
    "not with the latest version of the record",
)
def test_a_polled_value_that_changes_back_is_kept(machine: Callable[..., Path]) -> None:
    """A sale goes active, postponed, active: the third poll is dropped as already known, so the
    newest row on file still says postponed. (test_loader covers this for a single store.)"""

    class Polled(Tiny):
        append_polls: ClassVar[bool] = True

        def partitions(self) -> Iterator[dict[str, str]]:
            yield from ({"poll": str(n)} for n in range(3))

        def fetch(self, request: FetchRequest) -> Fetched:
            n = int(request.params["poll"])
            got = super().fetch(request)
            status = ("active", "postponed", "active")[n]
            when = got.retrieved_at + timedelta(days=n)
            return dataclasses.replace(got, content=json.dumps(status).encode(), retrieved_at=when)

        def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
            ctx = RecordContext(fetched, "99001", "1", "row", {"id": "1"})
            yield ctx.source_record()
            yield ctx.fact("parcel", parcel_uid="99001-1", parid_raw=json.loads(fetched.content))

    where = machine("a", Polled)
    build(where)
    assert parcels(where)[-1] == "active"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="nothing compares the parts of a source with each other: "
    "each has its own scratch database and its own checks",
)
def test_a_record_in_two_parts_is_removed_or_reported(machine: Callable[..., Path]) -> None:
    """One document read in two partitions is stored twice, both rows current."""

    class Overlapping(Tiny):
        def partitions(self) -> Iterator[dict[str, str]]:
            yield {"ids": "1"}
            yield {"ids": "1,2"}

    where = machine("a", Overlapping)
    try:
        build(where)
    except Exception:
        return
    reported = any((where / SID).glob("_quality/*"))
    assert reported or parcels(where) == ["1", "2"]


# --- what an adapter makes of a bad answer -----------------------------------------------------

NOW = datetime(2027, 1, 1, 3, tzinfo=UTC)
DOWN_PAGES = (
    b"<html><head><title>Site maintenance</title></head><body><h1>We are down for scheduled "
    b"maintenance</h1><p>Please try again later.</p></body></html>",
    b"",
)


class DownSite:
    """A client whose site answers every request with one page and status 200."""

    min_interval_s = 0.0

    def __init__(self, page: bytes) -> None:
        self.page = page
        self.asked = 0

    def now(self) -> datetime:
        return NOW

    def sleep(self, seconds: float) -> None:
        pass

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)

        def answer(*args: Any, **kw: Any) -> Response:
            self.asked += 1
            if self.asked > 400:
                raise RuntimeError("still asking after 400 requests")
            return Response("https://down.test/", 200, self.page, "text/html", NOW)

        return answer


# Sources that store such a page as a period with no records, and never ask for it again. Take a
# name off when its adapter refuses a page that is not an answer; do not add one.
DOWN_READ_AS_EMPTY = {
    "tx.harris.clerk.rp", "tx.harris.jp.civil_judgments", "tx.harris.jp.judgments",
    "ut.utah.recorder_index",
}  # fmt: skip


def test_a_site_that_is_down_is_not_a_day_without_records() -> None:
    """Every source that is read day by day (or window by window) from its site."""
    asked, silent = 0, set()
    for cls in REGISTRY:
        make: Any = cls
        for page in DOWN_PAGES:
            site = DownSite(page)
            try:
                adapter = make(client=site)
                parts = list(adapter.partitions())
            except Exception:
                break  # takes no client, has no plan, or refuses the page while planning
            if len(parts) < 2 or not {"day", "from"} & set(parts[0]) or site.asked:
                break
            asked += page == DOWN_PAGES[0]
            # An error is the right answer: the period stays unfinished and is asked again.
            with contextlib.suppress(Exception):
                got = adapter.fetch(FetchRequest(parts[len(parts) // 2]))
                rows = list(adapter.normalize(got))
                if not any(r.table == "data_issue" for r in rows):
                    silent.add(cls.source_id)
    assert silent == DOWN_READ_AS_EMPTY
    assert asked > 300, "the sweep no longer reaches the sources it was written for"


# Platforms whose "total" is their own count of what they read: search_rows_missing can never
# fire for them, so a day cut short looks whole. Some sites show no count to compare with. Take a
# name off when the site's own number is read; before adding one, look for that number.
OWN_COUNT = {
    "bis_davidson", "burlington_press", "clatsop_records", "cogov_index", "computer_arts",
    "dutchess_clerk", "edoctec_webforms", "missoula_research", "mtcounty_webx",
}  # fmt: skip


def test_a_new_platform_compares_with_the_sites_count_not_its_own() -> None:
    own = set()
    for path in sorted(ADAPTERS.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "DaySearch":
                given = {k.arg: ast.unparse(k.value) for k in node.keywords}
                if given["total"] == given["read"] and not given["total"].isdigit():
                    own.add(path.stem)
    assert own == OWN_COUNT


def recorded(cls: type[Adapter]) -> Iterator[dict[str, Any]]:
    """The JSON bodies of an adapter's recorded fixtures."""
    for path in sorted((FIXTURES / cls.source_id).glob("*")):
        # The prefix lets Windows open a path longer than 260 characters.
        name = str(path)
        text = Path("\\\\?\\" + name if name[1:2] == ":" else name).read_bytes()
        if text[:1] == b"{":
            yield json.loads(text)


def day_index_days() -> Iterator[tuple[type[DayIndexAdapter], dict[str, Any]]]:
    """Each day-index county with one document of the day its fixture asked for."""
    for cls in REGISTRY:
        if not issubclass(cls, DayIndexAdapter):
            continue
        for body in recorded(cls):
            if day_of(body) is None:
                continue
            docs = [
                d
                for d in body.get("docs", ())
                if us_date(str(d.get("filed") or "")) == day_of(body)
            ]
            if docs:
                yield cls, {**body, "docs": docs[:1]}
                break


def day_of(body: Mapping[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(body.get("day")))
    except ValueError:
        return None


def loaded(cls: type[DayIndexAdapter], body: Mapping[str, Any]) -> tuple[int, set[str]]:
    """(instruments, issue codes) a day's body turns into."""
    got = Fetched(cls.source_id, "mem://day", NOW, 200, json.dumps(body).encode(), "json")
    rows = list(cls().normalize(got))
    return (sum(r.table == "instrument" for r in rows),
            {r.row["issue_code"] for r in rows if r.table == "data_issue"})  # fmt: skip


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="DayIndexAdapter never compares a document's date with the "
    "day it asked for (the Tyler adapters do: recorded_date_mismatch)",
)
def test_a_document_of_another_day_is_reported() -> None:
    """How Chester PA filled its days with the first day's documents."""
    silent, checked = [], 0
    for cls, body in day_index_days():
        checked += 1
        _, before = loaded(cls, body)
        moved = {**body, "docs": [{**body["docs"][0], "filed": "03/03/2015"}]}
        if loaded(cls, moved)[1] <= before:
            silent.append(cls.source_id)
    assert checked > 35
    assert silent == []


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="DayIndexAdapter.normalize() drops the second document of a number without a data_issue",
)
def test_a_dropped_document_of_the_same_number_is_reported() -> None:
    """Westchester NY's fault, for the platforms whose numbers nobody has shown to be unique: if
    a lien and its release do share one, the day must keep both or say that one was dropped."""
    silent, checked = [], 0
    for cls, body in day_index_days():
        checked += 1
        doc = body["docs"][0]
        one, before = loaded(cls, body)
        two, after = loaded(cls, {**body, "docs": [doc, {**doc, "code": "TESTCODE"}]})
        if two == one and after <= before:
            silent.append(cls.source_id)
    assert checked > 35
    assert silent == []


# Counties whose site answers one day with another day's documents too, unreported. Falls: the
# search runs from the day to the next day, which that site includes, so each day also stores
# the next day's documents and they are on file twice. Take it off when the adapter keeps to
# the day it asked for; do not add one.
ANSWERS_WITH_OTHER_DAYS = {"tx.falls.recorder_index"}


def test_a_recorded_day_holds_only_its_own_documents() -> None:
    """Our own samples of the live sites show whether the search asks for the right day."""
    other, checked = set(), 0
    for cls in REGISTRY:
        for body in recorded(cls) if cls.source_id.endswith(".recorder_index") else ():
            day = day_of(body)
            if day is None:
                continue
            got = Fetched(cls.source_id, "mem://day", NOW, 200, json.dumps(body).encode(), "json")
            rows = list(cls().normalize(got))
            dates = {r.row["recorded_on"] for r in rows if r.table == "instrument"}
            issues = {r.row["issue_code"] for r in rows if r.table == "data_issue"}
            checked += bool(dates)
            if dates - {day} and "recorded_date_mismatch" not in issues:
                other.add(cls.source_id)
    assert checked > 60, "the samples are no longer read"
    assert other == ANSWERS_WITH_OTHER_DAYS
