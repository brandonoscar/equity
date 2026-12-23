"""eDocTec's WebForms index (Fayette TX), cogov.net (Canadian OK) and the Whatcom WA form of
Helion's Digital Research Room, plus the amounts the shared day-index base loads. Offline,
pseudonymous."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import cogov_index as cg
from equity.adapters import day_index as di
from equity.adapters import edoctec_webforms as ewf
from equity.adapters import helion_drr as hel
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
DAY = date(2025, 6, 3)
SID = "ok.testcounty.recorder_index"
CONFIG = di.DayIndexConfig(
    platform="test",
    source_id=SID,
    name="Test County",
    state="OK",
    county_name="Test",
    county_fips="40017",
    base_url="https://x.test/app/",
    first_day=date(2026, 12, 1),
    index_lag_days=7,
    skip_names=frozenset({"PUBLIC"}),
    codes={
        "M": CodeSpec("MORTGAGE", "borrower", "lender", None, "Mortgage"),
        "WD": CodeSpec("DEED", "grantor", "grantee", None, "Warranty Deed"),
        "SJ": CodeSpec("ABSTRACT_OF_JUDGMENT", "creditor", "debtor", None, "Statement"),
        "MM": CodeSpec("MODIFICATION", "borrower", "lender", None, "Modification"),
        "RM": CodeSpec("RELEASE", "lender", "borrower", "releases", "Release"),
        "RECONVEYANCE": CodeSpec("RELEASE", "lender", "borrower", "releases", "RECONVEYANCE"),
        "APPOINTMENT OF TRUSTEE": CodeSpec("OTHER", "other", "other", None, "APPT"),
    },
    creditor_sides={},
    excluded=frozenset({"DC"}),
    terms={},
)
Handler = Callable[[str, str, dict[str, str]], tuple[int, str]]


class Site:
    """Answers (method, path, form) with a handler; robots.txt is 404."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        path = urlsplit(url).path
        if path == "/robots.txt":
            return 404, b"", "text/plain"
        self.calls.append((method, path, form))
        status, body = self.handler(method, path, form)
        return status, body.encode(), "text/html"

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        return self._answer("GET", url, {})

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)


