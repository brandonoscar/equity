"""NAD address points: block finding, state filter, provider exceptions, disk guard, build and
exact lookup, all against a synthetic NAD-format service (no network, synthetic addresses)."""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from equity import address_points as ap
from equity.adapters.http import PoliteClient


def _row(oid: int, state: str, num: str = "1", street: str = "Test Street",
         zip5: str = "43001", unit: str | None = None, source: str = "State of Test",
         county: str = "Franklin", city: str = "TESTVILLE") -> dict[str, Any]:  # fmt: skip
    return {"OBJECTID": oid, "UUID": f"{{0000{oid:04d}-0000-4000-8000-000000000000}}",
            "AddNo_Full": num, "Add_Number": int(re.sub(r"\D.*", "", num)), "StNam_Full": street,
            "St_Name": street.split()[0], "Unit": unit, "County": county, "Inc_Muni": city,
            "Post_City": city, "State": state, "Zip_Code": zip5, "Longitude": -82.0,
            "Latitude": 40.0, "Placement": "Structure - Rooftop", "DateUpdate": 1700000000000,
            "NAD_Source": source}  # fmt: skip


# ids 1-12 NJ; 13-30 OH with no ids 20-22; 31-40 PA with one OH row (a county file over the
# line) at 35.
ROWS: list[dict[str, Any]] = (
    [_row(i, "NJ", zip5="07001") for i in range(1, 13)]
    + [_row(13, "OH", "123", "North Test Street"),
       _row(14, "OH", "123", "N TEST ST", unit="Apt 2"),
       _row(15, "OH", "123", "North Test Street", zip5="43002"),
       _row(16, "OH", "45", "Fifth Avenue", county="Testcounty"),
       _row(17, "OH", "77", "Excluded Road", source="Barred Provider")]
    + [_row(i, "OH", str(100 + i), "Test Lane") for i in (18, 19, 23, 24, 25, 26, 27, 28, 29, 30)]
    + [_row(i, "PA", zip5="15001") for i in range(31, 41) if i != 35]
    + [_row(35, "OH", "9", "Stray Way", zip5="43003")]
)  # fmt: skip


def _where(where: str) -> tuple[int, int, str | None]:
    m = re.fullmatch(r"OBJECTID>=(\d+) AND OBJECTID<(\d+)(?: AND State='(\w+)')?", where)
    if not m:
        assert where == "1=1"
        return 0, 10**9, None
    return int(m.group(1)), int(m.group(2)), m.group(3)


def nad_transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
    parts = urllib.parse.urlsplit(url)
    if parts.path == "/robots.txt":
        return 404, b"", "text/plain"
    if parts.netloc == "data.transportation.gov":
        view = {
            "blobFilename": "NAD_r24.gdb.zip",
            "blobFileSize": 10,
            "description": "The dataset was compiled on September 30, 2026 by USDOT.",
        }
        return 200, json.dumps(view).encode(), "application/json"
    q = dict(urllib.parse.parse_qsl(parts.query))
    lo, hi, st = _where(q["where"])
    rows = [r for r in ROWS if lo <= r["OBJECTID"] < hi and (st is None or r["State"] == st)]
    rows.sort(key=lambda r: r["OBJECTID"])
    if q.get("returnCountOnly"):
        body: dict[str, Any] = {"count": len(rows)}
    elif "outStatistics" in q:
        body = {"features": [{"attributes": {"n": len(rows)}}]}
    else:
        n = int(q.get("resultRecordCount", ap.PAGE))
        fields = q["outFields"].split(",")
        body = {"features": [{"attributes": {f: r.get(f) for f in fields}} for r in rows[:n]],
                "exceededTransferLimit": len(rows) > n}  # fmt: skip
    return 200, json.dumps(body).encode(), "application/json"


def client() -> PoliteClient:
    return PoliteClient(min_interval_s=0, transport=nad_transport)


def test_find_block_bisects_both_edges_across_an_id_gap() -> None:
    svc = ap.Service(client())
    assert ap.find_block(svc, "OH", 50, step=5) == (13, 30)
    assert ap.find_block(svc, "NJ", 50, step=5) == (1, 12)
    with pytest.raises(LookupError):
        ap.find_block(svc, "NH", 50, step=5)


