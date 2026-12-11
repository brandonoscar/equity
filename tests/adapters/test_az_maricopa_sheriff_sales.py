"""Maricopa County, AZ sheriff's sales on CivilView (countyId=47): the Larimer CivilView layout
read through the lien config, an empty listing, the labelled synthetic fixture, and the
wiring (debt kind, AZ-MARICOPA run, daily listing refresh)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

import duckdb

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _client

SID = "az.maricopa.sheriff_sales"
URL = "https://salesweb.civilview.com/Sales/SalesSearch?countyId=47"
BANNER = (
    '<table style="width:100%"><tr><th><h1>Maricopa County, AZ - Foreclosure Sales Listing'
    "</h1><div>This site is provided as a public service by the Maricopa County Sheriffs "
    "Office.</div></th></tr></table>"
)


def _page(rows: list[tuple[str, str, str, str, str]]) -> bytes:
    """A CivilView listing page: the banner table, then the results table (with its hidden
    'View Details' column) or the 'No search results found' notice."""
    if not rows:
        body = "<h2><span>No search results found. Please modify your search.</span></h2>"
    else:
        cells = "".join(
            f'<tr><td class="hidden-print"><a href="/Sales/SaleDetails?PropertyId=1">View '
            f"Details</a></td><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td><td>{e}</td></tr>"
            for a, b, c, d, e in rows
        )
        body = ('<table class="table table-striped "><thead><tr><th class="hidden-print" '
                'aria-label="Property Link"></th><th>Sheriff #</th><th>Sales Date</th>'
                "<th>Plaintiff</th><th>Defendant</th><th>Address</th></tr></thead>"
                f"{cells}</table>")  # fmt: skip
    return f"<html><body>{BANNER}<form>{body}</form></body></html>".encode()


def _adapter(routes: Mapping[str, bytes]) -> Any:
    return by_source_id(SID)(client=_client(routes))


def test_config_is_the_larimer_civilview_config_for_county_47() -> None:
    cfg = by_source_id(SID).config
    larimer = by_source_id("co.larimer.sheriff_sales").config
    assert cfg["url"] == URL and cfg["state"] == "AZ" and cfg["county_fips"] == "04013"
    for key in ("api", "table", "us_dates", "address_split", "date_field", "uid", "doc_type",
                "doc_type_raw", "extra_pii"):  # fmt: skip
        assert cfg[key] == larimer[key], key
    assert [p["name"] for p in cfg["parties"]] == ["defendant", "plaintiff"]
    assert cfg["parties"][0]["address"]["state_const"] == "AZ"
    assert cfg["terms"]["checked_on"] == date(2026, 12, 10)


def test_listing_page_rows_become_execution_instruments() -> None:
    page = _page([
        ("27000501", "1/13/2027", "TESTOWNER BANK NA", "TESTOWNER ANN ROE",
         "10 TEST ST PHOENIX AZ 85003"),
        ("27000502", "1/20/2027", "TESTOWNER HOA INC", "TESTOWNER ZED LLC",
         "20 TEST ST MESA AZ 85201"),
    ])  # fmt: skip
    a = _adapter({URL: page})
    assert list(a.partitions()) == [{"file": "all"}]
    fetched = a.fetch(FetchRequest({"file": "all"}))
    rows = json.loads(fetched.content)["rows"]
    assert [(r["sheriff"], r["sales_date"], r["prop_zip"], r["prop_state"]) for r in rows] == [
        ("27000501", "2027-01-13", "85003", "AZ"),
        ("27000502", "2027-01-20", "85201", "AZ"),
    ]
    out = list(a.normalize(fetched))
    inst = [r.row for r in out if r.table == "instrument"]
    assert [(i["instrument_number"], i["doc_type"], i["recorded_on"], i["jurisdiction"])
            for i in inst] == [("27000501", "EXECUTION", date(2027, 1, 13), "04013"),
                               ("27000502", "EXECUTION", date(2027, 1, 20), "04013")]  # fmt: skip
    roles = sorted((r.row["role"], r.row["seq"]) for r in out if r.table == "instrument_party")
    assert roles == [("creditor", 1), ("creditor", 1), ("debtor", 1), ("debtor", 1)]
    addrs = [r.row for r in out if r.table == "address"]
    assert {(x["state"], x["zip5"]) for x in addrs} == {("AZ", "85003"), ("AZ", "85201")}


def test_an_empty_listing_reads_as_no_rows_not_an_error() -> None:
    a = _adapter({URL: _page([])})
    fetched = a.fetch(FetchRequest({"file": "all"}))
    assert json.loads(fetched.content)["rows"] == []
    assert list(a.normalize(fetched)) == []
    report = a.health()
    assert not report.ok and report.detail == "no rows"


def test_synthetic_fixture_is_labelled_and_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    assert [p.name for p in files] == ["synthetic.json"]
    data = json.loads(files[0].read_text())
    assert data["note"].startswith("SYNTHETIC, not recorded")
    assert all(r["defendant"].startswith("TESTOWNER") for r in data["rows"])
    check_contract(by_source_id(SID), files, empty_db)
    fetched = Fetched(SID, "file:x", datetime(2026, 12, 10, tzinfo=UTC), 200,
                      files[0].read_bytes(), "application/json")  # fmt: skip
    tables = [r.table for r in by_source_id(SID)().normalize(fetched)]
    assert tables.count("instrument") == 3 and tables.count("instrument_party") == 6


def test_wired_into_the_maricopa_run_with_a_kind_and_a_daily_snapshot() -> None:
    assert SID in STATES["AZ-MARICOPA"]["debtors"]
    assert STATES["AZ-MARICOPA"]["parcel_on_lien"] is True
    assert debt_kinds()[SID] == "foreclosure"
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing" and rule.listing_table == "instrument"
