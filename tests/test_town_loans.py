"""Loans tied to the one parcel their borrower owns in the town the clerk prints. Offline,
synthetic lake."""

from __future__ import annotations

import dataclasses
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import town_loans
from tests.test_deed_links import REC, _part
from tests.test_mortgage_links import Lake

LIST = "zz.test.parcels"
SPEC = town_loans.TownSpec(LIST, "99001", {"Testville": "10", "Mt. Test": "20"}, (r"\bAGCY\b",))
APPROVED = date(2026, 12, 30)
A1, A2, A3, B1, B2 = "99001-1001", "99001-1002", "99001-1003", "99001-2001", "99001-2002"
V, M = "Testville", "Mt. Test"


class Town(Lake):
    """The mortgage tests' clerk, with towns for legal text and an owner list beside it."""

    owners: tuple[tuple[str, str, str | None], ...] = ()

    def own(self, parcel: str, *names: str, book: str | None = None) -> None:
        self.owners += tuple((parcel, n, book) for n in names)

    def sale(self, uid: str, seller: str | list[str], buyer: str | list[str], lots: str = "",
             **kw: Any) -> None:  # fmt: skip
        self.add(uid, "DEED", {"grantor": seller, "grantee": buyer}, lots, **kw)

    def write(self) -> Path:
        self.lots = [{"evidence": "{}", **x} for x in self.lots]
        super().write()
        _part(self.root, LIST, "owner_snapshot",
              [{"parcel_uid": p, "party_id": f"o{i}", "deed_book": b, "superseded_at": None}
               for i, (p, _, b) in enumerate(self.owners)])  # fmt: skip
        _part(self.root, LIST, "party",
              [{"party_id": f"o{i}", "raw_name": n, "superseded_at": None}
               for i, (_, n, _) in enumerate(self.owners)])  # fmt: skip
        for source in (REC, LIST):  # the list of finished parts that a pull brings
            (self.root / source / "_parts").mkdir(exist_ok=True)
            (self.root / source / "_parts" / "00000.json").write_text('{"counts": {}}')
        return self.root


@pytest.fixture
def lake(tmp_path: Path) -> Town:
    lake = Town(tmp_path / "lake")
    # there is always one owner of somewhere else with a loan, and the newest deed that the owner
    # list ties: the list runs to the end of that month
    lake.deed("d0", "TESTELSE ZOE", B1, on="2025-11-20", legal=M)
    lake.loan("m0", "TESTELSE ZOE", on="2026-01-05", legal=M)
    lake.own(B1, "TESTELSE, ZOE")
    return lake


def _decided(lake: Town) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    town_loans.prepare(con, lake.write(), REC, SPEC)
    town_loans.decide(con)
    return con


def _result(lake: Town, uid: str = "m1") -> tuple[Any, ...]:
    sql = "SELECT result, parcel_uid, how FROM tl_result WHERE uid = ?"
    got = _decided(lake).execute(sql, [uid]).fetchone()
    assert got is not None
    return got


NOT = ("borrower is no known owner there", None, None)
TWO = ("two or more parcels fit", None, None)
UNKNOWN = ("a deed to the borrower has no known parcel", None, None)
SOON = ("borrower bought land there within 30 days", None, None)
SOLD = ("borrower deeded land there away", None, None)
ON_LIST = ("tied", A1, "list")
ADA, CAL, BO = "TESTOWNER ADA", "TESTOWNER CAL", "TESTBUYER BO"


def test_a_refinance_takes_the_parcel_a_deed_and_the_owner_list_give(lake: Town) -> None:
    lake.deed("d1", ["Testowner Ada B", "Testowner Cal"], A1, on="2018-03-01", legal=V)
    lake.own(A1, "TESTOWNER, ADA B & CAL")
    lake.loan("m1", "Testowner Ada B", on="2021-06-01", legal=V)
    con = _decided(lake)
    row = next(r for r in town_loans.rows(con) if r["instrument_uid"] == "m1")
    assert (row["parcel_uid"], row["method"], row["source_record_id"]) == (
        A1, "same_owner_town", "sr-m1")  # fmt: skip
    assert row["evidence"] == {
        "label": "linked by rule", "rule": "town_loan.same_owner_town@1",
        "mortgage": {"instrument_uid": "m1", "number": "4", "book": "10", "page": "4"},
        "town": V, "borrower_named_by": "deed and list", "deed_to_borrower": "d1",
        "owner_list_to": "2025-11-30", "parcels_that_fit": 1,
        "recorded_on": "2021-06-01"}  # fmt: skip
    assert town_loans.counts(con)["tied"] == 2 and sum(town_loans.counts(con).values()) == 2


