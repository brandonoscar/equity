"""The claim package reads a court's own ending the way the platform does, so its payoff and
claims.payoffs agree on what counts as paid (equity.matching.payoffs.court_ending, read by
equity.claim_package.payoff). A judgment whose court printed a disposition the config does not
map ('Settled', 'Released', an undated 'Satisfied'), or whose case the court closed with no
disposition on it, gets no payoff figure: its own record says something happened to it.

Planted court source (made-up rows only), like a CountySuite prothonotary:
  j0   satisfied in 2019 (a judgment_event): the source records payments, so an open judgment
       with nothing on it would read as owed. Its case is closed.
  j100 open, a data_issue judgment_disposition_unmapped 'Settled'. Its case is open.
  j110 open, nothing printed; its case is marked closed.
  j149 open, nothing printed, case open: the record states no ending.
  j200 open, both an unmapped 'Settled' disposition and a closed case: the disposition wins.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity import claim_package as cp
from equity import debt_status
from equity.matching import claim_events, payoffs

SRC = "xx.test.civil_judgments"
# (uid, satisfied_event?, unmapped disposition?, case closed?)
ROWS = [
    ("j0", True, None, True),
    ("j100", False, "Settled", False),
    ("j110", False, None, True),
    ("j149", False, None, False),
    ("j200", False, "Settled", True),
]


def _court(lake: Path) -> None:
    con = duckdb.connect()
    for t in ("judgment", "judgment_event", "data_issue", "court_case"):
        (lake / SRC / t).mkdir(parents=True, exist_ok=True)

    def write(table: str, select: str) -> None:
        con.execute(
            f"COPY ({select}) TO '{(lake / SRC / table / 'p.parquet').as_posix()}' (FORMAT PARQUET)"
        )

    uids = ", ".join(f"('{u}')" for u, *_ in ROWS)
    write(
        "judgment",
        f"SELECT 'r-' || uid AS row_id, uid AS judgment_uid, 'case' || uid AS case_uid, "
        f"DATE '2019-01-01' AS entered_on, 1000.00 AS principal, 'money' AS judgment_type, "
        f"'{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM (VALUES {uids}) t(uid)",
    )
    sat = ", ".join(f"('{u}')" for u, s, *_ in ROWS if s)
    write(
        "judgment_event",
        f"SELECT 'e-' || uid AS row_id, uid AS judgment_uid, 'satisfied' AS event, "
        f"DATE '2019-06-01' AS event_date, NULL::DECIMAL(14,2) AS amount, '{SRC}' AS source_id,"
        f" NULL::TIMESTAMP AS superseded_at FROM (VALUES {sat}) t(uid)",
    )
    dispo = ", ".join(f"('{u}', '{d}')" for u, _, d, _ in ROWS if d)
    write(
        "data_issue",
        "SELECT 'd-' || uid AS row_id, 'judgment_disposition_unmapped' AS issue_code, "
        "'judgment_event' AS target_table, "
        "json_object('judgment_uid', uid, 'disposition', word) AS detail, "
        f"'{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at "
        f"FROM (VALUES {dispo}) t(uid, word)",
    )
    closed = ", ".join(f"('{u}')" for u, _, _, c in ROWS if c)
    write(
        "court_case",
        "SELECT 'c-' || uid AS row_id, 'case' || uid AS case_uid, 'closed' AS status, "
        f"'{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM (VALUES {closed}) t(uid)",
    )
    con.close()


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    out = tmp_path / "lake"
    _court(out)
    return out


@pytest.fixture
def countysuite(monkeypatch: pytest.MonkeyPatch) -> None:
    """The planted source prints the court's own closed flag, as a CountySuite court does."""
    monkeypatch.setattr(claim_events, "closed_case_sources",
                        lambda config_dir=None: frozenset({SRC}), raising=False)  # fmt: skip


