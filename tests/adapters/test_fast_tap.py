"""The FAST '/tap/_/' portal table reader, on made-up pages."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping

import pytest

from equity.adapters import fast_tap
from equity.adapters.fast_tap import TapError, read_table, table_page
from equity.adapters.http import AccessDenied, PoliteClient

URL = "https://portal.example.gov/tap/_/?Link=List"


def page(names: list[str], n: int, pages: int, total: int, extra: str = "") -> str:
    rows = "".join(
        f'<tr data-row="{i}" id="Dd-q-{i}" class="TDR"><td  id="a"><a href="#">{name}</a></td>'
        f'<td  id="b"></td><td  id="c">{i},000.50</td></tr>'
        for i, name in enumerate(names, 1)
    )
    return (
        '<tr data-row="1" id="Dd-f-1" class="TDR"><td>other table</td></tr>'
        f"<a>{n} of {pages}</a>{extra}"
        f'<table id="Dd-q" class="DocTable DocPagedTable X" data-delmsg="" '
        f'data-fast-rowcount="{total}">{rows}</table>'
        "&quot;captchaType&quot;:&quot;hcaptcha&quot;"
    )


class Portal:
    """Serves the shell, the first page and the paged posts; checks the version token."""

    def __init__(self, total: int = 3, extra: str = "") -> None:
        self.last_headers: dict[str, str] = {}
        self.total, self.extra, self.posts = total, extra, 0

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        if "Load=1" not in url:
            return 200, b"<script>FWDC.setVerLast('tok1', 'HTML: _');</script>", "text/html"
        assert "FAST_VERLAST__=tok1" in url
        self.last_headers = {"fast-ver-last": "tok2"}
        html = page(["TESTOWNER A &amp; B", "TESTOWNER C"], 1, 2, self.total, self.extra)
        return 200, json.dumps({"contents": [{"manager": html}]}).encode(), "application/json"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        assert url.endswith("/tap/_/SelectTablePage")
        assert (form["TABLE_VIEW__"], form["TABLE_PAGE__"]) == ("Dd-q", "2")
        assert form["FAST_VERLAST__"] == "tok2"
        self.posts += 1
        html = page(["TESTOWNER D"], 2, 2, self.total)
        return 200, json.dumps({"html": html}).encode(), "application/json"


def read(portal: Portal, monkeypatch: pytest.MonkeyPatch, limit: int | None = None):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(fast_tap, "SessionTransport", lambda: portal)
    client = PoliteClient(min_interval_s=0.0, sleep=lambda _s: None)
    return read_table(client, URL, ["name", "spouse", "amount"], limit)


def test_reads_every_page_and_carries_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    portal = Portal()
    rows = read(portal, monkeypatch)
    assert [r["name"] for r in rows] == ["TESTOWNER A & B", "TESTOWNER C", "TESTOWNER D"]
    assert rows[1] == {"name": "TESTOWNER C", "spouse": None, "amount": "2,000.50"}
    assert portal.posts == 1


def test_limit_stops_before_the_next_page(monkeypatch: pytest.MonkeyPatch) -> None:
    portal = Portal()
    assert len(read(portal, monkeypatch, 2)) == 2
    assert portal.posts == 0


def test_a_short_read_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(TapError, match="read 3 rows, the portal states 9"):
        read(Portal(total=9), monkeypatch)


def test_a_captcha_stops_the_read(monkeypatch: pytest.MonkeyPatch) -> None:
    portal = Portal(extra='<div class="h-captcha" data-sitekey="x"></div>')
    with pytest.raises(AccessDenied):
        read(portal, monkeypatch)
    assert portal.posts == 0


def test_a_page_without_the_table_is_an_error() -> None:
    with pytest.raises(TapError):
        table_page("<p>maintenance</p>")
