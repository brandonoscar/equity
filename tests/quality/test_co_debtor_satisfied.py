"""A CountySuite judgment entered against several debtors is stored once per debtor, each with
its own disposition. When the court marks one debtor's line satisfied and prints nothing on
another line of the same judgment, that other line does not read 'unpaid': its record is
silent, the same judgment's record says it was satisfied for a co-debtor.

Planted court source (made-up rows only), like a CountySuite prothonotary:
  150 judgments entered in 2019, one per case, 30 of them satisfied in 2019: the source
  records payments from 2019, so an open judgment with nothing on it reads 'unpaid'.
  Case 'casetw' (open): tw1 and tw2 entered the same day for the same amount (one judgment,
  two debtors); tw1 satisfied, tw2 nothing. tw3, same case and day, another amount: a
  different judgment.
  Case 'casecl' (closed): cl1 satisfied, cl2 its twin with nothing.
  Case 'casevt' (open): vt1 vacated, vt2 its twin: a judgment vacated as to one debtor still
  stands against the other.
  Case 'casenn' (open): nn1 satisfied, nn2 the same day, both with no amount printed: not
  known to be the same judgment.
  Case 'casedc' (open): dc1 satisfied, dc2 the same day and amount for another creditor: not
  the same judgment either.
  Every judgment's creditor is 'cr' (claim_holder), but dc2's, which is 'cr2'.
  Every line is against its own debtor (judgment_obligor, party 'TESTOWNER <UID>').
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from equity import debt_status
from equity.matching import claim_events
from equity.quality import endings

AS_OF = dt.date(2026, 12, 30)
SRC = "xx.test.civil_judgments"
# uid, case, entered_on, principal, event (or None), case status
EXTRA = [
    ("tw1", "casetw", "2019-03-01", 2500.00, "satisfied", "open"),
    ("tw2", "casetw", "2019-03-01", 2500.00, None, "open"),
    ("tw3", "casetw", "2019-03-01", 900.00, None, "open"),
    ("cl1", "casecl", "2019-04-01", 700.00, "satisfied", "closed"),
    ("cl2", "casecl", "2019-04-01", 700.00, None, "closed"),
    ("vt1", "casevt", "2019-05-01", 1200.00, "vacated", "open"),
    ("vt2", "casevt", "2019-05-01", 1200.00, None, "open"),
    ("nn1", "casenn", "2019-06-01", None, "satisfied", "open"),
    ("nn2", "casenn", "2019-06-01", None, None, "open"),
    ("dc1", "casedc", "2019-07-01", 800.00, "satisfied", "open"),
    ("dc2", "casedc", "2019-07-01", 800.00, None, "open"),
]


def _court(lake: Path) -> None:
    con = duckdb.connect()
    tables = ("judgment", "judgment_event", "court_case", "claim_holder", "judgment_obligor",
              "party")  # fmt: skip
    for t in tables:
        (lake / SRC / t).mkdir(parents=True, exist_ok=True)
    con.execute("CREATE TABLE x (uid VARCHAR, case_uid VARCHAR, entered_on DATE, "
                "principal DECIMAL(14,2), event VARCHAR, status VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO x VALUES (?, ?, ?, ?, ?, ?)", EXTRA)
    con.execute(f"""COPY (
        SELECT 'r-j' || i AS row_id, 'j' || i AS judgment_uid, 'case' || i AS case_uid,
               DATE '2019-01-01' + INTERVAL (i) DAY AS entered_on,
               CAST(1000.00 AS DECIMAL(14,2)) AS principal, 'money' AS judgment_type,
               '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i)
        UNION ALL
        SELECT 'r-' || uid, uid, case_uid, entered_on, principal, 'money', '{SRC}', NULL
        FROM x)
        TO '{(lake / SRC / "judgment" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-e' || i AS row_id, 'j' || i AS judgment_uid, 'satisfied' AS event,
               DATE '2019-06-01' + INTERVAL (i) DAY AS event_date, NULL::DECIMAL(14,2) AS amount,
               '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(30) t(i)
        UNION ALL
        SELECT 'r-e' || uid, uid, event, DATE '2019-09-01', NULL, '{SRC}', NULL
        FROM x WHERE event IS NOT NULL)
        TO '{(lake / SRC / "judgment_event" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-c' || i AS row_id, 'case' || i AS case_uid, '{SRC}' AS source_id,
               'open' AS status, NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i)
        UNION ALL
        SELECT DISTINCT 'r-' || case_uid, case_uid, '{SRC}', status, NULL FROM x)
        TO '{(lake / SRC / "court_case" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-h' || i AS row_id, 'j' || i AS claim_uid, 'cr' AS holder_party_id,
               '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i)
        UNION ALL
        SELECT 'r-h' || uid, uid, CASE WHEN uid = 'dc2' THEN 'cr2' ELSE 'cr' END, '{SRC}', NULL
        FROM x)
        TO '{(lake / SRC / "claim_holder" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-o' || uid AS row_id, uid AS judgment_uid, 'p-' || uid AS party_id,
               'principal' AS role, '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM x)
        TO '{(lake / SRC / "judgment_obligor" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'r-p' || uid AS row_id, 'p-' || uid AS party_id,
               'TESTOWNER ' || upper(uid) AS raw_name, '{SRC}' AS source_id,
               NULL::TIMESTAMP AS superseded_at
        FROM x)
        TO '{(lake / SRC / "party" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.close()


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _court(lake)
    return lake


