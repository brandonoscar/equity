"""San Bernardino County, CA Sheriff's property sales page: the WordPress label/value table
parser (a struck-out sale date, several properties and APNs in one sale, an APN on its own
row, a vehicle), the APN cut to the ca.sanbernardino.parcels key, and the wiring."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb

from equity import refresh
from equity.adapters.base import Fetched
from equity.adapters.registry import by_source_id
from equity.adapters.sale_listings import PARSERS, label_tables
from equity.matching.resolve import debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "ca.san_bernardino.sheriff_sales"


def _table(*rows: tuple[str, str]) -> str:
    cells = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows)
    return (f'<figure class="wp-block-table"><table class="has-fixed-layout"><tbody>{cells}'
            "</tbody></table></figure>")  # fmt: skip


PAGE = ("<html><body><h1>Sheriff Sales</h1>" + _table(
    ("Sale Date &amp; Time", "<s>11/10/2026 AT 10:00 AM </s> POSTPONED DATE TBD"),
    ("Sheriff&#8217;s No.", "2026000001"), ("Court Case No.", "CIVSB0000001"),
    ("Property ", "WHITE SUV TEST MAKE VIN: 1TEST000000000000"), ("", ""),
    ("Sale Notice", '<a href="https://sb.test/n1.pdf">View Sale Notice</a>'),
) + _table(
    ("Sale Date &amp; Time", "01/19/2027 AT 9:00AM"),
    ("Sheriff&#8217;s No.", "2026000002"), ("Court Case No.", "CIVSB0000002"),
    ("Property #1", "10 TEST ROAD, APPLE VALLEY, CA 92308<br />"
                    "APN: 3087-531-19-0-000; 3087-531-17-0-000"),
    ("Sale Notice", '<a href="https://sb.test/n2.pdf">View Sale Notice</a>'),
    ("Property #2", "20 TEST ROAD, APPLE VALLEY, CA 92307<br />APN:0463-381-63-0-000"),
    ("Sale Notice", '<a href="https://sb.test/n3.pdf">View Sale Notice</a>'),
) + _table(
    ("Sale Date &amp; Time", "01/19/2027 AT 10:00AM &#8211; rescheduled from 10/19/2026"),
    ("Sheriff&#8217;s No.", "2025000003"), ("Court Case No.", "25STCP00001/CIVRS0000003"),
    ("Property ", "30 TEST AVENUE, ETIWANDA CA 91739"), ("", "APN: 0225-122-62-0000"),
    ("Sale Notice", '<a href="https://sb.test/n4.pdf">View Sale Notice</a>'),
) + "<table><tr><td>Not a sale</td><td>x</td></tr></table></body></html>").encode()  # fmt: skip


def test_parser_reads_each_property_of_each_sale() -> None:
    assert PARSERS["label_tables"] is label_tables
    rows = label_tables(PAGE)
    assert [r["sale_key"] for r in rows] == ["2026000001-1", "2026000002-1", "2026000002-2",
                                             "2025000003-1"]  # fmt: skip
    car, first, second, moved = rows
    # no new date: the struck one
    assert (car["sale_date"], car["struck_date"], car["status"]) == ("2026-11-10",) * 2 + (
        "POSTPONED",
    )
    assert car["address"] is None and car["apn"] is None  # a vehicle
    assert first["apn"] == "3087-531-19-0-000; 3087-531-17-0-000"
    assert first["address"] == "10 TEST ROAD, APPLE VALLEY, CA 92308"
    assert first["notice_url"] == "https://sb.test/n2.pdf"
    assert (second["apn"], second["notice_url"]) == ("0463-381-63-0-000", "https://sb.test/n3.pdf")
    assert second["case_number"] == "CIVSB0000002" and second["sale_date"] == "2027-01-19"
    assert moved["sale_date"] == "2027-01-19" and moved["status"] == "SCHEDULED"
    assert moved["apn"] == "0225-122-62-0000"  # on its own row, label empty
    assert moved["address"] == "30 TEST AVENUE, ETIWANDA, CA 91739"
    assert label_tables(b"<html><body><p>No sales.</p></body></html>") == []


def test_recorded_fixture_loads_and_links_parcels(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    f = Fetched(SID, "file:x", datetime(2026, 12, 15, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    out = list(by_source_id(SID)().normalize(f))
    inst = [r.row for r in out if r.table == "instrument"]
    assert len(inst) == 5 and {i["doc_type"] for i in inst} == {"EXECUTION"}
    lots = sorted(r.row["parcel_uid"] for r in out if r.table == "instrument_parcel")
    assert len(lots) == 8  # one sale lists five APNs
    # ca.sanbernardino.parcels ParcelNumber: the APN's first 9 digits
    assert "06071-308753119" in lots and "06071-022512262" in lots
    assert {r.row["role"] for r in out if r.table == "instrument_party"} == {"other"}


def test_wired_with_a_kind_and_a_daily_snapshot() -> None:
    assert debt_kinds()[SID] == "foreclosure"
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing"
