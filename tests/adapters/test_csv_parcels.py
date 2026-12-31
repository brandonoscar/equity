"""Config-driven CSV parcel-owner adapters (a plain CSV file, or one member of a zip read over
HTTP byte ranges): config validation, row filtering and normalization, slicing with the local
cache, health, and every config in config/bulk/ with a csv block against its recorded fixture.
Offline: a fake client serves the files."""

from __future__ import annotations

import io
import json
import zipfile
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.csv_parcels import (
    CsvParcelAdapter,
    CsvParcelError,
    all_csv_parcel_adapters,
    csv_adapter_for,
    csv_config_paths,
    load_csv_config,
    split_cell,
    street_line,
)
from equity.adapters.http import Response
from equity.adapters.state_parcels import StateConfigError

from ..test_fixture_privacy import _walk

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 11, 25, 12, tzinfo=UTC)
URL = "https://files.test/roll.csv"
ZIP_URL = "https://files.test/rolls.zip"

CSV = (
    "﻿Parcel_ID,Seq,Name,Street,City,State,Zip5,Market,Year,Account,Extra\r\n"
    "100,1,ANN LEE,1 MAIN ST,AUSTIN,TX,78701,1000,2026,R1,x\r\n"
    "200,2,SECOND OWNER,2 OAK ST,AUSTIN,TX,78702,2000,2026,R2,x\r\n"
    "200,1,FIRST OWNER LLC,3 ELM ST,AUSTIN,TX,78703,2000,2026,R2,x\r\n"
    ",,,,,,,,,,\r\n"
    "300,1,*** CONFIDENTIAL OWNER ***,,,,,3000,2026,R3,x\r\n"
    "400,1,ACME SUPPLY INC,4 PINE ST,DALLAS,TX,75201,500,2026,BP400,x\r\n"
    '500,1,"SMITH, JOHN",5 ASH ST,WACO,TX,76701,700,2026,R5,"multi\nline"\r\n'
)


