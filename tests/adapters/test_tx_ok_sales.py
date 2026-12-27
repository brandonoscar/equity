"""Harris County TX tax sale listing, and the Osage and Payne County OK sheriff sale pages
(made-up properties, cases and people)."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb
import pytest

from equity import refresh
from equity.adapters.base import Fetched
from equity.adapters.registry import by_source_id
from equity.adapters.tx_ok_sales import hctax_sales, osage_sales, payne_sales
from equity.matching.resolve import debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SIDS = {
    "tx.harris.constable_sales": ("tax_delinquency", "48201"),
    "ok.osage.sheriff_sales": ("foreclosure", "40113"),
    "ok.payne.sheriff_sales": ("foreclosure", "40119"),
}


def _item(account: str, kind: str, status: str, bid: str, address: str) -> str:
    return f"""<li class="row listing"><div>{address}
<strong class="precinct">Precinct 1</strong> / Type: <strong>{kind}</strong>
<span class='{status}-small'><strong>{status} </strong></span>
Account#: <strong>{account}</strong> Cause#: <strong>202000001</strong> {bid}</div>
<table><tr><td class="modalCell">Judgment: </td>
<td class="modalCell">01/02/2020</td></tr>
<tr><td class="modalCell">Tax Years in Judgement:</td>
<td class="modalCell">2010 - 2019</td></tr></table>
<p class='modx'><strong>Description</strong></p>
<p>Lot 1 of Test &amp; Sons Addition</p></li>"""


HARRIS = (
    "<h2>Sale Date: January 05, 2027</h2>"
    + _item("0000000000001", "SALE 1", "For Sale",
            "Minimum Bid: $<strong>1,500.00</strong> Adjudged Value: $<strong>9,000.00</strong>",
            '<span class="address">1 TEST ST</span><span class="city">HOUSTON</span>'
            '<span class="zip">77002</span>')
    + _item("0000000000002", "EXE 2", "Cancelled", "Sold with Account#", "")
)  # fmt: skip


def test_harris_rows() -> None:
    sale, writ = hctax_sales(HARRIS.encode())
    assert sale == {
        "sale_key": "202000001-0000000000001", "sale_date": "2027-01-05",
        "account": "0000000000001", "cause": "202000001", "judged_on": "2020-01-02",
        "precinct": "Precinct 1", "sale_type": "SALE 1",
        "writ": "Harris County constable's sale (tax suit)", "status": "For Sale",
        "min_bid": "1,500.00", "value": "9,000.00", "tax_years": "2010 - 2019",
        "line1": "1 TEST ST", "city": "HOUSTON", "zip": "77002",
        "legal": "Lot 1 of Test & Sons Addition",
    }  # fmt: skip
    assert writ["writ"] == "Harris County constable's sale (writ of execution)"
    assert (writ["status"], writ["min_bid"], writ["line1"]) == ("Cancelled", None, None)
    assert hctax_sales(HARRIS.replace("Sale Date", "Next sale").encode()) == []


def test_osage_rows() -> None:
    def table(*cells: str) -> str:
        return "<table><tr><th>Case#</th></tr><tr>" + "".join(
            f"<td>{c}</td>" for c in cells) + "</tr></table>"  # fmt: skip

    row = ("CJ-2025-1", "<span>1 TEST ST, TULSA, OK 74126</span>", "TESTBANK &amp; CO",
           "TESTOWNER", "TESTLAW", "$150,000.00 ")  # fmt: skip
    page = f"<h2>Sheriff Sale on January 5th, 2027</h2>\n{table(*row)}<h2>Bidders</h2>"
    assert osage_sales(page.encode()) == [{
        "case": "CJ-2025-1", "sale_date": "2027-01-05", "address": "1 TEST ST, TULSA, OK 74126",
        "plaintiff": "TESTBANK & CO", "defendant": "TESTOWNER", "attorney": "TESTLAW",
        "appraisal": "$150,000.00"}]  # fmt: skip
    assert osage_sales(b"<h2>No sales</h2>") == []


def test_payne_rows() -> None:
    page = ("<table><tr><th>Case Number</th></tr><tr><td>01/05/2027</td>"
            "<td><span>CJ-2025-1</span><span>CJ-2024-9</span></td><td>$3.00</td><td>$2.00</td>"
            "<td>1 Test Ave, Stillwater OK 74075</td><td></td></tr></table>")  # fmt: skip
    assert payne_sales(page.encode()) == [{
        "cases": "CJ-2025-1/CJ-2024-9", "sale_date": "2027-01-05", "appraisal": "$3.00",
        "opening_bid": "$2.00", "address": "1 Test Ave, Stillwater, OK 74075",
        "status": None}]  # fmt: skip
    assert payne_sales(b"<table><tr><td>x</td></tr></table>") == []


@pytest.mark.parametrize("sid", sorted(SIDS))
def test_recorded_fixture_and_wiring(sid: str, empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)
    f = Fetched(sid, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(sid)().normalize(f)]
    deeds = [r for t, r in rows if t == "instrument"]
    sales = [r for t, r in rows if t == "forced_sale"]
    assert deeds and len(sales) == len(deeds)
    assert {r["doc_type"] for r in deeds} == {"EXECUTION"}
    kind, county = SIDS[sid]
    assert {r["jurisdiction"] for r in deeds} == {county} and debt_kinds()[sid] == kind
    rule = refresh.rule_for(sid, refresh.rules())
    assert rule is not None and rule.mode == "listing"
    if sid.startswith("tx.harris"):
        assert {r["status"] for r in sales} == {"scheduled", "cancelled"}
        lots = {r["parcel_uid"] for t, r in rows if t == "instrument_parcel"}
        assert "48201-0000000000001" in lots
