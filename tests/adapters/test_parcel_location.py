"""Parcel locations: centroid math, WKB, point parsing, and the rows the parcel adapters write."""

from __future__ import annotations

import json
import struct
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.arcgis import ArcGISQuery
from equity.adapters.base import Fetched
from equity.adapters.parcel_location import (
    location,
    parse_point,
    point_of,
    polygon_wkb,
    polygons,
    ring_centroid,
    shape_of,
)
from equity.adapters.state_parcels import StateConfigError, adapter_for, load_config

AT = datetime(2026, 12, 11, 12, tzinfo=UTC)
# ArcGIS winding: outer rings clockwise, holes counter-clockwise.
SQUARE = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]
HOLE = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]
FAR = [[20, 20], [20, 30], [30, 30], [30, 20], [20, 20]]


def _shift(ring: list[list[int]], dx: float, dy: float) -> list[list[float]]:
    return [[x + dx, y + dy] for x, y in ring]


def test_ring_centroid_weights_by_area_and_subtracts_holes() -> None:
    assert ring_centroid([_shift(SQUARE, -90, 40)]) == (-85.0, 45.0)
    # 10x10 square minus a 2x2 hole centered (3, 3): (100*5 - 4*3) / 96 = 5.0833333
    got = ring_centroid([_shift(SQUARE, -90, 40), _shift(HOLE, -90, 40)])
    assert got == (round(-90 + 488 / 96, 7), round(40 + 488 / 96, 7))
    # Two equal parts: the centroid is between them (off both parcels' land; that is the rule).
    assert ring_centroid([_shift(SQUARE, -90, 40), _shift(FAR, -90, 40)]) == (-75.0, 55.0)
    # Winding direction does not matter for a single ring; unclosed rings are closed.
    assert ring_centroid([_shift(SQUARE[::-1], -90, 40)[:-1]]) == (-85.0, 45.0)


def test_ring_centroid_matches_an_arcgis_server_centroid() -> None:
    # One Arkansas parcel (2026-12-11): returnCentroid gave (-92.19827195117803, 36.3231768387).
    ring = [[-92.197555, 36.322914], [-92.197916, 36.322635], [-92.198988, 36.323401],
            [-92.198907, 36.323463], [-92.198593, 36.323706], [-92.198009, 36.323319],
            [-92.198059, 36.323282], [-92.197555, 36.322914]]  # fmt: skip
    assert ring_centroid([ring]) == (-92.1982719, 36.3231768)


def test_degenerate_and_out_of_range_give_no_point() -> None:
    assert ring_centroid([[[1, 1], [2, 2], [3, 3], [1, 1]]]) is None  # no area
    assert ring_centroid([[[1, 1], [2, 2]]]) is None
    assert ring_centroid([_shift(SQUARE, 1_000_000, 0)]) is None  # projected, not degrees
    assert point_of(0, 0) is None and point_of("x", 1) is None and point_of(None, 1) is None
    assert point_of(-200, 40) is None and point_of(-90, 91) is None
    assert point_of("-81.12345678", " 41.5 ") == (-81.1234568, 41.5)


def test_parse_point_forms() -> None:
    assert parse_point({"type": "Point", "coordinates": [-96.8, 32.78]}) == (-96.8, 32.78)
    assert parse_point({"latitude": "32.78", "longitude": "-96.8"}) == (-96.8, 32.78)
    assert parse_point({"x": -96.8, "y": 32.78}) == (-96.8, 32.78)
    assert parse_point('{"type":"Point","coordinates":[-96.8,32.78]}') == (-96.8, 32.78)
    assert parse_point(None) is None and parse_point("not json") is None
    assert parse_point({"type": "Polygon", "coordinates": [[[0, 0]]]}) is None


def test_polygons_group_holes_under_their_outer_ring() -> None:
    groups = polygons([SQUARE, HOLE, FAR])
    assert [len(g) for g in groups] == [2, 1]  # square with its hole; the far square alone
    wkb = polygon_wkb([SQUARE, HOLE])
    assert wkb is not None
    assert struct.unpack("<BII", wkb[:9]) == (1, 3, 2)  # little-endian Polygon, 2 rings
    multi = polygon_wkb([SQUARE, FAR])
    assert multi is not None and struct.unpack("<BII", multi[:9]) == (1, 6, 2)
    assert polygon_wkb([]) is None


