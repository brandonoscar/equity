"""Config-driven statewide parcel adapters: one YAML file per state in config/states/.

Every free statewide parcel layer differs only in where it lives and what it calls things, so
each state is data, not code. A config names the ArcGIS layer, how to split it into counties,
and which source field holds each canonical attribute. The adapter class for each config is
built at import time and registered like any hand-written adapter.

Config keys (see config/states/README.md):
  source_id, state, layer_url, order_by, page_size, min_interval_s, terms{...},
  county: {field, format: fips3|fips5|int|name|code_map, code_map: {...}} | {constant: fips3}
  fields: {parcel_id, owner1, owner2, mail_line1, mail_line2, mail_city, mail_state, mail_zip,
           land_value, bldg_value, total_value, assessed_value, tax_year, deed_book, deed_page}
           each value a source field name, {const: value}, {year_of: date field},
           [key parts] (joined with '-'), {join: [fields]} (non-empty parts, space-joined;
           with {cut: pattern} what the pattern matches is taken out, e.g. a care-of note)
           or {first_of: [fields]} (the first non-empty one), or with {beside: [fields]} the
           first whose column in the same place of `beside` is filled too, so a street and a
           city are never taken from two different people's addresses;
           or {undouble: field} (a street line printing its house number twice, read once);
           or {part_of: field, pattern: regex} (the pattern's one group, for a column that
           holds a whole address: 'URB X, 5 CALLE 2, PR, Puerto Rico, 00956'; no match, no value);
           parcel_id may be {padded: [fields], widths: [2, 12, 7]}: the parts of the number,
           each with leading zeros to its width, joined with '-'; all are needed;
           mail_full may be {lines: [fields]}: address lines in print order, the last filled one
           being 'CITY ST ZIP' whichever column it is in (Minnesota tax-roll exports);
           mail_form / situs_form: line_city_state_zip splits a one-string address without
           commas ('100 TEST ST BELPRE OH 45714') after its street suffix;
           or {match: field, pattern: regex} (the regex's one group when the whole value
           matches, else nothing: e.g. pattern 'R0*([1-9][0-9]*)' reads account 'R000012345'
           as the id '12345' another source uses);
           tax_year may also be {as_retrieved: true}: the layer has no roll-year field and
           publishes current values, so the values are recorded as observed on the retrieval
           date (tax_year = that date's year, valid_from = that date, never a guessed Jan 1).
           A config that maps homestead and tax_year but no value still keeps the flag, on an
           assessment row without amounts;
           or {present: field} ('Y' when the field holds any code, else unknown: an exemption
           code column that is blank for everyone who has none)
           or {positive: field} ('Y' when the amount is above 0, else unknown: an exemption
           only some owner-occupants can get, so a 0 says nothing about occupancy)
           or {lookup: [fields], codes: {code: value}} (the publisher's code table: a listed
           code in any of the fields gives its value; an unlisted or blank code gives nothing,
           and listed codes that disagree across the fields give nothing)
           or {undashed: field} (a parcel number without its punctuation, so it equals the
           plain form the statewide layer or the county's tax lists use)
           or {dashed: field, groups: [5, 3]} (the other way: a dash after the first 5
           characters and after the next 3; a number too short to fill the groups and
           leave a rest stays as printed)
           or, for mail_zip, {zip_number: field} (a ZIP the layer stores as a number, so 7030 is
           New Jersey's 07030: the zeros come back only when that makes a ZIP of the address's
           state, else the short number gives no ZIP)
  value_basis: what the source's value fields mean (free text, recorded in source terms)
  assessment_valid_from: tax_year_jan1 | prior_july1
  mail_form: line_csz when fields.mail_full prints 'LINE, CITY ST ZIP'
  parcel_id_prefix: text put before every parcel id (town code for town-unique ids)

The last recorded document (deed) of a parcel:
  fields.deed_book / deed_page / deed_ref (book and page, also written on owner rows),
  fields.deed_number (the recorder's document number) and fields.deed_date (its recording date).
  A config that maps deed_date gets one instrument row per parcel (doc_type DEED unless
  deed_types says otherwise) linked to the parcel by an instrument_parcel row (method
  assessor_deed_ref), whether or not the parcel has an owner name; a reference without a
  number or a full book and page, or without a valid date, writes nothing. deed_date is one of
    field name           ISO text 'YYYY-MM-DD' (anything after the 10th character ignored)
    {date_of: field}     an ArcGIS date field (epoch milliseconds, UTC)
    {ymd: field}         eight digits YYYYMMDD, number or text
    {mmddyy: field, century_pivot: P}
                         six-digit text MMDDYY. The two-digit year rule is fixed per config,
                         never chosen per row: YY < P is 20YY, YY >= P is 19YY (P = 40 reads
                         '122019' as 2019-12-20 and '081766' as 1966-08-17). A date that does
                         not exist, or is later than the day the row was fetched, is no date.
    {yyyymmdd: field}    eight-digit text or number YYYYMMDD ('20220929')
    {mmddyyyy: field}    eight-digit text MMDDYYYY ('09292022', True Automation PACS exports)
    {yyyy_mmdd: field}   text 'YYYY-MMDD' ('2021-0817', Fayette PA's nine-character SALEDATE);
                         anything else, or a date that does not exist, is no date
    {yymmdd: field, century_pivot: P}
                         six-digit text YYMMDD ('220929'), same fixed pivot rule as mmddyy.
                         For both, all zeros, placeholders and dates that do not exist are no
                         date.
    {mdyyyy: field}      text 'M/D/YYYY' or 'MM/DD/YYYY' ('9/29/2022', '09/29/2022'; or with '-'
                         for both separators, '09-29-2022'), with an
                         optional time part that is ignored ('9/29/2022 12:00:00 AM'). A
                         two-digit year, a date that does not exist or anything else is no date.
    {mon_d_yyyy: field}  text 'Mon D YYYY' with an English three-letter month, as SQL Server
                         prints a datetime ('Sep 11 2026 12:00AM', 'Nov  3 2008 12:00AM': Fort
                         Bend CAD's DEEDDATE); runs of spaces count as one and a trailing time
                         is ignored. Any other month word, a date that does not exist or a year
                         before 1000 is no date.
    {ymd_parts: [year, month, day]}
                         three fields holding the year (four digits), month and day as whole
                         numbers or digit text (Chatham GA's Sale_YY / Sale_MM / Sale_DD). A
                         missing part, a year before 1000 or a date that does not exist is no date.
                         The year may instead be [century, year_in_century], two fields read
                         as century * 100 + year (Pennsylvania county CAMA layers' SaleCn 20 +
                         SaleYr 16 = 2016); a year_in_century outside 0-99 is no date.
  deed_types: {code: [DOC_TYPE, label]} for fields.deed_type: the source's document-type codes
    (documented by the publisher) with the canonical doc_type and a label for doc_type_raw;
    a code that is not listed (unrecorded, blank) writes no instrument.
  deed_label: doc_type_raw for a config without deed_type (default 'last deed of record').
  deed_date_min: ISO date; earlier dates are the source's placeholder (Henrico's 1800-01-01)
    and write nothing. A number, book or page of only zeros ('0', '0000') is no reference.
  deed_date_exclude: ISO dates the source writes for a year-only or unknown date (Winchester
    VA's 2000-01-01 on sales known only by year); a deed on one of them writes nothing.
  deed_number_pattern: regex the whole deed_number must match (e.g. the deed-type prefixes of a
    number that carries the document type, 'WD 12345'); a row whose number does not match, or
    that has none, writes no instrument (no number, no date).
  One field holding both forms (book/page on older deeds, an instrument number on newer ones:
    Tioga PA's SLH_BOOK_PG '1234/0567' or '202100228') maps to both: deed_ref with an anchored
    deed_ref_pattern for the book/page form and deed_number as {match: field, pattern} for the
    number form (or deed_book / deed_page as two match specs on the field). A value matching
    neither writes nothing; leave deed_number_pattern out, since it drops every book/page row.
  deed_number_from: ISO date the recorder moved from books to instrument numbers, read off the
    source's own rows: a deed dated earlier reads only its book/page, one dated on or after it
    only its number. For a field whose number-like values were another form before the switch
    (Lancaster PA's DEED_BK_PG: book and page run together, '5626216', before 2001), and for a
    book/page that cannot be the dated deed's (Clearfield PA's deed field still holds the
    previous deed's book-page on rows sold after the switch, '0758-121' on a 2003 sale).

Parcel location (one parcel_geometry row per parcel; methods in adapters/parcel_location.py,
coverage in docs/sources/parcel-geometry.md). Either
  location: server_centroid   polygon FeatureServer that answers returnCentroid=true: one
                              point per parcel, no polygon downloaded (the cheap default)
  location: rings             polygon layer without returnCentroid (MapServers): the rings are
                              fetched (geometryPrecision 7) and the centroid computed here;
                              keep_polygon: true also stores the polygon as WKB
  location: point             point layer: the feature's own point
or, for a table with coordinates in its columns, fields.lat + fields.lon (decimal degrees) or
fields.point (a GeoJSON / Socrata point column). A parcel published as several rows takes the
point of the row whose attributes are used (lowest order_by); with rings, the rings of all its
rows.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.arcgis_adapter import ArcGISCountyAdapter
from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.building import PARCEL_COLUMNS as BUILDING_COLUMNS
from equity.adapters.building import parcel_facts
from equity.adapters.http import PoliteClient
from equity.adapters.lender_listing import LenderListing, lender_listing
from equity.adapters.parcel_location import (
    LOCATION_MODES,
    location,
    parse_point,
    point_of,
    ring_centroid,
    shape_of,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.geo import County, counties_in, county_by_fips, county_by_name, state_fips
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import stable_id

STATES_DIR = CONFIG_DIR / "states"
# Same format, one file per county, for states without a free statewide layer.
COUNTIES_DIR = CONFIG_DIR / "counties"
CANONICAL = (
    "parcel_id", "owner1", "owner2", "mail_line1", "mail_line2", "mail_full",
    "mail_city_state_zip", "mail_city", "mail_state", "mail_zip", "land_value", "bldg_value",
    "total_value", "assessed_value", "tax_year", "deed_book", "deed_page", "deed_ref",
    "deed_number", "deed_date", "deed_type", "situs_line1", "situs_full", "situs_city",
    "situs_state", "situs_zip", "owner_type", "homestead", "land_use_code", "land_use_desc",
    "zoning", "lat", "lon", "point", "year_built", "effective_year_built", "living_sqft",
    "building_count", "residential_units", "land_sqft", "census_block", "legal_desc",
)  # fmt: skip
VALUE_FIELDS = ("land_value", "bldg_value", "total_value", "assessed_value")
# Situs addresses are often the owner's home: pseudonymized in fixtures like mailing addresses.
PII_CANONICAL = ("owner1", "owner2", "mail_line1", "mail_line2", "mail_full",
                 "situs_line1", "situs_full")  # fmt: skip
_TRUE = {"Y", "YES", "T", "TRUE", "H", "HX", "HOMESTEAD", "ENROLLED"}
_FALSE = {"N", "NO", "F", "FALSE", "NOT ENROLLED", "NON-HOMESTEAD", "NON HOMESTEAD", "NONHOMESTEAD"}


def parse_homestead(value: Any) -> bool | None:
    """Homestead flag from a roll field: a positive amount (e.g. Florida's homestead just
    value) or a yes/no code is True/False; anything else is unknown (None), never guessed."""
    text = _text(value)
    if text is None:
        return None
    up = text.upper()
    if up in _TRUE:
        return True
    if up in _FALSE:
        return False
    try:
        return float(up.replace(",", "").replace("$", "")) > 0
    except ValueError:
        return None


# One-string postal address: "LINE , CITY, ST 12345[-6789]". Without the comma layout the
# whole string stays as the street line: we never guess where a street ends and a city begins.
_FULL = re.compile(
    r"^(?P<line>.+?)\s*,\s*(?P<city>[^,]+?)\s*,\s*"
    r"(?P<st>[A-Za-z]{2})\s+(?P<zip>\d{5})(?:-?\d{4})?\s*$"
)


# A ZIP+4 slot left empty ('70043-', St. Bernard Parish) still ends the ZIP.
_CSZ = re.compile(r"^(?P<city>.+?)[,\s]+(?P<st>[A-Za-z]{2})\s*(?P<zip>\d{5})(?:-?\d{4}|-)?\s*$")


def parse_city_state_zip(text: str) -> tuple[str | None, str | None, str | None]:
    """'WASHINGTON DC 20001-1234' / 'Austin, TX 78701' -> (city, state, zip5). The field holds
    only city/state/ZIP, so everything before the 2-letter state is the city."""
    m = _CSZ.match(text.strip())
    if m is None:
        return None, None, None
    return " ".join(m.group("city").split()).rstrip(","), m.group("st").upper(), m.group("zip")


def normalized_address(
    street: str | None, city: str | None, state: str | None, zip5: str | None
) -> dict[str, Any] | None:
    """An address row holds only normalized parts, so one norm_key always means one content.
    The raw text stays in the source record."""
    parts = [clean(x or "") or None for x in (street, city, state)]
    if not (parts[0] or parts[1] or zip5):
        return None
    norm_key = "|".join(p or "" for p in (*parts, zip5))
    return {"address_id": stable_id("address", norm_key), "line1": parts[0], "line2": None,
            "city": parts[1], "state": parts[2], "zip5": zip5, "norm_key": norm_key}  # fmt: skip


def parse_full_address(text: str) -> tuple[str, str | None, str | None, str | None]:
    """-> (line, city, state, zip5). A line break ends a line of the address as a comma does
    ('PO BOX 1\\nHOPE, KS 67449', Dickinson County KS)."""
    m = _FULL.match(re.sub(r"[\s,]*[\r\n]+\s*", ", ", text.strip()))
    if m is None:
        return " ".join(text.split()), None, None, None
    return (" ".join(m.group("line").split()), " ".join(m.group("city").split()),
            m.group("st").upper(), m.group("zip"))  # fmt: skip


def parse_address_lines(text: str) -> tuple[str, str, str | None, str | None] | None:
    """An address printed on separate lines, the last of them 'CITY, ST 12345[-6789]'
    ('PO BOX 100 \\nALTO, NM 88312') -> (line, city, state, zip5). None for any other layout."""
    lines = [" ".join(x.split()) for x in text.splitlines() if x.strip()]
    if len(lines) < 2:
        return None
    city, st, zip5 = parse_city_state_zip(lines[-1])
    return (" ".join(lines[:-1]), city, st, zip5) if city else None


def parse_gap_address(text: str) -> tuple[str, str | None, str | None, str | None]:
    """'12 OAK ST   BRADFORD PA 16701' -> (line, city, state, zip5), split at the last run of
    two or more spaces. Text with no such run, or no 'CITY ST ZIP' after it, stays whole."""
    line, gap, tail = text.strip().rpartition("  ")
    city, st, zip5 = parse_city_state_zip(tail) if gap and line.strip() else (None, None, None)
    if zip5 is None:
        return " ".join(text.split()), None, None, None
    return " ".join(line.split()), city, st, zip5


_ZIP = re.compile(r"^\s*(\d{5})")
# The first digits of every ZIP that starts with 0, by state (USPS three-digit prefixes).
_ZERO_ZIPS: Mapping[str, tuple[str, ...]] = {
    "CT": ("060", "061", "062", "063", "064", "065", "066", "067", "068", "069"),
    "MA": ("01", "020", "021", "022", "023", "024", "025", "026", "027", "055"),
    "ME": ("039", "04"),
    "NH": ("030", "031", "032", "033", "034", "035", "036", "037", "038"),
    "NJ": ("07", "08"),
    "NY": ("005", "06390"),
    "PR": ("006", "007", "009"),
    "RI": ("028", "029"),
    "VI": ("008",),
    "VT": ("050", "051", "052", "053", "054", "056", "057", "058", "059"),
}  # fmt: skip
_TRAILING_ZIP = re.compile(r"^(?P<rest>.*?)\s+(?P<zip>\d{5})(?:-\d{4})?\s*$")
# USPS Publication 28 street suffixes (abbreviation and full word), and what may follow the
# suffix and still be part of the street line: a direction or a unit.
STREET_SUFFIXES = frozenset({
    "ST", "STREET", "AVE", "AV", "AVENUE", "RD", "ROAD", "DR", "DRIVE", "LN", "LANE", "CT",
    "COURT", "BLVD", "BOULEVARD", "PL", "PLACE", "WAY", "WY", "CIR", "CIRCLE", "TER", "TERRACE",
    "PKWY", "PARKWAY", "HWY", "HIGHWAY", "TRL", "TRAIL", "PIKE", "SQ", "SQUARE", "LOOP", "RUN",
    "XING", "PT", "CV", "PATH", "ALY", "ROW", "TPKE", "PLZ", "HTS", "CRES", "BND", "EXT",
})  # fmt: skip
_DIRECTIONS = frozenset({"N", "S", "E", "W", "NE", "NW", "SE", "SW"})
_UNITS = frozenset({"APT", "UNIT", "STE", "SUITE", "#", "LOT", "BLDG", "FL"})
# A line that ends in a number, not a suffix: a numbered road ('100 TWP RD 12', '100 N US
# ROUTE 23 S') or a post office box.
_NUMBERED_LINE = re.compile(
    r"^(?:\d\S*\s+)?(?:[NSEW]\.?\s+)?"
    r"(?:(?:US|STATE|ST|COUNTY|CO|CTY|TOWNSHIP|TWP|TOWN)\.?\s+"
    r"(?:ROUTE|RTE?|HWY|HIGHWAY|ROAD|RD)\.?|US|SR|CR|TR)"
    r"\s+\d+[A-Z]?(?:\s+(?:[NSEW]|[NS][EW]))?(?=\s|$)"
    r"|^P\.?\s*O\.?\s*BOX\s+\d+[A-Z]?(?=\s|$)", re.IGNORECASE)  # fmt: skip
# Suffixes that follow another suffix word on one street name ('OAK VIEW RD') and start no city.
_LAST_SUFFIXES = frozenset({"RD", "ROAD", "LN", "LANE", "DR", "DRIVE"})


def parse_line_city_zip(text: str) -> tuple[str, str | None, str | None]:
    """'20 22 TEST WY MANCHESTER 45144' -> ('20 22 TEST WY', 'MANCHESTER', '45144').
    The street line ends at the first street suffix after the street name (a suffix right
    after the house number is the name: '12 COURT ST', '9 ST CLAIR AVE'); a direction and a
    unit after it stay on the line, the rest is the city. A numbered road or a PO box ends at its
    number ('100 TWP RD 12 ASHLAND 44805'), and no city starts with a digit. With no trailing
    ZIP, or no suffix, the text stays whole as the line (with the ZIP split off if there is one)."""
    words = " ".join(text.split())
    m = _TRAILING_ZIP.match(words)
    if m is None:
        return words, None, None
    line, city = _split_line_city(m.group("rest"))
    return line, city, m.group("zip")


def _split_line_city(rest: str) -> tuple[str, str | None]:
    """The street line and the city of one 'STREET CITY' text (rules: parse_line_city_zip)."""
    tokens = rest.split(" ")
    if numbered := _NUMBERED_LINE.match(rest):
        end = len(numbered.group(0).split(" "))
        if end + 1 < len(tokens) and tokens[end].upper() in _UNITS:
            end += 2
        return " ".join(tokens[:end]), " ".join(tokens[end:]) or None
    first = 1 if tokens and tokens[0][:1].isdigit() else 0
    while first < len(tokens) and tokens[first][:1].isdigit():  # '20 22 ...', '1/2'
        first += 1
    end = next((i for i in range(first + 1, len(tokens)) if tokens[i].upper() in STREET_SUFFIXES),
               -1)  # fmt: skip
    if end < 0:
        return rest, None
    end += 1
    if end + 1 < len(tokens) and tokens[end].upper() in _LAST_SUFFIXES:
        end += 1
    if end < len(tokens) and tokens[end].upper() in _DIRECTIONS:
        end += 1
    if end + 1 < len(tokens) and tokens[end].upper() in _UNITS:
        end += 2
    while end < len(tokens) and tokens[end][:1].isdigit():
        end += 1
    return " ".join(tokens[:end]), " ".join(tokens[end:]) or None


_TRAILING_STATE_ZIP = re.compile(
    r"^(?P<rest>.*\S)\s+(?P<st>[A-Za-z]{2})\s+(?P<zip>\d{5}(?:-\d{4})?)\s*$")  # fmt: skip


def parse_line_city_state_zip(
    text: str, state: str | None = None
) -> tuple[str, str | None, str | None, str | None]:
    """'100 TEST ST BELPRE OH 45714' -> ('100 TEST ST', 'BELPRE', 'OH', '45714'): the state
    and ZIP come off the end, the rest is split like parse_line_city_zip. Without a trailing
    state and ZIP the text stays whole as the line, unless it ends in the given state (a county
    that prints no ZIP: '100 TEST RD OH')."""
    words = " ".join(text.split())
    m = _TRAILING_STATE_ZIP.match(words)
    if m is None:
        if state and words.upper().endswith(f" {state}"):
            line, city = _split_line_city(words[: -len(state)].rstrip())
            return line, city, state, None
        return words, None, None, None
    line, city, zip5 = parse_line_city_zip(f"{m.group('rest')} {m.group('zip')}")
    return line, city, m.group("st").upper(), zip5


_NULLS = {"", "NULL", "NONE", "N/A", "<NULL>"}


class StateConfigError(ValueError):
    pass


@dataclass(frozen=True)
class LayerSpec:
    url: str
    # Per-layer county rule (e.g. one layer per county: {constant: "001"}); None = config's.
    county: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class StateConfig:
    path: Path
    source_id: str
    state: str
    layer_url: str
    order_by: str
    page_size: int
    min_interval_s: float
    county: Mapping[str, Any]
    fields: Mapping[str, Any]
    terms: Mapping[str, Any]
    value_basis: str
    assessment_valid_from: str = "tax_year_jan1"
    extra_pii: tuple[str, ...] = field(default_factory=tuple)
    # Published limits on use (e.g. no_mailing_list, no_resale). Recorded in source terms so
    # exports that would violate them can be blocked.
    use_restrictions: tuple[str, ...] = field(default_factory=tuple)
    layers: tuple[LayerSpec, ...] = ()
    paginate: bool = True
    # Fixed where clause ANDed into every query (e.g. "ROLL_YEAR = 2026" for layers that keep
    # one row per parcel per year).
    base_filter: str | None = None
    # How a one-string situs is laid out when it is not 'LINE, CITY, ST ZIP':
    # line_city_zip = 'NUMBER STREET SUFFIX CITY ZIP' with no commas (Ohio's statewide view).
    # line_city_state_zip = the same with a state before the ZIP (Ohio auditors' joined layers).
    situs_form: str | None = None
    # How a one-string, comma-less mail_full is laid out: line_city_state_zip; gap =
    # 'STREET   CITY ST ZIP', a run of 2+ spaces between the street and the city (McKean PA);
    # or line_csz = 'LINE, CITY ST ZIP' (one comma before the city, none before the state).
    mail_form: str | None = None
    # Situs lines that are the source's word for no address ('UNASSIGNED'): not an address.
    skip_situs: frozenset[str] = frozenset()
    # Regex with named groups `book` and `page` for a combined deed reference ("282 - 520").
    deed_ref_pattern: str | None = None
    # Regex the whole deed_number must match for a row to write its last deed (see docstring).
    deed_number_pattern: str | None = None
    # Split the layer into object-id windows of this many ids instead of one request per
    # county, for layers whose counties are too big to fetch in one go (Florida). The county
    # still comes from each row's county field.
    partition_window: int | None = None
    # Split each county into object-id windows of this many ids (one stats query per county
    # at plan time), so a big county is many small fetches instead of one long one.
    county_window: int | None = None
    # Text put before every parcel id, for a town layer whose ids are unique only within the
    # town (Rhode Island plat-lot numbers): "CR " + "22-94-0" = the statewide PlatLot.
    parcel_id_prefix: str = ""
    # Document-type code -> (canonical doc_type, label) for fields.deed_type; see the module
    # docstring. Empty: every dated reference is a DEED labelled deed_label.
    deed_types: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    deed_label: str = "last deed of record"
    deed_date_min: date | None = None
    deed_date_exclude: frozenset[date] = frozenset()
    deed_number_from: date | None = None
    # Parcel location from the layer's geometry: server_centroid | rings | point (module
    # docstring); None = none requested (or lat/lon/point columns, which need no request).
    location: str | None = None
    keep_polygon: bool = False
    # The bank / lender / mortgage-company column of the roll (adapters/lender_listing.py).
    lender_listing: LenderListing | None = None

    def layer(self, index: int) -> LayerSpec:
        return self.layers[index] if self.layers else LayerSpec(self.layer_url)

    @property
    def layer_count(self) -> int:
        return len(self.layers) or 1

    def county_spec(self, index: int) -> Mapping[str, Any]:
        return self.layer(index).county or self.county

    @property
    def state_fips(self) -> str:
        return state_fips(self.state)

    def source_field(self, canonical: str) -> str | None:
        spec = self.fields.get(canonical)
        return spec if isinstance(spec, str) else None

    @property
    def source_fields(self) -> tuple[str, ...]:
        names = {self.order_by}
        if self.lender_listing is not None:
            names.add(self.lender_listing.field)
        names |= {v for v in self.fields.values() if isinstance(v, str)}
        names |= {str(x) for v in self.fields.values() if isinstance(v, list) for x in v}
        names |= {str(v["year_of"]) for v in self.fields.values()
                  if isinstance(v, dict) and "year_of" in v}  # fmt: skip
        names |= {str(x) for v in self.fields.values()
                  if isinstance(v, dict) and "join" in v for x in v["join"]}  # fmt: skip
        names |= {str(x) for v in self.fields.values()
                  if isinstance(v, dict) and "first_of" in v
                  for x in [*v["first_of"], *(v.get("beside") or [])]}  # fmt: skip
        names |= {str(x) for v in self.fields.values()
                  if isinstance(v, dict) and "lines" in v for x in v["lines"]}  # fmt: skip
        names |= {str(x) for v in self.fields.values()
                  if isinstance(v, dict) and "padded" in v for x in v["padded"]}  # fmt: skip
        names |= {str(v["nyc_bbl10"]) for v in self.fields.values()
                  if isinstance(v, dict) and "nyc_bbl10" in v}  # fmt: skip
        names |= {str(v["present"]) for v in self.fields.values()
                  if isinstance(v, dict) and "present" in v}  # fmt: skip
        names |= {str(x) for v in self.fields.values()
                  if isinstance(v, dict) and "lookup" in v for x in v["lookup"]}  # fmt: skip
        names |= {str(v["positive"]) for v in self.fields.values()
                  if isinstance(v, dict) and "positive" in v}  # fmt: skip
        names |= {str(x) for v in self.fields.values() if isinstance(v, dict) and "match" in v
                  for x in _match_columns(v["match"])}  # fmt: skip
        names |= {str(v[k]) for v in self.fields.values() if isinstance(v, dict)
                  for k in ("undouble", "undashed", "dashed", "part_of", "zip_number")
                  if k in v}  # fmt: skip
        names |= {str(v[k]) for v in self.fields.values() if isinstance(v, dict)
                  for k in _DATE_FORMS if k in v}  # fmt: skip
        names |= {str(y) for v in self.fields.values() if isinstance(v, dict) and "ymd_parts" in v
                  for x in v["ymd_parts"] for y in (x if isinstance(x, list) else [x])}  # fmt: skip
        for i in range(self.layer_count):
            spec = self.county_spec(i)
            if "field" in spec:
                names.add(str(spec["field"]))
        return tuple(sorted(names))

    @property
    def pii_fields(self) -> tuple[str, ...]:
        mapped = {m for c in PII_CANONICAL if (m := self.source_field(c))}
        for c in PII_CANONICAL:
            spec = self.fields.get(c)
            if isinstance(spec, list):  # several columns joined, e.g. [PropAddr1, PropAddr2]
                mapped |= {str(x) for x in spec}
            elif isinstance(spec, dict):
                mapped |= {str(x) for k in ("join", "first_of", "lines") for x in spec.get(k) or ()}
                mapped |= {str(spec[k]) for k in ("undouble", "part_of") if k in spec}
                mapped |= {str(x) for x in _match_columns(spec.get("match", []))}
        # a named "lender" is sometimes the owner or another person
        if self.lender_listing is not None and self.lender_listing.values == "names":
            mapped.add(self.lender_listing.field)
        return tuple(sorted(mapped | set(self.extra_pii)))


def load_config(path: Path) -> StateConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise StateConfigError(f"{path.name}: expected a mapping")
    required = ("source_id", "state", "order_by", "county", "fields", "terms", "value_basis")
    missing = [k for k in required if k not in data]
    if "layer_url" not in data and "layers" not in data:
        missing.append("layer_url or layers")
    if missing:
        raise StateConfigError(f"{path.name}: missing {missing}")
    layers: list[LayerSpec] = []
    for item in data.get("layers") or []:
        if isinstance(item, str):
            layers.append(LayerSpec(item.rstrip("/")))
        elif isinstance(item, dict) and "url" in item:
            layers.append(LayerSpec(str(item["url"]).rstrip("/"), item.get("county")))
        else:
            raise StateConfigError(f"{path.name}: each layer is a URL or {{url, county}}")
    unknown = set(data["fields"]) - set(CANONICAL)
    if unknown:
        raise StateConfigError(f"{path.name}: unknown canonical fields {sorted(unknown)}")
    for name, spec in data["fields"].items():
        if isinstance(spec, dict) and "part_of" in spec:
            groups = re.compile(str(spec.get("pattern", ""))).groups
            if groups != 1:
                raise StateConfigError(
                    f"{path.name}: {name}: part_of needs a pattern with one group"
                )
        if isinstance(spec, dict) and spec.get("cut") is not None:
            try:
                re.compile(str(spec["cut"]))
            except re.error as e:
                raise StateConfigError(f"{path.name}: {name}: cut is not a pattern: {e}") from e
        if isinstance(spec, dict) and "zip_number" in spec and name != "mail_zip":
            raise StateConfigError(f"{path.name}: {name}: zip_number is for mail_zip")
    if "parcel_id" not in data["fields"]:
        raise StateConfigError(f"{path.name}: fields.parcel_id is required")
    # Values without a tax year are never written (no assessment row), so mapping them alone
    # silently loses them; a layer with no year field says so with {as_retrieved: true}.
    if set(data["fields"]) & set(VALUE_FIELDS) and "tax_year" not in data["fields"]:
        raise StateConfigError(
            f"{path.name}: value fields need fields.tax_year "
            "(a field, {const: year}, {year_of: date} or {as_retrieved: true})"
        )
    ty = data["fields"].get("tax_year")
    if isinstance(ty, dict) and "as_retrieved" in ty and ty["as_retrieved"] is not True:
        raise StateConfigError(f"{path.name}: tax_year.as_retrieved must be true")
    pattern = data.get("deed_ref_pattern")
    if "deed_ref" in data["fields"]:
        if not pattern:
            raise StateConfigError(f"{path.name}: fields.deed_ref needs deed_ref_pattern")
        if not {"book", "page"} <= set(re.compile(pattern).groupindex):
            raise StateConfigError(f"{path.name}: deed_ref_pattern needs named groups book, page")
    number_pattern = data.get("deed_number_pattern")
    if number_pattern is not None:
        if "deed_number" not in data["fields"] or not isinstance(number_pattern, str):
            raise StateConfigError(
                f"{path.name}: deed_number_pattern is a regex for fields.deed_number"
            )
        try:
            re.compile(number_pattern)
        except re.error as exc:
            raise StateConfigError(f"{path.name}: deed_number_pattern: {exc}") from exc
    if "deed_number_from" in data and "deed_number" not in data["fields"]:
        raise StateConfigError(f"{path.name}: deed_number_from needs fields.deed_number")
    for canonical, spec in data["fields"].items():
        if isinstance(spec, dict) and "lookup" in spec:
            _check_lookup(path.name, canonical, spec)
        if isinstance(spec, dict) and "match" in spec:
            _check_match(path.name, canonical, spec)
    deed_types = _deed_types(path.name, data)
    _check_location(path.name, data)
    _check_deed_date(path.name, data["fields"].get("deed_date"))
    county = data["county"]
    if not ("constant" in county or ("field" in county and "format" in county)):
        raise StateConfigError(f"{path.name}: county needs constant, or field + format")
    if county.get("format") == "code_map" and not isinstance(county.get("code_map"), dict):
        raise StateConfigError(f"{path.name}: county.format code_map needs county.code_map")
    for key in ("summary", "checked_on", "cost_model"):
        if key not in data["terms"]:
            raise StateConfigError(f"{path.name}: terms.{key} is required")
    state_fips(data["state"])  # validates the state code
    return StateConfig(
        path=path,
        source_id=str(data["source_id"]),
        state=str(data["state"]).upper(),
        layer_url=str(data.get("layer_url") or layers[0].url).rstrip("/"),
        order_by=str(data["order_by"]),
        page_size=int(data.get("page_size", 1000)),
        min_interval_s=float(data.get("min_interval_s", 1.0)),
        county=county,
        fields=data["fields"],
        terms=data["terms"],
        value_basis=str(data["value_basis"]),
        assessment_valid_from=str(data.get("assessment_valid_from", "tax_year_jan1")),
        extra_pii=tuple(data.get("extra_pii", ())),
        use_restrictions=tuple(sorted(data.get("use_restrictions", ()))),
        layers=tuple(layers),
        paginate=bool(data.get("paginate", True)),
        base_filter=data.get("filter"),
        situs_form=data.get("situs_form"),
        mail_form=_mail_form(path.name, data.get("mail_form")),
        skip_situs=frozenset(str(s).upper() for s in data.get("skip_situs", [])),
        deed_ref_pattern=data.get("deed_ref_pattern"),
        deed_number_pattern=number_pattern,
        partition_window=int(data["partition_window"]) if "partition_window" in data else None,
        county_window=int(data["county_window"]) if "county_window" in data else None,
        parcel_id_prefix=str(data.get("parcel_id_prefix", "")),
        deed_types=deed_types,
        deed_label=str(data.get("deed_label", "last deed of record")),
        deed_date_min=_iso_date(path.name, data.get("deed_date_min")),
        deed_date_exclude=_iso_dates(path.name, data.get("deed_date_exclude")),
        deed_number_from=_iso_date(path.name, data.get("deed_number_from"), "deed_number_from"),
        location=data.get("location"),
        keep_polygon=bool(data.get("keep_polygon", False)),
        lender_listing=_lender_listing(path.name, data.get("lender_listing")),
    )


def _lender_listing(name: str, spec: Any) -> LenderListing | None:
    if spec is None:
        return None
    if not isinstance(spec, dict):
        raise StateConfigError(f"{name}: lender_listing is a mapping")
    try:
        return lender_listing(spec)
    except ValueError as exc:
        raise StateConfigError(f"{name}: lender_listing {exc}") from exc


def _mail_form(name: str, form: str | None) -> str | None:
    if form not in (None, "line_csz", "line_city_state_zip", "gap"):
        raise StateConfigError(f"{name}: mail_form must be line_csz, line_city_state_zip or gap")
    return form


def _check_location(name: str, data: Mapping[str, Any]) -> None:
    mode, fields = data.get("location"), data["fields"]
    columns = {"lat", "lon", "point"} & set(fields)
    if mode is not None and mode not in LOCATION_MODES:
        raise StateConfigError(f"{name}: location must be one of {LOCATION_MODES}")
    if mode is not None and columns:
        raise StateConfigError(f"{name}: location and fields.{sorted(columns)} are exclusive")
    if ("lat" in fields) != ("lon" in fields):
        raise StateConfigError(f"{name}: fields.lat and fields.lon go together")
    if "point" in fields and "lat" in fields:
        raise StateConfigError(f"{name}: fields.point or fields.lat/lon, not both")
    if data.get("keep_polygon") and mode != "rings":
        raise StateConfigError(f"{name}: keep_polygon needs location: rings")


def _deed_types(name: str, data: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    raw = data.get("deed_types") or {}
    if not isinstance(raw, dict):
        raise StateConfigError(f"{name}: deed_types is a mapping of code -> [DOC_TYPE, label]")
    if raw and "deed_type" not in data["fields"]:
        raise StateConfigError(f"{name}: deed_types needs fields.deed_type")
    out: dict[str, tuple[str, str]] = {}
    for code, spec in raw.items():
        if not (isinstance(spec, list) and len(spec) == 2 and spec[0] in DOC_TYPES):
            raise StateConfigError(f"{name}: deed_types[{code!r}] must be [DOC_TYPE, label]")
        out[str(code)] = (str(spec[0]), str(spec[1]))
    return out


def _iso_date(name: str, value: Any, key: str = "deed_date_min") -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise StateConfigError(f"{name}: {key} must be an ISO date") from exc


def _iso_dates(name: str, value: Any) -> frozenset[date]:
    if value is None:
        return frozenset()
    if not isinstance(value, list):
        raise StateConfigError(f"{name}: deed_date_exclude must be a list of ISO dates")
    out: set[date] = set()
    for x in value:
        try:
            out.add(x if isinstance(x, date) else date.fromisoformat(str(x)))
        except ValueError as exc:
            raise StateConfigError(f"{name}: deed_date_exclude must be ISO dates") from exc
    return frozenset(out)


_DATE_FORMS = (
    "date_of", "ymd", "mmddyy", "yymmdd", "yyyymmdd", "mmddyyyy", "mdyyyy", "yyyy_mmdd",
    "mon_d_yyyy",
)  # fmt: skip


def _check_deed_date(name: str, spec: Any) -> None:
    if spec is None or isinstance(spec, str):
        return
    if isinstance(spec, dict) and "ymd_parts" in spec:
        parts = spec["ymd_parts"]
        year_ok = isinstance(parts, list) and parts and (
            isinstance(parts[0], str)
            or (isinstance(parts[0], list) and len(parts[0]) == 2
                and all(isinstance(x, str) for x in parts[0]))
        )  # fmt: skip
        if set(spec) != {"ymd_parts"} or not (
            year_ok and len(parts) == 3 and all(isinstance(x, str) for x in parts[1:])
        ):
            raise StateConfigError(
                f"{name}: deed_date ymd_parts is [year, month, day] fields (year may be "
                "[century, year_in_century])"
            )
        return
    forms = [k for k in _DATE_FORMS if isinstance(spec, dict) and k in spec]
    if len(forms) != 1 or not isinstance(spec[forms[0]], str):
        raise StateConfigError(
            f"{name}: deed_date is a field, {{date_of}}, {{ymd}}, {{yyyymmdd}}, {{mmddyyyy}}, "
            "{mdyyyy}, {yyyy_mmdd}, {mon_d_yyyy}, {ymd_parts}, {mmddyy, century_pivot} or "
            "{yymmdd, century_pivot}"
        )
    form = forms[0]
    pivoted = form in ("mmddyy", "yymmdd")
    allowed = {form, "century_pivot"} if pivoted else {form}
    if set(spec) - allowed:
        raise StateConfigError(
            f"{name}: deed_date {form} has unknown keys {sorted(set(spec) - allowed)}"
        )
    if pivoted:
        pivot = spec.get("century_pivot")
        if not (isinstance(pivot, int) and not isinstance(pivot, bool) and 0 <= pivot <= 100):
            raise StateConfigError(f"{name}: deed_date {form} needs century_pivot (0-100)")


def _digits(value: Any, n: int) -> str | None:
    """Exactly n digits from text or a whole number (20220929 or 20220929.0); else None."""
    if isinstance(value, float) and not isinstance(value, bool) and value.is_integer():
        value = int(value)
    raw = _text(value)
    return raw if raw is not None and re.fullmatch(rf"\d{{{n}}}", raw) else None


def _ymd(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_ymd(value: Any) -> date | None:
    """20130410, number or text -> 2013-04-10. Anything but eight digits naming a real date is
    None."""
    text = _text(value) or ""
    if not re.fullmatch(r"\d{8}", text):
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError:
        return None


def parse_mmddyy(text: Any, century_pivot: int) -> date | None:
    """'122019' -> 2019-12-20 with century_pivot 40 (YY < pivot is 20YY, else 19YY). Anything
    but six digits naming a real date is None."""
    raw = _digits(text, 6)
    if raw is None:
        return None
    yy = int(raw[4:])
    return _ymd((2000 if yy < century_pivot else 1900) + yy, int(raw[:2]), int(raw[2:4]))


def parse_yymmdd(text: Any, century_pivot: int) -> date | None:
    """'220929' -> 2022-09-29 with century_pivot 40 (the mmddyy pivot rule). Anything but six
    digits naming a real date is None."""
    raw = _digits(text, 6)
    if raw is None:
        return None
    yy = int(raw[:2])
    return _ymd((2000 if yy < century_pivot else 1900) + yy, int(raw[2:4]), int(raw[4:]))


def parse_yyyymmdd(text: Any) -> date | None:
    """'20220929' (or the number 20220929) -> 2022-09-29. Anything but eight digits naming a
    real date (year 1000 or later) is None."""
    raw = _digits(text, 8)
    if raw is None or int(raw[:4]) < 1000:
        return None
    return _ymd(int(raw[:4]), int(raw[4:6]), int(raw[6:]))


def parse_mmddyyyy(text: Any) -> date | None:
    """'09292022' -> 2022-09-29. Anything but eight digits naming a real date (year 1000 or
    later) is None."""
    raw = _digits(text, 8)
    if raw is None or int(raw[4:]) < 1000:
        return None
    return _ymd(int(raw[4:]), int(raw[:2]), int(raw[2:4]))


def parse_yyyy_mmdd(text: Any) -> date | None:
    """'2021-0817' -> 2021-08-17. Anything but four digits, '-', four digits naming a real date
    (year 1000 or later) is None."""
    raw = _text(text)
    m = re.fullmatch(r"(\d{4})-(\d{4})", raw) if raw is not None else None
    return parse_yyyymmdd(m.group(1) + m.group(2)) if m else None


# '/' or '-' between the parts, the same both times (PACS exports write '04-20-1997')
_MDYYYY = re.compile(
    r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)?", re.IGNORECASE
)


def parse_mdyyyy(text: Any) -> date | None:
    """'9/29/2022', '09/29/2022' or '09-29-2022' (optionally followed by a time such as
    ' 12:00:00 AM', ignored) -> 2022-09-29. Anything else (mixed separators, a two-digit year, a
    year before 1000, a date that does not exist) is None."""
    raw = _text(text)
    m = _MDYYYY.fullmatch(raw) if raw is not None else None
    if m is None or int(m.group(4)) < 1000:
        return None
    return _ymd(int(m.group(4)), int(m.group(1)), int(m.group(3)))


_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_MON_D_YYYY = re.compile(
    r"([A-Za-z]{3})\s+(\d{1,2})\s+(\d{4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)?", re.IGNORECASE
)


def parse_mon_d_yyyy(text: Any) -> date | None:
    """'Sep 11 2026 12:00AM' or 'Nov  3 2008' -> 2026-09-11 / 2008-11-03 (SQL Server's default
    datetime text; the time is ignored). Any other month word, a year before 1000 or a date
    that does not exist is None."""
    raw = _text(text)
    m = _MON_D_YYYY.fullmatch(raw) if raw is not None else None
    if m is None or m.group(1).upper() not in _MONTHS or int(m.group(3)) < 1000:
        return None
    return _ymd(int(m.group(3)), _MONTHS.index(m.group(1).upper()) + 1, int(m.group(2)))


def _whole(value: Any) -> int | None:
    """A whole number from an int, an integral float or digit text; else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, int):
        return value
    raw = _text(value)
    return int(raw) if raw is not None and raw.isdigit() else None