@pytest.fixture
def countysuite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({SRC}))


@pytest.mark.usefixtures("countysuite")
def test_a_co_debtor_satisfaction_is_a_statement_not_an_ending(lake: Path) -> None:
    con = duckdb.connect()
    claim_events.build(con, lake, [SRC])
    claim_events.endings(con)
    rows = dict(con.execute(
        "SELECT uid, ended FROM claim_event_ending WHERE uid IN ('tw2', 'cl2')"
    ).fetchall())  # fmt: skip
    assert rows == {"tw2": False, "cl2": False}
    said = con.execute(
        "SELECT uid, from_uid, event_on, origin FROM claim_event_statement "
        "WHERE reason = 'co_debtor_satisfied' ORDER BY uid"
    ).fetchall()  # fmt: skip
    assert said == [("cl2", "cl1", dt.date(2019, 9, 1), "judgment_event"),
                    ("tw2", "tw1", dt.date(2019, 9, 1), "judgment_event")]  # fmt: skip
    # never a release: the action gate's table holds no row for them
    gate = con.execute("SELECT count(*) FROM claim_event WHERE uid IN ('tw2', 'cl2')")
    assert gate.fetchone() == (0,)


@pytest.mark.usefixtures("countysuite")
def test_the_silent_line_of_a_satisfied_judgment_never_reads_unpaid(lake: Path) -> None:
    got = endings.readings(lake, SRC, AS_OF)
    assert got["tw1"] == "paid" and got["cl1"] == "paid"
    assert got["tw2"] == debt_status.CO_DEBTOR_SATISFIED
    assert got["tw2"] == "co-debtor's line satisfied, this one not stated"
    # a co-debtor's satisfaction says more than the closed flag does
    assert got["cl2"] == debt_status.CO_DEBTOR_SATISFIED


@pytest.mark.usefixtures("countysuite")
def test_other_lines_stay_as_they_were(lake: Path) -> None:
    got = endings.readings(lake, SRC, AS_OF)
    assert got["tw3"] == debt_status.UNPAID  # another amount: another judgment
    assert got["vt1"] == "vacated"
    assert got["vt2"] == debt_status.UNPAID  # vacated as to one debtor only
    assert got["nn2"] == debt_status.UNPAID  # no amount on either: not tied
    assert got["dc2"] == debt_status.UNPAID  # another creditor: another judgment
    assert got["j149"] == debt_status.UNPAID


def test_other_platforms_are_read_as_before(lake: Path) -> None:
    got = endings.readings(lake, SRC, AS_OF)
    assert got["tw2"] == debt_status.UNPAID and got["cl2"] == debt_status.UNPAID


def test_the_reading_order() -> None:
    r = debt_status.payment_reading
    assert r("open", True, co_debtor_satisfied=True) == debt_status.CO_DEBTOR_SATISFIED
    assert r("open", True, co_debtor_satisfied=True, case_closed=True) == (
        debt_status.CO_DEBTOR_SATISFIED)  # fmt: skip
    # its own record printed something: that comes first
    both = r("open", True, unread_disposition=True, co_debtor_satisfied=True)
    assert both == debt_status.DISPOSITION_NOT_READ
    assert r("paid", True, co_debtor_satisfied=True) == "paid"
