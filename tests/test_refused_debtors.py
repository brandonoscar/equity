"""A debtor that is really the creditor is refused, and a Louisville tax-sale bill reaches its
parcel by the checked number rule. Invented names and parcel numbers only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import refused, resolve
from tests.test_entities import _write

BILLS = "ky.jefferson.tax_sale_bills"
READ = "ky.jefferson.delinquent_tax_bills"  # the same PDF, its district digits already dropped


@pytest.mark.parametrize(
    ("name", "public"),
    [
        ("CITY OF TESTVILLE", True),
        ("CITY OF TEMPLE", True),
        ("CITY OF TEMPLE, TX", True),
        ("CITY OF FALLS CHURCH", True),
        ("STATE OF TEXAS PERMANENT SCHOOL TRUST", True),
        ("CITY OF TEMPLE MINISTRIES", False),
        ("UNITED STATES OF AMERICA DEPARTMENT OF JUSTICE", True),
        ("UNITED STATES OF AMERICA - DEPT OF THE TREASURY", True),
        ("U.S. OF AMERICA", True),
        ("I.R.S.", True),
        ("CITY & COUNTY OF TESTVILLE", True),
        ("TESTOWNER, BRAVO, INTERNAL REVENUE SERVICE", False),
        ("TESTOWNER BRAVO (INTERNAL REVENUE SERVICE)", False),
        ("TESTOWNER BRAVO - INTERNAL REVENUE SERVICE", False),
        ("TESTOWNER BRAVO OR INTERNAL REVENUE SERVICE", False),
        ("VILLAGE OF TESTVILLE SHOPPING CENTER", False),
        ("STATE OF GRACE SALON", False),
        ("The City of Testville, Kentucky", True),
        ("CITY OF TESTVILLE A MUNICIPAL CORPORATION", True),
        ("City of Cut Bank", True),
        ("TEST COUNTY TREASURER", True),
        ("UNITED STATES OF AMERICA, ET AL", True),
        ("UNITED STATES DEPARTMENT OF THE ARMY", True),
        ("COMMONWEALTH OF KENTUCKY", True),
        ("UNITED STATES STEEL CORPORATION", False),
        ("CITY OF BRIDGES PIZZA LLC", False),
        ("CITY OF LIGHT", False),
        ("STATE OF THE ART GREETING CARD", False),
        ("VILLAGE OF TESTVILLE HOMEOWNERS ASSOCIATION", False),
        ("COMMONWEALTH OF KENTUCKY AS GUARDIAN FOR TESTOWNER ALPHA", False),
        ("TESTOWNER CITY OF", False),
        ("DEPARTMENT OF THE TREASURY - INTERNAL REVENUE SERVICE", True),
        ("TESTOWNER ALPHA and UNITED STATES OF AMERICA (Internal Revenue Service)", False),
        ("TESTOWNER ALPHA, AKA TESTOWNER A The United States, Internal Revenue Service", False),
        ("JANE TESTOWNER TREASURER", False),
        ("TESTOWNER HERON CO C/O CITY OF TESTVILLE TREASURER", False),
        ("TESTOWNER HERON CO % TEST COUNTY TREASURER", False),
        ("CITY OF TESTVILLE C/O TESTOWNER CITY MANAGEMENT INC", True),
        ("VILLAGE OF TESTVILLE L P", False),
        ("VILLAGE OF TESTVILLE PARTNERSHIP", False),
        ("VILLAGE OF TESTVILLE REALTY TRUST", False),
        ("VILLAGE OF TESTVILLE APARTMENT HOLDINGS", False),
        ("TESTOWNER BRAVO / INTERNAL REVENUE SERVICE", False),
        ("TESTOWNER BRAVO, INTERNAL REVENUE SERVICE", False),
        ("DEPARTMENT OF THE TREASURY, INTERNAL REVENUE SERVICE", True),
        ("UNITED STATES OF AMERICA, INTERNAL REVENUE SERVICE", True),
        ("CITY AND COUNTY OF TESTVILLE", True),
        ("U.S.A.", True),
        ("IRS", True),
        # A county by its own name, and the bodies that hold seized land (2026-12-31).
        ("BELL COUNTY", True),
        ("SAN PATRICIO COUNTY TRUSTEE", True),
        ("WILLIAMSON COUNTY TEXAS", True),
        ("WALKER COUNTY IN TRUST ET AL", True),
        ("WALKER COUNTY ETAL IN TRUST", True),
        ("TESTOWNER COUNTY", False),
        ("BELL COUNTY FARM BUREAU", False),
        ("BELL COUNTY WOMEN'S SHELTER", False),
        ("BELL COUNTY INVESTMENTS LLC", False),
        ("SAN PATRICIO COUNTY CO OP", False),
        ("BELL COUNTY TESTVILLE HOMEOWNERS ASSOCIATION", False),
        ("KENT COUNTY REALTY TRUST", False),
        ("TESTVILLE ISD TRUSTEE", True),
        ("TEMPLE ISD", True),
        ("TESTVILLE INDEPENDENT SCHOOL DIST, TRUSTEE", True),
        ("SCHOOL DISTRICT OF TESTVILLE", True),
        ("TESTVILLE SCHOOL DISTRICT EMPLOYEES CLUB", False),
        ("TEST SHORES MUD TRUSTEE", True),
        ("MUD CITY HOLDINGS LTD", False),
        ("TESTVILLE MUD PIES", False),
        ("TEST COUNTY WATER CONTROL & IMPROVEMENT DISTRICT #2", True),
        ("TAX APPRAISAL DISTRICT OF TEST COUNTY TRUSTEE", True),
        ("TESTVILLE METROPOLITAN HOUSING AUTHORITY", True),
        ("TESTVILLE HOUSING AUTHORITY, LLC", False),
        ("TESTVILLE HOUSING AUTHORITY,", False),
        ("TESTOWNER ALPHA & TESTVILLE HOUSING AUTHORITY", False),
        ("TESTOWNER, ALPHA; TESTVILLE HOUSING AUTHORITY", False),
        ("KENT COUNTY LAND REUTILIZATION CORPORATION", True),
        ("KENT COUNTY LAND REUTILIZATION CORP", True),
        ("KENT COUNTY LAND", True),
        ("KENT COUNTY LAND COMPANY", False),
        ("TESTVILLE LAND BANK", True),
        ("FEDERAL LAND BANK", False),
        ("TESTVILLE LANDBANKING PARTNERS", False),
        ("TEXAS DEPARTMENT OF TRANSPORTATION", True),
        ("DEPT OF PUBLIC PROPERTY", True),
        ("DEPARTMENT OF COFFEE", False),
        ("STILLHOUSE VOLUNTEER FIRE DEPARTMENT", False),
        ("TEXAS PARKS & WILDLIFE DEPT", True),
        ("KENT COUNTY COMMRS BOARD OF", True),
        ("KENT COUNTY BOARD OF COUNTY COMMISSIONERS", True),
        ("BOARD OF EDUCATION", True),
        ("BOARD OF TRUSTEES", False),
        ("TESTVILLE TOWNSHIP", True),
        ("VETERANS LAND BOARD", True),
        ("TESTVILLE UNIVERSITY", False),
        ("PARISH TESTOWNER ALPHA", False),
        ("BOROUGH, TESTOWNER & BRAVO", False),
        ("TESTOWNER ALPHA % MIAMI COUNTY TREASURER", False),
    ],
)
def test_a_public_body_is_told_from_a_private_name(name: str, public: bool) -> None:
    row = duckdb.connect().execute(f"SELECT {refused.is_public('$n')}", {"n": name}).fetchone()
    assert row == (public,)


def _party(pid: str, name: str, kind: str, addr: str | None = None) -> dict[str, Any]:
    return {"party_id": pid, "raw_name": name, "party_kind": kind,
            "org_name_norm": name if kind == "org" else None, "address_id": addr}  # fmt: skip


def _run(tmp_path: Path, source: str, debts: dict[str, list[tuple[str, str, str]]],
         lots: dict[str, str]) -> duckdb.DuckDBPyConnection:  # fmt: skip
    """debts: {uid: [(role, name, kind)]}. Every name owns the parcel 21111-<name> at 1 TEST ST,
    where each party is also addressed; lots: {uid: the parcel the debt names}."""
    lake, src, own = tmp_path / "lake", tmp_path / "lake" / source, tmp_path / "lake" / "zz.p"
    addr = {"address_id": "a", "line1": "1 TEST ST", "city": "TESTVILLE", "state": "KY",
            "zip5": "00001"}  # fmt: skip
    who = {(n, k) for rows in debts.values() for _, n, k in rows}
    _write(src / "address" / "1.parquet", [addr])
    _write(src / "party" / "1.parquet", [_party(n, n, k, "a") for n, k in sorted(who)])
    _write(src / "instrument" / "1.parquet", [
        {"instrument_uid": u, "source_id": source, "doc_type": "TAX_LIEN_STATE",
         "doc_type_raw": "BILL", "recorded_on": "2026-01-02", "principal_amount": 500.0,
         "jurisdiction": "21111"} for u in debts])  # fmt: skip
    _write(src / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": n, "role": r}
        for u, rows in debts.items() for r, n, _ in rows])  # fmt: skip
    if lots:
        _write(src / "instrument_parcel" / "1.parquet", [
            {"instrument_uid": u, "parcel_uid": p} for u, p in lots.items()])  # fmt: skip
    _write(own / "address" / "1.parquet", [{**addr, "address_id": "oa"}])
    _write(own / "party" / "1.parquet", [_party(f"o:{n}", n, k, "oa") for n, k in sorted(who)])
    parcels = [f"21111-{n}" for n, _ in sorted(who)] + ["21111-000000000012"]
    _write(own / "parcel" / "1.parquet",
           [{"parcel_uid": p, "situs_address_id": "oa"} for p in parcels])  # fmt: skip
    _write(own / "owner_snapshot" / "1.parquet", [
        {"parcel_uid": f"21111-{n}", "party_id": f"o:{n}", "source_id": "zz.p"}
        for n, _ in sorted(who)])  # fmt: skip
    resolve.run(lake, tmp_path / "out", [source], ["zz.p"], parcel_on_lien=True)
    con = duckdb.connect()
    for t in ("matches", "claims", "refused_debtors"):
        con.execute(f"CREATE VIEW {t} AS FROM '{(tmp_path / 'out' / t).as_posix()}.parquet'")
    return con


def test_a_debtor_the_source_calls_a_person_is_kept_whatever_the_name(tmp_path: Path) -> None:
    con = _run(tmp_path, "zz.liens", {
        "p": [("debtor", "BELL COUNTY", "person")], "o": [("debtor", "BELL COUNTY TRUSTEE", "org")],
    }, {})  # fmt: skip
    got = con.execute("SELECT instrument_uid, reason FROM refused_debtors").fetchall()
    assert got == [("o", "government")]


def test_the_creditor_named_as_debtor_is_refused_and_the_other_debtor_stays(
    tmp_path: Path,
) -> None:
    con = _run(tmp_path, "zz.liens", {
        "city": [("debtor", "CITY OF TESTVILLE", "org")],
        "both": [("debtor", "CITY OF TESTVILLE", "org"), ("debtor", "TESTOWNER ALPHA", "person")],
        "own": [("debtor", "TESTLENDER GROUP", "org"), ("creditor", "TESTLENDER GROUP", "org"),
                ("debtor", "TESTOWNER BRAVO", "person")],
        "pizza": [("debtor", "CITY OF BRIDGES PIZZA LLC", "org")],
    }, {})  # fmt: skip
    hits = con.execute("SELECT DISTINCT instrument_uid, debtor_party_id FROM matches "
                       "WHERE decision = 'auto' ORDER BY 1").fetchall()  # fmt: skip
    assert hits == [("both", "TESTOWNER ALPHA"), ("own", "TESTOWNER BRAVO"),
                    ("pizza", "CITY OF BRIDGES PIZZA LLC")]  # fmt: skip
    assert con.execute(
        "SELECT instrument_uid, raw_name, reason FROM refused_debtors ORDER BY 1"
    ).fetchall() == [
        ("both", "CITY OF TESTVILLE", "government"),
        ("city", "CITY OF TESTVILLE", "government"),
        ("own", "TESTLENDER GROUP", "own_creditor"),
    ]


def test_a_louisville_tax_sale_bill_reaches_its_parcel(tmp_path: Path) -> None:
    """The bill prints two district digits before the roll's 12."""
    con = _run(tmp_path, BILLS, {"bill": [("debtor", "TESTOWNER CHARLIE", "person")]},
               {"bill": "21111-07000000000012"})  # fmt: skip
    assert ("bill", "21111-000000000012", "auto") in con.execute(
        "SELECT instrument_uid, parcel_uid, decision FROM matches WHERE rule_id = "
        "'lien_names_parcel'").fetchall()  # fmt: skip


