"""Config-driven parcel-owner adapters for plain CSV files, whole or as one member of a zip.

Some assessors and appraisal districts publish their roll only as a CSV download (no ArcGIS
layer, no open-data API). One YAML file per source in config/bulk/<source_id>.yaml, in the
statewide-parcel vocabulary (config/states/README.md, read by state_parcels.load_config:
`fields`, `county`, `terms`, `value_basis`...) plus a `csv` block, which is what marks a bulk
config as one of these:

  csv:
    member: 2025.csv         # a zip archive: the member to read, matched by file name
                             # (omit for a plain CSV). "Owner.zip!owners.txt": a file in a
                             # zip that is itself a member of the downloaded zip (the inner
                             # zip is read whole, in memory up to 200 MB, then a temp file)
                             # A member named *.xlsx is read as its first worksheet.
    xml_row: Parcel          # the member is XML: the elements that are its rows, each read
                             # from its attributes (liens.xml_table), here as columns
    latest_only: Tax_Year    # keep only the rows with this column's largest value (a file that
                             # also carries earlier years' rolls)
    encoding: utf-8-sig      # default utf-8-sig (a byte-order mark is dropped)
    delimiter: "\\t"          # exactly one character, default ',' ("\\t": tab-delimited)
    quoting: none            # quotes are plain text, never field delimiters (default: CSV
                             # quoting; 'none' for files with stray quotes, e.g. '"REVOCABLE')
    split: {columns: [DeededOwner, OwnName], at: " J/S ", into: [Owner_1, Owner_2]}
                             # co-owners printed in one cell: the first filled column's text,
                             # cut at each `at`, into new columns (text left over after the
                             # last one stays in it; an `at` the text ends with is dropped)
    street: {from: Owner Address, into: Owner Street}
                             # an address printed on several lines of one cell, usually a
                             # care-of name above or a unit below: the first line that starts
                             # with a house number or a P.O. box, plus any unit line after it,
                             # goes into a new column (a cell with no such line stays whole)
    drop_ending: {Listed Name: [TOD]}   # words after the name that are not part of it (an
                             # Ohio transfer-on-death designation), cut off its end
    fixed_width:             # instead of delimiter and quoting: a fixed-width file, one record
      prop_id: [1, 12]       #   per line, no header; each column is [start, length] (1-based,
      deed_dt: [2034, 25]    #   counted in characters of the decoded line: use a one-byte
                             #   encoding for a byte layout), its text stripped of spaces.
                             #   Every mapped column needs a position; columns may not overlap
                             #   (two names for the same characters would be one fact twice)
    join:                    # columns from another member of the same zip (same encoding,
      member: sales.tab      #   delimiter and quoting; "Sales.zip!sales.txt" as for
                             #   member), matched on the mapped parcel_id
      key: parcel_id         #   (after any {match} form) = the member's key column; the
      columns: [instr_cd]    #   first row of a key wins, an unmatched parcel gets blanks;
      fixed_width: {...}     #   optional: the member is fixed-width (positions as above)
      key_pattern: "R0*(..)" #   optional: the key is the regex's one group when the whole
                             #   key value matches (the {match} rule; other keys are skipped):
                             #   a member keyed 'R000012345' joins parcel_id {match} '12345'
      keep: last             #   optional: the last row of a key wins instead (a history file
                             #   sorted oldest first per parcel; default first), or
                             #   {latest: sale_dt}: the row with the greatest date in that
                             #   column (one of columns), read with fields.deed_date's form
                             #   ({mdyyyy} etc.; a history in no date order). A tie goes to the
                             #   later row; a date that does not parse, or is after the day the
                             #   file was read, never wins (a key with no such date keeps its
                             #   first row). A list of such mappings joins several members,
                             #   each on its own key; two may not join the same column
      where: {EXEMPT CD: [HS]}   # optional: only the member's rows whose column (one; need not
                             #   be joined) holds one of the values, case-folded, are read: a
                             #   file of one row per parcel and exemption, where the first row
                             #   of a key would be any exemption, joins the parcel's listed one
    link_from:               # the file's address changes with each issue: the first link on
      page: https://...      #   `page` whose href matches `pattern` is read instead of
      pattern: 'Roll-.*zip'  #   layer_url (which stays the source's name for the file)
    join_split: true         # a record cut in two by a line break inside a field (both pieces
                             # shorter than the header, together one cell more) is put back
    exclude_prefix:          # rows dropped when a column starts with one of the prefixes
      Account: [BP, SI]      #   (e.g. business personal property accounts: not parcels)
    null_values: ["*** CONFIDENTIAL OWNER ***"]   # cell texts that name nobody: read as empty
    fixture_bytes: 4194304   # how much of the file a fixture (limit=N) reads (default 262144):
                             # more when the file starts with rows exclude_prefix drops
    gsa_search:              # the file is the export of a search on a GSA Corp. records site
      all: {field: value}    #   (equity.adapters.gsa_search; layer_url is the site): the
      sample: {field: value} #   search for the whole county, and a small one for fixtures and
                             #   health checks
    wedge_search:            # the file is the parcel list of a DEVNET wEdge site
      prefixes: ["0", "1"]   #   (equity.adapters.devnet_wedge; layer_url is the site): the first
      sample: ["0101"]       #   characters of every parcel number, some for fixtures and health
      cities: [BYRON]        #   checks, and the city names that end its addresses
    nebraska_assessors:      # the file is a county's owner searches on Nebraska Assessors
      county: Webster        #   Online (equity.adapters.nebraska_assessors; layer_url is the
      names: ", "            #   (what stands between last and first name there)
      cities: [RED CLOUD]    #   site), one partition per search, and the city names that end
                             #   its addresses. A parcel can come from two searches, the same.
    rewrite:                 # after remove: a regex substitution on a column's values, applied
      Parcel: {pattern: "0(.{9})", replace: "\\1"}   # when the whole value matches
    remove: {Property ID: "-"}   # characters taken out of a column's values, so a parcel number
                             #   is written as the county's other sources write it
    blank_if: {Site Address: "0( .*)?"}   # a column's values wholly matching the pattern are
                             #   read as empty (a house number 0: no street address)
    slice_rows: 50000        # rows per partition (default: the whole file in one). Only for
                             # files with one row per parcel: a parcel's rows must not straddle
                             # two partitions.

layer_url is the file's URL and county a constant (one county per file). The last deed of a
parcel maps as in any statewide config (fields.deed_number / deed_book / deed_page / deed_date,
deed_date_min; the date forms are state_parcels', e.g. {mdyyyy: RECD_DATE} for '9/29/2022').
Rows come out exactly as from the ArcGIS path: normalization is StateParcelAdapter's, and
pii_fields are derived the same way. Fetched rows keep only the mapped columns, plus `_row`:
the record's index in the file (0 = the first line after the header), usable as order_by.

A zip member is read over HTTP Range requests when the host serves them (the central
directory, then the member's own bytes), so one year out of a 300 MB archive of yearly files
costs about 10 MB; a host without ranges gets one whole download. A file cut into slices is
cached in data/work/csv_parcels/ by the plan and deleted after its last slice; each slice
checks the file is still the planned size.
"""

