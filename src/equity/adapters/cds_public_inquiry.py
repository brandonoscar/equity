"""Creative Data Solutions "Public Inquiry" official records index (Florida clerks): one
generic adapter, one config per county.

Gadsden County's clerk publishes its official records index at
www.gadsdenclerk.com/PublicInquiry/Search.aspx, an ASP.NET WebForms site ("Copyright 2024
Creative Data Solutions"): no login, no CAPTCHA, robots.txt answers 404, and a disclaimer that
is informational and liability only (it bans no automated access). Each county is a YAML file
in config/recorders/ with `platform: cds_public_inquiry` (one source_id per county). One
partition is a fixed window of span_days recording days:

    GET  Search.aspx?Type=Name              the name tab (sets the ASP.NET session cookie)
    POST Search.aspx?Type=Name              __EVENTTARGET=ctl00$btnSearchDocument: the
                                            document tab (the site redirects to ?Type=Document)
    POST Search.aspx?Type=Document          no document type (every type), the start and end
                                            date, rbLimit=rbLimitAll, the disclaimer marked
                                            closed and btnSearch: every row of the window on
                                            one page, with the count in lblSearchResultsCount

A result row gives the From and To parties (the index cuts names at 30 characters), the
Official Records book and page, the page count, the instrument number, the filing date, the
instrument type's name and a legal description (lot, section or the court case number). The
county's types are the document-type drop-down of the same form; the grid shows the name, so
a config's `codes:` are keyed by that name (case and spacing ignored).

A page carrying a CAPTCHA or a bot challenge raises ChallengeError: the adapter never tries to
pass one (Cloudflare's passive beacon script, on every page, is not one). The fetched body is
the parsed rows as JSON; rows of excluded types (vital, family, guardianship, criminal and
medical records) and rows whose legal text names a family-law case
(config exclude_legal) are dropped before anything is stored. Instruments are
<source_id>:<instrument number>. A type not in the config loads as OTHER with its name kept
(an unknown_doc_code data_issue). Party roles come from the type's from and to roles, except
that a type with creditor_side names each party by itself: a name matching the side's pattern
(the United States, the State of Florida) is the creditor, every other name the debtor (a tax
lien here lists the taxpayer, sometimes with the taxing body). The index has no amount and no
parcel id; legal descriptions are kept as text.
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

PLATFORM = "cds_public_inquiry"
# A window longer than this is refused (Gadsden: about 575 rows a month, all on one page).
MAX_SPAN_DAYS = 31
# Fixed sample used by health(): a working week.
HEALTH_SPAN = (date(2026, 11, 30), date(2026, 12, 4))
# The legal text a fixture's legal descriptions become (they can locate a home).
TEST_LEGAL = "LOT 1 TEST SUBDIVISION"
P = "ctl00$ContentPlaceHolder_DefaultContent$"
DOC_TAB = "ctl00$btnSearchDocument"

# Names that mark the creditor side of a tax lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|INTERNAL REVENUE|\bIRS\b|DEPARTMENT OF THE TREASURY"
    ),
    "florida_state": re.compile(
        r"\bSTATE OF FLORIDA\b|\bFLORIDA,? STATE OF\b|FLORIDA DEP(?:ARTMEN)?T OF REVENUE"
        r"|DEP(?:ARTMEN)?T OF REVENUE|\bFL(?:ORIDA)? DOR\b"
    ),
}

_INPUT = re.compile(r"<input[^>]*>", re.I)
_SELECT = re.compile(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', re.I | re.S)
_ATTR = r'{}="([^"]*)"'
_OPTION = re.compile(r'<option(?: selected="selected")? value="([^"]*)">([^<]*)</option>')
_COUNT = re.compile(r'id="ctl00_ContentPlaceHolder_DefaultContent_lblSearchResultsCount"[^>]*>'
                    r"\s*(\d+)\s*<")  # fmt: skip
_NO_RESULTS = "Your search returned no results"
_ROW = re.compile(r'<tr class="DefaultGridRow(?:Alternate)?"[^>]*>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_PARTY_DIV = re.compile(r'<div class="SearchResultsGridItemParty"[^>]*>(.*?)</div>', re.S)
_TAG = re.compile(r"<[^>]+>")
# Cloudflare's passive bot-management beacon, on every page (a script tag, no interstitial):
# not a challenge (owner ruling 2026-12-17; landmarkweb.py treats it the same). Any real
# challenge (/cdn-cgi/challenge-platform/h/, "Just a moment", Turnstile) still raises.
_PASSIVE_BEACON = re.compile(r"/cdn-cgi/challenge-platform/scripts/jsd/main\.js[^\"']*")


class SearchRefused(RuntimeError):
    """The site answered a search with something other than a results page."""


def type_key(name: str) -> str:
    """A type name as the grid or the drop-down shows it, compared without case or spacing."""
    return " ".join(html.unescape(name).replace("\xa0", " ").upper().split())


@dataclass(frozen=True)
class PublicInquiryConfig:
    source_id: str
    name: str
    county_name: str
    county_fips: str
    base_url: str
    first_day: date | None
    index_lag_days: int
    span_days: int
    min_interval_s: float
    skip_names: frozenset[str]
    codes: Mapping[str, CodeSpec]
    creditor_sides: Mapping[str, str]
    excluded: frozenset[str]
    exclude_legal: tuple[re.Pattern[str], ...]
    terms: Mapping[str, Any]

    @property
    def search_url(self) -> str:
        return f"{self.base_url}Search.aspx"


def load_config(d: Mapping[str, Any]) -> PublicInquiryConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    raw_codes = {type_key(str(k)): v for k, v in (d.get("codes") or {}).items()}
    if len(raw_codes) != len(d.get("codes") or {}):
        raise ValueError(f"{where}: two codes are the same type name")
    codes = code_specs(raw_codes, "from", "to", where)
    sides = {c: str(v["creditor_side"]) for c, v in raw_codes.items()
             if v.get("creditor_side") is not None}  # fmt: skip
    unknown = sorted(set(sides.values()) - set(CREDITOR_NAMES))
    if unknown:
        raise ValueError(f"{where}: creditor_side not one of {sorted(CREDITOR_NAMES)}: {unknown}")
    excluded = frozenset(type_key(str(x)) for x in d.get("exclude") or ())
    both = sorted(excluded & set(codes))
    if both:
        raise ValueError(f"{where}: types both mapped and excluded: {both}")
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    span = int(d["span_days"])
    if not 1 <= span <= MAX_SPAN_DAYS:
        raise ValueError(f"{where}: span_days must be 1 to {MAX_SPAN_DAYS}")
    fips = str(d["county_fips"])
    if not re.fullmatch(r"12\d{3}", fips):
        raise ValueError(f"{where}: county_fips must be a Florida county (12xxx)")
    base = str(d["base_url"])
    if not base.startswith("https://") or not base.endswith("/"):
        raise ValueError(f"{where}: base_url must be https:// and end with /")
    return PublicInquiryConfig(
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        county_name=str(d["county_name"]),
        county_fips=fips,
        base_url=base,
        first_day=optional_day(d.get("first_day")),
        index_lag_days=int(d["index_lag_days"]),
        span_days=span,
        min_interval_s=interval,
        skip_names=frozenset(str(s).upper() for s in d.get("skip_names") or ()),
        codes=codes,
        creditor_sides=sides,
        excluded=excluded,
        exclude_legal=tuple(re.compile(str(p)) for p in d.get("exclude_legal") or ()),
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


def _attr(tag: str, name: str) -> str | None:
    m = re.search(_ATTR.format(name), tag)
    return None if m is None else html.unescape(m.group(1))


def form_fields(page: str) -> dict[str, str]:
    """What the page's form posts as it stands: hidden and text inputs, checked radios and
    boxes, and each drop-down's selected (else first) option. Buttons are left out."""
    out: dict[str, str] = {}
    for m in _INPUT.finditer(page):
        tag = m.group(0)
        name = _attr(tag, "name")
        kind = (_attr(tag, "type") or "text").lower()
        if name is None or kind in ("submit", "image", "button", "reset"):
            continue
        if kind in ("radio", "checkbox") and "checked" not in tag:
            continue
        out[name] = _attr(tag, "value") or ""
    for m in _SELECT.finditer(page):
        opts = _OPTION.findall(m.group(2))
        chosen = re.search(r'<option selected="selected" value="([^"]*)"', m.group(2))
        value = chosen.group(1) if chosen else (opts[0][0] if opts else "")
        out[html.unescape(m.group(1))] = html.unescape(value)
    return out


