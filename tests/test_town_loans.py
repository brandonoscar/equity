"""Loans tied to the one parcel their borrower owns in the town the clerk prints. Offline,
synthetic lake."""

from __future__ import annotations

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
APPROVED = date(2027, 1, 4)
A1, A2, A3, B1, B2 = "99001-1001", "99001-1002", "99001-1003", "99001-2001", "99001-2002"
V, M = "Testville", "Mt. Test"


class Town(Lake):
    """The mortgage tests' clerk, with towns for legal text and an owner list beside it."""

    owners: tuple[tuple[str, str], ...] = ()

    def own(self, parcel: str, *names: str) -> None:
        self.owners += tuple((parcel, n) for n in names)

    def sale(self, uid: str, seller: str | list[str], buyer: str | list[str], lots: str = "",
             **kw: Any) -> None:  # fmt: skip
        self.add(uid, "DEED", {"grantor": seller, "grantee": buyer}, lots, **kw)

    def write(self) -> Path:
        self.lots = [{"evidence": "{}", **x} for x in self.lots]
        super().write()
        _part(self.root, LIST, "owner_snapshot",
              [{"parcel_uid": p, "party_id": f"o{i}", "superseded_at": None}
               for i, (p, _) in enumerate(self.owners)])  # fmt: skip
        _part(self.root, LIST, "party",
              [{"party_id": f"o{i}", "raw_name": n, "superseded_at": None}
               for i, (_, n) in enumerate(self.owners)])  # fmt: skip
        for source in (REC, LIST):  # the list of finished parts that a pull brings
            (self.root / source / "_parts").mkdir(exist_ok=True)
            (self.root / source / "_parts" / "00000.json").write_text('{"counts": {}}')
        return self.root


@pytest.fixture
def lake(tmp_path: Path) -> Town:
    lake = Town(tmp_path / "lake")
    # there is always one owner of somewhere else with a loan, and the newest deed that the owner
    # list ties: the list runs to 2025-11-20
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


NOT = ("borrower is no known owner in that town", None, None)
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
        "owner_list_to": "2025-11-20", "parcels_that_fit": 1,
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


def test_one_late_deed_does_not_move_the_day_the_list_runs_to(lake: Town) -> None:
    for i in range(120):
        lake.deed(f"x{i}", "TESTBUYER LEE", f"99001-{3000 + i}", on="2025-12-01", legal=M)
    lake.deed("x", "TESTBUYER LEE", "99001-3900", on="2026-12-01", legal=M)
    lake.own(A1, ADA)
    lake.sale("d1", ADA, BO, on="2026-02-02", legal=V)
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
    monkeypatch.setattr(town_loans, "load", lambda: (None, {REC: SPEC}))
    with pytest.raises(SystemExit, match="not approved"):
        town_loans.main(["run", "--lake", str(root)])
    assert town_loans.main(["check", "--lake", str(root)]) == 0 and not out.exists()
    assert "tied 2;" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not in config"):
        town_loans.run(root, ["zz.other"], save=False)
    monkeypatch.setattr(town_loans, "load", lambda: (APPROVED, {REC: SPEC}))
    monkeypatch.setattr(town_loans, "METHOD", "same_day_deed")  # until a migration adds its own
    for _ in range(2):  # its own rows are never read back in
        assert town_loans.run(root)[REC]["tied"] == 2
        got = duckdb.execute("SELECT instrument_uid, parcel_uid FROM read_parquet(?) ORDER BY 1",
                             [str(out)]).fetchall()  # fmt: skip
        assert got == [("m0", B1), ("m1", A1)]
    (root / LIST / "_parts" / "00000.json").unlink()  # nothing says what a full list is
    with pytest.raises(SystemExit, match=r"zz\.test\.parcels: no list of finished parts"):
        town_loans.run(root)
    assert town_loans.run(root, save=False)[REC]["tied"] == 2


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


def test_the_settings() -> None:
    approved, clerks = town_loans.load()
    assert approved is None  # only the owner turns the rule on
    assert len(clerks["ny.westchester.clerk_index"].towns) == 25
    good = {"parcels": LIST, "county": "99001", "towns": {"Testville": "10"},
            "agencies": []}  # fmt: skip
    assert town_loans.parse({"approved": APPROVED, "clerks": {REC: good}})[0] == APPROVED
    for bad, says in (({**good, "x": 1}, "nothing else"), ({**good, "county": "9"}, "five digits"),
                      ({**good, "towns": {}}, "start of its parcel ids"),
                      ({**good, "towns": {"A": "10", "B": "10"}}, "of one length"),
                      ({**good, "towns": {"A": "10", "B": "200"}}, "of one length"),
                      ({**good, "agencies": "AGCY"}, "a list of patterns")):  # fmt: skip
        with pytest.raises(ValueError, match=says):
            town_loans.parse({"clerks": {REC: bad}})
    with pytest.raises(ValueError, match="approved"):
        town_loans.parse({"approved": "yes", "clerks": {REC: good}})
    with pytest.raises(ValueError, match="non-empty mapping"):
        town_loans.parse({"clerks": {}})
