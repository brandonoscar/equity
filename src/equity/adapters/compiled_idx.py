"""Compiled Technologies IDX Search recorder indexes (Ohio and West Virginia county
recorders and clerks): one generic adapter, one config per county.

About 50 county offices in Ohio and West Virginia publish their land-records index on
Compiled Technologies' "IDX Search", an ASP.NET WebForms page built from DevExpress controls,
each on its own host (`<county>.compiled-technologies.com`, a county domain or a bare IP).
Each county is a YAML file in config/recorders/ with `platform: compiled_idx` (one source_id
per county). One partition is a fixed window of span_days recording days:

    GET  Default.aspx                       the search page (sets ASP.NET_SessionId and the
                                            page's view state). A host that shows only the
                                            "IDX Login" form, or a CAPTCHA or bot challenge,
                                            raises and is never attempted.
    POST Default.aspx/setsession            {"id": SESSION_ID}: the page's script posts a
                                            FingerprintJS2 hash of the browser here. Under the
                                            owner's 2026-12-17 ruling the adapter sends one
                                            fixed value instead, the SHA-256 of the project's
                                            declared user agent: never a real browser's
                                            fingerprint, never rotated or randomized.
    POST Default.aspx (callback)            CallToolPanel "Date": the window's From and Thru
                                            dates, which the server keeps in the session.
    POST Default.aspx (callback)            CallFormPanel "Search" with the search key "Date
                                            Range" and no name: the window's rows, 100 to a
                                            page, and "Page 1 of N (M items)".
    POST Default.aspx (postback)            __EVENTTARGET=ExportExcel: every row of that
                                            search as one .xlsx sheet (read with zipfile and
                                            ElementTree; no paging).

A row is one party pair of one instrument: index, date, document type, "book @ page", page
count, Sub (the index side of Name: GRANTOR, GRANTEE, CREDITOR, DEBTOR...), Name, Sub2 (the
side of Other), Other, a description (legal text, sometimes an amount), a cross-reference
date and the instrument number. Rows are grouped by instrument number (by book and page when
the number is blank). A code's roles map the index sides: GRANTOR to `grantors`, GRANTEE to
`grantees`; CREDITOR and DEBTOR are lender and borrower on a code whose roles name a lender,
else creditor and debtor; any other side is other. Rows of excluded types and of
ALWAYS_EXCLUDED names (vital, family, child-support, criminal, medical and military records)
and rows with a vital-records side (GROOM, BRIDE, DECEASED, INFANT) are dropped before anything
is stored. A type not in the config loads as OTHER with the name kept (an unknown_doc_code
data_issue). The index has no parcel id; descriptions are kept as legal text.

Amounts: the clerk writes an amount into the description after the word AMOUNT ("AMOUNT
1,234.56", also after an address or "DEED BOOK n PAGE n"). On AMOUNT_DOC_TYPES (deeds of trust,
mortgages and the judgment, execution and lien types) it is the instrument's principal_amount
(amount_source "index"); a document whose rows show two different amounts keeps none and gets
an amount_ambiguous data_issue. Releases, modifications and every other type keep the text
only: their amount is not what the document secures or orders paid.

A session sometimes answers with the rows of the search before it, and can go on doing so (five
weeks in a row were stored that way). A window whose rows hold a day outside it is asked once
more in a new session; if that answer is wrong too, the window raises and is left for the next
build, never stored.

Pacing: min_interval_s (2 s or more) between requests; the session is opened once per
adapter instance and reused for every window, unless an answer was for other days.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, ClassVar
from xml.etree import ElementTree

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import USER_AGENT, PoliteClient, Response
from equity.adapters.recorder_platform import (
    ALWAYS_EXCLUDED,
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
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "compiled_idx"
# The one value sent to Default.aspx/setsession (owner ruling 2026-12-17): derived from our
# declared user agent, the same on every request and every county.
SESSION_ID = hashlib.sha256(USER_AGENT.encode("utf-8")).hexdigest()
# A window longer than this is refused (the site's own default search is one year).
MAX_SPAN_DAYS = 31
# Fixed sample used by health(): a working week.
HEALTH_SPAN = (date(2026, 11, 30), date(2026, 12, 4))
# The legal text a fixture's descriptions become (they can locate a home).
TEST_LEGAL = "LOT 1 TEST SUBDIVISION"
# The amount the clerk writes after the word AMOUNT in a description (checked 2026-12-18 on
# four weeks of Cabell and Tyler: deeds of trust, judgments, state and federal tax liens).
_AMOUNT = re.compile(r"\bAMOUNT\s*:?\s*\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)(?![\d,.])")
AMOUNT_DOC_TYPES = frozenset(
    ("DEED_OF_TRUST", "MORTGAGE", "COURT_ORDER", "JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT",
     "EXECUTION", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL", "STATUTORY_LIEN", "MECHANICS_LIEN",
     "HOA_LIEN")
)  # fmt: skip

_TOOL = "CallFormPanel$contentSplitter$CallToolPanel"
_DATES = _TOOL + "$rc$T0G0I0_ITC$DateLayout$"
_DATES_ID = "CallFormPanel_contentSplitter_CallToolPanel_rc_T0G0I0_ITC_DateLayout_"
_KEY = _TOOL + "$cboKey"
_KEY_ID = "CallFormPanel_contentSplitter_CallToolPanel_cboKey"
_NAME_FIELDS = ("txtLname", "txtFname", "txtMname", "txtFirm")
_INPUT = re.compile(r"<input([^>]*)>")
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_ITEMS = re.compile(r"Page \d+ of \d+ \((\d+) items?\)")
_NONE = re.compile(r">\s*0 Instruments\s*<|No data to (?:paginate|display)")
_LOGIN_ONLY = re.compile(r"<title>\s*IDX Login\b", re.I)
_TITLE = re.compile(r"<title>\s*(.*?)\s*</title>", re.S | re.I)
_LIST = r"createControl\(ASPxClientListBox,'{cid}_DDD_L'.*?'itemsInfo':(\[.*?\])\}}"
_GRID_ROW = r'<tr[^>]*id="{gid}_DXDataRow\d+"[^>]*>(.*?)</tr>'
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_RESULTS = "CallFormPanel_contentSplitter_grd"
_GRID_HEADER = re.compile(rf'id="{_RESULTS}_col\d+"[^>]*>(.*?)</td>', re.S)
# Rows on one page of the results grid; the "grid" results mode pages through them.
GRID_PAGE = 100
_RESULTS_UNIQUE = "CallFormPanel$contentSplitter$grd"
_GRID_CONTROL = f"createControl(ASPxClientGridView,'{_RESULTS}'"
_STATE_KEY = "'stateObject':"
_PAGE_INDEX = re.compile(r"'pageIndex':(-?\d+)")
# The pager's "next page" button, as the grid's own script sends it (DevExpress callback
# arguments: each one is its length, a bar and its text).
_NEXT_PAGE = "12|PAGERONCLICK3|PBN"
_TAG = re.compile(r"<[^>]+>")
_BOOK_PAGE = re.compile(r"^\s*(\S+)\s*@\s*(\S+)\s*$")
_XL = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
# Export column headers and the row keys they become.
COLUMNS = {
    "Index": "seq", "Status": "status", "Date": "date", "Document": "type",
    "Book Page": "book_page", "Pages": "pages", "Sub": "sub", "Name": "name", "Sub2": "sub2",
    "Other": "other", "Description": "description", "Cross Date": "cross_date",
    "Instrument": "instrument",
}  # fmt: skip
# The creditor/debtor index (West Virginia's liens, judgments, deeds of trust and releases):
# CREDITOR is the lender on a code whose roles name one, else the creditor.
FIXED_SIDES = {"CREDITOR": ("creditor", "lender"), "DEBTOR": ("debtor", "borrower")}
# Sides of the vital-records indexes (marriages, births, deaths): a row with one is dropped
# before anything is stored, whatever its type (data minimization).
VITAL_SIDES = frozenset({"GROOM", "BRIDE", "DECEASED", "INFANT"})


class SearchRefused(RuntimeError):
    """The site answered a step with something other than what the flow expects."""


@dataclass(frozen=True)
class IdxConfig:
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
    excluded: Mapping[str, str]
    terms: Mapping[str, Any]
    # "export": every row from the Excel export; "grid": an older build that exports only
    # PDF, read from the search answer's results grid, GRID_PAGE rows a page, paged with the
    # grid's own "next page" callback.
    results: str = "export"

    @property
    def search_url(self) -> str:
        return self.base_url + "Default.aspx"


def load_config(d: Mapping[str, Any]) -> IdxConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    codes = code_specs(d.get("codes") or {}, "grantors", "grantees", where)
    excluded = {str(k): str(v) for k, v in (d.get("exclude_codes") or {}).items()}
    both = sorted(set(excluded) & set(codes))
    if both:
        raise ValueError(f"{where}: types both mapped and excluded: {both}")
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    span = int(d["span_days"])
    if not 1 <= span <= MAX_SPAN_DAYS:
        raise ValueError(f"{where}: span_days must be 1 to {MAX_SPAN_DAYS}")
    fips = str(d["county_fips"])
    if not re.fullmatch(r"(39|54)\d{3}", fips):
        raise ValueError(f"{where}: county_fips must be an Ohio or West Virginia county")
    base = str(d["base_url"])
    if not re.fullmatch(r"https?://[^/\s]+/(?:[A-Za-z]+/)?", base):
        raise ValueError(f"{where}: base_url is the folder of Default.aspx, ending in /")
    results = str(d.get("results", "export"))
    if results not in ("export", "grid"):
        raise ValueError(f"{where}: results is export or grid")
    return IdxConfig(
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
        excluded=excluded,
        terms=d["terms"],
        results=results,
    )


def span_partitions(
    source_id: str, first_day: date | None, today: date, lag_days: int, span_days: int
) -> Iterator[dict[str, str]]:
    """Fixed windows of span_days days from first_day, newest first; only windows that end
    at least lag_days before today, so a window's bounds never change between runs."""
    if first_day is None:
        raise RuntimeError(
            f"{source_id}: first_day is not set in config/recorders/{source_id}.yaml (owner "
            "decision: how far back to load); build chosen days with params day=YYYY-MM-DD"
        )
    last = today - timedelta(days=lag_days)
    windows = []
    start = first_day
    while start + timedelta(days=span_days - 1) <= last:
        end = start + timedelta(days=span_days - 1)
        windows.append({"from": start.isoformat(), "to": end.isoformat()})
        start = end + timedelta(days=1)
    yield from reversed(windows)


