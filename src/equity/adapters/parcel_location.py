"""Parcel locations: one WGS84 point (lon, lat) per parcel, and the polygon where it is kept.

Plain Python, no geometry library (none is allowed or needed at parcel scale). A location is a
`parcel_geometry` row (V0037) with `location_method` saying where the point came from:

  server_centroid  the point an ArcGIS layer returns for `returnCentroid=true` (polygon
                   layers on ArcGIS Online and ArcGIS Server 10.x+ FeatureServers), as the
                   server computes it;
  ring_centroid    the area-weighted centroid of the parcel's polygon rings, computed here
                   (`ring_centroid`) in lon/lat degrees; holes subtract. It can fall outside a
                   concave or multi-part parcel: it is the centroid, not a point on the parcel;
  source_point     a point the source itself publishes for the parcel (a point layer, a
                   point column, or latitude/longitude columns); what it marks (parcel
                   center, situs address point) is the publisher's definition.

Coordinates are rounded to 7 decimals (about 1 cm), so the same point fetched twice hashes the
same. A point outside lon [-180, 180] / lat [-90, 90], not finite, or exactly (0, 0) is not a
location (a projected coordinate or a placeholder): no row, never a guess.

Shapes travel from fetch to normalize inside the fetched body as a `shapes` list parallel to
`attributes`; each item is one of {"centroid": [x, y]}, {"rings": [[[x, y], ...], ...]},
{"point": [x, y]} or null (the feature had none).
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

from equity.schema.enums import LOCATION_METHODS

# How a config asks for locations (config/states/README.md, `location:`).
LOCATION_MODES: tuple[str, ...] = ("server_centroid", "rings", "point")
DIGITS = 7
SRID = 4326

Ring = Sequence[Sequence[float]]


def valid_point(lon: float, lat: float) -> bool:
    return (
        math.isfinite(lon)
        and math.isfinite(lat)
        and -180.0 <= lon <= 180.0
        and -90.0 <= lat <= 90.0
        and not (lon == 0.0 and lat == 0.0)
    )


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).strip()) if isinstance(value, str) else float(value)
    except (TypeError, ValueError):
        return None


def point_of(lon: Any, lat: Any) -> tuple[float, float] | None:
    """(lon, lat) rounded, or None when either is missing or the pair is not a WGS84 point."""
    x, y = _num(lon), _num(lat)
    if x is None or y is None or not valid_point(x, y):
        return None
    return round(x, DIGITS), round(y, DIGITS)


def parse_point(value: Any) -> tuple[float, float] | None:
    """A point-valued column: GeoJSON {"type": "Point", "coordinates": [lon, lat]} (Socrata
    point), Socrata's older location {"latitude": .., "longitude": ..}, or ArcGIS {"x", "y"}."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, Mapping):
        return None
    coords = value.get("coordinates")
    if value.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return point_of(coords[0], coords[1])
    if "latitude" in value and "longitude" in value:
        return point_of(value["longitude"], value["latitude"])
    if "x" in value and "y" in value:
        return point_of(value["x"], value["y"])
    return None


def shape_of(feature: Mapping[str, Any], mode: str) -> dict[str, Any] | None:
    """The part of an ArcGIS feature a location needs, for the fetched body's `shapes` list."""
    if mode == "server_centroid":
        c = feature.get("centroid") or {}
        x, y = c.get("x"), c.get("y")
        return None if x is None or y is None else {"centroid": [x, y]}
    geom = feature.get("geometry") or {}
    if mode == "rings":
        rings = [r for r in geom.get("rings") or [] if r]
        return {"rings": rings} if rings else None
    if mode == "point":
        x, y = geom.get("x"), geom.get("y")
        return None if x is None or y is None else {"point": [x, y]}
    raise ValueError(f"unknown location mode {mode!r}")


def _signed_area_moments(ring: Ring) -> tuple[float, float, float]:
    """Shoelace (2A, 6A*cx, 6A*cy) about the ring's first vertex (for precision)."""
    if len(ring) < 3:
        return 0.0, 0.0, 0.0
    x0, y0 = float(ring[0][0]), float(ring[0][1])
    a2 = mx = my = 0.0
    pts = [(float(p[0]) - x0, float(p[1]) - y0) for p in ring]
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    for (xa, ya), (xb, yb) in pairwise(pts):
        cross = xa * yb - xb * ya
        a2 += cross
        mx += (xa + xb) * cross
        my += (ya + yb) * cross
    # Shift the moments back to absolute coordinates: 6A*(cx_rel + x0) = mx + 3*a2*x0.
    return a2, mx + 3.0 * a2 * x0, my + 3.0 * a2 * y0


