"""Dougherty County GA magistrate judgments: cases read by number, a judgment only where the
docket states one, and the recorded fixture."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ga_dougherty_magistrate import (
    OCONEE_SOURCE_ID,
    DoughertyMagistrateJudgments,
    OconeeMagistrateJudgments,
    SearchRefused,
    entry_date,
    filing_date,
    load_config,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

NOW = datetime(2026, 12, 23, tzinfo=UTC)
FORM = '<input name="__RequestVerificationToken" type="hidden" value="tok" />'
VIEW = "<label>Filing Date</label><!-- <b>x</b> --><div> 2/5/2024 </div>"
STAMP = "/Date(1768571493000)/"  # 2026-01-16 13:51 UTC


def _entry(code: str, party: str | None = None, stamp: str = STAMP) -> dict[str, Any]:
    return {"PreCode": code, "PreDesc": code, "FilingDate": stamp, "PartyName": party,
            "Comments": "PRIVATE"}  # fmt: skip


PARTIES = [
    {"PartyCode": "PL", "SearchName": "TESTOWNER & CO LLC"},
    {"PartyCode": "DF", "SearchName": "TESTOWNER, A"},
    {"PartyCode": "DF", "SearchName": "TESTOWNER, B"},
    {"PartyCode": "AT", "SearchName": "TESTOWNER LAW"},
]


class _Client:
    """Serves dockets by case number; answers the first post with the home page if `expired`."""

    def __init__(self, dockets: dict[str, list[dict[str, Any]]], expired: int = 0) -> None:
        self.dockets, self.expired = dockets, expired
        self.asked: list[str] = []
        self.opened = 0

    def now(self) -> datetime:
        return NOW

    def get(self, url: str) -> Response:
        self.opened += url.endswith(("CMWebHome", "ContinueAsGuest"))
        return Response(url, 200, FORM.encode(), "text/html", NOW)

    def post_bytes(self, url: str, body: bytes, headers: dict[str, str]) -> Response:
        assert headers["__RequestVerificationToken"] == "tok"
        if self.expired:
            self.expired -= 1
            return Response(url, 200, b"<html>home</html>", "text/html", NOW)
        name, case = url.rsplit("/", 1)[1], json.loads(body)["caseNo"]
        if name == "GetCaseProceedings":
            self.asked.append(case)
            rows = self.dockets.get(case, [])
            answer: dict[str, Any] = {"data": rows, "iTotalRecords": len(rows)}
        elif name == "GetCaseParties":
            answer = {"data": PARTIES, "iTotalRecords": len(PARTIES)}
        else:
            answer = {"succeed": True, "view": VIEW}
        return Response(url, 200, json.dumps(answer).encode(), "application/json", NOW)


def _adapter(client: _Client) -> DoughertyMagistrateJudgments:
    return DoughertyMagistrateJudgments(client=client)  # type: ignore[arg-type]


def _fetch(client: _Client) -> Fetched:
    return _adapter(client).fetch(FetchRequest({"year": "2024", "first": "1"}))


def _rows(fetched: Fetched) -> list[Any]:
    return list(_adapter(_Client({})).normalize(fetched))


def test_partitions_are_blocks_of_case_numbers_newest_year_first() -> None:
    cfg = load_config()
    parts = list(_adapter(_Client({})).partitions())
    assert parts[:2] == [{"year": "2026", "first": "1"}, {"year": "2026", "first": "101"}]
    assert parts[-1]["year"] == str(cfg.load_from_year)
    assert len(parts) == (2026 - cfg.load_from_year + 1) * cfg.max_number // cfg.block


def test_dates_are_the_ones_the_page_shows() -> None:
    assert entry_date(STAMP) == date(2026, 1, 16)
    assert entry_date(None) is None
    assert filing_date(VIEW) == "2/5/2024"


def test_a_block_stops_past_the_last_case_and_a_gap_does_not_stop_it() -> None:
    client = _Client({"MGCC2024000001": [_entry("AFF")], "MGCC2024000020": [_entry("AFF")]})
    body = json.loads(_fetch(client).content)
    assert client.asked[-1] == f"MGCC2024{20 + load_config().stop_after:06d}"
    assert (body["with_docket"], body["cases"]) == (2, [])


def test_an_expired_session_is_opened_again_once() -> None:
    client = _Client({"MGCC2024000001": [_entry("AFF")]}, expired=1)
    assert json.loads(_fetch(client).content)["with_docket"] == 1
    assert client.opened == 2
    with pytest.raises(SearchRefused):
        _fetch(_Client({}, expired=2))


def test_only_a_stated_judgment_makes_one() -> None:
    fetched = _fetch(_Client({
        "MGCC2024000001": [_entry("RDJ"), _entry("DFJ", "TESTOWNER, B")],
        "MGCC2024000002": [_entry("CJ")],
        "MGCC2024000003": [_entry("DSP"), _entry("FIF")],
        "MGCC2024000004": [_entry("DFJ"), _entry("SAT")],
        "MGCC2024000005": [_entry("DFJ", stamp="")],
    }))  # fmt: skip
    assert b"PRIVATE" not in fetched.content
    rows = _rows(fetched)
    got = {r.row["case_uid"][-1]: (r.row["judgment_type"], r.row["entered_on"], r.row["principal"])
           for r in rows if r.table == "judgment"}  # fmt: skip
    assert got == {"1": ("default", date(2026, 1, 16), None),
                   "2": ("consent", date(2026, 1, 16), None),
                   "4": ("default", date(2026, 1, 16), None)}  # fmt: skip
    assert [(r.row["judgment_uid"].split(":")[1][-1], r.row["event"], r.row["event_date"])
            for r in rows if r.table == "judgment_event"] == [
        ("4", "satisfied", date(2026, 1, 16))]  # fmt: skip
    assert {r.row["case_uid"][-1]: r.row["status"] for r in rows if r.table == "court_case"} == {
        "1": None, "2": None, "4": "satisfied", "5": None}  # fmt: skip
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "judgment_date_missing"]  # fmt: skip
    assert json.loads(fetched.content)["writ_without_judgment_entry"] == 1


def test_a_payment_on_no_date_makes_no_judgment_and_only_an_issued_writ_is_an_event() -> None:
    rows = _rows(_fetch(_Client({
        "MGCC2024000001": [_entry("DFJ"), _entry("SAT", stamp="")],
        "MGCC2024000002": [_entry("DFJ"), {**_entry("FIF"), "PreDesc": "FI FA"}],
        "MGCC2024000003": [_entry("DFJ"), {**_entry("FIFR"), "PreDesc": "REQUEST FOR FIFA"}],
    })))  # fmt: skip
    assert [r.row["case_uid"][-1] for r in rows if r.table == "judgment"] == ["2", "3"]
    assert [(r.row["judgment_uid"].split(":")[1][-1], r.row["event"])
            for r in rows if r.table == "judgment_event"] == [
        ("2", "execution_issued")]  # fmt: skip


def test_a_judgment_code_the_config_does_not_know_is_counted_not_loaded() -> None:
    odd = {**_entry("SJ"), "PreDesc": "SUMMARY JUDGMENT"}
    body = json.loads(_fetch(_Client({"MGCC2024000001": [odd, odd]})).content)
    assert (body["other_judgment_codes"], body["cases"]) == ({"SJ": 1}, [])


def test_oconee_opens_as_a_guest_and_reads_its_own_codes() -> None:
    client = _Client({"MGCC2024000001": [_entry("DJ")], "MGCC2024000002": [_entry("DFJ")]})
    adapter = OconeeMagistrateJudgments(client=client)  # type: ignore[arg-type]
    rows = list(adapter.normalize(adapter.fetch(FetchRequest({"year": "2024", "first": "1"}))))
    assert client.opened == 1
    assert [r.row["judgment_uid"] for r in rows if r.table == "judgment"] == [
        f"{OCONEE_SOURCE_ID}:MGCC2024000001:2026-01-16:DJ"]  # fmt: skip
    assert {r.row["court_id"] for r in rows if r.table == "court_case"} == {
        "ga.magistrate.oconee"}  # fmt: skip


def test_oconee_consent_names_the_debtor_and_a_bare_judgment_nobody() -> None:
    client = _Client({"MGCC2024000001": [_entry("CJ")], "MGCC2024000002": [_entry("JUD")],
                      "MGCC2024000003": [_entry("JMT"), _entry("JUD")]})  # fmt: skip
    adapter = OconeeMagistrateJudgments(client=client)  # type: ignore[arg-type]
    rows = list(adapter.normalize(adapter.fetch(FetchRequest({"year": "2024", "first": "1"}))))
    kinds = {r.row["judgment_uid"]: r.row["judgment_type"] for r in rows if r.table == "judgment"}
    assert list(kinds.values()) == ["consent", "other", "other", "other"]
    for table in ("judgment_obligor", "claim_holder"):
        uids = {r.row.get("judgment_uid") or r.row.get("claim_uid") for r in rows
                if r.table == table}  # fmt: skip
        assert {kinds[u] for u in uids} == {"consent"}
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "judgment_direction_not_stated"] * 2  # fmt: skip


def test_the_named_defendant_owes_or_all_of_them() -> None:
    rows = _rows(_fetch(_Client({
        "MGCC2024000001": [_entry("DFJ", "TESTOWNER, B")], "MGCC2024000002": [_entry("DFJ")],
    })))  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    owing = [(r.row["judgment_uid"].split(":")[1][-1], names[r.row["party_id"]])
             for r in rows if r.table == "judgment_obligor"]  # fmt: skip
    assert owing == [("1", "TESTOWNER, B"), ("2", "TESTOWNER, A"), ("2", "TESTOWNER, B")]
    assert {names[r.row["holder_party_id"]] for r in rows if r.table == "claim_holder"} == {
        "TESTOWNER & CO LLC"}  # fmt: skip
    assert "TESTOWNER LAW" not in names.values()


@pytest.mark.parametrize(
    ("cls", "n"), [(DoughertyMagistrateJudgments, 4), (OconeeMagistrateJudgments, 2)]
)
def test_recorded_fixture_loads(
    cls: type[DoughertyMagistrateJudgments], n: int, empty_db: duckdb.DuckDBPyConnection
) -> None:
    files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
    assert by_source_id(cls.source_id) is cls
    check_contract(cls, files, empty_db)
    cases = json.loads(files[0].read_text(encoding="utf-8"))["cases"]
    for c in cases:
        assert all(p["name"].startswith("TESTOWNER ") for p in c["parties"])
        assert all(e["party"] is None or e["party"].startswith("TESTOWNER ") for e in c["docket"])
    assert len(cases) == n
