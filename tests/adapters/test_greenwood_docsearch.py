"""Greenwood County Document Search (JSON) adapter, on synthetic answers (pseudonymized
names)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import day_index as di
from equity.adapters import greenwood_docsearch as gw
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec

DAY = date(2025, 6, 2)
AT = datetime(2026, 12, 18, 12, tzinfo=UTC)
BASE = "https://county.test/"
CONFIG = di.DayIndexConfig(
    platform=gw.PLATFORM,
    source_id="sc.testcounty.recorder_index",
    name="Test County SC documents",
    state="SC",
    county_name="Greenwood",
    county_fips="45047",
    base_url=BASE,
    first_day=date(2016, 12, 11),
    index_lag_days=14,
    skip_names=frozenset(),
    codes={"Deed": CodeSpec("DEED", "grantor", "grantee"),
           "Mortgage": CodeSpec("MORTGAGE", "borrower", "lender"),
           "SC Tax Lien": CodeSpec("TAX_LIEN_STATE", "debtor", "creditor")},
    creditor_sides={},
    excluded=frozenset({"Death Certificate"}),
    terms={"url": BASE, "summary": "test", "checked_on": "x", "robots_checked_on": "x",
           "cost_model": "free"},
    consideration_doc_types=frozenset({"DEED"}),
    amount_doc_types=frozenset({"TAX_LIEN_STATE"}),
)  # fmt: skip


def _doc(n: int, kind: str, volume: str, fr: list[str], to: list[str], **over: Any
         ) -> dict[str, Any]:  # fmt: skip
    r = {"id": n, "instrumentNumber": f"2025{n:08d}", "bookPage": f"1657-{n}", "volume": volume,
         "documentType": kind, "fromNames": [{"name": x, "match": False} for x in fr],
         "toNames": [{"name": x, "match": False} for x in to],
         "legalDescription": "Lot 1 TEST SUBDIVISION", "recorded": "6/2/2025",
         "recordedTime": "9:36 AM", "numPages": 2, "isVerified": True, "status": "rcrd",
         "imagePath": "x.pdf", "amount": "", "related": [], "visible": True}  # fmt: skip
    r.update(over)
    return r


class JsonSite:
    def __init__(self, docs: list[dict[str, Any]], page: int = gw.PAGE) -> None:
        self.docs = docs
        self.page = page
        self.asked: list[dict[str, Any]] = []
        self.answer: Any = None

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        assert url.endswith("/robots.txt")
        return 404, b"", "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        assert url == BASE + gw.API
        q = json.loads(body)
        self.asked.append(q)
        if self.answer is not None:
            return 200, json.dumps(self.answer).encode(), "application/json"
        off = q["offsetRows"]
        part = self.docs[off : off + self.page]
        out = {"totRec": len(self.docs), "errMsg": "", "names": [], "details": part}
        return 200, json.dumps(out).encode(), "application/json"


def _adapter(
    docs: list[dict[str, Any]], page: int = gw.PAGE
) -> tuple[di.DayIndexAdapter, JsonSite]:
    site = JsonSite(docs, page)
    cls = type("T", (gw.GreenwoodDocSearch,), {"source_id": CONFIG.source_id, "config": CONFIG})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def test_a_blank_name_search_over_one_day_reads_every_page() -> None:
    docs = [_doc(n, "Deed", "Deed", ["TESTOWNER A"], ["TESTOWNER B"]) for n in range(5)]
    a, site = _adapter(docs, page=2)
    found = a.search(DAY)
    assert [q["offsetRows"] for q in site.asked] == [0, 2, 4]
    q = site.asked[0]
    assert (q["action"], q["searchType"], q["txt"], q["fromDate"], q["toDate"]) == (
        "getResults", "Name", "", "06/02/2025", "06/02/2025")  # fmt: skip
    assert q["isValidIP"] is False and all(
        q[k] for k in ("deeds", "mortgages", "plats", "taxLiens")
    )
    assert (found.total, found.read, found.pages, len(found.docs)) == (5, 5, 3, 5)
    d = found.docs[0]
    assert (d["number"], d["filed"], d["book"], d["page"]) == ("202500000000", "06/02/2025",
                                                              "Deed 1657", "0")  # fmt: skip


def test_amounts_come_from_the_deed_field_and_the_end_of_a_tax_liens_legal_text() -> None:
    docs = [
        _doc(1, "Deed", "Deed", ["TESTOWNER A"], ["TESTOWNER B"], amount="$60,000",
             related=[{"bookPage": "133-42", "volume": "Plat"}, {"bookPage": ""}]),
        _doc(2, "SC Tax Lien", "SCTaxLien", ["TESTOWNER C"], ["SC DEPARTMENT OF REVENUE"],
             legalDescription="Individual $1,234.56"),
        _doc(3, "Mortgage", "Mortgage", ["TESTOWNER D"], ["TESTBANK NA"],
             legalDescription="Lot 9 TEST 12.50"),
        _doc(4, "Death Certificate", "Deed", ["TESTOWNER E"], []),
    ]  # fmt: skip
    a, _ = _adapter(docs)
    found = a.search(DAY)
    assert [d["amount"] for d in found.docs] == ["$60,000", "$1,234.56", None, None]
    assert found.docs[0]["related"] == ["Plat 133-42"]
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    inst = {r.row["instrument_uid"].rsplit(":", 1)[1]: r.row for r in out
            if r.table == "instrument"}  # fmt: skip
    assert inst["202500000001"]["consideration"] == Decimal("60000")
    assert inst["202500000002"]["principal_amount"] == Decimal("1234.56")
    assert inst["202500000003"]["principal_amount"] is None
    assert "202500000004" not in inst  # vital records are dropped
    roles = {(r.row["instrument_uid"][-1], r.row["role"]) for r in out
             if r.table == "instrument_party"}  # fmt: skip
    assert {("2", "debtor"), ("2", "creditor")} <= roles


def test_an_error_or_a_bad_answer_refuses_the_day() -> None:
    a, site = _adapter([])
    site.answer = {"totRec": 0, "errMsg": "Timeout", "details": []}
    with pytest.raises(di.SearchRefused, match="answered an error"):
        a.search(DAY)
    site.answer = {"Message": "x"}
    with pytest.raises(di.SearchRefused, match="no details list"):
        a.search(DAY)


def test_a_short_read_is_flagged() -> None:
    a, site = _adapter([])
    site.answer = {"totRec": 3, "errMsg": "", "details": [_doc(1, "Deed", "Deed", ["T A"], [])]}
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    assert [r.row["issue_code"] for r in out if r.table == "data_issue"] == ["search_rows_missing"]


@pytest.mark.parametrize(("raw", "want"), [("6/2/2025", "06/02/2025"), ("", ""),
                                           ("13/40/2025", ""), ("2025-06-02", "")])  # fmt: skip
def test_us_filed(raw: str, want: str) -> None:
    assert gw.us_filed(raw) == want