def parse_ymd_parts(year: Any, month: Any, day: Any) -> date | None:
    """(2022, 4, 11) or ('2022', '04', '11') -> 2022-04-11. A missing or non-numeric part, a
    year before 1000 or a date that does not exist is None."""
    y, m, d = _whole(year), _whole(month), _whole(day)
    if y is None or m is None or d is None or y < 1000:
        return None
    return _ymd(y, m, d)


def parse_deed_date(spec: Any, a: Mapping[str, Any]) -> date | None:
    """The date a deed_date spec (a field name or one of the date forms above) reads from the
    attributes `a`; None when it reads none."""
    if isinstance(spec, str):
        m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", str(a.get(spec) or ""))
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
        except ValueError:
            return None
    if isinstance(spec, dict) and "date_of" in spec:
        ms = a.get(str(spec["date_of"]))
        if not isinstance(ms, int | float) or isinstance(ms, bool):
            return None
        return datetime.fromtimestamp(ms / 1000, tz=UTC).date()
    if isinstance(spec, dict) and "ymd" in spec:
        return parse_ymd(a.get(str(spec["ymd"])))
    if isinstance(spec, dict) and "mmddyy" in spec:
        return parse_mmddyy(a.get(str(spec["mmddyy"])), int(spec["century_pivot"]))
    if isinstance(spec, dict) and "yymmdd" in spec:
        return parse_yymmdd(a.get(str(spec["yymmdd"])), int(spec["century_pivot"]))
    if isinstance(spec, dict) and "yyyymmdd" in spec:
        return parse_yyyymmdd(a.get(str(spec["yyyymmdd"])))
    if isinstance(spec, dict) and "mmddyyyy" in spec:
        return parse_mmddyyyy(a.get(str(spec["mmddyyyy"])))
    if isinstance(spec, dict) and "mdyyyy" in spec:
        return parse_mdyyyy(a.get(str(spec["mdyyyy"])))
    if isinstance(spec, dict) and "yyyy_mmdd" in spec:
        return parse_yyyy_mmdd(a.get(str(spec["yyyy_mmdd"])))
    if isinstance(spec, dict) and "mon_d_yyyy" in spec:
        return parse_mon_d_yyyy(a.get(str(spec["mon_d_yyyy"])))
    if isinstance(spec, dict) and "ymd_parts" in spec:
        year_spec, month, day = spec["ymd_parts"]
        if isinstance(year_spec, list):
            year = century_year(a.get(str(year_spec[0])), a.get(str(year_spec[1])))
        else:
            year = a.get(str(year_spec))
        return parse_ymd_parts(year, a.get(str(month)), a.get(str(day)))
    return None


