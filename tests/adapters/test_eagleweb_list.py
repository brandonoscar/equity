"""Tyler EagleWeb read from its result list (Lubbock and Tom Green TX). Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import day_index as di
from equity.adapters import eagleweb_list as ewl
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
DAY = date(2025, 6, 2)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
LUBBOCK = next(
    c for c in ewl.eagleweb_list_adapters() if c.source_id == "tx.lubbock.recorder_index"
)
WEB = '<form action="../web/loginPOST.jsp;jsessionid=AB1" method="post"></form>'
FORM = '<input name="RecordingDateIDStart"/><input name="docTypeTotal" value="128"/>'


def _row(
    n: int,
    code: str = "DEED",
    grantor: str = "TESTOWNER A",
    grantee: str = "TESTOWNER B",
    related: str = "",
    filed: str = "06/02/2025",
) -> str:
    dated = (
        f"<td><b>RecordingDate:</b> {filed} 08:0{n % 10}:00 AM</td>"
        f"<td><b>Grantor:</b> {grantor}</td><td><b>Grantee:</b> {grantee}</td>"
        f"<td><b>Related:</b> {related}</td>"
        "<td><b>Legal:</b> See Instrument</td>"
    )
    return (
        f'<tr class="odd"><td><a href="../eagleweb/viewDoc.jsp?node=DOC{n}"><strong>{code}<br/>'
        f"2025{n:06d}</strong></a></td>{dated if filed else '<td>Groom: TESTOWNER Z</td>'}</tr>"
    )


class Site:
    """The guest login, the day search, its pages and the detail page; robots.txt is 404."""

    def __init__(self, first: str, pages: dict[str, str], drop_session: bool = False) -> None:
        self.first, self.pages, self.drop_session = first, pages, drop_session
        self.calls: list[str] = []

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        parts = urlsplit(url)
        if parts.path == "/robots.txt":
            return 404, b"", "text/plain"
        self.calls.append(f"GET {parts.path}?{parts.query}")
        if parts.path.endswith("/web/"):
            return 200, WEB.encode(), "text/html"
        return 200, self.pages[parts.query].encode(), "text/html"

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        path = urlsplit(url).path
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        self.calls.append(f"POST {path}")
        if "loginPOST" in path:
            assert form == {"submit": "I Acknowledge", "guest": "true"}
            return 200, FORM.encode(), "text/html"
        assert form["RecordingDateIDStart"] == form["RecordingDateIDEnd"] == "06/02/2025"
        assert (form["AllDocuments"], form["docTypeTotal"]) == ("ALL", "128")
        if self.drop_session:
            self.drop_session = False
            return 200, b"<html>Your session has expired</html>", "text/html"
        return 200, self.first.encode(), "text/html"


def _adapter(site: Site) -> di.DayIndexAdapter:
    client = PoliteClient(
        min_interval_s=0,
        retries=0,
        transport=site.get,
        post_transport=site.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    return LUBBOCK(client=client)


def test_reads_every_page_and_keeps_the_session_between_days() -> None:
    first = (
        "3 items found, displaying 1 to 2"
        + _row(1, "RELEASE", related="Releases Doc#: 2019000007, 2020000008")
        + _row(2, "MARRIAGE CERTIFICATE", filed="")
        + '<a href="docSearchResults.jsp?searchId=5&page=2">2</a>'
    )
    site = Site(first, {"searchId=5&page=2": _row(3, grantee="ACME, INC, DOE JOHN, JR")})
    a = _adapter(site)
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (3, 3, 2, None)
    assert [d["number"] for d in found.docs] == ["2025000001", "2025000003"]  # no marriage
    assert found.docs[0]["refs"] == ["2019000007", "2020000008"]
    assert found.docs[1]["grantees"] == ["ACME, INC", "DOE JOHN, JR"]
    assert found.docs[1]["legal"] == []
    a.fetch(FetchRequest({"day": DAY.isoformat()}))
    assert sum("loginPOST" in c for c in site.calls) == 1


def test_a_short_answer_is_asked_again_then_refused() -> None:
    first = (
        "3 items found, displaying 1 to 2"
        + _row(1)
        + _row(2)
        + '<a href="docSearchResults.jsp?searchId=5&page=2">2</a>'
    )
    site = Site(first, {"searchId=5&page=2": "", "searchId=5&page=3": ""})
    with pytest.raises(di.SearchRefused, match="2 of 3"):
        _adapter(site).search(DAY)
    assert sum("docSearchPOST" in c for c in site.calls) == 2


def test_a_cut_party_list_is_read_from_the_detail_page() -> None:
    detail = (
        "<table><tr><th>Grantor</th></tr>"
        + "".join(f'<tr><td><span class="text">TESTOWNER {x}</span></td></tr>' for x in "ABCDEF")
        + '</table><table><tr><th>Grantee</th></tr><tr><td><span class="text">TESTOWNER BANK'
        "</span></td></tr></table>"
    )
    cut = "TESTOWNER A, TESTOWNER B, ..."
    first = (
        "2 items found" + _row(1, grantor=cut) + _row(2, "DIVORCE", grantor=cut)  # excluded type
    )
    site = Site(first, {"node=DOC1": detail})
    d = _adapter(site).search(DAY).docs[0]
    assert d["grantors"] == [f"TESTOWNER {x}" for x in "ABCDEF"]
    assert d["grantees"] == ["TESTOWNER BANK"] and "cut_node" not in d
    assert [c for c in site.calls if "viewDoc" in c] == [
        "GET /recorder/eagleweb/viewDoc.jsp?node=DOC1"
    ]


def test_a_dropped_session_is_opened_again_and_an_empty_day_is_zero() -> None:
    site = Site("No results found", {}, drop_session=True)
    a = _adapter(site)
    assert a.search(DAY) == di.DaySearch(0, "documents", 0, None, 1, [])
    assert sum("loginPOST" in c for c in site.calls) == 2


def test_an_answer_without_a_count_is_refused() -> None:
    with pytest.raises(di.SearchRefused, match="no result count"):
        _adapter(Site("<html></html>", {})).search(DAY)


@pytest.mark.parametrize("cls", ewl.eagleweb_list_adapters(), ids=lambda c: c.source_id)
def test_recorded_sample_loads(cls: type[di.DayIndexAdapter]) -> None:
    path = FIXTURES / cls.source_id / "day-2025-06-02_limit-1.json"
    content = path.read_bytes()
    fetched = Fetched(cls.source_id, "x", AT, 200, content, "application/json")
    a = cls(client=PoliteClient(transport=lambda *_: (404, b"", "")))
    rows = list(a.normalize(fetched))
    made = [dict(r.row) for r in rows if r.table == "instrument"]
    docs = json.loads(content)["docs"]
    assert len(made) == len(docs) and not [r for r in rows if r.table == "data_issue"]
    types = {r["doc_type"] for r in made}
    assert {"DEED", "DEED_OF_TRUST", "RELEASE", "ABSTRACT_OF_JUDGMENT"} <= types
    assert dataclasses.is_dataclass(cls.config) and cls.config.state == "TX"
