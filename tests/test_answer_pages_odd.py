"""Paged answers in odd cases: a page that is no number, short warning lists, limits that a tool
answers with, and lists a search stops. Made-up data only."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from equity import answer_pages as pages
from equity import mcp_server, opportunities, search_counts
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.test_search_coverage import db as small  # noqa: F401 - a fixture

LIENS = "oh.testcounty.liens"


def together(answer: Any, form: str = "full") -> tuple[Any, int]:
    """Every page's lists put back in one answer, and how many pages."""
    lists: dict[pages.Path, list[Any]] = {}
    page, got = 1, None
    while True:
        p = pages.paged(answer, form, page)
        got = json.loads(p.text)
        for path, rows in pages._lists(got):
            lists.setdefault(path, []).extend(rows)
        if " Next:" not in p.showing:
            return pages._with(got, lists), page
        page += 1


SHAPES: dict[str, Any] = {
    "list": [{"ref": f"r{i}", "t": "x" * (i % 97 * 40)} for i in range(400)],
    "sheet": {"n": 0, "a": [{"i": i, "t": "é漢😀" * 200} for i in range(60)], "none": [],
              "b": ["w" * 3000 for _ in range(40)], "in": {"c": [[1, 2], [3]] * 5000}},
    "over": {"a": [{"i": 1}], "b": [{"t": "y" * 90_000}, {"i": 2}], "c": [{"i": 3}]},
    "empty": {"a": [], "b": {}},
    "none": None,
    "scalar": {"x": False, "y": 0},
}  # fmt: skip


@pytest.mark.parametrize("form", ["full", "short"])
@pytest.mark.parametrize("shape", SHAPES)
def test_pages_together_are_the_answer(shape: str, form: str) -> None:
    answer = SHAPES[shape]
    want = pages._short(answer) if form == "short" else answer
    assert together(answer, form)[0] == json.loads(pages.dumps(want))


@pytest.mark.parametrize("page", ["two", "next", [2]])
def test_a_page_that_is_no_number_is_a_tool_error_not_a_dead_server(
    small: Path, page: Any  # noqa: F811
) -> None:  # fmt: skip
    ask = {"id": 1, "method": "tools/call",
           "params": {"name": "search", "arguments": {"name": "ABEL", "page": page}}}  # fmt: skip
    out = io.StringIO()
    mcp_server.serve(io.StringIO(json.dumps(ask) + "\n" + '{"id": 2, "method": "ping"}\n'), out,
                     small)  # fmt: skip
    got = [json.loads(x) for x in out.getvalue().splitlines()]
    assert got[0]["result"]["isError"] is True and got[1]["id"] == 2


def test_fixed_fields_near_a_page_do_not_give_a_page_per_record() -> None:
    answer = {"text": "x" * 40_500, "rows": [{"i": i} for i in range(300)]}
    last = pages.paged(answer).showing
    assert "page 1 of 300" not in last
    assert "One record is" not in last  # a record here is 9 characters
    assert "on every page" in last


def test_a_short_warning_list_is_not_shown_empty_on_page_one() -> None:
    """`cut` names the rules over the limit, as category_rows gives it."""
    answer = {"category": "c", "rows": [{"ref": f"r{i}", "t": "x" * 400} for i in range(300)],
              "cut": ["rule_one"], "limit": 300, "skipped": [{"rule": "two"}]}  # fmt: skip
    first = json.loads(pages.paged(answer).text)
    assert first["cut"] == ["rule_one"] and first["skipped"]


def test_a_negative_limit_is_not_answered_with_nothing_found(small: Path) -> None:  # noqa: F811
    args = {"name": "TESTOWNER ALPHA QUINCE", "limit": -1}
    texts = [c["text"] for c in mcp_server.tool_call("search", args, small)["content"]]
    assert texts == ["ValueError: limit must be 1 or more, not -1"]


def test_a_broken_line_does_not_stop_the_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "c.jsonl"
    search_counts.add(f, "search", "found")
    with f.open("a") as h:
        h.write('{"day": "2026-01-0')  # a write cut off by a full disk
    search_counts.add(f, "search", "found")
    search_counts.add(f, "search", "found")
    assert search_counts.summary(f) == [("search", "found", "", 3)]
    assert search_counts.main(["--file", str(f)]) == 0
    assert "1  lines not whole, left out" in capsys.readouterr().out


