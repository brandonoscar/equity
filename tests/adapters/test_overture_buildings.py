"""Overture building footprints: WKB reading, centroid and area, source attribution, and
normalize() on the recorded county extract."""

from __future__ import annotations

import math
import struct
from datetime import UTC, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.overture_buildings import (
    OvertureBuildings,
    WkbError,
    footprint_area_m2,
    footprint_centroid,
    parse_wkb,
    source_datasets,
)
from equity.geo import counties

FIX = (
    Path(__file__).parents[1]
    / "fixtures"
    / "adapters"
    / "us.overture.buildings"
    / "county-39163_limit-8.parquet"
)

Ring = list[tuple[float, float]]


def _poly_wkb(rings: list[Ring], order: str = "<") -> bytes:
    out = struct.pack(order + "BII", 1 if order == "<" else 0, 3, len(rings))
    for ring in rings:
        out += struct.pack(order + "I", len(ring))
        for x, y in ring:
            out += struct.pack(order + "dd", x, y)
    return out


def _multi_wkb(polys: list[list[Ring]]) -> bytes:
    return struct.pack("<BII", 1, 6, len(polys)) + b"".join(_poly_wkb(p) for p in polys)


def _square(x: float, y: float, d: float, clockwise: bool = False) -> Ring:
    ring = [(x, y), (x + d, y), (x + d, y + d), (x, y + d), (x, y)]
    return ring[::-1] if clockwise else ring


def test_parse_polygon_little_and_big_endian() -> None:
    ring = _square(-82.5, 39.2, 0.001)
    assert parse_wkb(_poly_wkb([ring])) == [[ring]]
    assert parse_wkb(_poly_wkb([ring], ">")) == [[ring]]


def test_parse_multipolygon_and_reject_others() -> None:
    a, b = _square(0, 0, 1), _square(5, 5, 1)
    assert parse_wkb(_multi_wkb([[a], [b]])) == [[a], [b]]
    point = struct.pack("<BIdd", 1, 1, 1.0, 2.0)
    with pytest.raises(WkbError, match="not a polygon"):
        parse_wkb(point)
    with pytest.raises(WkbError, match="trailing"):
        parse_wkb(_poly_wkb([a]) + b"\x00")


def test_area_of_a_square_at_the_equator() -> None:
    # 0.001 deg x 0.001 deg at the equator: 111.319 m (prime vertical) x 110.574 m (meridian).
    area = footprint_area_m2([[_square(0.0, -0.0005, 0.001)]])
    assert area == pytest.approx(111.3195 * 110.5743, rel=1e-4)


def test_area_ignores_ring_orientation_and_subtracts_holes() -> None:
    outer = _square(-82.0, 39.0, 0.001, clockwise=True)
    hole = _square(-82.0 + 0.00025, 39.0 + 0.00025, 0.0005)
    full = footprint_area_m2([[outer]])
    assert footprint_area_m2([[outer, hole]]) == pytest.approx(full * 0.75, rel=1e-6)
    two = footprint_area_m2([[outer], [_square(-81.0, 39.0, 0.001)]])
    assert two == pytest.approx(2 * full, rel=1e-3)
    # Shrinks roughly with cos(latitude) (the radii of curvature grow 1% by 60 degrees).
    north = footprint_area_m2([[_square(0.0, 59.9995, 0.001)]])
    assert north / footprint_area_m2([[_square(0.0, -0.0005, 0.001)]]) == pytest.approx(
        math.cos(math.radians(60)), rel=2e-2
    )


def test_centroid_weights_by_area_and_holes() -> None:
    assert footprint_centroid([[_square(10.0, 20.0, 2.0)]]) == pytest.approx((11.0, 21.0))
    # A hole in the left half moves the centroid right.
    cx, cy = footprint_centroid([[_square(0, 0, 4), _square(0.5, 1.5, 1.0, clockwise=True)]])
    assert cx > 2.0 and cy == pytest.approx(2.0)
    # Two equal parts: midway between them.
    assert footprint_centroid([[_square(0, 0, 1)], [_square(4, 0, 1)]]) == pytest.approx((2.5, 0.5))
    # No area: the mean of the vertices.
    flat = [(1.0, 1.0), (3.0, 1.0), (1.0, 1.0)]
    assert footprint_centroid([[flat]]) == pytest.approx((5 / 3, 1.0))


def test_source_datasets() -> None:
    ms = {"property": "", "dataset": "Microsoft ML Buildings"}
    osm = {"property": "", "dataset": "OpenStreetMap"}
    h = {"property": "/properties/height", "dataset": "Microsoft ML Buildings"}
    assert source_datasets([osm, h]) == (["OpenStreetMap"], "Microsoft ML Buildings")
    assert source_datasets([osm]) == (["OpenStreetMap"], "OpenStreetMap")
    assert source_datasets([ms, osm, ms]) == (["Microsoft ML Buildings", "OpenStreetMap"],
                                              "Microsoft ML Buildings")  # fmt: skip
    assert source_datasets(None) == ([], None)


def _fixture() -> Fetched:
    return Fetched(OvertureBuildings.source_id, FIX.as_uri(), datetime(2026, 12, 10, tzinfo=UTC),
                   200, FIX.read_bytes(), "application/vnd.apache.parquet")  # fmt: skip


def test_normalize_recorded_county_extract() -> None:
    rows = list(OvertureBuildings().normalize(_fixture()))
    facts = [r.row for r in rows if r.table == "building_footprint"]
    assert len(facts) == 8 and len(rows) == 16
    assert [f["building_uid"] for f in facts] == sorted(f["building_uid"] for f in facts)
    for f in facts:
        assert f["county_fips"] == "39163" and f["jurisdiction"] == "39163"
        assert f["release"] == "2026-11-18.0"
        assert 0 < f["footprint_m2"] < 100_000
        assert -82.8 < f["centroid_lon"] < -82.2 and 39.0 < f["centroid_lat"] < 39.4
        assert f["datasets"], f["building_uid"]
        assert (f["height_m"] is None) == (f["height_dataset"] is None)
    assert list(OvertureBuildings().normalize(_fixture())) == rows


def test_fetch_refuses_a_bad_county_before_any_request() -> None:
    with pytest.raises(ValueError, match="5 digits"):
        OvertureBuildings().fetch(FetchRequest({"county_fips": "39"}))


def test_partitions_are_every_county() -> None:
    parts = list(OvertureBuildings().partitions())
    assert len(parts) == len(counties())
    assert {"county_fips": "39163"} in parts
