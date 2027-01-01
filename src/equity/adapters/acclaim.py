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
number, a legal description, a consideration or a case number (its own column, or read out of
another column by the config's case_number_pattern). Rows sharing a document key are entries
of one document and load as one instrument. A type is looked up by its grid text (and, where
the config says so, first as 'CODE (BOOK)': one code can mean different things in different
books; and first as 'TYPE [NOTE]' where the county writes the kind of filing in a remarks
column, 'FEDERAL LIENS [RELEASE]', and the note is one of the config's type_notes); each
config maps types only to DOC_TYPES, and an unknown type loads as OTHER with its raw text kept
and a data_issue. The consideration is the price on consideration_doc_types and
principal_amount on amount_doc_types. The fetched body keeps the configured columns only;
documents of excluded types (child support, vital and family records), in excluded books
(marriage certificates) or with excluded case numbers (family and criminal cases) are dropped
before anything is stored.

Some days the site itself cannot search: something recorded that day breaks its query, and it
answers with an error line instead of a grid, every time (Pickens SC 2025-10-13). Where the config
has search.by_type, such a day, once refused in a second session too, is read through the Document
Type search instead: all the types the form lists, halved until the ones that still fail stand
alone. A type not in by_type.may_lack (the deeds, the mortgages) is then read through the Name
search, where by_type.by_name has it: the names beginning with each letter and digit, each with its
number of entries, and the entries of those names. Pickens lists this way the deeds of 2017-06-06
and the mortgages of 2018-02-02, which its type search cannot. A day where that fails too, or gives
another number of entries than its list, stays refused. Any other is loaded with a day_types_unread
data_issue that names the types, always, because the form does not list every type its index holds
(Pickens has an EXP): a day read so is never known to be whole.

A page that switches a reCAPTCHA on (the search button's 'if (x === true) {
grecaptcha.execute() }' or Kendo 2023's 'var isCaptchaApplicable = true') or asks for a
CAPTCHA raises CaptchaRequired and the build stops: a CAPTCHA is never attempted. A day after
the form's "Released through date" (some counties: "Verified through") is refused, unless the
config says that date is stale (trust_released_through: false).
"""

from __future__ import annotations

import html
import json
import re
import string
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import AccessDenied, PoliteClient
from equity.adapters.recorder_platform import ChallengeError, money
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
                     "consideration", "case_number", "type_note"})  # fmt: skip
REQUIRED_COLUMNS = frozenset({"recorded", "book_page", "doc_type", "party1", "party2", "item_id"})
DOC_KEYS = ("instrument", "book_page")

# The search button's handler: 'if (false === true) { grecaptcha.execute(); }' while the
# captcha is off for the search type.
_CAPTCHA_SWITCH = re.compile(
    r"if\s*\(\s*(\w+)\s*===\s*true\s*\)\s*\{\s*grecaptcha\.execute\(\s*\)", re.I
)
# Kendo 2023 pages set the switch in a variable that the shared AcclaimSearchPages.js reads
# ('var isCaptchaApplicable = false;' while the captcha is off).
_CAPTCHA_VAR = re.compile(r"\bisCaptchaApplicable\s*=(?!=)\s*[\"']?(\w+)", re.I)
# A page that asks for a CAPTCHA outright (a v2 widget or a refusal message).
_CAPTCHA_ASK = re.compile(
    r"class=[\"'][^\"']*\bg-recaptcha\b|"
    r"(?:re)?captcha\s+(?:is\s+)?(?:required|invalid|failed|verification\s+failed)|"
    r"verify\s+(?:that\s+)?you\s+are\s+(?:a\s+)?human",
    re.I,
)
# 'Released through date: 12/09/2026'; Dauphin (PA) writes 'Verified through: 12/16/2026'.
_RELEASED = re.compile(
    r"(?:Released through date|Verified through):\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I
)
_TAG = re.compile(r"<[^>]+>")
# ASP.NET's JSON date (Telerik grids): milliseconds since 1970 UTC, converted from the server's
# local time; '/Date(1796133997000)/'.
_MS_DATE = re.compile(r"^/Date\((-?\d+)\)/$")


# The Document Type form's list: '<input name="DocTypeInfoCheckBox" title="(M/SAT) MORTGAGE
# SATISFACTION" type="checkbox" value="215">'.
_LISTED_TYPE = re.compile(
    r"""<input\s+name="DocTypeInfoCheckBox"\s+title="\(([^)"]+)\)[^"]*"[^>]*\bvalue="(\d+)\"""",
    re.I,
)
# A name of a name search's list, with its number of entries, and the search the list's form holds.
_LISTED_NAME = re.compile(
    r"""NameListTreeView_Select_(?:(?!<li\b).)*?\((\d+)\)</span><input[^>]*"""
    r"""\bname="itemValue"[^>]*\bvalue="([^"]*)\"""",
    re.S,
)
_NAME_ITEM = "NameListTreeView_Select_"
_HELD_FIELD = re.compile(r"""<input name="(\w+)" type="text"[^>]*\bvalue="([^"]*)\"""")
# A day read by type with more failing types than this is a site in trouble, not a bad record.
MAX_UNREAD_TYPES = 5


