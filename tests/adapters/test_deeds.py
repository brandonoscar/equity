"""Deed and sales sources in config/deeds/: date formats, id rewrites, windows, fixtures."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched
from equity.adapters.deeds import (
    all_deed_adapters,
    deed_adapter_for,
    load_deed_config,
    mdy_date,
    parts_date,
    text_date,
    ymd_date,
)
from equity.adapters.liens import LienConfigError
from equity.config import CONFIG_DIR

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
    # A two-digit year is never a day still to come (Onslow County NC's SALEDATE).
    assert text_date("31-MAY-07", "dd-mon-yy") == "2007-05-31"
    assert text_date("30-Nov-88", "dd-mon-yy") == "1988-11-30"
    assert text_date("31-FEB-07", "dd-mon-yy") is None and text_date("", "dd-mon-yy") is None
    assert text_date("31-MAY-2007", "dd-mon-yy") is None
    assert text_date("May 15 2017 12:00AM", "mon d yyyy") == "2017-05-15"
    assert text_date("Jul  9 2011", "mon d yyyy") == "2011-07-09"
    assert text_date("08-02-2019", "mm-dd-yyyy") == "2019-08-02"
    assert text_date("13-02-2019", "mm-dd-yyyy") is None
    assert text_date(" ", "mon d yyyy") is None and text_date(None, "mon d yyyy") is None


def test_two_digit_years_follow_the_configs_fixed_pivot(tmp_path: Path) -> None:
    assert text_date("30-SEP-26", "dd-mon-yy", 30) == "2026-09-30"
    assert text_date("30-JUN-94", "dd-mon-yy", 30) == "1994-06-30"
    assert text_date("01-JAN-30", "dd-mon-yy", 30) == "1930-01-01"
    assert text_date("30-SEP-2026", "dd-mon-yy", 30) is None
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={"rec": "dd-mon-yy"}, century_pivot=30, partition="oid",
        rewrite={})))  # fmt: skip
    rows = [{"doc": "D1", "rec": "01-AUG-17", "span": "1", "price": 250000}]
    (inst,) = [r for t, r in _facts(cls, rows) if t == "instrument"]
    assert inst["recorded_on"] == date(2017, 8, 1)


def test_read_whole_formats_are_parsed_on_rows(tmp_path: Path) -> None:
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={"rec": "mmddyyyy"}, partition="oid", rewrite={},
        parcel={"kind": "pin", "field": "span", "county_fips": "24510"})))  # fmt: skip
    rows = [{"doc": "D1", "rec": "05222023", "span": "0001 001", "price": 250000},
            {"doc": "D2", "rec": "", "span": "0001 002", "price": 1}]  # fmt: skip
    (inst,) = [r for t, r in _facts(cls, rows) if t == "instrument"]  # D2 has no date
    assert inst["recorded_on"] == date(2023, 5, 22)


def test_dates_split_over_number_columns(tmp_path: Path) -> None:
    parts = {"century": "cc", "year": "yy", "month": "mm", "day": "dd"}

    def on(cc: Any, yy: Any, mm: Any, dd: Any) -> str | None:
        return parts_date({"cc": cc, "yy": yy, "mm": mm, "dd": dd}, parts)

    assert on(19, 83, 7, 1) == "1983-07-01" and on(20, 5, 3, 2) == "2005-03-02"
    assert on("20", "18", "05", "7.0") == "2018-05-07"
    assert on(20, 23, 2, 30) is None and on(20, 23, 0, 1) is None  # no such day or month
    assert on(None, 23, 2, 3) is None and on(20, " ", 2, 3) is None and on(20, 2023, 2, 3) is None
    whole = {"year": "yy", "month": "mm", "day": "dd"}
    assert parts_date({"yy": 2022, "mm": 4, "dd": 11}, whole) == "2022-04-11"
    assert parts_date({"yy": 0, "mm": 0, "dd": 0}, whole) is None
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={}, date_field="sold", date_parts={"sold": parts},
        partition="oid")))  # fmt: skip
    rows = [{"doc": "D1", "cc": 19, "yy": 83, "mm": 7, "dd": 1, "span": "78625010932"},
            {"doc": "D2", "cc": 0, "yy": 0, "mm": 0, "dd": 0, "span": "78625010932"}]  # fmt: skip
    (inst,) = [r for t, r in _facts(cls, rows) if t == "instrument"]  # D2 has no date
    assert inst["recorded_on"] == date(1983, 7, 1)


def test_first_filled_date_and_rewrites_in_order(tmp_path: Path) -> None:
    pad = [{"pattern": r"^(\d+)-([A-Z])$", "replace": r"000\1\2"},
           {"pattern": r"^\d*(\d{4}[A-Z])$", "replace": r"\1"}]  # fmt: skip
    cls = deed_adapter_for(load_deed_config(_cfg(
        tmp_path, date_format={}, date_field="day", first_of={"day": ["sold", "rec"]},
        partition="oid", rewrite={"span": pad})))  # fmt: skip
    rows = [{"doc": "D1", "sold": None, "rec": "2019-05-06", "span": "618-H"},
            {"doc": "D2", "sold": "2001-02-03", "rec": "2019-05-06", "span": "1210-K"},
            {"doc": "D3", "sold": " ", "rec": None, "span": "no lot"}]  # fmt: skip
    facts = _facts(cls, rows)
    days = [r["recorded_on"] for t, r in facts if t == "instrument"]
    assert days == [date(2019, 5, 6), date(2001, 2, 3)]  # D3 has no date
    assert [cls()._derive(r)["span"] for r in rows] == ["0618H", "1210K", "no lot"]


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"date_format": {"rec": "dmy"}}, "date_format"),
        ({"date_format": {"rec": "mdy"}, "partition": "month"}, "mdy date windows"),
        ({"date_format": {"rec": "mmddyyyy"}}, "read the source whole"),
        ({"century_pivot": 0}, "century_pivot"),
        ({"rewrite": {"span": {"pattern": "x"}}}, "pattern and replace"),
        (
            {"rewrite": {"span": [{"pattern": "x", "replace": "y"}, {"pattern": "x"}]}},
            "pattern and replace",
        ),
        ({"first_of": {"sold": ["a"]}}, "two or more fields"),
        ({"date_parts": {"sold": {"year": "yy", "month": "mm"}}}, "year, month and day"),
        (
            {"date_parts": {"sold": {"year": "yy", "month": "mm", "day": "dd"}}},
            "read the source whole",
        ),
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


def test_a_deed_dated_after_the_day_it_was_read_is_no_deed(tmp_path: Path) -> None:
    rows = [{"doc": "D1", "rec": int(f"{AT:%Y%m%d}"), "span": "78625010932"},
            {"doc": "D2", "rec": 20990212, "span": "78625010932"}]  # fmt: skip
    kept = lambda cls: sorted(  # noqa: E731
        r["instrument_number"] for t, r in _facts(cls, rows) if t == "instrument")  # fmt: skip
    assert kept(deed_adapter_for(load_deed_config(_cfg(tmp_path)))) == ["D1"]
    # Another list may date its rows ahead: an auction, a hearing.
    ahead = deed_adapter_for(load_deed_config(_cfg(tmp_path, doc_type="LIS_PENDENS")))
    assert kept(ahead) == ["D1", "D2"]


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


def test_a_row_with_several_sales_is_one_deed_per_sale(tmp_path: Path) -> None:
    slots = {"count": 3, "fields": {"rec": "D_{n}", "price": "P_{n}", "buyer": "OWN_{n}"}}
    over: dict[str, Any] = {"sales_per_row": slots, "uid": ["span", "rec"], "partition": "oid",
                            "date_format": {"rec": "mmddyyyy"}, "first_year": 1901}  # fmt: skip
    cls = deed_adapter_for(load_deed_config(_cfg(tmp_path, **over)))
    assert {"OWN_1", "OWN_2", "OWN_3"} <= set(cls.pii_fields)  # masked in fixtures
    row = {"span": "78625010932", "D_1": "05222023", "P_1": 90000, "OWN_1": "JANE ROE",
           "D_2": "01022001", "P_2": 0, "OWN_2": "JOHN DOE", "D_3": "05222062"}  # fmt: skip
    facts = _facts(cls, [row, {**row, "span": "1", "D_1": "01011900", "D_2": ""}])
    deeds = [r for t, r in facts if t == "instrument"]
    assert {(str(d["recorded_on"]), d["doc_type"]) for d in deeds} == {
        ("2023-05-22", "DEED"), ("2001-01-02", "DEED")}  # fmt: skip
    assert {r["raw_name"] for t, r in facts if t == "party"} == {"JANE ROE", "JOHN DOE"}
    assert len({r["parcel_uid"] for t, r in facts if t == "instrument_parcel"}) == 1
    for bad in ({**slots, "count": 1}, {**slots, "fields": {"rec": "D_1"}},
                {**slots, "fields": {"price": "P_{n}"}}):  # fmt: skip
        with pytest.raises(LienConfigError, match="sales_per_row"):
            load_deed_config(_cfg(tmp_path, **{**over, "sales_per_row": bad}))
    with pytest.raises(LienConfigError, match="read the source whole"):
        load_deed_config(_cfg(tmp_path, **{**over, "partition": "year"}))


def test_santa_cruz_reads_priced_records_as_deeds_and_drops_placeholder_dates() -> None:
    cls = deed_adapter_for(load_deed_config(
        CONFIG_DIR / "deeds" / "az.santa_cruz.property_sales.yaml"))  # fmt: skip
    base = {"OBJECTID_1": 1, "PARCELNO": "10134002A"}
    rows = [
        {**base, "RECEPTIONNO": "20110000001", "SALEDATE": "2011-09-01", "SALEPRICE": 54900},
        {**base, "RECEPTIONNO": "20120000002", "SALEDATE": "2012-03-27", "SALEPRICE": 0},
        {**base, "RECEPTIONNO": "20080000003", "SALEDATE": "1800-01-01", "SALEPRICE": 0},
        {**base, "RECEPTIONNO": "20080000004", "SALEDATE": "8200-01-12", "SALEPRICE": 5},
    ]
    facts = _facts(cls, rows)
    got = [(r["recorded_on"], r["doc_type"], r["consideration"]) for t, r in facts
           if t == "instrument"]  # fmt: skip
    assert sorted(got, key=lambda g: g[0]) == [
        (date(2011, 9, 1), "DEED", 54900), (date(2012, 3, 27), "OTHER", None)]  # fmt: skip
    assert {r["parcel_uid"] for t, r in facts if t == "instrument_parcel"} == {"04023-10134002A"}


def test_cleveland_blanks_the_placeholder_seller() -> None:
    cls = deed_adapter_for(load_deed_config(CONFIG_DIR / "deeds" / "ok.cleveland.last_sale.yaml"))
    row = {"OBJECTID": 1, "UserAccount": "R0000001", "SaleDate": 1651536000000,
           "SalePrice": 1000, "InstrumentType": "DAF - Death Affida", "Grantor": "SELLER ",
           "Grantee": "TESTOWNER B", "LegalReference": "1-2"}  # fmt: skip
    facts = _facts(cls, [row, {**row, "UserAccount": "R0000002", "Grantor": "TESTOWNER SELLER"}])
    assert sorted({r["raw_name"] for t, r in facts if t == "party"}) == [
        "TESTOWNER B", "TESTOWNER SELLER"]  # fmt: skip
    assert {r["doc_type"] for t, r in facts if t == "instrument"} == {"AFFIDAVIT"}


def test_us_text_reads_each_countys_spelling() -> None:
    """NC OneMap: one date column, spelled a different way by each county."""
    for text in ("20210713", "7/13/2021 12:00:00 AM", "07/13/2021", "2021-7-13",
                 "2021-07-13T00:00:00Z", "2021/07/13", "2021-07-13 15:21:27.000",
                 "07-13-2021"):  # fmt: skip
        assert text_date(text, "us text") == "2021-07-13", text
    assert text_date("13-JUL-21", "us text") is None  # no pivot, no century
    assert text_date("13-JUL-21", "us text", 27) == "2021-07-13"
    assert text_date("28-NOV-61", "us text", 27) == "1961-11-28"
    for text in ("0", "00000000", "0-0-0", "00/00/1989", "2015", "4/2016", "201701", "", None):
        assert text_date(text, "us text", 27) is None, text


@pytest.mark.parametrize(
    ("text", "pivot", "want"),
    [
        ("11-05-15", 27, "2015-11-05"),
        ("9/27/21", 27, "2021-09-27"),
        ("03-14-78", 27, "1978-03-14"),
        ("11-05-15", 0, None),  # no pivot: the century is not guessed
        ("04-31-92", 27, None),
        ("0-0-0", 27, None),
        ("00080422", 27, None),  # year 8
        ("12/1/0072", 27, None),
        ("10221021", 0, None),
        ("18570826", 0, "1857-08-26"),
        ("12/30/1999", 0, "1999-12-30"),
        ("15-JUN-21", 27, "2021-06-15"),
    ],
)
def test_us_text_short_years_need_a_pivot_and_old_years_are_no_date(
    text: str, pivot: int, want: str | None
) -> None:
    assert text_date(text, "us text", pivot) == want
