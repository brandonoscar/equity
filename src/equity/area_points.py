"""Which census tract and HUD Fair Market Rent area each parcel point lies in: plain-Python
point-in-polygon over the loaded area_boundary polygons, written as point_in_area rows (V0039).

    uv run python -m equity.area_points --county 39163

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  parcel_geometry  every parcel location of the county (jurisdiction = the county FIPS): lon,
                   lat and location_method (docs/definitions.md);
  area_boundary    the polygons of every geo_type (tract from us.census.tiger_tracts,
                   hud_fmr_area from us.hud.fmr) whose bounding box meets the points'.

Rule area.point_in_polygon, version 1 (the even-odd rule of equity.flood_zones, reused):
  * A polygon contains a point when a ray from the point toward +x crosses its rings an odd
    number of times (all rings, so holes subtract); an edge counts when one end is above the
    point's latitude and the other is not, so a point exactly on a shared boundary falls on
    one side every time.
  * Coordinates are compared as stored, with no datum shift: parcel points are WGS84; TIGER
    tracts NAD83 (about 1-2 m apart in the conterminous US); HUD's FMR polygons WGS84 as the
    layer serves them (HUD's own drawing, coarser than TIGER at county lines).
  * Per geo_type and vintage, the polygons read are those whose bounding box meets the box of
    the county's points (boundaries_loaded counts them). A point inside the extent of those
    polygons (the box around all of them) gets one row per polygon containing it, or one row
    with no area (geoid NULL) when none does. A point outside that extent gets no row for the
    geo_type (nothing was checked).
  * Nothing about the area is copied: a search joins area_fact on (geo_type, geoid).

Output: data/lake/us.census.tiger_tracts/point_in_area/<county_fips>.parquet (rewritten per
run), so the lake catalog shows it as the point_in_area view.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.flood_zones import EdgeIndex, Point, _globs, _read
from equity.schema.ids import stable_id

RULE_ID = "area.point_in_polygon"
RULE_VERSION = "1"
SOURCE_DIR = "us.census.tiger_tracts"
TABLE = "point_in_area"
LAKE = Path("data/lake")
BOUNDARY_COLUMNS = ("row_id", "source_id", "geo_type", "geoid", "vintage", "geom_rings",
                    "xmin", "ymin", "xmax", "ymax")  # fmt: skip


def parcel_points(con: duckdb.DuckDBPyConnection, lake: Path, fips: str) -> list[Point]:
    rows = _read(con, _globs(lake, "parcel_geometry"),
                 "SELECT row_id, parcel_uid, source_id, location_method, lon, lat FROM {src} "
                 "WHERE superseded_at IS NULL AND valid_to IS NULL AND jurisdiction = ? "
                 "ORDER BY parcel_uid, source_id, row_id", [fips])  # fmt: skip
    return [Point("parcel", r["parcel_uid"], r["source_id"], r["row_id"], r["location_method"],
                  float(r["lon"]), float(r["lat"])) for r in rows]  # fmt: skip


def boundaries_near(con: duckdb.DuckDBPyConnection, lake: Path,
                    box: tuple[float, float, float, float]) -> list[dict[str, Any]]:  # fmt: skip
    xmin, ymin, xmax, ymax = box
    return _read(con, _globs(lake, "area_boundary"),
                 f"SELECT {', '.join(BOUNDARY_COLUMNS)} FROM {{src}} "  # noqa: S608
                 "WHERE superseded_at IS NULL "
                 "AND xmin <= ? AND xmax >= ? AND ymin <= ? AND ymax >= ? "
                 "ORDER BY geo_type, vintage, geoid, row_id", [xmax, xmin, ymax, ymin])  # fmt: skip


def assign(points: Sequence[Point], boundaries: Sequence[Mapping[str, Any]], fips: str,
           computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """point_in_area rows for the points (pure: the rule above, nothing else)."""
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for b in boundaries:
        groups[(str(b["geo_type"]), str(b["vintage"]))].append(b)
    out: list[dict[str, Any]] = []
    for (geo_type, vintage), polys in sorted(groups.items()):
        index = EdgeIndex([json.loads(b["geom_rings"]) for b in polys])
        x0, y0 = min(b["xmin"] for b in polys), min(b["ymin"] for b in polys)
        x1, y1 = max(b["xmax"] for b in polys), max(b["ymax"] for b in polys)
        for pt in points:
            if not (x0 <= pt.lon <= x1 and y0 <= pt.lat <= y1):
                continue
            hits: list[Mapping[str, Any] | None] = [
                polys[i] for i in index.containing(pt.lon, pt.lat)
            ]
            for hit in hits or [None]:
                out.append(_row(pt, geo_type, vintage, hit, len(polys), fips, computed_on))
    return out


def _row(pt: Point, geo_type: str, vintage: str, b: Mapping[str, Any] | None, loaded: int,
         fips: str, computed_on: date) -> dict[str, Any]:  # fmt: skip
    return {
        "row_id": stable_id(RULE_ID, RULE_VERSION, pt.row_id, geo_type, vintage,
                            (b or {}).get("row_id") or ""),
        "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
        "subject_kind": pt.kind, "subject_id": pt.subject_id,
        "subject_source_id": pt.source_id, "subject_row_id": pt.row_id, "county_fips": fips,
        "point_method": pt.method, "lon": pt.lon, "lat": pt.lat, "geo_type": geo_type,
        "geoid": b["geoid"] if b else None,
        "boundary_row_id": b["row_id"] if b else None,
        "boundary_source_id": b["source_id"] if b else None,
        "boundary_vintage": vintage if b else None,
        "boundaries_loaded": loaded,
    }  # fmt: skip


def write(rows: Sequence[Mapping[str, Any]], out: Path) -> int:
    """Check the rows against the schema (an in-memory migrated database) and write them as
    one zstd Parquet file (replacing an earlier run's)."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    con = duckdb.connect()
    try:
        migrate(con, system_clock)
        if rows:
            load_bulk(con, TABLE, rows, system_clock)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM {TABLE} ORDER BY row_id) TO '{tmp.as_posix()}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
        row = con.execute(f"SELECT count(*) FROM {TABLE}").fetchone()  # noqa: S608
    finally:
        con.close()
    return 0 if row is None else int(row[0])


