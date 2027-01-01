"""The title report and claim package as of a date (equity.title_report --as-of,
equity.claim_package --as-of) on one synthetic Florida parcel: the lien stack cut to the date
(documents recorded on or before it; a release counts only when it was recorded on or before
it; the value of the latest tax year up to the date's year), the owners and the mortgages open
on the date, the suits pending on it (court cases by a holder's exact name, lis pendens on the
parcel) and the funds preserved by it (surplus lists, garnishment answers), with what is not
loaded named. Without a date every output is the one the code gave before the as-of cut
(as_of_today.json, written from the code before the change)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import claim_package, forensic, title_report
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

PARCEL = "12017-0001"
OR = "fl.testcounty.or"
CIV = "fl.citrus.civil"  # a court with a docket_events table (config/courts_state/), rows synthetic
XS = "fl.testcounty.excess_funds"
ON = date(2024, 6, 1)  # the as-of date of these tests
SNAPSHOT = Path(__file__).parent / "as_of_today.json"
ADDR = {"city": "TESTVILLE", "state": "FL", "zip5": "34450"}

WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "fl.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": PARCEL,
                            "observed_on": "2024-01-01"}],
        "parcel": [{"parcel_uid": PARCEL, "jurisdiction": "12017", "situs_address_id": "a1"}],
        "parcel_assessment": [
            {"parcel_uid": PARCEL, "tax_year": 2023, "appraised_total": 150000,
             "valid_from": "2023-01-01"},
            {"parcel_uid": PARCEL, "tax_year": 2025, "appraised_total": 200000,
             "valid_from": "2025-01-01"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR}],
        "tax_delinquency_snapshot": [{"parcel_uid": PARCEL, "certificate_no": "C-1",
                                      "status_raw": "DELINQUENT", "times_listed": 1,
                                      "observed_on": "2025-10-01"}],
    },
    OR: {
        "party": [
            {"party_id": "s0", "raw_name": "TESTOWNER OMEGA SELLER"},
            {"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
            {"party_id": "c1", "raw_name": "TESTOWNER CREDIT LLC", "address_id": "a2"},
            {"party_id": "c2", "raw_name": "TESTOWNER BUYER LLC", "address_id": "a2"},
            {"party_id": "k1", "raw_name": "TESTOWNER LENDER BANK", "address_id": "a2"}],
        "instrument": [
            {"instrument_uid": "d1", "doc_type": "DEED", "recorded_on": "2015-04-01",
             "consideration": 120000},
            {"instrument_uid": "m1", "doc_type": "MORTGAGE", "recorded_on": "2016-05-01",
             "principal_amount": 80000},
            {"instrument_uid": "r1", "doc_type": "RELEASE", "recorded_on": "2023-05-01"},
            {"instrument_uid": "m2", "doc_type": "MORTGAGE", "recorded_on": "2019-07-01",
             "principal_amount": 40000},
            {"instrument_uid": "r2", "doc_type": "RELEASE", "recorded_on": "2025-02-01"},
            {"instrument_uid": "i9", "doc_type": "MECHANICS_LIEN", "recorded_on": "2020-02-01",
             "doc_type_raw": "TEST CLAIM OF LIEN (satisfied)", "principal_amount": 3000},
            {"instrument_uid": "lp2", "doc_type": "LIS_PENDENS", "recorded_on": "2021-01-01"},
            {"instrument_uid": "r3", "doc_type": "RELEASE", "recorded_on": "2022-01-01"},
            {"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2022-03-01",
             "principal_amount": 25000},
            {"instrument_uid": "lp1", "doc_type": "LIS_PENDENS", "recorded_on": "2023-10-01"},
            {"instrument_uid": "a1", "doc_type": "ASSIGNMENT", "recorded_on": "2025-01-10"},
            {"instrument_uid": "m3", "doc_type": "MORTGAGE", "recorded_on": "2025-03-01",
             "principal_amount": 30000}],
        "instrument_party": [
            {"instrument_uid": "d1", "party_id": "s0", "role": "grantor"},
            {"instrument_uid": "d1", "party_id": "d1", "role": "grantee"},
            {"instrument_uid": "m1", "party_id": "d1", "role": "borrower"},
            {"instrument_uid": "m1", "party_id": "k1", "role": "lender"},
            {"instrument_uid": "m2", "party_id": "d1", "role": "borrower"},
            {"instrument_uid": "m3", "party_id": "d1", "role": "borrower"},
            {"instrument_uid": "i1", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i1", "party_id": "c1", "role": "creditor"},
            {"instrument_uid": "a1", "party_id": "c1", "role": "assignor"},
            {"instrument_uid": "a1", "party_id": "c2", "role": "assignee"},
            {"instrument_uid": "lp1", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "lp2", "party_id": "d1", "role": "debtor"}],
        "instrument_parcel": [{"instrument_uid": u, "parcel_uid": PARCEL}
                              for u in ("d1", "m1", "m2", "i9", "lp2", "i1", "lp1", "m3")],
        "instrument_ref": [
            {"from_uid": "r1", "to_uid": "m1", "ref_type": "releases"},
            {"from_uid": "r2", "to_uid": "m2", "ref_type": "releases"},
            {"from_uid": "r3", "to_uid": "lp2", "ref_type": "releases"},
            {"from_uid": "a1", "to_uid": "i1", "ref_type": "assigns"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR},
                    {"address_id": "a2", "line1": "9 ELM TEST ST", **ADDR}],
    },
    XS: {  # a county's excess-funds list: one row per tax sale, the parcel and the excess
        "party": [{"party_id": "x0", "raw_name": "TESTOWNER ALPHA SMITH"}],
        "instrument": [
            {"instrument_uid": "x1", "doc_type": "OTHER", "recorded_on": "2024-02-01",
             "doc_type_raw": "TEST EXCESS FUNDS", "principal_amount": 12000},
            {"instrument_uid": "x2", "doc_type": "OTHER", "recorded_on": "2025-01-01",
             "doc_type_raw": "TEST EXCESS FUNDS", "principal_amount": 900}],
        "instrument_party": [{"instrument_uid": "x1", "party_id": "x0", "role": "other"},
                             {"instrument_uid": "x2", "party_id": "x0", "role": "other"}],
        "instrument_parcel": [{"instrument_uid": "x1", "parcel_uid": PARCEL},
                              {"instrument_uid": "x2", "parcel_uid": PARCEL}],
    },
    CIV: {
        "party": [{"party_id": "p1", "raw_name": "TESTOWNER CREDIT LLC"},
                  {"party_id": "q1", "raw_name": "TESTOWNER ALPHA SMITH"}],
        "court_case": [
            {"case_uid": "k1", "court_id": "test", "case_number_raw": "2023-CA-1",
             "case_type": "CIVIL", "filed_on": "2023-09-01", "status": "OPEN"},
            {"case_uid": "k2", "court_id": "test", "case_number_raw": "2020-CA-2",
             "case_type": "CIVIL", "filed_on": "2020-01-01", "closed_on": "2022-01-01",
             "status": "CLOSED"},
            {"case_uid": "k3", "court_id": "test", "case_number_raw": "2024-CA-3",
             "case_type": "CIVIL", "filed_on": "2024-08-01", "status": "OPEN"},
            {"case_uid": "k4", "court_id": "test", "case_number_raw": "2022-CA-4",
             "case_type": "CIVIL", "filed_on": "2022-05-01", "closed_on": "2024-06-01",
             "status": "CLOSED"}],
        "case_party": [{"case_uid": k, "party_id": p, "role": r}
                       for k in ("k1", "k2", "k3", "k4")
                       for p, r in (("p1", "plaintiff"), ("q1", "defendant"))],
        "docket_entry": [
            {"case_uid": "k1", "entry_no": 1, "entry_date": "2024-03-01",
             "text": "GARNISHEE'S ANSWER"},
            {"case_uid": "k1", "entry_no": 2, "entry_date": "2024-09-01",
             "text": "GARNISHEE'S ANSWER"}],
    },
}  # fmt: skip


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> duckdb.DuckDBPyConnection:
    tmp = tmp_path_factory.mktemp("as_of")
    write_sources(tmp / "lake", WORLD)
    return _index(tmp / "lake", tmp / "i.duckdb")


# Fields piece 14 (the packet for counsel) added; tests/e2e/test_lawyer_packet.py checks them.
DATED_REPORT = ("data_dates", "parcel_source_dates", "freshness_warnings")
DATED_PACKAGE = ("data_dates", "freshness_warnings", "documents_to_order")
PACKET_FIELDS = (("2_who_enforces", "assignment_chain"), ("4_what_defeats", "service_of_process"),
                 ("4_what_defeats", "statutes"), ("7_net", "payoff"))  # fmt: skip
PACKET_GAPS = ("service of process:", "chain of assignments:")  # lines it adds to 6


def _today_outputs(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Every output with no as-of date, the run date replaced by TODAY (and in the claim
    package the fields that count days to the run date dropped), as JSON text values."""
    r = title_report.report(con, PARCEL)
    assert r is not None
    # the data dates (piece 14) change with the run date: they are checked apart, and without
    # them every output is the old one exactly
    for k in DATED_REPORT:
        assert k in r, k
        r.pop(k)
    md = title_report.markdown(r)
    today = r["as_of"]
    r["as_of"] = "TODAY"
    p = claim_package.package(con, f"{OR}:i1")
    assert p is not None
    p["as_of"] = "TODAY"
    p["questions"]["1_owned"].pop("age_days")
    p["questions"]["4_what_defeats"].pop("clock")
    for k in DATED_PACKAGE:
        assert k in p, k
        p.pop(k)
    p["questions"]["6_first_step"] = [x for x in p["questions"]["6_first_step"]
                                      if not x.startswith(PACKET_GAPS)]  # fmt: skip
    for section, k in PACKET_FIELDS:
        assert k in p["questions"][section], k
        p["questions"][section].pop(k)
    out = {
        "stack": forensic.priority_stack(con, PARCEL),
        "stack_lien": forensic.priority_stack(con, PARCEL, "i1"),
        "title_report": r,
        "title_markdown": md.replace(today, "TODAY"),
        "claim_package": p,
    }
    return dict(json.loads(json.dumps(out, default=str, sort_keys=True)))


