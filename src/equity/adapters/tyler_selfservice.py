"""Tyler Technologies "Self-Service" recorder search: one generic adapter, one config per county.

County clerks on Tyler's hosted Self-Service (<county>countytx-web.tylerhost.net/web/) publish
their official public records index behind a click-through disclaimer. Each county is a YAML
file in config/recorders/ with `platform: tyler_selfservice` (one source_id per county); this
module turns every such file into an adapter class. One partition is one recording day:

    GET  {base}user/disclaimer                        the disclaimer page (CAPTCHA check)
    POST {base}user/disclaimer                        accept it: JSON true and a
                                                      disclaimerAccepted cookie (the owner
                                                      allowed disclaimer click-throughs and
                                                      search-form posts on 2026-12-11)
    GET  {base}search/{search_id}                     the document search form (CAPTCHA check,
                                                      the recording-date field must be there)
    POST {base}searchPost/{search_id}                 Recording Date = the day: JSON
                                                      {validationMessages, totalPages}
    GET  {base}searchResults/{search_id}?page=N       100 rows a page: document number,
                                                      volume/page, document type description,
                                                      recording date, grantors, grantees and
                                                      legal description (lists cut to 5 names)
    POST {base}search/loadRelatedDocuments/{search_id}/{document id}
                                                      the documents a row is linked to (a
                                                      release's deed of trust), read only for
                                                      rows whose doc type has a ref

Nothing is fetched behind a login, and a page carrying an active CAPTCHA (a reCAPTCHA,
hCaptcha or Turnstile widget) or a bot challenge raises CaptchaRequired: the adapter never
tries to pass one. The fetched body is the parsed rows as JSON; rows of excluded document
types (vital, family, medical and military records) are dropped before anything is stored.

Instruments are <source_id>:<document number>. Rows carry the type description, mapped to a
DOC_TYPE through the county's codes; a description not in the config loads as OTHER with the
description kept (an unknown_doc_code data_issue). Party roles come from the code's grantors /
grantees, except that a code with creditor_side makes the side naming the government (the
IRS, the State, the Attorney General) the creditor when exactly one side does (counties index
tax and child support liens both ways round). The index has no parcel id and no amount.
"""

from __future__ import annotations

import html
import http.cookiejar
import json
import re
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response, decode_body
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, doc_types, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES, REF_TYPES
from equity.schema.ids import stable_id

PLATFORM = "tyler_selfservice"
RECORDERS_DIR = CONFIG_DIR / "recorders"
# Fields replaced with pseudonyms when recording fixtures (scrub_fixture does it per row).
PII_FIELDS: tuple[str, ...] = ("values",)
ROLES = frozenset({"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary",
                   "creditor", "debtor", "assignor", "assignee", "other"})  # fmt: skip
# A site-side safety limit: the result page sets this header (its script then reloads).
THRESHOLD_HEADER = "isthresholdreached"
MIN_INTERVAL_FLOOR_S = 2.0
# The title that types a document listed under several (one number), in this order: the lien or
# conveyance, then what clears it, then the debts; ancillary titles (assignments of rents,
# requests for notice, fixture filings) never type a document that has one of these.
PRIMARY_TYPES = ("MORTGAGE", "DEED_OF_TRUST", "LAND_CONTRACT", "DEED", "RELEASE",
                 "PARTIAL_RELEASE", "ABSTRACT_OF_JUDGMENT", "JUDGMENT_LIEN", "TAX_LIEN_FEDERAL",
                 "TAX_LIEN_STATE", "MECHANICS_LIEN", "STATUTORY_LIEN", "HOA_LIEN", "LIS_PENDENS",
                 "MODIFICATION", "SUBORDINATION", "ASSIGNMENT")  # fmt: skip
# Sample day used by health(): a weekday (the search itself is what is checked).
HEALTH_DAY = date(2026, 12, 1)

