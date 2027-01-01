"""Compiled Technologies IDX Search recorder indexes (Ohio and West Virginia): DevExpress
callbacks and an Excel export. Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import io
import json
import zipfile
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

import duckdb
import pytest
import yaml

from equity import lake
from equity.adapters import compiled_idx as ci
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import USER_AGENT, PoliteClient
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
BASE = "https://testoh.compiled-technologies.com/"
CODES = {
    "MORTGAGE": CodeSpec("MORTGAGE", "borrower", "lender", None, "MORTGAGE"),
    "RELEASE OF MORTGAGE": CodeSpec("RELEASE", "lender", "borrower", None, "RELEASE OF MTG"),
    "DEED": CodeSpec("DEED", "grantor", "grantee", None, "DEED"),
    "JUDGMENT": CodeSpec("JUDGMENT_LIEN", "debtor", "creditor", None, "JUDGMENT"),
}
CONFIG = ci.IdxConfig(
    source_id="oh.testcounty.recorder_index",
    name="Test County OH Recorder",
    county_name="Meigs",
    county_fips="39105",
    base_url=BASE,
    first_day=date(2026, 11, 1),
    index_lag_days=7,
    span_days=7,
    min_interval_s=3.0,
    skip_names=frozenset({"PUBLIC"}),
    codes=CODES,
    excluded={"CHILD SUPPORT": "CHILD SUPPORT"},
    terms={
        "url": BASE,
        "summary": "t",
        "checked_on": "x",
        "robots_checked_on": "x",
        "cost_model": "free",
    },
)
HEADER = ["Index", "Image", "Flag", "Status", "Date", "Document", "Book Page", "Pages", "Sub",
          "Name", "Sub2", "Other", "Description", "Cross Date", "Instrument"]  # fmt: skip


def _items(values: Sequence[str]) -> str:
    return ",".join(f"{{'value':'{v}','text':'{v}'}}" for v in values)


def _grid(grid_id: str, values: Sequence[str]) -> str:
    return "".join(
        f'<tr id="{grid_id}_DXDataRow{i}" class="dxgvDataRow">\n<td class="dxgvCommandColumn">'
        f'<input value="C" type="text" /></td><td class="dxgv">{escape(v)}</td></tr>'
        for i, v in enumerate(values)
    )


def page(keys: Sequence[str] = ("Name", "Book & Page", "Date Range"), title: str = "IDX Search"
         ) -> str:  # fmt: skip
    return (
        f"<html><head><title>{title} Test</title></head><body><form>"
        '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="vs1" />'
        '<input type="hidden" name="__EVENTVALIDATION" value="ev&amp;1" />'
        '<input name="CallFormPanel$contentSplitter$CallToolPanel$cboKey" value="Name" />'
        '<input type="submit" name="btnGo" value="Go" />'
        "<script>ASPx.createControl(ASPxClientListBox,'CallFormPanel_contentSplitter_CallTool"
        "Panel_cboKey_DDD_L','',{'uniqueID':'x','isComboBoxList':true,'itemsInfo':["
        + _items(keys) + "]});</script>"
        + "<table>" + _grid("CallFormPanel_contentSplitter_tabSelection_grdTypes",
                            ["DEED", "MORTGAGE", "JUDGMENT"]) + "</table>"
        "</form></body></html>"
    )  # fmt: skip


def _cell(ref: str, value: str) -> str:
    if value.isdigit() and len(value) == 5:
        return f'<c r="{ref}"><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'


def xlsx(rows: Sequence[Mapping[str, str]], header: Sequence[str] = HEADER) -> bytes:
    """An export sheet: the header (its first cell a shared string) and one row per dict."""
    cols = [chr(ord("A") + i) for i in range(len(header))]
    lines = ['<row r="1"><c r="A1" t="s"><v>0</v></c>'
             + "".join(_cell(f"{c}1", h) for c, h in zip(cols[1:], header[1:], strict=True))
             + "</row>"]  # fmt: skip
    for n, r in enumerate(rows, start=2):
        lines.append(f'<row r="{n}">' + "".join(
            _cell(f"{c}{n}", r.get(h, "")) for c, h in zip(cols, header, strict=True)
            if r.get(h, "")) + "</row>")  # fmt: skip
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}><si><t>{header[0]}</t></si></sst>")
        sheet = f"<worksheet {ns}><sheetData>{''.join(lines)}</sheetData></worksheet>"
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _x(number: str, doc: str, sub: str, name: str, sub2: str, other: str,
       day: str = "46357", book_page: str = "419 @ 2106", desc: str = "LOT 1 TEST SUBDIVISION"
       ) -> dict[str, str]:  # fmt: skip
    return {"Index": "1", "Date": day, "Document": doc, "Book Page": book_page, "Pages": "3",
            "Sub": sub, "Name": name, "Sub2": sub2, "Other": other, "Description": desc,
            "Instrument": number}  # fmt: skip


def _export_rows(n: int) -> list[dict[str, str]]:
    """n party-pair rows: two per instrument, the types in turn (CHILD SUPPORT is dropped)."""
    docs = ["MORTGAGE", "DEED", "CHILD SUPPORT", "ZZNEW"]
    out = []
    for i in range(n):
        k = i // 2
        doc = docs[k % len(docs)]
        out.append(_x(f"2026{k:08d}", doc, "GRANTOR", f"TESTOWNER G{k}", "GRANTEE",
                      f"TESTOWNER E{k}{'B' if i % 2 else ''}"))  # fmt: skip
    return out


class FakeSite:
    """Default.aspx, setsession, the Date and Search callbacks and the Excel export."""

    def __init__(self, total: int = 12, home: str | None = None, answer: str | None = None,
                 export: bytes | None = None, pages: Sequence[str] = ()) -> None:  # fmt: skip
        self.total = total
        self.pages = list(pages)  # the results grid's later pages, in order
        self.turned = 0
        self.home = home or page()
        self.answer = answer
        self.export = export
        self.calls: list[tuple[str, str, Any]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.calls.append(("GET", url, dict(headers)))
        if url.endswith("/robots.txt"):
            return 404, b"<html>not found</html>", "text/html"
        return 200, self.home.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        if url.endswith("/setsession"):
            self.calls.append(("POST", url, (dict(headers), json.loads(body))))
            return 200, b'{"d":null}', "application/json"
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.calls.append(("POST", url, f))
        assert f["__VIEWSTATE"] == "vs1" and f["__EVENTVALIDATION"] == "ev&1"
        assert f[ci._KEY] == "Date Range" and "btnGo" not in f
        if f.get("__CALLBACKID") == ci._RESULTS_UNIQUE:
            assert f["__CALLBACKPARAM"] == "c0:KV|2;[];GB|20;12|PAGERONCLICK3|PBN;"
            state = json.loads(f[ci._RESULTS_UNIQUE])
            assert state["callbackState"] == f"cs{self.turned}"  # the last page's state
            self.turned += 1
            return 200, self.pages.pop(0).encode(), "text/plain"
        if f.get("__CALLBACKPARAM") == "c0:Date":
            return 200, b"s/*DX*/({'id':0,'result':''})", "text/plain"
        if f.get("__CALLBACKPARAM") == "c0:Search":
            if self.answer is not None:
                return 200, self.answer.encode(), "text/plain"
            found = (f"Page 1 of 1 ({self.total} items)" if self.total
                     else "<td>0 Instruments</td>")  # fmt: skip
            return 200, f"s/*DX*/({{'id':0,'result':'<div class=\\'x\\'>{found}</div>'}})"\
                .encode(), "text/plain"  # fmt: skip
        assert f["__EVENTTARGET"] == "ExportExcel"
        content = self.export if self.export is not None else xlsx(_export_rows(self.total))
        return 200, content, "application/vnd.ms-excel"


def _client(site: FakeSite) -> PoliteClient:
    return PoliteClient(
        min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
        sleep=lambda _s: None, now=lambda: AT,
    )  # fmt: skip


def _adapter(site: FakeSite | None = None, **cfg: Any) -> tuple[ci.CompiledIdx, FakeSite]:
    site = site or FakeSite()
    config = dataclasses.replace(CONFIG, **cfg)
    cls = type("T", (ci.CompiledIdx,), {"source_id": config.source_id, "config": config})
    return cls(client=_client(site)), site


def _norm(a: ci.CompiledIdx, body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(a.source_id, BASE + "Default.aspx", AT, 200, canonical_json(body),
                "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


# --- config -------------------------------------------------------------------------------


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "source_id": "oh.testcounty.recorder_index", "platform": ci.PLATFORM, "name": "x",
        "county_name": "Meigs", "county_fips": "39105", "base_url": BASE,
        "first_day": "2016-12-11", "index_lag_days": 7, "span_days": 7, "min_interval_s": 3.0,
        "terms": CONFIG.terms,
        "codes": {"MORTGAGE": {"name": "MORTGAGE", "doc_type": "MORTGAGE",
                               "grantors": "borrower", "grantees": "lender"}},
        "exclude_codes": {"CHILD SUPPORT": "CHILD SUPPORT"},
    }  # fmt: skip
    d.update(over)
    return d


def test_load_config_and_its_checks() -> None:
    cfg = ci.load_config(_raw())
    assert cfg.first_day == date(2016, 12, 11) and cfg.search_url == BASE + "Default.aspx"
    assert ci.load_config(_raw(base_url="http://129.71.0.1/IDXSearch/")).base_url.endswith("h/")
    bad: list[dict[str, Any]] = [
        {"min_interval_s": 1.0},
        {"span_days": 0},
        {"span_days": 32},
        {"county_fips": "48001"},
        {"base_url": BASE + "Default.aspx"},
        {"base_url": "https://x.org"},
        {"exclude_codes": {"MORTGAGE": "MORTGAGE"}},
    ]
    for over in bad:
        with pytest.raises(ValueError, match=r"config/recorders/oh\.testcounty"):
            ci.load_config(_raw(**over))


def test_session_id_is_one_fixed_value_from_our_user_agent() -> None:
    import hashlib

    assert hashlib.sha256(USER_AGENT.encode()).hexdigest() == ci.SESSION_ID
    a, site = _adapter()
    a.search(date(2026, 12, 1), date(2026, 12, 7))
    b, other = _adapter()
    b.search(date(2026, 12, 1), date(2026, 12, 7))
    sent = [c[2] for s in (site, other) for c in s.calls if c[1].endswith("/setsession")]
    assert [body for _, body in sent] == [{"id": ci.SESSION_ID}] * 2
    assert all(h["Content-Type"].startswith("application/json") for h, _ in sent)
    assert all(c[2]["User-Agent"] == USER_AGENT for c in site.calls if c[0] == "GET")


def test_span_partitions_are_fixed_windows() -> None:
    parts = list(ci.span_partitions("s", date(2026, 11, 1), date(2026, 12, 1), 7, 7))
    assert parts[0] == {"from": "2026-11-15", "to": "2026-11-21"} and len(parts) == 3
    later = list(ci.span_partitions("s", date(2026, 11, 1), date(2026, 12, 9), 7, 7))
    assert set(map(str, parts)) <= set(map(str, later))  # a window never changes
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(ci.span_partitions("s", None, date(2026, 12, 1), 7, 7))
    a, _ = _adapter()
    assert list(a.partitions())[-1] == {"from": "2026-11-01", "to": "2026-11-07"}


# --- parsing ------------------------------------------------------------------------------


def test_parsing_helpers() -> None:
    p = page()
    assert ci.list_items(p, "CallFormPanel_contentSplitter_CallToolPanel_cboKey") == [
        "Name", "Book & Page", "Date Range"]  # fmt: skip
    assert ci.list_items(p, "nope") == []
    assert ci.grid_column(p, "CallFormPanel_contentSplitter_tabSelection_grdTypes") == [
        "DEED", "MORTGAGE", "JUDGMENT"]  # fmt: skip
    assert ci.form_fields(p) == {"__VIEWSTATE": "vs1", "__EVENTVALIDATION": "ev&1",
                                 ci._KEY: "Name"}  # fmt: skip
    assert ci.item_count("<b>Page 1 of 5 (461 items)</b>") == 461
    assert ci.item_count("<td> 0 Instruments </td>") == 0 and ci.item_count("<p>") is None
    assert ci.item_count("<td> No data to paginate <b>") == 0  # an older build
    assert ci.callback_text("a\\'b\\/c\\r\\nd") == "a'b/c\nd"
    assert ci.excel_day("46328") == date(2026, 11, 2) == ci.excel_day("11/02/2026 0:00")
    assert ci.excel_day("13/45/2026") is None and ci.excel_day("") is None
    assert ci.book_page("419 @ 2106") == ("419", "2106") and ci.book_page("") == (None, None)
    assert ci.instrument_key({"instrument": "", "book_page": "419 @ 2106"}) == "419@2106"
    assert ci.instrument_key({"instrument": "", "book_page": ""}) == ""
    rows = ci.xlsx_rows(xlsx([_x("202600000001", "DEED", "GRANTOR", "TESTOWNER  A",
                                 "GRANTEE", "TESTOWNER B")]))  # fmt: skip
    assert rows[0]["name"] == "TESTOWNER A" and rows[0]["date"] == "46357"
    assert rows[0]["status"] == "" and rows[0]["type"] == "DEED"
    assert ci.xlsx_rows(xlsx([], header=HEADER)) == []
    with pytest.raises(ci.SearchRefused, match="export columns changed"):
        ci.xlsx_rows(xlsx([], header=[h for h in HEADER if h != "Sub2"]))
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml",
                   '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/'
                   'main"><sheetData/></worksheet>')  # fmt: skip
    assert ci.xlsx_rows(empty.getvalue()) == []


# --- requests -----------------------------------------------------------------------------


def test_search_sets_dates_then_searches_then_exports() -> None:
    a, site = _adapter(FakeSite(total=12))
    total, rows = a.search(date(2026, 12, 1), date(2026, 12, 7))
    assert (total, len(rows)) == (12, 12)
    posts = [c for c in site.calls if c[0] == "POST" and not c[1].endswith("setsession")]
    date_cb, search_cb, export = (c[2] for c in posts)
    assert (date_cb["__CALLBACKID"], date_cb["__CALLBACKPARAM"]) == (ci._TOOL, "c0:Date")
    assert search_cb["__CALLBACKPARAM"] == "c0:Search" and "__CALLBACKID" not in export
    assert date_cb[ci._DATES + "FromDate"] == "12/01/2026"
    assert date_cb[ci._DATES + "ThruDate"] == "12/07/2026"
    assert json.loads(date_cb[ci._DATES + "FromDate$State"])["rawValue"] == "1796083200000"
    assert date_cb[ci._DATES_ID + "ThruDate_Raw"] == "1796601600000"
    assert all(date_cb[f"{ci._TOOL}${n}"] == "" for n in ci._NAME_FIELDS)
    # The session is opened once and reused.
    a.search(date(2026, 12, 8), date(2026, 12, 14))
    assert sum(c[0] == "GET" and c[1].endswith("Default.aspx") for c in site.calls) == 1
    assert a.search(date(2026, 12, 1), date(2026, 12, 1)) == (12, rows)
    assert _adapter(FakeSite(total=0))[0].search(date(2026, 12, 1), date(2026, 12, 1)) == (0, [])


def test_fetch_drops_excluded_types_and_limit_keeps_n_of_each() -> None:
    a, _ = _adapter(FakeSite(total=16))
    data = json.loads(a.fetch(FetchRequest({"from": "2026-12-01", "to": "2026-12-07"})).content)
    assert (data["total"], data["rows_read"], data["partial"]) == (16, 16, False)
    assert "CHILD SUPPORT" not in {r["type"] for r in data["rows"]} and len(data["rows"]) == 12
    one = json.loads(a.fetch(FetchRequest({"day": "2026-12-01", "limit": "1"})).content)
    assert one["partial"] and one["from"] == one["to"] == "2026-12-01"
    # One instrument of each type, both of its party-pair rows.
    assert sorted(r["type"] for r in one["rows"]) == ["DEED"] * 2 + ["MORTGAGE"] * 2 + [
        "ZZNEW"] * 2  # fmt: skip
    with pytest.raises(ValueError, match="1 to 31 days"):
        a.fetch(FetchRequest({"from": "2026-12-07", "to": "2026-12-01"}))
    with pytest.raises(ValueError, match="1 to 31 days"):
        a.fetch(FetchRequest({"from": "2026-11-01", "to": "2026-12-02"}))


def _week(day: str, *names: str) -> bytes:
    return xlsx([_x(f"2026{day}", "DEED", "GRANTOR", n, "GRANTEE", "TESTOWNER E", day=day)
                 for n in names])  # fmt: skip


class StuckSite(FakeSite):
    """A session that answers its first `stuck` exports with an earlier week's rows."""

    def __init__(self, stuck: int, right: bytes) -> None:
        super().__init__(total=1)
        self.stuck, self.right = stuck, right

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        if b"ExportExcel" in body:
            self.export = _week("46350", "TESTOWNER OLD") if self.stuck > 0 else self.right
            self.stuck -= 1
        return super().post(url, headers, body, timeout)


