"""Columbia County GA superior court dockets: cases listed by filing date, a judgment only from a
default disposition, and the recorded fixture."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ga_columbia_dockets import (
    FIELD,
    HEADINGS,
    SOURCE_ID,
    ColumbiaCourtJudgments,
    SearchRefused,
    load_config,
    party_name,
)
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

NOW = datetime(2026, 12, 23, tzinfo=UTC)
FORM = '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="a&#43;b" />'
PAGER = '<a href="javascript:__doPostBack(&#39;grid&#39;,&#39;Page$2&#39;)">2</a>'
WEEK = {"from": "2024-03-03", "to": "2024-03-09"}

Case = tuple[str, str, str, str]  # filed, case number, disposition date, code


def _row(i: int, c: Case) -> str:
    cells = (c[1], "PRIVATE vs. PRIVATE", "PRIVATE", "CL", c[0], c[2], "NT", c[3], "CONTRACT")
    return (f"<img onclick=\"javascript:GetChildGrid('{i}','COLUMBIA',2, 'civil');\" /> </td>"
            + "".join(f"<td>{x}</td>" for x in cells)
            + '<td class="InvisibleCol"> </td>')  # fmt: skip


def _docket(*entries: tuple[str, str]) -> str:
    return (
        "<table><tr><th>Name</th><th>Party Type</th></tr>"
        "<tr><td>TESTOWNER BANK, N.A. , </td><td>PLAINTIFF</td></tr>"
        "<tr><td>TESTOWNER , A </td><td>DEFENDANT</td></tr>"
        "<tr><td>PRIVATE</td><td>ALSO KNOWN AS</td></tr></table>"
        "<table><tr><th>Name</th><th>Prosecutor</th></tr>"
        "<tr><td>PRIVATE</td><td>N</td></tr></table>"
        "<table><tr><th>Date</th><th>Court Date</th><th>Type</th></tr>"
        + "".join(f"<tr><td>{d}</td><td></td><td>{x}</td></tr>" for d, x in entries)
        + "</table>"
    )


class _Client:
    """Lists the cases filed in the dates asked for, with a pager past `page` rows; the first
    `errors` searches answer with the site's error page."""

    def __init__(self, cases: list[Case], dockets: dict[str, str] | None = None,
                 page: int = 50, errors: int = 0) -> None:  # fmt: skip
        self.cases, self.dockets, self.page, self.errors = cases, dockets or {}, page, errors
        self.asked: list[tuple[str, str]] = []
        self.opened = 0

    def now(self) -> datetime:
        return NOW

    def get(self, url: str) -> Response:
        self.opened += url.endswith("Main.aspx")
        text = FORM
        if "CivilPublic" in url:
            text = self.dockets[self.cases[int(url.split("ID=")[1].split("&")[0])][1]]
        return Response(url, 200, text.encode(), "text/html", NOW)

    def post_bytes(self, url: str, body: bytes, headers: dict[str, str]) -> Response:
        f = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        assert f["__VIEWSTATE"] == "a+b"
        if self.errors:
            self.errors -= 1
            return Response(url, 200, b"an internal error has occurred", "text/html", NOW)
        days = f[FIELD + "tbFiledFrom"], f[FIELD + "tbFiledTo"]
        self.asked.append(days)
        rows = [_row(i, c) for i, c in enumerate(self.cases) if days[0] <= c[0] <= days[1]]
        heads = "".join(f"<th>{h}</th>" for h in HEADINGS) if rows else ""
        dates = "".join(f'<input value="{d}" />' for d in days)
        pager = PAGER if len(rows) > self.page else ""
        text = FORM + dates + heads + "".join(rows[: self.page]) + pager
        return Response(url, 200, text.encode(), "text/html", NOW)


def _adapter(client: _Client) -> ColumbiaCourtJudgments:
    return ColumbiaCourtJudgments(client=client)  # type: ignore[arg-type]


def _fetch(client: _Client) -> Fetched:
    return _adapter(client).fetch(FetchRequest(WEEK))


def _rows(fetched: Fetched) -> list[Any]:
    return list(_adapter(_Client([])).normalize(fetched))


def test_partitions_are_whole_weeks_newest_first() -> None:
    parts = list(_adapter(_Client([])).partitions())
    assert parts[-1] == {"from": load_config().first_day.isoformat(), "to": "2016-12-17"}
    assert parts[0] == {"from": "2026-12-13", "to": "2026-12-19"}


