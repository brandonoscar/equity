"""A company printed once per case does not hide the other companies the words typed fit
(equity.search._share)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity import search
from equity.search_index import connect


def _con(tmp_path: Path, *names: tuple[str, str, int]) -> Any:
    con = connect(tmp_path / "x.duckdb")
    con.execute("INSERT INTO sources (source_id, state, version, indexed_at) "
                "VALUES ('ny.testcounty.courts', 'NY', 'v', now())")  # fmt: skip
    for i, (raw, kind, copies) in enumerate(names):
        con.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                    "SELECT 'ny.testcounty.courts', $1 || '-' || k, $2, $3, name_key($2) "
                    "FROM range($4) t(k)", [f"p{i}", raw, kind, copies])  # fmt: skip
    con.execute("INSERT INTO name_words SELECT DISTINCT unnest(string_split(name_key, ' ')), "
                "name_key, source_id FROM names")  # fmt: skip
    con.execute("INSERT INTO word_sounds SELECT DISTINCT word, soundex(word) FROM name_words")
    return con


def _names(hits: list[search.Hit]) -> dict[str, int]:
    return {h.raw_name: sum(x.raw_name == h.raw_name for x in hits) for h in hits}


@pytest.mark.parametrize("kind", ["org", "unknown"])  # most sources do not say what a party is
def test_other_companies_get_a_turn(tmp_path: Path, kind: str) -> None:
    con = _con(tmp_path, ("TESTMID FUNDING LLC", kind, 60),
               ("TESTMID CREDIT MANAGEMENT INC", kind, 40),
               ("TESTMID CREDIT UNION", kind, 2))  # fmt: skip
    hits = search.search(con, "testmid", limit=10)
    assert len(hits) == 10
    assert set(_names(hits)) == {"TESTMID FUNDING LLC", "TESTMID CREDIT MANAGEMENT INC",
                                 "TESTMID CREDIT UNION"}  # fmt: skip
    assert {h.raw_name: h.same_name for h in hits}["TESTMID FUNDING LLC"] == 60
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_an_exact_company_name_still_comes_first(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTMID LLC", "org", 50), ("TESTMID FUNDING LLC", "org", 50))
    hits = search.search(con, "Testmid LLC", limit=10)
    assert hits[0].raw_name == "TESTMID LLC" and set(_names(hits)) == {
        "TESTMID LLC", "TESTMID FUNDING LLC"}  # fmt: skip


def test_one_name_alone_fills_the_page(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTMID LLC", "org", 50), ("OTHERCO LLC", "org", 50))
    assert _names(search.search(con, "Testmid LLC", limit=10)) == {"TESTMID LLC": 10}


def test_people_of_one_name_are_not_held_back(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTOWNER CEDAR", "unknown", 12), ("TESTOWNER CEDAR ANN", "unknown", 5))
    assert _names(search.search(con, "Testowner Cedar", limit=10)) == {"TESTOWNER CEDAR": 10}
    more = _names(search.search(con, "Testowner Cedar", limit=40))
    assert more["TESTOWNER CEDAR"] == 12


def test_a_longer_company_name_is_found_by_how_it_begins(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTMID CREDIT MANAGEMENT SERVICES INC", "unknown", 2),
               ("FIRST NATIONAL TESTMID CREDIT GROUP INC", "org", 2),
               ("TESTMID CREDIT ANN MARY JOE", "person", 2))  # fmt: skip
    hits = search.search(con, "Testmid Credit", limit=10)
    assert {(h.raw_name, h.rule, h.score) for h in hits} == {
        ("TESTMID CREDIT MANAGEMENT SERVICES INC", "company_begins", 0.8)}  # fmt: skip


@pytest.mark.parametrize("word", ["CHURCH", "TOWN", "BANK"])
def test_a_person_named_like_a_business_is_not_held_back(tmp_path: Path, word: str) -> None:
    con = _con(tmp_path, (f"{word} CEDAR", "unknown", 6), (f"{word} CEDAR ANN", "unknown", 3))
    assert _names(search.search(con, f"Cedar {word}", limit=6)) == {f"{word} CEDAR": 6}


def test_only_names_with_every_word_typed_take_a_place(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTMID SAVINGS BANK", "org", 12), ("TESTMIT SAVINGS BANK", "org", 9),
               ("TESTMID SAVINGS BANK CEDAR", "org", 1))  # fmt: skip
    assert _names(search.search(con, "Testmid Savings Bank", limit=10)) == {
        "TESTMID SAVINGS BANK": 9, "TESTMID SAVINGS BANK CEDAR": 1}  # fmt: skip


def test_a_couple_comes_before_a_longer_company_name(tmp_path: Path) -> None:
    con = _con(tmp_path, ("ALDER JOHN R & MARY ELLEN", "unknown", 1),
               ("JOHN ALDER PLUMBING HEATING SERVICES INC", "org", 1))  # fmt: skip
    hits = search.search(con, "John Alder", limit=5)
    assert [h.rule for h in hits] == ["joint_name", "company_begins"]


def test_same_name_counts_records_not_their_addresses(tmp_path: Path) -> None:
    con = _con(tmp_path, ("TESTMID LLC", "org", 2))
    con.execute("INSERT INTO names SELECT * FROM names")
    assert {h.same_name for h in search.search(con, "Testmid LLC")} == {2}
