"""Every judgment / lien source a match run reads is labeled with its kind of debt."""

from __future__ import annotations

import pytest

from equity.matching import resolve
from equity.matching.resolve import STATES, debt_kinds, kind_attributes


def test_every_debtor_court_and_writ_source_has_a_kind() -> None:
    kinds = debt_kinds()
    used = {s for spec in STATES.values()
            for key in ("debtors", "courts", "writs") for s in spec.get(key) or []}  # fmt: skip
    missing = sorted(used - set(kinds))
    assert not missing, f"add to config/debt_kinds.yaml: {missing}"
    assert kinds["us.fjc.idb.direct.civil_judgments"] == "court_judgment"
    assert kinds["ny.dtf.tax_warrants"] == "tax_warrant"
    assert kinds["ny.dtf.child_support_warrants"] == "child_support_warrant"


def test_every_kind_has_its_attributes() -> None:
    attrs, restricted = kind_attributes()
    assert attrs["court_judgment"] == {"legal_form": "court_judgment", "creditor": "any",
                                       "attaches_to": "person"}  # fmt: skip
    assert attrs["tax_delinquency"]["legal_form"] == "compiled_list"
    assert restricted == frozenset({"child_support_warrant", "medical_lien"})


def test_kind_attributes_reject_gaps(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    bad = tmp_path / "debt_kinds.yaml"
    bad.write_text("kinds: {a: x, b: y}\nattributes: {a: {legal_form: court_judgment, "
                   "creditor: any, attaches_to: person}, c: {legal_form: x}}\n"
                   "restricted_kinds: [z]\nsources: {}\n")  # fmt: skip
    monkeypatch.setattr(resolve, "DEBT_KINDS", bad)
    with pytest.raises(ValueError, match=r"missing \['b'\].*unknown \['c', 'z'\]"):
        kind_attributes()
