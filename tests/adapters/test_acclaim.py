"""The AcclaimWeb platform adapter (src/equity/adapters/acclaim.py) and its county configs
(config/recorders/*.yaml with platform: acclaim): disclaimer click-through, form postback,
Kendo and Telerik grids, book-type keys, case-number exclusions, amounts. Offline."""

from __future__ import annotations

import dataclasses
import html
import json
import operator
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs

import pytest

from equity.adapters import acclaim
from equity.adapters.acclaim import (
    AcclaimConfig,
    AcclaimRecorderIndex,
    CaptchaRequired,
    adapter_for,
    all_acclaim_adapters,
    load_config,
    record_time,
)
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.oh.hamilton_recorder_index import HamiltonRecorderIndex
from equity.adapters.registry import REGISTRY, by_source_id
from equity.adapters.rows import canonical_json
from equity.config import CONFIG_DIR
from equity.schema.enums import DOC_TYPES

AT = datetime(2026, 12, 11, 18, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
ROLES = {"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary", "creditor",
         "debtor", "assignor", "assignee", "owner", "other"}  # fmt: skip
OWNER_DECISION = (
    "2026-12-11: owner allowed search-form postbacks and disclaimer click-throughs "
    "(no login, no CAPTCHA)"
)
# source_id: (county FIPS, grid generation)
COUNTIES = {
    "sc.horry.recorder_index": ("45051", "kendo"),
    "ms.desoto.recorder_index": ("28033", "telerik"),
    "fl.santa_rosa.recorder_index": ("12113", "telerik"),
    "fl.duval.recorder_index": ("12031", "kendo"),
    "fl.brevard.recorder_index": ("12009", "telerik"),
    "fl.highlands.recorder_index": ("12055", "kendo"),
    "nj.hudson.recorder_index": ("34017", "telerik"),
    "sc.pickens.recorder_index": ("45077", "telerik"),
    "pa.dauphin.recorder_index": ("42043", "kendo"),
    "ca.nevada.recorder_index": ("06057", "kendo"),
    "co.eagle.recorder_index": ("08037", "telerik"),
    "co.grand.recorder_index": ("08049", "kendo"),
    "wa.chelan.recorder_index": ("53007", "telerik"),
    "wa.douglas.recorder_index": ("53017", "kendo"),
    "wa.pend_oreille.recorder_index": ("53051", "telerik"),
}
# The fixture and health day: 2026-12-01, except where the county releases its index about 120
# days late (index_lag_days 120).
SAMPLE_DAYS = {
    "wa.chelan.recorder_index": date(2026, 9, 1),
    "wa.douglas.recorder_index": date(2026, 9, 1),
}


def _day(sid: str) -> date:
    return SAMPLE_DAYS.get(sid, date(2026, 12, 1))


FORM = (
    '<html><form id="schfrm"><input name="RecordDate"></form>'
    "<div>Released through date: 12/09/2026</div></html>"
)


def _cfg(sid: str) -> AcclaimConfig:
    return load_config(f"recorders/{sid}.yaml")


def _ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> str:
    """ASP.NET's JSON date of a UTC time: '/Date(1796134147000)/'."""
    at = datetime(year, month, day, hour, minute, second, tzinfo=UTC)
    return f"/Date({int(at.timestamp() * 1000)})/"


def _raw(cfg: AcclaimConfig, **values: Any) -> dict[str, Any]:
    """One grid row in the county's own field names (stored keys as keyword arguments; a key
    the county has no column for is left out)."""
    row: dict[str, Any] = {field: "" for key, field in cfg.columns.items() if key != "item_id"}
    row[cfg.columns["recorded"]] = "2026/12/01"
    for key, value in values.items():
        if key in cfg.columns:
            row[cfg.columns[key]] = value
    row["TransactionId"] = 99  # a field the config does not keep
    return row


class FakeAcclaim:
    """One county's AcclaimWeb: the disclaimer and search POSTs, the form GET and the grid
    pages, in one session. `expire` search POSTs answer the disclaimer page (session lost)."""

    def __init__(
        self,
        cfg: AcclaimConfig,
        rows: list[dict[str, Any]],
        *,
        form: str = FORM,
        expire: int = 0,
        disclaimer_page: str = "<html>accepted</html>",
        search_page: str | None = None,
    ) -> None:
        self.cfg, self.rows, self.form, self.expire = cfg, rows, form, expire
        self.search_page = search_page
        self.disclaimer_page = disclaimer_page
        self.accepted = False
        self.gets: list[str] = []
        self.posts: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        assert "User-Agent" in headers
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        assert url == self.cfg.form_url
        assert self.accepted or self.cfg.disclaimer_url is None, "form read before the disclaimer"
        return 200, self.form.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        fields = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        self.posts.append((url, fields))
        cfg = self.cfg
        if url == cfg.disclaimer_url:
            assert fields == {"Disclaimer": "true"}
            self.accepted = True
            return 200, self.disclaimer_page.encode(), "text/html"
        if url == cfg.search_url:
            if self.expire:
                self.expire -= 1
                self.accepted = False
                link = f'<a href="/AcclaimWeb/{cfg.disclaimer_path}">Disclaimer</a>'
                return 200, link.encode(), "text/html"
            assert self.accepted or cfg.disclaimer_url is None
            if self.search_page is not None:
                return 200, self.search_page.encode(), "text/html"
            return 200, f'<div id="{cfg.results_marker}"></div>'.encode(), "text/html"
        assert url == cfg.grid_url
        size_key = "pageSize" if "pageSize" in fields else "size"
        page_no, size = int(fields["page"]), int(fields[size_key])
        grid: dict[str, Any] = {cfg.grid_data_key: self.rows[(page_no - 1) * size : page_no * size],
                                cfg.grid_total_key: len(self.rows)}  # fmt: skip
        return 200, json.dumps(grid).encode(), "application/json"


def _adapter(sid: str, t: FakeAcclaim | None = None, **changes: Any) -> AcclaimRecorderIndex:
    t = t or FakeAcclaim(_cfg(sid), [])
    client = PoliteClient(min_interval_s=0, retries=0, transport=t.get, post_transport=t.post,
                          sleep=lambda _s: None, now=lambda: AT)  # fmt: skip
    cls = by_source_id(sid)
    assert issubclass(cls, AcclaimRecorderIndex)
    a = cls(client=client)
    if changes:
        a.config = dataclasses.replace(a.config, **changes)
    return a


def _fetch_norm(
    sid: str, rows: list[dict[str, Any]], **changes: Any
) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    a = _adapter(sid, FakeAcclaim(_cfg(sid), rows), **changes)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    return json.loads(f.content), [(r.table, dict(r.row)) for r in a.normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def _issues(out: list[tuple[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    return {r["issue_code"]: r["detail"] for r in _of(out, "data_issue")}


def _roles(out: list[tuple[str, dict[str, Any]]], uid: str) -> dict[str, list[str]]:
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles: dict[str, list[str]] = {}
    for ip in _of(out, "instrument_party"):
        if ip["instrument_uid"] == uid:
            roles.setdefault(ip["role"], []).append(names[ip["party_id"]])
    return roles


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_county_configs(sid: str) -> None:
    cfg = _cfg(sid)
    fips, _ = COUNTIES[sid]
    assert cfg.source_id == sid and cfg.county == fips
    assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert cfg.min_interval_s >= 2 and cfg.index_lag_days >= 7 and cfg.page_size == 500
    # Kendo 2025 hosts (Highlands, Dauphin) show no disclaimer.
    assert cfg.disclaimer_url in (None, cfg.base_url + "search/Disclaimer")
    assert {s.doc_type for s in cfg.types.values()} <= set(DOC_TYPES)
    assert {r for s in cfg.types.values() for r in (s.party1, s.party2)} <= ROLES
    assert cfg.consideration_doc_types | cfg.amount_doc_types <= set(DOC_TYPES)
    assert not (set(cfg.types) & cfg.other_types)
    assert not ((set(cfg.types) | cfg.other_types) & cfg.exclude_types)
    terms = cfg.terms
    assert terms["owner_decision"] == OWNER_DECISION and terms["cost_model"] == "free"
    assert terms["url"] == cfg.base_url and "robots.txt" in terms["summary"]
    assert "Disclaimer" in terms["summary"] or "disclaimer" in terms["summary"]
    assert terms["checked_on"] and terms["robots_checked_on"] and terms["first_day_decision"]


def test_registry_has_one_adapter_per_county_config() -> None:
    # Every county YAML has its adapter (counties configured elsewhere included).
    paths = acclaim.config_files()
    sids = [load_config(p.relative_to(p.parents[1]).as_posix()).source_id for p in paths]
    assert len(sids) == len(set(sids))
    assert set(COUNTIES) | {"oh.hamilton.recorder_index"} <= set(sids)
    for sid in sids:
        cls = by_source_id(sid)
        assert issubclass(cls, AcclaimRecorderIndex) and cls.source_id == sid and cls in REGISTRY
        if sid != "oh.hamilton.recorder_index":
            assert cls.config_file == f"recorders/{sid}.yaml"
    assert by_source_id("oh.hamilton.recorder_index") is HamiltonRecorderIndex
    assert HamiltonRecorderIndex.fixture_placeholders() == frozenset({"VOID"})


def test_adapters_from_another_directory(tmp_path: Path) -> None:
    src = CONFIG_DIR / "recorders" / "fl.duval.recorder_index.yaml"
    text = src.read_text().replace("fl.duval.recorder_index", "zz.test.recorder_index")
    (tmp_path / "zz.test.recorder_index.yaml").write_text(text)
    (tmp_path / "not_acclaim.yaml").write_text("platform: other\n")
    classes = all_acclaim_adapters(directory=tmp_path)
    assert [c.source_id for c in classes] == ["zz.test.recorder_index"]
    assert classes[0].config_file == (tmp_path / "zz.test.recorder_index.yaml").as_posix()
    assert adapter_for(tmp_path / "zz.test.recorder_index.yaml")().config.county == "12031"


def test_load_config_refuses_bad_configs(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "recorders" / "fl.duval.recorder_index.yaml").read_text()
    cases = {
        "doc_type": (src.replace("{doc_type: JUDGMENT_LIEN,", "{doc_type: JUDGMENT,", 1),
                     "not in DOC_TYPES"),
        "book": (src.replace("amount_doc_types: []", "amount_doc_types: []\nbook_type_keys: true")
                 .replace("  book_type: BookType\n", ""), "book_type_keys needs"),
        "case": (src.replace("amount_doc_types: []", "amount_doc_types: []\n"
                             "exclude_case_patterns: ['DR']"), "needs a case_number column"),
        "case_from": (src.replace("amount_doc_types: []", "amount_doc_types: []\n"
                                  "case_number_pattern: 'CASE (.+)'"),
                      "needs a case_number column"),
        "note": (src.replace("  item_id: TransactionItemId", "  type_note: Comments\n"
                             "  item_id: TransactionItemId"), "type_notes go together"),
        "notes": (src.replace("amount_doc_types: []", "amount_doc_types: []\n"
                              "type_notes: [RELEASE]"), "type_notes go together"),
        "books": (src.replace("amount_doc_types: []", "amount_doc_types: []\n"
                              "exclude_book_types: [MARR]")
                  .replace("  book_type: BookType\n", ""), "exclude_book_types needs"),
        "platform": (src.replace("platform: acclaim", "platform: other"), "platform is not"),
        "doc_key": (src.replace("doc_key: instrument", "doc_key: parcel"), "doc_key"),
    }  # fmt: skip
    for name, (text, message) in cases.items():
        path = tmp_path / f"{name}.yaml"
        path.write_text(text)
        with pytest.raises(ValueError, match=message):
            load_config(path.as_posix())


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_partitions_need_the_owner_first_day(sid: str) -> None:
    a = _adapter(sid, first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    last = AT.date() - timedelta(days=_cfg(sid).index_lag_days)  # 2026-12-04 at 7 days
    a = _adapter(sid, first_day=last - timedelta(days=2))
    assert list(a.partitions()) == [{"day": (last - timedelta(days=n)).isoformat()}
                                    for n in (2, 1, 0)]  # fmt: skip
    assert next(iter(_adapter(sid).partitions())) == {"day": "2016-12-11"}


def test_kendo_record_date_day_with_book_page_keys_and_parcels() -> None:
    sid = "sc.horry.recorder_index"
    cfg = _cfg(sid)

    def row(n: int, doc_type: str, p1: str, p2: str, **kw: Any) -> dict[str, Any]:
        book = kw.pop("book", "D")
        return _raw(cfg, item_id=n, book_type=book, book_page=f"5155/{n}", doc_type=doc_type,
                    party1=p1, party2=p2, **kw)  # fmt: skip

    rows = [
        row(1, "DEED", "TESTOWNER A", "TESTOWNER B LLC", parcel="29300000029",
            consideration=550000.0, legal="LOT 7 TEST"),
        row(2, "MORTGAGE", "TESTOWNER B LLC", "TESTOWNER BANK NA", book="MTG",
            consideration=412500.0),
        row(3, "TAX LIENS - FEDERAL CHARGE", "TESTOWNER AGENCY", "TESTOWNER C", book="LN",
            consideration=128921.0),
        row(4, "CONDO LIEN", "TESTOWNER HOA INC", "TESTOWNER D", book="LN", parcel="1"),
        row(5, "CERTIFICATE OF DEATH", "TESTOWNER E", ""),
        row(6, "CHILD SUPPORT LIEN", "TESTOWNER F", "TESTOWNER G", book="LN"),
        row(7, "SOMETHING NEW", "TESTOWNER H", ""),
        row(8, "DEED", "TESTOWNER I", "TESTOWNER J", parcel="000-0000", consideration=0.0),
    ]  # fmt: skip
    t = FakeAcclaim(cfg, rows)
    a = _adapter(sid, t, page_size=3)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    # disclaimer first, then the form, the day search and three grid pages of three
    assert t.posts[0][0] == cfg.disclaimer_url and t.gets == [cfg.form_url]
    search = t.posts[1][1]
    assert search == {"RecordDate": "12/1/2026", "X-Requested-With": "XMLHttpRequest"}
    grids = [p for u, p in t.posts if u == cfg.grid_url]
    assert [(g["page"], g["pageSize"], g["sort"]) for g in grids] == [
        ("1", "3", "TransactionItemId-asc"), ("2", "3", "TransactionItemId-asc"),
        ("3", "3", "TransactionItemId-asc")]  # fmt: skip
    assert body["total"] == 8 and body["missing"] == 0 and body["excluded"] == 2
    assert body["released_through"] == "2026-12-09" and f.request.endswith("?day=2026-12-01")
    assert set(body["rows"][0]) == set(cfg.columns)  # TransactionId is not kept
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    assert set(inst) == {f"{sid}:{k}" for k in ("D-5155-1", "MTG-5155-2", "LN-5155-3",
                                                 "LN-5155-4", "D-5155-7", "D-5155-8")}  # fmt: skip
    deed = inst[f"{sid}:D-5155-1"]
    assert deed["doc_type"] == "DEED" and deed["consideration"] == Decimal("550000.00")
    # the loader refuses money passed as a float; the grid's JSON numbers load as Decimal
    assert not any(isinstance(v, float) for _, r in out for v in r.values())
    assert deed["principal_amount"] is None and deed["amount_source"] == "index"
    assert deed["instrument_number"] is None and deed["book_type"] == "D"
    assert (deed["book"], deed["page"], deed["recorded_seq"]) == ("5155", "1", None)
    assert deed["legal_desc_raw"] == "LOT 7 TEST" and deed["recorded_on"] == date(2026, 12, 1)
    mtg = inst[f"{sid}:MTG-5155-2"]
    assert mtg["doc_type"] == "MORTGAGE" and mtg["principal_amount"] == 412500.0
    assert mtg["consideration"] is None and mtg["amount_source"] == "index"
    lien = inst[f"{sid}:LN-5155-3"]
    assert lien["doc_type"] == "TAX_LIEN_FEDERAL" and lien["principal_amount"] == 128921.0
    assert _roles(out, f"{sid}:LN-5155-3") == {"creditor": ["TESTOWNER AGENCY"],
                                                "debtor": ["TESTOWNER C"]}  # fmt: skip
    assert _roles(out, f"{sid}:MTG-5155-2") == {"borrower": ["TESTOWNER B LLC"],
                                                 "lender": ["TESTOWNER BANK NA"]}  # fmt: skip
    assert inst[f"{sid}:LN-5155-4"]["doc_type"] == "HOA_LIEN"
    none = inst[f"{sid}:D-5155-8"]
    assert none["consideration"] is None and none["amount_source"] is None
    parcels = _of(out, "instrument_parcel")
    assert [(p["instrument_uid"], p["parcel_uid"]) for p in parcels] == [
        (f"{sid}:D-5155-1", "45051-29300000029")
    ]
    issues = [(r["issue_code"], r["detail"]["instrument"]) for r in _of(out, "data_issue")]
    assert ("unparsable_parcel_number", "LN-5155-4") in issues
    assert ("no_parcel_number", "MTG-5155-2") in issues  # a mortgage is parcel-specific
    assert ("unknown_doc_code", "D-5155-7") in issues
    assert not [i for i in issues if i[1] == "D-5155-8"]  # all-zero: no parcel, a plain deed


def test_telerik_doc_type_range_day_with_book_type_keys_and_names() -> None:
    sid = "ms.desoto.recorder_index"
    cfg = _cfg(sid)
    assert cfg.book_type_keys and cfg.name_separator == "<br>"

    def row(n: int, code: str, book: str, p1: str, p2: str = "") -> dict[str, Any]:
        # 2026-12-01 21:30 Central is 03:30 UTC on 12-02: the county's day, not UTC's
        return _raw(cfg, item_id=n, book_type=book, book_page=f"5663 / {n}", doc_type=code,
                    party1=p1, party2=p2, recorded=_ms(2026, 12, 2, 3, 30, n))  # fmt: skip

    rows = [
        row(1, "NOT", "F", "TESTOWNER A<br>TESTOWNER B"),
        row(2, "NOT", "L", "TESTOWNER HOA INC<br>TESTOWNER MGMT LLC", "TESTOWNER C"),
        row(3, "NOT", "C", "TESTOWNER ROOFING LLC", "TESTOWNER D<br> <br>TESTOWNER E"),
        row(4, "REL", "T", "TESTOWNER BANK NA", "TESTOWNER F"),
        row(5, "T/D", "T", "TESTOWNER F", "TESTOWNER BANK NA<br>TESTOWNER TRUSTEE"),
        row(6, "NOT", "V", "TESTOWNER G"),
        row(7, "CSL", "T", "TESTOWNER H", "TESTOWNER I"),
        row(8, "NOT", "B", "TESTOWNER J"),
        row(9, "XYZ", "W", "TESTOWNER K"),
    ]
    t = FakeAcclaim(cfg, rows)
    a = _adapter(sid, t)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    search = t.posts[1][1]
    assert (search["DocTypes"], search["RecordDateFrom"], search["RecordDateTo"]) == (
        "all", "12/1/2026", "12/1/2026")  # fmt: skip
    assert search["ShowAllNames"] == "true"
    grid = t.posts[2][1]
    assert grid["X-Requested-With"] == "XMLHttpRequest" and grid["orderBy"].startswith("Trans")
    assert body["rows"][0]["recorded"] == "2026/12/01 21:30:01" and body["excluded"] == 2
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_uid"].split(":")[1]: r for r in _of(out, "instrument")}
    assert set(inst) == {"F-5663-1", "L-5663-2", "C-5663-3", "T-5663-4", "T-5663-5",
                         "B-5663-8", "W-5663-9"}  # fmt: skip
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "F-5663-1": "TAX_LIEN_FEDERAL", "L-5663-2": "OTHER", "C-5663-3": "MECHANICS_LIEN",
        "T-5663-4": "RELEASE", "T-5663-5": "DEED_OF_TRUST", "B-5663-8": "OTHER",
        "W-5663-9": "OTHER"}  # fmt: skip
    assert inst["F-5663-1"]["recorded_on"] == date(2026, 12, 1)
    assert inst["F-5663-1"]["doc_type_raw"] == "NOT" and inst["F-5663-1"]["book_type"] == "F"
    uid = f"{sid}:"
    assert _roles(out, uid + "F-5663-1") == {"debtor": ["TESTOWNER A", "TESTOWNER B"]}
    assert _roles(out, uid + "L-5663-2") == {
        "creditor": ["TESTOWNER HOA INC", "TESTOWNER MGMT LLC"],
        "debtor": ["TESTOWNER C"],
    }
    assert _roles(out, uid + "C-5663-3") == {
        "creditor": ["TESTOWNER ROOFING LLC"],
        "debtor": ["TESTOWNER D", "TESTOWNER E"],
    }
    assert _roles(out, uid + "T-5663-4") == {"lender": ["TESTOWNER BANK NA"],
                                             "borrower": ["TESTOWNER F"]}  # fmt: skip
    assert _roles(out, uid + "T-5663-5") == {
        "borrower": ["TESTOWNER F"],
        "lender": ["TESTOWNER BANK NA", "TESTOWNER TRUSTEE"],
    }
    seqs = [ip["seq"] for ip in _of(out, "instrument_party")
            if ip["instrument_uid"] == uid + "T-5663-5"]  # fmt: skip
    assert seqs == [1, 1, 2]
    issues = [(r["issue_code"], r["detail"]["instrument"]) for r in _of(out, "data_issue")]
    assert issues == [("unknown_doc_code", "W-5663-9")]  # no parcel column: no parcel issues
    assert not _of(out, "instrument_parcel")


def test_record_date_day_with_instrument_numbers_and_case_exclusions() -> None:
    sid = "fl.santa_rosa.recorder_index"
    cfg = _cfg(sid)

    def row(n: int, doc_type: str, case: str = "", amount: float = 0.0) -> dict[str, Any]:
        return _raw(cfg, item_id=n, instrument=f"20266230{n}", book_type="OR",
                    book_page=f"4812/{n}", doc_type=doc_type, party1="TESTOWNER BANK NA",
                    party2="TESTOWNER A", case_number=case, consideration=amount,
                    recorded=_ms(2026, 12, 1, 14, 0, n))  # fmt: skip

    rows = [
        row(1, "JUDGMENT", "2026 SC 001234 MXAX"),
        row(2, "JUDGMENT", "2026 DR 001234"),
        row(3, "COURT PAPER", "20260001234DRMXAX"),
        row(4, "JUDGMENT", "2025-CF-1234"),
        row(5, "CERTIFIED COPY OF JUDGMENT", "2026 CC 000567"),
        row(6, "MORTGAGE", amount=351200.0),
        row(7, "Marriage Record"),
        row(8, "COURT PAPER SECURE", "2026 CA 99"),
        row(9, "DEED", amount=439000.0),
    ]
    body, out = _fetch_norm(sid, rows)
    assert body["excluded"] == 5 and len(body["rows"]) == 4
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert set(inst) == {"202662301", "202662305", "202662306", "202662309"}
    jud = inst["202662301"]
    assert jud["doc_type"] == "JUDGMENT_LIEN" and jud["recorded_seq"] == 2026 * 10**7 + 62301
    assert _roles(out, jud["instrument_uid"]) == {"creditor": ["TESTOWNER BANK NA"],
                                                  "debtor": ["TESTOWNER A"]}  # fmt: skip
    assert inst["202662306"]["principal_amount"] == 351200.0
    assert inst["202662309"]["consideration"] == 439000.0
    assert inst["202662305"]["doc_type"] == "JUDGMENT_LIEN"
    assert inst["202662305"]["principal_amount"] is None  # judgments carry no amount here
    assert not _issues(out)
    cfg_ = _cfg(sid)
    assert cfg_.excluded_case("2026-DP-12") and cfg_.excluded_case("26 MM 1")
    assert not cfg_.excluded_case("2026 CA 000123") and not cfg_.excluded_case(None)


def test_a_day_without_documents_echoes_the_search_form() -> None:
    # Santa Rosa answers an empty day (a Sunday) with the search form, the day filled in.
    sid = "fl.santa_rosa.recorder_index"
    cfg = _cfg(sid)
    assert cfg.empty_day_echoes_form

    def echo(value: str) -> str:
        return (f'<form action="/AcclaimWeb/{cfg.search_path}" id="schfrm" method="post">'
                f'<input id="RecordDate" name="RecordDate" type="text" value="{value}" />'
                "</form>")  # fmt: skip

    t = FakeAcclaim(cfg, [], search_page=echo("12/1/2026"))
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["total"] == 0 and body["rows"] == []
    assert cfg.grid_url not in [u for u, _ in t.posts]
    t = FakeAcclaim(cfg, [], search_page=echo("11/30/2026"))
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(cfg, [], search_page=echo("12/1/2026"))
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(sid, t, empty_day_echoes_form=False).fetch(FetchRequest({"day": "2026-12-01"}))


SITE_ERROR = "ShowError( 'Error in executing the search. ')"


class BadRecord(FakeAcclaim):
    """Pickens on a day one record breaks the site's query: every search over it answers the
    error line; a type search without its type answers the grid of the types asked for."""

    TYPES: ClassVar[dict[str, str]] = {"121": "D/POA", "86": "D/DEATH", "149": "DEED",
                                       "104": "D/MEMO", "241": "MTG", "215": "M/SAT"}  # fmt: skip

    def __init__(self, cfg: AcclaimConfig, rows: list[dict[str, Any]], bad: set[str]) -> None:
        super().__init__(cfg, rows)
        self.all, self.bad, self.asked = rows, bad, list[list[str]]()

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("search/SearchTypeDocType"):
            return 200, "".join(
                f'<input name="DocTypeInfoCheckBox" title="({t}) A TYPE (OLD)" type="checkbox" '
                f'value="{i}">' for i, t in self.TYPES.items()).encode(), "text/html"  # fmt: skip
        return super().get(url, headers, timeout)

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        fields = {k: v[0] for k, v in parse_qs(body.decode(), keep_blank_values=True).items()}
        if url == self.cfg.search_url and self.bad:
            return 200, SITE_ERROR.encode(), "text/html"
        if url.endswith("search/SearchTypeName?Length=6"):
            return 200, self.names(fields).encode(), "text/html"
        if url.endswith("Search/SearchTypePreName"):
            return 200, self.pick(fields).encode(), "text/html"
        if not url.endswith("search/SearchTypeDocType?Length=6"):
            return super().post(url, headers, body, timeout)
        assert (fields["RecordDateFrom"], fields["RecordDateTo"]) == ("12/1/2026", "12/1/2026")
        ids = fields["DocTypes"].split(",")
        self.asked.append(ids)
        asked = {self.TYPES[i] for i in ids}
        if asked & self.bad:
            return 200, SITE_ERROR.encode(), "text/html"
        self.rows = [r for r in self.all if r["DocType"] in asked]
        page = '<div id="RsltsGrid"></div>' if self.rows else (
            '<form id="schfrm"><input name="RecordDateFrom" type="text" value="12/1/2026" />'
            '<input name="RecordDateTo" type="text" value="12/1/2026" /></form>')  # fmt: skip
        return 200, page.encode(), "text/html"

    def names(self, fields: dict[str, str]) -> str:
        """No name search here: the site is in trouble."""
        return SITE_ERROR

    def pick(self, fields: dict[str, str]) -> str:
        return SITE_ERROR


class NameSearch(BadRecord):
    """The name search of the same site: the names that begin with a letter, each with its number of
    entries, then a grid with one row for each name picked and entry it is on."""

    def _sides(self, r: dict[str, Any]) -> list[tuple[str, str]]:
        return [
            (side, n)
            for side, field in (("From", "DirectName"), ("To", "IndirectName"))
            for n in r[field].split("<br>")
            if n
        ]

    def names(self, fields: dict[str, str]) -> str:
        assert (fields["RecordDateFrom"], fields["RecordDateTo"]) == ("12/1/2026", "12/1/2026")
        self.type = self.TYPES[fields["DocTypes"]]
        count = Counter(
            n
            for r in self.all
            if r["DocType"] == self.type
            for _, n in self._sides(r)
            if n.startswith(fields["SearchOnName"])
        )
        if not count:
            return "No names found. Please try your search again."
        last = "".join(
            f'<li Title="NameListTreeView_Select_{html.escape(n)}" class="t-item"><div><span '
            f'class="t-in">{html.escape(n)} ({c})</span><input class="t-input" name="itemValue" '
            f'type="hidden" value="{html.escape(n)}" /></div></li>'
            for n, c in count.items()
        )
        group = (
            f'<li Title="NameListTreeView_SelectAll" class="t-item"><span '
            f'class="t-in">TESTOWNER '
            f'({sum(count.values())})</span><input class="t-input" name="itemValue" '
            f'type="hidden" value="TESTOWNER (9)" /><ul>{last}</ul></li>'
        )
        return (
            f'<form><input type="hidden" id="NameList" name="NameList" />{group}'
            f'<input name="DocTypes" type="text" id="DocTypes" value="{fields["DocTypes"]}" />'
            f'<input name="SearchOnName" type="text" id="SearchOnName" '
            f'value="{fields["SearchOnName"]}" /></form>'
        )

    def pick(self, fields: dict[str, str]) -> str:
        if "SearchOnName" not in fields or "DocTypes" not in fields:
            return SITE_ERROR
        picked = fields["NameList"].split("|||")
        self.rows = [
            {
                **r,
                "Name": r["DirectName"],
                "CrossPartyName": r["IndirectName"],
                "Party": side,
                "DirectName": None,
                "IndirectName": None,
            }
            for r in self.all
            if r["DocType"] == self.type
            for side, n in self._sides(r)
            if n in picked
        ]
        return '<div id="RsltsGrid"></div>'


def _pickens_rows(cfg: AcclaimConfig) -> list[dict[str, Any]]:
    return [_raw(cfg, item_id=n, instrument=f"20261772{n}", book_type="DE", book_page=f"3120/{n}",
                 doc_type=code, party1="TESTOWNER A<br>TESTOWNER B", party2=f"TESTOWNER {n}",
                 recorded=_ms(2026, 12, 1, 16, 0, n))
            for n, code in enumerate(("DEED", "MTG", "M/SAT", "D/MEMO"), 1)]  # fmt: skip


def test_pickens_reads_a_day_the_site_cannot_search_by_type() -> None:
    sid = "sc.pickens.recorder_index"
    t = BadRecord(_cfg(sid), _pickens_rows(_cfg(sid)), {"D/MEMO"})
    a = _adapter(sid, t)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body, out = json.loads(f.content), [(r.table, dict(r.row)) for r in a.normalize(f)]
    assert (body["total"], body["unread_types"]) == (3, ["D/MEMO"])
    assert {r["instrument_number"] for r in _of(out, "instrument")} == {
        "202617721", "202617722", "202617723"}  # fmt: skip
    assert _issues(out)["day_types_unread"] == {"day": "2026-12-01", "read": 3,
        "unread_types": ["D/MEMO"], "unlisted_types": "not asked"}  # fmt: skip
    assert _roles(out, f"{sid}:202617721")["grantor"] == ["TESTOWNER A", "TESTOWNER B"]
    assert not any("86" in ids for ids in t.asked)  # a type never loaded is not asked for
    assert t.asked.count(["104"]) == 2  # the failing type alone, and once more
    # The next day's own search works: nothing of the day before is said of it.
    t.bad, t.rows = set(), t.all
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["total"] == 4 and "unread_types" not in body


def test_a_day_read_by_type_counts_the_rows_that_slipped_in_every_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two searches of one day; between the pages of the first, one row moved."""
    a = _adapter("sc.pickens.recorder_index", page_size=2)
    grids = iter([(3, [{"item_id": 1}, {"item_id": 2}]), (3, [{"item_id": 2}]),
                  (1, [{"item_id": 4}])])  # fmt: skip
    monkeypatch.setattr(a, "_grid", lambda _page, _size: next(grids))
    day = date(2026, 12, 1)
    assert [a._grid_rows(day)[0], a._grid_rows(day)[0]] == [3, 1]
    assert a._slipped == 1  # the second search does not forget it


def test_a_day_whose_deeds_the_site_cannot_search_stays_refused() -> None:
    cfg = _cfg("sc.pickens.recorder_index")
    t = BadRecord(cfg, _pickens_rows(cfg), {"DEED"})
    with pytest.raises(acclaim.DayRefused, match="cannot be read whole"):
        _adapter(cfg.source_id, t).fetch(FetchRequest({"day": "2026-12-01"}))


def test_deeds_the_type_search_cannot_read_are_read_by_name() -> None:
    """Pickens 2017-06-06: the same rows as another day's own search would give."""
    cfg = _cfg("sc.pickens.recorder_index")
    rows = _pickens_rows(cfg)
    rows[0]["IndirectName"] = "O'TEST & SON<br>1ST TEST CHURCH"
    whole = json.loads(_adapter(cfg.source_id, FakeAcclaim(cfg, rows))
                       .fetch(FetchRequest({"day": "2026-12-01"})).content)  # fmt: skip
    a = _adapter(cfg.source_id, NameSearch(cfg, rows, {"DEED"}))
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body, out = json.loads(f.content), [(r.table, dict(r.row)) for r in a.normalize(f)]
    key = operator.itemgetter("instrument")
    assert sorted(body["rows"], key=key) == sorted(whole["rows"], key=key)
    assert (body["total"], body["missing"]) == (4, 0)
    assert (body["types_by_name"], body["unread_types"]) == (["DEED"], [])
    assert _issues(out)["day_types_unread"] == {"day": "2026-12-01", "read": 4,
        "unread_types": [], "unlisted_types": "not asked", "types_by_name": ["DEED"],
        "names_asked": "beginning with A-Z or 0-9"}  # fmt: skip
    deed = _roles(out, f"{cfg.source_id}:202617721")
    assert deed == {"grantor": ["TESTOWNER A", "TESTOWNER B"],
                    "grantee": ["O'TEST & SON", "1ST TEST CHURCH"]}  # fmt: skip


def test_a_name_search_keeps_the_order_of_the_days_own_search() -> None:
    """Two entries of one deed: the first by item id gives the book page, whoever is on it."""
    cfg = _cfg("sc.pickens.recorder_index")
    rows = _pickens_rows(cfg)
    rows[0] |= {"DirectName": "ZTEST", "IndirectName": "YTEST"}
    rows.append({**rows[0], "TransactionItemId": 9, "BookPage": "3120/99", "DirectName": "ATEST"})
    a = _adapter(cfg.source_id, NameSearch(cfg, rows, {"DEED"}))
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert [r["item_id"] for r in json.loads(f.content)["rows"]] == [1, 9, 2, 3, 4]
    (deed,) = [r.row for r in a.normalize(f) if r.table == "instrument"
               and r.row["instrument_number"] == "202617721"]  # fmt: skip
    assert deed["page"] == "1"


class TroubledNames(NameSearch):
    def __init__(self, cfg: AcclaimConfig, trouble: str) -> None:
        super().__init__(cfg, _pickens_rows(cfg), {"DEED"})
        self.trouble = trouble
        self.all[0]["IndirectName"] = "OTHER TEST"

    def names(self, fields: dict[str, str]) -> str:
        if self.trouble == "nobody":
            return "No names found. Please try your search again."
        if self.trouble == "captcha":
            return "<script>var isCaptchaApplicable = true;</script>"
        page = super().names(fields)
        return page.replace("(1)", "") if self.trouble == "markup" else page

    def pick(self, fields: dict[str, str]) -> str:
        page = super().pick(fields)
        if self.trouble == "pick":
            return SITE_ERROR
        if self.trouble == "short":
            self.rows = self.rows[1:]
        for r in self.rows:
            if self.trouble == "stale":
                r["CrossPartyName"] = r["Name"] = "ANOTHER TEST"
            elif self.trouble == "column":
                del r["CrossPartyName"]
        return page


@pytest.mark.parametrize(
    ("trouble", "says"),
    [
        ("nobody", "no name is on it"),
        ("markup", "list of names with O is not understood"),
        ("pick", "no grid for the names with O"),
        ("short", "have 1 entries, 0 of 0 came"),
        ("stale", "carries none of them"),
        ("column", "CrossPartyName"),
    ],
)
def test_a_name_search_in_trouble_leaves_the_day_refused(trouble: str, says: str) -> None:
    cfg = _cfg("sc.pickens.recorder_index")
    with pytest.raises(acclaim.DayRefused, match=says):
        _adapter(cfg.source_id, TroubledNames(cfg, trouble)).fetch(
            FetchRequest({"day": "2026-12-01"})
        )


def test_a_captcha_on_the_name_search_stops_the_load() -> None:
    cfg = _cfg("sc.pickens.recorder_index")
    with pytest.raises(acclaim.CaptchaRequired):
        _adapter(cfg.source_id, TroubledNames(cfg, "captcha")).fetch(
            FetchRequest({"day": "2026-12-01"})
        )


def test_a_day_read_by_type_is_refused_when_the_site_is_in_trouble() -> None:
    sid = "sc.pickens.recorder_index"
    cfg = _cfg(sid)
    t = BadRecord(cfg, _pickens_rows(cfg), set(BadRecord.TYPES.values()))
    with pytest.raises(acclaim.DayRefused, match="cannot be read whole"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    # Only a county whose config has by_type, and only the site's error line, takes that way.
    for sid_, page in (("nj.hudson.recorder_index", SITE_ERROR), (sid, "<p>Closed</p>")):
        fake = FakeAcclaim(_cfg(sid_), [], search_page=page)
        with pytest.raises(acclaim.DayRefused, match="no results grid"):
            _adapter(sid_, fake).fetch(FetchRequest({"day": "2026-12-01"}))
        assert not [u for u in fake.gets if "DocType" in u]
    others = [p for p in acclaim.config_files() if load_config(f"recorders/{p.name}").by_type]
    assert [p.stem for p in others] == [sid]


def test_desoto_empty_day_echoes_both_dates() -> None:
    # DeSoto (Sunday 2016-12-11): the document type form again, From and To filled in, no grid.
    sid = "ms.desoto.recorder_index"
    cfg = _cfg(sid)

    def echo(start: str, end: str) -> str:
        return (f'<form action="/AcclaimWeb/{cfg.search_path}" id="schfrm" method="post">'
                f'<input class="t-input" id="RecordDateFrom" name="RecordDateFrom" type="text" '
                f'value="{start}" /><input class="t-input" id="RecordDateTo" '
                f'name="RecordDateTo" type="text" value="{end}" /></form>')  # fmt: skip

    t = FakeAcclaim(cfg, [], search_page=echo("12/11/2016", "12/11/2016"))
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2016-12-11"})).content)
    assert body["total"] == 0 and body["rows"] == []
    t = FakeAcclaim(cfg, [], search_page=echo("12/11/2016", "12/12/2016"))
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2016-12-11"}))


def test_duval_excludes_criminal_and_family_records() -> None:
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    types = ["JUDGMENT", "JUDGMENT/SENTENCE", "COURT PAPER", "DOMESTIC VIOLENCE JUDGMENT",
             "WARRANT", "CC COURT JUDGMENT", "MARRIAGE LICENSE", "SATISFACTION",
             "Government (Exempt from all Tax)"]  # fmt: skip
    rows = [
        _raw(cfg, item_id=n, instrument=f"2026276{n:03d}", book_type="OR",
             book_page=f"22140/{n}", doc_type=d, party1="TESTOWNER CREDITOR LLC",
             party2="TESTOWNER B")
        for n, d in enumerate(types, start=1)
    ]  # fmt: skip
    body, out = _fetch_norm(sid, rows)
    assert body["excluded"] == 4
    kinds = {r["doc_type_raw"]: r["doc_type"] for r in _of(out, "instrument")}
    assert kinds == {"JUDGMENT": "JUDGMENT_LIEN", "WARRANT": "TAX_LIEN_STATE",
                     "CC COURT JUDGMENT": "JUDGMENT_LIEN", "SATISFACTION": "RELEASE",
                     "Government (Exempt from all Tax)": "MORTGAGE"}  # fmt: skip
    assert all(r["recorded_seq"] and r["consideration"] is None for r in _of(out, "instrument"))


def test_session_expiry_captcha_and_released_through() -> None:
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    rows = [_raw(cfg, item_id=1, instrument="2026276001", book_page="1/1", doc_type="DEED",
                 party1="TESTOWNER A", party2="TESTOWNER B")]  # fmt: skip
    t = FakeAcclaim(cfg, rows, expire=1)
    a = _adapter(sid, t)
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert len(body["rows"]) == 1
    urls = [u for u, _ in t.posts]
    assert urls == [cfg.disclaimer_url, cfg.search_url, cfg.disclaimer_url, cfg.search_url,
                    cfg.grid_url]  # fmt: skip
    t = FakeAcclaim(cfg, rows, expire=2)
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    with pytest.raises(RuntimeError, match="after the released-through date"):
        _adapter(sid, FakeAcclaim(cfg, rows)).fetch(FetchRequest({"day": "2026-12-10"}))
    form = FORM.replace("</form>", '<div class="g-recaptcha" data-sitekey="k"></div></form>')
    t = FakeAcclaim(cfg, rows, form=form)
    with pytest.raises(CaptchaRequired):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(cfg, rows, disclaimer_page="<p>reCAPTCHA verification failed</p>")
    with pytest.raises(CaptchaRequired):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    t = FakeAcclaim(cfg, rows, form="<html>no form here</html>")
    with pytest.raises(RuntimeError, match="no search form"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))


def test_record_time() -> None:
    assert record_time(" 2026/12/01 ", None) == "2026/12/01"
    assert record_time(_ms(2026, 12, 1, 14, 6, 37), "America/Chicago") == "2026/12/01 08:06:37"
    assert record_time(None, None) == ""
    with pytest.raises(RuntimeError, match="timezone"):
        record_time(_ms(2026, 12, 1), None)


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_health(sid: str) -> None:
    cfg = _cfg(sid)
    on = _day(sid).strftime("%Y/%m/%d")
    rows = [_raw(cfg, item_id=n, instrument=f"2026{n:06d}", book_type="OR",
                 book_page=f"1/{n}", doc_type="DEED", recorded=on)
            for n in range(cfg.health_min_total + 1)]  # fmt: skip
    t = FakeAcclaim(cfg, rows)
    report = _adapter(sid, t).health()
    assert report.ok, report
    assert cfg.health_day == _day(sid)
    report = _adapter(sid, FakeAcclaim(cfg, rows[:3])).health()
    assert not report.ok


def test_an_entry_listed_twice_is_no_missing_row_but_a_moved_page_is() -> None:
    sid = "sc.horry.recorder_index"
    cfg = _cfg(sid)
    one, two, three = (
        _raw(cfg, item_id=i, book="D", page=str(i), doc_type="DEED",
             party1=f"TESTOWNER {i}", party2="TESTOWNER Z")
        for i in (1, 2, 3)
    )  # fmt: skip
    listed = json.loads(_adapter(sid, FakeAcclaim(cfg, [one, one, two]), page_size=3)
                        .fetch(FetchRequest({"day": "2026-12-01"})).content)  # fmt: skip
    assert (listed["total"], listed["missing"], listed["repeated"]) == (3, 0, 1)
    # the second page starts with the first page's last entry: one row slipped between them
    moved = json.loads(_adapter(sid, FakeAcclaim(cfg, [one, two, two, three]), page_size=2)
                       .fetch(FetchRequest({"day": "2026-12-01"})).content)  # fmt: skip
    assert (moved["total"], moved["missing"], moved.get("repeated")) == (4, 1, None)


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_source_row_and_scrub(sid: str) -> None:
    cfg = _cfg(sid)
    row = _adapter(sid).source_row()
    assert row["source_id"] == sid and row["jurisdiction"] == COUNTIES[sid][0]
    assert row["kind"] == "recorder" and row["base_url"] == cfg.form_url
    body = {
        "day": "2026-12-01",
        "released_through": "2026-12-09",
        "total": 1,
        "missing": 0,
        "excluded": 0,
        "rows": [
            {
                "party1": "REAL PERSON<br>REAL CO LLC",
                "party2": "",
                "legal": "LOT 12 REAL SUBDIVISION",
                "doc_type": "DEED",
            }
        ],
    }
    cls = by_source_id(sid)
    assert issubclass(cls, AcclaimRecorderIndex)
    scrubbed = json.loads(cls.scrub_fixture(canonical_json(body)))
    r = scrubbed["rows"][0]
    assert "REAL" not in r["party1"] and r["party1"].startswith("TESTOWNER ")
    if cfg.name_separator:
        first, second = r["party1"].split(cfg.name_separator)
        assert first.startswith("TESTOWNER ") and second.endswith(" LLC")
    assert r["legal"] == "LOT 1 TEST SUBDIVISION" and r["party2"] == ""


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_fixture_is_scrubbed_and_loads(sid: str) -> None:
    cfg = _cfg(sid)
    files = sorted((FIXTURES / sid).glob("*.json"))
    assert files, sid
    cls = by_source_id(sid)
    for path in files:
        data = json.loads(path.read_text())
        assert data["released_through"] and data["missing"] == 0, path.name
        assert data["day"] == _day(sid).isoformat() and data["rows"], path.name
        for r in data["rows"]:
            assert set(r) == set(cfg.columns), path.name
            for col in ("party1", "party2"):
                names = r[col].split(cfg.name_separator) if cfg.name_separator else [r[col]]
                assert all(not n or n.startswith("TESTOWNER ")
                           or acclaim.type_key(n) in cfg.placeholder_names
                           for n in names), path.name  # fmt: skip
            assert r.get("legal", "") in ("", "LOT 1 TEST SUBDIVISION"), path.name
            assert r.get("type_note", "") in cfg.type_notes | {""}, path.name
            keys = (r["doc_type"], r.get("book_type"), r.get("type_note"))
            assert not cfg.excluded(*keys), r["doc_type"]
            assert not cfg.excluded_case(r.get("case_number")), r.get("case_number")
            assert cfg.spec(*keys) is not None, r["doc_type"]
        f = Fetched(sid, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in cls().normalize(f)]
        assert "unknown_doc_code" not in _issues(out), path.name
        instruments = _of(out, "instrument")
        assert len(instruments) == len(acclaim.documents(data["rows"], cfg.doc_key))
        assert all(i["recorded_on"] == _day(sid) for i in instruments)
        assert {"instrument", "instrument_party", "party", "source_record"} <= {t for t, _ in out}
        if "parcel" in cfg.columns:
            assert _of(out, "instrument_parcel"), path.name


def test_brevard_drops_criminal_and_family_cases_and_keeps_civil_judgments() -> None:
    sid = "fl.brevard.recorder_index"
    cfg = _cfg(sid)

    def row(n: int, doc_type: str, p1: str, p2: str, case: str = "", amount: float = 0.0
            ) -> dict[str, Any]:  # fmt: skip
        return _raw(cfg, item_id=n, instrument=f"202624355{n}", book_type="OR",
                    book_page=f"10512/{n}", doc_type=doc_type, party1=p1, party2=p2,
                    case_number=case, consideration=amount,
                    recorded=_ms(2026, 12, 1, 15, 0, n))  # fmt: skip

    rows = [
        row(1, "JUDGMENT", "TESTOWNER FUNDING LLC", "TESTOWNER A", "05-2026-SC-012345-XXSC-BC"),
        row(2, "JUDGMENT", "TESTOWNER STATE", "TESTOWNER B", "05-2026-CF-012345-AXXX-BC"),
        row(3, "SATISFACTION", "TESTOWNER STATE", "TESTOWNER B", "05-2025-CT-012345-AXXX-XX"),
        row(4, "ORDER", "TESTOWNER C", "TESTOWNER D", "05-2026-DR-012345-XXDR-BC"),
        row(5, "IV-D COURT DOC", "TESTOWNER C", "TESTOWNER D"),
        row(6, "LIEN", "TESTOWNER CITY", "TESTOWNER E"),
        row(7, "MORTGAGE", "TESTOWNER E", "TESTOWNER BANK NA", amount=300000.0),
        row(8, "DEED", "TESTOWNER F", "TESTOWNER E", amount=400000.0),
        row(9, "NOTICE", "TESTOWNER G", "PUBLIC"),
    ]  # fmt: skip
    body, out = _fetch_norm(sid, rows)
    assert body["excluded"] == 4 and body["rows"][0]["recorded"] == "2026/12/01 10:00:01"
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "2026243551": "JUDGMENT_LIEN", "2026243556": "STATUTORY_LIEN",
        "2026243557": "MORTGAGE", "2026243558": "DEED", "2026243559": "OTHER"}  # fmt: skip
    assert _roles(out, f"{sid}:2026243551") == {"creditor": ["TESTOWNER FUNDING LLC"],
                                                "debtor": ["TESTOWNER A"]}  # fmt: skip
    assert _roles(out, f"{sid}:2026243556") == {"creditor": ["TESTOWNER CITY"],
                                                "debtor": ["TESTOWNER E"]}  # fmt: skip
    assert inst["2026243557"]["principal_amount"] == 300000.0
    assert inst["2026243558"]["consideration"] == 400000.0
    assert _roles(out, f"{sid}:2026243559") == {"other": ["TESTOWNER G"]}  # PUBLIC: a marker
    assert not _issues(out)


def test_kendo_2025_without_a_disclaimer_reads_case_numbers_from_the_remarks() -> None:
    # Highlands (FL): no disclaimer, Date=MM/DD/YYYY, an unsorted grid (a sorted one answers
    # HTTP 500 on an empty day); the case number is in Comments ('CASE # 26-000123-TT/...').
    sid = "fl.highlands.recorder_index"
    cfg = _cfg(sid)
    assert cfg.disclaimer_url is None and cfg.columns["case_number"] == cfg.columns["legal"]

    def row(n: int, code: str, comments: str, p1: str = "TESTOWNER BANK NA",
            p2: str = "TESTOWNER A") -> dict[str, Any]:  # fmt: skip
        return _raw(cfg, item_id=n, instrument=f"23391{n:02d}", book_type="OR",
                    book_page=f"3201/{n}", doc_type=code, party1=p1, party2=p2,
                    legal=comments)  # fmt: skip

    rows = [
        row(1, "FJ", "CASE # 26-000123-GCAXMX/LOT 5 TEST"),
        row(2, "FJ", "CASE # 26-000124-CF-000001-CFAXMX"),
        row(3, "J", "CASE # 26-000125-TT"),
        row(4, "J", "CASE # CF 24-000126"),
        row(5, "FJ", "CASE # 26-000127-FCAXMX"),
        row(6, "SJ", "CASE #25-000128-SPAXMX"),
        row(7, "SM", "OR BK 3100 PG 12", "TESTOWNER CREDIT UNION", "TESTOWNER B"),
        row(8, "D", "LOT 9 TEST", "TESTOWNER C", "ESTATE"),
        row(9, "DC", "", "TESTOWNER D", ""),
    ]
    t = FakeAcclaim(cfg, rows)
    f = _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert t.gets == [cfg.form_url] and [u for u, _ in t.posts] == [cfg.search_url, cfg.grid_url]
    assert t.posts[0][1] == {"Date": "12/01/2026"}
    assert t.posts[1][1]["sort"] == "" and t.posts[1][1]["isFromDocDetail"] == "false"
    assert body["excluded"] == 5
    assert [r["case_number"] for r in body["rows"]] == ["26-000123-GCAXMX", "25-000128-SPAXMX",
                                                         "", ""]  # fmt: skip
    out = [(r.table, dict(r.row)) for r in _adapter(sid).normalize(f)]
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "2339101": "JUDGMENT_LIEN", "2339106": "RELEASE", "2339107": "RELEASE",
        "2339108": "DEED"}  # fmt: skip
    assert inst["2339101"]["recorded_seq"] == 2026 * 10**7 + 2339101
    assert _roles(out, f"{sid}:2339101") == {"creditor": ["TESTOWNER BANK NA"],
                                             "debtor": ["TESTOWNER A"]}  # fmt: skip
    assert _roles(out, f"{sid}:2339107") == {"lender": ["TESTOWNER CREDIT UNION"],
                                             "borrower": ["TESTOWNER B"]}  # fmt: skip
    assert _roles(out, f"{sid}:2339108") == {"grantor": ["TESTOWNER C"]}  # ESTATE: a marker
    assert not _issues(out)


def test_a_remark_tells_a_lien_from_its_release() -> None:
    # Hudson (NJ) indexes a federal lien and its release under one type, FEDERAL LIENS; the
    # clerk writes RELEASE, WITHDRAWAL ... into Comments. Other remarks are not stored.
    sid = "nj.hudson.recorder_index"
    cfg = _cfg(sid)
    assert cfg.keys("FEDERAL LIENS", "FTL", "release") == ("FEDERAL LIENS [RELEASE]",
                                                           "FEDERAL LIENS")  # fmt: skip

    def row(n: int, desc: str, note: str, p1: str = "TESTOWNER A", p2: str = "") -> dict[str, Any]:
        return _raw(cfg, item_id=n, instrument=f"2026120102001{n:04d}", book_type="FTL",
                    book_page="", doc_type=desc, party1=p1, party2=p2, type_note=note,
                    recorded=_ms(2026, 12, 1, 15, 0, n))  # fmt: skip

    rows = [
        row(1, "FEDERAL LIENS", ""),
        row(2, "FEDERAL LIENS", "release"),
        row(3, "FEDERAL LIENS", " WITHDRAWAL "),
        row(4, "FEDERAL LIENS", "APT 4B"),
        row(5, "LIS PENDENS", "DISCHARGE", "TESTOWNER B", "TESTOWNER BANK NA"),
        row(6, "LIS PENDENS", "FORECLOSE 12 TEST ST", "TESTOWNER C", "TESTOWNER BANK NA"),
        row(7, "LIS PENDENS", "NOTING NOT NEEDED", "TESTOWNER D", "TESTOWNER BANK NA"),
        row(8, "SATISFACTION", "", "TESTOWNER E", "TESTOWNER BANK NA"),
    ]
    body, out = _fetch_norm(sid, rows)
    assert [r["type_note"] for r in body["rows"]] == [
        "",
        "RELEASE",
        "WITHDRAWAL",
        "",
        "DISCHARGE",
        "",
        "NOTING NOT NEEDED",
        "",
    ]
    kinds = {r["instrument_number"][-1]: r["doc_type"] for r in _of(out, "instrument")}
    assert kinds == {"1": "TAX_LIEN_FEDERAL", "2": "RELEASE", "3": "RELEASE",
                     "4": "TAX_LIEN_FEDERAL", "5": "RELEASE", "6": "LIS_PENDENS", "7": "OTHER",
                     "8": "RELEASE"}  # fmt: skip
    uid = f"{sid}:2026120102001000"
    assert _roles(out, uid + "2") == {"debtor": ["TESTOWNER A"]}
    assert _roles(out, uid + "8") == {"borrower": ["TESTOWNER E"],
                                      "lender": ["TESTOWNER BANK NA"]}  # fmt: skip
    assert not _issues(out)


def test_pickens_lists_the_owner_first_and_ties_part_of_a_parcel() -> None:
    sid = "sc.pickens.recorder_index"
    cfg = _cfg(sid)

    def row(n: int, code: str, book: str, p1: str, p2: str, parcel: str = "") -> dict[str, Any]:
        return _raw(cfg, item_id=n, instrument=f"20261772{n}", book_type=book,
                    book_page=f"3120/{n}", doc_type=code, party1=p1, party2=p2, parcel=parcel,
                    recorded=_ms(2026, 12, 1, 16, 0, n))  # fmt: skip

    rows = [
        row(1, "DEED", "DE", "TESTOWNER A", "TESTOWNER B", "4123-45-67-8901 P/O"),
        row(2, "L/FED TAX", "LN", "TESTOWNER B", "TESTOWNER IRS"),
        row(3, "M/SAT", "MTG", "TESTOWNER B", "TESTOWNER BANK NA", "4123-45-67-8902"),
        row(4, "L/MECH", "LN", "TESTOWNER B", "TESTOWNER ROOFING LLC", "4123-45-67-8902"),
        row(5, "D/DEATH", "DE", "TESTOWNER C", ""),
        row(6, "L/NOTICE LFR", "LN", "TESTOWNER D", "TESTOWNER UNITED STATES"),
    ]
    body, out = _fetch_norm(sid, rows)
    assert body["excluded"] == 2
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "202617721": "DEED", "202617722": "TAX_LIEN_FEDERAL", "202617723": "RELEASE",
        "202617724": "MECHANICS_LIEN"}  # fmt: skip
    assert _roles(out, f"{sid}:202617722") == {"debtor": ["TESTOWNER B"],
                                               "creditor": ["TESTOWNER IRS"]}  # fmt: skip
    assert _roles(out, f"{sid}:202617723") == {"borrower": ["TESTOWNER B"],
                                               "lender": ["TESTOWNER BANK NA"]}  # fmt: skip
    parcels = {p["instrument_uid"].split(":")[1]: p["parcel_uid"]
               for p in _of(out, "instrument_parcel")}  # fmt: skip
    assert parcels == {"202617721": "45077-4123-45-67-8901",
                       "202617723": "45077-4123-45-67-8902",
                       "202617724": "45077-4123-45-67-8902"}  # fmt: skip


def test_dauphin_verified_through_lender_first_satisfactions_and_upi_parcels() -> None:
    sid = "pa.dauphin.recorder_index"
    cfg = _cfg(sid)
    form = ('<html><form id="Search"></form><span>Verified through: 12/09/2026 | Last CFN: '
            "20260030462</span></html>")  # fmt: skip

    def row(n: int, code: str, p1: str, p2: str, amount: float = 0.0, upi: str = ""
            ) -> dict[str, Any]:  # fmt: skip
        return _raw(
            cfg,
            item_id=n,
            instrument=f"2026002805{n}",
            book_type="OR",
            book_page="",
            doc_type=code,
            party1=p1,
            party2=p2,
            consideration=amount,
            parcel=upi,
        )

    rows = [
        row(1, "DEED", "TESTOWNER A", "TESTOWNER B", 250000.0, "35-040-061-000-0000"),
        row(2, "MTG", "TESTOWNER B", "TESTOWNER BANK NA", 200000.0, "35-040-061-000-0000"),
        row(3, "SATP", "TESTOWNER MERS INC", "TESTOWNER C", upi="62-022-033-000-0000"),
        row(4, "NAME CHANGE", "TESTOWNER D", "TESTOWNER E"),
    ]
    t = FakeAcclaim(cfg, rows, form=form)
    a = _adapter(sid, t)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert body["released_through"] == "2026-12-09" and body["excluded"] == 1
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert inst["20260028051"]["consideration"] == 250000.0
    assert inst["20260028052"]["principal_amount"] == 200000.0
    assert inst["20260028053"]["doc_type"] == "RELEASE"
    assert _roles(out, f"{sid}:20260028053") == {"lender": ["TESTOWNER MERS INC"],
                                                 "borrower": ["TESTOWNER C"]}  # fmt: skip
    assert {p["parcel_uid"] for p in _of(out, "instrument_parcel")} == {
        "42043-35-040-061-000-0000",
        "42043-62-022-033-000-0000",
    }
    with pytest.raises(RuntimeError, match="after the released-through date"):
        _adapter(sid, FakeAcclaim(cfg, rows, form=form)).fetch(FetchRequest({"day": "2026-12-10"}))


def test_pend_oreille_reads_past_a_stale_released_through_date_and_drops_a_book() -> None:
    # Pend Oreille (WA): the form has said 'Released through date: 09/29/2021' for years while
    # the county keeps indexing (every later row marked U); the MARR book is never loaded.
    sid = "wa.pend_oreille.recorder_index"
    cfg = _cfg(sid)
    assert not cfg.trust_released_through and cfg.exclude_book_types == {"MARR"}
    form = ('<html><form id="schfrm"><input name="RecordDate"></form>'
            "<div>Released through date: 09/29/2021 | Released through</div></html>")  # fmt: skip

    def row(n: int, code: str, p1: str, p2: str, book: str = "OR", parcel: str | None = None
            ) -> dict[str, Any]:  # fmt: skip
        return _raw(cfg, item_id=n, instrument=f"202603636{n:02d}", book_type=book,
                    doc_type=code, party1=p1, party2=p2, parcel=parcel, unverified="U",
                    recorded=_ms(2026, 12, 1, 17, 12, n))  # fmt: skip

    rows = [
        row(1, "DOT", "TESTOWNER A", "TESTOWNER CREDIT UNION", parcel="PTN OF 453021310001"),
        row(2, "FR", "TESTOWNER TITLE CO", "TESTOWNER B"),
        row(3, "JUDGE", "TESTOWNER C", "TESTOWNER BANK NA", parcel="453021310002"),
        row(4, "VOID", "VOID", "VOID"),
        row(5, "LI", "TESTOWNER D", "TESTOWNER DEPARTMENT"),
        row(6, "MARR", "TESTOWNER E", "TESTOWNER F", book="MARR"),
        row(7, "AF", "TESTOWNER G", "TESTOWNER H", book="MARR"),
    ]
    a = _adapter(sid, FakeAcclaim(cfg, rows, form=form))
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert body["released_through"] == "2021-09-29" and body["excluded"] == 3
    assert {r["doc_type"] for r in body["rows"]} == {"DOT", "FR", "JUDGE", "VOID"}
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_number"]: r for r in _of(out, "instrument")}
    assert {k: v["doc_type"] for k, v in inst.items()} == {
        "20260363601": "DEED_OF_TRUST", "20260363602": "RELEASE", "20260363603": "COURT_ORDER",
        "20260363604": "OTHER"}  # fmt: skip
    assert inst["20260363601"]["recorded_seq"] == 2026 * 10_000_000 + 363601
    assert _roles(out, f"{sid}:20260363602") == {"trustee": ["TESTOWNER TITLE CO"],
                                                 "borrower": ["TESTOWNER B"]}  # fmt: skip
    assert _roles(out, f"{sid}:20260363603") == {"other": ["TESTOWNER C", "TESTOWNER BANK NA"]}
    assert _roles(out, f"{sid}:20260363604") == {}  # 'VOID' names nobody
    assert {p["parcel_uid"] for p in _of(out, "instrument_parcel")} == {
        "53051-453021310001", "53051-453021310002"}  # fmt: skip
    assert "index_unverified" in _issues(out)
    # A config that trusts the date refuses the same day.
    with pytest.raises(RuntimeError, match="after the released-through date"):
        _adapter(sid, FakeAcclaim(cfg, rows, form=form), trust_released_through=True).fetch(
            FetchRequest({"day": "2026-12-01"})
        )
    # Without the book rule, an affidavit in the marriage book would load.
    body = json.loads(
        _adapter(sid, FakeAcclaim(cfg, rows, form=form), exclude_book_types=frozenset())
        .fetch(FetchRequest({"day": "2026-12-01"}))
        .content
    )
    assert body["excluded"] == 2 and "AF" in {r["doc_type"] for r in body["rows"]}


def test_kendo_2023_captcha_variable_and_one_row_per_party_pair() -> None:
    # Nevada (CA): the page sets 'var isCaptchaApplicable = false;' and the shared script runs
    # the reCAPTCHA only when it is true; one grid row per Direct/Indirect pair.
    sid = "ca.nevada.recorder_index"
    cfg = _cfg(sid)

    def row(n: int, inst: str, desc: str, p1: str, p2: str, apn: str = "") -> dict[str, Any]:
        return _raw(cfg, item_id=n, instrument=inst, book_type="OR", book_page="",
                    doc_type=desc, party1=p1, party2=p2, parcel=apn)  # fmt: skip

    rows = [
        row(1, "20260018124", "Abstract of Judgement", "TESTOWNER A", "TESTOWNER BANK NA",
            "012345678"),
        row(2, "20260018125", "Trust Deed", "TESTOWNER B", "TESTOWNER LENDER INC", "012345679"),
        row(3, "20260018125", "Trust Deed", "TESTOWNER C", "TESTOWNER LENDER INC", "012345679"),
        row(4, "20260018126", "State Release of Judgment", "TESTOWNER STATE", "TESTOWNER A"),
        row(5, "20260018127", "Notice of Support Judgement", "TESTOWNER D", "TESTOWNER COUNTY"),
    ]  # fmt: skip
    form = FORM + "<script> var isCaptchaApplicable = false; </script>"
    t = FakeAcclaim(cfg, rows, form=form)
    a = _adapter(sid, t)
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert t.posts[1][1] == {"captcha": "", "RecordDate": "12/1/2026",
                             "X-Requested-With": "XMLHttpRequest"}  # fmt: skip
    assert t.posts[2][1]["sort"] == "" and body["excluded"] == 1
    out = [(r.table, dict(r.row)) for r in a.normalize(f)]
    inst = {r["instrument_number"]: r["doc_type"] for r in _of(out, "instrument")}
    assert inst == {"20260018124": "ABSTRACT_OF_JUDGMENT", "20260018125": "DEED_OF_TRUST",
                    "20260018126": "RELEASE"}  # fmt: skip
    assert _roles(out, f"{sid}:20260018124") == {"debtor": ["TESTOWNER A"],
                                                 "creditor": ["TESTOWNER BANK NA"]}  # fmt: skip
    assert _roles(out, f"{sid}:20260018125") == {"borrower": ["TESTOWNER B", "TESTOWNER C"],
                                                 "lender": ["TESTOWNER LENDER INC"]}  # fmt: skip
    assert _roles(out, f"{sid}:20260018126") == {"creditor": ["TESTOWNER STATE"],
                                                 "debtor": ["TESTOWNER A"]}  # fmt: skip
    assert [p["parcel_uid"] for p in _of(out, "instrument_parcel")] == [
        "06057-012345678",
        "06057-012345679",
    ]
    on = FORM + "<script>var isCaptchaApplicable = true;</script>"
    with pytest.raises(CaptchaRequired):
        _adapter(sid, FakeAcclaim(cfg, rows, form=on)).fetch(FetchRequest({"day": "2026-12-01"}))


@pytest.mark.parametrize(
    ("sid", "substitution", "release", "doc_type"),
    [
        ("ca.nevada.recorder_index", "Substitution of Trustee", "Reconveyance", "RELEASE"),
        ("ca.nevada.recorder_index", "Substitution of Trustee", "Partial Reconveyance",
         "PARTIAL_RELEASE"),
        ("wa.chelan.recorder_index", "APPT", "FULLREC", "RELEASE"),
        ("wa.douglas.recorder_index", "SUBSTITUTION OF TRUSTEE", "FULL RECONVEYANCE", "RELEASE"),
        ("wa.pend_oreille.recorder_index", "SUBTR", "FR", "RELEASE"),
        ("wa.pend_oreille.recorder_index", "AP/TE", "PARREC", "PARTIAL_RELEASE"),
    ],
)  # fmt: skip
def test_a_substitution_that_also_reconveys_is_a_payoff(
    sid: str, substitution: str, release: str, doc_type: str
) -> None:
    # One paper, two index entries under one number. Typed by its first entry alone, the loan it
    # pays off would still read as open.
    cfg = _cfg(sid)

    def row(n: int, doc: int, code: str, p1: str, p2: str) -> dict[str, Any]:
        entry: dict[str, Any] = dict.fromkeys(cfg.columns, "")
        return entry | {"item_id": n, "instrument": f"2026001813{doc}", "doc_type": code,
                        "recorded": "2026/12/01 09:00:00", "party1": p1, "party2": p2}  # fmt: skip

    substitutes = (substitution, "TESTOWNER BANK NA", "TESTOWNER TITLE CO")
    pays = (release, "TESTOWNER TITLE CO", "TESTOWNER A")
    rows = [row(1, 0, *substitutes), row(2, 0, *pays), row(3, 1, *substitutes), row(4, 2, *pays),
            row(5, 3, *pays), row(6, 3, *substitutes)]  # fmt: skip
    content = canonical_json({"day": "2026-12-01", "total": 6, "missing": 0, "rows": rows})
    out = [(r.table, dict(r.row)) for r in _adapter(sid).normalize(
        Fetched(sid, "https://example.test/", AT, 200, content, ""))]  # fmt: skip
    assert {r["instrument_number"][-1]: r["doc_type"] for r in _of(out, "instrument")} == {
        "0": doc_type, "1": "SUBSTITUTE_TRUSTEE", "2": doc_type, "3": doc_type}  # fmt: skip
    # Each entry's parties keep its own roles: the new trustee is never the borrower.
    first, paid = cfg.spec(substitution), cfg.spec(release)
    assert first and paid
    want: dict[str, set[str]] = {}
    for spec, (_, p1, p2) in ((first, substitutes), (paid, pays)):
        want.setdefault(spec.party1, set()).add(p1)
        want.setdefault(spec.party2, set()).add(p2)
    for doc in "03":
        roles = _roles(out, f"{sid}:2026001813{doc}")
        assert {k: set(v) for k, v in roles.items()} == want
        assert roles["borrower"] == ["TESTOWNER A"]


@pytest.mark.parametrize(
    ("codes", "doc_type"),
    [
        (["SUBTR", "FR", "PARREC"], "PARTIAL_RELEASE"),
        (["SUBTR", "PARREC", "FR"], "PARTIAL_RELEASE"),
        # A release of something else says nothing about the loan.
        (["SUBTR", "REL/WS"], "SUBSTITUTE_TRUSTEE"),
        (["SUBTR", "PARREC", "REL/WS"], "SUBSTITUTE_TRUSTEE"),
        (["PARREC", "SUBTR", "REL/WS"], "PARTIAL_RELEASE"),
        # Nor does a paper that also makes a loan say which one it pays off.
        (["SUBTR", "FR", "DOT"], "SUBSTITUTE_TRUSTEE"),
        (["SUBTR", "DOT", "REL/WS"], "SUBSTITUTE_TRUSTEE"),
        (["DOT", "FR"], "DEED_OF_TRUST"),
    ],
)
def test_a_paper_with_other_entries_never_reads_as_a_full_payoff(
    codes: list[str], doc_type: str
) -> None:
    sid = "wa.pend_oreille.recorder_index"
    cfg = _cfg(sid)
    rows = [dict.fromkeys(cfg.columns, "") | {
                "item_id": n, "instrument": "20260018140", "doc_type": code,
                "recorded": "2026/12/01 09:00:00", "party1": "TESTOWNER A",
                "party2": "TESTOWNER B"}
            for n, code in enumerate(codes)]  # fmt: skip
    content = canonical_json({"day": "2026-12-01", "total": 9, "missing": 0, "rows": rows})
    out = [(r.table, dict(r.row)) for r in _adapter(sid).normalize(
        Fetched(sid, "https://example.test/", AT, 200, content, ""))]  # fmt: skip
    (paper,) = _of(out, "instrument")
    assert paper["doc_type"] == doc_type
    first = cfg.spec(codes[0])
    assert first
    if {*codes} & {"REL/WS", "DOT"}:  # left as its first entry has it, parties too
        assert set(_roles(out, f"{sid}:20260018140")) == {first.party1, first.party2}


def test_captcha_switches_and_released_dates() -> None:
    assert not acclaim.captcha_required("<script> var isCaptchaApplicable = false; </script>")
    assert acclaim.captcha_required("<script>var isCaptchaApplicable = true;</script>")
    assert acclaim.captcha_required("var isCaptchaApplicable='True';")
    assert not acclaim.captcha_required("if (isCaptchaApplicable == true) { submit(); }")
    assert not acclaim.captcha_required("if (false === true) { grecaptcha.execute(); }")
    assert acclaim.captcha_required("if (true === true) { grecaptcha.execute(); }")
    assert acclaim.released_through("Released through date: 12/9/2026 |") == date(2026, 12, 9)
    assert acclaim.released_through("Verified through: 12/16/2026 | Last CFN") == date(2026, 12, 16)
    assert acclaim.released_through("As of 12/17/2026") is None


def test_a_build_leaves_an_unreadable_day_but_never_a_captcha() -> None:
    skip = acclaim.AcclaimRecorderIndex.skip_errors
    assert issubclass(acclaim.DayRefused, skip)
    assert not issubclass(acclaim.CaptchaRequired, skip)
    assert not issubclass(RuntimeError, skip)


def test_an_old_midnight_read_under_daylight_saving_keeps_its_day() -> None:
    def ms(*at: int) -> str:
        return f"/Date({int(datetime(*at, tzinfo=UTC).timestamp() * 1000)})/"  # type: ignore[misc, arg-type]

    la = "America/Los_Angeles"
    # Midnight on 1913-10-25 as a server at UTC-7 sends it; the zone was at UTC-8 that year.
    assert acclaim.record_time(ms(1913, 10, 25, 7), la) == "1913/10/25 00:00:00"
    assert (
        acclaim.record_time(ms(1913, 10, 25, 12), la) == "1913/10/25 04:00:00"
    )  # other hours stay
    assert acclaim.record_time(ms(1913, 11, 3, 8), la) == "1913/11/03 00:00:00"
    assert acclaim.record_time(ms(2026, 12, 2, 7), la) == "2026/12/01 23:00:00"  # a real 11 pm


def test_another_days_row_is_left_out_only_when_a_new_session_shows_it_again() -> None:
    sid = "fl.highlands.recorder_index"
    cfg = _cfg(sid)
    own = _raw(cfg, instrument="100", recorded="2026/12/01", doc_type="DEED")
    other = _raw(cfg, instrument="101", recorded="2026/12/02", doc_type="DEED")
    # The site itself answers with the next day's document.
    t = FakeAcclaim(cfg, [own, other])
    a = _adapter(sid, t)
    a._session = CookieTransport()
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert (body["total"], body["other_days"], len(body["rows"])) == (1, 1, 1)
    assert len(t.gets) == 2  # the form was read again in a new session

    # An earlier search's grid: the new session shows this day's own document.
    class Stale(FakeAcclaim):
        def get(self, url: str, headers: Mapping[str, str],
                timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
            if len(self.gets) == 1:
                self.rows = [own]
            return super().get(url, headers, timeout)

    a = _adapter(sid, Stale(cfg, [other]))
    a._session = CookieTransport()
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["total"] == 1 and "other_days" not in body
    # Without a session to renew, the day is refused.
    with pytest.raises(acclaim.DayRefused, match="holds a row of 2026-12-02"):
        _adapter(sid, FakeAcclaim(cfg, [other])).fetch(FetchRequest({"day": "2026-12-01"}))
