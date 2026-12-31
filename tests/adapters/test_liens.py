"""Socrata judgment and lien sources: config checks, partitions, instrument rows."""

from __future__ import annotations

import io
import json
import urllib.parse
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import InvalidOperation
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity.adapters import liens
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.deeds import all_deed_adapters
from equity.adapters.liens import (
    LienConfigError,
    all_lien_adapters,
    csv_table,
    lien_adapter_for,
    load_lien_config,
    nyc_bbl,
    pdf_block_rows,
    same_header_tables,
    us_short_date,
    xml_table,
)
from equity.adapters.pdf_lists import pdf_rows
from equity.adapters.pdf_table import Text
from equity.ingest import load_fetched
from equity.schema.migrate import migrate

AT = datetime(2026, 11, 21, tzinfo=UTC)


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.liens", "state": "NY", "portal": "https://p.test",
        "dataset": "abcd-1234", "date_field": "docketed", "uid": "ticket",
        "doc_type": "JUDGMENT_LIEN", "doc_type_raw": "test judgment", "amount": "due",
        "released_on": "satisfied",
        "parties": [
            {"role": "debtor", "name": ["first", "last"],
             "address": {"line1": ["house", "street"], "city": "city", "state_const": "NY",
                         "zip": "zip"}},
            {"role": "creditor", "const": "NYC DOF"},
        ],
        "parcel": {"kind": "nyc_bbl", "borough": "boro", "block": "block", "lot": "lot"},
        "terms": {"summary": "s", "checked_on": "2026-11-21", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "z.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"partition": "week"}, "partition"),
        ({"parcel": {"kind": "gps"}}, "unknown parcel kind"),
        ({"parcel": None}, "needs parcel or county_fips"),
        ({"facts": {"balance": "due"}}, "unknown facts"),
    ],
)
def test_config_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(LienConfigError, match=message):
        load_lien_config(_cfg(tmp_path, **over))
    bad = tmp_path / "bad.yaml"
    bad.write_text("source_id: x\n")
    with pytest.raises(LienConfigError, match="missing"):
        load_lien_config(bad)


def test_nyc_bbl() -> None:
    assert nyc_bbl("QUEENS", "01737", "0039") == "4017370039"
    assert nyc_bbl("1", 12, 3) == "1000120003"
    assert nyc_bbl("JERSEY", 1, 1) is None
    assert nyc_bbl("BRONX", "", "3") is None
    assert nyc_bbl("BRONX", 0, 3) is None


def test_partitions_and_where(tmp_path: Path) -> None:
    a = lien_adapter_for(load_lien_config(_cfg(tmp_path, first_year=2025, partition="month")))()
    plan = list(a.partitions())
    assert plan[0] == {"from": "2025-01-01", "to": "2025-02-01"}
    assert {"from": "2025-12-01", "to": "2026-01-01"} in plan
    yearly = lien_adapter_for(load_lien_config(_cfg(tmp_path, first_year=2025, where="x>0")))()
    assert next(iter(yearly.partitions())) == {"from": "2025-01-01", "to": "2026-01-01"}
    window = "docketed >= '2025-01-01T00:00:00' AND docketed < '2026-01-01T00:00:00'"
    assert yearly.where({"from": "2025-01-01", "to": "2026-01-01"}) == f"(x>0) AND {window}"
    assert yearly.where({}) == "(x>0)"


def test_rows_become_instruments_parties_parcels_and_releases(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    assert cls.pii_fields == ("first", "house", "last", "street")
    rows = [
        {"ticket": "T1", "docketed": "2026-01-05T00:00:00.000", "due": "1,250.50",
         "satisfied": "2026-03-01T00:00:00.000", "first": "ANN", "last": "LEE",
         "house": "12", "street": "MAIN ST", "city": "Bronx", "zip": "10451-1234",
         "boro": "BRONX", "block": "2345", "lot": "17"},
        {"ticket": "T2", "docketed": "2026-02-01T00:00:00.000", "due": "x", "last": "ACME LLC",
         "boro": "", "block": "", "lot": ""},
        {"ticket": "T3", "docketed": None, "last": "NO DATE"},
        {"ticket": "", "docketed": "2026-02-01T00:00:00.000", "last": "NO KEY"},
    ]  # fmt: skip
    body = json.dumps({"dataset": "abcd-1234", "where": "1=1", "rows": rows}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert set(inst) == {"T1", "T1-SAT", "T2"}  # T3 has no date, the fourth no key
    assert inst["T1"]["principal_amount"] == pytest.approx(1250.50)
    assert inst["T1"]["doc_type"] == "JUDGMENT_LIEN" and inst["T1"]["jurisdiction"] == "36005"
    assert inst["T2"]["principal_amount"] is None and inst["T2"]["jurisdiction"] == "NY"
    assert inst["T1-SAT"]["doc_type"] == "RELEASE"
    refs = [r for t, r in out if t == "instrument_ref"]
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in refs] == [
        (inst["T1-SAT"]["instrument_uid"], inst["T1"]["instrument_uid"], "releases")]  # fmt: skip
    parcels = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert parcels == ["36005-6001002023450017"]
    roles = sorted((r["instrument_uid"] == inst["T1"]["instrument_uid"], r["role"])
                   for t, r in out if t == "instrument_party")  # fmt: skip
    assert roles == [(False, "creditor"), (False, "debtor"), (True, "creditor"), (True, "debtor")]
    names = {r["raw_name"] for t, r in out if t == "party"}
    assert names == {"ANN LEE", "ACME LLC", "NYC DOF"}
    addr = next(r for t, r in out if t == "address")
    assert (addr["line1"], addr["state"], addr["zip5"]) == ("12 MAIN ST", "NY", "10451")


def test_pin_parcels_use_the_county(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel={"kind": "pin", "field": "pin", "county_fips": "42003"},
               released_on=None)  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    body = json.dumps({"rows": [{"ticket": "L1", "docketed": "2024-05-01T00:00:00",
                                 "pin": "0001-A-00100", "last": "X"}]}).encode()  # fmt: skip
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    (puid,) = [r["parcel_uid"] for t, r in out if t == "instrument_parcel"]
    assert puid.startswith("42003-")
    assert not [r for t, r in out if t == "instrument_ref"]


def test_real_lien_configs_load() -> None:
    ids = {a.source_id for a in all_lien_adapters()}
    assert "ny.nyc.oath.judgments" in ids


def test_zip_must_be_five_ascii_digits(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    rows = [
        {
            "ticket": "Z",
            "docketed": "2026-01-05T00:00:00",
            "last": "X",
            "house": "1",
            "street": "A ST",
            "zip": "\uff11\uff10\uff14\uff15\uff11",  # fullwidth "10451"
        }
    ]  # fullwidth digits pass str.isdigit()
    body = json.dumps({"rows": rows}).encode()
    out = [r.row for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
           if r.table == "address"]  # fmt: skip
    assert [a["zip5"] for a in out] == [None]


def test_separators_are_skipped_and_county_comes_from_its_name(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel=None, county_fips="36001", county_name_field="county",
               skip_names=["AND/OR"],
               parties=[{"role": "debtor", "name": "n1"}, {"role": "debtor", "name": "n2"},
                        {"role": "debtor", "name": "n3"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {
            "ticket": "W1",
            "docketed": "2026-01-05T00:00:00",
            "n1": "ANN LEE",
            "n2": "AND/OR",
            "n3": "BOB LEE",
            "county": "PUTNAM",
        },
        {"ticket": "W2", "docketed": "2026-01-05T00:00:00", "n1": "C", "county": "NOWHERE"},
    ]
    body = json.dumps({"rows": rows}).encode()
    out = [
        (r.table, r.row) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    ]
    names = sorted(r["raw_name"] for t, r in out if t == "party")
    assert names == ["ANN LEE", "BOB LEE", "C"]
    seqs = sorted(r["seq"] for t, r in out if t == "instrument_party")
    assert seqs == [1, 1, 2]
    juris = {r["instrument_number"]: r["jurisdiction"] for t, r in out if t == "instrument"}
    assert juris == {"W1": "36079", "W2": "36001"}  # Putnam; unknown name -> fallback


def test_ckan_sources_page_by_sql_and_mark_satisfied(tmp_path: Path) -> None:
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    calls: list[str] = []

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        calls.append(url)
        recs = [{"_id": 1, "dtd": "DTD-1", "filing_date": "2020-02-03", "amount": 10.5,
                 "pin": "0001A00100000000", "satisfied": True, "assignee": "TAX CO",
                 "_full_text": "'tax':1 'co':2"}]  # fmt: skip
        page = recs if len(calls) == 1 else []
        return 200, json.dumps({"success": True, "result": {"records": page}}).encode(), ""

    cfg = _cfg(tmp_path, api="ckan", resource_id="res-1", portal="https://c.test",
               date_field="filing_date", uid="dtd", amount="amount", released_on=None,
               satisfied_flag="satisfied", parcel={"kind": "pin", "field": "pin",
                                                   "county_fips": "42003"},
               parties=[{"role": "creditor", "name": "assignee"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    a = cls(client)
    assert a.where({"from": "2020-01-01", "to": "2021-01-01"}) == (
        "filing_date >= '2020-01-01' AND filing_date < '2021-01-01'")  # fmt: skip
    f = a.fetch(FetchRequest({"from": "2020-01-01", "to": "2021-01-01"}))
    assert len(calls) == 1  # a short page ends the paging
    assert "_full_text" not in json.loads(f.content)["rows"][0]  # CKAN's index of every word
    assert "datastore_search_sql" in calls[0] and "res-1" in calls[0]
    (inst,) = [r.row for r in a.normalize(f) if r.table == "instrument"]
    assert inst["doc_type_raw"].endswith("(satisfied)")
    assert a.source_row()["base_url"] == "https://c.test/datastore/res-1"
    upper = lien_adapter_for(load_lien_config(_cfg(
        tmp_path, api="ckan", resource_id="res-1", portal="https://c.test",
        date_field="SALEDATE", uid="dtd", parcel=None, county_fips="42003")))  # fmt: skip
    assert upper(client).where({"from": "2020-01-01", "to": "2021-01-01"}) == (
        "\"SALEDATE\" >= '2020-01-01' AND \"SALEDATE\" < '2021-01-01'")  # fmt: skip
    cfg = _cfg(tmp_path, api="ckan", resource_id="res-1", portal="https://c.test",
               date_field="filing_date", uid="dtd", amount="amount", released_on=None,
               satisfied_flag="satisfied", parcel={"kind": "pin", "field": "pin",
                                                   "county_fips": "42003"},
               parties=[{"role": "creditor", "name": "assignee"}])  # fmt: skip
    bad = tmp_path / "ck.yaml"
    data = yaml.safe_load(cfg.read_text())
    del data["resource_id"]
    bad.write_text(yaml.safe_dump(data))
    with pytest.raises(LienConfigError, match="resource_id"):
        load_lien_config(bad)


def test_doc_type_can_be_mapped_from_a_field(tmp_path: Path) -> None:
    dt = {"field": "kind", "map": {"IRS": "TAX_LIEN_FEDERAL"}, "default": "OTHER"}
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, doc_type=dt,
                                                  doc_type_raw={"field": "kind"})))  # fmt: skip
    rows = [{"ticket": "A", "docketed": "2026-01-05T00:00:00", "kind": "irs", "last": "X"},
            {"ticket": "B", "docketed": "2026-01-05T00:00:00", "kind": "ODD", "last": "Y"},
            {"ticket": "C", "docketed": "2026-01-05T00:00:00", "last": "Z"}]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    inst = {r.row["instrument_number"]: r.row for r in cls().normalize(
        Fetched(cls.source_id, "x", AT, 200, body, "")) if r.table == "instrument"}  # fmt: skip
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "A": "TAX_LIEN_FEDERAL", "B": "OTHER", "C": "OTHER"}  # fmt: skip
    assert inst["C"]["doc_type_raw"] == "OTHER"  # no raw value: falls back to the mapped type


def test_ten_digit_bbl_and_extra_pii(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel={"kind": "nyc_bbl10", "field": "bbl"}, parties=[],
               extra_pii=["apt"])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls.pii_fields == ("apt",)
    rows = [{"ticket": "E1", "docketed": "2025-03-01T00:00:00", "bbl": "2042840001"},
            {"ticket": "E2", "docketed": "2025-03-01T00:00:00", "bbl": "204284"}]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = [
        (r.table, r.row) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    ]
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "36005-6001002042840001"]  # fmt: skip
    juris = {r["instrument_number"]: r["jurisdiction"] for t, r in out if t == "instrument"}
    # A short bbl names no lot, but its first digit still names the borough (2 = Bronx).
    assert juris == {"E1": "36005", "E2": "36005"}


def test_dashed_bbl_is_stripped_before_it_is_read(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel={"kind": "nyc_bbl10", "field": "bbl", "strip": "-"}, parties=[])
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [{"ticket": "R1", "docketed": "2025-03-01T00:00:00", "bbl": "1-01553-0104"}]
    body = json.dumps({"rows": rows}).encode()
    out = [
        (r.table, r.row) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    ]
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "36061-6201001015530104"]  # fmt: skip


def test_year_number_windows_compare_numbers(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, date_field="tax_year", year_dates=["tax_year"], year_number=True,
               first_year=2024, where="result = 'Decrease'")  # fmt: skip
    a = lien_adapter_for(load_lien_config(cfg))()
    assert next(iter(a.partitions())) == {"from": "2024-01-01", "to": "2025-01-01"}
    assert a.where({"from": "2024-01-01", "to": "2025-01-01"}) == (
        "(result = 'Decrease') AND tax_year >= 2024 AND tax_year < 2025"
    )


def test_rows_sharing_a_uid_are_one_lien(tmp_path: Path) -> None:
    """NY warrants repeat per status change; CT repeats per debtor; foreclosures per lot."""
    cfg = _cfg(tmp_path, parcel={"kind": "pin", "field": "pin", "county_fips": "42003"},
               parties=[{"role": "debtor", "name": "last",
                         "address": {"line1": "street", "zip": "zip"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {"ticket": "W1", "docketed": "2026-01-05T00:00:00", "due": "50", "last": "ANN LEE",
         "pin": "1", "satisfied": None},
        {"ticket": "W1", "docketed": "2026-01-05T00:00:00", "due": "50", "last": "ANN LEE",
         "street": "1 MAIN ST", "zip": "10001", "pin": "2",
         "satisfied": "2026-04-01T00:00:00"},
        {"ticket": "W1", "docketed": "2026-01-05T00:00:00", "last": "BOB LEE", "pin": "2"},
    ]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = [
        (r.table, r.row) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    ]
    inst = [r for t, r in out if t == "instrument"]
    assert sorted(r["doc_type"] for r in inst) == ["JUDGMENT_LIEN", "RELEASE"]
    assert len([1 for t, _ in out if t == "source_record"]) == 1
    assert len([r for t, r in out if t == "instrument_parcel"]) == 2
    parties = {r["raw_name"]: r["address_id"] for t, r in out if t == "party"}
    assert set(parties) == {"ANN LEE", "BOB LEE"}
    assert parties["ANN LEE"] is not None  # the row with an address wins
    again = [
        (r.table, r.row)
        for r in cls().normalize(
            Fetched(cls.source_id, "x", AT, 200, json.dumps({"rows": rows[::-1]}).encode(), "")
        )
    ]
    assert again == out  # row order does not matter


def _xlsx(rows: list[list[str]], *, sheets: list[tuple[str, list[list[str]]]] | None = None,
          date_cells: tuple[str, ...] = ()) -> bytes:  # fmt: skip
    """A minimal but complete workbook: shared strings for text, plain numbers for digits.
    sheets: several named sheets, stored as sheet files in reverse tab order (so a reader
    that opens sheetN.xml by number gets the wrong one); date_cells: cell refs given a date
    number format."""
    import io
    import zipfile
    from xml.sax.saxutils import escape

    tabs = sheets or [("Sheet1", rows)]
    strings: list[str] = []
    bodies = []
    for _name, data in tabs:
        body = []
        for r, row in enumerate(data, start=1):
            cells = []
            for c, val in enumerate(row):
                ref = f"{chr(65 + c)}{r}"
                style = ' s="1"' if ref in date_cells else ""
                # A number cell, as Excel writes one: digits with no leading zero (a code
                # like 010100 is stored as text, or it would lose the zero).
                if val.replace(".", "", 1).isdigit() and not (
                    len(val) > 1 and val[0] == "0" and val[1] != "."
                ):
                    cells.append(f'<c r="{ref}"{style}><v>{val}</v></c>')
                elif val:
                    strings.append(val)
                    cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            body.append(f'<row r="{r}">{"".join(cells)}</row>')
        bodies.append("".join(body))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    n = len(tabs)
    files = {i: n - i for i in range(n)}  # tab i is stored in sheet{n - i}.xml
    sst = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
                'officedocument.spreadsheetml.sheet.main+xml"/></Types>'
            ),
        )
        z.writestr(
            "_rels/.rels",
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>"
            ),
        )
        z.writestr(
            "xl/workbook.xml",
            (
                f'<workbook {ns} xmlns:r="{rel}"><sheets>'
                + "".join(
                    f'<sheet name="{escape(name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
                    for i, (name, _) in enumerate(tabs)
                )
                + "</sheets></workbook>"
            ),
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(
                    f'<Relationship Id="rId{i + 1}" Type="{rel}/worksheet" '
                    f'Target="worksheets/sheet{files[i]}.xml"/>'
                    for i in range(n)
                )
                + f'<Relationship Id="rId{n + 1}" Type="{rel}/sharedStrings" '
                'Target="sharedStrings.xml"/>'
                + f'<Relationship Id="rId{n + 2}" Type="{rel}/styles" Target="styles.xml"/>'
                "</Relationships>"
            ),
        )
        z.writestr(
            "xl/styles.xml",
            (
                f'<styleSheet {ns}><cellXfs count="2"><xf numFmtId="0"/>'
                '<xf numFmtId="14" applyNumberFormat="1"/></cellXfs></styleSheet>'
            ),
        )
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{sst}</sst>")
        for i, body in enumerate(bodies):
            z.writestr(
                f"xl/worksheets/sheet{files[i]}.xml",
                f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>",
            )
    return buf.getvalue()


def test_xlsx_reads_sheets_in_tab_order_and_dates_as_iso() -> None:
    from equity.adapters.liens import excel_date, xlsx_table

    book = _xlsx([], sheets=[("Liens", [["Name", "Filed"], ["Acme LLC", "45478"]]),
                             ("Notes", [["Note"], ["see tab 1"]])],
                 date_cells=("B2",))  # fmt: skip
    # Tab 0 is "Liens" although it is stored in sheet2.xml.
    assert xlsx_table(book, 0) == [["Name", "Filed"], ["Acme LLC", "2024-07-05"]]
    assert xlsx_table(book, 1) == [["Note"], ["see tab 1"]]
    # excel_dates leaves an ISO date as it is, so configs that name the column still work.
    assert excel_date("2024-07-05") == "2024-07-05"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Testowner John F Testowner Mary E", ("Testowner John F", "Testowner Mary E")),
        ("Testowner John F  Jr Testowner Mary", ("Testowner John F Jr", "Testowner Mary")),
        ("Testowner John F", ("Testowner John F", None)),
        ("Testowner Amy M Otherowner Kim A", ("Testowner Amy M Otherowner Kim A", None)),
        ("Testowner John Testowner", ("Testowner John Testowner", None)),
        ("Testowner John Testowner Jr", ("Testowner John Testowner Jr", None)),
        ("Testowner John Testowner Family Trust", ("Testowner John Testowner Family Trust", None)),
        ("Testowner John C/O Testowner Mary", ("Testowner John C/O Testowner Mary", None)),
    ],
)
def test_split_couple(text: str, want: tuple[str, str | None]) -> None:
    from equity.adapters.liens import split_couple

    assert split_couple(text) == want