@pytest.fixture
def built(tmp_path: Path) -> Path:
    man = ap.fetch("OH", client(), tmp_path, page=4, step=5, full_scan=True,
                   excluded={"Barred Provider": "terms bar this use"}, log=lambda m: None,
                   free=lambda: 10**6)  # fmt: skip
    assert man["release"] == "r24" and man["compiled"] == "September 30, 2026"
    assert (man["objectid_first"], man["objectid_last"]) == (13, 30)
    assert man["excluded_rows"] == {"Barred Provider": 1}
    assert man["stray_rows"] == 1 and man["rows"] == 15
    assert man["complete"] is True and man["other_state_rows_in_block"] == 0
    assert "mailing list" in man["terms"]
    rep = ap.build(["OH"], tmp_path, tmp_path / "nad.duckdb", free=lambda: 10**6,
                   drop_parts=True)  # fmt: skip
    assert rep["OH"]["rows"] == 15
    assert not list((tmp_path / "parts" / "OH").glob("*.parquet"))
    assert (tmp_path / "parts" / "OH" / "manifest.json").exists()
    return tmp_path / "nad.duckdb"


def test_fetch_resumes_from_parts_on_disk(tmp_path: Path) -> None:
    kw: dict[str, Any] = {"page": 4, "step": 5, "log": lambda m: None, "free": lambda: 10**6}
    first = ap.fetch("OH", client(), tmp_path, **kw)
    calls: list[str] = []

    def counting(url: str, h: Mapping[str, str], t: float) -> tuple[int, bytes, str]:
        calls.append(url)
        return nad_transport(url, h, t)

    again = ap.fetch("OH", PoliteClient(min_interval_s=0, transport=counting), tmp_path, **kw)
    assert again["rows"] == first["rows"] == 15  # the barred row is kept with no exclusions
    assert not [u for u in calls if "outFields=OBJECTID%2CUUID" in u]  # no page re-read


def test_unit_street_word_and_direction_normalize_to_one_key(built: Path) -> None:
    lk = ap.Lookup(built)
    for line in ("123 North Test Street", "123 N TEST ST", "123 n. test st apt 7",
                 "123 NORTH TEST ST # 2B"):  # fmt: skip
        res = lk.lookup(line, "43001")
        assert res["verified"] == "yes", line
        assert res["query_key"] == "123 N TEST ST"
        assert len(res["hits"]) == 2  # the building and its Apt 2 point
    hit = lk.lookup("123 N Test St", "43001")["hits"][0]
    assert hit["uuid"] == "00000013-0000-4000-8000-000000000000"
    assert (hit["county"], hit["county_fips"], hit["unit"]) == ("Franklin", "39049", None)
    assert lk.lookup("45 5th Ave", "43001")["hits"][0]["county_fips"] is None  # not a county
    lk.close()


def test_miss_wrong_zip_city_and_unknown_state(built: Path) -> None:
    lk = ap.Lookup(built)
    assert lk.lookup("125 N Test St", "43001")["verified"] == "no"
    wrong = lk.lookup("45 Fifth Ave", "43009", state="OH")
    assert wrong["verified"] == "no" and wrong["other_zips"] == ["43001"]
    assert lk.lookup("45 Fifth Ave", "43009")["verified"] == "unknown_state"  # ZIP not in NAD
    assert lk.lookup("1 Test St", "07001")["verified"] == "unknown_state"  # NJ not built
    assert lk.lookup("1 Test St", state="NH")["verified"] == "unknown_state"
    assert lk.lookup("45 Fifth Ave", city="testville", state="OH")["verified"] == "yes"
    assert lk.lookup("45 Fifth Ave", city="Elsewhere", state="OH")["verified"] == "no"
    assert lk.lookup("45 Fifth Ave", state="OH")["verified"] == "no"  # needs a ZIP or city
    assert lk.lookup("77 Excluded Rd", "43001")["verified"] == "no"  # provider dropped
    assert lk.lookup("9 Stray Way", "43003")["verified"] == "yes"  # found by the full scan
    lk.close()


