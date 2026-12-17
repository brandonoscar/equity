"""Harris Recording Solutions AcclaimWeb: a county recorder's official-records index, one
recording day a partition, driven by one YAML file per county (config/recorders/*.yaml with
`platform: acclaim`; adding a county is config only).

AcclaimWeb is one ASP.NET MVC product in three generations (Telerik 2012, Kendo 2023, Kendo
2025); the YAML names the paths, form fields and grid columns of its county's instance. One
day is, as a guest, never logged in:

    POST search/Disclaimer            Disclaimer=true, once per session, where the county
                                      shows a disclaimer (owner ruling 2026-12-11: disclaimer
                                      click-throughs and search-form postbacks are allowed)
    GET  <form>                       the search form, read once per adapter: whether a
                                      reCAPTCHA is switched on, and the "Released through date"
    POST <search>                     one day: the Record Date search (RecordDate=M/D/YYYY),
                                      or a Document Type search over all types with a one-day
                                      date range where Record Date is closed to guests
                                      (the session cookie keeps the search)
    POST <grid>                       the results grid's JSON (Kendo {"Data", "Total"} or
                                      Telerik {"data", "total"}), up to 500 rows a page

Each grid row is one index entry: an instrument number (some counties show none and key by
book type, book and page), recording date, book/page, document type (a description, or a code
in older instances), the Direct (Party 1) and Indirect (Party 2) name, and per county a parcel
number, a legal description, a consideration or a case number. Rows sharing a document key
are entries of one document and load as one instrument. A type is looked up by its grid text
(and, where the config says so, first as 'CODE (BOOK)': one code can mean different things in
different books); each config maps types only to DOC_TYPES, and an unknown type loads as
OTHER with its raw text kept and a data_issue. The consideration is the price on
consideration_doc_types and principal_amount on amount_doc_types. The fetched body keeps the
configured columns only; documents of excluded types (child support, vital and family
records) or with excluded case numbers (family and criminal cases) are dropped before
anything is stored.

A page that switches a reCAPTCHA on or asks for a CAPTCHA raises CaptchaRequired and the build
stops: a CAPTCHA is never attempted. A day after the form's "Released through date" is refused.
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, doc_types
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import stable_id

PLATFORM = "acclaim"
RECORDERS = "recorders"
# Fields replaced with pseudonyms when recording fixtures (the repo is public).
PII_FIELDS: tuple[str, ...] = ("party1", "party2")
# Stored-row keys the adapter understands (the YAML maps each to the county's grid field).
COLUMNS = frozenset({"instrument", "recorded", "book_type", "book_page", "doc_type", "party1",
                     "party2", "parcel", "legal", "series8", "unverified", "status", "item_id",
                     "consideration", "case_number"})  # fmt: skip
REQUIRED_COLUMNS = frozenset({"recorded", "book_page", "doc_type", "party1", "party2", "item_id"})
DOC_KEYS = ("instrument", "book_page")

# The search button's handler: 'if (false === true) { grecaptcha.execute(); }' while the
# captcha is off for the search type.
_CAPTCHA_SWITCH = re.compile(
    r"if\s*\(\s*(\w+)\s*===\s*true\s*\)\s*\{\s*grecaptcha\.execute\(\s*\)", re.I
)
# Newer forms set a flag instead ('var isCaptchaApplicable = false;', ca.nevada) and call
# grecaptcha.execute from a script file when it is true.
_CAPTCHA_FLAG = re.compile(r"\bisCaptchaApplicable\s*=\s*(\w+)\s*;", re.I)
# A page that asks for a CAPTCHA outright (a v2 widget or a refusal message).
_CAPTCHA_ASK = re.compile(
    r"class=[\"'][^\"']*\bg-recaptcha\b|"
    r"(?:re)?captcha\s+(?:is\s+)?(?:required|invalid|failed|verification\s+failed)|"
    r"verify\s+(?:that\s+)?you\s+are\s+(?:a\s+)?human",
    re.I,
)
# The server cannot build a day's grid at all when one record holds a character XML refuses
# (fl.duval 2018-08-06: "'\x1e', hexadecimal value 0x1E, is an invalid character"): every page
# and page size answers the same HTTP 500.
_BAD_RECORD = re.compile(r"hexadecimal value 0x[0-9A-F]+, is an invalid character[^<]*", re.I)
# The search itself can fail for one day in every session while the days around it search
# (ca.nevada 2026-05-04, seen 2026-12-16: the page is only "ShowError( 'Error in executing the
# search. ')").
_SEARCH_FAILED = re.compile(r"ShowError\(\s*'Error in executing the search\.?\s*'\s*\)", re.I)
_RELEASED = re.compile(r"Released through date:\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I)
_TAG = re.compile(r"<[^>]+>")
# ASP.NET's JSON date (Telerik grids): milliseconds since 1970 UTC, converted from the server's
# local time; '/Date(1796133997000)/'.
_MS_DATE = re.compile(r"^/Date\((-?\d+)\)/$")


class UnreadableDay(RuntimeError):
    """The site cannot list a day: its own record data breaks the grid (an HTTP 500 naming an
    invalid character), or its search fails for that day while the day before searches. The
    day is stored with no rows and a day_unreadable issue."""


class CaptchaRequired(RuntimeError):
    """The site asks for a CAPTCHA (or has switched its CAPTCHA on): stop, never attempt it."""


@dataclass(frozen=True)
class DocSpec:
    doc_type: str
    party1: str
    party2: str


OTHER = DocSpec("OTHER", "other", "other")


@dataclass(frozen=True)
class AcclaimConfig:
    source_id: str
    county: str
    config_path: str  # relative to config/, for messages
    base_url: str
    disclaimer_path: str | None
    form_path: str
    form_marker: str | None
    search_path: str
    search_fields: Mapping[str, str]
    results_marker: str
    grid_path: str
    grid_fields: Mapping[str, str]
    grid_data_key: str
    grid_total_key: str
    columns: Mapping[str, str]
    timezone: str | None
    name_separator: str | None
    doc_key: str
    seq_pattern: re.Pattern[str] | None
    types: Mapping[str, DocSpec]
    other_types: frozenset[str]
    exclude_types: frozenset[str]
    type_suffixes: tuple[str, ...]
    # Types are also looked up as 'CODE (BOOK)' first, where a county's code means different
    # things in different books (DeSoto's NOT in the federal lien book is a tax lien).
    book_type_keys: bool
    # Case numbers (stored column case_number) whose documents are not loaded at all.
    exclude_case_patterns: tuple[re.Pattern[str], ...]
    placeholder_names: frozenset[str]
    # The grid's Consideration is the price on these doc types and the amount secured or owed
    # (principal_amount) on amount_doc_types; 0 is no amount.
    consideration_doc_types: frozenset[str]
    amount_doc_types: frozenset[str]
    first_day: date | None
    min_interval_s: float
    index_lag_days: int
    page_size: int
    parcel_pattern: re.Pattern[str] | None
    parcel_template: str | None
    # doc_types.yaml parcel_specific_doc_types: one without a parcel number is a data_issue
    # (only where the county's grid has a parcel column).
    parcel_specific: frozenset[str]
    health_day: date
    health_min_total: int
    terms: Mapping[str, Any]

    @property
    def form_url(self) -> str:
        return self.base_url + self.form_path

    @property
    def search_url(self) -> str:
        return self.base_url + self.search_path

    @property
    def grid_url(self) -> str:
        return self.base_url + self.grid_path

    @property
    def disclaimer_url(self) -> str | None:
        return None if self.disclaimer_path is None else self.base_url + self.disclaimer_path

    def keys(self, description: str, book_type: str | None = None) -> tuple[str, ...]:
        base = type_keys(description, self.type_suffixes)
        if not self.book_type_keys or not book_type or not book_type.strip():
            return base
        book = type_key(book_type)
        return tuple(f"{k} ({book})" for k in base) + base

    def spec(self, description: str, book_type: str | None = None) -> DocSpec | None:
        """The mapping of a grid type; OTHER for a known type kept as other; None for a type
        the config does not know."""
        for key in self.keys(description, book_type):
            if key in self.types:
                return self.types[key]
            if key in self.other_types:
                return OTHER
        return None

    def excluded(self, description: str, book_type: str | None = None) -> bool:
        return any(key in self.exclude_types for key in self.keys(description, book_type))

    def excluded_case(self, number: Any) -> bool:
        text = "" if number is None else str(number).upper()
        return bool(text) and any(p.search(text) for p in self.exclude_case_patterns)


def type_key(description: str) -> str:
    """'DEED\\tWITH  unregistered ' -> 'DEED WITH UNREGISTERED' (the config's keys)."""
    return " ".join(str(description).split()).upper()


def type_keys(description: str, suffixes: Sequence[str] = ()) -> tuple[str, ...]:
    """The config keys a grid type is looked up under: itself, then without a trailing
    suffix the county adds to a type ('DIVORCE DECREE (RL)' is a DIVORCE DECREE)."""
    key = type_key(description)
    for suffix in suffixes:
        if key.endswith(suffix):
            return key, key.removesuffix(suffix).strip()
    return (key,)


def _date_fields(template: Mapping[str, str], day: date) -> dict[str, str]:
    parts = {"m": str(day.month), "d": str(day.day), "mm": f"{day.month:02d}",
             "dd": f"{day.day:02d}", "yyyy": f"{day.year:04d}"}  # fmt: skip
    return {k: str(v).format(**parts) for k, v in template.items()}


_ECHOED_DATE = re.compile(r'value="(\d{1,2})/(\d{1,2})/(\d{4})"')


def grid_shown(page: str, marker: str) -> bool:
    """The results page holds the grid element itself. A day with no documents names the grid
    only in its scripts ($("#RsltsGrid")), and asking it for rows then fails (HTTP 500 on
    Horry, Duval and Hamilton; an empty grid on Santa Rosa; seen 2026-12-15)."""
    return f'id="{marker}"' in page or f"id='{marker}'" in page


def empty_day(page: str, day: date) -> bool:
    """A results page without the grid is an empty day only when it is the search form
    echoing the date just searched (value="12/11/2016", padded or not); any other page is
    an error."""
    for m, d, y in _ECHOED_DATE.findall(page):
        if (int(y), int(m), int(d)) == (day.year, day.month, day.day):
            return True
    return False


def config_files(directory: Path | None = None) -> list[Path]:
    """Every county YAML of the platform (config/recorders/*.yaml with platform: acclaim)."""
    import yaml

    root = directory or CONFIG_DIR / RECORDERS
    out = []
    for path in sorted(root.glob("*.yaml")):
        d = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("platform") == PLATFORM:
            out.append(path)
    return out


@cache
def load_config(relpath: str) -> AcclaimConfig:
    """One county's YAML (relpath under config/, e.g. 'recorders/sc.horry.recorder_index.yaml')."""
    import yaml

    d = yaml.safe_load((CONFIG_DIR / relpath).read_text(encoding="utf-8"))
    if d.get("platform") != PLATFORM:
        raise ValueError(f"config/{relpath}: platform is not {PLATFORM!r}")
    columns = {str(k): str(v) for k, v in d["columns"].items()}
    unknown = set(columns) - COLUMNS
    if unknown or not set(columns) >= REQUIRED_COLUMNS:
        raise ValueError(f"config/{relpath}: columns {sorted(unknown)} unknown or "
                         f"{sorted(REQUIRED_COLUMNS - set(columns))} missing")  # fmt: skip
    if d["doc_key"] not in DOC_KEYS or (d["doc_key"] == "instrument" and "instrument" not in
                                        columns):  # fmt: skip
        raise ValueError(f"config/{relpath}: doc_key {d['doc_key']!r}")
    first = d.get("first_day")
    parcel = d.get("parcel") or {}
    search, grid, health = d["search"], d["grid"], d["health"]
    if parcel and "parcel" not in columns:
        raise ValueError(f"config/{relpath}: a parcel pattern needs a parcel column")
    seq = d.get("recorded_seq_pattern")
    types = {
        type_key(k): DocSpec(str(v["doc_type"]), str(v["party1"]), str(v["party2"]))
        for k, v in d["types"].items()
    }
    consideration = frozenset(d.get("consideration_doc_types") or ())
    amounts = frozenset(d.get("amount_doc_types") or ())
    bad = sorted({s.doc_type for s in types.values()} - set(DOC_TYPES)) + sorted(
        (consideration | amounts) - set(DOC_TYPES)
    )
    if bad:
        raise ValueError(f"config/{relpath}: doc types {bad} are not in DOC_TYPES")
    book_keys = bool(d.get("book_type_keys", False))
    if book_keys and "book_type" not in columns:
        raise ValueError(f"config/{relpath}: book_type_keys needs a book_type column")
    case_patterns = d.get("exclude_case_patterns") or ()
    if case_patterns and "case_number" not in columns:
        raise ValueError(f"config/{relpath}: exclude_case_patterns needs a case_number column")
    return AcclaimConfig(
        source_id=str(d["source_id"]),
        county=str(d["county_fips"]),
        config_path=relpath,
        base_url=str(d["base_url"]),
        disclaimer_path=None if d.get("disclaimer") is None else str(d["disclaimer"]),
        form_path=str(d["form"]),
        form_marker=None if d.get("form_marker") is None else str(d["form_marker"]),
        search_path=str(search["path"]),
        search_fields={str(k): str(v) for k, v in search["fields"].items()},
        results_marker=str(search["results_marker"]),
        grid_path=str(grid["path"]),
        grid_fields={str(k): "" if v is None else str(v) for k, v in grid["fields"].items()},
        grid_data_key=str(grid["data"]),
        grid_total_key=str(grid["total"]),
        columns=columns,
        timezone=None if d.get("timezone") is None else str(d["timezone"]),
        name_separator=None if d.get("name_separator") is None else str(d["name_separator"]),
        doc_key=str(d["doc_key"]),
        seq_pattern=None if seq is None else re.compile(str(seq)),
        types=types,
        other_types=frozenset(type_key(t) for t in d.get("other_types") or ()),
        exclude_types=frozenset(type_key(t) for t in d.get("exclude_types") or ()),
        type_suffixes=tuple(" " + type_key(s) for s in d.get("type_suffixes") or ()),
        book_type_keys=book_keys,
        exclude_case_patterns=tuple(re.compile(str(p)) for p in case_patterns),
        placeholder_names=frozenset(type_key(n) for n in d.get("placeholder_names") or ()),
        consideration_doc_types=consideration,
        amount_doc_types=amounts,
        first_day=None if first is None else date.fromisoformat(str(first)),
        min_interval_s=float(d["min_interval_s"]),
        index_lag_days=int(d["index_lag_days"]),
        page_size=int(d["page_size"]),
        parcel_pattern=re.compile(str(parcel["pattern"])) if parcel else None,
        parcel_template=str(parcel["template"]) if parcel else None,
        parcel_specific=frozenset(doc_types().parcel_specific),
        health_day=date.fromisoformat(str(health["day"])),
        health_min_total=int(health["min_total"]),
        terms=d["terms"],
    )


def captcha_required(page: str) -> bool:
    """True when the page switches its reCAPTCHA on for the search, or asks for one."""
    if _CAPTCHA_ASK.search(page):
        return True
    flag = _CAPTCHA_FLAG.search(page)
    if flag is not None and flag.group(1).lower() != "false":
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
    """The legal description shown in the grid cell (plain text, or a link whose text is the
    description); '' when the cell is empty, says NO LEGAL, or links to an 8th Series
    book/page instead."""
    if not cell or "DisplaySeries8Image" in cell:
        return ""
    text = _text(cell)
    return "" if text.upper().startswith("NO LEGAL") else text


def record_time(value: Any, timezone: str | None) -> str:
    """A grid date as the grid shows it ('2026/12/01'); a Telerik '/Date(ms)/' becomes the
    server's local time '2026/12/01 08:06:37' (the county's timezone, by the server's own
    daylight-saving rule: server_local)."""
    text = "" if value is None else " ".join(str(value).split())
    m = _MS_DATE.match(text)
    if m is None:
        return text
    if timezone is None:
        raise RuntimeError(f"grid date {text!r} needs the county's timezone in its config")
    at = server_local(datetime.fromtimestamp(int(m.group(1)) / 1000, UTC), ZoneInfo(timezone))
    return at.strftime("%Y/%m/%d %H:%M:%S")


def _sunday(year: int, month: int, *, last: bool) -> date:
    """The first (or last) Sunday of a month."""
    if last:
        end = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
        return end - timedelta(days=(end.weekday() - 6) % 7)
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7)