def _cfg(tmp_path: Path, csv: dict[str, Any] | None = None, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.csv.parcels", "state": "TX", "layer_url": URL,
        "order_by": "Seq", "county": {"constant": "349"},
        "csv": {"exclude_prefix": {"Account": ["BP"]},
                "null_values": ["*** CONFIDENTIAL OWNER ***"]} if csv is None else csv,
        "fields": {"parcel_id": "Parcel_ID", "owner1": "Name", "mail_line1": "Street",
                   "mail_city": "City", "mail_state": "State", "mail_zip": "Zip5",
                   "total_value": "Market", "tax_year": "Year"},
        "value_basis": "test",
        "terms": {"summary": "s", "checked_on": "2026-11-25", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "zz.csv.parcels.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


class FakeFiles:
    """Serves whole files, byte ranges and suffix ranges (or no ranges at all)."""

    retries = 0
    backoff_s = 0.0

    def __init__(self, files: dict[str, bytes], ranges: bool = True) -> None:
        self.files, self.ranges = files, ranges
        self.calls: list[tuple[str, int, int]] = []

    def now(self) -> datetime:
        return AT

    def _resp(self, url: str, body: bytes, status: int) -> Response:
        return Response(url, status, body, "application/octet-stream", AT)

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.calls.append((url, 0, -1))
        return self._resp(url, self.files[url], 200)

    def get_range(self, url: str, first: int, last: int) -> Response:
        self.calls.append((url, first, last))
        data = self.files[url]
        if not self.ranges:
            return self._resp(url, data, 200)
        return self._resp(url, data[first : last + 1], 206)

    def get_suffix(self, url: str, n: int) -> Response:
        self.calls.append((url, -n, -1))
        data = self.files[url]
        if not self.ranges:
            return self._resp(url, data, 200)
        return self._resp(url, data[-n:], 206)


def _adapter(path: Path, files: dict[str, bytes], tmp_path: Path, ranges: bool = True
             ) -> CsvParcelAdapter:  # fmt: skip
    cls = csv_adapter_for(load_csv_config(path))
    cls.cache_dir = tmp_path / "cache"
    return cls(FakeFiles(files, ranges))  # type: ignore[arg-type]


def _attrs(f: Fetched) -> list[dict[str, str]]:
    attrs: list[dict[str, str]] = json.loads(f.content)["attributes"]
    return attrs


def test_rows_are_filtered_and_keep_mapped_columns_and_record_index(tmp_path: Path) -> None:
    a = _adapter(_cfg(tmp_path), {URL: CSV.encode()}, tmp_path)
    f = a.fetch(FetchRequest())
    rows = _attrs(f)
    # The blank line and the BP (personal property) account are gone; _row counts records.
    assert [(r["Parcel_ID"], r["_row"]) for r in rows] == [
        ("100", "0"), ("200", "1"), ("200", "2"), ("300", "4"), ("500", "6")]  # fmt: skip
    assert set(rows[0]) == {"Parcel_ID", "Seq", "Name", "Street", "City", "State", "Zip5",
                            "Market", "Year", "_row"}  # fmt: skip
    assert f.request == f"{URL}#rows=0-5" and f.retrieved_at == AT
    assert json.loads(f.content)["member"] is None


def test_normalize_lowest_sequence_wins_and_null_values_name_nobody(tmp_path: Path) -> None:
    a = _adapter(_cfg(tmp_path), {URL: CSV.encode()}, tmp_path)
    out = list(a.normalize(a.fetch(FetchRequest())))
    by: dict[str, list[dict[str, Any]]] = {}
    for r in out:
        by.setdefault(r.table, []).append(dict(r.row))
    assert [p["parcel_uid"] for p in by["parcel"]] == ["48349-100", "48349-200", "48349-300",
                                                        "48349-500"]  # fmt: skip
    names = sorted(p["raw_name"] for p in by["party"])
    assert names == ["ANN LEE", "FIRST OWNER LLC", "SMITH, JOHN"]  # 300 is confidential
    assert {a["tax_year"] for a in by["parcel_assessment"]} == {2026}
    assert {a["appraised_total"] for a in by["parcel_assessment"]} >= {"3000.00"}


def test_a_withheld_owner_withholds_the_mailing_address(tmp_path: Path) -> None:
    """TX Tax Code 25.025: a 'CONFIDENTIAL' owner's mailing address is not written either."""
    rows = CSV.replace(
        "300,1,*** CONFIDENTIAL OWNER ***,,,,,",
        "300,1,*** CONFIDENTIAL OWNER ***,9 HIDDEN WAY,AUSTIN,TX,78799,",
    )
    a = _adapter(_cfg(tmp_path), {URL: rows.encode()}, tmp_path)
    out = [dict(r.row) for r in a.normalize(a.fetch(FetchRequest()))]
    assert not any("HIDDEN" in str(v) or v == "78799" for r in out for v in r.values())
    assert any("1 MAIN" in str(v) for r in out for v in r.values())  # others keep theirs


def test_zip_member_is_read_over_byte_ranges(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("rolls_1997-2025/2024.csv", "Parcel_ID\r\n" + "9\r\n" * 50_000)
        zf.writestr("rolls_1997-2025/2025.csv", CSV)
    data = buf.getvalue()
    path = _cfg(tmp_path, layer_url=ZIP_URL,
                csv={"member": "2025.csv", "exclude_prefix": {"Account": ["BP"]}})  # fmt: skip
    a = _adapter(path, {ZIP_URL: data}, tmp_path)
    f = a.fetch(FetchRequest())
    assert [r["Parcel_ID"] for r in _attrs(f)] == ["100", "200", "200", "300", "500"]
    assert f.request == f"{ZIP_URL}#member=2025.csv&rows=0-5"
    calls = a.client.calls  # type: ignore[attr-defined]
    assert all(last >= 0 or first < 0 for _, first, last in calls)  # ranges only
    assert sum(last - first + 1 for _, first, last in calls if first >= 0) < len(data)
    # A host without byte ranges: the archive is downloaded whole.
    b = _adapter(path, {ZIP_URL: data}, tmp_path, ranges=False)
    assert _attrs(b.fetch(FetchRequest())) == _attrs(f)
    missing = _cfg(tmp_path, layer_url=ZIP_URL, csv={"member": "2026.csv"})
    with pytest.raises(CsvParcelError, match=r"0 members named 2026\.csv"):
        _adapter(missing, {ZIP_URL: data}, tmp_path).fetch(FetchRequest())


def _zip(members: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_nested_zip_members_are_read_for_the_file_and_the_join(tmp_path: Path) -> None:
    """'outer.zip!inner.txt': a file in a zip that is a member of the downloaded zip, for the
    main file and for a csv.join member (each in its own inner zip, as Orange CAD posts them)."""
    two = zipfile.ZipFile(io.BytesIO(_two_members()))
    data = _zip({"Owner.zip": _zip({"nal.tab": two.read("externalnal.tab")}),
                 "Sales.zip": _zip({"sale.tab": two.read("externalsale.tab")}),
                 "nal.tab": "not this one"})  # fmt: skip
    raw = yaml.safe_load(_join_cfg(tmp_path).read_text())
    raw["csv"]["member"], raw["csv"]["join"]["member"] = "Owner.zip!nal.tab", "Sales.zip!sale.tab"
    path = tmp_path / "zz.csv.parcels.yaml"
    path.write_text(yaml.safe_dump(raw))
    a = _adapter(path, {ZIP_URL: data}, tmp_path)
    flat = _adapter(_join_cfg(tmp_path), {ZIP_URL: _two_members()}, tmp_path)
    assert a.health().ok
    assert _attrs(a.fetch(FetchRequest())) == _attrs(flat.fetch(FetchRequest()))
    assert _attrs(a.fetch(FetchRequest({"limit": "2"})))[1]["instr_num"] == "2021-55"
    # A missing inner member, or an outer member that is not a zip, is a clear error.
    for member, message in (
        ("Owner.zip!owners.tab", r"Owner\.zip: 0 members named owners\.tab"),
        ("nal.tab!x.tab", r"nal\.tab is not a zip"),
        ("Land.zip!nal.tab", r"0 members named Land\.zip"),
    ):
        raw["csv"]["member"] = member
        path.write_text(yaml.safe_dump(raw))
        bad = _adapter(path, {ZIP_URL: data}, tmp_path)
        with pytest.raises(CsvParcelError, match=message):
            bad.fetch(FetchRequest())
        assert not bad.health().ok
    for member in ("a.zip!b.zip!c.txt", "a.zip!", "a.zip!d/c.txt"):
        raw["csv"]["member"] = member
        path.write_text(yaml.safe_dump(raw))
        with pytest.raises(StateConfigError, match="without folders"):
            load_csv_config(path)


def test_slices_share_one_cached_read_and_detect_a_changed_file(tmp_path: Path) -> None:
    path = _cfg(tmp_path, csv={"slice_rows": 2}, order_by="_row")
    a = _adapter(path, {URL: CSV.encode()}, tmp_path)
    plan = list(a.partitions())
    size = str(len(CSV.encode()))
    # No exclusions here: 6 kept rows (the BP account too), 2 per slice.
    assert plan == [{"slice": str(i), "slices": "3", "bytes": size} for i in range(3)]
    cached = a.cache_dir / "zz.csv.parcels.csv"
    assert cached.exists()
    got = [_attrs(a.fetch(FetchRequest(p))) for p in plan]
    assert [len(g) for g in got] == [2, 2, 2]
    assert [r["_row"] for g in got for r in g] == ["0", "1", "2", "4", "5", "6"]
    assert not cached.exists()  # deleted after the last slice
    assert len(a.client.calls) == 1  # type: ignore[attr-defined]
    with pytest.raises(CsvParcelError, match="plan again"):
        a.fetch(FetchRequest({**plan[0], "bytes": "12"}))
    whole = _adapter(_cfg(tmp_path), {URL: CSV.encode()}, tmp_path)
    assert list(whole.partitions()) == [{"slice": "0", "slices": "1"}]


def test_a_dated_tab_file_is_found_by_link_and_split_records_are_put_back(tmp_path: Path) -> None:
    page = b'<a href="/about">x</a> <a href="/d/Roll-20261222.csv">Roll</a>'
    text = (CSV.split("\r\n")[0].replace(",", "\t") + "\r\n"
            + "100\t1\tANN LEE\t1 MAIN ST\tAUS\r\n"  # cut inside the city
            + "TIN\tTX\t78701\t1000\t2026\tR1\tx\r\n"
            + "200\t1\tACME LLC\t2 OAK ST\tWACO\tTX\t78702\t2000\t2026\tR2\tx\r\n")  # fmt: skip
    path = _cfg(tmp_path, order_by="_row", csv={
        "delimiter": "\t", "join_split": True, "slice_rows": 1,
        "link_from": {"page": "https://files.test/data", "pattern": r"Roll-[0-9]{8}\.csv"},
    })  # fmt: skip
    files = {"https://files.test/data": page,
             "https://files.test/d/Roll-20261222.csv": text.encode()}  # fmt: skip
    a = _adapter(path, files, tmp_path)
    got = [r for p in list(a.partitions()) for r in _attrs(a.fetch(FetchRequest(p)))]
    assert [(r["Parcel_ID"], r["City"], r["Year"]) for r in got] == [
        ("100", "AUS TIN", "2026"), ("200", "WACO", "2026")]  # fmt: skip
    none = _adapter(path, {"https://files.test/data": b"<p>moved</p>"}, tmp_path)
    with pytest.raises(CsvParcelError, match="no link matches"):
        none.fetch(FetchRequest())


def test_fixture_limit_reads_the_start_of_the_file(tmp_path: Path) -> None:
    big = CSV + "".join(f"{i},1,NAME {i},1 ST,X,TX,78701,1,2026,R,x\r\n" for i in range(9000))
    a = _adapter(_cfg(tmp_path), {URL: big.encode()}, tmp_path)
    rows = _attrs(a.fetch(FetchRequest({"limit": "3"})))
    assert [r["Parcel_ID"] for r in rows] == ["100", "200", "200"]
    _, first, last = a.client.calls[0]  # type: ignore[attr-defined]
    assert (first, last) == (0, 262_143)


def test_fixture_bytes_sets_how_much_a_fixture_reads(tmp_path: Path) -> None:
    big = CSV + "".join(f"{i},1,NAME {i},1 ST,X,TX,78701,1,2026,R,x\r\n" for i in range(9000))
    a = _adapter(_cfg(tmp_path, csv={"fixture_bytes": 100_000}), {URL: big.encode()}, tmp_path)
    a.fetch(FetchRequest({"limit": "3"}))
    _, first, last = a.client.calls[0]  # type: ignore[attr-defined]
    assert (first, last) == (0, 99_999)


def test_missing_columns_and_health(tmp_path: Path) -> None:
    a = _adapter(_cfg(tmp_path), {URL: CSV.encode()}, tmp_path)
    h = a.health()
    assert h.ok and "Name" in h.shape
    broken = CSV.replace("Market", "MarketValue", 1).encode()
    b = _adapter(_cfg(tmp_path), {URL: broken}, tmp_path)
    assert not b.health().ok and "Market" in b.health().detail
    with pytest.raises(CsvParcelError, match=r"columns missing from the file: \['Market'\]"):
        b.fetch(FetchRequest())
    no_account = CSV.replace(",Account,", ",Acct,", 1).encode()
    assert not _adapter(_cfg(tmp_path), {URL: no_account}, tmp_path).health().ok


def test_tab_delimiter_and_mdyyyy_deed_dates(tmp_path: Path) -> None:
    tsv = (
        "Parcel_ID\tSeq\tName\tMarket\tYear\tAccount\tInstr\tRecd\r\n"
        "100\t1\tANN, LEE\t1000\t2026\tR1\tWD 12345\t9/29/2022\r\n"
        "200\t1\tBOB RAY\t2000\t2026\tR2\tQCD 99\t09/02/2021 12:00:00 AM\r\n"
        "300\t1\tCAL DOE\t3000\t2026\tR3\tWD 1\t1/1/1900\r\n"  # placeholder
        "400\t1\tDEE FOX\t4000\t2026\tR4\tWD 2\t9/29/2201\r\n"  # later than the fetch
        "500\t1\tEVE GUY\t5000\t2026\tR5\t\t9/29/2022\r\n"  # no number
    )
    fields = {
        "parcel_id": "Parcel_ID",
        "owner1": "Name",
        "total_value": "Market",
        "tax_year": "Year",
        "deed_number": "Instr",
        "deed_date": {"mdyyyy": "Recd"},
    }
    path = _cfg(tmp_path, csv={"delimiter": "\t"}, fields=fields,
                deed_date_min="1900-01-02")  # fmt: skip
    a = _adapter(path, {URL: tsv.encode()}, tmp_path)
    assert a.csv_config.delimiter == "\t" and a.health().ok
    out = list(a.normalize(a.fetch(FetchRequest())))
    assert sorted(r.row["raw_name"] for r in out if r.table == "party")[0] == "ANN, LEE"
    inst = sorted((r.row["instrument_number"], r.row["recorded_on"])
                  for r in out if r.table == "instrument")  # fmt: skip
    assert inst == [("QCD 99", date(2021, 9, 2)), ("WD 12345", date(2022, 9, 29))]
    # The default delimiter is a comma: the tab file is then one column, and columns are missing.
    comma = _adapter(_cfg(tmp_path, csv={}, fields=fields), {URL: tsv.encode()}, tmp_path)
    assert comma.csv_config.delimiter == "," and not comma.health().ok


def _two_members() -> bytes:
    """A main member keyed by account and a second member keyed by the stripped id, both
    tab-delimited, with stray quotes that only quoting: none reads as plain text."""
    nal = (
        "ACCOUNT\tNAME\tMKT\r\n"
        "R000000100\tANN LEE\t1000\r\n"
        "R000000200\tBOB RAY\t2000\r\n"
        "R000000200\tBOB RAY\t2000\r\n"  # a second building row
        "M000000100\tMOBILE HOME\t50\r\n"  # excluded: same stripped id as R000000100
        'R000000300\t"CAL" DOE\t3000\r\n'
        "R000000400\tDEE FOX\t4000\r\n"  # no sale row
    )
    sale = (
        "parcel_id\tinstr_cd\tor_book\tsale_date\tinstr_num\r\n"
        '100\tWARRANTY D\t"REVOCABLE\t2022-09-29 00:00:00.000\t2022-123\r\n'
        "200\tAFFIDAVIT \t\t2021-09-02 00:00:00.000\t2021-55\r\n"
        "300\tWARRANTY D\t\t1900-01-01 00:00:00.000\t9\r\n"
        "300\tQUIT CLAIM\t\t2020-01-02 00:00:00.000\t10\r\n"  # a repeated key: first wins
        "999\tWARRANTY D\t\t2020-01-02 00:00:00.000\t11\r\n"  # no account
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("externalnal.tab", nal)
        zf.writestr("externalsale.tab", sale)
    return buf.getvalue()


def _join_cfg(tmp_path: Path, **join: Any) -> Path:
    spec = {"member": "externalnal.tab", "delimiter": "\t", "quoting": "none",
            "exclude_prefix": {"ACCOUNT": ["M"]},
            "join": {"member": "externalsale.tab", "key": "parcel_id",
                     "columns": ["instr_cd", "sale_date", "instr_num"], **join}}  # fmt: skip
    fields = {"parcel_id": {"match": "ACCOUNT", "pattern": "R0*([1-9][0-9]*)"}, "owner1": "NAME",
              "total_value": "MKT", "tax_year": {"const": 2026}, "deed_number": "instr_num",
              "deed_date": "sale_date", "deed_type": "instr_cd"}  # fmt: skip
    return _cfg(tmp_path, csv=spec, layer_url=ZIP_URL, order_by="_row", fields=fields,
                deed_types={"WARRANTY D": ["DEED", "Warranty deed"],
                            "QUIT CLAIM": ["DEED", "Quitclaim deed"]},
                deed_date_min="1900-01-02")  # fmt: skip


def test_join_adds_another_members_columns_by_parcel_id(tmp_path: Path) -> None:
    a = _adapter(_join_cfg(tmp_path), {ZIP_URL: _two_members()}, tmp_path)
    assert a.csv_config.quote_none and a.health().ok
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["ACCOUNT"], r["instr_cd"], r["instr_num"]) for r in rows] == [
        ("R000000100", "WARRANTY D", "2022-123"),
        ("R000000200", "AFFIDAVIT ", "2021-55"),
        ("R000000200", "AFFIDAVIT ", "2021-55"),
        ("R000000300", "WARRANTY D", "9"),
        ("R000000400", "", ""),
    ]
    assert rows[3]["NAME"] == '"CAL" DOE'  # quotes are plain text
    out = list(a.normalize(a.fetch(FetchRequest())))
    assert sorted(r.row["parcel_uid"] for r in out if r.table == "parcel") == [
        "48349-100", "48349-200", "48349-300", "48349-400"]  # fmt: skip
    inst = [(r.row["instrument_number"], r.row["recorded_on"], r.row["doc_type_raw"])
            for r in out if r.table == "instrument"]  # fmt: skip
    # the affidavit is not a listed type, 1900-01-01 is the placeholder, 400 has no sale
    assert inst == [("2022-123", date(2022, 9, 29), "Warranty deed (type WARRANTY D)")]
    limited = _attrs(a.fetch(FetchRequest({"limit": "2"})))
    assert [r["instr_num"] for r in limited] == ["2022-123", "2021-55"]
    # The join member's columns are checked by health and on fetch.
    bad = _adapter(_join_cfg(tmp_path, key="PARCEL"), {ZIP_URL: _two_members()}, tmp_path)
    assert not bad.health().ok and "externalsale.tab" in bad.health().detail
    with pytest.raises(CsvParcelError, match=r"missing from externalsale\.tab: \['PARCEL'\]"):
        bad.fetch(FetchRequest())


def test_join_keep_last_takes_the_last_row_of_a_key(tmp_path: Path) -> None:
    """keep: last, for a sale history sorted oldest first per parcel: the newest row wins."""
    a = _adapter(_join_cfg(tmp_path, keep="last"), {ZIP_URL: _two_members()}, tmp_path)
    assert len(a.csv_config.joins) == 1 and a.csv_config.joins[0].keep_last
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["ACCOUNT"], r["instr_cd"], r["instr_num"]) for r in rows][3] == (
        "R000000300", "QUIT CLAIM", "10")  # fmt: skip
    inst = [(r.row["instrument_number"], r.row["recorded_on"])
            for r in a.normalize(a.fetch(FetchRequest())) if r.table == "instrument"]  # fmt: skip
    assert inst == [("2022-123", date(2022, 9, 29)), ("10", date(2020, 1, 2))]
    with pytest.raises(StateConfigError, match="keep is first or last"):
        load_csv_config(_join_cfg(tmp_path, keep="newest"))


def test_join_list_merges_several_members_and_refuses_a_column_joined_twice(
    tmp_path: Path,
) -> None:
    """csv.join as a list: each member joins on its own key and its columns merge into the
    row (blank where that member lacks the parcel); a single mapping reads as a list of one."""
    value = "pid\tland\r\nR100\t11\r\nR300\t33\r\nR300\t99\r\n"  # first row wins
    with zipfile.ZipFile(io.BytesIO(_two_members())) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, b in {**members, "value.tab": value.encode()}.items():
            zf.writestr(n, b)
    path = _join_cfg(tmp_path)
    data = yaml.safe_load(path.read_text())
    sale = data["csv"]["join"]
    data["fields"]["land_value"] = "land"
    data["csv"]["join"] = [sale, {"member": "value.tab", "key": "pid", "columns": ["land"],
                                  "key_pattern": "R([0-9]+)"}]  # fmt: skip
    path.write_text(yaml.safe_dump(data))
    a = _adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path)
    assert len(a.csv_config.joins) == 2 and a.health().ok
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["ACCOUNT"], r["instr_num"], r["land"]) for r in rows] == [
        ("R000000100", "2022-123", "11"), ("R000000200", "2021-55", ""),
        ("R000000200", "2021-55", ""), ("R000000300", "9", "33"), ("R000000400", "", ""),
    ]  # fmt: skip
    single = load_csv_config(_join_cfg(tmp_path)).joins  # rewrites path
    one = yaml.safe_load(path.read_text())
    one["csv"]["join"] = [sale]  # a list of one is the single mapping
    path.write_text(yaml.safe_dump(one))
    assert load_csv_config(path).joins == single and len(single) == 1
    data["csv"]["join"] = [sale, {"member": "value.tab", "key": "pid",
                                  "columns": ["land", "sale_date"]}]  # fmt: skip
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(StateConfigError, match=r"joined twice: \['sale_date'\]"):
        load_csv_config(path)


