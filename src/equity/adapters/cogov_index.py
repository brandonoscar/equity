"""Dimensional Concepts "cogov" county clerk index (search.cogov.net, Oklahoma): one generic
adapter, one config per county.

Canadian County's clerk publishes its land-records index at search.cogov.net/Okcana/ ("Copyright
Dimensional Concepts Inc."), ASP.NET pages that post plain forms: no login for the index (a
Login link is for subscribers and is never used), no CAPTCHA, robots.txt answers 404, and a
"Disclaimer and Terms of Service" that is accuracy, liability and indemnity only (it bans no
automated access). Each county is a YAML file in config/recorders/ with `platform: cogov_index`
(one source_id per county). One partition is a fixed window of span_days filing days:

    GET  disclaimer.aspx                    the disclaimer (sets the session cookie)
    POST disclaimer.aspx                    Warned=1, submit=Accept: the search menu
    POST results.aspx                       the DOC Info form with only the file-date range
                                            filled ("Complete" layout): every document of the
                                            window on one page, or "No records found."

The page's script (cogov.js emptyCheck) names the form's text inputs in a hidden `fields` value
("~m_marker~t_searchType..."); the adapter posts the same value. A 30-day window (2,864
documents, November 2026) came back whole, every filing day to the last; windows are kept short
to keep each answer near 1 MB. The results page states no total, so a window is read as the
documents it lists.

A document is a main row (record id, document number such as R-2026-30473, book such as RB-6332,
first page, page count, filing date and time, the instrument type's code, the instrument date,
a remark and an amount) and a detail row of small tables: grantors, grantees, section-township-
range lines, lot / block / subdivision lines, and the documents it cites (book and page). A
fifth table, party mailing addresses, appears on a few lien rows; it is not read. Instruments
are <source_id>:<book>-<page> (every row has both; citations use the same form), so a release's
or an assignment's citation becomes an instrument_ref when its code names a `ref`.

A config's `codes:` are keyed by the instrument-type code (M, WD, STL...), each with its
doc_type, the grantor's and the grantee's role and optionally: `amount` (principal or
consideration: what the index's Amount is on that type; zero and blank load as none, with
amount_source "index"), `ref` and `creditor_side` (each party named by itself: a name matching
the side's pattern is the creditor, every other name the debtor). Codes in `exclude` (medical
liens, child-support judgments, vital, family, criminal and military records) and documents
whose number starts with an `exclude_prefixes` letter (the military-discharge and physician
books) are dropped before anything is stored. A code not in the config loads as OTHER with the
code kept (an unknown_doc_code data_issue).

A page carrying a CAPTCHA or a bot challenge raises ChallengeError: the adapter never tries to
pass one.
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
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
    money,
    optional_day,
    party_rows,
    platform_configs,
    source_row,
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "cogov_index"
# A window longer than this is refused (Canadian: about 2,900 documents a month).
MAX_SPAN_DAYS = 31
# Fixed sample used by health(): a working week.
HEALTH_SPAN = (date(2026, 11, 30), date(2026, 12, 4))
# What a fixture's legal lines become (they can locate a home).
TEST_SUBD = ["1", "1", "TEST SUBDIVISION"]
TEST_STR = ["1-1N-1W", ""]
# The DOC Info form's text inputs in the page's order: emptyCheck() lists them in `fields`.
TEXT_FIELDS = ("searchType", "docyear_n", "docnumber_lo_n", "docnumber_hi_n", "booknumber_t",
               "firstpage_lo_t", "firstpage_hi_t", "filedate_lo_d", "filedate_hi_d",
               "amount_lo_n", "amount_hi_n")  # fmt: skip
SELECTS = ("doctype_t", "booktype_t", "instrtype_t")
AMOUNT_KINDS = ("principal", "consideration")

# Names that mark the creditor side of a lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|INTERNAL REVENUE|\bIRS\b|DEPARTMENT OF THE TREASURY"
    ),
    "oklahoma_state": re.compile(
        r"OKLAHOMA TAX COMMISSION|\bSTATE OF OKLAHOMA\b|\bOKLAHOMA,? STATE OF\b"
    ),
}

_MAIN = re.compile(r'<tr id="a(\d+)">(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_INNER = re.compile(
    r'<table class="(grantor|grantee|landstr|landsubd|landrefer)">(.*?)</table>', re.S
)
_INNER_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_TAG = re.compile(r"<[^>]+>")
_RESULTS_HEAD = 'class="docNum" scope="col"'
_NO_RECORDS = "No records found."
_DAY = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})\s*([AP]M)", re.I)
_NO_LEGAL = "NO LEGAL"


class SearchRefused(RuntimeError):
    """The site answered with something other than the page the step expects."""


@dataclass(frozen=True)
class CogovConfig:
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
    amounts: Mapping[str, str]
    creditor_sides: Mapping[str, str]
    excluded: frozenset[str]
    excluded_prefixes: frozenset[str]
    terms: Mapping[str, Any]

    @property
    def search_url(self) -> str:
        return f"{self.base_url}results.aspx"


def load_config(d: Mapping[str, Any]) -> CogovConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    raw_codes = {str(k).strip().upper(): v for k, v in (d.get("codes") or {}).items()}
    if len(raw_codes) != len(d.get("codes") or {}):
        raise ValueError(f"{where}: two codes are the same code")
    codes = code_specs(raw_codes, "grantor", "grantee", where)
    amounts = {c: str(v["amount"]) for c, v in raw_codes.items() if v.get("amount") is not None}
    bad_amounts = sorted(set(amounts.values()) - set(AMOUNT_KINDS))
    if bad_amounts:
        raise ValueError(f"{where}: amount not one of {list(AMOUNT_KINDS)}: {bad_amounts}")
    sides = {c: str(v["creditor_side"]) for c, v in raw_codes.items()
             if v.get("creditor_side") is not None}  # fmt: skip
    unknown = sorted(set(sides.values()) - set(CREDITOR_NAMES))
    if unknown:
        raise ValueError(f"{where}: creditor_side not one of {sorted(CREDITOR_NAMES)}: {unknown}")
    excluded = frozenset(str(x).strip().upper() for x in d.get("exclude") or ())
    both = sorted(excluded & set(codes))
    if both:
        raise ValueError(f"{where}: codes both mapped and excluded: {both}")
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    span = int(d["span_days"])
    if not 1 <= span <= MAX_SPAN_DAYS:
        raise ValueError(f"{where}: span_days must be 1 to {MAX_SPAN_DAYS}")
    fips = str(d["county_fips"])
    if not re.fullmatch(r"40\d{3}", fips):
        raise ValueError(f"{where}: county_fips must be an Oklahoma county (40xxx)")
    base = str(d["base_url"])
    if not base.startswith("https://") or not base.endswith("/"):
        raise ValueError(f"{where}: base_url must be https:// and end with /")
    return CogovConfig(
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
        amounts=amounts,
        creditor_sides=sides,
        excluded=excluded,
        excluded_prefixes=frozenset(str(x).upper() for x in d.get("exclude_prefixes") or ()),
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


def search_fields(first: date, last: date) -> dict[str, str]:
    """What the DOC Info form posts with only the file-date range filled in."""
    out = {"fields": "~m_marker" + "".join(f"~t_{n}" for n in TEXT_FIELDS),
           "table": "", "marker": "", "sendto": ""}  # fmt: skip
    out.update({n: "" for n in TEXT_FIELDS})
    out.update({n: "null" for n in SELECTS})
    out["searchType"] = "base1"  # the Complete layout: parties, legals, citations
    out["filedate_lo_d"] = first.strftime("%m/%d/%Y")
    out["filedate_hi_d"] = last.strftime("%m/%d/%Y")
    return out


def type_options(page: str) -> list[tuple[str, str]]:
    """(code, name) of every entry of the form's instrument-type drop-down."""
    m = re.search(r"<select name='instrtype_t'[^>]*>(.*?)</select>", page, re.S)
    if m is None:
        return []
    opts = re.findall(r"<option[^>]*value=['\"]([^'\"]*)['\"][^>]*>([^<]*)", m.group(1))
    return [(v, _text(t)) for v, t in opts if v and v != "null"]


