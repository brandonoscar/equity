"""docs/state_rules_draft.md, the review page for the state-rule draft, made from
config/state_rules_proposed.yaml. Nothing here applies a rule: the page is for the approver.

    uv run python -m equity.state_rules_page > docs/state_rules_draft.md
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR

DRAFT = CONFIG_DIR / "state_rules_proposed.yaml"

LABELS = {
    "judgment_lien_method": "Lien method (D/R/C/E/X)",
    "judgment_lien_creation": "How the lien is created",
    "judgment_lien_years": "Lien duration (years)",
    "judgment_enforceable_years": "Judgment enforceable (years)",
    "judgment_renewal": "Renewal / revival",
    "renewal_keeps_priority": "Renewal keeps priority",
    "judgment_dormancy": "Dormancy",
    "judgment_interest_basis": "Post-judgment interest basis",
    "tolling_bankruptcy": "Pause: bankruptcy",
    "tolling_appeal": "Pause: appeal / supersedeas",
    "tolling_debtor_absence": "Pause: debtor absence",
    "tolling_death": "Pause or effect: death",
    "old_mortgage_expiry": "Old mortgages (expiry of record)",
    "tenancy_by_entirety_exists": "Tenancy by the entirety exists",
    "tbe_creditor_of_one_spouse": "TBE: creditor of one spouse",
    "community_property": "Community property state",
    "homestead_exemption": "Homestead exemption",
    "homestead_declaration_required": "Homestead declaration required",
    "hoa_superpriority": "HOA superpriority",
    "mechanics_lien_enforcement_deadline": "Mechanic's lien: suit deadline",
    "foreclosure_surplus": "Foreclosure surplus",
    "tax_sale_surplus": "Tax-sale surplus",
    "judgment_assignment": "Judgment assignment",
    "federal_judgment_lien": "Federal judgment as a lien on land",
    "religious_property_enforcement": "Enforcing against religious-corporation property",
    "admin_judgment_assignment": "Administrative judgments: assignable or saleable",
    "federal_tax_lien_refiling": "Federal tax lien refiling",
    "federal_tax_collection_period": "Federal tax collection period (years)",
    "bankruptcy_stay_extension": "Bankruptcy stay extension (11 U.S.C. 108(c))",
    "federal_judgment_lien_28usc1962": "Federal judgment lien (28 U.S.C. 1962)",
}

_PARAGRAPHS = (
    ("# State rule tables: drafts for the buyer's approval"),
    (
        "**Status: draft. Nothing on this page is applied.** These are proposed "
        "rules, researched on {dates}, for the buyer (the legal decision-maker) to "
        "check, correct and approve. No code reads them. A rule is used only "
        "after the buyer approves it and it is copied into a confirmed table; until "
        "then every rule keeps `approved_by: null` in "
        "`config/state_rules_proposed.yaml`, and a test fails if any is set "
        "there."
    ),
    (
        "How to review: mark each row in the last column (OK, or the corrected "
        "value and citation). Rows marked **unknown** were not found; rows marked"
        " *Sources disagree* need a decision."
    ),
    (
        "Confidence: **high** = statute text read (official site, or a verbatim "
        "copy that names the official source); **medium** = secondary source, or "
        "statute text from an older copy (dated in the note); **low** = unclear "
        "or not verified. Lien method codes: D = docketing by the court clerk, R "
        "= recording in the land records, C = certificate filed with the court "
        "clerk (Ohio), E = recorded execution only, X = no general judgment lien."
    ),
    (
        "Source data: `config/state_rules_proposed.yaml` (this page is generated "
        "from it{gen}). Homestead amounts repeat "
        "`config/exemptions_proposed.yaml`; the one-line 51-state summary stays "
        "in `config/sol_proposed.yaml`."
    ),
)
HEADER = "\n\n".join(_PARAGRAPHS) + "\n"


TABLE_HEAD = (
    "| Rule | Draft value | Citation | Confidence | Buyer: OK / change |\n|---|---|---|---|---|"
)


def _value(rule: Mapping[str, Any]) -> str:
    v = rule.get("value")
    if v is None:
        return "**unknown**"
    if isinstance(v, bool):
        return "yes" if v else "no"
    text = str(v)
    if rule.get("runs_from"):
        text += f" (from {rule['runs_from']})"
    return text


def _cite(rule: Mapping[str, Any]) -> str:
    cite, url = rule.get("cite"), rule.get("url")
    if cite and url:
        return f"[{cite}]({url})"
    return str(cite) if cite else "—"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _section(title: str, rules: Mapping[str, Mapping[str, Any]]) -> list[str]:
    out = [f"## {title}", "", TABLE_HEAD]
    for key, rule in rules.items():
        out.append(f"| {LABELS.get(key, key)} | {_cell(_value(rule))} | {_cell(_cite(rule))} | "
                   f"{rule['confidence']} | |")  # fmt: skip
    out.append("")
    for key, rule in rules.items():
        parts = [f"- **{LABELS.get(key, key)}.**"]
        if rule.get("quote"):
            parts.append(f"Text: “{rule['quote']}”")
        if rule.get("note"):
            parts.append(f"Note: {rule['note']}")
        if rule.get("disagreement"):
            parts.append(f"**Sources disagree:** {rule['disagreement']}")
        if len(parts) > 1:
            out.append(" ".join(parts).replace("\n", " "))
    out.append("")
    return out


def render(data: Mapping[str, Any], generator_note: bool = True) -> str:
    dates = data.get("researched_on_all") or str(data["researched_on"])
    gen = (
        "; `uv run python -m equity.state_rules_page > docs/state_rules_draft.md`"
        if generator_note
        else ""
    )
    lines = [HEADER.format(dates=dates, gen=gen)]
    lines += _section("Federal rules (all states)", data["federal"])
    for code, block in data["states"].items():
        lines += _section(f"{block['name']} ({code})", block["rules"])
    return "\n".join(lines).rstrip("\n") + "\n"


def load(path: Path = DRAFT) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def main() -> int:
    import sys

    sys.stdout.write(render(load()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
