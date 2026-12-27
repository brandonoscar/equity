"""Northern Bristol County (MA) Registry of Deeds, "Recorded Land Inquiry"
(https://search.tauntondeeds.com/): one adapter, one config per load (config/recorders/*.yaml
with platform: bristol_north).

The site is an ASP.NET page: no login to search, no CAPTCHA, robots.txt 404, and a footer that
says the documents are for information only. Images and purchases need an account and are not
read. The search form requires a last name, and takes one letter or digit as the start of one,
so a document type's whole index for a span of days is 36 searches (A to Z, 0 to 9):

    GET  Searches/RecordedLand/RecordedLandInquiry.aspx    the form and its page state
    POST the same URL     the span, one document type, one starting character, both sides:
                          20 rows a page, one row per party
    POST the same URL     the grid's Page$N link, with the state of the page before it

A row gives the name, the recording date, the name's side (TOR grantor, TEE grantee), the type,
book and page, the town, the description (a street address or "SEE INSTR"), the documents linked
to it (book-page, type and the site's document id) and the year's document number. No row gives an
amount. Leading punctuation in a name is ignored by the search ("& SUZANNE..." is under S).

A page answers in about 3 seconds plus a third of a second a row, whatever the span, so a
partition is one type and one span: `years` in the type's config (default: the whole window).
The span's last day is worked out when it is fetched, so a partition keeps its name.

Documents are keyed by the site's document id, which is also what a link to another document
carries. A type's `cites` lists the linked types its ref means: a release that also links a
deed releases the lien, not the deed.

The site shows no result count. A search is refused unless every page is the page asked for and
every page but the last is full.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.day_index import (
    DOC_FIELDS,
    DayIndexAdapter,
    DaySearch,
    SearchRefused,
    load_config,
    merge_party_rows,
)
from equity.adapters.recorder_platform import platform_configs, us_date
from equity.adapters.rows import canonical_json

PLATFORM = "bristol_north"
SEARCH_PATH = "Searches/RecordedLand/RecordedLandInquiry.aspx"
PAGE_ROWS = 20
STARTS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

_P = "ctl00$cphMainContent$"
_GRID = _P + "gvSearchResults"
_INPUT = re.compile(r"<input\b[^>]*>", re.I)
_ATTR = re.compile(r'([\w$:-]+)="([^"]*)"')
_SELECT = re.compile(r'<select name="([^"]*)"[^>]*>(.*?)</select>', re.S)
_OPTION = re.compile(r'<option\b([^>]*)value="([^"]*)"')
_ROW = re.compile(r'<tr class="grid(?:Alt)?Row".*?</tr>', re.S)
_CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S)
_DESC = re.compile(r'<span id="[^"]*_lblDescription">(.*?)</span>', re.S)
_LINK = re.compile(r'_hypDetail"[^>]*DocID=(\d+)"[^>]*>(.*?)</a>', re.S)
_VIEW = re.compile(r'_lnkView"[^>]*DocID=(\d+)"')
_PAGER = re.compile(r'<tr class="gridPager">.*?</table>', re.S)
_CURRENT = re.compile(r"<span>(\d+)</span>")
_NEXT = re.compile(r"Page\$(\d+)")
_CITED = re.compile(r"^(\w+)-(\w+),\s*(.*)$")
_TAG = re.compile(r"<[^>]+>")
_NONE = "no records were found"


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def form_fields(page: str) -> dict[str, str]:
    """What the page's form would send: every text and hidden input and every list's choice
    (buttons and the grantor/grantee choice are set by the caller)."""
    out: dict[str, str] = {}
    for tag in _INPUT.findall(page):
        a = dict(_ATTR.findall(tag))
        if a.get("name") and a.get("type", "text") in ("text", "hidden"):
            out[a["name"]] = html.unescape(a.get("value", ""))
    for name, body in _SELECT.findall(page):
        options = _OPTION.findall(body)
        chosen = [v for attrs, v in options if "selected" in attrs] or [v for _, v in options]
        out[name] = html.unescape(chosen[0]) if chosen else ""
    return out


def search_fields(
    page: str, first: date, last: date, type_id: str, start: str
) -> dict[str, str]:  # fmt: skip
    out = form_fields(page)
    for box, day in (("txtStartDate", first), ("txtEndDate", last)):
        out[_P + box] = day.isoformat()
        out[f"{_P}{box}$dateInput"] = f"{day.isoformat()}-00-00-00"
        out[f"ctl00_cphMainContent_{box}_dateInput_text"] = f"{day.month}/{day.day}/{day.year}"
    out[_P + "txtLastName$vtbTextBox"] = start
    out["ctl00_cphMainContent_txtLastName_vtbTextBox_text"] = start
    out[_P + "ddlDocType$vddlDropDown"] = type_id
    out[_P + "rdoGrantorGrantee"] = "Both"
    out[_P + "btnSearch"] = "Search"
    out["__EVENTTARGET"] = out["__EVENTARGUMENT"] = ""
    return out


def page_fields(page: str, number: int) -> dict[str, str]:
    out = form_fields(page)
    out[_P + "rdoGrantorGrantee"] = "Both"
    out["__EVENTTARGET"] = _GRID
    out["__EVENTARGUMENT"] = f"Page${number}"
    return out


def parse_pager(page: str) -> tuple[int, bool]:
    """The page shown and whether a later one is linked (one page of results: no pager)."""
    m = _PAGER.search(page)
    if m is None:
        return 1, False
    shown = _CURRENT.search(m.group(0))
    if shown is None:
        raise SearchRefused("the pager does not say which page is shown")
    now = int(shown.group(1))
    return now, any(int(n) > now for n in _NEXT.findall(m.group(0)))


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One dict per result row (one party of one document)."""
    rows = []
    for tr in _ROW.findall(page):
        cells = _CELL.findall(tr)
        view = _VIEW.search(tr)
        if len(cells) != 11 or view is None:
            raise SearchRefused("a result row does not have the columns this adapter reads")
        verified, name, filed, side, code, book, folio, town = (_text(c) for c in cells[:8])
        if side not in ("TOR", "TEE"):
            raise SearchRefused(f"a result row's side is {side!r}, not TOR or TEE")
        described = _DESC.search(cells[8])
        what = "" if described is None else _text(described.group(1))
        place = "" if town in ("", "NONE") else town
        cited = []
        for doc_id, label in _LINK.findall(cells[8]):
            m = _CITED.match(_text(label))
            cited.append({"id": doc_id, "book": m.group(1) if m else None,
                          "page": m.group(2) if m else None,
                          "code": m.group(3) if m else _text(label)})  # fmt: skip
        day = us_date(filed)
        number = _text(cells[9])
        rows.append({
            "number": view.group(1),  # the site's document id, until _documents()
            "document": f"{day.year}-{number.zfill(5)}" if day and number else "",
            "filed": filed, "code": code, "book": book or None, "page": folio or None,
            "legal": [": ".join(x for x in (place, what) if x)] if place or what else [],
            "side": "grantor" if side == "TOR" else "grantee",
            "names": [name] if name else [],
            "verified": verified, "cited": cited,
        })  # fmt: skip
    return rows


