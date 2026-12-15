"""Texas appraisal district roll exports (Dallas, Harris, Travis and the PACS districts
Galveston, Guadalupe, Nueces): zips read over Range requests, the slice cache, the county
layouts, homestead flags, deeds of record and owners withheld under Tax Code 25.025."""

from __future__ import annotations

import io
import json
import struct
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import FetchRequest, NormalizedRow
from equity.adapters.http import RangeClient, Response
from equity.adapters.tx import dallas_cad, harris_cad, pacs_cad, travis_cad
from equity.adapters.tx.cad_roll_sources import CAD_ROLLS
from equity.adapters.tx.cad_rolls import RemoteZip, central_directory, split_lines

AT = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)


def _zip(members: Mapping[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


class _Fake:
    """Pages by URL, and files that answer Range requests (or, with ranges=False, only whole
    GETs, like dallascad.org)."""

    def __init__(self, pages: Mapping[str, bytes], files: Mapping[str, bytes],
                 ranges: bool = True) -> None:  # fmt: skip
        self.pages, self.files, self.ranges = dict(pages), dict(files), ranges
        self.requests: list[str] = []

    def now(self) -> datetime:
        return AT

    def get(self, url: str, params: object = None) -> Response:
        self.requests.append(url)
        if url in self.pages:
            return Response(url, 200, self.pages[url], "text/html", AT)
        return Response(url, 200, self.files[url], "application/zip", AT)

    def get_range(self, url: str, first: int, last: int) -> Response:
        assert self.ranges
        self.requests.append(f"{url} {first}-{last}")
        return Response(url, 206, self.files[url][first : last + 1], "application/zip", AT)

    def get_tail(self, url: str, n: int) -> Response:
        assert self.ranges
        return Response(url, 206, self.files[url][-n:], "application/zip", AT)


def _rows(out: list[NormalizedRow], table: str) -> list[dict[str, Any]]:
    return [dict(r.row) for r in out if r.table == table]


# -- zip over Range ---------------------------------------------------------------------------


def test_remote_zip_lists_members_and_streams_a_member_in_chunks() -> None:
    body = _zip({"A.TXT": b"x" * 10, "PROP.TXT": b"one\r\ntwo\r\nthree"})
    names = [m.name for m in central_directory(body[-200:])]
    assert names == ["A.TXT", "PROP.TXT"]
    fake = _Fake({}, {"u": body})
    z = RemoteZip(fake, "u", chunk=7)  # type: ignore[arg-type]
    assert list(z.lines("prop.txt")) == [b"one", b"two", b"three"]
    assert sum(" " in r for r in fake.requests) > 2  # read in several ranges
    with pytest.raises(RuntimeError, match="no member"):
        list(z.lines("NOPE.TXT"))


def test_remote_zip_checks_the_crc() -> None:
    body = bytearray(_zip({"P.TXT": b"abc\n" * 50}))
    i = body.find(b"PK\x01\x02")
    body[i + 16 : i + 20] = struct.pack("<I", 12345)  # a wrong CRC in the central directory
    z = RemoteZip(_Fake({}, {"u": bytes(body)}), "u")  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="CRC"):
        list(z.lines("P.TXT"))


def test_split_lines_joins_chunks() -> None:
    assert list(split_lines([b"ab\r\nc", b"d\n", b"e"])) == [b"ab", b"cd", b"e"]


def test_range_client_get_tail_sends_a_suffix_range() -> None:
    seen: list[Mapping[str, str]] = []

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        seen.append(headers)
        return 206, b"tail", "application/zip"

    c = RangeClient(transport=transport, sleep=lambda s: None)
    assert c.get_tail("https://example.org/f.zip", 1024).content == b"tail"
    assert seen[0]["Range"] == "bytes=-1024"


# -- Travis -----------------------------------------------------------------------------------


def _prop(**f: str) -> bytes:
    line = [" "] * 9922
    spec = {n: (a, b) for n, a, b in travis_cad.PROP}
    for name, value in f.items():
        a, b = spec[name]
        line[a - 1 : b] = list(value.ljust(b - a + 1)[: b - a + 1])
    return "".join(line).encode("cp1252")


def _travis_zip() -> bytes:
    def rec(pid: str, seq: str, name: str, **kw: str) -> bytes:
        base = {"prop_id": pid.zfill(12), "prop_type_cd": "R", "prop_val_yr": "02026",
                "name": name, "addr1": "1 MAIN ST", "city": "AUSTIN", "state": "TX",
                "zip": "78701", "confidential": "F", "situs_num": "100", "situs_street": "OAK",
                "situs_suffix": "ST", "situs_city": "AUSTIN", "situs_zip": "78704",
                "land_non_hstd": "000000000100000", "imprv_non_hstd": "000000000200000",
                "market": "00000000300000", "assessed": "000000000300000", "hs_exempt": "F",
                "land_state_cd": "A1", "owner_seq": seq}  # fmt: skip
        return _prop(**{**base, **kw})

    props = [
        rec("100008", "100008", "ANN OWNER", hs_exempt="T", deed_num="2014035621TR",
            deed_dt="12-31-2013", deed_book="00000", deed_page="00000"),
        rec("200", "200", "BOB SHARE", market="00000000100000", assessed="000000000100000",
            land_non_hstd="000000000040000", imprv_non_hstd="000000000060000",
            deed_book="12345", deed_page="0678", deed_dt="06-12-2001"),
        rec("200", "200-1", "CAROL SHARE LLC", addr1="9 ELM ST", city="DALLAS", zip="75201",
            market="00000000050000", assessed="000000000050000",
            land_non_hstd="000000000020000", imprv_non_hstd="000000000030000",
            hs_exempt="T"),
        rec("300", "300", "", confidential="T", addr1="", city="", zip=""),
        rec("400", "400", "BIZ INC", prop_type_cd="P"),
        rec("500", "500", "UNKNOWN"),
    ]  # fmt: skip
    return _zip({"PROP.TXT": b"\r\n".join(props) + b"\r\n",
                 "APPR_HDR.TXT": b"11/06/2026 18:51Appraisal Export - 2026"})  # fmt: skip


TRAVIS_ZIP = "https://traviscad.org/largefiles/travis_SUPP%201_2026_WEBSITE%20EXPORT.zip"
TRAVIS_PAGE = (b'<p><a href="https://traviscad.org/x/2026%20Certified.zip">2026 Certified '
               b'Appraisal Export (July)</a></p><p><a href="' + TRAVIS_ZIP.encode() + b'" '
               b'target="_blank"><strong>2026 Supplemental Appraisal Roll Export'
               b"</strong></a></p>")  # fmt: skip


def test_travis_reads_prop_txt_into_owners_values_homestead_and_deeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(travis_cad.TravisCadRoll, "cache_dir", tmp_path)
    fake = _Fake({travis_cad.PAGE: TRAVIS_PAGE}, {TRAVIS_ZIP: _travis_zip()})
    a = travis_cad.TravisCadRoll(fake)  # type: ignore[arg-type]
    assert list(a.partitions())[-1] == {"slice": "9", "slices": "10"}
    fetched = a.fetch(FetchRequest({"slice": "0", "slices": "1"}))
    assert not list(tmp_path.iterdir())  # the last slice removes the cache
    body = json.loads(fetched.content)
    assert body["file_date"] == "2026-11-06" and body["export"] == TRAVIS_ZIP
    assert [r["account"] for r in body["rows"]] == ["100008", "200", "300", "500"]  # no 'P'
    out = list(a.normalize(fetched))
    parcels = {r["parcel_uid"]: r for r in _rows(out, "parcel")}
    assert sorted(parcels) == ["48453-100008", "48453-200", "48453-300", "48453-500"]
    assert parcels["48453-100008"]["land_use_code"] == "A1"
    owners = {(r["parcel_uid"], r["owner_seq"]): r for r in _rows(out, "owner_snapshot")}
    assert sorted(owners) == [("48453-100008", 1), ("48453-200", 1), ("48453-200", 2)]
    assert owners[("48453-200", 1)]["deed_book"] == "12345"
    assert str(owners[("48453-200", 1)]["observed_on"]) == "2026-11-06"
    parties = {p["raw_name"]: p for p in _rows(out, "party")}
    assert set(parties) == {"ANN OWNER", "BOB SHARE", "CAROL SHARE LLC"}  # not 'UNKNOWN'
    addrs = {x["address_id"]: x for x in _rows(out, "address")}
    assert addrs[parties["CAROL SHARE LLC"]["address_id"]]["city"] == "DALLAS"
    assess = {r["parcel_uid"]: r for r in _rows(out, "parcel_assessment")}
    # Undivided interests: the owners' shares add up; a homestead when any share is one.
    assert (str(assess["48453-200"]["appraised_total"]), assess["48453-200"]["homestead"]) == (
        "150000", True)  # fmt: skip
    assert str(assess["48453-200"]["appraised_land"]) == "60000"
    assert assess["48453-100008"]["homestead"] is True
    assert assess["48453-300"]["tax_year"] == 2026  # withheld owner: values still kept
    inst = {r["instrument_number"] or f"{r['book']}/{r['page']}": r
            for r in _rows(out, "instrument")}  # fmt: skip
    assert set(inst) == {"2014035621TR", "12345/0678"}
    assert inst["2014035621TR"]["book"] is None  # '00000' is no volume
    assert (inst["2014035621TR"]["doc_type"], str(inst["2014035621TR"]["recorded_on"])) == (
        "DEED", "2013-12-31")  # fmt: skip
    assert not [p for p in _rows(out, "instrument_party")]


# -- Harris -----------------------------------------------------------------------------------


def _tsv(cols: tuple[str, ...], rows: list[dict[str, str]], extra: str = "") -> bytes:
    lines = ["\t".join(cols)] + ["\t".join(r.get(c, "") for c in cols) for r in rows]
    return ("\r\n".join(lines) + "\r\n" + extra).encode("cp1252")


HARRIS_OWNER_ZIP = "https://download.hcad.org/data/CAMA/2026/Real_acct_owner.zip"
HARRIS_JUR_ZIP = "https://download.hcad.org/data/CAMA/2026/Real_jur_exempt.zip"


def _harris_fake() -> _Fake:
    acct_cols = (*harris_cad.ACCT, "lgl_1")
    base = {"yr": "2026", "mail_addr_1": "1 MAIN ST", "mail_city": "HOUSTON",
            "mail_state": "TX", "mail_zip": "77002-1234", "site_addr_1": "5 OAK ST",
            "site_addr_2": "HOUSTON", "site_addr_3": "77009", "state_class": "A1",
            "land_val": "50000", "bld_val": "90000", "x_features_val": "1000",
            "assessed_val": "120000", "tot_mkt_val": "141000",
            "value_status": "Noticed"}  # fmt: skip
    accts = [
        {**base, "acct": "0010020000001            ", "mailto": "RIVERSTONE RANCH HOA"},
        {**base, "acct": "0010020000002            ", "mailto": "SMITH JOHN"},
        {**base, "acct": "0010020000003            ", "mailto": "CURRENT OWNER",
         "mail_addr_1": "CURRENT ADDRESS", "mail_city": "", "mail_zip": ""},
        {**base, "acct": "0010020000004            ", "mailto": "NEW LOT LLC",
         "value_status": "All Values Pending", "land_val": "0", "tot_mkt_val": "0"},
    ]  # fmt: skip
    owners = [
        {"acct": "0010020000001", "ln_num": "1", "name": "RIVERSTONE RANCH AT CLEAR CREEK",
         "pct_own": "1.0000"},
        {"acct": "0010020000001", "ln_num": "2", "name": "HOMEOWNERS ASSOCIATION INC",
         "pct_own": "0.0000"},
        {"acct": "0010020000001", "ln_num": "3", "name": "TRACT 4", "pct_own": "0.0000"},
        {"acct": "0010020000002", "ln_num": "1", "name": "SMITH JOHN", "pct_own": "0.5000"},
        {"acct": "0010020000002", "ln_num": "2", "name": "DE LEON ANDREA", "pct_own": "0.0000"},
        {"acct": "0010020000003", "ln_num": "1", "name": "CURRENT OWNER", "pct_own": "0.5000"},
        {"acct": "0010020000003", "ln_num": "2", "name": "CURRENT OWNER", "pct_own": "0.5000"},
        {"acct": "0010020000004", "ln_num": "1", "name": "NEW LOT LLC", "pct_own": "1.0000"},
    ]  # fmt: skip
    deeds = [
        {"acct": "0010020000002", "dos": "06/20/2018", "clerk_yr": "2018",
         "clerk_id": "2018-RP-276904", "deed_id": "2"},
        {"acct": "0010020000002", "dos": "10/31/2012", "clerk_yr": "2012",
         "clerk_id": "0512340", "deed_id": "1"},
        {"acct": "0010020000003", "dos": "12/30/1899", "clerk_yr": "", "clerk_id": "",
         "deed_id": "1"},
    ]  # fmt: skip
    exempt = [{"acct": "0010020000001", "exempt_cat": " "},
              {"acct": "0010020000002", "exempt_cat": "RES V14 VTX"},
              {"acct": "0010020000003", "exempt_cat": "PAR"}]  # fmt: skip
    owner_zip = _zip({
        "real_acct.txt": _tsv(acct_cols, accts, extra="0010020000009\t2026\tTOO\tFEW\r\n"),
        "owners.txt": _tsv(harris_cad.OWNERS, owners),
        "deeds.txt": _tsv(harris_cad.DEEDS, deeds),
    })  # fmt: skip
    jur_zip = _zip({"jur_exempt_cd.txt": _tsv(harris_cad.EXEMPT, exempt)})
    api = harris_cad.API
    files = [{"filename": "Real_acct_owner.zip", "downloadLink": HARRIS_OWNER_ZIP},
             {"filename": "Real_jur_exempt.zip", "downloadLink": HARRIS_JUR_ZIP}]  # fmt: skip
    pages = {
        f"{api}/get-tax-years": b'[{"taxyears":"2025"},{"taxyears":"2026"}]',
        f"{api}/get-property-downloads?t=2026&c=CAMA&s=Real%20Property": json.dumps(files).encode(),
        f"{api}/get-certification-flag?t=2026":
            b'[{"taxyear":"2026","certflg":"Y","lastUpdatedDate":"November 29, 2026"}]',
    }  # fmt: skip
    return _Fake(pages, {HARRIS_OWNER_ZIP: owner_zip, HARRIS_JUR_ZIP: jur_zip})


def test_harris_joins_accounts_owners_deeds_and_exemptions_by_slice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harris_cad.HarrisCadRoll, "cache_dir", tmp_path)
    a = harris_cad.HarrisCadRoll(_harris_fake())  # type: ignore[arg-type]
    first = a.fetch(FetchRequest({"slice": "0", "slices": "2"}))
    assert list(tmp_path.iterdir())  # kept for the next slice
    second = a.fetch(FetchRequest({"slice": "1", "slices": "2"}))
    assert not list(tmp_path.iterdir())
    rows = json.loads(first.content)["rows"] + json.loads(second.content)["rows"]
    assert [r["account"] for r in rows] == ["0010020000001", "0010020000002", "0010020000003",
                                            "0010020000004"]  # misaligned line skipped  # fmt: skip
    assert json.loads(first.content)["file_date"] == "2026-11-29"
    out = list(a.normalize(first)) + list(a.normalize(second))
    names = sorted(p["raw_name"] for p in _rows(out, "party"))
    assert names == ["DE LEON ANDREA", "NEW LOT LLC",
                     "RIVERSTONE RANCH AT CLEAR CREEK HOMEOWNERS ASSOCIATION INC",
                     "SMITH JOHN"]  # fmt: skip
    snap = {(r["parcel_uid"], r["owner_seq"]) for r in _rows(out, "owner_snapshot")}
    assert ("48201-0010020000003", 1) not in snap  # 'CURRENT OWNER': withheld, no party
    assess = {r["parcel_uid"]: r for r in _rows(out, "parcel_assessment")}
    assert assess["48201-0010020000002"]["homestead"] is True  # RES among 'RES V14 VTX'
    assert assess["48201-0010020000003"]["homestead"] is True  # PAR
    assert assess["48201-0010020000001"]["homestead"] is False  # listed with none
    assert "48201-0010020000004" not in assess  # values pending, no exemption row: nothing
    two = assess["48201-0010020000002"]
    cols = ("appraised_land", "appraised_bldg", "appraised_total", "assessed_value")
    assert [str(two[k]) for k in cols] == ["50000", "91000", "141000", "120000"]
    inst = sorted((r["instrument_number"], str(r["recorded_on"])) for r in _rows(out, "instrument"))
    assert inst == [("0512340", "2012-10-31"), ("2018-RP-276904", "2018-06-20")]
    mail = {x["line1"] for x in _rows(out, "address")}
    assert "CURRENT ADDRESS" not in mail


