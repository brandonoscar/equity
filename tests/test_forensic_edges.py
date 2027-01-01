"""Answers of equity.forensic that would mislead without an error: a stranger's papers under the
same id, a parcel number that fits several parcels, a record that is not there. Then an agreement
that cites only the loan's assignment, and the weekly map search over the real configs."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import duckdb
import pytest

from equity import discovery, forensic
from equity.config import _load
from equity.matching.lien_order import order
from equity.matching.same_debt import group
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.matching.test_lien_order import CREDIT_LINE, NEW, OLD, REFINANCE, lien, sub
from tests.matching.test_same_debt import agreement, loan

# Two sources number their parties alike: p1 is the debtor in one, a stranger in the other.
MINE, THEIRS = "oh.testcounty.or", "oh.othercounty.or"
ROLL, COURT, OTHER_COURT = "oh.testcounty.parcels", "oh.testcounty.civil", "oh.othercounty.civil"
DEBTOR = f"{MINE}:p1"


def papers(name: str, tag: str, year: int) -> dict[str, list[dict[str, Any]]]:
    return {
        "party": [{"party_id": "p1", "raw_name": name},
                  {"party_id": "p2", "raw_name": "ALPHATEST BANK"}],
        "instrument": [
            {"instrument_uid": f"{tag}-J", "doc_type": "JUDGMENT_LIEN",
             "recorded_on": f"{year}-02-01"},
            {"instrument_uid": f"{tag}-D", "doc_type": "DEED", "recorded_on": "2020-06-01",
             "consideration": 1}],
        "instrument_party": [
            {"instrument_uid": f"{tag}-J", "party_id": "p1", "role": "debtor"},
            {"instrument_uid": f"{tag}-J", "party_id": "p2", "role": "creditor"},
            {"instrument_uid": f"{tag}-D", "party_id": "p1", "role": "grantor"}],
    }  # fmt: skip


def case(name: str, tag: str, year: int) -> dict[str, list[dict[str, Any]]]:
    return {
        "party": [{"party_id": "p1", "raw_name": name}],
        "court_case": [{"case_uid": tag, "case_number_raw": tag, "filed_on": f"{year}-01-05"}],
        "case_party": [{"case_uid": tag, "party_id": "p1", "role": "defendant"}],
    }


WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    MINE: papers("TESTOWNER, PAT", "mine", 2020),
    THEIRS: papers("TESTSTRANGER, SAM", "theirs", 2015),
    COURT: case("TESTOWNER, PAT", "CV-MINE", 2019),
    OTHER_COURT: case("TESTSTRANGER, SAM", "CV-THEIRS", 2014),
    ROLL: {"parcel": [
        {"parcel_uid": "39001-100-A", "parid_raw": "100", "jurisdiction": "39001"},
        {"parcel_uid": "39001-100-B", "parid_raw": "100", "jurisdiction": "39001"},
        {"parcel_uid": "39001-200", "parid_raw": "2-00", "jurisdiction": "39001"}]},
}  # fmt: skip


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    root = tmp_path_factory.mktemp("edges")
    write_sources(root / "lake", WORLD)
    c = _index(root / "lake", root / "i.duckdb")
    yield c
    c.close()


def test_a_stranger_with_the_same_id_in_another_source_stays_out(
    con: duckdb.DuckDBPyConnection,
) -> None:
    line = str(forensic.timeline(con, DEBTOR)["events"])
    assert "mine-J" in line and "mine-D" in line and "CV-MINE" in line
    assert "theirs" not in line and "THEIRS" not in line
    # the stranger's older judgment is not the debtor's first debt, nor their deed the debtor's
    got = forensic.transfer_badges(con, DEBTOR)
    assert str(got["first_debt_on"]) == "2020-02-01"
    assert "mine-D" in str(got["deeds"]) and "theirs" not in str(got["deeds"])


@pytest.mark.parametrize("ask", ["transfer_badges", "entity_ring", "timeline", "household"])
def test_an_unknown_record_is_an_error_not_an_empty_answer(
    con: duckdb.DuckDBPyConnection, ask: str
) -> None:
    assert getattr(forensic, ask)(con, f"{MINE}:nobody") == {"error": f"no party {MINE}:nobody"}


def test_a_typed_parcel_number_names_one_parcel_or_raises(con: duckdb.DuckDBPyConnection) -> None:
    assert forensic.find_parcel(con, " 2-00 ") == "39001-200"
    with pytest.raises(
        LookupError, match=r"2 parcels are printed as 100: .*39001-100-A, 39001-100-B"
    ):
        forensic.find_parcel(con, "100")
    with pytest.raises(LookupError, match="no parcel 999"):
        forensic.find_parcel(con, "999")


def test_an_agreement_that_cites_only_the_assignment_covers_the_assigned_loan() -> None:
    m1, m2 = (
        loan("M1", "2020-01-05"),
        loan("M2", "2020-02-05", 50000.0, creditors=["OMEGATEST CREDIT"]),
    )
    cites = [("A1", "M1", "assigns"), ("G1", "A1", "modifies")]
    got = {
        d.papers[0]["uid"]: d
        for d in group([m1, m2, agreement("G1", "2022-01-05", 90000.0)], cites)
    }
    assert got["M1"].amount == 90000.0 and got["M2"].amount == 50000.0


def test_one_debt_on_both_sides_of_a_subordination_settles_nothing() -> None:
    # the lender's loan, recorded again under its new name: it cannot stand behind itself
    a, b = lien("a", "2019-10-10", OLD, debt="a"), lien("b", "2020-03-05", NEW, debt="a")
    o = order([a, b], [sub(cites=("a", "b"))])
    assert (o["status"], o["subordinations"][0]["why"]) == ("not_settled", "same_lender_both_sides")
    assert order([CREDIT_LINE, REFINANCE], [sub(cites=("a", "b"))])["status"] == "changed"


def test_the_map_search_reads_which_counties_have_what_from_the_real_configs() -> None:
    have, full = discovery.filled(discovery.coverage_rows())
    assert {t["group"] for t in discovery.record_types(_load("discovery.yaml", None)).values()} <= {
        g for g, _place in have
    }
    # Hernando County FL has a recorder index: a deed layer there fills no gap
    assert discovery.gap("recorder", "FL", "12053", have, full) == 0
