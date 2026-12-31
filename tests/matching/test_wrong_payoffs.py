"""Payoffs that closed the wrong loan: one test per way it happened, with what must still close.

A mortgage closed by mistake drops out of the debts ahead of our lien, so the equity reads too
high. Every name and paper here is made up.
"""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path
from typing import Any

from equity import forensic
from equity.matching import equity
from equity.matching import release_links as rl
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

SON, FATHER, BARE = "TESTOWNER, PAT JR", "TESTOWNER, PAT SR", "TESTOWNER, PAT"
OLD, LIVE = ("OLD", "2015-03-02"), ("LIVE", "2019-06-03")


def lot(
    loans: list[tuple[str, str]],
    payoffs: list[tuple[str, str]],
    lenders: dict[str, str],
    owners: dict[str, str] | None = None,
    **more: Any,
) -> dict[str, str]:
    """{loan: status} on one lot; one borrower and one lender on every paper. A paper not in
    `owners` is PAT TESTOWNER's."""
    uids = [u for u, _ in [*loans, *payoffs]]
    names = [(u, "borrower", (owners or {}).get(u, BARE)) for u in uids]
    names += [(u, "lender", lenders[u]) for u in uids if u in lenders]
    out = rl.for_lot(loans, payoffs, names, [], [], **more)
    return {u: r[0] for u, r in out.items()}


# --- one vague payoff beside a clear one ------------------------------------------------------


def test_a_vague_payoff_does_not_close_the_live_loan() -> None:
    # R1 is the bank's and pays one of its two loans. R2 only shares a word with the bank: it
    # may pay a loan that is not in the index. Together they closed both.
    bank = "ALPHATEST BANK"
    got = lot([OLD, LIVE], [("R1", "2021-01-05"), ("R2", "2021-02-09")],
              {"OLD": bank, "LIVE": bank, "R1": bank, "R2": "ALPHATEST CARD SERVICES"})  # fmt: skip
    assert got == {"OLD": "one_of_n", "LIVE": "one_of_n"}


def test_a_vague_payoff_does_not_push_a_clear_one_onto_the_live_loan() -> None:
    # R2 may pay OLD only; that is no proof that R1 paid LIVE
    pairs = [("R1", "OLD", 1), ("R1", "LIVE", 1), ("R2", "OLD", 4)]
    assert {r[0]: r[1] for r in rl.resolve(pairs)} == {"OLD": "one_of_n", "LIVE": "one_of_n"}


def test_a_doubt_in_the_middle_of_a_chain_closes_nothing_past_it() -> None:
    # R1 and R3 can both pay A. Only by letting R1 pay B, a doubt, does R2 have to pay C.
    pairs = [("R1", "A", 1), ("R1", "B", 4), ("R3", "A", 1), ("R2", "B", 1), ("R2", "C", 1)]
    got = {r[0]: r[1:3] for r in rl.resolve(pairs)}
    assert got == {"A": ("released_parties", None), "B": ("one_of_n", None),
                   "C": ("one_of_n", None)}  # fmt: skip


def test_one_vague_satisfaction_does_not_close_two_judgments() -> None:
    from equity.matching import judgment_releases as jr

    docs = [("J1", "JUDGMENT", "2015-03-02", "JUDGMENT"),
            ("J2", "JUDGMENT", "2019-06-03", "JUDGMENT"),
            ("S1", "RELEASE", "2021-01-05", "SATISFACTION OF JUDGMENT"),
            ("S2", "RELEASE", "2021-02-09", "SATISFACTION OF JUDGMENT")]  # fmt: skip
    names = [(d[0], "debtor", BARE) for d in docs]
    names += [(u, "creditor", "ALPHATEST BANK") for u in ("J1", "J2", "S1")]
    names += [("S2", "creditor", "ALPHATEST CARD SERVICES")]
    got = jr.for_records(docs, names, [], [])
    assert {j: r[0] for j, r in got.items()} == {"J1": "one_of_n", "J2": "one_of_n"}


