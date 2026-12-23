"""Named, dollar-valued tax and sale lists read as config-only lien sources: labelled-block PDFs
(pdf_blocks), PDFs saved with incremental updates, and the recorded fixtures of the configs."""

from __future__ import annotations

import json
import zlib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.liens import (
    LIENS_DIR,
    LienConfigError,
    lien_adapter_for,
    load_lien_config,
    pdf_block_rows,
)
from equity.adapters.pdf_table import page_texts

from .test_liens import AT, _cfg, _pdf, _rows_of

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


def _fixture_rows(source_id: str) -> list[tuple[str, dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out = []
    for path in sorted((FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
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


def test_minot_nd_special_assessments_are_unbilled_balances_on_the_county_pin() -> None:
    out = _fixture_rows("nd.minot.special_assessments")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"STATUTORY_LIEN"}
    assert all(r["principal_amount"] for r in inst)
    pins = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert len(pins) == len(inst) and all(p.startswith("38101-MI") and "." not in p for p in pins)
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"creditor"}