class CaptchaRequired(ChallengeError):
    """The site asks for a CAPTCHA (or has switched its CAPTCHA on): stop, never attempt it."""


class DayRefused(RuntimeError):
    """One day's answer cannot be read as that day (no grid, another day's rows, a total that
    moved): nothing of it is kept, and a lake build leaves the day for its next run."""


class SearchFailed(DayRefused):
    """The site's own error line instead of a day's grid (search.by_type names it)."""


@dataclass(frozen=True)
class ByName:
    """search.by_type.by_name: the Name search one type is read through when its own search fails.
    It answers the names that begin with a text, each with its number of entries; the names picked
    from that list answer the grid."""

    path: str
    fields: Mapping[str, str]  # {name}, {types}, {m}, {d}, {yyyy}
    pick_path: str
    none_found: str


@dataclass(frozen=True)
class ByType:
    """search.by_type: the Document Type search a day is read through when its own search fails."""

    form_path: str
    path: str
    fields: Mapping[str, str]  # {types}: the type ids asked for
    error: str  # the site's error line
    may_lack: frozenset[str]  # types a day may be loaded without; any other leaves it refused
    by_name: ByName | None = None  # how any other type is tried before that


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
    # Santa Rosa answers a day with no documents with the search form again (the day filled
    # in, no grid): when set, that page is read as an empty day (no rows) instead of an error.
    empty_day_echoes_form: bool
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
    # The case number read out of its configured column (group 1), where the county writes it
    # into the remarks ('CASE # 26-123-CF/LOT 1'): the stored case_number is that group, or ''.
    case_number_pattern: re.Pattern[str] | None = None
    # The remarks a county writes as the kind of filing ('RELEASE' on a FEDERAL LIENS entry):
    # the stored type_note is the column's text when it is one of these, else '' (other
    # remarks, addresses and units, are never stored there).
    type_notes: frozenset[str] = frozenset()
    # False where the form's released-through date has stopped moving while the county keeps
    # indexing (Pend Oreille, WA: 'Released through date: 09/29/2021', rows through 2026 marked
    # unverified): fetch() then reads days after it, and each unverified entry's U flag gives
    # its document an index_unverified data_issue.
    trust_released_through: bool = True
    # Book types whose entries are not loaded at all (Pend Oreille's MARR book of marriage
    # certificates), whatever their doc type.
    exclude_book_types: frozenset[str] = frozenset()
    by_type: ByType | None = None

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

    def keys(
        self, description: str, book_type: str | None = None, note: str | None = None
    ) -> tuple[str, ...]:
        base = type_keys(description, self.type_suffixes)
        if self.book_type_keys and book_type and book_type.strip():
            book = type_key(book_type)
            base = tuple(f"{k} ({book})" for k in base) + base
        if note and note.strip():
            noted = type_key(note)
            base = tuple(f"{k} [{noted}]" for k in base) + base
        return base

    def spec(
        self, description: str, book_type: str | None = None, note: str | None = None
    ) -> DocSpec | None:
        """The mapping of a grid type; OTHER for a known type kept as other; None for a type
        the config does not know."""
        for key in self.keys(description, book_type, note):
            if key in self.types:
                return self.types[key]
            if key in self.other_types:
                return OTHER
        return None

    def excluded(
        self, description: str, book_type: str | None = None, note: str | None = None
    ) -> bool:
        if book_type and type_key(book_type) in self.exclude_book_types:
            return True
        return any(key in self.exclude_types for key in self.keys(description, book_type, note))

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


