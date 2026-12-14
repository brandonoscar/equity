"""Thurston County, WA Sheriff's sale page: the Drupal accordion parser (section, title date,
property and remarks, the labelled body lines), one EXECUTION instrument per sale item with
the CITED PROPERTY address, the recorded fixture, and why it is in no match run yet."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import duckdb

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import PARSERS, accordion
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _client

SID = "wa.thurston.sheriff_sales"
URL = "https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales"


def _section(name: str, *items: str) -> str:
    return (f'<div><h2 class="rich-text h2"><div>{name}</div></h2><div class="rich-text">'
            '<p><strong>The creditor provides the opening bid ...</strong></p></div></div>'
            f'<div><div class="accordion paragraph-content"><div class="accordion-group">'
            f"{''.join(items)}</div></div></div>")  # fmt: skip


def _item(item_id: str, title: str, *lines: str) -> str:
    body = "".join(f"<p>{x}</p>" for x in lines)
    return (f'<div class="accordion-item"><button aria-controls={item_id} '
            f'id=accordion-{item_id} class="accordion-title"> {title} </button>'
            '<i class="fa-solid fa-chevron-down" role="presentation"></i></div>'
            f'<div class="accordion-text" id={item_id} role="region"><div class="text-long">'
            f"{body}</div></div>")  # fmt: skip


def _notice(name: str) -> str:
    return (
        'Public Notice of Sale:<span>&nbsp;</span><a href="/media/1" '
        'class="media-document extension-pdf"><i class="fa-regular"></i>'
        f"<span>{name}</span></a>"
    )


PAGE = ("<html><body><h1>Sheriff Sales</h1>"
        + _section("PERSONAL PROPERTY SALES", _item(
            "14001", "July 31, 2026 - 1990 TEST 60D/12 MOBILE HOME, LOCATED AT 10 TEST RD SE, "
            "Space #5, Olympia", "Cause No. 25-2-00001-34", _notice("TESTOWNER"),
            "Redemption: 0 month", "Opening Bid: $500.00", "Sold For: opening bid",
            "Sold To: Judgment Creditor"))
        + _section("REAL PROPERTY",
            _item("14002", "October 30, 2026 - 20 TEST DR NE, Olympia (CANCELLED)",
                  "Cause No. &nbsp;<span>26-2-00002-34&nbsp;</span>", _notice("TESTOWNER"),
                  "Redemption: &nbsp;12 months", "Opening Bid: &nbsp;$21,676.71",
                  "Sold For: &nbsp;tbd", "Sold To: &nbsp;tbd"),
            _item("14003", "December 5, 2025 - 30 TEST AVE SW, Tumwater - CONTINUED TO "
                  "01/02/2026", "Cause No: 25-2-00003-34", "Opening Bid: $105,000.00",
                  "Sold For: $112,500.00", "Sold To: Third Party"),
            _item("14004", "January 9, 2026 - VACANT LOT, TEST ROAD", "Cause No. 25-2-00004-34",
                  "Opening Bid: TBD"))
        + "</body></html>").encode()  # fmt: skip


def test_parser_reads_sections_titles_and_labelled_lines() -> None:
    assert PARSERS["accordion"] is accordion
    rows = accordion(PAGE)
    assert [(r["item"], r["section"], r["sale_date"], r["cause_no"]) for r in rows] == [
        ("14001", "PERSONAL PROPERTY SALES", "2026-07-31", "25-2-00001-34"),
        ("14002", "REAL PROPERTY", "2026-10-30", "26-2-00002-34"),
        ("14003", "REAL PROPERTY", "2025-12-05", "25-2-00003-34"),
        ("14004", "REAL PROPERTY", "2026-01-09", "25-2-00004-34"),
    ]
    home, cancelled, sold, land = rows
    assert home["property"] == "1990 TEST 60D/12 MOBILE HOME, LOCATED AT 10 TEST RD SE, " \
        "Space #5, Olympia"  # fmt: skip
    assert home["address"] == "10 TEST RD SE, Space #5, Olympia"
    assert (home["notice_name"], home["redemption"], home["opening_bid"]) == (
        "TESTOWNER",
        "0 month",
        "$500.00",
    )
    assert (home["sold_for"], home["sold_to"], home["price"]) == (
        "opening bid",
        "Judgment Creditor",
        "500.00",
    )  # sold for the opening bid
    assert (cancelled["address"], cancelled["status"]) == ("20 TEST DR NE, Olympia", "CANCELLED")
    assert cancelled["opening_bid"] == "$21,676.71" and cancelled["price"] is None
    assert (sold["address"], sold["status"]) == (
        "30 TEST AVE SW, Tumwater",
        "CONTINUED TO 01/02/2026",
    )
    assert (sold["price"], sold["sold_to"]) == ("112500.00", "Third Party")
    assert land["property"] == "VACANT LOT, TEST ROAD" and land["address"] is None


def test_sale_items_become_execution_instruments_at_the_cited_address() -> None:
    a = by_source_id(SID)(client=_client({URL: PAGE}))
    assert list(a.partitions()) == [{"site": "all"}]
    fetched = a.fetch(FetchRequest({"site": "all"}))
    rows = json.loads(fetched.content)["rows"]
    assert [(r["prop_line1"], r["prop_city"]) for r in rows] == [
        ("10 TEST RD SE, Space #5", "Olympia"), ("20 TEST DR NE", "Olympia"),
        ("30 TEST AVE SW", "Tumwater"), (None, None)]  # fmt: skip
    out = list(a.normalize(fetched))
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert sorted(inst) == ["25-2-00001-34-14001", "25-2-00003-34-14003",
                            "25-2-00004-34-14004", "26-2-00002-34-14002"]  # fmt: skip
    assert inst["25-2-00001-34-14001"]["doc_type_raw"] == "PERSONAL PROPERTY SALES"
    assert inst["26-2-00002-34-14002"]["doc_type_raw"] == "REAL PROPERTY"
    assert {i["doc_type"] for i in inst.values()} == {"EXECUTION"}
    assert {i["jurisdiction"] for i in inst.values()} == {"53067"}
    assert inst["25-2-00003-34-14003"]["recorded_on"] == date(2025, 12, 5)
    assert inst["25-2-00003-34-14003"]["consideration"] == 112500.0
    assert inst["26-2-00002-34-14002"]["consideration"] is None  # an opening bid is not a price
    parties = [r.row for r in out if r.table == "party"]
    assert {p["raw_name"] for p in parties} == {"CITED PROPERTY"}  # no debtor is named
    addrs = {(r.row["line1"], r.row["city"], r.row["state"]) for r in out if r.table == "address"}
    assert addrs == {("10 TEST RD SE SPACE 5", "OLYMPIA", "WA"), ("20 TEST DR NE", "OLYMPIA", "WA"),
                     ("30 TEST AVE SW", "TUMWATER", "WA")}  # fmt: skip


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    data = json.loads(files[0].read_text())
    assert all(r["sold_to"] is None or r["sold_to"].startswith("TESTOWNER") for r in data["rows"])
    f = Fetched(SID, "file:x", datetime(2026, 12, 10, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    tables = [r.table for r in by_source_id(SID)().normalize(f)]
    assert tables.count("instrument") == 12 and tables.count("party") == 12


def test_refreshed_with_a_kind_but_in_no_match_run_yet() -> None:
    assert debt_kinds()[SID] == "foreclosure"
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing"
    # CITED PROPERTY needs a run with parcel_on_lien; the WA run has none, and a Thurston run
    # waits on the parcel layer's use restriction (see the config's comment).
    assert not STATES["WA"].get("parcel_on_lien")
    assert not any(SID in run.get("debtors", []) for run in STATES.values())
