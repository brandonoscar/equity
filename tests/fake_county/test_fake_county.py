"""The made-up towns (town.py): every answer known, so the matcher's misses can be counted,
and ten planted bugs (bugs.py), each of which must lower the towns' score."""

from __future__ import annotations

import pytest

from tests.fake_county import town
from tests.fake_county.bugs import BUGS


@pytest.fixture(scope="module")
def towns() -> list[town.Town]:
    return town.towns()


@pytest.fixture(scope="module")
def base(towns: list[town.Town]) -> float:
    return town.total_score(towns, town.measure(towns))


def test_five_towns_from_the_rates_file() -> None:
    assert list(town.rates()) == ["tidy", "joint", "movers", "companies", "messy"]


def test_a_town_is_the_same_every_time(towns: list[town.Town]) -> None:
    again = town.towns(["movers"])[0]
    first = next(t for t in towns if t.name == "movers")
    assert again.rows == first.rows and again.truth == first.truth


def test_names_are_invented(towns: list[town.Town]) -> None:
    """Every word of every name is one the town is made of: a listed given name, a particle,
    an initial, a suffix, a company or trust word, or a surname of two made-up syllables (a
    typo changes one letter, so one syllable stays; a run-together particle stays in front)."""
    path = town.ROOT / "src" / "equity" / "matching" / "data" / "first_names_1990.txt"
    census = {w for w in path.read_text().split() if w.isalpha()}
    fixed = set(town.MEN + town.WOMEN + town.PARTICLES + town.COMPANY_WORDS + town.STREETS)
    fixed |= set(town.NICKNAMES.values()) | {
        "JR",
        "SR",
        "TR",
        "TRUSTEE",
        "TTEE",
        "THE",
        "FAMILY",
        "TRUST",
    }
    fixed |= {"LLC", "L", "C", "LIMITED", "LIABILITY", "COMPANY"}
    for t in towns:
        for row in t.rows[(town.DEBTS, "party")] + t.rows[(town.PARCELS, "party")]:
            for w in row["raw_name"].replace(",", " ").replace("&", " ").replace(".", " ").split():
                made = any(h in w for h in town.HEADS) or any(w.endswith(x) for x in town.TAILS)
                assert w in fixed or len(w) == 1 or made, (row["raw_name"], w)
                assert w in fixed or len(w) == 1 or w not in census, (row["raw_name"], w)
                assert w not in town.NOT_INVENTED, (row["raw_name"], w)


def test_each_town_has_links_to_find(towns: list[town.Town]) -> None:
    for t in towns:
        assert len(t.truth) >= 30, t.name
        assert not t.truth & t.neutral


def test_the_matcher_finds_links_and_makes_few_wrong(towns: list[town.Town]) -> None:
    found = town.measure(towns)
    for t in towns:
        s = town.score(t, found[t.name])
        assert s.found > 0 and s.auto > 0, t.name
        assert 0 < s.score < 1, t.name


@pytest.mark.parametrize("bug", sorted(BUGS))
def test_each_planted_bug_lowers_the_score(towns: list[town.Town], base: float, bug: str) -> None:
    _doc, make = BUGS[bug]
    assert town.total_score(towns, town.measure(towns, make())) < base