def test_two_clear_payoffs_still_close_two_loans() -> None:
    bank = "ALPHATEST BANK"
    got = lot([OLD, LIVE], [("R1", "2021-01-05"), ("R2", "2021-02-09")],
              dict.fromkeys(("OLD", "LIVE", "R1", "R2"), bank))  # fmt: skip
    assert got == {"OLD": "released_parties", "LIVE": "released_parties"}


# --- a father and a son -----------------------------------------------------------------------


def test_a_fathers_payoff_does_not_close_the_sons_loan() -> None:
    bank = {"LIVE": "ALPHATEST BANK", "R1": "ALPHATEST BANK"}
    assert lot([LIVE], [("R1", "2021-01-05")], bank, {"LIVE": SON, "R1": FATHER}) == {}


def test_a_fathers_payoff_closes_the_fathers_loan() -> None:
    bank = dict.fromkeys(("OLD", "LIVE", "R1"), "ALPHATEST BANK")
    got = lot([OLD, LIVE], [("R1", "2021-01-05")], bank, {"OLD": FATHER, "LIVE": SON, "R1": FATHER})
    assert got == {"OLD": "released_parties"}


def test_a_name_without_its_suffix_is_only_a_doubt() -> None:
    # PAT may be PAT JR or his father: the loan stays open, and says a payoff could be its own
    bank = {"LIVE": "ALPHATEST BANK", "R1": "ALPHATEST BANK"}
    payoff = [("R1", "2021-01-05")]
    assert lot([LIVE], payoff, bank, {"LIVE": SON}) == {"LIVE": "one_of_n"}
    assert lot([LIVE], payoff, bank, {"R1": FATHER}) == {"LIVE": "one_of_n"}
    assert lot([LIVE], payoff, bank, {"LIVE": SON, "R1": SON}) == {"LIVE": "released_parties"}


def test_a_co_borrower_settles_a_missing_suffix() -> None:
    names = [("LIVE", "borrower", SON), ("LIVE", "borrower", "TESTOWNER, SAM"),
             ("R1", "borrower", BARE), ("R1", "borrower", "TESTOWNER, SAM"),
             ("LIVE", "lender", "ALPHATEST BANK"), ("R1", "lender", "ALPHATEST BANK")]  # fmt: skip
    got = rl.for_lot([LIVE], [("R1", "2021-01-05")], names, [], [])
    assert got["LIVE"][:2] == ("released_parties", "R1")


# --- the same payoff loaded twice -------------------------------------------------------------


BANK = "ALPHATEST BANK"


def two_indexes(
    a: list[str], b: list[str], owners: dict[str, str] | None = None, **lenders: str
) -> dict[str, str]:
    """OLD and LIVE in index a (and in b, when it lists a copy as OLD_B or LIVE_B); the other
    ids are payoffs of one day, in index a or b."""
    day = {"OLD": OLD[1], "LIVE": LIVE[1]}
    loans = [(u, day[u.removesuffix("_B")]) for u in [*a, *b] if u.removesuffix("_B") in day]
    payoffs = [(u, "2021-01-05") for u in [*a, *b] if u.removesuffix("_B") not in day]
    who = {u: lenders.get(u, BANK) for u, _ in [*loans, *payoffs]}
    return lot(loans, payoffs, who, owners,
               sources=[*((u, "a") for u in a), *((u, "b") for u in b)])  # fmt: skip


def test_one_payoff_in_two_indexes_pays_one_loan() -> None:
    open_both = {"OLD": "one_of_n", "LIVE": "one_of_n"}
    assert two_indexes(["OLD", "LIVE", "R1"], ["R1 again"]) == open_both
    # the two indexes print its lenders differently
    assert two_indexes(["OLD", "LIVE", "R1"], ["R2"], R2="ALPHATEST BANK CORP") == open_both


