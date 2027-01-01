"""End to end on made-up rows: in a CountySuite court, the line of a judgment that the court
marked satisfied for a co-debtor, and left silent for this debtor, does not reach the export
as an unpaid debt with no release found.

Court zz.court, case c1 (open): j1 and j2, entered the same day for the same amount, one per
debtor (d1, d2, each owning a parcel), same creditor. j1 satisfied (judgment_event), j2
nothing. Each line names its own debtor (judgment_obligor).
Case c3 (open): j3, nothing on it -> no label.
"""

from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from equity import lead_export
from equity.matching import claim_events, payoffs, resolve
from tests.test_match_main_fixes import _owners, _party
from tests.test_resolve import _addr, _write

SRC = "zz.court"


def _lake(lk: Path) -> None:
    c = lk / SRC
    _owners(lk, [(f"o{i}", f"TESTOWNER {n}", f"99001-{i}", f"{i} TEST ST")
                 for i, n in enumerate(("ALPHA", "BRAVO", "CHARLIE"), 1)])  # fmt: skip
    _write(c / "address" / "0.parquet", [_addr(f"k{i}", f"{i} TEST ST", "99001")
                                         for i in range(1, 4)])  # fmt: skip
    _write(c / "party" / "0.parquet",
           [_party(f"d{i}", f"TESTOWNER {n}", f"k{i}")
            for i, n in enumerate(("ALPHA", "BRAVO", "CHARLIE"), 1)]
           + [_party("pl", "TESTCREDITOR BANK", None, "org")])  # fmt: skip
    _write(c / "case_party" / "0.parquet", [
        {"case_uid": "c1", "party_id": "d1", "role": "debtor"},
        {"case_uid": "c1", "party_id": "d2", "role": "debtor"},
        {"case_uid": "c3", "party_id": "d3", "role": "debtor"},
        {"case_uid": "c1", "party_id": "pl", "role": "creditor"},
        {"case_uid": "c3", "party_id": "pl", "role": "creditor"}])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": u, "case_uid": cs, "source_id": SRC, "entered_on": "2025-01-01",
         "principal": amt, "jurisdiction": "99001", "judgment_type": "money"}
        for u, cs, amt in (("j1", "c1", 40000.0), ("j2", "c1", 40000.0),
                           ("j3", "c3", 41000.0))])  # fmt: skip
    _write(c / "judgment_event" / "0.parquet", [
        {"row_id": "e1", "judgment_uid": "j1", "event": "satisfied", "event_date": "2025-06-01",
         "source_id": SRC}])  # fmt: skip
    _write(c / "judgment_obligor" / "0.parquet", [
        {"row_id": f"o{u}", "judgment_uid": u, "party_id": d, "role": "principal",
         "source_id": SRC} for u, d in (("j1", "d1"), ("j2", "d2"), ("j3", "d3"))])  # fmt: skip
    holder = {"claim_kind": "judgment", "holder_party_id": "pl",
              "holder_type": "original_creditor", "source_id": SRC}  # fmt: skip
    _write(c / "claim_holder" / "0.parquet",
           [{"row_id": f"h{u}", "claim_uid": u, **holder} for u in ("j1", "j2", "j3")])  # fmt: skip
    _write(c / "court_case" / "0.parquet", [
        {"row_id": f"r{cs}", "case_uid": cs, "source_id": SRC, "status": "open",
         "superseded_at": None} for cs in ("c1", "c3")])  # fmt: skip


def test_a_co_debtor_satisfied_line_does_not_export_as_unpaid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({SRC}))
    lk = tmp_path / "lake"
    _lake(lk)
    resolve.run(lk, tmp_path / "zz", ["zz.none"], ["zz.parcels"], court_sources=[SRC])
    claims = dict(duckdb.connect().execute(
        f"SELECT claim_uid, payoffs FROM '{(tmp_path / 'zz').as_posix()}/claims.parquet'"
    ).fetchall())  # fmt: skip
    assert claims == {"j1": None, "j2": payoffs.CO_DEBTOR_SATISFIED, "j3": None}
    out = tmp_path / "leads.csv"
    lead_export.export("ZZ", out, derived=tmp_path, lake=lk, log=tmp_path / "log.jsonl")
    with out.open() as f:
        got = {r["claim_uid"]: r["payoffs"] for r in csv.DictReader(f)}
    assert got["j2"] == "co-debtor's line satisfied, this one not stated"
    assert got["j3"] == ""
