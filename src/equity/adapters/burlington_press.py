"""Burlington County (NJ) Clerk's Public Records Electronic Search System (PRESS), and
Monmouth's copy of it (OPRS): one adapter, one config per county (config/recorders/*.yaml with
platform: burlington_press).

PRESS (press.burlingtoncountynj.gov/Press/clerk/ClerkHome.aspx?op=basic) is an ASP.NET page
with no CAPTCHA and robots.txt 404; a login exists but searching needs none. Its terms of use
are a security notice and a disclaimer of warranty, and its disclaimer calls the index
information-only; neither forbids automation. The name search needs a last name, and the
block-and-lot search with no block returns only part of a day, so the adapter uses the
"By Document Type" search: municipality COUNTY WIDE, one document type, a date range.

    GET   ClerkHome.aspx?op=basic                the form: its hidden ASP.NET fields and the
                                                 211 document types (code and name).
    POST  the form, once per type                every row of that type in the range, 100 a
                                                 page, at most 2000 rows ("Total Records").
                                                 A search posted from a results page answers
                                                 HTTP 500, so every type is posted with the
                                                 form page's own fields (seen 2026-12-18).
    POST  the results page, __EVENTTARGET = the  the next page of rows (links 1..10, then
          pager link                             "..." for the next ten).

A row is one direct party (grantor) and one indirect party (grantee) of one instrument: type
name, the two parties, instrument number, recorded date, town, block, lot, qualifier, book
(OR-13769) and page. Rows with the same instrument number are one document; its town, block
and lot lines are its legal lines.

A partition is one calendar month (the first one starts at first_day): a type that holds
nothing that month costs one POST, so a month is one GET and about 211 POSTs, plus pages
(June 2025: see docs/sources/vendor-platforms.md). A type that reaches the 2000-row cap in a
range is searched again in two halves, down to one day; a day that still reaches it marks the
partition search_capped. The site shows no count of its own: total is the rows read.

Monmouth (oprs.co.monmouth.nj.us/oprs/clerk/) has 82 types, heads the two party columns by type
(MORTGAGOR and MORTGAGEE), shows no qualifier, and allows at most 90 days a search. It
returns at most 1000 rows whatever "Total Records" asks for, and says nothing when it cuts an
answer (measured 2026-12-23: mortgages of 2026-10-01..31 stopped at 10-06). Its config sets
answer_cap, which turns on the strict reading: a range whose answer reaches the cap, or holds
an exact multiple of 500 rows, is halved; a single day like that is searched town by town; and
a day one town's answer still cuts is completed number by number: the form's "By Instrument
Number" search is asked for every number of the day that no answer has shown (one deed of
2026-11-19 fills 1000 rows by itself and hides the town's other deeds). The documents of a cut
answer are read again by number too, since the cut may have taken some of their own rows; one
whose own answer is cut as well keeps the parties and lots read and gets a document_rows_cut
data_issue. A day that still cannot be read whole stops the build.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import UTC, date, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs
from equity.adapters.rows import canonical_json

PLATFORM = "burlington_press"
# The most rows one search returns (the form's largest "Total Records" choice).
ANSWER_CAP = 2000
PAGE_SIZE = 100
# The form's row limits are multiples of this: an answer of exactly so many rows may be cut.
ROUND_ROWS = 500
COUNTY_WIDE = "COUNTY WIDE"
# _by_number: this many numbers in a row with no document end a day (measured on July 2026:
# 15% of the numbers show nothing, at most 11 together)
EMPTY_RUN = 40

_FORM = "ClerkHome.aspx?op=basic"
_P = "ctl00$ContentPlaceHolder1$"
_HIDDEN = re.compile(
    r'<input (?:type="hidden" name="([^"]+)"|name="([^"]+)" type="hidden")'
    r' id="[^"]*" value="([^"]*)"'
)
_TYPES = re.compile(r'<select[^>]*name="ctl00\$ContentPlaceHolder1\$ddlDocTypeTab2"[^>]*>(.*?)'
                    r"</select>", re.S)  # fmt: skip
_OPTION = re.compile(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)')
_GRID = re.compile(r'<table[^>]*id="ctl00_ContentPlaceHolder1_dgdDeedMort"[^>]*>(.*?)</table>',
                   re.S)  # fmt: skip
_TR = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_TD = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_PAGER_LINK = re.compile(
    r"__doPostBack\(&#39;(ctl00\$ContentPlaceHolder1\$dgdDeedMort\$ctl01\$ctl\d+)&#39;,"
    r"&#39;&#39;\)\"><font[^>]*>([^<]*)</font>"
)
_HEADER = ("Type", "Direct Party", "Indirect Party", "Instrument #", "Recorded")
# The grid's columns by heading. Columns 1 and 2 are the two parties, whatever they are called:
# "Direct Party" and "Indirect Party" at Burlington; at Monmouth the heading follows the type
# searched (GRANTOR and GRANTEE, MORTGAGOR and MORTGAGEE).
_COLUMNS = {"Type": "type", "Instrument #": "number", "Recorded": "filed", "Block": "block",
            "Town": "town", "Town Name": "town", "Lot": "lot", "Qualifier": "qual",
            "Qual": "qual", "Book": "book", "Page": "page"}  # fmt: skip


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def hidden_fields(page: str) -> dict[str, str]:
    return {a or b: html.unescape(v) for a, b, v in _HIDDEN.findall(page)}


def type_codes(page: str) -> list[tuple[str, str]]:
    """The form's document types, (code, name), the blank choice left out."""
    m = _TYPES.search(page)
    if m is None:
        return []
    return [(v.strip(), _text(n)) for v, n in _OPTION.findall(m.group(1)) if v.strip()]