def test_harris_owner_lines() -> None:
    def line(n: int, name: str, pct: str) -> dict[str, str]:
        return {"ln_num": str(n), "name": name, "pct_own": pct}

    assert harris_cad.owner_names([line(2, "REVOCABLE LIVING TRUST", "0.0000"),
                                   line(1, "MICHAEL TRAN & JULIE T TRAN", "1.0000")]) == [
        "MICHAEL TRAN & JULIE T TRAN REVOCABLE LIVING TRUST"]  # fmt: skip
    assert harris_cad.owner_names([line(1, "COUNTY OF HARRIS", "1.0000"),
                                   line(2, "PARCEL 59 (US 59 N)", "0.0000")]) == [
        "COUNTY OF HARRIS"]  # fmt: skip
    # A co-owner with a share of her own is never joined, whatever her first word.
    assert harris_cad.owner_names([line(1, "SMITH JOHN", "0.5000"),
                                   line(2, "TRUST CO OF TEXAS", "0.5000")]) == [
        "SMITH JOHN", "TRUST CO OF TEXAS"]  # fmt: skip


# -- Dallas -----------------------------------------------------------------------------------


def _csv(cols: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    def q(v: str) -> str:
        return '"' + v.replace('"', '""') + '"'

    lines = [",".join(q(c) for c in cols)] + [",".join(q(r.get(c, "")) for c in cols)
                                              for r in rows]  # fmt: skip
    return ("\r\n".join(lines) + "\r\n").encode("cp1252")


DALLAS_CURRENT = (
    r"ViewPDFs.aspx?type=3&id=\\DCAD.ORG\WEB\WEBDATA\WEBFORMS\data products\DCAD2027_CURRENT.zip"
)
DALLAS_CERT = (
    r"ViewPDFs.aspx?type=3&id=\\DCAD.ORG\WEB\WEBDATA\WEBFORMS\DATA PRODUCTS\DCAD2026_CURRENT.ZIP"
)


def _dallas_fake() -> _Fake:
    info_cols = (*dallas_cad.INFO, "LEGAL1")
    base = {"OWNER_CITY": "DALLAS", "OWNER_STATE": "TEXAS", "OWNER_ZIPCODE": "752010000",
            "OWNER_COUNTRY": "UNITED STATES OF AMERICA", "STREET_NUM": "10",
            "FULL_STREET_NAME": "ELM ST", "PROPERTY_CITY": "COPPELL (DALLAS CO)",
            "PROPERTY_ZIPCODE": "750190000", "EXCLUDE_OWNER": "N"}  # fmt: skip
    info = [
        {**base, "ACCOUNT_NUM": "00000100000000000", "DIVISION_CD": "RES",
         "OWNER_NAME1": "MARTINEZ ANA &", "OWNER_ADDRESS_LINE1": "LOPEZ BEN",
         "OWNER_ADDRESS_LINE2": "1511 TRINITY VIEW ST",
         "LEGAL4": "INT202400011023 DD01172024 CO-DC"},
        {**base, "ACCOUNT_NUM": "00000200000000000", "DIVISION_CD": "RES",
         "EXCLUDE_OWNER": "Y", "OWNER_CITY": "", "OWNER_STATE": "", "OWNER_ZIPCODE": "",
         "OWNER_COUNTRY": "", "LEGAL4": "VOL99040/1242 DD021999 CO-DALLAS"},
        {**base, "ACCOUNT_NUM": "99200225200059250", "DIVISION_CD": "BPP",
         "OWNER_NAME1": "LAUNDROMAT LLC"},
        {**base, "ACCOUNT_NUM": "00000300000000000", "DIVISION_CD": "COM",
         "OWNER_NAME1": "STRIP MALL LP", "OWNER_ADDRESS_LINE1": "ATTN TAX DEPT",
         "OWNER_ADDRESS_LINE2": "PO BOX 4900", "OWNER_STATE": "ARIZONA",
         "LEGAL4": "SEE ACCT 123"},
    ]  # fmt: skip
    multi = [{"ACCOUNT_NUM": "00000100000000000", "OWNER_SEQ_NUM": "2", "OWNER_NAME": "LOPEZ BEN",
              "OWNERSHIP_PCT": "50.00"},
             {"ACCOUNT_NUM": "00000100000000000", "OWNER_SEQ_NUM": "1",
              "OWNER_NAME": "MARTINEZ ANA &", "OWNERSHIP_PCT": "50.00"}]  # fmt: skip
    klass = [{"ACCOUNT_NUM": a, "DIVISION_CD": d, "SPTD_CODE": c} for a, d, c in (
        ("00000100000000000", "RES", "A11"), ("00000200000000000", "RES", "A11"),
        ("99200225200059250", "BPP", "L10"), ("00000300000000000", "COM", "F10"))]  # fmt: skip
    vals = [{"ACCOUNT_NUM": a, "APPRAISAL_YR": "2026", "DIVISION_CD": d, "LAND_VAL": "32230.00",
             "IMPR_VAL": "117770.00", "TOT_VAL": "150000.00"}
            for a, d in (("00000100000000000", "RES"), ("00000200000000000", "RES"),
                         ("00000300000000000", "COM"))]  # fmt: skip
    exempt = [{"ACCOUNT_NUM": a, "EXEMPTION_CD": c} for a, c in (
        ("00000100000000000", "18"), ("00000100000000000", "1"), ("00000200000000000", "18"),
        ("00000300000000000", "18"))]  # fmt: skip
    current = _zip({
        "ACCOUNT_INFO.CSV": _csv(info_cols, info),
        "MULTI_OWNER.CSV": _csv(dallas_cad.MULTI, multi),
        "ACCOUNT_APPRL_YEAR.CSV": _csv(("ACCOUNT_NUM", "DIVISION_CD", "SPTD_CODE"), klass),
    })  # fmt: skip
    certified = _zip({
        "ACCOUNT_APPRL_YEAR.CSV": _csv(("ACCOUNT_NUM", "APPRAISAL_YR", "DIVISION_CD",
                                        "LAND_VAL", "IMPR_VAL", "TOT_VAL"), vals),
        "ACCT_EXEMPT_VALUE.CSV": _csv(dallas_cad.EXEMPT, exempt),
    })  # fmt: skip
    page = (f'<a href="{DALLAS_CURRENT}">2027 Data Files (Most Current Ownership)</a>'
            f'<a href="{DALLAS_CERT}">2026 Certified Data Files with Supplemental Changes '
            "(Comma Delimited)</a>").encode()  # fmt: skip
    return _Fake({dallas_cad.PAGE: page},
                 {dallas_cad.DallasCadRoll._url(DALLAS_CURRENT): current,
                  dallas_cad.DallasCadRoll._url(DALLAS_CERT): certified}, ranges=False)  # fmt: skip


def test_dallas_reads_current_owners_and_certified_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dallas_cad.DallasCadRoll, "cache_dir", tmp_path)
    fake = _dallas_fake()
    a = dallas_cad.DallasCadRoll(fake)  # type: ignore[arg-type]
    assert a.export_urls()[0].endswith("data%20products%5CDCAD2027_CURRENT.zip")
    fetched = a.fetch(FetchRequest({"slice": "0", "slices": "1"}))
    body = json.loads(fetched.content)
    assert [r["account"] for r in body["rows"]] == ["00000100000000000", "00000200000000000",
                                                    "00000300000000000"]  # no BPP  # fmt: skip
    out = list(a.normalize(fetched))
    snap = sorted((r["parcel_uid"], r["owner_seq"]) for r in _rows(out, "owner_snapshot"))
    assert snap == [("48113-00000100000000000", 1), ("48113-00000100000000000", 2),
                    ("48113-00000300000000000", 1)]  # 00000200...: EXCLUDE_OWNER  # fmt: skip
    parties = {p["raw_name"]: p for p in _rows(out, "party")}
    assert set(parties) == {"MARTINEZ ANA &", "LOPEZ BEN", "STRIP MALL LP"}
    addrs = {x["address_id"]: x for x in _rows(out, "address")}
    home = addrs[parties["LOPEZ BEN"]["address_id"]]
    assert (home["line1"], home["state"], home["zip5"]) == ("1511 TRINITY VIEW ST", "TX", "75201")
    mall = addrs[parties["STRIP MALL LP"]["address_id"]]
    assert (mall["line1"], mall["state"]) == ("PO BOX 4900", "AZ")
    assess = {r["parcel_uid"]: r for r in _rows(out, "parcel_assessment")}
    assert [assess[f"48113-00000{n}00000000000"]["homestead"] for n in (1, 2, 3)] == [
        True, False, False]  # fmt: skip
    one = assess["48113-00000100000000000"]
    assert (one["tax_year"], str(one["appraised_total"]), str(one["appraised_land"])) == (
        2026, "150000", "32230")  # fmt: skip
    inst = {(r["instrument_number"], r["book"], r["page"], str(r["recorded_on"]))
            for r in _rows(out, "instrument")}  # fmt: skip
    assert inst == {("202400011023", None, None, "2024-01-17"),
                    (None, "99040", "1242", "1999-02-19")}  # fmt: skip
    situs = {x["city"] for x in _rows(out, "address") if x["line1"] == "10 ELM ST"}
    assert situs == {"COPPELL"}
    parcels = {r["parcel_uid"]: r["land_use_code"] for r in _rows(out, "parcel")}
    assert parcels["48113-00000300000000000"] == "F10"


