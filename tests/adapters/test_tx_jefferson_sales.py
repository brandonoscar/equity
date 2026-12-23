"""Jefferson County, TX notice of delinquent tax sale (made-up properties, cases and people)."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb
import pytest

from equity.adapters import tx_jefferson_sales
from equity.adapters.base import Fetched
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id
from equity.adapters.tx_jefferson_sales import jeffco_sales
from equity.matching.resolve import debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "tx.jefferson.sheriff_sales"
X = (39.0, 56.0, 112.0, 185.0, 304.0, 477.0, 542.0)


def _lines(*rows: tuple[str, ...]) -> list[tuple[int, list[Text]]]:
    return [(0, [Text(X[i], 0.0, t, 0) for i, t in enumerate(r) if t]) for r in rows]


HEAD = ("Sale ", "Cause # ", "Acct #  ", "Style of Case")
SALE = [
    ("on the first Tuesday in December, 2026, the same being the 1st day",),
    HEAD,
    ("# ", "Judgment Date ", "Order Issue Date ", "Add'l Delinquent "),
    ("1", "23DCCV0001 ", "000000-000-", "TEST ISD, ET ", "Lot 1 in Block 2", "$60,000.00", "$21,0"),
    ("", "12/07/2023", "000001-00000 ", "AL ", "of Test Acres"),
    ("", "", "10/23/2026", "VS. TESTOWNER, ", "1 TEST ST, BEAUMONT, ", "$4,000.00"),
    HEAD,
    ("", "", "", "JANE, ET AL", "TX 77701-0001", "(2023-2025)"),
    ("2", "23DCCV0002 ", "000000-000-", "TEST ISD VS.TESTOWNER", "34 aka TR 1 per CAD A RD,",
     "$9.00", "$8.00*"),
    ("", "PULLED", "000002-00000", "", "BEAUMONT, TX 77705"),
    ("(any volume and page references, unless otherwise indicated",),
    ("3", "not a sale"),
]  # fmt: skip


def test_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = _lines(*SALE)
    lines[3][1].append(Text(566.0, 0.0, "00.00", 0))  # an amount broken into runs
    monkeypatch.setattr(tx_jefferson_sales, "pdf_lines", lambda _pdf: lines)
    a, b = jeffco_sales(b"")
    assert a == {
        "sale_key": "23DCCV0001-000000-000-000001-00000", "sale_date": "2026-12-01", "number": "1",
        "cause": "23DCCV0001", "account": "000000-000-000001-00000", "judged_on": "2023-12-07",
        "issued_on": "2026-10-23", "plaintiff": "TEST ISD, ET AL",
        "defendant": "TESTOWNER, JANE, ET AL", "legal": "Lot 1 in Block 2 of Test Acres",
        "line1": "1 TEST ST", "city": "BEAUMONT", "zip": "77701", "value": "60,000.00",
        "later_taxes": "4,000.00", "later_years": "2023-2025", "min_bid": "21,000.00",
        "status": None,
    }  # fmt: skip
    assert (b["status"], b["judged_on"], b["line1"], b["min_bid"]) == ("PULLED", None, None, "8.00")
    assert (b["plaintiff"], b["defendant"]) == ("TEST ISD", "TESTOWNER")


def test_a_missing_sale_number_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tx_jefferson_sales, "pdf_lines", lambda _p: _lines(*SALE[:3], *SALE[8:]))
    with pytest.raises(ValueError, match="sale numbers"):
        jeffco_sales(b"")
    monkeypatch.setattr(tx_jefferson_sales, "pdf_lines", lambda _p: _lines(("other",)))
    assert jeffco_sales(b"") == []


def test_recorded_fixture_and_wiring(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    f = Fetched(SID, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(SID)().normalize(f)]
    sales = [r for t, r in rows if t == "forced_sale"]
    assert len(sales) == 12 and {r["status"] for r in sales} == {"scheduled", "cancelled"}
    assert {r["doc_type"] for t, r in rows if t == "instrument"} == {"EXECUTION"}
    assert {r["role"] for t, r in rows if t == "instrument_party"} == {"debtor", "creditor"}
    assert debt_kinds()[SID] == "tax_delinquency"
