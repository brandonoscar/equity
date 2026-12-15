"""Minimal ESRI shapefile (.shp) reader for polygon layers: plain Python, no geometry library.

Only what a polygon layer needs (ESRI Shapefile Technical Description, 1998): the 100-byte
header, then one record per feature (big-endian record number and content length in 16-bit
words, then the little-endian shape). Shape types read: 0 (null shape: no geometry), 5
(Polygon), 15 (PolygonZ) and 25 (PolygonM); Z and M values are skipped. Record i of the .shp
is record i of the .dbf (adapters/dbf.py yields the same 0-based index), so attributes and
shapes pair by position, never by guess.

A polygon record is a list of rings of (x, y) points as stored: outer rings clockwise, holes
counter-clockwise, every ring closed (first point == last point). Point-in-polygon tests here
use the even-odd rule over all of a record's rings, so holes subtract whatever their winding.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator

Ring = list[tuple[float, float]]

FILE_CODE = 9994
POLYGON_TYPES = frozenset({5, 15, 25})


class ShapefileError(ValueError):
    pass


def shape_type(data: bytes) -> int:
    """The file's shape type from its header (5 = Polygon, 15 = PolygonZ, 25 = PolygonM)."""
    if len(data) < 100:
        raise ShapefileError("shapefile shorter than its 100-byte header")
    (code,) = struct.unpack_from(">i", data, 0)
    if code != FILE_CODE:
        raise ShapefileError(f"not a shapefile (file code {code})")
    (kind,) = struct.unpack_from("<i", data, 32)
    return int(kind)


def read_polygons(data: bytes) -> Iterator[tuple[int, list[Ring] | None]]:
    """Yield (0-based record index, rings or None for a null shape) for every record."""
    kind = shape_type(data)
    if kind not in POLYGON_TYPES:
        raise ShapefileError(f"shape type {kind} is not a polygon layer")
    pos = 100
    index = 0
    while pos + 8 <= len(data):
        _, words = struct.unpack_from(">ii", data, pos)
        start, end = pos + 8, pos + 8 + 2 * words
        if end > len(data) or words < 2:
            raise ShapefileError(f"record {index} runs past the end of the file")
        (rec_kind,) = struct.unpack_from("<i", data, start)
        if rec_kind == 0:
            yield index, None
        elif rec_kind in POLYGON_TYPES:
            yield index, _polygon(data, start + 4, end)
        else:
            raise ShapefileError(f"record {index}: shape type {rec_kind} in a polygon layer")
        pos = end
        index += 1


def _polygon(data: bytes, at: int, end: int) -> list[Ring]:
    nparts, npoints = struct.unpack_from("<ii", data, at + 32)
    at += 40
    if nparts < 0 or npoints < 0 or at + 4 * nparts + 16 * npoints > end:
        raise ShapefileError("polygon record is truncated")
    starts = list(struct.unpack_from(f"<{nparts}i", data, at))
    at += 4 * nparts
    flat = struct.unpack_from(f"<{2 * npoints}d", data, at)
    rings: list[Ring] = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < nparts else npoints
        if not 0 <= s <= e <= npoints:
            raise ShapefileError("polygon part offsets are out of order")
        rings.append([(flat[2 * j], flat[2 * j + 1]) for j in range(s, e)])
    return [r for r in rings if r]


def record_boxes(data: bytes) -> Iterator[tuple[int, tuple[float, float, float, float] | None]]:
    """Yield (0-based record index, (xmin, ymin, xmax, ymax) or None for a null shape) from
    each polygon record's own bounding box, without reading its points."""
    kind = shape_type(data)
    if kind not in POLYGON_TYPES:
        raise ShapefileError(f"shape type {kind} is not a polygon layer")
    pos = 100
    index = 0
    while pos + 8 <= len(data):
        _, words = struct.unpack_from(">ii", data, pos)
        start, end = pos + 8, pos + 8 + 2 * words
        if end > len(data) or words < 2:
            raise ShapefileError(f"record {index} runs past the end of the file")
        (rec_kind,) = struct.unpack_from("<i", data, start)
        if rec_kind == 0:
            yield index, None
        elif rec_kind in POLYGON_TYPES and start + 36 <= end:
            xmin, ymin, xmax, ymax = struct.unpack_from("<4d", data, start + 4)
            yield index, (xmin, ymin, xmax, ymax)
        else:
            raise ShapefileError(f"record {index}: shape type {rec_kind} in a polygon layer")
        pos = end
        index += 1