class BristolNorth(DayIndexAdapter):
    """Base class: bristol_north_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM
    # Per type name: the site's type id, the years one partition covers (None: the whole
    # window) and the linked types its ref means.
    type_ids: ClassVar[Mapping[str, str]] = {}
    years: ClassVar[Mapping[str, int | None]] = {}
    cites: ClassVar[Mapping[str, frozenset[str]]] = {}

    @property
    def search_url(self) -> str:
        return self.config.base_url + SEARCH_PATH

    def _last_day(self) -> date:
        today = self.client.now().astimezone(UTC).date()
        return today - timedelta(days=self.config.index_lag_days)

    def partitions(self) -> Iterator[dict[str, str]]:
        """One per type and span, in the config's order (the types that matter most first)."""
        first = self.config.first_day
        if first is None:
            raise RuntimeError(f"{self.source_id}: first_day is not set")
        for code in self.config.codes:
            start, step = first, self.years[code]
            while start <= self._last_day():
                yield {"type": self.type_ids[code], "from": start.isoformat()}
                if step is None:
                    break
                start = date(start.year + step, 1, 1)

    def _span(self, code: str, start: date) -> date:
        step, last = self.years[code], self._last_day()
        return last if step is None else min(last, date(start.year + step - 1, 12, 31))

    def split_partition(self, params: Mapping[str, str]) -> list[dict[str, str]]:
        """A span cut into pieces of two calendar years (equity.lake replan), for a type whose
        whole span takes longer to read than a run may last."""
        code = next(c for c, i in self.type_ids.items() if i == params["type"])
        start = date.fromisoformat(params["from"])
        end = date.fromisoformat(params["to"]) if "to" in params else self._span(code, start)
        out = []
        while start <= end:
            last = min(end, date(start.year + 1, 12, 31))
            out.append({"type": params["type"], "from": str(start), "to": str(last)})
            start = last + timedelta(days=1)
        return out

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """One day of the first configured type (health only: a load reads spans)."""
        return self.search_span(next(iter(self.config.codes)), day, day, all_pages)

    def search_span(self, code: str, first: date, last: date, all_pages: bool = True) -> DaySearch:
        """Every document of one type recorded first..last (all_pages False: the first page of
        each of a few starting letters)."""
        url = self.search_url
        page = self.page(url, self.client.get(url))
        rows: list[dict[str, Any]] = []
        pages = 0
        for start in STARTS if all_pages else "BMS":
            fields = search_fields(page, first, last, self.type_ids[code], start)
            page = self.page(url, self.client.post_form(url, fields))
            want = 1
            while True:
                got = parse_rows(page)
                if not got and (want > 1 or _NONE not in page):
                    raise SearchRefused(f"{self.source_id}: {code} {start}: page {want} has "
                                        "neither rows nor the no-records message")  # fmt: skip
                shown, more = parse_pager(page)
                if shown != want or (more and len(got) != PAGE_ROWS):
                    raise SearchRefused(f"{self.source_id}: {code} {start}: asked for page {want}, "
                                        f"got page {shown} with {len(got)} rows")  # fmt: skip
                if any(r["code"] != code for r in got):
                    raise SearchRefused(f"{self.source_id}: {code} {start}: rows of another type")
                rows += got
                pages += 1
                if not more or not all_pages:
                    break
                want += 1
                page = self.page(url, self.client.post_form(url, page_fields(page, want)))
        return DaySearch(total=len(rows), unit="party rows", read=len(rows), cap=None,
                         pages=pages, docs=self._documents(rows))  # fmt: skip

    def _documents(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The rows' documents, keyed by document id, with the links their ref means."""
        extra: dict[str, dict[str, Any]] = {}
        for r in rows:
            e = extra.setdefault(r["number"], {"document": r["document"], "cited": [],
                                               "verified": r["verified"]})  # fmt: skip
            e["cited"] += [c for c in r["cited"] if c not in e["cited"]]
        docs = merge_party_rows(rows)
        for d in docs:
            e = extra[d["number"]]
            means = self.cites.get(d["code"], frozenset())
            refs = [c["id"] for c in e["cited"] if c["code"] in means]
            d.update(key=d["number"], number=e["document"], verified=e["verified"])
            d.update(cited=e["cited"], refs=refs)
        return docs

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: type (the site's type id), from (YYYY-MM-DD, the span's first day), to (its last
        day, only in a split span); limit (fixtures): a few letters' first pages, at most N
        documents."""
        type_id, first = request.params["type"], date.fromisoformat(request.params["from"])
        limit = request.params.get("limit")
        code = next((c for c, i in self.type_ids.items() if i == type_id), None)
        if code is None:
            raise ValueError(f"{self.source_id}: type {type_id} is not in the config")
        end = request.params.get("to")
        last = date.fromisoformat(end) if end else self._span(code, first)
        self.new_session()
        found = self.search_span(code, first, last, all_pages=limit is None)
        docs = found.docs if limit is None else found.docs[: int(limit)]
        body = {"day": f"{first} to {last}, {code}", "total": found.total, "unit": found.unit,
                "read": found.read, "cap": found.cap, "pages": found.pages,
                "partial": limit is not None, "docs": docs}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{self.search_url}#type={type_id}&from={first}&to={last}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def searched(self, data: Mapping[str, Any]) -> tuple[date, date]:
        """The span in the body's label ("2020-01-01 to 2024-12-31, EXECUTION OR SEIZURE")."""
        first, last = str(data["day"]).split(",", 1)[0].split(" to ")
        return date.fromisoformat(first), date.fromisoformat(last)

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """As every day index, with the site's document ids and numbers replaced too: either
        one finds the real record."""
        data = json.loads(super().scrub_fixture(content))
        ids: dict[str, str] = {}
        for n, d in enumerate(data["docs"], start=1):
            d["key"] = ids.setdefault(d["key"], str(9_000_000 + len(ids)))
            d["number"] = f"{d['number'][:4]}-{n:05d}"
            d["book"], d["page"] = "1", str(n)
            for c in d["cited"]:
                c["id"] = ids.setdefault(c["id"], str(9_000_000 + len(ids)))
                c["book"], c["page"] = "1", "0"
            means = cls.cites.get(d["code"], frozenset())
            d["refs"] = [c["id"] for c in d["cited"] if c["code"] in means]
        return canonical_json(data)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            self.new_session()
            code = next(iter(self.config.codes))
            found = self.search_span(code, date(2025, 1, 1), date(2025, 12, 31), all_pages=False)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = bool(found.docs) and all(d["number"] and d["filed"] for d in found.docs)
        detail = "ok" if ok else "a year of the first type answered nothing"
        return HealthReport(self.source_id, ok, now, detail, DOC_FIELDS, found.total)


def bristol_north_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: bristol_north."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        raw: Mapping[str, Mapping[str, Any]] = d["codes"]
        where = f"config/recorders/{cfg.source_id}.yaml"
        ids = {str(c): str(v["type_id"]) for c, v in raw.items()}
        repeated = [i for i, n in Counter(ids.values()).items() if n > 1]
        if repeated:
            raise ValueError(f"{where}: type_id used twice: {repeated}")
        cites = {str(c): frozenset(map(str, v.get("cites") or ())) for c, v in raw.items()}
        for c, spec in cfg.codes.items():
            if (spec.ref is None) != (not cites[c]):
                raise ValueError(f"{where}: {c}: ref and cites go together")
        years = {str(c): None if v.get("years") is None else int(v["years"])
                 for c, v in raw.items()}  # fmt: skip
        out.append(type("BristolNorth_" + cfg.source_id.replace(".", "_"), (BristolNorth,), {
            "source_id": cfg.source_id, "config": cfg, "type_ids": ids, "years": years,
            "cites": cites}))  # fmt: skip
    return tuple(out)
