"""Search answers in pages (equity.answer_pages, equity.mcp_server): whole records, every one of
them on some page, never over the budget, and always "N of M"; and the counts of how searches
end, which hold no name (equity.search_counts)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import answer_pages as pages
from equity import mcp_server, search_counts
from equity.search_index import connect
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.test_search_coverage import THREE
from tests.test_search_coverage import db as small  # noqa: F401 - a fixture

LIENS = "oh.testcounty.liens"
MANY = 600


@pytest.fixture(scope="module")
def big(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """600 debtors of one surname, each on a lien of their own."""
    who = [f"TESTOWNER {chr(65 + i // 26)}{chr(65 + i % 26)}{chr(65 + i % 7)} QUINCE"
           for i in range(MANY)]  # fmt: skip
    ids = range(MANY)
    tmp = tmp_path_factory.mktemp("big")
    write_sources(tmp / "lake", {LIENS: {
        "party": [{"party_id": f"p{i}", "raw_name": who[i]} for i in ids],
        "instrument": [{"instrument_uid": f"d{i}", "doc_type": "MECHANICS_LIEN",
                        "recorded_on": "2024-01-05"} for i in ids],
        "instrument_party": [{"instrument_uid": f"d{i}", "party_id": f"p{i}", "role": "debtor"}
                             for i in ids],
    }})  # fmt: skip
    _index(tmp / "lake", tmp / "i.duckdb").close()
    return tmp / "i.duckdb"


def ask(db: Path, tool: str, counts: Path | None = None, **args: Any) -> list[str]:
    params = {"name": tool, "arguments": args}
    reply = mcp_server.handle({"id": 1, "method": "tools/call", "params": params}, db, counts)
    assert reply is not None
    return [str(c["text"]) for c in reply["result"]["content"]]


LIENED = {"category": "mechanics_liens", "state": "OH", "limit": 500}


@pytest.mark.parametrize("form", ["full", "short"])
def test_a_big_answer_comes_whole_in_pages(big: Path, form: str) -> None:
    whole = mcp_server.call("category", LIENED, big)
    assert len(json.dumps(whole, indent=1, default=str)) > 100_000
    rows, page, last = [], 0, " Next:"
    while " Next:" in last:
        page += 1
        text, *_, last = ask(big, "category", **LIENED, form=form, page=page)
        assert len(text) <= pages.PAGE_CHARS[form]
        got = json.loads(text)  # never cut inside a record
        assert got["category"] == "mechanics_liens"  # the sheet's own fields are on every page
        first = len(rows) + 1
        rows += got["rows"]
        assert f"rows {first}-{len(rows)} of 500" in last
    assert page > 2 and f"page {page} of {page}" in last
    assert [r["ref"] for r in rows] == [r["ref"] for r in whole["rows"]]
    if form == "full":
        assert rows == json.loads(json.dumps(whole["rows"], default=str))
    assert "More than 500 match for a rule; narrow the search" in last
    assert ask(big, "category", **LIENED, page=99)[0] == (
        f"ValueError: there is no page 99: this answer has "
        f"{ask(big, 'category', **LIENED)[-1].split(' of ')[1].split(':')[0]}")  # fmt: skip


def test_later_pages_do_not_repeat_the_names_and_the_coverage(big: Path) -> None:
    assert ask(big, "category", **LIENED)[-1].startswith("Coverage: found at least 500 in")
    assert len(ask(big, "category", **LIENED, page=2)) == 2
    assert ask(big, "category", **LIENED, page=2)[1].startswith("Showing: page 2 of ")


def test_a_limit_that_left_records_out_is_said(big: Path, small: Path) -> None:  # noqa: F811
    assert "More than 25 match for a rule; ask for limit up to 500." in ask(
        big, "category", category="mechanics_liens", state="OH")[-1]  # fmt: skip
    last = ask(big, "search", name="TESTOWNER QUINCE", limit=3)[-1]
    assert "records 1-3 of 3. More than 3 match; ask for limit up to 500." in last
    for tool, args in (("search", {"name": "TESTOWNER ALPHA QUINCE", "limit": 3}),
                       ("leads", {"state": "OH", "limit": 1}),
                       ("judgments", {"state": "OH", "limit": 1, "grades": ["A", "B", "C"]}),
                       ("address", {"address": "1 ELM TEST ST", "limit": 2})):  # fmt: skip
        assert "More than" not in ask(small, tool, **args)[-1], tool  # exactly the limit match
    both = mcp_server.answer("address", {"address": "1 ELM TEST ST", "limit": 1}, small)
    assert both[1].startswith("More than 1 match") and len(both[0]["parties"]) == 1
    totals = mcp_server.call("judgments", {"state": "OH", "grades": ["A"], "with_totals": True},
                             small)  # fmt: skip
    assert set(totals) == {"totals", "rows"} and len(totals["rows"]) == 1


def test_a_list_the_search_itself_stops_is_said(
    small: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(mcp_server.STOPS, "show", {"same_name": 1})
    assert (
        "same_name stops at 1: there may be more." in ask(small, "show", ref=f"{LIENS}:alpha")[-1]
    )


@pytest.mark.parametrize("tool", THREE)
def test_every_tool_has_both_forms_and_says_what_it_shows(small: Path, tool: str) -> None:  # noqa: F811
    schema = next(t for t in mcp_server.TOOLS if t["name"] == tool)["inputSchema"]["properties"]
    assert schema["form"] == {"enum": ["full", "short"]} and "page" in schema
    args = THREE[tool][0]
    full, short = ask(small, tool, **args), ask(small, tool, **args, form="short")
    assert json.loads(full[0]) == json.loads(
        json.dumps(mcp_server.call(tool, args, small), default=str)
    )
    assert len(short[0]) <= len(full[0]) and json.loads(short[0])
    assert "Showing: page 1 of 1" in full[-1] and "Showing: page 1 of " in short[-1]
    assert ask(small, tool, **args, form="long")[0].startswith("ValueError: form is full or short")


def test_the_short_form_says_what_it_left_out_of_a_record() -> None:
    row = {"ref": "r", "none": None, "empty": [], "zero": 0, "no": False,
           "deep": {"a": 1, "b": ""}, "docs": [{"id": i, "x": None} for i in range(5)]}  # fmt: skip
    got = json.loads(pages.paged([row], "short").text)
    assert got == [{"ref": "r", "zero": 0, "no": False, "deep": {"a": 1},
                    "docs": [{"id": 0}, {"id": 1}, {"id": 2}], "docs_total": 5}]  # fmt: skip


def test_a_record_over_a_page_is_sent_whole_and_said() -> None:
    rows = [{"i": 0}, {"i": 1, "text": "x" * 60_000}, {"i": 2}]
    got = [pages.paged({"n": 1, "a": {"rows": rows}}, page=p) for p in (1, 2, 3)]
    assert [json.loads(p.text)["a"]["rows"] for p in got] == [[r] for r in rows]
    assert "a.rows 2-2 of 3" in got[1].showing and "sent whole" in got[1].showing
    assert "sent whole" not in got[0].showing + got[2].showing
    assert pages.paged(None).text == "null"
    assert pages.paged([]).showing == "Showing: page 1 of 1."


def test_counts_hold_how_searches_end_and_nothing_searched_for(
    small: Path,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    f = tmp_path / "derived" / "counts.jsonl"
    for tool, calls in THREE.items():
        for args in calls:
            ask(small, tool, f, **args)
    ask(small, "search", f, name="TESTOWNER QUINCE", page=0 + 2)  # no such page: the search ran
    ask(small, "search", f)
    ask(small, "TESTOWNER WRONG", f)
    lines = f.read_text().splitlines()
    assert {tuple(json.loads(x)) for x in lines} == {("day", "tool", "end", "reason")}
    for word in ("TESTOWNER", "QUINCE", "ELM", "43001", "39001", "alpha", LIENS, "OH"):
        assert word not in f.read_text(), word
    got = {(t, e, r): n for t, e, r, n in search_counts.summary(f)}
    assert got[("show", "not_covered", "source_not_loaded")] == 1
    assert got[("parcel", "not_covered", "county_not_loaded")] == 1
    assert got[("address", "not_covered", "zip_not_loaded")] == 1
    assert got[("category", "not_covered", "category_not_loaded")] == 1
    assert got[("leads", "not_covered", "nothing_loaded_there")] == 1
    assert got[("search", "error", "ValueError")] == got[("unknown", "error", "ValueError")] == 1
    assert got[("search", "found", "")] == got[("search", "nothing_found", "")] == 1
    assert search_counts.main(["--file", str(f), "--days", "1"]) == 0
    assert f"{len(lines)}  searches" in capsys.readouterr().out
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    assert search_counts.summary(f, tomorrow) == search_counts.summary(tmp_path / "none") == []
    search_counts.add(tmp_path, "search", "found")  # a folder: not written, and no error
    with pytest.raises(ValueError, match="unknown end"):
        search_counts.add(f, "search", "maybe")


def test_the_other_reasons(small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    f = tmp_path / "counts.jsonl"
    kinds = tmp_path / "kinds.yaml"
    kinds.write_text("restricted_kinds: [w]\nsources: {oh.testcounty.warrants: w}\n")
    monkeypatch.setenv("EQUITY_DEBT_KINDS", str(kinds))
    ask(small, "show", f, ref="oh.testcounty.warrants:w1")
    ask(small, "show", f, ref="zz.nowhere:x")
    ask(small, "household", f, ref=f"{LIENS}:alone")
    ask(small, "leads", f, state="ZZ")
    con = connect(tmp_path / "empty.duckdb")
    con.close()
    ask(tmp_path / "empty.duckdb", "judgments", f, state="OH")
    assert {r[2] for r in search_counts.summary(f)} == {
        "kept_out_of_searches", "source_not_registered", "record_has_no_zip",
        "nothing_registered_there", "table_not_built"}  # fmt: skip
