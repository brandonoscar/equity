"""Saved searches over a run's claims, bankruptcy flags, derived facts and matches: paid once
and still owes, dismissed bankruptcy, creditors per debtor, unmatched by amount, split titles.
Each runs on a hand-made run folder of pseudonymized rows."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from equity.rules import searches

SEARCHES = Path(__file__).parents[1] / "config" / "searches"

CLAIMS = (
    "claim_uid VARCHAR, claim_kind VARCHAR, source_id VARCHAR, debt_kind VARCHAR, "
    "is_claim BOOLEAN, released BOOLEAN, amount DOUBLE, claim_on DATE, person_ids VARCHAR[], "
    "creditor_names VARCHAR[]"
)


def _table(folder: Path, name: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({cols})")
    if rows:
        con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
    folder.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY t TO '{(folder / name).as_posix()}.parquet' (FORMAT PARQUET)")


def _run(tmp_path: Path, name: str, **params: Any) -> list[tuple[Any, ...]]:
    spec = searches.load(SEARCHES / f"{name}.yaml")
    spec["params"] = {**spec["params"], **params}
    res = searches.run_search(spec, "zz", tmp_path)
    assert "rows" in res, res
    out = (tmp_path / "zz" / "searches" / f"{name}.parquet").as_posix()
    return duckdb.connect().execute(f"SELECT * FROM '{out}'").fetchall()


def _run_folder(tmp_path: Path) -> Path:
    run = tmp_path / "zz"
    _table(run, "claims", CLAIMS, [
        # TESTOWNER ONE paid j1, still owes j2 (two creditors) and i3 (no creditor of record).
        ("j1", "judgment", "zz.court", "court_judgment", True, True, 4000.0, "2018-01-01",
         ["p1"], ["FIRST  BANK"]),
        ("j2", "judgment", "zz.court", "court_judgment", True, False, 50000.0, "2021-05-01",
         ["p1"], ["SECOND LENDER LLC", "first bank"]),
        ("i3", "instrument", "zz.rec", "tax_lien", True, False, 900.0, "2022-02-01",
         ["p1"], None),
        # TESTOWNER TWO owes j4 only; l5 is a compiled list row, a signal and not a claim.
        ("j4", "judgment", "zz.court", "court_judgment", True, False, 75000.0, "2019-03-01",
         ["p2"], ["THIRD CO"]),
        ("l5", "instrument", "zz.list", "compiled_list", False, True, 10.0, "2017-01-01",
         ["p2"], None),
    ])  # fmt: skip
    _table(run, "bankruptcy_flags",
           "person_id VARCHAR, case_uid VARCHAR, court_id VARCHAR, chapter VARCHAR, "
           "filed_on DATE, closed_on DATE, last_entry DATE, status VARCHAR, rule_id VARCHAR",
           [("p2", "bk1", "zzb", "7", "2020-01-10", None, "2020-06-01", "dismissed",
             "person_name"),
            ("p1", "bk2", "zzb", "13", "2023-01-10", None, None, "open", "person_name"),
           ])  # fmt: skip
    _table(run, "derived_fact",
           "subject_id VARCHAR, fact VARCHAR, value_bool BOOLEAN, value_num DOUBLE, "
           "value_text VARCHAR",
           [("i3", "instrument_unmatched", True, None, None),
            ("j4", "instrument_unmatched", True, None, None),
            ("j2", "instrument_unmatched", False, None, None),
            ("39001-1", "owner_tenancy", None, None, "life_estate"),
            ("39001-2", "owner_tenancy", None, None, "entireties"),
            ("39001-3", "owner_tenancy", None, None, "in_common")])  # fmt: skip
    _table(run, "matches",
           "instrument_uid VARCHAR, parcel_uid VARCHAR, decision VARCHAR",
           [("j2", "39001-1", "auto"), ("i3", "39001-1", "auto"), ("j2", "39001-2", "auto"),
            ("j4", "39001-3", "review")])  # fmt: skip
    return run


def test_paid_once_still_owes(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "paid_once_still_owes")
    assert [r[:5] for r in got] == [("p1", 1, date(2018, 1, 1), 2, 50900.0)]
    assert got[0][5:] == (["i3", "j2"], ["j1"])
    # p2's only released row is a signal, not a claim; the open total is a setting.
    assert _run(tmp_path, "paid_once_still_owes", min_open_amount=60000) == []


def test_bankruptcy_dismissed_open_claims(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "bankruptcy_dismissed_open_claims")
    # j4 (2019) predates p2's dismissed chapter 7 petition (2020); p1's case is open.
    assert [(r[0], r[6], r[12], r[14]) for r in got] == [("j4", "bk1", "dismissed", True)]
    assert {r[0] for r in _run(tmp_path, "bankruptcy_dismissed_open_claims",
                                statuses=["dismissed", "open"])} == {"j2", "i3", "j4"}  # fmt: skip


def test_creditors_per_debtor(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    # Names as written, case and spacing folded: FIRST BANK and SECOND LENDER LLC are j2's
    # creditors;
    # j1 is paid; i3 has no creditor of record.
    assert _run(tmp_path, "creditors_per_debtor") == [
        ("p1", 2, ["FIRST BANK", "SECOND LENDER LLC"], 2, 50900.0, 1)
    ]
    assert [r[0] for r in _run(tmp_path, "creditors_per_debtor", min_creditors=1)] == ["p1", "p2"]


def test_unmatched_by_amount(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "unmatched_by_amount")
    assert [(r[0], r[4]) for r in got] == [("j4", 75000.0), ("i3", 900.0)]
    assert [r[0] for r in _run(tmp_path, "unmatched_by_amount", min_amount=1000)] == ["j4"]


def test_split_title_debtor_parcels(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    # 39001-2 is entireties (not in the default forms); 39001-3's only match is review.
    assert _run(tmp_path, "split_title_debtor_parcels") == [
        ("39001-1", "life_estate", 2, ["i3", "j2"])
    ]
    got = _run(tmp_path, "split_title_debtor_parcels", tenancy_forms=["entireties"])
    assert [r[0] for r in got] == ["39001-2"]
