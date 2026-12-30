"""Nebraska Deeds Online (MIPS) register of deeds index: ASP.NET postbacks. Offline,
pseudonymous."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import duckdb
import pytest
import yaml

from equity.adapters import nebraska_deeds_online as ne
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError, CodeSpec
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json, fetch_id
from equity.config import CONFIG_DIR
from equity.quality.gates import provenance_violations
from equity.schema.clock import fixed_clock
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import sha256_hex
from equity.schema.load import load_rows

AT = datetime(2026, 12, 15, 12, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
SEARCH = "https://www.nebraskadeedsonline.us/search.aspx?county=8"
CODES = {
    "DOT": CodeSpec("DEED_OF_TRUST", "borrower", "lender", None, "DEED OF TRUST"),
    "DOR": CodeSpec("RELEASE", "lender", "borrower", None, "DEED RECONVEYANCE"),
    "WRDEED": CodeSpec("DEED", "grantor", "grantee", None, "WARRANTY DEED"),
    "FTL": CodeSpec("TAX_LIEN_FEDERAL", "debtor", "creditor", None, "FEDERAL TAX LIEN"),
}
CONFIG = ne.NebraskaConfig(
    source_id="ne.testcounty.recorder_index",
    name="Test County NE Register of Deeds",
    county_name="Hall",
    county_fips="31079",
    county_id=8,
    first_day=date(2026, 11, 1),
    index_lag_days=7,
    span_days=7,
    min_interval_s=3.0,
    skip_names=frozenset({"PUBLIC"}),
    codes=CODES,
    creditor_sides={"FTL": "us_government"},
    excluded={"DEATHC": "DEATH CERTIFICATE"},
    terms={
        "url": "https://www.nebraskadeedsonline.us/",
        "summary": "test",
        "checked_on": "x",
        "robots_checked_on": "x",
        "cost_model": "free",
    },
)


def _hidden(state: str) -> str:
    return "".join(
        f'<input type="hidden" name="{n}" id="{n}" value="{v}" />'
        for n, v in (
            ("__VIEWSTATE", state),
            ("__VIEWSTATEGENERATOR", "BBBC20B8"),
            ("__EVENTVALIDATION", f"ev-{state}"),
        )
    )


def _row(i: int, number: str, code: str, grantors: list[str], grantees: list[str],
         filed: str = "12/01/2026", legal: tuple[str, ...] = ("LOT 1 TEST SUBDIVISION",)
         ) -> str:  # fmt: skip
    cls = "" if i % 2 == 0 else ' class="datagrid-item-alternating"'
    br = "<br />".join
    return (
        f'<tr{cls}>\n\t\t\t<td nowrap="nowrap"><a href="javascript:__doPostBack(&#39;gvResults'
        f'&#39;,&#39;Link${i}&#39;)"><a href=document.aspx?TOKEN{i}=>{number}</a><br />'
        f"{filed}</a></td><td>{br(legal)}<br /></td><td>{br(grantors)}<br /></td>"
        f'<td>{br(grantees)}<br /></td><td nowrap="nowrap">{code}</td>\n\t\t</tr>'
    )


def _results(state: str, total: int, rows: list[str], page: int) -> str:
    pages = -(-total // 20)
    pager = "".join(
        f"<td><span>{n}</span></td>" if n == page else
        f"<td><a href=\"javascript:__doPostBack(&#39;gvResults&#39;,&#39;Page${n}&#39;)\">{n}"
        "</a></td>" for n in range(1, pages + 1)
    ) if pages > 1 else ""  # fmt: skip
    return (
        '<form name="form1" method="post" action="./results.aspx?TOK+EN=" id="form1">'
        + _hidden(state)
        + '<table class="datagrid" cellspacing="0" id="gvResults"><tr class="datagrid-header">'
        "<th>Instrument</th><th>Legal</th><th>Grantor</th><th>Grantee</th><th>Type</th></tr>"
        + "".join(rows)
        + (
            f'<tr><td colspan="5"><table border="0"><tr>{pager}</tr></table></td></tr>'
            if pager
            else ""
        )
        + f'</table><div class="align-center text-heading">\n {total} Records Found\n</div>'
        '<div class="footer">Copyright &copy; 2009 MIPS Inc. All rights reserved.</div></form>'
    )


NAME_FORM = (
    '<form name="form1" method="post" action="./search.aspx?county=8" id="form1">'
    + _hidden("name")
    + '<input name="txtGrantor" type="text" id="txtGrantor" maxlength="35" />'
    '<a id="btnAdvanced1" href="javascript:__doPostBack(&#39;btnAdvanced1&#39;,&#39;&#39;)">'
    "</a></form>"
)
ADVANCED = (
    '<form name="form1" method="post" action="./search.aspx?county=8" id="form1">'
    + _hidden("advanced")
    + '<select name="cmbMonth1" id="cmbMonth1"><option value="01">January</option></select>'
    '<input name="chkTaxLien" type="checkbox" id="chkTaxLien" checked="checked" /></form>'
)
TYPES = (
    '<form name="form1" method="post" action="./search.aspx?county=8" id="form1">'
    + _hidden("types")
    + '<select name="cmbType1" id="cmbType1"><option selected="selected" value=""></option>'
    '<option value="DOT">DEED OF TRUST</option><option value="DOR">DEED RECONVEYANCE</option>'
    '<option value="CCC">COUNTY COURT CERTIF &amp; ORDER</option></select></form>'
)
HOME = (
    '<select name="cmbCounty" id="cmbCounty"><option selected="selected" value="0">--Select a '
    'County--</option><option value="14">Adams</option><option value="8">Hall</option></select>'
)


def _rows(n: int) -> list[str]:
    """n rows, one of each code in turn (DEATHC included: dropped before storing)."""
    codes = ["DOT", "DOR", "WRDEED", "FTL", "DEATHC", "ZZNEW"]
    return [
        _row(i, f"2026-{7000 + i:05d}", codes[i % len(codes)], [f"TESTOWNER G{i}"],
             [f"TESTOWNER E{i}"]) for i in range(n)
    ]  # fmt: skip


class FakeSite:
    """The site: name form, advanced form, type list, results pages posted in order."""

    def __init__(self, total: int = 45, first_page: str | None = None) -> None:
        self.total = total
        self.first_page = first_page
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.calls.append(("GET", url, {}))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if url.endswith("default.aspx"):
            return 200, HOME.encode(), "text/html"
        return 200, NAME_FORM.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.calls.append(("POST", url, f))
        target = f.get("__EVENTTARGET")
        if target == "btnAdvanced1":
            assert f["__VIEWSTATE"] == "name"
            return 200, ADVANCED.encode(), "text/html"
        if target == "rdoInstrumentType":
            assert f["rdoType"] == "rdoInstrumentType"
            return 200, TYPES.encode(), "text/html"
        rows = _rows(self.total)
        if target == "gvResults":
            assert url == "https://www.nebraskadeedsonline.us/results.aspx?TOK+EN="
            n = int(f["__EVENTARGUMENT"].removeprefix("Page$"))
            # Only the pager links the last page rendered validate: pages go in order.
            assert f["__VIEWSTATE"] == f"page{n - 1}", (f["__VIEWSTATE"], n)
            return 200, _results(f"page{n}", self.total, rows[(n - 1) * 20 : n * 20],
                                 n).encode(), "text/html"  # fmt: skip
        assert f["btnSubmit1"] == "Submit" and f["rdoType"] == "rdoDocumentType"
        assert all(f[c] == "on" for c in ne.CATEGORIES) and f["txtGrantor"] == ""
        assert f["__VIEWSTATE"] == "advanced"
        if self.first_page is not None:
            return 200, self.first_page.encode(), "text/html"
        return 200, _results("page1", self.total, rows[:20], 1).encode(), "text/html"


def _client(site: FakeSite) -> PoliteClient:
    return PoliteClient(
        min_interval_s=0,
        retries=0,
        transport=site.get,
        post_transport=site.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )


def _adapter(site: FakeSite | None = None, **cfg: Any) -> tuple[ne.NebraskaDeedsOnline, FakeSite]:
    site = site or FakeSite()
    config = dataclasses.replace(CONFIG, **cfg)
    cls = type("T", (ne.NebraskaDeedsOnline,), {"source_id": config.source_id, "config": config})
    return cls(client=_client(site)), site


def _norm(a: ne.NebraskaDeedsOnline, body: Mapping[str, Any], at: datetime = AT
          ) -> list[tuple[str, dict[str, Any]]]:  # fmt: skip
    f = Fetched(a.source_id, SEARCH, at, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


# --- config -------------------------------------------------------------------------------


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "source_id": "ne.testcounty.recorder_index", "platform": ne.PLATFORM, "name": "x",
        "county_name": "Hall", "county_fips": "31079", "county_id": 8,
        "first_day": "2016-12-11", "index_lag_days": 7, "span_days": 7, "min_interval_s": 3.0,
        "terms": CONFIG.terms,
        "codes": {"DOT": {"name": "DEED OF TRUST", "doc_type": "DEED_OF_TRUST",
                          "grantors": "borrower", "grantees": "lender"},
                  "FTL": {"name": "FEDERAL TAX LIEN", "doc_type": "TAX_LIEN_FEDERAL",
                          "grantors": "debtor", "grantees": "creditor",
                          "creditor_side": "us_government"}},
        "exclude_codes": {"DEATHC": "DEATH CERTIFICATE"},
    }  # fmt: skip
    d.update(over)
    return d


def test_load_config_and_its_checks() -> None:
    cfg = ne.load_config(_raw())
    assert cfg.first_day == date(2016, 12, 11) and cfg.creditor_sides == {"FTL": "us_government"}
    assert cfg.search_url == SEARCH and cfg.codes["DOT"].name == "DEED OF TRUST"
    bad: list[dict[str, Any]] = [
        {"min_interval_s": 1.0},
        {"span_days": 0},
        {"span_days": 32},
        {"county_id": 0},
        {"county_fips": "48001"},
        {"exclude_codes": {"DOT": "DEED OF TRUST"}},
        {"codes": {"DOT": {"doc_type": "DEED_OF_TRUST", "grantors": "borrower",
                           "grantees": "lender"}}},  # no name
        {"codes": {"X": {"name": "X", "doc_type": "NOPE", "grantors": "other",
                         "grantees": "other"}}},
        {"codes": {"X": {"name": "X", "doc_type": "OTHER", "grantors": "other",
                         "grantees": "other", "creditor_side": "texas_state"}}},
    ]  # fmt: skip
    for over in bad:
        with pytest.raises(ValueError, match=r"config/recorders/ne\.testcounty"):
            ne.load_config(_raw(**over))


def test_span_partitions_are_fixed_windows() -> None:
    parts = list(ne.span_partitions("s", date(2026, 11, 1), date(2026, 12, 1), 7, 7))
    assert parts[0] == {"from": "2026-11-01", "to": "2026-11-07"}
    # 2026-12-01 less 7 days is 11-24: the window 11-22..11-28 is not complete yet.
    assert parts[-1] == {"from": "2026-11-15", "to": "2026-11-21"} and len(parts) == 3
    later = list(ne.span_partitions("s", date(2026, 11, 1), date(2026, 12, 9), 7, 7))
    assert later[: len(parts)] == parts  # a window never changes between runs
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(ne.span_partitions("s", None, date(2026, 12, 1), 7, 7))
    a, _ = _adapter()
    assert next(iter(a.partitions())) == {"from": "2026-11-01", "to": "2026-11-07"}


# --- parsing ------------------------------------------------------------------------------


def test_parse_rows_total_and_forms() -> None:
    page = _results("s1", 3, [
        _row(0, "2026-07001", "DOT", ["TESTOWNER A", "TESTOWNER B-ETAL"], ["TESTOWNER BANK NA"],
             legal=("LOT 1 TEST SUBDIVISION", "08-07-11 N 1/2 SW 1/4")),
        _row(1, "2026-07002", "DOR", ["TESTOWNER BANK NA"], ["TESTOWNER A &amp; C"]),
    ], 1)  # fmt: skip
    rows = ne.parse_rows(page)
    assert rows[0] == {"number": "2026-07001", "filed": "12/01/2026", "code": "DOT",
                       "legal": ["LOT 1 TEST SUBDIVISION", "08-07-11 N 1/2 SW 1/4"],
                       "grantors": ["TESTOWNER A", "TESTOWNER B-ETAL"],
                       "grantees": ["TESTOWNER BANK NA"]}  # fmt: skip
    assert rows[1]["grantees"] == ["TESTOWNER A & C"]
    assert ne.parse_total(page) == 3 and ne.parse_total("<html></html>") is None
    assert ne.form_action(page) == "https://www.nebraskadeedsonline.us/results.aspx?TOK+EN="
    assert ne.form_action("<p>") is None
    assert ne.hidden_fields(page)["__VIEWSTATE"] == "s1"
    assert ne.parse_rows("<html>no table</html>") == []
    assert ne.select_options(TYPES, "cmbType1") == [
        ("DOT", "DEED OF TRUST"), ("DOR", "DEED RECONVEYANCE"),
        ("CCC", "COUNTY COURT CERTIF & ORDER")]  # fmt: skip
    assert ne.select_options(TYPES, "cmbNope") == []


# --- requests -----------------------------------------------------------------------------


def test_search_reads_every_page_in_order() -> None:
    a, site = _adapter(FakeSite(total=45))
    total, rows, pages = a.search(date(2026, 12, 1), date(2026, 12, 7))
    assert (total, len(rows), pages) == (45, 45, 3)
    first = site.calls[3][2]  # GET robots, GET form, POST advanced, POST search
    assert (first["cmbMonth1"], first["cmbDay1"], first["cmbYear1"]) == ("12", "01", "2026")
    assert (first["cmbMonth2"], first["cmbDay2"], first["cmbYear2"]) == ("12", "07", "2026")
    assert [c[2].get("__EVENTARGUMENT") for c in site.calls[4:]] == ["Page$2", "Page$3"]
    total, rows, pages = a.search(date(2026, 12, 1), date(2026, 12, 7), all_pages=False)
    assert (total, len(rows), pages) == (45, 20, 1)


def test_fetch_drops_excluded_codes_and_limit_keeps_n_of_each() -> None:
    a, _ = _adapter(FakeSite(total=45))
    data = json.loads(a.fetch(FetchRequest({"from": "2026-12-01", "to": "2026-12-07"})).content)
    assert (data["total"], data["rows_read"], data["pages"], data["partial"]) == (45, 45, 3, False)
    assert "DEATHC" not in {r["code"] for r in data["rows"]} and len(data["rows"]) == 38
    one = json.loads(a.fetch(FetchRequest({"day": "2026-12-01", "limit": "1"})).content)
    assert one["partial"] and one["from"] == one["to"] == "2026-12-01"
    assert sorted(r["code"] for r in one["rows"]) == ["DOR", "DOT", "FTL", "WRDEED", "ZZNEW"]
    with pytest.raises(ValueError, match="1 to 31 days"):
        a.fetch(FetchRequest({"from": "2026-12-07", "to": "2026-12-01"}))
    with pytest.raises(ValueError, match="1 to 31 days"):
        a.fetch(FetchRequest({"from": "2026-11-01", "to": "2026-12-02"}))  # 32 days


class LateIndex(FakeSite):
    """A county whose index starts on 2021-07-10, as Chase's page says it: the form offers no
    earlier year, and the server answers HTTP 500 to one it did not offer."""

    notice = "Click above for records older than 07/10/2021."

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        if int(f.get("cmbYear1", 2021)) < 2021:
            self.calls.append(("POST", url, f))
            return 500, b"<title>Runtime Error</title>", "text/html"
        status, page, kind = super().post(url, headers, body, timeout)
        if f.get("__EVENTTARGET") == "btnAdvanced1":
            years = "".join(f'<option value="{y}">{y}</option>' for y in range(2021, 2027))
            page += f'{self.notice}<select name="cmbYear1" id="cmbYear1">{years}</select>'.encode()
        return status, page, kind


def test_a_period_the_county_does_not_have_online_is_recorded_not_asked() -> None:
    a, site = _adapter(LateIndex(total=2))

    def load(first: str, last: str) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
        got = a.fetch(FetchRequest({"from": first, "to": last}))
        return json.loads(got.content), [(r.table, dict(r.row)) for r in a.normalize(got)]

    body, out = load("2016-12-11", "2016-12-17")
    assert (body["total"], body["rows"], body["pages"]) == (None, [], 0)  # not "0 found"
    (issue,) = _of(out, "data_issue")
    assert issue["issue_code"] == "period_not_online" and _of(out, "instrument") == []
    assert "2021-07-10" in json.dumps(issue["detail"])
    asked = len(site.calls)
    load("2016-12-18", "2016-12-24")
    assert len(site.calls) == asked  # the form is read once per build
    # The first days of January 2021 can be asked for, December 2020 cannot.
    body, out = load("2020-12-27", "2021-01-02")
    sent = site.calls[-1][2]
    assert (sent["cmbYear1"], sent["cmbMonth1"], sent["cmbDay1"]) == ("2021", "01", "01")
    assert body["not_online"]["asked_from"] == "2021-01-01" and body["total"] == 2
    assert [i["issue_code"] for i in _of(out, "data_issue")] == ["period_not_online"]
    body, _ = load("2026-12-01", "2026-12-07")
    assert "not_online" not in body and body["total"] == 2


def test_a_missing_year_the_page_does_not_explain_is_an_error() -> None:
    for notice in ("", "Click above for records older than 03/01/1999."):
        site = LateIndex(total=2)
        site.notice = notice
        a, _ = _adapter(site)
        with pytest.raises(ne.SearchRefused, match="does not say why"):
            a.fetch(FetchRequest({"from": "2016-12-11", "to": "2016-12-17"}))


def test_refusals_and_challenges() -> None:
    a, _ = _adapter(FakeSite(first_page="<html>Server Error</html>"))
    with pytest.raises(ne.SearchRefused, match="no result count"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    captcha = _results("p", 1, [], 1).replace("</form>", '<div class="g-recaptcha"></div>')
    a, _ = _adapter(FakeSite(first_page=captcha))
    with pytest.raises(ChallengeError, match="not attempted"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    no_form = _results("p", 30, _rows(20), 1).replace('<form name="form1"', "<form")
    a, _ = _adapter(FakeSite(first_page=no_form))
    with pytest.raises(ne.SearchRefused, match="has no form"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))

    class Changed(FakeSite):
        def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
                 ) -> tuple[int, bytes, str]:  # fmt: skip
            if b"btnAdvanced1" in body:
                return 200, b"<html>maintenance</html>", "text/html"
            if b"gvResults" in body:
                return 200, _results("x", 30, [], 2).encode(), "text/html"
            return super().post(url, headers, body, timeout)

    a, _ = _adapter(Changed())
    with pytest.raises(ne.SearchRefused, match="form has changed"):
        a.advanced_form()

    class Empty(FakeSite):
        def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
                 ) -> tuple[int, bytes, str]:  # fmt: skip
            if b"gvResults" in body:
                return 200, _results("x", 30, [], 2).encode(), "text/html"
            return super().post(url, headers, body, timeout)

    a, _ = _adapter(Empty(total=30))
    with pytest.raises(ne.SearchRefused, match="page 2 has no rows"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))

    class Down(FakeSite):
        def get(self, url: str, headers: Mapping[str, str], timeout: float
                ) -> tuple[int, bytes, str]:  # fmt: skip
            if url.endswith("robots.txt"):
                return 404, b"", "text/html"
            return 503, b"busy", "text/html"

    a, _ = _adapter(Down())
    with pytest.raises(RuntimeError, match="HTTP 503"):
        a.advanced_form()
    report = a.health()
    assert not report.ok and "503" in report.detail
    with pytest.raises(ChallengeError):
        ne.site_counties(_client(Down()))


def test_type_list_counties_and_health() -> None:
    a, site = _adapter()
    assert a.type_list() == [{"name": "DOT", "value": "DEED OF TRUST"},
                             {"name": "DOR", "value": "DEED RECONVEYANCE"},
                             {"name": "CCC", "value": "COUNTY COURT CERTIF & ORDER"}]  # fmt: skip
    assert ne.site_counties(_client(site)) == [(14, "Adams"), (8, "Hall")]
    report = a.health()
    assert report.ok and report.rows == 45
    assert not _adapter(FakeSite(total=0))[0].health().ok
    assert a.source_row()["jurisdiction"] == "31079"


def test_default_client_keeps_a_cookie_session() -> None:
    cls = type("T", (ne.NebraskaDeedsOnline,), {"source_id": CONFIG.source_id, "config": CONFIG})
    a = cls()
    assert a._transport is not None and a.client.min_interval_s == 3.0


# --- rows ---------------------------------------------------------------------------------


def _body(rows: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    return {"from": "2026-12-01", "to": "2026-12-07", "total": len(rows), "pages": 1,
            "rows_read": len(rows), "partial": False, "rows": rows, **over}  # fmt: skip


def _r(number: str, code: str, grantors: list[str], grantees: list[str],
       filed: str = "12/01/2026") -> dict[str, Any]:  # fmt: skip
    return {"number": number, "filed": filed, "code": code, "legal": ["LOT 1 TEST SUBDIVISION"],
            "grantors": grantors, "grantees": grantees}  # fmt: skip


def test_normalize_roles_types_and_creditor_side() -> None:
    a, _ = _adapter()
    out = _norm(a, _body([
        _r("2026-07001", "DOT", ["TESTOWNER A", "TESTOWNER B"], ["TESTOWNER BANK NA"]),
        _r("2026-07002", "FTL", ["INTERNAL REVENUE SERVICE"], ["TESTOWNER A"]),
        _r("2026-07003", "FTL", ["TESTOWNER C"], ["TESTOWNER D"]),  # names decide nothing
        _r("2026-07004", "ZZNEW", ["TESTOWNER C"], ["PUBLIC"]),
        _r("2026-07004", "ZZNEW", ["TESTOWNER C"], ["PUBLIC"]),  # a repeat
        _r("2026-07005", "DEATHC", ["TESTOWNER E"], ["TESTOWNER F"]),
    ]))  # fmt: skip
    inst = {i["instrument_uid"].split(":")[1]: i for i in _of(out, "instrument")}
    assert sorted(inst) == ["2026-07001", "2026-07002", "2026-07003", "2026-07004"]
    dot = inst["2026-07001"]
    assert (dot["doc_type"], dot["doc_type_raw"], dot["recorded_on"], dot["recorded_seq"]) == (
        "DEED_OF_TRUST", "DEED OF TRUST", date(2026, 12, 1), 202607001)  # fmt: skip
    assert dot["legal_desc_raw"] == "LOT 1 TEST SUBDIVISION"
    assert (inst["2026-07004"]["doc_type"], inst["2026-07004"]["doc_type_raw"]) == (
        "OTHER", "ZZNEW")  # fmt: skip
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {(i["instrument_uid"].split(":")[1], names[i["party_id"]], i["role"])
             for i in _of(out, "instrument_party")}  # fmt: skip
    assert ("2026-07001", "TESTOWNER B", "borrower") in roles
    assert ("2026-07001", "TESTOWNER BANK NA", "lender") in roles
    # The IRS is the grantor here: it is the creditor whichever side it is on.
    assert ("2026-07002", "INTERNAL REVENUE SERVICE", "creditor") in roles
    assert ("2026-07002", "TESTOWNER A", "debtor") in roles
    assert ("2026-07003", "TESTOWNER C", "debtor") in roles  # the code's own roles
    assert not any(n == "PUBLIC" for _, n, _ in roles)  # a placeholder names nobody
    issues = [i["issue_code"] for i in _of(out, "data_issue")]
    assert issues == ["unknown_doc_code"]
    assert ne.side_roles(None, CODES["DOT"], ["X"], ["Y"]) == ("borrower", "lender")
    # A notice naming only the taxpayer: the government is the code itself.
    ftl = CODES["FTL"]
    assert ne.side_roles("us_government", ftl, ["TESTOWNER A"], []) == ("debtor", "other")
    assert ne.side_roles("us_government", ftl, [], ["TESTOWNER A"]) == ("other", "debtor")
    assert ne.side_roles("us_government", ftl, ["A"], ["B"]) == ("debtor", "creditor")


def test_normalize_issues() -> None:
    a, _ = _adapter()
    out = _norm(a, _body([
        _r("2026-07001", "DOT", ["TESTOWNER A"], ["TESTOWNER B"], filed=""),
        _r("2026-07002", "DOT", ["TESTOWNER A"], ["TESTOWNER B"], filed="12/20/2026"),
    ], total=45))  # fmt: skip
    assert _of(out, "instrument") == []
    assert sorted(i["issue_code"] for i in _of(out, "data_issue")) == [
        "missing_doc_type_or_recorded_date",
        "recorded_after_retrieval",
        "search_rows_missing",
    ]
    partial = _norm(a, _body([], total=45, partial=True))
    assert _of(partial, "data_issue") == []


def test_scrub_fixture() -> None:
    a, _ = _adapter()
    body = _body([_r("2026-07001", "DOT", ["REAL NAME ONE"], ["PUBLIC"])])
    body["rows"][0]["legal"] = ["123 REAL STREET LOT 4"]
    out = json.loads(type(a).scrub_fixture(canonical_json(body)))
    r = out["rows"][0]
    assert r["grantors"][0].startswith("TESTOWNER ") and r["grantees"] == ["PUBLIC"]
    assert r["legal"] == [ne.TEST_LEGAL]


# --- the county configs -------------------------------------------------------------------

CONFIGS = sorted(p.stem for p in (CONFIG_DIR / "recorders").glob("ne.*.recorder_index.yaml")
                 if f"platform: {ne.PLATFORM}" in p.read_text())  # fmt: skip


def test_every_county_config_is_registered() -> None:
    registered = sorted(c.source_id for c in REGISTRY if issubclass(c, ne.NebraskaDeedsOnline))
    assert registered == CONFIGS


# What exclude_codes may hold: vital, family, guardianship, medical and military records.
VITAL_WORDS = ("DEATH CERT", "CERTIFICATE OF DEATH", "CERTIFICATE - DEATH", "BIRTH", "MARRIAGE",
               "DIVORCE", "ADOPTION", "GUARDIAN", "CONSERV", "MEDICAL", "MILITARY", "DD214",
               "DD 214")  # fmt: skip


@pytest.mark.parametrize("sid", CONFIGS)
def test_county_config(sid: str) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text())
    cfg = by_source_id(sid).config  # type: ignore[attr-defined]
    assert raw["first_day"] == date(2016, 12, 11)  # owner decision 2026-12-11
    assert cfg.county_fips.startswith("31") and cfg.codes
    assert all(spec.doc_type in DOC_TYPES for spec in cfg.codes.values())
    assert "2026-12-15" in cfg.terms["owner_decision"]
    for desc in cfg.excluded.values():
        assert any(w in desc.upper() for w in VITAL_WORDS), desc


@pytest.mark.parametrize("sid", CONFIGS)
def test_recorded_fixture_is_pseudonymized_and_loads(
    sid: str, empty_db: duckdb.DuckDBPyConnection
) -> None:
    paths = sorted((FIX / sid).glob("*.json"))
    if not paths:
        pytest.skip("no fixture recorded for this county")
    clock = fixed_clock(datetime(2026, 12, 15, 13, tzinfo=UTC))
    cls = by_source_id(sid)
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            for name in r["grantors"] + r["grantees"]:
                assert name.startswith("TESTOWNER") or name.upper() in cls.config.skip_names, name  # type: ignore[attr-defined]
            assert all(x == ne.TEST_LEGAL for x in r["legal"])
        content = path.read_bytes()
        fetched = Fetched(sid, path.as_uri(), AT, 200, content, "application/json")
        load_rows(empty_db, "fetch_log", [{
            "fetch_id": fetch_id(fetched), "source_id": sid, "adapter": cls.__name__,
            "adapter_version": cls.adapter_version, "request": fetched.request,
            "retrieved_at": AT, "http_status": 200, "content_sha256": sha256_hex(content),
            "raw_path": str(path), "bytes": len(content)}], clock)  # fmt: skip
        by_table: dict[str, list[dict[str, Any]]] = {}
        for item in cls().normalize(fetched):
            by_table.setdefault(item.table, []).append(dict(item.row))
        assert "unknown_doc_code" not in {i["issue_code"] for i in by_table.get("data_issue", [])}
        for table, rows in by_table.items():
            load_rows(empty_db, table, rows, clock)
    n = empty_db.execute("SELECT count(*) FROM instrument").fetchone()
    assert n is not None and n[0] > 0
    assert provenance_violations(empty_db) == []
