"""Florida DOR roll files (equity.adapters.fl.dor_rolls): NAL, SDF and NAP county zips read
from inline CSV samples (column names as in the 2026 files), the portal's folder listing, row
windows, and the parcel key shared with fl.statewide.parcels."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal import bulk_zip
from equity.adapters.federal.bulk_zip import DownloadClient
from equity.adapters.fl.dor_rolls import (
    FL_DOR_ROLLS,
    FloridaDORNAL,
    FloridaDORNAP,
    FloridaDORSDF,
    co_number,
    county_of,
    pick_files,
    row_window,
    sale_key,
    sp_entries,
)
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 1, 12, tzinfo=UTC)
NAL_HEAD = ["CO_NO", "PARCEL_ID", "FILE_T", "ASMNT_YR", "DOR_UC", "JV", "AV_SD", "JV_HMSTD",
            "LND_VAL", "OR_BOOK1", "OR_PAGE1", "OWN_NAME", "OWN_ADDR1", "OWN_ADDR2",
            "OWN_CITY", "OWN_STATE", "OWN_ZIPCD", "PHY_ADDR1", "PHY_CITY", "PHY_ZIPCD",
            "EXMPT_01", "S_LEGAL"]  # fmt: skip
NAL_ROWS = [
    ["49", "0011N6W00306000", "R", "2026", "001", "182000", "95000", "182000", "30000", "301",
     "12", "DOE JOHN & JANE", "PO BOX 7", "", "BRISTOL", "FL", "32321", "12 OAK ST",
     "BRISTOL", "32321", "25000", "LOT 1"],
    ["49", "0011N6W00307000", "R", "2026", "000", "5000", "5000", "", "5000", "", "", "ACME LLC",
     "1 MAIN ST", "STE 4", "ATLANTA", "GA", "30301", "", "", "", "", "LOT 2"],
    ["49", "0011N6W00308000", "R", "2026", "001", "90000", "90000", "0", "10000", "", "",
     "ROE RICHARD", "5 ELM AVE", "", "HOSFORD", "FL", "32334", "5 ELM AVE", "HOSFORD",
     "32334", "25000", ""],
    ["49", "0011N6W00309000", "R", "2026", "082", "0", "0", "", "0", "", "", "", "", "", "",
     "", "", "", "", "", "", ""],
]  # fmt: skip
SDF_HEAD = ["CO_NO", "PARCEL_ID", "ASMNT_YR", "SALE_ID_CD", "VI_CD", "OR_BOOK", "OR_PAGE",
            "CLERK_NO", "QUAL_CD", "SALE_YR", "SALE_MO", "SALE_PRC", "MULTI_PAR_SAL"]  # fmt: skip
SDF_ROWS = [
    ["49", "0011N6W00306000", "2026", "100", "I", "301", "12", "", "01", "2025", "06", "250000",
     "D"],
    ["49", "0011N6W00307000", "2026", "101", "V", "301", "12", "", "01", "2025", "06", "250000",
     "D"],
    ["49", "0011N6W00308000", "2026", "102", "I", "", "", "202612345", "21", "2026", "02",
     "100", ""],
    ["49", "0011N6W00309000", "2026", "100", "V", "", "", "", "11", "2025", "11", "0", ""],
    ["49", "0011N6W00310000", "2026", "103", "V", "302", "9", "", "30", "2025", "13", "10",
     ""],
]  # fmt: skip
NAP_HEAD = ["CO_NO", "ACCT_ID", "FILE_T", "ASMNT_YR", "NAICS_CD", "JV_TOTAL", "OWN_NAM",
            "OWN_ADDR", "OWN_CITY", "OWN_STATE", "OWN_ZIPCD", "FIDU_NAME", "FIDU_ADDR",
            "FIDU_CITY", "FIDU_STATE", "FIDU_ZIPCD", "PHY_ADDR", "PHY_CITY", "PHY_ZIPCD",
            "EXMPT"]  # fmt: skip
NAP_ROWS = [
    ["49", "00001001", "P", "2026", "457210", "9038", "GULF FUEL LP", "PO BOX 9", "DALLAS",
     "TX", "75380", "TAX DEPT SERVICES INC", "2 BAY RD", "TAMPA", "FL", "33601",
     "10 HWY 20", "BRISTOL", "32321", "M;9038"],
    ["49", "00001002", "P", "2026", "811111", "1200", "SAM'S GARAGE", "3 PINE ST", "BRISTOL",
     "FL", "32321", "", "", "", "", "", "", "", "", "M;1200"],
    ["49", "00001003", "P", "2026", "", "0", "", "", "", "", "", "", "", "", "", "", "", "",
     "", ""],
]  # fmt: skip


def csv_zip(path: Path, member: str, head: list[str], rows: list[list[str]]) -> Path:
    """A roll zip as DOR writes it: one CSV, text fields quoted, CRLF line ends."""
    buf = io.StringIO()
    import csv

    w = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_NONNUMERIC)
    w.writerow(head)
    for r in rows:
        w.writerow(r)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(member, buf.getvalue())
    return path


def fetched(cls: type, body: Mapping[str, Any]) -> Fetched:
    return Fetched(cls.source_id, "https://example.invalid/x.zip#county=49", AT, 200,  # type: ignore[attr-defined]
                   json.dumps(body).encode(), "application/json")  # fmt: skip


def rows_of(head: list[str], rows: list[list[str]]) -> list[dict[str, str]]:
    return [{k: v for k, v in zip(head, r, strict=True) if v} for r in rows]


def facts(adapter: Any, f: Fetched) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in adapter.normalize(f)]


def atom(entries: list[dict[str, str]]) -> bytes:
    props = "".join(
        '<entry><content type="application/xml"><m:properties>'
        + "".join(f"<d:{k}>{v}</d:{k}>" for k, v in e.items())
        + "</m:properties></content></entry>"
        for e in entries
    )
    return ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" '
            'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">'
            f"{props}</feed>").encode()  # fmt: skip


ROLLS = "/property/dataportal/Documents/PTO Data Portal/Tax Roll Data Files"


def file_entry(folder: str, name: str, size: int) -> dict[str, str]:
    return {"Name": name, "ServerRelativeUrl": f"{ROLLS}/{folder}/{name}", "Length": str(size)}


# --- keys and listings ---------------------------------------------------------------------


def test_county_numbers_follow_the_statewide_config() -> None:
    assert county_of("49").fips5 == "12077" and county_of("23").fips5 == "12086"
    assert county_of("11").fips5 == "12001" and county_of("77").fips5 == "12133"
    assert co_number("049") == "49" and co_number(49) == "49"
    for bad in ("10", "78", "", "x"):
        with pytest.raises(ValueError, match="county number"):
            co_number(bad)


def test_nal_parcel_uid_joins_fl_statewide_parcels() -> None:
    """The same parcel from the statewide cadastral layer and from the NAL file gets the same
    parcel_uid, so owners, values and sales join to the statewide geometry and vice versa."""
    statewide = by_source_id("fl.statewide.parcels")()
    attrs = {"OBJECTID": 1, "CO_NO": 49, "PARCEL_ID": "0011N6W00306000", "ASMNT_YR": 2026,
             "JV": 182000, "OWN_NAME": "DOE JOHN"}  # fmt: skip
    body = json.dumps({"layer": "x", "where": "1=1", "attributes": [attrs]}).encode()
    sw = Fetched("fl.statewide.parcels", "https://example.invalid/query?where=1=1", AT, 200, body,
                 "application/json")  # fmt: skip
    sw_uids = {r.row["parcel_uid"] for r in statewide.normalize(sw) if r.table == "parcel"}
    nal = fetched(FloridaDORNAL, {"county": "49", "rows": rows_of(NAL_HEAD, NAL_ROWS[:1])})
    nal_uids = {r["parcel_uid"] for t, r in facts(FloridaDORNAL(), nal) if t == "parcel"}
    assert sw_uids == nal_uids == {"12077-0011N6W00306000"}


def test_sp_entries_and_refused_dtd() -> None:
    xml = atom([{"Name": "2026F", "ItemCount": "66"}, {"Name": "2026P"}])
    assert sp_entries(xml) == [{"Name": "2026F", "ItemCount": "66"}, {"Name": "2026P"}]
    with pytest.raises(ValueError, match="DTD"):
        sp_entries(b'<!DOCTYPE x [<!ENTITY a "b">]><feed/>')


def test_pick_files_prefers_newest_year_and_final() -> None:
    folders = {
        "2026F": [file_entry("NAL/2026F", "Liberty 49 Final NAL 2026.zip", 473),
                  file_entry("NAL/2026F", "Dade 23 Final NAL 2026.zip", 60_000_000),
                  file_entry("NAL/2026F", "Notes.pdf", 1),
                  file_entry("NAL/2026F", "Liberty 49 Final SDF 2026.zip", 9)],
        "2026P": [file_entry("NAL/2026P", "Liberty 49 Preliminary NAL 2026.zip", 400),
                  file_entry("NAL/2026P", "DeSoto 24 Preliminary NAL 2026.zip", 1_492_194)],
        "2025F": [file_entry("NAL/2025F", "Baker 12 Final NAL 2025.zip", 5)],
        "Archive": [file_entry("NAL/Archive", "Union 73 Final NAL 2020.zip", 5)],
    }  # fmt: skip
    got = pick_files("NAL", folders)
    assert sorted(got) == ["12", "23", "24", "49"]
    assert (got["49"].final, got["49"].year, got["49"].size) == (True, 2026, 473)
    assert got["24"].name == "DeSoto 24 Preliminary NAL 2026.zip" and not got["24"].final
    assert got["12"].year == 2025  # an older year only where no newer file exists
    assert got["49"].url == ("https://floridarevenue.com/property/dataportal/Documents/PTO%20Data"
                             "%20Portal/Tax%20Roll%20Data%20Files/NAL/2026F/Liberty%2049%20Final"
                             "%20NAL%202026.zip")  # fmt: skip


def test_row_window() -> None:
    assert row_window(None) == (0, None) and row_window("0-25000") == (0, 25000)
    assert row_window("25000-") == (25000, None)
    for bad in ("x", "5-2", "-3"):
        with pytest.raises(ValueError, match=r"rows must look like|empty row window"):
            row_window(bad)


# --- fetch: listing, download, windows -----------------------------------------------------


def client_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
               zips: Mapping[str, Path]) -> tuple[DownloadClient, list[str]]:  # fmt: skip
    """A DownloadClient whose transport answers the portal listing and whose stream serves
    the given zips by file name; robots.txt answers 404 (no rules)."""
    monkeypatch.setattr(bulk_zip, "WORK_DIR", tmp_path / "work")
    monkeypatch.setattr(bulk_zip, "MANUAL_DIR", tmp_path / "manual")
    calls: list[str] = []
    sizes = {name: p.stat().st_size for name, p in zips.items()}
    by_roll: dict[str, dict[str, list[dict[str, str]]]] = {}
    for name in zips:
        roll = {"SDF": "SDF", "TPP": "NAP"}.get(name.split()[-2], "NAL")
        folder = "2026F" if " Final " in name else "2026P"
        by_roll.setdefault(roll, {}).setdefault(folder, []).append(
            file_entry(f"{roll}/{folder}", name, sizes[name] * 10_000)
        )

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        calls.append(url)
        if url.endswith("/robots.txt"):
            return 404, b"", ""
        for roll, folders in by_roll.items():
            if url.endswith(f"Files/{roll}')/Folders"):
                return 200, atom([{"Name": f} for f in folders]), "application/atom+xml"
            for folder, entries in folders.items():
                if url.endswith(f"/{roll}/{folder}')/Files"):
                    return 200, atom(entries), "application/atom+xml"
        return 404, b"", ""

    def stream(url: str, headers: Mapping[str, str], timeout: float, dest: Path
               ) -> tuple[int, str]:  # fmt: skip
        calls.append(url)
        assert headers["User-Agent"].startswith("equity-records/")
        name = url.rsplit("/", 1)[-1].replace("%20", " ")
        dest.write_bytes(zips[name].read_bytes())
        return 200, "application/x-zip-compressed"

    return DownloadClient(min_interval_s=0, transport=transport, stream=stream,
                          sleep=lambda s: None), calls  # fmt: skip


def test_partitions_cut_nal_and_nap_into_row_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nal = csv_zip(tmp_path / "a.zip", "NAL49F202601.csv", NAL_HEAD, NAL_ROWS)
    sdf = csv_zip(tmp_path / "b.zip", "SDF49F202601.csv", SDF_HEAD, SDF_ROWS)
    zips = {"Liberty 49 Final NAL 2026.zip": nal, "Dade 23 Preliminary NAL 2026.zip": nal,
            "Liberty 49 Final SDF 2026.zip": sdf}  # fmt: skip
    client, _ = client_for(tmp_path, monkeypatch, zips)
    a = FloridaDORNAL(client)
    parts = list(a.partitions())
    # Listed size = 10,000 x the sample zip: windows of 25,000 rows at 40 bytes a row.
    n = -(-nal.stat().st_size * 10_000 // (25_000 * 40))
    assert n > 1
    assert parts[0] == {"county": "23", "rows": "0-25000"}
    assert parts[n - 1] == {"county": "23", "rows": f"{(n - 1) * 25_000}-"}
    assert len(parts) == 2 * n and parts[n] == {"county": "49", "rows": "0-25000"}
    assert list(FloridaDORSDF(client).partitions()) == [{"county": "49"}]


def test_fetch_downloads_once_and_reads_windows_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nal = csv_zip(tmp_path / "a.zip", "NAL49F202601.csv", NAL_HEAD, NAL_ROWS)
    client, calls = client_for(tmp_path, monkeypatch, {"Liberty 49 Final NAL 2026.zip": nal})
    a = FloridaDORNAL(client)
    a.window_rows = 3  # type: ignore[misc]
    seen: list[str] = []
    for rows in ("0-3", "3-", "6-"):
        f = a.fetch(FetchRequest({"county": "49", "rows": rows}))
        body = json.loads(f.content)
        seen += [r["PARCEL_ID"] for r in body["rows"]]
        assert body["file"] == "Liberty 49 Final NAL 2026.zip"
        assert body["member"] == "NAL49F202601.csv" and f.http_status == 200
        assert f.request.endswith(f"Liberty%2049%20Final%20NAL%202026.zip#county=49&rows={rows}")
    assert seen == [r[1] for r in NAL_ROWS]  # every row once, in file order
    assert sum(1 for c in calls if c.endswith(".zip")) == 1  # one download, cached
    assert not any("S_LEGAL" in r for r in body["rows"])  # columns not read are not kept
    first = json.loads(a.fetch(FetchRequest({"county": "49", "limit": "2"})).content)
    assert [r["PARCEL_ID"] for r in first["rows"]] == [r[1] for r in NAL_ROWS[:2]]
    assert first["rows_to"] == 2
    with pytest.raises(RuntimeError, match="lists no file for county 23"):
        a.fetch(FetchRequest({"county": "23"}))


def test_fetch_reads_a_hand_saved_zip(tmp_path: Path) -> None:
    nap = csv_zip(tmp_path / "Liberty 49 Final TPP 2026.zip", "NAP49F202601.csv", NAP_HEAD,
                  NAP_ROWS)  # fmt: skip
    f = FloridaDORNAP().fetch(FetchRequest({"county": "49", "path": str(nap)}))
    body = json.loads(f.content)
    assert f.http_status is None and len(body["rows"]) == 3 and body["county"] == "49"
    assert body["rows"][2] == {"ACCT_ID": "00001003", "ASMNT_YR": "2026", "CO_NO": "49",
                               "FILE_T": "P", "JV_TOTAL": "0"}  # fmt: skip
    (tmp_path / "x.zip").write_bytes(b"<html>")
    with pytest.raises(RuntimeError, match="not a zip"):
        FloridaDORNAP().fetch(FetchRequest({"county": "49", "path": str(tmp_path / "x.zip")}))


# --- normalize -----------------------------------------------------------------------------


def test_nal_owners_values_and_homestead() -> None:
    f = fetched(FloridaDORNAL, {"county": "49", "rows": rows_of(NAL_HEAD, NAL_ROWS)})
    out = facts(FloridaDORNAL(), f)
    assess = {r["parcel_uid"]: r for t, r in out if t == "parcel_assessment"}
    doe = assess["12077-0011N6W00306000"]
    assert (doe["tax_year"], doe["valid_from"], doe["homestead"]) == (2026, date(2026, 1, 1),
                                                                      True)  # fmt: skip
    assert (doe["appraised_land"], doe["appraised_total"], doe["assessed_value"]) == (
        "30000.00", "182000.00", "95000.00")  # fmt: skip
    assert assess["12077-0011N6W00307000"]["homestead"] is False  # blank: not applicable
    assert assess["12077-0011N6W00308000"]["homestead"] is True  # exemption alone counts
    zero = assess["12077-0011N6W00309000"]  # a zero just value is still a value
    assert (zero["appraised_total"], zero["homestead"]) == ("0.00", False)
    parties = {r["raw_name"]: r for t, r in out if t == "party"}
    assert sorted(parties) == ["ACME LLC", "DOE JOHN & JANE", "ROE RICHARD"]
    assert parties["ACME LLC"]["party_kind"] == "org"
    snaps = {r["parcel_uid"]: r for t, r in out if t == "owner_snapshot"}
    assert (snaps["12077-0011N6W00306000"]["deed_book"],
            snaps["12077-0011N6W00306000"]["deed_page"]) == ("301", "12")  # fmt: skip
    assert snaps["12077-0011N6W00306000"]["observed_on"] == date(2026, 12, 1)
    addrs = {r["address_id"]: r for t, r in out if t == "address"}
    acme = addrs[parties["ACME LLC"]["address_id"]]
    assert (acme["line1"], acme["city"], acme["state"], acme["zip5"]) == (
        "1 MAIN ST STE 4", "ATLANTA", "GA", "30301")  # fmt: skip
    parcels = {r["parcel_uid"]: r for t, r in out if t == "parcel"}
    assert len(parcels) == 4 and parcels["12077-0011N6W00306000"]["land_use_code"] == "001"
    situs = addrs[parcels["12077-0011N6W00306000"]["situs_address_id"]]
    assert (situs["line1"], situs["state"], situs["zip5"]) == ("12 OAK ST", "FL", "32321")
    assert parcels["12077-0011N6W00307000"]["situs_address_id"] is None
    assert {r["jurisdiction"] for t, r in out if t not in ("address", "source_record")} == {"12077"}


def test_nal_building_facts_reach_the_parcel_rows() -> None:
    head = ["CO_NO", "PARCEL_ID", "ASMNT_YR", "ACT_YR_BLT", "EFF_YR_BLT", "TOT_LVG_AREA",
            "NO_BULDNG", "NO_RES_UNTS", "LND_SQFOOT", "CENSUS_BK"]  # fmt: skip
    rows = [["49", "0011N6W00306000", "2026", "1978", "1995", "1,840", "2", "1", "21780",
             "120779501001023"],
            ["49", "0011N6W00307000", "2026", "0", "2031", "", "0", "", "", "1207"]]  # fmt: skip
    out = facts(FloridaDORNAL(), fetched(FloridaDORNAL, {"county": "49",
                                                         "rows": rows_of(head, rows)}))  # fmt: skip
    parcels = {r["parcel_uid"]: r for t, r in out if t == "parcel"}
    built = parcels["12077-0011N6W00306000"]
    assert (built["year_built"], built["effective_year_built"], built["living_sqft"],
            built["building_count"], built["residential_units"], built["land_sqft"],
            built["census_block"]) == (1978, 1995, 1840, 2, 1, 21780,
                                       "120779501001023")  # fmt: skip
    land = parcels["12077-0011N6W00307000"]  # 0 year, a year past the roll, a short block
    assert (land["year_built"], land["effective_year_built"], land["living_sqft"],
            land["building_count"], land["census_block"]) == (None, None, None, 0,
                                                              None)  # fmt: skip
    assert {"ACT_YR_BLT", "TOT_LVG_AREA", "CENSUS_BK"} <= set(FloridaDORNAL.keep)


def test_sdf_groups_rows_of_one_deed() -> None:
    f = fetched(FloridaDORSDF, {"county": "49", "rows": rows_of(SDF_HEAD, SDF_ROWS)})
    out = facts(FloridaDORSDF(), f)
    inst = {r["record_key"]: r for t, r in out if t == "instrument"}
    assert sorted(inst) == ["CLERK 202612345", "OR 301/12", "SALE 100 0011N6W00309000"]
    deed = inst["OR 301/12"]  # a multi-parcel sale: one deed, two parcels
    assert (deed["doc_type"], deed["book_type"], deed["book"], deed["page"]) == (
        "DEED", "OR", "301", "12")  # fmt: skip
    assert deed["instrument_number"] is None and deed["recorded_on"] == date(2025, 6, 1)
    assert (deed["consideration"], deed["amount_source"]) == ("250000.00", "assessor")
    assert deed["doc_type_raw"] == "SALE QUAL 01 IMPROVED"
    links = sorted((r["instrument_uid"], r["parcel_uid"]) for t, r in out
                   if t == "instrument_parcel")  # fmt: skip
    assert [p for u, p in links if u == deed["instrument_uid"]] == [
        "12077-0011N6W00306000", "12077-0011N6W00307000"]  # fmt: skip
    contract = inst["CLERK 202612345"]
    assert (contract["doc_type"], contract["instrument_number"], contract["book"]) == (
        "LAND_CONTRACT", "202612345", None)  # fmt: skip
    bare = inst["SALE 100 0011N6W00309000"]  # no deed reference: the sale alone
    assert bare["consideration"] is None and bare["amount_source"] is None
    assert bare["instrument_number"] == "SALE 100 0011N6W00309000"
    assert not any(t == "party" for t, _ in out)  # the SDF names nobody
    assert sale_key({"OR_BOOK": "1"}) is None  # no parcel


def test_nap_business_accounts() -> None:
    f = fetched(FloridaDORNAP, {"county": "49", "rows": rows_of(NAP_HEAD, NAP_ROWS)})
    out = facts(FloridaDORNAP(), f)
    (biz,) = [r for t, r in out if t == "business"]
    assert (biz["sos_id"], biz["name"], biz["org_form"], biz["valid_from"]) == (
        "FL-DOR-TPP:12077-00001001", "GULF FUEL LP", "LP", date(2026, 1, 1))  # fmt: skip
    addrs = {r["address_id"]: r for t, r in out if t == "address"}
    assert addrs[biz["principal_address_id"]]["line1"] == "10 HWY 20"
    assert addrs[biz["mailing_address_id"]]["city"] == "DALLAS"
    roles = sorted(r["title"] for t, r in out if t == "business_role")
    assert roles == ["FIDUCIARY", "OWNER"]
    parties = {r["raw_name"]: r for t, r in out if t == "party"}
    assert sorted(parties) == ["GULF FUEL LP", "SAM'S GARAGE", "TAX DEPT SERVICES INC"]
    assert addrs[parties["TAX DEPT SERVICES INC"]["address_id"]]["city"] == "TAMPA"
    assert parties["SAM'S GARAGE"]["party_kind"] == "unknown"  # no entity form: no business
    keys = {r["record_key"] for t, r in out if t == "source_record"}
    assert keys == {"00001001", "00001002"}  # an account with no owner name is skipped


def test_normalize_is_independent_of_row_order() -> None:
    for cls, head, rows in ((FloridaDORNAL, NAL_HEAD, NAL_ROWS), (FloridaDORSDF, SDF_HEAD,
                            SDF_ROWS), (FloridaDORNAP, NAP_HEAD, NAP_ROWS)):  # fmt: skip
        fwd = fetched(cls, {"county": "49", "rows": rows_of(head, rows)})
        back = fetched(cls, {"county": "49", "rows": rows_of(head, rows[::-1])})
        key = lambda r: json.dumps(r, sort_keys=True, default=str)  # noqa: E731
        assert sorted(map(key, facts(cls(), fwd))) != []
        a = sorted(key(r) for t, r in facts(cls(), fwd) if t != "source_record")
        b = sorted(key(r) for t, r in facts(cls(), back) if t != "source_record")
        assert a == b, cls.source_id


# --- source rows and health ----------------------------------------------------------------


def test_source_rows_and_registry() -> None:
    assert [c.source_id for c in FL_DOR_ROLLS] == ["fl.dor.nal", "fl.dor.sdf", "fl.dor.nap"]
    for cls in FL_DOR_ROLLS:
        assert by_source_id(cls.source_id) is cls
        row = cls().source_row()
        assert (row["kind"], row["access_method"], row["cost_model"]) == (
            "assessor", "bulk", "free")  # fmt: skip
        assert "robots.txt answers 200" in row["terms_summary"]
        assert "no restrictions on the use of tax rolls" in row["terms_summary"]
    assert FloridaDORSDF.pii_fields == ()  # the SDF holds no names or addresses


def test_health_counts_listed_counties(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nal = csv_zip(tmp_path / "a.zip", "NAL49F202601.csv", NAL_HEAD, NAL_ROWS)
    client, _ = client_for(tmp_path, monkeypatch, {"Liberty 49 Final NAL 2026.zip": nal})
    report = FloridaDORNAL(client).health()
    assert not report.ok and report.rows == 1 and "1 county files listed" in report.detail

    def down(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (503, b"", "")

    broken = DownloadClient(min_interval_s=0, retries=0, transport=down, sleep=lambda s: None)
    assert not FloridaDORNAL(broken).health().ok
