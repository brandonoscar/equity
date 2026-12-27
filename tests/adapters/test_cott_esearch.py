"""Cott eSearch land records index (src/equity/adapters/cott_esearch.py) on a synthetic site
shaped like Marlboro County SC's date search (names are pseudonyms)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs

import pytest

from equity.adapters import cott_esearch as ce
from equity.adapters import day_index as di
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError

AT = datetime(2026, 12, 24, tzinfo=UTC)
DAY = date(2025, 6, 2)
MARLBORO = next(c for c in ce.cott_esearch_adapters() if "marlboro" in c.source_id)

FORM = f"""<form><input type="hidden" name="__VIEWSTATE" value="VS1" />
<input name="{ce.FROM}" type="text" value="" /><input name="{ce.THRU}" type="text" />
<input type="submit" name="ctl00$btnOther" value="Print" />
<select size="4" name="{ce.GROUPS}"><option value="3,40">DEED BOOK</option>
<option value="2,33">MORTGAGE BOOK</option><option value="6,95">SATISFACTION BOOK</option></select>
<select size="4" name="{ce.KINDS}"><option value="3|LAN">DEED</option>
<option value="2|LAN">MORTGAGES</option><option value="6|LAN">MORTGAGE SATISFACTION</option>
<option value="33,95|LAN,LAN">RELEASE OF MORTGAGE</option>
<option value="40|LAN">CONSERVATOR</option>
<option value="107|LAN">MANUFACTURED HOME LIEN AFFIDAVIT</option></select></form>"""


def _names(*names: str) -> str:
    """A names cell: with several names the site prints the whole list, hidden, and then a
    shortened one with a [+] link."""

    def table(shown: tuple[str, ...], toggle: str) -> str:
        rows = "".join(
            f"<tr><td style='border: none' colspan='2'>{n}</td></tr>" for n in shown[:-1]
        )
        href = "javascript:__doPostBack('g','CottRowExp$0')"
        link = f"<td style='x'><a href=\"{href}\">{toggle}</a></td>"
        return (f"<table width='100%'>{rows}<tr><td style='border: none'>{shown[-1]}</td>"
                f"{link if toggle else ''}</tr></table>")  # fmt: skip

    if len(names) == 1:
        return f"<div title='Collapsed'>{table(names, '')}</div>"
    return (f"<div title='Expanded' style='display: none;'>{table(names, '[-]')}</div>"
            f"<div title='Collapsed'>{table(names[:2], '[+]')}</div>")  # fmt: skip


def _row(n: int, kind: str, one: tuple[str, ...], two: tuple[str, ...], book: str, page: str,
         index: str = "LAN") -> str:  # fmt: skip
    cls = "GridView_Row" if n % 2 else "GridView_AlternateRow"
    return (
        f'<tr class="{cls}" onMouseover="x"><td>{n}</td><td class="NoPrint"><b><input '
        f'type="checkbox" name="c{n}" /></b></td><td><b>{index}</b></td><td>06/02/2025</td>'
        f"<td><b>{kind}</b></td><td>{_names(*one)}</td><td>{_names(*two)}</td>"
        f'<td>{_names("LOT 1 TEST SUBDIVISION &amp; ROAD")}</td><td><a href="p"></a></td>'
        f'<td><a href="p">  {book} / {page}</a></td><td>{_names("&nbsp;")}</td>'
        '<td><a href="i">2 pages</a></td><td class="NoPrint"><a href="f">Flag</a></td></tr>'
    )


def _results(first: int, total: int, rows: list[str], state: str) -> str:
    return (f'<form><input type="hidden" name="__VIEWSTATE" value="{state}" />'
            f'<input name="{ce.FROM}" type="text" value="06/02/2025" /></form>'
            '<table class="GridView"><caption align="Right">Displaying records '
            f"<strong>{first} - {first + len(rows) - 1}</strong>  of <strong>{total}</strong> at"
            ' <strong>5:15 PM ET</strong></caption><thead><tr class="GridView_Header">'
            "<th>Index</th></tr></thead><tbody>" + "".join(rows)
            + "</tbody></table>")  # fmt: skip


PAGE_1 = _results(1, 5, [
    _row(1, "DEED", ("TESTOWNER A", "TESTOWNER B", "TESTOWNER C"), ("TESTOWNER D",), "778", "1"),
    _row(2, "MORTGAGES", ("TESTOWNER D",), ("TESTLENDER BANK",), "778", "1"),
    _row(3, "CONSERVATOR", ("TESTOWNER E",), ("TESTOWNER F",), "778", "9"),
], "VS2")  # fmt: skip
PAGE_2 = _results(4, 5, [
    _row(4, "&nbsp;", ("TESTOWNER G",), ("&nbsp;",), "664", "12"),
    _row(5, "MORTGAGE SATISFACTION", ("TESTOWNER D",), ("TESTLENDER BANK",), "119", "87"),
], "VS3")  # fmt: skip
EMPTY = "<div>Your search did not return any results at 5:17 PM ET.</div>"


class Site:
    def __init__(self, first: str = PAGE_1, second: str = PAGE_2, form: str = FORM) -> None:
        self.first, self.second, self.form = first, second, form
        self.posts: list[dict[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        assert url == "https://cotthosting.com/scmarlboro/" + ce.SEARCH_PATH
        return 200, self.form.encode(), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.posts.append(form)
        later = form.get("__EVENTARGUMENT", "").startswith("Page$")
        return 200, (self.second if later else self.first).encode(), "text/html"


def _adapter(site: Site) -> di.DayIndexAdapter:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return MARLBORO(client=client)


def test_a_day_is_read_across_its_pages() -> None:
    site = Site()
    found = _adapter(site).search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (5, 5, 2, None)
    search, later = site.posts
    assert search[ce.FROM] == search[ce.THRU] == "06/02/2025"
    assert search[ce.SEARCH_BUTTON] == "Search" and search["__VIEWSTATE"] == "VS1"
    assert "ctl00$btnOther" not in search  # another button's post is another action
    assert (later["__EVENTTARGET"], later["__EVENTARGUMENT"]) == (ce.GRID, "Page$2")
    assert later["__VIEWSTATE"] == "VS2" and ce.SEARCH_BUTTON not in later
    deed = found.docs[0]
    assert deed["grantors"] == ["TESTOWNER A", "TESTOWNER B", "TESTOWNER C"]  # the whole list
    assert deed["grantees"] == ["TESTOWNER D"]
    assert deed["legal"] == ["LOT 1 TEST SUBDIVISION & ROAD"]
    assert (deed["filed"], deed["code"], deed["book"], deed["page"]) == (
        "06/02/2025", "DEED", "778", "1")  # fmt: skip


def test_the_number_names_the_book_series() -> None:
    """Deed book 778 and mortgage book 778 are two books: same page, two instruments."""
    numbers = [d["number"] for d in _adapter(Site()).search(DAY).docs]
    assert numbers == ["DEED BOOK 778-1", "MORTGAGE BOOK 778-1", "DEED BOOK 778-9", "LAN 664-12",
                       "SATISFACTION BOOK 119-87"]  # fmt: skip
    series = ce.book_series(FORM)
    assert series["RELEASE OF MORTGAGE"] == "MORTGAGE BOOK"  # in two groups: its first id's
    assert "MANUFACTURED HOME LIEN AFFIDAVIT" not in series


def test_rows_drop_conservator_filings_and_report_a_missing_type() -> None:
    a = _adapter(Site())
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    assert "TESTOWNER E" not in fetched.content.decode()
    out = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert set(inst) == {"DEED BOOK 778-1", "MORTGAGE BOOK 778-1",
                         "SATISFACTION BOOK 119-87"}  # fmt: skip
    assert inst["MORTGAGE BOOK 778-1"]["doc_type"] == "MORTGAGE"
    assert len({r["instrument_uid"] for r in inst.values()}) == 3
    by_party = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    roles = {(r["instrument_uid"].split(":")[1], by_party[r["party_id"]], r["role"])
             for t, r in out if t == "instrument_party"}  # fmt: skip
    for number in ("MORTGAGE BOOK 778-1", "SATISFACTION BOOK 119-87"):
        assert (number, "TESTOWNER D", "borrower") in roles
        assert (number, "TESTLENDER BANK", "lender") in roles
    assert [r["issue_code"] for t, r in out if t == "data_issue"] == [
        "missing_doc_type_or_recorded_date"
    ]  # the row with no type


def test_an_empty_day_and_answers_that_are_not_results() -> None:
    a = _adapter(Site(first=EMPTY))
    assert (a.search(DAY).total, a.search(DAY).docs) == (0, [])
    bad: list[dict[str, Any]] = [
        {"first": "<html>Session expired</html>"},  # neither a count nor "no results"
        {"form": "<html>maintenance</html>"},
        {"second": PAGE_1},  # the pager did not move
        {"first": PAGE_1.replace('<td class="NoPrint"><a href="f">Flag</a></td>', "")},
    ]
    for over in bad:
        with pytest.raises(di.SearchRefused):
            _adapter(Site(**over)).search(DAY)


def test_a_captcha_stops_the_adapter() -> None:
    page = FORM + '<script src="https://www.google.com/recaptcha/api.js"></script>'
    with pytest.raises(ChallengeError):
        _adapter(Site(form=page)).search(DAY)


def test_first_page_only_for_fixtures() -> None:
    a = _adapter(Site())
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02", "limit": "1"})).content)
    assert (body["partial"], body["pages"], body["read"], body["total"]) == (True, 1, 3, 5)
