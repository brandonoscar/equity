"""Row builders shared by the area-level adapters (V0039: area_fact, area_boundary).

Every area_fact row carries the same columns; these helpers fill the optional ones so each
adapter states only what its publisher gives, and every row has its domain key complete
(parent_geoid is part of it, NULL when the publisher has no parent area)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from equity.adapters.base import NormalizedRow
from equity.adapters.rows import RecordContext

DIGITS = 6  # ~0.1 m, as the flood polygons


def area_fact(
    ctx: RecordContext, *, geo_type: str, geoid: str, measure: str, unit: str,
    period_start: date, period_end: date, vintage: str, dataset: str, variable: str,
    value: float | None, moe: float | None = None, value_code: int | None = None,
    moe_code: int | None = None, parent_geoid: str | None = None, geo_name: str | None = None,
) -> NormalizedRow:  # fmt: skip
    return ctx.fact(
        "area_fact", geo_type=geo_type, geoid=geoid, parent_geoid=parent_geoid,
        geo_name=geo_name, measure=measure, value=value, moe=moe, value_code=value_code,
        moe_code=moe_code, unit=unit, period_start=period_start, period_end=period_end,
        vintage=vintage, dataset=dataset, publisher_variable=variable,
    )  # fmt: skip


def boundary_columns(rings: Sequence[Sequence[Sequence[float]]], datum: str) -> dict[str, Any]:
    """geom_rings (JSON, DIGITS decimals), vertex_count and bounding box of a polygon."""
    clean = [[[round(float(p[0]), DIGITS), round(float(p[1]), DIGITS)] for p in r]
             for r in rings if r]  # fmt: skip
    xs = [p[0] for r in clean for p in r]
    ys = [p[1] for r in clean for p in r]
    return {
        "coord_datum": datum,
        "geom_rings": json.dumps(clean, separators=(",", ":")),
        "vertex_count": len(xs),
        "xmin": min(xs), "ymin": min(ys), "xmax": max(xs), "ymax": max(ys),
    }  # fmt: skip


def fiscal_year_period(fy: int) -> tuple[date, date]:
    """A federal fiscal year: FY2026 runs 2025-10-01 through 2026-09-30."""
    return date(fy - 1, 10, 1), date(fy, 9, 30)


def month_period(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def number(v: Any) -> float | None:
    """A published number as a float; None for an empty or non-numeric cell."""
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None