def _history_zip() -> bytes:
    """A sale history in no date order, dated M/D/YYYY (Prodigy CAD web exports)."""
    nal = (
        "ACCOUNT\tNAME\tMKT\r\n"
        "R000000100\tANN LEE\t1000\r\n"
        "R000000200\tBOB RAY\t2000\r\n"
        "R000000300\tCAL DOE\t3000\r\n"
        "R000000400\tDEE FOX\t4000\r\n"
        "R000000500\tEVE ORR\t5000\r\n"
    )
    sale = (
        "parcel_id\tinstr_cd\tsale_date\tinstr_num\r\n"
        "100\tWARRANTY D\t3/1/2020 12:00:00 AM\t2020-1\r\n"
        "100\tWARRANTY D\t9/29/2022 12:00:00 AM\t2022-2\r\n"  # the newest, mid-history
        "100\tQUIT CLAIM\t1/5/2021 12:00:00 AM\t2021-3\r\n"
        "200\tWARRANTY D\t5/5/2021\t2021-4\r\n"
        "200\tQUIT CLAIM\t5/5/2021\t2021-5\r\n"  # a tie: the later row wins
        "300\tWARRANTY D\tUNKNOWN\t2023-6\r\n"  # no date: never wins
        "300\tWARRANTY D\t1/2/1990\t1990-7\r\n"
        "300\tWARRANTY D\t1/5/5201\t5201-8\r\n"  # after the day read: never wins
        "300\tWARRANTY D\t2/30/2024\t2024-9\r\n"  # not a date
        "400\tWARRANTY D\t\t2019-10\r\n"  # no dated row: its first row stays
        "400\tQUIT CLAIM\t2019-01-01\t2019-11\r\n"  # ISO is not the M/D/YYYY form
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("externalnal.tab", nal)
        zf.writestr("externalsale.tab", sale)
    return buf.getvalue()


def _latest_cfg(tmp_path: Path, keep: Any = None, deed_date: Any = None) -> Path:
    path = _join_cfg(tmp_path, keep={"latest": "sale_date"} if keep is None else keep)
    data = yaml.safe_load(path.read_text())
    data["fields"]["deed_date"] = {"mdyyyy": "sale_date"} if deed_date is None else deed_date
    if deed_date == "-":  # no deed_date; sale_date still read (for the roll year)
        del data["fields"]["deed_date"]
        data["fields"]["tax_year"] = {"year_of": "sale_date"}
    path.write_text(yaml.safe_dump(data))
    return path


def test_join_keep_latest_takes_the_row_with_the_greatest_date(tmp_path: Path) -> None:
    """keep: {latest: column}, for a history in no date order: the greatest date wins, read
    with fields.deed_date's form; a tie goes to the later row; no date never wins."""
    a = _adapter(_latest_cfg(tmp_path), {ZIP_URL: _history_zip()}, tmp_path)
    (join,) = a.csv_config.joins
    assert join.latest == {"mdyyyy": "sale_date"} and not join.keep_last
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["ACCOUNT"], r["instr_num"]) for r in rows] == [
        ("R000000100", "2022-2"), ("R000000200", "2021-5"), ("R000000300", "1990-7"),
        ("R000000400", "2019-10"), ("R000000500", ""),
    ]  # fmt: skip
    inst = [(r.row["instrument_number"], r.row["recorded_on"])
            for r in a.normalize(a.fetch(FetchRequest())) if r.table == "instrument"]  # fmt: skip
    assert inst == [("2022-2", date(2022, 9, 29)), ("2021-5", date(2021, 5, 5)),
                    ("1990-7", date(1990, 1, 2))]  # fmt: skip
    # A plain deed_date field reads ISO dates: then only 400's ISO row has a date.
    iso = _adapter(_latest_cfg(tmp_path, deed_date="sale_date"), {ZIP_URL: _history_zip()},
                   tmp_path)  # fmt: skip
    assert iso.csv_config.joins[0].latest == "sale_date"
    assert [r["instr_num"] for r in _attrs(iso.fetch(FetchRequest()))][3] == "2019-11"


