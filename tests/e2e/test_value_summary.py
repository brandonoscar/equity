"""Every value of a parcel with its basis, the spread per basis and the acreage (search
.show_parcel value_summary; Trey's answers Q16: never adjusted). Synthetic, pseudonymized."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from equity import search
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

ADDR = {"city": "TESTVILLE", "state": "OH", "zip5": "43001"}
WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "oh.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001"}],
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001",
                    "situs_address_id": "a1"}],
        "parcel_geometry": [{"parcel_uid": "39001-0001", "acres": 0.25}],
        "parcel_assessment": [{"parcel_uid": "39001-0001", "tax_year": 2024,
                               "appraised_total": 150000, "assessed_value": 52500},
                              {"parcel_uid": "39001-0001", "tax_year": 2025,
                               "appraised_total": 200000, "assessed_value": 70000}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR}],
    },
    "oh.testcounty.cama": {
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001"}],
        "parcel_geometry": [{"parcel_uid": "39001-0001", "acres": 0.24}],
        "parcel_assessment": [{"parcel_uid": "39001-0001", "tax_year": 2025,
                               "appraised_total": 180000}],
    },
    "oh.testcounty.deeds": {
        "instrument": [
            {"instrument_uid": "d1", "doc_type": "DEED", "recorded_on": "2019-04-01",
             "consideration": 160000},
            {"instrument_uid": "d2", "doc_type": "DEED", "recorded_on": "2021-04-01",
             "consideration": 400000},
            {"instrument_uid": "d3", "doc_type": "DEED", "recorded_on": "2022-04-01",
             "consideration": 10}],
        "instrument_parcel": [{"instrument_uid": "d1", "parcel_uid": "39001-0001"},
                              {"instrument_uid": "d2", "parcel_uid": "39001-0001"},
                              {"instrument_uid": "d2", "parcel_uid": "39001-0002"},
                              {"instrument_uid": "d3", "parcel_uid": "39001-0001"}],
    },
}  # fmt: skip


def test_every_value_with_its_basis_spread_and_acreage(tmp_path: Path) -> None:
    write_sources(tmp_path / "lake", WORLD)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    recs = search.show_parcel(con, "39001-0001")
    vs = recs[0]["value_summary"]
    assert all(r["value_summary"] == vs for r in recs)  # one summary per parcel
    # each source's latest appraisal and assessment; d2 conveys two lots, so it is no value
    # of this one; d3's nominal price is listed as stated (never filtered or adjusted here)
    got = sorted((v["basis"], v["source_id"], v["year"], v["value"]) for v in vs["values"])
    assert got == [
        ("appraised", "oh.testcounty.cama", 2025, 180000.0),
        ("appraised", "oh.testcounty.parcels", 2025, 200000.0),
        ("assessed", "oh.testcounty.parcels", 2025, 70000.0),
        ("sale_price", "oh.testcounty.deeds", 2019, 160000.0),
        ("sale_price", "oh.testcounty.deeds", 2022, 10.0),
    ]
    assert vs["by_basis"]["appraised"] == {"count": 2, "low": 180000.0, "high": 200000.0,
                                           "average": 190000.0, "spread": 20000.0,
                                           "years": [2025]}  # fmt: skip
    assert vs["by_basis"]["assessed"]["count"] == 1
    assert vs["by_basis"]["sale_price"]["years"] == [2019, 2022]
    # the acreage each geometry source states, as stated
    assert recs[0]["acres"] == [
        {"parcel_uid": "39001-0001", "source_id": "oh.testcounty.cama", "acres": 0.24},
        {"parcel_uid": "39001-0001", "source_id": "oh.testcounty.parcels", "acres": 0.25},
    ]
