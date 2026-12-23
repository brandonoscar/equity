"""Deed and sales files whose dates or parcel ids need a small rewrite before they read like a
config/liens source: one YAML per source in config/deeds/, with every config/liens key (see
equity.adapters.liens) plus:

  date_format     {field: ymd | mdy | mmddyyyy | dd-mon-yyyy | mon d yyyy}: ymd is a
                  yyyymmdd number or text (20150121), mdy a 'M/D/YYYY[ h:mm:ss AM]' text;
                  the field is rewritten to an ISO date before the row is read. When the
                  date_field has a format the year windows are queried on the raw value:
                  ymd as numbers (field >= 20150101 AND field < 20160101, arcgis and
                  socrata; quoted when date_is_text is true), mdy as text (field LIKE
                  '%/2015 %' OR field LIKE '%/2015', socrata or arcgis; partition must be
                  year). An mdy date in a source read whole (a file api,
                  single_partition, partition none or oid) needs no window and any api works.
                  More forms have no year window, so a source using one on its
                  date_field must be read whole (partition oid or none, a file api):
                    mmddyyyy     '05222023', eight digits (Baltimore City's SALEDATE)
                    dd-mon-yyyy  '22-DEC-1999' (York County PA's SALEDT)
                    mon d yyyy   'May 15 2017 12:00AM' (SQL Server's default date text)
                    js           'Mon Jan 05 2026 18:00:00 GMT-0600 (Central Standard Time)'
                                 (a JavaScript date's text: midnight UTC of the day meant,
                                 printed in local time, so the day is read in UTC)
                    mmddyy       '112024' (Pennington County SD): 19yy when 20yy has not come
                                 yet; otherwise 20yy only when the document number named in
                                 century_field starts with that year, else no date
                    epoch_ms     milliseconds since 1970, every value: the plain reader skips
                                 numbers under 10**11 (1966-11-01 to 1973-03-03), which other
                                 layers use for things that are not dates
                    m/d/yy       '11/03/17': 20yy, or 19yy when that is over a year away
  century_field   {field: number field}: for mmddyy, the document number whose first four
                  digits are the recording year (202413302)
  rewrite         {field: {pattern, replace}}: a regex substitution on the field's text
                  (re.sub, applied once), e.g. a SPAN published without its dashes
                  ('78625010932' -> '786-250-10932') so the id matches the owner layer
                  With from: another field, the named field is new and that one is kept: it
                  holds the substituted text, or nothing when the pattern does not match
                  ('123 WD 45' -> 'WD', the document code of a book-and-page text)
  price_needs_year  a sale number field that starts with the sale's two-digit year ('24-0431'):
                  the consideration is read only when that is the year of date_field, so a
                  price left from an earlier sale is not put on a later deed (First District
                  counties, SD); the row's own price stays in the source record

Rows are otherwise exactly LienAdapter rows: one instrument per uid (grantor and grantee as
parties, the price as consideration), linked to the parcel the row names.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from equity.adapters.liens import (
    FILE_APIS,
    LienAdapter,
    LienConfig,
    LienConfigError,
    _date,
    load_lien_config,
    us_short_date,
)
from equity.adapters.liens import us_date as _us_date
from equity.config import CONFIG_DIR

DEEDS_DIR = CONFIG_DIR / "deeds"
DATE_FORMATS = ("ymd", "mdy", "mmddyyyy", "dd-mon-yyyy", "mon d yyyy", "js", "mmddyy",
                "epoch_ms", "m/d/yy")  # fmt: skip
WHOLE_ONLY_FORMATS = (
    "mmddyyyy",
    "dd-mon-yyyy",
    "mon d yyyy",
    "js",
    "mmddyy",
    "epoch_ms",
    "m/d/yy",
)  # no year window is written
YMD = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})(?:\.0+)?\s*$")
MMDDYYYY = re.compile(r"^\s*(\d{2})(\d{2})(\d{4})\s*$")
DD_MON_YYYY = re.compile(r"^\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*$")
MON_D_YYYY = re.compile(r"^\s*([A-Za-z]{3})\s+(\d{1,2})\s+(\d{4})(?:\s+\S+)?\s*$")
MONTHS = {m: i + 1 for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL",
                                          "AUG", "SEP", "OCT", "NOV", "DEC"))}  # fmt: skip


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


def mmddyy_date(value: Any, number: Any, today: date) -> str | None:
    """'112267' -> '1967-11-22'; '112024' with document number 202413302 -> '2024-11-20'. A
    two-digit year that could be 19yy or 20yy, with no number that settles it, is no date."""
    m = re.fullmatch(r"\s*(\d{2})(\d{2})(\d{2})\s*", str(value or ""))
    if not m:
        return None
    month, day, yy = m.groups()
    if int(yy) > today.year % 100:
        return _iso(f"19{yy}", int(month), day) if 1 <= int(month) <= 12 else None
    if not str(number or "").startswith(f"20{yy}") or not 1 <= int(month) <= 12:
        return None
    return _iso(f"20{yy}", int(month), day)


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def text_date(value: Any, fmt: str) -> str | None:
    """A read-whole format's text as an ISO date: '05222023' (mmddyyyy), '22-DEC-1999'
    (dd-mon-yyyy), 'May 15 2017 12:00AM' (mon d yyyy), a JavaScript date (js),
    milliseconds since 1970 (epoch_ms), '11/03/17' (m/d/yy); anything
    else (blank, another form) -> None."""
    text = "" if value is None or isinstance(value, bool) else str(value)
    if fmt == "epoch_ms":
        if not re.fullmatch(r"-?[0-9]+(\.0+)?", text):
            return None
        try:
            return (
                (datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=float(text)))
                .date()
                .isoformat()
            )
        except OverflowError:
            return None
    if fmt == "m/d/yy":
        return us_short_date(text, datetime.now(UTC).date())
    if fmt == "js":
        try:
            at = datetime.strptime(text.split(" (")[0].strip(), "%a %b %d %Y %H:%M:%S GMT%z")
        except ValueError:
            return None
        return at.astimezone(UTC).date().isoformat()
    if fmt == "mmddyyyy":
        m = MMDDYYYY.match(text)
        return _iso(m.group(3), int(m.group(1)), m.group(2)) if m else None
    m = (DD_MON_YYYY if fmt == "dd-mon-yyyy" else MON_D_YYYY).match(text)
    if not m:
        return None
    day, mon = (m.group(1), m.group(2)) if fmt == "dd-mon-yyyy" else (m.group(2), m.group(1))
    month = MONTHS.get(mon.upper())
    return _iso(m.group(3), month, day) if month else None


def load_deed_config(path: Path) -> LienConfig:
    cfg = load_lien_config(path)
    formats = cfg.get("date_format") or {}
    bad = {k: v for k, v in formats.items() if v not in DATE_FORMATS}
    if bad:
        raise LienConfigError(f"{path.name}: date_format must be one of {DATE_FORMATS}: {bad}")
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
    for field, spec in (cfg.get("rewrite") or {}).items():
        if not isinstance(spec, Mapping) or "pattern" not in spec or "replace" not in spec:
            raise LienConfigError(f"{path.name}: rewrite {field} needs pattern and replace")
        re.compile(str(spec["pattern"]))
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

    def _derive(self, row: Mapping[str, Any]) -> Mapping[str, Any]:
        out = dict(row)
        for field, fmt in (self.config.get("date_format") or {}).items():
            value = row.get(field)
            if fmt == "mmddyy":
                number = row.get((self.config.get("century_field") or {}).get(field, ""))
                out[field] = mmddyy_date(value, number, datetime.now(UTC).date())
                continue
            out[field] = (ymd_date(value) if fmt == "ymd" else mdy_date(value) if fmt == "mdy"
                          else text_date(value, fmt))  # fmt: skip
        for field, spec in (self.config.get("rewrite") or {}).items():
            value = row.get(spec.get("from", field))
            if value is not None:
                text = str(value).strip()
                new, hits = re.subn(str(spec["pattern"]), str(spec["replace"]), text, count=1)
                out[field] = new if hits or "from" not in spec else None
        done = super()._derive(out)
        if number := self.config.get("price_needs_year"):
            when = _date(done.get(self.config["date_field"]))
            if when is None or not str(done.get(number) or "").startswith(f"{when:%y}-"):
                done = {**done, str(self.config["consideration"]): None}
        return done


def deed_adapter_for(cfg: LienConfig) -> type[DeedAdapter]:
    sid = cfg["source_id"]
    return type("Deeds_" + sid.replace(".", "_"), (DeedAdapter,),
                {"config": cfg, "source_id": sid, "pii_fields": cfg.pii_fields,
                 "append_polls": bool(cfg.get("append_polls")),
                 "__module__": __name__})  # fmt: skip


def all_deed_adapters(directory: Path = DEEDS_DIR) -> list[type[DeedAdapter]]:
    return [deed_adapter_for(load_deed_config(p)) for p in sorted(directory.glob("*.yaml"))]
