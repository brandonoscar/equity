"""Computer Arts "Recorded Documents" county recorder index (Idaho): one generic adapter, one
config per county (config/recorders/*.yaml with platform: computer_arts).

A county's site (recording.<county>.gov/) is an ASP.NET MVC app: no login, no CAPTCHA, robots.txt
404, no disclaimer or terms page (a copyright footer). One partition is one recording day:

    GET  /?InstSearch=&GCODE=&NameSearch=&FromDate=<day>&ToDate=<day>&filterbtn=Search
         every document recorded that day, one row each (all rows in one page; the grid
         pages in the browser): instrument number, recorded date, pages, received from,
         document type and description. "No records were found" on an empty day.
    GET  /Home/InstDetails/<number>
         one document: the transaction type, description, section / township / range and
         each name with its side ("R - Grantor", "E - Grantee").

So a day costs one search and one detail page per document kept (excluded types are not
read). The site shows no count beyond the rows themselves; a name search stops at 1,000 rows,
so 1,000 rows on a day are treated as possibly capped. The description is free text: a legal
description, a note, or for a release or assignment the cited instrument ("#252042"), which
becomes an instrument_ref where the type has a ref. Received From (the submitter) is not a
party and is not kept.

Some deployments (Adams County) answer a search with no name with "No records were found":
those have no day search and are not configured here (vendor-platforms.md).
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "computer_arts"
# Rows one answer can hold (a name search stops at 1,000).
CAP = 1000

_NO_RECORDS = re.compile(r"No records were found")
_TBODY = re.compile(r"<tbody.*?</tbody>", re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_REF = re.compile(r"#\s?(\d{4,})")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_day(page: str) -> list[dict[str, str]] | None:
    """The day's rows (number, filed, code, description); None when the page is not a results
    page."""
    body = _TBODY.search(page)
    if body is None:
        return None
    rows = []
    for tr in _ROW.findall(body.group(0)):
        cells = [_text(c) for c in _CELL.findall(tr)]
        if len(cells) < 7 or not cells[0].isdigit():
            continue
        rows.append({"number": cells[0], "filed": cells[1], "code": cells[5].upper(),
                     "description": cells[6]})  # fmt: skip
    if not rows and _NO_RECORDS.search(page) is None:
        return None
    return rows


def _field(page: str, name: str) -> str:
    """A detail field: an input's value or a textarea's text."""
    m = re.search(rf'name="{name}"[^>]*value="([^"]*)"', page)
    if m is None:
        m = re.search(rf'<textarea[^>]*name="{name}"[^>]*>(.*?)</textarea>', page, re.S)
    return _text(m.group(1)) if m else ""


def parse_detail(page: str) -> dict[str, Any] | None:
    """One document's page: number, type, description, section line and the names by side
    (names with a side other than grantor or grantee are counted, not kept)."""
    number = _field(page, "INNUMB")
    if not number:
        return None
    at = page.find("Grantors / Grantees")
    grantors: list[str] = []
    grantees: list[str] = []
    unsided = 0
    if at >= 0:
        for tr in _ROW.findall(page[at:]):
            cells = [_text(c) for c in _CELL.findall(tr)]
            if len(cells) < 2 or not cells[0]:
                continue
            side = cells[1].upper()
            names = grantors if side.startswith("R") else grantees if side.startswith("E") else None
            if names is None:
                unsided += 1
            elif cells[0] not in names:
                names.append(cells[0])
    section = _field(page, "FullSection")
    return {
        "number": number,
        "type": _field(page, "FullType"),
        "description": _field(page, "INDES1"),
        "section": "" if not section.replace("/", "").strip() else section,
        "grantors": grantors,
        "grantees": grantees,
        "unsided": unsided,
    }


class ComputerArts(DayIndexAdapter):
    """Base class: computer_arts_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        query = {"InstSearch": "", "GCODE": "", "NameSearch": "", "FromDate": day.isoformat(),
                 "ToDate": day.isoformat(), "filterbtn": "Search"}  # fmt: skip
        url = base + "?" + urlencode(query)
        rows = parse_day(self.page(url, self.client.get(url)))
        if rows is None:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a results page")
        docs = []
        for row in rows:
            if row["code"] in self.config.excluded:
                continue
            durl = f"{base}Home/InstDetails/{row['number']}"
            detail = parse_detail(self.page(durl, self.client.get(durl)))
            if detail is None and not row["code"] and not row["description"]:
                # A blank index entry (a number and a date only) has no document page: kept
                # with no names, so normalize records it as a data issue.
                detail = {"number": row["number"], "description": "", "section": "",
                          "grantors": [], "grantees": [], "unsided": 0}  # fmt: skip
            if detail is None or detail["number"] != row["number"]:
                raise SearchRefused(f"{self.source_id}: no detail page for {row['number']}")
            text = detail["description"] or row["description"]
            legal = [x for x in (text, detail["section"]) if x]
            docs.append({
                "number": row["number"],
                "filed": row["filed"],
                "code": row["code"],
                "book": None,
                "page": None,
                "legal": legal,
                "grantors": detail["grantors"],
                "grantees": detail["grantees"],
                "refs": _REF.findall(text),
                "unsided": detail["unsided"],
            })  # fmt: skip
        return DaySearch(total=len(rows), unit="documents", read=len(rows), cap=CAP, pages=1,
                         docs=docs)  # fmt: skip


def computer_arts_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: computer_arts."""
    return _platform_adapters(PLATFORM, ComputerArts, "ComputerArts_")
