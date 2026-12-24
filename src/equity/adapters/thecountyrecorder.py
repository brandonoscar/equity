"""theCountyRecorder.com (Saul's Creek Engineering), the county recorder index six Arizona
counties publish on one shared host: one generic adapter, one config per county
(config/recorders/*.yaml with platform: thecountyrecorder), picked out by its county_key (the
site's CK: Cochise 18, Graham 1, Greenlee 2, La Paz 3, Navajo 4, Santa Cruz 8).

ASP.NET WebForms, plain HTTP: no login (a "Corporate Sign In" for paid subscribers is never
used), no CAPTCHA, robots.txt 404, and a disclaimer about accuracy and liability with no
clause on automated access, accepted with its "Yes, I Accept" button (a click-through: owner
ruling 2026-12-11). One partition is one recording day:

    GET  Introduction.aspx?CK=<key>   picks the county for the session; a new session is sent
                                      to Disclaimer.aspx first
    POST Disclaimer.aspx?RU=...       the disclaimer form with its Accept button
    GET  Search.aspx                  the document search form (the county now selected)
    POST Search.aspx                  tbDateStart = tbDateEnd = the day, every other field
                                      blank: answered by Results.aspx with "Document Count: N"
                                      and the first 100 documents
    POST Results.aspx                 cboPage = "<p>|<p>" and the Go button, for each further
                                      page of 100

A row is one document: its item number in the answer, the recording number (2026-06259, the
link to Document.aspx?DK=<site key>), the recording time, the type name, and every name with
its side (Grantor or Grantee) in two parallel lists. A later page repeats its rows within its
one table, so rows are kept once by item number, and the item numbers must run 1..N with no gap.
The detail page (legal description, parcel id, book and page, related documents, fees) is not
read: one more request a document. The index prints no amount.

A document naming AHCCCS (Arizona's Medicaid agency) is a medical lien or its release: it is
dropped before anything is stored, whatever its type, and left out of the day's count.

Only counties whose rows name each party's side are configured. Navajo, La Paz and Santa Cruz
print the names with the name-type column blank, so grantor and grantee cannot be told apart
without the detail page; a row like that stops the search (SearchRefused).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.edoctec_webforms import form_state
from equity.adapters.recorder_platform import platform_configs
from equity.adapters.rows import canonical_json

PLATFORM = "thecountyrecorder"
PAGE_SIZE = 100
# A day of the busiest county (Navajo, Cochise) is a few hundred documents.
MAX_PAGES = 40

_FORM = "ctl00$ctl00$MainContent$searchMainContent$"
ACCEPT = _FORM + "ctl01$btnAccept"
DATE_START = _FORM + "ctl00$tbDateStart"
DATE_END = _FORM + "ctl00$tbDateEnd"
SEARCH = _FORM + "ctl00$btnSearchDocuments"
PAGE = _FORM + "ctl00$cboPage"
PAGE_GO = _FORM + "ctl00$btnPageGo"
COUNTY = "ctl00$ctl00$ContentPlaceHolder_SelectCounty$ctl00$cboCounties"

_COUNT = re.compile(r"Document Count:\s*(\d+)")
NO_DOCUMENTS = "No documents were found that meet the search criteria."
_CRITERIA = re.compile(
    r"Recording Date\s*</[^>]+>\s*<[^>]+>\s*(\d{2}-\d{2}-\d{4}) To (\d{2}-\d{2}-\d{4})"
)
_TABLE = re.compile(r'<table[^>]*class="Results"[^>]*>(.*?)</table>', re.S)
_ROW = re.compile(r'<tr[^>]*class="results-data-row[^"]*"[^>]*>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_DK = re.compile(r"Document\.aspx\?DK=(\d+)")
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")
_FILED = re.compile(r"(\d{2})-(\d{2})-(\d{4})\s+(\d{1,2}:\d{2}:\d{2}\s*[AP]M)")
_ACTION = re.compile(r'<form[^>]*action="([^"]+)"')
_PAGE_OPTIONS = re.compile(r'<select[^>]*name="' + re.escape(PAGE) + r'"[^>]*>(.*?)</select>', re.S)
_OPTION_VALUE = re.compile(r'<option[^>]*value="([^"]*)"')
_SELECTED = re.compile(r'<option[^>]*selected="selected"[^>]*value="([^"]*)"')
_COLUMNS = 6
SIDES = {"GRANTOR": "grantors", "GRANTEE": "grantees"}
MEDICAL_PARTY = re.compile(r"\bAHCCCS\b|HEALTH CARE COST CONTAINMENT", re.I)


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _lines(cell: str) -> list[str]:
    return [_text(x) for x in _BR.split(cell) if _text(x)]


def searched_days(page: str) -> tuple[str, str] | None:
    """The recording-date range the answer says it searched ("12-01-2026", "12-01-2026")."""
    m = _CRITERIA.search(page)
    return (m.group(1), m.group(2)) if m else None


def doc_count(page: str) -> int | None:
    """The answer's document count: 0 where it says none were found, None where it says
    neither (a page that is not an answer)."""
    m = _COUNT.search(page)
    if m:
        return int(m.group(1))
    return 0 if NO_DOCUMENTS in page else None


def page_count(page: str) -> int:
    """How many pages the answer's page drop-down offers (1 when it has none)."""
    m = _PAGE_OPTIONS.search(page)
    return max(1, len(_OPTION_VALUE.findall(m.group(1)))) if m else 1


