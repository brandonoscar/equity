"""theCountyRecorder.com (AZ): disclaimer, county check, day search, pages, sides, the
Medicaid drop, roles and the committed configs. Offline, synthetic pages, pseudonymous."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from equity.adapters import thecountyrecorder as tcr
from equity.adapters.base import FetchRequest
from equity.adapters.day_index import MIN_INTERVAL_S, SearchRefused
from equity.adapters.http import PoliteClient
from equity.adapters.registry import REGISTRY
from equity.config import CONFIG_DIR, source_params

AT = datetime(2026, 12, 24, 12, tzinfo=UTC)
DAY = date(2026, 12, 1)
BASE = "https://tcr.test/"
CK = 18

Handler = Callable[[str, str, dict[str, str]], str]


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "platform": tcr.PLATFORM, "source_id": "az.testcounty.recorder_index", "name": "x",
        "state": "AZ", "county_name": "Test", "county_fips": "04003", "county_key": CK,
        "base_url": BASE, "first_day": "2026-12-01", "index_lag_days": 7,
        "terms": {"url": BASE, "summary": "test", "checked_on": "x"},
        "skip_names": ["PUBLIC"],
        "codes": {
            "JUDGMENT": {"name": "JUDGMENT", "doc_type": "JUDGMENT_LIEN", "grantors": "debtor",
                         "grantees": "creditor"},
            "DEED OF TRUST": {"name": "DEED OF TRUST", "doc_type": "DEED_OF_TRUST",
                              "grantors": "borrower", "grantees": "lender"},
            "RELEASE": {"name": "RELEASE", "doc_type": "RELEASE", "grantors": "creditor",
                        "grantees": "debtor"},
        },
        "exclude_patterns": ["MARRIAGE"],
    }  # fmt: skip
    d.update(over)
    return d


class Site:
    """Answers GET and POST by path; robots.txt is 404."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        self.calls.append((method, url, form))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return 200, self.handler(method, url, form).encode(), "text/html"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._answer("GET", url, {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()})

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)


def _adapter(handler: Handler, **over: Any) -> tuple[tcr.TheCountyRecorder, Site]:
    site = Site(handler)
    cls = tcr.adapter_class(_raw(**over))
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    a = cls(client=client)
    assert isinstance(a, tcr.TheCountyRecorder)
    return a, site


DISCLAIMER = (
    '<form method="post" action="./Disclaimer.aspx?RU=%2fIntroduction.aspx" id="siteMaster">'
    '<input type="hidden" name="__VIEWSTATE" value="v0" />'
    f'<input type="submit" name="{tcr.ACCEPT}" value="Yes, I Accept" /></form>'
)


def _form(county: str = f"{CK}|TEST") -> str:
    return (
        '<form method="post" action="./Search.aspx" id="siteMaster">'
        '<input type="hidden" name="__VIEWSTATE" value="v1" />'
        f'<select name="{tcr.COUNTY}"><option value="-1|"></option>'
        f'<option selected="selected" value="{county}">TEST</option></select>'
        f'<input name="{tcr.DATE_START}" type="text" value="" />'
        f'<input name="{tcr.DATE_END}" type="text" value="" />'
        f'<input type="submit" name="{tcr.SEARCH}" value="Search" /></form>'
    )


def _row(item: int, code: str, names: list[tuple[str, str]], day: str = "12-01-2026") -> str:
    ns = "".join(n + "<br>" for n, _ in names)
    sides = "".join(s + "<br>" for _, s in names)
    return (
        '<tr class="results-data-row listitem-background-color1" valign="top">'
        f'<td class="results-data-cell">{item}</td>'
        f'<td class="results-data-cell"><a href="Document.aspx?DK={500000 + item}">'
        f"2026-{6000 + item:05d}</a></td>"
        f'<td class="results-data-cell">{day} 07:03:25 AM</td>'
        f'<td class="results-data-cell">{code}</td>'
        f'<td class="results-data-cell">{ns}</td><td class="results-data-cell">{sides}</td></tr>'
    )


def _results(rows: list[str], count: int, pages: int = 1, day: str = "12-01-2026",
             current: int = 1) -> str:  # fmt: skip
    sel = {current: 'selected="selected" '}
    opts = "".join(f'<option {sel.get(p, "")}value="{p}|{p}">{p}</option>'
                   for p in range(1, pages + 1))  # fmt: skip
    head = ('<span class="results-criteria-twocolumn__title">Recording Date</span>'
            f'<span class="results-criteria-twocolumn__value">{day} To {day}</span>')  # fmt: skip
    body = (f"Document Count: {count}" + f'<select name="{tcr.PAGE}">{opts}</select>'
            '<table id="T2" class="Results"><tr class="results-header-row"><td>Item#</td></tr>'
            + "".join(rows) + "</table>") if count else tcr.NO_DOCUMENTS  # fmt: skip
    form = '<form method="post" action="./Results.aspx">'
    return form + '<input type="hidden" name="__VIEWSTATE" value="v2" />' + head + body + "</form>"


