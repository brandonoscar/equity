"""Sheriff and commissioner sale listings read by the lien config `api: listing`: the
OKCounties.org sale cards, the Iowa county-site module, Johnson County's PDF listing, a JSON
list; sites with pages, row keys and the instruments they become."""

from __future__ import annotations

import io
import json
import urllib.parse
import zipfile
import zlib
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.liens import (
    LienAdapter,
    LienConfigError,
    lien_adapter_for,
    load_lien_config,
    split_address,
)
from equity.adapters.sale_listings import (
    ca_default_docx,
    calhoun_foreclosures,
    caption_from_file,
    catawba_last_sales,
    catawba_parcels,
    charleston_master,
    county_sales,
    davidson_parcel,
    davidson_tax_liens,
    edgecombe_foreclosures,
    first_date,
    gaston_tax_sales,
    gulf_surplus,
    harnett_delinquent,
    harnett_pins,
    harnett_sales,
    holmes_foreclosures,
    holmes_tax_deeds,
    horry_master,
    in_tax_sale,
    jcso_pdf,
    json_rows,
    kania_foreclosures,
    ks_tax_notice,
    ks_tax_petition,
    new_hanover_sales,
    okcounties,
    putnam_lands,
    robeson_auctions,
    suwannee_foreclosures,
    taylor_foreclosures,
    volusia_surplus,
)

CARD = """
<tr class="cell-header"><td class="cell-title"><div>Plaintiff:</div><div>Defendant:</div></td>
<td class="cell-title-data" colspan="3"><div>{plaintiff}</div><div>{defendant}</div></td></tr>
<tr><td class="cell-title">Scheduled:</td><td>{when}</td>
<td class="cell-title">Location:</td><td>{where}</td></tr>
<tr><td class="cell-title">{case_label}</td><td><div>
<a href="http://www1.odcr.com/search?court_code=021-&amp;case_number={case}">{case}</a></div></td>
<td class="cell-title">Account #</td><td><a href="{account}">{account}</a></td></tr>
<tr><td class="cell-title">Appraisal:</td><td>$40,000.00</td>
<td class="cell-title">Bid Start:</td><td></td></tr>
<tr><td class="cell-title">Purchased:</td><td>{paid}</td>
<td class="cell-title">Purchased by:</td><td>{buyer}</td></tr>
<tr class="cell-last"><td colspan="6"></td></tr>
"""


def _ok_page(*cards: Mapping[str, str]) -> bytes:
    rows = "".join(CARD.format(**c) for c in cards)
    body = f'<table class="table sale-table"><tbody>{rows}</tbody></table>' if cards else (
        '<div class="text-center">No event found.</div>')  # fmt: skip
    return f"<html><body><table><tr><td>menu</td></tr></table>{body}</body></html>".encode()


CARD_A = {"plaintiff": "Acme Bank", "defendant": "Ann Roe Aka Ann B Roe; Bo Roe",
          "when": "12/07/2026 10:00 AM", "where": "1 A St, Grove, Ok 74344",
          "case_label": "Case #", "case": "CJ 15-147", "account": "0435-00-002-003-0-002-00",
          "paid": "$90,000.00", "buyer": "Plaintiff"}  # fmt: skip
CARD_B = {"plaintiff": "Zed Loans, Llc", "defendant": "Cy Poe", "when": "01/11/2027 10:00 AM",
          "where": "", "case_label": "Case # / Parcel #",
          "case": "CJ-2024-00087 0000-27-016-013-0-002-01", "account": "CJ-2024-00087",
          "paid": "$", "buyer": ""}  # fmt: skip


def test_okcounties_cards() -> None:
    rows = okcounties(_ok_page(CARD_A, CARD_B))
    assert [(r["plaintiff"], r["defendant"], r["sale_date"], r["case_number"], r["parcel"],
             r["price_paid"], r["court_code"]) for r in rows] == [
        ("Acme Bank", "Ann Roe Aka Ann B Roe; Bo Roe", "2026-12-07", "CJ-2015-147",
         "0435-00-002-003-0-002-00", "$90,000.00", "021-"),
        ("Zed Loans, Llc", "Cy Poe", "2027-01-11", "CJ-2024-87", "0000-27-016-013-0-002-01",
         None, "021-")]  # fmt: skip
    assert rows[0]["purchased_by"] == "Plaintiff" and rows[0]["appraisal"] == "$40,000.00"
    assert okcounties(_ok_page()) == []


SALES_PAGE = b"""<html><body><h2>Upcoming Sales</h2><div id="sheriffSales">
<div class="sheriffSalesRow header"><div class="salesDate">Sale Date</div>
<div class="salesAmount">Judgment Amount</div></div>
<div class="sheriffSalesRow"><div class="salesDate"><strike>11/17/26</strike> <br>
<b>1/12/27 &middot; 10:00am</b><br><img src="x.png">
<a href="/files/sheriff_sales/acme_bank_vs_ann_roe_and_bo_roe_99200.pdf">Notice</a></div>
<div class="salesAddress">1 A ST<br> SIOUX CITY , IA 51106 <br>
<a href="https://g.test/app?parcelid=16-08-186-016">Property Details<i class="x"></i></a></div>
<div class="salesAmount"><span class="salesLabel">Judgment Amount: </span>$143,921.09</div>
</div></div>
<h3>Recent Sales</h3><div id="sheriffSales">
<div class="sheriffSalesRow alt"><div class="salesCase"> EQCV025283 <br>
<a href="/files/sheriff_sales/_13744.pdf"><b>Notice</b></a></div>
<div class="salesDate"> 11/4/26</strike> <br>9:00am </div>
<div class="salesAddress">2 B Trail<br> Parnell, IA 52325 <br>
<span>Sold to Zed Loans LLC for $45,000.00</span></div>
<div class="salesAmount">$49,646.99</div></div>
<div class="sheriffSalesRow"><div class="salesNumber">EQCV037368</div>
<div class="salesName">ZED LOANS LLC VS CY POE ET AL</div>
<div class="salesDate"><strike>3/26/26<br>1:00pm</strike><br><b>Cancelled</b></div>
<div class="salesAddress">3 C ST<br> TIPTON, IA 52772 <br><b>SALE CANCELED</b></div>
<div class="salesAmount">70,220.14 PLUS INTEREST</div></div>
</div>
<h2 id="sales">Upcoming Sales</h2><div id="sheriffSales"><div class="sheriffSale">
<h3>December 1, 2026</strike> &middot; 10:00am</h3>
<p><b>EQEQ041627</b><br> Pilot Bank vs Dee Fox; Eve Fox; Persons In Possession <br>
 4 D Ave, Ollie, IA 52576 </p>
<p><a href="/files/sheriff_sales/pilot_bank_vs_dee_fox_18250.pdf">Sheriff Sale Details</a></p>
</div></div></body></html>"""


