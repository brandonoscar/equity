"""eDocTec's older ASP.NET WebForms county clerk site (Texas): one generic adapter, one config
per county (config/recorders/*.yaml with platform: edoctec_webforms).

This is a different app from eDocTec "PublicRecords" (edoctec_records.py): a Visual Studio
.NET 7.1 WebForms site at <host>/<County>/ (Fayette: mclennan.edoctec.com/Fayette/), with a
home page that carries the county clerk's disclaimer (accuracy and liability only), a "Land
Records" search, no login to search (the login and cart are for buying images), no CAPTCHA,
and robots.txt 404. One partition is one recording day:

    GET  HomePage.aspx?ID=<County>+County     sets the session's county (the search page
                                              answers nothing without it)
    GET  SearchPartyNames.aspx                the search form (__VIEWSTATE and friends)
    POST SearchPartyNames.aspx                txtFiledFrom = txtFiledTo = the day (MM/DD/YYYY),
                                              no name, type ALL: the first 30 documents
    POST SearchPartyNames.aspx                __EVENTTARGET = the pager link of the next page
                                              (dgrdLandRecords$_ctlN$_ctl1), with the answer's
                                              own hidden fields: the next 30

A row is one document: its grantors and grantees (each side's names joined by ";"), the
instrument number (25-03487), the filing date, the type name (WARRANTY DEED, ABSTRACT
JUDGMENT...), volume, page and the legal description. The site prints no count, so the
adapter checks the paging itself: every page but the last holds exactly 30 rows, no number
repeats, and a page past the last numbered link ("...") is followed too. Every row must be
dated inside the searched window (a site that ignored the dates would answer otherwise). A
volume or page of 0 (Kerr's releases) cites nothing and is stored empty. The type names are
the county clerk's, mapped by name in the config. No amount or parcel id.

Frozen counties (Kerr and Houston on 24.173.220.152, plain HTTP): their databases stopped
updating (home page "database was updated on 2/13/2023" and "5/14/2020") and their To date is
exclusive, so a search with From = To answers an empty grid. Four optional config keys
cover them:

    last_day: 2023-02-13     the index's last recording day: the plan stops there and
                             index_lag_days no longer applies (refresh.yaml: fixed)
    window: month            one partition per calendar month (params month=YYYY-MM), clipped
                             to first_day and last_day: a search is 3 requests plus one per
                             further 30-row page, so Kerr is 75 parts of about 40 requests
                             instead of 2,256 days of 3 to 4
    filed_to: exclusive      the search posts the day after the window's last day as To
    search_days: 7           a part is searched in chunks of this many days (Kerr records
                             about 210 documents a week)

One answer holds at most 500 documents (ANSWER_CAP): a chunk that answers 500 is searched
again as two halves, down to one day, and a day still at the cap is stored with a
search_capped data_issue. A month part is resumable like any lake part: an interrupted build
starts again at the first month without a _parts marker.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from typing import Any, ClassVar
from urllib.parse import quote_plus

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import day_partitions, optional_day, platform_configs
from equity.adapters.rows import canonical_json

PLATFORM = "edoctec_webforms"
PAGE_SIZE = 30
# One answer holds at most 500 documents (17 pages; Kerr: June 1-30, 2022 and December
# 11-31, 2016 both stopped at exactly 500, the last page 20 rows, inside the window).
ANSWER_CAP = 500
# A guard on the paging loop: more pages than one answer can hold.
MAX_PAGES = 40
WINDOWS = ("day", "month")


@dataclass(frozen=True)
class Mode:
    """How a county's index is partitioned and searched (the optional config keys)."""

    window: str = "day"
    last_day: date | None = None
    to_exclusive: bool = False
    search_days: int | None = None


