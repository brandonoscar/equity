"""The shared half of the small-vendor recorder adapters that search a whole recording day
with no name (bis_lookup.py, edoctec_records.py, duprocess.py): one generic adapter per
vendor, one YAML config and one source_id per county in config/recorders/<source_id>.yaml,
picked out by its `platform:` key. The spacing between requests is the county's
min_interval_s in config/sources.yaml.

A partition is one recording day. The vendor module's search(day) returns the day's
documents, merged from the site's rows (one row per party on some sites), together with the
site's own count for the day and the cap the site puts on one answer. The fetched body is the
documents as JSON. normalize() writes a search_rows_missing data_issue when fewer rows were
read than the site counted, and search_capped when the count reached the site's cap. A vendor
that calls by_type (duprocess.py, missoula_research.py) reads such a day again type by type. The day
is then search_capped when one type alone fills an answer (full_types names it), and always when no
count of the site's own, past its cap, bears the reading out: a document of a type nobody asked for
would not show. Types left out on purpose are in not_asked. A document dated another day than the
one searched is loaded with a recorded_date_mismatch data_issue; one whose number (or key) the day
already used for a different document is not loaded and is a number_repeated data_issue.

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
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import (
    ALWAYS_EXCLUDED,
    OTHER,
    ChallengeError,
    CodeSpec,
    challenge_marker,
    code_specs,
    day_partitions,
    digits,
    drop_support_and_medical,
    money,
    optional_day,
    party_rows,
    platform_configs,
    source_row,
    support_or_medical_lien,
    us_date,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import source_params
from equity.geo import counties_in
from equity.schema.enums import DOC_TYPES

# The least spacing between two requests to one host (owner rule: at least 2 s); each
# county's own is min_interval_s in config/sources.yaml.
MIN_INTERVAL_S = 2.0

# The legal text a fixture's legal lines become (they can locate a home).
TEST_LEGAL = "LOT 1 TEST SUBDIVISION"
TEST_PARCEL = "TESTPARCEL"  # and the parcel numbers

# Names that mark the creditor side of a tax lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|\bU\.? ?S\.? ?(?:OF )?AMERICA\b|INTERNAL REVENUE|\bIRS\b"
        r"|DEPARTMENT OF THE TREASURY"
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
    "new_mexico_state": re.compile(
        r"\bSTATE OF NEW MEXICO\b|\bNEW MEXICO,? STATE OF\b|\bN\.?M\.? STATE\b"
        r"|(?:NEW MEXICO|\bN\.?M\.?) (?:STATE )?(?:DEP(?:ARTMEN)?T|TAX)"
        r"|\bTAX(?:ATION)? ?(?:&|AND) ?REV"
        r"|WORKFORCE SOLUTIONS"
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
    "HOA_LIEN", "STATUTORY_LIEN", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL", "EXECUTION",
})  # fmt: skip

# Fields of a document: what every vendor's parser returns for one instrument.
DOC_FIELDS = ("number", "filed", "code", "book", "page", "legal", "grantors", "grantees")


# Seconds before a refused search is asked again, in a new session (_search_with_retry).
RETRY_WAITS_S = (10.0, 30.0)


class SearchRefused(RuntimeError):
    """The site answered a search with something other than a results page."""


class ServerFault(RuntimeError):
    """The site answered with a 5xx after the client's own retries."""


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
    excluded: Mapping[str, str]  # key: its name
    terms: Mapping[str, Any]
    # Where a vendor's document carries one `amount` (Clatsop's consideration_amount): the
    # price on these doc types, the amount secured or owed (principal_amount) on
    # amount_doc_types; on any other type it stays in the source record only.
    consideration_doc_types: frozenset[str] = frozenset()
    amount_doc_types: frozenset[str] = frozenset()
    # Type names dropped by pattern as well as by key (a county whose type list is read off
    # its rows, not a lookup: a vital or medical type not yet seen is still dropped).
    exclude_patterns: tuple[re.Pattern[str], ...] = ()
    # Which title types a document that lists several: "first", or "first_typed" (the first
    # whose code maps to a doc_type other than OTHER). Read by vendors that list titles.
    title_rule: str = "first"
    # Books dropped whole whatever a document's type: the letters its number starts with.
    excluded_prefixes: frozenset[str] = frozenset()
    # A path that opens a free guest session (tyler_research: the page's guest button).
    guest_path: str | None = None

    def is_excluded(self, code: str) -> bool:
        return dropped(code, self) or any(p.search(code) for p in self.exclude_patterns)

    # Leading zeros cut from a document's parcel numbers, where the county's parcel layer
    # writes them without (only read where the documents carry `parcels`).
    parcel_strip_zeros: bool = False
    # Read whole calendar months in one search through this month end, then single days after
    # it (a fixed date, so the plan of a built source never changes). None: single days only.
    # For a vendor whose rows print their recording date and whose site shows no result cap.
    months_through: date | None = None
    # The office indexes every name on both sides, so a side says nothing on a tax lien: with a
    # creditor_side the government's names are the creditor and all the others the debtor.
    names_on_both_sides: bool = False
    # The rows this site really returns at most, where that is less than its form offers
    # (read by burlington_press).
    answer_cap: int | None = None

    def drops(self, d: Mapping[str, Any]) -> bool:
        """Whether this document is left out before anything is stored."""
        letters = re.match(r"[A-Z]*", str(d["number"]).strip().upper())
        return self.is_excluded(str(d["code"])) or (
            letters is not None and letters.group() in self.excluded_prefixes
        )


