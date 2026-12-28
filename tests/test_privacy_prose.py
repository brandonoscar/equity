"""equity.privacy.strip_private in prose mode: running document text (a court page). Birth dates
and Social Security numbers are cut even when written in a sentence, and line breaks are kept.
All numbers and names here are made up."""

from __future__ import annotations

import re

import pytest

from equity.privacy import strip_private

# A Social-Security-shaped number (3-2-4) or a four-digit tail that any of these cases must remove.
_LEAK = re.compile(r"\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b|\b[0-9]{9}\b|\b3456\b")
_DATE_LEAK = re.compile(r"\b1970\b|\b1/2/1970\b")


@pytest.mark.parametrize(
    ("printed", "gone"),
    [
        ("His Social Security Number is 000-12-3456 per the filing.", "000-12-3456"),
        ("SSN of the Defendant is 000-00-0000, the court found.", "000-00-0000"),
        ("The deposit account 000-12-3456 was later frozen.", "000-12-3456"),
        ("The last four digits of his SSN are 3456.", "3456"),
        ("Account ending, last four digits are 3456 on file.", "3456"),
        ("Birthdate: 1/2/1970 as stated in the petition.", "1/2/1970"),
        ("Defendant DOB: 2 January 1970 of record.", "1970"),
        ("born on the 2nd day of January, 1970, in the county.", "1970"),
    ],
)
def test_running_text_leaks_are_cut(printed: str, gone: str) -> None:
    out = strip_private(printed, prose=True)
    assert gone not in out
    assert not _LEAK.search(out)
    assert out != printed


def test_a_whole_page_has_zero_leaks() -> None:
    page = (
        "IN THE DISTRICT COURT\n"
        "The Defendant, whose Social Security Number is 000-12-3456, and whose\n"
        "Birthdate: 1/2/1970, is liable jointly and severally for the judgment.\n"
        "The last four digits of the plaintiff's SSN are 3456.\n"
        "A guarantor born on the 2nd day of January, 1970 is also bound.\n"
        "Reference bare 000-00-0000 appears in the margin.\n"
    )
    out = strip_private(page, prose=True)
    assert not _LEAK.search(out), out
    assert not _DATE_LEAK.search(out), out


def test_line_breaks_are_kept() -> None:
    page = "Page one line\nDefendant SSN: 000-00-0000 here\nThird line stays"
    out = strip_private(page, prose=True)
    assert out.split("\n") == ["Page one line", "Defendant here", "Third line stays"]
    # A field value (prose=False) still collapses to one line, as before.
    assert "\n" not in strip_private(page)


@pytest.mark.parametrize(
    "text",
    [
        "Parcel 12-34-567-890 was sold on page 3 of the roll.",
        "Case number 2020-CV-1234 was filed in 2020.",
        "He was born in 1970 and moved away.",
        "DOB NOW permit 12345678 issued by the city.",
        "The judgment is for 3456 dollars in total.",
        "SOCIAL SECURITY ADMINISTRATION is the named party.",
        "A plain paragraph with no private data at all.",
    ],
)
def test_prose_keeps_ordinary_text(text: str) -> None:
    assert strip_private(text, prose=True) == text


def test_prose_default_matches_field_behaviour_on_names() -> None:
    # A labelled leak is cut the same way; only whitespace handling differs.
    assert strip_private("TESTOWNER ANN SSN 000-00-0000", prose=True) == "TESTOWNER ANN"