def test_join_key_pattern_reads_the_members_key_like_match(tmp_path: Path) -> None:
    """key_pattern: a member keyed by the whole account ('R000000100') joins the stripped
    parcel id; a key the pattern does not match joins nothing."""
    with zipfile.ZipFile(io.BytesIO(_history_zip())) as zf:
        nal, sale = zf.read("externalnal.tab"), zf.read("externalsale.tab").decode()
    sale = sale.replace("\n100\t", "\nR000000100\t").replace("\n200\t", "\nX200\t")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("externalnal.tab", nal)
        zf.writestr("externalsale.tab", sale)
    path = _latest_cfg(tmp_path)
    data = yaml.safe_load(path.read_text())
    data["csv"]["join"]["key_pattern"] = "R0*([1-9][0-9]*)"
    path.write_text(yaml.safe_dump(data))
    a = _adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path)
    assert [r["instr_num"] for r in _attrs(a.fetch(FetchRequest()))][:3] == ["2022-2", "", ""]
    for bad in ("R0*[1-9][0-9]*", "R(0*)([0-9]+)", "("):
        data["csv"]["join"]["key_pattern"] = bad
        path.write_text(yaml.safe_dump(data))
        with pytest.raises(StateConfigError, match="key_pattern"):
            load_csv_config(path)


