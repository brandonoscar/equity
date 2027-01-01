"""Clatsop County Records (GraphQL) adapter and the day-index amount columns, on synthetic
answers (pseudonymized names)."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import clatsop_records as cr
from equity.adapters import day_index as di
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec
from equity.adapters.rows import canonical_json

DAY = date(2025, 6, 2)
AT = datetime(2026, 12, 18, 12, tzinfo=UTC)
BASE = "https://records.test/"
CODES = {
    "Deed of Trust (or Trust Deed)": CodeSpec("DEED_OF_TRUST", "borrower", "lender"),
    "Statutory Warranty Deed": CodeSpec("DEED", "grantor", "grantee"),
    "Reconveyance of Trust Deed": CodeSpec("RELEASE", "trustee", "borrower", "releases"),
}
CONFIG = di.DayIndexConfig(
    platform=cr.PLATFORM,
    source_id="or.testcounty.recorder_index",
    name="Test County OR recording index",
    state="OR",
    county_name="Clatsop",
    county_fips="41007",
    base_url=BASE,
    first_day=date(2016, 12, 11),
    index_lag_days=14,
    skip_names=frozenset(),
    codes=CODES,
    creditor_sides={},
    excluded=frozenset({"Marriage License"}),
    terms={
        "url": BASE,
        "summary": "test",
        "checked_on": "x",
        "robots_checked_on": "x",
        "cost_model": "free",
    },
    consideration_doc_types=frozenset({"DEED"}),
    amount_doc_types=frozenset({"DEED_OF_TRUST"}),
)


def _ms(d: date, hour: int) -> int:
    return int(datetime(d.year, d.month, d.day, hour, tzinfo=UTC).timestamp() * 1000)


def _row(number: int, kind: str, side: str, last: str, first: str = "", **over: Any
         ) -> dict[str, Any]:  # fmt: skip
    r = {"id": "1", "instrument_id": number, "instrument_type_id": "1",
         "instrument_description": kind, "recording_description": "LT 1 BLK 2 TEST ADD",
         "recording_date": _ms(DAY, 9), "firstname": first, "middlename": "", "lastname": last,
         "description": "LT 1 BLK 2 TEST ADD", "bp_type": "M", "number_of_pages": 3,
         "book": "", "page": "", "party_type": side, "original_instrument": None,
         "original_book": None, "original_page": None, "consideration_amount": None}  # fmt: skip
    r.update(over)
    return r


class GraphSite:
    """Answers each GraphQL POST with handler(variables); robots.txt is 404."""

    def __init__(self, handler: Callable[[Mapping[str, Any]], Any]) -> None:
        self.handler = handler
        self.asked: list[tuple[str, Mapping[str, Any]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return 404, b"", "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        self.asked.append((url, payload["variables"]))
        return 200, json.dumps(self.handler(payload["variables"])).encode(), "application/json"


def _adapter(handler: Callable[[Mapping[str, Any]], Any]) -> tuple[di.DayIndexAdapter, GraphSite]:
    site = GraphSite(handler)
    cls = type("T", (cr.ClatsopRecords,), {"source_id": CONFIG.source_id, "config": CONFIG})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def test_a_day_is_the_union_of_one_search_per_letter_and_digit() -> None:
    rows = {
        "E": [_row(202502701, "Deed of Trust (or Trust Deed)", "Direct", "TESTOWNER E", "ANN"),
              _row(202502701, "Deed of Trust (or Trust Deed)", "Indirect", "TESTBANK NA",
                   consideration_amount=653000),
              _row(202502799, "Statutory Warranty Deed", "Direct", "TESTOWNER E",
                   recording_date=_ms(date(2025, 6, 3), 9))],  # another day: dropped
        "A": [_row(202502701, "Deed of Trust (or Trust Deed)", "Indirect", "TESTBANK NA"),
              _row(202502705, "Reconveyance of Trust Deed", "Direct", "TESTTITLE CO",
                   original_instrument="202207304")],
    }  # fmt: skip
    a, site = _adapter(lambda v: {"data": {"instruments": rows.get(v["lastname"], [])}})
    found = a.search(DAY)
    assert [v["lastname"] for _, v in site.asked] == list(cr.PREFIXES)
    assert {(v["startdate"], v["enddate"], v["querytype"]) for _, v in site.asked} == {
        ("06/02/2025", "06/03/2025", "ANY")}  # fmt: skip
    assert {u for u, _ in site.asked} == {BASE + "api/graphql"}
    assert (found.total, found.read, found.pages) == (2, 2, 36)
    dot, rec = found.docs
    assert (dot["number"], dot["code"], dot["filed"]) == (
        "202502701", "Deed of Trust (or Trust Deed)", "06/02/2025")  # fmt: skip
    assert dot["grantors"] == ["TESTOWNER E ANN"] and dot["grantees"] == ["TESTBANK NA"]
    assert dot["amount"] == 653000 and dot["legal"] == ["LT 1 BLK 2 TEST ADD"]
    assert rec["refs"] == ["202207304"] and rec["grantees"] == []


def test_a_capped_or_failed_answer_refuses_the_day() -> None:
    full = [_row(n, "Statutory Warranty Deed", "Direct", "TESTOWNER") for n in range(cr.CAP)]
    a, _ = _adapter(lambda v: {"data": {"instruments": full}})
    with pytest.raises(di.SearchRefused, match="cap"):
        a.search(DAY)
    a, _ = _adapter(lambda v: {"errors": [{"message": "bad"}], "data": None})
    with pytest.raises(di.SearchRefused, match="error"):
        a.search(DAY)


def test_a_capped_letter_is_asked_again_one_character_deeper() -> None:
    names = [f"TESTOWNER{n:03d}" for n in range(cr.CAP - 1)] + ["T-TESTCO", "TXTESTCO"]
    by_name = [_row(n, "Statutory Warranty Deed", "Direct", name) for n, name in enumerate(names)]

    def answer(v: dict[str, str]) -> dict[str, Any]:
        got = [r for r in by_name if str(r["lastname"]).startswith(v["lastname"])]
        return {"data": {"instruments": got[: cr.CAP]}}

    a, site = _adapter(answer)
    found = a.search(DAY)
    asked = [v["lastname"] for _, v in site.asked]
    assert asked.count("T") == 1 and {"TE", "T-", "TX"} <= set(asked)
    assert len(asked) == len(cr.PREFIXES) + len(cr.SECOND)
    assert found.total == len(names) and found.pages == len(asked)


def test_a_split_that_misses_rows_of_the_capped_answer_refuses_the_day() -> None:
    capped = [_row(n, "Statutory Warranty Deed", "Direct", "T~ODD") for n in range(cr.CAP)]
    a, _ = _adapter(lambda v: {"data": {"instruments": capped if v["lastname"] == "T" else []}})
    with pytest.raises(di.SearchRefused, match="split searches miss"):
        a.search(DAY)


def test_a_capped_answer_is_checked_against_the_whole_day() -> None:
    # R matches tax warrants by a name it does not return; C (the collector) returns them.
    warrants = [_row(n, "Warrant", "Direct", "TESTCOLLECTOR") for n in range(cr.CAP)]

    def answer(v: dict[str, str]) -> dict[str, Any]:
        got = {"R": warrants, "T": warrants[:10]}.get(v["lastname"], [])
        if v["lastname"] == "C" or v["lastname"].startswith("C"):
            got = warrants[: cr.CAP - 1] if v["lastname"] == "C" else []
        return {"data": {"instruments": got}}

    a, _ = _adapter(answer)
    with pytest.raises(di.SearchRefused, match="split searches miss"):
        a.search(DAY)  # instrument 249 is in R's capped answer only
    full = warrants[: cr.CAP - 1]
    a, _ = _adapter(
        lambda v: {
            "data": {
                "instruments": {"R": warrants, "C": full, "T": warrants[-1:]}.get(v["lastname"], [])
            }
        }
    )
    assert a.search(DAY).total == cr.CAP


def test_the_amount_is_the_price_or_the_principal_by_doc_type() -> None:
    a, _ = _adapter(lambda v: {})
    docs = [
        {"number": "202502701", "filed": "06/02/2025", "code": "Deed of Trust (or Trust Deed)",
         "book": None, "page": None, "legal": [], "grantors": ["TESTOWNER A"],
         "grantees": ["TESTBANK NA"], "refs": [], "amount": 653000},
        {"number": "202502702", "filed": "06/02/2025", "code": "Statutory Warranty Deed",
         "book": None, "page": None, "legal": [], "grantors": ["TESTOWNER B"],
         "grantees": ["TESTOWNER A"], "refs": [], "amount": 815000.5},
        {"number": "202502703", "filed": "06/02/2025", "code": "Reconveyance of Trust Deed",
         "book": None, "page": None, "legal": [], "grantors": ["TESTTITLE CO"],
         "grantees": ["TESTOWNER A"], "refs": [], "amount": 10},
    ]  # fmt: skip
    body = {"day": "2025-06-02", "total": 3, "unit": "documents", "read": 3, "cap": None,
            "pages": 36, "partial": False, "docs": docs}  # fmt: skip
    f = Fetched(a.source_id, BASE, AT, 200, canonical_json(body), "application/json")
    inst = {r.row["instrument_number"]: r.row for r in a.normalize(f) if r.table == "instrument"}
    got = {n: (r["consideration"], r["principal_amount"], r["amount_source"])
           for n, r in inst.items()}  # fmt: skip
    assert got == {
        "202502701": (None, Decimal("653000.00"), "index"),
        "202502702": (Decimal("815000.50"), None, "index"),
        "202502703": (None, None, None),
    }


def test_amount_doc_types_must_be_known_and_listed_once() -> None:
    raw = {"platform": cr.PLATFORM, "source_id": "or.testcounty.recorder_index", "name": "x",
           "state": "OR", "county_name": "Clatsop", "county_fips": "41007", "base_url": BASE,
           "index_lag_days": 14, "terms": CONFIG.terms, "codes": {}}  # fmt: skip
    assert di.load_config({**raw, "amount_doc_types": ["MORTGAGE"]}).amount_doc_types == {
        "MORTGAGE"}  # fmt: skip
    with pytest.raises(ValueError, match="amount doc types"):
        di.load_config({**raw, "amount_doc_types": ["LOAN"]})
    with pytest.raises(ValueError, match="amount doc types"):
        di.load_config({**raw, "amount_doc_types": ["DEED"], "consideration_doc_types": ["DEED"]})


def test_config_round_trip_keeps_the_dataclass_defaults() -> None:
    plain = dataclasses.replace(CONFIG, consideration_doc_types=frozenset(),
                                amount_doc_types=frozenset())  # fmt: skip
    assert plain.amount_doc_types == frozenset()


def test_exclude_patterns_drop_unseen_types_by_name_and_refuse_a_mapped_one() -> None:
    raw = {"platform": cr.PLATFORM, "source_id": "or.testcounty.recorder_index", "name": "x",
           "state": "OR", "county_name": "Clatsop", "county_fips": "41007", "base_url": BASE,
           "index_lag_days": 14, "terms": CONFIG.terms,
           "exclude_patterns": ["marriage|guardian"]}  # fmt: skip
    cfg = di.load_config({**raw, "codes": {}})
    assert cfg.is_excluded("Marriage License Waiver") and not cfg.is_excluded("Deed")
    deed = {"doc_type": "DEED", "grantors": "grantor", "grantees": "grantee"}
    with pytest.raises(ValueError, match="excluded by a pattern"):
        di.load_config({**raw, "codes": {"Guardian's Deed": deed}})
    rows = {
        "E": [
            _row(202502701, "Marriage License", "Direct", "TESTOWNER E"),
            _row(202502702, "Statutory Warranty Deed", "Direct", "TESTOWNER E"),
        ]
    }
    site = GraphSite(lambda v: {"data": {"instruments": rows.get(v["lastname"], [])}})
    plain = dataclasses.replace(CONFIG, exclude_patterns=cfg.exclude_patterns)
    cls = type("T", (cr.ClatsopRecords,), {"source_id": plain.source_id, "config": plain})
    a = cls(client=PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                                post_transport=site.post, sleep=lambda _s: None,
                                now=lambda: AT))  # fmt: skip
    body = json.loads(a.fetch(FetchRequest({"day": "2025-06-02"})).content)
    assert [d["code"] for d in body["docs"]] == ["Statutory Warranty Deed"]
