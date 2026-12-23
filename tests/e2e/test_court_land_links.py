"""Recorded judgments tied to their court case in the index (instrument_case, and a court
judgment's lien instrument) and the court_land rule rows: shown on judgment rows, counted
once in the headline totals, and listed beside each encumbrance of a title report."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity import court_land, search, title_report
from tests.e2e.test_scenarios import AS_OF, _index
from tests.e2e.world import write_sources

CIV = "fl.citrus.civil"  # a court_judgment source in config/debt_kinds.yaml (Citrus county)
REC = "fl.testcounty.recorder"
ZIP = {"city": "TESTVILLE", "state": "FL", "zip5": "34450"}
CASE = {"case_source_id": CIV, "court_id": "fl.test.civil"}
WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "fl.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "12017-0001"}],
        "parcel": [{"parcel_uid": "12017-0001", "jurisdiction": "12017",
                    "situs_address_id": "a1"}],
        "parcel_assessment": [{"parcel_uid": "12017-0001", "tax_year": 2025,
                               "appraised_total": 200000}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ZIP}],
    },
    CIV: {
        "party": [{"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
                  {"party_id": "p1", "raw_name": "TESTOWNER CREDIT LLC"}],
        "court_case": [{"case_uid": "c1", "case_number_raw": "2024-CA-1",
                        "court_id": "fl.test.civil", "nature_of_suit": "CONTRACT",
                        "filed_on": "2024-01-10", "status": "CLOSED - DISPOSED BY DEFAULT"}],
        "case_party": [{"case_uid": "c1", "party_id": "d1", "role": "defendant"},
                       {"case_uid": "c1", "party_id": "p1", "role": "plaintiff"}],
        "judgment": [{"judgment_uid": "j1", "case_uid": "c1", "entered_on": "2024-06-01",
                      "principal": 30000, "judgment_type": "default"}],
        "judgment_event": [{"judgment_uid": "j1", "event": "renewed",
                            "event_date": "2025-05-01"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ZIP}],
    },
    REC: {
        "party": [{"party_id": "r1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
                  {"party_id": "r2", "raw_name": "TESTOWNER CREDIT LLC"}],
        "instrument": [{"instrument_uid": "R1", "doc_type": "ABSTRACT_OF_JUDGMENT",
                        "recorded_on": "2024-07-01", "principal_amount": 31000},
                       {"instrument_uid": "R2", "doc_type": "ABSTRACT_OF_JUDGMENT",
                        "recorded_on": "2024-08-01", "principal_amount": 12000}],
        "instrument_party": [{"instrument_uid": u, "party_id": p, "role": r}
                             for u in ("R1", "R2")
                             for p, r in (("r1", "debtor"), ("r2", "creditor"))],
        "instrument_parcel": [{"instrument_uid": "R1", "parcel_uid": "12017-0001"},
                              {"instrument_uid": "R2", "parcel_uid": "12017-0001"}],
        "judgment_lien_filing": [{"judgment_uid": "R1", "venue": "land_records",
                                  "filing_kind": "abstract", "filed_on": "2024-07-01",
                                  "instrument_uid": "R1"}],
        "instrument_case": [{"instrument_uid": "R1", "recorded_on": "2024-07-01",
                             "case_number_norm": "2024-CA-1", "case_uid": "c1", **CASE}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ZIP}],
    },
}  # fmt: skip


@pytest.fixture
def con(tmp_path: Path) -> Any:
    from equity.court_judgments import store_court_judgments

    lake = tmp_path / "lake"
    write_sources(lake, WORLD)
    court_land.run(lake, log=lambda _m: None, computed_on=AS_OF)
    c = _index(lake, tmp_path / "i.duckdb")
    store_court_judgments(c)
    return c


def test_judgment_rows_carry_the_linked_case(con: Any) -> None:
    rows = {r["judgment_ref"]: r for r in search.judgments(con, "FL", grades=("A", "B", "C"))}
    rec, court = rows[f"{REC}:R1"], rows[f"{CIV}:c1"]
    (link,) = rec["linked_cases"]
    assert (link["case_ref"], link["case_number"], link["link"]) == (
        f"{CIV}:c1",
        "2024-CA-1",
        "instrument_case",
    )
    assert link["link_ref"].startswith("instrument_case:")
    (facts,) = link["court_land"]
    assert facts["judgment_ref"] == f"{CIV}:j1" and facts["satisfaction"] is None
    assert facts["renewals"]["court_renewal_dates"] == ["2025-05-01"]
    assert facts["renewals"]["land_renewals"] == 0
    assert rows[f"{REC}:R2"]["linked_cases"] == []  # prints no case number: not tied
    assert [d["ref"] for d in court["recorded_documents"]] == [f"{REC}:R1"]
    assert court["court_land"][0]["refs"][0].startswith("court_land:")


def test_totals_count_an_abstract_and_its_court_judgment_once(con: Any) -> None:
    rows = search.judgments(con, "FL", grades=("A", "B", "C"))
    refs = {r["judgment_ref"] for r in rows}
    assert {f"{REC}:R1", f"{REC}:R2", f"{CIV}:c1"} <= refs
    t = search.judgment_totals(con, [r for r in rows if r["judgment_ref"] in {
        f"{REC}:R1", f"{REC}:R2", f"{CIV}:c1"}])  # fmt: skip
    assert (t["rows"], t["claims"]) == (3, 2)
    assert t["merged"] == [f"{REC}:R1"]
    assert t["merge_basis"] == {f"{REC}:R1": "instrument_case"}
    # R1 joins c1's claim and is its latest-recorded member: its amount counts, once
    assert t["amount_total"] == 31000 + 12000


def test_totals_join_two_recordings_of_a_one_judgment_case(con: Any) -> None:
    """Without the court row listed, two recorded judgments tied to one case join when the
    case holds one judgment; the links are looked up when the rows do not carry them."""
    con.execute(
        f"INSERT INTO instrument_cases VALUES ('{REC}', 'x2', '3', 'R2', "
        f"'2024-08-01', '2024-CA-1', 'c1', '{CIV}', 'fl.test.civil', NULL)"
    )
    rows = [
        {
            "judgment_ref": f"{REC}:{u}",
            "source_id": REC,
            "amount": a,
            "recorded_on": on,
            "debt_kind": None,
        }
        for u, a, on in (("R1", 31000, "2024-07-01"), ("R2", 12000, "2024-08-01"))
    ]
    t = search.judgment_totals(con, rows)
    assert (t["claims"], t["amount_total"], t["merged"]) == (1, 12000, [f"{REC}:R2"])
    con.execute(f"INSERT INTO judgment_ids VALUES ('{CIV}', 'c1', 'j9', NULL, NULL, NULL)")
    t = search.judgment_totals(con, rows)  # two judgments in the case: which one is unknown
    assert t["claims"] == 2 and t["merged"] == []


def test_title_report_lists_the_linked_case(con: Any) -> None:
    r = title_report.report(con, "12017-0001")
    assert r is not None
    by = {e["instrument_uid"]: e for e in r["encumbrances"]}
    assert [c["case_ref"] for c in by["R1"]["linked_cases"]] == [f"{CIV}:c1"]
    assert by["R2"]["linked_cases"] == []
    md = title_report.markdown(r)
    assert f"`{REC}:R1`: case `{CIV}:c1` 2024-CA-1 (instrument_case" in md
    assert not any("instrument_case) are not in the search index" in g
                   for g in title_report.NOT_LOADED)  # fmt: skip
