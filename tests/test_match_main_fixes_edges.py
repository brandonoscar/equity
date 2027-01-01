"""Edge cases of the matcher fixes: parcel value picks, judgment obligors with no party, vacated
judgments, older lakes. Invented names only."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.resolve import run

from .test_match_main_fixes import _owners, _party
from .test_resolve import _addr, _write


def q(path: Path, sql: str) -> list[tuple[Any, ...]]:
    return duckdb.connect().execute(sql.replace("@", path.as_posix())).fetchall()


def _debt_lake(
    lk: Path, assess: list[dict[str, Any]], order: Callable[[list[Any]], list[Any]] = list
) -> None:
    """One debtor TESTOWNER ALPHA at 1 TEST ST 99001 owing one lien; the same owner on the roll
    at the same address (person_name_address: auto). Assessment rows as given."""
    d = lk / "zz.debts"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 TEST ST", "99001")])
    _write(d / "party" / "0.parquet", [_party("da", "TESTOWNER ALPHA", "a1")])
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": "i1", "party_id": "da", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "i1",
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 10.0,
            }
        ],
    )
    _owners(lk, [("oa", "TESTOWNER ALPHA", "99001-1", "1 TEST ST")])
    _write(lk / "zz.parcels" / "parcel_assessment" / "0.parquet", order(assess))


def _row(
    year: int,
    appraised: float | None,
    assessed: float | None,
    homestead: bool | None = None,
    land: float | None = None,
) -> dict[str, Any]:
    return {
        "parcel_uid": "99001-1",
        "tax_year": year,
        "appraised_total": appraised,
        "assessed_value": assessed,
        "appraised_land": land,
        "homestead": homestead,
        "source_id": "zz.parcels",
    }


# A. parcel_value: a latest year with no total value (land only) blanks the parcel's value.
def test_latest_year_without_a_total_keeps_the_older_value(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _debt_lake(lk, [_row(2025, 100000.0, None), _row(2026, None, None, land=30000.0)])
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    got = q(out, "SELECT debtor_party_id, parcels, parcel_value FROM '@/debtor_summary.parquet'")
    ve = q(out, "SELECT tax_year, basis, value FROM '@/value_estimates.parquet' ORDER BY 1")
    print("debtor_summary:", got, "value_estimates:", ve)
    # main (arg_max skips a NULL value) said 100000.0 here
    assert got == [("da", 1, 100000.0)]


# B. parcel_value: "the lower of two" takes an assessed value over an appraised one.
def test_lower_of_two_never_swaps_appraised_for_assessed(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    # one year, two rows: one prints both values, the other only the assessed (10% of market)
    _debt_lake(lk, [_row(2025, 200000.0, 20000.0), _row(2025, None, 20000.0)])
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    got = q(out, "SELECT parcel_value FROM '@/debtor_summary.parquet'")
    ve = q(out, "SELECT DISTINCT appraised_min, appraised_max FROM '@/value_estimates.parquet'")
    print("debtor_summary.parcel_value:", got, "value_estimates appraised min/max:", ve)
    assert got == [(200000.0,)]


# C. Homestead: derived_facts still settles a tie in the latest year by input order.


# D. judgment_obligor naming a party the court source has no party row for: the judgment is
# dropped for every debtor (the case fallback is skipped because an obligor row exists).
def _court(lk: Path, obligors: list[dict[str, Any]] | None, roles: str = "debtor") -> None:
    c = lk / "zz.court"
    _owners(
        lk,
        [
            ("oa", "TESTOWNER ALPHA", "99001-1", "1 TEST ST"),
            ("ob", "TESTOWNER BRAVO", "99001-2", "2 TEST ST"),
            ("oc", "TESTOWNER CHARLIE", "99001-3", "3 TEST ST"),
        ],
    )
    _write(
        c / "address" / "0.parquet", [_addr(f"k{n}", f"{n} TEST ST", "99001") for n in (1, 2, 3)]
    )
    _write(
        c / "party" / "0.parquet",
        [
            _party("da", "TESTOWNER ALPHA", "k1"),
            _party("db", "TESTOWNER BRAVO", "k2"),
            _party("dc", "TESTOWNER CHARLIE", "k3"),
            _party("pl", "TESTCREDITOR BANK", None, "org"),
        ],
    )
    _write(
        c / "case_party" / "0.parquet",
        [{"case_uid": "c1", "party_id": p, "role": roles} for p in ("da", "db", "dc")]
        + [
            {
                "case_uid": "c1",
                "party_id": "pl",
                "role": "creditor" if roles == "debtor" else "plaintiff",
            }
        ],
    )
    _write(
        c / "judgment" / "0.parquet",
        [
            {
                "judgment_uid": "j1",
                "case_uid": "c1",
                "source_id": "zz.court",
                "entered_on": "2025-01-01",
                "principal": 100.0,
                "jurisdiction": "99001",
                "judgment_type": "money",
            }
        ],
    )
    if obligors is not None:
        _write(
            c / "judgment_obligor" / "0.parquet",
            obligors or [{"judgment_uid": "other", "party_id": "da"}],
        )
    _write(c / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])


def _claims(out: Path) -> list[tuple[Any, ...]]:
    return q(out, "SELECT claim_uid, debtor_party_ids, judgment_debtor FROM '@/claims.parquet'")


def test_old_lake_without_obligor_table(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, None)
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    print(_claims(out))
    assert _claims(out) == [("j1", ["da", "db", "dc"], "cant_tell")]


def test_obligor_table_with_no_row_for_the_judgment(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, [])  # a file holding only another judgment's row
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    assert _claims(out) == [("j1", ["da", "db", "dc"], "cant_tell")]


def test_one_obligor_of_three_defendants(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, [{"judgment_uid": "j1", "party_id": "db"}], roles="defendant")
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    m = q(out, "SELECT debtor_party_id, judgment_debtor FROM '@/matches.parquet' ORDER BY 1")
    assert _claims(out) == [("j1", ["db"], "named")] and m == [("db", "named")]


def test_obligor_party_missing_from_party_table(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, [{"judgment_uid": "j1", "party_id": "gone"}])
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    print("claims:", _claims(out))
    # the judgment should not vanish: either its named party, or the case fallback
    assert _claims(out) != []


def test_obligor_row_with_null_party(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, [{"judgment_uid": "j1", "party_id": None}])
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    print("claims:", _claims(out))
    assert _claims(out) != []


# E. parcel_on_lien (LA-EBR / TX-REAL): the lien names a parcel the roll gives to the Parish.


# F. entities.biz: two current registry rows for one id (both 'Active'): input order picks.


# G. A vacated judgment (judgment_event 'vacated') still counts as open.
def test_vacated_judgment_is_not_open(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _court(lk, [{"judgment_uid": "j1", "party_id": "da"}])
    _write(
        lk / "zz.court" / "judgment_event" / "0.parquet",
        [{"judgment_uid": "j1", "event": "vacated"}],
    )
    run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.court"])
    c = q(out, "SELECT claim_uid, released FROM '@/claims.parquet'")
    s = q(out, "SELECT debtor_party_id, open_amount FROM '@/debtor_summary.parquet'")
    print("claims:", c, "summary:", s)
    assert c == [("j1", True)]


# H. IDB judgment naming its one obligor + the CourtListener docket's three defendants.


def test_a_zero_row_does_not_zero_the_parcel(tmp_path: Path) -> None:
    lk, out = tmp_path / "lake", tmp_path / "out"
    _debt_lake(lk, [_row(2025, 150000.0, None), _row(2025, 0.0, None, land=5000.0)])
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    got = q(out, "SELECT parcel_value FROM '@/debtor_summary.parquet'")
    print("parcel_value:", got)
    assert got == [(150000.0,)]
