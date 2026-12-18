"""NewVision BrowserView clerk index (ny.erie.clerk_index): JSON search API. Offline."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.fl.citrus_civil import ExportClient
from equity.adapters.newvision_browserview import (
    NewVisionBrowserView,
    browserview_adapters,
    captcha_flags,
    doc_key,
    load_config,
)
from equity.adapters.recorder_platform import ChallengeError, challenge_marker
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json, fetch_id
from equity.config import CONFIG_DIR
from equity.quality.gates import provenance_violations
from equity.schema.clock import fixed_clock
from equity.schema.enums import DOC_TYPES, REF_TYPES
from equity.schema.ids import sha256_hex
from equity.schema.load import load_rows

SID = "ny.erie.clerk_index"
AT = datetime(2026, 12, 11, 12, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / SID
INFO = {
    "name": "Test County Clerk",
    "authentication": "0",
    "freeAccessWithoutLogin": "0",
    "useRecaptcha": "0",
    "useRecaptchaV3": "0",
    "encryptData": "0",
    "verifyDate": "2026-11-24T00:00:00",
}


def _row(
    doc_id: int,
    code: str,
    party: str,
    name: str,
    cfn: str,
    amount: float | None = None,
    status: str = "V",
) -> dict[str, Any]:
    return {
        "doc_id": doc_id,
        "party_code": party,
        "party_name": name,
        "cross_party_name": "X",
        "rec_date": "2026-12-01T00:00:00",
        "doc_type": code,
        "file_num": cfn,
        "book": 386,
        "page": 8000 + doc_id % 1000,
        "consid_1": amount,
        "doc_status": status,
        "legal_1": None,
        "town": "-",
        "rowid": 1,
        "_total_rows": 0,
        "_max_rows": 1000,
    }


ROWS = {
    "104": [
        _row(11, "104", "*", "DOE JANE", "2026226817", 14439.74),
        _row(11, "104", "", "TEST FINANCE LLC", "2026226817", 14439.74),
    ],
    "102": [_row(12, "102", "*", "SATISFACTION", "2026226933")],
    "817": [_row(13, "817", "*", "ROE RICHARD", "2026226637", 14380.05, status="I")],
    "MTG": [
        _row(14, "MTG", "*", "DOE JANE", "2026227681", 204000.0),
        _row(14, "MTG", "*", "DOE JOHN", "2026227681", 204000.0),
        _row(14, "MTG", "", "TEST BANK NA", "2026227681", 204000.0),
    ],
    "DEED": [
        _row(15, "DEED", "*", "ROE RICHARD", "2026227680", 255000.0),
        _row(15, "DEED", "", "DOE JANE", "2026227680", 255000.0),
    ],
}
DETAILS = {
    " 12": {
        "id": 12,
        "book_type": "K ",
        "exec_date": None,
        "case_num": None,
        "rec_user_id": "x",
        "ud_2": "F-1-26",
        "links": [
            {
                "link_docid": 9,
                "link_cfn": "2019079960",
                "link_book": 322,
                "link_page": 1102,
                "link_doctype": "104",
                "link_booktype": "Q ",
                "invalid": 0,
            }
        ],
    },
}


class FakeApi:
    """BrowserView's clientinfo, search and document endpoints over a fixed day."""

    def __init__(self, info: Mapping[str, Any] = INFO, cap: int = 1000) -> None:
        self.info = dict(info)
        self.cap = cap
        self.searches: list[str] = []
        self.details: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if url.endswith("api/search/clientinfo"):
            return 200, json.dumps(self.info).encode(), "application/json"
        return 404, b"", "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        payload = json.loads(body)
        if url.endswith("api/search"):
            self.searches.append(payload["DocTypes"])
            rows = [r for c in payload["DocTypes"].split(",") for r in ROWS.get(c, [])]
            out = [dict(r, _total_rows=len(rows), _max_rows=self.cap) for r in rows[: self.cap]]
            return 200, json.dumps(out).encode(), "application/json"
        if url.endswith("api/document"):
            self.details.append(payload["ID"])
            return 200, json.dumps(DETAILS.get(payload["ID"], {})).encode(), "application/json"
        return 404, b"", "text/html"


