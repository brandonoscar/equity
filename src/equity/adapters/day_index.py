"""The shared half of the small-vendor recorder adapters that search a whole recording day
with no name (bis_lookup.py, edoctec_records.py, duprocess.py): one generic adapter per
vendor, one YAML config and one source_id per county in config/recorders/<source_id>.yaml,
picked out by its `platform:` key. The spacing between requests is the county's
min_interval_s in config/sources.yaml.

A partition is one recording day. The vendor module's search(day) returns the day's
documents, merged from the site's rows (one row per party on some sites), together with the
site's own count for the day and the cap the site puts on one answer. The fetched body is the
documents as JSON. normalize() writes a search_rows_missing data_issue when fewer rows were
read than the site counted, and search_capped when the count reached the site's cap (the day
then needs splitting by type before it can be called complete).

Document types are the config's `codes:` map, keyed by what the site shows in a row (a short
code on BIS, the type name on eDocTec and DuProcess). A key not in the map loads as OTHER with
the key kept (an unknown_doc_code data_issue). Rows of excluded keys (vital, family, medical
and military records) are dropped before anything is stored. Party roles come from the key's
grantors and grantees, except that a key with creditor_side makes the side naming the
government the creditor when exactly one side does. Instruments are <source_id>:<number>, or
<source_id>:<key> when a site's documents carry one (a book and page others cite them by).
"""

from __future__ import annotations

import json
import re
from abc import abstractmethod
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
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
    day_partitions,
    digits,
    money,
    optional_day,
    party_rows,
    platform_configs,
    source_row,
    us_date,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import source_params

# The least spacing between two requests to one host (owner rule: at least 2 s); each
# county's own is min_interval_s in config/sources.yaml.
MIN_INTERVAL_S = 2.0

# The legal text a fixture's legal lines become (they can locate a home).
TEST_LEGAL = "LOT 1 TEST SUBDIVISION"

# Names that mark the creditor side of a tax lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|INTERNAL REVENUE|\bIRS\b|DEPARTMENT OF THE TREASURY"
    ),
    "texas_state": re.compile(
        r"COMPTROLLER|\bSTATE OF TEXAS\b|\bTEXAS,? STATE OF\b|TEXAS WORKFORCE COMMISSION"
    ),
    "attorney_general": re.compile(r"\bATTORNEY GENERAL\b"),
    "mississippi_state": re.compile(
        r"\bSTATE OF MISSISSIPPI\b|\bMISSISSIPPI,? STATE OF\b|MISSISSIPPI DEP(?:ARTMEN)?T"
        r" OF REVENUE|\bMDOR\b|MISSISSIPPI DEP(?:ARTMEN)?T OF EMPLOYMENT SECURITY"
    ),
    "north_carolina_state": re.compile(
        r"\bSTATE OF NORTH CAROLINA\b|\bNORTH CAROLINA,? STATE OF\b"
        r"|N(?:ORTH)?\.? ?C(?:AROLINA)?\.? DEP(?:ARTMEN)?T OF REVENUE"
        r"|EMPLOYMENT SECURITY COMMISSION|DIVISION OF EMPLOYMENT SECURITY"
    ),
    "nevada_state": re.compile(
        r"\bSTATE OF NEVADA\b|\bNEVADA,? STATE OF\b|\bNEVADA (?:STATE )?DEP\w*T\b"
        r"|\bDEP\w*T OF (?:TAXATION|MOTOR VEHICLES|EMPLOYMENT)|\bTAXATION DEP\w*T"
        r"|\bMOTOR VEHICLES DEP\w*T|\bEMPLOYMENT SECURITY DIVISION\b"
    ),
    "tennessee_state": re.compile(
        r"\bSTATE OF TENNESSEE\b|\bTENNESSEE,? STATE OF\b|TENNESSEE DEP(?:ARTMEN)?T OF REVENUE"
        r"|TENNESSEE DEP(?:ARTMEN)?T OF LABOR"
    ),
}

TITLE_RULES = ("first", "first_typed")

# What the index's amount is, by doc_type, for a vendor that prints one: the price of a deed, or
# the sum a mortgage, lien or judgment secures or claims. On any other type it is not loaded.
PRICED_TYPES = frozenset({"DEED"})
SECURED_TYPES = frozenset({
    "MORTGAGE", "DEED_OF_TRUST", "JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "MECHANICS_LIEN",
    "HOA_LIEN", "STATUTORY_LIEN", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL",
})  # fmt: skip

# Fields of a document: what every vendor's parser returns for one instrument.
DOC_FIELDS = ("number", "filed", "code", "book", "page", "legal", "grantors", "grantees")


