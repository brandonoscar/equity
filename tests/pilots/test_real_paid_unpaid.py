"""Golden pilot cases run through the platform's OWN paid/unpaid logic.

The pilot lead check asks, among other things, "is this judgment still unpaid?" That question is
answered in production by equity.intake_docket.paid() and unpaid_satisfactions(). These tests feed
synthetic dockets (golden_dockets.json, modeled on leads checked by hand but carrying no real
names, case numbers or dollar figures) straight into those two functions and assert the entries
they return. If a change to intake_docket's logic makes it disagree with a recorded case, the
mismatch shows up here — the test exercises shipped code, not a copy of its rules.

Checks that no pure function covers yet (identity grade, still-owns/conveyed-out) are listed in
GAPS.md and marked xfail in test_gaps.py, so they are tracked rather than silently passing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from equity import intake_docket

HERE = Path(__file__).parent
CASES: list[dict[str, Any]] = json.loads((HERE / "golden_dockets.json").read_text())["cases"]


def _entries(events: list[dict[str, Any]]) -> list[int]:
    return sorted(e["entry"] for e in events)


def test_paid_and_unpaid_match_the_real_intake_logic() -> None:
    wrong: list[str] = []
    for c in CASES:
        facts = c["facts"]
        got_paid = _entries(intake_docket.paid(facts))
        got_unpaid = _entries(intake_docket.unpaid_satisfactions(facts))
        want_paid = sorted(c["expect_paid_entries"])
        want_unpaid = sorted(c["expect_unpaid_entries"])
        if got_paid != want_paid:
            wrong.append(f"{c['id']}: paid entries {got_paid}, expected {want_paid}")
        if got_unpaid != want_unpaid:
            wrong.append(f"{c['id']}: unpaid entries {got_unpaid}, expected {want_unpaid}")
    assert not wrong, "intake_docket paid/unpaid disagrees with recorded cases:\n" + "\n".join(
        wrong
    )


def test_case_ids_unique_and_nonempty() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) >= 9


def test_fixtures_carry_no_real_identifiers() -> None:
    # every docket field here must be structural: synthetic docket numbers, event kinds/dates/
    # entry numbers and generic text. No dollar figures, names or addresses may appear.
    allowed_kinds = {
        "judgment",
        "satisfaction",
        "partial_satisfaction",
        "satisfaction_motion",
        "execution",
        "assignment",
        "vacatur",
        "class_settlement",
    }
    for c in CASES:
        assert str(c["facts"]["docket_number"]).startswith("TEST-"), (
            f"{c['id']} docket not synthetic"
        )
        for e in c["facts"]["events"]:
            assert e["kind"] in allowed_kinds, f"{c['id']} unexpected event kind {e['kind']}"
            assert not any(ch.isdigit() for ch in e.get("text", "")), (
                f"{c['id']} digits in event text"
            )
