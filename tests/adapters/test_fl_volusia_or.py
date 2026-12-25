"""Volusia County (FL) Official Records: the disclaimer, a type's pages, documents from party rows
and the documents left out. Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.day_index import SearchRefused
from equity.adapters.fl import volusia_or as vo
from equity.adapters.http import PoliteClient

AT = datetime(2017, 3, 9, 12, tzinfo=UTC)
P = "ctl00$ContentPlaceHolder1$"
GRID = P + "Grid$ctl01$"
(VOLUSIA,) = vo.volusia_or_adapters()
HOME = (
    '<form><input type="hidden" name="__VIEWSTATE" value="home" />'
    f'<input type="submit" name="{P}accept" value="Accept" />'
    f'<input type="submit" name="{P}decline" value="Decline" /></form>'
)
FORM = (
    '<input type="hidden" name="__VIEWSTATE" value="form" />'
    f'<input name="{P}fromDateTxt" type="text" /><input name="{P}toDateTxt" type="text" />'
    f'<select name="{P}doctype"><option value=""></option></select>'
)
NONE = FORM + "<p>No Data Was Returned</p>"


def _row(n: int, name: str, side: str, kind: str = "JUDGMENT/ORDER", **kw: str) -> str:
    cells = (
        "View", f"{n:010d}", kw.get("filed", "03/06/2017"), f"7000 / {n}",
        f'<a id="HyperLink1" class="x" data-content="{kind}">JDO1</a>', name,
        kw.get("legal", ""), kw.get("status", "VERIFIED"), side,
    )  # fmt: skip
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _grid(
    rows: list[str], first: int, last: int, more: bool, single: bool = False, size: int = 25
) -> str:
    badge = "<span class='badge'>{}</span>"
    shown = f"Viewing {badge.format(first)} To {badge.format(last)}"
    if single:
        shown = f"Records found {badge.format(last)}"
    link = (
        f'<a href="javascript:__doPostBack(&#39;{GRID}LinkButton3&#39;,&#39;&#39;)">Next</a>'
        if more
        else ""
    )
    options = "".join(
        f"<option {'selected=' + chr(34) + 'selected' + chr(34) + ' ' if n == size else ''}"
        f'value="{n}">{n}</option>'
        for n in (25, 500)
    )
    select = f'<select name="{GRID}MaxRows">{options}</select>'
    head = f'<tr><td><span id="lblResults"><b>{shown}</b></span>{select}{link}</td></tr>'
    return FORM + f'<table id="Grid">{head}{"".join(rows)}</table>'


Handler = Callable[[str, dict[str, str]], str]


class Site:
    """The disclaimer, then `handler(postback target, form)` for every search."""

    def __init__(self, handler: Handler, form: str = FORM) -> None:
        self.handler, self.form = handler, form
        self.calls: list[tuple[str, str]] = []

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        path = urlsplit(url).path
        if path == "/robots.txt":
            return 404, b"", "text/plain"
        self.calls.append(("GET", path))
        return 200, (self.form if path.endswith("inquiry.aspx") else HOME).encode(), "text/html"

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        path = urlsplit(url).path
        if not path.endswith("inquiry.aspx"):
            assert form[P + "accept"] == "Accept" and P + "decline" not in form
            self.calls.append(("ACCEPT", path))
            return 200, b"", "text/html"
        target = form["__EVENTTARGET"].rsplit("$", 1)[-1]
        self.calls.append((target, form[P + "doctype"]))
        return 200, self.handler(target, form).encode(), "text/html"


def _adapter(handler: Handler, form: str = FORM) -> tuple[vo.VolusiaOr, Site]:
    site = Site(handler, form)
    client = PoliteClient(
        min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
        sleep=lambda _s: None, now=lambda: AT,
    )  # fmt: skip
    a = VOLUSIA(client=client)
    assert isinstance(a, vo.VolusiaOr)
    return a, site


def _body(a: vo.VolusiaOr, **params: str) -> dict[str, Any]:
    out = json.loads(a.fetch(FetchRequest(params)).content)
    assert isinstance(out, dict)
    return out


def _only(kind: str, page: str) -> Handler:
    return lambda _t, f: page if f[P + "doctype"] == kind.ljust(20) else NONE


def test_pages_are_followed_and_rows_become_documents() -> None:
    first = [_row(1, "TESTOWNER A LLC", "D"), _row(1, "TESTOWNER B", "R")]
    second = [_row(1, "TESTOWNER C", "R"), _row(2, "TESTOWNER D BANK", "D")]

    def handler(target: str, form: Mapping[str, str]) -> str:
        if form[P + "doctype"].strip() != "JUDGMENT/ORDER":
            return NONE
        assert form[P + "fromDateTxt"] == "03/01/2017" and form[P + "toDateTxt"] == "03/31/2017"
        assert form[P + "nameType"] == "BOTH" and len(form[P + "doctype"]) == 20
        if target == "search":
            return _grid(first[:1], 1, 1, more=True)
        assert form[GRID + "MaxRows"] == "500"
        if target == "MaxRows":
            return _grid(first, 1, 2, more=True, size=500)
        assert target == "LinkButton3"
        return _grid(second, 3, 4, more=False)

    a, site = _adapter(handler)
    body = _body(a, group="judgments", month="2017-03")
    assert [c[0] for c in site.calls] == [
        "GET", "ACCEPT", "GET", "search", "MaxRows", "LinkButton3",
        "GET", "ACCEPT", "GET", "search",
    ]  # fmt: skip
    assert (body["total"], body["read"], body["cap"], body["left_out"]) == (4, 4, None, {})
    one, two = body["docs"]
    assert one["grantors"] == ["TESTOWNER A LLC"]
    assert one["grantees"] == ["TESTOWNER B", "TESTOWNER C"]
    assert (one["book"], one["page"], one["filed"]) == ("7000", "1", "03/06/2017")
    assert two["grantees"] == []


def test_roles_and_the_count_of_unread_judgments() -> None:
    rows = [_row(1, "TESTOWNER A LLC", "D"), _row(1, "TESTOWNER B", "R"),
            _row(2, "TESTOWNER C", "D"), _row(2, "TESTOWNER E", "R")]  # fmt: skip
    a, _ = _adapter(_only("JUDGMENT/ORDER", _grid(rows, 1, 4, more=False, single=True)))
    got = list(a.normalize(a.fetch(FetchRequest({"group": "judgments", "day": "2017-03-06"}))))
    (inst,) = [r.row for r in got if r.table == "instrument"]
    assert (inst["doc_type"], inst["doc_type_raw"]) == ("JUDGMENT_LIEN", "JUDGMENT/ORDER")
    assert inst.get("amount") is None
    assert sorted(r.row["role"] for r in got if r.table == "instrument_party") == [
        "creditor", "debtor",
    ]  # fmt: skip
    (issue,) = [r.row for r in got if r.table == "data_issue"]
    assert issue["issue_code"] == "judgment_kind_unread"
    assert "TESTOWNER C" not in json.dumps([dict(r.row) for r in got], default=str)


def test_only_a_date_outside_the_searched_month_is_reported() -> None:
    rows = [_row(n, "TESTOWNER A LLC", "D", "DEED", filed=f"02/{d}/2017")
            for n, d in ((1, "06"), (2, "28"), (3, "15"))]  # fmt: skip
    a, _ = _adapter(_only("DEED", _grid(rows, 1, 3, more=False, single=True)))
    fetched = a.fetch(FetchRequest({"group": "land", "month": "2017-02"}))

    def notes(content: bytes) -> list[Mapping[str, Any]]:
        got = list(a.normalize(dataclasses.replace(fetched, content=content)))
        assert sum(r.table == "instrument" for r in got) == 3
        return [r.row for r in got if r.table == "data_issue"]

    assert notes(fetched.content) == []
    body = json.loads(fetched.content)
    body["docs"][2]["filed"] = "01/30/2017"
    (issue,) = notes(json.dumps(body).encode())
    assert issue["issue_code"] == "recorded_date_mismatch"


@pytest.mark.parametrize(
    ("kind", "direct", "status", "why"),
    [
        ("JUDGMENT/ORDER", "STATE OF FLORIDA", "VERIFIED", "government_creditor"),
        ("JUDGMENT/ORDER", "STATE OF FLORIDA DEPARTMENT OF REVENUE", "VERIFIED",
         "government_creditor"),
        ("JUDGMENT/ORDER", "VOLUSIA COUNTY CLERK OF COURT", "VERIFIED", "government_creditor"),
        ("SATISFACTION", "CITY OF TESTVILLE", "VERIFIED", "government_creditor"),
        ("RELEASE", "STATE OF FLORIDA DEPARTMENT OF REVENUE", "VERIFIED", None),
        ("LIEN", "STATE OF FLORIDA DEPARTMENT OF REVENUE", "VERIFIED", None),
        ("LIEN", "CITY OF TESTVILLE", "VERIFIED", None),
        ("LIEN", "TESTOWNER A LLC", "VOIDED", "voided"),
        ("FINAL JUDGMENT INJ/MINOR", "TESTOWNER A", "VERIFIED", "other_type"),
        ("JUDGMENT/ORDER", "TESTOWNER A", "VERIFIED", "judgment_kind_unread"),
        ("JUDGMENT/ORDER", "RESERVE AT ORANGE CITY LLC", "VERIFIED", None),
        ("DEED", "TESTOWNER A", "VERIFIED", None),
    ],
)  # fmt: skip
def test_left_out(kind: str, direct: str, status: str, why: str | None) -> None:
    a, _ = _adapter(lambda _t, _f: NONE)
    assert a.left_out({"code": kind, "status": status, "grantors": [direct]}) == why


def test_a_voided_instrument_without_a_party_is_left_out() -> None:
    rows = [_row(1, "", "", status="VOIDED"), _row(2, "TESTOWNER A LLC", "D")]
    page = _grid(rows, 1, 2, more=False, single=True)
    a, _ = _adapter(_only("JUDGMENT/ORDER", page))
    body = _body(a, group="judgments", day="2017-03-06")
    assert ([d["number"] for d in body["docs"]], body["left_out"]) == (
        ["0000000002"],
        {"voided": 1},
    )


def test_an_unexpected_page_stops_the_part() -> None:
    row = _row(1, "TESTOWNER A LLC", "D")
    bad = {
        "not a results page": FORM,
        r"shows rows \(1, 9\)": _grid([row], 1, 9, more=False, single=True),
        "another search's page size": _grid([row], 1, 1, more=False, single=True, size=500),
        "a row of another day": _grid([_row(1, "TESTOWNER A LLC", "D", filed="03/07/2017")],
                                      1, 1, more=False, single=True),
        "direction is ''": _grid([_row(1, "TESTOWNER A LLC", "")], 1, 1, more=False, single=True),
        "direction is 'X'": _grid([_row(1, "TESTOWNER A LLC", "X")], 1, 1, more=False,
                                  single=True),
    }  # fmt: skip
    for message, page in bad.items():
        a, _ = _adapter(lambda _t, _f, page=page: page)  # type: ignore[misc]
        with pytest.raises(SearchRefused, match=message):
            _body(a, group="judgments", day="2017-03-06")
    a, _ = _adapter(lambda _t, _f: NONE, form=HOME)
    with pytest.raises(SearchRefused, match="no search form after the disclaimer"):
        _body(a, group="judgments", day="2017-03-06")


def test_judgment_months_come_before_the_other_groups() -> None:
    a, _ = _adapter(lambda _t, _f: NONE)
    got = [(p["group"], p["month"]) for p in a.partitions()]
    months = ["2016-12", "2017-01", "2017-02"]
    assert got == [(g, m) for g in ("judgments", "liens", "land") for m in months]
    body = _body(a, group="judgments", month="2016-12")
    assert (body["day"], body["last"]) == ("2016-12-11", "2016-12-31")
    assert body["docs"] == []


def test_config_rules() -> None:
    d = {"source_id": "x", "groups": {"a": ["ONE"], "b": ["ONE"]}, "codes": {"ONE": {}},
         "drop_direct": {}, "org_direct_only": []}  # fmt: skip
    with pytest.raises(ValueError, match="in two groups"):
        vo.load_rules(d)
    with pytest.raises(ValueError, match="unmapped types"):
        vo.load_rules({**d, "groups": {"a": ["ONE"]}, "org_direct_only": ["TWO"]})
    rules = VOLUSIA.rules  # type: ignore[attr-defined]
    assert list(rules.groups) == ["judgments", "liens", "land"]
    assert all(isinstance(p, re.Pattern) for p in rules.drop_direct.values())
    assert VOLUSIA.config.first_day == date(2016, 12, 11)
