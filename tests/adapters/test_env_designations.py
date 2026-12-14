"""Environmental sites and designations (V0040): the 2018 Opportunity Zone list, the 2010
TIGER tracts, the 2010-2020 tract relationship file, EPA NPL sites and boundaries, CIMC
brownfields, the ECHO Exporter and NWI wetlands. Parsers on synthetic input, normalize() on
the recorded fixtures (public lists, regulated businesses and polygons; nobody's home), and
the parcel point-in-polygon rule (env.point_in_polygon) on synthetic squares and a small
lake."""

from __future__ import annotations

import json
import struct
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.arcgis import ArcGISQuery
from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.federal.epa_sites import (
    SITE_COLUMNS,
    EchoFacilities,
    EpaCimcBrownfields,
    EpaNplBoundaries,
    EpaNplSites,
    coords,
    county_lookup,
    echo_fallback_id,
    echo_rows,
    epoch_date,
    id_list,
    link_text,
    mdy,
    money,
    site_row,
)
from equity.adapters.federal.fws_nwi import FwsNwi, parse_bbox, wetland_uid
from equity.adapters.federal.qoz_2018 import Qoz2018, acs_end_year, list_rows, listed_on
from equity.adapters.federal.tiger_tracts import TigerTracts2010
from equity.adapters.federal.tract_rel import TractRelationship2020, rel_rows
from equity.adapters.rows import RecordContext
from equity.adapters.shapefile import ShapefileError, record_boxes
from equity.env_points import LAYERS, RULE_ID, assign, main, run
from equity.flood_zones import Point
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.enums import AREA_MEASURES, ENV_LAYERS, ENV_PROGRAMS
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
DOCS = Path(__file__).parents[2] / "docs"
AT = datetime(2026, 12, 11, tzinfo=UTC)
CLOCK = fixed_clock(AT)
DAY = date(2026, 12, 11)


def _fetched(cls: type[Adapter], name: str) -> Fetched:
    path = FIX / cls.source_id / name
    return Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")


def _rows(cls: type[Adapter], name: str, table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in cls().normalize(_fetched(cls, name)) if r.table == table]


# --- docs ------------------------------------------------------------------------------------


def test_every_new_value_is_defined_in_the_docs() -> None:
    text = (DOCS / "definitions.md").read_text()
    for v in (*AREA_MEASURES, *ENV_PROGRAMS, *ENV_LAYERS, *SITE_COLUMNS, "flag"):
        assert f"`{v}`" in text, v
    assert (DOCS / "sources" / "environment-designations.md").is_file()


# --- Opportunity Zones 2018 ----------------------------------------------------------------


def test_qoz_parsers() -> None:
    assert listed_on("72119130102") == date(2019, 7, 15)
    assert listed_on("01001020700") == date(2018, 7, 9)
    assert acs_end_year("2011-2015") == 2015 and acs_end_year("2012\u20132016") == 2016
    assert acs_end_year("") is None and acs_end_year(None) is None
    with pytest.raises(Exception, match="header"):
        list_rows(_xlsx([["no", "header"]]))
    rows = list_rows(_xlsx([["title"], ["Click arrow\n\nState", "County", "Census Tract Number",
                                         "Tract Type", "ACS Data Source"],
                            ["Ohio", "Vinton", "39163964700", "Low-Income Community",
                             "2011-2015"]]))  # fmt: skip
    assert rows == [{"State": "Ohio", "County": "Vinton", "Census Tract Number": "39163964700",
                     "Tract Type": "Low-Income Community",
                     "ACS Data Source": "2011-2015"}]  # fmt: skip


