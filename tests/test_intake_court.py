"""equity.intake_court: a court judgment's county, court, number, rate and co-debtors for the
intake sheet. Made-up judgments only."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import intake_court as ic

from .test_resolve import _write

SID = "ny.westchester.civil_judgments"


def _judgment(n: int, **more: Any) -> dict[str, Any]:
    return {"judgment_uid": f"j{n}", "case_uid": f"c{n}", "source_id": SID,
            "jurisdiction": "36119", "principal": Decimal("1000.00"), **more}  # fmt: skip


def _case(n: int, **more: Any) -> dict[str, Any]:
    return {"case_uid": f"c{n}", "source_id": SID, "court_id": "ny.westchester.supreme",
            "case_number_raw": f"5000{n}-21", "case_type": "Judgment",
            "jurisdiction": "36119", **more}  # fmt: skip


def _load(tmp: Path, tables: dict[str, list[dict[str, Any]]], *claims: str
          ) -> dict[str, dict[str, Any]]:  # fmt: skip
    for table, rows in tables.items():
        for i, row in enumerate(rows):  # one part a row: parts may differ in columns
            text = {k: v if v is None or isinstance(v, str) else str(v) for k, v in row.items()}
            _write(tmp / SID / table / f"{i:05}.parquet", [text])
    con = duckdb.connect()
    con.execute("CREATE TABLE claims (claim_uid VARCHAR, source_id VARCHAR)")
    con.executemany("INSERT INTO claims VALUES (?, ?)", [(c, SID) for c in claims])
    got = ic.load(con, tmp, [SID])
    assert {src for src, _ in got} <= {SID}
    return {uid: v for (_, uid), v in got.items()}


def test_county_court_and_number_of_a_judgment_and_of_a_transcript(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(1), _judgment(2), _judgment(3)],
        "court_case": [_case(1),
                       _case(2, court_id="ny.westchester.transcripts", case_number_raw="T000001-21",
                             case_type="Transcript of judgment: TESTVILLE CITY COURT"),
                       _case(3, court_id="ny.westchester.transcripts", case_number_raw="T000002-21",
                             case_type="Transcript of judgment")],
    }, "j1", "j2", "j3")  # fmt: skip
    j1, j2, j3 = got["j1"], got["j2"], got["j3"]
    assert (j1["county"], j1["case_number"]) == ("Westchester County", "50001-21")
    assert j1["court_name"] == "Supreme or County Court, Westchester County"
    assert (j2["county"], j2["court_name"], j2["case_number"]) == (
        "Westchester County", "TESTVILLE CITY COURT", "T000001-21")  # fmt: skip
    assert "county clerk's transcript number" in j2["notes"][0]
    # the clerk printed no issuing court: blank, and said
    assert j3["court_name"] is None and j3["case_number"] == "T000002-21"
    assert any("name not printed" in n for n in j3["notes"])
    # one total printed, no rate: nothing is filled that the court does not print
    assert {j1[k] for k in ("principal", "rate_pct", "rate_basis", "costs", "payments")} == {None}


def test_rate_costs_payments_and_endings_as_printed(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(1, rate=Decimal("0.0675"), costs=Decimal("85.50")),
                     _judgment(2, rate=Decimal("9")), _judgment(3), _judgment(4)],
        "court_case": [_case(n) for n in (1, 2, 3, 4)],
        "judgment_event": [
            {"judgment_uid": "j1", "source_id": SID, "event": "partial_satisfaction",
             "event_date": dt.date(2022, 1, 2), "amount": Decimal("250")},
            {"judgment_uid": "j1", "source_id": SID, "event": "partial_satisfaction",
             "event_date": dt.date(2022, 5, 2), "amount": None},
            {"judgment_uid": "j3", "source_id": SID, "event": "satisfied",
             "event_date": dt.date(2023, 3, 4), "amount": None},
            {"judgment_uid": "j4", "source_id": SID, "event": "vacated",
             "event_date": dt.date(2023, 3, 5), "amount": None}],
    }, "j1", "j2", "j3", "j4")  # fmt: skip
    j1 = got["j1"]
    assert (j1["rate_pct"], j1["rate_basis"]) == ("6.75", ic.RATE_BASIS)
    assert (j1["principal"], j1["costs"]) == (Decimal("1000.00"), Decimal("85.50"))
    assert j1["payments"] == ("2022-01-02 partial satisfaction, $250.00; "
                              "2022-05-02 partial satisfaction, amount not stated")  # fmt: skip
    assert got["j2"]["rate_pct"] is None and "not a fraction" in got["j2"]["notes"][0]
    assert got["j3"]["satisfied"] and got["j3"]["satisfied_on"] == dt.date(2023, 3, 4)
    assert got["j4"]["satisfied"] is None and "vacated on 2023-03-05" in got["j4"]["notes"][0]


def test_everyone_the_record_says_owes_it(tmp_path: Path) -> None:
    party = [("p1", "TESTOWNER ALPHA LLC", "a1"), ("p2", "TESTOWNER BETA", "a2"),
             ("p3", "TESTOWNER GAMMA", None)]  # fmt: skip
    got = _load(tmp_path, {
        "judgment": [_judgment(1), _judgment(2)], "court_case": [_case(1), _case(2)],
        "party": [{"party_id": p, "source_id": SID, "raw_name": n, "address_id": a}
                  for p, n, a in party],
        "address": [
            {"address_id": "a1", "line1": "1 TEST ST", "city": "TESTVILLE", "state": "NY",
             "zip5": "10500"},
            {"address_id": "a2", "line1": "2 TEST ST", "city": None, "state": None, "zip5": None}],
        "judgment_obligor": [
            {"judgment_uid": "j1", "source_id": SID, "party_id": "p1", "role": "principal",
             "liability": "joint_and_several"},
            {"judgment_uid": "j1", "source_id": SID, "party_id": "p2", "role": "guarantor",
             "liability": "unknown"}],
        "case_party": [{"case_uid": "c2", "source_id": SID, "party_id": "p3", "role": "debtor"},
                       {"case_uid": "c1", "source_id": SID, "party_id": "p3", "role": "debtor"}],
    }, "j1", "j2")  # fmt: skip
    j1, j2 = got["j1"], got["j2"]
    assert j1["debtor_address"] == (
        "TESTOWNER ALPHA LLC: 1 TEST ST, TESTVILLE, NY 10500; TESTOWNER BETA: 2 TEST ST"
    )
    assert (j1["guarantor"], j1["joint_several"]) == (True, True)
    # the sheet's debtor is left out by name, whatever order its words are in
    both = j1["obligors"]
    assert ic.other_debtors(both, "ALPHA TESTOWNER LLC; X") == "TESTOWNER BETA (guarantor)"
    assert ic.other_debtors(both, "BETA TESTOWNER") == "TESTOWNER ALPHA LLC (joint and several)"
    # no printed name is the sheet's debtor: nobody is dropped by guess
    assert ic.other_debtors(both, "SOMEONE ELSE") == (
        "TESTOWNER ALPHA LLC (joint and several); TESTOWNER BETA (guarantor)"
    )
    # no obligor rows: the case's debtor side, with no role claimed, and no "no" anywhere
    assert j2["obligors"] == [("TESTOWNER GAMMA", "")]
    assert (j2["guarantor"], j2["joint_several"]) == (None, None)
    assert ic.other_debtors(j2["obligors"], "GAMMA TESTOWNER") is None


def _event(uid: str, event: str, on: str | None, **more: Any) -> dict[str, Any]:
    return {"judgment_uid": uid, "source_id": SID, "event": event, "event_date": on,
            "amount": None, **more}  # fmt: skip


def test_satisfied_is_said_only_while_nothing_later_undoes_it(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(n) for n in (1, 2, 3, 4)],
        "court_case": [_case(n) for n in (1, 2, 3, 4)],
        "judgment_event": [
            _event("j1", "satisfied", "2022-01-01", superseded_at="2023-01-01"),
            _event("j2", "satisfied", "2022-01-01"), _event("j2", "revived", "2024-01-01"),
            _event("j3", "satisfied", "2022-01-01"), _event("j3", "vacated", "2022-01-01"),
            _event("j4", "renewed", "2021-01-01"), _event("j4", "satisfied", "2022-01-01")],
    }, "j1", "j2", "j3", "j4")  # fmt: skip
    assert got["j1"]["satisfied"] is None  # the clerk withdrew that row
    assert got["j2"]["satisfied"] is None and "then revived 2024-01-01" in got["j2"]["notes"][0]
    assert got["j3"]["satisfied"] is None and got["j3"]["satisfied_on"] is None
    assert got["j4"]["satisfied"] is True


def test_a_corrected_row_replaces_the_old_one(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(1)],
        "court_case": [_case(1, case_number_raw="99999-21", superseded_at="2023-01-01"), _case(1)],
    }, "j1")  # fmt: skip
    assert got["j1"]["case_number"] == "50001-21" and got["j1"]["notes"] == []


def test_a_sale_notice_names_no_county_and_its_own_rate(tmp_path: Path) -> None:
    uid = "fl.testcounty.writ:C1:judgment"
    got = _load(tmp_path, {
        "judgment": [_judgment(1, judgment_uid=uid, rate=Decimal("0.08"))],
        "court_case": [_case(1, court_id="fl.other.circuit")],
    }, uid)[uid]  # fmt: skip
    assert got["county"] is None and got["rate_basis"] == ic.NOTICE_BASIS


def test_the_same_id_in_two_sources_is_two_claims(tmp_path: Path) -> None:
    for sid, number in (("aa.one", "1-21"), ("aa.two", "2-21")):
        _write(
            tmp_path / sid / "judgment" / "0.parquet",
            [{"judgment_uid": "j1", "case_uid": "c1", "source_id": sid, "principal": 1}],
        )
        _write(tmp_path / sid / "court_case" / "0.parquet", [
            {"case_uid": "c1", "source_id": sid, "case_number_raw": number}])  # fmt: skip
    con = duckdb.connect()
    con.execute("CREATE TABLE claims AS SELECT * FROM (VALUES ('j1', 'aa.one'), ('j1', 'aa.two')) "
                "t(claim_uid, source_id)")  # fmt: skip
    got = ic.load(con, tmp_path, ["aa.one", "aa.two"])
    assert {k: v["case_number"] for k, v in got.items()} == {
        ("aa.one", "j1"): "1-21", ("aa.two", "j1"): "2-21"}  # fmt: skip


def test_two_stored_rows_that_disagree_fill_neither(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(1)],
        "court_case": [_case(1), _case(1, case_number_raw="99999-21")],
    }, "j1")  # fmt: skip
    assert got["j1"]["case_number"] is None and got["j1"]["county"] == "Westchester County"
    assert got["j1"]["notes"] == ["the record gives two values for: case number"]


def test_a_recorded_lien_takes_them_from_the_one_judgment_that_names_it(tmp_path: Path) -> None:
    got = _load(tmp_path, {
        "judgment": [_judgment(1, lien_instrument_uid="L1"), _judgment(2, lien_instrument_uid="L2"),
                     _judgment(3, lien_instrument_uid="L2")],
        "court_case": [_case(1), _case(2), _case(3)],
    }, "L1", "L2", "L3")  # fmt: skip
    assert set(got) == {"L1"}  # two judgments name L2, none names L3
    assert got["L1"]["case_number"] == "50001-21"
    assert got["L1"]["notes"] == ["court facts from judgment j1"]


@pytest.mark.parametrize(
    ("court_id", "name"),
    [
        ("us.nysd", "U.S. District Court, Southern District of New York"),
        ("us.ned", "U.S. District Court, District of Nebraska"),
        ("us.ndd", "U.S. District Court, District of North Dakota"),
        ("us.dcd", "U.S. District Court, District of Columbia"),
        ("us.cacb", "U.S. Bankruptcy Court, Central District of California"),
        ("pa.dauphin.ccp", "Court of Common Pleas, Dauphin County"),
        ("wa.superior.53033", "Superior Court, King County"),
        ("wa.superior.99999", None),
        ("tx.fort_bend.unknown_court", None),
        ("us.zzd", None),
        (None, None),
    ],
)
def test_court_names_are_known_or_blank(court_id: str | None, name: str | None) -> None:
    assert ic.court_name(court_id, None) == name


def test_a_vacated_judgment_is_not_a_paid_one(tmp_path: Path) -> None:
    _load(tmp_path, {"judgment_event": [
        _event("j1", "vacated", "2022-01-01"),
        _event("j2", "satisfied", "2022-01-01"),
        _event("j3", "satisfied", "2022-01-01"), _event("j3", "vacated", "2022-02-01"),
        _event("j4", "vacated", "2022-01-01") | {"superseded_at": "2022-03-01"},
    ]}, "j1")  # fmt: skip
    assert ic.vacated_unpaid(duckdb.connect(), tmp_path, [SID, SID]) == {(SID, "j1")}
    assert ic.vacated_unpaid(duckdb.connect(), tmp_path, ["zz.none"]) == set()
