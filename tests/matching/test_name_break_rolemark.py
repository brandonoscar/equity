"""Third adversarial review (names.ROLE_MARK; 'BY AIF' reads the principal as an alias).

resolve.py caps kinds 'estate' and 'trust' at review; 'alias' and 'joint' can reach auto. So
a name for someone who is not personally the party (an agent, a company, an office) must
never come back uncapped. Invented names only.
"""

from __future__ import annotations

import re

import pytest

from equity.matching.names import ROLE_MARK, debtor_name_variants

UNCAPPED = ("alias", "joint")


def _marked(raw: str) -> bool:
    return bool(re.search(ROLE_MARK, raw.upper().replace(".", "")))


# --- 1. BY AIF uncaps only one principal: after & / AND a name may be the agent's ---------
@pytest.mark.parametrize(
    "raw",
    [
        "ZORVAN JOHN BY AIF/QUELLIN MARY",
        "ZORVAN JOHN BY POA/QUELLIN MARY",
        "ZORVAN JOHN BY ATTORNEY IN FACT/QUELLIN MARY",
        "ZORVAN JOHN BY HIS AIF & QUELLIN MARY",
        "ZORVAN JOHN BY AIF AND QUELLIN MARY",
    ],
)
def test_name_after_by_aif_is_not_an_uncapped_party(raw: str) -> None:
    assert all(kind not in UNCAPPED for _, kind in debtor_name_variants(raw))


@pytest.mark.parametrize(
    ("raw", "reading"),
    [
        ("ZORVAN JOHN BY AIF", [("ZORVAN JOHN", "alias")]),
        ("ZORVAN JOHN BY HER AIF", [("ZORVAN JOHN", "alias")]),
        ("ZORVAN JOHN BY AS AIF", [("ZORVAN JOHN", "alias")]),  # BY is read out too
    ],
)
def test_one_principal_by_aif_is_the_party(raw: str, reading: list[tuple[str, str]]) -> None:
    assert debtor_name_variants(raw) == reading


# --- 2. A company signing BY AIF gives no person -------------------------------------------
@pytest.mark.parametrize(
    ("raw", "reading"),
    [
        ("ZORVAN MARK LLC BY AIF/QUELLIN MARY", [("QUELLIN MARY", "trust")]),  # the agent
        ("ZORVAN MARK & SONS BY AIF", []),  # '& SONS' is the firm
        ("ZORVAN MARK & SONS", []),
    ],
)
def test_company_signing_by_aif_gives_no_person(raw: str, reading: list[tuple[str, str]]) -> None:
    assert debtor_name_variants(raw) == reading


# --- 3. A role word with a second sense and no given name: an office or a firm -------------
@pytest.mark.parametrize(
    "raw",
    [
        "QUELLIN RIDGE POA",  # a property owners' association
        "ZORVAN WOODS POA",
        "BRASKOV VILLAGE ADMINISTRATOR",
        "ZORVAN HOUSING ADMINISTRATOR",
        "ZORVAN PLAN ADMINISTRATOR",
        "ZORVAN TOWNSHIP EXEC",
        "EXEC QUELLIN LIMO",
        "ADM ZORVAN MILLING",
        "SUCCESSOR AGENCY TO THE ZORVAN REDEVELOPMENT AGENCY",
    ],
)
def test_marked_organisation_gives_no_person(raw: str) -> None:
    assert _marked(raw)
    assert debtor_name_variants(raw) == []


def test_role_with_a_given_name_is_still_read() -> None:
    assert debtor_name_variants("ZORVAN JOHN POA") == [("ZORVAN JOHN", "trust")]
    assert debtor_name_variants("ZORVAN JAMES EXEC") == [("ZORVAN JAMES", "estate")]


# --- 4. Not personally the party: never an uncapped alias ----------------------------------
@pytest.mark.parametrize("raw", ["ZORVAN JOHN AS AGENT BY POA", "ZORVAN JOHN GUARDIAN BY POA"])
def test_agent_or_guardian_by_poa_is_capped(raw: str) -> None:
    assert _marked(raw)
    assert all(kind not in UNCAPPED for _, kind in debtor_name_variants(raw))


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        ("ZORVAN JOHN NOT INDIVIDUALLY", "trust"),
        ("ZORVAN JOHN NOT INDIVIDUALLY BUT AS TRUSTEE", "trust"),
        ("ZORVAN JOHN NOT INDIVIDUALLY BUT AS EXECUTOR", "estate"),
    ],
)
def test_not_individually_is_a_fiduciary(raw: str, kind: str) -> None:
    assert debtor_name_variants(raw) == [("ZORVAN JOHN", kind)]


# --- 5. Given names and surnames the marks catch -------------------------------------------
def test_closing_tod_after_a_given_name_is_capped() -> None:
    # Tod may be the middle name: dropping it is no surer than one extra middle initial
    assert debtor_name_variants("QUELLIN JOHN TOD") == [("QUELLIN JOHN", "trust")]


def test_closing_tod_after_and_is_still_a_given_name() -> None:
    assert ("ZORVAN TOD", "joint") in debtor_name_variants("ZORVAN MARY AND TOD")


def test_surname_her_before_aif_is_kept() -> None:
    # HER is a surname (a Hmong clan name); ITS / HIS / HER are read out only after BY
    assert debtor_name_variants("ZORVAN MAI HER AIF") == [("ZORVAN MAI HER", "trust")]


# --- 6. Two people before a closing role are not glued into one ----------------------------
@pytest.mark.parametrize(
    "raw",
    [
        "QUELLIN MARY ZORVAN JOHN BY AIF",
        "QUELLIN MARY ZORVAN JOHN INDIVIDUALLY",
        "QUELLIN MARY, ZORVAN JOHN, EXEC",
    ],
)
def test_two_people_before_a_closing_role_give_nothing(raw: str) -> None:
    assert _marked(raw)
    assert debtor_name_variants(raw) == []


def test_particles_are_no_second_person() -> None:
    raw = "QUELLIN MARIA DE JESUS EXEC"
    assert debtor_name_variants(raw) == [("QUELLIN MARIA DE JESUS", "estate")]


# --- 7. Spellings ---------------------------------------------------------------------------
def test_role_mark_catches_hyphenated_attorney_in_fact() -> None:
    assert _marked("ZORVAN JOHN ATTORNEY-IN-FACT")
    assert debtor_name_variants("ZORVAN JOHN ATTORNEY-IN-FACT") == [("ZORVAN JOHN", "trust")]
