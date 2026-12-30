"""Assignments that cite no mortgage, tied to the mortgage they assign
(equity.matching.assignment_links). Made-up lender names only."""

from __future__ import annotations

import datetime as dt

from equity.matching.assignment_links import (
    Assignment,
    Mortgage,
    candidates,
    chain_gaps,
    link,
    resolve_lot,
    tie,
)
from equity.matching.release_links import connect

D = dt.date
ZORVAN = "BANK ZORVAN"
QUELLIN = "QUELLIN TRUST"
BRASKOV = "BRASKOV LOANS"
MERS = "ELECTRONIC INC MORTGAGE REGISTRATION SYSTEMS"


def m(uid: str, on: dt.date, lender: str, borrower: str = "DOE JANE") -> Mortgage:
    return Mortgage(uid, on, {lender}, {borrower})


def a(uid: str, on: dt.date, seller: str, buyer: str, borrower: str | None = None) -> Assignment:
    return Assignment(uid, on, {seller}, {buyer}, {borrower} if borrower else set())


def test_tie() -> None:
    assert tie({ZORVAN}, {ZORVAN}) == 1
    assert tie({MERS}, {MERS}) == 3
    assert tie({"BANK ZORVAN NA"}, {ZORVAN}) == 4  # a shared distinctive word: a doubt
    assert tie({"BANK NA"}, {"BANK USA"}) is None  # only generic words
    assert tie({MERS}, {ZORVAN}) is None


def test_one_candidate_is_linked() -> None:
    ms = [m("M1", D(2018, 1, 1), ZORVAN), m("M2", D(2019, 1, 1), QUELLIN)]
    rows = resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])
    assert rows == [("A1", "linked", "M1", "holder", 1)]
    assert ms[0].holder_at(D(2021, 1, 1)) == {BRASKOV}
    assert ms[0].holder_at(D(2019, 1, 1)) == {ZORVAN}


def test_two_candidates_are_one_of_n_never_the_newest() -> None:
    ms = [m("M1", D(2015, 1, 1), ZORVAN), m("M2", D(2019, 1, 1), ZORVAN)]
    rows = resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])
    assert rows == [("A1", "one_of_n", None, "holder", 2)]


def test_a_doubt_blocks_a_link() -> None:
    ms = [m("M1", D(2018, 1, 1), ZORVAN), m("M2", D(2019, 1, 1), "BANK ZORVAN NA")]
    assert resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])[0][1] == "one_of_n"
    only_doubt = [m("M2", D(2019, 1, 1), "BANK ZORVAN NA")]
    rows = resolve_lot(only_doubt, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])
    assert rows == [("A1", "one_of_n", None, "doubt", 1)]


def test_seller_must_hold_it_then() -> None:
    # M1 went to QUELLIN in 2019, so ZORVAN's 2020 assignment can only be M2
    m1 = m("M1", D(2017, 1, 1), ZORVAN)
    m1.events.append((D(2019, 1, 1), "CITED", {ZORVAN}, {QUELLIN}))
    ms = [m1, m("M2", D(2018, 1, 1), ZORVAN)]
    assert resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])[0][:3] == (
        "A1", "linked", "M2")  # fmt: skip
    # and QUELLIN's assignment is M1's
    ms2 = [m1, m("M2", D(2018, 1, 1), ZORVAN)]
    assert resolve_lot(ms2, [a("A2", D(2020, 1, 1), QUELLIN, BRASKOV)])[0][2] == "M1"


def test_a_tie_today_decides_a_later_one() -> None:
    ms = [m("M1", D(2017, 1, 1), ZORVAN)]
    rows = resolve_lot(
        ms, [a("A1", D(2019, 1, 1), ZORVAN, QUELLIN), a("A2", D(2021, 1, 1), QUELLIN, BRASKOV)]
    )
    assert [r[:3] for r in rows] == [("A1", "linked", "M1"), ("A2", "linked", "M1")]
    assert ms[0].holder_at(D(2022, 1, 1)) == {BRASKOV}


