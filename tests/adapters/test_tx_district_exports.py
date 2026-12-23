"""Kaufman and Brazos (PACS export) and Bell (tab-separated export) appraisal district rolls,
on made-up rows in the layouts read live."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.tx import bell_cad, deed_histories, pacs_districts
from tests.adapters.test_tx_cad_rolls import _Fake, _prop, _zip


def _rows(out: list[NormalizedRow], table: str) -> list[dict[str, Any]]:
    return [dict(r.row) for r in out if r.table == table]


KAUFMAN_ZIP = "https://kaufman-cad.org/f/2026-Certified.zip"
KAUFMAN_PAGE = (
    b'<!-- <a href="/f/old.zip">2027 Certified Full Roll Download</a> -->'
    b'<a href="/f/2025.zip">Kaufman CAD 2025 Certified Full Roll Download</a>'
    b'<a href="' + KAUFMAN_ZIP.encode() + b'"><b>Kaufman CAD 2026 Certified Full Roll '
    b'Download</b></a><a href="/f/p.zip">Kaufman CAD 2027 Preliminary Full Roll Export</a>'
)  # fmt: skip


def _kaufman_zip() -> bytes:
    def rec(pid: str, name: str, **kw: str) -> bytes:
        base = {"prop_id": pid.zfill(12), "prop_type_cd": "R", "prop_val_yr": "02026",
                "name": name, "addr2": "1 MAIN ST", "city": "TERRELL", "state": "TX",
                "zip": "75160", "confidential": "F", "market": "00000000300000",
                "hs_exempt": "F", "land_state_cd": "A1"}  # fmt: skip
        return _prop(**{**base, **kw})[:9714]

    info = [
        rec("1", "TESTOWNER ONE", deed_dt="03142016", deed_num="4713", deed_book="4994",
            deed_page="599"),
        rec("2", "TESTOWNER TWO", deed_dt="10311996", deed_num="0", deed_book="1232",
            deed_page="481"),
        rec("3", "TESTOWNER THREE", deed_dt="01022020", deed_num="2020000001",
            deed_book="2020000001", deed_page="1"),
        rec("4", "TESTOWNER FOUR", deed_dt="01022020", deed_num="SEE COMMENT",
            deed_book="8488 17362", deed_page="192 206"),
        rec("5", "", confidential="T", deed_dt="10182826", deed_num="77"),  # a mistyped year
    ]  # fmt: skip
    return _zip({"2026-07-17_01_APPRAISAL_INFO.TXT": b"\r\n".join(info) + b"\r\n",
                 "2026-07-17_01_APPRAISAL_HEADER.TXT": b"07/17/2026 10:042026 CERTIFIED",
                 "2026-07-17_00_APPRAISAL_HEADER.TXT": b"07/16/2026 10:04OTHER RUN"})  # fmt: skip


def test_pacs_district_reads_the_newest_certified_export_and_its_deeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cls = pacs_districts.KaufmanCadRoll
    monkeypatch.setattr(cls, "cache_dir", tmp_path)
    a = cls(_Fake({cls.page: KAUFMAN_PAGE}, {KAUFMAN_ZIP: _kaufman_zip()}))  # type: ignore[arg-type]
    fetched = a.fetch(FetchRequest({"slice": "0", "slices": "1"}))
    assert json.loads(fetched.content)["file_date"] == "2026-07-17"
    out = list(a.normalize(fetched))
    assert len(_rows(out, "parcel")) == 5
    assert len(_rows(out, "party")) == 4  # the withheld owner is not named
    deeds = {(r["instrument_number"], r["book"], r["page"], str(r["recorded_on"]))
             for r in _rows(out, "instrument")}  # fmt: skip
    assert deeds == {
        ("4713", "4994", "599", "2016-03-14"),
        (None, "1232", "481", "1996-10-31"),  # '0' is no deed number
        ("2020000001", None, None, "2020-01-02"),  # the volume repeats the number
    }  # 'SEE COMMENT' and two volumes in one field are no reference


def test_every_pacs_district_finds_its_link_text() -> None:
    texts = {"tx.kaufman.cad_roll": "Kaufman CAD 2026 Certified Full Roll Download",
             "tx.brazos.cad_roll": "Download 2026 Certified Data"}  # fmt: skip
    by_file = {"tx.cameron.cad_roll": ("/2026/cameron-2026-certified-appraisal-export-20260723.zip",
                                       "/2026/cameron-2026-certified-appraisal-export-20260701.zip",
                                       "/2026/cameron-2026-GCC-certified-export-20260729.zip"),
               "tx.jefferson.cad_roll": ("/12/SUPL_GRP_2026_13_PUBLIC.zip",
                                         "/12/SUPL_GRP_2026_05_PUBLIC.zip",
                                         "/12/SUPL_GRP_2025_31_PUBLIC.zip")}  # fmt: skip
    rolls = {c.source_id: c for c in pacs_districts.PACS_ROLLS}
    assert set(rolls) == set(texts) | set(by_file)
    for sid, hrefs in by_file.items():
        page = "".join(f'<a href="{h}">Download</a>' for h in reversed(hrefs))
        assert pacs_districts.newest_export(page, "https://x.org/d/", rolls[sid].title) == (
            "https://x.org" + hrefs[0])  # fmt: skip
    for c in (rolls[s] for s in texts):
        page = f'<a class="x" href="a.zip">{texts[c.source_id]}</a>'
        assert pacs_districts.newest_export(page, "https://x.org/d/", c.title) == (
            "https://x.org/d/a.zip")  # fmt: skip


# -- Bell -------------------------------------------------------------------------------------

BELL_ZIP = "https://bellcad.org/wp-content/uploads/2026/12/2026-Bell-County-Certified-Export-3.zip"
BELL_PAGE = f'<a href="{BELL_ZIP}">2026 Bell County Certified Export</a>'.encode()


def _tab(cols: tuple[str, ...], rows: list[dict[str, str]]) -> bytes:
    lines = ["\t".join(cols), *("\t".join(r.get(c, "") for c in cols) for r in rows)]
    return ("\r\n".join(lines) + "\r\n").encode("cp1252")


def _bell_zip() -> bytes:
    nal = {"NAME": '"TESTOWNER, NEW"', "MAIL ADDRESS LINE 1": "1 MAIN ST", "MAIL CITY": "TEMPLE",
           "MAIL STATE": "TX", "MAIL ZIP": "76501", "SITUS STREET NUM": "5",
           "SITUS STREET NAME": "OAK", "SITUS STREET SFX": "ST", "SITUS CITY": "TEMPLE",
           "PARCEL USE CD": "A1", "LAND MKT VALUE": "20000", "TOTAL BUILDING VALUE": "80000",
           "MKT VAL": "100000", "ASSESSED VALUE": "90000"}  # fmt: skip
    cols = (*bell_cad.NAL_COLUMNS, "")
    body = _tab(cols, [
        {**nal, "PARCEL ID": "10", "RECD DATE": "08/04/2021", "INSTRUMENT NUM": "202100050148"},
        {**nal, "PARCEL ID": "11", "RECD DATE": "04/20/2626", "INSTRUMENT NUM": "202600000001"},
    ]) + b"12\tbroken line\r\n"  # fmt: skip
    old, new = '"TESTOWNER, OLD"', '"TESTOWNER, NEW"'
    sales = [
        # rounded number, filled from the roll, with the clerk's recording date
        {"parcel_id": "10", "instr_cd": "1", "sale_date": "8/2/2021", "instr_num": "2.021E+11",
         "grantee": new, "grantor": old},
        # rounded number of another year: left empty
        {"parcel_id": "10", "instr_cd": "7", "sale_date": "5/1/2018", "instr_num": "2.018E+11",
         "grantee": old, "grantor": "TESTBANK NA"},
        # same name on both sides
        {"parcel_id": "11", "instr_cd": "4", "sale_date": "12/30/2020",
         "instr_num": "2021002920", "grantee": new, "grantor": new},
        {"parcel_id": "11", "instr_cd": "1", "sale_date": "1/1/2010", "or_book": "4138",
         "or_page": "155", "grantee": new, "grantor": old},  # before the window
        {"parcel_id": "11", "instr_cd": "1", "sale_date": "1/1/2062", "grantee": new,
         "grantor": old},  # a mistyped year
    ]  # fmt: skip
    exempt = [{"parcel_id": "10", "EXEMPT CD": "HS"}, {"parcel_id": "11", "EXEMPT CD": "SO"}]
    return _zip({"ExternalNal.tab": body, "ExternalSale.tab": _tab(bell_cad.SALE_COLUMNS, sales),
                 "ExternalExemptions.tab": _tab(("parcel_id", "EXEMPT CD"), exempt)})  # fmt: skip


def _bell(cls: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[NormalizedRow]:
    monkeypatch.setattr(cls, "cache_dir", tmp_path)
    a = cls(_Fake({bell_cad.PAGE: BELL_PAGE}, {BELL_ZIP: _bell_zip()}))
    return list(a.normalize(a.fetch(FetchRequest({"slice": "0", "slices": "1"}))))


def test_bell_roll(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = _bell(bell_cad.BellCadRoll, tmp_path, monkeypatch)
    assert [r["parcel_uid"] for r in _rows(out, "parcel")] == ["48027-10", "48027-11"]
    assess = {r["parcel_uid"]: r for r in _rows(out, "parcel_assessment")}
    assert (assess["48027-10"]["homestead"], assess["48027-11"]["homestead"]) == (True, False)
    assert str(assess["48027-10"]["appraised_total"]) == "100000"
    assert assess["48027-10"]["tax_year"] == 2026
    (deed,) = _rows(out, "instrument")
    assert (deed["instrument_number"], str(deed["recorded_on"])) == ("202100050148", "2021-08-04")


def test_bell_sales(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = _bell(bell_cad.BellSales, tmp_path, monkeypatch)
    inst = {str(r["executed_on"]): r for r in _rows(out, "instrument")}
    assert sorted(inst) == ["2018-05-01", "2020-12-30", "2021-08-02"]
    a = inst["2021-08-02"]
    assert (a["doc_type"], a["instrument_number"], str(a["recorded_on"])) == (
        "DEED", "202100050148", "2021-08-04")  # fmt: skip
    assert inst["2018-05-01"]["instrument_number"] == "CAD transfer 10 2018-05-01"
    assert inst["2020-12-30"]["doc_type"] == "OTHER"  # no change of name
    names = {p["party_id"]: p["raw_name"] for p in _rows(out, "party")}
    roles = {(r["role"], names[r["party_id"]]) for r in _rows(out, "instrument_party")
             if r["instrument_uid"] == a["instrument_uid"]}  # fmt: skip
    assert roles == {("grantor", "TESTOWNER, OLD"), ("grantee", "TESTOWNER, NEW")}


def test_full_number_never_rebuilds_a_rounded_number() -> None:
    assert bell_cad.full_number("2021050148", "") == "2021050148"
    assert bell_cad.full_number("2.014E+11", "201400036036") == "201400036036"
    assert bell_cad.full_number("2.014E+11", "201500036036") is None
    assert bell_cad.full_number("2.014E+11", "") is None
    assert bell_cad.full_number("0", "") is None


# -- deed histories ---------------------------------------------------------------------------


def _history(cls: Any, page: bytes, url: str, body: bytes, tmp_path: Path,
             monkeypatch: pytest.MonkeyPatch) -> list[NormalizedRow]:  # fmt: skip
    monkeypatch.setattr(cls, "cache_dir", tmp_path)
    a = cls(_Fake({cls.page: page}, {url: body}))
    return list(a.normalize(a.fetch(FetchRequest({"slice": "0", "slices": "1"}))))


def _named(out: list[NormalizedRow]) -> dict[str, set[tuple[str, str]]]:
    names = {p["party_id"]: p["raw_name"] for p in _rows(out, "party")}
    roles: dict[str, set[tuple[str, str]]] = {}
    for r in _rows(out, "instrument_party"):
        roles.setdefault(r["instrument_uid"], set()).add((r["role"], names[r["party_id"]]))
    return roles


def test_fort_bend_deeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    head = ("RecordType,PropertyID,QuickRefID,PropertyNumber,DeedDate,InstrumentNumber,Book,"
            "Page,PrevOwnerName,InstrumentType,DeedType")  # fmt: skip
    row = "6,1,R10,9-9,{},{},,,{},{},RA"
    lines = [
        head,
        row.format("5/31/2019 12:00:00 AM", "2019059987", '"TESTOWNER, ONE"', "DGWVL"),
        row.format("5/31/2019 12:00:00 AM", "2019059987", '"TESTOWNER, ONE"', "DGWVL"),
        row.format("1/2/2020 12:00:00 AM", "PB20-CPR-000001", '"TESTOWNER, TWO"', "PB"),
        row.format("1/2/2020 12:00:00 AM", "Slide 20200001", "TEST HOMES LLC", "P"),
        row.format("8/12/2003 12:00:00 AM", "2003000001", '"TESTOWNER, OLD"', "DW"),
        row.format("", "", '"TESTOWNER, OLD"', "Conv"),
        row.format("1/2/2047 12:00:00 AM", "2047000001", '"TESTOWNER, OLD"', "DW"),
    ]
    inner = _zip({"Property Data - Sales/PropertyDataExport1.txt":
                  b"\xef\xbb\xbf" + "\r\n".join(lines).encode()})  # fmt: skip
    base = "https://www.fbcad.org/wp-content/uploads/"
    new = base + "2026/12/December-2026-Property-Data-Export.zip"
    page = (f'<a href="{base}2026/06/6-02-2026-Property-Data-Export.zip">Download</a>'
            f'<a href="{new}">Download</a>').encode()  # fmt: skip
    out = _history(deed_histories.FortBendDeeds, page, new,
                   _zip({"Property Data - Sales.zip": inner}), tmp_path, monkeypatch)  # fmt: skip
    inst = {r["instrument_number"]: r for r in _rows(out, "instrument")}
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "2019059987": "DEED", "PB20-CPR-000001": "OTHER"}  # fmt: skip
    deed = inst["2019059987"]
    assert str(deed["executed_on"]) == str(deed["recorded_on"]) == "2019-05-31"
    assert _named(out)[deed["instrument_uid"]] == {("grantor", "TESTOWNER, ONE")}
    assert {r["parcel_uid"] for r in _rows(out, "instrument_parcel")} == {"48157-R10"}


def test_brazoria_sales(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def line(**f: str) -> str:
        v = [""] * 55
        for k, x in f.items():
            v[int(k[1:])] = x
        return "|".join(v)

    base = {"f0": "100001", "f3": "TESTOWNER NEW", "f4": "TESTOWNER OLD", "f5": "DV"}
    lines = [
        line(**base, f6="2022", f7="04/26/2022", f8="027064", f10="05/03/2022", f15="440000"),
        line(**{**base, "f5": "OT"}, f6="\0", f7="12/08/2016", f8="\0", f10="12/14/2016"),
        line(**base, f6="01", f7="04/26/2001", f8="027064", f10="05/03/2001"),
        "broken|line",
    ]
    url = "https://brazoriacad.org/wp-content/uploads/2026/11/ProTax_November_2026.zip"
    member = deed_histories.BrazoriaSales.member
    page = f'<a href="{url}">ProTax Export</a>'.encode()
    body = _zip({member: "\r\n".join(lines).encode()})
    out = _history(deed_histories.BrazoriaSales, page, url, body, tmp_path, monkeypatch)
    inst = {r["doc_type"]: r for r in _rows(out, "instrument")}
    assert sorted(inst) == ["DEED", "OTHER"]
    deed = inst["DEED"]
    assert (deed["book"], deed["page"], str(deed["executed_on"]), str(deed["recorded_on"])) == (
        "2022", "027064", "2022-04-26", "2022-05-03")  # fmt: skip
    assert deed["consideration"] is None and inst["OTHER"]["book"] is None
    assert inst["OTHER"]["instrument_number"] == "CAD transfer 100001 2016-12-14"
    assert _named(out)[deed["instrument_uid"]] == {
        ("grantor", "TESTOWNER OLD"), ("grantee", "TESTOWNER NEW")}  # fmt: skip


@pytest.mark.parametrize("cls", [bell_cad.BellSales, deed_histories.BrazoriaSales])
def test_transfers_fit_the_schema(cls: Any) -> None:
    """Every instrument needs a number, or a volume and a page (the lake's CHECK)."""
    t = {"account": "10", "code": "1", "sold": "2020-01-02", "signed": "2020-01-02",
         "recorded": "", "number": "", "book": "", "page": "", "grantor": "TESTOWNER A",
         "grantee": "TESTOWNER B"}  # fmt: skip
    rows = [{"account": "10", "transfers": [t, {**t, "book": "2020", "page": "1"}]}]
    at = datetime(2026, 12, 23, tzinfo=UTC)
    body = json.dumps({"rows": rows}).encode()
    f = Fetched(cls.source_id, "u", at, 200, body, "application/json")
    for r in _rows(list(cls(_Fake({}, {})).normalize(f)), "instrument"):
        assert r["instrument_number"] or (r["book"] and r["page"])
