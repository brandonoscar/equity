"""Georgia magistrate judgments: the search form and its paging, the case page, months newest
first, judgment rows only for judgment types the config maps, and the recorded fixture."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ga_magistrate_judgments import (
    SOURCE_ID,
    GeorgiaMagistrateJudgments,
    SearchRefused,
    load_config,
    parse_case,
    parse_results,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

NOW = datetime(2026, 12, 22, tzinfo=UTC)
FORM = '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="a&amp;b" />'


def _grid(keys: list[str], total: int, target: str | None) -> str:
    rows = "".join(
        f'<tr class="rgRow"><td><a href="CivilCase.aspx?{k}">x</a></td></tr>' for k in keys
    )
    click = f"javascript:__doPostBack(&#39;{target}&#39;,&#39;&#39;)" if target else "return false;"
    return (
        f'{FORM}<div id="ctl00_MainContent_gvCivil">{rows}<strong>{total}</strong> items in '
        f'<strong>2</strong> pages<button type="button" title="Next Page" onclick="{click}">'
    )


def _case(number: str, kind: str, amount: str, *events: tuple[str, str]) -> str:
    def side(grid: str, name: str) -> str:
        return (f'<table id="ctl00_MainContent_{grid}_ctl00"><tr class="rgRow"><td>{name}</td>'
                "<td>TESTOWNER LAW</td></tr></table>")  # fmt: skip

    labels = {"lblCaseNo": number, "lblCasetype": "STATEMENT OF CLAIM", "lblFileDate": "5/1/2025",
              "lblCaseStatus": "FILED", "lblJudgmentType": kind, "lblJudgmentDate": "6/4/2025",
              "lblJudgmentAmount": amount}  # fmt: skip
    spans = "".join(f'<span id="MainContent_{k}"><b>{v}</b></span>' for k, v in labels.items())
    listed = "".join(f"<tr><td><b>{e}</b></td><td>{on}</td><td></td></tr>" for e, on in events)
    spans += f"<table><tr><th>EVENT</th><th>DATE</th></tr>{listed}<tr><td>-</td></tr></table>"
    return (
        spans + side("gvPlaintiffs", "TESTOWNER &amp; CO LLC") + side("gvDefendants", "TESTOWNER A")
    )


class _Client:
    def __init__(self, posts: list[str], cases: dict[str, str]) -> None:
        self.posts, self.cases, self.forms = posts, cases, []  # type: ignore[var-annotated]

    def now(self) -> datetime:
        return NOW

    def _ok(self, url: str, text: str) -> Response:
        return Response(url, 200, text.encode(), "text/html", NOW)

    def get(self, url: str) -> Response:
        return self._ok(url, self.cases[url.split("?")[1]] if "?" in url else FORM)

    def post_form(self, url: str, form: dict[str, str]) -> Response:
        self.forms.append(dict(form))
        return self._ok(url, self.posts.pop(0))


def _adapter(posts: list[str], cases: dict[str, str]) -> tuple[Any, _Client]:
    client = _Client(posts, cases)
    return GeorgiaMagistrateJudgments(client=client), client  # type: ignore[arg-type]


def test_config_covers_27_counties_from_the_data_window() -> None:
    cfg = load_config()
    assert len(cfg.counties) == 27 and cfg.first_day == date(2016, 12, 11)
    assert cfg.counties["13147"] == ("HART", 14, "2080")  # the list's second HART is empty
    assert len({v[2] for v in cfg.counties.values()}) == 27


def test_partitions_are_whole_months_newest_first() -> None:
    parts = list(_adapter([], {})[0].partitions())
    assert parts[0] == {"month": "2026-11", "county": "13013"}
    assert parts[27]["month"] == "2026-10"
    assert parts[-1] == {"month": f"{load_config().load_from:%Y-%m}", "county": "13321"}


def test_fetch_reads_every_page_and_opens_every_case() -> None:
    cases = {k: _case(f"25-{k}CS", "CONSENT", "$10.00") for k in "abc"}
    a, client = _adapter([_grid(["a", "b"], 3, "ctl00$next"), _grid(["c"], 3, None)], cases)
    body = json.loads(a.fetch(FetchRequest({"month": "2025-06", "county": "13035"})).content)
    assert [c["case_number"] for c in body["cases"]] == ["25-aCS", "25-bCS", "25-cCS"]
    assert (body["total"], body["listed"], body["partial"]) == (3, 3, False)
    first, second = client.forms
    assert first["__VIEWSTATE"] == "a&b" and first["ctl00$MainContent$btnSearch"] == "Search"
    assert '"selectedValue": "2024"' in first["ctl00_MainContent_ddlCounty_ClientState"]
    assert first["ctl00$MainContent$txtJudgmentStartDate"] == "2025-06-01"
    assert first["ctl00$MainContent$txtFileStartDate"] == ""
    assert second["__EVENTTARGET"] == "ctl00$next" and "ctl00$MainContent$btnSearch" not in second


def test_a_page_that_is_neither_results_nor_a_case_is_refused() -> None:
    with pytest.raises(SearchRefused):
        parse_results("<html>error</html>")
    with pytest.raises(SearchRefused):
        parse_case("<html>error</html>")


def _rows(*cases: str, total: int | None = None) -> list[Any]:
    parsed = [parse_case(c) for c in cases]
    body = {"month": "2025-06", "county": "13035", "total": total or len(parsed),
            "listed": len(parsed), "partial": False, "cases": parsed}  # fmt: skip
    fetched = Fetched(SOURCE_ID, "https://x.test/", NOW, 200, json.dumps(body).encode(),
                      "application/json")  # fmt: skip
    return list(_adapter([], {})[0].normalize(fetched))


def test_only_mapped_judgment_types_make_a_judgment() -> None:
    kinds = (("DEFAULT", "$1,806.45"), ("DISMISSED", ""), ("TRANSFERRED", "$5.00"), ("CONSENT", ""))
    rows = _rows(*(_case(f"25-{i}CS", *k) for i, k in enumerate(kinds, start=1)))
    assert [r.row["case_number_norm"] for r in rows if r.table == "court_case"] == [
        "25-1CS", "25-2CS", "25-3CS", "25-4CS"]  # fmt: skip
    got = [(r.row["case_uid"], r.row["judgment_type"], r.row["principal"], r.row["entered_on"])
           for r in rows if r.table == "judgment"]  # fmt: skip
    assert got == [
        ("ga.magistrate:13035:25-1CS", "default", Decimal("1806.45"), date(2025, 6, 4)),
        ("ga.magistrate:13035:25-4CS", "consent", None, date(2025, 6, 4)),
    ]
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "unknown_judgment_type", "judgment_amount_missing"]  # fmt: skip


def test_a_paid_case_keeps_the_judgment_its_events_state() -> None:
    claim, paid = ("STATEMENT OF CLAIM", "05/01/2024"), ("SATISFACTION OF JUDGMENT", "06/04/2025")
    rows = _rows(
        _case("1", "SATISFIED", "$859.34", claim, ("REQUEST FOR DEFAULT JUDGMENT", "08/30/2024"),
              ("DEFAULT JUDGMENT ISSUED", "09/01/2024"), ("FIFA ISSUED", "10/02/2024"),
              ("JUDGMENT MAILED TO PLAINTIFF", "10/03/2024"), paid),
        _case("2", "SATISFIED", "", ("CONSENT JUDGMENT", "07/08/2024"),
              ("DEFAULT ON CONSENT JUDGEMENT", "10/09/2024")),
        _case("3", "SATISFIED", "$5.00", claim, ("JUDGMENT SATISFIED", "06/04/2025")),
        _case("4", "CONSENT", "$5.00", ("CONSENT JUDGMENT", "06/04/2025"),
              ("SATISFACTION OF JUDGMENT", "12/21/2025"), ("REQUEST FOR FIFA", "07/01/2025")),
    )  # fmt: skip
    assert [(r.row["case_uid"][-1], r.row["judgment_type"], r.row["entered_on"], r.row["principal"])
            for r in rows if r.table == "judgment"] == [
        ("1", "default", date(2024, 9, 1), Decimal("859.34")),
        ("2", "default", date(2024, 10, 9), None),
        ("4", "consent", date(2025, 6, 4), Decimal("5.00"))]  # fmt: skip
    assert [(r.row["judgment_uid"].split(":")[2], r.row["event"], r.row["event_date"])
            for r in rows if r.table == "judgment_event"] == [
        ("1", "execution_issued", date(2024, 10, 2)), ("1", "satisfied", date(2025, 6, 4)),
        ("2", "satisfied", date(2025, 6, 4)), ("4", "satisfied", date(2025, 12, 21))]  # fmt: skip
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "judgment_amount_missing", "paid_judgment_not_on_docket"]  # fmt: skip


def test_a_judgment_for_the_defendant_names_no_obligor() -> None:
    rows = _rows(_case("1", "DEFENDANT", "", ("JUDGMENT- DEFENDANT", "06/04/2025")))
    assert [r.row["judgment_type"] for r in rows if r.table == "judgment"] == ["other"]
    assert not any(r.table in ("judgment_obligor", "claim_holder") for r in rows)


def test_the_defendant_owes_the_plaintiff() -> None:
    rows = _rows(_case("25-1CS", "CONSENT", "$10.00"))
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    assert [names[r.row["party_id"]] for r in rows if r.table == "judgment_obligor"] == [
        "TESTOWNER A"]  # fmt: skip
    assert [names[r.row["holder_party_id"]] for r in rows if r.table == "claim_holder"] == [
        "TESTOWNER & CO LLC"]  # fmt: skip
    assert "TESTOWNER LAW" not in names.values()  # attorneys are not parties


def test_cases_the_site_counts_but_does_not_list_are_reported() -> None:
    issues = [r.row for r in _rows(_case("1", "CONSENT", "$1.00"), total=9)
              if r.table == "data_issue"]  # fmt: skip
    assert [i["issue_code"] for i in issues] == ["search_rows_missing"]


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SOURCE_ID).glob("*.json"))
    assert by_source_id(SOURCE_ID) is GeorgiaMagistrateJudgments
    check_contract(GeorgiaMagistrateJudgments, files, empty_db)
    for c in (c for f in files for c in json.loads(f.read_text(encoding="utf-8"))["cases"]):
        assert all(n.startswith("TESTOWNER ") for n in c["plaintiffs"] + c["defendants"])
    # The contract check reads as of an earlier day: what is dated after it is left out.
    assert empty_db.execute("SELECT count(*), min(principal) FROM judgment").fetchone() == (
        8, Decimal("727.53"))  # fmt: skip
    assert empty_db.execute("SELECT event FROM judgment_event").fetchall() == [
        ("execution_issued",)]  # fmt: skip
