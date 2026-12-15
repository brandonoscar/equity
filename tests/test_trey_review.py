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
