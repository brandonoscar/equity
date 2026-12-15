"""Eviction filing counts by county and month from the Legal Services Corporation's Civil Court
Data Initiative Eviction Tracker (bulk CSV, free, no login, CC0).

LSC collects residential eviction filings from state and local court records and publishes
monthly counts per county (1,464 counties in 34 states and territories, January 2016 to
September 2025 on 2026-12-11): https://civilcourtdata.lsc.gov/downloads/
monthly_county_data_download.csv, columns fips, name, date, filings_count,
percent_of_historical_average, renter_occupied_housing_units, poverty_rate. The tracker's page
data (page-data/data/eviction/page-data.json) states when the data were last updated
(national.data_last_updated), which is kept as the vintage. lsc.gov/terms-use: "Unless
otherwise noted, data on the Site is available with a Creative Commons Public Domain
Dedication CC0 1.0 Universal license." No robots.txt (404).

Only filings_count is loaded (area_fact measure eviction_filings, one row per county and
month). percent_of_historical_average is LSC's arithmetic on the counts, and the renter
units and poverty rate are LSC's copies of ACS figures of an unstated vintage; the ACS itself
is loaded by us.census.acs5. A filing is a case filed, not an eviction carried out.

fetch([state=39][, limit=N]): state keeps the counties whose FIPS starts with it; limit the
first N rows (fixtures). The fetched content is JSON: the CSV's URL, the update date, its
header and its rows as published.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import area_fact, month_period, number
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json

HOST = "https://civilcourtdata.lsc.gov"
CSV_URL = f"{HOST}/downloads/monthly_county_data_download.csv"
PAGE_DATA = f"{HOST}/page-data/data/eviction/page-data.json"
COLUMNS = ("fips", "name", "date", "filings_count")
_MONTH = re.compile(r"(\d{4})-(\d{2})-01\b")


class LscError(RuntimeError):
    pass


def last_updated(page_data: bytes) -> str:
    """national.data_last_updated (YYYY-MM-DD) from the tracker's Gatsby page data."""
    data = json.loads(page_data)
    found = ((data.get("result") or {}).get("data") or {}).get("national") or {}
    stamp = str(found.get("data_last_updated") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        raise LscError("the tracker's page data states no data_last_updated date")
    return stamp


class LscEvictions(Adapter):
    source_id: ClassVar[str] = "us.lsc.evictions"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # county counts name nobody

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "area_statistics",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": CSV_URL,
            "terms_url": "https://www.lsc.gov/terms-use",
            "terms_summary": (
                "Legal Services Corporation Civil Court Data Initiative Eviction Tracker, "
                "monthly county filing counts (CSV download), free, no login. LSC terms of use: "
                "data on the site is CC0 1.0 unless otherwise noted; LSC asks for credit "
                "('Civil Court Data Initiative. Legal Services Corporation'). No robots.txt "
                "(404)."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        state = p.get("state")
        if state is not None and not re.fullmatch(r"\d{2}", state):
            raise ValueError(f"{self.source_id}: state must be a 2-digit FIPS code")
        limit = int(p["limit"]) if p.get("limit") else None
        meta = self.client.get(PAGE_DATA)
        if meta.status != 200:
            raise LscError(f"{self.source_id}: page data HTTP {meta.status}")
        updated = last_updated(meta.content)
        resp = self.client.get(CSV_URL)
        if resp.status != 200:
            raise LscError(f"{self.source_id}: HTTP {resp.status} for {CSV_URL}")
        reader = csv.reader(io.StringIO(resp.content.decode("utf-8-sig")))
        header = next(reader, [])
        missing = [c for c in COLUMNS if c not in header]
        if missing:
            raise LscError(f"{self.source_id}: CSV header lacks {missing}: {header}")
        rows = [r for r in reader if r and (state is None or r[header.index("fips")]
                                            .zfill(5).startswith(state))]  # fmt: skip
        if limit is not None:
            rows = rows[:limit]
        body = {"url": CSV_URL, "data_last_updated": updated, "header": header, "rows": rows}
        return Fetched(self.source_id, CSV_URL, resp.retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        header: list[str] = list(data["header"])
        vintage = f"lsc_{data['data_last_updated']}"
        seen: set[str] = set()
        for row in data.get("rows") or []:
            r = dict(zip(header, row, strict=False))
            fips = str(r.get("fips") or "").strip().zfill(5)
            m = _MONTH.match(str(r.get("date") or "").strip())
            count = number(r.get("filings_count"))
            if not (re.fullmatch(r"\d{5}", fips) and m) or count is None:
                continue
            key = f"{fips}:{m.group(1)}-{m.group(2)}"
            if key in seen:
                continue
            seen.add(key)
            start, end = month_period(int(m.group(1)), int(m.group(2)))
            ctx = RecordContext(fetched, fips, key, "eviction_county_month", r)
            yield ctx.source_record()
            yield area_fact(ctx, geo_type="county", geoid=fips,
                            geo_name=(str(r.get("name") or "").strip() or None),
                            measure="eviction_filings", unit="count", period_start=start,
                            period_end=end, vintage=vintage, dataset="lsc_eviction_tracker",
                            variable="filings_count", value=count)  # fmt: skip

    def health(self) -> HealthReport:
        meta = self.client.get(PAGE_DATA)
        ok = meta.status == 200
        detail = f"page data HTTP {meta.status}"
        if ok:
            detail += f"; data_last_updated {last_updated(meta.content)}"
        return HealthReport(self.source_id, ok, datetime.now(UTC), detail)
