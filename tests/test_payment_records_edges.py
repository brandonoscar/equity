"""Edge cases of payoffs.label: ended judgments, NULL years and dates. Made-up data."""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.matching import payoffs
from tests.test_entities import _write

S = "pa.testx.civil_judgments"


def _claims(con, rows):
    con.execute(
        "CREATE TEMP TABLE claims (claim_uid VARCHAR, source_id VARCHAR, claim_on DATE,"
        " released BOOLEAN, payoffs VARCHAR)"
    )
    con.executemany("INSERT INTO claims VALUES (?,?,?,?,NULL)", rows)


def _got(con):
    return dict(con.execute("SELECT claim_uid, payoffs FROM claims").fetchall())


def test_vacated_after_partial_is_not_partly_paid(tmp_path: Path, monkeypatch) -> None:
    lake = tmp_path / "lake"
    _write(
        lake / S / "judgment_event" / "0.parquet",
        [
            {"judgment_uid": "J1", "event": "partial_satisfaction", "event_date": "2019-01-01"},
            {"judgment_uid": "J1", "event": "vacated", "event_date": "2020-01-01"},
        ],
    )
    monkeypatch.setattr(payoffs, "records_since", lambda config_dir=None: {S: 2016})
    con = duckdb.connect()
    _claims(con, [("J1", S, "2018-01-01", False)])  # resolve: released only on 'satisfied'
    payoffs.label(con, lake, [S], None)
    assert _got(con)["J1"] != "partly paid, balance not checked"  # it ended (vacated)


def test_null_since_and_null_date(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(payoffs, "records_since", lambda config_dir=None: {S: None, "a.b": 2016})
    con = duckdb.connect()
    _claims(
        con,
        [
            ("A", S, "2020-01-01", False),
            ("B", "a.b", None, False),
            ("C", "a.b", "2020-01-01", True),
            ("D", "a.b", "2015-12-31", False),
            ("E", "A.B", "2015-01-01", False),
            ("F", "x.y", "2015-01-01", False),
        ],
    )
    payoffs.label(con, tmp_path / "lake", [S, "a.b"], None)
    assert _got(con) == {
        "A": payoffs.NOT_CHECKED,
        "B": payoffs.NOT_CHECKED,
        "C": None,
        "D": payoffs.NOT_CHECKED,
        "E": None,
        "F": None,
    }


def test_missing_yaml_in_config_dir(tmp_path: Path) -> None:
    assert payoffs.records_since(tmp_path) == {}


def test_a_recorded_partial_payment_stays_partly_paid_in_a_closed_case(
    tmp_path: Path, monkeypatch
) -> None:
    """The court endings not read are set last, but never over a recorded partial payment: J2's
    case is closed with no disposition (it would read 'case closed'), and it was paid in part."""
    from equity import debt_status
    from equity.matching import claim_events

    lake = tmp_path / "lake"
    _write(
        lake / S / "judgment" / "0.parquet",
        [
            {"judgment_uid": u, "case_uid": "C" + u, "entered_on": "2019-01-01",
             "principal": 1000.0, "judgment_type": "money", "source_id": S}
            for u in ("J2", "J3")
        ],
    )  # fmt: skip
    _write(
        lake / S / "judgment_event" / "0.parquet",
        [{"judgment_uid": "J2", "event": "partial_satisfaction", "event_date": "2019-06-01"}],
    )
    _write(
        lake / S / "court_case" / "0.parquet",
        [{"case_uid": "C" + u, "source_id": S, "status": "closed"} for u in ("J2", "J3")],
    )
    monkeypatch.setattr(payoffs, "records_since", lambda config_dir=None: {S: 2016})
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({S}))
    con = duckdb.connect()
    _claims(con, [("J2", S, "2019-01-01", False), ("J3", S, "2019-01-01", False)])
    payoffs.label(con, lake, [S], None)
    got = _got(con)
    assert got["J2"] == debt_status.PARTLY_PAID
    assert got["J3"] == debt_status.CASE_CLOSED  # the closed case still wins over "not checked"
