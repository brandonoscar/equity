"""The state-rule review page renders draft rules for the approver, including the garnishment and
charging-order keys, and never presents a null as a rule."""

from __future__ import annotations

from typing import Any

from equity import state_rules_page


def _rule(value: Any, **extra: Any) -> dict[str, Any]:
    rule: dict[str, Any] = {
        "value": value,
        "cite": "Test Code 1.1",
        "url": "https://example.test/1.1",
        "quote": "test words",
        "confidence": "high",
        "approved_by": None,
    }
    rule.update(extra)
    return rule


def _data() -> dict[str, Any]:
    unknown = {"value": None, "cite": None, "url": None, "quote": None, "confidence": "low",
               "approved_by": None, "note": "Not researched in this pass."}  # fmt: skip
    return {
        "researched_on": "2026-12-25",
        "federal": {"federal_wage_garnishment_limit": _rule("25% cap")},
        "states": {
            "AA": {
                "name": "Testland",
                "rules": {
                    "garnishee_default": _rule("default judgment against the garnishee"),
                    "garnishment_traverse_days": _rule(20, runs_from="garnishee's answer"),
                    "garnishment_wage_exemption": _rule("head of family exempt"),
                    "bank_account_exemption": dict(unknown),
                    "charging_order_exclusive": _rule(True),
                    "single_member_llc_exception": _rule("yes, | with a pipe"),
                },
            },
            "BB": {
                "name": "Otherland",
                "rules": {key: dict(unknown) for key in state_rules_page.GARNISHMENT_KEYS},
            },
        },
    }


def test_every_garnishment_key_has_a_label() -> None:
    for key in state_rules_page.GARNISHMENT_KEYS:
        assert key in state_rules_page.LABELS
    assert "federal_wage_garnishment_limit" in state_rules_page.LABELS
    assert "federal_benefit_bank_protection" in state_rules_page.LABELS


def test_state_section_shows_values_citations_and_unknowns() -> None:
    page = state_rules_page.render(_data(), generator_note=False)
    assert "## Testland (AA)" in page
    assert "| Days to contest the garnishee's answer | 20 (from garnishee's answer) |" in page
    assert "| Charging order is the exclusive remedy (LLC interest) | yes |" in page
    assert "| Bank account exemption | **unknown** |" in page
    assert "[Test Code 1.1](https://example.test/1.1)" in page
    assert "yes, \\| with a pipe" in page  # a pipe in a value cannot break the table
    assert "Note: Not researched in this pass." in page
    assert "Federal wage garnishment limit (15 U.S.C. 1673)" in page


def test_coverage_table_lists_only_states_with_a_value() -> None:
    page = state_rules_page.render(_data(), generator_note=False)
    assert "## Garnishment and charging orders: which states have a draft value" in page
    assert "| Charging order is the exclusive remedy (LLC interest) | AA | 1 |" in page
    assert "| Bank account exemption | — | 2 |" in page


def test_no_coverage_table_without_the_keys() -> None:
    data = _data()
    data["states"] = {"AA": {"name": "Testland", "rules": {"judgment_lien_method": _rule("D")}}}
    page = state_rules_page.render(data, generator_note=False)
    assert "Garnishment and charging orders" not in page


def test_real_draft_marks_the_new_keys_unapproved_and_shows_them() -> None:
    data = state_rules_page.load()
    for block in data["states"].values():
        for key in state_rules_page.GARNISHMENT_KEYS:
            assert block["rules"][key]["approved_by"] is None
    page = state_rules_page.render(data)
    assert "| Charging order is the exclusive remedy (LLC interest) | yes |" in page
    assert "Fla. Stat. 605.0503(3)" in page
