"""A judgment whose court printed a disposition the config does not map, or whose case the court
closed with no disposition on it, never reads 'unpaid'.

Planted court source (made-up rows only), like a CountySuite prothonotary:
  150 judgments entered in 2019, 30 of them satisfied in 2019 (judgment_event): the source
  records payments from 2019, so an open judgment with nothing on it reads 'unpaid'.
  Three of the open ones carry a data_issue judgment_disposition_unmapped, as the adapter writes
  for a disposition its config leaves unmapped: 'Settled', 'Released', and 'Satisfied' with no
  date. Their own record says something happened to them; none may read 'unpaid'.
  Cases: each judgment has its own case. The cases of j0..j9 (satisfied), j100 (Settled), j110
  and j111 are marked closed; j120's case was closed in an earlier read and is open now (the
  closed row is superseded). Where the platform prints the court's own closed flag
  (claim_events.closed_case_sources: CountySuite), j110 and j111 read 'case closed, payoff not
  stated'; elsewhere the flag is not read.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import duckdb
import pytest

from equity import debt_status
from equity.matching import claim_events
from equity.quality import endings

AS_OF = dt.date(2026, 12, 30)
SRC = "xx.test.civil_judgments"
UNREAD = {"j100": ("Settled", True), "j101": ("Released", True), "j102": ("Satisfied", False)}
CLOSED = ["j0", "j1", "j2", "j3", "j4", "j5", "j6", "j7", "j8", "j9", "j100", "j110", "j111"]


def _court(lake: Path) -> None:
    con = duckdb.connect()
    for t in ("judgment", "judgment_event", "data_issue", "court_case"):
        (lake / SRC / t).mkdir(parents=True, exist_ok=True)
    con.execute(f"""COPY (
        SELECT 'r-j' || i AS row_id, 'j' || i AS judgment_uid, 'case' || i AS case_uid,
               DATE '2019-01-01' + INTERVAL (i) DAY AS entered_on, 1000.00 AS principal,
               'money' AS judgment_type, '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i))
        TO '{(lake / SRC / "judgment" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-e' || i AS row_id, 'j' || i AS judgment_uid, 'satisfied' AS event,
               DATE '2019-06-01' + INTERVAL (i) DAY AS event_date, NULL::DECIMAL(14,2) AS amount,
               '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(30) t(i))
        TO '{(lake / SRC / "judgment_event" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    issues = [
        (f"r-d{uid}", "judgment_disposition_unmapped", "judgment_event",
         json.dumps({"judgment_uid": uid, "disposition": word, "dated": dated}))
        for uid, (word, dated) in UNREAD.items()
    ]  # fmt: skip
    issues.append(("r-other", "case_category_unmapped", "court_case", json.dumps({"c": "X"})))
    closed = ", ".join(f"'case{u[1:]}'" for u in CLOSED)
    con.execute(f"""COPY (
        SELECT 'r-c' || i AS row_id, 'case' || i AS case_uid, '{SRC}' AS source_id,
               CASE WHEN 'case' || i IN ({closed}) THEN 'closed' ELSE 'open' END AS status,
               NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i)
        UNION ALL SELECT 'r-c120-old', 'case120', '{SRC}', 'closed', TIMESTAMP '2025-01-01')
        TO '{(lake / SRC / "court_case" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute("CREATE TABLE d (row_id VARCHAR, issue_code VARCHAR, target_table VARCHAR, "
                "detail VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO d VALUES (?, ?, ?, ?)", issues)
    con.execute(f"""COPY (SELECT row_id, issue_code, target_table, detail::JSON AS detail,
                                 '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM d)
        TO '{(lake / SRC / "data_issue" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.close()


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _court(lake)
    return lake


@pytest.fixture
def countysuite(monkeypatch: pytest.MonkeyPatch) -> None:
    """The planted source prints the court's own closed flag, as a CountySuite court does."""
    monkeypatch.setattr(
        claim_events, "closed_case_sources", lambda: frozenset({SRC}), raising=False
    )  # on a tree without it, the tests fail, not error


@pytest.mark.usefixtures("countysuite")
def test_an_unmapped_disposition_is_a_statement_not_an_ending(lake: Path) -> None:
    con = duckdb.connect()
    claim_events.build(con, lake, [SRC])
    claim_events.endings(con)
    rows = con.execute("SELECT uid, ended, unread_dispositions, unread_words FROM "
                       "claim_event_ending WHERE uid IN ('j100', 'j101', 'j102') "
                       "ORDER BY uid").fetchall()  # fmt: skip
    assert rows == [("j100", False, 1, ["Settled"]), ("j101", False, 1, ["Released"]),
                    ("j102", False, 1, ["Satisfied"])]  # fmt: skip
    # never a release: the action gate's table holds no row for them
    gate = con.execute("SELECT count(*) FROM claim_event WHERE uid IN ('j100', 'j101', 'j102')")
    assert gate.fetchone() == (0,)
    # the other data_issue (a case category) is not a statement of any judgment
    assert con.execute("SELECT count(*) FROM claim_event_statement "
                       "WHERE origin = 'data_issue'").fetchone() == (3,)  # fmt: skip


@pytest.mark.usefixtures("countysuite")
def test_a_judgment_with_an_unread_disposition_never_reads_unpaid(lake: Path) -> None:
    m = endings.measure(lake, [SRC])[0]
    assert endings.records_payments_since(m, AS_OF) == 2019
    assert m.years["2019"].disposition_not_read == 3
    got = endings.readings(lake, SRC, AS_OF, m)
    assert len(got) == 150
    for uid in UNREAD:
        assert got[uid] == debt_status.DISPOSITION_NOT_READ == "court disposition not read"
    assert got["j0"] == "paid"
    assert got["j149"] == debt_status.UNPAID  # nothing printed on it, in a source that records


def test_other_platforms_are_read_as_before(lake: Path) -> None:
    """A source on no CountySuite platform: its data_issue and case status are not read."""
    got = endings.readings(lake, SRC, AS_OF)
    counts = {r: sum(1 for v in got.values() if v == r) for r in set(got.values())}
    assert counts == {"paid": 30, "unpaid": 120}


@pytest.mark.usefixtures("countysuite")
def test_a_judgment_in_a_case_the_court_closed_never_reads_unpaid(lake: Path) -> None:
    con = duckdb.connect()
    claim_events.build(con, lake, [SRC])
    claim_events.endings(con)
    closed = con.execute("SELECT uid FROM claim_event_ending WHERE case_closed ORDER BY uid")
    assert [r[0] for r in closed.fetchall()] == sorted(CLOSED)  # j120's closed row is old
    assert con.execute("SELECT count(*) FROM claim_event WHERE uid IN ('j110', 'j111')"
                       ).fetchone() == (0,)  # never a release  # fmt: skip
    m = endings.measure(lake, [SRC])[0]
    assert m.years["2019"].case_closed == 2
    got = endings.readings(lake, SRC, AS_OF, m)
    assert got["j110"] == got["j111"] == debt_status.CASE_CLOSED
    assert debt_status.CASE_CLOSED == "case closed, payoff not stated"
    assert got["j0"] == "paid"  # satisfied in a closed case: paid, as printed
    assert got["j100"] == debt_status.DISPOSITION_NOT_READ  # its own word comes first
    assert got["j120"] == debt_status.UNPAID  # open now
    counts = {r: sum(1 for v in got.values() if v == r) for r in set(got.values())}
    assert counts == {"paid": 30, "unpaid": 115, "court disposition not read": 3,
                      "case closed, payoff not stated": 2}  # fmt: skip


def test_closed_case_sources_are_the_countysuite_courts() -> None:
    got = claim_events.closed_case_sources()
    assert {"pa.dauphin.civil_judgments", "pa.lancaster.civil_judgments",
            "pa.lebanon.civil_judgments"} <= got  # fmt: skip
    assert all(s.startswith("pa.") for s in got)


def test_payment_reading_puts_an_unread_disposition_before_unpaid() -> None:
    assert debt_status.payment_reading("open", True, unread_disposition=True) == (
        debt_status.DISPOSITION_NOT_READ)  # fmt: skip
    assert debt_status.payment_reading("open", None, True, True) == (
        debt_status.DISPOSITION_NOT_READ)  # fmt: skip
    # a closed status stands as printed; without the flag nothing changes
    assert debt_status.payment_reading("paid", True, unread_disposition=True) == "paid"
    assert debt_status.payment_reading("open", True, case_closed=True) == (
        debt_status.CASE_CLOSED)  # fmt: skip
    assert debt_status.payment_reading("open", True, True, True, True) == (
        debt_status.DISPOSITION_NOT_READ)  # fmt: skip
    assert debt_status.payment_reading("open", True) == debt_status.UNPAID