def test_county_sales_module_layouts() -> None:
    rows = county_sales(SALES_PAGE)
    got = [(r["section"], r["sale_date"], r["case_number"], r["caption"], r["caption_source"],
            r["address"], r["judgment_amount"], r["buyer"], r["price"], r["status"], r["parcel"],
            r["sale_key"]) for r in rows]  # fmt: skip
    assert got == [
        ("Upcoming Sales", "2027-01-12", None, "ACME BANK VS ANN ROE AND BO ROE", "file_name",
         "1 A ST, SIOUX CITY , IA 51106", "143921.09", None, None, None, "16-08-186-016",
         "acme_bank_vs_ann_roe_and_bo_roe_99200.pdf"),
        ("Recent Sales", "2026-11-04", "EQCV025283", None, None, "2 B Trail, Parnell, IA 52325",
         "49646.99", "Zed Loans LLC", "45,000.00", None, None, "EQCV025283"),
        ("Recent Sales", "2026-03-26", "EQCV037368", "ZED LOANS LLC VS CY POE ET AL", "page",
         "3 C ST, TIPTON, IA 52772", "70220.14", None, None, "cancelled", None, "EQCV037368"),
        ("Upcoming Sales", "2026-12-01", "EQEQ041627",
         "Pilot Bank vs Dee Fox; Eve Fox; Persons In Possession", "page",
         "4 D Ave, Ollie, IA 52576", None, None, None, None, None, "EQEQ041627"),
    ]  # fmt: skip


def test_small_helpers() -> None:
    assert caption_from_file("/files/sheriff_sales/a_bank_vs_doe_et_al_56372.pdf") == (
        "A BANK VS DOE ET AL")  # fmt: skip
    assert caption_from_file("/files/sheriff_sales/_47451.pdf") is None
    assert caption_from_file(None) is None
    assert first_date("1/5/27 10:00am") == "2027-01-05"
    assert first_date("January 12, 2027") == "2027-01-12"
    assert first_date("2/30/26") is None and first_date("soon") is None
    assert json_rows(b'{"allSales": [{"case": "CJ-1"}, 3]}', "allSales") == [{"case": "CJ-1"}]
    assert json_rows(b'[{"a": 1}]') == [{"a": 1}]
    # An object of objects keyed by parcel (mo.st_louis_city.vacant_buildings).
    keyed = json_rows(b'{"0117": {"mo": 3}, "note": 1}', None, "handle")
    assert keyed == [{"mo": 3, "handle": "0117"}]
    assert split_address("1831 Hale Ave. 40210", "street_zip") == {
        "line1": "1831 Hale Ave.", "city": None, "state": None, "zip": "40210"}  # fmt: skip
    assert split_address("No zip here", "street_zip")["line1"] == "No zip here"


def _pdf(lines: list[list[tuple[float, float, str]]]) -> bytes:
    """A one-page PDF placing each (x, y, text) run with Tm, compressed (FlateDecode)."""
    ops = []
    for line in lines:
        for x, y, text in line:
            esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({esc}) Tj ET")
    stream = zlib.compress("\n".join(ops).encode("latin-1"))
    return (b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
            b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
            b"4 0 obj << /Length " + str(len(stream)).encode() + b" /Filter /FlateDecode >>\n"
            b"stream\n" + stream + b"\nendstream endobj\n"
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
            b"trailer << /Root 1 0 R >>\n%%EOF\n")  # fmt: skip


JCSO = _pdf([
    [(333, 562, "Sheriff Sale Listing")],
    [(42, 539, "11/10/2026"), (100, 539, "9:30 am"), (219, 540, "Case"),
     (244, 541, "ZED TRUST NOT IN ITS INDIVIDUAL CAPACITY BUT SOLELY AS OWNER TRUSTEE")],
    [(244, 530, "FOR ZED ACQUISITION TRUST")],
    [(244, 520, "--VS--")],
    [(244, 510, "ANN ROE AKA ANN B ROE")],
    [(244, 500, "PARTIES IN POSSESSION OF 5 A LANE NORTH LIBERTY IA 52317 9 B AVE ")],
    [(244, 490, "IOWA CITY IA 52241")],
    [(244, 480, "BO ROE")],
    [(168, 470, "Property Location"), (244, 470, "5 A LANE, NORTH LIBERTY, IOWA 52317")],
    [(206, 460, "Attorney"), (244, 460, "DOE, JO (319) 555-0100"),
     (619, 460, "Original Sale Date"), (701, 460, "10/27/2026")],
    [(166, 450, "Judgment Amount"), (244, 450, "$1,094,563.80"), (356, 450, "Redemption"),
     (409, 450, "NONE"), (616, 450, "Status"), (647, 450, "POSTPONED")],
    [(208, 440, "Sold To"), (244, 440, "CY POE"), (621, 440, "Price"), (699, 440, "$276,000.00")],
    [(37, 42, "Printed: Monday, November 30,2026"), (714, 42, "Page 1 of 1")],
])  # fmt: skip


def test_jcso_pdf_listing() -> None:
    assert jcso_pdf(JCSO) == [{
        "sale_date": "2026-11-10",
        "plaintiff": ("ZED TRUST NOT IN ITS INDIVIDUAL CAPACITY BUT SOLELY AS OWNER TRUSTEE "
                      "FOR ZED ACQUISITION TRUST"),
        "defendants": "ANN ROE AKA ANN B ROE | BO ROE",
        "property_location": "5 A LANE, NORTH LIBERTY, IA 52317",
        "attorney": "DOE, JO (319) 555-0100", "original_sale_date": "2026-10-27",
        "judgment_amount": "$1,094,563.80", "redemption": "NONE", "status": "POSTPONED",
        "sold_to": "CY POE", "price": "$276,000.00",
    }]  # fmt: skip
    assert jcso_pdf(_pdf([[(10, 10, "nothing here")]])) == []


VOLUSIA = _pdf([
    [(1022, 1443, "1 of 1")],
    [(37, 1375, "680-2089008"), (497, 1375, "10/31/2026"), (948, 1375, "1,870.00")],
    [(36, 1336, "TAX DEED SURPLUS")],
    [(122, 1291, "Deposit amount"), (558, 1290, "-"), (580, 1290, "Formula is the following")],
    [(55, 1211, "Received"), (207, 1211, "Property Owner Name"), (429, 1211, "CERT #"),
     (488, 1211, "AMT OF DEPOSIT"), (872, 1211, "HOLDS")],
    [(36, 1176, "7/12/2023"), (122, 1176, "TESTOWNER ALPHA"), (427, 1176, "6912-20"),
     (486, 1176, "$           1,000.00"), (602, 1175, "30.00"), (679, 1175, "970.00"),
     (826, 1175, "100.00"), (885, 1175, "X"), (962, 1175, "870.00"), (1015, 1175, "12/31/2024")],
    [(122, 1123, "TESTOWNER BETA OF A")],  # a long name: its first line above the deposit
    [(36, 1079, "8/23/2023"), (122, 1080, "LONG NAME"), (427, 1080, "3414-20"),
     (537, 1080, "500.00"), (616, 1079, "15.00"), (699, 1079, "485.00"),
     (826, 1079, "485.00"), (962, 1079, "-"), (1015, 1079, "12/31/2024")],
    [(122, 1060, "TESTOWNER GAMMA"), (427, 1060, "3414-20"), (537, 1060, "-")],  # co-owner
    [(486, 1000, "$           1,500.00"), (962, 1000, "870.00")],  # the totals
])  # fmt: skip


