"""Nebraska Deeds Online (MIPS Inc.) register of deeds index: one generic adapter, one config
per county.

About 60 Nebraska registers of deeds publish their index at www.nebraskadeedsonline.us, an
ASP.NET WebForms site: no login, no CAPTCHA, robots.txt answers 404, and no terms of use beyond
a warranty disclaimer. Its footer reads "Copyright 2009 MIPS Inc. All rights reserved", which
is not a bar under the owner's 2026-12-15 ruling. Each county is a YAML file in
config/recorders/ with `platform: nebraska_deeds_online` (one source_id per county). One
partition is a fixed window of span_days filing days:

    GET  search.aspx?county=N               the name search form (sets the session cookie;
                                            N is the site's county number, not the FIPS code)
    POST search.aspx?county=N               __EVENTTARGET=btnAdvanced1: the advanced form, a
                                            filing-date range and four document categories
    POST search.aspx?county=N               the date range, rdoType=rdoDocumentType, every
                                            category box, no name, btnSubmit1: a redirect to
                                            results.aspx?<token>, 20 rows and "N Records Found"
    POST results.aspx?<token>               __EVENTTARGET=gvResults, __EVENTARGUMENT=Page$N:
                                            the next 20 rows. Pages are read in order, each
                                            posted from the page before it: the server only
                                            accepts the pager links it rendered.

A result row gives the instrument number, the filing date, the legal description lines, the
grantors, the grantees and the county's type code. The county's codes and their names are the
instrument-type drop-down of the same form (rdoType=rdoInstrumentType), which
equity.adapters.nebraska_deeds_scaffold reads to write a config.

A county's index may start later than the window asked for. Its search page then says "Click above
for records older than 07/10/2021" (scanned index books, not read here) and its year drop-down
starts at that year; posting a year it does not offer is answered HTTP 500 (Chase and Furnas,
seen 2026-12-28). A window in those years is not asked: it is stored with no rows and a
period_not_online data_issue that quotes the date. A missing year the page does not explain is
an error.

A page carrying a CAPTCHA or a bot challenge raises ChallengeError: the adapter never tries to
pass one. The fetched body is the parsed rows as JSON; rows of excluded codes (vital, family
and military records) are dropped before anything is stored. Instruments are
<source_id>:<instrument number>. A code not in the config loads as OTHER with the code kept
(an unknown_doc_code data_issue). Party roles come from the code's grantors and grantees,
except that a code with creditor_side makes the side naming the government (the United
States, the State of Nebraska) the creditor when exactly one side does, and the only side
named the debtor when neither does (a tax lien notice often names only the taxpayer). The
index has no amount and no parcel id; legal descriptions are kept as text. A release's
detail page sometimes cites what it releases in free-text remarks ("RECON #20243091"); it is
not read.
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import (
    OTHER,
    ChallengeError,
    CodeSpec,
    challenge_marker,
    code_specs,
    digits,
    optional_day,
    party_rows,
    platform_configs,
    source_row,
    us_date,
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "nebraska_deeds_online"
BASE_URL = "https://www.nebraskadeedsonline.us/"
ROWS_PER_PAGE = 20
CATEGORIES = ("chkDeed", "chkMortgage", "chkMiscellaneous", "chkTaxLien")
# A window longer than this is refused (one search: about 25 pages a month in Hall County).
MAX_SPAN_DAYS = 31
# Fixed sample used by health(): a working week.
HEALTH_SPAN = (date(2026, 11, 30), date(2026, 12, 4))
# The legal text a fixture's legal lines become (they can locate a home).
TEST_LEGAL = "LOT 1 TEST SUBDIVISION"

# Names that mark the creditor side of a tax or labor lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|INTERNAL REVENUE|\bIRS\b|DEPARTMENT OF THE TREASURY"
    ),
    "nebraska_state": re.compile(
        r"\bSTATE OF NEBRASKA\b|\bNEBRASKA,? STATE OF\b|NEBRASKA DEP(?:ARTMEN)?T\b"
        r"|DEP(?:ARTMEN)?T OF REVENUE|DEP(?:ARTMEN)?T OF LABOR"
    ),
}

_HIDDEN = re.compile(r'<input type="hidden" name="(__\w+)" id="__\w+" value="([^"]*)"')
_ACTION = re.compile(r'<form name="form1" method="post" action="\./([^"]+)"')
_TOTAL = re.compile(r"(\d+)\s+Records Found")
_ROW = re.compile(
    r'<td nowrap="nowrap">(.*?)</td><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td>'
    r'<td nowrap="nowrap">(.*?)</td>',
    re.S,
)
_NUMBER = re.compile(r"<a href=document\.aspx\?[^>]*>([^<]*)</a>\s*<br\s*/?>\s*([0-9/]+)")
_OLDER = re.compile(r"records older than\s+(\d\d/\d\d/\d{4})")
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SELECT = r'<select name="{name}"[^>]*>(.*?)</select>'
_OPTION = re.compile(r'<option(?: selected="selected")? value="([^"]*)">([^<]*)</option>')


class SearchRefused(RuntimeError):
    """The site answered a search with something other than a results page."""


@dataclass(frozen=True)
class Online:
    """What a county's advanced form says its index holds."""

    first_year: int | None  # the first year the date drop-down offers
    starts_on: date | None  # "records older than" this day are not in the index
    read_at: datetime


