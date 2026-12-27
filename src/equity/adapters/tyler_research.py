"""Tyler "RE Search" (/RESearch/RESearch), a Georgia superior court clerk's public real-estate
and lien index: one adapter, one config per county (config/recorders/*.yaml with platform:
tyler_research). Not Tyler Self-Service.

Dougherty County's page "presents remote access to Real Estate Records as a service to the
public" with "no charge for this access to data or images"; an account is only for fraud alerts.
No login and no CAPTCHA. The page's own instrument-type search, as its script sends it:

    GET  RESearch/RESearch                    the session cookie (a county that shows a sign-in
                                              page first: its "Continue as Guest" address,
                                              the config's guest_path, before this)
    GET  RESearch/RESearch/SearchInstType     the form's __RequestVerificationToken
    POST RESearch/RESearch/SearchResults/LoadBKPGResults   (JSON, the token as a header)
         {"param": <the grid's paging>, "oModel": <type, book and filing dates>, "searchType": "3"}
         -> {"iTotalRecords": N, "data": [one per DOCUMENT]}

One type is required for each search (none, or a book alone, answers 500), so a partition is a
calendar quarter (day .. to) searched once per type in the config's codes, all rows in one
answer: the grid orders by filing day only, so read in pages some rows repeat and others go
missing (509 of 12,063 writs when tried). The site's types belong to four books: D (deeds), L
(liens), P (plats) and H (hospital liens); the last two are never searched.

A document gives its number (L2026008186000), book and first page, filing day, type, grantors and
grantees (joined by ^^) and one Description: legal lines (<sd>), the clerk's remarks (<d>: court,
case number and amount of a writ, an address) and the documents it cites (<cr>LIEN BK 428 PG
553). The legal lines and remarks are kept together as the index's description. The amount is
the remarks' one dollar figure. Documents cite each other by book and page, so that is the
instrument's key (L-614-492); a second document starting on the same page adds its number.
Newton County also puts the cancellation that ended a writ on the writ itself, so of a writ's
citations only those to an earlier page (the same writ recorded before) are kept; the
cancellation cites the writ from its own side.

Dropped before anything is stored: in the lien book, a document naming child support, and one
where a medical provider claims against someone who is not an organization, unless it is a writ
(a court judgment) or its remarks name a writ or a court case.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, with_last_day
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.matching.orgs import classify

PLATFORM = "tyler_research"
MAX_ROWS = 5000  # asked for in one answer; the largest type had 4,082 in all of 2025
WRIT = "FIFA"
REF_BOOKS = {"L": "LIEN", "D": "DEED"}  # a type's book -> the book of the documents it acts on

_TOKEN = re.compile(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"')
_AMOUNT = re.compile(r"\$\s*([\d,]+\.\d\d)\b")
_CITED = re.compile(r"(LIEN|DEED) BK (\w+) PG (\w+)")
MEDICAL = re.compile(
    r"\bHOSPITALS?\b|\bMEDICAL\b|\bMEDICAID\b|\bHEALTH ?CARE\b|\bCLINIC\b|\bNURSING\b"
    r"|\bAMBULANCE\b|\bPHYSICIANS?\b|\bCOMMUNITY HEALTH\b"
)
CHILD_SUPPORT = re.compile(r"\bCHILD SUPPORT\b|\bHUMAN (?:RESOURCES|SERVICES)\b")
# '2022269CC', '2025SUCV123', 'STSV-24-101': a case number in the remarks.
COURT_CASE = re.compile(r"\bFIFA\b|\b\d{2,}[A-Z]{2,5}\d*\b|\b(?:SUCV|STSV|STCV|JMS)\W?\d+")

_COLUMNS = ("IndexedInstrumentID", "Grantors", "Grantees", "Type", "BookType", "Description",
            "FiledDate", "FiledDate", "Book", "StartPage", None)  # fmt: skip


def names_of(value: Any) -> list[str]:
    """'A^^B' -> ['A', 'B'], blanks and repeats dropped."""
    parts = (" ".join(p.split()) for p in html.unescape(str(value or "")).split("^^"))
    return list(dict.fromkeys(p for p in parts if p))


def description(value: Any) -> tuple[list[str], str, list[tuple[str, str, str]]]:
    """(legal lines, remarks, cited (book kind, book, page)) of a Description."""
    text = str(value or "")

    def part(tag: str) -> str:
        m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.S)
        return html.unescape(m.group(1)) if m else ""

    legal = [" ".join(x.split()) for x in part("sd").split("^^")]
    cited = [(m[1], m[2], m[3]) for x in part("cr").split("^^")
             if (m := _CITED.fullmatch(" ".join(x.split())))]  # fmt: skip
    return [x for x in legal if x], " ".join(part("d").split()), cited


def earlier(cited: tuple[str, str], own: tuple[str, str]) -> bool:
    """Whether a cited (book, page) comes before the document's own; False if not numbers."""
    try:
        return (int(cited[0]), int(cited[1])) < (int(own[0]), int(own[1]))
    except ValueError:
        return False


