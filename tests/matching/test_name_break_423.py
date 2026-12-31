"""The second adversarial review of the name reader (PR 423, 2026-12-30), groups 2 to 6.

Each case was read worse than main before the fix. Every name is invented; "main" in a
comment is origin/main's debtor_name_variants on the same string. Group 1 (an initial and a
common surname) is in test_name_break_initials.py.
"""

from __future__ import annotations

import re

import pytest

from equity.matching.names import debtor_name_variants

STOP = {"JR", "SR", "II", "III", "IV", "AND", "OR", "ETAL", "ET", "AL", "TR", "TRUSTEE", "TTEE",
        "MR", "MRS", "MS", "DR", "THE", "OF", "C/O", "CO", "ATTN"}  # fmt: skip


def key(s: str) -> str:
    """The matcher's name_key."""
    words = re.sub(r"[^A-Z0-9]+", " ", s.upper()).split()
    return " ".join(sorted({w for w in words if w not in STOP}))


def keys(raw: str) -> set[str]:
    return {key(v) for v, _ in debtor_name_variants(raw)}


# --- 2. TOD closing the string was read out as a role (transfer on death), but after & or AND
# it is a given name: 'ZORVAN MARY & TOD' is Mary and Tod Zorvan (main: both).
@pytest.mark.parametrize("raw", ["ZORVAN MARY & TOD", "ZORVAN MARY K & TOD", "ZORVAN MARY AND TOD"])
def test_closing_tod_after_and_is_a_given_name(raw: str) -> None:
    assert key("ZORVAN TOD") in keys(raw)


def test_closing_tod_alone_is_still_transfer_on_death() -> None:
    assert keys("ZORVAN MARY K TOD") == {key("ZORVAN MARY K")}


# --- 3. A trade word (MATCH_BUSINESS_WORDS) or a closing L P made a joint of people a company,
# dropping every person in it. main splits all of these.
@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("QUARRY QUELLIN & MARY", {"QUARRY QUELLIN", "QUARRY MARY"}),
        ("JOHN QUARRY & MARY", {"JOHN QUARRY", "MARY QUARRY"}),
        ("JOHN & MARY QUARRY", {"JOHN QUARRY", "MARY QUARRY"}),
        ("TRIBE QUELLIN & MARY", {"TRIBE QUELLIN", "TRIBE MARY"}),
        ("SERVICE QUELLIN & MARY", {"SERVICE QUELLIN", "SERVICE MARY"}),
        ("ZORVAN TIMBER & MARY", {"ZORVAN TIMBER", "ZORVAN MARY"}),
        ("ZORVAN JOHN BAPTIST & MARY", {"ZORVAN JOHN BAPTIST", "ZORVAN MARY"}),
        ("ZORVAN MARY & QUELLIN L P", {"ZORVAN MARY", "QUELLIN L P"}),
    ],
)
def test_trade_word_in_a_persons_name_keeps_the_people(raw: str, want: set[str]) -> None:
    got = keys(raw)
    assert {key(w) for w in want} <= got, f"{raw!r}: {got}"


# ... while a trade word that stands as a business would still makes a company.
@pytest.mark.parametrize(
    "raw",
    [
        "ZORBEK SAND & GRAVEL",
        "J & W TRUCKING",
        "ZORBEK & PELLMOR RENTALS",
        "ZORBEK WELDING AND REPAIR SERVICE",
        "JOHN & MARY ZORBEK FARMS PTNS",
        "ZORBEK FAMILY L P",
        "ZORVAN MARY & QUELLIN FAMILY L P",
    ],
)
def test_trade_word_as_a_business_is_a_company(raw: str) -> None:
    assert debtor_name_variants(raw) == []


# --- 4. Role words (EXECUTOR, POA, INDIVIDUALLY, AIF, HEIR OF, BY ... AIF) read out between two
# people left one glued four-word 'person'. main: no variant for all of these.
@pytest.mark.parametrize(
    "raw",
    [
        "ZORVAN JOHN EXECUTOR QUELLIN MARY",
        "ZORVAN JOHN POA QUELLIN MARY",
        "ZORVAN JOHN INDIVIDUALLY QUELLIN MARY",
        "QUELLIN MARY BY ZORVAN JOHN AIF",
        "ZORVAN JOHN, HEIR OF QUELLIN MARY",
        "ZORVAN JOHN AS EXECUTOR OF THE ESTATE OF QUELLIN MARY",
        "ZORVAN JOHN ESTATE QUELLIN MARY EXECUTRIX",
    ],
)
def test_role_words_never_glue_two_people(raw: str) -> None:
    both = {"ZORVAN", "QUELLIN"}
    glued = [v for v, _ in debtor_name_variants(raw) if both <= set(key(v).split())]
    assert not glued, f"{raw!r} glued {glued}"


# A trustee's OF parts two renderings: it is no glue, and a family trust's one-word name (main
# and the tree before: ZORVAN QUELLIN, invented) names nobody.
def test_trustee_of_a_family_trust_names_only_the_trustee() -> None:
    raw = "ZORVAN JOHN SUCCESSOR TRUSTEE OF THE QUELLIN FAMILY TRUST"
    assert debtor_name_variants(raw) == [("ZORVAN JOHN", "trust")]


# --- 5. A later '/' rendering whose words are a subset of an earlier one was dropped as a
# repeat, but it is a different name key (a son, or the short name the debtor goes by).
@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        ("ZORVAN JOHN ALAN TR / ZORVAN ALAN", "ZORVAN ALAN"),
        ("ZORVAN MARY ANN TRUSTEE / ANN ZORVAN", "ANN ZORVAN"),
        ("ZORVAN JOHN A TR / ZORVAN JOHN", "ZORVAN JOHN"),
    ],
)
def test_shorter_slash_rendering_is_kept(raw: str, kept: str) -> None:
    assert key(kept) in keys(raw)


def test_trust_named_for_its_trustee_adds_nobody() -> None:
    assert debtor_name_variants("ORVATH MARY ANN TTEE OF THE MARY ANN") == [
        ("ORVATH MARY ANN", "trust")
    ]


# --- 6. A party printed in a fiduciary capacity became a plain 'alias', which the matcher can
# grade A against the fiduciary's own house. Read out, it now takes a kind resolve.py caps at
# review: 'estate' for an estate's executor, administrator or personal representative, 'trust'
# for an attorney in fact (there is no kind of its own for a fiduciary).
@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        ("ZORVAN JOHN AS EXECUTOR", "estate"),
        ("ZORVAN JOHN PERSONAL REPRESENTATIVE", "estate"),
        ("ZORVAN JOHN ADMINISTRATOR", "estate"),
        ("ZORVAN JOHN ATTORNEY IN FACT", "trust"),
        ("ZORVAN JOHN POA", "trust"),
    ],
)
def test_fiduciary_capacity_is_not_a_plain_alias(raw: str, kind: str) -> None:
    assert debtor_name_variants(raw) == [("ZORVAN JOHN", kind)]


def test_fiduciary_who_also_signs_individually_stays_an_alias() -> None:
    raw = "ZENDLER, MARK W., INDIVIDUALLY AND ATTORNEY IN FACT"
    assert debtor_name_variants(raw) == [("ZENDLER MARK W", "alias")]