def test_date_and_borrower() -> None:
    ms = [m("M1", D(2021, 1, 1), ZORVAN)]  # recorded after the assignment
    assert resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV)])[0][1] == "no_candidate"
    ms = [m("M1", D(2018, 1, 1), ZORVAN, "DOE JANE"), m("M2", D(2018, 1, 1), ZORVAN, "ROE JOHN")]
    rows = resolve_lot(ms, [a("A1", D(2020, 1, 1), ZORVAN, BRASKOV, borrower="ROE JOHN")])
    assert rows[0][:3] == ("A1", "linked", "M2")


def test_mers() -> None:
    ms = [m("M1", D(2018, 1, 1), MERS), m("M2", D(2018, 6, 1), ZORVAN)]
    assert resolve_lot(ms, [a("A1", D(2020, 1, 1), MERS, BRASKOV)])[0][:4] == (
        "A1", "linked", "M1", "mers")  # fmt: skip


def test_no_candidate_is_a_gap() -> None:
    ms = [m("M1", D(2018, 1, 1), ZORVAN)]
    assert resolve_lot(ms, [a("A1", D(2020, 1, 1), QUELLIN, BRASKOV)])[0][1] == "no_candidate"


def test_chain_gaps() -> None:
    m1 = m("M1", D(2017, 1, 1), ZORVAN)
    m1.events += [(D(2018, 1, 1), "A1", {ZORVAN}, {QUELLIN}),
                  (D(2020, 1, 1), "A2", {BRASKOV}, {"ZORVAN HERON"})]  # fmt: skip
    assert chain_gaps(m1) == ["A2"]  # BRASKOV never held it of record


def test_candidates_skip_the_assignment_itself() -> None:
    m1 = m("M1", D(2017, 1, 1), ZORVAN)
    m1.events.append((D(2020, 1, 1), "A1", {ZORVAN}, {QUELLIN}))
    assert candidates(a("A1", D(2020, 1, 1), ZORVAN, QUELLIN), [m1]) == {"M1": 1}


def test_link_from_tables() -> None:
    con = connect()
    con.execute("""
        CREATE TABLE al_docs AS SELECT * FROM (VALUES
          ('M1', 'LOT', 'MORTGAGE', DATE '2017-01-01'),
          ('M2', 'LOT', 'MORTGAGE', DATE '2018-01-01'),
          ('C1', 'LOT', 'ASSIGNMENT', DATE '2019-01-01'),
          ('A1', 'LOT', 'ASSIGNMENT', DATE '2020-01-01'))
          t(instrument_uid, lot_uid, doc_type, recorded_on);
        CREATE TABLE al_names AS SELECT * FROM (VALUES
          ('M1', 'lender', 'BANK ZORVAN'), ('M2', 'lender', 'BANK ZORVAN'),
          ('C1', 'assignor', 'BANK ZORVAN'), ('C1', 'assignee', 'QUELLIN TRUST'),
          ('A1', 'assignor', 'BANK ZORVAN'), ('A1', 'assignee', 'BRASKOV LOANS'))
          t(instrument_uid, role, k);
        CREATE TABLE al_cited AS SELECT 'C1' AS assignment_uid, 'M1' AS mortgage_uid;
    """)
    lots = link(con)
    assert con.execute("SELECT * FROM al_link").fetchall() == [("A1", "linked", "M2", "holder", 1)]
    m1 = next(x for x in lots["LOT"] if x.uid == "M1")
    assert m1.holder_at(D(2021, 1, 1)) == {"QUELLIN TRUST"}


def test_combine_lots() -> None:
    from equity.matching.assignment_links import combine

    # each lot's row carries its candidate mortgages; the count is of distinct ones overall
    rows = [("A1", "linked", "M1", "holder", {"M1"}), ("A1", "linked", "M1", "holder", {"M1"}),
            ("A2", "linked", "M1", "holder", {"M1"}), ("A2", "linked", "M2", "holder", {"M2"}),
            ("A3", "linked", "M1", "mers", {"M1"}), ("A3", "no_candidate", None, None, set()),
            ("A4", "linked", "M1", "holder", {"M1"}),
            ("A4", "one_of_n", None, "doubt", {"M2", "M3"}),
            ("A5", "no_candidate", None, None, set())]  # fmt: skip
    assert combine(rows) == [
        ("A1", "linked", "M1", "holder", 1),
        ("A2", "one_of_n", None, "holder", 2),  # the lots disagree
        ("A3", "linked", "M1", "mers", 1),  # a lot that finds nothing does not object
        ("A4", "one_of_n", None, "doubt", 3),
        ("A5", "no_candidate", None, None, 0),
    ]


