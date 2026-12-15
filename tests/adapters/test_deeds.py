"""Deed and sales sources in config/deeds/: date formats, id rewrites, windows, fixtures."""

from __future__ import annotations

import json
import urllib.parse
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
    text_date,
    ymd_date,
)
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
        ({"year_windows": True}, "year_windows needs api csv"),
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


def test_wv_pending_transfers_link_to_the_wv_parcel_ids() -> None:
    """NewOwner rows become DEEDs (book/page = NewBook/NewPage) on the parcel id
    wv.statewide.parcels writes, including its numbering of the four M counties."""
    from equity.adapters.wv.parcel_ids import parcel_uid_from_clean

    (cls,) = [a for a in all_deed_adapters() if a.source_id == "wv.statewide.pending_transfers"]
    rows = [
        {"CleanParcelID": f"{n:02d}0200010002000{n:02d}000", "CountyName": name,
         "Owner1": "TESTOWNER SELLER", "Owner2": "", "OwnerAddress1": "1 TEST ST",
         "OwnerCity": "TESTTOWN", "OwnerStateCode": "WV", "OwnerZipCode": "26201",
         "NewOwner": f"TESTOWNER BUYER{n} LLC", "NewOwnerAddress1": "2 TEST ST",
         "NewOwnerAddress3": "TESTTOWN WV 26201 1234", "NewBook": "577", "NewPage": f"{n}"}
        for n, name in ((1, "Barbour"), (24, "Marion"), (25, "Marshall"), (26, "Mason"),
                        (27, "McDowell"))
    ]  # fmt: skip
    out = _facts(cls, rows)
    insts = [r for t, r in out if t == "instrument"]
    assert {(i["doc_type"], i["book_type"], i["book"]) for i in insts} == {("DEED", "DEED", "577")}
    assert sorted(i["page"] for i in insts) == ["1", "24", "25", "26", "27"]
    assert all(i["recorded_on"] == AT.date() for i in insts)  # no date published: read date
    links = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert links == {parcel_uid_from_clean(r["CleanParcelID"]) for r in rows}
    roles = sorted(r["role"] for t, r in out if t == "instrument_party")
    assert roles == ["grantee"] * 5 + ["grantor"] * 5
    zips = {r["zip5"] for t, r in out if t == "address"}
    assert zips == {"26201"}  # 'CITY ST 12345 6789' is cut to the ZIP
    assert {r["city"] for t, r in out if t == "address"} == {"TESTTOWN"}


def _deeds(source_id: str) -> Any:
    from equity.adapters.registry import by_source_id

    return by_source_id(source_id)


def test_md_county_sales_link_to_the_statewide_sdat_account_ids() -> None:
    """Baltimore City and Prince George's last sales become DEEDs on the md.statewide.parcels
    id (SDAT ACCTID), grantee = the current owner, book/page = the deed liber/folio."""
    city = _facts(_deeds("md.baltimore_city.sales"), [
        {"BLOCKLOT": "1833 012", "WARD": "01", "SECTION": "040", "SALEDATE": "01112019",
         "SALEPRIC": 315000, "DEEDBOOK": "MB 20791", "DEEDPAGE": "0358",
         "OWNER_1": "TESTOWNER BUYER LLC", "OWNER_2": "   "},
        {"BLOCKLOT": "1739 027A", "WARD": "01", "SECTION": "010", "SALEDATE": "10171975",
         "SALEPRIC": 0, "DEEDBOOK": "RHB03281", "DEEDPAGE": "0600", "OWNER_1": "TESTOWNER B"},
        {"BLOCKLOT": "1739 028", "WARD": "01", "SECTION": "010", "SALEDATE": "00000000",
         "SALEPRIC": 0, "DEEDBOOK": "", "DEEDPAGE": "", "OWNER_1": "TESTOWNER C"},
    ])  # fmt: skip
    insts = sorted((r for t, r in city if t == "instrument"), key=lambda r: r["recorded_on"])
    assert [(i["recorded_on"], i["book"], i["page"], i["consideration"]) for i in insts] == [
        (date(1975, 10, 17), "RHB 03281", "0600", None),
        (date(2019, 1, 11), "MB 20791", "0358", 315000),
    ]  # an all-zero sale date is no sale
    assert {r["parcel_uid"] for t, r in city if t == "instrument_parcel"} == {
        "24510-0301041833012", "24510-0301011739027A"}  # fmt: skip
    assert sorted(r["role"] for t, r in city if t == "instrument_party") == ["grantee"] * 2

    pg = _facts(_deeds("md.prince_georges.sales"), [
        {"account": "0000026", "property_id": "010000026", "transfer_date": "20030501",
         "sales_price": "2600000", "liber": "17296", "folio": "069",
         "owner_name": "TESTOWNER BUYER LLC", "mail_street": "1 TEST ST",
         "mail_city": "TESTTOWN", "mail_state": "MD", "mail_zip5": "20782"},
        {"account": "0000026", "property_id": "010000026", "transfer_date": "20030501",
         "sales_price": "2600000", "liber": "17296", "folio": "069",
         "owner_name": "TESTOWNER BUYER LLC", "mail_street": "1 TEST ST",
         "mail_city": "TESTTOWN", "mail_state": "MD", "mail_zip5": "20782"},
        {"account": "0000027", "property_id": "010000027", "transfer_date": "ZZZZZZZZ"},
    ])  # fmt: skip
    (inst,) = [r for t, r in pg if t == "instrument"]  # repeated rows are one deed
    assert (inst["recorded_on"], inst["book"], inst["page"]) == (date(2003, 5, 1), "17296", "069")
    assert [r["parcel_uid"] for t, r in pg if t == "instrument_parcel"] == ["24033-17010000026"]
    assert [r["zip5"] for t, r in pg if t == "address"] == ["20782"]