def test_party_names_lose_the_page_spacing() -> None:
    assert party_name("TESTOWNER , JOHN A ") == "TESTOWNER, JOHN A"
    assert party_name("TESTOWNER BANK, N.A. , ") == "TESTOWNER BANK, N.A."


def test_a_window_with_a_second_page_is_asked_again_in_halves() -> None:
    cases = [(f"03/0{d}/2024", f"2024ECV000{d}", "", "") for d in (4, 5, 6, 7)]
    client = _Client(cases, page=2)
    assert json.loads(_fetch(client).content)["listed"] == 4
    assert client.asked == [
        ("03/03/2024", "03/09/2024"), ("03/03/2024", "03/06/2024"), ("03/03/2024", "03/04/2024"),
        ("03/05/2024", "03/06/2024"), ("03/07/2024", "03/09/2024"),
    ]  # fmt: skip
    with pytest.raises(SearchRefused, match="one filing day"):
        _fetch(_Client([cases[0]] * 3, page=2))


def test_an_error_page_is_retried_once_and_an_empty_week_is_refused() -> None:
    client = _Client([("03/04/2024", "2024ECV0001", "", "")], errors=1)
    assert json.loads(_fetch(client).content)["listed"] == 1
    assert client.opened == 2
    with pytest.raises(SearchRefused, match="not the search page"):
        _fetch(_Client([], errors=2))
    with pytest.raises(SearchRefused, match="no case at all"):
        _fetch(_Client([]))


def test_only_an_open_default_judgment_makes_one() -> None:
    day, on = "03/04/2024", "6/19/2024"
    fetched = _fetch(_Client(
        [
            (day, "2024ECV0001", on, "DEFJUD"), (day, "2024ECV0002", on, "DEFJUD"),
            (day, "2024ECV0003", on, "DEFJUD"), (day, "2024ECV0004", on, "JUDPLE"),
            (day, "2024EDR0005", on, "DEFJUD"), (day, "2024CSR0006", on, "DEFJUD"),
            (day, "2024ECV0007", "", "DEFJUD"),
        ],
        {
            # a motion, and an order older than the judgment, change nothing
            "2024ECV0001": _docket(("5/1/2024", "ORDER VACATING HEARING"),
                                   ("7/1/2024", "MOTION TO SET ASIDE DEFAULT JUDGMENT")),
            "2024ECV0002": _docket((on, "DEFAULT JUDGMENT"),
                                   ("8/1/2024", "eFiled Document: Satisfaction of Judgment")),
            "2024ECV0003": _docket(("8/1/2024", "ORDER SETTING ASIDE DEFAULT JUDGMENT")),
            "2024ECV0007": _docket(),
        },
    ))  # fmt: skip
    assert b"PRIVATE" not in fetched.content
    body = json.loads(fetched.content)
    assert (body["listed"], body["civil"], body["judgment_direction_not_stated"]) == (7, 5, 1)
    rows = _rows(fetched)
    assert [(r.row["case_uid"][-1], r.row["entered_on"], r.row["judgment_type"],
             r.row["principal"]) for r in rows if r.table == "judgment"] == [
        ("1", date(2024, 6, 19), "default", None)]  # fmt: skip
    assert {r.row["case_uid"][-1]: r.row["status"] for r in rows if r.table == "court_case"} == {
        "1": None, "2": "satisfied", "3": None, "7": None}  # fmt: skip
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "judgment_order_vacated", "judgment_date_missing"]  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    assert set(names.values()) == {"TESTOWNER BANK, N.A.", "TESTOWNER, A"}
    assert [names[r.row["party_id"]] for r in rows if r.table == "judgment_obligor"] == [
        "TESTOWNER, A"]  # fmt: skip
    assert [names[r.row["holder_party_id"]] for r in rows if r.table == "claim_holder"] == [
        "TESTOWNER BANK, N.A."]  # fmt: skip


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SOURCE_ID).glob("*.json"))
    assert by_source_id(SOURCE_ID) is ColumbiaCourtJudgments
    check_contract(ColumbiaCourtJudgments, files, empty_db)
    cases = [c for f in files for c in json.loads(f.read_text(encoding="utf-8"))["cases"]]
    assert cases and all(p["name"].startswith("TESTOWNER ") for c in cases for p in c["parties"])
    assert not all(c["satisfied"] for c in cases)