def test_dallas_legal4_deeds_and_mailing_street() -> None:
    assert dallas_cad.legal4_deed("INT20070235715 DD06272007 CO-DC", 2026) == {
        "number": "20070235715", "book": None, "page": None, "date": "2007-06-27"}  # fmt: skip
    assert dallas_cad.legal4_deed("VOL96240/3476 DD112196 CO-DALLAS", 2026)["date"] == (  # type: ignore[index]
        "1996-11-21"
    )
    assert dallas_cad.legal4_deed("VOL2003108/14536 DD053003 CO-DC", 2026)["date"] == (  # type: ignore[index]
        "2003-05-30"
    )
    assert dallas_cad.legal4_deed("PROB 123", 2026) is None
    assert dallas_cad.legal4_deed("INT202400011023 DD13452024 CO-DC", 2026) is None  # no date
    assert dallas_cad.mailing_street(["DANA SMITH", "1511 TRINITY VIEW ST", "", ""]) == (
        "1511 TRINITY VIEW ST"
    )
    assert dallas_cad.mailing_street(["C/O ACME", "SUITE CENTER"]) == "C/O ACME SUITE CENTER"


# -- PACS districts (Galveston, Guadalupe, Nueces) -----------------------------------------------


def _pacs_rec(pid: str, name: str, **kw: str) -> bytes:
    base = {"prop_id": pid.zfill(12), "prop_type_cd": "R", "prop_val_yr": "02026",
            "owner_id": "000000000100", "name": name, "addr1": "1 TEST ST",
            "city": "GALVESTON", "state": "TX", "zip": "77550", "confidential": "F",
            "situs_num": "900", "situs_street": "AVE L", "situs_city": "GALVESTON",
            "situs_zip": "77550", "land_non_hstd": "000000000100000",
            "imprv_non_hstd": "000000000200000", "market": "00000000300000",
            "assessed": "000000000300000", "hs_exempt": "F", "land_state_cd": "A1"}  # fmt: skip
    return _prop(**{**base, **kw})[:9714]  # the 8.0.34 record is 9,714 characters