def _xlsx(rows: list[list[str]]) -> bytes:
    """A one-sheet .xlsx with inline strings (what xlsx_rows reads)."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    def col(i: int) -> str:
        return chr(ord("A") + i)

    body = "".join(
        f'<row r="{r + 1}">' + "".join(
            f'<c r="{col(c)}{r + 1}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
            for c, v in enumerate(cells)) + "</row>"
        for r, cells in enumerate(rows))  # fmt: skip
    sheet = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/'
             f'spreadsheetml/2006/main"><sheetData>{body}</sheetData></worksheet>')  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def test_qoz_fixture() -> None:
    facts = _rows(Qoz2018, "sample-7.json", "area_fact")
    by = {(f["geoid"], f["measure"]): f for f in facts}
    assert {f["geoid"] for f in facts} >= {"01001020700", "72119130102", "72137122002"}
    assert all(f["geo_type"] == "tract" and f["vintage"] == "qoz_2018" for f in facts)
    one = by[("01001020700", "qoz_designated")]
    assert one["value"] == 1.0 and one["unit"] == "flag"
    assert one["period_start"] == one["period_end"] == date(2018, 7, 9)
    assert by[("01003010400", "qoz_contiguous_tract")]["value"] == 1.0  # Non-LIC Contiguous
    assert by[("01003010200", "qoz_contiguous_tract")]["value"] == 0.0
    pr = by[("72119130102", "qoz_eligibility_acs_end_year")]
    assert pr["value"] == 2016.0 and pr["period_start"] == date(2019, 7, 15)
    assert by[("01001020700", "qoz_designated")]["geo_name"] == "Autauga, Alabama"
    assert {f["measure"] for f in facts} <= set(AREA_MEASURES)


# --- Census tracts ---------------------------------------------------------------------------


def test_tiger_2010_fixture_and_urls() -> None:
    a = TigerTracts2010()
    assert a.file_url("39", 2010).endswith("/TIGER2010/TRACT/2010/tl_2010_39_tract10.zip")
    rows = _rows(TigerTracts2010, "state-11_limit-2.json", "area_boundary")
    assert len(rows) == 2
    assert all(r["vintage"] == "tiger2010" and len(r["geoid"]) == 11 for r in rows)
    assert all(r["geoid"].startswith("11001") and r["land_m2"] for r in rows)
    with pytest.raises(ValueError, match="2-digit FIPS"):
        a.fetch(FetchRequest({"state": "1"}))


def test_tract_relationship() -> None:
    text = ("﻿OID_TRACT_20|GEOID_TRACT_20|NAMELSAD_TRACT_20|AREALAND_TRACT_20|"
            "AREAWATER_TRACT_20|GEOID_TRACT_10|NAMELSAD_TRACT_10|AREALAND_TRACT_10|"
            "AREAWATER_TRACT_10|AREALAND_PART|AREAWATER_PART\n"
            "1|01001020501|Census Tract 205.01|6|0|01001020500|Census Tract 205|11|4|6|0\n"
            "2|39001000100|Census Tract 1|5|0|39001000100|Census Tract 1|5|0|5|0\n")  # fmt: skip
    rows = rel_rows(text.encode(), "01", None)
    assert [r["GEOID_TRACT_10"] for r in rows] == ["01001020500"]
    assert len(rel_rows(text.encode(), None, 1)) == 1
    facts = _rows(TractRelationship2020, "state-01_limit-8.json", "tract_relationship")
    assert len(facts) == 8
    split = [f for f in facts if f["tract_2010"] == "01001020500"]
    assert len(split) >= 2 and all(f["arealand_2010"] == split[0]["arealand_2010"]
                                   for f in split)  # fmt: skip
    assert all(f["relationship_vintage"] == "rel2020" for f in facts)


# --- EPA ---------------------------------------------------------------------------------------


def test_epa_parsers() -> None:
    assert mdy("03/31/1989") == date(1989, 3, 31) and mdy("2/30/2020") is None
    assert mdy("") is None and mdy(None) is None
    assert epoch_date(1719705600000) == date(2024, 6, 30) and epoch_date("x") is None
    assert epoch_date(True) is None
    assert money("1,234.5") == Decimal("1234.50") and money("") is None
    assert coords("-82.5", "40.1") == (-82.5, 40.1)
    assert coords("0", "0") == (None, None) and coords("", "40") == (None, None)
    assert coords("-200", "40") == (None, None)
    assert id_list("OH0001 OH0002, OH0001") == ["OH0001", "OH0002"] and id_list(None) == []
    assert county_lookup("OH", "Vinton") == "39163" and county_lookup("OH", "Nowhere") is None
    assert county_lookup(None, "Vinton") is None
    assert echo_fallback_id({"NPDES_IDS": "HIF015225"}) == "NPDES_IDS:HIF015225"
    assert echo_fallback_id({}) is None
    assert link_text('<a href="https://www.epa.gov/x" target="_blank">Yes</a>') == "Yes"
    assert link_text("No") == "No" and link_text(None) is None


def test_site_row_rejects_unknown_columns() -> None:
    fetched = Fetched("test.x", "file://x", AT, 200, b"{}", "application/json")
    ctx = RecordContext(fetched, "US", "k", "t", {})
    with pytest.raises(KeyError):
        site_row(ctx, "echo_facility", "1", nonsense=1)


def test_npl_sites_fixture() -> None:
    rows = {r["epa_id"]: r for r in _rows(EpaNplSites, "epa_ids-3.json", "env_site")}
    assert len(rows) == 3
    deleted = rows["AKD004904215"]
    assert deleted["program"] == "superfund_npl" and deleted["status"] == "Deleted NPL Site"
    assert deleted["site_uid"] == "superfund_npl:AKD004904215"
    assert deleted["npl_listed_on"] == date(1989, 3, 31)
    assert deleted["npl_deleted_on"] == date(1996, 7, 26)
    assert deleted["state_code"] == "AK" and deleted["county_fips"] == "02090"
    (proposed,) = [r for r in rows.values() if r["state_code"] == "CA"]
    assert proposed["status"] == "Proposed NPL Site" and proposed["npl_listed_on"] is None
    with pytest.raises(ValueError, match="12-character"):
        EpaNplSites()._where({"epa_ids": "x'; drop"})
    assert EpaNplSites()._where({}) == "1=1"


def test_npl_boundaries_fixture() -> None:
    rows = _rows(EpaNplBoundaries, "state-VT_limit-2.json", "env_site_boundary")
    assert len(rows) == 2
    for r in rows:
        assert r["site_uid"] == f"superfund_npl:{r['epa_id']}"
        assert r["coord_datum"] == "WGS84" and r["vertex_count"] >= 3
        assert r["xmin"] < r["xmax"] and json.loads(r["geom_rings"])
        assert "contact" not in json.dumps(r, default=str).lower()
    assert EpaNplBoundaries()._where({"state": "VT"}) == "STATE_CODE = 'VT'"
    with pytest.raises(ValueError, match="2-letter USPS"):
        EpaNplBoundaries()._where({"state": "Vermont"})


def test_cimc_brownfields_fixture() -> None:
    rows = _rows(EpaCimcBrownfields, "state-OH_limit-2.json", "env_site")
    assert len(rows) == 2
    for r in rows:
        assert r["program"] == "brownfield_acres" and r["program_site_id"].isdigit()
        assert r["state_code"] == "OH" and r["county_fips"] and r["county_fips"][:2] == "39"
        assert r["cimc_refreshed_on"] is not None and r["lon"] is not None
    assert "BF_PROPERTY_ID IS NOT NULL" in EpaCimcBrownfields()._where({"state": "OH"})
    with pytest.raises(ValueError, match="2-letter USPS"):
        EpaCimcBrownfields()._where({"state": "O"})


def test_echo_fixture() -> None:
    rows = {r["program_site_id"]: r for r in _rows(EchoFacilities, "state-HI_sample-4.json",
                                                   "env_site")}  # fmt: skip
    assert len(rows) == 4
    refinery = rows["110000486322"]
    assert refinery["registry_id"] == "110000486322" and refinery["coord_datum"] == "NAD83"
    assert "CAA" in refinery["echo_programs"] and refinery["fec_case_ids"]
    assert refinery["total_penalties_usd"] is not None and refinery["county_fips"] == "15003"
    assert all(i.split(":", 1)[0].endswith("_IDS") for i in refinery["echo_program_ids"])
    no_frs = rows["NPDES_IDS:HIF015225"]
    assert no_frs["registry_id"] is None
    assert no_frs["site_uid"] == "echo_facility:NPDES_IDS:HIF015225"


def test_echo_rows_filter_by_state() -> None:
    lines = iter(['"REGISTRY_ID","FAC_NAME","FAC_STATE","FAC_FORMAL_ACTION_COUNT"\n',
                  '"110000000001","ACME PLATING INC","OH","2"\n',
                  '"110000000002","ACME FOUNDRY INC","HI","0"\n',
                  '"110000000003","ACME OFFSHORE INC","","0"\n'])  # fmt: skip
    rows = echo_rows(lines, "OH", None)
    assert rows == [{"REGISTRY_ID": "110000000001", "FAC_NAME": "ACME PLATING INC",
                     "FAC_STATE": "OH", "FAC_FORMAL_ACTION_COUNT": "2"}]  # fmt: skip
    with pytest.raises(ValueError, match="unknown state partition"):
        EchoFacilities().fetch(FetchRequest({"state": "ZZ"}))


# --- NWI -------------------------------------------------------------------------------------


def test_nwi_fixture_and_helpers() -> None:
    rows = _rows(FwsNwi, "county-15007_limit-3.json", "wetland_area")
    assert len(rows) == 3
    for r in rows:
        assert r["fetch_county_fips"] == "15007" and r["jurisdiction"] == "15007"
        assert r["attribute"] and r["wetland_type"] and r["coord_datum"] == "WGS84"
        assert "{" not in r["wetland_uid"] and len(r["wetland_uid"]) == 36
    assert wetland_uid({"GlobalID": "{a7fb840d-5ef6-4b27-8417-7bd1382627aa}"}) == (
        "A7FB840D-5EF6-4B27-8417-7BD1382627AA"
    )
    assert wetland_uid({"GlobalID": "x"}) is None and wetland_uid({}) is None
    assert parse_bbox("-1,2,3,4") == (-1.0, 2.0, 3.0, 4.0)
    with pytest.raises(ValueError, match="bbox must be"):
        parse_bbox("3,2,1,4")
    assert FwsNwi().window({"county_fips": "15007", "bbox": "-1,2,3,4"}) == (-1.0, 2.0, 3.0, 4.0)
    with pytest.raises(ValueError, match="5 digits"):
        FwsNwi().fetch(FetchRequest({"county_fips": "1500"}))
    q = ArcGISQuery("u", "1=1", ("A",), ("A",), 5, envelope=(-1.0, 2.0, 3.0, 4.0)).params(0)
    assert q["geometry"] == "-1.0,2.0,3.0,4.0" and q["geometryType"] == "esriGeometryEnvelope"
    assert q["inSR"] == "4326" and "geometry" not in ArcGISQuery("u", "1", (), (), 1).params(0)


def test_record_boxes() -> None:
    header = struct.pack(">i", 9994) + b"\0" * 28 + struct.pack("<i", 5) + b"\0" * 64
    poly = struct.pack("<i4d", 5, 1.0, 2.0, 3.0, 4.0) + struct.pack("<ii", 1, 0) + b"\0\0\0\0"
    null = struct.pack("<i", 0) + b"\0\0\0\0"
    data = header + struct.pack(">ii", 1, len(poly) // 2) + poly
    data += struct.pack(">ii", 2, len(null) // 2) + null
    assert list(record_boxes(data)) == [(0, (1.0, 2.0, 3.0, 4.0)), (1, None)]
    with pytest.raises(ShapefileError):
        list(record_boxes(header[:50]))


# --- point in polygon ------------------------------------------------------------------------


def _square(x: float, y: float, d: float) -> list[list[float]]:
    return [[x, y], [x, y + d], [x + d, y + d], [x + d, y], [x, y]]


def _poly(uid: str, x: float, y: float, d: float, **extra: Any) -> dict[str, Any]:
    return {"row_id": f"row-{uid}", "source_id": "test.polys", "geom_rings":
            json.dumps([_square(x, y, d)]), "xmin": x, "ymin": y, "xmax": x + d,
            "ymax": y + d, **extra}  # fmt: skip


def _pt(n: int, lon: float, lat: float) -> Point:
    return Point("parcel", f"99001-TEST-{n}", "test.parcels", f"r{n}", "ring_centroid", lon,
                 lat)  # fmt: skip


def test_assign_wetlands_and_npl() -> None:
    npl, nwi = LAYERS
    wet = [_poly("W1", 0, 0, 2, wetland_uid="W1", attribute="PFO1A",
                 wetland_type="Freshwater Forested/Shrub Wetland"),
           _poly("W2", 4, 0, 2, wetland_uid="W2", attribute="PUBH",
                  wetland_type="Freshwater Pond")]  # fmt: skip
    pts = [_pt(1, 1, 1), _pt(2, 3, 1), _pt(3, 50, 50), _pt(4, 5, 1)]
    rows = assign(pts, nwi, wet, "99001", DAY)
    got = sorted((r["subject_id"], r["feature_uid"], r["attribute"]) for r in rows)
    assert got == [("99001-TEST-1", "W1", "PFO1A"), ("99001-TEST-2", None, None),
                   ("99001-TEST-4", "W2", "PUBH")]  # fmt: skip
    assert all(r["layer"] == "nwi_wetland" and r["rule_id"] == RULE_ID for r in rows)
    assert all(r["features_loaded"] == 2 and r["site_uid"] is None for r in rows)
    site = [_poly("B1", 0, 0, 10, boundary_uid="B1", site_uid="superfund_npl:XXD000000001")]
    nrows = assign(pts[:1], npl, site, "99001", DAY)
    assert nrows[0]["site_uid"] == "superfund_npl:XXD000000001"
    assert nrows[0]["attribute"] is None and nrows[0]["feature_uid"] == "B1"
    assert assign(pts, nwi, [], "99001", DAY) == []
    assert assign(pts, nwi, wet, "99001", DAY) == rows


def _lake(tmp_path: Path) -> Path:
    """Parcel points around the recorded NWI polygons, and the polygons, as a lake."""
    lake = tmp_path / "lake"
    fetched = _fetched(FwsNwi, "county-15007_limit-3.json")
    db = tmp_path / "nwi.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    rows = list(FwsNwi().normalize(fetched))
    from equity.ingest import load_fetched

    load_fetched(con, FwsNwi(), fetched, FIX / FwsNwi.source_id, CLOCK)
    con.close()
    export_part(db, lake / FwsNwi.source_id, "00000")
    polys = [r.row for r in rows if r.table == "wetland_area"]
    # A point at the first vertex's mean ring position of each polygon is not guaranteed to be
    # inside; use points far away and one at a box corner (outside or inside, the rule says).
    pts = [((p["xmin"] + p["xmax"]) / 2, (p["ymin"] + p["ymax"]) / 2) for p in polys]
    pts.append((-150.0, 10.0))
    db2 = tmp_path / "parcels.duckdb"
    con = connect(str(db2))
    migrate(con, CLOCK)
    load_rows(con, "source", [{"source_id": "test.parcels", "kind": "fixture",
                               "jurisdiction": "15007", "access_method": "fixture",
                               "base_url": "file://test", "terms_summary": "test",
                               "cost_model": "free"}], CLOCK)  # fmt: skip
    geo = [{"parcel_uid": f"15007-TEST-{n}", "lon": round(lon, 7), "lat": round(lat, 7),
            "location_method": "ring_centroid", "srid": 4326,
            "valid_from": DAY, "source_record_id": f"sr{n}",
            "source_id": "test.parcels", "jurisdiction": "15007", "record_key": f"TEST-{n}",
            "source_uri": "file://test", "retrieved_at": AT,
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
    assert main(["--county", "15007", "--lake", str(lake)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["points"] == 4
    assert summary["npl_site_boundary"]["rows"] == 0  # no NPL polygons loaded
    wet = summary["nwi_wetland"]
    assert wet["polygons"] == 3 and wet["rows"] == wet["in"] + wet["none"] >= 1
    out = lake / FwsNwi.source_id / "point_in_env_area" / "15007.parquet"
    con = duckdb.connect()
    got = con.execute(f"SELECT DISTINCT layer FROM read_parquet('{out.as_posix()}')").fetchall()
    con.close()
    assert got == [("nwi_wetland",)]
    assert run("15007", lake)["nwi_wetland"]["rows"] == wet["rows"]
    assert main(["--county", "1500"]) == 2


def test_run_with_no_points(tmp_path: Path) -> None:
    assert run("99001", tmp_path)["points"] == 0
