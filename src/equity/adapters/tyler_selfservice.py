"""Tyler Technologies "Self-Service" recorder search: one generic adapter, one config per county.

County clerks and recorders on Tyler's hosted Self-Service (<county>county<st>-web.tylerhost.net
/web/, in Texas and six other states) publish their official public records index behind a
click-through disclaimer. Each county is a YAML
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

A county whose heading is "[legal description •] type", with the document number in a column
of its own (Rio Arriba NM), takes `row_layout: legal_heading`: the number is read from that
column and the heading's legal from the heading.

A county can lay its result rows out otherwise (`row_layout: parties_heading`, Garfield WA):
the heading is "number • grantors • grantees" (names apart by non-breaking spaces) and no
column gives the type or the date. Then the type is read from each row's own page, and a row
whose heading has one group of names, which could be either side, is put to the form's own
Grantor and then Grantee name field (the same day):

    GET  {base}document/{document id}?search={search_id}
                                                      the document page: its Document Type
    POST {base}searchPost/{search_id}                 the day and field_GrantorID (or
                                                      field_GranteeID) = the group's first
                                                      name: the side whose search lists the
                                                      row; neither, and the names are kept
                                                      with role other (party_side_unknown)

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

Two settings a county can add:

- detail_doc_types: the doc types whose own document page is read too (one GET each). Wayne
  NY's clerk docket shows a judgment's or tax lien's creditor and debtor with their addresses,
  the court, the dates rendered and docketed, and the damages, costs and total; other counties
  show a mortgage's loan amount or a deed's price. detail_amount_fields names the labels that
  hold the amount, in order ("Total" when not given): a lien's amount is stored as
  principal_amount, a deed's as consideration, the date rendered as executed_on, and an
  address goes to the party of the same name; the rest stays in the source record.
- ca_intermediate: a certificate in config/ca_intermediates/ that the site's server leaves out
  of its TLS chain. It only completes the chain: verification still has to reach a trusted
  root (tls_context).
"""

from __future__ import annotations

import html
import http.cookiejar
import json
import re
import ssl
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response, decode_body
from equity.adapters.recorder_platform import money
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import CONFIG_DIR, doc_types, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES, REF_TYPES
from equity.schema.ids import stable_id

PLATFORM = "tyler_selfservice"
RECORDERS_DIR = CONFIG_DIR / "recorders"
CA_DIR = CONFIG_DIR / "ca_intermediates"
# Fields replaced with pseudonyms when recording fixtures (scrub_fixture does it per row).
PII_FIELDS: tuple[str, ...] = ("values",)
ROLES = frozenset({"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary",
                   "creditor", "debtor", "assignor", "assignee", "other"})  # fmt: skip
