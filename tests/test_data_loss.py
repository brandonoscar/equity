"""Ways a load can lose or repeat records while calling itself finished.

A finished part is never read again, so each of these is silent: nothing fails, and the records
are gone. Each test reproduces a fault that was in the code, or holds in place what kept one out.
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
from urllib.parse import urlencode

import duckdb
import pytest

import equity
from equity import lake, poll_index
from equity.adapters.base import Adapter, Fetched, FetchRequest, NormalizedRow
from equity.adapters.day_index import DayIndexAdapter, SearchRefused, merge_party_rows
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
    assert silent == set()
    assert asked > 300, "the sweep no longer reaches the sources it was written for"


# Platforms whose "total" is their own count of what they read: search_rows_missing can never
# fire for them, so a day cut short looks whole. Some sites show no count to compare with. Take a
# name off when the site's own number is read; before adding one, look for that number.
# clerktrack: the site prints its number of pages, no count; a missing page is refused.
# bristol_north: the site shows no count; its search refuses a missing, repeated or short page.
OWN_COUNT = {
    "bis_davidson", "bristol_north", "burlington_press", "clatsop_records", "clerktrack",
    "cogov_index", "computer_arts", "dutchess_clerk", "edoctec_webforms", "missoula_research",
    "mtcounty_webx",
    "volusia_or",  # no total over several pages; every page's own row numbers are checked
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
            # A search of several days holds the days up to its last one.
            last = date.fromisoformat(str(body.get("last") or day))
            if any(not day <= d <= last for d in dates) and "recorded_date_mismatch" not in issues:
                other.add(cls.source_id)
    assert checked > 60, "the samples are no longer read"
    assert other == set()


def test_a_day_without_records_is_still_accepted() -> None:
    """What these sites really answer when nothing was recorded (seen live on 2026-12-23, for
    Sunday 2026-12-06): refusing it would stop their loads for good."""
    header = b'"Case Number","JP Court ID","Case Type"\r\n'
    sunday = {
        "ut.utah.recorder_index": ({"day": "2026-12-06"}, b"<html><body><h1>Document Recordings "
                                   b"for: 12/06/2026</h1><table></table></body></html>"),
        "tx.harris.clerk.rp": ({"day": "2026-12-06", "type": "A/J"},
                               b"<html><span>No records found.</span></html>"),
        "tx.harris.jp.judgments": ({"from": "2026-12-06", "to": "2026-12-06"}, header),
        "tx.harris.jp.civil_judgments": ({"from": "2026-12-06", "to": "2026-12-06"}, header),
    }  # fmt: skip
    found = {cls.source_id: cls for cls in REGISTRY if cls.source_id in sunday}
    assert set(found) == set(sunday)
    for sid, (params, page) in sunday.items():
        make: Any = found[sid]
        adapter = make(client=DownSite(page))
        assert list(adapter.normalize(adapter.fetch(FetchRequest(params)))) == [], sid


def test_the_next_days_documents_are_left_to_the_next_day() -> None:
    """Falls County's search includes its end date: each document loads on its own day only."""
    cls, body = next(d for d in day_index_days() if d[0].source_id == "tx.falls.recorder_index")
    doc = body["docs"][0]
    both = {**body, "docs": [doc, {**doc, "number": "TEST-2", "filed": "06/03/2025"}]}
    assert body["day"] == "2025-06-02"
    assert loaded(cls, both) == loaded(cls, body)
    assert loaded(cls, {**both, "day": "2025-06-03", "docs": both["docs"][1:]})[0] == 1


def test_party_rows_that_disagree_on_a_numbers_type_are_reported() -> None:
    """One row per party: a second document's rows used to melt into the first one's."""
    row = {"number": "1", "filed": "06/02/2025", "code": "LIEN", "side": "grantor", "names": ["A"]}
    same, other = merge_party_rows([row, row]), merge_party_rows([row, {**row, "code": "RELEASE"}])
    assert "conflicts" not in same[0]
    assert other[0]["conflicts"] == [{"code": "RELEASE", "filed": "06/02/2025"}]
    cls, body = next(day_index_days())
    doc = {**body["docs"][0], "conflicts": other[0]["conflicts"]}
    assert "number_repeated" in loaded(cls, {**body, "docs": [doc]})[1]


def test_a_stored_file_is_read_even_when_its_marker_counts_no_rows(
    machine: Callable[..., Path],
) -> None:
    """Stored markers can be of an older build than the files: skipping by them hid 4.7 million
    current addresses. The price: a part made again with no rows still brings its old file."""
    where = machine("a", Planned)
    build(where)
    marker = where / SID / "_parts" / "00001.json"
    made = json.loads(marker.read_text())
    del made["counts"]["parcel"]
    marker.write_text(json.dumps(made))
    bucket = FakeBucket()
    push(make_store(bucket), where)
    for tables in (None, ["parcel"]):
        reader = where.parent / f"reader-{tables}"
        pull_parts(make_store(bucket), reader, [SID], tables)
        assert parcels(reader) == parcels(where) != ["1"]