def _site(results: Callable[[dict[str, str]], str], county: str = f"{CK}|TEST") -> Handler:
    state = {"accepted": False}

    def handler(method: str, url: str, form: dict[str, str]) -> str:
        path = urlsplit(url).path
        if path == "/Introduction.aspx":
            return "intro" if state["accepted"] else DISCLAIMER
        if path == "/Disclaimer.aspx":
            assert form[tcr.ACCEPT] == "Yes, I Accept" and form["__VIEWSTATE"] == "v0"
            state["accepted"] = True
            return "intro"
        if path == "/Search.aspx" and method == "GET":
            return _form(county)
        return results(form)

    return handler


def _two_pages(form: dict[str, str]) -> str:
    if tcr.PAGE not in form:
        assert form[tcr.DATE_START] == form[tcr.DATE_END] == "12/01/2026"
        rows = [_row(i, "RELEASE", [("TESTOWNER BANK", "Grantor"), (f"TESTOWNER {i}", "Grantee")])
                for i in range(1, 101)]  # fmt: skip
        return _results(rows, 103, pages=2)
    assert form[tcr.PAGE] == "2|2" and form[tcr.PAGE_GO] == "Go"
    rows = [
        _row(101, "JUDGMENT", [("TESTOWNER A", "Grantor"), ("TESTOWNER CREDIT", "Grantee")]),
        _row(102, "LIEN", [("TESTOWNER B", "Grantor"), ("ARIZONA AHCCCS", "Grantee")]),
        _row(103, "DEED OF TRUST", [("TESTOWNER C", "Grantor"), ("TESTOWNER LENDER", "Grantee"),
                                    ("TESTOWNER LENDER", "Grantee")]),
    ]  # fmt: skip
    return _results(rows + rows, 103, pages=2, current=2)  # the site repeats a later page's rows


def test_search_accepts_the_disclaimer_reads_every_page_and_drops_medical_liens() -> None:
    a, site = _adapter(_site(_two_pages))
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (102, 102, 2, None)
    assert [c[1].removeprefix(BASE) for c in site.calls if "robots" not in c[1]] == [
        f"Introduction.aspx?CK={CK}", "Disclaimer.aspx?RU=%2fIntroduction.aspx", "Search.aspx",
        "Search.aspx", "Results.aspx"]  # fmt: skip
    last = found.docs[-1]
    assert last["number"] == "2026-06103" and last["dk"] == "500103"
    assert last["filed"] == "12/01/2026" and last["grantees"] == ["TESTOWNER LENDER"]
    assert all(not tcr.medical(d) for d in found.docs)
    first = a.search(DAY, all_pages=False)
    assert (first.read, first.pages) == (100, 1)


def test_an_empty_day_and_answers_that_are_refused() -> None:
    a, _ = _adapter(_site(lambda f: _results([], 0)))
    found = a.search(DAY)
    assert (found.total, found.read, found.docs) == (0, 0, [])
    refusals: list[tuple[Handler, str]] = [
        (_site(lambda f: "<html>session ended</html>"), "no document count"),
        (_site(lambda f: _results([], 0, day="11-30-2026")), "searched"),
        (_site(lambda f: _results([], 0), county="1|OTHER"), "not CK=18"),
        (_site(lambda f: _results([_row(1, "DEED", [("TESTOWNER A", "")])], 1)), "name types"),
        (
            _site(
                lambda f: _results(
                    [_row(1, "DEED", [("TESTOWNER A", "Grantor")], day="11-30-2026")], 1
                )
            ),
            "other days",
        ),
        (_site(lambda f: _results([_row(2, "DEED", [("TESTOWNER A", "Grantor")])], 1)), "gap"),
    ]
    for handler, message in refusals:
        a, _ = _adapter(handler)
        with pytest.raises(SearchRefused, match=message):
            a.search(DAY)


def test_a_page_that_does_not_hold_its_items_is_refused() -> None:
    def results(form: dict[str, str]) -> str:
        if tcr.PAGE in form:
            return _results([_row(1, "DEED", [("TESTOWNER A", "Grantor")])], 101, 2, current=2)
        return _results([_row(i, "DEED", [("TESTOWNER A", "Grantor")]) for i in range(1, 101)],
                        101, 2)  # fmt: skip

    a, _ = _adapter(_site(results))
    with pytest.raises(SearchRefused, match="page 2"):
        a.search(DAY)