def _echoes_day(page: str, cfg: AcclaimConfig, fields: Mapping[str, str]) -> bool:
    """The page is the search form (form_marker) with every searched date field's value filled
    in as sent, and no grid."""
    if cfg.form_marker is None or cfg.form_marker not in page or cfg.results_marker in page:
        return False
    dated = [k for k, v in cfg.search_fields.items() if "{" in v]
    return bool(dated) and all(
        re.search(rf'name="{re.escape(k)}"[^>]*value="{re.escape(fields[k])}"', page) for k in dated
    )


def _date_fields(template: Mapping[str, str], day: date) -> dict[str, str]:
    parts = {"m": str(day.month), "d": str(day.day), "mm": f"{day.month:02d}",
             "dd": f"{day.day:02d}", "yyyy": f"{day.year:04d}"}  # fmt: skip
    return {k: str(v).format(**parts) for k, v in template.items()}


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
    by = search.get("by_type")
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
    case_from = d.get("case_number_pattern")
    if (case_patterns or case_from) and "case_number" not in columns:
        raise ValueError(f"config/{relpath}: exclude_case_patterns or case_number_pattern "
                         "needs a case_number column")  # fmt: skip
    books = frozenset(type_key(b) for b in d.get("exclude_book_types") or ())
    if books and "book_type" not in columns:
        raise ValueError(f"config/{relpath}: exclude_book_types needs a book_type column")
    notes = frozenset(type_key(n) for n in d.get("type_notes") or ())
    if bool(notes) != ("type_note" in columns):
        raise ValueError(f"config/{relpath}: a type_note column and type_notes go together")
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
        empty_day_echoes_form=bool(search.get("empty_day_echoes_form", False)),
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
        case_number_pattern=None if case_from is None else re.compile(str(case_from)),
        type_notes=notes,
        trust_released_through=bool(d.get("trust_released_through", True)),
        exclude_book_types=books,
        by_type=None
        if by is None
        else ByType(
            form_path=str(by["form"]),
            path=str(by["path"]),
            fields={str(k): str(v) for k, v in by["fields"].items()},
            error=str(by["error"]),
            may_lack=frozenset(type_key(str(t)) for t in by["may_lack"]),
            by_name=None
            if "by_name" not in by
            else ByName(
                path=str(by["by_name"]["path"]),
                fields={str(k): str(v) for k, v in by["by_name"]["fields"].items()},
                pick_path=str(by["by_name"]["pick"]),
                none_found=str(by["by_name"]["none_found"]),
            ),
        ),
    )