def test_the_owner_list_alone_and_a_deed_alone(lake: Town) -> None:
    lake.own(A1, "TESTOWNER, ADA & CAL")  # bought before the index begins
    lake.loan("m1", "Cal Testowner", on="2021-06-01", legal=V)
    lake.deed("d2", "TEST HOLDINGS LLC", A2, on="2018-03-01", legal=V)
    lake.own(A2, "SOMEBODY ELSE")
    lake.loan("m2", "Test Holdings, L.L.C.", on="2018-03-01", legal=V)
    assert _result(lake) == ON_LIST
    assert _result(lake, "m2") == ("tied", A2, "deed")


@pytest.mark.parametrize(("loan", "says"), [
    ({"legal": M}, NOT),  # the town the loan prints is not the parcel's
    ({"legal": "Nowhere"}, "no single known town"),
    ({"legal": None}, "no single known town"),
    ({"legal": "Testville,Mt. Test"}, "no single known town"),
    ({"legal": "Testville,Nowhere"}, "no single known town"),
    ({"borrower": "TESTOWNER ADA C"}, NOT),  # another middle initial may be another person
    ({"borrower": "TESTOWNER"}, "no usable borrower name"),
    ({"borrower": "TESTBANK NA"}, "no usable borrower name"),  # the lender's own name
    ({"borrower": "TESTVILLE IND AGCY"}, "no usable borrower name"),  # signs others' loans
    ({"lots": A2}, "has a parcel already"),
    ({"county": "99003"}, None),  # another county's paper is not read
    ({"kind": "RELEASE"}, None),  # nor one that is no loan
])  # fmt: skip
def test_near_misses(lake: Town, loan: dict[str, Any], says: Any) -> None:
    lake.own(A1, "TESTOWNER ADA B", "TESTVILLE IND AGCY")
    lake.loan("m1", **{"borrower": "TESTOWNER ADA B", "on": "2021-06-01", "legal": V, **loan})
    if says is None:
        with pytest.raises(AssertionError):
            _result(lake)
        return
    assert _result(lake) == (says if isinstance(says, tuple) else (says, None, None))


def test_an_owner_in_another_county_of_the_list_is_nobody_here(lake: Town) -> None:
    lake.own("99003-1001", ADA)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == NOT


def test_two_parcels_over_all_the_borrowers_say_nothing(lake: Town) -> None:
    lake.own(A1, ADA)
    lake.own(A2, CAL)
    lake.loan("m1", [ADA, CAL], on="2021-06-01", legal=V)
    lake.loan("m2", CAL, on="2021-06-01", legal=V)
    assert _result(lake) == TWO
    assert _result(lake, "m2") == ("tied", A2, "list")
    lake.own(A3, "TESTOWNER CAL J")  # the same person or another: nobody can say
    assert _result(lake, "m2") == TWO


@pytest.mark.parametrize(("borrower", "other", "says"), [
    ("TESTOWNER ADA M", "TESTOWNER ADA MAY", TWO),  # an initial, and the name it stands for
    ("TESTOWNER ADA MAY", "TESTOWNER, ADA", TWO),
    ("TESTOWNER ADA", "TESTOWNER, ADA MAY", TWO),
    ("TESTOWNER ADA MAY", "TESTOWNER, ADA MAY ROSE", TWO),
    ("O'TESTER ADA", "OTESTER ADA", TWO),
    ("DE LA TESTER ADA", "DELATESTER ADA", TWO),
    ("MC TESTER ADA", "MCTESTER ADA J", TWO),
    ("TESTOWNER ADA MAY", "TESTOWNER ADA JUNE", ON_LIST),  # two people
    ("TESTOWNER ADA", "TESTOWNER MAY", ON_LIST),
    ("LI X", "LI Y", ON_LIST),  # one long word is no name
    ("TEST STREET ASSOCIATES LLC", "TEST ST ASSOC LLC", TWO),
    ("T K O REALTY LLC", "TKO REALTY INC", TWO),
    ("THE TEST GROUP LLC", "TEST GROUP LLC", TWO),
    ("9 TEST AVE LLC", "19 TEST AVE LLC", ON_LIST),
    ("9 TEST AVE LLC", "TEST AVE LLC", ON_LIST),  # a company's name has no parts
])  # fmt: skip
def test_a_name_like_the_borrowers_on_another_parcel(
    lake: Town, borrower: str, other: str, says: Any
) -> None:
    lake.own(A1, borrower)
    lake.own(A2, other)
    lake.loan("m1", borrower, on="2021-06-01", legal=V)
    assert _result(lake) == says


