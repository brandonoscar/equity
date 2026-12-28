"""Colorado public trustee foreclosure reports: labelled PDF blocks, people split out of one
cell, weekly and monthly files as partitions (config/liens/co.*.foreclosure_*.yaml)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import liens
from equity.adapters.base import Fetched
from equity.adapters.liens import pdf_block_rows, split_people
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
NOTICES = ("co.arapahoe.foreclosure_notices", "co.jefferson.foreclosure_notices")


def _norm(sid: str) -> list[tuple[str, Mapping[str, Any]]]:
    (path,) = (FIXTURES / sid).glob("*.json")
    f = Fetched(sid, "x", datetime(2026, 12, 23, tzinfo=UTC), 200, path.read_bytes(),
                "application/json")  # fmt: skip
    return [(r.table, r.row) for r in by_source_id(sid)().normalize(f)]


@pytest.mark.parametrize("sid", NOTICES)
def test_notice_is_other_with_the_current_amount_and_its_sides(sid: str) -> None:
    out = _norm(sid)
    insts = [r for t, r in out if t == "instrument"]
    assert len(insts) == 3 and {i["doc_type"] for i in insts} == {"OTHER"}
    (path,) = (FIXTURES / sid).glob("*.json")
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    assert {i["principal_amount"] for i in insts} == {
        Decimal(r["current_amount"].replace(",", "")) for r in rows}  # fmt: skip
    assert {i["recorded_on"] for i in insts} == {date.fromisoformat(r["ned_date"]) for r in rows}
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    assert roles == {"creditor", "debtor", "owner", "other"}
    assert not [r for t, r in out if t == "forced_sale"]  # how a case ended is not printed


def test_open_foreclosures_are_sales_on_the_continued_date() -> None:
    sid = "co.clear_creek.foreclosure_notices"
    out = _norm(sid)
    (path,) = (FIXTURES / sid).glob("*.json")
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    insts = [r for t, r in out if t == "instrument"]
    assert {i["doc_type"] for i in insts} == {"NOTICE_OF_SALE"} and len(insts) == len(rows)
    assert {i["recorded_on"] for i in insts} == {
        date.fromisoformat(r["original_sale_date"]) for r in rows}  # fmt: skip
    sales = [r for t, r in out if t == "forced_sale"]
    days = [r["continued_date"] or r["original_sale_date"] for r in rows]
    assert sorted(s["scheduled_on"] for s in sales) == sorted(map(date.fromisoformat, days))


def test_presale_list_is_a_scheduled_trustee_sale() -> None:
    out = _norm("co.arapahoe.foreclosure_sales")
    insts = [r for t, r in out if t == "instrument"]
    sales = [r for t, r in out if t == "forced_sale"]
    assert {i["doc_type"] for i in insts} == {"NOTICE_OF_SALE"}
    assert Decimal("806171.47") in {i["principal_amount"] for i in insts}
    assert len(sales) == len(insts) == 3
    assert {(s["sale_type"], s["status"], s["scheduled_on"]) for s in sales} == {
        ("trustee_power_of_sale", "scheduled", date(2026, 12, 16))}  # fmt: skip


# One notice as two producers print it: Jefferson's puts the deed of trust's reception number
# before its label; Arapahoe's prints labels and values as separate runs.
def _notice(recorded: str) -> list[list[str]]:
    return [["Notices of Election and Demand Filed in Test County "],
            ["From December 02, 2026 Through December 08, 2026"],
            ["Foreclosure Number:", "0001-2026"],
            ["NED Date:", "12/04/2026", "Reception #:", "E0000001"],
            ["Original Sale Date:", "04/07/2027"],
            ["Deed of ", "Trust Date:", "07/31/2025", recorded],
            ["Re-Recording Date", "Re-Recorded #:"],
            ["Legal:", "LOT 1, TEST SUB. Also known as Address: 9 OLD ST"],
            ["Address:", "1 TEST ST, ", "Testville, CO 80000-1234"],
            ["Original Note Amt:", "$200,000.00", "LoanType:", "FHA"],
            ["Current Amount:", "$150,000.50", "As Of:", "11/18/2026"],
            ["Current Lender (Beneficiary):", "TESTBANK N.A."],
            ["Current Owner:", "TESTOWNER ONE"],
            ["Grantee (Lender On Deed of Trust):", "TESTBANK, NA DBA TEST"],
            ["Grantor (Borrower On Deed of Trust)", "TESTOWNER ONE, TESTOWNER TWO"],
            ["Publication:", "Test Paper"]]  # fmt: skip


@pytest.mark.parametrize("recorded", ["Recording Date:08/04/2025Reception #:E5000001",
                                      "Recording Date:08/04/2025E5000001Reception #:"])  # fmt: skip
def test_notice_blocks_read_both_print_orders(
    recorded: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = [Text(20.0 + 90 * j, 700.0 - 12 * i, run, 0)
             for i, line in enumerate(_notice(recorded)) for j, run in enumerate(line)]  # fmt: skip
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: texts)
    spec = by_source_id(NOTICES[0])().config["pdf_blocks"]
    names, row = pdf_block_rows(b"", spec)
    got = dict(zip(names, row, strict=True))
    assert got["foreclosure_no"] == "0001-2026" and got["ned_reception"] == "E0000001"
    assert (got["dot_recorded"], got["dot_reception"]) == ("08/04/2025", "E5000001")
    assert got["property"] == "1 TEST ST, Testville, CO 80000-1234"
    assert (got["original_amount"], got["current_amount"]) == ("200,000.00", "150,000.50")
    assert (got["owner"], got["borrower"]) == ("TESTOWNER ONE", "TESTOWNER ONE, TESTOWNER TWO")


def test_split_people() -> None:
    assert split_people("Test A Owner, Rob Owner Jr and Ann Roe") == [
        "Test A Owner", "Rob Owner Jr", "Ann Roe"]  # fmt: skip
    assert split_people("Test Owner, Jr., and Ann Roe") == ["Test Owner Jr.", "Ann Roe"]
    assert split_people("Test Owner and Ann Roe, as joint tenants") == ["Test Owner", "Ann Roe"]
    assert split_people("OWNER, TEST") == ["OWNER, TEST"]
    assert split_people("OWNER, ROE AND COMPANY LLC") == ["OWNER, ROE AND COMPANY LLC"]


def test_files_come_from_both_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    a = by_source_id("co.jefferson.foreclosure_notices")()
    pages = {"t=14": [("November 2026", "u1")], "t=7": [("12-17-2026", "u2")]}
    monkeypatch.setattr(
        a, "_links_on", lambda url, _pattern, _text=None: pages[url.rsplit("?", 1)[1]]
    )
    assert list(a.partitions()) == [{"file": "November 2026"}, {"file": "12-17-2026"}]
    assert a.file_url("12-17-2026") == "u2"
    with pytest.raises(liens.LienConfigError, match="no link for file"):
        a.file_url("12-24-2026")
