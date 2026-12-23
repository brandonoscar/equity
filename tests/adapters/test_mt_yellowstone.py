"""Yellowstone County, MT: the Sheriff's sale schedule (one EXECUTION instrument and one
forced_sale per control number, a postponed sale's earlier rows folded in) and the Treasurer's
delinquent tax exports (one lien per tax code and tax year, a year's two lines added)."""

from __future__ import annotations

import json
from datetime import date

from equity.adapters.base import FetchRequest
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import yellowstone_delinquent, yellowstone_sales

from .test_sale_listings import _client

SALES = "mt.yellowstone.sheriff_sales"
TAXES = "mt.yellowstone.delinquent_taxes"
SALES_URL = "https://www.yellowstonecountymt.gov/sheriff/sheriffsales.asp"
TAX_URL = "https://www.yellowstonecountymt.gov/treasurer/TaxDel_Export.asp?year={}&wv=False"


def _sale(status: str, when: str, control: str, address: str, notes: str) -> str:
    mark = f'<span class="text-success">{status}</span> ' if status else ""
    return (f"<tr> <td> <p> {mark}{when}<br>10:00 am </p> </td> <td> "
            f'<a href="https://example.gov/{control}.pdf" target="_blank">{control}</a> </td> '
            f"<td> {address} </td> <td> {notes} </td> </tr>")  # fmt: skip


SALE_PAGE = ("<table><tr><th>Date/Time</th><th>Ctrl #</th><th>Address</th><th>Notes</th></tr>"
             + _sale("Sale Completed", "12/2/2026", "26000001", "10 Test Ln #6, Billings",
                     "Case #: <b>CV 26 0001</b><br>PERSONAL PROPERTY - MOBILE HOME to be sold; "
                     "Tax Code #1000001 LOCATED AT 10 Test Ln #6, Billings MT 59105.")
             + _sale("Cancelled", "8/25/2026", "26000002", "20 Test St W, Billings",
                     "Case #: <b>DV 24 081</b><br>SALE CANCELLED BY REQUESTOR. REAL PROPERTY")
             + _sale("Cancelled", "8/11/2026", "26000002", "20 Test St W, Billings",
                     "Case #: <b>DV 24 081</b><br>POSTPONED TO AUGUST 25, 2026. REAL PROPERTY")
             + _sale("", "1/20/2027", "26000003", "30 Test Dr, Laurel",
                     "Case #: <b>DV 25 0003</b><br>REAL PROPERTY. Opening Bid $137,620.71.")
             + "</table>").encode()  # fmt: skip


def _tax(*rows: tuple[str, ...]) -> bytes:
    cells = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    head = "<strong>Current as of 12/23/2026</strong><br /> Database updated twice daily."
    return f'<table><tr><td colspan="5">{head}</td></tr>{cells}</table>'.encode()


TAX_2025 = _tax(("<b>&nbsp;<br /> Tax Year - 2024</b>",),
                ("A00001", "TESTOWNER, ONE", "0.00", "458.74", "458.74"),
                ("<b>Tax Year - 2025</b>",),
                ("A00001", "TESTOWNER, ONE", "0.00", "805.66", "805.66"),
                ("A00001", "TESTOWNER, ONE", "0", "7.08", "7.08"),
                ("C00002B", "TESTOWNER LLC", "1748.01", "1748", "3496.01"))  # fmt: skip
TAX_2024 = _tax(("Tax Year - 2023",), ("D00003", "TESTOWNER, TWO", "2.5", "2.5", "5"),
                ("Tax Year - 2024",),
                ("A00001", "TESTOWNER, ONE", "0.00", "458.74", "458.74"))  # fmt: skip


def test_sales_parser_folds_a_postponed_sale() -> None:
    home, moved, open_sale = yellowstone_sales(SALE_PAGE)
    assert (home["control_number"], home["case_number"], home["kind"], home["tax_code"]) == (
        "26000001", "CV 26 0001", "PERSONAL PROPERTY", "1000001")  # fmt: skip
    assert (moved["sale_date"], moved["earlier_dates"], moved["outcome"]) == (
        "2026-08-25", "2026-08-11", "Cancelled")  # fmt: skip
    assert (open_sale["status"], open_sale["opening_bid"]) == (None, "137,620.71")


def test_sales_become_executions_and_forced_sales() -> None:
    a = by_source_id(SALES)(client=_client({SALES_URL: SALE_PAGE}))
    out = list(a.normalize(a.fetch(FetchRequest({"site": "all"}))))
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert sorted(inst) == ["26000001", "26000002", "26000003"]
    assert {i["doc_type"] for i in inst.values()} == {"EXECUTION"}
    assert inst["26000002"]["recorded_on"] == date(2026, 8, 25)
    assert inst["26000003"]["principal_amount"] is None  # an opening bid is not the debt
    status = {r.row["scheduled_on"]: r.row["status"] for r in out if r.table == "forced_sale"}
    assert status == {date(2026, 12, 2): "held", date(2026, 8, 25): "cancelled",
                      date(2027, 1, 20): "scheduled"}  # fmt: skip
    assert {r.row["raw_name"] for r in out if r.table == "party"} == {"CITED PROPERTY"}


def test_tax_lines_of_one_year_are_added() -> None:
    rows = yellowstone_delinquent(TAX_2025)
    got = [(r["tax_code"], r["tax_year"], r["total_due"], r["lines"], r["as_of"]) for r in rows]
    assert got == [("A00001", "2024", "458.74", "1", "2026-12-23"),
                   ("A00001", "2025", "812.74", "2", "2026-12-23"),
                   ("C00002B", "2025", "3496.01", "1", "2026-12-23")]  # fmt: skip


def test_a_year_on_both_exports_is_one_lien() -> None:
    a = by_source_id(TAXES)(client=_client({TAX_URL.format(2025): TAX_2025,
                                            TAX_URL.format(2024): TAX_2024}))  # fmt: skip
    fetched = a.fetch(FetchRequest({"site": "all"}))
    assert len(json.loads(fetched.content)["rows"]) == 5
    inst = {r.row["instrument_number"]: r.row for r in a.normalize(fetched)
            if r.table == "instrument"}  # fmt: skip
    assert sorted(inst) == ["A00001-2024", "A00001-2025", "C00002B-2025", "D00003-2023"]
    assert float(inst["A00001-2024"]["principal_amount"]) == 458.74
    assert {i["doc_type"] for i in inst.values()} == {"TAX_LIEN_STATE"}
