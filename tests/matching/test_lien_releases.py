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


def _doubts(s: dict[str, Any]) -> list[tuple[str, list[str]]]:
    return [(d["why"], [r.split(":")[1] for r in d["refs"]]) for d in s["lien_order"]["doubts"]]


OWED = {"creditor": "x", "debtor": "o"}


def test_a_loan_not_held_leaves_the_order_open(tmp_path: Path) -> None:
    old = ("s1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "x", "assignee": "c"})
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, LOAN)
    s = stack(tmp_path / "a", [old, loan])
    assert _doubts(s) == [("loan_not_held", ["s1"])]
    assert [r["lien"] for r in s["lien_order"]["by_recording"]] == [f"{OR}:m1"]
    assert _doubts(stack(tmp_path / "b", [loan])) == []
    assert _doubts(stack(tmp_path / "c", [old])) == []  # no open lien, no order


def test_a_judgment_past_the_lien_term_may_have_lapsed(tmp_path: Path) -> None:
    """New York's confirmed term is 10 years (config/sol.yaml)."""
    judgment = ("j1", "JUDGMENT_LIEN", "2010-01-05", 5000, OWED)
    loan = ("m1", "MORTGAGE", "2012-01-05", 90000, LOAN)
    s = stack(tmp_path / "a", [judgment, loan])
    assert _doubts(s) == [("judgment_lapsed", ["j1"])]
    assert s["lien_order"]["doubts"][0]["lien_until"] == D("2020-01-05")
    con = _index(tmp_path / "a" / "lake", tmp_path / "a2.duckdb")
    for day, want in (("2020-01-05", []), ("2020-01-06", [("judgment_lapsed", ["j1"])])):
        assert _doubts(forensic.priority_stack(con, LOT, as_of=D(day))) == want
    assert _doubts(stack(tmp_path / "b", [judgment])) == []  # the only lien: nothing to order
    paid = stack(tmp_path / "c", [judgment, loan, ("r1", "RELEASE", "2013-01-05", None, {})],
                 [("r1", "j1", "releases")])  # fmt: skip
    assert _doubts(paid) == []


def test_a_renewal_starts_the_lien_term_again(tmp_path: Path) -> None:
    docs: list[Doc] = [("j1", "JUDGMENT_LIEN", "2010-01-05", 5000, OWED),
                       ("m1", "MORTGAGE", "2012-01-05", 90000, LOAN),
                       ("j2", "JUDGMENT_LIEN", "2019-06-05", 5000, OWED)]  # fmt: skip
    stack(tmp_path, docs, [("j2", "j1", "extends")])
    con = _index(tmp_path / "lake", tmp_path / "x.duckdb")
    assert _doubts(forensic.priority_stack(con, LOT, as_of=D("2025-01-05"))) == []


def test_a_state_with_no_confirmed_term_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity import collect

    monkeypatch.setattr(collect, "_config", lambda *_: {"states": {}})
    s = stack(tmp_path, [("j1", "JUDGMENT_LIEN", "2010-01-05", 5000, OWED),
                         ("m1", "MORTGAGE", "2012-01-05", 90000, LOAN)])  # fmt: skip
    assert _doubts(s) == [("term_unknown", ["j1"])]


LATER = {"k2": "THIRDTEST SERVICING COMPANY", "n1": "MERS",
         "n2": "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS"}  # fmt: skip


def _not_held(s: dict[str, Any]) -> list[str]:
    return [x["ref"].split(":")[1] for x in s["loans_not_held"]]


def test_assignments_are_followed_from_holder_to_holder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, LOAN)
    one = ("a1", "ASSIGNMENT", "2021-01-05", None, {"assignor": "l", "assignee": "x"})
    two = ("a2", "ASSIGNMENT", "2021-01-05", None, {"assignor": "x", "assignee": "k2"})
    assert _not_held(stack(tmp_path / "a", [loan, one, two])) == []
    assert _not_held(stack(tmp_path / "b", [loan, one, two], [("a1", "m1", "assigns")])) == []
    assert _not_held(stack(tmp_path / "c", [loan, two])) == ["a2"]  # the first one is missing
    early = ("a2", "ASSIGNMENT", "2020-06-05", None, {"assignor": "x", "assignee": "k2"})
    assert _not_held(stack(tmp_path / "d", [loan, one, early])) == ["a2"]


