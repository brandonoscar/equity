"""One debt recorded more than once counts once; two debts that look alike stay two."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import forensic
from equity.matching import equity, liens_ahead, recorded_again, release_links, same_debt
from equity.matching.same_debt import Debt, Paper, group, total
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

D = dt.date.fromisoformat
Ref = tuple[str, str, str]


def loan(uid: str, on: str, amount: float | None = 100000.0, **more: Any) -> Paper:
    names = {k: frozenset(more.pop(k, v)) for k, v in
             (("debtors", ["TESTOWNER ONE"]), ("creditors", ["ALPHATEST BANK"]),
              ("lots", ["L1"]))}  # fmt: skip
    for k in ("signed_on", "released_on"):
        if more.get(k):
            more[k] = D(more[k])
    return Paper(uid, more.pop("kind", "mortgage"), D(on), amount, **names, **more)


def agreement(uid: str, on: str, amount: float | None, **more: Any) -> Paper:
    return loan(uid, on, amount, kind="agreement", debtors=(), creditors=(), **more)


def one(debts: list[Debt]) -> Debt:
    assert len(debts) == 1, [d.papers for d in debts]
    return debts[0]


def reasons(d: Debt) -> set[str]:
    return {s["reason"] for p in d.papers for s in p["same_as"]}


# -- one debt, recorded again ------------------------------------------------------------------


@pytest.mark.parametrize("ref", ["corrects", "re_records", "extends"])
def test_a_cited_re_recording_counts_once_and_both_papers_stay_listed(ref: str) -> None:
    d = one(group([loan("M1", "2020-01-05"), loan("M2", "2020-03-01")], [("M2", "M1", ref)]))
    assert (d.amount, d.papers_amount, d.amount_from) == (100000.0, 200000.0, "M2")
    assert [p["uid"] for p in d.papers] == ["M1", "M2"]
    assert d.papers[1]["same_as"] == [{"reason": ref, "uid": "M1"}]


def test_the_corrected_amount_is_the_one_counted() -> None:
    papers = [loan("M1", "2020-01-05", 325000.0), loan("M2", "2020-03-01", 335000.0)]
    assert one(group(papers, [("M2", "M1", "corrects")])).amount == 335000.0
    # a correction whose index row states no amount leaves the first one standing
    papers = [loan("M1", "2020-01-05", 325000.0), loan("M2", "2020-03-01", 0.0)]
    assert one(group(papers, [("M2", "M1", "corrects")])).amount == 325000.0


def test_a_correction_that_cites_nothing_joins_the_one_loan_it_can_be() -> None:
    fix = loan("M2", "2021-06-01", raw="CORRECTION MORTGAGE", creditors=["OMEGATEST CREDIT"])
    d = one(group([loan("M1", "2020-01-05"), fix]))
    assert reasons(d) == {"correction_type"} and d.amount == 100000.0
    # two loans it could correct: nothing is joined, each is named to the other
    debts = group([loan("M0", "2019-01-05"), loan("M1", "2020-01-05"), fix])
    assert [x.amount for x in debts] == [100000.0] * 3
    assert debts[2].maybe_same == ["M0", "M1"]


def test_a_correction_for_a_far_different_sum_needs_the_agreement_that_states_it() -> None:
    signed = "2026-05-26"
    first = loan("M1", "2026-06-05", 23000.0, signed_on=signed)
    fix = loan("M2", "2026-10-06", 400000.0, raw="CORRM", signed_on=signed)
    debts = group([first, fix])
    assert ([d.amount for d in debts], debts[0].maybe_same) == ([23000.0, 400000.0], ["M2"])
    whole = agreement("A1", "2026-06-05", 400000.0, signed_on=signed)
    assert one(group([first, fix, whole], [("A1", "M1", "modifies")])).amount == 400000.0


def test_a_correction_never_joins_a_paper_of_its_own_day() -> None:
    raw, signed = "CORRM", "2020-03-21"
    debts = group([loan("M1", "2021-04-05", 20046.0, raw=raw, signed_on=signed),
                   loan("M2", "2021-04-05", 510000.0, raw=raw, signed_on=signed)])  # fmt: skip
    assert sorted(x.amount or 0 for x in debts) == [20046.0, 510000.0]


def test_one_signed_paper_recorded_on_two_days_is_one_debt() -> None:
    papers = [loan("M1", "2020-02-20", signed_on="2020-01-17"),
              loan("M2", "2020-09-18", signed_on="2020-01-17")]  # fmt: skip
    assert reasons(one(group(papers))) == {"same_paper"}


# -- near misses: these stay two debts ---------------------------------------------------------


def test_two_equal_loans_on_one_day_are_two_debts() -> None:
    papers = [loan("M1", "2020-06-01", signed_on="2020-05-23"),
              loan("M2", "2020-06-01", signed_on="2020-05-23")]  # fmt: skip
    a, b = group(papers)
    assert total([a, b])["amount"] == 200000.0
    assert (a.maybe_same, b.maybe_same) == (["M2"], ["M1"])


@pytest.mark.parametrize("change", [
    {"signed_on": "2020-01-18"}, {"signed_on": None}, {"amount": 100000.01},
    {"debtors": ["TESTOWNER TWO"]}, {"creditors": ["OMEGATEST CREDIT"]}, {"lots": ["L2"]},
])  # fmt: skip
def test_equal_loans_on_two_days_need_every_field(change: dict[str, Any]) -> None:
    other = {"signed_on": "2020-01-17"} | change
    papers = [loan("M1", "2020-02-20", signed_on="2020-01-17"),
              loan("M2", "2020-09-18", other.pop("amount", 100000.0), **other)]  # fmt: skip
    assert len(group(papers)) == 2


def _again(*papers: Paper) -> list[tuple[str, str]]:
    return [(a, b) for a, b, _ in same_debt.recorded_again(papers)]


def test_a_loan_recorded_again_with_no_signing_date() -> None:
    first = loan("m1", "2020-01-02", 123450)
    assert _again(loan("m2", "2020-12-31", 123450), first) == [("m2", "m1")]
    assert _again(first, loan("m2", "2021-01-02", 123450)) == []  # 366 days
    round_ = loan("m1", "2020-01-02", 150000)
    assert _again(round_, loan("m2", "2020-02-01", 150000)) == [("m2", "m1")]  # 30 days
    assert _again(round_, loan("m2", "2020-02-02", 150000)) == []
    three = [first, loan("m2", "2020-03-02", 123450), loan("m3", "2020-05-02", 123450)]
    assert _again(*three) == [("m2", "m1"), ("m3", "m1")]
    late = loan("m4", "2021-02-02", 123450)  # within a year of m3, not of the first paper
    assert _again(*three, late) == [("m2", "m1"), ("m3", "m1")]
    refs = same_debt.recorded_again(three)
    assert one(group(three, refs)).amount == 123450


@pytest.mark.parametrize("change", [
    {"amount": 123451.0}, {"debtors": ["TESTOWNER TWO"]}, {"lots": ["L1", "L2"]},
    {"creditors": ["BETATEST BANK"]}, {"released": True}, {"signed_on": "2020-01-01"},
    {"kind": "judgment"}, {"amount": None}, {"debtors": []}, {"lots": []},
])  # fmt: skip
def test_recorded_again_needs_every_field(change: dict[str, Any]) -> None:
    amount = change.pop("amount", 123450)
    other = loan("m2", "2020-02-02", amount, **change)
    assert _again(loan("m1", "2020-01-02", 123450), other) == []


@pytest.mark.parametrize(("first", "second", "joined"), [
    ({"creditors": ["MERS"]}, {"creditors": ["MERS"]}, True),
    ({"creditors": ["MERS"]}, {"creditors": ["MERS", "BETATEST BANK"]}, True),
    ({"creditors": ["MERS", "ALPHATEST BANK"]}, {"creditors": ["MERS", "BETATEST BANK"]}, False),
    ({"suffix": "SR"}, {"suffix": "JR"}, False),
    ({"suffix": "SR"}, {}, True),
])  # fmt: skip
def test_mers_and_a_father_and_son(first: Any, second: Any, joined: bool) -> None:
    pair = loan("m1", "2020-01-02", 123450, **first), loan("m2", "2020-02-02", 123450, **second)
    assert _again(*pair) == ([("m2", "m1")] if joined else [])


def test_equal_loans_that_are_not_one_recorded_again() -> None:
    twin = [loan("m1", "2020-01-02", 123450), loan("m2", "2020-02-02", 123450)]
    assert _again(*twin, loan("m3", "2020-02-02", 123450)) == []  # two of one day
    # a timeshare company: many loans on one lot at a few fixed prices
    many = [loan(f"x{i}", "2019-01-02", 9000 + i, released=i % 2 == 0) for i in range(5)]
    assert _again(*twin, *many) == [("m2", "m1")]
    assert _again(*twin, *many, loan("x9", "2019-01-02", 9100)) == []


def test_a_third_equal_loan_of_the_same_day_leaves_the_pair_unjoined() -> None:
    papers = [loan(u, on, signed_on="2020-01-17") for u, on in
              (("M1", "2020-02-20"), ("M2", "2020-02-20"), ("M3", "2020-09-18"))]  # fmt: skip
    assert len(group(papers)) == 3


# -- judgments ---------------------------------------------------------------------------------


def judgment(uid: str, on: str, amount: float = 5000.0, **more: Any) -> Paper:
    return loan(uid, on, amount, **({"kind": "judgment", "lots": ()} | more))


def test_a_judgment_its_renewal_and_its_case_are_one_debt() -> None:
    papers = [judgment("C1", "2010-01-04", court=True, cases=frozenset({"case1"})),
              judgment("J1", "2010-02-01", cases=frozenset({"case1"})),
              judgment("J2", "2019-12-01", 9000.0)]  # fmt: skip
    d = one(group(papers, [("J2", "J1", "extends")]))
    assert (d.amount, d.recorded_debts) == (9000.0, 1)
    assert reasons(d) >= {"same_case", "extends"}


def test_a_court_judgment_joins_its_one_recorded_paper_and_never_one_of_two() -> None:
    court = judgment("C1", "2010-01-04", court=True)
    paper = judgment("J1", "2010-02-01")
    assert reasons(one(group([court, paper]))) == {"court_and_recorded"}
    assert len(group([court, paper, judgment("J2", "2011-02-01")])) == 3
    rival = judgment("C2", "2010-01-05", court=True)
    assert len(group([court, rival, paper])) == 3
    assert len(group([court, judgment("J1", "2010-02-01", 5000.01)])) == 2


# -- releases ----------------------------------------------------------------------------------


def test_a_release_of_either_recording_pays_the_debt() -> None:
    refs = [("M2", "M1", "corrects")]
    old = loan("M1", "2020-01-05", released=True, released_on="2022-01-01")
    assert not one(group([old, loan("M2", "2020-03-01")], refs)).open
    # the mistaken paper let go before the corrected one was recorded: that one is still owed
    old = loan("M1", "2020-01-05", released=True, released_on="2020-02-01")
    d = one(group([old, loan("M2", "2020-03-01")], refs))
    assert d.open and (d.amount, d.papers_amount) == (100000.0, 100000.0)


# -- agreements --------------------------------------------------------------------------------

GAP = [("A1", "M2", "modifies")]
M1, M2 = loan("M1", "2016-01-05", 60000.0), loan("M2", "2020-01-05", 40000.0)


def test_an_agreement_counts_in_place_of_the_loans_it_adds_up_to() -> None:
    # it cites only the new loan; its amount is that loan plus the borrower's other open one
    d = one(group([M1, M2, agreement("A1", "2020-01-05", 100000.0)], GAP))
    assert (d.amount, d.amount_from, d.recorded_debts) == (100000.0, "A1", 2)
    assert {p["uid"]: p["agreement_reason"] for p in d.papers} == {
        "M1": "amounts_add_up", "M2": "modifies", "A1": "agreement"}  # fmt: skip


def test_an_agreement_for_less_than_its_loans_counts_its_own_amount() -> None:
    refs = [*GAP, ("A1", "M1", "modifies")]
    assert one(group([M1, M2, agreement("A1", "2020-01-05", 90000.0)], refs)).amount == 90000.0
    d = one(group([M1, M2, agreement("A1", "2020-01-05", 900.0)], refs))
    assert (d.amount, d.note) == (100000.0, "agreement_states_far_less")


def test_an_agreement_for_more_than_it_names_is_not_added_to_another_open_loan() -> None:
    debts = group([M1, M2, agreement("A1", "2020-01-05", 95000.0)], GAP)
    assert [d.amount for d in debts] == [60000.0, 40000.0]
    assert debts[1].note == "agreement_states_more"
    # with no other open loan the rest is a loan the record does not show: count what it states
    assert one(group([M2, agreement("A1", "2020-01-05", 95000.0)], GAP)).amount == 95000.0


SIGNED = {"signed_on": "2020-01-02"}
TOGETHER = frozenset(["TESTOWNER ONE", "ALPHATEST BANK"])


def test_an_agreement_that_cites_nothing_joins_the_loan_signed_with_it() -> None:
    gap = loan("M2", "2020-01-05", 5000.0, **SIGNED)
    whole = agreement("A1", "2020-01-05", 55000.0, parties=TOGETHER, **SIGNED)
    d = one(group([gap, whole]))
    assert (d.amount, d.amount_from, d.note) == (55000.0, "A1", None)
    assert d.papers[0]["agreement_reason"] == "signed_together"


@pytest.mark.parametrize("change", [
    {"signed_on": "2020-01-03"}, {"parties": frozenset(["TESTOWNER TWO"])}, {"lots": ["L2"]},
    {"signed_on": None}])  # fmt: skip
def test_an_uncited_agreement_needs_every_tie(change: dict[str, Any]) -> None:
    gap = loan("M2", "2020-01-05", 5000.0, **SIGNED)
    whole = agreement("A1", "2020-01-05", 55000.0,
                      **{"parties": TOGETHER, **SIGNED, **change})  # fmt: skip
    assert one(group([gap, whole])).amount == 5000.0


def test_an_uncited_agreement_signed_with_two_loans_joins_neither() -> None:
    two = [loan(u, "2020-01-05", 5000.0 * n, **SIGNED) for n, u in enumerate(("M2", "M3"), 1)]
    whole = agreement("A1", "2020-01-05", 55000.0, parties=TOGETHER, **SIGNED)
    assert [d.amount for d in group([*two, whole])] == [5000.0, 10000.0]


def test_an_agreement_for_more_than_every_open_loan_counts_what_it_states() -> None:
    # M1 and the named M2 make 100,000: a part of the 300,000 is a loan the record does not hold
    debts = group([M1, M2, agreement("A1", "2020-01-05", 300000.0)], GAP)
    assert [d.amount for d in debts] == [60000.0, 300000.0]
    assert debts[1].note == "agreement_covers_unheld_loan"


def test_an_earlier_agreements_total_may_be_inside_a_later_one() -> None:
    m3 = loan("M3", "2022-01-05", 10000.0)
    refs = [*GAP, ("A2", "M3", "modifies")]
    debts = group([M2, agreement("A1", "2020-01-05", 500000.0), m3,
                   agreement("A2", "2022-01-05", 520000.0)], refs)  # fmt: skip
    assert [d.amount for d in debts] == [500000.0, 10000.0]  # not 1,020,000
    assert debts[1].note == "agreement_states_more"


@pytest.mark.parametrize(("second", "debts"), [
    ({"creditors": ["DEVELOPMENT HOUSING SECRETARY URBAN"]}, 1),
    ({"creditors": ["DEVELOPMENT HOUSING SECRETARY URBAN"], "amount": 90000.0}, 2),
    ({"creditors": ["OMEGATEST BANK"]}, 2)])  # fmt: skip
def test_a_reverse_mortgages_copy_to_hud_is_the_same_debt(
    second: dict[str, Any], debts: int
) -> None:
    amount = second.pop("amount", 100000.0)
    got = group([loan("M1", "2020-01-05", **SIGNED),
                 loan("M2", "2020-01-05", amount, **SIGNED, **second)])  # fmt: skip
    assert len(got) == debts
    if debts == 1:
        assert reasons(got[0]) == {"hud_copy"} and got[0].amount == 100000.0


def test_a_later_agreement_reaches_back_through_an_earlier_one_and_an_assignment() -> None:
    m3 = loan("M3", "2022-01-05", 20000.0)
    refs = [("A1", "M1", "modifies"), ("A1", "M2", "modifies"), ("A2", "S1", "modifies"),
            ("S1", "M2", "assigns"), ("A2", "M3", "modifies")]  # fmt: skip
    d = one(group([M1, M2, m3, agreement("A1", "2020-01-05", 100000.0),
                   agreement("A2", "2022-01-05", 118000.0)], refs))  # fmt: skip
    assert (d.amount, d.recorded_debts) == (118000.0, 3)
    why = {p["uid"]: p["agreement_reason"] for p in d.papers}
    assert (why["M1"], why["M2"], why["M3"]) == ("earlier_agreement", "assignment", "modifies")


def test_two_agreements_of_one_day_settle_nothing() -> None:
    refs = [*GAP, ("A2", "M2", "modifies")]
    d = one(group([M2, agreement("A1", "2021-01-05", 30000.0),
                   agreement("A2", "2021-01-05", 35000.0)], refs))  # fmt: skip
    assert (d.amount, d.note) == (40000.0, "two_agreements_same_day")


def test_an_agreement_with_one_loan_paid_or_no_amount_counts_the_loans() -> None:
    refs = [*GAP, ("A1", "M1", "modifies")]
    paid = loan("M1", "2016-01-05", 60000.0, released=True, released_on="2021-01-01")
    d = one(group([paid, M2, agreement("A1", "2020-01-05", 90000.0)], refs))
    assert (d.amount, d.note, d.open) == (40000.0, "part_released", True)
    d = one(group([M1, M2, agreement("A1", "2020-01-05", 0.0)], refs))
    assert (d.amount, d.note) == (100000.0, "agreement_states_no_amount")
    paid_all = agreement("A1", "2020-01-05", 90000.0, released=True)
    assert not one(group([M1, M2, paid_all], refs)).open


def test_a_debt_with_no_stated_amount_is_named_not_guessed() -> None:
    refs = [*GAP, ("A1", "M1", "modifies")]
    blank = loan("M1", "2016-01-05", None)
    d = one(group([blank, M2, agreement("A1", "2020-01-05", None)], refs))
    assert (d.amount, d.unstated) == (40000.0, ["M1"])
    assert total([d])["without_amount"] == 1


# -- the lien stack ----------------------------------------------------------------------------

LOT = "36001-0001"
OR = "ny.testcounty.or"


def _stack(tmp: Path, docs: list[tuple[str, str, str, int, str | None]], refs: list[Ref],
           lien: str | None = None, lender: str = "TESTOWNER LENDER BANK"
           ) -> dict[str, Any]:  # fmt: skip
    """docs: uid, doc type, recorded on, amount, raw type."""
    world = {
        "ny.testcounty.parcels": {
            "parcel": [{"parcel_uid": LOT, "jurisdiction": "36001"}],
            "parcel_assessment": [{"parcel_uid": LOT, "tax_year": 2024,
                                   "appraised_total": 500000, "valid_from": "2024-01-01"}]},
        OR: {
            "party": [{"party_id": "d", "raw_name": "TESTOWNER ALPHA SMITH"},
                      {"party_id": "c", "raw_name": lender}],
            "instrument": [{"instrument_uid": u, "doc_type": t, "recorded_on": on,
                            "principal_amount": a, "doc_type_raw": raw}
                           for u, t, on, a, raw in docs],
            "instrument_party": [
                {"instrument_uid": u, "party_id": p, "role": r} for u, t, *_ in docs
                for p, r in (("d", "borrower" if t == "MORTGAGE" else "debtor"),
                             ("c", "lender" if t == "MORTGAGE" else "creditor"))],
            "instrument_parcel": [{"instrument_uid": u, "parcel_uid": LOT} for u, *_ in docs],
            "instrument_ref": [{"from_uid": a, "to_uid": b, "ref_type": r}
                               for a, b, r in refs]},
    }  # fmt: skip
    write_sources(tmp / "lake", world)
    return forensic.priority_stack(_index(tmp / "lake", tmp / "i.duckdb"), LOT, lien)


def test_the_stack_counts_a_mortgage_recorded_twice_once(tmp_path: Path) -> None:
    s = _stack(tmp_path, [
        ("m1", "MORTGAGE", "2020-01-05", 100000, "MORTGAGE"),
        ("m2", "MORTGAGE", "2020-03-01", 100000, "CORRECTION MORTGAGE"),
        ("j1", "JUDGMENT_LIEN", "2021-01-05", 20000, None)], [], "j1")  # fmt: skip
    p = s["position"]
    assert (p["senior_amount_known"], p["senior_papers_amount"]) == (100000.0, 200000.0)
    assert p["senior"] == ["m1", "m2"] and p["rank"] == 2  # both listed, one debt ahead
    assert p["equity_behind_lien"] == 400000.0
    assert p["senior_debts"][0]["papers"][1]["same_as"] == [
        {"reason": "correction_type", "uid": f"{OR}:m1"}]  # fmt: skip
    assert s["mortgage_debts"]["principal_known"] == 100000.0
    assert s["equity_by_value"][0]["value_less_open_mortgages"] == 400000.0
    # neither recording stands ahead of the other
    second = next(x for x in s["positions"] if x["instrument_uid"] == "m2")
    assert (second["rank"], second["own_debt_papers"]) == (1, [f"{OR}:m1"])


def test_a_city_creditor_is_a_creditor(tmp_path: Path) -> None:
    s = _stack(tmp_path, [("j1", "JUDGMENT_LIEN", "2018-01-05", 7512, None),
                          ("j2", "JUDGMENT_LIEN", "2018-01-25", 7512, None),
                          ("m1", "MORTGAGE", "2021-01-05", 90000, None)],
               [], "m1", lender="CITY OF TESTCOUNTY")  # fmt: skip
    assert s["position"]["senior_debts"][0]["maybe_same"] == [f"{OR}:j2"]


def test_the_stack_keeps_two_equal_loans_of_one_day(tmp_path: Path) -> None:
    s = _stack(tmp_path, [
        ("m1", "MORTGAGE", "2020-01-05", 100000, "MORTGAGE"),
        ("m2", "MORTGAGE", "2020-01-05", 100000, "MORTGAGE"),
        ("j1", "JUDGMENT_LIEN", "2021-01-05", 20000, None)], [], "j1")  # fmt: skip
    assert (s["position"]["senior_amount_known"], s["position"]["rank"]) == (200000.0, 3)
    assert s["encumbrances"][0]["debt"]["maybe_same"] == [f"{OR}:m2"]


def test_an_agreement_after_the_judgment_does_not_change_what_was_ahead(tmp_path: Path) -> None:
    docs = [("m1", "MORTGAGE", "2020-01-05", 100000, None),
            ("j1", "JUDGMENT_LIEN", "2021-01-05", 20000, None),
            ("a1", "MODIFICATION", "2022-01-05", 150000, None),
            ("j2", "JUDGMENT_LIEN", "2023-01-05", 5000, None)]  # fmt: skip
    s = _stack(tmp_path, docs, [("a1", "m1", "modifies")], "j1")
    assert s["position"]["senior_amount_known"] == 100000.0
    j2 = next(x for x in s["positions"] if x["instrument_uid"] == "j2")
    assert j2["amount_ahead_known"] == 170000.0
    assert [a["instrument_uid"] for a in s["agreements"]] == ["a1"]


def test_a_renewed_judgment_counts_once_and_a_release_pays_both(tmp_path: Path) -> None:
    docs = [("j1", "JUDGMENT_LIEN", "2010-01-05", 20000, None),
            ("j2", "JUDGMENT_LIEN", "2019-01-05", 20000, None),
            ("m1", "MORTGAGE", "2021-01-05", 90000, None)]  # fmt: skip
    refs: list[Ref] = [("j2", "j1", "extends")]
    s = _stack(tmp_path / "a", docs, refs, "m1")
    assert s["position"]["senior_amount_known"] == 20000.0
    docs.append(("r1", "RELEASE", "2022-01-05", 0, None))
    s = _stack(tmp_path / "b", docs, [*refs, ("r1", "j2", "satisfies_judgment")], "m1")
    assert s["position"]["senior_amount_known"] == 0
    first = s["encumbrances"][0]
    assert (first["released"], first["release_status"]) == (True, "released_with_its_debt")


def test_a_renewal_filed_as_an_extension_joins_its_judgment(tmp_path: Path) -> None:
    docs = [("j1", "JUDGMENT_LIEN", "2010-01-05", 20000, None),
            ("e1", "EXTENSION", "2019-01-05", 31000, "RENEWAL JUDGMENT"),
            ("m1", "MORTGAGE", "2015-01-05", 90000, None),
            ("m2", "MORTGAGE", "2021-01-05", 90000, None)]  # fmt: skip
    s = _stack(tmp_path, docs, [("e1", "j1", "extends")], "m2")
    ahead = s["position"]["senior_debts"]
    assert [(x["debt"], x["amount"]) for x in ahead] == [
        (f"{OR}:j1", 31000.0), (f"{OR}:m1", 90000.0)]  # fmt: skip
    assert ahead[0]["papers"][1]["same_as"] == [{"reason": "extends", "uid": f"{OR}:j1"}]
    # before the renewal the judgment stood at its own amount
    m1 = next(x for x in s["positions"] if x["instrument_uid"] == "m1")
    assert m1["amount_ahead_known"] == 20000.0


def test_two_equal_judgments_nothing_ties_are_counted_twice_and_named(tmp_path: Path) -> None:
    docs = [("j1", "JUDGMENT_LIEN", "2018-01-05", 7512, None),
            ("j2", "JUDGMENT_LIEN", "2018-01-25", 7512, None),
            ("m1", "MORTGAGE", "2021-01-05", 90000, None)]  # fmt: skip
    s = _stack(tmp_path, docs, [], "m1")
    assert s["position"]["senior_amount_known"] == 15024.0
    assert s["position"]["senior_debts"][0]["maybe_same"] == [f"{OR}:j2"]


# -- the match's own totals --------------------------------------------------------------------


def _match(tmp: Path, docs: list[tuple[str, str, str, float | None, str | None]],
           refs: list[Ref] | None = None, lender: str = "ALPHATEST BANK",
           ) -> duckdb.DuckDBPyConnection:  # fmt: skip
    """equity.compute over one lot worth 1,000,000. docs: uid, doc type, day, amount, signed."""
    src, con = "ny.testcounty.or", release_links.connect()

    def part(table: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
        folder = tmp / src / table
        folder.mkdir(parents=True)
        con.execute(f"CREATE TABLE part ({cols})")
        if rows:
            marks = ", ".join("?" for _ in rows[0])
            con.executemany(f"INSERT INTO part VALUES ({marks})", rows)
        con.execute(f"COPY part TO '{folder}/0.parquet' (FORMAT PARQUET); DROP TABLE part")

    part("instrument", "instrument_uid VARCHAR, source_id VARCHAR, doc_type VARCHAR, "
         "recorded_on DATE, principal_amount DOUBLE, executed_on DATE",
         [(u, src, t, on, a, x) for u, t, on, a, x in docs])  # fmt: skip
    loans = [d[0] for d in docs if d[1] == "MORTGAGE"]
    part("instrument_party", "instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR",
         [(u, p, r) for u in loans for p, r in (("b", "borrower"), ("l", "lender"))]
         + [(d[0], p, "other") for d in docs if d[1] == "MODIFICATION" for p in "bl"])  # fmt: skip
    part("party", "party_id VARCHAR, raw_name VARCHAR",
         [("b", "TESTOWNER ONE"), ("l", lender)])  # fmt: skip
    part("instrument_parcel", "instrument_uid VARCHAR, parcel_uid VARCHAR",
         [(d[0], LOT) for d in docs])  # fmt: skip
    part("instrument_ref", "from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR", list(refs or []))
    con.execute(
        f"CREATE TEMP TABLE matches AS SELECT 'd' AS debtor_party_id, '{LOT}' AS parcel_uid"
    )
    con.execute("CREATE TEMP TABLE debtors AS SELECT 'd' AS party_id, 'ONE TESTOWNER' AS name_key")
    con.execute("CREATE TEMP TABLE debtor_summary AS "
                "SELECT 'd' AS debtor_party_id, 1e6 AS parcel_value")  # fmt: skip
    equity.compute(con, tmp, [src], [])
    return con


TOTALS = """SELECT open_mortgages, open_mortgage_debts, open_mortgage_amount,
    open_mortgage_papers_amount, open_mortgages_no_amount, equity_est FROM debtor_summary"""


def test_the_match_counts_a_mortgage_recorded_twice_once(tmp_path: Path) -> None:
    con = _match(tmp_path, [("m1", "MORTGAGE", "2020-02-20", 1e5, "2020-01-17"),
                            ("m2", "MORTGAGE", "2020-09-18", 1e5, "2020-01-17")])  # fmt: skip
    assert con.execute(TOTALS).fetchone() == (2, 1, 1e5, 2e5, 0, 9e5)
    assert con.execute("SELECT instrument_uid, status, debt_uid, debt_same_as FROM mortgage_status "
                       "ORDER BY 1").fetchall() == [
        ("m1", "open", "m1", []), ("m2", "open", "m1", ["same_paper m1"])]  # fmt: skip


@pytest.mark.parametrize("lender", ["ALPHATEST BANK", "MERS"])
def test_the_match_reads_a_repeat_only_in_a_county_it_is_on_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lender: str
) -> None:
    docs: list[tuple[str, str, str, float | None, str | None]] = [
        ("x.y:m1", "MORTGAGE", "2020-02-20", 99500.0, None),
        ("x.y:m2", "MORTGAGE", "2020-04-20", 99500.0, None)]  # fmt: skip
    off = _match(tmp_path / "off", docs, lender=lender).execute(TOTALS).fetchone()
    monkeypatch.setattr(recorded_again, "load_sources", lambda: ["x.y"])
    on = _match(tmp_path / "on", docs, lender=lender).execute(TOTALS).fetchone()
    assert off == (2, 2, 199000, 199000, 0, 801000)
    assert on == (2, 1, 99500, 199000, 0, 900500)


def test_the_match_keeps_two_equal_loans_and_names_them(tmp_path: Path) -> None:
    con = _match(tmp_path, [("m1", "MORTGAGE", "2020-02-20", 1e5, "2020-01-17"),
                            ("m2", "MORTGAGE", "2020-02-20", 1e5, "2020-01-17")])  # fmt: skip
    assert con.execute(TOTALS).fetchone() == (2, 2, 2e5, 2e5, 0, 8e5)
    row = con.execute(
        "SELECT debt_maybe_same FROM mortgage_status WHERE instrument_uid = 'm1'"
    ).fetchone()
    assert row == (["m2"],)


def test_the_match_counts_an_agreement_signed_with_its_loan(tmp_path: Path) -> None:
    con = _match(tmp_path, [("m2", "MORTGAGE", "2020-01-05", 5e3, "2020-01-02"),
                            ("a1", "MODIFICATION", "2020-01-05", 5.5e4, "2020-01-02")])  # fmt: skip
    assert con.execute(TOTALS).fetchone() == (1, 1, 5.5e4, 5e3, 0, 9.45e5)


def test_the_match_counts_the_agreement_and_a_release_of_one_recording(tmp_path: Path) -> None:
    docs: list[tuple[str, str, str, float | None, str | None]] = [
        ("m1", "MORTGAGE", "2016-01-05", 6e4, None), ("m2", "MORTGAGE", "2020-01-05", 4e4, None),
        ("a1", "MODIFICATION", "2020-01-05", 9e4, None)]  # fmt: skip
    refs = [("a1", "m1", "modifies"), ("a1", "m2", "modifies")]
    con = _match(tmp_path / "a", docs, refs)
    assert con.execute(TOTALS).fetchone() == (2, 1, 9e4, 1e5, 0, 9.1e5)
    # m3 records m2 again; its release pays m2 too, and only m1 is left
    docs = [docs[0], docs[1], ("m3", "MORTGAGE", "2020-03-01", 4e4, None),
            ("r1", "RELEASE", "2022-01-05", None, None)]  # fmt: skip
    con = _match(tmp_path / "b", docs, [("m3", "m2", "corrects"), ("r1", "m3", "releases")])
    assert con.execute(TOTALS).fetchone() == (1, 1, 6e4, 6e4, 0, 9.4e5)


# -- claims and mortgages ahead of a claim -----------------------------------------------------


def _ahead(claims: list[tuple[str, str, float, str]], mortgages: str = "") -> dict[str, Any]:
    """by_claim's row for claim x. claims: uid, day, amount, debt kind; all one debtor's to one
    creditor on one parcel worth 1,000,000."""
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE claims (claim_uid VARCHAR, claim_on DATE, amount DOUBLE, "
                "debt_kind VARCHAR, is_claim BOOLEAN DEFAULT true, released BOOLEAN DEFAULT false, "
                "person_ids VARCHAR[] DEFAULT ['p1'], "
                "creditor_names VARCHAR[] DEFAULT ['TESTACME LLC'])")  # fmt: skip
    con.executemany("INSERT INTO claims (claim_uid, claim_on, amount, debt_kind) "
                    "VALUES (?, ?, ?, ?)", claims)  # fmt: skip
    con.execute("CREATE TEMP TABLE matches AS SELECT claim_uid AS instrument_uid, 'L1' AS "
                "parcel_uid, 'auto' AS decision, 'd' AS debtor_party_id FROM claims")  # fmt: skip
    con.execute("CREATE TEMP TABLE debtor_summary AS "
                "SELECT 'd' AS debtor_party_id, true AS mortgages_checked")  # fmt: skip
    con.execute("CREATE TEMP TABLE value_estimates AS SELECT 'L1' AS parcel_uid, 's' AS source_id, "
                "2024 AS tax_year, 'appraised' AS basis, 1e6 AS value")  # fmt: skip
    con.execute("CREATE TEMP TABLE derived_fact (subject_id VARCHAR, related_id VARCHAR, "
                "fact VARCHAR, value_bool BOOLEAN, value_text VARCHAR)")  # fmt: skip
    if mortgages:
        con.execute(f"CREATE TEMP TABLE mortgage_status AS {mortgages}")
    liens_ahead.build(con)
    return liens_ahead.by_claim(con)["x"]


COURT, LIEN = "court_judgment", "recorded_judgment_or_lien"


def test_a_judgment_and_its_abstract_both_ahead_count_once() -> None:
    e = _ahead([("x", "2022-01-05", 100.0, COURT), ("c1", "2020-01-05", 5000.0, COURT),
                ("i1", "2020-02-05", 5000.0, LIEN)])  # fmt: skip
    assert (e["liens_ahead"], e["debts_ahead"], e["amount_ahead"]) == (2, 1, 5000.0)
    assert [(x["lien_uid"], x["counted"], x["same_debt_as"]) for x in e["liens"]] == [
        ("c1", 0.0, "i1"), ("i1", 5000.0, None)]  # fmt: skip
    assert "same debt as i1, counted once" in liens_ahead.describe(e["liens"][0])
    assert "they record 1 debts, each counted once (10000.00 as recorded)" in liens_ahead.basis(e)


def test_two_equal_judgments_of_one_day_are_two_debts() -> None:
    e = _ahead([("x", "2022-01-05", 100.0, COURT), ("i1", "2020-02-05", 5000.0, LIEN),
                ("i2", "2020-02-05", 5000.0, LIEN)])  # fmt: skip
    assert (e["debts_ahead"], e["amount_ahead"]) == (2, 10000.0)
    # the claim's own twin of the same day is another debt ahead of it, not itself
    e = _ahead([("x", "2020-02-05", 5000.0, LIEN), ("i2", "2020-02-05", 5000.0, LIEN)])
    assert e["amount_ahead"] == 5000.0
    # its abstract is still itself
    e = _ahead([("x", "2020-02-05", 5000.0, COURT), ("i2", "2020-02-05", 5000.0, LIEN)])
    assert e["amount_ahead"] == 0


def test_an_agreement_counts_ahead_only_from_its_own_day() -> None:
    cols = ("instrument_uid, parcel_uid, via_unit, recorded_on, principal_amount, status, "
            "record_uid, debt_uid, debt_open, agreement_on, agreement_amount")  # fmt: skip
    rows = f"""SELECT * FROM (VALUES
        ('m1', 'L1', false, DATE '2016-01-05', 6e4, 'open', 'm1', 'm1', true,
         DATE '2021-01-05', 9e4),
        ('m2', 'L1', false, DATE '2017-01-05', 4e4, 'open', 'm2', 'm1', true,
         DATE '2021-01-05', 9e4),
        ('m3', 'L1', false, DATE '2018-01-05', 4e4, 'open', 'm2', 'm1', true,
         DATE '2021-01-05', 9e4),
        ('m4', 'L1', false, DATE '2018-01-05', 7e4, 'open', 'm4', 'm4', false, NULL, NULL))
        t({cols})"""
    late = _ahead([("x", "2022-01-05", 100.0, COURT)], rows)
    assert (late["liens_ahead"], late["debts_ahead"], late["amount_ahead"]) == (3, 1, 9e4)
    # before the agreement: the first loan, and the second one's latest recording
    early = _ahead([("x", "2020-01-05", 100.0, COURT)], rows)
    assert early["amount_ahead"] == 1e5
    assert {x["lien_uid"]: x["counted"] for x in early["liens"]} == {"m1": 6e4, "m2": 0, "m3": 4e4}