class SearchRefused(RuntimeError):
    """The site answered a search with something other than a results page."""


@dataclass(frozen=True)
class DayIndexConfig:
    platform: str
    source_id: str
    name: str
    state: str
    county_name: str
    county_fips: str
    base_url: str
    first_day: date | None
    index_lag_days: int
    skip_names: frozenset[str]
    codes: Mapping[str, CodeSpec]
    creditor_sides: Mapping[str, str]
    excluded: frozenset[str]
    terms: Mapping[str, Any]
    # Which title types a document that lists several: "first", or "first_typed" (the first
    # whose code maps to a doc_type other than OTHER). Read by vendors that list titles.
    title_rule: str = "first"
    # Books dropped whole whatever a document's type: the letters its number starts with.
    excluded_prefixes: frozenset[str] = frozenset()
    # Read whole calendar months in one search through this month end, then single days after
    # it (a fixed date, so the plan of a built source never changes). None: single days only.
    # For a vendor whose rows print their recording date and whose site shows no result cap.
    months_through: date | None = None
    # The office indexes every name on both sides, so a side says nothing on a tax lien: with a
    # creditor_side the government's names are the creditor and all the others the debtor.
    names_on_both_sides: bool = False

    def drops(self, d: Mapping[str, Any]) -> bool:
        """Whether this document is left out before anything is stored."""
        letters = re.match(r"[A-Z]*", str(d["number"]).strip().upper())
        return d["code"] in self.excluded or (
            letters is not None and letters.group() in self.excluded_prefixes
        )


STATE_FIPS = {
    "ID": "16", "MS": "28", "MT": "30", "NC": "37", "NJ": "34", "NV": "32", "NY": "36", "OK": "40",
    "OR": "41",    "SC": "45", "TN": "47", "TX": "48", "WA": "53",
}  # fmt: skip


def load_config(d: Mapping[str, Any]) -> DayIndexConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    raw_codes = {str(k): v for k, v in (d.get("codes") or {}).items()}
    codes = code_specs(raw_codes, "grantors", "grantees", where)
    sides = {c: str(v["creditor_side"]) for c, v in raw_codes.items()
             if v.get("creditor_side") is not None}  # fmt: skip
    unknown = sorted(set(sides.values()) - set(CREDITOR_NAMES))
    if unknown:
        raise ValueError(f"{where}: creditor_side not one of {sorted(CREDITOR_NAMES)}: {unknown}")
    excluded = frozenset(str(k) for k in d.get("exclude_codes") or ())
    both = sorted(excluded & set(codes))
    if both:
        raise ValueError(f"{where}: codes both mapped and excluded: {both}")
    state = str(d["state"])
    fips = str(d["county_fips"])
    if state not in STATE_FIPS or not re.fullmatch(STATE_FIPS[state] + r"\d{3}", fips):
        raise ValueError(f"{where}: county_fips {fips} is not a county of {state}")
    title_rule = str(d.get("title_rule", "first"))
    if title_rule not in TITLE_RULES:
        raise ValueError(f"{where}: title_rule {title_rule} is not one of {TITLE_RULES}")
    base = str(d["base_url"])
    if not base.startswith(("https://", "http://")) or not base.endswith("/"):
        raise ValueError(f"{where}: base_url must be an http(s) URL ending in /")
    return DayIndexConfig(
        platform=str(d["platform"]),
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        state=state,
        county_name=str(d["county_name"]),
        county_fips=fips,
        base_url=base,
        first_day=optional_day(d.get("first_day")),
        index_lag_days=int(d["index_lag_days"]),
        skip_names=frozenset(str(s).upper() for s in d.get("skip_names") or ()),
        codes=codes,
        creditor_sides=sides,
        excluded=excluded,
        terms=d["terms"],
        title_rule=title_rule,
        excluded_prefixes=frozenset(str(x).upper() for x in d.get("exclude_prefixes") or ()),
        months_through=month_end(optional_day(d.get("months_through")), where),
        names_on_both_sides=bool(d.get("names_on_both_sides", False)),
    )


def month_end(day: date | None, where: str) -> date | None:
    if day is not None and (day + timedelta(days=1)).day != 1:
        raise ValueError(f"{where}: months_through {day} is not the last day of a month")
    return day


