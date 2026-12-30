"""The pilot counties' day check, on made-up build records. No network."""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import duckdb

from equity.lake_sync import Store
from equity.quality import pilot_days as pd

LAND = "ny.westchester.clerk_index"
JUDGMENTS = "ny.westchester.civil_judgments"
FIRST = date(2024, 2, 5)  # a Monday


def copy_of(table: str, counts: dict[str, int], days: int = 140, usual: int = 30) -> pd.Copy:
    """A source with `usual` records on each weekday but the days in `counts`."""
    parts = {}
    for i in range(days):
        day = FIRST + timedelta(i)
        n = counts.get(day.isoformat(), usual if day.weekday() < 5 else 0)
        parts[f"{i:05d}"] = (day, {table: n} if n else {})
    planned = [{"day": d.isoformat()} for d, _ in parts.values()]
    return pd.Copy(planned, parts, {table: set(parts)})


def problems(found: list[pd.Finding]) -> dict[str, str]:
    return {f.day: f.problem for f in found}


def test_thin_days_are_told_from_holidays_and_closures() -> None:
    land = copy_of("instrument", {
        "2024-02-19": 0,  # Presidents' Day: not listed
        "2024-04-10": 0, "2024-04-17": 4, "2024-04-24": 11,  # 11 of 30 is over a third
        "2024-05-08": 0, "2024-07-18": 0,
    }, days=170)  # fmt: skip
    judgments = copy_of("judgment", {"2024-05-08": 0}, days=170)
    found = pd.check({LAND: land, JUDGMENTS: judgments})
    mine = [f for f in found if f.source_id == LAND]
    assert problems(mine) == {"2024-04-10": "empty_day", "2024-04-17": "low_day",
                              "2024-05-08": "likely_closure",
                              "2024-07-18": "empty_day"}  # fmt: skip
    by_day = {f.day: f for f in mine}
    assert by_day["2024-04-10"].missing is None  # nothing read is not nothing missing
    assert by_day["2024-04-10"].reread_fixes == pd.UNKNOWN
    assert by_day["2024-04-17"].missing == 0  # the loader checks the site's count
    assert by_day["2024-07-18"].reread_fixes == "no"  # asked again


def test_a_low_day_is_unknown_where_the_loader_does_not_compare() -> None:
    sid = "pa.dauphin.civil_judgments"
    (f,) = pd.thin(sid, copy_of("judgment", {"2024-04-17": 4}), pd.SOURCES[sid], [])
    assert (f.problem, f.missing, f.reread_fixes) == ("low_day", None, pd.UNKNOWN)


def test_a_small_source_has_quiet_days_not_suspects() -> None:
    sid = "pa.butler.civil_judgments"
    copy = copy_of("judgment", {"2024-04-10": 0}, usual=3)
    assert problems(pd.thin(sid, copy, pd.SOURCES[sid], [])) == {"2024-04-10": "quiet_day"}


def test_county_holidays() -> None:
    assert date(2025, 6, 13) in pd.closed_days("Butler PA", 2025)  # Flag Day on a Saturday
    assert date(2026, 6, 15) in pd.closed_days("Butler PA", 2026)
    assert date(2025, 6, 13) not in pd.closed_days("Dauphin PA", 2025)
    assert date(2026, 11, 3) in pd.closed_days("Erie NY", 2026)
    assert date(2022, 11, 8) in pd.closed_days("Erie NY", 2022)  # November opens on a Tuesday
    assert date(2026, 11, 3) not in pd.closed_days("Butler PA", 2026)
    assert date(2022, 12, 26) in pd.closed_days("Erie NY", 2022)
    assert date(2024, 12, 26) not in pd.closed_days("Erie NY", 2024)


