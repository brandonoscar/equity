"""Fayette County (KY) Clerk Daily Notebook: one page of today's instruments. Offline."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.ky import fayette_notebook as m
from equity.adapters.ky.fayette import Code, instrument_uid, load_config
from equity.adapters.ky.fayette_notebook import (
    FayetteDailyNotebook,
    instrument_key,
    last_update,
    parse_notebook,
    us_date,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.schema.enums import DOC_TYPES

AT = datetime(2026, 12, 11, 0, 30, tzinfo=UTC)  # 7:30 pm in Lexington on 2026-12-10
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "ky.fayette.recorder_daily_notebook"
ROLES = {"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary", "creditor",
         "debtor", "assignor", "assignee", "other"}  # fmt: skip


def _name(text: str, red: bool) -> str:
    inner = f'<div style="color:red;">{text}</div>' if red else text
    return f"<td>\n        {inner}\n    </td>"


def _row(
    time: str,
    code: str,
    book: tuple[str, str, str],
    last: str,
    first: str = "",
    red: bool = False,
    num: str = "202612100001",
    day: str = "12/10/2026",
    red_first: bool | None = None,
) -> str:
    bc, bk, pg = book
    return f"""
                <tr>
                    <td>{day}</td>
                    <td>{time}</td>
                    <td>{code}</td>
                    <td>{bc}</td>
                    <td>{bk}</td>
                    <td>{pg}</td>
                    {_name(last, red)}
                    {_name(first, red if red_first is None else red_first)}
                    <td align="center" id="{num}" >
                        <strong>NONE</strong>
                    </td>
                </tr>"""


MTG = ("MB", "5001", "10")
REL = ("RB", "2373", "453")
FED = ("EB", "120", "7")
JUD = ("EB", "120", "9")
EAS = ("DB", "3900", "1")
ODD = ("DB", "3900", "5")
CSL = ("EB", "120", "11")

ROWS = (
    _row("08:10:30 AM", "RELEASE", REL, "TEST BANK, N.A.", num="202612100001")
    + _row("08:10:30 AM", "RELEASE", REL, "DOE", "JANE Q", red=True, num="202612100001")
    + _row("09:00:00 AM", "MORTGAGE", MTG, "DOE", "JANE Q", num="202612100002")
    + _row("09:00:00 AM", "MORTGAGE", MTG, "DOE", "JOHN", num="202612100002")
    + _row("09:00:00 AM", "MORTGAGE", MTG, "DOE", "JOHN", num="202612100002")  # repeated row
    + _row("09:00:00 AM", "MORTGAGE", MTG, "TEST BANK, N.A.", red=True, num="202612100002")
    + _row("09:24:33 AM", "FED LIEN", FED, "ROE", "RICHARD", num="202612100003")
    + _row("09:30:00 AM", "JUDGEMENT LIEN", JUD, "ROE", "RICHARD", num="202612100004")
    + _row("09:30:00 AM", "JUDGEMENT LIEN", JUD, "TEST FINANCE LLC", red=True,
           num="202612100004")
    + _row("10:00:00 AM", "EASEMENT", EAS, "ROE", "RICHARD", num="202612100005")
    + _row("10:00:00 AM", "EASEMENT", EAS, "TEST POWER CO", red=True, num="202612100005")
    + _row("10:05:00 AM", "ZZZ NEW CODE", ODD, "ROE", "RICHARD", num="202612100006")
    + _row("10:06:00 AM", "CHILD SUPP LIEN OUT OF STATE", CSL, "ROE", "RICHARD",
           num="202612100007")
)  # fmt: skip


def _page(rows: str = ROWS, updated: str = "December 10, 2026 02:56:30 PM") -> str:
    return f"""<!DOCTYPE html><head><title>Fayette County Online Records</title></head>
<div class="container"><div class="bodyBlock"><center>
    <b class="heading">Daily Notebook</b><br/>
    <span style="color: blue; font-size: 28px;"> Records Found</span></center>
