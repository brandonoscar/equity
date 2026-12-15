"""American Community Survey 5-year estimates by state, county, census tract and ZCTA, from the
Census Bureau's table-based Summary File (bulk, free, no key).

The Census Data API now answers keyless requests with a redirect to its "missing key" page
(2026-12-11), so the estimates are read from the bulk Summary File instead, which needs no key:
one pipe-delimited file per detailed table covering every geography in the nation,
https://www2.census.gov/programs-surveys/acs/summary_file/<year>/table-based-SF/data/5YRData/
acsdt5y<year>-<table>.dat, header `GEO_ID|B25064_E001|B25064_M001|...`. GEO_ID is the full
Census geography id (summary level, components, `US`, the GEOID): `0400000US39` (state),
`0500000US39001` (county), `1400000US39001770100` (tract), `860Z200US43001` (ZCTA).

fetch(table=b25064[, year=2024][, state=39][, limit=N]) streams the table's file and keeps
the rows of the four summary levels above (with state: only that state's state, county and
tract rows; ZCTAs are not nested in states and are left out) and only the estimate and margin
columns of the cells loaded (CELLS). The fetched content is JSON: the file URL, the columns
kept and the rows as published (strings). limit keeps the first N rows of each level
(fixtures).

normalize() writes one area_fact row per geography and cell: the estimate (value) and its
90 percent margin of error (moe) as published. The Summary File prints a code in place of a
number where there is none (-666666666 estimate not computable, -999999999 / -888888888,
-222222222 / -333333333 / -555555555 margin codes; docs/definitions.md): a negative number in
a count, median or margin column is such a code and is stored in value_code / moe_code with
value or moe NULL. An open-ended median is published as its bound (2000001 for a home value of
$2,000,000 or more) with moe_code -333333333; both are kept as given.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar, NamedTuple

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import area_fact
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext, canonical_json

YEAR = 2024  # ACS 2020-2024, released 2025-12; the 2021-2025 release is not out (2026-12-11)
BASE = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/{year}/table-based-SF/data/5YRData/"
)
FILE = "acsdt5y{year}-{table}.dat"
DATASET = "acs5"

# GEO_ID prefix (summary level + components + US) -> geo_type, GEOID length
LEVELS: dict[str, tuple[str, int]] = {
    "0400000US": ("state", 2),
    "0500000US": ("county", 5),
    "1400000US": ("tract", 11),
    "860Z200US": ("zcta", 5),
}


class Cell(NamedTuple):
    number: str  # the table's cell number, e.g. 001
    measure: str
    unit: str


# The cells loaded per table: what the Census Bureau's table shell calls each cell.
CELLS: dict[str, tuple[Cell, ...]] = {
    "b01003": (Cell("001", "population", "count"),),  # Total population
    # Median household income in the past 12 months (in <year> inflation-adjusted dollars)
    "b19013": (Cell("001", "median_household_income", "usd_per_year"),),
    "b25064": (Cell("001", "median_gross_rent", "usd_per_month"),),  # Median gross rent
    "b25077": (Cell("001", "median_home_value", "usd"),),  # Median value, owner-occupied
    "b25035": (Cell("001", "median_year_built", "year"),),  # Median year structure built
    "b25002": (  # Occupancy status (housing units)
        Cell("001", "housing_units", "count"),
        Cell("002", "occupied_units", "count"),
        Cell("003", "vacant_units", "count"),
    ),
    "b25003": (  # Tenure (occupied housing units)
        Cell("002", "owner_occupied_units", "count"),
        Cell("003", "renter_occupied_units", "count"),
    ),
    "b25004": (  # Vacancy status (vacant housing units)
        Cell("002", "vacant_for_rent", "count"),
        Cell("003", "vacant_rented_not_occupied", "count"),
        Cell("004", "vacant_for_sale", "count"),
        Cell("005", "vacant_sold_not_occupied", "count"),
        Cell("006", "vacant_seasonal", "count"),
        Cell("007", "vacant_migrant_workers", "count"),
        Cell("008", "vacant_other", "count"),
    ),
    "b17001": (  # Poverty status in the past 12 months by sex by age
        Cell("001", "poverty_status_determined", "count"),
        Cell("002", "below_poverty_level", "count"),
    ),
}


class AcsError(RuntimeError):
    pass


def url_for(table: str, year: int = YEAR) -> str:
    return BASE.format(year=year) + FILE.format(year=year, table=table)


def level_of(geo_id: str) -> tuple[str, str] | None:
    """('tract', '39001770100') for '1400000US39001770100'; None for other summary levels."""
    spec = LEVELS.get(geo_id[:9])
    if spec is None:
        return None
    geoid = geo_id[9:]
    return (spec[0], geoid) if len(geoid) == spec[1] and geoid.isdigit() else None


def select(content: bytes, table: str, state: str | None = None,
           limit: int | None = None) -> tuple[list[str], list[list[str]]]:  # fmt: skip
    """(columns kept, rows) from a Summary File table: GEO_ID plus each loaded cell's estimate
    and margin, for the summary levels in LEVELS."""
    lines = iter(content.decode("utf-8-sig").splitlines())
    header = next(lines, "").split("|")
    want = ["GEO_ID"] + [f"{table.upper()}_{k}{c.number}" for c in CELLS[table] for k in "EM"]
    missing = [w for w in want if w not in header]
    if missing:
        raise AcsError(f"{table}: columns missing from the file header: {missing}")
    idx = [header.index(w) for w in want]
    per_level: dict[str, int] = {}
    rows: list[list[str]] = []
    for line in lines:
        cells = line.split("|")
        lvl = level_of(cells[0])
        if lvl is None or len(cells) < len(header):
            continue
        geo_type, geoid = lvl
        if state is not None and (geo_type == "zcta" or not geoid.startswith(state)):
            continue
        if limit is not None:
            per_level[geo_type] = per_level.get(geo_type, 0) + 1
            if per_level[geo_type] > limit:
                continue
        rows.append([cells[i].strip() for i in idx])
    return want, rows


def published(v: str) -> tuple[float | None, int | None]:
    """(number, None), or (None, code) for a Summary File code (any negative value), or
    (None, None) for an empty cell."""
    s = v.strip()
    if not s:
        return None, None
    try:
        x = float(s)
    except ValueError:
        return None, None
    if x < 0:
        return None, int(x)
    return x, None


class CensusAcs5(Adapter):
    source_id: ClassVar[str] = "us.census.acs5"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # area statistics name nobody

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=900.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "area_statistics",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": BASE.format(year=YEAR),
            "terms_url": "https://www.census.gov/data/developers/about/terms-of-service.html",
            "terms_summary": (
                "U.S. Census Bureau American Community Survey 5-year Summary File (table-based), "
                "bulk pipe-delimited files, free, no login or key. U.S. government work (17 "
                "U.S.C. 105, public domain); the Bureau asks for a source citation. "
                "www2.census.gov robots.txt names only specific crawlers. The Census Data API "
                "now requires a key and is not used."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for table in CELLS:
            yield {"table": table}

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        table = str(p.get("table") or "").lower()
        if table not in CELLS:
            raise ValueError(f"{self.source_id}: table must be one of {sorted(CELLS)}")
        year = int(p.get("year") or YEAR)
        state = p.get("state")
        if state is not None and not re.fullmatch(r"\d{2}", state):
            raise ValueError(f"{self.source_id}: state must be a 2-digit FIPS code")
        limit = int(p["limit"]) if p.get("limit") else None
        url = url_for(table, year)
        resp = self.client.get(url)
        if resp.status != 200:
            raise AcsError(f"{self.source_id}: HTTP {resp.status} for {url}")
        columns, rows = select(resp.content, table, state, limit)
        body = {"dataset": DATASET, "year": year, "table": table, "url": url,
                "state": state, "columns": columns, "rows": rows}  # fmt: skip
        return Fetched(self.source_id, url, resp.retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        table, year = str(data["table"]), int(data["year"])
        columns: list[str] = list(data["columns"])
        start, end = date(year - 4, 1, 1), date(year, 12, 31)
        vintage = f"{DATASET}_{year}"
        cells = CELLS[table]
        prefix = table.upper()
        seen: set[str] = set()
        for row in data.get("rows") or []:
            got = dict(zip(columns, row, strict=True))
            lvl = level_of(str(got.get("GEO_ID") or ""))
            if lvl is None or got["GEO_ID"] in seen:
                continue
            seen.add(got["GEO_ID"])
            geo_type, geoid = lvl
            juris = "US" if geo_type == "zcta" else geoid[:5] if len(geoid) >= 5 else geoid
            ctx = RecordContext(fetched, juris, f"{table}:{got['GEO_ID']}", "acs_row", got)
            facts: list[NormalizedRow] = []
            for c in cells:
                value, value_code = published(got[f"{prefix}_E{c.number}"])
                moe, moe_code = published(got[f"{prefix}_M{c.number}"])
                if value is None and value_code is None:
                    continue  # nothing printed for the estimate
                facts.append(area_fact(
                    ctx, geo_type=geo_type, geoid=geoid, measure=c.measure, unit=c.unit,
                    period_start=start, period_end=end, vintage=vintage, dataset=DATASET,
                    variable=f"{prefix}_{c.number}", value=value, moe=moe,
                    value_code=value_code, moe_code=moe_code,
                ))  # fmt: skip
            if facts:
                yield ctx.source_record()
                yield from facts

    def health(self) -> HealthReport:
        url = url_for("b25064")
        resp = self.client.get_range(url, 0, 4095)
        head = resp.content.decode("utf-8", "replace").splitlines()[:1]
        ok = resp.status in (200, 206) and bool(head) and head[0].startswith("GEO_ID|B25064_E001")
        return HealthReport(self.source_id, ok, datetime.now(UTC),
                            f"HTTP {resp.status}; header {head[0][:60] if head else ''!r}",
                            shape=tuple(head[0].split("|")) if head else ())  # fmt: skip