def century_year(century: Any, year_in_century: Any) -> int | None:
    """(20, 16) -> 2016; (19, 89) -> 1989. A missing or non-numeric part, or a year in the
    century outside 0-99, is None (the four-digit check is parse_ymd_parts')."""
    c, y = _whole(century), _whole(year_in_century)
    if c is None or y is None or not 0 <= y <= 99:
        return None
    return c * 100 + y


def with_date_column(spec: Any, column: str) -> Any:
    """The same date form as `spec`, read from `column` instead."""
    if isinstance(spec, dict):
        form = next(k for k in _DATE_FORMS if k in spec)
        return {**spec, form: column}
    return column


def _text(value: Any) -> str | None:
    if value is None:
        return None
    s = " ".join(str(value).split())
    return None if s.upper() in _NULLS else s


_WHOLE = re.compile(r"^(-?\d+)\.0+$")


def _code(value: Any) -> str | None:
    """A code as text, case-folded, so 4185, '4185' and 4185.0 (a numeric column) match."""
    text = _text(value)
    if text is None:
        return None
    m = _WHOLE.match(text)
    return (m.group(1) if m else text).upper()


def _check_lookup(name: str, canonical: str, spec: Mapping[str, Any]) -> None:
    fields, codes = spec.get("lookup"), spec.get("codes")
    if not (isinstance(fields, list) and fields and all(isinstance(f, str) for f in fields)):
        raise StateConfigError(f"{name}: fields.{canonical}.lookup must list source fields")
    if not (isinstance(codes, dict) and codes and all(isinstance(v, str) for v in codes.values())):
        raise StateConfigError(f"{name}: fields.{canonical}.codes must map codes to text values")
    keys = [_code(k) for k in codes]
    if None in keys or len(set(keys)) != len(keys):
        raise StateConfigError(f"{name}: fields.{canonical}.codes has a blank or repeated code")