def _adapter(api: FakeApi | None = None, **cfg: Any) -> tuple[NewVisionBrowserView, FakeApi]:
    api = api or FakeApi()
    client = ExportClient(
        min_interval_s=0,
        retries=0,
        transport=api.get,
        post_transport=api.post,
        sleep=lambda _s: None,
        now=lambda: AT,
    )
    cls = by_source_id(SID)
    a = cls(client=client)  # type: ignore[call-arg]
    assert isinstance(a, NewVisionBrowserView)
    if cfg:
        a.config = dataclasses.replace(a.config, **cfg)  # type: ignore[misc]
    return a, api


def _norm(body: Mapping[str, Any], at: datetime = AT) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(SID, "https://x.test/x", at, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in by_source_id(SID)().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_config_and_registration() -> None:
    classes = {c.source_id: c for c in browserview_adapters()}
    assert set(classes) == {SID}
    cls = by_source_id(SID)
    assert issubclass(cls, NewVisionBrowserView)
    cfg = cls.config  # type: ignore[attr-defined]
    assert cfg.county_fips == "36029" and cfg.base_url.startswith("https://ecclerk.erie.gov/")
    assert cfg.first_day == date(2016, 12, 11)  # owner decision 2026-12-11: 10 years
    assert cfg.min_interval_s >= 2
    for code, spec in cfg.codes.items():
        assert spec.doc_type in DOC_TYPES, code
        assert spec.ref is None or (spec.ref in REF_TYPES and spec.ref != "partial_release")
    assert cfg.codes["104"].mapping == ("JUDGMENT_LIEN", "debtor", "creditor")
    assert cfg.codes["102"].ref == "releases" and cfg.codes["109"].ref == "releases"
    assert cfg.codes["817"].doc_type == "TAX_LIEN_FEDERAL"
    assert cfg.codes["108T"].doc_type == "TAX_LIEN_STATE"
    assert cfg.codes["3C"].mapping == ("RELEASE", "borrower", "lender")
    # family, medical and public-assistance records are never searched
    for code in ("224", "305", "306", "326", "339", "TOD"):
        assert code not in cfg.codes
    terms = cfg.terms
    assert terms["owner_decision"].startswith("2026-12-11")
    assert {"url", "summary", "checked_on", "robots_checked_on", "cost_model"} <= set(terms)


def test_config_is_checked() -> None:
    raw = yaml.safe_load((CONFIG_DIR / "recorders" / f"{SID}.yaml").read_text())
    bad_type = {
        **raw,
        "codes": {
            **raw["codes"],
            "100": {"doc_type": "JUDGEMENT", "direct": "debtor", "reverse": "creditor"},
        },
    }
    with pytest.raises(ValueError, match="not in DOC_TYPES"):
        load_config(bad_type)
    bad_ref = {
        **raw,
        "codes": {
            **raw["codes"],
            "128": {
                "doc_type": "PARTIAL_RELEASE",
                "direct": "debtor",
                "reverse": "creditor",
                "ref": "partial_release",
            },
        },
    }
    with pytest.raises(ValueError, match="not allowed"):
        load_config(bad_ref)
    twice = {**raw, "search_groups": [*raw["search_groups"], [100]]}
    with pytest.raises(ValueError, match="more than one search group"):
        load_config(twice)
    with pytest.raises(ValueError, match="at least 2 s"):
        load_config({**raw, "min_interval_s": 1})


def test_partitions_need_the_owner_first_day() -> None:
    a, _ = _adapter(first_day=None)
    with pytest.raises(RuntimeError, match="first_day is not set"):
        list(a.partitions())
    a, _ = _adapter(first_day=date(2026, 11, 1))
    days = [p["day"] for p in a.partitions()]
    assert days[0] == "2026-11-01" and days[-1] == "2026-11-20"  # 21 days before 12-11


def test_captcha_or_login_flag_raises_before_any_search() -> None:
    assert captcha_flags(INFO) == []
    for flag in ("useRecaptchaV3", "useRecaptcha", "authentication", "encryptData"):
        a, api = _adapter(FakeApi({**INFO, flag: "1"}))
        with pytest.raises(ChallengeError, match=flag):
            a.fetch(FetchRequest({"day": "2026-12-01"}))
        assert api.searches == [] and api.details == []


def test_challenge_page_raises() -> None:
    assert challenge_marker('<div class="g-recaptcha" data-sitekey="x">') == "g-recaptcha"
    assert challenge_marker("<title>Just a moment...</title>") is not None
    assert challenge_marker('[{"party_name": "DOE JANE"}]') is None

    class Walled(FakeApi):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            return 403, b'<script src="/cdn-cgi/challenge-platform/x.js"></script>', "text/html"

    a, _ = _adapter(Walled())
    with pytest.raises(ChallengeError):
        a.fetch(FetchRequest({"day": "2026-12-01"}))


def test_fetch_searches_groups_and_reads_details_for_refs() -> None:
    a, api = _adapter()
    f = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(f.content)
    assert len(api.searches) == len(a.config.search_groups)
    assert api.details == [" 12"]  # only the satisfaction's code names a ref
    assert body["verify_date"] == "2026-11-24T00:00:00"
    assert {r["doc_id"] for r in body["rows"]} == {11, 12, 13, 14, 15}
    assert "cross_party_name" not in body["rows"][0] and "rowid" not in body["rows"][0]
    assert body["details"]["12"] == {
        "book_type": "K ",
        "case_num": None,
        "exec_date": None,
        "links": [
            {
                "invalid": 0,
                "link_book": 322,
                "link_cfn": "2019079960",
                "link_doctype": "104",
                "link_page": 1102,
            }
        ],
    }


def test_capped_group_is_split_code_by_code() -> None:
    a, api = _adapter(FakeApi(cap=2), search_groups=(("104", "102", "MTG"),))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert api.searches == ["104,102,MTG", "104", "102", "MTG"]
    assert [s["split"] for s in body["searches"]] == [True, False, False, False]
    capped = body["searches"][-1]
    assert capped["codes"] == ["MTG"] and capped["total"] == 3 and capped["rows"] == 2
    issues = _of(_norm(body), "data_issue")
    assert [i["issue_code"] for i in issues if i["issue_code"] == "search_capped"] == [
        "search_capped"
    ]


def test_normalize_roles_amounts_and_refs() -> None:
    a, _ = _adapter()
    out = _norm(json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content))
    inst = {r["instrument_uid"]: r for r in _of(out, "instrument")}
    j = inst[f"{SID}:2026226817"]
    assert j["doc_type"] == "JUDGMENT_LIEN" and j["principal_amount"] == Decimal("14439.74")
    assert j["recorded_on"] == date(2026, 12, 1) and j["recorded_seq"] == 2026226817
    assert j["book"] == "386" and j["instrument_number"] == "2026226817"
    assert inst[f"{SID}:2026227680"]["consideration"] == Decimal("255000.00")
    assert inst[f"{SID}:2026227680"]["principal_amount"] is None
    assert inst[f"{SID}:2026226933"]["book_type"] == "K"
    parties = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted(
        (r["instrument_uid"].split(":")[1], parties[r["party_id"]], r["role"])
        for r in _of(out, "instrument_party")
    )
    assert ("2026226817", "DOE JANE", "debtor") in roles
    assert ("2026226817", "TEST FINANCE LLC", "creditor") in roles
    assert ("2026227681", "DOE JOHN", "borrower") in roles
    assert ("2026227681", "TEST BANK NA", "lender") in roles
    assert ("2026227680", "DOE JANE", "grantee") in roles
    assert "SATISFACTION" not in parties.values()  # a placeholder names nobody
    refs = [
        (r["from_uid"], r["to_uid"], r["ref_type"], r["scope_parcel_uid"], r["method"])
        for r in _of(out, "instrument_ref")
    ]
    assert refs == [(f"{SID}:2026226933", f"{SID}:2019079960", "releases", None, "index_xref")]
    issues = [(i["issue_code"], i["detail"].get("code")) for i in _of(out, "data_issue")]
    assert issues == [("unverified_index_entry", "817")]