def test_kentucky_reads_the_parcel_a_lien_names() -> None:
    assert resolve.STATES["KY"]["parcel_on_lien"] is True
    # One of the two lists read from the Clerk's PDF, or each bill is counted twice.
    assert {BILLS, READ} & set(resolve.STATES["KY"]["debtors"]) == {READ}


def test_a_relative_or_a_namesake_company_is_not_the_creditor(tmp_path: Path) -> None:
    con = _run(tmp_path, "zz.liens", {
        "father": [("debtor", "TESTOWNER DELTA", "person"),
                   ("creditor", "TESTOWNER DELTA JR", "person")],
        "firm": [("debtor", "TESTOWNER ECHO", "person"),
                 ("creditor", "TESTOWNER ECHO & CO", "org")],
        "same": [("debtor", "TESTOWNER GOLF JR", "person"),
                 ("creditor", "TESTOWNER GOLF JR", "person")],
        # a company the source calls a person is still its own creditor
        "samefirm": [("debtor", "TESTLENDER INDIA CO", "person"),
                     ("creditor", "TESTLENDER INDIA CO", "person")],
    }, {})  # fmt: skip
    assert con.execute("SELECT instrument_uid FROM refused_debtors ORDER BY 1").fetchall() == [
        ("same",), ("samefirm",)]  # fmt: skip


