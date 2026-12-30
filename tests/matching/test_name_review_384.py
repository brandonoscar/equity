"""The review of PR 384 (docs/reviews/2026-12-28-name-prs.md): readings that were worse than
main, each now a test. All names are invented."""

import pytest

from equity.matching.names import debtor_name_variants, vesting_form

STOP = {"JR", "SR", "II", "III", "IV", "AND", "OR", "TR", "TRUSTEE", "TTEE", "THE", "OF", "CO"}


def keys(raw, order=None):
    """Each variant as resolve.name_key compares it (sorted distinct words, stop words out)."""
    got = debtor_name_variants(raw, order) if order else debtor_name_variants(raw)
    return {" ".join(sorted(set(n.split()) - STOP)) for n, _ in got}


def k(name):
    return " ".join(sorted(set(name.split())))


# 1. trust strings: people that main split are glued into one name
@pytest.mark.parametrize(("raw", "people"), [
    ("ZORVAN FAMILY TRUST;;;ZORVAN PAUL J TRUSTEE;;;ZORVAN EMMA L TRUSTEE",
     ["ZORVAN PAUL J", "ZORVAN EMMA L"]),
    ("ZORVAN PAUL/EMMA FAMILY TRUST;;;ZORVAN PAUL JAY TRUSTEE;;;ZORVAN EMMA LYNN TRUSTEE",
     ["ZORVAN PAUL JAY", "ZORVAN EMMA LYNN"]),
    ("PAUL J ZORVAN & EMMA L ZORVAN TRUSTEES OF THE P AND E ZORVAN LIVING TRUST",
     ["PAUL J ZORVAN"]),
])  # fmt: skip
def test_trust_people_stay_apart(raw, people):
    assert {k(p) for p in people} <= keys(raw)


# 2. LAST, FIRST with a comma read as FIRST LAST
@pytest.mark.parametrize("raw", ["JAMES, DEVONTELL & MARY", "JAMES,DEVONTELL & MARY K"])
def test_comma_marks_the_surname(raw):
    got = keys(raw)
    assert any(x in got for x in (k("JAMES MARY"), k("JAMES MARY K"))), got


# 3. a surname opened by VAN / VON / DEL / AL (also census first names) read as FIRST LAST
@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("VAN ZORVAN PIETERS & LISA", "VAN ZORVAN LISA"),
        ("VON QUELLIN MATTIASS & ANNA", "VON QUELLIN ANNA"),
        ("DEL ZORVAN OTILLIO & ANNA", "DEL ZORVAN ANNA"),
    ],
)
def test_particle_opening_is_last_first(raw, want):
    assert k(want) in keys(raw)


# 4. LAST FIRST without a comma, given name not in the census list (no order is passed today)
def test_unlisted_given_name_keeps_surname_first():
    assert k("JAMES MARY") in keys("JAMES DEVONTELL & MARY")


# 5. initial + surname beside another full name is a full name, not a bare given name
@pytest.mark.parametrize(("raw", "people"), [
    ("J ZORVAN & M QUELLIN", ["J ZORVAN", "M QUELLIN"]),
    ("J ZORVAN & MARY QUELLIN", ["J ZORVAN", "MARY QUELLIN"]),
    ("JOHN ZORVAN & M QUELLIN", ["JOHN ZORVAN", "M QUELLIN"]),
    ("ZORVAN JOHN & M QUELLIN", ["ZORVAN JOHN", "M QUELLIN"]),
    ("J ZORVAN & M QUELLIN TRS", ["J ZORVAN", "M QUELLIN"]),
])  # fmt: skip
def test_initial_and_surname_is_a_full_name(raw, people):
    assert keys(raw) == {k(p) for p in people}


# 6. business strings main left alone are split into people
@pytest.mark.parametrize("raw", ["K & T PAVING & HAULING SVC", "B & W TIRE & AUTO CTR"])
def test_business_not_split(raw):
    assert debtor_name_variants(raw) == []


# 7. DAS / DU / VAN as the whole surname, initial after the given name
@pytest.mark.parametrize(("raw", "want"), [
    ("DAS ANILKA K & RUPALA", "DAS RUPALA"), ("DU MINHO T & LANA", "DU LANA")])  # fmt: skip
def test_particle_that_is_the_surname(raw, want):
    assert k(want) in keys(raw)


# 8. the given name NA of a co-trustee read as N.A. (national association)
def test_given_name_na_is_not_a_bank():
    assert k("ZORVAN DAVID K") in keys("ZORVAN DAVID K AND QUEL NA TRUSTEE")


# 9. load-time reading stays as main had it (ingest stores vesting_form)
@pytest.mark.parametrize(("raw", "main"), [
    ("ZORVAN HOLDCO LLC 1/2 INT", "unknown"), ("DECEMBER 1 1991 INC", "company")])  # fmt: skip
def test_vesting_form_same_as_main(raw, main):
    assert vesting_form(raw) == main


# 10. not worse than main: surname openers the particle list leaves out
@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("MC ZORVAN JOHN & MARY", "MC ZORVAN MARY"),
        ("DE LOS ZORVAN JUAN & MARIA", "DE LOS ZORVAN MARIA"),
        ("VANDER ZORVAN JOHN & MARY", "VANDER ZORVAN MARY"),
    ],
)
def test_missing_particles(raw, want):
    assert k(want) in keys(raw)


@pytest.mark.parametrize(("raw", "stored"), [
    ("ZORVAN JANE HEIR", "unknown"),  # HEIR marks an estate at match time only
    ("HEIR ZORVAN", "unknown"),
    ("ZORVAN QUELLIN OWNER TRSUT", "unknown"),  # nor does a misspelt TRUST
    ("ESTATE OF ZORVAN JANE", "estate"),
    ("ZORVAN JANE DECEASED", "estate"),
    ("ZORVAN JANE DEC'D", "estate"),
    ("HEIRS OF ZORVAN JANE", "estate"),
    ("ZORVAN JANE LIFE ESTATE", "life_estate"),
    ("ZORVAN JANE TR", "trust"),
    ("ZORVAN REAL ESTATE", "unknown"),  # as main stores it: no form, no estate
])  # fmt: skip
def test_load_time_marks_are_main_s(raw: str, stored: str) -> None:
    assert vesting_form(raw) == stored
