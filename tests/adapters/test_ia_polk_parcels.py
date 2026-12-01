"""Polk County (IA) parcels: four Auditor tables joined on the parcel number."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.ia.polk_parcels import (
    PolkCountyParcels,
    assessment,
    situs_address,
    township_ranges,
)

PID = "792426357022"


def _fetched(body: dict[str, object]) -> Fetched:
    return Fetched("ia.polk.parcels", "x", datetime(2026, 12, 1, tzinfo=UTC), 200,
                   json.dumps(body).encode(), "application/json")  # fmt: skip


def _owner(oid: int, kind: str, name: str, **addr: str) -> dict[str, object]:
    return {"OBJECTID": oid, "ParcelNumber": PID, "OwnerType": kind, "Name": name, **addr}


BODY = {
    "owners": [
        _owner(1, "Trustee", "ANN TEST TRUSTEE"),
        _owner(2, "Deed", "TEST, ANN"),
        _owner(3, "Mail To", "FIRST TEST BANK", Line1="1 TEST ST", Line2="PO BOX 9",
               City="DES MOINES", State="IA", Zip="50309-2115"),
        _owner(4, "Contract", "BO TEST LLC"),
        _owner(5, "Deed", "test,  ann"),  # same name again: one owner
        _owner(6, "Deed", "TEST, CY"),
        {"OBJECTID": 7, "ParcelNumber": "BAD", "OwnerType": "Deed", "Name": "SKIPPED"},
    ],
    "situs": [
        {"OBJECTID": 9, "ParcelNumber": PID, "IsPrimary": 0, "StreetNumber": "9",
         "StreetName": "OTHER", "StreetType": "ST", "CityName": "DES MOINES",
         "PostalCode": "50313"},
        {"OBJECTID": 10, "ParcelNumber": PID, "IsPrimary": 1, "StreetNumber": "801",
         "PreDirection": "NE", "StreetName": "TEST", "StreetType": "AVE", "UnitType": "",
         "CityName": "DES MOINES", "StateName": "IA", "PostalCode": "50313"},
    ],
    "values": [
        {"OBJECTID": 11, "ParcelNumber": PID, "ClassCode": "R",
         "ClassDescription": "Residential", "FullLandValue": 11200.0, "FullBuildingValue": 0.0,
         "FullDwellingValue": 75700.0, "FullTotalValue": 86900.0,
         "AssessedTotalValue": 86900.0},
    ],
    "parcels": [
        {"OBJECTID": 12, "ParcelNumber": PID, "Year": 2025, "LastDeededBook": "14748",
         "LastDeededPage": "770", "LastContractBook": "15001", "LastContractPage": "12"},
    ],
}  # fmt: skip


def test_owners_in_type_order_with_the_mail_to_address() -> None:
    rows = list(PolkCountyParcels().normalize(_fetched(BODY)))
    by = lambda t: [r.row for r in rows if r.table == t]  # noqa: E731
    (parcel,) = by("parcel")
    assert (parcel["parcel_uid"], parcel["land_use_code"]) == (f"19153-{PID}", "R")
    names = {p["party_id"]: p for p in by("party")}
    snaps = sorted(by("owner_snapshot"), key=lambda s: s["owner_seq"])
    got = [(names[s["party_id"]]["raw_name"], s["owner_type"], s["deed_book"]) for s in snaps]
    assert got == [("TEST, ANN", "Deed", "14748"), ("TEST, CY", "Deed", "14748"),
                   ("BO TEST LLC", "Contract", "15001"),
                   ("ANN TEST TRUSTEE", "Trustee", "14748")]  # fmt: skip
    addrs = {a["address_id"]: a for a in by("address")}
    mail = addrs[names[snaps[0]["party_id"]]["address_id"]]
    assert (mail["line1"], mail["city"], mail["zip5"]) == ("1 TEST ST PO BOX 9", "DES MOINES",
                                                           "50309")  # fmt: skip
    situs = addrs[parcel["situs_address_id"]]
    assert (situs["line1"], situs["zip5"]) == ("801 NE TEST AVE", "50313")
    assert "FIRST TEST BANK" not in {p["raw_name"] for p in names.values()}
    (v,) = by("parcel_assessment")
    assert (v["appraised_land"], v["appraised_bldg"], v["appraised_total"], v["assessed_value"],
            v["tax_year"], v["valid_from"]) == (Decimal("11200.0"), Decimal("75700.0"),
            Decimal("86900.0"), Decimal("86900.0"), 2025, date(2025, 1, 1))  # fmt: skip


def test_split_value_rows_store_only_the_assessed_sum() -> None:
    rows = [{"FullTotalValue": 171900, "AssessedTotalValue": 83100},
            {"FullTotalValue": 88800, "AssessedTotalValue": 88800}]  # fmt: skip
    none = dict.fromkeys(("appraised_land", "appraised_bldg", "appraised_total"))
    assert assessment(rows) == {**none, "assessed_value": Decimal(171900)}
    assert assessment([{"FullTotalValue": 0, "AssessedTotalValue": 0}]) is None
    assert assessment([]) is None


def test_situs_falls_back_to_the_lowest_row() -> None:
    a = situs_address([{"OBJECTID": 2, "IsPrimary": 0, "StreetNumber": "5",
                        "StreetName": "TEST", "PostalCode": "50021"}])  # fmt: skip
    assert a is not None and (a["line1"], a["state"]) == ("5 TEST", "IA")
    assert situs_address([]) is None


def test_partitions_cover_polk_townships() -> None:
    prefixes = township_ranges()
    assert {"7722", "7824", "7924", "8125"} <= set(prefixes)
    assert [p["prefix"] for p in PolkCountyParcels().partitions()] == prefixes


def test_prefix_must_be_four_digits() -> None:
    with pytest.raises(ValueError, match="bad parcel-number prefix"):
        PolkCountyParcels().fetch(FetchRequest({"prefix": "79'"}))
