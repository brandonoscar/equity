"""Berks County PA monthly sales workbooks and weekly deed reports. Offline, invented names."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from equity.adapters import berks_deeds as b
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

SALES, DEEDS = "pa.berks.property_sales", "pa.berks.deed_transactions"
RESULTS = "pa.berks.sheriff_sale_results"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"


def _client(page: str) -> PoliteClient:
    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        return 200, page.encode() if url in (b.PAGE, b.SALES_PAGE, b.SHERIFF_PAGE) else b"file", ""

    return PoliteClient(transport=get, sleep=lambda s: None)


def _sale(number: str, parcel: str, price: str = "90000", who: str = "TESTOWNER ANN") -> list[str]:
    cells = dict.fromkeys(b._SALES_COLUMNS, "")
    cells |= {"recorded_date": "2026-05-04", "instrument_number": number, "parcel_id": parcel,
              "sale_price": price, "seller": who, "buyer": "TESTBUYER LLC",
              "mail_line1": "1 TEST ST", "mail_city": "TESTVILLE", "mail_state": "PA",
              "mail_zip": "19601", "steb_code": "00"}  # fmt: skip
    return ["1", *cells.values()]


HEAD = ["#", *b._SALES_COLUMNS.values()]


def test_sales_workbook(monkeypatch: pytest.MonkeyPatch) -> None:
    table = [
        ["No SALES", "title row"],
        [c.replace("VAL14", "Total ASMT") for c in HEAD],
        _sale("2026000001", "01530600000001"),
        _sale("2026000001", "01530600000002"),
        _sale("2026000002", "01530600000003", "5000"),
        _sale("2026000002", "01530600000004", "7000", "TESTOWNER BOB"),
        _sale("", "01530600000005T62", "1"),
    ]
    monkeypatch.setattr(b, "xlsx_table", lambda _: table)
    page = '<a href="/getmedia/x-1/MAY-2026-STEB-Website.xlsx">May</a>'
    adapter = by_source_id(SALES)(_client(page))
    rows = list(adapter.normalize(adapter.fetch(FetchRequest({"poll": "first"}))))
    deeds = {r.row["instrument_number"]: r.row for r in rows if r.table == "instrument"}
    # One deed for two parcels; a number with two prices is two sales; no number, no deed.
    assert {k: float(d["consideration"]) for k, d in deeds.items()} == {
        "2026000001": 90000,
        "2026000002-01530600000003": 5000,
        "2026000002-01530600000004": 7000,
    }
    assert {d["doc_type"] for d in deeds.values()} == {"DEED"}
    lots = Counter(r.row["instrument_uid"] for r in rows if r.table == "instrument_parcel")
    assert sorted(lots.values()) == [1, 1, 2]


def test_sales_workbook_without_its_columns_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(b, "xlsx_table", lambda _: [HEAD[:-1]])
    with pytest.raises(b.SiteChanged, match="VAL14"):
        b.sales_rows(b"")


def _line(page: int, *runs: tuple[int, str]) -> tuple[int, list[SimpleNamespace]]:
    return page, [SimpleNamespace(x=x, text=t) for x, t in runs]


def _report(total: int) -> list[tuple[int, list[SimpleNamespace]]]:
    return [
        _line(1, (300, "Real Estate Transactions Report")),
        _line(1, (40, "Instrument Type"), (560, "Property Address")),
        _line(
            1,
            (40, "2026000009"),
            (120, "12/17/2026"),
            (200, "ANN TESTOWNER"),
            (380, "TESTBUYER"),
            (560, "01530600000001"),
            (740, "$90,000.00"),
            (850, "TEST TOWNSHIP"),
        ),
        _line(1, (40, "DEED"), (200, "ESTATE"), (560, "01530600000002 PART"), (740, "$90,000.00")),
        _line(1, (380, "BOB TESTBUYER"), (560, "1 TEST ST")),
        _line(1, (40, "Exempt Reason: None")),
        _line(2, (300, "Real Estate Transactions Report")),
        _line(2, (40, "Instrument Type")),
        _line(
            2,
            (40, "2026000010"),
            (120, "12/18/2026"),
            (200, "CAL TESTOWNER"),
            (380, "TESTBUYER LLC"),
            (560, "22"),
            (740, "$1.00"),
        ),
        _line(2, (40, "DEED -SHERIFF"), (560, "TEST RD"), (740, "$0.00")),
        _line(2, (40, "Exempt Reason: Family")),
        _line(2, (40, f"TOTAL NUMBER OF DEEDS = {total}")),
    ]


def test_weekly_report(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(b, "pdf_lines", lambda _: _report(2))
    page = '<a href="/getmedia/x-1/12-13-2026-to-12-19-2026.pdf">Week</a>'
    adapter = by_source_id(DEEDS)(_client(page))
    fetched = adapter.fetch(FetchRequest({"poll": "first"}))
    one, two = json.loads(fetched.content)["rows"]
    assert one["grantors"] == "ANN TESTOWNER ESTATE"
    assert one["grantees"] == "TESTBUYER | BOB TESTBUYER"
    assert one["parcel_ids"] == "01530600000001, 01530600000002"
    assert (one["property_address"], one["recorded_date"]) == ("1 TEST ST", "2026-12-17")
    # A district alone names no lot.
    assert (two["parcel_ids"], two["property_address"]) == ("", "TEST RD")
    assert (two["instrument_type"], two["exempt_reason"]) == ("DEED -SHERIFF", "Family")
    rows = list(adapter.normalize(fetched))
    assert sum(r.table == "instrument" for r in rows) == 2


def test_a_report_with_another_total_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(b, "pdf_lines", lambda _: _report(3))
    with pytest.raises(b.SiteChanged, match="read 2 deeds of 3"):
        b.report_rows(b"")


def test_sheriff_sale_results(monkeypatch: pytest.MonkeyPatch) -> None:
    day = _line(1, (300, "May 8, 2026"))
    sale = [(53, "*22-00001"), (120, "1200"), (158, "1 TEST ST, TESTVILLE, PA 19601")]
    lines = [
        day,
        _line(
            1, *sale, (419, "01530600000001"), (507, "$ "), (515, "2,444.39"), (573, "Plaintiff")
        ),
        _line(1, (53, "-----"), (120, "----"), (158, "2 TEST ST"), (419, "01530600000002")),
        _line(
            1,
            (53, "22-00002"),
            (120, "1201"),
            (158, "3 TEST ST"),
            (419, "01530600000003"),
            (507, "$3,000 (Min Bid)"),
            (573, "TESTBUYER LLC"),
        ),
    ]
    monkeypatch.setattr(b, "pdf_lines", lambda _: lines)
    page = "".join(
        f'<a href="/getmedia/{n}.pdf">x</a>' for n in ("a/May-8,-2026", "b/May-8,-2026_Amended")
    )
    assert b.result_links(page) == [("2026-05-08", f"{b.HOST}/getmedia/b/May-8,-2026_Amended.pdf")]
    adapter = by_source_id(RESULTS)(_client(page))
    rows = list(adapter.normalize(adapter.fetch(FetchRequest({"poll": "first"}))))
    sales = [r.row for r in rows if r.table == "instrument"]
    assert sorted(float(s["consideration"]) for s in sales) == [2444.39, 3000]
    assert {r.row["status"] for r in rows if r.table == "forced_sale"} == {"held"}
    assert sum(r.table == "instrument_parcel" for r in rows) == 3
    # The plaintiff buying in is not a name.
    assert sum(r.table == "instrument_party" for r in rows) == 1
    monkeypatch.setattr(b, "pdf_lines", lambda _: [day, _line(1, *sale)])
    with pytest.raises(b.SiteChanged, match="no price"):
        b.result_rows(b"", "2026-05-08")


def test_a_page_without_files_fails() -> None:
    with pytest.raises(b.SiteChanged, match="no files"):
        by_source_id(DEEDS)(_client("<html></html>")).fetch(FetchRequest({"poll": "first"}))


def test_fixture_names_are_invented() -> None:
    keys = ("seller", "seller2", "buyer", "buyer2", "grantors", "grantees", "sold_to")
    for path in [p for sid in (SALES, DEEDS, RESULTS) for p in (FIXTURES / sid).glob("*.json")]:
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert all(row[k].startswith("TEST") for k in keys if row.get(k))
