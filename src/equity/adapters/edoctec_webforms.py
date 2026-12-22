"""eDocTec's older ASP.NET WebForms county clerk site (Texas): one generic adapter, one config
per county (config/recorders/*.yaml with platform: edoctec_webforms).

This is a different app from eDocTec "PublicRecords" (edoctec_records.py): a Visual Studio
.NET 7.1 WebForms site at <host>/<County>/ (Fayette: mclennan.edoctec.com/Fayette/), with a
home page that carries the county clerk's disclaimer (accuracy and liability only), a "Land
Records" search, no login to search (the login and cart are for buying images), no CAPTCHA,
and robots.txt 404. One partition is one recording day:

    GET  HomePage.aspx?ID=<County>+County     sets the session's county (the search page
                                              answers nothing without it)
    GET  SearchPartyNames.aspx                the search form (__VIEWSTATE and friends)
    POST SearchPartyNames.aspx                txtFiledFrom = txtFiledTo = the day (MM/DD/YYYY),
                                              no name, type ALL: the first 30 documents
    POST SearchPartyNames.aspx                __EVENTTARGET = the pager link of the next page
                                              (dgrdLandRecords$_ctlN$_ctl1), with the answer's
                                              own hidden fields: the next 30

A row is one document: its grantors and grantees (each side's names joined by ";"), the
instrument number (25-03487), the filing date, the type name (WARRANTY DEED, ABSTRACT
JUDGMENT...), volume, page and the legal description. The site prints no count, so the
adapter checks the paging itself: every page but the last holds exactly 30 rows, no number
repeats, and a page past the last numbered link ("...") is followed too. The type names are
the county clerk's, mapped by name in the config. No amount or parcel id.

Kerr and Houston TX still answer on 24.173.220.152 with this app, but their indexes stopped
updating (2023-02-13 and 2020-05-14) and a day search there returns no rows (only a whole
recording year does): not configured (docs/sources/vendor-platforms.md).
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar
from urllib.parse import quote_plus

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "edoctec_webforms"
PAGE_SIZE = 30
# More pages than any county records in a day (Fayette: about 50 documents, 2 pages).
MAX_PAGES = 40

_HIDDEN = re.compile(r"<input[^>]*type=\"hidden\"[^>]*>", re.I)
_NAME = re.compile(r'name="([^"]+)"')
_VALUE = re.compile(r'value="([^"]*)"')
_GRID = re.compile(r'<table[^>]*id="dgrdLandRecords".*?</table>', re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_PAGER_LINK = re.compile(
    r"__doPostBack\(&#39;(dgrdLandRecords\$_ctl\d+\$_ctl\d+)&#39;,&#39;&#39;\)\">(?:<[^>]+>)*"
    r"\s*([^<]+?)\s*<"
)
_PAGER_CURRENT = re.compile(r"<span>\s*(\d+)\s*</span>")
_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")

# The form's own fields a search posts (the match-mode selects keep their first option).
_FORM = {
    "cboYearFrom": "0000", "cboYearTo": "0000", "dropType": "0",
    "txt2DLastName": "", "txt2ILastName": "", "txt2DFirstName": "", "txt2IFirstName": "",
    "txt2DMiddleName": "", "txt2IMiddleName": "", "txtGrantorFullName": "",
    "txtGranteeFullName": "", "txtInstrumentNumberFrom": "", "txtLegDesc": "", "txtVolume": "",
    "txtPage": "",
    **{f"cbo2{s}{p}Name": "A" for s in "DI" for p in ("Last", "First", "Middle")},
    "cboGrantorFull": "A", "cboGranteeFull": "A",
}  # fmt: skip


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def hidden_fields(page: str) -> dict[str, str]:
    """The page's hidden inputs (__VIEWSTATE, __VIEWSTATEGENERATOR, __EVENTVALIDATION...)."""
    out = {}
    for tag in _HIDDEN.findall(page):
        n, v = _NAME.search(tag), _VALUE.search(tag)
        if n is not None:
            out[n.group(1)] = html.unescape(v.group(1)) if v else ""
    return out


