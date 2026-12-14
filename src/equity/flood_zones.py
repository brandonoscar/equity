"""Which FEMA flood zone each parcel point (and building centroid) lies in: plain-Python
point-in-polygon over the loaded NFHL polygons, written as flood_zone_point rows (V0038).

    uv run python -m equity.flood_zones --county 05005               # parcels
    uv run python -m equity.flood_zones --county 05005 --buildings   # and building centroids

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  parcel_geometry     every parcel location of the county (jurisdiction = the county FIPS):
                      lon, lat and location_method (server_centroid, ring_centroid,
                      source_point; docs/definitions.md);
  building_footprint  with --buildings, the county's building centroids;
  flood_hazard_area,  the NFHL polygons (us.fema.nfhl) whose bounding box meets the points'.
  flood_map_panel

Rule flood_zone.point_in_polygon, version 1:
  * A polygon contains a point when a ray from the point toward +x crosses its rings an odd
    number of times (even-odd rule over all of the polygon's rings, so holes subtract). An
    edge counts when one end is above the point's latitude and the other is not (half-open),
    so a point exactly on a boundary falls on one side deterministically.
  * Coordinates are compared as stored: parcel points are WGS84 (EPSG:4326, 7 decimals); NFHL
    polygons are in their package's datum (coord_datum, NAD83 so far) at 6 decimals. No datum
    shift is applied; NAD83 and WGS84 differ by about 1 to 2 m in the conterminous US, so a
    point that close to a zone boundary can fall on either side.
  * A package's extent is the bounding box of its flood hazard areas. Each point gets one row
    per flood hazard area containing it; a point inside the extent of at least one loaded
    package but in none of its polygons gets one row with in_hazard_area = false (FEMA's
    digital data has no polygon there: an unmapped area, a paper-only map, or a gap in the
    package). A point outside every loaded package's extent gets no row.
  * The FIRM panel is the flood_map_panel polygon containing the point; when several do, the
    one from the same package as the zone, then the lowest panel_uid.
  * Zone columns are copied from the cited flood_hazard_area row; nothing is reclassified.

Output: data/lake/us.fema.nfhl/flood_zone_point/<county_fips>.parquet (rewritten per run), so
the lake catalog shows it as the flood_zone_point view.
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
import time
from array import array
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.schema.ids import stable_id

RULE_ID = "flood_zone.point_in_polygon"
RULE_VERSION = "1"
SOURCE_DIR = "us.fema.nfhl"
TABLE = "flood_zone_point"
LAKE = Path("data/lake")
EDGES_PER_BAND = 24

Ring = Sequence[Sequence[float]]


class EdgeIndex:
    """Even-odd point-in-polygon over many polygons at once. Edges are bucketed into
    horizontal bands; within a band they are sorted by their east end, so a ray toward +x
    only looks at edges that reach east of the point. Edges live in flat arrays (about 60
    bytes each with the band lists), so a county of tens of millions of vertices fits."""

    def __init__(self, polygons: Sequence[Sequence[Ring]]) -> None:
        xa_, ya_, xb_, yb_ = array("d"), array("d"), array("d"), array("d")
        pid_ = array("l")
        for pid, rings in enumerate(polygons):
            for ring in rings:
                for i in range(len(ring)):
                    ya, yb = float(ring[i - 1][1]), float(ring[i][1])
                    if ya != yb:  # a horizontal edge is never crossed (half-open rule)
                        xa_.append(float(ring[i - 1][0]))
                        ya_.append(ya)
                        xb_.append(float(ring[i][0]))
                        yb_.append(yb)
                        pid_.append(pid)
        self.xa, self.ya, self.xb, self.yb, self.pid = xa_, ya_, xb_, yb_, pid_
        self.size = n = len(pid_)
        self.bands: list[array[int]] = []
        self.keys: list[array[float]] = []
        self.y0, self.h = 0.0, 1.0
        if not n:
            return
        y0, y1 = min(min(ya_), min(yb_)), max(max(ya_), max(yb_))
        nbands = max(1, min(n // EDGES_PER_BAND, 1_000_000))
        self.y0, self.h = y0, ((y1 - y0) / nbands) or 1.0
        lists: list[list[int]] = [[] for _ in range(nbands)]
        for e in range(n):
            lo, hi = self._band(min(ya_[e], yb_[e])), self._band(max(ya_[e], yb_[e]))
            for b in range(max(lo, 0), min(hi, nbands - 1) + 1):
                lists[b].append(e)
        xmax = array("d", map(max, xa_, xb_))
        for members in lists:
            members.sort(key=xmax.__getitem__)
            self.bands.append(array("l", members))
            self.keys.append(array("d", (xmax[e] for e in members)))

    def _band(self, y: float) -> int:
        return int((y - self.y0) // self.h)

    def containing(self, x: float, y: float) -> list[int]:
        """Indexes of the polygons containing (x, y), ascending."""
        b = self._band(y)
        if not self.bands or b < 0 or b >= len(self.bands):
            return []
        band = self.bands[b]
        xa, ya, xb, yb, pids = self.xa, self.ya, self.xb, self.yb, self.pid
        odd: set[int] = set()
        for i in range(bisect.bisect_right(self.keys[b], x), len(band)):
            e = band[i]
            y_a, y_b = ya[e], yb[e]
            if (y_a > y) != (y_b > y):
                x_a = xa[e]
                if x < (xb[e] - x_a) * (y - y_a) / (y_b - y_a) + x_a:
                    pid = pids[e]
                    if pid in odd:
                        odd.remove(pid)
                    else:
                        odd.add(pid)
        return sorted(odd)


@dataclass(frozen=True)
class Point:
    kind: str  # parcel | building
    subject_id: str
    source_id: str
    row_id: str
    method: str
    lon: float
    lat: float


def _globs(lake: Path, table: str) -> list[str]:
    return [p.as_posix() for p in sorted(lake.glob(f"*/{table}/*.parquet"))]


def _read(con: duckdb.DuckDBPyConnection, files: list[str], sql: str,
          params: Sequence[Any]) -> list[dict[str, Any]]:  # fmt: skip
    if not files:
        return []
    src = "read_parquet([" + ", ".join(f"'{f}'" for f in files) + "], union_by_name = true)"
    cur = con.execute(sql.replace("{src}", src), list(params))
    names = [d[0] for d in cur.description or ()]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def county_points(con: duckdb.DuckDBPyConnection, lake: Path, fips: str,
                  buildings: bool) -> list[Point]:  # fmt: skip
    rows = _read(con, _globs(lake, "parcel_geometry"),
                 "SELECT row_id, parcel_uid, source_id, location_method, lon, lat FROM {src} "
                 "WHERE superseded_at IS NULL AND valid_to IS NULL AND jurisdiction = ? "
                 "ORDER BY parcel_uid, source_id, row_id", [fips])  # fmt: skip
    pts = [Point("parcel", r["parcel_uid"], r["source_id"], r["row_id"], r["location_method"],
                 float(r["lon"]), float(r["lat"])) for r in rows]  # fmt: skip
    if buildings:
        rows = _read(con, _globs(lake, "building_footprint"),
                     "SELECT row_id, building_uid, source_id, centroid_lon, centroid_lat "
                     "FROM {src} WHERE superseded_at IS NULL AND county_fips = ? "
                     "ORDER BY building_uid, row_id", [fips])  # fmt: skip
        pts += [Point("building", r["building_uid"], r["source_id"], r["row_id"],
                      "building_centroid", float(r["centroid_lon"]), float(r["centroid_lat"]))
                for r in rows]  # fmt: skip
    return pts


AREA_COLUMNS = ("row_id", "area_uid", "package_file", "package_date", "dfirm_id", "fld_zone",
                "zone_subty", "sfha_tf", "static_bfe", "v_datum", "depth", "len_unit",
                "geom_rings", "xmin", "ymin", "xmax", "ymax")  # fmt: skip
PANEL_COLUMNS = ("row_id", "panel_uid", "package_file", "firm_pan", "eff_date", "geom_rings",
                 "xmin", "ymin", "xmax", "ymax")  # fmt: skip


def polygons_near(con: duckdb.DuckDBPyConnection, lake: Path, table: str,
                  columns: Sequence[str], box: tuple[float, float, float, float],
                  key: str) -> list[dict[str, Any]]:  # fmt: skip
    xmin, ymin, xmax, ymax = box
    return _read(con, _globs(lake, table),
                 f"SELECT {', '.join(columns)} FROM {{src}} WHERE superseded_at IS NULL "  # noqa: S608
                 "AND xmin <= ? AND xmax >= ? AND ymin <= ? AND ymax >= ? "
                 f"ORDER BY {key}, row_id", [xmax, xmin, ymax, ymin])  # fmt: skip


def package_extents(areas: Iterable[Mapping[str, Any]]) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for a in areas:
        box = out.setdefault(a["package_file"], [a["xmin"], a["ymin"], a["xmax"], a["ymax"]])
        box[0], box[1] = min(box[0], a["xmin"]), min(box[1], a["ymin"])
        box[2], box[3] = max(box[2], a["xmax"]), max(box[3], a["ymax"])
    return out


def assign(points: Sequence[Point], areas: Sequence[Mapping[str, Any]],
           panels: Sequence[Mapping[str, Any]], fips: str,
           computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """flood_zone_point rows for the points (pure: the rule above, nothing else)."""
    area_index = EdgeIndex([json.loads(a["geom_rings"]) for a in areas])
    panel_index = EdgeIndex([json.loads(p["geom_rings"]) for p in panels])
    extents = sorted(package_extents(areas).items())
    out: list[dict[str, Any]] = []
    for pt in points:
        searched = [f for f, (x0, y0, x1, y1) in extents
                    if x0 <= pt.lon <= x1 and y0 <= pt.lat <= y1]  # fmt: skip
        if not searched:
            continue
        hits: list[Mapping[str, Any] | None] = [
            areas[i] for i in area_index.containing(pt.lon, pt.lat)
        ]
        pans = [panels[i] for i in panel_index.containing(pt.lon, pt.lat)]
        for area in hits or [None]:
            pan = _panel(pans, area)
            out.append(_row(pt, area, pan, searched, fips, computed_on))
    return out


def _panel(pans: Sequence[Mapping[str, Any]],
           area: Mapping[str, Any] | None) -> Mapping[str, Any] | None:  # fmt: skip
    if not pans:
        return None
    same = [p for p in pans if area is not None and p["package_file"] == area["package_file"]]
    return min(same or pans, key=lambda p: str(p["panel_uid"]))


def _row(pt: Point, area: Mapping[str, Any] | None, pan: Mapping[str, Any] | None,
         searched: list[str], fips: str, computed_on: date) -> dict[str, Any]:  # fmt: skip
    a = area or {}
    p = pan or {}
    return {
        "row_id": stable_id(RULE_ID, RULE_VERSION, pt.kind, pt.row_id, a.get("row_id") or ""),
        "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
        "subject_kind": pt.kind, "subject_id": pt.subject_id,
        "subject_source_id": pt.source_id, "subject_row_id": pt.row_id, "county_fips": fips,
        "point_method": pt.method, "lon": pt.lon, "lat": pt.lat,
        "in_hazard_area": area is not None,
        "area_row_id": a.get("row_id"), "area_uid": a.get("area_uid"),
        "package_file": a.get("package_file"), "package_date": a.get("package_date"),
        "dfirm_id": a.get("dfirm_id"), "fld_zone": a.get("fld_zone"),
        "zone_subty": a.get("zone_subty"), "sfha_tf": a.get("sfha_tf"),
        "static_bfe": a.get("static_bfe"), "v_datum": a.get("v_datum"),
        "depth": a.get("depth"), "len_unit": a.get("len_unit"),
        "panel_row_id": p.get("row_id"), "firm_pan": p.get("firm_pan"),
        "panel_eff_date": p.get("eff_date"),
        "packages_searched": searched,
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


def run(fips: str, lake: Path = LAKE, buildings: bool = False) -> dict[str, Any]:
    t0 = time.monotonic()
    con = duckdb.connect()
    try:
        points = county_points(con, lake, fips, buildings)
        if not points:
            return {"county_fips": fips, "points": 0, "rows": 0}
        box = (min(p.lon for p in points), min(p.lat for p in points),
               max(p.lon for p in points), max(p.lat for p in points))  # fmt: skip
        areas = polygons_near(con, lake, "flood_hazard_area", AREA_COLUMNS, box, "area_uid")
        panels = polygons_near(con, lake, "flood_map_panel", PANEL_COLUMNS, box, "panel_uid")
    finally:
        con.close()
    t1 = time.monotonic()
    rows = assign(points, areas, panels, fips, datetime.now(UTC).date())
    t2 = time.monotonic()
    n = write(rows, lake / SOURCE_DIR / TABLE / f"{fips}.parquet")
    zones = Counter((r["subject_kind"], r["fld_zone"] or "(none)") for r in rows)
    return {
        "county_fips": fips, "points": len(points), "areas": len(areas), "panels": len(panels),
        "rows": n, "by_zone": {f"{k}:{z}": c for (k, z), c in sorted(zones.items())},
        "read_s": round(t1 - t0, 1), "assign_s": round(t2 - t1, 1),
        "write_s": round(time.monotonic() - t2, 1),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--county", action="append", required=True, help="5-digit county FIPS")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--buildings", action="store_true", help="also building centroids")
    args = ap.parse_args(argv)
    for fips in args.county:
        if not (len(fips) == 5 and fips.isdigit()):
            print(f"county must be 5 digits: {fips!r}", file=sys.stderr)
            return 2
        print(json.dumps(run(fips, args.lake, args.buildings), sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
