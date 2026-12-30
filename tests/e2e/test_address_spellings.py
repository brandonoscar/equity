"""One address spelled two ways (FOURTH STREET with a city, 4TH ST without one) grades A in every
stored table and in search --grade alike, by the matcher's own street rules; a line that says
there is no address is no address, so two people who both print UNKNOWN share nothing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity.search import grade_pair
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

ROLL, LIENS, CIV = "oh.testcounty.parcels", "oh.testcounty.liens", "fl.citrus.civil"
NAME = "TESTOWNER ALPHA SMITH"


def at(aid: str, line1: str, city: str | None, state: str, zip5: str) -> dict[str, Any]:
    return {"address_id": aid, "line1": line1, "city": city, "state": state, "zip5": zip5}


def world(debtor: str, owner: str, owner_zip: str) -> dict[str, Any]:
    """The same two spellings in a recorded lien's county (OH) and in a court case (FL)."""
    fl_zip = "34401" if owner_zip == "43001" else "34999"
    return {
        ROLL: {
            "party": [{"party_id": "o1", "raw_name": NAME, "address_id": "a1"}],
            "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001"}],
            "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001"}],
            "address": [at("a1", owner, None, "OH", owner_zip)],
        },
        LIENS: {
            "party": [{"party_id": "d1", "raw_name": NAME, "address_id": "b1"}],
            "instrument": [{"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN",
                            "recorded_on": "2025-01-15", "principal_amount": 1000}],
            "instrument_party": [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}],
            "address": [at("b1", debtor, "TESTVILLE", "OH", "43001")],
        },
        "fl.testcounty.parcels": {
            "party": [{"party_id": "o2", "raw_name": NAME, "address_id": "a9"}],
            "owner_snapshot": [{"party_id": "o2", "parcel_uid": "12017-0001"}],
            "parcel": [{"parcel_uid": "12017-0001", "jurisdiction": "12017",
                        "situs_address_id": "a2"}],
            "address": [at("a2", owner, None, "FL", fl_zip),
                        at("a9", "77 FAR TEST RD", "OTHERTEST", "FL", "32001")],
        },
        CIV: {
            "party": [{"party_id": "d2", "raw_name": NAME, "address_id": "b2"}],
            "court_case": [{"case_uid": "c1", "court_id": CIV}],
            "case_party": [{"case_uid": "c1", "party_id": "d2", "role": "defendant"}],
            "judgment": [{"judgment_uid": "j1", "case_uid": "c1", "entered_on": "2025-01-15",
                          "judgment_type": "money", "principal": 1000}],
            "address": [at("b2", debtor, "TESTVILLE", "FL", "34401")],
        },
    }  # fmt: skip


@pytest.mark.parametrize(
    ("debtor", "owner", "owner_zip", "grade"),
    [
        ("5 WEST FOURTH STREET", "5 W 4TH ST", "43001", "A"),
        ("P.O. BOX 12", "POST OFFICE BOX 12", "43001", "A"),
        ("5 WEST FOURTH STREET", "5 W 4TH ST", "44999", "C"),  # the same street in another ZIP
        ("ADDRESS UNKNOWN", "UNKNOWN ADDRESS", "43001", "B"),  # no address: the ZIP alone
        ("5 WEST FOURTH STREET", "5 W 5TH ST", "43001", "B"),
    ],
)
def test_every_table_grades_a_spelling_alike(
    tmp_path: Path, debtor: str, owner: str, owner_zip: str, grade: str
) -> None:
    write_sources(tmp_path / "lake", world(debtor, owner, owner_zip))
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    got = {
        "leads": con.execute("SELECT grade FROM leads").fetchall(),
        "judgments_ranked": con.execute("SELECT grade FROM judgments_ranked").fetchall(),
        "court_judgments": con.execute("SELECT grade FROM court_judgments").fetchall(),
    }
    assert got["leads"] == [(grade,)]
    assert got["judgments_ranked"] == ([(grade,)] if grade in "AB" else [])  # of A and B leads
    assert got["court_judgments"] == [(grade,)]
    assert grade_pair(con, f"{LIENS}:d1", f"{ROLL}:o1")["grade"] == grade
    assert grade_pair(con, f"{CIV}:d2", "fl.testcounty.parcels:o2")["grade"] == grade
    assert con.execute("SELECT count(*) FROM addresses WHERE street_key = ''").fetchone() == (0,)
