"""The Census Bureau's 2020 census tract to 2010 census tract relationship file (V0040:
tract_relationship), so a list published by 2010 tract (the 2018 Opportunity Zones) can be
read against 2020 tracts (the ACS 2020-2024 estimates, TIGER 2024) with the Bureau's own
overlap areas, not a crosswalk made here.

https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/tab20_tract20_tract10_natl.txt
(18.7 MB, pipe-delimited, UTF-8 with a byte-order mark, dated 2022-01-25): one row per pair
of a 2020 tract and a 2010 tract that share land or water, with GEOID_TRACT_20 / _10,
NAMELSAD, AREALAND / AREAWATER of each whole tract and AREALAND_PART / AREAWATER_PART of the
shared part, in square metres. Record layout:
https://www.census.gov/programs-surveys/geography/technical-documentation/records-layout/2020-comp-record-layout.html

One partition (the whole file); state keeps one state's 2020 tracts and limit the first rows
(fixtures).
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
from equity.adapters.federal.area_rows import number
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json

URL = ("https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/"
       "tab20_tract20_tract10_natl.txt")  # fmt: skip
LAYOUT = ("https://www.census.gov/programs-surveys/geography/technical-documentation/"
          "records-layout/2020-comp-record-layout.html")  # fmt: skip
VINTAGE = "rel2020"
KEEP = ("GEOID_TRACT_20", "NAMELSAD_TRACT_20", "AREALAND_TRACT_20", "AREAWATER_TRACT_20",
        "GEOID_TRACT_10", "NAMELSAD_TRACT_10", "AREALAND_TRACT_10", "AREAWATER_TRACT_10",
        "AREALAND_PART", "AREAWATER_PART")  # fmt: skip


def rel_rows(raw: bytes, state: str | None, limit: int | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="|")
    for r in reader:
        if state and not (r.get("GEOID_TRACT_20") or "").startswith(state):
            continue
        out.append({k: (r.get(k) or "").strip() for k in KEEP})
        if limit is not None and len(out) >= limit:
            break
    return out


class TractRelationship2020(Adapter):
    source_id: ClassVar[str] = "us.census.tract_rel_2020"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # census tracts only

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "boundary",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": URL,
            "terms_url": LAYOUT,
            "terms_summary": (
                "U.S. Census Bureau 2020 census tract to 2010 census tract relationship file "
                "(national, pipe-delimited), free, no login or key. U.S. government work "
                "(17 U.S.C. 105, public domain). www2.census.gov robots.txt names only "
                "specific crawlers."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}  # the whole nation: one 18.7 MB file, read once

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: state (2-digit FIPS of the 2020 tracts); limit (fixtures)."""
        p = request.params
        state = p.get("state")
        if state is not None and not re.fullmatch(r"\d{2}", state):
            raise ValueError(f"{self.source_id}: state must be a 2-digit FIPS code")
        resp = self.client.get(URL)
        if resp.status != 200 or b"GEOID_TRACT_20" not in resp.content[:2000]:
            raise RuntimeError(f"{URL}: HTTP {resp.status}; not the relationship file")
        rows = rel_rows(resp.content, state, int(p["limit"]) if p.get("limit") else None)
        body = {"url": URL, "state": state, "bytes": len(resp.content), "rows": rows}
        return Fetched(self.source_id, URL + (f"#state={state}" if state else ""),
                       resp.retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[tuple[str, str]] = set()
        for r in sorted(json.loads(fetched.content).get("rows") or [], key=canonical_json):
            t20, t10 = r.get("GEOID_TRACT_20", ""), r.get("GEOID_TRACT_10", "")
            if not (re.fullmatch(r"\d{11}", t20) and re.fullmatch(r"\d{11}", t10)):
                continue
            if (t20, t10) in seen:
                continue
            seen.add((t20, t10))
            ctx = RecordContext(fetched, t20[:5], f"{VINTAGE}:{t20}:{t10}", "tract_pair", r)
            yield ctx.source_record()
            yield ctx.fact(
                "tract_relationship", tract_2020=t20, tract_2010=t10,
                name_2020=r.get("NAMELSAD_TRACT_20") or None,
                name_2010=r.get("NAMELSAD_TRACT_10") or None,
                arealand_2020=number(r.get("AREALAND_TRACT_20")),
                areawater_2020=number(r.get("AREAWATER_TRACT_20")),
                arealand_2010=number(r.get("AREALAND_TRACT_10")),
                areawater_2010=number(r.get("AREAWATER_TRACT_10")),
                arealand_part=number(r.get("AREALAND_PART")),
                areawater_part=number(r.get("AREAWATER_PART")),
                relationship_vintage=VINTAGE,
            )  # fmt: skip

    def health(self) -> HealthReport:
        from equity.adapters.http import RangeClient

        client = RangeClient(min_interval_s=1.0, timeout_s=60.0)
        resp = client.get_range(URL, 0, 400)
        ok = resp.status in (200, 206) and b"GEOID_TRACT_20" in resp.content
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"HTTP {resp.status}")
