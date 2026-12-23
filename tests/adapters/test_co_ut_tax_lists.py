"""County delinquent tax lists printed as PDFs: Grand and Routt CO (columns of account blocks,
the parcel looked up by account in the state's parcel layer) and Utah County UT."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import liens
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.liens import pdf_block_rows
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id

from .test_liens import _client

FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
# source: county, amount field, parcel field, characters dropped from it, the list's date
LISTS: dict[str, tuple[str, str, str, str, date]] = {
    "co.boulder.tax_lien_sale": ("08013", "balance", "parcel_number", "", date(2026, 11, 13)),
    "co.grand.tax_lien_sale": ("08049", "total_due", "parcel_id", "", date(2026, 10, 31)),
    "co.jefferson.tax_lien_sale": ("08059", "total_due", "parcel_id", "", date(2026, 11, 12)),
    "co.routt.tax_lien_sale": ("08107", "total_due", "parcel_id", "", date(2026, 10, 30)),
    "ut.beaver.delinquent_taxes": ("49001", "amount", "parcel", "", date(2025, 12, 12)),
    "ut.emery.delinquent_taxes": ("49015", "amount", "parcel", "", date(2025, 12, 30)),
    "ut.millard.delinquent_taxes": ("49027", "amount", "parcel", "", date(2025, 12, 31)),
    "ut.utah.delinquent_taxes": ("49049", "balance_due", "serial", ":", date(2026, 12, 23)),
}  # fmt: skip


@pytest.mark.parametrize("sid", LISTS)
def test_each_account_is_one_tax_lien_with_its_total_and_owner(sid: str) -> None:
    fips, total, pin, drop, listed = LISTS[sid]
    (path,) = (FIXTURES / sid).glob("*.json")
    f = Fetched(sid, "x", datetime(2026, 12, 23, tzinfo=UTC), 200, path.read_bytes(),
                "application/json")  # fmt: skip
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    out: list[tuple[str, Mapping[str, Any]]] = [
        (r.table, r.row) for r in by_source_id(sid)().normalize(f)
    ]
    insts = [r for t, r in out if t == "instrument"]
    assert len(insts) == len(rows) == 3
    assert {(i["doc_type"], i["jurisdiction"]) for i in insts} == {("TAX_LIEN_STATE", fips)}
    assert {i["recorded_on"] for i in insts} == {listed}
    assert sorted(i["principal_amount"] for i in insts) == sorted(
        Decimal(r[total].replace(",", "")) for r in rows)  # fmt: skip
    assert sum(r["role"] == "debtor" for t, r in out if t == "instrument_party") >= 3
    pins = {r[pin].replace(drop, "") if drop else r[pin] for r in rows if r[pin]}
    assert {r["parcel_uid"] for t, r in out if t == "instrument_parcel"} == {
        f"{fips}-{p}" for p in pins}  # fmt: skip


def _texts(columns: Mapping[float, list[str]]) -> list[Text]:
    return [Text(x, 700.0 - 12 * i, line, 0)
            for x, lines in columns.items() for i, line in enumerate(lines)]  # fmt: skip


def test_grand_reads_both_columns_and_unwraps_the_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: _texts({
        36.0: ["R000001 OWNER TEST A & ", "OWNER ROE ", "Subd: TEST SUB Lot: 1 ",
               "Tax $100.00 Interest $7.00 Penalty $0.00 Other ", "$32.00", "Total Due: $139.00"],
        324.0: ["M000002TESTCO LLC", "8.40 ACRES IN SEC 9 ",
                "Tax $1,000.00 Interest $70.00 Penalty $0.00 Other ", "$32.00",
                "Total Due: $1,102.00"],
    }))  # fmt: skip
    spec = by_source_id("co.grand.tax_lien_sale")().config["pdf_blocks"]
    names, *rows = pdf_block_rows(b"", spec)
    got = [dict(zip(names, r, strict=True)) for r in rows]
    assert [(g["account"], g["owner"], g["legal"], g["other"], g["total_due"]) for g in got] == [
        ("R000001", "OWNER TEST A & OWNER ROE", "Subd: TEST SUB Lot: 1", "32.00", "139.00"),
        ("M000002", "TESTCO LLC", "", "32.00", "1,102.00"),
    ]


def test_routt_block_has_the_mailing_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: _texts({
        36.0: ["R0000001 TESTOWNER, ANN (JT)", "PO BOX 1", "TESTVILLE, CO 80000-1234",
               "LOT 1 TEST SUB", "1 TEST WAY",
               "Tax $1.00 Interest $0.10 Penalty $0.00 Other $67.00", "Total Due: $68.10"],
    }))  # fmt: skip
    names, row = pdf_block_rows(b"", by_source_id("co.routt.tax_lien_sale")().config["pdf_blocks"])
    got = dict(zip(names, row, strict=True))
    assert (got["owner"], got["mail_line1"], got["mail_csz"], got["legal"], got["total_due"]) == (
        "TESTOWNER, ANN (JT)", "PO BOX 1", "TESTVILLE, CO 80000", "LOT 1 TEST SUB 1 TEST WAY",
        "68.10")  # fmt: skip


def test_the_parcel_is_looked_up_by_account_in_its_own_county(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layer = {"features": [{"attributes": {"account": "R0000001", "parcel_id": "900000001"}}]}
    a = by_source_id("co.routt.tax_lien_sale")(_client({
        "DocumentCenter": b"%PDF", "MapServer/0/query": json.dumps(layer).encode()}))  # fmt: skip
    listed = [{"account": "R0000001"}, {"account": "P0000002"}]
    monkeypatch.setattr(a, "_file_rows", lambda _content: listed)
    asked: list[str] = []
    real = liens.get_json
    monkeypatch.setattr(liens, "get_json", lambda client, url, params: (
        asked.append(params["where"]), real(client, url, params))[1])  # fmt: skip
    rows = json.loads(a.fetch(FetchRequest({})).content)["rows"]
    assert [r["parcel_id"] for r in rows] == ["900000001", None]
    assert asked == ["account IN ('P0000002', 'R0000001') AND countyFips IN ('107')"]
