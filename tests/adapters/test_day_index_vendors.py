"""BIS "The Lookup" and name-pick (NC), eDocTec PublicRecords (TX), DuProcess Web Inquiry (MS),
Helion Digital Research Room (OR, NV, WA), Computer Arts (ID) and mtcounty.com Document Search (MT):
the shared day-index base and the vendor parsers. Offline, pseudonymous."""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from equity.adapters import bis_davidson as bd
from equity.adapters import bis_lookup as bis
from equity.adapters import bis_namepick as bnp
from equity.adapters import burlington_press as bp
from equity.adapters import ccs_asp as ccs
from equity.adapters import cogov_index as cg
from equity.adapters import computer_arts as ca
from equity.adapters import cott_esearch as cott
from equity.adapters import day_index as di
from equity.adapters import duprocess as dup
from equity.adapters import dutchess_clerk as dc
from equity.adapters import eagleweb_filing as ew
from equity.adapters import eagleweb_guest as ewg
from equity.adapters import eagleweb_liber as ewb
from equity.adapters import eagleweb_list as ewl
from equity.adapters import edoctec_records as edt
from equity.adapters import edoctec_webforms as ewf
from equity.adapters import helion_drr as hel
from equity.adapters import ims_probate as ims
from equity.adapters import laserfiche_weblink as lf
from equity.adapters import mtcounty_webx as mtw
from equity.adapters import tyler_research as tr
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient, Response
from equity.adapters.ny import westchester_land as wl
from equity.adapters.recorder_platform import ChallengeError, CodeSpec
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR, source_params

AT = datetime(2026, 12, 17, 12, tzinfo=UTC)
DAY = date(2025, 6, 2)
TERMS = {"url": "https://x.test/", "summary": "test", "checked_on": "x",
         "robots_checked_on": "x", "cost_model": "free"}  # fmt: skip
CODES = {
    "D/T": CodeSpec("DEED_OF_TRUST", "borrower", "lender", None, "D/T"),
    "DEED": CodeSpec("DEED", "grantor", "grantee", None, "DEED"),
    "FTL": CodeSpec("TAX_LIEN_FEDERAL", "other", "other", None, "FTL"),
}
CONFIG = di.DayIndexConfig(
    platform=bis.PLATFORM,
    source_id="nc.testcounty.recorder_index",
    name="Test County NC Register of Deeds",
    state="NC",
    county_name="Test",
    county_fips="37011",
    base_url="https://search.test/",
    first_day=date(2026, 12, 1),
    index_lag_days=7,
    skip_names=frozenset({"PUBLIC"}),
    codes=CODES,
    creditor_sides={"FTL": "us_government"},
    excluded={"MARR": "MARR"},
    terms=TERMS,
)

Handler = Callable[[str, str, dict[str, str]], tuple[int, str]]


class FakeSite:
    """Answers (method, url, form) with a handler; robots.txt is 404."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        self.calls.append((method, url, form))
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        status, body = self.handler(method, url, form)
        return status, body.encode(), "text/html"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        return self._answer("GET", url, query)

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        if body.startswith(b"{"):  # a JSON body reaches the handler as one "json" field
            return self._answer("POST", url, {"json": body.decode()})
        form = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        return self._answer("POST", url, form)


def _adapter(base: type[di.DayIndexAdapter], handler: Handler, **cfg: Any
             ) -> tuple[di.DayIndexAdapter, FakeSite]:  # fmt: skip
    site = FakeSite(handler)
    config = dataclasses.replace(CONFIG, **cfg)
    cls = type("T", (base,), {"source_id": config.source_id, "config": config})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def _norm(a: di.DayIndexAdapter, body: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(a.source_id, "https://search.test/", AT, 200, canonical_json(body),
                "application/json")  # fmt: skip
    return [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _doc(number: str, code: str, grantors: list[str], grantees: list[str]) -> dict[str, Any]:
    return {"number": number, "filed": "06/02/2025", "code": code, "book": "1378",
            "page": "589", "legal": ["LOT 1 TEST SUBDIVISION"], "grantors": grantors,
            "grantees": grantees}  # fmt: skip


def _body(docs: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
    b = {"day": "2025-06-02", "total": len(docs), "unit": "documents", "read": len(docs),
         "cap": None, "pages": 1, "partial": False, "docs": docs}  # fmt: skip
    b.update(over)
    return b


# --- config -------------------------------------------------------------------------------


def _raw(**over: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "platform": bis.PLATFORM, "source_id": "nc.testcounty.recorder_index", "name": "x",
        "state": "NC", "county_name": "Test", "county_fips": "37011",
        "base_url": "https://search.test/", "first_day": "2016-12-11", "index_lag_days": 14,
        "terms": TERMS,
        "codes": {"D/T": {"name": "D/T", "doc_type": "DEED_OF_TRUST", "grantors": "borrower",
                          "grantees": "lender"}},
        "exclude_codes": {"MARR": "MARR"},
    }  # fmt: skip
    d.update(over)
    return d


def test_load_config_and_its_checks() -> None:
    cfg = di.load_config(_raw())
    assert cfg.first_day == date(2016, 12, 11) and set(cfg.excluded) == {"MARR"}
    assert cfg.codes["D/T"].doc_type == "DEED_OF_TRUST"
    bad: list[dict[str, Any]] = [
        {"county_fips": "48001"},
        {"state": "ZZ"},
        {"base_url": "https://search.test"},
        {"base_url": "ftp://search.test/"},
        {"exclude_codes": {"D/T": "D/T"}},
        {"codes": {"X": {"doc_type": "NOPE", "grantors": "other", "grantees": "other"}}},
        {"codes": {"X": {"doc_type": "OTHER", "grantors": "other", "grantees": "other",
                         "creditor_side": "nowhere"}}},
    ]  # fmt: skip
    for over in bad:
        with pytest.raises(ValueError, match=r"config/recorders/nc\.testcounty"):
            di.load_config(_raw(**over))


FACTORIES = (
    bis.bis_lookup_adapters,
    edt.edoctec_records_adapters,
    ew.eagleweb_filing_adapters,
    dup.duprocess_adapters,
    cott.cott_esearch_adapters,
    hel.helion_drr_adapters,
    ca.computer_arts_adapters,
    bnp.bis_namepick_adapters,
    mtw.mtcounty_webx_adapters,
    bd.bis_davidson_adapters,
    bp.burlington_press_adapters,
    dc.dutchess_clerk_adapters,
    wl.westchester_land_adapters,
    ims.ims_probate_adapters,
    tr.tyler_research_adapters,
    lf.laserfiche_weblink_adapters,
    cg.cogov_index_adapters,
    ewf.edoctec_webforms_adapters,
    ewg.eagleweb_guest_adapters,
    ewl.eagleweb_list_adapters,
)


def test_committed_configs_are_registered_and_wired() -> None:
    debt_kinds = yaml.safe_load((CONFIG_DIR / "debt_kinds.yaml").read_text())
    refresh = yaml.safe_load((CONFIG_DIR / "refresh.yaml").read_text())
    kinds = json.dumps(debt_kinds)
    sources = json.dumps(refresh)
    registered = {c.source_id for c in REGISTRY}
    for factory in FACTORIES:
        classes = factory()
        assert classes, factory.__name__
        for cls in classes:
            cfg = cls.config
            assert cls.source_id in registered
            assert cfg.first_day == date(2016, 12, 11), cls.source_id  # owner decision
            assert float(source_params(cls.source_id)["min_interval_s"]) >= di.MIN_INTERVAL_S
            assert f'"{cls.source_id}"' in kinds and f'"{cls.source_id}"' in sources
            assert cfg.terms["summary"] and cfg.terms["checked_on"]
            assert all(spec.name for spec in cfg.codes.values()), cls.source_id


def test_partitions_are_days_and_need_first_day() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""))
    days = [p["day"] for p in a.partitions()]
    assert days[0] == "2026-12-01" and days[-1] == "2026-12-10"
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""), first_day=None)
    with pytest.raises(RuntimeError, match="first_day"):
        list(a.partitions())


# --- normalize ----------------------------------------------------------------------------


def test_normalize_instrument_parties_and_roles() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""))
    out = _norm(a, _body([
        _doc("2025002629", "D/T", ["TESTOWNER A", "TESTOWNER B"], ["TESTOWNER BANK", "PUBLIC"]),
        _doc("2025002630", "FTL", ["UNITED STATES OF AMERICA"], ["TESTOWNER C"]),
        _doc("2025002631", "MARR", ["TESTOWNER D"], ["TESTOWNER E"]),
        _doc("2025002632", "ZZNEW", ["TESTOWNER F"], []),
        _doc("2025002629", "D/T", ["TESTOWNER A"], []),
    ]))  # fmt: skip
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert set(inst) == {"2025002629", "2025002630", "2025002632"}  # excluded, dupe dropped
    dt = inst["2025002629"]
    assert dt["instrument_uid"] == "nc.testcounty.recorder_index:2025002629"
    assert (dt["doc_type"], dt["book"], dt["page"]) == ("DEED_OF_TRUST", "1378", "589")
    assert dt["recorded_on"] == DAY and dt["legal_desc_raw"] == "LOT 1 TEST SUBDIVISION"
    assert inst["2025002632"]["doc_type"] == "OTHER"
    assert inst["2025002632"]["doc_type_raw"] == "ZZNEW"
    roles = {(p["instrument_uid"][-4:], p["role"]) for p in _of(out, "instrument_party")}
    assert ("2629", "borrower") in roles and ("2629", "lender") in roles
    assert ("2630", "creditor") in roles and ("2630", "debtor") in roles
    names = {p["raw_name"] for p in _of(out, "party")}
    assert "PUBLIC" not in names
    issues = {r["issue_code"] for r in _of(out, "data_issue")}
    assert issues == {"unknown_doc_code"}


def test_normalize_flags_short_and_capped_days() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""))
    docs = [_doc("1", "DEED", ["TESTOWNER A"], ["TESTOWNER B"])]
    out = _norm(a, _body(docs, total=1000, read=999, cap=1000, unit="party rows"))
    issues = {r["issue_code"] for r in _of(out, "data_issue")}
    assert issues == {"search_rows_missing", "search_capped"}
    out = _norm(a, _body(docs, total=5, read=1, partial=True))
    assert not _of(out, "data_issue")


def test_normalize_refuses_future_and_undated_documents() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""))
    future = dict(_doc("9", "DEED", ["TESTOWNER A"], []), filed="01/01/2027")
    undated = dict(_doc("8", "DEED", ["TESTOWNER A"], []), filed="")
    out = _norm(a, _body([future, undated]))
    assert not _of(out, "instrument")
    issues = sorted(r["issue_code"] for r in _of(out, "data_issue"))
    assert issues == ["missing_doc_type_or_recorded_date", "recorded_after_retrieval"]


def test_scrub_fixture_pseudonymizes_names_and_legal() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, ""))
    body = _body([_doc("1", "DEED", ["ANN LEE", "PUBLIC"], ["BOB RAY"])])
    body["docs"][0]["legal"] = ["LT 4 MAPLE RIDGE"]
    out = json.loads(type(a).scrub_fixture(canonical_json(body)))
    d = out["docs"][0]
    assert d["grantors"][0].startswith("TESTOWNER") and d["grantors"][1] == "PUBLIC"
    assert d["grantees"][0].startswith("TESTOWNER") and d["legal"] == [di.TEST_LEGAL]


# --- BIS ----------------------------------------------------------------------------------


def _bis_row(number: str, code: str, side: str, name: str) -> str:
    return (
        f'<tr id="{number}" class="">\n<td><font class="invisibleText">20250602</font><br/>'
        f"<a href=\"javascript: loadDetailsScreen('{number}');\" onclick=\"changeColor('l');\""
        f' id="link_{number}">\n 06/02/2025&nbsp;\n</a></td>'
        f'<td class="summary" id="{number}">RB 1378  589  &nbsp; </td>'
        f'<td class="summary" id="{number}">{code}&nbsp;</td>'
        f'<td class="summary" id="{number}">\n PD:LOT 1 TEST SUBDIVISION\n &nbsp;</td>'
        f'<td class="summary" id="{number}">   {side}&nbsp;</td>'
        f'<td class="summary" id="{number}">{name}</td>'
        f'<td class="summary"\n id="{number}">TESTOWNER REVERSE</td>'
        "<td><a href=\"javascript:loadDetailsScreen('2026004287');\">SAT 1417 903 (1)</a></td>"
        "<td></td></tr>"
    )


BIS_MENU = ('<form method="post" action="content.php?4445084" name="name_form" '
            'id="name_form"><input name="last_name"/></form>')  # fmt: skip


def _bis_answer(total: int) -> str:
    rows = (_bis_row("2025002629", "D/T", "GRANTOR", "TESTOWNER A")
            + _bis_row("2025002629", "D/T", "GRANTEE", "TESTOWNER BANK")
            + _bis_row("2025002630", "DEED", "GRANTEE", "TESTOWNER C"))  # fmt: skip
    return f"<table id='results'>{rows}</table><script>\n\tvar totalRecords = {total}\n</script>"


def test_bis_search_reads_the_day_and_merges_party_rows() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("index.php") and method == "GET":
            return 200, "<form action='index.php'><input type='submit' name='Accept'></form>"
        if url.endswith("index.php"):
            assert form == {"Accept": "Accept"}
            return 200, BIS_MENU
        assert url == "https://search.test/content.php?4445084"
        assert form["start_date"] == form["end_date"] == "06/02/2025"
        assert form["last_name"] == "" and form["instType[ALL]"] == "ALL"
        return 200, _bis_answer(3)

    a, site = _adapter(bis.BisLookup, handler)
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert (body["total"], body["read"], body["cap"]) == (3, 3, bis.ANSWER_CAP)
    docs = {d["number"]: d for d in body["docs"]}
    assert docs["2025002629"]["grantors"] == ["TESTOWNER A"]
    assert docs["2025002629"]["grantees"] == ["TESTOWNER BANK"]
    assert docs["2025002629"]["legal"] == ["PD:LOT 1 TEST SUBDIVISION"]
    assert docs["2025002630"]["grantors"] == [] and docs["2025002630"]["book"] == "1378"
    assert [c[0] for c in site.calls if not c[1].endswith("robots.txt")] == ["GET", "POST",
                                                                             "POST"]  # fmt: skip


def test_bis_refuses_a_challenge_and_a_missing_count() -> None:
    a, _ = _adapter(bis.BisLookup, lambda m, u, f: (200, '<div class="g-recaptcha"></div>'))
    with pytest.raises(ChallengeError):
        a.search(DAY)

    def no_count(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, BIS_MENU if "index.php" in url else "<table></table>"

    a, _ = _adapter(bis.BisLookup, no_count)
    with pytest.raises(di.SearchRefused):
        a.search(DAY)


# --- eDocTec ------------------------------------------------------------------------------

EDT_FORM = (
    '<form action="/TestPublicRecords/" method="post">'
    '<input name="__RequestVerificationToken" type="hidden" value="tok&amp;1" /></form>'
)


def _edt_row(number: str, side: str, name: str, code: str) -> str:
    return (f"<tr>\n<td>{number}</td><td>06/02/2025</td><td>1161</td><td>248</td>"
            f"<td>{side}</td><td>\n<strong>{name}</strong>\n</td><td>{code}</td><td>2</td>"
            "<td><span>x.DI</span></td><td></td></tr>")  # fmt: skip


def _edt_page(rows: list[str], docs: int, records: int) -> str:
    return (
        f"<h5>{docs} Documents</h5><span>{records} Total Records</span><table><tr><th>"
        "Instrument No</th></tr>" + "".join(rows) + "</table>"
    )


def test_edoctec_search_pages_and_counts() -> None:
    rows = [_edt_row(f"25-{1270 + i // 2}", "Grantor" if i % 2 else "Grantee",
                     f"TESTOWNER {i}", "RELEASE OF LIEN") for i in range(260)]  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "GET" and url.endswith("Home/Index"):
            return 200, EDT_FORM
        if method == "POST":
            assert form["__RequestVerificationToken"] == "tok&1"
            assert (form["DateFrom"], form["DateTo"]) == ("2025-06-02", "2025-06-03")
            assert form["FullName"] == "" and form["PageSize"] == "200"
            return 200, _edt_page(rows[:200], 130, 260)
        assert url.endswith("Home/PagedSearch?page=2")
        return 200, _edt_page(rows[200:], 130, 260)

    a, _ = _adapter(edt.EdoctecRecords, handler, base_url="https://x.test/TestPublicRecords/",
                    state="TX", county_fips="48093")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, len(found.docs)) == (260, 260, 2, 130)
    d = found.docs[0]
    assert d["number"] == "25-1270" and d["code"] == "RELEASE OF LIEN"
    assert d["grantees"] == ["TESTOWNER 0"] and d["grantors"] == ["TESTOWNER 1"]


def test_edoctec_refuses_a_document_count_it_cannot_match() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "GET":
            return 200, EDT_FORM
        return 200, _edt_page([_edt_row("25-1", "Grantor", "TESTOWNER A", "DEED")], 2, 1)

    a, _ = _adapter(edt.EdoctecRecords, handler, base_url="https://x.test/T/", state="TX",
                    county_fips="48093")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="counts 2"):
        a.search(DAY)


def test_edoctec_counts_a_number_entered_twice_as_two_documents() -> None:
    # Coryell 2022-03-08, Mitchell 2017-08-17: one number, entered with its image and without.
    def row(number: str, side: str, name: str, image: str = "") -> str:
        page = _edt_row(number, side, name, "WARRANTY DEED")
        return page.replace("<td><span>x.DI</span></td>", f"<td>{image}</td>") if image else page

    rows = [row("25-1", "Grantor", "TESTOWNER A"), row("25-1", "Grantee", "TESTOWNER B"),
            row("25-2", "Grantor", "TESTOWNER C"), row("25-2", "Grantee", "TESTOWNER D"),
            row("25-2", "Grantor", "TESTOWNER C", "No Image"),
            row("25-2", "Grantee", "TESTOWNER E", "No Image")]  # fmt: skip

    def site(shown: list[str], docs: int, records: int) -> di.DayIndexAdapter:
        page = _edt_page(shown, docs, records)
        a, _ = _adapter(edt.EdoctecRecords, lambda m, u, f: (200, EDT_FORM if m == "GET" else page),
                        base_url="https://x.test/T/", state="TX", county_fips="48093")  # fmt: skip
        return a

    found = site(rows, 3, 6).search(DAY)
    assert (found.total, found.read, len(found.docs)) == (6, 6, 2)
    assert "entries" not in found.docs[0] and found.docs[1]["entries"] == 2
    assert found.docs[1]["grantees"] == ["TESTOWNER D", "TESTOWNER E"]
    # A row short, or entries that do not add up to the site's count, is still refused.
    with pytest.raises(di.SearchRefused, match="counts 3"):
        site(rows[:-1], 3, 6).search(DAY)
    with pytest.raises(di.SearchRefused, match="counts 4"):
        site(rows, 4, 6).search(DAY)


# --- DuProcess ----------------------------------------------------------------------------


def _dup_row(n: int, kind: str) -> dict[str, Any]:
    return {"gin": 1835313 + n, "inst_num": str(124400 + n), "file_date": "6/2/2025 10:13:16 AM",
            "book_reel": "22L", "page": str(711 + n), "instrument_type": kind,
            "from_party": f"TESTOWNER G{n}", "to_party": f"TESTOWNER E{n}",
            "subdivision_name": "TEST SUBDIVISION", "lot_from": "1", "block": "",
            "legal_section": "09", "legal_township": "01N", "legal_range": "02W",
            "real_estate_id": "1-056 -09-012.02", "status_user": "CLERK USER"}  # fmt: skip


_OPEN = json.dumps(json.dumps({"is_required": "false"}))


def test_duprocess_search_and_criteria() -> None:
    seen: list[dict[str, Any]] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if "isLoginRequired" in url:
            return 200, _OPEN
        crit = json.loads(form["criteria_array"])
        seen.append(crit[0])
        if "CriteriaSearchCount" in url:
            return 200, json.dumps(json.dumps({"Count": 2, "Max": 3000}))
        return 200, json.dumps([_dup_row(0, "Deed Of Trust"), _dup_row(1, "WARRANTY DEED")])

    a, _ = _adapter(dup.DuProcess, handler, base_url="https://x.test/DuProcessWebInquiry/",
                    state="MS", county_fips="28029")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.cap, found.read) == (2, 3000, 2)
    assert seen[0]["file_date_start"] == seen[0]["file_date_end"] == "06/02/2025"
    assert seen[0]["full_name"] == "" and seen[0]["name_direction"] is True
    d = found.docs[0]
    assert (d["number"], d["filed"], d["code"]) == ("124400", "6/2/2025", "DEED OF TRUST")
    assert d["grantors"] == ["TESTOWNER G0"] and d["grantees"] == ["TESTOWNER E0"]
    assert d["legal"] == ["TEST SUBDIVISION LOT 1", "S09 T01N R02W", "PARCEL 1-056 -09-012.02"]
    assert "CLERK USER" not in json.dumps(found.docs)


def _dup_site(filed: list[dict[str, Any]], cap: int, codes: Mapping[str, str],
              asked: list[str], count_stops: bool = False) -> di.DayIndexAdapter:  # fmt: skip
    """A county whose answers stop at `cap` rows, whose count does not (unless count_stops), and
    which takes a list of type codes, as DuProcess does."""

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if "isLoginRequired" in url:
            return 200, _OPEN
        if "InstrumentTypeLookup" in url:
            return 200, json.dumps(codes)
        kinds = json.loads(form["criteria_array"])[0]["inst_type"]
        want = {k.strip("'") for k in kinds.split(",")} if kinds else set(codes.values())
        rows = [r for r in filed if codes.get(r["instrument_type"], "?") in want or not kinds]
        if "CriteriaSearchCount" in url:
            asked.append(kinds)
            return 200, json.dumps(json.dumps({"Count": min(len(rows), cap) if count_stops
                                                    else len(rows), "Max": cap}))  # fmt: skip
        return 200, json.dumps(rows[:cap])

    a, _ = _adapter(dup.DuProcess, handler, base_url="https://x.test/D/", state="MS",
                    county_fips="28029")  # fmt: skip
    return a


def test_duprocess_splits_a_full_day_by_type_until_the_sites_count_is_met() -> None:
    codes = {"Deed Of Trust": "DT", "Warranty Deed": "WD", "Cancellation": "CAN", "Lease": "L"}
    kinds = ["Deed Of Trust"] * 6 + ["Warranty Deed"] * 5 + ["Cancellation"] * 5 + ["Lease"]
    filed = [_dup_row(n, k) for n, k in enumerate(kinds)]
    asked: list[str] = []
    found = _dup_site(filed, 8, codes, asked).search(DAY)
    assert (found.total, found.read, found.full_types) == (17, 17, ())
    assert len({d["number"] for d in found.docs}) == 17
    # The list is halved only while its answer is full, asking stops at the site's count, and the
    # count is then asked again.
    assert asked == ["", "'DT','WD','CAN','L'", "'DT','WD'", "'DT'", "'WD'", "'CAN','L'", ""]


def test_duprocess_says_which_type_is_still_full_and_what_the_type_list_lacks() -> None:
    a = _dup_site([_dup_row(n, "Lease") for n in range(9)], 4, {"Lease": "L"}, [])
    out = _norm(a, json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content))
    issues = {i["issue_code"]: i["detail"] for i in _of(out, "data_issue")
              if str(i["issue_code"]).startswith("search")}  # fmt: skip
    assert set(issues) == {"search_capped", "search_rows_missing"}
    assert issues["search_capped"]["full_types"] == ["L"]
    assert (issues["search_rows_missing"]["read"], issues["search_rows_missing"]["total"]) == (4, 9)
    # A type the lookup does not list is never asked for: the count shows it is missing.
    rows = [_dup_row(n, "Lease") for n in range(4)] + [_dup_row(9, "New Kind")]
    found = _dup_site(rows, 4, {"Lease": "L"}, []).search(DAY)
    assert (found.total, found.read) == (5, 4)


def test_two_alike_documents_of_one_answer_stay_two_and_none_is_added_twice() -> None:
    d = _doc("1", "DT", ["TESTOWNER A"], [])
    docs = [d, d, _doc("2", "DT", [], [])]
    whole = di.DaySearch(total=4, unit="documents", read=3, cap=3, pages=1, docs=docs)
    got = di.by_type(whole, ["DT"], lambda _t: (4, [d, d, d]), counted=True, together=True)
    assert [x["number"] for x in got.docs] == ["1", "1", "2", "1"] and got.full_types == ()


def test_a_document_told_two_ways_is_counted_once() -> None:
    """One document whose first grantor differs between two answers must not stand in for another
    the site counted: the asking would stop, and the day would look whole."""
    first, again = _doc("1", "DT", ["TESTOWNER A"], []), _doc("1", "DT", ["TESTOWNER B"], [])
    whole = di.DaySearch(total=4, unit="documents", read=2, cap=2, pages=1,
                         docs=[first, _doc("2", "DT", [], [])])  # fmt: skip
    answers = {"DT": (2, [again, _doc("2", "DT", [], [])]), "WD": (1, [_doc("3", "WD", [], [])]),
               "L": (1, [_doc("4", "L", [], [])])}  # fmt: skip
    got = di.by_type(whole, ["DT", "WD", "L"], lambda t: answers[t[0]], counted=True,
                     together=False)  # fmt: skip
    assert {x["number"] for x in got.docs} == {"1", "2", "3", "4"} and got.read == 4
    del answers["L"]
    got = di.by_type(whole, ["DT", "WD"], lambda t: answers[t[0]], counted=True, together=False)
    assert (got.total, got.read) == (4, 3)


def _loaded(a: di.DayIndexAdapter) -> tuple[int, set[str]]:
    """(the documents loaded, the warnings of a short day) of 2025-06-02."""
    out = _norm(a, json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content))
    return len(_of(out, "instrument")), {
        str(i["issue_code"]) for i in _of(out, "data_issue")
        if str(i["issue_code"]).startswith("search")}  # fmt: skip


def test_duprocess_a_count_of_exactly_the_cap_never_shows_a_day_whole() -> None:
    codes = {"Deed Of Trust": "DT", "Lease": "L"}
    filed = [_dup_row(n, k) for n, k in enumerate(["Deed Of Trust"] * 3 + ["Lease"] * 3)]
    # Six filed and a count that stops at the cap: asking by type finds the other two.
    assert _loaded(_dup_site(filed, 4, codes, [], count_stops=True)) == (6, {"search_capped"})
    # Five filed, one of a type the lookup lacks: what is read meets the count, and is not all.
    odd = [*filed[1:5], _dup_row(9, "New Kind")]
    assert _loaded(_dup_site(odd, 4, codes, [], count_stops=True)) == (4, {"search_capped"})
    # Four filed looks the same from here.
    assert _loaded(_dup_site(filed[1:5], 4, codes, [])) == (4, {"search_capped"})
    # A count past the cap is the site's own total.
    assert _loaded(_dup_site(filed, 4, codes, [])) == (6, set())


def _dup_answers(answer: Callable[[str, str], Any], codes: Any) -> di.DayIndexAdapter:
    """A DuProcess county from answer("count" or "rows", the type list asked for); codes None: its
    list of types is down."""

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if "isLoginRequired" in url:
            return 200, _OPEN
        if "InstrumentTypeLookup" in url:
            return (500, "down") if codes is None else (200, json.dumps(codes))
        kinds = json.loads(form["criteria_array"])[0]["inst_type"]
        return 200, json.dumps(answer("count" if "SearchCount" in url else "rows", kinds))

    a, _ = _adapter(dup.DuProcess, handler, base_url="https://x.test/D/", state="MS",
                    county_fips="28029")  # fmt: skip
    return a


def test_duprocess_a_type_search_that_answers_nothing_does_not_end_the_doubt() -> None:
    rows = [_dup_row(n, "Lease") for n in range(4)]
    a = _dup_answers(lambda what, kinds: {"Count": 0 if kinds else 4, "Max": 4}
                     if what == "count" else rows, {"Lease": "L"})  # fmt: skip
    assert _loaded(a) == (4, {"search_capped"})


def test_duprocess_a_document_retyped_between_two_answers_is_one() -> None:
    rows = [_dup_row(n, "Deed Of Trust") for n in range(4)]
    again = {**rows[0], "instrument_type": "Warranty Deed"}
    shown = {"": rows[:2], "'WD','DT'": [again, rows[1]], "'WD'": [again], "'DT'": rows[1:3]}
    counts = {"": 4, "'WD','DT'": 4, "'WD'": 1, "'DT'": 3}
    a = _dup_answers(lambda what, kinds: {"Count": counts[kinds], "Max": 2} if what == "count"
                     else shown[kinds], {"Warranty Deed": "WD", "Deed Of Trust": "DT"})  # fmt: skip
    got, issues = _loaded(a)
    assert got == 3 and "search_rows_missing" in issues


def test_duprocess_a_count_that_moves_during_the_read_is_not_relied_on() -> None:
    a1, a2, a3 = (_dup_row(n, "Lease") for n in range(3))
    w1, w2 = _dup_row(3, "Warranty Deed"), _dup_row(4, "Warranty Deed")
    counts = {"": 4, "'L','WD'": 5, "'L'": 3, "'WD'": 2}
    shown = {"": [a1, w1, a2], "'L','WD'": [a1, w1, a2], "'L'": [a1, a2, a3], "'WD'": [w1, w2]}
    a = _dup_answers(lambda what, kinds: {"Count": counts[kinds], "Max": 3} if what == "count"
                     else shown[kinds], {"Lease": "L", "Warranty Deed": "WD"})  # fmt: skip
    # The types count five where the day counted four: the asking goes on to the fifth.
    assert _loaded(a) == (5, {"search_capped"})

    # No type's count gives it away: the day's own, asked again, does.
    totals = iter([4, 5])

    def answer(what: str, kinds: str) -> Any:
        if what == "count":
            return {"Count": {"'L','WD'": 4, "'L'": 3}.get(kinds) or next(totals), "Max": 3}
        return shown[kinds]

    a = _dup_answers(answer, {"Lease": "L", "Warranty Deed": "WD"})
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert (body["total"], body["read"], body["recount"]) == (4, 4, 5)
    assert "search_capped" in {i["issue_code"] for i in _of(_norm(a, body), "data_issue")}


def test_duprocess_a_list_as_long_as_the_cap_is_full_whatever_the_count_says() -> None:
    rows = [_dup_row(n, "Lease") for n in range(4)]
    a = _dup_answers(lambda what, _k: {"Count": 3, "Max": 4} if what == "count" else rows,
                     {"Lease": "L"})  # fmt: skip
    assert _loaded(a) == (4, {"search_capped"})


def test_duprocess_a_day_read_whole_past_the_cap_needs_no_type_list() -> None:
    """Lowndes' fullest day: 2,055 counted and 2,055 in one answer."""
    rows = [_dup_row(n, "Lease") for n in range(6)]
    a = _dup_answers(lambda what, _k: {"Count": 6, "Max": 5} if what == "count" else rows, None)
    assert _loaded(a) == (6, set())
    # A site that does not heed the type is still short.
    a = _dup_answers(lambda what, _k: {"Count": 6, "Max": 5} if what == "count" else rows[:5],
                     {"Lease": "L", "Deed": "D"})  # fmt: skip
    assert _loaded(a) == (5, {"search_capped", "search_rows_missing"})