def server_local(at: datetime, zone: ZoneInfo) -> datetime:
    """The server's local wall time of a UTC instant. The tz database keeps each year's own
    US daylight-saving dates; the server reads every year before 1987 by the 1987-2006 rule
    (the first Sunday of April to the last Sunday of October, at 2:00), so 1967-1986 it is on
    daylight time three weeks early (the law then began it on the last Sunday of April), and
    1974-1975 not yet on the year's early start. co.eagle (America/Denver), nj.hudson and
    wa.chelan send 1986-04-25's midnight as 06:00, 04:00 and 07:00 UTC, which the tz database
    reads as 1986-04-24 23:00; Chelan's document 8604250079 is numbered for 1986-04-25. A zone
    without daylight time keeps the tz database's reading."""
    local = at.astimezone(zone)
    if local.year >= 1987 or not datetime(1990, 7, 1, tzinfo=zone).dst():
        return local.replace(tzinfo=None)
    offset = (local.utcoffset() or timedelta()) - (local.dst() or timedelta())
    wall = (at + offset).replace(tzinfo=None)  # standard time
    start = datetime.combine(_sunday(wall.year, 4, last=False), time(2))
    end = datetime.combine(_sunday(wall.year, 10, last=True), time(1))  # 2:00 daylight time
    return wall + timedelta(hours=1) if start <= wall < end else wall


