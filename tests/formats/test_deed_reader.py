"""Deed / sale reader (config/deeds, the second most-used reader): the grantor (who conveys),
the grantee (who receives), the recorded date, the consideration (the price), and the parcel.
Swapping the seller and buyer fields must swap the grantor and grantee."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ._harness import deed_facts, instruments, parcel_uids, parties_by_role, write_cfg

BASE: dict[str, Any] = {
    "source_id": "zz.format.deeds", "state": "VT", "api": "arcgis",
    "layer_url": "https://l.test/FeatureServer/0", "date_field": "rec", "uid": "doc",
    "doc_type": "DEED", "doc_type_raw": "test deed", "consideration": "price",
    "date_format": {"rec": "ymd"},
    "parties": [{"role": "grantor", "name": "seller"}, {"role": "grantee", "name": "buyer"}],
    "parcel": {"kind": "pin", "field": "span", "county_fips": "50027"},
    "terms": {"summary": "s", "checked_on": "2026-12-11", "cost_model": "free"},
}  # fmt: skip

DEED_ROW = {"doc": "D1", "rec": 20200103, "price": "250000",
            "seller": "TESTSELLER A", "buyer": "TESTBUYER B", "span": "12345"}  # fmt: skip


def test_deed_fields(tmp_path: Path) -> None:
    out = deed_facts(write_cfg(tmp_path, BASE), [DEED_ROW])

    (inst,) = instruments(out)
    assert inst["instrument_number"] == "D1"
    assert inst["doc_type"] == "DEED"
    assert inst["consideration"] == Decimal("250000")
    assert inst["recorded_on"] == date(2020, 1, 3)
    assert parcel_uids(out) == ["50027-12345"]

    roles = parties_by_role(out)
    assert roles["grantor"] == ["TESTSELLER A"]  # who conveys
    assert roles["grantee"] == ["TESTBUYER B"]  # who receives


def test_swapping_seller_and_buyer_swaps_grantor_and_grantee(tmp_path: Path) -> None:
    right = parties_by_role(deed_facts(write_cfg(tmp_path, BASE), [DEED_ROW]))
    swapped_cfg = write_cfg(
        tmp_path,
        BASE,
        parties=[{"role": "grantor", "name": "buyer"}, {"role": "grantee", "name": "seller"}],
    )
    wrong = parties_by_role(deed_facts(swapped_cfg, [DEED_ROW]))
    assert wrong["grantor"] == right["grantee"]
    assert wrong["grantee"] == right["grantor"]
    assert wrong["grantor"] != right["grantor"]
