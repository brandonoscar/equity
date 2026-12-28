"""Recorder-index lien reader (the config-driven liens family, the repo's most-used reader):
the debtor (who owes), the creditor (who is owed), the doc type, the recorded date, the amount
and the parcel. Plus the two sensitivity checks the format suite exists for -- role_by_type
flips the sides on a release, and swapping the two name fields swaps the debtor and creditor."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ._harness import instruments, lien_facts, parcel_uids, parties_by_role, write_cfg

BASE: dict[str, Any] = {
    "source_id": "zz.format.liens", "state": "OH", "county_fips": "39035",
    "portal": "https://p.test", "dataset": "abcd-1234", "date_field": "rec", "uid": "inst",
    "doc_type": {"field": "kind",
                 "map": {"MECHANIC LIEN": "MECHANICS_LIEN", "LIEN RELEASE": "RELEASE"},
                 "default": "OTHER"},
    "doc_type_raw": {"field": "kind"}, "amount": "amt",
    "parties": [{"role": "debtor", "name": "against", "role_by_type": {"RELEASE": "creditor"}},
                {"role": "creditor", "name": "byparty", "role_by_type": {"RELEASE": "debtor"}}],
    "parcel": {"kind": "pin", "field": "ppin", "county_fips": "39035"},
    "terms": {"summary": "s", "checked_on": "2026-12-11", "cost_model": "free"},
}  # fmt: skip

LIEN_ROW = {"inst": "L1", "rec": "2026-01-02", "kind": "MECHANIC LIEN", "amt": "5000.50",
            "against": "TESTDEBTOR A", "byparty": "TESTCREDITOR BANK", "ppin": "777"}  # fmt: skip


def test_lien_fields(tmp_path: Path) -> None:
    cfg = write_cfg(tmp_path, BASE)
    out = lien_facts(cfg, [LIEN_ROW])

    (inst,) = instruments(out)
    assert inst["instrument_number"] == "L1"
    assert inst["doc_type"] == "MECHANICS_LIEN"
    assert inst["doc_type_raw"] == "MECHANIC LIEN"
    assert inst["principal_amount"] == Decimal("5000.50")
    assert inst["recorded_on"] == date(2026, 1, 2)
    assert parcel_uids(out) == ["39035-777"]

    roles = parties_by_role(out)
    assert roles["debtor"] == ["TESTDEBTOR A"]  # who owes
    assert roles["creditor"] == ["TESTCREDITOR BANK"]  # who is owed


def test_role_by_type_flips_the_sides_on_a_release(tmp_path: Path) -> None:
    """On a MECHANIC LIEN the against-party owes; on a LIEN RELEASE the same fields mean the
    opposite, and role_by_type must flip them -- a release the creditor grants to the debtor."""
    cfg = write_cfg(tmp_path, BASE)
    release = {**LIEN_ROW, "inst": "L2", "kind": "LIEN RELEASE", "amt": "0"}
    roles = parties_by_role(lien_facts(cfg, [release]))
    assert roles["creditor"] == ["TESTDEBTOR A"]
    assert roles["debtor"] == ["TESTCREDITOR BANK"]


def test_swapping_the_two_name_fields_swaps_debtor_and_creditor(tmp_path: Path) -> None:
    """The sides are not interchangeable: if the reader read the against-party as the creditor
    it would name the wrong person as owing. Swap the fields and the debtor/creditor swap."""
    right = parties_by_role(lien_facts(write_cfg(tmp_path, BASE), [LIEN_ROW]))
    swapped_cfg = write_cfg(
        tmp_path,
        BASE,
        parties=[{"role": "debtor", "name": "byparty"}, {"role": "creditor", "name": "against"}],
    )
    wrong = parties_by_role(lien_facts(swapped_cfg, [LIEN_ROW]))
    assert wrong["debtor"] == right["creditor"]
    assert wrong["creditor"] == right["debtor"]
    assert wrong["debtor"] != right["debtor"]