def _names(cell: str) -> list[str]:
    seen: list[str] = []
    for n in _text(cell).split(";"):
        n = n.strip()
        if n and n not in seen:
            seen.append(n)
    return seen


def parse_rows(page: str) -> list[dict[str, Any]] | None:
    """The grid's documents; None when the page holds no results grid."""
    grid = _GRID.search(page)
    if grid is None:
        return None
    docs = []
    for body in _ROW.findall(grid.group(0)):
        cells = _CELL.findall(body)
        if len(cells) < 9 or not _DATE.fullmatch(_text(cells[4])):
            continue
        legal = _text(cells[8])
        docs.append({
            "number": _text(cells[3]),
            "filed": _text(cells[4]),
            "code": _text(cells[5]).upper(),
            "book": _text(cells[6]) or None,
            "page": _text(cells[7]) or None,
            "legal": [legal] if legal else [],
            "grantors": _names(cells[1]),
            "grantees": _names(cells[2]),
        })  # fmt: skip
    return docs


def next_page(page: str) -> str | None:
    """The postback target of the page after the current one: its numbered link, or the
    trailing "..." link when the current page is the last numbered one; None on the last."""
    grid = _GRID.search(page)
    if grid is None:
        return None
    rows = _ROW.findall(grid.group(0))
    pager = rows[-1] if rows else ""
    cur = _PAGER_CURRENT.search(pager)
    if cur is None:
        return None
    want = str(int(cur.group(1)) + 1)
    links = _PAGER_LINK.findall(pager)
    for target, label in links:
        if label == want:
            return str(target)
    after = pager[cur.end() :]
    dots = [str(t) for t, label in _PAGER_LINK.findall(after) if label == "..."]
    return dots[-1] if dots else None


class EdoctecWebforms(DayIndexAdapter):
    """Base class: edoctec_webforms_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return self.config.base_url + "SearchPartyNames.aspx"

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        home = f"{base}HomePage.aspx?ID={quote_plus(self.config.county_name + ' County')}"
        self.page(home, self.client.get(home))
        url = self.search_url
        form = self.page(url, self.client.get(url))
        state = hidden_fields(form)
        if "__VIEWSTATE" not in state or 'name="txtFiledFrom"' not in form:
            raise SearchRefused(f"{self.source_id}: the land records form did not answer")
        when = day.strftime("%m/%d/%Y")
        fields = {**state, **_FORM, "txtFiledFrom": when, "txtFiledTo": when,
                  "imgBtnSearch.x": "10", "imgBtnSearch.y": "10"}  # fmt: skip
        answer = self.page(url, self.client.post_form(url, fields))
        docs = parse_rows(answer)
        if docs is None:
            raise SearchRefused(f"{self.source_id}: no results grid in the answer to {day}")
        pages, seen = 1, {d["number"] for d in docs}
        while all_pages:
            target = next_page(answer)
            if target is None:
                break
            if len(docs) != pages * PAGE_SIZE:
                raise SearchRefused(
                    f"{self.source_id}: {day}: page {pages} is short "
                    f"({len(docs)} rows read), yet links a next page"
                )
            if pages >= MAX_PAGES:
                raise SearchRefused(f"{self.source_id}: {day}: more than {MAX_PAGES} pages")
            fields = {**hidden_fields(answer), **_FORM, "txtFiledFrom": when,
                      "txtFiledTo": when, "__EVENTTARGET": target,
                      "__EVENTARGUMENT": ""}  # fmt: skip
            answer = self.page(url, self.client.post_form(url, fields))
            more = parse_rows(answer)
            pages += 1
            if not more:
                raise SearchRefused(f"{self.source_id}: results page {pages} has no rows")
            again = sorted(seen & {d["number"] for d in more})
            if again:
                raise SearchRefused(f"{self.source_id}: {day}: page {pages} repeats {again[0]}")
            seen |= {d["number"] for d in more}
            docs.extend(more)
        return DaySearch(total=len(docs), unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def edoctec_webforms_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: edoctec_webforms."""
    return _platform_adapters(PLATFORM, EdoctecWebforms, "EdoctecWebforms_")
