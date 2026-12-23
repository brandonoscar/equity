"""Deed and sales sources in config/deeds/: date formats, id rewrites, windows, fixtures."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.deeds import (
    all_deed_adapters,
    deed_adapter_for,
    load_deed_config,
    mdy_date,
    mmddyy_date,
    text_date,
    ymd_date,
)
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienConfigError

from ..test_adapter_contract import check_contract

AT = datetime(2026, 11, 25, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.deeds", "state": "VT", "api": "arcgis",
        "layer_url": "https://l.test/FeatureServer/0", "date_field": "rec", "uid": "doc",
        "doc_type": "DEED", "doc_type_raw": "test deed", "consideration": "price",
        "date_format": {"rec": "ymd"},
        "rewrite": {"span": {"pattern": r"^(\d{3})(\d{3})(\d{5})$", "replace": r"\1-\2-\3"}},
        "parties": [{"role": "grantor", "name": "seller"}, {"role": "grantee", "name": "buyer"}],
        "parcel": {"kind": "pin", "field": "span", "county_fips": "50027"},
        "terms": {"summary": "s", "checked_on": "2026-11-25", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "z.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


def _facts(cls: type, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = json.dumps({"rows": rows}).encode()
    return [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                    body, ""))]  # fmt: skip


def test_rewrite_from_fills_a_new_field_and_keeps_the_old_one(tmp_path: Path) -> None:
    code = {"from": "bp", "pattern": r"^\d+\s+(\S+)\s+\d+$", "replace": r"\1"}
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, rewrite={"code": code}, uid=["doc", "bp"], doc_type_raw={"field": "code"},
        doc_type={"field": "code", "default": "OTHER", "map": {"WD": "DEED"}})))  # fmt: skip
    rows = [{"doc": n, "bp": bp, "rec": 20200102, "span": "1", "price": None, "seller": "A",
             "buyer": "B"} for n, bp in enumerate(("12 WD 34", "12 QCNC 34", "none"))]  # fmt: skip
    got = [r for t, r in _facts(cls, rows) if t == "instrument"]
    assert [(r["doc_type_raw"], r["doc_type"]) for r in got] == [
        ("WD", "DEED"), ("QCNC", "OTHER"), ("OTHER", "OTHER")]  # fmt: skip
    assert cls()._derive(rows[0])["bp"] == "12 WD 34"


def test_date_formats() -> None:
    assert ymd_date(20150121) == ymd_date("20150121") == ymd_date(20150121.0) == "2015-01-21"
    assert ymd_date("00000000") is None and ymd_date("99999999") is None
    assert ymd_date(None) is None and ymd_date(True) is None and ymd_date("2015-01-21") is None
    assert mdy_date("7/2/2012 12:00:00 AM") == mdy_date("07/02/2012") == "2012-07-02"
    assert mdy_date("2012-07-02") is None and mdy_date(None) is None


def test_read_whole_text_dates() -> None:
    """Baltimore City's MMDDYYYY, York County PA's DD-MON-YYYY and Livingston Parish's SQL
    Server text; impossible dates and other forms are no date."""
    assert text_date("05222023", "mmddyyyy") == "2023-05-22"
    assert text_date("00000000", "mmddyyyy") is None and text_date("2023-05-22", "mmddyyyy") is None
    assert text_date("22-DEC-1999", "dd-mon-yyyy") == text_date("22-Dec-1999", "dd-mon-yyyy")
    assert text_date("6-AUG-2025", "dd-mon-yyyy") == "2025-08-06"
    assert text_date("31-FEB-2025", "dd-mon-yyyy") is None
    assert text_date(9158400000, "epoch_ms") == "1970-04-17"  # too small for the plain reader
    assert text_date(-3542400000, "epoch_ms") == "1969-11-21" and text_date(0, "epoch_ms")
    assert text_date(None, "epoch_ms") is None and text_date("x", "epoch_ms") is None
    assert text_date("11/03/17", "m/d/yy") == "2017-11-03"
    assert text_date("11/03/98", "m/d/yy") == "1998-11-03"
    assert text_date("13/03/17", "m/d/yy") is None and text_date(None, "m/d/yy") is None
    assert text_date("May 15 2017 12:00AM", "mon d yyyy") == "2017-05-15"
    assert text_date("Jul  9 2011", "mon d yyyy") == "2011-07-09"
    assert text_date(" ", "mon d yyyy") is None and text_date(None, "mon d yyyy") is None


def test_read_whole_formats_are_parsed_on_rows(tmp_path: Path) -> None:
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={"rec": "mmddyyyy"}, partition="oid", rewrite={},
        parcel={"kind": "pin", "field": "span", "county_fips": "24510"})))  # fmt: skip
    rows = [{"doc": "D1", "rec": "05222023", "span": "0001 001", "price": 250000},
            {"doc": "D2", "rec": "", "span": "0001 002", "price": 1}]  # fmt: skip
    (inst,) = [r for t, r in _facts(cls, rows) if t == "instrument"]  # D2 has no date
    assert inst["recorded_on"] == date(2023, 5, 22)


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"date_format": {"rec": "dmy"}}, "date_format"),
        ({"date_format": {"rec": "mdy"}, "partition": "month"}, "mdy date windows"),
        ({"date_format": {"rec": "mmddyyyy"}}, "read the source whole"),
        ({"rewrite": {"span": {"pattern": "x"}}}, "pattern and replace"),
    ],
)
def test_config_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(LienConfigError, match=message):
        load_deed_config(_cfg(tmp_path, **over))


def test_windows_query_the_raw_date(tmp_path: Path) -> None:
    window = {"from": "2015-01-01", "to": "2016-01-01"}
    cls = deed_adapter_for(load_deed_config(_cfg(tmp_path, where="x = 1")))
    assert cls().where(window) == "(x = 1) AND rec >= 20150101 AND rec < 20160101"
    text = deed_adapter_for(load_deed_config(_cfg(tmp_path, date_is_text=True)))
    assert text().where(window) == "rec >= '20150101' AND rec < '20160101'"
    mdy = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, api="socrata", portal="https://p.test", dataset="abcd-1234",
        date_format={"rec": "mdy"})))  # fmt: skip
    assert mdy().where(window) == "(rec LIKE '%/2015 %' OR rec LIKE '%/2015')"
    # An ArcGIS layer's M/D/YYYY text field is windowed the same way (co.statewide.last_sale).
    arcgis_mdy = deed_adapter_for(load_deed_config(_cfg(tmp_path, date_format={"rec": "mdy"})))
    assert arcgis_mdy().where(window) == "(rec LIKE '%/2015 %' OR rec LIKE '%/2015')"
    plain = deed_adapter_for(load_deed_config(_cfg(tmp_path, date_format={})))
    assert plain().where(window) == "rec >= DATE '2015-01-01' AND rec < DATE '2016-01-01'"


def test_mdy_dates_need_no_window_when_the_source_is_read_whole(tmp_path: Path) -> None:
    mdy = {"date_format": {"rec": "mdy"}}
    for whole in ({"single_partition": True}, {"partition": "none"},
                  {"api": "csv", "url": "https://f.test/permits.csv"}):  # fmt: skip
        cls = deed_adapter_for(load_deed_config(_cfg(tmp_path, **mdy, **whole)))
        assert [p for p in cls().partitions() if "from" in p] == []
    cls = deed_adapter_for(load_deed_config(_cfg(tmp_path, **mdy, single_partition=True)))
    rows = [{"doc": "D1", "rec": "4/10/2018 12:00:00 AM", "span": "78625010932", "seller": "A"}]
    (inst,) = [r for t, r in _facts(cls, rows) if t == "instrument"]
    assert inst["recorded_on"] == date(2018, 4, 10)


def test_rows_get_iso_dates_and_rewritten_parcel_ids(tmp_path: Path) -> None:
    cls = deed_adapter_for(load_deed_config(_cfg(tmp_path)))
    rows = [
        {"doc": "D1", "rec": 20250107, "span": "78625010932", "seller": "A", "buyer": "B",
         "price": 250000},
        {"doc": "D2", "rec": "00000000", "span": "78625010932", "seller": "C", "buyer": "D"},
    ]  # fmt: skip
    out = _facts(cls, rows)
    (inst,) = [r for t, r in out if t == "instrument"]  # D2 has no date: skipped
    assert inst["recorded_on"] == date(2025, 1, 7) and inst["doc_type"] == "DEED"
    assert str(inst["consideration"]) == "250000"
    (link,) = [r for t, r in out if t == "instrument_parcel"]
    assert link["parcel_uid"] == "50027-786-250-10932"
    assert sorted(r["role"] for t, r in out if t == "instrument_party") == ["grantee", "grantor"]


def test_real_deed_configs_load() -> None:
    ids = {a.source_id for a in all_deed_adapters()}
    assert {"ct.cama.sales", "vt.tax.property_transfers", "co.denver.property_sales"} <= ids


def _walk(obj: object, fields: tuple[str, ...], keep: frozenset[str] = frozenset()) -> list[str]:
    """Unscrubbed values in pii fields; a source's skip_names placeholders ('N/A') name nobody
    and are kept as published, as in tests/test_fixture_privacy.py."""
    if isinstance(obj, dict):
        bad = []
        for k, v in obj.items():
            if k in fields and isinstance(v, str) and v.strip():
                ok = v.startswith("TESTOWNER") or v.endswith(" TEST ST")
                if not ok and v.strip().upper() not in keep:
                    bad.append(f"{k}={v[:3]}...")
            else:
                bad += _walk(v, fields, keep)
        return bad
    if isinstance(obj, list):
        return [b for v in obj for b in _walk(v, fields, keep)]
    return []


def test_oid_partitions_window_the_layer_by_object_id(tmp_path: Path) -> None:
    from collections.abc import Mapping

    from equity.adapters.http import PoliteClient

    stats = json.dumps({"features": [{"attributes": {"LO": 3, "HI": 4500}}]}).encode()
    seen: list[str] = []

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        seen.append(url)
        return (404, b"", "") if url.endswith("robots.txt") else (200, stats, "")

    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, partition="oid", oid_window=2000, order_by=["OBJECTID"])))  # fmt: skip
    parts = list(cls(client).partitions())
    assert parts == [{"oid_min": "3", "oid_max": "2003"}, {"oid_min": "2003", "oid_max": "4003"},
                     {"oid_min": "4003", "oid_max": "6003"}]  # fmt: skip
    assert "outStatistics" in seen[-1]
    assert cls().where(parts[0]) == "OBJECTID >= 3 AND OBJECTID < 2003"


def test_county_from_reads_the_county_as_the_parcel_layer_does(tmp_path: Path) -> None:
    """co.statewide.parcels maps countyFips '37' and '037' alike to Eagle (08037); a code the
    layer does not map gives no lot."""
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, state="CO", county_from="co.statewide.parcels", date_format={},
        rewrite={}, parcel={"kind": "pin", "field": "span"})))  # fmt: skip
    rows = [{"doc": "D1", "rec": "2025-01-07", "span": "P1", "countyFips": "37", "price": 5},
            {"doc": "D2", "rec": "2025-01-08", "span": "P2", "countyFips": "037"},
            {"doc": "D3", "rec": "2025-01-09", "span": "P3", "countyFips": "999"}]  # fmt: skip
    lots = sorted(r["parcel_uid"] for t, r in _facts(cls, rows) if t == "instrument_parcel")
    assert lots == ["08037-P1", "08037-P2"]


def test_deed_fixtures_are_pseudonymized_and_order_free() -> None:
    checked = 0
    for cls in all_deed_adapters():
        for path in sorted((FIXTURES / cls.source_id).glob("*.json")):
            data = json.loads(path.read_text())
            keep = frozenset(str(n).strip().upper() for n in cls.config.get("skip_names") or ())
            assert _walk(data, cls.pii_fields, keep) == [], path
            rows = data["rows"]
            fwd = sorted(json.dumps(r, sort_keys=True, default=str) for r in _facts(cls, rows))
            back = sorted(json.dumps(r, sort_keys=True, default=str)
                          for r in _facts(cls, rows[::-1]))  # fmt: skip
            assert fwd == back, cls.source_id
            assert any(t == "instrument_parcel" for t, _ in _facts(cls, rows)), cls.source_id
            checked += 1
    assert checked == len(all_deed_adapters())


def test_deed_adapters_meet_the_adapter_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    for cls in all_deed_adapters():
        check_contract(cls, sorted((FIXTURES / cls.source_id).glob("*.json")), empty_db)


def test_javascript_dates_are_read_in_utc() -> None:
    # Midnight UTC of the sale day, printed in Central time (the evening before).
    winter = "Mon Jan 05 2026 18:00:00 GMT-0600 (Central Standard Time)"
    assert text_date(winter, "js") == "2026-01-06"
    summer = "Thu Jul 16 2026 19:00:00 GMT-0500 (Central Daylight Time)"
    assert text_date(summer, "js") == "2026-07-17"
    assert text_date("2026-01-05", "js") is None and text_date(None, "js") is None


def test_one_file_per_year(tmp_path: Path) -> None:
    this_year = datetime.now(UTC).year
    path = _cfg(tmp_path, api="csv", url="https://f.test/sales-{year}.csv", date_format={},
                file_years=this_year - 1)  # fmt: skip
    adapter = deed_adapter_for(load_deed_config(path))()
    years = [str(this_year - 1), str(this_year)]
    assert [p["file"] for p in adapter.partitions()] == years
    assert adapter.file_url(years[0]) == f"https://f.test/sales-{years[0]}.csv"
    adapter.client = PoliteClient(transport=lambda *_: (404, b"", "text/html"), min_interval_s=0)
    # The new year's file is not published at once; a missing older file is an error.
    empty = adapter.fetch(FetchRequest({"file": years[1]}))
    assert json.loads(empty.content)["rows"] == []
    with pytest.raises(LienConfigError):
        adapter.fetch(FetchRequest({"file": years[0]}))


def test_lincoln_sd_and_st_louis_sales() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    for sid, seller_buyer in (("sd.lincoln.property_sales", 6),
                              ("mo.st_louis_city.property_sales", 0)):  # fmt: skip
        (path,) = (FIXTURES / sid).glob("*.json")
        out = _facts(by_id[sid], json.loads(path.read_text(encoding="utf-8"))["rows"])
        deeds = [r for t, r in out if t == "instrument"]
        assert len(deeds) == 3 and {d["doc_type"] for d in deeds} == {"DEED"}
        assert sum(t == "instrument_party" for t, _ in out) == seller_buyer
        fips = by_id[sid].config["county_fips"]
        assert all(r["parcel_uid"].startswith(fips) for t, r in out if t == "instrument_parcel")


def test_two_digit_year_dates() -> None:
    """Pennington County SD: the century comes from the calendar or the document number."""
    today = date(2026, 12, 23)
    assert mmddyy_date("112267", 202000184, today) == "1967-11-22"
    assert mmddyy_date("112024", 202413302, today) == "2024-11-20"
    assert mmddyy_date("010501", 0, today) is None and mmddyy_date("010501", None, today) is None
    assert mmddyy_date("133267", 0, today) is None and mmddyy_date("      ", 0, today) is None


def test_price_needs_the_sale_number_of_the_filing_year(tmp_path: Path) -> None:
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={"rec": "mdy"}, partition="oid", price_needs_year="seq",
        doc_type={"field": "kind", "map": {"WD": "DEED"}, "default": "OTHER"})))  # fmt: skip
    rows = [{"doc": "1", "rec": "03/21/2024", "seq": "24-0207", "price": 5000, "kind": "WD"},
            {"doc": "2", "rec": "03/21/2024", "seq": "19-0207", "price": 5000, "kind": "wd "},
            {"doc": "3", "rec": "03/21/2024", "seq": None, "price": 5000, "kind": "T"}]  # fmt: skip
    out = [r for t, r in _facts(cls, rows) if t == "instrument"]
    assert [(r["doc_type"], r["consideration"] and int(r["consideration"])) for r in out] == [
        ("DEED", 5000), ("DEED", None), ("OTHER", None)]  # fmt: skip


def test_first_district_sd_last_deeds() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    counties = ("beadle", "deuel", "edmunds", "hamlin", "hand", "kingsbury")
    for county in counties:
        cls = by_id[f"sd.{county}.last_deed"]
        (path,) = (FIXTURES / cls.source_id).glob("*.json")
        out = _facts(cls, json.loads(path.read_text(encoding="utf-8"))["rows"])
        fips = cls.config["county_fips"]
        lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
        assert lots and all(u.startswith(f"{fips}-") and "." not in u for u in lots)
        assert not [t for t, _ in out if t == "party"]


def test_minnehaha_sd_sales_layers() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    sids = sorted(s for s in by_id if s.startswith("sd.minnehaha."))
    assert len(sids) == 7
    for sid in sids:
        (path,) = (FIXTURES / sid).glob("*.json")
        rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
        out = _facts(by_id[sid], rows)
        deeds = [r for t, r in out if t == "instrument"]
        assert deeds and all(d["consideration"] and d["recorded_on"] for d in deeds)
        lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
        assert len(lots) == len(deeds) and all(u.startswith("46099-") for u in lots)
        assert not [t for t, _ in out if t == "party"]  # the layers name the owner, not the sale


def test_first_district_sd_codes_follow_the_state_list() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    for county in ("beadle", "deuel", "edmunds", "hamlin", "hand", "kingsbury"):
        kinds = by_id[f"sd.{county}.last_deed"].config["doc_type"]["map"]
        assert kinds["TD"] == kinds["PD"] == kinds["CR"] == "DEED"
        assert kinds["DD"] == "TRANSFER_ON_DEATH_DEED"
        assert not {"CD", "C", "PR", "TJ", "TR", "OT", "AT", "TL"} & set(kinds)


def test_cass_nd_sales_name_both_sides() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    cls = by_id["nd.cass.property_sales"]
    (path,) = (FIXTURES / cls.source_id).glob("*.json")
    out = _facts(cls, json.loads(path.read_text(encoding="utf-8"))["rows"])
    deeds = [r for t, r in out if t == "instrument"]
    assert deeds and all(d["recorded_on"] for d in deeds)
    assert {r["role"] for t, r in out if t == "instrument_party"} == {"grantor", "grantee"}
    assert all(r["parcel_uid"].startswith("38017-") for t, r in out if t == "instrument_parcel")
    kinds = cls.config["doc_type"]["map"]
    assert kinds["PRD"] == kinds["SHFD"] == "DEED" and not {"CD", "TODD", "COD"} & set(kinds)


def test_wyoming_last_deeds_type_only_plain_deed_codes() -> None:
    by_id = {a.source_id: a for a in all_deed_adapters()}
    for sid, fips in (
        ("wy.converse.last_deed", "56009"),
        ("wy.hot_springs.last_deed", "56017"),
        ("wy.sheridan.last_deed", "56033"),
    ):
        (path,) = (FIXTURES / sid).glob("*.json")
        out = _facts(by_id[sid], json.loads(path.read_text(encoding="utf-8"))["rows"])
        deeds = [r for t, r in out if t == "instrument"]
        assert {d["doc_type"] for d in deeds} == {"DEED", "OTHER"}
        assert all(d["recorded_on"] and not d.get("consideration") for d in deeds)
        lots = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
        assert len(lots) == len(deeds) and all(u.startswith(f"{fips}-") for u in lots)
        assert not [t for t, _ in out if t == "party"]  # the layers name the owner, not the deed


def test_south_dakota_state_sales() -> None:
    """A blank state verdict is an accepted sale (DEED); a list of parcels is one link each, and
    an id the 2021 and 2022 files cut off at 20 characters is not linked."""
    by_id = {a.source_id: a for a in all_deed_adapters()}
    row = {"jurisdictionname": "Mc Cook", "jurisdictionfips": "46087", "sequence": "1",
           "document": "067-0452", "recordingdate": "2024-11-04", "saleprice": "87000"}  # fmt: skip
    out = _facts(by_id["sd.dor.property_sales"], [
        {**row, "statepid": "1345, 1376, 669", "rejectstatus": "NULL"},
        {**row, "sequence": "2", "statepid": "NULL", "rejectstatus": "5 - No money exchanged"},
    ])  # fmt: skip
    assert [r["doc_type"] for t, r in out if t == "instrument"] == ["DEED", "OTHER"]
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "46087-1345", "46087-1376", "46087-669"]  # fmt: skip
    old = {"county": "CUSTER", "instrument_date": "2021-12-14", "selling_price": "0",
           "rejected": "0"}  # fmt: skip
    out = _facts(by_id["sd.dor.property_sales_2021_2022"], [
        {**old, "sequence": "1", "doc_type": "CONTRACT FOR DEED", "parcel_no": "12, 13"},
        {**old, "sequence": "2", "doc_type": "TAX DEED", "parcel_no": "01-0203-045-0607-089"},
        {**old, "sequence": "3", "doc_type": "TRUST DEED", "parcel_no": "NULL"},
    ])  # fmt: skip
    assert [r["doc_type"] for t, r in out if t == "instrument"] == [
        "LAND_CONTRACT", "DEED", "OTHER"]  # fmt: skip
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "46033-12", "46033-13"]  # fmt: skip


def test_requests_are_two_seconds_apart_by_default(tmp_path: Path) -> None:
    cls = deed_adapter_for(load_deed_config(_cfg(tmp_path)))
    assert cls().client.min_interval_s == 2.0
    slow = deed_adapter_for(load_deed_config(_cfg(tmp_path, min_interval_s=3)))
    assert slow().client.min_interval_s == 3.0
    assert min(a().client.min_interval_s for a in all_deed_adapters()) >= 2.0