def _sessions(site: FakeSite) -> int:
    return sum(c[0] == "POST" and c[1].endswith("/setsession") for c in site.calls)


def test_an_answer_for_another_week_is_asked_again_in_a_new_session() -> None:
    week = FetchRequest({"from": "2026-12-01", "to": "2026-12-07"})
    a, site = _adapter(StuckSite(stuck=1, right=_week("46357", "TESTOWNER NEW")))
    rows = json.loads(a.fetch(week).content)["rows"]
    assert [r["name"] for r in rows] == ["TESTOWNER NEW"] and _sessions(site) == 2
    # A right answer costs nothing more: one session, one export.
    a, site = _adapter(FakeSite(total=2))
    a.fetch(week)
    assert _sessions(site) == 1
    assert sum("__EVENTTARGET" in c[2] for c in site.calls if c[0] == "POST") == 1


def test_an_answer_wrong_twice_is_never_returned_and_the_next_week_starts_afresh() -> None:
    a, site = _adapter(StuckSite(stuck=2, right=_week("46364", "TESTOWNER NEXT")))
    with pytest.raises(ci.SearchRefused, match=r"2026-12-01 to 2026-12-07, got 2026-11-24") as e:
        a.fetch(FetchRequest({"from": "2026-12-01", "to": "2026-12-07"}))
    # The week is left for the next build; the site did not refuse us, so the build goes on.
    assert lake._leaves_the_rest(a, e.value) and "TESTOWNER" not in str(e.value)
    assert _sessions(site) == 2
    data = json.loads(a.fetch(FetchRequest({"from": "2026-12-08", "to": "2026-12-14"})).content)
    assert [r["name"] for r in data["rows"]] == ["TESTOWNER NEXT"] and _sessions(site) == 3


