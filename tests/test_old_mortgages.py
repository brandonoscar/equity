"""Old mortgages with no payoff, extension or transfer on record. Offline, synthetic lake."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import old_mortgages as om

LOTS, NO_LOTS = "zz.testlots.recorder_index", "zz.testbooks.recorder_index"
OWNERS = "zz.testlots.parcels"
MORTGAGES = "zz.testsecurity.recorder_index"  # a state where no loan is a deed of trust
CFG = om.load()
CFG = replace(CFG, sources={
    LOTS: om.Source("WA", True, OWNERS), NO_LOTS: om.Source("WV", False),
    MORTGAGES: om.Source("GA", False, years=7, trust_deeds=False, lot_text=r"\bLT [0-9]+[A-Z]?\b"),
})  # fmt: skip
BANK = "TESTBANK OF COMMERCE"
DATES = ("recorded_on", "executed_on", "maturity_date", "observed_on")


def _part(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "0.json"
    src.write_text("\n".join(json.dumps(r, default=str) for r in rows))
    types = {k: "DATE" if k in DATES else "TIMESTAMPTZ" if k.endswith("_at") else "VARCHAR"
             for k in rows[0]}  # fmt: skip
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json('{src.as_posix()}', columns={types})) "
        f"TO '{(folder / '00000.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()


class Index:
    """One clerk's papers, with enough dull ones that payoffs are steady from 1996 to 2026."""

    def __init__(self, root: Path, source: str = LOTS) -> None:
        self.root, self.source = root, source
        self.t: dict[str, list[dict[str, Any]]] = {
            k: [] for k in ("instrument", "instrument_party", "party", "instrument_parcel",
                            "instrument_ref")}  # fmt: skip
        for y in range(1996, 2027):
            for n in range(4):
                who = f"TESTFILLER{chr(65 + n)}{y} ANN"
                self.loan(f"f{y}{n}", who, f"filler-{y}{n}", on=f"{y}-0{n + 1}-05")
                self.add(f"g{y}{n}", "RELEASE", {"other": [who, BANK]}, f"filler-{y}{n}",
                         on=f"{y}-0{n + 1}-15")  # fmt: skip

    def add(self, uid: str, kind: str, people: dict[str, str | list[str]], lots: str = "",
            on: str = "2015-06-01", raw: str | None = None, about: str | None = None,
            book: str | None = None, page: str | None = None, num: str | None = None,
            signed: str | None = None, due: str | None = None) -> None:  # fmt: skip
        when = date.fromisoformat(on)
        self.t["instrument"].append({
            "instrument_uid": uid, "recorded_on": when,
            "executed_on": date.fromisoformat(signed) if signed else None, "doc_type": kind,
            "doc_type_raw": raw or kind.replace("_", " "), "legal_desc_raw": about,
            "instrument_number": num, "book": book, "page": page, "principal_amount": None,
            "maturity_date": date.fromisoformat(due) if due else None, "retrieved_at": when,
            "superseded_at": None})  # fmt: skip
        for role, names in people.items():
            for name in [names] if isinstance(names, str) else names:
                pid = f"p{len(self.t['party'])}"
                self.t["instrument_party"].append(
                    {"instrument_uid": uid, "party_id": pid, "role": role, "superseded_at": None}
                )
                self.t["party"].append(
                    {
                        "party_id": pid,
                        "raw_name": name,
                        "superseded_at": None,
                        "party_kind": "org"
                        if any(w in name for w in ("BANK", "LLC"))
                        else "person",
                    }
                )
        for lot in lots.split():
            self.t["instrument_parcel"].append({"instrument_uid": uid, "parcel_uid": lot,
                                                "superseded_at": None})  # fmt: skip

    def loan(self, uid: str, borrower: str | list[str], lots: str = "", on: str = "2005-06-01",
             lender: str | list[str] = BANK, **kw: Any) -> None:  # fmt: skip
        kind = "MORTGAGE" if self.source == MORTGAGES else "DEED_OF_TRUST"
        self.add(uid, kind, {"borrower": borrower, "lender": lender}, lots, on, **kw)

    def cite(self, uid: str, cited: str) -> None:
        self.t["instrument_ref"].append({"from_uid": uid, "to_uid": cited, "superseded_at": None})

    def owner(self, lot: str, name: str) -> None:
        part = {"parcel_uid": lot, "party_id": "o1", "observed_on": date(2026, 1, 1),
                "superseded_at": None}  # fmt: skip
        who = {"party_id": "o1", "raw_name": name, "party_kind": "person", "superseded_at": None}
        _part(self.root, OWNERS, "owner_snapshot", [part])
        _part(self.root, OWNERS, "party", [who])

    def write(self) -> Path:
        for table, rows in self.t.items():
            if rows:
                _part(self.root, self.source, table, rows)
        return self.root

    def search(self, **kw: Any) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        rows, counts = om.search(duckdb.connect(), self.write(), self.source, CFG, **kw)
        return {r["mortgage"]: r for r in rows}, counts

    def said(self, uid: str = "m") -> tuple[str, str | None]:
        row = self.search()[0][uid]
        return row["status"], row["why"]


@pytest.fixture
def index(tmp_path: Path) -> Index:
    return Index(tmp_path / "lake")


@pytest.fixture
def books(tmp_path: Path) -> Index:
    """A clerk whose index ties nothing to a parcel."""
    return Index(tmp_path / "lake", NO_LOTS)


@pytest.fixture
def security(tmp_path: Path) -> Index:
    """A clerk in a state where no loan is a deed of trust; descriptions print the lot."""
    return Index(tmp_path / "lake", MORTGAGES)


