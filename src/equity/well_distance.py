"""How far each parcel point is from the nearest published oil or gas well in its county:
plain-Python nearest-neighbour search over the loaded oil_gas_well points, written as
parcel_well_distance rows (V0041).

    uv run python -m equity.well_distance --county 39157

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  parcel_geometry  every parcel location of the county (jurisdiction = the county FIPS): lon,
                   lat, location_method and, where the county config keeps it, the polygon
                   (geom_wkb);
  oil_gas_well     every well with a point whose county_fips is the county, per source.

Rule well.nearest_in_county, version 1:
  * Per well source with at least one point in the county, every parcel point gets one row:
    the nearest of those wells and its great-circle distance in meters (haversine on a
    sphere of radius 6,371,008.8 m, the IUGG mean radius), and the same for the nearest well
    with an orphan_list value. Ties go to the lower well row_id. Wells in a neighbouring
    county are not searched, so a parcel by the county line can have a nearer well across it.
  * Coordinates are compared as stored, with no datum shift (parcel points WGS84; well points
    as the publisher's map service projects them to WGS84).
  * Where parcel_geometry keeps the polygon, wells_in_parcel counts the wells searched that
    lie inside it (the even-odd rule of equity.flood_zones); NULL where no polygon is kept.
  * No near / far label: a search chooses its own distance.

Output: data/lake/<well source_id>/parcel_well_distance/<county_fips>.parquet (rewritten per
run), so the lake catalog shows it as the parcel_well_distance view.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

import duckdb

from equity.flood_zones import EdgeIndex, _globs, _read
from equity.schema.ids import stable_id

RULE_ID = "well.nearest_in_county"
RULE_VERSION = "1"
TABLE = "parcel_well_distance"
LAKE = Path("data/lake")
EARTH_RADIUS_M = 6_371_008.8
_M_PER_DEG = EARTH_RADIUS_M * math.pi / 180

Ring = list[tuple[float, float]]


@dataclass(frozen=True)
class Parcel:
    parcel_uid: str
    source_id: str
    row_id: str
    method: str
    lon: float
    lat: float
    rings: tuple[Ring, ...] | None  # the kept polygon, or None


@dataclass(frozen=True)
class Well:
    row_id: str
    well_uid: str
    api10: str | None
    orphan_list: str | None
    lon: float
    lat: float


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def wkb_rings(wkb: bytes | bytearray | memoryview | None) -> tuple[Ring, ...] | None:
    """Every ring of an ISO WKB Polygon or MultiPolygon (either byte order), or None."""
    if wkb is None:
        return None
    buf = bytes(wkb)
    rings: list[Ring] = []

    def geom(off: int) -> int:
        order = "<" if buf[off] == 1 else ">"
        (kind,) = struct.unpack_from(order + "I", buf, off + 1)
        off += 5
        if kind == 6:
            (n,) = struct.unpack_from(order + "I", buf, off)
            off += 4
            for _ in range(n):
                off = geom(off)
            return off
        if kind != 3:
            raise ValueError(f"not a polygon: WKB type {kind}")
        (nrings,) = struct.unpack_from(order + "I", buf, off)
        off += 4
        for _ in range(nrings):
            (npts,) = struct.unpack_from(order + "I", buf, off)
            off += 4
            pts = struct.unpack_from(order + "d" * (2 * npts), buf, off)
            off += 16 * npts
            rings.append([(pts[2 * i], pts[2 * i + 1]) for i in range(npts)])
        return off

    try:
        geom(0)
    except (struct.error, IndexError, ValueError):
        return None
    return tuple(rings) or None


class Located(Protocol):
    """A point with a row id (a well; equity.substation_distance's substations)."""

    @property
    def row_id(self) -> str: ...
    @property
    def lon(self) -> float: ...
    @property
    def lat(self) -> float: ...


class NearestIndex[P: Located]:
    """Nearest point by great-circle distance, over a uniform grid in degrees. Longitude is
    scaled by the cosine of the latitude farthest from the equator, so the grid distance is
    never more than the true one and the search can stop once a ring of cells is farther away
    than the best distance found."""

    def __init__(self, wells: Sequence[P]) -> None:
        self.wells = sorted(wells, key=lambda w: w.row_id)
        if not self.wells:
            raise ValueError("no wells")
        lats = [w.lat for w in self.wells]
        self.kx = math.cos(math.radians(min(89.0, max(abs(min(lats)), abs(max(lats))))))
        xs = [w.lon * self.kx for w in self.wells]
        self.x0, self.y0 = min(xs), min(lats)
        span = max(max(xs) - self.x0, max(lats) - self.y0, 1e-6)
        n = len(self.wells)
        self.cell = max(span / max(1.0, math.sqrt(n)), 1e-5)
        self.nx = int((max(xs) - self.x0) / self.cell) + 1
        self.ny = int((max(lats) - self.y0) / self.cell) + 1
        self.grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, w in enumerate(self.wells):
            self.grid[self._cell(w.lon * self.kx, w.lat)].append(i)

    def _cell(self, x: float, y: float) -> tuple[int, int]:
        return int((x - self.x0) // self.cell), int((y - self.y0) // self.cell)

    def nearest(self, lon: float, lat: float) -> tuple[P, float]:
        cx, cy = self._cell(lon * self.kx, lat)
        best: tuple[float, str, int] | None = None
        # rings beyond the grid on every side hold nothing
        reach = max(abs(cx), abs(cx - self.nx), abs(cy), abs(cy - self.ny)) + 1
        for k in range(reach + 1):
            if best is not None and (k - 1) * self.cell * _M_PER_DEG * 0.999 > best[0]:
                break
            for key in _ring_cells(cx, cy, k):
                for i in self.grid.get(key, ()):
                    w = self.wells[i]
                    d = haversine_m(lon, lat, w.lon, w.lat)
                    if best is None or (d, w.row_id) < best[:2]:
                        best = (d, w.row_id, i)
        assert best is not None
        return self.wells[best[2]], best[0]


def _ring_cells(cx: int, cy: int, k: int) -> Iterable[tuple[int, int]]:
    if k == 0:
        yield cx, cy
        return
    for dx in range(-k, k + 1):
        yield cx + dx, cy - k
        yield cx + dx, cy + k
    for dy in range(-k + 1, k):
        yield cx - k, cy + dy
        yield cx + k, cy + dy


def parcels(con: duckdb.DuckDBPyConnection, lake: Path, fips: str) -> list[Parcel]:
    rows = _read(con, _globs(lake, "parcel_geometry"),
                 "SELECT row_id, parcel_uid, source_id, location_method, lon, lat, geom_wkb "
                 "FROM {src} WHERE superseded_at IS NULL AND valid_to IS NULL "
                 "AND jurisdiction = ? ORDER BY parcel_uid, source_id, row_id", [fips])  # fmt: skip
    return [Parcel(r["parcel_uid"], r["source_id"], r["row_id"], r["location_method"],
                   float(r["lon"]), float(r["lat"]), wkb_rings(r.get("geom_wkb")))
            for r in rows]  # fmt: skip


def wells_by_source(con: duckdb.DuckDBPyConnection, lake: Path,
                    fips: str) -> dict[str, list[Well]]:  # fmt: skip
    rows = _read(con, _globs(lake, "oil_gas_well"),
                 "SELECT source_id, row_id, well_uid, api10, orphan_list, lon, lat FROM {src} "
                 "WHERE superseded_at IS NULL AND county_fips = ? AND lon IS NOT NULL "
                 "ORDER BY source_id, row_id", [fips])  # fmt: skip
    out: dict[str, list[Well]] = defaultdict(list)
    for r in rows:
        out[str(r["source_id"])].append(Well(r["row_id"], r["well_uid"], r["api10"],
                                             r["orphan_list"], float(r["lon"]),
                                             float(r["lat"])))  # fmt: skip
    return dict(out)


def link(points: Sequence[Parcel], wells: Sequence[Well], well_source_id: str, fips: str,
         computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """parcel_well_distance rows for one well source (pure: the rule above, nothing else)."""
    if not wells or not points:
        return []
    every = NearestIndex(wells)
    listed_wells = [w for w in wells if w.orphan_list]
    listed = NearestIndex(listed_wells) if listed_wells else None
    with_poly = [p for p in points if p.rings]
    inside: dict[int, int] = defaultdict(int)
    if with_poly:
        index = EdgeIndex([list(p.rings or ()) for p in with_poly])
        for w in wells:
            for i in index.containing(w.lon, w.lat):
                inside[i] += 1
    poly_pos = {id(p): i for i, p in enumerate(with_poly)}
    out: list[dict[str, Any]] = []
    for p in points:
        near, dist = every.nearest(p.lon, p.lat)
        ln: Well | None = None
        ld: float | None = None
        if listed is not None:
            ln, ld = listed.nearest(p.lon, p.lat)
        kept = p.rings is not None
        out.append({
            "row_id": stable_id(RULE_ID, RULE_VERSION, p.row_id, well_source_id),
            "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
            "parcel_uid": p.parcel_uid, "subject_source_id": p.source_id,
            "subject_row_id": p.row_id, "county_fips": fips, "point_method": p.method,
            "lon": p.lon, "lat": p.lat, "well_source_id": well_source_id,
            "wells_searched": len(wells), "nearest_well_row_id": near.row_id,
            "nearest_well_uid": near.well_uid, "nearest_api10": near.api10,
            "nearest_distance_m": round(dist, 1),
            "listed_wells_searched": len(listed_wells),
            "nearest_listed_row_id": ln.row_id if ln else None,
            "nearest_listed_uid": ln.well_uid if ln else None,
            "nearest_listed_api10": ln.api10 if ln else None,
            "nearest_listed_list": ln.orphan_list if ln else None,
            "nearest_listed_distance_m": round(ld, 1) if ld is not None else None,
            "polygon_kept": kept,
            "wells_in_parcel": inside.get(poly_pos[id(p)], 0) if kept else None,
        })  # fmt: skip
    return out


def write(rows: Sequence[Mapping[str, Any]], out: Path, table: str = TABLE) -> int:
    """Check the rows against the schema of table (an in-memory migrated database) and write
    them as one zstd Parquet file (replacing an earlier run's)."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    con = duckdb.connect()
    try:
        migrate(con, system_clock)
        if rows:
            load_bulk(con, table, rows, system_clock)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM {table} ORDER BY row_id) TO '{tmp.as_posix()}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
        row = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    finally:
        con.close()
    return 0 if row is None else int(row[0])


def run(fips: str, lake: Path = LAKE) -> dict[str, Any]:
    t0 = time.monotonic()
    con = duckdb.connect()
    try:
        points = parcels(con, lake, fips)
        sources = wells_by_source(con, lake, fips) if points else {}
    finally:
        con.close()
    report: dict[str, Any] = {
        "county_fips": fips, "points": len(points),
        "polygons": sum(1 for p in points if p.rings), "sources": {},
    }  # fmt: skip
    today = datetime.now(UTC).date()
    for sid, wells in sorted(sources.items()):
        t1 = time.monotonic()
        rows = link(points, wells, sid, fips, today)
        n = write(rows, lake / sid / TABLE / f"{fips}.parquet")
        dists = sorted(r["nearest_distance_m"] for r in rows)
        report["sources"][sid] = {
            "wells": len(wells), "listed": rows[0]["listed_wells_searched"] if rows else 0,
            "rows": n, "median_m": dists[len(dists) // 2] if dists else None,
            "within_parcel": sum(1 for r in rows if r["wells_in_parcel"]),
            "seconds": round(time.monotonic() - t1, 1),
        }  # fmt: skip
    report["seconds"] = round(time.monotonic() - t0, 1)
    return report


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
