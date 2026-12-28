"""CountySuite Sheriff sale lists (Pennsylvania counties). Offline, invented names."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters import countysuite_sales as cs
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import check_contract

FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
ROOT = cs.SITES["dauphin"]["root"]
PAGE = """<select id="SaleCategory"><option selected="selected" value="8">Real Estate Sale</option>
</select><select id="SaleId"><option value="3">Thursday, January 9, 2020</option>
<option value="9">Thursday, December 8, 2016</option>
<option value="7">Thursday, March 12, 2020</option></select>"""
HEAD = "<table><thead><tr><th>Case No.</th><th>Case Participants</th></tr></thead><tbody>"
NONE = HEAD + '<tr><td colspan="7">No listings were found</td></tr></tbody></table>'


def _row(case: str, defendant: str, upi: str, judgment: str, status: str) -> str:
    address = f"12 TEST ST<br/>APT 3<br/>TESTVILLE, PA 17000SS<br/>TEST BOROUGH<br/>UPI#: {upi}"
    link = '<a href="/SaleListing/PropertySales/Poster/77">x</a>'
    parties = f"TEST BANK<br/> vs. <br/>{defendant}"
    cells = (case, parties, "TEST LAW FIRM<br/>555-0100", address, judgment, "$0.00", status, link)
    return "<tr>" + "".join(f"<td>\n {c}\n</td>" for c in cells) + "</tr>"


TABLES = {
    "3": HEAD
    + _row("2019-CV-00001-MF<br/>(5)", "TESTOWNER, ANN AND TESTOWNER, BOB",
           "06-010-011; 06-010-010", "$1,500.25", "Postponed<br/>(3/12/2020)")
    + _row("2019-CV-00002<br/>(6)", "THE UNKNOWN HEIRS OF ANN TESTOWNER AND BOB TESTOWNER",
           "06-010-012", "", "Cancelled<br/>(1/2/2020)"),
    "7": HEAD + _row("2019-CV-00001-MF<br/>(5)", "TESTOWNER, ANN AND TESTOWNER, BOB",
                     "06-010-011", "", "Active (P)"),
}  # fmt: skip


def _adapter(tables: Mapping[str, str]) -> cs.CountySuiteSales:
    def transport(
        url: str, headers: Mapping[str, str], timeout: float
    ) -> tuple[int, bytes, dict[str, str]]:
        if url.endswith("/robots.txt"):
            return 404, b"", {}
        if url == ROOT:
            return 200, PAGE.encode(), {}
        return 200, tables[url.split("&id=")[1].split("&")[0]].encode(), {}

    client = PoliteClient(transport=transport, sleep=lambda s: None)
    adapter = by_source_id("pa.dauphin.sheriff_sales")(client)
    assert isinstance(adapter, cs.CountySuiteSales)
    return adapter


def test_one_execution_per_docket_with_its_latest_day() -> None:
    adapter = _adapter(TABLES)
    assert list(adapter.partitions()) == [{"sales": "all"}]
    fetched = adapter.fetch(FetchRequest({"sales": "all"}))
    rows = list(adapter.normalize(fetched))
    ins = {r.row["instrument_number"]: r.row for r in rows if r.table == "instrument"}
    assert set(ins) == {"2019-CV-00001-MF", "2019-CV-00002"}  # the 2016 day is not read
    first = ins["2019-CV-00001-MF"]
    assert first["doc_type"] == "EXECUTION"
    assert str(first["recorded_on"]) == "2020-01-09"
    # the latest day prints no judgment: its other day's is kept
    assert str(first["principal_amount"]) == "1500.25"
    assert ins["2019-CV-00002"]["principal_amount"] is None
    sales = {str(r.row["scheduled_on"]): r.row for r in rows if r.table == "forced_sale"}
    assert sales["2020-03-12"]["status"] == "unknown"  # still Active on a day that has passed
    assert sales["2020-01-09"]["status"] == "cancelled"
    lots = [r.row for r in rows if r.table == "instrument_parcel"]
    assert len({r["parcel_uid"] for r in lots}) == 3
    parties = Counter(r.row["role"] for r in rows if r.table == "instrument_party")
    assert parties["creditor"] == 2 and parties["debtor"] == 3


def test_rows_read_from_a_table() -> None:
    row = cs.table_rows(TABLES["7"], "2020-03-12", "2020-03-01", "dauphin")[0]
    assert row["status"] == "Active (P)"  # the day is still to come
    assert (row["street"], row["city"], row["zip"]) == ("12 TEST ST, APT 3", "TESTVILLE", "17000")
    assert (row["municipality"], row["sale_number"], row["poster"]) == ("TEST BOROUGH", "5", "77")
    assert cs.table_rows(NONE, "2020-03-12", "2020-03-01", "dauphin") == []
    with pytest.raises(cs.SiteChanged):
        cs.table_rows("<html>an error page</html>", "2020-03-12", "2020-03-01", "dauphin")


@pytest.mark.parametrize(
    ("county", "upi", "want"),
    [
        ("centre", "28-003-,055-,0000-;SF;ASP;2BDR", "28-003-,055-,0000-"),
        ("centre", "17-416-007;1995; 2 STORY", "17-416-,007-,0000-"),
        ("centre", "7-11B-57", None),
        ("centre", "07-11B-057; 34-04-003A", "07-011B,057-,0000- | 34-004-,003A,0000-"),
        ("lancaster", "250-54047-0-0000", "2505404700000"),
        ("lebanon", "01-2339477-368063-0000", "01-2339477-368063-0000"),
        ("monroe", "09.13A.1.134/ 09.13A.1.19", "09.13A.1.134 | 09.13A.1.19"),
        ("perry", "120,017.01-034.000", "120,017.01-034.000"),
        ("cumberland", "21-07-0467-012", None),
        ("franklin", "06-1E21S-042.-000000 AND 06-1E21S-043.-000000",
         "06-1E21S-042.-000000 | 06-1E21S-043.-000000"),
        ("franklin", "09-0C13.-030A.-000000", "09-0C13.-030A.-000000"),
        ("dauphin", "NONE GIVEN", None),
    ],
)  # fmt: skip
def test_parcel_ids(county: str, upi: str, want: str | None) -> None:
    page = HEAD + _row("1", "TESTOWNER, ANN", upi, "", "Active")
    row = cs.table_rows(page, "2027-01-01", "2026-12-23", county)[0]
    assert row["parcels"] == want


@pytest.mark.parametrize(
    ("printed", "docket", "number"),
    [
        ("CV-2024-0927 WRIT 2026-12", "CV-2024-0927", "WRIT 2026-12"),
        ("2025-CV-0855 (ATTY 25-1_KNW)", "2025-CV-0855", "ATTY 25-1_KNW"),
        ("4842 CV 2024<br/>((1))", "4842 CV 2024", "1"),
        ("CV 2024-100", "CV 2024-100", None),
    ],
)
def test_docket_numbers(printed: str, docket: str, number: str | None) -> None:
    page = HEAD + _row(printed, "TESTOWNER, ANN", "", "", "Active")
    row = cs.table_rows(page, "2027-01-01", "2026-12-23", "perry")[0]
    assert (row["docket"], row["sale_number"]) == (docket, number)


def test_days_of_a_further_category() -> None:
    body = b'[{"SaleId": 40, "SaleDisplayName": "Thursday, May 28, 2026", "SaleDate": "x"}]'
    assert cs.category_days(body) == [("40", "2026-05-28")]


def test_defendants() -> None:
    assert cs.defendants("TESTOWNER, ANN AND TESTOWNER, BOB") == ["TESTOWNER, ANN",
                                                                 "TESTOWNER, BOB"]  # fmt: skip
    for whole in ("TESTOWNER, ANN AND BOB", "TEST AND SONS LLC",
                  "ANN TESTOWNER AND BOB TESTOWNER, HEIRS OF CAL TESTOWNER"):  # fmt: skip
        assert cs.defendants(whole) == [whole]


@pytest.mark.parametrize("county", sorted(cs.SITES))
def test_fixture_meets_the_contract(county: str, empty_db) -> None:  # type: ignore[no-untyped-def]
    adapter = by_source_id(f"pa.{county}.sheriff_sales")
    files = sorted((FIXTURES / adapter.source_id).glob("*.json"))
    check_contract(adapter, files, empty_db)
    fetched = Fetched(adapter.source_id, "x", datetime(2026, 12, 23, tzinfo=UTC), 200,
                      files[0].read_bytes(), "application/json")  # fmt: skip
    counts = Counter(r.table for r in adapter().normalize(fetched))
    assert counts["instrument"] >= 1 and counts["forced_sale"] == counts["instrument"]
    assert counts["instrument_party"] >= 2


def test_health_and_dates() -> None:
    assert _adapter(TABLES).health().ok
    assert cs.sale_days(PAGE)[0] == ("9", "2016-12-08")
    assert date.fromisoformat(cs.FIRST_DAY) < datetime.now(UTC).date()
