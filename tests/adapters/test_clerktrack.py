"""ClerkTrack Web county clerk index (Otero and Hidalgo NM). Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import clerktrack as ct
from equity.adapters import day_index as di
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
DAY = date(2026, 12, 1)
SID = "nm.testcounty.recorder_index"
FIX = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
COUNTIES = ("nm.otero.recorder_index", "nm.hidalgo.recorder_index")
CONFIG = di.DayIndexConfig(
    platform="clerktrack",
    source_id=SID,
    name="Test County",
    state="NM",
    county_name="Test",
    county_fips="35035",
    base_url="http://x.test/CTWeb/",
    first_day=DAY,
    index_lag_days=7,
    skip_names=frozenset({"PUBLIC"}),
    codes={
        "MORTGAGE": CodeSpec("MORTGAGE", "borrower", "lender", None, "MORTGAGE"),
        "ST TX LIEN": CodeSpec("TAX_LIEN_STATE", "other", "other", None, "ST TX LIEN"),
        "REL MTG": CodeSpec("RELEASE", "lender", "borrower", "releases", "REL MTG"),
    },
    creditor_sides={"ST TX LIEN": "new_mexico_state"},
    excluded=frozenset({"MARRIAGE"}),
    terms={},
)

LOGIN = (
    '<form><input type="hidden" name="__VIEWSTATE" value="login" />'
    '<input name="txtUser" type="text" /><input name="txtPwd" type="password" />'
    '<input type="submit" name="btnPublic" value="Public Login" /></form>'
)
SEARCH = (
    '<form><input type="hidden" name="__VIEWSTATE" value="search" />'
    '<input name="txtDateF" type="text" /><input name="txtDateT" type="text" />'
    '<select name="lstTypes" multiple="multiple"><option value=""></option>'
    '<option value="80">LIEN</option></select>'
    '<select name="subdivision"><option value="1">TEST</option></select></form>'
)


def _row(n: str, code: str, grantors: str, grantees: str, remark: str = "N/A",
         filed: str = "12/1/2026") -> str:  # fmt: skip
    go = f"window.location=&#39;viewdetails.aspx?param=k{n}&amp;x=1&#39;;"
    cells = (n, "&nbsp;", "&nbsp;", filed, code, grantors, grantees, remark, "LOT 1 TEST")
    return (
        '<tr title="Click to view record detail." valign="top">'
        + "".join(f'<td align="center" onClick="{go}" style="x">{c}</td>' for c in cells)
        + '<td onClick="javascript:popup(&#39;DisplayDoc.aspx&#39;)">img</td></tr>'
    )


def _results(rows: list[str], page: int, of: int) -> str:
    if not rows:
        return SEARCH + "<span>No records found</span>"
    options = "".join(
        f'<option {'selected="selected" ' if i == page else ""}value="{i}">{i}</option>'
        for i in range(1, of + 1)
    )
    grid = (
        f'<table id="gvItems"><tr><td><select name="{ct.PAGER}" id="p">{options}</select>'
        f'<span id="gvItems_ctl01_lblPages"> of {of}</span></td></tr>{"".join(rows)}</table>'
    )
    hidden = f'<input type="hidden" name="__VIEWSTATE" value="page{page}" />'
    return f'<form>{hidden}<div id="pnResults">{grid}</div></form>'


def _detail(n: str, grantors: list[str], grantees: list[str]) -> str:
    def side(label: str, names: list[str]) -> str:
        rows = "".join(f'<tr><td width="10%"></td><td>{x}</td></tr>' for x in names)
        head = f'<tr><td></td><td><span class="detailheader">{label}</span></td></tr>'
        return f"<table>{head}{rows}</table>"

    return (
        f'<span id="lblRecord" class="detailtitle">{n} - MORTGAGE</span><div id="section-1">'
        "<table><tr><td>Submitter:</td><td>TESTOWNER SUBMITTER</td></tr></table>"
        "<table><tr><td>Name Information</td></tr></table>"
        + side("Grantor:", grantors)
        + side("Grantees:", grantees)
        + '</div><div id="section-2"></div>'
    )


class Site:
    """A ClerkTrack server whose session can end."""

    def __init__(self, pages: list[list[str]], details: dict[str, str]) -> None:
        self.pages, self.details = pages, details
        self.calls: list[tuple[str, str, dict[str, str]]] = []
        self.signed_in = False

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        parts = urlsplit(url)
        name = parts.path.rsplit("/", 1)[-1]
        if name == "robots.txt":
            return 404, b"", "text/plain"
        self.calls.append((method, name, form))
        if name == "login.aspx":
            self.signed_in = method == "POST" or self.signed_in
            body = "home" if method == "POST" else LOGIN
        elif not self.signed_in:
            body = LOGIN
        elif name == "recsearch.aspx":
            body = SEARCH if method == "GET" else _results(self.pages[0], 1, len(self.pages))
        elif name == "results.aspx":
            n = int(form[ct.PAGER])
            body = _results(self.pages[n - 1], n, len(self.pages))
        else:
            body = self.details[parse_qs(parts.query)["param"][0]]
        return 200, body.encode(), "text/html"

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        return self._answer("GET", url, {})

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)


def _adapter(site: Site, **cfg: Any) -> di.DayIndexAdapter:
    cls = type("T", (ct.ClerkTrack,), {"source_id": SID,
                                       "config": dataclasses.replace(CONFIG, **cfg)})  # fmt: skip
    return cls(client=PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                                   post_transport=site.post, sleep=lambda _s: None,
                                   now=lambda: AT))  # fmt: skip


def _fetch(a: di.DayIndexAdapter) -> Fetched:
    return a.fetch(FetchRequest({"day": DAY.isoformat()}))


def _table(a: di.DayIndexAdapter, f: Fetched, table: str) -> list[dict[str, Any]]:
    return [dict(r.row) for r in a.normalize(f) if r.table == table]


@pytest.mark.parametrize(("cell", "names"), [
    ("TESTOWNER, ANN B", ["TESTOWNER, ANN B"]),
    ("TESTOWNER, ANN, TESTOWNER, BOB", ["TESTOWNER, ANN", "TESTOWNER, BOB"]),
    ("TEST BANK, TESTOWNER, ANN", ["TEST BANK", "TESTOWNER, ANN"]),
    ("TESTCO, LLC", ["TESTCO, LLC"]),
    ("TESTCO, INC., OTHER TEST BANK", ["TESTCO, INC.", "OTHER TEST BANK"]),
    ("TESTOWNER, ANN, TESTOWNER, BOB TRUSTEE", ["TESTOWNER, ANN", "TESTOWNER, BOB TRUSTEE"]),
    ("TESTOWNER, ANN AKA ANNA", ["TESTOWNER, ANN AKA ANNA"]),
    ("TEST SUPPLY & SONS", ["TEST SUPPLY & SONS"]),
    ("INSTRUMENT #202504600, TESTOWNER, ANN", ["INSTRUMENT #202504600", "TESTOWNER, ANN"]),
    ("N/A", []),
    ("", []),
    ("BK 871 PG 904-911, TESTOWNER, ANN", ["BK 871 PG 904-911", "TESTOWNER, ANN"]),
])  # fmt: skip
def test_a_cell_that_reads_one_way_is_split(cell: str, names: list[str]) -> None:
    assert ct.split_names(cell) == names


@pytest.mark.parametrize("cell", [
    "TESTOWNER ANN, TESTOWNER BOB",       # two names, or a surname of two words
    "TESTOWNER, ANN, BOB",
    "TESTOWNER, ANN, TEST BANK",          # one name with two commas has the same shape
    "TESTOWNER, ANN, TESTCO, LLC",        # whose LLC
    "TESTOWNER, ANN, TESTOWNER, BOB OF TEST",
    "STATE OF, TESTOWNER, ANN",
])  # fmt: skip
def test_a_cell_that_reads_two_ways_is_not(cell: str) -> None:
    assert ct.split_names(cell) is None


def test_cited_documents_are_not_parties() -> None:
    names = ["TESTOWNER, ANN", "INSTURMENT #202504600", "BOOK 1201 PAGE 77", "N/A"]
    assert ct._parties(names) == (["TESTOWNER, ANN"], ["202504600"])


def test_a_day_is_read_through_every_page_and_ambiguous_names_from_the_document() -> None:
    site = Site(
        [
            [_row("202600001", "MORTGAGE", "TESTOWNER, ANN, TESTOWNER, BOB", "TEST BANK"),
             _row("202600002", "REL MTG", "TESTCO, INC., OTHER TESTCO", "TESTOWNER, ANN"),
             _row("202600003", "MARRIAGE", "TESTOWNER X, TESTOWNER Y", "N/A")],
            [_row("202600004", "ST TX LIEN", "TESTOWNER, ANN", "NM TAXATION &amp; REVENUE DEPT",
                  "$1,234.56")],
        ],
        {"k202600002": _detail("202600002", ["OTHER TESTCO", "TESTCO, INC."],
                               ["TESTOWNER, ANN", "INSTRUMENT #202500009"])},
    )  # fmt: skip
    a = _adapter(site)
    f = _fetch(a)
    # Only the ambiguous document is opened; the excluded one never is.
    assert [c[:2] for c in site.calls] == [
        ("GET", "login.aspx"), ("POST", "login.aspx"), ("GET", "recsearch.aspx"),
        ("POST", "recsearch.aspx"), ("POST", "results.aspx"), ("GET", "viewdetails.aspx"),
    ]  # fmt: skip
    signin, search, page2 = site.calls[1][2], site.calls[3][2], site.calls[4][2]
    assert (signin["txtUser"], signin["txtPwd"], signin["btnPublic"]) == ("", "", "Public Login")
    assert (search["txtDateF"], search["txtDateT"]) == ("12/01/2026", "12/01/2026")
    assert "lstTypes" not in search and "subdivision" not in search
    assert (page2["__EVENTTARGET"], page2["__VIEWSTATE"]) == (ct.PAGER, "page1")
    assert b"SUBMITTER" not in f.content and b"TESTOWNER X" not in f.content

    docs = {r["instrument_number"]: r for r in _table(a, f, "instrument")}
    assert sorted(docs) == ["202600001", "202600002", "202600004"]
    assert docs["202600001"]["legal_desc_raw"] == "LOT 1 TEST"
    assert str(docs["202600004"]["principal_amount"]) == "1234.56"
    refs = _table(a, f, "instrument_ref")
    assert [(r["to_uid"], r["ref_type"]) for r in refs] == [(f"{SID}:202500009", "releases")]
    names = {r["party_id"]: r["raw_name"] for r in _table(a, f, "party")}
    roles = {(r["instrument_uid"][-1], r["role"], names[r["party_id"]])
             for r in _table(a, f, "instrument_party")}  # fmt: skip
    assert roles == {
        ("1", "borrower", "TESTOWNER, ANN"), ("1", "borrower", "TESTOWNER, BOB"),
        ("1", "lender", "TEST BANK"),
        ("2", "lender", "TESTCO, INC."), ("2", "lender", "OTHER TESTCO"),
        ("2", "borrower", "TESTOWNER, ANN"),
        ("4", "debtor", "TESTOWNER, ANN"), ("4", "creditor", "NM TAXATION & REVENUE DEPT"),
    }  # fmt: skip


def test_the_session_is_kept_and_opened_again_when_it_ends() -> None:
    site = Site([[_row("202600001", "MORTGAGE", "TESTOWNER, ANN", "TEST BANK")]], {})
    a = _adapter(site)
    _fetch(a)
    _fetch(a)
    assert [c[1] for c in site.calls].count("login.aspx") == 2  # one GET and one POST
    site.signed_in = False
    assert json.loads(_fetch(a).content)["total"] == 1
    assert [c[1] for c in site.calls].count("login.aspx") == 4


def test_the_newest_day_is_loaded_first() -> None:
    days = [p["day"] for p in _adapter(Site([[]], {})).partitions()]
    assert (days[0], days[-1]) == ("2026-12-15", "2026-12-01")


def test_an_empty_day_is_empty() -> None:
    a = _adapter(Site([[]], {}))
    assert json.loads(_fetch(a).content)["docs"] == []


def test_an_answer_that_is_neither_results_nor_empty_is_refused() -> None:
    site = Site([[]], {})
    site.signed_in = True
    a = _adapter(site)
    a.client.post_transport = lambda *_: (200, SEARCH.encode(), "text/html")
    with pytest.raises(di.SearchRefused, match="no results page"):
        _fetch(a)


def test_rows_of_another_day_are_refused() -> None:
    row = _row("202600001", "MORTGAGE", "TESTOWNER, ANN", "TEST BANK", filed="12/2/2026")
    with pytest.raises(di.SearchRefused, match="other days"):
        _fetch(_adapter(Site([[row]], {})))


def test_a_document_page_for_another_document_is_refused() -> None:
    row = _row("202600001", "MORTGAGE", "TESTOWNER, ANN, BOB", "TEST BANK")
    site = Site([[row]], {"k202600001": _detail("202600009", ["TESTOWNER, ANN"], ["TEST BANK"])})
    with pytest.raises(di.SearchRefused, match="did not open"):
        _fetch(_adapter(site))


@pytest.mark.parametrize("sid", COUNTIES)
def test_county_fixture(sid: str) -> None:
    (path,) = sorted((FIX / sid).glob("*.json"))
    cls = by_source_id(sid)
    a = cls(client=PoliteClient(min_interval_s=0, retries=0))  # type: ignore[call-arg]
    f = Fetched(source_id=sid, request="fixture", retrieved_at=AT, http_status=200,
                content=path.read_bytes(), content_type="application/json")  # fmt: skip
    rows = list(a.normalize(f))
    docs = [r.row for r in rows if r.table == "instrument"]
    assert docs and all(r["recorded_on"] and r["instrument_number"] for r in docs)
    assert not [r for r in rows if r.table == "data_issue"]
    assert any(r["doc_type"] != "OTHER" for r in docs)
