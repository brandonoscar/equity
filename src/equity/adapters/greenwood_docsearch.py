"""Greenwood County (SC) Register of Deeds documents in the county's Document Search
(www.greenwoodsc.gov/docsearchrod/): one config,
config/recorders/sc.greenwood.recorder_index.yaml (platform: greenwood_docsearch).

The page is a single-page app over one JSON endpoint, <base>docsearchrod/asp/webAPI. There is
no login or CAPTCHA; the page opens on a disclaimer (accuracy, and a request to report a
social security or account number) that a visitor closes. robots.txt disallows the county's
map, test and script folders, not docsearchrod. The app's name search is

    POST <base>docsearchrod/asp/webAPI
    {"action": "getResults", "searchType": "Name", "txt": "", "fromDate": "MM/DD/YYYY",
     "toDate": "MM/DD/YYYY", "deeds": true, "mortgages": true, "plats": true,
     "taxLiens": true, "offsetRows": 0, "fetchRows": 300, "isValidIP": false, ...}

A blank name with a recorded-date range answers every document of the four books (deeds,
mortgages, plats, federal and state tax liens) in the range, a page at a time with the total
(totRec). `isValidIP` is what the app sends after asking the server whether the visitor's
address is one of the county's; a public visitor's answer is false, and that is what is sent
(the address is never looked up). A document gives its instrument number (202500003991: year
and a sequence), book ("volume": Deed, Mortgage, Plat, FedTaxLien, SCTaxLien), book-page,
type by name ("Deed", "Mortgage", "SC Tax Lien", ...), recorded date and time, every name on
each side, the legal description, a consideration amount on deeds and the book-page of
related documents (kept in the source record; refs in the index are by instrument number,
so they are not loaded as refs). A state tax lien's amount is the end of its legal text
("Individual $1,234.56"), read as the document's amount.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "greenwood_docsearch"
API = "docsearchrod/asp/webAPI"
PAGE = 300  # rows in one answer (the app's maxRowsPerPage)
MAX_PAGES = 40  # a day of more than 12,000 documents is refused, never loaded short
# The trailing amount of a tax lien's legal text: "$1,234.56" or "1234.56".
_TRAILING_MONEY = re.compile(r"\$?\d[\d,]*\.\d\d$")


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _names(value: Any) -> list[str]:
    out = (_clean(x.get("name")) for x in value or () if isinstance(x, Mapping))
    return list(dict.fromkeys(n for n in out if n))


def us_filed(value: Any) -> str:
    """'6/2/2025' -> '06/02/2025'; anything else -> ''."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", _clean(value))
    if not m:
        return ""
    try:
        return date(int(m[3]), int(m[1]), int(m[2])).strftime("%m/%d/%Y")
    except ValueError:
        return ""


def amount_of(r: Mapping[str, Any]) -> str | None:
    """The document's amount as the site writes it: the amount field (a deed's
    consideration), or for a tax lien the money that ends its legal text."""
    raw = _clean(r.get("amount"))
    if raw:
        return raw
    if "taxlien" in _clean(r.get("volume")).lower():
        words = _clean(r.get("legalDescription")).split()
        if words and _TRAILING_MONEY.fullmatch(words[-1]):
            return words[-1]
    return None


def parse_doc(r: Mapping[str, Any]) -> dict[str, Any]:
    """One API document as the day index's fields."""
    book, _, page = _clean(r.get("bookPage")).partition("-")
    legal = _clean(r.get("legalDescription"))
    related = [
        f"{_clean(x.get('volume'))} {_clean(x.get('bookPage'))}"
        for x in r.get("related") or ()
        if isinstance(x, Mapping) and _clean(x.get("bookPage"))
    ]
    return {
        "number": _clean(r.get("instrumentNumber")),
        "filed": us_filed(r.get("recorded")),
        "code": _clean(r.get("documentType")),
        "book": f"{_clean(r.get('volume'))} {book}".strip() if book else None,
        "page": page or None,
        "legal": [legal] if legal else [],
        "grantors": _names(r.get("fromNames")),
        "grantees": _names(r.get("toNames")),
        "amount": amount_of(r),
        "related": related,
    }


def request_body(day: date, offset: int) -> dict[str, Any]:
    """The app's name search with a blank name over one recorded day."""
    us = day.strftime("%m/%d/%Y")
    return {"id": -1, "offsetRows": offset, "fetchRows": PAGE, "action": "getResults",
            "txt": "", "isValidIP": False, "searchType": "Name", "exactSearch": False,
            "name2": "", "startsWith1": True, "startsWith2": True,
            "partyDirection1": "Either", "partyDirection2": "Either", "deeds": True,
            "mortgages": True, "plats": True, "taxLiens": True, "fromDate": us, "toDate": us,
            "includePartyName": False, "historyText": ""}  # fmt: skip


class GreenwoodDocSearch(DayIndexAdapter):
    """Greenwood Register of Deeds documents: one class per config with platform:
    greenwood_docsearch."""

    access_method = "api"

    @property
    def search_url(self) -> str:
        return self.config.base_url + API

    def _ask(self, day: date, offset: int) -> Mapping[str, Any]:
        url = self.search_url
        body = json.dumps(request_body(day, offset)).encode()
        resp = self.client.post_bytes(url, body, {"Content-Type": "application/json",
                                                  "Accept": "application/json"})  # fmt: skip
        try:
            answer = json.loads(self.page(url, resp))
        except json.JSONDecodeError as exc:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not JSON") from exc
        if not isinstance(answer, dict) or not isinstance(answer.get("details"), list):
            raise SearchRefused(f"{self.source_id}: no details list in the answer to {day}")
        if _clean(answer.get("errMsg")):
            raise SearchRefused(f"{self.source_id}: the search for {day} answered an error")
        return answer

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        rows: list[Mapping[str, Any]] = []
        total, pages = 0, 0
        while True:
            answer = self._ask(day, len(rows))
            pages += 1
            total = int(answer.get("totRec") or 0)
            got = [r for r in answer["details"] if isinstance(r, Mapping)]
            rows.extend(got)
            if not all_pages or not got or len(rows) >= total:
                break
            if pages >= MAX_PAGES:
                raise SearchRefused(f"{self.source_id}: {day} has more than "
                                    f"{MAX_PAGES * PAGE} documents")  # fmt: skip
        # One document per instrument number; read counts distinct documents, so a page that
        # repeats rows leaves the day short (search_rows_missing) rather than counted full.
        docs = list({d["number"]: d for d in (parse_doc(r) for r in rows)}.values())
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None, pages=pages,
                         docs=docs)  # fmt: skip


def greenwood_docsearch_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: greenwood_docsearch."""
    return _platform_adapters(PLATFORM, GreenwoodDocSearch, "GreenwoodDocSearch_")
