"""The generator never proposes a release-worded name as a lien (quality/hidden_types.py).

Needs the owner's generator patch (PR body, "Lines for the owner"): without it these fail, as
does tests/test_type_corrections.py::test_committed_table_matches_the_generator.
"""

from __future__ import annotations

import pytest
from quality.hidden_types import LIEN_SUBTYPES, CodeEntry, corrections


def typed(name: str) -> str | None:
    """The proposed type for one made-up OTHER code, or None when it goes to review."""
    confident, _review = corrections([CodeEntry("zz.test.recorder_index", "C1", name, "OTHER")])
    return confident[0].to if confident else None


@pytest.mark.parametrize(
    ("name", "want"),
    [
        ("SAT JUDGMENT", "RELEASE"),
        ("RELSE JUDGMENT", "RELEASE"),
        ("RELSE FED TAX LIEN", "RELEASE"),
        ("RELEAS JUDGMENT", "RELEASE"),
        ("DSCHG FED TAX LIEN", "RELEASE"),
        ("CANC JUDGMENT LIEN", "RELEASE"),
        ("WITHDRAWL OF FEDERAL TAX LIEN", "RELEASE"),
        ("TERM. OF CONSTRUCTION LIEN", "RELEASE"),
        ("PT REL JUDGMENT", "PARTIAL_RELEASE"),
        ("PARTL REL JUDGMENT", "PARTIAL_RELEASE"),
        ("PTL REL FED TAX LIEN", "PARTIAL_RELEASE"),
        ("ORDER VACATING JUDGMENT", None),
        ("DIS/FED TAX LIEN", None),
        ("CLERKS LIEN - TESTBOARD BD SAT", None),
        ("SAT. JUDGMENT", None),
    ],
)
def test_release_worded_name_is_release_or_review(name: str, want: str | None) -> None:
    assert typed(name) == want


@pytest.mark.parametrize("name", ["JUDGMENT LIEN DIS VET", "FED TAX LIEN ANTI-TERRORISM"])
def test_true_lien_keeps_its_lien_type(name: str) -> None:
    assert typed(name) in LIEN_SUBTYPES