def test_volusia_surplus_list() -> None:
    base = {"refund_per_order": None, "remit_to_state": "2024-12-31", "as_of": "2026-10-31"}
    assert volusia_surplus(VOLUSIA) == [
        {**base, "received": "2023-07-12", "cert": "6912-20", "owners": "TESTOWNER ALPHA",
         "deposit": "1,000.00", "fee": "30.00", "balance_after_fee": "970.00",
         "amount_paid": "100.00", "holds": "X", "remaining_balance": "870.00"},
        {**base, "received": "2023-08-23", "cert": "3414-20",
         "owners": "TESTOWNER BETA OF A LONG NAME | TESTOWNER GAMMA", "deposit": "500.00",
         "fee": "15.00", "balance_after_fee": "485.00", "amount_paid": "485.00", "holds": None,
         "remaining_balance": None},
    ]  # fmt: skip
    assert volusia_surplus(_pdf([[(10, 10, "nothing here")]])) == []


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.sales", "state": "OK", "county_fips": "40", "api": "listing",
        "parser": "okcounties", "url": "https://www.sites.test/",
        "site_urls": ["https://{site}.sites.test/sales",
                      "https://{site}.sites.test/sales/archived?page={page}"],
        "sites": {"delaware": "Delaware", "mccurtain": {"county": "McCurtain"}},
        "row_key": ["county", "case_number"], "county_name_field": "county",
        "address_split": {"field": "location", "prefix": "prop_"},
        "date_field": "sale_date", "uid": "row_key", "doc_type": "EXECUTION",
        "doc_type_raw": "sale", "consideration": "price_paid",
        "parties": [
            {"role": "debtor", "name": "defendant", "split": "; ", "cut_at": " Aka ",
             "address": {"line1": "prop_line1", "city": "prop_city", "state_const": "OK",
                         "zip": "prop_zip"}},
            {"role": "creditor", "name": "plaintiff"},
            {"role": "other", "name": "purchased_by"}],
        "skip_names": ["Plaintiff"],
        "parcel": {"kind": "pin", "field": "parcel"},
        "terms": {"summary": "s", "checked_on": "2026-12-01", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "z.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


def _client(routes: Mapping[str, bytes], seen: list[str] | None = None) -> Any:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if seen is not None:
            seen.append(url)
        return (200, routes[url], "") if url in routes else (404, b"", "")

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def test_listing_sites_pages_and_instruments(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    assert list(cls().partitions()) == [{"site": "delaware"}, {"site": "mccurtain"}]
    page2 = _ok_page({**CARD_B, "case": "CJ-2023-9", "case_label": "Case #", "account": ""})
    routes = {
        "https://delaware.sites.test/sales": _ok_page(CARD_A),
        "https://delaware.sites.test/sales/archived?page=1": _ok_page(CARD_B),
        "https://delaware.sites.test/sales/archived?page=2": page2,
        "https://delaware.sites.test/sales/archived?page=3": page2,  # repeats: the end
        "https://mccurtain.sites.test/sales": _ok_page(),
        "https://mccurtain.sites.test/sales/archived?page=1": _ok_page(),
    }  # fmt: skip
    seen: list[str] = []
    a = cls(_client(routes, seen))
    fetched = a.fetch(FetchRequest({"site": "delaware"}))
    assert seen == [u for u in routes if u.startswith("https://delaware")]
    body = json.loads(fetched.content)
    assert [r["row_key"] for r in body["rows"]] == [
        "Delaware-CJ-2015-147",
        "Delaware-CJ-2024-87",
        "Delaware-CJ-2023-9",
    ]
    assert body["rows"][0]["listing_url"] == "https://delaware.sites.test/sales"
    assert body["rows"][0]["prop_city"] == "Grove"
    out = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    inst = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["instrument_number"])
    assert [(r["instrument_number"], r["jurisdiction"], str(r["recorded_on"]),
             r["consideration"]) for r in inst] == [
        ("Delaware-CJ-2015-147", "40041", "2026-12-07", 90000),
        ("Delaware-CJ-2023-9", "40041", "2027-01-11", None),
        ("Delaware-CJ-2024-87", "40041", "2027-01-11", None)]  # fmt: skip
    names = {(r["raw_name"]) for t, r in out if t == "party"}
    assert names == {"Acme Bank", "Ann Roe", "Bo Roe", "Zed Loans, Llc", "Cy Poe"}
    lots = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert lots == {"40041-0000-27-016-013-0-002-01", "40041-0435-00-002-003-0-002-00"}
    empty = a.fetch(FetchRequest({"site": "mccurtain"}))
    assert json.loads(empty.content)["rows"] == [] and list(a.normalize(empty)) == []
    health = cls(_client(routes)).health()
    assert health.ok and "row_key" in health.shape
    quiet = {u: _ok_page() for u in routes}
    assert cls(_client(quiet)).health().detail == "no rows"
    with pytest.raises(LienConfigError, match="no site"):
        a.fetch(FetchRequest({"site": "nowhere"}))


def test_listing_reads_a_form_post() -> None:
    """The Massachusetts DOR lists: one form POST answers with the whole list as JSON."""
    from equity.adapters.http import PoliteClient
    from equity.adapters.registry import by_source_id

    posts: list[bytes] = []

    def post(url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> Any:
        posts.append(body)
        doc = {"typeId": "B", "businessList": [{"name": "TEST CO INC", "city": "BOSTON",
               "state": "MA", "zip": "021110000", "amount": 25001}]}  # fmt: skip
        return 200, json.dumps(doc).encode(), "application/json"

    a = by_source_id("ma.dor.tax_delinquent_businesses")(PoliteClient(  # type: ignore[call-arg]
        min_interval_s=0, transport=lambda u, h, t: (404, b"", ""), post_transport=post,
        sleep=lambda s: None))  # fmt: skip
    out = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"site": "all"})))]
    assert posts == [b"TypeId=B&Name=&CityName=&IsHomePage=false"]
    (inst,) = [r for t, r in out if t == "instrument"]
    assert inst["principal_amount"] == 25001
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"debtor", "creditor"}


def test_listing_single_url_json_and_errors(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parser="json", rows_key="allSales", url="https://j.test/Read.php",
               sites=None, site_urls=None, row_key=None, county_name_field=None,
               county_fips="40013", uid="case", date_field="date", consideration=None,
               amount="details", amount_in_text=True, address_split=None, parcel=None,
               parties=[{"role": "debtor", "name": "defendant"},
                        {"role": "creditor", "name": "plantiff"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert list(cls().partitions()) == [{"site": "all"}]
    doc = {"allSales": [{"case": "CJ-2026-68", "date": "2026-12-04", "plantiff": "Acme Bank",
                         "defendant": "Ann Roe", "details": "OWED $174,748.60"}]}  # fmt: skip
    a = cls(_client({"https://j.test/Read.php": json.dumps(doc).encode()}))
    out = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"site": "all"})))]
    inst = [r for t, r in out if t == "instrument"]
    assert [(r["instrument_number"], str(r["principal_amount"])) for r in inst] == [
        ("CJ-2026-68", "174748.60")
    ]
    assert cls().source_row()["access_method"] == "html"
    with pytest.raises(LienConfigError, match="HTTP 404"):
        cls(_client({})).fetch(FetchRequest({"site": "all"}))
    bad = lien_adapter_for(load_lien_config(_cfg(tmp_path, parser="nope")))
    with pytest.raises(LienConfigError, match="unknown listing parser"):
        bad(_client({"https://delaware.sites.test/sales": b"x"})).fetch(
            FetchRequest({"site": "delaware"})
        )


