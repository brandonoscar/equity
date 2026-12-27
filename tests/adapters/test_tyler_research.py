"""Tyler RE Search (Dougherty and Newton County GA): the token, one search per type and
quarter, the Description's three parts, keys by book and page, writs with their amount and
citations, private documents dropped, and the recorded fixtures."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import duckdb
import pytest

from equity.adapters import tyler_research as tr
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import SearchRefused
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "ga.dougherty.recorder_index"
NEWTON = "ga.newton.recorder_index"
NOW = datetime(2026, 12, 22, tzinfo=UTC)
PERSON, BANK = ["ANN TESTOWNER"], ["TESTOWNER BANK NA"]


def _row(number: str, page: str, remarks: str = "", cited: str = "", **over: Any) -> dict[str, Any]:
    return {"IndexedInstrumentID": 0, "Grantors": "TESTOWNER ANN", "Grantees": "TESTOWNER BANK NA",
            "FiledDate": "/Date(1748923200000)/", "Book": "614", "StartPage": page,
            "Description": f"<sd></sd><d>{remarks}</d><cr>{cited}</cr>", "CaseNo": number,
            **over}  # fmt: skip


class _Client:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.asked: list[tuple[str, str, str, str]] = []
        self.midnights: set[tuple[str, str]] = set()

    def now(self) -> datetime:
        return NOW

    def sleep(self, seconds: float) -> None:
        """A refused search is asked again after a wait."""

    def get(self, url: str) -> Response:
        page = '<input name="__RequestVerificationToken" type="hidden" value="tok" />'
        return Response(url, 200, page.encode(), "text/html", NOW)

    def post_bytes(self, url: str, body: bytes, headers: dict[str, str]) -> Response:
        m = json.loads(body)["oModel"]
        sub = m["InstrumentSubType"]
        code = f"{sub['SubTypeCode']}-{sub['InstrumentTypeCode']}"
        self.asked.append((code, m["fromDateFile"][:10], m["toDateFile"][:10],
                           headers["__RequestVerificationToken"]))  # fmt: skip
        self.midnights.add((m["fromDateFile"], m["toDateFile"]))
        rows = self.answers.get(code, [])
        answer = rows if isinstance(rows, dict) else {"iTotalRecords": len(rows), "data": rows}
        return Response(url, 200, json.dumps(answer).encode(), "application/json", NOW)


def _adapter(answers: dict[str, Any]) -> tuple[Any, _Client]:
    client = _Client(answers)
    return by_source_id(SID)(client=client), client  # type: ignore[call-arg]


def _rows(a: Any, body: bytes) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    fetched = Fetched(SID, "https://x.test/", NOW, 200, body, "application/json")
    for r in a.normalize(fetched):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_quarters_cover_the_window_without_gaps() -> None:
    parts = list(_adapter({})[0].partitions())
    assert parts[0] == {"day": "2016-12-11", "to": "2016-12-31"}
    assert parts[1] == {"day": "2017-01-01", "to": "2017-03-31"}
    assert parts[-1] == {"day": "2026-10-01", "to": "2026-12-08"} and len(parts) == 41


def test_fetch_asks_for_every_type_with_the_pages_token() -> None:
    a, client = _adapter({"FIFA-L": [_row("L2", "1"), _row("L2", "1"), _row("L1", "1")]})
    f = a.fetch(FetchRequest({"day": "2025-04-01", "to": "2025-06-30"}))
    assert [x[0] for x in client.asked] == list(a.config.codes)
    assert {x[1:] for x in client.asked} == {("2025-04-01", "2025-06-30", "tok")}
    assert not {c for c in a.config.codes if c[-1] in "HPT"} and "NOT-L" not in a.config.codes
    body = json.loads(f.content)
    assert (body["total"], body["read"]) == (3, 2)  # a repeated row is one short of the count
    assert [d["key"] for d in body["docs"]] == ["L-614-1", "L-614-1-L2"]
    assert [i["issue_code"] for i in _rows(a, f.content)["data_issue"]] == ["search_rows_missing"]


def test_a_day_starts_at_its_own_offset() -> None:
    """Daylight time runs from the second Sunday of March to the first of November."""
    winter = [(2020, 12, 31), (2021, 3, 14), (2021, 11, 8), (2026, 3, 8), (2026, 11, 2)]
    summer = [(2021, 3, 15), (2021, 6, 30), (2021, 11, 7), (2026, 3, 9), (2026, 11, 1)]
    assert {tr.midnight(date(*d))[10:] for d in winter} == {"T00:00:00-05:00"}
    assert {tr.midnight(date(*d))[10:] for d in summer} == {"T00:00:00-04:00"}


def test_every_quarter_asks_from_its_first_midnight_to_its_last() -> None:
    """With a summer offset all year, each search ending on 31 December lost that day."""
    a, client = _adapter({})
    parts = list(a.partitions())
    for p in parts:
        a.fetch(FetchRequest(p))
    asked = sorted(client.midnights)
    assert [(f[:10], t[:10]) for f, t in asked] == [(p["day"], p["to"]) for p in parts]
    assert [t for _, t in asked if t[5:10] == "12-31"] == [
        f"{y}-12-31T00:00:00-05:00" for y in range(2016, 2026)]  # fmt: skip
    assert {f[10:] for f, _ in asked if f[5:10] == "01-01"} == {"T00:00:00-05:00"}
    assert {x[10:] for f, t in asked for x in (f, t) if x[5:7] in ("04", "06", "07", "09")} == {
        "T00:00:00-04:00"}  # fmt: skip


def test_a_writ_loads_its_amount_direction_and_earlier_recording() -> None:
    row = _row("L2025000001000", "492", "MAGISTRATE COURT OF TEST 201319CC $7,164.26 NULLA BONA",
               "LIEN BK 428 PG 553^^PLAT BK 9 PG 1^^")  # fmt: skip
    a, _ = _adapter({"FIFA-L": [row]})
    f = a.fetch(FetchRequest({"day": "2025-04-01", "to": "2025-06-30"}))
    out = _rows(a, f.content)
    inst = out["instrument"][0]
    assert (inst["doc_type"], inst["principal_amount"], inst["recorded_on"]) == (
        "EXECUTION", Decimal("7164.26"), date(2025, 6, 3))  # fmt: skip
    assert inst["instrument_uid"] == f"{SID}:L-614-492" and "201319CC" in inst["legal_desc_raw"]
    refs = [(r["to_uid"], r["ref_type"]) for r in out["instrument_ref"]]
    assert refs == [(f"{SID}:L-428-553", "re_records")]
    names = {p["party_id"]: p["raw_name"] for p in out["party"]}
    roles = {p["role"]: names[p["party_id"]] for p in out["instrument_party"]}
    assert roles == {"debtor": "TESTOWNER ANN", "creditor": "TESTOWNER BANK NA"}


def test_a_writ_does_not_cite_the_cancellation_that_ended_it() -> None:
    cited = "LIEN BK 700 PG 5^^LIEN BK 614 PG 9^^LIEN BK 90 PG 800^^LIEN BK A PG 1^^"
    doc = tr.to_doc("FIFA-L", _row("L1", "10", "", cited))
    assert doc is not None and doc["refs"] == ["L-614-9", "L-90-800"]
    doc = tr.to_doc("CANC-L", _row("L1", "10", "", "LIEN BK 700 PG 5^^"))
    assert doc is not None and doc["refs"] == ["L-700-5"]


def test_a_county_with_a_sign_in_page_starts_as_a_guest() -> None:
    client = _Client({})
    got: list[str] = []
    get = client.get
    client.get = lambda url: (got.append(url), get(url))[1]  # type: ignore[method-assign]
    by_source_id(NEWTON)(client=client).fetch(  # type: ignore[call-arg]
        FetchRequest({"day": "2025-06-02"}))  # fmt: skip
    base = "https://clerks.ncboc.com/RESearch"
    assert got == [f"{base}/Account/ContinueAsGuest", f"{base}/RESearch",
                   f"{base}/RESearch/SearchInstType"]  # fmt: skip


def test_two_dollar_figures_give_no_amount() -> None:
    doc = tr.to_doc("FIFA-L", _row("L1", "1", "$5.00 AND $6.00"))
    assert doc is not None and doc["amount"] is None


def test_private_lien_documents_are_dropped() -> None:
    hospital = ["TEST MEMORIAL HOSPITAL INC"]
    assert tr.is_private("CANC-L", PERSON, hospital, "$10.00")
    assert not tr.is_private("CANC-L", PERSON, hospital, "2022269CC $10.00")  # a court's writ
    assert not tr.is_private("FIFA-L", PERSON, hospital, "$10.00")
    assert not tr.is_private("CANC-L", BANK, hospital, "$10.00")
    assert not tr.is_private("SD-D", PERSON, hospital, "")
    assert tr.is_private("FIFA-L", PERSON, BANK, "CHILD SUPPORT $10.00")


def test_an_error_answer_is_refused() -> None:
    a, _ = _adapter({"WD-D": {"error": "x"}})
    with pytest.raises(SearchRefused, match="WD-D"):
        a.fetch(FetchRequest({"day": "2025-06-02"}))


@pytest.mark.parametrize("sid", [SID, NEWTON])
def test_recorded_fixture_loads(sid: str, empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)
    for d in json.loads(files[0].read_text(encoding="utf-8"))["docs"]:
        assert all(n.startswith("TESTOWNER ") for n in d["grantors"] + d["grantees"])
        assert set(d["legal"]) <= {"LOT 1 TEST SUBDIVISION"}
