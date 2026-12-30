"""equity.matching.lien_order: what a recorded subordination does to the order of liens, on
planted cases, and the lien stack that shows both orders. Names are pseudonyms."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from equity import forensic
from equity.matching.lien_order import Lien, Subordination, order
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

LOT, OR = "36001-0001", "ny.testcounty.or"
OLD, NEW, THIRD = "TESTOWNER OLD BANK", "TESTOWNER NEW BANK", "TESTOWNER THIRD BANK"


def lien(uid: str, on: str, *who: str, **more: Any) -> Lien:
    return Lien(uid, date.fromisoformat(on), frozenset(who), **more)


def sub(on: str = "2020-03-05", gives: str | None = OLD, takes: str | None = NEW,
        cites: tuple[str, ...] = (), uid: str = "S1", **more: Any) -> Subordination:  # fmt: skip
    sides = [frozenset([x] if x else []) for x in (gives, takes)]
    return Subordination(uid, date.fromisoformat(on), *sides, cites=frozenset(cites), **more)


CREDIT_LINE = lien("a", "2019-10-10", OLD)
REFINANCE = lien("b", "2020-03-05", NEW)


def why(liens: list[Lien], s: Subordination) -> str | None:
    o = order(liens, [s])
    assert o["status"] == "not_settled" and o["as_subordinated"] is None
    assert o["by_recording"] == [x.uid for x in liens if x.open]  # still shown
    reason: str | None = o["subordinations"][0]["why"]
    return reason


def test_the_older_lien_goes_behind_the_new_loan_whichever_the_paper_cites() -> None:
    for cites in (("b",), ("a",), ("a", "b"), ()):
        o = order([CREDIT_LINE, REFINANCE], [sub(cites=cites)])
        assert (o["status"], o["by_recording"], o["as_subordinated"]) == (
            "changed", ["a", "b"], ["b", "a"])  # fmt: skip
        assert o["subordinations"][0]["behind"] == ["a"]


def test_a_new_loan_put_behind_an_older_one_changes_nothing() -> None:
    o = order([CREDIT_LINE, REFINANCE], [sub(gives=NEW, takes=OLD, cites=("b",))])
    assert (o["status"], o["as_subordinated"]) == ("as_recorded", ["a", "b"])
    assert o["subordinations"][0]["effect"] == "confirms"


def test_a_citation_without_sides_settles_nothing() -> None:
    s = Subordination("S1", date(2020, 3, 5), named=frozenset([OLD, NEW]), cites=frozenset("b"))
    assert why([CREDIT_LINE, REFINANCE], s) == "sides_not_recorded"
    assert order([CREDIT_LINE, REFINANCE], [s])["subordinations"][0]["holders_named"] == ["a", "b"]


def test_one_side_named_or_a_nominee_only_is_not_settled() -> None:
    pair = [CREDIT_LINE, REFINANCE]
    assert why(pair, sub(takes=None, cites=("b",))) == "one_side_named"
    assert why([CREDIT_LINE, lien("b", "2020-03-05")], sub(cites=("b",))) == (
        "cited_holder_not_named")  # fmt: skip
    assert why([CREDIT_LINE, lien("b", "2020-03-05", THIRD)], sub()) == "receiving_lien_not_found"
    assert why([lien("a", "2019-10-10", THIRD), REFINANCE], sub()) == "giving_lien_not_found"
    assert why([CREDIT_LINE, lien("b", "2020-03-05", OLD, NEW)], sub()) == "same_lender_both_sides"


def test_two_liens_of_one_side_need_the_citation() -> None:
    two = [CREDIT_LINE, lien("a2", "2019-11-10", OLD), REFINANCE]
    assert why(two, sub(cites=("b",))) == "giving_lien_one_of_several"
    o = order(two, [sub(cites=("a2",))])
    assert o["as_subordinated"] == ["a", "b", "a2"]
    assert o["subordinations"][0]["also_held"] == ["a"]  # the paper says nothing of it
    assert order(two, [sub(cites=("a", "a2"))])["as_subordinated"] == ["b", "a", "a2"]


def test_a_third_lien_between_leaves_the_order_open() -> None:
    mid = lien("m", "2019-12-01", THIRD)
    assert why([CREDIT_LINE, mid, REFINANCE], sub()) == "liens_between"
    o = order([CREDIT_LINE, mid, REFINANCE], [sub()])
    assert o["subordinations"][0]["liens_between"] == ["m"]
    # one paid, or before both, or after both, is no matter
    paid = lien("m", "2019-12-01", THIRD, open=False, closed_on=date(2021, 1, 1))
    assert order([CREDIT_LINE, paid, REFINANCE], [sub()])["as_subordinated"] == ["b", "a"]
    o = order([lien("0", "2015-01-01", THIRD), CREDIT_LINE, REFINANCE,
               lien("z", "2022-01-01", THIRD)], [sub()])  # fmt: skip
    assert o["as_subordinated"] == ["0", "b", "a", "z"]


def test_an_older_loan_consolidated_with_the_new_one_is_no_third_lien() -> None:
    first = lien("m", "2019-12-01", THIRD, debt="m")
    gap = lien("b", "2020-03-05", NEW, debt="m")
    assert order([CREDIT_LINE, first, gap], [sub()])["as_subordinated"] == ["m", "b", "a"]


def test_giving_way_to_a_consolidated_loan_stands_behind_all_of_it() -> None:
    # A NY CEMA: one loan recorded as two papers (debt "D"), the earlier then the later. The older
    # lien gives way; whichever paper the subordination cites, it stands behind the WHOLE loan, not
    # between its papers.
    older = lien("g", "2019-01-01", OLD)
    early = lien("t1", "2020-01-01", NEW, debt="D")
    late = lien("t2", "2020-06-01", NEW, debt="D")
    for cites in (("t1",), ("t2",), ("t1", "t2"), ()):
        o = order([older, early, late], [sub(cites=cites)])
        assert o["as_subordinated"] == ["t1", "t2", "g"], cites


def test_a_paid_lien_gives_its_place_back() -> None:
    paid = lien("b", "2020-03-05", NEW, open=False, closed_on=date(2023, 1, 1))
    o = order([CREDIT_LINE, paid], [sub()])
    assert (o["status"], o["as_subordinated"]) == ("as_recorded", ["a"])
    assert o["subordinations"][0]["effect"] == "none_now"
    # paid before the paper was recorded: it is not the lien meant
    gone = lien("x", "2018-01-01", OLD, open=False, closed_on=date(2019, 1, 1))
    assert order([gone, CREDIT_LINE, REFINANCE], [sub()])["as_subordinated"] == ["b", "a"]


def test_the_holder_is_the_assignee_from_the_day_it_is_recorded() -> None:
    def sold(on: str) -> Lien:
        return lien("a", "2019-10-10", THIRD, assignees=((date.fromisoformat(on), OLD),))

    assert order([sold("2020-01-01"), REFINANCE], [sub()])["status"] == "changed"
    assert why([sold("2021-01-01"), REFINANCE], sub()) == "giving_lien_not_found"


def test_a_loan_recorded_after_the_paper_must_be_cited() -> None:
    late = lien("b", "2020-04-01", NEW)
    assert order([CREDIT_LINE, late], [sub()])["subordinations"][0]["effect"] == "none_now"
    assert order([CREDIT_LINE, late], [sub(cites=("b",))])["as_subordinated"] == ["b", "a"]


def test_a_later_paper_can_undo_an_earlier_one() -> None:
    back = sub("2021-05-01", gives=NEW, takes=OLD, uid="S2")
    o = order([CREDIT_LINE, REFINANCE], [back, sub()])
    assert [p["subordination"] for p in o["subordinations"]] == ["S1", "S2"]
    assert (o["status"], o["as_subordinated"]) == ("changed", ["a", "b"])


def test_two_liens_of_one_day_are_ordered_by_the_agreement() -> None:
    same_day = [lien("a", "2020-03-05", NEW), lien("b", "2020-03-05", OLD)]
    o = order(same_day, [sub()])
    assert (o["status"], o["as_subordinated"]) == ("changed", ["a", "b"])


def test_a_lease_put_behind_a_mortgage_moves_no_lien() -> None:
    o = order([CREDIT_LINE, REFINANCE], [sub(raw="SUBORDINATION OF LEASE")])
    assert (o["status"], o["subordinations"][0]["effect"]) == ("as_recorded", "lease")


# -- the lien stack ---------------------------------------------------------------------------


def _stack(tmp: Path, roles: tuple[str, str] = ("lender", "other"), as_of: date | None = None,
           mid: bool = False, old: str = OLD) -> dict[str, Any]:  # fmt: skip
    """An old $45,000 credit line, a $300,000 refinance modified to $280,000 the same day,
    a judgment after both, and the credit line's subordination, which cites the refinance."""
    docs = [("m0", "MORTGAGE", "2019-10-10", 45000, "old"),
            ("m1", "MORTGAGE", "2020-03-05", 300000, "new"),
            ("g1", "MODIFICATION", "2020-03-05", 280000, "new"),
            ("s1", "SUBORDINATION", "2020-03-05", None, None),
            ("j1", "JUDGMENT_LIEN", "2021-01-05", 20000, "third")]  # fmt: skip
    if mid:
        docs.append(("j0", "JUDGMENT_LIEN", "2019-12-05", 9000, "third"))
    parties = []
    for u, t, _on, _a, who in docs:
        if t == "SUBORDINATION":
            parties += [(u, "old", roles[0]), (u, "new", roles[1])]
        elif t == "MODIFICATION":
            parties += [(u, "new", "other"), (u, "d", "other")]
        else:
            mortgage = t == "MORTGAGE"
            parties += [(u, "d", "borrower" if mortgage else "debtor"),
                        (u, str(who), "lender" if mortgage else "creditor")]  # fmt: skip
    write_sources(tmp / "lake", {
        "ny.testcounty.parcels": {
            "parcel": [{"parcel_uid": LOT, "jurisdiction": "36001"}],
            "parcel_assessment": [{"parcel_uid": LOT, "tax_year": 2024,
                                   "appraised_total": 500000, "valid_from": "2024-01-01"}]},
        OR: {
            "party": [{"party_id": "d", "raw_name": "TESTOWNER ALPHA SMITH"},
                      {"party_id": "old", "raw_name": old}, {"party_id": "new", "raw_name": NEW},
                      {"party_id": "third", "raw_name": THIRD}],
            "instrument": [{"instrument_uid": u, "doc_type": t, "recorded_on": on,
                            "principal_amount": a} for u, t, on, a, _w in docs],
            "instrument_party": [{"instrument_uid": u, "party_id": p, "role": r}
                                 for u, p, r in parties],
            "instrument_parcel": [{"instrument_uid": u, "parcel_uid": LOT} for u, *_ in docs],
            "instrument_ref": [{"from_uid": "s1", "to_uid": "m1", "ref_type": "subordinates"},
                               {"from_uid": "g1", "to_uid": "m1", "ref_type": "modifies"}]},
    })  # fmt: skip
    return forensic.priority_stack(_index(tmp / "lake", tmp / "i.duckdb"), LOT, "m0", as_of)