# Names that mark the creditor side of a tax or child support lien (creditor_side in a code).
CREDITOR_NAMES: dict[str, re.Pattern[str]] = {
    "us_government": re.compile(
        r"\bUNITED STATES\b|\bUSA\b|INTERNAL REVENUE|\bIRS\b|DEPARTMENT OF THE TREASURY"
    ),
    "texas_state": re.compile(
        r"COMPTROLLER|\bSTATE OF TEXAS\b|\bTEXAS,? STATE OF\b|TEXAS WORKFORCE COMMISSION"
    ),
    "attorney_general": re.compile(r"\bATTORNEY GENERAL\b"),
}

# An active challenge: a CAPTCHA widget or its loader script, or a bot-wall interstitial.
# (A page that only names the .g-recaptcha class inside a script is not one: Tyler's 2026
# template ships an accessibility helper that does.)
_CAPTCHA = re.compile(
    r"""<script[^>]+src=["'][^"']*(?:google\.com/recaptcha|recaptcha\.net/recaptcha|"""
    r"""hcaptcha\.com/1/api|challenges\.cloudflare\.com/turnstile)"""
    r"""|class=["'][^"']*\b(?:g-recaptcha|h-captcha|cf-turnstile)\b|data-sitekey\s*=""",
    re.I,
)
_CHALLENGE = re.compile(
    r"/cdn-cgi/challenge-platform/|_Incapsula_Resource|<title>\s*Just a moment\.\.\.", re.I
)
_ROW_SPLIT = 'class="ss-search-row"'
_DOCID = re.compile(r'data-documentid="([^"]+)"')
_H1 = re.compile(r"<h1>(.*?)</h1>", re.S)
_COLUMN = re.compile(r'five-line-block-with-text">(.*?)</ul>', re.S)
_LABEL = re.compile(r"<li>(.*?)</li>", re.S)
_VALUE = re.compile(r"<b>(.*?)</b>", re.S)
_COUNT = re.compile(r"^(.*?)\s*\((\d+)\)\s*$")
_SHOWING = re.compile(r"Showing page\s*(\d+)\s*of\s*(\d+)\s*for\s*(\d+)\s*Total Results", re.S)
_BETWEEN = re.compile(
    r"is between\s+([A-Z][a-z]{2} \d{1,2}, \d{4})\s+and\s+([A-Z][a-z]{2} \d{1,2}, \d{4})"
)
_STAMP = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}\b")
# Heading part naming the book: "B: OR V: 2642 P: 198", "V: 426 P: 442", "B: OPR" (no page).
_VOLREF = re.compile(r"^(?=[BVP]:)(?:B:\s*(\S+)\s*)?(?:V:\s*(\S*)\s*)?(?:P:\s*(\S*))?$")
# A book-type label before the type in older headings ("BT: REAL ESTATE", co.montrose 2025).
_BOOKTYPE = re.compile(r"^BT:\s")
_BOOKPAGE = re.compile(r"^(\d+)\s*/\s*(\d+)$")
_TAG = re.compile(r"<[^>]+>")


class CaptchaRequired(RuntimeError):
    """A page carries an active CAPTCHA or bot challenge: the adapter stops, never solves."""


class SearchRefused(RuntimeError):
    """The site refused or changed the search (validation message, threshold, new form)."""


class SessionLost(RuntimeError):
    """HTTP 405 mid-day: the site dropped the session (seen 2026-12-15 on five counties after
    1 to 64 days; the same day then loads in a fresh session)."""


@dataclass(frozen=True)
class CodeSpec:
    code: str
    desc: str
    doc_type: str
    grantors: str
    grantees: str
    ref: str | None
    creditor_side: str | None


@dataclass(frozen=True)
class TylerConfig:
    path: str
    source_id: str
    name: str
    state: str
    county_name: str
    fips: str
    base_url: str
    search_id: str
    date_field: str
    first_day: date | None
    index_lag_days: int
    codes: Mapping[str, CodeSpec]
    excluded: Mapping[str, str]
    terms: Mapping[str, Any]
    # Rows carry the description, not the code: lookups by normalized description.
    by_desc: Mapping[str, CodeSpec]
    excluded_desc: frozenset[str]


class ConfigError(ValueError):
    pass


def norm_desc(desc: str) -> str:
    return " ".join(html.unescape(desc).upper().split())