@pytest.mark.parametrize(("owner", "borrower", "says"), [
    ("TEST REALTY LLC", "TEST REALTY INC", NOT),  # two companies
    ("TEST REALTY LLC", "TEST REALTY", ON_LIST),  # one side prints no legal form
    ("TEST REALTY", "TEST REALTY INC", ON_LIST),
    ("TEST REALTY LLC", "Test Realty, L.L.C.", ON_LIST),
    ("REALTY TESTOWNER", "TESTOWNER REALTY LLC", ON_LIST),
    ("TESTREAL ADA", "TESTREAL ADA LLC", NOT),  # a person is not the company named for them
])  # fmt: skip
def test_company_names(lake: Town, owner: str, borrower: str, says: Any) -> None:
    lake.own(A1, owner)
    lake.loan("m1", borrower, on="2021-06-01", legal=V)
    assert _result(lake) == says


@pytest.mark.parametrize(("deed", "says"), [
    ({}, UNKNOWN),
    ({"on": "2021-06-01"}, UNKNOWN),  # the day of the loan
    ({"buyer": "TESTOWNER ADA J"}, UNKNOWN),  # a name like hers
    ({"legal": None}, UNKNOWN),  # it could be in any town
    ({"legal": "Nowhere"}, UNKNOWN),
    ({"legal": "Testville,Mt. Test", "lots": B2}, UNKNOWN),  # known only in the other town
    ({"legal": M}, ON_LIST),  # another town's land
    ({"seller": ADA}, ON_LIST),  # from herself: no purchase
    ({"seller": "TESTOWNER ADA J"}, ON_LIST),
    ({"seller": "TESTOWNER ADA MAY"}, UNKNOWN),  # perhaps from her mother
    ({"on": "2021-06-20"}, UNKNOWN),
    ({"on": "2021-06-20", "lots": A2}, SOON),  # its parcel is known, and is not A1
    ({"on": "2021-06-20", "seller": ADA}, ON_LIST),
    ({"on": "2021-06-20", "legal": M}, ON_LIST),
    ({"on": "2021-07-01", "lots": A2}, SOON),  # 30 days
    ({"on": "2021-07-02"}, UNKNOWN),  # 31 days: she may have bought A1 then
    ({"on": "2021-07-02", "lots": A2}, ON_LIST),
    ({"on": "2021-07-02", "seller": ADA}, ON_LIST),
    ({"on": "2021-07-02", "legal": M}, ON_LIST),
])  # fmt: skip
def test_another_deed_to_the_borrower(lake: Town, deed: dict[str, Any], says: Any) -> None:
    lake.own(A1, ADA)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    d = {"seller": "TESTSELLER ANN", "buyer": ADA, "lots": "", "on": "2019-01-05", "legal": V,
         **deed}  # fmt: skip
    lake.sale("d1", d.pop("seller"), d.pop("buyer"), d.pop("lots"), **d)
    assert _result(lake) == says


@pytest.mark.parametrize(("on", "says"), [("2021-06-20", SOON), ("2021-07-02", "tied")])
def test_a_second_purchase_when_a_deed_dates_the_first(lake: Town, on: str, says: Any) -> None:
    lake.own(A1, ADA)
    lake.deed("d1", ADA, A1, on="2019-01-05", legal=V)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    lake.deed("d2", ADA, on=on, legal=V)  # no parcel is known for it
    assert _result(lake) == (says if says == SOON else ("tied", A1, "deed and list"))


def test_loose_keys() -> None:
    assert town_loans.loose("Smith X", company=False) == ({"SMITH X"}, set())
    whole, part = town_loans.loose("De La O'Test, Ada M.", company=False)
    assert whole == {"ADA DE LA OTEST", "ADA DELAOTEST"} and "ADA OTEST" in part
    assert town_loans.loose("The A B Realty of Test Street", company=True) == (
        {"A B REALTY ST TEST", "ABREALTYTESTST"}, set())  # fmt: skip


def test_the_lender_is_no_borrower_however_its_name_is_written(lake: Town) -> None:
    lake.own(A1, "THE TESTBANK NA", ADA)
    lake.loan("m1", ["THE TESTBANK NA", ADA], on="2021-06-01", legal=V)
    lake.loan("m2", "THE TESTBANK NA", on="2021-06-01", legal=V)
    assert _result(lake) == ON_LIST and _result(lake, "m2")[0] == "no usable borrower name"


