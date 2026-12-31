"""Releases that cite nothing, tied to mortgages only where the records leave one reading."""

from __future__ import annotations

import duckdb
import pytest

from equity.matching import release_links as rl

MERS = "ELECTRONIC INC MORTGAGE REGISTRATION SYSTEMS"


def run(docs, names, assignees=(), cited=()):
    """docs: (uid, doc_type, recorded_on); all on one lot. names: (uid, role, key)."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE rl_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "doc_type VARCHAR, recorded_on DATE)"
    )
    con.execute("CREATE TABLE rl_names (instrument_uid VARCHAR, role VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE rl_assignee (mortgage_uid VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE rl_cited (mortgage_uid VARCHAR, release_uid VARCHAR)")
    con.executemany("INSERT INTO rl_docs VALUES (?, 'LOT1', ?, ?)", list(docs))
    con.executemany("INSERT INTO rl_names VALUES (?, ?, ?)", list(names))
    if assignees:
        con.executemany("INSERT INTO rl_assignee VALUES (?, ?)", list(assignees))
    if cited:
        con.executemany("INSERT INTO rl_cited VALUES (?, ?)", list(cited))
    rl.link(con)
    return {r[0]: r[1:] for r in con.execute("SELECT * FROM rl_link").fetchall()}


def owner(uid):
    return (uid, "borrower", "TESTOWNER ONE")


def test_lender_release_pays_its_mortgage():
    out = run(
        [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")],
        [owner("M1"), owner("R1"), ("M1", "lender", "ALPHA BANK"), ("R1", "lender", "ALPHA BANK")],
    )
    assert out == {"M1": ("released_parties", "R1", "lender", 1, 1)}


def test_refinance_release_pays_the_old_loan_not_the_newest():
    # today's rule would close M2 (the newest); the release is by M1's lender
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2019-03-04"),
            ("R1", "RELEASE", "2019-04-01"),
        ],
        [
            owner("M1"),
            owner("M2"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("M2", "lender", "OMEGA CREDIT"),
            ("R1", "lender", "ALPHA BANK"),
        ],
    )
    assert out == {"M1": ("released_parties", "R1", "lender", 1, 1)}


def test_two_loans_from_one_lender_and_one_release_is_unknown():
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2019-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
        ],
        [
            owner("M1"),
            owner("M2"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("M2", "lender", "ALPHA BANK"),
            ("R1", "lender", "ALPHA BANK"),
        ],
    )
    # never broken by date: neither is called paid
    assert out == {
        "M1": ("one_of_n", None, "lender", 2, 1),
        "M2": ("one_of_n", None, "lender", 2, 1),
    }


def test_two_releases_close_both_loans_without_naming_which():
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2017-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
            ("R2", "RELEASE", "2020-04-02"),
        ],
        [owner(u) for u in ("M1", "M2", "R1", "R2")]
        + [(u, "lender", "ALPHA BANK") for u in ("M1", "M2", "R1", "R2")],
    )
    assert out == {
        "M1": ("released_parties", None, "lender", 2, 2),
        "M2": ("released_parties", None, "lender", 2, 2),
    }


def test_forced_chain_names_each_release():
    # R2 can only pay M2, so R1 must pay M1
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2017-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
            ("R2", "RELEASE", "2020-04-02"),
        ],
        [owner(u) for u in ("M1", "M2", "R1", "R2")]
        + [
            ("M1", "lender", "ALPHA BANK"),
            ("M2", "lender", "ALPHA BANK"),
            ("R1", "lender", "ALPHA BANK"),
            ("M2", "lender", "OMEGA CREDIT"),
            ("R2", "lender", "OMEGA CREDIT"),
        ],
    )
    assert out["M1"] == ("released_parties", "R1", "lender", 2, 2)
    assert out["M2"] == ("released_parties", "R2", "lender", 2, 2)


def test_assignee_releases():
    out = run(
        [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")],
        [
            owner("M1"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("R1", "lender", "OMEGA SERVICER"),
        ],
        assignees=[("M1", "OMEGA SERVICER")],
    )
    assert out == {"M1": ("released_parties", "R1", "assignee", 1, 1)}


def test_mers_on_both():
    out = run(
        [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")],
        [
            owner("M1"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("M1", "lender", MERS),
            ("R1", "lender", MERS),
        ],
    )
    assert out == {"M1": ("released_parties", "R1", "mers", 1, 1)}


def test_mers_release_on_a_loan_without_mers_is_only_a_doubt():
    out = run(
        [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")],
        [owner("M1"), owner("R1"), ("M1", "lender", "ALPHA BANK"), ("R1", "lender", MERS)],
    )
    assert out == {"M1": ("one_of_n", None, "doubt", 1, 1)}


def test_loan_with_no_lender_named_keeps_the_answer_open():
    # M2 names no lender, so it may be the one R1 pays
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2019-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
        ],
        [
            owner("M1"),
            owner("M2"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("R1", "lender", "ALPHA BANK"),
        ],
    )
    assert out["M1"][0] == "one_of_n" and out["M2"] == ("one_of_n", None, "doubt", 2, 1)


def test_lender_spelling_variant_is_a_doubt_not_a_tie():
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2019-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
        ],
        [
            owner("M1"),
            owner("M2"),
            owner("R1"),
            ("M1", "lender", "BANK CITIZENS"),
            ("M2", "lender", "BANK CITIZENS NA"),
            ("R1", "lender", "BANK CITIZENS NA"),
        ],
    )
    assert out["M1"] == ("one_of_n", None, "doubt", 2, 1)
    assert out["M2"][0] == "one_of_n"


def test_different_lender_is_no_candidate():
    out = run(
        [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")],
        [
            owner("M1"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("R1", "lender", "OMEGA CREDIT"),
        ],
    )
    assert out == {}


@pytest.mark.parametrize("case", ["later", "other_borrower", "cited_release", "cited_mortgage"])
def test_no_pair(case):
    docs = [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2020-05-01")]
    names = [
        owner("M1"),
        owner("R1"),
        ("M1", "lender", "ALPHA BANK"),
        ("R1", "lender", "ALPHA BANK"),
    ]
    cited: list[tuple[str, str]] = []
    if case == "later":
        docs[0] = ("M1", "MORTGAGE", "2021-01-02")
    elif case == "other_borrower":
        names[1] = ("R1", "borrower", "TESTOWNER TWO")
    elif case == "cited_release":
        cited = [("M9", "R1")]
    else:
        cited = [("M1", "R9")]
    assert run(docs, names, cited=cited) == {}


def test_one_release_closes_at_most_one_mortgage():
    pairs = [("R1", f"M{i}", 1) for i in range(5)]
    rows = rl.resolve(pairs)
    assert {r[1] for r in rows} == {"one_of_n"} and all(r[4] == 5 for r in rows)


def test_a_release_naming_a_lender_and_mers_is_that_lenders():
    # 'ALPHA BANK, MERS as nominee' pays ALPHA's loan, not the other MERS loan on the lot
    out = run(
        [
            ("M1", "MORTGAGE", "2016-01-02"),
            ("M2", "MORTGAGE", "2019-03-04"),
            ("R1", "RELEASE", "2020-04-01"),
        ],
        [
            owner("M1"),
            owner("M2"),
            owner("R1"),
            ("M1", "lender", "ALPHA BANK"),
            ("M1", "lender", MERS),
            ("M2", "lender", "OMEGA CREDIT"),
            ("M2", "lender", MERS),
            ("R1", "lender", "ALPHA BANK"),
            ("R1", "lender", MERS),
        ],
    )
    assert out == {"M1": ("released_parties", "R1", "lender", 1, 1)}


# --- the borrowers' purchase on the record, and releases too soon to be a loan's own ---------


def deeds_run(docs, names, deeds):
    """run() with recorded deeds: (uid, recorded_on, side, key)."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE rl_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "doc_type VARCHAR, recorded_on DATE)"
    )
    con.execute("CREATE TABLE rl_names (instrument_uid VARCHAR, role VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE rl_assignee (mortgage_uid VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE rl_cited (mortgage_uid VARCHAR, release_uid VARCHAR)")
    con.execute(
        "CREATE TABLE rl_deeds (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "recorded_on DATE, side VARCHAR, k VARCHAR)"
    )
    con.executemany("INSERT INTO rl_docs VALUES (?, 'LOT1', ?, ?)", list(docs))
    con.executemany("INSERT INTO rl_names VALUES (?, ?, ?)", list(names))
    if deeds:
        con.executemany("INSERT INTO rl_deeds VALUES (?, 'LOT1', ?, ?, ?)", list(deeds))
    rl.link(con)
    return {r[0]: r[1:] for r in con.execute("SELECT * FROM rl_link").fetchall()}


