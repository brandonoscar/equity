"""The identity sources added 2026-12-25: DOL Form 5500 sponsors, IRS PTIN holders, EPA FRS
owners and operators, Texas RRC P-5 organizations and San Diego business tax certificates."""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import zipfile
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.federal import bulk_zip, dol_form5500, epa_frs, irs_ptin
from equity.adapters.federal.dol_form5500 import DOLForm5500
from equity.adapters.federal.epa_frs import EPAFacilityOwners
from equity.adapters.federal.irs_ptin import IRSPtinHolders
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx import rrc_p5
from equity.adapters.tx.rrc_p5 import TXRRCOrganizations

AT = datetime(2026, 12, 25, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
SOURCES = ("us.dol.form5500", "us.irs.ptin_holders", "us.epa.frs.owners_operators",
           "tx.rrc.p5_organizations", "ca.san_diego.businesses")  # fmt: skip


def rows_of(adapter: Adapter, body: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    fetched = Fetched(adapter.source_id, "test", AT, 200, canonical_json(body), "application/json")
    for r in adapter.normalize(fetched):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def roles(out: dict[str, list[dict[str, Any]]]) -> dict[str, tuple[str, str, bool]]:
    """{holder name: (role, title, has an address)}"""
    party = {p["party_id"]: p for p in out.get("party", [])}
    return {party[r["party_id"]]["raw_name"]:
            (r["role"], r["title"], party[r["party_id"]]["address_id"] is not None)
            for r in out.get("business_role", [])}  # fmt: skip


@pytest.mark.parametrize("source_id", SOURCES)
def test_recorded_fixture_is_pseudonymized_and_passes_the_contract(
    source_id: str, empty_db: Any
) -> None:
    from ..test_adapter_contract import check_contract

    cls = by_source_id(source_id)
    paths = sorted((FIXTURES / source_id).glob("*.json"))
    assert paths
    streets = {"addr_1", "addr_2", "loc_1", "loc_2", "mail_1", "mail_2", "admin_1", "admin_2",
               "BUS_ADDR_LINE1", "BUS_ADDR_LINE2", "BUS_ADDR_LINE3", "MAILING_ADDRESS",
               "SUPPLEMENTAL_ADDRESS", "LOCATION_ADDRESS", "SUPPLEMENTAL_LOCATION", "address_no",
               "address_road", "address_po_box", "address_pmb_box"}  # fmt: skip

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in cls.pii_fields and v:
                    assert " TEST ST" in v if k in streets else v.startswith("TESTOWNER"), k
                else:
                    walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    for path in paths:
        walk(json.loads(path.read_text()))
    check_contract(cls, paths, empty_db)


# --- Form 5500 ----------------------------------------------------------------------------


def filing(ein: str, name: str, **more: str) -> dict[str, str]:
    return {"form": "F_5500_SF", "ein": ein, "name": name, "mail_1": "1 MAIN ST",
            "mail_city": "TAMPA", "mail_state": "FL", "mail_zip": "336011234",
            "received": "2025-07-01", "ack": "A1", **more}  # fmt: skip


def test_a_sponsor_is_one_business_named_by_its_newest_filing() -> None:
    out = rows_of(DOLForm5500(), {"outside_names": [], "rows": [
        filing("590000001", "OLD NAME LLC", received="2024-07-01", ack="A0"),
        filing("590000001", "NEW NAME LLC", dba="THE SHOP", last_name="BEFORE INC",
               last_ein="590000009"),
        filing("12", "BAD EIN LLC"),
    ]})  # fmt: skip
    (biz,) = out["business"]
    assert (biz["sos_id"], biz["name"]) == ("EIN:590000001", "NEW NAME LLC")
    assert biz["jurisdiction"] == "12" and biz["valid_from"] == date(2024, 7, 1)
    titles = {n: t for n, (_, t, _) in roles(out).items()}
    assert titles == {"THE SHOP": "doing business as", "OLD NAME LLC": "other sponsor name filed",
                      "BEFORE INC": "last reported plan sponsor (EIN 590000009)"}  # fmt: skip


def test_signers_never_carry_an_address_and_outside_firms_are_left_out() -> None:
    out = rows_of(DOLForm5500(), {"outside_names": ["BULK FILER"], "rows": [
        filing("590000001", "SHOP LLC", admin_signed="JANE TESTOWNER", spons_signed="BULK FILER",
               admin_name="PLANS R US INC", admin_1="9 OAK ST", admin_city="TAMPA",
               admin_state="FL", admin_zip="33602", care_of="JOHN TESTOWNER"),
        filing("590000002", "STORE LLC", admin_signed="PLAN SPONSOR", spons_signed="JSMITH99"),
    ]})  # fmt: skip
    assert roles(out) == {
        "JANE TESTOWNER": ("other", "signed as plan administrator", False),
        "PLANS R US INC": ("other", "plan administrator", True),
        "JOHN TESTOWNER": ("other", "in care of", False),
    }


def test_outside_names_are_those_on_filings_of_more_than_the_limit() -> None:
    rows = [filing(f"59000000{i}", f"CO {i}", admin_signed="Bulk Filer") for i in range(6)]
    rows += [filing("590000001", "CO 1", admin_signed="JANE DOE") for _ in range(9)]
    assert dol_form5500.outside_names(rows) == {"BULK FILER"}  # nine plans, one sponsor: kept


def _csv_zip(form: str, rows: list[dict[str, str]]) -> bytes:
    cols = dol_form5500.COLUMNS[form]
    text = io.StringIO()
    w = csv.DictWriter(text, fieldnames=list(cols.values()))
    w.writeheader()
    for r in rows:
        w.writerow({cols[k]: v for k, v in r.items() if k in cols})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{form.lower()}.csv", text.getvalue())
        zf.writestr("layout.txt", "x")
    return buf.getvalue()


def test_form5500_partitions_cut_by_ein_and_download_each_file_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bulk_zip, "WORK_DIR", tmp_path / "work")
    monkeypatch.setattr(bulk_zip, "MANUAL_DIR", tmp_path / "manual")
    asked: list[str] = []

    def stream(url: str, headers: Mapping[str, str], timeout: float, dest: Path) -> tuple[int, str]:
        asked.append(url)
        form = "F_5500_SF" if "_SF_" in url else "F_5500"
        rows = [filing("590000001", "ONE LLC"), filing("590000002", "TWO LLC")]
        dest.write_bytes(_csv_zip(form, rows if "2025" in url else []))
        return 200, "application/zip"

    client = bulk_zip.DownloadClient(
        transport=lambda u, h, t: (403, b"", ""), stream=stream, sleep=lambda s: None,
        now=lambda: AT)  # fmt: skip
    adapter = DOLForm5500(client)
    parts = list(adapter.partitions())
    assert len(parts) == 100 and parts[1] == {"years": "2025,2024", "ein": "01"}
    got = [json.loads(adapter.fetch(FetchRequest(p)).content)["rows"] for p in parts[:3]]
    assert [sorted({r["name"] for r in rows}) for rows in got] == [[], ["ONE LLC"], ["TWO LLC"]]
    assert len(asked) == 4  # both forms, both years, once


def test_form5500_refuses_a_file_whose_columns_changed() -> None:
    with pytest.raises(RuntimeError, match="SPONS_DFE_EIN"):
        list(dol_form5500.read_form("F_5500", ["ACK_ID,OTHER\n", "1,2\n"]))


# --- PTIN ---------------------------------------------------------------------------------


def test_a_preparer_is_named_for_the_person_not_the_firm() -> None:
    row = {"LAST_NAME": "TESTOWNER", "First_NAME": "JANE", "DBA": "BIG TAX LLC",
           "BUS_ADDR_LINE1": "1 MAIN ST", "BUS_ADDR_CITY": "TAMPA", "BUS_ST_CODE": "FL",
           "BUS_ADDR_ZIP": "33601-1234", "PROFESSION": "CPA"}  # fmt: skip
    out = rows_of(IRSPtinHolders(), {"made": "2026-08-14", "rows": [row, dict(row)]})
    (biz,) = out["business"]
    assert biz["name"] == "JANE TESTOWNER" and biz["valid_from"] == date(2026, 8, 14)
    assert roles(out) == {
        "JANE TESTOWNER": ("other", "tax return preparer (CPA)", True),
        "BIG TAX LLC": ("other", "doing business as", False),
    }


def test_ptin_reads_the_state_files_only_and_not_the_consolidated_ones() -> None:
    page = (b'<a href="/pub/foia/foia-extract-consolidated.zip">all</a>'
            b'<a href="/pub/foia/foia-ohio-extract.zip">OH</a>'
            b'<a href="/pub/foia/foia-extract-Aug25.zip">old</a>'
            b'<a href="/pub/foia/foia-new-york-extract.zip">NY</a>')  # fmt: skip
    client = irs_ptin.BulkClient(
        transport=lambda u, h, t: (404, b"", "") if u.endswith("robots.txt") else (200, page, ""),
        sleep=lambda s: None)  # fmt: skip
    assert list(IRSPtinHolders(client).partitions()) == [{"file": "new-york"}, {"file": "ohio"}]


# --- EPA FRS ------------------------------------------------------------------------------


def test_frs_joins_a_names_rows_and_ends_it_only_when_every_row_ended() -> None:
    def name(who: str, kind: str, **more: str) -> dict[str, str]:
        where = {"MAILING_ADDRESS": "2 OAK ST", "CITY_NAME": "TAMPA", "STATE_CODE": "FL"}
        return {"NAME": who, "AFFILIATION_TYPE": kind, **where, "POSTAL_CODE": "33602", **more}

    site = {"REGISTRY_ID": "110000000001", "PRIMARY_NAME": "TEST DRY CLEANERS",
            "LOCATION_ADDRESS": "1 MAIN ST", "CITY_NAME": "TAMPA", "STATE_CODE": "FL",
            "POSTAL_CODE": "33601", "CREATE_DATE": "01-MAR-00", "names": [
                name("JANE TESTOWNER", "OWNER", END_DATE="01-JAN-10"),
                name("JANE TESTOWNER", "OPERATOR"),
                name("JOHN TESTOWNER", "OWNER", END_DATE="01-JAN-10"),
                name("ANN TESTOWNER", "PERMITTEE"),
                name("BUILDER LLC", "PERMITTEE")]}  # fmt: skip
    out = rows_of(EPAFacilityOwners(), {"state": "fl", "part": 1, "sites": [site]})
    (biz,) = out["business"]
    assert (biz["sos_id"], biz["valid_from"]) == ("FRS:110000000001", date(2000, 3, 1))
    assert roles(out) == {
        "JANE TESTOWNER": ("other", "OPERATOR; OWNER", True),
        "JOHN TESTOWNER": ("other", "OWNER", True),
        "ANN TESTOWNER": ("other", "PERMITTEE", False),  # mostly the permit holder's staff
        "BUILDER LLC": ("other", "PERMITTEE", True),
    }
    ends = sorted(str(r["valid_to"]) for r in out["business_role"])
    assert ends == ["2010-01-01", "None", "None", "None"]


def test_frs_keeps_owners_of_its_part_and_drops_contacts_and_placeholders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bulk_zip, "WORK_DIR", tmp_path / "work")
    who = "REGISTRY_ID,PGM_SYS_ACRNM,PGM_SYS_ID,AFFILIATION_TYPE,{},END_DATE\n"
    path = tmp_path / "work" / EPAFacilityOwners.source_id / "state_combined_de.zip"
    path.parent.mkdir(parents=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("DE_ORGANIZATION_FILE.CSV", who.format("ORG_NAME")
                    + "4,RCRAINFO,X,OWNER,REAL LLC,\n4,RCRAINFO,X,OPERATOR,NOT REQUIRED,\n"
                    + "5,RCRAINFO,X,OWNER,OTHER PART LLC,\n")  # fmt: skip
        zf.writestr("DE_CONTACT_FILE.CSV", who.format("FULL_NAME")
                    + "4,RCRAINFO,X,REGULATORY CONTACT,ANN TESTOWNER,\n"
                    + "8,RCRAINFO,X,REGULATORY CONTACT,BO TESTOWNER,\n")  # fmt: skip
        sites = "REGISTRY_ID,PRIMARY_NAME\n4,SITE FOUR\n5,SITE FIVE\n8,SITE EIGHT\n"
        zf.writestr("DE_FACILITY_FILE.CSV", sites)
    os.utime(path)
    client = bulk_zip.DownloadClient(transport=lambda u, h, t: (404, b"", ""))
    got = EPAFacilityOwners(client).fetch(FetchRequest({"state": "de", "part": "0"}))
    (site,) = json.loads(got.content)["sites"]
    assert site["PRIMARY_NAME"] == "SITE FOUR"
    assert [n["NAME"] for n in site["names"]] == ["REAL LLC"]
    assert epa_frs.PARTS == 4


# --- Texas RRC P-5 ------------------------------------------------------------------------


def _line(kind: str, layout: dict[str, tuple[int, int]], length: int, **values: str) -> bytes:
    line = [" "] * length
    line[:2] = kind.ljust(2)
    for k, v in values.items():
        at, n = layout[k]
        line[at - 1 : at - 1 + n] = v.ljust(n)[:n]
    return "".join(line).encode() + b"\r\n"


ORF = (
    _line("1T", rrc_p5.ORG, 335)
    + _line("A", rrc_p5.ORG, 335, number="000009", name="TEST OIL LLC", status="I",
            addr_1="1 MAIN ST", city="MIDLAND", state="TX", zip="79701", built="19990105",
            inactive="20100630", last_filed="00000000")
    + _line("K", rrc_p5.OFFICER, 301, number="000009", name="TESTOWNER, JANE ANN",
            title="MANAGING MEMBER", addr_1="2 OAK ST", city="MIDLAND", state="TX", zip="79702")
    + _line("K", rrc_p5.OFFICER, 301, number="000009", name="TESTOWNER, BO",
            title="FILING AGENT", addr_1="3 ELM ST", city="AUSTIN", state="TX", zip="78701")
    + _line("P", rrc_p5.ORG, 105)
    + _line("A", rrc_p5.ORG, 335, number="000010", name="OTHER PART INC", status="A")
)  # fmt: skip


def test_p5_reads_organizations_and_officers_of_its_part() -> None:
    orgs = rrc_p5.parse_file(ORF, 1)
    assert [o["name"] for o in orgs] == ["TEST OIL LLC"]
    out = rows_of(TXRRCOrganizations(), {"part": 1, "orgs": orgs})
    (biz,) = out["business"]
    assert (biz["sos_id"], biz["status"], biz["jurisdiction"]) == (
        "RRC-P5:000009", "inactive", "48")  # fmt: skip
    assert (biz["valid_from"], biz["status_date"]) == (date(1999, 1, 5), date(2010, 6, 30))
    assert roles(out) == {
        "TESTOWNER, JANE ANN": ("manager", "MANAGING MEMBER", True),
        "TESTOWNER, BO": ("other", "FILING AGENT", False),  # a consultant, not an owner
    }
    jane = next(p for p in out["party"] if "JANE" in p["raw_name"])
    assert (jane["first_name"], jane["middle"], jane["last_name"]) == ("JANE", "ANN", "TESTOWNER")


@pytest.mark.parametrize(("title", "role"), [
    ("PRESIDENT", "officer"), ("VICE PRESIDENT/MANAGER", "officer"), ("MEMBER", "member"),
    ("TEXAS RESIDENT AGENT", "registered_agent"), ("OWNER", "other"), ("DIRECTOR", "director"),
    (None, "other"),
])  # fmt: skip
def test_p5_roles_come_from_the_title(title: str | None, role: str) -> None:
    assert rrc_p5.role_of(title) == role


def test_p5_posts_the_pages_own_download_button() -> None:
    page = ('<form id="other"><input name="javax.faces.ViewState" value="no" /></form>'
            '<form id="fileList"><a id="fileTable:0:x" href="#">orf850.txt</a>'
            '<a id="fileTable:1:x" href="#">orf850.txt.gz</a>'
            '<input type="hidden" name="javax.faces.ViewState" value="yes=" /></form>')  # fmt: skip
    posted: list[bytes] = []

    def post(url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        posted.append(body)
        return 200, gzip.compress(ORF), "application/force-download"

    client = PoliteClient(
        transport=lambda u, h, t: (404, b"", "") if "robots" in u else (200, page.encode(), ""),
        post_transport=post, sleep=lambda s: None, now=lambda: AT)  # fmt: skip
    adapter = TXRRCOrganizations(client)
    for part in ("1", "2"):
        adapter.fetch(FetchRequest({"part": part}))
    assert len(posted) == 1  # one download serves every part
    assert b"fileTable%3A1%3Ax=fileTable%3A1%3Ax" in posted[0] and b"ViewState=yes%3D" in posted[0]
    with pytest.raises(RuntimeError, match="no longer lists"):
        rrc_p5.form_fields("<html></html>")


def test_matching_reads_them_but_not_the_preparers_list() -> None:
    from equity.matching.resolve import optional_registries

    tx, ca = optional_registries("TX-TRAVIS"), optional_registries("CA")
    assert {"us.dol.form5500", "us.epa.frs.owners_operators"} <= set(tx) & set(ca)
    assert "tx.rrc.p5_organizations" in tx and "tx.rrc.p5_organizations" not in ca
    assert "ca.san_diego.businesses" in ca
    assert "us.irs.ptin_holders" not in tx
