"""The judgment list looks up only what it shows. A collect grade needs each parcel's owners, which
lie all over the owners table, so a row the grade's other checks rule out is never looked up, and
no row that could be listed is ruled out (docs/search.md, "What a search reads")."""

from __future__ import annotations

import itertools
from datetime import date
from typing import Any

import pytest

from equity import collect_grade, search
from tests.e2e.test_judgments import court  # noqa: F401

GRADES = ("A", "B", "C")
TODAY = date(2026, 6, 1)


def _row(**facts: Any) -> dict[str, Any]:
    """A recorded judgment lien that passes every check once its lookups do."""
    return {
        "grade": "A", "grade_rule": "same address", "debt_kind": "court_judgment",
        "source_id": "oh.testcounty.recorder", "doc_type": "JUDGMENT_LIEN", "amount": 50000,
        "enforce_days_left": 100, "lien_days_left": 100, "parcel_uid": "t:1",
        "mortgages_recorded": True, "parcel_value": 90000, "equity_behind_lien": 40000,
        "homestead": False, "deeds_after_debt": 0, "same_name_bankruptcies": 0, "state": "OH",
        "debtor_name": "TESTOWNER ALPHA", "deceased_flag": False, "gate_eligible": True,
        "judgment_ref": "oh.testcounty.recorder:j1", **facts}  # fmt: skip


# facts that pass, fail or leave open the checks that read nothing else
FACTS: dict[str, tuple[Any, ...]] = {
    "grade": GRADES, "amount": (50000, None), "equity_behind_lien": (40000, None, -1),
    "homestead": (False, None), "deeds_after_debt": (0, None, 2), "gate_eligible": (True, None),
    "deceased_flag": (False, None), "same_name_bankruptcies": (0, 1),
    "matcher_bankruptcy": (False, True), "parcel_uid": ("t:1", None),
}  # fmt: skip
SOLD = [{"state": "OH", "uid": "j1", "assigned_on": date(2026, 1, 5), "basis": "recorded",
         "origin": "instrument_ref", "from_uid": "a1", "assignors": ["TESTBANK"],
         "assignees": ["TESTBUYER LLC"], "case_uid": None}]  # fmt: skip
# the bankruptcy courts read so far: not known, or all of the state's up to today
COURTS: tuple[dict[str, tuple[date | None, list[str]]] | None, ...] = (None, {"OH": (TODAY, [])})


def test_no_row_that_could_have_a_wanted_grade_is_ruled_out() -> None:
    cfg = collect_grade.rubric()
    seen = set()
    for values in itertools.product(*FACTS.values()):
        r = _row(**dict(zip(FACTS, values, strict=True)))
        may = {g for g in collect_grade.ORDER if search._may_list(r, {g})}
        for owners, sold, covered in itertools.product((None, 1, 2), (None, [], SOLD), COURTS):
            known = collect_grade.checks(r, owners, cfg, sold, covered, TODAY)
            got = collect_grade.grade(known, r["grade"], cfg)
            assert got in may, (values, owners, sold, covered)
            seen.add(got)
    assert seen == set("ABCDF")  # every grade came up


def test_a_row_that_cannot_have_the_grade_is_ruled_out() -> None:
    assert search._may_list(_row(), {"A"})
    assert not search._may_list(_row(grade="B"), {"A"})  # the identity cap
    assert not search._may_list(_row(deeds_after_debt=2), {"A", "B", "C", "D"})  # a failed check
    assert not search._may_list(_row(amount=None), {"A"})  # an unknown no lookup can answer


def _looked_up(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many rows each batch looks up, from here on."""
    batches: list[int] = []
    real = collect_grade._co_owners

    def counted(con: Any, rows: list[dict[str, Any]]) -> dict[str, int]:
        batches.append(len(rows))
        return real(con, rows)

    monkeypatch.setattr(collect_grade, "_co_owners", counted)
    return batches


def test_only_the_rows_shown_are_looked_up(
    court: Any, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    every = search.judgments(court, grades=GRADES, limit=100, include_satisfied=True)
    assert len(every) > 2
    looked = _looked_up(monkeypatch)
    assert search.judgments(court, grades=GRADES, limit=2, include_satisfied=True) == every[:2]
    assert sum(looked) == 2


def test_a_grade_nothing_can_have_looks_up_nothing(
    court: Any, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    looked = _looked_up(monkeypatch)
    assert search.judgments(court, grades=("B", "C"), collect_grades="A") == []
    assert looked == []


def test_a_row_is_ruled_out_only_by_facts_the_list_still_shows(
    court: Any, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    """Where a county's recorder numbers its lots another way, the list says "can't tell" of the
    deeds and the mortgages: a deed after the debt rules out no row there."""
    for table in ("judgments_ranked", "court_judgments"):
        court.execute(f"UPDATE {table} SET deeds_after_debt = 2")
        court.execute("INSERT INTO unjoined_recorders SELECT DISTINCT 'x', left(parcel_uid, 5), 9, "
                      f"0 FROM {table} WHERE parcel_uid IS NOT NULL")  # fmt: skip
    wanted = {"A", "B", "C", "D"}
    shown = search.judgments(court, grades=GRADES, collect_grades=wanted)
    monkeypatch.setattr(search, "_may_list", lambda _r, _wanted: True)
    assert any(r["parcel_uid"] for r in shown)
    assert shown == search.judgments(court, grades=GRADES, collect_grades=wanted)