def test_location_row_keeps_the_polygon_only_when_asked() -> None:
    rings = [_shift(SQUARE, -90, 40)]
    pt = ring_centroid(rings)
    row = location("ring_centroid", pt)
    assert row is not None and row["geom_wkb"] is None and row["xmin"] is None
    assert (row["lon"], row["lat"], row["srid"]) == (-85.0, 45.0, 4326)
    kept = location("ring_centroid", pt, rings)
    assert kept is not None and kept["geom_wkb"][:1] == b"\x01"
    assert (kept["xmin"], kept["ymin"], kept["xmax"], kept["ymax"]) == (-90, 40, -80, 50)
    assert location("ring_centroid", None) is None
    with pytest.raises(ValueError, match="unknown location method"):
        location("guess", pt)


def test_shape_of_arcgis_features() -> None:
    feat = {"attributes": {}, "centroid": {"x": -90.1, "y": 40.2},
            "geometry": {"rings": [SQUARE, []]}}  # fmt: skip
    assert shape_of(feat, "server_centroid") == {"centroid": [-90.1, 40.2]}
    assert shape_of(feat, "rings") == {"rings": [SQUARE]}
    assert shape_of({"geometry": {"x": 1, "y": 2}}, "point") == {"point": [1, 2]}
    assert shape_of({"attributes": {}}, "server_centroid") is None
    assert shape_of({"attributes": {}}, "rings") is None
    with pytest.raises(ValueError, match="unknown location mode"):
        shape_of(feat, "nope")


def test_query_params_ask_for_centroid_or_geometry() -> None:
    base = ("https://x.test/FeatureServer/0", "1=1", ("A",), ("OID",), 10)
    p = ArcGISQuery(*base).params(0)
    assert p["returnGeometry"] == "false" and "returnCentroid" not in p
    assert "geometryPrecision" not in p
    c = ArcGISQuery(*base, return_centroid=True, geometry_precision=7).params(0)
    assert (c["returnGeometry"], c["returnCentroid"], c["geometryPrecision"]) == (
        "false", "true", "7")  # fmt: skip
    g = ArcGISQuery(*base, return_geometry=True, geometry_precision=7).params(0)
    assert (g["returnGeometry"], g["outSR"], g["geometryPrecision"]) == ("true", "4326", "7")


# --- through the statewide parcel adapter ------------------------------------------------


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.parcels", "state": "WV", "layer_url": "https://x.test/FeatureServer/0",
        "order_by": "OID", "county": {"constant": "061"}, "fields": {"parcel_id": "PID"},
        "value_basis": "test",
        "terms": {"summary": "s", "checked_on": "2026-12-11", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "zz.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


def _geometry(cls, body: dict[str, Any]) -> dict[str, dict[str, Any]]:  # type: ignore[no-untyped-def]
    f = Fetched(cls.source_id, "fixture://zz", AT, 200, json.dumps(body).encode(), "")
    return {r.row["parcel_uid"]: dict(r.row) for r in cls().normalize(f)
            if r.table == "parcel_geometry"}  # fmt: skip


def test_server_centroid_rows(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, location="server_centroid")))
    body = {"attributes": [{"OID": 2, "PID": "A"}, {"OID": 1, "PID": "A"}, {"OID": 3, "PID": "B"},
                           {"OID": 4, "PID": "C"}],
            "shapes": [{"centroid": [-80.2, 39.6]}, {"centroid": [-80.1, 39.5]}, None,
                       {"centroid": [0, 0]}]}  # fmt: skip
    rows = _geometry(cls, body)
    assert list(rows) == ["54061-A"]  # B has no shape, C's (0, 0) is no location
    a = rows["54061-A"]
    assert (a["lon"], a["lat"], a["location_method"]) == (-80.1, 39.5, "server_centroid")
    assert a["valid_from"] == date(2026, 12, 11) and a["geom_wkb"] is None
    # A body recorded before locations were fetched yields none, and no error.
    assert _geometry(cls, {"attributes": body["attributes"]}) == {}