@pytest.mark.usefixtures("countysuite")
def test_court_ending_reads_each_kind(lake: Path) -> None:
    ce = payoffs.court_ending
    assert ce(lake, SRC, ["j100"]) == debt_status.DISPOSITION_NOT_READ
    assert debt_status.DISPOSITION_NOT_READ == "court disposition not read"
    assert ce(lake, SRC, ["j110"]) == debt_status.CASE_CLOSED == "case closed, payoff not stated"
    # a judgment the court marks satisfied has ended: its ending is read from the event, not here
    assert ce(lake, SRC, ["j0"]) is None
    # open, nothing printed, case open: the record states no ending
    assert ce(lake, SRC, ["j149"]) is None
    # an unmapped disposition outranks a closed case (payoffs.unread's precedence)
    assert ce(lake, SRC, ["j200"]) == debt_status.DISPOSITION_NOT_READ
    # an own-judgments list reads the strongest of the debtor's judgments
    assert ce(lake, SRC, ["j110", "j149"]) == debt_status.CASE_CLOSED
    assert ce(lake, SRC, ["j100", "j110"]) == debt_status.DISPOSITION_NOT_READ
    assert ce(lake, SRC, []) is None


def test_only_a_closed_case_platform_is_read(lake: Path) -> None:
    """Without the CountySuite platform, the court's closed flag and unmapped dispositions are
    not read: the package reads such a judgment as it did before (no court_ending)."""
    assert payoffs.court_ending(lake, SRC, ["j100"]) is None
    assert payoffs.court_ending(lake, SRC, ["j110"]) is None


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE judgment_ids (source_id VARCHAR, case_uid VARCHAR, judgment_uid VARCHAR, "
        "entered_on DATE, principal DECIMAL(14,2), judgment_type VARCHAR);"
        "CREATE TABLE judgment_terms (source_id VARCHAR, case_uid VARCHAR, judgment_uid VARCHAR, "
        "principal DECIMAL(14,2), interest DECIMAL(14,2), costs DECIMAL(14,2), rate DECIMAL(9,6), "
        "lien_instrument_uid VARCHAR);"
        "CREATE TABLE judgment_events (source_id VARCHAR, judgment_uid VARCHAR, event VARCHAR, "
        "event_date DATE, amount DECIMAL(14,2));"
        "INSERT INTO judgment_ids VALUES ('s', 'c1', 'j1', '2023-01-01', 10000, 'money');"
        "INSERT INTO judgment_terms VALUES ('s', 'c1', 'j1', 10000, NULL, NULL, 0.08, NULL);"
        "INSERT INTO judgment_events VALUES ('s', 'jX', 'partial_satisfaction', '2023-05-01', 5)"
    )
    return con


ROW = {"source_id": "s"}
CASE = {"case_uid": "c1"}
ON = date(2024, 1, 1)


def test_payoff_refuses_with_the_court_ending_reading() -> None:
    con = _con()
    # without a court ending the record is enough to state the payoff
    assert _con_amount(cp.payoff(con, ROW, CASE, None, [], ON)) == "10800.00"
    # with one, no figure: the reading is the reason, in the operator-facing fact
    for reading in (debt_status.DISPOSITION_NOT_READ, debt_status.CASE_CLOSED):
        r = cp.payoff(con, ROW, CASE, None, [], ON, court_ending=reading)
        assert r["status"] == "not calculated" and r["amount"] is None
        assert r["reason"] == reading and reading in r["fact"]


def test_a_known_ending_outranks_the_court_ending() -> None:
    """A satisfaction or vacatur the court dated is more specific than 'disposition not read':
    the package states that date, as it did before."""
    con = _con()
    r = cp.payoff(con, {**ROW, "satisfied_on": date(2023, 6, 1)}, CASE, None, [], ON,
                  court_ending=debt_status.CASE_CLOSED)  # fmt: skip
    assert r["amount"] is None and "satisfied on 2023-06-01" in r["fact"]
    rel = [{"ref": "s:r1", "recorded_on": date(2023, 7, 1)}]
    r = cp.payoff(con, ROW, CASE, None, rel, ON, court_ending=debt_status.DISPOSITION_NOT_READ)
    assert "a release or satisfaction is on record, s:r1" in r["fact"]


def _con_amount(r: dict) -> str | None:
    return None if r["amount"] is None else str(r["amount"])
