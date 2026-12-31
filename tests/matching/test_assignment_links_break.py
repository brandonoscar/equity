"""The second, adversarial review of PR 397 (equity.matching.assignment_links): its cases,
each of which failed on the review fixes before this round, kept as regression tests. Every
lender, borrower and owner name here is invented."""

from __future__ import annotations

import datetime as dt

from equity.matching.assignment_links import for_lot, link
from equity.matching.release_links import connect

D = dt.date
Z, Q, B, H = "Zorvan Bank", "Quellin Trust", "Braskov Loans", "Heron Tellmar"
DOE = "Doe Jane"
MERS_PLAIN = "Mortgage Electronic Registration Systems Inc"


def lot(mtgs, asgs, cited=(), deeds=(), covered_from=None):
    names = []
    for u, (_d, len_, bor) in mtgs.items():
        names += [(u, "lender", n) for n in len_] + [(u, "borrower", n) for n in bor]
    for u, v in asgs.items():
        _d, sel, buy = v[:3]
        bor = v[3] if len(v) > 3 else []
        names += [(u, "assignor", n) for n in sel] + [(u, "assignee", n) for n in buy]
        names += [(u, "borrower", n) for n in bor]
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


def statuses(con):
    link(con)
    return {r[0]: r[1:] for r in con.execute("SELECT * FROM al_link").fetchall()}


# --- 1. Names: the borrower filter is an exact key, so a middle initial drops the true loan --


def test_01_borrower_middle_initial_drops_the_true_loan_and_links_the_other():
    # Both are Doe's loans from Zorvan; M1 was indexed with her middle initial. The assignment
    # prints "Doe Jane": M1 is dropped as another borrower's and M2 is tied as the only one.
    links, _h = lot(
        {"M1": (D(2016, 1, 1), [Z], ["Doe Jane M"]), "M2": (D(2018, 1, 1), [Z], [DOE])},
        {"A1": (D(2020, 1, 1), [Z], [B], [DOE])},
    )
    assert links["A1"][0] != "linked"


def test_01b_borrower_variant_leaves_the_old_holder_reported():
    # Quellin holds M1 (cited). Its sale to Braskov prints "Doe Jane" (M1: "Doe Jane M"), so it
    # finds no candidate, and for_lot still reports Quellin as holder today.
    _links, holders = lot(
        {"M1": (D(2016, 1, 1), [Z], ["Doe Jane M"])},
        {"C1": (D(2017, 1, 1), [Z], [Q]), "A2": (D(2019, 1, 1), [Q], [B], [DOE])},
        [("C1", "M1")],
    )
    assert holders.get("M1") != ["QUELLIN TRUST"]


# --- 2. Coverage: one new co-owner makes an old owner's loans look loaded --------------------


def test_02_spouse_added_to_title_makes_the_lot_look_covered():
    # Doe owned before the records (she is the grantor of the first loaded deed); the deed adds
    # Doe John. M1's borrowers include him, so M1 counts as covered and A1 is tied, although
    # an older unloaded loan of Doe Jane's may be the one assigned.
    links, _h = lot(
        {"M1": (D(2018, 1, 1), [Z], [DOE, "Doe John"])},
        {"A1": (D(2020, 1, 1), [Z], [B])},
        deeds={"D1": (D(2017, 1, 1), [DOE], [DOE, "Doe John"])},
        covered_from=D(2016, 1, 1),
    )
    assert links["A1"][0] == "coverage_gap"


def test_02b_deed_to_herself_with_a_middle_initial_is_new_title():
    # "Doe Jane M" deeds to "Doe Jane" (the same owner, re-titled): read as a new owner.
    links, _h = lot(
        {"M1": (D(2018, 1, 1), [Z], [DOE])},
        {"A1": (D(2020, 1, 1), [Z], [B])},
        deeds={"D1": (D(2017, 1, 1), ["Doe Jane M"], [DOE])},
        covered_from=D(2016, 1, 1),
    )
    assert links["A1"][0] == "coverage_gap"


# --- 3. Same day: a cited transfer of a loan not on the lot is not read that day -------------


def test_03_same_day_cited_buy_of_an_unloaded_loan_then_sale():
    # C1 (cites M9, which is on L9 only) gives Quellin a loan on L the same day Quellin sells
    # on L. A day earlier this is coverage_gap; the same day it is tied to Quellin's own M3.
    def run(c1_day):
        return statuses(tables(
            [("M9", "L9", "MORTGAGE", D(2016, 1, 1)), ("M3", "L", "MORTGAGE", D(2017, 1, 1)),
             ("C1", "L", "ASSIGNMENT", c1_day), ("C1", "L9", "ASSIGNMENT", c1_day),
             ("A2", "L", "ASSIGNMENT", D(2019, 1, 1))],
            [("M9", "lender", "HERON TELLMAR"), ("M3", "lender", "QUELLIN TRUST"),
             ("C1", "assignor", "HERON TELLMAR"), ("C1", "assignee", "QUELLIN TRUST"),
             ("A2", "assignor", "QUELLIN TRUST"), ("A2", "assignee", "BRASKOV LOANS")],
            [("C1", "M9")],
        ))  # fmt: skip

    assert run(D(2018, 12, 31))["A2"][0] == "coverage_gap"  # holds today
    assert run(D(2019, 1, 1))["A2"][0] != "linked"  # fails


