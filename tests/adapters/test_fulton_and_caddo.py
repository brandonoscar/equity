"""Two sources whose committed configs once dropped most of what they fetched: sale dates printed
M/D/YYYY (Fulton County, OH) and homestead flags on a roll without values (Caddo Parish, LA)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched
from equity.adapters.registry import REGISTRY

FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters"
READ = datetime(2026, 12, 28, tzinfo=UTC)


def _rows(source_id: str) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    (cls,) = [c for c in REGISTRY if c.source_id == source_id]
    (path,) = (FIXTURES / source_id).glob("*.json")
    body = path.read_bytes()
    got = Fetched(source_id, path.as_uri(), READ, 200, body, "application/json")
    return json.loads(body), [(r.table, dict(r.row)) for r in cls().normalize(got)]


def test_every_fulton_sale_is_kept_on_its_own_day() -> None:
    raw, out = _rows("oh.fulton.property_sales")
    sales = {(r["PARCELID"], r["SaleDate"]) for r in raw["rows"]}
    days = Counter(datetime.strptime(d, "%m/%d/%Y").replace(tzinfo=UTC).date() for _, d in sales)
    assert Counter(r["recorded_on"] for t, r in out if t == "instrument") == days


def test_caddo_homestead_flags_are_kept_without_a_value() -> None:
    raw, out = _rows("la.caddo.parcels")
    flags = Counter(r["HOMESTEAD"] == "Yes" for r in raw["attributes"])
    rows = [r for t, r in out if t == "parcel_assessment"]
    assert Counter(r["homestead"] for r in rows) == flags and flags[True]
    assert {(r["tax_year"], r["valid_from"]) for r in rows} == {(2026, date(2026, 12, 28))}
    assert all(r["appraised_total"] is None and r["assessed_value"] is None for r in rows)