def parse_grid(page: str) -> tuple[str, list[dict[str, Any]]] | None:
    """(pager row, rows) of a results page; ('', []) when the search found nothing (the form
    comes back with no grid); None when the grid's header is not the one read here."""
    m = _GRID.search(page)
    if m is None:
        return "", []
    trs = _TR.findall(m.group(1))
    head = [_text(c) for c in _TD.findall(trs[1])] if len(trs) > 1 else []
    at = {_COLUMNS[h]: i for i, h in enumerate(head) if h in _COLUMNS}
    if (head[:1], head[3:5]) != ([_HEADER[0]], list(_HEADER[3:])) or not {
        "town",
        "block",
        "lot",
        "book",
        "page",
    } <= set(at):
        return None
    # The parties the other way round would be read backwards.
    if [h.lower() for h in head[1:3]] == ["indirect party", "direct party"]:
        return None
    rows = []
    for tr in trs[2:]:
        cells = [_text(c) for c in _TD.findall(tr)]
        if len(cells) <= max(at.values()) or not cells[3]:
            continue
        filed = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", cells[4])
        town, block, lot = (cells[at[k]] for k in ("town", "block", "lot"))
        qual = cells[at["qual"]] if "qual" in at else ""
        legal = " ".join(x for x in (town, f"BLOCK {block}" if block else "",
                                     f"LOT {lot}" if lot else "",
                                     f"QUAL {qual}" if qual else "") if x)  # fmt: skip
        volume = cells[at["book"]]
        book = re.fullmatch(r"([A-Z]+)-(\d+)", volume)
        rows.append({
            "name": cells[0].upper(),
            "grantor": cells[1],
            "grantee": cells[2],
            "number": cells[3],
            "filed": (f"{int(filed.group(1)):02d}/{int(filed.group(2)):02d}/{filed.group(3)}"
                      if filed else None),
            "legal": legal,
            "book_type": book.group(1) if book else None,
            "book": book.group(2) if book else (volume or None),
            "page": cells[at["page"]] or None,
        })  # fmt: skip
    return trs[0], rows


