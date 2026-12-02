"""Named, dollar-valued tax and sale lists read as config-only lien sources: labelled-block PDFs
(pdf_blocks), PDFs saved with incremental updates, and the recorded fixtures of the configs."""

from __future__ import annotations

import json
import zlib
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, lien_adapter_for, load_lien_config, pdf_block_rows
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