def test_normalize_issues() -> None:
    body = {
        "day": "2026-12-01",
        "verify_date": None,
        "searches": [],
        "details": {},
        "rows": [
            _row(21, "102", "*", "SATISFACTION", "2026000001"),
            _row(22, "ZZZ", "*", "DOE JANE", "2026000002"),
            dict(_row(23, "104", "*", "DOE JANE", ""), book=None),
        ],
    }
    out = _norm(body)
    codes = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert codes == ["detail_page_missing", "missing_doc_type_or_recorded_date", "unknown_doc_code"]
    assert {i["doc_type"] for i in _of(out, "instrument")} == {"RELEASE", "OTHER"}
    later = _norm(body, at=datetime(2026, 11, 30, tzinfo=UTC))
    assert {i["issue_code"] for i in _of(later, "data_issue")} >= {"recorded_after_retrieval"}
    assert _of(later, "instrument") == []


def test_documents_sharing_a_file_number_keep_their_own_keys() -> None:
    body = {
        "day": "2026-12-01",
        "verify_date": None,
        "searches": [],
        "details": {},
        "rows": [
            _row(31, "104", "*", "DOE JANE", "2026000009"),
            _row(31, "104", "", "TEST BANK NA", "2026000009"),
            _row(32, "104", "*", "DOE JOHN", "2026000009"),
            dict(_row(33, "104", "*", "DOE JOHN", "2026000009"), book=None),
            _row(34, "104", "*", "DOE JANE", "2026000010"),
        ],
    }
    out = _norm(body)
    uids = sorted(i["instrument_uid"] for i in _of(out, "instrument"))
    assert uids == [
        f"{SID}:2026000009:104:386-8031",
        f"{SID}:2026000009:104:386-8032",
        f"{SID}:2026000009:doc-33",
        f"{SID}:2026000010",
    ]
    assert {i["instrument_number"] for i in _of(out, "instrument")} == {
        "2026000009",
        "2026000010",
    }
    shared = [i for i in _of(out, "data_issue") if i["issue_code"] == "file_number_shared"]
    assert sorted(i["detail"]["doc_id"] for i in shared) == ["31", "32", "33"]
    records = [r["source_record_id"] for r in _of(out, "source_record")]
    assert len(records) == len(set(records))


