"""Checks for PR 400 expected to pass (rejections across states). Invented names."""

from __future__ import annotations

from pathlib import Path

import pytest

from equity.matching import resolve
from equity.matching.resolve import run

from .test_crossstate import _at, _roll
from .test_pr400_review import HOME, _debts, _lookup, _matches


@pytest.mark.parametrize(("debtor", "owner", "mail"), [
    # same name, owner mailed in the debtor's state but another ZIP: no lead
    ("ANN TESTOWNER", "TESTOWNER ANN", _at("40 CEDAR TEST ST", "TESTCITY", "TX", "77001")),
    # suffix conflict at the same address
    ("ANN TESTOWNER JR", "TESTOWNER ANN SR", HOME),
    # surname only at the same ZIP
    ("TESTOWNER", "TESTOWNER", _at("40 CEDAR TEST ST", "TESTVILLE", "TX", "75001")),
    # case and whitespace differ, other ZIP: still no lead
    ("ann   testowner", "TESTOWNER  ANN", _at("40 CEDAR TEST ST", "TESTCITY", "TX", "77002")),
])  # fmt: skip
def test_rejections_hold_across_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, debtor: str, owner: str, mail: dict
) -> None:
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", debtor, HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    _roll(
        lk,
        "fl.t.parcels",
        [("12086-1", owner, mail, _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"))],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m for m in _matches(via) if m[0] == "12086-1"] == []


def test_same_name_and_zip_across_states_is_review_not_auto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    _roll(
        lk,
        "fl.t.parcels",
        [
            (
                "12086-1",
                "TESTOWNER ANN",
                _at("40 CEDAR TEST ST", "TESTVILLE", "TX", "75001"),
                _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"),
            )
        ],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m[:3] for m in _matches(via) if m[0] == "12086-1"] == [
        ("12086-1", "person_name_zip", "review")
    ]


def test_an_llc_with_a_persons_name_is_not_a_person_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    _roll(
        lk,
        "fl.t.parcels",
        [
            (
                "12086-1",
                "ANN TESTOWNER LLC",
                _at("40 CEDAR TEST ST", "TESTVILLE", "TX", "75001"),
                _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"),
            )
        ],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m for m in _matches(via) if m[0] == "12086-1"] == []


def test_the_lookup_is_byte_identical_when_built_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lk = tmp_path / "lake"
    _roll(
        lk,
        "fl.t.parcels",
        [
            (
                f"12086-{n}",
                f"TESTOWNER P{n}",
                _at(f"{n} CEDAR TEST ST", "TESTVILLE", "TX", "75001"),
                _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"),
            )
            for n in range(50)
        ],
    )
    monkeypatch.setattr(
        resolve,
        "STATES",
        {"FL": {"debtors": [], "owners": ["fl.t.parcels"]}, "TX": {"debtors": [], "owners": []}},
    )
    a, b = _lookup(lk, tmp_path / "a"), _lookup(lk, tmp_path / "b")
    fa, fb = a / "TX" / "fl.t.parcels.parquet", b / "TX" / "fl.t.parcels.parquet"
    assert fa.read_bytes() == fb.read_bytes()
