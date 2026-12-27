"""IMS "Probate Records" application (DeKalb County, AL Judge of Probate): one adapter, one
config per county (config/recorders/*.yaml with platform: ims_probate).

The site is an AngularJS page over a JSON service. It allows anonymous searches
(AllowAnonymousSearches in its public configuration) and says "Index records are free to search
and view"; only document images cost money, and none is requested. No login, no CAPTCHA,
robots.txt 404. The page's own search, as its script sends it:

    GET ProbateApi/ServerAPI/SearchResults?query=startDate=MM/DD/YYYY:endDate=MM/DD/YYYY:
        searchType=<book>&page=<n from 0>&itemsPerPage=100
        -> {"Result": true, "Data": {"results": [one per DOCUMENT], "totalItems": N, ...}}

The page itself lets a date range alone be a search, up to 365 days for one book type. A
partition here is WINDOW_DAYS days (day .. to), searched once per book: deed, mortgage,
miscellaneous (judgments, liens, releases, powers of attorney) and UCC (federal tax liens are
kept there). The probate court, marriage, incorporation, notary bond and plat books are never
searched.

A document gives the county's own record id (iID, unique across books: the instrument number
here, because the printed number is only the first page in a book), book, first page, recording
time, instrument type (cut at 20 characters by the site), every grantor and grantee (joined by
<br/>) and, on most mortgages, the amount secured. The same type name means different things in
different books (a RELEASE in the UCC book releases a federal tax lien), so a document's code is
its type and its book: "LIEN (MISC)". A year typed after a UCC type ("UCC  2017") is dropped.
The remarks (iDESC) are clerks' edit notes, not legal descriptions, and are not kept. A row can
come back several times; it is kept once.

Dropped before anything is stored: a lien or its release where a medical provider or child
support claims against someone who is not an organization, and a DISCHARGE that names no
organization at all (it could be a military discharge).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date
from itertools import count
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, with_last_day
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.recorder_platform import day_partitions
from equity.matching.orgs import classify

PLATFORM = "ims_probate"
WINDOW_DAYS = 7
PAGE_SIZE = 100  # the largest page size the site offers
BOOKS = ("deed", "mortgage", "misc", "ucc")

_BREAK = re.compile(r"<br\s*/?>", re.I)
_YEAR = re.compile(r" (?:19|20)\d\d$")
PRIVATE_CLAIMANT = re.compile(
    r"\bHOSPITALS?\b|\bMEDICAL\b|\bHEALTH ?CARE\b|\bCLINIC\b|\bNURSING\b|\bAMBULANCE\b"
    r"|\bREGIONAL HEALTH\b|\bPHYSICIANS?\b|\bCHILD SUPPORT\b|\bHUMAN RESOURCES\b"
)
PRIVATE_TYPES = frozenset({
    "LIEN", "RELEASE", "PARTIAL RELEASE", "SATISFACTION", "DISCHARGE", "CANCELLATION",
    "ASSIGNMENT",
})  # fmt: skip


def _s(value: Any) -> str:
    return " ".join(html.unescape(str(value)).split()) if value is not None else ""


def names_of(value: Any) -> list[str]:
    """'A<br/>B' -> ['A', 'B'], blanks and repeats dropped."""
    parts = (_s(p) for p in _BREAK.split(str(value or "")))
    return list(dict.fromkeys(p for p in parts if p))


def _is_org(name: str) -> bool:
    return classify(name).party_kind == "org"


def is_private(kind: str, grantors: Sequence[str], grantees: Sequence[str]) -> bool:
    """Whether the document says a person was treated, owes child support or was discharged
    from the military (see the module's docstring)."""
    if kind == "DISCHARGE" and not any(map(_is_org, (*grantors, *grantees))):
        return True
    return kind in PRIVATE_TYPES and any(
        any(PRIVATE_CLAIMANT.search(n.upper()) for n in claimants) and not all(map(_is_org, others))
        for claimants, others in ((grantors, grantees), (grantees, grantors))
    )


def to_doc(book: str, r: Mapping[str, Any]) -> dict[str, Any] | None:
    """One document from a result row of `book`; None for a private one."""
    kind = _s(r.get("itNAME")).upper()
    if book == "ucc":
        kind = _YEAR.sub("", kind)
    grantors, grantees = names_of(r.get("Name1")), names_of(r.get("Name2"))
    if is_private(kind, grantors, grantees):
        return None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T", _s(r.get("iRECORDED")))
    return {"number": _s(r.get("iID")), "filed": f"{m[2]}/{m[3]}/{m[1]}" if m else "",
            "code": f"{kind or 'BLANK'} ({book.upper()})",
            "book_type": _s(r.get("bktNAME")) or None, "book": _s(r.get("bkNAME")) or None,
            "page": _s(r.get("iNUMBER")) or None, "legal": [], "grantors": grantors,
            "grantees": grantees, "amount": r.get("idVALUE_MORT") or None}  # fmt: skip


class ImsProbate(DayIndexAdapter):
    """Base class: ims_probate_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM
    access_method: ClassVar[str] = "api"
    _last: date | None = None  # the open window's last day (set by fetch)

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}ProbateApi/ServerAPI/SearchResults"

    def partitions(self) -> Iterator[dict[str, str]]:
        """WINDOW_DAYS-day windows from first_day; the last one ends index_lag_days ago or
        earlier, so a window is never loaded before all its days are due."""
        cfg = self.config
        today = self.client.now().astimezone(UTC).date()
        due = [
            p["day"]
            for p in day_partitions(self.source_id, cfg.first_day, today, cfg.index_lag_days)
        ]
        for i in range(0, len(due) - WINDOW_DAYS + 1, WINDOW_DAYS):
            yield {"day": due[i], "to": due[i + WINDOW_DAYS - 1]}

    def _page(self, book: str, first: date, last: date, page: int) -> tuple[int, list[Any]]:
        when = f"startDate={first:%m/%d/%Y}:endDate={last:%m/%d/%Y}:searchType={book}"
        url = self.search_url
        text = self.page(url, self.client.get(url, {
            "query": when, "page": str(page), "itemsPerPage": str(PAGE_SIZE)}))  # fmt: skip
        try:
            answer = json.loads(text)
        except ValueError:
            answer = None
        data = answer.get("Data") if isinstance(answer, dict) and answer.get("Result") else None
        if (not isinstance(data, dict) or not isinstance(data.get("totalItems"), int)
                or not isinstance(data.get("results"), list)):  # fmt: skip
            raise SearchRefused(f"{self.source_id}: the answer to {when} is not a result")
        return data["totalItems"], data["results"]

    def search_range(self, first: date, last: date, all_pages: bool = True) -> DaySearch:
        """Every book's documents recorded first..last."""
        total, read, requests = 0, 0, 0
        docs: list[dict[str, Any]] = []
        for book in BOOKS:
            rows: dict[str, Mapping[str, Any]] = {}
            for page in count():
                found, part = self._page(book, first, last, page)
                requests += 1
                read += len(part)
                rows.update((_s(r.get("iID")), r) for r in part)
                if not all_pages or len(part) < PAGE_SIZE or len(rows) >= found:
                    break
            total += found
            docs.extend(d for r in rows.values() if (d := to_doc(book, r)) is not None)
        return DaySearch(total=total, unit="documents", read=read, cap=None,
                         pages=requests, docs=docs)  # fmt: skip

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        return self.search_range(day, self._last or day, all_pages)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day, and to (the window's last day; without it, the one day); limit as in
        the base class."""
        to = request.params.get("to")
        self._last = date.fromisoformat(to) if to else None
        try:
            return with_last_day(super().fetch(request), self._last or date.fromisoformat(
                request.params["day"]))  # fmt: skip
        finally:
            self._last = None


def ims_probate_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: ims_probate."""
    return _platform_adapters(PLATFORM, ImsProbate, "ImsProbate_")
