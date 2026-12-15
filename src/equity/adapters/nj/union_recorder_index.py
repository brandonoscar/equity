"""Union County (NJ) Clerk: Public Land Records date-range search, one recording day per
partition.

The clerk's "Date Range Search" (config/recorders/nj.union.recorder_index.yaml) takes a
document type and a date range, no name. A partition is one recording day: one search per
configured document type (20); the site returns at most 100 rows a page, and a "Next" link is
followed (each further page counts as a search). Each result row is one document: its type, the
first grantor-side party, the recorded date, the first grantee-side party and the book/page (or
file number); the links carry the instrument number and the row's own type code. No block/lot,
municipality or amount.

The site's Terms of Use allow "up to 150 searches per hour and 500 searches per day" and deny
access beyond that. Every request to /UCPA/DateResults (a post, a further results page, a
retry) is counted as a search by SearchQuota before it is sent, against the limits in
config/sources.yaml (which may not exceed the terms): a minimum spacing between requests, an
hourly cap and a 24-hour cap kept in a ledger file across runs (data/work/<source_id>/
searches.log), so separate builds on one machine share the day's quota. A day is not started
unless all its searches fit; a search past a cap raises QuotaExceeded and makes no request.

Instruments are <dt>-<book>-<page> (instrument numbers and book series are per document type).
A search for one type can return rows of related labels (the Lis Pendens search also lists
"Lis Pendens Discharge"; UCC lists "UCC Initial"), so the doc_type comes from the row's own
document label and each party's role from its party-type label (Mortgagor, Dischargee,
Complainant ...), both mapped per searched type in the config; a label the config does not
know loads as OTHER / other with a data_issue. The row's first party is the grantor side (the
search lists by grantor) and the "first reverse party" the grantee side.

Source: https://clerk.ucnj.org/UCPA/DocIndex?s=date (robots.txt 404, re-checked 2026-12-11).
Terms: https://clerk.ucnj.org/UCPA/DocIndex?s=terms (quota above; the index is marked
"copyrighted ... All rights reserved", an owner question recorded in the config).
"""

from __future__ import annotations

import dataclasses
import html
import json
import re
import urllib.parse
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import stable_id

SOURCE_ID = "nj.union.recorder_index"
BASE = "https://clerk.ucnj.org/UCPA/"
FORM_URL = BASE + "DocIndex?s=date"
SEARCH_URL = BASE + "DateResults"
SEARCH_PATH = "/UCPA/DateResults"
CONFIG = "recorders/nj.union.recorder_index.yaml"
COUNTY = "34039"
# First recording day in the index ("June 1, 1977 through ...", home page 2026-12-10).
INDEX_START = date(1977, 6, 1)
# The Terms of Use: "You may perform up to 150 searches per hour and 500 searches per day."
TERMS_PER_HOUR = 150
TERMS_PER_DAY = 500
LEDGER = Path("data") / "work" / SOURCE_ID / "searches.log"
PII_FIELDS: tuple[str, ...] = ("name", "reverse_name")
# instrument_party.role values (schema V0019).
ROLES = frozenset({"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary",
                   "creditor", "debtor", "assignor", "assignee", "owner", "other"})  # fmt: skip
TIMED_OUT = "session has timed out"
RESULTS_MARK = "Search by Date Results"

_TABLE = re.compile(r"<TABLE\b[^>]*>(.*?)</TABLE>", re.S | re.I)
_CELL = re.compile(r"<TD\b[^>]*>(.*?)</TD>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_DETAILS = re.compile(r'NameDetails\?([^"\']*)["\']', re.I)
_VIEWER_IN = re.compile(r"Viewer\?[^\"']*?\bin=(\d+)", re.I)
_NEXT = re.compile(r"""href=['"](DateResults\?page=\d+[^'"]*)['"][^>]*>\s*Next\s*<""", re.I)
_DAY = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_BOOK_PAGE = re.compile(r"^(\d+)\s*/\s*(\d+)$")


class QuotaExceeded(RuntimeError):
    """One more search would pass the site's posted quota (or the configured share of it)."""


@dataclass(frozen=True)
class TypeSpec:
    """One searched document type (the form's dt value): the form's name for it, the doc_type
    of each document label its result rows carry, and the role of each party type they show
    (the first party is the grantor side, the "first reverse party" the grantee side)."""

    label: str
    docs: Mapping[str, str]
    parties: Mapping[str, str]