def test_mers_is_one_name_and_an_agreement_by_the_loans_lender_is_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, {"borrower": "o", "lender": "n1"})
    to = ("a1", "ASSIGNMENT", "2021-01-05", None, {"assignor": "n2", "assignee": "x"})
    changed = ("a2", "MODIFICATION", "2022-01-05", None, {"other": "x"})
    assert _not_held(stack(tmp_path / "a", [loan, to, changed])) == []
    assert _not_held(stack(tmp_path / "b", [loan, changed])) == ["a2"]


def test_a_loan_not_held_that_was_paid_since_is_not_listed(tmp_path: Path) -> None:
    old = ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "c", "assignee": "x"})
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, LOAN)

    def paid(by: str, on: str) -> Doc:
        return ("r1", "RELEASE", on, None, {"borrower": "o", "lender": by})

    assert _not_held(stack(tmp_path / "a", [old, loan, paid("x", "2020-02-05")])) == []
    assert _not_held(stack(tmp_path / "b", [old, loan, paid("x", "2017-02-05")])) == ["a1"]
    assert _not_held(stack(tmp_path / "c", [old, loan, paid("l", "2020-02-05")])) == ["a1"]
    cited = stack(tmp_path / "d", [old, loan, paid("x", "2021-02-05")], [("r1", "m1", "releases")])
    assert _not_held(cited) == ["a1"]


def test_a_payoff_that_may_be_a_held_loans_settles_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    old = ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "c", "assignee": "x"})
    theirs = ("m2", "MORTGAGE", "2019-01-05", 9000, {"borrower": "o", "lender": "x"})
    now = ("m3", "MORTGAGE", "2021-01-05", 90000, LOAN)
    paid = ("r1", "RELEASE", "2021-02-05", None, {"borrower": "o", "lender": "x"})
    assert _not_held(stack(tmp_path / "a", [old, theirs, now, paid])) == ["a1"]
    # one payoff, two missing loans
    other = ("a2", "ASSIGNMENT", "2018-03-05", None, {"assignor": "k2", "assignee": "x"})
    assert _not_held(stack(tmp_path / "b", [old, other, now, paid])) == ["a1", "a2"]
    again = ("r2", "RELEASE", "2021-03-05", None, {"borrower": "o", "lender": "x"})
    assert _not_held(stack(tmp_path / "c", [old, other, now, paid, again])) == []
    # two assignments of one missing loan, and one payoff
    on = ("a2", "ASSIGNMENT", "2018-03-05", None, {"assignor": "x", "assignee": "k2"})
    by_last = ("r1", "RELEASE", "2021-02-05", None, {"borrower": "o", "lender": "k2"})
    assert _not_held(stack(tmp_path / "d", [old, on, now, by_last])) == []
    # MERS pays for many lenders
    to_mers = ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "c", "assignee": "n1"})
    mers = ("r1", "RELEASE", "2021-02-05", None, {"borrower": "o", "lender": "n2"})
    assert _not_held(stack(tmp_path / "e", [to_mers, now, mers])) == ["a1"]


def test_a_loan_already_paid_explains_no_later_paper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    docs: list[Doc] = [
        ("m1", "MORTGAGE", "2017-01-05", 90000, LOAN),
        ("r1", "RELEASE", "2018-01-05", None, LOAN),
        ("a1", "ASSIGNMENT", "2019-01-05", None, {"assignor": "l", "assignee": "x"}),
    ]
    assert _not_held(stack(tmp_path / "a", docs, [("r1", "m1", "releases")])) == ["a1"]
    # a cited assignment to MERS under one spelling, the next one from MERS under another
    chain: list[Doc] = [
        docs[0], ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "l", "assignee": "n2"}),
        ("a2", "ASSIGNMENT", "2019-01-05", None, {"assignor": "n1", "assignee": "x"})]  # fmt: skip
    assert _not_held(stack(tmp_path / "b", chain, [("a1", "m1", "assigns")])) == []


