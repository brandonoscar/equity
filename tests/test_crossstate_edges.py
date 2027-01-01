"""Adversarial checks of the PR 400 fixes (crossstate). Invented names only."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.matching import crossstate, resolve
from equity.matching.resolve import run

from .test_crossstate import HOME, _at, _roll
from .test_resolve import _write


def _debts(lk: Path) -> None:
    d = lk / "tx.t.debts"
    _write(d / "address" / "0.parquet", [{"address_id": "a1", **HOME}])
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": "d1",
                "raw_name": "ANN TESTOWNER",
                "party_kind": "person",
                "org_name_norm": None,
                "address_id": "a1",
            }
        ],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "i1",
                "source_id": "tx.t.debts",
                "doc_type": "JUDGMENT_LIEN",
                "recorded_on": "2025-01-01",
                "principal_amount": 10.0,
            }
        ],
    )


def test_a_city_roll_does_not_hide_the_rest_of_its_county(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TX-COUNTIES reads tx.dallas_city.parcels (the City of Dallas, county 113) but not
    tx.statewide.parcels or tx.dallas.cad_roll. A debtor's lot in Dallas County outside the
    city is only in the lookup; the per-county skip drops it because the city roll put 48113
    in xs_own_county."""
    lk = tmp_path / "lake"
    _debts(lk)
    city_lot = _at("3 CITY TEST ST", "TESTCITY", "TX", "75201")
    rural_lot = _at("8 RURAL TEST ST", "TESTFARM", "TX", "75172")
    _roll(lk, "tx.city.parcels", [("48113-C1", "TESTOWNER RAY", city_lot, city_lot)])
    _roll(lk, "tx.county.parcels", [("48113-R9", "TESTOWNER ANN", HOME, rural_lot)])
    monkeypatch.setattr(
        resolve,
        "STATES",
        {
            "TX-COUNTIES": {"debtors": ["tx.t.debts"], "owners": ["tx.city.parcels"]},
            "TX-DALLAS": {"debtors": [], "owners": ["tx.county.parcels"]},
        },
    )
    lookup = tmp_path / "lookup"
    for name in resolve.STATES:
        crossstate.build(lk, lookup, name)
    assert crossstate.entries(lookup)["tx.county.parcels"]["rows"] == {"TX": 1}
    out = tmp_path / "out"
    run(lk, out, ["tx.t.debts"], ["tx.city.parcels"], out_of_state=(lookup, "TX"))
    got = duckdb.sql(
        f"SELECT parcel_uid, owner_basis FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall()
    assert ("48113-R9", "elsewhere_in_state") in got


@pytest.mark.parametrize("printed", ["FLA", "CALIF", "PENNA", "N Y", "N.Y.", "NY.", "Ny"])
def test_a_traditional_state_abbreviation_still_reaches_its_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, printed: str
) -> None:
    """Before the fix, any printed state that was not a code fell back to the ZIP. Now anything
    that is not a code or a full state name is 'abroad': the lot reaches no state at all."""
    zips = {"FLA": "33001", "CALIF": "90001", "PENNA": "15001"}
    want = {"FLA": "FL", "CALIF": "CA", "PENNA": "PA"}.get(printed, "NY")
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    mail = _at("5 MAPLE TEST ST", "TESTPLAINS", printed, zips.get(printed, "10601"))
    _roll(tmp_path, "tx.t.parcels", [("48001-1", "TESTOWNER ANN", mail, lot)])
    monkeypatch.setattr(resolve, "STATES", {"TX": {"debtors": [], "owners": ["tx.t.parcels"]}})
    assert crossstate.build_source(tmp_path, "tx.t.parcels", tmp_path, in_state=False) == {want: 1}