def _adapter(
    base: type[di.DayIndexAdapter], handler: Handler, **cfg: Any
) -> tuple[di.DayIndexAdapter, Site]:
    site = Site(handler)
    cls = type("T", (base,), {"source_id": SID, "config": dataclasses.replace(CONFIG, **cfg)})
    client = PoliteClient(
        min_interval_s=0,
        retries=0,
        transport=site.get,
        post_transport=site.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    return cls(client=client), site


def _rows(a: di.DayIndexAdapter, table: str) -> list[dict[str, Any]]:
    f: Fetched = a.fetch(FetchRequest({"day": DAY.isoformat()}))
    return [dict(r.row) for r in a.normalize(f) if r.table == table]


# --- eDocTec WebForms -----------------------------------------------------------------------

EWF_FORM = (
    '<input type="hidden" name="__VIEWSTATE" value="vs&amp;{n}" />'
    '<input name="txtFiledFrom" type="text" value="" /><input name="txtFiledTo" type="text" />'
    '<input type="image" name="imgBtnSearch" src="s.gif" />'
    '<select name="dropType"><option value="0">ALL</option><option value="7">DEED</option>'
    '</select><select name="dropMatch"><option value="S">S</option>'
    '<option selected="selected" value="X">X</option></select>'
)
EWF_HEAD = (
    '<table id="dgrdLandRecords"><tr><td>Detail</td><td>Grantor</td><td>Grantee</td>'
    '<td><a href="javascript:__doPostBack(&#39;dgrdLandRecords$_ctl2$_ctl2&#39;,&#39;&#39;)">'
    "<font>Inst. Number</font></a></td><td>Date</td><td>Type</td><td>Volume</td><td>Page</td>"
    "<td>Legal</td></tr>"
)


def _ewf_row(n: int, legal: str = "LOT 1 TEST", filed: str = "06/03/2025") -> str:
    cells = (
        '<a href="d.aspx">Detail</a>',
        f"TESTOWNER G{n}; TESTOWNER H{n};",
        f"TESTOWNER E{n}",
        f"25-{n:05d}",
        filed,
        "Release of Lien",
        "2178",
        str(n),
        legal,
    )
    return "<tr>" + "".join(f"<td><font>{c}</font></td>" for c in cells) + "</tr>"


def _pager(current: int, labels: list[str]) -> str:
    out = ""
    for i, label in enumerate(labels):
        link = f"javascript:__doPostBack(&#39;dgrdLandRecords$_ctl34$_ctl{i}&#39;,&#39;&#39;)"
        out += (
            f"<span>{label}</span>"
            if label == str(current)
            else f'<a href="{link}"><font color="White">{label}</font></a>'
        )
    return f'<tr><td colspan="9">{out}</td></tr></table>'


def test_edoctec_webforms_opens_the_session_and_follows_the_pager() -> None:
    labels = [str(i) for i in range(1, 11)] + ["..."]

    def handler(method: str, path: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "GET":
            return 200, "menu" if path.endswith("/app/") else EWF_FORM.format(n=0)
        target = form.get("__EVENTTARGET", "")
        if not target:
            page = 1
            assert form["__VIEWSTATE"] == "vs&0"
            assert (form["txtFiledFrom"], form["txtFiledTo"]) == ("06/03/2025", "06/03/2025")
            assert (form["dropType"], form["dropMatch"]) == ("0", "X")
            assert "imgBtnSearch.x" in form
        else:
            assert "imgBtnSearch.x" not in form
            page = int(form["__VIEWSTATE"].split("&")[1]) + 1
            assert target == f"dgrdLandRecords$_ctl34$_ctl{page - 1}"
        body = EWF_FORM.format(n=page) + EWF_HEAD + _ewf_row(page)
        if page == 11:
            return 200, body + _pager(11, ["...", "11"])
        return 200, body + _pager(page, labels)

    a, site = _adapter(ewf.EdoctecWebforms, handler)
    found = a.search(DAY)
    assert [c[1] for c in site.calls[:2]] == ["/app/", "/app/SearchPartyNames.aspx"]
    assert (found.total, found.read, found.pages, found.cap) == (11, 11, 11, None)
    d = found.docs[0]
    assert (d["number"], d["filed"], d["code"]) == ("25-00001", "06/03/2025", "RELEASE OF LIEN")
    assert (d["book"], d["page"]) == ("2178", "1")
    assert d["grantors"] == ["TESTOWNER G1", "TESTOWNER H1"] and d["grantees"] == ["TESTOWNER E1"]
    assert a.search(DAY, all_pages=False).pages == 1


def test_edoctec_webforms_reads_cited_instruments_and_an_empty_day() -> None:
    page = EWF_HEAD + _ewf_row(1, "VOL 2075 PG 630 INST #22-09013, INST # 21-100") + "</table>"
    d = ewf.parse_docs(page)[0]
    assert d["refs"] == ["22-09013", "21-100"]
    empty = EWF_FORM.format(n=0) + EWF_HEAD + _pager(1, ["1"])
    a, _ = _adapter(ewf.EdoctecWebforms, lambda m, p, f: (200, empty))
    assert a.search(DAY) == di.DaySearch(0, "documents", 0, None, 1, [])


def test_edoctec_webforms_refuses_other_answers() -> None:
    form = EWF_FORM.format(n=0)
    cases: list[tuple[Handler, str]] = [
        (lambda m, p, f: (200, "<html></html>"), "no filing-date form"),
        (lambda m, p, f: (200, form), "no results grid"),
        (
            lambda m, p, f: (200, form + EWF_HEAD + _ewf_row(1, filed="06/04/2025")),
            "has other days",
        ),
        (
            lambda m, p, f: (200, form + EWF_HEAD + _ewf_row(1) + _pager(1, ["1", "2"])),
            "does not end",
        ),
    ]
    for handler, message in cases:
        a, _ = _adapter(ewf.EdoctecWebforms, handler)
        with pytest.raises(di.SearchRefused, match=message):
            a.search(DAY)


# --- cogov.net ------------------------------------------------------------------------------

CG_FORM = """<form method="post" action="results.aspx" id="nameSearch">
<input type='hidden' name='fields' id='fields' value='' />
<input type='hidden' name='marker' class='marker' value='' />
<select name='searchType' class='txtBox'><option value='base3'>Compact</option></select>
<select name='instrtype_t' class='selBox'><option value='null'>Select</option></select>
<input type='text' name='filedate_lo_d' class='txtBox' value='' />
<input type='text' name='filedate_hi_d' class='txtBox' value='' />
<input class="formButton" type="submit" value="Submit" /></form>"""


def _sub(cls: str, rows: list[list[str]]) -> str:
    if not rows:
        return "<td></td>"
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (
        f'<td><table class="{cls}"><colgroup><col /></colgroup><tbody>{body}</tbody></table></td>'
    )


def _cg_doc(n: int, code: str, amount: str = "", refs: list[list[str]] | None = None,
            filed: str = "06-03-2025") -> str:  # fmt: skip
    head = "".join(
        f"<td>{c}</td>"
        for c in ("", f"R-2025-{n}", "RB-5000", str(n), "2", f"{filed} 08:20:08 AM", code,
                  "06-02-2025", "", amount)
    )  # fmt: skip
    subs = (
        _sub("grantor", [[f"Testowner, G{n}"], [f"Testowner, H{n}"]])
        + _sub("grantee", [[f"Testowner, E{n}"]])
        + _sub("landstr", [["35-13N-6W", "SE"]])
        + _sub("landsubd", [["6", "1", "Test Addition"], ["", "", "No Lot"]])
        + _sub("landrefer", refs or [])
        + _sub("landaddr", [["Testowner X<br />1 Test St"]])
    )
    return (
        f'<tr id="a{n}">{head}</tr><tr id="b{n}"><td colspan="10"><table class="subtables">'
        f"<tbody><tr>{subs}</tr></tbody></table></td></tr>"
    )


def _cg_site(answer: str) -> Handler:
    def handler(method: str, path: str, form: dict[str, str]) -> tuple[int, str]:
        if path.endswith("results.aspx"):
            assert form["fields"] == "~m_marker~t_searchType~t_filedate_lo_d~t_filedate_hi_d"
            assert (form["filedate_lo_d"], form["filedate_hi_d"]) == ("6/3/2025", "6/3/2025")
            assert (form["searchType"], form["instrtype_t"]) == ("base1", "null")
            return 200, f"<html>{answer}</html>"
        return 200, CG_FORM if path.endswith("SBase.aspx") else "disclaimer"

    return handler


def test_cogov_accepts_then_reads_the_day_from_one_page() -> None:
    refs = [["M-2024-99", "M-114", "758"], ["", "RB-1", "9"]]
    answer = _cg_doc(1, "M", "211,596.00") + _cg_doc(2, "RM", refs=refs)
    a, site = _adapter(cg.CogovIndex, _cg_site(answer))
    found = a.search(DAY)
    assert site.calls[1] == ("POST", "/app/disclaimer.aspx", {"Warned": "1", "submit": "Accept"})
    assert (found.total, found.read, found.pages) == (2, 2, 1)
    d = found.docs[0]
    assert (d["number"], d["filed"], d["code"]) == ("R-2025-1", "06/03/2025", "M")
    assert (d["book"], d["page"], d["executed"]) == ("RB-5000", "1", "06/02/2025")
    assert d["grantors"] == ["Testowner, G1", "Testowner, H1"]
    assert d["grantees"] == ["Testowner, E1"]
    assert d["legal"] == ["STR 35-13N-6W SE", "LOT 6 BLOCK 1 Test Addition", "No Lot"]
    assert found.docs[1]["refs"] == ["M-2024-99"]
    assert [(r["to_uid"], r["ref_type"]) for r in _rows(a, "instrument_ref")] == [
        (f"{SID}:M-2024-99", "releases")
    ]


def test_amounts_load_as_price_or_principal_by_type() -> None:
    docs = [("M", "211,596.00"), ("WD", "316,000.00"), ("SJ", "2,778.49"), ("MM", "5.00"),
            ("RM", "0.00")]  # fmt: skip
    answer = "".join(_cg_doc(i, c, amt) for i, (c, amt) in enumerate(docs, 1))
    a, _ = _adapter(cg.CogovIndex, _cg_site(answer))
    got = {
        r["doc_type"]: (r["consideration"], r["principal_amount"], r["amount_source"])
        for r in _rows(a, "instrument")
    }
    assert got == {
        "MORTGAGE": (None, Decimal("211596.00"), "index"),
        "DEED": (Decimal("316000.00"), None, "index"),
        "ABSTRACT_OF_JUDGMENT": (None, Decimal("2778.49"), "index"),
        "MODIFICATION": (None, None, None),
        "RELEASE": (None, None, None),
    }
    assert {r["executed_on"] for r in _rows(a, "instrument")} == {date(2025, 6, 2)}


def test_canadian_drops_sensitive_codes_and_books_before_storing() -> None:
    cfg = {c.source_id: c for c in cg.cogov_index_adapters()}["ok.canadian.recorder_index"]().config
    for code in ("DG", "REP", "HL", "PHL", "JDHS", "MED", "DC"):
        assert cfg.drops({"number": "R-2025-1", "code": code}), code
    # The military-discharge and physicians' books go whatever the type, even an unknown one.
    assert cfg.drops({"number": "D-2025-1", "code": "WD"})
    assert cfg.drops({"number": "Y-2025-1", "code": "NEW"})
    for number in ("R-2025-1", "M-2025-1", "2025-1", "DX-1"):
        assert not cfg.drops({"number": number, "code": "WD"}), number


def test_cogov_reads_an_empty_day_and_refuses_other_answers() -> None:
    a, _ = _adapter(cg.CogovIndex, _cg_site("<p>0</p> No records found."))
    assert a.search(DAY).docs == []
    for answer, message in (
        ("Google", "no empty notice"),
        (_cg_doc(1, "M", filed="06-04-2025"), "has other days"),
    ):
        a, _ = _adapter(cg.CogovIndex, _cg_site(answer))
        with pytest.raises(di.SearchRefused, match=message):
            a.search(DAY)
    a, _ = _adapter(cg.CogovIndex, lambda m, p, f: (200, "maintenance"))
    with pytest.raises(di.SearchRefused, match="no file-date form"):
        a.search(DAY)
    whole = _cg_site(_cg_doc(1, "M"))
    a, _ = _adapter(cg.CogovIndex, lambda m, p, f: (200, whole(m, p, f)[1].replace("</html>", "")))
    with pytest.raises(di.SearchRefused, match="cut short"):
        a.search(DAY)
    with pytest.raises(ValueError, match="3 cells"):
        cg.parse_docs('<tr id="a1"><td></td><td></td><td></td></tr>')


# --- Helion, the Whatcom form ---------------------------------------------------------------


def _wha_block(n: int, types: str) -> str:
    return (
        '<div class="table search-result"><a class="recording-link" href="#">'
        f'2025-{600000 + n:07d}</a><strong class="bold-light">Date Recorded:</strong>'
        f" 06/03/2025 04:33 PM {types}"
        f'<li><strong class="bold-light">GRANTOR:</strong> TESTOWNER G{n} </li>'
        f'<li><strong class="bold-light">GRANTEE:</strong> TESTOWNER E{n} </li>'
        '<span class="bold-light" aria-hidden="true">APN#</span> <span class="visually-hidden">'
        "Assessor Parcel #</span> <span>123</span></div>"
    )


ONE = '<strong class="bold-light">Doc Type:</strong> Deed of Trust </p>'
TWO = (
    '<strong class="bold-light">Doc Types:</strong> </p> <ul class="inline"> <li class="p">'
    'Appointment of Trustee, </li> <li class="p">Reconveyance</li> </ul>'
)
VIEW = (
    '<form action="/RecordingSearch/UpdateSearchView" method="post"><input type="hidden"'
    ' name="SearchId" value="9" /></form>'
)
MORE = (
    '<form action="/RecordingSearch/NextResults" method="post"><input type="hidden"'
    ' name="SearchId" value="9" /><input type="hidden" name="Start" value="51" />'
    '<input type="hidden" name="NumberToShow" value="50" /></form>'
)


def _whatcom(method: str, path: str, form: dict[str, str]) -> tuple[int, str]:
    if path == "/Disclaimer" and method == "GET":
        return 200, ('<form action="/Disclaimer" method="post"><input type="hidden"'
                     ' name="Agreed" value="True" /></form>')  # fmt: skip
    if path == "/Disclaimer":
        return 200, '<form action="/Disclaimer/Redirecting" method="post"></form>'
    if path == "/Disclaimer/Redirecting":
        assert form == {"returnUrl": "/"}
        return 200, "ok"
    if path == "/RecordingSearch/NextResults":
        assert (form["Start"], form["NumberToShow"]) == ("1", "500")
        return 200, "3 Results Found" + "".join(_wha_block(n, TWO) for n in range(3))
    if path == "/" and method == "POST":
        return 200, "3 Results Found" + VIEW + MORE + _wha_block(0, ONE)
    return 200, (
        '<form action="/" method="post"><input type="date"'
        ' name="Criteria.Filter.RecordingDateStart" value="" /></form>'
    )


def test_helion_whatcom_redirects_pages_and_names_both_sides() -> None:
    a, site = _adapter(hel.HelionDrr, _whatcom, base_url="https://x.test/")
    found = a.search(DAY)
    assert "/Disclaimer/Redirecting" in [c[1] for c in site.calls]
    assert "/RecordingSearch/UpdateSearchView" not in [c[1] for c in site.calls]
    assert (found.total, found.read, found.pages) == (3, 3, 2)
    d = found.docs[1]
    assert (d["number"], d["grantors"], d["grantees"]) == (
        "2025-0600001", ["TESTOWNER G1"], ["TESTOWNER E1"])  # fmt: skip
    assert d["legal"] == ["Assessor Parcel # 123"]
    assert d["code"] == "APPOINTMENT OF TRUSTEE"  # title_rule: first


def test_helion_first_typed_takes_the_title_the_config_types() -> None:
    a, _ = _adapter(hel.HelionDrr, _whatcom, base_url="https://x.test/",
                    title_rule="first_typed")  # fmt: skip
    assert {d["code"] for d in a.search(DAY).docs} == {"RECONVEYANCE"}
    assert hel.title_codes(_wha_block(1, ONE)) == ["DEED OF TRUST"]
    assert hel.title_codes("nothing") == []


def test_title_rule_is_checked() -> None:
    raw = {"platform": "x", "source_id": SID, "name": "x", "state": "OK", "county_name": "Test",
           "county_fips": "40017", "base_url": "https://x.test/", "first_day": "2026-12-01",
           "index_lag_days": 7, "terms": {}, "codes": {}}  # fmt: skip
    assert di.load_config(raw).title_rule == "first"
    with pytest.raises(ValueError, match="title_rule last"):
        di.load_config({**raw, "title_rule": "last"})