def month_windows(first: date, through: date) -> Iterator[dict[str, str]]:
    """{day, to} windows: first to its month's end, then whole months to `through`."""
    while first <= through:
        following = (first.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield {"day": first.isoformat(), "to": (following - timedelta(days=1)).isoformat()}
        first = following


@dataclass(frozen=True)
class DaySearch:
    """One day's answer: the site's count (of `unit`: party rows or documents), how many of
    that unit were read, the site's cap on one answer (None: none shown), pages read, and the
    documents."""

    total: int
    unit: str
    read: int
    cap: int | None
    pages: int
    docs: list[dict[str, Any]]


def merge_party_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Documents from one-row-per-party results: rows with the same number are one document;
    each row's `side` (grantor or grantee) puts its `name` on that side, in row order. The
    other fields come from the document's first row."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.get(r["number"])
        if doc is None:
            doc = {k: r.get(k) for k in DOC_FIELDS if k not in ("grantors", "grantees")}
            doc["legal"] = list(r.get("legal") or [])
            doc["grantors"], doc["grantees"] = [], []
            docs[r["number"]] = doc
        names = doc["grantors" if r["side"] == "grantor" else "grantees"]
        for n in r.get("names") or ():
            if n and n not in names:
                names.append(n)
        for line in r.get("legal") or ():
            if line not in doc["legal"]:
                doc["legal"].append(line)
    return list(docs.values())


def side_roles(
    side: str | None, spec: CodeSpec, grantors: Sequence[str], grantees: Sequence[str]
) -> tuple[str, str]:
    """The (grantor, grantee) roles of a document: the code's, or with creditor_side the side
    naming the government is the creditor when exactly one side does."""
    if side is not None:
        pat = CREDITOR_NAMES[side]
        g = any(pat.search(n.upper()) for n in grantors)
        e = any(pat.search(n.upper()) for n in grantees)
        if g != e:
            return ("creditor", "debtor") if g else ("debtor", "creditor")
    return spec.first, spec.second


def split_by_creditor(
    side: str, grantors: Sequence[str], grantees: Sequence[str]
) -> tuple[list[str], list[str]] | None:
    """(debtors, creditors) from names indexed on both sides: None unless each side names the
    government and somebody else is named."""
    pat = CREDITOR_NAMES[side]
    if not all(any(pat.search(n.upper()) for n in names) for names in (grantors, grantees)):
        return None
    names = list(dict.fromkeys([*grantors, *grantees]))
    creditors = [n for n in names if pat.search(n.upper())]
    debtors = [n for n in names if n not in creditors]
    return (debtors, creditors) if debtors else None


class DayIndexAdapter(Adapter):
    """Base class of the vendor adapters; each vendor makes one subclass per county config."""

    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[DayIndexConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees", "legal")
    # A fixed day health() searches (a weekday the site has documents for).
    health_day: ClassVar[date] = date(2026, 12, 1)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._transport: CookieTransport | None = None
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            if interval < MIN_INTERVAL_S:
                raise ValueError(f"{self.source_id}: min_interval_s below {MIN_INTERVAL_S} s "
                                 "(config/sources.yaml)")  # fmt: skip
            self._transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=interval,
                timeout_s=120.0,
                transport=self._transport.get,
                post_transport=self._transport.post,
            )
        self.client = client

    @property
    def search_url(self) -> str:
        return self.config.base_url

    def source_row(self) -> Mapping[str, Any]:
        cfg = self.config
        return source_row(self.source_id, cfg.county_fips, self.access_method,
                          self.search_url, cfg.terms)  # fmt: skip

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        today = self.client.now().astimezone(UTC).date()
        first = cfg.first_day
        if first is not None and cfg.months_through is not None:
            yield from month_windows(first, cfg.months_through)
            first = max(first, cfg.months_through + timedelta(days=1))
        yield from day_partitions(self.source_id, first, today, cfg.index_lag_days)

    def new_session(self) -> None:
        if self._transport is not None:
            self._transport.jar.clear()

    def page(self, url: str, resp: Response) -> str:
        """The body of a 200 answer; a challenge or any other status raises."""
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    @abstractmethod
    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """Every document recorded on `day` (all_pages False: the first page only)."""

    def search_window(self, first: date, last: date) -> DaySearch:
        """Every document recorded from `first` through `last`, in one search."""
        raise NotImplementedError(f"{self.source_id}: {self.config.platform} reads single days")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); to: the window's last day (months_through); limit
        (fixtures): read only the first page and keep at most N documents of each code."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        last = request.params.get("to")
        limit = request.params.get("limit")
        self.new_session()
        if last is None:
            found = self.search(day, all_pages=limit is None)
        else:
            found = self.search_window(day, date.fromisoformat(last))
        kept = [d for d in found.docs if not cfg.drops(d)]
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            capped = []
            for d in kept:
                seen[d["code"]] += 1
                if seen[d["code"]] <= int(limit):
                    capped.append(d)
            kept = capped
        body = {"day": day.isoformat(), "total": found.total, "unit": found.unit,
                "read": found.read, "cap": found.cap, "pages": found.pages,
                "partial": limit is not None, "docs": kept}  # fmt: skip
        if last is not None:
            body["to"] = last
        return Fetched(
            source_id=self.source_id,
            request=f"{self.search_url}#day={day.isoformat()}" + (f"&to={last}" if last else ""),
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay); legal lines become a test lot."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for d in data["docs"]:
            for side in ("grantors", "grantees"):
                d[side] = [n if n.strip().upper() in cls.config.skip_names
                           else pseudonym("name", n) for n in d[side]]  # fmt: skip
            d["legal"] = [TEST_LEGAL for _ in d["legal"]]
        return canonical_json(data)

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        counts = {k: data[k] for k in ("day", "total", "unit", "read", "cap", "pages")}
        short = not data["partial"] and data["read"] < data["total"]
        capped = data["cap"] is not None and data["total"] >= data["cap"]
        if short or capped:
            ctx = RecordContext(fetched, county, f"search-{data['day']}", "search", counts)
            yield ctx.source_record()
            for code, hit in (("search_rows_missing", short), ("search_capped", capped)):
                if hit:
                    yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                                   detail=counts)  # fmt: skip
        # A document once: by its key (the instrument uid's), which is its number unless the
        # site numbers per type or keys by book and page.
        done: set[str] = set()
        for d in data["docs"]:
            ident = str(d.get("key") or d["number"])
            if self.config.drops(d) or ident in done:
                continue
            done.add(ident)
            yield from self._document(fetched, today, d)

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = str(d["number"]).strip()
        ctx = RecordContext(fetched, cfg.county_fips, number or "no-number",
                            "recorder_document", dict(d))  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": number, **detail})  # fmt: skip

        recorded_on = us_date(str(d["filed"] or ""))
        code = str(d["code"] or "")
        if not number or not code or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", code=code, filed=d["filed"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = cfg.codes.get(code)
        if spec is None:
            yield issue("unknown_doc_code", code=code)
            spec, raw = OTHER, code
        else:
            raw = spec.name or code
        # A site whose documents cite others by book and page keys them so ("key"); the
        # recording number stays the instrument number.
        key = str(d.get("key") or number).strip()
        uid = f"{self.source_id}:{key}"
        legal = [str(x) for x in d["legal"] or ()]
        book = str(d["book"]).strip() if d.get("book") else None
        page = str(d["page"]).strip() if d.get("page") else None
        amount = money(d.get("amount"))
        price = amount if spec.doc_type in PRICED_TYPES else None
        principal = amount if spec.doc_type in SECURED_TYPES else None
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=str(d["book_type"]).strip() if d.get("book_type") else None,
            book=book or None,
            page=page or None,
            doc_type_raw=raw,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            recorded_seq=digits(number),
            executed_on=us_date(str(d.get("executed") or "")),
            consideration=price,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if (price or principal) is not None else None,
            legal_desc_raw=" | ".join(legal) or None,
        )
        if spec.ref:
            # A document the index cites (Helion's References: a reconveyance's deed of
            # trust), by its number (or key) in this same index.
            for ref in dict.fromkeys(str(r).strip() for r in d.get("refs") or ()):
                if ref and ref not in (number, key):
                    yield ctx.fact("instrument_ref", from_uid=uid, to_uid=f"{self.source_id}:{ref}",
                                   ref_type=spec.ref, scope_parcel_uid=None,
                                   method="index_xref")  # fmt: skip
        grantors, grantees = list(d["grantors"]), list(d["grantees"])
        side = cfg.creditor_sides.get(code)
        first, second = side_roles(side, spec, grantors, grantees)
        if side is not None and cfg.names_on_both_sides:
            split = split_by_creditor(side, grantors, grantees)
            if split is not None:
                (grantors, grantees), (first, second) = split, ("debtor", "creditor")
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
            self.new_session()
            found = self.search(self.health_day, all_pages=False)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = (
            found.total > 0
            and bool(found.docs)
            and all(d["number"] and d["code"] for d in found.docs)
        )
        detail = "ok" if ok else f"unexpected search answer ({found.total} total)"
        return HealthReport(self.source_id, ok, now, detail, DOC_FIELDS, found.total)


def platform_adapters(
    platform: str, base: type[DayIndexAdapter], prefix: str
) -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with this `platform:`."""
    out = []
    for d in platform_configs(platform):
        cfg = load_config(d)
        name = prefix + cfg.source_id.replace(".", "_")
        out.append(type(name, (base,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