BOUGHT = [("D1", "2018-01-02", "grantee", "TESTOWNER ONE")]
MERS_LOAN = [("M1", "MORTGAGE", "2018-01-02"), ("R1", "RELEASE", "2021-05-01")]
MERS_NAMES = [
    owner("M1"),
    owner("R1"),
    ("M1", "lender", MERS),
    ("R1", "lender", "ALPHA BANK"),  # never named on the mortgage
]


def test_the_one_loan_since_the_purchase_is_paid_whatever_name_released_it():
    assert deeds_run(MERS_LOAN, MERS_NAMES, BOUGHT) == {
        "M1": ("released_parties", "R1", "purchase", 1, 1)
    }


@pytest.mark.parametrize(
    "deeds",
    [
        [],  # no purchase on the record: the release may pay a loan older than the index
        [("D1", "2018-01-02", "grantee", "TESTOWNER TWO")],
        [("D1", "2022-01-02", "grantee", "TESTOWNER ONE")],  # after the release
        # a deed from the owners to themselves is no purchase
        [*BOUGHT, ("D1", "2018-01-02", "grantor", "TESTOWNER ONE")],
        [*BOUGHT, ("D0", "2016-01-02", "grantor", "TESTOWNER ONE")],
    ],
)
def test_without_the_purchase_the_doubt_stays(deeds):
    assert deeds_run(MERS_LOAN, MERS_NAMES, deeds)["M1"][:3] == ("one_of_n", None, "doubt")