def _inner(detail: str) -> dict[str, list[list[str]]]:
    out: dict[str, list[list[str]]] = defaultdict(list)
    for cls, body in _INNER.findall(detail):
        for row in _INNER_ROW.findall(body):
            cells = [_text(c) for c in _CELL.findall(row)]
            if any(cells):
                out[cls].append(cells)
    return out


def parse_rows(page: str) -> list[dict[str, Any]]:
    """Every document of a results page, in page order."""
    mains = list(_MAIN.finditer(page))
    out = []
    for i, m in enumerate(mains):
        cells = [_text(c) for c in _CELL.findall(m.group(2))]
        if len(cells) < 10:
            continue
        end = mains[i + 1].start() if i + 1 < len(mains) else len(page)
        parts = _inner(page[m.end() : end])
        out.append({
            "rec": m.group(1),
            "number": cells[1],
            "book": cells[2],
            "page": cells[3],
            "pages": cells[4],
            "filed": cells[5],
            "type": cells[6],
            "executed": cells[7],
            "remark": cells[8],
            "amount": cells[9],
            "grantors": [c[0] for c in parts["grantor"] if c and c[0]],
            "grantees": [c[0] for c in parts["grantee"] if c and c[0]],
            "str": parts["landstr"],
            "subd": parts["landsubd"],
            "refs": [c[-3:] for c in parts["landrefer"] if len(c) >= 3],
        })  # fmt: skip
    return out