def test_rings_rows_use_every_part_and_keep_polygon(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, location="rings", keep_polygon=True)))
    body = {"attributes": [{"OID": 1, "PID": "A"}, {"OID": 2, "PID": "A"}],
            "shapes": [{"rings": [_shift(SQUARE, -90, 40)]},
                       {"rings": [_shift(FAR, -90, 40)]}]}  # fmt: skip
    a = _geometry(cls, body)["54061-A"]
    assert (a["lon"], a["lat"], a["location_method"]) == (-75.0, 55.0, "ring_centroid")
    assert struct.unpack("<BII", a["geom_wkb"][:9]) == (1, 6, 2)


def test_point_layer_and_point_columns(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, location="point")))
    rows = _geometry(cls, {"attributes": [{"OID": 1, "PID": "A"}],
                           "shapes": [{"point": [-76.5, 39.2]}]})  # fmt: skip
    assert rows["54061-A"]["location_method"] == "source_point"
    fields = {"parcel_id": "PID", "lat": "LAT", "lon": "LON"}
    cols = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    rows = _geometry(
        cols,
        {
            "attributes": [
                {"OID": 1, "PID": "A", "LAT": "34.05", "LON": -118.2},
                {"OID": 2, "PID": "B", "LAT": None, "LON": None},
            ]
        },
    )
    assert list(rows) == ["54061-A"]
    assert (rows["54061-A"]["lon"], rows["54061-A"]["lat"]) == (-118.2, 34.05)
    geo = adapter_for(load_config(_cfg(tmp_path, fields={"parcel_id": "PID", "point": "G"})))
    rows = _geometry(
        geo,
        {
            "attributes": [
                {"OID": 1, "PID": "A", "G": {"type": "Point", "coordinates": [-96.8, 32.7]}}
            ]
        },
    )
    assert rows["54061-A"]["lon"] == -96.8


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"location": "guess"}, "location must be one of"),
        ({"location": "rings", "fields": {"parcel_id": "P", "lat": "Y", "lon": "X"}}, "exclusive"),
        ({"fields": {"parcel_id": "P", "lat": "Y"}}, "go together"),
        ({"fields": {"parcel_id": "P", "lat": "Y", "lon": "X", "point": "G"}}, "not both"),
        ({"location": "server_centroid", "keep_polygon": True}, "keep_polygon needs"),
    ],
)
def test_location_config_errors(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(StateConfigError, match=message):
        load_config(_cfg(tmp_path, **over))


def test_location_rows_load(tmp_path: Path, empty_db) -> None:  # type: ignore[no-untyped-def]
    from equity.schema.clock import fixed_clock
    from equity.schema.load import LoadStats, load_rows

    cls = adapter_for(load_config(_cfg(tmp_path, location="rings", keep_polygon=True)))
    body = {
        "attributes": [{"OID": 1, "PID": "A"}],
        "shapes": [{"rings": [_shift(SQUARE, -90, 40), _shift(HOLE, -90, 40)]}],
    }
    f = Fetched(cls.source_id, "fixture://zz", AT, 200, json.dumps(body).encode(), "")
    rows = [r for r in cls().normalize(f) if r.table == "parcel_geometry"]
    clock = fixed_clock(AT)
    load_rows(empty_db, "parcel_geometry", [dict(r.row) for r in rows], clock)
    # The same point observed on a later date is unchanged, not a second current row.
    later = [{**dict(r.row), "valid_from": date(2027, 1, 5)} for r in rows]
    stats = LoadStats()
    load_rows(empty_db, "parcel_geometry", later, clock, stats)
    assert stats.unchanged == 1
    got = empty_db.execute(
        "SELECT count(*), any_value(location_method), any_value(valid_from) "
        "FROM parcel_geometry WHERE superseded_at IS NULL"
    ).fetchone()
    assert got == (1, "ring_centroid", date(2026, 12, 11))