IN_NOTICE = """<html><style>p</style><p>NOTICE OF REAL PROPERTY TAX SALE Bidders must provide a
Certificate of Existence or Foreign Registration Statement. Dated: 09/09/2026
182600001 27-07-08-301- 008.000-001 $7,886.92 Doe, Jane E 1804 S Elm St Marion IN 46953
182600002 27-07-09-400-020.001-001 $687.93 Doe, Ann & John Wolf Creek Rd Marion IN 46953
182600004 27-07-09-400-020.002-001 $90.10 Acme Homes LLC Elm Resort Marion IN 46953 27-07-09-400-
020.002-001 and 27-07-09-400-020.003-001 are to be sold and redeemed together.
182600005 002-00186-00 $811.60 Roe Mary Lou adj to 648 N Pond Rd
182600006 002-00187-00 $811.60 Ro er, Mary Lou 14th St
182600007 002-00188-00 $811.60 Doe, Al 22% & Ann 78% 9 Elm St
182600008 002-00189-00 $811.60 Doe-Roe, Charles E W 14th St
Total Properties: {n} I hereby certify that the foregoing is a true list.</p></html>"""


def test_in_tax_sale_notice() -> None:
    """One dict per property; the owner only where the text shows where the name ends."""
    rows = in_tax_sale(IN_NOTICE.format(n=7).encode())
    assert [r["sale_no"][-1] for r in rows] == ["1", "2", "4", "5", "6", "7", "8"]
    assert [r["owner"] for r in rows] == [
        "Doe, Jane E",
        None,  # a road without a house number
        "Acme Homes LLC",
        "Roe Mary Lou",
        None,  # a word the file broke
        None,  # shares
        "Doe-Roe, Charles E",
    ]
    first, third = rows[0], rows[2]
    assert first["parcel"] == first["state_parcel"] == "27-07-08-301-008.000-001"
    assert (first["amount"], first["prop_zip"]) == ("7,886.92", "46953")
    assert first["listed_on"] == "2026-09-09"
    assert third["prop_zip"] == "46953" and third["together"].endswith("redeemed together.")
    assert rows[3]["state_parcel"] is None and rows[3]["parcel"] == "002-00186-00"
    assert rows[-1]["description"] == "Doe-Roe, Charles E W 14th St"
    # A file that garbles the words every notice prints garbles the names too.
    garbled = IN_NOTICE.format(n=7).replace("Certificate", "CerNficate")
    assert {r["owner"] for r in in_tax_sale(garbled.encode())} == {None}
    with pytest.raises(ValueError, match="lists 40 properties, 7 read"):
        in_tax_sale(IN_NOTICE.format(n=40).encode())


def test_ks_tax_notice() -> None:
    """One dict per amount, from after the treasurer's signature to the grand total."""
    page = """<style>p</style><p>BID OFF BY ME, AS COUNTY TREASURER TO TEST COUNTY FOR TAXES.
    THIS PUBLICATION IS RECORD AS OF JULY 31, 2026. A STATUTORY SALE BETWEEN THE COUNTY TREASURER
    AND THE COMMISSION.<br>A. CLERK<br>TEST COUNTY TREASURER</p><p>DOE, ANN/AL NC3231 FALLS
    BLK11 LTS13\u201116<br>200.41</p><p>ROE TRUST C/O AL POE VA4912 VA49121 BLK4 $1,044.44</p>
    <p>ROE, AL CN5009M1 MN 1/8 INT S7 T25 R16 1.76</p><p>Grand Totals: 1,246.61</p>"""
    base = {"care_of": None, "listed_on": "2026-07-31"}
    assert ks_tax_notice(page.encode()) == [
        {**base, "owner": "DOE, ANN/AL", "parcels": "NC3231",
         "legal": "FALLS BLK11 LTS13-16", "amount": "200.41"},
        {**base, "owner": "ROE TRUST", "care_of": "AL POE", "parcels": "VA4912 VA49121",
         "legal": "BLK4", "amount": "1,044.44"},
        {**base, "owner": "ROE, AL", "parcels": "CN5009M1", "legal": "MN 1/8 INT S7 T25 R16",
         "amount": "1.76"},
    ]  # fmt: skip
    assert ks_tax_notice(b"<p>nothing listed</p>") == []


def _ks_petition(*pages: str) -> bytes:
    """The pages' lines one under another (on one page: _pdf makes no more)."""
    lines = [line.strip() for page in pages for line in page.strip().split("\n")]
    return _pdf([[(40, 780 - 14 * i, line)] for i, line in enumerate(lines)])


KS_STAMP = """ELECTRONICALLY FILED
    2026 May 21 PM 3:22
    CASE NUMBER: {case}
    Parcel No. 9
    Tax ID No. 1-00001
    Al Roe, 1 Main St"""
KS_NOTE = """EXIBIT A
    (All amounts shown are estimates at the time of filing. Please contact the County
    Treasurer for exact amount due.)"""


def test_ks_tax_petition() -> None:
    """Exhibit A only: one dict per parcel still owing, across page breaks and label variants."""
    first = f"""{KS_NOTE}
    Parcel No. 1
    Tax ID No. 2041904045004000
    Legal Description: PARK ADDTN, LOT 1, Test
    County, KS
    Approximate Location: 604 W 4TH, PITTSBURG, KS 66762
    Delinquent Years: 2020-2024; Redemption Amount: $4,001.4
    Current Owners: DOE, ANN &
    BO ROE
    Parcel No. 2
    Tax ID No. 1073603008005000
    REDEEMED
    Parcel No: 3
    Tax ID #: CC2607
    Legal Description: TRACT SW4NE4 02-32-28 45% INT, Test County, KS
    Approximate Address: MEADE TWP, KS"""
    second = f"""{KS_NOTE}
    Years Delinquent: 2020, 2021
    Delinquent Amount: 793.35
    Owner(s): ROE TRUST C/O AL POE
    The United States of America may have an interest in the following parcels:"""
    rows = ks_tax_petition(_ks_petition(KS_STAMP.format(case="CRG-2026-CV-000002"), first, second))
    assert [r["parcel_no"] for r in rows] == ["1", "3"]
    assert rows[0] == {
        "case_no": "CRG-2026-CV-000002",
        "parcel_no": "1",
        "tax_id": "2041904045004000",
        "state_parcel": "019-204-19-0-40-45-004.00-0",  # as Crawford County's layer writes it
        "legal": "PARK ADDTN, LOT 1, Test County, KS",
        "location": "604 W 4TH, PITTSBURG, KS 66762",
        "line1": "604 W 4TH",
        "city": "PITTSBURG",
        "zip": "66762",
        "years": "2020-2024",
        "amount": "4,001.4",
        "owner": "DOE, ANN & BO ROE",
        "care_of": None,
        "listed_on": "2026-05-21",
    }
    third = rows[1]
    assert (third["tax_id"], third["state_parcel"]) == ("CC2607", None)
    assert third["legal"] == "TRACT SW4NE4 02-32-28 45% INT, Test County, KS"
    assert (third["years"], third["amount"]) == ("2020, 2021", "793.35")
    assert (third["owner"], third["care_of"]) == ("ROE TRUST", "AL POE")

    # Another county's layer writes the 16 digits; Harper prints them dashed, with a '-01' more.
    harper = first.replace("2041904045004000", "074-19-040-07-00600-0-01")
    stamp = KS_STAMP.format(case="HP-2026-CV-000029")
    assert ks_tax_petition(_ks_petition(stamp, harper, second))[0]["state_parcel"] == (
        "0741904007006000"
    )
    # A parcel whose amount is not where it should be is an error, not a paid parcel.
    with pytest.raises(ValueError, match="parcel 3: no amount"):
        ks_tax_petition(_ks_petition(stamp, first))


