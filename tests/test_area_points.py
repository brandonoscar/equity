"""Parcel point -> census tract / FMR area (rule area.point_in_polygon): the rule's rows on
synthetic squares, and a run over a small lake built from the recorded TIGER tracts (three
District of Columbia tracts) and pseudonymous parcel points."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched
from equity.adapters.federal.tiger_tracts import TigerTracts
from equity.area_points import RULE_ID, assign, main, run
from equity.flood_zones import Point
from equity.ingest import load_fetched
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate

FIX = Path(__file__).parent / "fixtures" / "adapters" / "us.census.tiger_tracts"
FIX = FIX / "state-11_limit-3.json"
CLOCK = fixed_clock(datetime(2026, 12, 11, tzinfo=UTC))
DAY = date(2026, 12, 11)


def _square(x: float, y: float, d: float) -> list[list[float]]:
    return [[x, y], [x, y + d], [x + d, y + d], [x + d, y], [x, y]]


def _boundary(row_id: str, geo_type: str, geoid: str, x: float, y: float, d: float,
              vintage: str = "v1") -> dict[str, Any]:  # fmt: skip
    return {"row_id": row_id, "source_id": "test.bounds", "geo_type": geo_type, "geoid": geoid,
            "vintage": vintage, "geom_rings": json.dumps([_square(x, y, d)]), "xmin": x,
            "ymin": y, "xmax": x + d, "ymax": y + d}  # fmt: skip


def _pt(n: int, lon: float, lat: float) -> Point:
    return Point("parcel", f"99001-TEST-{n}", "test.parcels", f"r{n}", "server_centroid", lon,
                 lat)  # fmt: skip


def test_assign_rows() -> None:
    bounds = [
        _boundary("t1", "tract", "99001000100", 0, 0, 2),
        _boundary("t2", "tract", "99001000200", 4, 0, 2),
        _boundary("f1", "hud_fmr_area", "NCNTY99001N99001", 0, 0, 10),
    ]
    pts = [_pt(1, 1, 1), _pt(2, 3, 1), _pt(3, 50, 50), _pt(4, 5, 1)]
    rows = assign(pts, bounds, "99001", DAY)
    got = sorted((r["subject_id"], r["geo_type"], r["geoid"]) for r in rows)
    assert got == [
        ("99001-TEST-1", "hud_fmr_area", "NCNTY99001N99001"),
        ("99001-TEST-1", "tract", "99001000100"),
        ("99001-TEST-2", "hud_fmr_area", "NCNTY99001N99001"),
        ("99001-TEST-2", "tract", None),  # inside the tracts' extent, in no tract
        ("99001-TEST-4", "hud_fmr_area", "NCNTY99001N99001"),
        ("99001-TEST-4", "tract", "99001000200"),
    ]  # 3: outside every extent, no rows
    one = next(r for r in rows if r["subject_id"] == "99001-TEST-1" and r["geo_type"] == "tract")
    assert one["boundary_row_id"] == "t1" and one["boundary_vintage"] == "v1"
    assert one["boundaries_loaded"] == 2 and one["rule_id"] == RULE_ID
    gap = next(r for r in rows if r["subject_id"] == "99001-TEST-2" and r["geo_type"] == "tract")
    assert gap["boundary_row_id"] is None and gap["boundary_vintage"] is None
    assert assign(pts, bounds, "99001", DAY) == rows
    assert len({r["row_id"] for r in rows}) == len(rows)


def test_two_vintages_each_get_a_row() -> None:
    bounds = [_boundary("a", "tract", "99001000100", 0, 0, 2, "tiger2024"),
              _boundary("b", "tract", "99001000100", 0, 0, 2, "tiger2025")]  # fmt: skip
    rows = assign([_pt(1, 1, 1)], bounds, "99001", DAY)
    assert sorted(r["boundary_vintage"] for r in rows) == ["tiger2024", "tiger2025"]


def _lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    fetched = Fetched(TigerTracts.source_id, FIX.as_uri(), datetime(2026, 12, 11, tzinfo=UTC),
                      200, FIX.read_bytes(), "application/json")  # fmt: skip
    db = tmp_path / "tiger.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    load_fetched(con, TigerTracts(), fetched, FIX, CLOCK)
    tracts = [dict(r.row) for r in TigerTracts().normalize(fetched) if r.table == "area_boundary"]
    con.close()
    export_part(db, lake / TigerTracts.source_id, "00000")
    # One point at each tract's published internal point, one far away.
    pts = [(t["intpt_lon"], t["intpt_lat"]) for t in tracts] + [(-80.0, 30.0)]
    db2 = tmp_path / "parcels.duckdb"
    con = connect(str(db2))
    migrate(con, CLOCK)
    load_rows(con, "source", [{"source_id": "test.parcels", "kind": "fixture",
                               "jurisdiction": "11001", "access_method": "fixture",
                               "base_url": "file://test", "terms_summary": "test",
                               "cost_model": "free"}], CLOCK)  # fmt: skip
    geo = [{"parcel_uid": f"11001-TEST-{n}", "lon": round(lon, 7), "lat": round(lat, 7),
            "location_method": "server_centroid", "srid": 4326,
            "valid_from": date(2026, 12, 11), "source_record_id": f"sr{n}",
            "source_id": "test.parcels", "jurisdiction": "11001", "record_key": f"TEST-{n}",
            "source_uri": "file://test", "retrieved_at": datetime(2026, 12, 11, tzinfo=UTC),
            "content_sha256": "0" * 64} for n, (lon, lat) in enumerate(pts, start=1)]  # fmt: skip
    load_rows(con, "parcel_geometry", geo, CLOCK)
    con.close()
    out = lake / "test.parcels" / "parcel_geometry"
    out.mkdir(parents=True)
    ro = duckdb.connect(str(db2), read_only=True)
    ro.execute(f"COPY parcel_geometry TO '{(out / '00000.parquet').as_posix()}' (FORMAT PARQUET)")
    ro.close()
    return lake


def test_run_writes_the_county_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = _lake(tmp_path)
    assert main(["--county", "11001", "--lake", str(lake)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["points"] == 4 and summary["rows"] == 3
    out = lake / TigerTracts.source_id / "point_in_area" / "11001.parquet"
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT subject_id, geo_type, geoid, boundary_vintage "
        f"FROM read_parquet('{out.as_posix()}') ORDER BY subject_id"
    ).fetchall()
    con.close()
    assert [r[0] for r in rows] == ["11001-TEST-1", "11001-TEST-2", "11001-TEST-3"]
    assert all(r[1] == "tract" and r[3] == "tiger2024" for r in rows)
    assert len({r[2] for r in rows}) == 3  # each internal point in its own tract
    assert run("11001", lake)["rows"] == 3
    assert main(["--county", "1101"]) == 2


def test_run_with_no_points(tmp_path: Path) -> None:
    assert run("99001", tmp_path)["points"] == 0