def _match_columns(spec: Any) -> list[Any]:
    """A match form's columns: one name, or a list tried in order."""
    return spec if isinstance(spec, list) else [spec]


def _check_match(name: str, canonical: str, spec: Mapping[str, Any]) -> None:
    pattern = spec.get("pattern")
    cols = _match_columns(spec["match"])
    if not (cols and all(isinstance(c, str) and c for c in cols) and isinstance(pattern, str)):
        raise StateConfigError(f"{name}: fields.{canonical}.match needs a field and a pattern")
    try:
        groups = re.compile(pattern).groups
    except re.error as exc:
        raise StateConfigError(f"{name}: fields.{canonical}.pattern: {exc}") from exc
    if groups != 1:
        raise StateConfigError(f"{name}: fields.{canonical}.pattern needs exactly one group")


def _money(value: Any) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        amount = float(str(value).replace(",", "").replace("$", ""))
    except ValueError:
        return None
    return None if amount < 0 else f"{amount:.2f}"


# NYC borough digit -> NYS SWIS prefix (as ACRIS and every NYC lien source key lots).
NYC_SWIS = {"1": "620100", "2": "600100", "3": "610100", "4": "630100", "5": "640100"}


def nyc_parcel_id(bbl: Any) -> str | None:
    """A 10-digit NYC BBL (borough, 5-digit block, 4-digit lot) as the local parcel id the NYC
    sources share: the borough's SWIS prefix + the BBL, e.g. '2044810081' -> '6001002044810081'.
    None for anything that is not a valid BBL."""
    raw = re.sub(r"\D", "", str(bbl or ""))
    if len(raw) != 10 or raw[0] not in NYC_SWIS or int(raw[1:6]) == 0 or int(raw[6:]) == 0:
        return None
    return NYC_SWIS[raw[0]] + raw


