"""A judgment lien recorded against two lots, with a partial release recorded against one of
them. The lien priority stack must show the lien freed on the lot the partial release names and
still open on the other -- a lien released one lot at a time (e.g. NYC ACRIS). Synthetic data
built through the e2e lake harness; nothing stored is read or changed."""

from __future__ import annotations

from datetime import date
from typing import Any

import duckdb
import pytest

from equity import forensic
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

PARCELS = "fl.testcounty.parcels"
OR = "fl.testcounty.or"
P1 = "12017-9001"  # the lot the partial release frees
P2 = "12017-9002"  # the lot the lien stays open on

WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    PARCELS: {
        "parcel": [{"parcel_uid": P1, "jurisdiction": "12017"},
                   {"parcel_uid": P2, "jurisdiction": "12017"}],
    },
    OR: {
        "party": [{"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH"},
                  {"party_id": "c1", "raw_name": "TESTOWNER CREDIT LLC"}],
        "instrument": [
            {"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2022-03-01",
             "principal_amount": 25000},
            {"instrument_uid": "pr1", "doc_type": "RELEASE", "recorded_on": "2023-06-01",
             "doc_type_raw": "TEST PARTIAL RELEASE OF LIEN"}],
        "instrument_party": [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"},
                             {"instrument_uid": "i1", "party_id": "c1", "role": "creditor"}],
        # the lien sits on both lots; the partial release is recorded against P1 only
        "instrument_parcel": [{"instrument_uid": "i1", "parcel_uid": P1},
                              {"instrument_uid": "i1", "parcel_uid": P2},
                              {"instrument_uid": "pr1", "parcel_uid": P1}],
        "instrument_ref": [{"from_uid": "pr1", "to_uid": "i1", "ref_type": "partial_release"}],
    },
}  # fmt: skip


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> duckdb.DuckDBPyConnection:
    tmp = tmp_path_factory.mktemp("partial_release")
    write_sources(tmp / "lake", WORLD)
    return _index(tmp / "lake", tmp / "i.duckdb")


def _lien(con: duckdb.DuckDBPyConnection, parcel: str, as_of: date | None = None) -> dict[str, Any]:
    stack = forensic.priority_stack(con, parcel, "i1", as_of)
    by_uid = {e["instrument_uid"]: e for e in stack["encumbrances"]}
    return by_uid["i1"]


def test_partial_release_frees_the_lot_it_is_recorded_against(
    con: duckdb.DuckDBPyConnection,
) -> None:
    lien = _lien(con, P1)
    assert lien["partial_releases"] == ["pr1"]
    assert lien["release_status"] == "partial_release_frees_this_parcel"
    assert lien["released"] is True


def test_lien_stays_open_on_the_other_lot(con: duckdb.DuckDBPyConnection) -> None:
    lien = _lien(con, P2)
    assert lien["partial_releases"] == ["pr1"]  # the partial release still points at the lien
    assert lien["release_status"] == "partial_release_recorded"  # but frees another lot
    assert lien["released"] is False


def test_before_the_partial_release_is_recorded_the_lot_is_not_freed(
    con: duckdb.DuckDBPyConnection,
) -> None:
    lien = _lien(con, P1, date(2023, 1, 1))  # before pr1's 2023-06-01 recording
    assert lien["partial_releases"] == []  # not yet recorded (AS_OF_RULE)
    assert lien["release_status"] != "partial_release_frees_this_parcel"
    assert lien["released"] is False


def test_after_the_partial_release_is_recorded_the_lot_is_freed(
    con: duckdb.DuckDBPyConnection,
) -> None:
    lien = _lien(con, P1, date(2023, 12, 1))  # after pr1's recording
    assert lien["release_status"] == "partial_release_frees_this_parcel"
    assert lien["released"] is True