def test_a_disclaimer_with_no_form_is_refused() -> None:
    a, _ = _adapter(lambda m, u, f: f'<input name="{tcr.ACCEPT}" />')
    with pytest.raises(SearchRefused, match="no form"):
        a.search(DAY)


def test_fetch_and_normalize_give_roles_by_side() -> None:
    a, _ = _adapter(_site(_two_pages))
    fetched = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(fetched.content)
    assert body["total"] == body["read"] == 102 and not body["partial"]
    rows = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    inst = {r["instrument_number"]: r for t, r in rows if t == "instrument"}
    assert inst["2026-06101"]["doc_type"] == "JUDGMENT_LIEN"
    assert inst["2026-06101"]["instrument_uid"] == "az.testcounty.recorder_index:2026-06101"
    assert inst["2026-06101"]["recorded_on"] == DAY and inst["2026-06103"]["consideration"] is None
    roles = {(r["instrument_uid"].rsplit(":", 1)[1], r["role"]) for t, r in rows
             if t == "instrument_party"}  # fmt: skip
    assert {("2026-06101", "debtor"), ("2026-06101", "creditor"), ("2026-06103", "borrower"),
            ("2026-06103", "lender"), ("2026-06001", "creditor")} <= roles  # fmt: skip
    assert "2026-06102" not in inst  # the AHCCCS lien is never stored


def test_parsers_on_odd_pages() -> None:
    assert tcr.page_count("no pager") == 1 and tcr.searched_days("none") is None
    assert tcr.doc_count("nothing") is None and tcr.selected_county("none") is None
    assert tcr.selected_county(f'<select name="{tcr.COUNTY}"><option value="1|X">') is None
    row = _row(1, "DEED", [("TESTOWNER A", "Other party")]).replace("07:03:25 AM", "")
    doc = tcr.parse_rows(f'<table class="Results">{row}</table>')[1]
    assert doc["filed"] == "" and doc["other_names"] == ["TESTOWNER A"]
    junk = (
        '<table class="Results"><tr class="results-data-row"><td>x</td></tr>'
        + _row(1, "DEED", []).replace(">1</td>", ">n/a</td>")
        + "</table>"
    )
    assert tcr.parse_rows(junk) == {}


def test_scrub_fixture_replaces_every_name() -> None:
    a, _ = _adapter(_site(_two_pages))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    body["docs"][0]["other_names"] = ["SOMEONE REAL"]
    out = json.loads(type(a).scrub_fixture(json.dumps(body).encode()))
    names = [n for d in out["docs"] for k in ("grantors", "grantees", "other_names") for n in d[k]]
    assert names and all(n.startswith("TESTOWNER ") for n in names)


def test_health_searches_the_fixed_day() -> None:
    a, _ = _adapter(_site(_two_pages))
    report = a.health()
    assert report.ok and report.rows == 103  # first page only: nothing dropped there


COUNTIES = {"az.cochise.recorder_index": 18, "az.graham.recorder_index": 1,
            "az.greenlee.recorder_index": 2}  # fmt: skip


def test_committed_configs_are_registered_and_wired() -> None:
    kinds = json.dumps(yaml.safe_load((CONFIG_DIR / "debt_kinds.yaml").read_text()))
    refresh = json.dumps(yaml.safe_load((CONFIG_DIR / "refresh.yaml").read_text()))
    registered = {c.source_id for c in REGISTRY}
    classes = {c.source_id: c for c in tcr.thecountyrecorder_adapters()}
    assert set(classes) == set(COUNTIES)
    for sid, key in COUNTIES.items():
        cls = classes[sid]
        assert issubclass(cls, tcr.TheCountyRecorder) and cls.county_key == key
        cfg = cls.config
        assert sid in registered and cfg.first_day == date(2016, 12, 11)  # owner decision
        assert float(source_params(sid)["min_interval_s"]) >= MIN_INTERVAL_S
        assert f'"{sid}"' in kinds and f'"{sid}"' in refresh
        assert cfg.codes["JUDGMENT"].doc_type == "JUDGMENT_LIEN"
        assert (cfg.codes["JUDGMENT"].first, cfg.codes["JUDGMENT"].second) == ("debtor", "creditor")
        assert (cfg.codes["RELEASE"].first, cfg.codes["RELEASE"].second) == ("creditor", "debtor")
        for word in ("MARRIAGE", "BIRTH CERTIFICATE", "HOSPITAL LIEN", "CHILD SUPPORT LIEN",
                     "MILITARY DISCHARGE", "GUARDIANSHIP", "RESTITUTION LIEN"):  # fmt: skip
            assert word not in cfg.codes and cfg.is_excluded(word), (sid, word)