# --- parsing -----------------------------------------------------------------------------


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def callback_text(body: str) -> str:
    """A DevExpress callback answer (`s/*DX*/({'id':0,'result':'...'})`) with its JavaScript
    string escapes undone, so the HTML it carries can be searched."""
    return (
        body.replace("\\r\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\'", "'")
        .replace('\\"', '"')
        .replace("\\/", "/")
    )


def form_fields(page: str) -> dict[str, str]:
    """Every named input of the page's form but its submit buttons, with its value."""
    out = {}
    for attrs in _INPUT.findall(page):
        a = dict(_ATTR.findall(attrs))
        if "name" in a and a.get("type") != "submit":
            out[html.unescape(a["name"])] = html.unescape(a.get("value", ""))
    return out


def list_items(page: str, client_id: str) -> list[str]:
    """The values of a DevExpress combo box's list (its itemsInfo)."""
    m = re.search(_LIST.format(cid=re.escape(client_id)), page, re.S)
    if m is None:
        return []
    return re.findall(r"'value':'((?:[^'\\]|\\.)*)'", m.group(1))


def grid_column(page: str, grid_id: str) -> list[str]:
    """The second cell of each data row of a selection grid (the document type list is
    CallFormPanel_contentSplitter_tabSelection_grdTypes)."""
    rows = re.compile(_GRID_ROW.format(gid=re.escape(grid_id)), re.S).findall(page)
    out = []
    for r in rows:
        cells = [_text(c) for c in _CELL.findall(r)]
        if len(cells) >= 2 and cells[1]:
            out.append(cells[1])
    return out


