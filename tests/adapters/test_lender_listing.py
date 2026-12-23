"""The lender a tax roll names (adapters/lender_listing.py, V0061): the written rules, the row a
parcel adapter emits, config checks, and the four sources' recorded fixtures (offline)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.lender_listing import LenderListing, lender_listing
from equity.adapters.registry import by_source_id
from equity.adapters.state_parcels import StateConfigError, adapter_for, load_config

from .test_state_parcels import _cfg, _rows

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
SOURCES = {
    "ny.local_rolls.parcels": "bank",
    "oh.cuyahoga.parcels": "lender",
    "oh.stark.parcels": "MORTGAGE_COMPANY",
    "dc.statewide.parcels": "MORTGAGECO",
}


def _spec(source_id: str) -> LenderListing:
    spec = by_source_id(source_id).config.lender_listing  # type: ignore[attr-defined]
    assert isinstance(spec, LenderListing)
    return spec


@pytest.mark.parametrize(("source_id", "raw", "want"), [
    ("oh.cuyahoga.parcels", "COTALITY", ("COTALITY", "tax_service")),
    ("oh.cuyahoga.parcels", "LERETA", ("LERETA", "tax_service")),
    ("oh.cuyahoga.parcels", "CORELOGIC COMMERCIAL", ("CORELOGIC COMMERCIAL", "tax_service")),
    ("oh.cuyahoga.parcels", "WELLS FARGO MORTGAGE RE TAX SERVICE",
     ("WELLS FARGO MORTGAGE RE TAX SERVICE", "tax_service")),
    ("oh.cuyahoga.parcels", "NO LENDER", ("NO LENDER", "none_stated")),
    ("oh.cuyahoga.parcels", "FIRST NATL BANK OF PENNSYLVANIA",
     ("FIRST NATL BANK OF PENNSYLVANIA", "lender_name")),
    ("oh.cuyahoga.parcels", "OHIO CATHOLIC FCU", ("OHIO CATHOLIC FCU", "lender_name")),
    ("oh.cuyahoga.parcels", "CITY OF CLEVELAND LAND BANK",
     ("CITY OF CLEVELAND LAND BANK", "other_name")),
    ("oh.cuyahoga.parcels", "GARFIELD HEIGHTS LANDBANK",
     ("GARFIELD HEIGHTS LANDBANK", "other_name")),
    ("oh.cuyahoga.parcels", "CLEVELAND METROPARKS", ("CLEVELAND METROPARKS", "other_name")),
    ("oh.cuyahoga.parcels", "ELECTRONIC TAX BILLS - TREASURER'S OFFICE", None),
    ("oh.cuyahoga.parcels", "UNDELIVERABLE TAX BILL", None),
    ("oh.cuyahoga.parcels", None, None),
    ("oh.cuyahoga.parcels", "  ", None),
    ("oh.stark.parcels", "LERETA TEXAS OPERATIONS (INDUSTRY CONSULTING GROUP)",
     ("LERETA TEXAS OPERATIONS (INDUSTRY CONSULTING GROUP)", "tax_service")),
    ("oh.stark.parcels", "VETERANS UNITED HOME LOANS",
     ("VETERANS UNITED HOME LOANS", "lender_name")),
    ("oh.stark.parcels", "NATIONAL TAX SEARCH/CORELOGIC COMMERCIAL",
     ("NATIONAL TAX SEARCH/CORELOGIC COMMERCIAL", "tax_service")),
    ("oh.stark.parcels", "FARM CREDIT MID AMERICA", ("FARM CREDIT MID AMERICA", "lender_name")),
    ("oh.stark.parcels", "COVIUS", ("COVIUS", "other_name")),
    ("dc.statewide.parcels", "LERETA LLC", ("LERETA LLC", "tax_service")),
    ("dc.statewide.parcels", "TESTOWNER, PAT", ("TESTOWNER, PAT", "other_name")),
    # New York prints each town's own codes: only a tax service's name is read as one
    ("ny.local_rolls.parcels", "0900030", ("0900030", "code")),
    ("ny.local_rolls.parcels", "Corelogic", ("Corelogic", "tax_service")),
    ("ny.local_rolls.parcels", "CORELGC", ("CORELGC", "code")),
    ("ny.local_rolls.parcels", "BANK", ("BANK", "code")),
    ("ny.local_rolls.parcels", "999", ("999", "code")),
    ("ny.local_rolls.parcels", "C080370", ("C080370", "code")),
    ("ny.local_rolls.parcels", "0000000", None),
    ("ny.local_rolls.parcels", "C000000", None),
    ("ny.local_rolls.parcels", "C", None),
    ("ny.local_rolls.parcels", "none", None),
    ("ny.local_rolls.parcels", "00-0000", None),
])  # fmt: skip
def test_a_value_is_sorted_by_the_written_rules(
    source_id: str, raw: str | None, want: tuple[str, str] | None
) -> None:
    assert _spec(source_id).read(raw) == want


def test_a_numeric_code_column_reads_as_text() -> None:
    spec = lender_listing({"field": "B", "values": "codes"})
    assert spec.read(58) == ("58", "code") and spec.read("0") == ("0", "code")


def test_the_adapter_emits_one_listing_per_parcel(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, lender_listing={
        "field": "LENDER", "values": "names", "none_values": ["NO LENDER"]})))  # fmt: skip
    assert "LENDER" in cls.fields and "LENDER" in cls.pii_fields
    out = _rows(cls, [
        {"OID": 1, "PID": "1", "CO": "061", "OWN": "ANN LEE", "TV": 9, "LENDER": " LERETA  LLC "},
        {"OID": 2, "PID": "2", "CO": "061", "OWN": "BOB RAY", "TV": 9, "LENDER": "No Lender"},
        {"OID": 3, "PID": "3", "CO": "061", "OWN": "CAM FOX", "TV": 9, "LENDER": None},
    ])  # fmt: skip
    rows = [r for t, r in out if t == "parcel_lender_listing"]
    assert [(r["parcel_uid"], r["listed_as"], r["listing_kind"], r["source_field"], r["tax_year"])
            for r in rows] == [
        ("54061-1", "LERETA LLC", "tax_service", "LENDER", 2025),
        ("54061-2", "No Lender", "none_stated", "LENDER", 2025),
    ]  # fmt: skip
    # it is never written as a mortgage
    assert not [t for t, _ in out if t.startswith("instrument")]


def test_a_config_without_the_block_emits_nothing(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path)))
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "OWN": "ANN LEE", "LENDER": "LERETA"}])
    assert "parcel_lender_listing" not in {t for t, _ in out}
    assert cls.fixture_placeholders() == ()


@pytest.mark.parametrize(("spec", "message"), [
    ("LENDER", "is a mapping"),
    ({"field": "L"}, "needs field and values"),
    ({"field": "L", "values": "guesses"}, "needs field and values"),
    ({"field": "L", "values": "names", "nones": []}, "unknown keys"),
])  # fmt: skip
def test_config_is_checked(tmp_path: Path, spec: Any, message: str) -> None:
    with pytest.raises(StateConfigError, match=message):
        load_config(_cfg(tmp_path, lender_listing=spec))


@pytest.mark.parametrize(("source_id", "field"), sorted(SOURCES.items()))
def test_recorded_fixtures_carry_the_column(source_id: str, field: str) -> None:
    cls = by_source_id(source_id)
    (path,) = sorted((FIX / source_id).glob("*.json"))
    body = path.read_bytes()
    raw = [a.get(field) for a in json.loads(body)["attributes"]]
    fetched = Fetched(source_id, "fixture", AT, 200, body, "application/json")
    rows = [r.row for r in cls().normalize(fetched) if r.table == "parcel_lender_listing"]
    assert rows and len(rows) <= sum(1 for v in raw if v and str(v).strip())
    assert {r["source_field"] for r in rows} == {field}
    assert all(r["tax_year"] and r["observed_on"] == AT.date() for r in rows)