def _is_county(state: str, fips: str) -> bool:
    """fips is a county (2020 census list) of state."""
    return any(c.state == state and c.fips5 == fips for c in counties_in(state))


def load_config(d: Mapping[str, Any]) -> DayIndexConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    # Child-support and hospital / medical lien types go to exclude_codes even when the
    # config maps them (platform_configs does this already; a config read another way too).
    own: dict[str, Any] = deepcopy(dict(d))
    drop_support_and_medical(own)
    d = own
    raw_codes = {str(k): v for k, v in (d.get("codes") or {}).items()}
    codes = code_specs(raw_codes, "grantors", "grantees", where)
    sides = {c: str(v["creditor_side"]) for c, v in raw_codes.items()
             if v.get("creditor_side") is not None}  # fmt: skip
    unknown = sorted(set(sides.values()) - set(CREDITOR_NAMES))
    if unknown:
        raise ValueError(f"{where}: creditor_side not one of {sorted(CREDITOR_NAMES)}: {unknown}")
    raw_excluded = d.get("exclude_codes") or {}
    excluded = (
        {str(k): str(v) for k, v in raw_excluded.items()}
        if isinstance(raw_excluded, Mapping)
        else {str(k): str(k) for k in raw_excluded}
    )
    both = sorted(set(excluded) & set(codes))
    if both:
        raise ValueError(f"{where}: codes both mapped and excluded: {both}")
    state = str(d["state"])
    fips = str(d["county_fips"])
    if not _is_county(state, fips):
        raise ValueError(f"{where}: county_fips {fips} is not a county of {state}")
    consideration = frozenset(str(t) for t in d.get("consideration_doc_types") or ())
    amounts = frozenset(str(t) for t in d.get("amount_doc_types") or ())
    odd = sorted((consideration | amounts) - set(DOC_TYPES))
    if odd or consideration & amounts:
        raise ValueError(f"{where}: amount doc types unknown or listed twice: "
                         f"{odd or sorted(consideration & amounts)}")  # fmt: skip
    patterns = tuple(re.compile(str(x), re.I) for x in d.get("exclude_patterns") or ())
    caught = sorted(c for c in codes if any(p.search(c) for p in patterns))
    if caught:
        raise ValueError(f"{where}: codes both mapped and excluded by a pattern: {caught}")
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
        consideration_doc_types=consideration,
        amount_doc_types=amounts,
        exclude_patterns=patterns,
        title_rule=title_rule,
        excluded_prefixes=frozenset(str(x).upper() for x in d.get("exclude_prefixes") or ()),
        guest_path=str(d["guest_path"]) if d.get("guest_path") else None,
        parcel_strip_zeros=bool(d.get("parcel_strip_zeros", False)),
        months_through=month_end(optional_day(d.get("months_through")), where),
        names_on_both_sides=bool(d.get("names_on_both_sides", False)),
        answer_cap=int(d["answer_cap"]) if d.get("answer_cap") is not None else None,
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
    # A day read again one document type at a time because the whole day's answer was full: the
    # types whose own answer was full too, so that documents are still missing. None: not split.
    full_types: tuple[str, ...] | None = None
    # Of a split day: whether `total` is a count of the site's own that can be relied on. If not,
    # nothing shows the day whole.
    counted: bool = True
    # Of a split day: types never stored, so not asked for (the site's count includes them).
    not_asked: tuple[str, ...] = ()
    # Of a split day: running numbers no document read has, between the lowest and the highest.
    # Some are missing documents; none is no proof that the day is whole. None: not looked at.
    numbers_unused: int | None = None
    # Of a split day: types the whole day's answer held and whose own search came back empty.
    unanswered: tuple[str, ...] | None = None
    # Of a split day: the site's count asked again at the end, where it had changed.
    recount: int | None = None