@pytest.mark.parametrize(("on", "seller", "says"), [
    ("2020-01-05", ADA, SOLD),  # what she sold may be the parcel of the first deed
    ("2020-01-05", "TESTOWNER ADA MAY", SOLD),
    ("2019-01-05", ADA, SOLD),  # the day she bought it
    ("2017-01-05", ADA, ("tied", A1, "deed")),  # before that
])  # fmt: skip
def test_a_deed_alone_does_not_outlive_a_sale_nobody_can_place(
    lake: Town, on: str, seller: str, says: Any
) -> None:
    lake.deed("d1", ADA, A1, on="2019-01-05", legal=V)
    lake.sale("d2", seller, BO, on=on, legal=V)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == says
    lake.own(A1, ADA)  # the newer list still names her
    assert _result(lake) == ("tied", A1, "deed and list")


@pytest.mark.parametrize(("buyer", "lots"), [(BO, A2), ([ADA, CAL], "")])
def test_a_deed_alone_outlives_a_sale_that_is_not_of_that_land(
    lake: Town, buyer: Any, lots: str
) -> None:
    lake.deed("d1", ADA, A1, on="2019-01-05", legal=V)
    lake.sale("d2", ADA, buyer, lots, on="2020-01-05", legal=V)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == ("tied", A1, "deed")


def test_the_owner_list_runs_to_its_last_month_with_the_buyers_on_it(lake: Town) -> None:
    for month, n, listed in (("2025-08", 20, 20), ("2025-09", 20, 18), ("2025-10", 20, 17),
                             ("2025-12", 1, 1), ("2025-07", 20, 20)):  # fmt: skip
        for i in range(n):  # 17 of 20 is less than nine tenths of the usual 19 of 20
            lot, buyer = f"99001-3{month[-2:]}{i:02}", f"TESTBUYER{i} LEE{month[-2:]}"
            lake.deed(f"x{lot}", buyer, lot, on=f"{month}-05", legal=M)
            lake.own(lot, buyer if i < listed else "TESTSELLER ANN")
    con = _decided(lake)  # and a month of one or two deeds is too few to say
    assert con.execute("SELECT day FROM tl_last").fetchone() == (date(2025, 9, 30),)
    lake.own(A1, ADA)
    lake.sale("d1", ADA, BO, on="2025-10-02", legal=V)
    lake.loan("m1", ADA, on="2026-06-01", legal=V)
    assert _result(lake) == SOLD


def test_a_parcel_the_list_and_its_own_deed_disagree_on_counts_as_one(lake: Town) -> None:
    lake.own(A1, ADA)
    lake.own(A2, ADA)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    lake.sale("d1", ADA, "THE TESTOWNER FAMILY TRUST", A2, on="2020-05-30", legal=V)
    assert _result(lake) == TWO


def test_an_unknown_later_deed_leaves_the_list_open_though_the_parcel_has_a_deed(
    lake: Town,
) -> None:
    lake.own(A1, ADA)
    lake.sale("d1", "TESTSELLER ANN", "TESTOWNER ADAH", A1, on="2019-05-30", legal=V)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == ON_LIST
    lake.deed("d2", ADA, on="2022-05-30", legal=V)
    assert _result(lake) == UNKNOWN


def test_a_later_sale_does_not_clear_land_nobody_can_place(lake: Town) -> None:
    lake.own(A1, ADA)
    lake.deed("d1", ADA, on="2019-01-05", legal=V)
    lake.sale("d2", ADA, BO, on="2020-01-05", legal=V)  # d1's land, or other land
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == UNKNOWN


@pytest.mark.parametrize(("deed", "says"), [
    ({"on": "2020-01-05"}, ON_LIST),  # sold before the loan, and the newer list still has A1
    ({"on": "2021-06-01"}, SOLD),
    ({"on": "2023-01-05"}, SOLD),
    ({"on": "2023-01-05", "seller": "TESTOWNER ADA J"}, SOLD),
    ({"on": "2023-01-05", "legal": None}, SOLD),
    ({"on": "2023-01-05", "legal": M}, ON_LIST),
    ({"on": "2023-01-05", "buyer": [ADA, CAL]}, ON_LIST),  # adds her husband
    ({"on": "2023-01-05", "buyer": "TESTOWNER ADA J"}, ON_LIST),  # to herself, with an initial
    ({"on": "2023-01-05", "buyer": "TESTOWNER ADA MAY"}, SOLD),  # to herself or to a daughter
])  # fmt: skip
def test_land_the_borrower_deeded_away(lake: Town, deed: dict[str, Any], says: Any) -> None:
    lake.own(A1, ADA)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    d = {"seller": ADA, "buyer": BO, "legal": V, **deed}
    lake.sale("d1", d.pop("seller"), d.pop("buyer"), A2, **d)
    assert _result(lake) == says


