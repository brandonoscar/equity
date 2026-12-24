"""Special-assessment and utility-lien rolls read as config-only lien sources (backlog P29):
the LA County secured-roll direct assessments and the Clermont County auditor's assessments,
split into special assessments and certified delinquent utility charges."""

from __future__ import annotations

import json
from decimal import Decimal

import yaml

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, lien_adapter_for, load_lien_config
from equity.matching.resolve import debt_kinds

from .test_liens import AT
from .test_tax_sale_lists import FIX, _fixture_rows

LA = "ca.los_angeles.special_assessment_liens"
SA = "oh.clermont.special_assessments"
UTIL = "oh.clermont.delinquent_utility_assessments"
CAPE = "fl.cape_coral.assessment_payoffs"
CAPE_CODE = "fl.cape_coral.code_enforcement_balances"


def test_la_direct_assessment_roll_sums_the_lien_slots_per_parcel() -> None:
    out = _fixture_rows(LA)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 12 and {r["doc_type"] for r in inst} == {"STATUTORY_LIEN"}
    assert {str(r["recorded_on"]) for r in inst} == {str(AT.date())}  # a current roll: fetch date
    first = next(r for r in inst if r["instrument_number"] == "2004001003-00-26000")
    assert first["principal_amount"] == Decimal("531.75")  # F1..F8_LIEN_AMT of that parcel
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "06037-2004001003" in lots and len(lots) == 12
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"creditor"}
    assert debt_kinds()[LA] == "special_assessment"


def test_la_combined_liens_slot_is_added_to_the_total() -> None:
    """Past 24 liens, F25 holds 'COMBINEDLIENS' with the total of the rest: it is summed too."""
    path = next((FIX / LA).glob("*.json"))
    body = json.loads(path.read_text())
    row = body["rows"][0]
    row.update(F25_LIEN_ACCT_NBR="99999", F25_AGENCY_NAME="COMBINEDLIENS", F25_LIEN_AMT=1000.0,
               COMBINED_LIEN_KEY="1")  # fmt: skip
    body["rows"] = [row]
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{LA}.yaml"))
    fetched = Fetched(LA, path.as_uri(), AT, 200, json.dumps(body).encode(), "application/json")
    inst = [dict(r.row) for r in cls().normalize(fetched) if r.table == "instrument"]
    assert [r["principal_amount"] for r in inst] == [Decimal("1531.75")]


def test_clermont_special_assessments_name_owner_authority_and_tax_year() -> None:
    out = _fixture_rows(SA)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"STATUTORY_LIEN"}
    assert all(str(r["recorded_on"]).endswith("-01-01") for r in inst)  # Jan 1 of the tax year
    assert not any("DELQ UTIL" in r["doc_type_raw"] for r in inst)  # that split is UTIL's
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    names = {r["raw_name"] for t, r in out if t == "party"}
    debtors = [n for n in names if n.startswith("TESTOWNER")]
    assert debtors and "GOSHEN TWP" in names  # owners pseudonymized; the authority as creditor
    assert {r["parcel_uid"][:6] for t, r in out if t == "instrument_parcel"} == {"39025-"}
    assert debt_kinds()[SA] == "special_assessment"


def test_clermont_delinquent_utility_rows_carry_no_amount() -> None:
    """The auditor prints 0.00 on every certified utility row: no amount, not a $0 debt."""
    out = _fixture_rows(UTIL)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 12
    assert {r["doc_type_raw"] for r in inst} <= {"COUNTY DELQ UTILITY",
                                                  "COUNTY DELQ UTIL BATAVIA VILL"}  # fmt: skip
    assert {r["principal_amount"] for r in inst} == {None}
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    assert roles == {"debtor", "creditor"}
    assert debt_kinds()[UTIL] == "utility_lien"


def test_the_two_clermont_splits_do_not_overlap() -> None:
    wheres = {sid: load_lien_config(LIENS_DIR / f"{sid}.yaml")["where"] for sid in (SA, UTIL)}
    assert wheres[SA] == "projnam NOT LIKE 'COUNTY DELQ UTIL%'"
    assert wheres[UTIL] == "projnam LIKE 'COUNTY DELQ UTIL%'"


def test_cape_coral_balances_are_owed_the_city_on_the_lot() -> None:
    """One table, two debts: assessments still to pay off, and charges of a code case. No owner
    is printed, so the City is the only party and the STRAP names the lot."""
    for sid, kind in ((CAPE, "special_assessment"), (CAPE_CODE, "code_enforcement_charge")):
        out = _fixture_rows(sid)
        inst = [r for t, r in out if t == "instrument"]
        assert len(inst) == 12 and {r["doc_type"] for r in inst} == {"STATUTORY_LIEN"}
        assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
        assert {r["raw_name"] for t, r in out if t == "party"} == {"City of Cape Coral"}
        lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
        assert lots and all(u.startswith("12071-") and u == u.strip() for u in lots)
        assert debt_kinds()[sid] == kind
    # Rows the City hides, and ones with nothing owed, are never asked for.
    for sid in (CAPE, CAPE_CODE):
        where = str(yaml.safe_load((LIENS_DIR / f"{sid}.yaml").read_text())["where"])
        assert "Hide IS NULL" in where and "payoff > 0" in where
