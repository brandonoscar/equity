"""Dimensional Concepts cogov county clerk index (search.cogov.net, OK): a disclaimer form
and one results postback. Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import duckdb
import pytest
import yaml

from equity.adapters import cogov_index as cg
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
BASE = "https://search.testclerk.example/Oktest/"
CODES = {
    "M": CodeSpec("MORTGAGE", "borrower", "lender", None, "Mortgage"),
    "WD": CodeSpec("DEED", "grantor", "grantee", None, "Warranty Deed"),
    "STL": CodeSpec("TAX_LIEN_STATE", "other", "other", None, "State Tax Lien"),
    "RM": CodeSpec("RELEASE", "creditor", "debtor", "releases", "Release of Mortgage"),
}
CONFIG = cg.CogovConfig(
    source_id="ok.testcounty.recorder_index",
    name="Test County OK Clerk",
    county_name="Canadian",
    county_fips="40017",
    base_url=BASE,
    first_day=date(2026, 11, 1),
    index_lag_days=7,
    span_days=7,
    min_interval_s=3.0,
    skip_names=frozenset({"PUBLIC"}),
    codes=CODES,
    amounts={"M": "principal", "WD": "consideration", "STL": "principal"},
    creditor_sides={"STL": "oklahoma_state"},
    excluded=frozenset({"PHL", "JDHS"}),
    excluded_prefixes=frozenset({"D"}),
    terms={
        "url": BASE,
        "summary": "test",
        "checked_on": "x",
        "robots_checked_on": "x",
        "cost_model": "free",
    },
)
DISCLAIMER = (
    '<form method="post" action="disclaimer.aspx"><input type="hidden" name="Warned" value="1" />'
    '<input type="submit" name="submit" value="Accept" /></form>'
)
MENU = '<a href="SBase.aspx">Search By DOC Info</a><a href="SName.aspx">Name</a>'
SBASE = ("<select name='instrtype_t' id='instrtype_t'><option value='null'>(any)</option>"
         "<option value='M'>Mortgage</option><option value='WD'>Warranty Deed</option>"
         "</select>")  # fmt: skip
EMPTY = "<h1>Search Results For Canadian Clerk</h1><p>No records found.</p>"


def _inner(cls: str, rows: list[list[str]]) -> str:
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (
        f'<td><table class="{cls}"><colgroup><col /></colgroup><tbody>{body}</tbody></table>'
        + "</td>"
    )


def _doc(rec: int, number: str, book: str, page: str, code: str, grantors: list[str],
         grantees: list[str], amount: str = "", filed: str = "12-01-2026 01:07:17 PM",
         subd: list[list[str]] | None = None, strs: list[list[str]] | None = None,
         refs: list[list[str]] | None = None) -> str:  # fmt: skip
    main = (f'<tr id="a{rec}"><td></td><td class="docNum">{number}</td><td>{book}</td>'
            f"<td>{page}</td><td>1</td><td>{filed}</td><td>{code}</td><td>11-24-2026</td>"
            f"<td></td><td>{amount}</td></tr>")  # fmt: skip
    cells = _inner("grantor", [[n] for n in grantors]) + _inner("grantee", [[n] for n in grantees])
    cells += _inner("landstr", strs) if strs else "<td></td>"
    cells += _inner("landsubd", subd if subd is not None else [["", "", "No Legal"]])
    cells += _inner("landrefer", refs) if refs else "<td></td>"
    return (main + f'<tr id="b{rec}"><td colspan="10"><table class="subtables"><tbody><tr>'
            + cells + "</tr></tbody></table></td></tr>")  # fmt: skip


def _results(docs: list[str]) -> str:
    head = ('<table class="recbase"><thead><tr><th></th><th class="docNum" scope="col">DocNum'
            '</th></tr><tr><th><table class="landrefer"><thead><tr><th>Document</th></tr>'
            "</thead></table></th></tr></thead><tbody>")  # fmt: skip
    return "<h1>Search Results For Test Clerk</h1>" + head + "".join(docs) + "</tbody></table>"


def _docs() -> list[str]:
    return [
        _doc(1, "R-2026-101", "RB-6332", "688", "M", ["Testowner, Ann", "Testowner, Bob"],
             ["Testowner Bank N A"], amount="250,000.00", subd=[["1", "2", "TEST ADDITION"]]),
        _doc(2, "R-2026-102", "RB-6332", "691", "WD", ["Testowner, Carl"],
             ["Testowner, Dee"], amount="0.00", strs=[["11-14N-5W", "SW"]],
             filed="12-01-2026 09:05:00 AM"),
        _doc(3, "M-2026-201", "M-137", "9", "STL", ["Oklahoma Tax Commission"],
             ["Testowner, Eve"], amount="1,127.20"),
        _doc(4, "M-2026-202", "M-137", "10", "RM", ["Testowner Bank N A"],
             ["Testowner, Ann"], refs=[["", "RB-6000", "12"], ["R-2020-5", "RB-6000", "12"],
                                       ["", "", ""]]),
        _doc(5, "Y-2026-1", "PH-9", "1", "PHL", ["Testowner Clinic"], ["Testowner, Fay"]),
        _doc(6, "M-2026-203", "M-137", "11", "JDHS", ["Oklahoma Human Services"],
             ["Testowner, Gus"], amount="5,000.00"),
        _doc(7, "D-2026-1", "D-50", "1", "DG", ["Testowner, Hal"], []),
        _doc(8, "R-2026-103", "RB-6332", "700", "ZZZ", ["Testowner, Ida"], ["PUBLIC"]),
        _doc(9, "R-2026-101", "RB-6332", "688", "M", ["Testowner, Ann"], ["Testowner Bank N A"]),
    ]  # fmt: skip


class FakeSite:
    """The disclaimer, the menu, the DOC Info form and the results page."""

    def __init__(self, results: str | None = None, disclaimer: str = DISCLAIMER,
                 menu: str = MENU) -> None:  # fmt: skip
        self.results = results
        self.disclaimer = disclaimer
        self.menu = menu
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.calls.append(("GET", url, {}))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if url == f"{BASE}SBase.aspx":
            return 200, SBASE.encode(), "text/html"
        assert url == f"{BASE}disclaimer.aspx"
        return 200, self.disclaimer.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        f = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.calls.append(("POST", url, f))
        if url == f"{BASE}disclaimer.aspx":
            assert f == {"Warned": "1", "submit": "Accept"}
            return 200, self.menu.encode(), "text/html"
        assert url == f"{BASE}results.aspx"
        assert f["searchType"] == "base1" and f["instrtype_t"] == "null"
        assert f["fields"].startswith("~m_marker~t_searchType~t_docyear_n")
        page = self.results if self.results is not None else _results(_docs())
        return 200, page.encode(), "text/html"


def _client(site: FakeSite) -> PoliteClient:
    return PoliteClient(min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
                        sleep=lambda _s: None, now=lambda: AT)  # fmt: skip


def _adapter(site: FakeSite | None = None, **cfg: Any) -> tuple[cg.CogovIndex, FakeSite]:
    site = site or FakeSite()
    config = dataclasses.replace(CONFIG, **cfg)
    cls = type("T", (cg.CogovIndex,), {"source_id": config.source_id, "config": config})
    return cls(client=_client(site)), site


def _norm(a: cg.CogovIndex, body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(a.source_id, BASE, AT, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


# --- config -------------------------------------------------------------------------------


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "source_id": "ok.testcounty.recorder_index", "name": "T", "county_name": "T",
        "county_fips": "40017", "base_url": BASE, "first_day": date(2016, 12, 11),
        "index_lag_days": 14, "span_days": 7, "min_interval_s": 3.0,
        "codes": {"m": {"doc_type": "MORTGAGE", "grantor": "borrower", "grantee": "lender",
                        "amount": "principal", "name": "Mortgage"},
                  "STL": {"doc_type": "TAX_LIEN_STATE", "grantor": "other", "grantee": "other",
                          "creditor_side": "oklahoma_state"}},
        "exclude": {"PHL": "Physician's Lien"}, "exclude_prefixes": ["d"], "terms": {},
    }  # fmt: skip
    d.update(over)
    return d


def test_load_config_and_its_checks() -> None:
    cfg = cg.load_config(_raw())
    assert set(cfg.codes) == {"M", "STL"} and cfg.codes["M"].name == "Mortgage"
    assert cfg.amounts == {"M": "principal"} and cfg.creditor_sides == {"STL": "oklahoma_state"}
    assert cfg.excluded == {"PHL"} and cfg.excluded_prefixes == {"D"}
    assert cfg.search_url == f"{BASE}results.aspx"
    bad: list[dict[str, Any]] = [
        {"min_interval_s": 1.0},
        {"span_days": 40},
        {"county_fips": "12039"},
        {"base_url": "http://x.example/Oktest/"},
        {"base_url": "https://x.example/Oktest"},
        {"exclude": ["m"]},
        {"codes": {"M": {"doc_type": "NOPE", "grantor": "other", "grantee": "other"}}},
        {"codes": {"M": {"doc_type": "OTHER", "grantor": "other", "grantee": "other",
                         "amount": "rent"}}},
        {"codes": {"M": {"doc_type": "OTHER", "grantor": "other", "grantee": "other",
                         "creditor_side": "mars"}}},
        {"codes": {"M": {"doc_type": "OTHER", "grantor": "other", "grantee": "other"},
                   "m": {"doc_type": "OTHER", "grantor": "other", "grantee": "other"}}},
    ]  # fmt: skip
    for over in bad:
        with pytest.raises(ValueError, match="config/recorders"):
            cg.load_config(_raw(**over))


def test_span_partitions_are_fixed_windows() -> None:
    got = list(cg.span_partitions("s", date(2026, 11, 1), date(2026, 11, 30), 7, 7))
    assert got[0] == {"from": "2026-11-01", "to": "2026-11-07"}
    assert got[-1] == {"from": "2026-11-15", "to": "2026-11-21"}
    with pytest.raises(RuntimeError, match="first_day"):
        list(cg.span_partitions("s", None, date(2026, 11, 30), 7, 7))


# --- parsing ------------------------------------------------------------------------------


def test_parse_rows_and_helpers() -> None:
    rows = cg.parse_rows(_results(_docs()))
    assert len(rows) == 9
    assert rows[0] == {
        "rec": "1", "number": "R-2026-101", "book": "RB-6332", "page": "688", "pages": "1",
        "filed": "12-01-2026 01:07:17 PM", "type": "M", "executed": "11-24-2026", "remark": "",
        "amount": "250,000.00", "grantors": ["Testowner, Ann", "Testowner, Bob"],
        "grantees": ["Testowner Bank N A"], "str": [], "subd": [["1", "2", "TEST ADDITION"]],
        "refs": [],
    }  # fmt: skip
    assert rows[1]["str"] == [["11-14N-5W", "SW"]]
    assert rows[3]["refs"] == [["", "RB-6000", "12"], ["R-2020-5", "RB-6000", "12"]]
    assert rows[6]["grantees"] == []
    assert cg.parse_rows("<p>nothing</p>") == []
    assert cg.type_options(SBASE) == [("M", "Mortgage"), ("WD", "Warranty Deed")]
    assert cg.type_options("<p/>") == []
    assert cg.dash_day("12-01-2026 09:31:46 AM") == date(2026, 12, 1)
    assert cg.dash_day("13-45-2026") is None and cg.dash_day("") is None
    assert cg.filing_seq("12-01-2026 01:07:17 PM") == 130717
    assert cg.filing_seq("12-01-2026 12:05:00 AM") == 500
    assert cg.filing_seq("12-01-2026") is None
    assert cg.legal_text(rows[0]) == "L 1 B 2 TEST ADDITION"
    assert cg.legal_text(rows[1]) == "11-14N-5W SW"
    assert cg.legal_text(rows[2]) == ""
    f = cg.search_fields(date(2026, 12, 1), date(2026, 12, 7))
    assert f["filedate_lo_d"] == "12/01/2026" and f["filedate_hi_d"] == "12/07/2026"
    assert f["fields"].endswith("~t_amount_lo_n~t_amount_hi_n") and f["doctype_t"] == "null"


def test_search_accepts_the_disclaimer_then_posts_the_dates() -> None:
    a, site = _adapter()
    rows = a.search(date(2026, 12, 1), date(2026, 12, 5))
    assert len(rows) == 9
    steps = [(m, u.rsplit("/", 1)[1]) for m, u, _ in site.calls if not u.endswith("robots.txt")]
    assert steps == [("GET", "disclaimer.aspx"), ("POST", "disclaimer.aspx"),
                     ("POST", "results.aspx")]  # fmt: skip
    assert site.calls[-1][2]["filedate_hi_d"] == "12/05/2026"
    a, _ = _adapter(FakeSite(results=EMPTY))
    assert a.search(date(2026, 11, 29), date(2026, 11, 29)) == []
    a, _ = _adapter()
    assert a.type_list() == [{"name": "M", "value": "Mortgage"},
                             {"name": "WD", "value": "Warranty Deed"}]  # fmt: skip


def test_fetch_drops_excluded_rows_and_limit_keeps_n_of_each() -> None:
    a, _ = _adapter()
    body = json.loads(a.fetch(FetchRequest({"from": "2026-12-01", "to": "2026-12-05"})).content)
    types = [r["type"] for r in body["rows"]]
    assert "PHL" not in types and "JDHS" not in types and "DG" not in types  # D- book too
    assert body["rows_read"] == 9 and not body["partial"] and len(types) == 6
    one = json.loads(a.fetch(FetchRequest({"day": "2026-12-01", "limit": "1"})).content)
    assert [r["type"] for r in one["rows"]].count("M") == 1 and one["partial"]
    with pytest.raises(ValueError, match="spans"):
        a.fetch(FetchRequest({"from": "2026-12-05", "to": "2026-12-01"}))
    with pytest.raises(ValueError, match="spans"):
        a.fetch(FetchRequest({"from": "2026-11-01", "to": "2026-12-05"}))


def test_refusals_and_challenges() -> None:
    a, _ = _adapter(FakeSite(results="<html>Down for maintenance</html>"))
    with pytest.raises(cg.SearchRefused, match="no results page"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    a, _ = _adapter(FakeSite(disclaimer="<html>moved</html>"))
    with pytest.raises(cg.SearchRefused, match="no disclaimer"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    a, _ = _adapter(FakeSite(menu="<html>try again</html>"))
    with pytest.raises(cg.SearchRefused, match="not accepted"):
        a.search(date(2026, 12, 1), date(2026, 12, 1))
    for wall in ('<div class="g-recaptcha"></div>', "<title>Just a moment...</title>"):
        a, _ = _adapter(FakeSite(disclaimer=DISCLAIMER + wall))
        with pytest.raises(ChallengeError):
            a.search(date(2026, 12, 1), date(2026, 12, 1))
    a, _ = _adapter(FakeSite(results=_results(_docs()) + '<div class="cf-turnstile"></div>'))
    with pytest.raises(ChallengeError):
        a.search(date(2026, 12, 1), date(2026, 12, 1))


def test_health() -> None:
    a, _ = _adapter()
    assert a.health().ok
    a, _ = _adapter(FakeSite(results=EMPTY))
    assert not a.health().ok
    a, _ = _adapter(FakeSite(disclaimer="<html/>"))
    assert not a.health().ok


def test_default_client_keeps_a_cookie_session() -> None:
    a = type("T", (cg.CogovIndex,), {"source_id": CONFIG.source_id, "config": CONFIG})()
    assert a._transport is not None
    assert a.source_row()["base_url"] == f"{BASE}results.aspx"
    assert next(iter(a.partitions())) == {"from": "2026-11-01", "to": "2026-11-07"}


# --- rows ---------------------------------------------------------------------------------


def test_normalize_roles_amounts_and_refs() -> None:
    a, _ = _adapter()
    rows = cg.parse_rows(_results(_docs()))
    out = _norm(a, {"from": "2026-12-01", "to": "2026-12-05", "rows_read": 9, "partial": False,
                    "rows": rows})  # fmt: skip
    sid = CONFIG.source_id
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    assert sorted(inst) == sorted(f"{sid}:{k}" for k in
                                  ("RB-6332-688", "RB-6332-691", "M-137-9", "M-137-10",
                                   "RB-6332-700"))  # fmt: skip
    m = inst[f"{sid}:RB-6332-688"]
    assert (m["instrument_number"], m["book_type"], m["book"], m["page"]) == (
        "R-2026-101",
        "RB",
        "6332",
        "688",
    )
    assert m["principal_amount"] == Decimal("250000.00") and m["amount_source"] == "index"
    assert m["consideration"] is None and m["recorded_seq"] == 130717
    assert m["recorded_on"] == date(2026, 12, 1) and m["executed_on"] == date(2026, 11, 24)
    assert m["doc_type_raw"] == "Mortgage" and m["legal_desc_raw"] == "L 1 B 2 TEST ADDITION"
    wd = inst[f"{sid}:RB-6332-691"]
    assert wd["consideration"] is None and wd["amount_source"] is None  # 0.00 is no amount
    assert inst[f"{sid}:M-137-9"]["principal_amount"] == Decimal("1127.20")
    assert inst[f"{sid}:M-137-10"]["principal_amount"] is None
    other = inst[f"{sid}:RB-6332-700"]
    assert (other["doc_type"], other["doc_type_raw"]) == ("OTHER", "ZZZ")
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {(e["instrument_uid"].rsplit(":", 1)[1], e["role"], names[e["party_id"]])
             for e in _of(out, "instrument_party")}  # fmt: skip
    assert ("RB-6332-688", "borrower", "Testowner, Ann") in roles
    assert ("RB-6332-688", "lender", "Testowner Bank N A") in roles
    assert ("M-137-9", "creditor", "Oklahoma Tax Commission") in roles
    assert ("M-137-9", "debtor", "Testowner, Eve") in roles
    assert ("M-137-10", "creditor", "Testowner Bank N A") in roles
    assert not any(n == "PUBLIC" for n in names.values())
    refs = _of(out, "instrument_ref")
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in refs] == [
        (f"{sid}:M-137-10", f"{sid}:RB-6000-12", "releases")
    ]
    assert {i["issue_code"] for i in _of(out, "data_issue")} == {"unknown_doc_code"}


def test_normalize_issues() -> None:
    a, _ = _adapter()
    rows = cg.parse_rows(_results([
        _doc(1, "R-2026-1", "RB-1", "1", "M", ["Testowner, A"], ["Testowner, B"],
             filed="13-45-2026 01:00:00 PM"),
        _doc(2, "R-2026-2", "RB-1", "2", "M", ["Testowner, A"], ["Testowner, B"],
             filed="12-30-2026 01:00:00 PM"),
        _doc(3, "R-2026-3", "", "", "WD", ["Testowner, A"], ["Testowner, B"]),
    ]))  # fmt: skip
    out = _norm(a, {"from": "2026-12-01", "to": "2026-12-05", "rows_read": 3, "partial": False,
                    "rows": rows})  # fmt: skip
    issues = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert issues == ["missing_doc_type_or_recorded_date", "recorded_after_retrieval"]
    inst = _of(out, "instrument")
    assert [i["instrument_uid"] for i in inst] == [f"{CONFIG.source_id}:R-2026-3"]
    assert inst[0]["book"] is None and inst[0]["book_type"] is None


def test_scrub_fixture() -> None:
    a, _ = _adapter()
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    body["rows"][0]["grantors"] = ["Person, Real", "PUBLIC"]
    body["rows"][0]["remark"] = "call 555"
    out = json.loads(type(a).scrub_fixture(canonical_json(body)))
    assert out["rows"][0]["grantors"][0].startswith("TESTOWNER")
    assert out["rows"][0]["grantors"][1] == "PUBLIC"
    assert out["rows"][0]["subd"] == [cg.TEST_SUBD] and out["rows"][0]["remark"] == ""
    assert out["rows"][1]["str"] == [cg.TEST_STR]
    assert out["rows"][2]["subd"] == [["", "", "No Legal"]]


# --- the county configs -------------------------------------------------------------------

CONFIGS = sorted(str(d["source_id"]) for d in platform_configs(cg.PLATFORM))
# What exclude may hold: medical, child-support, vital, family, criminal and military records.
SENSITIVE_WORDS = ("PHYSICIAN", "HOSPITAL", "MEDICAL", "DHS", "BIRTH", "DEATH", "MARRIAGE",
                   "DIVORCE", "NAME CHANGE", "BAIL", "TORT", "GUARDIAN", "DISCHARGE")  # fmt: skip


def test_every_county_config_is_registered() -> None:
    registered = sorted(c.source_id for c in REGISTRY if issubclass(c, cg.CogovIndex))
    assert registered == CONFIGS and CONFIGS


@pytest.mark.parametrize("sid", CONFIGS)
def test_county_config(sid: str) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{sid}.yaml").read_text())
    cfg = by_source_id(sid).config  # type: ignore[attr-defined]
    assert raw["first_day"] == date(2016, 12, 11)  # owner decision 2026-12-11
    assert cfg.county_fips.startswith("40") and cfg.codes
    assert all(spec.doc_type in DOC_TYPES for spec in cfg.codes.values())
    assert "2026-12-15" in cfg.terms["owner_decision"]
    for code, name in raw["exclude"].items():
        assert any(w in str(name).upper() for w in SENSITIVE_WORDS), (code, name)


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
            assert all(c == cg.TEST_SUBD or c[-1:] == ["No Legal"] for c in r["subd"])
            assert all(c == cg.TEST_STR for c in r["str"]) and r["remark"] == ""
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
