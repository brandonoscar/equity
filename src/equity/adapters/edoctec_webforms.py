"""eDocTec's older county clerk index (Texas, ASP.NET WebForms): one generic adapter, one config
per county (config/recorders/*.yaml with platform: edoctec_webforms).

The site (mclennan.edoctec.com/<County>/) is a different application from the vendor's
"PublicRecords" sites (edoctec_records.py): no login, no CAPTCHA, robots.txt 404, and a
disclaimer about accuracy only. One partition is one filing day:

    GET  .                       the menu page; it sets the session (the search page answers
                                 an empty grid without it)
    GET  SearchPartyNames.aspx   the name search form (__VIEWSTATE and the drop-downs)
    POST SearchPartyNames.aspx   txtFiledFrom = txtFiledTo = the day, no name, every type:
                                 the first 30 documents
    POST SearchPartyNames.aspx   __EVENTTARGET = the pager's link to the next page, for each
                                 further page

A row is one document: grantors and grantees (separated by ";"), the instrument number
(25-03537), the filing date, the document type by name, volume, page and the legal description,
which also cites earlier documents ("VOL 2075 PG 630 INST #22-09013"); the instrument numbers it
cites become refs where the type has one. The site prints no count and no cap: a day is read
until the pager has no next page. The index has no amount and no parcel id.
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "edoctec_webforms"
SEARCH_PAGE = "SearchPartyNames.aspx"
GRID = "dgrdLandRecords"
# Far more than a county of this size files in a day (Fayette: about 30 documents).
MAX_PAGES = 60

_INPUT = re.compile(r"<input[^>]*>", re.S)
_SELECT = re.compile(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', re.S)
_OPTION = re.compile(r"<option([^>]*)>", re.S)
_NAME = re.compile(r'name="([^"]+)"')
_VALUE = re.compile(r'value="([^"]*)"')
_TYPE = re.compile(r'type="(\w+)"')
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_CURRENT = re.compile(r"<span>(\d+)</span>")
_PAGE_LINK = re.compile(
    r"__doPostBack\((?:&#39;|')(" + GRID + r"\$[^&']+)(?:&#39;|'),[^)]*\)\"[^>]*>"
    r"(?:<font[^>]*>)?([\d.]+)<"
)
_CITED = re.compile(r"INST\s*#\s*(\d{2}-\d+)", re.I)
_COLUMNS = 9


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def form_state(page: str) -> dict[str, str]:
    """The form as the page fills it: hidden and text inputs, and each drop-down's selected (or
    first) option. Buttons are left out."""
    fields: dict[str, str] = {}
    for tag in _INPUT.findall(page):
        name, kind = _NAME.search(tag), _TYPE.search(tag)
        if name is None or kind is None or kind.group(1).lower() not in ("hidden", "text"):
            continue
        value = _VALUE.search(tag)
        fields[name.group(1)] = html.unescape(value.group(1)) if value else ""
    for name_, body in _SELECT.findall(page):
        options = _OPTION.findall(body)
        chosen = next((o for o in options if "selected" in o), options[0] if options else "")
        value = _VALUE.search(chosen)
        fields[name_] = html.unescape(value.group(1)) if value else ""
    return fields


def _grid(page: str) -> str | None:
    at = page.find(f'id="{GRID}"')
    return None if at < 0 else page[at:]


def parse_docs(page: str) -> list[dict[str, Any]]:
    """One dict per grid row that has an instrument number."""
    docs = []
    for row in _ROW.findall(_grid(page) or ""):
        cells = _CELL.findall(row)
        if len(cells) != _COLUMNS or "<a " in cells[3]:  # the pager, the header's sort links
            continue
        c = [_text(x) for x in cells]
        if not c[3]:
            continue
        docs.append({
            "number": c[3],
            "filed": c[4],
            "code": c[5].upper(),
            "book": c[6] or None,
            "page": c[7] or None,
            "legal": [c[8]] if c[8] else [],
            "grantors": _names(c[1]),
            "grantees": _names(c[2]),
            "refs": list(dict.fromkeys(_CITED.findall(c[8]))),
        })  # fmt: skip
    return docs


def _names(cell: str) -> list[str]:
    return list(dict.fromkeys(n for n in (" ".join(p.split()) for p in cell.split(";")) if n))


def next_page(page: str) -> str | None:
    """The pager's event target for the page after the current one ("..." opens the next ten)."""
    grid = _grid(page) or ""
    current = _CURRENT.findall(grid)
    if not current:
        return None
    now = int(current[-1])
    links = _PAGE_LINK.findall(grid)
    for target, label in links:
        if label == str(now + 1):
            return html.unescape(target)
    if links and links[-1][1] == "..." and now % 10 == 0:
        return html.unescape(links[-1][0])
    return None


class EdoctecWebforms(DayIndexAdapter):
    """Base class: edoctec_webforms_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return self.config.base_url + SEARCH_PAGE

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base, url = self.config.base_url, self.search_url
        self.page(base, self.client.get(base))
        fields = form_state(self.page(url, self.client.get(url)))
        if "txtFiledFrom" not in fields or "txtFiledTo" not in fields:
            raise SearchRefused(f"{self.source_id}: the search page has no filing-date form")
        us = day.strftime("%m/%d/%Y")
        fields.update({"txtFiledFrom": us, "txtFiledTo": us,
                       "imgBtnSearch.x": "5", "imgBtnSearch.y": "5"})  # fmt: skip
        docs: list[dict[str, Any]] = []
        pages = 0
        while True:
            answer = self.page(url, self.client.post_form(url, fields))
            pages += 1
            if _grid(answer) is None:
                raise SearchRefused(f"{self.source_id}: no results grid in the answer to {day}")
            got = parse_docs(answer)
            if any(d["filed"] != us for d in got):
                raise SearchRefused(f"{self.source_id}: the answer to {day} has other days")
            docs += got
            target = next_page(answer)
            if not all_pages or target is None:
                break
            if pages >= MAX_PAGES or not got:
                raise SearchRefused(f"{self.source_id}: {day} does not end after {pages} pages")
            fields = form_state(answer)
            fields.update({"__EVENTTARGET": target, "__EVENTARGUMENT": ""})
        return DaySearch(total=len(docs), unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def edoctec_webforms_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: edoctec_webforms."""
    return _platform_adapters(PLATFORM, EdoctecWebforms, "EdoctecWebforms_")