def test_md_sdat_transfers_carry_the_deed_reference_with_the_clerks_initials() -> None:
    """Transfer 1's deed is DEED REFERENCE 1, transfer 2's is segment 1's grantor deed
    reference; the clerk's initials prefix the liber and a '00000' liber is no reference."""
    t1 = _deeds("md.sdat.transfers_1")
    acct, county = "account_id_mdp_field_acctid", "county_name_mdp_field_cntyname"
    date_1 = "sales_segment_1_transfer_date_yyyy_mm_dd_mdp_field_tradate_sdat_field_89"
    ref = "deed_reference_1_{}_mdp_field_dr1{}_sdat_field_{}"
    rows = [{acct: f"0301041833 01{n}", county: "Baltimore City", date_1: "2019.01.11",
             ref.format("clerk_initials", "clerk", 29): clerk,
             ref.format("liber", "liber", 30): liber, ref.format("folio", "folio", 31): folio}
            for n, clerk, liber, folio in ((1, "FMC", "05685", "0038"), (2, "", "20791", "358"),
                                           (3, "", "00000", "0000"))]  # fmt: skip
    insts = {r["instrument_number"]: r for t, r in _facts(t1, rows) if t == "instrument"}
    got = {k[:14]: (r["book_type"], r["book"], r["page"]) for k, r in insts.items()}
    assert got == {"0301041833 011": ("DEED", "FMC 05685", "0038"),
                   "0301041833 012": ("DEED", "20791", "358"),
                   "0301041833 013": (None, None, None)}  # fmt: skip
    seg1_grantor_liber = "sales_segment_1_grantor_deed_reference_1_liber_mdp_field_gr1libr1"
    assert _deeds("md.sdat.transfers_2").config["book"][1].startswith(seg1_grantor_liber)


class _FileClient:
    """A PoliteClient stand-in serving one file; counts the downloads."""

    def __init__(self, content: bytes) -> None:
        self.content, self.calls = content, 0

    def get(self, url: str, *args: Any, **kwargs: Any) -> Any:
        from types import SimpleNamespace

        self.calls += 1
        return SimpleNamespace(status=200, content=self.content, url=url, retrieved_at=AT)


