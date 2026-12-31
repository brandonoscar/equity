"""From the second adversarial review of equity.matching.org_conflict (PR 390): each case
failed at head c8b946a6 and holds now. Invented names only."""

import pytest

from equity.matching.org_conflict import (
    base_and_family,
    conversions_from_history,
    forms_conflict,
    org_pair_check,
    org_role,
    weak_org_name,
)

# --- org_role: private names labelled 'bank' (hides a real debtor) -------------------------


@pytest.mark.parametrize("name", [
    "BANK JOHN", "BANK MARY",  # surname Bank + a given name
    "BANK JOHN QUINCY",
    "JOHN A BANK", "MARY Q BANK", "JOHN AND MARY BANK",  # given name first
])  # fmt: skip
def test_person_surnamed_bank_is_no_bank(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "ZORVAN BANK FAMILY TRUST", "ZORVAN BANK REVOCABLE TRUST", "THE BANK FAMILY TRUST",
])  # fmt: skip
def test_family_trust_of_a_bank_surname_is_no_bank(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "QUELLIN BANK HOMEOWNERS ASSOCIATION INC", "QUELLIN BANK CONDOMINIUM ASSOCIATION",
    "QUELLIN BANK HOA", "CREEK BANK ESTATES",
])  # fmt: skip
def test_hoa_or_subdivision_named_for_a_bank_place_is_no_bank(name: str) -> None:
    assert org_role(name) is None


# --- org_role: private names labelled 'public' ---------------------------------------------


