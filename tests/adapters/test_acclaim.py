"""The AcclaimWeb platform adapter (src/equity/adapters/acclaim.py) and its county configs
(config/recorders/*.yaml with platform: acclaim): disclaimer click-through, form postback,
Kendo and Telerik grids, book-type keys, case-number exclusions, amounts. Offline."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pytest

from equity.adapters import acclaim
from equity.adapters.acclaim import (
    AcclaimConfig,
    AcclaimRecorderIndex,
    CaptchaRequired,
    DocSpec,
    UnreadableDay,
    adapter_for,
    all_acclaim_adapters,
    load_config,
    record_time,
    type_key,
)
from equity.adapters.base import Fetched, FetchRequest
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
    "ca.nevada.recorder_index": ("06057", "kendo"),
    "co.eagle.recorder_index": ("08037", "telerik"),
    "nj.hudson.recorder_index": ("34017", "telerik"),
    "wa.chelan.recorder_index": ("53007", "telerik"),
    "wa.douglas.recorder_index": ("53017", "kendo"),
}
# Counties whose index runs months behind (released through about 3 months back when read on
# 2026-12-15): health and the fixture use an earlier, released day.
SAMPLE_DAY = {"wa.chelan.recorder_index": date(2026, 9, 1),
              "wa.douglas.recorder_index": date(2026, 9, 1)}  # fmt: skip


def _sample_day(sid: str) -> date:
    return SAMPLE_DAY.get(sid, date(2026, 12, 1))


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
        results: str | None = None,
        grid_error: str | None = None,
        search_fail: int = 0,
        then: Sequence[list[dict[str, Any]]] = (),
    ) -> None:
        self.cfg, self.rows, self.form, self.expire = cfg, rows, form, expire
        self.disclaimer_page, self.results, self.grid_error = disclaimer_page, results, grid_error
        self.search_fail = search_fail  # the first N searches answer the site's search error
        self.then = list(then)  # the rows the second, third... search shows (else the same)
        self.searches = 0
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
            assert self.accepted
            if self.search_fail:
                self.search_fail -= 1
                return 200, b"ShowError( 'Error in executing the search. ')", "text/html"
            self.searches += 1
            if self.searches > 1 and self.then:
                self.rows = self.then.pop(0)
            page = self.results or f'<div id="{cfg.results_marker}"></div>'
            return 200, page.encode(), "text/html"
        assert url == cfg.grid_url
        if self.grid_error is not None:
            return 500, self.grid_error.encode(), "text/html"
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
    assert cfg.disclaimer_url == cfg.base_url + "search/Disclaimer"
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
    paths = acclaim.config_files()
    sids = {load_config(p.relative_to(p.parents[1]).as_posix()).source_id for p in paths}
    assert sids == set(COUNTIES) | {"oh.hamilton.recorder_index"}
    for sid in COUNTIES:
        cls = by_source_id(sid)
        assert issubclass(cls, AcclaimRecorderIndex) and cls.source_id == sid
        assert cls.config_file == f"recorders/{sid}.yaml" and cls in REGISTRY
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
    last = date(2026, 12, 11) - timedelta(days=_cfg(sid).index_lag_days)  # the fake clock's day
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
    assert deed["doc_type"] == "DEED" and deed["consideration"] == "550000.0"
    assert deed["principal_amount"] is None and deed["amount_source"] == "index"
    assert deed["instrument_number"] is None and deed["book_type"] == "D"
    assert (deed["book"], deed["page"], deed["recorded_seq"]) == ("5155", "1", None)
    assert deed["legal_desc_raw"] == "LOT 7 TEST" and deed["recorded_on"] == date(2026, 12, 1)
    mtg = inst[f"{sid}:MTG-5155-2"]
    assert mtg["doc_type"] == "MORTGAGE" and mtg["principal_amount"] == "412500.0"
    assert mtg["consideration"] is None and mtg["amount_source"] == "index"
    lien = inst[f"{sid}:LN-5155-3"]
    assert lien["doc_type"] == "TAX_LIEN_FEDERAL" and lien["principal_amount"] == "128921.0"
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
    assert inst["202662306"]["principal_amount"] == "351200.0"
    assert inst["202662309"]["consideration"] == "439000.0"
    assert inst["202662305"]["doc_type"] == "JUDGMENT_LIEN"
    assert inst["202662305"]["principal_amount"] is None  # judgments carry no amount here
    assert not _issues(out)
    cfg_ = _cfg(sid)
    assert cfg_.excluded_case("2026-DP-12") and cfg_.excluded_case("26 MM 1")
    assert not cfg_.excluded_case("2026 CA 000123") and not cfg_.excluded_case(None)


def test_substitution_with_reconveyance_is_a_release() -> None:
    """Nevada CA indexes "Substitution of Trustee and Reconveyance" as two rows of one
    instrument, the substitution first: the reconveyance types the document."""
    sid = "fl.santa_rosa.recorder_index"
    cfg = _cfg(sid)
    types = {**cfg.types,
             type_key("SUBSTITUTION OF TRUSTEE"): DocSpec("SUBSTITUTE_TRUSTEE", "other", "other"),
             type_key("RECONVEYANCE"): DocSpec("RELEASE", "lender", "borrower")}  # fmt: skip

    def row(n: int, inst: str, doc_type: str) -> dict[str, Any]:
        return _raw(cfg, item_id=n, instrument=inst, book_type="OR", book_page=f"4812/{n}",
                    doc_type=doc_type, party1="TESTOWNER TRUSTEE CO", party2="TESTOWNER A",
                    recorded=_ms(2026, 12, 1, 14, 0, n))  # fmt: skip

    rows = [row(1, "202662301", "SUBSTITUTION OF TRUSTEE"),
            row(2, "202662301", "RECONVEYANCE"),
            row(3, "202662302", "SUBSTITUTION OF TRUSTEE")]  # fmt: skip
    _, out = _fetch_norm(sid, rows, types=types)
    inst = {r["instrument_number"]: r["doc_type"] for r in _of(out, "instrument")}
    assert inst == {"202662301": "RELEASE", "202662302": "SUBSTITUTE_TRUSTEE"}
    assert "conflicting_doc_types" in _issues(out)  # still reported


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
    for flag in ("true", "1"):  # the ca.nevada switch, turned on
        switch = f"<script>var isCaptchaApplicable = {flag};</script></form>"
        t = FakeAcclaim(cfg, rows, form=FORM.replace("</form>", switch))
        with pytest.raises(CaptchaRequired):
            _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    off = '<script src="recaptcha/api.js?render=k"></script>'
    off += '<script>var isCaptchaApplicable = false;</script><input name="captcha" value="" />'
    assert not acclaim.captcha_required(off)
    t = FakeAcclaim(cfg, rows, form="<html>no form here</html>")
    with pytest.raises(RuntimeError, match="no search form"):
        _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))


@pytest.mark.parametrize("sid", ["sc.horry.recorder_index", "fl.santa_rosa.recorder_index"])
def test_empty_day_has_no_grid(sid: str) -> None:
    """A day with no documents: the page names the grid only in a script and echoes the
    date; the grid is not asked for (the live sites answer HTTP 500 there)."""
    cfg = _cfg(sid)
    empty = f'<input value="12/1/2026" /><script>$("#{cfg.results_marker}")</script>'
    t = FakeAcclaim(cfg, [], results=empty)
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert (body["total"], body["rows"]) == (0, [])
    assert cfg.grid_url not in [u for u, _ in t.posts]
    padded = empty.replace("12/1/2026", "12/01/2026")
    body = json.loads(
        _adapter(sid, FakeAcclaim(cfg, [], results=padded))
        .fetch(FetchRequest({"day": "2026-12-01"}))
        .content
    )
    assert body["total"] == 0
    other_day = empty.replace("12/1/2026", "12/2/2026")
    with pytest.raises(RuntimeError, match="no results grid"):
        _adapter(sid, FakeAcclaim(cfg, [], results=other_day)).fetch(
            FetchRequest({"day": "2026-12-01"})
        )


def test_a_day_the_county_grid_cannot_build_is_a_recorded_gap() -> None:
    """fl.duval 2018-08-06: one record's control character breaks the whole day's grid (every
    page, every size). The day is stored empty with a day_unreadable issue; other 500s stop."""
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    bad = ("<html><head><title>'\x1e', hexadecimal value 0x1E, is an invalid character. Line "
           "8152, position 129.</title></head></html>")  # fmt: skip
    f = _adapter(sid, FakeAcclaim(cfg, [], grid_error=bad)).fetch(
        FetchRequest({"day": "2026-12-01"})
    )
    body = json.loads(f.content)
    assert body["rows"] == [] and "0x1E" in body["unreadable"]
    out = [(r.table, dict(r.row)) for r in _adapter(sid).normalize(f)]
    (issue,) = _of(out, "data_issue")
    assert issue["issue_code"] == "day_unreadable" and issue["detail"]["day"] == "2026-12-01"
    assert not _of(out, "instrument")
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(sid, FakeAcclaim(cfg, [], grid_error="<html>Server Error</html>")).fetch(
            FetchRequest({"day": "2026-12-01"})
        )


def test_a_day_the_county_search_fails_on_is_a_gap_only_if_the_day_before_searches() -> None:
    """ca.nevada 2026-05-04: the search answers only "Error in executing the search" in every
    session while 2026-05-05 searches. The day is a recorded gap when the day before still
    searches; when that fails too the site is failing and the build stops."""
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    t = FakeAcclaim(cfg, [], search_fail=1)
    f = _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert body["rows"] == [] and "Error in executing the search" in body["unreadable"]
    assert [u for u, _ in t.posts if u != cfg.disclaimer_url] == [cfg.search_url] * 2
    (issue,) = _of([(r.table, dict(r.row)) for r in _adapter(sid).normalize(f)], "data_issue")
    assert issue["issue_code"] == "day_unreadable"
    with pytest.raises(RuntimeError, match="the search fails for 2026-12-01 and for 2026-11-30"):
        _adapter(sid, FakeAcclaim(cfg, [], search_fail=2)).fetch(
            FetchRequest({"day": "2026-12-01"})
        )


def test_a_row_of_another_day_is_left_to_its_day_and_noted() -> None:
    """oh.hamilton 2015-02-04: one of the grid's 490 rows was recorded 2015-02-05, and that
    day's own search lists it too. It is left out of this day and noted; a grid with none of
    the day's own rows still stops (a stale grid)."""
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    rows = [_raw(cfg, item_id=1, instrument="2026276001", book_page="1/1", doc_type="DEED",
                 party1="TESTOWNER A", party2="TESTOWNER B"),
            _raw(cfg, item_id=2, instrument="2026277001", book_page="1/2", doc_type="DEED",
                 party1="TESTOWNER C", party2="TESTOWNER D", recorded="2026/12/02")]  # fmt: skip
    body, out = _fetch_norm(sid, rows)
    assert [r["instrument"] for r in body["rows"]] == ["2026276001"]
    assert body["missing"] == 0
    assert body["other_day"] == [
        {"item_id": 2, "instrument": "2026277001", "recorded": "2026/12/02"}
    ]
    (issue,) = _of(out, "data_issue")
    assert issue["issue_code"] == "rows_of_other_day"
    assert issue["detail"] == {"day": "2026-12-01", "rows": body["other_day"]}
    assert [i["instrument_number"] for i in _of(out, "instrument")] == ["2026276001"]
    with pytest.raises(RuntimeError, match="holds a row of 2026-12-02 and none of its own"):
        _fetch_norm(sid, rows[1:])


