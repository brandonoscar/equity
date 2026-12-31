"""docs/state_sheets/buyer: every rule a buyer reads names its source and who has to confirm it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

PAGES = Path(__file__).resolve().parents[1] / "docs" / "state_sheets" / "buyer"
RULE_HEADER = "| Question | Rule, in the law's words | What it does to a lead | Confirm |"
CONFIRMERS = {"For Brandon", "For a lawyer"}


def rule_rows(text: str) -> list[list[str]]:
    lines = text.splitlines()
    start = lines.index(RULE_HEADER) + 2
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


@pytest.mark.parametrize("name", ["pa.md", "ny.md", "oh.md", "all_states.md"])
def test_every_rule_has_a_source_and_a_confirmer(name: str) -> None:
    rows = rule_rows((PAGES / name).read_text())
    assert len(rows) >= 5
    for row in rows:
        assert len(row) == 4, row
        question, rule, effect, confirm = row
        assert re.search(r"\]\(https://[^)\s]+\)", rule), f"{name}: no source for {question!r}"
        assert effect, f"{name}: {question!r} doesn't say what it does to a lead"
        assert confirm in CONFIRMERS, f"{name}: {question!r} is confirmed by {confirm!r}"


@pytest.mark.parametrize("name", ["pa.md", "ny.md", "oh.md", "all_states.md"])
def test_no_page_claims_to_be_approved(name: str) -> None:
    assert "**Nothing here is approved" in (PAGES / name).read_text()


def test_a_rule_with_no_source_is_caught() -> None:
    page = f"{RULE_HEADER}\n|---|---|---|---|\n| Homestead? | None. | Fine. | For Brandon |\n"
    (row,) = rule_rows(page)
    assert not re.search(r"\]\(https://[^)\s]+\)", row[1])
