"""A name written another way (equity.name_spellings) must not cost a name the search finds as
typed, nor bring in strangers. Every name is made up."""

from __future__ import annotations

import time
from pathlib import Path

import duckdb

from equity import name_spellings as ns
from equity.matching.resolve import STOP
from equity.search import candidate_keys, grade_pair, query_key, rank, search
from equity.search_index import connect

SRC = "oh.testcounty.parcels"


def index(names: list[str]) -> duckdb.DuckDBPyConnection:
    con = connect(Path(":memory:"))
    con.execute(
        "INSERT INTO sources (source_id, state, version, indexed_at) VALUES "
        "(?, 'OH', 'v1', now()), ('ky.testcounty.parcels', 'KY', 'v1', now())",
        [SRC],
    )
    con.executemany(
        "INSERT INTO names (source_id, party_id, raw_name, name_key, name_flag, party_kind) "
        "VALUES (?, ?, ?, name_key(?), name_flag(?), 'person')",
        [(SRC, f"p{i}", n, n, n) for i, n in enumerate(names)],
    )
    con.execute(
        "INSERT INTO name_words SELECT DISTINCT unnest(string_split(name_key, ' ')), "
        "name_key, source_id FROM names"
    )
    con.execute("INSERT INTO word_sounds SELECT DISTINCT word, soundex(word) FROM name_words")
    con.execute("""INSERT INTO word_edits SELECT DISTINCT word, unnest(list_append(list_transform(
        range(1, length(word) + 1), lambda i: word[:i - 1] || word[i + 1:]), word)) AS del
        FROM word_sounds WHERE length(word) >= 4 ORDER BY del""")
    return con


def ask(query: str, *names: str, limit: int = 25) -> dict[str, tuple[str, float]]:
    return {h.raw_name: (h.rule, h.score) for h in search(index(list(names)), query, limit=limit)}


def test_final_vowel_typo_still_found() -> None:
    assert "TESTANN CLARK" in ask("TESTANN CLARKE", "TESTANN CLARK")


def test_first_name_typo_still_found() -> None:
    assert "MARI TESTOWNER" in ask("MARIA TESTOWNER", "MARI TESTOWNER")


def test_first_initial_record_still_found() -> None:
    assert "A TESTOWNER" in ask("ANA TESTOWNER", "A TESTOWNER")


def test_llc_not_at_end_still_found() -> None:
    name = "TESTPINE HOLDINGS L L C ETAL"
    assert name in ask("TESTPINE HOLDINGS LLC", name)


def test_accented_query_finds_accented_record_with_middle_initial() -> None:
    many = [f"MUNOZ TESTJOSE Q{chr(65 + i // 26)}{chr(65 + i % 26)}X" for i in range(60)]
    got = ask("TESTJOSE MU\u00d1OZ", "MU\u00d1OZ TESTJOSE A", *many, limit=200)
    assert "MU\u00d1OZ TESTJOSE A" in got


def test_dotted_initials_that_spell_a_stop_word_do_not_match_everyone() -> None:
    got = ask("J.R. TESTOWNER", "TESTOWNER", "TESTOWNER ZELDA", "TESTOWNER ZELDA QUINN")
    assert got == {}


def test_dotted_middle_initial_before_apostrophe_surname() -> None:
    got = ask("TESTJOHN A. O'BRIEN", "OBRIEN TESTJOHN A")
    assert got["OBRIEN TESTJOHN A"][0] == "joined_word"


def test_split_prefix_letter_is_not_an_initial() -> None:
    got = ask("TESTJOHN OBRIEN", "BRIEN TESTJOHN OSCAR", "OBRIAN TESTJOHN")
    assert next(iter(got)) == "OBRIAN TESTJOHN"


def test_middle_initial_not_borrowed_from_another_word() -> None:
    assert "TESTOWNER ROBERT ALLEN" not in ask("BOB T TESTOWNER", "TESTOWNER ROBERT ALLEN")


def test_company_typed_is_not_the_same_form_as_no_form() -> None:
    got = ask("TESTJOHN TESTOWNER COMPANY", "TESTOWNER TESTJOHN")
    assert got.get("TESTOWNER TESTJOHN", ("", 0))[0] != "company_form"


def test_fewer_words_keeps_the_surname() -> None:
    assert "ALLEN TESTLEE" not in ask("TESTLEE ALLEN CARTWRIGHT", "ALLEN TESTLEE")


def test_long_query_stays_fast() -> None:
    q = " ".join(f"TESTOWNERNAME{chr(65 + i % 26)}{chr(65 + i // 26)}" for i in range(120))
    con = index(["TESTOWNER A"])
    t = time.perf_counter()
    search(con, q)
    assert time.perf_counter() - t < 5


