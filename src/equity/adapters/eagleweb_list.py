"""Tyler EagleWeb recorder index read from its result list (Texas): one generic adapter, one
config per county (config/recorders/*.yaml with platform: eagleweb_list).

A county's site (<host>/<app>/web/) opens on a liability disclaimer whose "I Acknowledge" button
posts guest=true: a free guest session with no account, no password and no CAPTCHA (allowed by
the owner on 2026-12-22 where no terms ban automated access). One partition is one recording day:

    GET  web/                              the disclaimer and its session's login address
    POST web/loginPOST.jsp;jsessionid=...  guest=true: the document search form
    POST eagleweb/docSearchPOST.jsp        <recording date>Start = End = the day, AllDocuments =
                                           ALL, no name: "N items found" and the first 100 rows
    GET  eagleweb/docSearchResults.jsp?searchId=S&page=P   the other pages

The session is kept from day to day and opened again when the site drops it. A result row gives
the document's type, number, recording time, grantors, grantees, the numbers of the documents it
relates to and a legal line (cut with "..." when long). The list shows five names a side at most
and cuts long names, marking both with "..."; only such a row (about 2 in 100) has its detail
page read (GET eagleweb/viewDoc.jsp?node=...), which lists every party in a row of its own.
Unlike the Pennsylvania EagleWeb site (tyler_eagleweb.py) a person is listed "LAST FIRST M"
with no comma inside the name, so a side is split on its commas; only a company or name
ending ("ACME, INC", "DOE JOHN, JR") is put back on the name before it.

Rows without a recording date are the clerk's vital and marriage records: they are never kept.
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urljoin

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.http import PoliteClient
from equity.adapters.tyler_eagleweb import ORG_TAILS, PERSON_TAILS
from equity.matching.orgs import clean

PLATFORM = "eagleweb_list"
MAX_PAGES = 100

_LOGIN = re.compile(r'action="\.\./web/(loginPOST\.jsp[^"]*)"')
_DATE_FIELD = re.compile(r'name="(Rec(?:ording)?Date(?:ID)?)Start"')
_DOC_TYPE_TOTAL = re.compile(r'name="docTypeTotal"[^>]*value="(\d+)"')
_TOTAL = re.compile(r"([\d,]+) items? found")
_ONE = re.compile(r"One item found")
_NONE = re.compile(r"No (?:results|items|documents|records)[^<]{0,40}found|Nothing found", re.I)
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")
_ROW_START = re.compile(r'<tr class="(?:odd|even)">')
_TYPE_NUMBER = re.compile(r"<strong>(.*?)</strong>", re.S)
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")
_RECORDED = re.compile(r"<b>\s*RecordingDate:\s*</b>\s*(\d{2}/\d{2}/\d{4})")
_FIELD = {
    k: re.compile(r"<b>\s*" + label + r":\s*</b>(.*?)</td>", re.S)
    for k, label in (
        ("grantors", "Grantor"),
        ("grantees", "Grantee"),
        ("related", "Related"),
        ("legal", "Legal"),
    )
}
_RELATED_NUMBERS = re.compile(r"Doc#:\s*([^:]*)$")
_NODE = re.compile(r"viewDoc\.jsp\?node=(\w+)")
_PARTY_TABLE = {
    "grantors": re.compile(r"<th>\s*Grantor\s*</th>(.*?)</table>", re.S),
    "grantees": re.compile(r"<th>\s*Grantee\s*</th>(.*?)</table>", re.S),
}
_PARTY = re.compile(r'<span class="text"\s*>(.*?)</span>', re.S)
CUT = "..."
_TAILS = ORG_TAILS | PERSON_TAILS


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def split_names(joined: str) -> list[str]:
    """'DOE JOHN A, DOE JANE, ACME BANK, N.A.' -> the three names, each once."""
    names: list[str] = []
    for part in (p.strip() for p in joined.split(",")):
        if not part:
            continue
        if names and clean(part) in _TAILS:
            names[-1] = f"{names[-1]}, {part}"
        else:
            names.append(part)
    return list(dict.fromkeys(names))


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    if m is not None:
        return int(m.group(1).replace(",", ""))
    if _ONE.search(page):
        return 1
    return 0 if _NONE.search(page) else None


def parse_parties(page: str) -> dict[str, list[str]]:
    """Every grantor and grantee of a document's detail page, one per table row."""
    out: dict[str, list[str]] = {}
    for side, table in _PARTY_TABLE.items():
        names = (_text(n) for t in table.findall(page) for n in _PARTY.findall(t))
        out[side] = list(dict.fromkeys(n for n in names if n))
    return out


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One dict per result row; a row with no recording date (marriages, births, deaths) keeps
    nothing but its type and number."""
    rows: list[dict[str, Any]] = []
    for chunk in _ROW_START.split(page)[1:]:
        head = _TYPE_NUMBER.search(chunk)
        parts = _BR.split(head.group(1), maxsplit=1) if head else []
        if len(parts) != 2:
            continue
        row: dict[str, Any] = {"code": _text(parts[0]).upper(), "number": _text(parts[1])}
        recorded = _RECORDED.search(chunk)
        row["filed"] = recorded.group(1) if recorded else None
        if recorded:
            f = {k: _text(m.group(1)) if (m := pat.search(chunk)) else ""
                 for k, pat in _FIELD.items()}  # fmt: skip
            cited = _RELATED_NUMBERS.search(f["related"])
            numbers = cited.group(1).split(",") if cited else []
            node = _NODE.search(chunk)
            cut = CUT in f["grantors"] or CUT in f["grantees"]
            row |= {
                "cut_node": node.group(1) if node and cut else None,
                "book": None,
                "page": None,
                "grantors": split_names(f["grantors"]),
                "grantees": split_names(f["grantees"]),
                "refs": list(dict.fromkeys(n.strip() for n in numbers if n.strip())),
                "legal": [f["legal"]] if f["legal"] and f["legal"] != "See Instrument" else [],
            }
        rows.append(row)
    return rows


class EagleWebList(DayIndexAdapter):
    """Base class: eagleweb_list_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client)
        self._form: tuple[str, str] | None = None  # date field, number of document types

    def new_session(self) -> None:
        """Keep the guest session from day to day; search() opens a new one when it is gone."""

    def _login(self) -> tuple[str, str]:
        super().new_session()
        web = urljoin(self.config.base_url, "web/")
        action = _LOGIN.search(self.page(web, self.client.get(web)))
        if action is None:
            raise SearchRefused(f"{self.source_id}: no guest entry on the disclaimer page")
        url = web + html.unescape(action.group(1))
        form = self.page(url, self.client.post_form(url, {"submit": "I Acknowledge",
                                                          "guest": "true"}))  # fmt: skip
        field, types = _DATE_FIELD.search(form), _DOC_TYPE_TOTAL.search(form)
        if field is None or types is None:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        return field.group(1), types.group(1)

    def _first_page(self, day: date) -> tuple[int, str]:
        url = urljoin(self.config.base_url, "eagleweb/docSearchPOST.jsp")
        us = day.strftime("%m/%d/%Y")
        for fresh in (self._form is None, True):
            if fresh:
                self._form = self._login()
            assert self._form is not None
            field, types = self._form
            answer = self.page(url, self.client.post_form(url, {
                f"{field}Start": us, f"{field}End": us, "AllDocuments": "ALL",
                "docTypeTotal": types}))  # fmt: skip
            total = parse_total(answer)
            if total is not None:
                return total, answer
        raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        for _ in range(2):  # the server has cut a page short once in 7,300 days: ask again
            found = self._search(day, all_pages)
            if not all_pages or found.read >= found.total or found.pages >= MAX_PAGES:
                return found
            self._form = None
        raise SearchRefused(f"{self.source_id}: {found.read} of {found.total} rows on {day}")

    def _search(self, day: date, all_pages: bool) -> DaySearch:
        total, answer = self._first_page(day)
        rows = parse_rows(answer)
        sid = _SEARCH_ID.search(answer)
        pages = 1
        while all_pages and len(rows) < total and sid is not None and pages < MAX_PAGES:
            pages += 1
            url = urljoin(
                self.config.base_url,
                f"eagleweb/docSearchResults.jsp?searchId={sid.group(1)}&page={pages}",
            )
            got = parse_rows(self.page(url, self.client.get(url)))
            if not got:
                break
            rows += got
        docs = [r for r in rows if r["filed"] is not None]
        for d in docs:
            node = d.pop("cut_node")
            if node is None or self.config.drops(d):
                continue
            url = urljoin(self.config.base_url, f"eagleweb/viewDoc.jsp?node={node}")
            for side, names in parse_parties(self.page(url, self.client.get(url))).items():
                if names:
                    d[side] = names
        return DaySearch(total=total, unit="documents", read=len(rows), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def eagleweb_list_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: eagleweb_list."""
    return _platform_adapters(PLATFORM, EagleWebList, "EagleWebList_")