def test_adding_a_run_that_sorts_first_does_not_lose_a_built_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source read by TX-BEXAR and TX-COLLIN is built by TX-BEXAR. A new run TX-ANDERSON that
    reads it too becomes its builder; until TX-ANDERSON's own build is stored, entries() drops
    TX-BEXAR's entry, the source is never_built, and the gate holds every run that does not read
    it (nationwide)."""
    lk = tmp_path / "lake"
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    _roll(lk, "tx.statewide.parcels", [("48001-1", "TESTOWNER ANN", HOME, lot)])
    _roll(lk, "fl.t.parcels", [("12086-1", "TESTOWNER KIM", HOME, lot)])
    runs = {
        "TX-BEXAR": {"debtors": [], "owners": ["tx.statewide.parcels"]},
        "TX-COLLIN": {"debtors": [], "owners": ["tx.statewide.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]},
    }
    monkeypatch.setattr(resolve, "STATES", runs)
    lookup = tmp_path / "lookup"
    for name in runs:
        crossstate.build(lk, lookup, name)
    assert crossstate.coverage(lookup)["never_built"] == []
    monkeypatch.setattr(
        resolve,
        "STATES",
        {**runs, "TX-ANDERSON": {"debtors": [], "owners": ["tx.statewide.parcels"]}},
    )
    assert crossstate.coverage(lookup)["never_built"] == []


def test_a_source_with_no_cross_rows_that_fails_once_is_not_never_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A source built whole last week with rows {} (all mailed in-state, no other run of its
    state) that is not whole this week is reported never_built: rows {} plus not_built."""
    lk = tmp_path / "lake"
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    _roll(lk, "tx.a.parcels", [("48001-1", "TESTOWNER ANN", HOME, lot)])
    monkeypatch.setattr(
        resolve,
        "STATES",
        {"TX-A": {"debtors": [], "owners": ["tx.a.parcels"]}, "FL": {"debtors": [], "owners": []}},
    )
    before = tmp_path / "before"
    crossstate.build(lk, before, "TX-A")
    assert crossstate.coverage(before)["never_built"] == []
    (lk / "tx.a.parcels" / "_counts.json").unlink()
    now = tmp_path / "now"
    crossstate.build(lk, now, "TX-A", before=before)
    assert crossstate.coverage(now)["never_built"] == []


def test_a_null_parcel_uid_county_does_not_empty_the_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NOT IN over xs_own_county: guard against a NULL county (filtered, expected to pass)."""
    lk = tmp_path / "lake"
    _debts(lk)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER RAY", HOME, HOME)])
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    _roll(lk, "tx.two.parcels", [("48002-1", "TESTOWNER ANN", HOME, lot)])
    monkeypatch.setattr(
        resolve,
        "STATES",
        {
            "TX-ONE": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
            "TX-TWO": {"debtors": [], "owners": ["tx.two.parcels"]},
        },
    )
    lookup = tmp_path / "lookup"
    for name in resolve.STATES:
        crossstate.build(lk, lookup, name)
    out = tmp_path / "out"
    run(lk, out, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(lookup, "TX"))
    got = duckdb.sql(f"SELECT parcel_uid FROM '{out.as_posix()}/matches.parquet'").fetchall()
    assert ("48002-1",) in got
    # run() writes no owner_lookup to summary.json (resolve.main adds it from coverage()).
    assert crossstate.coverage(lookup)["never_built"] == []


def test_control_the_same_lot_is_found_when_the_city_roll_is_in_another_county(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lk = tmp_path / "lake"
    _debts(lk)
    city_lot = _at("3 CITY TEST ST", "TESTCITY", "TX", "75201")
    rural_lot = _at("8 RURAL TEST ST", "TESTFARM", "TX", "75172")
    _roll(lk, "tx.city.parcels", [("48001-C1", "TESTOWNER RAY", city_lot, city_lot)])
    _roll(lk, "tx.county.parcels", [("48113-R9", "TESTOWNER ANN", HOME, rural_lot)])
    monkeypatch.setattr(
        resolve,
        "STATES",
        {
            "TX-COUNTIES": {"debtors": ["tx.t.debts"], "owners": ["tx.city.parcels"]},
            "TX-DALLAS": {"debtors": [], "owners": ["tx.county.parcels"]},
        },
    )
    lookup = tmp_path / "lookup"
    for name in resolve.STATES:
        crossstate.build(lk, lookup, name)
    out = tmp_path / "out"
    run(lk, out, ["tx.t.debts"], ["tx.city.parcels"], out_of_state=(lookup, "TX"))
    got = duckdb.sql(
        f"SELECT parcel_uid, owner_basis FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall()
    assert ("48113-R9", "elsewhere_in_state") in got