def test_pdf_blocks_columns_down_joins_a_block_over_a_page_break(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from equity.adapters import liens
    from equity.adapters.pdf_table import Text

    texts = [Text(0, 90, "sale on the 15th", 0), Text(100, 90, "of April, 2026", 0),
             Text(0, 20, "Taxed To:", 0), Text(100, 20, "Taxed To:", 0),
             Text(0, 90, "TESTOWNER A", 1), Text(0, 80, "ID 1", 1),
             Text(100, 90, "TESTOWNER B", 1), Text(100, 80, "ID 2", 1),
             Text(0, 70, "Taxed To:", 1), Text(100, 70, "Taxed To:", 1),
             Text(0, 60, "TESTOWNER C ID 3", 1), Text(100, 60, "TESTOWNER D ID 4", 1)]  # fmt: skip
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: texts)
    spec = {"columns": "Taxed To", "columns_down": True, "start": "^Taxed To", "run_sep": " ",
            "fields": {"who": "To: (.+?) ID", "id": "ID ([0-9])"},
            "doc_fields": {"sale_on": "on the (.+ [0-9]{4})"}}  # fmt: skip
    rows = liens.pdf_block_rows(b"", spec)[1:]
    assert [r[:2] for r in rows] == [["TESTOWNER A", "1"], ["TESTOWNER C", "3"],
                                     ["TESTOWNER B", "2"], ["TESTOWNER D", "4"]]  # fmt: skip
    assert liens.text_date(rows[0][2]) == "2026-04-15"


def test_unwrap_lines_tells_a_wrapped_name_from_a_second_owner() -> None:
    from equity.adapters.liens import unwrap_lines

    assert unwrap_lines("TESTOWNER A // TESTOWNER B", " // ", 28) == "TESTOWNER A // TESTOWNER B"
    assert unwrap_lines("TESTOWNER ANN LIVING // TRUSTEES // TESTOWNER B", " // ", 28) == (
        "TESTOWNER ANN LIVING TRUSTEES // TESTOWNER B"
    )
    assert unwrap_lines("TESTOWNER", " // ", 28) == "TESTOWNER"


def test_pdf_blocks_line_tolerance_keeps_a_raised_stamp_on_its_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from equity.adapters import liens
    from equity.adapters.pdf_table import Text

    texts = [Text(0, 90, "1 TESTOWNER A", 0),
             Text(200, 65, "Redeemed", 0), Text(0, 60, "2 TESTOWNER B", 0)]  # fmt: skip
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: texts)
    spec = {"start": "^[0-9]", "run_sep": " ", "require": ["id"],
            "fields": {"id": "^([0-9])", "mark": "(Redeemed)"}}  # fmt: skip
    assert liens.pdf_block_rows(b"", spec)[1:] == [["1", "Redeemed"], ["2", ""]]  # the wrong one
    rows = liens.pdf_block_rows(b"", {**spec, "line_tolerance": 6.5})[1:]
    assert rows == [["1", ""], ["2", "Redeemed"]]


def test_slash_separates_names_but_not_a_date() -> None:
    import re

    from equity.adapters.liens import SLASH

    assert re.split(SLASH, "TESTOWNER A TR DTD 8/2/21/TESTOWNER B") == [
        "TESTOWNER A TR DTD 8/2/21",
        "TESTOWNER B",
    ]


def test_pdf_pages_follow_the_page_tree() -> None:
    from equity.adapters.pdf_table import _page_order

    page = b"<< /Type /Page /Parent 1 0 R >>"
    objs = {1: b"<< /Type /Pages /Kids [ 9 0 R 5 0 R ] /Count 3 >>",
            5: b"<< /Type /Pages /Parent 1 0 R /Kids [ 3 0 R 4 0 R ] /Count 2 >>",
            2: b"<< /Type /Catalog /Pages 1 0 R >>", 3: page, 4: page, 9: page}  # fmt: skip
    assert _page_order(objs) == [9, 3, 4]  # a linearized file: page 1 has the highest number
    del objs[2]  # no catalog: object order
    assert _page_order(objs) == [3, 4, 9]


def test_pdf_blocks_end_reads_a_name_that_starts_above(monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters import liens
    from equity.adapters.pdf_table import Text

    lines = [(50, "NOTICE 001-1 text above the heading"), (50, "Assessee Name"),
             (50, "TESTOWNER, A. &"), (50, "TESTOWNER, B. 001-1 5.00"),
             (50, "TESTOWNER C 001-2 6.00"), (50, "signed")]  # fmt: skip
    texts = [Text(x, 100.0 - 10 * i, t, 0) for i, (x, t) in enumerate(lines)]
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: texts)
    spec = {"end": "00[0-9]-[0-9] [0-9]", "carry": {"head": "(Assessee Name)"},
            "fields": {"who": "^(.+?) 00", "due": r"([0-9]\.[0-9]{2})$"}}  # fmt: skip
    assert liens.pdf_block_rows(b"", spec) == [
        ["who", "due", "head"],
        ["TESTOWNER, A. & TESTOWNER, B.", "5.00", "Assessee Name"],
        ["TESTOWNER C", "6.00", "Assessee Name"],
    ]
    with pytest.raises(ValueError, match="either start or end"):
        liens.pdf_block_rows(b"", {**spec, "end": None})


def test_xlsx_tabs_reads_one_tab_per_county() -> None:
    from equity.adapters.liens import xlsx_tabs

    head = ["BILL #", "PROPERTY OWNER NAME", "PROPERTY ADDRESS", "MAP #"]
    book = _xlsx([], sheets=[
        ("Adair ", [["Adair County 2025 Bills"], head, ["7", "TESTOWNER A", "0", "1-2"]]),
        ("Hopkins", [["Hopkins County 2025  Bills"], head,
                     ["8", "MAIN ST", "TESTOWNER B (NA)", "M-1"]]),
        ("Hardin", [["Hardin County 2025 Bills"], [*head[:2], "Property Adress and Map"],
                    ["9", "TESTOWNER C", "MAP ID:3-4. Subd:X   5 ELM"],
                    ["10", "TESTOWNER D", "Subd:X   6 ELM"]]),
        ("Boone", [["Boone County 2025 Bills"], head, ["11", "TESTOWNER E", "", ""]]),
        ("Bad", [["Bad 2025 Bills"], ["BILL #", "NAME"], ["1", "TESTOWNER F"]]),
        ("Undated", [["Undated County"], head, ["1", "TESTOWNER G", "", ""]]),
    ])  # fmt: skip
    spec = {
        "field": "county", "header_row": 1, "banner": r"(?P<year>20\d\d) +Bills",
        "only": ["Adair", "Hopkins", "Hardin"],
        "titles": {"bill": "^bill", "owner": "owner", "place": "adress and map",
                   "address": "address$", "parcel": "^map ?#$"},
        "require": ["bill", "owner"], "swap": {"Hopkins": ["owner", "address"]},
        "split": {"Hopkins": {"field": "owner", "pattern": r"(?P<owner>.*?)(?: \(NA\))?"},
                  "Hardin": {"field": "place", "pattern":
                             r"(?:MAP ID:(?P<parcel>\S+?)\. )?Subd:\w+ {2,}(?P<address>.*)"}},
        "blanks": {"address": "0"},
    }  # fmt: skip
    rows = [dict(zip(t[0], r, strict=True)) for t in [xlsx_tabs(book, spec)] for r in t[1:]]
    got = [(r["county"], r["bill"], r["owner"], r["address"], r["parcel"]) for r in rows]
    assert got == [
        ("Adair", "7", "TESTOWNER A", "", "1-2"),
        ("Hopkins", "8", "TESTOWNER B", "MAIN ST", "M-1"),
        ("Hardin", "9", "TESTOWNER C", "5 ELM", "3-4"),
        ("Hardin", "10", "TESTOWNER D", "6 ELM", ""),
    ]
    assert [r["year"] for r in rows] == ["2025"] * 4
    with pytest.raises(LienConfigError, match="no tab 'Clay'"):
        xlsx_tabs(book, {**spec, "only": ["Clay"]})
    with pytest.raises(LienConfigError, match="no column for owner"):
        xlsx_tabs(book, {**spec, "only": ["Bad"]})
    with pytest.raises(LienConfigError, match="title does not match"):
        xlsx_tabs(book, {**spec, "only": ["Undated"]})


def test_xlsx_cell_text() -> None:
    import datetime as dt

    from equity.adapters.liens import _cell_text

    assert _cell_text(9408.12) == "9408.12" and _cell_text(12.0) == "12"
    assert _cell_text(dt.datetime(2024, 7, 5)) == "2024-07-05"  # noqa: DTZ001 - calamine gives naive cell dates
    assert _cell_text(dt.datetime(2024, 7, 5, 9, 30)) == "2024-07-05T09:30:00"  # noqa: DTZ001
    assert _cell_text(dt.date(2024, 7, 5)) == "2024-07-05"
    assert _cell_text(True) == "1" and _cell_text(None) == "" and _cell_text("x") == "x"
    assert _cell_text(dt.timedelta(hours=1)) == "1:00:00"


def test_xlsx_helpers() -> None:
    from equity.adapters.liens import excel_date, split_address, xlsx_rows

    book = _xlsx([["Name of Employer/DBA", "Date Posted", "Owed"],
                  ["Acme LLC", "45478", "12.5"], ["", "", ""], ["Bee Inc", "", "3"]])  # fmt: skip
    assert xlsx_rows(book) == [
        {"name_of_employer_dba": "Acme LLC", "date_posted": "45478", "owed": "12.5"},
        {"name_of_employer_dba": "Bee Inc", "date_posted": "", "owed": "3"}]  # fmt: skip
    assert excel_date("45478") == "2024-07-05"
    assert excel_date("") is None and excel_date("0") is None
    assert split_address("100 Test Road,  Brick, NJ 08723") == {
        "line1": "100 Test Road",
        "city": "Brick",
        "state": "NJ",
        "zip": "08723",
    }
    assert split_address("199 Main St., Suite 202, Woodbridge, NJ 07095-1234")["line1"] == (
        "199 Main St., Suite 202")  # fmt: skip
    assert split_address("PO Box 5, Trenton") == {
        "line1": "PO Box 5, Trenton", "city": None, "state": None, "zip": None}  # fmt: skip


def _client(responses: dict[str, bytes]):  # type: ignore[no-untyped-def]
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        for key, body in responses.items():
            if key in url:
                return 200, body, ""
        return 404, b"", ""

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def test_xlsx_source_reads_one_workbook(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://x.test/list.xlsx", portal=None, dataset=None,
               parcel=None, county_fips="34", released_on=None, date_field="posted",
               excel_dates=["posted"], uid=["employer", "posted"],
               address_split={"field": "address", "prefix": "a_"},
               amount=["wages", "penalty"], satisfied_flag="status",
               satisfied_values=["Wages Paid in Full"],
               parties=[{"role": "debtor", "name": "employer",
                         "address": {"line1": "a_line1", "city": "a_city", "state": "a_state",
                                     "zip": "a_zip"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    book = _xlsx([["Employer", "Address", "Posted", "Wages", "Penalty", "Status"],
                  ["Acme LLC", "1 Main St, Newark, NJ 07102", "45478", "100.105", "20",
                   "Wages Paid in Full"],
                  ["Bee Inc", "", "45479", "7", "", "Wages Still Owed"]])  # fmt: skip
    a = cls(_client({"list.xlsx": book}))
    assert list(a.partitions()) == [{"file": "all"}]
    assert a.source_row()["access_method"] == "bulk"
    out = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"file": "all"})))]
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    acme, bee = inst["Acme LLC-2024-07-05"], inst["Bee Inc-2024-07-06"]
    assert str(acme["principal_amount"]) == "120.10" and acme["doc_type_raw"].endswith(
        "(satisfied)"
    )
    assert str(bee["principal_amount"]) == "7.00" and "satisfied" not in bee["doc_type_raw"]
    addr = next(r for t, r in out if t == "address")
    assert (addr["state"], addr["zip5"]) == ("NJ", "07102")


def test_a_terms_met_status_beside_a_balance_owed_is_not_satisfied(tmp_path: Path) -> None:
    """NYC OATH prints 'All Terms Met' on 257 of 1,618,364 judgments that still show a
    balance due: with satisfied_needs_no_balance only a blank or 0 balance marks it paid."""

    def run(**over: Any) -> dict[str, str]:
        cfg = _cfg(tmp_path, api="xlsx", url="https://x.test/list.xlsx", portal=None,
                   dataset=None, parcel=None, county_fips="36061", released_on=None,
                   date_field="docketed", excel_dates=["docketed"], uid="ticket",
                   amount="balance", satisfied_flag="compliance",
                   satisfied_values=["All Terms Met"],
                   parties=[{"role": "debtor", "name": "name"}], **over)  # fmt: skip
        book = _xlsx([["Ticket", "Docketed", "Balance", "Compliance", "Name"],
                      ["T1", "45478", "0", "All Terms Met", "ACME LLC"],
                      ["T2", "45478", "", "All Terms Met", "BEE INC"],
                      ["T3", "45478", "250", "All Terms Met", "CEE CORP"],
                      ["T4", "45478", "0", "Penalty Due", "DEE CO"]])  # fmt: skip
        a = lien_adapter_for(load_lien_config(cfg))(_client({"list.xlsx": book}))
        return {r.row["instrument_number"]: r.row["doc_type_raw"]
                for r in a.normalize(a.fetch(FetchRequest({"file": "all"})))
                if r.table == "instrument"}  # fmt: skip

    def paid(raws: dict[str, str]) -> list[str]:
        return sorted(k for k, v in raws.items() if v.endswith("(satisfied)"))

    assert paid(run()) == ["T1", "T2", "T3"]  # the status alone, as before
    assert paid(run(satisfied_needs_no_balance=True)) == ["T1", "T2"]


def test_header_names_name_a_column_the_sheet_leaves_blank(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://x.test/list.xlsx", portal=None, dataset=None,
               parcel=None, county_fips="28", released_on=None, header_row=1,
               header_names=["name", "house_no", "street", "due"], date_field="listed",
               as_of={"field": "listed", "after": "as of"}, uid=["name", "street"], amount="due",
               parties=[{"role": "debtor", "name": "name"}])  # fmt: skip
    a = lien_adapter_for(load_lien_config(cfg))(_client({"list.xlsx": _xlsx([
        ["as of 12/31/2023", "", "", ""], ["Name", "Address", "", "DUE"],
        ["Bee Inc", "12", "Oak Rd", "40"]])}))  # fmt: skip
    (row,) = json.loads(a.fetch(FetchRequest({"file": "all"})).content)["rows"]
    assert row == {"name": "Bee Inc", "house_no": "12", "street": "Oak Rd", "due": "40",
                   "listed": "2023-12-31"}  # fmt: skip


def test_headerless_keeps_the_first_row_of_a_sheet_with_no_headings(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://x.test/list.xlsx", portal=None, dataset=None,
               parcel=None, county_fips="46", released_on=None, header_row=0, headerless=True,
               header_names=["name", "due"], date_field="listed", listed_on="listed",
               uid=["name"], amount="due", skip_rows={"name": "^$"},
               parties=[{"role": "debtor", "name": "name"}])  # fmt: skip
    a = lien_adapter_for(load_lien_config(cfg))(_client({"list.xlsx": _xlsx([
        ["Bee Inc", "40"], ["Cee Inc", "50"], ["", "90"]])}))  # fmt: skip
    rows = json.loads(a.fetch(FetchRequest({"file": "all"})).content)["rows"]
    assert [(r["name"], r["due"]) for r in rows] == [("Bee Inc", "40"), ("Cee Inc", "50")]


def test_arcgis_source_windows_by_date(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="arcgis", layer_url="https://g.test/FeatureServer/0", portal=None,
               dataset=None, where="disposition LIKE 'Responsible%'", released_on=None,
               date_field="judgment_date", uid="ticket", order_by=["OBJECTID"],
               parcel={"kind": "pin", "field": "pin", "county_fips": "26163"},
               satisfied_flag="pay", satisfied_values=["PAID IN FULL"])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    feats = {"features": [{"attributes": {"ticket": "T9", "judgment_date": "2025-09-23",
                                          "due": 305, "pay": "PAID IN FULL",
                                          "pin": "13006747.", "last": "X"}}]}  # fmt: skip
    a = cls(_client({"FeatureServer/0/query": json.dumps(feats).encode()}))
    where = a.where({"from": "2025-01-01", "to": "2026-01-01"})
    assert where == ("(disposition LIKE 'Responsible%') AND judgment_date >= DATE '2025-01-01' "
                     "AND judgment_date < DATE '2026-01-01'")  # fmt: skip
    f = a.fetch(FetchRequest({"from": "2025-01-01", "to": "2026-01-01"}))
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    (inst,) = [r for t, r in out if t == "instrument" and r["instrument_number"] == "T9"]
    assert inst["doc_type_raw"].endswith("(satisfied)")
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["26163-13006747."]
    assert a.source_row()["access_method"] == "arcgis"


def test_unknown_api_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(LienConfigError, match="unknown api"):
        load_lien_config(_cfg(tmp_path, api="ftp"))


def test_arcgis_text_dates_compare_as_strings(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="arcgis", layer_url="https://g.test/FeatureServer/1", portal=None,
               dataset=None, date_field="jd", date_is_text=True)  # fmt: skip
    a = lien_adapter_for(load_lien_config(cfg))()
    assert a.where({"from": "2025-01-01", "to": "2026-01-01"}) == (
        "jd >= '2025-01-01' AND jd < '2026-01-01'")  # fmt: skip


def test_captions_split_and_pin_lists_give_every_lot(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, caption_field="title", released_on=None,
               parcel={"kind": "pin", "county_fips": "42125", "field": ["p1", "p2"]},
               parties=[{"role": "creditor", "name": "caption_plaintiff"},
                        {"role": "debtor", "name": "caption_defendant"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {
            "ticket": "S1",
            "docketed": "2024-05-01T00:00:00",
            "title": "BANK NA\r\nvs\r\nANN LEE",
            "p1": "010-022",
            "p2": "010-023",
        },
        {"ticket": "S2", "docketed": "2024-05-01T00:00:00", "title": "no caption", "p1": ""},
    ]
    body = json.dumps({"rows": rows}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    roles = {(r["raw_name"]) for t, r in out if t == "party"}
    assert roles == {"BANK NA", "ANN LEE"}
    assert sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel") == [
        "42125-010-022", "42125-010-023"]  # fmt: skip


def test_arcgis_epoch_dates() -> None:
    from equity.adapters.liens import _date

    assert str(_date(1648771200000)) == "2022-04-01"
    assert _date(True) is None and _date(1e30) is None
    # late 1966 to early 1973 is a short number either side of 1970
    assert str(_date(86400000)) == "1970-01-02" and str(_date(-98726400000)) == "1966-11-15"
    assert _date(0) is None and _date(20240705) is None and _date(-28800000) is None


def test_number_dates_are_yyyymmdd(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://a.test/l.xlsx", portal=None, dataset=None,
               released_on=None, date_field="on", uid="no", amount=None, number_dates=["on"],
               parcel=None,
               county_fips="46083", parties=[{"role": "grantor", "name": "who"}])  # fmt: skip
    book = _xlsx([["No", "On", "Who"], ["1", "20211130", "ROE, JO"], ["2", "2161221", "ROE, JO"]])
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": book})
    assert [str(r["recorded_on"]) for t, r in out if t == "instrument"] == ["2021-11-30"]


def test_party_role_by_doc_type_and_escaped_comma_names(tmp_path: Path) -> None:
    """A whole recorder index: the first side is the borrower or the debtor by document type,
    names are comma lists with '\\\\,' inside a name, and the county's own match is kept."""
    cfg = _cfg(tmp_path, api="xlsx", url="https://a.test/l.xlsx", portal=None, dataset=None,
               released_on=None, date_field="on", uid="no", amount=None,
               doc_type={"field": "type", "default": "OTHER",
                         "map": {"DEED OF TRUST": "DEED_OF_TRUST", "LIEN": "STATUTORY_LIEN"}},
               skip_names=["THE PUBLIC"],
               parties=[{"role": "other", "name": "from", "comma_list": True,
                         "role_by_type": {"DEED_OF_TRUST": "borrower", "STATUTORY_LIEN": "debtor"}},
                        {"role": "other", "name": "to", "comma_list": True,
                         "role_by_type": {"DEED_OF_TRUST": "lender"}}],
               parcel={"kind": "pin", "field": "lot", "county_fips": "53069",
                       "evidence": ["how", "via"]})  # fmt: skip
    loan = ["1", "2020-01-02", "Deed Of Trust", "ROE\\, JO,ROE\\, ANN", "BIG BANK"]
    rows = [["No", "On", "Type", "From", "To", "Lot", "How", "Via"],
            [*loan, "9", "RELATED", "7"], [*loan, "8", "DIRECT", ""],
            ["2", "2020-01-02", "Lien", "DOE LLC", "THE PUBLIC,HOA\\, INC", "9", "DIRECT", ""],
            ["3", "2020-01-02", "Survey", "DOE LLC", "", "9", "LEGAL", ""]]  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": _xlsx(rows)})
    names = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    sides = sorted((r["role"], names[r["party_id"]]) for t, r in out if t == "instrument_party")
    assert sides == [
        ("borrower", "ROE, ANN"),
        ("borrower", "ROE, JO"),
        ("debtor", "DOE LLC"),
        ("lender", "BIG BANK"),
        ("other", "DOE LLC"),
        ("other", "HOA, INC"),
    ]
    links = sorted((r["parcel_uid"], json.dumps(r["evidence"]["row"])) for t, r in out
                   if t == "instrument_parcel")  # fmt: skip
    assert links == [("53069-8", '{"how": "DIRECT"}'), ("53069-9", '{"how": "DIRECT"}'),
                     ("53069-9", '{"how": "LEGAL"}'),
                     ("53069-9", '{"how": "RELATED", "via": "7"}')]  # fmt: skip


def _rows_of(cls: Any, responses: dict[str, bytes]) -> list[tuple[str, dict[str, Any]]]:
    a = cls(_client(responses))
    return [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"file": "all"})))]


