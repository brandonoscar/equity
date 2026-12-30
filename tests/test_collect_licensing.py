"""The licensing check of the collect grade: an unanswered question reads unknown and never
fails; only a known bar does. The gate's own rules (config/action_gate.yaml) give the blocks."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from equity.collect_grade import GATE_BARS, checks, grade, rubric
from equity.matching.gate import BLOCKS, LICENSING, Candidate, Rules, check, load_rules

TODAY = date(2026, 6, 1)
ROW: dict[str, Any] = {
    "state": "OH", "judgment_ref": "oh.testcounty.liens:i1", "source_id": "oh.testcounty.liens",
    "doc_type": "JUDGMENT_LIEN", "debt_kind": "court_judgment", "grade": "A",
    "grade_rule": "lien_names_parcel", "amount": 45000.0, "recorded_on": date(2024, 1, 2),
    "enforce_days_left": 900, "enforce_until": date(2028, 12, 1), "lien_days_left": 900,
    "equity_behind_lien": 90000.0, "parcel_uid": "39001-0001", "parcel_value": 200000.0,
    "homestead": False, "deeds_after_debt": 0, "mortgages_recorded": True,
    "same_name_bankruptcies": 1, "deceased_flag": False,
}  # fmt: skip
CLEAN = Candidate(
    rule_ids=("lien_names_parcel", "person_name_address"), decision="auto",
    debt_kind="court_judgment", debt_date=date(2024, 1, 2), bankruptcy_checked=True,
    equity_est=90000.0, homestead=False, death_checked=True, suppression_checked=True,
    terminators_covered=True,
)  # fmt: skip


def _gated(blocks: tuple[str, ...]) -> tuple[dict[str, dict[str, str]], str]:
    cfg = rubric()
    cl = checks({**ROW, "gate_eligible": not blocks, "gate_blocks": list(blocks)}, 1, cfg)
    return {c["check"]: c for c in cl}, grade(cl, "A", cfg)


def _rules(licensing: str | None) -> Rules:
    return Rules(min_identifiers=2, max_age_days=None, licensing=licensing, judgment_years=5,
                 homestead_blocks_lien=None, freshness_check=False)  # fmt: skip


def test_no_licensing_decision_keeps_a_real_grade_and_is_named() -> None:
    blocks = check(CLEAN, _rules(None), TODAY)
    assert blocks == ("licensing_unknown",)  # the one thing left open
    got, letter = _gated(blocks)
    assert got["licensing"]["status"] == "unknown"
    assert "licensing not decided for the state" in got["licensing"]["fact"]
    assert not [c for c in got.values() if c["status"] == "fail"]
    # holder, bankruptcy and licensing are the open questions: three, so a C, not an F
    assert sorted(n for n, c in got.items() if c["status"] == "unknown") == [
        "bankruptcy", "holder", "licensing"]  # fmt: skip
    assert letter == "C"


def test_todays_config_fails_no_judgment_for_licensing() -> None:
    """config/action_gate.yaml as it is: a state with no decision never makes an F by itself."""
    for state in ("NY", "PA", "OH", "FL"):
        rules = load_rules(state)
        if rules.licensing is not None:
            continue  # the owner has since decided it
        got, letter = _gated(check(CLEAN, rules, TODAY))
        assert got["licensing"]["status"] == "unknown" and letter != "F", state


@pytest.mark.parametrize("answer", sorted(LICENSING))
def test_an_answer_is_used_as_given(answer: str) -> None:
    got, letter = _gated(check(CLEAN, _rules(answer), TODAY))
    barred = answer == "required_unlicensed"
    assert got["licensing"]["status"] == ("fail" if barred else "pass")
    assert (letter == "F") is barred


def test_every_gate_block_is_a_bar_or_a_named_unknown() -> None:
    assert set(BLOCKS) >= GATE_BARS
    for block in BLOCKS:
        got, _ = _gated((block,))
        assert got["licensing"]["status"] == ("fail" if block in GATE_BARS else "unknown"), block
        if block != "licensing_unknown":
            assert block in got["licensing"]["fact"]
    # a bar beside unanswered questions is still a bar
    got, letter = _gated(("bankruptcy_not_checked", "licensing_unknown", "protected_person"))
    assert got["licensing"]["status"] == "fail" and letter == "F"


def test_a_bar_holds_even_when_another_record_of_the_debtor_is_clear() -> None:
    """The index keeps one answer per debtor: eligible when any record is, with every block."""
    for eligible in (True, None):
        row = {**ROW, "gate_eligible": eligible, "gate_blocks": ["protected_person"]}
        c = next(x for x in checks(row, 1, rubric()) if x["check"] == "licensing")
        assert c["status"] == "fail" and "protected_person" in c["fact"]


def test_a_release_the_gate_saw_leaves_standing_open() -> None:
    """The gate's blocks are per debtor: a release of one debt is not surely this judgment's,
    and is not dropped either."""
    got, _ = _gated(("released",))
    assert got["standing"]["status"] == "unknown" and "release" in got["standing"]["fact"]


def test_a_gate_that_never_ran_is_unknown() -> None:
    cl = checks({**ROW, "gate_eligible": None, "gate_blocks": None}, 1, rubric())
    c = next(x for x in cl if x["check"] == "licensing")
    assert c["status"] == "unknown" and "licensing not set" in c["fact"]
