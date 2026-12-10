"""Building and land facts from assessment rolls, parsed the same way for every source.

Each function returns None for a blank or unreadable value, never a guess:
  year_built      a four-digit year from 1600 through the roll's own year + 1 (a roll lists
                  buildings finished after its valuation date); 0 and placeholders -> None
  count           a whole number >= 0 ('3', '3.0'); a fraction or a negative -> None
  area_sqft       a number >= 0, rounded to whole square feet
  census_block    digits only, 15 (a 2010/2020 block GEOID) or more; anything else -> None
"""

from __future__ import annotations

import re
from typing import Any

PARCEL_COLUMNS = ("year_built", "effective_year_built", "living_sqft", "building_count",
                  "residential_units", "land_sqft", "census_block")  # fmt: skip


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).replace(",", "").strip()
    try:
        n = float(text)
    except ValueError:
        return None
    return n if n == n and n >= 0 else None  # NaN and negatives are no value


def year_built(value: Any, roll_year: int | None) -> int | None:
    n = _number(value)
    if n is None or n != int(n):
        return None
    year = int(n)
    latest = (roll_year or 9999) + 1
    return year if 1600 <= year <= latest else None


def count(value: Any) -> int | None:
    n = _number(value)
    return int(n) if n is not None and n == int(n) else None


def area_sqft(value: Any) -> int | None:
    n = _number(value)
    return round(n) if n is not None else None


def census_block(value: Any) -> str | None:
    text = re.sub(r"\s", "", str(value or ""))
    return text if re.fullmatch(r"\d{15,}", text) else None


def parcel_facts(
    *,
    roll_year: int | None,
    year_built_raw: Any = None,
    effective_year_built_raw: Any = None,
    living_sqft_raw: Any = None,
    building_count_raw: Any = None,
    residential_units_raw: Any = None,
    land_sqft_raw: Any = None,
    census_block_raw: Any = None,
) -> dict[str, Any]:
    """The parcel-row columns for one roll record (every key present, None where unknown)."""
    return {
        "year_built": year_built(year_built_raw, roll_year),
        "effective_year_built": year_built(effective_year_built_raw, roll_year),
        "living_sqft": area_sqft(living_sqft_raw),
        "building_count": count(building_count_raw),
        "residential_units": count(residential_units_raw),
        "land_sqft": area_sqft(land_sqft_raw),
        "census_block": census_block(census_block_raw),
    }