def load_config(path: Path) -> TylerConfig:
    import yaml

    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != PLATFORM:
        raise ConfigError(f"{path.name}: platform is not {PLATFORM}")
    sid = str(d["source_id"])
    if path.name != f"{sid}.yaml":
        raise ConfigError(f"{path.name}: file name must be {sid}.yaml")
    base = str(d["base_url"])
    if not (base.startswith("https://") and base.endswith("/")):
        raise ConfigError(f"{path.name}: base_url must be https and end with /")
    if not re.fullmatch(r"\w+", str(d["date_field"])) or not re.fullmatch(
        r"\w+", str(d["search_id"])
    ):
        raise ConfigError(f"{path.name}: date_field and search_id are identifiers")
    codes: dict[str, CodeSpec] = {}
    for code, v in (d.get("codes") or {}).items():
        spec = CodeSpec(
            code=str(code),
            desc=str(v["desc"]),
            doc_type=str(v["doc_type"]),
            grantors=str(v["grantors"]),
            grantees=str(v["grantees"]),
            ref=None if v.get("ref") is None else str(v["ref"]),
            creditor_side=None if v.get("creditor_side") is None else str(v["creditor_side"]),
        )
        bad = (
            spec.doc_type not in DOC_TYPES
            or {spec.grantors, spec.grantees} - ROLES
            or (
                spec.ref is not None
                and (spec.ref not in REF_TYPES or spec.ref == "partial_release")
            )
            or (spec.creditor_side is not None and spec.creditor_side not in CREDITOR_NAMES)
        )
        if bad:
            # partial_release refs need a parcel scope, and this index names no parcel.
            raise ConfigError(f"{path.name}: code {code!r} has an unknown value: {v}")
        codes[spec.code] = spec
    first = d.get("first_day")
    excluded = {str(k): str(v) for k, v in (d.get("exclude_codes") or {}).items()}
    by_desc: dict[str, CodeSpec] = {}
    for spec in codes.values():
        prior = by_desc.setdefault(norm_desc(spec.desc), spec)
        if (prior.doc_type, prior.grantors, prior.grantees, prior.ref, prior.creditor_side) != (
            spec.doc_type,
            spec.grantors,
            spec.grantees,
            spec.ref,
            spec.creditor_side,
        ):
            raise ConfigError(f"{path.name}: {spec.desc!r} is mapped two ways")
    return TylerConfig(
        path=str(path),
        source_id=sid,
        name=str(d["name"]),
        state=str(d["state"]),
        county_name=str(d["county_name"]),
        fips=str(d["fips"]),
        base_url=base,
        search_id=str(d["search_id"]),
        date_field=str(d["date_field"]),
        first_day=None if first is None else date.fromisoformat(str(first)),
        index_lag_days=int(d["index_lag_days"]),
        codes=codes,
        excluded=excluded,
        terms=d["terms"],
        by_desc=by_desc,
        excluded_desc=frozenset(norm_desc(v) for v in excluded.values()),
    )


def config_paths(directory: Path = RECORDERS_DIR) -> list[Path]:
    """Recorder configs on this platform (other recorder files have their own adapters)."""
    out = []
    for p in sorted(directory.glob("*.yaml")):
        with p.open(encoding="utf-8") as fh:
            head = fh.read(8192)
        if re.search(rf"^platform:\s*{PLATFORM}\s*$", head, re.M):
            out.append(p)
    return out


# --- HTTP --------------------------------------------------------------------------------