GALVESTON_PAGE = (
    b'<p><a href="https://galvestoncad.org/wp-content/uploads/2026/06/Layout-8_0_34.zip">'
    b"Updated Layout </a></p>"
    b'<p><a href="https://galvestoncad.org/u/2026_as_of_Supp1_Web_Export_w_Owner.zip" '
    b'target="_blank">2026 Appraisal Export with Owner as of Supp 1</a></p>'
    b'<p><a href="https://galvestoncad.org/u/2026_as_of_Supp2_Appraisal_Export_w_Owner.zip" '
    b'target="_blank" rel="noopener">2026 Appraisal Export with Owner as of Supp 2</a></p>'
    b'<p><a href="https://galvestoncad.org/u/2025_as_of_Supp14_Export_w_Owner.zip">2025 '
    b"Appraisal Export with Owner as of Supp 14</a></p>"
)  # fmt: skip
GALVESTON_ZIP = "https://galvestoncad.org/u/2026_as_of_Supp2_Appraisal_Export_w_Owner.zip"


def _galveston_zip() -> bytes:
    props = [
        # instrument number repeated in the volume and page fields: the number alone
        _pacs_rec("100017", "TESTOWNER ANN", hs_exempt="T", deed_book="2019037419",
                  deed_page="2019037419", deed_num="2019037419", deed_dt="01262019"),
        # two owners of one property: ordered by PACS owner id, values summed
        _pacs_rec("100020", "TESTOWNER CO LLC", owner_id="000000000900", partial_owner="T",
                  market="00000000050000", assessed="000000000050000",
                  land_non_hstd="000000000020000", imprv_non_hstd="000000000030000",
                  deed_page="012-42-0253", deed_dt="03131998"),
        _pacs_rec("100020", "TESTOWNER BOB", owner_id="000000000300", partial_owner="T",
                  market="00000000100000", assessed="000000000100000",
                  land_non_hstd="000000000040000", imprv_non_hstd="000000000060000",
                  hs_exempt="T"),
        # withheld (Tax Code 25.025): blank name and address
        _pacs_rec("100030", "", confidential="T", addr1="", city="", zip=""),
        _pacs_rec("100040", "TESTOWNER BPP INC", prop_type_cd="P"),
        # volume/page written into deed_num as 'volume/page'
        _pacs_rec("100050", "TESTOWNER DEE", deed_book="2064", deed_page="0547",
                  deed_num="2064/0547", deed_dt="06111987"),
    ]  # fmt: skip
    return _zip({
        "2026-10-28_003544_APPRAISAL_ENTITY_INFO.TXT": b"x",
        "2026-10-28_003544_APPRAISAL_INFO.TXT": b"\r\n".join(props) + b"\r\n",
        "2026-10-28_003544_APPRAISAL_HEADER.TXT":
            b"10/28/2026 09:422026 AS OF SUPP 2 GRP 188 WEB EXPORT    20260002MULT",
    })  # fmt: skip


