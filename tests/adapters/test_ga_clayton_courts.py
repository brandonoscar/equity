"""Clayton County GA State Court: what the docket must state to make a judgment, whose it is, and
the recorded fixture."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ga_clayton_courts import (
    SOURCE_ID,
    ClaytonCourtJudgments,
    SearchRefused,
    debtor,
    load_config,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

NOW = datetime(2026, 12, 23, tzinfo=UTC)
PARTIES = [("TESTOWNER BANK", "Plaintiff"), ("A B TESTOWNER", "Defendant")]
DEFAULT = ("03/05/2025", "Event Outcome", "Default Judgment - Contract")
FIFA = ("03/20/2025", "FiFa Issued", "FIFA PRI 1,200.50 INT 30.00", "ATT 150.00 CRT 99.00",
        "Judgment against TESTOWNER A B")  # fmt: skip


def page(*entries: tuple[str, ...], status: str = "Disposed, 03/05/2025",
         parties: list[tuple[str, str]] = PARTIES) -> str:  # fmt: skip
    rows = ""
    for on, action, *lines in entries:
        rows += f"<tr><td>&nbsp;{on}</td><td>{action}</td><td>{lines[0]}</td></tr>"
        rows += "".join(f"<tr><td>&nbsp;</td><td></td><td>{x}</td></tr>" for x in lines[1:])
    listed = "".join(
        f"<tr><td><details><summary>{n}</summary>{n}<br>1 PRIVATE ST</details></td>"
        f"<td>{role}</td><td>PRIVATE</td></tr>" for n, role in parties)  # fmt: skip
    return (f'<th scope="row">Filing Date</th><td>01/02/2025</td><th scope="row">Status</th>'
            f'<td>{status}</td><th scope="row">Disposition</th><td>X</td>'
            f'<h2 id="case-parties"></h2>{listed}<h2 id="docket-info"></h2>{rows}')  # fmt: skip


class _Client:
    def __init__(self, pages: dict[int, str]) -> None:
        self.pages, self.asked = pages, 0

    def now(self) -> datetime:
        return NOW

    def get(self, url: str) -> Response:
        self.asked = int(re.search(r"csq=(\d{5})", url)[1])  # type: ignore[index]
        text = self.pages.get(self.asked, "Case# not found.")
        return Response(url, 200, text.encode("latin-1"), "text/html", NOW)


def fetch(client: _Client) -> Fetched:
    adapter = ClaytonCourtJudgments(client=client)  # type: ignore[arg-type]
    return adapter.fetch(FetchRequest({"court": "L", "year": "2025", "first": "1"}))


def rows(*entries: tuple[str, ...], **kw: Any) -> dict[str, list[dict[str, Any]]]:
    fetched = fetch(_Client({1: page(*entries, **kw)}))
    assert b"PRIVATE" not in fetched.content
    out: dict[str, list[dict[str, Any]]] = {}
    for r in ClaytonCourtJudgments(client=_Client({})).normalize(fetched):  # type: ignore[arg-type]
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def issues(got: dict[str, list[dict[str, Any]]]) -> list[str]:
    return [r["issue_code"] for r in got.get("data_issue", [])]


def test_a_judgment_has_the_events_date_and_the_fifas_amounts() -> None:
    got = rows(FIFA, DEFAULT)
    j = got["judgment"][0]
    assert (j["entered_on"], j["judgment_type"]) == (date(2025, 3, 5), "default")
    assert (j["principal"], j["interest"], j["costs"]) == (
        Decimal("1200.50"), Decimal("30.00"), Decimal("99.00"))  # fmt: skip
    names = {p["party_id"]: p["raw_name"] for p in got["party"]}
    assert [names[r["party_id"]] for r in got["judgment_obligor"]] == ["A B TESTOWNER"]
    assert [names[r["holder_party_id"]] for r in got["claim_holder"]] == ["TESTOWNER BANK"]
    assert [(r["event"], r["event_date"]) for r in got["judgment_event"]] == [
        ("execution_issued", date(2025, 3, 20))]  # fmt: skip
    assert got["court_case"][0]["nature_of_suit"] == "Contract"
    assert issues(got) == []


def test_later_entries_are_events_and_requests_are_not() -> None:
    got = rows(
        ("06/01/2025", "Image Document", "Satisfaction of Judgment"),
        ("05/01/2025", "Image Document", "Order on Motion to Set Aside Judgment"),
        ("04/02/2025", "Image Document", "Consent Order to Set Aside Order Granting Judgment"),
        ("04/01/2025", "Motion Filed", "Consent Motion and Order to Set Aside Judgment"),
        ("04/01/2025", "Image Document", "Order Denying Motion to Vacate Judgment"),
        DEFAULT,
        ("01/09/2025", "Image Document", "Satisfaction of Judgment"),
    )
    assert {(r["event"], r["event_date"].isoformat()) for r in got["judgment_event"]} == {
        ("satisfied", "2025-06-01"), ("vacated", "2025-04-02")}  # fmt: skip
    assert issues(got) == ["judgment_amount_missing", "judgment_order_unclear"]


def test_money_without_a_judgment_event_has_no_judgment_date() -> None:
    got = rows(FIFA, ("02/01/2025", "Event Outcome", "Consent Docket for Payments - Contract"))
    assert "judgment" not in got
    assert issues(got) == ["judgment_date_missing"]


def test_a_reopened_case_makes_no_judgment() -> None:
    got = rows(DEFAULT, status="Pending")
    assert "judgment" not in got
    assert issues(got) == ["judgment_case_reopened"]


def test_the_docket_names_the_debtors_or_the_only_defendant_owes() -> None:
    two = [*PARTIES, ("C TESTOWNER", "Defendant")]
    assert len(rows(FIFA, DEFAULT, parties=two)["judgment_obligor"]) == 1
    unnamed = rows(DEFAULT, parties=two)
    assert "judgment_obligor" not in unnamed
    assert issues(unnamed) == ["judgment_amount_missing", "judgment_debtor_not_named"]
    against = rows((*FIFA[:-1], "Judgment against TESTOWNER BANK"), DEFAULT)
    assert "judgment" not in against
    assert issues(against) == ["judgment_against_plaintiff"]


def test_names_match_in_any_order_and_when_cut_but_never_two_parties() -> None:
    listed = [
        {"name": "A B TESTOWNER"},
        {"name": "TESTOWNER HOLDINGS LLC"},
        {"name": "A TESTOWNER"},
    ]
    assert debtor("TESTOWNER A B", listed) == 0
    assert debtor("TESTOWNER HOLDINGS", listed) == 1
    assert debtor("TESTOWNER A", listed) == 2
    assert debtor("TESTOWNER", listed) is None
    assert debtor("X Y", listed) is None


def test_evictions_and_sealed_cases_are_counted_and_a_block_stops_past_the_last_case() -> None:
    client = _Client({
        1: page(("02/01/2025", "Event Outcome", "Default Judgment - Patho - WRIT TO ISSUE")),
        2: "THE CONTENTS OF THIS FILE IS SEALED FROM PUBLIC VIEW",
        9: page(("02/01/2025", "Event Outcome", "Dismissal Without Prejudice - Contract")),
    })  # fmt: skip
    body = json.loads(fetch(client).content)
    assert (body["found"], body["sealed"], body["possession_only"], body["cases"]) == (3, 1, 1, [])
    assert client.asked == 9 + load_config().stop_after
    with pytest.raises(SearchRefused):
        fetch(_Client({1: "<html>Service unavailable</html>"}))


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SOURCE_ID).glob("*.json"))
    assert by_source_id(SOURCE_ID) is ClaytonCourtJudgments
    check_contract(ClaytonCourtJudgments, files, empty_db)
    cases = json.loads(files[0].read_text(encoding="utf-8"))["cases"]
    for c in cases:
        assert all(p["name"].startswith("TESTOWNER ") for p in c["parties"])
        assert all(n.startswith("TESTOWNER ") for m in c["money"] for n in m["against"])
    assert len(cases) == 4