# A site-side safety limit: the result page sets this header (its script then reloads).
THRESHOLD_HEADER = "isthresholdreached"
MIN_INTERVAL_FLOOR_S = 2.0
# Sample day used by health(): a weekday (the search itself is what is checked).
HEALTH_DAY = date(2026, 12, 1)
# The title that types a document listed under several (one number), in this order: the lien or
# conveyance, then what clears it, then the debts; ancillary titles (assignments of rents,
# requests for notice, fixture filings) never type a document that has one of these.
PRIMARY_TYPES = ("MORTGAGE", "DEED_OF_TRUST", "LAND_CONTRACT", "DEED", "RELEASE",
                 "PARTIAL_RELEASE", "ABSTRACT_OF_JUDGMENT", "JUDGMENT_LIEN", "TAX_LIEN_FEDERAL",
                 "TAX_LIEN_STATE", "MECHANICS_LIEN", "STATUTORY_LIEN", "HOA_LIEN", "LIS_PENDENS",
                 "MODIFICATION", "SUBORDINATION", "ASSIGNMENT")  # fmt: skip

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
    r"/cdn-cgi/challenge-platform/|_Incapsula_Resource|<title>\s*Just a moment\.\.\."
    r'|id="PAGE_CHECK_HUMAN"',  # Tyler's "check human" page (seen on EagleWeb, 2026-12-22)
    re.I,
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
# B: OR V: 2642 P: 198, or spelled out: Book: OR Volume: 2596 Page: 116, Vol: P:, or Michigan's
# liber: L: 699 P: 1777
_VOLREF = re.compile(
    r"^(?=(?:B(?:ook)?|V(?:ol(?:ume)?)?|L(?:iber)?|P(?:age)?):)"
    r"(?:B(?:ook)?:\s*([^\s:]+)\s*)?(?:(?:V(?:ol(?:ume)?)?|L(?:iber)?):\s*([^\s:]*)\s*)?"
    r"(?:P(?:age)?:\s*([^\s:]*))?$"
)
# Every page of the instrument as its own group, all in one book and volume (Lavaca TX):
# "B: ORB V: 1043 P: 23 B: ORB V: 1043 P: 24 B: ORB V: 1043 P: 25". The first group is the
# instrument's own volume and first page.
_VOLREF_PAGES = re.compile(
    r"^(B:\s*(\S+)\s+V:\s*(\S+)\s+P:\s*\S+)(?:\s+B:\s*\2\s+V:\s*\3\s+P:\s*\S+)+$"
)
TEST_APN = "000-000-00"  # what scrub_fixture writes for a parcel number
_BOOKPAGE = re.compile(r"^(\d+)\s*/\s*(\d+)$")
_TAG = re.compile(r"<[^>]+>")
_CATEGORY = re.compile(r"^(.*\S)\s*\([^()]*\)$")
# Heading part naming the book type alone: "BT: REAL ESTATE" (Montrose CO).
_BOOK_TYPE = re.compile(r"^BT:\s")
# Book type, book and page heading the row, before the number (Cleveland OK):
# "BT: RB B: 6809 P: 1221".
_BT_BOOK_PAGE = re.compile(r"^BT:\s*(\S+)\s+B:\s*(\S+)\s+P:\s*(\S+)$")
# Result row layouts: labelled columns under a "number • [book] type [• stamp]" heading
# (most counties), the parties in the heading and the type on the document page, or a
# "[legal •] type" heading over a Document Number column (legal_heading).
LAYOUTS = ("columns", "parties_heading", "legal_heading")
# The document page's index box: a "Document Type" divider, then the type.
_DOC_TYPE = re.compile(r'role="heading"[^>]*>\s*Document Type\s*</li>\s*<li[^>]*>(.*?)</li>', re.S)
# A labelled value of the document page: "<strong>Total:</strong> </div> <div>$1,700.00</div>";
# several values (two creditors, their address lines) are list items, in the same order.
_FIELD = re.compile(r"<strong\s*>([^<]*?):?\s*</strong>\s*</div>\s*<div[^>]*>(.*?)</div>", re.S)
_ITEM = re.compile(r"<li\s*>(.*?)</li>", re.S)
# The parties, as the counties label them: the side each is.
DETAIL_SIDES = {"Creditor": "Creditor", "Debtor": "Debtor",
                "Petitioner": "Creditor", "Respondent": "Debtor"}  # fmt: skip
# Orleans NY lists the parties in tables: a label and a value per cell.
_TR = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(
    r'class="ui-block-a-uneven"\s*>(.*?)</span>\s*<span class="ui-block-b-uneven"\s*>(.*?)</span>',
    re.S,
)
# A mortgage "for one dollar" (or ten) states no loan amount: it is the customary nominal sum.
NOMINAL = Decimal(10)
DETAIL_FIELDS = ("County Docketed", "Court Rendered", "Date Rendered", "Date Docketed", "Damages",
                 "Interest", "Costs", "Attorney Fee/Pen", "Total",
                 "Warrant ID/Serial #")  # fmt: skip
