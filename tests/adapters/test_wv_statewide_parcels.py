"""WV statewide parcel adapter on its recorded (pseudonymized) fixture, plus edge cases."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.wv.statewide_parcels import (
    FIELDS,
    WVStatewideParcels,
    address_row,
    choose_row,
    situs_row,
    valid_from_for,
)

FIXTURE = (
    Path(__file__).parents[1]
    / "fixtures/adapters/wv.statewide.parcels/county_number-31_limit-25.json"
)
AT = datetime(2026, 11, 15, 12, tzinfo=UTC)


def fetched(content: bytes) -> Fetched:
    return Fetched("wv.statewide.parcels", "fixture://wv", AT, 200, content, "application/json")


def rows(content: bytes) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in WVStatewideParcels().normalize(fetched(content))]


def test_fixture_normalizes_to_expected_tables() -> None:
    out = rows(FIXTURE.read_bytes())
    counts = Counter(t for t, _ in out)
    assert counts["source_record"] == counts["parcel"] == 25
    assert counts["parcel_assessment"] == 25
    assert counts["owner_snapshot"] == counts["party"] >= 25
    parcels = {r["parcel_uid"] for t, r in out if t == "parcel"}
    assert "54061-140024000400010000" in parcels
    assert all(p.startswith("54061-") for p in parcels)


def test_fixture_values_and_rules() -> None:
    out = rows(FIXTURE.read_bytes())
    a = next(r for t, r in out if t == "parcel_assessment"
             and r["parcel_uid"] == "54061-140024000400010000")  # fmt: skip
    assert a["appraised_total"] == "176200.00"
    assert a["tax_year"] == 2026
    assert a["valid_from"] == date(2026, 1, 1)  # config: tax_year_jan1
    snap = next(r for t, r in out if t == "owner_snapshot")
    assert snap["observed_on"] == date(2026, 11, 15)
    orgs = [r for t, r in out if t == "party" and r["party_kind"] == "org"]
    assert any(r["org_form"] == "LLC" for r in orgs)
    assert all(r["raw_name"].startswith("TESTOWNER") for t, r in out if t == "party")


def test_party_ids_are_stable_across_fetches() -> None:
    first = {r["party_id"] for t, r in rows(FIXTURE.read_bytes()) if t == "party"}
    later_fetch = Fetched("wv.statewide.parcels", "fixture://wv2", datetime(2027, 1, 1, tzinfo=UTC),
                          200, FIXTURE.read_bytes(), "application/json")  # fmt: skip
    later = list(WVStatewideParcels().normalize(later_fetch))
    assert first == {r.row["party_id"] for r in later if r.table == "party"}


def _attrs(**kw: Any) -> dict[str, Any]:
    base = {f: None for f in FIELDS}
    base.update({"ID": 1, "CleanParcelID": "3101000012", "CountyCode": 31, "ParcelID": "01000012",
                 "DistrictCode": 1, "Map": "0000", "ParcelNumber": "12", "Suffix": "", "Cards": 1,
                 "TaxYear": 2026})  # fmt: skip
    base.update(kw)
    return base


def test_duplicate_parcel_rows_pick_the_carded_row_deterministically() -> None:
    stub = _attrs(ID=5, Cards=0, TotalAppraisal=0, ParcelID="010000000012")
    real = _attrs(ID=9, Cards=1, TotalAppraisal=5000)
    assert choose_row([stub, real])["ID"] == 9
    assert choose_row([real, stub])["ID"] == 9
    assert choose_row([_attrs(ID=7, Cards=0), _attrs(ID=3, Cards=0)])["ID"] == 3
    body = json.dumps({"layer": "x", "where": "y", "attributes": [stub, real]}).encode()
    totals = [r["appraised_total"] for t, r in rows(body) if t == "parcel_assessment"]
    assert totals == ["5000.00"]


def test_negative_appraisal_is_an_issue_not_a_value() -> None:
    attrs = _attrs(LandAppraisal=-1200, BuildingAppraisal=800, TotalAppraisal=-400)
    body = json.dumps({"layer": "x", "where": "y", "attributes": [attrs]}).encode()
    out = rows(body)
    a = next(r for t, r in out if t == "parcel_assessment")
    assert (a["appraised_land"], a["appraised_bldg"], a["appraised_total"]) == (
        None,
        "800.00",
        None,
    )
    issue = next(r for t, r in out if t == "data_issue")
    assert issue["issue_code"] == "negative_amount"
    assert issue["detail"] == {"LandAppraisal": "-1200.00", "TotalAppraisal": "-400.00"}


def test_rows_without_owner_tax_year_or_parcel_id() -> None:
    body = json.dumps({"layer": "x", "where": "y", "attributes": [
        _attrs(TaxYear=None, ParcelID=None), _attrs(CleanParcelID=None)]}).encode()  # fmt: skip
    out = rows(body)
    assert Counter(t for t, _ in out) == Counter({"source_record": 1, "parcel": 1})
    assert next(r for t, r in out if t == "parcel")["parid_raw"] == "01000012"


def test_address_rows() -> None:
    assert address_row(_attrs()) is None
    a = address_row(_attrs(OwnerAddress1="PO Box 12", OwnerAddress2="Apt. 3",
                           OwnerCity="Morgantown", OwnerStateCode="WV",
                           OwnerZipCode="26505-1234"))  # fmt: skip
    assert a is not None
    assert (a["line1"], a["line2"], a["zip5"]) == ("PO BOX 12 APT 3", None, "26505")
    assert a["norm_key"] == "PO BOX 12 APT 3|MORGANTOWN|WV|26505"


def _owner(line3: str, **kw: Any) -> str | None:
    a = address_row(_attrs(OwnerAddress2="12 Oak St", OwnerAddress3=line3, OwnerCity="Morgantown",
                           OwnerStateCode="WV", OwnerZipCode="26505", **kw))  # fmt: skip
    assert a is not None
    assert (a["city"], a["state"], a["zip5"]) == ("MORGANTOWN", "WV", "26505")
    line: str | None = a["line1"]
    return line


def test_the_owners_city_line_is_not_kept_in_the_street() -> None:
    for city_line in ("MORGANTOWN WV 26505", "MORGANTOWN, WV  26505-1234", "Morgantown", "",
                      "MORGANTOWN WV", "MORGANTOWN 26505"):  # fmt: skip
        assert _owner(city_line) == "12 OAK ST"
    # Anything the city, state and ZIP columns do not say stays.
    assert _owner("MORGANTOWN MALL UNIT 4") == "12 OAK ST MORGANTOWN MALL UNIT 4"
    assert _owner("MORGANTOWN WV 26501") == "12 OAK ST MORGANTOWN WV 26501"
    assert _owner("APT 3") == "12 OAK ST APT 3"
    alone = address_row(_attrs(OwnerAddress3="ELKINS WV 26241", OwnerCity="ELKINS",
                               OwnerStateCode="WV", OwnerZipCode="26241"))  # fmt: skip
    assert alone is not None
    assert (alone["line1"], alone["norm_key"]) == (None, "|ELKINS|WV|26241")


def test_the_city_line_is_read_when_the_city_columns_are_blank() -> None:
    a = address_row(_attrs(OwnerAddress2="12 Oak St", OwnerAddress3="ELKINS WV 26241-0001"))
    assert a is not None and a["norm_key"] == "12 OAK ST|ELKINS|WV|26241"
    # One line that holds the street too is not taken apart.
    b = address_row(_attrs(OwnerAddress3="12 OAK ST ELKINS WV 26241"))
    assert b is not None and (b["line1"], b["zip5"]) == ("12 OAK ST ELKINS WV 26241", None)


def _situs(**kw: Any) -> tuple[Any, ...] | None:
    a = situs_row(_attrs(**kw))
    return None if a is None else (a["line1"], a["city"], a["state"], a["zip5"])


SAMS = {"SAMSAddress": "120 Test Ridge Rd", "SAMSCity": "Elkins", "SAMSZip": "26241"}


def test_the_property_keeps_its_own_address() -> None:
    oak = {"PhysicalNumber": 14, "PhysicalStreet": "TEST OAK", "PhysicalSuffix": "ST"}
    assert _situs(**oak) == ("14 TEST OAK ST", None, "WV", None)
    assert _situs(**oak, PhysicalDirection="N", PhysicalCity="ELKINS", PhysicalZip="26241") == (
        "14 N TEST OAK ST", "ELKINS", "WV", "26241")  # fmt: skip
    # Two different house numbers are not mixed.
    assert _situs(**oak, **SAMS) == ("14 TEST OAK ST", None, "WV", None)
    # The assessor's city column sometimes holds a street, the state or a dot.
    for wrong in ("TEST DRIVE", "PENNSYLVANIA AVENUE", ".", "WV 26241"):
        assert _situs(**oak, PhysicalCity=wrong) == ("14 TEST OAK ST", None, "WV", None)
    assert _situs(**oak, PhysicalCity="NITRO WV") == ("14 TEST OAK ST", "NITRO", "WV", None)


def test_the_same_house_number_takes_the_911_spelling() -> None:
    ave = {"PhysicalNumber": 120, "PhysicalStreet": "TEST", "PhysicalSuffix": "AVE",
           "PhysicalCity": "TEST DR"}  # fmt: skip
    sams = {**SAMS, "SAMSAddress": "120 TEST AVE SE"}
    assert _situs(**ave, **sams) == ("120 TEST AVE SE", "ELKINS", "WV", "26241")
    # A unit or a half only the 911 address has is one of several: the parcel's line stays.
    for part in ("120 TEST AVE UNIT 4", "120 1/2 TEST AVE", "120 TEST AVE APT B"):
        assert _situs(**ave, **{**SAMS, "SAMSAddress": part}) == (
            "120 TEST AVE", "ELKINS", "WV", "26241")  # fmt: skip


def test_what_is_a_house_number() -> None:
    whole = ("120 TEST RIDGE RD", "ELKINS", "WV", "26241")
    for road in ("5 MILE RD", "15 MILE FORK RD", "22/2", "25 100 RT", "4 BOX 100 RT", "100 N",
                 "2ND AVE", "0 TEST LN"):  # fmt: skip
        assert _situs(PhysicalStreet=road, **SAMS) == whole
    for house in ("33 TEST LN", "33 2ND AVE", "33 1/2 TEST LN", "33 C ST", "33A TEST LN",
                  "1200 MILE FORK RD", "33 N TEST ST", "33 W 7TH ST", "33 G & E TEST"):  # fmt: skip
        assert _situs(PhysicalStreet=house, **SAMS) == (
            house.replace("/", " "), None, "WV", None)  # fmt: skip


def test_the_911_address_is_used_when_the_assessor_has_no_house_number() -> None:
    road = {"PhysicalStreet": "TEST RIDGE", "PhysicalSuffix": "RD"}
    whole = ("120 TEST RIDGE RD", "ELKINS", "WV", "26241")
    assert _situs(**SAMS) == _situs(**road, **SAMS) == whole
    assert _situs(**road, **SAMS, PhysicalNumber=0) == whole
    # With no house number anywhere the road is kept, and a 911 road is not put in its place.
    assert _situs(**road) == ("TEST RIDGE RD", None, "WV", None)
    assert _situs(**road, SAMSAddress="OTHER RD", SAMSZip="26241") == _situs(**road)
    assert _situs() is None
    assert _situs(PhysicalCity="ELKINS", PhysicalZip="26241") is None


def test_a_parcel_points_at_its_address_row() -> None:
    attrs = _attrs(PhysicalNumber=14, PhysicalStreet="TEST OAK", PhysicalSuffix="ST")
    out = rows(json.dumps({"layer": "x", "where": "y", "attributes": [attrs]}).encode())
    (parcel,) = [r for t, r in out if t == "parcel"]
    (address,) = [r for t, r in out if t == "address"]
    assert parcel["situs_address_id"] == address["address_id"]
    assert [t for t, _ in out].index("address") < [t for t, _ in out].index("parcel")


def test_valid_from_rules() -> None:
    assert valid_from_for(2026, "tax_year_jan1") == date(2026, 1, 1)
    assert valid_from_for(2026, "prior_july1") == date(2025, 7, 1)
    with pytest.raises(ValueError, match="unknown"):
        valid_from_for(2026, "guess")


def test_where_rejects_bad_county() -> None:
    assert WVStatewideParcels().where(FetchRequest({"county_number": "31"})) == "CountyCode=31"
    with pytest.raises(ValueError, match="1-55"):
        WVStatewideParcels().where(FetchRequest({"county_number": "56"}))


def test_partitions_cover_all_55_counties() -> None:
    plan = list(WVStatewideParcels().partitions())
    assert len(plan) == 55
    assert plan[30] == {"county_number": "31"}
