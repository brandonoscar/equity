"""The claim package as a packet for counsel: a read date beside every fact, the stale-source
warning, the chain of assignments with its gaps, service of process, payoff, statutes and the
documents to order. Synthetic world only (tests/e2e/world.py)."""

from __future__ import annotations

import copy
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import claim_package as cp
from tests.e2e.test_judgments import LIENS, WORLD, _index
from tests.e2e.world import write_sources


def _fetch_log(lake: Path, sid: str, when: datetime) -> None:
    d = lake / sid / "fetch_log"
    d.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT 'f1' AS fetch_id, ?::TIMESTAMPTZ AS retrieved_at",
                [when])  # fmt: skip
    con.execute(f"COPY t TO '{d / '00000.parquet'}' (FORMAT parquet)")
    con.close()


def _world(tmp: Path, assignor: str = "c1") -> duckdb.DuckDBPyConnection:
    world = copy.deepcopy(WORLD)
    liens = world[LIENS]
    liens["party"].append({"party_id": "c2", "raw_name": "TESTOWNER BUYER LLC",
                           "address_id": "a2"})  # fmt: skip
    liens["party"].append({"party_id": "c3", "raw_name": "TESTOWNER OTHER FUND",
                           "address_id": "a2"})  # fmt: skip
    liens["instrument"].append({"instrument_uid": "a9", "doc_type": "ASSIGNMENT",
                                "recorded_on": "2025-02-01"})  # fmt: skip
    liens["instrument_party"] += [
        {"instrument_uid": "a9", "party_id": assignor, "role": "assignor"},
        {"instrument_uid": "a9", "party_id": "c2", "role": "assignee"},
    ]
    liens["instrument_ref"].append({"from_uid": "a9", "to_uid": "i1", "ref_type": "assigns"})
    write_sources(tmp / "lake", world)
    return _index(tmp / "lake", tmp / "i.duckdb")


def _package(tmp: Path, con: duckdb.DuckDBPyConnection, on: date) -> dict[str, Any]:
    p = cp.package(con, f"{LIENS}:i1", on, lake=tmp / "lake", cache=tmp / "none.json")
    assert p is not None
    return p


FACT_SECTIONS = ("## 1.", "## 2.", "## 3.", "## 4.", "## 5.", "## 7.", "## 8.",
                 "## Documents to order")  # fmt: skip


def _fact_lines(md: str) -> list[str]:
    out, on = [], False
    for line in md.splitlines():
        if line.startswith("## "):
            on = line.startswith(FACT_SECTIONS)
        elif on and re.match(r"(- |\d+\. )", line) and not line.startswith("- Gap:"):
            out.append(line)
    return out


def test_every_fact_line_has_a_ref_and_a_read_date(tmp_path: Path) -> None:
    con = _world(tmp_path)
    _fetch_log(tmp_path / "lake", LIENS, datetime(2025, 12, 20, tzinfo=UTC))
    p = _package(tmp_path, con, date(2026, 1, 15))
    md = cp.markdown(p)
    lines = _fact_lines(md)
    assert len(lines) > 20
    for line in lines:
        assert re.search(r"`[^`]+`", line), line
        assert re.search(r"\[(read |source not known)", line), line
    assert f"`{LIENS}:i1`" in md and "[read 2025-12-20]" in md
    assert "## Data dates" in md and f"| {LIENS} | 2025-12-20 | fetched |" in md
    # the net table carries the parcel's read date in its own column
    assert re.search(r"\| 39001-0001 \|.*\| read on or before \S+ \(indexed\) \|", md)


def test_a_debt_source_read_over_30_days_before_is_flagged(tmp_path: Path) -> None:
    con = _world(tmp_path)
    _fetch_log(tmp_path / "lake", LIENS, datetime(2025, 12, 1, tzinfo=UTC))
    assert _package(tmp_path, con, date(2025, 12, 31))["freshness_warnings"] == []
    p = _package(tmp_path, con, date(2026, 1, 15))
    (w,) = p["freshness_warnings"]
    assert w.startswith(f"debt source {LIENS} was last read 2025-12-01 (45 days")
    assert f"- WARNING: debt source {LIENS}" in cp.markdown(p)