def test_the_stack_shows_both_orders_and_the_changed_amount(tmp_path: Path) -> None:
    s = _stack(tmp_path)
    o, m0, m1, j1 = s["lien_order"], *(f"{OR}:{u}" for u in ("m0", "m1", "j1"))
    assert o["status"] == "changed"
    assert [r["lien"] for r in o["by_recording"]] == [m0, m1, j1]
    assert [r["lien"] for r in o["as_subordinated"]] == [m1, m0, j1]
    new = o["as_subordinated"][0]
    assert (new["amount_recorded"], new["amount_counted"]) == (300000.0, 280000.0)
    assert [(c["uid"], c["amount"]) for c in new["changed_by"]] == [(f"{OR}:g1", 280000.0)]
    p = s["position"]
    # by recording the credit line is first; as it agreed, it stands behind the refinance
    assert (p["rank"], p["senior_amount_known"], p["equity_behind_lien"]) == (1, 0.0, 500000.0)
    assert p["as_subordinated"] == {
        "rank": 2, "senior": ["m1"], "amount_ahead_known": 280000.0, "amount_ahead_unknown": [],
        "equity_behind": 220000.0}  # fmt: skip
    at = {x["instrument_uid"]: x for x in s["positions"]}
    assert (at["m1"]["rank"], at["m1"]["rank_as_subordinated"]) == (2, 1)
    # the judgment stands behind both either way
    assert at["j1"]["amount_ahead_known"] == at["j1"]["amount_ahead_as_subordinated"] == 325000.0
    forensic.write_stack_csv(s, tmp_path / "s.csv")
    head = (tmp_path / "s.csv").read_text().splitlines()[0]
    assert "rank_as_subordinated" in head and "lien_order" in head


def test_the_stack_does_not_settle_what_the_index_leaves_open(tmp_path: Path) -> None:
    o = _stack(tmp_path / "a", roles=("other", "other"))
    assert (o["lien_order"]["status"], o["lien_order"]["as_subordinated"]) == ("not_settled", None)
    assert o["lien_order"]["subordinations"][0]["why"] == "sides_not_recorded"
    assert (o["position"]["lien_order"], o["position"]["as_subordinated"]) == ("not_settled", None)
    assert o["position"]["rank"] == 1  # recording order, as before
    between = _stack(tmp_path / "b", mid=True)["lien_order"]["subordinations"][0]
    assert (between["why"], between["liens_between"]) == ("liens_between", [f"{OR}:j0"])


def test_a_city_lender_can_give_way(tmp_path: Path) -> None:
    s = _stack(tmp_path, old="CITY OF TESTCOUNTY")
    assert s["lien_order"]["status"] == "changed"


def test_before_the_paper_was_recorded_there_is_one_order(tmp_path: Path) -> None:
    s = _stack(tmp_path, as_of=date(2020, 1, 1))
    assert (s["lien_order"]["status"], s["lien_order"]["subordinations"]) == ("as_recorded", [])
    assert s["position"]["as_subordinated"] is None