def test_duprocess_names_the_types_it_leaves_out_of_a_short_day() -> None:
    codes = {"Lease": "L", "Birth Certificate": "BC"}
    rows = [_dup_row(n, "Lease") for n in range(4)] + [_dup_row(9, "Birth Certificate")]
    asked: list[str] = []
    a = _dup_site(rows, 4, codes, asked)
    out = _norm(a, json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content))
    assert asked == ["", "'L'", ""]  # never asked for
    details = [i["detail"] for i in _of(out, "data_issue")
               if i["issue_code"] == "search_rows_missing"]  # fmt: skip
    assert [d["not_asked"] for d in details] == [["BC"]]


def test_duprocess_skips_the_list_on_an_empty_day_and_refuses_bad_answers() -> None:
    calls: list[str] = []

    def empty(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        calls.append(url)
        if "isLoginRequired" in url:
            return 200, _OPEN
        return 200, json.dumps({"Count": 0, "Max": 3000})

    a, _ = _adapter(dup.DuProcess, empty, base_url="https://x.test/D/", state="MS",
                    county_fips="28029")  # fmt: skip
    assert a.search(DAY).docs == [] and not any("CriteriaSearch?" in c for c in calls)
    a, _ = _adapter(dup.DuProcess, lambda m, u, f: (200, _OPEN if "isLogin" in u else '"{}"'),
                    base_url="https://x.test/D/", state="MS", county_fips="28029")  # fmt: skip
    with pytest.raises(di.SearchRefused):
        a.search(DAY)
    a, _ = _adapter(dup.DuProcess, lambda m, u, f: (200, '"{}"'), base_url="https://x.test/D/",
                    state="MS", county_fips="28029")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="isLoginRequired"):
        a.search(DAY)


def test_duprocess_refuses_an_answer_that_is_no_list_of_documents() -> None:
    def site(total: int, bad: str) -> Handler:
        def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
            if "isLoginRequired" in url:
                return 200, _OPEN
            if "InstrumentTypeLookup" in url:
                return 200, "{}"  # no types to ask for: the names are all there is
            if "CriteriaSearchCount" in url:
                return 200, json.dumps({"Count": total, "Max": 2})
            (c,) = json.loads(form["criteria_array"])
            whole = "" if c["full_name"] else "whole"
            return 200, json.dumps({} if whole == bad else [_dup_row(0, "DEED")])

        return handler

    where = {"base_url": "https://x.test/D/", "state": "MS", "county_fips": "28029"}
    a, _ = _adapter(dup.DuProcess, site(1, "whole"), **where)
    with pytest.raises(di.SearchRefused, match="is not a list"):
        a.search(DAY)
    a, _ = _adapter(dup.DuProcess, site(3, ""), **where)
    with pytest.raises(di.SearchRefused, match=r"the rest of .* is not a list"):
        a.search(DAY)


def test_duprocess_legal_lines_leave_out_what_a_row_leaves_blank() -> None:
    assert dup.legal_lines({}) == []
    row = {"lot_from": "3", "block": "B", "legal_section": "9", "legal_remarks": " PT  LOT 3 "}
    assert dup.legal_lines(row) == ["LOT 3 BLOCK B", "S9 T R", "PT LOT 3"]


def test_duprocess_searches_a_day_over_the_limit_by_party_initial() -> None:
    def row(i: int) -> dict[str, Any]:
        return dict(_dup_row(i, "DEED"), inst_num=str(100 + i), book_reel="20171", page=str(i))

    asked: list[str] = []

    def site(rest: dict[str, list[dict[str, Any]]]) -> Handler:
        def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
            if "isLoginRequired" in url:
                return 200, _OPEN
            if "InstrumentTypeLookup" in url:
                return 200, "{}"  # no types to ask for: the names are all there is
            if "CriteriaSearchCount" in url:
                return 200, json.dumps({"Count": 3, "Max": 2})
            (c,) = json.loads(form["criteria_array"])
            if not c["full_name"]:
                assert c["name_direction"] is True
                return 200, json.dumps([row(1), row(2)])
            assert c["name_direction"] is False
            asked.append(c["direction"] + c["full_name"])
            return 200, json.dumps(rest.get(asked[-1], []))

        return handler

    where = {"base_url": "https://x.test/D/", "state": "MS", "county_fips": "28029"}
    a, _ = _adapter(dup.DuProcess, site({"FB": [row(2), row(3)]}), **where)
    found = a.search(DAY)
    assert asked == ["FA", "FB"]  # stops once the day's count is reached
    assert [d["number"] for d in found.docs] == ["101", "102", "103"]
    assert (found.read, found.total, found.cap) == (3, 3, None)
    asked.clear()  # one initial over the limit too: split by the second letter
    a, _ = _adapter(dup.DuProcess, site({"FP": [row(1), row(2)], "FPB": [row(3)]}), **where)
    found = a.search(DAY)
    assert asked[-3:] == ["T9", "FPA", "FPB"] and (found.read, found.cap) == (3, None)
    a, _ = _adapter(dup.DuProcess, site({}), **where)
    found = a.search(DAY)  # nothing more: the day stays marked as capped and short
    assert (found.read, found.total, found.cap) == (2, 3, 2)


def test_duprocess_a_day_of_one_type_is_completed_by_names_and_counted_again() -> None:
    """Madison's tax sale day: the one type is itself over the limit."""
    rows = [_dup_row(n, "Tax Sale") for n in range(5)]

    def load(last_count: int) -> tuple[int, set[str]]:
        totals = iter([5, last_count])

        def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
            if "isLoginRequired" in url:
                return 200, _OPEN
            if "InstrumentTypeLookup" in url:
                return 200, json.dumps({"Tax Sale": "TS"})
            (c,) = json.loads(form["criteria_array"])
            if "CriteriaSearchCount" in url:
                return 200, json.dumps({"Count": 5 if c["inst_type"] else next(totals), "Max": 2})
            assert not (c["inst_type"] and c["full_name"])
            at = ["FA", "FB", "FC"].index(k) if (k := c["direction"] + c["full_name"]) in (
                "FA", "FB", "FC") else 0  # fmt: skip
            return 200, json.dumps(rows[at * 2 : at * 2 + 2])

        a, _ = _adapter(dup.DuProcess, handler, base_url="https://x.test/D/", state="MS",
                        county_fips="28029")  # fmt: skip
        return _loaded(a)

    assert load(5) == (5, set())
    assert load(6) == (5, {"search_capped"})  # one more was filed while the day was read


def test_duprocess_numbers_a_row_without_inst_num_by_its_record_id() -> None:
    rows = [dict(_dup_row(0, "DEED"), inst_num="0"), dict(_dup_row(1, "DEED"), inst_num="")]
    rows.append(dict(_dup_row(2, "DEED"), inst_num="0", gin=0))
    assert [d["number"] for d in dup.parse_rows(rows)] == ["GIN 1835313", "GIN 1835314", ""]


def test_duprocess_reads_the_documents_a_row_cites_where_the_config_asks() -> None:
    cites = "124001 bk:3999/768\n2017013591 bk:13   /591\n124001 bk:3999/768\n124900 bk:4/655"
    row = dict(_dup_row(0, "RELEASE"), related_instrument=cites + "\nbk:2232/397")
    # The later number (124900) is the document citing this one; a bare book/page has no number.
    assert dup.cited_numbers(row) == ["124001", "2017013591"]
    assert dup.cited_numbers(_dup_row(1, "RELEASE")) == []
    flags = {a.source_id: a.related for a in dup.duprocess_adapters()}  # type: ignore[attr-defined]
    assert flags["ms.madison.recorder_index"] and not flags["ms.lowndes.recorder_index"]


