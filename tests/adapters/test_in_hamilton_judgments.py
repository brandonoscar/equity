"""Hamilton County (IN) Judgment Books: PDF reading, splitting names, the book/index join,
money and dates, normalize on the recorded fixture, fetching and scrubbing."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.in_hamilton_judgments import (
    BOOK_AGAINST_EDGE,
    BOOK_FAVOR_EDGE,
    INDEX_FAVOR_EDGE,
    HamiltonJudgmentDockets,
    address,
    address_parts,
    case_type,
    case_uid,
    changed_since,
    court_id,
    court_level,
    details,
    entered_span,
    listed_at,
    load_config,
    money,
    rate,
    read_document,
    split_cell,
    us_date,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

AT = datetime(2026, 12, 11, tzinfo=UTC)
SID = "in.hamilton.judgment_dockets"
FIX = ADAPTER_FIXTURES / SID


# -- synthetic PDFs ---------------------------------------------------------------------------
def _pdf(pages: list[list[tuple[float, float, str]]], size: float = 9.0) -> bytes:
    """Pages of Helvetica text, each (x, y, text) placed with Tm, with a valid xref."""
    objs: dict[int, bytes] = {
        1: b"<</Type/Catalog/Pages 2 0 R>>",
        3: b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    }
    kids: list[int] = []
    n = 4
    for lines in pages:
        ops = ["BT"]
        for x, y, text in lines:
            esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"/F1 {size} Tf 1 0 0 1 {x} {y} Tm ({esc}) Tj")
        ops.append("ET")
        content = "\n".join(ops).encode("latin-1")
        objs[n] = b"<</Length %d>>stream\n%s\nendstream" % (len(content), content)
        objs[n + 1] = (b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
                       b"/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>" % n)  # fmt: skip
        kids.append(n + 1)
        n += 2
    objs[2] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (
        b" ".join(b"%d 0 R" % k for k in kids), len(kids))  # fmt: skip
    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for i in sorted(objs):
        offsets[i] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (i, objs[i])
    xref, count = len(out), max(objs) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % count
    for i in range(1, count):
        out += b"%010d 00000 n \n" % offsets[i]
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (count, xref)
    return bytes(out)


def _book_2026() -> list[tuple[float, float, str]]:
    """A 2026 Judgment Book page (positions as printed): two judgments, the second a
    criminal case, and an entry cut off before its case line."""
    return [
        (239, 756, "Judgment Book"), (428, 756, "Printed Date:"),
        (232, 737.5, "Hamilton County Circuit,"), (246, 726, "Superior 1, 2 and 3"),
        (396, 712.5, "RJO"),
        (42, 699, "Judgment Against"), (168, 699, "Judgment In Favor"), (302, 699, "Entered"),
        (357, 699, "Book"), (396, 701, "Book"),
        (42, 681, "Case Number"), (302, 681, "Signed"), (357, 681, "Page"), (395, 681, "Page"),
        (438, 681, "Details"), (519, 681, "Amended?"), (168, 676.5, "Amount"),
        # judgment 1
        (37, 654.07, "TESTDEBTOR, ANN B"), (290, 654.07, "12/04/2026"), (352, 654.07, "2026"),
        (394, 654.07, "2026"), (545, 654.07, "ORIG"),
        (427, 655.71, "Include Court Costs?: No"), (427, 646.22, "Interest Begins: 12/3/2026"),
        (163, 642.57, "TESTCREDITOR FUNDING,"), (427, 636.73, "Interest Period: A"),
        (163, 631.0, "LLC"),
        (37, 619.11, "29C01-2608-CC-010391"), (163, 619.11, "$9,529.02"),
        (290, 619.11, "12/03/2026"), (352, 619.11, "1204"), (394, 619.11, "1203"),
        (427, 620.75, "Interest Rate: 8.00"), (427, 611.26, "PreJudgment Interest: 0.00"),
        (427, 601.77, "Attorney Fees: 250.00"),
        (37, 585.8, "plus costs"), (374, 585.8, "________________"),
        # judgment 2: a criminal case number (type F6)
        (37, 505.0, "TESTDEBTOR, BOB"), (290, 505.0, "12/04/2026"), (352, 505.0, "2026"),
        (394, 505.0, "2026"), (545, 505.0, "AMND"), (427, 506.6, "Include Court Costs?: Yes"),
        (163, 493.5, "STATE OF INDIANA"),
        (37, 470.0, "29D04-2607-F6-005862"), (163, 470.0, "$44.87"), (290, 470.0, "12/01/2026"),
        (352, 470.0, "1002"), (394, 470.0, "0928"),
        # an entry cut off before its case line
        (37, 300.0, "TESTDEBTOR, CUT"), (290, 300.0, "12/04/2026"), (352, 300.0, "2026"),
        (266, 25.5, "Page 1 of 1"), (502, 25.5, "12/05/2026"),
    ]  # fmt: skip


def _book_2015() -> list[tuple[float, float, str]]:
    """A 2015 Judgment Book page: columns 5 points to the right, no Amended? column."""
    return [
        (239, 756.5, "Judgment Book"), (428, 754.5, "Printed Date:"),
        (250, 737.9, "Hamilton County"), (246, 726.4, "Superior 4, 5 and 6"),
        (397, 712.9, "RJO"),
        (42, 699.4, "Judgment Against"), (168, 699.4, "Judgment In Favor"),
        (302, 699.4, "Entered"), (358, 699.4, "Book"), (397, 701.4, "Book"),
        (42, 681.4, "Case Number"), (302, 681.4, "Signed"), (358, 681.4, "Page"),
        (397, 681.4, "Page"), (438, 681.4, "Details"), (168, 676.9, "Amount"),
        (42, 654.4, "TESTDEBTOR, CAL"), (294, 654.4, "12/29/2015"), (359, 654.4, "2015"),
        (402, 654.4, "2015"), (438, 656.0, "Include Court Costs?: No"),
        (42, 642.9, " AKA TESTDEBTOR, CALVIN"), (168, 642.9, "TESTCREDITOR, DAN"),
        (42, 619.4, "29D04-1510-SC-008143"), (168, 619.4, "$5,100.00"),
        (294, 619.4, "12/28/2015"), (359, 619.4, "1231"), (402, 619.4, "1231"),
        (438, 621.0, "Interest Rate: 8.00"),
        (266, 25.5, "Page 1 of 1"), (502, 25.5, "01/02/2016"),
    ]  # fmt: skip


def _index_head(printed: str) -> list[tuple[float, float, str]]:
    return [
        (274, 756, "Index"), (433, 756, "Printed Date:"),
        (236, 737.5, "Hamilton County Circuit,"), (250, 726, "Superior 1, 2 and 3"),
        (42, 694.5, "Judgment Against"), (262, 694.5, "Address"), (446, 694.5, "Entered"),
        (523, 694.5, "Book"), (42, 676.5, "Case Number"), (262, 676.5, "Judgment In Favor"),
        (446, 676.5, "Signed"), (523, 676.5, "Page"),
        (266, 25.5, "Page 1 of 2"), (502, 25.5, printed),
    ]  # fmt: skip


def _index_2026() -> list[list[tuple[float, float, str]]]:
    """A two-page 2026 Index: a debtor with an alias line and a wrapped address, then (on
    page 2) a debtor whose creditor block has two creditors."""
    page1 = [
        *_index_head("12/05/2026"),
        (42, 647.8, "TESTDEBTOR, ANN B"), (262, 647.8, "1 TEST FARM DR FORTVILLE, IN"),
        (446, 647.8, "12/04/2026"), (527, 647.8, "2026"),
        (42, 636.3, " AKA TESTDEBTOR, ANNE"), (262, 636.3, "46040"),
        (42, 618.3, "29C01-2608-CC-010391"), (446, 618.3, "12/03/2026"), (527, 618.3, "1204"),
        (262, 606.8, "TESTCREDITOR FUNDING, LLC"),
    ]  # fmt: skip
    page2 = [(x, y, "Page 2 of 2" if t == "Page 1 of 2" else t) for x, y, t in _index_head(
        "12/05/2026")] + [
        (42, 647.8, "TESTDEBTOR, EVE"), (262, 647.8, "c/o TESTAGENT 9 TEST AVE APT 4"),
        (446, 647.8, "12/04/2026"), (527, 647.8, "2026"),
        (262, 636.3, "CARMEL, IN 46032-1234"),
        (42, 618.3, "29D02-2610-CC-012326"), (446, 618.3, "11/23/2026"), (527, 618.3, "1204"),
        (262, 606.8, "TESTCREDITOR ONE"), (262, 595.3, "TESTCREDITOR TWO INC"),
    ]  # fmt: skip
    return [page1, page2]


def test_read_a_2026_book() -> None:
    doc = read_document(_pdf([_book_2026()]))
    assert (doc["kind"], doc["court_group"], doc["printed_on"], doc["pages"]) == (
        "book", "Hamilton County Circuit, Superior 1, 2 and 3", "12/05/2026", 1)  # fmt: skip
    assert set(doc["columns"]) == {"against", "favor", "entered", "book", "rjo", "details",
                                   "amended"}  # fmt: skip
    first, second = doc["entries"]  # the entry cut off before its case line is dropped
    assert {k: first[k] for k in ("entered", "book", "rjo_book", "amended", "case", "signed",
                                  "page", "rjo_page", "amount", "remarks")} == {
        "entered": "12/04/2026", "book": "2026", "rjo_book": "2026", "amended": "ORIG",
        "case": "29C01-2608-CC-010391", "signed": "12/03/2026", "page": "1204",
        "rjo_page": "1203", "amount": "$9,529.02", "remarks": ["plus costs"]}  # fmt: skip
    assert first["details"] == [
        "Include Court Costs?: No", "Interest Begins: 12/3/2026", "Interest Period: A",
        "Interest Rate: 8.00", "PreJudgment Interest: 0.00", "Attorney Fees: 250.00"]  # fmt: skip
    assert [line[0] for line in first["against"]] == ["TESTDEBTOR, ANN B"]
    assert [line[0] for line in first["favor"]] == ["TESTCREDITOR FUNDING,", "LLC"]
    _, x, end, word_end = first["favor"][0]
    assert x == 163.0 and end > word_end > x
    assert second["case"] == "29D04-2607-F6-005862" and second["amended"] == "AMND"
    assert second["amount"] == "$44.87" and second["details"] == ["Include Court Costs?: Yes"]


def test_read_a_2015_book_and_a_two_page_index() -> None:
    old = read_document(_pdf([_book_2015()]))
    assert old["kind"] == "book" and "amended" not in old["columns"]
    assert old["court_group"] == "Hamilton County Superior 4, 5 and 6"
    (e,) = old["entries"]
    assert e["amended"] is None and e["signed"] == "12/28/2015" and e["page"] == "1231"
    assert [line[0] for line in e["against"]] == ["TESTDEBTOR, CAL", " AKA TESTDEBTOR, CALVIN"]
    assert e["details"] == ["Include Court Costs?: No", "Interest Rate: 8.00"]
    idx = read_document(_pdf(_index_2026()))
    assert (idx["kind"], idx["pages"], idx["printed_on"]) == ("index", 2, "12/05/2026")
    ann, eve = idx["entries"]
    assert [line[0] for line in ann["against"]] == ["TESTDEBTOR, ANN B", " AKA TESTDEBTOR, ANNE"]
    assert ann["address"] == ["1 TEST FARM DR FORTVILLE, IN", "46040"]
    assert [line[0] for line in ann["favor"]] == ["TESTCREDITOR FUNDING, LLC"]
    assert (ann["case"], ann["signed"], ann["book"], ann["page"]) == (
        "29C01-2608-CC-010391", "12/03/2026", "2026", "1204")  # fmt: skip
    assert [line[0] for line in eve["favor"]] == ["TESTCREDITOR ONE", "TESTCREDITOR TWO INC"]
    assert "details" not in eve and "amount" not in eve
    other = read_document(_pdf([[(72, 700, "Notice of Hearing"), (72, 680, "Case Number")]]))
    assert other["kind"] is None and other["entries"] == []


# -- splitting cells --------------------------------------------------------------------------
def _line(text: str, width: float, first: float, x: float = 37.0) -> list[Any]:
    """A cell line [text, x, end, end of first word] from its width and first-word width."""
    return [text, x, x + width, x + first]


def test_split_cell_tells_wraps_from_new_names() -> None:
    edge = BOOK_AGAINST_EDGE
    # the lower line's first word would have fit above: two names
    assert split_cell([_line("TESTONE, ANN", 60, 40), _line("TESTTWO, BOB", 60, 40)], edge) == [
        "TESTONE, ANN", "TESTTWO, BOB"]  # fmt: skip
    # it would not have fit: a wrap, unless the lower line is another "Surname, Given"
    wrap = [_line("TESTOSIRIS OPPORTUNITY FUND", 110, 50), _line("LLC", 18, 18)]
    assert split_cell(wrap, edge) == ["TESTOSIRIS OPPORTUNITY FUND LLC"]
    people = [_line("TESTBANKS, ROSE BONITA", 110, 50), _line("TESTBANKS, TERRY", 70, 29)]
    assert split_cell(people, edge) == ["TESTBANKS, ROSE BONITA", "TESTBANKS, TERRY"]
    form = [_line("TESTTREE", 50, 50), _line("MANAGEMENT, LLC", 90, 90)]
    assert split_cell(form, edge) == ["TESTTREE MANAGEMENT, LLC"]  # ', LLC' is no person
    # aliases, leading spaces and connectors always go on
    alias = [_line("TESTDOE, ANN", 50, 30), _line(" AKA TESTROE, ANN", 70, 20),
             _line("FKA TESTPOE, ANN", 60, 15)]  # fmt: skip
    assert split_cell(alias, edge) == ["TESTDOE, ANN AKA TESTROE, ANN FKA TESTPOE, ANN"]
    joined = [_line("TESTMARTIN NISSAN OF", 30, 20), _line("TESTANDERSON", 30, 30),
              _line("TESTONEMAIN GROUP,", 30, 20), _line("LLC", 10, 10)]  # fmt: skip
    assert split_cell(joined, BOOK_FAVOR_EDGE) == [
        "TESTMARTIN NISSAN OF TESTANDERSON", "TESTONEMAIN GROUP, LLC"]  # fmt: skip
    assert split_cell([_line("  ", 1, 1), _line("ONLY", 20, 20)], edge) == ["ONLY"]
    # index creditors: a wider column
    wide = [_line("TESTMETHODIST MEDICAL GROUP", 120, 40, 262),
            _line("TESTRESPIRATORY CARE", 100, 45, 262)]  # fmt: skip
    assert len(split_cell(wide, INDEX_FAVOR_EDGE)) == 2
    assert len(split_cell(wide, BOOK_FAVOR_EDGE)) == 1


# -- fields -----------------------------------------------------------------------------------
def test_fields() -> None:
    assert us_date("9/22/2026") == date(2026, 9, 22) and us_date("12/04/2026") == date(2026, 12, 4)
    assert us_date("13/40/2026") is None and us_date("") is None and us_date(None) is None
    assert money("$9,529.02") == Decimal("9529.02") and money("$0.00") == Decimal("0.00")
    assert money("") is None and money("n/a") is None and money("-5") is None
    assert rate("8.00") == Decimal("0.08") and rate("0.00") is None and rate("150") is None
    assert details(["Interest Rate: 8.00", "Interest Begins:", "no colon"]) == {
        "Interest Rate": "8.00", "Interest Begins": ""}  # fmt: skip
    assert case_type("29D02-2610-CC-012326") == "CC" and case_type("29D04-2607-F6-1") is None
    assert case_uid("29D02-2610-CC-012326") == "in.hamilton:29D02-2610-CC-012326"
    assert court_id("29C01-2608-CC-010391") == "in.hamilton.circuit"
    assert court_id("29D05-2609-CC-010928") == "in.hamilton.superior.5"
    assert court_id("29C02-2608-CC-010391") == "in.hamilton.circuit.2"
    assert court_id("29E01-2608-CC-010391") == "in.hamilton.e01"
    assert court_id("bogus") == "in.hamilton.unknown_court"
    cfg = load_config()
    assert court_level(cfg, "29D04-2604-SC-004324") == "small_claims"
    assert court_level(cfg, "29D04-2606-EV-007358") == "superior"
    assert court_level(cfg, "29C01-2608-CC-010391") == "circuit"
    assert court_level(cfg, "29E01-2608-CC-010391") == "other" and court_level(cfg, "x") == "other"
    assert listed_at("/Date(1775286540000)/") == datetime(2026, 4, 4, 7, 9, tzinfo=UTC)
    assert listed_at(None) is None
    item = {"Created": "/Date(1775478159162)/", "Modified": "/Date(1775286540000)/"}
    assert changed_since(item, datetime(2026, 4, 5, tzinfo=UTC))
    assert not changed_since(item, datetime(2026, 4, 7, tzinfo=UTC))
    assert not changed_since({}, datetime(2026, 4, 7, tzinfo=UTC))
    assert entered_span([{"entered": "01/02/2025"}, {"entered": "12/31/2025"}, {}]) == 363
    assert entered_span([]) == 0


def test_addresses() -> None:
    assert address_parts(["1 TEST FARM DR FORTVILLE, IN", "46040"]) == (
        "1 TEST FARM DR", "FORTVILLE", "IN", "46040")  # fmt: skip
    assert address_parts(["c/o TESTAGENT-RA 2531 TEST AVE MEMPHIS, TN 38114"]) == (
        "2531 TEST AVE", "MEMPHIS", "TN", "38114")  # fmt: skip
    assert address_parts(["9572 TEST St. Fishers, IN. 46038-1234"]) == (
        "9572 TEST St", "Fishers", "IN", "46038")  # fmt: skip
    assert address_parts(["5234 TEST ST #312 Fishers, IN 46038"]) == (
        "5234 TEST ST # 312", "Fishers", "IN", "46038")  # fmt: skip
    assert address_parts(["PO Box 77 Carmel, IN 46082"]) == ("PO Box 77", "Carmel", "IN", "46082")
    assert address_parts(["12 TESTVILLE Carmel, IN 46032"]) == (
        "12 TESTVILLE Carmel",
        None,
        "IN",
        "46032",
    )  # no street suffix: the city is not split
    assert address_parts(["Unknown"]) is None and address(["Unknown"]) is None
    row = address(["1 TEST FARM DR FORTVILLE, IN", "46040"])
    assert row is not None and row["zip5"] == "46040" and row["city"] == "FORTVILLE"


# -- the join and normalize ---------------------------------------------------------------------
def _cell(*texts: str, x: float = 37.0, width: float = 60.0) -> list[list[Any]]:
    """Cell lines that never wrap into each other (each first word fits above)."""
    return [[t, x, x + width, x + 10.0] for t in texts]


def _book(case: str, against: list[list[Any]], favor: list[list[Any]], amount: str = "$100.00",
          entered: str = "12/04/2026", signed: str = "12/03/2026", page: str = "1204",
          amended: str | None = "ORIG", fees: str = "0.00") -> dict[str, Any]:  # fmt: skip
    return {"entered": entered, "book": "2026", "rjo_book": "2026", "amended": amended,
            "details": ["Include Court Costs?: No", "Interest Rate: 8.00",
                        f"Attorney Fees: {fees}"],
            "remarks": [], "against": against, "favor": favor, "case": case, "signed": signed,
            "page": page, "amount": amount, "rjo_page": "1203"}  # fmt: skip


def _index(case: str, name: str, addr: list[str], favor: list[list[Any]],
           entered: str = "12/04/2026", signed: str = "12/03/2026",
           page: str = "1204") -> dict[str, Any]:  # fmt: skip
    return {"entered": entered, "book": "2026", "against": _cell(name, x=42.0),
            "favor": favor, "address": addr, "case": case, "signed": signed,
            "page": page}  # fmt: skip


def _file(kind: str, entries: list[dict[str, Any]], name: str = "f",
          printed: str = "12/05/2026") -> dict[str, Any]:  # fmt: skip
    return {"path": name + ".pdf", "name": name, "kind": kind, "printed_on": printed,
            "court_group": "g", "pages": 1, "columns": {}, "entries": entries}  # fmt: skip


def _norm(files: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"folder": "Judgment Dockets/2026", "files": files})
    f = Fetched(SID, "https://x.test/r", AT, 200, body, "application/json")
    return [(r.table, dict(r.row)) for r in HamiltonJudgmentDockets().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


ADDR = ["1 TEST FARM DR FORTVILLE, IN", "46040"]
CC = "29C01-2608-CC-010391"


def test_book_and_index_join_into_one_judgment() -> None:
    book = _book(CC, _cell("TESTDOE, ANN", "TESTDOE, BOB"), _cell("TESTCREDIT CO,", "LLC"),
                 amount="$9,529.02", fees="250.00")  # fmt: skip
    idx = [_index(CC, "TESTDOE, ANN", ADDR, _cell("TESTCREDIT CO, LLC", x=262.0)),
           _index(CC, "TESTDOE, BOB", ["9 TEST AVE CARMEL, IN 46032"],
                  _cell("TESTCREDIT CO, LLC", x=262.0))]  # fmt: skip
    out = _norm([_file("book", [book]), _file("index", idx)])
    (case,) = _of(out, "court_case")
    assert case["case_uid"] == "in.hamilton:" + CC and case["court_id"] == "in.hamilton.circuit"
    assert case["case_type"] == "CC" and case["nature_of_suit"] == "civil collection"
    (j,) = _of(out, "judgment")
    assert j["entered_on"] == date(2026, 12, 3)  # the signed date
    assert (j["principal"], j["costs"], j["rate"], j["interest"]) == (
        Decimal("9529.02"), Decimal("250.00"), Decimal("0.08"), None)  # fmt: skip
    assert j["judgment_type"] == "money" and j["judgment_uid"].startswith(
        f"in.hamilton:{CC}:2026-1204:")  # fmt: skip
    parties = {p["party_id"]: p for p in _of(out, "party")}
    roles = sorted((r["role"], parties[r["party_id"]]["raw_name"]) for r in _of(out, "case_party"))
    assert roles == [("creditor", "TESTCREDIT CO, LLC"), ("debtor", "TESTDOE, ANN"),
                     ("debtor", "TESTDOE, BOB")]  # fmt: skip
    debtors = [p for p in parties.values() if p["raw_name"].startswith("TESTDOE")]
    assert all(p["address_id"] for p in debtors) and len(_of(out, "address")) == 2
    assert len(_of(out, "judgment_obligor")) == 2
    (holder,) = _of(out, "claim_holder")
    assert parties[holder["holder_party_id"]]["raw_name"] == "TESTCREDIT CO, LLC"
    assert holder["held_from"] == date(2026, 12, 3) and holder["holder_type"] == "original_creditor"
    (filing,) = _of(out, "judgment_lien_filing")
    assert (filing["venue"], filing["filing_kind"], filing["filed_on"], filing["county_fips"]) == (
        "court", "docketed", date(2026, 12, 4), "18057")  # fmt: skip
    assert filing["index_reference"] == "Judgment Docket 2026 p. 1204; RJO 2026 p. 1203"
    (detail,) = _of(out, "judgment_detail")
    assert detail["court_level"] == "circuit" and detail["entry_method"] == "unknown"
    assert _of(out, "data_issue") == []


def test_several_judgments_on_one_page_take_their_own_index_names() -> None:
    a = _book(CC, _cell("TESTALPHA, ANN"), _cell("TESTCREDIT"), amount="$10.00")
    b = _book(CC, _cell("TESTBETA, BOB"), _cell("TESTCREDIT"), amount="$20.00")
    idx = [_index(CC, "TESTALPHA, ANN", ADDR, _cell("TESTCREDIT", x=262.0)),
           _index(CC, "TESTBETA, BOB", ["9 TEST AVE CARMEL, IN 46032"],
                  _cell("TESTCREDIT", x=262.0)),
           _index(CC, "TESTGAMMA, CY", ADDR, _cell("TESTCREDIT", x=262.0))]  # fmt: skip
    out = _norm([_file("book", [a, b]), _file("index", idx)])
    js = _of(out, "judgment")
    assert sorted(j["principal"] for j in js) == [Decimal("10.00"), Decimal("20.00")]
    obligors = Counter(o["judgment_uid"] for o in _of(out, "judgment_obligor"))
    assert sorted(obligors.values()) == [1, 1]
    # TESTGAMMA's index row names no debtor of the judgments on its page: left out, reported
    (issue,) = _of(out, "data_issue")
    assert issue["issue_code"] == "judgment_index_unmatched" and issue["detail"]["rows"] == 1
    names = {p["raw_name"] for p in _of(out, "party")}
    assert "TESTGAMMA, CY" not in names


def test_amended_entries_replace_the_original_and_amounts_split_judgments() -> None:
    orig = _book(CC, _cell("TESTDOE, ANN"), _cell("TESTCREDIT"), amount="$100.00")
    amnd = _book(CC, _cell("TESTDOE, ANN"), _cell("TESTCREDIT"), amount="$90.00",
                 entered="12/05/2026", amended="AMND")  # fmt: skip
    out = _norm([_file("book", [orig, amnd])])
    (j,) = _of(out, "judgment")
    assert j["principal"] == Decimal("90.00")
    (filing,) = _of(out, "judgment_lien_filing")
    assert filing["filed_on"] == date(2026, 12, 4)  # first docketed
    alone = _of(_norm([_file("book", [amnd])]), "judgment")
    assert [x["judgment_uid"] for x in alone] == [j["judgment_uid"]]  # same uid: a new version
    two = _book(CC, _cell("TESTDOE, ANN"), _cell("TESTCREDIT"), amount="$5.00")
    dup = dict(orig)  # a '(2)' copy of the same book
    uids = sorted(x["judgment_uid"] for x in _of(_norm([_file("book", [orig, two, dup])]),
                                                   "judgment"))  # fmt: skip
    assert len(uids) == 2 and uids[1] == uids[0] + "#2"


def test_book_without_index_and_dropped_entries() -> None:
    names = [_line("TESTBANKS, ROSE BONITA", 110, 50), _line("TESTBANKS, TERRY", 70, 29),
             _line("TESTOSIRIS FUND", 110, 50), _line("LLC", 18, 18)]  # fmt: skip
    book = _book(CC, names, _cell("TESTCREDIT"))
    crim = _book("29D04-2607-F6-005862", _cell("TESTDOE, ANN"), _cell("STATE OF INDIANA"))
    zero = _book("29D04-2604-SC-004324", _cell("TESTZERO, ZED"), _cell("TESTCREDIT"),
                 amount="$0.00")  # fmt: skip
    fees = _book("29D04-2604-SC-004325", _cell("TESTFEE, FAY"), _cell("TESTCREDIT"),
                 amount="$0.00", fees="250.00")  # fmt: skip
    late = _book("29D04-2604-SC-004326", _cell("TESTLATE, LOU"), _cell("TESTCREDIT"),
                 entered="12/24/2026", signed="12/23/2026")  # fmt: skip
    out = _norm([_file("book", [book, crim, zero, fees, late])])
    cases = sorted(c["case_number_raw"] for c in _of(out, "court_case"))
    assert "29D04-2607-F6-005862" not in cases and len(cases) == 4  # criminal case dropped
    names = [p["raw_name"] for p in _of(out, "party")]
    debtors = sorted(n for n in names if n.startswith("TEST") and "CREDIT" not in n)
    assert debtors[:3] == ["TESTBANKS, ROSE BONITA", "TESTBANKS, TERRY", "TESTFEE, FAY"]
    assert "TESTOSIRIS FUND LLC" in debtors
    js = {j["case_uid"].split(":")[1]: j for j in _of(out, "judgment")}
    assert set(js) == {CC, "29D04-2604-SC-004325"}  # no money: no judgment; no date: none
    assert js["29D04-2604-SC-004325"]["principal"] is None
    assert js["29D04-2604-SC-004325"]["costs"] == Decimal("250.00")
    issues = Counter(i["issue_code"] for i in _of(out, "data_issue"))
    assert issues == Counter({"judgment_index_missing": 4, "judgment_date_missing": 1})
    levels = {d["court_level"] for d in _of(out, "judgment_detail")}
    assert levels == {"circuit", "small_claims"}


def test_index_only_weeks_and_cumulative_indexes() -> None:
    weekly = _index(CC, "TESTDOE, ANN", ADDR, _cell("TESTCREDIT", x=262.0))
    out = _norm([_file("index", [weekly])])
    (j,) = _of(out, "judgment")
    assert j["principal"] is None and j["costs"] is None and j["rate"] is None
    assert [i["issue_code"] for i in _of(out, "data_issue")] == ["judgment_book_missing"]
    (filing,) = _of(out, "judgment_lien_filing")
    assert filing["index_reference"] == "Judgment Docket 2026 p. 1204"
    # a cumulative (annual) index: its rows name the debtors of a book with no weekly index,
    # and its other rows (the previous year's weeks) are dropped
    early = _index("29D04-2501-SC-000001", "TESTOLD, OLD", ADDR, _cell("TESTCREDIT", x=262.0),
                   entered="01/02/2026", signed="01/02/2026", page="0102")  # fmt: skip
    annual = _file("index", [weekly, early], name="annual")
    book = _book(CC, _cell("TESTDOE, ANN"), _cell("TESTCREDIT"))
    out = _norm([_file("book", [book]), annual])
    assert len(_of(out, "judgment")) == 1 and _of(out, "data_issue") == []
    assert [p["raw_name"] for p in _of(out, "party") if p["address_id"]] == ["TESTDOE, ANN"]
    assert _of(_norm([annual]), "judgment") == []
    # the book's creditors are used when the index has none
    bare = _index(CC, "TESTDOE, ANN", ADDR, [])
    out = _norm([_file("book", [book]), _file("index", [bare])])
    assert "TESTCREDIT" in {p["raw_name"] for p in _of(out, "party")}


def test_mortgage_foreclosure_type_and_evictions_kept() -> None:
    mf = _book("29D01-1501-MF-000001", _cell("TESTDOE, ANN"), _cell("TESTBANK"))
    ev = _book("29D04-2606-EV-007358", _cell("TESTTENANT, TED"), _cell("TESTLANDLORD LLC"))
    out = _norm([_file("book", [mf, ev])])
    types = {j["case_uid"].split("-")[2]: j["judgment_type"] for j in _of(out, "judgment")}
    assert types == {"MF": "other", "EV": "money"}


# -- the recorded fixture ---------------------------------------------------------------------
def _fixture() -> list[tuple[str, dict[str, Any]]]:
    (path,) = sorted(FIX.glob("*.json"))
    f = Fetched(SID, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
    return [(r.table, dict(r.row)) for r in HamiltonJudgmentDockets().normalize(f)]


def test_recorded_week_normalizes() -> None:
    out = _fixture()
    counts = Counter(t for t, _ in out)
    js = _of(out, "judgment")
    assert counts["court_case"] == counts["source_record"] == len(js) == 13
    assert counts["judgment_detail"] == counts["judgment_lien_filing"] == len(js)
    # the criminal (F6) entry is dropped; the ORIG and AMND entries of one case are one judgment
    cases = Counter(j["case_uid"] for j in js)
    assert max(cases.values()) == 1
    assert not any("-F6-" in c for c in cases)
    assert {str(j["rate"]) for j in js} == {"0.080000"}
    fees_only = [j for j in js if j["principal"] is None]
    assert [j["costs"] for j in fees_only] == [Decimal("250.00")]
    assert _of(out, "data_issue") == []
    types = Counter(c["case_type"] for c in _of(out, "court_case"))
    assert set(types) <= {"CC", "SC", "EV", "PL", "CT"} and types["EV"] == 1
    debtors = {r["party_id"] for r in _of(out, "case_party") if r["role"] == "debtor"}
    with_address = {p["party_id"] for p in _of(out, "party") if p["address_id"]}
    assert debtors == with_address and len(debtors) == counts["judgment_obligor"]
    levels = Counter(d["court_level"] for d in _of(out, "judgment_detail"))
    assert set(levels) == {"small_claims", "superior"}
    assert all(j["entered_on"] <= date(2026, 9, 26) for j in js)


def test_recorded_fixture_holds_only_pseudonyms() -> None:
    (path,) = sorted(FIX.glob("*.json"))
    data = json.loads(path.read_text())
    marker = re.compile(r"^\s*(?:(?:AKA|DBA|FKA|NKA)\s+)?TESTOWNER [0-9A-F]{6}\b")
    for f in data["files"]:
        for e in f["entries"]:
            for col in ("against", "favor"):
                assert all(marker.match(line[0]) for line in e[col]), (col, e["case"])
            assert all(r.startswith("TESTOWNER") for r in e.get("remarks", []))
            assert all(re.match(r"^\d+ TEST ST\b", a) for a in e.get("address", []))


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    check_contract(HamiltonJudgmentDockets, sorted(FIX.glob("*.json")), empty_db)


# -- fetching, scrubbing, health --------------------------------------------------------------
def _listing(*items: dict[str, Any]) -> bytes:
    return json.dumps(list(items)).encode()


def _dir(path: str) -> dict[str, Any]:
    return {"Name": path.rsplit("/", 1)[-1], "Path": path, "IsDirectory": True,
            "Extension": "", "Created": "/Date(1771352079876)/"}  # fmt: skip


def _pdf_item(path: str, ms: int = 1764900000000) -> dict[str, Any]:
    return {"Name": path.rsplit("/", 1)[-1][:-4], "Path": path, "IsDirectory": False,
            "Extension": ".pdf", "Size": 100, "Created": f"/Date({ms})/",
            "Modified": f"/Date({ms})/"}  # fmt: skip


BOOK_PATH = "Judgment Dockets/2026/2026 1204 Judgment Book(Hamilton County Circuit).pdf"
INDEX_PATH = "Judgment Dockets/2026/2026 1204 Index (Hamilton County Circuit).pdf"
OLD_PATH = "Judgment Dockets/2026/2026 0102 Judgment Book(Hamilton County Circuit).pdf"


class FakeClient:
    def __init__(self, listings: dict[str, bytes], files: dict[str, tuple[int, bytes]]) -> None:
        self.listings, self.files = listings, files
        self.posts: list[str] = []
        self.gets: list[str] = []

    def now(self) -> datetime:
        return AT

    def post_form(self, url: str, fields: dict[str, str]) -> Response:
        self.posts.append(fields["target"])
        body = self.listings.get(fields["target"])
        return Response(url, 200 if body is not None else 500, body or b"", "application/json", AT)

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.gets.append(url)
        status, body = self.files.get(url.rsplit("/documents/", 1)[-1], (404, b""))
        return Response(url, status, body, "application/pdf", AT)


def _site() -> FakeClient:
    listings = {
        "": _listing(_dir("Judgment Dockets"), _dir("Small Claim Judgments")),
        "Judgment Dockets": _listing(_dir("Judgment Dockets/2015"), _dir("Judgment Dockets/2026")),
        "Small Claim Judgments": _listing(_dir("Small Claim Judgments/2016")),
        "Judgment Dockets/2026": _listing(
            _pdf_item(BOOK_PATH),
            _pdf_item(INDEX_PATH),
            _pdf_item(OLD_PATH, 1757400000000),  # older than any poll window below
            _dir("Judgment Dockets/2026/sub"),
        ),
        "Judgment Dockets/2015": _listing(),
    }
    files = {quote(BOOK_PATH): (200, _pdf([_book_2026()])),
             quote(INDEX_PATH): (200, _pdf(_index_2026())),
             quote(OLD_PATH): (200, b"<html>not a pdf</html>")}  # fmt: skip
    return FakeClient(listings, files)


def test_fetch_partitions_scrub_health() -> None:
    site = _site()
    a = HamiltonJudgmentDockets(site)  # type: ignore[arg-type]
    assert list(a.partitions()) == [
        {"folder": "Judgment Dockets/2026"},
        {"folder": "Small Claim Judgments/2016"},
        {"folder": "Judgment Dockets/2015"},
    ]  # newest year first
    f = a.fetch(FetchRequest({"folder": "Judgment Dockets/2026", "match": "1204", "limit": "1"}))
    assert f.request.endswith("?target=Judgment%20Dockets/2026&match=1204&limit=1")
    data = json.loads(f.content)
    assert [x["kind"] for x in data["files"]] == ["index", "book"]  # sorted by path
    book = data["files"][1]
    assert len(book["entries"]) == 1 and book["created"] == "2025-12-05T02:00:00+00:00"
    assert [e["case"] for e in data["files"][0]["entries"]] == ["29C01-2608-CC-010391"]
    everything = json.loads(a.fetch(FetchRequest({"folder": "Judgment Dockets/2026"})).content)
    old, *rest = everything["files"]  # the misnamed non-PDF sorts first
    assert old["error"].startswith("unreadable: ") and "entries" not in old
    assert [x["kind"] for x in rest] == ["index", "book"]
    # a poll reads this and last year's folders, only files changed since poll_days before
    polled = json.loads(a.fetch(FetchRequest({"poll": "2026-01-05T00:00:00+00:00"})).content)
    assert sorted(x["path"] for x in polled["files"]) == sorted([BOOK_PATH, INDEX_PATH])
    assert polled["since"] == "2025-12-01T00:00:00+00:00"
    assert "Judgment Dockets/2015" not in site.posts[-3:]
    with pytest.raises(ValueError, match="folder or poll"):
        a.fetch(FetchRequest({}))
    # scrubbing keeps geometry and the split markers, replaces every name and street
    scrubbed = HamiltonJudgmentDockets.scrub_fixture(f.content)
    text = scrubbed.decode()
    for leak in ("TESTDEBTOR", "TESTCREDITOR", "plus costs", "FARM DR", "TESTAGENT"):
        assert leak not in text, leak
    files = json.loads(scrubbed)["files"]
    idx = files[0]["entries"][0]
    assert idx["against"][1][0].startswith(" AKA TESTOWNER ")
    assert idx["address"][0].endswith(" TEST ST FORTVILLE, IN 46040")
    assert files[1]["entries"][0]["favor"][0][0].endswith(",")
    assert files[1]["entries"][0]["favor"][0][1:] == book["entries"][0]["favor"][0][1:]
    report = a.health()
    assert report.ok and "3 year folders" in report.detail and "Path" in report.shape
    row = a.source_row()
    assert row["terms_summary"].startswith(
        "RESTRICTED[no_commercial_name_address_lists,no_mailing_list] ")  # fmt: skip
    assert row["kind"] == "court" and row["jurisdiction"] == "18057"
    assert by_source_id(SID) is HamiltonJudgmentDockets


def test_fetch_errors_and_unhealthy_site() -> None:
    site = _site()
    site.files.clear()
    a = HamiltonJudgmentDockets(site)  # type: ignore[arg-type]
    data = json.loads(a.fetch(FetchRequest({"folder": "Judgment Dockets/2026"})).content)
    assert {x["error"] for x in data["files"]} == {"HTTP 404"}
    site.files[quote(BOOK_PATH)] = (503, b"")
    with pytest.raises(RuntimeError, match="HTTP 503"):
        a.fetch(FetchRequest({"folder": "Judgment Dockets/2026", "match": "Judgment Book"}))
    with pytest.raises(RuntimeError, match="HTTP 500"):
        a.fetch(FetchRequest({"folder": "Nowhere"}))
    broken = FakeClient({"": _listing(_dir("Judgment Dockets"))}, {})
    report = HamiltonJudgmentDockets(broken).health()  # type: ignore[arg-type]
    assert not report.ok and "Small Claim Judgments" in report.detail
    odd = FakeClient({"": b'{"not": "a list"}'}, {})
    assert not HamiltonJudgmentDockets(odd).health().ok  # type: ignore[arg-type]
    empty = FakeClient({"": _listing(_dir("Judgment Dockets"), _dir("Small Claim Judgments")),
                        "Judgment Dockets": _listing(), "Small Claim Judgments": _listing()},
                       {})  # fmt: skip
    report = HamiltonJudgmentDockets(empty).health()  # type: ignore[arg-type]
    assert not report.ok and report.detail == "no year folders"


def test_config_is_checked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import yaml

    from equity.adapters import in_hamilton_judgments as mod

    raw = yaml.safe_load((mod.CONFIG_DIR / mod.CONFIG).read_text(encoding="utf-8"))
    levels = {"case_types": {"SC": "tiny"}, "courts": {"C": "circuit"}}
    cases: list[tuple[dict[str, Any], str]] = [
        ({"judgment_types": {"MF": "foreclosure"}}, "unknown types"),
        ({"court_levels": levels}, "unknown levels"),
    ]
    for bad, match in cases:
        (tmp_path / "courts_state").mkdir(exist_ok=True)
        (tmp_path / mod.CONFIG).write_text(yaml.safe_dump({**raw, **bad}), encoding="utf-8")
        monkeypatch.setattr(mod, "CONFIG_DIR", tmp_path)
        mod.load_config.cache_clear()
        with pytest.raises(ValueError, match=match):
            mod.load_config()
    mod.load_config.cache_clear()
