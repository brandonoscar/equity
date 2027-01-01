"""NewVision BrowserView clerk index (ny.erie.clerk_index, fl.osceola.recorder_index): JSON
search API. Offline."""

from __future__ import annotations

import dataclasses
import json
import re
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
OSC = "fl.osceola.recorder_index"
CUMB = "ri.cumberland.recorder_index"
AT = datetime(2026, 12, 11, 12, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
FIX = FIXTURES / SID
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
        self.rows: Mapping[str, list[dict[str, Any]]] = ROWS
        self.searches: list[str] = []
        self.parties: list[str] = []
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
            party = payload.get("Party", "")
            self.parties.append(party)
            rows = [r for c in payload["DocTypes"].split(",") for r in self.rows.get(c, [])
                    if re.sub("[^A-Z0-9]", "", r["party_name"]).startswith(party)]  # fmt: skip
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


def _norm(
    body: Mapping[str, Any], at: datetime = AT, sid: str = SID
) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(sid, "https://x.test/x", at, 200, canonical_json(body), "application/json")
    return [(r.table, dict(r.row)) for r in by_source_id(sid)().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_config_and_registration() -> None:
    classes = {c.source_id: c for c in browserview_adapters()}
    assert set(classes) == {SID, OSC, CUMB, "nj.salem.recorder_index"}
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
    assert cfg.direct_party_code == "*"


def test_osceola_config() -> None:
    cls = by_source_id(OSC)
    assert issubclass(cls, NewVisionBrowserView)
    cfg = cls.config
    assert cfg.county_fips == "12097"
    assert cfg.base_url == "https://officialrecords.osceolaclerk.org/browserview/"
    assert cfg.first_day == date(2016, 12, 11) and cfg.min_interval_s >= 3
    assert cfg.direct_party_code == "D"  # this site marks the parties D and R
    for code, spec in cfg.codes.items():
        assert spec.doc_type in DOC_TYPES, code
        assert spec.ref is None or (spec.ref in REF_TYPES and spec.ref != "partial_release")
    # Florida clerk indexes put the claimant first: direct = creditor.
    assert cfg.codes["JUDG"].mapping == ("JUDGMENT_LIEN", "creditor", "debtor")
    assert cfg.codes["JUDG CC"].ref == "re_records"
    assert cfg.codes["SAT"].mapping == ("RELEASE", "creditor", "debtor")
    assert cfg.codes["SAT"].ref == "releases"
    assert cfg.codes["MTG"].mapping == ("MORTGAGE", "borrower", "lender")
    assert cfg.codes["FTL"].doc_type == "TAX_LIEN_FEDERAL"
    # family-law, vital, military, Medicaid, probate and order codes are never searched
    for code in ("FAMLAW", "FAMILY", "MIN INJ", "ADOPT", "MARR LIC", "DEATH", "MILITARY",
                 "MEDLIEN", "PROB", "ORD", "DPR"):  # fmt: skip
        assert code not in cfg.codes
    assert cfg.amount_doc_types == frozenset() and cfg.terms["checked_on"] == date(2026, 12, 17)
    # the scrubbed legal description is a declared placeholder for the privacy check
    assert "LOT 1 - TEST SUBDIVISION" in cls.fixture_placeholders()


def test_direct_party_code_and_placeholder_execution_date() -> None:
    def row(party: str, name: str) -> dict[str, Any]:
        return {**_row(31, "JUDG CC", party, name, "2026155586"), "consid_1": None}

    body: dict[str, Any] = {
        "day": "2026-12-01",
        "verify_date": None,
        "searches": [],
        "rows": [row("D", "TEST FINANCE LLC"), row("R", "DOE JANE")],
        "details": {
            "31": {
                "book_type": "O ",
                "case_num": None,
                "exec_date": "1900-01-01T00:00:00",
                "links": [
                    {
                        "invalid": 0,
                        "link_book": "1245",
                        "link_cfn": "95025316",
                        "link_doctype": "JUDG",
                        "link_page": "988",
                    }
                ],
            }
        },
    }
    out = _norm(body, sid=OSC)
    parties = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = {(parties[r["party_id"]], r["role"]) for r in _of(out, "instrument_party")}
    assert roles == {("TEST FINANCE LLC", "creditor"), ("DOE JANE", "debtor")}
    (inst,) = _of(out, "instrument")
    assert inst["doc_type"] == "JUDGMENT_LIEN" and inst["executed_on"] is None
    refs = [(r["to_uid"], r["ref_type"]) for r in _of(out, "instrument_ref")]
    assert refs == [(f"{OSC}:95025316", "re_records")]
    # The same rows under Erie's "*" mark (as Erie's judgment roll 104): nobody is direct.
    as_104 = [dict(r, doc_type="104") for r in body["rows"]]
    erie = _norm({**body, "rows": as_104, "details": {}}, sid=SID)
    assert {r["role"] for r in _of(erie, "instrument_party")} == {"creditor"}
    # A real execution date is kept.
    body["details"]["31"]["exec_date"] = "2026-11-30T00:00:00"
    (inst,) = _of(_norm(body, sid=OSC), "instrument")
    assert inst["executed_on"] == date(2026, 11, 30)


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
    assert api.searches[:4] == ["104,102,MTG", "104", "102", "MTG"]
    assert [s["split"] for s in body["searches"]] == [True, False, False, False]
    assert "search_capped" not in [i["issue_code"] for i in _of(_norm(body), "data_issue")]


def _codes_day(names: list[str], cap: int) -> tuple[dict[str, Any], FakeApi]:
    """One day of mortgages, a document a name, on a site that shows `cap` rows."""
    api = FakeApi(cap=cap)
    api.rows = {"MTG": [_row(100 + i, "MTG", "*", n, f"20262270{i:02d}")
                        for i, n in enumerate(names)]}  # fmt: skip
    a, _ = _adapter(api, search_groups=(("MTG",),))
    body: dict[str, Any] = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    return body, api


def test_a_full_code_is_read_whole_by_the_letters_of_the_party_name() -> None:
    names = ["SMITH A", "SMITH B", "STONE C", "SANDS D", "BROWN E", "O'NEIL F", "7 HILLS LLC",
             "S T CO", "S T CO", "D E LEE"]  # fmt: skip
    body, api = _codes_day(names, cap=2)
    assert sorted(r["party_name"] for r in body["rows"]) == sorted(names)
    assert len({r["doc_id"] for r in body["rows"]}) == len(names)
    (search,) = body["searches"]
    assert (search["total"], search["rows"]) == (10, 10)
    assert search["by_name"] == len(api.parties) - 1  # every search but the first
    assert {"S", "SM", "B"} <= set(api.parties)
    assert not _of(_norm(body), "data_issue")


def test_a_name_no_letter_reaches_is_kept_and_what_is_still_missing_is_reported() -> None:
    marked = ["***", "- -"]
    body, _ = _codes_day([*marked, "SMITH A", "BROWN B"], cap=2)
    assert sorted(r["party_name"] for r in body["rows"]) == sorted([*marked, "SMITH A", "BROWN B"])
    assert not _of(_norm(body), "data_issue")
    same = ["TESTOWNER BANK NA"] * 4  # one name on more documents than an answer shows
    body, _ = _codes_day(same, cap=2)
    assert len(body["rows"]) == 2
    (issue,) = _of(_norm(body), "data_issue")
    assert issue["issue_code"] == "search_capped"
    assert (issue["detail"]["total"], issue["detail"]["rows"]) == (4, 2)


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


def test_cumberland_reads_the_parcel_column() -> None:
    cls = by_source_id(CUMB)
    assert issubclass(cls, NewVisionBrowserView)
    cfg = cls.config
    assert cfg.county_fips == "44007" and cfg.first_day == date(2016, 12, 11)
    assert cfg.row_fields[-1] == "legal_2"
    assert "legal_2" not in by_source_id(SID).config.row_fields  # type: ignore[attr-defined]
    # both sides keep their place on a lien and on its release
    assert cfg.codes["EXEC"].mapping == ("EXECUTION", "debtor", "creditor")
    assert cfg.codes["DISCHEXE"].mapping == ("RELEASE", "debtor", "creditor")
    assert cfg.codes["DISCHEXE"].ref == "releases"
    # a code that mixes the State and the IRS says neither
    assert cfg.codes["TAXLIEN"].doc_type == "OTHER"
    # military, vital, family-court and certificate records are never searched
    for code in ("DD214", "DD256", "NGB22", "DEATHCER", "WILL", "DECREE", "ORDER", "MNILEN"):
        assert code not in cfg.codes

    def row(party: str, name: str, parcel: str | None) -> dict[str, Any]:
        return {**_row(41, "EXEC", party, name, "100001"), "consid_1": None, "legal_2": parcel}

    body = {
        "day": "2026-12-01",
        "verify_date": None,
        "searches": [],
        "details": {},
        "rows": [
            row("*", "DOE JANE", "004-0323-000"),
            row("", "TEST FINANCE LLC", "004-0323-000"),
            row("*", "DOE JOHN", "054-0032-K04/1104"),
            row("*", "ROE RICHARD", None),
        ],
    }
    out = _norm(body, sid=CUMB)
    assert [(p["parcel_uid"], p["method"]) for p in _of(out, "instrument_parcel")] == [
        ("44007-CU004-0323-000", "index_parcel_id")
    ]
    issues = [(i["issue_code"], i["detail"]["number"]) for i in _of(out, "data_issue")]
    assert issues == [("unparsable_parcel_number", "054-0032-K04/1104")]


def test_scrub_replaces_parcel_numbers() -> None:
    row = {**_row(41, "EXEC", "*", "DOE JANE", "100001"), "legal_1": "1 REAL RD"}
    rows = [{**row, "legal_2": n} for n in ("004-0323-000", "054-0032-K04/1104", None)]
    body = {"day": "2026-12-01", "rows": rows, "details": {}}
    cls = by_source_id(CUMB)
    assert issubclass(cls, NewVisionBrowserView)
    text = cls.scrub_fixture(canonical_json(body)).decode()
    assert "004-0323-000" not in text and "K04/1104" not in text and "REAL RD" not in text
    first, second, third = json.loads(text)["rows"]
    assert cls.config.parcel is not None
    assert cls.config.parcel.parcel_uid("44007", first["legal_2"]) is not None
    assert second["legal_2"] == "1 TEST ST" and third["legal_2"] is None


@pytest.mark.parametrize("sid", [SID, OSC, CUMB])
def test_fixture_is_pseudonymized_and_loads(sid: str, empty_db: duckdb.DuckDBPyConnection) -> None:
    clock = fixed_clock(datetime(2026, 12, 11, 13, tzinfo=UTC))
    paths = sorted((FIXTURES / sid).glob("*.json"))
    assert paths
    cls = by_source_id(sid)
    load_rows(empty_db, "source", [dict(cls().source_row())], clock)
    for path in paths:
        data = json.loads(path.read_text())
        for r in data["rows"]:
            assert r["party_name"].startswith("TESTOWNER") or r["party_name"] == "SATISFACTION"
            assert r["legal_1"] in (None, "", "Lot 1 - TEST SUBDIVISION")
            assert "cross_party_name" not in r
        for d in data["details"].values():
            assert d is None or d["case_num"] is None or d["case_num"].startswith("TEST-")
        content = path.read_bytes()
        fetched = Fetched(sid, path.as_uri(), AT, 200, content, "application/json")
        load_rows(
            empty_db,
            "fetch_log",
            [
                {
                    "fetch_id": fetch_id(fetched),
                    "source_id": sid,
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
        "SELECT count(*), count(*) FILTER (WHERE doc_type IN ('JUDGMENT_LIEN', 'EXECUTION'))"
        " FROM instrument"
    ).fetchone()
    assert n is not None and n[0] > (10 if sid == CUMB else 20) and n[1] > 0
    refs = empty_db.execute("SELECT count(*) FROM instrument_ref").fetchone()
    assert refs is not None and refs[0] > 0
    assert provenance_violations(empty_db) == []


@pytest.mark.parametrize(
    "names",
    [["SMITH A", "SMITH B"], ["SMITH A", "SMITH B", "SMITH C"], ["", " ", "", "SMITH"],
     ["1 HILL", "'SMITH", "  SMITH", "#", "&"], ["SMITHS"] * 5,
     ["SMITH A", "SMITH A", "SMIT", "SM", "S"]],
)  # fmt: skip
def test_a_split_day_is_whole_or_says_it_is_not(names: list[str]) -> None:
    body, _ = _codes_day(names, cap=2)
    ids = [r["doc_id"] for r in body["rows"]]
    assert len(ids) == len(set(ids))
    assert (len(ids) < len(names)) == bool(_of(_norm(body), "data_issue"))


@pytest.mark.parametrize("taken", [0, 1, 2])
def test_a_site_that_does_not_take_the_letters_never_gives_a_whole_day(taken: int) -> None:
    class Deaf(FakeApi):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            asked = json.loads(body)
            asked["Party"] = asked.get("Party", "")[:taken]
            return super().post(url, headers, json.dumps(asked).encode(), timeout)

    api = Deaf(cap=3)
    names = sorted([f"STONE {c}" for c in "ABCDEF"] + ["SMITH", "SANDS", "BROWN", "ADAMS"])
    api.rows = {"MTG": [_row(100 + i, "MTG", "*", n, f"20262270{i:02d}")
                        for i, n in enumerate(names)]}  # fmt: skip
    a, _ = _adapter(api, search_groups=(("MTG",),))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    ids = [r["doc_id"] for r in body["rows"]]
    assert len(ids) == len(set(ids)) < len(names)
    assert [i["issue_code"] for i in _of(_norm(body), "data_issue")] == ["search_capped"]


@pytest.mark.parametrize("read_as", ["A", ""])
def test_an_accented_name_does_not_lose_the_other_names_of_its_letter(read_as: str) -> None:
    """Whether the site reads the accented letter as the plain one or skips it is not known."""

    class Accents(FakeApi):
        def post(
            self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
        ) -> tuple[int, bytes, str]:
            party = json.loads(body).get("Party", "")
            hit = [r for r in self.rows["MTG"]
                   if r["party_name"].replace("\u00c1", read_as).startswith(party)]  # fmt: skip
            out = [dict(r, _total_rows=len(hit)) for r in hit[: self.cap]]
            return 200, json.dumps(out).encode(), "application/json"

    api = Accents(cap=3)
    names = ["SMITH", "STONE", "BROWN", "\u00c1LVAREZ", "ADAMS", "LEE", "ANDERSON"]
    api.rows = {"MTG": [_row(100 + i, "MTG", "*", n, f"20262270{i:02d}")
                        for i, n in enumerate(names)]}  # fmt: skip
    a, _ = _adapter(api, search_groups=(("MTG",),))
    body = json.loads(a.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert sorted(r["party_name"] for r in body["rows"]) == sorted(names)
