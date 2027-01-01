"""Adversarial checks of the PR 386 fixes (run_gate). Invented names; streets end in TEST ST."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity.matching import run_gate

from .test_pr386_review import (
    DEBTS,
    MORE,
    OWNERS,
    OWNERS_B,
    STATE,
    N,
    _debts,
    _owners,
    _people,
    _run,
    _spec,
)


def test_an_owner_list_empty_every_week_does_not_hold_a_lot_merged_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OWNERS_B has been empty since it was added (no rows last week either). This week lot 4
    is merged into a neighbour and drops off the roll of OWNERS, which is whole. The loss has
    nothing to do with OWNERS_B, yet owners_missing is true (empty() names OWNERS_B), the lot
    has no owner at all (parcel_gone), so the loss is source_missing and the run is held, every
    week a lot is merged or renumbered anywhere in the run."""
    spec: dict[str, Any] = {"debtors": [DEBTS, MORE], "owners": [OWNERS, OWNERS_B]}
    _spec(monkeypatch, [DEBTS, MORE, OWNERS, OWNERS_B], spec)

    lake0 = tmp_path / "lake0"
    _debts(lake0, DEBTS, range(1, N + 1))
    _debts(lake0, MORE, range(101, 101 + N))
    _owners(lake0, OWNERS, _people())
    (lake0 / OWNERS_B).mkdir()
    stored = _run(lake0, tmp_path / "stored", [OWNERS])

    lake = tmp_path / "lake"
    _debts(lake, DEBTS, range(1, N + 1))
    _debts(lake, MORE, range(101, 101 + N))
    _owners(lake, OWNERS, {n: p for n, p in _people().items() if n != 4})
    (lake / OWNERS_B).mkdir()
    _run(lake, tmp_path / "derived", [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["missing"] == {}
    assert sum(r["lost"].values()) == 1
    assert not r["held"], (r["lost"], r["reasons"])


def test_control_without_the_empty_list_the_same_loss_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec: dict[str, Any] = {"debtors": [DEBTS, MORE], "owners": [OWNERS]}
    _spec(monkeypatch, [DEBTS, MORE, OWNERS], spec)
    lake0 = tmp_path / "lake0"
    _debts(lake0, DEBTS, range(1, N + 1))
    _debts(lake0, MORE, range(101, 101 + N))
    _owners(lake0, OWNERS, _people())
    stored = _run(lake0, tmp_path / "stored", [OWNERS])
    lake = tmp_path / "lake"
    _debts(lake, DEBTS, range(1, N + 1))
    _debts(lake, MORE, range(101, 101 + N))
    _owners(lake, OWNERS, {n: p for n, p in _people().items() if n != 4})
    _run(lake, tmp_path / "derived", [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert not r["held"], (r["lost"], r["reasons"])


def test_one_empty_county_list_blames_a_loss_in_another_county(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OWNERS_B (lots 101..) finished empty this week and is in known_gaps (accepted). Its
    matches are lost: held, as match_gate.yaml says. Control for the attribution: the reason
    names OWNERS_B, and the count includes lot 4 of OWNERS, merged away, which is not its."""
    spec: dict[str, Any] = {"debtors": [DEBTS, MORE], "owners": [OWNERS, OWNERS_B]}
    _spec(monkeypatch, [DEBTS, MORE, OWNERS, OWNERS_B], spec)
    a = {n: p for n, p in _people().items() if n < 100}
    b = {n: p for n, p in _people().items() if n > 100}
    lake0 = tmp_path / "lake0"
    _debts(lake0, DEBTS, range(1, N + 1))
    _debts(lake0, MORE, range(101, 101 + N))
    _owners(lake0, OWNERS, a)
    _owners(lake0, OWNERS_B, b)
    stored = _run(lake0, tmp_path / "stored", [OWNERS, OWNERS_B])
    lake = tmp_path / "lake"
    _debts(lake, DEBTS, range(1, N + 1))
    _debts(lake, MORE, range(101, 101 + N))
    _owners(lake, OWNERS, {n: p for n, p in a.items() if n != 4})
    (lake / OWNERS_B).mkdir()
    _run(lake, tmp_path / "derived", [OWNERS, OWNERS_B])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["held"]
    assert r["lost_with_owners"] == N  # the 12 of OWNERS_B, not 13