def test_duprocess_stops_where_the_county_requires_a_login() -> None:
    calls: list[str] = []

    def gated(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        calls.append(url)
        if "isLoginRequired" in url:
            return 200, json.dumps(json.dumps({"is_required": "true"}))
        return 200, json.dumps({"Count": 5, "Max": 3000})

    a, _ = _adapter(dup.DuProcess, gated, base_url="https://x.test/D/", state="MS",
                    county_fips="28029")  # fmt: skip
    with pytest.raises(di.ChallengeError, match="requires a login"):
        a.search(DAY)
    assert not any("Criteria" in c for c in calls)


# --- Helion Digital Research Room ---------------------------------------------------------

HEL_BASE = "https://x.test/DigitalResearchRoom/"
HEL_ANTIFORGERY = '<input name="__RequestVerificationToken" type="hidden" value="tok" />'
HEL_DISCLAIMER = (
    '<form action="/DigitalResearchRoom/Disclaimer" method="post">'
    + HEL_ANTIFORGERY
    + '<input name="ReturnUrl" type="hidden" value="/DigitalResearchRoom/" />'
    '<input name="Agreed" type="hidden" value="True" /></form>'
)
HEL_HOME = (
    '<form action="/DigitalResearchRoom/" method="post">'
    + HEL_ANTIFORGERY
    + '<input name="Criteria.Filter.LastName" type="text" value="" /></form>'
    '<form action="/DigitalResearchRoom/" method="post">'
    + HEL_ANTIFORGERY
    + '<input name="Filter.CurrentViewType" type="hidden" value="Document" />'
    '<input name="Criteria.Filter.RecordingDateStart" type="text" value="" />'
    '<input name="Criteria.Filter.RecordingDateEnd" type="text" value="" /></form>'
)
HEL_MORE = (
    '<form action="/DigitalResearchRoom/RecordingSearch/NextResults" method="post">'
    + HEL_ANTIFORGERY
    + '<input type="hidden" value="77" name="SearchId" /><input type="hidden" value="51"'
    ' name="Start" /><input type="hidden" value="50" name="NumberToShow" /></form>'
)


def _hel_block(n: int, kind: str = "DOT: DEED OF TRUST", ref: str = "") -> str:
    refs = (
        '<strong class="bold-light">References:</strong></p><ul><li><a class="reference-link"'
        f' href="#">{ref}</a></li></ul>'
        if ref
        else ""
    )
    return (
        '<table class="table search-result"><div class="container row-header">'
        f'<a class="recording-link" href="#">2025-{4000 + n:06d}</a>'
        '<p><strong class="bold-light">Date Recorded:</strong> 06/02/2025 04:08 PM </p>'
        f'<p><strong class="bold-light">Doc Type:</strong> {kind} </p>{refs}</div>'
        f'<li class="result-subline"><strong class="bold-light">DIRECT:</strong>TESTOWNER G{n}</li>'
        '<li class="result-subline"><strong class="bold-light">INDIRECT:</strong>TESTOWNER'
        f' E{n}</li><span class="bold-light" aria-hidden="true">Sub</span> <span'
        ' class="visually-hidden">Subdivision</span> <span>TEST SUBDIVISION</span>'
        ' <span class="visually-hidden">Lot</span> <span>1</span></table>'
    )


def test_helion_search_agrees_then_pages_by_500() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        path = urlsplit(url).path
        if path.endswith("/Disclaimer"):
            return 200, HEL_DISCLAIMER
        if path.endswith("/NextResults"):
            assert (form["SearchId"], form["Start"], form["NumberToShow"]) == ("77", "1", "500")
            return 200, "60 Results Found" + "".join(_hel_block(n) for n in range(60))
        if method == "POST":
            return 200, (
                "60 Results Found Displaying results 1 - 50"
                + "".join(_hel_block(n) for n in range(50))
                + HEL_MORE
            )
        return 200, HEL_HOME

    a, site = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="OR",
                       county_fips="41053")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (60, 60, 2, None)
    agreed = [f for m, u, f in site.calls if m == "POST" and u.endswith("/Disclaimer")]
    assert agreed == [{"__RequestVerificationToken": "tok", "ReturnUrl": "/DigitalResearchRoom/",
                       "Agreed": "True"}]  # fmt: skip
    search = [
        f for m, u, f in site.calls if m == "POST" and u == "https://x.test/DigitalResearchRoom/"
    ]
    assert search[0]["Criteria.Filter.RecordingDateStart"] == "06/02/2025"
    assert search[0]["Criteria.Filter.RecordingDateEnd"] == "06/02/2025"
    assert "Criteria.Filter.LastName" not in search[0]
    d = found.docs[0]
    assert (d["number"], d["filed"], d["code"]) == ("2025-004000", "06/02/2025", "DOT")
    assert d["grantors"] == ["TESTOWNER G0"] and d["grantees"] == ["TESTOWNER E0"]
    assert d["legal"] == ["Subdivision TEST SUBDIVISION Lot 1"]


def test_helion_reads_the_name_only_layout_and_a_site_without_disclaimer() -> None:
    block = (
        '<div class="table search-result"><a class="recording-link" href="#">2025-005119</a>'
        '<span class="bold-light">Date Recorded:</span> 06/02/2025 03:50 PM'
        '<span class="bold-light">Doc Type: </span> <span>DEED OF TRUST</span>'
        '<div class="result-subline"><span class="bold-light">DIRECT:</span> TESTOWNER A </div>'
        '<div class="result-subline"><span class="bold-light">INDIRECT:</span> TESTOWNER B </div>'
        '<span class="result-subline"><span class="bold-light">Sub</span> <span>TEST'
        ' SUBDIVISION</span></span><span class="result-subline"><span class="bold-light">Sct'
        "</span> <span>21</span></span></div>"
    )

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "POST":
            return 200, "1 Results Found" + block
        return 200, HEL_HOME  # the disclaimer URL lands on the search page

    a, site = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="OR",
                       county_fips="41071")  # fmt: skip
    d = a.search(DAY).docs[0]
    assert (d["code"], d["filed"], d["grantors"], d["grantees"]) == (
        "DEED OF TRUST", "06/02/2025", ["TESTOWNER A"], ["TESTOWNER B"])  # fmt: skip
    assert d["legal"] == ["Sub TEST SUBDIVISION Sct 21"]
    assert not any(u.endswith("/Disclaimer") for m, u, _ in site.calls if m == "POST")


def test_helion_refuses_an_answer_without_a_count() -> None:
    a, _ = _adapter(hel.HelionDrr, lambda m, u, f: (200, HEL_HOME if m == "GET" else "oops"),
                    base_url=HEL_BASE, state="OR", county_fips="41053")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="no result count"):
        a.search(DAY)
    a, _ = _adapter(hel.HelionDrr, lambda m, u, f: (200, "<html></html>"), base_url=HEL_BASE,
                    state="OR", county_fips="41053")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="no recording-date form"):
        a.search(DAY)


HEL_ONE = """<h1 aria-label="Document Details for 2025 dash 339">Document Details</h1>
<strong class="recording-link label-document-number">2025-000339</strong>
<p class="bold-dark-text">Recording Date</p> <p><span>06/02/2025 10:15:06 AM</span></p>
<p class="bold-dark-text">Document Type</p> <div> <p>DOT: DEED OF TRUST</p></div>
<div><h4 class="x">DIRECT</h4> <ul> <li>TESTOWNER A</li><li>TESTOWNER A2</li></ul></div>
<div><h4 class="x">INDIRECT</h4> <ul><li>TESTOWNER &amp; B</li></ul></div>
<h3>Legal Descriptions</h3> <table><tr><th>Section</th><th>Lot</th></tr>
<tr><td>30</td><td></td></tr></table>
<h3>The following documents <i>are referenced in</i> this document</h3>
<strong class="label-reference-number recording-link" aria-label="x">2016-000288</strong>
<h3>The following documents <i>make reference to</i> this document</h3>
<strong class="label-reference-number recording-link" aria-label="x">2025-000400</strong>"""


HEL_ONE_OLD = """<h2>Document Details</h2> <label>Document Number</label>
<label class="recording-link label-document-number" style="top:1px;"> <span>2016-206170</span>
</label> <label class="x">Recording Date</label> <p class="x"> 06/02/2025 03:25:00 PM </p>
<label class="x">Document Type</label> <ul id="document-type-list"> <li>QUITCLAIM DEED</li></ul>
<div><label>DIRECT</label> <p>TESTOWNER A</p> </div>
<div><label>INDIRECT</label> <p>TESTOWNER B</p> </div>
<h4>Legal Descriptions</h4> <table class="x"><tr><th>APN#</th></tr>
<tr><td>000-001</td></tr></table>"""


def test_helion_reads_the_older_layout_of_a_document_page() -> None:
    d = hel.parse_one(HEL_ONE_OLD)
    assert d is not None
    assert (d["number"], d["filed"], d["code"]) == ("2016-206170", "06/02/2025", "QUITCLAIM DEED")
    assert (d["grantors"], d["grantees"]) == (["TESTOWNER A"], ["TESTOWNER B"])
    assert d["legal"] == ["APN# 000-001"]


def test_helion_reads_a_day_whose_only_document_opens_its_own_page() -> None:
    a, _ = _adapter(hel.HelionDrr, lambda m, u, f: (200, HEL_HOME if m == "GET" else HEL_ONE),
                    base_url=HEL_BASE, state="OR", county_fips="41053")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.read) == (1, 1)
    assert found.docs == [{
        "number": "2025-000339", "filed": "06/02/2025", "code": "DOT", "book": None,
        "page": None, "legal": ["Section 30"], "grantors": ["TESTOWNER A", "TESTOWNER A2"],
        "grantees": ["TESTOWNER & B"], "refs": ["2016-000288"]}]  # fmt: skip
    assert hel.parse_one(HEL_ONE.replace("Recording Date", "Date")) is None


HEL_ONE_TITLES = """<h1>Document Details</h1>
<strong class="recording-link label-document-number">2025-000340</strong>
<p class="x">Recording Date</p> <p><span>06/02/2025 10:15:06 AM</span></p>
<p class="x">Document Types</p> </div> <div class="y"> <ul id="document-type-list">
<li>AFFIDAVIT</li> <li>DOT: DEED OF TRUST</li> </ul></div>
<h2>Title 1</h2><div><h4 class="x">DIRECT</h4> <ul><li>TESTOWNER A</li></ul></div>
<div><h4 class="x">INDIRECT</h4> <ul><li>TESTOWNER B</li></ul></div>
<h3>Legal Descriptions</h3> <table><tr><th>Lot</th></tr><tr><td>3</td></tr></table>
<h3>The following documents <i>are referenced in</i> this document</h3>
<strong class="label-reference-number recording-link">2012-000030</strong>
<h3>There are no documents that <i>make reference to</i> this document</h3>
<h2>Title 2</h2><div><h4 class="x">DIRECT</h4> <ul><li>TESTOWNER A</li></ul></div>
<div><h4 class="x">INDIRECT</h4> <ul><li>TESTOWNER C</li></ul></div>
<h3>Legal Descriptions</h3> <table><tr><th>Lot</th></tr><tr><td>3</td></tr></table>
<h3>The following documents <i>are referenced in</i> this document</h3>
<strong class="label-reference-number recording-link">2012-000031</strong>
<h3>There are no documents that <i>make reference to</i> this document</h3>"""


def test_helion_reads_a_document_page_with_several_titles() -> None:
    d = hel.parse_one(HEL_ONE_TITLES)
    assert d == {
        "number": "2025-000340", "filed": "06/02/2025", "code": "AFFIDAVIT", "book": None,
        "page": None, "legal": ["Lot 3"], "grantors": ["TESTOWNER A"],
        "grantees": ["TESTOWNER B", "TESTOWNER C"],
        "refs": ["2012-000030", "2012-000031"]}  # fmt: skip
    first_typed = hel.parse_one(HEL_ONE_TITLES, typed=frozenset({"DOT"}))
    assert first_typed is not None and first_typed["code"] == "DOT"


def test_a_refused_search_is_asked_again_in_a_new_session_then_stands() -> None:
    answers = iter(["oops", "<p>No matching results found</p>"])
    waits: list[float] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, (HEL_HOME if method == "GET" else next(answers, "oops"))

    a, _ = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="OR",
                    county_fips="41053")  # fmt: skip
    a.client.sleep = waits.append
    params = FetchRequest({"day": DAY.isoformat()})
    assert json.loads(a.fetch(params).content)["total"] == 0
    assert waits.count(di.RETRY_WAITS_S[0]) == 1
    with pytest.raises(di.SearchRefused):
        a.fetch(params)
    assert waits.count(di.RETRY_WAITS_S[1]) == 1


def test_only_a_refusal_or_a_server_fault_may_be_skipped() -> None:
    a, _ = _adapter(hel.HelionDrr, lambda m, u, f: (200, ""), base_url=HEL_BASE, state="OR",
                    county_fips="41053")  # fmt: skip
    at = datetime(2026, 12, 22, tzinfo=UTC)
    with pytest.raises(di.ServerFault):
        a.page("https://x.test", Response("https://x.test", 500, b"", "text/html", at))
    with pytest.raises(RuntimeError, match="HTTP 403") as stop:
        a.page("https://x.test", Response("https://x.test", 403, b"", "text/html", at))
    assert not isinstance(stop.value, a.skip_errors)
    assert not issubclass(di.ChallengeError, a.skip_errors)


def test_cited_documents_become_instrument_refs_where_the_type_has_a_ref() -> None:
    codes = {**CODES, "DR": CodeSpec("RELEASE", "other", "other", "releases", "DR")}
    a, _ = _adapter(hel.HelionDrr, lambda m, u, f: (200, ""), codes=codes, state="OR",
                    county_fips="41053", base_url=HEL_BASE)  # fmt: skip
    rel = dict(_doc("2025-004001", "DR", ["TESTOWNER A"], ["TESTOWNER B"]),
               refs=["2023-009317", "2023-009317", "2025-004001"])  # fmt: skip
    dot = dict(_doc("2025-004002", "D/T", ["TESTOWNER A"], ["TESTOWNER B"]), refs=["2020-1"])
    refs = _of(_norm(a, _body([rel, dot])), "instrument_ref")
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in refs] == [
        ("nc.testcounty.recorder_index:2025-004001",
         "nc.testcounty.recorder_index:2023-009317", "releases")]  # fmt: skip


def test_helion_reads_month_windows_then_days() -> None:
    dates: list[tuple[str, str]] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "POST":
            dates.append((form["Criteria.Filter.RecordingDateStart"],
                          form["Criteria.Filter.RecordingDateEnd"]))  # fmt: skip
            return 200, "1 Results Found" + _hel_block(1)  # recorded 06/02/2025
        return 200, HEL_HOME

    a, _ = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="OR", county_fips="41053",
                    first_day=date(2025, 5, 20), months_through=date(2025, 6, 30))  # fmt: skip
    parts = [dict(p) for p in a.partitions()]
    assert parts[:3] == [{"day": "2025-05-20", "to": "2025-05-31"},
                         {"day": "2025-06-01", "to": "2025-06-30"},
                         {"day": "2025-07-01"}]  # fmt: skip
    body = json.loads(a.fetch(FetchRequest(parts[1])).content)
    assert dates == [("06/01/2025", "06/30/2025")]
    assert (body["day"], body["to"], len(body["docs"])) == ("2025-06-01", "2025-06-30", 1)
    with pytest.raises(di.SearchRefused, match="outside"):  # a filing outside the window asked
        a.fetch(FetchRequest(parts[0]))


def test_month_windows_end_on_a_month_end() -> None:
    assert di.month_end(date(2024, 2, 29), "x") == date(2024, 2, 29)
    with pytest.raises(ValueError, match="month"):
        di.month_end(date(2025, 2, 27), "x")


def test_names_on_both_sides_split_by_the_creditor() -> None:
    irs, tax, who = "IRS", "NEVADA STATE OF", "TESTOWNER A"
    assert di.split_by_creditor("us_government", [irs, who], [who, irs]) == ([who], [irs])
    assert di.split_by_creditor("nevada_state", [tax, who], [who, tax]) == ([who], [tax])
    assert di.split_by_creditor("us_government", [irs], [who]) is None  # one side each
    assert di.split_by_creditor("us_government", [irs], [irs]) is None  # nobody else named
    assert di.split_by_creditor("nevada_state", ["NEVADA GOLD LLC"], ["NEVADA GOLD LLC"]) is None

    a, _ = _adapter(hel.HelionDrr, lambda *_: (200, ""), names_on_both_sides=True)
    doc = {"number": "1", "filed": "06/02/2025", "code": "FTL", "book": None, "page": None,
           "legal": [], "grantors": [irs, who], "grantees": [irs, who], "refs": []}  # fmt: skip
    out = _norm(a, _body([doc]))
    names = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    roles = {(names[r["party_id"]], r["role"]) for t, r in out if t == "instrument_party"}
    assert roles == {(who, "debtor"), (irs, "creditor")}


def test_helion_reads_an_empty_day() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, (HEL_HOME if method == "GET" else "<p>No matching results found</p>")

    a, _ = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="OR", county_fips="41069")
    found = a.search(DAY)
    assert (found.total, found.read, found.docs) == (0, 0, [])


HEL_DETAIL = (
    "<h1>Document Details</h1>"
    '<strong class="recording-link label-document-number">2019-000123</strong>'
    '<div class="row"><div class="col"><p class="font-size-h5 bold-dark-text line-h">'
    'Recording Date</p></div><div class="col"><p><span>02/17/2019 12:00:00 AM</span></p></div>'
    '<div class="row"><div class="col"><p class="font-size-h5 bold-dark-text line-h">'
    'Document Type</p></div><div class="col"><p>LIS PENDENS</p></div>'
    '<h4 class="header-h5 bold-dark-text">GRANTOR</h4><ul class="list-unstyled">'
    "<li>TESTOWNER A</li><li>TESTOWNER B</li></ul>"
    '<h4 class="header-h5 bold-dark-text">GRANTEE</h4><ul class="list-unstyled">'
    "<li>TESTOWNER C</li></ul>"
    '<h3 class="header-h4">Legal Descriptions</h3><table class="table-condensed"><thead><tr>'
    "<th>Section</th><th>Township</th><th>Range</th></tr></thead><tbody><tr><td>01</td>"
    "<td>39</td><td>03E</td></tr></tbody></table>"
)


def test_helion_reads_a_day_with_one_document_as_its_detail_page() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, (HEL_HOME if method == "GET" else HEL_DETAIL)

    a, _ = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="WA", county_fips="53073")
    found = a.search(DAY)
    assert (found.total, found.read) == (1, 1)
    doc = found.docs[0]
    assert (doc["number"], doc["filed"]) == ("2019-000123", "02/17/2019")
    assert doc["code"] == "LIS PENDENS"
    assert (doc["grantors"], doc["grantees"]) == (["TESTOWNER A", "TESTOWNER B"], ["TESTOWNER C"])
    assert doc["legal"] == ["Section 01 Township 39 Range 03E"]
    assert hel.parse_one("<p>oops</p>") is None


# --- Computer Arts --------------------------------------------------------------------------

CA_BASE = "https://rec.test/"


def _ca_row(n: int, kind: str, desc: str = "LOT 1 TEST SUBDIVISION") -> str:
    return (f"<tr><td>{n}</td><td>06/02/2025</td><td>1</td><td>TESTOWNER SUBMITTER</td><td>"
            f"</td><td>{kind}</td><td>{desc}</td></tr>")  # fmt: skip


def _ca_day(rows: list[str]) -> str:
    body = "".join(rows) or (
        '<tr><td colspan="6"> No records were found for the search critera: </td></tr>'
    )
    return f"<table><thead><tr><th>Instrument#</th></tr></thead><tbody>{body}</tbody></table>"