def norm_parcel_id(raw: str) -> str:
    """Uppercase, whitespace removed; punctuation kept (it is meaningful in many states)."""
    return re.sub(r"\s+", "", raw.upper())


def _valid_from(tax_year: int, rule: str) -> date:
    if rule == "tax_year_jan1":
        return date(tax_year, 1, 1)
    if rule == "prior_july1":
        return date(tax_year - 1, 7, 1)
    raise StateConfigError(f"unknown assessment_valid_from {rule!r}")


class StateParcelAdapter(ArcGISCountyAdapter):
    config: ClassVar[StateConfig]
    adapter_version: ClassVar[str] = "1"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.params = {"page_size": self.config.page_size}
        self.client = client or PoliteClient(min_interval_s=self.config.min_interval_s)

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "parcel_statewide",
            "jurisdiction": self.config.state_fips,
            "access_method": "arcgis",
            "base_url": self.config.layer_url,
            "terms_url": t.get("url"),
            "terms_summary": (
                (
                    f"RESTRICTED[{','.join(self.config.use_restrictions)}] "
                    if self.config.use_restrictions
                    else ""
                )
                + f"{t['summary']} | values: {self.config.value_basis}"
            ),
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t.get("robots_checked_on", t["checked_on"]),
            "cost_model": t["cost_model"],
        }

    # -- partitioning -------------------------------------------------------------------
    def county_of(self, attrs: Mapping[str, Any], layer: int = 0) -> County:
        return county_from_spec(self.config.state, self.config.county_spec(layer), attrs)

    def where(self, request: FetchRequest) -> str:
        """Partition clause, ANDed with the config's fixed filter when there is one."""
        clause = self._partition_where(request)
        if self.config.base_filter:
            return f"({self.config.base_filter}) AND ({clause})"
        return clause

    def _partition_where(self, request: FetchRequest) -> str:
        """params: county_fips (3 digits) and/or oid_min + oid_max | sample=1 (fixtures)."""
        p = request.params
        clauses = []
        if "county_fips" in p:
            clauses.append(self._county_clause(p["county_fips"], int(p.get("layer", "0"))))
        if "oid_min" in p and "oid_max" in p:
            lo, hi = int(p["oid_min"]), int(p["oid_max"])
            clauses.append(f"{self.config.order_by}>={lo} AND {self.config.order_by}<{hi}")
        if len(clauses) == 2 and clauses[0] == "1=1":
            clauses = clauses[1:]
        if clauses:
            return " AND ".join(f"({c})" for c in clauses) if len(clauses) > 1 else clauses[0]
        if p.get("sample"):
            return "1=1"
        raise StateConfigError("need county_fips, oid_min/oid_max, or sample")

    def _county_clause(self, county_fips: str, layer: int) -> str:
        spec = self.config.county_spec(layer)
        county = county_by_fips(self.config.state, county_fips)
        if "constant" in spec:
            return "1=1"
        fld, fmt = str(spec["field"]), spec["format"]
        if fmt == "fips3":
            return f"{fld}='{county.county_fips}'"
        if fmt == "fips5":
            return f"{fld}='{county.fips5}'"
        if fmt == "int":
            return f"{fld}={int(county.county_fips)}"
        if fmt == "name":
            raise StateConfigError("name-partitioned layers are fetched by oid range")
        codes = [k for k, v in spec["code_map"].items() if str(v) == county.county_fips]
        q = "" if spec.get("numeric") else "'"  # integer code fields reject quoted literals
        return " OR ".join(f"{fld}={q}{c}{q}" for c in codes) or "1=0"

    def split_partition(self, params: Mapping[str, str]) -> list[dict[str, str]]:
        """A county partition cut into windows of county_window records each, from the
        county's actual object-id list (one returnIdsOnly query), so no window is empty even
        when ids are scattered. Anything else, or a config without county_window, comes back
        unchanged."""
        size = self.config.county_window
        if not size or "county_fips" not in params or "oid_min" in params:
            return [dict(params)]
        layer = int(params.get("layer", "0"))
        where = self._county_clause(params["county_fips"], layer)
        if self.config.base_filter:
            where = f"({self.config.base_filter}) AND ({where})"
        q = {"where": where, "returnIdsOnly": "true", "f": "json"}
        body = get_json(self.client, self.config.layer(layer).url + "/query", q)
        if "error" in body:
            raise StateConfigError(f"id list for county {params['county_fips']}: {body['error']}")
        ids = sorted(int(i) for i in body.get("objectIds") or [])
        out: list[dict[str, str]] = []
        for i in range(0, len(ids), size):
            chunk = ids[i : i + size]
            out.append({**params, "oid_min": str(chunk[0]), "oid_max": str(chunk[-1] + 1)})
        return out

    def partitions(self, window: int = 50_000) -> Iterator[dict[str, str]]:
        """Fetch plan for the whole state, per layer: one request per county when the layer
        has a county code to filter on, otherwise object-id windows (one stats query each).
        Without server paging, windows are capped at page_size."""
        if self.config.partition_window:
            window = self.config.partition_window
        if not self.config.paginate:
            window = min(window, self.config.page_size)
        for i in range(self.config.layer_count):
            spec = self.config.county_spec(i)
            base = {"layer": str(i)} if self.config.layers else {}
            by_county = spec.get("format") in ("fips3", "fips5", "int", "code_map")
            if by_county and self.config.paginate and not self.config.partition_window:
                for c in counties_in(self.config.state):
                    yield from self.split_partition({**base, "county_fips": c.county_fips})
                continue
            oid = self.config.order_by
            stats = json.dumps([
                {"statisticType": "min", "onStatisticField": oid, "outStatisticFieldName": "lo"},
                {"statisticType": "max", "onStatisticField": oid, "outStatisticFieldName": "hi"},
            ])  # fmt: skip
            url = self.config.layer(i).url
            params = {
                "where": self.config.base_filter or "1=1",
                "outStatistics": stats,
                "f": "json",
            }
            body = get_json(self.client, url + "/query", params)
            id_range = _stat_range(body)
            if id_range is None:
                # Some servers (e.g. MARIS for Mississippi) refuse statistics queries but answer
                # returnIdsOnly; others answer them with null min/max (Montgomery MD, seen
                # 2026-11-25). Cut windows from the id list instead; fail only if both refuse.
                ids = self._id_list(url)
                if ids is None:
                    raise StateConfigError(
                        f"id range for {url}: {body.get('error', body)}; id list refused too"
                    )
                yield from ({**base, **w} for w in _id_windows(ids, window))
                continue
            lo, hi = id_range
            count = self._count(url)
            if count and (hi - lo + 1) > 4 * count:
                # Sparse ids: fixed-width windows would be mostly empty. Cut windows from the
                # actual id list instead (one returnIdsOnly request), if the server lists them.
                ids = self._id_list(url)
                if ids is not None:
                    yield from ({**base, **w} for w in _id_windows(ids, window))
                    continue
            for start in range(lo, hi + 1, window):
                yield {**base, "oid_min": str(start), "oid_max": str(start + window)}

    def _count(self, url: str) -> int:
        params = {"where": self.config.base_filter or "1=1", "returnCountOnly": "true", "f": "json"}
        resp = self.client.get(url + "/query", params)
        return int(json.loads(resp.content).get("count") or 0)

    def _id_list(self, url: str) -> list[int] | None:
        """Every object id in the layer (one returnIdsOnly request), or None if refused or if the
        ids are another field's than order_by."""
        params = {"where": self.config.base_filter or "1=1", "returnIdsOnly": "true", "f": "json"}
        body = get_json(self.client, url + "/query", params)
        if "error" in body or not self._is_order_by(body.get("objectIdFieldName")):
            return None
        return sorted(int(i) for i in body.get("objectIds") or [])

    def _is_order_by(self, field: Any) -> bool:
        """Whether the server's id field is the one the windows filter on. A list of another
        field's ids cuts windows that miss rows (Sangamon IL: 8,740 parcels)."""
        return not field or str(field).lower() == self.config.order_by.lower()

    def fetch(self, request: FetchRequest) -> Fetched:
        """Like the base fetch, but on the requested layer and honoring `paginate`."""
        index = int(request.params.get("layer", "0"))
        url = self.config.layer(index).url
        limit = request.params.get("limit")
        page = int(limit) if limit is not None else self.config.page_size
        mode = self.config.location
        q = ArcGISQuery(url, self.where(request), self.fields, self.order_by, page,
                        return_geometry=mode in ("rings", "point"),
                        return_centroid=mode == "server_centroid",
                        geometry_precision=7 if mode else None,
                        paginate=self.config.paginate)  # fmt: skip
        features, responses = fetch_all(
            self.client, q, max_pages=1 if limit else 10_000, sample=limit is not None
        )
        doc: dict[str, Any] = {"layer": url, "where": q.where,
                               "attributes": [f["attributes"] for f in features]}  # fmt: skip
        if mode:
            doc["shapes"] = [shape_of(f, mode) for f in features]
        body = canonical_json(doc)
        return Fetched(self.source_id, f"{url}/query?where={q.where}",
                       responses[-1].retrieved_at, 200, body, "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the first layer answers a tiny query with every mapped field present."""
        oid = self.config.order_by
        where = "1=1" if self.config.paginate else f"{oid} IN (0, 1, 2)"
        q = ArcGISQuery(self.config.layer(0).url, where, self.fields, self.order_by, 1,
                        paginate=self.config.paginate)  # fmt: skip
        try:
            resp = self.client.get(q.layer_url + "/query", q.params(0))
            feats = json.loads(resp.content).get("features") or []
        except (ValueError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        shape = tuple(sorted(feats[0]["attributes"])) if feats else ()
        ok = resp.status == 200 and shape == tuple(sorted(self.fields))
        detail = "ok" if ok else f"status={resp.status} fields={list(shape)}"
        return HealthReport(self.source_id, ok, self.client.now(), detail, shape)

    def layer_of(self, fetched: Fetched) -> int:
        matches = [i for i in range(self.config.layer_count)
                   if fetched.request.startswith(self.config.layer(i).url + "/")]  # fmt: skip
        return matches[0] if matches else 0

    # -- normalization ------------------------------------------------------------------
    @property
    def _as_retrieved(self) -> bool:
        spec = self.config.fields.get("tax_year")
        return isinstance(spec, dict) and spec.get("as_retrieved") is True

    def _get(self, attrs: Mapping[str, Any], canonical: str) -> Any:
        spec = self.config.fields.get(canonical)
        if isinstance(spec, dict) and "const" in spec:
            return spec["const"]
        if isinstance(spec, dict) and "year_of" in spec:
            # Year of an ArcGIS date field (epoch milliseconds, UTC) or of 'MM/DD/YYYY' text.
            ms = attrs.get(str(spec["year_of"]))
            if isinstance(ms, str):
                m = re.fullmatch(r"\d{1,2}/\d{1,2}/(\d{4})", ms.strip())
                return int(m.group(1)) if m else None
            if ms is None:
                return None
            return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).year
        if isinstance(spec, dict) and "first_of" in spec:
            # Fallback columns: the first non-empty one (e.g. a district id that a compiled
            # layer leaves blank in some counties and carries in another column).
            beside = spec.get("beside") or spec["first_of"]
            return next((v for f, b in zip(spec["first_of"], beside, strict=True)
                         if _text(v := attrs.get(str(f))) and _text(attrs.get(str(b)))),
                        None)  # fmt: skip
        if isinstance(spec, dict) and "match" in spec:
            # One source's id in another's form (Johnson CAD account 'R000012345' is StratMap
            # PROP_ID '12345'): the pattern's group when the whole value matches, else None.
            # A list of columns: the first whose whole value matches (Liberty CAD writes the
            # instrument number in the deed number column or, on most rows, the volume column).
            for col in _match_columns(spec["match"]):
                raw = _text(attrs.get(str(col)))
                m = re.fullmatch(str(spec["pattern"]), raw) if raw is not None else None
                if m:
                    return m.group(1)
            return None
        if isinstance(spec, dict) and "nyc_bbl10" in spec:
            return nyc_parcel_id(attrs.get(str(spec["nyc_bbl10"])))
        if isinstance(spec, dict) and "present" in spec:
            # An exemption code column (e.g. Pierce's senior exemption 'SA'): any code means
            # yes; a blank means only that no code is on file, so it stays unknown.
            return "Y" if _text(attrs.get(str(spec["present"]))) else None
        if isinstance(spec, dict) and "positive" in spec:
            # An exemption amount that only some owner-occupants qualify for (Ohio's homestead
            # exemption: 65 or older, disabled, surviving spouse): above 0 is a yes, while 0
            # says nothing about whether the owner lives there.
            amount = _money(attrs.get(str(spec["positive"])))
            return "Y" if amount is not None and float(amount) > 0 else None
        if isinstance(spec, dict) and "undouble" in spec:
            # A street line whose house number the layer prints twice ('100 100 N TEST ST').
            line = _text(attrs.get(str(spec["undouble"]))) or ""
            return re.sub(r"^\s*(\d+\S*) \1 ", r"\1 ", line)
        if isinstance(spec, dict) and "part_of" in spec:
            found_part = re.search(spec["pattern"], _text(attrs.get(str(spec["part_of"]))) or "")
            return _text(found_part.group(1)) if found_part else None
        if isinstance(spec, dict) and "lookup" in spec:
            # The publisher's code table (NY's STAR exemption codes in ten exemption columns,
            # Maryland's owner-occupancy code): only listed codes say anything.
            table = {_code(k): v for k, v in spec["codes"].items()}
            found = {table[c] for f in spec["lookup"]
                     if (c := _code(attrs.get(str(f)))) is not None and c in table}  # fmt: skip
            return found.pop() if len(found) == 1 else None
        if isinstance(spec, dict) and "undashed" in spec:
            # The same parcel number without its punctuation, where the state layer or the
            # county's lists write it plain ('05-00184.000' -> '0500184000').
            return (
                re.sub(r"[^0-9A-Za-z]", "", _text(attrs.get(str(spec["undashed"]))) or "") or None
            )
        if isinstance(spec, dict) and "dashed" in spec:
            # A number printed without its dashes, where the county's lists write them
            # ('11203020002' -> '11203-020-002').
            rest = _text(attrs.get(str(spec["dashed"])))
            if rest is None or len(rest) <= sum(spec["groups"]):
                return rest
            groups: list[str] = []
            for size in spec["groups"]:
                groups.append(rest[:size])
                rest = rest[size:]
            return "-".join([*groups, rest])
        if isinstance(spec, dict) and "zip_number" in spec:
            digits = _WHOLE.sub(r"\1", _text(attrs.get(str(spec["zip_number"]))) or "")
            if not digits.isdigit() or len(digits) == 5:
                return digits
            state = (_text(self._get(attrs, "mail_state")) or "").upper()
            # Over five digits it is a ZIP+4 without its dash (185031234, or 70301234 for 07030).
            padded = digits.zfill(5 if len(digits) < 5 else 9)[:5]
            if state == "CT" and padded == "06390":
                return None  # Fishers Island, New York
            known = padded[0] != "0" or padded.startswith(_ZERO_ZIPS.get(state, ()))
            return padded if known else None
        if isinstance(spec, dict) and "join" in spec:
            # Name parts in separate fields (e.g. [LASTNAME, FIRSTNAME]): the non-empty ones,
            # space-joined; None when all are empty.
            words = [t for f in spec["join"] if (t := _text(attrs.get(str(f))))]
            joined = " ".join(words)
            if spec.get("cut"):
                joined = re.sub(str(spec["cut"]), "", joined).strip()
            return joined or None
        if isinstance(spec, dict) and "lines" in spec:
            return "\n".join(t for f in spec["lines"] if (t := _text(attrs.get(str(f))))) or None
        if isinstance(spec, dict) and "padded" in spec:
            parts = [_text(attrs.get(str(f))) for f in spec["padded"]]
            sized = zip(parts, spec["widths"], strict=True)
            return None if None in parts else "-".join(str(t).zfill(w) for t, w in sized)
        if isinstance(spec, str):
            return attrs.get(spec)
        if isinstance(spec, list):
            # Composite key, e.g. [TOWN_ID, PROP_ID]: all parts required, joined with '-'.
            parts = [_text(attrs.get(str(f))) for f in spec]
            return None if any(p is None for p in parts) else "-".join(str(p) for p in parts)
        return None

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        layer = self.layer_of(fetched)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        groups: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any] | None]]] = {}
        for attrs, shape in self.features(fetched):
            pid = _text(self._get(attrs, "parcel_id"))
            if pid is not None:
                key = norm_parcel_id(cfg.parcel_id_prefix + pid)
                groups.setdefault(key, []).append((attrs, shape))
        for local_id in sorted(groups):
            # Multipart/duplicate rows: the lowest order_by value wins, deterministically.
            a, shape = min(
                groups[local_id],
                key=lambda x: (
                    x[0].get(cfg.order_by) is None,
                    str(x[0].get(cfg.order_by)).zfill(20),
                ),
            )
            try:
                county = self.county_of(a, layer)
            except KeyError:
                continue  # no county, no stable key: skip rather than guess
            uid = f"{county.fips5}-{local_id}"
            ctx = RecordContext(fetched, county.fips5, local_id, "parcel", dict(a))
            yield ctx.source_record()
            situs = self._situs(a)
            if situs is not None:
                yield NormalizedRow("address", situs)
            situs_id = None if situs is None else situs["address_id"]
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=local_id, situs_address_id=situs_id,
                           land_use_code=_text(self._get(a, "land_use_code")),
                           land_use_desc=_text(self._get(a, "land_use_desc")),
                           zoning=_text(self._get(a, "zoning")),
                           legal_desc_raw=_text(self._get(a, "legal_desc")),
                           **self._building(a, observed))  # fmt: skip
            loc = self._location(a, shape, [s for _, s in groups[local_id]])
            if loc is not None:
                yield ctx.fact("parcel_geometry", parcel_uid=uid, valid_from=observed,
                               valid_to=None, **loc)  # fmt: skip
            addr = self._address(a)
            if addr is not None:
                yield NormalizedRow("address", addr)
            owners = [n for n in (_text(self._get(a, "owner1")), _text(self._get(a, "owner2")))
                      if n]  # fmt: skip
            owner_type = _text(self._get(a, "owner_type"))
            for seq, name in enumerate(owners, start=1):
                nc = classify(name)
                party_id = stable_id(self.source_id, local_id, "owner", str(seq), clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name,
                               party_kind=nc.party_kind, org_form=nc.org_form,
                               org_name_norm=nc.org_name_norm,
                               address_id=None if addr is None else addr["address_id"])  # fmt: skip
                book, page = self._deed(a)
                yield ctx.fact("owner_snapshot", parcel_uid=uid, owner_seq=seq,
                               party_id=party_id, deed_book=book, deed_page=page,
                               owner_type=owner_type, observed_on=observed)  # fmt: skip
            yield from self._last_deed(ctx, a, uid, local_id, observed)
            yield from self._lender(ctx, a, uid, observed)
            as_retrieved = self._as_retrieved
            year_raw = str(observed.year) if as_retrieved else _text(self._get(a, "tax_year"))
            values = {
                "appraised_land": _money(self._get(a, "land_value")),
                "appraised_bldg": _money(self._get(a, "bldg_value")),
                "appraised_total": _money(self._get(a, "total_value")),
                "assessed_value": _money(self._get(a, "assessed_value")),
            }
            homestead = parse_homestead(self._get(a, "homestead"))
            # a roll that publishes no value at all still says who lives there
            flag_only = homestead is not None and not set(VALUE_FIELDS) & set(cfg.fields)
            has_year = bool(year_raw) and str(year_raw).split(".")[0].isdigit()
            if has_year and (any(values.values()) or flag_only):
                year = int(str(year_raw).split(".")[0])
                if 1800 <= year <= 2200:
                    start = (
                        observed if as_retrieved else _valid_from(year, cfg.assessment_valid_from)
                    )
                    yield ctx.fact("parcel_assessment", parcel_uid=uid, tax_year=year,
                                   valid_from=start,
                                   homestead=homestead, **values)  # fmt: skip

    def _lender(
        self, ctx: RecordContext, a: Mapping[str, Any], uid: str, observed: date
    ) -> Iterator[NormalizedRow]:
        """The bank, mortgage company or tax service the roll names, when the config maps one."""
        spec = self.config.lender_listing
        read = spec.read(a.get(spec.field)) if spec is not None else None
        if spec is None or read is None:
            return
        listed_as, kind = read
        year = (_text(self._get(a, "tax_year")) or "").split(".")[0]
        yield ctx.fact("parcel_lender_listing", parcel_uid=uid, listed_as=listed_as,
                       listing_kind=kind, source_field=spec.field,
                       tax_year=int(year) if year.isdigit() and 1800 <= int(year) <= 2200 else None,
                       observed_on=observed)  # fmt: skip

    @classmethod
    def fixture_placeholders(cls) -> tuple[str, ...]:
        """Values of a pseudonymized column that name nobody (a tax service, 'NO LENDER')."""
        spec = cls.config.lender_listing
        return spec.public_values if spec is not None else ()

    def _building(self, a: Mapping[str, Any], observed: date) -> dict[str, Any]:
        """Building and land facts (equity.adapters.building) from the mapped fields. A year
        built is checked against the roll's tax year, or the retrieval year without one."""
        year_raw = _text(self._get(a, "tax_year"))
        year = (
            int(year_raw.split(".")[0]) if year_raw and year_raw.split(".")[0].isdigit() else None
        )
        return parcel_facts(
            roll_year=year or observed.year,
            **{f"{c}_raw": self._get(a, c) for c in BUILDING_COLUMNS},
        )

    def features(
        self, fetched: Fetched
    ) -> list[tuple[Mapping[str, Any], Mapping[str, Any] | None]]:
        """(attributes, shape) per fetched row; shapes only when the config asks for them and
        the fetched body carries them (an older body without `shapes` gives no locations)."""
        attrs = self.attributes(fetched)
        shapes: list[Any] = []
        if self.config.location:
            shapes = json.loads(fetched.content).get("shapes") or []
            if shapes and len(shapes) != len(attrs):
                raise ValueError("fetched shapes and attributes differ in length")
        return [(a, shapes[i] if shapes else None) for i, a in enumerate(attrs)]

    def _location(
        self,
        a: Mapping[str, Any],
        shape: Mapping[str, Any] | None,
        group: list[Mapping[str, Any] | None],
    ) -> dict[str, Any] | None:
        """parcel_geometry columns for one parcel (adapters/parcel_location.py), or None."""
        cfg = self.config
        fields = cfg.fields
        if "lat" in fields:
            return location("source_point", point_of(self._get(a, "lon"), self._get(a, "lat")))
        if "point" in fields:
            return location("source_point", parse_point(self._get(a, "point")))
        if cfg.location == "server_centroid" and shape and "centroid" in shape:
            return location("server_centroid", point_of(*shape["centroid"][:2]))
        if cfg.location == "point" and shape and "point" in shape:
            return location("source_point", point_of(*shape["point"][:2]))
        if cfg.location == "rings":
            rings = [r for s in group if s and "rings" in s for r in s["rings"]]
            if rings:
                kept = rings if cfg.keep_polygon else None
                return location("ring_centroid", ring_centroid(rings), kept)
        return None

    def _deed(self, a: Mapping[str, Any]) -> tuple[str | None, str | None]:
        book, page = _text(self._get(a, "deed_book")), _text(self._get(a, "deed_page"))
        ref = _text(self._get(a, "deed_ref"))
        if ref and self.config.deed_ref_pattern and not (book or page):
            m = re.search(self.config.deed_ref_pattern, ref)
            if m:  # no match: leave both empty rather than guess
                book, page = m.group("book"), m.group("page")
        return book, page

    def _deed_date(self, a: Mapping[str, Any]) -> date | None:
        return parse_deed_date(self.config.fields.get("deed_date"), a)

    def _last_deed(
        self, ctx: RecordContext, a: Mapping[str, Any], uid: str, local_id: str, observed: date
    ) -> Iterator[NormalizedRow]:
        """The parcel's last recorded document as an instrument (no parties, no price) linked
        to the parcel, for configs that map deed_date; owner or no owner."""
        cfg = self.config
        if "deed_date" not in cfg.fields:
            return
        recorded = self._deed_date(a)
        if recorded is None or recorded > observed:
            return  # no date, or one the source cannot have recorded yet: not guessed
        if cfg.deed_date_min is not None and recorded < cfg.deed_date_min:
            return  # the source's placeholder date
        if recorded in cfg.deed_date_exclude:
            return  # the source's stand-in for a year-only or unknown date
        number_raw, (book_raw, page_raw) = _text(self._get(a, "deed_number")), self._deed(a)
        if cfg.deed_number_from is not None:  # one form per era: books before, numbers after
            if recorded < cfg.deed_number_from:
                number_raw = None
            else:
                book_raw = page_raw = None
        raw = (number_raw, book_raw, page_raw)
        number, book, page = (None if x is None or not x.strip("0") else x for x in raw)
        if not (number or (book and page)):
            return
        pattern = cfg.deed_number_pattern
        if pattern is not None and (number is None or not re.fullmatch(pattern, number)):
            return  # not a document type the config counts as a deed
        doc_type, raw_type = "DEED", cfg.deed_label
        if "deed_type" in cfg.fields:
            code = _text(self._get(a, "deed_type"))
            if code is None or code not in cfg.deed_types:
                return  # unrecorded or undocumented document type
            doc_type, label = cfg.deed_types[code]
            raw_type = f"{label} (type {code})"
        ref = number or f"{book}/{page}"
        iuid = stable_id(self.source_id, "deed", local_id, ref, recorded.isoformat())
        has_book = bool(book and page)
        yield ctx.fact(
            "instrument", instrument_uid=iuid, instrument_number=number,
            book_type=None,
            book=book if has_book else None, page=page if has_book else None,
            doc_type_raw=raw_type, doc_type=doc_type, recorded_on=recorded, recorded_seq=None,
            executed_on=None, consideration=None, principal_amount=None,
            max_secured_amount=None, maturity_date=None, amount_source=None, legal_desc_raw=None,
        )  # fmt: skip
        yield ctx.fact("instrument_parcel", instrument_uid=iuid, parcel_uid=uid,
                       method="assessor_deed_ref",
                       evidence={"parcel": local_id, "deed": ref})  # fmt: skip

    def _situs(self, a: Mapping[str, Any]) -> dict[str, Any] | None:
        """The property's own address. A one-string situs is split only when it carries the
        'LINE, CITY, ST ZIP' layout; otherwise it is kept whole as the street line."""
        spec = self.config.fields.get("situs_line1")
        if isinstance(spec, list):  # house number, prefix, street, suffix: joined, gaps skipped
            # A numeric column gives 2106.0: the house number is '2106', never '21060'.
            line = _text(" ".join(_WHOLE.sub(r"\1", p)
                                  for p in (_text(a.get(str(f))) for f in spec) if p))  # fmt: skip
        else:
            line = _text(self._get(a, "situs_line1"))
        if line and line.upper() in self.config.skip_situs:
            line = None
        city, st = _text(self._get(a, "situs_city")), _text(self._get(a, "situs_state"))
        m = _ZIP.match(str(self._get(a, "situs_zip") or ""))
        zip5 = m.group(1) if m else None
        full = _text(self._get(a, "situs_full"))
        if full and not (line or city or zip5):
            line, city, st, zip5 = parse_full_address(full)
            if city is None and self.config.situs_form == "line_city_zip":
                line, city, zip5 = parse_line_city_zip(full)
            elif city is None and self.config.situs_form == "line_city_state_zip":
                line, city, st, zip5 = parse_line_city_state_zip(full, self.config.state)
        if not (line or city or zip5):
            return None
        return normalized_address(line, city, st or self.config.state, zip5)

    def _address(self, a: Mapping[str, Any]) -> dict[str, Any] | None:
        lines = [x for x in (_text(self._get(a, "mail_line1")), _text(self._get(a, "mail_line2")))
                 if x]  # fmt: skip
        city, st = _text(self._get(a, "mail_city")), _text(self._get(a, "mail_state"))
        m = _ZIP.match(str(self._get(a, "mail_zip") or ""))
        zip5 = m.group(1) if m else None
        csz = _text(self._get(a, "mail_city_state_zip"))
        if csz and not (city or zip5):
            city, st, zip5 = parse_city_state_zip(csz)
        raw = self._get(a, "mail_full")
        full = _text(raw)
        if full and not (lines or city or zip5):
            line, city, st, zip5 = parse_address_lines(str(raw)) or parse_full_address(full)
            if city is None and self.config.mail_form == "line_city_state_zip":
                line, city, st, zip5 = parse_line_city_state_zip(full)
            elif city is None and self.config.mail_form == "gap":
                line, city, st, zip5 = parse_gap_address(str(raw))
            if zip5 is None and self.config.mail_form == "line_csz" and "," in full:
                street, tail = full.rsplit(",", 1)
                city, st, zip5 = parse_city_state_zip(tail)
                line = " ".join((street if zip5 else full).split())
                if zip5 is None:
                    city = st = None
            lines = [line]
        if not (lines or city or zip5):
            return None
        return normalized_address(" ".join(lines), city, st, zip5)


