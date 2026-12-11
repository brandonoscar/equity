"""Flood zone assignment: the even-odd point-in-polygon index, the rule's rows, and a run over
a small lake built from the recorded NFHL package and pseudonymous parcel points."""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched
from equity.adapters.federal.fema_nfhl import FemaNfhl
from equity.flood_zones import RULE_ID, EdgeIndex, Point, assign, main, run
from equity.ingest import load_fetched
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate

FIX = Path(__file__).parent / "fixtures" / "adapters" / "us.fema.nfhl"
FIX = FIX / "05005C_20101203_sample.json"
CLOCK = fixed_clock(datetime(2026, 12, 11, tzinfo=UTC))
DAY = date(2026, 12, 11)

Ring = list[list[float]]


def _square(x: float, y: float, d: float) -> Ring:
    return [[x, y], [x, y + d], [x + d, y + d], [x + d, y], [x, y]]


def _brute(x: float, y: float, rings: Sequence[Sequence[Sequence[float]]]) -> bool:
    hit = False
    for ring in rings:
        for i in range(len(ring)):
            xa, ya = ring[i - 1]
            xb, yb = ring[i]
            if (ya > y) != (yb > y) and x < (xb - xa) * (y - ya) / (yb - ya) + xa:
                hit = not hit
    return hit


# --- the index --------------------------------------------------------------------------------


def test_holes_subtract_and_polygons_are_separate() -> None:
    donut = [_square(0, 0, 10), _square(4, 4, 2)[::-1]]
    idx = EdgeIndex([donut, [_square(20, 0, 5)], [_square(8, 8, 5)]])
    assert idx.containing(1, 1) == [0]
    assert idx.containing(5, 5) == []  # inside the hole
    assert idx.containing(22, 2) == [1]
    assert idx.containing(9, 9) == [0, 2]  # overlapping polygons both count
    assert idx.containing(-1, 5) == [] and idx.containing(5, 50) == []


def test_boundary_is_half_open() -> None:
    idx = EdgeIndex([[_square(0, 0, 1)]])
    assert idx.containing(0.5, 0.0) == [0]  # the south edge belongs to the polygon
    assert idx.containing(0.5, 1.0) == []  # the north edge does not
    assert idx.containing(0.0, 0.5) == [0]  # the west edge belongs to it
    assert idx.containing(1.0, 0.5) == []  # the east edge does not


def test_empty_index() -> None:
    assert EdgeIndex([]).containing(0, 0) == []
    assert EdgeIndex([[[[0, 0], [1, 0], [2, 0]]]]).containing(0.5, 0) == []  # no area


def test_index_agrees_with_brute_force_on_real_polygons() -> None:
    data = json.loads(FIX.read_bytes())
    polys = [f["rings"] for f in data["layers"]["S_FLD_HAZ_AR"]["features"]]
    idx = EdgeIndex(polys)
    rnd = random.Random(20261211)  # noqa: S311 - test points, not secrets
    checked = inside = 0
    for rings in polys:
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        for _ in range(60):
            x, y = rnd.uniform(min(xs), max(xs)), rnd.uniform(min(ys), max(ys))
            want = [i for i, p in enumerate(polys) if _brute(x, y, p)]
            assert idx.containing(x, y) == want
            checked += 1
            inside += bool(want)
    assert checked == 60 * len(polys) and inside > 100


# --- the rule ---------------------------------------------------------------------------------


def _area(row_id: str, uid: str, rings: list[Ring], zone: str, package: str) -> dict[str, Any]:
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return {"row_id": row_id, "area_uid": uid, "package_file": package,
            "package_date": date(2010, 12, 3), "dfirm_id": package[:6], "fld_zone": zone,
            "zone_subty": None, "sfha_tf": "T" if zone.startswith("A") else "F",
            "static_bfe": None, "v_datum": None, "depth": None, "len_unit": None,
            "geom_rings": json.dumps(rings), "xmin": min(xs), "ymin": min(ys),
            "xmax": max(xs), "ymax": max(ys)}  # fmt: skip


def _panel(row_id: str, uid: str, rings: list[Ring], package: str) -> dict[str, Any]:
    return {"row_id": row_id, "panel_uid": uid, "package_file": package, "firm_pan": uid,
            "eff_date": date(2010, 12, 3), "geom_rings": json.dumps(rings)}  # fmt: skip


def _pt(n: int, lon: float, lat: float, kind: str = "parcel") -> Point:
    method = "server_centroid" if kind == "parcel" else "building_centroid"
    return Point(kind, f"99001-TEST-{n}", "test.parcels", f"r{n}", method, lon, lat)


def test_assign_rows() -> None:
    pkg = "99001C_20200101.zip"
    areas = [
        _area("a1", "99001C-AE1", [_square(0, 0, 2)], "AE", pkg),
        _area("a2", "99001C-X1", [_square(5, 0, 2)], "X", pkg),
    ]
    panels = [_panel("p2", "99001C0002E", [_square(0, 0, 10)], pkg),
              _panel("p1", "99001C0001E", [_square(0, 0, 10)], "other.zip")]  # fmt: skip
    pts = [_pt(1, 1, 1), _pt(2, 6, 1, "building"), _pt(3, 3.5, 1), _pt(4, 50, 50)]
    rows = assign(pts, areas, panels, "99001", DAY)
    by = {r["subject_id"]: r for r in rows}
    assert sorted(by) == ["99001-TEST-1", "99001-TEST-2", "99001-TEST-3"]  # 4: no package
    one = by["99001-TEST-1"]
    assert (one["fld_zone"], one["sfha_tf"], one["in_hazard_area"]) == ("AE", "T", True)
    assert one["area_row_id"] == "a1" and one["packages_searched"] == [pkg]
    assert one["firm_pan"] == "99001C0002E"  # the panel from the zone's own package
    assert one["rule_id"] == RULE_ID and one["point_method"] == "server_centroid"
    assert by["99001-TEST-2"]["fld_zone"] == "X"
    assert by["99001-TEST-2"]["subject_kind"] == "building"
    gap = by["99001-TEST-3"]  # inside the package's extent, in no polygon
    assert gap["in_hazard_area"] is False and gap["fld_zone"] is None
    assert gap["area_row_id"] is None and gap["firm_pan"] == "99001C0001E"  # lowest uid
    assert assign(pts, areas, panels, "99001", DAY) == rows
    assert len({r["row_id"] for r in rows}) == len(rows)


