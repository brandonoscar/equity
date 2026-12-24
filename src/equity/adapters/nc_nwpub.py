"""Surry County (NC) Register of Deeds index in the county's public records search
(rod.co.surry.nc.us/surryncnwpub/): config/recorders/nc.surry.recorder_index.yaml
(platform: nc_nwpub).

The page (realestatesearch.asp) asks for no login and shows no CAPTCHA; a login is offered only
to start a print session. robots.txt answers 404. The search is an XML service the page calls:

    GET SearchService.asp?cmd=search&indextype=1&searchtype=<1|2>&codetype=3
        &fromdate=MM/DD/YYYY&todate=MM/DD/YYYY&resultstype=1&maxrecordcount=10000&sortorder=1
        -> <SearchResponse><recordcount>N</recordcount><doccount>D</doccount>
    GET SearchService.asp?cmd=getall&start=0&offset=N   (the same session's rows)

With no name, the consolidated real property index (indextype 1) answers every index row
recorded in the date range, parties of either kind (codetype 3). A row names one party in the
grantor column (`or`) and one in the grantee column (`ee`), with the document number (`dn`),
kind code (`ki`: DT, DEED, CAN, ...), book and page, description, the book-page it cites
(`rki` `rbk` `rpg`) and an amount (`mo`). A grantor search (searchtype 1) answers one row per
grantor, its name in `or`; a grantee search (searchtype 2) one row per grantee, its name in
`ee` (the other column holds a name from the other side). The site's document-party call
lists every name under both sides, so it does not tell them apart; a day is therefore two
searches, the grantors read from the first and the grantees from the second. A role suffix
the index carries beside a name (`ors`/`ees`: TR, AGT, AIF) is not part of the name.

A day whose row count reaches the site's maximum (10,000) is flagged search_capped. The
cited book-page is kept in the source record ("related"); it is not loaded as a ref, which
the day index makes by document number.
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any
from urllib.parse import urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "nc_nwpub"
FORM = "realestatesearch.asp"
SERVICE = "SearchService.asp"
MAX_RECORDS = 10000  # the page's maxrecordcount: a search answers at most this many rows
_ROW = re.compile(r"(?s)<r>(.*?)</r>")
_COUNT = re.compile(r"<recordcount>(\d+)</recordcount>")
_DOCS = re.compile(r"<doccount>(\d+)</doccount>")


def _field(row: str, tag: str) -> str:
    m = re.search(rf"(?s)<{tag}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>", row)
    return " ".join(html.unescape(m[1]).split()) if m else ""


def parse_rows(xml: str) -> list[dict[str, str]]:
    """getall's rows as {field: text} (CDATA unwrapped, spaces collapsed)."""
    keys = ("da", "or", "ee", "ki", "bk", "pg", "de", "dn", "rki", "rbk", "rpg", "mo")
    return [{k: _field(r, k) for k in keys} for r in _ROW.findall(xml)]


def _money(raw: str) -> str | None:
    return raw if raw and raw not in ("$0.00", "0", "0.00") else None


def merge_docs(grantor_rows: list[dict[str, str]],
               grantee_rows: list[dict[str, str]]) -> list[dict[str, Any]]:  # fmt: skip
    """One document per number: grantors from the grantor search's `or`, grantees from the
    grantee search's `ee`, the other fields from the first row seen."""
    docs: dict[str, dict[str, Any]] = {}
    for side, col, rows in (("grantors", "or", grantor_rows), ("grantees", "ee", grantee_rows)):
        for r in rows:
            number = r["dn"]
            if not number:
                continue
            d = docs.get(number)
            if d is None:
                legal = r["de"]
                related = (f"{r['rki']} {r['rbk']}/{r['rpg']}".strip()
                           if r["rbk"] else "")  # fmt: skip
                d = docs[number] = {
                    "number": number, "filed": r["da"], "code": r["ki"],
                    "book": r["bk"] or None, "page": r["pg"] or None,
                    "legal": [legal] if legal else [], "grantors": [], "grantees": [],
                    "amount": _money(r["mo"]), "related": [related] if related else [],
                }  # fmt: skip
            name = r[col]
            if name and name not in d[side]:
                d[side].append(name)
    return list(docs.values())


class NcNwpub(DayIndexAdapter):
    """Surry-style public records search: one class per config with platform: nc_nwpub."""

    access_method = "html"

    @property
    def search_url(self) -> str:
        return self.config.base_url + FORM

    def _get(self, url: str) -> str:
        return self.page(url, self.client.get(url))

    def _side(self, day: date, searchtype: int) -> tuple[int, int, list[dict[str, str]]]:
        us = day.strftime("%m/%d/%Y")
        q = urlencode({"cmd": "search", "indextype": "1", "searchtype": str(searchtype),
                       "codetype": "3", "fromdate": us, "todate": us, "resultstype": "1",
                       "maxrecordcount": str(MAX_RECORDS), "sortorder": "1"})  # fmt: skip
        answer = self._get(f"{self.config.base_url}{SERVICE}?{q}")
        count, docs = _COUNT.search(answer), _DOCS.search(answer)
        if count is None or docs is None:
            raise SearchRefused(f"{self.source_id}: no record count in the answer to {day}")
        n = int(count[1])
        if n == 0:
            return 0, 0, []
        rows = parse_rows(self._get(f"{self.config.base_url}{SERVICE}?"
                                    f"cmd=getall&start=0&offset={n}"))  # fmt: skip
        return n, int(docs[1]), rows

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        self._get(self.search_url)  # opens the session the service answers in
        n1, d1, grantor_rows = self._side(day, 1)
        n2, d2, grantee_rows = self._side(day, 2)
        docs = merge_docs(grantor_rows, grantee_rows)
        # The two sides can differ by a document with no party on one side (a plat has
        # grantors only); refuse only when the merged documents fall short of a side's count.
        # A short read is flagged downstream (total against read), not refused here.
        if d1 != d2 and len(docs) < max(d1, d2):
            raise SearchRefused(f"{self.source_id}: {day} counted {d1} documents by grantor "
                                f"and {d2} by grantee, merged {len(docs)}")  # fmt: skip
        return DaySearch(total=n1 + n2, unit="party rows",
                         read=len(grantor_rows) + len(grantee_rows),
                         cap=MAX_RECORDS if max(n1, n2) >= MAX_RECORDS else None,
                         pages=2, docs=docs)  # fmt: skip


def nc_nwpub_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: nc_nwpub."""
    return _platform_adapters(PLATFORM, NcNwpub, "NcNwpub_")