def adapter_for(cfg: StateConfig) -> type[StateParcelAdapter]:
    name = "Parcels_" + cfg.source_id.replace(".", "_")
    return type(
        name,
        (StateParcelAdapter,),
        {
            "config": cfg,
            "source_id": cfg.source_id,
            "layer_url": cfg.layer_url,
            "fields": cfg.source_fields,
            "order_by": (cfg.order_by,),
            "pii_fields": cfg.pii_fields,
            "health_where": "1=1",
            "__module__": __name__,
        },
    )


def county_from_spec(state: str, spec: Mapping[str, Any], attrs: Mapping[str, Any]) -> County:
    """The county a row of a parcel layer is in, read the way the layer's config `county`
    spec says (constant, fips3 / fips5 / int, name or code_map). KeyError when the field is
    empty or its code is not mapped."""
    if "constant" in spec:
        return county_by_fips(state, str(spec["constant"]))
    text = _text(attrs.get(str(spec["field"])))
    if text is None:
        raise KeyError("county field is empty")
    fmt = spec["format"]
    if fmt in ("fips3", "fips5", "int"):
        return county_by_fips(state, text.split(".")[0])
    if fmt == "name":
        return county_by_name(state, text)
    if fmt == "code_map":
        code_map = {str(k): str(v) for k, v in spec["code_map"].items()}
        if text not in code_map:
            raise KeyError(f"county code {text!r} not in code_map")
        return county_by_fips(state, code_map[text])
    raise StateConfigError(f"unknown county format {fmt!r}")


