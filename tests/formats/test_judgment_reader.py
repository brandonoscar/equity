"""Money-judgment reader (config/courts_state and judgment liens, through the same config-driven
family): the creditor is the party the judgment is for (the plaintiff / who is owed), the debtor
is the party it is against (the defendant / who owes), with the awarded amount and the filing
date. Swapping plaintiff and defendant must swap creditor and debtor -- the whole point of a
judgment is which side owes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ._harness import instruments, lien_facts, parties_by_role, write_cfg

BASE: dict[str, Any] = {
    "source_id": "zz.format.judgments", "state": "TX", "county_fips": "48453",
    "portal": "https://p.test", "dataset": "abcd-1234", "date_field": "filed", "uid": "case",
    "doc_type": "JUDGMENT", "doc_type_raw": "civil judgment", "amount": "award",
    "parties": [{"role": "creditor", "name": "plaintiff"},
                {"role": "debtor", "name": "defendant"}],
    "terms": {"summary": "s", "checked_on": "2026-12-11", "cost_model": "free"},
}  # fmt: skip

JUDGMENT_ROW = {"case": "CV-1", "filed": "2026-02-10", "award": "12345.67",
                "plaintiff": "TESTCREDITOR LLC", "defendant": "TESTDEBTOR C"}  # fmt: skip


def test_judgment_fields(tmp_path: Path) -> None:
    out = lien_facts(write_cfg(tmp_path, BASE), [JUDGMENT_ROW])

    (inst,) = instruments(out)
    assert inst["instrument_number"] == "CV-1"
    assert inst["doc_type"] == "JUDGMENT"
    assert inst["principal_amount"] == Decimal("12345.67")
    assert inst["recorded_on"] == date(2026, 2, 10)

    roles = parties_by_role(out)
    assert roles["creditor"] == ["TESTCREDITOR LLC"]  # who is owed (plaintiff)
    assert roles["debtor"] == ["TESTDEBTOR C"]  # who owes (defendant)


def test_swapping_plaintiff_and_defendant_swaps_creditor_and_debtor(tmp_path: Path) -> None:
    right = parties_by_role(lien_facts(write_cfg(tmp_path, BASE), [JUDGMENT_ROW]))
    swapped_cfg = write_cfg(
        tmp_path,
        BASE,
        parties=[
            {"role": "creditor", "name": "defendant"},
            {"role": "debtor", "name": "plaintiff"},
        ],
    )
    wrong = parties_by_role(lien_facts(swapped_cfg, [JUDGMENT_ROW]))
    assert wrong["creditor"] == right["debtor"]
    assert wrong["debtor"] == right["creditor"]
    assert wrong["debtor"] != right["debtor"]
