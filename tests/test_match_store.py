"""The packed copy of what the matcher reads (equity.match_store): against a storage and a bucket
that live in memory. No network, no real person."""

from __future__ import annotations

import ast
import hashlib
import importlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import match_store as ms
from equity.lake_sync import BUNDLE
from equity.matching import bankruptcy, claim_events, resolve
from tests.match_runs import world

SRC = Path(ms.__file__).parent
URL = "https://storage.test/storage/v1"


class Storage:
    """Supabase storage's list and download calls, over a folder of files."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.gets: list[tuple[str, str | None]] = []
        self.methods: set[str] = set()
        self.break_next: list[Any] = []  # an exception to raise, or a reply, before serving again
        self.ranges = True

    def reply(self, method: str, url: str, data: bytes | None, headers: dict[str, str]) -> ms.Reply:
        self.methods.add(method + url.removeprefix(URL).split("/lake")[0])
        if self.break_next:
            thing = self.break_next.pop(0)
            if isinstance(thing, BaseException):
                raise thing
            return thing  # type: ignore[no-any-return]
        if method == "POST":
            q = json.loads(data or b"")
            at = self.folder / q["prefix"]
            rows: list[dict[str, Any]] = [
                {"name": p.name, "metadata": None if p.is_dir() else
                 {"size": p.stat().st_size, "eTag": f'"{_md5(p.read_bytes())}"'}}
                for p in sorted(at.glob("*"))
            ]  # fmt: skip
            return 200, "", json.dumps(rows[q["offset"] : q["offset"] + q["limit"]]).encode()
        key = url.removeprefix(f"{URL}/object/lake/")
        self.gets.append((key, headers.get("Range")))
        body = (self.folder / key).read_bytes()
        if (span := headers.get("Range")) and self.ranges:
            start, end = re.fullmatch(r"bytes=(\d+)-(\d+)", span).groups()  # type: ignore[union-attr]
            return 206, _md5(body), body[int(start) : int(end) + 1]
        return 200, _md5(body), body


class Bucket:
    def __init__(self) -> None:
        self.held: dict[str, bytes] = {}
        self.lose = ""  # a key whose bytes arrive broken

    def upload(self, key: str, data: bytes | Path) -> None:
        body = data.read_bytes() if isinstance(data, Path) else data
        self.held[key] = body[:-1] if key == self.lose else body

    def download(self, key: str) -> bytes:
        return self.held[key]

    def list_all(self, prefix: str) -> dict[str, tuple[int, str]]:
        return {k: (len(v), _md5(v)) for k, v in self.held.items() if k.startswith(prefix)}

    def save(self, folder: Path) -> None:
        """The copied lake as files, as a match would download it."""
        for key, body in self.held.items():
            if key.startswith(ms.LAKE):
                at = folder / key.removeprefix(ms.LAKE)
                at.parent.mkdir(parents=True, exist_ok=True)
                at.write_bytes(body)


def _md5(body: bytes) -> str:
    return hashlib.md5(body, usedforsecurity=False).hexdigest()


def _parquet(path: Path, sql: str, options: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.execute(f"COPY ({sql}) TO '{path}' (FORMAT PARQUET{options})")


def _state(lake: Path, source: str, counts: dict[str, int]) -> None:
    (lake / source).mkdir(parents=True, exist_ok=True)
    (lake / source / BUNDLE).write_text(json.dumps({"_counts.json": json.dumps(counts)}))


PARTIES = (
    "SELECT 'p' || i AS party_id, 'TESTOWNER ' || i AS raw_name, 'person' AS party_kind, "
    "NULL::VARCHAR AS org_name_norm, 'a' || i AS address_id, 'xx.test' AS source_id, "
    "sha256(i::VARCHAR) AS content_sha256, 'https://x.test/' || i AS source_uri "
    "FROM range({0}, {1}) t(i)"
)


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    """Two sources: one of small files, one with a big file."""
    folder = tmp_path / "stored"
    for n in range(3):
        _parquet(folder / f"xx.small/party/0000{n}.parquet", PARTIES.format(n * 10, n * 10 + 10))
    _state(folder, "xx.small", {"party": 30})
    _parquet(
        folder / "xx.big/party/00000.parquet", PARTIES.format(0, 40_000), ", ROW_GROUP_SIZE 10000"
    )
    _parquet(folder / "xx.big/_national/x.parquet", "SELECT 1 AS x")
    _state(folder, "xx.big", {"party": 40_001})
    return folder


Make = Callable[..., tuple[ms.Copier, Storage, Bucket]]


@pytest.fixture
def make(lake: Path, tmp_path: Path) -> Make:
    def build(cap: int = 10**9, bucket: Bucket | None = None) -> tuple[ms.Copier, Storage, Bucket]:
        meter, store = ms.Meter(cap), Storage(lake)

        def wire(method: str, url: str, data: bytes | None, headers: dict[str, str]) -> ms.Reply:
            reply = store.reply(method, url, data, headers)
            meter.received(len(reply[2]))
            return reply

        bucket = bucket or Bucket()
        source = ms.Lake(meter, wire, base_url=URL, sleep=lambda _s: None)
        return ms.Copier(source, bucket, tmp_path / "work", lambda _m: None), store, bucket

    return build


BOTH = ["xx.big", "xx.small"]


def _rows(bucket: Bucket, key: str, tmp_path: Path) -> list[tuple[Any, ...]]:
    at = tmp_path / "one.parquet"
    at.write_bytes(bucket.held[key])
    return duckdb.execute(f"SELECT * FROM '{at}' ORDER BY party_id").fetchall()


def test_small_files_become_one_with_every_row_and_only_the_columns_matching_reads(
    make: Make, tmp_path: Path
) -> None:
    copier, _, bucket = make()
    assert copier.run(BOTH) == {}
    rows = _rows(bucket, "lake/xx.small/party/pack-00000.parquet", tmp_path)
    assert len(rows) == 30
    assert sorted(r[1] for r in rows) == sorted(f"TESTOWNER {i}" for i in range(30))
    m = json.loads(bucket.held["manifest/xx.small.json"])["tables"]["party"]
    assert (m["files"], m["packs"], m["rows_source"], m["rows"]) == (3, 1, 30, 30)
    assert m["left_out"] == ["content_sha256", "source_uri"]
    assert json.loads(bucket.held["lake/xx.small/_counts.json"]) == {"party": 30}


@pytest.mark.parametrize("ranges", [True, False])
def test_of_a_big_file_only_the_copied_columns_are_downloaded(
    make: Make, lake: Path, tmp_path: Path, ranges: bool
) -> None:
    copier, store, bucket = make()
    store.ranges = ranges  # a storage that ignores ranges still gives a right copy
    assert copier.run(["xx.big"]) == {}
    rows = _rows(bucket, "lake/xx.big/party/pack-00000.parquet", tmp_path)
    assert len(rows) == 40_000
    assert {r[1] for r in rows} == {f"TESTOWNER {i}" for i in range(40_000)}
    stored = (lake / "xx.big/party/00000.parquet").stat().st_size
    if ranges:
        assert copier.lake.meter.spent < stored / 2  # sha256 is most of the file


def test_nothing_is_written_to_the_lake(make: Make) -> None:
    copier, store, _ = make()
    copier.run(BOTH)
    assert store.methods == {"GET/object", "POST/object/list"}


def test_a_second_run_downloads_no_file_again_and_a_changed_source_is_copied_again(
    make: Make, lake: Path
) -> None:
    copier, _, bucket = make()
    copier.run(BOTH)
    again, store, _ = make(bucket=bucket)
    assert again.run(BOTH) == {}
    assert store.gets == []
    _parquet(lake / "xx.small/party/00003.parquet", PARTIES.format(30, 35))
    more, store, _ = make(bucket=bucket)
    assert more.run(BOTH) == {}
    assert {k.split("/")[0] for k, _ in store.gets} == {"xx.small"}
    assert json.loads(bucket.held["manifest/xx.small.json"])["tables"]["party"]["rows"] == 35


def test_a_stopped_source_does_not_read_its_finished_big_tables_again(
    make: Make, lake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ms, "NOTE_FILES", 3)
    _parquet(lake / "xx.small/title_vesting/00000.parquet", "SELECT 'x' AS parcel_uid")
    copier, _, bucket = make()
    whole = ms.Copier._table

    def stops(self: ms.Copier, source: str, table: str, *rest: Any) -> dict[str, Any]:
        if table == "title_vesting":
            raise RuntimeError("stopped here")
        return whole(self, source, table, *rest)

    with monkeypatch.context() as mp:
        mp.setattr(ms.Copier, "_table", stops)
        assert "stopped here" in copier.run(["xx.small"])["xx.small"]
    again, store, _ = make(bucket=bucket)
    assert again.run(["xx.small"]) == {}
    assert [k for k, _ in store.gets if "/party/" in k] == []
    found = ms.check(bucket, ["xx.small"])
    assert found["rows"] == {"party": {"source": 30, "copy": 30},
                             "title_vesting": {"source": 1, "copy": 1}}  # fmt: skip
    assert found["broken"] == []
    # the same note is not trusted once the table's stored files have changed
    _parquet(lake / "xx.small/party/00003.parquet", PARTIES.format(30, 35))
    more, store, _ = make(bucket=bucket)
    assert more.run(["xx.small"]) == {}
    assert ms.check(bucket, ["xx.small"])["rows"]["party"]["copy"] == 35


def test_another_list_of_columns_copies_the_source_again(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    copier, _, bucket = make()
    copier.run(["xx.small"])
    monkeypatch.setitem(ms.COLUMNS, "party", (*ms.COLUMNS["party"], "source_uri"))
    again, store, _ = make(bucket=bucket)
    again.run(["xx.small"])
    assert store.gets
    assert json.loads(bucket.held["manifest/xx.small.json"])["tables"]["party"]["left_out"] == [
        "content_sha256"]  # fmt: skip


def test_a_closed_case_source_reads_again_only_the_tables_that_lack_a_column(
    make: Make, lake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _parquet(lake / "xx.small/case_party/0.parquet", "SELECT 'c' AS case_uid, 'xx' AS source_id")
    _parquet(lake / "xx.small/data_issue/0.parquet", "SELECT 'i' AS row_id, '{}' AS detail")
    copier, _, bucket = make()
    copier.run(BOTH)
    before = json.loads(bucket.held["manifest/xx.small.json"])
    assert set(before["tables"]) == {"party", "case_party"}
    monkeypatch.setattr(ms, "_closed_case_sources", lambda: frozenset({"xx.small"}))
    again, store, _ = make(bucket=bucket)
    assert again.run(BOTH) == {}
    got = {k.rsplit("/", 1)[0] for k, _ in store.gets if k.endswith(".parquet")}
    assert got == {"xx.small/case_party", "xx.small/data_issue"}
    found = ms.check(bucket, BOTH)
    assert (found["broken"], found["stale"]) == ([], [])
    assert found["rows"]["party"]["copy"] == 40_030
    now = json.loads(bucket.held["manifest/xx.small.json"])
    assert now["tables"]["case_party"]["left_out"] == []
    assert now["tables"]["party"] == before["tables"]["party"]
    third, store, _ = make(bucket=bucket)
    third.run(BOTH)
    assert store.gets == []


def test_the_cap_stops_the_copy_before_it_is_passed_and_a_later_run_finishes(
    make: Make, lake: Path
) -> None:
    small = sum(p.stat().st_size for p in (lake / "xx.small").rglob("*.parquet"))
    cap = 1_000_000 + small + 20_000  # a listing reserves 1 MB
    # the columns copied from this file are more than the cap by themselves, so the copy cannot
    # finish however its threads are timed
    _parquet(
        lake / "xx.big/party/00000.parquet", PARTIES.format(0, 120_000), ", ROW_GROUP_SIZE 10000"
    )
    _state(lake, "xx.big", {"party": 120_001})
    copier, _, bucket = make(cap=cap)
    with pytest.raises(ms.OverCapError):
        copier.run(["xx.small", "xx.big"])
    assert copier.lake.meter.spent <= cap
    assert json.loads(bucket.held[ms.SPENT])["bytes"] == copier.lake.meter.spent
    assert "manifest/xx.big.json" not in bucket.held  # not finished, and says so
    assert ms.check(bucket, ["xx.big"])["missing"] == ["xx.big"]
    later, _, _ = make(bucket=bucket)
    assert later.run(["xx.small", "xx.big"]) == {}
    assert later.lake.meter.spent > cap
    assert ms.check(bucket, BOTH)["missing"] == []


def test_requests_in_flight_cannot_pass_the_cap_together() -> None:
    meter = ms.Meter(100)
    meter.reserve(60)
    with pytest.raises(ms.OverCapError):
        meter.reserve(60)
    meter.received(50)
    meter.release(60)
    meter.reserve(50)
    with pytest.raises(ms.OverCapError):
        meter.reserve(1)


def test_a_server_error_or_a_cut_connection_is_tried_again_and_a_refusal_is_not(make: Make) -> None:
    copier, store, _ = make()
    store.break_next = [(500, "", b"oops"), ConnectionResetError(), (429, "", b"")]
    assert copier.run(["xx.small"]) == {}
    assert copier.lake.meter.spent > 0
    assert copier.lake.meter._reserved == 0
    refused, store, _ = make()
    store.break_next = [(403, "", b"no")]
    assert "403" in refused.run(["xx.small"])["xx.small"]


def test_a_file_changed_since_the_listing_is_not_mixed_in(make: Make, lake: Path) -> None:
    copier, _, bucket = make()
    _, tables = copier.listed("xx.small")
    _parquet(lake / "xx.small/party/00001.parquet", PARTIES.format(500, 510))
    with pytest.raises(ms.ChangedError):
        copier._table("xx.small", "party", tables["party"], copier.work / "t", {})
    assert not any(k.startswith("lake/") for k in bucket.held)


def test_bytes_the_bucket_lost_fail_the_source_and_no_manifest_is_written(make: Make) -> None:
    copier, _, bucket = make()
    bucket.lose = "lake/xx.small/party/pack-00000.parquet"
    failed = copier.run(BOTH)
    assert list(failed) == ["xx.small"]
    assert "manifest/xx.small.json" not in bucket.held
    assert "manifest/xx.big.json" in bucket.held


def test_a_pack_short_of_rows_or_values_is_refused(tmp_path: Path) -> None:
    a = tmp_path / "a.parquet"
    _parquet(a, PARTIES.format(0, 10))
    real, connect = duckdb.DuckDBPyConnection.execute, duckdb.connect
    assert ms.pack([a], "party", tmp_path / "ok.parquet", "xx.any").rows == 10

    class Short:
        """A connection that writes one row too few."""

        def __init__(self) -> None:
            self.con = connect()

        def __enter__(self) -> Short:
            return self

        def __exit__(self, *_: object) -> None:
            self.con.close()

        def execute(self, sql: str, *args: Any) -> Any:
            return real(self.con, sql.replace(") TO ", " LIMIT 9) TO "), *args)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ms.duckdb, "connect", Short)
        with pytest.raises(RuntimeError, match="10 rows stored, 10 read, 9 packed"):
            ms.pack([a], "party", tmp_path / "short.parquet", "xx.any")


def test_private_numbers_are_cut_from_names_and_text(tmp_path: Path) -> None:
    names = tmp_path / "n.parquet"
    _parquet(names, """SELECT * FROM (VALUES
        ('1', 'TESTOWNER ONE 000-00-0000', NULL), ('2', 'TESTOWNER TWO DOB 1/2/1900', NULL),
        ('3', '000-00-0000', NULL), ('4', 'TESTCO SSN 000-00-0000', 'TESTCO SSN 000 00 0000'),
        ('5', 'O''TESTOWNER FIVE', NULL), ('6', NULL, NULL))
        t(party_id, raw_name, org_name_norm)""")  # fmt: skip
    done = ms.pack([names], "party", tmp_path / "n2.parquet", "xx.any")
    got = dict(duckdb.execute(f"SELECT party_id, raw_name FROM '{tmp_path}/n2.parquet'").fetchall())
    assert got == {"1": "TESTOWNER ONE", "2": "TESTOWNER TWO", "3": "-", "4": "TESTCO",
                   "5": "O'TESTOWNER FIVE", "6": None}  # fmt: skip
    norm = duckdb.execute(f"SELECT org_name_norm FROM '{tmp_path}/n2.parquet' WHERE party_id = '4'")
    assert "000" not in norm.fetchall()[0][0]
    assert done.cleaned >= 4
    lines = tmp_path / "d.parquet"
    _parquet(lines, "SELECT 'c' AS case_uid, 'Debtor born January 2, 1900, files' AS text, "
             "'000-00-0000' AS source_id")  # fmt: skip
    ms.pack([lines], "docket_entry", tmp_path / "d2.parquet", "xx.any")
    text, kept = duckdb.execute(f"SELECT text, source_id FROM '{tmp_path}/d2.parquet'").fetchall()[
        0
    ]
    assert "1900" not in text
    assert kept == "000-00-0000"  # a key column is never text


def test_files_whose_columns_differ_pack_together(tmp_path: Path) -> None:
    _parquet(tmp_path / "a.parquet", "SELECT 'p' AS parcel_uid, 1 AS tax_year")
    _parquet(tmp_path / "b.parquet", "SELECT 'q' AS parcel_uid, 2 AS tax_year, true AS homestead")
    done = ms.pack([tmp_path / "a.parquet", tmp_path / "b.parquet"], "parcel_assessment",
                   tmp_path / "c.parquet", "xx.any")  # fmt: skip
    assert done.rows == 2
    assert duckdb.execute(f"SELECT * FROM '{tmp_path}/c.parquet' ORDER BY 1").fetchall() == [
        ("p", 1, None), ("q", 2, True)]  # fmt: skip


def test_check_reports_rows_and_what_is_wrong(make: Make) -> None:
    copier, _, bucket = make()
    copier.run(BOTH)
    found = ms.check(bucket, [*BOTH, "xx.never"])
    assert found["missing"] == ["xx.never"]
    assert found["rows"] == {"party": {"source": 40_030, "copy": 40_030}}
    assert found["counts_differ"] == {"xx.big/party": {"_counts.json": 40_001, "files": 40_000}}
    assert found["broken"] == []
    bucket.held["lake/xx.big/party/pack-00000.parquet"] += b"x"
    bucket.held["lake/xx.big/party/pack-00007.parquet"] = b"old"
    found = ms.check(bucket, BOTH)
    assert found["broken"] == ["xx.big"]
    assert found["stale"] == ["lake/xx.big/party/pack-00007.parquet"]
    assert ms.check(bucket, ["xx.big"])["stale"] == found["stale"]
    assert ms.check(bucket, ["xx.small"])["stale"] == []  # nor is a good list this did not read


def test_size_adds_up_the_listing_and_downloads_nothing(make: Make, lake: Path) -> None:
    copier, store, _ = make()
    found = ms.size(copier.lake, BOTH)
    want = sum(p.stat().st_size for p in lake.glob("*/party/*.parquet"))
    assert (found["files"], found["bytes"], found["stored"]) == (4, want, 2)
    assert store.gets == []


def test_batches_hold_the_limits_and_every_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ms, "BATCH_FILES", 3)
    monkeypatch.setattr(ms, "BATCH_BYTES", 100)
    files = {f"{i:02d}": (n, "") for i, n in enumerate([10, 10, 10, 10, 95, 300, 1])}
    got = ms._batches(files)
    assert got == [["00", "01", "02"], ["03"], ["04"], ["05"], ["06"]]


def _asked() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Every column the code of a match run asks a lake table for: each
    _view(con, name, lake, sources, "table", COLS) in equity/matching, and bankruptcy's own.
    Second, those asked only of `closed`, claim_events' name for the closed-case sources."""
    asked: dict[str, set[str]] = {t: set(c) for t, c in resolve.COLUMNS.items()}
    for table, cols in bankruptcy.COLS.items():
        asked[table] |= set(cols)
    of_closed: dict[str, set[str]] = {}
    calls = 0
    for path in sorted((SRC / "matching").glob("*.py")):
        module = importlib.import_module(f"equity.matching.{path.stem}")
        for node in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_view"):
                continue
            if len(node.args) < 6:
                continue
            table, cols = node.args[4], node.args[5]
            if not isinstance(table, ast.Constant):
                continue  # a national list read beside the lake (GEOCODER, PLANTS, QOZ)
            if isinstance(cols, ast.Name):
                named = set(getattr(module, cols.id))
            else:
                assert isinstance(cols, ast.Dict), ast.dump(node)
                named = {str(k.value) for k in cols.keys if isinstance(k, ast.Constant)}
                if None in cols.keys:  # {**COLUMNS[table], more}: those are in already
                    assert "'COLUMNS'" in ast.dump(cols), ast.dump(node)
            closed = path.stem == "claim_events" and getattr(node.args[3], "id", "") == "closed"
            into = of_closed if closed else asked
            into.setdefault(str(table.value), set()).update(named)
            calls += 1
    assert calls > 20  # the reading above still finds the calls
    return asked, of_closed