def test_for_lot() -> None:
    from equity.matching.assignment_links import for_lot

    links, holders = for_lot(
        [("M1", D(2017, 1, 1)), ("M2", D(2018, 1, 1))],
        [("C1", D(2019, 1, 1)), ("A1", D(2020, 1, 1)), ("A2", D(2021, 1, 1))],
        [("M1", "lender", "Zorvan Bank"), ("M2", "lender", "Zorvan Bank"),
         ("C1", "assignor", "Zorvan Bank"), ("C1", "assignee", "Quellin Trust"),
         ("A1", "assignor", "Zorvan Bank"), ("A1", "assignee", "Braskov Loans"),
         ("A2", "assignor", "Heron Tellmar"), ("A2", "assignee", "Vornick Capital")],
        [("C1", "M1")],
    )  # fmt: skip
    assert links == {"A1": ("linked", "M2", "holder", 1), "A2": ("no_candidate", None, None, 0)}
    assert holders == {"M1": ["QUELLIN TRUST"], "M2": ["BRASKOV LOANS"]}


def test_coverage_gap() -> None:
    """Records held from 2016: a mortgage counts only when its borrower took title since."""
    con = connect()
    con.execute("""
        CREATE TABLE al_docs AS SELECT * FROM (VALUES
          ('D1', 'LOT1', 'DEED', DATE '2016-05-01'),
          ('M1', 'LOT1', 'MORTGAGE', DATE '2016-05-01'),
          ('A1', 'LOT1', 'ASSIGNMENT', DATE '2020-01-01'),
          ('M2', 'LOT2', 'MORTGAGE', DATE '2017-01-01'),
          ('A2', 'LOT2', 'ASSIGNMENT', DATE '2020-01-01'))
          t(instrument_uid, lot_uid, doc_type, recorded_on);
        CREATE TABLE al_names AS SELECT * FROM (VALUES
          ('D1', 'grantee', 'DOE JANE'),
          ('M1', 'borrower', 'DOE JANE'), ('M1', 'lender', 'BANK ZORVAN'),
          ('A1', 'assignor', 'BANK ZORVAN'), ('A1', 'assignee', 'BRASKOV LOANS'),
          ('M2', 'borrower', 'ROE JOHN'), ('M2', 'lender', 'BANK ZORVAN'),
          ('A2', 'assignor', 'BANK ZORVAN'), ('A2', 'assignee', 'BRASKOV LOANS'))
          t(instrument_uid, role, k);
        CREATE TABLE al_cited (assignment_uid VARCHAR, mortgage_uid VARCHAR);
    """)
    link(con, D(2016, 1, 1))
    # LOT2's owner took title before the records begin: an older loan may be the one
    assert con.execute("SELECT * FROM al_link ORDER BY 1").fetchall() == [
        ("A1", "linked", "M1", "holder", 1),
        ("A2", "coverage_gap", None, "holder", 1),
    ]
    link(con)  # the whole history held: both tie
    assert con.execute("SELECT status FROM al_link ORDER BY 1").fetchall() == [
        ("linked",), ("linked",)]  # fmt: skip


def test_mers_naming_lenders() -> None:
    mers_z = "AS BANK FOR MERS NOMINEE ZORVAN"
    assert tie({mers_z}, {"AS BANK FOR MERS NOMINEE ZORVAN NA"}) == 3  # the same lender
    assert tie({mers_z}, {MERS}) == 3  # one names no lender
    assert tie({mers_z}, {"AS FOR MERS NOMINEE QUELLIN ZORVAN"}) == 4  # a word apart
    assert tie({mers_z}, {"AS FOR MERS NOMINEE QUELLIN"}) is None  # different lenders


