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
                  Three more text forms have no year window, so a source using one on its
                  date_field must be read whole (partition oid or none, a file api):
                    mmddyyyy     '05222023', eight digits (Baltimore City's SALEDATE)
                    dd-mon-yyyy  '22-DEC-1999' (York County PA's SALEDT)
                    mon d yyyy   'May 15 2017 12:00AM' (SQL Server's default date text)
  rewrite         {field: {pattern, replace}}: a regex substitution on the field's text
                  (re.sub, applied once), e.g. a SPAN published without its dashes
                  ('78625010932' -> '786-250-10932') so the id matches the owner layer
  book_search     {books, date_from}: url is a SvelteKit form page that searches one parcel
                  book at a time (Mohave County AZ's affidavit of value search). One POST and
                  one partition per book, sales from date_from (M/D/YYYY) to the fetch date.
                  A deed's own lot and its associated lots are joined with ';' in `parcels`

Rows are otherwise exactly LienAdapter rows: one instrument per uid (grantor and grantee as
parties, the price as consideration), linked to the parcel the row names.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.liens import (
    FILE_APIS,
    LienAdapter,
    LienConfig,
    LienConfigError,
    load_lien_config,
)
from equity.adapters.liens import us_date as _us_date
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR

DEEDS_DIR = CONFIG_DIR / "deeds"
DATE_FORMATS = ("ymd", "mdy", "mmddyyyy", "dd-mon-yyyy", "mon d yyyy")
WHOLE_ONLY_FORMATS = ("mmddyyyy", "dd-mon-yyyy", "mon d yyyy")  # no year window is written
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


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def text_date(value: Any, fmt: str) -> str | None:
    """A read-whole format's text as an ISO date: '05222023' (mmddyyyy), '22-DEC-1999'
    (dd-mon-yyyy), 'May 15 2017 12:00AM' (mon d yyyy); anything else (blank, '00000000',
    another form) -> None."""
    text = "" if value is None or isinstance(value, bool) else str(value)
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
            out[field] = (ymd_date(value) if fmt == "ymd" else mdy_date(value) if fmt == "mdy"
                          else text_date(value, fmt))  # fmt: skip
        for field, spec in (self.config.get("rewrite") or {}).items():
            value = row.get(field)
            if value is not None:
                text = str(value).strip()
                out[field] = re.sub(str(spec["pattern"]), str(spec["replace"]), text, count=1)
        return super()._derive(out)


def book_search_rows(content: bytes) -> list[dict[str, Any]]:
    """The sales in a SvelteKit action result: `data` is a JSON list whose items point at each
    other by index ([{success, results}, true, [3, ...], {saleParcel: 4, ...}, ...])."""
    body = json.loads(content)
    if body.get("type") != "success":
        raise LienConfigError(f"book search answered {body.get('type')!r}")
    flat = json.loads(body["data"])
    rows = []
    for i in flat[flat[0]["results"]]:
        row = {k: flat[v] for k, v in flat[i].items()}
        lots = [row["saleParcel"], *(flat[j] for j in row.pop("associatedParcels") or [])]
        rows.append({**row, "parcels": ";".join(dict.fromkeys(str(x) for x in lots if x))})
    return rows


class BookSearchAdapter(DeedAdapter):
    """Config book_search: one form post per parcel book."""

    def partitions(self) -> Iterator[dict[str, str]]:
        for book in self.config["book_search"]["books"]:
            yield {"book": str(book)}

    def fetch(self, request: FetchRequest) -> Fetched:
        spec, url = self.config["book_search"], str(self.config["url"])
        book = str(request.params.get("book") or spec["books"][0])
        form = {"search_type": "Book Search", "book": book, "property_type_code": "0",
                "date_from": str(spec["date_from"]),
                "date_to": f"{datetime.now(UTC):%m/%d/%Y}"}  # fmt: skip
        site = urllib.parse.urlsplit(url)
        resp = self.client.post_bytes(
            url + "?/search",
            urllib.parse.urlencode(form).encode(),
            {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
             "Origin": f"{site.scheme}://{site.netloc}", "x-sveltekit-action": "true"},
        )  # fmt: skip
        if resp.status != 200:
            raise LienConfigError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        rows = book_search_rows(resp.content)
        limit = request.params.get("limit")
        body = canonical_json({"url": url, "book": book,
                               "rows": rows[: int(limit)] if limit else rows})  # fmt: skip
        return Fetched(self.source_id, url, resp.retrieved_at, 200, body, "application/json")


def deed_adapter_for(cfg: LienConfig) -> type[DeedAdapter]:
    sid = cfg["source_id"]
    base = BookSearchAdapter if cfg.get("book_search") else DeedAdapter
    return type("Deeds_" + sid.replace(".", "_"), (base,),
                {"config": cfg, "source_id": sid, "pii_fields": cfg.pii_fields,
                 "__module__": __name__})  # fmt: skip


def all_deed_adapters(directory: Path = DEEDS_DIR) -> list[type[DeedAdapter]]:
    return [deed_adapter_for(load_deed_config(p)) for p in sorted(directory.glob("*.yaml"))]