def test_filters_limits_and_no_duplicates() -> None:
    con = index(["O'BRIEN TESTJOHN", "OBRIEN TESTJOHN", "OBRIEN TESTJOHN A"])
    con.execute(
        "INSERT INTO names (source_id, party_id, raw_name, name_key, party_kind) VALUES "
        "('ky.testcounty.parcels', 'k', 'OBRIEN TESTJOHN', "
        "name_key('OBRIEN TESTJOHN'), 'org')"
    )
    hits = search(con, "TESTJOHN O'BRIEN")
    assert len({h.ref for h in hits}) == len(hits) == 4 and hits[0].raw_name == "O'BRIEN TESTJOHN"
    assert {h.state for h in search(con, "TESTJOHN O'BRIEN", "KY")} == {"KY"}
    assert {h.party_kind for h in search(con, "TESTJOHN O'BRIEN", None, "org")} == {"org"}
    assert len(search(con, "TESTJOHN O'BRIEN", limit=2)) == 2


def test_grade_does_not_accept_a_changed_spelling() -> None:
    con = index(["O'BRIEN TESTJOHN", "OBRIEN TESTJOHN"])
    con.execute("UPDATE names SET address_id = 'a1'")
    g = grade_pair(con, f"{SRC}:p0", f"{SRC}:p1")
    assert (g["grade"], g["rule"]) == ("reject", "different_names")


def test_odd_input_returns_nothing() -> None:
    con = index(["TESTOWNER A"])
    for q in (
        "",
        "...",
        "'; DROP TABLE names; --",
        "\u5f20\u4f1f",
        "\U0001f600",
        "J",
        "LLC",
        "A.L.",
        "\\b(",
        "\u00d1",
        "%",
    ):
        assert search(con, q) == []


def test_no_name_found_as_typed_is_lost_to_another_spelling() -> None:
    names = [
        f"{last} {first}{more}"
        for last in ("TESTCLARK", "TESTCLARKE", "O'TESTEN", "TESTEN")
        for first in ("MARIA", "MARI", "M", "ANA", "A")
        for more in ("", " JR", " LEE", " L")
    ]
    names += [f"TESTPINE {w} {form}" for w in ("HOLDINGS", "HOLDING")
              for form in ("LLC", "L L C ETAL", "L.L.C.", "INC", "CO", "COMPANY")]  # fmt: skip
    con = index(names)
    keys = {
        str(k): str(n) for n, k in con.execute("SELECT raw_name, name_key FROM names").fetchall()
    }
    for q in names[::4]:
        key = query_key(con, q)
        reads = ns.readings(q, key, frozenset(STOP))
        typed = {str(r[0]): float(r[3]) for r in rank(con, key, candidate_keys(con, key, reads))}
        got = {h.name_key: h.score for h in search(con, q, limit=1000)}
        assert not {k for k, s in typed.items() if k in keys and got.get(k, 0) < s - 1e-9}, q


def test_a_record_goes_by_the_rule_it_bears_out() -> None:
    # one name_key, "CLARK TESTANN": printed plain it is a typo, printed CLARK\u00c9 an accent
    got = ask("TESTANN CLARKE", "TESTANN CLARK", "TESTANN CLARK\u00c9")
    assert got == {"TESTANN CLARK\u00c9": ("accent", 0.97), "TESTANN CLARK": ("typo", 0.88)}


def test_the_word_company_is_a_form_only_where_one_is_printed() -> None:
    got = ask("TESTPINE HOLDINGS COMPANY", "TESTPINE HOLDINGS CO", "TESTPINE HOLDINGS")
    assert got["TESTPINE HOLDINGS CO"] == ("company_form", 0.96)
    assert got["TESTPINE HOLDINGS"] == ("other_form", 0.8)


def test_fewer_words_leaves_out_a_middle_word_only() -> None:
    assert set(ns.fewer(["TESTLEE", "ALLEN", "CARTWRIGHT"])) == {"CARTWRIGHT TESTLEE"}
    assert set(ns.fewer(["CARTWRIGHT", "TESTLEE", "ALLEN"], True)) == {"CARTWRIGHT TESTLEE"}
    assert "CARTWRIGHT TESTLEE" in ask("CARTWRIGHT, TESTLEE ALLEN", "CARTWRIGHT TESTLEE")


def test_only_letters_typed_alone_are_initials() -> None:
    assert ns.lone_letters("A. TESTJOHN O'BRIEN B") == {"A", "B"}
