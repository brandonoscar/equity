"""Association liens closed by releases that cite nothing, and papers about loans not held."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from equity import forensic
from equity.matching.lien_releases import Lien, Release, link
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

D = dt.date.fromisoformat
CONDO, OWNER = frozenset(["CONDOMINIUM TESTHOUSE"]), frozenset(["TESTOWNER ONE"])


def lien(uid: str, on: str) -> Lien:
    return Lien(uid, D(on), CONDO, OWNER)


def release(uid: str, on: str, names: frozenset[str] = CONDO | OWNER) -> Release:
    return Release(uid, D(on), names)


def test_a_release_naming_both_sides_pays_the_one_lien() -> None:
    got = link([lien("L1", "2018-01-05")], [release("R1", "2019-01-05")])
    assert got == {"L1": ("released_parties", "R1", 1, 1)}


@pytest.mark.parametrize("bad", [
    release("R1", "2017-01-05"), release("R1", "2019-01-05", CONDO),
    release("R1", "2019-01-05", OWNER | {"CONDOMINIUM OTHERTEST"})])  # fmt: skip
def test_no_tie(bad: Release) -> None:
    assert link([lien("L1", "2018-01-05")], [bad]) == {}


def test_a_company_suffix_on_one_paper_only_is_no_difference() -> None:
    named = Lien("L1", D("2018-01-05"), frozenset(["CONDOMINIUM INC TESTHOUSE"]), OWNER)
    assert link([named], [release("R1", "2019-01-05")])["L1"][:2] == ("released_parties", "R1")
    # a name that is little but its suffix keeps it
    short = Lien("L1", D("2018-01-05"), frozenset(["INC TEST"]), OWNER)
    assert link([short], [release("R1", "2019-01-05", OWNER | {"LLC TEST"})]) == {}


def test_one_release_and_two_liens_settles_neither_and_two_releases_settle_both() -> None:
    liens = [lien("L1", "2018-01-05"), lien("L2", "2018-06-05")]
    one = link(liens, [release("R1", "2019-01-05")])
    assert {v[0] for v in one.values()} == {"one_of_n"}
    both = link(liens, [release("R1", "2019-01-05"), release("R2", "2019-02-05")])
    assert {v[:2] for v in both.values()} == {("released_parties", None)}


# -- the lien stack ----------------------------------------------------------------------------

LOT, OR = "36001-0001", "ny.testcounty.or"
NAMES = {"o": "TESTOWNER ALPHA SMITH", "c": "TESTHOUSE CONDOMINIUM BOARD",
         "l": "TESTOWNER LENDER BANK", "x": "OMEGATEST SAVINGS BANK",
         "k": "TESTCOUNTY CLERK OF COURT"}  # fmt: skip


Doc = tuple[str, str, str, float | None, dict[str, str]]


def stack(tmp: Path, docs: list[Doc],
          refs: list[tuple[str, str, str]] | None = None) -> dict[str, Any]:  # fmt: skip
    """docs: uid, type, recorded on, amount, {role: party}; every paper is signed the same day."""
    write_sources(tmp / "lake", {
        "ny.testcounty.parcels": {"parcel": [{"parcel_uid": LOT, "jurisdiction": "36001"}]},
        OR: {
            "party": [{"party_id": k, "raw_name": v} for k, v in NAMES.items()],
            "instrument": [{"instrument_uid": u, "doc_type": t, "recorded_on": on,
                            "executed_on": on, "principal_amount": a}
                           for u, t, on, a, _ in docs],
            "instrument_party": [{"instrument_uid": u, "party_id": p, "role": r.rstrip("2")}
                                 for u, *_, who in docs for r, p in who.items()],
            "instrument_parcel": [{"instrument_uid": d[0], "parcel_uid": LOT} for d in docs],
            "instrument_ref": [{"from_uid": a, "to_uid": b, "ref_type": r}
                               for a, b, r in refs or []]}})  # fmt: skip
    return forensic.priority_stack(_index(tmp / "lake", tmp / "i.duckdb"), LOT)


LOAN = {"borrower": "o", "lender": "l"}
CHARGES = ("s1", "STATUTORY_LIEN", "2018-01-05", None, {"creditor": "c", "debtor": "o"})
PAID = ("r1", "RELEASE", "2019-01-05", None, {"other": "c", "other2": "o"})


def test_the_stack_closes_a_condominium_lien_its_release_names(tmp_path: Path) -> None:
    s = stack(tmp_path, [CHARGES, PAID])
    (got,) = s["encumbrances"]
    assert (got["released"], got["release_status"]) == (True, "released_by_parties")
    assert got["release_link"]["release_uid"] == "r1"
    before = forensic.priority_stack(
        _index(tmp_path / "lake", tmp_path / "j.duckdb"), LOT, as_of=D("2018-06-01")
    )
    assert before["encumbrances"][0]["released"] is False


def test_a_release_that_may_pay_a_mortgage_closes_no_lien(tmp_path: Path) -> None:
    by_condo = {"borrower": "o", "lender": "c"}  # the condominium also lent the owner money
    s = stack(tmp_path, [("m1", "MORTGAGE", "2017-01-05", 9000, by_condo), CHARGES,
                         ("r1", "RELEASE", "2019-01-05", None, by_condo)])  # fmt: skip
    assert next(d for d in s["encumbrances"] if d["instrument_uid"] == "s1")["released"] is False


def test_the_stack_reads_the_signing_date_of_an_uncited_agreement(tmp_path: Path) -> None:
    s = stack(tmp_path, [
        ("m1", "MORTGAGE", "2020-01-05", 5000, LOAN),
        ("a1", "MODIFICATION", "2020-01-05", 55000, {"other": "o", "other2": "l"})])  # fmt: skip
    assert s["mortgage_debts"]["principal_known"] == 55000.0
    assert s["loans_not_held"] == []


def test_the_owners_purchase_settles_who_a_release_pays(tmp_path: Path) -> None:
    docs = [("d1", "DEED", "2017-01-05", None, {"grantee": "o", "grantor": "x"}),
            ("m1", "MORTGAGE", "2017-01-05", 90000, LOAN),
            ("r1", "RELEASE", "2021-01-05", None, {"borrower": "o"})]  # fmt: skip
    assert stack(tmp_path / "a", docs)["encumbrances"][0]["released"] is True
    assert stack(tmp_path / "b", docs[1:])["encumbrances"][0]["released"] is False


def test_papers_about_a_loan_not_held_are_listed(tmp_path: Path) -> None:
    old = ("s1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "x", "assignee": "c"})
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, LOAN)
    changed = ("a1", "MODIFICATION", "2021-01-05", None, {"other": "o", "other2": "x"})
    s = stack(tmp_path / "a", [old, loan, changed])
    assert [x["ref"] for x in s["loans_not_held"]] == [f"{OR}:s1", f"{OR}:a1"]
    # one by the held loan's own lender, or that cites it, is about that loan
    own = ("s1", "ASSIGNMENT", "2022-01-05", None, {"assignor": "l", "assignee": "c"})
    assert stack(tmp_path / "b", [loan, own])["loans_not_held"] == []
    cites = stack(tmp_path / "c", [loan, changed], [("a1", "m1", "modifies")])
    assert cites["loans_not_held"] == []


def test_a_foreclosure_judgment_shows_the_clerks_deed_to_its_creditor(tmp_path: Path) -> None:
    judgment = ("j1", "JUDGMENT_LIEN", "2020-01-05", 90000, {"creditor": "l", "debtor": "o"})
    sale = ("d1", "DEED", "2020-03-05", None, {"grantor": "k", "grantee": "l"})
    later = ("d2", "DEED", "2021-03-05", None, {"grantor": "l", "grantee": "x"})
    (got,) = stack(tmp_path / "a", [judgment, sale, later])["encumbrances"]
    assert [(x["instrument_uid"], x["to_creditor"]) for x in got["court_sales_after"]] == [
        ("d1", True)]  # fmt: skip
    assert got["released"] is False  # a personal balance may be left
    (none,) = stack(tmp_path / "b", [judgment, later])["encumbrances"]
    assert none["court_sales_after"] == []
