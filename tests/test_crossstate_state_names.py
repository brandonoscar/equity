"""Owners elsewhere: which printed mailing states the ZIP may stand in for. Invented names."""

from __future__ import annotations

from pathlib import Path

import pytest

from equity.matching import crossstate, resolve

from .test_crossstate import _at, _roll


@pytest.mark.parametrize(("state", "reaches"), [
    (None, {"NY": 1}),  # no state printed: the ZIP's
    ("New York", {"NY": 1}),  # a state's name: the ZIP's
    ("NY", {"NY": 1}),
    ("TO", {}),  # Tokyo: abroad, whatever its postal code looks like
])  # fmt: skip
def test_the_zip_stands_in_only_for_no_state_or_a_states_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str | None, reaches: dict[str, int]
) -> None:
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    mail = _at("5 MAPLE TEST ST", "TESTPLAINS", state, "10601")
    _roll(tmp_path, "tx.t.parcels", [("48001-1", "TESTOWNER ANN", mail, lot)])
    monkeypatch.setattr(resolve, "STATES", {"TX": {"debtors": [], "owners": ["tx.t.parcels"]}})
    assert crossstate.build_source(tmp_path, "tx.t.parcels", tmp_path, in_state=False) == reaches