@pytest.mark.parametrize("name", [
    "CITY OF ZORVAN FELLOWSHIP", "CITY OF ZORVAN TEMPLE", "CITY OF ZORVAN TABERNACLE",
    "CITY OF ZORVAN WORSHIP CENTER", "STATE OF GRACE FELLOWSHIP",
])  # fmt: skip
def test_church_named_city_of_is_not_public(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", ["TOWN OF ZORVAN PIZZA", "CITY OF ZORVAN LAWN SERVICE"])
def test_small_business_named_town_of_without_a_form_is_not_public(name: str) -> None:
    assert org_role(name) is None


# --- org_role: real public bodies and banks missed -----------------------------------------


@pytest.mark.parametrize("name", [
    "SECRETARY OF VETERANS AFFAIRS",  # VETERANS (a post) is not VETERANS AFFAIRS
    "DEPARTMENT OF VETERANS AFFAIRS",
    "UNITED STATES OF AMERICA ACTING THROUGH THE RURAL HOUSING SERVICE",
    "USDA RURAL DEVELOPMENT",
    "PEOPLE OF THE STATE OF ZORVAN",
    "ZORVAN TOWNSHIP", "ZORVAN TOWNSHIP BOARD OF TRUSTEES", "ZORVAN BOROUGH",
    "TREASURER OF ZORVAN COUNTY", "ZORVAN COUNTY COMMISSION", "ZORVAN COUNTY SHERIFF",
    "ZORVAN COUNTY SCHOOL BOARD", "ZORVAN PARISH SCHOOL BOARD",
    "ZORVAN ISD", "ZORVAN CISD",
    "ZORVAN FIRE PROTECTION DISTRICT", "ZORVAN DRAINAGE DISTRICT",
    "ZORVAN COMMUNITY COLLEGE DISTRICT", "ZORVAN REDEVELOPMENT AGENCY",
    "ZORVAN HOUSING COMMISSION",
    "ZORVAN COUNTY LAND REUTILIZATION CORPORATION",  # Ohio's county land banks
    "ZORVAN COUNTY LAND BANK CORPORATION",  # was 'bank': COUNTY LAND BANK is public
    "BOARD OF REGENTS OF THE UNIVERSITY OF ZORVAN",
])  # fmt: skip
def test_public_body_is_public(name: str) -> None:
    assert org_role(name) == "public"


@pytest.mark.parametrize("name", [
    # the LLC / STATUTORY TRUST is the trust's it serves, not the bank's
    "ZORVAN BANK NA AS TRUSTEE FOR QUELLIN SECURITIES LLC ASSET BACKED CERTIFICATES SERIES 2006 1",
    "ZORVAN BANK NA AS TRUSTEE FOR QUELLIN MORTGAGE TRUST 2006 1 A DELAWARE STATUTORY TRUST",
    "ZORVAN BANK SUCCESSOR BY MERGER TO QUELLIN BANK LLC",
])  # fmt: skip
def test_bank_as_securitization_trustee_is_bank(name: str) -> None:
    assert org_role(name) == "bank"


# --- forms_conflict ------------------------------------------------------------------------


@pytest.mark.parametrize(("a", "b"), [
    # the stated kind is another company's, not this one's
    ("ZORVAN HERON LLC, A SUBSIDIARY OF QUELLIN CORPORATION", "ZORVAN HERON LLC"),
    ("ZORVAN HERON LLC, A DIVISION OF QUELLIN CORPORATION", "ZORVAN HERON LLC"),
    # a stated professional kind read as the plain kind
    ("ZORVAN HERON INC, A PROFESSIONAL CORPORATION", "ZORVAN HERON PC"),
    ("ZORVAN HERON PLLC, A TEXAS PROFESSIONAL LIMITED LIABILITY COMPANY", "ZORVAN HERON PLLC"),
    ("ZORVAN HERON LP, A TEXAS LIMITED LIABILITY LIMITED PARTNERSHIP", "ZORVAN HERON LLLP"),
    # US PLC is a professional LLC (Michigan, Tennessee, Virginia)
    ("ZORVAN HERON PLC", "ZORVAN HERON PLLC"),
])  # fmt: skip
def test_one_kind_of_entity_is_no_conflict(a: str, b: str) -> None:
    assert not forms_conflict(a, b)


def test_stated_llp_kind_leaves_the_base_clean() -> None:
    assert base_and_family("ZORVAN HERON LLP, A TEXAS LIMITED LIABILITY PARTNERSHIP") == (
        "ZORVAN HERON",
        "llp",
    )


# --- weak_org_name -------------------------------------------------------------------------


@pytest.mark.parametrize("name", [
    "ZORVAN II", "ZORVAN III", "ZORVAN 1ST",  # numbered like ZORVAN 2, which is weak
    "ZORVAN PROPS", "ZORVAN INVS", "ZORVAN MGMT", "ZORVAN DEV", "ZORVAN SVCS", "ZORVAN ENTS",
    "ZORVAN HLDGS", "ZORVAN RLTY", "ZORVAN GRP", "ZORVAN ASSOC", "ZORVAN INTL", "ZORVAN APTS",
    "ZORVAN TRANSPORTATION",  # TRANSPORT is generic, TRANSPORTATION is not
    "ZORVAN REVOCABLE TRUST", "ZORVAN LIVING TRUST",  # ZORVAN FAMILY TRUST is one_word
    "ZORVAN OF TEXAS",
])  # fmt: skip
def test_one_distinctive_word(name: str) -> None:
    assert weak_org_name(name) == "one_word"


# --- org_pair_check ------------------------------------------------------------------------


@pytest.mark.parametrize(("debtor", "owner", "role"), [
    ("ZORVAN BANK NA DBA QUELLIN HOME LOANS CO", "QUELLIN HOME LOANS CO", "bank"),
    ("CITY OF ZORVAN DBA ZORVAN MUNICIPAL GOLF COURSE CO", "ZORVAN MUNICIPAL GOLF COURSE CO",
     "public"),
])  # fmt: skip
def test_role_of_the_whole_string_survives_the_alias(debtor: str, owner: str, role: str) -> None:
    assert role in org_pair_check(debtor, owner, "auto").roles


@pytest.mark.parametrize(("debtor", "owner"), [
    ("ZORVAN HERON INC AKA ZORVAN HERON LLC", "ZORVAN HERON LLC"),
    ("ZORVAN HERON LLC A/K/A ZORVAN HERON INC", "ZORVAN HERON INC"),
    ("ZORVAN HERON INC FKA ZORVAN HERON LLC", "ZORVAN HERON LLC"),  # it shows the conversion
])  # fmt: skip
def test_alias_that_agrees_in_form_is_the_one_read(debtor: str, owner: str) -> None:
    assert org_pair_check(debtor, owner, "auto").decision == "auto"


def test_dba_with_a_colon_is_split() -> None:
    c = org_pair_check("ZORVAN HERON LLC DBA: QUELLIN TILE INC", "ZORVAN HERON LLC", "auto")
    assert c.decision == "auto"


def test_none_raw_name_does_not_crash() -> None:
    c = org_pair_check(None, "ZORVAN HERON LLC", "auto")  # type: ignore[arg-type]
    assert c.decision in {"auto", "review"}


# --- conversions_from_history --------------------------------------------------------------


@pytest.mark.parametrize("rows", [
    [("", "1001", "ZORVAN HERON INC"), ("", "1001", "ZORVAN HERON LLC")],
    [(None, "1001", "ZORVAN HERON INC"), (None, "1001", "ZORVAN HERON LLC")],
    [("ny.sos.name_history", None, "ZORVAN HERON INC"),
     ("ny.sos.name_history", None, "ZORVAN HERON LLC")],
    [("ny.sos.name_history", "", "ZORVAN HERON INC"),
     ("ny.sos.name_history", "", "ZORVAN HERON LLC")],
])  # fmt: skip
def test_row_without_registry_or_entity_id_is_skipped(rows: list[tuple[str, ...]]) -> None:
    assert conversions_from_history(rows) == frozenset()


# --- guards that came with the fixes: what must stay as it was ------------------------------


@pytest.mark.parametrize(("name", "role"), [
    ("CITY OF TEMPLE", "public"),  # a church word right after OF is the place's own name
    ("TOWN OF CHAPEL HILL", "public"),
    ("TOWN OF BAR HARBOR", "public"),
    ("MARVA BOROUGH", None),  # a given name and a surname, not a borough
    ("THE BOROUGH", None),
    ("USDA ORGANIC ZORVAN FARMS", None),
    ("ZORVAN COUNTY BOARD OF REALTORS", None),
    ("ZORVAN BANK NA AS TRUSTEE FOR THE QUELLIN REVOCABLE TRUST", None),
    ("QUELLIN LLC DBA ZORVAN BANK", None),  # the entity is its first name
    ("BANK MARVA DBA ZORVAN PIZZA", None),
    ("BANK MARVA NA", "bank"),
    ("LIBERTY BANK", "bank"),  # a given name alone before BANK is a bank's name
])  # fmt: skip
def test_guards(name: str, role: str | None) -> None:
    assert org_role(name) == role


def test_alias_pair_in_conflict_is_still_read_when_no_other_agrees() -> None:
    c = org_pair_check("ZORVAN HERON INC DBA QUELLIN TILE CO", "ZORVAN HERON LLC", "auto")
    assert (c.decision, c.reasons) == ("review", ("forms_conflict",))
