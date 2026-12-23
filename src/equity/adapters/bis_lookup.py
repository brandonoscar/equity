"""Business Information Systems "The Lookup" register of deeds index (North Carolina): one
generic adapter, one config per county (config/recorders/*.yaml with platform: bis_lookup).

A county's site (search.<county>deeds.com, <county>.bislandrecords.com) is plain PHP: no login,
no CAPTCHA, robots.txt 404 or without rules, and a disclaimer page about accuracy and liability
with no clause on automated access. One partition is one recording day:

    GET  index.php                 the disclaimer (sets the PHP session cookie)
    POST index.php                 Accept=Accept: the search menu; its name form posts to
                                   content.php?<n> (a number the page draws each time)
    POST content.php?<n>           searchType=name, no name, the day as both dates, every
                                   type (instType[ALL]=ALL): the day's whole index, one row
                                   per party searched, and `var totalRecords = N`

An answer holds at most 1000 rows (a month in a small county stops at 1000), so a day whose
count reaches 1000 is flagged search_capped (to split by type category before calling it
complete). A row gives the document id (2025002629), the recording date, the book type, book
and page (RB 1378 589), the county's short type code (D/T, SAT, D, ASGMT...), the property
description lines (PD:, LT:), whether the searched party is the grantor or the grantee, the
searched and the reverse party, and a cross-reference to the document it acts on (its id and
code, book and page: not read). The codes are the county's own and carry no names: a config
maps the codes seen in live rows; a code not in it loads as OTHER.
"""

from __future__ import annotations

import html
import re
import time
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, merge_party_rows
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "bis_lookup"
# The most rows one answer holds (seen 2026-12-16: a June 2025 Avery month stopped at 1000).
ANSWER_CAP = 1000

_FORM = re.compile(r'<form[^>]*action="(content\.php\?\d+)"[^>]*id="name_form"', re.S)
_TOTAL = re.compile(r"var totalRecords\s*=\s*(\d+)")
_ROW = re.compile(r'<tr id="(\d+)"[^>]*>(.*?)</tr>', re.S)
_CELL = re.compile(r'<td class="summary"\s+id="\d+">(.*?)</td>', re.S)
_DATE = re.compile(r"loadDetailsScreen\('\d+'\);\"[^>]*>\s*(\d{2}/\d{2}/\d{4})", re.S)
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _lines(cell: str) -> list[str]:
    return [t for t in (_text(p) for p in _BR.split(cell)) if t]


def search_form(page: str) -> str | None:
    """The name form's action (content.php?<n>) on the search menu."""
    m = _FORM.search(page)
    return None if m is None else m.group(1)


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    return None if m is None else int(m.group(1))


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One dict per result row: number, filed, code, book, page, legal, side, names."""
    rows = []
    for number, body in _ROW.findall(page):
        cells = _CELL.findall(body)
        d = _DATE.search(body)
        if len(cells) < 6 or d is None:
            continue
        book_info = _text(cells[0]).split()
        party_type = _text(cells[3]).upper()
        legal = [line for c in _lines(cells[2]) for line in [c] if line]
        rows.append({
            "number": number,
            "filed": d.group(1),
            "code": _text(cells[1]),
            "book": book_info[1] if len(book_info) > 1 else None,
            "page": book_info[2] if len(book_info) > 2 else None,
            "legal": legal,
            "side": "grantor" if party_type.startswith("GRANTOR") else "grantee",
            "names": _lines(cells[4]),
        })  # fmt: skip
    return rows


class MissingCount(SearchRefused):
    """A day's answer printed no result count."""


class ServerError(SearchRefused):
    """A day's search answered with an HTTP 5xx status."""


class BisLookup(DayIndexAdapter):
    """Base class: bis_lookup_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    # The site now and then answers a day with a page that carries no count, and the same
    # search a moment later answers normally (Avery, 2026-12-23); it also answers a day's
    # search with HTTP 500 now and then (Avery, McDowell, 2026-12-23): ask again after each
    # wait.
    MISSING_COUNT_WAITS: ClassVar[tuple[float, ...]] = (30.0, 120.0)

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        for wait in (*self.MISSING_COUNT_WAITS, None):
            try:
                return self._search_once(day)
            except (MissingCount, ServerError):
                if wait is None:
                    raise
                time.sleep(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    def _search_once(self, day: date) -> DaySearch:
        base = self.config.base_url
        self.page(base, self.client.get(base + "index.php"))
        menu = self.page(base, self.client.post_form(base + "index.php", {"Accept": "Accept"}))
        action = search_form(menu)
        if action is None:
            raise SearchRefused(f"{self.source_id}: the search menu has no name form")
        us = day.strftime("%m/%d/%Y")
        fields = {"searchType": "name", "search_type": "Standard", "sort_type": "Date",
                  "party_type": "Both", "entity_type": "Both", "last_name": "",
                  "first_name": "", "start_date": us, "end_date": us,
                  "instType[ALL]": "ALL"}  # fmt: skip
        url = base + action
        resp = self.client.post_form(url, fields)
        if resp.status >= 500:
            raise ServerError(f"{self.source_id}: HTTP {resp.status} from {url} for {day}")
        answer = self.page(url, resp)
        total = parse_total(answer)
        if total is None:
            raise MissingCount(f"{self.source_id}: no result count in the answer to {day}")
        rows = parse_rows(answer)
        return DaySearch(total=total, unit="party rows", read=len(rows), cap=ANSWER_CAP,
                         pages=1, docs=merge_party_rows(rows))  # fmt: skip


def bis_lookup_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: bis_lookup."""
    return _platform_adapters(PLATFORM, BisLookup, "BisLookup_")
