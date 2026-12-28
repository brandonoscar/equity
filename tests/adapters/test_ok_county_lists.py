"""The Oklahoma County, OK Treasurer's delinquent tax notice, resale excess ledger and county
owned list (made-up people and accounts)."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb
import pytest

from equity import refresh
from equity.adapters import ok_county_lists
from equity.adapters.base import Fetched
from equity.adapters.ok_county_lists import okco_delinquent, okco_excess, okco_owned, okco_personal
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id
from equity.matching.resolve import debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SIDS = {
    "ok.oklahoma.personal_tax": "TAX_LIEN_STATE",
    "ok.oklahoma.tax_delinquent": "TAX_LIEN_STATE",
    "ok.oklahoma.excess_proceeds": "OTHER",
    "ok.oklahoma.county_owned": "OTHER",
}
HEAD = "Thursday, September 3 & 10, 2026 - "


def _column(page: int, x: float, *lines: str) -> list[Text]:
    return [Text(x, 1450.0 - 8 * i, s, page) for i, s in enumerate(lines)]


def _notice(count: str = "4", total: str = "461", last: str = "2") -> list[Text]:
    """Page 2 comes first in the file, and an entry runs over from page 1 onto it."""
    return [
        Text(18.0, 1485.0, last, 0),
        *_column(0, 18.0, "TESTOWNER", "Lot001 Blk002", "RE", "2025,2024", "...$250.50",
                 "TEST ACRES", "2ND ADDN", " 00-000-0004", "TESTOWNER D PT NE4 SEC 1",
                 "SA 2025 ...$10.25"),
        Text(482.0, 1485.0, HEAD, 1), Text(682.0, 1485.0, "1", 1),
        *_column(1, 18.0, "to wit:", f"Count:{count}.00", f"Total:{total}.00", "TEST ADDN",
                 " 00-000-0001", "TESTOWNER A &", "TESTOWNER B", "Lot001 Blk001 LOTS", "1 & 2",
                 "RE 2025,SA 2025", "...$100.00"),
        *_column(1, 117.0, " 00-000-0002", "TESTOWNER C", "Lot003 Blk001", "RE 2025 ...$100.00",
                 " 00-000-0003", "TESTOWNER E &"),
    ]  # fmt: skip


def test_delinquent_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ok_county_lists, "page_texts", lambda _pdf: _notice())
    a, b, c, d = okco_delinquent(b"")
    assert a == {
        "account": "00-000-0001", "parcel": "R000000001", "owner": "TESTOWNER A & TESTOWNER B",
        "legal": "Lot001 Blk001 LOTS 1 & 2", "subdivision": "TEST ADDN",
        "taxes": "RE 2025,SA 2025", "tax_year": "2025", "amount": "100.00",
        "list_date": "2026-09-03",
    }  # fmt: skip
    assert (b["owner"], b["taxes"], b["subdivision"]) == ("TESTOWNER C", "RE 2025", "TEST ADDN")
    assert (c["owner"], c["taxes"], c["amount"]) == (
        "TESTOWNER E & TESTOWNER", "RE 2025,2024", "250.50")  # fmt: skip
    # no 'Lot' line: the name and the land cannot be told apart
    assert (d["owner"], d["legal"]) == (None, "TESTOWNER D PT NE4 SEC 1")
    assert d["subdivision"] == "TEST ACRES 2ND ADDN"


@pytest.mark.parametrize("change", [{"count": "5"}, {"total": "999"}, {"last": "3"}])
def test_delinquent_notice_must_add_up(
    change: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ok_county_lists, "page_texts", lambda _pdf: _notice(**change))
    with pytest.raises(ValueError, match="okco_delinquent"):
        okco_delinquent(b"")


def _personal(total: str = "$1,111.00", page: str = "Page 2 - x") -> list[Text]:
    """Page 2 first in the file, every line printed twice, an entry running over a column."""
    texts = [
        Text(18.0, 1487.0, page, 0), Text(336.0, 1482.0, "LEGAL NOTICE TO THE PUBLIC", 0),
        *_column(0, 18.0, "TESTOWNER D (0000004)  10.00", "PERSONAL ONLY FIRE",
                 "TESTOWNER D (0000004)   1.00", f"TOTAL:      {total}", "COUNT:     4"),
        Text(460.0, 1487.0, "   Thursday, May 21st, 2026 - Page 1", 1),
        *_column(1, 23.5, "Published in The Journal Record May 21, 2026. Also appearing"),
        *_column(1, 250.0, "BUSINESS PERSONAL", "TESTOWNER A", "DBA TEST CAFE  (0000001) 1,000.00",
                 "TESTOWNER B"),
        *_column(1, 482.0, "TEST SHOP (0000002)  100.00", "PERSONAL ONLY"),
    ]  # fmt: skip
    return texts + texts


def test_personal_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ok_county_lists, "page_texts", lambda _pdf: _personal())
    a, b, c, d = okco_personal(b"")
    assert a == {
        "section": "BUSINESS PERSONAL", "account": "0000001", "owner": "TESTOWNER A",
        "second_name": "DBA TEST CAFE", "amount": "1,000.00", "list_date": "2026-05-21",
    }  # fmt: skip
    assert (b["owner"], b["second_name"]) == ("TESTOWNER B", "TEST SHOP")
    assert (c["section"], d["section"]) == ("PERSONAL ONLY", "PERSONAL ONLY FIRE")
    assert c["account"] == d["account"] and d["amount"] == "1.00"


@pytest.mark.parametrize("change", [{"total": "$1,111.01"}, {"page": "Page 3 - x"}])
def test_personal_notice_must_add_up(
    change: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ok_county_lists, "page_texts", lambda _pdf: _personal(**change))
    with pytest.raises(ValueError, match="okco_personal"):
        okco_personal(b"")


def _row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td nowrap><font>\n {c}</font></td>" for c in cells) + "</tr>"


def test_excess_and_owned() -> None:
    page = _row("RESALE YEAR", "ACCT NO", "OWNER NAME", "A", "B", "C") + _row(
        "2026", "000000001", "TESTOWNER A<br>TESTOWNER B", "$5.00", "$2.00", "$3.00")  # fmt: skip
    assert okco_excess(page.encode()) == [{
        "resale_year": "2026", "account": "000000001", "parcel": "R000000001",
        "owner": "TESTOWNER A | TESTOWNER B", "excess": "$5.00", "paid": "$2.00",
        "balance": "$3.00", "entry": "2026-000000001"}]  # fmt: skip
    page = _row("1", "1000-00-000-0002", '<a href="x">Map Parcel</a>', "N/A", "$0.00", "$470.00",
                "0 UNKNOWN OKC")  # fmt: skip
    assert okco_owned(page.encode()) == [{
        "parcel_no": "1000-00-000-0002", "parcel": "R000000002", "sale_time": "N/A",
        "initial_bid": "$0.00", "suggested_bid": "$470.00",
        "address": "0 UNKNOWN OKC"}]  # fmt: skip
    for parse in (okco_excess, okco_owned):  # a page with no rows is a fault, not an empty list
        with pytest.raises(ValueError, match="lists nothing"):
            parse(b"<table></table>")


@pytest.mark.parametrize("sid", sorted(SIDS))
def test_recorded_fixture_and_wiring(sid: str, empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)
    f = Fetched(sid, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(sid)().normalize(f)]
    deeds = [r for t, r in rows if t == "instrument"]
    lots = [r["parcel_uid"] for t, r in rows if t == "instrument_parcel"]
    assert {r["doc_type"] for r in deeds} == {SIDS[sid]} and len(deeds) == 12
    assert len(lots) == (0 if sid.endswith("personal_tax") else 12)
    assert all(p.startswith("40109-R") for p in lots)
    rule = refresh.rule_for(sid, refresh.rules())
    assert rule is not None and rule.mode == "listing"
    surplus = {r["surplus_status"] for t, r in rows if t == "forced_sale"}
    stages = {r["status_raw"] for t, r in rows if t == "tax_sale_event"}
    if sid.endswith("tax_delinquent"):
        assert debt_kinds()[sid] == "tax_delinquency" and stages == {"delinquent"}
    elif sid.endswith("excess_proceeds"):
        assert surplus == {"held", "paid"} and not stages
    elif sid.endswith("personal_tax"):
        assert debt_kinds()[sid] == "tax_delinquency" and not stages and not surplus
    else:
        assert stages == {"struck_off"} and not surplus
