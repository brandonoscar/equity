"""Parcel point -> nearest OSM substation (rule parcel_substation_distance) and the county count
of PJM queue requests (rule pjm_queue_county_count): the pure rules on synthetic points, and a
run over a small lake built from the synthetic adapter fixtures and pseudonymous parcels."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equity.adapters.base import Fetched
from equity.adapters.osm_substations import OsmSubstations
from equity.adapters.pjm_queue import PJMInterconnectionQueue
from equity.ingest import load_fetched
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate
from equity.substation_distance import (
    QUEUE_RULE_ID,
    RULE_ID,
    QueueRequest,
    Substation,
    county_count,
    link,
    main,
    run,
)
from equity.well_distance import Parcel, haversine_m

CLOCK = fixed_clock(datetime(2026, 12, 15, tzinfo=UTC))
DAY = date(2026, 12, 15)
EXTRACT = date(2026, 12, 14)
FIXTURES = Path(__file__).parent / "fixtures" / "adapters"


def _sub(n: int, lon: float, lat: float, state: str = "10") -> Substation:
    return Substation(f"s{n:03d}", f"osm:node/{n}", state, "distribution", EXTRACT, lon, lat)


def _parcel(n: int, lon: float, lat: float, fips: str = "10001") -> Parcel:
    return Parcel(f"{fips}-TEST-{n}", "test.parcels", f"p{n}", "server_centroid", lon, lat, None)


def test_link_rows() -> None:
    subs = [_sub(1, -75.5, 39.1), _sub(2, -75.5, 39.2), _sub(3, -76.0, 39.0, "24")]
    rows = link([_parcel(1, -75.5, 39.11)], subs, "test.osm", "10001", DAY)
    assert len(rows) == 1
    r = rows[0]
    assert r["rule_id"] == RULE_ID and r["subject_kind"] == "parcel"
    assert r["subject_id"] == "10001-TEST-1"
    res = json.loads(r["result"])
    assert res["nearest_facility_uid"] == "osm:node/1" and res["nearest_facility_row_id"] == "s001"
    assert res["nearest_distance_m"] == pytest.approx(round(haversine_m(-75.5, 39.11, -75.5,
                                                                        39.1), 1))  # fmt: skip
    assert res["substations_searched"] == 3 and res["state_fips_searched"] == ["10", "24"]
    assert res["extract_date"] == "2026-12-14" and res["nearest_substation_tag"] == "distribution"
    assert "near" not in json.dumps(res).replace("nearest", "")  # no near / far label
    assert json.loads(r["citations"]) == ["10001-TEST-1", "p1", "osm:node/1"]
    # a substation across the state line is found when nearer
    across = link([_parcel(2, -75.98, 39.0)], subs, "test.osm", "10001", DAY)
    assert json.loads(across[0]["result"])["nearest_facility_uid"] == "osm:node/3"
    # a county in a state the source did not load gets no row
    assert link([_parcel(3, -81.0, 40.0, "39001")], subs, "test.osm", "39001", DAY) == []
    assert link([_parcel(1, -75.5, 39.1)], [], "test.osm", "10001", DAY) == []
    # ties go to the lower row id
    tie = link([_parcel(4, -75.5, 39.15)], subs[:2], "test.osm", "10001", DAY)
    assert json.loads(tie[0]["result"])["nearest_facility_row_id"] == "s001"


def test_county_count() -> None:
    reqs = [QueueRequest("pjm-queue:B", "Solar", 100.0, None),
            QueueRequest("pjm-queue:A", "Solar", None, None),
            QueueRequest("pjm-queue:C", "Wind", 50.0, date(2024, 6, 30)),
            QueueRequest("pjm-queue:D", None, 20.5, None)]  # fmt: skip
    (row,) = county_count(reqs, "test.pjm", "39111", DAY)
    assert row["rule_id"] == QUEUE_RULE_ID and row["subject_kind"] == "county"
    res = json.loads(row["result"])
    assert res["requests"] == 4 and res["with_withdrawal_date"] == 1
    assert res["without_withdrawal_date"] == 3
    assert res["mw_energy_without_withdrawal_date"] == 120.5
    assert res["without_withdrawal_date_no_mw"] == 1
    assert res["without_withdrawal_date_by_fuel"] == {"(none printed)": 1, "Solar": 2}
    assert json.loads(row["citations"]) == ["pjm-queue:A", "pjm-queue:B", "pjm-queue:C",
                                            "pjm-queue:D"]  # fmt: skip
    assert county_count([], "test.pjm", "39111", DAY) == []


def _export(tmp_path: Path, lake: Path, cls: type, fixture: Path) -> None:
    fetched = Fetched(cls.source_id, fixture.as_uri(), datetime(2026, 12, 15, tzinfo=UTC), 200,
                      fixture.read_bytes(), "application/json")  # fmt: skip
    db = tmp_path / f"{cls.source_id}.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    load_fetched(con, cls(), fetched, fixture, CLOCK)
    con.close()
    export_part(db, lake / cls.source_id, "00000")


def _lake(tmp_path: Path) -> Path:
    """The synthetic OSM (Delaware, Maryland) and PJM (Monroe County, OH) fixtures, and parcel
    points in Kent County, DE (10001) and Monroe County, OH (39111)."""
    lake = tmp_path / "lake"
    _export(tmp_path, lake, OsmSubstations,
            FIXTURES / OsmSubstations.source_id / "limit-4.json")  # fmt: skip
    _export(tmp_path, lake, PJMInterconnectionQueue,
            FIXTURES / PJMInterconnectionQueue.source_id / "limit-5.json")  # fmt: skip
    db = tmp_path / "parcels.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    pts = [("10001", -75.5, 39.1), ("10001", -75.7, 39.45), ("39111", -81.1, 39.7)]
    for fips in ("10001", "39111"):
        load_rows(con, "source", [{"source_id": f"test.parcels.{fips}", "kind": "fixture",
                                   "jurisdiction": fips, "access_method": "fixture",
                                   "base_url": "file://test", "terms_summary": "test",
                                   "cost_model": "free"}], CLOCK)  # fmt: skip
    geo = [{"parcel_uid": f"{fips}-TEST-{n}", "lon": x, "lat": y,
            "location_method": "server_centroid", "srid": 4326, "geom_wkb": None,
            "valid_from": DAY, "source_record_id": f"sr{n}",
            "source_id": f"test.parcels.{fips}", "jurisdiction": fips, "record_key": f"T-{n}",
            "source_uri": "file://test", "retrieved_at": datetime(2026, 12, 15, tzinfo=UTC),
            "content_sha256": "0" * 64}
           for n, (fips, x, y) in enumerate(pts, start=1)]  # fmt: skip
    load_rows(con, "parcel_geometry", geo, CLOCK)
    con.close()
    out = lake / "test.parcels" / "parcel_geometry"
    out.mkdir(parents=True)
    ro = duckdb.connect(str(db), read_only=True)
    ro.execute(f"COPY parcel_geometry TO '{(out / '00000.parquet').as_posix()}' (FORMAT PARQUET)")
    ro.close()
    return lake


def test_run_writes_rule_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = _lake(tmp_path)
    assert main(["--county", "10001", "--county", "39111", "--lake", str(lake)]) == 0
    de, oh = (json.loads(line) for line in capsys.readouterr().out.splitlines())
    sid = OsmSubstations.source_id
    # two substations have points (the relation has none); both states searched
    assert de["points"] == 2 and de["substations"][sid]["searched"] == 2
    assert de["substations"][sid]["rows"] == 2
    assert oh["substations"][sid]["rows"] == 0  # Ohio is not in the OSM fixture
    assert oh["queue"][PJMInterconnectionQueue.source_id] == {"requests": 2, "rows": 1}
    con = duckdb.connect()
    got = con.execute(
        "SELECT subject_id, result FROM read_parquet('"
        + (lake / sid / "rule_output" / f"{RULE_ID}-10001.parquet").as_posix()
        + "') ORDER BY subject_id").fetchall()  # fmt: skip
    q = con.execute(
        "SELECT subject_id, result FROM read_parquet('"
        + (lake / PJMInterconnectionQueue.source_id / "rule_output"
           / f"{QUEUE_RULE_ID}-39111.parquet").as_posix() + "')").fetchall()  # fmt: skip
    con.close()
    first = json.loads(got[0][1])
    assert got[0][0] == "10001-TEST-1" and first["nearest_facility_uid"] == "osm:node/900000001"
    assert first["nearest_distance_m"] == pytest.approx(
        round(haversine_m(-75.5, 39.1, -75.5000002, 39.1000001), 1))  # fmt: skip
    assert json.loads(got[1][1])["nearest_facility_uid"] == "osm:way/900000002"
    res = json.loads(q[0][1])
    assert q[0][0] == "39111" and res["requests"] == 2 and res["with_withdrawal_date"] == 1
    assert res["mw_energy_without_withdrawal_date"] == 100.0
    assert main(["--county", "1000"]) == 2


def test_run_with_nothing_loaded(tmp_path: Path) -> None:
    report = run("99001", tmp_path)
    assert report["points"] == 0 and report["substations"] == {} and report["queue"] == {}