<div style="color:red;"><h3>Grantees are in red</h3></div>
<div style="float:right;">Last update: {updated}</div>
<table width="100%" class="nonTempTable" border="1" style="border-collapse:collapse;">
    <tr>
        <th>Recording<br/>Date</th><th>Recording<br/>Time</th><th>Instrument Code</th>
        <th>Book Code</th><th>Book#</th><th>Page#</th><th>Last Name</th><th>First Name</th>
        <th>Image</th>
    </tr>
    {rows}
</table></div></div>"""


class FakeTransport:
    def __init__(self, page: str) -> None:
        self.page = page
        self.calls: list[str] = []

    def __call__(
        self, url: str, headers: Mapping[str, str], timeout: float
    ) -> tuple[int, bytes, str]:
        self.calls.append(url)
        if url.endswith("/nontemp.php"):
            return 200, self.page.encode("utf-8"), "text/html; charset=UTF-8"
        return 404, b"<h1>Not Found</h1>", "text/html"  # robots.txt: none


def _adapter(page: str | None = None, now: datetime = AT) -> tuple[FayetteDailyNotebook, Any]:
    t = FakeTransport(_page() if page is None else page)
    client = PoliteClient(
        min_interval_s=0, retries=0, transport=t, sleep=lambda _s: None, now=lambda: now
    )
    return FayetteDailyNotebook(client=client), t


def _norm(body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(FayetteDailyNotebook.source_id, "https://x.test/x", AT, 200,
                canonical_json(body), "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in FayetteDailyNotebook().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _key(uid: str) -> str:
    return uid.split(":", 1)[1]


def test_helpers() -> None:
    assert us_date("12/10/2026") == date(2026, 12, 10)
    assert us_date("") is None and us_date("2/30/2026") is None and us_date("12-10-2026") is None
    assert last_update("Last update: December 10, 2026 02:56:30 PM") == datetime(
        2026, 12, 10, 14, 56, 30, tzinfo=ZoneInfo("America/New_York")
    )
    assert last_update("Last update: soon") is None
    row = {"book_code": "DB", "book": "3900", "page": "1", "inst_num": "202612100005"}
    assert instrument_key(row) == "202612100005"
    assert instrument_key({**row, "inst_num": None}) == "DB-3900-1"
    assert instrument_key({**row, "page": "", "inst_num": None}) is None
    # One uid per recorded document, shared with ky.fayette.recorder_index.
    assert instrument_uid("202612100005") == "ky.fayette.recorder:202612100005"


def test_config_maps_to_known_vocabularies() -> None:
    cfg = load_config()
    assert len(cfg.legend) == 89 and cfg.timezone == "America/New_York"
    for code, spec in cfg.codes.items():
        assert spec.doc_type in DOC_TYPES, code
        assert {spec.grantors, spec.grantees} <= ROLES, code
        assert code in cfg.legend, code  # only labels the clerk publishes are mapped
        assert code not in cfg.exclude_codes, code
    assert cfg.exclude_codes <= set(cfg.legend)
    assert {"CHILD SUPP LIEN OUT OF STATE", "REL SUPPORT LIEN OUT OF STATE"} <= cfg.exclude_codes
    assert cfg.codes["MORTGAGE"] == Code("MORTGAGE", "borrower", "lender")
    assert cfg.codes["RELEASE"] == Code("RELEASE", "lender", "borrower", "releases")
    assert cfg.codes["ASSIGNMENT/MORT"] == Code("ASSIGNMENT", "assignor", "assignee", "assigns")
    assert cfg.codes["FED LIEN"] == Code("TAX_LIEN_FEDERAL", "debtor", "creditor")
    assert cfg.codes["MECHANICS LIEN"] == Code("MECHANICS_LIEN", "creditor", "debtor")
    # 10 index rows: grantors only, persons (TODO(Brandon) in the config: confirm on an image).
    assert cfg.codes["JUDGEMENT LIEN"] == Code("JUDGMENT_LIEN", "debtor", "creditor")
    # Sides that do not separate debtor from creditor: nobody is labeled a debtor by guess.
    assert cfg.codes["STATE TAX LIEN"] == Code("TAX_LIEN_STATE", "other", "other")
    assert cfg.codes["ENC RELEASE"] == Code("RELEASE", "other", "other", "releases")
    assert cfg.codes["LIS PENDENS"] == Code("LIS_PENDENS", "other", "other")
    assert "AGREEMENT TO MTG" not in cfg.codes  # unconfirmed: loads as OTHER
    terms = cfg.notebook.terms
    assert terms["checked_on"] == date(2026, 12, 10) and terms["cost_model"] == "free"
    assert cfg.notebook.url == "https://www.fayettedeeds.com/nontemp.php"
    assert by_source_id("ky.fayette.recorder_daily_notebook") is FayetteDailyNotebook


def test_polled_daily_in_append_mode() -> None:
    rule = refresh.rule_for(FayetteDailyNotebook.source_id, refresh.rules())
    assert rule is not None and rule.mode == "append" and rule.every.total_seconds() == 86400
    assert FayetteDailyNotebook.append_polls


def test_parse_notebook_reads_rows_sides_and_numbers() -> None:
    p = parse_notebook(_page())
    assert p["table"] and p["legend"] and p["header"] == list(m.HEADER)
    assert p["last_update"] == "2026-12-10T14:56:30-05:00" and p["unparsed_rows"] == 0
    rows = p["rows"]
    assert len(rows) == 13
    assert rows[0] == {
        "recorded_date": "12/10/2026",
        "recorded_time": "08:10:30 AM",
        "code": "RELEASE",
        "book_code": "RB",
        "book": "2373",
        "page": "453",
        "last_name": "TEST BANK, N.A.",
        "first_name": "",
        "grantee": False,
        "inst_num": "202612100001",
        "image": "NONE",
    }
    assert rows[1]["grantee"] and (rows[1]["last_name"], rows[1]["first_name"]) == ("DOE", "JANE Q")
    assert [r["grantee"] for r in rows[2:6]] == [False, False, False, True]
    # A row of another shape is counted, not read; one name cell red and one not is flagged.
    odd = _row("11:00:00 AM", "DEED", EAS, "DOE", "JANE", red=True, red_first=False)
    p = parse_notebook(_page(odd + "<tr><td>12/10/2026</td><td>x</td></tr>"))
    assert p["unparsed_rows"] == 1 and p["rows"][0]["side_unclear"] is True
    assert parse_notebook("<html>maintenance</html>")["table"] is False


def test_fetch_checks_the_day_drops_excluded_codes_and_limits() -> None:
    a, t = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-10"}))
    body = json.loads(f.content)
    assert t.calls == ["https://www.fayettedeeds.com/robots.txt",
                       "https://www.fayettedeeds.com/nontemp.php"]  # fmt: skip
    assert body["day"] == "2026-12-10" and body["last_update"] == "2026-12-10T14:56:30-05:00"
    codes = [r["code"] for r in body["rows"]]
    assert "CHILD SUPP LIEN OUT OF STATE" not in codes and len(codes) == 12
    assert f.request == "https://www.fayettedeeds.com/nontemp.php" and f.retrieved_at == AT
    # A refresh poll takes the page as it is; a planned day the page no longer shows is refused.
    assert json.loads(a.fetch(FetchRequest({"poll": "2026-12-12T00:00:00+00:00"})).content)
    with pytest.raises(RuntimeError, match="shows 2026-12-10, not 2026-12-11"):
        a.fetch(FetchRequest({"day": "2026-12-11"}))
    # limit keeps every row of the first N instruments of each code.
    extra = _row("09:05:00 AM", "MORTGAGE", ("MB", "5001", "20"), "ROE", "RICHARD",
                 num="202612100008")  # fmt: skip
    a, _ = _adapter(_page(ROWS + extra))
    rows = json.loads(a.fetch(FetchRequest({"day": "2026-12-10", "limit": "1"})).content)["rows"]
    assert [r["page"] for r in rows if r["code"] == "MORTGAGE"] == ["10", "10", "10", "10"]
    assert len(rows) == 12


def test_fetch_refuses_a_changed_page() -> None:
    a, _ = _adapter(_page().replace("Grantees are in red", "Legend"))
    with pytest.raises(RuntimeError, match="legend is gone"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))
    a, _ = _adapter(_page().replace("<th>Book Code</th>", "<th>Book Type</th>"))
    with pytest.raises(RuntimeError, match="unexpected page"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))


def test_partition_is_the_clerks_today() -> None:
    a, _ = _adapter()
    assert list(a.partitions()) == [{"day": "2026-12-10"}]  # 00:30 UTC is still the 10th in KY
    a, _ = _adapter(now=datetime(2026, 12, 11, 15, tzinfo=UTC))
    assert list(a.partitions()) == [{"day": "2026-12-11"}]


def test_normalize_groups_rows_into_instruments_with_roles() -> None:
    a, _ = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-10"}))
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {_key(r["instrument_uid"]): r for r in _of(out, "instrument")}
    assert set(inst) == {f"20261210000{n}" for n in range(1, 7)}  # 7: excluded code
    assert all(r["instrument_uid"].startswith("ky.fayette.recorder:") for r in inst.values())
    rel, mtg, fed, jud, eas, odd = (inst[f"20261210000{n}"] for n in range(1, 7))
    assert mtg["doc_type"] == "MORTGAGE" and mtg["doc_type_raw"] == "MORTGAGE"
    assert (mtg["book_type"], mtg["book"], mtg["page"]) == ("MB", "5001", "10")
    assert mtg["instrument_number"] == "202612100002" and mtg["recorded_seq"] == 202612100002
    assert mtg["recorded_on"] == date(2026, 12, 10)
    assert mtg["principal_amount"] is None and mtg["amount_source"] is None
    assert (rel["book_type"], rel["book"], rel["page"]) == ("RB", "2373", "453")
    assert fed["doc_type"] == "TAX_LIEN_FEDERAL" and jud["doc_type"] == "JUDGMENT_LIEN"
    assert eas["doc_type"] == "OTHER" and eas["doc_type_raw"] == "EASEMENT"
    assert odd["doc_type"] == "OTHER" and odd["doc_type_raw"] == "ZZZ NEW CODE"
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted((_key(r["instrument_uid"]), r["role"], r["seq"], names[r["party_id"]])
                   for r in _of(out, "instrument_party"))  # fmt: skip
    assert roles == [
        ("202612100001", "borrower", 1, "DOE JANE Q"),
        ("202612100001", "lender", 1, "TEST BANK, N.A."),
        ("202612100002", "borrower", 1, "DOE JANE Q"),
        ("202612100002", "borrower", 2, "DOE JOHN"),  # the repeated row is one party
        ("202612100002", "lender", 1, "TEST BANK, N.A."),
        ("202612100003", "debtor", 1, "ROE RICHARD"),
        ("202612100004", "creditor", 1, "TEST FINANCE LLC"),
        ("202612100004", "debtor", 1, "ROE RICHARD"),
        ("202612100005", "grantee", 1, "TEST POWER CO"),
        ("202612100005", "grantor", 1, "ROE RICHARD"),
        ("202612100006", "grantor", 1, "ROE RICHARD"),
    ]
    kinds = {p["raw_name"]: p["party_kind"] for p in _of(out, "party")}
    assert kinds["TEST FINANCE LLC"] == "org" and kinds["DOE JOHN"] == "unknown"
    # The same name on both sides of two instruments is two parties (one per instrument/side).
    assert len({p["party_id"] for p in _of(out, "party") if p["raw_name"] == "ROE RICHARD"}) == 4
    issues = [(r["issue_code"], r["detail"]) for r in _of(out, "data_issue")]
    assert issues == [("unknown_doc_code", {"instrument": "202612100006", "code": "ZZZ NEW CODE"})]
    # Every fact traces to its instrument's source record.
    records = {r["source_record_id"]: r["record_key"] for r in _of(out, "source_record")}
    assert all(records[r["source_record_id"]] == r["record_key"]
               for t, r in out if t != "source_record")  # fmt: skip


def test_normalize_issues() -> None:
    base = {
        "recorded_date": "12/10/2026", "recorded_time": "09:00:00 AM", "code": "DEED",
        "book_code": "DB", "book": "3900", "page": "1", "last_name": "DOE", "first_name": "JANE",
        "grantee": False, "inst_num": "202612100001", "image": "NONE",
    }  # fmt: skip
    out = _norm({
        "day": "2026-12-10", "last_update": "2026-12-10T14:56:30", "unparsed_rows": 2,
        "rows": [
            base,
            {**base, "recorded_time": "09:01:00 AM", "grantee": True, "last_name": "ROE",
             "page": "9"},
            {**base, "inst_num": "202612100002", "page": "2", "recorded_date": ""},
            {**base, "inst_num": "202612100003", "page": "3", "last_name": "", "first_name": ""},
            {**base, "inst_num": "202612100004", "page": "4", "grantee": True,
             "side_unclear": True},
            {**base, "page": "", "inst_num": None},
            {**base, "inst_num": "202612100005", "page": "5", "code": "NAME CHANGE"},
            {**base, "page": "6", "inst_num": None},  # no number: grouped by book and page
        ],
    })  # fmt: skip
    issues = sorted((r["record_key"], r["issue_code"]) for r in _of(out, "data_issue"))
    assert issues == [
        ("202612100001", "instrument_rows_disagree"),
        ("202612100002", "missing_doc_type_or_recorded_date"),
        ("202612100003", "no_party_names"),
        ("202612100004", "party_side_unclear"),
        ("notebook-2026-12-10", "row_without_book_page_or_number"),
        ("notebook-2026-12-10", "unparsed_rows"),
    ]
    detail = {r["record_key"]: r["detail"] for r in _of(out, "data_issue")}
    assert detail["202612100001"]["fields"] == ["recorded_time", "page"]
    kept = {_key(r["instrument_uid"]) for r in _of(out, "instrument")}
    # NAME CHANGE is never loaded.
    assert kept == {"202612100001", "202612100003", "202612100004", "DB-3900-6"}
    empty = _norm({"day": "2026-12-12", "last_update": "2026-12-12T09:00:00", "rows": [],
                   "unparsed_rows": 0})  # fmt: skip
    assert [(t, r.get("issue_code")) for t, r in empty] == [
        ("source_record", None),
        ("data_issue", "notebook_empty"),
    ]


def test_health() -> None:
    a, _ = _adapter()
    h = a.health()
    assert h.ok and h.shape == m.HEADER and h.rows == 13
    a, _ = _adapter("<html>Service unavailable</html>")
    assert not a.health().ok


def test_fixtures_are_scrubbed_and_load() -> None:
    files = sorted(FIX.glob("*.json"))
    assert files
    for path in files:
        data = json.loads(path.read_text())
        assert data["rows"]
        for r in data["rows"]:
            for col in m.PII_FIELDS:
                assert not r[col] or r[col].startswith("TESTOWNER"), path.name
        f = Fetched(FayetteDailyNotebook.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in FayetteDailyNotebook().normalize(f)]
        inst = _of(out, "instrument")
        keys = {r["inst_num"] for r in data["rows"]}
        assert len(inst) == len(keys) < len(data["rows"])  # several party rows per instrument
        assert {r["instrument_uid"] for r in inst} == {instrument_uid(k) for k in keys}
        types = {r["doc_type"] for r in inst}
        assert {"DEED", "MORTGAGE", "RELEASE", "TAX_LIEN_FEDERAL", "LIS_PENDENS"} <= types
        roles = {r["role"] for r in _of(out, "instrument_party")}
        assert {"borrower", "lender", "debtor", "grantor", "grantee", "other"} <= roles
        assert _of(out, "data_issue") == []
