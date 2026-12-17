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


HISTORY: dict[str, dict[str, list[dict[str, Any]]]] = {
    "oh.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001"}],
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001"}],
        "parcel_assessment": [{"parcel_uid": "39001-0001", "tax_year": 2024,
                               "appraised_total": 150000, "assessed_value": 0,
                               "appraised_land": 40000, "appraised_bldg": 0}],
    },
    "oh.testcounty.estimates": {
        "value_estimate": [{"parcel_uid": "39001-0001", "basis": "broker_opinion",
                            "provider": "TESTPROVIDER", "as_of": "2025-03-01",
                            "value": 210000}],
    },
    "oh.testcounty.transfers": {
        "ownership_period": [{"parcel_uid": "39001-0001", "party_id": "o9",
                              "valid_from": "2019-04-01", "sale_price": 160000,
                              "deed_book": "12", "deed_page": "34"}],
    },
    "oh.testcounty.deeds": {
        "instrument": [{"instrument_uid": "d1", "doc_type": "DEED",
                        "recorded_on": "2020-05-01", "consideration": 170000}],
        "instrument_parcel": [{"instrument_uid": "d1", "parcel_uid": "39001-0001"}],
    },
}  # fmt: skip


def test_value_history_every_year_with_basis_and_field(tmp_path: Path) -> None:
    write_sources(tmp_path / "lake", HISTORY)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    rec = search.show_parcel(con, "39001-0001")[0]
    got = [(h["year"], h["basis"], h["source_id"], h["value"], h["year_of"], h["source_field"])
           for h in rec["values_by_year"]]  # fmt: skip
    # an assessed total of 0 is missing (never a $0 value); a 0 improvement value is as given
    assert got == [
        (2025, "broker_opinion", "oh.testcounty.estimates", 210000.0, "as_of",
         "value_estimate.value"),
        (2024, "appraised", "oh.testcounty.parcels", 150000.0, "tax_year",
         "parcel_assessment.appraised_total"),
        (2024, "appraised_improvement", "oh.testcounty.parcels", 0.0, "tax_year",
         "parcel_assessment.appraised_bldg"),
        (2024, "appraised_land", "oh.testcounty.parcels", 40000.0, "tax_year",
         "parcel_assessment.appraised_land"),
        (2020, "sale_price", "oh.testcounty.deeds", 170000.0, "sale_date",
         "instrument.consideration"),
        (2019, "sale_price", "oh.testcounty.transfers", 160000.0, "sale_date",
         "ownership_period.sale_price"),
    ]  # fmt: skip
    est = rec["values_by_year"][0]
    assert est["provider"] == "TESTPROVIDER" and str(est["dated"]) == "2025-03-01"
    deed = next(h for h in rec["values_by_year"] if h["source_id"] == "oh.testcounty.deeds")
    assert deed["ref"] == "oh.testcounty.deeds:d1"
    latest = rec["value_summary"]["latest_year"]
    assert latest["sale_price"] == {"year": 2020, "count": 1, "sources": ["oh.testcounty.deeds"],
                                    "low": 170000.0, "high": 170000.0, "spread": 0.0}  # fmt: skip
    assert "assessed" not in latest
    # SQL clients get the same rows (without deed prices) from the view
    view = con.execute("SELECT year, basis, source_id, value FROM v_value_history "
                       "WHERE parcel_uid = '39001-0001' "
                       "ORDER BY year DESC, basis").fetchall()  # fmt: skip
    assert view == [(r[0], r[1], r[2], r[3]) for r in got if r[5] != "instrument.consideration"]