def run(fips: str, lake: Path = LAKE) -> dict[str, Any]:
    t0 = time.monotonic()
    con = duckdb.connect()
    try:
        points = parcel_points(con, lake, fips)
        if not points:
            return {"county_fips": fips, "points": 0, "rows": 0}
        box = (min(p.lon for p in points), min(p.lat for p in points),
               max(p.lon for p in points), max(p.lat for p in points))  # fmt: skip
        boundaries = boundaries_near(con, lake, box)
    finally:
        con.close()
    t1 = time.monotonic()
    rows = assign(points, boundaries, fips, datetime.now(UTC).date())
    t2 = time.monotonic()
    n = write(rows, lake / SOURCE_DIR / TABLE / f"{fips}.parquet")
    found = Counter((r["geo_type"], r["geoid"] is not None) for r in rows)
    return {
        "county_fips": fips, "points": len(points), "boundaries": len(boundaries), "rows": n,
        "by_type": {f"{g}:{'in' if hit else 'none'}": c for (g, hit), c in sorted(found.items())},
        "read_s": round(t1 - t0, 1), "assign_s": round(t2 - t1, 1),
        "write_s": round(time.monotonic() - t2, 1),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--county", action="append", required=True, help="5-digit county FIPS")
    ap.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    for fips in args.county:
        if not (len(fips) == 5 and fips.isdigit()):
            print(f"county must be 5 digits: {fips!r}", file=sys.stderr)
            return 2
        print(json.dumps(run(fips, args.lake), sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
