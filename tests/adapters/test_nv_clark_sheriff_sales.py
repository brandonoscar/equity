"""Clark County, NV Sheriff Civil Section sale pages: the div-table parser (the 2022-on layout
with the case, address lines and APN one per line, and the 2013-2021 'CASE / ADDRESS, LV, NV'
one-liner), every year page read into one partition, continued sales merged, the APN joined
to the nv.clark.parcels parcel_uid, and the wiring (debt kind, NV-COUNTIES run, refresh)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import duckdb

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import PARSERS, clark_sales
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _client

SID = "nv.clark.sheriff_sales"
HEAD = ("<div><div><strong>Date</strong></div><div><strong>Case Info/Property</strong></div>"
        "<div><strong>Legal Firm</strong></div><div><strong>Status</strong></div>"
        "</div>")  # fmt: skip


def _row(day: str, prop: str, firm: str, status: str) -> str:
    return f"<div><div>{day}</div><div>{prop}</div><div>{firm}</div><div>{status}</div></div>"


def _page(*rows: str, cls: str = "table bordered align-center same-width-column") -> bytes:
    other = _row("1/1/2020", "X-1", "", "")  # a second table: not read
    return (f'<html><body><div class="intro"><p>Sheriff\'s Sales</p></div><div class="{cls}">'
            f'{HEAD}{"".join(rows)}</div><div class="table">{HEAD}{other}'
            "</div></body></html>").encode()  # fmt: skip


NEW = _page(
    _row("01/07/2026", "<p>A-24-000101-C</p><p>10 TEST ST</p><p>LAS VEGAS, NV 89149</p>"
         "<p>APN:125-18-000-001</p>", "<p>TESTOWNER LAW</p><p>702-555-0100</p>",
         "SCHEDULED 9:00 AM"),
    _row("01/07/2026", "<p>A-18-000102-C</p><p>CHOSE IN ACTION</p>",
         "<p>TESTOWNER CHTD</p><p>702-555-0101</p>", "[[CANCELLED]]"),
    _row("01/21/2026", "<p>A-23-000103-F</p><p>20 TEST AVE</p><p>HENDERSON NV 89052</p>"
         "<p>APN: 177-18-000-002</p>", "TESTOWNER LAW GROUP<br>702-555-0102",
         "$424,428.25 - PLTF/CREDITOR'S ATTY"),
    _row("07/23//2025", "<p>CHOSE IN ACTION</p><p>22-00014-NMC</p>", "TESTOWNER LLP",
         "CONTINUED"),
)  # fmt: skip
OLD = _page(
    _row("1/6/2016 @ 9 a.m.", "A-13-000201- C / 30 TEST DR., LV, NV",
         "TESTOWNER LLP (702) 555-0103", "$136,710.00 - PLTF ATTY"),
    _row("1/20/2016 @9:45 a.m.", "A-13-000202-C | XXV; 40 TEST CT., APT C, NLV, NV",
         "TESTOWNER LLP (702) 555-0103", "CONT'D TO 3/9/16 @ 9 AM"),
    _row("1/21/2016 @ 9:30 a.m.", "06-A000203 / VACANT LAND ON TEST RD", "", "CANCELLED"),
    cls="table no-header bordered",
)  # fmt: skip


def test_parser_reads_the_2022_on_layout() -> None:
    assert PARSERS["clark_sales"] is clark_sales
    rows = clark_sales(NEW)
    assert [(r["sale_date"], r["case_number"], r["apn"], r["address"], r["status"], r["price"])
            for r in rows] == [
        ("2026-01-07", "A-24-000101-C", "125-18-000-001", "10 TEST ST, LAS VEGAS, NV 89149",
         "SCHEDULED 9:00 AM", None),
        ("2026-01-07", "A-18-000102-C", None, None, "CANCELLED", None),
        ("2026-01-21", "A-23-000103-F", "177-18-000-002", "20 TEST AVE, HENDERSON, NV 89052",
         "SOLD", "424428.25"),
        ("2025-07-23", "22-00014-NMC", None, None, "CONTINUED", None),
    ]  # fmt: skip
    first, chose, sold, second_line = rows
    assert first["sale_key"] == "A-24-000101-C-125-18-000-001"
    assert first["firm"] == "TESTOWNER LAW 702-555-0100"
    assert first["property"] == "10 TEST ST, LAS VEGAS, NV 89149"
    assert chose["property"] == "CHOSE IN ACTION"
    assert chose["sale_key"].startswith("A-18-000102-C-")
    assert len(chose["sale_key"]) == len("A-18-000102-C-") + 10  # case + digest of the property
    assert sold["buyer"] == "PLTF/CREDITOR'S ATTY"
    assert sold["firm"] == "TESTOWNER LAW GROUP 702-555-0102"
    assert second_line["property"] == "CHOSE IN ACTION"


def test_parser_reads_the_2013_to_2021_one_line_layout() -> None:
    rows = clark_sales(OLD)
    assert [(r["sale_date"], r["case_number"], r["property"], r["address"], r["status"])
            for r in rows] == [
        ("2016-01-06", "A-13-000201-C", "30 TEST DR., LV, NV", "30 TEST DR., LV, NV", "SOLD"),
        ("2016-01-20", "A-13-000202-C", "40 TEST CT., APT C, NLV, NV",
         "40 TEST CT., APT C, NLV, NV", "CONT'D TO 3/9/16 @ 9 AM"),
        ("2016-01-21", "06-A000203", "VACANT LAND ON TEST RD", None, "CANCELLED"),
    ]  # fmt: skip
    assert rows[0]["price"] == "136710.00" and rows[0]["buyer"] == "PLTF ATTY"
    assert all(r["apn"] is None for r in rows)  # no APNs before 2025: the address is the key


def test_a_page_without_a_table_reads_as_no_rows() -> None:
    assert clark_sales(b"<html><body><p>No sales scheduled.</p></body></html>") == []


def test_every_year_page_is_one_partition_and_continued_sales_merge() -> None:
    cls = by_source_id(SID)
    urls = cls.config["sites"]["clark"]["urls"]
    assert urls[0].endswith("/2027-sales") and urls[-1].endswith("/2013-sales")
    assert [u[-10:-6] for u in urls] == [str(y) for y in range(2027, 2012, -1)]
    continued = _page(
        _row("12/03/2025", "<p>A-24-000101-C</p><p>10 TEST ST</p><p>LAS VEGAS, NV 89149</p>"
             "<p>APN: 125-18-000-001</p>", "TESTOWNER LAW", "CONTINUED"))  # fmt: skip
    empty = b"<html><body><p>No sales.</p></body></html>"
    routes = dict.fromkeys(urls, empty) | {urls[1]: NEW, urls[2]: continued, urls[-4]: OLD}
    seen: list[str] = []
    a = cls(client=_client(routes, seen))
    assert list(a.partitions()) == [{"site": "clark"}]
    fetched = a.fetch(FetchRequest({"site": "clark"}))
    assert seen == urls  # every year page, newest first, an empty one included
    body = json.loads(fetched.content)
    assert body["site"] == "clark" and len(body["rows"]) == 8
    assert {r["county"] for r in body["rows"]} == {"Clark"}
    out = list(a.normalize(fetched))
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert len(inst) == 7  # the 2025 listing of A-24-000101-C is the same sale, continued
    merged = inst["A-24-000101-C-125-18-000-001"]
    assert merged["recorded_on"] == date(2025, 12, 3) and merged["jurisdiction"] == "32003"
    assert {i["doc_type"] for i in inst.values()} == {"EXECUTION"}
    assert inst["A-23-000103-F-177-18-000-002"]["consideration"] == 424428.25
    parcels = sorted(r.row["parcel_uid"] for r in out if r.table == "instrument_parcel")
    assert parcels == ["32003-12518000001", "32003-17718000002"]  # nv.clark.parcels PARCEL
    parties = [r.row for r in out if r.table == "party"]
    assert {p["raw_name"] for p in parties} == {"CITED PROPERTY"}
    assert {r.row["role"] for r in out if r.table == "instrument_party"} == {"other"}
    addrs = {(r.row["line1"], r.row["city"], r.row["zip5"]) for r in out if r.table == "address"}
    assert ("10 TEST ST", "LAS VEGAS", "89149") in addrs
    assert ("20 TEST AVE", "HENDERSON", "89052") in addrs


def test_the_parcel_key_is_the_parcels_layer_key() -> None:
    """The sale's APN without dashes, under 32003, is how nv.clark.parcels keys parcel_uid."""
    path = next((ADAPTER_FIXTURES / "nv.clark.parcels").glob("*.json"))
    f = Fetched("nv.clark.parcels", "file:x", datetime(2026, 12, 10, tzinfo=UTC), 200,
                path.read_bytes(), "application/json")  # fmt: skip
    uids = [r.row["parcel_uid"] for r in by_source_id("nv.clark.parcels")().normalize(f)
            if r.table == "parcel"]  # fmt: skip
    raw = {f"32003-{x['PARCEL']}" for x in json.loads(path.read_text())["attributes"]}
    assert uids and set(uids) == raw


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    f = Fetched(SID, "file:x", datetime(2026, 12, 10, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    tables = [r.table for r in by_source_id(SID)().normalize(f)]
    assert tables.count("instrument") == 13 and tables.count("instrument_parcel") == 10


def test_wired_into_the_nevada_run_with_a_kind_and_a_daily_snapshot() -> None:
    assert SID in STATES["NV-COUNTIES"]["debtors"]
    assert STATES["NV-COUNTIES"]["parcel_on_lien"] is True
    assert debt_kinds()[SID] == "foreclosure"
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing"