def load_mode(d: Mapping[str, Any]) -> Mode:
    where = f"config/recorders/{d['source_id']}.yaml"
    window = str(d.get("window") or "day")
    if window not in WINDOWS:
        raise ValueError(f"{where}: window must be one of {WINDOWS}, not {window!r}")
    filed_to = str(d.get("filed_to") or "inclusive")
    if filed_to not in ("inclusive", "exclusive"):
        raise ValueError(f"{where}: filed_to must be inclusive or exclusive, not {filed_to!r}")
    last = optional_day(d.get("last_day"))
    first = optional_day(d.get("first_day"))
    if last is not None and first is not None and last < first:
        raise ValueError(f"{where}: last_day {last} is before first_day {first}")
    days = d.get("search_days")
    if days is not None and (isinstance(days, bool) or not isinstance(days, int) or days < 1):
        raise ValueError(f"{where}: search_days must be a whole number of days >= 1")
    return Mode(window, last, filed_to == "exclusive", days)


def month_partitions(first_day: date, end: date, frozen: bool) -> Iterator[dict[str, str]]:
    """One partition per calendar month from first_day's through end's. A month that ends
    after `end` is planned only when the index is frozen (end is its last day); otherwise it
    is not complete yet."""
    month = first_day.replace(day=1)
    while month <= end:
        nxt = (month + timedelta(days=32)).replace(day=1)
        if nxt - timedelta(days=1) > end and not frozen:
            return
        yield {"month": month.strftime("%Y-%m")}
        month = nxt


