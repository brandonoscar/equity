"""The code review of PR 397 (equity.matching.assignment_links): its repros, one per bug it
found, kept as regression tests. Every lender, borrower and owner name here is invented."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb

from equity.matching.assignment_links import for_lot, link, ny_test
from equity.matching.release_links import connect

D = dt.date


def lot(mtgs, asgs, cited=(), deeds=(), covered_from=None):
    """for_lot from {uid: (date, lenders, borrowers)}, {uid: (date, sellers, buyers)},
    {uid: (date, grantors, grantees)}."""
    names = []
    for u, (_d, len_, bor) in mtgs.items():
        names += [(u, "lender", n) for n in len_] + [(u, "borrower", n) for n in bor]
    for u, (_d, sel, buy) in asgs.items():
        names += [(u, "assignor", n) for n in sel] + [(u, "assignee", n) for n in buy]
    for u, (_d, gr, ge) in dict(deeds).items():
        names += [(u, "grantor", n) for n in gr] + [(u, "grantee", n) for n in ge]
    return for_lot(
        [(u, v[0]) for u, v in mtgs.items()],
        [(u, v[0]) for u, v in asgs.items()],
        names,
        list(cited),
        [(u, v[0]) for u, v in dict(deeds).items()],
        covered_from,
    )


Z, Q, B, H = "Zorvan Bank", "Quellin Trust", "Braskov Loans", "Heron Tellmar"
DOE = "Doe Jane"


def test_01_cited_assignment_without_readable_assignee_leaves_seller_as_holder():
    # C1 cites M1: Zorvan sold it, buyer printed as one word (dropped by the 2-word filter)
    _links, holders = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"C1": (D(2018, 1, 1), [Z], ["Braskovia"])},
        [("C1", "M1")],
    )
    assert holders.get("M1") != ["BANK ZORVAN"]


def test_01b_and_the_seller_can_sell_it_again():
    links, _h = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"C1": (D(2018, 1, 1), [Z], ["Braskovia"]), "A2": (D(2020, 1, 1), [Z], [Q])},
        [("C1", "M1")],
    )
    assert links["A2"][0] != "linked"


def test_02_same_day_chain_reads_in_uid_order():
    # Z -> Q (uid 9) and Q -> B (uid 1), same day: B holds it
    _links, holders = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"A9": (D(2019, 1, 1), [Z], [Q]), "A1": (D(2019, 1, 1), [Q], [B])},
    )
    assert holders.get("M1") != ["QUELLIN TRUST"]


def test_03_buyer_of_an_undecided_loan_sells_it():
    # A1 moved M1 or M2 to Quellin (one_of_n). Quellin's own M3 is not its only loan then.
    links, _h = lot(
        {
            "M1": (D(2015, 1, 1), [Z], [DOE]),
            "M2": (D(2016, 1, 1), [Z], [DOE]),
            "M3": (D(2017, 1, 1), [Q], [DOE]),
        },
        {"A1": (D(2018, 1, 1), [Z], [Q]), "A2": (D(2020, 1, 1), [Q], [B])},
    )
    assert links["A1"][0] == "one_of_n"
    assert links["A2"][0] != "linked"


def test_03b_buyer_of_a_loan_that_is_not_loaded_sells_it():
    # A1 shows Quellin buying a loan on this lot that is not loaded
    links, _h = lot(
        {"M3": (D(2017, 1, 1), [Q], [DOE])},
        {"A1": (D(2018, 1, 1), [H], [Q]), "A2": (D(2020, 1, 1), [Q], [B])},
    )
    assert links["A1"][0] == "no_candidate"
    assert links["A2"][0] != "linked"


def test_04_a_later_cited_sale_contradicts_the_tie():
    # C2 (cited, 2021): Zorvan still sold M1 in 2021, so A1 (2019) was not M1
    links, _h = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"A1": (D(2019, 1, 1), [Z], [Q]), "C2": (D(2021, 1, 1), [Z], [B])},
        [("C2", "M1")],
    )
    assert links["A1"][0] != "linked"


def test_05_mers_for_two_different_lenders():
    links, _h = lot(
        {"M1": (D(2017, 1, 1), ["MERS as nominee for Zorvan Bank"], [DOE])},
        {"A1": (D(2019, 1, 1), ["MERS as nominee for Quellin Bank"], [B])},
    )
    assert links["A1"][0] != "linked"


def test_05b_mers_mortgage_hides_from_its_lender():
    # M1 prints 'MERS as nominee for Zorvan': Zorvan's assignment may be M1 or M2
    links, _h = lot(
        {
            "M1": (D(2017, 1, 1), ["MERS as nominee for Zorvan Bank"], [DOE]),
            "M2": (D(2018, 1, 1), [Z], [DOE]),
        },
        {"A1": (D(2019, 1, 1), [Z], [B])},
    )
    assert links["A1"][0] != "linked"


def test_06_generic_word_variant_of_the_lender_is_ignored():
    links, _h = lot(
        {
            "M1": (D(2017, 1, 1), ["American Home Loans Inc"], [DOE]),
            "M2": (D(2018, 1, 1), ["American Home Loans"], [DOE]),
        },
        {"A1": (D(2019, 1, 1), ["American Home Loans"], [B])},
    )
    assert links["A1"][0] != "linked"


def test_07_mortgage_with_no_readable_lender_is_ignored():
    links, _h = lot(
        {
            "M1": (D(2017, 1, 1), ["Zorvanbank"], [DOE]),
            "M2": (D(2018, 1, 1), ["Zorvanbank NA"], [DOE]),
        },
        {"A1": (D(2019, 1, 1), ["Zorvanbank NA"], [B])},
    )
    assert links["A1"][0] != "linked"


def test_08_undated_mortgage_is_ignored():
    links, _h = lot(
        {"M1": (None, [Z], [DOE]), "M2": (D(2018, 1, 1), [Z], [DOE])},
        {"A1": (D(2019, 1, 1), [Z], [B])},
    )
    assert links["A1"][0] != "linked"


def test_08b_undated_cited_assignment_is_ignored():
    links, _h = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"C1": (None, [Z], [Q]), "A2": (D(2019, 1, 1), [Z], [B])},
        [("C1", "M1")],
    )
    assert links["A2"][0] != "linked"


def test_09_owner_who_deeds_out_and_back_is_not_a_new_owner():
    # the loaded deeds show Doe owned the lot before 2017: an older loan may be the one
    links, _h = lot(
        {"M1": (D(2018, 1, 1), [Z], [DOE])},
        {"A1": (D(2020, 1, 1), [Z], [B])},
        deeds={
            "D1": (D(2016, 6, 1), [DOE], ["Tellmar Holdings LLC"]),
            "D2": (D(2017, 6, 1), ["Tellmar Holdings LLC"], [DOE]),
        },
        covered_from=D(2016, 1, 1),
    )
    assert links["A1"][0] == "coverage_gap"


def tables(docs, names, cited=()):
    con = connect()
    con.execute(
        "CREATE TABLE al_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "doc_type VARCHAR, recorded_on DATE)"
    )
    con.execute("CREATE TABLE al_names (instrument_uid VARCHAR, role VARCHAR, k VARCHAR)")
    con.execute("CREATE TABLE al_cited (assignment_uid VARCHAR, mortgage_uid VARCHAR)")
    con.executemany("INSERT INTO al_docs VALUES (?, ?, ?, ?)", docs)
    con.executemany("INSERT INTO al_names VALUES (?, ?, ?)", names)
    if cited:
        con.executemany("INSERT INTO al_cited VALUES (?, ?)", list(cited))
    return con


def test_10_a_tie_withdrawn_by_combine_still_decides_later_ones():
    # A1 names both lots: M1 on L1, M2 on L2 -> one_of_n. A2 (L1 only) rests on 'A1 took M1'.
    con = tables(
        [
            ("M1", "L1", "MORTGAGE", D(2017, 1, 1)),
            ("M2", "L2", "MORTGAGE", D(2017, 1, 1)),
            ("A1", "L1", "ASSIGNMENT", D(2018, 1, 1)),
            ("A1", "L2", "ASSIGNMENT", D(2018, 1, 1)),
            ("A2", "L1", "ASSIGNMENT", D(2020, 1, 1)),
        ],
        [
            ("M1", "lender", "BANK ZORVAN"),
            ("M2", "lender", "BANK ZORVAN"),
            ("A1", "assignor", "BANK ZORVAN"),
            ("A1", "assignee", "QUELLIN TRUST"),
            ("A2", "assignor", "QUELLIN TRUST"),
            ("A2", "assignee", "BRASKOV LOANS"),
        ],
    )
    link(con)
    got = dict(con.execute("SELECT assignment_uid, status FROM al_link").fetchall())
    assert got["A1"] == "one_of_n"
    assert got["A2"] != "linked"


def test_11_a_known_transfer_counts_only_on_the_lots_it_shares():
    # M1 covers L1 and L2; C1 cites M1 but is indexed on L1 only. On L2 Zorvan sells again.
    con = tables(
        [
            ("M1", "L1", "MORTGAGE", D(2017, 1, 1)),
            ("M1", "L2", "MORTGAGE", D(2017, 1, 1)),
            ("C1", "L1", "ASSIGNMENT", D(2018, 1, 1)),
            ("A2", "L2", "ASSIGNMENT", D(2020, 1, 1)),
        ],
        [
            ("M1", "lender", "BANK ZORVAN"),
            ("C1", "assignor", "BANK ZORVAN"),
            ("C1", "assignee", "QUELLIN TRUST"),
            ("A2", "assignor", "BANK ZORVAN"),
            ("A2", "assignee", "BRASKOV LOANS"),
        ],
        [("C1", "M1")],
    )
    link(con)
    assert con.execute("SELECT status FROM al_link").fetchone() != ("linked",)


def test_12_assignment_citing_a_modification_is_forgotten():
    # C1 cites MOD1 (a modification of M1): Zorvan no longer holds M1
    links, _h = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"C1": (D(2018, 1, 1), [Z], [Q]), "A2": (D(2020, 1, 1), [Z], [B])},
        [("C1", "MOD1")],
    )
    assert links["A2"][0] != "linked"


def test_13_ny_test_reports_every_wrong_tie(tmp_path: Path):
    """A test assignment citing a loaded modification of an unloaded mortgage is tied to the
    wrong mortgage: the score must show it (as linked, or as truth not loaded)."""
    con = duckdb.connect()
    t = {
        "instrument": (
            "instrument_uid, doc_type, recorded_on",
            """
            ('D1','DEED',DATE '2016-02-01'), ('M9','MORTGAGE',DATE '2016-02-01'),
            ('MOD','MODIFICATION',DATE '2017-01-01'), ('A1','ASSIGNMENT',DATE '2018-01-01')""",
        ),
        "instrument_ref": (
            "from_uid, to_uid, ref_type",
            "('A1','MOD','assigns'), ('MOD','OLD','modifies')",
        ),
        "instrument_parcel": (
            "instrument_uid, parcel_uid",
            "('D1','L'), ('M9','L'), ('MOD','L'), ('A1','L')",
        ),
        "instrument_party": (
            "instrument_uid, party_id, role",
            """
            ('D1','p1','grantee'), ('M9','p1','borrower'), ('M9','p2','lender'),
            ('A1','p2','assignor'), ('A1','p3','assignee')""",
        ),
        "party": (
            "party_id, raw_name",
            "('p1','DOE JANE'), ('p2','ZORVAN BANK'), ('p3','BRASKOV LOANS')",
        ),
    }
    for name, (cols, vals) in t.items():
        (tmp_path / name).mkdir()
        con.execute(
            f"COPY (SELECT * FROM (VALUES {vals}) t({cols})) "
            f"TO '{tmp_path / name / 'a.parquet'}' (FORMAT parquet)"
        )
    out = ny_test(str(tmp_path))
    assert out["uncited_linked"] == 1  # the only assignment, a test one, is tied to M9: wrong
    assert out["linked"] + out["linked_truth_not_loaded"] == 1


def test_14_one_candidate_is_reported_as_two():
    links, _h = lot(
        {"M1": (D(2017, 1, 1), ["Zorvan Bank, N.A."], [DOE])},
        {"A1": (D(2019, 1, 1), ["Zorvan Bank NA"], [B])},
    )
    assert links["A1"] == ("one_of_n", None, "doubt", 1)


def test_14b_candidates_are_distinct_mortgages_over_the_lots():
    docs = [
        (u, x, k, d)
        for x in ("L1", "L2", "L3")
        for u, k, d in (
            ("M1", "MORTGAGE", D(2016, 1, 1)),
            ("M2", "MORTGAGE", D(2017, 1, 1)),
            ("A1", "ASSIGNMENT", D(2018, 1, 1)),
        )
    ]
    con = tables(
        docs,
        [
            ("M1", "lender", "BANK ZORVAN"),
            ("M2", "lender", "BANK ZORVAN"),
            ("A1", "assignor", "BANK ZORVAN"),
            ("A1", "assignee", "QUELLIN TRUST"),
        ],
    )
    link(con)
    assert con.execute("SELECT status, candidates FROM al_link").fetchone() == ("one_of_n", 2)