_CITY_ST_ZIP = re.compile(r"^(?P<city>.+?),?\s+(?P<st>[A-Z]{2})\s+(?P<zip>\d{5})(?:-?\d{4})?$")
# "Wed Mar 04 00:00:00 EST 2026", as some documents print their dates.
_LONG_DATE = re.compile(r"^[A-Z][a-z]{2} ([A-Z][a-z]{2}) (\d{1,2}) [\d:]+ [A-Z]{3,4} (\d{4})$")
# The search form's name fields, by the column a resolved group of names goes to.
NAME_FIELDS = {"Grantor": "field_GrantorID", "Grantee": "field_GranteeID"}
# A heading's one group of names whose side neither name search showed.
UNSIDED = "Party (side not indexed)"


class CaptchaRequired(RuntimeError):
    """A page carries an active CAPTCHA or bot challenge: the adapter stops, never solves."""


class SessionLost(RuntimeError):
    """HTTP 405 mid-day: the site dropped the session (seen 2026-12-15 on five counties after
    1 to 64 days; the same day then loads in a fresh session)."""


class SearchRefused(RuntimeError):
    """The site refused or changed the search (validation message, threshold, new form)."""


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
    row_layout: str = "columns"
    detail_doc_types: frozenset[str] = frozenset()
    detail_amount_fields: tuple[str, ...] = ("Total",)
    ca_intermediate: Path | None = None
    # EagleWeb only: before this recording day every ", " in a name list separates two parties.
    plain_names_before: date | None = None

    def key(self, desc: str) -> str:
        """The normalized description a row's type is looked up by. Some counties (Andrews)
        print a category after the type in result rows, "DEED (Land Record)", while the
        form's type list says "DEED": a trailing parenthetical is dropped, but only when the
        full description is not itself a configured type ("LOAN FORFEITURES (VA)" is)."""
        full = norm_desc(desc)
        if full in self.by_desc or full in self.excluded_desc:
            return full
        m = _CATEGORY.match(full)
        if m and (m.group(1) in self.by_desc or m.group(1) in self.excluded_desc):
            return m.group(1)
        return full


class ConfigError(ValueError):
    pass


def norm_desc(desc: str) -> str:
    return " ".join(html.unescape(desc).upper().split())


def load_config(path: Path, platform: str = PLATFORM) -> TylerConfig:
    import yaml

    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != platform:
        raise ConfigError(f"{path.name}: platform is not {platform}")
    sid = str(d["source_id"])
    if path.name != f"{sid}.yaml":
        raise ConfigError(f"{path.name}: file name must be {sid}.yaml")
    base = str(d["base_url"])
    # A county-run EagleWeb server may have no https (Muscogee GA).
    schemes = ("https://", "http://") if platform == "tyler_eagleweb" else ("https://",)
    if not (base.startswith(schemes) and base.endswith("/")):
        raise ConfigError(f"{path.name}: base_url must be https and end with /")
    if not re.fullmatch(r"\w+", str(d["date_field"])) or not re.fullmatch(
        r"\w+", str(d["search_id"])
    ):
        raise ConfigError(f"{path.name}: date_field and search_id are identifiers")
    layout = str(d.get("row_layout") or "columns")
    if layout not in LAYOUTS:
        raise ConfigError(f"{path.name}: row_layout must be one of {LAYOUTS}")
    detail = frozenset(str(t) for t in d.get("detail_doc_types") or ())
    if detail - set(DOC_TYPES):
        raise ConfigError(f"{path.name}: detail_doc_types has an unknown value: {sorted(detail)}")
    amounts = tuple(str(x) for x in d.get("detail_amount_fields") or ("Total",))
    ca = d.get("ca_intermediate")
    if ca is not None and not (CA_DIR / str(ca)).is_file():
        raise ConfigError(f"{path.name}: no {ca} in {CA_DIR}")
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
    plain = d.get("plain_names_before")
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
        row_layout=layout,
        detail_doc_types=detail,
        detail_amount_fields=amounts,
        ca_intermediate=None if ca is None else CA_DIR / str(ca),
        plain_names_before=None if plain is None else date.fromisoformat(str(plain)),
    )


