"""Oklahoma county treasurers' resale lists and resale excess lists (equity.adapters.ok_treasurer
and the two ok.county_treasurers lien sources). Every name and address here is invented."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import ok_treasurer as ok
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.liens import all_lien_adapters, lien_adapter_for, load_lien_config

ROOT = Path(__file__).resolve().parents[2]
LIENS_DIR = ROOT / "config" / "liens"
FIX = ROOT / "tests" / "fixtures" / "held"  # both sources are held: not registered
AT = datetime(2026, 12, 23, tzinfo=UTC)

LABELLED = b"""Tax ID: 6042
Parcel ID: 0000-08-03S-12E-2-007-00
DOE, JANE & ROE,
RICHARD
Legal Description: COM @ NW/C (S1055.77' TO POB)
8-3S-12E
Total Due: $1,641.24
Tax ID: 1230
Parcel ID: 0000-29-01S-12E-3-008-00
ROE, JOHN F.
Legal Description: LOT 2 BLK 4
Total Due: $797.43
"""

TRACTS = b"""NOTICE OF SALE OF REAL ESTATE FOR DELINQUENT TAXES
THE SALE IS HELD ON THE SECOND MONDAY OF JUNE, JUNE 8TH, 2026. DATED MAY 1, 2026
TRACT 1
     TID: 7543  DOE, JANE & RICHARD
     TEST ACRES PHASE 2 LOT 5 BLK 2 1720-749
       REAL 2024 20.00 5.10 21.00 46.10
       REAL 2025 20.00 1.50 0.00 21.50
       REAL TOTAL 40.00 6.60 21.00 67.60
TRACT 2
     TID: 21957  ROE HOLDINGS LLC
     TEST ACRES LOT 115
       REAL 2025 1,019.00 1.43 0.00 1,020.43
       REAL TOTAL 1,019.00 1.43 0.00 1,020.43
"""


def test_labelled_resale_text() -> None:
    rows = ok.resale_list(LABELLED)
    assert [(r["tax_id"], r["parcel"], r["owner"], r["amount"]) for r in rows] == [
        ("6042", "0000-08-03S-12E-2-007-00", "DOE, JANE & ROE, RICHARD", "1641.24"),
        ("1230", "0000-29-01S-12E-3-008-00", "ROE, JOHN F.", "797.43"),
    ]
    assert rows[0]["legal"] == "COM @ NW/C (S1055.77' TO POB) 8-3S-12E"
    assert rows[0]["list_date"] is None and rows[0]["lot_key"] == "6042"


def test_tract_notice_takes_the_total_and_the_resale_day() -> None:
    rows = ok.resale_list(TRACTS)
    assert [(r["tax_id"], r["owner"], r["amount"]) for r in rows] == [
        ("7543", "DOE, JANE & RICHARD", "67.60"),
        ("21957", "ROE HOLDINGS LLC", "1020.43"),
    ]
    assert rows[0]["legal"] == "TEST ACRES PHASE 2 LOT 5 BLK 2 1720-749"
    assert {r["list_date"] for r in rows} == {"2026-06-08"}  # not the notice's own date


def test_held_table_splits_cells_cut_off_with_dots() -> None:
    lines: list[ok.Line] = [
        [(24, "Property Description"), (165, "Situs Address"), (269, "Current Owner"),
         (428, "Tax ID"), (465, "Tax Item"), (535, "Total Due")],
        [(24, "L547 B0 - TEST ACRES PH... 23494"), (269, "DOE, JANE"), (428, "28490"),
         (465, "I-35R"), (560, "456.86")],
        [(24, "L213 B0 - TEST ACRES"), (269, "ROE, JOHN & MA... 29754"), (465, "I-35R"),
         (560, "493.87")],
        [(24, "4440-00-003-027-0-000-00"), (165, "601 TEST"), (269, "POE, ANN"),
         (428, "16654"), (560, "5,765.90")],
    ]  # fmt: skip
    rows = ok._held_table(lines)
    assert [(r["parcel"], r["tax_id"], r["owner"], r["situs"], r["amount"]) for r in rows] == [
        (None, "28490", "DOE, JANE", "23494", "456.86"),
        (None, "29754", "ROE, JOHN & MA", None, "493.87"),
        ("4440-00-003-027-0-000-00", "16654", "POE, ANN", "601 TEST", "5765.90"),
    ]


def test_property_list_block() -> None:
    lines: list[ok.Line] = [
        [(344, "2026 Resale Property List")],
        [(32, "5500"), (71, "20260006 DOE, JANE"), (261, "LOTS 6 & 7 BLK 55")],
        [(119, "0005-00-055-0-060-00")],
        [(293, "5500"), (333, "R"), (356, "2025"), (464, "10.00"), (520, "0.75"),
         (567, "0.00"), (646, "10.75")],
        [(356, "Total Real"), (466, "38.00"), (517, "12.76"), (560, "227.83"), (644, "278.59")],
        [(356, "Grand Total"), (466, "38.00"), (517, "12.76"), (560, "227.83"), (644, "278.59"),
         (726, "319.88")],
    ]  # fmt: skip
    (row,) = ok._property_list(lines)
    assert row == {"parcel": "0005-00-055-0-060-00", "tax_id": "5500", "owner": "DOE, JANE",
                   "legal": "LOTS 6 & 7 BLK 55", "situs": None, "amount": "278.59"}  # fmt: skip


def test_notice_block() -> None:
    lines: list[ok.Line] = [
        [(75, "0000-08-05S-10E-4-001-00")],
        [(75, "TID:848 DOE, JANE A & RICHARD L")],
        [(75, "SEC 8-5-10 PT OF W2SE")],
        [(75, "TY 2022-2025 - TOTAL TAX, PENALTY, COST DUE: Total $1,373.08")],
    ]
    (row,) = ok._notice(lines)
    assert (row["tax_id"], row["owner"], row["amount"]) == (
        "848", "DOE, JANE A & RICHARD L", "1373.08")  # fmt: skip


def _by_name_lines(excess: str) -> list[ok.Line]:
    return [
        [(41, "Name on Taxroll:"), (133, "DOE, JANE"), (326, "Bidder Name & Amt:"),
         (418, "ROE, JOHN 7,100.00")],
        [(43, "2022"), (74, "1610"), (114, "REAL"), (312, "9.00"), (468, "5.54"), (542, "186.00")],
        [(43, "2025"), (74, "1610"), (114, "REAL"), (156, "8.00"), (468, "0.60")],
        [(157, "8.00"), (313, "9.00"), (469, "6.14"), (542, "186.00"), (692, excess)],
        [(38, "Total Taxes:"), (157, "8.00"), (313, "9.00"), (468, "6.14"), (542, "186.00")],
    ]  # fmt: skip


def test_by_name_breakdown_is_checked_against_the_bid() -> None:
    (row,) = ok._by_name(_by_name_lines("6,890.86"))
    assert (row["tax_id"], row["owner"], row["winning_bid"], row["excess"]) == (
        "1610", "DOE, JANE", "7100.00", "6890.86")  # fmt: skip
    assert ok._by_name(_by_name_lines("6,890.00")) == []  # bid - excess is not the taxes


def test_breakdown_block() -> None:
    lines: list[ok.Line] = [
        [(24, "Tax ID: 16231"), (98, "Parcel ID: 0010-00-007-005-0-000-00 Legal: LOT 5 BLK 7")],
        [(24, "DOE, JANE ..."), (257, "Year"), (294, "TID")],
        [(24, "Winning Bid: 3,800.00")],
        [(227, "Totals:"), (409, "2,644.00"), (466, "114.65"), (504, "448.28"), (556, "593.07")],
    ]
    (row,) = ok._breakdown(lines)
    assert (row["parcel"], row["owner"], row["legal"], row["winning_bid"], row["excess"]) == (
        "0010-00-007-005-0-000-00", "DOE, JANE", "LOT 5 BLK 7", "3800.00", "593.07")  # fmt: skip


def test_parcel_table_shapes() -> None:
    lines: list[ok.Line] = [
        [(45, "161"), (99, "DOE, JANE & RICHARD"), (261, "313 TEST ST"),
         (406, "0040-15-012-010-3-322-00"), (535, "$2,960.86")],
        [(74, "33968 2100-00-000-308-0-308-00"), (206, "ROE, JOHN 302 N 1ST ST TOWN, OK 74403"),
         (545, "411.06")],
        [(84, "POE, ANN"), (168, "0000-03-01N-19E-0-004-04"), (303, "$"), (310, "1,002.00"),
         (371, "687.62"), (454, "DATE CLAIMED")],
        [(94, "MOE, MARY & LONG")],
        [(48, "0000-18-05N-27E-0-003-00"), (461, "$"), (489, "44,385.16")],
        [(142, "LIVING TRUST")],
    ]  # fmt: skip
    rows = ok._parcel_table(lines)
    assert [(r["tax_id"], r["owner"], r["winning_bid"], r["excess"]) for r in rows] == [
        ("161", "DOE, JANE & RICHARD", None, "2960.86"),
        ("33968", "ROE, JOHN", None, "411.06"),
        (None, "POE, ANN", "1002.00", "687.62"),
        (None, "MOE, MARY & LONG LIVING TRUST", None, "44385.16"),
    ]


def test_numbered_lots_are_summed_and_paid_to_rows_read() -> None:
    lots: list[ok.Line] = [
        [(53, "#4119"), (91, "DOE, JANE"), (317, "BLK 405 LOT 4"), (699, "$100.05")],
        [(91, "DOE, JANE"), (383, "LOT 7"), (699, "$100.05")],
        [(91, "SITUS: 8 TEST ST, OK"), (671, "TOTAL: $200.10")],
    ]
    (row,) = ok._numbered(lots)
    assert (row["tax_id"], row["excess"], row["situs"]) == ("4119", "200.10", "8 TEST ST, OK")
    paid: list[ok.Line] = [
        [(173, "DOE, JANE &")],
        [(43, "$ 478.88"), (118, "14303"), (312, "6/8/2026"), (375, "$ 7,100.00 $ 6,621.12"),
         (639, "2"), (676, "7/28/2026")],
        [(194, "RICHARD")],
    ]  # fmt: skip
    (row,) = ok._paid_to(paid)
    assert (row["tax_id"], row["owner"], row["winning_bid"], row["excess"], row["claimed"]) == (
        "14303", "DOE, JANE & RICHARD", "7100.00", "6621.12", "2 7/28/2026")  # fmt: skip


def _docx(rows: list[list[str]]) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    cell = "<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>"
    body = "".join(f"<w:tr>{''.join(cell.format(c) for c in r)}</w:tr>" for r in rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml",
                   f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>2026 EXCESS RESALE</w:t>'
                   f"</w:r></w:p><w:tbl>{body}</w:tbl></w:body></w:document>")  # fmt: skip
    return buf.getvalue()


def test_word_table() -> None:
    rows = ok.excess_list(_docx([["Name", "Parcel", "Amount"],
                                 ["DOE, JANE E", "9180-00-000-049-0-001-00", "11,105.05"],
                                 ["PO BOX 15", "", ""],
                                 ["ROE, JOHN", "3000-00-023-017-0-000-00", "0.00"]]))  # fmt: skip
    assert [(r["owner"], r["excess"]) for r in rows] == [("DOE, JANE E", "11105.05")]


def test_a_scan_or_unknown_layout_gives_no_rows() -> None:
    assert ok.resale_list(b"nothing here") == [] and ok.excess_list(b"nothing here") == []


class SiteClient:
    """Serves the county page and its document."""

    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def get(self, url: str, **_: Any) -> Response:
        self.asked.append(url)
        return Response(url, 200, self.pages[url], "text/html", AT)


@pytest.mark.parametrize("name", ["2026_June_Resale_List2.txt", "OTHER.txt"])
def test_site_link_finds_the_document_and_its_year(name: str) -> None:
    page = "https://oktaxrolls.com/county/Atoka"
    doc = f"https://oktaxrolls.com/public/custom/upload/document/{name}"
    client = SiteClient({page: f'<a href="{doc}">list</a>'.encode(), doc: LABELLED})
    adapter = lien_adapter_for(
        load_lien_config(LIENS_DIR / "ok.county_treasurers.tax_resale.yaml")
    )(
        client  # type: ignore[arg-type]
    )
    rows = json.loads(adapter.fetch(FetchRequest({"site": "Atoka"})).content)["rows"]
    if name == "OTHER.txt":  # the county took its list down
        assert rows == [] and client.asked == [page]
        return
    assert client.asked == [page, doc]
    assert {(r["listed"], r["list_year"], r["list_date"]) for r in rows} == {
        ("2026-01-01", "2026", None)
    }
    assert rows[0]["row_key"] == "Atoka-2026-6042"


def _rows(source_id: str) -> list[tuple[str, dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out: list[tuple[str, dict[str, Any]]] = []
    for path in sorted((FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        out += [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
    return out


def test_resale_fixture() -> None:
    out = _rows("ok.county_treasurers.tax_resale")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"TAX_LIEN_STATE"}
    assert {r["jurisdiction"] for r in inst} == {"40001"}  # Adair County
    assert all(r["principal_amount"] > Decimal(0) for r in inst)
    assert {r["recorded_on"] for r in inst} == {date(2026, 6, 4)}
    events = [r for t, r in out if t == "tax_sale_event"]
    assert len(events) == len(inst) and {r["status_raw"] for r in events} == {"offered"}


def test_excess_fixture() -> None:
    out = _rows("ok.county_treasurers.resale_excess")
    inst = [r for t, r in out if t == "instrument"]
    assert inst and {r["doc_type"] for r in inst} == {"OTHER"}
    sales = [r for t, r in out if t == "forced_sale"]
    assert len(sales) == len(inst)
    assert {(r["surplus_status"], r["surplus_holder"]) for r in sales} == {("held", "county")}


def test_held_sources_are_not_registered() -> None:
    # The owner decides on oktaxrolls.com's robots.txt comment (see the configs).
    assert not [a for a in all_lien_adapters() if a.source_id.startswith("ok.county_treasurers.")]