def test_with_a_second_loan_of_theirs_the_doubt_stays():
    docs = [*MERS_LOAN, ("M2", "MORTGAGE", "2019-01-02")]
    names = [*MERS_NAMES, owner("M2"), ("M2", "lender", "OMEGA CREDIT")]
    assert deeds_run(docs, names, BOUGHT)["M1"][:3] == ("one_of_n", None, "doubt")


def test_a_release_weeks_after_a_refinance_does_not_close_the_new_loan():
    # the loan it pays is older than the index; before, M1 was called paid
    docs = [("M1", "MORTGAGE", "2020-01-02"), ("R1", "RELEASE", "2020-02-10")]
    names = [owner("M1"), owner("R1"), ("M1", "lender", MERS), ("R1", "lender", MERS)]
    assert deeds_run(docs, names, [])["M1"][:3] == ("one_of_n", None, "doubt")
    # by owners whose purchase is on the record there is no older loan
    assert deeds_run(docs, names, BOUGHT)["M1"][:3] == ("released_parties", "R1", "mers")
    # and after 90 days it is the loan's own
    late = [docs[0], ("R1", "RELEASE", "2020-04-01")]
    assert deeds_run(late, names, [])["M1"][:3] == ("released_parties", "R1", "mers")


def test_with_both_loans_on_the_record_the_refinance_release_pays_the_older():
    docs = [
        ("M1", "MORTGAGE", "2018-01-02"),
        ("M2", "MORTGAGE", "2020-01-02"),
        ("R1", "RELEASE", "2020-02-10"),
    ]
    names = [n for u in ("M1", "M2", "R1") for n in (owner(u), (u, "lender", MERS))]
    assert deeds_run(docs, names, []) == {"M1": ("released_parties", "R1", "mers", 1, 1)}
    # 60 days or more after the newer loan nothing says which
    docs[2] = ("R1", "RELEASE", "2020-03-10")
    assert {v[0] for v in deeds_run(docs, names, []).values()} == {"one_of_n"}