def test_galveston_reads_the_newest_supplement_export_in_the_pacs_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pacs_cad.GalvestonCadRoll, "cache_dir", tmp_path)
    fake = _Fake({pacs_cad.GalvestonCadRoll.page: GALVESTON_PAGE},
                 {GALVESTON_ZIP: _galveston_zip()})  # fmt: skip
    a = pacs_cad.GalvestonCadRoll(fake)  # type: ignore[arg-type]
    assert a.export_url() == GALVESTON_ZIP  # 2026 Supp 2, not Supp 1 or 2025 Supp 14
    assert a.health().ok
    fetched = a.fetch(FetchRequest({"slice": "0", "slices": "1"}))
    assert not list(tmp_path.iterdir())
    body = json.loads(fetched.content)
    assert body["file_date"] == "2026-10-28" and body["export"] == GALVESTON_ZIP
    assert [r["account"] for r in body["rows"]] == ["100017", "100020", "100030", "100050"]
    out = list(a.normalize(fetched))
    assert sorted(r["parcel_uid"] for r in _rows(out, "parcel")) == [
        "48167-100017", "48167-100020", "48167-100030", "48167-100050"]  # fmt: skip
    owners = {
        (r["parcel_uid"], r["owner_seq"]): r["party_id"] for r in _rows(out, "owner_snapshot")
    }
    names = {p["party_id"]: p["raw_name"] for p in _rows(out, "party")}
    assert {k: names[v] for k, v in owners.items()} == {
        ("48167-100017", 1): "TESTOWNER ANN", ("48167-100020", 1): "TESTOWNER BOB",
        ("48167-100020", 2): "TESTOWNER CO LLC", ("48167-100050", 1): "TESTOWNER DEE"}  # fmt: skip
    assess = {r["parcel_uid"]: r for r in _rows(out, "parcel_assessment")}
    two = assess["48167-100020"]
    assert (str(two["appraised_total"]), two["homestead"]) == ("150000", True)
    assert assess["48167-100017"]["homestead"] is True
    assert assess["48167-100030"]["tax_year"] == 2026  # withheld owner: values kept
    inst = {(r["instrument_number"], r["book"], r["page"], str(r["recorded_on"]))
            for r in _rows(out, "instrument")}  # fmt: skip
    # 100020: only a film code in the page field and no deed number: no deed
    assert inst == {("2019037419", None, None, "2019-01-26"), (None, "2064", "0547", "1987-06-11")}
    links = {r["parcel_uid"] for r in _rows(out, "instrument_parcel")}
    assert links == {"48167-100017", "48167-100050"}


