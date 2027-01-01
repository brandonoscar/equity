"""End to end on made-up rows: a judgment whose court printed a disposition the config does not
map (Settled), or whose case the court closed with no disposition, does not reach the export or
the intake sheet as an unpaid debt with no release found.

Court zz.court, one case per judgment, each against its own debtor who owns a parcel:
  j1  'Settled' printed (data_issue judgment_disposition_unmapped) -> court disposition not read
  j2  case marked closed, no disposition                  -> case closed, payoff not stated
  j3  nothing on it                                       -> no label
  j4  satisfied (judgment_event)                          -> released, no label
  j5  'Settled' printed and case closed                   -> court disposition not read
  j6  closed in an earlier read, open now (superseded row) -> no label
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import duckdb
import pytest

from equity import lead_export
from equity.matching import claim_events, payoffs, resolve
from tests.test_match_main_fixes import _owners, _party
from tests.test_resolve import _addr, _write

SRC = "zz.court"
N = 6


def _lake(lk: Path) -> None:
    c = lk / SRC
    _owners(lk, [(f"o{i}", f"TESTOWNER {n}", f"99001-{i}", f"{i} TEST ST")
                 for i, n in enumerate(("ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT"),
                                       1)])  # fmt: skip
    _write(c / "address" / "0.parquet", [_addr(f"k{i}", f"{i} TEST ST", "99001")
                                         for i in range(1, N + 1)])  # fmt: skip
    names = ("ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT")
    _write(c / "party" / "0.parquet",
           [_party(f"d{i}", f"TESTOWNER {n}", f"k{i}") for i, n in enumerate(names, 1)]
           + [_party("pl", "TESTCREDITOR BANK", None, "org")])  # fmt: skip
    _write(c / "case_party" / "0.parquet",
           [{"case_uid": f"c{i}", "party_id": f"d{i}", "role": "debtor"} for i in range(1, N + 1)]
           + [{"case_uid": f"c{i}", "party_id": "pl", "role": "creditor"}
              for i in range(1, N + 1)])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": f"j{i}", "case_uid": f"c{i}", "source_id": SRC,
         "entered_on": "2025-01-01", "principal": 40000.0 + i, "jurisdiction": "99001",
         "judgment_type": "money"} for i in range(1, N + 1)])  # fmt: skip
    _write(c / "judgment_event" / "0.parquet", [
        {"row_id": "e4", "judgment_uid": "j4", "event": "satisfied", "event_date": "2025-06-01",
         "source_id": SRC}])  # fmt: skip
    _write(c / "data_issue" / "0.parquet", [
        {"row_id": f"d{u}", "source_id": SRC, "issue_code": "judgment_disposition_unmapped",
         "target_table": "judgment_event",
         "detail": json.dumps({"judgment_uid": u, "disposition": "Settled", "dated": True})}
        for u in ("j1", "j5")])  # fmt: skip
    _write(c / "court_case" / "0.parquet", [
        {"row_id": f"r{i}", "case_uid": f"c{i}", "source_id": SRC,
         "status": "closed" if i in (2, 5) else "open", "superseded_at": None}
        for i in range(1, N + 1)]
        + [{"row_id": "r6old", "case_uid": "c6", "source_id": SRC, "status": "closed",
            "superseded_at": "2025-03-01 00:00:00"}])  # fmt: skip


def _run(tmp: Path) -> Path:
    lk = tmp / "lake"
    _lake(lk)
    resolve.run(lk, tmp / "zz", ["zz.none"], ["zz.parcels"], court_sources=[SRC])
    return tmp


def _export(run: Path) -> dict[str, str]:
    out = run / "leads.csv"
    lead_export.export("ZZ", out, derived=run, lake=run / "lake", log=run / "log.jsonl")
    with out.open() as f:
        return {r["claim_uid"]: r["payoffs"] for r in csv.DictReader(f)}


def test_settled_and_closed_judgments_do_not_export_as_unpaid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({SRC}))
    run = _run(tmp_path)
    claims = dict(duckdb.connect().execute(
        f"SELECT claim_uid, payoffs FROM '{(run / 'zz').as_posix()}/claims.parquet'"
    ).fetchall())  # fmt: skip
    assert claims == {"j1": payoffs.DISPOSITION_NOT_READ, "j2": payoffs.CASE_CLOSED, "j3": None,
                      "j4": None, "j5": payoffs.DISPOSITION_NOT_READ, "j6": None}  # fmt: skip
    got = _export(run)
    assert got["j1"] == "court disposition not read"
    assert got["j2"] == "case closed, payoff not stated"
    assert got["j5"] == "court disposition not read"
    assert got["j3"] == "" and got["j6"] == ""
    con, summary = lead_export._open(run / "zz", run / "lake", [], run / "log.jsonl")
    sheet = {r["claim_uid"]: r for r in lead_export.intake_rows(con, run / "zz", summary)}
    assert "court disposition not read" in sheet["j1"]["notes"].split("; ")
    assert "case closed, payoff not stated" in sheet["j2"]["notes"].split("; ")
    assert sheet["j1"]["satisfaction"] is None  # not read as paid either
    for uid in ("j3", "j6"):
        assert not any(w in sheet[uid]["notes"] for w in ("not read", "case closed"))


def test_the_flags_are_read_only_for_countysuite_courts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset())
    run = _run(tmp_path)
    labelled = duckdb.connect().execute(
        f"SELECT count(*) FROM '{(run / 'zz').as_posix()}/claims.parquet' "
        "WHERE payoffs IS NOT NULL").fetchone()  # fmt: skip
    assert labelled == (0,)
