"""Config-driven parcel-owner adapters for plain CSV files, whole or as one member of a zip.

Some assessors and appraisal districts publish their roll only as a CSV download (no ArcGIS
layer, no open-data API). One YAML file per source in config/bulk/<source_id>.yaml, in the
statewide-parcel vocabulary (config/states/README.md, read by state_parcels.load_config:
`fields`, `county`, `terms`, `value_basis`...) plus a `csv` block, which is what marks a bulk
config as one of these:

  csv:
    member: 2025.csv         # a zip archive: the member to read, matched by file name
                             # (omit for a plain CSV)
                             # A member named *.xlsx is read as its first worksheet.
    xml_row: Parcel          # the member is XML: the elements that are its rows, each read
                             # from its attributes (liens.xml_table), here as columns
    latest_only: Tax_Year    # keep only the rows with this column's largest value (a file that
                             # also carries earlier years' rolls)
    encoding: utf-8-sig      # default utf-8-sig (a byte-order mark is dropped)
    delimiter: "|"           # default ","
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
    exclude_prefix:          # rows dropped when a column starts with one of the prefixes
      Account: [BP, SI]      #   (e.g. business personal property accounts: not parcels)
    null_values: ["*** CONFIDENTIAL OWNER ***"]   # cell texts that name nobody: read as empty
    slice_rows: 50000        # rows per partition (default: the whole file in one). Only for
                             # files with one row per parcel: a parcel's rows must not straddle
                             # two partitions.

layer_url is the file's URL and county a constant (one county per file). Rows come out
exactly as from the ArcGIS path: normalization is StateParcelAdapter's, and pii_fields are
derived the same way. Fetched rows keep only the mapped columns, plus `_row`: the record's
index in the file (0 = the first line after the header), usable as order_by.

A zip member is read over HTTP Range requests when the host serves them (the central
directory, then the member's own bytes), so one year out of a 300 MB archive of yearly files
costs about 10 MB; a host without ranges gets one whole download. A file cut into slices is
cached in data/work/csv_parcels/ by the plan and deleted after its last slice; each slice
checks the file is still the planned size.
"""

from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.federal.bulk_files import BulkClient, remote_zip
from equity.adapters.liens import xlsx_table, xml_table
from equity.adapters.rows import canonical_json
from equity.adapters.state_parcels import (
    StateConfig,
    StateConfigError,
    StateParcelAdapter,
    load_config,
)
from equity.config import CONFIG_DIR

CSV_DIR = CONFIG_DIR / "bulk"
ROW = "_row"  # record index in the file, added by the adapter
FIXTURE_BYTES = 262_144  # a fixture (limit=N) reads this much of the file
HEAD_BYTES = 65_536  # health reads this much: the header line
_KEYS = frozenset({"member", "encoding", "exclude_prefix", "null_values", "slice_rows",
                   "delimiter", "split", "street", "drop_ending",
                   "xml_row", "latest_only"})  # fmt: skip
_STREET = re.compile(r"\d|P\.?\s*O\.?\s*B", re.IGNORECASE)
_UNIT = re.compile(r"(APT|UNIT|STE|SUITE|BLDG|LOT|FL|RM)\b|#", re.IGNORECASE)


class CsvParcelError(RuntimeError):
    pass