def dash_day(value: str) -> date | None:
    """'12-01-2026 09:31:46 AM' or '11-24-2026' -> date; anything else -> None."""
    m = _DAY.match(value.strip())
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def filing_seq(value: str) -> int | None:
    """'12-01-2026 01:07:17 PM' -> 130717: the filing time orders a day's documents."""
    m = _TIME.search(value)
    if m is None:
        return None
    hour = int(m.group(1)) % 12 + (12 if m.group(4).upper() == "PM" else 0)
    return hour * 10000 + int(m.group(2)) * 100 + int(m.group(3))


def legal_text(row: Mapping[str, Any]) -> str:
    """Lot / block / subdivision lines and section-township-range lines, as one text."""
    parts = []
    for cells in row.get("subd", []):
        lot, block, subd = ([*cells, "", "", ""])[:3]
        if subd.upper() == _NO_LEGAL and not lot and not block:
            continue
        parts.append(" ".join(x for x in (f"L {lot}" if lot else "", f"B {block}" if block
                                          else "", subd) if x))  # fmt: skip
    parts += [" ".join(c for c in cells if c) for cells in row.get("str", [])]
    return "; ".join(p for p in parts if p)


def named_roles(side: str, names: Sequence[str]) -> list[tuple[str, str]]:
    """(role, name) for a code with creditor_side: the side's names are creditors, the rest
    debtors."""
    pat = CREDITOR_NAMES[side]
    return [("creditor" if pat.search(n.upper()) else "debtor", n) for n in names]


