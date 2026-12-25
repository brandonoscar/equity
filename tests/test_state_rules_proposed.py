"""The state-rule draft for the buyer loads, follows its schema and has no approved rule.

Nothing reads config/state_rules_proposed.yaml. A rule leaves the draft only when the buyer approves
it and Brandon copies it into a confirmed table, so approved_by must stay null here: a set value
would mean a rule was approved in the wrong place.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.config import CONFIG_DIR

DRAFT = CONFIG_DIR / "state_rules_proposed.yaml"
DOC = Path(__file__).resolve().parents[1] / "docs" / "state_rules_draft.md"
DRAFT_STATES = {
    "AK", "AL", "AR", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN",
    "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ",
    "NM", "NV", "NY", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA",
    "WI", "WV", "WY",
}  # fmt: skip
NEW_KEYS = ["federal_judgment_lien", "religious_property_enforcement", "admin_judgment_assignment"]
GARNISHMENT_KEYS = [
    "garnishee_default",
    "garnishment_traverse_days",
    "garnishment_wage_exemption",
    "bank_account_exemption",
    "charging_order_exclusive",
    "single_member_llc_exception",
]
REQUIRED = {"value", "cite", "url", "quote", "confidence", "approved_by"}
OPTIONAL = {"note", "runs_from", "disagreement"}
LIEN_METHODS = {"D", "R", "C", "E", "X"}
BOOLEAN_RULES = {"tenancy_by_entirety_exists", "community_property", "charging_order_exclusive"}


def load() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(DRAFT.read_text(encoding="utf-8"))
    return data


def all_rules(data: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    rows = [("federal", key, rule) for key, rule in data["federal"].items()]
    for state, block in data["states"].items():
        rows += [(state, key, rule) for key, rule in block["rules"].items()]
    return rows


def test_draft_loads_and_lists_every_rule_for_every_state() -> None:
    data = load()
    assert data["schema_version"] == 1
    assert data["status"] == "draft_for_approval"
    assert set(data["states"]) == DRAFT_STATES
    assert len(DRAFT_STATES) == 51  # the 50 states and DC
    keys = data["rule_keys"]
    assert keys[-9:-6] == NEW_KEYS
    assert keys[-6:] == GARNISHMENT_KEYS
    assert len(keys) == len(set(keys))
    for state, block in data["states"].items():
        assert block["name"], state
        assert list(block["rules"]) == keys, state


def test_federal_judgment_lien_rule_is_quoted() -> None:
    rule = load()["federal"]["federal_judgment_lien_28usc1962"]
    assert rule["cite"] == "28 U.S.C. 1962"
    assert "shall be a lien on the property located in such State" in rule["quote"]


def test_no_rule_is_approved() -> None:
    approved = [f"{s}.{k}" for s, k, r in all_rules(load()) if r["approved_by"] is not None]
    assert approved == [], f"approved in the draft (copy to a confirmed table instead): {approved}"


@pytest.mark.parametrize("where", ["federal", *sorted(DRAFT_STATES)])
def test_every_rule_has_the_cited_fields(where: str) -> None:
    for state, key, rule in all_rules(load()):
        if state != where:
            continue
        name = f"{state}.{key}"
        assert REQUIRED <= set(rule) <= REQUIRED | OPTIONAL, name
        assert rule["confidence"] in {"high", "medium", "low"}, name
        if rule["confidence"] == "high":
            assert rule["cite"] and rule["url"] and rule["quote"], f"{name}: high needs the text"
        if rule["value"] is None:
            assert rule.get("note"), f"{name}: a null value needs a note saying why"
        if rule["url"] is not None:
            assert str(rule["url"]).startswith(("http://", "https://")), name
        for field in ("cite", "url", "quote", "note", "disagreement"):
            assert rule.get(field) is None or isinstance(rule[field], str), name


def test_typed_values() -> None:
    for state, key, rule in all_rules(load()):
        value = rule["value"]
        if key == "judgment_lien_method":
            assert value in LIEN_METHODS, state
        if key in BOOLEAN_RULES:
            assert value is None or isinstance(value, bool), f"{state}.{key}"
        if key in {"judgment_lien_years", "judgment_enforceable_years"} and value is not None:
            assert isinstance(value, int) and value > 0, f"{state}.{key}"
            assert rule.get("runs_from"), f"{state}.{key}: a period needs runs_from"
        if key == "garnishment_traverse_days" and value is not None:
            assert isinstance(value, int) and value > 0, f"{state}.{key}"
            assert rule.get("runs_from"), f"{state}.{key}: a period needs runs_from"


def test_garnishment_keys_cover_the_buy_states_first() -> None:
    """2026-12-25 keys: the federal floor is quoted; a filled state value carries a citation."""
    data = load()
    assert "15 U.S.C. 1673" in data["federal"]["federal_wage_garnishment_limit"]["cite"]
    assert data["federal"]["federal_benefit_bank_protection"]["cite"].startswith("31 C.F.R. 212")
    rules = data["states"]
    assert rules["FL"]["rules"]["charging_order_exclusive"]["value"] is True
    assert rules["OH"]["rules"]["charging_order_exclusive"]["value"] is True
    assert rules["FL"]["rules"]["garnishment_traverse_days"]["value"] == 20
    for state, block in rules.items():
        for key in GARNISHMENT_KEYS:
            rule = block["rules"][key]
            if rule["value"] is not None:
                assert rule["cite"] and rule["url"] and rule["quote"], f"{state}.{key}"


def test_homestead_matches_the_exemptions_draft() -> None:
    """Homestead amounts are not researched twice: they must equal exemptions_proposed.yaml."""
    exemptions = yaml.safe_load((CONFIG_DIR / "exemptions_proposed.yaml").read_text())["states"]
    for state, block in load()["states"].items():
        value = block["rules"]["homestead_exemption"]["value"]
        row = exemptions[state]
        if row["kind"] == "capped":
            assert value == row["cap_usd"], state
        elif row["kind"] == "unlimited":
            assert str(value).startswith("unlimited"), state
        elif row["kind"] == "none":
            assert value == "none", state
        else:
            assert isinstance(value, str), state


def test_draft_states_are_known_to_the_summary_draft() -> None:
    summary = yaml.safe_load((CONFIG_DIR / "sol_proposed.yaml").read_text())["states"]
    assert set(load()["states"]) <= set(summary)


def test_review_page_has_a_section_per_state() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "approved_by" in text
    for state, block in load()["states"].items():
        assert f"## {block['name']} ({state})" in text, state


def test_review_page_is_generated_from_the_draft(capsys: pytest.CaptureFixture[str]) -> None:
    from equity import state_rules_page

    assert state_rules_page.main() == 0
    assert capsys.readouterr().out == DOC.read_text(encoding="utf-8"), (
        "run: uv run python -m equity.state_rules_page > docs/state_rules_draft.md"
    )
