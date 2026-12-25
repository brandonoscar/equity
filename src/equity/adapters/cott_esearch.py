"""Cott Systems eSearch land records index (South Carolina clerks of court): one generic
adapter, one config per county (config/recorders/*.yaml with platform: cott_esearch).

A county's site (cotthosting.com/<county>/) opens as "Guest User" with a session cookie: no
login, and on the counties configured here no CAPTCHA and no terms. (Other Cott counties load
Google reCAPTCHA; the base class stops there with a ChallengeError.) One partition is one
recording day. The page is ASP.NET WebForms:

    GET  LandRecords/protected/SrchDateRange.aspx   the form, its hidden fields, and the lists
                                                    of document types and of type groups
    POST the same page, the day as both dates       "Displaying records 1 - 10 of 14" and a
                                                    table of documents, or "did not return any
                                                    results"
    POST the results page's own hidden fields with __EVENTARGUMENT=Page$2, Page$3 ...
                                                    the later pages, ten documents each

A row gives the index (LAN land records, PLT plats), the filing date, the type name, every name
on each side (Party One, Party Two), the description, and the book and page. It carries no
file number and no record id. The county's book series run in parallel (Marlboro was at deed
book 681 and mortgage book 664 in March 2017 and at 836 and 778 in June 2025), so a book and
page alone names two documents. The number is therefore "<series> <book>-<page>", where the
series is the site's own type group ("DEED BOOK", "MORTGAGE BOOK", "SATISFACTION BOOK") that
lists the row's type, or the index code for a type in no group and a row with no type.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "cott_esearch"
SEARCH_PATH = "LandRecords/protected/SrchDateRange.aspx"
GRID = "ctl00$cphMain$lrrgResults$cgvResults"
FROM = "ctl00$cphMain$SrchDates1$txtFiledFrom"
THRU = "ctl00$cphMain$SrchDates1$txtFiledThru"
SEARCH_BUTTON = "ctl00$cphMain$btnSearch"
KINDS = "ctl00$cphMain$SrchIndexInformation1$lbKinds"
GROUPS = "ctl00$cphMain$SrchIndexInformation1$lbKindGroups"
NO_RESULTS = "did not return any results"

_INPUT = re.compile(r"<input\b[^>]*>", re.I)
_ATTR = re.compile(r"""([\w$:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_OPTION = re.compile(r'<option\b[^>]*\bvalue="([^"]*)"[^>]*>(.*?)</option>', re.S | re.I)
_CAPTION = re.compile(
    r"Displaying records\s*<strong>\s*([\d,]+)\s*-\s*([\d,]+)\s*</strong>\s*of\s*"
    r"<strong>\s*([\d,]+)\s*</strong>",
    re.I,
)
_ROW = re.compile(
    r'<tr class="GridView_(?:Row|AlternateRow)".*?'
    r'(?=<tr class="GridView_(?:Row|AlternateRow|Pager|Footer)"|</tbody>)',
    re.S,
)
_CELL = re.compile(r"</?t(?:able|d)\b[^>]*>", re.I)
_EXPANDED = re.compile(r"<div title='Expanded'.*?</div>", re.S)
_LINE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
_TOGGLES = frozenset({"[+]", "[-]"})
# The columns of a result row, in the order of the table's header.
COLUMNS = ("row", "select", "index", "filed", "code", "party_one", "party_two", "legal",
           "file_number", "book_page", "ref", "images", "flag")  # fmt: skip


def text_of(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def hidden_and_text(page: str) -> dict[str, str]:
    """The form's hidden and text fields, as a browser would post them back."""
    out: dict[str, str] = {}
    for tag in _INPUT.findall(page):
        a = {k.lower(): html.unescape(v or w) for k, v, w in _ATTR.findall(tag)}
        if a.get("name") and a.get("type", "text").lower() in ("hidden", "text"):
            out[a["name"]] = a.get("value", "")
    return out


def _options(page: str, name: str) -> list[tuple[str, str]]:
    m = re.search(rf'<select\b[^>]*name="{re.escape(name)}"[^>]*>(.*?)</select>', page, re.S | re.I)
    return [(v, text_of(t)) for v, t in _OPTION.findall(m[1])] if m else []


def book_series(page: str) -> dict[str, str]:
    """Type name (capitals): the type group that lists it, from the page's two lists. A type's
    value is its ids and their indexes ("33,95|LAN,LAN"); a group's is the ids in it. A type
    whose ids are in two groups takes its first id's."""
    group = {i: name for ids, name in _options(page, GROUPS) for i in ids.split(",")}
    out = {}
    for value, name in _options(page, KINDS):
        first = next((group[i] for i in value.split("|")[0].split(",") if i in group), None)
        if first is not None:
            out[name.upper()] = first.upper()
    return out


def cells(row: str) -> list[str]:
    """A row's outer cells: the ones not inside the small tables that list names."""
    out: list[str] = []
    depth, start = 0, 0
    for m in _CELL.finditer(row):
        tag = m[0].lower()
        if tag.startswith("<table"):
            depth += 1
        elif tag.startswith("</table"):
            depth -= 1
        elif depth == 0 and tag.startswith("<td"):
            start = m.end()
        elif depth == 0:
            out.append(row[start : m.start()])
    return out


def lines(cell: str) -> list[str]:
    """The lines of a names or description cell: the whole list where the site also shows a
    shortened one."""
    whole = _EXPANDED.search(cell)
    found = (text_of(x) for x in _LINE.findall(whole[0] if whole else cell))
    return [x for x in found if x and x not in _TOGGLES]


def parse_rows(page: str, series: Mapping[str, str]) -> list[dict[str, Any]]:
    docs = []
    for row in _ROW.findall(page):
        found = cells(row)
        if len(found) != len(COLUMNS):
            raise SearchRefused(f"a result row has {len(found)} cells, not {len(COLUMNS)}")
        c = dict(zip(COLUMNS, found, strict=True))
        code = text_of(c["code"]).upper()
        book, _, first_page = (x.strip() for x in text_of(c["book_page"]).partition("/"))
        where = series.get(code) or text_of(c["index"]).upper()
        docs.append({
            "number": f"{where} {book}-{first_page}" if book and first_page else "",
            "filed": text_of(c["filed"]),
            "code": code,
            "book": book or None,
            "page": first_page or None,
            "legal": lines(c["legal"]),
            "grantors": lines(c["party_one"]),
            "grantees": lines(c["party_two"]),
        })  # fmt: skip
    return docs


class CottESearch(DayIndexAdapter):
    """Base class: cott_esearch_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return self.config.base_url + SEARCH_PATH

    def _post(self, form: dict[str, str]) -> str:
        return self.page(self.search_url, self.client.post_form(self.search_url, form))

    def _span(self, page: str, day: date) -> tuple[int, int, int]:
        m = _CAPTION.search(page)
        if m is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
        first, last, total = (int(x.replace(",", "")) for x in m.groups())
        return first, last, total

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        opened = self.page(self.search_url, self.client.get(self.search_url))
        form = hidden_and_text(opened)
        series = book_series(opened)
        if FROM not in form or THRU not in form or not series:
            raise SearchRefused(f"{self.source_id}: no date search on {self.search_url}")
        form[FROM] = form[THRU] = day.strftime("%m/%d/%Y")
        form[SEARCH_BUTTON] = "Search"
        page = self._post(form)
        if NO_RESULTS in page:
            return DaySearch(total=0, unit="documents", read=0, cap=None, pages=1, docs=[])
        first, last, total = self._span(page, day)
        docs = parse_rows(page, series)
        pages = 1
        while all_pages and last < total:
            form = hidden_and_text(page)
            form["__EVENTTARGET"] = GRID
            form["__EVENTARGUMENT"] = f"Page${pages + 1}"
            page = self._post(form)
            before = last
            first, last, total = self._span(page, day)
            if first != before + 1:  # the pager did not move on: never read a page twice
                raise SearchRefused(f"{self.source_id}: {day} page {pages + 1} starts at {first}")
            docs += parse_rows(page, series)
            pages += 1
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None, pages=pages,
                         docs=docs)  # fmt: skip


def cott_esearch_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: cott_esearch."""
    return _platform_adapters(PLATFORM, CottESearch, "CottESearch_")