def type_options(page: str) -> list[tuple[str, str]]:
    """(short code, type name) of every entry of the document-type drop-down."""
    for m in _SELECT.finditer(page):
        if m.group(1).endswith("ddlDocType"):
            out = []
            for value, label in _OPTION.findall(m.group(2)):
                code, _, name = html.unescape(label).replace("\xa0", " ").partition(" - ")
                if value:
                    out.append((" ".join(code.split()), " ".join(name.split())))
            return out
    return []


def parse_count(page: str) -> int | None:
    m = _COUNT.search(page)
    if m is not None:
        return int(m.group(1))
    return 0 if _NO_RESULTS in page else None


def parse_rows(page: str) -> list[dict[str, Any]]:
    out = []
    for row in _ROW.findall(page):
        cells = _CELL.findall(row)
        if len(cells) < 9:
            continue
        grantors = [n for n in (_text(d) for d in _PARTY_DIV.findall(cells[0])) if n]
        grantees = [n for n in (" ".join(x.split()) for x in _text(cells[1]).split("|")) if n]
        out.append({
            "number": _text(cells[5]),
            "filed": _text(cells[6]),
            "type": _text(cells[7]),
            "book": _text(cells[2]).lstrip("#").strip(),
            "page": _text(cells[3]),
            "pages": _text(cells[4]),
            "legal": _text(cells[8]),
            "grantors": grantors,
            "grantees": grantees,
        })  # fmt: skip
    return out