_HIDDEN = re.compile(r"<input[^>]*type=\"hidden\"[^>]*>", re.I)
_NAME = re.compile(r'name="([^"]+)"')
_VALUE = re.compile(r'value="([^"]*)"')
_GRID = re.compile(r'<table[^>]*id="dgrdLandRecords".*?</table>', re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_PAGER_LINK = re.compile(
    r"__doPostBack\(&#39;(dgrdLandRecords\$_ctl\d+\$_ctl\d+)&#39;,&#39;&#39;\)\">(?:<[^>]+>)*"
    r"\s*([^<]+?)\s*<"
)
_PAGER_CURRENT = re.compile(r"<span>\s*(\d+)\s*</span>")
_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")

# The form's own fields a search posts (the match-mode selects keep their first option).
_FORM = {
    "cboYearFrom": "0000", "cboYearTo": "0000", "dropType": "0",
    "txt2DLastName": "", "txt2ILastName": "", "txt2DFirstName": "", "txt2IFirstName": "",
    "txt2DMiddleName": "", "txt2IMiddleName": "", "txtGrantorFullName": "",
    "txtGranteeFullName": "", "txtInstrumentNumberFrom": "", "txtLegDesc": "", "txtVolume": "",
    "txtPage": "",
    **{f"cbo2{s}{p}Name": "A" for s in "DI" for p in ("Last", "First", "Middle")},
    "cboGrantorFull": "A", "cboGranteeFull": "A",
}  # fmt: skip


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def hidden_fields(page: str) -> dict[str, str]:
    """The page's hidden inputs (__VIEWSTATE, __VIEWSTATEGENERATOR, __EVENTVALIDATION...)."""
    out = {}
    for tag in _HIDDEN.findall(page):
        n, v = _NAME.search(tag), _VALUE.search(tag)
        if n is not None:
            out[n.group(1)] = html.unescape(v.group(1)) if v else ""
    return out


def _cite(cell: str) -> str | None:
    """A volume or page; 0 (Kerr prints it on releases) cites nothing."""
    t = _text(cell)
    return None if t in ("", "0") else t


def _names(cell: str) -> list[str]:
    seen: list[str] = []
    for n in _text(cell).split(";"):
        n = n.strip()
        if n and n not in seen:
            seen.append(n)
    return seen


def parse_rows(page: str) -> list[dict[str, Any]] | None:
    """The grid's documents; None when the page holds no results grid."""
    grid = _GRID.search(page)
    if grid is None:
        return None
    docs = []
    for body in _ROW.findall(grid.group(0)):
        cells = _CELL.findall(body)
        if len(cells) < 9 or not _DATE.fullmatch(_text(cells[4])):
            continue
        legal = _text(cells[8])
        docs.append({
            "number": _text(cells[3]),
            "filed": _text(cells[4]),
            "code": _text(cells[5]).upper(),
            "book": _cite(cells[6]),
            "page": _cite(cells[7]),
            "legal": [legal] if legal else [],
            "grantors": _names(cells[1]),
            "grantees": _names(cells[2]),
        })  # fmt: skip
    return docs


def next_page(page: str) -> str | None:
    """The postback target of the page after the current one: its numbered link, or the
    trailing "..." link when the current page is the last numbered one; None on the last."""
    grid = _GRID.search(page)
    if grid is None:
        return None
    rows = _ROW.findall(grid.group(0))
    pager = rows[-1] if rows else ""
    cur = _PAGER_CURRENT.search(pager)
    if cur is None:
        return None
    want = str(int(cur.group(1)) + 1)
    links = _PAGER_LINK.findall(pager)
    for target, label in links:
        if label == want:
            return str(target)
    after = pager[cur.end() :]
    dots = [str(t) for t, label in _PAGER_LINK.findall(after) if label == "..."]
    return dots[-1] if dots else None


class EdoctecWebforms(DayIndexAdapter):
    """Base class: edoctec_webforms_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    mode: ClassVar[Mode] = Mode()

    @property
    def search_url(self) -> str:
        return self.config.base_url + "SearchPartyNames.aspx"

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg, mode = self.config, self.mode
        end = self.client.now().astimezone(UTC).date() - timedelta(days=cfg.index_lag_days)
        if mode.last_day is not None:
            end = min(end, mode.last_day)
        if mode.window == "day" or cfg.first_day is None:
            yield from day_partitions(self.source_id, cfg.first_day, end, 0)
            return
        yield from month_partitions(cfg.first_day, end, frozen=end == mode.last_day)

    def window_of(self, params: Mapping[str, str]) -> tuple[date, date]:
        """The first and last recording day a partition searches."""
        if "month" not in params:
            day = date.fromisoformat(params["day"])
            return day, day
        first = date.fromisoformat(params["month"] + "-01")
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        if self.config.first_day is not None:
            first = max(first, self.config.first_day)
        if self.mode.last_day is not None:
            last = min(last, self.mode.last_day)
        if last < first:
            raise ValueError(f"{self.source_id}: {params['month']} is outside the index")
        return first, last

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD) or month (YYYY-MM); limit (fixtures): read only the first
        page and keep at most N documents of each type."""
        if "month" not in request.params:
            return super().fetch(request)
        first, last = self.window_of(request.params)
        limit = request.params.get("limit")
        self.new_session()
        found = self.search_range(first, last, all_pages=limit is None)
        kept = [d for d in found.docs if d["code"] not in self.config.excluded]
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            capped = []
            for d in kept:
                seen[d["code"]] += 1
                if seen[d["code"]] <= int(limit):
                    capped.append(d)
            kept = capped
        body = {"day": first.isoformat(), "last": last.isoformat(), "total": found.total,
                "unit": found.unit, "read": found.read, "cap": found.cap,
                "pages": found.pages, "partial": limit is not None, "docs": kept}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{self.search_url}#from={first.isoformat()}&to={last.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        return self.search_range(day, day, all_pages)

    def search_range(self, first: date, last: date, all_pages: bool = True) -> DaySearch:
        """Every document recorded from `first` through `last` (all_pages False: the first
        page only), searched in chunks of the config's search_days. A chunk that answers
        ANSWER_CAP rows is searched again as two halves, down to one day; a day still at the
        cap is kept and reported with the cap (normalize writes search_capped)."""
        step = self.mode.search_days or (last - first).days + 1
        todo: list[tuple[date, date]] = []
        a = first
        while a <= last:
            b = min(last, a + timedelta(days=step - 1))
            todo.append((a, b))
            a = b + timedelta(days=1)
        docs: list[dict[str, Any]] = []
        pages, capped = 0, False
        while todo:
            a, b = todo.pop(0)
            got, n = self._answer(a, b, all_pages)
            pages += n
            if all_pages and len(got) >= ANSWER_CAP:
                if a < b:
                    mid = a + timedelta(days=(b - a).days // 2)
                    todo[:0] = [(a, mid), (mid + timedelta(days=1), b)]
                    continue
                capped = True
            docs.extend(got)
        return DaySearch(total=len(docs), unit="documents", read=len(docs),
                         cap=ANSWER_CAP if capped else None, pages=pages,
                         docs=docs)  # fmt: skip

    def _answer(self, first: date, last: date, all_pages: bool) -> tuple[list[dict[str, Any]], int]:
        """One search of [first, last]: its documents and the pages read."""
        base = self.config.base_url
        home = f"{base}HomePage.aspx?ID={quote_plus(self.config.county_name + ' County')}"
        self.page(home, self.client.get(home))
        url = self.search_url
        form = self.page(url, self.client.get(url))
        state = hidden_fields(form)
        if "__VIEWSTATE" not in state or 'name="txtFiledFrom"' not in form:
            raise SearchRefused(f"{self.source_id}: the land records form did not answer")
        to = last + timedelta(days=1) if self.mode.to_exclusive else last
        span = {"txtFiledFrom": first.strftime("%m/%d/%Y"), "txtFiledTo": to.strftime("%m/%d/%Y")}
        what = str(first) if first == last else f"{first}..{last}"
        fields = {**state, **_FORM, **span, "imgBtnSearch.x": "10", "imgBtnSearch.y": "10"}
        answer = self.page(url, self.client.post_form(url, fields))
        docs = parse_rows(answer)
        if docs is None:
            raise SearchRefused(f"{self.source_id}: no results grid in the answer to {what}")
        pages, seen = 1, {d["number"] for d in docs}
        while all_pages:
            target = next_page(answer)
            if target is None:
                break
            if len(docs) != pages * PAGE_SIZE:
                raise SearchRefused(
                    f"{self.source_id}: {what}: page {pages} is short "
                    f"({len(docs)} rows read), yet links a next page"
                )
            if pages >= MAX_PAGES:
                raise SearchRefused(f"{self.source_id}: {what}: more than {MAX_PAGES} pages")
            fields = {**hidden_fields(answer), **_FORM, **span, "__EVENTTARGET": target,
                      "__EVENTARGUMENT": ""}  # fmt: skip
            answer = self.page(url, self.client.post_form(url, fields))
            more = parse_rows(answer)
            pages += 1
            if not more:
                raise SearchRefused(f"{self.source_id}: results page {pages} has no rows")
            again = sorted(seen & {d["number"] for d in more})
            if again:
                raise SearchRefused(f"{self.source_id}: {what}: page {pages} repeats {again[0]}")
            seen |= {d["number"] for d in more}
            docs.extend(more)
        for d in docs:
            m, dd, y = (int(x) for x in d["filed"].split("/"))
            if not first <= date(y, m, dd) <= last:
                raise SearchRefused(f"{self.source_id}: {what}: {d['number']} is dated "
                                    f"{d['filed']}, outside the search")  # fmt: skip
        return docs, pages


def edoctec_webforms_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: edoctec_webforms. A frozen
    index (last_day) is health-checked on its last day."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg, mode = load_config(d), load_mode(d)
        attrs: dict[str, Any] = {"source_id": cfg.source_id, "config": cfg, "mode": mode}
        if mode.last_day is not None:
            attrs["health_day"] = mode.last_day
        name = "EdoctecWebforms_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (EdoctecWebforms,), attrs))
    return tuple(out)