class CogovIndex(Adapter):
    """Base class: cogov_index_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[CogovConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees", "str", "subd", "remark")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._transport: CookieTransport | None = None
        if client is None:
            self._transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=self.config.min_interval_s,
                timeout_s=180.0,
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

    def open_session(self) -> str:
        """A fresh session past the disclaimer; returns the search menu."""
        if self._transport is not None:
            self._transport.jar.clear()
        url = f"{self.config.base_url}disclaimer.aspx"
        page = self._page(url, self.client.get(url))
        if 'name="Warned"' not in page:
            raise SearchRefused(f"{self.source_id}: no disclaimer form at {url}")
        menu = self._page(url, self.client.post_form(url, {"Warned": "1", "submit": "Accept"}))
        if "SBase.aspx" not in menu:
            raise SearchRefused(f"{self.source_id}: the disclaimer was not accepted")
        return menu

    def type_list(self) -> list[dict[str, str]]:
        """The county's instrument types as [{name: code, value: type name}]."""
        self.open_session()
        url = f"{self.config.base_url}SBase.aspx"
        return [
            {"name": c, "value": n} for c, n in type_options(self._page(url, self.client.get(url)))
        ]

    def search(self, first: date, last: date) -> list[dict[str, Any]]:
        """Every document filed from `first` to `last`."""
        self.open_session()
        url = self.config.search_url
        page = self._page(url, self.client.post_form(url, search_fields(first, last)))
        if _RESULTS_HEAD in page:
            return parse_rows(page)
        if "Search Results For" in page and _NO_RECORDS in page:
            return []
        raise SearchRefused(f"{self.source_id}: no results page in the answer to "
                            f"{first}..{last}")  # fmt: skip

    def _kept(self, row: Mapping[str, Any]) -> bool:
        cfg = self.config
        if str(row["type"]).strip().upper() in cfg.excluded:
            return False
        return str(row["number"]).split("-", 1)[0].upper() not in cfg.excluded_prefixes

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from and to (YYYY-MM-DD), or day for one day; limit (fixtures): keep at
        most N documents of each code."""
        cfg = self.config
        p = request.params
        if "day" in p:
            first = last = date.fromisoformat(p["day"])
        else:
            first, last = date.fromisoformat(p["from"]), date.fromisoformat(p["to"])
        if last < first or (last - first).days >= MAX_SPAN_DAYS:
            raise ValueError(f"{self.source_id}: a search spans 1 to {MAX_SPAN_DAYS} days")
        limit = p.get("limit")
        rows = self.search(first, last)
        kept = [r for r in rows if self._kept(r)]
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            capped = []
            for r in kept:
                seen[r["type"]] += 1
                if seen[r["type"]] <= int(limit):
                    capped.append(r)
            kept = capped
        body = {"from": first.isoformat(), "to": last.isoformat(), "rows_read": len(rows),
                "partial": limit is not None, "rows": kept}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.search_url}?filedate_lo_d={first.isoformat()}"
            f"&filedate_hi_d={last.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay); legal lines become a test lot
        and a test section (they can locate a home); remarks are blanked."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for side in ("grantors", "grantees"):
                r[side] = [n if n.strip().upper() in cls.config.skip_names
                           else pseudonym("name", n) for n in r[side]]  # fmt: skip
            r["subd"] = [c if (c[-1:] or [""])[0].upper() == _NO_LEGAL else list(TEST_SUBD)
                         for c in r["subd"]]  # fmt: skip
            r["str"] = [list(TEST_STR) for _ in r["str"]]
            r["remark"] = ""
        return canonical_json(data)

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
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
        ctx = RecordContext(fetched, cfg.county_fips, number or f"rec-{r['rec']}",
                            "recorder_document", dict(r))  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": number, **detail})  # fmt: skip

        recorded_on = dash_day(str(r["filed"]))
        code = str(r["type"]).strip().upper()
        book, page = str(r["book"]).strip(), str(r["page"]).strip()
        if not number or not code or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", type=code, filed=r["filed"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = cfg.codes.get(code)
        if spec is None:
            yield issue("unknown_doc_code", code=code)
            spec = OTHER
        uid = f"{self.source_id}:{book}-{page}" if book and page else f"{self.source_id}:{number}"
        amount: Decimal | None = money(r["amount"])
        kind = cfg.amounts.get(code)
        principal = amount if kind == "principal" else None
        consideration = amount if kind == "consideration" else None
        book_type, _, book_no = book.rpartition("-")
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=(book_type or None) if book and page else None,
            book=book_no if book and page else None,
            page=page if book and page else None,
            doc_type_raw=spec.name or code,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            recorded_seq=filing_seq(str(r["filed"])),
            executed_on=dash_day(str(r["executed"])),
            consideration=consideration,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if (principal or consideration) is not None else None,
            legal_desc_raw=legal_text(r) or None,
        )
        grantors, grantees = list(r["grantors"]), list(r["grantees"])
        side = cfg.creditor_sides.get(code)
        sides: tuple[tuple[str, str, list[str]], ...]
        if side is None:
            sides = (("grantor", spec.first, grantors), ("grantee", spec.second, grantees))
        else:
            by_role: dict[str, list[str]] = defaultdict(list)
            for role, n in named_roles(side, grantors + grantees):
                by_role[role].append(n)
            sides = tuple((role, role, names) for role, names in sorted(by_role.items()))
        yield from party_rows(ctx, self.source_id, number, uid, sides, cfg.skip_names)
        if spec.ref is None:
            return
        cited: set[str] = set()
        for _doc, ref_book, ref_page in r["refs"]:
            to_uid = f"{self.source_id}:{ref_book}-{ref_page}"
            if not ref_book or not ref_page or to_uid == uid or to_uid in cited:
                continue
            cited.add(to_uid)
            yield ctx.fact("instrument_ref", from_uid=uid, to_uid=to_uid, ref_type=spec.ref,
                           scope_parcel_uid=None, method="index_xref")  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            rows = self.search(*HEALTH_SPAN)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = bool(rows) and all(r["number"] and r["type"] and r["book"] for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({len(rows)} rows)"
        shape = ("number", "book", "page", "filed", "type", "amount", "grantors", "grantees")
        return HealthReport(self.source_id, ok, now, detail, shape, len(rows))


def cogov_index_adapters() -> tuple[type[CogovIndex], ...]:
    """One adapter class per config/recorders/*.yaml with platform: cogov_index."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "CogovIndex_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (CogovIndex,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
