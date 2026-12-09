"""Utah County (UT) Recorder land-records pages: parsing, fetching and normalizing. Offline."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.ut.utah_recorder import (
    DAY_URL,
    DOC_URL,
    UtahCountyRecorder,
    load_config,
    money,
    parcel_id,
    parse_day,
    parse_document,
    us_date,
)

AT = datetime(2026, 12, 9, 15, tzinfo=UTC)
REL_72885 = "<a href='Document.asp?aventry=72885&avyear=2025'>Type R Entry 72885 Year 2025<br>"
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "ut.utah.recorder"


def day_page(rows: list[tuple[str, str, str, str, str]]) -> str:
    out = []
    for entry, koi, p1, p2, recorded in rows:
        out.append(
            f'<tr valign="top" bgcolor="#F3F3F3"><td width="66" align="right">'
            f'<a href="document.asp?avEntry={entry}&avYear=2026">{entry}-2026</a><br>'
            f'<span class="style1"></span>\t</td>\n<td>{recorded}<br></td>\n'
            f"<td>{koi}</td>\n<td>{p1}</td>\n<td>{p2}</td>\n</tr>"
        )
    return "<html><table>" + "".join(out) + "</table></html>"


def doc_page(koi: str, desc: str, *, consideration: str = "$0.00",
             grantors: tuple[str, ...] = ("TESTOWNER AAA",),
             grantees: tuple[str, ...] = ("TESTOWNER BBB LLC",),
             serials: tuple[str, ...] = ("99:999:9999",), releases: str = "",
             ties: str = "", legal: str = "NO LEGAL DESCRIPTION") -> str:  # fmt: skip
    def names(ns: tuple[str, ...]) -> str:
        return "".join(f'<a href="PartyName.asp?avname={n}">{n}</a> <br>' for n in ns)

    ser = "".join(f'<a href="SerialVersions.asp?av_serial={s}">{s}</a><br>' for s in serials)
    return (
        '<table><tr><td align="right">Entry #: </td><td width="74">95170-2026</td>'
        '<td align="right">Recorded:</td><td>12/1/2026 8:34:50 AM</td><td>Pages: 3 </td></tr>'
        '<tr><td align="right">Instrument Date:</td><td colspan="3">8/5/2026</td>'
        f'<td align="right">Consideration:{consideration}</td></tr>'
        f'<tr><td align="right">Kind of Inst: </td><td colspan="3">{koi} - {desc}</td>'
        '<td align="right">Fees:$40.00</td></tr>'
        '<tr><td align="right">Rec Party: </td><td colspan="4">TESTOWNER LAW PC</td></tr>'
        f'<tr><td valign="top">Grantor(s):</td><td colspan="4"><p>{names(grantors)}</td></tr>'
        f'<tr><td valign="top">Grantee(s):</td><td colspan="4">{names(grantees)}</td></tr>'
        f'<tr><td valign="top">Serial Number(s):</td><td colspan="4">{ser}</td></tr>'
        f'<tr><td valign="top">Tie Entry(s):</td><td colspan="4">{ties}</td></tr>'
        f'<tr><td valign="top">Releases:</td><td colspan="4">{releases}</td></tr>'
        '<tr><td valign="top">Abbv Taxing Desc<b>*</b>:</td>'
        f'<td colspan="4">{legal}<br><p>*Taxing description NOT FOR LEGAL DOCUMENTS</p></td></tr>'
        '</table><form action="DocImg.asp"></form>'
    )


class FakeClient:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def now(self) -> datetime:
        return AT

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        p = params or {}
        key = f"day:{p['avEntryDate']}" if url == DAY_URL else f"doc:{p.get('avEntry')}"
        self.calls.append(key)
        assert url in (DAY_URL, DOC_URL)
        return Response(url, 200, self.pages.get(key, "<html></html>").encode("latin-1"),
                        "text/html", AT)  # fmt: skip


def test_helpers() -> None:
    assert us_date("12/1/2026 8:34:50 AM") == date(2026, 12, 1) and us_date("") is None
    assert us_date("13/40/2026") is None
    assert money("$12,293.83") == Decimal("12293.83") and money("Fees:") is None
    assert parcel_id("67:227:0464") == "672270464"
    assert parcel_id("99:999:9999") is None and parcel_id("00:000:0000") is None


def test_parse_day_and_document() -> None:
    rows = parse_day(day_page([("95170", "J DEF", "TESTOWNER AAA", "TESTOWNER BBB LLC",
                                "12/1/2026 8:34:50 AM")]))  # fmt: skip
    assert rows == [{"entry": "95170", "year": "2026", "recorded": "12/1/2026 8:34:50 AM",
                     "koi": "J DEF", "party1": "TESTOWNER AAA",
                     "party2": "TESTOWNER BBB LLC"}]  # fmt: skip
    doc = parse_document(doc_page(
        "REC", "RECONVEYANCE (DEED OF)", grantors=("TESTOWNER BANK CORP",),
        serials=("66:904:0308",),
        releases=REL_72885,
        legal="Lot 308 - TEST SUBDIVISION"))  # fmt: skip
    assert doc is not None
    assert doc["koi"] == "REC" and doc["koi_desc"] == "RECONVEYANCE (DEED OF)"
    assert doc["instrument_date"] == "8/5/2026" and doc["consideration"] == "$0.00"
    assert doc["serials"] == ["66:904:0308"]
    assert doc["releases"] == [{"entry": "72885", "year": "2025", "type": "R"}]
    assert doc["grantors"] == [{"name": "TESTOWNER BANK CORP"}]
    assert doc["legal"] == "Lot 308 - TEST SUBDIVISION"
    assert parse_document("<html>no such entry</html>") is None


def test_capacity_after_a_name_is_kept_apart() -> None:
    page = doc_page("RSUBTEE", "TRUSTEE-SUBSTITUTION & DEED OF RECONV").replace(
        "TESTOWNER AAA</a> <br>", "TESTOWNER AAA</a> SUBTEE<br>"
    )
    doc = parse_document(page)
    assert doc is not None and doc["grantors"] == [{"name": "TESTOWNER AAA",
                                                   "capacity": "SUBTEE"}]  # fmt: skip


def test_config_codes_are_known_doc_types() -> None:
    from equity.schema.enums import DOC_TYPES

    cfg = load_config()
    assert {c.doc_type for c in cfg.codes.values()} <= set(DOC_TYPES)
    assert cfg.codes["J DEF"].doc_type == "JUDGMENT_LIEN"
    assert cfg.codes["D TR"].doc_type == "MORTGAGE" and cfg.codes["REC"].doc_type == "RELEASE"


def test_fetch_keeps_mapped_codes_in_their_window_only() -> None:
    pages = {
        "day:12/1/2026": day_page([
            ("1", "J DEF", "TESTOWNER AAA", "TESTOWNER BBB LLC", "12/1/2026 8:00:00 AM"),
            ("2", "NL", "TESTOWNER MINER", "TESTOWNER CLAIM", "12/1/2026 8:01:00 AM"),
            ("3", "D TR", "TESTOWNER CCC", "TESTOWNER BANK", "12/1/2026 8:02:00 AM"),
        ]),
        "day:1/5/2010": day_page([
            ("4", "J LN", "TESTOWNER DDD", "TESTOWNER EEE LLC", "1/5/2010 9:00:00 AM"),
            ("5", "D TR", "TESTOWNER FFF", "TESTOWNER BANK", "1/5/2010 9:01:00 AM"),
        ]),
        "doc:1": doc_page("J DEF", "JUDGMENT BY DEFAULT", consideration="$9,042.32"),
        "doc:3": doc_page("D TR", "DEED OF TRUST", consideration="$426,903.00",
                          serials=("67:227:0464",)),
        "doc:4": doc_page("J LN", "JUDGMENT LIEN NOTICE", consideration="$5,971.90"),
    }  # fmt: skip
    client = FakeClient(pages)
    ad = UtahCountyRecorder(client)  # type: ignore[arg-type]
    today = json.loads(ad.fetch(FetchRequest({"day": "2026-12-01"})).content)["days"][0]
    assert [e["entry"] for e in today["entries"]] == ["1", "3"]
    assert today["skipped"] == {"NL": 1} and today["listed"] == 3
    old = json.loads(ad.fetch(FetchRequest({"day": "2010-01-05"})).content)["days"][0]
    # Mortgages are loaded from 2016 on (config `since`): an older one is not fetched.
    assert [e["entry"] for e in old["entries"]] == ["4"] and old["skipped"] == {"D TR": 1}
    assert "doc:2" not in client.calls and "doc:5" not in client.calls


def test_month_partitions_run_newest_first_through_the_last_indexed_day() -> None:
    ad = UtahCountyRecorder(FakeClient({}))  # type: ignore[arg-type]
    parts = list(ad.partitions())  # today 2026-12-09: last indexed day 2026-11-25
    assert parts[0] == {"month": "2026-11"} and parts[1] == {"month": "2026-10"}
    assert parts[-1] == {"month": "2005-01"}
    client = FakeClient({})
    UtahCountyRecorder(client).fetch(FetchRequest({"month": "2026-11"}))  # type: ignore[arg-type]
    assert client.calls == [f"day:11/{d}/2026" for d in range(1, 26)]  # through Nov 25
    client = FakeClient({})
    UtahCountyRecorder(client).fetch(FetchRequest({"poll": "x"}))  # type: ignore[arg-type]
    assert client.calls == [f"day:11/{d}/2026" for d in range(19, 26)]


def _norm(entries: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json(
        {
            "partition": "x",
            "days": [
                {"date": "2026-12-01", "entries": entries, "listed": len(entries), "skipped": {}}
            ],
        }
    )
    f = Fetched(UtahCountyRecorder.source_id, "https://x.test/x", AT, 200, body, "")
    ad = UtahCountyRecorder(FakeClient({}))  # type: ignore[arg-type]
    return [(r.table, dict(r.row)) for r in ad.normalize(f)]


def _entry(entry: str, koi: str, page: str) -> dict[str, Any]:
    return {"entry": entry, "year": "2026", "recorded": "12/1/2026 8:34:50 AM", "koi": koi,
            "detail": parse_document(page)}  # fmt: skip


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_normalize_judgment_mortgage_release_and_deed() -> None:
    out = _norm([
        _entry("10", "J DEF", doc_page("J DEF", "JUDGMENT BY DEFAULT", consideration="$9,042.32",
                                       grantors=("TESTOWNER DEBTOR",),
                                       grantees=("TESTOWNER FINANCE LLC",))),
        _entry("11", "D TR", doc_page("D TR", "DEED OF TRUST", consideration="$426,903.00",
                                      serials=("67:227:0464",))),
        _entry("12", "REC", doc_page(
            "REC", "RECONVEYANCE (DEED OF)", serials=("67:227:0464",),
            releases="<a href='Document.asp?aventry=11&avyear=2026'>Type R Entry 11 Year 2026")),
        _entry("13", "WD", doc_page("WD", "WARRANTY DEED", consideration="$10.00",
                                    serials=("67:227:0464",))),
        _entry("14", "MTGE", doc_page("MTGE", "MORTGAGE", consideration="$50,000.00")),
    ])  # fmt: skip
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    j = inst["10-2026"]
    assert j["doc_type"] == "JUDGMENT_LIEN" and j["principal_amount"] == Decimal("9042.32")
    assert j["executed_on"] == date(2026, 8, 5) and j["recorded_on"] == date(2026, 12, 1)
    assert j["doc_type_raw"] == "J DEF - JUDGMENT BY DEFAULT"
    assert inst["11-2026"]["doc_type"] == "MORTGAGE"
    assert inst["11-2026"]["principal_amount"] == Decimal("426903.00")
    assert inst["12-2026"]["doc_type"] == "RELEASE" and inst["12-2026"]["principal_amount"] is None
    deed = inst["13-2026"]
    assert deed["doc_type"] == "DEED" and deed["consideration"] is None  # nominal $10
    # A mortgage with no parcel cannot stand as a parcel-specific lien.
    assert inst["14-2026"]["doc_type"] == "OTHER"
    issues = [r["issue_code"] for r in _of(out, "data_issue")]
    assert issues == ["parcel_specific_without_parcel"]
    lots = {(r["instrument_uid"], r["parcel_uid"]) for r in _of(out, "instrument_parcel")}
    assert ("ut.utah.recorder:11-2026", "49049-672270464") in lots
    assert not any(uid.endswith("10-2026") for uid, _ in lots)  # placeholder serial
    refs = _of(out, "instrument_ref")
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in refs] == [
        ("ut.utah.recorder:12-2026", "ut.utah.recorder:11-2026", "releases")
    ]
    roles = {(p["instrument_uid"], p["role"]) for p in _of(out, "instrument_party")}
    assert ("ut.utah.recorder:10-2026", "debtor") in roles
    assert ("ut.utah.recorder:10-2026", "creditor") in roles
    assert ("ut.utah.recorder:11-2026", "borrower") in roles


def test_renewal_extends_its_tie_entry() -> None:
    tie = "<a href='Document.asp?aventry=777&avyear=2019'>777-2019</a>"
    out = _norm([_entry("20", "J LN RE", doc_page("J LN RE", "JUDGMENT LIEN RENEWAL", ties=tie))])
    refs = _of(out, "instrument_ref")
    assert [(r["to_uid"], r["ref_type"]) for r in refs] == [("ut.utah.recorder:777-2019",
                                                              "extends")]  # fmt: skip



def test_partial_release_without_a_parcel_is_an_issue_not_a_ref() -> None:
    tie = "<a href='Document.asp?aventry=778&avyear=2019'>778-2019</a>"
    out = _norm([_entry("21", "PR J LN", doc_page("PR J LN", "PARTIAL RELEASE", ties=tie))])
    assert _of(out, "instrument_ref") == []
    assert [i["issue_code"] for i in _of(out, "data_issue")] == [
        "partial_release_scope_ambiguous"
    ]

def test_recorded_fixture_normalizes() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(UtahCountyRecorder.source_id, "https://x.test/x", AT, 200, path.read_bytes(), "")
    ad = by_source_id("ut.utah.recorder")(FakeClient({}))  # type: ignore[call-arg]
    out = [(r.table, dict(r.row)) for r in ad.normalize(f)]
    assert _of(out, "instrument") and _of(out, "instrument_party")
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _of(out, "party"))