def is_private(code: str, grantors: Sequence[str], grantees: Sequence[str], remarks: str) -> bool:
    """Whether a lien-book document says someone owes child support or was treated (see the
    module's docstring)."""
    kind, book = code.rsplit("-", 1)
    if book != "L":
        return False
    names = " | ".join((*grantors, *grantees)).upper()
    if CHILD_SUPPORT.search(f"{names} | {remarks.upper()}"):
        return True
    if kind == WRIT or COURT_CASE.search(remarks.upper()):
        return False
    people = any(classify(n).party_kind != "org" for n in (*grantors, *grantees))
    return people and MEDICAL.search(names) is not None


def to_doc(code: str, r: Mapping[str, Any]) -> dict[str, Any] | None:
    """One document from a result row of a `code` search; None for a private one."""
    grantors, grantees = names_of(r.get("Grantors")), names_of(r.get("Grantees"))
    legal, remarks, cited = description(r.get("Description"))
    if is_private(code, grantors, grantees, remarks):
        return None
    ms = re.search(r"-?\d+", str(r.get("FiledDate") or ""))
    filed = datetime.fromtimestamp(int(ms.group()) / 1000, UTC) if ms else None  # midnight there
    amounts = _AMOUNT.findall(remarks)
    book, page = str(r.get("Book") or "").strip(), str(r.get("StartPage") or "").strip()
    side = code[-1]
    cites = [(b, p) for kind, b, p in cited if kind == REF_BOOKS[side]]
    if code == f"{WRIT}-L":
        cites = [c for c in cites if earlier(c, (book, page))]
    return {"number": str(r.get("CaseNo") or "").strip(), "code": code,
            "filed": f"{filed:%m/%d/%Y}" if filed else "", "book_type": side,
            "book": book or None, "page": page or None,
            "key": f"{side}-{book}-{page}" if book and page else None,
            "legal": legal + ([remarks] if remarks else []),
            "grantors": grantors, "grantees": grantees,
            "amount": amounts[0] if len(amounts) == 1 else None,
            "refs": [f"{side}-{b}-{p}" for b, p in cites],
            }  # fmt: skip