def test_a_grid_of_another_days_rows_only_is_an_empty_day_if_that_day_lists_them_and_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """oh.hamilton 2012-11-12 (a holiday): the grid holds one row, recorded 2012-11-13, which
    that day's own search lists among 631. The day has no rows and the stray is noted. A grid
    that is the other day's whole grid (stale), or whose row that day does not list, stops."""
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    stray = _raw(
        cfg,
        item_id=2,
        instrument="2026277001",
        book_page="1/2",
        doc_type="DEED",
        party1="TESTOWNER C",
        party2="TESTOWNER D",
        recorded="2026/12/02",
    )
    more = _raw(cfg, item_id=3, instrument="2026277002", book_page="1/3", doc_type="DEED",
                party1="TESTOWNER E", party2="TESTOWNER F", recorded="2026/12/02")  # fmt: skip
    t = FakeAcclaim(cfg, [stray], then=[[stray, more]])
    f = _adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert body["rows"] == [] and body["missing"] == 0 and "unreadable" not in body
    assert body["other_day"] == [
        {"item_id": 2, "instrument": "2026277001", "recorded": "2026/12/02"}
    ]
    assert [u for u, _ in t.posts if u == cfg.search_url] == [cfg.search_url] * 2
    out = [(r.table, dict(r.row)) for r in _adapter(sid).normalize(f)]
    (issue,) = _of(out, "data_issue")
    assert issue["issue_code"] == "rows_of_other_day" and not _of(out, "instrument")
    with pytest.raises(RuntimeError, match="2026-12-02's whole grid, and every grid of the"):
        _adapter(sid, FakeAcclaim(cfg, [stray])).fetch(FetchRequest({"day": "2026-12-01"}))
    with pytest.raises(RuntimeError, match="own search does not list it"):
        _adapter(sid, FakeAcclaim(cfg, [stray], then=[[more]])).fetch(
            FetchRequest({"day": "2026-12-01"})
        )
    # oh.hamilton 2005-09-26 once left out a row it lists: that day is searched once more.
    t = FakeAcclaim(cfg, [stray], then=[[more], [stray, more]])
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["rows"] == [] and [r["item_id"] for r in body["other_day"]] == [2]
    assert [u for u, _ in t.posts if u == cfg.search_url] == [cfg.search_url] * 3
    a = _adapter(sid, FakeAcclaim(cfg, [stray]))
    searched = a._searched_rows

    def unreadable_after_the_first(on: date) -> tuple[int, list[dict[str, Any]]]:
        if on != date(2026, 12, 1):
            raise UnreadableDay("HTTP 500: Error reading record")
        return searched(on)

    monkeypatch.setattr(a, "_searched_rows", unreadable_after_the_first)
    with pytest.raises(RuntimeError, match="2026-12-02 cannot be read: HTTP 500") as e:
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    assert not isinstance(e.value, UnreadableDay)  # not a gap of 2026-12-01


