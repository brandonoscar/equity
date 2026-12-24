"""V0048 sale facts: what a sales file or a transfer declaration says about a sale (qualified
flag, validity code, parcel count, PTAX lines 15 and 10b/10d/10e) kept as instrument_fact rows,
copied as given."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.deeds import DEEDS_DIR, deed_adapter_for, load_deed_config
from equity.adapters.liens import LIENS_DIR, LienConfigError, lien_adapter_for, load_lien_config

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "adapters"
AT = datetime(2026, 12, 14, tzinfo=UTC)


def _facts(source_id: str, edit: Any = None) -> list[dict[str, Any]]:
    deed = (DEEDS_DIR / f"{source_id}.yaml").exists()
    cls = (deed_adapter_for(load_deed_config(DEEDS_DIR / f"{source_id}.yaml")) if deed
           else lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml")))  # fmt: skip
    out: list[dict[str, Any]] = []
    for path in sorted((FIX / source_id).glob("*.json")):
        body = json.loads(path.read_bytes())
        if edit:
            edit(body["rows"])
        fetched = Fetched(source_id, path.as_uri(), AT, 200, json.dumps(body).encode(),
                          "application/json")  # fmt: skip
        out += [dict(r.row) for r in cls().normalize(fetched) if r.table == "instrument_fact"]
    return out


def test_stark_keeps_arms_length_flag_validity_and_parcel_count_as_given() -> None:
    facts = _facts("oh.stark.property_sales")
    by = Counter((f["fact"], f["value_text"] or f["value_num"]) for f in facts)
    assert by[("sale_qualified", "Yes")] and by[("sale_qualified", "No")]
    assert by[("sale_validity", "H-UNQUALIFIED - FORCED SALE")] == 1
    counts = {f["value_num"] for f in facts if f["fact"] == "parcels_in_sale"}
    assert Decimal(20) in counts and Decimal(1) in counts
    assert all(f["source_field"] in {"ARMS_LENGTH", "SALE_VALIDITY", "NUMBER_OF_PARCELS"}
               for f in facts)  # fmt: skip


@pytest.mark.parametrize(
    ("source_id", "fact", "value"),
    [
        ("ct.cama.sales", "sale_qualified", "Q"),
        ("mn.isanti.parcel_sales", "multi_parcel_sale", "Y"),
        ("oh.clermont.property_sales", "sale_validity", "LIQUIDATION/FORECLOSURE"),
        ("oh.franklin.transfers_010", "sale_qualified", "T"),
        ("dc.otr.property_sales", "sale_validity", "03"),
        ("pa.allegheny.property_sales", "sale_validity", "LOVE AND AFFECTION SALE"),
        ("va.fairfax.real_estate_sales", "sale_validity", "Valid and verified sale"),
        ("va.roanoke_county.last_sale", "sale_validity", "GIFT"),
        ("tx.williamson.cad_last_transfer", "sale_validity", "VALID"),
        ("nv.clark.property_sales", "sale_validity", "UR"),
    ],
)
def test_sales_files_keep_their_flags(source_id: str, fact: str, value: str) -> None:
    assert (fact, value) in {(f["fact"], f["value_text"]) for f in _facts(source_id)}


def test_ptax_stores_checked_boxes_and_mortgages_above_zero_only() -> None:
    facts = _facts("il.ptax.transfers")
    assert [(f["fact"], f["value_text"]) for f in facts] == [("related_party_sale", "True")]

    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["line_15_outstanding_mortgage"] = "182500.0"
        rows[0]["line_10e_sale_in_lieu_of"] = True

    facts = _facts("il.ptax.transfers", edit)
    money = [f for f in facts if f["fact"] == "outstanding_mortgage"]
    assert [(f["value_num"], f["value_text"]) for f in money] == [(Decimal("182500.0"), None)]
    assert ("sale_in_lieu_of_foreclosure", "True") in {(f["fact"], f["value_text"]) for f in facts}
    assert not any(f["fact"] == "court_ordered_sale" for f in facts)


def test_a_fact_spec_needs_a_field(tmp_path: Path) -> None:
    text = (LIENS_DIR / "il.ptax.transfers.yaml").read_text()
    bad = tmp_path / "il.ptax.transfers.yaml"
    bad.write_text(text.replace("{field: line_10d_court_ordered_sale, omit: [false]}",
                                "{omit: [false]}"))  # fmt: skip
    with pytest.raises(LienConfigError, match="needs a field"):
        load_lien_config(bad)


@pytest.mark.parametrize(
    ("source_id", "fact", "value"),
    [
        ("oh.columbus.building_permits", "permit_status", "Final Inspection Approved"),
        ("oh.columbus.building_permits", "square_feet", Decimal(1200)),
        ("tx.austin.construction_permits", "work_class", "Addition and Remodel"),
        ("or.portland.residential_permits", "units_added", Decimal(9)),
        ("hi.honolulu.building_permits", "units_removed", Decimal(0)),
        ("co.boulder.rental_licenses", "dwelling_units", Decimal(3)),
        ("fl.miami_dade.building_permits", "dwelling_units", Decimal(48)),
        ("ca.san_francisco.building_permits", "dwelling_units", Decimal(3)),
        ("nv.las_vegas.short_term_rentals", "permit_status", "Delinquent"),
        ("ny.nyc.dob_permits", "work_class", "Sidewalk Shed"),
    ],
)
def test_permits_and_registrations_keep_status_work_and_units(
    source_id: str, fact: str, value: str | Decimal
) -> None:
    got = {(f["fact"], f["value_text"] if f["value_text"] is not None else f["value_num"])
           for f in _facts(source_id)}  # fmt: skip
    assert (fact, value) in got


def test_maryland_transfers_keep_the_mortgage_as_a_fact_of_the_sale() -> None:
    """SDAT lists a mortgage with each of an account's three transfers. It is kept on the deed,
    never as a MORTGAGE instrument: the older two are former owners' loans, SDAT records no
    payoff, and equity math would subtract them."""
    for n, amounts in ((1, {71910, 295600, 38000, 16000, 90000}), (2, {51000, 59000, 12000}),
                       (3, {95000})):  # fmt: skip
        sid = f"md.sdat.transfers_{n}"
        cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{sid}.yaml"))
        path = FIX / sid / "limit-40_year-2006.json"
        fetched = Fetched(sid, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        out = [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
        deeds = {r["instrument_uid"] for t, r in out if t == "instrument"}
        assert {r["doc_type"] for t, r in out if t == "instrument"} == {"DEED"}
        facts = [r for t, r in out if t == "instrument_fact"]
        assert {r["fact"] for r in facts} == {"sale_mortgage"}
        assert {int(r["value_num"]) for r in facts} == amounts  # 0 is SDAT's blank: no row
        assert {r["instrument_uid"] for r in facts} <= deeds