def test_a_sale_after_the_list_was_made_leaves_a_later_loan_open(lake: Town) -> None:
    lake.own(A1, ADA)
    lake.sale("d1", ADA, BO, on="2026-02-02", legal=V)
    lake.loan("m1", ADA, on="2026-06-01", legal=V)
    assert _result(lake) == SOLD
    lake.lots.append({"instrument_uid": "d1", "parcel_uid": A2, "superseded_at": None,
                      "method": "book_page_xref"})  # fmt: skip
    assert _result(lake) == ON_LIST  # it was other land, sold before the loan


BOTH = ("tied", A1, "deed and list")


@pytest.mark.parametrize(("seller", "buyer", "on", "says"), [
    ("TESTSELLER ANN", ADA, "2024-05-30", NOT),  # she bought it after the loan
    ("TESTSELLER ANN", "TESTOWNER ADAH", "2024-05-30", NOT),  # so did she, spelled otherwise
    (ADA, [ADA, CAL], "2024-05-30", ON_LIST),  # it was hers before
    ("TESTOWNER ADA J", [ADA, CAL], "2024-05-30", ON_LIST),
    (ADA, BO, "2020-05-30", NOT),  # gone before the loan, whatever the list says
    (ADA, BO, "2021-06-01", NOT),
    ("TESTOWNER ADA MAY", BO, "2020-05-30", NOT),
    (ADA, BO, "2024-05-30", SOLD),
    ("TESTOWNER ADA J", "THE TESTOWNER FAMILY TRUST", "2020-05-30", NOT),
    ("TESTSELLER ANN", "TESTOWNER ADAH", "2020-05-30", ON_LIST),
    ("TESTSELLER ANN", ADA, "2020-05-30", BOTH),
    ("TESTSELLER ANN", "TESTOWNER ADAH", "2021-06-01", ON_LIST),  # the day of the loan
    ("TESTSELLER ANN", "TESTOWNER ADA J", "2020-05-30", ON_LIST),  # no deed to her very name
    (ADA, "TESTOWNER ADA J", "2020-05-30", ON_LIST),
])  # fmt: skip
def test_the_parcels_own_deed_overrules_the_list(
    lake: Town, seller: str, buyer: Any, on: str, says: Any
) -> None:
    lake.own(A1, ADA)
    lake.sale("d1", seller, buyer, A1, on=on, legal=V)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    assert _result(lake) == says


def test_a_deed_ties_only_what_it_gives_in_that_town(lake: Town) -> None:
    lake.sale("d1", ADA, BO, A1, on="2018-05-30", legal=V)  # she gave it: no fit
    lake.deed("d2", CAL, f"{A2} {B2}", on="2018-05-30", legal="Testville,Mt. Test")
    lake.deed("d3", "TESTOWNER DOT", A3, on="2018-05-30", legal=M)  # prints another town
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    lake.loan("m2", CAL, on="2021-06-01", legal=V)
    lake.loan("m3", "TESTOWNER DOT", on="2021-06-01", legal=V)
    lake.loan("m4", BO, on="2018-05-29", legal=V)  # the deed came later
    assert [_result(lake, m) for m in ("m1", "m2", "m3")] == [NOT, ("tied", A2, "deed"), NOT]
    assert _result(lake, "m4") == NOT
    lake.sale("d5", "TESTOWNER EVE", "TESTOWNER EVE J", "99001-1009", on="2018-05-30", legal=V)
    lake.loan("m5", "TESTOWNER EVE", on="2021-06-01", legal=V)  # only a name like hers got it
    assert _result(lake, "m5") == NOT


def test_check_hides_the_deed_and_looks_for_the_second_borrower(lake: Town) -> None:
    lake.own(A1, "TESTOWNER, ADA & CAL")
    lake.loan("m1", [ADA, CAL], on="2021-06-01", legal=V)
    lake.own(A2, "TESTOWNER, DOT & EVE")  # the second name differs
    lake.loan("m2", ["TESTOWNER DOT", "TESTOWNER GUS"], on="2021-06-01", legal=V)
    lake.own("99001-1008", "TEST ONE LLC", "TEST TWO LLC")  # companies are not looked at
    lake.loan("m3", ["TEST ONE LLC", "TEST TWO LLC"], on="2021-06-01", legal=V)
    # two loans that the deed recorded with them ties: the list has one buyer on that parcel, the
    # other on another one
    for no, name, lot in (("5", "TESTPAIR IDA", A3), ("6", "TESTPAIR JOE", "99001-1006")):
        lake.deed(f"d{no}", name, lot, on="2022-06-01", legal=V)
        lake.loan(f"m{no}", name, lot, on="2022-06-01", legal=V)
        lake.lots[-1] |= {"method": "same_day_deed",
                          "evidence": f'{{"deed": {{"instrument_uid": "d{no}"}}}}'}  # fmt: skip
    lake.own(A3, "TESTPAIR IDA")
    lake.own("99001-1007", "TESTPAIR JOE")
    con = _decided(lake)
    before = (town_loans.counts(con), town_loans.rows(con))
    assert len(before[1]) == before[0]["tied"] == 4
    for _ in range(2):
        assert town_loans.check(con) == {"hidden deed": {"checked": 2, "right": 1},
                                         "land not found": {"checked": 1, "right": 0},
                                         "second borrower": {"checked": 2, "right": 1}}  # fmt: skip
    town_loans.decide(con)
    assert (town_loans.counts(con), town_loans.rows(con)) == before