def grid_rows(answer: str) -> list[dict[str, str]]:
    """The rows of the search answer's results grid (one party per row: no Sub2 or Other),
    keyed like the export's."""
    header = [_text(h) for h in _GRID_HEADER.findall(answer)]
    if not {"Date", "Document", "Sub", "Name", "Instrument"} <= set(header):
        raise SearchRefused(f"grid columns changed: {header}")
    out = []
    for n, row in enumerate(re.findall(_GRID_ROW.format(gid=_RESULTS), answer, re.S), start=1):
        cells = [_text(c) for c in _CELL.findall(row)]
        r = dict.fromkeys(COLUMNS.values(), "")
        r["seq"] = str(n)
        for name, value in zip(header, cells, strict=False):
            if name in COLUMNS and name != "Index":
                r[COLUMNS[name]] = value
        out.append(r)
    return out


def grid_state(answer: str) -> tuple[str, int]:
    """(the results grid's client state as JSON, its page index) from a search answer (the
    grid's createControl call) or a paging answer (the state comes first). The grid posts
    this state back, under its own name, with each callback."""
    start = answer.find(_GRID_CONTROL)
    at = answer.find(_STATE_KEY, max(start, 0))
    if at < 0:
        raise SearchRefused("the results grid carries no state")
    depth, i = 0, at + len(_STATE_KEY)
    for end in range(i, len(answer)):
        if answer[end] == "{":
            depth += 1
        elif answer[end] == "}":
            depth -= 1
            if depth == 0:
                break
    else:
        raise SearchRefused("the results grid's state is cut off")
    try:
        state = json.loads(answer[i : end + 1].replace("'", '"'))
    except ValueError as exc:
        raise SearchRefused(f"the results grid's state does not parse: {exc}") from exc
    page = _PAGE_INDEX.search(answer, end)
    return json.dumps(state, separators=(",", ":")), int(page.group(1)) if page else -1


