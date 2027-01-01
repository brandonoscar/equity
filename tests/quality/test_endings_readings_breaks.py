"""Breaker findings on quality.endings.readings (made-up rows only).

Planted court source: 150 judgments entered in 2019, j0..j29 satisfied in 2019, and j149 ended
by the event given (vacated, or satisfied). One data_issue says the court printed 'Settled' on
j100, a disposition the config does not map; in one lake that row is superseded (the court no
longer prints it). Every case is open.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import duckdb
import pytest

from equity.matching import claim_events
from equity.quality import endings

AS_OF = dt.date(2026, 12, 30)
SRC = "xx.test.civil_judgments"


def _lake(tmp: Path, event: str = "satisfied", issue_superseded: bool = False) -> Path:
    lake = tmp / "lake"
    for t in ("judgment", "judgment_event", "data_issue", "court_case"):
        (lake / SRC / t).mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT 'r' || i AS row_id, 'j' || i AS judgment_uid,
        'case' || i AS case_uid, DATE '2019-01-01' + INTERVAL (i) DAY AS entered_on,
        '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM range(150) t(i))
        TO '{(lake / SRC / "judgment" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'e' || i AS row_id, 'j' || i AS judgment_uid,
        'satisfied' AS event, DATE '2019-06-01' + INTERVAL (i) DAY AS event_date,
        NULL::DECIMAL(14,2) AS amount, '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at
        FROM range(30) t(i)
        UNION ALL SELECT 'ev', 'j149', '{event}', DATE '2019-12-01', NULL, '{SRC}', NULL)
        TO '{(lake / SRC / "judgment_event" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    sup = "TIMESTAMP '2025-01-01'" if issue_superseded else "NULL::TIMESTAMP"
    d = json.dumps({"judgment_uid": "j100", "disposition": "Settled", "dated": True})
    con.execute(f"""COPY (SELECT 'd1' AS row_id, 'judgment_disposition_unmapped' AS issue_code,
        'judgment_event' AS target_table, '{d}'::JSON AS detail, '{SRC}' AS source_id,
        {sup} AS superseded_at)
        TO '{(lake / SRC / "data_issue" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'c' || i AS row_id, 'case' || i AS case_uid,
        '{SRC}' AS source_id, 'open' AS status, NULL::TIMESTAMP AS superseded_at
        FROM range(150) t(i))
        TO '{(lake / SRC / "court_case" / "p.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.close()
    return lake


@pytest.fixture(autouse=True)
def _countysuite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({SRC}))


def test_a_vacated_judgment_reads_vacated_not_paid(tmp_path: Path) -> None:
    got = endings.readings(_lake(tmp_path, "vacated"), SRC, AS_OF)
    assert got["j149"] == "vacated"
    assert got["j0"] == "paid"


def test_a_satisfied_judgment_still_reads_paid(tmp_path: Path) -> None:
    assert endings.readings(_lake(tmp_path, "satisfied"), SRC, AS_OF)["j149"] == "paid"


def test_an_unknown_ending_reason_is_an_error_not_a_guess() -> None:
    with pytest.raises(ValueError, match="no status"):
        endings._status("struck_by_lightning")


def test_a_superseded_unmapped_disposition_is_not_read(tmp_path: Path) -> None:
    got = endings.readings(_lake(tmp_path, issue_superseded=True), SRC, AS_OF)
    assert got["j100"] == "unpaid"


def test_a_current_unmapped_disposition_is_read(tmp_path: Path) -> None:
    got = endings.readings(_lake(tmp_path), SRC, AS_OF)
    assert got["j100"] == "court disposition not read"
