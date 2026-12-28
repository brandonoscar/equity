"""The read-only audit of stored files finds what is missing, misdated or outdated. Offline."""

from __future__ import annotations

import csv
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.lake_sync import push
from equity.quality import footers, stored

from .test_lake_sync import FakeBucket, make_store

NOW = datetime(2026, 12, 24, tzinfo=UTC)
SID = "zz.test.recorder_index"
COLUMNS = {"instrument": ["instrument_uid", "recorded_on", "legal_desc_raw"], "party": ["party_id"]}
DAYS = [date(2026, 11, 2) + timedelta(n) for n in range(5)]  # Monday to Friday


def write(path: Path, select: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"COPY ({select}) TO '{path}' (FORMAT PARQUET)")


def docs(days: list[tuple[date, int]]) -> str:
    return " UNION ALL ".join(
        f"SELECT '{d}-' || i AS instrument_uid, DATE '{d}' AS recorded_on, 'LOT' AS legal_desc_raw "
        f"FROM range({n}) t(i)" for d, n in days)  # fmt: skip


@pytest.fixture
def src(tmp_path: Path) -> Path:
    """A finished recorder load of five days, ten documents and ten parties a day."""
    src = tmp_path / "lake" / SID
    (src / "_parts").mkdir(parents=True)
    for i, day in enumerate(DAYS):
        write(src / "instrument" / f"{i:05d}.parquet", docs([(day, 10)]))
        write(src / "party" / f"{i:05d}.parquet", "SELECT i AS party_id FROM range(10) t(i)")
        mark(src, i, {"instrument": 10, "party": 10})
    (src / "_plan.json").write_text(json.dumps([{"day": d.isoformat()} for d in DAYS]))
    (src / "_counts.json").write_text('{"instrument": 50, "party": 50}')
    return src


def mark(src: Path, i: int, counts: dict[str, int], day: date | None = None) -> None:
    (src / "_parts" / f"{i:05d}.json").write_text(
        json.dumps({"params": {"day": (day or DAYS[i]).isoformat()}, "counts": counts})
    )


class Stored:
    def __init__(self, src: Path) -> None:
        self.bucket = FakeBucket()
        push(make_store(self.bucket), src.parent)

    def tail(self, key: str, n: int) -> bytes:
        if key not in self.bucket.objects:
            raise FileNotFoundError(key)
        return self.bucket.objects[key][-n:]

    def scan(self, **kw: Any) -> dict[str, Any]:
        before = dict(self.bucket.objects)
        found = stored.scan_source(SID, make_store(self.bucket), self.tail, COLUMNS, NOW, **kw)
        assert self.bucket.objects == before
        return found


def problems(found: dict[str, Any]) -> dict[tuple[str, str], int]:
    return {(f.problem, f.table): f.count for f in stored.findings(found)}


def test_a_sound_source_has_no_findings(src: Path) -> None:
    assert problems(Stored(src).scan()) == {}


def test_a_part_that_storage_lacks_is_counted_by_its_rows(src: Path) -> None:
    s = Stored(src)
    del s.bucket.objects[f"{SID}/instrument/00002.parquet"]
    del s.bucket.objects[f"{SID}/instrument/00004.parquet"]
    assert problems(s.scan()) == {("missing_parts", "instrument"): 20}


def test_documents_of_another_day_are_found_and_counted(src: Path) -> None:
    write(src / "instrument" / "00001.parquet", docs([(DAYS[1], 7), (DAYS[2], 3)]))
    s = Stored(src)
    found = s.scan()
    assert problems(found) == {("wrong_dates", "instrument"): 10}  # the whole part, until counted
    found["wrong_dates"] = stored.count_wrong_dates(found, make_store(s.bucket))
    assert found["wrong_dates"] == {"rows_wrong": 3, "rows_in_wrong_parts": 10,
                                    "days_off": [[1, 3]]}  # fmt: skip
    (f,) = stored.findings(found)
    assert (f.count, "+1 days off" in f.detail) == (3, True)


