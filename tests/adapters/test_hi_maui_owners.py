"""Maui owners: every owner of a TMK or CPR unit, lots keyed like hi.maui.parcels, units linked
to their lot, mailing address by the mail row named for the owner."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.hi.maui_owners import MauiOwners, owner_address, parcel_uid

FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "hi.maui.owners"
FEE = "FEE OWNER"


def _fetched(body: dict[str, object]) -> Fetched:
    return Fetched("hi.maui.owners", "x", datetime(2026, 12, 2, tzinfo=UTC), 200,
                   json.dumps(body).encode(), "application/json")  # fmt: skip


def test_parcel_uid_matches_the_certified_parcels_key() -> None:
    assert parcel_uid("2390100010000") == "15009-239010001"  # hi.maui.parcels: 15009-<TMK_txt>
    assert parcel_uid("2390160420001") == "15009-239016042-0001"


def test_owner_address_prefers_the_named_row_then_one_agreed_address() -> None:
    home = {"MailName": "ANN TEST", "MailAddr": "1 TEST ST", "MailCity": "KIHEI",
            "MailState": "HI", "MailZip": "96753-1234"}  # fmt: skip
    other = {"MailName": "BO TEST", "MailAddr": "2 TEST ST", "MailCity": "HOUSTON",
             "MailState": "TX", "MailZip": "77056"}  # fmt: skip
    bare = {"MailName": "CY TEST", "MailAddr": "", "MailCity": "", "MailZip": ""}
    a = owner_address("Ann Test", [bare, other, home])
    assert a is not None and (a["line1"], a["city"], a["zip5"]) == ("1 TEST ST", "KIHEI", "96753")
    one = owner_address("CY TEST", [bare, home])  # no address on CY's row: the only one
    assert one is not None and one["city"] == "KIHEI"
    assert owner_address("CY TEST", [bare, home, other]) is None  # two addresses: not chosen


def test_owners_units_and_links() -> None:
    body = {
        "owners": [
            {"OBJECTID": 2, "TMKfull": "2390160420000", "Owner": "TEST AOAO", "OwnerType": FEE},
            {"OBJECTID": 5, "TMKfull": "2390160420001", "Owner": "BO TEST", "OwnerType": FEE},
            {"OBJECTID": 4, "TMKfull": "2390160420001", "Owner": "ANN TEST", "OwnerType": FEE},
            {"OBJECTID": 6, "TMKfull": "2390160420001", "Owner": "ann  test", "OwnerType": FEE},
            {"OBJECTID": 7, "TMKfull": "BAD", "Owner": "SKIPPED"},
        ],
        "mail": [
            {"OBJECTID": 9, "TMKfull": "2390160420001", "MailName": "BO TEST", "MailAddr": "",
             "MailCity": "", "MailState": "", "MailZip": ""},
            {"OBJECTID": 8, "TMKfull": "2390160420001", "MailName": "ANN TEST",
             "MailAddr": "1 TEST ST", "MailCity": "WAILUKU", "MailState": "HI", "MailZip": "96793"},
            {"OBJECTID": 10, "TMKfull": "2390160430000", "MailName": "NO OWNER ROW",
             "MailAddr": "3 TEST ST", "MailCity": "KULA", "MailState": "HI", "MailZip": "96790"},
        ],
    }  # fmt: skip
    rows = list(MauiOwners().normalize(_fetched(body)))
    by = lambda t: [r.row for r in rows if r.table == t]  # noqa: E731
    assert sorted(p["parcel_uid"] for p in by("parcel")) == ["15009-239016042",
                                                             "15009-239016042-0001"]  # fmt: skip
    links = [(x["from_parcel_uid"], x["to_parcel_uid"], x["link_type"])
             for x in by("parcel_link")]  # fmt: skip
    assert links == [("15009-239016042-0001", "15009-239016042", "condo_unit_of")]
    unit = [s for s in by("owner_snapshot") if s["parcel_uid"].endswith("-0001")]
    names = {p["party_id"]: p for p in by("party")}
    assert [names[s["party_id"]]["raw_name"] for s in unit] == ["ANN TEST", "BO TEST"]
    assert [s["owner_seq"] for s in unit] == [1, 2]  # OBJECTID order, repeat name dropped
    assert {s["owner_type"] for s in unit} == {"FEE OWNER"}
    assert all(s["observed_on"] == date(2026, 12, 2) for s in unit)
    addr = {a["address_id"]: a for a in by("address")}
    # Both owners share the unit's one mailing address (BO's own row has none).
    assert {addr[names[s["party_id"]]["address_id"]]["city"] for s in unit} == {"WAILUKU"}


def test_fixture_pairs_owners_with_mailing_rows() -> None:
    (path,) = sorted(FIX.glob("*.json"))
    rows = list(MauiOwners().normalize(_fetched(json.loads(path.read_text()))))
    counts = Counter(r.table for r in rows)
    assert counts["owner_snapshot"] >= 5 and counts["parcel_link"] >= 1
    parties = [r.row for r in rows if r.table == "party"]
    assert sum(1 for p in parties if p["address_id"]) >= len(parties) // 2


def test_prefix_must_be_a_maui_zone_and_section() -> None:
    with pytest.raises(ValueError, match="bad TMK prefix"):
        MauiOwners().fetch(FetchRequest({"prefix": "2'"}))
    assert next(iter(MauiOwners().partitions())) == {"prefix": "210"}
