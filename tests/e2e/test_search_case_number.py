"""Search answers a court's case number with the people in that case (docs/search.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity import search
from equity.search_index import connect

COUNTY, FEDERAL = "ny.testcounty.judgments", "us.testb.rss"
# source, case, number as printed, [(role, name)]
CASES: list[tuple[str, str, str, list[tuple[str, str]]]] = [
    (COUNTY, "c1", "50919-18", [("creditor", "TESTBANK NA"), ("debtor", "TESTOWNER ALPHA"),
                                ("debtor", "TESTOWNER BRAVO")]),
    (COUNTY, "c2", "50919-19", [("debtor", "TESTOWNER CEDAR")]),
    (COUNTY, "c3", "T003963-18", [("debtor", "TESTOWNER DELTA")]),
    (FEDERAL, "b1", "26-64253-jwc", [("debtor", "TESTOWNER ALPHA")]),
    (FEDERAL, "b2", "5:09-19-18", [("debtor", "TESTOWNER OMEGA")]),
]  # fmt: skip


@pytest.fixture
def con(tmp_path: Path) -> Any:
    db = connect(tmp_path / "i.duckdb")
    for sid, state in ((COUNTY, "NY"), (FEDERAL, "US"), ("ny.testcounty.parcels", "NY")):
        db.execute("INSERT INTO sources (source_id, state, version, indexed_at) "
                   "VALUES (?, ?, 'v', now())",
                   [sid, state])
    people = [(sid, f"{case}-{n}", name) for sid, case, _no, who in CASES
              for n, (_role, name) in enumerate(who)]  # fmt: skip
    people.append(("ny.testcounty.parcels", "p1", "TESTCOMPANY 5091918 LLC"))
    for sid, pid, name in people:
        db.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                   "SELECT ?, ?, ?, name_key(?)", [sid, pid, name, name])  # fmt: skip
    db.execute("INSERT INTO name_words SELECT DISTINCT unnest(string_split(name_key, ' ')), "
               "name_key, source_id FROM names")  # fmt: skip
    for sid, case, number, who in CASES:
        db.execute("INSERT INTO cases (source_id, case_uid, court_id, case_number) "
                   "VALUES (?, ?, 'testcourt', ?)", [sid, case, number])  # fmt: skip
        for n, (role, _name) in enumerate(who):
            db.execute("INSERT INTO case_parties (source_id, case_uid, party_id, role) "
                       "VALUES (?, ?, ?, ?)", [sid, case, f"{case}-{n}", role])  # fmt: skip
    return db


def _found(con: Any, typed: str, **kw: Any) -> list[tuple[str, str]]:
    return [(h.rule, h.party_id) for h in search.search(con, typed, **kw)]


def test_a_case_number_finds_its_people_who_owes_first(con: Any) -> None:
    assert _found(con, "50919-18", state="NY") == [
        ("case_number", "c1-1"), ("case_number", "c1-2"), ("case_number", "c1-0")]  # fmt: skip
    first = search.search(con, "50919-18", "NY")[0]
    assert first.raw_name == "TESTOWNER ALPHA" and first.cases == 1
    assert first.change == f"debtor in case 50919-18, court testcourt, {COUNTY}:c1"


@pytest.mark.parametrize("typed", ["50919 18", "5091918", " 50919-18 "])
def test_punctuation_does_not_matter(con: Any, typed: str) -> None:
    assert ("case_number", "c1-1") in _found(con, typed, state="NY")


def test_letters_are_part_of_the_number(con: Any) -> None:
    assert _found(con, "t003963-18") == [("case_number", "c3-0")]
    assert ("case_number", "c3-0") not in _found(con, "003963-18")


def test_a_federal_number_may_leave_out_the_judge(con: Any) -> None:
    assert _found(con, "26-64253") == [("case_number", "b1-0")]
    assert _found(con, "26-64253-JWC") == [("case_number", "b1-0")]


@pytest.mark.parametrize("stored", ["26-34102-dwh7", "26-34102-T", "26-34102-13", "26-34102",
                                    "26-34102-1-pgr", "26-34102-ABC-DEF"])  # fmt: skip
@pytest.mark.parametrize("typed", ["26-34102", "26-34102-xyz", "2634102"])
def test_what_follows_a_federal_number_does_not_matter(con: Any, stored: str, typed: str) -> None:
    con.execute("UPDATE cases SET case_number = ? WHERE case_uid = 'b1'", [stored])
    assert _found(con, typed) == [("case_number", "b1-0")]


def test_the_fjc_list_runs_year_and_number_together(con: Any) -> None:
    con.execute("INSERT INTO sources (source_id, state, version, indexed_at) "
                "VALUES ('us.fjc.test', 'US', 'v', now())")  # fmt: skip
    con.execute("UPDATE cases SET source_id = 'us.fjc.test', case_number = '1901234' "
                "WHERE case_uid = 'b1'")  # fmt: skip
    con.execute("UPDATE case_parties SET source_id = 'us.fjc.test' WHERE case_uid = 'b1'")
    con.execute("UPDATE names SET source_id = 'us.fjc.test' WHERE party_id = 'b1-0'")
    assert _found(con, "1:19-cv-01234-ABC") == [("case_number", "b1-0")]
    assert _found(con, "19-1234") == [("case_number", "b1-0")]
    assert not _found(con, "1:19-cr-01234")  # a criminal case has the same number


def test_an_index_with_no_cases_still_searches_names(con: Any) -> None:
    con.execute("DROP TABLE cases")
    assert _found(con, "TESTCOMPANY 5091918 LLC")[0] == ("exact", "p1")


def test_two_courts_with_one_number_are_both_shown_and_told_apart(con: Any) -> None:
    said = [h.change or "" for h in search.search(con, "50919-18")]
    assert [s.rsplit(", ", 1)[-1] for s in said] == [
        f"{COUNTY}:c1", f"{COUNTY}:c1", f"{FEDERAL}:b2", f"{COUNTY}:c1"]  # fmt: skip


def test_limit_state_and_kind_hold(con: Any) -> None:
    assert _found(con, "50919-18", limit=1) == [("case_number", "c1-1")]
    assert _found(con, "50919-18", state="US") == [("case_number", "b2-0")]
    con.execute("UPDATE names SET party_kind = 'org' WHERE party_id = 'c1-0'")
    assert _found(con, "50919-18", state="NY", kind="org") == [("case_number", "c1-0")]


def test_a_name_with_a_number_in_it_is_still_a_name(con: Any) -> None:
    assert _found(con, "TESTCOMPANY 5091918 LLC")[0] == ("exact", "p1")
    assert not [r for r, _p in _found(con, "18") if r == "case_number"]


def _judgments(con: Any, *rows: tuple[str, str, float | None, list[str]]) -> None:
    """(case, judgment, principal, the parties the court says owe it)"""
    for case, uid, principal, who in rows:
        sid = next(s for s, c, _n, _w in CASES if c == case)
        con.execute("INSERT INTO judgment_ids (source_id, case_uid, judgment_uid, principal) "
                    "VALUES (?, ?, ?, ?)", [sid, case, uid, principal])  # fmt: skip
        for pid in who:
            con.execute("INSERT INTO judgment_obligors (source_id, judgment_uid, party_id) "
                        "VALUES (?, ?, ?)", [sid, uid, pid])  # fmt: skip


def _owes(con: Any, typed: str) -> dict[str, tuple[int, float | None]]:
    return {h.party_id: (h.judgments, h.judgment_amount) for h in search.search(con, typed, "NY")}


def test_each_hit_says_what_courts_entered_against_it(con: Any) -> None:
    _judgments(con, ("c1", "j1", 900, ["c1-1"]), ("c1", "j2", 50, ["c1-1", "c1-2"]),
               ("c2", "j3", None, ["c2-0"]))  # fmt: skip
    assert _owes(con, "50919-18") == {
        "c1-1": (2, 950), "c1-2": (1, 50),  # each its own, not the case's
        "c1-0": (0, None)}  # and nothing against the creditor  # fmt: skip
    assert _owes(con, "TESTOWNER CEDAR")["c2-0"] == (1, None)  # an amount not stored is unknown


def test_with_no_obligors_named_the_whole_case_counts(con: Any) -> None:
    _judgments(con, ("c1", "j1", 900, []), ("c1", "j2", 50, []))
    owes = _owes(con, "50919-18")
    assert owes["c1-1"] == owes["c1-2"] == (2, 950) and owes["c1-0"] == (0, None)