def test_two_payoffs_and_a_copy_pay_two_loans() -> None:
    # whichever id sorts first: the index that holds both papers is the one read
    for again in ("A0", "R1b", "Z9"):
        got = two_indexes(["OLD", "LIVE", "R1", "R2"], [again])
        assert set(got.values()) == {"released_parties"}, again
    got = two_indexes(["OLD", "LIVE", "R1", "R3"], ["R2", "R4"])
    assert set(got.values()) == {"released_parties"}


def test_a_father_s_payoff_is_no_copy_of_his_son_s() -> None:
    got = two_indexes(["OLD", "LIVE", "R1"], ["R2"],
                      {"OLD": FATHER, "LIVE": SON, "R1": FATHER, "R2": SON})  # fmt: skip
    assert got == {"OLD": "released_parties", "LIVE": "released_parties"}


def test_a_loan_and_its_payoff_both_in_two_indexes_still_close() -> None:
    got = two_indexes(["LIVE", "R1"], ["LIVE_B", "R1_B"])
    assert got == {"LIVE": "released_parties", "LIVE_B": "released_parties"}
    # one payoff, two loans, all of it twice: nothing says which loan
    got = two_indexes(["OLD", "LIVE", "R1"], ["OLD_B", "LIVE_B", "R1_B"])
    assert set(got.values()) == {"one_of_n"} and len(got) == 4


def test_a_copy_of_a_payoff_that_names_its_loan_pays_no_other() -> None:
    # one index prints that R1 pays OLD; the other index's copy of R1 cites nothing
    names = [(u, "borrower", BARE) for u in ("OLD", "LIVE", "R1", "copy")]
    names += [(u, "lender", BANK) for u in ("OLD", "LIVE", "R1", "copy")]
    got = rl.for_lot([OLD, LIVE], [("R1", "2021-01-05"), ("copy", "2021-01-05")], names, [],
                     [("OLD", "R1")], sources=[("OLD", "a"), ("LIVE", "a"), ("R1", "a"),
                                               ("copy", "b")])  # fmt: skip
    assert got == {}


# --- one name, two people -----------------------------------------------------------------------


def test_a_shared_co_borrower_does_not_make_the_father_the_son() -> None:
    names = [("LIVE", "borrower", SON), ("R1", "borrower", FATHER)]
    names += [(u, "borrower", "TESTOWNER, SAM") for u in ("LIVE", "R1")]
    names += [(u, "lender", BANK) for u in ("LIVE", "R1")]
    got = rl.for_lot([LIVE], [("R1", "2021-01-05")], names, [], [])
    assert {u: r[0] for u, r in got.items()} == {"LIVE": "one_of_n"}


def test_the_son_s_purchase_is_not_the_father_s() -> None:
    # a payoff by a lender that only shares a word closes the sole loan of whoever bought here
    who = {"LIVE": BANK, "R1": "ALPHATEST CARD SERVICES"}
    for buyer, want in ((FATHER, "released_parties"), (SON, "one_of_n")):
        got = lot([LIVE], [("R1", "2021-01-05")], who, {"LIVE": FATHER, "R1": FATHER},
                  deeds=[("D", "2018-01-02", "grantee", buyer, None)])  # fmt: skip
        assert got == {"LIVE": want}, buyer


# --- a lot with many loans --------------------------------------------------------------------


def test_a_lot_with_200_loans_is_quick() -> None:
    # reported at 535 seconds: every loan's and every payoff's pairing was worked out again
    n, bank = 200, "ALPHATEST BANK"
    loans = [(f"M{i}", f"{1990 + i // 12}-{i % 12 + 1:02d}-01") for i in range(n)]
    payoffs = [(f"R{i}", f"{2008 + i // 12}-{i % 12 + 1:02d}-02") for i in range(n)]
    began = time.monotonic()
    got = lot(loans, payoffs, dict.fromkeys([u for u, _ in [*loans, *payoffs]], bank))
    assert time.monotonic() - began < 10
    assert set(got.values()) == {"released_parties"} and len(got) == n


# --- the weekly match and the lien stack read the same rule -----------------------------------