def test_king_sales_read_in_year_windows_from_one_download() -> None:
    """wa.king.rp_sales: a zipped csv read once and split into year partitions; Major + Minor
    make the 10-digit King parcel, RecordingNbr the instrument number (the uid when blank)
    and, by its first 8 digits, the recording date (the DocumentDate when blank), the
    DocumentDate executed_on, SaleInstrument codes the doc_type_raw label, contracts
    LAND_CONTRACT."""
    import io
    import zipfile

    (cls,) = [a for a in all_deed_adapters() if a.source_id == "wa.king.rp_sales"]
    head = ("ExciseTaxNbr,Major,Minor,DocumentDate,SalePrice,RecordingNbr,SellerName,BuyerName,"
            "SaleInstrument\n")  # fmt: skip
    lines = [
        '1,"012345","0010","06/30/1985","0","198507010001","TESTOWNER A","TESTOWNER B","3"\n',
        '2,"012345","0010","05/08/2003","250000","20030606003335","TESTOWNER B","TESTOWNER C",'
        '"10"\n',
        '3,"000000","0000","12/31/2003","0","","TESTOWNER C","TESTOWNER D LLC","0"\n',
        '4,"543210","0020","01/02/2026","100","","TESTOWNER D LLC","TESTOWNER E","15"\n',
    ]  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("EXTR_RPSale.csv", head + "".join(lines))
    client = _FileClient(buf.getvalue())
    adapter = cls(client=client)  # type: ignore[arg-type]
    parts = list(adapter.partitions())
    assert parts[0] == {"from": "0001-01-01", "to": "1991-01-01"}
    assert parts[-1]["to"] == "9999-01-01" and {"from": "2003-01-01", "to": "2004-01-01"} in parts
    insts: dict[str, dict[str, Any]] = {}
    links: dict[str, str] = {}
    for p in (parts[0], {"from": "2003-01-01", "to": "2004-01-01"}, parts[-1]):
        fetched = adapter.fetch(FetchRequest(p))
        for r in cls().normalize(fetched):
            if r.table == "instrument":
                insts[str(r.row["instrument_number"])] = dict(r.row)
            if r.table == "instrument_parcel":
                links[str(r.row["instrument_uid"])] = str(r.row["parcel_uid"])
    assert client.calls == 1  # every window read from the one download
    assert sorted(insts) == ["198507010001", "20030606003335", "3-000000-0000", "4-543210-0020"]
    old, contract = insts["198507010001"], insts["20030606003335"]
    assert old["recorded_on"] == date(1985, 7, 1) and old["executed_on"] == date(1985, 6, 30)
    assert old["doc_type"] == "DEED"
    assert old["doc_type_raw"] == "Statutory Warranty Deed" and old["consideration"] is None
    assert contract["recorded_on"] == date(2003, 6, 6)
    assert contract["executed_on"] == date(2003, 5, 8)
    assert insts["3-000000-0000"]["recorded_on"] == date(2003, 12, 31)  # no number: doc date
    assert contract["doc_type"] == "LAND_CONTRACT"
    assert contract["doc_type_raw"] == "Real Estate Contract"
    assert str(contract["consideration"]) == "250000"
    assert insts["3-000000-0000"]["doc_type_raw"] == "0"  # not in the lookup: as published
    assert links[old["instrument_uid"]] == "53033-0123450010"
    assert insts["3-000000-0000"]["instrument_uid"] not in links  # all zeros: no parcel
    assert links[insts["4-543210-0020"]["instrument_uid"]] == "53033-5432100020"


ISSG = ("oh.brown.auditor_transfers", "oh.carroll.auditor_transfers",
        "oh.fayette.auditor_transfers", "oh.morgan.auditor_transfers",
        "oh.shelby.auditor_transfers")  # fmt: skip


def _issg_zip(rows: list[dict[str, str]]) -> bytes:
    """An ISSG 'PublicRecords' extract: a zip of XML tables, one element per row."""
    import io
    import zipfile
    from xml.sax.saxutils import quoteattr

    elems = "".join("<Parcel_Transfer " + " ".join(f"{k}={quoteattr(v)}" for k, v in r.items())
                    + " />" for r in rows)  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Parcel Owner.xml", "<Parcel_Owners />")
        z.writestr("Parcel Transfer.xml", '﻿<?xml version="1.0" encoding="utf-8"?>'
                   f"<Parcel_Transfers>{elems}</Parcel_Transfers>")  # fmt: skip
    return buf.getvalue()


