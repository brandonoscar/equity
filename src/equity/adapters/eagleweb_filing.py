"""Tyler EagleWeb recorder index whose result list prints the document's dollar amount and cited
instruments (Lancaster County NE): one generic adapter, one config per county
(config/recorders/*.yaml with `platform: eagleweb_filing`).

The login page has a "Public Login" button that posts guest=true: no user id, no password, no
CAPTCHA (guest sessions allowed by the owner 2026-12-22, docs/sources/access-rulings.md). One
partition is one filing day:

    GET  web/splash.jsp, web/login.jsp   the notice page and the login page
    POST web/loginPOST.jsp...            submit=Public Login, guest=true: the search form
    POST eagleweb/docSearchPOST.jsp      FilingDateStart = FilingDateEnd = the day, all types,
                                         no name: "N items" and the first 100 rows
    GET  eagleweb/docSearchResults.jsp?searchId=S&page=P   the other pages

One session serves many days; a page with no count means it expired, and the search logs in
again once. A row gives the type name, the instrument number, the filing time, both sides'
names, the legal line and a last line of remarks, dollar amounts and cited instruments:

    FA$260,000.00  $260,000.00        a deed of trust: the last amount is its Dollar Amount
    JT $585.00                        a deed: the documentary stamp tax paid, not a price
                                      (checked 2026-12-23: 585 / 2.25 per $1,000 = the
                                      260,000 deed of trust filed with it), so it stays in the
                                      record and is never loaded as a consideration
    2022-041638, 2022-041639          the cited instruments (a release's deed of trust)

Names print as LAST FIRST MIDDLE, one party per comma, a spouse as "LAST FIRST & HSB" (also WF,
SP): the relation is dropped from the name. A cut-off list ends in "..." and gets a
party_list_truncated data_issue. Three other EagleWeb layouts have their own adapters
(tyler_eagleweb.py: Chester PA, keyed by book and page).
"""

from __future__ import annotations

import calendar
import html
import re
from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.day_index import (
    PRICED_TYPES,
    SECURED_TYPES,
    DayIndexAdapter,
    DaySearch,
    SearchRefused,
)
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.rows import RecordContext

PLATFORM = "eagleweb_filing"
MAX_PAGES = 100

_LOGIN_ACTION = re.compile(r'action="\.\./web/(loginPOST\.jsp[^"]*)"')
_TYPE_TOTAL = re.compile(r'name="docTypeTotal"\s+value="(\d+)"')
_TOTAL = re.compile(r">\s*\*?\s*([\d,]+)\s+(?:results?|items?)\b", re.I)
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")
_ROW = re.compile(r'<tr class="(?:odd|even)">')
_TYPE_NUMBER = re.compile(r"<strong>(.*?)<br\s*/?>\s*([^<]*)</strong>", re.S)
_FILED = re.compile(r"<b>\w{3} (\w{3}) (\d{1,2}) [\d:]+ \w+ (\d{4})</b>")
_MONTHS = {m: i for i, m in enumerate(calendar.month_abbr) if m}
_SIDE = {
    side: re.compile(rf"<b>{label}:</b>(.*?)</td>", re.S)
    for side, label in (("grantors", "Grantor"), ("grantees", "Grantee"))
}
_LEGAL = re.compile(r'<td\s+valign="top" colspan="2">(.*?)</td>', re.S)
# The first table's end: a page's last row runs on into the page footer, which has its own.
_REMARKS = re.compile(r"</table>(.*?)</a>", re.S)
_MONEY = re.compile(r"\$([\d,]+\.\d\d)")
_CITED = re.compile(r"\b(\d{4})-(\d{6})\b")
_RELATION = re.compile(r"\s*&\s*(?:SP|HSB|WF)$")
_TAG = re.compile(r"<[^>]+>")
CUT = "..."


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    return int(m.group(1).replace(",", "")) if m is not None else None


