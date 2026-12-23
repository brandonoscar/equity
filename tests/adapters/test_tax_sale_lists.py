"""Named, dollar-valued tax and sale lists read as config-only lien sources: labelled-block PDFs
(pdf_blocks), PDFs saved with incremental updates, and the recorded fixtures of the configs."""

from __future__ import annotations

import json
import re
import zlib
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


def test_pdf_blocks_end_reads_run_on_newspaper_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entries with nothing marking their first line end at their account number, across
    columns and pages; the file's last page is read first (first_page), a typesetter's hyphen
    is dropped (join_hyphens) and a carry heading closes the text before it."""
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
        "columns": [36, 181], "first_page": 2, "join_wrapped": True, "join_hyphens": True,
        "line_sep": "", "end": r", \$[0-9,.]+, [0-9]{3}\.[0-9]{2}-[0-9]+-[0-9.]*[0-9]$",
        "carry": {"town": "^((?:CITY|TOWN) OF [A-Z ]+)$"},
        "fields": {"owner": r"^(.+), [^,]*, \$", "street": r"^.+, ([^,]*), \$",
                   "total": r", \$([0-9,.]+), [0-9]{3}\.", "account": r", ([0-9]{3}\.[0-9.-]+)$"},
    }  # fmt: skip
    assert pdf_block_rows(b"", spec)[1:] == [
        ["ACME LLC", "5 ELM ST", "10.00", "120.65-1-1", "CITY OF ROCHESTER"],
        ["DOE,JOHN", "12 MADISON ST", "20.50", "135.42-1-62.001", "CITY OF ROCHESTER"],
        ["ROE,JANE", "7 OAK DR", "1,300", "058.02-3-4", "TOWN OF GREECE"],
    ]
    with pytest.raises(LienConfigError, match="start or end"):
        pdf_block_rows(b"", {**spec, "start": "^x"})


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
