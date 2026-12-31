"""West Virginia certified delinquent lands (WebForms) and the Pennsylvania list options that
came with it: date_parts, latest_first and forced_sale.status.latest. Offline, pseudonymous."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pytest
import yaml

from equity.adapters import wv_delinquent_lands as wv
from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.deeds import deed_adapter_for, load_deed_config
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import rightful_owner

from ..test_adapter_contract import check_contract

AT = datetime(2026, 12, 23, tzinfo=UTC)
ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "adapters"
F = "ctl00$FixedWidthContent$"


def _select(name: str, options: str) -> str:
    return f'<select name="{F}{name}" id="FixedWidthContent_{name}" class="x">{options}</select>'


def _span(name: str, n: int, text: str) -> str:
    return f'<span id="FixedWidthContent_gvCTSSearchResults_{name}_{n}">{text}</span>'


YEARS = (
    '<option selected="selected" value="">Choose Year</option><option value="2024">2024</option>'
)
HIDDEN = '<input type="hidden" name="__VIEWSTATE" value="vs" />'
HOME = HIDDEN + _select("YearDD", YEARS) + _select("CountyDD", "\n")
COUNTY_LIST = "".join(
    f'<option value="{n}">{name}</option>'
    for n, name in enumerate(["BARBOUR", "BERKELEY", *[f"C{i}" for i in range(50)]], 1)
)
YEAR_PAGE = HIDDEN + _select("YearDD", YEARS) + _select("CountyDD", COUNTY_LIST)


def _row(n: int, status: str, on: str, buyer: str) -> str:
    return (
        '<tr>\n<td align="left"><div class="fw-bold">BARBOUR</div>'
        + _span("lbCertNum", n, f"2025-C-00000{n}")
        + "</td><td>0000000058</td><td>"
        + _span("lblTaxpayer1", n, "TESTOWNER A &amp; B")
        + _span("lblTaxpayer2", n, "")
        + "</td><td>"
        + _span("lblDesc1", n, "LT 24")
        + f"</td><td>{buyer}</td><td>"
        + _span("lblAOStatus", n, status)
        + _span("lblAOSDate", n, on)
        + "</td><td></td><td></td>\n</tr>"
    )


TABLE = "<table>" + _row(1, "REDEEMED", "11/17/2025", "") + _row(2, "SOLD", "", "TESTBUYER LLC")


def _client(pages: Mapping[str, str]) -> tuple[PoliteClient, list[dict[str, list[str]]]]:
    posts: list[dict[str, list[str]]] = []

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, HOME.encode(), "text/html")

    def post(
        url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = parse_qs(body.decode(), keep_blank_values=True)
        posts.append(form)
        return 200, pages["search" if F + "SearchBTN" in form else "year"].encode(), "text/html"

    return PoliteClient(transport=get, post_transport=post, sleep=lambda _: None), posts


def test_a_county_search_posts_the_year_form_and_reads_the_table() -> None:
    client, posts = _client({"year": YEAR_PAGE, "search": TABLE})
    a = wv.WvCertifiedLands(client)
    got = a.fetch(FetchRequest({"tax_year": "2024", "county": "1"}))
    assert F + "CountyDD" not in posts[0]  # an empty drop-down is left out, as a browser does
    assert posts[0]["__EVENTTARGET"] == [F + "YearDD"]
    assert posts[1][F + "CountyDD"] == ["1"]
    rows = json.loads(got.content)["rows"]
    assert [(r["status"], r["redeemed_on"], r["buyer"]) for r in rows] == [
        ("REDEEMED", "2025-11-17", None),
        ("SOLD", None, "TESTBUYER LLC"),
    ]
    assert rows[0]["taxpayer1"] == "TESTOWNER A & B"
    out = list(a.normalize(got))
    assert Counter(r.row["doc_type"] for r in out if r.table == "instrument") == {
        "TAX_LIEN_STATE": 2,
        "RELEASE": 1,
    }
    assert Counter(r.row["role"] for r in out if r.table == "instrument_party")["other"] == 1


def test_a_county_missing_from_the_years_list_has_no_rows() -> None:
    client, posts = _client({"year": YEAR_PAGE, "search": TABLE})
    a = wv.WvCertifiedLands(client)
    got = a.fetch(FetchRequest({"tax_year": "2024", "county": "55"}))
    assert json.loads(got.content)["rows"] == [] and len(posts) == 1


def test_the_error_page_and_another_countys_rows_are_refused() -> None:
    client, _ = _client({"year": "<h1>Error Processing Page</h1>", "search": TABLE})
    a = wv.WvCertifiedLands(client)
    with pytest.raises(wv.SiteChanged, match="error page"):
        a.fetch(FetchRequest({"tax_year": "2024", "county": "1"}))
    client, _ = _client({"year": YEAR_PAGE, "search": TABLE})
    a = wv.WvCertifiedLands(client)
    with pytest.raises(wv.SiteChanged, match="another county"):
        a.fetch(FetchRequest({"tax_year": "2024", "county": "2"}))


def test_partitions_are_every_year_and_county() -> None:
    client, _ = _client({"year": YEAR_PAGE, "search": TABLE})
    parts = list(wv.WvCertifiedLands(client).partitions())
    assert len(parts) == 55 and parts[0] == {"tax_year": "2024", "county": "1"}


def _fixture_rows(sid: str, edit: Any = None) -> list[NormalizedRow]:
    path = next((FIXTURES / sid).glob("*.json"))
    data = json.loads(path.read_text("utf-8"))
    if edit:
        edit(data)
    body = json.dumps(data).encode()
    return list(by_source_id(sid)().normalize(Fetched(sid, "x", AT, 200, body, "application/json")))


def test_fixture_and_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    files = sorted((FIXTURES / wv.WvCertifiedLands.source_id).glob("*.json"))
    check_contract(wv.WvCertifiedLands, files, empty_db)


def test_a_continued_sheriff_sale_takes_its_latest_day() -> None:
    """One docket listed on two sale days: the later day's status and debt, one instrument."""

    def two_days(data: dict[str, Any]) -> None:
        first = {**data["rows"][0], "DisplayMonth": "2017-01-13T00:00:00",
                 "Disposition": "CONTINUED TO", "DebtAmount": 100.0}  # fmt: skip
        later = {**first, "DisplayMonth": "2017-03-10T00:00:00",
                 "Disposition": "SOLD TO PLAINTIFF", "DebtAmount": 120.0}  # fmt: skip
        data["rows"] = [first, later]

    out = _fixture_rows("pa.northampton.sheriff_sales", two_days)
    sale = [r.row for r in out if r.table == "forced_sale"]
    assert {s["status"] for s in sale} == {"held"}
    inst = [r.row for r in out if r.table == "instrument"]
    assert len(inst) == 1 and inst[0]["principal_amount"] == 120
    parcels = {r.row["parcel_uid"] for r in out if r.table == "instrument_parcel"}
    assert parcels == {"42095-N662A-6"}  # map, block and lot run together


