"""Three guards against overstating a lead, each a bug a wrong lead could have slipped through.
Synthetic (pseudonymized fixtures, no real records).

1. priority_stack's headline value is the latest tax year's value, not max(value) and max(year)
   taken apart: a parcel whose value has fallen must not keep its old high figure.
2. priority_stack treats equity as unknown when the county's mortgages can't all be found by
   parcel (mortgage_search.county_searched 'partly_searched'), the same gate the claim packet
   uses: equity must not read clear where senior mortgages aren't tied to parcels.
3. collect_grade.lien_recorded reads an unconfirmed lien period (lien_days_left None) as unknown,
   never a pass: a lien of unknown age is not a live one.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from equity import forensic
from equity.collect_grade import checks, rubric
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

PARCELS, CAMA, OR = "pa.testcounty.parcels", "pa.testcounty.cama", "pa.testcounty.or"
FIPS = "42019"


def parcel(i: int) -> str:
    return f"{FIPS}-{i:03}"


# --- bug 1: the latest tax year's value, not the highest value ever -------------------------


def test_headline_value_is_the_latest_tax_year_not_the_highest_ever(tmp_path: Path) -> None:
    """Two value sources: the assessor's current 2024 value is 200k; an older source still
    carries 500k for 2020. max(value)=500k and max(year)=2024 taken apart would report 500k for
    2024 — a year/source pair no source states. The latest year's value is 200k."""
    write_sources(tmp_path / "lake", {
        PARCELS: {
            "parcel": [{"parcel_uid": parcel(1), "jurisdiction": FIPS}],
            "parcel_assessment": [
                {"parcel_uid": parcel(1), "tax_year": 2024, "appraised_total": 200000},
            ],
        },
        CAMA: {
            "parcel": [{"parcel_uid": parcel(1), "jurisdiction": FIPS}],
            "parcel_assessment": [
                {"parcel_uid": parcel(1), "tax_year": 2020, "appraised_total": 500000},
            ],
        }})  # fmt: skip
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    s = forensic.priority_stack(con, parcel(1))
    assert s["value_tax_year"] == 2024
    assert float(s["value"]) == 200000.0  # fails today: the bug reports 500000 for 2024


# --- bug 2: equity is unknown in a county whose mortgages aren't all tied to parcels ---------


def test_equity_unknown_when_county_only_partly_searched(tmp_path: Path) -> None:
    """Our parcel carries no recorded mortgage, but its county's recorder has five mortgages and
    only one is tied to any parcel (under SEARCHED_SHARE): a senior loan could be untied to our
    parcel, so its equity is not known — it must not read clear."""

    def mtg(uid: str) -> dict[str, object]:
        return {"instrument_uid": uid, "doc_type": "MORTGAGE", "doc_type_raw": "MTG",
                "recorded_on": "2019-01-05", "principal_amount": 90000}  # fmt: skip

    # one mortgage tied to a parcel, four tied to none: 1 of 5 < SEARCHED_SHARE
    instruments = [mtg("tied"), *(mtg(f"u{i}") for i in range(4))]
    write_sources(tmp_path / "lake", {
        PARCELS: {
            "parcel": [{"parcel_uid": parcel(i), "jurisdiction": FIPS} for i in (1, 2)],
            "parcel_assessment": [
                {"parcel_uid": parcel(1), "tax_year": 2024, "appraised_total": 300000},
                {"parcel_uid": parcel(2), "tax_year": 2024, "appraised_total": 300000},
            ],
        },
        OR: {
            "instrument": instruments,
            # only the one tied mortgage names a parcel; the other four name none
            "instrument_parcel": [{"instrument_uid": "tied", "parcel_uid": parcel(2)}],
        }})  # fmt: skip
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    s = forensic.priority_stack(con, parcel(1))
    assert s["county_searched"] is False
    # no open mortgage is tied to our parcel, so today equity reads as the full value (clear);
    # with the gate it is unknown
    (eq,) = s["equity_by_value"]
    assert eq["value_less_open_mortgages"] is None  # fails today: reports 300000.0


# --- bug 3: an unconfirmed lien period is unknown, never a pass -----------------------------


@pytest.mark.parametrize(("lien_days_left", "expected"), [
    (None, "unknown"),  # fails today: the bug reads None as a pass
    (-5, "fail"),
    (100, "pass"),
])  # fmt: skip
def test_lien_recorded_needs_a_confirmed_period(lien_days_left: int | None, expected: str) -> None:
    r = {
        "grade": "A", "grade_rule": "recorded against parcel",
        "doc_type": "JUDGMENT", "recorded_on": date(2015, 1, 1),
        "lien_days_left": lien_days_left, "lien_until": date(2030, 1, 1),
    }  # fmt: skip
    cl = checks(r, None, rubric())
    lien = next(c for c in cl if c["check"] == "lien_recorded")
    assert lien["status"] == expected