def item_count(page: str) -> int | None:
    """M of "Page 1 of N (M items)", 0 for "0 Instruments", else None."""
    m = _ITEMS.search(page)
    if m is not None:
        return int(m.group(1))
    return 0 if _NONE.search(page) else None


def excel_day(value: str) -> date | None:
    """An export date cell: an Excel serial day (46328) or MM/DD/YYYY text."""
    v = value.strip()
    if re.fullmatch(r"\d{5}(?:\.0+)?", v):
        return date(1899, 12, 30) + timedelta(days=int(float(v)))
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(?: .*)?", v)
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def other_days(rows: Iterable[Mapping[str, str]], first: date, last: date) -> list[date]:
    """The recording days of these rows that were not asked for, in order. A row with no readable
    day says nothing."""
    days = {d for r in rows if (d := excel_day(r["date"])) is not None}
    return sorted(d for d in days if not first <= d <= last)


def xlsx_rows(content: bytes) -> list[dict[str, str]]:
    """The export's sheet as dicts keyed by COLUMNS (header row first in the sheet)."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            # The county's own export (as fhfa_hpi and person_lists read theirs).
            strings = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))  # noqa: S314
            for si in strings.iter(f"{_XL}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{_XL}t")))
        sheet = ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml"))  # noqa: S314
    table: list[dict[str, str]] = []
    for row in sheet.iter(f"{_XL}row"):
        cells: dict[str, str] = {}
        for c in row.iter(f"{_XL}c"):
            col = re.sub(r"\d", "", c.get("r", ""))
            v = c.find(f"{_XL}v")
            inline = c.find(f"{_XL}is")
            if c.get("t") == "s" and v is not None and v.text is not None:
                val = shared[int(v.text)]
            elif inline is not None:
                val = "".join(t.text or "" for t in inline.iter(f"{_XL}t"))
            else:
                val = "" if v is None or v.text is None else v.text
            cells[col] = val
        table.append(cells)
    if not table:
        return []
    header = {col: COLUMNS[name] for col, name in table[0].items() if name in COLUMNS}
    if set(header.values()) != set(COLUMNS.values()):
        raise SearchRefused(f"export columns changed: {sorted(table[0].values())}")
    return [{key: " ".join(r.get(col, "").split()) for col, key in header.items()}
            for r in table[1:]]  # fmt: skip


def description_amounts(value: str) -> set[Decimal]:
    """Every amount written after AMOUNT in a description ("AMOUNT 1,234.56"), but zero and
    any too large for the instrument table."""
    found = {Decimal(m.replace(",", "")) for m in _AMOUNT.findall(value.upper())}
    return {a for a in found if 0 < a < Decimal(10) ** 12}


def book_page(value: str) -> tuple[str | None, str | None]:
    m = _BOOK_PAGE.match(value)
    return (None, None) if m is None else (m.group(1), m.group(2))


def instrument_key(r: Mapping[str, str]) -> str:
    """The instrument number, else "book@page" (some old rows have no number)."""
    if r["instrument"].strip():
        return r["instrument"].strip()
    book, page = book_page(r["book_page"])
    return f"{book}@{page}" if book and page else ""


def sides_of(rows: Sequence[Mapping[str, str]]) -> dict[str, list[str]]:
    """{index side: names in first-seen order} of one instrument's party-pair rows."""
    out: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        for side, name in ((r["sub"], r["name"]), (r["sub2"], r["other"])):
            side = side.strip().upper()
            name = " ".join(name.split())
            if side and name and name not in out[side]:
                out[side].append(name)
    return dict(out)