@dataclass(frozen=True)
class NebraskaConfig:
    source_id: str
    name: str
    county_name: str
    county_fips: str
    county_id: int
    first_day: date | None
    index_lag_days: int
    span_days: int
    min_interval_s: float
    skip_names: frozenset[str]
    codes: Mapping[str, CodeSpec]
    creditor_sides: Mapping[str, str]
    excluded: Mapping[str, str]
    terms: Mapping[str, Any]

    @property
    def search_url(self) -> str:
        return f"{BASE_URL}search.aspx?county={self.county_id}"


def load_config(d: Mapping[str, Any]) -> NebraskaConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    raw_codes = d.get("codes") or {}
    codes = code_specs(raw_codes, "grantors", "grantees", where)
    if any(spec.name is None for spec in codes.values()):
        raise ValueError(f"{where}: every code needs its name from the county's type list")
    sides = {str(c): str(v["creditor_side"]) for c, v in raw_codes.items()
             if v.get("creditor_side") is not None}  # fmt: skip
    unknown = sorted(set(sides.values()) - set(CREDITOR_NAMES))
    if unknown:
        raise ValueError(f"{where}: creditor_side not one of {sorted(CREDITOR_NAMES)}: {unknown}")
    excluded = {str(k): str(v) for k, v in (d.get("exclude_codes") or {}).items()}
    both = sorted(set(excluded) & set(codes))
    if both:
        raise ValueError(f"{where}: codes both mapped and excluded: {both}")
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    span = int(d["span_days"])
    if not 1 <= span <= MAX_SPAN_DAYS:
        raise ValueError(f"{where}: span_days must be 1 to {MAX_SPAN_DAYS}")
    county_id = int(d["county_id"])
    if not 1 <= county_id <= 93:
        raise ValueError(f"{where}: county_id is the site's county number, 1 to 93")
    fips = str(d["county_fips"])
    if not re.fullmatch(r"31\d{3}", fips):
        raise ValueError(f"{where}: county_fips must be a Nebraska county (31xxx)")
    return NebraskaConfig(
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        county_name=str(d["county_name"]),
        county_fips=fips,
        county_id=county_id,
        first_day=optional_day(d.get("first_day")),
        index_lag_days=int(d["index_lag_days"]),
        span_days=span,
        min_interval_s=interval,
        skip_names=frozenset(str(s).upper() for s in d.get("skip_names") or ()),
        codes=codes,
        creditor_sides=sides,
        excluded=excluded,
        terms=d["terms"],
    )


def span_partitions(
    source_id: str, first_day: date | None, today: date, lag_days: int, span_days: int
) -> Iterator[dict[str, str]]:
    """Fixed windows of span_days days from first_day; only windows that end at least
    lag_days before today, so a window's bounds never change between runs."""
    if first_day is None:
        raise RuntimeError(
            f"{source_id}: first_day is not set in config/recorders/{source_id}.yaml (owner "
            "decision: how far back to load); build chosen days with params day=YYYY-MM-DD"
        )
    last = today - timedelta(days=lag_days)
    start = first_day
    while start + timedelta(days=span_days - 1) <= last:
        end = start + timedelta(days=span_days - 1)
        yield {"from": start.isoformat(), "to": end.isoformat()}
        start = end + timedelta(days=1)


