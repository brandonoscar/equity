"""Deed and sales sources in config/deeds/: date formats, id rewrites, windows, fixtures."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.deeds import (
    all_deed_adapters,
    book_search_rows,
    deed_adapter_for,
    load_deed_config,
    mdy_date,
    text_date,
    ymd_date,
)
from equity.adapters.http import Response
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


def test_colorado_assessor_sales_keep_the_window_and_the_land_sales() -> None:
    def real(sid: str) -> type:
        (cls,) = [c for c in all_deed_adapters() if c.source_id == sid]
        return cls

    head = "PARCEL\tSALEDATE\tSALEPRICE\tAsrSaleCmnt\r\n"
    lines = [
        "0100000001\t20161211\t90000\tArms-Length Sale",
        "100000002\t20261102\t0\t",
        "0100000003\t20161210\t90000\t",  # before the window
        "0100000004\t20270105\t90000\t",  # a date in the future
        "0100000005\t \t \t",  # never sold
        " TEST SUB NO 2\t20200101\t5\t",  # the tail of a split record
    ]
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("EPC Parcel Data.txt", head + "\r\n".join(lines))
    el_paso = real("co.el_paso.last_sale")
    rows = el_paso()._file_rows(body.getvalue())
    out = [r for t, r in _facts(el_paso, rows) if t == "instrument"]
    assert sorted((r["recorded_on"], r["consideration"]) for r in out) == [
        (date(2016, 12, 11), Decimal(90000)), (date(2026, 11, 2), None)]  # fmt: skip

    teller = real("co.teller.property_sales")
    (path,) = (FIXTURES / teller.source_id).glob("*.json")
    out = [r for t, r in _facts(teller, json.loads(path.read_text())["rows"]) if t == "instrument"]
    # a mobile home's title transfer is not a deed of the land
    assert {(r["doc_type_raw"], r["doc_type"]) for r in out} == {
        ("WD", "DEED"), ("QC", "DEED"), ("TTRN", "OTHER")}  # fmt: skip


def test_book_search_posts_one_book_and_links_every_parcel_of_the_deed() -> None:
    (cls,) = [c for c in all_deed_adapters() if c.source_id == "az.mohave.affidavit_sales"]
    flat = [{"success": 1, "results": 2}, True, [3, 10],
            {"saleParcel": 4, "associatedParcels": 5, "salePropertyType": 7, "salePrice": 8,
             "saleDate": 9, "receptionNumber": 14},
            "110-04-030", [6], "110-04-031A", "Vacant Land", "$32,000", "03/01/2026",
            {"saleParcel": 11, "associatedParcels": 12, "salePropertyType": 7, "salePrice": 13,
             "saleDate": 9, "receptionNumber": 15},
            "110-05-001", [], "$52,000", "2026000643", "2026000644"]  # fmt: skip
    answer = json.dumps({"type": "success", "status": 200, "data": json.dumps(flat)}).encode()
    sent: list[tuple[str, bytes, dict[str, str]]] = []

    class Client:
        def post_bytes(self, url: str, body: bytes, headers: dict[str, str]) -> Response:
            sent.append((url, body, headers))
            return Response(url, 200, answer, "application/json", AT)

    a = cls(Client())  # type: ignore[call-arg]
    parts = list(a.partitions())
    assert parts[0] == {"book": "101"} and len(parts) == 116
    got = a.fetch(FetchRequest({"book": "110"}))
    url, body, headers = sent[0]
    assert url.endswith("/affidavit_of_value_search?/search")
    assert b"book=110&" in body and b"date_from=12%2F11%2F2016" in body
    assert headers["Origin"] == "https://appsweb.mohave.gov"
    rows = [(r.table, r.row) for r in a.normalize(got)]
    deeds = [r for t, r in rows if t == "instrument"]
    assert [(d["doc_type"], str(d["recorded_on"]), str(d["consideration"])) for d in deeds] == [
        ("DEED", "2026-03-01", "32000"), ("DEED", "2026-03-01", "52000")]  # fmt: skip
    assert {r["parcel_uid"] for t, r in rows if t == "instrument_parcel"} == {
        "04015-11004030", "04015-11004031A", "04015-11005001"}  # fmt: skip
    with pytest.raises(LienConfigError, match="book search answered"):
        book_search_rows(b'{"type":"failure","status":400}')
