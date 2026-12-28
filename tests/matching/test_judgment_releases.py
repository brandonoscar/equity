"""Satisfactions that cite nothing, tied to judgments only where the records leave one reading."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.matching import judgment_releases as jr

DEBTOR = "TESTOWNER ONE"
OTHER = "TESTOWNER TWO"


def run(docs, names, assignees=(), cited=()):
    """docs: (uid, doc_type, recorded_on[, raw]); names: (uid, role, key)."""
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE jr_docs (instrument_uid VARCHAR, doc_type VARCHAR, recorded_on DATE, "
        "raw VARCHAR)"
    )
    con.execute("CREATE TABLE jr_names (instrument_uid VARCHAR, role VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE jr_assignee (judgment_uid VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE jr_cited (from_uid VARCHAR, to_uid VARCHAR)")
    con.executemany("INSERT INTO jr_docs VALUES (?, ?, ?, ?)", [(*d, None)[:4] for d in docs])
    con.executemany("INSERT INTO jr_names VALUES (?, ?, ?)", list(names))
    if assignees:
        con.executemany("INSERT INTO jr_assignee VALUES (?, ?)", list(assignees))
    if cited:
        con.executemany("INSERT INTO jr_cited VALUES (?, ?)", list(cited))
    jr.link(con)
    return {r[0]: r[1:] for r in con.execute("SELECT * FROM jr_link").fetchall()}


def debtor(uid, name=DEBTOR):
    return (uid, "debtor", name)


def creditor(uid, name="ALPHA COLLECTIONS LLC"):
    return (uid, "creditor", name)


def test_the_creditors_satisfaction_pays_its_judgment():
    out = run(
        [("J1", "JUDGMENT", "2019-01-02"), ("S1", "RELEASE", "2021-05-01")],
        [debtor("J1"), debtor("S1"), creditor("J1"), creditor("S1")],
    )
    assert out == {"J1": ("paid_parties", "S1", "creditor", 1, 1)}


def test_two_judgments_of_one_creditor_and_one_satisfaction_is_one_of_two():
    # never picked by date: either judgment may be the one paid
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("J2", "JUDGMENT", "2019-01-02"),
            ("S1", "RELEASE", "2021-05-01"),
        ],
        [debtor("J1"), debtor("J2"), debtor("S1"), creditor("J1"), creditor("J2"), creditor("S1")],
    )
    assert out == {
        "J1": ("one_of_n", None, "creditor", 2, 1),
        "J2": ("one_of_n", None, "creditor", 2, 1),
    }


def test_the_creditor_tells_two_judgments_apart():
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("J2", "JUDGMENT", "2019-01-02"),
            ("S1", "RELEASE", "2021-05-01"),
        ],
        [
            debtor("J1"),
            debtor("J2"),
            debtor("S1"),
            creditor("J1"),
            creditor("J2", "OMEGA BANK"),
            creditor("S1", "OMEGA BANK"),
        ],
    )
    assert out == {"J2": ("paid_parties", "S1", "creditor", 1, 1)}


def test_an_assignee_satisfies_the_judgment_assigned_to_it():
    out = run(
        [("J1", "JUDGMENT", "2017-01-02"), ("S1", "RELEASE", "2021-05-01")],
        [debtor("J1"), debtor("S1"), creditor("J1"), creditor("S1", "OMEGA RECEIVABLES LLC")],
        assignees=[("J1", "OMEGA RECEIVABLES LLC")],
    )
    assert out == {"J1": ("paid_parties", "S1", "assignee", 1, 1)}


def test_a_spelling_variant_of_the_creditor_keeps_the_answer_open():
    out = run(
        [("J1", "JUDGMENT", "2017-01-02"), ("S1", "RELEASE", "2021-05-01")],
        [debtor("J1"), debtor("S1"), creditor("J1", "ZETA BANK NA"), creditor("S1", "ZETA BNK")],
    )
    assert out == {"J1": ("one_of_n", None, "doubt", 1, 1)}


def test_a_satisfaction_that_could_pay_a_mortgage_stays_unclear():
    # the satisfaction's creditor also lent the debtor a mortgage, and its wording says neither
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("M1", "LIEN", "2016-03-04"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION"),
        ],
        [debtor("J1"), debtor("M1"), debtor("S1"), creditor("J1"), creditor("M1"), creditor("S1")],
    )
    assert out == {"J1": ("unclear", None, "other_lien", 1, 1)}


def test_a_satisfaction_of_judgment_by_name_is_not_a_mortgage_payoff():
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("M1", "LIEN", "2016-03-04"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION OF JUDGMENT"),
        ],
        [debtor("J1"), debtor("M1"), debtor("S1"), creditor("J1"), creditor("M1"), creditor("S1")],
    )
    assert out == {"J1": ("paid_parties", "S1", "creditor", 1, 1)}


def test_a_satisfaction_of_mortgage_by_name_pays_no_judgment():
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION OF MORTGAGE"),
        ],
        [debtor("J1"), debtor("S1"), creditor("J1"), creditor("S1")],
    )
    assert out == {}


@pytest.mark.parametrize(
    "wording",
    [
        "RELEASE FTL",
        "RELEASE STATE TAX LIEN",
        "RELEASE OF MECHANICS LIEN",
        "TERMINATION",
        "RELEASE LIS PENDENS",
        "CERTIFICATE OF DELINQUENCY RELEASE",
    ],
)
def test_a_release_worded_for_another_lien_pays_no_judgment(wording):
    # Lubbock TX: tax-lien releases between a judgment's parties were tied to the judgment
    out = run(
        [("J1", "JUDGMENT", "2017-01-02"), ("S1", "RELEASE", "2021-05-01", wording)],
        [debtor("J1"), debtor("S1"), creditor("J1"), creditor("S1")],
    )
    assert out == {}


def test_a_tax_lien_of_the_same_parties_leaves_a_bare_release_unclear():
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("T1", "LIEN", "2018-03-04", "STATE TAX LIEN"),
            ("S1", "RELEASE", "2021-05-01", "RELEASE"),
        ],
        [debtor("J1"), debtor("T1"), debtor("S1"), creditor("J1"), creditor("T1"), creditor("S1")],
    )
    assert out == {"J1": ("unclear", None, "other_lien", 1, 1)}


@pytest.mark.parametrize(
    ("paper_on", "expect"),
    [
        ("2018-03-04", ("unclear", None, "other_lien", 1, 1)),  # after the judgment: it may be paid
        ("2016-03-04", ("paid_parties", "S1", "creditor", 1, 1)),  # the lawsuit's earlier papers
    ],
)
def test_an_undescribed_paper_of_the_same_parties_after_the_judgment(paper_on, expect):
    # Santa Rosa FL: COURT PAPER between the judgment's parties, what it is not indexed
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("P1", "PAPER", paper_on, "COURT PAPER"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION"),
        ],
        [debtor("J1"), debtor("P1"), debtor("S1"), creditor("J1"), creditor("P1"), creditor("S1")],
    )
    assert out == {"J1": expect}


def test_an_undescribed_paper_worded_as_a_judgment_is_another_judgment_it_may_pay():
    # Brevard FL: JUDGMENT REAL PROPERTY is indexed as OTHER, not as a judgment
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("P1", "PAPER", "2016-03-04", "JUDGMENT REAL PROPERTY"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION"),
        ],
        [debtor("J1"), debtor("P1"), debtor("S1"), creditor("J1"), creditor("P1"), creditor("S1")],
    )
    assert out == {"J1": ("unclear", None, "other_lien", 1, 1)}


def test_a_financing_statement_of_the_same_parties_leaves_a_bare_satisfaction_unclear():
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("F1", "LIEN", "2015-03-04", "FINANCING STATEMENT"),
            ("S1", "RELEASE", "2021-05-01", "SATISFACTION"),
        ],
        [debtor("J1"), debtor("F1"), debtor("S1"), creditor("J1"), creditor("F1"), creditor("S1")],
    )
    assert out == {"J1": ("unclear", None, "other_lien", 1, 1)}


def test_a_satisfaction_naming_no_creditor_keeps_the_answer_open():
    out = run(
        [("J1", "JUDGMENT", "2017-01-02"), ("S1", "RELEASE", "2021-05-01")],
        [debtor("J1"), debtor("S1"), creditor("J1")],
    )
    assert out == {"J1": ("one_of_n", None, "doubt", 1, 1)}


@pytest.mark.parametrize(
    "case",
    [
        "earlier",
        "other_debtor",
        "other_creditor",
        "cited_satisfaction",
        "cited_judgment",
        "satisfied",
    ],
)
def test_no_pair(case):
    jdate, sdate, sdebtor, screditor = "2019-01-02", "2021-05-01", DEBTOR, "ALPHA COLLECTIONS LLC"
    cited, jraw = (), None
    if case == "earlier":
        sdate = "2018-05-01"
    elif case == "other_debtor":
        sdebtor = OTHER
    elif case == "other_creditor":
        screditor = "OMEGA BANK"
    elif case == "cited_satisfaction":
        cited = [("S1", "M9")]
    elif case == "cited_judgment":
        cited = [("S9", "J1")]
    else:
        jraw = "ABSTRACT OF JUDGMENT (satisfied)"
    out = run(
        [("J1", "JUDGMENT", jdate, jraw), ("S1", "RELEASE", sdate)],
        [debtor("J1"), debtor("S1", sdebtor), creditor("J1"), creditor("S1", screditor)],
        cited=cited,
    )
    assert out == {}


def test_one_satisfaction_closes_one_judgment_two_close_both():
    names = [debtor("J1"), debtor("J2"), creditor("J1"), creditor("J2")]
    names += [x for s in ("S1", "S2") for x in (debtor(s), creditor(s))]
    out = run(
        [
            ("J1", "JUDGMENT", "2017-01-02"),
            ("J2", "JUDGMENT", "2019-01-02"),
            ("S1", "RELEASE", "2021-05-01"),
            ("S2", "RELEASE", "2022-05-01"),
        ],
        names,
    )
    # both are paid; which satisfaction paid which is not known
    assert out == {
        "J1": ("paid_parties", None, "creditor", 2, 2),
        "J2": ("paid_parties", None, "creditor", 2, 2),
    }


def test_the_paid_label_follows_the_test():
    assert jr.resolve([("S1", "J1", 1)], paid="maybe_paid") == [
        ("J1", "maybe_paid", "S1", "creditor", 1, 1)
    ]


def _parquet(con, path: Path, rows: list[dict], cols: str) -> None:
    path.mkdir(parents=True)
    con.execute(f"CREATE OR REPLACE TABLE t ({cols})")
    if rows:
        keys = list(rows[0])
        con.executemany(
            f"INSERT INTO t ({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})",
            [tuple(r[k] for k in keys) for r in rows],
        )
    con.execute(f"COPY t TO '{path}/00000.parquet' (FORMAT parquet)")


def test_the_hidden_citation_test_scores_a_small_lake(tmp_path):
    src = "tx.testcounty.recorder_index"
    con = duckdb.connect()
    base = tmp_path / src
    meta = "source_id VARCHAR, superseded_at TIMESTAMP"
    inst = [
        ("J1", "ABSTRACT_OF_JUDGMENT", "2017-01-02"),
        ("J2", "ABSTRACT_OF_JUDGMENT", "2018-01-02"),
        ("S1", "RELEASE", "2021-05-01"),
        ("S2", "RELEASE", "2022-05-01"),
    ]
    _parquet(
        con,
        base / "instrument",
        [
            {
                "instrument_uid": u,
                "doc_type": t,
                "doc_type_raw": t,
                "recorded_on": d,
                "source_id": src,
            }
            for u, t, d in inst
        ],
        f"instrument_uid VARCHAR, doc_type VARCHAR, doc_type_raw VARCHAR, recorded_on DATE, {meta}",
    )
    parties = {"P1": "TESTOWNER ONE", "P2": "ALPHA COLLECTIONS LLC", "P3": "OMEGA BANK"}
    _parquet(
        con,
        base / "party",
        [{"party_id": k, "raw_name": v, "source_id": src} for k, v in parties.items()],
        f"party_id VARCHAR, raw_name VARCHAR, {meta}",
    )
    ip = [("J1", "P1", "debtor"), ("J1", "P2", "creditor"), ("J2", "P1", "debtor"),
          ("J2", "P3", "creditor"), ("S1", "P1", "borrower"), ("S1", "P2", "lender"),
          ("S2", "P1", "borrower"), ("S2", "P3", "lender")]  # fmt: skip
    _parquet(
        con,
        base / "instrument_party",
        [{"instrument_uid": u, "party_id": p, "role": r, "source_id": src} for u, p, r in ip],
        f"instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR, {meta}",
    )
    _parquet(
        con,
        base / "instrument_ref",
        [
            {"from_uid": "S1", "to_uid": "J1", "ref_type": "releases", "source_id": src},
            {"from_uid": "S2", "to_uid": "J2", "ref_type": "releases", "source_id": src},
        ],
        f"from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR, {meta}",
    )
    for hide_all in (False, True):
        out = jr.hidden_test(str(tmp_path), [src], hide_all=hide_all)
        assert out["test_satisfactions"] == 2
        assert out["called_paid"] == 2
        assert out["called_paid_right"] == 2
        assert out["called_paid_wrong"] == 0
        assert out["named_right"] == 2


def test_a_citation_from_a_satisfaction_naming_nobody_still_settles_its_judgment(tmp_path):
    # Lubbock TX: a satisfaction whose own names were not indexed cites the judgment; a later
    # uncited satisfaction of the same parties must not be read as paying it
    src = "tx.testcounty.recorder_index"
    con = duckdb.connect()
    base = tmp_path / src
    meta = "source_id VARCHAR, superseded_at TIMESTAMP"
    inst = [("J1", "ABSTRACT_OF_JUDGMENT", "2017-01-02"), ("S0", "RELEASE", "2019-05-01"),
            ("S1", "RELEASE", "2021-05-01")]  # fmt: skip
    _parquet(con, base / "instrument",
             [{"instrument_uid": u, "doc_type": t, "doc_type_raw": t, "recorded_on": d,
               "source_id": src} for u, t, d in inst],
             f"instrument_uid VARCHAR, doc_type VARCHAR, doc_type_raw VARCHAR, recorded_on DATE, "
             f"{meta}")  # fmt: skip
    parties = {"P1": "TESTOWNER ONE", "P2": "ALPHA COLLECTIONS LLC"}
    _parquet(con, base / "party",
             [{"party_id": k, "raw_name": v, "source_id": src} for k, v in parties.items()],
             f"party_id VARCHAR, raw_name VARCHAR, {meta}")  # fmt: skip
    ip = [("J1", "P1", "debtor"), ("J1", "P2", "creditor"), ("S1", "P1", "debtor"),
          ("S1", "P2", "creditor")]  # fmt: skip
    _parquet(con, base / "instrument_party",
             [{"instrument_uid": u, "party_id": p, "role": r, "source_id": src} for u, p, r in ip],
             f"instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR, {meta}")  # fmt: skip
    _parquet(con, base / "instrument_ref",
             [{"from_uid": "S0", "to_uid": "J1", "ref_type": "releases", "source_id": src}],
             f"from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR, {meta}")  # fmt: skip
    from equity.matching import release_links

    jcon = release_links.connect()
    jr.inputs_from_lake(jcon, str(tmp_path), [src])
    jr.link(jcon)
    assert jcon.execute("SELECT count(*) FROM jr_link").fetchone() == (0,)