def parties(joined: str) -> tuple[list[str], bool]:
    """The names of one side in order, and whether the site cut the list off."""
    parts = [p.strip() for p in joined.split(",")]
    names = [_RELATION.sub("", p).strip() for p in parts if p and CUT not in p]
    return list(dict.fromkeys(n for n in names if n)), any(CUT in p for p in parts)


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One document per result row, in the day-index shape."""
    docs = []
    for row in _ROW.split(page)[1:]:
        head = _TYPE_NUMBER.search(row)
        if head is None:
            continue
        filed = _FILED.search(row)
        day = f"{_MONTHS[filed[1]]:02d}/{int(filed[2]):02d}/{filed[3]}" if filed else ""
        sides, cut = {}, False
        for side, pattern in _SIDE.items():
            m = pattern.search(row)
            sides[side], short = parties(_text(m.group(1)) if m else "")
            cut = cut or short
        remarks = _REMARKS.search(row)
        last = _text(remarks.group(1)) if remarks else ""
        amounts = _MONEY.findall(last)
        docs.append({
            "number": _text(head.group(2)),
            "filed": day,
            "code": _text(head.group(1)).upper(),
            "book": None,
            "page": None,
            "legal": [line for line in map(_text, _LEGAL.findall(row)) if line],
            **sides,
            "printed_amount": amounts[-1] if amounts else None,
            "refs": list(dict.fromkeys(a + b for a, b in _CITED.findall(last))),
            "cut": cut,
        })  # fmt: skip
    return docs


class EagleWebFiling(DayIndexAdapter):
    """Base class: eagleweb_filing_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    _type_total: str | None = None

    def new_session(self) -> None:
        """Keep the guest session between days; search() logs in again when it has expired."""

    def _login(self) -> None:
        if self._transport is not None:
            self._transport.jar.clear()
        base = self.config.base_url
        splash, login = base + "web/splash.jsp", base + "web/login.jsp"
        self.page(splash, self.client.get(splash))
        action = _LOGIN_ACTION.search(self.page(login, self.client.get(login)))
        if action is None:
            raise SearchRefused(f"{self.source_id}: no public login form")
        url = base + "web/" + html.unescape(action.group(1))
        form = self.page(
            url, self.client.post_form(url, {"submit": "Public Login", "guest": "true"})
        )
        types = _TYPE_TOTAL.search(form)
        if 'name="FilingDateStart"' not in form or types is None:
            raise SearchRefused(f"{self.source_id}: the public login did not open the search")
        self._type_total = types.group(1)

    def _first(self, day: date) -> tuple[str, int]:
        url = self.config.base_url + "eagleweb/docSearchPOST.jsp"
        us = day.strftime("%m/%d/%Y")
        for _ in range(2):
            if self._type_total is None:
                self._login()
            fields = {"FilingDateStart": us, "FilingDateEnd": us, "AllDocuments": "ALL",
                      "docTypeTotal": self._type_total or ""}  # fmt: skip
            page = self.page(url, self.client.post_form(url, fields))
            total = parse_total(page)
            if total is not None:
                return page, total
            self._type_total = None  # expired: log in again once
        raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        page, total = self._first(day)
        docs = parse_rows(page)
        pages = 1
        found = _SEARCH_ID.search(page)
        while all_pages and len(docs) < total and found is not None and pages < MAX_PAGES:
            pages += 1
            url = (f"{self.config.base_url}eagleweb/docSearchResults.jsp"
                   f"?searchId={found.group(1)}&page={pages}")  # fmt: skip
            more = parse_rows(self.page(url, self.client.get(url)))
            if not more:
                break
            docs += more
        us = day.strftime("%m/%d/%Y")
        if any(d["filed"] != us for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} lists another day")
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        spec = self.config.codes.get(str(d["code"]))
        # A deed's figure is the stamp tax: only the types that secure or claim a sum load it.
        secured = spec is not None and spec.doc_type in SECURED_TYPES - PRICED_TYPES
        yield from super()._document(
            fetched, today, {**d, "amount": d["printed_amount"] if secured else None}
        )
        if d["cut"]:
            number = str(d["number"])
            ctx = RecordContext(fetched, self.config.county_fips, number or "no-number",
                                "recorder_document", dict(d))  # fmt: skip
            yield ctx.fact("data_issue", issue_code="party_list_truncated",
                           target_table="instrument_party",
                           detail={"number": number})  # fmt: skip


def eagleweb_filing_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: eagleweb_filing."""
    return _platform_adapters(PLATFORM, EagleWebFiling, "EagleWebFiling_")