def test_an_old_loan_with_nothing_after_it_is_listed(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.add("d", "DEED", {"grantor": "TESTOWNER ADA B", "grantee": "TESTOWNER CAL"}, "A",
              on="2010-02-03")  # fmt: skip
    index.loan("m2", "TESTOWNER CAL", "A", on="2010-02-03")
    index.loan("young", "TESTOWNER EVE", "B", on="2020-01-01")
    index.owner("A", "TESTOWNER CAL")
    rows, counts = index.search()
    assert (rows["m"]["status"], rows["m"]["why"]) == ("nothing_on_record", None)
    assert rows["m"]["borrower_deeded_on"] == date(2010, 2, 3)
    assert rows["m"]["later_mortgages_on_lot"] == 1 and rows["m"]["lots"] == "A"
    assert rows["m"]["years_old"] == 20 and "young" not in rows
    assert counts["nothing_on_record"] == 2 and counts["payoffs_steady_from"] == 1996
    assert counts["listed_borrower_sold_since"] == 1
    assert counts["listed_owner_now_shares_name"] == 2  # the surname alone is enough here
    assert counts["maybe_paid"] == counts["old_mortgages"] - 2


ADA = "TESTOWNER ADA B"


def _sale(index: Index, about: str, raw: str = "TRUSTEES REPORT OF SALE", who: str = ADA,
          on: str = "2009-04-06", lots: str = "") -> None:  # fmt: skip
    kind = "NOTICE_OF_SALE" if "NOTICE" in raw else "TRUSTEE_REPORT"
    index.add("sale", kind, {"other": [who, "TESTLAW PLLC TRUSTEE"]}, lots, on=on, raw=raw,
              about=about, book="17", page="165")  # fmt: skip


@pytest.mark.parametrize(
    ("loan", "sale"),
    [
        ("LOT 16 TEST HILL", "LT 16, SEC ONE, TRUST BK 1502/101 District TEST"),
        ("LT 28 PHASE I", "UNIT 28, PH I, TRUST BK 1502/101"),
        ("LTS 9 & 10 SEC 2", "LTS 8, 9 AND 10, TRUST BK 1502/101"),
        ("PCL CT 5.65 ACS TEST DISTRICT", "TRUST BK 1502/101"),  # described as the first loan is
        ("LOT 7 COUNTYGREEN", "TH LT 7 COUNTY GREEN SUBD, TRUST BK 1502/101"),
        ("LOT 7-C BLK 4 TEST HILL", "LT 7C, BLK 4, TRUST BK 1502/101"),
    ],
)
def test_a_sale_under_the_borrowers_earlier_loan_ends_the_later_one(
    books: Index, loan: str, sale: str
) -> None:
    books.loan("first", ADA, on="2005-06-01", about=loan, book="1502", page="101")
    books.loan("m", ADA, on="2005-06-01", about=loan, book="1502", page="123", lender="TEST BANK 2")
    books.loan("before", ADA, on="2005-06-01", about=loan, book="1502", page="99",
               lender="TEST BANK 3")  # fmt: skip
    _sale(books, sale)
    rows, _ = books.search()
    assert (rows["m"]["status"], rows["m"]["why"]) == ("foreclosure", "earlier_loan")
    assert rows["m"]["foreclosure_ref"] == "sale"
    assert (rows["first"]["status"], rows["first"]["why"]) == ("foreclosure", "cited")
    assert rows["before"]["status"] == "nothing_on_record"  # an earlier loan outlives the sale


@pytest.mark.parametrize(
    ("first", "later", "why"),
    [
        ("PT LOT 9 BLOCK 109 CITY 90000.00", "PT LOTS 8 & 9 BLOCK 88 CITY 100000.00", None),
        ("LOT 6 TESTWOOD SUBDIVISION 50000.00", "LOT 6 MOCKINGBIRD PLACE 84000.00", None),
        ("LOT 6-B TESTWOOD 50000.00", "LOT 6 TESTWOOD 84000.00", None),
        ("16,800 SQ FT TEST CREEK 42900.00", "16800 SQ FT TEST CREEK 20000.00", "earlier_loan"),
        ("TESTWOOD TOWNHOUSES 46000.00", "TESTWOOD TOWNHOUSES 9000.00", "earlier_loan"),
        ("LT D-40 SEC D TESTWOOD", "LOT D40 TESTWOOD", "earlier_loan"),  # a lettered lot
        ("LT D-40 SEC D TESTWOOD", "LT D-41 SEC D TESTWOOD", None),
        ("LOT E TESTWOOD", "LOT F TESTWOOD", None),
        ("LOT NO. 7 TESTWOOD", "LOT 7 TEST HILL TESTWOOD", "earlier_loan"),
        ("LT CT 40.98 ACS TESTWOOD", "LT 3 TESTWOOD", None),  # an area is no lot's name
    ],
)
def test_the_two_loans_are_on_one_piece_of_land(
    books: Index, first: str, later: str, why: str | None
) -> None:
    books.loan("first", ADA, on="2004-06-01", about=first, book="1402", page="101")
    books.loan("m", ADA, about=later, book="1502", page="123", lender="TEST BANK 2")
    _sale(books, "TRUST DEED BOOK 1402 PAGE 101")
    rows, _ = books.search()
    assert rows["m"]["why"] == why


UNTOLD = "land of the borrower was sold under an earlier loan, and the papers do not print which"


@pytest.mark.parametrize(
    ("first", "later", "who", "status"),
    [
        ("PARCEL 46000.00", "PARCEL 9000.00", ADA, "cant_tell"),  # neither says where it is
        (None, None, ADA, "cant_tell"),
        (None, None, "TESTOWNER ADA", "cant_tell"),
        (None, None, "TESTOWNER ADA C", "nothing_on_record"),  # another middle initial
        (None, None, "TESTOWNER BEN ADA", "nothing_on_record"),  # two words alike, another person
        ("PCL TESTNORTH DISTRICT", "PCL TESTSOUTH DISTRICT", ADA, "nothing_on_record"),
    ],
)
def test_a_sale_of_land_that_no_paper_describes_is_a_doubt(
    books: Index, first: str | None, later: str | None, who: str, status: str
) -> None:
    books.loan("first", who, on="2004-06-01", about=first, book="1402", page="101")
    books.loan("m", ADA, about=later, book="1502", page="123", lender="TEST BANK 2")
    _sale(books, "TRUST DEED BOOK 1402 PAGE 101", who=who)
    assert books.said() == (status, UNTOLD if status == "cant_tell" else None)


@pytest.mark.parametrize("ranked_behind", [True, False])
def test_a_lender_that_let_the_later_loan_go_first_loses_to_its_sale(
    books: Index, ranked_behind: bool
) -> None:
    books.loan("m", ADA, on="2004-11-04", about="LOT 85 BLOCK 253", book="1972", page="613")
    books.loan("new", ADA, on="2004-12-16", about="LOT 85 BLOCK 253", book="1980", page="231",
               lender="TEST BANK 2")  # fmt: skip
    if ranked_behind:
        books.add("s", "SUBORDINATION", {"other": ADA}, on="2004-12-21",
                  about="TRUST DEED BOOK 1972 PAGE 613")  # fmt: skip
    _sale(books, "TRUST DEED BOOK 1980 PAGE 231")
    status = ("foreclosure", "earlier_loan") if ranked_behind else ("nothing_on_record", None)
    assert books.said() == status


@pytest.mark.parametrize(
    ("borrower", "other"),
    [
        ("TESTOWNER ADA BY ATTORNEY IN FACT", "TESTOTHER MAE ATTORNEY IN FACT"),
        ("TEST HILL LLC BY MANAGING MEMBER", "TESTOTHER LLC BY MANAGING MEMBER"),
        ("TESTOWNER ADA AKA DECEASED", "TESTOTHER MAE AKA DECEASED"),
    ],
)
def test_a_title_is_no_part_of_a_name(books: Index, borrower: str, other: str) -> None:
    books.loan("m", borrower)
    books.add("r", "RELEASE", {"debtor": other, "creditor": "TEST BANK 9"}, on="2012-03-01")
    assert books.said() == ("nothing_on_record", None)


def test_the_earlier_loan_may_be_older_than_the_index(books: Index) -> None:
    books.loan("m", ADA, about="LOT 16 TEST HILL", book="1502", page="381")
    _sale(books, "LT 16, TRUST BK 1311/101")
    assert books.said() == ("foreclosure", "earlier_loan")


@pytest.mark.parametrize(
    ("about", "raw", "who", "on"),
    [
        ("LT 17, TRUST BK 1311/101", "TRUSTEES REPORT OF SALE", ADA, "2009-04-06"),  # other land
        ("LT 16, TRUST BK 1601/101", "TRUSTEES REPORT OF SALE", ADA, "2009-04-06"),  # a later loan
        ("LT 16, TRUST BK 1311/101", "NOTICE OF TRUSTEES SALE", ADA, "2009-04-06"),  # not yet sold
        ("LT 16, TRUST BK 1311/101", "TRUSTEES REPORT OF SALE", "TESTOTHER MAE", "2009-04-06"),
        ("LT 16, TRUST BK 1311/101", "TRUSTEES REPORT OF SALE", ADA, "2005-05-01"),  # before it
    ],
)
def test_what_is_no_sale_under_an_earlier_loan(
    books: Index, about: str, raw: str, who: str, on: str
) -> None:
    books.loan("m", ADA, about="LOT 16 TEST HILL", book="1502", page="381")
    _sale(books, about, raw, who, on)
    assert books.said() == ("nothing_on_record", None)


def test_a_sale_under_an_earlier_loan_is_tied_by_the_lot_the_index_gives(index: Index) -> None:
    index.loan("first", ADA, "A", on="2004-06-01", about="LT 1")
    index.loan("m", ADA, "A", about="LT 1")
    index.loan("elsewhere", ADA, "B", about="LT 1")
    _sale(index, "LT 1", lots="A")
    index.cite("sale", "first")
    rows, _ = index.search()
    assert (rows["m"]["status"], rows["m"]["why"]) == ("foreclosure", "earlier_loan")
    assert rows["elsewhere"]["status"] == "nothing_on_record"


def test_whether_the_borrower_sold_is_not_said_without_lots(books: Index) -> None:
    books.loan("m", ADA)
    books.add("d", "DEED", {"grantor": ADA, "grantee": "TESTOWNER CAL"}, on="2010-02-03")
    assert books.search()[1]["listed_borrower_sold_since"] is None


@pytest.mark.parametrize(
    ("kind", "raw", "status"),
    [
        ("RELEASE", "FULL RECONVEYANCE", "maybe_paid"),
        ("OTHER", "CANCELLATION OF MORTGAGE", "maybe_paid"),
        ("NOTICE_OF_SALE", "NOTICE OF TRUSTEES SALE", "foreclosure"),
        ("LIS_PENDENS", "LIS PENDENS", "foreclosure"),
        ("DEED", "TRUSTEES DEED", "foreclosure"),
        ("OTHER", "LOAN MODIFICATION AGREEMENT", "extended"),
        ("DEED_OF_TRUST", "EXTENSION OF MATURITY DATE", "extended"),
        ("ASSIGNMENT", "ASSIGNMENT DEED OF TRUST", "transferred"),
        ("SUBSTITUTE_TRUSTEE", "APPOINT SUCCESSOR TRUSTEE", "cant_tell"),
        ("SUBORDINATION", "SUBORDINATION", "nothing_on_record"),
        ("PARTIAL_RELEASE", "PARTIAL RECONVEYANCE", "nothing_on_record"),
        ("RELEASE", "PARTIAL RELEASE", "nothing_on_record"),
        ("RELEASE", "RELEASE OF JUDGMENT LIEN", "nothing_on_record"),
        ("ASSIGNMENT", "ASSIGNMENT OF RENTS", "nothing_on_record"),  # the borrower gives it
        ("OTHER", "LIS PENDIN", "foreclosure"),
        ("OTHER", "TRUSTEES DEED", "foreclosure"),
        ("OTHER", "SUB AGREEMENT", "nothing_on_record"),
        ("OTHER", "RELEASE OF OIL LEASE", "nothing_on_record"),
    ],
)
def test_what_a_later_paper_on_the_lot_does(index: Index, kind: str, raw: str, status: str) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    role = {"DEED": "grantor", "DEED_OF_TRUST": "borrower"}.get(kind, "other")
    index.add("x", kind, {role: "TESTOWNER ADA"}, "A", raw=raw)
    assert index.said()[0] == status


def test_a_payoff_on_the_lot_goes_to_the_loan_whose_people_it_names(index: Index) -> None:
    index.loan("ada", "TESTOWNER ADA", "A", on="2001-01-01")
    index.loan("cal", "TESTMAN CAL", "A", on="2006-01-01", lender="TESTSAVINGS BANK")
    index.add("r", "RELEASE", {"other": ["TESTMAM CAL", BANK]}, "A")  # one letter off
    rows, _ = index.search()
    assert rows["cal"]["status"] == "maybe_paid" and rows["cal"]["payoff_tie"] == "borrower"
    assert rows["ada"]["status"] == "nothing_on_record"


def test_a_payoff_that_names_no_borrower_goes_by_the_lender_and_then_by_the_lot(
    index: Index,
) -> None:
    index.loan("one", "TESTOWNER ADA", "A", on="2001-01-01", lender="TESTSAVINGS BANK")
    index.loan("two", "TESTMAN CAL", "A", on="2006-01-01", lender="TESTCOUNTY BANK")
    index.add("r", "RELEASE", {"other": "TESTCOUNTY BANK"}, "A")
    index.loan("three", "TESTWIFE EVE", "B")
    index.add("s", "RELEASE", {"other": "TESTNOBODY ZED"}, "B")
    rows, _ = index.search()
    assert rows["two"]["payoff_tie"] == "lender" and rows["one"]["status"] == "nothing_on_record"
    assert (rows["three"]["status"], rows["three"]["why"]) == ("maybe_paid", "lot")


def test_a_payoff_indexed_on_the_borrowers_other_lot_is_a_doubt(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.loan("own", "TESTOWNER ADA B", "B", on="2006-01-01")
    index.add("r", "RELEASE", {"other": ["TESTOWNER ADA B", BANK]}, "B")
    index.loan("else", "TESTOWNER ADA B", "C", lender="TESTSAVINGS BANK")
    rows, _ = index.search()
    assert (rows["m"]["status"], rows["m"]["why"]) == ("maybe_paid", "other_lot")
    assert rows["own"]["why"] == "borrower"
    assert rows["else"]["status"] == "nothing_on_record"  # another lender's loan, another lot


def test_a_payoff_with_no_lot_is_tied_by_name(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.loan("n", "TESTOWNER CAL", "B")  # the surname alone is not enough off the lot
    index.add("r", "RELEASE", {"other": "TESTOWNER A"})
    rows, _ = index.search()
    assert rows["m"]["why"] == "name" and rows["n"]["status"] == "nothing_on_record"


def test_a_paper_older_than_the_loan_says_nothing_of_it(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.add("r", "RELEASE", {"other": "TESTOWNER ADA B"}, "A", on="2005-05-31")
    assert index.said() == ("nothing_on_record", None)


def test_the_lender_taking_the_land_back(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.add("d", "DEED", {"grantor": "TESTOWNER ADA B", "grantee": BANK}, "A")
    index.loan("n", "TESTMAN CAL", "B", lender="TESTSELLER DOT")
    index.add("e", "DEED", {"grantor": "TESTMAN CAL", "grantee": "TESTSELLER DOT"}, "C")
    rows, _ = index.search()
    assert rows["m"]["status"] == "lender_took_land" and rows["m"]["deed_to_lender_ref"] == "d"
    assert rows["n"]["status"] == "nothing_on_record"  # the deed is of another lot


def test_book_and_page_in_the_text(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA B", book="0101", page="22")
    books.loan("n", "TESTOWNER ADA B", book="101", page="40", on="2005-07-01")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA B"}, about="TRUST BK 101/22")
    rows, _ = books.search()
    assert (rows["m"]["status"], rows["m"]["payoff_tie"]) == ("paid", "cited")
    assert rows["n"]["status"] == "nothing_on_record"  # a citation is one loan's alone


@pytest.mark.parametrize(
    ("about", "status", "why"),
    [
        ("DEED OF TRUST BOOK 9 PAGE 7", "nothing_on_record", None),  # a paper not held here
        ("BOOK 9 AT PAGE 7", "nothing_on_record", None),
        ("B 9, P 7", "nothing_on_record", None),
        ("TRUST BK 101/23", "maybe_paid", "near_cite"),  # the right book, a page off
        ("RELEASE OF DEED OF TRUST", "maybe_paid", "name"),
        ("DEED OF TRUST DATED 05/20/2005", "maybe_paid", "name"),  # a date is no book and page
        ("RELEASE OF TRUST FROM JUNE 9, 2005 $12,000.00", "maybe_paid", "name"),
        ("LOT 35 SEC 11", "maybe_paid", "name"),  # nor is a lot
    ],
)
def test_what_an_uncited_payoff_prints(
    books: Index, about: str, status: str, why: str | None
) -> None:
    books.loan("m", "TESTOWNER ADA B", book="101", page="22")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA B"}, about=about)
    assert books.said() == (status, why)


def test_a_citation_that_names_somebody_else_is_only_a_doubt(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA B", book="101", page="22")
    books.add("r", "RELEASE", {"other": "NOBODY ZED"}, about="TRUST BK 101/22")
    assert books.said() == ("maybe_paid", "cited_only")


def test_a_stored_reference_and_an_instrument_number_are_citations(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA B")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA B"})
    books.t["instrument_ref"].append({"from_uid": "r", "to_uid": "m", "superseded_at": None})
    books.loan("n", "TESTMAN CAL", num="200500123")
    books.add("s", "RELEASE", {"other": "TESTMAN CAL"}, about="INST 200500123")
    rows, _ = books.search()
    assert rows["m"]["status"] == rows["n"]["status"] == "paid"


def test_company_names(books: Index) -> None:
    books.loan("m", "R&D TESTHOMES LLC")
    books.add("r", "RELEASE", {"other": "R & D TESTHOMES, LLC"})
    books.loan("n", "T TESTLANE LLC")
    books.add("s", "RELEASE", {"other": "G TESTLANE LLC"})
    rows, _ = books.search()
    assert rows["m"]["status"] == "maybe_paid" and rows["n"]["status"] == "nothing_on_record"


def test_a_family_trusts_memorandum_is_not_a_loan(books: Index) -> None:
    books.loan("m", "TESTOWNER FAMILY TRUST", raw="MEMORANDUM OF TRUST")
    assert "m" not in books.search()[0]


def test_loans_older_than_the_steady_payoffs_cannot_be_told(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A", on="1990-06-01")
    index.loan("nobody", [], "B")
    rows, counts = index.search()
    assert rows["m"]["status"] == rows["nobody"]["status"] == "cant_tell"
    assert counts["cant_tell_why"] == {
        "recorded before the index holds payoffs steadily": 1,
        "the index names no borrower": 1,
    }


def test_an_index_that_starts_inside_a_year_is_held_to_that_share_of_it(tmp_path: Path) -> None:
    index = Index(tmp_path / "lake")
    for rows in index.t.values():  # from April 1996: one of that year's four pairs
        rows[:] = [
            r for r in rows if r.get("instrument_uid", "")[1:] not in ("19960", "19961", "19962")
        ]
    index.loan("m", "TESTOWNER ADA B", "A", on="1996-06-01")
    rows, counts = index.search()
    assert counts["payoffs_steady_from"] == 1996 and rows["m"]["status"] == "nothing_on_record"


def test_a_year_with_few_papers_breaks_the_steady_run(tmp_path: Path) -> None:
    index = Index(tmp_path / "lake")
    for rows in index.t.values():
        rows[:] = [r for r in rows if r.get("instrument_uid", "")[1:5] != "2003"]
    assert index.search()[1]["payoffs_steady_from"] == 2004


def test_a_date_that_does_not_fit_its_number(index: Index) -> None:
    for n, d in enumerate(index.t["instrument"]):  # numbered in the order of their dates
        d["instrument_number"] = str((d["recorded_on"] - date(1990, 1, 1)).days * 10 + n % 10)
    day = date(1997, 3, 1)
    number = str((day - date(1990, 1, 1)).days * 10)
    index.loan("m", "TESTOWNER ADA B", "A", on="2008-05-20", num=number)
    assert index.said() == ("cant_tell", "its recording date does not fit its number")


def test_numbers_that_do_not_run_with_the_dates_say_nothing(index: Index) -> None:
    for n, d in enumerate(index.t["instrument"]):
        d["instrument_number"] = str(1000 + n * 7919 % 9973)
    index.loan("m", "TESTOWNER ADA B", "A", on="2008-05-20", num="1003")
    assert index.said() == ("nothing_on_record", None)


def test_the_states_periods_are_dates_to_compare_not_a_verdict(books: Index) -> None:
    books.loan("new", "TESTOWNER ADA B", on="2005-06-01", signed="2005-05-20")
    books.loan("due", "TESTMAN CAL", on="2005-06-01", due="2010-06-01")
    rows, counts = books.search()
    assert rows["new"]["if_no_due_date_until"] == date(2040, 5, 20)
    assert rows["new"]["due_date_plus"] is None
    assert rows["due"]["due_date_plus"] == date(2015, 6, 1)
    assert rows["due"]["if_no_due_date_until"] is None
    assert rows["due"]["status"] == "nothing_on_record"  # its period is over: shown, not ruled
    assert rows["new"]["statute"] == CFG.expiry["WV"].cite
    assert counts["listed_past_date_if_no_due_date"] == 0


def test_west_virginias_two_sets_of_periods() -> None:
    wv = om.load().expiry["WV"]
    assert wv.periods(date(1998, 6, 30)) == (20, 35)
    assert wv.periods(date(1998, 7, 1)) == (5, 35)
    assert om._plus(date(2004, 2, 29), 5) == date(2009, 3, 1)


def test_no_state_rule_is_in_force_until_it_is_approved() -> None:
    assert all(rule.approved_by is None for rule in om.load().expiry.values())


def test_no_owner_list_is_unknown_not_zero(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    assert index.search()[1]["listed_owner_now_shares_name"] is None


def test_a_missing_part_stops_the_run(index: Index) -> None:
    index.write()
    parts = index.root / LOTS / "_parts"
    parts.mkdir(exist_ok=True)
    (parts / "2031-01.json").write_text(json.dumps({"counts": {"party": 5}}))
    with pytest.raises(RuntimeError, match="party rows of 1 finished parts"):
        om.search(duckdb.connect(), index.root, LOTS, CFG)
    with pytest.raises(RuntimeError, match="no instrument parts"):
        om.search(duckdb.connect(), index.root / "nowhere", LOTS, CFG)


def test_the_command_writes_a_private_list(
    index: Index,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    lake = index.write()
    monkeypatch.setattr(om, "load", lambda: CFG)
    out = tmp_path / "out"
    assert om.main(["run", LOTS, "--lake", str(lake), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "TESTOWNER" not in printed and "private, 1 loans on the list" in printed
    lines = (out / f"{LOTS}.csv").read_text().splitlines()
    assert lines[1].startswith("nothing_on_record,,m,2005-06-01")
    assert json.loads((out / f"{LOTS}.json").read_text())["nothing_on_record"] == 1
    with pytest.raises(SystemExit, match="not in config/old_mortgages"):
        om.main(["run", "zz.nowhere.recorder_index"])


def test_show_prints_every_paper_that_could_bear_on_the_loan(index: Index) -> None:
    index.loan("m", "TESTOWNER ADA B", "A")
    index.add("r", "RELEASE", {"other": "NOBODY ZED"}, "A")
    index.add("s", "SUBORDINATION", {"other": "TESTOWNER ADA B"})
    rows = om.show(duckdb.connect(), index.write(), LOTS, CFG, "m")
    assert [(r["ref"], r["tie"]) for r in rows] == [("m", None), ("r", "lot"), ("s", "name")]
    assert rows[0]["this_loan"] and rows[2]["names_its_borrower"] and not rows[2]["on_its_lot"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"kinds": {}}, "kinds must be"),
        ({"cites": "("}, "cites must be a regex"),
        ({"min_years": 0}, "min_years must be a number of years"),
        ({"min_years": None}, "min_years must be a number of years"),
        ({"expiry": {}}, "no expiry entry"),
        ({"expiry": {"WV": {"cite": "", "url": "https://x", "after_due_years": 1}}}, "its statute"),
    ],
)
def test_a_wrong_config_is_refused(change: dict[str, Any], message: str) -> None:
    data = {**om._load(om.CONFIG, None), **change}
    with pytest.raises(ValueError, match=message):
        om.parse(data)


def test_a_kind_with_an_unknown_type_is_refused() -> None:
    data = dict(om._load(om.CONFIG, None))
    data["kinds"] = {k: dict(v) for k, v in data["kinds"].items()}
    data["kinds"]["payoff"]["types"] = ["PAID"]
    with pytest.raises(ValueError, match="payoff: types"):
        om.parse(data)


def test_every_listed_source_has_a_rule_and_a_recorder() -> None:
    cfg = om.load()
    assert all(s.endswith((".recorder_index", ".or")) for s in cfg.sources)
    assert {s.state for s in cfg.sources.values()} <= set(cfg.expiry)


def test_a_family_trusts_papers_are_neither_a_loan_nor_a_foreclosure(security: Index) -> None:
    security.loan("m", "TESTOWNER ADA B")
    security.add("t", "DEED_OF_TRUST", {"borrower": "TESTMAN CAL", "lender": BANK},
                 raw="TRUST DEED", on="2005-01-01")  # fmt: skip
    security.add("d", "DEED", {"grantor": "TESTOWNER ADA B"}, raw="TRUSTEE'S DEED")
    rows, counts = security.search()
    assert "t" not in rows and rows["m"]["status"] == "nothing_on_record"
    assert counts["min_years"] == 7 and rows["m"]["if_no_due_date_until"] == date(2012, 6, 1)


@pytest.mark.parametrize(
    ("raw", "seller", "status"),
    [
        ("TAX SALE DEED", "TESTMAN CAL", "foreclosure"),
        ("DEED", "TESTCOUNTY MASTER IN EQUITY", "foreclosure"),
        ("DEED", "TESTMAN CAL", "nothing_on_record"),
    ],
)
def test_a_sale_over_the_owners_head(security: Index, raw: str, seller: str, status: str) -> None:
    security.loan("m", "TESTOWNER ADA B")
    security.add("d", "DEED", {"grantor": ["TESTOWNER ADA B", seller]}, raw=raw)
    assert security.said()[0] == status


def test_the_lenders_deed_back_to_the_borrower_may_be_the_payoff(security: Index) -> None:
    for uid, who, lot in (("m", "TESTOWNER ADA", "5"), ("n", "TESTMAN CAL", "7")):
        security.loan(uid, who, about=f"LT {lot} TESTWOOD")
        security.add(f"d{uid}", "DEED", {"grantor": BANK, "grantee": who}, raw="QUIT CLAIM DEED",
                     about="LT 5 TESTWOOD")  # fmt: skip
    rows, _ = security.search()
    assert (rows["m"]["status"], rows["m"]["why"]) == ("maybe_paid", "name")
    assert rows["m"]["deed_from_lender_ref"] == "dm"
    assert rows["n"]["status"] == "nothing_on_record"  # a deed of the bank's other lot


def test_other_papers_between_the_same_two_are_shown_beside_the_loan(security: Index) -> None:
    security.loan("m", "TESTOWNER ADA")
    security.loan("m2", "TESTOWNER ADA", on="2012-01-01")
    security.add("a", "AFFIDAVIT", {"other": ["TESTOWNER ADA", BANK]})
    rows, counts = security.search()
    assert rows["m"]["status"] == "nothing_on_record"
    assert (rows["m"]["later_loan_ref"], rows["m"]["other_ref"]) == ("m2", "a")
    assert counts["listed_later_loan_from_same_lender"] == 1
    assert counts["listed_other_paper_with_lender"] == 2


def test_a_payoff_that_cites_the_loans_assignment_pays_the_loan(security: Index) -> None:
    for uid in ("m", "n"):
        security.loan(uid, "TESTOWNER ADA", book="10", page=uid.replace("m", "1").replace("n", "2"))
    security.add(
        "am", "ASSIGNMENT", {"other": "TESTOWNER ADA"}, book="11", page="1", on="2010-01-01"
    )
    security.cite("am", "m")
    security.add("rm", "RELEASE", {"other": "TESTOWNER ADA"})
    security.cite("rm", "am")
    security.add("an", "ASSIGNMENT", {"other": "TESTOWNER ADA"}, book="11", page="2",
                 about="MTG 10/2", on="2010-01-01")  # fmt: skip
    security.add("rn", "RELEASE", {"other": "TESTOWNER ADA"}, about="MTG 11/2")
    rows, _ = security.search()
    assert [rows[u]["status"] for u in "mn"] == ["paid", "paid"]
    assert [rows[u]["payoff_ref"] for u in "mn"] == ["rm", "rn"]


def test_a_stored_citation_of_a_paper_not_held_ties_by_name_to_nothing(security: Index) -> None:
    security.loan("m", "TESTOWNER ADA", book="3000", page="12")
    security.add("r", "RELEASE", {"other": "TESTOWNER ADA"}, about="12 TEST ST PLAT BK 9 PG 4")
    security.cite("r", f"{MORTGAGES}:D-1500-77")
    assert security.said()[0] == "nothing_on_record"
    security.add("s", "RELEASE", {"other": "TESTOWNER ADA"})
    security.cite("s", f"{MORTGAGES}:D-3000-21")  # the loan's book, another page
    assert security.search()[0]["m"]["payoff_tie"] == "near_cite"


def test_a_mortgage_recorded_again_shares_its_payoff(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA", book="300", page="12")
    books.loan("again", "TESTOWNER ADA", on="2005-07-01", about="RERECORD BK 300 PG 12",
               book="301", page="5")  # fmt: skip
    books.loan("else", "TESTMAN CAL", on="2005-07-01", about="MASTER MTG BK 300 PG 12")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA"}, about="BK 300 PG 12")
    rows, _ = books.search()
    assert rows["m"]["status"] == "paid"
    assert (rows["again"]["status"], rows["again"]["why"]) == ("maybe_paid", "through_loan")
    assert rows["else"]["status"] == "nothing_on_record"


@pytest.mark.parametrize(
    ("first", "again", "on", "status"),
    [
        ("LT 5 TESTWOOD", "LT 5 TESTWOOD RERECORDED", "2005-09-01", "maybe_paid"),
        (None, "RE-RECORDED", "2005-09-01", "maybe_paid"),
        ("LT 5 TESTWOOD", "LT 6 TESTWOOD RERECORDED", "2005-09-01", "nothing_on_record"),
        ("LT 5 TESTWOOD", "LT 5 TEST HILL RERECORDED", "2005-09-01", "nothing_on_record"),
        ("LT 5 50000.00", "LT 5 RERECORDED 20000.00", "2005-09-01", "nothing_on_record"),
        ("LT 5 TESTWOOD", "LT 5 TESTWOOD RERECORDED", "2007-09-01", "nothing_on_record"),
        ("LT 5 TESTWOOD", "LT 5 TESTWOOD", "2005-09-01", "nothing_on_record"),  # a second loan
    ],
)
def test_a_copy_that_cites_nothing_shares_the_payoff_of_the_borrowers_loan_on_that_land(
    books: Index, first: str | None, again: str, on: str, status: str
) -> None:
    books.loan("first", ADA, about=first, book="300", page="12")
    books.loan("m", ADA, on=on, about=again, book="301", page="5")
    books.add("r", "RELEASE", {"other": ADA}, about="TRUST BK 300/12")
    assert books.said() == (status, "through_loan" if status == "maybe_paid" else None)


def test_two_copies_recorded_together_are_not_copies_of_each_other(books: Index) -> None:
    for uid, page in (("first", "12"), ("m", "19")):
        books.loan(uid, ADA, about="LT 5 TESTWOOD RERECORDED", book="300", page=page)
    books.add("r", "RELEASE", {"other": ADA}, about="TRUST BK 300/12")
    assert books.said() == ("nothing_on_record", None)


@pytest.mark.parametrize(
    ("about", "named", "why"),
    [
        ("TRUST BK 301/5", ADA, "near_cite"),  # a stranger's loan, one digit off in the book
        ("TRUST BK 300/44", ADA, "near_cite"),  # a stranger's loan in the same book
        ("TRUST BK 455/90", ADA, "name"),  # a stranger's loan, nothing like this one
        ("TRUST BK 455/90", "TESTOWNER ADA", "name"),
        ("TRUST BK 455/90", "TESTOWNER ADA C", None),
        ("TRUST BK 455/90", "TESTOWNER BEN ADA", None),
        ("LIEN BK 455 PG 90", ADA, None),  # a page of another book
        ("DEED BOOK 455 PAGE 90", ADA, None),
        ("TRUST BK 999/1, COULD NOT RELEASE, INCORRECT REFERENCE", ADA, "name"),
        ("TRUST BK 999/1, WRONG BOOK", ADA, "name"),
        ("TRUST BK 999/1, COULD NOT RELEASE, TESTSHIRE COUNTY", ADA, None),  # not this county's
        ("TRUST BK 999/1, DOES NOT RELEASE BEN", ADA, None),
    ],
)
def test_a_payoff_that_cites_a_strangers_loan_or_a_wrong_page(
    books: Index, about: str, named: str, why: str | None
) -> None:
    books.loan("m", ADA, book="300", page="5")
    for n, (book, page) in enumerate((("301", "5"), ("300", "44"), ("455", "90"))):
        books.loan(f"s{n}", f"TESTMAN{n} CAL", on="2005-07-01", book=book, page=page)
    books.add("r", "RELEASE", {"debtor": named, "creditor": "TEST BANK 9"}, about=about)
    assert books.said() == ("maybe_paid" if why else "nothing_on_record", why)


def test_a_misplaced_payoff_goes_to_the_loan_with_the_nearest_number(books: Index) -> None:
    books.loan("m", ADA, book="300", page="5")
    books.loan("other", ADA, book="822", page="61")
    books.loan("s", "TESTMAN CAL", book="301", page="5")
    books.add("r", "RELEASE", {"debtor": ADA}, about="TRUST BK 301/5")
    rows, _ = books.search()
    assert rows["m"]["why"] == "near_cite" and rows["other"]["status"] == "nothing_on_record"


def test_a_misplaced_payoff_does_not_reopen_a_loan_that_another_paper_closed(books: Index) -> None:
    books.loan("m", ADA, book="300", page="5", about="LT 16")
    _sale(books, "LT 16, TRUST BK 300/5")
    books.add("r", "RELEASE", {"debtor": ADA}, about="TRUST BK 999/1, INCORRECT REFERENCE")
    assert books.said() == ("foreclosure", "cited")


@pytest.mark.parametrize(
    ("lender", "named", "why"),
    [
        ("TESTLAW PLLC TRUSTEE", ADA, "empty_page"),  # no lender to tell by: her name is enough
        ("TESTLAW PLLC TRUSTEE", "TESTOWNER BEN ADA", None),
        (BANK, ADA, None),  # the loan names a lender, and the payoff is another's
    ],
)
def test_a_payoff_that_cites_an_empty_page_when_the_loan_names_no_lender(
    books: Index, lender: str, named: str, why: str | None
) -> None:
    books.loan("m", ADA, book="300", page="5", lender=lender)
    for n in range(om.BOOK_LOANS):
        books.loan(f"n{n}", f"TESTFILLER{n} BOB", book="701", page=str(500 + n))
    books.add("r", "RELEASE", {"debtor": named, "creditor": "TEST BANK 9"}, about="TRUST BK 701/9")
    assert books.said() == ("maybe_paid" if why else "nothing_on_record", why)


def test_a_loan_filed_in_a_book_of_payoffs_is_a_payoff(books: Index) -> None:
    books.loan("m", ADA, book="300", page="5")
    books.loan("typed", ADA, on="2012-02-01", about="TRUST DEED BOOK 300 PAGE 5", book="88",
               page="40")  # fmt: skip
    for n in range(om.MISFILED_SHARE + 10):
        books.add(f"x{n}", "RELEASE", {"other": f"TESTFILLER{n} BOB"}, on="2012-02-01", book="88",
                  page=str(100 + n), about="TRUST BK 17/3")  # fmt: skip
    rows, _ = books.search()
    assert "typed" not in rows
    assert (rows["m"]["status"], rows["m"]["payoff_ref"]) == ("paid", "typed")


@pytest.mark.parametrize(
    ("borrower", "named", "lot", "status"),
    [
        ("TESTOWNER ADAM", "TESTOWNER A", "5", "maybe_paid"),  # an initial
        ("TESTOWNER DANIEL", "TESTOWNER DAN", "5", "maybe_paid"),
        ("TESTOWNER MICHAEL", "TESTOWNER MICHEAL", "5", "maybe_paid"),  # misspelled
        ("TESTOWNER MARIO", "TESTOWNER MISTY", "5", "nothing_on_record"),
        ("TESTOWNER ADA JR", "TESTMAN CAL JR", "5", "nothing_on_record"),
        ("TESTOWNER ADA", "TESTOWNER ADA", "6", "nothing_on_record"),  # her other lot
        ("TESTRED PROPERTY MANAGEMENT LLC", "TESTBLUE PROPERTY MANAGEMENT LLC", "5",
         "nothing_on_record"),
    ],
)  # fmt: skip
def test_whose_name_an_uncited_payoff_prints(
    security: Index, borrower: str, named: str, lot: str, status: str
) -> None:
    security.loan("m", borrower, about="LT 5 TESTWOOD")
    security.add("r", "RELEASE", {"other": named}, about=f"LT {lot} TESTWOOD")
    assert security.said()[0] == status


@pytest.mark.parametrize(
    ("cited", "named", "lender", "tie"),
    [
        ("D-120-63", "TESTOWNER ADA", BANK, "near_cite"),  # the loan's page in the book's place
        ("D-120-63", "TESTOWNER ADA", "TESTCOUNTY TAXES", None),  # a county's lien, by chance
        ("D-3000-9", "TESTOWNER ADA", BANK, "near_cite"),
        ("D-3001-9", "TESTOWNER ADA", BANK, "empty_page"),
        ("D-3001-9", "TESTMAN CAL", BANK, None),
        ("D-2000-9", "TESTOWNER ADA", BANK, None),  # a book older than the index
        ("x2", "TESTOWNER ADA", BANK, None),  # a stored paper of another day
    ],
)  # fmt: skip
def test_a_payoff_whose_citation_leads_nowhere(
    security: Index, cited: str, named: str, lender: str, tie: str | None
) -> None:
    security.loan("m", "TESTOWNER ADA", book="3000", page="120")
    for n in range(om.BOOK_LOANS):
        security.loan(f"n{n}", f"TESTFILLER{n} BOB", book="3001", page=str(500 + n))
    security.add("x2", "OTHER", {"other": "TESTOWNER ADA"}, book="3000", page="7", on="2005-07-01")
    security.add("r", "RELEASE", {"other": [named, lender]})
    security.cite("r", cited if cited == "x2" else f"{MORTGAGES}:{cited}")
    row = security.search()[0]["m"]
    assert row["payoff_tie"] == tie
    assert row["status"] == ("maybe_paid" if tie else "nothing_on_record")


def test_closing_the_paper_that_came_with_the_loan_may_close_the_loan(security: Index) -> None:
    security.loan("m", "TESTOWNER ADA", book="3000", page="120")
    security.add("rents", "ASSIGNMENT", {"other": ["TESTOWNER ADA", BANK]}, book="3000", page="124",
                 on="2005-06-01", raw="NOTICE")  # fmt: skip
    security.add("r", "RELEASE", {"other": ["TESTOWNER ADA", BANK]})
    security.cite("r", "rents")
    row = security.search()[0]["m"]
    assert (row["status"], row["payoff_tie"]) == ("maybe_paid", "beside")


@pytest.mark.parametrize(
    ("about", "status"),
    [
        ("DEED OF TRUST DATED 05/20/2005, BOOK 265 PAGE 369", "maybe_paid"),
        ("DEED OF TRUST DATED MAY 20, 2005, BOOK 265 PAGE 369", "maybe_paid"),
        ("DEED OF TRUST DATED 6-1-05, BOOK 265 PAGE 369", "maybe_paid"),  # the day it was recorded
        ("DEED OF TRUST DATED 05/21/2003, BOOK 265 PAGE 369", "nothing_on_record"),
    ],
)
def test_a_payoff_that_prints_the_loans_own_date(books: Index, about: str, status: str) -> None:
    books.loan("m", "TESTOWNER ADA", book="100", page="510", signed="2005-05-20")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA"}, about=about)
    assert books.said()[0] == status


@pytest.mark.parametrize(
    ("kind", "raw", "about", "status"),
    [
        ("OTHER", "AFFIDAVIT & EXTENSION NOTICE", None, "extended"),
        ("OTHER", "AGREEMENT", "EXTENSION AGREEMENT; DT BOOK 101 PAGE 22", "extended"),
        ("OTHER", "AGREEMENT", "NOVATION REGARDING TRUST DEED BOOK 101 APGE 22", "extended"),
        ("OTHER", "CONTRACT", "LOAN ASSUMPTION AGREEMENT 9 TEST ST", "extended"),
        ("DEED_OF_TRUST", "TRUST DEED", "AMENDMENT TO DEED OF TRUST BK 101 PG 22", "extended"),
        # an agreement about the loan that does not say what it agrees
        ("OTHER", "AGREEMENT", "TRUST DEED BOOK 101 PAGE 22", "extended"),
        ("OTHER", "AGREEMENT", "SUBORDINATION, TRUST DEED BOOK 101 PAGE 22", "nothing_on_record"),
        ("OTHER", "AGREEMENT", "MEMORANDUM OF TRUST, DEED BOOK 101 PAGE 22", "nothing_on_record"),
        ("OTHER", "AGREEMENT", "PRIVATE ROAD MAINTENANCE", "nothing_on_record"),
        # an amendment of something else
        ("OTHER", "AMENDMENT", "AMENDED OIL & GAS LEASE", "nothing_on_record"),
        ("OTHER", "AMENDMENT", "POWER OF ATTORNEY", "nothing_on_record"),
        ("AFFIDAVIT", "AFFIDAVIT", "MODIFICATION OF RESTRICTIVE COVENANT", "nothing_on_record"),
        # a mobile home's title and an estate's inventory
        ("OTHER", "MISCELLANEOUS", "CANCELLATION OF TITLE", "nothing_on_record"),
        ("OTHER", "AMENDED INVENTORY", None, "nothing_on_record"),
    ],
)
def test_what_the_description_says_the_paper_does(
    books: Index, kind: str, raw: str, about: str | None, status: str
) -> None:
    books.loan("m", "TESTOWNER ADA", book="101", page="22")
    role = "borrower" if kind == "DEED_OF_TRUST" else "other"
    books.add("x", kind, {role: "TESTOWNER ADA"}, raw=raw, about=about)
    assert books.said()[0] == status


def test_an_extension_recorded_with_the_loan_is_of_another_loan(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA")
    books.add("x", "MODIFICATION", {"other": "TESTOWNER ADA"}, on="2005-06-01")
    assert books.said() == ("nothing_on_record", None)


@pytest.mark.parametrize(
    "seller",
    [
        "TESTMAN CAL STATE AUDITOR",
        "TESTMAN CAL DEPUTY COMMISSIONER",
        "TESTMAN SPECIAL COMMISSIONER",
    ],
)
def test_west_virginias_tax_and_court_sales_are_filed_as_plain_deeds(
    books: Index, seller: str
) -> None:
    books.loan("m", "TESTOWNER ADA")
    books.add("d", "DEED", {"grantor": ["TESTOWNER ADA", seller], "grantee": "TESTWIFE EVE"})
    assert books.said() == ("foreclosure", "name")


@pytest.mark.parametrize(
    "about",
    ["TRUST DEED BK-9 PG-7", "TRUST DEED BK:9 PG:7", "TD 912/34", "BK 912@34",
     "INSTRUMENT NUMBER 200500123"],
)  # fmt: skip
def test_how_clerks_print_a_book_and_page(books: Index, about: str) -> None:
    books.loan("m", "TESTOWNER ADA", book="101", page="22")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA"}, about=about)
    assert books.said() == ("nothing_on_record", None)  # it pays a paper not held here


@pytest.mark.parametrize("about", ["JDG BK 101 PG 22", "STL BK 101 PG 22"])
def test_the_release_of_a_judgment_or_tax_lien_is_no_payoff(books: Index, about: str) -> None:
    books.loan("m", "TESTOWNER ADA", book="101", page="22")
    books.add("r", "RELEASE", {"other": "TESTOWNER ADA"}, about=about)
    assert books.said() == ("nothing_on_record", None)


def test_a_lawyer_who_is_trustee_for_many_lenders_is_not_the_lender(books: Index) -> None:
    lawyer = "TESTLAWYER GUY J TRUSTEE"
    books.loan("m", "TESTOWNER ADA", lender=lawyer)
    books.loan("bank", "TESTMAN CAL", lender=[lawyer, BANK])
    books.loan("trustco", "TESTWIFE EVE", lender="TESTSAVINGS BANK TRUSTEE")
    for n, who in enumerate(("TESTOWNER ADA", "TESTMAN CAL", "TESTWIFE EVE")):
        lender = lawyer if n < 2 else "TESTSAVINGS BANK TRUSTEE"
        books.loan(f"later{n}", who, on="2012-01-01", lender=lender)
    rows, counts = books.search()
    assert rows["m"]["lender_is_only_a_trustee"] and rows["m"]["later_loan_ref"] is None
    assert not rows["bank"]["lender_is_only_a_trustee"] and rows["bank"]["later_loan_ref"] is None
    assert not rows["trustco"]["lender_is_only_a_trustee"]  # a bank may be both
    assert rows["trustco"]["later_loan_ref"] == "later2"
    assert counts["listed_lender_is_only_a_trustee"] == 3


def test_rents_pledged_beside_a_loan_are_no_loan_and_no_transfer(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA", lender="TESTLAWYER GUY TRUSTEE", book="101", page="22")
    books.loan("rents", "TESTOWNER ADA", book="11", page="7", about="ASSIGNMENT OF RENTS LOT TWO")
    assert books.said() == ("nothing_on_record", None)
    assert "rents" not in books.search()[0]
    books.add("r", "RELEASE", {"other": ["TESTOWNER ADA", BANK]}, about="ASSIGNMENT BK 11 PG 7")
    assert books.said() == ("maybe_paid", "beside")


@pytest.mark.parametrize(
    ("about", "lender"),
    [
        ("DEED OF TRUST, ASSIGNMENT OF LEASES AND RENTS", BANK),
        ("2 ACRES ALSO ASSIGNMENT OF LEASES RENTS & PROFITS", BANK),
        ("CREDT LINE, ASSIGNMENT OF LEASES AND RENTS", "TESTLAWYER GUY TRUSTEE"),
    ],
)
def test_a_loan_that_also_pledges_the_rents_is_a_loan(
    books: Index, about: str, lender: str
) -> None:
    books.loan("m", "TESTOWNER ADA", lender=lender, about=about)
    assert books.said() == ("nothing_on_record", None)


@pytest.mark.parametrize(
    "about", ["MANUFACTURED HOME AFFIDAVIT OF AFFIXATION", "AFFIDVIT/ BK 9 PG 7", "UCC 15762"]
)
def test_an_affidavit_filed_as_a_trust_deed_is_no_loan(books: Index, about: str) -> None:
    books.loan("m", "TESTOWNER ADA", about=about)
    assert "m" not in books.search()[0]


def test_a_notice_that_only_cites_the_loan_is_shown_beside_it(books: Index) -> None:
    books.loan("m", "TESTOWNER ADA", book="101", page="22")
    books.add("x", "OTHER", {"other": "TESTOWNER ADA"}, raw="LIMITATION OF FUTURE ADVANCE",
              about="BK 101 PG 22")  # fmt: skip
    row = books.search()[0]["m"]
    assert (row["status"], row["other_ref"]) == ("nothing_on_record", "x")