def config_paths(directory: Path = RECORDERS_DIR, platform: str = PLATFORM) -> list[Path]:
    """Recorder configs on this platform (other recorder files have their own adapters)."""
    out = []
    for p in sorted(directory.glob("*.yaml")):
        with p.open(encoding="utf-8") as fh:
            head = fh.read(8192)
        if re.search(rf"^platform:\s*{platform}\s*$", head, re.M):
            out.append(p)
    return out


# --- HTTP --------------------------------------------------------------------------------


def tls_context(intermediate: Path) -> ssl.SSLContext:
    """The default verifying context, plus one intermediate certificate for a server that does
    not send it. Partial chains are refused, so the chain must still end at a trusted root."""
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=str(intermediate))
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    return ctx


@dataclass
class SessionTransport:
    """GET and POST transports sharing one cookie jar (the session and the disclaimer
    cookie), keeping the last response's headers for the threshold check."""

    jar: http.cookiejar.CookieJar = field(default_factory=http.cookiejar.CookieJar)
    last_headers: dict[str, str] = field(default_factory=dict)
    context: ssl.SSLContext | None = None

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        handlers: list[urllib.request.BaseHandler] = [urllib.request.HTTPCookieProcessor(self.jar)]
        if self.context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=self.context))
        opener = urllib.request.build_opener(*handlers)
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


def heading_parties(h1: str) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """A parties_heading row's heading, "number • grantors • grantees": the number and the
    name columns. Groups keep their place (an empty one stays empty); a heading with one
    group puts it under UNSIDED, since either side could be the one shown."""
    parts = h1.split("&#149;")
    number = _text(parts[0]) or None
    groups = [[n for n in (_text(x) for x in part.split("&nbsp;")) if n] for part in parts[1:]]
    if len(groups) > 2:
        raise SearchRefused(f"a result heading has {len(groups)} name groups: the layout changed")
    labels = ["Grantor", "Grantee"] if len(groups) == 2 else [UNSIDED] * len(groups)
    cols = {
        label: {"count": len(names), "values": names}
        for label, names in zip(labels, groups, strict=True)
    }
    return number, cols


def parse_rows(page: str, layout: str = "columns") -> list[dict[str, Any]]:
    """Result rows: document id, heading parts and the labelled columns (label -> count,
    values). The heading is number [volume/page or book type] description [recorded stamp],
    the stamp sometimes right after the number; in the parties_heading layout it is the
    number and the names (heading_parties), and the description is read later; in the
    legal_heading layout it is the legal description, if any, then the description, and the
    number is the Document Number column."""
    rows: list[dict[str, Any]] = []
    for chunk in page.split(_ROW_SPLIT)[1:]:
        chunk = chunk.split("<script", 1)[0]
        docid = _DOCID.search(chunk)
        h1 = _H1.search(chunk)
        if layout == "parties_heading":
            number, names = heading_parties(h1.group(1) if h1 else "")
            parts = [number] if number else []
        else:
            names = {}
            parts = [_text(p) for p in h1.group(1).split("&#149;")] if h1 else []
            parts = [p for p in parts if p]
            # A book reference can lead the heading, before the number (Cleveland OK).
            if len(parts) > 1 and _BT_BOOK_PAGE.match(parts[0]):
                parts = [parts[1], parts[0], *parts[2:]]
        legal: list[str] = []
        if layout == "legal_heading":
            # "[legal description •] type" (Rio Arriba NM): the number is read from its column
            # below, and the legal is kept as the row's Legal Description.
            *legal, kind = parts or [""]
            parts = ["", kind] if kind else []
        # The recorded stamp ends the heading in most counties and follows the number in
        # others (Ada ID, Yuma AZ); either way it is not part of the type.
        stamp = next((p for p in parts[1:] if _STAMP.match(p)), None)
        volpart = next(
            (
                p
                for p in parts[1:]
                if _VOLREF.match(p) or _BOOK_TYPE.match(p) or _VOLREF_PAGES.match(p)
            ),
            None,
        )
        pages = _VOLREF_PAGES.match(volpart or "")
        volref = pages.group(1) if pages else volpart
        rest = [p for p in parts[1:] if p not in (volpart, stamp)]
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
        cols.update(names)
        number = parts[0] if parts else None
        desc = " | ".join(rest) if rest else None
        if desc is None and layout == "columns":
            # A heading with the number alone and the type in a Description column (Humboldt CA).
            desc = next(iter(cols.get("Description", {}).get("values") or []), None)
        if layout == "legal_heading":
            number = next(iter(cols.get("Document Number", {}).get("values") or []), None)
            if legal and "Legal Description" not in cols:
                cols["Legal Description"] = {"count": len(legal), "values": legal}
        rows.append(
            {
                "docid": docid.group(1) if docid else None,
                "number": number,
                "volref": volref,
                "desc": desc,
                "stamp": stamp,
                "cols": cols,
            }
        )
    return rows