def test_other_days() -> None:
    first, last = date(2026, 12, 1), date(2026, 12, 7)
    days = ["46357", "46363.0", "12/07/2026", "", "n/a"]  # both ends, and no readable day
    assert ci.other_days([{"date": d} for d in days], first, last) == []
    mixed = [{"date": d} for d in ("46364", "46357", "11/30/2026", "46364")]
    assert ci.other_days(mixed, first, last) == [date(2026, 11, 30), date(2026, 12, 8)]


def test_refusals_logins_and_challenges() -> None:
    day = date(2026, 12, 1)
    login = page(title="IDX Login").replace("<form>", '<form><input name="txtPassword" />')
    a, site = _adapter(FakeSite(home=login))
    with pytest.raises(ChallengeError, match="asks for a login"):
        a.search(day, day)
    assert not any(c[1].endswith("setsession") for c in site.calls)
    a, _ = _adapter(FakeSite(home=page() + '<div class="g-recaptcha"></div>'))
    with pytest.raises(ChallengeError, match="not attempted"):
        a.search(day, day)
    a, _ = _adapter(FakeSite(home=page(keys=("Name",))))
    with pytest.raises(ci.SearchRefused, match="no Date Range search"):
        a.search(day, day)
    a, _ = _adapter(FakeSite(answer="s/*DX*/({'id':0,'result':'<p>error</p>'})"))
    with pytest.raises(ci.SearchRefused, match="no item count"):
        a.search(day, day)
    a, _ = _adapter(FakeSite(export=b"%PDF-1.4"))
    with pytest.raises(ci.SearchRefused, match="not a spreadsheet"):
        a.search(day, day)

    class Down(FakeSite):
        def get(self, url: str, headers: Mapping[str, str], timeout: float
                ) -> tuple[int, bytes, str]:  # fmt: skip
            if url.endswith("robots.txt"):
                return 404, b"", "text/html"
            return 503, b"busy", "text/html"

    a, _ = _adapter(Down())
    with pytest.raises(RuntimeError, match="HTTP 503"):
        a.open_session()
    report = a.health()
    assert not report.ok and "503" in report.detail