# The tax lien types that do not say whose lien it is ("TAX LIEN", "NOTICE OF TAX LIEN", "TAX
# LIEN NO FEE"), and the names that do. Checked 2026-12-22 on 3,400 of them in eight counties:
# all but a few name the state tax department or the IRS.
PLAIN_TAX_LIEN = re.compile(r"^(?:NOTICE OF )?TAX LIENS?(?: NO (?:FEE|CHARGE|CHRG))?$", re.I)
TAX_CREDITORS = {
    "TAX_LIEN_FEDERAL": re.compile(r"INTERNAL REVENUE|\bIRS\b|^UNITED STATES\b", re.I),
    "TAX_LIEN_STATE": re.compile(
        r"\bSTATE TAX\b|\b(?:WEST VIRGINIA|WV) (?:DEP(?:ARTMEN)?T OF )?(?:TAX|REVENUE)\b"
        r"|^STATE OF (?:WEST VIRGINIA|WV)$|^(?:WEST VIRGINIA|WV),? STATE OF$",
        re.I,
    ),
}


def tax_lien_spec(name: str, spec: CodeSpec, sides: Mapping[str, Sequence[str]]) -> CodeSpec:
    """The spec of a tax lien whose type names no government: the one its creditor side names.
    Where the index has grantor and grantee sides, the side naming it is the creditor. A lien
    that names no tax office, or both, or on both sides, keeps its own spec."""
    if spec.doc_type != "OTHER" or not PLAIN_TAX_LIEN.match(name):
        return spec
    found = {
        (doc_type, side)
        for doc_type, pat in TAX_CREDITORS.items()
        for side, names in sides.items()
        if side in ("CREDITOR", "GRANTOR", "GRANTEE") and any(pat.search(n) for n in names)
    }
    if len(found) != 1:
        return spec
    ((doc_type, side),) = found
    if side == "CREDITOR":
        return CodeSpec(doc_type, "other", "other", spec.ref, spec.name)
    first, second = ("creditor", "debtor") if side == "GRANTOR" else ("debtor", "creditor")
    return CodeSpec(doc_type, first, second, spec.ref, spec.name)


def dropped(r: Mapping[str, str], excluded: Mapping[str, str]) -> bool:
    """A row never stored: an excluded type, or a vital-records side."""
    t = r["type"].strip()
    return (
        t in excluded
        or ALWAYS_EXCLUDED.search(t) is not None
        or r["sub"].strip().upper() in VITAL_SIDES
        or r["sub2"].strip().upper() in VITAL_SIDES
    )


def role_of(side: str, spec: CodeSpec) -> str:
    if side in ("ASSIGNOR", "ASSIGNEE"):
        return side.lower()
    if side in FIXED_SIDES:
        plain, secured = FIXED_SIDES[side]
        return secured if "lender" in (spec.first, spec.second) else plain
    if side == "GRANTOR":
        return spec.first
    if side == "GRANTEE":
        return spec.second
    return "other"


# --- adapter -----------------------------------------------------------------------------


