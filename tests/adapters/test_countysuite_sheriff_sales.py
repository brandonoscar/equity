"""Pennsylvania sheriffs' CountySuite sale listings (config/liens/pa.<county>.sheriff_sales):
the countysuite_sales parser, the sale dates read from the page's drop-down, one row per sale at
its latest date, and the instrument and forced_sale rows it becomes. All names are made up."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity import refresh
from equity.adapters.base import FetchRequest
from equity.adapters.liens import LienConfigError, lien_adapter_for, load_lien_config
from equity.adapters.sale_listings import countysuite_sales, latest_rows, select_dates
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _cfg, _client

SIDS = tuple(sorted(f.stem for f in (Path(__file__).parents[2] / "config" / "liens").glob("pa.*")
                    if "\nparser: countysuite_sales\n" in f.read_text("utf-8")))  # fmt: skip
CONFIG = Path(__file__).parents[2] / "config" / "liens"
BUTLER = lien_adapter_for(load_lien_config(CONFIG / "pa.butler.sheriff_sales.yaml"))
BASE = "https://civil.co.butler.pa.us/Sheriff.SaleListing/PropertySales"
DETAIL = (f"{BASE}/SaleListingDetails?activeOnly=false&crierSort=true&id={{}}"
          "&searchAllSales=false&searchText=")  # fmt: skip
HOME = b"""<select class="form-control" id="SaleCategory" name="SaleCategory">
<option selected="selected" value="8">Real Estate Sale</option></select>
<select class="form-control" id="SaleId" name="SaleId" onchange="refreshList();">
<option value="1">Friday, March 6, 2009</option>
<option value="20">Friday, September 20, 2024</option>
<option value="21">Friday, November 15, 2024</option>
<option selected="selected" value="34">Friday, January 15, 2027</option>
<option value="99">All</option></select>"""


def _row(
    case: str, who: str, where: str, judgment: str, status: str, due: str | None = None
) -> str:
    cells = [case, who, "ROE &amp; DOE, P.C.<br/>412-555-0100", where, judgment,
             *([due] if due is not None else []), status,
             '<a href="/x/1"><span class="sr-only">view handbill</span></a>']  # fmt: skip
    return "<tr>" + "".join(f'<td class="ws-w">\n {c}\n</td>' for c in cells) + "</tr>"


def _page(*rows: str, past: bool = False) -> bytes:
    names = ["Case No.", "Case Participants", "Attorney", "Property Address", "Judgment",
             *(["Balance Due"] if past else []), "Status",
             '<div class="sr-only">view handbill</div>']  # fmt: skip
    head = "<tr>" + "".join(f'<th style="x">\n {n}\n</th>' for n in names) + "</tr>"
    return f"<table>{head}{''.join(rows)}</table>".encode()


ACME = "TESTOWNER BANK, N.A.<br/> vs. <br/>TESTOWNER, ANN R"
HOUSE = "229 SAMPLE ROAD<br/>EVANS CITY, PA 16033<br/>JACKSON TOWNSHIP<br/>UPI#: 180-S4-A538-0000"
SEPT = _page(
    _row("2024-30136<br/>(CV 2021-10234)", ACME, HOUSE, "", "Postponed<br/>(11/15/2024)", "$0.00"),
    _row("2024-30140", "TESTOWNER CU<br/> vs. <br/>TESTOWNER, BO",
         "1 A ST<br/>BUTLER, PA 16001<br/>BUTLER CITY<br/>UPI#: 052-29-DD", "", "Active", "$0.00"),
    past=True,
)  # fmt: skip
NOV = _page(
    _row("2024-30136<br/>(CV 2021-10234)", ACME, HOUSE, "", "Cancelled<br/>(11/2/2024)", "$0.00"),
    past=True,
)  # fmt: skip
JAN = _page(
    _row("ED-2026-30106<br/>(2026-20814)", "TESTOWNER LLC<br/> vs. <br/>TESTOWNER, CY &amp; DEE",
         "C/O E. TESTOWNER, ESQ<br/>9 B ST<br/>APT D<br/>MARS, PA<br/>ADAMS TOWNSHIP<br/>"
         "UPI#: 120-S4-A538-0000 &amp; 120-S4-A539-0000 &amp; 120-S4-A540-",
         "$168,050.29", "Active (P)"),
)  # fmt: skip
ROUTES = {BASE: HOME, DETAIL.format(20): SEPT, DETAIL.format(21): NOV, DETAIL.format(34): JAN}


def test_parser_reads_columns_by_name_and_lines_by_break() -> None:
    (a, b), (c,) = countysuite_sales(SEPT), countysuite_sales(JAN)
    assert (a["sale_no"], a["docket"], a["plaintiff"], a["defendant"]) == (
        "2024-30136", "CV 2021-10234", "TESTOWNER BANK, N.A.", "TESTOWNER, ANN R")  # fmt: skip
    assert (a["street"], a["city"], a["zip"], a["municipality"], a["parcels"]) == (
        "229 SAMPLE ROAD", "EVANS CITY", "16033", "JACKSON TOWNSHIP",
        "180-S4-A538-0000")  # fmt: skip
    # Balance Due stands between the judgment and the status on past dates only
    assert (a["judgment"], a["status"], a["status_date"]) == (None, "Postponed", "2024-11-15")
    assert (b["docket"], b["status"], b["status_date"]) == (None, "Active", None)
    assert (c["sale_no"], c["docket"], c["judgment"], c["status"]) == (
        "2026-30106", "2026-20814", "$168,050.29", "Active (P)")  # fmt: skip
    # the C/O line is not the property's street; a cut-off last parcel is dropped
    assert (c["street"], c["city"], c["zip"]) == ("9 B ST APT D", "MARS", None)
    assert c["parcels"] == "120-S4-A538-0000 & 120-S4-A539-0000"
    assert c["defendant"] == "TESTOWNER, CY & DEE"


@pytest.mark.parametrize(("upi", "pins"), [
    ("28-003-,055-,0000-;SF;ASP;2BDR;2ST;1950", "28-003-055-0000"),
    ("29-302-091-0000   1955; 1 STORY; WOOD", "29-302-091-0000"),
    ("13-005A,129-,0000-;DETACH;2-STORY", "13-005A129-0000"),
    ("68-020-034; 68-020-023; 68-020-012", "68-020-034 & 68-020-023 & 68-020-012"),  # Dauphin
    ("23-0Q12G-090.-000000", "23-0Q12G-090.-000000"),  # Franklin
    ("09E16-0077---065", "09E16-0077---065"),  # Adams
    ("26-331-201.F, 26-331-201.G", "26-331-201.F & 26-331-201.G"),  # Lycoming
    ("SEE DEED", None),
])  # fmt: skip
def test_parcel_numbers(upi: str, pins: str | None) -> None:
    where = f"1 A ST<br/>BELLEFONTE, PA 16823<br/>SPRING TOWNSHIP<br/>UPI#: {upi}"
    (r,) = countysuite_sales(_page(_row("14-1473", ACME, where, "", "Active")))
    assert r["parcels"] == pins


def test_cumberland_municipality_line_and_a_mistyped_zip() -> None:
    where = "2 LILAC DRIVE<br/>Silver Spring - Township<br/>{}<br/>Silver Spring Township"
    for city, code in (("Enola, PA 17025", "17025"), ("Enola, PA 170258", None)):
        (r,) = countysuite_sales(_page(_row("2026-1", ACME, where.format(city), "", "Active")))
        assert (r["street"], r["city"], r["zip"], r["municipality"], r["parcels"]) == (
            "2 LILAC DRIVE", "Enola", code, "Silver Spring Township", None)  # fmt: skip


def test_parser_skips_what_is_not_a_sale() -> None:
    assert countysuite_sales(b"<table></table>") == []
    odd = _row("2024-1", "TESTOWNER, ANN", HOUSE, "", "")  # one name: neither side is known
    (r,) = countysuite_sales(_page(odd, _row("", ACME, HOUSE, "", "Active"), "<tr><td>x</td></tr>"))
    assert (r["plaintiff"], r["defendant"], r["status"]) == (None, None, None)
    no_header = SEPT.replace(b"Status", b"Result")
    assert countysuite_sales(no_header) == []


def test_greene_prints_the_price_of_a_sale_to_a_third_party() -> None:
    where = "1 A ST<br/>WAYNESBURG, PA 15370<br/>OPA/BRT#: 06-11-203, 208, 152"
    page = _page(_row("ED-21-2016", ACME, where, "$0.00", "THIRD PARTY $40,000"),
                 _row("ED-22-2016", ACME, where, "$0.00", "Stayed<br/>(1/5/2017)"))  # fmt: skip
    sold, stayed = countysuite_sales(page)
    assert (sold["sold_for"], stayed["sold_for"]) == ("40,000", None)
    assert (sold["judgment"], stayed["judgment"]) == (None, None)  # $0.00: none given
    assert (sold["parcels"], sold["municipality"]) == ("06-11-203", None)
    home = "https://www.greenecountypa.gov/salelisting/"
    dates = ('<select id="SaleId" name="SaleId"><option value="9">Friday, January 6, 2017</option>'
             "</select>")  # fmt: skip
    config = load_lien_config(CONFIG / "pa.greene.sheriff_sales.yaml")
    url = str(config.data["options"]["url"]).replace("{option}", "9")
    adapter = lien_adapter_for(config)(_client({home: dates.encode(), url: page}))
    rows = [n for n in adapter.normalize(adapter.fetch(FetchRequest({"site": "all"})))]
    assert [n.row["status"] for n in rows if n.table == "forced_sale"] == ["held", "unknown"]
    prices = [n.row["consideration"] for n in rows if n.table == "instrument"]
    assert prices == [Decimal("40000.00"), None]


def test_select_dates_and_latest_rows() -> None:
    assert select_dates(HOME, "SaleId") == {
        "1": "2009-03-06", "20": "2024-09-20", "21": "2024-11-15", "34": "2027-01-15"}  # fmt: skip
    assert select_dates(HOME, "Nope") == {}
    rows = [
        {"k": "a", "d": "2024-11-15"},
        {"k": "a", "d": "2024-09-20"},
        {"k": "b", "d": "2024-01-01"},
    ]
    assert latest_rows(rows, {"key": "k", "date": "d", "first": "f"}) == [
        {"k": "a", "d": "2024-11-15", "f": "2024-09-20"},
        {"k": "b", "d": "2024-01-01", "f": "2024-01-01"}]  # fmt: skip


def test_a_postponed_sale_is_one_instrument_at_its_latest_date() -> None:
    seen: list[str] = []
    adapter = BUTLER(_client(ROUTES, seen))
    assert list(adapter.partitions()) == [{"site": "all"}]
    fetched = adapter.fetch(FetchRequest({"site": "all"}))
    assert seen == [BASE, DETAIL.format(34), DETAIL.format(21), DETAIL.format(20)]
    out: dict[str, list[dict[str, Any]]] = {}
    for n in adapter.normalize(fetched):
        out.setdefault(n.table, []).append(dict(n.row))
    sales = {r["sale_uid"]: r for r in out["forced_sale"]}
    got = {(r["recorded_on"], r["doc_type"], sales[r["instrument_uid"]]["status"],
            sales[r["instrument_uid"]]["scheduled_on"]) for r in out["instrument"]}  # fmt: skip
    assert len(out["instrument"]) == len(sales) == 3
    assert got == {  # recorded_on: the first date that listed it
        (date(2024, 9, 20), "EXECUTION", "cancelled", date(2024, 11, 15)),
        (date(2024, 9, 20), "EXECUTION", "scheduled", date(2024, 9, 20)),
        (date(2027, 1, 15), "EXECUTION", "scheduled", date(2027, 1, 15))}  # fmt: skip
    lots = {r["parcel_uid"] for r in out["instrument_parcel"]}
    assert "42019-120-S4-A539-0000" in lots and len(lots) == 4


def test_a_page_without_dates_is_refused(tmp_path: Path) -> None:
    adapter = BUTLER(_client({BASE: b"<p>maintenance</p>"}))
    with pytest.raises(LienConfigError, match="no dates in drop-down"):
        adapter.fetch(FetchRequest({"site": "all"}))
    with pytest.raises(LienConfigError, match="HTTP 404"):
        BUTLER(_client({})).fetch(FetchRequest({"site": "all"}))
    for bad in ({"options": {"select": "x"}}, {"latest_listing": {"key": "x"}}):
        with pytest.raises(LienConfigError, match="needs api listing and"):
            load_lien_config(_cfg(tmp_path, **bad))


@pytest.mark.parametrize("sid", SIDS)
def test_registered_and_conforming(sid: str, empty_db) -> None:  # type: ignore[no-untyped-def]
    assert len(SIDS) == 7 and debt_kinds()[sid] == "foreclosure"
    assert sid in STATES["PA"]["debtors"]
    rule = refresh.rule_for(sid, refresh.rules())
    assert rule is not None and (rule.every, rule.mode) == (timedelta(hours=168), "listing")
    cls = lien_adapter_for(load_lien_config(CONFIG / f"{sid}.yaml"))
    check_contract(cls, sorted((ADAPTER_FIXTURES / sid).glob("*.json")), empty_db)