@cache
def parcel_config(source_id: str) -> StateConfig:
    """The parcel layer config (config/states or config/counties) whose source_id this is."""
    for path in config_paths():
        cfg = load_config(path)
        if cfg.source_id == source_id:
            return cfg
    raise StateConfigError(f"no parcel layer config has source_id {source_id!r}")


def config_paths(*dirs: Path) -> list[Path]:
    return [p for d in (dirs or (STATES_DIR, COUNTIES_DIR)) for p in sorted(d.glob("*.yaml"))]


def all_state_adapters(*dirs: Path) -> list[type[StateParcelAdapter]]:
    return [adapter_for(load_config(p)) for p in config_paths(*dirs)]


def _stat_range(body: Mapping[str, Any]) -> tuple[int, int] | None:
    """(min, max) object id from an outStatistics answer, or None if refused or null."""
    features = body.get("features")
    if not features:
        return None
    # Some servers upper-case the statistic names.
    attrs = {str(k).lower(): v for k, v in features[0].get("attributes", {}).items()}
    if attrs.get("lo") is None or attrs.get("hi") is None:
        return None
    return int(attrs["lo"]), int(attrs["hi"])


def _id_windows(ids: list[int], window: int) -> Iterator[dict[str, str]]:
    """Half-open oid windows holding at most `window` actual ids each."""
    for i in range(0, len(ids), window):
        chunk = ids[i : i + window]
        yield {"oid_min": str(chunk[0]), "oid_max": str(chunk[-1] + 1)}
