"""Columbia County GA superior court dockets: cases listed by filing date, a judgment from a
default disposition or from the docket's own judgment line, and the recorded fixture."""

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
    kind = "GARNISHMENT" if c[1].endswith("9") else "CONTRACT"
    cells = (c[1], "PRIVATE vs. PRIVATE", "PRIVATE", "CL", c[0], c[2], "NT", c[3], kind)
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
                 page: int = 50, errors: int = 0, blanks: int = 0) -> None:  # fmt: skip
        self.blanks = blanks  # case pages answered without their tables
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
            if self.blanks:
                self.blanks, text = self.blanks - 1, FORM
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


def test_a_case_page_without_its_tables_is_asked_for_once_more() -> None:
    case: Case = ("03/04/2024", "2024ECV0001", "6/19/2024", "DEFJUD")
    client = _Client([case], {case[1]: _docket()}, blanks=1)
    assert len(json.loads(_fetch(client).content)["cases"]) == 1
    with pytest.raises(SearchRefused, match="no party table"):
        _fetch(_Client([case], {case[1]: _docket()}, blanks=2))


def test_a_default_disposition_is_a_judgment_with_its_later_events() -> None:
    day, on = "03/04/2024", "6/19/2024"
    fetched = _fetch(_Client(
        [
            (day, "2024ECV0001", on, "DEFJUD"), (day, "2024ECV0002", on, "DEFJUD"),
            (day, "2024ECV0003", on, "DEFJUD"), (day, "2024ECV0004", on, "DISMIS"),
            (day, "2024EDR0005", on, "DEFJUD"), (day, "2024CSR0006", on, "DEFJUD"),
            (day, "2024ECV0007", "", "DEFJUD"),
        ],
        {
            # a motion, and an order older than the judgment, change nothing
            "2024ECV0001": _docket(("5/1/2024", "ORDER VACATING DEFAULT JUDGMENT"),
                                   ("7/1/2024", "MOTION TO SET ASIDE DEFAULT JUDGMENT")),
            "2024ECV0002": _docket((on, "DEFAULT JUDGMENT"),
                                   ("7/2/2024", "CLERKS NOTE: ORIGINAL FIFA AND LETTER"),
                                   ("8/1/2024", "eFiled Document: Satisfaction of Judgment")),
            "2024ECV0003": _docket(("8/1/2024", "ORDER SETTING ASIDE DEFAULT JUDGMENT")),
            "2024ECV0007": _docket(),
        },
    ))  # fmt: skip
    assert b"PRIVATE" not in fetched.content
    body = json.loads(fetched.content)
    assert (body["listed"], body["civil"], body["no_judgment_line"]) == (7, 5, 0)
    rows = _rows(fetched)
    assert [(r.row["case_uid"][-1], r.row["entered_on"], r.row["judgment_type"],
             r.row["principal"]) for r in rows if r.table == "judgment"] == [
        (n, date(2024, 6, 19), "default", None) for n in "123"]  # fmt: skip
    assert _events(rows) == [
        ("2", "execution_issued", date(2024, 7, 2)), ("2", "satisfied", date(2024, 8, 1)),
        ("3", "vacated", date(2024, 8, 1))]  # fmt: skip
    assert {r.row["case_uid"][-1]: r.row["status"] for r in rows if r.table == "court_case"} == {
        "1": None, "2": "satisfied", "3": None, "7": None}  # fmt: skip
    assert [r.row["issue_code"] for r in rows if r.table == "data_issue"] == [
        "judgment_date_missing"]  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    assert set(names.values()) == {"TESTOWNER BANK, N.A.", "TESTOWNER, A"}
    assert {names[r.row["party_id"]] for r in rows if r.table == "judgment_obligor"} == {
        "TESTOWNER, A"}  # fmt: skip
    assert {names[r.row["holder_party_id"]] for r in rows if r.table == "claim_holder"} == {
        "TESTOWNER BANK, N.A."}  # fmt: skip


def _events(rows: list[Any]) -> list[tuple[str, str, date]]:
    return [(r.row["judgment_uid"].split(":")[1][-1], r.row["event"], r.row["event_date"])
            for r in rows if r.table == "judgment_event"]  # fmt: skip


WRIT = ("8/1/2024", "CLERKS NOTE: ORIGINAL FIFA AND LETTER")


@pytest.mark.parametrize(
    ("number", "lines", "stated"),
    [
        # number, docket lines after the disposition -> type, entry method, is the debtor stated
        ("1", ["EFILED DOCUMENT: FINAL CONSENT JUDGMENT"], ("consent", "consent", False)),
        ("1", ["E- FILED DOCUMENT:FINAL_JUDGMENT_BY_CONSENT"], ("consent", "consent", False)),
        ("1", ["ORDER FOR DEFAULT FINAL JUDGMENT"], ("default", "default", True)),
        ("1", ["ORDER FOR DEFAULT JUDGMENT AS TO PRIVATE ONLY"], ("default", "default", False)),
        ("1", ["ORDER GRANTING PLAINTIFF'S MOTION FOR SUMMARY JUDGMENT"],
         ("other", "summary", True)),
        ("1", ["ORDER GRANTING JUDGMENT ON THE PLEADINGS"], ("other", "other", False)),
        ("1", ["FINAL ORDER AND JUDGMENT"], ("other", "unknown", False)),
        ("1", ["FINAL ORDER AND JUDGMENT", WRIT[1]], ("money", "unknown", False)),
        ("9", ["DEFAULT AND JUDGMENT AS TO GARNISHEE", WRIT[1]], ("other", "unknown", False)),
        ("1", ["PROPOSED CONSENT JUDGMENT", "PLAINTIFF'S MOTION FOR DEFAULT JUDGMENT"], None),
        ("1", ["ORDER DENYING MOTION FOR DEFAULT JUDGMENT", "ORDER OF DISTRIBUTION"], None),
        ("9", ["CONSENT ORDER VACATING JUDGMENT"], None),
    ],
)  # fmt: skip
def test_the_docket_says_what_a_mixed_disposition_code_is(
    number: str, lines: list[str], stated: tuple[str, str, bool] | None
) -> None:
    case = f"2024ECV000{number}"
    docket = _docket(("5/1/2024", "CONSENT JUDGMENT"), *(("8/1/2024", x) for x in lines))
    fetched = _fetch(_Client([("03/04/2024", case, "6/19/2024", "JUDPLE")], {case: docket}))
    assert b"PRIVATE" not in fetched.content
    rows = _rows(fetched)
    kinds = [r.row["judgment_type"] for r in rows if r.table == "judgment"]
    methods = [r.row["entry_method"] for r in rows if r.table == "judgment_detail"]
    owed = any(r.table == "judgment_obligor" for r in rows)
    if stated is None:
        assert (kinds, json.loads(fetched.content)["no_judgment_line"]) == ([], 1)
        assert not any(r.table == "court_case" for r in rows)
        return
    assert (kinds, methods, owed) == ([stated[0]], [stated[1]], stated[2])
    issues = [r.row["issue_code"] for r in rows if r.table == "data_issue"]
    assert issues == ([] if stated[2] else ["judgment_direction_not_stated"])


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SOURCE_ID).glob("*.json"))
    assert by_source_id(SOURCE_ID) is ColumbiaCourtJudgments
    check_contract(ColumbiaCourtJudgments, files, empty_db)
    cases = [c for f in files for c in json.loads(f.read_text(encoding="utf-8"))["cases"]]
    assert cases and all(p["name"].startswith("TESTOWNER ") for c in cases for p in c["parties"])
    assert {c["judgment"]["type"] for c in cases} >= {"default", "consent"}
