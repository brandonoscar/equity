"""Parcel point -> nearest published well in the county (rule well.nearest_in_county): the rule's
rows on synthetic points, the grid search against brute force, WKB polygons, and a run over a
small lake built from the recorded Ohio well fixture and pseudonymous parcel points."""

from __future__ import annotations

import json
import random
import struct
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equity.adapters.base import Fetched
from equity.adapters.parcel_location import polygon_wkb
from equity.adapters.wells import all_well_adapters
from equity.ingest import load_fetched
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate
from equity.well_distance import (
    RULE_ID,
    NearestIndex,
    Parcel,
    Well,
    haversine_m,
    link,
    main,
    run,
    wkb_rings,
)

CLOCK = fixed_clock(datetime(2026, 12, 11, tzinfo=UTC))
DAY = date(2026, 12, 11)
OHIO = next(c for c in all_well_adapters() if c.source_id == "oh.odnr.oil_gas_wells")
FIX = Path(__file__).parent / "fixtures" / "adapters" / OHIO.source_id / "limit-4.json"


def _well(n: int, lon: float, lat: float, listed: str | None = None) -> Well:
    return Well(f"w{n:03d}", f"wells:{n}", None, listed, lon, lat)


def _parcel(n: int, lon: float, lat: float,
            rings: tuple[list[tuple[float, float]], ...] | None = None) -> Parcel:  # fmt: skip
    return Parcel(f"99001-TEST-{n}", "test.parcels", f"p{n}", "server_centroid", lon, lat, rings)


def test_haversine() -> None:
    # one degree of latitude on the mean-radius sphere
    assert haversine_m(-81.0, 40.0, -81.0, 41.0) == pytest.approx(111_195.08, abs=0.01)
    assert haversine_m(-81.0, 40.0, -81.0, 40.0) == 0.0
    # one degree of longitude at 40N is shorter by cos(40)
    assert haversine_m(-81.0, 40.0, -80.0, 40.0) == pytest.approx(85_175, abs=5)


def test_grid_search_matches_brute_force() -> None:
    rnd = random.Random(7)  # noqa: S311 - reproducible test points
    wells = [_well(i, -81.5 + rnd.random() * 0.6, 40.2 + rnd.random() * 0.5) for i in range(400)]
    index = NearestIndex(wells)
    for _ in range(300):
        lon, lat = -81.8 + rnd.random() * 1.2, 40.0 + rnd.random() * 0.9
        got, d = index.nearest(lon, lat)
        want = min(wells, key=lambda w: (haversine_m(lon, lat, w.lon, w.lat), w.row_id))
        assert got.row_id == want.row_id
        assert d == pytest.approx(haversine_m(lon, lat, want.lon, want.lat))


def test_one_well_and_ties() -> None:
    index = NearestIndex([_well(2, -81.0, 40.0), _well(1, -81.0, 40.0)])
    w, d = index.nearest(-81.0, 40.1)
    assert w.row_id == "w001" and d == pytest.approx(11_119.5, abs=0.1)  # tie: lower row_id
    with pytest.raises(ValueError, match="no wells"):
        NearestIndex([])


def test_wkb_rings_round_trip() -> None:
    sq = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]
    far = [(5.0, 5.0), (5.0, 6.0), (6.0, 6.0), (6.0, 5.0), (5.0, 5.0)]
    rings = wkb_rings(polygon_wkb([sq]))
    assert rings is not None and len(rings) == 1 and rings[0][2] == (1.0, 1.0)
    multi = wkb_rings(polygon_wkb([sq, far]))
    assert multi is not None and len(multi) == 2
    # big-endian polygon
    be = struct.pack(">BII", 0, 3, 1) + struct.pack(">I", 5)
    be += b"".join(struct.pack(">dd", x, y) for x, y in sq)
    assert wkb_rings(be) == (sq,)
    assert wkb_rings(None) is None and wkb_rings(b"\x01\x01\x00") is None
    assert wkb_rings(struct.pack("<BIdd", 1, 1, 0.0, 0.0)) is None  # a point, not a polygon