def test_xlsx_banner_date_header_row_and_county_alias(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://x.test/w.xlsx", portal=None, dataset=None,
               parcel=None, county_fips="12", state="FL", released_on=None,
               header_row=1, as_of={"field": "listed", "after": "as of"},
               date_field="listed", uid="warrant", amount="owed",
               county_name_field="county", county_aliases={"Dade": "MIAMI-DADE"},
               address_split={"field": "where", "prefix": "a_", "form": "slash"},
               parties=[{"role": "debtor", "name": "owner",
                         "address": {"line1": "a_line1", "city": "a_city", "state": "a_state",
                                     "zip": "a_zip"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    book = _xlsx([["Delinquent Taxpayers as of 11/20/2026"],
                  ["Owner", "Where", "County", "Warrant", "Owed"],
                  ["ACME LLC", "1 MAIN ST / OPA LOCKA FL 33054-64", "DADE", "W1", "5"],
                  ["BEE INC", "2 ELM ST MIAMI, FL. 33101", "NOWHERE", "W2", "6"]])  # fmt: skip
    out = _rows_of(cls, {"w.xlsx": book})
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert {str(r["recorded_on"]) for r in inst.values()} == {"2026-11-20"}
    assert (inst["W1"]["jurisdiction"], inst["W2"]["jurisdiction"]) == ("12086", "12")
    addrs = {r["line1"]: r for t, r in out if t == "address"}
    assert (addrs["1 MAIN ST"]["city"], addrs["1 MAIN ST"]["zip5"]) == ("OPA LOCKA", "33054")
    assert addrs["2 ELM ST MIAMI"]["city"] is None and addrs["2 ELM ST MIAMI"]["zip5"] == "33101"


def test_csv_title_row_above_the_header_dates_every_row(tmp_path: Path) -> None:
    """as_of on a csv: the date printed in the title row, above header_row, is every row's date."""
    cfg = _cfg(tmp_path, api="csv", url="https://f.test/list.csv", portal=None, dataset=None,
               parcel=None, county_fips="51187", state="VA", released_on=None, header_row=1,
               as_of={"field": "listed", "after": "as of"}, date_field="listed",
               uid="account", amount="owed",
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    body = b'"Delinquent list as of 10/07/2026",,\nAccount,Owner,Owed\nA1,DOE JANE,5.00\n'
    inst = [r for t, r in _rows_of(cls, {"list.csv": body}) if t == "instrument"]
    assert [(r["instrument_number"], str(r["recorded_on"])) for r in inst] == [
        ("A1", "2026-10-07")]  # fmt: skip


def test_us_short_date_reads_dots_like_slashes() -> None:
    today = date(2026, 12, 23)
    assert us_short_date("11.30.26", today) == us_short_date("11/30/26", today) == "2026-11-30"
    assert us_short_date("13.30.26", today) is None and us_short_date("1130.26", today) is None


def test_csv_source_with_us_dates_and_city_only_addresses(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="csv", url="https://f.test/list.txt", delimiter="\t",
               portal=None, dataset=None, parcel=None, county_fips="06", state="CA",
               released_on=None, us_dates=["lien"], date_field="lien", uid=["name", "lien"],
               amount="total", user_agent="equity-records/0.1 (test)",
               address_split={"field": "address", "prefix": "a_", "form": "city_state_zip"},
               parties=[{"role": "debtor", "name": "name",
                         "address": {"city": "a_city", "state": "a_state",
                                     "zip": "a_zip"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls().client.user_agent == "equity-records/0.1 (test)"
    text = ("﻿Child?\tName\tAddress\tTotal\tLien\n"
            "-\tTotal\t-\t$9.00\t-\n"
            "\tAnn Lee\tActon, MA 01720\t$1,000.50\t08/20/2025\n"
            "Y\t\t\t\t\n"
            "\tBo Ray\tnowhere\t$2\t13/45/2025\n")  # fmt: skip
    out = _rows_of(cls, {"list.txt": text.encode()})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (str(inst["recorded_on"]), str(inst["principal_amount"])) == ("2025-08-20", "1000.50")
    (addr,) = [r for t, r in out if t == "address"]
    assert (addr["line1"], addr["city"], addr["state"], addr["zip5"]) == (
        None, "ACTON", "MA", "01720")  # fmt: skip
    assert cls().source_row()["access_method"] == "bulk"


def test_zipped_csv_drops_paid_off_rows(tmp_path: Path) -> None:
    import io
    import zipfile

    cfg = _cfg(tmp_path, api="csv", url="https://s.test/DELQ_7.zip", zip_member="delq.CSV",
               positive_amount=True, portal=None, dataset=None, county_fips="39153",
               state="OH", released_on=None, listed_on="listed", date_field="listed",
               uid="parcel", amount="dlq_amount",
               parcel={"kind": "pin", "field": "parcel", "county_fips": "39153"},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "x")
        z.writestr(
            "out/DELQ.csv",
            '"PARCEL","OWNER","DLQ_AMOUNT"\n"0101379","ACME LLC","84.05"\n'
            '"0104925","PAID UP","0.00"\n"0700425","",""\n',
        )
    out = _rows_of(cls, {"DELQ_7.zip": buf.getvalue()})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (inst["instrument_number"], str(inst["principal_amount"])) == ("0101379", "84.05")
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["39153-0101379"]
    bad = _cfg(tmp_path, api="csv", url="https://s.test/DELQ_7.zip", zip_member="nope.csv",
               portal=None, dataset=None, county_fips="39153", state="OH", released_on=None,
               date_field="d")  # fmt: skip
    with pytest.raises(LienConfigError, match=r"nope\.csv not in the zip"):
        _rows_of(lien_adapter_for(load_lien_config(bad)), {"DELQ_7.zip": buf.getvalue()})


def test_zip_member_wildcard_reads_a_dated_spreadsheet(tmp_path: Path) -> None:
    import io
    import zipfile

    cfg = _cfg(tmp_path, api="xlsx", url="https://l.test/Open20261102.zip",
               zip_member="OpenCertificates*.xlsx", portal=None, dataset=None,
               county_fips="12073", state="FL", released_on=None, year_dates=["rollyear"],
               date_field="rollyear", uid=["ceryear", "cernumber"], amount="faceamt",
               parcel={"kind": "pin", "field": "propertynumber", "county_fips": "12073"},
               parties=[{"role": "debtor", "name": "ownername"},
                        {"role": "creditor", "name": "holdername"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    book = _xlsx([["ceryear ", "cernumber ", "rollyear ", "holdername ", "propertynumber ",
                   "ownername ", "faceamt "],
                  ["2025", "3377", "2024", "FIG 25, LLC", "     223516  D0490", "TESTOWNER ANN",
                   "184.75"]])  # fmt: skip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("OpenCertificates20261102.xlsx", book)
    out = _rows_of(cls, {"Open20261102.zip": buf.getvalue()})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (inst["instrument_number"], str(inst["recorded_on"])) == ("2025-3377", "2024-01-01")
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["12073-223516D0490"]
    assert {r["raw_name"] for t, r in out if t == "party"} == {"TESTOWNER ANN", "FIG 25, LLC"}


def test_list_date_stamps_an_annual_list_and_amounts_sum(tmp_path: Path) -> None:
    import datetime as dt

    cfg = _cfg(tmp_path, api="xlsx", url="https://c.test/FY26.xlsx", portal=None, dataset=None,
               county_fips="32003", state="NV", released_on=None, listed_on="listed",
               list_date=dt.date(2026, 5, 6), date_field="listed", uid="parcel",
               amount=["taxes", "pen_int", "cost"],
               parcel={"kind": "pin", "field": "parcel", "county_fips": "32003", "strip": "-"},
               parties=[{"role": "debtor", "name": "name_of_owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    book = _xlsx([["Parcel", "Name of Owner", "Taxes", "Pen/Int", "Cost"],
                  ["128-31-212-019", "ACME L L C", "1282.41", "141.06", "12"]])  # fmt: skip
    out = _rows_of(cls, {"FY26.xlsx": book})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (str(inst["recorded_on"]), str(inst["principal_amount"])) == ("2026-05-06", "1435.47")
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["32003-12831212019"]


def test_join_fields_build_a_parcel_key_from_two_fields(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://a.test/l.xlsx", portal=None, dataset=None,
               county_fips="36001", state="NY", released_on=None, listed_on="listed",
               date_field="listed", uid="swis_sbl",
               join_fields={"swis_sbl": {"fields": ["swis", "sbl"]},
                            "swis_key": {"fields": ["swis", "print_key"], "sep": "-"}},
               parcel={"kind": "pin", "field": ["swis_sbl", "swis_key"], "county_fips": "36001"},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    book = _xlsx([["Swis", "Print Key", "Sbl", "Owner"],
                  ["010100", "65.62-1-79", "06506200010790000000", "Testowner, Bob"],
                  ["010100", "", "06506200010800000000", "Roe, Jo"]])  # fmt: skip
    out = _rows_of(cls, {"l.xlsx": book})
    lots = sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel")
    assert lots == ["36001-010100-65.62-1-79", "36001-01010006506200010790000000",
                    "36001-01010006506200010800000000"]  # fmt: skip


def test_difference_fields_give_the_unpaid_balance(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://a.test/l.xlsx", portal=None, dataset=None,
               released_on=None, listed_on="listed", date_field="listed", uid="bill",
               difference_fields={"balance": ["billed", "paid"]}, amount="balance",
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    book = _xlsx([["Bill", "Billed", "Paid", "Owner"], ["1", "1,888.40", "150.31", "ROE, JO"],
                  ["2", "20.00", "", "ROE, JO"], ["3", "10.00", "12.00", "ROE, JO"]])  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": book})
    # a blank payment is not read as zero, and an overpaid bill is not a debt
    assert sorted(str(r["principal_amount"]) for t, r in out if t == "instrument") == [
        "1738.09", "None", "None"]  # fmt: skip


def test_pin_suffix_is_appended_to_the_parcel_key(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://g.test/l.xlsx", portal=None, dataset=None,
               county_fips="37081", state="NC", released_on=None, listed_on="listed",
               date_field="listed", uid="pin",
               parcel={"kind": "pin", "field": "pin", "county_fips": "37081", "suffix": "-000"},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    book = _xlsx([["Pin", "Owner"], ["8817881859", "STEFANIE PROPERTIES LLC"]])
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": book})
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["37081-8817881859-000"]


def test_pin_rewrite_and_backslash_links(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://f.test/ad.aspx", portal=None, dataset=None,
               county_fips="37067", state="NC", released_on=None, listed_on="listed",
               date_field="listed", uid="pin",
               link_from={"page": "https://f.test/Tax/ad.aspx",
                          "pattern": "assets/documents/([A-Z]-[A-Z])\\.xlsx$", "all": True},
               parcel={"kind": "pin", "field": "pin", "county_fips": "37067",
                       "rewrite": {"pattern": "^(\\d{4}-\\d{2}-\\d{4}\\.\\d{2})\\d$",
                                   "replace": "\\1"}},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    page = b'<a href="assets\\documents\\A-F.xlsx">A - F</a>'
    book = _xlsx([["Pin", "Owner"], ["6835-96-8778.000", "A SMITH PROPERTIES LLC"]])
    cls = lien_adapter_for(load_lien_config(cfg))
    out = _rows_of(cls, {"Tax/ad.aspx": page, "Tax/assets/documents/A-F.xlsx": book})
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "37067-6835-96-8778.00"
    ]


def test_pin_rewrites_in_turn(tmp_path: Path) -> None:
    """A list of rewrites is applied one after another; a blank id stays blank."""
    cfg = _cfg(tmp_path, api="xlsx", url="https://f.test/list.xlsx", portal=None, dataset=None,
               county_fips="01097", state="AL", released_on=None, listed_on="listed",
               date_field="listed", uid="lien",
               parcel={"kind": "pin", "field": "pin", "county_fips": "01097", "strip": " ",
                       "rewrite": [{"pattern": "\\.XXX$|^$", "replace": ".000"},
                                   {"pattern": "X$", "replace": ""}]},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    book = _xlsx([["Lien", "Pin", "Owner"], ["1", "52 01 00 0 022 034.XXX", "A SMITH LLC"],
                  ["2", "29 06 39 0 004 058.01X", "B ROE"], ["3", "", "C DOE"]])  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"list.xlsx": book})
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "01097-5201000022034.000", "01097-2906390004058.01"
    ]  # fmt: skip


def test_broken_words_and_numbers_are_rejoined(monkeypatch: pytest.MonkeyPatch) -> None:
    """Newspaper columns: 'WIL-' over 'LIAMS' is one word, '432-' over '174' keeps its hyphen."""
    lines = ["#TESTOWNER WIL-", "LIAMS 432- ", "174/2025 1 - ", "TOTAL $5.00"]
    monkeypatch.setattr(liens, "_block_lines", lambda *a: [
        [liens.Text(0.0, -float(i), ln, 0)] for i, ln in enumerate(lines)])  # fmt: skip
    spec = {"start": "^#", "join_hyphens": True, "fields": {"all": "(.*)"}}
    assert pdf_block_rows(b"", spec)[1] == ["#TESTOWNER WILLIAMS 432-174/2025 1 - TOTAL $5.00"]


def test_a_stream_block_list_reads_in_drawing_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """A hidden copy drawn 1.5 rows lower does not mix into the rows it lies under."""
    row = [(0.0, "TESTOWNER ONE"), (200.0, "11-1"), (700.0, "$5.00"),
           (0.0, "TESTOWNER TWO"), (200.0, "22-2"), (700.0, "$6.00")]  # fmt: skip
    drawn = [liens.Text(x, 100.0 - 9 * (i // 3) - down, s, 0)
             for down in (0.0, 9.4) for i, (x, s) in enumerate(row)]  # fmt: skip
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: drawn)
    spec = {"stream": True, "end": r"^\$", "fields": {
        "who": {"region": "a", "pattern": "(.+)"}, "pin": {"region": "b", "pattern": "(.+)"}},
        "regions": {"a": [0, 100], "b": [200, 300]}}  # fmt: skip
    want = [["TESTOWNER ONE", "11-1"], ["TESTOWNER TWO", "22-2"]]
    assert pdf_block_rows(b"", spec)[1:] == want * 2


def test_a_list_of_rewrites_pads_a_parcel_id(tmp_path: Path) -> None:
    """Grafton MA prints '81-0-105' for the state layer's '081.0-0000-0105.0'."""
    cfg = load_lien_config(Path("config/liens/ma.grafton.tax_takings.yaml"))
    adapter = lien_adapter_for(cfg)(_client({}))
    uids = [adapter._parcel({"parcel_id": p})[0]
            for p in ("81-0-105", "12-2101-22A", "133-4649-2")]  # fmt: skip
    assert uids == ["25027-110-081.0-0000-0105.0", "25027-110-012.0-2101-0022.A",
                    "25027-110-133.0-4649-0002.0"]  # fmt: skip


def test_pin_rewrites_apply_in_turn(tmp_path: Path) -> None:
    """Mobile AL prints '.XXX' for the layer's '.000' and '.01X' for its '.01'."""
    cfg = _cfg(tmp_path, api="xlsx", url="https://f.test/l.xlsx", portal=None, dataset=None,
               county_fips="01097", state="AL", released_on=None, listed_on="listed",
               date_field="listed", uid="pin",
               parcel={"kind": "pin", "field": "pin", "county_fips": "01097",
                       "rewrite": [{"pattern": "\\.XXX$", "replace": ".000"},
                                   {"pattern": "X$", "replace": ""}]},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    book = _xlsx([["Pin", "Owner"], ["0208280000002.XXX", "A SMITH PROPERTIES LLC"],
                  ["0208280000002.01X", "B JONES PROPERTIES LLC"]])  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": book})
    assert sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel") == [
        "01097-0208280000002.000",
        "01097-0208280000002.01",
    ]


def test_pin_rewrite_steps_run_in_order(tmp_path: Path) -> None:
    steps = [
        {"pattern": "^(\\d\\d)(?=\\D)", "replace": "0\\1"},
        {"pattern": "_(\\d)\\.", "replace": "_00\\1."},
        {"pattern": "^(\\w+)_(\\w)_(\\d+)\\.(\\d+)$", "replace": "018\\1\\2\\3\\4"},
    ]
    cfg = _cfg(tmp_path, api="xlsx", url="https://f.test/l.xlsx", portal=None, dataset=None,
               county_fips="47035", state="TN", released_on=None, listed_on="listed",
               date_field="listed", uid="pin",
               parcel={"kind": "pin", "field": "pin", "county_fips": "47035", "rewrite": steps},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    book = _xlsx([["Pin", "Owner"], ["77M_L_6.00", "A SMITH PROPERTIES LLC"]])
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"l.xlsx": book})
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == ["47035-018077ML00600"]


def test_links_resolve_against_the_page_base_href(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="xlsx", url="https://c.test/p/d/index.php", portal=None,
               dataset=None, county_fips="13067", state="GA", released_on=None,
               listed_on="listed", date_field="listed", uid="parcel",
               link_from={"page": "https://c.test/p/d/index.php",
                          "pattern": "List [0-9.]+\\.xlsx$"},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    page = b'<base href="https://c.test/" /><a href="Delinquent List 11.09.2026.xlsx">List</a>'
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls(_client({"index.php": page})).file_url() == (
        "https://c.test/Delinquent%20List%2011.09.2026.xlsx"
    )


HTML_PAGE = b"""<html><head><script>var x = "<table><tr><td>zqx</td></tr></table>";</script>
<style>td {}</style></head><body><p>Delinquent Taxpayers (Updated November 16, 2026)</p>
<table><tr><td>layout</td></tr></table>
<table><thead><tr><th><strong>Name</strong></th><th>Last Known Address</th><th>County</th>
<th>Balance</th></tr></thead><tbody>
<tr><td><div>LEE, ANN &amp; BO</div></td><td>1 A<br>ST</td><td>DOUGLAS</td>
<td>$20,252.64</td></tr>
<tr><td>RAY, BO</td><td>2 B ST</td><td>OUT OF STATE</td><td>$1.00</td></tr>
</tbody></table></body></html>"""


def test_html_table_source_takes_the_page_date(tmp_path: Path) -> None:
    from equity.adapters.liens import html_tables

    tables, text = html_tables(HTML_PAGE)
    assert len(tables) == 2 and "zqx" not in text and tables[1][1][1] == "1 A ST"
    cfg = _cfg(tmp_path, api="html", url="https://n.test/list", table=1, portal=None,
               dataset=None, parcel=None, county_fips="31", state="NE", released_on=None,
               as_of={"field": "listed", "after": "Updated"}, date_field="listed",
               uid=["name", "county"], amount="balance", county_name_field="county",
               parties=[{"role": "debtor", "name": "name",
                         "address": {"line1": "last_known_address"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    out = _rows_of(cls, {"n.test/list": HTML_PAGE})
    inst = sorted((r for t, r in out if t == "instrument"), key=lambda r: r["instrument_number"])
    assert [(r["jurisdiction"], str(r["recorded_on"])) for r in inst] == [
        ("31055", "2026-11-16"), ("31", "2026-11-16")]  # fmt: skip
    assert {r["raw_name"] for t, r in out if t == "party"} == {"LEE, ANN & BO", "RAY, BO"}
    assert cls().source_row()["access_method"] == "html"
    missing = _cfg(tmp_path, api="html", url="https://n.test/list", table=5, portal=None,
                   dataset=None, parcel=None, county_fips="31", date_field="d",
                   released_on=None)  # fmt: skip
    assert _rows_of(lien_adapter_for(load_lien_config(missing)), {"n.test/list": HTML_PAGE}) == []


def test_text_dates() -> None:
    from equity.adapters.liens import split_address, text_date, us_date

    assert text_date("List is current as of Wednesday, October 7, 2026", "as of") == "2026-10-07"
    assert text_date("22 December 2026 Page 1 of 10") == "2026-12-22"
    assert text_date("as of 05/05/2026 (was June 1, 2020)", "AS OF") == "2026-05-05"
    assert text_date("June 1, 2020 then 05/05/2026") == "2020-06-01"
    assert text_date("May 14,2021") == "2021-05-14" == text_date("May 14 2021")
    assert text_date("May 142021") is None  # day and year must be apart
    assert text_date("SALE OF SEPTEMBER 10-11, 2026", "sale of") == "2026-09-11"  # last day
    assert text_date("Sept. 30 - 31, 2026") is None  # the last day must be a real date
    assert text_date("no marker here", "as of") is None
    assert text_date("as of soon", "as of") is None
    assert text_date("as of 02/30/2026", "as of") is None
    assert text_date(None) is None
    assert us_date("8/2/2025") == "2025-08-02" and us_date("-") is None and us_date(None) is None
    assert us_date("12/04/2026 10:00 AM") == "2026-12-04" == us_date("12/4/2026 23:30")
    assert us_date("12/04/2026 or later") is None
    assert split_address("1 A ST / NOWHERE", "slash")["line1"] == "1 A ST / NOWHERE"
    assert split_address(", MA 01720", "city_state_zip")["line1"] == ", MA 01720"
    assert split_address("Acton MA 01720", "city_state_zip")["city"] is None


def test_link_from_finds_the_current_file(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/old.csv", portal=None, dataset=None,
               parcel=None, county_fips="10", released_on=None, date_field="d", uid="n",
               link_from={"page": "https://d.test/list/", "pattern": r"List_\w+\.csv$"},
               parties=[{"role": "debtor", "name": "n"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    page = b"<a href=\"/x.pdf\">x</a> <A HREF='files/List_Oct_2026.csv'>now</A>"
    a = cls(_client({"List_Oct_2026.csv": b"n,d\nAcme,2026-09-30\n", "d.test/list/": page}))
    assert a.file_url() == "https://d.test/list/files/List_Oct_2026.csv"
    f = a.fetch(FetchRequest({"file": "all"}))
    assert f.request.endswith("List_Oct_2026.csv") and json.loads(f.content)["rows"][0]["n"] == (
        "Acme")  # fmt: skip
    with pytest.raises(LienConfigError, match="no link"):
        cls(_client({"d.test/list/": b"<a href='a.pdf'>"})).file_url()
    with pytest.raises(LienConfigError, match="HTTP 404"):
        cls(_client({})).file_url()


def test_month_period_reads_a_month_as_its_first_day() -> None:
    from equity.adapters import liens

    for text in ("December 2026", "Dec 2026", "Dec-26", " Dec. 2026 "):
        assert str(liens.month_period(text)) == "2026-12-01"
    for text in ("Dec-1926", "Dec 5, 2026", "26-Dec", ""):
        assert liens.month_period(text) is None


def test_one_per_adds_an_accounts_lines_and_keeps_its_latest() -> None:
    from equity.adapters import liens

    rows: list[dict[str, Any]] = [
        {"id": "R1", "yr": "2009", "tax": "4.01", "paid": "0", "suit": "", "legal": "OLD"},
        {
            "id": "R1",
            "yr": "2025",
            "tax": "1,010.37",
            "paid": "10.00",
            "suit": "T1",
            "legal": "NEW",
        },
        {"id": "P2", "yr": "2025", "tax": "7.90", "paid": "$0.40", "suit": "", "legal": "SHOP"},
    ]
    spec = {"by": ["id"], "latest": "yr", "sum": {"due": ["tax", "-paid"]},
            "span": {"years": "yr"}, "join": {"suits": "suit"}}  # fmt: skip
    one, two = liens.one_per(rows, spec)
    assert (one["due"], one["years"], one["suits"], one["legal"]) == (
        "1004.38", "2009-2025", "T1", "NEW")  # fmt: skip
    assert (two["due"], two["years"], two["suits"]) == ("7.50", "2025", "")
    with pytest.raises(InvalidOperation):
        liens.one_per([{"id": "R1", "yr": "2025", "tax": "n/a"}], spec)


def test_url_date_reads_the_date_in_a_files_address() -> None:
    from equity.adapters import liens

    pattern = "as-of-([0-9]{1,2})-([0-9]{1,2})-([0-9]{4})"
    assert liens.url_date("https://x.test/roll-as-of-12-16-2026.xlsm", pattern) == "2026-12-16"
    assert liens.url_date("https://x.test/roll.xlsm", pattern) is None
    short = "%20([0-9]{1,2})-([0-9]{1,2})-([0-9]{2}).pdf"  # a two-digit year is this century's
    assert liens.url_date("https://x.test/List%20Real%209-01-26.pdf", short) == "2026-09-01"


def test_link_from_text_picks_a_link_by_its_words(tmp_path: Path) -> None:
    link = {"page": "https://d.test/tax/", "pattern": "/View/[0-9]+", "text": "^Sale List for 20"}
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/old.csv", portal=None, dataset=None,
               parcel=None, county_fips="10", released_on=None, date_field="d", uid="n",
               link_from=link, parties=[{"role": "debtor", "name": "n"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    page = (b'<a href="/View/1">Bidder rules</a> <a href="/View/2" target="_blank">'
            b"<b>Sale List</b>\n for&nbsp;2025 Taxes</a>")  # fmt: skip
    assert cls(_client({"d.test/tax/": page})).file_url() == "https://d.test/View/2"
    with pytest.raises(LienConfigError, match="no link"):
        cls(_client({"d.test/tax/": b'<a href="/View/1">Bidder rules</a>'})).file_url()


def test_search_export_reads_each_search_and_refuses_a_cut_off_one(tmp_path: Path) -> None:
    from equity.adapters.http import PoliteClient

    cfg = _cfg(tmp_path, api="csv", url="https://d.test/list/", portal=None, dataset=None,
               parcel=None, county_fips="39049", released_on=None, date_field="y", uid="name",
               wide_first=True,
               search_export={"field": "q", "submit": {"go": "GO"}, "target": "lbExport",
                              "values": ["A", "B"], "max_rows": 3},
               parties=[{"role": "debtor", "name": "name"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    page = b'<input type="hidden" name="__VIEWSTATE" id="v" value="a&amp;b" />'
    files = {"A": b"Name,Amount,Y,\nACME, INC, THE,5.0,2026\nABLE CO,6.0,2025\n",
             "B": b"Name,Amount,Y,\n" + b"BEE,1.0,2026\n" * 3}  # fmt: skip
    posts: list[dict[str, str]] = []

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, page, "text/html")

    def post(
        url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        posts.append(form)
        return 200, files[form["q"]] if "__EVENTTARGET" in form else page, ""

    a = cls(PoliteClient(transport=get, post_transport=post, sleep=lambda s: None))
    assert list(a.partitions()) == [{"file": "A"}, {"file": "B"}]
    rows = json.loads(a.fetch(FetchRequest({"file": "A"})).content)["rows"]
    assert [(r["name"], r["amount"], r["y"]) for r in rows] == [
        ("ACME, INC, THE", "5.0", "2026"), ("ABLE CO", "6.0", "2025")]  # fmt: skip
    assert posts[0] == {"__VIEWSTATE": "a&b", "q": "A", "go": "GO"}
    assert posts[1]["__EVENTTARGET"] == "lbExport" and "go" not in posts[1]
    with pytest.raises(LienConfigError, match="limit"):
        a.fetch(FetchRequest({"file": "B"}))


def test_link_from_all_makes_one_partition_per_file(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/old.csv", portal=None, dataset=None,
               parcel=None, county_fips="39049", released_on=None, date_field="d", uid="n",
               us_dates=["d"],
               link_from={"page": "https://d.test/list/", "all": True,
                          "pattern": r"List (\d{4}-\d{2})-01 to [\d-]+\.csv"},
               parties=[{"role": "debtor", "name": "n"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    page = (b"<a href='/f/List 2026-10-01 to 2026-10-31.csv?83'>Oct</a>"
            b"<a href='/f/List 2026-09-01 to 2026-09-30.csv?97'>Sep</a>"
            b"<a href='/f/List 2026-10-01 to 2026-10-31.csv?84'>again</a>"
            b"<a href='x.pdf'>")  # fmt: skip
    files = {"d.test/list/": page,
             "List%202026-09-01": b"n,d\nBee Co,09/02/2026\n",
             "List%202026-10-01": b"n,d\nAcme,10/05/2026\n"}  # fmt: skip
    a = cls(_client(files))
    assert list(a.partitions()) == [{"file": "2026-10"}, {"file": "2026-09"}]
    assert a.file_url("2026-09") == "https://d.test/f/List%202026-09-01%20to%202026-09-30.csv?97"
    assert a.file_url() == a.file_url("2026-10") == a.file_url("all")
    f = a.fetch(FetchRequest({"file": "2026-09"}))
    assert json.loads(f.content)["rows"] == [{"n": "Bee Co", "d": "2026-09-02"}]
    with pytest.raises(LienConfigError, match="no link"):
        a.file_url("2025-01")


def test_link_from_follows_hops_and_can_pick_the_last_link(tmp_path: Path) -> None:
    # A folder per year, a dated folder per month in it, the file in that (Franklin County).
    hops = {"page": "https://d.test/files/", "pattern": r"/\d{4}/$", "pick": "last",
            "then": [{"pattern": r"Tax%20Accounting/$", "pick": "last"},
                     {"pattern": r"Transfer010\.xlsx$"}]}  # fmt: skip
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/old.csv", portal=None, dataset=None,
               parcel=None, county_fips="10", released_on=None, date_field="d", uid="n",
               link_from=hops, parties=[{"role": "debtor", "name": "n"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    pages = {
        "d.test/files/2026/2026-11-20%20Tax%20Accounting/": (
            b"<A HREF='/files/2026/2026-11-20%20Tax%20Accounting/Transfer010.xlsx'>x</A>"),
        "d.test/files/2026/": (b"<A HREF='/files/2026/2026-10-15%20Tax%20Accounting/'>a</A>"
                               b"<A HREF='/files/2026/2026-11-20%20Tax%20Accounting/'>b</A>"
                               b"<A HREF='/files/2026/2026-11-20%20Appraisal/'>c</A>"),
        "d.test/files/": b"<A HREF='/files/2025/'>a</A> <A HREF='/files/2026/'>b</A>",
    }  # fmt: skip
    assert cls(_client(pages)).file_url() == (
        "https://d.test/files/2026/2026-11-20%20Tax%20Accounting/Transfer010.xlsx"
    )


def _pdf(lines: list[tuple[float, float, str]], objstm: bool = False,
         ascii85: bool = False) -> bytes:  # fmt: skip
    """A one-page PDF: a font with a ToUnicode CMap (code 0x01 -> 'Z'), a deflated content
    stream placing each (x, y, text) with Tm, optionally the font inside an /ObjStm and
    optionally the content stream ASCII85-encoded over the deflate (as Oracle Reports)."""
    import base64
    import zlib

    ops = ["BT /F1 1 Tf"]
    for x, y, text in lines:
        ops.append(f"10 0 0 10 {x} {y} Tm [({text}) -20 ()] TJ")
    ops.append("ET")
    content = zlib.compress("\n".join(ops).encode("latin-1"))
    filt = b"/FlateDecode"
    if ascii85:
        content = base64.a85encode(content, wrapcol=76) + b"~>"
        filt = b"[/ASCII85Decode /FlateDecode]"
    cmap = (b"begincmap 1 beginbfchar <01> <005A> endbfchar 1 beginbfrange <02> <03> <0061>"
            b" endbfrange endcmap")  # fmt: skip
    font = b"<</Type/Font/Subtype/TrueType/ToUnicode 5 0 R>>"
    objs = [
        b"1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj",
        b"2 0 obj <</Type/Pages/Kids[3 0 R]/Count 1>> endobj",
        b"3 0 obj <</Type/Page/Resources<</Font<</F1 4 0 R>>>>/Contents[6 0 R]>> endobj",
        b"5 0 obj <</Length %d>>stream\n%s\nendstream endobj" % (len(cmap), cmap),
        b"6 0 obj <</Filter%s/Length %d>>stream\n%s\nendstream endobj"
        % (filt, len(content), content),
    ]
    if objstm:
        packed = zlib.compress(b"4 0 " + font)
        objs.append(
            b"7 0 obj <</Type/ObjStm/N 1/First 4/Filter/FlateDecode>>stream\n%s\nendstream endobj"
            % packed
        )
    else:
        objs.append(b"4 0 obj " + font + b" endobj")
    return b"%PDF-1.6\n" + b"\n".join(objs) + b"\n%%EOF"


def test_pdf_table_reader() -> None:
    from equity.adapters.pdf_table import _literal, _tokens, pdf_table, pdf_text

    lines = [(300, 700, "Balance as of 09/30/2026"),
             (36, 680, "Taxpayer Name"), (200, 680, "Address"), (400, 680, "Liability"),
             (36, 668, "ACME \\(DE\\) LLC \\001"), (200, 668.5, "1 MAIN ST"),
             (410, 668, "$1,000.00"), (36, 656, "BEE INC"), (420, 656, "$5.00"),
             (36, 644, "Taxpayer Name"), (200, 644, "Address"),
             (400, 644, "Liability")]  # fmt: skip
    for packed in (False, True):
        pdf = _pdf(lines, objstm=packed)
        assert pdf_table(pdf, "Taxpayer Name") == [
            ["Taxpayer Name", "Address", "Liability"],
            ["ACME (DE) LLC Z", "1 MAIN ST", "$1,000.00"],
            ["BEE INC", "", "$5.00"]]  # fmt: skip
    assert pdf_text(_pdf(lines)).startswith("Balance as of 09/30/2026 Taxpayer Name")
    assert pdf_table(_pdf(lines, ascii85=True), "Taxpayer Name") == pdf_table(pdf, "Taxpayer Name")
    assert pdf_table(_pdf(lines), "Nobody") == [] and pdf_table(b"not a pdf", "X") == []
    assert _literal(b"a\\nb\\\\(c)) tail", 0) == (b"a\nb\\(c)", 10)
    assert _literal(b"line\\\ncont)", 0)[0] == b"linecont"
    toks = _tokens(b"<4142> <4> <zz> [(x) 1] /N 2 Td T* (y) ' 3 TL << >>")
    assert ("str", b"AB") in toks and ("str", b"@") in toks and ("op", "Td") in toks


def test_pdf_text_ops_move_the_line() -> None:
    import zlib

    from equity.adapters.pdf_table import page_texts

    stream = zlib.compress(b"BT /F9 1 Tf 12 TL 1 0 0 1 10 100 Tm (a) Tj T* (b) Tj 5 -12 TD (c) Tj"
                           b" (d) ' 2 3 Td <65> Tj ET")  # fmt: skip
    head = b"%PDF-1.4\n1 0 obj <</Type/Page/Contents 2 0 R>> endobj\n"
    pdf = head + b"2 0 obj <</Filter/FlateDecode>>stream\n" + stream + b"\nendstream endobj\n"
    got = [(t.x, t.y, t.text) for t in page_texts(pdf)]
    assert got == [(10, 100, "a"), (10, 88, "b"), (15, 76, "c"), (15, 64, "d"), (17, 67, "e")]


def test_pdf_source(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="pdf", url="https://d.test/list.pdf", header="Taxpayer Name",
               portal=None, dataset=None, parcel=None, county_fips="10", state="DE",
               released_on=None, as_of={"field": "as_of", "after": "Balance as of"},
               date_field="as_of", uid="taxpayer_name", amount="liability",
               parties=[{"role": "debtor", "name": "taxpayer_name",
                         "address": {"line1": "address"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    pdf = _pdf([(300, 700, "Balance as of 09/30/2026"), (36, 680, "Taxpayer Name"),
                (200, 680, "Address"), (400, 680, "Liability"), (36, 668, "ACME LLC"),
                (200, 668, "1 MAIN ST"), (410, 668, "$1,000.00")])  # fmt: skip
    out = _rows_of(cls, {"list.pdf": pdf})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (str(inst["recorded_on"]), str(inst["principal_amount"])) == ("2026-09-30", "1000.00")
    with pytest.raises(LienConfigError, match="missing"):
        load_lien_config(_cfg(tmp_path, api="pdf", url="https://d.test/x.pdf"))


def test_a_list_printed_as_many_tables_is_read_as_one() -> None:
    head = ["APN", "TOTAL"]
    tables = [[head, ["1", "2.00"]], [["NOTE"], ["x"]], [], [head, ["2", "3.00"]]]
    assert same_header_tables(tables) == [head, ["1", "2.00"], ["2", "3.00"]]
    assert same_header_tables([]) == []


def test_pdf_rows_reads_side_by_side_panels() -> None:
    page = _pdf([(40, 700, "001-1"), (100, 700, "$1.00"), (340, 700, "002-1"), (400, 700, "$2.00"),
                 (340, 680, "002-2"), (400, 680, "$3.00")])  # fmt: skip
    got = [r for panel in ((30.0, 330.0), (330.0, 600.0)) for r in
           pdf_rows(page, ["apn", "amount"], [40], "none", panel=panel)]  # fmt: skip
    assert [(r["apn"], r["amount"]) for r in got] == [
        ("001-1", "$1.00"), ("002-1", "$2.00"), ("002-2", "$3.00")]  # fmt: skip


def test_pdf_source_with_fixed_columns(tmp_path: Path) -> None:
    """pdf_columns: a two-line header and right-aligned amounts (the amount starts left of its
    header word) are cut at fixed x positions; a row needs a name and a dollar total, so the
    second (DBA) line and the grand-total line are dropped."""
    cfg = _cfg(
        tmp_path,
        api="pdf",
        url="https://d.test/list.pdf",
        header="Owner Name",
        pdf_columns={
            "names": ["owner", "city", "total"],
            "cuts": [150, 300],
            "require": {"owner": r"\S", "total": r"^\$[0-9,.]+$"},
        },
        portal=None,
        dataset=None,
        parcel=None,
        county_fips="46",
        state="SD",
        released_on=None,
        as_of={"field": "as_of", "after": "REPORT DATE"},
        date_field="as_of",
        uid=["owner", "total"],
        amount="total",
        parties=[{"role": "debtor", "name": "owner", "address": {"city": "city"}}],
    )
    cls = lien_adapter_for(load_lien_config(cfg))
    pdf = _pdf([(300, 760, "REPORT DATE: 11/02/2026"), (36, 740, "Owner Name"),
                (36, 728, "DBA Name"), (160, 728, "City"), (330, 728, "Total Due"),
                (36, 712, "ACME LLC"), (160, 711, "PIERRE"), (310, 711, "$12,000.50"),
                (36, 700, "ACME DINER"), (310, 680, "$12,000.50")])  # fmt: skip
    out = _rows_of(cls, {"list.pdf": pdf})
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (str(inst["recorded_on"]), str(inst["principal_amount"])) == ("2026-11-02", "12000.50")
    assert [r["raw_name"] for t, r in out if t == "party"] == ["ACME LLC"]


def test_one_field_can_hold_several_names_and_a_constant_city(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel=None, county_fips="17031", released_on=None,
               parties=[{"role": "debtor", "name": "resp", "split": " | ",
                         "address": {"line1": "addr", "city_const": "CHICAGO",
                                     "state_const": "IL"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {
            "ticket": "C1",
            "docketed": "2025-01-01T00:00:00",
            "resp": "ANN LEE | ACME LLC | ",
            "addr": "1 MAIN ST",
        }
    ]
    body = json.dumps({"rows": rows}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    assert sorted(r["raw_name"] for t, r in out if t == "party") == ["ACME LLC", "ANN LEE"]
    (addr,) = {r["city"] for t, r in out if t == "address"}
    assert addr == "CHICAGO"


def test_names_split_on_any_of_several_separators_and_lose_quotes(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parcel=None, county_fips="42003", released_on=None,
               parties=[{"role": "debtor", "name": "resp", "split": [";", '","'],
                         "strip": '"'}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {"ticket": "C1", "docketed": "2025-01-01", "resp": '"LEE, ANN","ACME LLC"'},
        {"ticket": "C2", "docketed": "2025-01-01", "resp": "RAY, BO; ZED, AL"},
        {"ticket": "C3", "docketed": "2025-01-01", "resp": '"ONE, SOLE"'},
    ]
    body = json.dumps({"rows": rows}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    names = sorted(r["raw_name"] for t, r in out if t == "party")
    assert names == ["ACME LLC", "LEE, ANN", "ONE, SOLE", "RAY, BO", "ZED, AL"]


def test_arcgis_rows_can_be_enriched_from_a_carto_table(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="arcgis", layer_url="https://g.test/FeatureServer/0", portal=None,
               dataset=None, released_on=None, date_field="jd", date_is_text=True,
               enrich={"carto": "https://c.test/api/v2/sql", "table": "violations",
                       "key": "casenumber", "field": "case", "columns": ["opa", "owner"]},
               parcel={"kind": "pin", "field": "opa", "county_fips": "42101"},
               parties=[{"role": "debtor", "name": "owner"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    feats = {
        "features": [
            {"attributes": {"ticket": "F1", "jd": "2026-01-02", "case": "C-1"}},
            {"attributes": {"ticket": "F2", "jd": "2026-01-03", "case": "C-9"}},
        ]
    }
    carto = {"rows": [{"casenumber": "C-1", "opa": "123", "owner": "ANN LEE"},
                      {"casenumber": "C-1", "opa": "999", "owner": "LATER ROW"}]}  # fmt: skip
    a = cls(_client({"FeatureServer/0/query": json.dumps(feats).encode(),
                     "api/v2/sql": json.dumps(carto).encode()}))  # fmt: skip
    rows = json.loads(a.fetch(FetchRequest({"from": "2026-01-01", "to": "2027-01-01"})).content)
    by = {r["ticket"]: r for r in rows["rows"]}
    assert (by["F1"]["opa"], by["F1"]["owner"]) == ("123", "ANN LEE")  # first match wins
    assert by["F2"]["opa"] is None  # no match: columns present, empty


def test_arcgis_rows_can_be_enriched_from_another_layer(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="arcgis", layer_url="https://g.test/FeatureServer/0", portal=None,
               dataset=None, released_on=None, date_field="jd", date_is_text=True,
               enrich={"arcgis": "https://e.test/MapServer/5", "key": "CASE_NUM",
                       "field": "case", "columns": ["FOLIO", "VIOL_NAME"]},
               parcel={"kind": "pin", "field": "FOLIO", "county_fips": "12086"},
               parties=[{"role": "debtor", "name": "VIOL_NAME"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    feats = {
        "features": [
            {"attributes": {"ticket": "L1", "jd": "2026-01-02", "case": "7"}},
            {"attributes": {"ticket": "L2", "jd": "2026-01-03", "case": "8"}},
        ]
    }
    other = {"features": [{"attributes": {"CASE_NUM": "7", "FOLIO": "3050320001021",
                                          "VIOL_NAME": "ANN LEE"}}]}  # fmt: skip
    a = cls(_client({"FeatureServer/0/query": json.dumps(feats).encode(),
                     "MapServer/5/query": json.dumps(other).encode()}))  # fmt: skip
    rows = json.loads(a.fetch(FetchRequest({"from": "2026-01-01", "to": "2027-01-01"})).content)
    by = {r["ticket"]: r for r in rows["rows"]}
    assert (by["L1"]["FOLIO"], by["L1"]["VIOL_NAME"]) == ("3050320001021", "ANN LEE")
    assert by["L2"]["FOLIO"] is None
    bad = cls(_client({"FeatureServer/0/query": json.dumps(feats).encode(),
                       "MapServer/5/query": b'{"error": {"code": 400}}'}))  # fmt: skip
    with pytest.raises(LienConfigError, match="enrich query failed"):
        bad.fetch(FetchRequest({"from": "2026-01-01", "to": "2027-01-01"}))


def test_carto_tables_page_by_sql_with_date_windows(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="carto", carto="https://c.test/api/v2/sql", table="permits",
               portal=None, dataset=None, released_on=None, where="issued IS NOT NULL",
               select=["ticket", "issued", "owner", "opa"], order_by=["issued"],
               date_field="issued", parties=[{"role": "other", "name": "owner"}],
               parcel={"kind": "pin", "field": "opa", "county_fips": "42101"})  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls().base_url == "https://c.test/api/v2/sql?table=permits"
    assert cls().where({"from": "2025-01-01", "to": "2026-01-01"}) == (
        "(issued IS NOT NULL) AND issued >= '2025-01-01' AND issued < '2026-01-01'"
    )
    page = {"rows": [{"ticket": "P1", "issued": "2025-03-04T10:00:00Z", "owner": "ANN LEE",
                      "opa": "521331200"}]}  # fmt: skip
    client = _client({"api/v2/sql": json.dumps(page).encode()})
    a = cls(client)
    got = json.loads(a.fetch(FetchRequest({"from": "2025-01-01", "to": "2026-01-01"})).content)
    assert [r["ticket"] for r in got["rows"]] == ["P1"]
    assert a.health().ok
    busy = cls(_client({"api/v2/sql": b'{"error": ["query_wait_timeout"]}'}))
    with pytest.raises(LienConfigError, match="query_wait_timeout"):  # retried, then raised
        busy.fetch(FetchRequest({"from": "2025-01-01", "to": "2026-01-01"}))
    bad = cls(_client({"api/v2/sql": b'{"error": ["permission denied"]}'}))
    with pytest.raises(LienConfigError, match="Carto query failed"):
        bad.fetch(FetchRequest({"from": "2025-01-01", "to": "2026-01-01"}))


def test_city_st_zip_form_and_listed_on(tmp_path: Path) -> None:
    from equity.adapters.liens import split_address

    assert split_address("BATAVIA OH 45103", "city_st_zip") == {
        "line1": None, "city": "BATAVIA", "state": "OH", "zip": "45103"}  # fmt: skip
    assert split_address("PO BOX 9", "city_st_zip")["line1"] == "PO BOX 9"
    cfg = _cfg(tmp_path, parcel=None, county_fips="39025", released_on=None,
               single_partition=True, listed_on="seen", date_field="seen",
               address_split={"field": "m3", "prefix": "m_", "form": "city_st_zip"},
               parties=[{"role": "debtor", "name": "own",
                         "address": {"line1": "m1", "city": "m_city", "state": "m_state",
                                     "zip": "m_zip"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert list(cls().partitions()) == [{"file": "all"}]
    body = json.dumps({"rows": [{"ticket": "P1", "own": "ANN LEE", "m1": "1 MAIN ST",
                                 "m3": "BATAVIA OH 45103"}]}).encode()  # fmt: skip
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    (inst,) = [r for t, r in out if t == "instrument"]
    assert str(inst["recorded_on"]) == "2026-11-21"  # the fetch date
    (addr,) = [r for t, r in out if t == "address"]
    assert (addr["city"], addr["zip5"]) == ("BATAVIA", "45103")


def test_pin_strip_removes_punctuation(tmp_path: Path) -> None:
    cfg = _cfg(
        tmp_path,
        released_on=None,
        parcel={"kind": "pin", "field": "pin", "county_fips": "37021", "strip": "-"},
    )
    cls = lien_adapter_for(load_lien_config(cfg))
    body = json.dumps(
        {
            "rows": [
                {
                    "ticket": "B1",
                    "docketed": "2025-01-01T00:00:00",
                    "pin": "9608-10-8745-00000",
                    "last": "X",
                }
            ]
        }
    ).encode()
    out = [r.row for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
           if r.table == "instrument_parcel"]  # fmt: skip
    assert [r["parcel_uid"] for r in out] == ["37021-960810874500000"]


def test_pin_zfill_restores_a_leading_zero(tmp_path: Path) -> None:
    # Miami-Dade publishes some folios as numbers: 0101010501090 arrives as 101010501090.
    pin = {"kind": "pin", "field": "pin", "county_fips": "12086", "zfill": 13}
    cfg = _cfg(tmp_path, released_on=None, parcel=pin)
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [{"ticket": t, "docketed": "2025-01-01T00:00:00", "pin": p, "last": "X"}
            for t, p in (("B1", 101010501090), ("B2", "3031150430704"))]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = [r.row for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
           if r.table == "instrument_parcel"]  # fmt: skip
    assert sorted(r["parcel_uid"] for r in out) == ["12086-0101010501090", "12086-3031150430704"]


def test_arcgis_layers_are_partitions_and_dates_may_be_epochs_or_years(tmp_path: Path) -> None:
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    calls: list[str] = []

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        calls.append(url)
        if "returnCountOnly" in url:
            return 200, b'{"count": 2}', ""
        feats = [{"attributes": {"OBJECTID": 1, "bill": "B1", "due": 1472601600000,
                                 "pin": "9608-10-8745-00000", "owner": "ANN LEE",
                                 "line": "1 MAIN ST", "csz": "ASHEVILLE, NC 28805-1234",
                                 "total": "12.50"}},
                 {"attributes": {"OBJECTID": 2, "bill": "B2", "due": 2019, "pin": "",
                                 "owner": "BOB RAY", "line": "2 OAK AVE", "csz": "nowhere",
                                 "total": "3"}}]  # fmt: skip
        return 200, json.dumps({"features": feats if "layer1" in url else []}).encode(), ""

    cfg = _cfg(tmp_path, api="arcgis", portal=None, dataset=None, date_field="due", uid="bill",
               amount="total", released_on=None,
               layer_urls=["https://g.test/layer0/FeatureServer/0",
                           "https://g.test/layer1/FeatureServer/0"],
               parcel={"kind": "pin", "field": "pin", "county_fips": "37021", "strip": "-"},
               parties=[{"role": "debtor", "name": "owner",
                         "address": {"line1": "line", "csz": "csz"}}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    a = cls(PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None))
    assert list(a.partitions()) == [{"layer": "0"}, {"layer": "1"}]
    assert a.source_row()["base_url"] == "https://g.test/layer0/FeatureServer/0"
    assert a.health().ok
    f = a.fetch(FetchRequest({"layer": "1"}))
    assert any("layer1" in c and "query" in c for c in calls)
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert str(inst["B1"]["recorded_on"]) == "2016-08-31"  # epoch milliseconds
    assert str(inst["B2"]["recorded_on"]) == "2019-01-01"  # bare year
    assert [r["parcel_uid"] for t, r in out if t == "instrument_parcel"] == [
        "37021-960810874500000"]  # dashes stripped; the empty PIN links nothing  # fmt: skip
    addrs = [r for t, r in out if t == "address"]
    assert [(r["line1"], r["city"], r["state"], r["zip5"]) for r in addrs] == [
        ("1 MAIN ST", "ASHEVILLE", "NC", "28805"),
        ("2 OAK AVE", None, None, None),  # an unparsable city line keeps only the street
    ]
    with pytest.raises(LienConfigError, match="no layer"):
        a.fetch(FetchRequest({"layer": "5"}))
    data = yaml.safe_load(cfg.read_text())
    del data["layer_urls"]
    (tmp_path / "ag.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(LienConfigError, match="layer_urls"):
        load_lien_config(tmp_path / "ag.yaml")
    data["api"] = "ftp"
    (tmp_path / "ag.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(LienConfigError, match="unknown api"):
        load_lien_config(tmp_path / "ag.yaml")


def test_single_partition_and_us_dates(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, partition="none", released_on=None, county_fips="37119",
               parcel=None)  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    a = cls()
    assert list(a.partitions()) == [{}]
    assert a.where({}) == "1=1"
    rows_in = [{"ticket": "T1", "docketed": "09-13-2004", "last": "X"},
               {"ticket": "T2", "docketed": "13/45/2004", "last": "Y"},
               {"ticket": "T3", "docketed": "1700", "last": "Z"}]  # fmt: skip
    body = json.dumps({"rows": rows_in}).encode()
    rows = [r.row for r in a.normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
            if r.table == "instrument"]  # fmt: skip
    assert [(r["instrument_number"], str(r["recorded_on"])) for r in rows] == [
        ("T1", "2004-09-13")]  # a bad month and an out-of-range year are not dates  # fmt: skip


def _client(routes: dict[str, bytes]) -> Any:
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        for part, body in routes.items():
            if part in url:
                return 200, body, ""
        return 404, b"{}", ""

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)


def test_socrata_health_reports_columns_and_count(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    view = {"columns": [{"fieldName": "ticket"}, {"fieldName": ":id"}, {"fieldName": "due"}]}
    h = cls(_client({"/api/views/": json.dumps(view).encode(),
                     "count": b'[{"n": "321"}]',
                     "/resource/": b'[{"ticket": "T1"}]'})).health()  # fmt: skip
    assert h.ok and h.shape == ("due", "ticket") and h.rows == 321
    # The metadata call failing leaves shape and count unknown; the source is still up.
    h2 = cls(_client({"/api/views/": b"not json", "/resource/": b'[{"ticket": "T1"}]'})).health()
    assert h2.ok and h2.shape == () and h2.rows is None


def test_arcgis_and_ckan_health_report_fields(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, api="arcgis", portal=None, dataset=None,
               layer_url="https://g.test/x/FeatureServer/0")  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    meta = {"fields": [{"name": "bill"}, {"name": "OBJECTID"}]}
    h = cls(_client({"returnCountOnly": b'{"count": 7}',
                     "FeatureServer/0?f=json": json.dumps(meta).encode()})).health()  # fmt: skip
    assert h.ok and h.rows == 7 and h.shape == ("OBJECTID", "bill")
    ck = _cfg(tmp_path, api="ckan", portal="https://c.test", dataset=None, resource_id="r1")
    rec = {"success": True, "result": {"records": [{"_id": 1, "case_id": "A", "amt": 2}]}}
    h = lien_adapter_for(load_lien_config(ck))(
        _client({"datastore": json.dumps(rec).encode()})
    ).health()
    assert h.ok and h.shape == ("amt", "case_id") and h.rows is None


def test_arcgis_health_counts_every_layer(tmp_path: Path) -> None:
    """One layer per bill year: an old year's layer that has emptied out (every bill paid) does
    not mark the source down; the count is over all layers, the fields from the newest."""
    cfg = _cfg(tmp_path, api="arcgis", portal=None, dataset=None,
               layer_urls=["https://g.test/y2009/FeatureServer/0",
                           "https://g.test/y2024/FeatureServer/0"])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    h = cls(
        _client(
            {
                "y2009/FeatureServer/0/query": b'{"count": 0}',
                "y2024/FeatureServer/0/query": b'{"count": 5}',
                "y2024/FeatureServer/0?f=json": b'{"fields": [{"name": "bill"}]}',
            }
        )
    ).health()
    assert h.ok and h.rows == 5 and h.shape == ("bill",)


def test_epoch_milliseconds_before_1970_are_read() -> None:
    """ArcGIS dates before 1970 are negative epoch milliseconds (deed histories go back to 1880)."""
    from datetime import date

    from equity.adapters.liens import _date

    assert _date(-2208988800000) == date(1900, 1, 1)
    assert _date(-631152000000) == date(1950, 1, 1)
    assert _date(1700000000000) == date(2023, 11, 14)
    assert _date(46587600000) == date(1971, 6, 24)  # 1966 to 1973 has fewer digits
    assert _date(-46587600000) == date(1968, 7, 10)
    assert _date(5288400000) == date(1970, 3, 3)
    assert _date(1700000000) is None  # epoch seconds
    assert _date(20240131) is None  # yyyymmdd is read by date_format
    assert _date(-5) is None  # a small number is neither a year nor epoch milliseconds


def test_past_due_days_drops_current_bills(tmp_path: Path) -> None:
    """A balance list that also carries the current roll: only bills N days overdue are debts."""
    from datetime import UTC, datetime

    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, past_due_days=60)))
    rows = [
        {"ticket": "CUR", "docketed": "2026-11-15T00:00:00.000", "due": "10", "last": "A"},
        {"ticket": "OLD", "docketed": "2025-11-15T00:00:00.000", "due": "20", "last": "A"},
    ]
    body = json.dumps({"dataset": "abcd-1234", "where": "1=1", "rows": rows}).encode()
    at = datetime(2026, 11, 25, tzinfo=UTC)
    out = cls().normalize(Fetched(cls.source_id, "x", at, 200, body, ""))
    assert {r.row["instrument_number"] for r in out if r.table == "instrument"} == {"OLD"}


def test_enrich_zfill_pads_the_lookup_key(tmp_path: Path) -> None:
    """A bill list keyed '18359' joins a parcel table keyed '018359' with zfill: 6."""
    cfg = _cfg(tmp_path, api="arcgis", layer_url="https://g.test/FeatureServer/0", portal=None,
               dataset=None, released_on=None, date_field="jd", date_is_text=True,
               enrich={"arcgis": "https://e.test/MapServer/1", "key": "ParcelNumber",
                       "field": "pid", "zfill": 6, "columns": ["OwnerName"]},
               parties=[{"role": "debtor", "name": "OwnerName"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    feats = {"features": [{"attributes": {"ticket": "B1", "jd": "2026-01-02", "pid": "18359"}}]}
    other = {"features": [{"attributes": {"ParcelNumber": "018359", "OwnerName": "ANN LEE"}}]}
    seen: list[str] = []

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        seen.append(urllib.parse.unquote_plus(url))
        body = other if "MapServer/1/query" in url else feats
        return 200, json.dumps(body).encode(), ""

    from equity.adapters.http import PoliteClient

    a = cls(PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None))
    rows = json.loads(a.fetch(FetchRequest({"from": "2026-01-01", "to": "2027-01-01"})).content)
    assert rows["rows"][0]["OwnerName"] == "ANN LEE"
    assert any("'018359'" in u for u in seen if "MapServer/1" in u)


def test_socrata_enrich_joins_every_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import equity.adapters.liens as liens

    enrich = [{"socrata": "https://e.test", "dataset": "buy-0001", "key": "decl",
               "field": "ticket", "columns": ["buyer"]}]  # fmt: skip
    cfg = _cfg(tmp_path, enrich=enrich, released_on=None, parcel=None, county_fips="17",
               parties=[{"role": "grantee", "name": "buyer", "split": " | "}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    main = [{"ticket": "T1", "docketed": "2026-01-05T00:00:00.000"},
            {"ticket": "T2", "docketed": "2026-01-06T00:00:00.000"}]  # fmt: skip
    extra = [{"decl": "T1", "buyer": "BO RAY"}, {"decl": "T1", "buyer": "ANN LEE"},
             {"decl": "T1", "buyer": "ANN LEE"}, {"decl": "T9", "buyer": "NOBODY"}]  # fmt: skip
    routes = {"buy-0001.json": json.dumps(extra).encode(),
              "abcd-1234.json": json.dumps(main).encode()}  # fmt: skip
    for lookup_max in (2_000, 1):  # IN queries, then the whole table read once
        monkeypatch.setattr(liens, "ENRICH_LOOKUP_MAX", lookup_max)
        liens._SOCRATA_TABLES.clear()
        a = cls(_client(routes))
        rows = json.loads(a.fetch(FetchRequest({"from": "2026-01-01", "to": "2026-02-01"})
                                  ).content)["rows"]  # fmt: skip
        assert [r.get("buyer") for r in rows] == ["ANN LEE | BO RAY", None]
        names = {r.row["raw_name"] for r in a.normalize(
            Fetched(cls.source_id, "x", AT, 200, json.dumps({"rows": rows}).encode(), "")
        ) if r.table == "party"}  # fmt: skip
        assert names == {"ANN LEE", "BO RAY"}
    assert ("https://e.test", "buy-0001", "") in liens._SOCRATA_TABLES
    liens._SOCRATA_TABLES.clear()


def test_a_file_list_reads_its_parcel_key_from_a_filtered_state_dataset(tmp_path: Path) -> None:
    from urllib.parse import parse_qs, urlparse

    from equity.adapters.http import PoliteClient

    asked: list[str] = []

    def transport(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "list.csv" in url:
            return 200, b"account,sold,left\n00029350,2021-06-14,10.00\n00099999,2021-06-14,5\n", ""
        asked.append(parse_qs(urlparse(url).query)["$where"][0])
        return 200, json.dumps([{"acct": "00029350", "full": "160200029350"}]).encode(), ""

    cfg = _cfg(tmp_path, api="csv", url="https://f.test/list.csv", portal=None, dataset=None,
               released_on=None, date_field="sold", uid=["account"], amount="left",
               enrich={"socrata": "https://e.test", "dataset": "roll-0001", "key": "acct",
                       "field": "account", "columns": ["full"], "where": "county = '16'"},
               parcel={"kind": "pin", "field": "full", "county_fips": "24031",
                       "rewrite": {"pattern": "^16([0-9]{10})$", "replace": r"\1"}},
               parties=[{"role": "other", "const": "County"}])  # fmt: skip
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    a = lien_adapter_for(load_lien_config(cfg))(client)
    got = a.fetch(FetchRequest({}))
    assert [r["full"] for r in json.loads(got.content)["rows"]] == ["160200029350", None]
    assert asked == ["acct IN ('00029350', '00099999') AND (county = '16')"]
    lots = [r.row["parcel_uid"] for r in a.normalize(got) if r.table == "instrument_parcel"]
    assert lots == ["24031-0200029350"]


def test_amount_in_text_and_use_restrictions(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, amount="summary", amount_in_text=True, released_on=None,
               use_restrictions=["no_redistribution", "internal_use_only"])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls().source_row()["terms_summary"] == (
        "RESTRICTED[internal_use_only,no_redistribution] s")  # fmt: skip
    rows = [{"ticket": "T1", "docketed": "2026-01-05", "summary": "$12,882.50 Fund Award",
             "last": "ACME LLC"},
            {"ticket": "T2", "docketed": "2026-01-05", "summary": "claim dismissed",
             "last": "BEE INC"}]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    inst = {r.row["instrument_number"]: r.row for r in cls().normalize(
        Fetched(cls.source_id, "x", AT, 200, body, "")) if r.table == "instrument"}  # fmt: skip
    assert str(inst["T1"]["principal_amount"]) == "12882.50"
    assert inst["T2"]["principal_amount"] is None
    plain = lien_adapter_for(load_lien_config(_cfg(tmp_path)))
    assert plain().source_row()["terms_summary"] == "s"


def test_party_when_reads_a_party_only_from_its_rows_and_append_polls(tmp_path: Path) -> None:
    """A list with one row per party (Oregon UCC: party_type DB or SP): `when` reads each
    party spec only from its own rows. append_polls marks a rolling list for append polls."""
    parties = [
        {"role": "debtor", "name": "entity", "when": {"party_type": "DB"},
         "address": {"line1": "addr", "city": "city", "state": "st", "zip": "zip"}},
        {"role": "creditor", "name": "entity", "when": {"party_type": "sp"}},
    ]  # fmt: skip
    cfg = _cfg(tmp_path, parties=parties, parcel=None, county_fips="41", released_on=None,
               amount=None, append_polls=True)  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    assert cls.append_polls is True
    rows_in = [
        {"ticket": "F1", "docketed": "2026-10-08", "party_type": "DB", "entity": "ACME LLC",
         "addr": "1 MAIN ST", "city": "SALEM", "st": "OR", "zip": "97301"},
        {"ticket": "F1", "docketed": "2026-10-08", "party_type": " SP", "entity": "BANK NA"},
    ]  # fmt: skip
    body = json.dumps({"rows": rows_in}).encode()
    out = list(cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, "")))
    names = {r.row["party_id"]: r.row["raw_name"] for r in out if r.table == "party"}
    roles = sorted((names[r.row["party_id"]], r.row["role"]) for r in out
                   if r.table == "instrument_party")  # fmt: skip
    assert roles == [("ACME LLC", "debtor"), ("BANK NA", "creditor")]
    assert [r.row["line1"] for r in out if r.table == "address"] == ["1 MAIN ST"]
    assert lien_adapter_for(load_lien_config(_cfg(tmp_path))).append_polls is False


def test_single_store_is_read_from_the_config(tmp_path: Path) -> None:
    """A source whose uid can come back in another partition is loaded into one store."""
    assert lien_adapter_for(load_lien_config(_cfg(tmp_path, single_store=True))).single_store
    assert lien_adapter_for(load_lien_config(_cfg(tmp_path))).single_store is False


def test_zero_pins_name_no_lot_and_restrictions_reach_the_source_row(tmp_path: Path) -> None:
    pin = {"kind": "pin", "field": "pin", "county_fips": "17031"}
    terms = {"summary": "s", "checked_on": "2026-11-25", "cost_model": "free",
             "robots_checked_on": "2026-11-24",
             "use_restrictions": ["no_redistribution", "internal_use_only"]}  # fmt: skip
    cfg = _cfg(tmp_path, released_on=None, parcel=pin, terms=terms)
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [{"ticket": t, "docketed": "2025-01-01T00:00:00", "pin": p, "last": "X"}
            for t, p in (("B1", "0000000000"), ("B2", "17031000010000"), ("B3", None))]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = list(cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, "")))
    lots = [r.row["parcel_uid"] for r in out if r.table == "instrument_parcel"]
    assert lots == ["17031-17031000010000"]
    assert sum(r.table == "instrument" for r in out) == 3
    row = cls().source_row()
    assert row["terms_summary"] == "RESTRICTED[internal_use_only,no_redistribution] s"
    assert row["robots_checked_on"] == "2026-11-24"


def test_cut_at_names_and_split_lots_without_leading_zeros(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, released_on=None, uid="case", date_field="filed", amount="due",
               parties=[{"role": "debtor", "name": "defendant", "split": ";", "cut_at": ","}],
               parcel={"kind": "pin", "field": "lots", "county_fips": "39151", "split": ",",
                       "strip": "- ", "lstrip_zeros": True})  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    row = {"case": "2026CV1", "filed": "2026-03-01", "due": "9282.42",
           "defendant": "ACME LLC, 711 7TH ST NW, CANTON OH 44703; ANN LEE, ADDRESS UNKNOWN;",
           "lots": "02-24227, 02-24228,00-0000"}  # fmt: skip
    body = json.dumps({"rows": [row]}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    assert sorted(r["raw_name"] for t, r in out if t == "party") == ["ACME LLC", "ANN LEE"]
    assert sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel") == [
        "39151-224227", "39151-224228"]  # an all-zeros placeholder names no lot  # fmt: skip


def test_skip_match_drops_notes_printed_among_the_owners(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, released_on=None, uid="case", date_field="filed", amount="due",
               parties=[{"role": "debtor", "name": "owners", "split": ",,",
                         "skip_match": "ADJUDICATION|TAX YEAR"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    row = {
        "case": "6049114",
        "filed": "2026-03-01",
        "due": "9.00",
        "owners": "TESTOWNER A,,TESTOWNER B,,ACME/TAX YEAR 2009,,PARISH ADJUDICATION",
    }
    body = json.dumps({"rows": [row]}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    assert sorted(r["raw_name"] for t, r in out if t == "party") == ["TESTOWNER A", "TESTOWNER B"]


def test_a_statewide_list_writes_each_county_s_parcel_ids_its_own_way(tmp_path: Path) -> None:
    dotted = {"zfill": 9, "rewrite": {"pattern": r"(\d{7})(\d{2})", "replace": r"\1.\2"}}
    cfg = _cfg(tmp_path, state="NE", released_on=None, uid="case", date_field="filed",
               amount="due", county_name_field="county",
               parties=[{"role": "debtor", "name": "defendant"}],
               parcel={"kind": "pin", "field": "lot", "strip": "-",
                       "by_county": {"31181": {"zfill": 9}, "31037": dotted}})  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [{"case": str(i), "filed": "2026-02-01", "due": "9.00", "defendant": "TESTOWNER A",
             "county": county, "lot": lot}
            for i, (county, lot) in enumerate([("WEBSTER", "1002600"), ("COLFAX", "98000300"),
                                               ("DOUGLAS", "01-23")])]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    assert sorted(str(r.row["parcel_uid"]) for r in out if r.table == "instrument_parcel") == [
        "31037-0980003.00", "31055-0123", "31181-001002600"]  # fmt: skip


def test_html_rowspan_repeats_down_and_text_dates_read_months(tmp_path: Path) -> None:
    from equity.adapters.liens import html_tables, text_date

    page = (b"<table><tr><th>Rank</th><th>Taxpayer name</th><th>Warrant ID</th>"
            b"<th>Filed date</th></tr>"
            b"<tr><td rowspan='2'>1</td><td>ANN LEE AND/OR BOB LEE</td><td>W1</td>"
            b"<td>Sep 30, 2021</td></tr>"
            b"<tr><td>BOB LEE</td><td>W2</td><td>Sept. 3, 2020</td></tr>"
            b"<tr><td>2</td><td>ACME INC</td><td>W3</td><td>March 2, 2016</td></tr>"
            b"</table>")  # fmt: skip
    (table,), _ = html_tables(page)
    assert table[1:] == [["1", "ANN LEE AND/OR BOB LEE", "W1", "Sep 30, 2021"],
                         ["1", "BOB LEE", "W2", "Sept. 3, 2020"],
                         ["2", "ACME INC", "W3", "March 2, 2016"]]  # fmt: skip
    assert [text_date(r[3]) for r in table[1:]] == ["2021-09-30", "2020-09-03", "2016-03-02"]
    assert text_date("Decimal 5, 2020") is None
    cfg = _cfg(tmp_path, api="html", url="https://t.test/top.htm", portal=None, dataset=None,
               county_fips="36001", state="NY", released_on=None, text_dates=["filed_date"],
               date_field="filed_date", uid="warrant_id",
               parties=[{"role": "debtor", "name": "taxpayer_name",
                         "split": " AND/OR "}])  # fmt: skip
    out = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"top.htm": page})
    inst = {r["instrument_number"]: str(r["recorded_on"]) for t, r in out if t == "instrument"}
    assert inst == {"W1": "2021-09-30", "W2": "2020-09-03", "W3": "2016-03-02"}
    assert {r["raw_name"] for t, r in out if t == "party"} >= {"ANN LEE", "BOB LEE", "ACME INC"}


def test_html_row_left_open_ends_at_the_next_row() -> None:
    from equity.adapters.liens import html_tables

    page = (b"<table><thead><tr><th>Name</th><th>Amount</th><tbody>"
            b"<tr><td>ACME INC</td><td>$2.00</td></tr><tr></tr>"
            b"<tr><td>BETA LLC</td><td>$1.00</td></tr></table>")  # fmt: skip
    (table,), _ = html_tables(page)
    assert table == [["Name", "Amount"], ["ACME INC", "$2.00"], [], ["BETA LLC", "$1.00"]]
    # a table inside an open row's cell: the outer row's cells never join the inner table
    nested = b"<table><tr><td>OUTER</td><td><table><tr><td>INNER</td></tr></table></td></tr>"
    assert html_tables(nested)[0] == [[], [["INNER"]]]


def test_html_lines_reads_fixed_width_text_and_refuses_a_line_it_cannot_read() -> None:
    from equity.adapters.liens import html_lines

    line = r"^(?:[0-9]{3}-[0-9]{2}-[0-9]{4} )?(.*?) {2,}(.*?) *\$([0-9,.]+)"
    page = (b"<p>Notice $1.00</p><pre><code>ACME &amp; SONS   P1-2, 3  $1,250.63\n\n"
            b"000-00-0000 TRUST  4-A-12  $2.00\n</code></pre>"
            b"<pre>BETA LLC  9  $3</pre>")  # fmt: skip
    assert html_lines(page, ["owner", "map", "due"], line) == [
        ["owner", "map", "due"], ["ACME & SONS", "P1-2, 3", "1,250.63"],
        ["TRUST", "4-A-12", "2.00"], ["BETA LLC", "9", "3"]]  # fmt: skip
    with pytest.raises(ValueError, match="line 1 does not match"):
        html_lines(b"<pre>ACME INC owes nothing</pre>", ["owner", "map", "due"], line)


def _trailed(pdf: bytes) -> bytes:
    """The test PDF with the trailer every real file has (pdfminer needs its /Root)."""
    return pdf.replace(b"\n%%EOF", b"\ntrailer <</Root 1 0 R/Size 8>>\n%%EOF")


def test_pdfminer_engine_reads_the_same_table() -> None:
    from equity.adapters.pdf_table import page_texts, pdf_engine, pdf_table

    lines = [(36, 680, "Taxpayer Name"), (200, 680, "Address"), (400, 680, "Liability"),
             (36, 668, "ACME \\(DE\\) LLC \\001"), (200, 668.5, "1 MAIN ST"),
             (410, 668, "$1,000.00"), (36, 656, "BEE INC"), (420, 656, "$5.00")]  # fmt: skip
    for packed in (False, True):
        pdf = _trailed(_pdf(lines, objstm=packed))
        with pdf_engine("pdfminer"):
            mined = pdf_table(pdf, "Taxpayer Name")
            runs = page_texts(pdf)
        assert mined == pdf_table(pdf, "Taxpayer Name") == [
            ["Taxpayer Name", "Address", "Liability"],
            ["ACME (DE) LLC Z", "1 MAIN ST", "$1,000.00"],
            ["BEE INC", "", "$5.00"]]  # fmt: skip
        assert all(t.end is not None for t in runs)
    with pytest.raises(ValueError, match="pdf_engine"), pdf_engine("ocr"):
        pass


def test_pdfminer_reads_only_the_pages_asked_for() -> None:
    from equity.adapters.pdf_table import page_texts, pdf_engine

    pdf = _trailed(_pdf([(36, 680, "ONE")]))
    with pdf_engine("pdfminer", [1]):
        assert [(t.text, t.page) for t in page_texts(pdf)] == [("ONE", 0)]
    with pdf_engine("pdfminer", [2, 3]):
        assert page_texts(pdf) == []
    with pdf_engine("pdfminer"):  # the choice ends with its block
        assert len(page_texts(pdf)) == 1
    for name, pages in (("builtin", [1]), ("pdfminer", [0]), ("pdfminer", [])):
        with pytest.raises(ValueError, match="pages"), pdf_engine(name, pages):
            pass


def test_glyph_runs_split_at_gaps_and_add_spaces() -> None:
    from types import SimpleNamespace

    from equity.adapters.pdf_table import _glyph_run

    def g(ch: str, x: float, w: float = 5.0) -> SimpleNamespace:
        return SimpleNamespace(get_text=lambda: ch, matrix=(1, 0, 0, 1, x, 100.0),
                               x1=x + w, size=10.0)  # fmt: skip

    # O-W-N-E-R drawn touching, then a 4-point step: one run, a space put in the step.
    run = [g("O", 0), g("W", 5), g("N", 10), g("E", 15), g("R", 20), g("X", 29)]
    t = _glyph_run(run, 2, 0.25)
    assert (t.text, t.x, t.y, t.page, t.end) == ("OWNER X", 0.0, 100.0, 2, 34.0)
    # A drawn space glyph is kept as it is, with no extra space.
    assert _glyph_run([g("A", 0), g(" ", 5), g("B", 12)], 0, 0.25).text == "A B"


def test_lien_config_chooses_the_pdf_engine(tmp_path: Path) -> None:
    pdf = _trailed(_pdf([(300, 700, "Balance as of 09/30/2026"), (36, 680, "Taxpayer Name"),
                         (200, 680, "Address"), (400, 680, "Liability"), (36, 668, "ACME LLC"),
                         (200, 668, "1 MAIN ST"), (410, 668, "$1,000.00")]))  # fmt: skip
    out = {}
    for engine in ("builtin", "pdfminer"):
        cfg = _cfg(tmp_path, api="pdf", url="https://d.test/list.pdf", header="Taxpayer Name",
                   portal=None, dataset=None, parcel=None, county_fips="10", state="DE",
                   released_on=None, as_of={"field": "as_of", "after": "Balance as of"},
                   date_field="as_of", uid="taxpayer_name", amount="liability",
                   pdf_engine=engine,
                   parties=[{"role": "debtor", "name": "taxpayer_name",
                             "address": {"line1": "address"}}])  # fmt: skip
        rows = _rows_of(lien_adapter_for(load_lien_config(cfg)), {"list.pdf": pdf})
        (inst,) = [r for t, r in rows if t == "instrument"]
        out[engine] = (str(inst["recorded_on"]), str(inst["principal_amount"]))
    assert out["builtin"] == out["pdfminer"] == ("2026-09-30", "1000.00")


def test_facts_keep_published_status_as_instrument_facts(tmp_path: Path) -> None:
    facts = {"hearing_status": "status", "paid_amount": "paid", "penalty_imposed": "penalty",
             "compliance_status": "compliance", "charge_description": "charge"}  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, facts=facts)))
    rows = [
        {"ticket": "T1", "docketed": "2026-10-01", "due": "300", "status": "DOCKETED",
         "paid": "0", "penalty": "300", "compliance": "Penalty Due", "charge": " NO  PERMIT ",
         "last": "ROE LLC", "boro": "BRONX", "block": "1", "lot": "2"},
        {"ticket": "T2", "docketed": "2026-10-02", "due": "0", "status": "PAID IN FULL",
         "paid": "1,250.50", "penalty": "", "compliance": "All Terms Met",
         "last": "DOE LLC", "boro": "BRONX", "block": "1", "lot": "3"},
    ]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    out = [r.row for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
           if r.table == "instrument_fact"]  # fmt: skip
    got = {(r["record_key"], r["fact"]): (r["value_num"], r["value_text"], r["source_field"])
           for r in out}  # fmt: skip
    assert got[("T1", "hearing_status")] == (None, "DOCKETED", "status")
    assert got[("T1", "charge_description")] == (None, "NO PERMIT", "charge")
    assert got[("T1", "paid_amount")][0] == 0  # a zero paid amount is a fact, not a gap
    assert got[("T2", "hearing_status")][1] == "PAID IN FULL"
    assert str(got[("T2", "paid_amount")][0]) == "1250.50"
    assert ("T2", "penalty_imposed") not in got  # blank: no row
    assert ("T2", "charge_description") not in got  # field missing from the row: no row
    assert all(r["value_date"] is None for r in out)


def test_a_lapse_date_is_the_maturity_date_and_9999_is_none(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, lapse_date="lapse")))
    rows = [{"ticket": "A", "docketed": "2026-01-05T00:00:00", "lapse": "2031-01-05T00:00:00",
             "last": "X"},
            {"ticket": "B", "docketed": "2026-01-05T00:00:00", "lapse": "9999-12-31T00:00:00",
             "last": "Y"},
            {"ticket": "C", "docketed": "2026-01-05T00:00:00", "last": "Z"}]  # fmt: skip
    body = json.dumps({"rows": rows}).encode()
    inst = {r.row["instrument_number"]: r.row for r in cls().normalize(
        Fetched(cls.source_id, "x", AT, 200, body, "")) if r.table == "instrument"}  # fmt: skip
    assert {k: v["maturity_date"] for k, v in inst.items()} == {
        "A": datetime(2031, 1, 5, tzinfo=UTC).date(), "B": None, "C": None}  # fmt: skip


def test_us_short_date_reads_two_digit_years() -> None:
    from datetime import date

    from equity.adapters.liens import us_short_date

    today = date(2026, 12, 10)
    assert us_short_date("02/02/21", today) == "2021-02-02"
    assert us_short_date(" 6/3/25 ", today) == "2025-06-03"
    assert us_short_date("01/15/27", today) == "2027-01-15"  # within a year of today
    assert us_short_date("03/04/98", today) == "1998-03-04"  # 2098 is past: 1998
    assert us_short_date("02/30/21", today) is None
    assert us_short_date("2/2/2021", today) == "2021-02-02"  # four digits: as printed
    assert us_short_date("9/23/2098", today) == "2098-09-23"  # never moved back a century
    assert us_short_date("2/2/202", today) is None
    assert us_short_date(None, today) is None


def test_xlsx_table_negative_sheet_counts_from_the_last_tab() -> None:
    from equity.adapters.liens import xlsx_table

    book = _xlsx([], sheets=[("OCT", [["first"]]), ("NOV", [["second"]]), ("DEC", [["third"]])])
    assert xlsx_table(book, -1) == [["third"]]
    assert xlsx_table(book, -3) == xlsx_table(book, 0) == [["first"]]


def test_a_csv_with_carriage_return_line_ends_is_read_row_by_row() -> None:
    # data.milwaukee.gov serves its Accela vacant building CSV with bare CR line ends.
    rows = csv_table(b'"A","B"\r"1","x\ny"\r"2","z"\r')
    assert rows == [["A", "B"], ["1", "x\ny"], ["2", "z"]]
    assert csv_table(b"A,B\r\n1,2\r\n") == csv_table(b"A,B\n1,2\n") == [["A", "B"], ["1", "2"]]


def test_csv_table_selects_columns_and_keeps_matching_rows() -> None:
    data = b'"A"|"B"|"D"\r\n"1"|"x"|"2009-10-01"\r\n"2"|"y"|"2010-01-04"\r\n"short"\r\n'
    assert csv_table(data, "|", ["D", "A"], {"D": "^20[1-9]"}) == [["D", "A"], ["2010-01-04", "2"]]
    assert csv_table(data, "|", keep={"A": "1"}) == [["A", "B", "D"], ["1", "x", "2009-10-01"]]
    with pytest.raises(LienConfigError, match="columns missing"):
        csv_table(data, "|", ["Z"])


def _ucc_cfg(tmp_path: Path, **over: Any) -> Path:
    """A CT-style UCC list: one row per party pair, amendments naming their original."""
    parties = [
        {"role": "debtor", "name": "debtor", "address": {"line1": "d_addr", "city": "d_city",
                                                          "state": "d_st", "zip": "d_zip"}},
        {"role": "creditor", "name": "secured"},
    ]  # fmt: skip
    amendments = {
        "field": "kind", "originals": ["ORIG FIN STMT"], "uid": "number", "original": "orig",
        "map": {"CONTINUATION": ["EXTENSION", "extends"], "TERMINATION": ["RELEASE", "releases"],
                "ASSIGNMENT": ["ASSIGNMENT", "assigns"]},
        "default": ["MODIFICATION", "modifies"],
    }  # fmt: skip
    base = {"uid": "orig", "doc_type": "FIXTURE_FILING", "doc_type_raw": {"field": "kind"},
            "date_field": "accepted", "lapse_date": "lapse", "amount": None,
            "released_on": None, "parcel": None, "county_fips": "09", "parties": parties,
            "amendments": amendments}  # fmt: skip
    return _cfg(tmp_path, **{**base, **over})


def test_amendments_are_instruments_linked_to_their_original(tmp_path: Path) -> None:
    from equity.schema.ids import stable_id

    cls = lien_adapter_for(load_lien_config(_ucc_cfg(tmp_path)))
    row = {
        "orig": "0001",
        "debtor": "ACME LLC",
        "d_addr": "1 MAIN ST",
        "d_city": "HARTFORD",
        "d_st": "CT",
        "d_zip": "06103",
        "secured": "FIRST BANK",
        "lapse": "2031-02-09",
    }
    rows = [
        {**row, "kind": "ORIG FIN STMT", "number": "0001", "accepted": "2006-02-09"},
        {**row, "kind": "CONTINUATION", "number": "0009", "accepted": "2010-12-09"},
        {**row, "kind": "AMENDMENT", "number": "0012", "accepted": "2015-12-09"},
        {**row, "kind": "ASSIGNMENT", "number": "0015", "accepted": "2020-10-19",
         "secured": "SECOND BANK"},
        {**row, "kind": "TERMINATION", "number": "0020", "accepted": "2025-09-02"},
        {**row, "kind": "TERMINATION", "number": "0021"},  # no date: skipped like a filing
    ]  # fmt: skip
    out = list(cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                       json.dumps({"rows": rows}).encode(), "")))  # fmt: skip
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert sorted(inst) == ["0001", "0009", "0012", "0015", "0020"]
    orig = stable_id(cls.source_id, "lien", "0001")
    assert inst["0001"]["instrument_uid"] == orig
    assert (inst["0001"]["doc_type"], str(inst["0001"]["maturity_date"])) == (
        "FIXTURE_FILING", "2031-02-09")  # fmt: skip
    got = {n: (inst[n]["doc_type"], inst[n]["doc_type_raw"], str(inst[n]["recorded_on"]),
               inst[n]["maturity_date"]) for n in ("0009", "0012", "0015", "0020")}  # fmt: skip
    assert got == {"0009": ("EXTENSION", "CONTINUATION", "2010-12-09", None),
                   "0012": ("MODIFICATION", "AMENDMENT", "2015-12-09", None),
                   "0015": ("ASSIGNMENT", "ASSIGNMENT", "2020-10-19", None),
                   "0020": ("RELEASE", "TERMINATION", "2025-09-02", None)}  # fmt: skip
    refs = sorted((r.row["from_uid"], r.row["ref_type"]) for r in out
                  if r.table == "instrument_ref" and r.row["to_uid"] == orig)  # fmt: skip
    assert refs == sorted([(inst["0009"]["instrument_uid"], "extends"),
                           (inst["0012"]["instrument_uid"], "modifies"),
                           (inst["0015"]["instrument_uid"], "assigns"),
                           (inst["0020"]["instrument_uid"], "releases")])  # fmt: skip
    assert len({r["instrument_uid"] for r in inst.values()}) == 5
    names = {r.row["party_id"]: r.row["raw_name"] for r in out if r.table == "party"}
    by_inst: dict[str, list[tuple[str, str]]] = {}
    for r in out:
        if r.table == "instrument_party":
            by_inst.setdefault(r.row["instrument_uid"], []).append(
                (r.row["role"], names[r.row["party_id"]])
            )
    # The original keeps its debtor; an amendment carries only the secured party it prints.
    assert sorted(by_inst[orig]) == [("creditor", "FIRST BANK"), ("debtor", "ACME LLC")]
    assert by_inst[inst["0015"]["instrument_uid"]] == [("creditor", "SECOND BANK")]
    assert all(role == "creditor" for uid, ps in by_inst.items() if uid != orig
               for role, _ in ps)  # fmt: skip
    kinds = {r.row["record_key"]: r.row["record_type"] for r in out if r.table == "source_record"}
    assert kinds["0001"] == "lien" and kinds["0015"] == "amendment"


def test_a_partial_release_with_no_parcel_loads_without_a_link(tmp_path: Path) -> None:
    """Connecticut: 49 UCC rows are partial releases of collateral and name no parcel; the
    schema refuses such a link, and one of them stopped the whole source (1985)."""
    from equity.schema.ids import stable_id

    cfg = yaml.safe_load(_ucc_cfg(tmp_path).read_text())
    cfg["amendments"]["map"]["PARTIAL RELEASE"] = ["PARTIAL_RELEASE", "partial_release"]
    cls = lien_adapter_for(load_lien_config(_ucc_cfg(tmp_path, amendments=cfg["amendments"])))
    row = {"orig": "0001", "debtor": "ACME LLC", "secured": "FIRST BANK"}
    rows = [
        {**row, "kind": "ORIG FIN STMT", "number": "0001", "accepted": "1984-02-09"},
        {**row, "kind": "PARTIAL RELEASE", "number": "0009", "accepted": "1985-06-11"},
        {**row, "kind": "CONTINUATION", "number": "0010", "accepted": "1985-07-11"},
    ]
    fetched = Fetched(cls.source_id, "x", AT, 200, json.dumps({"rows": rows}).encode(), "")
    con = duckdb.connect()
    migrate(con, lambda: AT)
    load_fetched(con, cls(), fetched, tmp_path / "raw", lambda: AT)
    kinds = dict(con.execute("SELECT instrument_number, doc_type FROM instrument").fetchall())
    assert kinds["0009"] == "PARTIAL_RELEASE" and len(kinds) == 3
    assert con.execute("SELECT ref_type FROM instrument_ref").fetchall() == [("extends",)]
    ((code, detail),) = con.execute("SELECT issue_code, detail FROM data_issue").fetchall()
    assert code == "partial_release_scope_ambiguous"
    assert json.loads(detail)["target"] == stable_id(cls.source_id, "lien", "0001")


def test_a_filing_s_maturity_date_is_the_latest_lapse_its_rows_print(tmp_path: Path) -> None:
    """Oregon: the filing's first entry (monthly list) and the current secured-party list
    print different lapse dates once a continuation is filed: the later one is the filing's."""
    cls = lien_adapter_for(load_lien_config(_ucc_cfg(tmp_path)))
    rows = [{"orig": "7", "kind": "ORIG FIN STMT", "accepted": "2021-05-01",
             "lapse": "2026-05-01", "debtor": "ACME LLC", "secured": "BANK"},
            {"orig": "7", "kind": "ORIG FIN STMT", "accepted": "2021-05-01",
             "lapse": "2031-05-01", "secured": "BANK"}]  # fmt: skip
    out = list(cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                       json.dumps({"rows": rows}).encode(), "")))  # fmt: skip
    inst = [r.row for r in out if r.table == "instrument"]
    assert [(i["instrument_number"], str(i["maturity_date"])) for i in inst] == [
        ("7", "2031-05-01")]  # fmt: skip


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"amendments": {"field": "kind"}}, "amendments needs"),
        ({"amendments": {"field": "k", "originals": ["O"], "uid": "n", "original": "o",
                         "map": {"X": ["LAPSE", "extends"]}}}, "doc_type, ref_type"),
        ({"amendments": {"field": "k", "originals": ["O"], "uid": "n", "original": "o",
                         "default": ["EXTENSION", "continues"]}}, "doc_type, ref_type"),
        ({"also_datasets": [{"dataset": "wxyz-9999", "rename": {"a": "b"}}]}, "also_datasets"),
        ({"single_partition": True, "also_datasets": [{"dataset": "wxyz-9999"}]},
         "also_datasets"),
    ],
)  # fmt: skip
def test_amendment_and_also_dataset_config_checks(
    tmp_path: Path, over: dict[str, Any], message: str
) -> None:
    with pytest.raises(LienConfigError, match=message):
        load_lien_config(_cfg(tmp_path, **over))


def test_also_datasets_rows_join_the_fetch_renamed(tmp_path: Path) -> None:
    """Oregon: the current secured-party list (another dataset) is read in the same fetch,
    renamed into the monthly list's fields, so a filing's rows from both are one instrument."""
    parties = [
        {"role": "debtor", "name": "entity", "when": {"party_type": "DB"}},
        {"role": "creditor", "name": "entity", "when": {"party_type": "SP"}},
    ]
    also = [{"dataset": "wxyz-9999", "where": "fn not like '%-%'",
             "rename": {"fn": "ticket", "filed": "docketed", "lapse": "lapse",
                        "sp": "entity"},
             "const": {"party_type": "SP", "kind": "INITIAL"}}]  # fmt: skip
    amendments = {"field": "kind", "originals": ["INITIAL"], "uid": "ticket",
                  "original": "orig"}  # fmt: skip
    cfg = _cfg(tmp_path, parties=parties, parcel=None, county_fips="41", released_on=None,
               amount=None, single_partition=True, lapse_date="lapse", doc_type="FIXTURE_FILING",
               amendments=amendments, also_datasets=also)  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    monthly = [
        {"ticket": "500", "kind": "INITIAL", "docketed": "2026-11-02", "lapse": "2031-11-02",
         "party_type": "DB", "entity": "ACME LLC"},
        {"ticket": "100-4", "orig": "100", "kind": "AMENDMENT", "docketed": "2026-11-05",
         "lapse": "2032-03-03", "party_type": "SP", "entity": "BANK NA"},
    ]  # fmt: skip
    current = [
        {"fn": "100", "filed": "1992-03-03", "lapse": "2032-03-03", "sp": "BANK NA",
         "other": "dropped"},
        {"fn": "500", "filed": "2026-11-02", "lapse": "2031-11-02", "sp": "LENDER INC"},
    ]  # fmt: skip
    a = cls(_client({"/resource/abcd-1234": json.dumps(monthly).encode(),
                     "/resource/wxyz-9999": json.dumps(current).encode()}))  # fmt: skip
    fetched = a.fetch(FetchRequest({"file": "all"}))
    body = json.loads(fetched.content)
    assert body["also"] == ["wxyz-9999"] and len(body["rows"]) == 4
    assert {
        "ticket": "100",
        "docketed": "1992-03-03",
        "lapse": "2032-03-03",
        "entity": "BANK NA",
        "party_type": "SP",
        "kind": "INITIAL",
    } in body["rows"]
    out = list(a.normalize(fetched))
    inst = {r.row["instrument_number"]: r.row for r in out if r.table == "instrument"}
    assert {k: (v["doc_type"], str(v["recorded_on"]), str(v["maturity_date"]))
            for k, v in inst.items()} == {
        "100": ("FIXTURE_FILING", "1992-03-03", "2032-03-03"),
        "500": ("FIXTURE_FILING", "2026-11-02", "2031-11-02"),
        "100-4": ("MODIFICATION", "2026-11-05", "None")}  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in out if r.table == "party"}
    on_500 = sorted((r.row["role"], names[r.row["party_id"]]) for r in out
                    if r.table == "instrument_party"
                    and r.row["instrument_uid"] == inst["500"]["instrument_uid"])  # fmt: skip
    assert on_500 == [("creditor", "LENDER INC"), ("debtor", "ACME LLC")]
    ref = next(r.row for r in out if r.table == "instrument_ref")
    assert (ref["from_uid"], ref["to_uid"], ref["ref_type"]) == (
        inst["100-4"]["instrument_uid"], inst["100"]["instrument_uid"], "modifies")  # fmt: skip


def test_an_excluded_dataset_drops_the_rows_it_still_lists(tmp_path: Path) -> None:
    """Norfolk: past years' sales files, less the sales the current file (its own source) lists."""
    same = {"ticket": "ticket", "docketed": "docketed"}
    also = [{"dataset": "wxyz-9999", "rename": same},
            {"dataset": "curr-0001", "rename": same, "exclude": True}]  # fmt: skip
    cfg = _cfg(tmp_path, parties=[], parcel=None, county_fips="51710", released_on=None,
               amount=None, uid=["ticket", "docketed"], single_partition=True,
               also_datasets=also)  # fmt: skip

    def rows(*pairs: tuple[str, str]) -> bytes:
        return json.dumps([{"ticket": t, "docketed": d} for t, d in pairs]).encode()

    a = lien_adapter_for(load_lien_config(cfg))(_client({
        "/resource/abcd-1234": rows(("1", "2015-01-01"), ("2", "2016-01-01")),
        "/resource/wxyz-9999": rows(("1", "2018-01-01"), ("2", "2016-01-01")),
        "/resource/curr-0001": rows(("1", "2020-01-01"), ("2", "2016-01-01"))}))  # fmt: skip
    fetched = a.fetch(FetchRequest({"file": "all"}))
    kept = [(r["ticket"], r["docketed"]) for r in json.loads(fetched.content)["rows"]]
    assert kept == [("1", "2015-01-01"), ("1", "2018-01-01")]


def _land_use_cfg(tmp_path: Path, **over: Any) -> Path:
    """A land-use case list keyed by an appraisal district's map id (Austin's shape): the id
    is looked up in the county's parcel layer for the roll's property id."""
    base: dict[str, Any] = dict(
        state="TX", date_field="filed", uid="folder", doc_type="OTHER",
        doc_type_raw={"field": ["sub_type", "case_type"]}, amount=None, released_on=None,
        parties=[], single_partition=True,
        facts={"case_status": "status", "case_status_on": "status_date",
               "case_approved_on": "approved", "zoning_from": "zone_now",
               "zoning_requested": "zone_asked", "lots_proposed": "lots"},
        enrich={"arcgis": "https://e.test/MapServer/0", "key": "geo_id", "field": "tcad",
                "columns": ["PROP_ID"], "unique": True},
        parcel={"kind": "pin", "field": ["PROP_ID", "tcad"], "county_fips": "48453",
                "match": "R?\\d{1,7}", "rewrite": {"pattern": "^R0*", "replace": ""}},
    )  # fmt: skip
    base.update(over)
    return _cfg(tmp_path, **base)


LAND_USE_ROWS = [
    {"folder": "1", "filed": "2026-03-02T00:00:00.000", "case_type": "Zoning",
     "sub_type": "Zoning/Rezoning", "status": "Approved", "status_date": "2026-11-04T00:00:00.000",
     "approved": "2026-11-04T00:00:00.000", "zone_now": "SF-3", "zone_asked": "MF-4",
     "lots": "12", "tcad": "0133380125"},
    {"folder": "2", "filed": "2026-03-03", "case_type": "Zoning", "status": "In Review",
     "status_date": "not recorded", "approved": "", "tcad": "R063380"},
    {"folder": "3", "filed": "2026-03-04", "case_type": "Zoning", "status": "Closed",
     "tcad": "0999999999"},
    {"folder": "4", "filed": "2026-03-05", "case_type": "Zoning", "status": "Closed",
     "tcad": "0555555555"},
]  # fmt: skip
CROSSWALK = {"features": [
    {"attributes": {"geo_id": "0133380125", "PROP_ID": 129534}},
    {"attributes": {"geo_id": "0999999999", "PROP_ID": 700001}},
    {"attributes": {"geo_id": "0999999999", "PROP_ID": 700002}},
]}  # fmt: skip


def test_land_use_cases_tie_through_a_crosswalk_and_keep_their_facts(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(_land_use_cfg(tmp_path)))
    out = _rows_of(cls, {"resource/abcd-1234": json.dumps(LAND_USE_ROWS).encode(),
                         "e.test/MapServer/0/query": json.dumps(CROSSWALK).encode()})  # fmt: skip
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    lots = {(r["record_key"], r["parcel_uid"]) for t, r in out if t == "instrument_parcel"}
    # the map id names one property; 'R' + the property id ties directly; a map id naming two
    # properties, or none, ties no lot
    assert lots == {("1", "48453-129534"), ("2", "48453-63380")}
    assert {k: v["doc_type_raw"] for k, v in inst.items()} == {
        "1": "Zoning/Rezoning", "2": "Zoning", "3": "Zoning", "4": "Zoning"}  # fmt: skip
    assert {v["doc_type"] for v in inst.values()} == {"OTHER"}
    facts = {(r["record_key"], r["fact"]): (r["value_text"], r["value_num"], r["value_date"])
             for t, r in out if t == "instrument_fact"}  # fmt: skip
    from datetime import date

    assert facts[("1", "case_status_on")] == (None, None, date(2026, 11, 4))
    assert facts[("1", "case_approved_on")][2] == date(2026, 11, 4)
    assert facts[("1", "zoning_requested")][0] == "MF-4"
    assert facts[("1", "lots_proposed")][1] == 12
    assert facts[("2", "case_status")][0] == "In Review"
    assert ("2", "case_status_on") not in facts  # not a date: no row
    assert ("2", "case_approved_on") not in facts  # blank: no row


def test_enrich_without_unique_keeps_the_first_match(tmp_path: Path) -> None:
    spec = {"arcgis": "https://e.test/MapServer/0", "key": "geo_id", "field": "tcad",
            "columns": ["PROP_ID"]}  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_land_use_cfg(tmp_path, enrich=spec)))
    out = _rows_of(cls, {"resource/abcd-1234": json.dumps(LAND_USE_ROWS).encode(),
                         "e.test/MapServer/0/query": json.dumps(CROSSWALK).encode()})  # fmt: skip
    lots = {(r["record_key"], r["parcel_uid"]) for t, r in out if t == "instrument_parcel"}
    assert ("3", "48453-700001") in lots


def test_enrich_where_looks_up_only_the_rows_it_names(tmp_path: Path) -> None:
    """One county of a statewide layer: its account numbers repeat from county to county."""
    from urllib.parse import parse_qs, urlsplit

    from equity.adapters.http import PoliteClient

    spec = {"arcgis": "https://e.test/MapServer/0", "key": "geo_id", "field": "tcad",
            "columns": ["PROP_ID"], "where": "county='PARK'"}  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_land_use_cfg(tmp_path, enrich=spec)))
    asked: list[str] = []

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> Any:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "resource/abcd-1234" in url:
            return 200, json.dumps(LAND_USE_ROWS).encode(), ""
        asked.append(parse_qs(urlsplit(url).query)["where"][0])
        return 200, json.dumps(CROSSWALK).encode(), ""

    a = cls(PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None))
    a.fetch(FetchRequest({"file": "all"}))
    assert asked and all(w.startswith("(county='PARK') AND geo_id IN (") for w in asked)


def test_enrich_whole_layer_reads_the_crosswalk_once_per_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.adapters import liens

    monkeypatch.setattr(liens, "ENRICH_LOOKUP_MAX", 1)
    monkeypatch.setattr(liens, "_ARCGIS_TABLES", {})
    spec = {"arcgis": "https://e.test/MapServer/0", "key": "geo_id", "field": "tcad",
            "columns": ["PROP_ID"], "unique": True, "whole_layer": True}  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_land_use_cfg(tmp_path, enrich=spec)))
    seen: list[str] = []
    rows = json.dumps(LAND_USE_ROWS).encode()

    def client() -> Any:
        from equity.adapters.http import PoliteClient

        def transport(url: str, headers: Mapping[str, str], timeout: float) -> Any:
            if url.endswith("robots.txt"):
                return 404, b"", ""
            seen.append(url)
            if "resource/abcd-1234" in url:
                return 200, rows, ""
            assert "where=1%3D1" in url and "resultOffset=0" in url  # the layer, read whole
            return 200, json.dumps(CROSSWALK).encode(), ""

        return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)

    for _ in range(2):  # a second source in the same process reads no layer page
        a = cls(client())
        out = [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest({"file": "all"})))]
        lots = {(r["record_key"], r["parcel_uid"]) for t, r in out if t == "instrument_parcel"}
        assert lots == {("1", "48453-129534"), ("2", "48453-63380")}
    assert sum("e.test" in u for u in seen) == 1


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"parcel": {"kind": "pin", "field": "x", "county_fips": "48453", "match": "R(\\d"}},
         "parcel match is not a regex"),
        ({"enrich": {"arcgis": "https://e.test/0", "key": "k", "field": "f", "columns": ["c"],
                     "unique": "yes"}}, "true/false"),
        ({"enrich": {"carto": "https://c.test/sql", "table": "t", "key": "k", "field": "f",
                     "columns": ["c"], "whole_layer": True}}, "need an arcgis"),
        ({"enrich": {"carto": "https://c.test/sql", "table": "t", "key": "k", "field": "f",
                     "columns": ["c"], "where": "x=1"}}, "need an arcgis"),
    ],
)  # fmt: skip
def test_land_use_config_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(LienConfigError, match=message):
        load_lien_config(_land_use_cfg(tmp_path, **over))


def test_pdf_blocks_end_opens_the_next_record_on_the_next_line() -> None:
    """A list whose records end with their amount: an owner printed over two lines stays whole
    though the account number that `start` looks for is on the second."""
    pdf = _pdf([
        (30, 700, "NOTICE OF SALE"), (30, 690, "OWNER, ACCOUNT, AMOUNT"),
        (30, 680, "DOE, ANN;R0000001;LOT 1;"), (30, 670, "---- $10.00"),
        (30, 660, "LONG FAMILY REVOCABLE TRUST AND"), (30, 650, "ROE;R0000002;LOT 2; $1,020.50"),
        (30, 640, "POE, AL;R0000003;LOT 3; $3.00"), (30, 630, "CALL THE OFFICE"),
    ])  # fmt: skip
    spec = {"start": ";R[0-9]{7};", "end": r"\$[0-9,]+\.[0-9]{2}\s*$",
            "fields": {"owner": "^(.+?);R", "account": ";(R[0-9]{7});",
                       "amount": r"\$([0-9,.]+)$"}}  # fmt: skip
    assert pdf_block_rows(pdf, spec)[1:] == [
        ["DOE, ANN", "R0000001", "10.00"],
        ["LONG FAMILY REVOCABLE TRUST AND ROE", "R0000002", "1,020.50"],
        ["POE, AL", "R0000003", "3.00"],
    ]
    del spec["end"]
    assert [r[0] for r in pdf_block_rows(pdf, spec)[1:]] == ["ROE"]


def _zip_member(name: str, content: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, content)
    return buf.getvalue()


def _fixture_rows(source_id: str) -> list[dict[str, Any]]:
    """The instrument rows of a source's recorded fixture."""
    cls = next(c for c in [*all_lien_adapters(), *all_deed_adapters()] if c.source_id == source_id)
    raw = (
        Path(__file__).parents[1] / "fixtures" / "adapters" / source_id / "limit-25.json"
    ).read_bytes()
    a = cls()
    fetched = Fetched(source_id, "u", datetime(2026, 12, 23, tzinfo=UTC), 200, raw,
                      "application/json")  # fmt: skip
    return [dict(r.row) for r in a.normalize(fetched) if r.table == "instrument"]


def test_xml_table_reads_attributes_and_refuses_a_dtd() -> None:
    xml = (b'<?xml version="1.0"?><Rows><Row Parcel_No="1" Name="A &amp; B" />'
           b'<Other Parcel_No="9" /><Row Parcel_No="2" Tax_Year="2025" /></Rows>')  # fmt: skip
    assert xml_table(xml, "Row") == [["Parcel_No", "Name", "Tax_Year"], ["1", "A & B", ""],
                                     ["2", "", "2025"]]  # fmt: skip
    assert xml_table(xml, "Row", ["name"]) == [["Name"], ["A & B"], [""]]
    assert xml_table(xml, "Nope") == []
    with pytest.raises(LienConfigError, match="DTD"):
        xml_table(b'<!DOCTYPE x [<!ENTITY a "b">]><Rows/>', "Row")


def test_latest_only_drops_earlier_years_lists() -> None:
    """Clinton's file prints the 2023, 2024 and 2025 delinquent lists; only 2025's is owed."""
    cls = next(c for c in all_lien_adapters() if c.source_id == "oh.clinton.delinquent_taxes")
    row = ('<Parcel_Delinquent_List Parcel_Number="{p}" Tax_Year="{y}" Owner_Name="LEE ANN" '
           'Polsub_Name="{t}" Amount="{a}" />')  # fmt: skip
    rows = [("1", "2024", "X", "10.00"), ("1", "2025", "X", "12.00"), ("1", "2025", "Y", "12.00"),
            ("2", "2024", "X", "99.00")]  # fmt: skip
    xml = "<L>" + "".join(row.format(p=p, y=y, t=t, a=a) for p, y, t, a in rows) + "</L>"
    kept = cls()._file_rows(_zip_member("Parcel Delinquent List.xml", xml.encode()))
    assert [(r["parcel_number"], r["tax_year"], r["amount"]) for r in kept] == [
        ("1", "2025", "12.00"), ("1", "2025", "12.00")]  # fmt: skip


def test_auditor_transfers_carry_book_and_page_and_drop_filler_dates() -> None:
    cls = next(c for c in all_deed_adapters() if c.source_id == "oh.logan.auditor_transfers")
    row = ('<Parcel_Transfer Property_ID="{i}" Parcel_Number_U="01" Conveyance_ID="7" '
           'Date_Conveyed="{d} 12:00:00 AM" Instrument="{k}" />')  # fmt: skip
    rows = [("1", "1/1/1990", "WARRANTY DEED"), ("2", "11/1/1990", "AFFIDAVIT"),
            ("3", "6/11/0309", "WARRANTY DEED")]  # fmt: skip
    xml = "<L>" + "".join(row.format(i=i, d=d, k=k) for i, d, k in rows) + "</L>"
    kept = cls()._file_rows(_zip_member("Parcel Transfer.xml", xml.encode()))
    assert [(r["property_id"], r["date_conveyed"]) for r in kept] == [("2", "1990-11-01")]
    deeds = _fixture_rows("oh.logan.auditor_transfers")
    assert deeds
    assert all(d["book_type"] == ("DEED" if d["book"] else None) for d in deeds)
    assert any(d["book"] and d["page"] for d in deeds)
    assert not any(d["book"] == "0" for d in deeds)  # '0' is the file's blank


def test_a_recording_number_in_the_volume_column_is_the_instrument_number() -> None:
    """Huron's volume column holds '284' (with a page) on old rows and '201703140001432' on new."""
    cls = next(c for c in all_deed_adapters() if c.source_id == "oh.huron.auditor_transfers")
    rows = json.loads((Path(__file__).parents[1] / "fixtures" / "adapters" / cls.source_id
                       / "limit-25.json").read_text())["rows"]  # fmt: skip
    rows = [
        {**rows[0], "conveyance_id": "1", "deed_volume": "201703140001432", "deed_page": ""},
        {**rows[0], "conveyance_id": "2", "deed_volume": "284", "deed_page": "95"},
        {**rows[0], "conveyance_id": "3", "deed_volume": "", "deed_page": "",
         "consideration": "270032703000100"},
    ]  # fmt: skip
    fetched = Fetched(cls.source_id, "u", datetime(2026, 12, 23, tzinfo=UTC), 200,
                      json.dumps({"rows": rows}).encode(), "application/json")  # fmt: skip
    deeds = [r.row for r in cls().normalize(fetched) if r.table == "instrument"]
    seen = [(d["instrument_number"], d["book"], d["page"]) for d in deeds]
    assert ("201703140001432", None, None) in seen
    assert [(book, page) for _, book, page in seen if book] == [("284", "95")]
    assert len({d["instrument_uid"] for d in deeds}) == 3
    assert deeds[-1]["consideration"] is None  # a parcel number typed into the price


def test_a_workbook_keeps_only_the_selected_columns() -> None:
    """Ottawa's sheet also names contacts the config does not map: they are never read."""
    raw = Path(__file__).parents[1] / "fixtures" / "adapters" / "oh.ottawa.auditor_transfers"
    cls = next(c for c in all_deed_adapters() if c.source_id == "oh.ottawa.auditor_transfers")
    for row in json.loads((raw / "limit-25.json").read_text())["rows"]:
        assert set(row) <= set(cls.config["select"])


def test_mailing_address_lines_shift_down_under_a_care_of_line(tmp_path: Path) -> None:
    from equity.adapters.liens import mail_lines

    assert mail_lines(["1 MAIN ST", "SUSANVILLE CA 96130", "", None]) == (
        "1 MAIN ST",
        "SUSANVILLE CA 96130",
    )
    assert mail_lines(["C/O TESTOWNER", "2 OAK AVE", "RENO NV 89501-1234", ""]) == (
        "2 OAK AVE",
        "RENO NV 89501-1234",
    )
    assert mail_lines(["C/O TESTOWNER", "RENO NV 89501"]) == (None, "RENO NV 89501")
    assert mail_lines(["RENO NV 89501"]) == (None, "RENO NV 89501")
    assert mail_lines(["", None]) == (None, None)


def test_an_unindented_line_continues_the_name_above(monkeypatch: pytest.MonkeyPatch) -> None:
    """A report that starts each name with a space prints a long name's overrun without one."""
    names = [" TESTOWNER REVOCABLE LIVING ", "TRUST ", " TESTOWNER TWO  "]
    drawn = [liens.Text(0.0, 100.0 - 10 * i, s, 0) for i, s in enumerate(["2026000001 ", *names])]
    monkeypatch.setattr(liens, "page_texts", lambda _pdf: drawn)
    spec = {"start": "^[0-9]{10}", "line_sep": "~", "join_unindented": True,
            "fields": {"who": "^[0-9]{10}~(.+)"}}  # fmt: skip
    assert pdf_block_rows(b"", spec)[1:] == [["TESTOWNER REVOCABLE LIVING TRUST~TESTOWNER TWO"]]


def test_pdf_costs_keeps_only_lines_that_add_up(monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters import liens

    def line(y: float, lot: str, case: str, *money: str) -> list[Text]:
        xs = (566.0, 631.0, 693.0)
        return [Text(35.0, y - 9, lot, 0), Text(181.0, y, f"{case} 12 TEST ST", 0),
                Text(448.0, y, "Cleanup", 0),
                *(Text(x, y + 1, m, 0) for x, m in zip(xs, money, strict=True))]  # fmt: skip

    runs = [
        *line(500, "782305131024", "HLTH-2022-000001", "$1,450.00", "$35.00", "$1,485.00"),
        # a misread digit: the costs do not add up to the total
        *line(450, "782305131025", "HLTH-2022-000002", "$150.00", "$35.00", "$195.00"),
        # a parcel number the scan garbled
        *line(400, "7823O5131026", "HLTH-2022-000003", "$150.00", "$35.00", "$185.00"),
        Text(693.0, 300.0, "$2,000.00", 0),  # the schedule's total: no case, no parcel
    ]
    monkeypatch.setattr(liens, "page_texts", lambda pdf: runs)
    spec = {"id": r"[A-Z]{4}-\d{4}-\d{6}", "parcel": r"(?<!\d)\d{12}(?!\d)", "parcel_max_x": 130,
            "address_max_x": 395, "cost_min_x": 540, "total_min_x": 665}  # fmt: skip
    assert liens.pdf_cost_rows(b"", spec, "s1") == [
        ["file", "id", "parcel", "address", "amount"],
        ["s1", "HLTH-2022-000001", "782305131024", "12 TEST ST", "1485.00"],
    ]


def test_closed_on_keeps_the_reason_a_source_gives(tmp_path: Path) -> None:
    closed = [{"field": "vacated", "reason": "vacated"}, {"field": "expires", "reason": "expired"}]
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, closed_on=closed)))
    rows = [
        {"ticket": "V1", "docketed": "2020-01-05T00:00:00.000", "last": "TESTOWNER ONE",
         "vacated": "2021-02-01T00:00:00.000"},
        {"ticket": "E1", "docketed": "2010-01-05T00:00:00.000", "last": "TESTOWNER TWO",
         "expires": "2020-01-05T00:00:00.000"},
        {"ticket": "F1", "docketed": "2020-01-05T00:00:00.000", "last": "TESTOWNER THREE",
         "expires": "2030-01-05T00:00:00.000"},  # not yet expired on the day it was read
        {"ticket": "B1", "docketed": "2020-01-05T00:00:00.000", "last": "TESTOWNER FOUR",
         "vacated": "2019-01-01T00:00:00.000"},  # a date before filing closes nothing
    ]  # fmt: skip
    body = json.dumps({"dataset": "abcd-1234", "where": "1=1", "rows": rows}).encode()
    out = [(r.table, dict(r.row)) for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200,
                                                                   body, ""))]  # fmt: skip
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert set(inst) == {"V1", "V1-VACATED", "E1", "E1-EXPIRED", "F1", "B1"}
    assert (inst["V1-VACATED"]["doc_type"], inst["V1-VACATED"]["doc_type_raw"],
            str(inst["V1-VACATED"]["recorded_on"])) == ("RELEASE", "test judgment vacated",
                                                       "2021-02-01")  # fmt: skip
    assert inst["E1-EXPIRED"]["doc_type_raw"] == "test judgment expired"
    refs = {(r["from_uid"], r["to_uid"], r["ref_type"]) for t, r in out if t == "instrument_ref"}
    uid = {k: v["instrument_uid"] for k, v in inst.items()}
    assert refs == {(uid["V1-VACATED"], uid["V1"], "releases"),
                    (uid["E1-EXPIRED"], uid["E1"], "releases")}  # fmt: skip
    with pytest.raises(LienConfigError, match="closed_on"):
        load_lien_config(_cfg(tmp_path, closed_on=[{"field": "x", "reason": "Not A Word"}]))


@pytest.mark.parametrize(
    ("source", "row", "uids"),
    [
        # the same key as the county's own parcel layer; made-up numbers
        ("oh.guernsey.delinquent_taxes", {"property_number": "99-0001234.500"},
         ["39059-990001234500"]),
        ("oh.guernsey.delinquent_taxes", {"property_number": "99-0012"}, [None]),
        ("oh.marion.sheriff_sales", {"parcel": "99-000123.4500", "parcel_2": "990001234600"},
         ["39101-99-000123.4500", "39101-99-000123.4600", None, None]),
        ("tn.montgomery.tax_sale_results", {"map_parcel": "099Z A 001.00"},
         ["47125-063099ZA00100"]),
        ("tn.chattanooga.delinquent_tax_suit_2024", {"map_parcel": "999Z Z 016"},
         ["47065-033999ZZ01600"]),
    ],
)  # fmt: skip
def test_list_parcel_numbers_use_the_parcel_layers_key(
    source: str, row: dict[str, str], uids: list[str | None]
) -> None:
    path = Path(__file__).parents[2] / "config" / "liens" / f"{source}.yaml"
    adapter = lien_adapter_for(load_lien_config(path))()
    assert [uid for uid, _ in adapter._parcels(row)] == uids


def test_oath_judgments_paid_in_full_are_marked_satisfied() -> None:
    """The real config: 'All Terms Met' with no balance left is paid; a balance or another
    status is still owed."""
    cls = lien_adapter_for(load_lien_config(Path("config/liens/ny.nyc.oath.judgments.yaml")))

    def row(ticket: str, balance: str | None, compliance: str | None) -> dict[str, Any]:
        return {
            "ticket_number": ticket,
            "date_judgment_docketed": "2025-01-15T00:00:00.000",
            "balance_due": balance,
            "compliance_status": compliance,
            "respondent_last_name": "ACME LLC",
            "issuing_agency": "DEPT OF SANITATION",
        }

    rows = [row("1", "0", "All Terms Met"), row("2", None, "All Terms Met"),
            row("3", "250.00", "All Terms Met"), row("4", "300.00", "Penalty Due"),
            row("5", "0", None)]  # fmt: skip
    a = cls(_client({"/resource/jz4z-kudi": json.dumps(rows).encode()}))
    f = a.fetch(FetchRequest({"from": "2025-01-01", "to": "2025-02-01"}))
    raw = {r.row["instrument_number"]: r.row["doc_type_raw"] for r in a.normalize(f)
           if r.table == "instrument"}  # fmt: skip
    assert raw == {"1": "OATH docketed judgment (satisfied)",
                   "2": "OATH docketed judgment (satisfied)", "3": "OATH docketed judgment",
                   "4": "OATH docketed judgment", "5": "OATH docketed judgment"}  # fmt: skip
