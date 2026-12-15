"""Every obligor on a court judgment (judgment_obligor, P23): shown where judgments are shown
(court_judgments' obligors, search --show's cases), a release of one defendant ("SATISFACTION
OF JUDGMENT AS TO <name> ONLY") keeps the judgment on the list and marks that obligor only,
and several judgments of one creditor against one debtor are listed together, each counted
once (v_creditor_debtor_judgments)."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import search
from tests.e2e.test_judgments import CIV, COURT, ZIP
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources


def _world() -> dict[str, dict[str, list[dict[str, Any]]]]:
    w = copy.deepcopy(COURT)
    owners, civ = w["fl.testcounty.parcels"], w[CIV]
    owners["party"].append({"party_id": "o7", "raw_name": "TESTOWNER INDIA KANE",
                            "address_id": "a7"})  # fmt: skip
    owners["owner_snapshot"].append({"party_id": "o7", "parcel_uid": "12017-0007"})
    owners["parcel"].append({"parcel_uid": "12017-0007", "jurisdiction": "12017",
                             "situs_address_id": "a7"})  # fmt: skip
    owners["parcel_assessment"].append({"parcel_uid": "12017-0007", "tax_year": 2025,
                                        "appraised_total": 150000})  # fmt: skip
    owners["address"].append({"address_id": "a7", "line1": "7 ELM TEST ST", "zip5": "34457",
                              **ZIP})  # fmt: skip
    civ["party"] += [
        {"party_id": "d7", "raw_name": "TESTOWNER INDIA KANE", "address_id": "a7"},
        {"party_id": "d8", "raw_name": "TESTOWNER JULIET MOSS"},
        {"party_id": "d9", "raw_name": "TESTOWNER INDIA KANE"},  # the same name, a later case
    ]
    civ["address"].append({"address_id": "a7", "line1": "7 ELM TEST ST", "zip5": "34457",
                           **ZIP})  # fmt: skip
    civ["court_case"] += [{"case_uid": c, "case_number_raw": f"2024-CC-{c}",
                           "court_id": "fl.test.civil", "filed_on": "2024-01-10"}
                          for c in ("c7", "c8")]  # fmt: skip
    civ["case_party"] += [
        {"case_uid": "c7", "party_id": "p1", "role": "plaintiff"},
        {"case_uid": "c7", "party_id": "d7", "role": "defendant"},
        {"case_uid": "c7", "party_id": "d8", "role": "defendant"},
        {"case_uid": "c8", "party_id": "p1", "role": "plaintiff"},
        {"case_uid": "c8", "party_id": "d9", "role": "defendant"},
    ]
    civ["judgment"] += [
        {"judgment_uid": "j7", "case_uid": "c7", "entered_on": "2024-06-07", "principal": 8000,
         "judgment_type": "default"},
        {"judgment_uid": "j8", "case_uid": "c8", "entered_on": "2025-03-01", "principal": 2000,
         "judgment_type": "default"},
    ]  # fmt: skip
    civ["judgment_obligor"] = [
        {"judgment_uid": "j7", "party_id": "d7"},
        {"judgment_uid": "j7", "party_id": "d8"},
        {"judgment_uid": "j8", "party_id": "d9"},
    ]
    civ["docket_entry"].append({"case_uid": "c7", "entry_no": 4, "entry_date": "2025-02-01",
                                "text": "SATISFACTION OF JUDGMENT AS TO TESTOWNER JULIET "
                                        "MOSS ONLY"})  # fmt: skip
    return w


@pytest.fixture
def court(tmp_path: Path) -> Any:
    from equity.court_judgments import store_court_judgments

    write_sources(tmp_path / "lake", _world())
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    store_court_judgments(con)
    return con


def test_every_obligor_is_shown_and_one_release_keeps_the_judgment(court: Any) -> None:
    rows = {r["judgment_ref"]: r for r in search.judgments(court, "FL", grades=("A", "B", "C"))}
    c7 = rows[f"{CIV}:c7"]  # partly satisfied: still on the list
    assert c7["satisfied_on"] is None and c7["partial_satisfied_on"] == date(2025, 2, 1)
    assert c7["obligor_count"] == 2
    got = {o["name"]: (o["role"], o["liability"], o["released_on"]) for o in c7["obligors"]}
    assert got == {
        "TESTOWNER INDIA KANE": ("principal", "unknown", None),
        "TESTOWNER JULIET MOSS": ("principal", "unknown", date(2025, 2, 1)),
    }
    assert search.obligor_text(c7["obligors"][1]).startswith(
        "TESTOWNER JULIET MOSS (principal, liability unknown, released 2025-02-01)"
    )
    # a source that wrote no obligor rows: the debtor side, role not recorded
    (c1,) = [o for o in rows[f"{CIV}:c1"]["obligors"]]
    assert (c1["name"], c1["role"]) == ("TESTOWNER ALPHA SMITH", None)
    # a full satisfaction still hides the judgment
    assert f"{CIV}:c5" not in rows
    e = search.show(court, f"{CIV}:d7")
    assert e is not None
    (case,) = [c for c in e.cases if c["case_uid"] == "c7"]
    assert sorted((o["name"], o["role"], o["judgment_ref"]) for o in case["obligors"]) == [
        ("TESTOWNER INDIA KANE", "principal", f"{CIV}:j7"),
        ("TESTOWNER JULIET MOSS", "principal", f"{CIV}:j7")]  # fmt: skip


def test_judgments_of_one_creditor_against_one_debtor_counted_once(court: Any) -> None:
    sql = ("SELECT * FROM v_creditor_debtor_judgments "
           "WHERE debtor_key = name_key('TESTOWNER INDIA KANE')")  # fmt: skip
    cur = court.execute(sql)
    cols = [d[0] for d in cur.description]
    (row,) = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    assert row["creditor_key"] == court.execute("SELECT name_key('TESTOWNER CREDIT LLC')"
                                                ).fetchone()[0]  # fmt: skip
    assert (row["judgment_count"], row["case_count"], float(row["total_amount"])) == (2, 2, 10000)
    assert [j["judgment_ref"] for j in row["judgments"]] == [f"{CIV}:j7", f"{CIV}:j8"]
    # a source with no obligor rows falls back to the case's defendants (default judgment)
    (alpha,) = court.execute(
        "SELECT judgment_count, total_amount::DOUBLE FROM v_creditor_debtor_judgments "
        "WHERE debtor_key = name_key('TESTOWNER ALPHA SMITH')"
    ).fetchall()
    assert alpha == (1, 30000.0)
    obl = court.execute("SELECT raw_name, obligors, case_uid FROM v_judgment_obligors "
                        "WHERE judgment_uid = 'j7' ORDER BY raw_name").fetchall()  # fmt: skip
    assert obl == [("TESTOWNER INDIA KANE", 2, "c7"), ("TESTOWNER JULIET MOSS", 2, "c7")]


def test_claim_package_names_each_obligors_printed_role(court: Any) -> None:
    from equity import claim_package as cp

    p = cp.package(court, f"{CIV}:c7")
    assert p is not None
    whom = {o["name"]: o for o in p["questions"]["3_against_whom"]["obligors"]}
    moss = whom["TESTOWNER JULIET MOSS"]
    assert (moss["obligor_role"], moss["liability"]) == ("principal", "unknown")
    assert moss["released_on"] == date(2025, 2, 1)
    assert whom["TESTOWNER INDIA KANE"].get("released_on") is None
    assert "owes as principal, liability unknown, released 2025-02-01" in cp.markdown(p)
    defeats = p["questions"]["4_what_defeats"]
    assert defeats["satisfied_on"] is None and defeats["partial_satisfied_on"] == date(2025, 2, 1)
