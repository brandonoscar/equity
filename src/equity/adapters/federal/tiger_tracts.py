"""Census tract boundaries from the Census Bureau's TIGER/Line shapefiles, one state per fetch
(bulk, free, no key), so parcel points can be placed in a tract (equity.area_points).

https://www2.census.gov/geo/tiger/TIGER<year>/TRACT/tl_<year>_<SS>_tract.zip holds one
state's tracts as a shapefile in NAD83 geographic coordinates (EPSG:4269), full resolution
(not the generalized cartographic boundary files, which are clipped to the shoreline). TIGER
2024 tracts are the 2020 census tracts the ACS 2020-2024 estimates are published for
(Connecticut's follow its planning regions, as the ACS does).

fetch(state=39[, county=163][, limit=N]) reads the zip's directory with one suffix Range
request and only the .shp, .dbf and .prj (adapters/remote_zip.py), and the shapefile in plain
Python (adapters/shapefile.py, adapters/dbf.py). The fetched content is JSON: the file name,
URL, the members' CRC-32 and sizes, the .prj text and per tract its attributes as the .dbf
gives them and its rings in lon/lat rounded to 6 decimals. county keeps one county's tracts;
limit the first N tracts (fixtures).

normalize() writes one area_boundary row per tract (geo_type tract, geoid the 11-digit
GEOID, vintage tiger<year>), with ALAND / AWATER (square metres) and INTPTLON / INTPTLAT as
published. A .prj that is not geographic NAD83 or WGS84 loads nothing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import boundary_columns, number
from equity.adapters.federal.fema_nfhl import datum_of, layer_features
from equity.adapters.http import RangeClient
from equity.adapters.remote_zip import Fetcher, member_table, read_members
from equity.adapters.rows import RecordContext, canonical_json

YEAR = 2024
BASE = "https://www2.census.gov/geo/tiger/TIGER{year}/TRACT/"
FILE = "tl_{year}_{state}_tract.zip"


class TigerError(RuntimeError):
    pass


def url_for(state: str, year: int = YEAR) -> str:
    return BASE.format(year=year) + FILE.format(year=year, state=state)


class TigerTracts(Adapter):
    source_id: ClassVar[str] = "us.census.tiger_tracts"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # tract polygons name nobody

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "boundary",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": BASE.format(year=YEAR),
            "terms_url": "https://www.census.gov/programs-surveys/geography/guidance/tiger-data-products-guide.html",
            "terms_summary": (
                "U.S. Census Bureau TIGER/Line shapefiles (census tracts), one zip per state, "
                "free, no login or key. U.S. government work (17 U.S.C. 105, public domain). "
                "www2.census.gov robots.txt names only specific crawlers. Read with Range "
                "requests for the .shp, .dbf and .prj members."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        from equity.geo import counties

        for st in sorted({c.state_fips for c in counties()}):
            yield {"state": st}

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        state = str(p.get("state") or "")
        county = p.get("county")
        if not re.fullmatch(r"\d{2}", state):
            raise ValueError(f"{self.source_id}: state must be a 2-digit FIPS code")
        if county is not None and not re.fullmatch(r"\d{3}", county):
            raise ValueError(f"{self.source_id}: county must be the 3-digit county code")
        year = int(p.get("year") or YEAR)
        limit = int(p["limit"]) if p.get("limit") else None
        url = url_for(state, year)
        stem = FILE.format(year=year, state=state)[: -len(".zip")]
        names = [f"{stem}.{ext}" for ext in ("shp", "dbf", "prj")]
        retrieved_at = datetime.now(UTC)
        directory, members = read_members(Fetcher(self.client, url), names)
        shp, dbf = members.get(f"{stem}.shp"), members.get(f"{stem}.dbf")
        if shp is None or dbf is None:
            raise TigerError(f"{self.source_id}: {url} has no {stem}.shp / .dbf")
        feats = layer_features(shp, dbf)
        if county is not None:
            feats = [f for f in feats if (f["attributes"].get("COUNTYFP") or "") == county]
        if limit is not None:
            feats = feats[:limit]
        body = {
            "file": url.rsplit("/", 1)[-1],
            "url": url,
            "year": year,
            "members": member_table(directory, members),
            "prj": members.get(f"{stem}.prj", b"").decode("latin-1").strip(),
            "features": feats,
        }
        return Fetched(self.source_id, url, retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        datum = datum_of(str(data.get("prj") or ""))
        if datum is None:
            return
        vintage = f"tiger{int(data['year'])}"
        seen: set[str] = set()
        for f in sorted(data.get("features") or [], key=lambda f: int(f["record"])):
            a = f.get("attributes") or {}
            geoid = str(a.get("GEOID") or "").strip()
            rings = [r for r in f.get("rings") or [] if len(r) >= 3]
            if not re.fullmatch(r"\d{11}", geoid) or geoid in seen or not rings:
                continue
            seen.add(geoid)
            ctx = RecordContext(fetched, geoid[:5], f"{vintage}:{geoid}", "tract", f)
            yield ctx.source_record()
            yield ctx.fact(
                "area_boundary", geo_type="tract", geoid=geoid,
                geo_name=(str(a.get("NAMELSAD") or "").strip() or None), vintage=vintage,
                land_m2=number(a.get("ALAND")), water_m2=number(a.get("AWATER")),
                intpt_lon=number(a.get("INTPTLON")), intpt_lat=number(a.get("INTPTLAT")),
                **boundary_columns(rings, datum),
            )  # fmt: skip

    def health(self) -> HealthReport:
        url = url_for("11")  # the District of Columbia: the smallest file
        resp = self.client.get_tail(url, 22)
        ok = resp.status in (200, 206) and resp.content[:4] == b"PK\x05\x06"
        return HealthReport(self.source_id, ok, datetime.now(UTC),
                            f"HTTP {resp.status} for {url}")  # fmt: skip
