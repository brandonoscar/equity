"""Pioneer / Catalis LandmarkWeb official-records search: one recording day per partition.

LandmarkWeb is the county recorder search sold by Pioneer Technology Group (footers now read
"Catalis Courts & Land Records"). Every county runs its own copy, so one adapter class is made
per county from config/recorders/landmarkweb/<source_id>.yaml (adding a county is config-only:
the YAML plus a min_interval_s section in config/sources.yaml). Only configs with
`enabled: true` (live-verified, scrubbed fixture recorded) are registered.

The flow is the browser's own, read from the instances' scripts (Scripts/search/index.js):

    GET  <base>/                                   landing page (session cookie, disclaimer)
    POST <base>/Search/SetDisclaimer               accept the disclaimer (empty form)
    GET  <base>/search/index?section=searchCriteriaRecordDate...   the search page
    POST <base>/Search/RecordDateSearch            beginDate, endDate (MM/DD/YYYY), recordCount
                                                   ...: an HTML results shell whose header
                                                   row names the grid's columns
    POST <base>/Search/GetSearchResults            DataTables server-side paging (draw, start,
                                                   length): JSON {recordsTotal, data: [rows]}

The first three run once per session; a day is one RecordDateSearch plus its grid pages. A
record-date search returns at most `record_count` documents (the largest "Show first N
records" option); a day that reaches it is stored with `capped: true` and a day_capped
data_issue (never seen: 66 to 246 documents on 2026-12-01 in the enabled counties). Fewer rows
read than the site's recordsTotal (a row an earlier page already gave is not read twice) is a
day_rows_missing data_issue, and more is a result_count_mismatch. A stored day says how many were
read (`read`) wherever that is not simply its total and the rows kept; one stored before that was
kept is a rows_read_unknown where rows are lacking, for they may only be of types never stored.
Rows of one document are one, with all their names; a different document under a book and page (or
number) already used is not loaded and is a number_repeated.

A grid row carries: verified/provisional status, direct and reverse names, record date, doc
type (the county's description), book type, book, page, instrument (clerk file) number,
legal (free text; some counties put the parcel id first), and in some counties DocLinks (the
book / page, or in counties that key records by instrument number that number, of the record a
satisfaction, release or assignment acts on). No amounts. Column order differs by county, so
columns are mapped by the header row's `column` names.

Per-county config options beyond the doc-type map: parcel_pattern (a legal line that is a
parcel id) and parcel_strip (characters the parcel roll leaves out, e.g. Okeechobee's dashes);
doc_links: instrument (DocLinks also cite instrument numbers); legal_ref (a legal line that cites
the book and page a release acts on, as Merrimack NH's discharges do); exclude_legal (a legal
line, e.g. a criminal or family-law case number, that keeps a row out, as the exclude list does
for doc types).

Any CAPTCHA (reCAPTCHA v2 or v3, hCaptcha, Turnstile), bot challenge or block page raises
AccessBlocked: it is never attempted (owner ruling 2026-12-11). Bay and St. Johns FL load
reCAPTCHA on the search page, and Douglas CO's Cloudflare blocks the disclaimer POST.

Owner ruling 2026-12-11: search-form postbacks and disclaimer click-throughs are allowed (no
login, no CAPTCHA). Each county's disclaimer is quoted in its config's terms block.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.parse
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from itertools import count
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import norm_parcel_id
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES, REF_TYPES
from equity.schema.ids import stable_id

CONFIG_SUBDIR = "recorders/landmarkweb"
PLATFORM = "landmarkweb"
# Fields replaced with pseudonyms when recording fixtures (the repo is public).
PII_FIELDS: tuple[str, ...] = ("name",)
ROLES = frozenset({"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary",
                   "creditor", "debtor", "assignor", "assignee", "owner", "other"})  # fmt: skip
# A provisional row ("I") is verified within days (Palm Beach's disclaimer: "Verification
# generally occurs within 3 business days"). A built day is never re-read, so a day is loaded
# only once it is this many days old (as ut.utah.recorder_index does).
INDEX_LAG_DAYS = 14
SEARCH_SECTION = "searchCriteriaRecordDate"
NAME_SEP = re.compile(r"<div class=['\"]nameSeperator['\"]>\s*</div>", re.I)
# Grid cells carry display hints before the value: "nobreak_12/01/2026", "hidden_4690904".
CELL_PREFIX = re.compile(r"^(?:nobreak_|hidden_|unclickable_|legalfield_)+")
TAG = re.compile(r"<[^>]+>")
HEADER_TH = re.compile(r"<th\b([^>]*\bclass=\"[^\"]*\bheaderrow\b[^\"]*\"[^>]*)>(.*?)</th>",
                       re.I | re.S)  # fmt: skip
ATTR_COLUMN = re.compile(r"\bcolumn=\"([^\"]*)\"")
ATTR_CLASS = re.compile(r"\bclass=\"([^\"]*)\"")
DOC_LINK = re.compile(r"^([A-Z]{1,4})?\s*(\d+)\s*/\s*(\d+)$")
# A DocLink citing an instrument number, alone ("2026012345") or followed by that record's book
# type, book and page ("20260012345 RE 0 / 0"); read only where the config says doc_links:
# instrument.
INSTRUMENT_LINK = re.compile(r"^(\d+)(?:\s+[A-Z]{1,4}\s+\d+\s*/\s*\d+)?$")
# A DocLink with a book type and no book or page (Okeechobee's 2016 rows): it cites nothing.
EMPTY_LINK = re.compile(r"^[A-Z]{1,4}$")
# The grid shows the DocLinks before this marker and hides the rest behind a "+" button (the
# results page's own script splits on it).
MORE_LINKS = re.compile(r",|_PLUS_")
DOC_LINK_MODES = frozenset({"book_page", "instrument"})
ROW_ID = re.compile(r"^doc_(\d+)")
# Columns that are only screen furniture (row number, viewed eye, add-to-list, image count,
# the hidden duplicate of DocLinks) are not kept.
UI_COLUMNS = frozenset({"number", "eye", "list", "placeholder", "imagecount", "doclinks"})
NAME_COLUMNS = {"directname": "direct", "reversename": "reverse"}
LIST_COLUMNS = frozenset({"legal", "documentlinks"})
# Columns a fixture keeps as recorded: the record's own index entries. Every other text column
# (town, lot, block, unit, subdivision, section, township, range ...) can locate a home.
FIXTURE_KEEP = frozenset({"status", "recorddate", "documenttype", "booktype", "book", "page",
                          "instrumentnumber", "doc_id", "documentlinks"})  # fmt: skip

# What makes a page a CAPTCHA, bot challenge or block page. Seen 2026-12-11: Bay FL loads
# reCAPTCHA v3 (ReCaptchaSiteKeyV3Active = 'True' and api.js?render=<key>); St. Johns FL gives
# every search form a reCAPTCHA v2 section with a real data-sitekey; Douglas CO's Cloudflare
# answers the disclaimer POST with "Attention Required! | Cloudflare ... you have been
# blocked". Bay's other sections carry a placeholder key ("not in use.  text needed to satisfy
# jquery lib"), and Douglas CO's landing page the passive /cdn-cgi/challenge-platform/scripts/
# jsd/ script: neither is a requirement by itself.
WALLS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("reCAPTCHA script", re.compile(r"google\.com/recaptcha/(?:api|enterprise)\.js", re.I)),
    ("reCAPTCHA v3 active", re.compile(r"ReCaptchaSiteKeyV3Active\s*=\s*['\"][^'\"]+['\"]")),
    ("reCAPTCHA site key", re.compile(r"data-sitekey=['\"]6L[\w-]{20,}['\"]")),
    ("reCAPTCHA widget", re.compile(r"class=['\"][^'\"]*\bg-recaptcha\b", re.I)),
    ("hCaptcha", re.compile(r"hcaptcha\.com|class=['\"][^'\"]*\bh-captcha\b", re.I)),
    ("Turnstile", re.compile(r"challenges\.cloudflare\.com/turnstile|\bcf-turnstile\b", re.I)),
    ("Cloudflare challenge", re.compile(
        r"<title>\s*Just a moment\.\.\.|_cf_chl_opt|/cdn-cgi/challenge-platform/h/", re.I)),
    ("Cloudflare block", re.compile(r"Attention Required! \| Cloudflare", re.I)),
    ("Akamai block",
     re.compile(r"errors\.edgesuite\.net|<title>\s*Access Denied\s*</title>", re.I)),
    ("F5 block", re.compile(r"The requested URL was rejected\. Please consult", re.I)),
    ("F5 bot defense", re.compile(r"/TSPD/[0-9a-f]{20,}", re.I)),
    # A search refused for want of a CAPTCHA answers with this text. Indian River's search page
    # carries it inside a script that rewrites the message, so only a reply that starts with
    # it counts.
    ("server asked for a CAPTCHA",
     re.compile(r"\A\s*(?:<[^>]+>\s*)*[\"']?Invalid Captcha", re.I)),
)  # fmt: skip


class AccessBlocked(RuntimeError):
    """A CAPTCHA, bot challenge or block page: the adapter stops and never attempts it."""


class _SessionLost(Exception):
    """The search answered without results (an expired or reset session)."""


def wall_reason(text: str) -> str | None:
    """The kind of CAPTCHA / challenge / block page `text` is or carries, or None."""
    for reason, pattern in WALLS:
        if pattern.search(text):
            return reason
    return None


@dataclass(frozen=True)
class DocSpec:
    doc_type: str
    direct: str
    reverse: str
    ref: str | None = None


UNKNOWN = DocSpec("OTHER", "other", "other")


@dataclass(frozen=True)
class CountyConfig:
    source_id: str
    enabled: bool
    county_fips: str
    base_url: str
    first_day: date | None
    record_count: int
    page_size: int
    min_interval_s: float
    parcel_pattern: re.Pattern[str] | None
    exclude: frozenset[str]
    doc_types: Mapping[str, DocSpec]
    terms: Mapping[str, Any]
    parcel_strip: str = ""
    instrument_links: bool = False
    legal_ref: re.Pattern[str] | None = None
    legal_ref_book_type: str = ""
    exclude_legal: re.Pattern[str] | None = None

    def spec(self, doc_type: str) -> DocSpec | None:
        return self.doc_types.get(doc_key(doc_type))

    def excluded(self, doc_type: str) -> bool:
        return doc_key(doc_type) in self.exclude

    def excluded_row(self, row: Mapping[str, Any]) -> bool:
        """An excluded doc type, or a legal line exclude_legal matches (e.g. a criminal or
        family-law case number on a doc type that also holds civil judgments)."""
        if self.excluded(str(row.get("documenttype", ""))):
            return True
        pattern = self.exclude_legal
        return pattern is not None and any(pattern.match(x) for x in row.get("legal", []))

    def parcel_id(self, part: str) -> str | None:
        """A legal line that is a parcel id -> the id as the parcel roll spells it."""
        if self.parcel_pattern is None or not self.parcel_pattern.match(part):
            return None
        return norm_parcel_id(part.translate(str.maketrans("", "", self.parcel_strip)))

    def link_target(self, link: str) -> str | None:
        """A DocLink -> the record key it cites (book / page, or an instrument number where
        doc_links: instrument), else None."""
        m = DOC_LINK.match(link)
        if m is not None:
            return book_key(m.group(1) or "", m.group(2), m.group(3))
        n = INSTRUMENT_LINK.match(link) if self.instrument_links else None
        return None if n is None else f"inst-{n.group(1)}"

    def legal_cite(self, part: str) -> str | None:
        """A legal line citing a book and page (legal_ref) -> that record's key."""
        m = None if self.legal_ref is None else self.legal_ref.match(part)
        return None if m is None else book_key(self.legal_ref_book_type, m.group(1), m.group(2))


