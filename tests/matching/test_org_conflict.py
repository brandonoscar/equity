"""Company names that agree but should not match on that alone (equity.matching.org_conflict).
Made-up company names only."""

from __future__ import annotations

import pytest

from equity.matching.org_conflict import (
    conversions_from_history,
    distinctive_words,
    form_family,
    forms_conflict,
    org_pair_check,
    org_role,
    weak_org_name,
)


@pytest.mark.parametrize(
    ("a", "b", "conflict"),
    [
        ("ZORVAN CO", "ZORVAN LLC", False),  # CO names no kind: it can be the LLC
        ("ZORVAN INC", "ZORVAN LLC", True),
        ("ZORVAN LP", "ZORVAN LLP", True),
        ("ZORVAN LTD", "ZORVAN INC", False),  # nor does LTD (a Texas LTD is an LP)
        ("ZORVAN LP", "ZORVAN INC", True),  # a partnership and a corporation
        ("ZORVAN LLC", "ZORVAN L L C", False),  # one form spelled two ways
        ("ZORVAN LLC", "ZORVAN L.L.C.", False),
        ("ZORVAN INC", "ZORVAN CORP", False),  # both corporations
        ("ZORVAN PC", "ZORVAN P.A.", False),
        ("ZORVAN LLC", "ZORVAN LTD LIABILITY CO", False),
        ("ZORVAN", "ZORVAN LLC", False),  # one prints no form: nothing to compare
        ("ZORVAN LLC", "ZORVAN PLLC", True),
    ],
)
def test_forms_conflict(a: str, b: str, conflict: bool) -> None:
    assert forms_conflict(a, b) is conflict
    assert forms_conflict(b, a) is conflict


def test_a_registered_conversion_is_no_conflict() -> None:
    history = [("ny", "E1", "ZORVAN HERON INC"), ("ny", "E1", "ZORVAN HERON LLC"),
               ("ny", "E2", "QUELLIN LLC")]  # fmt: skip
    conv = conversions_from_history(history)
    assert conv == {("ZORVAN HERON", frozenset({"corp", "llc"}))}
    assert not forms_conflict("ZORVAN HERON INC", "ZORVAN HERON LLC", conv)
    assert forms_conflict("ZORVAN HERON LP", "ZORVAN HERON LLC", conv)  # not the one it was
    # two entities that each carried one form are not a conversion
    assert (
        conversions_from_history([("ny", "E1", "QUELLIN INC"), ("ny", "E2", "QUELLIN LLC")])
        == set()
    )
    # one id in two registries is two entities
    assert (
        conversions_from_history([("ny", "E1", "QUELLIN INC"), ("ct", "E1", "QUELLIN LLC")])
        == set()
    )


def test_weak_names() -> None:
    assert weak_org_name("ZORVAN") == "one_word"
    assert weak_org_name("ZORVAN PROPERTIES") == "one_word"
    assert weak_org_name("THE ZORVAN GROUP") == "one_word"
    assert weak_org_name("ZORVAN & SONS") == "one_word"
    assert weak_org_name("PROPERTIES GROUP") == "no_words"
    assert weak_org_name(None) == "no_words"
    assert weak_org_name("ZORVAN HERON") is None
    assert weak_org_name("ZORVAN 2 HERON") is None
    assert weak_org_name("123 MAIN") is None  # a number of three digits is distinctive
    assert weak_org_name("12 MAIN") == "one_word"
    assert distinctive_words("ZORVAN ZORVAN") == ["ZORVAN", "ZORVAN"]
    assert weak_org_name("ZORVAN ZORVAN") == "one_word"


