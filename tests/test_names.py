"""Owner strings split into the people they name (equity.matching.names)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.matching.names import (
    debtor_name_variants,
    owner_name_variants,
    stated_share,
    tenancy_tag,
    trust_facts,
    vesting_form,
)

CASES = [
    ("SMITH JOHN A & JANE B", [("SMITH JOHN A", "joint"), ("SMITH JANE B", "joint")]),
    ("JOHN A & JANE B SMITH", [("JOHN A SMITH", "joint"), ("JANE B SMITH", "joint")]),
    ("SMITH JOHN AND DOE JANE", [("SMITH JOHN", "joint"), ("DOE JANE", "joint")]),
    ("SMITH JOHN A ET UX", []),  # one owner: the tag is dropped by the name key anyway
    ("SMITH JOHN A & JANE B JTWROS", [("SMITH JOHN A", "joint"), ("SMITH JANE B", "joint")]),
    ("SMITH, JOHN A. & JANE", [("SMITH JOHN A", "joint"), ("SMITH JANE", "joint")]),
    ("JOHN A SMITH REVOCABLE TRUST", [("JOHN A SMITH", "trust")]),
    ("SMITH JOHN A TR", [("SMITH JOHN A", "trust")]),
    ("SMITH JOHN A TRUSTEE U/A DTD 01/02/2003", [("SMITH JOHN A", "trust")]),
    ("JOHN & JANE SMITH LIVING TRUST", [("JOHN SMITH", "trust"), ("JANE SMITH", "trust")]),
    ("SMITH FAMILY TRUST", []),  # no person named
    ("JOHN SMITH", []),
    ("SMITH JR JOHN & MARY", [("SMITH JR JOHN", "joint"), ("SMITH MARY", "joint")]),
    ("ACME HOLDINGS LLC", []),
    ("", []),
    (None, []),
]  # fmt: skip


@pytest.mark.parametrize(("raw", "want"), CASES)
def test_owner_name_variants(raw: str | None, want: list[tuple[str, str]]) -> None:
    assert owner_name_variants(raw) == want


def test_variants_are_deterministic() -> None:
    assert owner_name_variants("SMITH JOHN A & JANE B") == owner_name_variants(
        "SMITH JOHN A & JANE B"
    )


def test_debtor_aliases_name_the_same_debtor() -> None:
    from equity.matching.names import debtor_name_variants as d

    assert d("SMITH JOHN DBA SMITH PLUMBING") == [("SMITH JOHN", "alias"),
                                                  ("SMITH PLUMBING", "alias")]  # fmt: skip
    assert d("JOHN SMITH D.B.A. JS CAFE") == [("JOHN SMITH", "alias"), ("JS CAFE", "alias")]
    assert d("J.SMITH D/B/A ACME INC") == [("J SMITH", "alias"), ("ACME INC", "alias")]
    assert d("JOHN SMITH A/K/A JACK SMITH") == [("JOHN SMITH", "alias"),
                                                ("JACK SMITH", "alias")]  # fmt: skip
    assert d("ACME INC FKA ACME LLC") == [("ACME INC", "alias"), ("ACME LLC", "alias")]
    assert d("JOHN & JANE SMITH DBA JOE CAFE") == [
        ("JOHN SMITH", "joint"), ("JANE SMITH", "joint"), ("JOE CAFE", "alias")]  # fmt: skip
    assert d("JOHN & JANE SMITH") == [("JOHN SMITH", "joint"), ("JANE SMITH", "joint")]
    # No alias marker, or a marker-like word that is a name: nothing to split.
    assert d("JOHN SMITH") == []
    assert d("TA VAN NGUYEN") == []
    assert d(None) == []


def test_business_names_are_not_split_into_people() -> None:
    assert owner_name_variants("SMITH & JONES LLC") == []
    assert owner_name_variants("FIRST BANK & TRUST") == []
    assert owner_name_variants("JOHN A SMITH REVOCABLE TRUST") == [("JOHN A SMITH", "trust")]


def test_ohio_survivorship_endings_are_tags_not_names() -> None:
    assert owner_name_variants("SMITH JOHN A & JANE B SURV") == owner_name_variants(
        "SMITH JOHN A & JANE B"
    )
    assert owner_name_variants("SMITH JOHN A S&T") == owner_name_variants("SMITH JOHN A")


def test_every_nickname_names_one_formal_name() -> None:
    from equity.matching.nicknames import GROUPS, nickname_map

    m = nickname_map()
    assert m["BOB"] == "ROBERT" and m["BILL"] == "WILLIAM" and m["PEGGY"] == "MARGARET"
    assert not set(m) & set(GROUPS)  # no nickname is also a formal name
    for ambiguous in ("CHRIS", "PAT", "SAM", "ALEX", "TED", "HARRY", "AL"):
        assert ambiguous not in m


def test_a_suffix_only_part_is_not_a_surname() -> None:
    # 'JOHN & JR SR' has no surname to carry over: no variants, and no crash (the weekly
    # AZ-COCHISE match run failed on such a name with an IndexError).
    assert owner_name_variants("JOHN & JR SR") == []
    assert debtor_name_variants("JOHN & JR SR") == []
    assert owner_name_variants("JOHN A & JANE B SMITH JR") == [
        ("JOHN A SMITH", "joint"), ("JANE B SMITH JR", "joint")]  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "tag"),
    [
        ("SMITH JOHN & MARY TEN ENT", "entireties"),
        ("JOHN SMITH AND MARY SMITH TENANTS BY THE ENTIRETY", "entireties"),
        ("SMITH JOHN & JANE JTWROS", "joint_survivorship"),
        ("SMITH JOHN JT TEN", "joint_survivorship"),
        ("DOE JANE & ROE RICK TEN COM", "in_common"),
        ("SMITH JOHN & MARY SURV", "joint_survivorship"),  # Ohio auditors' rolls
        ("SMITH JOHN & MARY SURVIVORSHIP", "joint_survivorship"),
        ("SMITH MARY A       R/S", "joint_survivorship"),  # Essex County VA's roll
        ("SURVIVOR JOHN", None),
        ("SMITH MARY L/E", "life_estate"),
        ("SMITH JOHN H/W", "spouses"),
        ("SMITH JOHN ET UX", "spouses"),
        ("SMITH JOHN & MARY H/W TEN ENT", "entireties"),  # strongest form wins
        ("ACME HOLDINGS LLC", None),
        ("TICONDEROGA LLC", None),  # TIC only as a whole word
        (None, None),
    ],
)
def test_tenancy_tag(raw: str | None, tag: str | None) -> None:
    assert tenancy_tag(raw) == tag


def test_an_estate_names_its_deceased() -> None:
    assert owner_name_variants("ESTATE OF JOHN SMITH") == [("JOHN SMITH", "estate")]
    assert owner_name_variants("SMITH JOHN EST") == [("SMITH JOHN", "estate")]
    assert owner_name_variants("JOHN SMITH DECEASED") == [("JOHN SMITH", "estate")]
    assert owner_name_variants("HEIRS OF JOHN SMITH") == [("JOHN SMITH", "estate")]
    assert owner_name_variants("ESTATE OF JOHN & MARY SMITH") == [
        ("JOHN SMITH", "estate"), ("MARY SMITH", "estate")]  # fmt: skip
    # A life estate is a tenancy; REAL ESTATE is a business word.
    assert owner_name_variants("SMITH JOHN L/E") == []
    assert owner_name_variants("SMITH REAL ESTATE") == []


@pytest.mark.parametrize(
    ("raw", "form", "share"),
    [
        ("SMITH JOHN & JANE TEN ENT", "entireties", None),
        ("SMITH JOHN 1/2 INT", "unknown", Decimal("50.0000")),
        ("UND 1/3 SMITH JOHN", "unknown", Decimal("33.3333")),
        ("SMITH JOHN 25%", "unknown", Decimal("25")),
        ("JOHN SMITH TRUST DTD 01/02/2003", "trust", None),  # a date is no share
        ("SMITH REAL ESTATE LLC", "company", None),
        ("ESTATE OF JOHN SMITH", "estate", None),
        ("JOHN SMITH L/E", "life_estate", None),
        ("JOHN SMITH", "unknown", None),  # one printed name is not proof of sole title
        ("SMITH JOHN 200%", "unknown", None),
    ],
)
def test_vesting_form_and_stated_share(raw: str, form: str, share: Decimal | None) -> None:
    assert vesting_form(raw) == form
    assert stated_share(raw) == share


def _facts(raw: str) -> list[tuple[str, Any]]:
    return [(f["fact"], f["value"]) for f in trust_facts(raw)]


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        (
            "TESTOWNER FAMILY REVOCABLE TRUST DTD 01/02/2003",
            [
                ("trust_name", "TESTOWNER FAMILY REVOCABLE TRUST"),
                ("trust_revocability", "revocable"),
                ("trust_date", "2003-01-02"),
            ],
        ),
        # IRREVOCABLE is never read as REVOCABLE
        (
            "TESTOWNER IRREVOCABLE TRUST",
            [("trust_name", "TESTOWNER IRREVOCABLE TRUST"), ("trust_revocability", "irrevocable")],
        ),
        # TR after a trust's own word is its name; REV there is revocable
        (
            "TESTOWNER FAMILY REV LIV TR",
            [("trust_name", "TESTOWNER FAMILY REV LIV TR"), ("trust_revocability", "revocable")],
        ),
        # the trustee's name is not the trust's: the name starts after TRUSTEES OF
        (
            "TESTOWNER ALPHA & TESTOWNER BETA TRUSTEES OF THE TESTOWNER FAMILY TRUST "
            "DATED JANUARY 2, 2003",
            [("trust_name", "THE TESTOWNER FAMILY TRUST"), ("trust_date", "2003-01-02")],
        ),
        ("TESTOWNER A & B LIVING TRUST", [("trust_name", "TESTOWNER A & B LIVING TRUST")]),
        ("TESTOWNER LAND TRUST NO 1234", [("trust_name", "TESTOWNER LAND TRUST NO 1234")]),
        (
            "TESTOWNER A TRUST & TESTOWNER B IRREV TRUST",
            [
                ("trust_name", "TESTOWNER A TRUST"),
                ("trust_name", "TESTOWNER B IRREV TRUST"),
                ("trust_revocability", "irrevocable"),
            ],
        ),
        # a two-digit year prints no century: the printed text, no date
        (
            "TESTOWNER TRUST U/A 1/2/03",
            [("trust_name", "TESTOWNER TRUST"), ("trust_date", "1/2/03")],
        ),
        # an impossible date stays text
        (
            "TESTOWNER TRUST DTD 13/45/2003",
            [("trust_name", "TESTOWNER TRUST"), ("trust_date", "13/45/2003")],
        ),
        ("TESTOWNER ALPHA TRUSTEE U/A DTD 01/02/2003", [("trust_date", "2003-01-02")]),
        # nothing printed, nothing inferred
        ("TESTOWNER ALPHA A TR", []),  # TR alone: may be the trustee's mark
        ("REVOCABLE TRUST", [("trust_revocability", "revocable")]),  # no name beyond trust words
        ("REV TESTOWNER ALPHA TRUSTEE", []),  # REV here may be Reverend
        ("TESTOWNER ALPHA REVOCABLE", []),  # no trust word at all
        ("TESTOWNER NATIONAL BANK & TRUST CO", []),  # a company
        ("TESTOWNER TRUST COMPANY", []),
        ("TESTOWNER ALPHA SMITH", []),
        ("", []),
    ],
)
def test_trust_facts_as_printed(raw: str, want: list[tuple[str, Any]]) -> None:
    assert _facts(raw) == want


def test_trust_facts_keep_the_printed_text() -> None:
    got = trust_facts("testowner   family revocable trust dtd 01/02/2003")
    assert got[2] == {"fact": "trust_date", "value": "2003-01-02",
                      "value_date": date(2003, 1, 2), "printed": "DTD 01/02/2003"}  # fmt: skip
    assert got[1]["printed"] == "REVOCABLE"
    assert trust_facts(None) == []