def ring_centroid(rings: Sequence[Ring]) -> tuple[float, float] | None:
    """Area-weighted centroid of all rings. Outer rings and holes wind in opposite directions
    (ArcGIS and shapefiles: outer clockwise; GeoJSON: outer counter-clockwise), so summing
    signed areas subtracts holes. None when the rings enclose no area."""
    a2 = mx = my = 0.0
    for ring in rings:
        a, x, y = _signed_area_moments(ring)
        a2, mx, my = a2 + a, mx + x, my + y
    if a2 == 0.0 or not math.isfinite(a2):
        return None
    return point_of(mx / (3.0 * a2), my / (3.0 * a2))


def bbox(rings: Sequence[Ring]) -> tuple[float, float, float, float]:
    xs = [float(p[0]) for r in rings for p in r]
    ys = [float(p[1]) for r in rings for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def _inside(x: float, y: float, ring: Ring) -> bool:
    """Even-odd point-in-ring test."""
    hit = False
    n = len(ring)
    for i in range(n):
        xa, ya = float(ring[i][0]), float(ring[i][1])
        xb, yb = float(ring[i - 1][0]), float(ring[i - 1][1])
        if (ya > y) != (yb > y) and x < (xb - xa) * (y - ya) / (yb - ya) + xa:
            hit = not hit
    return hit


def _closed(ring: Ring) -> list[tuple[float, float]]:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def polygons(rings: Sequence[Ring]) -> list[list[list[tuple[float, float]]]]:
    """Rings grouped into polygons (outer ring first, then its holes). The winding of the
    largest ring marks outer rings; a hole goes to the smallest outer ring that contains its
    first vertex, and a hole inside none is kept as an outer ring of its own."""
    usable = [r for r in rings if len(r) >= 3]
    if not usable:
        return []
    areas = [_signed_area_moments(r)[0] for r in usable]
    outer_sign = math.copysign(1.0, max(areas, key=abs))
    outers = [i for i, a in enumerate(areas) if a != 0.0 and math.copysign(1.0, a) == outer_sign]
    groups: dict[int, list[int]] = {i: [] for i in outers}
    for i in range(len(areas)):
        if i in groups or areas[i] == 0.0:
            continue  # an outer ring, or a ring that encloses nothing
        x, y = float(usable[i][0][0]), float(usable[i][0][1])
        hosts = [o for o in outers if _inside(x, y, usable[o])]
        if hosts:
            groups[min(hosts, key=lambda o: abs(areas[o]))].append(i)
        else:
            groups[i] = []
    return [[_closed(usable[o]), *(_closed(usable[h]) for h in groups[o])] for o in sorted(groups)]


def polygon_wkb(rings: Sequence[Ring]) -> bytes | None:
    """ISO WKB (little-endian) Polygon, or MultiPolygon for several outer rings."""
    polys = polygons(rings)
    if not polys:
        return None

    def poly(p: list[list[tuple[float, float]]]) -> bytes:
        out = struct.pack("<BII", 1, 3, len(p))
        for ring in p:
            out += struct.pack("<I", len(ring))
            out += b"".join(struct.pack("<dd", x, y) for x, y in ring)
        return out

    if len(polys) == 1:
        return poly(polys[0])
    return struct.pack("<BII", 1, 6, len(polys)) + b"".join(poly(p) for p in polys)


def location(
    method: str, point: tuple[float, float] | None, rings: Sequence[Ring] | None = None
) -> dict[str, Any] | None:
    """The parcel_geometry columns for one parcel (without key, dates and provenance), or None
    without a valid point. `rings` given: the polygon is kept with its bounding box."""
    if method not in LOCATION_METHODS:
        raise ValueError(f"unknown location method {method!r}")
    if point is None:
        return None
    row: dict[str, Any] = {
        "lon": point[0], "lat": point[1], "location_method": method, "srid": SRID,
        "geom_wkb": None, "xmin": None, "ymin": None, "xmax": None, "ymax": None,
        "acres": None,
    }  # fmt: skip
    wkb = polygon_wkb(rings) if rings else None
    if wkb is not None and rings:
        row["geom_wkb"] = wkb
        row["xmin"], row["ymin"], row["xmax"], row["ymax"] = bbox(rings)
    return row
