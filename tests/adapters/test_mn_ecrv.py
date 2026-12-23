"""Minnesota eCRV pages: one certificate becomes a deed (or land contract) with its parties,
parcels and financing facts; ids with no public certificate give no row."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient, Response
from equity.adapters.mn_ecrv import (
    BLOCK,
    DASHED,
    DIGITS_ONLY,
    FIRST_ID,
    KNOWN_ID,
    MAX_UNREADABLE,
    MinnesotaEcrv,
    UnreadablePage,
    county_name,
    parcel_id,
    parse_page,
)

MISSING = "<p>PublicEcrvViewController.openPublicEcrvView There is a error</p>"


def _pair(label: str, value: str) -> str:
    return (f'<div class="summaryLabelColumn1 col-md-2">{label}:</div>\n'
            f'<div class="summaryValue col-md-9">\n{value}&nbsp;</div>')  # fmt: skip


def _person(label: str, name: str, city: str = "ADA") -> str:
    address = f"1 TEST ST,\n   \n {city},\n MN\n 56510\n United States"
    return (f'<span class="summaryTextAreaLabel col-md-2">{label}:</span>\n'
            f'<span class="textAreaValue col-md-8">{name}\n</span>'
            f'<span class="summaryTextAreaLabel col-md-2">Address:</span>\n'
            f'<span class="textAreaValue col-md-8">{address}</span>'
            + _pair("Phone number", "(555) 555-0100")
            + _pair("Email", "x@example.com"))  # fmt: skip


def _page(county: str = "27", deed: str = "Warranty Deed", financing: str = "New Mortgage",
          down: str = "$0.00", pins: tuple[str, ...] = ("04-117-23-41-0012",)) -> str:  # fmt: skip
    def section(name: str, *body: str) -> str:
        return f'<p class="section-heading">{name}</p>' + "".join(body)

    return "".join((
        section("Buyers Information", _person("Person name", "TESTOWNER ONE"),
                _person("Organization name", "TESTOWNER &amp; SONS LLC")),
        section("Sellers Information", _person("Person name", "TESTOWNER TWO")),
        section("Property Information", _pair("County", "x"),
                _pair("Will use as primary residence", "Yes")),
        section("Sales Agreement Information", _pair("Deed Type", deed),
                _pair("Date of Deed or Contract", "05/29/2026"),
                _pair("Purchase amount", "$350,000.00"), _pair("Downpayment amount", down),
                _pair("Financing type", financing)),
        section("Supplementary Information", _pair("Buyer and seller related", "No")),
        section("Submitter Information", _pair("Submitter", "SOMEONE ELSE")),
        section("County Data Information", _pair("County ID", county),
                _pair("Good for study", "Yes"), _pair("Good for study", "No"),
                *(_pair("Parcel ID", p) for p in pins)),
    ))  # fmt: skip


def _adapter(answer: Callable[[int], tuple[int, str]],
             monkeypatch: pytest.MonkeyPatch) -> MinnesotaEcrv:  # fmt: skip
    def get(self: PoliteClient, url: str, *a: object, **k: object) -> Response:
        status, text = answer(int(url.split("ecrvId=")[1].split("&")[0]))
        return Response(url, status, text.encode(), "text/html", datetime.now(UTC))

    monkeypatch.setattr(PoliteClient, "get", get)
    return MinnesotaEcrv()


def test_a_certificate_becomes_a_deed_with_its_financing(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = {10: _page(down="$20,000.00"), 11: MISSING,
             12: _page(deed="Contract For Deed", financing="Contract for Deed",
                       pins=("1", "1", "2"))}  # fmt: skip
    a = _adapter(lambda i: (200, pages[i]), monkeypatch)
    fetched = a.fetch(FetchRequest({"block": "10", "limit": "3"}))
    for private in (b"555-0100", b"example.com", b"SOMEONE ELSE"):
        assert private not in fetched.content
    rows = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    deeds = {r["instrument_number"]: r for t, r in rows if t == "instrument"}
    assert {k: v["doc_type"] for k, v in deeds.items()} == {"10": "DEED", "12": "LAND_CONTRACT"}
    assert deeds["10"]["consideration"] == Decimal("350000.00")
    assert deeds["10"]["principal_amount"] is None  # never a loan amount
    uid = deeds["10"]["instrument_uid"]
    facts = {r["fact"]: r["value_num"] if r["value_num"] is not None else r["value_text"]
             for t, r in rows if t == "instrument_fact" and r["instrument_uid"] == uid}  # fmt: skip
    assert facts == {"financing_type": "New Mortgage", "down_payment": Decimal("20000.00"),
                     "sale_qualified": "No"}  # fmt: skip
    links = {(r["instrument_uid"] == uid, r["parcel_uid"])
             for t, r in rows if t == "instrument_parcel"}  # fmt: skip
    assert links == {(True, "27053-0411723410012"), (False, "27053-1"), (False, "27053-2")}
    parties = sorted((r["role"], r["party_id"]) for t, r in rows
                     if t == "instrument_party" and r["instrument_uid"] == uid)  # fmt: skip
    assert [role for role, _ in parties] == ["grantee", "grantee", "grantor"]


def test_a_zero_down_payment_writes_no_fact(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _adapter(lambda i: (200, _page()), monkeypatch)
    rows = list(a.normalize(a.fetch(FetchRequest({"block": "10", "limit": "1"}))))
    assert "down_payment" not in {r.row.get("fact") for r in rows}


def test_addresses_split_or_stay_whole() -> None:
    row = parse_page(10, _page())
    assert row is not None
    assert (row["buyer1_street"], row["buyer1_city"], row["buyer1_state"], row["buyer1_zip"]) == (
        "1 TEST ST", "ADA", "MN", "56510")  # fmt: skip
    assert row["buyer2"] == "TESTOWNER & SONS LLC"
    abroad = _page().replace("MN\n 56510\n United States", "ON\n Canada")
    other = parse_page(10, abroad)
    assert other is not None and other["buyer1_street"] == "1 TEST ST ADA ON Canada"


def test_parcel_ids_follow_the_counties_own_form() -> None:
    assert parcel_id("04-117-23-41-0012", 27) == "0411723410012"  # Hennepin
    assert parcel_id("34.820.1040", 50) == "34-820-1040"  # Mower
    assert parcel_id("60-00505-0110", 71) == "60-00505-0110"  # Sherburne
    assert parcel_id("21.24.01040", 29) == "21.24.01040"  # Hubbard: not in the state layer
    assert not DIGITS_ONLY & DASHED and len(DIGITS_ONLY | DASHED) == 60
    assert county_name("62") == "Ramsey County" and county_name("88") is None


def test_bad_pages_are_listed_then_fail_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnreadablePage):
        parse_page(10, "<html>maintenance</html>")
    a = _adapter(lambda i: (500, "") if i == 11 else (200, _page()), monkeypatch)
    body = json.loads(a.fetch(FetchRequest({"block": "10", "limit": "3"})).content)
    assert body["unreadable"] == [11] and len(body["rows"]) == 2
    down = _adapter(lambda i: (500, ""), monkeypatch)
    with pytest.raises(RuntimeError, match="too many bad pages"):
        down.fetch(FetchRequest({"block": "10", "limit": str(MAX_UNREADABLE + 5)}))
    assert not down.health().ok


def test_blocks_run_from_the_newest_id_back(monkeypatch: pytest.MonkeyPatch) -> None:
    last = KNOWN_ID + 70_123
    a = _adapter(lambda i: (200, MISSING) if i <= last else (500, ""), monkeypatch)
    blocks = [int(p["block"]) for p in a.partitions()]
    assert blocks[0] + BLOCK <= last < blocks[0] + 2 * BLOCK
    assert blocks[-1] == FIRST_ID and blocks == sorted(blocks, reverse=True)


def test_recorded_fixture_reads() -> None:
    root = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / "mn.revenue.ecrv"
    paths = list(root.glob("*.json"))
    assert paths
    for path in paths:
        f = Fetched("mn.revenue.ecrv", path.as_uri(), datetime(2026, 12, 23, tzinfo=UTC), 200,
                    path.read_bytes(), "application/json")  # fmt: skip
        rows = [r for r in MinnesotaEcrv().normalize(f) if r.table == "instrument"]
        assert len(rows) == len(json.loads(path.read_bytes())["rows"]) > 0