def parse_doc_type(page: str) -> str | None:
    """The Document Type a document page shows in its index box."""
    m = _DOC_TYPE.search(page)
    return (_text(m.group(1)) or None) if m else None


def parse_detail(page: str, amount_fields: Sequence[str] = ()) -> dict[str, Any]:
    """A judgment's or lien's document page: its labelled fields, and its creditors and debtors
    with their address lines. A party gets an address only when every address label above it
    lists one value per name; a shorter list does not say whose line is missing."""
    fields: dict[str, str] = {}
    blocks: list[tuple[str, list[str], dict[str, list[str]]]] = []
    for label, body in _FIELD.findall(page):
        name = _text(label)
        values = [v for v in (_text(x) for x in _ITEM.findall(body) or [body]) if v]
        if name in DETAIL_FIELDS or name in amount_fields:
            if values:
                fields.setdefault(name, " ".join(values))
        elif re.fullmatch(r"Add\d", name):
            if blocks and values:
                blocks[-1][2][name] = values
        else:
            blocks.append((name, values, {}))
    parties = []
    for side, names, lines in blocks:
        if side not in DETAIL_SIDES:
            continue
        aligned = all(len(v) == len(names) for v in lines.values())
        for i, name in enumerate(names):
            adr = [lines[k][i] for k in sorted(lines)] if aligned else []
            parties.append({"side": DETAIL_SIDES[side], "name": name, "address": adr})
    for row in _TR.findall(page):
        cells = {_text(k).rstrip(": "): _text(v) for k, v in _CELL.findall(row)}
        for label, side in DETAIL_SIDES.items():
            if cells.get(label):
                last = " ".join(cells.get(k, "") for k in ("City", "State", "Zip")).strip()
                adr = [cells.get("Address 1", ""), cells.get("Address 2", ""), last]
                parties.append({"side": side, "name": cells[label], "address": [
                    x for x in adr if x]})  # fmt: skip
    return {"fields": fields, "parties": parties}


def detail_date(value: str | None) -> date | None:
    """'09/15/2026' or 'Wed Mar 04 00:00:00 EST 2026' -> date."""
    m = _LONG_DATE.match(value or "")
    if m is None:
        return us_date(value)
    try:
        return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date()  # noqa: DTZ007 - a day
    except ValueError:
        return None


def detail_address(lines: Sequence[str]) -> dict[str, Any] | None:
    """Address lines ending in "CITY ST ZIP" as an address row; None when they do not."""
    m = _CITY_ST_ZIP.match(lines[-1].upper()) if len(lines) > 1 else None
    if m is None:
        return None
    return normalized_address(" ".join(lines[:-1]), m["city"].strip(), m["st"], m["zip"])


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
    """(book_type, book, page) from 'B: OR V: 2642 P: 198', 'V: 426 P: 442', the spelled-out
    'Book: OR Volume: 2596 Page: 116', 'BT: RB B: 6809 P: 1221' or a Book/Page column
    '1234/567'; zeros and blanks are none."""
    m = _VOLREF.match(row.get("volref") or "")
    bt = _BT_BOOK_PAGE.match(row.get("volref") or "")
    if m is not None:
        kind, book, page = m.group(1), m.group(2), m.group(3)
    elif bt is not None:
        kind, book, page = bt.group(1), bt.group(2), bt.group(3)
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