# --- 4. Several lots: an uncited tie leaves no unloaded loan on the lots it did not tie ------


DOCS4 = [("M1", "L1", "MORTGAGE", D(2016, 1, 1)), ("M7", "L2", "MORTGAGE", D(2017, 1, 1)),
         ("A1", "L1", "ASSIGNMENT", D(2018, 1, 1)), ("A1", "L2", "ASSIGNMENT", D(2018, 1, 1)),
         ("A3", "L2", "ASSIGNMENT", D(2020, 1, 1))]  # fmt: skip
NAMES4 = [("M1", "lender", "BANK ZORVAN"), ("M7", "lender", "QUELLIN TRUST"),
          ("A1", "assignor", "BANK ZORVAN"), ("A1", "assignee", "QUELLIN TRUST"),
          ("A3", "assignor", "QUELLIN TRUST"), ("A3", "assignee", "BRASKOV LOANS")]  # fmt: skip


def test_04_linked_assignment_on_two_lots_moves_nothing_on_the_second():
    # A1 (L1 and L2) ties to M1 (L1 only). On L2 Quellin may now hold a loan not loaded, as the
    # cited version of A1 already says (coverage_gap); uncited, A3 is tied to M7.
    assert statuses(tables(DOCS4, NAMES4, [("A1", "M1")]))["A3"][0] == "coverage_gap"  # holds
    assert statuses(tables(DOCS4, NAMES4))["A3"][0] == "coverage_gap"  # fails: linked M7


def test_04b_one_of_n_assignment_on_two_lots_moves_nothing_on_the_second():
    docs = [*DOCS4, ("M2", "L1", "MORTGAGE", D(2016, 2, 1))]
    names = [*NAMES4, ("M2", "lender", "BANK ZORVAN")]
    got = statuses(tables(docs, names))
    assert got["A1"][0] == "one_of_n"
    assert got["A3"][0] != "linked"


# --- 5. MERS for another lender, against a mortgage that prints MERS and its lender apart ----


def test_05_mers_for_zorvan_ties_strongly_to_a_quellin_loan():
    # M1 prints two lender parties: MERS (no lender named) and Quellin. "MERS as nominee for
    # Zorvan" is tied as 'mers' (3), though review case 05 says MERS for two lenders is no tie.
    links, _h = lot(
        {"M1": (D(2017, 1, 1), [MERS_PLAIN, Q], [DOE])},
        {"A1": (D(2019, 1, 1), ["MERS as nominee for Zorvan Bank"], [B])},
    )
    assert links["A1"][0] != "linked"


# --- 6. A cited re-recording of the same assignment rules out the true mortgage ---------------


def test_06_later_cited_copy_of_the_same_sale_excludes_the_true_loan():
    # A1 (Zorvan -> Quellin, 2018, uncited) and C3 (Zorvan -> Quellin, 2020, cites M1): C3 may be
    # A1 re-recorded with its citation. Rule 4 reads C3 as "Zorvan still held M1", drops M1,
    # ties A1 to M2 and reports Quellin as M2's holder.
    links, holders = lot(
        {"M1": (D(2015, 1, 1), [Z], [DOE]), "M2": (D(2016, 1, 1), [Z], [DOE])},
        {"A1": (D(2018, 1, 1), [Z], [Q]), "C3": (D(2020, 1, 1), [Z], [Q])},
        [("C3", "M1")],
    )
    assert links["A1"][0] != "linked"
    assert "M2" not in holders


# --- 7. A later uncited sale by the old holder leaves the new holder reported ---------------


def test_07_later_uncited_sale_by_the_seller_does_not_unsettle_the_holder():
    # Whole history loaded; Zorvan's only loan is M1. A1 ties it to Quellin; in 2021 Zorvan
    # sells a loan on the lot again (no_candidate: an unrecorded step either way). for_lot
    # still names Quellin holder of M1 with no doubt. The cited twin (review case 04) unties.
    _links, holders = lot(
        {"M1": (D(2017, 1, 1), [Z], [DOE])},
        {"A1": (D(2019, 1, 1), [Z], [Q]), "A2": (D(2021, 1, 1), [Z], [B])},
    )
    assert holders.get("M1") != ["QUELLIN TRUST"]


# --- 8. Same-day assignments on one lot are cubic ---------------------------------------------


def test_08_three_hundred_same_day_assignments_on_one_lot_finish():
    import time

    from equity.matching.assignment_links import Assignment, Mortgage, resolve_lot

    n = 300  # a portfolio sale recorded in one day on a parent parcel
    ms = [Mortgage(f"M{i:04d}", D(2010, 1, 1) + dt.timedelta(days=i), {"BANK ZORVAN"},
                   {f"OWNER{i} X"}) for i in range(n)]  # fmt: skip
    asg = [Assignment(f"A{i:04d}", D(2019, 1, 1), {"BANK ZORVAN"}, {"QUELLIN TRUST"}, set())
           for i in range(n)]  # fmt: skip
    t = time.process_time()
    resolve_lot(ms, asg)
    # CPU time, not wall time: a full CI run of 9,000 tests took this from 0.2 s to 2.2 s wall.
    assert time.process_time() - t < 5  # was about n^3 (300 took 22 s); now about n^2