def _ca_detail(n: int, kind: str, desc: str, names: list[tuple[str, str]]) -> str:
    rows = "".join(f"<tr><td>{name}</td><td>{side}</td></tr>" for name, side in names)
    return (f'<input id="INNUMB" name="INNUMB" readonly="readonly" type="text" value="{n}" />'
            f'<textarea id="FullType" name="FullType"> 310 {kind} </textarea>'
            f'<textarea id="INDES1" name="INDES1" rows="2"> {desc} </textarea>'
            '<input id="FullSection" name="FullSection" type="text" value=" / / / " />'
            "<h3>Grantors / Grantees</h3><table><thead><tr><th>Name</th><th>Type</th></tr>"
            f"</thead><tbody>{rows}</tbody></table>")  # fmt: skip


def test_computer_arts_searches_the_day_then_reads_each_kept_document() -> None:
    details = {
        "101": _ca_detail(101, "D/T", "LOT 1 TEST SUBDIVISION",
                          [("TESTOWNER ANNE", "R - Grantor"), ("TESTOWNER BANK", "E - Grantee"),
                           ("TESTOWNER NOTARY", "N - Notary")]),
        "102": _ca_detail(102, "DEED", "RELEASE OF #000099 / #000098",
                          [("TESTOWNER BOB", "R - Grantor"), ("TESTOWNER CAROL", "E - Grantee")]),
    }  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if "/Home/InstDetails/" in url:
            return 200, details[url.rsplit("/", 1)[1]]
        assert form["FromDate"] == form["ToDate"] == "2025-06-02" and "NameSearch=&" in url
        return 200, _ca_day([_ca_row(101, "D/T"), _ca_row(102, "DEED", "X"),
                             _ca_row(103, "MARR")])  # fmt: skip

    a, site = _adapter(ca.ComputerArts, handler, base_url=CA_BASE, state="ID",
                       county_fips="16087")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.unit, found.read, found.cap) == (3, "documents", 3, ca.CAP)
    assert [d["number"] for d in found.docs] == ["101", "102"]  # the excluded type is not read
    assert not any(u.endswith("/103") for _m, u, _f in site.calls)
    first, second = found.docs
    assert (first["grantors"], first["grantees"], first["unsided"]) == (
        ["TESTOWNER ANNE"],
        ["TESTOWNER BANK"],
        1,
    )
    assert first["legal"] == ["LOT 1 TEST SUBDIVISION"] and first["refs"] == []
    assert second["refs"] == ["000099", "000098"]
    assert (second["book"], second["page"]) == (None, None)


def test_computer_arts_reads_an_empty_day_and_refuses_other_answers() -> None:
    a, _ = _adapter(ca.ComputerArts, lambda m, u, f: (200, _ca_day([])), base_url=CA_BASE,
                    state="ID", county_fips="16087")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.docs) == (0, [])
    b, _ = _adapter(ca.ComputerArts, lambda m, u, f: (200, "<p>Server Error</p>"),
                    base_url=CA_BASE, state="ID", county_fips="16087")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="not a results page"):
        b.search(DAY)

    def no_detail(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, ("<p>nothing</p>" if "InstDetails" in url else _ca_day([_ca_row(5, "DEED")]))

    c, _ = _adapter(ca.ComputerArts, no_detail, base_url=CA_BASE, state="ID",
                    county_fips="16087")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="no detail page for 5"):
        c.search(DAY)


def test_computer_arts_keeps_a_blank_index_entry_as_a_data_issue() -> None:
    """A row with no type, no description and no document page does not stop the day."""

    def handler(method: str, url: str, form: Any) -> tuple[int, str]:
        return 200, ("<p>nothing</p>" if "InstDetails" in url else _ca_day([_ca_row(5, "", "")]))

    a, _ = _adapter(ca.ComputerArts, handler, base_url=CA_BASE, state="ID",
                    county_fips="16087")  # fmt: skip
    found = a.search(DAY)
    assert (found.total, found.read) == (1, 1)
    rows = list(a.normalize(a.fetch(FetchRequest({"day": DAY.isoformat()}))))
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "missing_doc_type_or_recorded_date"
    ]
    assert not [r for r in rows if r.table == "instrument"]


# --- BIS name-pick (Forsyth) ----------------------------------------------------------------

BNP_BASE = "https://deeds.test/"


def _bnp_pick(picks: list[tuple[int, int]]) -> str:
    boxes = "".join(f"<input type = 'checkbox' value = '{e}' name = 'entityID[{e}]' id='{e}' "
                    f"onchange=\"updateRecCount('{n}','{e}')\">" for e, n in picks)  # fmt: skip
    return (f"<script>var totalReturned = '{sum(n for _, n in picks)}';</script>"
            f"<p>{len(picks)} Names Found / &nbsp;Records Found</p><form name='frm'>{boxes}"
            "</form>")  # fmt: skip


def _bnp_group(name: str, side: str, rows: list[tuple[int, str, str]]) -> str:
    out = (f"<tr><td colspan = 7 bgcolor = '#CCCCCC'>\n <b>{name} ({side}) </b></td></tr>"
           "<tr><td width = '10%'><b>Date</td></tr>")  # fmt: skip
    for n, kind, ref in rows:
        cite = f'<a href="forsythDetailScreen.php?inst_num={ref}">RE 1 2</a>' if ref else " &nbsp;"
        out += (f'<tr bgcolor="#FFFFFF">\n<td>\n<a href="forsythDetailScreen.php?inst_num={n}">'
                f"\n06/02/2025</a></td><td>RE-003866-002557 &nbsp;</td><td>{kind} &nbsp;</td>"
                f"<td>LOT 1 TEST SUBDIVISION &nbsp;</td><td>TESTOWNER OTHER &nbsp;</td>"
                f"<td>{cite}</td><td>Img</td></tr>")  # fmt: skip
    return out


def test_bis_namepick_batches_stay_under_the_display_cap() -> None:
    assert bnp.batches([("1", 1500), ("2", 400), ("3", 200), ("4", 2500), ("5", 1)]) == [
        ["1", "2"],
        ["3"],
        ["4"],
        ["5"],
    ]


def test_bis_namepick_picks_every_name_then_merges_the_listing() -> None:
    listing = (_bnp_group("TESTOWNER ANNE", "Grantor", [(2025000001, "DEED OF TRUST", 0)])
               + _bnp_group("TESTOWNER BANK", "Grantee", [(2025000001, "DEED OF TRUST", 0)])
               + _bnp_group("TESTOWNER BOB", "Grantor", [(2025000002, "SATISFACTION",
                                                          2006005415)]))  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("testNameSearch.php?Accept=Accept"):
            return 200, "<form></form>"
        if url.endswith("testNamePick.php"):
            assert form["start_date"] == form["end_date"] == "06/02/2025"
            assert form["last_name"] == "" and form["instType[ALL]"] == "ALL"
            return 200, _bnp_pick([(11, 1), (12, 1), (13, 1)])
        assert url.endswith("testNameDisplay.php")
        assert sorted(k for k in form if k.startswith("entityID")) == [
            "entityID[11]",
            "entityID[12]",
            "entityID[13]",
        ]
        return 200, f"<table>{listing}</table>"

    a, _ = _adapter(bnp.BisNamePick, handler, base_url=BNP_BASE)
    found = a.search(DAY)
    assert (found.total, found.unit, found.read, found.pages) == (3, "party rows", 3, 1)
    first, second = found.docs
    assert first["number"] == "2025000001" and first["code"] == "DEED OF TRUST"
    assert (first["grantors"], first["grantees"]) == (["TESTOWNER ANNE"], ["TESTOWNER BANK"])
    assert (first["book"], first["page"], first["refs"]) == ("3866", "2557", [])
    assert second["refs"] == ["2006005415"] and second["grantees"] == []


