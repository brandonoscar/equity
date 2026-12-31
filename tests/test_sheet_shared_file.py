"""The sheet and a court file that holds several judgments against different people: each row
keeps only the debtors the court prints on that judgment (lead_export._own_debtors). Made-up
names only."""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity import lead_export

SID = "aa.court"
CLAIMS = """
    SELECT * FROM (VALUES
        ('j1', 'judgment', 'aa.court', ['d1', 'd2', 'd3'], ['p1', 'p2', 'p3']),
        ('j2', 'judgment', 'aa.court', ['d1', 'd2', 'd3'], ['p1', 'p2', 'p3']),
        ('j3', 'judgment', 'aa.court', ['d1', 'd2', 'd3'], ['p1', 'p2', 'p3']),
        ('j4', 'judgment', 'aa.court', ['d1', 'd2', 'd3'], ['p1', 'p2', 'p3']),
        ('j5', 'judgment', 'aa.court', ['d4', 'd5'], ['p4', 'p5']),
        ('i1', 'instrument', 'aa.court', ['d1', 'd2'], ['p1', 'p2']))
    t(claim_uid, claim_kind, source_id, debtor_party_ids, person_ids)"""
# j3's obligor row was corrected away and j4 prints nobody the claim knows: both left as they are
OBLIGORS = """
    SELECT *, 'aa.court' AS source_id FROM (VALUES
        ('j1', 'd1', NULL), ('j2', 'd2', NULL), ('j2', 'd3', NULL), ('j3', 'd1', '2024-01-01'),
        ('j4', 'other', NULL), ('j5', 'd4', NULL), ('j5', 'd5', NULL), ('i1', 'd1', NULL))
    t(judgment_uid, party_id, superseded_at)"""
MATCHES = """
    SELECT * FROM (VALUES ('j1', 'd1', 'lot1'), ('j1', 'd2', 'lot2'), ('j2', 'd2', 'lot2'),
                          ('j4', 'd1', 'lot1'), ('i1', 'd2', 'lot2'))
    t(instrument_uid, debtor_party_id, parcel_uid)"""


def _con(tmp: Path, obligors: str | None = OBLIGORS) -> tuple[duckdb.DuckDBPyConnection, int]:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW claims AS {CLAIMS}")
    con.execute(f"CREATE VIEW matches AS {MATCHES}")
    con.execute("COPY (SELECT 'd' || i AS party_id, 'p' || i AS person_id FROM range(1, 6) t(i)) "
                f"TO '{(tmp / 'person_of.parquet').as_posix()}' (FORMAT parquet)")  # fmt: skip
    if obligors is not None:
        out = tmp / "lake" / SID / "judgment_obligor" / "0.parquet"
        out.parent.mkdir(parents=True)
        con.execute(f"COPY ({obligors}) TO '{out.as_posix()}' (FORMAT parquet)")
    return con, lead_export._own_debtors(con, tmp, tmp / "lake")


def test_each_judgment_keeps_only_the_debtors_printed_on_it(tmp_path: Path) -> None:
    con, changed = _con(tmp_path)
    got = {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT claim_uid, debtor_party_ids, person_ids FROM claims").fetchall()}  # fmt: skip
    every = (["d1", "d2", "d3"], ["p1", "p2", "p3"])
    assert changed == 2 and len(got) == 6
    assert got["j1"] == (["d1"], ["p1"]) and got["j2"] == (["d2", "d3"], ["p2", "p3"])
    assert got["j3"] == every and got["j4"] == every  # nothing printed to go by: unchanged
    assert got["j5"] == (["d4", "d5"], ["p4", "p5"])
    assert got["i1"] == (["d1", "d2"], ["p1", "p2"])  # a recorded document, not a judgment
    lots = set(con.execute("SELECT instrument_uid, parcel_uid FROM matches").fetchall())
    # the other debtor's parcel is gone from j1, and only from j1
    assert lots == {("j1", "lot1"), ("j2", "lot2"), ("j4", "lot1"), ("i1", "lot2")}


def test_a_source_that_prints_no_debtors_is_left_alone(tmp_path: Path) -> None:
    con, changed = _con(tmp_path, None)
    assert changed == 0
    assert con.execute("SELECT count(*) FROM matches").fetchone() == (5,)


def test_a_long_list_says_how_many_it_leaves_out() -> None:
    items = [str(i) for i in range(30)]
    assert lead_export._listed(items).endswith("; 24; and 5 more not listed")
    assert lead_export._listed(items[:25]) == "; ".join(items[:25])


def test_rows_that_may_be_one_debt_say_so() -> None:
    base = {
        "source_id": SID,
        "county": "Test",
        "court_name": "T",
        "case_number": "1",
        "debtor_names": "TESTOWNER A",
        "amount": 500.0,
    }
    rows = [{**base, "notes": "x"}, {**base, "notes": "x"}, {**base, "amount": 7.0, "notes": "x"},
            *({**base, "amount": None, "notes": "x"} for _ in range(2))]  # fmt: skip
    lead_export._note_repeats(rows)
    assert ["2 times" in r["notes"] for r in rows] == [True, True, False, False, False]
    # the debtor alone, then with another; another court's file of the same number is not the same
    rows = [
        {**base, "notes": "x"},
        {**base, "debtor_names": "TESTOWNER B; TESTOWNER A", "notes": "x"},
        {**base, "court_name": "U", "notes": "x"},
    ]
    lead_export._note_repeats(rows)
    assert ["2 times" in r["notes"] for r in rows] == [True, True, False]