def doc_key(text: str) -> str:
    """A grid doc type as config keys spell it: whitespace collapsed, upper case."""
    return " ".join(text.split()).upper()


def config_paths(directory: Path | None = None) -> list[Path]:
    return sorted((directory or CONFIG_DIR / CONFIG_SUBDIR).glob("*.yaml"))


def load_config(path: Path, sources_dir: Path | None = None) -> CountyConfig:
    """One county's config; raises ValueError on anything the adapter cannot trust."""
    import yaml

    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    sid = str(d["source_id"])
    if path.stem != sid:
        raise ValueError(f"{path.name}: file name must be its source_id ({sid})")
    if d.get("platform") != PLATFORM:
        raise ValueError(f"{sid}: platform must be {PLATFORM!r}")
    fips = str(d["county_fips"])
    if not re.fullmatch(r"\d{5}", fips):
        raise ValueError(f"{sid}: county_fips must be 5 digits")
    specs: dict[str, DocSpec] = {}
    for raw, v in (d.get("doc_types") or {}).items():
        spec = DocSpec(str(v["doc_type"]), str(v["direct"]), str(v["reverse"]), v.get("ref"))
        if spec.doc_type not in DOC_TYPES:
            raise ValueError(f"{sid}: {raw!r} maps to unknown doc_type {spec.doc_type!r}")
        if not {spec.direct, spec.reverse} <= ROLES:
            raise ValueError(f"{sid}: {raw!r} has an unknown role")
        if spec.ref is not None and spec.ref not in REF_TYPES:
            raise ValueError(f"{sid}: {raw!r} has unknown ref {spec.ref!r}")
        specs[doc_key(str(raw))] = spec
    exclude = frozenset(doc_key(str(x)) for x in d.get("exclude") or [])
    if overlap := sorted(exclude & set(specs)):
        raise ValueError(f"{sid}: excluded and mapped: {overlap}")
    first = d.get("first_day")
    pattern = d.get("parcel_pattern")
    interval = float(source_params(sid, sources_dir)["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{sid}: min_interval_s must be at least 2 (config/sources.yaml)")
    links = str(d.get("doc_links", "book_page"))
    if links not in DOC_LINK_MODES:
        raise ValueError(f"{sid}: doc_links must be one of {sorted(DOC_LINK_MODES)}")
    ref = d.get("legal_ref")
    legal_ref = None if ref is None else re.compile(str(ref["pattern"]))
    if legal_ref is not None and legal_ref.groups != 2:
        raise ValueError(f"{sid}: legal_ref pattern must capture book and page")
    ex_legal = d.get("exclude_legal")
    return CountyConfig(
        source_id=sid,
        enabled=bool(d.get("enabled", False)),
        county_fips=fips,
        base_url=str(d["base_url"]).rstrip("/"),
        first_day=None if first is None else date.fromisoformat(str(first)),
        record_count=int(d["record_count"]),
        page_size=int(d.get("page_size", 500)),
        min_interval_s=interval,
        parcel_pattern=None if pattern is None else re.compile(str(pattern)),
        exclude=exclude,
        doc_types=specs,
        terms=dict(d["terms"]),
        parcel_strip=str(d.get("parcel_strip") or ""),
        instrument_links=links == "instrument",
        legal_ref=legal_ref,
        legal_ref_book_type="" if ref is None else str(ref["book_type"]),
        exclude_legal=None if ex_legal is None else re.compile(str(ex_legal)),
    )


# -- the grid -------------------------------------------------------------------------------


def _text(fragment: str) -> str:
    return " ".join(html.unescape(TAG.sub(" ", fragment)).split())


def cell_parts(cell: Any) -> list[str]:
    """A grid cell -> its non-empty parts (names and legal lines are split by a separator
    div; DocLinks by commas are split later)."""
    raw = CELL_PREFIX.sub("", str(cell or ""))
    return [p for p in (_text(CELL_PREFIX.sub("", x)) for x in NAME_SEP.split(raw)) if p]


def header_columns(page: str) -> list[str]:
    """The grid's column names, in data order, from the RecordDateSearch results shell: the
    th's `column` name, else its `<name>column` class, else its text."""
    out: list[str] = []
    for attrs, inner in HEADER_TH.findall(page):
        col = ATTR_COLUMN.search(attrs)
        if col:
            out.append(col.group(1).strip().lower())
            continue
        classes = ATTR_CLASS.search(attrs)
        token = None
        if classes is not None:
            token = next((c[: -len("column")] for c in classes.group(1).split()
                          if c.endswith("column") and c != "column"), None)  # fmt: skip
        out.append((token or re.sub(r"\W", "", _text(inner))).lower() or f"col{len(out)}")
    return out


def parse_row(columns: list[str], cells: Mapping[str, Any]) -> dict[str, Any]:
    """One grid row (DataTables {"0": cell, ...}) -> the kept fields."""
    row: dict[str, Any] = {"parties": []}
    m = ROW_ID.match(str(cells.get("DT_RowId", "")))
    if m:
        row["doc_id"] = m.group(1)
    for i, col in enumerate(columns):
        if col in UI_COLUMNS:
            continue
        parts = cell_parts(cells.get(str(i)))
        if col in NAME_COLUMNS:
            row["parties"] += [{"side": NAME_COLUMNS[col], "name": p} for p in parts]
        elif col in LIST_COLUMNS:
            if col == "documentlinks":
                parts = [x.strip() for p in parts for x in MORE_LINKS.split(p) if x.strip()]
            if parts:
                row[col] = parts
        elif col == "docid":
            if parts:
                row["doc_id"] = parts[0]
        elif parts:
            row[col] = " ".join(parts)
    return row


def _content(row: Mapping[str, Any]) -> bytes:
    """What a parsed row says, without its status: the clerk may verify it between two pages."""
    return canonical_json({k: v for k, v in row.items() if k != "status"})


def _one_document(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Whether two rows under one key are one document: the site's document id, or where it gives
    none the instrument number, with one type and one date. Rows with neither cannot be told."""
    known = "doc_id" if a.get("doc_id") or b.get("doc_id") else "instrumentnumber"
    return bool(a.get(known)) and all(
        a.get(k) == b.get(k) for k in (known, "documenttype", "recorddate")
    )


def _joined(row: Mapping[str, Any], more: Mapping[str, Any]) -> dict[str, Any]:
    """The first row with the names, legal lines and links only the second has, after its own."""
    out = dict(row)
    for k in ("parties", *sorted(LIST_COLUMNS)):
        added = [x for x in more.get(k, []) if x not in row.get(k, [])]
        if added:
            out[k] = [*row.get(k, []), *added]
    return out


def us_date(value: str) -> date | None:
    """'12/01/2026' or '12/1/2026 8:34:50 AM' -> date."""
    parts = value.split(" ", 1)[0].split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def book_key(book_type: str, book: str, page: str) -> str | None:
    """'O', '3239', '2343' -> 'O-3239-2343' (no leading zeros); None unless both numeric."""
    if not (book.isdigit() and page.isdigit()):
        return None
    bt = re.sub(r"\s+", "", book_type.upper()) or "BK"
    return f"{bt}-{int(book)}-{int(page)}"


def record_key(row: Mapping[str, Any]) -> str | None:
    """A document's key: its book / page (what DocLinks cite), else its instrument number."""
    key = book_key(row.get("booktype", ""), row.get("book", ""), row.get("page", ""))
    if key is not None:
        return key
    number = row.get("instrumentnumber")
    return f"inst-{number}" if number else None


def _fake_like(value: str) -> str:
    """Same shape, other digits: a parcel id in a fixture must not point at a real home."""
    digest = hashlib.sha256(value.encode()).hexdigest()
    digits = iter(str(int(c, 16) % 10) for c in digest * 4)
    return "".join(next(digits) if c.isdigit() else c for c in value)


class LandmarkClient(PoliteClient):
    def post_xhr(self, url: str, fields: Mapping[str, str]) -> Response:
        """POST a form as the page's own $.ajax calls do, under get()'s robots, spacing and
        retry rules."""
        body = urllib.parse.urlencode(list(fields.items())).encode()
        hdrs = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest"}  # fmt: skip
        return self._send(
            url, lambda h: self.post_transport(url, {**h, **hdrs}, body, self.timeout_s)
        )


def default_client(min_interval_s: float) -> LandmarkClient:
    t = CookieTransport()
    return LandmarkClient(min_interval_s=min_interval_s, timeout_s=120.0, retries=3,
                          backoff_s=10.0, transport=t.get, post_transport=t.post)  # fmt: skip


class LandmarkWebRecorder(Adapter):
    """Base class; one subclass per county config (landmarkweb_adapters())."""

    source_id: ClassVar[str] = "landmarkweb.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    config_path: ClassVar[Path]

    def __init__(self, client: LandmarkClient | None = None) -> None:
        self.config = load_config(self.config_path)
        self.client = client or default_client(self.config.min_interval_s)
        self._session = False

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": self.config.county_fips,
            "access_method": self.access_method,
            "base_url": self.config.base_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per calendar day, first_day through INDEX_LAG_DAYS ago."""
        first = self.config.first_day
        if first is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{CONFIG_SUBDIR}/"
                f"{self.source_id}.yaml (owner decision: how far back to load); build chosen "
                "days with params day=YYYY-MM-DD"
            )
        last = self.client.now().astimezone(UTC).date() - timedelta(days=INDEX_LAG_DAYS)
        day = first
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    # -- HTTP ----------------------------------------------------------------------------

    def _url(self, path: str) -> str:
        return self.config.base_url + path

    def _checked(self, resp: Response, what: str) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        reason = wall_reason(text)
        if reason is not None:
            raise AccessBlocked(f"{self.source_id}: {what} is a {reason} page; not attempted")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {what}")
        return text

    def _start_session(self) -> None:
        """Landing page, disclaimer, search page: what a browser does before a search."""
        home = self._checked(self.client.get(self._url("/")), "the landing page")
        if "Search/SetDisclaimer" not in home:
            raise RuntimeError(f"{self.source_id}: no disclaimer on the landing page")
        self._checked(self.client.post_xhr(self._url("/Search/SetDisclaimer"), {}),
                      "the disclaimer")  # fmt: skip
        query = {"theme": ".blue", "section": SEARCH_SECTION, "quickSearchSelection": ""}
        page = self._checked(self.client.get(self._url("/search/index"), query),
                             "the search page")  # fmt: skip
        offered = re.search(r'id="numberOfRecords-RecordDate"[^>]*>(.*?)</select>', page, re.S)
        values = re.findall(r"value=['\"](\d+)['\"]", offered.group(1)) if offered else []
        if str(self.config.record_count) not in values:
            raise RuntimeError(f"{self.source_id}: the record-date search no longer offers "
                               f"record_count {self.config.record_count} ({values})")  # fmt: skip
        self._session = True

    def _search(self, day: date) -> tuple[list[str], list[dict[str, Any]], int, int]:
        """(columns, raw grid rows, records total, rows read) of one record-date search. A row
        that an earlier page gave is not counted as read: it came in place of one no page gave."""
        mdy = day.strftime("%m/%d/%Y")
        # The page's own form fields; the reCAPTCHA field is empty as the page sends it when
        # the search has no reCAPTCHA section (a county that has one is refused above).
        criteria = {"beginDate": mdy, "endDate": mdy, "exclude": "false",
                    "ReturnIndexGroups": "false", "recordCount": str(self.config.record_count),
                    "townName": "", "mobileHomesOnly": "false",
                    "g-recaptcha-response": ""}  # fmt: skip
        shell = self._checked(
            self.client.post_xhr(self._url("/Search/RecordDateSearch"), criteria),
            "the record-date search",
        )
        if 'id="resultsTable"' not in shell:
            raise _SessionLost("no results table")
        columns = header_columns(shell)
        rows: list[dict[str, Any]] = []
        total = start = read = 0
        earlier: set[bytes] = set()
        for draw in count(1):
            paging = {"draw": str(draw), "start": str(start),
                      "length": str(self.config.page_size), "search[value]": "",
                      "search[regex]": "false"}  # fmt: skip
            resp = self.client.post_xhr(self._url("/Search/GetSearchResults"), paging)
            try:
                grid = json.loads(resp.content)
            except ValueError:
                self._checked(resp, "the results grid")
                raise _SessionLost("results grid is not JSON") from None
            total = max(total, int(grid["recordsTotal"]))  # a lost search answers a later page 0
            new = [c for c in (_content(parse_row(columns, cells)) for cells in grid["data"])
                   if c not in earlier]  # fmt: skip
            read += len(new)
            earlier.update(new)
            rows += list(grid["data"])
            # From the rows that came, not the page asked for: a page the site cuts short would
            # else leave the rows between unread.
            start = len(rows)
            # More rows than the site counted: its count is no guide, so on while pages are full.
            uncounted = start > total and len(grid["data"]) >= self.config.page_size
            if not new or (start >= total and not uncounted):
                break
        return columns, rows, total, read

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N rows of each doc type."""
        day = date.fromisoformat(request.params["day"])
        for attempt in (1, 2):
            if not self._session:
                self._start_session()
            try:
                columns, grid, total, read = self._search(day)
                break
            except _SessionLost as exc:
                self._session = False
                if attempt == 2:
                    raise RuntimeError(f"{self.source_id}: search failed twice for {day}") from exc
        rows = [parse_row(columns, cells) for cells in grid]
        rows = [r for r in rows if not self.config.excluded_row(r)]
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            kept = []
            for r in rows:
                seen[r.get("documenttype", "")] += 1
                if seen[r.get("documenttype", "")] <= int(limit):
                    kept.append(r)
            rows = kept
        mdy = day.strftime("%m/%d/%Y")
        body = {"day": day.isoformat(), "columns": columns, "records_total": total,
                "record_count": self.config.record_count,
                "capped": total >= self.config.record_count, "rows": rows}  # fmt: skip
        if not read == total == len(rows):
            body["read"] = read
        return Fetched(
            source_id=self.source_id,
            request=self._url(f"/Search/RecordDateSearch?beginDate={mdy}&endDate={mdy}"),
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names become pseudonyms; free-text legal lines (lot, subdivision, case or lien
        numbers) become a test lot; a parcel id keeps its shape with other digits; a book / page
        citation (legal_ref) is kept, as DocLinks are; location columns (town, lot, subdivision
        ...) become TEST."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        cfg = load_config(cls.config_path)
        data = json.loads(content)
        for r in data["rows"]:
            for p in r["parties"]:
                p["name"] = pseudonym("name", p["name"])
            if r.get("legal"):
                r["legal"] = [_fake_like(x) if cfg.parcel_id(x) is not None
                              else x if cfg.legal_cite(x) is not None
                              else "Lot 1 - TEST SUBDIVISION" for x in r["legal"]]  # fmt: skip
            for col in [c for c in r if c not in FIXTURE_KEEP | {"parties", "legal"}]:
                r[col] = "TEST"
        return canonical_json(data)

    # -- normalize -------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        fips = self.config.county_fips
        if data.get("capped"):
            ctx = RecordContext(fetched, fips, f"day-{data['day']}", "day_search",
                                {"day": data["day"], "total": data["records_total"]})  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="day_capped", target_table="instrument",
                           detail={"day": data["day"], "records_total": data["records_total"],
                                   "record_count": data["record_count"]})  # fmt: skip
        total, read = data["records_total"], data.get("read")
        counts = {"day": data["day"], "records_total": total}
        code = None
        if read is None:
            if total > len(data["rows"]) and not data.get("capped"):  # that day is short as it is
                code, counts["kept"] = "rows_read_unknown", len(data["rows"])
        elif read != total:
            code = "day_rows_missing" if read < total else "result_count_mismatch"
            counts["read"] = read
        if code is not None:
            ctx = RecordContext(fetched, fips, f"short-{data['day']}", "day_search", counts)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                           detail=counts)  # fmt: skip
        documents: dict[str, dict[str, Any]] = {}
        for n, row in enumerate(data["rows"]):
            if self.config.excluded_row(row):
                continue
            ident = record_key(row) or f"doc-{row.get('doc_id', '')}"
            kept = documents.setdefault(ident, row)
            if kept is row or _content(kept) == _content(row):
                continue
            if _one_document(kept, row):
                documents[ident] = _joined(kept, row)
                continue
            ctx = RecordContext(fetched, fips, f"odd-{data['day']}-{n}", "recorder_document",
                                dict(row))  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="number_repeated", target_table="instrument",
                           detail={"document": ident, "kept": kept.get("documenttype"),
                                   "not_loaded": [row.get("documenttype")]})  # fmt: skip
        for ident, row in documents.items():
            yield from self._document(fetched, today, record_key(row), ident, row)

    def _document(
        self, fetched: Fetched, today: date, key: str | None, ident: str, row: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        ctx = RecordContext(fetched, cfg.county_fips, ident, "recorder_document", dict(row))
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=code, target_table=table,
                            detail={"document": ident, **detail})  # fmt: skip

        raw_type = " ".join(str(row.get("documenttype", "")).split())
        recorded_on = us_date(row.get("recorddate", ""))
        if key is None:
            yield issue("missing_book_page_and_number", "instrument", doc_id=row.get("doc_id"))
            return
        if not raw_type or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", "instrument",
                        doc_type=raw_type, recorded=row.get("recorddate"))  # fmt: skip
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", "instrument", recorded=str(recorded_on))
            return
        spec = cfg.spec(raw_type)
        if spec is None:
            yield issue("unknown_doc_code", "instrument", code=raw_type)
            spec = UNKNOWN
        if row.get("status", "V") != "V":
            # "I": indexed before the clerk verified it; the index may still change.
            yield issue("unverified_index_row", "instrument", status=row.get("status"))
        parcels: list[str] = []
        legal: list[str] = []
        cited: list[str] = []  # book / page citations in the legal column (legal_ref)
        for part in row.get("legal", []):
            pid = cfg.parcel_id(part)
            cite = None if spec.ref is None else cfg.legal_cite(part)
            if pid is not None:
                parcels.append(f"{cfg.county_fips}-{pid}")
            elif cite is not None:
                cited.append(cite)
            else:
                legal.append(part)
        number = row.get("instrumentnumber") or None
        uid = f"{self.source_id}:{key}"
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=row.get("booktype") or None,
            book=row.get("book") or None,
            page=row.get("page") or None,
            doc_type_raw=raw_type,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Instrument (clerk file) numbers run in recording order, so they order a day.
            recorded_seq=int(number) if number and number.isdigit() else None,
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw="; ".join(legal) or None,
        )
        yield from self._parties(ctx, uid, ident, spec, row)
        for puid in dict.fromkeys(parcels):
            yield ctx.fact("instrument_parcel", instrument_uid=uid, parcel_uid=puid,
                           method="index_parcel_id",
                           evidence={"parcel_id": puid.split("-", 1)[1]})  # fmt: skip
        if spec.ref is None:
            return
        # DocLinks, in order (an unparsable one is a data_issue), then legal_ref citations.
        links = [x for x in dict.fromkeys(row.get("documentlinks", [])) if not EMPTY_LINK.match(x)]
        done: set[str] = set()
        for link, target in [(x, cfg.link_target(x)) for x in links] + [(c, c) for c in cited]:
            if target is None:
                yield issue("unparsable_doc_link", "instrument_ref", link=link)
                continue
            to_uid = f"{self.source_id}:{target}"
            if to_uid == uid or to_uid in done:
                continue
            done.add(to_uid)
            scope = None
            if spec.ref == "partial_release":
                if len(set(parcels)) != 1:
                    yield issue("partial_release_scope_ambiguous", "instrument_ref",
                                target=to_uid, parcels=len(set(parcels)))  # fmt: skip
                    continue
                scope = parcels[0]
            yield ctx.fact("instrument_ref", from_uid=uid, to_uid=to_uid, ref_type=spec.ref,
                           scope_parcel_uid=scope, method="index_xref")  # fmt: skip

    def _parties(
        self, ctx: RecordContext, uid: str, ident: str, spec: DocSpec, row: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        seen: dict[str, set[str]] = defaultdict(set)
        for p in row.get("parties", []):
            name = " ".join(str(p["name"]).split())
            role = spec.direct if p["side"] == "direct" else spec.reverse
            if not name or name in seen[role]:
                continue
            seen[role].add(name)
            nc = classify(name)
            party_id = stable_id(self.source_id, ident, p["side"], role, clean(name))
            yield ctx.fact("party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                           org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                           address_id=None)  # fmt: skip
            yield ctx.fact("instrument_party", instrument_uid=uid, party_id=party_id,
                           role=role, seq=len(seen[role]))  # fmt: skip

    def health(self) -> HealthReport:
        try:
            resp = self.client.get(self._url("/"))
            text = self._checked(resp, "the landing page")
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        ok = "Search/SetDisclaimer" in text and "Landmark" in text
        return HealthReport(self.source_id, ok, datetime.now(UTC),
                            "ok" if ok else "landing page changed (no disclaimer form)",
                            ("day", "columns", "records_total", "rows"))  # fmt: skip


@cache
def landmarkweb_adapters(directory: Path | None = None) -> tuple[type[LandmarkWebRecorder], ...]:
    """One adapter class per enabled county config (source_id from the file)."""
    out: list[type[LandmarkWebRecorder]] = []
    for path in config_paths(directory):
        cfg = load_config(path)
        if not cfg.enabled:
            continue
        name = "LandmarkWeb_" + re.sub(r"\W", "_", cfg.source_id)
        attrs = {"source_id": cfg.source_id, "config_path": path, "__module__": __name__}
        out.append(type(name, (LandmarkWebRecorder,), attrs))
    return tuple(out)