def test_join_where_reads_only_the_rows_holding_a_listed_value(tmp_path: Path) -> None:
    """where: a member of one row per parcel and exemption joins the parcel's listed code
    wherever its row falls (first-row-wins alone would take whatever exemption comes first);
    a parcel with no listed row gets blanks, so the lookup stays unknown."""
    exemptions = (
        "ACCOUNT\tEXEMPT CD\tJURISDICTION\r\n"
        "R000000100\tHSLOC\tCITY\r\n"
        "R000000100\ths \tISD\r\n"  # the listed code, not first, stripped and case-folded
        "R000000200\tOA\tISD\r\n"  # no listed code: unknown
        "R000000300\tHS\tISD\r\n"
    )
    with zipfile.ZipFile(io.BytesIO(_two_members())) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, b in {**members, "externalexemptions.tab": exemptions.encode()}.items():
            zf.writestr(n, b)
    path = _join_cfg(tmp_path)
    data = yaml.safe_load(path.read_text())
    data["fields"]["homestead"] = {"lookup": ["EXEMPT CD"], "codes": {"HS": "Y"}}
    ex = {"member": "externalexemptions.tab", "key": "ACCOUNT", "columns": ["EXEMPT CD"],
          "key_pattern": "R0*([1-9][0-9]*)", "where": {"EXEMPT CD": ["HS"]}}  # fmt: skip
    data["csv"]["join"] = [data["csv"]["join"], ex]
    path.write_text(yaml.safe_dump(data))
    a = _adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path)
    assert a.csv_config.joins[1].where == ("EXEMPT CD", frozenset({"HS"})) and a.health().ok
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["ACCOUNT"], r["EXEMPT CD"]) for r in rows] == [
        ("R000000100", "hs "), ("R000000200", ""), ("R000000200", ""), ("R000000300", "HS"),
        ("R000000400", ""),
    ]  # fmt: skip
    flags = {r.row["parcel_uid"]: r.row["homestead"]
             for r in a.normalize(a.fetch(FetchRequest()))
             if r.table == "parcel_assessment"}  # fmt: skip
    assert flags == {"48349-100": True, "48349-200": None, "48349-300": True, "48349-400": None}
    # The where column need not be joined, but the member must have it.
    ex["where"] = {"JURISDICTION": ["ISD"]}
    path.write_text(yaml.safe_dump(data))
    rows = _attrs(_adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path).fetch(FetchRequest()))
    assert [r["EXEMPT CD"] for r in rows] == ["hs ", "OA", "OA", "HS", ""]
    ex["where"] = {"STATUTE": ["X"]}
    path.write_text(yaml.safe_dump(data))
    bad = _adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path)
    assert not bad.health().ok and "STATUTE" in bad.health().detail
    for wrong in ({"EXEMPT CD": []}, {"EXEMPT CD": "HS"}, {"EXEMPT CD": [" "]},
                  {"EXEMPT CD": ["HS"], "JURISDICTION": ["ISD"]}, ["HS"]):  # fmt: skip
        ex["where"] = wrong
        path.write_text(yaml.safe_dump(data))
        with pytest.raises(StateConfigError, match="where is"):
            load_csv_config(path)