def test_renewals_of_renewals_and_missing_dates(tmp_path: Path) -> None:
    loan = ("m1", "MORTGAGE", "2012-01-05", 90000, LOAN)
    days = {"j1": "2000-01-05", "j2": "2009-06-05", "j3": "2019-06-05"}
    docs: list[Doc] = [(u, "JUDGMENT_LIEN", on, 5000, OWED) for u, on in days.items()]
    refs = [("j2", "j1", "extends"), ("j3", "j2", "extends")]
    stack(tmp_path / "a", [*docs, loan], refs)
    con = _index(tmp_path / "a" / "lake", tmp_path / "x.duckdb")
    got = _doubts(forensic.priority_stack(con, LOT, as_of=D("2025-01-05")))
    assert not [x for x in got if "j1" in x[1]]
    undated: Any = ("j1", "JUDGMENT_LIEN", None, 5000, OWED)
    assert _doubts(stack(tmp_path / "b", [undated, loan])) == [("date_unknown", ["j1"])]


def test_financing_statements_are_listed_and_change_no_figure(tmp_path: Path) -> None:
    loan = ("m1", "MORTGAGE", "2020-01-05", 90000, LOAN)
    filing = ("f1", "FIXTURE_FILING", "2015-01-05", None, {"debtor": "o", "creditor": "x"})
    more = ("e1", "EXTENSION", "2019-12-05", None, {"debtor": "o", "creditor": "x"})
    s = stack(tmp_path / "a", [filing, more, loan], [("e1", "f1", "extends")])
    (f,) = s["fixture_filings"]
    assert (f["ref"], f["status"], f["last_recorded"]) == (f"{OR}:f1", "open", D("2019-12-05"))
    assert (f["debtor"], f["secured_party"]) == ([NAMES["o"]], [NAMES["x"]])
    bare = stack(tmp_path / "b", [loan])
    assert bare["fixture_filings"] == []
    assert s["positions"][0]["rank"] == bare["positions"][0]["rank"] == 1
    assert s["mortgage_debts"]["principal_known"] == 90000.0


@pytest.mark.parametrize(
    ("who", "on", "refs", "want"),
    [
        ({"debtor": "o", "creditor": "x"}, "2016-01-05", [("t1", "f1", "releases")], "ended"),
        ({"other": "o", "other2": "x"}, "2016-01-05", [], "may_have_ended"),
        ({"other": "o", "other2": "l"}, "2016-01-05", [], "open"),  # another secured party
        ({"other": "o", "other2": "x"}, "2014-01-05", [], "open"),  # before the filing
        ({"borrower": "o", "lender": "x"}, "2016-01-05", [], "open"),  # a mortgage's payoff
    ],
)
def test_how_a_financing_statement_ends(
    tmp_path: Path, who: dict[str, str], on: str, refs: list[tuple[str, str, str]], want: str
) -> None:
    filing = ("f1", "FIXTURE_FILING", "2015-01-05", None, {"debtor": "o", "creditor": "x"})
    (f,) = stack(tmp_path, [filing, ("t1", "RELEASE", on, None, who)], refs)["fixture_filings"]
    assert f["status"] == want
    con = _index(tmp_path / "lake", tmp_path / "x.duckdb")
    (then,) = forensic.priority_stack(con, LOT, as_of=D("2015-06-01"))["fixture_filings"]
    assert then["status"] == "open"


def test_a_payoff_of_another_kind_of_lien_or_for_two_lenders_settles_no_loan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    old = ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "c", "assignee": "x"})
    now = ("m3", "MORTGAGE", "2021-01-05", 90000, LOAN)
    paid = ("r1", "RELEASE", "2021-02-05", None, {"borrower": "o", "lender": "x"})
    undated: Any = ("m2", "MORTGAGE", None, 9000, {"borrower": "o", "lender": "x"})
    for n, theirs in enumerate([
        ("j1", "JUDGMENT_LIEN", "2019-01-05", 5000, OWED),
        ("f1", "FIXTURE_FILING", "2019-01-05", None, OWED),
        ("c1", "LAND_CONTRACT", "2019-01-05", 5000, {"grantor": "x", "grantee": "o"}), undated,
    ]):  # fmt: skip
        assert _not_held(stack(tmp_path / str(n), [old, theirs, now, paid])) == ["a1"], theirs
    other = ("a2", "ASSIGNMENT", "2018-03-05", None, {"assignor": "l", "assignee": "k2"})
    both = ("r1", "RELEASE", "2021-02-05", None, {"lender": "x", "lender2": "k2"})
    assert _not_held(stack(tmp_path / "two", [old, other, now, both])) == ["a1", "a2"]