def test_link_rows() -> None:
    sq = [(-81.01, 39.99), (-81.01, 40.01), (-80.99, 40.01), (-80.99, 39.99), (-81.01, 39.99)]
    parcels = [_parcel(1, -81.0, 40.0, (sq,)), _parcel(2, -81.0, 40.05)]
    wells = [_well(1, -81.0, 40.005), _well(2, -81.0, 40.1, "orphaned"),
             _well(3, -80.5, 40.0, "abandoned")]  # fmt: skip
    rows = link(parcels, wells, "test.wells", "99001", DAY)
    assert len(rows) == 2 and all(r["rule_id"] == RULE_ID for r in rows)
    a, b = rows
    assert a["nearest_well_row_id"] == "w001" and a["nearest_distance_m"] == pytest.approx(556.0)
    assert a["wells_searched"] == 3 and a["listed_wells_searched"] == 2
    assert a["nearest_listed_row_id"] == "w002" and a["nearest_listed_list"] == "orphaned"
    assert a["polygon_kept"] is True and a["wells_in_parcel"] == 1
    assert b["polygon_kept"] is False and b["wells_in_parcel"] is None
    assert b["nearest_well_row_id"] == "w001"
    assert b["nearest_listed_distance_m"] == pytest.approx(5559.8, abs=0.1)
    # no listed well: the listed columns stay empty
    plain = link(parcels[1:], wells[:1], "test.wells", "99001", DAY)[0]
    assert plain["listed_wells_searched"] == 0 and plain["nearest_listed_row_id"] is None
    assert link(parcels, [], "test.wells", "99001", DAY) == []


def _lake(tmp_path: Path) -> tuple[Path, list[tuple[float, float]]]:
    """The recorded Ohio wells (Adams County, 39001) and three parcel points near them."""
    lake = tmp_path / "lake"
    fetched = Fetched(OHIO.source_id, FIX.as_uri(), datetime(2026, 12, 11, tzinfo=UTC), 200,
                      FIX.read_bytes(), "application/json")  # fmt: skip
    db = tmp_path / "wells.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    load_fetched(con, OHIO(), fetched, FIX, CLOCK)
    wells = [(float(r.row["lon"]), float(r.row["lat"])) for r in OHIO().normalize(fetched)
             if r.table == "oil_gas_well" and r.row["county_fips"] == "39001"]  # fmt: skip
    con.close()
    export_part(db, lake / OHIO.source_id, "00000")
    db2 = tmp_path / "parcels.duckdb"
    con = connect(str(db2))
    migrate(con, CLOCK)
    load_rows(con, "source", [{"source_id": "test.parcels", "kind": "fixture",
                               "jurisdiction": "39001", "access_method": "fixture",
                               "base_url": "file://test", "terms_summary": "test",
                               "cost_model": "free"}], CLOCK)  # fmt: skip
    lon, lat = wells[0]
    box = [(lon - 0.001, lat - 0.001), (lon - 0.001, lat + 0.001), (lon + 0.001, lat + 0.001),
           (lon + 0.001, lat - 0.001), (lon - 0.001, lat - 0.001)]  # fmt: skip
    pts = [(lon, lat, polygon_wkb([box])), (lon + 0.01, lat, None), (lon, lat + 0.02, None)]
    geo = [{"parcel_uid": f"39001-TEST-{n}", "lon": round(x, 7), "lat": round(y, 7),
            "location_method": "ring_centroid" if wkb else "server_centroid", "srid": 4326,
            "geom_wkb": wkb, "valid_from": DAY, "source_record_id": f"sr{n}",
            "source_id": "test.parcels", "jurisdiction": "39001", "record_key": f"TEST-{n}",
            "source_uri": "file://test", "retrieved_at": datetime(2026, 12, 11, tzinfo=UTC),
            "content_sha256": "0" * 64}
           for n, (x, y, wkb) in enumerate(pts, start=1)]  # fmt: skip
    if pts[0][2] is not None:
        geo[0].update(xmin=box[0][0], ymin=box[0][1], xmax=box[2][0], ymax=box[2][1])
    load_rows(con, "parcel_geometry", geo, CLOCK)
    con.close()
    out = lake / "test.parcels" / "parcel_geometry"
    out.mkdir(parents=True)
    ro = duckdb.connect(str(db2), read_only=True)
    ro.execute(f"COPY parcel_geometry TO '{(out / '00000.parquet').as_posix()}' (FORMAT PARQUET)")
    ro.close()
    return lake, wells


def test_run_writes_the_county_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake, wells = _lake(tmp_path)
    assert len(wells) >= 2
    assert main(["--county", "39001", "--lake", str(lake)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["points"] == 3 and summary["polygons"] == 1
    assert summary["sources"][OHIO.source_id]["rows"] == 3
    out = lake / OHIO.source_id / "parcel_well_distance" / "39001.parquet"
    con = duckdb.connect()
    rows = con.execute(
        "SELECT parcel_uid, nearest_distance_m, wells_searched, polygon_kept, wells_in_parcel "
        f"FROM read_parquet('{out.as_posix()}') ORDER BY parcel_uid"
    ).fetchall()
    con.close()
    assert [r[0] for r in rows] == ["39001-TEST-1", "39001-TEST-2", "39001-TEST-3"]
    assert rows[0][1] == 0.0 and rows[0][3] is True and rows[0][4] >= 1
    assert all(r[2] == len(wells) for r in rows)
    assert rows[1][3] is False and rows[1][4] is None
    assert main(["--county", "3900"]) == 2


def test_run_with_no_points(tmp_path: Path) -> None:
    assert run("99001", tmp_path)["points"] == 0