@pytest.mark.parametrize(
    ("keep", "deed_date", "message"),
    [
        ({"latest": "or_book"}, None, "keep.latest is one of csv.join.columns"),
        ({"latest": "sale_date", "ties": "last"}, None, "keep.latest is one of"),
        ({"newest": "sale_date"}, None, "keep.latest is one of"),
        (None, "-", "map deed_date"),
        (None, {"date_of": "sale_date"}, "map deed_date"),
    ],
)
def test_join_keep_latest_validation(tmp_path: Path, keep: Any, deed_date: Any, message: str
                                     ) -> None:  # fmt: skip
    with pytest.raises(StateConfigError, match=message):
        load_csv_config(_latest_cfg(tmp_path, keep, deed_date))


def test_default_quoting_reads_a_stray_quote_as_the_start_of_a_field(tmp_path: Path) -> None:
    path = _join_cfg(tmp_path)
    spec = yaml.safe_load(path.read_text())
    del spec["csv"]["quoting"]
    path.write_text(yaml.safe_dump(spec))
    a = _adapter(path, {ZIP_URL: _two_members()}, tmp_path)
    rows = _attrs(a.fetch(FetchRequest()))
    assert rows[0]["instr_cd"] == "WARRANTY D" and rows[0]["instr_num"] == ""  # swallowed


def _fixed(*recs: tuple[str, str, str, str, str]) -> bytes:
    """Fixed-width lines: id 1-6, type 7-8, filler 9-10, name 11-20, value 21-26, date 27-34."""
    return "".join(f"{a:<6}{t:<2}XX{n:<10}{v:>6}{d:<8}\r\n" for a, t, n, v, d in recs).encode()


FIXED = {"prop_id": [1, 6], "type": [7, 2], "name": [11, 10], "market": [21, 6],
         "deed_dt": [27, 8]}  # fmt: skip
FIXED_FIELDS = {"parcel_id": "prop_id", "owner1": "name", "total_value": "market",
                "tax_year": {"const": 2026}, "deed_number": "prop_id",
                "deed_date": {"mmddyyyy": "deed_dt"}}  # fmt: skip


def test_fixed_width_lines_are_cut_into_the_mapped_columns(tmp_path: Path) -> None:
    data = _fixed(("1", "R", "ANN LEE", "1000", "09292022")) + b"   \r\n" + _fixed(
        ("2", "P", "ACME INC", "50", ""), ("3", "R", "CAL DOE", "3000", "01011900"),
        ("4", "MN", "DEE FOX", "7", ""))  # fmt: skip
    path = _cfg(tmp_path, csv={"fixed_width": FIXED, "exclude_prefix": {"type": ["P", "M"]}},
                fields=FIXED_FIELDS, order_by="_row", deed_date_min="1900-01-02")  # fmt: skip
    a = _adapter(path, {URL: data}, tmp_path)
    assert a.csv_config.fixed_width is not None and a.health().ok
    rows = _attrs(a.fetch(FetchRequest()))
    assert rows == [
        {"prop_id": "1", "name": "ANN LEE", "market": "1000", "deed_dt": "09292022", "_row": "0"},
        {"prop_id": "3", "name": "CAL DOE", "market": "3000", "deed_dt": "01011900", "_row": "3"},
    ]  # the blank line, personal property and mineral rows are dropped; type is not kept
    out = list(a.normalize(a.fetch(FetchRequest())))
    assert sorted(r.row["parcel_uid"] for r in out if r.table == "parcel") == [
        "48349-1", "48349-3"]  # fmt: skip
    assert [(r.row["instrument_number"], r.row["recorded_on"])
            for r in out if r.table == "instrument"] == [("1", date(2022, 9, 29))]  # fmt: skip
    # A line that ends before the last column is not this layout.
    short = _adapter(path, {URL: b"1     R XX\r\n"}, tmp_path)
    assert not short.health().ok and "before column 27" in short.health().detail