def captcha_required(page: str) -> bool:
    """True when the page switches its reCAPTCHA on for the search, or asks for one."""
    if _CAPTCHA_ASK.search(page):
        return True
    switch = _CAPTCHA_VAR.search(page)
    if switch is not None and switch.group(1).lower() != "false":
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
    server's local time '2026/12/01 08:06:37' (the county's timezone)."""
    text = "" if value is None else " ".join(str(value).split())
    m = _MS_DATE.match(text)
    if m is None:
        return text
    if timezone is None:
        raise RuntimeError(f"grid date {text!r} needs the county's timezone in its config")
    at = datetime.fromtimestamp(int(m.group(1)) / 1000, UTC).astimezone(ZoneInfo(timezone))
    # A Windows server applies today's kind of daylight saving to every old year, so a day it
    # stored as midnight comes out an hour early where the zone had none (Chelan WA: midnight on
    # 1913-10-25 reads 1913-10-24 23:00:00). Offices do not record at exactly 23:00:00.
    if at.year < 1987 and not at.dst() and (at.hour, at.minute, at.second) == (23, 0, 0):
        at = (at.replace(tzinfo=None) + timedelta(hours=1)).replace(tzinfo=at.tzinfo)
    return at.strftime("%Y/%m/%d %H:%M:%S")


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
        elif key == "case_number" and cfg.case_number_pattern is not None:
            m = cfg.case_number_pattern.search(s(field))
            out[key] = "" if m is None else " ".join(m.group(1).split())
        elif key == "type_note":
            note = type_key(s(field))
            out[key] = note if note in cfg.type_notes else ""
        else:
            out[key] = s(field)
    return out


def name_row(raw: Mapping[str, Any], cfg: AcclaimConfig) -> dict[str, Any]:
    """A row of a name search's grid, which has the first side under Name and the second under
    CrossPartyName, whichever of them the name asked for is on (Party says that: From, To)."""
    sides = {cfg.columns["party1"]: raw["Name"], cfg.columns["party2"]: raw["CrossPartyName"]}
    return grid_row({**raw, **sides}, cfg)


def parse_grid(
    content: bytes | str,
    cfg: AcclaimConfig,
    row: Callable[[Mapping[str, Any], AcclaimConfig], dict[str, Any]] = grid_row,
) -> tuple[int, list[dict[str, Any]]]:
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
    return total, [row(r, cfg) for r in data[cfg.grid_data_key] if isinstance(r, dict)]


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


def _other_days(rows: list[dict[str, Any]], day: date) -> list[dict[str, Any]]:
    return [r for r in rows if record_day(r["recorded"]) not in (None, day)]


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


def names_of(party1: str, party2: str, separator: str | None) -> set[str]:
    """The names of both sides of a grid row, as a name search's list prints them."""
    return {html.unescape(n) for side in (party1, party2) for n in names(side, separator)}


