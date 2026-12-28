"""Tyler EagleWeb recorder index with Michigan liber and page rows (Muskegon MI): the same
product, guest session and day search as eagleweb_guest.py, read from the result list. One
adapter class per county config (config/recorders/*.yaml with platform: eagleweb_liber).

What differs is the row: the type and number are plain text (the link is in the next cell),
the date line carries "Liber: 4387 Page: 979", and the cell beside the grantors holds the legal
lines and the parcel number ("..., Parcel: 07-030-200-0045-00"). Rows are 100 a page and
"*N results" gives the day's total.

The list cuts a long party list or legal description with "...", and names no related document
and no amount. The document's own page (eagleweb/viewDoc.jsp) has them, but after about 200 of
those pages the site put a reCAPTCHA on it (2026-12-23), so this adapter never opens one: a cut
name is left out and the document gets a party_list_split_ambiguous data_issue. Instruments are
keyed by liber and page (<source_id>:L<liber>-<page>); one without them keeps its number.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.eagleweb_guest import (
    MAX_PAGES,
    NAME_STYLES,
    EagleWebGuest,
    _text,
    parties,
)
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "eagleweb_liber"

_ROW = re.compile(r'<tr class="(?:odd|even)">')
_TYPE_NUMBER = re.compile(r"<strong>(.*?)<br\s*/?>\s*([^<]*)</strong>", re.S)
_FILED = re.compile(r"<b>\s*(\d{2}/\d{2}/\d{4})\b")
_BOOK_PAGE = re.compile(r"Liber:\s*(\w+)\s+Page:\s*(\w+)")
_GRANTOR = re.compile(r"<b>Grantor:</b>(.*?)</td>\s*<td[^>]*>(.*?)</td>", re.S)
_GRANTEE = re.compile(r"<b>Grantee:</b>(.*?)</td>", re.S)
_CUT = "..."
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")


def document_key(liber: str, page: str) -> str:
    return f"L{liber}-{page}"


def parse_rows(page: str, style: str) -> list[dict[str, Any]]:
    """One document per result row, in the day-index shape."""
    docs = []
    for row in _ROW.split(page)[1:]:
        head = _TYPE_NUMBER.search(row)
        if head is None:
            continue
        filed, book_page = _FILED.search(row), _BOOK_PAGE.search(row)
        first, second = _GRANTOR.search(row), _GRANTEE.search(row)
        grantors, guess1 = parties(_text(first.group(1)) if first else "", style)
        grantees, guess2 = parties(_text(second.group(1)) if second else "", style)
        legal = _text(first.group(2)).strip(" ,") if first else ""
        whole1 = [n for n in grantors if not n.endswith(_CUT)]
        whole2 = [n for n in grantees if not n.endswith(_CUT)]
        lost = len(whole1) < len(grantors) or len(whole2) < len(grantees)
        docs.append({
            "key": document_key(*book_page.groups()) if book_page else None,
            "number": _text(head.group(2)),
            "filed": filed.group(1) if filed else "",
            "code": _text(head.group(1)).upper(),
            "book": book_page.group(1) if book_page else None,
            "page": book_page.group(2) if book_page else None,
            "legal": [legal] if legal else [],
            "grantors": whole1,
            "grantees": whole2,
            "refs": [],
            "split_ambiguous": guess1 or guess2 or lost,
        })  # fmt: skip
    return docs


class EagleWebLiber(EagleWebGuest):
    """Base class: eagleweb_liber_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        page, total = self._first(day)
        docs = parse_rows(page, self.name_style)
        pages = 1
        found = _SEARCH_ID.search(page)
        while all_pages and len(docs) < total and found is not None and pages < MAX_PAGES:
            pages += 1
            url = (f"{self.config.base_url}eagleweb/docSearchResults.jsp"
                   f"?searchId={found.group(1)}&page={pages}")  # fmt: skip
            more = parse_rows(self.page(url, self.client.get(url)), self.name_style)
            if not more:
                break
            docs += more
        if total and not docs:
            raise SearchRefused(f"{self.source_id}: no row read from the answer to {day}")
        us = day.strftime("%m/%d/%Y")
        if any(d["filed"] and d["filed"] != us for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} lists another day")
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def eagleweb_liber_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: eagleweb_liber, except a
    config held out with `enabled: false` (it is still checked)."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        style, field = str(d["name_style"]), str(d["date_field"])
        if style not in NAME_STYLES:
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: name_style {style} is not "
                             f"one of {NAME_STYLES}")  # fmt: skip
        if d.get("enabled", True) is False:
            continue
        out.append(type("EagleWebLiber_" + cfg.source_id.replace(".", "_"), (EagleWebLiber,),
                        {"source_id": cfg.source_id, "config": cfg, "date_field": field,
                         "name_style": style}))  # fmt: skip
    return tuple(out)