def _files_client(files: dict[str, bytes]) -> Any:
    """A client serving each file by the end of its (unquoted) url; robots.txt is a 404."""
    from collections.abc import Mapping

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        for end, body in files.items():
            if urllib.parse.unquote(url).endswith(end):
                return 200, body, ""
        return 404, b"", ""

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def _served(cls: type, files: dict[str, bytes]) -> list[tuple[str, dict[str, Any]]]:
    """Every partition fetched from `files` and normalized."""
    a = cls(_files_client(files))
    return [(r.table, dict(r.row)) for p in a.partitions()
            for r in a.normalize(a.fetch(FetchRequest(p)))]  # fmt: skip


def test_issg_auditor_transfers_are_deeds_on_the_statewide_parcel_ids() -> None:
    """The ISSG county Auditor extracts' Parcel Transfer table: one DEED per (conveyance,
    parcel) with the deed volume/page, the conveyance number and the consideration, seller as
    grantor and buyer (with contact address) as grantee, on <county>-<Parcel_Number_U> (the
    oh.statewide.parcels parcel id). The 1/1/0001 placeholder date is no date; the Auditor's
    '** NOT ON FILE **' address is no address; an affidavit is an AFFIDAVIT; attributes not
    selected (extract id, listed and contact names, seller address) are never read."""
    configs = {sid: _deeds(sid).config for sid in ISSG}
    for sid, cfg in configs.items():  # one pattern: only the county and its file differ
        assert (cfg["api"], cfg["xml_row"], cfg["zip_member"]) == (
            "xml", "Parcel_Transfer", "Parcel Transfer.xml")  # fmt: skip
        assert cfg["parcel"] == {"kind": "pin", "field": "parcel_number_u",
                                 "county_fips": cfg["county_fips"]}  # fmt: skip
        same = ("select", "uid", "parties", "skip_rows", "rewrite", "us_dates", "book")
        assert {k: cfg[k] for k in same} == {k: configs[ISSG[0]][k] for k in same}, sid
        assert set(cfg["doc_type"]["map"].values()) <= {"AFFIDAVIT", "LAND_CONTRACT", "LEASE",
                                                        "COURT_ORDER", "OTHER"}  # fmt: skip
    base = {"Extract_ID": "5910", "Property_ID": "2", "Parcel_Number": "010-000-010-0",
            "Parcel_Number_U": "0100000100", "Tax_Year": "2021", "Number_Of_Parcels": "1",
            "Listed_Name": "TESTOWNER LISTED", "Owner_Contact_Name": "TESTOWNER CONTACT",
            "Owner_Contact_City": "TESTTOWN", "Owner_Contact_State": "OH",
            "Owner_Contact_ZipCode": "43756-1234", "Deed_Volume": "", "Deed_Page": "",
            "Valid_Sale": "NO", "Seller_Deeded_Name": "TESTOWNER SELLER LLC",
            "Seller_Owner_Contact_Address": "9 TEST ST"}  # fmt: skip
    rows = [
        {**base, "Conveyance_ID": "10", "Sequence": "1", "Conveyance_Number": "2021-123",
         "Date_Conveyed": "6/20/2021 12:00:00 AM", "Consideration": "125000.00",
         "Instrument": "GENERAL WARRANTY DEED", "Deeded_Name": "TESTOWNER BUYER",
         "Owner_Contact_Address": "1 TEST ST", "Deed_Volume": "239", "Deed_Page": "1012",
         "Valid_Sale": "YES"},
        {**base, "Conveyance_ID": "11", "Sequence": "2", "Conveyance_Number": "",
         "Date_Conveyed": "1/1/0001 12:00:00 AM", "Consideration": "0.00",
         "Instrument": "???", "Deeded_Name": "TESTOWNER NODATE",
         "Owner_Contact_Address": "2 TEST ST"},
        {**base, "Conveyance_ID": "12", "Sequence": "3", "Conveyance_Number": "",
         "Date_Conveyed": "3/4/2024 12:00:00 AM", "Consideration": "0.00",
         "Instrument": "AFFIDAVIT", "Deeded_Name": "TESTOWNER HEIR",
         "Owner_Contact_Address": "** NOT ON FILE **", "Owner_Contact_City": "",
         "Owner_Contact_State": "", "Owner_Contact_ZipCode": ""},
    ]  # fmt: skip
    morgan = _deeds("oh.morgan.auditor_transfers")
    files = {"XMLExtract.zip": _issg_zip(rows)}
    raw = json.loads(morgan(_files_client(files)).fetch(FetchRequest({"file": "all"})).content)
    assert [r["date_conveyed"] for r in raw["rows"]] == ["2021-06-20", "2024-03-04"]
    assert not {"extract_id", "listed_name", "owner_contact_name", "tax_year",
                "seller_owner_contact_address"} & set(raw["rows"][0])  # fmt: skip
    out = _served(morgan, files)
    insts = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["recorded_on"])
    got = [(i["recorded_on"], i["doc_type"], i["doc_type_raw"], i["book_type"], i["book"],
            i["page"], i["instrument_number"], str(i["consideration"])) for i in insts]  # fmt: skip
    assert got == [
        (date(2021, 6, 20), "DEED", "GENERAL WARRANTY DEED", "DEED", "239", "1012", "2021-123",
         "125000.00"),
        (date(2024, 3, 4), "AFFIDAVIT", "AFFIDAVIT", None, None, None, "12-2", "None"),
    ]  # fmt: skip
    links = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert links == {"39115-0100000100"}
    roles = sorted((r["role"], r["seq"]) for t, r in out if t == "instrument_party")
    assert roles == [("grantee", 1), ("grantee", 1), ("grantor", 1), ("grantor", 1)]
    names = sorted((r["raw_name"], r["address_id"] is not None) for t, r in out if t == "party")
    assert names == [("TESTOWNER BUYER", True), ("TESTOWNER HEIR", False),
                     ("TESTOWNER SELLER LLC", False), ("TESTOWNER SELLER LLC", False)]  # fmt: skip
    (addr,) = [r for t, r in out if t == "address"]
    assert (addr["line1"], addr["city"], addr["state"], addr["zip5"]) == (
        "1 TEST ST", "TESTTOWN", "OH", "43756")  # fmt: skip