def test_a_sampled_source_is_read_whole_on_request(
    src: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(src / "instrument" / "00001.parquet", docs([(DAYS[2], 10)]))
    monkeypatch.setattr(stored, "DATED_SAMPLE", 3)  # parts 0, 2 and 4
    s = Stored(src)
    assert problems(s.scan()) == {}
    assert problems(s.scan(every_part=True)) == {("wrong_dates", "instrument"): 10}


def test_damage_in_the_files_themselves(src: Path) -> None:
    """An old layout, a cut file, a file of another build, one nothing reads, a typed year."""
    old = f"SELECT 1 AS instrument_uid, DATE '{DAYS[0]}' AS recorded_on FROM range(10)"
    write(src / "instrument" / "00000.parquet", old)
    write(src / "party" / "00001.parquet", "SELECT i AS party_id FROM range(14) t(i)")
    (src / "party" / "00002.parquet").write_bytes(b"PAR1 cut off here")
    write(src / "party" / "00009.parquet", "SELECT 1 AS party_id")
    write(src / "instrument" / "00003.parquet", docs([(date(202, 11, 5), 10)]))
    assert problems(Stored(src).scan()) == {
        ("missing_columns", "instrument"): 1, ("other_counts", "party"): 4,
        ("not_parquet", "party"): 1, ("extra_rows", "party"): 1,
        ("impossible_dates", "instrument"): 1, ("wrong_dates", "instrument"): 10}  # fmt: skip


def test_files_beside_the_marked_ones(src: Path) -> None:
    """A marker of no rows hides a file with rows (one without rows is no loss); a file without a
    marker is left over, unless the source is still loading."""
    mark(src, 0, {"instrument": 10})
    mark(src, 1, {"instrument": 10})
    write(src / "party" / "00001.parquet", "SELECT i AS party_id FROM range(0) t(i)")
    write(src / "party" / "00009.parquet", "SELECT 1 AS party_id")
    assert problems(Stored(src).scan()) == {
        ("hidden_rows", "party"): 10,
        ("extra_rows", "party"): 1,
    }
    (src / "_counts.json").unlink()
    assert problems(Stored(src).scan()) == {("hidden_rows", "party"): 10}


def test_a_source_built_whole_is_one_part_however_many_files(src: Path) -> None:
    """Its state counts the tables and lists no parts: the files are added up. A file a later rule
    wrote beside them (named, not numbered) is not left over from an older build."""
    s = Stored(src)
    counts = {"instrument": 50, "party": 48}
    s.bucket.objects[f"{SID}/_state.json"] = json.dumps(
        {"_counts.json": json.dumps(counts)}).encode()  # fmt: skip
    assert problems(s.scan()) == {("other_counts", "party"): 2}
    write(src / "party" / "deed_links.parquet", "SELECT 1 AS party_id")
    assert problems(Stored(src).scan()) == {}


def test_unfinished_plans_and_missing_state(src: Path) -> None:
    (src / "_parts" / "00004.json").unlink()
    s = Stored(src)
    assert problems(s.scan())[("unbuilt", "")] == 1
    del s.bucket.objects[f"{SID}/_counts.json"]
    (src / "_counts.json").unlink()
    assert ("unbuilt", "") not in problems(Stored(src).scan())  # still loading: not a fault
    del s.bucket.objects[f"{SID}/_state.json"]
    assert problems(s.scan()) == {("no_state", ""): 10}


def test_empty_days_are_working_days_among_busy_ones() -> None:
    start = date(2025, 1, 1)
    rows = {start + timedelta(n): 20 for n in range(365)}
    for d in list(rows):
        if d.weekday() >= 5 or d in stored.holidays(2025):
            rows[d] = 0
    rows[date(2025, 3, 11)] = rows[date(2025, 12, 30)] = 0
    assert stored.empty_days(rows, date(2025, 12, 20)) == [date(2025, 3, 11)]  # the 30th is too new
    quiet = {d: min(n, 2) for d, n in rows.items()}
    assert stored.empty_days(quiet, date(2026, 1, 1)) == []


def test_holidays() -> None:
    off = stored.holidays(2026)
    for d in ((1, 19), (2, 16), (4, 3), (5, 25), (7, 3), (9, 7), (10, 12), (11, 26), (11, 27)):
        assert date(2026, *d) in off, d
    assert date(2026, 7, 6) not in off


@pytest.mark.parametrize(
    ("params", "days"),
    [
        ({"day": "2026-11-02"}, ("2026-11-02", "2026-11-02")),
        ({"day": "2026-11-02", "to": "2026-11-20"}, ("2026-11-02", "2026-11-20")),
        ({"from": "2026-11-02", "to": "2026-11-05"}, ("2026-11-02", "2026-11-05")),
        ({"month": "2024-02"}, ("2024-02-01", "2024-02-29")),
        ({"from": "1", "to": "500"}, None),
        ({"from": "2026-11-02"}, None),
        ({"day": "2026-13-02"}, None),
        ({"month": "2026-13"}, None),
        ({}, None),
    ],
)
def test_the_days_a_partition_asked_for(
    params: dict[str, str], days: tuple[str, str] | None
) -> None:
    got = stored.window(params)
    assert (got and tuple(d.isoformat() for d in got)) == days


def test_scan_count_and_report_from_the_command_line(
    src: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(src / "instrument" / "00001.parquet", docs([(DAYS[2], 10)]))
    s = Stored(src)
    del s.bucket.objects[f"{SID}/party/00003.parquet"]
    monkeypatch.setattr(stored, "Store", lambda **kw: make_store(s.bucket))
    monkeypatch.setattr(footers, "StoredTail", lambda store: s.tail)
    monkeypatch.setattr(stored, "schema_columns", lambda: COLUMNS)
    out = ["--out", str(tmp_path / "audit")]
    assert stored.main([*out, "scan"]) == 0
    seen = len(s.bucket.calls)
    assert stored.main([*out, "scan"]) == 0  # nothing left to scan
    assert len(s.bucket.calls) == seen + 1  # only the list of sources
    assert stored.main([*out, "count-dates"]) == 0
    assert stored.main([*out, "report", "--to", str(tmp_path / "r.md")]) == 0
    text = (tmp_path / "r.md").read_text()
    assert "| Rows whose file is not in storage | 1 | 10 rows |" in text
    assert text.index("## Rows whose file") < text.index("## Rows stored under a day")
    rows = list(csv.reader((tmp_path / "r.csv").open()))
    assert [r[:4] for r in rows[1:]] == [["missing_parts", SID, "party", "10"],
                                         ["wrong_dates", SID, "instrument", "10"]]  # fmt: skip
    s.bucket.objects = {k: b"{" if k.endswith("_state.json") else v
                        for k, v in s.bucket.objects.items()}  # fmt: skip
    assert stored.main([*out, "scan", "--only", SID]) == 1
    assert "not scanned" in capsys.readouterr().err


def test_todays_schema_is_read_from_the_migrations() -> None:
    columns = stored.schema_columns()
    assert "year_built" in columns["parcel"] and "recorded_on" in columns["instrument"]


def test_documents_stand_for_a_source() -> None:
    found: dict[str, Any] = {
        "at": "2026-12-24", "source_id": "zz.a", "finished": False,
        "tables": {t: {"parts": 9, "read": 9, "rows": 90, "missing_parts": 1, "missing_rows": n}
                   for t, n in (("party", 40), ("instrument", 20))},
    }  # fmt: skip
    assert problems(found) == {("missing_parts", "instrument"): 20, ("missing_parts", "party"): 40}
    assert stored.main_finding(stored.findings(found)).table == "instrument"
    assert "| zz.a | 20 | instrument: 1 of 9 parts" in stored.report([found])


def test_a_source_dated_otherwise_by_design_is_named_and_not_counted() -> None:
    found = {"at": "2026-12-24", "source_id": "ny.dtf.tax_warrants", "finished": True, "dates": {
        "table": "instrument", "wrong_parts": 1, "parts_read": 1, "parts_of": 1,
        "rows_in_wrong_parts": 9, "example": [["2020-01-01"] * 2, ["2021-01-01"] * 2]}}  # fmt: skip
    assert problems(found) == {}
    assert "- ny.dtf.tax_warrants: planned by the filing" in stored.report([found])
    assert problems({**found, "source_id": "zz.a"}) == {("wrong_dates", "instrument"): 9}


def test_a_second_scan_reads_no_less_than_the_first(tmp_path: Path) -> None:
    result = tmp_path / "zz.a.json"
    assert not stored.read_whole(result)
    result.write_text('{"dates": {"parts_read": 60, "parts_of": 500}}')
    assert not stored.read_whole(result)
    result.write_text('{"dates": {"parts_read": 500, "parts_of": 500}}')
    assert stored.read_whole(result)
