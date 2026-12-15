"""FEMA NFHL: inventory page, shapefile and range-read zip readers, and normalize() on a
recorded package (a few real polygons of Baxter County, AR, 05005C_20101203)."""

from __future__ import annotations

import io
import json
import struct
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.fema_nfhl import (
    INVENTORY,
    FemaNfhl,
    datum_of,
    jurisdiction,
    layer_features,
    package_date,
    parse_inventory,
)
from equity.adapters.http import RangeClient
from equity.adapters.remote_zip import Fetcher, RemoteZipError, parse_directory, read_members
from equity.adapters.shapefile import ShapefileError, read_polygons

FIX = (
    Path(__file__).parents[1]
    / "fixtures"
    / "adapters"
    / "us.fema.nfhl"
    / "05005C_20101203_sample.json"
)
NAD83 = (
    'GEOGCS["GCS_North_American_1983",DATUM["D_North_American_1983",SPHEROID["GRS_1980",'
    '6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)
ROBOTS = "User-agent: *\nDisallow: /*?*\nDisallow: /arcgis\n"

Ring = list[tuple[float, float]]


def _square(x: float, y: float, d: float, clockwise: bool = True) -> Ring:
    ring = [(x, y), (x, y + d), (x + d, y + d), (x + d, y), (x, y)]
    return ring if clockwise else ring[::-1]


def shp_bytes(records: list[list[Ring] | None]) -> bytes:
    """A Polygon (type 5) shapefile; None is a null shape."""
    body = b""
    for i, rings in enumerate(records, start=1):
        if rings is None:
            content = struct.pack("<i", 0)
        else:
            pts = [p for r in rings for p in r]
            starts, at = [], 0
            for r in rings:
                starts.append(at)
                at += len(r)
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            content = struct.pack("<i4dii", 5, min(xs), min(ys), max(xs), max(ys), len(rings),
                                  len(pts))  # fmt: skip
            content += struct.pack(f"<{len(starts)}i", *starts)
            content += b"".join(struct.pack("<2d", x, y) for x, y in pts)
        body += struct.pack(">ii", i, len(content) // 2) + content
    header = struct.pack(">i20xi", 9994, (100 + len(body)) // 2) + struct.pack("<ii", 1000, 5)
    header += b"\0" * (100 - len(header))
    return header + body


def dbf_bytes(
    fields: list[str], rows: list[Mapping[str, str]], deleted: frozenset[int] = frozenset()
) -> bytes:
    """dBASE III with character fields of width 40."""
    width = 40
    header_len = 32 + 32 * len(fields) + 1
    record_len = 1 + width * len(fields)
    out = struct.pack("<B3BIHH20x", 3, 126, 12, 11, len(rows), header_len, record_len)
    for f in fields:
        out += f.encode().ljust(11, b"\0") + b"C" + b"\0" * 4 + bytes([width]) + b"\0" * 15
    out += b"\r"
    for i, r in enumerate(rows):
        out += b"*" if i in deleted else b" "
        out += b"".join(str(r.get(f, "")).encode().ljust(width) for f in fields)
    return out + b"\x1a"


# --- small helpers -------------------------------------------------------------------------


def test_package_date_jurisdiction_and_datum() -> None:
    assert package_date("05005C_20101203.zip") == date(2010, 12, 3)
    assert jurisdiction("05005C") == "05005"
    assert jurisdiction("510183") == "51"
    assert jurisdiction("72000C") == "72"
    assert datum_of(NAD83) == "NAD83"
    assert datum_of('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984"]]') == "WGS84"
    assert datum_of('PROJCS["NAD_1983_UTM_Zone_15N",GEOGCS["GCS_North_American_1983"]]') is None
    assert datum_of("") is None


INVENTORY_HTML = """
<table><thead><tr style="border:1px;"><th>Item ID</th></tr></thead><tbody>
<tr>
  <td scope="row"><center class="txt12">05005C-NFHL</center></td>
  <td><center class="txt12"><span style="display:none;">BAXTER COUNTY</span> BAXTER COUNTY
  </center></td>
  <td><center class="txt12">ARKANSAS</center></td>
  <td><center class="txt12"><span style="display:none;">Fri Dec 03 00:00:00 EST 2010</span>
    Fri Dec 03 00:00:00 EST 2010</center></td>
  <td><center class="txt12">10MB</center></td>
  <td><center><a href="Download/ProductsDownLoadServlet?DFIRMID=05005C&state=ARKANSAS&county=BAXTER COUNTY&fileName=05005C_20101203.zip">z</a></center></td>
</tr>
<tr>
  <td scope="row"><center class="txt12">510183-NFHL</center></td>
  <td><center class="txt12">CITY OF TESTVILLE</center></td>
  <td><center class="txt12">VIRGINIA</center></td>
  <td><center class="txt12">Mon Jan 02 00:00:00 EST 2023</center></td>
  <td><center class="txt12">3MB</center></td>
  <td><center><a href="Download/ProductsDownLoadServlet?DFIRMID=510183&fileName=510183_20230102.zip">z</a></center></td>
</tr>
</tbody></table>
"""  # noqa: E501 - the page's own long links


def test_parse_inventory() -> None:
    inv = parse_inventory(INVENTORY_HTML)
    assert sorted(inv) == ["05005C", "510183"]
    assert inv["05005C"] == {
        "item_id": "05005C-NFHL", "name": "BAXTER COUNTY", "state": "ARKANSAS",
        "update_date": "Fri Dec 03 00:00:00 EST 2010", "size": "10MB",
        "file": "05005C_20101203.zip",
    }  # fmt: skip
    assert inv["510183"]["file"] == "510183_20230102.zip"


# --- shapefile -----------------------------------------------------------------------------


def test_read_polygons_parts_holes_and_null_shapes() -> None:
    outer, hole = _square(0, 0, 10), _square(4, 4, 2, clockwise=False)
    data = shp_bytes([[outer, hole], None, [_square(20, 20, 1)]])
    got = list(read_polygons(data))
    assert got == [(0, [outer, hole]), (1, None), (2, [_square(20, 20, 1)])]


def test_read_polygons_rejects_other_files() -> None:
    with pytest.raises(ShapefileError, match="header"):
        list(read_polygons(b"short"))
    bad = bytearray(shp_bytes([[_square(0, 0, 1)]]))
    struct.pack_into("<i", bad, 32, 1)  # a point layer
    with pytest.raises(ShapefileError, match="not a polygon"):
        list(read_polygons(bytes(bad)))
    truncated = shp_bytes([[_square(0, 0, 1)]])[:-20]
    with pytest.raises(ShapefileError, match="past the end"):
        list(read_polygons(truncated))


def test_layer_features_pairs_records_by_position() -> None:
    shp = shp_bytes([[_square(0, 0, 1)], None, [_square(5, 5, 1)], [_square(9, 9, 1)]])
    rows = [{"FLD_ZONE": "AE"}, {"FLD_ZONE": "X"}, {"FLD_ZONE": "A"}, {"FLD_ZONE": "VE"}]
    feats = layer_features(shp, dbf_bytes(["FLD_ZONE"], rows, deleted=frozenset({3})))
    assert [(f["record"], f["attributes"]["FLD_ZONE"]) for f in feats] == [(0, "AE"), (2, "A")]
    assert feats[1]["rings"] == [[[5, 5], [5, 6], [6, 6], [6, 5], [5, 5]]]


# --- range-read zip ------------------------------------------------------------------------


def _zip(members: Mapping[str, bytes], stored: frozenset[str] = frozenset()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            kind = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
            zf.writestr(name, data, compress_type=kind)
    return buf.getvalue()


class _Slices:
    """A Fetcher over bytes in memory, counting requests."""

    def __init__(self, data: bytes, tail_bytes: int = 70_000) -> None:
        self.data, self.tail_bytes, self.calls = data, tail_bytes, 0

    def __call__(self, first: int, last: int) -> bytes:
        self.calls += 1
        return self.data[first : last + 1]

    def tail(self, n: int = 0) -> bytes:
        self.calls += 1
        return self.data[-self.tail_bytes :]


def test_read_members_matches_zipfile() -> None:
    members = {
        "S_BFE.shp": bytes(range(256)) * 400,
        "S_FLD_HAZ_AR.dbf": b"attributes" * 1000,
        "S_FLD_HAZ_AR.prj": NAD83.encode(),
        "S_FLD_HAZ_AR.shp": bytes(range(200)) * 3000,
        "S_XS.shp": b"x" * 5000,
    }
    data = _zip(members, stored=frozenset({"S_FLD_HAZ_AR.prj"}))
    f = _Slices(data)
    wanted = ["s_fld_haz_ar.shp", "S_FLD_HAZ_AR.dbf", "S_FLD_HAZ_AR.prj", "S_MISSING.shp"]
    directory, got = read_members(f, wanted)
    assert sorted(directory) == sorted(members)
    assert got == {k: v for k, v in members.items() if k.startswith("S_FLD_HAZ_AR")}
    assert f.calls == 2  # the tail, then one range for the three adjacent members


def test_directory_before_the_tail_is_fetched() -> None:
    members = {f"M{i:04d}.txt": b"." for i in range(400)}
    data = _zip(members)
    f = _Slices(data, tail_bytes=100)  # the directory is longer than the tail
    assert sorted(parse_directory(f.tail(), f)) == sorted(members)
    assert f.calls == 2


def test_corrupt_member_is_refused() -> None:
    data = bytearray(_zip({"A.shp": b"hello world" * 100}, stored=frozenset({"A.shp"})))
    data[40] ^= 0xFF  # inside the stored member's bytes
    with pytest.raises(RemoteZipError, match="CRC-32"):
        read_members(_Slices(bytes(data)), ["A.shp"])
    with pytest.raises(RemoteZipError, match="end-of-central-directory"):
        parse_directory(b"not a zip", _Slices(b""))


# --- fetch through the polite client, offline ------------------------------------------------


def _package() -> bytes:
    hazard = [[_square(-92.4, 36.3, 0.01)], [_square(-92.3, 36.3, 0.01)]]
    attrs = [
        {"DFIRM_ID": "05005C", "FLD_AR_ID": "A1", "FLD_ZONE": "AE", "SFHA_TF": "T",
         "STATIC_BFE": "-9999.000"},
        {"DFIRM_ID": "05005C", "FLD_AR_ID": "A2", "FLD_ZONE": "X", "SFHA_TF": "F",
         "STATIC_BFE": "512.5"},
    ]  # fmt: skip
    panel = [[_square(-92.5, 36.2, 0.5)]]
    return _zip({
        "S_FIRM_PAN.dbf": dbf_bytes(["FIRM_PAN", "EFF_DATE"],
                                    [{"FIRM_PAN": "05005C0075E", "EFF_DATE": "2010-12-03"}]),
        "S_FIRM_PAN.prj": NAD83.encode(),
        "S_FIRM_PAN.shp": shp_bytes(panel),
        "S_FLD_HAZ_AR.dbf": dbf_bytes(["DFIRM_ID", "FLD_AR_ID", "FLD_ZONE", "SFHA_TF",
                                       "STATIC_BFE"], attrs),
        "S_FLD_HAZ_AR.prj": NAD83.encode(),
        "S_FLD_HAZ_AR.shp": shp_bytes(hazard),
        "S_TRNSPORT_LN.shp": b"roads" * 10_000,
    })  # fmt: skip


def test_fetch_reads_only_the_wanted_members_without_query_strings() -> None:
    package = _package()
    seen: list[tuple[str, str | None]] = []

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        seen.append((url, headers.get("Range")))
        if url.endswith("/robots.txt"):
            return 200, ROBOTS.encode(), "text/plain"
        if url == INVENTORY:
            return 200, INVENTORY_HTML.encode(), "text/html"
        assert url.endswith("/nfhlv2/output/County/05005C_20101203.zip")
        rng = headers["Range"].removeprefix("bytes=")
        if rng.startswith("-"):
            return 206, package[-int(rng[1:]) :], "application/x-zip-compressed"
        a, b = (int(v) for v in rng.split("-"))
        return 206, package[a : b + 1], "application/x-zip-compressed"

    client = RangeClient(min_interval_s=0.0, transport=transport, sleep=lambda s: None)
    fetched = FemaNfhl(client).fetch(FetchRequest({"county_fips": "05005"}))
    assert all("?" not in url for url, _ in seen)
    assert fetched.request.endswith("05005C_20101203.zip")
    body = json.loads(fetched.content)
    assert sorted(body["members"]) == ["S_FIRM_PAN.dbf", "S_FIRM_PAN.prj", "S_FIRM_PAN.shp",
                                       "S_FLD_HAZ_AR.dbf", "S_FLD_HAZ_AR.prj",
                                       "S_FLD_HAZ_AR.shp"]  # fmt: skip
    rows = [r.row for r in FemaNfhl(client).normalize(fetched) if r.table == "flood_hazard_area"]
    assert [(r["area_uid"], r["fld_zone"], r["static_bfe"]) for r in rows] == [
        ("05005C-A1", "AE", None), ("05005C-A2", "X", 512.5)]  # fmt: skip
    with pytest.raises(ValueError, match="dfirm_id"):
        FemaNfhl(client).fetch(FetchRequest({}))


# --- normalize on the recorded package ---------------------------------------------------------


def _fixture() -> Fetched:
    return Fetched(FemaNfhl.source_id, FIX.as_uri(), datetime(2026, 12, 11, tzinfo=UTC), 200,
                   FIX.read_bytes(), "application/json")  # fmt: skip


def test_normalize_recorded_package() -> None:
    rows = list(FemaNfhl().normalize(_fixture()))
    areas = [r.row for r in rows if r.table == "flood_hazard_area"]
    panels = [r.row for r in rows if r.table == "flood_map_panel"]
    assert len(areas) == 11 and len(panels) == 3
    assert len([r for r in rows if r.table == "source_record"]) == 14
    zones = {(a["fld_zone"], a["zone_subty"], a["sfha_tf"]) for a in areas}
    assert ("AE", "FLOODWAY", "T") in zones
    assert ("X", "AREA OF MINIMAL FLOOD HAZARD", "F") in zones
    for a in areas:
        assert a["area_uid"] == f"05005C-{a['fld_ar_id']}"
        assert a["package_file"] == "05005C_20101203.zip"
        assert a["package_date"] == date(2010, 12, 3)
        assert a["jurisdiction"] == "05005" and a["coord_datum"] == "NAD83"
        assert a["static_bfe"] is None and a["depth"] is None  # FEMA's -9999
        rings = json.loads(a["geom_rings"])
        assert a["vertex_count"] == sum(len(r) for r in rings)
        assert a["xmin"] <= a["xmax"] and -93 < a["xmin"] < -92 and 36 < a["ymin"] < 37
    assert any(len(json.loads(a["geom_rings"])) > 1 for a in areas)  # a polygon with a hole
    for p in panels:
        assert p["firm_pan"].startswith("05005C") and p["eff_date"] == "2010-12-03"
        assert p["pre_date"] is None  # FEMA's 9999-09-09
    assert list(FemaNfhl().normalize(_fixture())) == rows


def test_a_projected_layer_gives_no_rows() -> None:
    data = json.loads(FIX.read_bytes())
    data["layers"]["S_FLD_HAZ_AR"]["prj"] = 'PROJCS["NAD_1983_UTM_Zone_15N"]'
    fetched = Fetched(FemaNfhl.source_id, "x", datetime(2026, 12, 11, tzinfo=UTC), 200,
                      json.dumps(data).encode(), "application/json")  # fmt: skip
    tables = {r.table for r in FemaNfhl().normalize(fetched)}
    assert "flood_hazard_area" not in tables and "flood_map_panel" in tables


def test_fetcher_slices_a_full_answer() -> None:
    data = b"0123456789"

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, data, "application/zip"  # a server that ignores Range

    f = Fetcher(RangeClient(min_interval_s=0.0, transport=transport, sleep=lambda s: None),
                "https://example.test/a.zip")  # fmt: skip
    assert f(2, 4) == b"234"
    assert f.requests == 1 and f.bytes == 10
