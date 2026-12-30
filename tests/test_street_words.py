"""USPS Publication 28 spellings in street_norm: the full suffix and unit tables."""

from __future__ import annotations

import duckdb
import pytest

from equity.matching import review


def _norm(addr: str) -> str:
    con = duckdb.connect()
    review.street_macro(con)
    row = con.execute("SELECT street_norm(?)", [addr]).fetchone()
    assert row is not None
    return str(row[0])


def test_table_covers_both_appendices() -> None:
    words = review.pub28_words()
    assert len(words) >= 580
    assert set(words.values()) >= {"AVE", "BLVD", "CTR", "HTS", "XING", "APT", "STE", "BLDG"}
    # A standard abbreviation is its own spelling, and every word is one upper-case token.
    assert all(words[std] == std for std in set(words.values()))
    assert all(w.isalpha() and w.isupper() for w in words)


def test_hand_entries_agree_with_publication_28() -> None:
    """The hand-kept WORDS entries never contradict the USPS table they extend."""
    pub = review.pub28_words()
    for word, std in review.WORDS.items():
        assert pub.get(word, std) == std, word


@pytest.mark.parametrize(("a", "b"), [
    ("12 LAKE SHORE BOULEVARD", "12 Lake Shore Blvd"),
    ("40 CRESCENT HEIGHTS APARTMENT 3", "40 Cres Hts Apt 3"),
    ("9 CENTRE PARKWAY SUITE 200", "9 Center Pkwy Ste 200"),
    ("7 MILL CROSSING", "7 Mill Xing"),
    ("101 HARBOR VIEW EXTENSION", "101 Hbr Vw Ext"),
    ("15 ELM STREET BUILDING B", "15 Elm St Bldg B"),
])  # fmt: skip
def test_spellings_meet(a: str, b: str) -> None:
    assert _norm(a) == _norm(b)


def test_distinct_suffixes_stay_distinct() -> None:
    assert _norm("100 MEADOWS LN") != _norm("100 MEADOW LN")
    assert _norm("5 OAK CT") != _norm("5 OAK CIR")


@pytest.mark.parametrize(
    "line",
    ["Unknown", "ADDRESS UNKNOWN", "UNKNOWN ADDRESS, NO FORWARDING", "NO ADDRESS", "No St Address",
     "GENERAL DELIVERY", "P.O. BOX", "0 PO BOX", "N/A", "NONE", "RETURNED MAIL", "NOT ON FILE",
     "BAD ADDRESS - RETURNED MAIL", "NOT DELIVERABLE AS ADDRESSED", "HOMELESS", "TBD", "0000"],
)  # fmt: skip
def test_a_line_that_says_there_is_no_address_is_no_street(line: str) -> None:
    assert _norm(line) == ""


@pytest.mark.parametrize(
    ("line", "street"),
    [
        ("800 TEST ST MOVED LEFT NO ADDRESS", "800 TEST ST MOVED LEFT NO ADDRESS"),
        ("12 UNKNOWN RD", "12 UNKNOWN RD"),
        ("PO BOX 12", "PO BOX 12"),
        ("PO BOX A", "PO BOX A"),
        ("MAIN STREET", "MAIN ST"),
        ("5 NONE SUCH LANE", "5 NONE SUCH LN"),
        ("GENERAL DELIVERY 40", "GENERAL DELIVERY 40"),
    ],
)
def test_a_line_with_a_number_or_a_street_name_stays_a_street(line: str, street: str) -> None:
    assert _norm(line) == street
