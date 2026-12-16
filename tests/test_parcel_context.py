"""Parcel context (equity.parcel_context) on a tiny synthetic lake: listings on a parcel by
parcel id and by situs address, permit counts and job values, owner-name leads, the same-name
listings of --show, and the nearest parcels by point. Pseudonymized: TESTOWNER, TEST ST."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import parcel_context
from equity.search import show, show_parcel
from equity.search_index import FileSource, build, compact, connect, index_supplements

PARCELS = "oh.cuyahoga.parcels"  # county 39035
PERMITS = "oh.cleveland.building_permits"  # building_permit, county 39035, ISSUE_DATE
RENTALS = "ny.syracuse.rental_registry"  # rental_registry, county 36067, no parcel id
NY_PARCELS = "ny.statewide.parcels"
SUBJECT = "39035-TEST-1"
M_PER_DEG = 6_371_008.8 * math.pi / 180


def _write(lake: Path, sid: str, table: str, rows: list[dict[str, Any]]) -> None:
    out = lake / sid / table
    out.mkdir(parents=True, exist_ok=True)
    src = lake / f"_{sid}_{table}.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(src)])
    con.execute(f"COPY t TO '{out / '00000.parquet'}' (FORMAT parquet)")


def _finish(lake: Path, sid: str, counts: dict[str, int]) -> None:
    (lake / sid / "_counts.json").write_text(json.dumps(counts))


def _party(sid: str, pid: str, name: str, addr: str | None = None) -> dict[str, Any]:
    return {"party_id": pid, "raw_name": name, "party_kind": "unknown", "org_form": None,
            "address_id": addr, "source_id": sid, "jurisdiction": "39035",
            "superseded_at": None}  # fmt: skip


def _point(sid: str, uid: str, east_m: float, north_m: float) -> dict[str, Any]:
    lat = 41.5 + north_m / M_PER_DEG
    lon = -81.7 + east_m / (M_PER_DEG * math.cos(math.radians(41.5)))
    return {"row_id": f"g-{sid}-{uid}", "parcel_uid": uid, "lon": lon, "lat": lat,
            "location_method": "ring_centroid", "valid_to": None, "source_id": sid,
            "superseded_at": None}  # fmt: skip


def _inst(sid: str, uid: str, number: str, raw: str, on: str,
          value: float | None) -> dict[str, Any]:  # fmt: skip
    return {"instrument_uid": uid, "instrument_number": number, "doc_type": "OTHER",
            "doc_type_raw": raw, "recorded_on": on, "consideration": value,
            "principal_amount": None, "source_id": sid, "superseded_at": None}  # fmt: skip


@pytest.fixture
def ctx(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    lake = tmp_path / "lake"
    p = PARCELS
    _write(lake, p, "party", [_party(p, "o1", "TESTOWNER ALPHA", "a1"),
                              _party(p, "o2", "TESTOWNER BRAVO"),
                              _party(p, "o3", "TESTOWNER CHARLIE")])  # fmt: skip
    _write(lake, p, "owner_snapshot", [
        {"party_id": "o1", "parcel_uid": SUBJECT, "observed_on": "2026-11-01", "source_id": p,
         "superseded_at": None},
        {"party_id": "o2", "parcel_uid": "39035-TEST-2", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
        {"party_id": "o3", "parcel_uid": "39035-TEST-3", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
    ])  # fmt: skip
    _write(lake, p, "parcel", [
        {"parcel_uid": f"39035-TEST-{i}", "jurisdiction": "39035", "parid_raw": f"TEST-{i}",
         "situs_address_id": "a1" if i == 1 else None, "land_use_code": "510",
         "source_id": p, "superseded_at": None} for i in range(1, 8)
    ])  # fmt: skip
    _write(lake, p, "address", [
        {"address_id": "a1", "line1": "1 TEST ST", "city": "TESTVILLE", "state": "OH",
         "zip5": "44101"},
    ])  # fmt: skip
    _write(lake, p, "parcel_geometry", [
        _point(p, SUBJECT, 0, 0),
        _point(p, "39035-TEST-2", 10, 0),  # 10 m east
        _point(p, "39035-TEST-3", 0, 25),  # 25 m north
        _point(p, "39035-TEST-4", 0, -60),
        _point(p, "39035-TEST-5", 400, 0),
        _point(p, "39035-TEST-6", 1500, 0),
        _point(p, "39035-TEST-7", 5000, 0),  # beyond max_m
        _point(p, "39035-TEST-9", 0, 0) | {"superseded_at": "2026-02-01T00:00:00Z"},  # old row
    ])  # fmt: skip
    _finish(lake, p, {"party": 3, "owner_snapshot": 3, "parcel": 7, "parcel_geometry": 8})
    # a second geometry source puts TEST-5 nearer: a neighbour's distance is its nearest point
    g = "oh.statewide.parcels"
    _write(lake, g, "parcel_geometry", [_point(g, "39035-TEST-5", 40, 0)])
    _write(lake, g, "parcel", [
        {"parcel_uid": "39035-TEST-5", "jurisdiction": "39035", "parid_raw": "TEST-5",
         "situs_address_id": None, "land_use_code": "510", "source_id": g,
         "superseded_at": None}])  # fmt: skip
    _finish(lake, g, {"parcel_geometry": 1, "parcel": 1})
    b = PERMITS
    _write(lake, b, "instrument", [
        _inst(b, "pm1", "B24-000001", "Residential Alteration", "2024-03-01", 12000.0),
        _inst(b, "pm2", "B24-000002", "Roof", "2024-09-15", None),
        _inst(b, "pm3", "B25-000003", "Electrical", "2025-01-10", 3500.5),
    ])  # fmt: skip
    _write(lake, b, "instrument_parcel", [
        {"instrument_uid": u, "parcel_uid": SUBJECT, "method": "index_parcel_id",
         "source_id": b, "superseded_at": None} for u in ("pm1", "pm2", "pm3")])  # fmt: skip
    _write(lake, b, "party", [_party(b, "c1", "TESTOWNER ALPHA"),
                              _party(b, "c2", "TESTBUILDER CO LLC")])  # fmt: skip
    _write(lake, b, "instrument_party", [
        {"instrument_uid": "pm1", "party_id": "c1", "role": "other", "source_id": b,
         "superseded_at": None},
        {"instrument_uid": "pm3", "party_id": "c2", "role": "other", "source_id": b,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, b, "instrument_fact", [
        {"instrument_uid": "pm1", "fact": "permit_status", "value_num": None,
         "value_date": None, "value_text": "Issued", "source_field": "CURRENT_TASK_STATUS",
         "source_id": b, "superseded_at": None}])  # fmt: skip
    _finish(lake, b, {"instrument": 3, "instrument_parcel": 3, "party": 2,
                      "instrument_party": 2, "instrument_fact": 1})  # fmt: skip
    # a NY parcel and a rental registry row that names no parcel, only the property address
    n = NY_PARCELS
    _write(lake, n, "parcel", [
        {"parcel_uid": "36067-TEST-1", "jurisdiction": "36067", "parid_raw": "TEST-NY-1",
         "situs_address_id": "a9", "land_use_code": "210", "source_id": n,
         "superseded_at": None}])  # fmt: skip
    _write(lake, n, "address", [
        {"address_id": "a9", "line1": "100 TEST STREET", "city": "SYRACUSE", "state": "NY",
         "zip5": "13202"}])  # fmt: skip
    _finish(lake, n, {"parcel": 1, "address": 1})
    r = RENTALS
    _write(lake, r, "instrument", [
        _inst(r, "rr1", "TEST-SBL-1", "Syracuse rental registry property", "2026-11-25", None),
    ])  # fmt: skip
    _write(lake, r, "party", [
        {**_party(r, "x1", "CITED PROPERTY", "a10"), "jurisdiction": "36067"},
        {**_party(r, "x2", "TESTOWNER DELTA"), "jurisdiction": "36067"},
    ])  # fmt: skip
    _write(lake, r, "address", [
        {"address_id": "a10", "line1": "100 TEST ST", "city": "SYRACUSE", "state": "NY",
         "zip5": "13202"}])  # fmt: skip
    _write(lake, r, "instrument_party", [
        {"instrument_uid": "rr1", "party_id": pid, "role": "other", "source_id": r,
         "superseded_at": None} for pid in ("x1", "x2")])  # fmt: skip
    _finish(lake, r, {"instrument": 1, "party": 2, "address": 1, "instrument_party": 2})
    con = connect(tmp_path / "ctx.duckdb")
    src = FileSource(lake)
    build(con, src, log=lambda _m: None)
    index_supplements(con, src, log=lambda _m: None)
    compact(con)
    return con


def test_config_lists_only_known_kinds_and_real_sources() -> None:
    cfg = parcel_context.load()
    assert set(cfg.kinds.values()) <= set(parcel_context.KINDS)
    root = Path(parcel_context.CONFIG_DIR) / "liens"
    assert all((root / f"{s}.yaml").exists() for s in cfg.kinds)  # every listed source exists
    assert cfg.k == 5 and cfg.max_m > 0


def test_bad_config_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "pc.yaml"
    bad.write_text("listing_kinds:\n  rental: [a.b.c]\n")
    with pytest.raises(ValueError, match="unknown listing kind"):
        parcel_context.load(bad)
    bad.write_text("listing_kinds:\n  rental_registry: [a.b.c, a.b.c]\n")
    with pytest.raises(ValueError, match="twice"):
        parcel_context.load(bad)


def test_supplements_keep_points_and_only_listed_numbers(ctx: duckdb.DuckDBPyConnection) -> None:
    pts = ctx.execute("SELECT count(*), count(DISTINCT parcel_uid) FROM parcel_points").fetchone()
    assert pts == (8, 7)  # the superseded point is left out
    nums = ctx.execute("SELECT source_id, instrument_number FROM listing_numbers "
                       "ORDER BY 2").fetchall()  # fmt: skip
    assert nums == [(PERMITS, "B24-000001"), (PERMITS, "B24-000002"), (PERMITS, "B25-000003"),
                    (RENTALS, "TEST-SBL-1")]  # fmt: skip
    assert ctx.execute("SELECT source_id, instrument_uid FROM listing_sites").fetchall() == [
        (RENTALS, "rr1")]  # fmt: skip


def test_permits_on_a_parcel_counted_by_year_with_job_value(
    ctx: duckdb.DuckDBPyConnection,
) -> None:
    (p,) = [r for r in show_parcel(ctx, SUBJECT) if r["source_id"] == PARCELS]
    permits = p["context"]["listings"]["building_permit"]
    assert permits["listings"] == 3
    assert permits["sources_searched"] == [PERMITS] and permits["sources_found"] == [PERMITS]
    assert permits["by_year"] == {"2024": 2, "2025": 1}
    assert (permits["first_dated_on"], permits["last_dated_on"]) == (
        date(2024, 3, 1), date(2025, 1, 10))  # fmt: skip
    # summed only where printed: the roof permit prints no job value
    assert permits["job_value_total"] == 15500.5 and permits["job_value_listings"] == 2
    newest = permits["rows"][0]
    assert (newest["ref"], newest["instrument_number"], newest["date_field"]) == (
        f"{PERMITS}:pm3", "B25-000003", "ISSUE_DATE")  # fmt: skip
    assert newest["basis"] == "parcel_link" and newest["fetch_day"] is False
    first = permits["rows"][-1]
    assert first["facts"] == {"permit_status": "Issued"}
    # a party with an owner's name key is a same-name lead on the parcel, never identity
    assert first["parties"] == [{"ref": f"{PERMITS}:c1", "raw_name": "TESTOWNER ALPHA",
                                 "role": "other", "owner_name_key": True}]  # fmt: skip
    assert newest["parties"][0]["owner_name_key"] is False
    assert permits["owner_name_key_listings"] == 1
    # no rental source covers this county: the kind is absent, not a "no"
    assert "rental_registry" not in p["context"]["listings"]
    assert set(p["context"]["not_computed"]) == {"adjacent", "landlocked"}


def test_rental_registry_found_by_situs_address(ctx: duckdb.DuckDBPyConnection) -> None:
    (p,) = show_parcel(ctx, "36067-TEST-1")
    rr = p["context"]["listings"]["rental_registry"]
    assert rr["listings"] == 1 and rr["sources_searched"] == [RENTALS]
    (row,) = rr["rows"]
    assert row["basis"] == "situs_address" and row["instrument_number"] == "TEST-SBL-1"
    # the registry prints no date: the row is dated the day the list was fetched
    assert row["fetch_day"] is True and row["dated_on"] == date(2026, 11, 25)
    assert [x["raw_name"] for x in row["parties"]] == ["TESTOWNER DELTA"]  # property not a party


def test_nearest_parcels_by_point_with_owners(ctx: duckdb.DuckDBPyConnection) -> None:
    (p,) = [r for r in show_parcel(ctx, SUBJECT) if r["source_id"] == PARCELS]
    near = p["context"]["nearest"]
    assert (near["k"], near["max_m"]) == (5, 2000.0)
    (pt,) = near["points"]
    got = [(n["parcel_uid"], n["distance_m"]) for n in pt["neighbors"]]
    assert [u for u, _d in got] == ["39035-TEST-2", "39035-TEST-3", "39035-TEST-5",
                                    "39035-TEST-4", "39035-TEST-6"]  # fmt: skip
    assert [round(d) for _u, d in got] == [10, 25, 40, 60, 1500]
    assert pt["neighbors"][2]["point_source_id"] == "oh.statewide.parcels"
    assert pt["neighbors"][0]["owners"] == [
        {"ref": f"{PARCELS}:o2", "raw_name": "TESTOWNER BRAVO"}]  # fmt: skip
    # k is a search setting: fewer asked, fewer listed; nothing past max_m is searched
    (p2,) = [r for r in show_parcel(ctx, SUBJECT, nearest=2) if r["source_id"] == PARCELS]
    assert [n["parcel_uid"] for n in p2["context"]["nearest"]["points"][0]["neighbors"]] == [
        "39035-TEST-2", "39035-TEST-3"]  # fmt: skip
    far = parcel_context.nearest(ctx, {SUBJECT}, k=10, max_m=2000)
    assert far is not None
    assert "39035-TEST-7" not in parcel_context.neighbor_uids(far)


def test_same_name_listings_on_show(ctx: duckdb.DuckDBPyConnection) -> None:
    e = show(ctx, f"{PARCELS}:o1")
    assert e is not None
    assert [(r["kind"], r["ref"], r["basis"], r["parcel_uids"]) for r in e.listings_same_name] == [
        ("building_permit", f"{PERMITS}:pm1", "same_name_key", [SUBJECT])]  # fmt: skip
    assert parcel_context.same_name_listings(ctx, "TESTOWNER") == []  # one word names no one


def test_old_index_without_context_tables(tmp_path: Path) -> None:
    con = duckdb.connect(str(tmp_path / "old.duckdb"))
    con.execute("CREATE TABLE sources (source_id VARCHAR)")
    assert parcel_context.nearest(con, {SUBJECT}) is None
    assert parcel_context.listing_numbers(con, {"x"}) == {}