def test_bis_namepick_refuses_missing_counts_and_short_listings() -> None:
    a, _ = _adapter(bnp.BisNamePick, lambda m, u, f: (200, "<p>Error</p>"), base_url=BNP_BASE)
    with pytest.raises(di.SearchRefused, match="no name count"):
        a.search(DAY)

    def short(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("NamePick.php"):
            return 200, _bnp_pick([(11, 2)])
        return 200, _bnp_group("TESTOWNER ANNE", "Grantor", [(1, "DEED", 0)])

    b, _ = _adapter(bnp.BisNamePick, short, base_url=BNP_BASE)
    with pytest.raises(di.SearchRefused, match="1 records read, the site counts 2"):
        b.search(DAY)


def test_bis_namepick_keeps_an_over_read_day_that_merges_away() -> None:
    # The name list counts the day's party rows; the detail listing can repeat a party line
    # (seen on Forsyth 2024-03-13), so more rows are read than counted. An over-read is kept, not
    # refused: merge_party_rows keys on the instrument number and drops the repeat, so the extra
    # row cannot add or change a stored document. Only an under-read (missing data) is refused.
    anne = _bnp_group(
        "TESTOWNER ANNE",
        "Grantor",
        [(2025000001, "DEED OF TRUST", 0), (2025000001, "DEED OF TRUST", 0)],
    )
    bank = _bnp_group("TESTOWNER BANK", "Grantee", [(2025000001, "DEED OF TRUST", 0)])
    listing = anne + bank

    def over(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("testNameSearch.php?Accept=Accept"):
            return 200, "<form></form>"
        if url.endswith("testNamePick.php"):
            return 200, _bnp_pick([(11, 1), (12, 1)])  # the site counts 2 party rows
        return 200, f"<table>{listing}</table>"  # the listing yields 3 (a grantor line repeats)

    a, _ = _adapter(bnp.BisNamePick, over, base_url=BNP_BASE)
    found = a.search(DAY)
    assert (found.total, found.read) == (2, 3)  # read more than counted: an over-read, kept
    (doc,) = found.docs
    assert doc["number"] == "2025000001"
    assert doc["grantors"] == ["TESTOWNER ANNE"]  # the repeated grantor merged to one
    assert doc["grantees"] == ["TESTOWNER BANK"]


def test_bis_namepick_reads_an_empty_day_without_a_listing() -> None:
    empty = "<p>0 Names Found / &nbsp;Records Found</p><script>var totalReturned = '';</script>"

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert not url.endswith("NameDisplay.php")
        return 200, empty if url.endswith("NamePick.php") else "<form></form>"

    a, _ = _adapter(bnp.BisNamePick, handler, base_url=BNP_BASE)
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.docs) == (0, 0, 0, [])


# --- mtcounty.com Document Search (Lincoln MT) ------------------------------------------------

MTW_BASE = "https://webx.test/"
MTW_CODES = {**CODES, "SAT/MORT": CodeSpec("RELEASE", "other", "other", "releases", "SAT/MORT")}
_MTW_HEAD = (
    "<html><body><table><tr><th>Document #</th><th>Document Date</th><th>Receipt Date</th>"
    "<th>Document Type</th><th>Grantor</th><th>Grantee</th><th>Legal</th></tr>"
)
_MTW_END = '<tr><td colspan="7"><hr /></td></tr>\r\n  <!---</div>--->\r\n  </table>\r\n  '


def _mtw_row(n: int, kind: str, grantors: list[str], grantees: list[str]) -> str:
    link = f'<a href="./bmsrdl.php?customer_id=188&doc_numb={n}&func=webdoc2">{n}</td>'
    names = ["".join(f"{x}   \n" for x in side) for side in (grantors, grantees)]
    return (f'<tr><td class="docColumn">{link}<td>05-29-2025</td><td>06-02-2025</td>'
            f"<td>{kind}</td><td>{names[0]}</td><td>{names[1]}</td>"
            "<td>LOT 1 TEST SUBDIVISION\nN 40'\n</td></tr>")  # fmt: skip


def _mtw_day(rows: list[str]) -> str:
    if not rows:
        return ("<html><body><div>No records returned for this search, please click the Doc "
                "Search menu item to search again.</div></div>\r\n </table>\r\n")  # fmt: skip
    return _MTW_HEAD + "".join(rows) + _MTW_END


def _mtw_detail(n: int, refs: list[int]) -> str:
    cited = "".join(f"{r}<br>" for r in refs)
    return (f'<html><ul><li class="listDetail doc"><span>Document #</span> <span>{n}</span></li>'
            '<li class="listDetail doc"><span>Book</span> <span>410</span></li>'
            '<li class="listDetail doc"><span>Page</span> <span>337</span></li></ul>'
            '<li><span class="lableText heading">Reference from Other Document (to)</span></li>'
            f"\n  <li>{cited}  </li>"
            '<li><span class="lableText heading">Reference from Other Document (from)<span></li>'
            "<li>999999<br>TESTOWNER NOTE</li></html>")  # fmt: skip


def _mtw_adapter(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    site = FakeSite(handler)
    config = dataclasses.replace(CONFIG, platform=mtw.PLATFORM, base_url=MTW_BASE, state="MT",
                                 county_fips="30053", codes=MTW_CODES)  # fmt: skip
    cls = type("T", (mtw.MtcountyWebx,), {"source_id": config.source_id, "config": config,
                                          "customer_id": "188"})  # fmt: skip
    client = PoliteClient(min_interval_s=0, retries=0, transport=mtw.answers_as_ok(site.get),
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def test_mtcounty_webx_reads_the_day_and_details_only_for_cited_types() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert url.startswith(MTW_BASE + "bmsrdl.php?customer_id=188&")
        if form.get("func") == "webdoc2":
            return 200, _mtw_detail(int(form["doc_numb"]), [313548])
        assert (form["LDSTARTDATE"], form["LDENDDATE"]) == ("06/01/2025", "06/30/2025")
        assert form["body_include"] == "doc_search_list"
        return 500, _mtw_day([
            _mtw_row(101, "DEED", ["TESTOWNER, ANNE", "TESTOWNER, BOB"], ["TESTOWNER, CAROL"]),
            _mtw_row(102, "SAT/MORT", ["TESTOWNER BANK"], ["TESTOWNER, ANNE"]),
            _mtw_row(103, "MARR", ["TESTOWNER, DAN"], ["TESTOWNER, EVE"]),
        ])  # fmt: skip

    a, site = _mtw_adapter(handler)
    found = a.search(DAY)
    assert (found.total, found.unit, found.read, found.cap) == (3, "documents", 3, None)
    deed, sat = found.docs  # the excluded type is dropped
    assert deed["grantors"] == ["TESTOWNER, ANNE", "TESTOWNER, BOB"]
    assert deed["grantees"] == ["TESTOWNER, CAROL"] and deed["filed"] == "06/02/2025"
    assert deed["legal"] == ["LOT 1 TEST SUBDIVISION", "N 40'"]
    assert (deed["book"], deed["page"], deed["refs"]) == (None, None, [])
    assert (sat["book"], sat["page"], sat["refs"]) == ("410", "337", ["313548"])
    read = [f.get("doc_numb") for _m, _u, f in site.calls if f.get("func") == "webdoc2"]
    assert read == ["102"]  # only the type with a ref is opened
    assert a.search_url == MTW_BASE + "bmsrdl.php?customer_id=188"


def test_mtcounty_webx_asks_a_month_once_and_checks_it() -> None:
    def asked(site: FakeSite) -> list[str]:
        return [f["LDSTARTDATE"] for _m, _u, f in site.calls if "LDSTARTDATE" in f]

    other = _mtw_row(9, "DEED", ["TESTOWNER, A"], ["TESTOWNER, B"])
    june = [_mtw_row(5, "DEED", ["TESTOWNER, A"], ["TESTOWNER, B"]),
            other.replace("06-02-2025", "06-04-2025")]  # fmt: skip
    a, site = _mtw_adapter(lambda m, u, f: (500, _mtw_day(june)))
    days = [a.search(date(2025, 6, d)) for d in (2, 3, 4)]
    assert [[d["number"] for d in x.docs] for x in days] == [["5"], [], ["9"]]
    assert ([x.total for x in days], asked(site)) == ([1, 0, 1], ["06/01/2025"])
    a.search(date(2025, 7, 1))  # another month is another list, and June's rows do not fit it
    assert asked(site)[1:] == ["07/01/2025", "07/01/2025"]
    # A month that answers no records may have met the site's hidden cap: ask each day.
    b, site = _mtw_adapter(
        lambda m, u, f: (500, _mtw_day(june[:1] if f["LDSTARTDATE"] == f["LDENDDATE"] else []))
    )
    assert [d["number"] for d in b.search(DAY).docs] == ["5"]
    assert asked(site) == ["06/01/2025", "06/02/2025"]


def test_mtcounty_webx_reads_an_empty_day_and_refuses_cut_or_other_answers() -> None:
    a, _ = _mtw_adapter(lambda m, u, f: (500, _mtw_day([])))
    assert (a.search(DAY).total, a.search(DAY).docs) == (0, [])
    whole = _mtw_day([_mtw_row(5, "DEED", ["TESTOWNER, A"], ["TESTOWNER, B"])])
    b, _ = _mtw_adapter(lambda m, u, f: (500, whole[: len(whole) // 2]))
    with pytest.raises(RuntimeError, match="HTTP 500"):  # a cut page stays a server error
        b.search(DAY)
    c, _ = _mtw_adapter(lambda m, u, f: (200, "<html><p>Search</p></html>"))
    with pytest.raises(di.SearchRefused, match="not a results page"):
        c.search(DAY)

    def no_detail(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if form.get("func") == "webdoc2":
            return 200, "<html><p>nothing</p></html>"
        return 500, _mtw_day([_mtw_row(7, "SAT/MORT", ["TESTOWNER BANK"], ["TESTOWNER, A"])])

    d, _ = _mtw_adapter(no_detail)
    with pytest.raises(di.SearchRefused, match="no detail page for 7"):
        d.search(DAY)


def test_mtcounty_webx_says_which_kind_of_page_it_refused() -> None:
    lines = set()
    for page, said in (
        (" ", "empty"),
        ('<form><input type="text" name="LDSTARTDATE" value=""></form>', "the search form"),
        ("<table><tr><th>Doc No</th></tr></table>", "other columns"),
        ("<p>Closed</p>", "13 characters of something else"),
    ):
        with pytest.raises(di.SearchRefused, match=f"not a results page: it is .*{said}") as e:
            mtw.not_results(page, "the answer to 2025-06-01 is not a results page")
        lines.add(e.traceback[-1].lineno)
    assert len(lines) == 4  # a build's public log shows only the line that failed


def test_mtcounty_webx_passes_only_whole_answers_as_ok() -> None:
    whole = _mtw_day([_mtw_row(5, "DEED", ["TESTOWNER, A"], ["TESTOWNER, B"])])
    assert mtw.is_answer(whole.encode()) and mtw.is_answer(_mtw_day([]).encode())
    assert not mtw.is_answer(whole[:-40].encode())
    assert not mtw.is_answer(b"<html><h1>Internal Server Error</h1></html>")
    wrapped = mtw.answers_as_ok(lambda u, h, t: (500, b"<h1>Internal Server Error</h1>", "x"))
    assert wrapped("https://webx.test/", {}, 1.0)[0] == 500


def test_helion_reads_grantor_labels_and_pages_with_the_form_that_has_start() -> None:
    update_view = (  # Whatcom WA: a view-switch form with SearchId comes before the pager
        '<form action="/RecordingSearch/UpdateSearchView" method="post">'
        + HEL_ANTIFORGERY
        + '<input type="hidden" value="77" name="SearchId" />'
        '<input type="hidden" value="Name" name="ViewType" /></form>'
    )

    def block(n: int) -> str:
        return (
            _hel_block(n, "DEED")
            .replace("DIRECT:", "GRANTOR:", 1)
            .replace("INDIRECT:", "GRANTEE:", 1)
        )

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        path = urlsplit(url).path
        if path.endswith("/NextResults"):
            assert (form["SearchId"], form["Start"], form["NumberToShow"]) == ("77", "1", "500")
            return 200, "60 Results Found" + "".join(block(n) for n in range(60))
        if path.endswith("/UpdateSearchView"):
            raise AssertionError("paged with the view-switch form")
        if method == "POST":
            return 200, (
                "60 Results Found" + update_view + "".join(block(n) for n in range(50)) + HEL_MORE
            )
        return 200, HEL_HOME

    a, _ = _adapter(hel.HelionDrr, handler, base_url=HEL_BASE, state="WA", county_fips="53073")
    found = a.search(DAY)
    assert (found.total, found.read, found.pages) == (60, 60, 2)
    d = found.docs[0]
    assert d["grantors"] == ["TESTOWNER G0"] and d["grantees"] == ["TESTOWNER E0"]


# --- BIS The Lookup, Tennessee form ---------------------------------------------------------

BD_BASE = "https://search.test/search/"


def _bd_menu(codes: list[str]) -> str:
    cats = '<input type="checkbox" name="instType[ALL]" value="ALL" checked="checked"/>'
    cats += '<input type="checkbox" name="instType[$k][WD]" value="WD"\n id="WD" checked/>'
    types = "".join(f'<input type="checkbox" name="instDocType[$k][{c}]" value="{c}"/> {c}'
                    for c in codes)  # fmt: skip
    return ('<html><form method="post" target="content_frame" action="content.php?random=42" '
            f'id="davidson_form" name="davidson_form">{cats}{types}</form></html>')  # fmt: skip


def _bd_row(n: int, code: str, refs: tuple[str, ...] = ()) -> str:
    cell = f'<td id="{n}" onclick="loadDetailsScreen(\'{n}\');">'
    xref = "".join(f"<a href='javascript: x(\"{r}\")'>{r}-TD</a><br/>" for r in refs)
    return (f'<tr id="{n}" class="row">{cell}{n}</td>{cell}2025/06/02</td>'
            f"{cell}TESTOWNER ANNE<br/><br/>TESTOWNER BOB<br/><br/></td>"
            f"{cell}TESTOWNER BANK<br/><br/></td>{cell}{code.lower()}</td>"
            f"{cell}LOT 1 TEST SUBDIVISION<br/>SEC 2<br/><br/></td>"
            f"<td>{xref}<a href='javascript: x(\"{n}\")'>{n}-{code}</a></td>"
            f"<td>100.00</td><td>TIFF</td></tr>")  # fmt: skip


def _bd_answer(rows: list[str]) -> str:
    head = '<tr id="showHideChecks"><td><input type="checkbox"/></td></tr>'
    empty = "" if rows else "No results found."
    return (
        f'<html><div id="content_container" class="content_container">{empty}'
        f'<table id="results">{head}{"".join(rows)}</table></div>{_bd_menu([])}</html>'
    )


def _bd_adapter(handler: Handler, codes: list[str]) -> tuple[di.DayIndexAdapter, FakeSite]:
    def site(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url == BD_BASE:
            return 200, '<html><iframe src="content.php?state=tn&county=testcounty"></html>'
        if method == "GET":
            assert url == BD_BASE + "content.php?state=tn&county=testcounty"
            return 200, _bd_menu(codes)
        assert url == BD_BASE + "content.php?random=42"
        return handler(method, url, form)

    fake = FakeSite(site)
    config = dataclasses.replace(CONFIG, platform=bd.PLATFORM, base_url=BD_BASE, state="TN",
                                 county_fips="47157")  # fmt: skip
    cls = type("T", (bd.BisDavidson,), {"source_id": config.source_id, "config": config,
                                        "county_key": "testcounty"})  # fmt: skip
    client = PoliteClient(min_interval_s=0, retries=0, transport=fake.get,
                          post_transport=fake.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), fake


def test_bis_davidson_reads_the_day_with_every_category() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert form["start_date"] == form["end_date"] == "06/02/2025"
        assert form["searchType"] == "davidson" and form["InstGroupSelect"] == "DocType"
        assert form["instType[ALL]"] == "ALL" and form["instType[$k][WD]"] == "WD"
        assert form["instDocType[ALL]"] == "ALL" and form["instDocType[$k][D/T]"] == "D/T"
        assert form["both_last_name"] == "" and "grantor_last_name" in form
        return 200, _bd_answer([_bd_row(25000001, "D/T", ("25000001", "24999999")),
                                _bd_row(25000002, "DEED")])  # fmt: skip

    a, _ = _bd_adapter(handler, ["D/T", "DEED", "MARR"])
    found = a.search(DAY)
    assert (found.total, found.unit, found.read, found.cap, found.pages) == (
        2, "documents", 2, None, 1)  # fmt: skip
    dot, deed = found.docs
    assert (dot["number"], dot["filed"], dot["code"]) == ("25000001", "06/02/2025", "D/T")
    assert dot["grantors"] == ["TESTOWNER ANNE", "TESTOWNER BOB"]
    assert dot["grantees"] == ["TESTOWNER BANK"]
    assert dot["legal"] == ["LOT 1 TEST SUBDIVISION", "SEC 2"]
    assert dot["refs"] == ["24999999"] and deed["refs"] == []  # its own number is not a ref
    assert (dot["book"], dot["page"]) == (None, None)


def test_bis_davidson_splits_a_capped_day_by_halves_of_the_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bd, "ANSWER_CAP", 2)
    rows = {"A": [1], "B": [2, 3], "C": [4, 5], "MARR": [6]}
    asked: list[tuple[str, ...]] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        types = tuple(
            k[len("instDocType[$k][") : -1] for k in form if k.startswith("instDocType[$k]")
        )
        if "instDocType[ALL]" not in form:
            asked.append(types)
        numbers = sorted(n for t in types for n in rows[t])
        return 200, _bd_answer([_bd_row(n, "D/T") for n in numbers[:2]])

    a, _ = _bd_adapter(handler, ["A", "B", "C", "MARR"])
    found = a.search(DAY)
    # The whole list is cut at 2: its halves (the excluded type left out) are searched, and
    # the half that is cut again is split down to single types; C alone still reaches 2.
    assert asked == [("A",), ("B", "C"), ("B",), ("C",)]
    assert sorted(int(d["number"]) for d in found.docs) == [1, 2, 3, 4, 5]
    assert (found.total, found.cap, found.pages) == (5, 2, 5)
    first, _ = _bd_adapter(handler, ["A", "B", "C", "MARR"])
    assert first.search(DAY, all_pages=False).pages == 1  # fixtures read one answer


def test_bis_davidson_reads_an_empty_day_and_refuses_other_pages() -> None:
    a, _ = _bd_adapter(lambda m, u, f: (200, _bd_answer([])), ["D/T"])
    found = a.search(DAY)
    assert (found.total, found.docs, found.cap) == (0, [], None)
    b, _ = _bd_adapter(lambda m, u, f: (200, "<html><p>Search</p></html>"), ["D/T"])
    with pytest.raises(di.SearchRefused, match="not a results page"):
        b.search(DAY)
    c, _ = _bd_adapter(lambda m, u, f: (200, _bd_answer([]).replace("No results found.", "")),
                       ["D/T"])  # fmt: skip
    with pytest.raises(di.SearchRefused, match="not a results page"):
        c.search(DAY)
    d, _ = _bd_adapter(lambda m, u, f: (200, ""), [])
    with pytest.raises(di.SearchRefused, match="no type form"):
        d.search(DAY)


def test_bis_davidson_config_needs_a_county_key(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _raw(platform=bd.PLATFORM, state="TN", county_fips="47157", county_key="Shelby 1")
    monkeypatch.setattr(bd, "platform_configs", lambda _p: [raw])
    with pytest.raises(ValueError, match="county_key must be a-z"):
        bd.bis_davidson_adapters()
    raw["county_key"] = "shelby"
    (cls,) = bd.bis_davidson_adapters()
    assert cls.county_key == "shelby"  # type: ignore[attr-defined]


def test_tennessee_state_is_the_creditor_on_a_state_tax_lien() -> None:
    spec = CodeSpec("TAX_LIEN_STATE", "other", "other", None, "TNTX")
    roles = di.side_roles("tennessee_state", spec, ["TESTOWNER ANNE"],
                          ["TENNESSEE DEPARTMENT OF REVENUE"])  # fmt: skip
    assert roles == ("debtor", "creditor")
    assert di.side_roles("tennessee_state", spec, ["TESTOWNER ANNE"], ["TESTOWNER BANK"]) == (
        "other", "other")  # fmt: skip


def _mr_row(
    n: int, code: str, page: int, cites: tuple[tuple[str, int], ...] = ()
) -> dict[str, Any]:
    related = [{"Book": "MICRO", "Volume": b, "Page": str(p), "Link": f"ByBookPage?bkpg={b}|{p}"}
               for b, p in cites]  # fmt: skip
    related.append({"Book": None, "Volume": None, "Page": None, "Link": "ByBookPage?bkpg=|"})
    return {"DocumentTitle": str(n), "DocumentNumber": None, "DateFiled": "2025-06-02",
            "DateFiledDT": "2025-06-02T09:00:00", "DocumentType": code, "BookType": "MICRO",
            "Book": "1112", "Page": str(page), "Grantor": "TESTOWNER ANNE|TESTOWNER BOB",
            "Grantee": "TESTOWNER BANK", "DocumentLegalSummary": "LOT 1 TEST SUBDIVISION|SEC 2",
            "LegalRemarks": "", "Parcel": "", "RelatedDocuments": related,
            "RelatedDocumentNumbers": "", "Error": None}  # fmt: skip


CCS_BASE = "http://search.test/surryncnwpub/"
CCS_SERVICE = CCS_BASE + "SearchService.asp?"


def _ccs_count(rows: int, docs: int) -> str:
    return (f"<SearchResponse><recordcount>{rows}</recordcount><primarySortField>DATE"
            f"</primarySortField><doccount>{docs}</doccount></SearchResponse>")  # fmt: skip


def _ccs_row(n: int, code: str, page: int, grantor: tuple[str, str], grantee: tuple[str, str],
             cite: tuple[str, str, str] = ("", "", "")) -> str:  # fmt: skip
    rki, rbk, rpg = cite
    return (f"<r><sn>1</sn><ed>0</ed><im>I</im><da>06/02/2025</da><tm>08:24:00</tm>"
            f"<or><![CDATA[{grantor[0]}]]></or><or1><![CDATA[{grantor[1]}]]></or1><or2></or2>"
            f"<orc>I</orc><ee><![CDATA[{grantee[0]}]]></ee><ee1><![CDATA[{grantee[1]}]]></ee1>"
            f"<eec>F</eec><ki><![CDATA[{code}]]></ki><bk><![CDATA[1934]]></bk>"
            f"<pg><![CDATA[{page}]]></pg><de><![CDATA[LOT 1 TEST SUBDIVISION]]></de>"
            f"<dn><![CDATA[{n}]]></dn><rki><![CDATA[{rki}]]></rki><rbk><![CDATA[{rbk}]]></rbk>"
            f"<rpg><![CDATA[{rpg}]]></rpg><mo>$0.00</mo><it>1</it><ad>0</ad>"
            f"<pk>1-{n}</pk></r>")  # fmt: skip


def _ccs_page(rows: list[str]) -> str:
    return "<GetPageResponse><PageResults>" + "".join(rows) + "</PageResults></GetPageResponse>"


def _ccs_adapter(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    codes = {**CODES, "CAN": CodeSpec("RELEASE", "other", "other", "releases", "CAN"),
             "PLAT": CodeSpec("OTHER", "other", "other", None, "PLAT")}  # fmt: skip
    a, site = _adapter(ccs.CcsAsp, handler, platform=ccs.PLATFORM, base_url=CCS_BASE,
                       codes=codes)  # fmt: skip
    type(a).book_codes = {"PLAT": "PB"}
    return a, site


def test_ccs_merges_pair_rows_into_documents_keyed_by_book_and_page() -> None:
    bank = ("TESTOWNER BANK", "")
    rows = [
        _ccs_row(724990, "D/T", 990, ("TESTOWNER", "ANNE"), bank),
        _ccs_row(724990, "D/T", 990, ("TESTOWNER", "BOB"), bank),
        _ccs_row(724991, "CAN", 995, ("TESTOWNER", "ANNE"), bank, ("RBK", "1894", "0458")),
        _ccs_row(724991, "CAN", 995, ("TESTOWNER", "ANNE"), ("TESTOWNER TRUSTEE", ""),
                 ("RBK", "1934", "995")),
        _ccs_row(724992, "PLAT", 118, ("TESTOWNER", "ANNE"), ("TESTOWNER", "ANNE")),
    ]  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert method == "GET" and url.startswith(CCS_SERVICE)
        if form["cmd"] == "search":
            assert (form["fromdate"], form["todate"]) == ("06/02/2025", "06/02/2025")
            assert form["maxrecordcount"] == "10000" and "last=&given=&" in url
            return 200, _ccs_count(5, 3)
        assert (form["cmd"], form["pagenumber"], form["recordsperpage"]) == (
            "getpage", "1", "500")  # fmt: skip
        return 200, _ccs_page(rows)

    a, _ = _ccs_adapter(handler)
    found = a.search(DAY)
    assert (found.total, found.unit, found.read, found.cap, found.pages) == (
        5, "party rows", 5, 10000, 2)  # fmt: skip
    dot, can, plat = found.docs
    assert (dot["number"], dot["key"], dot["filed"], dot["code"]) == (
        "724990", "RBK-1934-990", "06/02/2025", "D/T")  # fmt: skip
    assert dot["grantors"] == ["TESTOWNER, ANNE", "TESTOWNER, BOB"]
    assert dot["grantees"] == ["TESTOWNER BANK"] and dot["legal"] == ["LOT 1 TEST SUBDIVISION"]
    assert can["refs"] == ["RBK-1894-458"]  # its own book and page is not a ref
    assert can["grantees"] == ["TESTOWNER BANK", "TESTOWNER TRUSTEE"]
    assert plat["key"] == "PB-1934-118"
    out = _norm(a, _body(found.docs))
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert inst["724990"]["instrument_uid"] == "nc.testcounty.recorder_index:RBK-1934-990"
    (ref,) = _of(out, "instrument_ref")
    assert ref["from_uid"].endswith(":RBK-1934-995") and ref["ref_type"] == "releases"
    assert ref["to_uid"] == "nc.testcounty.recorder_index:RBK-1894-458"


def _ccs_answers(pages: list[str], count: int) -> tuple[di.DayIndexAdapter, FakeSite]:
    left = list(pages)

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, _ccs_count(count, count) if form["cmd"] == "search" else left.pop(0)

    return _ccs_adapter(handler)


def test_ccs_asks_again_when_the_page_is_short_or_of_another_day() -> None:
    row = _ccs_row(724990, "D/T", 990, ("TESTOWNER", "ANNE"), ("TESTOWNER BANK", ""))
    more = _ccs_row(724991, "D/T", 991, ("TESTOWNER", "BOB"), ("TESTOWNER BANK", ""))
    old = row.replace("06/02/2025", "06/02/1997")
    for first in (_ccs_page([old]), _ccs_page([row])):
        a, _ = _ccs_answers([first, _ccs_page([row, more])], 2)
        found = a.search(DAY)
        assert found.read == found.total == 2
        assert [d["filed"] for d in found.docs] == ["06/02/2025"] * 2
    a, _ = _ccs_answers([_ccs_page([old, old])] * 2, 2)
    with pytest.raises(di.SearchRefused, match="lists another day"):
        a.search(DAY)
    a, _ = _ccs_answers([_ccs_page([row])] * 2, 2)
    assert a.search(DAY).read == 1  # still short: search_rows_missing marks the day


def test_ccs_reads_a_citation_printed_as_the_whole_description() -> None:
    """Orange NC leaves rki/rbk/rpg empty and prints '6593/208' or 'Other:6593/208'; a legal
    description that only mentions a book and page is not a citation."""
    orange = next(c for c in ccs.ccs_asp_adapters() if c.source_id == "nc.orange.recorder_index")
    pattern = getattr(orange, "legal_citation")  # noqa: B009 (set per county)
    texts = ("6593/0208", "Other:6593/208", "LOT: 4 SUB: ELM Other:P99/12", "6593/208 & 6594/1")
    rows = [{"ref": None, "legal": [t]} for t in texts] + [{"ref": "RBK-1-2", "legal": ["3/4"]}]
    ccs.cite_from_legal(rows, pattern)
    assert [r["ref"] for r in rows] == ["RBK-6593-208", "RBK-6593-208", None, None, "RBK-1-2"]


def test_ccs_reads_every_page_and_marks_a_day_at_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ccs, "PAGE_SIZE", 2)
    monkeypatch.setattr(ccs, "ANSWER_CAP", 5)
    rows = [_ccs_row(n, "DEED", n, ("TESTOWNER", "ANNE"), ("TESTOWNER", "BOB"))
            for n in range(1, 6)]  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if form["cmd"] == "search":
            assert form["maxrecordcount"] == "5"
            return 200, _ccs_count(5, 5)
        n = int(form["pagenumber"])
        return 200, _ccs_page(rows[(n - 1) * 2 : n * 2])

    a, _ = _ccs_adapter(handler)
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, len(found.docs)) == (5, 5, 4, 5)
    out = _norm(a, _body(found.docs, total=5, unit="party rows", read=5, cap=5))
    assert [r["issue_code"] for r in _of(out, "data_issue")] == ["search_capped"]
    first, _ = _ccs_adapter(handler)
    assert first.search(DAY, all_pages=False).pages == 2


def test_ccs_reads_an_empty_day_and_refuses_other_answers() -> None:
    def empty(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, _ccs_count(0, 0)

    a, _ = _ccs_adapter(empty)
    found = a.search(DAY)
    assert (found.total, found.docs, found.pages) == (0, [], 1)
    b, _ = _ccs_adapter(lambda m, u, f: (200, "<html>An XML parsing error occured</html>"))
    with pytest.raises(di.SearchRefused, match="not a count"):
        b.search(DAY)

    def bad_page(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, _ccs_count(1, 1) if form["cmd"] == "search" else "<html>Session</html>"

    c, _ = _ccs_adapter(bad_page)
    with pytest.raises(di.SearchRefused, match=r"page 1 .* not a results page"):
        c.search(DAY)
    assert ccs.book_key("RBK", "0799", "523") == "RBK-799-523"
    assert ccs.book_key("", "1934", "x") is None and ccs.parse_counts("<x/>") is None


BP_BASE = "https://search.test/Press/clerk/"
BP_FORM = BP_BASE + "ClerkHome.aspx?op=basic"


def _bp_form(types: tuple[str, ...] = ("DEED", "FTL", "CRIM")) -> str:
    options = "".join(f'<option value="{t}">{t} NAME</option>' for t in types)
    return ('<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="form" />'
            '<select name="ctl00$ContentPlaceHolder1$ddlDocTypeTab2" id="x">'
            f'<option value="">Select Document Type</option>{options}</select>')  # fmt: skip


def _bp_row(n: int, name: str, direct: str, indirect: str, lot: str = "1") -> str:
    cells = [name, direct, indirect, str(n), "6/2/2025", "TEST TWP", "100", lot, "",
             "OR-13769", "4948", "View"]  # fmt: skip
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _bp_page(rows: list[str], pager: str = "<span>1</span>", state: str = "res") -> str:
    names = (*bp._HEADER, "Town Name", "Block", "Lot", "Qualifier", "Book", "Page", "Action")
    header = "".join(f"<td>{h}</td>" for h in names)
    return (f'<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="{state}" />'
            '<table id="ctl00_ContentPlaceHolder1_dgdDeedMort">'
            f'<tr><td colspan="12">{pager}</td></tr><tr>{header}</tr>'
            f'{"".join(rows)}</table>')  # fmt: skip


def _bp_link(i: int, label: str) -> str:
    target = f"ctl00$ContentPlaceHolder1$dgdDeedMort$ctl01$ctl{i:02d}"
    return (f'<a href="javascript:__doPostBack(&#39;{target}&#39;,&#39;&#39;)">'
            f'<font color="#0C1D5A">{label}</font></a>')  # fmt: skip


def _bp_adapter(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    return _adapter(bp.BurlingtonPress, handler, platform=bp.PLATFORM, base_url=BP_BASE,
                    state="NJ", county_fips="34005", excluded={"CRIM": "CRIM"})  # fmt: skip


def test_burlington_searches_each_type_and_merges_pair_rows() -> None:
    posted: list[dict[str, str]] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert url == BP_FORM
        if method == "GET":
            return 200, _bp_form()
        posted.append(form)
        if form.get("__EVENTTARGET"):
            assert form["__VIEWSTATE"] == "res"  # paging posts the results page's fields
            return 200, _bp_page([_bp_row(3, "DEED", "TESTOWNER CAL", "TESTOWNER DEE")],
                                 pager=_bp_link(0, "1") + "<span>2</span>")  # fmt: skip
        assert form["__VIEWSTATE"] == "form"  # every type posts the form page's own fields
        code = form["ctl00$ContentPlaceHolder1$ddlDocTypeTab2"]
        assert form["ctl00$ContentPlaceHolder1$ddlMunTab2"] == "COUNTY WIDE"
        assert form["ctl00$ContentPlaceHolder1$txtFromTab2"] == "06/02/2025"
        if code == "FTL":
            return 200, "<html>form again: nothing found</html>"
        rows = [_bp_row(1, "DEED", "TESTOWNER ANN", "TESTOWNER BOB"),
                _bp_row(1, "DEED", "TESTOWNER ANN", "TESTOWNER BEA", lot="2")]  # fmt: skip
        return 200, _bp_page(rows, pager="<span>1</span>" + _bp_link(1, "2"))

    a, _ = _bp_adapter(handler)
    found = a.search(DAY)
    assert [f.get("ctl00$ContentPlaceHolder1$ddlDocTypeTab2") for f in posted] == [
        "DEED", None, "FTL"]  # the excluded type is never asked  # fmt: skip
    assert (found.total, found.unit, found.read, found.cap, found.pages) == (
        3, "party rows", 3, None, 4)  # fmt: skip
    one, three = found.docs
    assert (one["number"], one["filed"], one["code"], one["book_type"], one["book"]) == (
        "1", "06/02/2025", "DEED", "OR", "13769")  # fmt: skip
    assert one["grantors"] == ["TESTOWNER ANN"]
    assert one["grantees"] == ["TESTOWNER BOB", "TESTOWNER BEA"]
    assert one["legal"] == ["TEST TWP BLOCK 100 LOT 1", "TEST TWP BLOCK 100 LOT 2"]
    assert three["number"] == "3"
    out = _norm(a, _body(found.docs, unit="party rows", total=3, read=3))
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert inst["1"]["instrument_uid"] == "nc.testcounty.recorder_index:1"
    assert (inst["1"]["book_type"], inst["1"]["page"]) == ("OR", "4948")


def test_burlington_splits_a_capped_range_and_marks_a_capped_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(bp, "ANSWER_CAP", 2)
    asked: list[tuple[str, str]] = []

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "GET":
            return 200, _bp_form(("DEED",))
        a_, b_ = form[bp._P + "txtFromTab2"], form[bp._P + "txtToTab2"]
        asked.append((a_, b_))
        rows = [_bp_row(n, "DEED", "TESTOWNER A", "TESTOWNER B") for n in (1, 2)]
        if a_ != b_ or a_ == "06/01/2025":
            return 200, _bp_page(rows)  # every range, and June 1 alone, reaches the cap
        return 200, _bp_page(rows[:1])

    a, _ = _bp_adapter(handler)
    found = a.search_range(date(2025, 6, 1), date(2025, 6, 3))  # type: ignore[attr-defined]
    assert asked == [("06/01/2025", "06/03/2025"), ("06/01/2025", "06/02/2025"),
                     ("06/01/2025", "06/01/2025"), ("06/02/2025", "06/02/2025"),
                     ("06/03/2025", "06/03/2025")]  # fmt: skip
    assert (found.cap, found.read) == (2, 4)


def _bp_capped_site(
    docs: dict[date, list[tuple[int, str]]], cap: int, towns: tuple[str, ...] = ("ONE", "TWO")
) -> Handler:
    """A PRESS site that offers 2000 rows, returns `cap` at most and never says so."""
    box = "".join(f'<option value="{t}">{t}</option>'
                  for t in ("Please Select a Municipality", *towns, "COUNTY WIDE"))  # fmt: skip
    form_page = f'<select name="{bp._P}ddlMunTab2" id="m">{box}</select>' + _bp_form(("DEED",))
    held: list[str] = []

    def answer(cur: int) -> str:
        last = (len(held) + bp.PAGE_SIZE - 1) // bp.PAGE_SIZE
        pager = "".join(f"<span>{i}</span>" if i == cur else _bp_link(i, str(i))
                        for i in range(1, last + 1))  # fmt: skip
        return _bp_page(held[(cur - 1) * bp.PAGE_SIZE : cur * bp.PAGE_SIZE], pager=pager)

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if method == "GET":
            return 200, form_page
        if form.get("__EVENTTARGET"):
            return 200, answer(int(form["__EVENTTARGET"][-2:]))
        if number := form.get(bp._P + "txtInstrumentTab3"):
            held[:] = [_bp_row(n, "DEED", "TESTOWNER A", "TESTOWNER B").replace(
                           "6/2/2025", f"{d.month}/{d.day}/{d.year}")
                       for d in docs for n, _ in docs[d] if str(n) == number][:cap]  # fmt: skip
            return 200, answer(1) if held else "<html>nothing found</html>"
        a, b = (datetime.strptime(form[bp._P + k] + "+0000", "%m/%d/%Y%z").date()
                for k in ("txtFromTab2", "txtToTab2"))  # fmt: skip
        town = form[bp._P + "ddlMunTab2"]
        rows = [_bp_row(n, "DEED", "TESTOWNER A", "TESTOWNER B").replace(
                    "6/2/2025", f"{d.month}/{d.day}/{d.year}")
                for d in sorted(docs) if a <= d <= b
                for n, t in docs[d] if town in ("COUNTY WIDE", t)]  # fmt: skip
        held[:] = rows[:cap]
        return 200, answer(1) if held else "<html>nothing found</html>"

    return handler


def _bp_monmouth(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    return _adapter(bp.BurlingtonPress, handler, platform=bp.PLATFORM, base_url=BP_BASE,
                    state="NJ", county_fips="34025", answer_cap=1000)  # fmt: skip


def _per_day(docs: list[dict[str, Any]]) -> Counter[str]:
    return Counter(d["filed"] for d in docs)


def test_burlington_press_reads_every_day_of_a_site_that_cuts_answers_in_silence() -> None:
    first, last = date(2025, 6, 1), date(2025, 6, 30)
    docs = {date(2025, 6, d): [(d * 10000 + i, "ONE") for i in range(120)] for d in range(1, 31)}
    want = Counter({f"06/{d:02d}/2025": 120 for d in range(1, 31)})
    a, _ = _bp_monmouth(_bp_capped_site(docs, 1000))
    found = a.search_range(first, last)  # type: ignore[attr-defined]
    assert _per_day(found.docs) == want and found.cap is None
    # without answer_cap the cut goes unseen: only the first days come back, with no flag
    old, _ = _bp_adapter(_bp_capped_site(docs, 1000))
    cut = old.search_range(first, last)  # type: ignore[attr-defined]
    assert len(cut.docs) == 1000 and cut.cap is None and _per_day(cut.docs) != want


def test_burlington_press_splits_an_answer_of_a_round_number_of_rows() -> None:
    # the site starts to return 500 rows at most: below answer_cap, but a round number
    docs = {date(2025, 6, d): [(d * 10000 + i, "ONE") for i in range(120)] for d in range(1, 11)}
    a, _ = _bp_monmouth(_bp_capped_site(docs, 500))
    found = a.search_range(date(2025, 6, 1), date(2025, 6, 10))  # type: ignore[attr-defined]
    assert set(_per_day(found.docs).values()) == {120} and len(found.docs) == 1200


def test_burlington_press_reads_a_cut_day_by_town_or_stops() -> None:
    day = date(2025, 6, 2)
    towns = [(i, "ONE" if i % 2 else "TWO") for i in range(1400)]
    a, _ = _bp_monmouth(_bp_capped_site({day: towns}, 1000))
    assert len(a.search(day).docs) == 1400
    no_town, _ = _bp_monmouth(
        _bp_capped_site({day: [(i, "ONE" if i % 2 else "ELSEWHERE") for i in range(1400)]}, 1000)
    )
    with pytest.raises(di.SearchRefused, match="in no town's answer"):
        no_town.search(day)


def test_burlington_press_finds_by_number_what_one_large_document_hides() -> None:
    # number 5010 fills the town's answer by itself; the site shows nothing of 5011..5030
    day, before, after = date(2025, 6, 3), date(2025, 6, 2), date(2025, 6, 4)
    docs = {before: [(4990 + i, "ONE") for i in range(5)],
            day: [(n, "ONE") for n in range(5000, 5010)] + [(5010, "ONE")] * 1200
            + [(n, "ONE") for n in range(5030, 5040)],
            after: [(5050 + i, "ONE") for i in range(5)]}  # fmt: skip
    a, _ = _bp_monmouth(_bp_capped_site(docs, 1000))
    found = a.search(day)
    want = [str(n) for n in [*range(5000, 5011), *range(5030, 5040)]]
    assert sorted(d["number"] for d in found.docs) == want and found.cap is None
    # 5010's own search is cut as well: flagged. 5009, whole by number, is not.
    assert [d["number"] for d in found.docs if d.get("rows_cut")] == ["5010"]
    out = a.normalize(a.fetch(FetchRequest({"day": "2025-06-03"})))
    issues = [r.row for r in out if r.table == "data_issue"]
    issues = [r for r in issues if r["issue_code"] == "document_rows_cut"]
    assert len(issues) == 1 and "5010" in str(issues[0]["detail"])


def test_burlington_press_reads_a_cut_document_again_by_number() -> None:
    # 5010 has 60 rows of which the town's answer shows 50: the rest come from its own search
    day = date(2025, 6, 3)
    docs = {day: [(n, "ONE") for n in range(5000, 5010) for _ in range(95)]
            + [(5010, "ONE")] * 60}  # fmt: skip
    a, _ = _bp_monmouth(_bp_capped_site(docs, 1000))
    form = a.page(a.search_url, a.client.get(a.search_url))
    rows, _n = a._by_town(form, "DEED", day, [], set())  # type: ignore[attr-defined]
    assert sum(r["number"] == "5010" for r in rows) == 50 + 60
    assert not any(r.get("cut") for r in rows)


def test_burlington_partitions_by_month_and_refuses_other_answers() -> None:
    assert list(bp.month_partitions(date(2016, 12, 11), date(2017, 2, 27))) == [
        {"month": "2016-12"}, {"month": "2017-01"}]  # fmt: skip
    assert str(bp.next_page("<span>9</span>" + _bp_link(9, "10") + _bp_link(10, "..."), 9)
               ).endswith("ctl09")  # fmt: skip
    assert str(bp.next_page("<span>10</span>" + _bp_link(10, "..."), 10)).endswith("ctl10")
    # page 20 of 20: the only "..." comes before the marker and leads back
    assert bp.next_page(_bp_link(0, "...") + _bp_link(1, "11") + "<span>20</span>", 20) is None
    assert bp.next_page("<span>1</span>", 1) is None
    a, _ = _bp_adapter(lambda m, u, f: (200, "<html>no form</html>"))
    with pytest.raises(di.SearchRefused, match="names no document types"):
        a.search(DAY)
    bad = '<table id="ctl00_ContentPlaceHolder1_dgdDeedMort"><tr></tr><tr><td>Odd</td></tr>' + (
        "</table>"
    )
    b, _ = _bp_adapter(lambda m, u, f: (200, _bp_form() if m == "GET" else bad))
    with pytest.raises(di.SearchRefused, match=r"DEED .* is not a results page"):
        b.search(DAY)


def test_burlington_reads_a_header_in_another_letter_case() -> None:
    """The county's LSE99 grid says "indirect Party"."""

    def grid(*heads: str) -> str:
        cells = (*heads, "Town Name", "Block", "Lot", "Qualifier", "Book", "Page", "Action")
        row = ("LEASE", "TESTOWNER ONE", "TESTOWNER TWO", "123", "4/3/2017", "", "", "", "",
               "DB-1", "2", "")  # fmt: skip
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>"
                       for r in (("1",), cells, row))  # fmt: skip
        return f'<table id="ctl00_ContentPlaceHolder1_dgdDeedMort">{body}</table>'

    found = bp.parse_grid(grid("Type", "Direct Party", "indirect Party", "Instrument #",
                               "Recorded"))  # fmt: skip
    assert found is not None
    assert [(r["grantor"], r["grantee"]) for r in found[1]] == [("TESTOWNER ONE", "TESTOWNER TWO")]
    assert bp.parse_grid(grid("Type", "Indirect Party", "Direct Party", "Instrument #",
                              "Recorded")) is None  # fmt: skip


def test_monmouth_grid_heads_the_parties_by_type_and_has_no_qualifier() -> None:
    heads = ("Type", "MORTGAGOR", "MORTGAGEE", "Instrument #", "Recorded", "Town Name", "Block",
             "Lot", "Book", "Page", "Action")  # fmt: skip
    cells = ("MORTGAGE", "TESTOWNER A", "TESTOWNER BANK", "2025042570", "6/2/2025", "TEST TWP",
             "100", "1.02", "OR-9740", "4835", "View")  # fmt: skip
    rows = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in (heads, cells))
    page = ('<input name="__VIEWSTATE" type="hidden" id="__VIEWSTATE" value="s&amp;1" />'
            '<table id="ctl00_ContentPlaceHolder1_dgdDeedMort">'
            f"<tr><td><span>1</span></td></tr>{rows}</table>")  # fmt: skip
    assert bp.hidden_fields(page) == {"__VIEWSTATE": "s&1"}
    grid = bp.parse_grid(page)
    assert grid is not None
    [row] = grid[1]
    assert (row["grantor"], row["grantee"]) == ("TESTOWNER A", "TESTOWNER BANK")
    assert row["legal"] == "TEST TWP BLOCK 100 LOT 1.02"
    assert (row["book_type"], row["book"], row["page"]) == ("OR", "9740", "4835")
    assert bp.parse_grid(page.replace("Block", "Odd")) is None  # a column missing: refused


def test_monmouth_fixture_types_and_directions() -> None:
    cls = next(c for c in bp.burlington_press_adapters()
               if c.source_id == "nj.monmouth.recorder_index")  # fmt: skip
    codes = cls.config.codes
    assert (codes["MTG"].first, codes["MTG"].second) == ("borrower", "lender")
    assert (codes["ILIEN"].doc_type, codes["ILIEN"].first) == ("TAX_LIEN_FEDERAL", "debtor")
    assert codes["MTGDIS"].doc_type == "RELEASE" and codes["LISPENFO"].doc_type == "LIS_PENDENS"
    fixture = CONFIG_DIR.parent / "tests/fixtures/adapters/nj.monmouth.recorder_index"
    body = json.loads((fixture / "day-2025-06-02_limit-2.json").read_text())
    assert {d["code"] for d in body["docs"]} <= set(codes)
    assert all(d["number"] and d["filed"] for d in body["docs"])


DC_BASE = "https://search.test/County-Clerk-Document-Search/"
DC_IDS = {"DEED": "4", "TRANSCRIPT OF JUDGMENT": "19", "CLERK'S MINUTES": "5",
          "CONVICTION": "12"}  # fmt: skip


def _dc_row(kind: str, year: str, num: str, name: str, party: str, sat: str = "",
            comment: str = "") -> str:  # fmt: skip
    cells = [name, sat, "", kind, year, num, "", "", "Red Hook", party, "6/2/2025", comment,
             "TESTOWNER OTHER", "", "", ""]  # fmt: skip
    return "<tr>" + "".join(f'<td class="x">{c}</td>' for c in cells) + "</tr>"


def _dc_page(rows: list[str], pages: int) -> str:
    head = "".join(f'<th class="c"><span>{h}</span></th>' for h in dc._HEADER)
    return (f'<input type="hidden" name="x" id="TotalPageCount" value="{pages}" />'
            f'<table><thead><tr>{head.replace("class=\"c\"", "class=\"party-name\"", 1)}'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table>")  # fmt: skip


def _dc_adapter(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    codes = {**CODES, "19": CodeSpec("JUDGMENT_LIEN", "debtor", "creditor", None,
                                     "Transcript of Judgment")}  # fmt: skip
    a, site = _adapter(dc.DutchessClerk, handler, platform=dc.PLATFORM, base_url=DC_BASE,
                       state="NY", county_fips="36027", codes=codes,
                       excluded={"12": "12"})  # fmt: skip
    type(a).type_ids = DC_IDS
    return a, site


def test_dutchess_reads_every_page_and_merges_party_rows_by_type_year_and_number() -> None:
    pages = {
        "1": [_dc_row("Deed", "2025", "1472", "TESTOWNER ANN", "Grantor"),
              _dc_row("Deed", "2025", "1472", "TESTOWNER BOB", "Grantee"),
              _dc_row("Transcript of Judgment", "2025", "1472", "TESTOWNER ANN", "Debtor",
                      sat="S"),
              _dc_row("Clerk&#39;s Minutes", "2025", "52564", "TESTOWNER CAL", "Plaintiff",
                      comment="Court: SUPREME;")],
        "2": [_dc_row("Transcript of Judgment", "2025", "1472", "TESTOWNER BANK", "Creditor"),
              _dc_row("Clerk&#39;s Minutes", "2025", "52565", "TESTOWNER DEE", "Defendant",
                      comment="Court: SUPREME; Type: Divorce"),
              _dc_row("Conviction", "2025", "9", "TESTOWNER EVE", "Defendant"),
              _dc_row("Oath of Office", "2025", "3", "TESTOWNER FAY", "Person Name")],
    }  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert method == "GET" and url.startswith(DC_BASE + "Search.aspx?q=")
        assert "startdate%253D06%25252F02%25252F2025%2526enddate%253D06%25252F02%25252F2025" in url
        return 200, _dc_page(pages[form["page"]], 2)

    a, site = _dc_adapter(handler)
    found = a.search(DAY)
    assert (found.total, found.read, found.pages, found.cap) == (8, 8, 2, None)
    docs = {d["key"]: d for d in found.docs}
    # the deed and the transcript share a number: the type keeps them apart
    assert docs["4-2025-1472"]["grantors"] == ["TESTOWNER ANN"]
    assert docs["4-2025-1472"]["grantees"] == ["TESTOWNER BOB"]
    tj = docs["19-2025-1472"]
    assert (tj["grantors"], tj["grantees"], tj["satisfied"]) == (
        ["TESTOWNER ANN"], ["TESTOWNER BANK"], ["TESTOWNER ANN"])  # fmt: skip
    assert docs["5-2025-52564"]["legal"] == ["Red Hook", "Court: SUPREME;"]
    assert "5-2025-52565" not in docs  # a divorce case is dropped
    assert docs["12-2025-9"]["code"] == "12"  # an excluded type is recognised by its name
    assert docs["Oath of Office-2025-3"]["grantors"] == ["TESTOWNER FAY"]
    assert [c[2]["page"] for c in site.calls if "page" in c[2]] == ["1", "2"]
    out = _norm(a, _body(found.docs, total=8, unit="party rows", read=8))
    roles = {(p["instrument_uid"].split(":")[1], p["role"])
             for p in _of(out, "instrument_party")}  # fmt: skip
    assert {("19-2025-1472", "debtor"), ("19-2025-1472", "creditor")} <= roles
    numbers = {r["instrument_number"] for r in _of(out, "instrument")}
    assert "2025-9" not in numbers and "2025-1472" in numbers
    # the deed and the transcript also keep their own source record
    records = [r["source_record_id"] for r in _of(out, "source_record")]
    assert len(records) == len(set(records)) == 4
    traced = {r["instrument_uid"].split(":")[1]: r["source_record_id"]
              for r in _of(out, "instrument")}  # fmt: skip
    assert traced["4-2025-1472"] != traced["19-2025-1472"]


def test_dutchess_reads_an_empty_day_and_refuses_other_answers() -> None:
    a, _ = _dc_adapter(lambda m, u, f: (200, _dc_page([], 1)))
    found = a.search(DAY)
    assert (found.total, found.docs, found.pages) == (0, [], 1)
    b, _ = _dc_adapter(lambda m, u, f: (200, "<html>Server Error</html>"))
    with pytest.raises(di.SearchRefused, match=r"page 1 .* not a results page"):
        b.search(DAY)
    row = _dc_row("Deed", "2025", "1", "TESTOWNER ANN", "Grantor")

    def grows(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, _dc_page([row], 2 if form["page"] == "1" else 3)

    c, _ = _dc_adapter(grows)
    with pytest.raises(di.SearchRefused, match="changed from 2 to 3 pages"):
        c.search(DAY)
    assert dc.parse_page(_dc_page([], 1).replace("Doc #", "Number")) is None
    assert dc.criteria(date(2016, 12, 12)) == (
        "startdate%253D12%25252F12%25252F2016%2526enddate%253D12%25252F12%25252F2016"
    )


def _dc_empty(when: str, pages: int = 0) -> str:
    # The live empty answer (2016-12-11, a Sunday): no Sat column, one blank row.
    boxes = "".join(f'<input name="{b}" type="text" value="{when}" id="{b}" class="date" />'
                    for b in ("StartDateTextBox", "EndDateTextBox"))  # fmt: skip
    return (
        f'{boxes}<input type="hidden" name="x" id="TotalPageCount" value="{pages}" />'
        '<p class="no-results">No Results Found</p><table><thead><tr>'
        '<th class="party-name"><span>Party Name</span></th><th><span>Type</span></th></tr>'
        '</thead><tbody><tr><td class="party-name"></td><td></td></tr></tbody></table>'
    )


def test_dutchess_reads_the_sites_no_results_answer_for_this_day_only() -> None:
    a, site = _dc_adapter(lambda m, u, f: (200, _dc_empty("06/02/2025")))
    found = a.search(DAY)
    assert (found.total, found.read, found.docs, found.pages) == (0, 0, [], 1)
    assert len([c for c in site.calls if "page" in c[2]]) == 1
    # another day's empty answer, or a page count that disagrees, is refused
    for page in (_dc_empty("06/01/2025"), _dc_empty("06/02/2025", pages=3)):
        b, _ = _dc_adapter(lambda m, u, f, page=page: (200, page))
        with pytest.raises(di.SearchRefused, match="not a results page"):
            b.search(DAY)


CR_BASE = "https://search.test/"


def _cr_row(n: int, kind: str, name: str, party: str, at: int = 1748855062000,
            ref: str | None = None) -> dict[str, Any]:  # fmt: skip
    return {"id": "1", "instrument_id": n, "instrument_type_id": kind,
            "instrument_description": "Marriage License" if kind == "1011" else "Deed",
            "recording_description": "", "recording_date": at, "lastname": name,
            "firstname": "ANN" if party == "Direct" else "", "middlename": None,
            "party_type": party, "book": "", "page": "", "original_instrument": ref,
            "original_book": None, "original_page": None,
            "consideration_amount": None}  # fmt: skip


def _cr_answer(rows: list[dict[str, Any]]) -> str:
    return json.dumps({"data": {"instruments": rows}})


def _gw_doc(n: int, kind: str, volume: str, book_page: str, frm: str, to: str = "",
            related: tuple[tuple[str, str, str], ...] = ()) -> dict[str, Any]:  # fmt: skip
    return {"instrumentNumber": str(n), "documentType": kind, "volume": volume,
            "bookPage": book_page, "recorded": "6/2/2025", "amount": "$1,000",
            "legalDescription": "LOT 1 TEST SUBDIVISION",
            "fromNames": [{"name": frm}], "toNames": [{"name": to}] if to else [],
            "related": [{"volume": v, "bookPage": bp_, "recorded": when}
                        for v, bp_, when in related]}  # fmt: skip


def _gw_answer(total: int, docs: list[dict[str, Any]]) -> str:
    return json.dumps({"totRec": total, "details": docs, "errMsg": ""})


# -- Laserfiche WebLink (Cowlitz WA Auditor's Public Record Search) ---------------------------

LF_BASE = "https://weblink.test/WL/"
LF_FIELDS = {"number": "AFN", "date": "Rec Date", "type": "Doc Type", "type_desc": "Type Desc",
             "grantor": "Grantor", "grantee": "Grantee", "related": "Related AFN",
             "parcel": "Parcel", "section": "Sec", "township": "Twp", "range": "Rng"}  # fmt: skip


def _lf_entry(n: int, kind: str, frm: str, to: str, related: str = "",
              desc: str = "") -> dict[str, Any]:  # fmt: skip
    fields = {"AFN": str(n), "Rec Date": "6/2/2025", "Doc Type": kind, "Type Desc": desc,
              "Grantor": frm, "Grantee": to, "Related AFN": related, "Parcel": "12345",
              "Sec": "1", "Twp": "8", "Rng": "2W"}  # fmt: skip
    return {"name": f"{n}-0", "entryId": n,
            "metadata": [{"name": k, "values": [v]} for k, v in fields.items() if v]}  # fmt: skip


def _lf_answer(hits: int, entries: list[dict[str, Any]]) -> str:
    return json.dumps({"data": {"hitCount": hits, "results": entries, "failed": False,
                                "errMsg": None}})  # fmt: skip


def _lf_adapter(handler: Handler) -> tuple[di.DayIndexAdapter, FakeSite]:
    codes = {**CODES, "RECON": CodeSpec("RELEASE", "other", "other", "releases", "RECON")}
    a, _ = _adapter(lf.LaserficheWeblink, handler, platform=lf.PLATFORM, base_url=LF_BASE,
                    state="WA", county_fips="53015", codes=codes,
                    excluded={"MARRC": "MARRC"})  # fmt: skip
    cls = type("L", (type(a),), {"repository": "REPO", "template": "AUD - Recorded Documents",
                                 "fields": LF_FIELDS})  # fmt: skip
    site = FakeSite(handler)
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def test_laserfiche_searches_the_template_by_day_and_splits_joined_parties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(lf, "PAGE_SIZE", 2)
    asked: list[dict[str, Any]] = []
    entries = [
        _lf_entry(3800571, "D/T", "TESTOWNER ANN B, TESTOWNER CARL", "TESTOWNER BANK, N.A."),
        _lf_entry(3800572, "RECON", "TESTOWNER TRUST CO", "TESTOWNER ANN B",
                  related="3700001, 3900001"),
        _lf_entry(3800573, "DC", "TESTOWNER ANN B", "", desc="Death Certificate"),
    ]  # fmt: skip

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert (method, url) == ("POST", LF_BASE + "SearchService.aspx/GetSearchListing")
        body = json.loads(form["json"])
        asked.append(body)
        return 200, _lf_answer(3, entries[body["startIdx"] : body["endIdx"]])

    a, _ = _lf_adapter(handler)
    found = a.search(DAY)
    assert [(b["startIdx"], b["endIdx"]) for b in asked] == [(0, 2), (2, 4)]
    assert asked[0]["repoName"] == "REPO" and asked[0]["getNewListing"] is True
    assert asked[0]["searchSyn"] == '{[AUD - Recorded Documents]:[Rec Date]="6/2/2025"}'
    assert (found.total, found.read, found.cap, found.pages) == (3, 3, None, 2)
    by_number = {d["number"]: d for d in found.docs}
    assert set(by_number) == {"3800571", "3800572"}  # the death certificate is dropped
    dot = by_number["3800571"]
    assert dot["grantors"] == ["TESTOWNER ANN B", "TESTOWNER CARL"]
    assert dot["grantees"] == ["TESTOWNER BANK, N.A."]  # a suffix stays with its name
    assert dot["legal"] == ["PARCEL 12345", "S1 T8 R2W"] and dot["filed"] == "6/2/2025"
    assert by_number["3800572"]["refs"] == ["3700001"]  # only the earlier number
    out = _norm(a, _body(found.docs, total=3, read=3))
    refs = [(r["from_uid"].rsplit(":", 1)[-1], r["to_uid"].rsplit(":", 1)[-1], r["ref_type"])
            for r in _of(out, "instrument_ref")]  # fmt: skip
    assert refs == [("3800572", "3700001", "releases")]
    roles = sorted(p["role"] for p in _of(out, "instrument_party")
                   if p["instrument_uid"].endswith(":3800571"))  # fmt: skip
    assert roles == ["borrower", "borrower", "lender"]


def test_laserfiche_reads_an_empty_day_and_refuses_failed_answers() -> None:
    a, _ = _lf_adapter(lambda m, u, f: (200, _lf_answer(0, [])))
    empty = a.search(DAY)
    assert (empty.total, empty.docs, empty.pages) == (0, [], 1)
    failed = json.dumps({"data": {"hitCount": 0, "results": [], "failed": True}})
    b, _ = _lf_adapter(lambda m, u, f: (200, failed))
    with pytest.raises(di.SearchRefused, match="not a listing"):
        b.search(DAY)
    assert lf.parse_listing("<html>") is None and lf.parse_listing("[]") is None
    assert lf.split_names("A B, , C D, INC") == ["A B", "C D, INC"]


def test_helion_group_prefix_needs_the_printed_name_to_agree() -> None:
    names = {"TD": "TRUST DEED", "W": "WITHDRAWAL", "DC": "DEATH CERTIFICATE", "DOT": "X"}
    code = hel.type_code
    assert code("M-TD: Trust Deed", names) == "TD"
    assert code("D-W: WARRANTY", names) == "D-W"  # W is another type: never by the code alone
    assert code("D-DC: Death Certificate", names) == "DC"
    assert code("D-DC: Death Certificate", {}) == "DEATH CERTIFICATE"  # dropped by its name
    assert code("DOT: DEED OF TRUST, ", names) == "DOT"
    assert code("DEED OF TRUST", names) == "DEED OF TRUST"


def test_unmapped_vital_and_military_types_are_dropped() -> None:
    cfg = by_source_id("or.benton.recorder_index").config  # type: ignore[attr-defined]
    for name in ("DEED - DEATH CERTIFICATE", "DD-214 DISCHARGE FROM ACTIVE DUTY",
                 "DISCHARGE - MILITARY SEPARATION RECORD OR DD214", "SEARCH WARRANT"):  # fmt: skip
        assert di.dropped(name, cfg), name
    for name in ("REVOCATION OF TRANSFER ON DEATH DEED", "DEED-WARRANTY DEED", "A NEW DEED"):
        assert not di.dropped(name, cfg), name


def test_laserfiche_keeps_every_name_of_a_number_listed_twice() -> None:
    entries = [
        _lf_entry(3800571, "RECON, SUB", "TESTOWNER BANK", "TESTOWNER ANN"),
        _lf_entry(3800571, "RECON", "TESTOWNER BANK", "TESTOWNER ANN B, TESTOWNER CARL"),
        _lf_entry(3800571, "RECON", "", ""),  # no names: nothing to add
        _lf_entry(3800571, "RECON", "TESTOWNER DORA", "TESTOWNER EARL"),  # another document
        _lf_entry(3800571, "D/T", "TESTOWNER ANN", "TESTOWNER BANK"),  # another type
        _lf_entry(3800572, "D/T", "TESTOWNER FAY", "TESTOWNER BANK"),
    ]  # fmt: skip
    a, _ = _lf_adapter(lambda m, u, f: (200, _lf_answer(6, entries)))
    out = _norm(a, _body(a.search(DAY).docs, total=6, read=6))
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    held: dict[str, list[str]] = {}
    for p in _of(out, "instrument_party"):
        held.setdefault(p["instrument_uid"].rsplit(":", 1)[-1], []).append(names[p["party_id"]])
    assert {k: sorted(v) for k, v in held.items()} == {
        "3800571": ["TESTOWNER ANN", "TESTOWNER ANN B", "TESTOWNER BANK", "TESTOWNER CARL"],
        "3800571-2": ["TESTOWNER DORA", "TESTOWNER EARL"],
        "3800571-3": ["TESTOWNER ANN", "TESTOWNER BANK"],
        "3800572": ["TESTOWNER BANK", "TESTOWNER FAY"],
    }
    assert [i["issue_code"] for i in _of(out, "data_issue")] == ["unknown_doc_code"]  # RECON, SUB


# -- IMS Probate Records (DeKalb AL Judge of Probate) ------------------------------------------

IMS_CODES = {
    "LIEN (MISC)": CodeSpec("STATUTORY_LIEN", "creditor", "debtor", None, "LIEN"),
    "MORTGAGE (MORTGAGE)": CodeSpec("MORTGAGE", "borrower", "lender", None, "MORTGAGE"),
}


def _ims_row(iid: int, kind: str, name1: str, name2: str, **over: Any) -> dict[str, Any]:
    return {"iID": iid, "iNUMBER": "88", "bkNAME": "4005", "bktNAME": "MISCELLANEOUS",
            "itNAME": kind, "iRECORDED": "2025-06-03T08:05:09", "iDESC": "EDITED 6/3/25",
            "idVALUE_MORT": 0.0, "Name1": name1, "Name2": name2, **over}  # fmt: skip


def _ims_adapter(books: Mapping[str, list[dict[str, Any]]]
                 ) -> tuple[di.DayIndexAdapter, list[dict[str, str]]]:  # fmt: skip
    asked: list[dict[str, str]] = []

    def handler(method: str, url: str, query: dict[str, str]) -> tuple[int, str]:
        assert method == "GET" and "/ProbateApi/ServerAPI/SearchResults?" in url
        asked.append(query)
        book = query["query"].rpartition("searchType=")[2]
        rows, n = books.get(book, []), int(query["itemsPerPage"])
        at = int(query["page"]) * n
        return 200, json.dumps({"Result": True, "Message": "", "Data": {
            "results": rows[at : at + n], "totalItems": len(rows)}})  # fmt: skip

    a, _ = _adapter(ims.ImsProbate, handler, platform=ims.PLATFORM, state="AL",
                    county_fips="01049", codes=IMS_CODES)  # fmt: skip
    return a, asked


def test_ims_probate_reads_a_week_of_every_book(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ims, "PAGE_SIZE", 2)
    lien = _ims_row(1, "LIEN", "STATE OF TESTLAND<br/>TEST DEPARTMENT", "TESTOWNER A")
    a, asked = _ims_adapter({
        "misc": [lien, lien, _ims_row(2, "LIEN", "TESTOWNER MEDICAL CENTER", "TESTOWNER B")],
        "mortgage": [_ims_row(3, "MORTGAGE", "TESTOWNER C", "TESTOWNER BANK",
                              idVALUE_MORT=5000.0)],
        "ucc": [_ims_row(4, "TERM   2017", "TESTOWNER D", "TESTOWNER BANK")],
    })  # fmt: skip
    f = a.fetch(FetchRequest({"day": "2025-06-02", "to": "2025-06-08"}))
    body = json.loads(f.content)
    assert [q["query"].rpartition("=")[2] + q["page"] for q in asked] == [
        "deed0", "mortgage0", "misc0", "misc1", "ucc0"]  # fmt: skip
    assert asked[0]["query"] == "startDate=06/02/2025:endDate=06/08/2025:searchType=deed"
    assert (body["total"], body["read"], body["pages"]) == (5, 5, 5)
    docs = {d["number"]: d for d in body["docs"]}
    assert set(docs) == {"1", "3", "4"}  # the repeat is kept once, the medical lien dropped
    assert docs["1"]["grantors"] == ["STATE OF TESTLAND", "TEST DEPARTMENT"]
    assert docs["1"]["filed"] == "06/03/2025" and docs["1"]["legal"] == []
    assert docs["4"]["code"] == "TERM (UCC)"
    out = _norm(a, body)
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert inst["1"]["doc_type"] == "STATUTORY_LIEN" and inst["1"]["book"] == "4005"
    assert str(inst["3"]["principal_amount"]) == "5000.00"
    assert {p["role"] for p in _of(out, "instrument_party")
            if p["instrument_uid"].endswith(":1")} == {"creditor", "debtor"}  # fmt: skip


def test_ims_probate_plans_whole_weeks_only() -> None:
    a, _ = _ims_adapter({})
    assert list(a.partitions()) == [{"day": "2026-12-01", "to": "2026-12-07"}]


def test_ims_probate_drops_private_documents_and_refuses_other_answers() -> None:
    bank, person = ["TESTOWNER BANK"], ["ANN TESTOWNER"]
    assert ims.is_private("DISCHARGE", person, []) and not ims.is_private("DISCHARGE", bank, person)
    assert ims.is_private("RELEASE", ["TEST HOSPITAL INC"], person)
    assert not ims.is_private("RELEASE", ["TEST HOSPITAL INC"], bank)
    assert not ims.is_private("JUDGEMENT", ["TEST HOSPITAL INC"], person)
    a, _ = _adapter(ims.ImsProbate, lambda m, u, f: (200, '{"Result": false, "Data": null}'),
                    platform=ims.PLATFORM, state="AL", county_fips="01049")  # fmt: skip
    with pytest.raises(di.SearchRefused, match="not a result"):
        a.search(DAY)


# --- BIS The Lookup, Kentucky layout ----------------------------------------------------------

BK_BASE = "https://ky.test/landrecords/"
BK_MENU = (
    '<form method="post" id="davidson_form"><input class="form-control" type="text"'
    ' name="both_last_name"/><input type="checkbox" name="instType[DEEDS]" value="DEEDS"/>'
    '<input type="checkbox" name="instDocType[$k][DEED]" value="DEED"/></form>'
)


def _bk_row(number: int, kind: str, refs: tuple[int, ...] = (), amount: str = "",
            filed: str = "2025/06/02") -> str:  # fmt: skip
    links = "".join(f"<a href='javascript: loadDetailsScreen(\"{r}\")'>9/9-MTG</a><br>"
                    for r in refs)  # fmt: skip
    cells = ("", "1471/456", filed, "TESTOWNER ANNE<br/><br/>TESTOWNER BOB<br/><br/>",
             "TESTOWNER BANK<br/><br/>", kind, "LOT 1 TEST SUBDIVISION",
             links, amount, "TIF")  # fmt: skip
    return f'<tr id="{number}" class="">' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def _bk_adapter(answers: list[str]) -> tuple[bd.BisKentucky, FakeSite]:
    left = list(answers)

    def site(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        assert url == BK_BASE + "index.php"
        if method == "GET":
            return 200, BK_MENU
        assert form["start_date"] == form["end_date"] and form["InstGroupSelect"] == "DocType"
        assert form["instDocType[ALL]"] == "ALL" and form["instDocType[$k][DEED]"] == "DEED"
        assert form["instType[DEEDS]"] == "DEEDS" and form["both_last_name"] == ""
        return 200, left.pop(0)

    fake = FakeSite(site)
    config = dataclasses.replace(CONFIG, platform=bd.PLATFORM, base_url=BK_BASE, state="KY",
                                 county_fips="21101")  # fmt: skip
    cls = type("K", (bd.BisKentucky,), {"source_id": config.source_id, "config": config})
    client = PoliteClient(min_interval_s=0, retries=0, transport=fake.get,
                          post_transport=fake.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), fake


def test_bis_kentucky_reads_rows_and_keeps_only_earlier_references() -> None:
    page = "Record Count: 2" + _bk_row(2025005023, "Mortgage Release", (2024010510, 2026000001))
    a, _ = _bk_adapter([page + _bk_row(2025005036, "Deed", (), "$300,000.00")])
    found = a.search(DAY)
    assert (found.total, found.read, found.cap, found.pages) == (2, 2, None, 1)
    release, deed = found.docs
    assert (release["number"], release["filed"], release["code"]) == (
        "2025005023", "06/02/2025", "MORTGAGE RELEASE")  # fmt: skip
    assert (release["book"], release["page"]) == ("1471", "456")
    assert release["grantors"] == ["TESTOWNER ANNE", "TESTOWNER BOB"]
    assert release["grantees"] == ["TESTOWNER BANK"]
    assert release["refs"] == ["2024010510"]  # the site also lists later documents
    assert (release["amount"], deed["amount"]) == (None, "$300,000.00")


def test_bis_kentucky_opens_the_menu_again_once_then_refuses() -> None:
    a, _ = _bk_adapter(["<p>Search</p>", "Record Count: 0"])
    assert (a.search(DAY).total, a.search_url) == (0, BK_BASE)
    b, _ = _bk_adapter(["<p>Search</p>", "<p>Search</p>"])
    with pytest.raises(di.SearchRefused, match="not a results page"):
        b.search(DAY)
    c, _ = _bk_adapter(["Record Count: 1" + _bk_row(1, "DEED", filed="2025/06/03")])
    with pytest.raises(di.SearchRefused, match="another day"):
        c.search(DAY)
    d, _ = _bk_adapter(["Record Count: 1"])
    with pytest.raises(di.SearchRefused, match="no row read"):
        d.search(DAY)


def test_bis_davidson_layout_is_a_known_one(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _raw(platform=bd.PLATFORM, state="KY", county_fips="21101", layout="kentucky")
    monkeypatch.setattr(bd, "platform_configs", lambda _p: [raw])
    (cls,) = bd.bis_davidson_adapters()
    assert issubclass(cls, bd.BisKentucky)
    raw["layout"] = "ohio"
    with pytest.raises(ValueError, match="layout ohio is not one"):
        bd.bis_davidson_adapters()


# --- Tyler EagleWeb, liber and page rows ------------------------------------------------------

EL_BASE = "https://mi.test/recorder/"


def _el_row(number: int, kind: str, page: int, grantee: str = "TESTOWNER BOB",
            filed: str = "06/02/2025") -> str:  # fmt: skip
    return (
        f'<tr class="odd"><td><strong>{kind}<br/> {number}</strong></td><td>'
        f"<a href='../eagleweb/viewDoc.jsp?node=DOC{number}'><b>{filed} 08:27:12 AM Liber: 4387"
        f" Page: {page}</b> <table><tr><td><b>Grantor:</b> TESTOWNER ANNE, TESTOWNER LLC </td>"
        f"<td>LOT 1 TEST SUBDIVISION, Parcel: 00-000 </td></tr><tr><td><b>Grantee:</b> {grantee}"
        "</td></tr></table></a></td></tr>"
    )


def _el_adapter(rows: str, total: int) -> ewb.EagleWebLiber:
    def site(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        path = url.removeprefix(EL_BASE)
        if path == "web/splash.jsp":
            return 200, "DISCLAIMER"
        if path == "web/login.jsp":
            return 200, '<form action="../web/loginPOST.jsp;jsessionid=1"></form>'
        if path.startswith("web/loginPOST.jsp"):
            assert form["guest"] == "true"
            return 200, ('<input name="RecordingDateIDStart">'
                         '<input name="docTypeTotal" value="9">')  # fmt: skip
        # Document pages carry a reCAPTCHA: nothing but the day search is asked for.
        assert path == "eagleweb/docSearchPOST.jsp"
        return 200, f"<b>*{total} results</b><table>{rows}</table>"

    fake = FakeSite(site)
    config = dataclasses.replace(CONFIG, platform=ewb.PLATFORM, base_url=EL_BASE, state="MI",
                                 county_fips="26121")  # fmt: skip
    cls = type("L", (ewb.EagleWebLiber,), {"source_id": config.source_id, "config": config})
    client = PoliteClient(min_interval_s=0, retries=0, transport=fake.get,
                          post_transport=fake.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client)


def test_eagleweb_liber_reads_the_row_and_drops_a_cut_name() -> None:
    rows = _el_row(1, "WARRANTY DEED", 979) + _el_row(
        3, "QUIT CLAIM DEED", 981, "TESTOWNER BOB, TESTOW..."
    )
    found = _el_adapter(rows, 2).search(DAY)
    assert (found.total, found.read, found.pages) == (2, 2, 1)
    deed, cut = found.docs
    assert (deed["number"], deed["key"], deed["book"], deed["page"], deed["code"]) == (
        "1", "L4387-979", "4387", "979", "WARRANTY DEED")  # fmt: skip
    assert deed["grantors"] == ["TESTOWNER ANNE", "TESTOWNER LLC"]
    assert deed["grantees"] == cut["grantees"] == ["TESTOWNER BOB"]
    assert deed["legal"] == ["LOT 1 TEST SUBDIVISION, Parcel: 00-000"]
    assert (deed["split_ambiguous"], cut["split_ambiguous"]) == (False, True)


def test_eagleweb_liber_refuses_an_answer_it_cannot_read() -> None:
    with pytest.raises(di.SearchRefused, match="another day"):
        _el_adapter(_el_row(1, "DEED", 979, filed="06/03/2025"), 1).search(DAY)
    with pytest.raises(di.SearchRefused, match="no row read"):
        _el_adapter("", 3).search(DAY)


def test_muskegon_is_held_out_after_the_recaptcha() -> None:
    assert ewb.eagleweb_liber_adapters() == ()
    raw = yaml.safe_load((CONFIG_DIR / "recorders/mi.muskegon.recorder_index.yaml").read_text())
    assert raw["enabled"] is False
    assert "HELD: this site serves a CAPTCHA" in raw["terms"]["summary"]


def test_eagleweb_liber_configs_name_a_known_style(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _raw(platform=ewb.PLATFORM, state="MI", county_fips="26121", name_style="sideways",
               date_field="RecordingDateID")  # fmt: skip
    monkeypatch.setattr(ewb, "platform_configs", lambda _p: [raw])
    with pytest.raises(ValueError, match="name_style sideways"):
        ewb.eagleweb_liber_adapters()


# ---- eagleweb_filing (NE Lancaster) ------------------------------------------------------

EW_FORM = '<input name="FilingDateStart"/><input type="hidden" name="docTypeTotal" value="212"/>'


def _ew_row(number: str, kind: str, grantor: str, grantee: str, last: str) -> str:
    return (f'<tr class="odd"><td><a href="x"><strong>{kind}<br/>{number}</strong></a></td><td>'
            f'<a href="x"><table><tr><td><b>Mon Jun 02 08:00:14 CDT 2025</b></td>'
            f'<td><b>Grantor:</b> {grantor}</td><td><b>Grantee:</b> {grantee}</td></tr>'
            f'<tr><td valign="top" colspan="2">LOT 1 TEST SUB</td></tr></table>{last}</a></td>'
            "</tr>")  # fmt: skip


def _ew_site(total: int, rows: list[str], fail_first: bool = False) -> Handler:
    seen = {"posts": 0}

    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("splash.jsp"):
            return 200, "<a>notice</a>"
        if url.endswith("login.jsp"):
            return 200, '<form action="../web/loginPOST.jsp;jsessionid=1">Public Login</form>'
        if "loginPOST" in url:
            assert form == {"submit": "Public Login", "guest": "true"}
            return 200, EW_FORM
        if url.endswith("docSearchPOST.jsp"):
            seen["posts"] += 1
            assert (form["FilingDateStart"], form["FilingDateEnd"]) == ("06/02/2025", "06/02/2025")
            assert form["docTypeTotal"] == "212"
            if fail_first and seen["posts"] == 1:
                return 200, "<p>Please log in</p>"
            return 200, (f'<p>*{total} items</p><a href="docSearchResults.jsp?searchId=7&page=2">'
                         f"</a><table>{rows[0]}</table>")  # fmt: skip
        assert (form["searchId"], form["page"]) == ("7", "2")
        return 200, f"<table>{rows[1]}</table>"

    return handler


EW_ROWS = [
    _ew_row("2025017012", "Deed of Trust", "OWNER TEST &amp; HSB, OWNER ANN", "TESTBANK",
            "FA$260,000.00&nbsp; $260,000.00"),
    _ew_row("2025017013", "Deed of Reconveyance", "TESTBANK", "OWNER TEST, ...",
            "2022-041638, 2022-041639"),
]  # fmt: skip


def test_eagleweb_filing_pages_and_reads_amounts_and_refs() -> None:
    a, _site = _adapter(ew.EagleWebFiling, _ew_site(2, EW_ROWS))
    s = a.search(DAY)
    assert (s.total, s.read, s.pages) == (2, 2, 2)
    dot, rec = s.docs
    assert (dot["code"], dot["filed"], dot["printed_amount"]) == (
        "DEED OF TRUST", "06/02/2025", "260,000.00")  # fmt: skip
    assert (dot["grantors"], dot["grantees"]) == (["OWNER TEST", "OWNER ANN"], ["TESTBANK"])
    assert dot["legal"] == ["LOT 1 TEST SUB"] and not dot["cut"]
    assert rec["refs"] == ["2022041638", "2022041639"]
    assert rec["cut"] and rec["grantees"] == ["OWNER TEST"]


def test_eagleweb_filing_logs_in_again_once_when_the_session_expired() -> None:
    a, site = _adapter(ew.EagleWebFiling, _ew_site(2, EW_ROWS, fail_first=True))
    assert a.search(DAY).read == 2
    assert sum("loginPOST" in url for _m, url, _f in site.calls) == 2


def test_eagleweb_filing_never_loads_a_deeds_stamp_tax_as_its_price() -> None:
    codes = {"DEED": CODES["DEED"], "DEED OF TRUST": CODES["D/T"],
             "REC": CodeSpec("RELEASE", "trustee", "borrower", "releases", "REC")}  # fmt: skip
    a, _site = _adapter(ew.EagleWebFiling, _ew_site(0, EW_ROWS), codes=codes)
    more = {"printed_amount": "585.00", "refs": [], "cut": False}
    out = _norm(a, _body([
        {**_doc("2025000001", "DEED", ["OWNER A"], ["OWNER B"]), **more},
        {**_doc("2025000002", "DEED OF TRUST", ["OWNER B"], ["TESTBANK"]), **more},
        {**_doc("2025000003", "REC", ["TESTBANK"], ["OWNER B"]), **more,
         "refs": ["2022000009"], "cut": True}]))  # fmt: skip
    by = {i["doc_type"]: i for i in _of(out, "instrument")}
    assert by["DEED"]["consideration"] is None and by["DEED"]["principal_amount"] is None
    assert by["DEED_OF_TRUST"]["principal_amount"] == Decimal("585.00")
    assert [r["ref_type"] for r in _of(out, "instrument_ref")] == ["releases"]
    assert [d["issue_code"] for d in _of(out, "data_issue")] == ["party_list_truncated"]


# --- Tyler EagleWeb public login ---------------------------------------------------------------

EWL_BASE = "https://records.test/recorder/"
EWL_LOGIN = '<form method="post" action="../web/loginPOST.jsp;jsessionid=A1">'
EWL_FORM = """<form action="../eagleweb/docSearchPOST.jsp">
<input class="text calendar" type="text" name="RecDateIDStart" value="02/21/1883" />
<input type="hidden" name="docTypeTotal" value="1077"></form>"""


def _ewl_row(kind: str, number: str, body: str, css: str = "even") -> str:
    link = f"<a href='../eagleweb/viewDoc.jsp?node=DOC{number}'>"
    first = f"<td><strong>{link}{kind}<br/> {number}</a></strong></td>"
    return f"<tr class='{css}'> {first} <td><a href='x'>{body}</a></td></tr>".replace("'", '"', 2)


# Garfield's row: labels in bold, names in table cells.
EWL_CELLS = _ewl_row(
    "Release Of Deed Of Trust",
    "1007486",
    "<b>Rec Date: </b>06/02/2025 08:25:10 AM&nbsp;<b>BookPage: </b> &nbsp;<b> Related: </b> "
    '900001, 900002<table><tr><td width="50%"><b>Grantor: </b> TESTOWNER BANK N A</td>'
    '<td width="50%"><b>Grantee: </b> TESTA, ANN B, TESTC, CARL</td></tr><tr><td><b>Notes: </b>'
    "&nbsp;</td><td><b>Legal: </b>Section: 1 TEST&nbsp;</td></tr></table>",
)
# Its other row: names in bold after plain labels.
EWL_BOLD = _ewl_row(
    "Statement Of Authority",
    "1007487",
    "06/02/2025 08:28:47 AM <br>Grantor: <b>TESTOWNER LLC</b><br>Grantee: <b>TESTD</b>",
    "odd",
)
# Washington's row: From and To, a subdivision line, no commas inside a name.
EWL_FROM_TO = _ewl_row(
    "Trust Deed",
    "20250019080",
    "&nbsp;&nbsp;06/02/2025 08:05:20 AM,&nbsp;<b>Parcel Number:&nbsp;<font>X-1</font></b>&nbsp;"
    'Related:&nbsp;<table><tr><td width="50%"><b>From:</b> TESTA ANN, TESTB BEN</td>'
    '<td width="50%"><b>To:</b> TESTOWNER BANK</td></tr><tr><td><b>Subdivision: TEST 1 (T) '
    "Lot: 88</b>&nbsp;</td><td><b></b>&nbsp;</td></tr></table>",
)


def _ewl_page(total: int, *rows: str) -> str:
    link = '<a href="docSearchResults.jsp?searchId=3&amp;page=2">2</a>'
    return f"<h1><span>*{total} results</span></h1>{link}<table>{''.join(rows)}</table>"


def _ewl_adapter(handler: Handler, style: str = "last_comma_first"
                 ) -> tuple[ewg.EagleWebGuest, FakeSite]:  # fmt: skip
    base = type("E", (ewg.EagleWebGuest,), {"date_field": "RecDateID", "name_style": style})
    a, site = _adapter(base, handler, base_url=EWL_BASE, state="CO", county_fips="08045")
    assert isinstance(a, ewg.EagleWebGuest)
    return a, site


def test_eagleweb_guest_logs_in_once_as_guest_and_reads_every_page() -> None:
    def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        if url.endswith("splash.jsp"):
            return 200, "DISCLAIMER"
        if url.endswith("login.jsp"):
            return 200, EWL_LOGIN
        if "loginPOST" in url:
            assert form == {"submit": "Public Login", "guest": "true"}
            return 200, EWL_FORM
        if url.endswith("docSearchPOST.jsp"):
            assert form == {"RecDateIDStart": "06/02/2025", "RecDateIDEnd": "06/02/2025",
                            "AllDocuments": "ALL", "docTypeTotal": "1077"}  # fmt: skip
            return 200, _ewl_page(2, EWL_CELLS)
        assert form == {"searchId": "3", "page": "2"}
        return 200, _ewl_page(2, EWL_BOLD)

    a, site = _ewl_adapter(handler)
    found = a.search(DAY)
    assert (found.total, found.read, found.pages) == (2, 2, 2)
    a.new_session()
    a.search(DAY)
    assert sum("loginPOST" in url for _, url, _ in site.calls) == 1  # one session, many days
    release, authority = found.docs
    assert release["code"] == "RELEASE OF DEED OF TRUST" and release["number"] == "1007486"
    assert release["refs"] == ["900001", "900002"] and release["legal"] == ["Section: 1 TEST"]
    assert release["grantors"] == ["TESTOWNER BANK N A"]
    assert release["grantees"] == ["TESTA, ANN B", "TESTC, CARL"]
    assert not release["split_ambiguous"]
    assert authority["grantors"] == ["TESTOWNER LLC"] and authority["grantees"] == ["TESTD"]
    assert authority["split_ambiguous"]  # one word alone: a last name or a company
    issues = [i["issue_code"] for i in _of(_norm(a, _body(found.docs)), "data_issue")]
    assert issues.count("party_list_split_ambiguous") == 1


def test_eagleweb_guest_logs_in_again_once_then_refuses() -> None:
    def expired(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
        return 200, EWL_FORM if "loginPOST" in url else EWL_LOGIN

    a, site = _ewl_adapter(expired)
    with pytest.raises(di.SearchRefused, match="no result count"):
        a.search(DAY)
    assert sum("loginPOST" in url for _, url, _ in site.calls) == 2
    b, _ = _ewl_adapter(lambda m, u, f: (200, "<html></html>"))
    with pytest.raises(di.SearchRefused, match="no public login form"):
        b.search(DAY)
    c, _ = _ewl_adapter(lambda m, u, f: (200, EWL_LOGIN))
    with pytest.raises(di.SearchRefused, match="did not open the search"):
        c.search(DAY)


def test_eagleweb_guest_refuses_rows_of_another_day_and_reads_an_empty_day() -> None:
    def answer(page: str) -> Handler:
        def handler(method: str, url: str, form: dict[str, str]) -> tuple[int, str]:
            if url.endswith("docSearchPOST.jsp"):
                return 200, page
            return 200, EWL_FORM if "loginPOST" in url else EWL_LOGIN

        return handler

    a, _ = _ewl_adapter(answer(_ewl_page(1, EWL_CELLS)))
    with pytest.raises(di.SearchRefused, match="another day"):
        a.search(date(2025, 6, 3))
    b, _ = _ewl_adapter(answer(_ewl_page(0)))
    empty = b.search(DAY)
    assert (empty.total, empty.docs, empty.pages) == (0, [], 1)


def test_eagleweb_guest_plain_names_split_at_every_comma() -> None:
    (doc,) = ewg.parse_rows(_ewl_page(1, EWL_FROM_TO), "plain")
    assert doc["grantors"] == ["TESTA ANN", "TESTB BEN"]
    assert doc["grantees"] == ["TESTOWNER BANK"] and doc["refs"] == []
    assert doc["legal"] == ["TEST 1 (T) Lot: 88"] and not doc["split_ambiguous"]


@pytest.mark.parametrize(
    ("joined", "names", "guessed"),
    [
        ("TESTA, ANN, TESTB, BEN, JR", ["TESTA, ANN", "TESTB, BEN, JR"], False),
        ("TESTA, ANN TRUSTEE, TEST FAMILY TRUST", ["TESTA, ANN TRUSTEE", "TEST FAMILY TRUST"],
         False),
        ("TEST HOLDINGS, LLC, TESTA, ANN", ["TEST HOLDINGS, LLC", "TESTA, ANN"], False),
        ("DE TESTA, ANN", ["DE TESTA, ANN"], True),
        ("MERS, TEST BANK", ["MERS", "TEST BANK"], False),
        ("TESTA", ["TESTA"], True),
        ("", [], False),
    ],
)  # fmt: skip
def test_eagleweb_guest_pairs_last_and_first_names(
    joined: str, names: list[str], guessed: bool
) -> None:
    assert ewg.pair_names(joined) == (names, guessed)


def test_eagleweb_guest_configs_name_a_known_style() -> None:
    styles = {c.source_id: (c.date_field, c.name_style) for c in ewg.eagleweb_guest_adapters()
              if issubclass(c, ewg.EagleWebGuest)}  # fmt: skip
    assert styles["co.garfield.recorder_index"] == ("RecDateID", "last_comma_first")
    assert styles["ut.washington.recorder_index"] == ("RecordingDateID", "plain")