@dataclass(frozen=True)
class UnionConfig:
    first_day: date | None
    terms_approved: bool
    index_lag_days: int
    types: Mapping[str, TypeSpec]
    terms: Mapping[str, Any]
    min_interval_s: float
    max_searches_per_hour: int
    max_searches_per_day: int
    results_per_page: int
    max_pages_per_search: int

    def codes(self) -> list[str]:
        return sorted(self.types, key=int)


def parse_config(recorder: Mapping[str, Any], params: Mapping[str, Any]) -> UnionConfig:
    """The recorder config plus the source's politeness params, checked against the terms."""
    first = recorder.get("first_day")
    first_day = None if first is None else date.fromisoformat(str(first))
    if first_day is not None and first_day < INDEX_START:
        raise ValueError(f"first_day {first_day} is before the index starts ({INDEX_START})")
    types = {}
    for code, v in recorder["types"].items():
        if not str(code).isdigit():
            raise ValueError(f"document type code {code!r} is not the form's numeric dt value")
        spec = TypeSpec(
            str(v["label"]),
            {str(k): str(d) for k, d in v["docs"].items()},
            {str(k): str(r) for k, r in v["parties"].items()},
        )
        for doc, doc_type in spec.docs.items():
            if doc_type not in DOC_TYPES:
                raise ValueError(f"dt {code} {doc!r}: unknown doc_type {doc_type!r}")
        for party, role in spec.parties.items():
            if role not in ROLES:
                raise ValueError(f"dt {code} {party!r}: unknown party role {role!r}")
        types[str(code)] = spec
    cfg = UnionConfig(
        first_day=first_day,
        terms_approved=recorder.get("terms_approved", True) is True,
        index_lag_days=int(recorder["index_lag_days"]),
        types=types,
        terms=dict(recorder["terms"]),
        min_interval_s=float(params["min_interval_s"]),
        max_searches_per_hour=int(params["max_searches_per_hour"]),
        max_searches_per_day=int(params["max_searches_per_day"]),
        results_per_page=int(params["results_per_page"]),
        max_pages_per_search=int(params["max_pages_per_search"]),
    )
    # The terms are a ceiling the config may not raise.
    if not 0 < cfg.max_searches_per_hour <= TERMS_PER_HOUR:
        raise ValueError(f"max_searches_per_hour must be 1..{TERMS_PER_HOUR} (terms of use)")
    if not 0 < cfg.max_searches_per_day <= TERMS_PER_DAY:
        raise ValueError(f"max_searches_per_day must be 1..{TERMS_PER_DAY} (terms of use)")
    if cfg.min_interval_s < 3600 / TERMS_PER_HOUR:
        raise ValueError(f"min_interval_s must be at least {3600 / TERMS_PER_HOUR:g} s")
    if cfg.results_per_page < 1 or cfg.max_pages_per_search < 1:
        raise ValueError("results_per_page and max_pages_per_search must be positive")
    return cfg


@cache
def load_config() -> UnionConfig:
    import yaml

    recorder = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return parse_config(recorder, source_params(SOURCE_ID))


@dataclass
class SearchQuota:
    """Counts searches in the last hour and the last 24 hours and refuses one past a cap.

    The 24-hour window is rolling, so no calendar day (as the site may count it) can hold more
    than per_day. With a ledger file, the searches of earlier runs on this machine count too
    (one line per search: ISO time, then what was requested); without one (tests), only this
    run's. The count is the larger of the two, so deleting the ledger mid-run does not reset
    the run's own count."""

    per_hour: int
    per_day: int
    ledger: Path | None = None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _mine: list[datetime] = field(default_factory=list)

    def _logged(self) -> list[datetime]:
        if self.ledger is None or not self.ledger.exists():
            return []
        out = []
        for line in self.ledger.read_text(encoding="utf-8").splitlines():
            try:
                out.append(datetime.fromisoformat(line.split(" ", 1)[0]))
            except ValueError:
                continue
        return out

    def used(self) -> tuple[int, int]:
        """(searches in the last hour, searches in the last 24 hours)."""
        now = self.now()
        counts = []
        for window in (timedelta(hours=1), timedelta(days=1)):
            counts.append(
                max(
                    sum(1 for t in self._logged() if now - t < window),
                    sum(1 for t in self._mine if now - t < window),
                )
            )
        return counts[0], counts[1]

    def remaining(self) -> int:
        """Searches left in the 24-hour window."""
        return max(0, self.per_day - self.used()[1])

    def require(self, n: int) -> None:
        """Refuse to start work that needs n searches when fewer are left today."""
        left = self.remaining()
        if left < n:
            raise QuotaExceeded(
                f"{SOURCE_ID}: {n} searches needed, {left} left of {self.per_day} in 24 hours"
            )

    def take(self, what: str) -> None:
        """Count one search, or raise QuotaExceeded (nothing is sent) past either cap."""
        hour, day = self.used()
        if day >= self.per_day:
            raise QuotaExceeded(f"{SOURCE_ID}: {day} searches in 24 hours (cap {self.per_day})")
        if hour >= self.per_hour:
            raise QuotaExceeded(f"{SOURCE_ID}: {hour} searches in an hour (cap {self.per_hour})")
        at = self.now()
        self._mine.append(at)
        if self.ledger is not None:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            recent = [t for t in self._logged() if at - t < timedelta(days=1)]
            if len(recent) * 4 < len(self._logged()):  # keep the file short
                self.ledger.write_text(
                    "".join(f"{t.isoformat()} -\n" for t in recent), encoding="utf-8"
                )
            with self.ledger.open("a", encoding="utf-8") as fh:
                fh.write(f"{at.isoformat()} {what}\n")


