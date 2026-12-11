"""Hamilton County (OH) Recorder: the Acclaim "Record Date" index, one recording day a partition.

Harris Recording Solutions Acclaim (config/recorders/oh.hamilton.recorder_index.yaml), as a
guest, no login. One day is a form postback and then the results grid:

    GET  Search/SearchTypeRecordDate   the form, read once per adapter: whether its reCAPTCHA
                                       branch is on, and the "Released through date"
    POST Search/SearchTypeRecordDate   Date=MM/DD/YYYY (the session cookie keeps the search)
    POST Search/GetSearchResults       Kendo grid JSON, sorted by instrument number, 500 rows
                                       a page: {"Data": [...], "Total": N}

Each grid row is one index entry: instrument number (2026-0096446), recording date,
book/page, document type description, the first Party 1 and first Party 2 name, the
Auditor's parcel number (591-0025-0068-00, mostly on deeds) and a legal description or "8th
Series" book/page. Entries sharing an instrument number are one document (a registered-land
entry beside the unregistered one, a second party, a VOID entry). No amounts, no addresses,
no link from a release to the mortgage it releases. The fetched body keeps those fields
only; documents of excluded types (child-support liens, vital and family records) are
dropped before anything is stored.

reCAPTCHA v3 is loaded on the page but switched off for this search type. If a page ever
switches it on or asks for a CAPTCHA, fetch() raises CaptchaRequired and the build stops: a
CAPTCHA is never attempted.

Parcel numbers BBB-PPPP-NNNN-00 are the CAGIS PARCELID 0BBBPPPPNNNN that
oh.hamilton.delinquent_taxes and oh.cincinnati.* key Hamilton parcels by (parcel_uid
39061-0BBBPPPPNNNN).

Source: https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/ (no robots.txt on the
host, re-read 2026-12-10; the Recorder's main site disallows only its old /hcro-pdi/
search; whether that carries over is the config's TODO(Brandon)). first_day 2016-12-11: the
owner's 10 years (2026-12-11).
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, doc_types
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

BASE = "https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/"
SEARCH_URL = BASE + "Search/SearchTypeRecordDate"
GRID_URL = BASE + "Search/GetSearchResults"
CONFIG = "recorders/oh.hamilton.recorder_index.yaml"
COUNTY = "39061"
# Fields replaced with pseudonyms when recording fixtures (the repo is public).
PII_FIELDS: tuple[str, ...] = ("party1", "party2")
# The grid's own field names: the health check's shape.
GRID_FIELDS = ("BookPage", "Comments2", "DirectName", "DocLegalDescription",
               "DocTypeDescription", "IndirectName", "InstrumentNumber", "ParcelNumber",
               "RecordDate", "Series8Data", "TransactionItemId", "U")  # fmt: skip
# Sample day used by health(): a weekday with every common type (363 documents).
HEALTH_DAY = date(2026, 12, 1)

# The search button's handler: 'if (false === true) { grecaptcha.execute(); }' while the
# captcha is off for the search type.
_CAPTCHA_SWITCH = re.compile(
    r"if\s*\(\s*(\w+)\s*===\s*true\s*\)\s*\{\s*grecaptcha\.execute\(\s*\)", re.I
)
# A page that asks for a CAPTCHA outright (a v2 widget or a refusal message).
_CAPTCHA_ASK = re.compile(
    r"class=[\"'][^\"']*\bg-recaptcha\b|"
    r"(?:re)?captcha\s+(?:is\s+)?(?:required|invalid|failed|verification\s+failed)|"
    r"verify\s+(?:that\s+)?you\s+are\s+(?:a\s+)?human",
    re.I,
)
_RELEASED = re.compile(r"Released through date:\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I)
_TAG = re.compile(r"<[^>]+>")
# 2026-0096446 since about 2007; 05-0086920 (two-digit year) on older days.
_INSTRUMENT = re.compile(r"^(?:\d{2}|\d{4})-(\d+)$")
# Registered-land documents carry this after the type ("DEED (RL)", "SATISFACTIONS ON
# SEPARATE INSTRUMENT (RL) (RL)"): looked up with and without it.
RL_SUFFIX = " (RL)"
# Party names that are index markers, not parties ("VOID" on a voided second entry).
PLACEHOLDER_NAMES = frozenset({"VOID"})


class CaptchaRequired(RuntimeError):
    """The site asks for a CAPTCHA (or has switched its CAPTCHA on): stop, never attempt it."""


@dataclass(frozen=True)
class DocSpec:
    doc_type: str
    party1: str
    party2: str


OTHER = DocSpec("OTHER", "other", "other")


@dataclass(frozen=True)
class HamiltonConfig:
    types: Mapping[str, DocSpec]
    other_types: frozenset[str]
    exclude_types: frozenset[str]
    first_day: date | None
    min_interval_s: float
    index_lag_days: int
    page_size: int
    parcel_pattern: re.Pattern[str]
    # doc_types.yaml parcel_specific_doc_types: one without a parcel number is a data_issue.
    parcel_specific: frozenset[str]
    terms: Mapping[str, Any]

    def spec(self, description: str) -> DocSpec | None:
        """The mapping of a grid description; OTHER for a known type kept as other; None for
        a type the config does not know."""
        for key in type_keys(description):
            if key in self.types:
                return self.types[key]
            if key in self.other_types:
                return OTHER
        return None

    def excluded(self, description: str) -> bool:
        return any(key in self.exclude_types for key in type_keys(description))


def type_key(description: str) -> str:
    """'DEED\\tWITH  unregistered ' -> 'DEED WITH UNREGISTERED' (the config's keys)."""
    return " ".join(str(description).split()).upper()


def type_keys(description: str) -> tuple[str, ...]:
    """The config keys a grid description is looked up under: itself, then without a
    trailing registered-land ' (RL)' ('DIVORCE DECREE (RL)' is a DIVORCE DECREE)."""
    key = type_key(description)
    if key.endswith(RL_SUFFIX):
        return key, key.removesuffix(RL_SUFFIX).strip()
    return (key,)


@cache
def load_config() -> HamiltonConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    first = d.get("first_day")
    return HamiltonConfig(
        types={
            type_key(k): DocSpec(str(v["doc_type"]), str(v["party1"]), str(v["party2"]))
            for k, v in d["types"].items()
        },
        other_types=frozenset(type_key(t) for t in d["other_types"]),
        exclude_types=frozenset(type_key(t) for t in d["exclude_types"]),
        first_day=None if first is None else date.fromisoformat(str(first)),
        min_interval_s=float(d["min_interval_s"]),
        index_lag_days=int(d["index_lag_days"]),
        page_size=int(d["page_size"]),
        parcel_pattern=re.compile(str(d["parcel_pattern"])),
        parcel_specific=frozenset(doc_types().parcel_specific),
        terms=d["terms"],
    )


def captcha_required(page: str) -> bool:
    """True when the page switches its reCAPTCHA on for the search, or asks for one."""
    if _CAPTCHA_ASK.search(page):
        return True
    m = _CAPTCHA_SWITCH.search(page)
    if m is None:
        # No recognizable switch: a page that would still execute a CAPTCHA counts as on.
        return "grecaptcha.execute" in page
    return m.group(1).lower() != "false"


def released_through(page: str) -> date | None:
    """The form's 'Released through date: 12/09/2026', or None when it is not shown."""
    m = _RELEASED.search(page)
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def legal_text(cell: str | None) -> str:
    """The legal description shown in the grid cell (a link whose text is the description);
    '' when the cell is empty, says NO LEGAL, or links to an 8th Series book/page instead."""
    if not cell or "DisplaySeries8Image" in cell:
        return ""
    text = _text(cell)
    return "" if text.upper().startswith("NO LEGAL") else text


def grid_row(raw: Mapping[str, Any]) -> dict[str, Any]:
    """The fields kept from one grid row (names, parcel, legal, book/page, type, dates)."""

    def s(key: str) -> str:
        v = raw.get(key)
        return "" if v is None else " ".join(str(v).split())

    series8 = s("Series8Data").split("|", 1)[0].strip()
    item = raw.get("TransactionItemId")
    return {
        "instrument": s("InstrumentNumber"),
        "recorded": s("RecordDate"),
        "book_page": s("BookPage"),
        "doc_type": s("DocTypeDescription"),
        "party1": s("DirectName"),
        "party2": s("IndirectName"),
        "parcel": s("ParcelNumber"),
        "legal": legal_text(raw.get("DocLegalDescription")),
        "series8": series8,
        "unverified": s("U").upper() == "U",
        "status": s("Comments2"),
        "item_id": item if isinstance(item, int) else None,
    }


def parse_grid(content: bytes | str) -> tuple[int, list[dict[str, Any]]]:
    """(Total, kept rows) of one GetSearchResults page. A page that is not the grid's JSON,
    or reports Errors, raises; one that asks for a CAPTCHA raises CaptchaRequired."""
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    try:
        data = json.loads(text)
    except ValueError:
        if captcha_required(text):
            raise CaptchaRequired("the results grid asks for a CAPTCHA") from None
        raise RuntimeError(f"results grid is not JSON: {text[:120]!r}") from None
    if not isinstance(data, dict) or not isinstance(data.get("Data"), list):
        raise RuntimeError(f"unexpected results grid: {text[:120]!r}")
    if data.get("Errors"):
        errors = json.dumps(data["Errors"])
        if captcha_required(errors) or "captcha" in errors.lower():
            raise CaptchaRequired(f"the results grid asks for a CAPTCHA: {errors[:200]}")
        raise RuntimeError(f"results grid errors: {errors[:200]}")
    total = data.get("Total")
    if not isinstance(total, int):
        raise RuntimeError(f"results grid has no Total: {text[:120]!r}")
    return total, [grid_row(r) for r in data["Data"] if isinstance(r, dict)]


def record_day(value: str) -> date | None:
    """'2026/12/01' (the grid's RecordDate) -> date; a time after it is ignored."""
    parts = value.split(" ", 1)[0].split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        if len(parts[0]) == 4:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def parcel_uid(number: str, pattern: re.Pattern[str]) -> str | None:
    """'591-0025-0068-00' -> '39061-059100250068' (the CAGIS PARCELID); None for any other
    shape (another suffix, a consolidation note, a short old number)."""
    m = pattern.match(number.strip().upper())
    if m is None:
        return None
    book, page, parcel = m.groups()
    return f"{COUNTY}-0{book}{page}{parcel}"


def no_parcel(number: str) -> bool:
    """A blank or all-zero Auditor number ('000-0000-0000-00') names no parcel."""
    return not number.strip("0- ")


def book_page(value: str) -> tuple[str | None, str | None]:
    """'15802/1' -> ('15802', '1'); anything without both parts -> (None, None)."""
    book, sep, page = value.rpartition("/")
    if not sep or not book.strip() or not page.strip():
        return None, None
    return book.strip(), page.strip()


def recorded_seq(instrument: str, recorded_on: date) -> int | None:
    """Instrument numbers (2026-0096446, 05-0086920) run in recording order within a year."""
    m = _INSTRUMENT.match(instrument)
    return None if m is None else recorded_on.year * 10_000_000 + int(m.group(1))


def doc_key(r: Mapping[str, Any]) -> str:
    """A document's key: its instrument number, or Acclaim's item id for the documents (old
    plats) that have none ('item-14344763'); '' when it has neither."""
    if r.get("instrument"):
        return str(r["instrument"])
    return f"item-{r['item_id']}" if r.get("item_id") is not None else ""


def row_id(r: Mapping[str, Any]) -> str:
    """One grid row (index entry): Acclaim's item id, else the row itself."""
    item = r.get("item_id")
    return f"item-{item}" if item is not None else json.dumps(r, sort_keys=True)


def documents(rows: Iterable[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Grid rows grouped into documents, in grid order: rows sharing a doc_key are entries of
    one document; a row with no key is a document of its own."""
    out: list[list[dict[str, Any]]] = []
    by_key: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = doc_key(r)
        if not key:
            out.append([r])
        elif key in by_key:
            by_key[key].append(r)
        else:
            by_key[key] = [r]
            out.append(by_key[key])
    return out


def instrument_uid(key: str) -> str:
    return f"{HamiltonRecorderIndex.source_id}:{key}"


class HamiltonRecorderIndex(Adapter):
    source_id: ClassVar[str] = "oh.hamilton.recorder_index"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            t = CookieTransport()  # one session: the form POST holds the day the grid reads
            client = PoliteClient(
                min_interval_s=self.config.min_interval_s,
                timeout_s=120.0,
                retries=3,
                backoff_s=10.0,
                transport=t.get,
                post_transport=t.post,
            )
        self.client = client
        self._form: str | None = None

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": SEARCH_URL,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per calendar day, first_day through index_lag_days ago."""
        first = self.config.first_day
        if first is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{CONFIG} (owner decision: "
                "how far back to load); build chosen days with params day=YYYY-MM-DD"
            )
        last = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        day = first
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def _checked(self, page: str, what: str) -> str:
        if captcha_required(page):
            raise CaptchaRequired(
                f"{self.source_id}: {what} asks for a CAPTCHA; stopping (never attempted)"
            )
        return page

    def _search_form(self) -> str:
        """The Record Date form, read once per adapter (it carries the CAPTCHA switch)."""
        if self._form is None:
            resp = self.client.get(SEARCH_URL)
            page = resp.content.decode("utf-8", errors="replace")
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status} from {SEARCH_URL}")
            self._form = self._checked(page, "the Record Date form")
        return self._form

    def _post(self, url: str, fields: Mapping[str, str]) -> str:
        resp = self.client.post_form(url, fields)
        page = resp.content.decode("utf-8", errors="replace")
        if resp.status != 200:
            self._checked(page, f"HTTP {resp.status} from {url}")
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return page

    def _search(self, day: date) -> None:
        """Submit the form for one day; the results page must hold the grid."""
        fields = {"Date": day.strftime("%m/%d/%Y"), "IsRegisteredLand": "false"}
        page = self._post(SEARCH_URL, fields)
        self._checked(page, f"the Record Date search for {day}")
        if "SearchResultGrid" not in page:
            raise RuntimeError(f"{self.source_id}: no results grid for {day}")

    def _grid(self, page_no: int, page_size: int) -> tuple[int, list[dict[str, Any]]]:
        fields = {
            "sort": "InstrumentNumber-asc",
            "page": str(page_no),
            "pageSize": str(page_size),
            "group": "",
            "filter": "",
            "isFromDocDetail": "false",
        }
        return parse_grid(self._post(GRID_URL, fields))

    def _day_rows(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        """Every grid row of one day, page by page; (Total, rows)."""
        size = self.config.page_size
        self._search(day)
        total, rows = self._grid(1, size)
        pages = -(-total // size)
        for page_no in range(2, pages + 1):
            again, more = self._grid(page_no, size)
            if again != total:
                raise RuntimeError(f"{self.source_id}: {day} total changed while paging")
            rows.extend(more)
        for r in rows:
            on = record_day(r["recorded"])
            if on is not None and on != day:
                raise RuntimeError(f"{self.source_id}: the grid for {day} holds a row of {on}")
        return total, rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N rows of each type."""
        day = date.fromisoformat(request.params["day"])
        released = released_through(self._search_form())
        if released is not None and day > released:
            raise RuntimeError(
                f"{self.source_id}: {day} is after the released-through date {released}"
            )
        total, rows = self._day_rows(day)
        unique = list({row_id(r): r for r in rows}.values())
        docs = documents(unique)
        kept = [d for d in docs if not self._excluded(d)]
        excluded = len(docs) - len(kept)
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            limited = []
            for d in kept:
                seen[type_key(d[0]["doc_type"])] += 1
                if seen[type_key(d[0]["doc_type"])] <= int(limit):
                    limited.append(d)
            kept = limited
        body = {
            "day": day.isoformat(),
            "released_through": None if released is None else released.isoformat(),
            "total": total,
            "missing": max(total - len(unique), 0),
            "excluded": excluded,
            "rows": [r for d in kept for r in d],
        }
        return Fetched(
            source_id=self.source_id,
            request=f"{SEARCH_URL}?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def _excluded(self, doc: Sequence[Mapping[str, Any]]) -> bool:
        """A document is dropped when any of its entries has an excluded type."""
        return any(self.config.excluded(r["doc_type"]) for r in doc)

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Party names become pseudonyms; a legal description becomes a test lot (it can
        locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for col in PII_FIELDS:
                if r.get(col) and r[col].upper() not in PLACEHOLDER_NAMES:
                    r[col] = pseudonym("name", r[col])
            if r.get("legal") and not r["legal"].upper().startswith("NO LEGAL"):
                r["legal"] = "LOT 1 TEST SUBDIVISION"
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        if data.get("missing"):
            ctx = RecordContext(
                fetched,
                COUNTY,
                f"day-{data['day']}",
                "record_date_search",
                {k: data[k] for k in ("day", "total", "missing")},
            )
            yield ctx.source_record()
            yield ctx.fact(
                "data_issue",
                issue_code="day_rows_missing",
                target_table="instrument",
                detail={"day": data["day"], "total": data["total"], "missing": data["missing"]},
            )
        unique = list({row_id(r): r for r in data["rows"]}.values())
        for doc in documents(unique):
            if not self._excluded(doc):
                yield from self._document(fetched, today, data["day"], doc)

    def _document(
        self, fetched: Fetched, today: date, day: str, doc: Sequence[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        """One document from its index entries (usually one; the first gives the type,
        dates and book/page, every entry its parties and parcel)."""
        cfg = self.config
        r = doc[0]
        inst = r["instrument"]
        key = doc_key(r)
        record_key = key or f"{day}:{stable_id(canonical_json(r).decode())[:16]}"
        ctx = RecordContext(fetched, COUNTY, record_key, "recorder_document", list(doc))
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=code,
                target_table=table,
                detail={"instrument": inst or key, **detail},
            )

        recorded_on = record_day(r["recorded"])
        book, page = book_page(r["book_page"])
        if not r["doc_type"] or recorded_on is None:
            yield issue(
                "missing_doc_type_or_recorded_date",
                "instrument",
                doc_type=r["doc_type"],
                recorded=r["recorded"],
            )
            return
        if not key or not (inst or (book and page)):
            yield issue("missing_instrument_number", "instrument", book_page=r["book_page"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", "instrument", recorded=str(recorded_on))
            return
        spec = cfg.spec(r["doc_type"])
        if spec is None:
            yield issue("unknown_doc_code", "instrument", doc_type=r["doc_type"])
            spec = OTHER
        mapped = {(s or OTHER).doc_type for s in (cfg.spec(e["doc_type"]) for e in doc)}
        if len(mapped) > 1:
            yield issue(
                "conflicting_doc_types", "instrument", doc_types=[e["doc_type"] for e in doc]
            )
        if any(e.get("unverified") for e in doc):
            yield issue("index_unverified", "instrument")
        legals = [e["legal"] for e in doc if e["legal"]]
        series8 = [e["series8"] for e in doc if e["series8"]]
        legal = legals[0] if legals else (f"8TH SERIES {series8[0]}" if series8 else None)
        uid = instrument_uid(key)
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=inst or None,
            book_type=None,
            book=book,
            page=page,
            doc_type_raw=r["doc_type"],
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            recorded_seq=recorded_seq(inst, recorded_on),
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=legal,
        )
        seen: dict[str, set[str]] = defaultdict(set)
        for side, role, name in (
            (side, role, e[side])
            for e in doc
            for side, role in (("party1", spec.party1), ("party2", spec.party2))
        ):
            if not name or name.upper() in PLACEHOLDER_NAMES or clean(name) in seen[role]:
                continue
            seen[role].add(clean(name))
            nc = classify(name)
            party_id = stable_id(self.source_id, key, side, role, clean(name))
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
                seq=len(seen[role]),
            )
        numbers = list(dict.fromkeys(e["parcel"] for e in doc if not no_parcel(e["parcel"])))
        parcels = {n: parcel_uid(n, cfg.parcel_pattern) for n in numbers}
        unparsable = [n for n, puid in parcels.items() if puid is None]
        if unparsable:
            yield issue("unparsable_parcel_number", "instrument_parcel", parcels=unparsable)
        for number, puid in parcels.items():
            if puid is not None:
                yield ctx.fact(
                    "instrument_parcel",
                    instrument_uid=uid,
                    parcel_uid=puid,
                    method="index_parcel_id",
                    evidence={"auditor_number": number},
                )
        if not numbers and spec.doc_type in cfg.parcel_specific:
            yield issue("no_parcel_number", "instrument_parcel", doc_type=r["doc_type"])

    def health(self) -> HealthReport:
        now = self.client.now()
        try:
            form = self._search_form()
            self._search(HEALTH_DAY)
            total, rows = self._grid(1, 10)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = total > 100 and bool(rows) and all(record_day(r["recorded"]) for r in rows)
        released = released_through(form)
        return HealthReport(
            self.source_id,
            ok,
            now,
            f"{HEALTH_DAY}: {total} documents; released through {released}"
            if ok
            else f"unexpected grid ({total} documents, {len(rows)} rows)",
            GRID_FIELDS,
        )