def test_limit_is_the_one_asked_for_not_one_more(
    small: Path, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:  # fmt: skip
    """category_rows can answer with the `limit` it was given and `cut`, the rules over it. The
    server asks it for one more than the caller did."""

    def rows(con: Any, category: str, state: Any, name: Any, limit: int) -> dict[str, Any]:
        have = [{"rule": "r", "ref": f"r{i}"} for i in range(26)]
        return {"rows": have[:limit], "cut": ["r"] if len(have) > limit else [], "limit": limit}

    monkeypatch.setattr(opportunities, "category_rows", rows)
    got = mcp_server.call("category", {"category": "x", "limit": 25}, small)
    assert len(got["rows"]) == 25 and got["limit"] == 25 and got["cut"] == ["r"]


def test_household_says_when_it_stopped_at_its_hundred(tmp_path: Path) -> None:
    """forensic.household stops each of its searches at 100 rows, unordered."""
    ids = range(150)
    write_sources(tmp_path / "lake", {"oh.testcounty.parcels": {
        "address": [{"address_id": "a", "line1": "1 ELM TEST ST", "city": "TESTVILLE",
                     "state": "OH", "zip5": "43001"}],
        "party": [{"party_id": f"o{i}", "address_id": "a",
                   "raw_name": f"TESTOWNER {chr(65 + i // 26)}{chr(65 + i % 26)}A QUINCE"}
                  for i in ids],
        "parcel": [{"parcel_uid": f"39001-{i}", "parid_raw": f"{i}"} for i in ids],
        "owner_snapshot": [{"party_id": f"o{i}", "parcel_uid": f"39001-{i}"} for i in ids],
    }})  # fmt: skip
    _index(tmp_path / "lake", tmp_path / "i.duckdb").close()
    got = mcp_server.tool_call("household", {"ref": "oh.testcounty.parcels:o0"},
                               tmp_path / "i.duckdb")["content"]  # fmt: skip
    assert len(json.loads(got[0]["text"])["leads"]) == 100  # of 149
    assert "found at least 100" in got[-1]["text"]
    assert "owner_mailed_at_debtor_address stops at 100: there are more." in got[-1]["text"]


def test_many_processes_count_at_once(tmp_path: Path) -> None:
    f = tmp_path / "new" / "c.jsonl"
    code = ("import sys; from pathlib import Path; from equity.search_counts import add\n"
            "for _ in range(500): add(Path(sys.argv[1]), 'search', 'found')")  # fmt: skip
    runs = [subprocess.Popen([sys.executable, "-c", code, str(f)])  # noqa: S603
            for _ in range(6)]  # fmt: skip
    assert [r.wait() for r in runs] == [0] * 6
    assert search_counts.summary(f) == [("search", "found", "", 3000)]


def test_address_pages_come_from_one_order(tmp_path: Path) -> None:
    """Pages run the search again: 40 runs of one address must give one answer. Each parcel has
    five years of values (equal in the ORDER BY) and four owners (list(DISTINCT) has no order)."""
    ids = range(3000)
    write_sources(tmp_path / "lake", {"oh.testcounty.parcels": {
        "address": [{"address_id": "a", "line1": "1 ELM TEST ST", "city": "TESTVILLE",
                     "state": "OH", "zip5": "43001"}],
        "party": [{"party_id": f"o{i}", "raw_name": f"TESTOWNER NUMBER{i} QUINCE"} for i in ids],
        "parcel": [{"parcel_uid": f"39001-{i:04}", "parid_raw": f"{i}", "situs_address_id": "a"}
                   for i in ids],
        "owner_snapshot": [{"party_id": f"o{(i + k * 7) % 3000}", "parcel_uid": f"39001-{i:04}"}
                           for i in ids for k in range(4)],
        "parcel_assessment": [{"parcel_uid": f"39001-{i:04}", "tax_year": 2020 + y,
                               "appraised_total": 1000 + y} for y in range(5) for i in ids],
    }})  # fmt: skip
    _index(tmp_path / "lake", tmp_path / "i.duckdb").close()
    ask = {"address": "1 ELM TEST ST", "limit": 500}
    runs = [mcp_server.call("address", ask, tmp_path / "i.duckdb")["parcels"] for _ in range(40)]
    rows = [[(r["parcel_uid"], r["tax_year"]) for r in run] for run in runs]
    owners = [[r["owners"] for r in run] for run in runs]
    n = (sum(r != rows[0] for r in rows), sum(o != owners[0] for o in owners))
    assert n == (0, 0), f"of 39 more runs, {n[0]} order the records and {n[1]} the owners otherwise"


@pytest.mark.parametrize("line", [
    "[1, 2]", "7",
    '{"id": 1, "method": "tools/call", "params": {"name": "show", "arguments": [1]}}',
    '{"id": 1, "method": "tools/call", "params": [1]}',
])  # fmt: skip
def test_a_message_of_the_wrong_shape_does_not_end_the_server(small: Path, line: str) -> None:  # noqa: F811
    out = io.StringIO()
    mcp_server.serve(io.StringIO(line + "\n" + '{"id": 2, "method": "ping"}\n'), out, small)
    got = [json.loads(x) for x in out.getvalue().splitlines()]
    assert got[0]["error"]["code"] in (-32600, -32602) and got[1]["id"] == 2
