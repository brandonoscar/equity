"""Payoffs that name no lot and cite nothing, tied to their loans across a whole county index."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import county_payoffs as cp
from equity.matching import equity, release_links

SRC = "fl.hernando.or"
MERS = "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC"
LOT = "L{} Blk7 Un SubTEST ACRES S T R"
Doc = tuple[str, str, str, str | None]  # uid, doc type, recorded on, legal text


def build(
    docs: list[Doc],
    names: list[tuple[str, str, str]],
    refs: list[tuple[str, str, str]] | None = None,
    use: dict[str, cp.Rule] | None = None,
    raw: dict[str, str] | None = None,
) -> dict[str, tuple[Any, ...]]:
    """cp_link as {mortgage: (status, release, basis, candidates, releases)}."""
    con = release_links.connect()
    con.execute(
        "CREATE TABLE i (instrument_uid VARCHAR, source_id VARCHAR, doc_type VARCHAR, "
        "recorded_on DATE, legal_desc_raw VARCHAR, doc_type_raw VARCHAR)"
    )
    con.execute("CREATE TABLE p (party_id VARCHAR, raw_name VARCHAR)")
    con.execute("CREATE TABLE ip (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR)")
    con.execute("CREATE TABLE r (from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR)")
    con.executemany("INSERT INTO i VALUES (?, ?, ?, ?, ?, ?)",
                    [(d[0], SRC, *d[1:], (raw or {}).get(d[0])) for d in docs])  # fmt: skip
    con.executemany("INSERT INTO p VALUES (?, ?)", sorted({(n, n) for _, _, n in names}))
    con.executemany("INSERT INTO ip VALUES (?, ?, ?)", [(u, n, role) for u, role, n in names])
    if refs:
        con.executemany("INSERT INTO r VALUES (?, ?, ?)", refs)
    cp.build_inputs(con, "i", "ip", "p", "r", cp.rules() if use is None else use)
    cp.link(con)
    return {str(x[0]): x[1:] for x in con.execute("SELECT * FROM cp_link").fetchall()}


def loan(uid: str, lender: str = "ALPHATEST BANK", who: str = "TESTOWNER ONE") -> Any:
    return [(uid, "borrower", who), (uid, "lender", lender)]


def payoff(uid: str, lender: str = "ALPHATEST BANK", who: str = "TESTOWNER ONE") -> Any:
    return [(uid, "debtor", who), (uid, "creditor", lender)]


BOUGHT: Doc = ("D1", "DEED", "2024-09-01", LOT.format(1))
BUYER = [("D1", "grantee", "TESTOWNER ONE")]
M1: Doc = ("M1", "MORTGAGE", "2024-09-01", LOT.format(1))


def test_a_payoff_with_no_lot_pays_the_purchase_loan_of_its_borrower_and_lender() -> None:
    out = build(
        [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)],
        [*BUYER, *loan("M1"), *payoff("R1")],
    )
    assert out == {"M1": ("released_parties", "R1", "lender", 1, 1)}


def test_a_fathers_payoff_does_not_close_the_sons_loan() -> None:
    deed = [("D1", "grantee", "TESTOWNER ONE JR")]
    son = loan("M1", who="TESTOWNER ONE JR")
    docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)]
    out = build(docs, [*deed, *son, *payoff("R1", who="TESTOWNER ONE SR")])
    assert out["M1"][:3] == ("maybe_older", None, "borrowers_differ")
    assert build(docs, [*deed, *son, *payoff("R1", who="TESTOWNER ONE JR")])["M1"][1] == "R1"


def test_a_payoff_soon_after_the_loan_may_pay_the_loan_it_replaced() -> None:
    out = build(
        [BOUGHT, M1, ("R1", "RELEASE", "2024-10-10", None)],
        [*BUYER, *loan("M1"), *payoff("R1")],
    )
    assert out == {"M1": ("maybe_older", None, "older_loan", 1, 1)}


def test_without_a_purchase_sale_or_newer_loan_the_payoff_may_be_for_an_older_loan() -> None:
    docs: list[Doc] = [M1, ("R1", "RELEASE", "2025-10-01", None)]
    names = [*loan("M1"), *payoff("R1")]
    assert build(docs, names)["M1"][:3] == ("maybe_older", None, "older_loan")
    # a sale of the lot near the payoff is a reason this loan was paid
    sold: Doc = ("D2", "DEED", "2025-09-20", LOT.format(1))
    seller = [("D2", "grantor", "TESTOWNER ONE")]
    assert build([*docs, sold], [*names, *seller])["M1"][:2] == ("released_parties", "R1")
    # so is a newer loan on it
    newer: Doc = ("M2", "MORTGAGE", "2025-09-20", LOT.format(1))
    out = build([*docs, newer], [*names, *loan("M2", "OMEGATEST CREDIT")])
    assert out["M1"][:2] == ("released_parties", "R1") and "M2" not in out
    # a sale of another lot is not
    other: Doc = ("D2", "DEED", "2025-09-20", LOT.format(9))
    assert build([*docs, other], [*names, *seller])["M1"][0] == "maybe_older"


def test_two_loans_from_one_lender_are_one_of_two_never_the_older_or_newer() -> None:
    docs: list[Doc] = [
        BOUGHT,
        M1,
        ("D2", "DEED", "2024-11-01", LOT.format(2)),
        ("M2", "MORTGAGE", "2024-11-01", LOT.format(2)),
        ("R1", "RELEASE", "2025-10-01", None),
    ]
    names = [*BUYER, ("D2", "grantee", "TESTOWNER ONE"), *loan("M1"), *loan("M2"), *payoff("R1")]
    out = build(docs, names)
    assert out == {
        "M1": ("one_of_n", None, "lender", 2, 1),
        "M2": ("one_of_n", None, "lender", 2, 1),
    }
    # a payoff that prints the lot settles it
    docs[-1] = ("R1", "RELEASE", "2025-10-01", LOT.format(2))
    assert build(docs, names) == {"M2": ("released_parties", "R1", "lender", 1, 1)}


def test_more_payoffs_than_loans_close_nothing() -> None:
    out = build(
        [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None), ("R2", "RELEASE", "2025-11-01", None)],
        [*BUYER, *loan("M1"), *payoff("R1"), *payoff("R2")],
    )
    assert out == {"M1": ("one_of_n", None, "lender", 1, 2)}


def test_mers_alone_never_closes_a_loan() -> None:
    docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)]
    names = [*BUYER, *loan("M1", MERS), ("M1", "lender", "ALPHATEST BANK")]
    assert build(docs, [*names, *payoff("R1", MERS)])["M1"][:3] == ("maybe_older", None, "mers")
    both = [*names, *payoff("R1", MERS), ("R1", "creditor", "ALPHATEST BANK")]
    assert build(docs, both)["M1"][:3] == ("released_parties", "R1", "lender")


@pytest.mark.parametrize("side", ["assignor", "assignee"])  # some clerks index the borrower there
@pytest.mark.parametrize(
    ("assigned", "status"), [("2025-02-01", "released"), ("2025-12-01", "doubt")]
)
def test_the_recorded_new_lender_can_pay_it_off(assigned: str, status: str, side: str) -> None:
    # the assignment cites nothing: it names the borrower, and the old lender on its giving side
    out = build(
        [BOUGHT, M1, ("A1", "ASSIGNMENT", assigned, None), ("R1", "RELEASE", "2025-10-01", None)],
        [
            *BUYER,
            *loan("M1"),
            ("A1", "assignor", "ALPHATEST BANK"),
            ("A1", side, "TESTOWNER ONE"),
            ("A1", "assignee", "SIGMATEST SERVICING"),
            *payoff("R1", "SIGMATEST SERVICING"),
        ],
    )
    if status == "released":
        assert out == {"M1": ("released_parties", "R1", "assignee", 1, 1)}
    else:  # assigned only after the payoff: not yet the lender
        assert out["M1"][:2] == ("maybe_older", None)


def test_only_a_listed_payoff_code_closes_a_loan() -> None:
    use = {SRC: cp.Rule(None, payoff=("SATISFACTION",))}
    docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)]
    names = [*BUYER, *loan("M1"), *payoff("R1")]
    assert build(docs, names, use=use, raw={"R1": "SATISFACTION"})["M1"][1] == "R1"
    out = build(docs, names, use=use, raw={"R1": "RELEASE"})
    assert out["M1"][:3] == ("maybe_older", None, "doubt")
    assert build(docs, names, use={SRC: cp.Rule(None)}, raw={"R1": "RELEASE"})["M1"][1] == "R1"
    # it may still be the paper that paid one of two loans, so it leaves both open
    two: list[Doc] = [*docs, ("M2", "MORTGAGE", "2024-09-02", None),
                      ("R2", "RELEASE", "2025-10-02", None)]  # fmt: skip
    both = [*names, *loan("M2"), *payoff("R2")]
    out = build(two, both, use=use, raw={"R1": "SATISFACTION", "R2": "RELEASE"})
    assert {m: x[1] for m, x in out.items()} == {"M1": None, "M2": None}


def test_a_payoff_that_prints_a_court_case_pays_no_loan() -> None:
    use = {SRC: cp.rules()["fl.indian_river.recorder_index"]}
    names = [*BUYER, *loan("M1"), *payoff("R1")]
    for text, paid in (("2019 CA 000123", False), ("2021 CF 001470 A", False),
                       ("TESTVILLE UNIT 2 LOT 1 BLK 1", True), (None, True)):  # fmt: skip
        docs: list[Doc] = [BOUGHT, ("M1", "MORTGAGE", "2024-09-01", None),
                           ("R1", "RELEASE", "2025-10-01", text)]  # fmt: skip
        assert bool(build(docs, names, use=use, raw={"R1": "SATISFACTION"})) is paid


def test_a_walton_payoff_that_names_another_county_pays_no_loan_here() -> None:
    use = {SRC: cp.rules()["fl.walton.recorder_index"]}
    names = [*BUYER, *loan("M1"), *payoff("R1")]
    for text, paid in (("Legal OKALOOSA COUNTY LOT 1", False), ("Legal", True),
                       ("Legal BAY COLONY", True)):  # fmt: skip
        docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", text)]
        assert bool(build(docs, names, use=use, raw={"R1": "SATISFACTION"})) is paid


def test_a_payoff_by_a_stranger_or_by_other_borrowers_closes_nothing() -> None:
    docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)]
    names = [*BUYER, *loan("M1")]
    assert build(docs, [*names, *payoff("R1", "OMEGATEST CREDIT")]) == {}
    extra = [*names, *payoff("R1"), ("R1", "debtor", "TESTOWNER TWO")]
    assert build(docs, extra)["M1"][:3] == ("maybe_older", None, "borrowers_differ")


def test_a_payoff_that_could_pay_a_judgment_closes_no_loan() -> None:
    out = build(
        [
            BOUGHT,
            M1,
            ("J1", "JUDGMENT_LIEN", "2025-01-01", None),
            ("R1", "RELEASE", "2025-10-01", None),
        ],
        [
            *BUYER,
            *loan("M1"),
            *payoff("R1"),
            ("J1", "debtor", "TESTOWNER ONE"),
            ("J1", "creditor", "ALPHATEST BANK"),
        ],
    )
    assert out["M1"][:3] == ("maybe_older", None, "other_lien")


def test_cited_papers_take_no_part() -> None:
    docs: list[Doc] = [BOUGHT, M1, ("R1", "RELEASE", "2025-10-01", None)]
    names = [*BUYER, *loan("M1"), *payoff("R1")]
    assert build(docs, names, [("R1", "OLDER", "releases")]) == {}


def test_lots_reads_lists_ranges_and_blocks() -> None:
    pattern = cp.rules()[SRC].lot
    assert cp.lots("L8-10,14 Blk Un SubX S T R | L03 Blk2 Un1 SubY S T R", pattern) == {
        "8/", "9/", "10/", "14/", "3/2"}  # fmt: skip
    assert cp.lots("L Blk Un Sub S T R", pattern) == set()
    assert cp.lots("L9-3 Blk1 Un SubX", pattern) == {"9-3/1"}
    assert cp.lots(None, pattern) == set() and cp.lots("L8 Blk1", None) == set()


def test_a_lot_pattern_without_its_two_groups_is_refused(tmp_path: Path) -> None:
    (tmp_path / cp.CONFIG).write_text("sources:\n  zz.test.or:\n    lot: 'L(\\d+)'\n")
    with pytest.raises(ValueError, match="two groups"):
        cp.rules(tmp_path)
    (tmp_path / cp.CONFIG).write_text("sources:\n  zz.test.or: {}\n")
    assert cp.rules(tmp_path) == {"zz.test.or": cp.Rule(None)}


def _lake(tmp_path: Path, source: str, citing: str | None = None) -> Path:
    """One source's parts: a loan on a matched lot, and its payoff with no lot. citing: what the
    payoff's legal text says it pays."""
    con = duckdb.connect()
    tables = {
        "instrument": f"""SELECT * FROM (VALUES
            ('M0', '{source}', 'MORTGAGE', DATE '2015-01-05',
             NULL, '100', '1', '900', NULL::DOUBLE, 'MORTGAGE'),
            ('D1', '{source}', 'DEED', DATE '2024-09-01', 'L1 Blk7 Un Sub',
             '200', '1', '901', NULL, 'DEED'),
            ('M1', '{source}', 'MORTGAGE', DATE '2024-09-01', 'L1 Blk7 Un Sub', '200', '2', '902',
             90000.0, 'MORTGAGE'),
            ('R1', '{source}', 'RELEASE', DATE '2025-10-01', {f"'{citing}'" if citing else "NULL"},
             '300', '1', '903', NULL, 'SATISFACTION'))
            t(instrument_uid, source_id, doc_type, recorded_on, legal_desc_raw, book, page,
              instrument_number, principal_amount, doc_type_raw)""",
        "instrument_party": """SELECT * FROM (VALUES
            ('M0', 'b', 'borrower'), ('M0', 'l', 'lender'), ('D1', 'b', 'grantee'),
            ('M1', 'b', 'borrower'), ('M1', 'l', 'lender'), ('R1', 'b', 'debtor'),
            ('R1', 'l', 'creditor')) t(instrument_uid, party_id, role)""",
        "party": """SELECT * FROM (VALUES ('b', 'TESTOWNER ONE'), ('l', 'ALPHATEST BANK'))
            t(party_id, raw_name)""",
        "instrument_parcel": "SELECT 'M1' AS instrument_uid, '12053-1' AS parcel_uid",
    }  # fmt: skip
    for table, sql in tables.items():
        folder = tmp_path / source / table
        folder.mkdir(parents=True)
        con.execute(f"COPY ({sql}) TO '{folder}/0.parquet' (FORMAT PARQUET)")
    return tmp_path