def test_geauga_transfer_reports_are_one_partition_per_linked_workbook() -> None:
    """oh.geauga.auditor_transfers: every complete-year and monthly transfer report linked on
    the Auditor's home page (not the daily or weekly ones) is a partition; rows become DEEDs
    with the OR volume/page and conveyance number on 39055-<Property Number> (the
    oh.statewide.parcels id, '11-256900'); an easement is OTHER."""
    from .test_liens import _xlsx

    geauga = _deeds("oh.geauga.auditor_transfers")
    doc = "https://realestate.geauga.oh.gov/api/Document/"
    page = "".join(f'<a href="{pad}{doc}{name}">x</a>' for pad, name in (
        ("", "2025%20Complete%20Transfer%20Report.xlsx"),
        ("  ", "October%202026%20Transfer%20Report.xlsx"),  # the page pads some hrefs
        ("", "12-07-2026%20Transfer%20Report.xlsx"),
        ("", "November%2030th%20-%20December%204th%20-%20Wkly%20Transfer%20Report.xlsx"),
    ))  # fmt: skip
    head = ["Date Conveyance", "Conveyance Number", "Instrument", "Property Number", "Grantor",
            "Grantee", "Owner Contact Name", "Owner Contact Address", "Owner Contact City",
            "Owner Contact State", "Owner Contact Zip", "Sales Amount", "Volume",
            "Page"]  # fmt: skip
    year = _xlsx([head, ["45660", "1", "WARRANTY DEED", "11-256900", "TESTOWNER SELLER",
                         "TESTOWNER BUYER LLC", "TESTOWNER BUYER LLC", "1 TEST ST",
                         "TESTTOWN", "OH", "44026-1420", "1862700", "2195", "3010"]],
                 date_cells=("A2",))  # fmt: skip
    month = _xlsx([head, ["46297", "7", "EA - EXEMPT EASEMENT", "01-000050",
                          "TESTOWNER OWNER", "TESTOWNER UTILITY CO", "", "", "", "", "", "0",
                          "2290", "11"]], date_cells=("A2",))  # fmt: skip
    files = {".gov/": page.encode(), "2025 Complete Transfer Report.xlsx": year,
             "October 2026 Transfer Report.xlsx": month}  # fmt: skip
    a = geauga(_files_client(files))
    assert list(a.partitions()) == [{"file": "2025%20Complete"}, {"file": "October%202026"}]
    out = _served(geauga, files)
    insts = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["recorded_on"])
    assert [(i["recorded_on"], i["doc_type"], i["book"], i["page"], i["instrument_number"],
             str(i["consideration"])) for i in insts] == [
        (date(2025, 1, 3), "DEED", "2195", "3010", "1", "1862700"),
        (date(2026, 10, 2), "OTHER", "2290", "11", "7", "None"),  # a 0 price is no price
    ]  # fmt: skip
    links = sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel")
    assert links == ["39055-01-000050", "39055-11-256900"]
    assert {"owner_contact_name", "location_address"} <= set(geauga.pii_fields)


