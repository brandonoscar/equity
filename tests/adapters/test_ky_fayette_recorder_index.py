"""Fayette County (KY) Clerk land-records search: one POST per recording day. Offline."""

from __future__ import annotations

import dataclasses
import json
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity import refresh
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.ky import fayette_index as m
from equity.adapters.ky.fayette import instrument_uid, load_config
from equity.adapters.ky.fayette_index import (
    FayetteRecorderIndex,
    money,
    parse_results,
    search_form,
    slash_date,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.matching.resolve import debt_kinds
from equity.schema.enums import REF_TYPES

AT = datetime(2026, 12, 11, 0, 30, tzinfo=UTC)  # 7:30 pm in Lexington on 2026-12-10
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "ky.fayette.recorder_index"


def _cell(num: str, inner: str) -> str:
    return f"""<td id="{num}" onclick="loadDetailsScreen('{num}');" >
                {inner}
            </td>"""


def _result(
    num: str,
    info: str,
    typ: str,
    grantors: Sequence[str] = (),
    grantees: Sequence[str] = (),
    desc: Sequence[str] = (),
    xrefs: Sequence[tuple[str, str]] = (),
    con: str = "",
    rec: str = "2026/12/10",
) -> str:
    def names(ns: Sequence[str]) -> str:
        return "".join(f"{n}\n<br/><br/>\n" for n in ns)

    links = "".join(
        f"""<a class="xrefLink" href='javascript: loadDetailsScreen("{n}")'>{label}</a><br>\n"""
        for n, label in xrefs
    )
    return f"""
        <tr id="{num}" class="" style="vertical-align: top" onclick="changeBG('{num}');">
            <td class="middle" class="expand mobileActions"></td>
            <td id="{num}" style="vertical-align: top;" onclick="loadDetailsScreen('{num}');">
                {info}
            </td>
            {_cell(num, rec)}
            {_cell(num, names(grantors))}
            {_cell(num, names(grantees))}
            {_cell(num, typ)}
            {_cell(num, "<br>\n".join(desc) + "<br>                        <br>")}
            <td>
                {links}<br/>
            </td>
            <td onclick="loadDetailsScreen('{num}');" >
                {con}
            </td>
            <td id="{num}" >
                <a href="view_image.php?key=abc&type=tif" target="_blank">TIF</a>
            </td>
            <!-- Generic Comment -->
        </tr>"""


ROWS = (
    _result("202612100001", "2373/453", "RELEASE", ["TEST BANK, N.A."], ["DOE JANE Q"],
            xrefs=[("201611070057", "3444/167-022")])
    + _result("202612100002", "11337/703", "MORTGAGE", ["DOE JANE Q", "DOE JOHN", "DOE JOHN"],
              ["TEST BANK, N.A."], desc=["TEST SUBDIVISION Lot 1 Block A", "1 MAIN TEST ST 40511"],
              xrefs=[("201611070050", "3444/160-020")], con="$200000.00")
    + _result("202612100003", "4233/341", "DEED", ["ROE RICHARD"], ["DOE JANE Q"],
              xrefs=[("199705300119", "1913/718-001")], con="$210000.00")
    + _result("202612100004", "849/212", "JUDGEMENT LIEN", ["ROE RICHARD"])
    + _result("202612100005", "2373/460", "RELEASE", ["TEST BANK, N.A."], ["ROE RICHARD"],
              xrefs=[("201001010001", "100/1-022"), ("201001010001", "100/1-022"),
                     ("202612100005", "2373/460-022")])
    + _result("202612100006", "S/756", "ZZZ NEW CODE", ["ROE RICHARD"], con="12 dollars")
    + _result("202612100007", "849/300", "CHILD SUPP LIEN OUT OF STATE", ["ROE RICHARD"])
)  # fmt: skip

COLUMN_IDS = (
    ("rc_verify", "Record Info"), ("rc_date", "Rec. Date"), ("rc_grantor", "Grantor"),
    ("rc_grantee", "Grantee"), ("rc_type", "Instrument Type"), ("rc_desc", "Prop. Description"),
    ("rc_xr", "Cross-References"), ("rc_con", "Consideration"), ("rc_image", "Image?"),
)  # fmt: skip


def _page(rows: str = ROWS, count: int | None = None, extra: str = "") -> str:
    n = rows.count("<tr id=") if count is None else count
    heads = "".join(f'<th data-priority="3" id="{i}" class="{i}">{t}</th>' for i, t in COLUMN_IDS)
    return f"""<!DOCTYPE html><html><head><title>Fayette County Clerk</title></head><body>
<span style="float:left; padding-left:3px" id="rec_total_index"></span>
<table class="table table-striped" cellpadding="0" border="0" id="results" style="width:100%">
<thead>
<tr><th class="table-danger text-center" colspan="11">Land record searches are limited to 1000
    individual records for performance reasons</th></tr>
<tr><th data-priority="1" class="mobileActions">Expand</th>{heads}</tr>
</thead>
<tbody>{rows}</tbody></table>{extra}
<script>$('#rec_total_index').append('- Record Count: {n}');</script></body></html>"""


Handler = Callable[[list[str]], str]


class FakeSite:
    """robots.txt 404; each POST answered by handler(the instDocType codes posted)."""

    def __init__(self, handler: Handler | None = None, status: int = 200) -> None:
        self.handler: Handler = handler or (lambda _codes: _page())
        self.status = status
        self.gets: list[str] = []
        self.posts: list[list[tuple[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.gets.append(url)
        return 404, b"<h1>Not Found</h1>", "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        assert url == "https://www.fayettedeeds.com/landrecords/index.php"
        fields = urllib.parse.parse_qsl(body.decode(), keep_blank_values=True)
        self.posts.append(fields)
        codes = [v for k, v in fields if k.startswith("instDocType[")]
        return self.status, self.handler(codes).encode(), "text/html; charset=UTF-8"


def _adapter(
    site: FakeSite | None = None, now: datetime = AT
) -> tuple[FayetteRecorderIndex, FakeSite]:
    s = site or FakeSite()
    client = PoliteClient(min_interval_s=0, retries=0, transport=s.get, post_transport=s.post,
                          sleep=lambda _s: None, now=lambda: now)  # fmt: skip
    return FayetteRecorderIndex(client=client), s


def _norm(body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(FayetteRecorderIndex.source_id, "https://x.test/x", AT, 200,
                canonical_json(body), "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in FayetteRecorderIndex().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_helpers() -> None:
    assert slash_date("2026/12/09") == date(2026, 12, 9)
    assert slash_date("") is None and slash_date("2026/02/30") is None
    assert money("$200000.00") == Decimal("200000.00") and money("$1,250.50") == Decimal("1250.50")
    assert money("") is None and money("12 dollars") is None and money("$NaN") is None


def test_config_index_settings() -> None:
    cfg = load_config()
    ix = cfg.index
    assert ix.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert ix.lag_days == 1 and ix.cap == 1000
    assert ix.url == "https://www.fayettedeeds.com/landrecords/index.php"
    # Every legend type not excluded is searched in exactly one group when a day is capped.
    grouped = [label for members in ix.groups.values() for label in members]
    assert len(grouped) == len(set(grouped))
    assert set(grouped) == set(cfg.legend) - cfg.exclude_codes
    for code, spec in cfg.codes.items():
        assert spec.ref is None or spec.ref in REF_TYPES, code
    assert {c for c, s in cfg.codes.items() if s.ref == "assigns"} == {"ASSIGNMENT/MORT"}
    assert ix.principal_doc_types == {"MORTGAGE"} and ix.consideration_doc_types == {"DEED"}
    assert ix.terms["owner_decision"].startswith("2026-12-11: owner allowed search-form postbacks")
    assert ix.terms["robots_checked_on"] == date(2026, 12, 11)
    assert by_source_id("ky.fayette.recorder_index") is FayetteRecorderIndex
    assert debt_kinds()["ky.fayette.recorder_index"] == "recorded_judgment_or_lien"
    # Days are planned by hand (as ut.utah.recorder_index), never refreshed on a schedule.
    assert refresh.rule_for(FayetteRecorderIndex.source_id, refresh.rules()) is None


def test_search_form_is_the_browsers_defaults_plus_day_and_codes() -> None:
    fields = search_form(date(2026, 12, 9), ["030", "036"])
    names = [n for n, _ in fields]
    assert names[:4] == ["searchType", "show_pick_list", "party_type", "search_type"]
    assert len(names) == len(set(names)) == 58
    d = dict(fields)
    assert d["searchType"] == "davidson" and d["InstGroupSelect"] == "DocType"
    assert d["start_date"] == d["end_date"] == "12/09/2026"
    assert d["instType[LIENS]"] == "LIENS" and d["instType[$k][LIEN]"] == "LIEN"
    assert "instDocType[ALL]" not in d and "instType[$k][PLAT]" not in d
    assert names[-2:] == ["instDocType[$k][030]", "instDocType[$k][036]"]


def test_parse_results_reads_instruments() -> None:
    p = parse_results(_page())
    assert p["table"] and p["columns"] == list(m.COLUMNS) and p["count"] == 7
    assert p["unparsed_rows"] == 0 and len(p["rows"]) == 7
    mtg = p["rows"][1]
    assert mtg == {
        "inst_num": "202612100002",
        "record_info": "11337/703",
        "book": "11337",
        "page": "703",
        "recorded_date": "2026/12/10",
        "parties": [
            {"side": "grantor", "name": "DOE JANE Q"},
            {"side": "grantor", "name": "DOE JOHN"},
            {"side": "grantor", "name": "DOE JOHN"},
            {"side": "grantee", "name": "TEST BANK, N.A."},
        ],
        "type": "MORTGAGE",
        "description": "TEST SUBDIVISION Lot 1 Block A | 1 MAIN TEST ST 40511",
        "xrefs": [{"inst_num": "201611070050", "label": "3444/160-020"}],
        "consideration": "$200000.00",
        "image": True,
    }
    assert p["rows"][3]["parties"] == [{"side": "grantor", "name": "ROE RICHARD"}]
    assert (p["rows"][5]["book"], p["rows"][5]["page"]) == ("S", "756")
    # A row of another shape is counted, not read; no rows is an empty day.
    odd = '<tr id="202612100009"><td>1</td></tr>'
    assert parse_results(_page(ROWS + odd, count=8))["unparsed_rows"] == 1
    empty = parse_results(_page("", count=0))
    assert empty["table"] and empty["count"] == 0 and empty["rows"] == []
    assert parse_results("<html>maintenance</html>") == {
        "table": False, "columns": [], "count": None, "rows": [], "unparsed_rows": 0
    }  # fmt: skip


def test_fetch_posts_one_search_of_every_kept_type() -> None:
    a, s = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-10"}))
    assert s.gets == ["https://www.fayettedeeds.com/robots.txt"] and len(s.posts) == 1
    cfg = load_config()
    codes = [v for k, v in s.posts[0] if k.startswith("instDocType[")]
    kept = [cfg.legend[label] for label in cfg.legend if label not in cfg.exclude_codes]
    assert codes == kept and len(codes) == 85
    assert not {cfg.legend[label] for label in cfg.exclude_codes} & set(codes)
    body = json.loads(f.content)
    assert body["day"] == "2026-12-10"
    assert body["searches"] == [
        {"group": "all", "types": 85, "count": 7, "rows": 7, "unparsed_rows": 0, "capped": False}
    ]
    # A row of an excluded type the site returned anyway is dropped before it is stored.
    nums = [r["inst_num"] for r in body["rows"]]
    assert nums == [f"20261210000{n}" for n in range(1, 7)]
    assert f.request.startswith("https://www.fayettedeeds.com/landrecords/index.php (POST")
    assert f.retrieved_at == AT
    # limit keeps the first N instruments of each type.
    rows = json.loads(a.fetch(FetchRequest({"day": "2026-12-10", "limit": "1"})).content)["rows"]
    assert [r["inst_num"] for r in rows if r["type"] == "RELEASE"] == ["202612100001"]
    assert len(rows) == 5


def test_fetch_splits_a_capped_day_into_groups() -> None:
    cfg = load_config()
    liens = {cfg.legend[label] for label in cfg.index.groups["liens"]}
    mortgages = {cfg.legend[label] for label in cfg.index.groups["mortgages"]}

    def handler(codes: list[str]) -> str:
        if len(codes) == 85:  # the whole day: at the cap
            return _page(ROWS, count=3)
        if set(codes) == liens:  # one group still at the cap
            return _page(_result("202612100004", "849/212", "JUDGEMENT LIEN", ["ROE RICHARD"]),
                         count=3)  # fmt: skip
        if set(codes) == mortgages:
            return _page(_result("202612100002", "11337/703", "MORTGAGE", ["DOE JOHN"]))
        return _page("", count=0)

    a, s = _adapter(FakeSite(handler))
    a.config = dataclasses.replace(a.config, index=dataclasses.replace(a.config.index, cap=3))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-10"})).content)
    assert len(s.posts) == 1 + len(cfg.index.groups)
    searched = [set(v for k, v in p if k.startswith("instDocType[")) for p in s.posts[1:]]
    assert searched == [{cfg.legend[label] for label in g} for g in cfg.index.groups.values()]
    assert [(x["group"], x["capped"], x.get("split")) for x in body["searches"]] == [
        ("all", True, True), ("deeds", False, None), ("mortgages", False, None),
        ("releases", False, None), ("liens", True, None), ("other", False, None),
    ]  # fmt: skip
    # Only the group searches' rows are kept (the capped whole-day search is incomplete).
    assert [r["inst_num"] for r in body["rows"]] == ["202612100002", "202612100004"]
    f = Fetched(a.source_id, "x", AT, 200, canonical_json(body), "application/json")
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    issues = [(r["record_key"], r["issue_code"], r["detail"]) for r in _of(out, "data_issue")]
    assert [(k, c) for k, c, _ in issues] == [("search-2026-12-10", "search_capped")]
    assert [x["group"] for x in issues[0][2]["searches"]] == ["liens"]


def test_fetch_stops_on_a_captcha_or_a_changed_page() -> None:
    captcha = _page(extra='<div class="g-recaptcha" data-sitekey="x"></div>')
    a, _ = _adapter(FakeSite(lambda _c: captcha))
    with pytest.raises(RuntimeError, match="CAPTCHA appeared"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))
    a, _ = _adapter(FakeSite(lambda _c: "<html><form id='davidson_form'></form></html>"))
    with pytest.raises(RuntimeError, match="unexpected search page"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))
    a, _ = _adapter(FakeSite(lambda _c: _page().replace('id="rc_desc"', 'id="rc_legal"')))
    with pytest.raises(RuntimeError, match="unexpected search page"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))
    a, _ = _adapter(FakeSite(status=500))
    with pytest.raises(RuntimeError, match="HTTP 500"):
        a.fetch(FetchRequest({"day": "2026-12-10"}))


def test_partitions_need_the_owner_first_day() -> None:
    a, _ = _adapter()
    a.config = dataclasses.replace(
        a.config, index=dataclasses.replace(a.config.index, first_day=None)
    )
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a, _ = _adapter()
    days = list(a.partitions())  # 00:30 UTC on the 11th is the 10th in KY; lag 1 day
    assert days[0] == {"day": "2016-12-11"} and days[-1] == {"day": "2026-12-09"}
    assert len(days) == (date(2026, 12, 9) - date(2016, 12, 11)).days + 1
    a, _ = _adapter(now=datetime(2026, 12, 11, 15, tzinfo=UTC))
    assert list(a.partitions())[-1] == {"day": "2026-12-10"}


def test_normalize_instruments_amounts_parties_and_refs() -> None:
    a, _ = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-10"}))
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert set(inst) == {f"20261210000{n}" for n in range(1, 7)}  # 7: excluded type
    rel, mtg, deed, jud, _, odd = (inst[f"20261210000{n}"] for n in range(1, 7))
    # The Notebook gives the same document the same uid.
    assert mtg["instrument_uid"] == instrument_uid("202612100002")
    assert mtg["instrument_uid"] == "ky.fayette.recorder:202612100002"
    assert (mtg["doc_type"], mtg["book_type"], mtg["book"], mtg["page"]) == (
        "MORTGAGE", None, "11337", "703"
    )  # fmt: skip
    assert mtg["recorded_on"] == date(2026, 12, 10) and mtg["recorded_seq"] == 202612100002
    assert mtg["principal_amount"] == Decimal("200000.00") and mtg["consideration"] is None
    assert mtg["amount_source"] == "index"
    assert mtg["legal_desc_raw"] == "TEST SUBDIVISION Lot 1 Block A | 1 MAIN TEST ST 40511"
    assert deed["consideration"] == Decimal("210000.00") and deed["principal_amount"] is None
    assert jud["doc_type"] == "JUDGMENT_LIEN" and jud["amount_source"] is None
    assert rel["doc_type"] == "RELEASE" and rel["legal_desc_raw"] is None
    assert (odd["doc_type"], odd["doc_type_raw"], odd["book"]) == ("OTHER", "ZZZ NEW CODE", "S")
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted((r["instrument_uid"][-1], r["role"], r["seq"], names[r["party_id"]])
                   for r in _of(out, "instrument_party"))  # fmt: skip
    assert roles == [
        ("1", "borrower", 1, "DOE JANE Q"),
        ("1", "lender", 1, "TEST BANK, N.A."),
        ("2", "borrower", 1, "DOE JANE Q"),
        ("2", "borrower", 2, "DOE JOHN"),  # a repeated name is one party
        ("2", "lender", 1, "TEST BANK, N.A."),
        ("3", "grantee", 1, "DOE JANE Q"),
        ("3", "grantor", 1, "ROE RICHARD"),
        ("4", "debtor", 1, "ROE RICHARD"),
        ("5", "borrower", 1, "ROE RICHARD"),
        ("5", "lender", 1, "TEST BANK, N.A."),
        ("6", "grantor", 1, "ROE RICHARD"),
    ]
    # A release releases the mortgage it cross-references (once; never itself); a deed's
    # cross-references (earlier deeds) stay in the source record.
    refs = sorted((r["from_uid"][-12:], r["to_uid"][-12:], r["ref_type"], r["method"])
                  for r in _of(out, "instrument_ref"))  # fmt: skip
    assert refs == [
        ("202612100001", "201611070057", "releases", "index_xref"),
        ("202612100005", "201001010001", "releases", "index_xref"),
    ]
    issues = sorted((r["record_key"], r["issue_code"]) for r in _of(out, "data_issue"))
    assert issues == [
        ("202612100006", "unknown_doc_code"),
        ("202612100006", "unparsed_consideration"),
    ]
    records = {r["source_record_id"]: r["record_key"] for r in _of(out, "source_record")}
    assert all(records[r["source_record_id"]] == r["record_key"]
               for t, r in out if t != "source_record")  # fmt: skip


def test_normalize_issues() -> None:
    row = parse_results(_page())["rows"][3]  # the judgment lien
    out = _norm({
        "day": "2026-12-10",
        "searches": [{"group": "all", "types": 85, "count": 9, "rows": 4, "unparsed_rows": 2,
                      "capped": False}],
        "rows": [
            row,
            {**row, "inst_num": "202612090001", "recorded_date": "2026/12/09"},
            {**row, "inst_num": "202612100010", "type": ""},
            {**row, "inst_num": "202612100011", "parties": [{"side": "grantor", "name": " "}]},
            {**row, "inst_num": "202612100012", "type": "MARITAL AGREE"},
        ],
    })  # fmt: skip
    issues = sorted((r["record_key"], r["issue_code"]) for r in _of(out, "data_issue"))
    assert issues == [
        ("202612090001", "recorded_outside_day"),
        ("202612100010", "missing_doc_type_or_recorded_date"),
        ("202612100011", "no_party_names"),
        ("search-2026-12-10", "record_count_mismatch"),
        ("search-2026-12-10", "unparsed_rows"),
    ]
    kept = sorted(r["instrument_number"] for r in _of(out, "instrument"))
    assert kept == ["202612100004", "202612100011"]  # MARITAL AGREE is never loaded
    assert _norm({"day": "2026-12-06", "rows": [], "searches": [
        {"group": "all", "types": 85, "count": 0, "rows": 0, "unparsed_rows": 0, "capped": False}
    ]}) == []  # fmt: skip


def test_health() -> None:
    a, s = _adapter()
    h = a.health()
    assert h.ok and h.shape == m.COLUMNS and h.rows == 7
    codes = [v for k, v in s.posts[0] if k.startswith("instDocType[")]
    assert codes == ["030"] and dict(s.posts[0])["start_date"] == "12/10/2026"
    a, _ = _adapter(FakeSite(lambda _c: "<html>Service unavailable</html>"))
    assert not a.health().ok


def test_fixtures_are_scrubbed_and_load() -> None:
    files = sorted(FIX.glob("*.json"))
    assert files
    for path in files:
        data = json.loads(path.read_text())
        assert data["rows"] and not any(s["capped"] for s in data["searches"])
        for r in data["rows"]:
            assert all(p["name"].startswith("TESTOWNER") for p in r["parties"]), path.name
            assert not r["description"] or r["description"].endswith(" TEST ST"), path.name
        f = Fetched(FayetteRecorderIndex.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in FayetteRecorderIndex().normalize(f)]
        inst = _of(out, "instrument")
        assert len(inst) == len(data["rows"])
        types = {r["doc_type"] for r in inst}
        assert {"DEED", "MORTGAGE", "RELEASE", "JUDGMENT_LIEN", "ASSIGNMENT"} <= types
        assert any(r["principal_amount"] for r in inst) and any(r["consideration"] for r in inst)
        roles = {r["role"] for r in _of(out, "instrument_party")}
        assert {"borrower", "lender", "debtor", "creditor", "grantor", "other"} <= roles
        assert {r["ref_type"] for r in _of(out, "instrument_ref")} == {"releases", "assigns"}
        assert _of(out, "data_issue") == []