def named_roles(side: str, names: Sequence[str]) -> list[tuple[str, str]]:
    """(role, name) for a type with creditor_side: the side's names are creditors, the rest
    debtors."""
    pat = CREDITOR_NAMES[side]
    return [("creditor" if pat.search(n.upper()) else "debtor", n) for n in names]


class PublicInquiry(Adapter):
    """Base class: cds_public_inquiry_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[PublicInquiryConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees", "legal")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._transport: CookieTransport | None = None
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
        marker = challenge_marker(_PASSIVE_BEACON.sub("", text))
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    def document_form(self) -> str:
        """A fresh session's document search tab."""
        if self._transport is not None:
            self._transport.jar.clear()
        name_url = f"{self.config.search_url}?Type=Name"
        page = self._page(name_url, self.client.get(name_url))
        fields = {**form_fields(page), "__EVENTTARGET": DOC_TAB, "__EVENTARGUMENT": ""}
        doc = self._page(name_url, self.client.post_form(name_url, fields))
        if f"{P}ctlSearchByDocType$txtStartDate" not in doc:
            raise SearchRefused(f"{self.source_id}: the document search form has changed")
        return doc

    def type_list(self) -> list[dict[str, str]]:
        """The county's document types as [{name: short code, value: type name}]."""
        return [{"name": c, "value": n} for c, n in type_options(self.document_form())]

    def search(self, first: date, last: date) -> tuple[int, list[dict[str, Any]]]:
        """(count, rows) of every document filed from `first` to `last`."""
        url = f"{self.config.search_url}?Type=Document"
        fields = {
            **form_fields(self.document_form()),
            "__EVENTTARGET": "",
            "__EVENTARGUMENT": "",
            f"{P}ctlSearchByDocType$ddlDocType": "",
            f"{P}ctlSearchByDocType$txtStartDate": first.strftime("%m/%d/%Y"),
            f"{P}ctlSearchByDocType$txtEndDate": last.strftime("%m/%d/%Y"),
            f"{P}rbLimit": "rbLimitAll",
            f"{P}hiddenDisclaimerClosed": "true",
            f"{P}btnSearch": "Search",
        }
        page = self._page(url, self.client.post_form(url, fields))
        count = parse_count(page)
        if count is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to "
                                f"{first}..{last}")  # fmt: skip
        return count, parse_rows(page)

    def _kept(self, row: Mapping[str, Any]) -> bool:
        cfg = self.config
        if type_key(str(row["type"])) in cfg.excluded:
            return False
        return not any(p.search(str(row["legal"]).upper()) for p in cfg.exclude_legal)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from and to (YYYY-MM-DD), or day for one day; limit (fixtures): keep at
        most N documents of each type."""
        cfg = self.config
        p = request.params
        if "day" in p:
            first = last = date.fromisoformat(p["day"])
        else:
            first, last = date.fromisoformat(p["from"]), date.fromisoformat(p["to"])
        if last < first or (last - first).days >= MAX_SPAN_DAYS:
            raise ValueError(f"{self.source_id}: a search spans 1 to {MAX_SPAN_DAYS} days")
        limit = p.get("limit")
        count, rows = self.search(first, last)
        kept = [r for r in rows if self._kept(r)]
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            capped = []
            for r in kept:
                seen[type_key(r["type"])] += 1
                if seen[type_key(r["type"])] <= int(limit):
                    capped.append(r)
            kept = capped
        body = {"from": first.isoformat(), "to": last.isoformat(), "total": count,
                "rows_read": len(rows), "partial": limit is not None,
                "rows": kept}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.search_url}?Type=Document&from={first.isoformat()}"
            f"&to={last.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay); legal descriptions become a
        test lot (they can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for side in ("grantors", "grantees"):
                r[side] = [n if n.strip().upper() in cls.config.skip_names
                           else pseudonym("name", n) for n in r[side]]  # fmt: skip
            r["legal"] = TEST_LEGAL if r["legal"] else ""
        return canonical_json(data)

    @classmethod
    def fixture_placeholders(cls) -> frozenset[str]:
        """Values scrub_fixture writes that name nobody: the test legal description
        (tests/test_fixture_privacy.py allows exactly these)."""
        return frozenset({TEST_LEGAL})

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        if not data["partial"] and data["rows_read"] != data["total"]:
            key = f"search-{data['from']}-{data['to']}"
            counts = {k: data[k] for k in ("from", "to", "total", "rows_read")}
            ctx = RecordContext(fetched, county, key, "search", counts)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_rows_missing",
                           target_table="instrument", detail=counts)  # fmt: skip
        done: set[str] = set()
        for r in data["rows"]:
            if not self._kept(r) or r["number"] in done:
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
        name = str(r["type"]).strip()
        if not number or not name or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", type=name, filed=r["filed"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        key = type_key(name)
        spec = cfg.codes.get(key)
        if spec is None:
            yield issue("unknown_doc_code", code=name)
            spec = OTHER
        uid = f"{self.source_id}:{number}"
        book, page = str(r["book"]).strip(), str(r["page"]).strip()
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type="OR" if book and page else None,
            book=book if book and page else None,
            page=page if book and page else None,
            doc_type_raw=name,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Instrument numbers (260007573: year, then a counter) run in filing order.
            recorded_seq=digits(number),
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=str(r["legal"]) or None,
        )
        grantors, grantees = list(r["grantors"]), list(r["grantees"])
        side = cfg.creditor_sides.get(key)
        sides: tuple[tuple[str, str, list[str]], ...]
        if side is None:
            sides = (("grantor", spec.first, grantors), ("grantee", spec.second, grantees))
        else:
            by_role: dict[str, list[str]] = defaultdict(list)
            for role, n in named_roles(side, grantors + grantees):
                by_role[role].append(n)
            sides = tuple((role, role, names) for role, names in sorted(by_role.items()))
        yield from party_rows(ctx, self.source_id, number, uid, sides, cfg.skip_names)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            count, rows = self.search(*HEALTH_SPAN)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = count > 0 and len(rows) == count and all(r["number"] and r["type"] for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({count} total, {len(rows)} rows)"
        shape = ("number", "filed", "type", "book", "page", "legal", "grantors", "grantees")
        return HealthReport(self.source_id, ok, now, detail, shape, count)


def cds_public_inquiry_adapters() -> tuple[type[PublicInquiry], ...]:
    """One adapter class per config/recorders/*.yaml with platform: cds_public_inquiry."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "PublicInquiry_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (PublicInquiry,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