def test_run_writes_only_once_the_owner_approves(
    lake: Town, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake.own(A1, ADA)
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    root = lake.write()
    out = root / REC / "instrument_parcel" / town_loans.FILE
    monkeypatch.setattr(town_loans, "load", lambda: {REC: SPEC})
    with pytest.raises(SystemExit, match="not approved"):
        town_loans.main(["run", "--lake", str(root)])
    assert town_loans.main(["check", "--lake", str(root)]) == 0 and not out.exists()
    assert "tied 2;" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not in config"):
        town_loans.run(root, ["zz.other"], save=False)
    # a clerk not approved is left out of a full run, and refused by name
    monkeypatch.setattr(town_loans, "load", lambda: {
        REC: dataclasses.replace(SPEC, approved=APPROVED), "zz.wait": SPEC})  # fmt: skip
    with pytest.raises(SystemExit, match=r"not approved this rule for zz\.wait; nothing written"):
        town_loans.run(root, [REC, "zz.wait"])
    assert not out.exists()
    monkeypatch.setattr(town_loans, "METHOD", "same_day_deed")  # until a migration adds its own
    capsys.readouterr()
    for _ in range(2):  # its own rows are never read back in
        assert town_loans.run(root)[REC]["tied"] == 2
        got = duckdb.execute("SELECT instrument_uid, parcel_uid FROM read_parquet(?) ORDER BY 1",
                             [str(out)]).fetchall()  # fmt: skip
        assert got == [("m0", B1), ("m1", A1)]
    said = capsys.readouterr().out
    assert "zz.wait: left out, the owner has not approved this rule for it\n" in said
    monkeypatch.setattr(town_loans, "load", lambda: {
        REC: SPEC, "zz.on": dataclasses.replace(SPEC, approved=APPROVED)})  # fmt: skip
    with pytest.raises(SystemExit, match="no list of finished parts"):
        town_loans.run(root)  # an approval taken back: the rows are still there, and it says so
    assert f"links of an earlier run are still in {out}" in capsys.readouterr().out
    monkeypatch.setattr(town_loans, "load", lambda: {REC: SPEC})
    with pytest.raises(SystemExit, match="nothing written"):
        town_loans.run(root)
    assert f"links of an earlier run are still in {out}" in capsys.readouterr().out
    monkeypatch.setattr(town_loans, "load", lambda: {
        REC: dataclasses.replace(SPEC, approved=APPROVED)})  # fmt: skip
    (root / LIST / "_parts" / "00000.json").unlink()  # nothing says what a full list is
    with pytest.raises(SystemExit, match=r"zz\.test\.parcels: no list of finished parts"):
        town_loans.run(root)
    assert town_loans.run(root, [REC], save=False)[REC]["tied"] == 2


def test_a_missing_part_or_no_tied_deed_stops_the_run(lake: Town) -> None:
    root = lake.write()
    (root / LIST / "_parts" / "p2.json").write_text('{"counts": {"owner_snapshot": 1}}')
    with pytest.raises(RuntimeError, match="1 finished parts are not in"):
        town_loans.prepare(duckdb.connect(), root, REC, SPEC)
    with pytest.raises(RuntimeError, match=r"zz.none: no owner_snapshot parts"):
        town_loans.prepare(duckdb.connect(), root, REC,
                           town_loans.TownSpec("zz.none", "99001", SPEC.towns))  # fmt: skip
    (root / LIST / "_parts" / "p2.json").unlink()
    (root / REC / "instrument_parcel" / "00000.parquet").unlink()
    with pytest.raises(RuntimeError, match=r"run equity\.deed_links first"):
        town_loans.prepare(duckdb.connect(), root, REC, SPEC)


def test_a_clerk_who_prints_no_town_takes_the_one_parcel_in_the_county(lake: Town) -> None:
    lake.own(A1, ADA)  # one parcel in the county
    lake.loan("m1", ADA, on="2021-06-01", legal=M)
    lake.own(A2, "TESTTWO BEA")  # two, in two towns: which one is not known
    lake.own(B2, "TESTTWO BEA")
    lake.loan("m2", "TESTTWO BEA", on="2021-06-01")
    lake.sale("d3", "TESTSELL SID", "TESTNOLOT CAL", on="2020-01-06")  # a deed tied to no parcel
    lake.own(A3, "TESTNOLOT CAL")
    lake.loan("m3", "TESTNOLOT CAL", on="2021-06-01")
    lake.deed("d4", "TESTAWAY DOT", "99003-1001", on="2020-01-06")  # in another county's list
    lake.loan("m4", "TESTAWAY DOT", on="2021-06-01")
    con = duckdb.connect()
    town_loans.prepare(con, lake.write(), REC, dataclasses.replace(SPEC, towns={}))
    town_loans.decide(con)
    got = dict(con.execute("SELECT uid, result FROM tl_result").fetchall())
    assert got == {"m0": "tied", "m1": "tied", "m2": "two or more parcels fit",
                   "m3": "a deed to the borrower has no known parcel",
                   "m4": "borrower is no known owner there"}  # fmt: skip
    assert {r["evidence"]["town"] for r in town_loans.rows(con)} == {town_loans.COUNTY}
    lake.loan("m5", ADA, on="2021-06-01", legal="Elsewhere")  # it does say something of the land
    with pytest.raises(RuntimeError, match="more than one text for the land"):
        town_loans.prepare(duckdb.connect(), lake.write(), REC,
                           dataclasses.replace(SPEC, towns={}))  # fmt: skip


SPELLED = ("a deed that day names a buyer much like the borrower", None, None)
NEWER = ("the owner list's deed is newer than the loan", None, None)


@pytest.mark.parametrize(("borrower", "buyer", "deed", "says"), [
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {}, SPELLED),  # a letter less
    ("TESTOWNER ADAM", "TESTONWER ADAM J", {}, SPELLED),  # two letters changed places
    ("TESTOWNER ADAM J", "TESTONWER ADAM", {}, SPELLED),
    ("TESTOWNER ADAM", "TESTOWNER EDAM", {"lots": B1}, SPELLED),
    ("TEST HOLDINGS LLC", "TEST HOLDNGS LLC", {}, SPELLED),
    ("TESTOWNER ADAM", "TESTOWNER ADELE", {}, ON_LIST),  # another name
    ("TESTOWNER ADA", "TESTOWNER IDA", {}, ON_LIST),  # so are two short ones
    ("TESTOWNER ADAM", "TESTOWNR EDAM", {}, ON_LIST),
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {"lots": A1}, ON_LIST),  # it is this parcel
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {"on": "2021-05-31"}, ON_LIST),
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {"legal": M}, ON_LIST),  # land in another town
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {"legal": None}, SPELLED),
    ("TESTOWNER ADAM", "TESTOWNR ADAM", {"legal": "Nowhere"}, SPELLED),
    ("TESTOWNER ADAM", "TESTOWNER ADELE", {"last": True}, SPELLED),  # numbered just before
    ("TESTOWNER ADAM", "TESTOTHER ADAM", {"last": True}, SPELLED),
    ("TESTOWNER ADAM", "TESTONER EDAM", {"last": True}, SPELLED),  # both words
    ("TESTOWNER ADAM", "SOMEBODY ADAM", {"last": True}, ON_LIST),  # a first name is no spelling
    ("TESTOWNER ADAM", "TESTOWNER ADELE", {"last": True, "lots": A1}, ON_LIST),
    ("TESTOWNER ADAM", "TESTOWNER ADELE", {"last": True, "seller": "TESTOWNER ADAM"}, SOLD),
    ("TESTOWNER ADAM", ["TESTOWNER ADAM", "TESTOWNER EVE"],  # adds a second name to their own deed
     {"last": True, "seller": "TESTOWNER ADAM"}, ON_LIST),
    ("TESTOWNER ADAM", BO, {"seller": "TESTOWNR ADAM"}, ON_LIST),  # who sells is not who buys
])  # fmt: skip
def test_a_purchase_that_day_under_another_spelling(
    lake: Town, borrower: str, buyer: str | list[str], deed: dict[str, Any], says: Any
) -> None:
    lake.deed("d9", "TESTOWNR ADAM", B2, on="2019-06-01", legal=M)
    kw = {"lots": "", "on": "2021-06-01", "legal": V, "seller": "TESTSELLER ANN", **deed}
    lake.own(A1, borrower)
    if not kw.pop("last", False):
        lake.sale("d1", kw.pop("seller"), buyer, **kw)
        lake.deed("d2", "TESTNOBODY VIC", on="2021-06-01", legal=V)
    else:
        lake.sale("d1", kw.pop("seller"), buyer, **kw)
    lake.loan("m1", borrower, on="2021-06-01", legal=V)
    assert _result(lake) == says