def test_every_column_the_matcher_reads_is_copied() -> None:
    asked, of_closed = _asked()
    assert "data_issue" in of_closed
    closed = "pa.york.civil_judgments"
    assert closed in claim_events.closed_case_sources()
    for table in resolve.TABLES_READ:
        assert table in ms.COLUMNS or table in of_closed, table
        for source, cols in (("xx.any", asked), (closed, asked), (closed, of_closed)):
            if table in cols:
                missing = cols[table] - set(ms.wanted(table, source))
                assert not missing, f"{table}: {sorted(missing)}"


def test_no_birth_date_or_ssn_column_is_copied() -> None:
    for table, cols in [*ms.COLUMNS.items(), *ms.CLOSED_CASE_COLUMNS.items()]:
        assert not [c for c in cols if re.search(r"ssn|birth|dob|social", c)], table


@pytest.mark.parametrize("run", ["OH", "PA", "NY", "TX-REAL", "FL"])
def test_a_match_on_the_copy_gives_the_same_result(run: str, tmp_path: Path) -> None:
    stored, copied = tmp_path / "stored", tmp_path / "copied"
    planted = world.plant(run, stored)
    sources = sorted(p.name for p in stored.iterdir())
    for source in sources:
        _state(stored, source, {})
    meter, store = ms.Meter(10**9), Storage(stored)
    bucket = Bucket()
    source = ms.Lake(meter, store.reply, base_url=URL)
    assert ms.Copier(source, bucket, tmp_path / "work", lambda _m: None).run(sources) == {}
    bucket.save(copied)
    world.run_match(run, stored, tmp_path / "a")
    world.run_match(run, copied, tmp_path / "b")
    assert world.outcomes(tmp_path / "a", planted) == world.outcomes(tmp_path / "b", planted)
    for name in ("matches", "debtor_summary"):
        one, two = (
            duckdb.execute(f"SELECT * FROM '{tmp_path / d / name}.parquet' ORDER BY ALL").fetchall()
            for d in "ab"
        )
        assert one == two
        assert one or name == "matches"


def test_run_sources_are_what_the_runs_read() -> None:
    got = ms.run_sources()
    assert set(resolve.state_sources("OH")) <= set(got)
    assert len(got) > 2_000
