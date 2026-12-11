"""Oil and gas well adapters (config/wells/, V0041): the value readers on synthetic input, the
config checks, and normalize() on every recorded fixture (well, lease and operator names
pseudonymized)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.wells import (
    API_STATE_CODES,
    WELLS_DIR,
    WellAdapter,
    WellConfigError,
    a_date,
    all_well_adapters,
    api10,
    boolean,
    county_of,
    load_well_config,
    number,
    point,
    text,
    well_adapter_for,
)
from equity.schema.enums import WELL_ORPHAN_LISTS

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 12, 11, tzinfo=UTC)
ADAPTERS = {c.source_id: c for c in all_well_adapters()}


def _rows(cls: type[WellAdapter]) -> list[Mapping[str, Any]]:
    path = FIX / cls.source_id / "limit-4.json"
    fetched = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(),
                      "application/json")  # fmt: skip
    return [r.row for r in cls().normalize(fetched) if r.table == "oil_gas_well"]


# --- value readers -----------------------------------------------------------------------------


def test_api10() -> None:
    assert api10("47-003-22621", "PA") is None  # a West Virginia number in a PA row
    assert api10("003-22621", "PA", prefix="37") == "3700322621"
    assert api10("34001200010000", "OH") == "3400120001"
    assert api10("33-043-00002-00-00", "ND") == "3304300002"
    assert api10(1003010050000, "AL", pad=14) == "0100301005"  # an integer lost its zero
    assert api10("1003010050000", "AL", pad=14) is None  # text is never padded
    assert api10("421", "TX", prefix="42") is None
    assert api10(None, "TX") is None and api10(True, "TX") is None
    assert api10(4212345678.0, "TX") == "4212345678"
    assert set(API_STATE_CODES.values()) >= {"37", "47", "34", "42", "35"}


def test_dates() -> None:
    assert a_date(0) == date(1970, 1, 1)
    assert a_date(1_700_000_000_000) == date(2023, 11, 14)
    assert a_date("2022-01-26") == date(2022, 1, 26)
    assert a_date("2022-01-26T00:00:00") == date(2022, 1, 26)
    assert a_date("1/26/2022") == date(2022, 1, 26)
    assert a_date("20220126") == date(2022, 1, 26)
    assert a_date("2022-02-30") is None and a_date("13/01/2022") is None
    assert a_date("soon") is None and a_date(None) is None and a_date(float("nan")) is None
    assert a_date(True) is None
    nulls = frozenset({date(1800, 1, 1)})
    assert a_date("1800-01-01", nulls) is None and a_date("1800-01-02", nulls) is not None


def test_text_number_boolean_point() -> None:
    assert text("  A   B ") == "A B" and text("") is None and text(5.0) == "5"
    assert text(None) is None
    assert number("1,234.5") == 1234.5 and number("x") is None and number(True) is None
    assert number(float("inf")) is None and number(3) == 3.0
    assert boolean("Y") is True and boolean("n") is False and boolean("?") is None
    assert boolean(None) is None
    assert point({"x": -80.123456789, "y": 40.5}) == (-80.1234568, 40.5)
    assert point({"x": 0, "y": 0}) is None and point({"x": 500, "y": 1}) is None
    assert point(None) is None and point({"x": None, "y": 1}) is None


def test_county_rules() -> None:
    assert county_of({"name": "C"}, {"C": "Allegheny"}, "PA", None) == ("42003", "Allegheny")
    assert county_of({"name": "C"}, {"C": "Nowhere"}, "PA", None) == (None, "Nowhere")
    assert county_of({"name": "C"}, {}, "PA", None) == (None, None)
    assert county_of({"code": "C"}, {"C": "3"}, "PA", None) == ("42003", None)
    assert county_of({"api": True}, {}, "TX", "4242130937") == ("48421", None)
    assert county_of({"api": True}, {}, "TX", None, "421") == ("48421", None)
    assert county_of({"api": True}, {}, "TX", None, "42") == (None, None)
    assert county_of({"api": True}, {}, "TX", "4299930937") == (None, None)  # no county 999
    assert county_of({}, {}, "TX", "4242130937") == (None, None)


# --- configs -----------------------------------------------------------------------------------


def test_every_config_loads() -> None:
    assert len(ADAPTERS) == len(list(WELLS_DIR.glob("*.yaml"))) >= 13
    for cls in ADAPTERS.values():
        row = cls().source_row()
        assert row["kind"] == "oil_gas_regulator" and row["cost_model"] == "free"
        assert "4xx" not in row["terms_summary"]
        assert set(cls.pii_fields) <= set(cls().out_fields())


def _write(tmp_path: Path, **over: Any) -> Path:
    cfg: dict[str, Any] = {
        "source_id": "zz.test.wells", "state": "PA", "title": "t", "publisher": "p",
        "layers": [{"key": "a", "url": "https://example.test/MapServer/0"}], "uid": "ID",
        "fields": {"api": "API"}, "terms": {"summary": "s"},
    }  # fmt: skip
    cfg.update(over)
    path = tmp_path / f"{cfg['source_id']}.yaml"
    path.write_text(json.dumps(cfg))
    return path


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"title": None, "source_id": "zz.other"}, "file name"),
        ({"fields": {"nope": "X"}}, "unknown columns"),
        ({"state": "ZZ"}, "unknown state"),
        ({"state": "US"}, "state_field"),
        ({"county": {"name": "C", "api": True}}, "county"),
        ({"layers": [{"key": "a", "url": "u", "orphan": "maybe"}]}, "layer"),
        ({"orphan_values": {"field": "S", "values": {"X": "plugged"}}}, "orphan_values"),
    ],
)
def test_config_errors(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    path = _write(tmp_path, **over)
    if over.get("source_id") == "zz.other":
        path = path.rename(tmp_path / "zz.test.wells.yaml")
    with pytest.raises(WellConfigError, match=message):
        load_well_config(path)


def test_missing_keys(tmp_path: Path) -> None:
    path = tmp_path / "zz.test.wells.yaml"
    path.write_text(json.dumps({"source_id": "zz.test.wells"}))
    with pytest.raises(WellConfigError, match="missing"):
        load_well_config(path)


# --- normalize on the recorded fixtures --------------------------------------------------------


@pytest.mark.parametrize("sid", sorted(ADAPTERS))
def test_fixture_rows(sid: str) -> None:
    cls = ADAPTERS[sid]
    rows = _rows(cls)
    assert len(rows) == 4
    for r in rows:
        assert r["well_uid"].startswith(f"{r['publisher_layer']}:")
        assert len(r["state"]) == 2
        api = r["api10"]
        assert api is None or (len(api) == 10 and api[:2] == API_STATE_CODES[r["state"]])
        assert r["orphan_list"] in (None, *WELL_ORPHAN_LISTS)
        assert (r["lon"] is None) == (r["location_method"] is None)
        assert r["county_fips"] is None or len(r["county_fips"]) == 5
        for col in ("well_name", "lease_name", "operator_name"):
            v = r.get(col)
            # names reach a row only pseudonymized (a well "name" in KS is its number)
            assert v is None or v.startswith("TESTOWNER") or col == "well_name", (col, v)


def test_fixture_values() -> None:
    pa = _rows(ADAPTERS["pa.dep.oil_gas_wells"])
    assert pa[0]["api10"] == "3700322621" and pa[0]["county_fips"] == "42003"
    assert pa[0]["unconventional"] is True and pa[0]["permit_date"] == date(2021, 12, 14)
    oh = _rows(ADAPTERS["oh.odnr.oil_gas_wells"])
    assert oh[0]["orphan_program_status"] == "Referred" and oh[0]["total_depth_ft"] == 904.0
    tx = _rows(ADAPTERS["tx.rrc.orphan_wells"])
    assert all(r["orphan_list"] == "orphaned" for r in tx)
    assert tx[0]["api10"] == "4242130937" and tx[0]["county_fips"] == "48421"
    txl = _rows(ADAPTERS["tx.rrc.well_locations"])
    assert txl[0]["api10"] is None and txl[0]["county_fips"] == "48421"  # API '421'
    us = _rows(ADAPTERS["us.usgs.orphan_wells"])
    assert us[0]["state"] == "AL" and us[0]["api10"] == "0100301005"
    assert us[0]["status_date"] == date(2025, 7, 29) and us[0]["orphan_list"] == "orphaned"
    ut = _rows(ADAPTERS["ut.dogm.wells"])
    assert ut[0]["mineral_lease_type"] == "Federal" and ut[0]["cum_oil_bbl"] == 0.0


def test_orphan_values_and_duplicate_keys() -> None:
    cfg = load_well_config(WELLS_DIR / "ok.occ.rbdms_wells.yaml")
    cls = well_adapter_for(cfg)
    feats = [{"attributes": {"objectid": i, "api": "3500100002", "wellstatus": s,
                             "county": "ADAIR"}, "geometry": {"x": -94.7, "y": 35.9}}
             for i, s in ((1, "OR"), (2, "PA"), (3, "OR"))]  # fmt: skip
    body = {"layer": "wells", "layer_srid": 4326, "features": feats}
    fetched = Fetched(cls.source_id, "https://example.test", AT, 200,
                      json.dumps(body).encode(), "application/json")  # fmt: skip
    rows = [r.row for r in cls().normalize(fetched) if r.table == "oil_gas_well"]
    assert [r["well_uid"] for r in rows] == ["wells:3500100002", "wells:3500100002#2",
                                             "wells:3500100002#3"]  # fmt: skip
    assert [r["orphan_list"] for r in rows] == ["orphaned", None, "orphaned"]
    assert rows[0]["source_srid"] == 4326


def test_us_rows_need_a_state_and_api_type() -> None:
    cls = ADAPTERS["us.usgs.orphan_wells"]
    layer = {"key": "dowdb_2026", "orphan": "orphaned"}
    a = {"record_key": "1", "state": "Kentucky", "primary_identifier_type": "KYPermit",
         "primary_identifier": 16001025440000}  # fmt: skip
    row = cls().row(a, None, layer)
    assert row is not None and row["api10"] is None and row["api_raw"] is None
    assert row["lon"] is None and row["location_method"] is None
    assert cls().row({**a, "state": "Atlantis"}, None, layer) is None
    assert cls().row({"state": "Ohio"}, None, layer) is None  # no key


def test_scrub_fixture_pseudonymizes_names() -> None:
    cls = ADAPTERS["ky.kgs.wells"]
    body = {"features": [{"attributes": {"Org_Farm": "A FARM", "Org_Oper": "SOMEONE DRILLING CO",
                                         "County": "ADAIR", "TD": 5}}]}  # fmt: skip
    out = json.loads(cls.scrub_fixture(json.dumps(body).encode()))
    a = out["features"][0]["attributes"]
    assert a["Org_Farm"].startswith("TESTOWNER") and a["Org_Oper"].startswith("TESTOWNER")
    assert a["Org_Oper"].endswith(" CO") and a["County"] == "ADAIR" and a["TD"] == 5


def _client(pages: Mapping[str, Any]) -> PoliteClient:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        for key, body in pages.items():
            if key in url:
                return 200, json.dumps(body).encode(), "application/json"
        return 404, b"", "text/plain"

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def test_partitions_fetch_and_health() -> None:
    cls = ADAPTERS["tx.rrc.orphan_wells"]
    feats = [{"attributes": {"OBJECTID": i, "API": f"42{i:06d}"},
              "geometry": {"x": -100.0, "y": 31.0}} for i in (1, 2, 3)]  # fmt: skip
    client = _client({
        "returnIdsOnly": {"objectIds": [3, 1, 2]},
        "returnCountOnly": {"count": 3},
        "/query": {"features": feats, "exceededTransferLimit": False},
        "MapServer/2?": {"fields": [{"name": "OBJECTID"}, {"name": "API"}],
                         "extent": {"spatialReference": {"wkid": 102100, "latestWkid": 3857}}},
    })  # fmt: skip
    adapter = cls(client)
    assert list(adapter.partitions()) == [{"layer": "orphan_wells", "oid_min": "1",
                                           "oid_max": "4"}]  # fmt: skip
    fetched = adapter.fetch(FetchRequest({"layer": "orphan_wells", "oid_min": "1",
                                          "oid_max": "4"}))  # fmt: skip
    body = json.loads(fetched.content)
    assert body["layer_srid"] == 3857 and len(body["features"]) == 3
    assert "OBJECTID >= 1 AND OBJECTID < 4" in body["where"]
    rows = [r.row for r in adapter.normalize(fetched) if r.table == "oil_gas_well"]
    assert [r["api10"] for r in rows] == ["4242000001", "4242000002", "4242000003"]
    assert adapter.health().ok


def test_partitions_without_ids_fail() -> None:
    cls = ADAPTERS["tx.rrc.orphan_wells"]
    with pytest.raises(WellConfigError, match="no object ids"):
        list(cls(_client({"returnIdsOnly": {"objectIds": []}})).partitions())
    with pytest.raises(KeyError):
        cls(_client({})).layer("nope")