def test_county_sales_typo_amount_and_placeholder_date() -> None:
    """Benton County IA's '$123.456.78' is not read as $123.45, and Mahaska's 12/31/2069 is no
    date."""
    page = b"".join(
        b'<div class="sheriffSalesRow"><div class="salesDate">%s</div>'
        b'<div class="salesAddress">1 Main St<br>Vinton, IA 52349</div>'
        b'<div class="salesAmount">%s</div></div>' % (d, a)
        for d, a in ((b"1/5/2027", b"$123.456.78"), (b"12/31/2069", b"$1,234.56"))
    )
    assert [(r["sale_date"], r["judgment_amount"]) for r in county_sales(page)] == [
        ("2027-01-05", None), (None, "1234.56")]  # fmt: skip


def test_aspnet_grid_pages(tmp_path: Path) -> None:
    """Config gridview: page links are followed by their own form post to the last page."""

    def page(rows: list[str], link: int) -> bytes:
        body = "".join(f"<tr><td>{r}</td><td>1 Main St</td></tr>" for r in rows)
        return (
            '<input type="hidden" name="__VIEWSTATE" value="a&amp;b" /><table>'
            "<tr><th>Cited</th><th>Address</th></tr>" + body + "</table>"
            f'<a href="javascript:__doPostBack(&#39;grid&#39;,&#39;Page${link}&#39;)">{link}</a>'
        ).encode()

    # The last page links back only; asking for the page after it is an HTTP 500 there.
    pages = {"Page$2": page(["12-20-2026"], 3), "Page$3": page(["12-19-2026"], 2)}
    posted: list[dict[str, str]] = []

    def post(url: str, hdrs: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        posted.append(dict(urllib.parse.parse_qsl(body.decode())))
        return 200, pages[posted[-1]["__EVENTARGUMENT"]], "text/html"

    def get(url: str, hdrs: Any, timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (
            200, page(["12-21-2026", "12-21-2026"], 2), "text/html")  # fmt: skip

    cls = lien_adapter_for(load_lien_config(_cfg(
        tmp_path, api="html", parser=None, url="https://c.test/list", sites=None, site_urls=None,
        row_key=None, county_name_field=None, county_fips="46099", uid="cited", parties=[],
        us_dates=["cited"], date_field="cited", consideration=None, amount=None, parcel=None,
        address_split=None, gridview="grid")))  # fmt: skip
    a = cls(PoliteClient(min_interval_s=0, transport=get, post_transport=post))
    rows = json.loads(a.fetch(FetchRequest({"file": "all"})).content)["rows"]
    assert [r["cited"] for r in rows] == ["2026-12-21", "2026-12-21", "2026-12-20", "2026-12-19"]
    assert len(posted) == 2
    assert posted[0] == {"__VIEWSTATE": "a&b", "__EVENTTARGET": "grid",
                         "__EVENTARGUMENT": "Page$2"}  # fmt: skip


def test_ca_default_docx() -> None:
    def docx(*lines: str) -> bytes:
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        pars = "".join(
            "<w:p><w:r>" + "<w:tab/>".join(f"<w:t>{c}</w:t>" for c in line.split("|"))
            + "</w:r></w:p>" for line in lines)  # fmt: skip
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "word/document.xml", f"<w:document {ns}><w:body>{pars}</w:body></w:document>"
            )
        return buf.getvalue()

    rows = ca_default_docx(docx(
        "PROPERTY TAX DEFAULT (DELINQUENT) LIST",
        "1|DEF240000001|001-002-003-000|TESTOWNER ANN &amp; BOB JT|||1,552.31",
        "2|DEF240000002|001-002-004-000|TESTOWNER TRUST 1994|| 62.56"))  # fmt: skip
    assert [(r["item"], r["apn"], r["assessee"], r["amount"]) for r in rows] == [
        ("1", "001-002-003-000", "TESTOWNER ANN & BOB JT", "1,552.31"),
        ("2", "001-002-004-000", "TESTOWNER TRUST 1994", "62.56"),
    ]
    with pytest.raises(ValueError, match="after item 0"):
        ca_default_docx(docx("1|DEF240000001|001-002-003-000|TESTOWNER ANN"))


def test_gulf_surplus_reads_only_cases_marked_surplus() -> None:
    def case(number: str, status: str, amount: str) -> str:
        return (
            '<div class="shadow mb-2"><span>Sale Date</span> 08/27/25 at 11:00 AM EST'
            f"<span>Certificate No.</span><a>2022-1</a><span>Case No.</span><a>{number}</a>"
            f"<span>Parcel ID </span><a>00001-001R</a><strong>{status}</strong>"
            "<strong>Applicant</strong><br>TEST FUND LLC<strong>Owner</strong><br>TESTOWNER A"
            f"<br>TESTOWNER B<strong>Location</strong><p>1 TEST ST</p><p>TESTVILLE</p>{amount}"
            "</div>"
        )

    page = "<h1>Tax Deeds</h1>" + "".join(
        [
            case("2025-001", "surplus", "<strong>$5,788.56</strong><p>$1.00</p>"),
            case("2025-002", "cancelled", "<strong>$9.00</strong>"),
            case("2025-003", "surplus", ""),
        ]
    )
    assert gulf_surplus(page.encode()) == [
        {
            "sale_date": "2025-08-27",
            "certificate": "2022-1",
            "case_no": "2025-001",
            "parcel_id": "00001-001R",
            "applicant": "TEST FUND LLC",
            "owner": "TESTOWNER A TESTOWNER B",
            "property_address": "1 TEST ST TESTVILLE",
            "surplus": "$5,788.56",
        }
    ]


def test_edgecombe_foreclosures_reads_parcel_rows_only() -> None:
    def row(*cells: str) -> str:
        return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"

    page = "<table>" + "".join([
        row("PROPERTY DESCRIP.", "TWN SHP", "PARCEL", "STATUS", "FILE NO.", "", ""),
        row("1 TEST <br>St., Testville", "12", "1234-56-7890-00", "SALE 1/20/2027",
            "26CV009999-320 Ct 1", "", ""),
        row("2 TEST St.", "1", "1234-56-7891-00", "Pending", "", "", ""),
        row("LIST UPDATED 11/18/2026", "", "", "", "", "", ""),
    ]) + "</table>"  # fmt: skip
    assert edgecombe_foreclosures(page.encode()) == [{
        "address": "1 TEST St., Testville", "township": "12", "parcel_no": "1234-56-7890",
        "status": "SALE 1/20/2027", "case_no": "26CV009999-320", "sale_date": "2027-01-20",
    }]  # fmt: skip


def test_putnam_lands_skips_an_incomplete_case() -> None:
    head = "<tr><td>T.D. {}</td>\n<th>TESTOWNER A</th></tr><tr><td>&nbsp;</td><td>TEST LOT 1<br>"
    full = (
        "Parcel Number 01-02-03-0000-0040-0010</td><td>Auction date:<br>09/24/2025<br><br>\n"
        "Available for Purchase:<br>12/23/2025<br><br>Estimated Purchase Price:<br>$1,787.30<br>"
        "</td></tr>"
    )
    page = "<table>" + head.format("2018-0001") + full + head.format("2018-0002") + "</td></tr>"
    assert putnam_lands(page.encode()) == [
        {
            "case_no": "2018-0001",
            "name": "TESTOWNER A",
            "legal": "TEST LOT 1",
            "parcel_id": "01-02-03-0000-0040-0010",
            "auction_date": "2025-09-24",
            "available_date": "2025-12-23",
            "price": "$1,787.30",
        }
    ]


def _row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td><p>{c}</p></td>" for c in cells) + "</tr>"


def test_charleston_master_reads_reopened_and_two_parcel_sales() -> None:
    page = "<table>" + "".join(
        [
            _row("Date of Sale", "Plaintiff", "Defendant", "TMS", "Judgment", "Lien", "A", "B"),
            _row("JANUARY SALES", *[""] * 7),
            _row("01-05-27<br>26-00001", "TEST BANK", "TESTOWNER A",
                 "0000000145 &ndash; 0000000105<br>1 Test St", "$1,000.50<br>1<sup>st</sup> Bid - "
                 "$9.00", "1<sup>st</sup>", "x", "Ladson"),
            _row("01-05-27 REOPEN 02-04-27 24-00002", "TEST HOA", "TESTOWNER B",
                 "0000000200 2 Test St", "", "HOA LIEN", "x", ""),
        ]
    ) + "</table>"  # fmt: skip
    first, second = charleston_master(page.encode())
    assert first == {
        "sale_date": "2027-01-05",
        "reopen_date": None,
        "case_no": "26-00001",
        "plaintiff": "TEST BANK",
        "defendant": "TESTOWNER A",
        "tms": "0000000145",
        "address": "1 Test St",
        "judgment": "1,000.50",
        "lien": "1st",
        "area": "Ladson",
    }
    assert (second["reopen_date"], second["case_no"]) == ("2027-02-04", "24-00002")
    assert second["judgment"] is None


def test_horry_master_takes_the_parcel_from_the_land_records_link() -> None:
    def row(case: str, link: str) -> str:
        href = f'<a href="https://x.test/apps/LandRecords/?{link}">View</a>'
        return _row(case, "No", "1 Test St", href, "", "", "$5.00", "Mortgage", "Yes")

    page = "<h2>Monday, January 4, 2027</h2>" + row("2026Cp2600001", "PIN=1") + row("x", "PIN=2")
    page += row("2026CP2600003", "TMS=3")
    rows = horry_master(page.encode())
    assert [(r["case_no"], r["pin"], r["tms"], r["sale_date"]) for r in rows] == [
        ("2026CP2600001", "1", None, "2027-01-04"),
        ("2026CP2600003", None, "3", "2027-01-04"),
    ]
    assert rows[0]["judgment"] == "$5.00"


def test_kania_foreclosures_keeps_roll_parcels_only_where_the_numbers_match() -> None:
    def item(county: str, parcel: str, sale: str, bid: str) -> dict[str, object]:
        return {"options": {}, "value": {
            "county": county, "address": "1 TEST St<br />2 TEST St", "parcel": parcel,
            "saledatetime": sale, "openingbid": bid, "currentbid": "", "closedate": "",
            "propertytype": "Acreage", "courtfile": "26CV009999-790", "ourfile": "1"}}  # fmt: skip

    unset = "<span class='red'>Sale date not yet set</span>"
    rows = kania_foreclosures(json.dumps([
        item("Rowan", "503 021<br />034 017", "1/21/2027 11:00:00 AM", "$4,000.00"),
        item("Caldwell", "09 98 2 6", unset, ""),
        item("Rowan", "Multiple", unset, ""),
    ]).encode())  # fmt: skip
    assert [r["roll_parcel"] for r in rows] == ["503 021, 034 017", None, None]
    assert [r["parcel_no"] for r in rows] == ["503 021, 034 017", "09 98 2 6", None]
    assert [r["sale_date"] for r in rows] == ["2027-01-21", None, None]
    assert rows[0]["address"] == "1 TEST St 2 TEST St" and rows[0]["opening_bid"] == "$4,000.00"


def test_harnett_files_read_excel_text_cells() -> None:
    sales = (
        "ParcelNumber,DeedBook,DeedPage,InstrumentType,QualifiedCode,SalePrice,DeedDateRaw,"
        "GrantorName,GranteeName,DeedInstrumentNumber\n"
        '010203    0004,"=""04001""","=""0532""",WD,Q,"=""50000""","=""1/9/2020 12:00:00 AM""",'
        'TESTOWNER A,TESTOWNER B,"=""2020000001"""\n'
        '010203    0004,"=""00900""","=""0001""",WD,Q,"=""1""","=""1/9/1999 12:00:00 AM""",,,\n'
        '010203    0005,"=""04002""","=""0001""",QC,C,"=""0""","=""2/9/2020 12:00:00 AM""",,,\n'
    )
    rows = harnett_sales(sales.encode())
    assert [(r["deed_book"], r["deed_date"], r["price"]) for r in rows] == [
        ("04001", "2020-01-09", "50000"),
        ("04002", "2020-02-09", None),
    ]
    assert (rows[0]["grantor"], rows[0]["grantee"]) == ("TESTOWNER A", "TESTOWNER B")
    pins = "ParcelNumber,PinNumber\n010203    0004,0506-12-3456.000\n010203    0005,C\n"
    assert harnett_pins(pins.encode()) == [
        {"parcel_no": "010203    0004", "pin": "0506-12-3456.000"}
    ]
    bills = (
        "Tax Year,BillNumber,ParcelNumber,PropertyAddress,AccountName1,AccountName2,"
        "AccountAddress1,AccountAddress2,AccountCity,AccountState,AccountZipCode,"
        "OriginalBillamount,TotalDue\n"
        "2024,77,010203    0004,,TESTOWNER A,C/O TESTOWNER B,1 TEST ST,,TESTVILLE,NC,27000,9,12.5\n"
        "2024,78,010203    0005,,TESTOWNER A,TESTOWNER C,1 TEST ST,,TESTVILLE,NC,27000,9,1\n"
    )
    got = harnett_delinquent(bills.encode())
    assert [(r["bill_no"], r["levy_date"], r["owner2"], r["total_due"]) for r in got] == [
        ("2024-77", "2024-01-01", None, "12.5"),
        ("2024-78", "2024-01-01", "TESTOWNER C", "1"),
    ]


def test_listing_lookup_joins_a_second_file(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = {"url": "https://a.test/s", "parser": "json", "source_id": "nc.x.y",
           "lookup": {"url": "https://a.test/p", "parser": "harnett_pins", "key": "parcel_no",
                      "value": "pin", "by": "parcel_no", "field": "pin"}}  # fmt: skip

    class Page:
        status = 200
        url = "https://a.test"

        def __init__(self, content: bytes) -> None:
            self.content = content

    class Client:
        def get(self, url: str) -> Page:
            if url.endswith("/p"):
                return Page(b"ParcelNumber,PinNumber\nA1,0506-12-3456.000\n")
            return Page(b'[{"parcel_no": "A1"}, {"parcel_no": "A2"}]')

    adapter = LienAdapter.__new__(LienAdapter)
    monkeypatch.setattr(adapter, "config", cfg, raising=False)
    monkeypatch.setattr(adapter, "client", Client(), raising=False)
    monkeypatch.setattr(adapter, "source_id", "nc.x.y", raising=False)
    assert [r["pin"] for r in adapter.listing_rows("all")] == ["0506-12-3456.000", None]


def test_link_from_text_picks_the_link_by_its_words(monkeypatch: pytest.MonkeyPatch) -> None:
    page = (
        b'<a href="/View/1">2026 Tax Rates</a>'
        b'<a class="x" href="/View/2"><b>Delinquent&nbsp;Accounts</b> as of May 1, 2026</a>'
    )

    class Page:
        status = 200
        content = page

    class Client:
        def get(self, url: str) -> Page:
            return Page()

    adapter = LienAdapter.__new__(LienAdapter)
    monkeypatch.setattr(adapter, "client", Client(), raising=False)
    monkeypatch.setattr(adapter, "source_id", "nc.x.y", raising=False)
    link: dict[str, Any] = {"page": "https://a.test/", "pattern": "/View/[0-9]+"}
    monkeypatch.setattr(adapter, "config", {"link_from": link}, raising=False)
    assert adapter.file_url() == "https://a.test/View/1"
    link["text"] = "^Delinquent Accounts"
    assert adapter.file_url() == "https://a.test/View/2"
    adapter.config = {"url": "https://x.test/list", "link_from": link}
    assert adapter._site("") == (None, ["https://a.test/View/2"])  # a one-page listing too


def test_gaston_sales_keep_outcome_and_split_lots() -> None:
    page = (
        "<title>Previous Tax Foreclosure Sales</title>"
        "<p>Owner: TESTOWNER A<br>Parcel#: 100001 &amp; 100002<br>Sale Date: May 25th, 2021 at"
        " 10 am<br>Current Bid: $1,000.00<br>File Number: 20 M 1<br>Sale Closed- Property Sold</p>"
        "<p>Owner: TESTOWNER B<br>Parcel Number : 100003<br>Sale Date: May 6, 2021<br>"
        "Starting Bid (Subject to Change): $500.50<br>File Number: 20 M 2<br>"
        "Settled, Sale Cancelled</p>"
        "<p>Owner: TESTOWNER C<br>Parcel: 100004<br>Sale Date: May 7, 2021<br>File Number: 3</p>"
    )
    got = gaston_tax_sales(page.encode())
    assert [(r["parcel"], r["sale_day"], r["outcome"], r["current_bid"]) for r in got] == [
        ("100001", "2021-05-25", "SOLD", None),
        ("100002", "2021-05-25", "SOLD", None),
        ("100003", "2021-05-06", "ENDED", None),
        ("100004", "2021-05-07", "UNSTATED", None),
    ]
    assert got[2]["starting_bid"] == "500.50"
    now = gaston_tax_sales(b"<title>Tax Foreclosure Sales</title><p>Owner: TESTOWNER A</p>")
    assert now[0]["outcome"] == "OPEN"


def test_enrich_where_limits_the_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def get_json(client: Any, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        asked.append(params["where"])
        return {"features": [{"attributes": {"altparno": "1", "parno": "77"}}]}

    monkeypatch.setattr("equity.adapters.liens.get_json", get_json)
    adapter = LienAdapter.__new__(LienAdapter)
    spec = {"arcgis": "https://a.test/0", "key": "altparno", "field": "parcel",
            "columns": ["parno"], "where": "cnty = '1'"}  # fmt: skip
    monkeypatch.setattr(adapter, "config", {"enrich": spec}, raising=False)
    monkeypatch.setattr(adapter, "client", None, raising=False)
    monkeypatch.setattr(adapter, "source_id", "nc.x.y", raising=False)
    rows = adapter._enrich([{"parcel": "1"}, {"parcel": "2"}])
    assert [r["parno"] for r in rows] == ["77", None]
    assert asked == ["(cnty = '1') AND altparno IN ('1', '2')"]


def test_new_hanover_sales_with_and_without_title_row(monkeypatch: pytest.MonkeyPatch) -> None:
    deed = ["R1-1", "WM", "Residential", "Lot", "LOT 1", "1 TEST ST", "WILMINGTON",
            date(2023, 5, 4), 250000.0, 6634.0, "2902", "WD",
            "TESTOWNER A", "TESTOWNER B"]  # fmt: skip
    title = ["PARCEL", "TAXDI", "CLASS", "LAND USE CODE", "LEGAL", "ADDRESS", "CITY",
             "SALE DATE", "PRICE", "BOOK", "PAGE", "INSTR", "SELLER", "BUYER"]  # fmt: skip
    sheet: list[list[Any]] = [title, deed, [*deed[:9], "", "", *deed[11:]]]

    class Book:
        @staticmethod
        def from_filelike(_file: Any) -> Any:
            return Book()

        def get_sheet_by_index(self, _index: int) -> Any:
            return self

        def to_python(self) -> list[list[Any]]:
            return sheet

    monkeypatch.setattr("equity.adapters.sale_listings.CalamineWorkbook", Book)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("sales.xlsx", b"x")
    (row,) = new_hanover_sales(buf.getvalue())
    assert (row["sale_date"], row["price"], row["book"], row["page"]) == (
        "2023-05-04", "250000", "6634", "2902")  # fmt: skip
    assert (row["seller"], row["buyer"]) == ("TESTOWNER A", "TESTOWNER B")
    sheet[:] = [deed]
    assert len(new_hanover_sales(buf.getvalue())) == 1
    sheet[:] = [deed[:5]]
    with pytest.raises(ValueError, match="columns"):
        new_hanover_sales(buf.getvalue())


def _taylor_card(case: str, parties: str, address: str) -> str:
    cells = {"Sale Date": "01/07/2027", "Case Number": case, "Judgement Amount": "$1,250.50",
             "Parties": parties}  # fmt: skip
    body = "".join(f"<label>{k}</label> <strong>{v}</strong>" for k, v in cells.items())
    return (f"<div><label>Status</label> <strong>scheduled</strong>{body}"
            f'<label>Address</label> <a href="#">{address}</a></div>')  # fmt: skip


def test_taylor_foreclosures_drop_unknown_parties() -> None:
    page = _taylor_card("26-001 CA", "Testowner A. One A/K/A Testowner One; Unknown Spouse of "
                        "Testowner A. One; at al.", "1 TEST ST")  # fmt: skip
    page += _taylor_card("26-002 CA", "The Unknown Heirs, Devisees, and all Others Who May Claim "
                         "an Interest in the Estate of Testowner Two A/K/A T Two, Deceased, et al.",
                         "")  # fmt: skip
    one, two = taylor_foreclosures(page.encode())
    assert one == {"case_no": "26-001 CA", "status": "scheduled", "sale_date": "2027-01-07",
                   "judgment": "$1,250.50", "defendants": "Testowner A. One",
                   "address": "1 TEST ST"}  # fmt: skip
    assert (two["defendants"], two["address"]) == ("Estate of Testowner Two", None)


def test_suwannee_foreclosures_read_the_word_table() -> None:
    def row(*cells: str) -> str:
        tds = [f"<w:tc><w:p ><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in cells]
        return f"<w:tr>{''.join(tds)}</w:tr>"

    body = row("Case Number", "Sale Date", "Defendant(s) Name")
    body += row("2026-CA-1", "01/05/2027", "Testowner &amp; Mary Testowner, et al")
    body += row("2026-CA-20", "01/07/2027", "Test A. Owner, Jr, Testowner Homes, LLC")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:tbl>{body}</w:tbl>")
    rows = suwannee_foreclosures(buf.getvalue())
    assert [(r["case_no"], r["sale_date"], r["defendants"]) for r in rows] == [
        ("2026-CA-1", "2027-01-05", "Testowner Testowner | Mary Testowner"),
        ("2026-CA-20", "2027-01-07", "Test A. Owner, Jr | Testowner Homes, LLC"),
    ]


def test_catawba_parcel_file_gives_pins_and_sales() -> None:
    head = "PIN;lrk;owner;deed_bk;deed_pg;deed_date;sale_date;sale_amoun"
    rows = ["1;10;TESTOWNER A;100;5;2020-01-02;2020-01-02;5000",
            "2;11;TESTOWNER B;200;6;2022-03-04;2019-05-06;7000",
            "3;11;TESTOWNER B;200;6;2022-03-04; ;0",
            "4;12;TESTOWNER C;300;7;1999-01-01;1999-01-01;100"]  # fmt: skip
    data = "\n".join([head, *rows]).encode()
    assert catawba_parcels(data) == [{"account": "10", "pin": "1"}, {"account": "12", "pin": "4"}]
    first, second = catawba_last_sales(data)
    assert (first["book"], first["page"], first["price"]) == ("100", "5", "5000")
    # the later deed is not the sale's: its book and page are left out
    assert (second["sale_date"], second["book"], second["price"]) == ("2019-05-06", None, "7000")


def test_davidson_liens_read_both_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    left = [(37, "1"), (71, "TESTOWNER A"), (156, "L1"), (281, "1AC"), (306, "700300000019"),
            (369, "$1,000.50")]  # fmt: skip
    right = [(402, "2"), (436, "TESTOWNER B"), (521, "L2"), (645, "1AC"), (670, "1.13E+12"),
             (733, "$2.00")]  # fmt: skip
    line = [SimpleNamespace(x=float(x), text=t) for x, t in left + right]
    monkeypatch.setattr("equity.adapters.sale_listings.pdf_lines", lambda _c: [(0, line)])
    one, two = davidson_tax_liens(b"")
    assert (one["owner"], one["parcel"], one["amount"]) == (
        "TESTOWNER A", "0700300000019", "$1,000.50")  # fmt: skip
    assert (two["owner"], two["parcel"], two["amount"]) == ("TESTOWNER B", None, "$2.00")
    assert davidson_parcel("11342i0000025") == "11342I0000025"


def test_calhoun_cards() -> None:
    page = b"""<p>Status</p><p>scheduled</p><p>Sale Date</p><p>02/25/2027</p><p>Case Number</p>
    <p>26-20CA</p><p>Judgement Amount</p><p>$1,000.00</p><p>Address</p><p>Parcel ID</p><p>29-1N</p>
    <p>Status</p><p>scheduled</p><p>Case Number</p><p>26-21CA</p>"""
    one, two = calhoun_foreclosures(page)
    assert (one["case_no"], one["sale_date"], one["judgment"], one["parcel_id"]) == (
        "26-20CA", "2027-02-25", "$1,000.00", "29-1N")  # fmt: skip
    assert "address" not in one  # a blank field does not take the next label
    assert (two["case_no"], two["sale_date"]) == ("26-21CA", None)
    dixie = b"""<p>Status</p><p>scheduled</p><p>Case Number</p><p>15-2026-CA-1</p><p>Parties</p>
    <p>TEST BANK LLC VS TESTOWNER ONE A/K/A T ONE; UNKNOWN TENANT</p>"""
    [row] = calhoun_foreclosures(dixie)
    assert (row["plaintiff"], row["defendants"]) == ("TEST BANK LLC", "TESTOWNER ONE")


def test_holmes_cases_and_unnamed_defendants() -> None:
    page = """<p>26-1 CA \u2013 TEST BANK, INC v. TESTOWNER A. ONE A/K/A T ONE; UNKOWN SPOUSE OF X;
    UNKOWN TENANT #1</p><p><b>SALE DATE:</b> JANUARY 7, 2027</p><p><b>FINAL JUDGMENT AMOUNT:</b>
    $5.00</p><p><b>PARCEL ID:</b></p><p><b>PROPERTY ADDRESS:</b></p>
    <p>26-2 CC \u2013 BANK v. TESTOWNER TWO, TESTOWNER THREE, and TESTOWNER FOUR AND ALL OTHER
    PERSONS CLAIMING BY</p>""".replace("\n", " ")
    one, two = holmes_foreclosures(page.encode())
    assert (one["defendants"], one["sale_date"], one["judgment"]) == (
        "TESTOWNER A. ONE", "2027-01-07", "$5.00")  # fmt: skip
    assert "parcel_id" not in one and "address" not in one
    assert two["defendants"] == "TESTOWNER TWO | TESTOWNER THREE | TESTOWNER FOUR"


def test_robeson_auction() -> None:
    page = """<p>December 1, 2026 10:00 a.m. Courthouse</p><p>Parcel #0908</p><p>File #24M1-770
    \u2013 Heirs of Testowner One et al. Opening Bid: $8,200.00</p><p>Building Assessed Value:
    $30,400.00</p>""".replace("\n", " ")
    assert robeson_auctions(page.encode()) == [
        {"parcel": "0908", "file_no": "24M1-770", "owner": "Estate of Testowner One",
         "opening_bid": "8,200.00", "assessed": "30,400.00", "sale_date": "2026-12-01"}
    ]  # fmt: skip


def test_holmes_tax_deeds() -> None:
    page = b"""<p>Updated 12/16/2026</p><p>TD 2024-1 TESTOWNER</p><p>PARCEL ID:</p>
    <p>0929.00-000-000-008.000</p><p>OPENING BID:$2,901.07</p><p>SALE DATE:1/5/2027</p>
    <p>TD2024-2 TESTOWNER</p><p>PARCEL ID:</p><p>0936.04-001-00B-003.000</p>
    <p>OPENING BID:$ COMING SOON</p><p>SALE DATE: 1/12/2026</p>"""
    one, two = holmes_tax_deeds(page)
    assert (one["case_no"], one["opening_bid"], one["sale_date"]) == (
        "TD 2024-1", "2,901.07", "2027-01-05")  # fmt: skip
    # no bid yet, and a sale date before the page's own update is a misprint
    assert (two["parcel_id"], two["opening_bid"], two["sale_date"]) == (
        "0936.04-001-00B-003.000", None, None)  # fmt: skip