def test_fixed_width_join_member(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("PROP.TXT", _fixed(("1", "R", "ANN LEE", "1000", ""),
                                       ("2", "R", "BOB RAY", "2000", "")))  # fmt: skip
        zf.writestr("DEED.TXT", "     1 09292022\r\n     1 01022020\r\n     9 01022020\r\n")
    fields = {**FIXED_FIELDS, "deed_date": {"mmddyyyy": "recorded"}}
    csv = {"member": "PROP.TXT", "fixed_width": FIXED,
           "join": {"member": "DEED.TXT", "key": "pid", "columns": ["recorded"],
                    "fixed_width": {"pid": [1, 6], "recorded": [8, 8]}}}  # fmt: skip
    a = _adapter(_cfg(tmp_path, csv=csv, fields=fields, layer_url=ZIP_URL, order_by="_row"),
                 {ZIP_URL: buf.getvalue()}, tmp_path)  # fmt: skip
    assert a.health().ok
    rows = _attrs(a.fetch(FetchRequest()))
    assert [(r["prop_id"], r["recorded"]) for r in rows] == [("1", "09292022"), ("2", "")]


@pytest.mark.parametrize(
    ("csv", "message"),
    [
        ({"fixed_width": {"prop_id": [1, 6]}}, r"no position for \['deed_dt', 'market', 'name'\]"),
        ({"fixed_width": {**FIXED, "name": [5, 10]}}, "prop_id and name overlap"),
        ({"fixed_width": {**FIXED, "name": [0, 10]}}, r"\[start, length\]"),
        ({"fixed_width": {**FIXED, "name": [11]}}, r"\[start, length\]"),
        ({"fixed_width": {**FIXED, "name": [11, True]}}, r"\[start, length\]"),
        ({"fixed_width": {}}, r"\[start, length\]"),
        ({"fixed_width": FIXED, "delimiter": "\t"}, "no delimiter or quoting"),
        ({"fixed_width": FIXED, "quoting": "none"}, "no delimiter or quoting"),
        ({"fixed_width": FIXED, "exclude_prefix": {"kind": ["P"]}}, r"no position for \['kind'\]"),
        ({"member": "a.txt", "fixed_width": FIXED,
          "join": {"member": "b.txt", "key": "pid", "columns": ["market"],
                   "fixed_width": {"pid": [1, 6]}}}, r"join\.fixed_width has no position"),
    ],
)  # fmt: skip
def test_fixed_width_config_validation(tmp_path: Path, csv: dict[str, Any], message: str
                                       ) -> None:  # fmt: skip
    with pytest.raises(StateConfigError, match=message):
        load_csv_config(_cfg(tmp_path, csv=csv, fields=FIXED_FIELDS, order_by="_row"))


@pytest.mark.parametrize(
    ("csv", "over", "message"),
    [
        ({"quoting": "all"}, {}, "minimal or none"),
        ({"join": {"member": "b.tab", "key": "k", "columns": ["Name"]}}, {}, "set member"),
        ({"member": "a.tab", "join": {"member": "b.tab", "key": "k"}}, {}, "exactly member"),
        ({"member": "a.tab", "join": ["b.tab"]}, {}, "exactly member"),
        (
            {"member": "a.tab", "join": {"member": "a.tab", "key": "k", "columns": ["Name"]}},
            {},
            "another file name",
        ),
        (
            {"member": "a.tab", "join": {"member": "d/b.tab", "key": "k", "columns": ["Name"]}},
            {},
            "another file name",
        ),
        (
            {"member": "a.tab", "join": {"member": "b.tab", "key": " ", "columns": ["Name"]}},
            {},
            "key is a column name",
        ),
        (
            {"member": "a.tab", "join": {"member": "b.tab", "key": "k", "columns": []}},
            {},
            "lists column names",
        ),
        (
            {"member": "a.tab", "join": {"member": "b.tab", "key": "k", "columns": ["Other"]}},
            {},
            r"not mapped in fields: \['Other'\]",
        ),
        ({"delimiter": ""}, {}, "exactly one character"),
        ({"delimiter": ",;"}, {}, "exactly one character"),
        ({"delimiter": 9}, {}, "exactly one character"),
        ({"members": "x"}, {}, "unknown csv keys"),
        ({"member": "dir/2025.csv"}, {}, "without folders"),
        ({"exclude_prefix": {"Account": "BP"}}, {}, "exclude_prefix"),
        ({"slice_rows": 0}, {}, "slice_rows must be positive"),
        ({"fixture_bytes": 1000}, {}, "fixture_bytes must be a number"),
        ({"fixture_bytes": "4MB"}, {}, "fixture_bytes must be a number"),
        ({}, {"county": {"field": "FIPS", "format": "fips5"}}, "constant county"),
        ({}, {"layer_url": "http://files.test/x.csv"}, "https://"),
    ],
)
def test_config_validation(tmp_path: Path, csv: dict[str, Any], over: dict[str, Any],
                           message: str) -> None:  # fmt: skip
    with pytest.raises(StateConfigError, match=message):
        load_csv_config(_cfg(tmp_path, csv=csv, **over))


def test_only_bulk_configs_with_a_csv_block_become_csv_adapters() -> None:
    names = {p.name for p in csv_config_paths()}
    assert {"mo.st_louis_city.parcels.yaml", "tx.navarro.parcels.yaml"} <= names
    assert "tx.stratmap.yaml" not in names and "il.cook.parcels.yaml" not in names
    ids = {c.source_id for c in all_csv_parcel_adapters()}
    assert {"mo.st_louis_city.parcels", "tx.navarro.parcels"} <= ids
    assert all(c.access_method == "bulk" for c in all_csv_parcel_adapters())


@pytest.mark.parametrize("cls", all_csv_parcel_adapters(), ids=lambda c: c.source_id)
def test_csv_config_against_fixture(cls: type[CsvParcelAdapter]) -> None:
    files = sorted((FIX / cls.source_id).glob("*.json"))
    assert files, f"{cls.source_id}: no fixture"
    county = cls.config.state_fips + str(cls.config.county["constant"])
    for path in files:
        data = json.loads(path.read_text())
        assert _walk(data, cls.pii_fields) == [], path.name
        f = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        rows = list(cls().normalize(f))
        tables = Counter(r.table for r in rows)
        assert tables["parcel"] and tables["party"]
        # A config without a value column (tx.orange.parcels: owners and deeds) writes none.
        valued = {"total_value", "land_value", "bldg_value", "assessed_value"} & set(
            cls.config.fields)  # fmt: skip
        assert bool(tables["parcel_assessment"]) == bool(valued)
        for r in rows:
            if r.table == "parcel":
                assert r.row["parcel_uid"].startswith(county + "-")
            if r.table == "party":
                assert r.row["raw_name"].startswith("TESTOWNER")


def test_navarro_keys_match_texas_statewide_parcel_uids() -> None:
    """tx.navarro.parcels is keyed on the district property id, so its parcel_uid has the
    shape tx.statewide.parcels gives (fips5-PROP_ID)."""
    cls = next(c for c in all_csv_parcel_adapters() if c.source_id == "tx.navarro.parcels")
    path = next((FIX / cls.source_id).glob("*.json"))
    f = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
    uids = [r.row["parcel_uid"] for r in cls().normalize(f) if r.table == "parcel"]
    assert uids and all(u.startswith("48349-") and u[6:].isdigit() for u in uids)


def test_split_cell_cuts_co_owners() -> None:
    assert split_cell("ANN LEE J/S BO LEE", " J/S ", 2) == ["ANN LEE", "BO LEE"]
    assert split_cell("ANN LEE J/S ", " J/S ", 2) == ["ANN LEE", ""]
    assert split_cell("A J/S B J/S C", " J/S ", 2) == ["A", "B J/S C"]
    assert split_cell("", " J/S ", 2) == ["", ""]


def test_delimiter_and_split_columns(tmp_path: Path) -> None:
    body = (
        b'"Parcel_ID"|"Seq"|"Deeded"|"Name"|"Year"|"Market"\r\n'
        b'"100"|"1"|"ANN LEE J/S BO LEE"|"ANN LEE J/S"|"2026"|"1000"\r\n'
        b'"200"|"1"|" "|"ACME LLC"|"2026"|"2000"\r\n'
    )
    split = {"columns": ["Deeded", "Name"], "at": " J/S ", "into": ["O1", "O2"]}
    fields = {"parcel_id": "Parcel_ID", "owner1": "O1", "owner2": "O2", "total_value": "Market",
              "tax_year": "Year"}  # fmt: skip
    cfg = load_csv_config(_cfg(tmp_path, csv={"delimiter": "|", "split": split}, fields=fields))
    rows = csv_adapter_for(cfg)()._rows(body)
    assert [(r["Parcel_ID"], r["O1"], r["O2"]) for r in rows] == [
        ("100", "ANN LEE", "BO LEE"),
        ("200", "ACME LLC", ""),
    ]


@pytest.mark.parametrize("bad", [{"delimiter": "||"}, {"split": {"columns": ["A"], "at": "/"}}])
def test_bad_delimiter_or_split_is_refused(tmp_path: Path, bad: dict[str, Any]) -> None:
    with pytest.raises(StateConfigError):
        load_csv_config(_cfg(tmp_path, csv=bad))


@pytest.mark.parametrize(
    ("text", "street"),
    [
        ("C/O ANN LEE\n12 OAK ST\nAPT 3", "12 OAK ST APT 3"),
        ("914 E 7TH ST \nPO BOX 338", "914 E 7TH ST"),
        ("TAX DEPT\nP.O. BOX 9", "P.O. BOX 9"),
        ("PYLE CENTER\nBOX 120", "PYLE CENTER BOX 120"),  # no line is a street: kept whole
        ("12 OAK ST", "12 OAK ST"),
        ("", ""),
    ],
)
def test_street_line_picks_the_street_of_a_multi_line_cell(text: str, street: str) -> None:
    assert street_line(text) == street


ROLL_XML = b"""<?xml version="1.0" encoding="utf-8"?><Parcels>
<Parcel Parcel_ID="A1" Name="LEE ANN" Mail="C/O BO LEE&#xA;12 OAK ST" Year="2025" Gone="NO" />
<Parcel Parcel_ID="A1" Name="OLD OWNER" Mail="1 ELM ST" Year="2024" Gone="NO" />
<Parcel Parcel_ID="B2" Name="JO MARSH TOD" Mail="PO BOX 7" Year="2025" Gone="NO" />
<Parcel Parcel_ID="C3" Name="GONE CO" Mail="9 ASH ST" Year="2025" Gone="YES" />
</Parcels>"""


def test_xml_member_keeps_the_newest_roll_and_cuts_name_endings(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Parcel.xml", ROLL_XML)
    path = _cfg(
        tmp_path,
        layer_url=ZIP_URL,
        order_by="_row",
        fields={"parcel_id": "Parcel_ID", "owner1": "Name", "mail_line1": "Street"},
        csv={"member": "Parcel.xml", "xml_row": "Parcel", "latest_only": "Year",
             "exclude_prefix": {"Gone": ["Y"]}, "drop_ending": {"Name": ["TOD"]},
             "street": {"from": "Mail", "into": "Street"}},
    )  # fmt: skip
    a = _adapter(path, {ZIP_URL: buf.getvalue()}, tmp_path)
    assert [(r["Parcel_ID"], r["Name"], r["Street"]) for r in _attrs(a.fetch(FetchRequest()))] == [
        ("A1", "LEE ANN", "12 OAK ST"), ("B2", "JO MARSH", "PO BOX 7")]  # fmt: skip
    assert a.health().ok


def test_ohio_auditor_extracts_are_read_from_a_workbook() -> None:
    """The ISSG 'Parcel GIS.xlsx' sheet: one row per parcel, market value, the deed of record."""
    erie = next(c for c in all_csv_parcel_adapters() if c.source_id == "oh.erie.parcels")
    raw = (FIX / "oh.erie.parcels" / "limit-25.json").read_bytes()
    out = list(erie().normalize(Fetched("oh.erie.parcels", "u", AT, 200, raw, "application/json")))
    parcels = [r.row["parcel_uid"] for r in out if r.table == "parcel"]
    assert len(parcels) == len(set(parcels)) == 25
    assert all(p.startswith("39043-") and p[6:].isdigit() for p in parcels)
    assert any(r.row["appraised_total"] for r in out if r.table == "parcel_assessment")