# --- parsing -----------------------------------------------------------------------------


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _lines(cell: str) -> list[str]:
    return [t for t in (_text(part) for part in _BR.split(cell)) if t]


def hidden_fields(page: str) -> dict[str, str]:
    """The ASP.NET state fields (__VIEWSTATE, __EVENTVALIDATION, ...) of a page's form."""
    return {name: html.unescape(value) for name, value in _HIDDEN.findall(page)}


def form_action(page: str) -> str | None:
    m = _ACTION.search(page)
    return None if m is None else BASE_URL + html.unescape(m.group(1))


def select_options(page: str, name: str) -> list[tuple[str, str]]:
    """(value, label) of a drop-down's options, the blank first option left out."""
    m = re.search(_SELECT.format(name=re.escape(name)), page, re.S)
    if m is None:
        return []
    return [(html.unescape(v), _text(label)) for v, label in _OPTION.findall(m.group(1)) if v]


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    return None if m is None else int(m.group(1))


def parse_rows(page: str) -> list[dict[str, Any]]:
    """Result rows: number, filed (MM/DD/YYYY), code, legal lines, grantors, grantees."""
    table = page.split('id="gvResults"', 1)
    if len(table) < 2:
        return []
    rows = []
    for first, legal, grantors, grantees, code in _ROW.findall(table[1]):
        m = _NUMBER.search(first)
        rows.append({
            "number": "" if m is None else _text(m.group(1)),
            "filed": "" if m is None else m.group(2),
            "code": _text(code),
            "legal": _lines(legal),
            "grantors": _lines(grantors),
            "grantees": _lines(grantees),
        })  # fmt: skip
    return rows


def side_roles(
    side: str | None, spec: CodeSpec, grantors: Sequence[str], grantees: Sequence[str]
) -> tuple[str, str]:
    """The (grantor, grantee) roles of a row: the code's, or with creditor_side the side
    naming the government is the creditor when exactly one side does. A tax lien notice often
    names only the taxpayer (the government is the code itself): when no side names the
    government and only one side names anyone, that side is the debtor."""
    if side is not None:
        pat = CREDITOR_NAMES[side]
        g = any(pat.search(n.upper()) for n in grantors)
        e = any(pat.search(n.upper()) for n in grantees)
        if g != e:
            return ("creditor", "debtor") if g else ("debtor", "creditor")
        if not g and bool(grantors) != bool(grantees):
            return ("debtor", "other") if grantors else ("other", "debtor")
    return spec.first, spec.second


# --- adapter -----------------------------------------------------------------------------