def _amount(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def grid_row(raw: Mapping[str, Any], cfg: AcclaimConfig) -> dict[str, Any]:
    """The configured fields of one grid row (names, parcel, legal, book/page, type, dates)."""

    def s(field: str) -> str:
        v = raw.get(field)
        return "" if v is None else " ".join(str(v).split())

    out: dict[str, Any] = {}
    for key, field in cfg.columns.items():
        if key == "legal":
            out[key] = legal_text(raw.get(field))
        elif key == "series8":
            out[key] = s(field).split("|", 1)[0].strip()
        elif key == "unverified":
            out[key] = s(field).upper() == "U"
        elif key == "item_id":
            item = raw.get(field)
            out[key] = item if isinstance(item, int) and not isinstance(item, bool) else None
        elif key == "consideration":
            out[key] = _amount(raw.get(field))
        elif key == "recorded":
            out[key] = record_time(raw.get(field), cfg.timezone)
        else:
            out[key] = s(field)
    return out


def parse_grid(content: bytes | str, cfg: AcclaimConfig) -> tuple[int, list[dict[str, Any]]]:
    """(Total, kept rows) of one results-grid page. A page that is not the grid's JSON, or
    reports Errors, raises; one that asks for a CAPTCHA raises CaptchaRequired."""
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    try:
        data = json.loads(text)
    except ValueError:
        if captcha_required(text):
            raise CaptchaRequired("the results grid asks for a CAPTCHA") from None
        raise RuntimeError(f"results grid is not JSON: {text[:120]!r}") from None
    if not isinstance(data, dict) or not isinstance(data.get(cfg.grid_data_key), list):
        raise RuntimeError(f"unexpected results grid: {text[:120]!r}")
    if data.get("Errors"):
        errors = json.dumps(data["Errors"])
        if captcha_required(errors) or "captcha" in errors.lower():
            raise CaptchaRequired(f"the results grid asks for a CAPTCHA: {errors[:200]}")
        raise RuntimeError(f"results grid errors: {errors[:200]}")
    total = data.get(cfg.grid_total_key)
    if not isinstance(total, int) or isinstance(total, bool):
        raise RuntimeError(f"results grid has no Total: {text[:120]!r}")
    return total, [grid_row(r, cfg) for r in data[cfg.grid_data_key] if isinstance(r, dict)]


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


def parcel_uid(number: str, cfg: AcclaimConfig) -> str | None:
    """The parcel_uid '<county fips>-<id>' of a grid parcel number, the id built from the
    pattern's groups by the config's template ('591-0025-0068-00' -> '39061-059100250068');
    None for any other shape."""
    if cfg.parcel_pattern is None or cfg.parcel_template is None:
        return None
    m = cfg.parcel_pattern.match(number.strip().upper())
    if m is None:
        return None
    return f"{cfg.county}-{cfg.parcel_template.format(*m.groups())}"


def no_parcel(number: str) -> bool:
    """A blank or all-zero parcel number ('000-0000-0000-00') names no parcel."""
    return not number.strip("0- ")


def book_page(value: str) -> tuple[str | None, str | None]:
    """'15802/1' or '5663 / 131621' -> ('15802', '1'); anything without both parts ->
    (None, None)."""
    book, sep, page = value.rpartition("/")
    if not sep or not book.strip() or not page.strip():
        return None, None
    return book.strip(), page.strip()


def recorded_seq(instrument: str, recorded_on: date, pattern: re.Pattern[str] | None) -> int | None:
    """Instrument numbers run in recording order within a year: the pattern's group 1 is the
    sequence (2026-0096446 -> 2026 * 10^7 + 96446); None without a pattern or a match."""
    m = None if pattern is None else pattern.match(instrument)
    if m is None:
        return None
    seq = int(m.group(1))
    return recorded_on.year * 10_000_000 + seq if seq < 10_000_000 else None


def doc_key(r: Mapping[str, Any], mode: str = "instrument") -> str:
    """A document's key: its instrument number (mode instrument) or 'BOOKTYPE-BOOK-PAGE'
    (mode book_page, for counties whose grid shows no instrument number), else Acclaim's item
    id ('item-14344763'); '' when it has none of them."""
    if mode == "instrument" and r.get("instrument"):
        return str(r["instrument"])
    if mode == "book_page":
        book, page = book_page(str(r.get("book_page") or ""))
        if book and page:
            prefix = str(r.get("book_type") or "")
            return "-".join(p for p in (prefix, book, page) if p)
    return f"item-{r['item_id']}" if r.get("item_id") is not None else ""


def row_id(r: Mapping[str, Any]) -> str:
    """One grid row (index entry): Acclaim's item id, else the row itself."""
    item = r.get("item_id")
    return f"item-{item}" if item is not None else json.dumps(r, sort_keys=True)


def documents(
    rows: Iterable[dict[str, Any]], mode: str = "instrument"
) -> list[list[dict[str, Any]]]:
    """Grid rows grouped into documents, in grid order: rows sharing a doc_key are entries of
    one document; a row with no key is a document of its own."""
    out: list[list[dict[str, Any]]] = []
    by_key: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = doc_key(r, mode)
        if not key:
            out.append([r])
        elif key in by_key:
            by_key[key].append(r)
        else:
            by_key[key] = [r]
            out.append(by_key[key])
    return out


def names(value: str, separator: str | None) -> list[str]:
    """The party names of one grid cell: several where the county joins them ('<br>')."""
    if not value:
        return []
    parts = value.split(separator) if separator else [value]
    return [n for n in (" ".join(p.split()) for p in parts) if n]


class AcclaimRecorderIndex(Adapter):
    """One county's AcclaimWeb index; subclasses (one per YAML) set source_id and config_file."""

    source_id: ClassVar[str] = "acclaim"
    config_file: ClassVar[str] = ""
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config(self.config_file)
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
            "jurisdiction": self.config.county,
            "access_method": self.access_method,
            "base_url": self.config.form_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def instrument_uid(self, key: str) -> str:
        return f"{self.source_id}:{key}"

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per calendar day, first_day through index_lag_days ago."""
        first = self.config.first_day
        if first is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{self.config.config_path} "
                "(owner decision: how far back to load); build chosen days with params "
                "day=YYYY-MM-DD"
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

    def _accept_disclaimer(self) -> None:
        """The county's disclaimer click-through (allowed by the owner's 2026-12-11 ruling)."""
        url = self.config.disclaimer_url
        if url is not None:
            self._checked(self._post(url, {"Disclaimer": "true"}), "the disclaimer")

    def _search_form(self) -> str:
        """The search form, read once per adapter (it carries the CAPTCHA switch and the
        released-through date); the disclaimer is accepted first where there is one."""
        if self._form is None:
            self._accept_disclaimer()
            url = self.config.form_url
            resp = self.client.get(url)
            page = resp.content.decode("utf-8", errors="replace")
            if resp.status != 200:
                self._checked(page, f"HTTP {resp.status} from {url}")
                raise RuntimeError(f"HTTP {resp.status} from {url}")
            self._checked(page, "the search form")
            marker = self.config.form_marker
            if marker is not None and marker not in page:
                raise RuntimeError(f"{self.source_id}: no search form at {url}")
            self._form = page
        return self._form

    def _post(self, url: str, fields: Mapping[str, str]) -> str:
        resp = self.client.post_form(url, fields)
        page = resp.content.decode("utf-8", errors="replace")
        if resp.status != 200:
            self._checked(page, f"HTTP {resp.status} from {url}")
            bad = _BAD_RECORD.search(page)
            if bad is not None and url == self.config.grid_url:
                raise UnreadableDay(f"HTTP {resp.status} from {url}: {bad.group(0).strip()}")
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return page

    def _search(self, day: date) -> bool:
        """Submit the form for one day; True when the results page holds the grid, False for
        a day with no documents. A page showing the disclaimer again (the session expired) is
        accepted once more and the search repeated."""
        cfg = self.config
        fields = _date_fields(cfg.search_fields, day)
        page = self._checked(self._post(cfg.search_url, fields), f"the search for {day}")
        if grid_shown(page, cfg.results_marker):
            return True
        if cfg.disclaimer_path is not None and cfg.disclaimer_path.lower() in page.lower():
            self._accept_disclaimer()
            page = self._checked(self._post(cfg.search_url, fields), f"the search for {day}")
            if grid_shown(page, cfg.results_marker):
                return True
        if _SEARCH_FAILED.search(page):
            self._only_this_day_fails(day)
        if empty_day(page, day):
            return False
        raise RuntimeError(f"{self.source_id}: no results grid for {day}")

    def _only_this_day_fails(self, day: date) -> None:
        """The search failed for `day`. It is that day's own fault (UnreadableDay, a recorded
        gap) only when the day before still searches; otherwise the site is failing and the
        build stops."""
        before = day - timedelta(days=1)
        fields = _date_fields(self.config.search_fields, before)
        page = self._checked(self._post(self.config.search_url, fields), f"the search for {before}")
        if grid_shown(page, self.config.results_marker) or empty_day(page, before):
            raise UnreadableDay(
                f"the search for {day} fails ('Error in executing the search'); {before} searches"
            )
        raise RuntimeError(f"{self.source_id}: the search fails for {day} and for {before}")

    def _grid(self, page_no: int, page_size: int) -> tuple[int, list[dict[str, Any]]]:
        fields = {
            k: v.format(page=page_no, size=page_size) for k, v in self.config.grid_fields.items()
        }
        return parse_grid(self._post(self.config.grid_url, fields), self.config)

    def _searched_rows(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        """Every grid row the search for one day shows, page by page; (Total, rows)."""
        size = self.config.page_size
        if not self._search(day):
            return 0, []
        total, rows = self._grid(1, size)
        pages = -(-total // size)
        for page_no in range(2, pages + 1):
            again, more = self._grid(page_no, size)
            if again != total:
                raise RuntimeError(f"{self.source_id}: {day} total changed while paging")
            rows.extend(more)
        return total, rows

    def _day_rows(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        """Every grid row of one day; (Total, rows). A stray row among the day's own is left
        to its own day by fetch (other_day). So is a grid of other days' rows only, when each
        such day's own search lists them among more (oh.hamilton 2012-11-12, a holiday, shows
        one row of 2012-11-13); else it is a stale or wrong grid and the build stops."""
        total, rows = self._searched_rows(day)
        days = {on for r in rows if (on := record_day(r["recorded"])) is not None}
        if days and day not in days:
            for other in sorted(days):
                self._listed_on_its_day(day, other, rows)
        return total, rows

    def _listed_on_its_day(self, day: date, other: date, rows: list[dict[str, Any]]) -> None:
        stop = f"{self.source_id}: the grid for {day} holds a row of {other} and none of its own"
        strays = {row_id(r) for r in rows if record_day(r["recorded"]) == other}
        own = self._row_ids(other, stop)
        if not strays <= own:  # once more: oh.hamilton 2005-09-26 once left out a row it lists
            own |= self._row_ids(other, stop)
        if not strays <= own:
            raise RuntimeError(f"{stop}, and {other}'s own search does not list it")
        if own == strays:
            self._searched_again(day, other, {row_id(r) for r in rows}, stop)

    def _row_ids(self, other: date, stop: str) -> set[str]:
        try:
            return {row_id(r) for r in self._searched_rows(other)[1]}
        except UnreadableDay as e:
            raise RuntimeError(f"{stop}, and {other} cannot be read: {e}") from e

    def _searched_again(self, day: date, other: date, shown: set[str], stop: str) -> None:
        """The grid for `day` is all of `other`'s grid, so it may be the grid of the search
        before (stale). Search a day of the month before that shows other rows, then `day`
        again: the same rows again are `day`'s own answer (oh.hamilton 2007-03-17, a Saturday,
        shows the two rows of Sunday 2007-03-18, all that day's search shows); other rows stop.
        A month, not a week: oh.hamilton 1949-10-19 shows the one row of 1949-10-20, and every
        day from 1949-10-11 to 1949-10-18 is empty; 1949-10-10 shows three rows of its own.
        Where the whole month is empty too (oh.hamilton 1945-06-13 shows the one row of
        1945-06-14; 1945-05-13 to 1945-06-12 show none), a day of the two weeks up to the
        released-through date (or today) serves: any other rows prove the next grid fresh."""
        recent = released_through(self._search_form()) or datetime.now(UTC).date()
        tries = [day - timedelta(days=back) for back in range(1, 32)]
        tries += [recent - timedelta(days=back) for back in range(14)]
        for prior in tries:
            try:
                prior_rows = self._searched_rows(prior)[1]
            except UnreadableDay:
                continue
            if prior_rows and {row_id(r) for r in prior_rows} != shown:
                break
        else:
            raise RuntimeError(f"{stop}: it is {other}'s whole grid, and every grid of the "
                               "month before and of the latest two weeks is empty or the "
                               "same")  # fmt: skip
        if {row_id(r) for r in self._searched_rows(day)[1]} != shown:
            raise RuntimeError(f"{stop}: it is {other}'s whole grid (a stale grid)")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N documents of each type."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        released = released_through(self._search_form())
        if released is not None and day > released:
            raise RuntimeError(
                f"{self.source_id}: {day} is after the released-through date {released}"
            )
        unreadable = None
        try:
            total, rows = self._day_rows(day)
        except UnreadableDay as e:  # the county's own data error: a recorded gap, not a stop
            unreadable, total, rows = str(e), 0, []
        unique = list({row_id(r): r for r in rows}.values())
        missing = max(total - len(unique), 0)
        # A row recorded on another day (oh.hamilton's 2015-02-04 grid lists one of 2015-02-05,
        # which that day's own search lists too) is left to its own day and noted.
        other = [r for r in unique if record_day(r["recorded"]) not in (None, day)]
        unique = [r for r in unique if record_day(r["recorded"]) in (None, day)]
        docs = documents(unique, cfg.doc_key)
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
            "missing": missing,
            "excluded": excluded,
            "rows": [r for d in kept for r in d],
        }
        if unreadable is not None:
            body["unreadable"] = unreadable
        if other:
            body["other_day"] = [
                {k: r.get(k) for k in ("item_id", "instrument", "recorded")} for r in other
            ]
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.form_url}?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def _excluded(self, doc: Sequence[Mapping[str, Any]]) -> bool:
        """A document is dropped when any of its entries has an excluded type or case
        number."""
        cfg = self.config
        return any(
            cfg.excluded(r["doc_type"], r.get("book_type"))
            or cfg.excluded_case(r.get("case_number"))
            for r in doc
        )

    @classmethod
    def fixture_placeholders(cls) -> frozenset[str]:
        """Party names that are index markers, not people ('VOID'): scrub_fixture keeps them
        as they are (tests/test_fixture_privacy.py allows exactly these)."""
        return load_config(cls.config_file).placeholder_names

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (each of a cell's names); a legal description becomes
        a test lot (it can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        cfg = load_config(cls.config_file)
        sep = cfg.name_separator
        data = json.loads(content)
        for r in data["rows"]:
            for col in PII_FIELDS:
                if not r.get(col):
                    continue
                parts = r[col].split(sep) if sep else [r[col]]
                r[col] = (sep or "").join(
                    p if not p.strip() or type_key(p) in cfg.placeholder_names
                    else pseudonym("name", " ".join(p.split()))
                    for p in parts
                )  # fmt: skip
            if r.get("legal") and not r["legal"].upper().startswith("NO LEGAL"):
                r["legal"] = "LOT 1 TEST SUBDIVISION"
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        day_ctx: RecordContext | None = None
        if data.get("missing"):
            ctx = day_ctx = RecordContext(
                fetched,
                self.config.county,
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
        if data.get("unreadable"):
            ctx = RecordContext(fetched, self.config.county, f"day-{data['day']}",
                                "record_date_search", {"day": data["day"]})  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact(
                "data_issue",
                issue_code="day_unreadable",
                target_table="instrument",
                detail={"day": data["day"], "reason": data["unreadable"]},
            )
        if data.get("other_day"):
            if day_ctx is None:
                day_ctx = RecordContext(fetched, self.config.county, f"day-{data['day']}",
                                        "record_date_search", {"day": data["day"]})  # fmt: skip
                yield day_ctx.source_record()
            yield day_ctx.fact(
                "data_issue",
                issue_code="rows_of_other_day",
                target_table="instrument",
                detail={"day": data["day"], "rows": data["other_day"]},
            )
        unique = list({row_id(r): r for r in data["rows"]}.values())
        for doc in documents(unique, self.config.doc_key):
            if not self._excluded(doc):
                yield from self._document(fetched, today, data["day"], doc)

    def _document(
        self, fetched: Fetched, today: date, day: str, doc: Sequence[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        """One document from its index entries (usually one; the first gives the type,
        dates and book/page, every entry its parties and parcel)."""
        cfg = self.config
        r = doc[0]
        inst = str(r.get("instrument") or "")
        key = doc_key(r, cfg.doc_key)
        record_key = key or f"{day}:{stable_id(canonical_json(r).decode())[:16]}"
        ctx = RecordContext(fetched, cfg.county, record_key, "recorder_document", list(doc))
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
        spec = cfg.spec(r["doc_type"], r.get("book_type"))
        if spec is None:
            yield issue("unknown_doc_code", "instrument", doc_type=r["doc_type"])
            spec = OTHER
        specs = [cfg.spec(e["doc_type"], e.get("book_type")) or OTHER for e in doc]
        mapped = {s.doc_type for s in specs}
        if spec.doc_type == "SUBSTITUTE_TRUSTEE":
            # "Substitution of Trustee and Reconveyance" is indexed as two rows, the
            # substitution first (Nevada CA, Chelan WA): the reconveyance is what the document
            # does to the deed of trust, so a full, then a partial, release row types it.
            spec = next(
                (s for t in ("RELEASE", "PARTIAL_RELEASE") for s in specs if s.doc_type == t),
                spec,
            )
        if len(mapped) > 1:
            yield issue(
                "conflicting_doc_types", "instrument", doc_types=[e["doc_type"] for e in doc]
            )
        if any(e.get("unverified") for e in doc):
            yield issue("index_unverified", "instrument")
        legals = [e["legal"] for e in doc if e.get("legal")]
        series8 = [e["series8"] for e in doc if e.get("series8")]
        legal = legals[0] if legals else (f"8TH SERIES {series8[0]}" if series8 else None)
        value = r.get("consideration")
        # money goes to the loader as a string (schema.load refuses floats)
        value = str(Decimal(str(value))) if isinstance(value, int | float) and value > 0 else None
        price = value if spec.doc_type in cfg.consideration_doc_types else None
        principal = value if spec.doc_type in cfg.amount_doc_types else None
        uid = self.instrument_uid(key)
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=inst or None,
            book_type=r.get("book_type") or None,
            book=book,
            page=page,
            doc_type_raw=r["doc_type"],
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            recorded_seq=recorded_seq(inst, recorded_on, cfg.seq_pattern),
            executed_on=None,
            consideration=price,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None if price is None and principal is None else "index",
            legal_desc_raw=legal,
        )
        seen: dict[str, set[str]] = defaultdict(set)
        sides = (("party1", spec.party1), ("party2", spec.party2))
        for side, role, name in (
            (col, as_role, n)
            for e in doc
            for col, as_role in sides
            for n in names(e[col], cfg.name_separator)
        ):
            if type_key(name) in cfg.placeholder_names or clean(name) in seen[role]:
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
        if "parcel" not in cfg.columns:
            return
        numbers = list(dict.fromkeys(e["parcel"] for e in doc if not no_parcel(e["parcel"])))
        parcels = {n: parcel_uid(n, cfg) for n in numbers}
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
        day = self.config.health_day
        try:
            form = self._search_form()
            self._search(day)
            total, rows = self._grid(1, 10)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = (
            total > self.config.health_min_total
            and bool(rows)
            and all(record_day(r["recorded"]) for r in rows)
        )
        released = released_through(form)
        return HealthReport(
            self.source_id,
            ok,
            now,
            f"{day}: {total} documents; released through {released}"
            if ok
            else f"unexpected grid ({total} documents, {len(rows)} rows)",
            tuple(sorted(self.config.columns.values())),
        )


def adapter_for(path: Path) -> type[AcclaimRecorderIndex]:
    """The adapter class of one county YAML."""
    try:
        relpath = path.relative_to(CONFIG_DIR).as_posix()
    except ValueError:  # a directory outside config/ (tests): CONFIG_DIR / absolute = absolute
        relpath = path.resolve().as_posix()
    sid = load_config(relpath).source_id
    return type("Acclaim_" + sid.replace(".", "_"), (AcclaimRecorderIndex,),
                {"source_id": sid, "config_file": relpath, "__module__": __name__})  # fmt: skip


def all_acclaim_adapters(
    dedicated: Iterable[type[AcclaimRecorderIndex]] = (), directory: Path | None = None
) -> list[type[AcclaimRecorderIndex]]:
    """One adapter per county YAML; a county with a dedicated subclass (its own module) gets
    that class instead of a generated one."""
    by_sid = {c.source_id: c for c in dedicated}
    out = []
    for path in config_files(directory):
        cls = adapter_for(path)
        out.append(by_sid.get(cls.source_id, cls))
    return out