def test_without_a_date_every_output_is_unchanged(con: duckdb.DuckDBPyConnection) -> None:
    """The stack, the title report and the claim package with no as-of date are exactly what
    the code gave before the as-of cut was added (as_of_today.json was written from it, and
    changed since only where an answer was wrong: a recorded assignment names the holder; or a
    list was added, empty here: lien-order doubts, financing statements, other-interest loans,
    recorders whose numbers are not the roll's)."""
    assert _today_outputs(con) == json.loads(SNAPSHOT.read_text())


def test_the_stack_is_cut_to_the_date(con: duckdb.DuckDBPyConnection) -> None:
    s = forensic.priority_stack(con, PARCEL, "i1", ON)
    docs = {e["instrument_uid"]: e for e in s["encumbrances"]}
    # recorded by the date only: m3 (2025-03-01) is not in the stack
    assert list(docs) == ["m1", "m2", "i9", "lp2", "i1", "lp1"]
    # m1's release (2023-05-01) counts; m2's (2025-02-01) does not, but is shown; i9's
    # '(satisfied)' mark has no date, so it does not count on a past date
    assert {u: e["released"] for u, e in docs.items()} == {
        "m1": True, "m2": False, "i9": False, "lp2": True, "i1": False, "lp1": False}  # fmt: skip
    assert str(docs["m2"]["release_recorded_on"]) == "2025-02-01"
    assert docs["i9"]["release_without_date"] is True
    assert docs["i1"]["assignments"] == []  # the assignment a1 is recorded 2025-01-10
    assert s["mortgages_open"] == {"refs": [f"{OR}:m2"], "principal_known": 40000.0,
                                   "without_amount": 0, "debts": 1,
                                   "principal_papers": 40000.0}  # fmt: skip
    # the value of the latest tax year up to 2024 (2023, from value_history), and no tax
    # delinquency observed by then
    assert (s["value"], s["value_tax_year"], s["value_basis"]) == (150000, 2023, "appraised")
    assert s["tax_delinquencies"] == []
    assert (s["owners_of_record"], s["owners_basis"]) == (1, "snapshot_owners")
    pos = s["position"]
    # senior to i1 on the date: m2 ($40,000) and i9 ($3,000), both open then
    assert (pos["rank"], pos["senior"], pos["junior"]) == (3, ["m2", "i9"], ["lp1"])
    assert pos["equity_behind_lien"] == 107000.0
    assert "error" in forensic.priority_stack(con, PARCEL, "m3", ON)["position"]
    # today: m2 released, m3 recorded, the 2025 value, the delinquency ahead
    now = forensic.priority_stack(con, PARCEL, "i1")
    assert now["position"]["senior"] == [] and "as_of" not in now