def test_chain_of_assignments_names_a_gap(tmp_path: Path) -> None:
    con = _world(tmp_path)
    chain = _package(tmp_path, con, date(2026, 1, 15))["questions"]["2_who_enforces"][
        "assignment_chain"]  # fmt: skip
    assert chain["complete"] is True and chain["holder_of_record"] == ["TESTOWNER BUYER LLC"]
    assert [s["ref"] for s in chain["steps"]] == [f"{LIENS}:i1", f"{LIENS}:a9"]

    con = _world(tmp_path / "gap", assignor="c3")  # assigned by someone not of record
    p = _package(tmp_path / "gap", con, date(2026, 1, 15))
    chain = p["questions"]["2_who_enforces"]["assignment_chain"]
    (gap,) = chain["gaps"]
    assert "TESTOWNER OTHER FUND) is not the holder before it (TESTOWNER CREDIT LLC)" in gap
    assert any(s.startswith("chain of assignments:") for s in p["questions"]["6_first_step"])
    assert any(d["document"] == "any unrecorded assignment from the seller"
               for d in p["documents_to_order"])  # fmt: skip
    assert "- Gap: " in cp.markdown(p)


def test_chain_rules_without_an_index() -> None:
    a = {"ref": "s:a1", "recorded_on": date(2025, 1, 1), "assignors": [], "assignees": []}
    b = {"ref": "s:a2", "recorded_on": None, "assignors": ["X CORP"], "assignees": ["Y LLC"]}
    chain = cp.assignment_chain(None, [b, a], "s:j1")
    assert [s["ref"] for s in chain["steps"]] == ["s:j1", "s:a1", "s:a2"]
    assert [g.split(":")[0] for g in chain["gaps"]] == ["`s", "`s", "`s", "`s"]
    assert "creditor of record is not named" in chain["gaps"][0]
    assert "assignor is not named" in chain["gaps"][1]
    assert "assignee is not named" in chain["gaps"][2]
    assert "no recording date" in chain["gaps"][3]
    # names compare by sorted words: "CREDIT TESTOWNER LLC" is the same party
    ok = cp.assignment_chain(["TESTOWNER CREDIT LLC"], [
        {"ref": "s:a3", "recorded_on": date(2025, 1, 1),
         "assignors": ["CREDIT TESTOWNER LLC"], "assignees": ["Z"]}], "s:j1")  # fmt: skip
    assert ok["complete"]


def test_service_of_process_and_payoff_and_statutes(tmp_path: Path) -> None:
    assert cp.service_of_process(None)["fact"] == (
        "service of process: not checked (no docket loaded)"
    )
    case = {"ref": "s:c1", "docket": [{"entry_no": 1, "entry_date": date(2024, 1, 2),
                                       "text": "COMPLAINT FILED"}]}  # fmt: skip
    assert cp.service_of_process(case)["status"] == "not found"
    case["docket"].append({"entry_no": 2, "entry_date": date(2024, 1, 9),
                           "text": "Return of service: defendant served"})  # fmt: skip
    sop = cp.service_of_process(case)
    assert sop["status"] == "docket mentions" and sop["entries"][0]["entry_no"] == 2

    con = _world(tmp_path)
    p = _package(tmp_path, con, date(2026, 1, 15))
    net = p["questions"]["7_net"]
    assert net["payoff"]["status"] == "not calculated" and net["payoff"]["amount"] is None
    st = {x["rule"]: x for x in p["questions"]["4_what_defeats"]["statutes"]}
    assert st["enforcement and lien clock"]["file"] == "config/sol.yaml"
    assert all(not x["approved"] for k, x in st.items() if x["file"] != "config/sol.yaml")
    md = cp.markdown(p)
    assert "payoff: not calculated" in md and "| Rule | Statute | Approved |" in md
    assert "- [ ] proof of service (return of service)" in md


def test_one_printable_page_per_claim(tmp_path: Path) -> None:
    con = _world(tmp_path)
    _fetch_log(tmp_path / "lake", LIENS, datetime(2025, 11, 1, tzinfo=UTC))
    p = _package(tmp_path, con, date(2026, 1, 15))
    md = cp.write(p, tmp_path / "out")
    page = md.with_suffix(".html").read_text()
    assert page.startswith("<!DOCTYPE html>") and "@page { size: letter" in page
    rows = re.findall(r"<tr><th>(.*?)</th><td>(.*?)</td></tr>", page)
    facts = [(k, v) for k, v in rows if not k.startswith(("enforcement", "homestead exemption"))]
    assert {"Claim", "Holder the record shows", "Payoff today", "Service of process"} <= {
        k for k, _ in facts}  # fmt: skip
    for k, v in facts:  # every fact row: a ref and the date its source was last read
        assert "<code>" in v and 'class="d">read ' in v, k
    assert '<div class="warn">debt source' in page  # read 75 days before
    assert "approved: yes" in page and "Documents to order" in page
    assert "TESTOWNER BUYER LLC" in page and "<script" not in page
