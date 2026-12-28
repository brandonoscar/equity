"""Ohio auditors' ISSG extracts: table reading, repeats and zeroes, the rows built from them."""

from __future__ import annotations

import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import issg_extract as issg
from equity.adapters.base import Fetched
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR

CONFIGS = sorted((CONFIG_DIR / "issg").glob("*.yaml"))
OWNER = 'Owner_Contact_Address="PO BOX 1" Owner_Contact_City="TESTVILLE" Owner_Contact_State="OH"'
FILES = {
    "County": '<Row Date="12/10/2026 12:00:00 AM" />',
    "Parcel": f"""
        <Row Property_ID="1" Parcel_Number="01-1" Parcel_Number_U="011"
             Deeded_Name="TESTOWNER ANNE" {OWNER} />
        <Row Property_ID="2" Parcel_Number="01-2" Parcel_Number_U="012"
             Deeded_Name="TESTOWNER BOB" Retired="YES" {OWNER} />""",
    "Parcel Tax": """
        <Row Property_ID="1" Tax_Year="2025" Type="Special Assessments" Project_Number="9"
             Project_Name="TEST SEWER" Gross1st="10.50" Gross2nd="10.50" />
        <Row Property_ID="1" Tax_Year="2025" Type="Special Assessments" Project_Number="8"
             Project_Name="PAID UP" Gross1st="0" Gross2nd="0" />
        <Row Property_ID="1" Tax_Year="2025" Type="Real Estate" Gross1st="500" />""",
    "ManufacturedHome Delinquent List": """
        <Row Property_ID="7" Registration_Number="M7" Tax_Year="2025" Owner_Name="TESTOWNER CY"
             Amount="80.25" />
        <Row Property_ID="7" Registration_Number="M7" Tax_Year="2025" Owner_Name="TESTOWNER CY"
             Amount="80.25" />
        <Row Property_ID="8" Registration_Number="M8" Tax_Year="2025" Owner_Name="TESTOWNER DEE"
             Amount="0.00" />""",
}


def _config(**over: Any) -> issg.IssgConfig:
    values: dict[str, Any] = {
        "county": "Test", "county_fips": "39001", "url": "https://example.test/x.zip",
        "parcel_id": "Parcel_Number_U", "tables": issg.TABLES,
        "terms": {"url": "https://example.test", "summary": "test"},
    }  # fmt: skip
    return issg.IssgConfig(**{**values, **over})


def _extract(tmp_path: Path, **files: str) -> issg.Extract:
    path = tmp_path / "test.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, rows in (FILES | files).items():
            zf.writestr(f"{name}.xml", f"<Rows>{rows}</Rows>")
    return issg.Extract(path, _config())


def test_debts_drop_repeats_and_zeroes(tmp_path: Path) -> None:
    extract = _extract(tmp_path)
    (home,) = extract.manufactured_home_delinquent()
    assert (home["registration"], home["amount"]) == ("M7", "80.25")
    assert home["listed_on"] == "2026-12-10"
    (special,) = extract.special_assessments()
    assert (special["project_name"], special["amount"]) == ("TEST SEWER", "21.00")


def test_an_assessment_becomes_a_lien_on_the_owner_and_parcel(tmp_path: Path) -> None:
    cls = issg._table_adapter(_config(), "special_assessments")
    body = canonical_json({"rows": list(_extract(tmp_path).special_assessments())})
    fetched = Fetched(cls.source_id, "https://example.test", datetime(2026, 12, 23, tzinfo=UTC),
                      200, body, "application/json")  # fmt: skip
    out = list(cls().normalize(fetched))
    (lien,) = [r.row for r in out if r.table == "instrument"]
    assert (lien["doc_type"], lien["doc_type_raw"]) == ("STATUTORY_LIEN", "TEST SEWER")
    assert (lien["recorded_on"], lien["principal_amount"]) == (date(2025, 1, 1), Decimal("21.00"))
    assert len([r for r in out if r.table == "instrument_parcel"]) == 1
    roles = [r.row["role"] for r in out if r.table == "instrument_party"]
    assert sorted(roles) == ["creditor", "debtor"]


def test_a_document_type_declaration_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("County.xml", '<!DOCTYPE r [<!ENTITY a "b">]><r><c Date="&a;"/></r>')
    with pytest.raises(issg.IssgError, match="DTD"):
        issg.Extract(path, _config()).made_on()


def test_workbook_rows_carry_on_over_sheets(tmp_path: Path) -> None:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<worksheet {ns}><sheetData><row><c r="A1" t="s"><v>0</v></c>'
             '<c r="B1" t="s"><v>1</v></c></row><row><c r="B2"><v>{}</v></c></row>'
             "</sheetData></worksheet>")  # fmt: skip
    book = tmp_path / "County.xlsx"
    with zipfile.ZipFile(book, "w") as zf:
        zf.writestr("xl/sharedStrings.xml",
                    f"<sst {ns}><si><t>Tax Year</t></si><si><t>Amount</t></si></sst>")  # fmt: skip
        zf.writestr("xl/worksheets/sheet1.xml", sheet.replace("{}", "5"))
        zf.writestr("xl/worksheets/sheet2.xml", sheet.replace("{}", "6"))
    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(book, "County.xlsx")
    assert list(issg.Extract(path, _config()).rows("County")) == [
        {"Tax_Year": "", "Amount": "5"}, {"Tax_Year": "", "Amount": "6"}]  # fmt: skip


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.stem)
def test_committed_configs_load(path: Path) -> None:
    cfg = issg.load_issg_config(path)
    assert path.stem == f"oh.{cfg.slug}" and cfg.county_fips.startswith("39")
    assert cfg.terms["checked_on"] and cfg.terms["robots_checked_on"]


def test_counties_whose_terms_cannot_be_read_are_held_out() -> None:
    held = {
        cfg.county
        for cfg in map(issg.load_issg_config, sorted(issg.ISSG_DIR.glob("*.yaml")))
        if not cfg.enabled
    }
    assert held == {"Huron", "Logan"}
    built = {a.source_id for a in issg.all_issg_adapters()}
    assert not [s for s in built if s.startswith(("oh.huron.", "oh.logan."))]