GRID_HEADER = ["Image", "Flag", "Status", "Date", "Document", "Book Page", "Pages", "Sub", "Name",
               "Description", "Instrument"]  # fmt: skip


def grid_answer(rows: Sequence[Sequence[str]], total: int, page: int = 0) -> str:
    """An older build's results grid, one party per row, 100 rows a page: the search answer
    (page 0, the grid's createControl call carrying its state) or a "next page" answer (the
    state first)."""
    head = "".join(f'<td id="{ci._RESULTS}_col{i}" class="dxgvHeader">{h}</td>'
                   for i, h in enumerate(GRID_HEADER))  # fmt: skip
    body = "".join(
        f'<tr id="{ci._RESULTS}_DXDataRow{n}" class="dxgvDataRow">'
        + "".join(f"<td>{escape(c)}</td>" for c in ["Image", "", "Verified", *r]) + "</tr>"
        for n, r in enumerate(rows)
    )  # fmt: skip
    pages = -(-total // 100)
    pager = f"Page {page + 1} of {pages} ({total} items)" if total else "No data to paginate"
    state = f"{{'focusedRow':'','keys':['  1'],'callbackState':'cs{page}','scrollState':null}}"
    control = f"'pageRowCount':{len(rows)},'pageIndex':{page},'pageCount':{pages}"
    html = f"<table><tr>{head}</tr>{body}</table><b>{pager}</b>"
    if page:
        return f"s/*DX*/({{'id':0,'result':{{'stateObject':{state},'html':'{html}',{control}}}}})"
    grid = f"ASPx.createControl(ASPxClientGridView,'{ci._RESULTS}','grd',"
    script = f"{grid}{{'stateObject':{state},{control}}});"
    return f"s/*DX*/({{'id':0,'result':'{html}<script>{script}</script>'}})"


def _grid_row(n: int) -> list[str]:
    return ["11/02/2026", "DEED", "48 @ 119", "1", "GRANTOR" if n % 2 else "GRANTEE",
            f"TESTOWNER P{n}", "", f"2026{n // 2:08d}"]  # fmt: skip


def test_grid_results_read_the_answer_grid() -> None:
    rows = [["11/02/2026", "RELEASE", "48 @ 119", "1", "CREDITOR", "TESTOWNER BANK",
             "LOT 1 TEST SUBDIVISION", "202600005234"],
            ["11/02/2026", "RELEASE", "48 @ 119", "1", "DEBTOR", "TESTOWNER A", "",
             "202600005234"]]  # fmt: skip
    a, site = _adapter(FakeSite(answer=grid_answer(rows, 2)), results="grid")
    total, got = a.search(date(2026, 11, 2), date(2026, 11, 2))
    assert total == 2 and [r["sub"] for r in got] == ["CREDITOR", "DEBTOR"]
    assert got[0]["date"] == "11/02/2026" and got[0]["other"] == "" and got[1]["seq"] == "2"
    posts = [c[2] for c in site.calls if c[0] == "POST" and isinstance(c[2], dict)]
    assert not any(p.get("__EVENTTARGET") == "ExportExcel" for p in posts)
    assert not any(p.get("__CALLBACKID") == ci._RESULTS_UNIQUE for p in posts)  # one page
    out = _norm(a, _body(got))
    roles = {p["role"] for p in _of(out, "instrument_party")}
    assert roles == {"creditor", "debtor"}
    assert _of(out, "instrument")[0]["recorded_on"] == date(2026, 11, 2)
    a, _ = _adapter(FakeSite(answer=grid_answer([], 0)), results="grid")
    assert a.search(date(2026, 11, 3), date(2026, 11, 3)) == (0, [])
    with pytest.raises(ci.SearchRefused, match="grid columns changed"):
        ci.grid_rows("<table></table>")
    assert ci.load_config(_raw(results="grid")).results == "grid"
    with pytest.raises(ValueError, match="results is export or grid"):
        ci.load_config(_raw(results="pdf"))


def test_grid_results_page_through_every_row() -> None:
    every = [_grid_row(n) for n in range(250)]
    site = FakeSite(answer=grid_answer(every[:100], 250),
                    pages=[grid_answer(every[100:200], 250, 1),
                           grid_answer(every[200:], 250, 2)])  # fmt: skip
    a, site = _adapter(site, results="grid")
    data = json.loads(a.fetch(FetchRequest({"from": "2026-11-02", "to": "2026-11-08"})).content)
    assert (data["total"], data["rows_read"]) == (250, 250) and not site.pages
    assert [r["seq"] for r in data["rows"]] == [str(n) for n in range(1, 251)]
    assert data["rows"][249]["name"] == "TESTOWNER P249"
    issues = {i["issue_code"] for i in _of(_norm(a, data), "data_issue")}
    assert "search_rows_missing" not in issues
    report = _adapter(
        FakeSite(
            answer=grid_answer(every[:100], 250),
            pages=[grid_answer(every[100:200], 250, 1), grid_answer(every[200:], 250, 2)],
        ),
        results="grid",
    )[0].health()
    assert report.ok and report.rows == 250
    # A page that does not turn, or turns up empty, stops the read.
    stuck = FakeSite(answer=grid_answer(every[:100], 250), pages=[grid_answer(every[:100], 250)])
    with pytest.raises(ci.SearchRefused, match="did not turn to page 2 of 3"):
        _adapter(stuck, results="grid")[0].search(date(2026, 11, 2), date(2026, 11, 8))
    empty = FakeSite(answer=grid_answer(every[:100], 250), pages=[grid_answer([], 250, 1)])
    with pytest.raises(ci.SearchRefused, match="did not turn"):
        _adapter(empty, results="grid")[0].search(date(2026, 11, 2), date(2026, 11, 8))


def test_grid_state() -> None:
    first = grid_answer([_grid_row(0)], 150)
    state, index = ci.grid_state(first)
    assert json.loads(state)["callbackState"] == "cs0" and index == 0
    state, index = ci.grid_state(grid_answer([_grid_row(0)], 150, 1))
    assert json.loads(state)["callbackState"] == "cs1" and index == 1
    for broken, why in (("<table></table>", "carries no state"),
                        ("'stateObject':{'a':{'b':1}", "cut off"),
                        ("'stateObject':{a:1}", "does not parse")):  # fmt: skip
        with pytest.raises(ci.SearchRefused, match=why):
            ci.grid_state(broken)


def test_health_and_source_row() -> None:
    a, _ = _adapter()
    report = a.health()
    assert report.ok and report.rows == 12
    assert not _adapter(FakeSite(total=0))[0].health().ok
    assert a.source_row()["jurisdiction"] == "39105"


def test_default_client_keeps_a_cookie_session() -> None:
    cls = type("T", (ci.CompiledIdx,), {"source_id": CONFIG.source_id, "config": CONFIG})
    a = cls()
    assert a._transport is not None and a.client.min_interval_s == 3.0


# --- rows ---------------------------------------------------------------------------------


def _body(rows: list[dict[str, str]], **over: Any) -> dict[str, Any]:
    return {"from": "2026-12-01", "to": "2026-12-07", "total": len(rows),
            "rows_read": len(rows), "partial": False, "rows": rows, **over}  # fmt: skip


def _r(number: str, doc: str, sub: str, name: str, sub2: str, other: str, day: str = "46357",
       book_page: str = "419 @ 2106") -> dict[str, str]:  # fmt: skip
    return {"seq": "1", "status": "", "date": day, "type": doc, "book_page": book_page,
            "pages": "3", "sub": sub, "name": name, "sub2": sub2, "other": other,
            "description": "LOT 1 TEST SUBDIVISION", "cross_date": "",
            "instrument": number}  # fmt: skip


def test_normalize_groups_party_pairs_into_instruments() -> None:
    a, _ = _adapter()
    out = _norm(a, _body([
        _r("202600002417", "MORTGAGE", "GRANTOR", "TESTOWNER A", "GRANTEE", "TESTOWNER BANK"),
        _r("202600002417", "MORTGAGE", "GRANTOR", "TESTOWNER B", "GRANTEE", "TESTOWNER BANK"),
        _r("202600002418", "JUDGMENT", "DEBTOR", "TESTOWNER C", "CREDITOR", "TESTOWNER LLC"),
        _r("", "DEED", "GRANTOR", "TESTOWNER D", "GRANTEE", "PUBLIC", book_page="12 @ 34"),
        _r("202600002420", "ZZNEW", "GRANTOR", "TESTOWNER E", "MISC", "TESTOWNER F"),
        _r("202600002421", "CHILD SUPPORT", "GRANTOR", "TESTOWNER G", "GRANTEE", "TESTOWNER H"),
        _r("202600002422", "MORTGAGE", "DEBTOR", "TESTOWNER J", "CREDITOR", "TESTOWNER CU"),
        _r("202600002423", "LICENSE", "GROOM", "TESTOWNER K", "BRIDE", "TESTOWNER L"),
        _r("202600002424", "DEATH RECORD", "GRANTOR", "TESTOWNER M", "", ""),
        _r("202600002425", "ADOPTION DECREE", "GRANTOR", "TESTOWNER N", "", ""),
    ]))  # fmt: skip
    inst = {i["instrument_uid"].split(":")[1]: i for i in _of(out, "instrument")}
    assert sorted(inst) == ["12@34", "202600002417", "202600002418", "202600002420",
                            "202600002422"]  # fmt: skip
    m = inst["202600002417"]
    assert (m["doc_type"], m["doc_type_raw"], m["recorded_on"], m["recorded_seq"]) == (
        "MORTGAGE", "MORTGAGE", date(2026, 12, 1), 202600002417)  # fmt: skip
    assert (m["book"], m["page"], m["legal_desc_raw"]) == ("419", "2106",
                                                           "LOT 1 TEST SUBDIVISION")  # fmt: skip
    assert inst["12@34"]["instrument_number"] is None and inst["12@34"]["recorded_seq"] is None
    assert (inst["202600002420"]["doc_type"], inst["202600002420"]["doc_type_raw"]) == (
        "OTHER", "ZZNEW")  # fmt: skip
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {(i["instrument_uid"].split(":")[1], names[i["party_id"]], i["role"])
             for i in _of(out, "instrument_party")}  # fmt: skip
    assert {("202600002417", "TESTOWNER A", "borrower"), ("202600002417", "TESTOWNER B",
            "borrower"), ("202600002417", "TESTOWNER BANK", "lender")} <= roles  # fmt: skip
    assert sum(n == "TESTOWNER BANK" for _, n, _ in roles) == 1  # one party, once
    assert ("202600002418", "TESTOWNER C", "debtor") in roles
    assert ("202600002418", "TESTOWNER LLC", "creditor") in roles
    assert ("202600002420", "TESTOWNER F", "other") in roles
    # The creditor/debtor index on a security: lender and borrower.
    assert ("202600002422", "TESTOWNER J", "borrower") in roles
    assert ("202600002422", "TESTOWNER CU", "lender") in roles
    assert not {"TESTOWNER K", "TESTOWNER M", "TESTOWNER N"} & {n for _, n, _ in roles}
    assert not any(n == "PUBLIC" for _, n, _ in roles)
    assert [i["issue_code"] for i in _of(out, "data_issue")] == ["unknown_doc_code"]


def _amount(r: dict[str, str], description: str) -> dict[str, str]:
    return {**r, "description": description}


def test_description_amounts() -> None:
    assert ci.description_amounts("AMOUNT 1,234.56") == {Decimal("1234.56")}
    assert ci.description_amounts("DEED BOOK 419 PAGE 2106 AMOUNT 75.00") == {Decimal("75.00")}
    assert ci.description_amounts("12 TEST ST AMOUNT: $ 250000") == {Decimal("250000")}
    assert ci.description_amounts("Amount 12,500.00") == {Decimal("12500.00")}
    assert ci.description_amounts("AMOUNT 1.00 AMOUNT 2.00") == {Decimal("1.00"), Decimal("2.00")}
    for none in ("LOT 1 TEST SUBDIVISION 12.50 ACRES", "AMOUNT 0.00", "AMOUNT", "",
                 "AMOUNTS DUE 5.00", "AMOUNT 1,23.00", "AMOUNT 9999999999999.00"):  # fmt: skip
        assert ci.description_amounts(none) == set(), none


def test_normalize_amounts() -> None:
    a, _ = _adapter()
    out = _norm(a, _body([
        _amount(_r("202600000010", "JUDGMENT", "DEBTOR", "TESTOWNER A", "CREDITOR",
                   "TESTOWNER LLC"), "AMOUNT 4,512.08"),
        _amount(_r("202600000010", "JUDGMENT", "DEBTOR", "TESTOWNER B", "CREDITOR",
                   "TESTOWNER LLC"), "AMOUNT 4,512.08"),
        _amount(_r("202600000011", "MORTGAGE", "GRANTOR", "TESTOWNER C", "GRANTEE",
                   "TESTOWNER BANK"), "12 TEST ST AMOUNT 150,000.00"),
        _amount(_r("202600000012", "DEED", "GRANTOR", "TESTOWNER D", "GRANTEE",
                   "TESTOWNER E"), "AMOUNT 90,000.00"),  # not an amount type
        _amount(_r("202600000013", "JUDGMENT", "DEBTOR", "TESTOWNER F", "CREDITOR",
                   "TESTOWNER LLC"), "AMOUNT 10.00"),
        _amount(_r("202600000013", "JUDGMENT", "DEBTOR", "TESTOWNER G", "CREDITOR",
                   "TESTOWNER LLC"), "AMOUNT 20.00"),
        _r("202600000014", "JUDGMENT", "DEBTOR", "TESTOWNER H", "CREDITOR", "TESTOWNER LLC"),
    ]))  # fmt: skip
    got = {i["instrument_number"]: (i["principal_amount"], i["amount_source"])
           for i in _of(out, "instrument")}  # fmt: skip
    assert got == {
        "202600000010": (Decimal("4512.08"), "index"),
        "202600000011": (Decimal("150000.00"), "index"),
        "202600000012": (None, None),
        "202600000013": (None, None),
        "202600000014": (None, None),
    }
    issues = [i for i in _of(out, "data_issue") if i["issue_code"] == "amount_ambiguous"]
    assert len(issues) == 1 and issues[0]["detail"]["amounts"] == ["10.00", "20.00"]
    assert issues[0]["detail"]["number"] == "202600000013"


def test_normalize_issues() -> None:
    a, _ = _adapter()
    out = _norm(a, _body([
        _r("202600000001", "DEED", "GRANTOR", "TESTOWNER A", "GRANTEE", "TESTOWNER B", day=""),
        _r("202600000002", "DEED", "GRANTOR", "TESTOWNER A", "GRANTEE", "TESTOWNER B",
           day="46400"),  # 2027-01-13, after retrieval
        _r("", "DEED", "GRANTOR", "TESTOWNER A", "GRANTEE", "TESTOWNER B", book_page=""),
    ], total=45))  # fmt: skip
    assert _of(out, "instrument") == []
    assert sorted(i["issue_code"] for i in _of(out, "data_issue")) == [
        "missing_doc_type_or_recorded_date",
        "missing_doc_type_or_recorded_date",
        "recorded_after_retrieval",
        "search_rows_missing",
    ]
    assert _of(_norm(a, _body([], total=45, partial=True)), "data_issue") == []


def test_scrub_fixture() -> None:
    a, _ = _adapter()
    body = _body([_r("202600000001", "DEED", "GRANTOR", "REAL NAME ONE", "GRANTEE", "PUBLIC")])
    body["rows"][0]["description"] = "123 REAL STREET LOT 4"
    body["rows"].append(_r("202600000002", "DEED", "GRANTOR", "", "GRANTEE", "REAL NAME TWO"))
    body["rows"][1]["description"] = ""
    out = json.loads(type(a).scrub_fixture(canonical_json(body)))
    r, s = out["rows"]
    assert r["description"] in type(a).fixture_placeholders()
    assert r["name"].startswith("TESTOWNER ") and r["other"] == "PUBLIC"
    assert r["description"] == ci.TEST_LEGAL and s["description"] == "" and s["name"] == ""
    assert s["other"].startswith("TESTOWNER ")


# --- the county configs -------------------------------------------------------------------

CONFIGS = sorted(p.stem for p in (CONFIG_DIR / "recorders").glob("*.recorder_index.yaml")
                 if f"platform: {ci.PLATFORM}" in p.read_text())  # fmt: skip
# What exclude_codes may hold: vital, family, criminal, medical and military records.
EXCLUDE_WORDS = ("DEATH", "BIRTH", "MARRIAGE", "DIVORCE", "ADOPTION", "GUARDIAN", "CONSERV",
                 "MEDICAL", "MEDICAID", "MILITARY", "DD214", "DD 214", "DISCHARGE", "VETERAN",
                 "SUPPORT", "CHILD ADVOCATE", "VITAL", "NAME CHANGE", "LIVING WILL",
                 "HEALTH CARE", "CONFIDENTIAL", "EXPUNGE", "CRIMINAL", "DOMESTIC",
                 "PROTECTIVE", "MINISTER", "CUSTODY", "SEALED")  # fmt: skip


def test_every_county_config_is_registered() -> None:
    registered = sorted(c.source_id for c in REGISTRY if issubclass(c, ci.CompiledIdx))
    assert registered == CONFIGS and CONFIGS


@pytest.mark.parametrize("sid", CONFIGS)
def test_county_config(sid: str) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text())
    cfg = by_source_id(sid).config  # type: ignore[attr-defined]
    assert raw["first_day"] == date(2016, 12, 11)
    assert cfg.county_fips[:2] in ("39", "54") and cfg.codes
    assert all(spec.doc_type in DOC_TYPES for spec in cfg.codes.values())
    assert "2026-12-17" in cfg.terms["owner_decision"]
    assert cfg.min_interval_s >= 2.0
    for desc in cfg.excluded.values():
        assert any(w in desc.upper() for w in EXCLUDE_WORDS), desc