class TylerIndexBase(Adapter):
    """Shared code of the Tyler recorder platforms (Self-Service here, EagleWeb in
    tyler_eagleweb.py): sessions, challenge checks, row normalization."""

    config: ClassVar[TylerConfig]
    source_id: ClassVar[str] = "tyler.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(self, client: TylerClient | None = None) -> None:
        self.cfg = self.config
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            if interval < MIN_INTERVAL_FLOOR_S:
                raise ConfigError(f"{self.source_id}: min_interval_s below {MIN_INTERVAL_FLOOR_S}")
            ca = self.cfg.ca_intermediate
            session = SessionTransport(context=None if ca is None else tls_context(ca))
            client = TylerClient(min_interval_s=interval, timeout_s=120.0, session=session)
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
        date_input = f'name="field_{self.cfg.date_field}_DOT_StartDate"'
        form = self._checked(self.client.get_with(form_url, {}), form_url)
        if date_input not in form:
            # Rockwall TX answers the first request without it now and then (2026-12-24).
            form = self._checked(self.client.get_with(form_url, {}), form_url)
        if date_input not in form:
            raise SearchRefused(f"{form_url}: no field_{self.cfg.date_field} date field")
        if self.cfg.row_layout == "parties_heading":
            missing = [f for f in NAME_FIELDS.values() if f'name="{f}"' not in form]
            if missing:
                raise SearchRefused(f"{form_url}: no {', '.join(missing)} name field")
        self._ready = True

    def _search(
        self, day: date, names: Sequence[tuple[str, str]] = (), *, refusal_raises: bool = True
    ) -> int | None:
        """Post the one-day search (narrowed by name fields, if given); the number of result
        pages. A validation message raises, or is None when refusal_raises is false."""
        url = self._url(f"searchPost/{self.cfg.search_id}")
        f = f"field_{self.cfg.date_field}_DOT_"
        fields = [(f + "StartDate", site_date(day)), (f + "EndDate", site_date(day)), *names]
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
                    if not refusal_raises:
                        return None
                    raise SearchRefused(f"{url}: {reply['validationMessages']}")
                return int(reply.get("totalPages") or 0)
            # Not JSON: the session (or the disclaimer cookie) expired. Accept again once.
            self._ready = False
            if attempt:
                raise SearchRefused(f"{url}: no JSON reply ({text[:80]!r})")
        raise AssertionError("unreachable")

    def _results(self, day: date, pages: int) -> tuple[list[dict[str, Any]], int | None]:
        """The rows of a posted search's result pages, and the total the site reports."""
        rows: list[dict[str, Any]] = []
        total: int | None = None
        for n in range(1, pages + 1):
            url = self._url(f"searchResults/{self.cfg.search_id}?page={n}")
            page = self._checked(self.client.get_with(url, AJAX), url)
            between = parse_between(page)
            if between is not None and between != (between_date(day), between_date(day)):
                raise SearchRefused(f"{url}: results are for {between}, not {day}")
            showing = parse_showing(page)
            if showing is not None:
                total = showing[2]
            rows.extend(parse_rows(page, self.cfg.row_layout))
        return rows, total

    def _doc_type(self, docid: str | None) -> str | None:
        """parties_heading: the type, from the document's own page."""
        if not docid:
            return None
        url = self._url(f"document/{docid}?search={self.cfg.search_id}")
        return parse_doc_type(self._checked(self.client.get_with(url, {}), url))

    def _resolve_side(self, day: date, row: dict[str, Any]) -> None:
        """parties_heading: a heading with one group of names goes under the side whose name
        search (the day and the group's first name) lists the row; else it stays UNSIDED.
        Run after the day's own pages are read: it replaces the session's search."""
        col = row["cols"].get(UNSIDED)
        if not col or not col["values"] or not row.get("docid"):
            return
        for label, name_field in NAME_FIELDS.items():
            pages = self._search(day, [(name_field, col["values"][0])], refusal_raises=False)
            if pages and any(r.get("docid") == row["docid"] for r in self._results(day, pages)[0]):
                row["cols"][label] = row["cols"].pop(UNSIDED)
                row["side_from"] = name_field
                return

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
        pages = self._search(day) or 0
        rows, total = self._results(day, pages)
        if cfg.row_layout == "parties_heading":
            for r in rows:
                r["desc"] = self._doc_type(r.get("docid"))
        # Excluded types are dropped here, before anything is stored (data minimization).
        kept = [r for r in rows if cfg.key(r.get("desc") or "") not in cfg.excluded_desc]
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            limited = []
            for r in kept:
                seen[cfg.key(r.get("desc") or "")] += 1
                if seen[cfg.key(r.get("desc") or "")] <= int(limit):
                    limited.append(r)
            kept = limited
        for r in kept:
            spec = cfg.by_desc.get(cfg.key(r.get("desc") or ""))
            r["related"] = None
            if spec is not None and spec.ref is not None and r.get("docid"):
                url = self._url(f"search/loadRelatedDocuments/{cfg.search_id}/{r['docid']}")
                page = self._checked(self.client.post_with(url, [], AJAX), url)
                r["related"] = parse_related(page)
            if spec is not None and spec.doc_type in cfg.detail_doc_types and r.get("docid"):
                url = self._url(f"document/{r['docid']}?search={cfg.search_id}")
                page = self._checked(self.client.get_with(url, {}), url)
                r["detail"] = parse_detail(page, cfg.detail_amount_fields)
        if cfg.row_layout == "parties_heading":
            for r in kept:
                self._resolve_side(day, r)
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

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Grantor/grantee names become pseudonyms (entity suffixes kept); legal descriptions
        become a test lot (they can locate a home). A county's rows must each name a type of
        its config: a heading laid out otherwise can carry the parties' names where the type
        goes (Garfield WA's does, read with row_layout: parties_heading), and a config that
        misses this writes nothing."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        cfg: TylerConfig | None = getattr(cls, "config", None)
        if cfg is not None:
            unknown = sum(
                1
                for r in data["rows"]
                if cfg.key(r.get("desc") or "") not in cfg.by_desc
                and cfg.key(r.get("desc") or "") not in cfg.excluded_desc
            )
            if unknown:
                raise ValueError(
                    f"{cfg.source_id}: {unknown} row heading(s) name no configured type; the "
                    "layout may put names there, so no fixture is written"
                )
        for r in data["rows"]:
            for label, col in r["cols"].items():
                if label.startswith(("Grantor", "Grantee", UNSIDED)):
                    col["values"] = [pseudonym("name", v) for v in col["values"]]
                elif label.startswith("Legal"):
                    col["values"] = [
                        v if v.upper().startswith("NO LEGAL") else "LOT 1 TEST SUBDIVISION"
                        for v in col["values"]
                    ]
                elif label.upper().startswith(("APN", "PARCEL")):
                    # A parcel number locates a home as a legal description does (Nye NV).
                    col["values"] = [TEST_APN for _ in col["values"]]
            if r.get("detail"):
                r["detail"]["fields"].pop("Warrant ID/Serial #", None)
                for p in r["detail"]["parties"]:
                    p["name"] = pseudonym("name", p["name"])
                    p["address"] = ["1 TEST ST", "TESTTOWN NY 10001"] if p["address"] else []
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
            # rents, DOC146S753/754; Humboldt "TRUST DEED" and "ASGT RENTS"): one instrument.
            # A document any of whose titles is excluded is not loaded at all.
            if any(self.cfg.key(r.get("desc") or "") in excluded for r in rows):
                continue
            yield from self._row(fetched, day, today, key, self.primary(rows), rows)

    def primary(self, rows: list[Mapping[str, Any]]) -> Mapping[str, Any]:
        """The title that types a document listed under several: the first in PRIMARY_TYPES
        order (the deed of trust, not the assignment of rents that rides with it), else the
        first listed."""
        by_desc = self.cfg.by_desc

        def rank(r: Mapping[str, Any]) -> int:
            spec = by_desc.get(self.cfg.key(r.get("desc") or ""))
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
        spec = cfg.by_desc.get(cfg.key(desc))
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
        detail = r.get("detail") or {"fields": {}, "parties": []}
        # A page that prints $0.00 states no amount.
        amount = next((m for k in cfg.detail_amount_fields
                       if (m := money(detail["fields"].get(k))) is not None), None)  # fmt: skip
        price = spec.doc_type == "DEED"
        if r.get("detail") is not None and not price:
            if amount is None:
                yield issue("lien_amount_missing", "instrument", desc=desc)
            elif amount <= NOMINAL and spec.doc_type in ("MORTGAGE", "DEED_OF_TRUST"):
                yield issue("lien_amount_nominal", "instrument", desc=desc, amount=str(amount))
                amount = None
        rendered = detail_date(detail["fields"].get("Date Rendered"))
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
            executed_on=us_date(doc_col[0]) if doc_col else rendered,
            consideration=amount if price else None,
            principal_amount=None if price else amount,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None if amount is None else "index",
            legal_desc_raw=legal_text or None,
        )
        grantors = _column(r, "Grantor")
        grantees = _column(r, "Grantee")
        unsided = _column(r, UNSIDED)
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
        if not grantors["values"] and not grantees["values"] and not unsided["values"]:
            yield issue("no_parties_indexed", "instrument_party", desc=desc)
        if unsided["values"]:
            # One group of names in the heading, and neither name search showed its side.
            yield issue("party_side_unknown", "instrument_party", names=len(unsided["values"]))
        g_role, e_role = side_roles(spec, grantors["values"], grantees["values"])
        addresses = {(p["side"].lower(), clean(p["name"])): detail_address(p["address"])
                     for p in detail["parties"]}  # fmt: skip
        seen: dict[str, set[str]] = defaultdict(set)
        for side, role, names in (("grantor", g_role, grantors["values"]),
                                  ("grantee", e_role, grantees["values"]),
                                  ("party", "other", unsided["values"])):  # fmt: skip
            for raw in names:
                name = " ".join(str(raw).split())
                if not name or name in seen[role]:
                    continue
                seen[role].add(name)
                nc = classify(name)
                party_id = stable_id(self.source_id, key, side, role, clean(name))
                adr = addresses.get((role, clean(name)))
                if adr is not None:
                    yield NormalizedRow("address", adr)
                yield ctx.fact(
                    "party",
                    party_id=party_id,
                    raw_name=name,
                    party_kind=nc.party_kind,
                    org_form=nc.org_form,
                    org_name_norm=nc.org_name_norm,
                    address_id=adr["address_id"] if adr else None,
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
            target = cfg.by_desc.get(cfg.key(link.get("desc") or ""))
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
            pages = self._search(HEALTH_DAY) or 0
            shape: tuple[str, ...] = ()
            if pages:
                url = self._url(f"searchResults/{self.cfg.search_id}?page=1")
                page = self._checked(self.client.get_with(url, AJAX), url)
                rows = parse_rows(page, self.cfg.row_layout)
                shape = tuple(sorted({label for r in rows for label in r["cols"]}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(
            self.source_id, True, datetime.now(UTC), f"ok ({pages} result pages)", shape
        )


class TylerSelfService(TylerIndexBase):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "tyler_selfservice.base"


def adapter_for(cfg: TylerConfig) -> type[TylerSelfService]:
    sid = cfg.source_id
    return type(
        "Tyler_" + sid.replace(".", "_"),
        (TylerSelfService,),
        {"config": cfg, "source_id": sid, "__module__": __name__},
    )


def all_tyler_selfservice_adapters(directory: Path = RECORDERS_DIR) -> list[type[TylerSelfService]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