def test_a_plaintiff_who_lost_and_owes_the_judgment_stays_a_debtor() -> None:
    """A judgment for costs against the plaintiff: the docket names the creditor, who is the
    defendant. Only a case that names no creditor has its plaintiff read as one."""
    con = duckdb.connect()
    con.execute("CREATE MACRO name_key(n) AS upper(n); CREATE MACRO suffix_key(n) AS ''; "
                "CREATE MACRO name_words(k) AS len(string_split(k, ' ')); "
                "CREATE MACRO suffix_conflict(a, b) AS a <> '' AND b <> '' AND a <> b")  # fmt: skip
    con.execute("CREATE TEMP TABLE d_ip (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR)")
    con.execute("CREATE TEMP TABLE d_party (party_id VARCHAR, raw_name VARCHAR)")
    con.execute("CREATE TEMP TABLE c_judg AS FROM (VALUES ('lost', 'c1'), ('own', 'c2'), "
                "('none', 'c3'), ('cross', 'c4')) t(judgment_uid, case_uid)")  # fmt: skip
    con.execute("CREATE TEMP TABLE c_party AS FROM (VALUES ('p', 'TESTOWNER ALPHA'), "
                "('x', 'TESTLENDER BRAVO')) t(party_id, raw_name)")  # fmt: skip
    con.execute("CREATE TEMP TABLE c_cp AS FROM (VALUES ('c1', 'p', 'plaintiff'), "
                "('c1', 'x', 'defendant'), ('c1', 'x', 'creditor'), ('c1', 'p', 'debtor'), "
                "('c2', 'p', 'creditor'), ('c2', 'p', 'debtor'), "
                "('c3', 'p', 'plaintiff'), ('c3', 'p', 'defendant'), "
                "('c4', 'p', 'creditor'), ('c4', 'x', 'creditor'), ('c4', 'p', 'debtor')) "
                "t(case_uid, party_id, role)")  # fmt: skip
    # a case with a judgment each way: this one is held by the other side
    con.execute("CREATE TEMP TABLE c_holder AS SELECT 'cross' AS claim_uid, "
                "'x' AS holder_party_id")  # fmt: skip
    con.execute("CREATE TEMP TABLE debtors AS SELECT j.judgment_uid AS instrument_uid, "
                "'p' AS party_id, 's' AS source_id, 'TESTOWNER ALPHA' AS raw_name, "
                "'person' AS party_kind, name_key('TESTOWNER ALPHA') AS name_key, "
                "suffix_key('TESTOWNER ALPHA') AS suffix_key FROM c_judg j")  # fmt: skip
    refused.refuse(con)
    kept = con.execute("SELECT instrument_uid FROM debtors ORDER BY 1").fetchall()
    assert kept == [("cross",), ("lost",)]
    left = con.execute("SELECT instrument_uid, reason FROM refused_debtors ORDER BY 1").fetchall()
    assert left == [("none", "own_creditor"), ("own", "own_creditor")]
