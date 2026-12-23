"""Creative Data Solutions Public Inquiry official records index (FL clerks): ASP.NET
postbacks. Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import duckdb
import pytest
import yaml

from equity.adapters import cds_public_inquiry as cds
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError, CodeSpec, platform_configs
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json, fetch_id
from equity.config import CONFIG_DIR
from equity.quality.gates import provenance_violations
from equity.schema.clock import fixed_clock
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import sha256_hex
from equity.schema.load import load_rows

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
BASE = "https://www.testclerk.example/PublicInquiry/"
P = cds.P
CODES = {
    "MORTGAGE": CodeSpec("MORTGAGE", "borrower", "lender"),
    "FINAL JUDGMENT": CodeSpec("JUDGMENT_LIEN", "creditor", "debtor"),
    "WARRANTY DEED": CodeSpec("DEED", "grantor", "grantee"),
    "FEDERAL TAX LIEN": CodeSpec("TAX_LIEN_FEDERAL", "other", "other"),
}
CONFIG = cds.PublicInquiryConfig(
    source_id="fl.testcounty.recorder_index",
    name="Test County FL Clerk",
    county_name="Gadsden",
    county_fips="12039",
    base_url=BASE,
    first_day=date(2026, 11, 1),
    index_lag_days=7,
    span_days=7,
    min_interval_s=3.0,
    skip_names=frozenset({"PUBLIC"}),
    codes=CODES,
    creditor_sides={"FEDERAL TAX LIEN": "us_government"},
    excluded=frozenset({"CERTIFICATE OF DEATH", "ORDER (CONFIDENTIAL)"}),
    exclude_legal=(re.compile("FAMILY LAW"),),
    terms={
        "url": BASE,
        "summary": "test",
        "checked_on": "x",
        "robots_checked_on": "x",
        "cost_model": "free",
    },
)
BEACON = '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=abc"></script>'


def _hidden(state: str) -> str:
    return (f'<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="{state}" />'
            '<input type="hidden" name="__EVENTVALIDATION" id="__EVENTVALIDATION" value="ev" />'
            f'<input type="hidden" name="{P}hiddenDisclaimerClosed" id="x" />')  # fmt: skip


NAME_TAB = (
    '<form method="post" action="./Search.aspx?Type=Name" id="aspnetForm">' + _hidden("name")
    + f'<input name="{P}ctlSearchByName$txtLastName" type="text" id="ln" />'
    '<input type="submit" name="ctl00$btnSearchName" value="Name" /></form>' + BEACON
)  # fmt: skip
DOC_TAB = (
    '<form method="post" action="./Search.aspx?Type=Document" id="aspnetForm">' + _hidden("doc")
    + f'<select name="{P}ctlSearchByDocType$ddlDocType" id="dt">'
    '<option selected="selected" value=""></option>'
    '<option value="68">M&#160;&#160;&#160;&#160;&#160; - MORTGAGE</option>'
    '<option value="50">FJ&#160;&#160;&#160;&#160; - FINAL JUDGMENT</option>'
    '<option value="133">WD&#160;&#160;&#160;&#160; - WARRANTY DEED</option></select>'
    f'<input name="{P}ctlSearchByDocType$txtStartDate" type="text" id="sd" />'
    f'<input name="{P}ctlSearchByDocType$txtEndDate" type="text" id="ed" />'
    f'<input id="r1" type="radio" name="{P}rbLimit" value="rbLimit10" checked="checked" />'
    f'<input id="r2" type="radio" name="{P}rbLimit" value="rbLimitAll" />'
    f'<input type="submit" name="{P}btnSearch" value="Search" /></form>' + BEACON
)  # fmt: skip


def _row(i: int, number: str, kind: str, grantors: list[str], grantees: list[str],
         filed: str = "12/1/2026", legal: str = "LOT 1 TEST SUBDIVISION") -> str:  # fmt: skip
    cls = "DefaultGridRow" if i % 2 == 0 else "DefaultGridRowAlternate"
    td = '<td OnClick="__doPostBack(&#39;grd&#39;,&#39;Select$0&#39;)">{}</td>'.format
    parties = "".join(
        '<div class="SearchResultsGridItemParty" style="" onclick="x"><img src="images/man_icon'
        f'.png" height="12" />&nbsp; {n}</div>'
        for n in grantors
    )
    return (f'<tr class="{cls}" onmouseover="x"><td OnClick="">{parties}</td>'
            + td("| ".join(grantees)) + td("#991") + td(str(300 + i)) + td("2") + td(number)
            + td(f"{filed} ") + td(kind) + td(legal) + "</tr>")  # fmt: skip


def _results(rows: list[str], count: int | None = None) -> str:
    n = len(rows) if count is None else count
    head = ('<tr class="DefaultGridHeader" bgcolor="DarkBlue"><th scope="col">From Party</th>'
            "</tr>")  # fmt: skip
    if n == 0:
        return (DOC_TAB + '<span id="ctl00_lblMessage">Your search returned no results.  Please'
                " change your search criteria and try again.</span>")  # fmt: skip
    return (DOC_TAB + f'<span id="ctl00_ContentPlaceHolder_DefaultContent_lblSearchResultsCount"'
            f">{n}</span> Results<table>" + head + "".join(rows) + "</table>")  # fmt: skip


def _rows() -> list[str]:
    return [
        _row(0, "260001001", "MORTGAGE", ["TESTOWNER A", "TESTOWNER B"], ["TESTOWNER BANK NA"]),
        _row(1, "260001002", "FINAL JUDGMENT", ["TESTOWNER CREDIT LLC"], ["TESTOWNER C"]),
        _row(2, "260001003", "Certificate of Death", ["TESTOWNER D"], []),
        _row(3, "260001004", "Federal Tax Lien",
             ["TESTOWNER E", "INTERNAL REVENUE SERVICE"], []),
        _row(4, "260001005", "ORDER (CONFIDENTIAL)", ["TESTOWNER F"], ["TESTOWNER G"]),
        _row(5, "260001006", "NOTICE", ["TESTOWNER H"], ["TESTOWNER I"],
             legal="20-2024 DR 472 FAMILY LAW"),
        _row(6, "260001007", "BRAND NEW TYPE", ["TESTOWNER J"], ["PUBLIC"]),
        _row(7, "260001001", "MORTGAGE", ["TESTOWNER A"], ["TESTOWNER BANK NA"]),
    ]  # fmt: skip


class FakeSite:
    """The site: name tab, document tab (after the tab postback) and a results page."""

    def __init__(self, results: str | None = None, name_tab: str = NAME_TAB) -> None:
        self.results = results
        self.name_tab = name_tab
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.calls.append(("GET", url, {}))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return 200, self.name_tab.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.calls.append(("POST", url, f))
        if f.get("__EVENTTARGET") == cds.DOC_TAB:
            assert url == f"{BASE}Search.aspx?Type=Name"
            if f.get("__VIEWSTATE") != "name":  # a changed site: no document tab
                return 200, self.name_tab.encode(), "text/html"
            assert "ctl00$btnSearchName" not in f  # buttons are not posted
            return 200, DOC_TAB.encode(), "text/html"
        assert url == f"{BASE}Search.aspx?Type=Document" and f["__VIEWSTATE"] == "doc"
        assert f[f"{P}btnSearch"] == "Search" and f[f"{P}rbLimit"] == "rbLimitAll"
        assert f[f"{P}ctlSearchByDocType$ddlDocType"] == ""
        assert f[f"{P}hiddenDisclaimerClosed"] == "true"
        assert re.fullmatch(r"\d{2}/\d{2}/\d{4}", f[f"{P}ctlSearchByDocType$txtStartDate"])
        page = self.results if self.results is not None else _results(_rows())
        return 200, page.encode(), "text/html"


def _client(site: FakeSite) -> PoliteClient:
    return PoliteClient(min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
                        sleep=lambda _s: None, now=lambda: AT)  # fmt: skip


def _adapter(site: FakeSite | None = None, **cfg: Any) -> tuple[cds.PublicInquiry, FakeSite]:
    site = site or FakeSite()
    config = dataclasses.replace(CONFIG, **cfg)
    cls = type("T", (cds.PublicInquiry,), {"source_id": config.source_id, "config": config})
    return cls(client=_client(site)), site


def _norm(a: cds.PublicInquiry, body: Mapping[str, Any], at: datetime = AT
          ) -> list[tuple[str, dict[str, Any]]]:  # fmt: skip
    f = Fetched(a.source_id, BASE, at, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


# --- config -------------------------------------------------------------------------------


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "source_id": "fl.testcounty.recorder_index", "name": "T", "county_name": "T",
        "county_fips": "12039", "base_url": BASE, "first_day": date(2016, 12, 11),
        "index_lag_days": 14, "span_days": 7, "min_interval_s": 3.0,
        "codes": {"Mortgage": {"doc_type": "MORTGAGE", "from": "borrower", "to": "lender"},
                  "Federal Tax Lien": {"doc_type": "TAX_LIEN_FEDERAL", "from": "other",
                                       "to": "other", "creditor_side": "us_government"}},
        "exclude": ["Certificate of Death"], "exclude_legal": ["FAMILY LAW"], "terms": {},
    }  # fmt: skip
    d.update(over)
    return d


def test_load_config_and_its_checks() -> None:
    cfg = cds.load_config(_raw())
    assert set(cfg.codes) == {"MORTGAGE", "FEDERAL TAX LIEN"}  # keyed without case
    assert cfg.creditor_sides == {"FEDERAL TAX LIEN": "us_government"}
    assert cfg.excluded == {"CERTIFICATE OF DEATH"}
    assert cfg.search_url == f"{BASE}Search.aspx"
    bad: list[dict[str, Any]] = [
        {"min_interval_s": 1.0},
        {"span_days": 40},
        {"county_fips": "31001"},
        {"base_url": "http://x.example/PublicInquiry/"},
        {"exclude": ["mortgage"]},
        {"codes": {"M": {"doc_type": "NOPE", "from": "other", "to": "other"}}},
        {"codes": {"M": {"doc_type": "OTHER", "from": "other", "to": "other",
                         "creditor_side": "mars"}}},
        {"codes": {"M": {"doc_type": "OTHER", "from": "other", "to": "other"},
                   "m": {"doc_type": "OTHER", "from": "other", "to": "other"}}},
    ]  # fmt: skip
    for over in bad:
        with pytest.raises(ValueError, match="config/recorders"):
            cds.load_config(_raw(**over))


def test_span_partitions_are_fixed_windows() -> None:
    got = list(cds.span_partitions("s", date(2026, 11, 1), date(2026, 11, 30), 7, 7))
    assert got[0] == {"from": "2026-11-01", "to": "2026-11-07"}
    assert got[-1] == {"from": "2026-11-15", "to": "2026-11-21"}
    with pytest.raises(RuntimeError, match="first_day"):
        list(cds.span_partitions("s", None, date(2026, 11, 30), 7, 7))


# --- parsing ------------------------------------------------------------------------------


def test_parse_rows_count_fields_and_types() -> None:
    page = _results(_rows())
    assert cds.parse_count(page) == 8
    assert cds.parse_count(_results([])) == 0
    assert cds.parse_count("<html>maintenance</html>") is None
    rows = cds.parse_rows(page)
    assert len(rows) == 8
    assert rows[0] == {"number": "260001001", "filed": "12/1/2026", "type": "MORTGAGE",
                       "book": "991", "page": "300", "pages": "2",
                       "legal": "LOT 1 TEST SUBDIVISION",
                       "grantors": ["TESTOWNER A", "TESTOWNER B"],
                       "grantees": ["TESTOWNER BANK NA"]}  # fmt: skip
    assert rows[2]["grantees"] == []
    assert cds.type_options(DOC_TAB) == [("M", "MORTGAGE"), ("FJ", "FINAL JUDGMENT"),
                                         ("WD", "WARRANTY DEED")]  # fmt: skip
    assert cds.type_options("<p/>") == []
    f = cds.form_fields(DOC_TAB)
    assert f[f"{P}rbLimit"] == "rbLimit10" and f[f"{P}ctlSearchByDocType$ddlDocType"] == ""
    assert f"{P}btnSearch" not in f
    assert cds.type_key(" Mortgage&#160; &amp;  Note ") == "MORTGAGE & NOTE"


def test_search_posts_the_document_tab_and_reads_every_row() -> None:
    a, site = _adapter()
    count, rows = a.search(date(2026, 12, 1), date(2026, 12, 5))
    assert count == 8 and len(rows) == 8
    assert [c[0] for c in site.calls if not c[1].endswith("robots.txt")] == ["GET", "POST", "POST"]
    search = site.calls[-1][2]
    assert search[f"{P}ctlSearchByDocType$txtStartDate"] == "12/01/2026"
    assert search[f"{P}ctlSearchByDocType$txtEndDate"] == "12/05/2026"
    assert a.type_list()[1] == {"name": "FJ", "value": "FINAL JUDGMENT"}


def test_fetch_drops_excluded_rows_and_limit_keeps_n_of_each() -> None:
    a, _ = _adapter()
    body = json.loads(a.fetch(FetchRequest({"from": "2026-12-01", "to": "2026-12-05"})).content)
    types = [r["type"] for r in body["rows"]]
    assert "Certificate of Death" not in types and "ORDER (CONFIDENTIAL)" not in types
    assert "NOTICE" not in types  # its legal text names a family-law case
    assert body["total"] == 8 and body["rows_read"] == 8 and not body["partial"]
    one = json.loads(a.fetch(FetchRequest({"day": "2026-12-01", "limit": "1"})).content)
    assert [r["type"] for r in one["rows"]].count("MORTGAGE") == 1 and one["partial"]
    with pytest.raises(ValueError, match="spans"):
        a.fetch(FetchRequest({"from": "2026-12-05", "to": "2026-12-01"}))
    with pytest.raises(ValueError, match="spans"):
        a.fetch(FetchRequest({"from": "2026-11-01", "to": "2026-12-05"}))


def test_refusals_and_challenges() -> None:
    a, _ = _adapter(FakeSite(results="<html>Down for maintenance</html>"))
    with pytest.raises(cds.SearchRefused, match="no result count"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    a, _ = _adapter(FakeSite(name_tab="<html>nothing here</html>"))
    with pytest.raises(cds.SearchRefused, match="changed"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    # The passive beacon is on every page and is not a challenge; a real one raises.
    for wall in (
        '<div class="cf-turnstile"></div>',
        "<title>Just a moment...</title>",
        '<script src="/cdn-cgi/challenge-platform/h/b/orchestrate/jsch/v1"></script>',
    ):
        a, _ = _adapter(FakeSite(name_tab=NAME_TAB + wall))
        with pytest.raises(ChallengeError):
            a.search(date(2026, 12, 1), date(2026, 12, 1))
    a, _ = _adapter(FakeSite(results=_results(_rows()) + '<div class="g-recaptcha"></div>'))
    with pytest.raises(ChallengeError):
        a.search(date(2026, 12, 1), date(2026, 12, 1))


def test_health() -> None:
    a, _ = _adapter()
    assert a.health().ok
    a, _ = _adapter(FakeSite(results=_results(_rows(), count=9)))
    assert not a.health().ok
    a, _ = _adapter(FakeSite(name_tab="<html/>"))
    assert not a.health().ok


def test_default_client_keeps_a_cookie_session() -> None:
    a = type("T", (cds.PublicInquiry,), {"source_id": CONFIG.source_id, "config": CONFIG})()
    assert a._transport is not None
    assert a.source_row()["base_url"] == f"{BASE}Search.aspx"
    assert next(iter(a.partitions())) == {"from": "2026-11-01", "to": "2026-11-07"}


# --- rows ---------------------------------------------------------------------------------


def test_normalize_roles_types_and_creditor_side() -> None:
    a, _ = _adapter()
    rows = cds.parse_rows(_results(_rows()))
    out = _norm(a, {"from": "2026-12-01", "to": "2026-12-05", "total": 8, "rows_read": 8,
                    "partial": False, "rows": rows})  # fmt: skip
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    sid = CONFIG.source_id
    assert sorted(inst) == [f"{sid}:2600010{n:02d}" for n in (1, 2, 4, 7)]  # dupes once
    m = inst[f"{sid}:260001001"]
    assert (m["doc_type"], m["book_type"], m["book"], m["page"]) == ("MORTGAGE", "OR", "991", "300")
    assert m["recorded_on"] == date(2026, 12, 1) and m["recorded_seq"] == 260001001
    assert inst[f"{sid}:260001007"]["doc_type"] == "OTHER"
    assert inst[f"{sid}:260001007"]["doc_type_raw"] == "BRAND NEW TYPE"
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {(e["instrument_uid"].rsplit(":", 1)[1], e["role"], names[e["party_id"]])
             for e in _of(out, "instrument_party")}  # fmt: skip
    assert ("260001001", "borrower", "TESTOWNER A") in roles
    assert ("260001001", "lender", "TESTOWNER BANK NA") in roles
    assert ("260001002", "creditor", "TESTOWNER CREDIT LLC") in roles
    assert ("260001002", "debtor", "TESTOWNER C") in roles
    assert ("260001004", "debtor", "TESTOWNER E") in roles
    assert ("260001004", "creditor", "INTERNAL REVENUE SERVICE") in roles
    assert not any(n == "PUBLIC" for n in names.values())  # skip_names
    issues = {i["issue_code"] for i in _of(out, "data_issue")}
    assert issues == {"unknown_doc_code"}


def test_normalize_issues() -> None:
    a, _ = _adapter()
    rows = cds.parse_rows(_results([
        _row(0, "260001001", "MORTGAGE", ["TESTOWNER A"], ["TESTOWNER B"], filed="13/45/2026"),
        _row(1, "260001002", "MORTGAGE", ["TESTOWNER A"], ["TESTOWNER B"], filed="12/30/2026"),
    ]))  # fmt: skip
    out = _norm(a, {"from": "2026-12-01", "to": "2026-12-05", "total": 5, "rows_read": 2,
                    "partial": False, "rows": rows})  # fmt: skip
    issues = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert issues == ["missing_doc_type_or_recorded_date", "recorded_after_retrieval",
                      "search_rows_missing"]  # fmt: skip
    assert _of(out, "instrument") == []


def test_scrub_fixture() -> None:
    a, _ = _adapter()
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    body["rows"][0]["grantors"] = ["REAL PERSON", "PUBLIC"]
    body["rows"][0]["legal"] = "123 MAIN ST"
    out = json.loads(type(a).scrub_fixture(canonical_json(body)))
    assert out["rows"][0]["grantors"][0].startswith("TESTOWNER")
    assert out["rows"][0]["grantors"][1] == "PUBLIC"
    assert out["rows"][0]["legal"] == cds.TEST_LEGAL


# --- the county configs -------------------------------------------------------------------

CONFIGS = sorted(str(d["source_id"]) for d in platform_configs(cds.PLATFORM))
# What exclude may hold: vital, family, guardianship, criminal and medical records.
SENSITIVE_WORDS = ("DEATH", "MARRIAGE", "WEDDING", "DIVORCE", "GUARDIAN", "FELONY",
                   "CONFIDENTIAL", "PROBATION", "RESTITUTION", "BAIL", "CHANGE OF NAME",
                   "MEDICAID", "DISCHARGE")  # fmt: skip


def test_every_county_config_is_registered() -> None:
    registered = sorted(c.source_id for c in REGISTRY if issubclass(c, cds.PublicInquiry))
    assert registered == CONFIGS and CONFIGS


@pytest.mark.parametrize("sid", CONFIGS)
def test_county_config(sid: str) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text())
    cfg = by_source_id(sid).config  # type: ignore[attr-defined]
    assert raw["first_day"] == date(2016, 12, 11)  # owner decision 2026-12-11
    assert cfg.county_fips.startswith("12") and cfg.codes
    assert all(spec.doc_type in DOC_TYPES for spec in cfg.codes.values())
    assert "2026-12-15" in cfg.terms["owner_decision"]
    for name in cfg.excluded:
        assert any(w in name for w in SENSITIVE_WORDS), name


@pytest.mark.parametrize("sid", CONFIGS)
def test_recorded_fixture_is_pseudonymized_and_loads(
    sid: str, empty_db: duckdb.DuckDBPyConnection
) -> None:
    paths = sorted((FIX / sid).glob("*.json"))
    if not paths:
        pytest.skip("no fixture recorded for this county")
    clock = fixed_clock(datetime(2026, 12, 22, 13, tzinfo=UTC))
    cls = by_source_id(sid)
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            for name in r["grantors"] + r["grantees"]:
                assert name.startswith("TESTOWNER") or name.upper() in cls.config.skip_names, name  # type: ignore[attr-defined]
            assert r["legal"] in ("", cds.TEST_LEGAL)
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