@pytest.mark.parametrize("sid", CONFIGS)
def test_recorded_fixture_is_pseudonymized_and_loads(
    sid: str, empty_db: duckdb.DuckDBPyConnection
) -> None:
    paths = sorted((FIX / sid).glob("*.json"))
    if not paths:
        pytest.skip("no fixture recorded for this county")
    clock = fixed_clock(datetime(2026, 12, 15, 13, tzinfo=UTC))
    cls = by_source_id(sid)
    skip = cls.config.skip_names  # type: ignore[attr-defined]
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            for name in (r["name"], r["other"]):
                assert not name or name.startswith("TESTOWNER") or name.upper() in skip, name
            assert r["description"] in ("", ci.TEST_LEGAL)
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
        for table, rows in by_table.items():
            load_rows(empty_db, table, rows, clock)
    n = empty_db.execute("SELECT count(*) FROM instrument").fetchone()
    assert n is not None and n[0] > 0
    assert provenance_violations(empty_db) == []


def test_a_plain_tax_lien_takes_its_type_from_the_creditor() -> None:
    def kind(name: str, **sides: list[str]) -> tuple[str, str, str]:
        return ci.tax_lien_spec(name, CodeSpec("OTHER", "other", "other"), sides).mapping

    who = ["TESTOWNER PAT"]
    assert kind("TAX LIEN", CREDITOR=["WV STATE TAX DEPARTMENT"], DEBTOR=who)[0] == "TAX_LIEN_STATE"
    assert kind("TAX LIEN NO FEE", CREDITOR=["INTERNAL REVENUE SERVICE"], DEBTOR=who)[0] == (
        "TAX_LIEN_FEDERAL"
    )
    assert kind("TAX LIEN", GRANTOR=who, GRANTEE=["WEST VIRGINIA TAX DIVISION"]) == (
        "TAX_LIEN_STATE", "debtor", "creditor")  # fmt: skip
    # No tax office, both, another type, or a debtor whose name holds the words: unchanged.
    assert kind("TAX LIEN", CREDITOR=["FIRST UNITED BANK"], DEBTOR=who)[0] == "OTHER"
    both = ["STATE TAX DEPARTMENT", "INTERNAL REVENUE SERVICE"]
    assert kind("TAX LIEN", CREDITOR=both, DEBTOR=who)[0] == "OTHER"
    assert kind("TAX LIEN DEED", CREDITOR=["STATE TAX DEPARTMENT"])[0] == "OTHER"
    assert kind("TAX LIEN", CREDITOR=who, DEBTOR=["STATE TAX DEPARTMENT"])[0] == "OTHER"
