"""Deed and sales files whose dates or parcel ids need a small rewrite before they read like a
config/liens source: one YAML per source in config/deeds/, with every config/liens key (see
equity.adapters.liens) plus:

  date_format     {field: ymd | mdy | mmddyyyy | mm-dd-yyyy | dd-mon-yyyy | dd-mon-yy |
                  mon d yyyy | us text}: ymd is a
                  yyyymmdd number or text (20150121), mdy a 'M/D/YYYY[ h:mm:ss AM]' text;
                  the field is rewritten to an ISO date before the row is read. When the
                  date_field has a format the year windows are queried on the raw value:
                  ymd as numbers (field >= 20150101 AND field < 20160101, arcgis and
                  socrata; quoted when date_is_text is true), mdy as text (field LIKE
                  '%/2015 %' OR field LIKE '%/2015', socrata or arcgis; partition must be
                  year). An mdy date in a source read whole (a file api,
                  single_partition, partition none or oid) needs no window and any api works.
                  The other text forms have no year window, so a source using one on its
                  date_field must be read whole (partition oid or none, a file api):
                    mmddyyyy     '05222023', eight digits (Baltimore City's SALEDATE)
                    dd-mon-yyyy  '22-DEC-1999' (York County PA's SALEDT)
                    mm-dd-yyyy   '08-02-2019' (Newton County GA's SaleDate)
                    dd-mon-yy    '31-MAY-07' (Onslow County NC's SALEDATE; an Oracle default):
                                 the century by century_pivot when the config sets one, else
                                 20YY, or 19YY when 20YY is later than today (a past sale)
                    mon d yyyy   'May 15 2017 12:00AM' (SQL Server's default date text)
                    us text      yyyymmdd, yyyy-m-d (or /), m/d/yyyy or m-d-yyyy, dd-mon-yy when
                                 century_pivot is set: one layer compiled from many counties
                                 that each spell the date their own way (NC OneMap)
  century_pivot   P, for two-digit years: YY < P is 20YY, YY >= P is 19YY. Fixed per config,
                  never chosen per row (the rule equity.adapters.state_parcels uses for mmddyy)
  date_parts      {name: {century, year, month, day}}: a date the source splits over number
                  columns, joined into a new ISO date field (century is optional: 19 and 83
                  read 1983; a blank, zero or impossible part gives no date). The source must
                  be read whole
  first_of        {name: [field, ...]}: a new field holding the first of these fields that is
                  not blank, e.g. a sale date the source moved to another column
  rewrite         {field: {pattern, replace}}: a regex substitution on the field's text
                  (re.sub, applied once), e.g. a SPAN published without its dashes
                  ('78625010932' -> '786-250-10932') so the id matches the owner layer. A list
                  of them is applied in order (one adds zeros, the next cuts to width)
  sales_per_row   {count: N, fields: {NAME: 'SOLD_{n}', ...}}: a parcel row that carries its last
                  N sales side by side is read as up to N rows, NAME filled from the n-th
                  column (n from 1), every other column kept. date_field must be one of the
                  NAMEs and partition none or oid (the date is no column of the layer, so there
                  is no window); a slot without a date, dated before first_year or after the day
                  it was read, gives no row

Rows are otherwise exactly LienAdapter rows: one instrument per uid (grantor and grantee as
parties, the price as consideration), linked to the parcel the row names.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched
from equity.adapters.liens import (
    FILE_APIS,
    LienAdapter,
    LienConfig,
    LienConfigError,
    _date,
    load_lien_config,
)
from equity.adapters.liens import us_date as _us_date
from equity.config import CONFIG_DIR

DEEDS_DIR = CONFIG_DIR / "deeds"
WHOLE_ONLY_FORMATS = ("mmddyyyy", "mm-dd-yyyy", "dd-mon-yyyy", "dd-mon-yy", "mon d yyyy",
                      "us text")  # fmt: skip
DATE_FORMATS = ("ymd", "mdy", *WHOLE_ONLY_FORMATS)  # whole only: no year window is written
YMD = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})(?:\.0+)?\s*$")
MMDDYYYY = re.compile(r"^\s*(\d{2})(\d{2})(\d{4})\s*$")
MM_DD_YYYY = re.compile(r"^\s*(\d{1,2})-(\d{1,2})-(\d{4})\s*$")
ISO_TEXT = re.compile(r"^\s*(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ].*)?$")
DD_MON_YYYY = re.compile(r"^\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*$")
DD_MON_YY = re.compile(r"^\s*(\d{1,2})-([A-Za-z]{3})-(\d{2})\s*$")
MON_D_YYYY = re.compile(r"^\s*([A-Za-z]{3})\s+(\d{1,2})\s+(\d{4})(?:\s+\S+)?\s*$")
M_D_YY = re.compile(r"^\s*(\d{1,2})([-/])(\d{1,2})\2(\d{2})\s*$")
FIRST_YEAR = 1700  # 'us text' columns are typed by hand: '12/1/0072' and '00080422' are not dates
MONTHS = {m: i + 1 for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL",
                                          "AUG", "SEP", "OCT", "NOV", "DEC"))}  # fmt: skip


def _rewrites(spec: Any) -> list[tuple[str, Any]]:
    """The config's rewrite steps as (field, step), a field's list of steps in order."""
    return [(field, step) for field, steps in (spec or {}).items()
            for step in (steps if isinstance(steps, list) else [steps])]  # fmt: skip


def ymd_date(value: Any) -> str | None:
    """20150121 (number or text) -> '2015-01-21'; anything else -> None."""
    if value is None or isinstance(value, bool):
        return None
    m = YMD.match(str(value))
    if not m or not ("01" <= m.group(2) <= "12" and "01" <= m.group(3) <= "31"):
        return None
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def mdy_date(value: Any) -> str | None:
    """'7/2/2012 12:00:00 AM' or '7/2/2012' -> '2012-07-02'; anything else -> None."""
    if value is None:
        return None
    return _us_date(str(value).strip().split(" ")[0])


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def _us_text(text: str, pivot: int) -> str | None:
    m = ISO_TEXT.match(text)
    if m:
        return _iso(m.group(1), int(m.group(2)), m.group(3))
    m = M_D_YY.match(text)
    if m:
        year = int(m.group(4)) + (2000 if int(m.group(4)) < pivot else 1900)
        return _iso(str(year), int(m.group(1)), m.group(3)) if pivot else None
    return (ymd_date(text) or mdy_date(text) or text_date(text, "mm-dd-yyyy")
            or (text_date(text, "dd-mon-yy", pivot) if pivot else None))  # fmt: skip


def text_date(value: Any, fmt: str, pivot: int = 0) -> str | None:
    """A read-whole format's text as an ISO date: '05222023' (mmddyyyy), '22-DEC-1999'
    (dd-mon-yyyy), '08-02-2019' (mm-dd-yyyy), '30-SEP-26' (dd-mon-yy: with a pivot YY < pivot
    is 20YY, else 19YY; without one never read as a later day than today),
    'May 15 2017 12:00AM' (mon d yyyy), or any mix of
    yyyymmdd, yyyy-m-d, m/d/yyyy and m-d-yyyy (us text; with a century pivot also dd-mon-yy,
    m/d/yy and m-d-yy, and never a year before 1700); anything else (blank, '00000000', another
    form) -> None."""
    text = "" if value is None or isinstance(value, bool) else str(value)
    if fmt == "us text":  # one layer, many counties, each with its own spelling
        found = _us_text(text, pivot)
        return found if found and int(found[:4]) >= FIRST_YEAR else None
    if fmt == "mmddyyyy":
        m = MMDDYYYY.match(text)
        return _iso(m.group(3), int(m.group(1)), m.group(2)) if m else None
    if fmt == "mm-dd-yyyy":
        m = MM_DD_YYYY.match(text)
        return _iso(m.group(3), int(m.group(1)), m.group(2)) if m else None
    if fmt == "dd-mon-yy":
        m = DD_MON_YY.match(text)
        month = MONTHS.get(m.group(2).upper()) if m else None
        if not m or not month:
            return None
        if pivot:
            century = 20 if int(m.group(3)) < pivot else 19
            return _iso(f"{century}{m.group(3)}", month, m.group(1))
        past = _iso(f"20{m.group(3)}", month, m.group(1))
        if past and past <= datetime.now(UTC).date().isoformat():
            return past
        return _iso(f"19{m.group(3)}", month, m.group(1))
    m = (DD_MON_YYYY if fmt == "dd-mon-yyyy" else MON_D_YYYY).match(text)
    if not m:
        return None
    day, mon = (m.group(1), m.group(2)) if fmt == "dd-mon-yyyy" else (m.group(2), m.group(1))
    month = MONTHS.get(mon.upper())
    return _iso(m.group(3), month, day) if month else None


def parts_date(row: Mapping[str, Any], spec: Mapping[str, str]) -> str | None:
    """{SALE_CENTU: 19, SALE_YEAR: 83, SALE_MTH: 7, SALE_DAY: 1} -> '1983-07-01'; None when a
    part is missing, not a number, or the parts are no date."""
    n = {}
    for part, field in spec.items():
        m = re.fullmatch(r"\s*(\d{1,4})(?:\.0+)?\s*", str(row.get(field)))
        if not m:
            return None
        n[part] = int(m.group(1))
    year = n["century"] * 100 + n["year"] if "century" in n else n["year"]
    if ("century" in n and n["year"] > 99) or not 1000 <= year <= 9999:
        return None
    return _iso(str(year), n["month"], str(n["day"]))


def load_deed_config(path: Path) -> LienConfig:
    cfg = load_lien_config(path)
    formats = cfg.get("date_format") or {}
    bad = {k: v for k, v in formats.items() if v not in DATE_FORMATS}
    if bad:
        raise LienConfigError(f"{path.name}: date_format must be one of {DATE_FORMATS}: {bad}")
    pivot = cfg.get("century_pivot")
    if pivot is not None and not (isinstance(pivot, int) and 0 < pivot < 100):
        raise LienConfigError(f"{path.name}: century_pivot must be a year from 1 to 99")
    api, partition = cfg.get("api", "socrata"), cfg.get("partition", "year")
    windowed = api in ("socrata", "arcgis") and partition == "year"
    # A file, a single partition or partition none is read whole: no window on the raw date.
    whole = api in FILE_APIS or bool(cfg.get("single_partition")) or partition in ("none", "oid")
    if formats.get(cfg["date_field"]) == "mdy" and not (windowed or whole):
        raise LienConfigError(f"{path.name}: mdy date windows need api socrata or arcgis, year")
    if formats.get(cfg["date_field"]) in WHOLE_ONLY_FORMATS and not whole:
        fmt = formats[cfg["date_field"]]
        raise LienConfigError(
            f"{path.name}: date_format {fmt} has no year window: read the source whole "
            "(partition oid or none)"
        )
    for field, spec in (cfg.get("date_parts") or {}).items():
        if not isinstance(spec, Mapping) or set(spec) - {"century"} != {"year", "month", "day"}:
            raise LienConfigError(f"{path.name}: date_parts {field} needs year, month and day")
        if not whole:
            raise LienConfigError(f"{path.name}: date_parts {field}: read the source whole")
    for name, fields in (cfg.get("first_of") or {}).items():
        if not isinstance(fields, list) or len(fields) < 2:
            raise LienConfigError(f"{path.name}: first_of {name} needs two or more fields")
    for field, spec in _rewrites(cfg.get("rewrite")):
        if not isinstance(spec, Mapping) or "pattern" not in spec or "replace" not in spec:
            raise LienConfigError(f"{path.name}: rewrite {field} needs pattern and replace")
        re.compile(str(spec["pattern"]))
    slots = cfg.get("sales_per_row")
    if slots is not None:
        fields = slots.get("fields") or {}
        if not (isinstance(slots.get("count"), int) and slots["count"] > 1) or not all(
            "{n}" in str(v) for v in fields.values()
        ):
            raise LienConfigError(f"{path.name}: sales_per_row needs count above 1 and a {{n}} "
                                  "in every field")  # fmt: skip
        if cfg["date_field"] not in fields or not whole:
            raise LienConfigError(f"{path.name}: sales_per_row must hold the date_field and be "
                                  "read whole (partition oid or none)")  # fmt: skip
        # The raw columns behind a name are masked in fixtures like the name itself.
        named = [str(fields[f]).format(n=n) for f in cfg.pii_fields if f in fields
                 for n in range(1, slots["count"] + 1)]  # fmt: skip
        cfg = LienConfig({**cfg.data, "extra_pii": [*(cfg.get("extra_pii") or []), *named]})
    return cfg


class DeedAdapter(LienAdapter):
    """A LienAdapter whose rows get the config's date_format and rewrite applied first."""

    def where(self, params: Mapping[str, str]) -> str:
        f = self.config["date_field"]
        fmt = (self.config.get("date_format") or {}).get(f)
        if fmt is None or "from" not in params:
            return super().where(params)
        clauses = [f"({self.config['where']})"] if self.config.get("where") else []
        if fmt == "ymd":
            lo, hi = (str(int(params[k].replace("-", ""))) for k in ("from", "to"))
            if self.config.get("date_is_text"):  # yyyymmdd text compares as text
                lo, hi = f"'{lo}'", f"'{hi}'"
            clauses.append(f"{f} >= {lo} AND {f} < {hi}")
        else:  # mdy text: one calendar year per partition
            year = params["from"][:4]
            clauses.append(f"({f} LIKE '%/{year} %' OR {f} LIKE '%/{year}')")
        return " AND ".join(clauses)

    def _possible_date(self, day: date, retrieved: date) -> bool:
        """A deed dated after the day it was read is a typing error at the source ('2/12/2037'):
        no date, so no row, as in state_parcels. Kept, it would read as a transfer made after
        any debt."""
        return self.config.get("doc_type") != "DEED" or day <= retrieved

    def _raw_rows(self, fetched: Fetched) -> Iterator[Mapping[str, Any]]:
        slots = self.config.get("sales_per_row")
        if not slots:
            yield from super()._raw_rows(fetched)
            return
        columns = [{name: str(col).format(n=n) for name, col in slots["fields"].items()}
                   for n in range(1, slots["count"] + 1)]  # fmt: skip
        since = int(self.config.get("first_year", 0))  # a source's 1900-01-01 is no date
        numbered = {col for slot in columns for col in slot.values()}
        for row in json.loads(fetched.content).get("rows") or []:
            parcel = {k: v for k, v in row.items() if k not in numbered}
            for slot in columns:
                sale = {**parcel, **{name: row.get(col) for name, col in slot.items()}}
                # A sale dated after the day it was read is a typing error at the source; kept,
                # it would read as a transfer made after any debt.
                sold = _date(self._derive(sale).get(self.config["date_field"]))
                if sold and since <= sold.year and sold <= fetched.retrieved_at.date():
                    yield sale

    def _derive(self, row: Mapping[str, Any]) -> Mapping[str, Any]:
        out = dict(row)
        pivot = int(self.config.get("century_pivot", 0))
        for field, fmt in (self.config.get("date_format") or {}).items():
            value = row.get(field)
            out[field] = (ymd_date(value) if fmt == "ymd" else mdy_date(value) if fmt == "mdy"
                          else text_date(value, fmt, pivot))  # fmt: skip
        for field, spec in (self.config.get("date_parts") or {}).items():
            out[field] = parts_date(row, spec)
        for name, fields in (self.config.get("first_of") or {}).items():
            out[name] = next((row[f] for f in fields if str(row.get(f) or "").strip()), None)
        for field, spec in _rewrites(self.config.get("rewrite")):
            value = out.get(field)
            if value is not None:
                text = str(value).strip()
                out[field] = re.sub(str(spec["pattern"]), str(spec["replace"]), text, count=1)
        return super()._derive(out)


def deed_adapter_for(cfg: LienConfig) -> type[DeedAdapter]:
    sid = cfg["source_id"]
    return type("Deeds_" + sid.replace(".", "_"), (DeedAdapter,),
                {"config": cfg, "source_id": sid, "pii_fields": cfg.pii_fields,
                 "__module__": __name__})  # fmt: skip


def all_deed_adapters(directory: Path = DEEDS_DIR) -> list[type[DeedAdapter]]:
    return [deed_adapter_for(load_deed_config(p)) for p in sorted(directory.glob("*.yaml"))]
