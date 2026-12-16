"""Trey's review of the first intake sheet (2026-12-15), as a regression test.

One pseudonymized row per kind of row he called worthless or worth a look, through the same
screens, docket merge and buy-box rank the intake export uses. If a change lets a worthless
row back onto the sheet, or makes up an amount or a satisfaction status, this fails.
"""

from __future__ import annotations

from typing import Any

from equity import buy_box, lead_export
from equity.big_creditors import BigCreditors
from equity.intake_screen import Solvent, load

SC = load()
FJC = "us.fjc.idb.direct.civil_judgments"
SOLVENT = Solvent(keys={"TESTMEGACORP": "SEC reporting company (insider filings)"})
BIG = BigCreditors(keys={"TESTMEGA BANK": "mega bank TESTMEGA BANK (FDIC cert 1)"})


def _row(uid: str, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "claim_uid": uid, "source_id": FJC, "state": None, "debtor_kind": "org",
        "debtor_names": "TESTOWNER DEVCO LLC", "creditor_names": "TESTBANK",
        "amount": 250000.0, "amount_source": None, "nature_of_suit": "190",
        "claim_class": None, "lead_flags": "", "notes": "ref x", "assignments": "",
        "attorney_names": None, "satisfaction": None, "bankruptcy": None,
        "parcels_matched": 0, "entry_date": "2012-01-01",
    }  # fmt: skip
    return base | kw


def _fjc(court: str, core: str) -> str:
    return f"{FJC}:us.{court}:1:{core}:2010-01-01#2012-01-01"


SHEET = [
    # Worthless: Schedule A and John Doe defendants, IP cases, big solvent debtors and
    # creditors, small
    # consumer debt, and federal rows only the statistics file states.
    _row(_fjc("ilnd", "1807695"), debtor_names="THE PARTNERSHIPS AND UNINCORPO",
         nature_of_suit="840"),
    _row(_fjc("ilnd", "1807696"), debtor_names="JOHN DOE, ET AL", nature_of_suit="190"),
    _row(_fjc("nysd", "1505788"), debtor_names="TESTSELLER STORE", nature_of_suit="840"),
    _row(_fjc("vaed", "2400700"), debtor_names="TESTMEGACORP CORPORATION, ET AL"),
    # A mega bank won it (his "BB&T is horrible"): it collected, charged off or sold it.
    _row(_fjc("ncmd", "1100123"), creditor_names="TESTMEGA BANK, N.A., ET AL"),
    _row("fl.testcounty.official_records:9", source_id="fl.testcounty.official_records",
         debtor_kind="person", debtor_names="TESTOWNER JANE Q",
         creditor_names="AMERICAN EXPRESS NATIONAL BANK", amount=4200.0, state="FL"),
    _row(_fjc("flmd", "1302776")),
    # Worth a look: an older bank judgment against a small developer whose docket was pulled
    # and holds the judgment, in a buy-box state, with a linked parcel.
    _row(_fjc("flmd", "1301419"), parcels_matched=1),
]  # fmt: skip
DOCKETS = {
    "flmd_1_1301419": {
        "status": "found", "docket_number": "8:13-cv-01419", "url": "https://cl.test/d/1/",
        "date_filed": "2013-05-30", "date_last_filing": "2014-06-01", "entries_held": 30,
        "entry_numbers_held": "1-30", "parties": [],
        "events": [{"kind": "judgment", "entry": 28, "date": "2014-05-29", "text": "JUDGMENT"}],
        "amounts_stated": [{"amount": "$180,000.00", "where": "entry 28 text"}],
    }
}  # fmt: skip


def test_treys_worthless_rows_stay_off_the_sheet_and_the_good_one_ranks_first() -> None:
    kept, out = lead_export.apply_screens(
        [dict(r) for r in SHEET], SC, SOLVENT, dockets=DOCKETS, big=BIG
    )
    why = {
        r["claim_uid"].split(":")[-2] if r["source_id"] == FJC else "county": r["excluded_because"]
        for r in out
    }
    assert why == {
        "1807695": "placeholder_debtor; ip_case; statistics_only",
        "1807696": "placeholder_debtor; statistics_only",
        "1505788": "ip_case; statistics_only",
        "2400700": "solvent_debtor; statistics_only",
        "1100123": "big_creditor; statistics_only",
        "county": "consumer_below_minimum",
        "1302776": "statistics_only",
    }
    ranked = buy_box.rank(kept, load_box(), frozenset(SC.statistics_sources))
    assert [r["claim_uid"] for r in ranked] == [_fjc("flmd", "1301419")]
    best = ranked[0]
    assert (best["amount"], best["priority"]) == (180000.0, 1)
    assert best["buy_box"].startswith("8 of 8")


def test_nothing_is_made_up() -> None:
    kept, out = lead_export.apply_screens(
        [dict(r) for r in SHEET], SC, SOLVENT, dockets=DOCKETS, big=BIG
    )
    for r in kept + out:
        # No amount from the statistics file, and never "unsatisfied" for want of a record.
        if r["source_id"] == FJC and "docket_pulled" not in r["lead_flags"]:
            source = str(r["amount_source"])
            assert r["amount"] is None
            assert "not the award" in source or "top code" in source
        assert r["satisfaction"] in (None, "satisfied")
    template = {c.get("field"): c for c in lead_export.load_template()}
    assert template["satisfaction"].get("values") == {"satisfied": "Satisfied"}


def load_box() -> buy_box.BuyBox:
    return buy_box.load()