def municipalities(form: str) -> list[str]:
    """The towns of the form's municipality list, without its prompt and the county-wide entry."""
    box = re.search(r'(?s)<select[^>]*name="[^"]*ddlMunTab2".*?</select>', form)
    names = re.findall(r'<option[^>]*value="([^"]*)"', box.group()) if box else []
    towns = [html.unescape(n) for n in names]
    return [t for t in towns if t and t != COUNTY_WIDE and not t.startswith("Please Select")]


def next_page(pager: str, current: int) -> str | None:
    """The postback target of the page after `current`: the first link after the current
    page's marker, if it is that page's number or the "..." that opens the next ten (a "..."
    before the marker leads back)."""
    marker = re.search(rf"<span>{current}</span>", pager)
    if marker is None:
        return None
    for target, label in _PAGER_LINK.findall(pager[marker.end() :]):
        if label.strip() in (str(current + 1), "..."):
            return str(target)
        return None
    return None


def merge_rows(rows: list[dict[str, Any]], code: str) -> list[dict[str, Any]]:
    """Documents from the pair rows of one type: grantors are the direct parties, grantees the
    indirect ones, legal lines the town, block and lot of each row."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.get(r["number"])
        if doc is None:
            doc = {"number": r["number"], "filed": r["filed"], "code": code,
                   "book_type": r["book_type"], "book": r["book"], "page": r["page"],
                   "legal": [], "grantors": [], "grantees": []}  # fmt: skip
            docs[r["number"]] = doc
        for side, value in (("grantors", r["grantor"]), ("grantees", r["grantee"]),
                            ("legal", r["legal"])):  # fmt: skip
            if value and value not in doc[side]:
                doc[side].append(value)
        if r.get("cut"):
            doc["rows_cut"] = True
    return list(docs.values())


def month_partitions(first_day: date, last_day: date) -> Iterator[dict[str, str]]:
    """One partition per calendar month from first_day's through the last whole month that
    ends on or before last_day."""
    month = first_day.replace(day=1)
    while True:
        nxt = (month + timedelta(days=32)).replace(day=1)
        if nxt - timedelta(days=1) > last_day:
            return
        yield {"month": month.strftime("%Y-%m")}
        month = nxt


class BurlingtonPress(DayIndexAdapter):
    """Base class: burlington_press_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return self.config.base_url + _FORM

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        if cfg.first_day is None:
            raise RuntimeError(f"{self.source_id}: first_day is not set")
        today = self.client.now().astimezone(UTC).date()
        yield from month_partitions(cfg.first_day, today - timedelta(days=cfg.index_lag_days))

    def _range(self, request: FetchRequest) -> tuple[date, date]:
        if "month" in request.params:
            first = date.fromisoformat(request.params["month"] + "-01")
            last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            if self.config.first_day is not None:
                first = max(first, self.config.first_day)
            return first, last
        day = date.fromisoformat(request.params["day"])
        return day, day

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: month (YYYY-MM) or day (YYYY-MM-DD); limit (fixtures): read only the first
        page of each type and keep at most N documents of each type."""
        first, last = self._range(request)
        limit = request.params.get("limit")
        self.new_session()
        found = self.search_range(first, last, all_pages=limit is None)
        kept = [d for d in found.docs if d["code"] not in self.config.excluded]
        if limit is not None:
            seen: dict[str, int] = {}
            capped = []
            for d in kept:
                seen[d["code"]] = seen.get(d["code"], 0) + 1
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

    def _type_rows(
        self, form: str, code: str, first: date, last: date, all_pages: bool,
        town: str = COUNTY_WIDE, stop_at_page: int | None = None,
    ) -> tuple[list[dict[str, Any]], int, bool]:  # fmt: skip
        """Every row of one type in [first, last], the requests it took, and whether reading
        stopped because the first page already links to page `stop_at_page`."""
        fields = hidden_fields(form)
        fields.update({
            _P + "ddlMunTab2": town, _P + "ddlDocTypeTab2": code,
            _P + "txtFromTab2": first.strftime("%m/%d/%Y"),
            _P + "txtToTab2": last.strftime("%m/%d/%Y"),
            _P + "ddlShowRecTab2": str(PAGE_SIZE), _P + "ddlTotalRecTab2": str(ANSWER_CAP),
            _P + "btnSearchTab2": "Search", "hidCurrTab": "2",
        })  # fmt: skip
        return self._answer(fields, f"{code} {first}..{last}", all_pages, stop_at_page)

    def _answer(
        self, fields: dict[str, str], what: str, all_pages: bool, stop_at_page: int | None = None
    ) -> tuple[list[dict[str, Any]], int, bool]:
        """Post one search and read its pages (returns as _type_rows)."""
        url = self.search_url
        page = self.page(url, self.client.post_form(url, fields))
        requests, current = 1, 1
        parsed = parse_grid(page)
        if parsed is None:
            raise SearchRefused(f"{self.source_id}: {what} is not a results page")
        pager, rows = parsed
        if stop_at_page is not None and re.search(rf">{stop_at_page}</", pager):
            return rows, requests, True
        while all_pages and rows:
            target = next_page(pager, current)
            if target is None:
                break
            fields = {**hidden_fields(page), "__EVENTTARGET": target, "__EVENTARGUMENT": ""}
            page = self.page(url, self.client.post_form(url, fields))
            requests += 1
            current += 1
            parsed = parse_grid(page)
            if parsed is None or not parsed[1]:
                raise SearchRefused(f"{self.source_id}: page {current} of {what}"
                                    " is not a results page")  # fmt: skip
            pager = parsed[0]
            rows = rows + parsed[1]
        return rows, requests, False

    def _maybe_cut(self, n: int) -> bool:
        """Whether an answer of n rows may be missing some."""
        cap = self.config.answer_cap
        if cap is None:
            return n >= ANSWER_CAP
        return n >= cap or (n > 0 and n % ROUND_ROWS == 0)

    def _by_town(
        self, form: str, code: str, day: date, county: list[dict[str, Any]], seen: set[str]
    ) -> tuple[list[dict[str, Any]], int]:
        """One type's rows of one day, town by town, for a day the county-wide search cuts
        (its rows are `county`); number by number if a town is cut too (`seen`: numbers already
        read under other types). Refused if a document the county-wide search did return is in
        no answer."""
        rows: list[dict[str, Any]] = []
        requests = 0
        doubtful: set[str] = set()  # numbers in a cut answer: their own rows may be cut off
        for town in municipalities(form):
            got, n, _ = self._type_rows(form, code, day, day, True, town=town)
            requests += n
            if self._maybe_cut(len(got)):
                doubtful |= {r["number"] for r in got}
            rows += got
        if doubtful:
            got, n = self._by_number(form, code, day, rows, seen, doubtful)
            requests += n
            rows += got
        lost = {r["number"] for r in county} - {r["number"] for r in rows}
        if lost:
            raise SearchRefused(f"{self.source_id}: {code} {day} is cut and {len(lost)} of its"
                                " documents are in no town's answer")  # fmt: skip
        return rows, requests

    def _by_number(
        self,
        form: str,
        code: str,
        day: date,
        shown: list[dict[str, Any]],
        seen: set[str],
        doubtful: set[str],
    ) -> tuple[list[dict[str, Any]], int]:
        """The rows of one type and day that no answer has shown in full: the `doubtful`
        numbers, each number between the first and last one `shown`, and the numbers before
        and after them until one of another day, or EMPTY_RUN numbers that show nothing.
        Refused if a doubtful number's own search does not show it."""
        names, known = {r["name"] for r in shown}, {r["number"] for r in shown}
        if not known or not all(n.isdigit() for n in known):
            raise SearchRefused(f"{self.source_id}: {code} {day} is cut and has no plain numbers")
        rows: list[dict[str, Any]] = []
        requests = 0

        def look(number: int) -> str | None:
            """The day the number's document was recorded; None when there is none."""
            nonlocal requests
            fields = hidden_fields(form)
            fields.update({
                _P + "txtInstrumentTab3": str(number), _P + "txtBookNumberTab3": "",
                _P + "txtPageNumberTab3": "", _P + "btnSearchTab3": "Search", "hidCurrTab": "3",
            })  # fmt: skip
            got, n, _ = self._answer(fields, f"number {number}", True)
            requests += n
            if self._maybe_cut(len(got)):  # one document longer than an answer
                got = [{**r, "cut": True} for r in got]
            rows.extend(r for r in got
                        if r["name"] in names and r["filed"] == wanted)  # fmt: skip
            return next((str(r["filed"]) for r in got if r["filed"]), None)

        wanted = day.strftime("%m/%d/%Y")
        for doubt in sorted(doubtful):
            look(int(doubt))
        lost = doubtful - {r["number"] for r in rows}
        if lost:
            raise SearchRefused(f"{self.source_id}: {code} {day} is cut and {len(lost)} of its"
                                " documents are not found by number")  # fmt: skip
        low, high = min(map(int, known)), max(map(int, known))
        for number in range(low + 1, high):
            if str(number) not in known and str(number) not in seen:
                look(number)
        for start, step in ((low, -1), (high, 1)):
            number, empty = start + step, 0
            while empty < EMPTY_RUN:
                filed = look(number)
                if filed not in (None, wanted):
                    break
                empty = 0 if filed else empty + 1
                number += step
        return rows, requests

    def search_range(self, first: date, last: date, all_pages: bool = True) -> DaySearch:
        url = self.search_url
        form = self.page(url, self.client.get(url))
        codes = [c for c, _ in type_codes(form) if c not in self.config.excluded]
        if not codes:
            raise SearchRefused(f"{self.source_id}: the form names no document types")
        requests, capped, read = 1, False, 0
        docs: list[dict[str, Any]] = []
        cap = self.config.answer_cap
        cut_days: list[tuple[str, date, list[dict[str, Any]]]] = []
        full = cap // PAGE_SIZE if cap is not None and all_pages else None
        for code in codes:
            ranges = [(first, last)]
            while ranges:
                a, b = ranges.pop(0)
                rows, n, over = self._type_rows(form, code, a, b, all_pages,
                                                stop_at_page=full if a < b else None)  # fmt: skip
                requests += n
                cut = over or (all_pages and self._maybe_cut(len(rows)))
                if cut and a < b:
                    mid = a + (b - a) // 2
                    ranges[:0] = [(a, mid), (mid + timedelta(days=1), b)]
                    continue
                if cut and cap is not None:
                    cut_days.append((code, a, rows))
                    continue
                capped = capped or cut
                read += len(rows)
                docs.extend(merge_rows(rows, code))
        # last, so that _by_number need not ask for numbers the other types have shown; of the
        # excluded types only the numbers are used (one search a type, where the site takes up
        # to minutes to look up one of their numbers)
        others: dict[date, set[str]] = {}
        for code, a, rows in cut_days:
            if a not in others:
                others[a] = set()
                for skip in (c for c, _ in type_codes(form) if c in self.config.excluded):
                    hidden, n, _ = self._type_rows(form, skip, a, a, True)
                    requests += n
                    others[a] |= {r["number"] for r in hidden}
            rows, n = self._by_town(form, code, a, rows, others[a] | {d["number"] for d in docs})
            requests += n
            read += len(rows)
            docs.extend(merge_rows(rows, code))
        return DaySearch(total=read, unit="party rows", read=read,
                         cap=ANSWER_CAP if capped else None, pages=requests,
                         docs=docs)  # fmt: skip


def burlington_press_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: burlington_press."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "BurlingtonPress_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (BurlingtonPress,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