class CompiledIdx(Adapter):
    """Base class: compiled_idx_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[IdxConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "other", "description")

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
        self._form: dict[str, str] | None = None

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

    def _checked(self, url: str, resp: Response) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise SearchRefused(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    def open_session(self) -> str:
        """A fresh session: the search page (checked for a login wall and challenges) and the
        fixed session id. Returns the page."""
        cfg = self.config
        if self._transport is not None:
            self._transport.jar.clear()
        page = self._checked(cfg.search_url, self.client.get(cfg.search_url))
        if _LOGIN_ONLY.search(page) or ("txtPassword" in page and "cboKey" not in page):
            raise ChallengeError(f"{self.source_id}: {cfg.search_url} asks for a login; "
                                 "not attempted")  # fmt: skip
        if "Date Range" not in list_items(page, _KEY_ID):
            raise SearchRefused(f"{self.source_id}: the search page has no Date Range search")
        url = cfg.base_url + "Default.aspx/setsession"
        body = json.dumps({"id": SESSION_ID}).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8",
                   "Accept": "application/json"}  # fmt: skip
        resp = self.client.post_bytes(url, body, headers)
        self._checked(url, resp)
        self._form = form_fields(page)
        return page

    def _fields(self, first: date, last: date) -> dict[str, str]:
        if self._form is None:
            self.open_session()
        assert self._form is not None
        fields = dict(self._form)
        for name, day in (("FromDate", first), ("ThruDate", last)):
            raw = str(int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 1000)
            fields[_DATES + name] = day.strftime("%m/%d/%Y")
            fields[_DATES + name + "$State"] = json.dumps(
                {"rawValue": raw, "useMinDateInsteadOfNull": False}
            )
            fields[_DATES_ID + name + "_Raw"] = raw
        fields[_KEY] = "Date Range"
        fields[_KEY_ID + "_VI"] = "Date Range"
        for name in _NAME_FIELDS:
            fields[f"{_TOOL}${name}"] = ""
        return fields

    def search(self, first: date, last: date) -> tuple[int, list[dict[str, str]]]:
        """(the search's item count, every exported row) of the documents recorded from
        `first` to `last`."""
        url = self.config.search_url
        fields = self._fields(first, last)
        self._checked(url, self.client.post_form(url, {
            **fields, "__CALLBACKID": _TOOL, "__CALLBACKPARAM": "c0:Date"}))  # fmt: skip
        search = {**fields, "__CALLBACKID": "CallFormPanel", "__CALLBACKPARAM": "c0:Search"}
        answer = callback_text(self._checked(url, self.client.post_form(url, search)))
        total = item_count(answer)
        if total is None:
            raise SearchRefused(f"{self.source_id}: no item count in the answer to "
                                f"{first}..{last}")  # fmt: skip
        if total == 0:
            return 0, []
        if self.config.results == "grid":
            return total, self._grid_pages(fields, answer, total)
        resp = self.client.post_form(url, {**fields, "__EVENTTARGET": "ExportExcel",
                                           "__EVENTARGUMENT": "ExportExcel"})  # fmt: skip
        if resp.status != 200 or not resp.content.startswith(b"PK"):
            self._checked(url, resp)
            raise SearchRefused(f"{self.source_id}: the export of {first}..{last} is not a "
                                f"spreadsheet ({resp.content_type})")  # fmt: skip
        return total, xlsx_rows(resp.content)

    def _grid_pages(
        self, fields: Mapping[str, str], answer: str, total: int
    ) -> list[dict[str, str]]:
        """Every row of the results grid: the search answer's first page, then one "next
        page" callback a page until `total` rows are read. A page that is not the one asked
        for, or holds no rows, stops the read."""
        url = self.config.search_url
        rows = grid_rows(answer)
        pages = -(-total // GRID_PAGE)
        for want in range(1, pages):
            if len(rows) >= total:
                break
            state, _ = grid_state(answer)
            param = f"c0:KV|2;[];GB|{len(_NEXT_PAGE)};{_NEXT_PAGE};"
            answer = callback_text(self._checked(url, self.client.post_form(url, {
                **fields, _RESULTS_UNIQUE: state,
                "__CALLBACKID": _RESULTS_UNIQUE, "__CALLBACKPARAM": param})))  # fmt: skip
            _, index = grid_state(answer)
            page = grid_rows(answer)
            if index != want or not page:
                raise SearchRefused(f"{self.source_id}: the results grid did not turn to "
                                    f"page {want + 1} of {pages}")  # fmt: skip
            rows += page
        for n, r in enumerate(rows, start=1):
            r["seq"] = str(n)
        return rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from and to (YYYY-MM-DD), or day for one day; limit (fixtures): keep at
        most N instruments of each type."""
        cfg = self.config
        p = request.params
        if "day" in p:
            first = last = date.fromisoformat(p["day"])
        else:
            first, last = date.fromisoformat(p["from"]), date.fromisoformat(p["to"])
        if last < first or (last - first).days >= MAX_SPAN_DAYS:
            raise ValueError(f"{self.source_id}: a search spans 1 to {MAX_SPAN_DAYS} days")
        total, rows = self.search(first, last)
        if other_days(rows, first, last):  # a stuck session: ask once more in a new one
            self.open_session()
            total, rows = self.search(first, last)
            if strays := other_days(rows, first, last):
                self._form = None  # the next window starts a new session too
                raise SearchRefused(f"{self.source_id}: asked for {first} to {last}, got "
                                    f"{strays[0]} to {strays[-1]}")  # fmt: skip
        kept = [r for r in rows if not dropped(r, cfg.excluded)]
        limit = p.get("limit")
        if limit is not None:
            chosen: dict[str, set[str]] = defaultdict(set)
            capped = []
            for r in kept:
                key = instrument_key(r)
                types = chosen[r["type"]]
                if key in types or len(types) < int(limit):
                    types.add(key)
                    capped.append(r)
            kept = capped
        body = {"from": first.isoformat(), "to": last.isoformat(), "total": total,
                "rows_read": len(rows), "partial": limit is not None, "rows": kept}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.search_url}?from={first.isoformat()}&to={last.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def fixture_placeholders(cls) -> frozenset[str]:
        """Values scrub_fixture writes that name nobody: the test legal description
        (tests/test_fixture_privacy.py allows exactly these)."""
        return frozenset({TEST_LEGAL})

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay); descriptions become a test lot
        (they can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for k in ("name", "other"):
                v = r[k]
                r[k] = v if not v.strip() or v.strip().upper() in cls.config.skip_names \
                    else pseudonym("name", v)  # fmt: skip
            r["description"] = TEST_LEGAL if r["description"].strip() else ""
        return canonical_json(data)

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
        groups: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in data["rows"]:
            if dropped(r, self.config.excluded):
                continue
            groups[instrument_key(r)].append(r)
        for key, rows in groups.items():
            yield from self._document(fetched, today, key, rows)

    def _document(
        self, fetched: Fetched, today: date, key: str, rows: Sequence[Mapping[str, str]]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        r = rows[0]
        ctx = RecordContext(fetched, cfg.county_fips, key or "no-number", "recorder_document",
                            {"key": key, "rows": [dict(x) for x in rows]})  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": key, **detail})  # fmt: skip

        recorded_on = excel_day(r["date"])
        name = r["type"].strip()
        if not key or not name or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", type=name, date=r["date"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = cfg.codes.get(name)
        if spec is None:
            yield issue("unknown_doc_code", code=name)
            spec = OTHER
        sides = sides_of(rows)
        spec = tax_lien_spec(name, spec, sides)
        book, page = book_page(r["book_page"])
        uid = f"{self.source_id}:{key}"
        legal = list(dict.fromkeys(x["description"] for x in rows if x["description"].strip()))
        number = r["instrument"].strip() or None
        principal = None
        if spec.doc_type in AMOUNT_DOC_TYPES:
            amounts = set().union(*(description_amounts(x) for x in legal))
            if len(amounts) == 1:
                principal = amounts.pop()
            elif amounts:
                yield issue("amount_ambiguous", amounts=sorted(str(a) for a in amounts))
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=None,
            book=book,
            page=page,
            doc_type_raw=name,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Instrument numbers (202600002417) run in recording order, so they order a day.
            recorded_seq=None if number is None else digits(number),
            executed_on=None,
            consideration=None,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None if principal is None else "index",
            legal_desc_raw=" | ".join(legal) or None,
        )
        yield from party_rows(
            ctx,
            self.source_id,
            key,
            uid,
            ((side.lower(), role_of(side, spec), names) for side, names in sides.items()),
            cfg.skip_names,
        )

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            total, rows = self.search(*HEALTH_SPAN)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = total > 0 and len(rows) == total and all(r["type"] for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({total} total, {len(rows)} rows)"
        return HealthReport(self.source_id, ok, now, detail, tuple(COLUMNS.values()), total)


def compiled_idx_adapters() -> tuple[type[CompiledIdx], ...]:
    """One adapter class per config/recorders/*.yaml with platform: compiled_idx."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "CompiledIdx_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (CompiledIdx,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