def separate_pages(docs: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every document its own key: of those starting on one page, the lowest number keeps the
    page's key and the others add their number to it."""
    out, seen = [], set()
    for d in sorted(docs, key=lambda d: str(d["number"])):
        if d["key"] is not None and d["key"] in seen:
            d = {**d, "key": f"{d['key']}-{d['number']}"}
        seen.add(d["key"])
        out.append(d)
    return out


def midnight(day: date) -> str:
    """The start of a day in Georgia, with that day's own offset. Documents are filed at midnight
    there, so a summer offset (-04:00) on a winter day ends the search an hour before the last
    day's documents (every 31 December was missing until 2026-12-23). Daylight time starts and
    ends at 2 a.m. on the second Sunday of March and the first of November."""
    march, november = date(day.year, 3, 14), date(day.year, 11, 7)  # the latest they can be
    start = march - timedelta(days=(march.weekday() + 1) % 7)
    end = november - timedelta(days=(november.weekday() + 1) % 7)
    return f"{day}T00:00:00-0{4 if start < day <= end else 5}:00"


def quarters(first: date, last: date) -> Iterator[tuple[date, date]]:
    """Calendar quarters from first to last, the end ones cut to them."""
    while first <= last:
        month = (first.month - 1) // 3 * 3 + 4
        after = date(first.year + (month > 12), (month - 1) % 12 + 1, 1)
        yield first, min(after - timedelta(days=1), last)
        first = after


class TylerResearch(DayIndexAdapter):
    """Base class: tyler_research_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    health_day: ClassVar[date] = date(2025, 6, 3)
    _last: date | None = None  # the open window's last day (set by fetch)

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}RESearch/RESearch"

    def partitions(self) -> Iterator[dict[str, str]]:
        """Calendar quarters from first_day to index_lag_days ago (the last one part-way)."""
        cfg = self.config
        if cfg.first_day is None:
            raise RuntimeError(f"{self.source_id}: first_day is not set")
        last = self.client.now().astimezone(UTC).date() - timedelta(days=cfg.index_lag_days)
        for first, end in quarters(cfg.first_day, last):
            yield {"day": first.isoformat(), "to": end.isoformat()}

    def _token(self) -> str:
        if self.config.guest_path:
            url = f"{self.config.base_url}{self.config.guest_path}"
            self.page(url, self.client.get(url))
        self.page(self.search_url, self.client.get(self.search_url))
        url = f"{self.search_url}/SearchInstType"
        m = _TOKEN.search(self.page(url, self.client.get(url)))
        if m is None:
            raise SearchRefused(f"{self.source_id}: the search form has no token")
        return m.group(1)

    def _rows(self, token: str, code: str, first: date, last: date) -> tuple[int, list[Any]]:
        kind, book = code.rsplit("-", 1)
        model = {
            "Party": None, "Settings": None, "IndexedInstrument": None,
            "InstrumentSubType": {
                "InstrumentTypeCode": book, "SubTypeCode": kind, "SubTypeDesc": None,
                "IsStandard": False, "IsPublic": False, "UserTypeCode": None, "IsLegacy": None,
                "LegacyKey": None, "EFileName": None},
            "InstNo": None, "RecordedInst": None, "Property": None, "dateFilterValue": None,
            "BookTypes": None, "BookTypeString": "All",
            "fromDateFile": midnight(first), "toDateFile": midnight(last),
            "ReverseSearchName": None, "grp": 0, "searchType": 3, "selectFile": False,
            "listOfIndexInstIDs": None, "SearchID": 0, "PrintCartAddPages": None,
            "DateRangeStandard": f"{first:%m/%d/%Y}-{last:%m/%d/%Y}", "PartyType": 0,
        }  # fmt: skip
        blank = {"value": "", "regex": False}
        grid = {
            "draw": 1, "start": 0, "length": MAX_ROWS, "search": blank,
            "order": [{"column": 6, "dir": "desc"}],
            "columns": [{"data": c, "name": "", "searchable": True, "orderable": True,
                         "search": blank} for c in _COLUMNS],
        }  # fmt: skip
        url = f"{self.search_url}/SearchResults/LoadBKPGResults"
        body = json.dumps({"param": grid, "oModel": model, "searchType": "3"}).encode()
        text = self.page(url, self.client.post_bytes(url, body, {
            "Content-Type": "application/json; charset=utf-8", "__RequestVerificationToken": token,
            "X-Requested-With": "XMLHttpRequest"}))  # fmt: skip
        try:
            answer = json.loads(text)
        except ValueError:
            answer = None
        total = answer.get("iTotalRecords") if isinstance(answer, dict) else None
        rows = answer.get("data") if isinstance(answer, dict) else None
        if not isinstance(total, int) or not isinstance(rows, list):
            raise SearchRefused(f"{self.source_id}: the answer to {code} is not a result")
        return total, rows

    def search_range(self, first: date, last: date, codes: Sequence[str]) -> DaySearch:
        """Every document of these types filed first..last."""
        token = self._token()
        total, read = 0, 0
        docs: list[dict[str, Any]] = []
        for code in codes:
            found, part = self._rows(token, code, first, last)
            rows = {str(r.get("CaseNo")): r for r in part}
            total += found
            read += len(rows)
            docs.extend(d for r in rows.values() if (d := to_doc(code, r)) is not None)
        return DaySearch(total=total, unit="documents", read=read, cap=None,
                         pages=len(codes), docs=separate_pages(docs))  # fmt: skip

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """day .. the open window's last day; all_pages False (health): warranty deeds only."""
        codes = list(self.config.codes)
        if not all_pages and self._last is None:
            codes = [c for c in codes if c == "WD-D"] or codes[:1]
        return self.search_range(day, self._last or day, codes)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day, and to (the window's last day; without it, the one day); limit as in
        the base class."""
        self._last = date.fromisoformat(request.params.get("to") or request.params["day"])
        try:
            return with_last_day(super().fetch(request), self._last)
        finally:
            self._last = None


def tyler_research_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: tyler_research."""
    return _platform_adapters(PLATFORM, TylerResearch, "TylerResearch_")
