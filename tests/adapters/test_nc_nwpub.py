"""Surry-style public records search (XML) adapter, on synthetic answers (pseudonymized
names)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import day_index as di
from equity.adapters import nc_nwpub as nw
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
BASE = "http://county.test/pub/"
CONFIG = di.DayIndexConfig(
    platform=nw.PLATFORM,
    source_id="nc.testcounty.recorder_index",
    name="Test County NC index",
    state="NC",
    county_name="Surry",
    county_fips="37171",
    base_url=BASE,
    first_day=date(2016, 12, 11),
    index_lag_days=14,
    skip_names=frozenset(),
    codes={"DEED": CodeSpec("DEED", "grantor", "grantee"),
           "DT": CodeSpec("DEED_OF_TRUST", "borrower", "lender")},
    creditor_sides={},
    excluded=frozenset({"SEP AGMT"}),
    terms={"url": BASE, "summary": "test", "checked_on": "x", "robots_checked_on": "x",
           "cost_model": "free"},
    consideration_doc_types=frozenset(),
    amount_doc_types=frozenset(),
)  # fmt: skip


def _row(dn: str, kind: str, grantor: str, grantee: str) -> str:
    return (f"<r><sn>1</sn><da>06/02/2025</da><or><![CDATA[{grantor}]]></or>"
            f"<ee><![CDATA[{grantee}]]></ee><ki><![CDATA[{kind}]]></ki><bk><![CDATA[1934]]></bk>"
            f"<pg><![CDATA[9]]></pg><de><![CDATA[LOT 1 TEST SUBDIVISION]]></de>"
            f"<dn><![CDATA[{dn}]]></dn><rki><![CDATA[RBK]]></rki><rbk><![CDATA[1894]]></rbk>"
            f"<rpg><![CDATA[458]]></rpg><mo>$0.00</mo></r>")  # fmt: skip


class XmlSite:
    """One day: rows of the grantor search (searchtype 1) and of the grantee search (2)."""

    def __init__(self, by_grantor: list[str], by_grantee: list[str], docs: int) -> None:
        self.rows = {"1": by_grantor, "2": by_grantee}
        self.docs = docs
        self.last = "1"
        self.asked: list[dict[str, str]] = []
        self.short = 0

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if url == BASE + nw.FORM:
            return 200, b"<html>search</html>", "text/html"
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.asked.append(q)
        if q["cmd"] == "search":
            self.last = q["searchtype"]
            n = len(self.rows[self.last])
            body = (
                f"<SearchResponse><recordcount>{n}</recordcount>"
                f"<doccount>{self.docs}</doccount></SearchResponse>"
            )
            return 200, body.encode(), "text/xml"
        rows = self.rows[self.last][: len(self.rows[self.last]) - self.short]
        return 200, ("<GetPageResponse><PageResults>" + "".join(rows)
                     + "</PageResults></GetPageResponse>").encode(), "text/xml"  # fmt: skip


def _adapter(site: XmlSite) -> di.DayIndexAdapter:
    cls = type("T", (nw.NcNwpub,), {"source_id": CONFIG.source_id, "config": CONFIG})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          sleep=lambda _s: None, now=lambda: AT)  # fmt: skip
    return cls(client=client)


def _day() -> XmlSite:
    by_grantor = [
        _row("1", "DEED", "TESTOWNER A", "TESTOWNER C"),
        _row("1", "DEED", "TESTOWNER B", "TESTOWNER C"),
        _row("2", "DT", "TESTOWNER C", "TESTOWNER BANK"),
        _row("3", "SEP AGMT", "TESTOWNER D", "TESTOWNER E"),
    ]
    by_grantee = [_row("1", "DEED", "TESTOWNER A", "TESTOWNER C"),
                  _row("2", "DT", "TESTOWNER C", "TESTOWNER BANK"),
                  _row("2", "DT", "TESTOWNER C", "TESTOWNER TRUSTEE"),
                  _row("3", "SEP AGMT", "TESTOWNER D", "TESTOWNER E")]  # fmt: skip
    return XmlSite(by_grantor, by_grantee, docs=3)


def test_grantors_come_from_the_grantor_search_and_grantees_from_the_grantee_search() -> None:
    site = _day()
    a = _adapter(site)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    asked = [
        (q["cmd"], q.get("searchtype"), q.get("fromdate"), q.get("offset")) for q in site.asked
    ]
    assert asked == [("search", "1", "06/02/2025", None), ("getall", None, None, "4"),
                     ("search", "2", "06/02/2025", None), ("getall", None, None, "4")]  # fmt: skip
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert {k: v["doc_type"] for k, v in inst.items()} == {"1": "DEED", "2": "DEED_OF_TRUST"}
    assert inst["1"]["book"] == "1934" and inst["1"]["legal_desc_raw"] == "LOT 1 TEST SUBDIVISION"
    names = {r.row["party_id"]: r.row["raw_name"] for r in out if r.table == "party"}
    roles = sorted((r.row["instrument_uid"].rsplit(":", 1)[1], r.row["role"],
                    names[r.row["party_id"]]) for r in out
                   if r.table == "instrument_party")  # fmt: skip
    assert roles == [("1", "grantee", "TESTOWNER C"), ("1", "grantor", "TESTOWNER A"),
                     ("1", "grantor", "TESTOWNER B"), ("2", "borrower", "TESTOWNER C"),
                     ("2", "lender", "TESTOWNER BANK"),
                     ("2", "lender", "TESTOWNER TRUSTEE")]  # fmt: skip
    assert not [r for r in out if r.table == "data_issue"]


def test_merge_keeps_the_cited_book_page_and_drops_a_zero_amount() -> None:
    docs = nw.merge_docs(nw.parse_rows(_row("9", "CAN", "TESTOWNER A", "TESTOWNER B")), [])
    assert docs == [{"number": "9", "filed": "06/02/2025", "code": "CAN", "book": "1934",
                     "page": "9", "legal": ["LOT 1 TEST SUBDIVISION"],
                     "grantors": ["TESTOWNER A"], "grantees": [], "amount": None,
                     "related": ["RBK 1894/458"]}]  # fmt: skip


def test_a_short_read_is_flagged() -> None:
    site = _day()
    site.short = 1
    a = _adapter(site)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    assert [r.row["issue_code"] for r in out if r.table == "data_issue"] == ["search_rows_missing"]


def test_a_one_sided_document_is_read_and_a_short_or_bad_answer_refuses_the_day() -> None:
    site = _day()
    site.rows["2"] = site.rows["2"][:2]

    class Odd(XmlSite):
        def get(self, url: str, headers: Mapping[str, str], timeout: float
                ) -> tuple[int, bytes, str]:  # fmt: skip
            status, body, kind = super().get(url, headers, timeout)
            if b"<doccount>" in body and self.last == "2":
                body = body.replace(b"<doccount>3<", b"<doccount>2<")
            return status, body, kind

    # One document with no grantee (a plat): the day is read, that document without grantees.
    odd = Odd(site.rows["1"], site.rows["2"], 3)
    found = _adapter(odd).search(date(2025, 6, 2))
    assert len(found.docs) == 3
    assert sum(1 for d in found.docs if not d["grantees"]) == 1

    class Short(XmlSite):
        def get(self, url: str, headers: Mapping[str, str], timeout: float
                ) -> tuple[int, bytes, str]:  # fmt: skip
            status, body, kind = super().get(url, headers, timeout)
            if b"<doccount>" in body and self.last == "1":
                body = body.replace(b"<doccount>3<", b"<doccount>4<")
            return status, body, kind

    with pytest.raises(di.SearchRefused, match="counted 4 documents by grantor"):
        _adapter(Short(site.rows["1"], site.rows["2"], 3)).fetch(
            FetchRequest({"day": "2025-06-02"})
        )

    class Broken(XmlSite):
        def get(self, url: str, headers: Mapping[str, str], timeout: float
                ) -> tuple[int, bytes, str]:  # fmt: skip
            if "cmd=search" in url:
                return 200, b"<html>maintenance</html>", "text/html"
            return super().get(url, headers, timeout)

    with pytest.raises(di.SearchRefused, match="no record count"):
        _adapter(Broken([], [], 0)).fetch(FetchRequest({"day": "2025-06-02"}))


def test_a_day_with_no_records_asks_for_no_rows() -> None:
    site = XmlSite([], [], 0)
    a = _adapter(site)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    assert [q["cmd"] for q in site.asked] == ["search", "search"]
    assert not [r for r in out if r.table == "instrument"]
