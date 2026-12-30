"""200 questions a person would ask, put to the search tools over the made-up town (town.py), as
a session puts them: through the MCP call, page by page. The answers in questions/*.yaml are
worked out by hand from town.py. Every answer must be true, whole and small enough to read.

    - ask: What does LEO NASH own?          # the question
      tool: show
      args: {ref: 'oh.testcounty.parcels:leo'}
      has: {parcels.0.parcel_uid: 39001-11} # a field, by dotted path (a list index is a number;
                                            #   [key=value] is the one record with that value)
      lists: {'parcels.parcel_uid': [39001-11, 39001-12, 39001-13]}   # that field of every
                                            #   record of a list, whole, in any order
      order: {...}                          # the same, in this order
      count: {'.': 3}                       # how many records a list holds; '.' is the answer
      says: [found 3]                       # words in the texts around the answer
      never: [RAY TODD]                     # words that must be nowhere in it
      fails: no such parcel                 # the answer is an error that says this
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import mcp_server
from equity.answer_pages import PAGE_CHARS
from equity.court_judgments import store_court_judgments
from tests.e2e.test_scenarios import _index, _same
from tests.e2e.town import town
from tests.e2e.world import write_sources

FILES = sorted((Path(__file__).parent / "questions").glob("*.yaml"))
QUESTIONS = [(f.stem, i, q) for f in FILES for i, q in enumerate(yaml.safe_load(f.read_text()))]
KEYS = {"ask", "tool", "args", "has", "lists", "order", "count", "says", "never", "fails", "why"}
AROUND = 4_000  # the texts beside the answer: related names, coverage, what is shown


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("town")
    write_sources(tmp / "lake", town())
    con = _index(tmp / "lake", tmp / "i.duckdb")
    store_court_judgments(con)
    con.close()
    return tmp / "i.duckdb"


def _join(a: Any, b: Any) -> Any:
    """Two pages of one answer as one: the lists run on, every other field is the same."""
    if isinstance(a, list):
        return a + b
    if isinstance(a, dict):
        return {k: _join(v, b[k]) for k, v in a.items()}
    return a


def put(db: Path, tool: str, args: dict[str, Any]) -> tuple[Any, str, bool]:
    """The whole answer (its pages joined), the texts around it, and whether it is an error."""
    form = str(args.get("form") or "full")
    answer: Any = None
    around: list[str] = []
    page = 1
    while True:
        got = mcp_server.tool_call(tool, args | {"page": page}, db)
        first, *rest = [str(c["text"]) for c in got["content"]]
        if got["isError"]:
            return None, "\n".join([first, *rest]), True
        assert len(first) <= PAGE_CHARS[form], f"page {page} is {len(first)} characters"
        assert sum(map(len, rest)) <= AROUND, f"{sum(map(len, rest))} characters around it"
        around += rest
        answer = json.loads(first) if page == 1 else _join(answer, json.loads(first))
        if f"Next: page={page + 1}" not in rest[-1]:
            return answer, "\n".join(around), False
        page += 1


def at(value: Any, path: str) -> Any:
    """The value at a dotted path; `[key=value]` picks the one record with that value."""
    for part in re.findall(r"\[[^\]]+\]|[^.\[]+", path):
        if part.startswith("["):
            key, _, want = part[1:-1].partition("=")
            found = [r for r in value or [] if str(r.get(key)) == want]
            if len(found) != 1:
                return f"<{len(found)} records with {key}={want}>"
            value = found[0]
        elif isinstance(value, dict):
            value = value.get(part, f"<no field {part}>")
        elif isinstance(value, list) and part.isdigit():
            value = value[int(part)] if int(part) < len(value) else f"<only {len(value)}>"
        else:
            return f"<nothing at {part}>"
    return value


def column(value: Any, path: str) -> list[Any]:
    """One field of every record of a list: 'parcels.parcel_uid', or 'ref' of an answer that is
    itself a list."""
    where, _, field = path.rpartition(".")
    rows = at(value, where) if where else value
    assert isinstance(rows, list), f"{where or 'the answer'} is no list: {rows!r}"
    return [r.get(field) for r in rows]


def wrong(db: Path, q: dict[str, Any]) -> list[str]:
    """What is wrong with the answer to one question."""
    answer, around, failed = put(db, q["tool"], q.get("args", {}))
    if "fails" in q or failed:
        ok = failed and "fails" in q and q["fails"].lower() in around.lower()
        return [] if ok else [f"error={failed}: {around[:300]!r}, want {q.get('fails')!r}"]
    bad = [f"{p}: {at(answer, p)!r}, want {w!r}" for p, w in q.get("has", {}).items()
           if not _same(at(answer, p), w)]  # fmt: skip
    for p, w in q.get("lists", {}).items():
        got = column(answer, p)
        if sorted(map(str, got)) != sorted(map(str, w)):
            bad.append(f"{p}: {got}, want {w} in any order")
    bad += [f"{p}: {column(answer, p)}, want {w} in order" for p, w in q.get("order", {}).items()
            if not _same(column(answer, p), w)]  # fmt: skip
    for p, w in q.get("count", {}).items():
        rows = answer if p == "." else at(answer, p)
        if not isinstance(rows, list) or len(rows) != w:
            bad.append(f"{p}: {len(rows) if isinstance(rows, list) else rows!r}, want {w} records")
    whole = json.dumps(answer, default=str) + around
    bad += [f"does not say {w!r}: {around!r}" for w in q.get("says", []) if w not in around]
    bad += [f"must not say {w!r}" for w in q.get("never", []) if w in whole]
    return bad


@pytest.mark.parametrize("q", [pytest.param(q, id=f"{f}-{i:02}") for f, i, q in QUESTIONS])
def test_question(db: Path, q: dict[str, Any]) -> None:
    assert not (q.keys() - KEYS), f"unknown keys {q.keys() - KEYS}"
    assert q.keys() & {"has", "lists", "order", "count", "says", "fails"}, "asks for nothing"
    assert wrong(db, q) == [], q["ask"]


def test_every_tool_is_asked_and_no_question_twice() -> None:
    assert len(QUESTIONS) >= 200
    assert {q["tool"] for _, _, q in QUESTIONS} == {t["name"] for t in mcp_server.TOOLS}
    asked = [json.dumps([q["tool"], q.get("args", {})], sort_keys=True) for _, _, q in QUESTIONS]
    assert len(asked) == len(set(asked))


def test_a_wrong_answer_is_caught(db: Path) -> None:
    """The check itself can fail: one truth, and each way of getting it wrong."""
    q: dict[str, Any] = {"tool": "show", "args": {"ref": "oh.testcounty.parcels:leo"}}
    parcels = ["39001-11", "39001-12", "39001-13"]
    assert wrong(db, q | {"lists": {"parcels.parcel_uid": parcels}}) == []
    for bad in ({"lists": {"parcels.parcel_uid": parcels[:2]}}, {"count": {"parcels": 2}},
                {"order": {"parcels.parcel_uid": parcels[::-1]}}, {"says": ["found 9"]},
                {"has": {"parcels[parcel_uid=39001-11].no_such": 1}}, {"fails": "no such"},
                {"never": ["39001-12"]}):  # fmt: skip
        assert wrong(db, q | bad) != [], bad