class AcclaimRecorderIndex(Adapter):
    """One county's AcclaimWeb index; subclasses (one per YAML) set source_id and config_file."""

    source_id: ClassVar[str] = "acclaim"
    config_file: ClassVar[str] = ""
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    # A CAPTCHA, a refused request or a changed page still stops the build.
    skip_errors: ClassVar[tuple[type[Exception], ...]] = (DayRefused,)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config(self.config_file)
        self._session: CookieTransport | None = None
        if client is None:
            # one session: the form POST holds the day the grid reads
            t = self._session = CookieTransport()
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
        self._slipped = 0  # entries of the last day read that came back on a later page
        # The types the last day read by type could not be read for; None: it was not read so.
        self._unread_types: list[str] | None = None
        self._named_types: list[str] = []  # the types of that day read through the name search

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
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return page

    def _search(self, day: date, by: AcclaimConfig | None = None) -> bool:
        """Submit the form for one day; the results page must hold the grid (True). A page
        showing the disclaimer again (the session expired) is accepted once more and the search
        repeated. With empty_day_echoes_form, the search form again with this day filled in and
        no grid is a day without documents (False). `by`: the config with another search's path and
        fields."""
        cfg = by or self.config
        fields = _date_fields(cfg.search_fields, day)
        page = self._checked(self._post(cfg.search_url, fields), f"the search for {day}")
        if cfg.results_marker in page:
            return True
        if cfg.disclaimer_path is not None and cfg.disclaimer_path.lower() in page.lower():
            self._accept_disclaimer()
            page = self._checked(self._post(cfg.search_url, fields), f"the search for {day}")
            if cfg.results_marker in page:
                return True
        if cfg.empty_day_echoes_form and _echoes_day(page, cfg, fields):
            return False
        if cfg.by_type is not None and cfg.by_type.error in page:
            raise SearchFailed(f"{self.source_id}: the site cannot search {day}")
        raise DayRefused(f"{self.source_id}: no results grid for {day}")

    def _grid(
        self,
        page_no: int,
        page_size: int,
        row: Callable[[Mapping[str, Any], AcclaimConfig], dict[str, Any]] = grid_row,
    ) -> tuple[int, list[dict[str, Any]]]:
        fields = {
            k: v.format(page=page_no, size=page_size) for k, v in self.config.grid_fields.items()
        }
        return parse_grid(self._post(self.config.grid_url, fields), self.config, row)

    def _day_rows(self, day: date) -> tuple[int, list[dict[str, Any]], int]:
        """Every grid row of one day, page by page: (Total, rows, rows of other days left out).

        Rows dated another day can be an earlier search's grid, so the day is asked for again in a
        new session, where there is none. When they come back they are the site's own answer
        (Highlands FL returns one deed of Sunday 2019-04-07 for the Saturday too), and their own
        day holds them."""
        total, rows = self._read_day(day)
        others = _other_days(rows, day)
        if others and self._session is not None:
            self._new_session()
            total, rows = self._read_day(day)
            others = _other_days(rows, day)
            rows = [r for r in rows if r not in others]
        elif others:
            on = record_day(others[0]["recorded"])
            raise DayRefused(f"{self.source_id}: the grid for {day} holds a row of {on}")
        return total - len(others), rows, len(others)

    def _new_session(self) -> None:
        if self._session is not None:
            self._session.jar.clear()
        self._form = None
        self._search_form()

    def _read_day(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        self._unread_types = None
        self._named_types = []
        self._slipped = 0  # of the whole day, however many searches it takes
        try:
            found = self._search(day)
        except SearchFailed:
            self._new_session()
            try:
                found = self._search(day)
            except SearchFailed:
                return self._read_by_type(day)
        return self._grid_rows(day) if found else (0, [])

    def _listed_types(self, by: ByType) -> dict[str, str]:
        """{type id: type} of the Document Type form, without the types never loaded."""
        url = self.config.base_url + by.form_path
        resp = self.client.get(url)
        page = self._checked(resp.content.decode("utf-8", errors="replace"), "the type form")
        listed = {i: html.unescape(code) for code, i in _LISTED_TYPE.findall(page)}
        if resp.status != 200 or not listed:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status}, no type list at {url}")
        return {i: code for i, code in listed.items() if not self.config.excluded(code)}

    def _read_by_type(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        """A day whose own search fails, through the Document Type search: a group of types that
        fails is halved, and a type that fails alone, twice, is read through the name search, or
        left unread and named where the day may lack it."""
        by = self.config.by_type
        assert by is not None  # SearchFailed is raised only with it
        listed = self._listed_types(by)
        total, rows = 0, []
        unread: list[str] = []
        retried: set[str] = set()
        groups = [list(listed)]
        while groups:
            ids = groups.pop()
            fields = {k: v.replace("{types}", ",".join(ids)) for k, v in by.fields.items()}
            try:
                found = self._search(day, replace(self.config, search_path=by.path,
                                                  search_fields=fields))  # fmt: skip
            except SearchFailed:
                half = len(ids) // 2
                if half:
                    groups += [ids[half:], ids[:half]]
                elif ids[0] not in retried:
                    retried.add(ids[0])
                    groups.append(ids)
                else:
                    code = listed[ids[0]]
                    if type_key(code) not in by.may_lack:
                        if by.by_name is None:
                            raise DayRefused(
                                f"{self.source_id}: {day} cannot be read whole, its {code} fails"
                            ) from None
                        more = self._read_by_name(day, by.by_name, ids[0], code)
                        self._named_types.append(code)
                        total += len(more)
                        rows += more
                        continue
                    unread.append(code)
                    if len(unread) > MAX_UNREAD_TYPES:
                        raise
                continue
            if found:
                n, more = self._grid_rows(day)
                total += n
                rows += more
        if not rows:
            raise DayRefused(f"{self.source_id}: no type of {day} could be read")
        self._unread_types = sorted(unread)
        # In the order the day's own search gives: a document's first entry gives its book and lot.
        rows.sort(key=lambda r: (r.get("item_id") is None, r.get("item_id") or 0))
        return total, rows

    def _read_by_name(self, day: date, by: ByName, type_id: str, code: str) -> list[dict[str, Any]]:
        """Each entry of one type of a day, through the names that begin with each letter and
        digit. Every name must answer the number of entries its list gives it. Any trouble on the
        way refuses the day, as the type search alone would, but for a CAPTCHA or a robots bar."""
        refused = f"{self.source_id}: {day} cannot be read whole, its {code}"
        found: dict[str, dict[str, Any]] = {}
        for start in string.ascii_uppercase + string.digits:
            try:
                rows = self._name_entries(day, by, type_id, start)
            except (DayRefused, ChallengeError, AccessDenied):
                raise
            except (RuntimeError, KeyError) as exc:
                raise DayRefused(f"{refused} fails by name too: {exc!r:.200}") from exc
            for r in rows:
                if type_key(r["doc_type"]) != type_key(code) or found.get(row_id(r), r) != r:
                    raise DayRefused(f"{refused} reads differently from one name to the next")
                found[row_id(r)] = r
        if not found:  # a type without documents answers its own search, it does not fail
            raise DayRefused(f"{refused} fails and no name is on it")
        return list(found.values())

    def _name_entries(
        self, day: date, by: ByName, type_id: str, start: str
    ) -> list[dict[str, Any]]:
        """The grid rows of the names of a day that begin with `start`: one for each name and
        entry it is on."""
        fields = {
            k: v.replace("{types}", type_id).replace("{name}", start) for k, v in by.fields.items()
        }
        what = f"the names of {day}"
        url = self.config.base_url + by.path
        page = self._checked(self._post(url, _date_fields(fields, day)), what)
        names = {html.unescape(n): int(c) for c, n in _LISTED_NAME.findall(page)}
        if len(names) != page.count(_NAME_ITEM) or not (names or by.none_found in page):
            raise RuntimeError(f"the list of names with {start} is not understood")
        if not names:
            return []
        held = {k: html.unescape(v) for k, v in _HELD_FIELD.findall(page)}
        ajax = {"NameList": "|||".join(names), "X-Requested-With": "XMLHttpRequest"}
        url = self.config.base_url + by.pick_path
        if self.config.results_marker not in self._checked(self._post(url, held | ajax), what):
            raise RuntimeError(f"no grid for the names with {start}")
        total, rows = self._grid(1, self.config.page_size, name_row)
        if not total == len(rows) == sum(names.values()):
            raise RuntimeError(f"the names with {start} have {sum(names.values())} entries, "
                               f"{len(rows)} of {total} came")  # fmt: skip
        picked = {" ".join(n.split()) for n in names}
        for r in rows:  # else the grid is an earlier search's
            both = names_of(r["party1"], r["party2"], self.config.name_separator)
            if picked.isdisjoint(both):
                raise RuntimeError(f"a row for the names with {start} carries none of them")
        return rows

    def _grid_rows(self, day: date) -> tuple[int, list[dict[str, Any]]]:
        """Every page of the grid of the search just made."""
        size = self.config.page_size
        total, rows = self._grid(1, size)
        pages = -(-total // size)
        for page_no in range(2, pages + 1):
            again, more = self._grid(page_no, size)
            if again != total:
                raise DayRefused(f"{self.source_id}: {day} total changed while paging")
            seen = {row_id(r) for r in rows}
            self._slipped += len({row_id(r) for r in more} & seen)
            rows.extend(more)
        return total, rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N documents of each type."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        released = released_through(self._search_form())
        if released is not None and day > released and cfg.trust_released_through:
            raise RuntimeError(
                f"{self.source_id}: {day} is after the released-through date {released}"
            )
        total, rows, other_days = self._day_rows(day)
        unique = list({row_id(r): r for r in rows}.values())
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
        body: dict[str, Any] = {
            "day": day.isoformat(),
            "released_through": None if released is None else released.isoformat(),
            "total": total,
            # Rows the site counted and did not send. An entry it lists twice on one page is no
            # missing row (`repeated` counts those); one that comes back on a later page is: the
            # pages moved while they were read, and another row may have slipped between them.
            "missing": max(total - len(rows) + self._slipped, 0),
            "excluded": excluded,
            "rows": [r for d in kept for r in d],
        }
        if (repeated := len(rows) - len(unique) - self._slipped) > 0:
            body["repeated"] = repeated
        if other_days:
            body["other_days"] = other_days
        if self._unread_types is not None:
            body["unread_types"] = self._unread_types
        if self._named_types:
            body["types_by_name"] = sorted(self._named_types)
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.form_url}?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def _excluded(self, doc: Sequence[Mapping[str, Any]]) -> bool:
        """A document is dropped when any of its entries has an excluded type, book type or
        case number."""
        cfg = self.config
        return any(
            cfg.excluded(r["doc_type"], r.get("book_type"), r.get("type_note"))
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
        by_type = "unread_types" in data
        if data.get("missing") or by_type:
            by_name = {k: data[k] for k in ("types_by_name",) if k in data}
            if by_name:
                by_name["names_asked"] = "beginning with A-Z or 0-9"
            kept = (
                "day", "total", "missing", *(("unread_types",) if by_type else ()),
                *(("types_by_name",) if by_name else ()),
            )  # fmt: skip
            ctx = RecordContext(
                fetched,
                self.config.county,
                f"day-{data['day']}",
                "record_date_search",
                {k: data[k] for k in kept},
            )
            yield ctx.source_record()
        if data.get("missing"):
            yield ctx.fact(
                "data_issue",
                issue_code="day_rows_missing",
                target_table="instrument",
                detail={"day": data["day"], "total": data["total"], "missing": data["missing"]},
            )
        if by_type:
            yield ctx.fact(
                "data_issue",
                issue_code="day_types_unread",
                target_table="instrument",
                detail={"day": data["day"], "read": data["total"],
                        "unread_types": data["unread_types"], "unlisted_types": "not asked",
                        **by_name},
            )  # fmt: skip
        unique = list({row_id(r): r for r in data["rows"]}.values())
        for doc in documents(unique, self.config.doc_key):
            if not self._excluded(doc):
                yield from self._document(fetched, today, data["day"], doc)

    def _document(
        self, fetched: Fetched, today: date, day: str, doc: Sequence[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        """One document from its index entries (usually one; the first gives the type, but for
        a substitution of trustee that also reconveys, and the dates and book/page; every entry
        gives its parties and parcel)."""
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
        spec = cfg.spec(r["doc_type"], r.get("book_type"), r.get("type_note"))
        if spec is None:
            yield issue("unknown_doc_code", "instrument", doc_type=r["doc_type"])
            spec = OTHER
        specs = [
            cfg.spec(e["doc_type"], e.get("book_type"), e.get("type_note")) or OTHER for e in doc
        ]
        # Whose roles an entry's two parties take: the document's, as one type covers them all.
        party_specs = [spec] * len(doc)
        kinds = {s.doc_type for s in specs}
        payoffs = [
            s for s in specs
            if s.doc_type in ("RELEASE", "PARTIAL_RELEASE") and "borrower" in (s.party1, s.party2)
        ]  # fmt: skip
        substitutes = sum(s.doc_type == "SUBSTITUTE_TRUSTEE" for s in specs)
        if payoffs and substitutes and len(payoffs) + substitutes == len(specs):
            # "Substitution of Trustee and Reconveyance" is indexed as two entries, mostly the
            # substitution first (Nevada CA, Chelan, Douglas and Pend Oreille WA). The loan is
            # paid off, so the reconveyance types the document; a partial one before a full one,
            # as a loan must not read as paid by mistake. For that reason too, a paper with any
            # other entry (a lien's release, a new loan) keeps its first entry's type.
            # The entries name other parties (lender and new trustee, then trustee and
            # borrower), so each keeps its own type's roles.
            spec = min(payoffs, key=lambda s: s.doc_type)
            party_specs = specs
        if len(kinds) > 1:
            yield issue(
                "conflicting_doc_types", "instrument", doc_types=[e["doc_type"] for e in doc]
            )
        if any(e.get("unverified") for e in doc):
            yield issue("index_unverified", "instrument")
        legals = [e["legal"] for e in doc if e.get("legal")]
        series8 = [e["series8"] for e in doc if e.get("series8")]
        legal = legals[0] if legals else (f"8TH SERIES {series8[0]}" if series8 else None)
        # The grid's amount is a JSON number; the lake's money columns take a Decimal (0 is none).
        value = money(r.get("consideration"))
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
        for side, role, name in (
            (col, as_role, n)
            for e, own in zip(doc, party_specs, strict=True)
            for col, as_role in (("party1", own.party1), ("party2", own.party2))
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