def _status(lake: Path, source: str) -> tuple[Any, ...]:
    con = release_links.connect()
    con.execute(
        "CREATE TEMP TABLE matches AS SELECT 'd' AS debtor_party_id, '12053-1' AS parcel_uid"
    )
    con.execute("CREATE TEMP TABLE debtors AS SELECT 'd' AS party_id, 'ONE TESTOWNER' AS name_key")
    con.execute(
        "CREATE TEMP TABLE debtor_summary AS SELECT 'd' AS debtor_party_id, 1e5 AS parcel_value"
    )
    equity.compute(con, lake, [source], [])
    row = con.execute(
        "SELECT status, release_note, release_basis, party_release_uid FROM mortgage_status"
    ).fetchone()
    amount = con.execute("""SELECT open_mortgage_amount, equity_est, equity_partial_est
                            FROM debtor_summary""").fetchone()
    assert row is not None and amount is not None
    return (*row, *amount)


def test_the_match_closes_a_loan_whose_payoff_prints_no_lot(tmp_path: Path) -> None:
    lake = _lake(tmp_path, SRC)
    con = duckdb.connect()
    # the older loan is not in the index: only the payoff's parties tie it to M1
    part = lake / SRC / "instrument" / "0.parquet"
    con.execute(f"CREATE TABLE t AS SELECT * FROM '{part}' WHERE instrument_uid <> 'M0'")
    con.execute(f"COPY t TO '{part}' (FORMAT PARQUET)")
    assert _status(lake, SRC) == ("released_parties", None, "county_lender", "R1", 0.0, 1e5, None)


