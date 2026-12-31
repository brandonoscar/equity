"""Named, dollar-valued tax and sale lists read as config-only lien sources: labelled-block PDFs
(pdf_blocks), PDFs saved with incremental updates, and the recorded fixtures of the configs."""

from __future__ import annotations

import json
import re
import zlib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import liens
from equity.adapters.base import Fetched
from equity.adapters.liens import (
    LIENS_DIR,
    LienConfigError,
    _split_lines,
    all_lien_adapters,
    lien_adapter_for,
    load_lien_config,
    ny_sbl,
    pdf_block_rows,
)
from equity.adapters.pdf_table import Text, page_texts
from equity.adapters.registry import by_source_id

from .test_liens import AT, _cfg, _pdf, _rows_of, _trailed

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"

NOTICE = [
    (38, 760, "Revenue Department will offer for sale at public auction, in Socorro County, x"),
    (38, 748, "DATE: Friday, December 18, 2026"),
    (38, 700, "Item #1"), (131, 700, "Case: 20988"),
    (131, 688, "UPC: 0010030073"),
    (38, 676, "Bidder #_____"), (131, 676, "Account: R000249"),
    (131, 664, "Delinquent Owner: JANE Q DOE, JOHN DOE \\(C/O ROE"),
    (38, 652, "Amount $_____"), (131, 652, "FAMILY\\), TRUSTEE"),  # PDF-escaped parens
    (131, 640, "Simple Description: IN TOWN ON MAIN"),
    (131, 628, "Minimum Bid: $1,300.00"),
    (38, 600, "Item #2"), (131, 600, "Case: 21348"), (185, 600, "REMOVED"),
    (131, 588, "UPC: Z3971J0495"),
    (131, 576, "Delinquent Owner: ACME LLC"),
    (131, 564, "Simple Description: OFF HWY 60"),
    (131, 552, "Minimum Bid: $500.00"),
    (38, 520, "Item #3"), (131, 520, "Case: 21400"),
    (131, 508, "Delinquent Owner: NO BID PRINTED"),
]  # fmt: skip
BLOCKS = {
    "start": "^Item #[0-9]+",
    "min_x": 100,
    "fields": {
        "case": r"Case:\s*([0-9]+)",
        "status": r"Case:\s*[0-9]+\s*(REMOVED)?\s*UPC:",
        "upc": r"UPC:\s*([0-9A-Z]+)",
        "owner": r"Delinquent Owner:\s*(.+?)\s*Simple Description:",
        "minimum_bid": r"Minimum Bid:\s*(\$\s*[0-9][0-9,]*\.[0-9]{2})",
    },
    "doc_fields": {
        "county": r"public auction, in\s+([A-Za-z .-]+?)\s+County\b",
        "sale_date": r"DATE:\s*(?:[A-Za-z]+,\s*)?([A-Za-z]+\s+[0-9]{1,2},\s*[0-9]{4})",
    },
    "require": ["case", "upc", "owner", "minimum_bid"],
}


def test_pdf_blocks_read_one_row_per_labelled_block() -> None:
    """A block runs from its 'Item #' line to the next; the left column is not read, a name
    wrapped onto the next line is kept whole, and a block missing its bid is dropped."""
    rows = pdf_block_rows(_pdf(NOTICE), BLOCKS)
    assert rows[0] == ["case", "status", "upc", "owner", "minimum_bid", "county", "sale_date"]
    assert rows[1:] == [
        ["20988", "", "0010030073", "JANE Q DOE, JOHN DOE (C/O ROE FAMILY), TRUSTEE", "$1,300.00",
         "Socorro", "December 18, 2026"],
        ["21348", "REMOVED", "Z3971J0495", "ACME LLC", "$500.00", "Socorro", "December 18, 2026"],
    ]  # fmt: skip


def test_pdf_block_source_drops_removed_items_and_splits_owners(tmp_path: Path) -> None:
    cfg = _cfg(
        tmp_path, api="pdf", url="https://d.test/a.pdf", header="Item", pdf_blocks=BLOCKS,
        portal=None, dataset=None, released_on=None, state="NM", county_name_field="county",
        skip_rows={"status": "REMOVED"}, text_dates=["sale_date"], date_field="sale_date",
        uid=["county", "case"], amount="minimum_bid", skip_names=["TRUSTEE"],
        parcel={"kind": "pin", "field": "upc"},
        parties=[{"role": "debtor", "name": "owner", "split": ", ", "cut_at": " ("}],
    )  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"a.pdf": _pdf(NOTICE)})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (str(inst["recorded_on"]), str(inst["principal_amount"])) == ("2026-12-18", "1300.00")
    assert inst["jurisdiction"] == "35053"  # Socorro County NM
    assert sorted(r["raw_name"] for t, r in out if t == "party") == ["JANE Q DOE", "JOHN DOE"]
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["35053-0010030073"]


def test_a_later_revision_of_an_object_wins() -> None:
    """A PDF saved with incremental updates (a 'REMOVED' mark added in Acrobat) appends new
    versions of the page and its content; the reader takes the last one, also when it sits in
    an object stream after the plain original."""
    first = _pdf([(131, 700, "Case: 79607")])
    body = zlib.compress(b"BT /F1 1 Tf 10 0 0 10 131 700 Tm (Case: 79607 REMOVED) Tj ET")
    page = b"<</Type/Page/Resources<</Font<</F1 4 0 R>>>>/Contents[9 0 R]>>"
    packed = zlib.compress(b"3 0 " + page)
    update = (b"\n9 0 obj <</Filter/FlateDecode/Length %d>>stream\n%s\nendstream endobj"
              b"\n10 0 obj <</Type/ObjStm/N 1/First 4/Filter/FlateDecode>>stream\n%s\n"
              b"endstream endobj\n%%%%EOF") % (len(body), body, packed)  # fmt: skip
    assert [t.text for t in page_texts(first)] == ["Case: 79607"]
    assert [t.text for t in page_texts(first + update)] == ["Case: 79607 REMOVED"]