def test_ottawa_arms_length_sales_link_to_the_ottawa_parcel_layer_ids() -> None:
    """mi.ottawa.arms_length_sales: each row is an instrument on 26139-<FinalPIN>, the id
    mi.ottawa.parcels writes for the same FinalPIN; grantor and grantee are the parties, the
    Register of Deeds reference (liber-page or document number, as published) is the
    instrument number, the price the consideration; LC is a LAND_CONTRACT, and a row printed
    twice is one instrument."""
    parcels = _deeds("mi.ottawa.parcels")
    raw = (FIXTURES / "mi.ottawa.parcels" / "limit-25_sample-1.json").read_bytes()
    layer_ids = {r.row["parcel_uid"] for r in parcels().normalize(
        Fetched(parcels.source_id, "x", AT, 200, raw, "")) if r.table == "parcel"}  # fmt: skip
    pins = [a["FinalPIN"] for a in json.loads(raw)["attributes"][:3]]
    sales = _deeds("mi.ottawa.arms_length_sales")
    blank = {f"otherparcelsinsale_{n}": "" for n in range(5)}
    old = {"OBJECTID": 1, "FinalPIN": pins[0], "saledate": 1083556800000,  # 2004-05-03 EDT
           "saleprice": 141500, "instr": "WD", "liberpage": "4512-246",
           "terms": "03-ARM'S LENGTH", "OriginalTerms": "ARMS LENGTH",
           "grantor": "TESTOWNER SELLER A", "grantee": "TESTOWNER BUYER A & TESTOWNER B",
           "iscondo": "FALSE", "otherparcelsinsaleflag": 0, **blank}  # fmt: skip
    rows = [
        old,
        {**old, "OBJECTID": 2},  # the layer prints some rows twice
        {**old, "OBJECTID": 3, "FinalPIN": pins[1], "saledate": 1735794000000,  # 2025-01-02 EST
         "saleprice": 0, "instr": "LC", "liberpage": "2025-0000304",
         "grantor": "TESTOWNER SELLER C", "grantee": "TESTOWNER BUYER C LLC"},
        {**old, "OBJECTID": 4, "FinalPIN": pins[2], "saledate": 1750996800000,  # 2025-06-27 EDT
         "saleprice": 50000, "instr": "OTH", "liberpage": "UR",
         "grantor": "TESTOWNER SELLER D", "grantee": "TESTOWNER BUYER D"},
    ]  # fmt: skip
    out = _facts(sales, rows)
    insts = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["recorded_on"])
    # a 0 price is no price; the reference is kept as published, placeholder words included
    assert [(i["recorded_on"], i["doc_type"], i["doc_type_raw"], i["instrument_number"],
             i["book"], i["page"], str(i["consideration"])) for i in insts] == [
        (date(2004, 5, 3), "DEED", "WD", "4512-246", None, None, "141500"),
        (date(2025, 1, 2), "LAND_CONTRACT", "LC", "2025-0000304", None, None, "None"),
        (date(2025, 6, 27), "OTHER", "OTH", "UR", None, None, "50000"),
    ]  # fmt: skip
    links = {r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    assert links == {f"26139-{p}" for p in pins}
    assert links <= layer_ids
    names = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    roles = sorted((r["role"], names[r["party_id"]]) for t, r in out if t == "instrument_party")
    assert roles == [("grantee", "TESTOWNER BUYER A & TESTOWNER B"),
                     ("grantee", "TESTOWNER BUYER C LLC"), ("grantee", "TESTOWNER BUYER D"),
                     ("grantor", "TESTOWNER SELLER A"), ("grantor", "TESTOWNER SELLER C"),
                     ("grantor", "TESTOWNER SELLER D")]  # fmt: skip
    assert set(sales.pii_fields) == {"grantor", "grantee"}