def test_indian_river_payoffs_are_tied_and_a_printed_lot_rules_a_pair_out(tmp_path: Path) -> None:
    src = "fl.indian_river.recorder_index"
    lake = _lake(tmp_path, src)
    part = lake / src / "instrument" / "0.parquet"
    con = duckdb.connect()

    def texts(loan: str, payoff: str | None) -> None:
        con.execute(f"CREATE OR REPLACE TABLE t AS SELECT * FROM '{part}' "
                    "WHERE instrument_uid <> 'M0'")  # fmt: skip
        con.execute("UPDATE t SET legal_desc_raw = CASE WHEN instrument_uid = 'R1' THEN ? "
                    "ELSE ? END", [payoff, loan])  # fmt: skip
        con.execute(f"COPY t TO '{part}' (FORMAT PARQUET)")

    paid = ("released_parties", None, "county_lender", "R1")
    texts("TESTVILLE UNIT 2 LOT 7 BLK 1", None)
    assert _status(lake, src)[:4] == paid
    texts("TESTVILLE UNIT 2 LOT 7 BLK I", "TESTVILLE UNIT TWO LOT 7 BKL 1")
    assert _status(lake, src)[:4] == paid
    texts("TESTVILLE UNIT 2 LOT 7 BLK 1", "TESTVILLE UNIT 2 LOT 8 BLK 1")
    assert _status(lake, src)[0] == "open"
    pattern = cp.rules()[src].lot
    assert cp.lots("TESTVILLE LOT 16A PART LOT 17 BLK 3", pattern) == {"16A/", "17/"}
    assert cp.lots("TESTVILLE LOTS 9 10 BLK G", pattern) == set()  # a list: nothing ruled out