def test_date_parts_make_one_date(tmp_path: Path) -> None:
    text = (ROOT / "config" / "deeds" / "pa.pike.last_sale.yaml").read_text()
    raw = yaml.safe_load(text) | {
        "date_field": "SALE_DATE",
        "date_format": {},
        "date_parts": {"SALE_DATE": {"year": "SYR", "month": "SMTH", "day": "SDAY"}},
        "uid": ["MAPNUM", "SALE_DATE"],
        "consideration": "SPRICE",
        "parties": [{"role": "grantor", "name": "GRANTR"}],
        "parcel": {"kind": "pin", "field": "MAPNUM", "county_fips": "42103"},
    }
    path = tmp_path / "pa.pike.last_sale.yaml"
    path.write_text(yaml.safe_dump(raw))
    cfg = load_deed_config(path)
    a = deed_adapter_for(cfg)()
    base = {"FID": 1, "MAPNUM": "S21-004-023-00", "SPRICE": 1000, "GRANTR": "TESTOWNER A"}
    rows = [{**base, "SYR": 2019, "SMTH": 7, "SDAY": 5}, {**base, "SYR": 0, "SMTH": 0, "SDAY": 0}]
    body = json.dumps({"layer": cfg["layer_url"], "rows": rows}).encode()
    out = a.normalize(Fetched(a.source_id, "x", AT, 200, body, "application/json"))
    assert [r.row["recorded_on"] for r in out if r.table == "instrument"] == [date(2019, 7, 5)]


def test_delaware_court_held_sale_money_rows() -> None:
    cell = '<td align="center"><div>{}</div></td>'.format
    tail = cell("1,682.63") + cell("03/07/2024") + cell("K23L-01-001")
    page = (
        "<table><tr><th>Last Name</th></tr><tr><td colspan='6'><h3>T</h3></td></tr>"
        f'<tr><td colspan="2">TESTCO &amp; Sons LLC</td><td>N/A</td>{tail}</tr>'
        f"<tr><td>Testowner</td><td>Ann;<br />Bob</td><td>1 Test St., Dover, 19904</td>{tail}</tr>"
        "<tr><td>Testowner</td><td>Bob</td><td>See: Testowner, Ann</td>"
        + cell("N/A") * 3
        + "</tr></table>"
    )
    rows = rightful_owner(page.encode())
    assert [r["owner"] for r in rows] == ["TESTCO & Sons LLC", "Testowner, Ann; Bob"]
    assert rows[0]["sale_address"] is None and rows[1]["sale_date"] == "2024-03-07"
    out = _fixture_rows("de.superior_court.sheriff_sale_surplus")
    sales = [r.row for r in out if r.table == "forced_sale"]
    assert {s["surplus_status"] for s in sales} == {"held"} and sales[0]["surplus_amount"] > 0
