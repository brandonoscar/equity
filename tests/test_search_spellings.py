"""Search finds a name written another way, and says how (equity.name_spellings). Every made-up
case of equity.search_benchmark is one test; the names are not real."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from equity import name_spellings as ns
from equity import search_benchmark
from equity.matching.resolve import STOP
from equity.search import search
from equity.search_benchmark import CASES, Case, catalog, check


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    c = catalog(tmp_path_factory.mktemp("spell") / "i.duckdb")
    yield c
    c.close()


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.kind}:{c.query}")
def test_a_name_written_another_way_is_found_above_its_namesakes(
    con: duckdb.DuckDBPyConnection, case: Case
) -> None:
    assert check(con, case) is None


def _hit(con: duckdb.DuckDBPyConnection, query: str, name: str) -> tuple[str, float, str | None]:
    h = next(h for h in search(con, query) if h.raw_name == name)
    return h.rule, h.score, h.change


def test_each_hit_says_the_rule_and_what_it_changed(con: duckdb.DuckDBPyConnection) -> None:
    assert _hit(con, "TESTOWEN O'BRIEN", "OBRIEN TESTOWEN") == (
        "joined_word", 0.96, "O BRIEN -> OBRIEN")  # fmt: skip
    assert _hit(con, "BILL TESTSON", "TESTSON WILLIAM ALLEN") == (
        "nickname", 0.85, "BILL -> WILLIAM")  # fmt: skip
    # two changes: the least certain names it, and the second costs 0.03
    assert _hit(con, "PAT O'TESTLEY", "OTESTLEY PATRICK") == (
        "nickname", 0.87, "O TESTLEY -> OTESTLEY, PAT -> PATRICK")  # fmt: skip
    # another legal form may be another company: found, and scored low
    assert _hit(con, "TESTBOLT LLC", "TESTBOLT INC") == ("other_form", 0.8, "LLC -> INC")
    # the name as typed changes nothing
    assert _hit(con, "GRACE M TESTWOOD", "GRACE M TESTWOOD") == ("exact", 1.0, None)


def test_the_record_as_printed_must_bear_the_rule_out(tmp_path: Path) -> None:
    c = catalog(tmp_path / "p.duckdb")
    rows = ["JOHN C L TESTMAN", "TESTMAN JOHN L.L.C.", "TESTMAN JOS", "JOS\u00c9 TESTMAN"]
    c.executemany("INSERT INTO names (source_id, party_id, raw_name, name_key) VALUES "
                  "('oh.testcounty.parcels', ?, ?, name_key(?))",
                  [(n, n, n) for n in rows])  # fmt: skip
    llc = {h.raw_name: h.rule for h in search(c, "JOHN TESTMAN LLC")}
    assert llc["TESTMAN JOHN L.L.C."] == "company_form"
    assert llc.get("JOHN C L TESTMAN") != "company_form"  # initials, not a legal form
    jose = {h.raw_name: h.rule for h in search(c, "JOSE TESTMAN")}
    assert jose["JOS\u00c9 TESTMAN"] == "accent" and jose.get("TESTMAN JOS") != "accent"


def test_readings_leave_a_plain_name_alone() -> None:
    stop = frozenset(STOP)
    assert ns.readings("John Testwick", "JOHN TESTWICK", stop) == [ns.Reading(("JOHN", "TESTWICK"))]
    assert ns.readings("", "", stop) == []
    keys = {r.key for r in ns.readings("ANA DE LA CRUZ", "ANA CRUZ DE LA", stop)}
    assert keys == {"ANA CRUZ DE LA", "ANA CRUZ DELA", "ANA DE LACRUZ", "ANA DELACRUZ"}


def test_the_command_reports_each_kind(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert search_benchmark.main([]) == 0
    assert "apostrophe       4 of 4" in capsys.readouterr().out
    db = tmp_path / "b.duckdb"
    catalog(db).close()
    assert search_benchmark.main(["--db", str(db), "--real", "2"]) == 0
    got = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert len(got) == len(search_benchmark.REAL) and all(r["found"] <= r["asked"] for r in got)
    # a case that fails is named, and the command says so
    bad = Case("nickname", "BILL TESTSON", "NOBODY TESTSON")
    monkeypatch.setattr(search_benchmark, "CASES", (bad,))
    assert search_benchmark.main([]) == 1
    assert "does not find 'NOBODY TESTSON'" in capsys.readouterr().out