# --- a run over a small lake ------------------------------------------------------------------


def _lake(tmp_path: Path) -> tuple[Path, list[tuple[float, float]]]:
    """us.fema.nfhl from the recorded package, and test.parcels with points: one inside each
    of two recorded polygons, one in the package extent but in no polygon, one far away."""
    lake = tmp_path / "lake"
    fetched = Fetched(FemaNfhl.source_id, FIX.as_uri(), datetime(2026, 12, 11, tzinfo=UTC),
                      200, FIX.read_bytes(), "application/json")  # fmt: skip
    db = tmp_path / "nfhl.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    load_fetched(con, FemaNfhl(), fetched, FIX, CLOCK)
    areas = [dict(r.row) for r in FemaNfhl().normalize(fetched) if r.table == "flood_hazard_area"]
    con.close()
    export_part(db, lake / "us.fema.nfhl", "00000")

    small = sorted(areas, key=lambda a: a["vertex_count"])[:2]
    pts: list[tuple[float, float]] = []
    for a in small:  # a point inside: the first inside point on a fine grid
        rings = json.loads(a["geom_rings"])
        grid = [(a["xmin"] + (a["xmax"] - a["xmin"]) * i / 40,
                 a["ymin"] + (a["ymax"] - a["ymin"]) * j / 40)
                for i in range(1, 40) for j in range(1, 40)]  # fmt: skip
        pts.append(next(p for p in grid if _brute(p[0], p[1], rings)))
    x0 = min(a["xmin"] for a in areas)
    y0 = min(a["ymin"] for a in areas)
    x1 = max(a["xmax"] for a in areas)
    y1 = max(a["ymax"] for a in areas)
    grid = [(x0 + (x1 - x0) * i / 50, y0 + (y1 - y0) * j / 50)
            for i in range(1, 50) for j in range(1, 50)]  # fmt: skip
    polys = [json.loads(a["geom_rings"]) for a in areas]
    pts.append(next(p for p in grid if not any(_brute(p[0], p[1], r) for r in polys)))
    pts.append((-80.0, 30.0))

    db2 = tmp_path / "parcels.duckdb"
    con = connect(str(db2))
    migrate(con, CLOCK)
    load_rows(con, "source", [{"source_id": "test.parcels", "kind": "fixture",
                               "jurisdiction": "05005", "access_method": "fixture",
                               "base_url": "file://test", "terms_summary": "test",
                               "cost_model": "free"}], CLOCK)  # fmt: skip
    geo = []
    for n, (lon, lat) in enumerate(pts, start=1):
        geo.append({"parcel_uid": f"05005-TEST-{n}", "lon": round(lon, 7), "lat": round(lat, 7),
                    "location_method": "server_centroid", "srid": 4326,
                    "valid_from": date(2026, 12, 11), "source_record_id": f"sr{n}",
                    "source_id": "test.parcels", "jurisdiction": "05005",
                    "record_key": f"TEST-{n}", "source_uri": "file://test",
                    "retrieved_at": datetime(2026, 12, 11, tzinfo=UTC),
                    "content_sha256": "0" * 64})  # fmt: skip
    load_rows(con, "parcel_geometry", geo, CLOCK)
    con.close()
    export_part_unchecked(db2, lake / "test.parcels")
    return lake, pts


def export_part_unchecked(db: Path, out: Path) -> None:
    """parcel_geometry rows straight to Parquet (the test's parcels have no fetch records,
    which the lake's provenance gate would rightly refuse)."""
    con = duckdb.connect(str(db), read_only=True)
    (out / "parcel_geometry").mkdir(parents=True)
    con.execute(f"COPY parcel_geometry TO '{(out / 'parcel_geometry' / '00000.parquet').as_posix()}' "  # noqa: E501
                "(FORMAT PARQUET)")  # fmt: skip
    con.close()


def test_run_writes_the_county_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake, _ = _lake(tmp_path)
    assert main(["--county", "05005", "--lake", str(lake)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["points"] == 4 and summary["rows"] == 3
    out = lake / "us.fema.nfhl" / "flood_zone_point" / "05005.parquet"
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT subject_id, in_hazard_area, fld_zone, firm_pan, packages_searched "
        f"FROM read_parquet('{out.as_posix()}') ORDER BY subject_id"
    ).fetchall()
    con.close()
    assert [r[0] for r in rows] == ["05005-TEST-1", "05005-TEST-2", "05005-TEST-3"]
    assert rows[0][1] is True and rows[1][1] is True and rows[2][1] is False
    assert rows[0][2] is not None and rows[2][2] is None
    assert all(r[4] == ["05005C_20101203.zip"] for r in rows)
    # A second run replaces the file with the same rows.
    assert run("05005", lake)["rows"] == 3
    assert main(["--county", "5005"]) == 2


def test_run_with_no_points(tmp_path: Path) -> None:
    assert run("99001", tmp_path)["points"] == 0