def test_title_report_as_of(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    r = title_report.report(con, PARCEL, ON)
    assert r is not None
    assert r["as_of"] == "2024-06-01" and "transaction-time" in r["as_of_rule"]
    assert [e["instrument_uid"] for e in r["encumbrances"]][-1] == "lp1"
    assert r["tax_delinquency"] == []
    assert r["stack_on_as_of"]["mortgages_open"]["refs"] == [f"{OR}:m2"]
    sp = r["suits_pending"]
    assert [x["ref"] for x in sp["lis_pendens"]] == [f"{OR}:lp1"]
    # k1 open; k2 closed before; k3 filed after; k4 closed on the date itself
    assert [c["ref"] for c in sp["court_cases_by_holder_name"]] == [f"{CIV}:k1"]
    assert sp["court_cases_by_holder_name"][0]["holder"] == "TESTOWNER ALPHA SMITH"
    pf = r["preserved_funds"]
    assert [(x["ref"], x["amount"]) for x in pf["surplus_lists"]] == [(f"{XS}:x1", 12000)]
    assert [(g["case_ref"], g["entry_no"], g["event"]) for g in pf["garnishment_answers"]] == [
        (f"{CIV}:k1", 1, "garnishment_answer")]  # fmt: skip
    assert any(x.startswith("registry-of-court deposits") for x in pf["not_loaded"])
    md = title_report.write(r, tmp_path).read_text()
    assert "## Suits pending on 2024-06-01" in md and "## Funds preserved by 2024-06-01" in md
    # each cited ref is followed by the date its source was last read (equity.freshness)
    assert re.search(rf"\| 2019-07-01 \| `{OR}:m2` \[read [^\]]*\] \| MORTGAGE \| \$40,000 \| "
                     r"recorded 2025-02-01, after ", md)  # fmt: skip
    assert "release with no recording date loaded (not counted)" in md
    assert "Garnishment answer in `fl.citrus.civil:k1` entry 1" in md
    assert (tmp_path / f"{PARCEL}_2024-06-01.json").exists()


def test_claim_package_as_of(con: duckdb.DuckDBPyConnection) -> None:
    p = claim_package.package(con, f"{OR}:i1", ON)
    assert p is not None and "transaction-time" in p["as_of_rule"]
    q = p["questions"]
    assert q["2_who_enforces"]["assignments"] == []
    assert [a["ref"] for a in q["2_who_enforces"]["assignments_after_as_of"]] == [f"{OR}:a1"]
    (st,) = q["7_net"]["stack_as_of"]
    assert st["position"]["senior"] == ["m2", "i9"]
    assert st["owners_on_as_of"]["last_deed"]["instrument_uid"] == "d1"
    assert "Recorded after 2024-06-01 (not counted)" in claim_package.markdown(p)
    today = claim_package.package(con, f"{OR}:i1")
    assert today is not None and "as_of_rule" not in today
    assert "stack_as_of" not in today["questions"]["7_net"]


def test_partial_releases_and_renewals_are_cut_to_the_date(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """A partial release or a renewal recorded after the as-of date is not shown on it, and a
    partial release never counts as a release (AS_OF_RELEASE_REFS)."""
    con.begin()
    try:
        con.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on)
            VALUES (?, 'pr0', 'RELEASE', DATE '2024-01-15'),
                   (?, 'pr1', 'RELEASE', DATE '2025-04-01'),
                   (?, 'rn1', 'JUDGMENT_LIEN', DATE '2025-05-01')""", [OR, OR, OR])  # fmt: skip
        con.execute("""INSERT INTO instrument_refs (source_id, from_uid, to_uid, ref_type)
            VALUES (?, 'pr0', 'i1', 'partial_release'), (?, 'pr1', 'i1', 'partial_release'),
                   (?, 'rn1', 'i1', 'extends')""", [OR, OR, OR])  # fmt: skip
        then = {e["instrument_uid"]: e for e in
                forensic.priority_stack(con, PARCEL, "i1", ON)["encumbrances"]}  # fmt: skip
        assert then["i1"]["released"] is False
        assert then["i1"]["partial_releases"] == ["pr0"]
        assert then["i1"]["release_status"] == "partial_release_recorded"
        assert then["i1"]["renewal_links"] == []
        now = {e["instrument_uid"]: e for e in
               forensic.priority_stack(con, PARCEL, "i1")["encumbrances"]}  # fmt: skip
        assert sorted(now["i1"]["partial_releases"]) == ["pr0", "pr1"]
        assert [r["instrument_uid"] for r in now["i1"]["renewal_links"]] == ["rn1"]
    finally:
        con.rollback()
