"""Which EPA Superfund NPL site boundary and which USFWS NWI wetland polygon each parcel point
lies in: plain-Python point-in-polygon over the loaded polygons, written as point_in_env_area
rows (V0040).

    uv run python -m equity.env_points --county 15007

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  parcel_geometry    every parcel location of the county (jurisdiction = the county FIPS):
                     lon, lat and location_method (docs/definitions.md);
  env_site_boundary  NPL site boundary polygons (us.epa.npl_boundaries) and
  wetland_area       NWI wetland polygons (us.fws.nwi) whose bounding box meets the points'.

Rule env.point_in_polygon, version 1 (the even-odd rule of equity.flood_zones, reused):
  * A polygon contains a point when a ray from the point toward +x crosses its rings an odd
    number of times (all rings, so holes subtract); an edge counts when one end is above the
    point's latitude and the other is not, so a point exactly on a boundary falls on one side
    every time.
  * Coordinates are compared as stored, with no datum shift: parcel points are WGS84; the
    EPA and FWS polygons are WGS84 as their services return them with outSR=4326.
  * Per layer, the polygons read are those whose bounding box meets the box of the county's
    points (features_loaded counts them). A point inside the extent of those polygons (the
    box around all of them) gets one row per polygon containing it, or one row with no
    feature (feature_uid NULL) when none does. A point outside that extent gets no row for
    the layer (nothing was checked). For NWI the extent is that of the polygons, not of the
    window they were fetched for.
  * No distance, buffer or nearness is computed: a parcel is in a polygon or it is not.
    attribute and wetland_type (NWI) and site_uid (NPL) are copied from the cited row.

Output: data/lake/<source>/point_in_env_area/<county_fips>.parquet per layer (us.epa.
npl_boundaries for npl_site_boundary, us.fws.nwi for nwi_wetland; rewritten per run), so the
lake catalog shows them as the point_in_env_area view.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.area_points import parcel_points
from equity.flood_zones import EdgeIndex, Point, _globs, _read
from equity.schema.ids import stable_id

RULE_ID = "env.point_in_polygon"
RULE_VERSION = "1"
TABLE = "point_in_env_area"
LAKE = Path("data/lake")


@dataclass(frozen=True)
class Layer:
    name: str  # point_in_env_area.layer
    table: str  # the polygon table
    uid: str  # its feature id column
    source_dir: str  # where this layer's output goes
    copied: tuple[str, ...]  # columns copied onto the row


LAYERS = (
    Layer("npl_site_boundary", "env_site_boundary", "boundary_uid", "us.epa.npl_boundaries",
          ("site_uid",)),
    Layer("nwi_wetland", "wetland_area", "wetland_uid", "us.fws.nwi",
          ("attribute", "wetland_type")),
)  # fmt: skip
COPIED = ("site_uid", "attribute", "wetland_type")


def polygons_near(con: duckdb.DuckDBPyConnection, lake: Path, layer: Layer,
                  box: tuple[float, float, float, float]) -> list[dict[str, Any]]:  # fmt: skip
    xmin, ymin, xmax, ymax = box
    cols = ("row_id", "source_id", layer.uid, *layer.copied, "geom_rings",
            "xmin", "ymin", "xmax", "ymax")  # fmt: skip
    rows = _read(con, _globs(lake, layer.table),
                 f"SELECT {', '.join(cols)} FROM {{src}} WHERE superseded_at IS NULL "  # noqa: S608
                 "AND xmin <= ? AND xmax >= ? AND ymin <= ? AND ymax >= ? "
                 f"ORDER BY {layer.uid}, row_id", [xmax, xmin, ymax, ymin])  # fmt: skip
    # The same polygon fetched for two counties is two rows with one uid: keep the first.
    seen: set[str] = set()
    out = []
    for r in rows:
        if r[layer.uid] not in seen:
            seen.add(r[layer.uid])
            out.append(r)
    return out


def assign(points: Sequence[Point], layer: Layer, polys: Sequence[Mapping[str, Any]],
           fips: str, computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """point_in_env_area rows for one layer (pure: the rule above, nothing else)."""
    if not polys:
        return []
    index = EdgeIndex([json.loads(p["geom_rings"]) for p in polys])
    x0, y0 = min(p["xmin"] for p in polys), min(p["ymin"] for p in polys)
    x1, y1 = max(p["xmax"] for p in polys), max(p["ymax"] for p in polys)
    out: list[dict[str, Any]] = []
    for pt in points:
        if not (x0 <= pt.lon <= x1 and y0 <= pt.lat <= y1):
            continue
        hits: list[Mapping[str, Any] | None] = [polys[i] for i in index.containing(pt.lon, pt.lat)]
        for hit in hits or [None]:
            out.append(_row(pt, layer, hit, len(polys), fips, computed_on))
    return out


def _row(pt: Point, layer: Layer, f: Mapping[str, Any] | None, loaded: int, fips: str,
         computed_on: date) -> dict[str, Any]:  # fmt: skip
    hit = f or {}
    return {
        "row_id": stable_id(RULE_ID, RULE_VERSION, pt.row_id, layer.name,
                            hit.get("row_id") or ""),
        "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
        "subject_kind": pt.kind, "subject_id": pt.subject_id,
        "subject_source_id": pt.source_id, "subject_row_id": pt.row_id, "county_fips": fips,
        "point_method": pt.method, "lon": pt.lon, "lat": pt.lat, "layer": layer.name,
        "feature_uid": hit.get(layer.uid), "feature_row_id": hit.get("row_id"),
        "feature_source_id": hit.get("source_id"),
        **{c: hit.get(c) if c in layer.copied else None for c in COPIED},
        "features_loaded": loaded,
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
        polys = {layer.name: polygons_near(con, lake, layer, box) for layer in LAYERS}
    finally:
        con.close()
    t1 = time.monotonic()
    today = datetime.now(UTC).date()
    report: dict[str, Any] = {"county_fips": fips, "points": len(points),
                              "read_s": round(t1 - t0, 1)}  # fmt: skip
    for layer in LAYERS:
        t2 = time.monotonic()
        rows = assign(points, layer, polys[layer.name], fips, today)
        t3 = time.monotonic()
        out = lake / layer.source_dir / TABLE / f"{fips}.parquet"
        if rows:
            n = write(rows, out)
        else:  # nothing checked for this layer: an earlier run's file would be stale
            out.unlink(missing_ok=True)
            n = 0
        found = Counter(r["feature_uid"] is not None for r in rows)
        report[layer.name] = {
            "polygons": len(polys[layer.name]), "rows": n, "in": found[True],
            "none": found[False], "assign_s": round(t3 - t2, 1),
            "write_s": round(time.monotonic() - t3, 1),
        }  # fmt: skip
        if layer.name == "nwi_wetland":
            report[layer.name]["by_type"] = dict(sorted(Counter(
                r["wetland_type"] or "(none)" for r in rows).items()))  # fmt: skip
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
