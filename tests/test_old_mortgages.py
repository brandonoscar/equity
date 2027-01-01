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
CFG = om.load()
CFG = replace(CFG, sources={LOTS: om.Source("WA", True, OWNERS), NO_LOTS: om.Source("WV", False)})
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
        self.add(uid, "DEED_OF_TRUST", {"borrower": borrower, "lender": lender}, lots, on, **kw)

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
        ("ASSIGNMENT", "ASSIGNMENT OF RENTS", "transferred"),  # a lender still collecting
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