def test_cut_days_add_the_pieces_and_count_two_warnings_once() -> None:
    copy = copy_of("instrument", {})
    day = copy.parts["00001"][0].isoformat()
    copy.issues = [
        ("00001", "search_capped", {"total": 1900, "read": 1808}),
        ("00001", "search_rows_missing", {"total": 1900, "read": 1808}),
        ("00002", "search_capped", {"total": 1328, "rows": 1000}),
        ("00002", "search_capped", {"total": 1022, "rows": 1000}),
        ("00003", "search_too_large", {}),
        ("00004", "unknown_doc_code", {}),
    ]
    a, b, c = pd.short(LAND, copy, pd.SOURCES[LAND])
    assert (a.day, a.site_count, a.stored, a.missing, a.reread_fixes) == (
        day, 1900, 1808, 92, "yes")  # fmt: skip
    assert (b.site_count, b.stored, b.missing) == (2350, 2000, 350)
    assert (c.site_count, c.missing) == (None, None)  # no count is not zero


def test_repeats_and_judgments_not_opened() -> None:
    sid = "pa.dauphin.recorder_index"
    copy = copy_of("instrument", {})
    copy.issues = [("00001", "day_rows_missing", {"total": 154, "missing": 1})]
    (f,) = pd.short(sid, copy, pd.SOURCES[sid])
    assert (f.problem, f.site_count, f.stored, f.missing) == ("counted_twice", 154, 153, 0)
    copy = copy_of("judgment", {})
    copy.issues = [("00001", "judgment_unreadable", {})] * 2
    (f,) = pd.short(JUDGMENTS, copy, pd.SOURCES[JUDGMENTS])
    assert (f.problem, f.missing, f.reread_fixes) == ("not_opened", 2, pd.UNKNOWN)


def test_holes_in_our_own_copy() -> None:
    copy = copy_of("instrument", {}, days=5)
    copy.planned = [p for p in copy.planned if p["day"] != "2024-02-07"]
    copy.planned.append({"day": "2024-02-10"})
    copy.files["instrument"].discard("00000")
    assert problems(pd.holes(LAND, copy)) == {
        "2024-02-07": "day_not_planned", "2024-02-10": "not_finished",
        "2024-02-05": "file_absent"}  # fmt: skip


def test_load_reads_and_never_writes_to_the_store(tmp_path: Path) -> None:
    issue = tmp_path / "issue.parquet"
    duckdb.sql(
        "COPY (SELECT 'search_capped' issue_code, '{\"total\": 1100, \"rows\": 1000}' detail, "
        "NULL::TIMESTAMP superseded_at) TO '" + str(issue) + "' (FORMAT parquet)"
    )
    marker = {"params": {"day": "2024-02-05"}, "counts": {"instrument": 9, "data_issue": 1}}
    state = {"_plan.json": json.dumps([{"day": "2024-02-05"}]),
             "_parts/00000.json": json.dumps(marker)}  # fmt: skip
    asked: list[str] = []

    def transport(method: str, url: str, data: object, headers: dict[str, str]) -> bytes:
        asked.append(f"{method} {url}")
        if "/object/list/" in url:
            assert isinstance(data, bytes)
            table = json.loads(data)["prefix"].rpartition("/")[2]
            rows = [{"name": "00000.parquet", "metadata": {"size": 1, "eTag": "x"}}]
            return json.dumps(rows if table == "data_issue" else []).encode()
        assert method == "GET"
        return json.dumps(state).encode() if url.endswith("_state.json") else issue.read_bytes()

    store = Store(base_url="https://example.test", transport=transport, sleep=lambda s: None)
    copy = pd.load(store, "ny.erie.clerk_index", tmp_path / "work")
    found = pd.check({"ny.erie.clerk_index": copy})
    assert {(f.problem, f.missing) for f in found} == {("cut_short", 100), ("file_absent", None)}
    assert all(a.startswith("GET ") or "/object/list/" in a for a in asked)

    out = tmp_path / "out.csv"
    pd.write_csv(found, out)
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert {r["missing"] for r in rows} == {"100", pd.UNKNOWN}
    assert "| 1 | 1 | 2024-02-05 | 2024-02-05 | 100 |" in pd.summary(
        {"ny.erie.clerk_index": copy}, found)  # fmt: skip