LOT, OTHER = "36001-0001", "36001-0002"
A, B = "ny.testcounty.or", "ny.testcounty.old"
# uid, doc type, recorded on, borrower, lots
Paper = tuple[str, str, str, str, list[str]]
LOANS: list[Paper] = [("OLD", "MORTGAGE", "2015-03-02", BARE, [LOT]),
                      ("LIVE", "MORTGAGE", "2019-06-03", BARE, [LOT])]  # fmt: skip


def world(tmp: Path, papers: dict[str, list[Paper]], bank: str = "ALPHATEST BANK") -> Path:
    """A lake of one parcel source and the recorder indexes given, every loan `bank`'s."""
    data: dict[str, dict[str, list[dict[str, Any]]]] = {
        "ny.testcounty.parcels": {
            "parcel": [{"parcel_uid": x, "jurisdiction": "36001"} for x in (LOT, OTHER)]
        }
    }
    for src, docs in papers.items():
        who = sorted({d[3] for d in docs})
        data[src] = {
            "party": [{"party_id": "bank", "raw_name": bank}]
            + [{"party_id": f"p{i}", "raw_name": n} for i, n in enumerate(who)],
            "instrument": [{"instrument_uid": u, "source_id": src, "doc_type": t,
                            "recorded_on": on, "principal_amount": 50000.0}
                           for u, t, on, *_ in docs],
            "instrument_party": [{"instrument_uid": d[0], "party_id": f"p{who.index(d[3])}",
                                  "role": "borrower"} for d in docs]
            + [{"instrument_uid": d[0], "party_id": "bank", "role": "lender"} for d in docs],
            "instrument_parcel": [{"instrument_uid": d[0], "parcel_uid": x}
                                  for d in docs for x in d[4]]}  # fmt: skip
    write_sources(tmp / "lake", data)
    return tmp / "lake"


def closed(tmp: Path, papers: dict[str, list[Paper]], bank: str = "ALPHATEST BANK") -> set[str]:
    """The loans of LOT closed by a payoff; the stack and the match must agree."""
    lake = world(tmp, papers, bank)
    con = rl.connect()
    con.execute(
        f"CREATE TEMP TABLE matches AS SELECT 'd' AS debtor_party_id, '{LOT}' AS parcel_uid"
    )
    con.execute("CREATE TEMP TABLE debtors AS SELECT 'd' AS party_id, 'ONE TESTOWNER' AS name_key")
    con.execute("CREATE TEMP TABLE debtor_summary AS SELECT 'd' AS debtor_party_id, "
                "1e5 AS parcel_value")  # fmt: skip
    equity.compute(con, lake, sorted(papers), [])
    paid = con.execute("SELECT instrument_uid FROM mortgage_status WHERE status <> 'open'")
    match = {str(r[0]) for r in paid.fetchall()}
    stack = forensic.priority_stack(_index(lake, tmp / "i.duckdb"), LOT)
    seen = {str(d["instrument_uid"]) for d in stack["encumbrances"] if d["released"]}
    assert match == seen
    return match


def test_a_payoff_in_two_indexes_pays_one_loan(tmp_path: Path) -> None:
    r: Paper = ("R1", "RELEASE", "2021-01-05", BARE, [LOT])
    again: Paper = ("X9", "RELEASE", "2021-01-05", BARE, [LOT])
    assert closed(tmp_path / "a", {A: [*LOANS, r], B: [again]}) == set()
    # one index gives each paper one id: two ids in it are two payoffs
    assert closed(tmp_path / "b", {A: [*LOANS, r, again]}) == {"OLD", "LIVE"}


def test_the_match_and_the_stack_tell_father_from_son(tmp_path: Path) -> None:
    father: Paper = ("R1", "RELEASE", "2021-01-05", FATHER, [LOT])
    son: Paper = ("LIVE", "MORTGAGE", "2019-06-03", SON, [LOT])
    assert closed(tmp_path / "a", {A: [son, father]}) == set()
    own: Paper = ("R1", "RELEASE", "2021-01-05", SON, [LOT])
    assert closed(tmp_path / "b", {A: [son, own]}) == {"LIVE"}