class NebraskaDeedsOnline(Adapter):
    """Base class: nebraska_deeds_online_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[NebraskaConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees", "legal")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._transport: CookieTransport | None = None
        self._online: Online | None = None
        if client is None:
            self._transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=self.config.min_interval_s,
                timeout_s=120.0,
                transport=self._transport.get,
                post_transport=self._transport.post,
            )
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        cfg = self.config
        return source_row(self.source_id, cfg.county_fips, self.access_method,
                          cfg.search_url, cfg.terms)  # fmt: skip

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        today = self.client.now().astimezone(UTC).date()
        yield from span_partitions(
            self.source_id, cfg.first_day, today, cfg.index_lag_days, cfg.span_days
        )

    # --- requests -------------------------------------------------------------------------

    def _page(self, url: str, resp: Response) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    def _post(self, url: str, page: str, fields: Mapping[str, str]) -> str:
        """Post the form of `page` (its state fields) with `fields` to `url`."""
        return self._page(url, self.client.post_form(url, {**hidden_fields(page), **fields}))

    def advanced_form(self) -> str:
        """A fresh session's advanced search form."""
        if self._transport is not None:
            self._transport.jar.clear()
        url = self.config.search_url
        page = self._page(url, self.client.get(url))
        adv = self._post(url, page, {"__EVENTTARGET": "btnAdvanced1", "__EVENTARGUMENT": ""})
        if 'name="cmbMonth1"' not in adv or 'name="chkTaxLien"' not in adv:
            raise SearchRefused(f"{self.source_id}: the advanced search form has changed")
        years = [int(v) for v, _ in select_options(adv, "cmbYear1") if v.isdigit()]
        older = _OLDER.search(adv)
        self._online = Online(min(years, default=None),
                              us_date(older.group(1)) if older else None,
                              self.client.now())  # fmt: skip
        return adv

    def online(self) -> Online:
        """The period the county has online, read from its form once per build."""
        if self._online is None:
            self.advanced_form()
        assert self._online is not None
        return self._online

    def first_askable(self, first: date) -> date:
        """`first`, or 1 January of the first year the form takes when it takes no earlier one.
        Raises when the page does not say that the records before it are kept elsewhere."""
        held = self.online()
        if held.first_year is None or first.year >= held.first_year:
            return first
        start = date(held.first_year, 1, 1)
        if held.starts_on is None or held.starts_on < start:
            raise SearchRefused(f"{self.source_id}: the form offers no year before "
                                f"{held.first_year} and does not say why")  # fmt: skip
        return start

    def type_list(self) -> list[dict[str, str]]:
        """The county's instrument types as [{name: code, value: type name}]."""
        url = self.config.search_url
        page = self._post(url, self.advanced_form(), {
            "__EVENTTARGET": "rdoInstrumentType", "__EVENTARGUMENT": "",
            "rdoType": "rdoInstrumentType"})  # fmt: skip
        return [{"name": code, "value": label} for code, label in select_options(page, "cmbType1")]

    def search(
        self, first: date, last: date, all_pages: bool = True
    ) -> tuple[int, list[dict[str, Any]], int]:
        """(total, rows, pages read) of every document filed from `first` to `last`."""
        url = self.config.search_url
        fields = {"__EVENTTARGET": "", "__EVENTARGUMENT": "", "txtInstrument": "",
                  "cmbMonth1": f"{first.month:02d}", "cmbDay1": f"{first.day:02d}",
                  "cmbYear1": str(first.year), "cmbMonth2": f"{last.month:02d}",
                  "cmbDay2": f"{last.day:02d}", "cmbYear2": str(last.year),
                  "rdoType": "rdoDocumentType", **dict.fromkeys(CATEGORIES, "on"),
                  "txtGrantor": "", "txtGrantee": "", "btnSubmit1": "Submit"}  # fmt: skip
        page = self._post(url, self.advanced_form(), fields)
        total = parse_total(page)
        if total is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to "
                                f"{first}..{last}")  # fmt: skip
        rows = parse_rows(page)
        pages = 1
        want = -(-total // ROWS_PER_PAGE) if all_pages else 1
        while pages < want:
            action = form_action(page)
            if action is None:
                raise SearchRefused(f"{self.source_id}: results page {pages} has no form")
            pages += 1
            page = self._post(action, page, {"__EVENTTARGET": "gvResults",
                                             "__EVENTARGUMENT": f"Page${pages}"})  # fmt: skip
            more = parse_rows(page)
            if not more:
                raise SearchRefused(f"{self.source_id}: results page {pages} has no rows")
            rows.extend(more)
        return total, rows, pages

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from and to (YYYY-MM-DD), or day for one day; limit (fixtures): read only
        the first page and keep at most N documents of each code."""
        cfg = self.config
        p = request.params
        if "day" in p:
            first = last = date.fromisoformat(p["day"])
        else:
            first, last = date.fromisoformat(p["from"]), date.fromisoformat(p["to"])
        if last < first or (last - first).days >= MAX_SPAN_DAYS:
            raise ValueError(f"{self.source_id}: a search spans 1 to {MAX_SPAN_DAYS} days")
        limit = p.get("limit")
        held, ask_from = self.online(), self.first_askable(first)
        asked = ask_from <= last
        total: int | None = None
        rows: list[dict[str, Any]] = []
        pages = 0
        if asked:
            total, rows, pages = self.search(ask_from, last, all_pages=limit is None)
        kept = [r for r in rows if r["code"] not in cfg.excluded]
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            capped = []
            for r in kept:
                seen[r["code"]] += 1
                if seen[r["code"]] <= int(limit):
                    capped.append(r)
            kept = capped
        body: dict[str, Any] = {
            "from": first.isoformat(), "to": last.isoformat(), "total": total, "pages": pages,
            "rows_read": len(rows), "partial": limit is not None, "rows": kept}  # fmt: skip
        if held.starts_on is not None and first < held.starts_on:
            body["not_online"] = {
                "records_older_than": held.starts_on.isoformat(),
                "first_year_offered": held.first_year,
                "asked_from": ask_from.isoformat() if asked else None,
            }
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.search_url}&from={first.isoformat()}&to={last.isoformat()}",
            retrieved_at=self.client.now() if asked else held.read_at,
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay); legal lines become a test lot
        (they can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for side in ("grantors", "grantees"):
                r[side] = [n if n.strip().upper() in cls.config.skip_names
                           else pseudonym("name", n) for n in r[side]]  # fmt: skip
            r["legal"] = [TEST_LEGAL for _ in r["legal"]]
        return canonical_json(data)

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        if "not_online" in data:
            said = {k: data[k] for k in ("from", "to", "total")} | data["not_online"]
            ctx = RecordContext(fetched, county, f"online-{data['from']}-{data['to']}", "search",
                                said)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="period_not_online",
                           target_table="instrument", detail=said)  # fmt: skip
        if data["total"] is not None and not data["partial"] and data["rows_read"] < data["total"]:
            key = f"search-{data['from']}-{data['to']}"
            ctx = RecordContext(fetched, county, key, "search", {
                k: data[k] for k in ("from", "to", "total", "pages", "rows_read")})  # fmt: skip
            yield ctx.source_record()
            counts = {k: data[k] for k in ("from", "to", "total", "rows_read")}
            yield ctx.fact("data_issue", issue_code="search_rows_missing",
                           target_table="instrument", detail=counts)  # fmt: skip
        done: set[str] = set()
        for r in data["rows"]:
            if r["code"] in self.config.excluded or r["number"] in done:
                continue
            done.add(r["number"])
            yield from self._document(fetched, today, r)

    def _document(
        self, fetched: Fetched, today: date, r: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = str(r["number"]).strip()
        ctx = RecordContext(fetched, cfg.county_fips, number or "no-number",
                            "recorder_document", dict(r))  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": number, **detail})  # fmt: skip

        recorded_on = us_date(str(r["filed"]))
        code = str(r["code"])
        if not number or not code or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", code=code, filed=r["filed"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = cfg.codes.get(code)
        if spec is None:
            yield issue("unknown_doc_code", code=code)
            spec, raw = OTHER, code
        else:
            raw = str(spec.name)
        uid = f"{self.source_id}:{number}"
        legal = [str(x) for x in r["legal"]]
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=None,
            book=None,
            page=None,
            doc_type_raw=raw,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Instrument numbers (2026-04119) run in filing order, so they order a day.
            recorded_seq=digits(number),
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=" | ".join(legal) or None,
        )
        grantors, grantees = list(r["grantors"]), list(r["grantees"])
        first, second = side_roles(cfg.creditor_sides.get(code), spec, grantors, grantees)
        yield from party_rows(
            ctx,
            self.source_id,
            number,
            uid,
            (("grantor", first, grantors), ("grantee", second, grantees)),
            cfg.skip_names,
        )

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            total, rows, _ = self.search(*HEALTH_SPAN, all_pages=False)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = total > 0 and bool(rows) and all(r["number"] and r["code"] for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({total} total, {len(rows)} rows)"
        shape = ("number", "filed", "code", "legal", "grantors", "grantees")
        return HealthReport(self.source_id, ok, now, detail, shape, total)


def site_counties(client: PoliteClient) -> list[tuple[int, str]]:
    """(site county number, county name) of every county on the site's county list."""
    url = f"{BASE_URL}default.aspx"
    resp = client.get(url)
    page = resp.content.decode("utf-8", errors="replace")
    marker = challenge_marker(page)
    if marker is not None or resp.status != 200:
        raise ChallengeError(f"{url}: HTTP {resp.status}, challenge {marker}")
    return [(int(v), name) for v, name in select_options(page, "cmbCounty") if v.isdigit()
            and int(v) > 0]  # fmt: skip


def nebraska_deeds_online_adapters() -> tuple[type[NebraskaDeedsOnline], ...]:
    """One adapter class per config/recorders/*.yaml with platform: nebraska_deeds_online."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "NebraskaDeedsOnline_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (NebraskaDeedsOnline,), {"source_id": cfg.source_id,
                                                       "config": cfg}))  # fmt: skip
    return tuple(out)