def test_keys_of_old_polls_without_a_time_still_drop_what_is_known(
    machine: Callable[..., Path],
) -> None:
    """_known files stored before `seen` existed are used as they are, not made again (that
    downloads every old part): an unchanged row is dropped, and a timed version beats them."""
    statuses = ["active", "postponed"]

    class Polled(Tiny):
        append_polls: ClassVar[bool] = True

        def partitions(self) -> Iterator[dict[str, str]]:
            yield from ({"poll": str(n)} for n in range(len(statuses)))

        def fetch(self, request: FetchRequest) -> Fetched:
            n = int(request.params["poll"])
            got = super().fetch(request)
            when = got.retrieved_at + timedelta(days=n)
            text = json.dumps(statuses[n]).encode()
            return dataclasses.replace(got, content=text, retrieved_at=when)

        def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
            ctx = RecordContext(fetched, "99001", "1", "row", {"id": "1"})
            yield ctx.source_record()
            yield ctx.fact("parcel", parcel_uid="99001-1", parid_raw=json.loads(fetched.content))

    where = machine("a", Polled)
    build(where)
    src = where / SID
    poll_index.update(src)
    known = src / "_known" / "parcel.parquet"
    old = src / "old.parquet"
    duckdb.sql(f"SELECT * EXCLUDE (seen) FROM '{known.as_posix()}'").write_parquet(old.as_posix())
    old.replace(known)
    for f in src.glob("parcel/*.parquet"):
        f.unlink()  # as on a runner: only the keys are local

    def poll(status: str) -> list[str]:
        statuses.append(status)
        (src / "_plan.json").write_text(
            json.dumps([{"poll": str(n)} for n in range(len(statuses))])
        )
        build(where)
        poll_index.update(src)
        return parcels(where)

    assert poll("postponed") == []  # known, though not when
    assert poll("sold") == ["sold"]
    assert poll("active") == ["sold", "active"]  # an old version again, after a timed one
    assert poll("active") == ["sold", "active"]


def test_missoulas_empty_list_is_believed_only_while_the_site_answers_other_days() -> None:
    """The site says [] for a Sunday and for an outage; 30 working days were lost to the second."""
    make: Any = next(c for c in REGISTRY if c.source_id == "mt.missoula.recorder_index")
    document = {"DateFiled": "2026-12-01T00:00:00", "DocumentTitle": "1", "DocumentType": "DEED"}

    class Site(DownSite):
        up = True

        def get(self, url: str, params: Any = None, *args: Any, **kw: Any) -> Response:
            asked = f"{url}?{urlencode(params)}" if isinstance(params, dict) else url
            page = json.dumps([document] if self.up and "startdate=12012026" in asked else [])
            return Response(url, 200, page.encode(), "application/json", NOW)

    site = Site(b"")
    sunday = FetchRequest({"day": "2026-12-06"})
    assert json.loads(make(client=site).fetch(sunday).content)["docs"] == []
    site.up = False
    with pytest.raises(SearchRefused, match="so is a day that is not"):
        make(client=site).fetch(sunday)


def test_a_span_read_at_once_flags_only_the_days_outside_it() -> None:
    """Burlington NJ reads a month at a time and Northern Bristol MA years at a time: a document
    dated inside the span asked for is not misdated, and one outside it is reported."""
    spans = {
        "nj.burlington.recorder_index": {"day": "2024-05-01", "last": "2024-05-31"},
        "ma.bristol_north.recorder_liens": {"day": "2024-05-01 to 2024-05-31, EXECUTION"},
    }
    classes = {cls.source_id: cls for cls in REGISTRY}
    for source_id, label in spans.items():
        for filed, flagged in (("05/20/2024", False), ("06/02/2024", True)):
            doc = {"number": "1", "key": "1", "code": "TESTCODE", "filed": filed, "grantors": [],
                   "grantees": [], "legal": "", "refs": []}  # fmt: skip
            body = {**label, "total": 1, "unit": "rows", "read": 1, "cap": None, "pages": 1,
                    "partial": False, "docs": [doc]}  # fmt: skip
            got = Fetched(source_id, "mem://span", NOW, 200, json.dumps(body).encode(), "json")
            rows = classes[source_id]().normalize(got)
            issues = {r.row["issue_code"] for r in rows if r.table == "data_issue"}
            assert ("recorded_date_mismatch" in issues) is flagged, (source_id, filed)