def test_a_payoff_on_two_lots_may_pay_the_loan_on_the_other(tmp_path: Path) -> None:
    # read one lot at a time, this payoff closed the old loan here and the live one next door
    elsewhere: Paper = ("LIVE2", "MORTGAGE", "2019-06-03", BARE, [OTHER])
    both: Paper = ("R1", "RELEASE", "2021-01-05", BARE, [LOT, OTHER])
    assert closed(tmp_path / "a", {A: [LOANS[0], elsewhere, both]}) == set()
    one_loan: Paper = ("OLD", "MORTGAGE", "2015-03-02", BARE, [LOT, OTHER])
    assert closed(tmp_path / "b", {A: [one_loan, both]}) == {"OLD"}


def test_a_chain_of_lots_is_read_to_its_end(tmp_path: Path) -> None:
    # R1 may pay the loan next door, because R2 may pay the one a lot further
    third = "36001-0003"
    papers: list[Paper] = [
        LOANS[0], ("M2", "MORTGAGE", "2016-03-02", BARE, [OTHER]),
        ("M3", "MORTGAGE", "2017-03-02", BARE, [third]),
        ("R1", "RELEASE", "2021-01-05", BARE, [LOT, OTHER]),
        ("R2", "RELEASE", "2021-02-09", BARE, [OTHER, third])]  # fmt: skip
    assert closed(tmp_path / "a", {A: papers}) == set()


def test_the_stack_reads_a_past_date_on_two_lots(tmp_path: Path) -> None:
    both: Paper = ("R1", "RELEASE", "2021-01-05", BARE, [LOT, OTHER])
    con = _index(world(tmp_path, {A: [LOANS[0], both]}), tmp_path / "i.duckdb")
    for day, want in ((dt.date(2020, 1, 1), False), (dt.date(2022, 1, 1), True)):
        (loan,) = forensic.priority_stack(con, LOT, as_of=day)["encumbrances"]
        assert loan["released"] is want


# --- lenders printed as one word ----------------------------------------------------------------


def test_a_one_word_lender_ties_its_payoff_to_its_loan() -> None:
    # A county prints MERS and PSECU: they were dropped as if no lender were named, so a clear
    # payoff closed nothing.
    for name in ("MERS", "TESTCU"):
        got = lot([OLD, LIVE], [("R1", "2019-06-20")],
                  {"OLD": name, "LIVE": "ALPHATEST BANK", "R1": name})  # fmt: skip
        assert got["OLD"] == "released_parties", name
        assert got.get("LIVE", "open") != "released_parties", name


def test_the_two_spellings_of_mers_are_one() -> None:
    long = "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC"
    for loan, payoff in (("MERS", long), (long, "MERS")):
        assert lot([OLD], [("R1", "2019-06-20")], {"OLD": loan, "R1": payoff}) == {
            "OLD": "released_parties"
        }


def test_one_common_word_names_no_lender() -> None:
    for name in ("BANK", "HOME", "X"):
        got = lot([OLD], [("R1", "2019-06-20")], {"OLD": name, "R1": name})
        assert got == {"OLD": "one_of_n"}, name


def test_a_one_word_borrower_still_ties_nothing() -> None:
    who = {"OLD": "TESTOWNER", "R1": "TESTOWNER"}
    assert lot([OLD], [("R1", "2019-06-20")], {"OLD": "MERS", "R1": "MERS"}, who) == {}


def test_the_match_and_the_stack_read_a_one_word_lender(tmp_path: Path) -> None:
    payoff: Paper = ("R1", "RELEASE", "2021-01-05", BARE, [LOT])
    assert closed(tmp_path / "a", {A: [LOANS[0], payoff]}, "MERS") == {"OLD"}
    assert closed(tmp_path / "b", {A: [LOANS[0], payoff]}, "BANK") == set()