@dataclass(frozen=True)
class CsvParcelConfig:
    base: StateConfig
    member: str | None
    encoding: str
    exclude_prefix: Mapping[str, tuple[str, ...]]
    null_values: frozenset[str]
    slice_rows: int | None
    delimiter: str = ","
    split: tuple[tuple[str, ...], str, tuple[str, ...]] | None = None  # columns, at, into
    street: tuple[str, str] | None = None  # from, into
    drop_ending: Mapping[str, frozenset[str]] = field(default_factory=dict)
    xml_row: str | None = None
    latest_only: str | None = None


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
    if member is not None and ("/" in str(member) or not str(member).strip()):
        raise StateConfigError(f"{path.name}: csv.member is a file name, without folders")
    slice_rows = spec.get("slice_rows")
    if slice_rows is not None and int(slice_rows) < 1:
        raise StateConfigError(f"{path.name}: csv.slice_rows must be positive")
    delimiter = str(spec.get("delimiter", ","))
    if len(delimiter) != 1:
        raise StateConfigError(f"{path.name}: csv.delimiter is one character")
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
    return CsvParcelConfig(
        base=base,
        member=None if member is None else str(member),
        encoding=str(spec.get("encoding", "utf-8-sig")),
        exclude_prefix={str(k): tuple(v) for k, v in sorted(exclude.items())},
        null_values=frozenset(str(v).strip().upper() for v in spec.get("null_values") or ()),
        slice_rows=None if slice_rows is None else int(slice_rows),
        delimiter=delimiter,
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
    )


