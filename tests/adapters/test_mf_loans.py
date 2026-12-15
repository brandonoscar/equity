"""Federal multifamily loan files: HUD FHA, HUD 202, USDA 514/515 and 538
(equity.adapters.federal.mf_loans)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal import mf_loans as m
from equity.adapters.federal.mf_loans import (
    HudFhaActiveLoans,
    HudFhaTerminatedLoans,
    HudSection202Loans,
    MfLoanError,
    UsdaMfh538Loans,
    UsdaMfh514515Loans,
    jurisdiction,
    zip5,
)
from equity.adapters.http import PoliteClient

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from ..test_fixture_privacy import _walk
from .test_liens import _xlsx

AT = datetime(2026, 12, 15, tzinfo=UTC)
Out = list[tuple[str, dict[str, Any]]]


class _FakeNet:
    """Serves fixed bodies by URL; robots.txt is absent (404)."""

    def __init__(self, bodies: Mapping[str, bytes]) -> None:
        self.bodies = dict(bodies)
        self.urls: list[str] = []

    def __call__(self, url: str, headers: Mapping[str, str], timeout: float
                 ) -> tuple[int, bytes, str]:  # fmt: skip
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        self.urls.append(url)
        if url not in self.bodies:
            return 404, b"not found", "text/html"
        return 200, self.bodies[url], "application/octet-stream"


def _client(net: _FakeNet) -> PoliteClient:
    return PoliteClient(min_interval_s=0.0, transport=net, sleep=lambda s: None)


def _normalize(adapter: m._LoanFile, content: bytes) -> Out:
    fetched = Fetched(adapter.source_id, "https://x/f.xlsx", AT, 200, content,
                      "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in adapter.normalize(fetched)]


def _rows(out: Out, table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _address_of(out: Out, address_id: str | None) -> dict[str, Any]:
    return next(r for r in _rows(out, "address") if r["address_id"] == address_id)


HUD_HEAD = ["HUD PROJECT NUMBER", "PROPERTY NAME", "PROPERTY CITY", "PROPERTY STATE",
            "PROPERTY ZIP", "INITIAL ENDORSEMENT DATE", "ORIGINAL MORTGAGE AMOUNT",
            "MATURITY DATE", "INTEREST RATE", "AMORITIZED PRINCIPAL BALANCE", "HOLDER NAME",
            "HOLDER CITY", "HOLDER STATE", "SERVICER NAME", "SERVICER CITY", "SERVICER STATE",
            "NOT A KEPT COLUMN"]  # fmt: skip
HUD_LOANS = [
    ["00011189", "TESTOWNER APARTMENTS", "WASHINGTON", "DC", "20009", "2006-06-28", "1236100",
     "2041-07-01", "6.15", "830405.87", "TESTOWNER BANK", "EFFINGHAM", "IL", "TESTOWNER BANK",
     "EFFINGHAM", "IL", "x"],
    ["02310034", "TESTOWNER HOUSE", "BOSTON", "MA", "02118", "2030-01-01", "9760000",
     "2048-01-01", "2.65", "6930939.67", "TESTOWNER FUNDING LLC", "ATLANTA", "GA",
     "TESTOWNER SERVICING LLC", "WARRENTON", "VA", "x"],
]  # fmt: skip
ADDR_HEAD = ["property_name_text", "address_line1_text", "address_line2_text",
             "city_name_text", "state_code", "zip_code", "property_id", "fha_number",
             "is_primary_fha_ind"]  # fmt: skip
ADDR_ROWS = [
    ["TESTOWNER APARTMENTS", "1 TEST ST", "", "WASHINGTON", "DC", "20009", "800000001",
     "00011189", "N"],
    ["TESTOWNER APARTMENTS", "2 TEST ST", "", "WASHINGTON", "DC", "20009", "800000002",
     "00011189", "Y"],
    ["TESTOWNER APARTMENTS", "2 TEST ST", "", "WASHINGTON", "DC", "20009", "800000002",
     "00011189", "Y"],  # HUD repeats some rows: kept once
]  # fmt: skip


def _hud_net(file_id: str = "FHA_BF90_RM_A", stated: str = " 2") -> _FakeNet:
    return _FakeNet({
        m.HUD_ACTIVE_URL: _xlsx([[file_id, stated], HUD_HEAD, *HUD_LOANS]),
        m.HUD_ADDRESS_URL: _xlsx([ADDR_HEAD, *ADDR_ROWS]),
        m.HUD_LOANS_PAGE: b'<a href="/sites/default/files/Housing/documents/FHA-BF90-RM-A.xlsx">',
    })  # fmt: skip


def test_fha_loans_join_the_address_file_and_write_no_instrument() -> None:
    adapter = HudFhaActiveLoans(_client(_hud_net()))
    fetched = adapter.fetch(FetchRequest({}))
    body = json.loads(fetched.content)
    assert (body["file_id"], body["stated_rows"], len(body["rows"])) == ("FHA_BF90_RM_A", 2, 2)
    first = body["rows"][0]
    assert first["loan"]["ORIGINAL MORTGAGE AMOUNT"] == "1236100"  # as printed, no ".0"
    assert first["loan"]["MATURITY DATE"] == "2041-07-01"
    assert "NOT A KEPT COLUMN" not in first["loan"]
    assert len(first["addresses"]) == 2  # the repeated address row is kept once
    out = _normalize(adapter, fetched.content)
    assert {t for t, _ in out} == {"source_record", "business", "party", "business_role",
                                   "address"}  # fmt: skip
    biz = {b["sos_id"]: b for b in _rows(out, "business")}
    assert sorted(biz) == ["HUD-FHA-00011189", "HUD-FHA-02310034"]
    dc, ma = biz["HUD-FHA-00011189"], biz["HUD-FHA-02310034"]
    assert (dc["name"], dc["status"], dc["jurisdiction"]) == ("TESTOWNER APARTMENTS", None, "11")
    assert str(dc["valid_from"]) == "2006-06-28"
    street = _address_of(out, dc["principal_address_id"])
    assert (street["line1"], street["zip5"]) == ("2 TEST ST", "20009")  # the primary FHA row
    city = _address_of(out, ma["principal_address_id"])  # no address row: city and ZIP only
    assert (city["line1"], city["city"], city["zip5"]) == (None, "BOSTON", "02118")
    assert str(ma["valid_from"]) == "2026-12-15"  # endorsed after the file was read: capped
    roles = sorted((r["sos_id"], r["title"]) for r in _rows(out, "business_role"))
    assert roles == [("HUD-FHA-00011189", "HOLDER, SERVICER"), ("HUD-FHA-02310034", "HOLDER"),
                     ("HUD-FHA-02310034", "SERVICER")]  # fmt: skip
    holder = next(p for p in _rows(out, "party") if p["raw_name"] == "TESTOWNER FUNDING LLC")
    assert _address_of(out, holder["address_id"])["city"] == "ATLANTA"
    assert {r["record_type"] for r in _rows(out, "source_record")} == {"hud_fha_mf_active_loan"}


def test_fha_file_id_row_count_and_workbook_are_checked() -> None:
    with pytest.raises(MfLoanError, match="rows read, the file states 3"):
        HudFhaActiveLoans(_client(_hud_net(stated="3"))).fetch(FetchRequest({}))
    with pytest.raises(MfLoanError, match="file id"):
        HudFhaActiveLoans(_client(_hud_net(file_id="FHA_BF90_RM_T"))).fetch(FetchRequest({}))
    net = _hud_net()
    net.bodies[m.HUD_ACTIVE_URL] = b"<html>Access denied</html>"
    with pytest.raises(MfLoanError, match="not a workbook"):
        HudFhaActiveLoans(_client(net)).fetch(FetchRequest({}))


def test_fixture_params_pick_rows_by_key_state_and_limit() -> None:
    adapter = HudFhaActiveLoans(_client(_hud_net()))

    def pick(**p: str) -> list[str]:
        rows = json.loads(adapter.fetch(FetchRequest(p)).content)["rows"]
        return [r["loan"]["HUD PROJECT NUMBER"] for r in rows]

    assert pick(keys="02310034,99999999") == ["02310034"]
    assert pick(state="DC") == ["00011189"]
    assert pick(limit="1") == ["00011189"]
    assert list(adapter.partitions()) == [{}]


def test_terminated_loans_carry_the_termination_and_skip_placeholder_names() -> None:
    base = {"HUD PROJECT NUMBER": "07143194", "PROPERTY CITY": "TESTVILLE",
            "PROPERTY STATE": "TX", "PROPERTY ZIP": "75001",
            "INITIAL ENDORSEMENT DATE": "1985-03-01", "MATURITY DATE": "2025-03-01",
            "HOLDER NAME": "TESTOWNER MORTGAGE CO", "SERVICER NAME": "No Data Available",
            "TERMINATION TYPE DESCRIPTION": "Assignment", "TYPE (Claim/Non Claim)": "CLAIM",
            "TERM_DATE": "1999-10-01", "Status": "T"}  # fmt: skip
    rows = [{"loan": base, "addresses": []},
            {"loan": {**base, "ORIGINAL MORTGAGE AMOUNT": "100"}, "addresses": []}]  # fmt: skip
    out = _normalize(HudFhaTerminatedLoans(), json.dumps({"rows": rows}).encode())
    biz = sorted(_rows(out, "business"), key=lambda b: str(b["sos_id"]))
    # The file repeats a project number: numbered, not merged. No name: the number stands in.
    assert [b["sos_id"] for b in biz] == ["HUD-FHA-07143194", "HUD-FHA-07143194~2"]
    assert {b["name"] for b in biz} == {"07143194", "07143194~2"}
    assert {(b["status"], str(b["status_date"])) for b in biz} == {("Assignment", "1999-10-01")}
    assert {b["jurisdiction"] for b in biz} == {"48"}
    assert {r["title"] for r in _rows(out, "business_role")} == {"HOLDER"}  # no "No Data..."
    assert "instrument" not in {t for t, _ in out}


HEAD_202 = ["Hub", "Property Name", "Project Street Address 1", "Project City Address",
            "Project State", "Project Zip Code", "Project Phone Number", "Project FHA Number",
            "Project FHA Number Suffix", "Mortgage Holder Name", "Servicing Mortgagee Name",
            "Initial Endorsement Date", "Loan Maturity Date", "Original Mortgage Amount",
            "Owner Organization Name"]  # fmt: skip
ROW_202 = ["Atlanta", "TESTOWNER HOME", "3 TEST ST", "Raleigh", "NC", "27604", "(919) 555-0100",
           "053HH039", "", "TESTOWNER CAPITAL LLC", "TESTOWNER CAPITAL LLC", "1991-11-22",
           "2032-08-01", "242500", "TESTOWNER HOME, INC."]  # fmt: skip


def test_section_202_names_the_owner_and_drops_the_phone() -> None:
    net = _FakeNet({m.HUD_202_URL: _xlsx([HEAD_202, ROW_202, ROW_202])})
    adapter = HudSection202Loans(_client(net))
    fetched = adapter.fetch(FetchRequest({}))
    rows = json.loads(fetched.content)["rows"]
    assert len(rows) == 2 and "Project Phone Number" not in rows[0]["loan"]
    out = _normalize(adapter, fetched.content)
    assert sorted(b["sos_id"] for b in _rows(out, "business")) == [
        "HUD-202-053HH039", "HUD-202-053HH039~2"]  # fmt: skip
    titles = sorted({(r["sos_id"], r["title"]) for r in _rows(out, "business_role")})
    assert titles == [("HUD-202-053HH039", "HOLDER, SERVICER"), ("HUD-202-053HH039", "OWNER"),
                      ("HUD-202-053HH039~2", "HOLDER, SERVICER"),
                      ("HUD-202-053HH039~2", "OWNER")]  # fmt: skip
    owner = next(p for p in _rows(out, "party") if p["raw_name"] == "TESTOWNER HOME, INC.")
    assert owner["party_kind"] == "org"
    biz = _rows(out, "business")[0]
    assert _address_of(out, biz["principal_address_id"])["line1"] == "3 TEST ST"
    assert str(biz["valid_from"]) == "1991-11-22"


EXIT_HEAD = ["Report Date", "Borrower ID", "Project ID", "State", "Property Name", "City",
             "Zip Code", "Management Name", "Borrower Name", "Borrower Type",
             "Borrower City State", "Loan Amt", "Natural Maturity", "UPB Maturity"]  # fmt: skip
EXIT_ROWS = [
    ["2026-09-30", "000123850", "01", "OH", "TESTOWNER PLACE APT", "LOGAN", "43138",
     "TESTOWNER MANAGER", "TESTOWNER PLACE LP", "Limited Partnership", "MANSFIELD, OH",
     "1274485.63", "2042-09-05", "2042-10-01"],
    ["2026-09-30", "003252484", "01", "AR", "TESTOWNER FARM", "ENGLAND", "72046", "", "",
     "Individual", "", "124000", "2053-06-17", "2052-03-15"],
    ["2026-09-30", "009580195", "01", "ME", "TESTOWNER VILLAGE", "PRINCETON", "4101",
     "", "TESTOWNER VILLAGE INC", "Corporation", "WALLACE, NC", "426420.62", "2040-09-07",
     "2060-08-14"],
]  # fmt: skip
ACTIVE_HEAD = ["Report Date", "#Borrower_ID", "Project_ID", "State_County_FIPS_Code",
               "Project_Name", "Main_Address_Line1", "City", "State_Abbreviation", "Zip_Code",
               "Management_Name"]  # fmt: skip
ACTIVE_ROWS = [
    ["2026-11-17", "000123850", "01", "39073", "TESTOWNER PLACE APT", "1007 TEST ST", "LOGAN",
     "OH", "43138", "TESTOWNER MANAGER"],
    ["2026-11-17", "003252484", "01", "5085", "TESTOWNER FARM", "3486 TEST ST", "ENGLAND",
     "AR", "72046", ""],
]  # fmt: skip
USDA_FILES = m.USDA_DATA + "files/"
EXIT_OLD = USDA_FILES + "MFH/USDA_RD_MFH_Program_Exit-2026-06-30.xlsx"
EXIT_NEW = USDA_FILES + "MFH/USDA_RD_MFH_Program_Exit-2026-09-30.xlsx"
ACTIVE = USDA_FILES + "MFH_Section_515/ActiveProjects/USDA_RD_MFH_Active_Projects-2026-11-17.xlsx"
TRANSFER = (USDA_FILES + "MFH_Section_515/ActiveProjects/"
            "USDA_RD_MFH_Active_Projects-Transfer-2026-11-17.xlsx")  # fmt: skip


def _usda_net() -> _FakeNet:
    page = "".join(f'<a href="{u.removeprefix(m.USDA_DATA)}">x</a>' for u in (EXIT_NEW, EXIT_OLD))
    page_515 = "".join(f'<a href="{u.removeprefix(m.USDA_DATA)}">x</a>' for u in (TRANSFER, ACTIVE))
    return _FakeNet({
        m.USDA_MFH_PAGE: page.encode(), m.USDA_515_PAGE: page_515.encode(),
        EXIT_NEW: _xlsx([EXIT_HEAD, *EXIT_ROWS]), ACTIVE: _xlsx([ACTIVE_HEAD, *ACTIVE_ROWS]),
    })  # fmt: skip


def test_usda_514_515_loans_join_projects_and_load_individuals_without_a_person() -> None:
    net = _usda_net()
    adapter = UsdaMfh514515Loans(_client(net))
    fetched = adapter.fetch(FetchRequest({}))
    assert fetched.request == EXIT_NEW  # the latest dated file the page links
    assert EXIT_OLD not in net.urls and TRANSFER not in net.urls
    body = json.loads(fetched.content)
    assert body["projects_url"] == ACTIVE
    assert all("Management Name" not in r["loan"] for r in body["rows"])
    assert all("Management_Name" not in p for r in body["rows"] for p in r["projects"])
    out = _normalize(adapter, fetched.content)
    biz = {b["sos_id"]: b for b in _rows(out, "business")}
    assert sorted(biz) == ["USDA-MFH-000123850-01", "USDA-MFH-003252484-01",
                           "USDA-MFH-009580195-01"]  # fmt: skip
    oh, ar, me = (biz[f"USDA-MFH-{k}-01"] for k in ("000123850", "003252484", "009580195"))
    assert (oh["jurisdiction"], ar["jurisdiction"], me["jurisdiction"]) == ("39073", "05085", "23")
    assert _address_of(out, oh["principal_address_id"])["line1"] == "1007 TEST ST"
    unjoined = _address_of(out, me["principal_address_id"])  # no active-projects row
    assert (unjoined["line1"], unjoined["city"], unjoined["zip5"]) == (None, "PRINCETON", "04101")
    assert str(oh["valid_from"]) == "2026-09-30" and oh["status"] is None
    roles = sorted((r["sos_id"], r["title"]) for r in _rows(out, "business_role"))
    assert roles == [("USDA-MFH-000123850-01", "BORROWER"), ("USDA-MFH-009580195-01",
                                                             "BORROWER")]  # fmt: skip
    lp = next(p for p in _rows(out, "party") if p["raw_name"] == "TESTOWNER PLACE LP")
    where = _address_of(out, lp["address_id"])
    assert (where["city"], where["state"]) == ("MANSFIELD", "OH")
    assert "TESTOWNER MANAGER" not in json.dumps(out, default=str)


G538 = USDA_FILES + "MFH_Section_538/USDA_RD_MFHG_538_2026-11-18.xls"


def test_usda_538_loans_name_borrower_and_lender_per_loan() -> None:
    loan = {"Report Date": "2026-11-18", "Lender_Name": "TESTOWNER MORTGAGE COMPANY, LLC",
            "Borrower_Name": "TESTOWNER AVE., LP", "Project Name": "TESTOWNER APARTMENTS",
            "Main_Address_Line1": "100 TEST ST", "City": "CLOVERDALE",
            "State Abbreviation": "CA", "Zip_Code": "954250000", "Prj Gls Id Key": "298",
            "Fcly Gls Id Key": "143", "Date_Loan_Closing": "2009-02-06",
            "Loan_Amount": "150000"}  # fmt: skip
    second = {k: v for k, v in loan.items() if k != "Main_Address_Line1"}
    second["Loan_Amount"] = "2150000"  # a second loan to the project, no street line
    rows = [{"loan": loan}, {"loan": second}]
    out = _normalize(UsdaMfh538Loans(), json.dumps({"rows": rows}).encode())
    biz = {b["sos_id"]: b for b in _rows(out, "business")}
    assert sorted(biz) == ["USDA-538-298:143:2009-02-06:150000",
                           "USDA-538-298:143:2009-02-06:2150000"]  # fmt: skip
    first = biz["USDA-538-298:143:2009-02-06:150000"]
    assert first["jurisdiction"] == "06" and str(first["valid_from"]) == "2009-02-06"
    assert _address_of(out, first["principal_address_id"])["zip5"] == "95425"
    other = _address_of(out, biz["USDA-538-298:143:2009-02-06:2150000"]["principal_address_id"])
    assert other["line1"] is None and other["city"] == "CLOVERDALE"
    titles = sorted(r["title"] for r in _rows(out, "business_role"))
    assert titles == ["BORROWER", "BORROWER", "LENDER", "LENDER"]


def test_538_workbook_is_found_on_the_page_and_read() -> None:
    head = ["Report Date", "Lender_Name", "Borrower_Name", "Project Name", "State Abbreviation",
            "Zip_Code", "Prj Gls Id Key", "Fcly Gls Id Key", "Date_Loan_Closing",
            "Loan_Amount"]  # fmt: skip
    row = ["2026-11-18", "TESTOWNER BANK", "TESTOWNER LP", "TESTOWNER APTS", "CA", "954250000",
           "298", "143", "2009-02-06", "150000"]  # fmt: skip
    net = _FakeNet({m.USDA_MFH_PAGE: f'<a href="{G538.removeprefix(m.USDA_DATA)}">'.encode(),
                    G538: _xlsx([head, row])})  # fmt: skip
    adapter = UsdaMfh538Loans(_client(net))
    rows = json.loads(adapter.fetch(FetchRequest({})).content)["rows"]
    assert [r["loan"]["Loan_Amount"] for r in rows] == ["150000"]
    report = adapter.health()
    assert report.ok and report.detail == "USDA_RD_MFHG_538_2026-11-18.xls"


def test_health_reports_a_missing_link() -> None:
    assert HudFhaActiveLoans(_client(_hud_net())).health().ok
    gone = HudFhaActiveLoans(_client(_FakeNet({m.HUD_LOANS_PAGE: b"<html></html>"}))).health()
    assert not gone.ok and "no longer links" in gone.detail
    assert not UsdaMfh538Loans(_client(_FakeNet({}))).health().ok
    assert not HudSection202Loans(_client(_FakeNet({m.HUD_202_PAGE: b""}))).health().ok


def test_zip_and_jurisdiction_helpers() -> None:
    assert [zip5(z) for z in ("20009", "02118", "2118", "954250000", "21180000", "", "1")] == [
        "20009", "02118", "02118", "95425", "02118", None, None]  # fmt: skip
    assert jurisdiction("OH", "39073") == "39073" and jurisdiction("AL", "1001") == "01001"
    assert jurisdiction("DC") == "11" and jurisdiction("XX") == "XX" and jurisdiction(None) == "US"


ADAPTERS = (HudFhaActiveLoans, HudFhaTerminatedLoans, HudSection202Loans, UsdaMfh514515Loans,
            UsdaMfh538Loans)  # fmt: skip
JOIN_KEEP = {UsdaMfh514515Loans: m.USDA_ACTIVE_KEEP, HudFhaActiveLoans: m.HUD_ADDRESS_KEEP,
             HudFhaTerminatedLoans: m.HUD_ADDRESS_KEEP}  # fmt: skip


def test_pii_fields_are_kept_columns_and_fixtures_hold_only_pseudonyms() -> None:
    assert set(ADAPTERS) == set(m.MF_LOAN_ADAPTERS)
    for cls in ADAPTERS:
        kept = set(cls.keep) | set(JOIN_KEEP.get(cls, ()))
        assert set(cls.pii_fields) <= kept, cls.source_id
        paths = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        assert paths, cls.source_id
        for path in paths:
            data = json.loads(path.read_text())
            assert _walk(data, cls.pii_fields) == [], path.name
            assert 1 <= len(data["rows"]) <= 10


def test_recorded_fixtures_load(empty_db: duckdb.DuckDBPyConnection) -> None:
    for cls in ADAPTERS:
        files: list[Path] = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        check_contract(cls, files, empty_db)
