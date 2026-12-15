"""Building and land facts parse the same way for every roll."""

from __future__ import annotations

from equity.adapters.building import area_sqft, census_block, count, parcel_facts, year_built


def test_year_built_is_a_real_year_up_to_the_roll_year_plus_one() -> None:
    assert [year_built(v, 2026) for v in ("1978", 1978.0, "2027", "2028", "0", "", None)] == [
        1978, 1978, 2027, None, None, None, None]  # fmt: skip
    assert year_built("1599", None) is None and year_built("1978.5", 2026) is None


def test_counts_areas_and_blocks() -> None:
    assert [count(v) for v in ("3", "3.0", "2.5", "-1", "x", None, True)] == [
        3, 3, None, None, None, None, None]  # fmt: skip
    assert [area_sqft(v) for v in ("1,840", "1840.6", "0", "-4", "")] == [1840, 1841, 0, None,
                                                                          None]  # fmt: skip
    assert census_block(" 120779501001023 ") == "120779501001023"
    assert census_block("1207795010") is None and census_block("12077950100102A") is None


def test_parcel_facts_has_every_column() -> None:
    out = parcel_facts(roll_year=2026)
    assert set(out) == {"year_built", "effective_year_built", "living_sqft", "building_count",
                        "residential_units", "land_sqft", "census_block"}  # fmt: skip
    assert set(out.values()) == {None}