def test_canonical_key_compare_and_evidence(built: Path) -> None:
    lk = ap.Lookup(built)
    assert lk.canonical_key("123 North Test Street Apt 9", "43001") == "123 N TEST ST|43001"
    assert lk.canonical_key("123 N Test St", city="Testville", state="OH") is None  # 2 ZIPs
    assert lk.canonical_key("999 Test St", "43001") is None
    same = lk.compare({"line": "123 NORTH TEST STREET", "zip5": "43001"},
                      {"line": "123 N Test St Apt 2", "zip5": "43001"})  # fmt: skip
    assert same["same_point"] is True and same["a"] == same["b"] == "yes"
    other = lk.compare({"line": "123 N Test St", "zip5": "43001"},
                       {"line": "45 5th Ave", "zip5": "43001"})  # fmt: skip
    assert other["same_point"] is False
    miss = lk.compare({"line": "1 X St", "zip5": "43001"}, {"line": "45 5th Ave", "zip5": "43001"})
    assert miss["same_point"] is None
    lk.close()
    ev = ap.evidence("123 N Test St", "43001", db=built)
    assert ev["verified"] == "yes" and ev["hit_count"] == 2 and ev["release"] == "r24"
    st = ap.status(built.parent, built)
    assert st["states"]["OH"]["rows"] == 15 and st["fetched"]["OH"]["complete"] is True


def test_no_database_is_unknown_state(tmp_path: Path) -> None:
    res = ap.lookup("123 N Test St", "43001", db=tmp_path / "missing.duckdb")
    assert res["verified"] == "unknown_state" and res["built_states"] == []


def test_disk_guard_stops_fetch_and_build(tmp_path: Path) -> None:
    with pytest.raises(ap.DiskGuard):
        ap.fetch("OH", client(), tmp_path, step=5, free=lambda: 2000, log=lambda m: None)
    with pytest.raises(ap.DiskGuard):
        ap.build(["OH"], tmp_path, tmp_path / "nad.duckdb", free=lambda: 2099)
    ap.guard(2100, lambda: 2100)


def test_search_address_output_gains_an_address_point_field(built: Path, tmp_path: Path) -> None:
    from equity.search import with_address_point

    found = {"parcels": [], "parties": []}
    out = with_address_point(found, "123 North Test Street", "43001", db=built)
    assert out["parcels"] == [] and out["parties"] == []  # the search result is unchanged
    assert out["address_point"]["verified"] == "yes"
    assert out["address_point"]["hits"][0]["uuid"].startswith("00000013")
    none = with_address_point(found, "123 N Test St", "43001", db=tmp_path / "none.duckdb")
    assert none["address_point"]["verified"] == "unknown_state"


def test_match_rate_counts_raw_and_keyed_hits(built: Path, tmp_path: Path) -> None:
    import duckdb

    idx = tmp_path / "index.duckdb"
    con = duckdb.connect(str(idx))
    con.execute("""
        CREATE TABLE addresses AS SELECT * FROM (VALUES
            ('a1', '123 NORTH TEST STREET', 'OH', '43001'),
            ('a2', '123 N Test St Apt 4', 'OH', '43001'),
            ('a3', '45 5th Ave', 'OH', '43009'),
            ('a4', '999 Nowhere Rd', 'OH', '43001'),
            ('a5', '1 Test St', 'NJ', '07001'))
            t(address_id, line1, state, zip5);
        CREATE TABLE parcels AS SELECT 'p' || x AS parcel_uid, x AS situs_address_id
            FROM (VALUES ('a1'), ('a3'), ('a4')) t(x);
        CREATE TABLE names AS SELECT 's' AS source_id, 'n' || x AS party_id, x AS address_id
            FROM (VALUES ('a2'), ('a5')) t(x);
        CREATE TABLE owners AS SELECT 's' AS source_id, 'n' || x AS party_id
            FROM (VALUES ('a2'), ('a5')) t(x);
    """)
    con.close()
    got = ap.match_rate("OH", idx, sample=100, db=built, pool=100)
    assert got["situs"] == {"addresses": 3, "raw_hits": 1, "keyed_hits": 1,
                            "keyed_other_zip_only": 1, "zip_in_nad": 2}  # fmt: skip
    assert got["owner_mailing"] == {"addresses": 1, "raw_hits": 0, "keyed_hits": 1,
                                    "keyed_other_zip_only": 0, "zip_in_nad": 1}  # fmt: skip


def test_disk_watch_interrupts_a_running_query() -> None:
    import duckdb

    con = duckdb.connect()
    watch = ap._DiskWatch(con, 2100, free=lambda: 100, every_s=0.01)
    with pytest.raises(duckdb.InterruptException):
        con.execute("SELECT count(*) FROM range(100000000000) t(i) WHERE i % 7 = 3").fetchone()
    watch.stop()
    assert watch.tripped
    con.close()