def test_pacs_deed_rules() -> None:
    def deed(num: str, book: str = "", page: str = "", dt: str = "04212017") -> object:
        return pacs_cad.pacs_deed({"deed_num": num, "deed_book": book, "deed_page": page,
                                   "deed_dt": dt})  # fmt: skip

    assert deed("2017024844", "2017024844") == {
        "number": "2017024844", "book": None, "page": None, "date": "2017-04-21"}  # fmt: skip
    assert deed("2016-027218", "2016", "027218")["number"] == "2016-027218"  # type: ignore[index]
    assert deed("", "3243", "0021") == {"number": None, "book": "3243", "page": "0021",
                                        "date": "2017-04-21"}  # fmt: skip
    assert deed("", "UNRECORDED", "DEED") is None
    assert deed("", "2005056476", "SEE COMMENT") is None
    assert deed("0", "WILL") is None
    assert deed("2017024844", dt="") is None  # no date
    assert deed("2017024844", dt="13452017") is None
    assert pacs_cad.pacs_date("12-31-2013") == "2013-12-31"


def test_pacs_members_links_and_registry() -> None:
    names = ["2026-11-17_017478_appraisal_info.txt", "2026-11-17_017478_appraisal_entity_info.txt",
             "prop.txt"]  # fmt: skip
    with pytest.raises(RuntimeError, match="several"):
        pacs_cad.member_name(names, *pacs_cad.INFO)
    assert pacs_cad.member_name(names[:2], *pacs_cad.INFO) == names[0]
    assert pacs_cad.member_name(names[1:2], *pacs_cad.INFO) is None
    guad = (b'<a href="https://guadalupead.org/u/2025-GCO-Supp-120.zip">2025 Certified Appraisal '
            b'Roll as of Supplement 120</a><a href="https://guadalupead.org/u/2026-GCO-Supp-47.zip"'
            b' target="_blank">2026 Certified Appraisal Roll as of Supplement 47</a>'
            b'<a href="https://guadalupead.org/u/2026-Mineral-47.zip">2026 Certified Mineral '
            b"Appraisal Roll as of Supplement 47</a>")  # fmt: skip
    g = pacs_cad.GuadalupeCadRoll(_Fake({pacs_cad.GuadalupeCadRoll.page: guad}, {}))  # type: ignore[arg-type]
    assert g.export_url() == "https://guadalupead.org/u/2026-GCO-Supp-47.zip"
    nue = (b'<a href="https://nuecescad.net/u/2025-Certified-Public-Export.zip" target="_blank">'
           b"2025 Nueces County Certified Appraisal Roll Export</a>09/10/2025"
           b'<a href="https://nuecescad.net/u/Certified-Public-Export-2026.zip">2026 Nueces '
           b"County Certified Appraisal Roll Export</a>")  # fmt: skip
    n = pacs_cad.NuecesCadRoll(_Fake({pacs_cad.NuecesCadRoll.page: nue}, {}))  # type: ignore[arg-type]
    assert n.export_url() == "https://nuecescad.net/u/Certified-Public-Export-2026.zip"
    with pytest.raises(RuntimeError, match="no appraisal export link"):
        pacs_cad.NuecesCadRoll(_Fake({pacs_cad.NuecesCadRoll.page: b"<p></p>"}, {})).export_url()  # type: ignore[arg-type]
    ids = {c.source_id: c.county for c in CAD_ROLLS}
    assert ids["tx.galveston.cad_roll"] == "48167" and ids["tx.guadalupe.cad_roll"] == "48187"
    assert ids["tx.nueces.cad_roll"] == "48355"
    assert pacs_cad.GalvestonCadRoll().source_row()["jurisdiction"] == "48167"