def is_search(url: str) -> bool:
    return urllib.parse.urlsplit(url).path == SEARCH_PATH


def guarded(client: PoliteClient, quota: SearchQuota) -> PoliteClient:
    """A copy of `client` whose transports count every request to the search endpoint against
    `quota` before sending it (retries included: each is another request)."""
    get, post = client.transport, client.post_transport

    def guarded_get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if is_search(url):
            quota.take(url)
        return get(url, headers, timeout)

    def guarded_post(
        url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        if is_search(url):
            quota.take(f"{url} {body.decode('ascii', errors='replace')}")
        return post(url, headers, body, timeout)

    return dataclasses.replace(client, transport=guarded_get, post_transport=guarded_post)


def search_fields(code: str, day: date, rpp: int) -> dict[str, str]:
    """The date form's fields for one document type and one recording day."""
    mdy = day.strftime("%m/%d/%Y")
    return {"dt": code, "from": mdy, "to": mdy, "rpp": str(rpp), "pOpt": "1"}


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def parse_results(page: str) -> tuple[list[dict[str, str]], int]:
    """(rows, row tables that did not parse) of one results page. A row is one table of eight
    cells: type, party type, name, recorded date, links; reverse party type, reverse name,
    book/page."""
    rows: list[dict[str, str]] = []
    bad = 0
    for block in _TABLE.findall(page):
        cells = _CELL.findall(block)
        is_row = len(cells) == 8 and _DAY.match(_text(cells[3])) is not None
        if not is_row:
            bad += "NameDetails?" in block
            continue
        link = _DETAILS.search(block)
        query = urllib.parse.parse_qs(html.unescape(link.group(1))) if link else {}
        viewer = _VIEWER_IN.search(block)
        instrument = (query.get("im") or [""])[0] or (viewer.group(1) if viewer else "")
        rows.append(
            {
                "doc": _text(cells[0]),
                "party_type": _text(cells[1]),
                "name": _text(cells[2]),
                "recorded": _text(cells[3]),
                "reverse_type": _text(cells[5]),
                "reverse_name": _text(cells[6]),
                "book_page": _text(cells[7]),
                "instrument": instrument,
                "dt": (query.get("dt") or [""])[0],
            }
        )
    return rows, bad


def next_page(page: str) -> str | None:
    """The "Next" link of a results page (relative), or None on the last page."""
    m = _NEXT.search(page)
    return html.unescape(m.group(1)) if m else None


def us_date(value: str) -> date | None:
    m = _DAY.match(value)
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def book_page(value: str) -> tuple[str, str] | None:
    """'15887/1' -> ('15887', '1'); a file number or blank -> None."""
    m = _BOOK_PAGE.match(value.strip())
    return None if m is None else (m.group(1), m.group(2))


def instrument_key(code: str, row: Mapping[str, str]) -> str | None:
    """'<dt>-<book>-<page>', else '<dt>-<instrument number>', else '<dt>-<file number>'."""
    bp = book_page(row["book_page"])
    if bp is not None:
        return f"{code}-{bp[0]}-{bp[1]}"
    for value in (row["instrument"], row["book_page"]):
        token = re.sub(r"[^0-9A-Za-z.]+", "_", value.strip()).strip("_")
        if token:
            return f"{code}-{token}"
    return None


def prior_business_day(day: date) -> date:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


class UnionRecorderIndex(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(
        self, client: PoliteClient | None = None, quota: SearchQuota | None = None
    ) -> None:
        cfg = self.config = load_config()
        if client is None:
            t = CookieTransport()  # the search needs the form page's JSESSIONID cookie
            client = PoliteClient(
                min_interval_s=cfg.min_interval_s,
                timeout_s=120.0,
                retries=2,
                backoff_s=60.0,
                transport=t.get,
                post_transport=t.post,
            )
        if quota is None:
            quota = SearchQuota(
                cfg.max_searches_per_hour, cfg.max_searches_per_day, LEDGER, client.now
            )
        self.quota = quota
        self.client = guarded(client, quota)
        self._session = False

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": FORM_URL,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per weekday, first_day through the weekday index_lag_days ago."""
        cfg = self.config
        if not cfg.terms_approved:
            raise RuntimeError(
                f"{self.source_id}: terms_approved is not set in config/{CONFIG} (owner decision "
                "pending: the index's copyright notice, see the TODO above its terms)"
            )
        if cfg.first_day is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{CONFIG} (owner decision: "
                "how far back to load); build chosen days with params day=YYYY-MM-DD"
            )
        today = self.client.now().astimezone(UTC).date()
        last = prior_business_day(today - timedelta(days=cfg.index_lag_days))
        day = cfg.first_day
        while day <= last:
            if day.weekday() < 5:  # the clerk records on business days only
                yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def _open_session(self) -> None:
        resp = self.client.get(FORM_URL)
        page = resp.content.decode("latin-1")
        if resp.status != 200 or "DateResults" not in page:
            raise RuntimeError(f"HTTP {resp.status}: no date search form at {FORM_URL}")
        self._session = True

    @staticmethod
    def _results(status: int, page: str, what: str) -> str:
        if status != 200 or RESULTS_MARK not in page:
            raise RuntimeError(f"unexpected answer (HTTP {status}) to {what}: {page[:200]!r}")
        return page

    def _post(self, fields: Mapping[str, str]) -> str:
        """Post one search (the 303 to its first results page is followed): the page."""
        if not self._session:
            self._open_session()
        resp = self.client.post_form(SEARCH_URL, fields)
        page = resp.content.decode("latin-1")
        if TIMED_OUT in page:  # the session expired: a new one, then one more try
            self._open_session()
            resp = self.client.post_form(SEARCH_URL, fields)
            page = resp.content.decode("latin-1")
        return self._results(resp.status, page, f"search {dict(fields)}")

    def _search(self, code: str, day: date, limit: int | None) -> dict[str, Any]:
        cfg = self.config
        page = self._post(search_fields(code, day, cfg.results_per_page))
        rows, bad = parse_results(page)
        pages = 1
        nxt = next_page(page)
        while nxt is not None and limit is None and pages < cfg.max_pages_per_search:
            url = urllib.parse.urljoin(SEARCH_URL, nxt)
            resp = self.client.get(url)
            page = self._results(resp.status, resp.content.decode("latin-1"), url)
            more, more_bad = parse_results(page)
            rows, bad, pages = rows + more, bad + more_bad, pages + 1
            nxt = next_page(page)
        if limit is not None:
            rows = rows[:limit]
        return {
            "dt": code,
            "label": cfg.types[code].label,
            "pages": pages,
            "more_pages": nxt is not None and limit is None,
            "unparsed": bad,
            "rows": rows,
        }

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep the first N rows of each type and
        read no further pages."""
        day = date.fromisoformat(request.params["day"])
        if day < INDEX_START:
            raise ValueError(f"{day} is before the index starts ({INDEX_START})")
        limit = int(request.params["limit"]) if "limit" in request.params else None
        codes = self.config.codes()
        self.quota.require(len(codes))  # a day is fetched whole or not at all
        searches = [self._search(code, day, limit) for code in codes]
        body = {"day": day.isoformat(), "searches": searches}
        return Fetched(
            source_id=self.source_id,
            request=f"{SEARCH_URL}?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Party names become pseudonyms (entity suffixes kept)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for s in data["searches"]:
            for row in s["rows"]:
                for col in PII_FIELDS:
                    if row.get(col):
                        row[col] = pseudonym("name", row[col])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        docs: dict[str, tuple[str, list[dict[str, str]]]] = {}
        for s in data["searches"]:
            if s.get("more_pages") or s.get("unparsed"):
                yield from self._search_issues(fetched, data["day"], s)
            for i, row in enumerate(s["rows"]):
                key = instrument_key(s["dt"], row)
                if key is not None:  # a document listed twice (one row per party) is one
                    docs.setdefault(key, (s["dt"], []))[1].append(row)
                    continue
                ctx = RecordContext(
                    fetched, COUNTY, f"{data['day']}:{s['dt']}:row{i}", "date_search_row", row
                )
                yield ctx.source_record()
                yield ctx.fact(
                    "data_issue",
                    issue_code="no_book_page_or_number",
                    target_table="instrument",
                    detail={"day": data["day"], "dt": s["dt"], "row": i},
                )
        for key in sorted(docs):
            code, rows = docs[key]
            yield from self._document(fetched, today, key, code, rows)

    @staticmethod
    def _search_issues(fetched: Fetched, day: str, s: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        ctx = RecordContext(
            fetched,
            COUNTY,
            f"{day}:{s['dt']}",
            "date_search",
            {k: s[k] for k in ("dt", "label", "pages", "more_pages", "unparsed")},
        )
        yield ctx.source_record()
        detail = {"day": day, "dt": s["dt"], "pages": s["pages"]}
        if s.get("more_pages"):
            yield ctx.fact(
                "data_issue",
                issue_code="search_more_pages_not_read",
                target_table="instrument",
                detail=detail,
            )
        if s.get("unparsed"):
            yield ctx.fact(
                "data_issue",
                issue_code="unparsed_result_rows",
                target_table="instrument",
                detail={**detail, "rows": s["unparsed"]},
            )

    def _document(
        self, fetched: Fetched, today: date, key: str, code: str, rows: list[dict[str, str]]
    ) -> Iterator[NormalizedRow]:
        first = rows[0]
        ctx = RecordContext(fetched, COUNTY, key, "date_search_document", rows)
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=issue_code,
                target_table="instrument",
                detail={"instrument": key, **detail},
            )

        recorded_on = us_date(first["recorded"])
        if recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", recorded=first["recorded"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = self.config.types.get(code)
        doc = first["doc"]
        doc_type = None if spec is None else spec.docs.get(doc)
        if doc_type is None:  # a label the config does not know: kept raw, typed OTHER
            yield issue("unknown_doc_code", dt=code, doc=doc)
            doc_type = "OTHER"
        roles = {} if spec is None else spec.parties
        bp = book_page(first["book_page"])
        number = first["instrument"] or (None if bp else first["book_page"] or None)
        uid = f"{self.source_id}:{key}"
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            # Each searched type has its own book series (deed books, mortgage books ...).
            book_type=(spec.label if spec else code) if bp else None,
            book=bp[0] if bp else None,
            page=bp[1] if bp else None,
            doc_type_raw=doc or (spec.label if spec else code),
            doc_type=doc_type,
            recorded_on=recorded_on,
            # Instrument numbers run in recording order within a document type.
            recorded_seq=int(first["instrument"]) if first["instrument"].isdigit() else None,
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=None,
        )
        seqs: dict[str, int] = {}
        seen: set[tuple[str, str, str]] = set()
        for row in rows:
            for side, label, name in (
                ("grantor", row["party_type"], " ".join(row["name"].split())),
                ("grantee", row["reverse_type"], " ".join(row["reverse_name"].split())),
            ):
                if not name or (side, label, name) in seen:
                    continue
                seen.add((side, label, name))
                role = roles.get(label)
                if role is None:
                    yield issue("unknown_party_type", dt=code, doc=doc, party_type=label)
                    role = "other"
                seqs[role] = seqs.get(role, 0) + 1
                nc = classify(name)
                party_id = stable_id(self.source_id, key, side, clean(name))
                yield ctx.fact(
                    "party",
                    party_id=party_id,
                    raw_name=name,
                    party_kind=nc.party_kind,
                    org_form=nc.org_form,
                    org_name_norm=nc.org_name_norm,
                    address_id=None,
                )
                yield ctx.fact(
                    "instrument_party",
                    instrument_uid=uid,
                    party_id=party_id,
                    role=role,
                    seq=seqs[role],
                )

    def health(self) -> HealthReport:
        """One deed search for the weekday ten days ago (one search of the day's quota)."""
        now = self.client.now()
        day = prior_business_day(now.astimezone(UTC).date() - timedelta(days=10))
        try:
            found = self._search("1", day, limit=None)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        rows = found["rows"]
        ok = bool(rows) and not found["unparsed"] and all(us_date(r["recorded"]) for r in rows)
        return HealthReport(
            self.source_id,
            ok,
            now,
            f"deeds {day}: {len(rows)} rows" if ok else "unexpected results page",
            tuple(sorted(rows[0])) if rows else (),
        )