def test_cut_placeholder_names_from_the_statistics_file_are_caught() -> None:
    cut = ["THE PARTNERSHIPS AND UN, ET AL", "PARTNERSHIPS AND UNINCO, ET AL",
           "THE PARTNERSHIPS, UNINC, ET AL", "THE PARTNERSHIPS LDENTI, ET AL",
           "THE INDIVIDUALS, CORPOR, ET AL", "THE INDIVIDUAL AND ENTI, ET AL",
           "THE ENTITIES AND INDIVI, ET AL", "THE UNINCORPORATED ASSOCIATION"]  # fmt: skip
    assert [n for n in cut if not SC.placeholder.search(n)] == []
    real = ["TESTOWNER PARTNERS LLC", "TESTCO & CO., LLC, ET AL", "INDIVIDUAL TESTCO INC"]
    assert [n for n in real if SC.placeholder.search(n)] == []


# The audit of the first docket pulls (2026-12-16): rows the statistics file got wrong that the
# screens let through, and what the dockets showed.
AUDIT = [
    # The debtor column repeats the creditor (a fund suing for an employer's contributions).
    _row(_fjc("mied", "0400001"), creditor_names="TESTWORKERS LOCAL 999",
         debtor_names="TESTWORKERS LOCAL 999", nature_of_suit="791"),
    # ...or names the creditor's own union in an employee-benefit case.
    _row(_fjc("paed", "0600002"), creditor_names="THE BOARDS OF TRUSTEES OF THE",
         debtor_names="THE TESTLABORERS' DISTRICT COUNCIL", nature_of_suit="791"),
    # The debtor is a mega bank (or one of its former names): it paid.
    _row(_fjc("miwd", "0800003"), debtor_names="TESTMEGA BANK"),
    # A class action that settled: the docket says so and holds no judgment.
    _row(_fjc("ncwd", "2300004"), creditor_names="TESTPLAINTIFF", nature_of_suit="791"),
    # The file's cut name misses the registry; the docket's full name finds it.
    _row(_fjc("nysd", "2500005"), debtor_names="TESTMEGACORP HOLDINGS INTERNA"),
    # A docket with no judgment entry, and a 1990 judgment past a 20-year period.
    _row(_fjc("nysd", "2500006")),
    _row("fl.testcounty.official_records:7", source_id="fl.testcounty.official_records",
         state="FL", entry_date="1990-03-01", amount=120000.0),
]  # fmt: skip
AUDIT_DOCKETS = {
    "ncwd_1_2300004": {
        "status": "found", "docket_number": "3:23-cv-00004", "url": "https://cl.test/d/4/",
        "entries_held": 54, "case_name": "Testplaintiff v. Testshipping Inc.", "parties": [],
        "events": [{"kind": "class_settlement", "entry": 32, "date": "2024-11-01",
                    "text": "ORDER that the Motion for Final Approval of the Settlement"}],
    },
    "nysd_1_2500005": {
        "status": "found", "docket_number": "1:25-cv-00005", "url": "https://cl.test/d/5/",
        "entries_held": 26, "case_name": "Testco LLC v. Testmegacorp", "parties": [],
        "events": [],
    },
    "nysd_1_2500006": {
        "status": "found", "docket_number": "1:25-cv-00006", "url": "https://cl.test/d/6/",
        "entries_held": 12, "case_name": "Testco LLC v. Testowner Devco LLC", "parties": [],
        "events": [],
    },
}  # fmt: skip
PERIODS = {"FL": {"judgment_enforceable_years": 20, "renewable": True,
                  "statute": "Test Stat. 1", "confirmed_by": "test"}}  # fmt: skip


def test_the_audit_rows_are_screened_or_flagged() -> None:
    import datetime as dt

    kept, out = lead_export.apply_screens(
        [dict(r) for r in AUDIT], SC, SOLVENT, dockets=AUDIT_DOCKETS, big=BIG,
        as_of=dt.date(2026, 12, 16), periods=PERIODS,
    )  # fmt: skip
    why = {r["claim_uid"].split(":")[-2]: r["excluded_because"] for r in out}
    assert why == {
        "0400001": "debtor_is_creditor_side; statistics_only",
        "0600002": "debtor_is_creditor_side; statistics_only",
        "0800003": "solvent_debtor; statistics_only",
        "2300004": "statistics_only; class_settlement",
        "2500005": "statistics_only; solvent_debtor",
        "2500006": "statistics_only",
    }
    flags = {r["claim_uid"].split(":")[-2]: r["lead_flags"].split("; ") for r in out + kept}
    assert "docket_no_judgment" in flags["2500006"]
    assert "past_enforcement_period" in flags["fl.testcounty.official_records"]
    (old,) = kept  # flagged, never dropped
    assert "past 2010-03-01 unless renewed" in old["notes"]


def test_a_fund_suing_a_contractor_is_not_screened() -> None:
    from equity.intake_screen import name_checks

    fund = name_checks(["TESTPAVING ASSOCIATES, INC."], ["TRUSTEES OF THE TESTPAVERS FUNDS"],
                       "791", SC, SOLVENT, BIG)  # fmt: skip
    union_owes = name_checks(["TESTWORKERS LOCAL 999"], ["TESTSUPPLY LLC"], "190", SC, SOLVENT)
    assert (fund.reasons, union_owes.reasons) == ([], [])


def test_counterclaim_parties_keep_their_own_role() -> None:
    from equity import intake_docket

    facts = {"parties": [
        {"name": "TESTCO INC.", "types": ["Defendant", "Counter Claimant"]},
        {"name": "TESTOWNER A", "types": ["Plaintiff", "Counter Defendant"]},
    ]}  # fmt: skip
    assert intake_docket.sides(facts) == (["TESTCO INC."], ["TESTOWNER A"])
    assert intake_docket.counterclaim(facts)