def test_doc_key() -> None:
    assert doc_key("2026227329", "100", 386, 8471) == "2026227329"
    assert doc_key("", "104", 322, 1102) == "104:322-1102"
    assert doc_key(None, "104", None, 1) is None


def test_fixture_is_pseudonymized_and_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    clock = fixed_clock(datetime(2026, 12, 11, 13, tzinfo=UTC))
    paths = sorted(FIX.glob("*.json"))
    assert paths
    cls = by_source_id(SID)
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            assert r["party_name"].startswith("TESTOWNER") or r["party_name"] == "SATISFACTION"
            assert "cross_party_name" not in r
        for d in data["details"].values():
            assert d is None or d["case_num"] is None or d["case_num"].startswith("TEST-")
        content = path.read_bytes()
        fetched = Fetched(SID, path.as_uri(), AT, 200, content, "application/json")
        load_rows(
            empty_db,
            "fetch_log",
            [
                {
                    "fetch_id": fetch_id(fetched),
                    "source_id": SID,
                    "adapter": cls.__name__,
                    "adapter_version": cls.adapter_version,
                    "request": fetched.request,
                    "retrieved_at": AT,
                    "http_status": 200,
                    "content_sha256": sha256_hex(content),
                    "raw_path": str(path),
                    "bytes": len(content),
                }
            ],
            clock,
        )
        by_table: dict[str, list[dict[str, Any]]] = {}
        for item in cls().normalize(fetched):
            by_table.setdefault(item.table, []).append(dict(item.row))
        for table, rows in by_table.items():
            load_rows(empty_db, table, rows, clock)
    n = empty_db.execute(
        "SELECT count(*), count(*) FILTER (WHERE doc_type = 'JUDGMENT_LIEN') FROM instrument"
    ).fetchone()
    assert n is not None and n[0] > 20 and n[1] > 0
    refs = empty_db.execute("SELECT count(*) FROM instrument_ref").fetchone()
    assert refs is not None and refs[0] > 0
    assert provenance_violations(empty_db) == []