def test_a_holder_who_passed_its_loan_on_explains_no_later_paper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.matching.test_lien_releases.NAMES", NAMES | LATER)
    loan = ("m1", "MORTGAGE", "2017-01-05", 90000, LOAN)
    out = ("a1", "ASSIGNMENT", "2018-01-05", None, {"assignor": "l", "assignee": "x"})
    cited = [("a1", "m1", "assigns")]
    more = ("a2", "ASSIGNMENT", "2019-01-05", None, {"assignor": "l", "assignee": "k2"})
    assert _not_held(stack(tmp_path / "a", [loan, out, more], cited)) == ["a2"]
    again = ("a2", "ASSIGNMENT", "2019-01-05", None, {"assignor": "l", "assignee": "x"})
    assert _not_held(stack(tmp_path / "b", [loan, out, again], cited)) == []  # a correction
    # the mortgage was paid, on a day the index does not give
    undated: Any = ("r1", "RELEASE", None, None, LOAN)
    assert _not_held(stack(tmp_path / "c", [loan, undated, more],
                           [("r1", "m1", "releases")])) == ["a2"]  # fmt: skip


def test_a_renewal_filed_as_an_extension_is_followed(tmp_path: Path) -> None:
    docs: list[Doc] = [("j1", "JUDGMENT_LIEN", "2000-01-05", 5000, OWED),
                       ("e1", "EXTENSION", "2009-06-05", None, OWED),
                       ("e2", "EXTENSION", "2019-06-05", None, OWED),
                       ("m1", "MORTGAGE", "2012-01-05", 90000, LOAN)]  # fmt: skip
    stack(tmp_path, docs, [("e1", "j1", "extends"), ("e2", "e1", "extends")])
    con = _index(tmp_path / "lake", tmp_path / "x.duckdb")
    got = {y: _doubts(forensic.priority_stack(con, LOT, as_of=D(f"{y}-01-05")))
           for y in (2019, 2020, 2025)}  # fmt: skip
    assert not [x for x in got[2025] + got[2020] if x[0] == "judgment_lapsed"]


def test_a_financing_statement_and_its_continuations_are_one_filing(tmp_path: Path) -> None:
    f1 = ("f1", "FIXTURE_FILING", "2010-01-05", None, {"debtor": "o", "creditor": "x"})
    e1 = ("e1", "FIXTURE_FILING", "2014-12-05", None, {"debtor": "o", "creditor": "x"})
    e2 = ("e2", "EXTENSION", "2019-12-05", None, {"debtor": "o", "creditor": "x"})
    refs = [("e1", "f1", "extends"), ("e2", "e1", "extends")]
    (f,) = stack(tmp_path / "a", [f1, e1, e2], refs)["fixture_filings"]
    assert (f["ref"], f["status"], f["last_recorded"]) == (f"{OR}:f1", "open", D("2019-12-05"))
    end = ("t1", "RELEASE", "2020-01-05", None, {"other": "x"})
    (f,) = stack(tmp_path / "b", [f1, e1, e2, end],
                 [*refs, ("t1", "e2", "releases")])["fixture_filings"]  # fmt: skip
    assert (f["status"], f["ended_by"]) == ("ended", [f"{OR}:t1"])
    undated: Any = ("t1", "RELEASE", None, None, {"other": "x"})
    (f,) = stack(tmp_path / "c", [f1, undated])["fixture_filings"]
    assert f["status"] == "may_have_ended"
    by_lender = ("f1", "FIXTURE_FILING", "2010-01-05", None, {"debtor": "o", "lender": "x"})
    (f,) = stack(tmp_path / "d", [by_lender, end])["fixture_filings"]
    assert (f["status"], f["secured_party"]) == ("may_have_ended", [NAMES["x"]])