def test_the_match_says_one_of_n_and_keeps_the_debt(tmp_path: Path) -> None:
    # M0 (2015) and M1 are both the lender's; the payoff names no lot. M0 has no parcel, so the
    # county is partly searched and the figure has its own name.
    out = _status(_lake(tmp_path, SRC), SRC)
    assert out[:2] == ("open", "one_of_n") and out[4:] == (90000.0, None, 10000.0)


def test_the_match_leaves_counties_not_listed_alone(tmp_path: Path) -> None:
    out = _status(_lake(tmp_path, "zz.other.or"), "zz.other.or")
    assert out == ("open", None, None, None, 90000.0, None, 10000.0)


def test_hidden_test_counts_a_payoff_of_an_older_loan_as_wrong(tmp_path: Path) -> None:
    # Putnam prints the book and page a payoff pays; M0 (2015) is outside the window
    src = "fl.putnam.or"
    right = cp.hidden_test(
        str(_lake(tmp_path / "a", src, "OR 200 PG 2")), src, "2024-07-17", "2026-11-17"
    )
    assert (right["called_paid"], right["right_payoff"], right["wrong_payoff"]) == (1, 1, 0)
    wrong = cp.hidden_test(
        str(_lake(tmp_path / "b", src, "OR 100 PG 1")), src, "2024-07-17", "2026-11-17"
    )
    assert (wrong["called_paid"], wrong["right_payoff"], wrong["wrong_payoff"]) == (1, 0, 1)
    assert wrong["loans"] == 1 and wrong["loans_paid"] == 0