# What a stored body says of a split day, beside full_types.
SPLIT_FIELDS = ("full_types", "counted", "not_asked", "numbers_unused", "unanswered", "recount")
UNCOUNTED = ("no count of the site's own bears this full day out: documents of a type not asked "
             "for would not show")  # fmt: skip

# One search for some document types of a day: (the site's count of them, the documents).
AskTypes = Callable[[Sequence[str]], tuple[int, list[dict[str, Any]]]]


def by_type(
    whole: DaySearch, types: Iterable[str], ask: AskTypes, *, counted: bool, together: bool,
    not_asked: Iterable[str] = (),
) -> DaySearch:  # fmt: skip
    """`whole`, a day whose answer reached the site's cap, completed by asking for its document
    types apart. `counted`: whole.total is the site's own count, so the read stops as soon as that
    many documents are in, and a day still short of it keeps its search_rows_missing. A count that
    does not pass the cap may have stopped there itself, and one that a type's count or the
    documents read pass is out of date: neither is relied on. Without a count the day always stays
    search_capped.
    `not_asked`: the types the caller left out because they are never stored.
    `together`: one search may name several types, so a list of them is halved only while its
    answer is still full; else each type is one search."""
    if whole.cap is None:
        raise ValueError("by_type needs a cap")
    docs = list(whole.docs)
    held = Counter(canonical_json(d) for d in docs)
    # Numbers, for the count: a document told differently in two answers is still one.
    known = Counter(str(d["number"]) for d in docs)
    past_cap = counted and whole.total > whole.cap
    goal = whole.total
    wanted = list(dict.fromkeys(types))
    todo = [wanted] if together and wanted else [[t] for t in wanted]
    full: list[str] = []
    pages = whole.pages
    while todo and not (past_cap and known.total() >= goal):
        some = todo.pop(0)
        count, got = ask(some)
        pages += 1
        # A document of an earlier answer is not added again; two alike in one answer are two.
        here: Counter[bytes] = Counter()
        for d in got:
            k = canonical_json(d)
            here[k] += 1
            if here[k] > held[k]:
                held[k] += 1
                docs.append(d)
        known |= Counter(str(d["number"]) for d in got)
        goal = max(goal, count)
        if count >= whole.cap:
            if len(some) > 1:
                half = len(some) // 2
                todo[:0] = [some[:half], some[half:]]
            else:
                full += some
    read = known.total()
    goal = max(goal, read)
    relied_on = past_cap and goal == whole.total
    if relied_on and read == goal:
        full = []
    return replace(whole, total=goal, read=read, docs=docs, pages=pages, full_types=tuple(full),
                   counted=relied_on, not_asked=tuple(dict.fromkeys(not_asked)))  # fmt: skip


def merge_party_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Documents from one-row-per-party results: rows with the same number are one document;
    each row's `side` (grantor or grantee) puts its `name` on that side, in row order. The
    other fields come from the document's first row; when rows of one number disagree on the type
    or the date, `conflicts` lists what the others said (normalize reports it)."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.get(r["number"])
        if doc is None:
            doc = {k: r.get(k) for k in DOC_FIELDS if k not in ("grantors", "grantees")}
            doc["legal"] = list(r.get("legal") or [])
            doc["grantors"], doc["grantees"] = [], []
            docs[r["number"]] = doc
        elif (r.get("code"), r.get("filed")) != (doc["code"], doc["filed"]):
            said = {"code": r.get("code"), "filed": r.get("filed")}
            if said not in doc.setdefault("conflicts", []):
                doc["conflicts"].append(said)
        names = doc["grantors" if r["side"] == "grantor" else "grantees"]
        for n in r.get("names") or ():
            if n and n not in names:
                names.append(n)
        for line in r.get("legal") or ():
            if line not in doc["legal"]:
                doc["legal"].append(line)
    return list(docs.values())


def adds_to(first: Mapping[str, Any], again: Mapping[str, Any]) -> bool:
    """Whether a second document of one number says something the first does not: another type
    or date, or a name the first lacks. (A plain repeat of it says nothing new.)"""
    return (again["code"], again["filed"]) != (first["code"], first["filed"]) or any(
        set(again[side]) - set(first[side]) for side in ("grantors", "grantees")
    )


