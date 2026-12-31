"""One line per creditor from a county court's own judgments (synthetic data only)."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import creditor_contacts as cc
from equity.big_creditors import BigCreditors
from equity.intake_screen import org_key

COURT, REGISTRY = "ny.westchester.civil_judgments", "ny.sos.business"
SEEN = "TIMESTAMPTZ '2026-12-01'"


def _put(lake: Path, source: str, table: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({cols})")
    if rows:
        con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
    now = "" if table == "address" else ", NULL::TIMESTAMPTZ AS superseded_at"
    con.execute(f"COPY (SELECT *{now} FROM t) TO '{folder / 'p.parquet'}' (FORMAT parquet)")


def _court(lake: Path, claims: list[dict[str, Any]], court: str = COURT) -> None:
    """Each claim: creditor, case, amount, and optionally day, event, paid, status, debtors,
    company, type, filing, others (more creditors)."""
    j, h, o, p, e, c = [], [], [], [], [], {}
    for i, x in enumerate(claims):
        uid = f"j{i}"
        case = x.get("case", f"c{i}")
        j.append((uid, case, x.get("day", "2024-01-02"), x.get("amount"), x.get("type", "money"),
                  "2026-12-01"))  # fmt: skip
        h.append((uid, f"h{i}"))
        p.append((f"h{i}", x["creditor"], "org"))
        for k, name in enumerate(x.get("others", [])):
            h.append((uid, f"x{i}{k}"))
            p.append((f"x{i}{k}", name, "org"))
        for k, name in enumerate(x.get("debtors", [f"TESTOWNER {i}"])):
            o.append((uid, f"o{i}{k}"))
            p.append((f"o{i}{k}", name, "org" if x.get("company") or "BANK" in name else "unknown"))
        if x.get("event"):
            e.append((uid, x["event"], x.get("day", "2024-01-02"), x.get("paid")))
        if case:
            c[case] = (x.get("status"), x.get("filing"))
    _put(lake, court, "judgment", "judgment_uid VARCHAR, case_uid VARCHAR, entered_on DATE, "
         "principal DECIMAL(14,2), judgment_type VARCHAR, retrieved_at TIMESTAMPTZ", j)  # fmt: skip
    _put(lake, court, "claim_holder", "claim_uid VARCHAR, holder_party_id VARCHAR", h)
    _put(lake, court, "judgment_obligor", "judgment_uid VARCHAR, party_id VARCHAR", o)
    _put(lake, court, "party", "party_id VARCHAR, raw_name VARCHAR, party_kind VARCHAR", p)
    _put(lake, court, "court_case", "case_uid VARCHAR, status VARCHAR, case_type VARCHAR",
         [(k, *v) for k, v in c.items()])  # fmt: skip
    if e:
        _put(lake, court, "judgment_event", "judgment_uid VARCHAR, event VARCHAR, event_date DATE, "
             "amount DECIMAL(14,2)", e)  # fmt: skip


def _registry(lake: Path, companies: list[dict[str, Any]], source: str = REGISTRY) -> None:
    b, r, p, a = [], [], [], []
    for i, x in enumerate(companies):
        b.append((f"s{i}", x["name"], x.get("status", "Active")))
        for k, (role, title, who) in enumerate(x.get("roles", [])):
            r.append((f"s{i}", f"p{i}{k}", role, title))
            p.append((f"p{i}{k}", who, f"a{i}{k}"))
            a.append((f"a{i}{k}", "1 TEST ST", None, "TESTVILLE", "NY", "10001"))
    _put(lake, source, "business", "sos_id VARCHAR, name VARCHAR, status VARCHAR", b)
    _put(lake, source, "business_role",
         "sos_id VARCHAR, party_id VARCHAR, role VARCHAR, title VARCHAR", r)  # fmt: skip
    _put(lake, source, "party", "party_id VARCHAR, raw_name VARCHAR, address_id VARCHAR", p)
    _put(lake, source, "address", "address_id VARCHAR, line1 VARCHAR, line2 VARCHAR, "
         "city VARCHAR, state VARCHAR, zip5 VARCHAR", a)  # fmt: skip


def _rows(lake: Path, **kw: Any) -> dict[str, dict[str, Any]]:
    con = duckdb.connect()
    county = kw.pop("county", cc.COUNTIES["westchester_ny"])
    return {r["creditor"]: r for r in cc.portfolios(con, cc.reader(con, lake), county, **kw)}


def test_a_judgment_against_several_debtors_is_counted_once(tmp_path: Path) -> None:
    ten = {"creditor": "TEST SUPPLY INC", "case": "c1", "amount": 1000}
    _court(tmp_path, [ten, ten, ten, {**ten, "amount": 250}, {**ten, "case": "c2"}])
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert (row["judgments"], row["total"]) == (3, Decimal(2250))


DAUPHIN = cc.County(COURT, REGISTRY, False)  # a court that prints a judgment's amount again
BUTLER = cc.County(COURT, REGISTRY, False, writ_dockets=True)


def test_an_amount_printed_again_is_the_same_judgment(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "case": "c1", "debtors": ["TESTOWNER A"]}
    _court(tmp_path, [{**c, "amount": 1000, "day": "2023-01-01"},
                      {**c, "amount": 1090, "day": "2024-01-01"},
                      {**c, "amount": 1090, "day": "2024-01-01", "debtors": ["TESTOWNER B"]},
                      {**c, "amount": 40, "debtors": ["TESTOWNER C"]}])  # fmt: skip
    for county in (DAUPHIN, cc.COUNTIES["westchester_ny"]):  # within a tenth: the same either way
        row = _rows(tmp_path, county=county)["TEST SUPPLY INC"]
        assert (row["judgments"], row["total"], row["amounts_differ"]) == (2, Decimal(1130), 0)
        assert str(row["first_entered"]) == "2023-01-01"


def test_amounts_far_apart_are_separate_only_where_the_court_dockets_each(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "case": "c1", "debtors": ["TESTOWNER A"]}
    _court(tmp_path, [{**c, "amount": n} for n in (12_000, 180_000, 180_000, 240_000)])
    each = _rows(tmp_path)["TEST SUPPLY INC"]
    assert (each["judgments"], each["total"], each["amounts_differ"]) == (3, 432_000, 0)
    again = _rows(tmp_path, county=DAUPHIN)["TEST SUPPLY INC"]
    assert (again["judgments"], again["total"], again["amounts_differ"]) == (1, 240_000, 1)
    assert "read those dockets" in again["check"]


def test_one_debt_on_two_dockets_is_counted_once(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": "22633.46", "debtors": ["TESTOWNER A"]}
    fine = {"creditor": "TESTVILLE CITY OF", "amount": "700.50", "debtors": ["TESTOWNER A"]}
    fee = {"creditor": "TEST AMBULANCE INC", "amount": "115.80", "debtors": ["TESTOWNER A"]}
    award = {"creditor": "TEST ARBITRATION PC", "amount": "812.40", "debtors": ["TEST INS CO"]}
    paid = {"creditor": "OTHER FUNDING LLC", "amount": 9000, "debtors": ["TESTOWNER A"]}
    _court(tmp_path, [
        {**c, "day": "2005-05-01"}, {**c, "day": "2025-05-01", "filing": "Adverse Revival"},
        {**c, "debtors": ["TESTOWNER B"]},  # the guarantor
        {**c, "amount": "22633.47"}, {**c, "amount": 9000},
        {**c, "amount": 9000, "debtors": ["TESTOWNER B"]},  # round: may be another debt
        fine, fine, fee, fee, {**fee, "amount": 2000}, {**fee, "amount": 2000},
        award, award, award, award,
        paid, {**paid, "event": "satisfied"},
    ])  # fmt: skip
    rows = _rows(tmp_path)
    supply = rows["TEST SUPPLY INC"]
    assert (supply["judgments"], supply["open_on_record"], supply["on_two_dockets"]) == (4, 4, 1)
    assert str(supply["first_entered"]) == "2005-05-01"
    assert rows["TESTVILLE CITY OF"]["judgments"] == 2  # two fines
    assert rows["TEST AMBULANCE INC"]["judgments"] == 4  # small or round amounts repeat
    assert rows["TEST ARBITRATION PC"]["judgments"] == 4  # one standard fee, four awards
    other = rows["OTHER FUNDING LLC"]
    assert (other["judgments"], other["unclear"], other["open_on_record"]) == (1, 1, 0)


def test_what_a_garnished_bank_held_is_not_the_amount(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "case": "c1"}
    bank = {**c, "debtors": ["TEST SAVINGS BANK"]}
    _court(tmp_path, [{**c, "amount": 9000, "day": "2023-01-01", "debtors": ["TESTOWNER A"]},
                      {**bank, "amount": 9000, "day": "2023-02-01"},
                      {**bank, "amount": 15, "day": "2024-01-01",
                       "debtors": ["TEST SAVINGS BANK"]}])  # fmt: skip
    row = _rows(tmp_path, county=DAUPHIN)["TEST SUPPLY INC"]
    assert (row["judgments"], row["total"]) == (1, 9000)


def test_a_writ_that_cites_a_listed_docket_is_dropped(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 1000}
    writ = {**c, "filing": "Praecipe for Writ of Execution"}
    other = {**writ, "creditor": "OTHER FUNDING LLC"}
    _court(tmp_path, [
        {**c, "case": "pa.butler:CP-2021-21454", "debtors": ["TESTOWNER A"]},
        {**c, "case": "pa.butler:2016-02152", "debtors": ["TESTOWNER B"]},
        {**writ, "case": "pa.butler:2022-30001", "debtors": ["TESTOWNR A CP 21 21454"]},
        {**writ, "case": "pa.butler:2022-30002", "debtors": ["TESTOWNR B CP 16 2152 ET AL"]},
        {**other, "case": "pa.butler:2022-30003", "debtors": ["TESTOWNER C CP 99 21000"]},
        {**other, "case": "pa.butler:2022-30004", "debtors": ["TESTWNER C CP 99 21000"]},
        {**other, "case": "pa.butler:2022-30005", "debtors": ["TESTOWNR A CP 21 21454"]},
    ])  # fmt: skip
    rows = _rows(tmp_path, county=BUTLER)
    assert rows["TEST SUPPLY INC"]["judgments"] == 2
    funding = rows["OTHER FUNDING LLC"]
    assert funding["open_on_record"] == 1  # two writs on one docket that is not on the list
    assert funding["unclear"] == 1  # the docket it cites is another creditor's: who holds it now?


def test_a_printed_creditor_that_is_not_one_is_left_out(tmp_path: Path) -> None:
    _court(tmp_path, [
        {"creditor": "TEST METALS INC", "amount": 5, "debtors": ["TEST METALS, INC."]},
        {"creditor": "TESTOWNER, ANN", "amount": 5, "filing": "Federal Tax Lien"},
        {"creditor": "UNITED STATES", "amount": 5, "filing": "Federal Tax Lien"},
    ])  # fmt: skip
    assert set(_rows(tmp_path)) == {"UNITED STATES"}


def test_a_writ_on_its_own_docket_is_not_another_judgment(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 1000, "debtors": ["TESTOWNER A"]}
    writ = {**c, "amount": 1050, "filing": "Writ of Execution"}
    lone = {**writ, "debtors": ["TESTOWNER B"]}
    early = {**lone, "day": "2020-01-01", "amount": 7}
    _court(tmp_path, [{**c, "filing": "Judgment"}, writ, writ, early, {**lone, "amount": 9}])
    row = _rows(tmp_path, county=BUTLER)["TEST SUPPLY INC"]
    assert (row["judgments"], row["total"]) == (2, Decimal(1009))  # the lone writ, its latest
    assert _rows(tmp_path)["TEST SUPPLY INC"]["judgments"] == 5  # a court without writ dockets


def test_filings_that_are_no_debt_are_left_out(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": "TESTOWNER, ANN", "filing": "Resume Prior Name"},
                      {"creditor": "TEST SUPPLY INC", "filing": "Waiver of Liens"},
                      {"creditor": "TESTOWNER, BO", "filing": "Appointment of Master (Pre Decree)",
                       "amount": 50}])  # fmt: skip
    assert set(_rows(tmp_path)) == {"TESTOWNER, BO"}


@pytest.mark.parametrize(("filing", "state"), [
    ("Satisfaction", "unclear"), ("Authority to Satisfy and/or Remove", "unclear"),
    ("Release from Lien of Judgment", "unclear"), ("Praecipe to Discontinue", "unclear"),
    ("Bankruptcy Order Avoiding Judgment", "unclear"),
    ("Praecipe for Assignment of Judgment", "unclear"),
    ("Praecipe for Partial Satisfaction", "open_on_record"), ("Judgment", "open_on_record"),
])  # fmt: skip
def test_the_latest_filing_can_put_it_in_doubt(tmp_path: Path, filing: str, state: str) -> None:
    _court(tmp_path, [{"creditor": "TEST SUPPLY INC", "amount": 5, "filing": filing}])
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert row[state] == row["judgments"] == 1
    assert row["assigned_away"] == ("Assignment" in filing)


def test_a_contractors_lien_claim_is_no_judgment(tmp_path: Path) -> None:
    c = {"creditor": "TEST PAVING INC", "amount": 9000}
    _court(tmp_path, [{**c, "case": "2024-CV-1-ML", "filing": "Mechanics Lien"},
                      {**c, "case": "2024-CV-2-ML", "filing": "Judgment - Default"}])  # fmt: skip
    assert _rows(tmp_path, county=DAUPHIN)["TEST PAVING INC"]["judgments"] == 1


def test_a_bond_and_its_fee_repeat_against_other_people(tmp_path: Path) -> None:
    c = {"creditor": "TEST SURETY INC", "amount": 50_225}
    _court(tmp_path, [{**c, "debtors": ["TESTOWNER A"]}, {**c, "debtors": ["TESTOWNER B"]}])
    assert _rows(tmp_path)["TEST SURETY INC"]["judgments"] == 2


def test_what_a_garnishee_holds_is_not_the_judgment(tmp_path: Path) -> None:
    c = {"creditor": "TEST FUNDING LLC", "case": "1"}
    _court(tmp_path, [
        {**c, "amount": 8000, "debtors": ["TESTOWNER A"], "entered": "2020-01-01"},
        {**c, "amount": 12, "debtors": ["TEST FCU - GARNISHEE"], "entered": "2021-01-01"},
    ])  # fmt: skip
    row = _rows(tmp_path, county=DAUPHIN)["TEST FUNDING LLC"]
    assert (row["judgments"], row["open_on_record_total"]) == (1, Decimal(8000))


def test_ejectments_are_no_debt_and_foreclosures_are_flagged(tmp_path: Path) -> None:
    c = {"creditor": "TEST LOAN SERVICING LLC", "filing": "Civil: Real Property"}
    _court(tmp_path, [{**c, "case": "2024-CV-1-EJ"}, {**c, "case": "2024-CV-2-EJ", "amount": 80},
                      {**c, "case": "2024-CV-3-MF", "amount": 90_000}])  # fmt: skip
    row = _rows(tmp_path, county=DAUPHIN)["TEST LOAN SERVICING LLC"]
    assert (row["open_on_record"], row["foreclosures"]) == (2, 1)
    assert "1 open are mortgage foreclosures" in row["check"]


def test_a_surname_first_is_a_person_unless_a_company_has_the_name(tmp_path: Path) -> None:
    names = ["GUTIERREZ XYLOPHA", "CHAMBERS KNOLL", "WARD TESTVEST", "ZZYQ XYLOPHA"]
    _court(tmp_path, [{"creditor": n, "amount": 5} for n in names])
    _registry(tmp_path, [{"name": "WARD TESTVEST INC"}])
    kinds = {n: r["kind"] for n, r in _matched(tmp_path).items()}
    assert [kinds[n] for n in names] == ["person", "can't tell", "business", "can't tell"]
    dauphin = cc.County(COURT, REGISTRY, False, commas=True)  # there a person has a comma
    assert _matched(tmp_path, dauphin)["GUTIERREZ XYLOPHA"]["kind"] == "can't tell"


def test_part_payments_come_off_what_is_open(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 100, "event": "partial_satisfaction"}
    _court(tmp_path, [{**c, "paid": 30}, {**c, "paid": 100}, {**c, "paid": None}])
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert (row["total"], row["open_on_record"], row["open_on_record_total"]) == (300, 2, 170)
    assert row["unclear"] == 1  # all of it paid, no satisfaction printed


def test_two_creditors_on_one_judgment_are_flagged(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": "TEST TRUST 2014", "amount": 9, "others": ["TEST CORP"]}])
    rows = _rows(tmp_path)
    assert rows["TEST CORP"]["held_with_others"] == 1
    assert "both lines" in rows["TEST TRUST 2014"]["check"]


def test_a_garnished_bank_is_no_company_debtor(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 100}
    _court(tmp_path, [{**c, "debtors": ["TESTOWNER, ANN", "TEST SAVINGS BANK"]},
                      {**c, "debtors": ["TEST SAVINGS BANK"]}])  # fmt: skip
    assert _rows(tmp_path)["TEST SUPPLY INC"]["open_against_companies"] == 1


def test_huge_amounts_and_shared_bank_names_are_flagged(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": "TEST&BO BANK", "amount": 25_000_000}])
    big = BigCreditors(shared_keys={org_key("TEST&BO BANK"): "Testone"})
    check = _rows(tmp_path, big=big)["TEST&BO BANK"]["check"]
    assert "$25,000,000" in check and "both use this name" in check


def test_odd_names_do_not_stop_the_run(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": n, "amount": 1} for n in ("...", "---", "." * 35)])
    _registry(tmp_path, [{"name": "TEST SUPPLY INC"}])
    assert len(_matched(tmp_path)) == 3
    assert cc.creditor_name("TEST" + " ;" * 40_000)


def test_a_row_without_an_amount_adds_nothing_to_a_case_that_has_one(tmp_path: Path) -> None:
    one = {"creditor": "TEST SUPPLY INC", "case": "c1"}
    _court(tmp_path, [{**one, "amount": 900}, one, {**one, "amount": 0},
                      {"creditor": "TEST SUPPLY INC", "case": "c2"}])  # fmt: skip
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert (row["judgments"], row["total"], row["no_amount"]) == (2, Decimal(900), 1)


def test_open_unclear_and_ended_are_kept_apart(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 100}
    _court(tmp_path, [
        {**c, "case": "open"}, {**c, "case": "paid", "event": "satisfied"},
        {**c, "case": "gone", "event": "vacated"},
        {**c, "case": "part", "event": "partial_satisfaction"},
        {**c, "case": "closed", "status": "Closed"},
        {**c, "case": "one", "event": "satisfied"}, {**c, "case": "one"},
    ])  # fmt: skip
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert (row["open_on_record"], row["unclear"], row["ended"]) == (2, 2, 2)
    assert (row["judgments"], row["share_open"], row["open_on_record_total"]) == (6, 0.333, 200)


def test_a_court_that_prints_no_endings_gets_no_open_share(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": "TEST SUPPLY INC", "amount": 100}])
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert row["share_open"] is None and "may be paid" in row["check"]


def test_only_money_judgments_and_past_days_count(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 100}
    _court(tmp_path, [{**c, "type": "other"}, {**c, "day": "3036-01-21"},
                      {**c, "day": "2020-05-05"}])  # fmt: skip
    row = _rows(tmp_path)["TEST SUPPLY INC"]
    assert row["judgments"] == 2
    assert str(row["first_entered"]) == str(row["last_entered"]) == "2020-05-05"


def test_company_debtors_only(tmp_path: Path) -> None:
    c = {"creditor": "TEST SUPPLY INC", "amount": 100}
    _court(tmp_path, [c, {**c, "company": True}, {"creditor": "OTHER FUNDING LLC", "amount": 5}])
    assert _rows(tmp_path)["TEST SUPPLY INC"]["open_against_companies"] == 1
    only = _rows(tmp_path, company_debtors=True)
    assert set(only) == {"TEST SUPPLY INC"} and only["TEST SUPPLY INC"]["judgments"] == 1


@pytest.mark.parametrize(("a", "b"), [
    ("TESTER SPV I, LLC", "Tester SPV I"),
    ("STEELTOWN BOROUGH OF", "Borough of Steeltown"),
    ("TEST FUNDING LLC C/O SOME LAW FIRM, P.C.", "TEST FUNDING L L C"),
    ("TEST FUNDING LLC ASSIGNEE OF OTHER BANK", "TEST FUNDING LLC"),
    ("TEST RECOVERY ASSOC LLC", "TEST RECOVERY ASSOCIATES, LLC"),
    ("PETRO TEST INC -DBA", "PETRO TEST INC"), ("T & Q BANK", "T&Q BANK"),
    ("TEST HSG ASSOC LLC", "TEST HOUSING ASSOCIATES LLC"),
    ("TEST HOMEOWNERS ASSOC", "TEST HOMEOWNERS ASSOCIATION INC"),
    ("FIRST TEST NATL BK", "FIRST TEST NATIONAL BANK"),
    ("FIRST TEST BANK NAT'L ASSN", "FIRST TEST BANK, N.A."),
    ("TEST MOTOR CREDIT CO", "TEST MOTOR CREDIT COMPANY LLC"),
    ("TEST FUNDING LLC C O SOME LAW FIRM", "TEST FUNDING LLC"),
    ("TEST TRUST CO-TR", "TEST TRUST CO"),
    ("SYCHRONY BANK", "SYNCHRONY BANK WALMART"), ("BARLCAYS BANK DELAWARE", "BARCLAYS BANK DEL"),
    ("CAPITAL ON NA", "CAPITAL ONE N.A."), ("DISCVOER BANK", "DISCOVER BANK"),
    ("SNCHRONHY BANK", "SYNCRONY BANK"), ("CACH", "CACH, LLC"), ("UHG 1", "UHG I LLC"),
    ("AMERICREDIT FIN SERV INC", "AMERICREDIT FINANCIAL SERVICES INC"),
    ("CALVARY SPV 1 LLC", "CAVALRY SPV I LLC"), ("CAPTIAL ONE BANK (USA) N A", "CAPITAL ONE NA"),
    ("COLUMBIA UNIVERSITY IN THE CITY OF NY-TR", "TRUSTEES OF COLUMBIA UNIVERSITY IN"),
    ("MIDLAND CREDIT MANAGMENT INC", "MIDLAND CREDIT MANAGEMENT INC"),
])  # fmt: skip
def test_one_creditors_spellings_share_a_key(a: str, b: str) -> None:
    assert cc.creditor_key(a) == cc.creditor_key(b)


def test_different_creditors_keep_different_keys() -> None:
    names = ["TEST SPV I LLC", "TEST SPV II LLC", "TESTOWNER, ANN", "TESTOWNER, ANN B", "TEST BANK",
             "CAVALRY SPV II LLC", "CAVALRY SPV I LLC", "COLUMBIA GAS OF TESTVILLE",
             "TRUSTEES OF COLUMBIA UNIVERSITY", "BOARD OF TRUSTEES OF X", "BOARD OF TRUSTEES OF Y",
             "JOHN C O'TESTER", "JOHN"]  # fmt: skip
    assert len({cc.creditor_key(n) for n in names}) == len(names)


@pytest.mark.parametrize(("name", "kind"), [
    ("TESTVILLE CITY OF", "government"), ("TESTVILLE TOWN COURT", "government"),
    ("NEW YORK STATE DEPARTMNT OF LABOR", "government"), ("COMWLTH OF PA-UCF", "government"),
    ("UNITED STATES", "government"), ("TESTVILLE AREA AUTH", "government"),
    ("NEW YORK STATE COMPENSATION BOARD", "government"), ("YONKERS CITY", "government"),
    ("UNITED STATES FIRE INSURANCE CO", "business"),
    ("DEPARTMENT OF TEST FEDERAL CREDIT UNION", "bank"),
    ("WESTCHESTER MEDICAL CENTER", "government"), ("HOUSING TRUST FUND CORP", "government"),
    ("COLUMBIA UNIVERSITY MEDICAL CENTER", "business"), ("WESTERN DIST-PA", "government"),
    ("PENSION BENEFIT GUARANTY CORP", "government"),
    ("NEW YORK STATE CORRECTIONAL OFFICERS", "business"), ("U.S. BANK TRUST", "bank"),
    ("WESTERN DISTRICT OF PA", "government"), ("TESTVILLE JUVENILE COURT SVCS", "government"),
    ("NEW YORK STATE NURSES ASSN", "business"), ("TESTERS CLUB OF THE CITY", "business"),
    ("DCH TESTCAR AUTO CITY", "business"), ("PNC BANK NATL ASSN", "bank"),
    ("COMMISSIONER OF LABOR", "government"), ("BERKHEIMER AGENT", "government"),
    ("TEST BANK USA", "bank"), ("TESTERS FEDERAL CR UNION", "bank"), ("TESTVILLE F S B", "bank"),
    ("LAW OFFICE OF A TESTER", "business"), ("TESTVILLE FOOD BANK INC", "business"),
    ("TRUSTEES OF TEST UNIVERSITY IN THE CITY OF TESTVILLE", "business"),
    ("SECOND TEST L P", "business"), ("MR COOPER", "business"), ("BOIRON USA", "business"),
    ("12 TEST AVE REALTY", "business"), ("TESTER GARDENS", "business"),
    ("TESTOWNER, ZEBULONIA", "person"), ("TESTOWNER MICHAEL", "person"),
    ("TESTOWNER XANTHIPPE Q", "person"), ("FORD, THERESA M", "person"),
    ("ESTATE OF ANN TESTOWNER", "person"), ("TESTOWNER FAMILY TRUST", "person"),
    ("TESTERS KNOLL", "can't tell"), ("TESTVEST", "can't tell"), ("UHG I", "business"),
    ("MICHAEL OF TESTVILLE", "can't tell"), ("NAME WITHHELD", "can't tell"),
])  # fmt: skip
def test_kind_follows_the_printed_name(name: str, kind: str) -> None:
    assert cc.creditor_kind(name)[0] == kind


def test_the_largest_banks_are_banks_and_not_called(tmp_path: Path) -> None:
    big = BigCreditors(keys={org_key("TESTONE N.A."): "Testone"})
    assert cc.creditor_kind("TESTONE, N.A.", big)[0] == "bank"
    _court(tmp_path, [{"creditor": n, "amount": 100} for n in
                      ("TESTONE N A", "SMALL TEST BANK", "TESTVILLE CITY OF", "TEST SUPPLY INC")]
           + [{"creditor": "PAID INC", "amount": 1, "event": "satisfied"}])  # fmt: skip
    call = cc.who_to_call(list(_rows(tmp_path, big=big).values()))
    assert {r["creditor"] for r in call} == {"SMALL TEST BANK", "TEST SUPPLY INC"}


def _matched(lake: Path, county: cc.County = cc.COUNTIES["westchester_ny"]) -> dict[str, Any]:
    con = duckdb.connect()
    read = cc.reader(con, lake)
    rows = cc.portfolios(con, read, county)
    cc.add_registry(con, read, county, rows)
    return {r["creditor"]: r for r in rows}


def test_registry_gives_the_agent_and_picks_no_company_among_several(tmp_path: Path) -> None:
    names = ("TEST SUPPLY INC", "TWIN FUNDING", "TESTVEST", "TESTOWNER MICHAEL", "NOWHERE LLC",
             "MIXED LLC", "DOS TEST CORP")  # fmt: skip
    _court(tmp_path, [{"creditor": n, "amount": 100} for n in names])
    agent = ("registered_agent", None, "TEST AGENTS INC")
    dos = ("other", "DOS PROCESS", "TEST MAILROOM")
    _registry(tmp_path, [
        {"name": "Test Supply, Inc.", "roles": [dos, agent, ("officer", "CEO", "TESTOWNER A")]},
        {"name": "TEST SUPPLY LLC"},  # another form: another company
        {"name": "TWIN FUNDING LLC"}, {"name": "TWIN FUNDING INC"},
        {"name": "TESTVEST LLC"}, {"name": "TESTOWNER MICHAEL"}, {"name": "MIXED INC"},
        {"name": "DOS TEST CORP", "status": "Dissolved"}, {"name": "DOS TEST CORP", "roles": [dos]},
    ])  # fmt: skip
    got = _matched(tmp_path)
    supply = got["TEST SUPPLY INC"]
    assert (supply["registry"], supply["agent"]) == ("found", "TEST AGENTS INC")
    assert supply["agent_is"] == "registered agent" and supply["officer"] == "TESTOWNER A (ceo)"
    assert supply["agent_address"] == "1 TEST ST, TESTVILLE, NY 10001"
    assert got["TWIN FUNDING"]["registry"] == "2 companies have this name"
    assert not got["TWIN FUNDING"]["registry_id"] and not got["TWIN FUNDING"]["agent"]
    assert got["TESTVEST"]["kind"] == "business" and "not the same" in got["TESTVEST"]["registry"]
    assert got["TESTOWNER MICHAEL"]["registry"] == ""  # a person is never matched by name
    assert got["NOWHERE LLC"]["registry"] == "not found among active companies"
    assert got["MIXED LLC"]["registry"] == "not found among active companies"
    assert got["DOS TEST CORP"]["registry_status"] == "Active"  # the live one of two
    assert got["DOS TEST CORP"]["agent_is"] == "where the state sends court papers"


def test_a_name_the_court_cut_short_matches_one_longer_name(tmp_path: Path) -> None:
    whole = "TESTERS PROPERTY TAX REASSESSMENT SPECIALISTS INC"
    other = "TESTERS PROPERTY LAWN CARE AND TREE OUTFITTERS INC"
    _court(tmp_path, [{"creditor": whole[:35], "amount": 1}, {"creditor": other[:35], "amount": 1}])
    _registry(tmp_path, [{"name": whole}, {"name": other}, {"name": other[:36] + "XYZ LLC"}])
    got = _matched(tmp_path)
    assert got[whole[:35]]["registry_name"] == whole
    assert got[other[:35]]["registry"] == "2 companies have this name"


def test_registry_reads_past_company_spacing_and_apostrophes(tmp_path: Path) -> None:
    _court(
        tmp_path,
        [
            {"creditor": n, "amount": 100}
            for n in (
                "TEST MOTOR CREDIT CO",
                "TESTOMINS INC",
                "TMCC",
                "GONE AGENT INC",
                "TEST POWER CO",
                "CACH",
            )
        ],
    )
    gone = ("registered_agent", None, "Registered Agent Revoked")
    _registry(
        tmp_path,
        [
            {"name": "TEST MOTOR CREDIT COMPANY LLC"},
            {"name": "TESTOMIN'S, INC."},
            {"name": "T.M.C.C., INC."},
            {"name": "TESTPOWER, INC."},
            {"name": "CACH, LLC"},
            {"name": "GONE AGENT INC", "roles": [gone]},
        ],
    )
    got = _matched(tmp_path)
    assert got["TEST MOTOR CREDIT CO"]["registry_name"] == "TEST MOTOR CREDIT COMPANY LLC"
    assert got["TESTOMINS INC"]["registry_name"] == "TESTOMIN'S, INC."
    assert got["TEST POWER CO"]["registry"] == "not found among active companies"
    assert got["CACH LLC"]["registry"] == "found"
    assert got["TMCC"]["registry"] == "name too short to match"
    assert got["GONE AGENT INC"]["agent"] == "" and "resigned" in got["GONE AGENT INC"]["agent_is"]


def test_a_state_without_agents_says_so(tmp_path: Path) -> None:
    _court(tmp_path, [{"creditor": "TEST SUPPLY INC", "amount": 100}])
    _registry(tmp_path, [{"name": "TEST SUPPLY INC"}])
    row = _matched(tmp_path, cc.County(COURT, REGISTRY, False))["TEST SUPPLY INC"]
    assert row["agent"] == "" and row["agent_is"] == "this state publishes no registered agent"


def test_command_writes_both_lists(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake, out = tmp_path / "lake", tmp_path / "out"
    _court(lake, [{"creditor": "TEST SUPPLY INC", "amount": 100, "company": True},
                  {"creditor": "TESTVILLE CITY OF", "amount": 5, "company": True}])  # fmt: skip
    args = [
        "--county",
        "westchester_ny",
        "--company-debtors",
        "--lake",
        str(lake),
        "--out",
        str(out),
    ]
    assert cc.main(args) == 0
    assert "2 creditors, 2 judgments; 1 to call" in capsys.readouterr().out
    folder = out / "westchester_ny_companies"
    with (folder / "who_to_call.csv").open() as f:
        assert [r["creditor"] for r in csv.DictReader(f)] == ["TEST SUPPLY INC"]
    assert len((folder / "all_creditors.csv").read_text().splitlines()) == 3
    cc.write([], out / "none.csv")
    assert (out / "none.csv").read_text().strip() == "creditor"


def test_a_company_in_two_counties_is_one_line(tmp_path: Path) -> None:
    lake, out = tmp_path / "lake", tmp_path / "out"
    fund, ann = {"creditor": "TEST FUNDING LLC", "amount": 100}, {"creditor": "TESTOWNER, ANN"}
    _court(lake, [fund, {**fund, "event": "satisfied", "amount": 7}, ann])
    _court(lake, [{**fund, "creditor": "Test Funding"}, {"creditor": "SOLO TEST INC", "amount": 3},
                 {"creditor": "NO AMOUNT INC"}, ann],
           "pa.dauphin.civil_judgments")  # fmt: skip
    _registry(lake, [{"name": "TEST FUNDING LLC", "roles": [("registered_agent", None, "AGT")]}])
    assert cc.main(["--county", "all", "--lake", str(lake), "--out", str(out)]) == 0
    with (out / "companies_to_call.csv").open() as f:
        rows = {r["creditor"]: r for r in csv.DictReader(f)}
    assert set(rows) == {"TEST FUNDING", "SOLO TEST INC"}
    both = rows["TEST FUNDING"]
    assert (both["open_on_record"], both["open_on_record_total"]) == ("2", "200.00")
    assert both["counties"] == "dauphin_pa 1; westchester_ny 1"
    assert both["ny_agent"] == "AGT" and both["pa_registry"] == "not found among active companies"
    assert rows["SOLO TEST INC"]["ny_agent"] == ""
