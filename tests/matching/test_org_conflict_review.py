"""The review of PR 390 (docs/reviews/2026-12-28-name-prs.md): each case it found, now a test.
Invented names only."""

import pytest

from equity.matching.org_conflict import (
    conversions_from_history,
    forms_conflict,
    org_pair_check,
    org_role,
    weak_org_name,
)


@pytest.mark.parametrize("name", [
    "THE QUELLIN REVOCABLE TRUST, CO-TRUSTEES",  # TRUST CO + TRUSTEES: \b after CO
    "ZORVAN FAMILY TRUST CO-TRUSTEE JANE ZORVAN",
])  # fmt: skip
def test_family_trust_with_cotrustees_is_no_bank(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", ["BANK QUILLAN J", "BANK QUILLAN & MARVA"])
def test_person_with_surname_bank_is_no_bank(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "ZORVAN HERON INC % QUELLIN BANK", "ZORVAN JANE C O BANK OF QUELLIN",
    "ZORVAN JANE C/0 BANK OF QUELLIN",
])  # fmt: skip
def test_care_of_spellings(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "QUELLIN TRUST COMPANY CUSTODIAN FBO JANE ZORVAN IRA",
    "QUELLIN BANK TRUSTEE OF THE ZORVAN FAMILY TRUST",
])  # fmt: skip
def test_custodian_or_trustee_holds_for_a_private_owner(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "VILLAGE OF ZORVAN HOMEOWNERS ASSN", "VILLAGE OF ZORVAN CONDOMINIUM", "VILLAGE OF ZORVAN LP",
    "VILLAGE OF ZORVAN L L C", "CITY OF REFUGE", "STATE OF THE ART ZORVAN",
])  # fmt: skip
def test_private_names_are_not_public(name: str) -> None:
    assert org_role(name) is None


@pytest.mark.parametrize("name", [
    "CITY OF ZORVAN, A MUNICIPAL CORPORATION", "UNITED STATES OF AMERICA ET AL",
    "ZORVAN SCHOOL DISTRICT NO 5", "ZORVAN COUNTY", "ZORVAN DEPARTMENT OF REVENUE",
    "UNITED STATES POSTAL SERVICE",
])  # fmt: skip
def test_public_bodies_are_public(name: str) -> None:
    assert org_role(name) == "public"


@pytest.mark.parametrize(("a", "b"), [
    ("ZORVAN HERON LTD", "ZORVAN HERON LP"),  # a Texas LTD is a limited partnership
    ("ZORVAN HERON LTD, A TEXAS LIMITED PARTNERSHIP", "ZORVAN HERON LTD"),
    ("ZORVAN HERON CO", "ZORVAN HERON CORP"),  # CO names no kind
    ("ZORVAN HERON LTD CO", "ZORVAN HERON LLC"),  # LTD CO is an LLC
])  # fmt: skip
def test_forms_that_can_be_one_entity(a: str, b: str) -> None:
    assert not forms_conflict(a, b)


def test_form_read_from_the_matched_alias_not_the_string_end() -> None:
    # resolve.py keeps raw_name = the whole string on alias rows; the match is on ZORVAN HERON
    c = org_pair_check("ZORVAN HERON LLC DBA QUELLIN TILE CO", "ZORVAN HERON LLC", "auto")
    assert c.decision == "auto"


def test_weak_name_behind_an_alias_and_symmetry() -> None:
    a, b = "ZORVAN LLC DBA QUELLIN TILE SHOP", "ZORVAN LLC"
    assert org_pair_check(b, a, "auto").decision == "review"  # passes
    assert org_pair_check(a, b, "auto").decision == "review"


def test_number_named_company_is_distinctive() -> None:
    assert weak_org_name("4821 ZORVAN") is None


def test_surname_and_trade_is_one_word() -> None:
    assert weak_org_name("ZORVAN PLUMBING") == "one_word"


def test_ids_of_two_registries_are_not_one_entity() -> None:
    # docs line 2 pools (sos_id, name) of every registry; ids carry no state
    ny, ct = ("1001", "ZORVAN HERON INC"), ("1001", "ZORVAN HERON LLC")
    assert conversions_from_history([ny, ct]) == frozenset()