def test_same_day_transfers_that_do_not_chain() -> None:
    # two known transfers of M1 by its lender on one day: the holder is not known
    m1 = m("M1", D(2017, 1, 1), ZORVAN)
    m1.events += [(D(2019, 1, 1), "C1", {ZORVAN}, {QUELLIN}),
                  (D(2019, 1, 1), "C2", {ZORVAN}, {BRASKOV})]  # fmt: skip
    assert m1.holder_at(D(2020, 1, 1)) == set()
    assert chain_gaps(m1) == ["C1", "C2"]


def test_cited_assignment_on_a_lot_its_mortgage_is_not_on() -> None:
    """C1 cites M9 (on LOT9 only) but is indexed on LOT too: QUELLIN holds a loan there that
    LOT's records do not show, so its later sale on LOT is not tied to M1."""
    con = connect()
    con.execute("""
        CREATE TABLE al_docs AS SELECT * FROM (VALUES
          ('M9', 'LOT9', 'MORTGAGE', DATE '2016-01-01'),
          ('M1', 'LOT', 'MORTGAGE', DATE '2017-01-01'),
          ('C1', 'LOT', 'ASSIGNMENT', DATE '2018-01-01'),
          ('C1', 'LOT9', 'ASSIGNMENT', DATE '2018-01-01'),
          ('A2', 'LOT', 'ASSIGNMENT', DATE '2020-01-01'))
          t(instrument_uid, lot_uid, doc_type, recorded_on);
        CREATE TABLE al_names AS SELECT * FROM (VALUES
          ('M9', 'lender', 'BANK ZORVAN'), ('M1', 'lender', 'QUELLIN TRUST'),
          ('C1', 'assignor', 'BANK ZORVAN'), ('C1', 'assignee', 'QUELLIN TRUST'),
          ('A2', 'assignor', 'QUELLIN TRUST'), ('A2', 'assignee', 'BRASKOV LOANS'))
          t(instrument_uid, role, k);
        CREATE TABLE al_cited AS SELECT 'C1' AS assignment_uid, 'M9' AS mortgage_uid;
    """)
    lots = link(con)
    assert con.execute("SELECT * FROM al_link").fetchall() == [
        ("A2", "coverage_gap", None, "holder", 1)]  # fmt: skip
    assert lots["LOT9"][0].holder_at(D(2021, 1, 1)) == {QUELLIN}


def test_undated_documents() -> None:
    """An undated assignment citing what is not loaded may have moved any loan of its seller;
    an undated uncited one gets no row (not decided); an undated mortgage is not covered."""
    con = connect()
    con.execute("""
        CREATE TABLE al_docs AS SELECT * FROM (VALUES
          ('M1', 'LOT', 'MORTGAGE', DATE '2017-01-01'),
          ('M2', 'LOT2', 'MORTGAGE', NULL),
          ('C1', 'LOT', 'ASSIGNMENT', NULL),
          ('U1', 'LOT', 'ASSIGNMENT', NULL),
          ('A2', 'LOT', 'ASSIGNMENT', DATE '2020-01-01'))
          t(instrument_uid, lot_uid, doc_type, recorded_on);
        CREATE TABLE al_names AS SELECT * FROM (VALUES
          ('M1', 'lender', 'BANK ZORVAN'), ('M2', 'lender', 'BANK ZORVAN'),
          ('C1', 'assignor', 'BANK ZORVAN'), ('C1', 'assignee', 'QUELLIN TRUST'),
          ('U1', 'assignor', 'BANK ZORVAN'), ('U1', 'assignee', 'QUELLIN TRUST'),
          ('A2', 'assignor', 'BANK ZORVAN'), ('A2', 'assignee', 'BRASKOV LOANS'))
          t(instrument_uid, role, k);
        CREATE TABLE al_cited AS SELECT 'C1' AS assignment_uid, 'MOD1' AS mortgage_uid;
    """)
    lots = link(con, D(2016, 1, 1))
    assert con.execute("SELECT * FROM al_link").fetchall() == [
        ("A2", "one_of_n", None, "doubt", 1)]  # fmt: skip
    assert not lots["LOT2"][0].covered
