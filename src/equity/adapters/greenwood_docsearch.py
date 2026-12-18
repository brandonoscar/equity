"""Greenwood County (SC) Register of Deeds Document Search (www.greenwoodsc.gov/docsearchrod/),
a county-built React page over one JSON service: one adapter, its config in
config/recorders/*.yaml with platform: greenwood_docsearch.

The page's own search, as its script sends it:

    POST <base>asp/webAPI  {"action": "getResults", "searchType": "Name", "txt": "",
                            "deeds": true, "mortgages": true, "plats": true, "taxLiens": true,
                            "fromDate": "MM/DD/YYYY", "toDate": "MM/DD/YYYY",
                            "offsetRows": <n>, "fetchRows": 300, ...}
         -> {"totRec": <documents>, "details": [one per DOCUMENT: instrumentNumber,
            bookPage ("1657-2649"), volume (Deed, Mortgage, Plat, SCTaxLien, FedTaxLien),
            documentType, fromNames and toNames ([{"name": ...}]), legalDescription,
            recorded (M/D/YYYY), amount, related (the documents it is linked to, by volume and
            book-page)], ...}

The Name tab takes a blank name (the script refuses a blank only on the Book-Page, Legal
Description and Document# tabs), so a date range alone is a search. A page holds 300
documents (the page's own maxRowsPerPage), read on with offsetRows; a day holds 0 to about
95 (30 days sampled 2016-12-12 to 2026-10-06). The page asks the reader to agree to a
disclaimer of warranty (a dialog in the page; nothing is posted). Judgments, lis pendens and
mechanics' liens are not recorded here: the page sends the reader to the state court index.

A document cites others by volume and book-page, so its key is its volume, book and page
(MORTGAGE-1689-120); its instrument number stays its number. A related document recorded
on or before this one is kept as its citation (refs); later ones (the release of a
mortgage, say) are left to cite it. Documents whose type names a death certificate, a
marriage, a military discharge or a birth are dropped before anything is stored.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "greenwood_docsearch"
PAGE_SIZE = 300
SENSITIVE_TYPES = re.compile(r"DEATH|MARRIAGE|MILITARY|DD[- ]?214|BIRTH", re.I)


def _s(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _when(value: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value)
    return (int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else None


def book_key(volume: str, book_page: str) -> str | None:
    """('Mortgage', '1689-0120') -> 'MORTGAGE-1689-120'; None unless book and page are numbers."""
    m = re.fullmatch(r"(\d+)-(\d+)", book_page.strip())
    kind = re.sub(r"[^A-Z0-9]", "", volume.upper())
    return f"{kind}-{int(m.group(1))}-{int(m.group(2))}" if m and kind else None


def parse_answer(text: str) -> tuple[int, list[dict[str, Any]]] | None:
    """(the search's document count, this page's documents); None when the answer is not
    a results answer or carries an error."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or _s(data.get("errMsg")):
        return None
    total, details = data.get("totRec"), data.get("details")
    if not isinstance(total, int) or not isinstance(details, list):
        return None
    return total, details


def to_doc(d: dict[str, Any]) -> dict[str, Any] | None:
    """One document from a details entry; None for a sensitive type."""
    kind = _s(d.get("documentType"))
    if SENSITIVE_TYPES.search(kind):
        return None
    volume, book_page = _s(d.get("volume")), _s(d.get("bookPage"))
    book, _, page = book_page.partition("-")
    filed = _s(d.get("recorded"))
    refs = []
    for r in d.get("related") or ():
        key = book_key(_s(r.get("volume")), _s(r.get("bookPage")))
        when, mine = _when(_s(r.get("recorded"))), _when(filed)
        if key and when and mine and when <= mine and key not in refs:
            refs.append(key)
    names = {side: [n for n in (_s(x.get("name")) for x in d.get(field) or ()) if n]
             for side, field in (("grantors", "fromNames"), ("grantees", "toNames"))}  # fmt: skip
    number = _s(d.get("instrumentNumber"))
    key = book_key(volume, book_page) or number
    return {"number": number, "key": key, "filed": filed, "code": kind,
            "book": book or None, "page": page or None, "book_type": volume or None,
            "legal": [x for x in (_s(d.get("legalDescription")),) if x],
            "grantors": list(dict.fromkeys(names["grantors"])),
            "grantees": list(dict.fromkeys(names["grantees"])),
            "refs": [r for r in refs if r != key],
            "amount": _s(d.get("amount")) or None}  # fmt: skip


class GreenwoodDocsearch(DayIndexAdapter):
    """Base class: greenwood_docsearch_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}asp/webAPI"

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        when = day.strftime("%m/%d/%Y")
        details: list[dict[str, Any]] = []
        total, requests = 0, 0
        while True:
            body = {"id": -1, "offsetRows": len(details), "fetchRows": PAGE_SIZE,
                    "action": "getResults", "txt": "", "isValidIP": False,
                    "searchType": "Name", "exactSearch": False, "name2": "",
                    "startsWith1": True, "startsWith2": True, "partyDirection1": "Either",
                    "partyDirection2": "Either", "deeds": True, "mortgages": True,
                    "plats": True, "taxLiens": True, "fromDate": when, "toDate": when,
                    "includePartyName": False}  # fmt: skip
            url = self.search_url
            resp = self.client.post_bytes(url, json.dumps(body).encode(),
                                          {"Content-Type": "application/json"})  # fmt: skip
            parsed = parse_answer(self.page(url, resp))
            requests += 1
            if parsed is None:
                raise SearchRefused(f"{self.source_id}: the answer to {day} is not a result")
            total, part = parsed
            details.extend(part)
            if not all_pages or not part or len(details) >= total:
                break
        docs = [doc for d in details if (doc := to_doc(d)) is not None]
        return DaySearch(total=total, unit="documents", read=len(details), cap=None,
                         pages=requests, docs=docs)  # fmt: skip


def greenwood_docsearch_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: greenwood_docsearch."""
    return _platform_adapters(PLATFORM, GreenwoodDocsearch, "GreenwoodDocsearch_")