def dropped(code: str | None, cfg: DayIndexConfig) -> bool:
    """A document never stored: an excluded key, or a key the config does not know whose own
    words say it is a vital, family, military, medical or criminal record, or a child-support
    or hospital / medical lien (never a wage lien)."""
    c = str(code or "")
    return c in cfg.excluded or (
        c not in cfg.codes and (ALWAYS_EXCLUDED.search(c) is not None or support_or_medical_lien(c))
    )


def with_last_day(fetched: Fetched, last: date) -> Fetched:
    """A fetched day of a vendor that reads a span at a time, with the span's last day in the
    body as `last`: a document dated inside the span is not a recorded_date_mismatch."""
    body = {**json.loads(fetched.content), "last": last.isoformat()}
    return replace(fetched, content=canonical_json(body))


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
    # What a lake build may leave for a later run instead of stopping (equity.lake.build): one
    # day the site cannot answer. A challenge, a 403 or any other 4xx still stops the build.
    skip_errors: ClassVar[tuple[type[Exception], ...]] = (SearchRefused, ServerFault)
    # The site's search includes its end date, so a day's answer holds the next day's documents
    # too: they are that day's to load.
    end_day_included: ClassVar[bool] = False
    # Whether _document links a document's `parcels`; False where the platform links its own.
    links_parcels: ClassVar[bool] = True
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
            fault = ServerFault if resp.status >= 500 else RuntimeError
            raise fault(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    @abstractmethod
    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """Every document recorded on `day` (all_pages False: the first page only)."""

    def _search_with_retry(self, day: date, all_pages: bool) -> DaySearch:
        """search() in a new session. A site now and then answers a good search with a page
        that holds no result count (a dropped session): that day is asked again in a fresh
        session after each of RETRY_WAITS_S, then the refusal stands. A challenge or an HTTP
        error is never retried here."""
        for wait in RETRY_WAITS_S:
            self.new_session()
            try:
                return self.search(day, all_pages=all_pages)
            except SearchRefused:
                self.client.sleep(wait)
        self.new_session()
        return self.search(day, all_pages=all_pages)

    def search_window(self, first: date, last: date) -> DaySearch:
        """Every document recorded from `first` through `last`, in one search."""
        raise NotImplementedError(f"{self.source_id}: {self.config.platform} reads single days")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); to: the window's last day (months_through); limit
        (fixtures): read only the first page and keep at most N documents of each code."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        # Vendors that span days their own way (ims_probate) read `to` in their search().
        last = request.params.get("to") if self.config.months_through else None
        limit = request.params.get("limit")
        if last is None:
            found = self._search_with_retry(day, all_pages=limit is None)
        else:
            self.new_session()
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
        if found.full_types is not None:
            body |= {k: getattr(found, k) for k in SPLIT_FIELDS if getattr(found, k) is not None}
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
            if d.get("parcels"):
                d["parcels"] = [f"{TEST_PARCEL}{i}" for i, _ in enumerate(d["parcels"], 1)]
        return canonical_json(data)

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        counts = {k: data[k] for k in ("day", "total", "unit", "read", "cap", "pages")}
        short = not data["partial"] and data["read"] < data["total"]
        capped = data["cap"] is not None and data["total"] >= data["cap"]
        if data.get("full_types") is not None:  # read type by type
            counts |= {k: data[k] for k in SPLIT_FIELDS if k in data}
            capped = bool(data["full_types"]) or not data.get("counted")
            if not data.get("counted"):
                counts["why"] = UNCOUNTED
        if short or capped:
            ctx = RecordContext(fetched, county, f"search-{data['day']}", "search", counts)
            yield ctx.source_record()
            for code, hit in (("search_rows_missing", short), ("search_capped", capped)):
                if hit:
                    yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                                   detail=counts)  # fmt: skip
        # A document once: by its key (the instrument uid's), which is its number unless the
        # site numbers per type or keys by book and page.
        first_day, last_day = self.searched(data)
        done: dict[str, Mapping[str, Any]] = {}
        for n, d in enumerate(self.stored_docs(data)):
            ident = str(d.get("key") or d["number"])
            filed = us_date(str(d["filed"] or ""))
            after = last_day + timedelta(days=1)
            if self.config.drops(d) or (self.end_day_included and filed == after):
                continue
            first = done.setdefault(ident, d)
            repeated = first is not d and adds_to(first, d)
            others = list(d.get("conflicts") or ()) if first is d else []
            wrong_day = (first is d and filed is not None and filed <= today
                         and not first_day <= filed <= last_day)  # fmt: skip
            if repeated or others or wrong_day:
                ctx = RecordContext(fetched, county, f"odd-{data['day']}-{n}", "recorder_document",
                                    dict(d))  # fmt: skip
                yield ctx.source_record()
                detail = {"number": ident, "searched": data["day"], "listed": str(filed)}
                if wrong_day:
                    yield ctx.fact("data_issue", issue_code="recorded_date_mismatch",
                                   target_table="instrument", detail=detail)  # fmt: skip
                if repeated or others:
                    kept, lost = first["code"], [d["code"]] if repeated else others
                    yield ctx.fact("data_issue", issue_code="number_repeated",
                                   target_table="instrument",
                                   detail={**detail, "kept": kept, "not_loaded": lost})  # fmt: skip
            if first is d:
                yield from self._document(fetched, today, d)

    def stored_docs(self, data: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        """The documents of a stored response. A site that files a later document under an
        earlier one's number overrides this to give it a key of its own."""
        docs: list[dict[str, Any]] = data["docs"]
        return docs

    def searched(self, data: Mapping[str, Any]) -> tuple[date, date]:
        """The first and last recording day the fetched body covers: its `day`, to its `last`
        (or `to`, months_through) where the vendor reads a span at a time."""
        last = data.get("last") or data.get("to") or data["day"]
        return date.fromisoformat(data["day"]), date.fromisoformat(last)

    @classmethod
    def record_id(cls, d: Mapping[str, Any]) -> str:
        """What the document's source record and party ids are built on: its number. A site
        that numbers per document type overrides this (two documents of one number)."""
        return str(d["number"]).strip()

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = str(d["number"]).strip()
        ident = self.record_id(d)
        ctx = RecordContext(fetched, cfg.county_fips, ident or "no-number",
                            "recorder_document", dict(d))  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": number, **detail})  # fmt: skip

        if d.get("detail_error"):
            # The document's own page failed: loaded from its result row, parties unread.
            yield issue("detail_page_unavailable", error=str(d["detail_error"]))

        recorded_on = us_date(str(d["filed"] or ""))
        code = str(d["code"] or "")
        if not number or not code or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", code=code, filed=d["filed"])
            return
        if d.get("rows_cut"):  # the site cut this document's own rows: parties, lots may lack
            yield issue("document_rows_cut", grantors=len(d["grantors"]),
                        grantees=len(d["grantees"]), legal=len(d["legal"]))  # fmt: skip
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        if d.get("detail_error"):
            # The document's own page failed: loaded from its result row, parties unread.
            yield issue("detail_page_unavailable", error=str(d["detail_error"]))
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
        # The county's own amount doc types where its config lists them (Clatsop, Greenwood),
        # else the defaults above.
        amount = money(d.get("amount"))
        priced = cfg.consideration_doc_types or PRICED_TYPES
        secured = cfg.amount_doc_types or SECURED_TYPES
        price = amount if spec.doc_type in priced else None
        principal = amount if spec.doc_type in secured else None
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
            amount_source=None if price is None and principal is None else "index",
            legal_desc_raw=" | ".join(legal) or None,
        )
        if spec.ref:
            # A document the index cites (Helion's References: a reconveyance's deed of
            # trust), by its number (or key) in this same index.
            for ref in dict.fromkeys(str(r).strip() for r in d.get("refs") or ()):
                # A later document filed under the original's own number ("later") cites it.
                if ref and ref != key and (ref != number or d.get("later")):
                    yield ctx.fact("instrument_ref", from_uid=uid, to_uid=f"{self.source_id}:{ref}",
                                   ref_type=spec.ref, scope_parcel_uid=None,
                                   method="index_xref")  # fmt: skip
        parcels = d.get("parcels") or () if self.links_parcels else ()
        for parcel in dict.fromkeys(str(p).strip() for p in parcels):
            # the state layer drops the zeros of an all-digit id and keeps a lettered one whole
            plain = cfg.parcel_strip_zeros and parcel.isdigit()
            local = parcel.lstrip("0") if plain else parcel
            if local:
                yield ctx.fact("instrument_parcel", instrument_uid=uid,
                               parcel_uid=f"{cfg.county_fips}-{local}", method="index_parcel_id",
                               evidence={"parcel_number": parcel})  # fmt: skip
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
            ident,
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