def test_a_parcel_whose_printed_deed_is_newer_than_the_loan(lake: Town) -> None:
    lake.own(A1, ADA, book="010")  # the clerk's book 10 begins 2025-11-20, and no deed is tied
    lake.loan("m1", ADA, on="2021-06-01", legal=V)
    lake.loan("m2", ADA, on="2025-11-20", legal=V)
    lake.own(A2, CAL, book="7")  # a book that nothing here dates
    lake.loan("m3", CAL, on="2021-06-01", legal=V)
    lake.deed("d4", "TESTOWNER DOT", A3, on="2025-11-25", legal=V)  # its own deed is known
    lake.own(A3, "TESTOWNER DOT", book="10")
    lake.loan("m4", "TESTOWNER DOT", on="2025-11-26", legal=V)
    assert _result(lake) == NEWER
    assert _result(lake, "m2") == ON_LIST
    assert _result(lake, "m3") == ("tied", A2, "list")
    assert _result(lake, "m4") == ("tied", A3, "deed and list")
    lake.own("99001-1005", "TESTOWNER EVE", book="10")  # a deed to somebody else before hers
    lake.deed("d5", BO, "99001-1005", on="2018-05-01", legal=V)
    lake.loan("m5", "TESTOWNER EVE", on="2021-06-01", legal=V)
    lake.own("99001-1006", "TESTOWNER GUS", book="10")  # a deed to him, and a newer one printed
    lake.deed("d6", "TESTOWNER GUS", "99001-1006", on="2018-05-01", legal=V)
    lake.loan("m6", "TESTOWNER GUS", on="2021-06-01", legal=V)
    for d in lake.docs:
        d["book"] = "3" if d["instrument_uid"] in ("d5", "d6") else d["book"]
    assert _result(lake, "m5") == NEWER
    assert _result(lake, "m6") == ("tied", "99001-1006", "deed and list")
    for d in lake.docs:  # a clerk who prints no book: nothing dates the list's
        d["book"] = None
    assert _result(lake) == ON_LIST


