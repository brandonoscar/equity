"""release_links.ny_test scores today's rule and this module on releases that cite their
mortgage, with the citation hidden. A made-up lot with two loans; names are invented."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import nicknames
from equity.matching import release_links as rl


def _table(lake: Path, name: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
    (lake / name).mkdir(parents=True)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({cols})")
    con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
    con.execute(f"COPY t TO '{(lake / name / '0.parquet').as_posix()}' (FORMAT PARQUET)")


def test_a_release_of_the_older_loan_is_scored_right_for_the_lender_rule(tmp_path: Path) -> None:
    """The release cites the 2017 loan and names its lender. Today's rule (the newest earlier
    loan with a shared borrower) picks the 2018 loan: wrong. The lender rule picks the 2017 one."""
    lk = tmp_path / "acris"
    _table(lk, "instrument", "instrument_uid VARCHAR, doc_type VARCHAR, recorded_on DATE", [
        ("m_old", "MORTGAGE", "2017-01-01"), ("m_new", "MORTGAGE", "2018-03-01"),
        ("r1", "RELEASE", "2020-05-01")])  # fmt: skip
    _table(lk, "instrument_parcel", "instrument_uid VARCHAR, parcel_uid VARCHAR",
           [("m_old", "L1"), ("m_new", "L1"), ("r1", "L1")])  # fmt: skip
    _table(lk, "instrument_ref", "from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR",
           [("r1", "m_old", "releases")])  # fmt: skip
    # Two lenders with nothing in common (one word apart would be a spelling doubt).
    _table(lk, "party", "party_id VARCHAR, raw_name VARCHAR", [
        ("b", "TESTOWNER ANN"), ("x", "TESTLENDER BANK NA"), ("y", "OTHERLENDER BANK NA"),
    ])  # fmt: skip
    _table(lk, "instrument_party", "instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR", [
        ("m_old", "b", "borrower"), ("m_old", "y", "lender"),
        ("m_new", "b", "borrower"), ("m_new", "x", "lender"),
        ("r1", "b", "borrower"), ("r1", "y", "lender")])  # fmt: skip
    assert rl.ny_test(str(lk)) == {
        "test_releases": 1, "old_picked": 1, "old_right": 0,
        "new_truth_paid": 1, "new_truth_one_of_n": 0,
        "new_named": 1, "new_named_right": 1,
        "called_paid": 1, "called_paid_right": 1, "called_paid_wrong": 0,
    }  # fmt: skip
    # A loan recorded before `since` is no test answer.
    assert rl.ny_test(str(lk), since="2017-06-01")["test_releases"] == 0


def test_a_nickname_of_two_names_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nicknames, "GROUPS", {"ROBERT": ["BOB"], "BOBBY": ["BOB"]})
    with pytest.raises(ValueError, match="nickname BOB is ambiguous"):
        nicknames.nickname_map()
