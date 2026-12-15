"""equity.matching.holders: assignments of record and the holder of record (pseudonymous)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import holders
from tests.test_resolve import _write

OR = "xx.or"
COURT = "xx.court"


def _inst(uid: str, doc: str, on: str) -> dict[str, Any]:
    return {"instrument_uid": uid, "source_id": OR, "doc_type": doc, "recorded_on": on}


def _lake(tmp_path: Path) -> Path:
    """l1: a recorded judgment lien assigned twice (a1, a2). j1: a court judgment whose
    court-ordered holder (2019) was followed by a docket assignment naming nobody (2020).
    j2: an original holder row only. j3: a court-ordered holder. j4: one assignment stated
    twice, by the docket and by the recorded filing of the same day."""
    lake = tmp_path / "lake"
    _write(lake / OR / "instrument" / "0.parquet", [
        _inst("l1", "JUDGMENT_LIEN", "2019-01-01"),
        _inst("a1", "ASSIGNMENT", "2020-02-01"),
        _inst("a2", "ASSIGNMENT", "2021-03-01"),
        _inst("a4", "ASSIGNMENT", "2020-07-01")])  # fmt: skip
    _write(lake / OR / "instrument_ref" / "0.parquet", [
        {"from_uid": "a1", "to_uid": "l1", "ref_type": "assigns"},
        {"from_uid": "a2", "to_uid": "l1", "ref_type": "assigns"}])  # fmt: skip
    _write(lake / OR / "party" / "0.parquet", [
        {"party_id": "p1", "raw_name": "TESTBANK ONE"},
        {"party_id": "p2", "raw_name": "TESTFUND TWO LLC"},
        {"party_id": "p3", "raw_name": "TESTCAPITAL THREE LLC"}])  # fmt: skip
    _write(lake / OR / "instrument_party" / "0.parquet", [
        {"instrument_uid": "a1", "party_id": "p1", "role": "assignor"},
        {"instrument_uid": "a1", "party_id": "p2", "role": "assignee"},
        {"instrument_uid": "a2", "party_id": "p2", "role": "assignor"},
        {"instrument_uid": "a2", "party_id": "p3", "role": "assignee"},
        {"instrument_uid": "a4", "party_id": "p3", "role": "assignee"}])  # fmt: skip
    _write(lake / COURT / "party" / "0.parquet", [
        {"party_id": "c1", "raw_name": "TESTHOLDER TRUST"},
        {"party_id": "c2", "raw_name": "TESTPLAINTIFF INC"}])  # fmt: skip
    _write(lake / COURT / "claim_holder" / "0.parquet", [
        {"claim_uid": "j1", "holder_party_id": "c1", "held_from": "2019-05-01",
         "via": "court_assignment", "via_uid": None},
        {"claim_uid": "j2", "holder_party_id": "c2", "held_from": None, "via": "original",
         "via_uid": None},
        {"claim_uid": "j3", "holder_party_id": "c1", "held_from": "2021-01-01",
         "via": "court_assignment", "via_uid": None}])  # fmt: skip
    _write(lake / COURT / "judgment_event" / "0.parquet", [
        {"judgment_uid": "j1", "event": "assigned", "event_date": "2020-05-01"},
        {"judgment_uid": "j4", "event": "assigned", "event_date": "2020-07-01"}])  # fmt: skip
    _write(lake / COURT / "judgment_lien_filing" / "0.parquet", [
        {"judgment_uid": "j4", "venue": "land_records", "filing_kind": "assignment",
         "filed_on": "2020-07-01", "instrument_uid": "a4"}])  # fmt: skip
    return lake


def test_holder_of_record_follows_the_latest_assignment(tmp_path: Path) -> None:
    con = duckdb.connect()
    holders.build(con, _lake(tmp_path), [OR, COURT], "h")
    rows = holders.by_claim(con, "h")
    assert set(rows) == {"l1", "j1", "j3", "j4"}  # j2's original holder is no assignment
    l1 = holders.chain(rows["l1"])
    assert [holders.describe(x) for x in l1] == [
        "2020-02-01 TESTBANK ONE to TESTFUND TWO LLC (recorded, a1)",
        "2021-03-01 TESTFUND TWO LLC to TESTCAPITAL THREE LLC (recorded, a2)",
    ]
    assert holders.holder_of_record(rows["l1"]) == ["TESTCAPITAL THREE LLC"]
    # The docket's later assignment names nobody: the 2019 holder may have sold it since.
    assert len(holders.chain(rows["j1"])) == 2
    assert holders.holder_of_record(rows["j1"]) == []
    assert holders.holder_of_record(rows["j3"]) == ["TESTHOLDER TRUST"]
    # The docket entry and the recorded filing of the same day are one assignment.
    (j4,) = holders.chain(rows["j4"])
    assert (j4["from_uid"], j4["assignees"]) == ("a4", ["TESTCAPITAL THREE LLC"])
    assert holders.holder_of_record(rows["j4"]) == ["TESTCAPITAL THREE LLC"]


def _row(
    on: str | None, uid: str | None, to: list[str] | None, origin: str = "x"
) -> dict[str, Any]:
    return {"uid": "c", "assigned_on": dt.date.fromisoformat(on) if on else None,
            "basis": "recorded", "origin": origin, "from_uid": uid, "assignors": None,
            "assignees": to}  # fmt: skip


def test_chain_order_and_ties() -> None:
    assert holders.chain([]) == []
    assert holders.holder_of_record([]) == []
    # Undated statements sort first, so a dated one is the latest.
    rows = [_row("2021-01-01", "a", ["TESTB LLC"]), _row(None, None, ["TESTA LLC"])]
    assert [x["assignees"] for x in holders.chain(rows)] == [["TESTA LLC"], ["TESTB LLC"]]
    assert holders.holder_of_record(rows) == ["TESTB LLC"]
    # Two documents on the latest day: both assignees are reported.
    rows = [_row("2021-01-01", "a", ["TESTB LLC"]), _row("2021-01-01", "b", ["TESTC LLC"])]
    assert holders.holder_of_record(rows) == ["TESTB LLC", "TESTC LLC"]
    # Two undated docket entries with no document stay one statement.
    rows = [_row(None, None, None, "judgment_event"), _row(None, None, None, "clock_event")]
    assert len(holders.chain(rows)) == 1
    assert holders.describe(holders.chain(rows)[0]) == (
        "date not stated assignor not named to assignee not named (recorded, judgment_event)"
    )


def test_compute_keeps_the_run_claims_with_their_case(tmp_path: Path) -> None:
    """The run table: statements of the run's claims only, a judgment's with its case."""
    lake = _lake(tmp_path)
    _write(lake / COURT / "judgment" / "0.parquet", [
        {"judgment_uid": "j3", "case_uid": "k3", "source_id": COURT}])  # fmt: skip
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE claims AS SELECT * FROM (VALUES ('l1'), ('j3')) t(claim_uid)")
    holders.compute(con, lake, [OR, COURT])
    got = con.execute("SELECT uid, case_uid, assigned_on, assignees FROM claim_assignment "
                      "ORDER BY uid, assigned_on").fetchall()  # fmt: skip
    assert got == [
        ("j3", "k3", dt.date(2021, 1, 1), ["TESTHOLDER TRUST"]),
        ("l1", None, dt.date(2020, 2, 1), ["TESTFUND TWO LLC"]),
        ("l1", None, dt.date(2021, 3, 1), ["TESTCAPITAL THREE LLC"]),
    ]
    assert holders.TABLES == ["claim_assignment"]
