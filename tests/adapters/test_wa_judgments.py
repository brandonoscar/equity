"""Washington statewide Judgment Search adapter (src/equity/adapters/wa_judgments.py) on a
synthetic service shaped like the real one (names are pseudonyms)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters import wa_judgments as wa
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 22, tzinfo=UTC)
SEARCH = {
    "Id": "1", "queryString": "*", "from": 0, "size": 10,
    "searchResult": {"totalHits": 2565002, "hits": []},
    "facets": [
        {"name": "Status", "buckets": [{"name": "Active", "selected": False}]},
        {"name": "Signed Date", "buckets": [
            {"name": "Yesterday", "selected": False, "rangeFrom": None, "rangeTo": None},
            {"name": "Custom", "selected": False, "rangeFrom": None, "rangeTo": None}]},
    ],
    "sorts": [], "parameters": {},
}  # fmt: skip


def _hit(jid: int, cat: str, kind: str, amount: str, debtors: list[str]) -> dict[str, Any]:
    return {
        "judgmentSearchId": jid + 1000, "judgmentId": jid, "caseID": jid + 5000,
        "location": "Spokane", "caseCategoryKey": cat, "caseNumber": f"26-2-0{jid}-32",
        "judgmentType": kind, "signedDate": "2026-12-01T00:00:00",
        "enteredDate": "2026-12-01T00:00:00-08:00", "status": "Active",
        "totalAwarded": amount, "comment": "free text not stored",
        "debtors": [{"name": n} for n in debtors], "creditors": [{}],
    }  # fmt: skip


HITS = [
    _hit(1, "CV", "General Recovery", "45000.00", ["TESTOWNER, A"]),
    _hit(2, "CV", "Tax Warrant for Unpaid Taxes", "812.40", ["TESTOWNER B LLC"]),
    _hit(3, "FAM", "Child Support", "9000", ["TESTOWNER, C"]),
    _hit(4, "CR", "Felony Judgment and Sentence", "500", ["TESTOWNER, D"]),
    _hit(5, "CV", "Domestic", "100", ["TESTOWNER, E"]),
    _hit(6, "CV", "Unlawful Detainer", "1500", ["TESTOWNER, F"]),
]
DETAIL = {
    "CaseID": 5001, "JudgmentID": 1, "FiledDate": "11/20/2026",
    "Debtors": [{"CurrentName": "TESTOWNER, A"}, {"CurrentName": "TESTOWNER, G"}],
    "Creditors": [{"CurrentName": "TESTCREDITOR BANK NA"}],
    "JudgmentStatus": {"Status": "Fully Satisfied", "Date": "12/15/2026", "Comment": "x"},
    "MonetaryAward": {"Fees": [{"Type": "Principal", "Amount": "45000.00", "Interest": "12",
                                "InterestStartDate": "12/01/2026"}]},
    "PropertyAward": {"ParcelNumber": None}, "HasPropertyAward": False,
}  # fmt: skip


class Service:
    def __init__(self, hits: list[dict[str, Any]]) -> None:
        self.hits = hits
        self.posts: list[Any] = []
        self.gets: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        return 200, json.dumps(DETAIL).encode(), "application/json"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        obj = json.loads(body) if body else None
        self.posts.append(obj)
        if obj is None:
            return 201, json.dumps(SEARCH).encode(), "application/json"
        answer = dict(obj, searchResult={"totalHits": len(self.hits), "hits": self.hits})
        return 201, json.dumps(answer).encode(), "application/json"


def _adapter(svc: Service) -> wa.WaSuperiorJudgments:
    client = PoliteClient(min_interval_s=0, retries=0, transport=svc.get,
                          post_transport=svc.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return wa.WaSuperiorJudgments(client=client)


def test_a_day_keeps_civil_money_judgments_and_reads_the_detail_of_large_ones() -> None:
    svc = Service(HITS)
    a = _adapter(svc)
    fetched = a.fetch(FetchRequest({"day": "2026-12-01"}))
    body = json.loads(fetched.content)
    assert (body["total"], body["kept"]) == (6, 2)
    assert body["unconfigured_civil_types"] == {"Unlawful Detainer": 1}
    # the day's search: the Custom bucket set to the day, nothing else selected
    signed = svc.posts[1]["facets"][1]["buckets"]
    assert signed[1] == {"name": "Custom", "selected": True,
                         "rangeFrom": "2026-12-01T00:00:00.000Z",
                         "rangeTo": "2026-12-01T23:59:59.000Z"}  # fmt: skip
    assert svc.posts[1]["size"] == 1000 and not signed[0]["selected"]
    # only the judgment over the threshold costs a detail; family, criminal and free text
    # never reach the stored body
    assert svc.gets == [a.config.viewer_url + "GetJudgment(CaseId=5001,JudgmentId=1)"]
    raw = fetched.content.decode()
    assert "TESTOWNER, C" not in raw and "TESTOWNER, D" not in raw and "free text" not in raw

    rows = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    assert Counter(t for t, _ in rows)["judgment"] == 2
    big = next(r for t, r in rows if t == "judgment" and r["judgment_uid"] == "wa.superior:1")
    assert (big["entered_on"], str(big["principal"]), big["judgment_type"]) == (
        date(2026, 12, 1),
        "45000.00",
        "money",
    )
    case = next(r for t, r in rows if t == "court_case" and r["case_number_norm"] == "26-2-01-32")
    assert (case["court_id"], case["filed_on"], case["case_type"]) == (
        "wa.superior.53063",
        date(2026, 11, 20),
        "civil",
    )
    roles = Counter(r["role"] for t, r in rows if t == "case_party")
    assert roles == {"debtor": 3, "creditor": 1}  # the detail's two debtors, the hit's one
    events = [r for t, r in rows if t == "judgment_event"]
    assert [(e["event"], e["event_date"]) for e in events] == [("satisfied", date(2026, 12, 15))]
    obligors = [r for t, r in rows if t == "judgment_obligor"]
    assert len(obligors) == 3


def test_a_full_page_is_refused_and_a_held_source_plans_nothing() -> None:
    svc = Service([_hit(i, "CV", "General Recovery", "10", ["TESTOWNER, A"])
                   for i in range(1, 4)])  # fmt: skip
    a = _adapter(svc)
    object.__setattr__(a, "config", wa.load_config().__class__(
        **{**wa.load_config().__dict__, "page_size": 3}))  # fmt: skip
    with pytest.raises(RuntimeError, match="not split"):
        a.fetch(FetchRequest({"day": "2026-12-01"}))
    held = _adapter(Service([]))
    held.config = wa.load_config().__class__(**{**wa.load_config().__dict__, "enabled": False})
    with pytest.raises(RuntimeError, match="owner ruling pending"):
        list(held.partitions())


def test_dates_read_both_formats() -> None:
    assert wa.iso_date("2026-12-01T00:00:00-08:00") == date(2026, 12, 1)
    assert wa.iso_date("12/15/2026") == date(2026, 12, 15)
    assert wa.iso_date("") is None and wa.iso_date("13/45/2026") is None
