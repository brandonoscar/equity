"""Renewal calendar (piece 13): days left to renew, only for approved, renewable states."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from equity.collect import renewal, renewal_calendar

_SOL = """\
schema_version: 1
states:
  ZZ:
    judgment_enforceable_years: 10
    lien_years: 7
    renewable: true
    renewal_years: 7
    renewal_keeps_priority: true
    statute: "Test Code 1-2-3"
    confirmed_by: "tester 2026-12-27"
  WW:
    judgment_enforceable_years: 10
    lien_years: 7
    renewable: false
    renewal_years: null
    renewal_keeps_priority: null
    statute: "Test Code 4-5-6"
    confirmed_by: "tester 2026-12-27"
  YY:
    judgment_enforceable_years: null
    lien_years: null
    renewable: null
    renewal_years: null
    renewal_keeps_priority: null
    statute: null
    confirmed_by: null
  QQ:
    judgment_enforceable_years: null
    lien_years: null
    renewable: true
    renewal_years: null
    renewal_keeps_priority: null
    statute: "Test Code 7-8-9"
    confirmed_by: "tester 2026-12-27"
"""


@pytest.fixture
def cfg(tmp_path: Path) -> Path:
    (tmp_path / "sol.yaml").write_text(_SOL, encoding="utf-8")
    return tmp_path


def test_confirmed_renewable_state_gets_a_deadline(cfg: Path) -> None:
    r = renewal("ZZ", date(2020, 1, 1), date(2025, 1, 1), cfg)
    # Deadline is the lien's end (7 years from the start), the first expiry to beat.
    assert r["renew_by"] == date(2027, 1, 1)
    assert r["renew_days_left"] == (date(2027, 1, 1) - date(2025, 1, 1)).days
    assert r["status"] == "renew on or before renew_by"
    assert r["renewal_keeps_priority"] is True


def test_unconfirmed_state_is_unknown(cfg: Path) -> None:
    r = renewal("YY", date(2020, 1, 1), date(2025, 1, 1), cfg)
    assert r["renew_by"] is None
    assert r["renew_days_left"] is None
    assert r["status"] == "unknown: state rule not confirmed"


def test_not_renewable_state_says_so(cfg: Path) -> None:
    r = renewal("WW", date(2020, 1, 1), date(2025, 1, 1), cfg)
    assert r["renew_by"] is None
    assert r["status"] == "not renewable"


def test_renewable_but_no_term_is_unknown(cfg: Path) -> None:
    r = renewal("QQ", date(2020, 1, 1), date(2025, 1, 1), cfg)
    assert r["renew_by"] is None
    assert r["status"] == "unknown: no enforcement or lien term confirmed"


def test_missing_start_date_is_unknown(cfg: Path) -> None:
    r = renewal("ZZ", None, date(2025, 1, 1), cfg)
    assert r["renew_by"] is None  # no start -> no computed deadline


def test_calendar_sorts_due_and_buckets_unknown(cfg: Path) -> None:
    rows = [
        ("j1", "ZZ", date(2019, 1, 1)),  # deadline 2026-01-01
        ("j2", "ZZ", date(2021, 1, 1)),  # deadline 2028-01-01 (later)
        ("j3", "YY", date(2020, 1, 1)),  # unknown
        ("j4", "WW", date(2020, 1, 1)),  # not renewable -> unknown bucket
    ]
    cal = renewal_calendar(rows, date(2025, 1, 1), cfg)
    assert [e["ref"] for e in cal["due"]] == ["j1", "j2"]  # soonest first
    assert cal["due"][0]["renew_days_left"] < cal["due"][1]["renew_days_left"]
    assert {e["ref"] for e in cal["unknown"]} == {"j3", "j4"}


def test_real_sol_yaml_runs_for_a_confirmed_state() -> None:
    # CA is confirmed in config/sol.yaml (renewable, enforceable 10y); smoke test the real file.
    r = renewal("CA", date(2018, 1, 1), date(2025, 1, 1))
    assert set(r) >= {"renew_by", "renew_days_left", "status", "confirmed"}
    assert r["confirmed"] is True