class CsvParcelAdapter(StateParcelAdapter):
    """StateParcelAdapter's normalization over one CSV file."""

    csv_config: ClassVar[CsvParcelConfig]
    access_method: ClassVar[str] = "bulk"
    cache_dir: ClassVar[Path] = Path("data") / "work" / "csv_parcels"

    def __init__(self, client: BulkClient | None = None) -> None:
        self.params = {"page_size": self.config.page_size}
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
    def _made(self) -> tuple[str, ...]:
        """The columns the adapter makes from others (split, street)."""
        cfg = self.csv_config
        return (*(cfg.split[2] if cfg.split else ()), *(cfg.street[1:] if cfg.street else ()))

    @property
    def _required(self) -> frozenset[str]:
        split, street = self.csv_config.split, self.csv_config.street
        return (
            frozenset(self._columns) - set(self._made)
            | set(self.csv_config.exclude_prefix)
            | set(split[0] if split else ())
            | set(street[:1] if street else ())
            | ({self.csv_config.latest_only} if self.csv_config.latest_only else set())
        )

    # -- reading the file ---------------------------------------------------------------
    def _member_name(self, zf: zipfile.ZipFile) -> str:
        want = self.csv_config.member
        names = [n for n in zf.namelist() if n.rsplit("/", 1)[-1] == want]
        if len(names) != 1:
            raise CsvParcelError(f"{self.config.layer_url}: {len(names)} members named {want}")
        return names[0]

    def _zip(self) -> zipfile.ZipFile:
        """The archive over byte ranges, or downloaded whole when the host has no ranges."""
        try:
            return remote_zip(self.client, self.config.layer_url)
        except RuntimeError:
            resp = self.client.get(self.config.layer_url)
            if resp.status != 200:
                raise CsvParcelError(f"HTTP {resp.status} from {resp.url}") from None
            return zipfile.ZipFile(io.BytesIO(resp.content))

    def _read(self, prefix: int | None = None) -> tuple[bytes, datetime]:
        """The CSV's bytes (only about the first `prefix` bytes, cut after the last complete
        line, when given) and when they were retrieved."""
        url = self.config.layer_url
        if self.csv_config.member is not None:
            xlsx = self.csv_config.member.lower().endswith(".xlsx")
            table = xlsx or self.csv_config.xml_row is not None
            with self._zip() as zf, zf.open(self._member_name(zf)) as f:
                data = f.read() if prefix is None or table else f.read(prefix)
            # A table format is CSV from here on (the encoding key's default reads it).
            if xlsx:
                data = csv_bytes(xlsx_table(data))[:prefix]
            elif self.csv_config.xml_row is not None:
                data = csv_bytes(xml_table(data, self.csv_config.xml_row))[:prefix]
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

    def _header(self, reader: Iterator[list[str]]) -> list[str]:
        header = [h.strip() for h in next(reader, [])]
        missing = sorted(self._required - set(header))
        if missing:
            raise CsvParcelError(f"{self.source_id}: columns missing from the file: {missing}")
        return header

    def _rows(self, data: bytes) -> list[dict[str, str]]:
        """Kept rows, mapped columns only, in file order. Blank lines and excluded rows are
        dropped; `_row` stays the record's index in the file either way."""
        reader = csv.reader(io.StringIO(data.decode(self.csv_config.encoding), newline=""),
                            delimiter=self.csv_config.delimiter)  # fmt: skip
        header = self._header(reader)
        at = {h: i for i, h in reversed(list(enumerate(header)))}  # first column of a name

        def cell(rec: list[str], col: str) -> str:
            i = at[col]
            return rec[i] if i < len(rec) else ""

        exclude = [(col, tuple(p.upper() for p in pre))
                   for col, pre in self.csv_config.exclude_prefix.items()]  # fmt: skip
        rows: list[dict[str, str]] = []
        newest = self.csv_config.latest_only
        records = list(reader)
        top = max((cell(rec, newest) for rec in records), default="") if newest else ""
        for n, rec in enumerate(records):
            if not any(v.strip() for v in rec):
                continue
            if newest and cell(rec, newest) != top:
                continue
            if any(cell(rec, col).strip().upper().startswith(pre) for col, pre in exclude):
                continue
            row = {c: cell(rec, c) for c in self._columns if c not in self._made}
            if self.csv_config.split:
                cols, sep, into = self.csv_config.split
                text = next((v for v in (cell(rec, c) for c in cols) if v.strip()), "")
                row.update(zip(into, split_cell(text, sep, len(into)), strict=True))
            for col, endings in self.csv_config.drop_ending.items():
                words = row[col].split()
                if len(words) > 2 and words[-1].upper() in endings:
                    row[col] = " ".join(words[:-1])
            if self.csv_config.street:
                source, made = self.csv_config.street
                row[made] = street_line(cell(rec, source))
            row[ROW] = str(n)
            rows.append(row)
        return rows

    # -- partitioning and fetching ------------------------------------------------------
    def partitions(self, window: int = 0) -> Iterator[dict[str, str]]:
        """One partition for the whole file, or slices of at most slice_rows kept rows (the
        file is read once here to count them, and cached for the slices)."""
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
            data, at = self._read(FIXTURE_BYTES)
            rows = self._rows(data)[: int(p["limit"])]
            start, stop = 0, len(rows)
        else:
            data, at = self._file(int(p["bytes"]) if "bytes" in p else None)
            rows = self._rows(data)
            start, stop = len(rows) * index // slices, len(rows) * (index + 1) // slices
            rows = rows[start:stop]
            if index == slices - 1:
                self._cached().unlink(missing_ok=True)
        member = self.csv_config.member
        body = canonical_json({"layer": self.config.layer_url, "member": member,
                               "rows": [start, stop], "attributes": rows})  # fmt: skip
        where = f"member={member}&" if member else ""
        url = f"{self.config.layer_url}#{where}rows={start}-{stop}"
        return Fetched(self.source_id, url, at, 200, body, "application/json")

    def health(self) -> HealthReport:
        """Live: the file (the zip member) is there and its header has every mapped column."""
        try:
            data, _ = self._read(HEAD_BYTES)
            text = data.decode(self.csv_config.encoding, "replace")
            self._header(iter(csv.reader(io.StringIO(text, newline=""),
                                         delimiter=self.csv_config.delimiter)))  # fmt: skip
        except (CsvParcelError, ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), "ok",
                            tuple(sorted(self._columns)))  # fmt: skip

    def layer_of(self, fetched: Fetched) -> int:
        return 0

    # -- normalization ------------------------------------------------------------------
    def _get(self, attrs: Mapping[str, Any], canonical: str) -> Any:
        value = super()._get(attrs, canonical)
        if isinstance(value, str) and value.strip().upper() in self.csv_config.null_values:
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