@dataclass
class SessionTransport:
    """GET and POST transports sharing one cookie jar (the session and the disclaimer
    cookie), keeping the last response's headers for the threshold check."""

    jar: http.cookiejar.CookieJar = field(default_factory=http.cookiejar.CookieJar)
    last_headers: dict[str, str] = field(default_factory=dict)

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        req = urllib.request.Request(  # noqa: S310 - https only (config checks base_url)
            url, data=data, headers={**headers, "Accept-Encoding": "gzip"}
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                self.last_headers = {k.lower(): v for k, v in resp.headers.items()}
                body = decode_body(resp.read(), resp.headers.get("Content-Encoding"))
                return int(resp.status), body, str(resp.headers.get("Content-Type", ""))
        except urllib.error.HTTPError as err:
            self.last_headers = {k.lower(): v for k, v in err.headers.items()}
            body = decode_body(err.read(), err.headers.get("Content-Encoding"))
            return int(err.code), body, str(err.headers.get("Content-Type", ""))

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._open(url, headers, None, timeout)

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        hdrs = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", **headers}
        return self._open(url, hdrs, body, timeout)


AJAX = {"ajaxRequest": "true", "X-Requested-With": "XMLHttpRequest"}
JSON_ACCEPT = {**AJAX, "Accept": "application/json, text/javascript, */*; q=0.01"}


@dataclass
class TylerClient(PoliteClient):
    """PoliteClient over a SessionTransport, with header-carrying GET and form POST."""

    session: SessionTransport | None = None

    def __post_init__(self) -> None:
        if self.session is not None:
            self.transport = self.session.get
            self.post_transport = self.session.post

    def get_with(self, url: str, headers: Mapping[str, str]) -> Response:
        return self._send(url, lambda h: self.transport(url, {**h, **headers}, self.timeout_s))

    def post_with(
        self, url: str, fields: Sequence[tuple[str, str]], headers: Mapping[str, str]
    ) -> Response:
        body = urlencode(list(fields)).encode()
        return self._send(
            url, lambda h: self.post_transport(url, {**h, **headers}, body, self.timeout_s)
        )

    def threshold_reached(self) -> bool:
        hdrs = self.session.last_headers if self.session is not None else {}
        return hdrs.get(THRESHOLD_HEADER, "").strip().lower() == "true"


# --- parsing -----------------------------------------------------------------------------


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def check_challenge(page: str, where: str) -> None:
    if _CAPTCHA.search(page) or _CHALLENGE.search(page):
        raise CaptchaRequired(f"{where}: the page requires a CAPTCHA or bot challenge")


def parse_rows(page: str) -> list[dict[str, Any]]:
    """Result rows: document id, heading parts and the labelled columns (label -> count,
    values). The heading is number [volume/page] description [recorded stamp]."""
    rows: list[dict[str, Any]] = []
    for chunk in page.split(_ROW_SPLIT)[1:]:
        chunk = chunk.split("<script", 1)[0]
        docid = _DOCID.search(chunk)
        h1 = _H1.search(chunk)
        parts = [_text(p) for p in h1.group(1).split("&#149;")] if h1 else []
        parts = [p for p in parts if p]
        stamp = parts.pop() if parts and _STAMP.match(parts[-1]) else None
        volref = next((p for p in parts[1:] if _VOLREF.match(p)), None)
        rest = [p for p in parts[1:] if p != volref and not _BOOKTYPE.match(p)]
        cols: dict[str, dict[str, Any]] = {}
        for col in _COLUMN.findall(chunk):
            label_m = _LABEL.search(col)
            if label_m is None:
                continue
            label = _text(label_m.group(1))
            m = _COUNT.match(label)
            name, count = (m.group(1), int(m.group(2))) if m else (label, None)
            values = [_text(v) for v in _VALUE.findall(col)]
            values = [v for v in values if v]
            cols[name] = {"count": len(values) if count is None else count, "values": values}
        rows.append(
            {
                "docid": docid.group(1) if docid else None,
                "number": parts[0] if parts else None,
                "volref": volref,
                "desc": " | ".join(rest) if rest else None,
                "stamp": stamp,
                "cols": cols,
            }
        )
    return rows


def parse_showing(page: str) -> tuple[int, int, int] | None:
    m = _SHOWING.search(page)
    return None if m is None else (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def parse_between(page: str) -> tuple[str, str] | None:
    m = _BETWEEN.search(_text(page))
    return None if m is None else (m.group(1), m.group(2))


def parse_related(page: str) -> list[dict[str, str]]:
    """Related Documents: four columns of equal length (number, type, recorded, book/page)."""
    columns: dict[str, list[str]] = {}
    for col in re.findall(r'<ul class="selfServiceSearchResultColumn\s*">(.*?)</ul>', page, re.S):
        label = re.search(r'<li class="truncate">(.*?)</li>', col, re.S)
        if label is None:
            continue
        columns[_text(label.group(1))] = [_text(v) for v in _VALUE.findall(col)]
    numbers = columns.get("Document Number", [])
    out = []
    for i, number in enumerate(numbers):

        def at(name: str, i: int = i) -> str:
            vals = columns.get(name, [])
            return vals[i] if i < len(vals) else ""

        out.append(
            {
                "number": number,
                "desc": at("Document Type"),
                "recorded": at("Recording Date"),
                "book_page": at("Book/Page"),
            }
        )
    return out


def us_date(value: str | None) -> date | None:
    """'12/01/2026' or '12/01/2026 08:07 AM' -> date."""
    if not value:
        return None
    parts = value.split(" ", 1)[0].split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def site_date(day: date) -> str:
    return f"{day.month}/{day.day}/{day.year}"


def between_date(day: date) -> str:
    return f"{day.strftime('%b')} {day.day}, {day.year}"


def book_page(row: Mapping[str, Any]) -> tuple[str | None, str | None, str | None]:
    """(book_type, book, page) from 'B: OR V: 2642 P: 198', 'V: 426 P: 442' or a Book/Page
    column '1234/567'; zeros and blanks are none."""
    m = _VOLREF.match(row.get("volref") or "")
    if m is not None:
        kind, book, page = m.group(1), m.group(2), m.group(3)
    else:
        col = (row.get("cols") or {}).get("Book/Page") or {}
        vals = col.get("values") or []
        m2 = _BOOKPAGE.match(vals[0]) if vals else None
        kind, book, page = (None, m2.group(1), m2.group(2)) if m2 else (None, None, None)
    if not book or not page or book.strip("0") == "" or page.strip("0") == "":
        return None, None, None
    return kind, book, page


def side_roles(spec: CodeSpec, grantors: Sequence[str], grantees: Sequence[str]) -> tuple[str, str]:
    if spec.creditor_side is not None:
        pat = CREDITOR_NAMES[spec.creditor_side]
        g = any(pat.search(n.upper()) for n in grantors)
        e = any(pat.search(n.upper()) for n in grantees)
        if g != e:
            return ("creditor", "debtor") if g else ("debtor", "creditor")
    return spec.grantors, spec.grantees


def _column(row: Mapping[str, Any], prefix: str) -> dict[str, Any]:
    for label, col in (row.get("cols") or {}).items():
        if label == prefix or label.startswith(prefix):
            return dict(col)
    return {"count": 0, "values": []}


# --- adapter -----------------------------------------------------------------------------


class TylerSelfService(Adapter):
    """Base class; adapter_for() makes one subclass per county config."""

    config: ClassVar[TylerConfig]
    source_id: ClassVar[str] = "tyler_selfservice.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(self, client: TylerClient | None = None) -> None:
        self.cfg = self.config
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            if interval < MIN_INTERVAL_FLOOR_S:
                raise ConfigError(f"{self.source_id}: min_interval_s below {MIN_INTERVAL_FLOOR_S}")
            client = TylerClient(min_interval_s=interval, timeout_s=120.0,
                                 session=SessionTransport())  # fmt: skip
        self.client = client
        self._ready = False

    # -- provenance -----------------------------------------------------------------------

    def source_row(self) -> Mapping[str, Any]:
        t = self.cfg.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": self.cfg.fips,
            "access_method": self.access_method,
            "base_url": self.cfg.base_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per calendar day, first_day through index_lag_days ago."""
        first = self.cfg.first_day
        if first is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in {self.cfg.path} (owner decision: "
                "how far back to load); build chosen days with params day=YYYY-MM-DD"
            )
        last = self.client.now().astimezone(UTC).date() - timedelta(days=self.cfg.index_lag_days)
        day = first
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    # -- fetch ----------------------------------------------------------------------------

    def _url(self, path: str) -> str:
        return self.cfg.base_url + path

    def _checked(self, resp: Response, where: str) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        check_challenge(text, where)
        if self.client.threshold_reached():
            raise SearchRefused(f"{where}: the site reports its search threshold reached")
        if resp.status == 405:
            raise SessionLost(f"HTTP 405 from {where}")
        if resp.status != 200:
            # the page's own words, so a refusal can be told from a block page in the log
            raise RuntimeError(f"HTTP {resp.status} from {where}: {_text(text)[:160]!r}")
        return text

    def _new_session(self) -> None:
        """Drop the cookies; the next search accepts the disclaimer again."""
        if self.client.session is not None:
            self.client.session.jar.clear()
        self._ready = False

    def _handshake(self) -> None:
        """Accept the disclaimer and open the search form (once per session)."""
        url = self._url("user/disclaimer")
        self._checked(self.client.get_with(url, {}), url)
        accepted = self._checked(self.client.post_with(url, [], JSON_ACCEPT), url + " (accept)")
        if accepted.strip() != "true":
            raise SearchRefused(f"{url}: disclaimer accept returned {accepted[:80]!r}")
        form_url = self._url(f"search/{self.cfg.search_id}")
        form = self._checked(self.client.get_with(form_url, {}), form_url)
        if f'name="field_{self.cfg.date_field}_DOT_StartDate"' not in form:
            raise SearchRefused(f"{form_url}: no field_{self.cfg.date_field} date field")
        self._ready = True

    def _search(self, day: date) -> int:
        """Post the one-day search; the number of result pages."""
        url = self._url(f"searchPost/{self.cfg.search_id}")
        f = f"field_{self.cfg.date_field}_DOT_"
        fields = [(f + "StartDate", site_date(day)), (f + "EndDate", site_date(day))]
        for attempt in (0, 1):
            if not self._ready:
                self._handshake()
            text = self._checked(self.client.post_with(url, fields, JSON_ACCEPT), url)
            try:
                reply = json.loads(text)
            except ValueError:
                reply = None
            if isinstance(reply, dict):
                if reply.get("validationMessages"):
                    raise SearchRefused(f"{url}: {reply['validationMessages']}")
                return int(reply.get("totalPages") or 0)
            # Not JSON: the session (or the disclaimer cookie) expired. Accept again once.
            self._ready = False
            if attempt:
                raise SearchRefused(f"{url}: no JSON reply ({text[:80]!r})")
        raise AssertionError("unreachable")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N rows of each type. A day
        whose session is lost part way (HTTP 405) is read again, whole, in a new session once."""
        for attempt in (0, 1):
            try:
                return self._fetch_day(request)
            except SessionLost:
                if attempt:
                    raise
                self._new_session()
        raise AssertionError("unreachable")

    def _fetch_day(self, request: FetchRequest) -> Fetched:
        cfg = self.cfg
        day = date.fromisoformat(request.params["day"])
        pages = self._search(day)
        rows: list[dict[str, Any]] = []
        total: int | None = None
        for n in range(1, pages + 1):
            url = self._url(f"searchResults/{cfg.search_id}?page={n}")
            page = self._checked(self.client.get_with(url, AJAX), url)
            between = parse_between(page)
            if between is not None and between != (between_date(day), between_date(day)):
                raise SearchRefused(f"{url}: results are for {between}, not {day}")
            showing = parse_showing(page)
            if showing is not None:
                total = showing[2]
            rows.extend(parse_rows(page))
        # Excluded types are dropped here, before anything is stored (data minimization).
        kept = [r for r in rows if norm_desc(r.get("desc") or "") not in cfg.excluded_desc]
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            limited = []
            for r in kept:
                seen[norm_desc(r.get("desc") or "")] += 1
                if seen[norm_desc(r.get("desc") or "")] <= int(limit):
                    limited.append(r)
            kept = limited
        for r in kept:
            spec = cfg.by_desc.get(norm_desc(r.get("desc") or ""))
            r["related"] = None
            if spec is not None and spec.ref is not None and r.get("docid"):
                url = self._url(f"search/loadRelatedDocuments/{cfg.search_id}/{r['docid']}")
                page = self._checked(self.client.post_with(url, [], AJAX), url)
                r["related"] = parse_related(page)
        body = {
            "day": day.isoformat(),
            "search_id": cfg.search_id,
            "pages": pages,
            "total": total,
            "listed": len(rows),
            "limited": limit is not None,
            "rows": kept,
        }
        search = self._url(f"searchPost/{cfg.search_id}")
        return Fetched(
            source_id=self.source_id,
            request=f"{search}?{cfg.date_field}={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Grantor/grantee names become pseudonyms (entity suffixes kept); legal descriptions
        become a test lot (they can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for label, col in r["cols"].items():
                if label.startswith(("Grantor", "Grantee")):
                    col["values"] = [pseudonym("name", v) for v in col["values"]]
                elif label.startswith("Legal"):
                    col["values"] = [
                        v if v.upper().startswith("NO LEGAL") else "LOT 1 TEST SUBDIVISION"
                        for v in col["values"]
                    ]
        return canonical_json(data)

    # -- normalize ------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        day = date.fromisoformat(data["day"])
        today = fetched.retrieved_at.astimezone(UTC).date()
        if (
            not data.get("limited")
            and data.get("total") is not None
            and data["total"] != data["listed"]
        ):
            ctx = RecordContext(fetched, self.cfg.fips, f"day-{data['day']}", "day_search",
                                {"day": data["day"], "total": data["total"]})  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact(
                "data_issue",
                issue_code="result_count_mismatch",
                target_table="instrument",
                detail={"day": data["day"], "total": data["total"], "listed": data["listed"]},
            )
        excluded = self.cfg.excluded_desc
        docs: dict[str, list[Mapping[str, Any]]] = {}
        for r in data["rows"]:
            key = r.get("number") or r.get("docid") or ""
            if key:
                docs.setdefault(key, []).append(r)
        for key, rows in docs.items():
            # One number, several titles (California: "DEED OF TRUST" and "ASSIGNMENT" of
            # rents, DOC146S753/754): one instrument. A document any of whose titles is
            # excluded is not loaded at all.
            if any(norm_desc(r.get("desc") or "") in excluded for r in rows):
                continue
            yield from self._row(fetched, day, today, key, self.primary(rows), rows)

    def primary(self, rows: list[Mapping[str, Any]]) -> Mapping[str, Any]:
        """The title that types a document listed under several: the first in PRIMARY_TYPES
        order (the deed of trust, not the assignment of rents that rides with it), else the
        first listed."""
        by_desc = self.cfg.by_desc

        def rank(r: Mapping[str, Any]) -> int:
            spec = by_desc.get(norm_desc(r.get("desc") or ""))
            t = spec.doc_type if spec else ""
            return PRIMARY_TYPES.index(t) if t in PRIMARY_TYPES else len(PRIMARY_TYPES)

        return min(rows, key=rank)

    def instrument_uid(self, number: str | None, book: tuple[str | None, str | None, str | None],
                       docid: str | None) -> str:  # fmt: skip
        if number:
            return f"{self.source_id}:{number}"
        kind, vol, page = book
        if vol and page:
            return f"{self.source_id}:{kind or 'V'}{vol}-{page}"
        return f"{self.source_id}:{docid}"

    def _row(
        self,
        fetched: Fetched,
        day: date,
        today: date,
        key: str,
        r: Mapping[str, Any],
        doc: list[Mapping[str, Any]] | None = None,
    ) -> Iterator[NormalizedRow]:
        cfg = self.cfg
        ctx = RecordContext(fetched, cfg.fips, key, "recorder_entry", dict(r))
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=code,
                target_table=table,
                detail={"document": key, **detail},
            )

        desc = r.get("desc") or ""
        titles = [d.get("desc") or "" for d in doc or [r]]
        if len(set(titles)) > 1:
            yield issue("conflicting_doc_types", "instrument", doc_types=titles, typed_as=desc)
        rec_col = _column(r, "Recording Date")["values"]
        recorded_on = us_date(rec_col[0] if rec_col else r.get("stamp")) or day
        if not desc:
            yield issue("missing_doc_type_or_recorded_date", "instrument", desc=desc)
            return
        if recorded_on != day:
            yield issue("recorded_date_mismatch", "instrument", searched=str(day),
                        listed=str(recorded_on))  # fmt: skip
        if recorded_on > today:
            yield issue("recorded_after_retrieval", "instrument", recorded=str(recorded_on))
            return
        spec = cfg.by_desc.get(norm_desc(desc))
        if spec is None:
            yield issue("unknown_doc_code", "instrument", desc=desc)
            spec = CodeSpec("", desc, "OTHER", "other", "other", None, None)
        doc_col = _column(r, "Document Date")["values"]
        legal = _column(r, "Legal Description")
        legal_text = " | ".join(
            v for v in legal["values"] if v and not v.upper().startswith("NO LEGAL")
        )
        number = r.get("number")
        bp = book_page(r)
        uid = self.instrument_uid(number, bp, r.get("docid"))
        digits = re.sub(r"\D", "", number or "")
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=bp[0],
            book=bp[1],
            page=bp[2],
            doc_type_raw=desc,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Document numbers run in recording order within a county's year prefix.
            recorded_seq=int(digits) if digits and len(digits) <= 18 else None,
            executed_on=us_date(doc_col[0]) if doc_col else None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=legal_text or None,
        )
        grantors = _column(r, "Grantor")
        grantees = _column(r, "Grantee")
        for label, col in (
            ("Grantor", grantors),
            ("Grantee", grantees),
            ("Legal Description", legal),
        ):
            if int(col["count"]) > len(col["values"]):
                # The site lists at most 5 names (or legal lines) of a longer list.
                table = "instrument" if label == "Legal Description" else "instrument_party"
                yield issue("index_list_truncated", table, column=label,
                            count=int(col["count"]), listed=len(col["values"]))  # fmt: skip
        if not grantors["values"] and not grantees["values"]:
            yield issue("no_parties_indexed", "instrument_party", desc=desc)
        g_role, e_role = side_roles(spec, grantors["values"], grantees["values"])
        seen: dict[str, set[str]] = defaultdict(set)
        for side, role, names in (("grantor", g_role, grantors["values"]),
                                  ("grantee", e_role, grantees["values"])):  # fmt: skip
            for raw in names:
                name = " ".join(str(raw).split())
                if not name or name in seen[role]:
                    continue
                seen[role].add(name)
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
        if spec.ref is None:
            return
        related = r.get("related")
        if related is None:
            yield issue("related_documents_missing", "instrument_ref", desc=desc)
            return
        targets = []
        lien_types = set(doc_types().encumbrances)
        for link in related:
            target = cfg.by_desc.get(norm_desc(link.get("desc") or ""))
            if target is None or target.doc_type not in lien_types or not link.get("number"):
                continue
            to_uid = f"{self.source_id}:{link['number']}"
            if to_uid != uid and to_uid not in targets:
                targets.append(to_uid)
        if not targets:
            yield issue("ref_target_not_found", "instrument_ref", desc=desc,
                        related=[x.get("desc") for x in related])  # fmt: skip
        for to_uid in targets:
            yield ctx.fact(
                "instrument_ref",
                from_uid=uid,
                to_uid=to_uid,
                ref_type=spec.ref,
                scope_parcel_uid=None,
                method="index_xref",
            )

    # -- health ---------------------------------------------------------------------------

    def health(self) -> HealthReport:
        try:
            pages = self._search(HEALTH_DAY)
            shape: tuple[str, ...] = ()
            if pages:
                url = self._url(f"searchResults/{self.cfg.search_id}?page=1")
                rows = parse_rows(self._checked(self.client.get_with(url, AJAX), url))
                shape = tuple(sorted({label for r in rows for label in r["cols"]}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(
            self.source_id, True, datetime.now(UTC), f"ok ({pages} result pages)", shape
        )


def adapter_for(cfg: TylerConfig) -> type[TylerSelfService]:
    sid = cfg.source_id
    return type(
        "Tyler_" + sid.replace(".", "_"),
        (TylerSelfService,),
        {"config": cfg, "source_id": sid, "__module__": __name__},
    )


def all_tyler_selfservice_adapters(directory: Path = RECORDERS_DIR) -> list[type[TylerSelfService]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