@pytest.mark.parametrize(
    ("name", "role"),
    [
        ("FIRST ZORVAN BANK", "bank"),
        ("ZORVAN BANK N.A.", "bank"),
        ("ZORVAN BANK NATIONAL ASSOCIATION", "bank"),
        ("NATIONAL ASSOCIATION OF ZORVAN NURSES", None),  # no bank
        ("ZORVAN NA LLC", None),
        ("ZORVAN FOOD BANK", None),
        ("QUELLIN SAVINGS LLC", None),
        ("100 BANK STREET LLC", None),
        ("ZORVAN JOHN (C/O ZORVAN BANK NA)", None),  # a person, billed in care of a bank
        ("ZORVAN JOHN C/O QUELLIN BANK", None),
        ("LEFT BANK ZORVAN INC", None),
        ("ZORVAN BANK OF QUELLIN INC", "bank"),
        ("ZORVAN FEDERAL CREDIT UNION", "bank"),
        ("ZORVAN SAVINGS AND LOAN", "bank"),
        ("ZORVAN TRUST COMPANY", "bank"),
        ("FEDERAL NATIONAL MORTGAGE ASSOCIATION", "bank"),
        ("CITY OF ZORVAN", "public"),
        ("ZORVAN COUNTY LAND BANK", "public"),  # public first
        ("ZORVAN HOUSING AUTHORITY", "public"),
        ("ZORVAN SCHOOL DISTRICT", "public"),
        ("BOARD OF EDUCATION OF ZORVAN", "public"),
        ("UNITED STATES OF AMERICA", "public"),
        ("US SMALL BUSINESS ADMINISTRATION", "public"),
        ("INTERNAL REVENUE SERVICE", "public"),
        ("ZORVAN COUNTY TREASURER", "public"),
        ("ZORVAN CITY OF", "public"),
        ("LAW OFFICE OF ZORVAN PLLC", None),
        ("TOWN OF ZORVAN POST NO 12 AMERICAN LEGION", None),
        ("BOARD OF ZORVAN EXAMINERS", None),
        ("UNITED STATES ZORVAN SYSTEMS INC", None),
        ("ZORVAN TOWNSHIP SEWER AUTHORITY", "public"),
        ("CITY OF ZORVAN MINISTRIES", None),
        ("PARISH OF ST ZORVAN", None),
        ("ZORVAN PARISH OF", None),  # a parish named last is a church as often as not
        ("BANKS ZORVAN", None),  # a surname
        ("ZORVAN STATE FARM", None),
        ("ZORVAN HERON LLC", None),
        ("ZORVAN TRUST", None),  # a family trust is no bank
    ],
)
def test_org_role(name: str, role: str | None) -> None:
    assert org_role(name) == role


def test_org_pair_check() -> None:
    # conflicting forms: auto falls to review, even with an address in common
    c = org_pair_check("ZORVAN HERON INC", "ZORVAN HERON LLC", "auto", corroborated=True)
    assert (c.decision, c.reasons) == ("review", ("forms_conflict",))
    # a weak name alone falls; with a second link it keeps auto
    assert org_pair_check("ZORVAN LLC", "ZORVAN LLC", "auto").reasons == ("weak_one_word",)
    assert org_pair_check("ZORVAN LLC", "ZORVAN LLC", "auto", corroborated=True).decision == "auto"
    # a distinctive name with one form spelled two ways keeps auto
    assert org_pair_check("ZORVAN HERON L L C", "ZORVAN HERON LLC", "auto").decision == "auto"
    # nothing is ever raised
    assert org_pair_check("ZORVAN HERON LLC", "ZORVAN HERON LLC", "review").decision == "review"
    # labels ride along, whatever the decision
    assert org_pair_check("CITY OF ZORVAN", "CITY OF ZORVAN", "auto").roles == ("public",)


def test_families() -> None:
    assert form_family("LLC") == form_family("LC") == "llc"
    assert form_family("INC") == form_family("CORP")
    assert form_family("CO") != form_family("LLC")  # a kind of its own, which conflicts with none
    assert form_family(None) is None and form_family("XYZ") is None


def test_the_pair_check_reads_the_alias_that_agreed() -> None:
    from equity.matching.org_conflict import pair_forms_conflict

    assert pair_forms_conflict("TESTCO ALPHA, INC", "TESTCO ALPHA, LLC")
    assert not pair_forms_conflict("TESTCO ALPHA LLC", "TESTCO ALPHA L.L.C.")
    assert not pair_forms_conflict("TESTCO ALPHA INC", "TESTCO ALPHA CORP")
    assert not pair_forms_conflict("TESTCO ALPHA CO", "TESTCO ALPHA LLC")  # CO: no kind
    # The alias that agrees in form decides: the LLC the INC became.
    assert not pair_forms_conflict("TESTCO ALPHA INC AKA TESTCO ALPHA LLC", "TESTCO ALPHA LLC")
    assert not pair_forms_conflict("", "TESTCO ALPHA LLC")
