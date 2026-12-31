"""The fast accuracy set, on every pull request: one synthetic world (tests/accuracy/world.py)
indexed like the real one, each case answered by the audit's own code (audit_software.answer)
and checked three ways:

- per case, against its locked outcome and misses (no silent change, better or worse);
- per kind, against the floors in config/accuracy_floors.yaml (right / knowable);
- the floors themselves, against main's copy when git has it (a floor may rise, never fall).

test_a_broken_rule_fails_the_floors breaks one rule on purpose and shows the floors catch it.
"""

from __future__ import annotations

import copy
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

import equity.opportunities
from equity import audit, audit_software, forensic, title_report
from equity.search_index import (
    FileSource,
    build,
    compact,
    connect,
    index_matcher,
    index_supplements,
)
from tests.accuracy import world
from tests.e2e.world import write_sources

CASES = world.build()[1]


def _index(lake: Path, db: Path) -> duckdb.DuckDBPyConnection:
    con = connect(db)
    src = FileSource(lake)
    build(con, src, workers=1, log=lambda _m: None)
    index_matcher(con, src, log=lambda _m: None)
    index_supplements(con, src, log=lambda _m: None)
    compact(con)
    return con


def answer_all(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Every case answered as the nightly run answers it (audit_software.run leaves out the
    same two whole-table reads, which no case compares)."""
    out = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(equity.opportunities, "parcel_categories", audit_software._no_categories)
        mp.setattr(title_report, "_holder_judgments", audit_software._no_categories)
        reads = audit_software.Reads(con)
        for c in CASES:
            c = copy.deepcopy(c)
            assert audit_software.answer(con, c, reads), c["id"]
            out.append(c)
    return out


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    tmp = tmp_path_factory.mktemp("accuracy")
    w, _ = world.build()
    write_sources(tmp / "lake", w.sources)
    c = _index(tmp / "lake", tmp / "index.duckdb")
    yield c
    c.close()


@pytest.fixture(scope="module")
def answered(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in answer_all(con)}


def test_every_known_cause_and_kind_has_a_case() -> None:
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) >= 60
    kinds = {c["kind"] for c in CASES}
    assert {"title", "mortgage", "lien_order", "tax_sale", "judgment", "identity",
            "bankruptcy", "coverage"} <= kinds  # fmt: skip
    outcomes = {c["want"]["outcome"] for c in CASES}
    assert outcomes == set(audit.RESULTS)  # all five results are exercised


@pytest.mark.parametrize("cid", [c["id"] for c in CASES])
def test_case_is_locked(answered: dict[str, dict[str, Any]], cid: str) -> None:
    c = answered[cid]
    got = {"outcome": c["result"]["outcome"],
           "misses": sorted(cause for _tag, cause in audit.case_misses(c["result"]))}  # fmt: skip
    want = {"outcome": c["want"]["outcome"], "misses": sorted(c["want"]["misses"])}
    better = want["outcome"] != "match" and got["outcome"] == "match"
    assert got == want, f"{cid} ({c['cause']}): " + (
        "now right: update `want` in tests/accuracy/world.py and raise the floor in "
        "config/accuracy_floors.yaml"
        if better
        else "changed"
    )


def _floors() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(audit.FLOORS.read_text(encoding="utf-8"))
    return data


def test_each_kind_meets_its_floor(answered: dict[str, dict[str, Any]]) -> None:
    scores = audit.score({"cases": list(answered.values())})
    assert audit.below_floors(scores, _floors()["fast"]) == []


def test_floors_never_fall() -> None:
    """Against main's copy, when this checkout has main (CI's shallow checkout does not)."""
    root = audit.FLOORS.parents[1]

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], capture_output=True, text=True,  # noqa: S603,S607
                              cwd=root, check=False)  # fmt: skip

    for ref in ("origin/main", "main"):
        if git("rev-parse", "--verify", "--quiet", ref).returncode == 0:
            shown = git("show", f"{ref}:config/accuracy_floors.yaml")
            before = yaml.safe_load(shown.stdout) if shown.returncode == 0 else {}
            assert audit.floors_fallen(_floors(), before or {}) == []
            return
    pytest.skip("no main branch in this checkout to compare the floors with")


def test_floors_fallen_and_below_floors_report_kinds_only() -> None:
    assert audit.floors_fallen({"fast": {"title": 0.5}}, {"fast": {"title": 0.6}}) == [
        "fast.title: 0.6 -> 0.5"
    ]
    assert audit.floors_fallen({"fast": {}}, {"fast": {"title": 0.6}}) == [
        "fast.title: 0.6 -> None"
    ]
    assert audit.floors_fallen({"fast": {"title": 0.7}}, {"fast": {"title": 0.6}}) == []
    scores = {"kinds": {"title": {"match": 1, "miss": 1}}}
    assert audit.below_floors(scores, {"title": 0.6, "mortgage": 0.1}) == [
        "mortgage: none knowable < floor 0.100",
        "title: 0.500 < floor 0.600",
    ]


def test_a_broken_rule_fails_the_floors(con: duckdb.DuckDBPyConnection) -> None:
    """Break one rule on purpose (no release is read: every mortgage open) and the floors fail."""
    real = forensic.priority_stack

    def no_releases(*a: Any, **k: Any) -> dict[str, Any]:
        stack = real(*a, **k)
        for e in stack.get("encumbrances") or []:
            e["released"], e["release_status"] = False, "no_release_linked"
        return stack

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(forensic, "priority_stack", no_releases)
        mp.setattr(title_report, "priority_stack", no_releases)
        broken = audit.score({"cases": answer_all(con)})
    assert any(line.startswith(("mortgage", "title")) for line in
               audit.below_floors(broken, _floors()["fast"]))  # fmt: skip


def test_a_slice_answers_every_case_as_the_index_does(
    con: duckdb.DuckDBPyConnection, answered: dict[str, dict[str, Any]], tmp_path: Path
) -> None:
    """The nightly run reads a private slice of the index holding only the rows its cases
    touch (audit_software.write_slice): every case must get the same answer from it."""
    counts = audit_software.write_slice(con, CASES, tmp_path / "slice.duckdb", log=lambda _m: 0)
    total = con.execute("SELECT sum(estimated_size) FROM duckdb_tables()").fetchone()
    assert 0 < sum(counts.values()) <= int(total[0] if total else 0)
    sl = connect(tmp_path / "slice.duckdb", read_only=True)
    try:
        got = {c["id"]: c for c in answer_all(sl)}
    finally:
        sl.close()
    for cid, c in answered.items():
        assert got[cid]["result"] == c["result"], cid


def test_views_are_copied_whatever_order_the_catalog_lists_them_in() -> None:
    views = ["CREATE VIEW a AS SELECT * FROM b", "CREATE VIEW b AS SELECT * FROM c",
             "CREATE VIEW c AS SELECT 1 AS x"]  # fmt: skip
    con = duckdb.connect()
    audit_software._create_views(con, views)
    assert con.execute("SELECT x FROM a").fetchall() == [(1,)]
    with pytest.raises(duckdb.CatalogException, match="missing"):
        audit_software._create_views(con, ["CREATE VIEW d AS SELECT * FROM missing"])


def test_counts_report_names_no_case() -> None:
    cases = [{"id": f"case-{i}", "kind": "title",
              "result": {"outcome": "miss", "misses": [
                  {"tag": "missing_data", "cause": "PHL: latest deed not in chain (DEED 12)"}]}}
             for i in range(40)]  # fmt: skip
    rep = audit_software.counts_report(cases)
    held = sum(audit_software.holdout(c["id"]) for c in cases)
    assert 0 < held < 40 and f"held-out cases: {held} of 40" in rep
    assert "case-" not in rep and "12" not in rep
    assert "PHL: latest deed not in chain (...)" in rep