@pytest.mark.parametrize(
    ("cited", "right", "wrong", "deed", "typo"),
    [
        ("M1", 1, 0, 0, 0),
        ("D1", 0, 1, 1, 0),  # the buyer's deed of the loan's own day
        ("M9", 0, 1, 0, 1),  # no such paper, one character off the loan's number
        ("M0", 0, 1, 0, 0),  # as close, and a loan of its own: really another one
        ("X77", 0, 1, 0, 0),
    ],
)
def test_hidden_test_says_which_wrong_ones_cite_the_deed_or_a_misprint(
    tmp_path: Path, cited: str, right: int, wrong: int, deed: int, typo: int
) -> None:
    src = "tx.tom_green.recorder_index"
    lake = _lake(tmp_path, src)
    folder = lake / src / "instrument_ref"
    folder.mkdir()
    duckdb.sql(
        f"SELECT 'R1' AS from_uid, '{cited}' AS to_uid, 'releases' AS ref_type"
    ).write_parquet(f"{folder}/0.parquet")
    got = cp.hidden_test(str(lake), src, "2024-07-17", "2026-11-17")
    assert (got["called_paid"], got["right_payoff"], got["wrong_payoff"]) == (1, right, wrong)
    assert (got["wrong_cites_deed"], got["wrong_misprint"]) == (deed, typo)
