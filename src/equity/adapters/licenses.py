"""Professional, occupational and business licenses published on Socrata, one YAML per dataset
in config/licenses/<st>.<agency>.<name>.yaml. One adapter class per file, generated at import.

A license names who holds it (a person or a company, often with an address) and what it is
(type, number, status, issue date). The existing registry tables carry it, so no schema is
added:

  business       one row per license record: sos_id = `id_prefix` + the record key, name =
                 the first non-empty `license.name` column (trade name, business name) else
                 the first holder's name, status, formed_on = first issue date, principal and
                 mailing address
  party          each holder (licensee, owner, qualifier, principal...) as printed
  business_role  holder -> license, role from config (mostly 'other'), title = the holder
                 title plus the license type ("LICENSEE: Electrician")
  address        normalized addresses

Holders come from columns of the license row (`holders`) and from related datasets keyed by
the same column (`related`, e.g. contractor principals or business owners). Rows sharing a
record key (one row per associated person, or one row per renewal) make one license record:
the license fields come from the representative row (the latest by `latest_by`, else the
first in canonical order) and holders from every row.

Partitions are ranges of the partition `key`, planned by keyset paging over its sorted
distinct values (no deep offsets), as in business_registry; a numeric key is compared as
text in every dataset so ranges agree.

`fetch` picks how rows are read (Socrata unless given):

  socrata  `portal` + `dataset`, as above; `related` datasets only here
  csv      one or more whole CSV files (`urls`), one partition each: state board extracts
           (Florida DBPR), a city's CKAN or Carto export. `columns` names a headerless
           file's columns; `delimiter`, `encoding` as needed. With `chunk_bytes`, each file
           is planned as byte windows found by 1-byte Range probes (never by downloading
           it) and a window holds the lines that start inside it, so a large file is read
           a part at a time. A fixture (`limit`) reads the file's first bytes with a Range
           request (all of it if ranges are ignored). With `zip_member`, each url is a zip
           downloaded whole (once per adapter) and the file is its member of that name (any
           case); `chunk_bytes` windows are then over the member's uncompressed bytes.
           `overflow: {into, sep}` repairs rows with more cells than the header (a tab
           typed inside a name, in a tab-delimited file): the surplus cells are joined back
           into column `into` with `sep`. `complete_rows: true` refuses a whole-file read
           whose last row has fewer cells than the header: a download cut off mid-row (a
           server that ends the response after a time limit, as CSLB's did at 150 s) fails
           the partition instead of loading part of the file.
           `skip_lines: n` drops the first n lines, printed before the header.

  arcgis   `urls` are ArcGIS layers and `columns` the only fields asked for: leave out phone
           numbers and e-mail addresses, and they are never downloaded. A partition is a range
           of the partition `key` as the server orders it (its value at every `chunk_rows`-th
           row), so the rows of one record always land in one partition. Dates arrive as
           milliseconds and are stored as ISO dates. Rows with no key cannot be stored: more
           than `keyless_max` of them (default 0) stops the load instead of losing them.

Every row becomes a dict of text keyed by column name, so the license mapping is the same
for all. `derived: {column: {join: [columns], sep, when, unless}}` adds columns to each row
before it is mapped: the non-empty `join` values joined with `sep` (default ' '), only on rows
where every `when` column holds one of its values and no `unless` column does (values
compared case-insensitively), else empty. E.g. a corporation's name printed over two
columns, read only on corporation rows, so person rows fall through to name parts.
Terms: `cost_model` (default free), `use_restrictions` (tags as in the parcel
configs, e.g. internal_use_only, no_redistribution; shown as RESTRICTED[...] in the source
row) and `robots_checked_on` (default `checked_on`).

Valid time (a convention, as for registries): a license runs from its first issue date (the
retrieval date when none is published); a role runs from the same day unless the related
dataset, or the holder's `valid_from` / `valid_to` columns, publish its own start and end.
Expiration dates stay in the raw record: the business table has no column for them.

Some lists print several facts in one name cell. A holder may name:
  cut: {at: "C/O", keep: before | after}   the part of the cell on one side of a mark. "ACME
           INC C/O JANE ROE" names a company and the person who answers for it: two holders.
  titles: {sep: " - ", words: {OWNER: member, ...}}   a title printed after the name, split
           off (into the role's title, and its role) only when every comma-separated word of
           it is in `words`; anything else stays part of the name, as printed. Several titles
           in a row all come off; the first one gives the role.

`join_titles: true` keeps every title of a person who holds several under one role from the same
day ("PRESIDENT; SECRETARY"); without it only the first is stored.

`roles_for: <source_id>` makes a file of the people on another license source's records
(CSLB's personnel file names the officers and qualifiers of the License Master's licenses):
no business row and no license address is written, and every role points at that source's
business, `id_prefix` + the record key (the same prefix as that source's, which may be none).
Such a file's holders may print several entries in one cell: `each` lists groups of columns
split on `each_sep` (default '|'), pieces taken in parallel within a group (the i-th title with
the i-th date) and every combination across groups; `when` / `unless` keep or drop the pieces as
in `derived`; `widths` reads a fixed-width name cell ([[last, 35], [first, 15], [middle,
null]]: parts in order, null = the rest) into its parts.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.arcgis import ArcGISQuery, get_json
from equity.adapters.arcgis import fetch_all as arcgis_all
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import OVERLAP, PoliteClient, RangeClient, Response, window_lines
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.socrata import SocrataQuery, fetch_all, quote
from equity.adapters.state_parcels import (
    normalized_address,
    parse_city_state_zip,
    parse_full_address,
)
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

LICENSE_DIR = CONFIG_DIR / "licenses"
PLAN_KEYS = 50_000
FIXTURE_BYTES = 262_144  # a csv fixture reads this much of the file
ROLES = frozenset({"member", "manager", "officer", "director", "organizer", "incorporator",
                   "registered_agent", "other"})  # fmt: skip
PART_NAMES = ("first", "middle", "last", "suffix")
_TRAILING_ST_ZIP = re.compile(
    r"^(?P<rest>.*?)[,\s]+(?P<st>[A-Za-z]{2})\s+(?P<zip>\d{5})(?:-?\d{4})?$"
)
US_STATES = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR", "CALIFORNIA": "CA",
    "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE", "DISTRICT OF COLUMBIA": "DC",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
    "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
    "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN",
    "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
    "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
    "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR",
    "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD",
    "TENNESSEE": "TN", "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA",
    "WASHINGTON": "WA", "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
    "PUERTO RICO": "PR",
}  # fmt: skip
_MDY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})")
_DMY = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})$")  # 17-MAR-00 (Florida DBPR)
_MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG",
                                       "SEP", "OCT", "NOV", "DEC"), 1)}  # fmt: skip
_YMD8 = re.compile(r"^(\d{4})(\d{2})(\d{2})$")


_CONTACT = re.compile(r"phone|e_?mail(?!ing)|(^|_)(fax|cell|mobile)(_|$)", re.I)


class LicenseConfigError(ValueError):
    pass


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    s = " ".join(str(value).split())
    return s or None


def parse_date(value: Any) -> date | None:
    """ISO (Socrata calendar_date), MM/DD/YYYY, DD-MON-YY or YYYYMMDD; anything else is
    None."""
    s = _text(value)
    if s is None:
        return None
    try:
        if len(s) >= 10 and s[4] == "-":
            return date.fromisoformat(s[:10])
        if m := _MDY.match(s):
            return date(int(m[3]), int(m[1]), int(m[2]))
        if (m := _DMY.match(s)) and m[2].upper() in _MONTHS:
            year = int(m[3])
            if len(m[3]) == 2:  # two-digit years: 00-49 are 2000s, 50-99 are 1900s
                year += 2000 if year < 50 else 1900
            return date(year, _MONTHS[m[2].upper()], int(m[1]))
        if m := _YMD8.match(s.split(".")[0]):
            return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return None


def _cols(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def _iso(value: Any) -> str | None:
    """An ArcGIS date (milliseconds since 1970, UTC; before 1970 is negative) as an ISO date."""
    if not isinstance(value, (int, float)):
        return _text(value)
    try:
        return (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)).date().isoformat()
    except OverflowError:
        return None


@dataclass(frozen=True)
class AddressSpec:
    """street columns joined; city/state/zip columns, or `city_state_zip` ('AUSTIN TX 78701'),
    or `line`, a one-line address ('1 MAIN ST, AUSTIN, TX 78701' or '1 MAIN ST AUSTIN TX
    78701' when the row's `city` column says where the street ends)."""

    street: tuple[str, ...] = ()
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    city_state_zip: str | None = None
    line: str | None = None

    @staticmethod
    def parse(data: Mapping[str, Any] | None) -> AddressSpec | None:
        if not data:
            return None
        unknown = set(data) - {"street", "city", "state", "zip", "city_state_zip", "line"}
        if unknown:
            raise LicenseConfigError(f"unknown address keys {sorted(unknown)}")
        return AddressSpec(
            _cols(data.get("street")), data.get("city"), data.get("state"), data.get("zip"),
            data.get("city_state_zip"), data.get("line"),
        )  # fmt: skip


def _zip5(value: Any) -> str | None:
    z = _text(value)
    return z[:5] if z and len(z) >= 5 and z[:5].isdigit() and z[:5] != "00000" else None


def address_of(row: Mapping[str, Any], spec: AddressSpec | None) -> dict[str, Any] | None:
    if spec is None:
        return None
    street = " ".join(p for p in (_text(row.get(c)) for c in spec.street) if p) or None
    city = _text(row.get(spec.city)) if spec.city else None
    state = _text(row.get(spec.state)) if spec.state else None
    zip5 = _zip5(row.get(spec.zip)) if spec.zip else None
    if spec.city_state_zip and (csz := _text(row.get(spec.city_state_zip))):
        c, s, z = parse_city_state_zip(csz)
        city, state, zip5 = city or c, state or s, zip5 or z
    if spec.line and (line := _text(row.get(spec.line))):
        street, city, state, zip5 = _one_line(line, street, city, state, zip5)
    if state is not None and len(state) != 2:
        state = US_STATES.get(state.upper())  # 'New York' -> NY; 'ST. JAMES' -> None
    return normalized_address(street, city, state.upper() if state else None, zip5)


def _one_line(
    line: str, street: str | None, city: str | None, state: str | None, zip5: str | None
) -> tuple[str | None, str | None, str | None, str | None]:
    s, c, st, z = parse_full_address(line)
    if c is not None:
        return street or s, city or c, state or st, zip5 or z
    m = _TRAILING_ST_ZIP.match(line)
    if m is None:
        return street or line, city, state, zip5
    rest = m["rest"].rstrip(", ")
    if city and rest.upper().endswith(" " + city.upper()):
        rest = rest[: -len(city)].rstrip(", ")
    return street or rest or None, city, state or m["st"].upper(), zip5 or m["zip"]


@dataclass(frozen=True)
class HolderSpec:
    """A person or company on a license: the first non-empty `name` column, else `parts`
    (first/middle/last/suffix columns) joined. `last_first` reads a one-column name printed
    'LAST, FIRST MIDDLE' into parts; `widths` reads a fixed-width one ('LEE' padded to 35,
    'ANN' padded to 15, then 'Q') into parts, the name then printed LAST FIRST MIDDLE with one
    space between. `split` cuts a one-column list of names ('ANN LEE, BO RAY') into one holder
    each. `title_field` names the column(s) holding the title (several: the non-empty values
    joined with ': '). `valid_from` / `valid_to` name date columns bounding the role. `each`,
    `each_sep`, `when` and `unless` cut a row into pieces (see the module doc)."""

    role: str = "other"
    title: str | None = None
    name: tuple[str, ...] = ()
    parts: Mapping[str, str] | None = None
    last_first: bool = False
    address: AddressSpec | None = None
    title_field: tuple[str, ...] = ()
    with_type: bool = True  # append the license type to the title
    split: str | None = None
    widths: tuple[tuple[str, int | None], ...] = ()
    valid_from: str | None = None
    valid_to: str | None = None
    each: tuple[tuple[str, ...], ...] = ()
    each_sep: str = "|"
    when: Mapping[str, frozenset[str]] = field(default_factory=dict)
    unless: Mapping[str, frozenset[str]] = field(default_factory=dict)
    cut: tuple[str, str] | None = None  # (mark, before | after)
    title_sep: str | None = None
    title_words: Mapping[str, str] = field(default_factory=dict)  # listed title -> role

    @staticmethod
    def parse(data: Mapping[str, Any]) -> HolderSpec:
        role = str(data.get("role", "other"))
        if role not in ROLES:
            raise LicenseConfigError(f"unknown business role {role!r}")
        parts = data.get("parts")
        if parts is not None and (set(parts) - set(PART_NAMES) or "last" not in parts):
            raise LicenseConfigError(f"parts needs 'last' and only {PART_NAMES}: {parts}")
        if not (data.get("name") or parts):
            raise LicenseConfigError("a holder needs name or parts")
        if data.get("split") and (parts or data.get("last_first")):
            raise LicenseConfigError("split works on name columns, without last_first")
        widths = _widths(data.get("widths"))
        if widths and (parts or data.get("last_first") or data.get("split")):
            raise LicenseConfigError("widths works on name columns, without last_first or split")
        cut = data.get("cut") or {}
        if cut and (set(cut) != {"at", "keep"} or cut["keep"] not in ("before", "after")):
            raise LicenseConfigError(f"cut is {{at: text, keep: before | after}}: {cut}")
        titles = data.get("titles") or {}
        words = {str(k).upper(): str(v) for k, v in (titles.get("words") or {}).items()}
        if titles and (set(titles) != {"sep", "words"} or not words or set(words.values()) - ROLES):
            raise LicenseConfigError(f"titles is {{sep: text, words: {{TITLE: role}}}}: {titles}")
        if (cut or titles) and (parts or widths or not data.get("name")):
            raise LicenseConfigError("cut and titles work on name columns")
        return HolderSpec(
            role=role, title=data.get("title"), name=_cols(data.get("name")),
            parts=dict(parts) if parts else None, last_first=bool(data.get("last_first")),
            address=AddressSpec.parse(data.get("address")),
            title_field=_cols(data.get("title_field")),
            with_type=bool(data.get("with_type", True)), split=data.get("split"),
            widths=widths, valid_from=data.get("valid_from"), valid_to=data.get("valid_to"),
            each=tuple(_cols(g) for g in data.get("each") or ()),
            each_sep=str(data.get("each_sep", "|")), when=_values(data.get("when")),
            unless=_values(data.get("unless")),
            cut=(str(cut["at"]).upper(), str(cut["keep"])) if cut else None,
            title_sep=str(titles["sep"]) if titles else None, title_words=words,
        )  # fmt: skip

    def titled(self, row: Mapping[str, Any]) -> tuple[HolderSpec, Mapping[str, Any]]:
        """This spec and the row with `cut` and `titles` applied to the name cell: the cell
        holds the name alone, and the spec carries the title and role printed after it."""
        if self.cut is None and self.title_sep is None:
            return self, row
        col = next((c for c in self.name if _text(row.get(c))), None)
        if col is None:
            return self, row
        who, spec = _text(row.get(col)) or "", self
        if self.cut is not None:
            at, keep = self.cut
            i = who.upper().find(at)
            if keep == "before":
                who = who if i < 0 else who[:i]
            else:
                who = "" if i < 0 else who[i + len(at) :]
            who = who.strip(" ,;")
        if self.title_sep is not None:
            said: list[str] = []
            while self.title_sep in who:  # several titles in a row are taken off one by one
                name, _, title = who.rpartition(self.title_sep)
                words = [_text(x) or "" for x in title.upper().split(",")]
                if not _text(name) or any(x not in self.title_words for x in words):
                    break
                who, said = name.strip(" ,;"), words + said
            if said:
                spec = replace(self, title=", ".join(dict.fromkeys(said)), title_field=(),
                               role=self.title_words[said[0]])  # fmt: skip
        return spec, {**row, col: who}

    def pieces(self, row: Mapping[str, Any]) -> list[dict[str, Any]]:
        """The row cut by `each` (one piece when there is none), kept by `when` / `unless`."""
        out: list[dict[str, Any]] = [dict(row)]
        for group in self.each:
            cut: list[dict[str, Any]] = []
            for r in out:
                cells = {c: _raw(r.get(c)).split(self.each_sep) for c in group}
                for i in range(max(len(v) for v in cells.values())):
                    cut.append({**r, **{c: v[i].strip() if i < len(v) else ""
                                        for c, v in cells.items()}})  # fmt: skip
            out = cut

        def cell(r: Mapping[str, Any], col: str) -> str:
            return (_text(r.get(col)) or "").upper()

        return [r for r in out
                if all(cell(r, c) in vs for c, vs in self.when.items())
                and not any(cell(r, c) in vs for c, vs in self.unless.items())]  # fmt: skip


def _raw(value: Any) -> str:
    """A cell as text with its spacing kept (fixed-width names), '' for none."""
    return "" if value is None or isinstance(value, (dict, list)) else str(value)


def _widths(data: Any) -> tuple[tuple[str, int | None], ...]:
    if not data:
        return ()
    if not (isinstance(data, list) and all(isinstance(p, list) and len(p) == 2 for p in data)):
        raise LicenseConfigError(f"widths is [[part, width], ...] in order: {data}")
    items = tuple((str(k), v) for k, v in data)
    keys = [k for k, _ in items]
    sized = [v for _, v in items[:-1]]
    rest = items[-1][1]
    if (
        set(keys) - set(PART_NAMES)
        or "last" not in keys
        or not all(isinstance(v, int) and v > 0 for v in sized)
        or not (rest is None or (isinstance(rest, int) and rest > 0))
    ):
        raise LicenseConfigError(
            f"widths is [[part, width], ...] over {PART_NAMES}, 'last' included, the last "
            f"width may be null (the rest): {data}"
        )
    return items


def names_someone(name: str) -> bool:
    """False for placeholders that name nobody: '0', '`', '-', 'N/A'."""
    c = clean(name)
    return any(ch.isalpha() for ch in c) and c not in {"NA", "N A", "NONE", "NULL", "UNKNOWN"}


def holders_of(row: Mapping[str, Any], spec: HolderSpec) -> list[tuple[str, dict[str, str | None]]]:
    """Every holder the row names under `spec` (one, or one per `split` piece)."""
    got = holder_of(row, spec)
    if got is None or spec.split is None:
        return [] if got is None else [got]
    parts = [p for p in (_text(x) for x in got[0].split(spec.split)) if p and names_someone(p)]
    return [(p, got[1]) for p in parts]


def _fixed(cell: str, widths: tuple[tuple[str, int | None], ...]) -> dict[str, str | None]:
    """A fixed-width name cell cut into parts ({'last': ..., 'first': ...})."""
    got: dict[str, str | None] = {}
    at = 0
    for part, width in widths:
        end = None if width is None else at + width
        got[part] = _text(cell[at:end])
        if end is None:
            break
        at = end
    return got


def holder_of(row: Mapping[str, Any], spec: HolderSpec) -> tuple[str, dict[str, str | None]] | None:
    """(raw name, name parts) or None when the row names nobody."""
    none: dict[str, str | None] = dict.fromkeys(("first_name", "middle", "last_name", "suffix"))
    for col in spec.name:
        if (who := _text(row.get(col))) and names_someone(who):
            if spec.widths and classify(who).party_kind != "org":
                vals = _fixed(_raw(row.get(col)).strip(), spec.widths)
                who = " ".join(v for k, _ in spec.widths if (v := vals.get(k))) or who
                if vals.get("last"):
                    return who, {"first_name": vals.get("first"), "middle": vals.get("middle"),
                                 "last_name": vals.get("last"),
                                 "suffix": vals.get("suffix")}  # fmt: skip
                return who, none
            if spec.last_first and "," in who and classify(who).party_kind != "org":
                last, _, rest = who.partition(",")
                given = rest.split()
                if last.strip() and given:
                    return who, {"first_name": given[0],
                                 "middle": " ".join(given[1:]) or None,
                                 "last_name": last.strip(), "suffix": None}  # fmt: skip
            return who, none
    if spec.parts:
        vals = {k: _text(row.get(c)) for k, c in spec.parts.items()}
        who = " ".join(v for k in PART_NAMES if (v := vals.get(k))) or None
        if who is None or not names_someone(who):
            return None
        if not vals.get("last") or (not vals.get("first") and classify(who).party_kind == "org"):
            return who, none  # a company printed in the last-name column has no name parts
        return who, {"first_name": vals.get("first"), "middle": vals.get("middle"),
                     "last_name": vals.get("last"), "suffix": vals.get("suffix")}  # fmt: skip
    return None


def _values(spec: Mapping[str, Any] | None) -> dict[str, frozenset[str]]:
    return {str(k): frozenset(str(x).strip().upper() for x in _cols(v) or ("",))
            for k, v in (spec or {}).items()}  # fmt: skip


@dataclass(frozen=True)
class Derived:
    """A column added to each row: `join` columns' non-empty values joined with `sep`, on
    rows that pass `when` (each column holds one of its values) and `unless` (no column
    does), else ''."""

    join: tuple[str, ...]
    sep: str = " "
    when: Mapping[str, frozenset[str]] = field(default_factory=dict)
    unless: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @staticmethod
    def parse(where: str, name: str, data: Mapping[str, Any]) -> Derived:
        if not isinstance(data, Mapping) or set(data) - {"join", "sep", "when", "unless"}:
            raise LicenseConfigError(f"{where}: derived {name!r} is {{join, sep, when, unless}}")
        if not _cols(data.get("join")):
            raise LicenseConfigError(f"{where}: derived {name!r} needs join columns")
        return Derived(_cols(data["join"]), str(data.get("sep", " ")), _values(data.get("when")),
                       _values(data.get("unless")))  # fmt: skip

    def value(self, row: Mapping[str, Any]) -> str:
        def cell(col: str) -> str:
            return (_text(row.get(col)) or "").upper()

        if any(cell(c) not in vs for c, vs in self.when.items()):
            return ""
        if any(cell(c) in vs for c, vs in self.unless.items()):
            return ""
        return self.sep.join(v for v in (_text(row.get(c)) for c in self.join) if v)


@dataclass(frozen=True)
class Related:
    dataset: str
    key: str
    holder: HolderSpec
    role_field: str | None
    role_map: Mapping[str, str]  # raw role (upper case) -> role
    valid_from_field: str | None
    valid_to_field: str | None


@dataclass(frozen=True)
class LicenseConfig:
    source_id: str
    state: str
    jurisdiction: str
    portal: str
    dataset: str
    key: str
    key_is_number: bool
    record_key: tuple[str, ...]
    id_prefix: str
    terms_url: str
    terms_summary: str
    checked_on: date
    name: tuple[str, ...]
    number: str | None
    type: str | None
    type_value: str | None
    status: str | None
    status_value: str | None
    issued_on: str | None
    latest_by: str | None
    address: AddressSpec | None
    mailing: AddressSpec | None
    holders: tuple[HolderSpec, ...]
    related: tuple[Related, ...]
    pii_fields: tuple[str, ...]
    fetch: str = "socrata"
    urls: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    chunk_bytes: int | None = None
    zip_member: str | None = None
    overflow_into: str | None = None
    overflow_sep: str = " "
    complete_rows: bool = False
    chunk_rows: int = 20_000
    keyless_max: int = 0
    skip_lines: int = 0
    join_titles: bool = False
    derived: Mapping[str, Derived] = field(default_factory=dict)
    cost_model: str = "free"
    use_restrictions: tuple[str, ...] = ()
    robots_checked_on: date | None = None
    roles_for: str | None = None  # another license source whose businesses these roles join

    @property
    def base_url(self) -> str:
        if self.fetch == "socrata":
            return f"{self.portal}/resource/{self.dataset}.json"
        return self.urls[0]

    def key_expr(self, column: str) -> str:
        return f"{column}::text" if self.key_is_number else column

    def get(self, name: str, default: Any = None) -> Any:
        """Config lookup in the lien-config style (record.py asks for skip_names)."""
        return getattr(self, name, default)


_TOP = {"source_id", "state", "jurisdiction", "portal", "dataset", "key", "key_is_number",
        "record_key", "id_prefix", "terms_url", "terms_summary", "checked_on", "license",
        "holders", "related", "pii_fields", "fetch", "urls", "columns", "delimiter",
        "encoding", "chunk_bytes", "zip_member", "overflow", "derived", "cost_model",
        "use_restrictions", "robots_checked_on", "complete_rows", "roles_for",
        "chunk_rows", "keyless_max", "skip_lines", "join_titles"}  # fmt: skip
FETCHES = {"socrata": "api", "csv": "bulk", "arcgis": "arcgis"}  # fetch -> access_method
COST_MODELS = frozenset({"free", "fee", "paid"})
_LICENSE = {"name", "number", "type", "type_value", "status", "status_value", "issued_on",
            "expires_on", "latest_by", "address", "mailing"}  # fmt: skip


def load_license(path: Path) -> LicenseConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if unknown := set(d) - _TOP:
        raise LicenseConfigError(f"{path.name}: unknown keys {sorted(unknown)}")
    lic = d.get("license") or {}
    if unknown := set(lic) - _LICENSE:
        raise LicenseConfigError(f"{path.name}: unknown license keys {sorted(unknown)}")
    if path.stem != d["source_id"]:
        raise LicenseConfigError(f"{path.name}: file must be named <source_id>.yaml")
    if not str(d.get("id_prefix") or "").strip() and not d.get("roles_for"):
        raise LicenseConfigError(f"{path.name}: id_prefix is required (keeps ids apart)")
    related = []
    for r in d.get("related") or ():
        role_map = {str(k).upper(): v for k, v in (r.get("role_map") or {}).items()}
        for v in role_map.values():
            if v not in ROLES:
                raise LicenseConfigError(f"{path.name}: unknown business role {v!r}")
        related.append(Related(
            dataset=r["dataset"], key=r["key"], holder=HolderSpec.parse(r["holder"]),
            role_field=r.get("role_field"), role_map=role_map,
            valid_from_field=r.get("valid_from"), valid_to_field=r.get("valid_to"),
        ))  # fmt: skip
    holders = tuple(HolderSpec.parse(h) for h in d.get("holders") or ())
    if not holders and not related:
        raise LicenseConfigError(f"{path.name}: a license source needs holders or related")
    fetch = str(d.get("fetch", "socrata"))
    if fetch not in FETCHES:
        raise LicenseConfigError(f"{path.name}: unknown fetch {fetch!r}")
    urls = _cols(d.get("urls"))
    if fetch == "socrata" and not (d.get("portal") and d.get("dataset")):
        raise LicenseConfigError(f"{path.name}: a socrata source needs portal and dataset")
    if fetch != "socrata" and (not urls or related):
        raise LicenseConfigError(f"{path.name}: a {fetch} source needs urls and no related")
    if fetch == "arcgis":
        asked = _cols(d.get("columns"))
        if not {d["key"], *_cols(d.get("record_key"))} <= set(asked):
            raise LicenseConfigError(f"{path.name}: an arcgis source needs columns (the fields "
                                     "asked for), the key among them")  # fmt: skip
        if private := [c for c in asked if _CONTACT.search(c)]:
            raise LicenseConfigError(f"{path.name}: never ask for phone or e-mail: {private}")
    if d.get("skip_lines") and (fetch != "csv" or d.get("chunk_bytes")):
        raise LicenseConfigError(f"{path.name}: skip_lines needs fetch csv, read whole")
    if d.get("zip_member") and fetch != "csv":
        raise LicenseConfigError(f"{path.name}: zip_member needs fetch csv")
    overflow = d.get("overflow") or {}
    if overflow and (set(overflow) - {"into", "sep"} or not overflow.get("into")):
        raise LicenseConfigError(f"{path.name}: overflow is {{into: column, sep: text}}")
    if d.get("roles_for") and (lic or related):
        raise LicenseConfigError(f"{path.name}: a roles_for source writes roles only: no "
                                 "license fields and no related")  # fmt: skip
    if str(d.get("cost_model", "free")) not in COST_MODELS:
        raise LicenseConfigError(f"{path.name}: cost_model must be one of {sorted(COST_MODELS)}")
    return LicenseConfig(
        source_id=d["source_id"], state=d["state"], jurisdiction=str(d["jurisdiction"]),
        portal=str(d.get("portal") or ""), dataset=str(d.get("dataset") or ""), key=d["key"],
        key_is_number=bool(d.get("key_is_number", False)),
        record_key=_cols(d.get("record_key")) or (d["key"],),
        id_prefix=str(d.get("id_prefix") or ""),
        terms_url=d["terms_url"], terms_summary=d["terms_summary"],
        checked_on=d["checked_on"], name=_cols(lic.get("name")), number=lic.get("number"),
        type=lic.get("type"), type_value=lic.get("type_value"), status=lic.get("status"),
        status_value=lic.get("status_value"), issued_on=lic.get("issued_on"),
        latest_by=lic.get("latest_by"), address=AddressSpec.parse(lic.get("address")),
        mailing=AddressSpec.parse(lic.get("mailing")), holders=holders,
        related=tuple(related), pii_fields=tuple(d.get("pii_fields") or ()),
        fetch=fetch, urls=urls, columns=_cols(d.get("columns")),
        delimiter=str(d.get("delimiter", ",")), encoding=str(d.get("encoding", "utf-8-sig")),
        chunk_bytes=int(d["chunk_bytes"]) if d.get("chunk_bytes") else None,
        zip_member=str(d["zip_member"]) if d.get("zip_member") else None,
        overflow_into=str(overflow["into"]) if overflow else None,
        overflow_sep=str(overflow.get("sep", " ")) if overflow else " ",
        complete_rows=bool(d.get("complete_rows", False)),
        chunk_rows=int(d.get("chunk_rows", 20_000)), keyless_max=int(d.get("keyless_max", 0)),
        skip_lines=int(d.get("skip_lines", 0)), join_titles=bool(d.get("join_titles", False)),
        derived={str(k): Derived.parse(path.name, str(k), v)
                 for k, v in (d.get("derived") or {}).items()},
        cost_model=str(d.get("cost_model", "free")),
        use_restrictions=tuple(sorted(d.get("use_restrictions") or ())),
        robots_checked_on=d.get("robots_checked_on"),
        roles_for=str(d["roles_for"]) if d.get("roles_for") else None,
    )  # fmt: skip


Holder = tuple[str, str | None, str, dict[str, Any] | None, dict[str, str | None],
               date | None, date | None]  # fmt: skip


class LicenseAdapter(Adapter):
    access_method: ClassVar[str] = "api"
    adapter_version: ClassVar[str] = "1"
    config: ClassVar[LicenseConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=300.0)
        self._members: dict[str, bytes] = {}  # zip_member: url -> the member's bytes

    def source_row(self) -> Mapping[str, Any]:
        c = self.config
        restricted = f"RESTRICTED[{','.join(c.use_restrictions)}] " if c.use_restrictions else ""
        return {
            "source_id": c.source_id,
            "kind": "sos",  # the nearest source kind: a state or city registry of names
            "jurisdiction": c.jurisdiction,
            "access_method": FETCHES[c.fetch],
            "base_url": c.base_url,
            "terms_url": c.terms_url,
            "terms_summary": restricted + c.terms_summary,
            "terms_checked_on": c.checked_on,
            "robots_checked_on": c.robots_checked_on or c.checked_on,
            "cost_model": c.cost_model,
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """Socrata: keyset paging over sorted distinct keys, each page of PLAN_KEYS keys one
        range. arcgis: key ranges of about chunk_rows rows. csv: one partition per file."""
        c = self.config
        if c.fetch == "arcgis":
            for u in c.urls:
                yield from self._layer_ranges(u)
            return
        if c.fetch != "socrata":
            for u in c.urls:
                yield from self._file_windows(u)
            return
        expr = c.key_expr(c.key)
        firsts: list[str] = []
        last: str | None = None
        while True:
            where = f"{expr} > {quote(last)}" if last is not None else f"{c.key} IS NOT NULL"
            q = SocrataQuery(c.portal, c.dataset, where, (expr,), PLAN_KEYS,
                             select=(f"distinct {expr} as k",))  # fmt: skip
            rows, _ = fetch_all(self.client, q, max_pages=1, sample=True)
            keys = [str(r["k"]) for r in rows if r.get("k") is not None]
            if not keys:
                break
            firsts.append(keys[0])
            last = keys[-1]
            if len(keys) < PLAN_KEYS:
                break
        for i, lo in enumerate(firsts):
            yield {"lo": lo, "hi": firsts[i + 1] if i + 1 < len(firsts) else ""}

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """The recorder's usual pseudonyms, but in a name cell read with `cut` or `titles` the
        mark and the listed title stay, so that a fixture still shows how the cell is read."""
        from equity.adapters.record import pseudonym, scrub

        data = json.loads(content)
        specs = [h for h in cls.config.holders if h.cut or h.title_sep]

        def hide(col: str, cell: str) -> str:
            mark = next((h.cut[0] for h in specs if h.cut and col in h.name), None)
            i = cell.upper().find(mark) if mark else -1
            if mark and i >= 0:
                left, right = cell[:i].strip(), cell[i + len(mark) :].strip()
                return f"{hide(col, left) if left else ''} {mark} {hide(col, right)}".strip()
            for h in specs:
                if h.title_sep and col in h.name and h.title_sep in cell:
                    name, _, title = cell.rpartition(h.title_sep)
                    if all(w.strip().upper() in h.title_words for w in title.split(",")):
                        return pseudonym(col, name) + h.title_sep + title
            return pseudonym(col, cell)

        kept = [{c: hide(c, r[c]) for h in specs for c in h.name
                 if isinstance(r.get(c), str) and r[c].strip()} for r in data["rows"]]  # fmt: skip
        out = scrub(data, cls.pii_fields)
        out["rows"] = [{**r, **k} for r, k in zip(out["rows"], kept, strict=True)]
        return canonical_json(out)

    def _layer(self, url: str) -> tuple[str, frozenset[str], int]:
        """(object id field, date fields, page size) of a layer."""
        meta = get_json(self.client, url, {"f": "json"})
        if not isinstance(meta, dict) or not meta.get("fields"):
            raise RuntimeError(f"{url}: not a layer")
        known = {str(f["name"]) for f in meta["fields"]}
        if gone := [c for c in self.config.columns if c not in known]:
            raise RuntimeError(f"{url}: the layer has no field {gone}")
        oid = meta.get("objectIdField") or next(
            f["name"] for f in meta["fields"] if f["type"] == "esriFieldTypeOID")  # fmt: skip
        dates = frozenset(str(f["name"]) for f in meta["fields"]
                          if f["type"] == "esriFieldTypeDate")  # fmt: skip
        return str(oid), dates, min(int(meta.get("maxRecordCount") or 1000), 2000)

    def _literal(self, value: str) -> str:
        return value if self.config.key_is_number else quote(value)

    def _layer_ranges(self, url: str) -> Iterator[dict[str, str]]:
        """Ranges of the key with about chunk_rows rows each. Rows are counted by the server,
        whose own ordering compares the keys, both here and in fetch."""
        c = self.config
        oid, _, _ = self._layer(url)
        some = f"{c.key} IS NOT NULL"

        def count(where: str) -> int:
            asked = {"where": where, "returnCountOnly": "true", "f": "json"}
            got = get_json(self.client, url + "/query", asked)
            if "count" not in got:
                raise RuntimeError(f"{url}: no row count: {got}")
            return int(got["count"])

        rows = count(some)
        lost = count("1=1") - rows
        if lost > c.keyless_max:
            raise RuntimeError(f"{url}: {lost} rows have no {c.key}: choose another key")
        firsts: list[str] = []
        for at in range(0, rows, c.chunk_rows):
            q = ArcGISQuery(url, some, (c.key,), tuple(dict.fromkeys((c.key, oid))), 1).params(at)
            feats = get_json(self.client, url + "/query", q).get("features") or []
            if not feats:
                raise RuntimeError(f"{url}: no row at {at} of {rows}")
            value = str(feats[0]["attributes"][c.key])
            if value not in firsts[-1:]:
                firsts.append(value)
        for i, lo in enumerate(firsts):
            yield {"url": url, "lo": lo, "hi": firsts[i + 1] if i + 1 < len(firsts) else ""}

    def _fetch_layer(self, request: FetchRequest) -> Fetched:
        c, p = self.config, request.params
        url = p.get("url") or c.urls[0]
        limit = int(p["limit"]) if "limit" in p else None
        oid, dates, page = self._layer(url)
        where = f"{c.key} IS NOT NULL"
        if p.get("lo"):
            where = f"{c.key} >= {self._literal(p['lo'])}"
            where += f" AND {c.key} < {self._literal(p['hi'])}" if p.get("hi") else ""
        q = ArcGISQuery(
            url, where, c.columns, tuple(dict.fromkeys((c.key, oid))), min(limit or page, page)
        )
        feats, _ = arcgis_all(self.client, q, max_pages=1 if limit else 10_000, sample=bool(limit))
        rows = [{k: _iso(v) if k in dates else v for k, v in f["attributes"].items()}
                for f in feats]  # fmt: skip
        return Fetched(
            source_id=c.source_id, request=f"{url}/query?where={where}",
            retrieved_at=datetime.now(UTC), http_status=200,
            content=canonical_json({"url": url, "where": where, "rows": rows}),
            content_type="application/json",
        )  # fmt: skip

    def _range(self, column: str, lo: str, hi: str) -> str:
        expr = self.config.key_expr(column)
        where = f"{expr} >= {quote(lo)}"
        return where + (f" AND {expr} < {quote(hi)}" if hi else "")

    def _rows(self, dataset: str, where: str, order: str, limit: int | None) -> list[Any]:
        q = SocrataQuery(self.config.portal, dataset, where, (order, ":id"), limit or 50_000)
        rows, _ = fetch_all(self.client, q, max_pages=1 if limit else 10_000, sample=bool(limit))
        return rows

    def _member(self, url: str) -> bytes:
        """The `zip_member` file inside the zip at url (downloaded once per adapter)."""
        if url not in self._members:
            resp = self.client.get(url)
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status} from {url}")
            want = str(self.config.zip_member).lower()
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1].lower() == want]
                if not names:
                    raise RuntimeError(f"{url}: no member {self.config.zip_member!r}")
                self._members[url] = zf.read(names[0])
        return self._members[url]

    def _file_windows(self, url: str) -> Iterator[dict[str, str]]:
        chunk = self.config.chunk_bytes
        if chunk is None:
            yield {"url": url}
            return
        if self.config.zip_member:  # windows over the member, not the zip
            size = len(self._member(url))
            for lo in range(0, max(size, 1), chunk):
                yield {"url": url, "lo": str(lo), "hi": str(lo + chunk)}
            return
        if self._get_range(url, 0, 0).status != 206:  # no byte ranges here: the whole file
            yield {"url": url}
            return
        lo = 0
        while lo == 0 or self._get_range(url, lo, lo).status == 206:
            yield {"url": url, "lo": str(lo), "hi": str(lo + chunk)}
            lo += chunk

    def _get_range(self, url: str, first: int, last: int) -> Response:
        get_range = getattr(self.client, "get_range", None)
        if not callable(get_range):
            raise LicenseConfigError(f"{self.source_id}: byte windows need a RangeClient")
        resp: Response = get_range(url, first, last)
        return resp

    def _window(self, url: str, lo: int, hi: int) -> bytes:
        """The lines of the file that start in [lo, hi) (the header line excluded)."""
        start = max(lo - 1, 0)
        want = hi + OVERLAP - 1
        if self.config.zip_member:
            data = self._member(url)[start : want + 1]
        else:
            resp = self._get_range(url, start, want)
            if resp.status == 416:  # the window starts past the end
                return b""
            if resp.status not in (200, 206):
                raise RuntimeError(f"HTTP {resp.status} from {url}")
            data = resp.content if resp.status == 206 else resp.content[start : want + 1]
        lines = window_lines(data, lo, hi, start, len(data) < want - start + 1)
        if lo == 0 and lines and not self.config.columns:
            lines = lines[1:]
        return b"".join(lines)

    def _header(self, url: str) -> list[str]:
        if self.config.columns:
            return list(self.config.columns)
        if self.config.zip_member:
            content = self._member(url)[:65_536]
        else:
            head = self._get_range(url, 0, 65_535)
            if head.status not in (200, 206):
                raise RuntimeError(f"HTTP {head.status} from {url}")
            content = head.content
        first = content.split(b"\n", 1)[0].decode(self.config.encoding, "replace")
        return [h.strip() for h in next(csv.reader([first], delimiter=self.config.delimiter))]

    def _csv_rows(
        self, url: str, limit: int | None, window: tuple[int, int] | None = None
    ) -> list[dict[str, str]]:
        c = self.config
        if window is not None:
            header = self._header(url)
            data = self._window(url, *window)
        elif c.zip_member:
            data = self._member(url)
            if limit and len(data) > FIXTURE_BYTES and b"\n" in data[:FIXTURE_BYTES]:
                data = data[: data.rindex(b"\n", 0, FIXTURE_BYTES)]  # a fixture: the start
            header = []
        else:
            get_range = getattr(self.client, "get_range", None)
            if limit and callable(get_range):
                resp = get_range(url, 0, FIXTURE_BYTES - 1)
            else:
                resp = self.client.get(url)
            if resp.status not in (200, 206):
                raise RuntimeError(f"HTTP {resp.status} from {url}")
            data = resp.content
            if resp.status == 206 and b"\n" in data:
                data = data[: data.rindex(b"\n")]  # the last line may be cut off
            header = []
        text = data.decode(c.encoding, "replace")
        for _ in range(c.skip_lines):
            text = text.partition("\n")[2]
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=c.delimiter)
        if window is None:
            header = list(c.columns) or [h.strip() for h in next(reader, [])]
        rows = []
        into = header.index(c.overflow_into) if c.overflow_into in header else None
        last: list[str] = header
        for r in reader:
            last = r
            if into is not None and len(r) > len(header):  # a delimiter typed inside a cell
                extra = len(r) - len(header)
                joined = c.overflow_sep.join(v.strip() for v in r[into : into + extra + 1])
                r = [*r[:into], joined, *r[into + extra + 1 :]]
            if any(v.strip() for v in r):
                rows.append(dict(zip(header, (v.strip() for v in r), strict=False)))
            if limit and len(rows) >= limit:
                break
        if c.complete_rows and not limit and window is None and len(last) < len(header):
            raise RuntimeError(f"{url}: the file ends mid-row ({len(last)} of {len(header)} "
                               "cells): the download was cut off")  # fmt: skip
        return rows

    def _fetch_file(self, request: FetchRequest) -> Fetched:
        c = self.config
        p = request.params
        url = p.get("url") or c.urls[0]
        limit = int(p["limit"]) if "limit" in p else None
        window = (int(p["lo"]), int(p["hi"])) if "lo" in p and "limit" not in p else None
        rows = self._csv_rows(url, limit, window)
        body: dict[str, Any] = {"url": url, "rows": rows}
        asked = url
        if window is not None:
            body.update(lo=window[0], hi=window[1])
            asked = f"{url}#bytes={window[0]}-{window[1] - 1}"
        return Fetched(
            source_id=c.source_id, request=asked, retrieved_at=datetime.now(UTC),
            http_status=200, content=canonical_json(body), content_type="application/json",
        )  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """socrata params: lo, hi (key range; empty hi = open end); limit (fixtures).
        csv params: url (one of `urls`; default the first); lo, hi (byte window, with
        `chunk_bytes`); limit (fixtures: the file's first rows)."""
        c = self.config
        if c.fetch == "arcgis":
            return self._fetch_layer(request)
        if c.fetch != "socrata":
            return self._fetch_file(request)
        p = request.params
        limit = int(p["limit"]) if "limit" in p else None
        where = self._range(c.key, p["lo"], p.get("hi", ""))
        rows = self._rows(c.dataset, where, c.key_expr(c.key), limit)
        body: dict[str, Any] = {"portal": c.portal, "where": where, "rows": rows}
        keys = sorted({str(r[c.key]) for r in rows if r.get(c.key) is not None})
        for rd in c.related:
            expr = c.key_expr(rd.key)
            if limit:
                related = []
                for i in range(0, len(keys), 300):
                    ids = ",".join(quote(k) for k in keys[i : i + 300])
                    related += self._rows(rd.dataset, f"{expr} in ({ids})", expr, None)
            else:
                related = self._rows(rd.dataset, self._range(rd.key, p["lo"], p.get("hi", "")),
                                     expr, None)  # fmt: skip
            body[rd.dataset] = related
        return Fetched(
            source_id=c.source_id,
            request=f"{c.portal}/resource/{c.dataset}.json?$where={where}",
            retrieved_at=datetime.now(UTC),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        c = self.config
        data = json.loads(fetched.content)
        records: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
        for raw_row in data["rows"]:
            r = {**raw_row, **{k: d.value(raw_row) for k, d in c.derived.items()}}
            rk = tuple(_text(r.get(k)) or "" for k in c.record_key)
            if all(rk) and _text(r.get(c.key)):
                records[rk].append(r)
        related: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for rd in c.related:
            for r in data.get(rd.dataset, []):
                if k := _text(r.get(rd.key)):
                    related[k][rd.dataset].append(r)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        for rk in sorted(records):
            rows = sorted(records[rk], key=canonical_json)
            key = _text(rows[0].get(c.key)) or ""
            yield from self._license(fetched, observed, rk, rows, related.get(key, {}))

    def _representative(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        col = self.config.latest_by
        if col is None:
            return rows[0]
        return max(rows, key=lambda r: (parse_date(r.get(col)) or date.min,
                                        canonical_json(r)))  # fmt: skip

    def _license(
        self,
        fetched: Fetched,
        observed: date,
        rk: tuple[str, ...],
        rows: list[dict[str, Any]],
        related: Mapping[str, list[dict[str, Any]]],
    ) -> Iterator[NormalizedRow]:
        c = self.config
        record_key = "|".join(rk)
        raw = {"rows": rows, **{k: sorted(v, key=canonical_json) for k, v in related.items()}}
        ctx = RecordContext(fetched, c.jurisdiction, record_key, "license", raw)
        yield ctx.source_record()
        first = self._representative(rows)
        ltype = (_text(first.get(c.type)) if c.type else None) or c.type_value
        issued = parse_date(first.get(c.issued_on)) if c.issued_on else None
        if issued is not None and issued > observed:
            issued = None
        valid_from = issued or observed
        holders: list[Holder] = []
        for spec in c.holders:
            for r in (piece for row in rows for piece in spec.pieces(row)):
                start = parse_date(r.get(spec.valid_from)) if spec.valid_from else None
                end = parse_date(r.get(spec.valid_to)) if spec.valid_to else None
                as_said, cell = spec.titled(r)
                for got in holders_of(cell, as_said):
                    holders.append(self._holder(r, as_said, got, ltype, start, end))
        for rd in c.related:
            for r in related.get(rd.dataset, []):
                for got in holders_of(r, rd.holder):
                    holders.append(self._related(r, rd, got, ltype))
        sos_id = c.id_prefix + record_key
        if c.roles_for is not None:  # the business row is the other source's
            yield from self._roles(ctx, sos_id, record_key, observed, valid_from, holders)
            return
        name = next(
            (n for col in c.name if (n := _text(first.get(col))) and names_someone(n)), None
        )
        if name is None and holders:
            name = sorted(holders, key=lambda h: (h[0], h[2]))[0][2]
        if name is None:
            yield ctx.fact("data_issue", issue_code="missing_license_name",
                           target_table="business", detail={"key": record_key})  # fmt: skip
            return
        principal = address_of(first, c.address)
        mailing = address_of(first, c.mailing)
        for addr in (principal, mailing):
            if addr is not None:
                yield NormalizedRow("address", addr)
        yield ctx.fact(
            "business", sos_id=sos_id, name=name, org_form=classify(name).org_form,
            status=(_text(first.get(c.status)) if c.status else None) or c.status_value,
            formed_on=issued, status_date=None,
            principal_address_id=None if principal is None else principal["address_id"],
            mailing_address_id=None if mailing is None else mailing["address_id"],
            valid_from=valid_from, valid_to=None,
        )  # fmt: skip
        yield from self._roles(ctx, sos_id, record_key, observed, valid_from, holders)

    def _roles(
        self,
        ctx: RecordContext,
        sos_id: str,
        record_key: str,
        observed: date,
        valid_from: date,
        holders: list[Holder],
    ) -> Iterator[NormalizedRow]:
        c = self.config
        seen: set[tuple[str, str, date]] = set()
        parties: set[str] = set()

        def order(h: Holder) -> tuple[Any, ...]:
            return (h[0], h[2], h[1] or "", canonical_json(h[4]), h[5] or date.min,
                    h[6] or date.min, canonical_json(h[3]))  # fmt: skip

        def role_key(h: Holder) -> tuple[str, str, date]:
            start = h[5] if h[5] is not None and h[5] <= observed else valid_from
            return stable_id(c.source_id, record_key, h[0], clean(h[2])), h[0], start

        ordered = sorted(holders, key=order)
        titles: dict[tuple[str, str, date], list[str]] = defaultdict(list)
        for h in ordered:
            if h[1] and h[1] not in titles[role_key(h)]:
                titles[role_key(h)].append(h[1])
        for h in ordered:
            role, title, who, addr, parts, _, end = h
            party_id, _, role_from = role_key(h)
            if c.join_titles:
                title = "; ".join(titles[role_key(h)]) or None
            role_to = end if end is not None and end >= role_from else None
            if (party_id, role, role_from) in seen:
                continue
            seen.add((party_id, role, role_from))
            if party_id not in parties:  # one party row per name, however many roles
                parties.add(party_id)
                if addr is not None:
                    yield NormalizedRow("address", addr)
                pc = classify(who)
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=who, party_kind=pc.party_kind,
                    org_form=pc.org_form, org_name_norm=pc.org_name_norm,
                    address_id=None if addr is None else addr["address_id"], **parts,
                )  # fmt: skip
            yield ctx.fact("business_role", sos_id=sos_id, party_id=party_id, role=role,
                           title=title, valid_from=role_from, valid_to=role_to)  # fmt: skip

    def _related(
        self,
        r: Mapping[str, Any],
        rd: Related,
        got: tuple[str, dict[str, str | None]],
        ltype: str | None,
    ) -> Holder:
        raw_role = _text(r.get(rd.role_field)) if rd.role_field else None
        spec = rd.holder
        if raw_role is not None:
            spec = replace(spec, role=rd.role_map.get(raw_role.upper(), spec.role),
                           title=raw_role)  # fmt: skip
        start = parse_date(r.get(rd.valid_from_field)) if rd.valid_from_field else None
        end = parse_date(r.get(rd.valid_to_field)) if rd.valid_to_field else None
        return self._holder(r, spec, got, ltype, start, end)

    def _holder(
        self,
        row: Mapping[str, Any],
        spec: HolderSpec,
        got: tuple[str, dict[str, str | None]],
        ltype: str | None,
        start: date | None,
        end: date | None,
    ) -> Holder:
        named = [v for col in spec.title_field if (v := _text(row.get(col)))]
        title = ": ".join(named) or spec.title
        if spec.with_type and ltype:
            title = f"{title}: {ltype}" if title else ltype
        return (spec.role, title, got[0], address_of(row, spec.address), got[1], start, end)

    def _file_health(self) -> HealthReport:
        c = self.config
        try:
            if c.fetch == "arcgis":
                got = self._fetch_layer(FetchRequest({"limit": "5"}))
                rows = json.loads(got.content)["rows"]
            else:
                rows = self._csv_rows(c.urls[0], 5)
        except (RuntimeError, ValueError, OSError) as e:
            return HealthReport(c.source_id, False, datetime.now(UTC), str(e)[:200], ())
        ok = bool(rows) and c.key in rows[0]
        shape = tuple(sorted(rows[0])) if ok else ()
        return HealthReport(c.source_id, ok, datetime.now(UTC), "ok" if ok else "no rows", shape)

    def health(self) -> HealthReport:
        c = self.config
        if c.fetch != "socrata":
            return self._file_health()
        q = SocrataQuery(c.portal, c.dataset, f"{c.key} IS NOT NULL", (c.key_expr(c.key),), 1)
        resp = self.client.get(q.url, q.params(0))
        try:
            rows = json.loads(resp.content)
        except ValueError:
            rows = []
        ok = resp.status == 200 and isinstance(rows, list) and bool(rows) and c.key in rows[0]
        shape = tuple(sorted(rows[0])) if ok else ()
        detail = "ok" if ok else f"status={resp.status}"
        return HealthReport(c.source_id, ok, datetime.now(UTC), detail, shape)


def adapter_class(cfg: LicenseConfig) -> type[LicenseAdapter]:
    return type(
        f"License_{cfg.source_id.replace('.', '_')}",
        (LicenseAdapter,),
        {"source_id": cfg.source_id, "config": cfg, "pii_fields": cfg.pii_fields,
         "access_method": FETCHES[cfg.fetch]},
    )  # fmt: skip


@cache
def all_license_adapters() -> tuple[type[LicenseAdapter], ...]:
    return tuple(adapter_class(load_license(p)) for p in sorted(LICENSE_DIR.glob("*.yaml")))