def test_a_grid_that_is_another_days_whole_grid_is_searched_again() -> None:
    """oh.hamilton 2007-03-17 (a Saturday) shows the two rows of Sunday 2007-03-18, all that
    day's own search shows. The grid may be the search before's (stale): after a day of the
    week before that shows other rows, the day is searched again; the same rows again make it a
    day with no rows of its own, other rows stop."""
    sid = "fl.duval.recorder_index"
    cfg = _cfg(sid)
    stray = _raw(
        cfg,
        item_id=2,
        instrument="2026277001",
        book_page="1/2",
        doc_type="DEED",
        party1="TESTOWNER C",
        party2="TESTOWNER D",
        recorded="2026/12/02",
    )
    prior = _raw(cfg, item_id=1, instrument="2026275001", book_page="1/1", doc_type="DEED",
                 party1="TESTOWNER A", party2="TESTOWNER B", recorded="2026/11/30")  # fmt: skip
    t = FakeAcclaim(cfg, [stray], then=[[stray], [prior], [stray]])
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["rows"] == [] and body["missing"] == 0
    assert [r["item_id"] for r in body["other_day"]] == [2]
    assert [u for u, _ in t.posts if u == cfg.search_url] == [cfg.search_url] * 4
    days = [f for u, f in t.posts if u == cfg.search_url]
    assert days[1] != days[0] and days[2] not in (days[0], days[1]) and days[3] == days[0]
    with pytest.raises(RuntimeError, match="2026-12-02's whole grid \\(a stale grid\\)"):
        _adapter(sid, FakeAcclaim(cfg, [stray], then=[[stray], [prior], [prior]])).fetch(
            FetchRequest({"day": "2026-12-01"})
        )
    # oh.hamilton 1949-10-19: the eight days before are empty; the ninth shows other rows.
    t = FakeAcclaim(cfg, [stray], then=[[stray], *[[]] * 8, [prior], [stray]])
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["rows"] == [] and [r["item_id"] for r in body["other_day"]] == [2]
    assert [u for u, _ in t.posts if u == cfg.search_url] == [cfg.search_url] * 12
    # oh.hamilton 1945-06-13: the whole month before is empty; a day of the latest two weeks
    # shows other rows.
    t = FakeAcclaim(cfg, [stray], then=[[stray], *[[]] * 31, [], [prior], [stray]])
    body = json.loads(_adapter(sid, t).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert body["rows"] == [] and [r["item_id"] for r in body["other_day"]] == [2]
    days = [f for u, f in t.posts if u == cfg.search_url]
    assert len(days) == 36 and days[-1] == days[0] and days[-2] not in days[2:33]


def test_record_time() -> None:
    assert record_time(" 2026/12/01 ", None) == "2026/12/01"
    assert record_time(_ms(2026, 12, 1, 14, 6, 37), "America/Chicago") == "2026/12/01 08:06:37"
    assert record_time(None, None) == ""
    with pytest.raises(RuntimeError, match="timezone"):
        record_time(_ms(2026, 12, 1), None)


def test_record_time_before_1987_is_read_by_the_servers_daylight_rule() -> None:
    """co.eagle, nj.hudson and wa.chelan send 1986-04-25's midnight as daylight time (the
    server's 1987-2006 rule starts it on the first Sunday of April, April 6), where the law of
    1986 started it on April 27: read by the tz database it is 1986-04-24 23:00."""
    assert record_time(_ms(1986, 4, 25, 6), "America/Denver") == "1986/04/25 00:00:00"
    assert record_time(_ms(1986, 4, 25, 4), "America/New_York") == "1986/04/25 00:00:00"
    assert record_time(_ms(1986, 4, 25, 22, 2), "America/Los_Angeles") == "1986/04/25 15:02:00"
    assert record_time(_ms(1985, 4, 8, 6), "America/Denver") == "1985/04/08 00:00:00"
    # Before the first Sunday of April, after the real start and after October: standard
    # and daylight time as the law had them.
    assert record_time(_ms(1986, 4, 4, 7), "America/Denver") == "1986/04/04 00:00:00"
    assert record_time(_ms(1986, 4, 28, 6), "America/Denver") == "1986/04/28 00:00:00"
    assert record_time(_ms(1986, 10, 27, 7), "America/Denver") == "1986/10/27 00:00:00"
    # 1974: the law's daylight time from January 6; the server's from April 7.
    assert record_time(_ms(1974, 1, 10, 7), "America/Denver") == "1974/01/10 00:00:00"
    # From 1987 the server and the tz database agree; a zone without daylight time is as is.
    assert record_time(_ms(1987, 4, 3, 7), "America/Denver") == "1987/04/03 00:00:00"
    assert record_time(_ms(1987, 4, 6, 6), "America/Denver") == "1987/04/06 00:00:00"
    assert record_time(_ms(1986, 4, 25, 7), "America/Phoenix") == "1986/04/25 00:00:00"


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_health(sid: str) -> None:
    cfg = _cfg(sid)
    day = _sample_day(sid)
    rows = [_raw(cfg, item_id=n, instrument=f"2026{n:06d}", book_type="OR",
                 book_page=f"1/{n}", doc_type="DEED", recorded=day.strftime("%Y/%m/%d"))
            for n in range(cfg.health_min_total + 1)]  # fmt: skip
    t = FakeAcclaim(cfg, rows)
    report = _adapter(sid, t).health()
    assert report.ok, report
    assert cfg.health_day == day
    report = _adapter(sid, FakeAcclaim(cfg, rows[:3])).health()
    assert not report.ok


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
        assert data["day"] == _sample_day(sid).isoformat() and data["rows"], path.name
        for r in data["rows"]:
            assert set(r) == set(cfg.columns), path.name
            for col in ("party1", "party2"):
                names = r[col].split(cfg.name_separator) if cfg.name_separator else [r[col]]
                assert all(not n or n.startswith("TESTOWNER ") for n in names), path.name
            assert r.get("legal", "") in ("", "LOT 1 TEST SUBDIVISION"), path.name
            assert not cfg.excluded(r["doc_type"], r.get("book_type")), r["doc_type"]
            assert not cfg.excluded_case(r.get("case_number")), r.get("case_number")
            assert cfg.spec(r["doc_type"], r.get("book_type")) is not None, r["doc_type"]
        f = Fetched(sid, path.as_uri(), AT, 200, path.read_bytes(), "")
        out = [(r.table, dict(r.row)) for r in cls().normalize(f)]
        assert "unknown_doc_code" not in _issues(out), path.name
        instruments = _of(out, "instrument")
        assert len(instruments) == len(acclaim.documents(data["rows"], cfg.doc_key))
        assert all(i["recorded_on"] == _sample_day(sid) for i in instruments)
        assert {"instrument", "instrument_party", "party", "source_record"} <= {t for t, _ in out}
        if "parcel" in cfg.columns:
            assert _of(out, "instrument_parcel"), path.name