from __future__ import annotations

import csv
import html
import io
import math
import re
import shutil
import tempfile
import urllib.parse
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import pairwise
from pathlib import Path
from typing import IO, Any, ClassVar
from urllib.parse import quote

import yaml

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.devnet_wedge import export_parcels as export_wedge
from equity.adapters.federal.bulk_files import BulkClient, remote_zip
from equity.adapters.fixed_width import Columns, cut, lengths
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.gsa_search import export_parcels
from equity.adapters.liens import xlsx_table, xml_table
from equity.adapters.nebraska_assessors import STYLES
from equity.adapters.nebraska_assessors import export_parcels as export_nebraska
from equity.adapters.nebraska_assessors import slices as owner_slices
from equity.adapters.rows import canonical_json
from equity.adapters.state_parcels import (
    StateConfig,
    StateConfigError,
    StateParcelAdapter,
    _text,
    load_config,
    parse_deed_date,
    with_date_column,
)
from equity.config import CONFIG_DIR

CSV_DIR = CONFIG_DIR / "bulk"
ROW = "_row"  # record index in the file, added by the adapter
FIXTURE_BYTES = 262_144  # a fixture (limit=N) reads this much of the file
HEAD_BYTES = 65_536  # health reads this much: the header line
NEST = "!"  # csv.member "outer.zip!inner.txt": a file in a zip inside the zip
SPOOL_BYTES = 200 << 20  # an inner zip up to this size is held in memory, a larger one on disk
_KEYS = frozenset(
    {"member", "encoding", "delimiter", "quoting", "fixed_width", "join", "exclude_prefix",
     "null_values", "slice_rows", "fixture_bytes", "split", "street", "drop_ending",
     "xml_row", "latest_only", "gsa_search", "wedge_search", "nebraska_assessors", "remove",
     "rewrite", "blank_if", "link_from", "join_split"}
)  # fmt: skip
_QUOTING = ("minimal", "none")
_STREET = re.compile(r"\d|P\.?\s*O\.?\s*B", re.IGNORECASE)
_UNIT = re.compile(r"(APT|UNIT|STE|SUITE|BLDG|LOT|FL|RM)\b|#", re.IGNORECASE)


class CsvParcelError(RuntimeError):
    pass


@dataclass(frozen=True)
class CsvJoin:
    member: str
    key: str
    columns: tuple[str, ...]
    fixed_width: Columns | None = None
    keep_last: bool = False  # csv.join.keep: last (the last row of a key wins)
    latest: Any = None  # csv.join.keep: {latest: column}: the deed_date spec that ranks rows
    key_pattern: re.Pattern[str] | None = None  # csv.join.key_pattern
    where: tuple[str, frozenset[str]] | None = None  # csv.join.where: column, values (upper)


@dataclass(frozen=True)
class CsvParcelConfig:
    base: StateConfig
    member: str | None
    encoding: str
    delimiter: str
    quote_none: bool  # csv.quoting: none
    fixed_width: Columns | None  # (name, 0-based start, end exclusive), in line order
    joins: tuple[CsvJoin, ...]  # csv.join: one mapping or a list of them
    exclude_prefix: Mapping[str, tuple[str, ...]]
    null_values: frozenset[str]
    slice_rows: int | None
    fixture_bytes: int = FIXTURE_BYTES  # csv.fixture_bytes
    split: tuple[tuple[str, ...], str, tuple[str, ...]] | None = None  # columns, at, into
    street: tuple[str, str] | None = None  # from, into
    drop_ending: Mapping[str, frozenset[str]] = field(default_factory=dict)
    xml_row: str | None = None
    latest_only: str | None = None
    gsa_search: Mapping[str, Mapping[str, str]] | None = None
    wedge_search: Mapping[str, tuple[str, ...]] | None = None
    nebraska: Mapping[str, Any] | None = None
    remove: Mapping[str, str] = field(default_factory=dict)
    rewrite: Mapping[str, tuple[re.Pattern[str], str]] = field(default_factory=dict)
    blank_if: Mapping[str, re.Pattern[str]] = field(default_factory=dict)
    link_from: tuple[str, str] | None = None  # (page, href pattern)
    join_split: bool = False


