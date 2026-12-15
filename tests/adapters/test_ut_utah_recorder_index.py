"""Utah County (UT) Recorder entry index: day list + detail pages. Offline."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.ut import utah_recorder_index as m
from equity.adapters.ut.utah_recorder_index import (
    UtahRecorderIndex,
    load_config,
    money,
    parse_day,
    parse_detail,
    us_date,
)
from equity.schema.enums import DOC_TYPES, REF_TYPES

AT = datetime(2026, 12, 9, 20, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "ut.utah.recorder_index"


def _row(entry: str, code: str, p1: str, p2: str, year: str = "2026") -> str:
    return f"""
        <tr valign="top" bgcolor="#F3F3F3">
          <td width="66" align="right"><a href="document.asp?avEntry={entry}&avYear={year}"
            >{entry}-{year}</a><br>
            <span class="style1"></span>	</td>
          <td>12/1/2026 8:34:50 AM<br></td>
          <td>{code}</td>
          <td>{p1}</td>
          <td>{p2}</td>
        </tr>"""


DAY = (
    "<h1>Document Recordings for: 12/01/2026</h1><table><tr><td>Entry # </td><td>Recorded</td>"
    "<td>KOI</td><td>Party 1 (Grantor) </td><td>Party 2 (Grantee) </td></tr>"
    + _row("100", "D TR", "DOE, JANE", "TEST BANK NA")
    + _row("101", "REC", "TEST BANK NA", "DOE, JANE")
    + _row("102", "J LN", "ROE, RICHARD", "TEST FINANCE LLC")
    + _row("103", "DC", "ROE, RICHARD", "WHOM OF INTEREST")
    + _row("104", "NL", "TEST MINING CO", "WHOM OF INTEREST")
    + _row("105", "D TR", "ROE, RICHARD", "TEST BANK NA")
    + '</table><a href="EntryRecForm.asp">New Search</a>'
)


def _detail(
    code: str,
    desc: str,
    grantors: str,
    grantees: str,
    serials: str = "",
    releases: str = "",
    amount: str = "$0.00",
) -> str:
    return f"""<table width="80%" border="0">
      <tr><td align="right">Entry #: </td><td>100-2026</td><td align="right">Recorded:</td>
          <td>12/1/2026 8:31:27 AM</td><td align="right">Pages: 24 </td></tr>
      <tr><td align="right">Instrument Date:</td><td colspan="3">11/25/2026</td>
          <td align="right">Consideration:{amount}</td></tr>
      <tr><td align="right">Kind of Inst: </td><td colspan="3">{code} - {desc}</td>
          <td align="right">Fees:$40.00</td></tr>
      <tr><td align="right" valign="top">Tax Address: </td><td colspan="4">1 MAIN ST<br></td></tr>
      <tr><td align="right" valign="top">Grantor(s):</td><td colspan="4"><p>{grantors}</td></tr>
      <tr><td align="right" valign="top">Grantee(s):</td><td colspan="4">{grantees}</td></tr>
      <tr><td align="right" valign="top">Serial Number(s):</td>
          <td colspan="4">{serials}<br></td></tr>
      <tr><td align="right" valign="top">Tie Entry(s):</td><td colspan="4"></td></tr>
      <tr><td align="right" valign="top">Releases:</td><td colspan="4">{releases}</td></tr>
      <tr><td align="right" valign="top">Abbv Taxing Desc<b style="color: red;">*</b>:</td>
          <td colspan="4">Lot 4 - TEST PLAT A<br><br><p style="color: red;">*Taxing description
          NOT FOR LEGAL DOCUMENTS</p></td></tr></table>"""


def _name(n: str, tag: str = "") -> str:
    return f'<a href="PartyName.asp?avname={n}">{n}</a> {tag}<br>'


def _serial(s: str) -> str:
    return f'<a href="SerialVersions.asp?av_serial={s}">{s}</a>'


DETAILS = {
    ("100", "2026"): _detail(
        "D TR",
        "DEED OF TRUST",
        _name("DOE, JANE") + _name("DOE, JOHN"),
        _name("TEST BANK NA") + _name("TEST TITLE CO", "TEE"),
        _serial("67:227:0464"),
        amount="$426,903.00",
    ),
    ("101", "2026"): _detail(
        "REC",
        "RECONVEYANCE (DEED OF)",
        _name("TEST TITLE CO", "TEE"),
        _name("DOE, JANE", "TEE"),
        _serial("67:227:0464"),
        "<a href='Document.asp?aventry=72885&avyear=2025'>Type R Entry "
        "72885 Year 2025<br> Consideration $1.00",
    ),
    ("102", "2026"): _detail(
        "J LN",
        "JUDGMENT LIEN NOTICE",
        _name("ROE, RICHARD"),
        _name("TEST FINANCE LLC"),
        _serial("99:999:9999"),
        amount="$5,971.90",
    ),
    ("105", "2026"): _detail(
        "D TR",
        "DEED OF TRUST",
        _name("ROE, RICHARD"),
        _name("TEST BANK NA"),
        _serial("99:999:9999"),
    ),
}


class FakeTransport:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(
        self, url: str, headers: Mapping[str, str], timeout: float
    ) -> tuple[int, bytes, str]:
        self.calls.append(url)
        if "EntryRecDate.asp" in url:
            return 200, DAY.encode("latin-1"), "text/html"
        if "document.asp" in url:
            from urllib.parse import parse_qs, urlsplit

            q = parse_qs(urlsplit(url).query)
            page = DETAILS.get((q["avEntry"][0], q["avYear"][0]), "<html>No record</html>")
            return 200, page.encode("latin-1"), "text/html"
        return 404, b"", "text/html"


def _adapter(first_day: date | None = None) -> tuple[UtahRecorderIndex, FakeTransport]:
    t = FakeTransport()
    client = PoliteClient(
        min_interval_s=0, retries=0, transport=t, sleep=lambda _s: None, now=lambda: AT
    )
    a = UtahRecorderIndex(client=client)
    if first_day is not None:
        a.config = dataclasses.replace(a.config, first_day=first_day)
    return a, t


def _norm(body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(UtahRecorderIndex.source_id, "https://x.test/x", AT, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in UtahRecorderIndex().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_helpers() -> None:
    assert us_date("12/1/2026 8:34:50 AM") == date(2026, 12, 1)
    assert us_date("7/30/2026") == date(2026, 7, 30)
    assert us_date("") is None and us_date("2/30/2026") is None
    assert money("$426,903.00") == Decimal("426903.00")
    assert money("$0.00") is None and money("") is None and money("n/a") is None
    assert m.parcel_uid("67:227:0464") == "49049-672270464"


def test_config_maps_to_known_vocabularies() -> None:
    cfg = load_config()
    assert cfg.first_day == date(2016, 12, 10)  # owner decision 2026-12-10: 10 years
    for code, spec in cfg.codes.items():
        assert spec.doc_type in DOC_TYPES, code
        assert spec.ref is None or spec.ref in REF_TYPES, code
        assert code not in cfg.exclude_codes, code
    assert cfg.detail_doc_types <= set(DOC_TYPES)
    assert cfg.codes["D TR"].doc_type == "DEED_OF_TRUST"
    assert cfg.codes["REC"].ref == "releases" and cfg.codes["AS"].ref == "assigns"
    assert cfg.codes["J LN"].doc_type == "JUDGMENT_LIEN"
    assert cfg.codes["N FT LN"].doc_type == "TAX_LIEN_FEDERAL"
    assert {"DC", "DD", "BIRTHCT", "MIL DIS"} <= cfg.exclude_codes
    assert by_source_id("ut.utah.recorder_index") is UtahRecorderIndex


def test_parse_day_and_detail() -> None:
    rows = parse_day(DAY)
    assert [r["entry"] for r in rows] == ["100", "101", "102", "103", "104", "105"]
    assert rows[0] == {
        "entry": "100",
        "year": "2026",
        "recorded": "12/1/2026 8:34:50 AM",
        "code": "D TR",
        "party1": "DOE, JANE",
        "party2": "TEST BANK NA",
    }
    assert not m.day_paginated(DAY)
    assert m.day_paginated(DAY + '<a href="EntryRecDate.asp?page=2">Next</a>')
    d = parse_detail(DETAILS[("101", "2026")])
    assert d is not None
    assert d["kind"] == "REC - RECONVEYANCE (DEED OF)"
    assert d["grantors"] == [{"name": "TEST TITLE CO", "tag": "TEE"}]
    assert d["serials"] == ["67:227:0464"]
    assert d["releases"] == [{"entry": "72885", "year": "2025", "type": "R"}]
    assert d["legal"] == "Lot 4 - TEST PLAT A"
    assert "1 MAIN ST" not in json.dumps(d)  # the tax address is not kept
    assert parse_detail("<html>No record</html>") is None


def test_fetch_reads_details_only_for_kept_doc_types() -> None:
    a, t = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert [e["entry"] for e in body["entries"]] == [
        "100",
        "101",
        "102",
        "104",
        "105",
    ]  # DC dropped
    detail_calls = [u for u in t.calls if "document.asp" in u]
    assert len(detail_calls) == 4  # NL (mining notice) loads from the day list only
    assert "avEntryDate=12%2F01%2F2026" in t.calls[1]
    assert body["entries"][3]["detail"] is None
    f = a.fetch(FetchRequest({"day": "2026-12-01", "limit": "1"}))
    assert [e["entry"] for e in json.loads(f.content)["entries"]] == ["100", "101", "102", "104"]


def test_partitions_need_the_owner_first_day() -> None:
    a, _ = _adapter()
    a.config = dataclasses.replace(a.config, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a, _ = _adapter(first_day=date(2026, 11, 23))
    assert list(a.partitions()) == [  # through 11-25: later days lack parcel serials yet
        {"day": "2026-11-23"},
        {"day": "2026-11-24"},
        {"day": "2026-11-25"},
    ]


def test_normalize_roles_parcels_refs_and_amounts() -> None:
    a, _ = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    out = list((r.table, dict(r.row)) for r in a.normalize(f))
    inst = {r["instrument_uid"].split(":")[1]: r for r in _of(out, "instrument")}
    assert set(inst) == {"2026-100", "2026-101", "2026-102", "2026-104", "2026-105"}
    dtr = inst["2026-100"]
    assert dtr["doc_type"] == "DEED_OF_TRUST" and dtr["principal_amount"] == Decimal("426903.00")
    assert dtr["consideration"] is None and dtr["executed_on"] == date(2026, 11, 25)
    assert dtr["instrument_number"] == "100-2026" and dtr["recorded_seq"] == 100
    assert inst["2026-102"]["doc_type"] == "JUDGMENT_LIEN"
    assert inst["2026-102"]["principal_amount"] == Decimal("5971.90")
    assert inst["2026-104"]["doc_type"] == "OTHER" and inst["2026-104"]["doc_type_raw"] == "NL"
    roles = {(r["instrument_uid"].split(":")[1], r["role"]) for r in _of(out, "instrument_party")}
    assert {
        ("2026-100", "borrower"),
        ("2026-100", "lender"),
        ("2026-100", "trustee"),
        ("2026-101", "trustee"),
        ("2026-101", "borrower"),  # TEE on the borrower side
        ("2026-102", "debtor"),
        ("2026-102", "creditor"),
    } <= roles
    assert ("2026-101", "lender") not in roles
    names = {r["raw_name"] for r in _of(out, "party")}
    assert "DOE, JOHN" in names  # every grantor from the detail page, not just the first
    lots = {
        (r["instrument_uid"].split(":")[1], r["parcel_uid"]) for r in _of(out, "instrument_parcel")
    }
    assert lots == {("2026-100", "49049-672270464"), ("2026-101", "49049-672270464")}
    refs = _of(out, "instrument_ref")
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in refs] == [
        ("ut.utah.recorder_index:2026-101", "ut.utah.recorder_index:2025-72885", "releases")
    ]
    issues = {(r["issue_code"], r["detail"]["entry"]) for r in _of(out, "data_issue")}
    assert ("no_parcel_serial", "2026-105") in issues  # 99:999:9999 is no parcel


def test_normalize_issues() -> None:
    entry = {
        "entry": "7",
        "year": "2026",
        "recorded": "12/1/2026 9:00:00 AM",
        "party1": "A B",
        "party2": "C D",
        "detail": None,
    }
    out = _norm(
        {
            "day": "2026-12-01",
            "paginated": True,
            "entries": [
                {**entry, "code": "ZZZ"},
                {**entry, "entry": "8", "code": "DC"},
                {**entry, "entry": "9", "code": "D TR"},
                {**entry, "entry": "10", "code": "WD", "recorded": "12/31/2026 9:00:00 AM"},
                {
                    **entry,
                    "entry": "11",
                    "code": "P REC",
                    "detail": {
                        "recorded": "",
                        "instrument_date": "",
                        "consideration": "",
                        "kind": "P REC",
                        "grantors": [{"name": "X BANK", "tag": ""}],
                        "grantees": [{"name": "Y Z", "tag": ""}],
                        "serials": ["01:001:0001", "01:001:0002", "BAD"],
                        "ties": [],
                        "releases": [{"entry": "5", "year": "2020", "type": "R"}],
                        "legal": None,
                    },
                },
            ],
        }
    )
    codes = sorted(r["issue_code"] for r in _of(out, "data_issue"))
    assert codes == [
        "day_list_paginated",
        "detail_page_missing",
        "partial_release_scope_ambiguous",
        "recorded_after_retrieval",
        "unknown_doc_code",
        "unparsable_serial",
    ]
    kept = {r["instrument_uid"].split(":")[1]: r["doc_type"] for r in _of(out, "instrument")}
    assert kept == {"2026-7": "OTHER", "2026-9": "DEED_OF_TRUST", "2026-11": "PARTIAL_RELEASE"}
    assert _of(out, "instrument_ref") == []


def test_fixtures_are_scrubbed_and_load() -> None:
    files = sorted(FIX.glob("*.json"))
    assert len(files) >= 3
    tables: set[str] = set()
    for path in files:
        data = json.loads(path.read_text())
        for e in data["entries"]:
            d = e["detail"] or {}
            names = [
                e["party1"],
                e["party2"],
                *(p["name"] for s in ("grantors", "grantees") for p in d.get(s, [])),
            ]
            assert all(not n or n.startswith("TESTOWNER") for n in names), path.name
            legal = d.get("legal")
            assert legal in (None, "Lot 1 - TEST SUBDIVISION") or legal.upper().startswith(
                "NO LEGAL"
            )
        f = Fetched(UtahRecorderIndex.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
        tables |= {r.table for r in UtahRecorderIndex().normalize(f)}
    assert {"instrument", "instrument_party", "instrument_parcel", "instrument_ref"} <= tables