def test_the_settings(tmp_path: Path) -> None:
    clerks = town_loans.load()
    assert {c.approved for c in clerks.values()} == {None}  # only the owner turns the rule on
    assert len(clerks["ny.westchester.clerk_index"].towns) == 25
    assert not clerks["ny.erie.clerk_index"].towns
    good: dict[str, Any] = {"approved": None, "parcels": LIST, "county": "99001",
                            "towns": {"Testville": "10"}, "agencies": []}  # fmt: skip
    assert town_loans.parse({"clerks": {REC: {**good, "approved": APPROVED}}})[REC].approved
    assert not town_loans.parse({"clerks": {REC: {**good, "towns": "whole county"}}})[REC].towns
    for bad, says in (({**good, "x": 1}, "nothing else"), ({**good, "county": "9"}, "five digits"),
                      ({**good, "towns": {}}, "start of its parcel ids"),
                      ({**good, "towns": "county"}, "or be 'whole county'"),
                      ({**good, "towns": {"A": "10", "B": "10"}}, "of one length"),
                      ({**good, "towns": {"A": "10", "B": "200"}}, "of one length"),
                      ({**good, "approved": "yes"}, "approved must be a day"),
                      ({**good, "approved": date(2999, 1, 1)}, "a day still to come"),
                      ({**good, "agencies": "AGCY"}, "a list of patterns")):  # fmt: skip
        with pytest.raises(ValueError, match=says):
            town_loans.parse({"clerks": {REC: bad}})
    with pytest.raises(ValueError, match="nothing beside it"):
        town_loans.parse({"approved": APPROVED, "clerks": {REC: good}})
    with pytest.raises(ValueError, match="non-empty mapping"):
        town_loans.parse({"clerks": {}})
    twice = "clerks:\n  a.b: {approved: null, towns: whole county, approved: 2026-12-30}\n"
    (tmp_path / town_loans.CONFIG).write_text(twice)
    with pytest.raises(ValueError, match="approved is given twice"):
        town_loans.load(tmp_path)