def street_line(text: str) -> str:
    """'C/O ANN LEE\\n12 OAK ST\\nAPT 3' -> '12 OAK ST APT 3'."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    first = next((i for i, x in enumerate(lines) if _STREET.match(x)), None)
    if first is None:
        return " ".join(lines)
    return " ".join([lines[first], *(x for x in lines[first + 1 :] if _UNIT.match(x))])


def csv_bytes(table: list[list[str]]) -> bytes:
    """A workbook's or an XML file's rows as CSV bytes."""
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\n").writerows(table)
    return out.getvalue().encode("utf-8")


def split_cell(text: str, at: str, n: int) -> list[str]:
    """'ANN LEE J/S BO LEE' cut at ' J/S ' into n texts, '' where there are fewer parts."""
    text = text.strip()
    if text.endswith(at.rstrip()):
        text = text[: -len(at.rstrip())].rstrip()
    parts = [p.strip() for p in text.split(at, n - 1)]
    return parts + [""] * (n - len(parts))


def is_csv_config(path: Path) -> bool:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return isinstance(data, dict) and "csv" in data


def load_csv_config(path: Path) -> CsvParcelConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    spec = data.get("csv") if isinstance(data, dict) else None
    if not isinstance(spec, dict):
        raise StateConfigError(f"{path.name}: needs a csv block")
    unknown = set(spec) - _KEYS
    if unknown:
        raise StateConfigError(f"{path.name}: unknown csv keys {sorted(unknown)}")
    base = load_config(path)
    if base.layers or "constant" not in base.county:
        raise StateConfigError(f"{path.name}: one file per config, with a constant county")
    if not base.layer_url.startswith("https://"):
        raise StateConfigError(f"{path.name}: layer_url must be an https:// file URL")
    exclude = spec.get("exclude_prefix") or {}
    if not isinstance(exclude, dict) or not all(
        isinstance(v, list) and v and all(isinstance(x, str) and x for x in v)
        for v in exclude.values()
    ):
        raise StateConfigError(f"{path.name}: exclude_prefix maps a column to a list of prefixes")
    member = spec.get("member")
    if member is not None and not _member_ok(member):
        raise StateConfigError(f"{path.name}: csv.member is a file name, without folders")
    slice_rows = spec.get("slice_rows")
    if slice_rows is not None and int(slice_rows) < 1:
        raise StateConfigError(f"{path.name}: csv.slice_rows must be positive")
    link = spec.get("link_from")
    if link is not None and (
        not isinstance(link, dict)
        or set(link) != {"page", "pattern"}
        or not str(link["page"]).startswith("https://")
    ):
        raise StateConfigError(f"{path.name}: csv.link_from is {{page: https://..., pattern}}")
    fixture_bytes = spec.get("fixture_bytes", FIXTURE_BYTES)
    if not (isinstance(fixture_bytes, int) and not isinstance(fixture_bytes, bool)
            and fixture_bytes >= HEAD_BYTES):  # fmt: skip
        raise StateConfigError(f"{path.name}: csv.fixture_bytes must be a number >= {HEAD_BYTES}")
    delimiter = spec.get("delimiter", ",")
    if not (isinstance(delimiter, str) and len(delimiter) == 1):
        raise StateConfigError(f"{path.name}: csv.delimiter must be exactly one character")
    quoting = spec.get("quoting", "minimal")
    if quoting not in _QUOTING:
        raise StateConfigError(f"{path.name}: csv.quoting is minimal or none")
    layout = _layout(path.name, "csv.fixed_width", spec.get("fixed_width"))
    joins = _joins(path.name, spec.get("join"), member, base)
    if layout is not None:
        if {"delimiter", "quoting"} & set(spec):
            raise StateConfigError(f"{path.name}: csv.fixed_width has no delimiter or quoting")
        joined = {c for j in joins for c in j.columns}
        need = (set(base.source_fields) - {ROW} - joined) | set(exclude)
        _positioned(path.name, "csv.fixed_width", layout, need)
    split = spec.get("split")
    if split is not None and (
        not isinstance(split, dict)
        or set(split) != {"columns", "at", "into"}
        or not split["columns"]
        or len(split["into"]) < 2
        or not str(split["at"]).strip()
    ):
        raise StateConfigError(f"{path.name}: csv.split needs columns, at and two or more into")
    street = spec.get("street")
    if street is not None and (not isinstance(street, dict) or set(street) != {"from", "into"}):
        raise StateConfigError(f"{path.name}: csv.street needs from and into")
    if layout is not None and {"split", "street", "xml_row", "latest_only"} & set(spec):
        raise StateConfigError(f"{path.name}: csv.fixed_width reads its columns as they are")
    gsa = spec.get("gsa_search")
    if gsa is not None and (
        member is not None or set(gsa) != {"all", "sample"} or not all(gsa.values())
    ):
        raise StateConfigError(f"{path.name}: gsa_search needs all and sample, and no member")
    wedge = spec.get("wedge_search")
    if wedge is not None and (
        member is not None or gsa is not None
        or set(wedge) != {"prefixes", "sample", "cities"} or not all(wedge.values())
    ):  # fmt: skip
        raise StateConfigError(f"{path.name}: wedge_search needs prefixes, sample and cities")
    nebraska = spec.get("nebraska_assessors")
    if nebraska is not None and (
        member is not None or gsa is not None or wedge is not None or slice_rows is not None
        or set(nebraska) != {"county", "names", "cities"} or not all(nebraska.values())
        or nebraska["names"] not in STYLES
    ):  # fmt: skip
        raise StateConfigError(
            f"{path.name}: nebraska_assessors needs county, names and cities only"
        )
    return CsvParcelConfig(
        nebraska=nebraska,
        rewrite={
            str(k): (re.compile(str(v["pattern"])), str(v["replace"]))
            for k, v in (spec.get("rewrite") or {}).items()
        },
        wedge_search={k: tuple(str(x) for x in v) for k, v in wedge.items()} if wedge else None,
        blank_if={str(k): re.compile(str(v)) for k, v in (spec.get("blank_if") or {}).items()},
        remove={str(k): str(v) for k, v in (spec.get("remove") or {}).items()},
        gsa_search={k: {str(f): str(x) for f, x in v.items()} for k, v in gsa.items()}
        if gsa
        else None,
        base=base,
        member=None if member is None else str(member),
        encoding=str(spec.get("encoding", "utf-8-sig")),
        delimiter=delimiter,
        quote_none=quoting == "none",
        fixed_width=layout,
        joins=joins,
        exclude_prefix={str(k): tuple(v) for k, v in sorted(exclude.items())},
        null_values=frozenset(str(v).strip().upper() for v in spec.get("null_values") or ()),
        slice_rows=None if slice_rows is None else int(slice_rows),
        split=None
        if split is None
        else (tuple(map(str, split["columns"])), str(split["at"]), tuple(map(str, split["into"]))),
        drop_ending={
            str(k): frozenset(str(w).upper() for w in v)
            for k, v in (spec.get("drop_ending") or {}).items()
        },
        xml_row=None if spec.get("xml_row") is None else str(spec["xml_row"]),
        latest_only=None if spec.get("latest_only") is None else str(spec["latest_only"]),
        street=None if street is None else (str(street["from"]), str(street["into"])),
        fixture_bytes=fixture_bytes,
        link_from=None if link is None else (str(link["page"]), str(link["pattern"])),
        join_split=bool(spec.get("join_split", False)),
    )


def _layout(name: str, what: str, spec: Any) -> Columns | None:
    """{column: [start, length]} (1-based) -> Columns in line order; overlaps are refused."""
    if spec is None:
        return None
    if not (isinstance(spec, dict) and spec and all(
        isinstance(k, str) and k.strip() and isinstance(v, list) and len(v) == 2
        and all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in v)
        for k, v in spec.items()
    )):  # fmt: skip
        raise StateConfigError(f"{name}: {what} maps column names to [start, length] (>= 1)")
    cols = sorted(lengths(tuple((k, v[0], v[1]) for k, v in spec.items())), key=lambda c: c[1])
    for (a, _, end), (b, start, _) in pairwise(cols):
        if start < end:
            raise StateConfigError(f"{name}: {what} columns {a} and {b} overlap")
    return tuple(cols)


def _positioned(name: str, what: str, layout: Columns, need: set[str]) -> None:
    missing = sorted(need - {c for c, _, _ in layout})
    if missing:
        raise StateConfigError(f"{name}: {what} has no position for {missing}")


def _member_ok(member: Any) -> bool:
    """A file name without folders, or 'outer.zip!inner.txt' (two such names)."""
    parts = str(member).split(NEST)
    return isinstance(member, str) and len(parts) <= 2 and all(
        p.strip() and "/" not in p for p in parts)  # fmt: skip


def _joins(name: str, spec: Any, member: Any, base: StateConfig) -> tuple[CsvJoin, ...]:
    """csv.join: one mapping or a list of them; a column joined twice is refused."""
    specs = [] if spec is None else spec if isinstance(spec, list) and spec else [spec]
    joins = tuple(_join(name, s, member, base) for s in specs)
    seen: set[str] = set()
    for j in joins:
        twice = sorted(seen & set(j.columns))
        if twice:
            raise StateConfigError(f"{name}: csv.join columns joined twice: {twice}")
        seen |= set(j.columns)
    return joins


def _join(name: str, spec: Any, member: Any, base: StateConfig) -> CsvJoin:
    if member is None:
        raise StateConfigError(f"{name}: csv.join reads another member of the zip: set member")
    required = {"member", "key", "columns"}
    optional = {"fixed_width", "keep", "key_pattern", "where"}
    if not isinstance(spec, dict) or set(spec) - optional != required:
        raise StateConfigError(f"{name}: csv.join needs exactly member, key and columns")
    other, key, columns = spec["member"], spec["key"], spec["columns"]
    if not (_member_ok(other) and other != member):
        raise StateConfigError(f"{name}: csv.join.member is another file name, without folders")
    if not (isinstance(key, str) and key.strip()):
        raise StateConfigError(f"{name}: csv.join.key is a column name")
    if not (isinstance(columns, list) and columns and all(isinstance(c, str) for c in columns)):
        raise StateConfigError(f"{name}: csv.join.columns lists column names")
    unmapped = sorted(set(columns) - set(base.source_fields))
    if unmapped:
        raise StateConfigError(f"{name}: csv.join.columns not mapped in fields: {unmapped}")
    where = _where(name, spec.get("where"))
    layout = _layout(name, "csv.join.fixed_width", spec.get("fixed_width"))
    if layout is not None:
        _positioned(name, "csv.join.fixed_width", layout,
                    {key, *columns, *([where[0]] if where else [])})  # fmt: skip
    key_pattern = _key_pattern(name, spec.get("key_pattern"))
    keep = spec.get("keep", "first")
    if isinstance(keep, dict):
        column = keep.get("latest")
        if set(keep) != {"latest"} or not (isinstance(column, str) and column in columns):
            raise StateConfigError(f"{name}: csv.join.keep.latest is one of csv.join.columns")
        form = base.fields.get("deed_date")
        if form is None or (isinstance(form, dict) and ("date_of" in form or "ymd_parts" in form)):
            raise StateConfigError(
                f"{name}: csv.join.keep.latest reads dates with fields.deed_date's text form: "
                "map deed_date"
            )
        return CsvJoin(other, key, tuple(columns), layout, latest=with_date_column(form, column),
                       key_pattern=key_pattern, where=where)  # fmt: skip
    if keep not in ("first", "last"):
        raise StateConfigError(f"{name}: csv.join.keep is first or last, or {{latest: column}}")
    return CsvJoin(other, key, tuple(columns), layout, keep == "last", key_pattern=key_pattern,
                   where=where)  # fmt: skip


def _where(name: str, spec: Any) -> tuple[str, frozenset[str]] | None:
    """csv.join.where: {column: [values]}, one column, values compared stripped and upper."""
    if spec is None:
        return None
    items = list(spec.items()) if isinstance(spec, dict) else []
    if len(items) == 1:
        column, values = items[0]
        if (isinstance(column, str) and column.strip() and isinstance(values, list) and values
                and all(isinstance(v, str) and v.strip() for v in values)):  # fmt: skip
            return column, frozenset(v.strip().upper() for v in values)
    raise StateConfigError(f"{name}: csv.join.where is {{column: [values]}}: one column")


def _key_pattern(name: str, spec: Any) -> re.Pattern[str] | None:
    if spec is None:
        return None
    try:
        pattern = re.compile(spec) if isinstance(spec, str) else None
    except re.error as exc:
        raise StateConfigError(f"{name}: csv.join.key_pattern: {exc}") from exc
    if pattern is None or pattern.groups != 1:
        raise StateConfigError(f"{name}: csv.join.key_pattern is a regex with exactly one group")
    return pattern


def joined(records: Iterator[list[str]], width: int) -> Iterator[list[str]]:
    """Records with the two pieces of a split one put back together: a piece shorter than the
    header followed by one that completes it exactly (the cut cell is in both). Any other
    record passes as it is."""
    held: list[str] | None = None
    for rec in records:
        if not any(v.strip() for v in rec):
            continue
        if held is not None:
            if len(held) + len(rec) - 1 == width:
                yield [*held[:-1], f"{held[-1].rstrip()} {rec[0].lstrip()}", *rec[1:]]
                held = None
                continue
            yield held
            held = None
        if len(rec) < width:
            held = rec
        else:
            yield rec
    if held is not None:
        yield held


class CsvParcelAdapter(StateParcelAdapter):
    """StateParcelAdapter's normalization over one CSV file."""

    csv_config: ClassVar[CsvParcelConfig]
    access_method: ClassVar[str] = "bulk"
    cache_dir: ClassVar[Path] = Path("data") / "work" / "csv_parcels"

    def __init__(self, client: BulkClient | None = None) -> None:
        self.params = {"page_size": self.config.page_size}
        cfg = self.csv_config
        if client is None and (cfg.gsa_search or cfg.wedge_search or cfg.nebraska):
            t = CookieTransport()  # the export answers for the session's last search
            client = BulkClient(min_interval_s=self.config.min_interval_s, timeout_s=600.0,
                                transport=t.get, post_transport=t.post)  # fmt: skip
        self._found: str | None = None  # the file's address, once link_from is resolved
        self.client: BulkClient = client or BulkClient(
            min_interval_s=self.config.min_interval_s, timeout_s=600.0
        )

    def source_row(self) -> Mapping[str, Any]:
        return {**super().source_row(), "access_method": "bulk"}

    @property
    def _columns(self) -> tuple[str, ...]:
        """The file columns fetched rows keep: every mapped one."""
        return tuple(f for f in self.fields if f != ROW)

    @property
    def _joined(self) -> frozenset[str]:
        return frozenset(c for j in self.csv_config.joins for c in j.columns)

    @property
    def _made(self) -> tuple[str, ...]:
        """The columns the adapter makes from others (split, street)."""
        cfg = self.csv_config
        return (*(cfg.split[2] if cfg.split else ()), *(cfg.street[1:] if cfg.street else ()))

    @property
    def _required(self) -> frozenset[str]:
        split, street = self.csv_config.split, self.csv_config.street
        return (
            frozenset(self._columns) - self._joined - set(self._made)
            | set(self.csv_config.exclude_prefix)
            | set(split[0] if split else ())
            | set(street[:1] if street else ())
            | ({self.csv_config.latest_only} if self.csv_config.latest_only else set())
        )

    # -- reading the file ---------------------------------------------------------------
    @property
    def _url(self) -> str:
        """The file's address: layer_url, or today's link on link_from.page (looked up once)."""
        if self.csv_config.link_from is None:
            return self.config.layer_url
        if self._found is None:
            page_url, pattern = self.csv_config.link_from
            page = self.client.get(page_url)
            if page.status != 200:
                raise CsvParcelError(f"HTTP {page.status} from {page_url}")
            text = page.content.decode("utf-8", errors="replace")
            hrefs = re.findall(r"""href\s*=\s*["']([^"']+)["']""", text, re.IGNORECASE)
            match = next((h for h in map(html.unescape, hrefs) if re.search(pattern, h)), None)
            if match is None:
                raise CsvParcelError(f"{self.source_id}: no link matches {pattern} on {page_url}")
            self._found = urllib.parse.urljoin(page_url, match)
        return self._found

    def _member_name(self, zf: zipfile.ZipFile, want: str | None = None,
                     where: str | None = None) -> str:  # fmt: skip
        want = want or self.csv_config.member
        names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == want]
        if len(names) != 1:
            raise CsvParcelError(f"{where or self._url}: {len(names)} members named {want}")
        return names[0]

    @contextmanager
    def _open(self, zf: zipfile.ZipFile, want: str | None = None) -> Iterator[IO[bytes]]:
        """The member `want` (default csv.member) open for reading; 'outer.zip!inner.txt'
        opens inner.txt in the zip outer.zip, itself a member of `zf`."""
        outer, _, inner = (want or self.csv_config.member or "").partition(NEST)
        name = self._member_name(zf, outer)
        if not inner:
            with zf.open(name) as f:
                yield f
            return
        with tempfile.SpooledTemporaryFile(max_size=SPOOL_BYTES) as buf:
            with zf.open(name) as src:
                shutil.copyfileobj(src, buf, 1 << 20)
            buf.seek(0)
            try:
                nested = zipfile.ZipFile(buf)
            except zipfile.BadZipFile:
                raise CsvParcelError(f"{self.config.layer_url}: {outer} is not a zip") from None
            where = f"{self.config.layer_url}{NEST}{outer}"
            with nested, nested.open(self._member_name(nested, inner, where)) as f:
                yield f

    def _zip(self) -> zipfile.ZipFile:
        """The archive over byte ranges, or downloaded whole when the host has no ranges."""
        try:
            return remote_zip(self.client, self._url)
        except RuntimeError:
            resp = self.client.get(self._url)
            if resp.status != 200:
                raise CsvParcelError(f"HTTP {resp.status} from {resp.url}") from None
            return zipfile.ZipFile(io.BytesIO(resp.content))

    def _read(self, prefix: int | None = None, member: str | None = None
              ) -> tuple[bytes, datetime]:  # fmt: skip
        """The CSV's bytes (only about the first `prefix` bytes, cut after the last complete
        line, when given) and when they were retrieved; `member`: another zip member."""
        url = self._url
        gsa = self.csv_config.gsa_search
        if gsa is not None:
            search = gsa["all" if prefix is None else "sample"]
            return export_parcels(self.client, url, search), self.client.now()
        wedge = self.csv_config.wedge_search
        if wedge is not None:
            keys = wedge["prefixes" if prefix is None else "sample"]
            return self._wedge(url, keys), self.client.now()
        if self.csv_config.nebraska is not None:  # a sample: people whose first name has a J
            return self._nebraska(self.csv_config.nebraska["names"] + "J", 20), self.client.now()
        if self.csv_config.member is not None:
            want = member or self.csv_config.member
            xlsx = want.lower().endswith(".xlsx")
            xml_row = self.csv_config.xml_row if member is None else None
            table = xlsx or xml_row is not None
            with self._zip() as zf, self._open(zf, want) as f:
                data = f.read() if prefix is None or table else f.read(prefix)
            # A table format is CSV from here on (the encoding key's default reads it).
            if xlsx:
                data = csv_bytes(xlsx_table(data))[:prefix]
            elif xml_row is not None:
                data = csv_bytes(xml_table(data, xml_row))[:prefix]
            at = self.client.now()
        else:
            resp = (
                self.client.get(url)
                if prefix is None
                else self.client.get_range(url, 0, prefix - 1)
            )
            if resp.status not in (200, 206):
                raise CsvParcelError(f"HTTP {resp.status} from {url}")
            data = resp.content if prefix is None else resp.content[:prefix]
            at = resp.retrieved_at
        if prefix is not None and len(data) >= prefix:
            data = data[: data.rfind(b"\n") + 1]  # the last line may be cut off
        return data, at

    def _wedge(self, url: str, prefixes: tuple[str, ...]) -> bytes:
        assert self.csv_config.wedge_search is not None
        return export_wedge(self.client, url, prefixes, self.csv_config.wedge_search["cities"])

    def _nebraska(self, term: str, limit: int | None = None) -> bytes:
        spec = self.csv_config.nebraska
        assert spec is not None
        found = export_nebraska(
            self.client,
            self.config.layer_url,
            spec["county"],
            term,
            spec["cities"],
            limit,
            spec["names"],
        )
        return found.content

    def _cached(self) -> Path:
        return self.cache_dir / f"{self.source_id}.csv"

    def _file(self, size: int | None) -> tuple[bytes, datetime]:
        """The whole file: the cached copy when it has the planned size, else a fresh read
        (cached for the next slice). A fresh read of another size than planned is refused."""
        cached = self._cached()
        if size is not None and cached.exists() and cached.stat().st_size == size:
            return cached.read_bytes(), self.client.now()
        data, at = self._read()
        if size is not None and len(data) != size:
            raise CsvParcelError(
                f"{self.source_id}: the file is {len(data)} bytes, the plan was cut from "
                f"{size}: plan again"
            )
        cached.parent.mkdir(parents=True, exist_ok=True)
        tmp = cached.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(cached)
        return data, at

    def _header(self, reader: Iterator[list[str]], required: frozenset[str] | None = None,
                where: str = "the file") -> list[str]:  # fmt: skip
        header = [h.strip() for h in next(reader, [])]
        missing = sorted((self._required if required is None else required) - set(header))
        if missing:
            raise CsvParcelError(f"{self.source_id}: columns missing from {where}: {missing}")
        return header

    def _reader(self, text: str) -> Iterator[list[str]]:
        cfg = self.csv_config
        stream = io.StringIO(text, newline="")
        if cfg.quote_none:
            return csv.reader(stream, delimiter=cfg.delimiter, quoting=csv.QUOTE_NONE)
        return csv.reader(stream, delimiter=cfg.delimiter)

    def _records(self, data: bytes, required: frozenset[str], where: str,
                 layout: Columns | None) -> Iterator[dict[str, str] | None]:  # fmt: skip
        """Each record as {column: text} (at least the required columns), None for a blank
        one, in file order: a CSV's rows after its header, or a fixed-width file's lines."""
        enc = self.csv_config.encoding
        if layout is not None:
            for raw in io.BytesIO(data):  # line by line: the file is never decoded whole
                line = raw.decode(enc).rstrip("\r\n")
                yield cut(line, layout) if line.strip() else None
            return
        reader = self._reader(data.decode(enc))
        header = self._header(reader, required, where)
        if self.csv_config.join_split:
            reader = joined(reader, len(header))
        at = {h: i for i, h in reversed(list(enumerate(header)))}  # first column of a name
        for rec in reader:
            if not any(v.strip() for v in rec):
                yield None
                continue
            yield {c: rec[at[c]] if at[c] < len(rec) else "" for c in required}

    def _check(self, head: bytes, required: frozenset[str], where: str,
               layout: Columns | None) -> None:  # fmt: skip
        """A CSV's header has the required columns; a fixed-width line reaches its last one."""
        if layout is None:
            self._header(self._reader(head.decode(self.csv_config.encoding, "replace")),
                         required, where)  # fmt: skip
            return
        line = next((x for x in head.decode(self.csv_config.encoding, "replace").splitlines()
                     if x.strip()), "")  # fmt: skip
        last = max(a for _, a, _ in layout)
        if len(line) <= last:
            raise CsvParcelError(
                f"{self.source_id}: lines of {where} end at {len(line)}, before column {last + 1}"
            )

    def _join_required(self, join: CsvJoin) -> frozenset[str]:
        return frozenset((*join.columns, join.key, *([join.where[0]] if join.where else [])))

    def _join_table(self) -> dict[str, dict[str, str]]:
        """Every join member's columns by key, merged (a key one member lacks gets blanks
        for its columns when the row is built)."""
        merged: dict[str, dict[str, str]] = {}
        for join in self.csv_config.joins:
            for key, cols in self._one_join_table(join).items():
                merged.setdefault(key, {}).update(cols)
        return merged

    def _one_join_table(self, join: CsvJoin) -> dict[str, dict[str, str]]:
        """One join member's columns by key (the first row of a key wins, the last with
        keep: last, the latest dated with keep: {latest: column})."""
        data, at = self._read(member=join.member)
        required = self._join_required(join)
        table: dict[str, dict[str, str]] = {}
        dated: dict[str, date] = {}  # keep: latest: the date of the row kept for a key
        for rec in self._records(data, required, join.member, join.fixed_width):
            if rec is None:
                continue
            if join.where is not None and rec[join.where[0]].strip().upper() not in join.where[1]:
                continue
            key = rec[join.key].strip()
            if join.key_pattern is not None:
                m = join.key_pattern.fullmatch(key)
                key = (m.group(1) or "") if m else ""
            if not key:
                continue
            if join.latest is not None:
                day = parse_deed_date(join.latest, rec)
                if day is None or day > at.date():
                    table.setdefault(key, {c: rec[c] for c in join.columns})
                    continue
                if key in dated and day < dated[key]:
                    continue
                dated[key] = day
            elif key in table and not join.keep_last:
                continue
            table[key] = {c: rec[c] for c in join.columns}
        return table

    def _rows(self, data: bytes, table: Mapping[str, Mapping[str, str]] | None = None
              ) -> list[dict[str, str]]:  # fmt: skip
        """Kept rows, mapped columns only, in file order. Blank lines and excluded rows are
        dropped; `_row` stays the record's index in the file either way. With a join table,
        each row gets the joined columns of its parcel id (blank when it has none)."""
        exclude = [(col, tuple(p.upper() for p in pre))
                   for col, pre in self.csv_config.exclude_prefix.items()]  # fmt: skip
        records = self._records(data, self._required, "the file", self.csv_config.fixed_width)
        rows: list[dict[str, str]] = []
        cfg = self.csv_config
        newest, top = cfg.latest_only, ""
        if newest:
            kept = list(records)
            top = max((rec[newest] for rec in kept if rec is not None), default="")
            records = iter(kept)
        for n, rec in enumerate(records):
            if rec is None or (newest and rec[newest] != top):
                continue
            if any(rec[col].strip().upper().startswith(pre) for col, pre in exclude):
                continue
            row = {c: rec[c] for c in self._columns if c not in self._joined | set(self._made)}
            if cfg.split:
                cols, sep, into = cfg.split
                text = next((rec[c] for c in cols if rec[c].strip()), "")
                row.update(zip(into, split_cell(text, sep, len(into)), strict=True))
            for col, endings in cfg.drop_ending.items():
                words = row[col].split()
                if len(words) > 2 and words[-1].upper() in endings:
                    row[col] = " ".join(words[:-1])
            if cfg.street:
                source, made = cfg.street
                row[made] = street_line(rec[source])
            for col, chars in self.csv_config.remove.items():
                row[col] = row[col].translate({ord(c): None for c in chars})
            for col, (find, put) in self.csv_config.rewrite.items():
                if find.fullmatch(row[col]):
                    row[col] = find.sub(put, row[col])
            for col, pattern in self.csv_config.blank_if.items():
                if pattern.fullmatch(row[col].strip()):
                    row[col] = ""
            if table is not None:
                pid = _text(self._get(row, "parcel_id"))
                found = table.get(pid, {}) if pid is not None else {}
                row.update({c: found.get(c, "") for c in self._joined})
            row[ROW] = str(n)
            rows.append(row)
        return rows

    # -- partitioning and fetching ------------------------------------------------------
    def partitions(self, window: int = 0) -> Iterator[dict[str, str]]:
        """One partition for the whole file, or slices of at most slice_rows kept rows (the
        file is read once here to count them, and cached for the slices)."""
        if self.csv_config.nebraska is not None:
            yield from ({"owner": term} for term in owner_slices(self.csv_config.nebraska["names"]))
            return
        size = self.csv_config.slice_rows
        if not size:
            yield {"slice": "0", "slices": "1"}
            return
        data, _ = self._file(None)
        slices = max(1, math.ceil(len(self._rows(data)) / size))
        for i in range(slices):
            yield {"slice": str(i), "slices": str(slices), "bytes": str(len(data))}

    def split_partition(self, params: Mapping[str, str]) -> list[dict[str, str]]:
        return [dict(params)]

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: slice, slices, bytes (from partitions; default the whole file); optional
        limit = the file's first kept rows only (fixtures)."""
        p = request.params
        index, slices = int(p.get("slice", "0")), int(p.get("slices", "1"))
        if "limit" in p:
            data, at = self._read(self.csv_config.fixture_bytes)
            rows = self._rows(data, self._join_table())[: int(p["limit"])]
            start, stop = 0, len(rows)
        elif "owner" in p:
            data, at = self._nebraska(p["owner"]), self.client.now()
            rows = self._rows(data)
            start, stop = 0, len(rows)
        else:
            data, at = self._file(int(p["bytes"]) if "bytes" in p else None)
            rows = self._rows(data, self._join_table())
            start, stop = len(rows) * index // slices, len(rows) * (index + 1) // slices
            rows = rows[start:stop]
            if index == slices - 1:
                self._cached().unlink(missing_ok=True)
        member = self.csv_config.member
        body = canonical_json({"layer": self._url, "member": member,
                               "rows": [start, stop], "attributes": rows})  # fmt: skip
        where = f"member={member}&" if member else ""
        if "owner" in p:
            where = f"owner={quote(p['owner'])}&"
        url = f"{self._url}#{where}rows={start}-{stop}"
        return Fetched(self.source_id, url, at, 200, body, "application/json")

    def health(self) -> HealthReport:
        """Live: the file (the zip member) is there and its header has every mapped column."""
        try:
            data, _ = self._read(HEAD_BYTES)
            self._check(data, self._required, "the file", self.csv_config.fixed_width)
            for join in self.csv_config.joins:
                head, _ = self._read(HEAD_BYTES, join.member)
                self._check(head, self._join_required(join), join.member, join.fixed_width)
        except (CsvParcelError, ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), "ok",
                            tuple(sorted(self._columns)))  # fmt: skip

    def layer_of(self, fetched: Fetched) -> int:
        return 0

    # -- normalization ------------------------------------------------------------------
    def _null(self, value: Any) -> bool:
        return isinstance(value, str) and value.strip().upper() in self.csv_config.null_values

    def _get(self, attrs: Mapping[str, Any], canonical: str) -> Any:
        value = super()._get(attrs, canonical)
        if self._null(value):
            return None
        # A withheld owner (TX Tax Code 25.025 'CONFIDENTIAL') withholds the mailing address too.
        if canonical.startswith("mail") and self._null(super()._get(attrs, "owner1")):
            return None
        return value


def csv_adapter_for(cfg: CsvParcelConfig) -> type[CsvParcelAdapter]:
    base = cfg.base
    return type(
        "CsvParcels_" + base.source_id.replace(".", "_"),
        (CsvParcelAdapter,),
        {
            "config": base,
            "csv_config": cfg,
            "source_id": base.source_id,
            "layer_url": base.layer_url,
            "fields": base.source_fields,
            "order_by": (base.order_by,),
            "pii_fields": base.pii_fields,
            "health_where": "1=1",
            "__module__": __name__,
        },
    )


def csv_config_paths(*dirs: Path) -> list[Path]:
    return [p for d in (dirs or (CSV_DIR,)) for p in sorted(d.glob("*.yaml")) if is_csv_config(p)]


def all_csv_parcel_adapters(*dirs: Path) -> list[type[CsvParcelAdapter]]:
    return [csv_adapter_for(load_csv_config(p)) for p in csv_config_paths(*dirs)]
