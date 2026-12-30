"""eDocTec "PublicRecords" county clerk index (Texas): one generic adapter, one config per county
(config/recorders/*.yaml with platform: edoctec_records).

A county's site (www.edoctecinc.com/<County>PublicRecords/, mclennan.edoctec.com/<County>
PublicRecords/) is an ASP.NET MVC app: no login, no CAPTCHA, robots.txt 404, and About,
privacy and public-record pages with no clause on automated access. One partition is one
recording day:

    GET  Home/Index                  the search form (sets the session cookie and the
                                     anti-forgery token)
    POST Home/Index                  __RequestVerificationToken, DateFrom = the day, DateTo =
                                     the next day (the end is exclusive), no name, no number,
                                     PageSize=200: the first 200 rows, "N Documents" and
                                     "M Total Records"
    GET  Home/PagedSearch?page=N     the next 200 rows of the same search (session state)

A row is one party of one document: the instrument number (25-1271), the filing date, the book
(volume) and page, the party type (Grantor or Grantee), the name and the document type name.
The type names are the county clerk's (WARRANTY DEED, RELEASE OF LIEN...), so a config maps
them by name. The index has no legal description, amount or parcel id.

"N Documents" counts index entries, not numbers: a document entered twice under one number, once
with its image file and once with "No Image", counts as two (Coryell 2022-03-08, Mitchell
2017-08-17). Such a day is whole when every row was read and the entries add up to N; the entries
load as the one document they are, and its stored record says how many there were.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, merge_party_rows
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "edoctec_records"
PAGE_SIZE = 200
# More pages than any county records in a day (Coryell, the largest: about 60 documents).
MAX_PAGES = 50

_TOKEN = re.compile(r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"')
_DOCS = re.compile(r"([\d,]+)\s*Documents?\b")
_RECORDS = re.compile(r"([\d,]+)\s*Total Records")
_ROW = re.compile(r"<tr[^>]*>\s*(<td.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def token(page: str) -> str | None:
    m = _TOKEN.search(page)
    return None if m is None else html.unescape(m.group(1))


def parse_counts(page: str) -> tuple[int, int] | None:
    """(documents, party rows) the answer counts."""
    d, r = _DOCS.search(page), _RECORDS.search(page)
    if d is None or r is None:
        return None
    return int(d.group(1).replace(",", "")), int(r.group(1).replace(",", ""))


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One dict per result row: number, filed, book, page, side, names, code, image."""
    rows = []
    for body in _ROW.findall(page):
        cells = [_text(c) for c in _CELL.findall(body)]
        if len(cells) < 7 or not re.fullmatch(r"\d{2}/\d{2}/\d{4}", cells[1]):
            continue
        rows.append({
            "number": cells[0],
            "filed": cells[1],
            "book": cells[2] or None,
            "page": cells[3] or None,
            "side": "grantor" if cells[4].upper().startswith("GRANTOR") else "grantee",
            "names": [cells[5]] if cells[5] else [],
            "code": cells[6].upper(),
            "image": cells[8] if len(cells) > 8 else "",
            "legal": [],
        })  # fmt: skip
    return rows


class EdoctecRecords(DayIndexAdapter):
    """Base class: edoctec_records_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    # DateTo is exclusive on most of these sites but not on Falls County's (2025-06-02 came back
    # with 10 documents of 06-03): the next day's documents are left to the next day everywhere.
    end_day_included: ClassVar[bool] = True

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        form_url = base + "Home/Index"
        form = self.page(form_url, self.client.get(form_url))
        tok = token(form)
        if tok is None:
            raise SearchRefused(f"{self.source_id}: the search form has no anti-forgery token")
        fields = {"__RequestVerificationToken": tok, "DateFrom": day.isoformat(),
                  "DateTo": (day + timedelta(days=1)).isoformat(), "FullName": "",
                  "InstrumentNo": "", "PageSize": str(PAGE_SIZE)}  # fmt: skip
        answer = self.page(form_url, self.client.post_form(form_url, fields))
        counts = parse_counts(answer)
        if counts is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
        docs, records = counts
        rows = parse_rows(answer)
        pages = 1
        want = min(-(-records // PAGE_SIZE), MAX_PAGES) if all_pages else 1
        while pages < want:
            pages += 1
            url = f"{base}Home/PagedSearch?page={pages}"
            more = parse_rows(self.page(url, self.client.get(url)))
            if not more:
                raise SearchRefused(f"{self.source_id}: results page {pages} has no rows")
            rows.extend(more)
        merged = merge_party_rows(rows)
        entries = {(r["number"], r["image"]) for r in rows}
        if all_pages and len(merged) != docs and len(rows) == records and len(entries) == docs:
            held = Counter(number for number, _ in entries)
            for doc in merged:
                if held[doc["number"]] > 1:
                    doc["entries"] = held[doc["number"]]
        elif all_pages and len(merged) != docs:
            raise SearchRefused(f"{self.source_id}: {day}: {len(merged)} documents read, the "
                                f"site counts {docs}")  # fmt: skip
        return DaySearch(total=records, unit="party rows", read=len(rows), cap=None,
                         pages=pages, docs=merged)  # fmt: skip


def edoctec_records_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: edoctec_records."""
    return _platform_adapters(PLATFORM, EdoctecRecords, "EdoctecRecords_")
