"""Bankruptcy facts (equity.bankruptcy_facts) on a tiny synthetic search index."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.bankruptcy_facts import FACTS, courts, facts_for, store, sync_courts
from equity.search_index import connect

CL = "us.courtlistener.bankruptcy_dockets"
RSS = "us.ohnb.rss"
LIENS = "oh.testcounty.liens"
CIVIL = "oh.testcounty.civil"
SOS = "oh.sos.business"
ROLL = "oh.testcounty.parcels"


def _name(con: duckdb.DuckDBPyConnection, src: str, pid: str, raw: str, kind: str) -> None:
    con.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key, "
                "name_flag) VALUES (?, ?, ?, ?, name_key(?), name_flag(?))",
                [src, pid, raw, kind, raw, raw])  # fmt: skip


def _case(con: duckdb.DuckDBPyConnection, src: str, uid: str, court: str, filed: str | None,
          debtors: list[tuple[str, str, str]], ctype: str = "bk") -> None:  # fmt: skip
    con.execute("INSERT INTO cases (source_id, case_uid, court_id, case_type, filed_on) "
                "VALUES (?, ?, ?, ?, ?)", [src, uid, court, ctype, filed])  # fmt: skip
    for pid, raw, role in debtors:
        kind = "org" if raw.endswith(("LLC", "INC")) else "unknown"
        _name(con, src, pid, raw, kind)
        con.execute("INSERT INTO case_parties VALUES (?, ?, ?, ?)", [src, uid, pid, role])


@pytest.fixture
def idx(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    con = connect(tmp_path / "bk.duckdb")
    for sid, st in (
        (CL, "US"),
        (RSS, "OH"),
        (LIENS, "OH"),
        (CIVIL, "OH"),
        (SOS, "OH"),
        (ROLL, "OH"),
    ):
        con.execute("INSERT INTO sources VALUES (?, ?, '1', now(), '{}')", [sid, st])
    alpha = "TESTOWNER ALPHA"
    # Three filings by one name in Ohio's bankruptcy courts, one of them joint; a fourth on
    # the same day as the second; a fifth in Florida (another state: not counted).
    _case(con, CL, "ohnb:0:20-bk-00001", "ohnb", "2020-01-10", [("c1", alpha, "debtor")])
    _case(con, CL, "ohnb:0:23-bk-00002", "ohnb", "2023-03-01", [("c2", alpha, "debtor")])
    _case(
        con,
        RSS,
        "ohnb:0:23-bk-00002",
        "ohnb",
        None,
        [("r2", alpha, "debtor"), ("t2", "TESTTRUSTEE GAMMA", "trustee")],
    )
    con.execute("INSERT INTO bankruptcies (source_id, case_uid, chapter, petition_on) "
                "VALUES (?, 'ohnb:0:23-bk-00002', '13', DATE '2023-02-27')", [RSS])  # fmt: skip
    _case(
        con,
        CL,
        "ohsb:2:23-bk-00004",
        "ohsb",
        "2023-02-27",
        [("c4", f"{alpha} and TESTOWNER BETA", "debtor")],
    )
    _case(
        con,
        CL,
        "ohsb:2:23-bk-00005",
        "ohsb",
        "2023-02-27",
        [("c5a", alpha, "debtor"), ("c5b", "TESTOWNER BETA", "debtor")],
    )
    _case(con, CL, "ohsb:2:25-bk-00006", "ohsb", None, [("c6", alpha, "debtor")])  # no date
    con.execute("INSERT INTO bankruptcy_events VALUES (?, 'ohsb:2:25-bk-00006', 'petition', "
                "DATE '2025-06-02', NULL)", [RSS])  # fmt: skip
    _case(con, CL, "flmb:6:24-bk-00007", "flmb", "2024-01-05", [("f7", alpha, "debtor")])
    _case(con, CL, "ohnb:0:21-bk-00008", "ohnb", "2021-04-01", [("c8", "TESTOWNER", "debtor")])
    _case(
        con,
        CL,
        "ohnb:0:22-bk-00009",
        "ohnb",
        "2022-05-01",
        [("c9", "TESTHOLDER CAPITAL LLC", "debtor")],
    )
    # A judgment lien held by that company, and a judgment case whose plaintiff has ALPHA's
    # name; the lien's debtor is a company whose registry officer has ALPHA's name.
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                "VALUES (?, 'i1', 'JUDGMENT_LIEN', DATE '2021-01-05')", [LIENS])  # fmt: skip
    _name(con, LIENS, "h1", "TestHolder Capital, L.L.C.", "org")
    _name(con, LIENS, "d1", "TESTDEBTOR WIDGETS INC", "org")
    con.execute("INSERT INTO instrument_parties VALUES (?, 'i1', 'h1', 'creditor'), "
                "(?, 'i1', 'd1', 'debtor')", [LIENS, LIENS])  # fmt: skip
    _case(
        con,
        CIVIL,
        "ohx:cv-1",
        "ohcp",
        "2019-01-01",
        [("p1", alpha, "plaintiff"), ("p2", "TESTOWNER DELTA", "defendant")],
        ctype="cv",
    )
    con.execute("INSERT INTO judgments (source_id, case_uid, entered_on) "
                "VALUES (?, 'ohx:cv-1', DATE '2019-06-01')", [CIVIL])  # fmt: skip
    con.execute("INSERT INTO businesses (source_id, sos_id, name) "
                "VALUES (?, 'B1', 'TestDebtor Widgets, Inc.')", [SOS])  # fmt: skip
    _name(con, SOS, "m1", alpha, "unknown")
    con.execute("INSERT INTO business_roles VALUES (?, 'B1', 'm1', 'officer', 'President')",
                [SOS])  # fmt: skip
    # Owners of record: ALPHA with DELTA on P1; ALPHA alone on P2 (listed twice, one name);
    # DELTA and EPSILON on P3 (neither has a bankruptcy).
    for pid, raw, parcel in (("w1", alpha, "39001-P1"), ("w2", "TESTOWNER DELTA", "39001-P1"),
                             ("w3", alpha, "39001-P2"), ("w4", "ALPHA TESTOWNER", "39001-P2"),
                             ("w5", "TESTOWNER DELTA", "39001-P3"),
                             ("w6", "TESTOWNER EPSILON", "39001-P3")):  # fmt: skip
        _name(con, ROLL, pid, raw, "unknown")
        con.execute("INSERT INTO owners VALUES (?, ?, ?, DATE '2026-01-01')", [ROLL, pid, parcel])
    return con


@pytest.fixture
def built(idx: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    store(idx)
    return idx


def _facts(con: duckdb.DuckDBPyConnection, fact: str) -> list[dict[str, Any]]:
    cur = con.execute("SELECT * FROM bankruptcy_facts WHERE state = 'OH' AND fact = ? "
                      "ORDER BY subject_id, related_id", [fact])  # fmt: skip
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def test_courts_come_from_the_courts_config(tmp_path: Path) -> None:
    (tmp_path / "courts.yaml").write_text("courts:\n  OH: [ohnd, ohnb, OHSB]\n  WV: [wvnb]\n")
    assert courts(tmp_path) == [("ohnb", "OH"), ("ohsb", "OH"), ("wvnb", "WV")]
    con = duckdb.connect()
    assert sync_courts(con, tmp_path) == 3
    assert sync_courts(con, tmp_path) == 3  # refilled, not appended
    assert con.execute("SELECT count(*) FROM bankruptcy_courts").fetchone() == (3,)


def test_prior_filings_count_earlier_cases_of_the_same_name_in_the_state(
    built: duckdb.DuckDBPyConnection,
) -> None:
    rows = _facts(built, "prior_bankruptcy_filings")
    got = {(r["subject_id"], r["value_num"], r["rule_id"])
           for r in rows if r["match_key"] == "ALPHA TESTOWNER"}  # fmt: skip
    rule = "bankruptcy_facts.prior_bankruptcy_filings.person_name"
    # 20-1 first; 23-2 (petition entry 2023-02-27, earlier than its docket's 2023-03-01) and
    # 23-5 on the same day: one earlier each; 25-6 (petition event only): three earlier. The
    # joint caption "ALPHA and BETA" was not split in this index, so 23-4 is not ALPHA's.
    assert got == {("ohnb:0:23-bk-00002", 1.0, rule), ("ohsb:2:23-bk-00005", 1.0, rule),
                   ("ohsb:2:25-bk-00006", 3.0, rule)}  # fmt: skip
    beta = [
        r for r in _facts(built, "prior_bankruptcy_filings") if r["match_key"] != "ALPHA TESTOWNER"
    ]
    assert beta == []  # BETA files once by itself; a one-word name takes part in no rule
    one = next(r for r in _facts(built, "prior_bankruptcy_filings")
               if r["subject_id"] == "ohnb:0:23-bk-00002")  # fmt: skip
    assert one["related_kind"] == "party" and one["related_id"] in {f"{CL}:c2", f"{RSS}:r2"}
    assert one["case_filed_on"] == date(2023, 2, 27)
    assert one["as_of"] == date(2025, 6, 2)  # the state's latest filing
    assert f"{CL}:ohnb:0:20-bk-00001" in one["citations"]


def test_days_since_the_latest_earlier_filing(built: duckdb.DuckDBPyConnection) -> None:
    got = {(r["subject_id"], r["related_id"], r["value_num"])
           for r in _facts(built, "days_since_prior_bankruptcy_filing")}  # fmt: skip
    assert got == {
        ("ohnb:0:23-bk-00002", "ohnb:0:20-bk-00001", 1144.0),
        ("ohsb:2:23-bk-00005", "ohnb:0:20-bk-00001", 1144.0),
        # two cases filed 2023-02-27: the first case_uid is the one cited
        ("ohsb:2:25-bk-00006", "ohnb:0:23-bk-00002", 826.0),
    }


def test_trustee_as_printed(built: duckdb.DuckDBPyConnection) -> None:
    got = [(r["subject_id"], r["related_id"], r["value_text"])
           for r in _facts(built, "bankruptcy_trustee")]  # fmt: skip
    assert got == [("ohnb:0:23-bk-00002", f"{RSS}:t2", "TESTTRUSTEE GAMMA")]


def test_holder_in_bankruptcy_by_org_and_person_name(built: duckdb.DuckDBPyConnection) -> None:
    got = {(r["subject_kind"], r["subject_id"], r["related_id"], r["rule_id"], r["value_bool"])
           for r in _facts(built, "holder_in_bankruptcy")}  # fmt: skip
    org = "bankruptcy_facts.holder_in_bankruptcy.org_name"
    person = "bankruptcy_facts.holder_in_bankruptcy.person_name"
    alpha_cases = {"ohnb:0:20-bk-00001", "ohnb:0:23-bk-00002", "ohsb:2:23-bk-00005",
                   "ohsb:2:25-bk-00006"}  # fmt: skip
    assert got == {("instrument", f"{LIENS}:i1", "ohnb:0:22-bk-00009", org, True)} | {
        ("case", "ohx:cv-1", uid, person, True) for uid in alpha_cases
    }
    lien = next(
        r for r in _facts(built, "holder_in_bankruptcy") if r["subject_kind"] == "instrument"
    )
    assert lien["citations"][:2] == [f"{LIENS}:i1", f"{LIENS}:h1"]
    assert lien["case_filed_on"] == date(2022, 5, 1)


def test_company_officer_in_bankruptcy(built: duckdb.DuckDBPyConnection) -> None:
    rows = _facts(built, "company_officer_in_bankruptcy")
    assert {r["subject_id"] for r in rows} == {f"{LIENS}:d1"}
    alpha = {"ohnb:0:20-bk-00001", "ohnb:0:23-bk-00002", "ohsb:2:23-bk-00005",
             "ohsb:2:25-bk-00006"}  # fmt: skip
    assert {r["related_id"] for r in rows} == alpha
    assert {r["value_text"] for r in rows} == {"officer: President"}
    assert rows[0]["citations"][:3] == [f"{LIENS}:d1", f"{SOS}:business:B1", f"{SOS}:m1"]


def test_every_fact_is_named_and_carries_one_value(built: duckdb.DuckDBPyConnection) -> None:
    rows = built.execute(
        "SELECT fact, (value_num IS NOT NULL)::INT + (value_bool IS NOT NULL)::INT"
        " + (value_date IS NOT NULL)::INT + (value_text IS NOT NULL)::INT, "
        "len(citations) FROM bankruptcy_facts WHERE state = 'OH'"
    ).fetchall()
    assert {f for f, _, _ in rows} == set(FACTS)
    assert all(n == 1 and c >= 1 for _, n, c in rows)
    # ALPHA's one Florida case: no earlier Florida filing, so no Florida facts
    assert built.execute(
        "SELECT count(*) FROM bankruptcy_facts WHERE state <> 'OH'"
    ).fetchone() == (0,)


def test_stored_by_compact_and_read_by_id(idx: duckdb.DuckDBPyConnection) -> None:
    assert facts_for(idx, ["ohx:cv-1"]) is None  # not stored yet
    n = store(idx)
    assert n > 0 and store(idx) == n  # rebuilt, not appended
    assert idx.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name LIKE '_bkf%'"
                       ).fetchone() == (0,)  # fmt: skip
    got = facts_for(idx, ["ohnb:0:22-bk-00009"])
    assert got is not None and [r["fact"] for r in got] == ["holder_in_bankruptcy"]
    assert {r["state"] for r in facts_for(idx, [f"{LIENS}:d1"]) or []} == {"OH"}


def test_dossier_lists_the_facts_of_the_record_its_cases_and_documents(
    idx: duckdb.DuckDBPyConnection,
) -> None:
    from equity.search import show

    store(idx)
    debtor = show(idx, f"{LIENS}:d1")  # the company: its officer's cases, its lien's holder
    assert debtor is not None
    assert {f["fact"] for f in debtor.bankruptcy_facts} == {
        "company_officer_in_bankruptcy", "holder_in_bankruptcy"}  # fmt: skip
    owed = show(idx, f"{CIVIL}:p2")  # the defendant of a case whose plaintiff has the name
    assert owed is not None
    assert {(f["fact"], f["subject_id"]) for f in owed.bankruptcy_facts} == {
        ("holder_in_bankruptcy", "ohx:cv-1")}  # fmt: skip


def test_co_owner_in_bankruptcy_needs_another_owner_by_name(
    built: duckdb.DuckDBPyConnection,
) -> None:
    rows = _facts(built, "co_owner_in_bankruptcy")
    alpha = {"ohnb:0:20-bk-00001", "ohnb:0:23-bk-00002", "ohsb:2:23-bk-00005",
             "ohsb:2:25-bk-00006"}  # fmt: skip
    # P1 only: P2's two records print one name (one owner), P3's owners have no case
    assert {(r["subject_kind"], r["subject_id"]) for r in rows} == {("parcel", "39001-P1")}
    assert {r["related_id"] for r in rows} == alpha
    one = next(r for r in rows if r["related_id"] == "ohnb:0:20-bk-00001")
    assert one["rule_id"] == "bankruptcy_facts.co_owner_in_bankruptcy.person_name"
    assert one["value_text"] == "TESTOWNER ALPHA" and one["match_key"] == "ALPHA TESTOWNER"
    assert one["citations"] == [f"{ROLL}:w1", f"{ROLL}:w2", f"{CL}:c1",
                                f"{CL}:ohnb:0:20-bk-00001"]  # fmt: skip
    assert one["case_filed_on"] == date(2020, 1, 10)
    got = facts_for(built, ["39001-P1"])
    assert got is not None and {r["fact"] for r in got} == {"co_owner_in_bankruptcy"}


def test_state_by_state_build_equals_one_national_pass(idx: duckdb.DuckDBPyConnection) -> None:
    from equity.bankruptcy_facts import _steps

    sync_courts(idx)
    assert idx.execute("SELECT count(DISTINCT state) FROM bankruptcy_courts").fetchone()[0] > 1  # type: ignore[index]
    for sql in _steps():  # the national pass, all in one
        idx.execute(sql)
    one = idx.execute("SELECT * FROM _bkf_facts ORDER BY ALL").fetchall()
    store(idx)
    assert one and idx.execute("SELECT * FROM bankruptcy_facts ORDER BY ALL").fetchall() == one
