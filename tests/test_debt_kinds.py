"""Every judgment / lien source a match run reads is labeled with its kind of debt."""

from __future__ import annotations

import pytest

from equity.matching import resolve
from equity.matching.resolve import STATES, debt_kinds, record_classes


def test_every_debtor_court_and_writ_source_has_a_kind() -> None:
    kinds = debt_kinds()
    used = {s for spec in STATES.values()
            for key in ("debtors", "courts", "writs") for s in spec.get(key) or []}  # fmt: skip
    missing = sorted(used - set(kinds))
    assert not missing, f"add to config/debt_kinds.yaml: {missing}"
    assert kinds["us.fjc.idb.direct.civil_judgments"] == "court_judgment"
    assert kinds["ny.dtf.tax_warrants"] == "tax_warrant"


def test_every_kind_has_a_record_class() -> None:
    classes, restricted = record_classes()
    assert classes["court_judgment"] == "claim"
    assert classes["tax_delinquency"] == "pointer"
    assert restricted == frozenset()


def test_record_classes_reject_gaps(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    bad = tmp_path / "debt_kinds.yaml"
    bad.write_text("kinds: {a: x, b: y}\nclasses: {a: claim, c: claim}\n"
                   "restricted_kinds: [z]\nsources: {}\n")  # fmt: skip
    monkeypatch.setattr(resolve, "DEBT_KINDS", bad)
    with pytest.raises(ValueError, match=r"missing \['b'\].*unknown \['c', 'z'\]"):
        record_classes()