def parse_rows(page: str) -> dict[int, dict[str, Any]]:
    """{item number: document} for the result rows of one page."""
    table = _TABLE.search(page)
    out: dict[int, dict[str, Any]] = {}
    for row in _ROW.findall(table.group(1) if table else ""):
        cells = _CELL.findall(row)
        if len(cells) != _COLUMNS:
            continue
        item = _text(cells[0])
        if not item.isdigit():
            continue
        filed = _FILED.search(_text(cells[2]))
        dk = _DK.search(cells[1])
        doc: dict[str, Any] = {
            "number": _text(cells[1]),
            "filed": f"{filed.group(1)}/{filed.group(2)}/{filed.group(3)}" if filed else "",
            "time": filed.group(4) if filed else None,
            "code": _text(cells[3]).upper(),
            "book": None,
            "page": None,
            "legal": [],
            "grantors": [],
            "grantees": [],
            "other_names": [],
            "dk": dk.group(1) if dk else None,
        }
        names, sides = _lines(cells[4]), _lines(cells[5])
        if len(names) != len(sides):
            raise SearchRefused(f"row {item}: {len(names)} names but {len(sides)} name types "
                                "(a county that prints no sides is not configured)")  # fmt: skip
        for name, side in zip(names, sides, strict=True):
            bucket = doc[SIDES.get(side.upper(), "other_names")]
            if name not in bucket:
                bucket.append(name)
        out[int(item)] = doc
    return out


def medical(d: Mapping[str, Any]) -> bool:
    """A document one of whose parties is Arizona's Medicaid agency."""
    names = [*d["grantors"], *d["grantees"], *d["other_names"]]
    return any(MEDICAL_PARTY.search(n) for n in names)


def selected_county(page: str) -> str | None:
    """The value of the county drop-down's selected option ("18|COCHISE")."""
    at = page.find(f'name="{COUNTY}"')
    if at < 0:
        return None
    m = _SELECTED.search(page[at : page.find("</select>", at)])
    return html.unescape(m.group(1)) if m else None


class TheCountyRecorder(DayIndexAdapter):
    """Base class: thecountyrecorder_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    county_key: ClassVar[int] = 0

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}Introduction.aspx?CK={self.county_key}"

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """The base scrub, plus the names a row gave with no side."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(super().scrub_fixture(content))
        for d in data["docs"]:
            d["other_names"] = [pseudonym("name", n) for n in d.get("other_names") or ()]
        return canonical_json(data)

    def _open_county(self) -> str:
        """The search form of this county, after the disclaimer in a new session."""
        base = self.config.base_url
        intro = self.page(self.search_url, self.client.get(self.search_url))
        if ACCEPT in intro:
            action = _ACTION.search(intro)
            if action is None:
                raise SearchRefused(f"{self.source_id}: the disclaimer page has no form")
            url = base + html.unescape(action.group(1)).removeprefix("./")
            fields = form_state(intro)
            fields[ACCEPT] = "Yes, I Accept"
            self.page(url, self.client.post_form(url, fields))
        url = base + "Search.aspx"
        form = self.page(url, self.client.get(url))
        county = selected_county(form)
        if county is None or county.split("|", 1)[0] != str(self.county_key):
            raise SearchRefused(f"{self.source_id}: the search form has county {county!r}, "
                                f"not CK={self.county_key}")  # fmt: skip
        return form

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        form = self._open_county()
        fields = form_state(form)
        if DATE_START not in fields or DATE_END not in fields:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        us = day.strftime("%m/%d/%Y")
        fields.update({DATE_START: us, DATE_END: us, SEARCH: "Search"})
        url = base + "Search.aspx"
        answer = self.page(url, self.client.post_form(url, fields))
        total = doc_count(answer)
        if total is None:
            raise SearchRefused(f"{self.source_id}: no document count in the answer to {day}")
        dashed = day.strftime("%m-%d-%Y")
        if searched_days(answer) != (dashed, dashed):
            raise SearchRefused(f"{self.source_id}: the answer to {day} searched "
                                f"{searched_days(answer)}")  # fmt: skip
        rows = parse_rows(answer)
        pages, last = 1, page_count(answer)
        results = base + "Results.aspx"
        while all_pages and pages < last:
            if pages >= MAX_PAGES:
                raise SearchRefused(f"{self.source_id}: {day} does not end after {pages} pages")
            pages += 1
            fields = form_state(answer)
            fields.update({PAGE: f"{pages}|{pages}", PAGE_GO: "Go"})
            answer = self.page(results, self.client.post_form(results, fields))
            got = parse_rows(answer)
            want = range((pages - 1) * PAGE_SIZE + 1, min(pages * PAGE_SIZE, total) + 1)
            if sorted(got) != list(want):
                raise SearchRefused(f"{self.source_id}: page {pages} of {day} holds items "
                                    f"{min(got, default=0)}-{max(got, default=0)}")  # fmt: skip
            rows.update(got)
        if all_pages and sorted(rows) != list(range(1, len(rows) + 1)):
            raise SearchRefused(f"{self.source_id}: the items of {day} have a gap")
        docs = [rows[i] for i in sorted(rows)]
        if any(d["filed"] != us for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} has other days")
        kept = [d for d in docs if not medical(d)]
        return DaySearch(total=total - (len(docs) - len(kept)), unit="documents", read=len(kept),
                         cap=None, pages=pages, docs=kept)  # fmt: skip


def adapter_class(d: Mapping[str, Any]) -> type[DayIndexAdapter]:
    cfg = load_config(d)
    key = int(d["county_key"])
    name = "TheCountyRecorder_" + cfg.source_id.replace(".", "_")
    return type(name, (TheCountyRecorder,),
                {"source_id": cfg.source_id, "config": cfg, "county_key": key})  # fmt: skip


def thecountyrecorder_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: thecountyrecorder."""
    return tuple(adapter_class(d) for d in platform_configs(PLATFORM))
