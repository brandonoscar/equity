"""The role words that should send a name to the reader at match time (names.ROLE_MARK).

resolve.py reads a name only when NAME_MARK matches it, and NAME_MARK misses these: each test
says the word is marked, that main's marks miss it, and what the reader gives. Invented names.
"""

from __future__ import annotations

import re

import pytest

from equity.matching import resolve
from equity.matching.names import ROLE_MARK, debtor_name_variants

CASES = [
    # word, raw string, the reading
    ("HEIR", "ZORVAN JOHN -HEIR", [("ZORVAN JOHN", "estate")]),
    ("DEC", "ZORVAN MARY DEC", [("ZORVAN MARY", "estate")]),
    ("TOD", "ZORVAN JOHN A TOD", [("ZORVAN JOHN A", "alias")]),
    ("AIF", "ZORVAN, JOHN W. BY AIF", [("ZORVAN JOHN W", "alias")]),
    ("AIF", "ZORVAN JOHN AIF", [("ZORVAN JOHN", "trust")]),
    ("POA", "ZORVAN JOHN BY HIS POA", [("ZORVAN JOHN", "alias")]),
    ("INDIVIDUALLY", "ZORVAN JOHN INDIVIDUALLY", [("ZORVAN JOHN", "alias")]),
    ("SUCCESSOR", "ZORVAN JOHN SUCCESSOR EXECUTOR", [("ZORVAN JOHN", "estate")]),
    ("EXEC", "ZORVAN JOHN EXEC", [("ZORVAN JOHN", "estate")]),
    ("EXECUTRIX", "ZORVAN MARY EXECUTRIX", [("ZORVAN MARY", "estate")]),
    ("ADM", "ZORVAN JOHN -ADM", [("ZORVAN JOHN", "estate")]),
    ("ADMINISTRATOR", "ZORVAN JOHN ADMINISTRATOR", [("ZORVAN JOHN", "estate")]),
    ("PERSONAL REPRESENTATIVE", "ZORVAN JOHN PERSONAL REPRESENTATIVE", [("ZORVAN JOHN", "estate")]),
    ("ATTORNEY IN FACT", "ZORVAN JOHN ATTORNEY IN FACT", [("ZORVAN JOHN", "trust")]),
]


@pytest.mark.parametrize(("word", "raw", "reading"), CASES)
def test_role_word_is_marked_and_read(word: str, raw: str, reading: list[tuple[str, str]]) -> None:
    text = raw.upper().replace(".", "")
    assert re.search(ROLE_MARK, text).group(0) == word  # type: ignore[union-attr]
    assert not re.search(resolve.NAME_MARK, text)  # main's marks miss it
    assert debtor_name_variants(raw) == reading


@pytest.mark.parametrize(
    "raw",
    [
        "ZORVAN MARK, LLC BY AIF",  # a company signing through an agent: no person
        "QUELLIN MARY BY ZORVAN JOHN AIF",  # two people around the role: no variant, as main
        "ZORVAN JOHN, HEIR OF QUELLIN MARY",
    ],
)
def test_marked_strings_that_give_no_person(raw: str) -> None:
    assert re.search(ROLE_MARK, raw.upper())
    assert debtor_name_variants(raw) == []


def test_given_names_are_not_marked() -> None:
    """TOD and DEC are marked only as whole words: TODD and DECKER are names."""
    for raw in ("ZORVAN TODD", "DECKER JOHN", "ZORVAN HEIRLOOM LLC", "ADMIRAL ZORVAN"):
        assert not re.search(ROLE_MARK, raw)
