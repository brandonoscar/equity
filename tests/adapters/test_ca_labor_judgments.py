"""California Labor Commissioner judgments: search protocol, defendants, courts and rows."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ca_labor_judgments import (
    SOURCE_ID,
    CaliforniaLaborJudgments,
    address,
    court_county,
    court_id,
    defendant,
    framework_ids,
    months,
)
from equity.adapters.http import PoliteClient

FIXTURE = Path(__file__).parents[1] / "fixtures/adapters" / SOURCE_ID
NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
PAGE = "<script src='/s/l/%22fwuid%22%3A%22FW1%22%2Capp%22communityApp%22%3A%22APP1%22/x.js'>"


def _row(**over: Any) -> dict[str, Any]:
    return {
        "JudgmentName": "J-1", "JudgmentStatus": "Open/Unpaid", "JudgmentTotal": 100.5,
        "Court": "California Superior Court, County of Kern, Metropolitan Division",
        "Defendant_EmployerName": "TESTOWNER, INC., a California Corporation",
        "PrimaryAddress": "1 TEST AVE # 5 LOS ANGELES CA 90001-1234",
        "judgmentEntryDate": "2024-03-05", "citationNumber": "", "dirOffice": "Fresno WCA",
        "naicsCode": "71", "industryNAICS": "Arts", "recordId": "r1", "judgmentPartyId": "p1",
    } | over  # fmt: skip


def _adapter(answers: list[Any], posts: list[bytes]) -> CaliforniaLaborJudgments:
    def get(url: str, _h: Mapping[str, str], _t: float) -> tuple[int, bytes, str]:
        text = "User-agent: *\nAllow: /" if url.endswith("robots.txt") else PAGE
        return 200, text.encode(), "text/html"

    def post(_u: str, _h: Mapping[str, str], body: bytes, _t: float) -> tuple[int, bytes, str]:
        posts.append(body)
        return 200, json.dumps({"actions": [answers.pop(0)]}).encode(), "application/json"

    client = PoliteClient(transport=get, post_transport=post, sleep=lambda _s: None,
                          now=lambda: NOW)  # fmt: skip
    return CaliforniaLaborJudgments(client)


def _rows(raw: list[dict[str, Any]]) -> list[tuple[str, Mapping[str, Any]]]:
    body = json.dumps({"from": "2024-03-01", "to": "2024-03-31", "rows": raw}).encode()
    f = Fetched(SOURCE_ID, "https://x.test/s", NOW, 200, body, "application/json")
    return [(r.table, r.row) for r in CaliforniaLaborJudgments().normalize(f)]


def test_months_cover_the_window_without_gap_or_overlap() -> None:
    got = list(months(date(2016, 12, 11), date(2017, 2, 3)))
    assert got == [(date(2016, 12, 11), date(2016, 12, 31)), (date(2017, 1, 1), date(2017, 1, 31)),
                   (date(2017, 2, 1), date(2017, 2, 3))]  # fmt: skip


def test_framework_ids_are_read_from_the_page() -> None:
    assert framework_ids(PAGE) == ("FW1", "APP1")
    with pytest.raises(RuntimeError):
        framework_ids("<html></html>")


@pytest.mark.parametrize(("court", "fips", "cid"), [
    ("California Superior Court, County of Los Angeles, Stanley Mosk Courthouse", "06037",
     "ca.los_angeles.superior"),
    ("California Superior Court, County of Fresno - B.F. Sisk Courthouse", "06019",
     "ca.fresno.superior"),
    ("Superior Court of California, County of San Bernardino Rancho Cucamonga District", "06071",
     "ca.san_bernardino.superior"),
    ("San Bernardino County Recorder", "06071", "ca.unknown_court"),
    ("", None, "ca.unknown_court"),
])  # fmt: skip
def test_court(court: str, fips: str | None, cid: str) -> None:
    assert (court_county(court), court_id(court)) == (fips, cid)


@pytest.mark.parametrize(("text", "want"), [
    ("ACME, INC., a California Corporation", ("ACME, INC.", None, "principal")),
    ("Jane Test, an Individual dba A CAFE", ("Jane Test", "person", "principal")),
    ("Test Two, an Individual; Guarantor", ("Test Two", "person", "guarantor")),
    ("B LLC, a California Limited Liability Company, Successor to C, Inc.",
     ("B LLC", None, "successor")),
    ("JOE'S PLACE", ("JOE'S PLACE", None, "principal")),
])  # fmt: skip
def test_defendant(text: str, want: tuple[str, str | None, str]) -> None:
    assert defendant(text) == want


def test_address_splits_street_city_state_and_zip() -> None:
    a = address("1 TEST AVE # 5 LOS ANGELES CA 90001-1234")
    assert a is not None
    assert (a["line1"], a["city"], a["state"], a["zip5"]) == (
        "1 TEST AVE 5", "LOS ANGELES", "CA", "90001")  # fmt: skip
    assert address("") is None


def test_a_judgment_with_two_defendants_is_one_judgment() -> None:
    rows = _rows([_row(), _row(Defendant_EmployerName="Jane Test, an Individual",
                               judgmentPartyId="p2")])  # fmt: skip
    n = Counter(t for t, _ in rows)
    assert (n["court_case"], n["judgment"], n["party"], n["judgment_obligor"]) == (1, 1, 2, 2)
    judgment = next(r for t, r in rows if t == "judgment")
    assert judgment["principal"] == Decimal("100.50")
    assert judgment["entered_on"] == date(2024, 3, 5)
    assert judgment["jurisdiction"] == "06029"
    assert {r["raw_name"]: r["party_kind"] for t, r in rows if t == "party"} == {
        "TESTOWNER, INC.": "org", "Jane Test": "person"}  # fmt: skip


def test_a_zero_total_is_an_issue_not_an_amount() -> None:
    rows = _rows([_row(JudgmentTotal=0)])
    assert next(r for t, r in rows if t == "judgment")["principal"] is None
    assert [r["issue_code"] for t, r in rows if t == "data_issue"] == ["judgment_amount_missing"]


def test_search_reads_the_ids_again_when_the_site_was_updated() -> None:
    posts: list[bytes] = []
    a = _adapter([{"state": "ERROR"}, {"state": "SUCCESS", "returnValue": [_row()]}], posts)
    got = a.fetch(FetchRequest({"from": "2024-03-01", "to": "2024-03-31"}))
    assert len(json.loads(got.content)["rows"]) == 1
    assert len(posts) == 2


@pytest.mark.parametrize("rows", [
    [_row()] * 2000,  # may be cut off
    [_row(judgmentEntryDate="2020-01-01")],  # the dates asked for were ignored
])  # fmt: skip
def test_an_answer_that_may_be_wrong_is_an_error(rows: list[dict[str, Any]]) -> None:
    a = _adapter([{"state": "SUCCESS", "returnValue": rows}], [])
    with pytest.raises(RuntimeError):
        a.fetch(FetchRequest({"from": "2024-03-01", "to": "2024-03-31"}))


def test_fixture_names_are_pseudonyms_and_rows_load() -> None:
    raw = json.loads(next(FIXTURE.glob("*.json")).read_text(encoding="utf-8"))["rows"]
    assert all(r["Defendant_EmployerName"].startswith("TESTOWNER") for r in raw)
    n = Counter(t for t, _ in _rows(raw))
    assert n["judgment"] == len({r["JudgmentName"] for r in raw})
    assert n["judgment_obligor"] == n["party"] == n["case_party"]