def _fixture_rows(source_id: str, at: datetime = AT) -> list[tuple[str, dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out = []
    held = FIX.parent / "held" / source_id  # a source that is held, so not registered
    for path in sorted((held if held.exists() else FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), at, 200, path.read_bytes(), "application/json")
        out += [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
    return out


def test_nm_ptd_auction_fixture() -> None:
    out = _fixture_rows("nm.ptd.tax_auctions")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-12-18"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert {r["jurisdiction"] for r in inst} == {"35053"}
    rows = json.loads(next((FIX / "nm.ptd.tax_auctions").glob("*.json")).read_text())["rows"]
    assert not any(r["status"] == "REMOVED" for r in rows)


def test_mo_saline_tax_sale_reads_wrapped_owners_and_parcels_without_an_address() -> None:
    """Three newspaper columns a page: a name that runs onto the next line is kept whole, and a
    parcel printed with no address keeps its owner and does not take the legal description."""
    cfg = load_lien_config(LIENS_DIR / "mo.saline.tax_sale.yaml")

    def block(x: int, number: str, lines: list[str]) -> list[tuple[int, int, str]]:
        text = [*lines, "2024: $ 10.00", "2025: $ 20.00", "Total Taxes: $ 30.00",
                "TOTAL: $ 1,040.00", "1ST OFFERING"]  # fmt: skip
        return [(x, 700, "Parcel no."), (x + 42, 700, number), (x, 690, "Owner:"),
                (x + 31, 690, text[0]),
                *((x, 680 - 10 * i, line) for i, line in enumerate(text[1:]))]  # fmt: skip

    page = [
        *block(19, "0110000000000001000", ["DOE, JOHN Q &", "JANE", "1 E MAIN ST",
                                           "MARSHALL, MO 65340", "LOT 1 BLK 2"]),
        *block(199, "0110000000000002000", ["ROE, RICHARD", "LOTS 1-2 BLK 3 OT"]),
        *block(379, "0110000000000003000", ["ROE, ANN &", "MARY", "E1/2 PT 10"]),
        (19, 100, "Dated July 6, 2026"),
    ]  # fmt: skip
    head, *rows = pdf_block_rows(_pdf(page), cfg["pdf_blocks"])
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [r["owner"] for r in got] == ["DOE, JOHN Q & JANE", "ROE, RICHARD", "ROE, ANN & MARY"]
    assert [r["mail_street"] for r in got] == ["1 E MAIN ST", "", ""]
    assert {(r["total"], r["dated"]) for r in got} == {("1,040.00", "July 6, 2026")}
    out = _fixture_rows("mo.saline.tax_sale")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 3 and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-07-06"}


def test_mo_pettis_tax_sale_keeps_a_name_that_runs_on_and_leaves_the_description() -> None:
    """No 'Owner:' label: the owner is the line under the parcel number, with the next one only
    when that has no digit (a legal description line has one)."""
    cfg = load_lien_config(LIENS_DIR / "mo.pettis.tax_sale.yaml")
    sale = "at public auction in Pettis County on August 24, 2026, that being the fourth Monday in"
    page = [(19, 740, sale)]
    for x, number, lines in (
        (19, "01 10 20 300 001000", ["DOE, JOHN D", "LOTS 1 & 2 BLK 3", "TEST ADD", "9 N MAIN"]),
        (199, "01 10 20 300 002000", ["ROE, ANN / MARY ROE /", "RICHARD ROE", "LOT 7", "8 E 9TH"]),
    ):
        end = ["2025: $ 10.00", "TOTAL: $ 1,010.00", "2ND OFFERING"]
        text = [f"Parcel No. {number}", *lines, *end]
        page += [(x, 700 - 10 * i, line) for i, line in enumerate(text)]
    head, *rows = pdf_block_rows(_pdf(page), cfg["pdf_blocks"])
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [r["owner"] for r in got] == ["DOE, JOHN D", "ROE, ANN / MARY ROE / RICHARD ROE"]
    assert [r["situs"] for r in got] == ["9 N MAIN", "8 E 9TH"]
    assert {(r["total"], r["sale_date"]) for r in got} == {("1,010.00", "August 24, 2026")}
    inst = [r for t, r in _fixture_rows("mo.pettis.tax_sale") if t == "instrument"]
    assert len(inst) == 3 and {str(r["recorded_on"]) for r in inst} == {"2026-08-24"}


def test_mo_butler_and_macon_tax_sales_read_the_owner_before_the_parcel_number() -> None:
    cfg = load_lien_config(LIENS_DIR / "mo.butler.tax_sale.yaml")
    number, end = "(01-02-03.0-004-005-006.000)", ["SEC: 1 TWN: 2 RNG: 3", "Total Due: $1,010.00"]
    page = [(36, 740, "Dated 23rd"), (90, 740, "day of July 2026")]
    for x, lines in ((36, ["Tract No. 1 1st Adv.", "JOHN DOE", number, "LOT 1 (S 1/2)", *end]),
                     (302, ["Tract No. 2 4th Adv.", "ANN ROE & RICHARD", "ROE", number, *end]),
                     (36, ["Tract No. 3", "ACME LLC " + number, *end])):  # fmt: skip
        top = 700 if lines[0] != "Tract No. 3" else 600
        page += [(x, top - 10 * i, line) for i, line in enumerate(lines)]
    head, *rows = pdf_block_rows(_pdf(page), cfg["pdf_blocks"])
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [(r["tract"], r["advertised"], r["owner"]) for r in got] == [
        ("1", "1st", "JOHN DOE"), ("3", "", "ACME LLC"), ("2", "4th", "ANN ROE & RICHARD ROE"),
    ]  # fmt: skip
    assert {(r["parcel_number"], r["total"], r["dated"]) for r in got} == {
        ("01-02-03.0-004-005-006.000", "1,010.00", "July 23 2026")}  # fmt: skip

    cfg = load_lien_config(LIENS_DIR / "mo.macon.tax_sale.yaml")
    costs = "+ advertising $9.99& certified letter $8.88"
    lines = ["Dated July 13, 2026",
             "1 ACME HOMES, LLC. TAX ID #012345678901234567890. (9 W. MAIN ST.) .E",
             f"1/2 LOT 1.Aggregate total for all years $1,010.00{costs}",
             "DOE, JOHN & ANN-Tax ID # 012345-6789-01234-567890(9 E. 2ND ST.) LOT 1",
             f"Aggregate total for all years $20.00{costs}",
             "ROE, ANN 012345-6789-01234-567891 LOT 2",
             f"Aggregate total for all years $30.00{costs}"]  # fmt: skip
    page = [(27, 700 - 10 * i, line) for i, line in enumerate(lines)]
    head, *rows = pdf_block_rows(_pdf(page), cfg["pdf_blocks"])
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [(r["owner"], r["situs"], r["total"]) for r in got] == [
        ("ACME HOMES, LLC", "9 W. MAIN ST.", "1,010.00"),
        ("DOE, JOHN & ANN", "9 E. 2ND ST.", "20.00"), ("ROE, ANN", "", "30.00"),
    ]  # fmt: skip
    for sid, day in (("mo.butler.tax_sale", "2026-07-23"), ("mo.macon.tax_sale", "2026-07-13")):
        inst = [r for t, r in _fixture_rows(sid) if t == "instrument"]
        assert len(inst) == 3 and {str(r["recorded_on"]) for r in inst} == {day}
        assert {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}


def test_spaced_text_rows_of_a_web_page() -> None:
    """Eddy County ND types its foreclosure list as text spaced with &nbsp;: a description's
    second line joins its row, and headings and city names are not rows."""
    from equity.adapters.liens import html_text_rows

    cfg = load_lien_config(LIENS_DIR / "nd.eddy.tax_foreclosure.yaml")
    gap = "&nbsp; " * 4
    page = f"""<p>PROPERTY{gap}NAME{gap}AMOUNT</p>
    <p>Lot 1, Block 2{gap}JOHN DOE{gap}1,010.00&nbsp;<br>
    Section 9, T1N, R2W</p><p>City of Sample</p><p>Lots 3 &amp; 4{gap}ACME LLC{gap}20.00</p>
    <p>Given on July 14, 2026.</p>"""
    head, *rows = html_text_rows(page.encode(), cfg["html_text_rows"])
    assert head == ["legal", "owner", "amount"]
    assert rows == [["Lot 1, Block 2 Section 9, T1N, R2W", "JOHN DOE", "1,010.00"],
                    ["Lots 3 & 4", "ACME LLC", "20.00"]]  # fmt: skip
    inst = [r for t, r in _fixture_rows("nd.eddy.tax_foreclosure") if t == "instrument"]
    assert len(inst) == 41 and {str(r["recorded_on"]) for r in inst} == {"2026-07-14"}


def test_leavenworth_auction_pages() -> None:
    """One page per parcel: the judgment amount, the owner and the parcel number, each dated by
    the auction day on the title page."""
    cfg = load_lien_config(LIENS_DIR / "ks.leavenworth.tax_sale.yaml")
    lines = ["Auction Date: ", "June 15, 2026", "Cause of Action No.  01",
             "CAMA No: 001 - 02 - 0 - 03 - 04 - 005.00 - 0 Tax ID No: 1 - 00001 "
             "Tax Lien Judgment: $ 1,010.00", "Owner(s) of Record:  JOHN DOE & ANN ROE",
             "Approximate Property Address: 9 MAIN ST SAMPLE 60000", "Legal Description: LOT 1",
             "Cause of Action No.  03",
             "CAMA No: 001-02-0-03-04-006.00-0 Tax ID No: 1 - 00002 Tax Lien Judgment: $ 20.00",
             "Owner(s) of Record:  ACME LLC", "Approximate Property Address: 0 MAIN ST",
             "Legal Description: LOT 2"]  # fmt: skip
    page = [(27, 700 - 10 * i, line) for i, line in enumerate(lines)]
    head, *rows = pdf_block_rows(_pdf(page), cfg["pdf_blocks"])
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [(r["cause"], r["owner"], r["judgment"], r["auction"]) for r in got] == [
        ("01", "JOHN DOE & ANN ROE", "1,010.00", "June 15 2026"),
        ("03", "ACME LLC", "20.00", "June 15 2026"),
    ]  # fmt: skip
    inst = [r for t, r in _fixture_rows("ks.leavenworth.tax_sale") if t == "instrument"]
    assert len(inst) == 11 and {str(r["recorded_on"]) for r in inst} == {"2026-06-15"}


def test_rowspan_cells_fill_the_rows_below() -> None:
    """A taxpayer's rank, tax type and total are printed once over its warrants (rowspan);
    each warrant row gets them, and abbreviated month names read as dates."""
    from equity.adapters.liens import html_tables, table_rows, text_date

    page = b"""<table><tr><th>Rank</th><th>Taxpayer name</th><th>Tax type</th>
    <th>Warrant ID</th><th>Total</th><th>Filed date</th></tr>
    <tr><td rowspan="2">1</td><td>DOE</td><td rowspan="2">Sales</td><td>W1</td>
    <td rowspan="2">9.00</td><td>Sep 30, 2021</td></tr>
    <tr><td>DOE AND/OR ROE</td><td>W2</td><td>Sept. 3, 2020</td></tr>
    <tr><td>2</td><td>ACME INC</td><td>Corporation</td><td>W3</td><td>5.00</td>
    <td>May 23, 2024</td></tr></table>"""
    rows = table_rows(html_tables(page)[0][0])
    assert [(r["rank"], r["taxpayer_name"], r["tax_type"], r["total"]) for r in rows] == [
        ("1", "DOE", "Sales", "9.00"), ("1", "DOE AND/OR ROE", "Sales", "9.00"),
        ("2", "ACME INC", "Corporation", "5.00")]  # fmt: skip
    assert [text_date(r["filed_date"]) for r in rows] == ["2021-09-30", "2020-09-03", "2024-05-23"]


def test_ny_top100_fixtures_hold_only_warrants_before_the_dos_filing_system() -> None:
    for kind in ("individuals", "businesses"):
        out = _fixture_rows(f"ny.dtf.top100_{kind}")
        inst = [r for t, r in out if t == "instrument"]
        assert inst and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
        assert all(str(r["recorded_on"]) < "2025-07-01" for r in inst)
        assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
        assert all(r["jurisdiction"].startswith("36") for r in inst)
        debtors = [r for t, r in out if t == "instrument_party" and r["role"] == "debtor"]
        assert len(debtors) >= len(inst)


def test_pdf_blocks_keep_lines_and_runs_apart_and_join_groups() -> None:
    """run_sep and line_sep keep one owner per line and a value apart from its neighbour; a
    field with several groups ('October' ... '27th' ... '2026') is their space-joined text."""
    lines = [(86, 700, "ASSESSED OWNER\\(S\\): "), (265, 700, "DOE JANE"), (265, 688, "ROE JOHN"),
             (86, 676, "Location: "), (129, 676, "18 LAKE CT 18-2"), (254, 676, "821 square feet"),
             (67, 600, "NOTIFIED THAT ON "), (267, 600, "October"), (78, 588, "27th"),
             (156, 588, "2026")]  # fmt: skip
    spec = {
        "start": r"OWNER\(S\):",
        "run_sep": "|",
        "line_sep": " // ",
        "fields": {
            "owner": r"OWNER\(S\):\s*\|\s*(.+?)\s*//\s*Location:",
            "location": r"Location:\s*\|\s*(.+?)\s*\|\s*[0-9]+ square feet",
        },
        "doc_fields": {"on": r"THAT ON\s*\|\s*([A-Za-z]+)\s*//\s*([0-9]+)th\s*\|\s*([0-9]{4})"},
    }
    rows = pdf_block_rows(_pdf(lines), spec)  # fmt: skip
    assert rows[1:] == [["DOE JANE // ROE JOHN", "18 LAKE CT 18-2", "October 27 2026"]]


def test_pdf_blocks_join_and_repeated_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    """join puts a number printed as runs back together; columns_repeat reads a later page that
    prints no headings by the first page's columns."""
    runs = [
        (50, 700, "NAME", 0),
        (300, 700, "NAME", 0),
        (50, 680, "DOE JANE ", 0),
        (150, 680, "26 ", 0),
        (170, 680, "- 00459", 0),
        (50, 700, "ROE JOHN ", 1),
        (150, 700, "26-00460", 1),
        (300, 700, "POE ANN ", 1),
        (400, 700, "26-00461", 1),
    ]
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: [Text(*r) for r in runs])
    spec = {"columns": "^NAME", "columns_repeat": True, "start": r"[0-9]{5}$", "drop": "^NAME",
            "regions": {"all": [0, 999]},
            "fields": {"name": r"^(.+?) [0-9]{2} ?-",
                       "case": {"region": "all", "pattern": r"([0-9]{2})\s*-\s*([0-9]{5})",
                                "join": "-"}}}  # fmt: skip
    assert pdf_block_rows(b"", spec)[1:] == [
        ["DOE JANE", "26-00459"], ["ROE JOHN", "26-00460"], ["POE ANN", "26-00461"]]  # fmt: skip


def test_boston_tax_taking_fixture() -> None:
    out = _fixture_rows("ma.boston.tax_takings")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 2 and {str(r["recorded_on"]) for r in inst} == {"2026-10-27"}
    assert sorted(str(r["principal_amount"]) for r in inst) == ["3754.53", "7585.24"]
    lots = sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel")
    assert lots == ["25025-35-0100695000", "25025-35-1501313000"]  # MassGIS Boston PROP_ID


def test_dc_tax_lien_sale_fixture_keys_lots_by_ssl() -> None:
    out = _fixture_rows("dc.otr.tax_lien_sale")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-08-18"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "11001-05152611" in lots  # '0515- -2611' -> SSL '0515    2611'


def test_jefferson_tangible_bills_split_the_bill_number_from_the_name() -> None:
    out = _fixture_rows("ky.jefferson.delinquent_tangible_bills")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2025-01-01"}
    assert all(len(r["instrument_number"]) == 13 and r["instrument_number"].isdigit() for r in inst)
    debtors = [r for t, r in out if t == "party" and r["raw_name"].startswith("TESTOWNER")]
    assert len(debtors) == 15
    assert not [r for t, r in out if t == "instrument_parcel"]  # a tangible account, no lot


def test_pdf_blocks_read_newspaper_columns_with_carried_headings() -> None:
    """columns: each 'Prop No.' heading starts a column read top to bottom before the next;
    a carried heading line ('City of ... Ward 01') sets a field for the blocks under it;
    dropped lines are skipped; a line ending in a space runs on into the next (join_wrapped)."""
    lines = [(40, 720, "Prop No. Address"), (300, 720, "Prop No. Address"),
             (40, 710, "City of ALPHA Ward 01"),
             (40, 700, "01000001."), (40, 690, "12 MAIN"), (40, 680, "DOE JANE "),
             (40, 670, "MARIE"), (40, 660, "ROE JOHN"), (40, 650, "Page 1A"),
             (300, 700, "Township of BETA"), (300, 690, "30000000000001"), (300, 680, "5 OAK"),
             (300, 670, "ACME LLC")]  # fmt: skip
    spec = {
        "columns": r"^Prop No\.",
        "start": r"^(?:[0-9]{8}\.|[0-9]{14})$",
        "carry": {"municipality": r"^((?:City|Township) of [A-Z ]+?(?: Ward [0-9]+)?)$"},
        "drop": r"^Prop No\.|^Page [0-9]+A$",
        "run_sep": " ",
        "line_sep": " // ",
        "join_wrapped": True,
        "fields": {
            "pid": r"^(\S+)",
            "address": r"^\S+ // (.+?) // ",
            "parties": r"^\S+ // .+? // (.+)$",
        },
    }
    rows = pdf_block_rows(_pdf(lines), spec)
    assert rows[0] == ["pid", "address", "parties", "municipality"]
    assert rows[1:] == [
        ["01000001.", "12 MAIN", "DOE JANE MARIE // ROE JOHN", "City of ALPHA Ward 01"],
        ["30000000000001", "5 OAK", "ACME LLC", "Township of BETA"],
    ]


def test_pdf_blocks_can_end_at_a_total_line() -> None:
    """end: the owner and unpaid years are printed over the parcel's total line, so a block
    runs from the line after one total to the next; a repeated page heading is not read, and
    lines after the last total (the report's grand totals) are no block."""
    lines = [(40, 750, "Year Fees Total"),
             (40, 700, "TESTOWNER ONE"), (240, 700, "2025"), (500, 700, "10.00"),
             (44, 690, "12 MAIN ST"), (240, 690, "2024"), (500, 690, "5.00"),
             (40, 680, "00-0001"), (200, 680, "Parcel Totals:"), (500, 680, "15.00"),
             (40, 670, "TESTOWNER TWO"), (240, 670, "2025"), (500, 670, "7.00"),
             (40, 660, "00-0002"), (200, 660, "Parcel Totals:"), (500, 660, "7.00"),
             (240, 650, "2025"), (500, 650, "17.00")]  # fmt: skip
    spec = {
        "end": "Parcel Totals:",
        "drop": "^Year",
        "run_sep": " ",
        "line_sep": " // ",
        "regions": {"left": [0, 200]},
        "fields": {
            "owner": {"region": "left", "pattern": r"^(.+?) //"},
            "parcel": r"(\S+) Parcel Totals:",
            "amount": r"Parcel Totals: (\S+)$",
        },
    }
    rows = pdf_block_rows(_pdf(lines), spec)
    assert rows[1:] == [["TESTOWNER ONE", "00-0001", "15.00"], ["TESTOWNER TWO", "00-0002", "7.00"]]
    with pytest.raises(ValueError, match="either start or end"):
        pdf_block_rows(_pdf(lines), {"fields": {"a": "x"}})


def test_pdf_blocks_with_end_start_over_at_a_carry_heading() -> None:
    """The notice text printed above a section heading is not part of the first block."""
    lines = [(40, 700, "NOTICE TO OWNERS"), (40, 690, "DEFAULTED ON JUNE 30, 2019"),
             (40, 680, "TESTOWNER ONE &"), (40, 670, "TWO"), (200, 670, "001-002"),
             (300, 670, "$5.00"), (40, 660, "DEFAULTED ON JUNE 30, 2020"),
             (40, 650, "TESTOWNER THREE"), (200, 650, "001-003"), (300, 650, "$6.00")]  # fmt: skip
    spec = {
        "end": r"\$[0-9.]+$",
        "carry": {"defaulted_on": "DEFAULTED ON (.+)"},
        "regions": {"left": [0, 150]},
        "fields": {"owner": {"region": "left", "pattern": "^(.+)$"}, "apn": r"(\d{3}-\d{3})"},
    }
    assert pdf_block_rows(_pdf(lines), spec)[1:] == [
        ["TESTOWNER ONE & TWO", "001-002", "JUNE 30, 2019"],
        ["TESTOWNER THREE", "001-003", "JUNE 30, 2020"],
    ]


def test_pdf_blocks_take_fixed_column_edges() -> None:
    """columns as a list: the left edges themselves, where names are printed in pieces."""
    lines = [(72, 700, "DOE"), (108, 700, ", JANE"), (252, 700, "10.00"),
             (324, 700, "ROE"), (344, 700, ", JOHN"), (506, 700, "20.00"),
             (72, 690, "ACME LLC"), (252, 690, "30.00")]  # fmt: skip
    spec = {
        "columns": [72, 324],
        "start": r"[0-9]\.[0-9]{2}$",
        "fields": {"name": r"^(.+?)\s*[0-9.]+$", "amount": r"([0-9]+\.[0-9]{2})$"},
    }
    rows = pdf_block_rows(_pdf(lines), spec)
    assert rows[1:] == [["DOE, JANE", "10.00"], ["ACME LLC", "30.00"], ["ROE, JOHN", "20.00"]]


def test_pdf_blocks_close_on_an_end_match_in_fixed_columns() -> None:
    """end: a varying number of owner lines comes above each parcel, and the amount prints
    before or after it (end_spans); columns: two columns no heading marks."""
    lines = [(40, 750, "DOE JANE"), (40, 740, "ROE JOHN"), (40, 730, "01:001:0001 $10.00"),
             (40, 720, "ACME LLC $20.00"), (40, 710, "01:001:0002"),
             (300, 750, "POE ANN"), (300, 740, "02:001:0001 $30.00")]  # fmt: skip
    spec = {
        "columns": [30, 265],
        "end_spans": True,
        "end": r"(?=.*[0-9]{2}:[0-9]{3}:[0-9]{4})(?=.*\$[0-9.]+)",
        "run_sep": " ",
        "fields": {
            "parcel": r"([0-9]{2}:[0-9]{3}:[0-9]{4})",
            "owner": r"^(.*?)\s*(?:\$|[0-9]{2}:)",
            "amount": r"\$([0-9.]+)",
        },
    }
    assert pdf_block_rows(_pdf(lines), spec)[1:] == [
        ["01:001:0001", "DOE JANE ROE JOHN", "10.00"],
        ["01:001:0002", "ACME LLC", "20.00"],
        ["02:001:0001", "POE ANN", "30.00"],
    ]


def test_pdf_blocks_read_fields_from_regions_and_glyph_runs() -> None:
    """regions: a field read from the runs between two x positions only; doc_run_sep: the
    document text joins runs with its own separator (a scanned cover, one run per glyph)."""
    lines = [(40, 750, "D"), (46, 750, "A"), (52, 750, "TED"),
             (40, 700, "SERIAL 000001"), (300, 700, "DOE JANE"), (40, 690, "12 MAIN ST"),
             (300, 690, "ROE JOHN"), (500, 690, "$10.00")]  # fmt: skip
    spec = {
        "start": r"^SERIAL",
        "run_sep": "|",
        "doc_run_sep": "",
        "line_sep": " // ",
        "regions": {"owner": [250, 450], "amounts": [450, 9999]},
        "fields": {
            "serial": r"SERIAL ([0-9]+)",
            "owner": {"region": "owner", "pattern": r"^(.+)$"},
            "total": {"region": "amounts", "pattern": r"(\$[0-9.,]+)"},
        },
        "doc_fields": {"word": r"(DATED)"},
    }
    rows = pdf_block_rows(_pdf(lines), spec)
    assert rows[1:] == [["000001", "DOE JANE // ROE JOHN", "$10.00", "DATED"]]


def test_pdf_blocks_read_a_sideways_fixed_width_report() -> None:
    """rotate: a page printed sideways is turned back (each x is a line); keep_spaces: the
    report's own spacing is kept, so fields can be read by column position."""
    lines = [(100, 500, "  1  DOE  12 MAIN"), (110, 500, "  2  ROE  5 OAK")]
    spec = {
        "rotate": True,
        "keep_spaces": True,
        "start": r"^\s+[0-9]+\s",
        "fields": {"n": r"^\s+([0-9]+)", "owner": r"^.{5}(\S+)", "where": r"^.{10}(.+)$"},
    }
    rows = pdf_block_rows(_pdf(lines), spec)
    assert rows[1:] == [["1", "DOE", "12 MAIN"], ["2", "ROE", "5 OAK"]]
    assert pdf_block_rows(_pdf(lines), spec | {"rotate": "auto"}) == rows


def test_pdf_blocks_read_only_the_pages_asked_for() -> None:
    """pages: a list inside a longer report is read from its own pages; a page whose text does
    not match gives no rows."""
    lines = [(40, 750, "2025 Outstanding"), (120, 750, "Taxes"),
             (40, 700, "DOE JANE"), (300, 700, "10.00")]  # fmt: skip
    spec = {"start": r"[0-9]\.[0-9]{2}$", "run_sep": " ", "pages": "outstanding taxes",
            "fields": {"owner": r"^(.+?) [0-9.]+$", "due": r"([0-9.]+)$"}}  # fmt: skip
    assert pdf_block_rows(_pdf(lines), spec)[1:] == [["DOE JANE", "10.00"]]
    assert pdf_block_rows(_pdf(lines), {**spec, "pages": "tax liens"})[1:] == []


def test_pdf_blocks_join_an_entry_that_runs_on() -> None:
    """runs_on: an entry whose first line has no amount ends on the next line, so its name is
    read whole and the next line is not a row of its own."""
    lines = [(40, 750, "DOE JANE"), (300, 750, "10.00"),
             (40, 730, "ROE RICHARD & ROE"),
             (40, 710, "MARY"), (300, 710, "20.00")]  # fmt: skip
    spec = {"start": r"[0-9]\.[0-9]{2}$", "runs_on": r"^[^0-9]+$", "run_sep": " ",
            "fields": {"owner": r"^(.+?) [0-9.]+$", "due": r"([0-9.]+)$"}}  # fmt: skip
    assert pdf_block_rows(_pdf(lines), spec)[1:] == [
        ["DOE JANE", "10.00"], ["ROE RICHARD & ROE MARY", "20.00"]]  # fmt: skip


def test_erie_in_rem_fixture_links_parcels_by_swis_sbl() -> None:
    out = _fixture_rows("ny.erie.in_rem_delinquent_taxes")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-05-05"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert {r["instrument_number"] for r in inst} >= {"174-000001", "174-000002"}
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "36029-14020010021000020200000000" in lots  # SWIS + SBL + '0000'
    roles = sorted(r["role"] for t, r in out if t == "instrument_party")
    assert roles == ["creditor"] * 15 + ["debtor"] * 15
    assert {r["zip5"] for t, r in out if t == "address"} >= {"14213"}


def test_sedgwick_delinquent_lists_fixtures() -> None:
    re_out = _fixture_rows("ks.sedgwick.delinquent_real_estate")
    inst = [r for t, r in re_out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-08-13"}
    assert all(len(r["instrument_number"]) == 9 for r in inst)  # the tax bill number
    assert not [r for t, r in re_out if t == "instrument_parcel"]  # PIN, not the roll's AIN
    pp_out = _fixture_rows("ks.sedgwick.delinquent_personal_property")
    inst = [r for t, r in pp_out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-10-08"}
    zips = [r["zip5"] for t, r in pp_out if t == "address"]
    assert len(zips) == 15 and all(z and len(z) == 5 for z in zips)  # ZIP+4 cut to 5


def test_north_bergen_tax_sale_fixture() -> None:
    out = _fixture_rows("nj.north_bergen.tax_sale")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2025-11-06"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert "10-61-" in {r["instrument_number"] for r in inst}  # block-lot-(no qualifier)
    assert {r["city"] for t, r in out if t == "address"} == {"NORTH BERGEN"}


def test_wayne_forfeited_property_fixture_names_parties_not_debtors() -> None:
    out = _fixture_rows("mi.wayne.forfeited_property")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2025-12-09"}
    assert {r["principal_amount"] for r in inst} == {None}  # the notice prints no amount
    roles = sorted(r["role"] for t, r in out if t == "instrument_party")
    assert roles == ["creditor"] * 15 + ["other"] * 15
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "26163-30003020031000" in lots and len(lots) == 15


def test_gwinnett_excess_funds_fixture_reads_columns_by_position() -> None:
    out = _fixture_rows("ga.gwinnett.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-11-23"}
    assert "R3003 683-August 2021" in {r["instrument_number"] for r in inst}
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "13135-R3003683" in lots  # ga.gwinnett.parcels TAXPIN 'R3003 683'
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"other"}


def test_excess_funds_rows_are_forced_sales_with_surplus_held() -> None:
    out = _fixture_rows("ga.gwinnett.excess_funds")
    inst = {r["instrument_uid"]: r for t, r in out if t == "instrument"}
    sales = [r for t, r in out if t == "forced_sale"]
    assert len(sales) == len(inst) == 15
    assert {(r["sale_type"], r["status"], r["surplus_holder"], r["surplus_status"])
            for r in sales} == {("tax_deed", "held", "county", "held")}  # fmt: skip
    for s in sales:  # one sale a row: the excess is the row's amount, on the row's lot
        assert s["surplus_amount"] == inst[s["sale_uid"]]["principal_amount"]
        assert s["surplus_claim_deadline"] is None and s["redemption_deadline"] is None
    lots = {r["instrument_uid"]: r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert all(s["parcel_uid"] == lots.get(s["sale_uid"]) for s in sales)


def test_a_surplus_list_needs_a_known_sale_type_and_holder(tmp_path: Path) -> None:
    for bad in ({"sale_type": "auction", "holder": "county"},
                {"sale_type": "tax_deed", "holder": "bank"},
                {"sale_type": "tax_deed", "holder": "clerk", "deadline": "x"}):  # fmt: skip
        with pytest.raises(LienConfigError, match="surplus needs"):
            load_lien_config(_cfg(tmp_path, surplus=bad))


def test_osceola_excess_funds_fixture_reads_regions_and_sale_dates() -> None:
    out = _fixture_rows("fl.osceola.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert len({r["instrument_uid"] for r in inst}) == 25  # deed + certificate
    lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert len(lots) == 25 and all(p.startswith("12097-") for p in lots)
    sales = [r for t, r in out if t == "forced_sale"]
    assert len(sales) == 25 and all(s["held_on"] is not None for s in sales)  # the sale date
    assert {(r["sale_type"], r["surplus_holder"], r["surplus_status"]) for r in sales} == {
        ("tax_deed", "clerk", "held")
    }
    lot_of = {r["instrument_uid"]: r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert all(s["parcel_uid"] == lot_of[s["sale_uid"]] for s in sales)
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"other"}  # the Clerk only


def test_volusia_excess_funds_fixture_and_a_deposit_paid_out(tmp_path: Path) -> None:
    out = _fixture_rows("fl.volusia.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert len({r["instrument_uid"] for r in inst}) == 25  # certificate + date received
    assert not [r for t, r in out if t == "instrument_parcel"]  # no parcel printed
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"], r["surplus_status"]) for r in sales} == {
        ("tax_deed", "clerk", "held")
    }
    paid = [r for t, r in out if t == "instrument_fact" and r["fact"] == "paid_amount"]
    assert paid and all(r["value_num"] > 0 for r in paid)
    # a deposit paid out in full: the amount paid printed, no remaining balance
    path = FIX / "fl.volusia.excess_funds" / "limit-25.json"
    data = json.loads(path.read_text())
    data["rows"] = [{**data["rows"][0], "amount_paid": "970.00", "remaining_balance": None}]
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / "fl.volusia.excess_funds.yaml"))
    body = json.dumps(data).encode()
    fetched = Fetched("fl.volusia.excess_funds", "file:///x", AT, 200, body, "application/json")
    rows = [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
    (sale,) = [r for t, r in rows if t == "forced_sale"]
    assert (sale["surplus_status"], sale["surplus_amount"]) == ("paid", Decimal(0))


def test_dallas_excess_funds_fixture_reads_columns_and_dates() -> None:
    out = _fixture_rows("tx.dallas.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 20 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} >= {"2024-12-03", "2025-01-07"}  # sale dates
    assert len({r["instrument_uid"] for r in inst}) == 20  # case + sale date + excess
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"], r["surplus_status"]) for r in sales} == {
        ("tax_deed", "court_registry", "held")
    }
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"other"}


def test_fort_bend_excess_proceeds_fixture_reads_wrapped_blocks() -> None:
    out = _fixture_rows("tx.fort_bend.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert len({r["instrument_uid"] for r in inst}) == 15  # case + comment
    recs = [r for t, r in out if t == "source_record"]
    assert len(recs) == 15
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {
        ("tax_deed", "court_registry")
    }


def test_tom_green_excess_funds_fixture_reads_case_numbers_by_region() -> None:
    out = _fixture_rows("tx.tom_green.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} >= {"2023-06-19", "2025-03-17"}  # M/D/YY sales
    assert len({r["instrument_uid"] for r in inst}) == 15  # case + sale date + excess
    rows = json.loads((FIX / "tx.tom_green.excess_funds" / "limit-15.json").read_text())["rows"]
    assert rows[0]["case_number"] == "C-20-0109-TAX"  # its runs joined with no space
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"], r["surplus_status"]) for r in sales} == {
        ("tax_deed", "court_registry", "held")
    }


def test_young_excess_proceeds_fixture_reads_the_updated_date() -> None:
    out = _fixture_rows("tx.young.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert len({r["instrument_uid"] for r in inst}) == 15  # T05312 holds two deposits
    rows = json.loads((FIX / "tx.young.excess_proceeds" / "limit-15.json").read_text())["rows"]
    assert {r["updated"] for r in rows} == {"2026-11-02"}  # 'Updated 11/02/2026', split runs
    assert {r["cause_number"] for r in rows} >= {"T04814", "T05312"}
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {
        ("tax_deed", "court_registry")
    }


def test_montague_excess_proceeds_fixture_names_the_defendant() -> None:
    out = _fixture_rows("tx.montague.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len({r["instrument_uid"] for r in inst}) == 6
    assert {(r["doc_type"], str(r["recorded_on"])) for r in inst} == {("OTHER", "2026-11-04")}
    others = {r["party_id"] for t, r in out if t == "instrument_party" and r["role"] == "other"}
    names = {r["raw_name"] for t, r in out if t == "party" and r["party_id"] in others}
    assert sum(n.startswith("TESTOWNER") for n in names) == 6 and not any("VS" in n for n in names)
    assert sum(t == "forced_sale" for t, _ in out) == 6


def test_hopkins_excess_proceeds_fixture_names_the_beneficiary() -> None:
    out = _fixture_rows("tx.hopkins.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len({r["instrument_uid"] for r in inst}) == 3  # two beneficiaries in one case
    assert {(r["doc_type"], str(r["recorded_on"])) for r in inst} == {("OTHER", "2026-11-30")}
    assert sum(r["principal_amount"] for r in inst) == Decimal("3300.75")
    names = {r["raw_name"] for t, r in out if t == "party"}
    assert {"TESTOWNER,ANN", "TESTOWNER,BOB", "TESTOWNER CO LLC"} <= names
    assert sum(t == "forced_sale" for t, _ in out) == 3


def test_matagorda_excess_proceeds_fixture_holds_the_balance_after_withdrawals() -> None:
    out = _fixture_rows("tx.matagorda.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert len({r["instrument_uid"] for r in inst}) == 25
    rows = json.loads((FIX / "tx.matagorda.excess_proceeds" / "limit-25.json").read_text())
    by_cause = {r["cause_number"]: r for r in rows["rows"]}
    # a partial payout: the amount held is the balance printed under the excess
    assert (by_cause["T16,714"]["excess_funds"], by_cause["T16,714"]["amount_held"]) == (
        "$14,315.31", "$13,013.92")  # fmt: skip
    assert by_cause["T16,832"]["sale_date"] is None  # no sale date printed: dated by payment
    held = {r["principal_amount"] for r in inst}
    assert Decimal("13013.92") in held and Decimal("14315.31") not in held
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {
        ("tax_deed", "court_registry")
    }


def test_link_from_pick_latest_takes_the_latest_month(tmp_path: Path) -> None:
    """A page listing one file per month in no date order (this year's months, then last
    year's): pick: latest takes the latest 'Month YYYY' in the link, ignoring links without
    one."""
    from equity.adapters.liens import month_period

    from .test_liens import _client

    cfg = _cfg(tmp_path, api="csv", url="https://d.test/old.csv", portal=None, dataset=None,
               parcel=None, county_fips="48321", released_on=None, date_field="d", uid="n",
               link_from={"page": "https://d.test/clerk", "pick": "latest",
                          "pattern": r"List - ([A-Z][a-z]+ [0-9]{4})\.csv$"},
               parties=[{"role": "other", "name": "n"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    page = (
        b"<a href='/u/List - January 2026.csv'>a</a><a href='/u/List - November 2026.csv'>"
        b"b</a><a href='/u/List - December 2025.csv'>c</a><a href='/u/List - May.csv'>d</a>"
    )
    assert cls(_client({"d.test/clerk": page})).file_url() == (
        "https://d.test/u/List%20-%20November%202026.csv"
    )
    with pytest.raises(LienConfigError, match="no link"):
        cls(_client({"d.test/clerk": b"<a href='/u/List - May.csv'>d</a>"})).file_url()
    assert str(month_period("Nov 2026")) == "2026-11-01" and month_period("May") is None


def test_clayton_excess_funds_fixture_reads_short_dates_and_parcels() -> None:
    out = _fixture_rows("ga.clayton.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert all(str(r["recorded_on"])[:2] == "20" for r in inst)  # M/D/YY sale dates -> 20YY
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "13063-05015017010" in lots  # ga.clayton.parcels PARCELID '05015 017010'
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_sacramento_excess_proceeds_fixture_reads_apn_blocks() -> None:
    out = _fixture_rows("ca.sacramento.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 3 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-02-23"}  # the auction date
    assert sorted(r["principal_amount"] for r in inst)[-1] == Decimal("245602.22")
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert len(lots) == 3
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_worcester_excess_proceeds_fixture_links_sdat_accounts() -> None:
    out = _fixture_rows("md.worcester.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["recorded_on"] is not None for r in inst)  # 'May 14,2021' reads too
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert len(lots) == 15 and all(p.startswith("24047-23") and len(p) == 16 for p in lots)
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {
        ("tax_lien_certificate", "county")
    }


def test_pasco_tax_deed_surplus_fixture_reads_the_last_tab() -> None:
    out = _fixture_rows("fl.pasco.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "12101-1625170100162000050" in lots  # '16-25-17-0100-16200-0050', dashes removed
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "clerk")}


def test_clarke_excess_funds_fixture_holds_the_unclaimed_balance() -> None:
    out = _fixture_rows("ga.clarke.excess_funds")
    inst = {r["instrument_uid"]: r for t, r in out if t == "instrument"}
    assert len(inst) == 15 and {r["doc_type"] for r in inst.values()} == {"OTHER"}
    recs = [r for t, r in out if t == "source_record"]
    amounts = {r["principal_amount"] for r in inst.values()}
    assert Decimal("4144.19") in amounts  # excess 8,288.38 less 4,144.19 claimed
    assert len(recs) == 15
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "13059-172B3B006A" in lots  # '... / 172B3 B006A' = ga.clarke.parcels PARCEL_NO


def test_douglas_excess_funds_reads_only_unclaimed_sales() -> None:
    out = _fixture_rows("ga.douglas.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"OTHER"}
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["surplus_status"], r["surplus_holder"]) for r in sales} == {("held", "county")}
    assert all(r["winning_bid"] >= r["surplus_amount"] > 0 for r in sales)


def test_rockdale_keeps_only_the_selected_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    """The county's workbook also prints taxpayers' e-mails and phones: they are never stored."""
    adapter = lien_adapter_for(load_lien_config(LIENS_DIR / "ga.rockdale.delinquent_taxes.yaml"))()
    head = [*adapter.config["select"], "linkedcustomeremail", "linkedcustomerphone", "notes"]
    row = ["5001", "Real Property", "2026", "", "TESTOWNER", "10.00", "0", "10.00"]
    row += ["a@b", "5", "note"]
    monkeypatch.setattr("equity.adapters.liens.xlsx_table", lambda _content, _sheet: [head, row])
    (out,) = adapter._file_rows(b"")
    assert list(out) == adapter.config["select"] and out["total_amt"] == "10.00"


def test_forsyth_excess_funds_fixture_names_the_owner_as_a_possible_claimant() -> None:
    out = _fixture_rows("ga.forsyth.excess_funds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 14 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert sum(r["principal_amount"] for r in inst) == Decimal("408220.25")
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}
    assert "debtor" not in {r["role"] for t, r in out if t == "instrument_party"}


def test_stanislaus_excess_proceeds_fixture_keeps_sold_parcels_with_excess() -> None:
    out = _fixture_rows("ca.stanislaus.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 6 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-05-20"}  # 'MAY 18 - MAY 20, 2026'
    assert sum(r["principal_amount"] for r in inst) == Decimal("699444.78")  # the list's total
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "06099-021-089-043-000" in lots
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_fresno_excess_proceeds_fixture_splits_the_merged_amounts() -> None:
    out = _fixture_rows("ca.fresno.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 14 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-09-11"}  # 'SEPTEMBER 10-11, 2026'
    first = next(r for r in inst if r["principal_amount"] == Decimal("39815.12"))
    assert first["consideration"] == Decimal("47100.00")  # '47,100.0039,815.12' split
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "06019-418-161-06S" in lots  # a lettered APN
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_kitsap_surplus_fixture_keeps_open_balances_only() -> None:
    out = _fixture_rows("wa.kitsap.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["principal_amount"] > 0 for r in inst)  # paid-out rows (0.00) skipped
    assert all(str(r["recorded_on"]) >= "2019-01-01" for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "53035-022302-1-061-2009" in lots
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_king_excess_funds_fixture_reads_a_foreclosure_year() -> None:
    out = _fixture_rows("wa.king.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 5 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert {str(r["recorded_on"]) for r in inst} == {"2024-09-18", "2024-09-25"}
    assert max(r["principal_amount"] for r in inst) == Decimal("479954.14")  # '$ 479,954.14'
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "53033-1471700990" in lots  # major and minor, ten digits
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_indiana_sheriff_sale_lists_write_forced_sales() -> None:
    """Each sale on the Morgan and Grant County IN lists is also a forced_sale: dated the sale
    date as printed, cancelled where the list prints it, the judgment left on the instrument
    it names (sale_uid = foreclosed_uid = the instrument), nothing the lists do not print."""
    for sid, sale_type, cancelled in (("in.morgan.sheriff_sales", "mortgage_judicial", 5),
                                      ("in.grant.sheriff_sales", "other", 0)):  # fmt: skip
        assert lien_adapter_for(load_lien_config(LIENS_DIR / f"{sid}.yaml")).adapter_version == "2"
        out = _fixture_rows(sid)
        inst = {r["instrument_uid"]: r for t, r in out if t == "instrument"}
        sales = [r for t, r in out if t == "forced_sale"]
        assert len(sales) == len(inst) > 0
        assert {r["sale_type"] for r in sales} == {sale_type}
        assert sum(r["status"] == "cancelled" for r in sales) == cancelled
        assert {r["status"] for r in sales} <= {"cancelled", "scheduled"}
        for s in sales:
            lien = inst[s["sale_uid"]]
            assert s["foreclosed_uid"] == s["sale_uid"] and lien["doc_type"] == "EXECUTION"
            assert s["scheduled_on"] == lien["recorded_on"] and lien["principal_amount"] > 0
            assert s["held_on"] is s["opening_bid"] is s["case_uid"] is s["parcel_uid"] is None
            assert s["surplus_amount"] is s["surplus_holder"] is s["winning_bid"] is None
    rows = json.loads((FIX / "in.morgan.sheriff_sales" / "file-all.json").read_text())["rows"]
    assert sum(r["sale_note"] == "CANCELLED" for r in rows) == 5


def test_a_sale_list_status_map_latest_date_and_disagreement(tmp_path: Path) -> None:
    sale = {"sale_type": "sheriff_execution", "date": "sold",
            "status": {"field": "note", "map": {"CANCEL": "cancelled", "^RESET": "postponed"},
                       "default": "scheduled"}}  # fmt: skip
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/s.csv", portal=None, dataset=None,
               parcel=None, county_fips="18053", state="IN", released_on=None,
               date_field="sold", uid="key", amount="due", forced_sale=sale,
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls.adapter_version == "1"  # no adapter_version in the config
    rows = [
        {"key": "a", "owner": "TESTOWNER A", "sold": "2027-01-26", "due": "10", "note": None},
        {"key": "b", "owner": "TESTOWNER B", "sold": "2027-01-26", "due": "20",
         "note": "Cancelled"},
        {"key": "c", "owner": "TESTOWNER C", "sold": "2026-09-30", "due": "30",
         "note": "RESET TO 1/26/2027"},
        {"key": "c", "owner": "TESTOWNER C", "sold": "2027-01-26", "due": "30", "note": None},
    ]  # fmt: skip
    fetched = Fetched(cls.source_id, "https://d.test/s.csv", AT, 200,
                      json.dumps({"rows": rows}).encode(), "application/json")  # fmt: skip
    out = [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
    inst = {r["instrument_uid"]: r["instrument_number"] for t, r in out if t == "instrument"}
    got = {inst[r["sale_uid"]]: (r["status"], str(r["scheduled_on"]))
           for t, r in out if t == "forced_sale"}  # fmt: skip
    assert got == {"a": ("scheduled", "2027-01-26"), "b": ("cancelled", "2027-01-26"),
                   "c": ("unknown", "2027-01-26")}  # fmt: skip
    for bad in (
        {**sale, "sale_type": "auction"},
        {**sale, "date": None},
        {**sale, "status": {"field": "note", "default": "pending"}},
        {**sale, "status": {"field": "note", "map": {"X": "sold"}, "default": "held"}},
        {**sale, "status": {"field": "note", "map": {"(": "held"}, "default": "held"}},
    ):
        with pytest.raises(LienConfigError, match="forced_sale"):
            load_lien_config(_cfg(tmp_path, forced_sale=bad))
    with pytest.raises(LienConfigError, match="forced_sale"):
        load_lien_config(
            _cfg(tmp_path, forced_sale=sale, surplus={"sale_type": "tax_deed", "holder": "county"})
        )


def test_california_and_nevada_default_lists_fixtures() -> None:
    want = {
        "ca.santa_cruz.delinquent_taxes": ("06087-005-053-28", "2023-07-01"),
        "ca.santa_cruz.impending_power_to_sell": ("06087-002-311-08", "2026-07-01"),
        "nv.nye.delinquent_taxes": ("32023-021-211-01", "2026-05-13"),
        "ca.shasta.defaulted_tax": ("06089-042330008000", "2026-07-01"),
        "ca.san_luis_obispo.defaulted_tax": ("06079-001-106-003", "2025-07-01"),
    }
    for sid, (lot, day) in want.items():
        out = _fixture_rows(sid)
        inst = [r for t, r in out if t == "instrument"]
        assert len(inst) == 8 and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}, sid
        assert {str(r["recorded_on"]) for r in inst} == {day}
        assert all(r["principal_amount"] > 0 for r in inst)
        assert lot in {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}


def test_shasta_excess_proceeds_fixture() -> None:
    out = _fixture_rows("ca.shasta.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 8 and {r["doc_type"] for r in inst} == {"OTHER"}
    assert all(r["consideration"] >= r["principal_amount"] > 0 for r in inst)
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["surplus_holder"]) for r in sales} == {("tax_deed", "county")}


def test_lincoln_excess_proceeds_fixture() -> None:
    out = _fixture_rows("nv.lincoln.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 4 and {str(r["recorded_on"]) for r in inst} == {"2026-04-29"}
    assert {r["surplus_holder"] for t, r in out if t == "forced_sale"} == {"county"}
    assert sorted({r["role"] for t, r in out if t == "instrument_party"}) == ["creditor", "other"]


def test_shasta_auction_list_is_scheduled_sales_not_debts() -> None:
    out = _fixture_rows("ca.shasta.tax_auction")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 8 and {r["doc_type"] for r in inst} == {"NOTICE_OF_SALE"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-12-17"}
    assert all(r["principal_amount"] is None for r in inst)  # a minimum bid is not a debt
    sales = [r for t, r in out if t == "forced_sale"]
    assert {(r["sale_type"], r["status"], str(r["scheduled_on"])) for r in sales} == {
        ("tax_deed", "scheduled", "2027-02-26")}  # fmt: skip


def test_lake_ca_sale_and_default_lists() -> None:
    out = _fixture_rows("ca.lake.tax_auction")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and {r["doc_type"] for r in inst} == {"NOTICE_OF_SALE"}
    assert all(r["principal_amount"] is None for r in inst)  # a minimum bid is not a debt
    assert {str(r["scheduled_on"]) for t, r in out if t == "forced_sale"} == {"2027-02-19"}
    out = _fixture_rows("ca.lake.defaulted_tax")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and all(r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} == {"2021-09-01"}
    assert sum(r["role"] == "debtor" for t, r in out if t == "instrument_party") == 25


def test_sierra_power_to_sell_gives_no_debtor() -> None:
    out = _fixture_rows("ca.sierra.impending_power_to_sell")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 10 and str(sum(r["principal_amount"] for r in inst)) == "23459.54"
    assert {str(r["recorded_on"]) for r in inst} == {"2026-07-01"}
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"creditor"}


def test_tehama_power_to_sell_keys_lots_as_the_parcel_layer_does() -> None:
    out = _fixture_rows("ca.tehama.defaulted_tax")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 25 and all(r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} == {"2025-07-01"}
    lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert all(re.fullmatch(r"06103-\d{3}-\d{3}-\d{3}-\d{3}", u) for u in lots)


def test_ca_water_boards_penalties_keep_what_was_paid() -> None:
    """Adopted orders only; a historical one is released on the day it became historical, and
    a 'NaN' cell (the file's blank) is neither a name, an address nor an amount."""
    out = _fixture_rows("ca.waterboards.acl_penalties")
    orders = [r for t, r in out if t == "instrument" and r["doc_type"] == "COURT_ORDER"]
    assert len(orders) == 25 and all(r["principal_amount"] > 0 for r in orders)
    assert min(str(r["recorded_on"]) for r in orders) > "2016-12-10"
    releases = [r for t, r in out if t == "instrument" and r["doc_type"] == "RELEASE"]
    assert 0 < len(releases) < len(orders)
    assert "paid_amount" in {r["fact"] for t, r in out if t == "instrument_fact"}
    assert not any(str(r.get("name_raw")).upper() == "NAN" for t, r in out if t == "party")


def test_nye_excess_proceeds_fixture() -> None:
    out = _fixture_rows("nv.nye.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and all(r["consideration"] >= r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} == {"2026-06-10"}
    assert {r["surplus_holder"] for t, r in out if t == "forced_sale"} == {"county"}


def test_nye_2025_excess_lists_print_a_minimum_bid_not_a_price() -> None:
    want = {"2025_07": (6, "2025-08-11", "3095.17"), "2025_10": (4, "2025-11-19", "14830.02")}
    for tag, (n, day, total) in want.items():
        out = _fixture_rows(f"nv.nye.excess_proceeds_{tag}")
        inst = [r for t, r in out if t == "instrument"]
        assert len(inst) == n and str(sum(r["principal_amount"] for r in inst)) == total
        assert {str(r["recorded_on"]) for r in inst} == {day}
        assert all(r["consideration"] is None for r in inst)


def test_inyo_auction_list_keeps_no_half_read_names() -> None:
    # read after the list date: an event dated later than the read is not stored
    out = _fixture_rows("ca.inyo.tax_auction", datetime(2026, 12, 23, tzinfo=UTC))
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 8 and {r["doc_type"] for r in inst} == {"NOTICE_OF_SALE"}
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"creditor"}
    assert {r["status_raw"] for t, r in out if t == "tax_sale_event"} == {"delinquent", "offered"}


def test_san_diego_tax_sale_reports_fixtures() -> None:
    """One record of several lines per parcel; only sold ones, each with its recorded deed."""
    out = _fixture_rows("ca.san_diego.tax_deeds")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"DEED"}
    assert all(r["consideration"] > 0 and r["principal_amount"] is None for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert roles.count("grantor") == roles.count("grantee") == len(inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert all(re.fullmatch(r"06073-[0-9]{10}", lot) for lot in lots)
    out = _fixture_rows("ca.san_diego.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and all(r["consideration"] > r["principal_amount"] > 0 for r in inst)
    assert {r["surplus_holder"] for t, r in out if t == "forced_sale"} == {"county"}


def test_orange_lists_fixtures() -> None:
    """Two panels side by side, APNs read with spaces; a results page with two-digit years."""
    out = _fixture_rows("ca.orange.impending_power_to_sell")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-07-01"}
    assert all(r["principal_amount"] > 0 for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert lots and all(re.fullmatch(r"06059-[0-9]{3}-[0-9]{3}-[0-9]{2}", lot) for lot in lots)
    out = _fixture_rows("ca.orange.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 8 and {str(r["recorded_on"]) for r in inst} == {"2025-07-08"}
    assert all(r["consideration"] > r["principal_amount"] > 0 for r in inst)


def test_clark_excess_proceeds_fixture() -> None:
    """A JSON list: the 0.00 rows are skipped, the former owner is the creditor."""
    out = _fixture_rows("nv.clark.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 8 and {str(r["recorded_on"]) for r in inst} == {"2026-06-04"}
    assert all(r["consideration"] > r["principal_amount"] > 0 for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert all(re.fullmatch(r"32003-[0-9]{11}", lot) for lot in lots)


def test_lander_excess_proceeds_fixture() -> None:
    """One deed-recorded date above the table; parcels with an excess of 0 are left out."""
    out = _fixture_rows("nv.lander.excess_proceeds")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and all(r["consideration"] > r["principal_amount"] > 0 for r in inst)
    assert {str(r["recorded_on"]) for r in inst} == {"2026-09-23"}
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert all(re.fullmatch(r"32015-[0-9]{3}-[0-9]{3}-[0-9]{2}", lot) for lot in lots)
    assert {r["surplus_holder"] for t, r in out if t == "forced_sale"} == {"county"}


def test_carroll_surplus_dates_by_transfer_when_no_sale_date_is_printed() -> None:
    out = _fixture_rows("md.carroll.surplus_funds")
    dates = {str(r["recorded_on"]) for t, r in out if t == "instrument"}
    assert {"1972-05-05", "1982-12-15"} <= dates  # a sale date; a row with only a transfer date
    uids = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert "24013-0702180300" in uids and all(len(u) == 16 for u in uids)


def test_pdf_blocks_with_fixed_column_edges_and_unwrapped_names() -> None:
    page = [
        (30, 700, "DOE JOHN &"), (140, 700, "01.027 - Lot 1"), (340, 700, "$10.00"),
        (30, 690, "DOE JANE"), (140, 690, "Block 2"),
        (30, 680, "1 MAIN ST"),
        (410, 700, "ACME LLC"), (520, 700, "02.027 - Lot 9"), (720, 700, "$20.00"),
        (410, 690, "2 OAK ST"),
    ]  # fmt: skip
    spec = {
        "column_edges": [24, 400],
        "start": r"[0-9]{2}\.[0-9]{3} -",
        "line_sep": " // ",
        "regions": {"who": [0, 100], "what": [100, 260], "total": [300, 376]},
        "fields": {
            "owner": {"region": "who", "pattern": "^(.+?) // [0-9]", "unwrap": True},
            "lot": {"region": "what", "pattern": "^(.+)$"},
            "due": {"region": "total", "pattern": r"(\$[0-9.]+)"},
        },
    }
    assert pdf_block_rows(_pdf(page), spec)[1:] == [
        ["DOE JOHN & DOE JANE", "01.027 - Lot 1 // Block 2", "$10.00"],
        ["ACME LLC", "02.027 - Lot 9", "$20.00"],
    ]


def test_pdf_blocks_word_gap_joins_the_pieces_of_a_word() -> None:
    runs = [
        Text(41, 700, "0", 0, 44), Text(44, 700, "1-02", 0, 60),
        Text(80, 700, "ACM", 0, 90), Text(90.2, 700, "E", 0, 93), Text(95, 700, "LLC", 0, 104),
    ]  # fmt: skip
    spec = {
        "column_edges": [36], "word_gap": 0.8, "start": "^[0-9]{2}-",
        "regions": {"pin": [0, 42], "who": [42, 150]},
        "fields": {"pin": {"region": "pin", "pattern": "(.+)"},
                   "who": {"region": "who", "pattern": "(.+)"}},
    }  # fmt: skip
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("equity.adapters.liens.page_texts", lambda pdf, advance=False: runs)
        assert pdf_block_rows(b"", spec)[1:] == [["01-02", "ACME LLC"]]


def test_a_source_of_several_files_loads_one_partition_per_file() -> None:
    cfg = load_lien_config(LIENS_DIR / "il.lake.delinquent_taxes_townships.yaml")
    adapter = lien_adapter_for(cfg)()
    parts = [dict(p) for p in adapter.partitions()]
    assert parts == [{"file": k} for k in cfg["files"]] and len(parts) == 9
    assert [adapter.file_url(p["file"]) for p in parts] == list(cfg["files"].values())


def test_goodhue_mn_blocks_keep_the_taxpayer_and_the_contract_buyer_apart() -> None:
    lines = [
        "CITY OF ANYTOWN",
        "DOE JOHN A55.100.01002025$12.00",
        "PRIMARY TAXPAYER: ROE MARY",
        "CONTRACT: POE EDGAR55.100.02002025$1,234.56",
    ]
    # the parcel number's last part and the tax year are printed with no space between them
    runs = [Text(40, 700 - 12 * i, ln, 0) for i, ln in enumerate(lines)]
    spec = load_lien_config(LIENS_DIR / "mn.goodhue.delinquent_taxes.yaml")["pdf_blocks"]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("equity.adapters.liens.page_texts", lambda pdf, advance=False: runs)
        head, *rows = pdf_block_rows(b"", spec)
    got = [dict(zip(head, r, strict=True)) for r in rows]
    assert [(r["taxpayer"], r["contract_buyer"], r["parcel_number"], r["amount_due"])
            for r in got] == [
        ("DOE JOHN A", "", "55.100.0100", "$12.00"),
        ("ROE MARY", "POE EDGAR", "55.100.0200", "$1,234.56"),
    ]  # fmt: skip


def test_johnson_ia_blocks_take_parcels_and_mobile_homes() -> None:
    cfg = load_lien_config(LIENS_DIR / "ia.johnson.delinquent_taxes.yaml")
    lines = [
        (3, 700, "DOE, JOHN A 1208201001"),
        (3, 690, "7\\)  SEC 8-79-8 AS DESC IN"),
        (3, 680, "BK 180 PG 5871"), (60, 680, "......"), (150, 680, "$12.00"),
        (3, 670, "ROE, MARY 1A2345"),
        (3, 660, "9\\)  ROE 1994 MAKE #52XX00001"),
        (3, 650, "WH 310"), (60, 650, "......"), (150, 650, "$81.00"),
    ]  # fmt: skip
    head, *rows = pdf_block_rows(_pdf(lines), cfg["pdf_blocks"])
    got = [{k: r[head.index(k)] for k in ("owner", "account", "parcel_number", "amount_due")}
           for r in rows]  # fmt: skip
    assert got == [
        {"owner": "DOE, JOHN A", "account": "1208201001", "parcel_number": "1208201001",
         "amount_due": "$12.00"},
        {"owner": "ROE, MARY", "account": "1A2345", "parcel_number": "", "amount_due": "$81.00"},
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("source_id", "day", "others"),
    [
        ("ia.benton.delinquent_taxes", "2026-06-15", 0),
        ("ia.buchanan.delinquent_taxes", "2026-06-15", 0),
        ("ia.buena_vista.delinquent_taxes", "2026-06-15", 0),
        ("ia.dallas.delinquent_taxes", "2026-06-15", 0),
        ("ia.des_moines.delinquent_taxes", "2026-06-15", 0),
        ("ia.louisa.delinquent_taxes", "2026-06-15", 0),
        ("ia.monona.delinquent_taxes", "2026-06-15", 0),
        ("ia.dubuque.delinquent_taxes", "2026-06-15", 0),
        ("ia.johnson.delinquent_taxes", "2026-06-15", 0),
        ("mn.brown.delinquent_taxes", "2026-02-17", 0),
        ("mn.carlton.delinquent_taxes", "2026-03-06", 0),
        ("mn.chippewa.delinquent_taxes", "2026-01-09", 0),
        ("il.dekalb.tax_judgments", "2025-10-27", 0),
        ("il.jefferson.tax_sale_certificates", "2025-12-09", 0),
        ("il.kane.tax_judgments", "2025-10-27", 0),
        ("il.ogle.tax_judgments", "2024-10-29", 0),
        ("mn.koochiching.delinquent_taxes", "2026-03-11", 0),
        ("mn.norman.delinquent_taxes", "2026-01-05", 0),
        ("wi.sawyer.in_rem_tax_liens", "2026-04-28", 0),
        ("il.crawford.delinquent_taxes", "2024-11-07", 0),
        ("ia.woodbury.delinquent_taxes", "2026-06-15", 0),
        ("il.lake.delinquent_taxes", "2026-11-13", 0),
        ("il.lake.delinquent_taxes_townships", "2026-11-13", 0),
        ("il.rock_island.delinquent_taxes", "2024-12-31", 0),
        ("mn.goodhue.delinquent_taxes", "2026-03-02", 0),
        ("mn.washington.delinquent_taxes", "2026-03-25", 2),
    ],
)
def test_midwest_delinquent_tax_fixtures(source_id: str, day: str, others: int) -> None:
    out = _fixture_rows(source_id)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {day}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert (roles.count("debtor"), roles.count("creditor"), roles.count("other")) == (
        15,
        15,
        others,
    )
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert len(lots) == 15 and all("." not in u for u in lots)


def test_madison_il_tax_sale_certificates_fixture() -> None:
    """The owner is the debtor, the certificate's buyer the creditor; the sale is an event."""
    out = _fixture_rows("il.madison.tax_sale_certificates")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-02-17"}
    assert all(r["principal_amount"] > 0 and r["doc_type"] == "TAX_LIEN_STATE" for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert (roles.count("debtor"), roles.count("creditor"), len(roles)) == (15, 15, 30)
    pins = {str(r["parcel_uid"]) for t, r in out if t == "instrument_parcel"}
    assert len(pins) == 15 and all(p.startswith("17119-") and len(p) in (27, 31) for p in pins)


def test_pdf_page_contents_can_be_a_reference_to_an_array_of_streams() -> None:
    first, second = (zlib.compress(b"BT /F1 1 Tf 10 0 0 10 50 %d Tm (%s) Tj ET" % (y, text))
                     for y, text in ((700, b"ACME LLC"), (690, b"$5.00")))  # fmt: skip
    stream = b"%d 0 obj <</Filter/FlateDecode/Length %d>>stream\n%s\nendstream endobj\n"
    pdf = (b"%PDF-1.4\n1 0 obj <</Type/Page/Contents 2 0 R>> endobj\n2 0 obj [3 0 R 4 0 R] endobj\n"
           + stream % (3, len(first), first) + stream % (4, len(second), second))  # fmt: skip
    assert [t.text for t in page_texts(pdf)] == ["ACME LLC", "$5.00"]


def test_minnesota_revoked_sales_tax_permits_fixture() -> None:
    out = _fixture_rows("mn.dor.revoked_sales_tax_permits")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-12-01"}
    assert all(r["principal_amount"] > 0 and r["doc_type"] == "TAX_LIEN_STATE" for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert (roles.count("debtor"), roles.count("creditor"), len(roles)) == (15, 15, 30)


@pytest.mark.parametrize(
    ("source_id", "day", "creditors"),
    [
        ("il.bond.tax_sale_certificates", "2025-11-21", 15),
        ("il.boone.tax_sale_certificates", "2025-10-30", 0),
        ("il.stclair.tax_sale_certificates", "2026-11-06", 0),
    ],
)
def test_illinois_certificates_name_no_owner(source_id: str, day: str, creditors: int) -> None:
    out = _fixture_rows(source_id)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {day}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert roles == ["creditor"] * creditors
    assert len([r for t, r in out if t == "tax_sale_event"]) == 15


def test_franklin_il_tax_sale_certificates_fixture() -> None:
    """The owner is the debtor; the buyers are headings and are not read."""
    out = _fixture_rows("il.franklin.tax_sale_certificates")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2025-12-22"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    assert [r["role"] for t, r in out if t == "instrument_party"] == ["debtor"] * 15
    assert len([r for t, r in out if t == "tax_sale_event"]) == 15


def test_indiana_tax_sale_ads_fixture() -> None:
    """Henry County prints its own parcel number: no lot; an owner only where it cuts cleanly."""
    out = _fixture_rows("in.county_sites.tax_sale_ads")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and len({r["recorded_on"] for r in inst}) == 1
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert roles.count("creditor") == 15 and 0 < roles.count("debtor") <= 15
    assert not [r for t, r in out if t == "instrument_parcel"]


def test_pdf_blocks_last_line_keeps_a_two_line_name_whole() -> None:
    """last_line: a record begins only after another's last line, dropped heading or not."""
    spec = {
        "start": "^[A-Z]",
        "last_line": r"^\d+ \$",
        "drop": "^LIST",
        "line_sep": " // ",
        "fields": {"owner": r"^(.*?) // \d+ \$", "amount": r"(\$[\d.]+)$"},
    }
    text = [
        "NOTICE",
        "9 $9.00",
        "OWNER ONE",
        "& OWNER",
        "TWO",
        "1 $1.00",
        "OWNER",
        "LIST",
        "2 $2.00",
    ]
    lines = [(72.0, 700.0 - 20 * i, s) for i, s in enumerate(text)]
    assert pdf_block_rows(_pdf(lines), spec) == [
        ["owner", "amount"],
        ["OWNER ONE // & OWNER // TWO", "$1.00"],
        ["OWNER", "$2.00"],
    ]


def test_burnett_wi_delinquent_parcels_fixture() -> None:
    """Burnett prints the tax parcel id, not the state layer's PARCELID: no lot is written."""
    out = _fixture_rows("wi.burnett.delinquent_taxes")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-11-03"}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    roles = [r["role"] for t, r in out if t == "instrument_party"]
    assert roles.count("creditor") == 15 and roles.count("debtor") >= 15
    assert not [r for t, r in out if t == "instrument_parcel"]


def test_minot_nd_special_assessments_are_unbilled_balances_on_the_county_pin() -> None:
    out = _fixture_rows("nd.minot.special_assessments")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"STATUTORY_LIEN"}
    assert all(r["principal_amount"] for r in inst)
    pins = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert len(pins) == len(inst) and all(p.startswith("38101-MI") and "." not in p for p in pins)
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"creditor"}


@pytest.mark.parametrize(
    ("source_id", "county", "listed", "doc_type"),
    [
        ("al.macon.tax_lien_auction_2026", "01087", "2026-05-12", "TAX_LIEN_STATE"),
        ("ga.clayton.tax_sale_2026", "13063", "2026-09-01", "TAX_LIEN_STATE"),
        ("ga.clayton.tax_sale_2026_06", "13063", "2026-06-02", "TAX_LIEN_STATE"),
        ("ga.clayton.tax_sale_2026_07", "13063", "2026-07-07", "TAX_LIEN_STATE"),
        ("ga.clayton.tax_sale_2026_08", "13063", "2026-08-04", "TAX_LIEN_STATE"),
        ("ga.douglas.delinquent_taxes", "13097", None, "TAX_LIEN_STATE"),
        ("ga.rockdale.delinquent_taxes", "13247", "2026-01-01", "TAX_LIEN_STATE"),
        ("ga.rockdale.tax_sale_properties", "13247", "2025-01-01", "TAX_LIEN_STATE"),
        ("al.mobile.tax_lien_auction_2021", "01097", None, "TAX_LIEN_STATE"),
        ("al.mobile.tax_lien_auction_2022", "01097", None, "TAX_LIEN_STATE"),
        ("al.mobile.tax_lien_auction_2023", "01097", None, "TAX_LIEN_STATE"),
        ("al.mobile.tax_lien_auction_2024", "01097", None, "TAX_LIEN_STATE"),
        ("ar.craighead.delinquent_personal_property", "05031", None, "TAX_LIEN_STATE"),
        ("ar.craighead.delinquent_real_estate", "05031", "2026-11-20", "TAX_LIEN_STATE"),
        ("ar.garland.delinquent_business_property", "05051", "2026-11-19", "TAX_LIEN_STATE"),
        ("ar.garland.delinquent_personal_property", "05051", "2026-11-19", "TAX_LIEN_STATE"),
        ("ar.garland.delinquent_real_estate", "05051", "2026-11-19", "TAX_LIEN_STATE"),
        ("ms.desoto.tax_sale_2022", "28033", "2022-08-29", "TAX_LIEN_STATE"),
        ("ms.desoto.tax_sale_2023", "28033", "2023-08-28", "TAX_LIEN_STATE"),
        ("ms.desoto.tax_sale_2024", "28033", "2024-08-26", "TAX_LIEN_STATE"),
        ("ms.desoto.tax_sale_2025", "28033", "2025-08-25", "TAX_LIEN_STATE"),
        ("ms.desoto.tax_sale_2026", "28033", "2026-08-31", "TAX_LIEN_STATE"),
        ("ms.lamar.tax_sale_2026", "28073", "2026-08-06", "TAX_LIEN_STATE"),
    ],
)
def test_southern_county_lists(
    source_id: str, county: str, listed: str | None, doc_type: str
) -> None:
    """One instrument per list row, dated, with an amount, the county and a named debtor."""
    out = _fixture_rows(source_id)
    inst = [r for t, r in out if t == "instrument" and not r["instrument_number"].endswith("-SAT")]
    rows = 9 if source_id == "ga.clayton.tax_sale_2026_06" else 15  # the whole June list is 9
    assert len(inst) == rows and len({r["instrument_uid"] for r in inst}) == rows
    assert {r["doc_type"] for r in inst} == {doc_type}
    assert {r["jurisdiction"] for r in inst} == {county}
    dates = {str(r["recorded_on"]) for r in inst}
    assert dates == {listed} if listed else "None" not in dates
    if doc_type == "OTHER":  # the surplus is on the sale, not a lien amount
        assert len([1 for t, _ in out if t == "forced_sale"]) == 15
    else:
        assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    names = [r["raw_name"] for t, r in out if t == "party"]
    assert sum(n.startswith("TESTOWNER") for n in names) >= 5


def test_pdf_blocks_tight_regions_join_a_wrapped_amount() -> None:
    """tight: an amount too wide for its cell ('$12,345.6' then '7') reads as one number, and
    the other regions keep their lines apart."""
    lines = [(45, 700, "100000001"), (136, 700, "DOE JANE"), (606, 700, "$12,345.6"),
             (45, 690, "0000001"), (136, 690, "5 OAK"), (606, 690, "7")]  # fmt: skip
    spec = {
        "start": r"^[0-9]{9}.*\$[0-9]",
        "line_sep": " // ",
        "regions": {"id": [40, 130], "owner": [130, 220], "total": [600, 650]},
        "tight": ["total"],
        "fields": {
            "parcel": {"region": "id", "pattern": "^(.+)$"},
            "owner": {"region": "owner", "pattern": "^(.+)$"},
            "total": {"region": "total", "pattern": r"^\$([0-9,]+\.[0-9]{2})$"},
        },
    }
    assert pdf_block_rows(_pdf(lines), spec) == [
        ["parcel", "owner", "total"],
        ["100000001 // 0000001", "DOE JANE // 5 OAK", "12,345.67"],
    ]


def test_pdf_blocks_end_reads_run_on_newspaper_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entries with nothing marking their first line end at their account number, across
    columns and pages; the file's last page is read first (first_page), a typesetter's hyphen
    is dropped (drop_hyphens) and a carry heading closes the text before it."""
    from equity.adapters import liens
    from equity.adapters.pdf_table import Text

    pages = [
        Text(36, 700, "SON ST, $20.50, 135.42-1-", 0), Text(36, 690, "62.001", 0),
        Text(181, 700, "TOWN OF GREECE", 0),
        Text(181, 690, "ROE,JANE, 7 OAK DR, $1,300, 058.02-3-4", 0),
        Text(36, 700, "NOTICE Monroe", 1), Text(36, 690, "CITY OF ROCHESTER", 1),
        Text(36, 680, "ACME LLC, 5 ELM ST, ", 1), Text(36, 670, "$10.00, 120.65-1-1", 1),
        Text(181, 700, "DOE,JOHN, 12 MADI", 1), Text(260, 700, "-", 1),
    ]  # fmt: skip
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: pages)
    spec = {
        "columns": [36, 181], "first_page": 2, "join_wrapped": True, "drop_hyphens": True,
        "end_spans": True, "line_sep": "",
        "end": r", \$[0-9,.]+, [0-9]{3}\.[0-9]{2}-[0-9]+-[0-9.]*[0-9]$",
        "carry": {"town": "^((?:CITY|TOWN) OF [A-Z ]+)$"},
        "fields": {"owner": r"^(.+), [^,]*, \$", "street": r"^.+, ([^,]*), \$",
                   "total": r", \$([0-9,.]+), [0-9]{3}\.", "account": r", ([0-9]{3}\.[0-9.-]+)$"},
    }  # fmt: skip
    assert pdf_block_rows(b"", spec)[1:] == [
        ["ACME LLC", "5 ELM ST", "10.00", "120.65-1-1", "CITY OF ROCHESTER"],
        ["DOE,JOHN", "12 MADISON ST", "20.50", "135.42-1-62.001", "CITY OF ROCHESTER"],
        ["ROE,JANE", "7 OAK DR", "1,300", "058.02-3-4", "TOWN OF GREECE"],
    ]
    with pytest.raises(ValueError, match="either start or end"):
        pdf_block_rows(b"", {k: v for k, v in spec.items() if k != "end"})


NJ_LISTS = {
    "nj.englishtown.tax_sale": ("2026-12-14", "34025-1313_"),
    "nj.pompton_lakes.tax_sale": ("2026-10-15", "34031-1609_"),
    "nj.clinton_town.tax_sale": ("2026-12-02", "34019-1005_"),
    "nj.middlesex_boro.tax_sale": ("2026-11-18", "34023-1210_"),
    "nj.mansfield_warren.tax_sale": ("2026-11-19", "34041-2116_"),
    "nj.south_toms_river.tax_sale": ("2026-12-07", "34029-1530_"),
    "nj.west_new_york.tax_sale": ("2026-12-08", "34017-0912_"),
    "nj.west_orange.tax_sale": ("2026-10-30", "34013-0722_"),
    "nj.maurice_river.tax_sale": ("2026-03-16", "34011-0609_"),
    "nj.sayreville.tax_sale": ("2026-10-19", "34023-1219_"),
    "nj.point_pleasant.tax_sale": ("2026-06-08", "34029-1525_"),
    "nj.long_branch.tax_sale": ("2026-09-15", "34025-1327_"),
    "nj.hightstown.tax_sale": ("2026-09-17", "34021-1104_"),
    "nj.kenilworth.tax_sale": ("2026-12-08", "34039-2008_"),
    "nj.lebanon_twp.tax_sale": ("2026-07-15", "34019-1019_"),
    "nj.haddon.tax_sale": ("2026-12-18", "34007-0416_"),
    "nj.east_brunswick.tax_sale": ("2026-12-02", "34023-1204_"),
    "nj.hackensack.tax_sale": ("2026-12-07", "34003-0223_"),
    "nj.alloway.tax_sale": ("2026-09-28", "34033-1701_"),
    "nj.westville.tax_sale": ("2026-02-25", "34015-0821_"),
    "nj.berlin_twp.tax_sale": ("2026-09-23", "34007-0406_"),
    "nj.somerdale.tax_sale": ("2026-08-13", "34007-0431_"),
    "nj.warren_twp.tax_sale": ("2026-09-30", "34035-1820_"),
    "nj.berkeley.tax_sale": ("2026-12-14", "34029-1506_"),
    "nj.barrington.tax_sale": ("2026-09-17", "34007-0403_"),
    "nj.brooklawn.tax_sale": ("2026-10-29", "34007-0407_"),
    "nj.island_heights.tax_sale": ("2026-11-29", "34029-1511_"),
    "nj.medford.tax_sale": ("2026-09-02", "34005-0320_"),
    "nj.manchester.tax_sale": ("2026-10-06", "34029-1519_"),
    "nj.brigantine.tax_sale": ("2026-04-07", "34001-0103_"),
    "nj.atlantic_city.tax_sale": ("2025-11-18", "34001-0102_"),
    "nj.camden_city.municipal_liens": ("2026-08-24", "34007-0408_"),
    "nj.ewing.tax_sale": ("2026-11-27", "34021-1102_"),
    "nj.jackson.tax_sale": ("2026-09-10", "34029-1512_"),
    "nj.little_egg_harbor.tax_sale": ("2025-11-14", "34029-1517_"),
    "nj.manalapan.tax_sale": ("2025-09-18", "34025-1328_"),
    "nj.mullica.tax_sale": ("2026-04-20", "34001-0117_"),
    "nj.passaic_city.tax_sale": ("2025-12-16", "34031-1607_"),
    "nj.red_bank.tax_sale": ("2025-09-19", "34025-1339_"),
    "nj.teaneck.tax_sale": ("2026-12-17", "34003-0260_"),
}


NJ_SHORT = {  # lists of under 15 rows
    "nj.island_heights.tax_sale": 12,
    "nj.kenilworth.tax_sale": 9,
    "nj.south_toms_river.tax_sale": 10,
}
NJ_NO_OWNER = {  # no owner printed, or none that can be read
    "nj.berlin_twp.tax_sale",
    "nj.camden_city.municipal_liens",
    "nj.west_new_york.tax_sale",
}


@pytest.mark.parametrize("source_id", sorted(NJ_LISTS))
def test_nj_town_tax_sale_fixtures(source_id: str) -> None:
    """Block, lot and (when there is one) qualifier make the statewide parcel's PAMS_PIN."""
    out = _fixture_rows(source_id)
    listed, pin = NJ_LISTS[source_id]
    inst = [r for t, r in out if t == "instrument"]
    rows = NJ_SHORT.get(source_id, 15)
    assert len(inst) == rows and {str(r["recorded_on"]) for r in inst} == {listed}
    assert all(r["principal_amount"] and r["principal_amount"] > 0 for r in inst)
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert len(lots) >= rows - 2 and all(p.startswith(pin) and not p.endswith("_") for p in lots)
    stages = {r["status_raw"] for t, r in out if t == "tax_sale_event"}
    held = source_id == "nj.camden_city.municipal_liens"
    if listed <= str(AT.date()):  # no event is dated after the fetch
        assert stages == ({"struck_off"} if held else {"offered"})
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    assert roles == ({"creditor"} if source_id in NJ_NO_OWNER else {"creditor", "debtor"})


def test_ct_tax_deed_notice_fixture() -> None:
    out = _fixture_rows("ct.towns.tax_deed_notices")
    (inst,) = [r for t, r in out if t == "instrument"]
    assert str(inst["recorded_on"]) == "2026-10-31" and inst["principal_amount"] == Decimal(
        "7353.12"
    )
    assert {r["city"] for t, r in out if t == "address"} == {"WOODBURY"}


def test_monroe_and_buffalo_fixtures() -> None:
    lien = _fixture_rows("ny.monroe.tax_lien_sale")
    inst = [r for t, r in lien if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2026-08-15"}
    assert {r["city"] for t, r in lien if t == "address"} == {"ROCHESTER"}
    sale = [r for t, r in _fixture_rows("ny.monroe.tax_foreclosure_sale") if t == "instrument"]
    assert len(sale) == 15 and {str(r["recorded_on"]) for r in sale} == {"2026-08-18"}
    owed = _fixture_rows("ny.buffalo.tax_arrears")
    assert all(r["principal_amount"] > 0 for t, r in owed if t == "instrument")
    lots = {r["parcel_uid"] for t, r in owed if t == "instrument_parcel"}
    assert len(lots) == 15 and all(len(p) == len("36029-") + 26 for p in lots)
    cited = _fixture_rows("ny.buffalo.code_violations")
    assert {r["doc_type"] for t, r in cited if t == "instrument"} == {"OTHER"}
    court = _fixture_rows("ny.buffalo.housing_court_cases")
    assert {r["role"] for t, r in court if t == "instrument_party"} == {"other"}


def test_hartford_code_enforcement_fixtures() -> None:
    for source_id in ("ct.hartford.code_enforcement", "ct.hartford.code_enforcement_archive"):
        out = _fixture_rows(source_id)
        assert {r["doc_type"] for t, r in out if t == "instrument"} == {"OTHER"}
        assert {r["role"] for t, r in out if t == "instrument_party"} == {"other"}
        lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
        assert lots and all(re.fullmatch("09003-37070-[0-9]{9}", p) for p in lots)


@pytest.mark.parametrize("kind", ["business", "individual"])
def test_nj_top_debtor_lists_keep_every_judgment_number_and_amount(kind: str) -> None:
    sid = f"nj.taxation.top_debtors_{kind}"
    out = _fixture_rows(sid)
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    assert {str(r["recorded_on"]) for r in inst} == {"2026-04-08"}
    amounts = [r["principal_amount"] for r in inst]
    assert all(a is not None for a in amounts)


def test_pdf_blocks_join_uneven_cells_and_squeeze_a_split_number() -> None:
    cells = [Text(478, 700.0, "$1, 234", 0), Text(520, 700.0, ".50", 0),
             Text(168, 696.0, "TESTOWNER, A", 0), Text(90, 693.5, "12,345-07", 0)]  # fmt: skip
    spec = {"line_tolerance": 8, "run_sep": " ", "squeeze": ["amount"],
            "start": "^[0-9,]+-[0-9]{2}",
            "fields": {"number": "^([0-9,]+)-", "debtor": "-[0-9]{2} (.+?) [$]",
                       "amount": "[$]([0-9][0-9, ]*[.][0-9]{2})"}}  # fmt: skip
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(liens, "page_texts", lambda _pdf: cells)
        rows = liens.pdf_block_rows(b"", spec)
        assert rows == [["number", "debtor", "amount"], ["12,345", "TESTOWNER, A", "1,234.50"]]
        with pytest.raises(liens.LienConfigError):
            liens.pdf_block_rows(b"", {"fields": {}})


def test_nj_sheriff_pages_without_civilview() -> None:
    warren = _fixture_rows("nj.warren.sheriff_sales")
    inst = {r["instrument_uid"]: r for t, r in warren if t == "instrument"}
    sales = [r for t, r in warren if t == "forced_sale"]
    assert len(sales) == len(inst) > 5
    assert {s["status"] for s in sales} == {"unknown"} and all(s["scheduled_on"] for s in sales)
    sussex = _fixture_rows("nj.sussex.sheriff_sales")
    lists = [r for t, r in sussex if t == "instrument"]
    assert len(lists) == 10 and all(r["principal_amount"] for r in lists)
    assert {r["doc_type"] for r in lists} == {"EXECUTION"}
    assert {r["status"] for t, r in sussex if t == "forced_sale"} == {"scheduled", "postponed"}


def test_text_blocks_cut_the_page_text_into_notices() -> None:
    text = "Menu NOTICE # 1 Bank vs. TESTOWNER A end NOTICE # 2 cut short"
    spec = {"start": "NOTICE #", "fields": {"n": "# ([0-9]+)", "debtor": r"vs\. (.+?) end"}}
    assert liens.text_blocks(text, spec) == [["n", "debtor"], ["1", "TESTOWNER A"]]
    loose = liens.text_blocks(text, {**spec, "require": ["n"]})
    assert loose[2:] == [["2", ""]]


def test_oswego_foreclosure_deeds_and_auction_sales() -> None:
    """The County takes the lot by deed; a winning bid is a deed only once a deed is listed."""
    live = {c.source_id for c in all_lien_adapters()}
    assert not {s for s in live if s.startswith("ny.oswego.")}  # enabled: false
    taken = [r for t, r in _fixture_rows("ny.oswego.tax_foreclosures") if t == "instrument"]
    assert taken and {r["doc_type"] for r in taken} == {"DEED"}
    assert all(r["consideration"] is None for r in taken)
    rows = _fixture_rows("ny.oswego.tax_auction_sales")
    sold = [r for t, r in rows if t == "instrument"]
    assert sold and all(r["consideration"] for r in sold)
    assert {r["doc_type"] for r in sold} == {"OTHER"}
    cfg = load_lien_config(LIENS_DIR / "ny.oswego.tax_auction_sales.yaml")
    adapter = lien_adapter_for(cfg)()
    assert adapter._doc_type({"sdeed": "R-2020-000001"}) == "DEED"
    assert adapter._doc_type({"sdeed": None}) == "OTHER"
    lots = [r["parcel_uid"] for t, r in rows if t == "instrument_parcel"]
    assert len(lots) == len(sold)


def test_oneida_auction_list_rows_name_owner_and_state_parcel() -> None:
    """Fields are read by pattern: the columns stand elsewhere in each auction's list."""
    out = _fixture_rows("ny.oneida.tax_auction")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {str(r["recorded_on"]) for r in inst} == {"2026-08-22"}
    assert {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert len(lots) == len(inst) and all("30" in uid for uid in lots)
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    assert roles == {"debtor", "creditor"}


def test_ny_sbl_and_map_fields() -> None:
    assert ny_sbl("313.05-01-07.02", decimal=True) == "31300500010070200000"
    assert ny_sbl("313.05-01-07.2", decimal=True) == "31300500010072000000"
    assert ny_sbl("104.00-1-26.5") == "10400000010260050000"
    assert ny_sbl("95.00-3-27./0001") == "09500000030270000001"
    assert ny_sbl("033.300-0001-002.000-0000") == "03330000010020000000"
    assert ny_sbl("LOT 7") == ""
    for source_id, listed, county in (
        ("ny.schuyler.delinquent_taxes", "2026-11-03", "36097"),
        ("ny.tioga.unpaid_taxes", "2026-12-02", "36107"),
        ("ny.ulster.tax_foreclosure_petition", "2025-10-23", "36111"),
    ):
        out = _fixture_rows(source_id)
        inst = [r for t, r in out if t == "instrument"]
        assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {listed}
        lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
        # county FIPS, then SWIS (6) and SBL (20): the State layer's SWIS_SBL_ID
        # Tioga prints a line per tax year, so its 15 rows are 12 parcels
        assert len(lots) >= 12 and all(re.fullmatch(county + "-[0-9]{26}", p) for p in lots)


def test_split_after_cuts_two_records_on_a_line() -> None:
    line = "    1   21DOE, A1,224.03TW  210   23ROE, B314.99S"
    after = re.compile(r"[0-9]\.[0-9]{2}[A-Z0-9]{1,6}(?= {1,6}[0-9])")
    out = _split_lines([[Text(5.0, 9.0, line, 1)]], after)
    assert [r[0].text for r in out] == ["    1   21DOE, A1,224.03TW", "  210   23ROE, B314.99S"]
    assert _split_lines([[Text(5.0, 9.0, "TOTAL", 1)]], after)[0][0].text == "TOTAL"


def test_mount_vernon_liens_link_to_the_state_roll() -> None:
    out = _fixture_rows("ny.mount_vernon.delinquent_taxes")
    inst = [r for t, r in out if t == "instrument"]
    assert len(inst) == 15 and {str(r["recorded_on"]) for r in inst} == {"2024-12-18"}
    assert all(r["principal_amount"] > 0 for r in inst)
    lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    # county FIPS, SWIS 550800, print key: as ny.local_rolls.parcels writes them
    assert len(lots) == 15
    assert all(re.fullmatch(r"36119-550800-1\d\d\.\d+-\d+-[\d.]+", p) for p in lots)


def test_mount_vernon_cut_names_and_street_equipment_read_from_the_file() -> None:
    """The first owner column holds 24 letters and may run on into the house number; the name
    beside it is used only where it is the same name, and the third only where it finishes it.
    Map 999 (street equipment) is no lot."""

    def row(y: int, serial: str, owner: str, second: str, due: str, key: str,
            third: str = " ") -> list[Any]:  # fmt: skip
        return [(52, y, serial), (88, y, "1005.012.000"), (148, y, "165"), (178, y, owner),
                (355, y, "OAK ST"), (450, y, second), (578, y, third), (730, y, "1.00"),
                (790, y, "2.00"), (846, y, due), (900, y, key)]  # fmt: skip

    pdf = _pdf([(464, 560, "As of December 18, 2024"), (178, 540, "Owner1"),
                *row(520, "2024-1", "78 TESTOWNER DEVELOPMENTS LL 137",
                     "TESTOWNER DEVELOPMENTS LLC", "4359.51", "159.78-1005-12"),
                *row(500, "2024-2", "31 TESTOWNER, A", "C/O TESTOWNER B", "164,921.02",
                     "169.26-4048-7"),
                *row(480, "2024-3", "0 TESTOWNER WIRES", "", "12872.8",
                     "999.0-5000-96")])  # fmt: skip
    cls = by_source_id("ny.mount_vernon.delinquent_taxes")
    out = _rows_of(cls, {cls.config["url"]: _trailed(pdf)})  # type: ignore[attr-defined]
    names = [r["raw_name"] for t, r in out if t == "party" and "TESTOWNER" in r["raw_name"]]
    assert names == ["TESTOWNER DEVELOPMENTS LLC", "TESTOWNER, A", "TESTOWNER WIRES"]

    def owner(first: str, second: str, third: str = " ") -> str:
        """The owner read from one row; some rows draw the last two columns as one string."""
        one = _pdf(
            [
                (464, 560, "As of December 18, 2024"),
                (178, 540, "Owner1"),
                *row(520, "2024-1", f"7 {first}", second, "1.00", "159.78-1005-12", third),
            ]
        )
        rows = _rows_of(cls, {cls.config["url"]: _trailed(one)})  # type: ignore[attr-defined]
        return next(r["raw_name"] for t, r in rows if t == "party" and "TESTO" in r["raw_name"])

    assert owner("TESTOWNER PROPERTY", "TESTOWNER PROPERTY", "GROUP, LLC") == (
        "TESTOWNER PROPERTY GROUP, LLC")  # fmt: skip
    assert owner("TESTOWNER AVENUE DEVELOP", f"{'TESTOWNER AVENUE DEVELOPER':27}GROUP LLC") == (
        "TESTOWNER AVENUE DEVELOPER GROUP LLC")  # fmt: skip
    assert owner("TESTOWNER, A JR.", "TESTOWNER, A JR.", "IRREVOCABLE TRUST 7/1/03") == (
        "TESTOWNER, A JR. IRREVOCABLE TRUST 7/1/03")  # fmt: skip
    assert owner("TESTOWNER, FRANCISCO AB", "TESTOWNER, FRANCISCO ABC TESTOWNER, BO C") == (
        "TESTOWNER, FRANCISCO ABC")  # fmt: skip
    # Another owner, an 'attention' line, or a column after an unlike name: not the same name.
    for first, second, third in [
        ("TESTOWNER, ANN", "TESTOWNER, ANN", "TESTOWNER, BO"),
        ("TESTOWNER, ANN", "TESTOWNER, ANN", "OTHER INVESTORS LLC"),
        ("TESTOWNER I LLC", "TESTOWNER I LLC", "OTHER ENT., INC"),
        ("TESTOWNER CORP", "TESTOWNER CORP", "ATT: MANAGEMENT"),
        ("TESTOWNER REALTY", "OTHER SERVICES INC.", "TAX LLC"),
    ]:
        assert owner(first, second, third) == first
    due = [r["principal_amount"] for t, r in out if t == "instrument"]
    assert due == [Decimal("4359.51"), Decimal("164921.02"), Decimal("12872.8")]
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "36119-550800-159.78-1005-12", "36119-550800-169.26-4048-7"]  # fmt: skip
