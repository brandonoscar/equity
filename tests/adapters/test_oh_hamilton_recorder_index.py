"""Hamilton County (OH) Recorder's Acclaim Record Date index: form postback + JSON grid.
Offline."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.oh import hamilton_recorder_index as m
from equity.adapters.oh.hamilton_recorder_index import (
    GRID_URL,
    SEARCH_URL,
    CaptchaRequired,
    HamiltonRecorderIndex,
    captcha_required,
    load_config,
    parse_grid,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.schema.enums import DOC_TYPES

AT = datetime(2026, 12, 11, 18, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "oh.hamilton.recorder_index"
ROLES = {"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary", "creditor",
         "debtor", "assignor", "assignee", "owner", "other"}  # fmt: skip
PATTERN = load_config().parcel_pattern

SWITCH_OFF = "function doSearch() { if (false === true) { grecaptcha.execute(); } submit(); }"
SWITCH_ON = "function doSearch() { if (true === true) { grecaptcha.execute(); } submit(); }"


def _form(switch: str = SWITCH_OFF, released: str = "12/09/2026") -> str:
    return (
        '<html><script src="https://www.google.com/recaptcha/api.js?render=k"></script>'
        f"<script>{switch}</script><form><input name='Date'></form>"
        f"<div>Released through date: {released} As of 12/10/2026 6:43:07 PM</div></html>"
    )


def _results(switch: str = SWITCH_OFF) -> str:
    return f'<html><script>{switch}</script><div id="SearchResultGrid"></div></html>'


def _raw(
    n: int | str,
    doc_type: str,
    p1: str = "",
    p2: str = "",
    *,
    parcel: str = "",
    day: str = "2026/12/01",
    legal: str | None = None,
    series8: str | None = None,
    item: int | None = None,
    unverified: bool = False,
    book_page: str | None = None,
) -> dict[str, Any]:
    inst = n if isinstance(n, str) else f"2026-{n:07d}"
    return {
        "InstrumentNumber": inst,
        "RecordDate": day,
        "BookPage": book_page if book_page is not None else f"15802/{n}",
        "DocTypeDescription": doc_type,
        "DirectName": p1,
        "IndirectName": p2,
        "ParcelNumber": parcel,
        "DocLegalDescription": legal,
        "Series8Data": series8,
        "U": "U" if unverified else "",
        "Comments2": "",
        "TransactionItemId": item if item is not None else (n if isinstance(n, int) else None),
        "OtherField": "dropped",
    }


def _grid(rows: list[dict[str, Any]], total: int | None = None) -> bytes:
    body = {"Data": rows, "Total": len(rows) if total is None else total,
            "AggregateResults": None, "Errors": None}  # fmt: skip
    return json.dumps(body).encode()


class FakeAcclaim:
    """The form (GET), the day search (POST) and the grid pages (POST), one session."""

    def __init__(
        self,
        rows: list[dict[str, Any]],
        *,
        form: str | None = None,
        results: str | None = None,
        grid_status: int = 200,
        grid_body: bytes | None = None,
    ) -> None:
        self.rows = rows
        self.form = _form() if form is None else form
        self.results = _results() if results is None else results
        self.grid_status, self.grid_body = grid_status, grid_body
        self.gets: list[str] = []
        self.posts: list[tuple[str, dict[str, str]]] = []
        self.total_bump = 0

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        assert "User-Agent" in headers
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        assert url == SEARCH_URL
        return 200, self.form.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        fields = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.posts.append((url, fields))
        if url == SEARCH_URL:
            return 200, self.results.encode(), "text/html"
        assert url == GRID_URL
        if self.grid_body is not None:
            return self.grid_status, self.grid_body, "application/json"
        page, size = int(fields["page"]), int(fields["pageSize"])
        total = len(self.rows) + (self.total_bump if page > 1 else 0)
        return 200, _grid(self.rows[(page - 1) * size : page * size], total), "application/json"


def _adapter(
    t: FakeAcclaim, first_day: date | None = None, page_size: int | None = None
) -> HamiltonRecorderIndex:
    client = PoliteClient(min_interval_s=0, retries=0, transport=t.get, post_transport=t.post,
                          sleep=lambda _s: None, now=lambda: AT)  # fmt: skip
    a = HamiltonRecorderIndex(client=client)
    if first_day is not None:
        a.config = dataclasses.replace(a.config, first_day=first_day)
    if page_size is not None:
        a.config = dataclasses.replace(a.config, page_size=page_size)
    return a


def _body(rows: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {"day": "2026-12-01", "released_through": "2026-12-09", "total": len(rows),
            "missing": 0, "excluded": 0, "rows": [m.grid_row(r) for r in rows],
            **extra}  # fmt: skip


def _norm(body: Mapping[str, Any], at: datetime = AT) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(HamiltonRecorderIndex.source_id, SEARCH_URL, at, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in HamiltonRecorderIndex().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _issues(out: list[tuple[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    return {r["issue_code"]: r["detail"] for r in _of(out, "data_issue")}


def test_helpers() -> None:
    assert m.type_keys(" deed\t(rl) ") == ("DEED (RL)", "DEED")
    assert m.type_keys("SATISFACTIONS ON SEPARATE INSTRUMENT (RL) (RL)")[1] == (
        "SATISFACTIONS ON SEPARATE INSTRUMENT (RL)"
    )
    assert m.type_keys("MORTGAGE") == ("MORTGAGE",)
    assert m.record_day("2026/12/01") == date(2026, 12, 1)
    assert m.record_day("12/01/2026 08:00") == date(2026, 12, 1)
    assert m.record_day("2026/02/30") is None and m.record_day("") is None
    assert m.parcel_uid("591-0025-0068-00", PATTERN) == "39061-059100250068"
    assert m.parcel_uid("046-0A04-0085-00", PATTERN) == "39061-00460A040085"
    assert m.parcel_uid("1060003012300", PATTERN) == "39061-010600030123"  # no dashes
    odd_numbers = ("073-0002-0237-90", "590-193-53", "550-0080-0252-00 (& 396 CONS.)")
    for odd in (*odd_numbers, "540-111-394", "570-30-244"):
        assert m.parcel_uid(odd, PATTERN) is None, odd
    assert m.no_parcel("") and m.no_parcel("000-0000-0000-00") and not m.no_parcel("590-193-53")
    assert m.book_page("15802/1") == ("15802", "1") and m.book_page("") == (None, None)
    assert m.book_page("/1") == (None, None)
    assert m.recorded_seq("2026-0096446", date(2026, 12, 1)) == 2026 * 10_000_000 + 96446
    assert m.recorded_seq("05-0086920", date(2005, 6, 1)) == 2005 * 10_000_000 + 86920
    assert m.recorded_seq("", date(2005, 6, 1)) is None
    assert m.doc_key({"instrument": "2026-1", "item_id": 5}) == "2026-1"
    assert m.doc_key({"instrument": "", "item_id": 5}) == "item-5"
    assert m.doc_key({"instrument": "", "item_id": None}) == ""
    assert m.released_through(_form()) == date(2026, 12, 9)
    assert m.released_through("<html></html>") is None
    assert m.released_through("Released through date: 13/45/2026") is None
    assert m.legal_text('<a onclick="GetLegalDescriptionSearchResults(1)">LOT 5 &amp; 6</a>') == (
        "LOT 5 & 6"
    )
    assert m.legal_text('<a onclick="DisplaySeries8Image(1)">57/454</a>') == ""
    assert m.legal_text("NO LEGAL (SUNDRIES) ,") == "" and m.legal_text(None) == ""


def test_config_maps_to_known_vocabularies() -> None:
    cfg = load_config()
    assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert cfg.min_interval_s >= 1.0 and cfg.page_size == 500
    assert not set(cfg.types) & cfg.other_types
    assert not (set(cfg.types) | cfg.other_types) & cfg.exclude_types
    for key, spec in cfg.types.items():
        assert spec.doc_type in DOC_TYPES, key
        assert {spec.party1, spec.party2} <= ROLES, key
    assert cfg.spec("MORTGAGE") == m.DocSpec("MORTGAGE", "borrower", "lender")
    assert cfg.spec("MORTGAGE (RL)") == cfg.spec("MORTGAGE")
    assert cfg.spec("RELEASE") == m.DocSpec("RELEASE", "borrower", "lender")
    assert cfg.spec("FEDERAL TAX LIEN") == m.DocSpec("TAX_LIEN_FEDERAL", "debtor", "creditor")
    assert cfg.spec("RELEASE OF FEDERAL TAX LIEN") == m.DocSpec("RELEASE", "debtor", "creditor")
    bwc = cfg.spec("BUREAU OF WORKMENS COMPENSATION")
    assert bwc is not None and bwc.doc_type == "STATUTORY_LIEN"
    assert cfg.spec("NOTICE OF COMMENCEMENT") == m.DocSpec("OTHER", "owner", "other")
    assert cfg.spec("NO SUCH TYPE") is None
    assert cfg.excluded("CHILD SUPPORT LIEN") and cfg.excluded("divorce decree (RL)")
    assert cfg.excluded("DEATH CERTIFICATE * REG/UNREG * DISPLAY ONLY")
    assert not cfg.excluded("MORTGAGE")
    terms = cfg.terms
    assert terms["checked_on"] and terms["robots_checked_on"] and terms["cost_model"] == "free"
    assert terms["owner_decision"].startswith("2026-12-11: owner allowed search-form postbacks")
    assert len(terms["owner_questions"]) == 1  # the old-path robots question
    assert by_source_id("oh.hamilton.recorder_index") is HamiltonRecorderIndex


def test_parse_grid() -> None:
    legal = '<a onclick="GetLegalDescriptionSearchResults(7)">LOT 12 TEST SUBDIVISION</a>'
    rows = [
        _raw(96446, "MORTGAGE", "TESTOWNER A", "TEST BANK NA", legal=legal, item=11),
        _raw("", "PLAT", "TEST DEVELOPER LLC", book_page="392/91", item=12,
             legal='<a onclick="DisplaySeries8Image(1)">57/454</a>', series8="57/454|33312843"),
    ]  # fmt: skip
    total, parsed = parse_grid(_grid(rows, total=511))
    assert total == 511
    assert parsed[0] == {
        "instrument": "2026-0096446",
        "recorded": "2026/12/01",
        "book_page": "15802/96446",
        "doc_type": "MORTGAGE",
        "party1": "TESTOWNER A",
        "party2": "TEST BANK NA",
        "parcel": "",
        "legal": "LOT 12 TEST SUBDIVISION",
        "series8": "",
        "unverified": False,
        "status": "",
        "item_id": 11,
    }
    assert parsed[1]["instrument"] == "" and parsed[1]["legal"] == ""
    assert parsed[1]["series8"] == "57/454" and parsed[1]["item_id"] == 12
    with pytest.raises(RuntimeError, match="not JSON"):
        parse_grid(b"<html>Server Error</html>")
    with pytest.raises(RuntimeError, match="errors"):
        parse_grid(json.dumps({"Data": [], "Total": 0, "Errors": ["boom"]}))
    with pytest.raises(RuntimeError, match="no Total"):
        parse_grid(json.dumps({"Data": []}))
    with pytest.raises(RuntimeError, match="unexpected"):
        parse_grid(json.dumps([1, 2]))
    with pytest.raises(CaptchaRequired):
        parse_grid(b'<html><div class="g-recaptcha" data-sitekey="k"></div></html>')
    with pytest.raises(CaptchaRequired):
        parse_grid(json.dumps({"Data": [], "Total": 0, "Errors": ["Captcha is required"]}))


def test_captcha_required() -> None:
    assert not captcha_required(_form())
    assert captcha_required(_form(SWITCH_ON))
    assert captcha_required("<script>grecaptcha.execute();</script>")  # no switch: counts as on
    assert captcha_required('<div class="g-recaptcha" data-sitekey="k"></div>')
    assert captcha_required("Please verify you are human")
    assert captcha_required("reCAPTCHA verification failed")
    assert not captcha_required("<html>Search results</html>")


def test_fetch_pages_the_grid_and_keeps_documents() -> None:
    rows = [_raw(n, "MORTGAGE", f"TESTOWNER {n}", "TEST BANK NA", item=n) for n in range(1, 504)]
    rows[5] = _raw(6, "CHILD SUPPORT LIEN", "TESTOWNER CS", "TEST AGENCY", item=6)
    rows[7] = _raw(8, "DIVORCE DECREE (RL)", "TESTOWNER DD", "TESTOWNER DE", item=8)
    # A second index entry of instrument 10 (the registered-land entry) and a repeated row.
    rows.append(_raw(10, "MORTGAGE (RL)", "TESTOWNER 10B", "TEST BANK NA", item=10_000))
    rows.append(rows[0])
    t = FakeAcclaim(rows)
    a = _adapter(t)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert f.request == SEARCH_URL + "?day=2026-12-01"
    assert t.gets == [SEARCH_URL]
    assert t.posts[0] == (SEARCH_URL, {"Date": "12/01/2026", "IsRegisteredLand": "false"})
    grid_posts = [fields for url, fields in t.posts if url == GRID_URL]
    assert [p["page"] for p in grid_posts] == ["1", "2"]
    assert all(p["pageSize"] == "500" and p["sort"] == "InstrumentNumber-asc" for p in grid_posts)
    assert body["total"] == 505 and body["missing"] == 1  # one row came back on a later page
    assert body["excluded"] == 2 and body["released_through"] == "2026-12-09"
    kept = body["rows"]
    assert len(kept) == 502
    assert {r["doc_type"] for r in kept} == {"MORTGAGE", "MORTGAGE (RL)"}
    assert [r["item_id"] for r in kept[7:9]] == [10, 10_000]  # entries of one document together
    assert set(kept[0]) == {"instrument", "recorded", "book_page", "doc_type", "party1",
                            "party2", "parcel", "legal", "series8", "unverified", "status",
                            "item_id"}  # fmt: skip
    # The form is read once per adapter; limit keeps N documents of each type.
    f = a.fetch(FetchRequest({"day": "2026-12-01", "limit": "2"}))
    assert t.gets == [SEARCH_URL]
    assert [r["instrument"] for r in json.loads(f.content)["rows"]] == [
        "2026-0000001",
        "2026-0000002",
    ]


def test_fetch_stops_on_a_captcha_and_refuses_bad_days() -> None:
    rows = [_raw(1, "DEED", "TESTOWNER A", "TESTOWNER B", item=1)]
    t = FakeAcclaim(rows, form=_form(SWITCH_ON))
    with pytest.raises(CaptchaRequired, match="never attempted"):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    assert t.posts == []  # stopped before any search
    t = FakeAcclaim(rows, results=_results(SWITCH_ON))
    with pytest.raises(CaptchaRequired):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    assert [url for url, _ in t.posts] == [SEARCH_URL]  # no grid read after it
    t = FakeAcclaim(rows, grid_body=b'<div class="g-recaptcha"></div>', grid_status=403)
    with pytest.raises(CaptchaRequired):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(rows, grid_body=b"error", grid_status=500)
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(rows)
    with pytest.raises(RuntimeError, match="after the released-through date"):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-10"}))
    assert t.posts == []
    t = FakeAcclaim([_raw(1, "DEED", item=1, day="2026/11/30")])
    with pytest.raises(RuntimeError, match="holds a row of 2026-11-30"):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(rows, results="<html>No results</html>")
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim([_raw(n, "DEED", item=n) for n in range(1, 4)])
    t.total_bump = 1
    with pytest.raises(RuntimeError, match="total changed"):
        _adapter(t, page_size=2).fetch(FetchRequest({"day": "2026-12-01"}))


def test_partitions_need_the_owner_first_day() -> None:
    t = FakeAcclaim([])
    a = _adapter(t)
    first = list(a.partitions())
    assert first[0] == {"day": "2016-12-11"} and first[-1] == {"day": "2026-12-04"}
    assert len(first) == (date(2026, 12, 4) - date(2016, 12, 11)).days + 1
    a.config = dataclasses.replace(a.config, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    parts = list(_adapter(t, first_day=date(2026, 12, 1)).partitions())
    # Through 2026-12-04: index_lag_days (7) before the clock's 2026-12-11.
    assert parts == [{"day": "2026-12-01"}, {"day": "2026-12-02"}, {"day": "2026-12-03"},
                     {"day": "2026-12-04"}]  # fmt: skip
    assert t.gets == [] and t.posts == []


def test_normalize_roles_parcels_and_documents() -> None:
    legal = '<a onclick="GetLegalDescriptionSearchResults(7)">LOT 12 TEST SUBDIVISION</a>'
    rows = [
        _raw(1, "MORTGAGE", "TESTOWNER JANE", "TEST BANK NA", item=1),
        _raw(2, "RELEASE", "TESTOWNER JANE", "TEST BANK NA", item=2),
        _raw(3, "DEED", "TESTOWNER JANE", "TESTOWNER RICHARD", parcel="591-0025-0068-00",
             legal=legal, item=3),
        _raw(4, "FEDERAL TAX LIEN", "TESTOWNER JANE", item=4),
        _raw(5, "ASSIGNMENT", "TEST REGISTRY INC", "TEST BANK NA", item=5),
        _raw(6, "NOTICE OF COMMENCEMENT", "TESTOWNER JANE", "TEST BUILDER LLC", item=6),
        # Instrument 7: two index entries (registered land, a second Party 1, a VOID entry).
        _raw(7, "DEED (RL)", "TESTOWNER ANN", "TESTOWNER BOB", parcel="046-0A04-0085-00",
             item=70),
        _raw(7, "DEED", "TESTOWNER CAL", "TESTOWNER BOB", parcel="591-0025-0068-00", item=71),
        _raw(7, "DEED", "VOID", "", item=72),
        _raw("", "PLAT", "TEST DEVELOPER LLC", book_page="392/91", item=8,
             series8="57/454|33312843"),
        _raw(9, "CHILD SUPPORT LIEN", "TESTOWNER JANE", "TEST AGENCY", item=9),
    ]  # fmt: skip
    out = _norm(_body(rows))
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    uid = HamiltonRecorderIndex.source_id + ":"
    assert set(inst) == {uid + f"2026-000000{n}" for n in range(1, 8)} | {uid + "item-8"}
    mort = inst[uid + "2026-0000001"]
    assert mort["doc_type"] == "MORTGAGE" and mort["book"] == "15802" and mort["page"] == "1"
    assert mort["recorded_on"] == date(2026, 12, 1)
    assert mort["recorded_seq"] == 2026 * 10_000_000 + 1
    assert inst[uid + "2026-0000003"]["legal_desc_raw"] == "LOT 12 TEST SUBDIVISION"
    plat = inst[uid + "item-8"]
    assert plat["instrument_number"] is None and plat["recorded_seq"] is None
    assert (plat["book"], plat["page"]) == ("392", "91")
    assert plat["legal_desc_raw"] == "8TH SERIES 57/454"
    names = {r["party_id"]: r["raw_name"] for r in _of(out, "party")}
    roles = {
        (r["instrument_uid"].removeprefix(uid), names[r["party_id"]], r["role"], r["seq"])
        for r in _of(out, "instrument_party")
    }
    assert {
        ("2026-0000001", "TESTOWNER JANE", "borrower", 1),
        ("2026-0000001", "TEST BANK NA", "lender", 1),
        ("2026-0000002", "TESTOWNER JANE", "borrower", 1),
        ("2026-0000002", "TEST BANK NA", "lender", 1),
        ("2026-0000003", "TESTOWNER JANE", "grantor", 1),
        ("2026-0000003", "TESTOWNER RICHARD", "grantee", 1),
        ("2026-0000004", "TESTOWNER JANE", "debtor", 1),
        ("2026-0000005", "TEST REGISTRY INC", "assignor", 1),
        ("2026-0000005", "TEST BANK NA", "assignee", 1),
        ("2026-0000006", "TESTOWNER JANE", "owner", 1),
        ("2026-0000006", "TEST BUILDER LLC", "other", 1),
        ("2026-0000007", "TESTOWNER ANN", "grantor", 1),
        ("2026-0000007", "TESTOWNER CAL", "grantor", 2),
        ("2026-0000007", "TESTOWNER BOB", "grantee", 1),
        ("item-8", "TEST DEVELOPER LLC", "other", 1),
    } == roles
    assert "VOID" not in names.values() and "TEST AGENCY" not in names.values()
    keys = [(r["instrument_uid"], r["role"], r["seq"]) for r in _of(out, "instrument_party")]
    assert len(keys) == len(set(keys))  # the table's natural key
    parcels = {(r["instrument_uid"].removeprefix(uid), r["parcel_uid"], r["method"])
               for r in _of(out, "instrument_parcel")}  # fmt: skip
    assert parcels == {
        ("2026-0000003", "39061-059100250068", "index_parcel_id"),
        ("2026-0000007", "39061-00460A040085", "index_parcel_id"),
        ("2026-0000007", "39061-059100250068", "index_parcel_id"),
    }
    issues = {(r["record_key"], r["issue_code"]) for r in _of(out, "data_issue")}
    assert ("2026-0000001", "no_parcel_number") in issues  # a mortgage names a parcel
    assert ("2026-0000007", "conflicting_doc_types") not in issues  # DEED either way
    sources = _of(out, "source_record")
    assert len(sources) == 8 and len({s["source_record_id"] for s in sources}) == 8


def test_normalize_issues() -> None:
    rows = [
        _raw(1, "SOME NEW TYPE", "TESTOWNER A", item=1),
        _raw(2, "DEED", "TESTOWNER A", "TESTOWNER B", parcel="590-193-53", item=2),
        _raw(3, "MORTGAGE", "TESTOWNER A", "TEST BANK NA", unverified=True, item=3),
        _raw(4, "DEED", "TESTOWNER A", day="2026/12/12", item=4),
        _raw(5, "", "TESTOWNER A", item=5),
        _raw("", "PLAT", "TEST DEVELOPER LLC", book_page="", item=None),
        _raw(7, "MORTGAGE", "TESTOWNER A", "TEST BANK NA", parcel="000-0000-0000-00", item=7),
        _raw(8, "MORTGAGE", "TESTOWNER A", "TEST BANK NA", item=80),
        _raw(8, "DEED", "TESTOWNER A", "TESTOWNER B", item=81),
    ]
    rows[5]["TransactionItemId"] = None
    out = _norm(_body(rows, total=12, missing=3))
    by_key: dict[str, set[str]] = {}
    for r in _of(out, "data_issue"):
        by_key.setdefault(r["record_key"], set()).add(r["issue_code"])
    assert by_key["day-2026-12-01"] == {"day_rows_missing"}
    assert by_key["2026-0000001"] == {"unknown_doc_code"}
    assert by_key["2026-0000002"] == {"unparsable_parcel_number"}
    assert by_key["2026-0000003"] == {"index_unverified", "no_parcel_number"}
    assert by_key["2026-0000004"] == {"recorded_after_retrieval"}
    assert by_key["2026-0000005"] == {"missing_doc_type_or_recorded_date"}
    assert by_key["2026-0000007"] == {"no_parcel_number"}  # an all-zero number is none
    assert by_key["2026-0000008"] == {"conflicting_doc_types", "no_parcel_number"}
    [missing] = [k for k, v in by_key.items() if v == {"missing_instrument_number"}]
    assert missing.startswith("2026-12-01:")
    inst = {r["instrument_uid"].split(":", 1)[1]: r for r in _of(out, "instrument")}
    assert set(inst) == {"2026-0000001", "2026-0000002", "2026-0000003", "2026-0000007",
                         "2026-0000008"}  # fmt: skip
    assert inst["2026-0000001"]["doc_type"] == "OTHER"
    assert inst["2026-0000001"]["doc_type_raw"] == "SOME NEW TYPE"
    assert inst["2026-0000008"]["doc_type"] == "MORTGAGE"  # the first entry's type
    assert not _of(out, "instrument_parcel")
    details = {r["issue_code"]: r["detail"] for r in _of(out, "data_issue")}
    assert details["unparsable_parcel_number"]["parcels"] == ["590-193-53"]
    assert details["day_rows_missing"] == {"day": "2026-12-01", "total": 12, "missing": 3}


def test_health() -> None:
    t = FakeAcclaim([_raw(n, "DEED", item=n) for n in range(1, 12)])
    t.rows = t.rows * 11  # 121 rows: a full sample day
    report = _adapter(t).health()
    assert report.ok, report
    assert t.posts[0][1]["Date"] == m.HEALTH_DAY.strftime("%m/%d/%Y")
    t = FakeAcclaim([], form=_form(SWITCH_ON))
    report = _adapter(t).health()
    assert not report.ok and "CaptchaRequired" in report.detail


def test_source_row_and_scrub() -> None:
    a = _adapter(FakeAcclaim([]))
    row = a.source_row()
    assert row["source_id"] == "oh.hamilton.recorder_index" and row["jurisdiction"] == "39061"
    assert row["kind"] == "recorder" and row["terms_url"].startswith(m.BASE)
    legal = '<a onclick="GetLegalDescriptionSearchResults(7)">LOT 12 REAL SUBDIVISION</a>'
    body = _body([_raw(1, "DEED", "REAL NAME", "REAL CO LLC", legal=legal, item=1),
                  _raw(1, "DEED", "VOID", "", item=2)])  # fmt: skip
    scrubbed = json.loads(HamiltonRecorderIndex.scrub_fixture(canonical_json(body)))
    first, second = scrubbed["rows"]
    assert first["party1"].startswith("TESTOWNER ") and first["party1"] != "REAL NAME"
    assert first["party2"].startswith("TESTOWNER ") and first["party2"].endswith(" LLC")
    assert first["legal"] == "LOT 1 TEST SUBDIVISION"
    assert second["party1"] == "VOID" and second["party2"] == ""
    t = FakeAcclaim([])
    t.form = ""
    a = _adapter(t)
    a.client.transport = lambda url, headers, timeout: (
        (404, b"", "text/html") if url.endswith("/robots.txt") else (503, b"down", "text/html")
    )
    with pytest.raises(RuntimeError, match="HTTP 503"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))


def test_fixtures_are_scrubbed_and_load() -> None:
    files = sorted(FIX.glob("*.json"))
    assert len(files) >= 3
    cfg = load_config()
    tables: set[str] = set()
    for path in files:
        data = json.loads(path.read_text())
        assert data["released_through"] and data["missing"] == 0, path.name
        for r in data["rows"]:
            for col in ("party1", "party2"):
                assert not r[col] or r[col].startswith("TESTOWNER") or r[col] == "VOID", path.name
            assert r["legal"] in ("", "LOT 1 TEST SUBDIVISION"), path.name
            assert not cfg.excluded(r["doc_type"]), path.name
            assert cfg.spec(r["doc_type"]) is not None, r["doc_type"]
        f = Fetched(HamiltonRecorderIndex.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in HamiltonRecorderIndex().normalize(f)]
        tables |= {t for t, _ in out}
        assert "unknown_doc_code" not in _issues(out), path.name
    assert {"instrument", "instrument_party", "party", "instrument_parcel"} <= tables
