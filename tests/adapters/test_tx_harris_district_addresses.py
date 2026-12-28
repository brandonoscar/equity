"""Harris County District Clerk Parties JWEB: party addresses of civil debt cases. Offline."""

from __future__ import annotations

import io
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx.harris_district_addresses import (
    LAYOUT,
    WIDTH,
    HarrisDistrictCivilPartyAddresses,
    read_rows,
)

AT = datetime(2026, 12, 23, tzinfo=UTC)
FIX = (Path(__file__).parents[1] / "fixtures" / "adapters"
       / "tx.harris.district.civil_party_addresses")  # fmt: skip
URL = "https://www.hcdistrictclerk.com/Common/e-services/PublicDatasets.aspx"
NAME = "Civil Parties_daily JWEB 20261221.txt"
BASE = {"case": "202312345", "name": "TESTOWNER ANN", "role": "DEF", "added": "030123",
        "court": "080", "type": "20140006", "street_address": "123   TEST ST",
        "city": "HOUSTON", "state": "TX", "zip": "77002"}  # fmt: skip


def _line(**kw: str) -> str:
    chars = ["0", "0", "7"] + [" "] * (WIDTH - 3)
    for k, v in {**BASE, **kw}.items():
        a, b = LAYOUT[k]
        chars[a:b] = list(v.ljust(b - a)[: b - a])
    return "".join(chars) + "\r\n"


TEXT = "".join([
    _line(),
    _line(name="TESTOWNER BANK NA", role="PLT", street_address="", city="", state="", zip=""),
    _line(name="TESTOWNER AGENT", role="AGT"),  # registered agent: not a party, dropped
    _line(name="TESTOWNER INT", role="IVD", added="060124"),  # added later: case filed 2023
    _line(suffix="A", name="TESTOWNER GARNISHEE", role="DEF"),  # ancillary case: dropped
    _line(case="202312346", type="95100010"),  # not a debt case type
    _line(case="201512347", added="010125"),  # case number from 2015: before first_day
    _line(case="201612348", added="111016"),  # filed 2016-11-10: before first_day
    "\r\n", "*" * 55 + "\r\n", "** (B.INT005.P) **\r\n",
])  # fmt: skip


def _norm(rows: list[dict[str, str]]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(HarrisDistrictCivilPartyAddresses.source_id, URL, AT, 200,
                canonical_json({"file": NAME, "rows": rows}), "")  # fmt: skip
    return [(r.table, dict(r.row)) for r in HarrisDistrictCivilPartyAddresses().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_read_rows_keeps_debt_case_parties_only() -> None:
    rows = read_rows(io.StringIO(TEXT, newline=""), date(2016, 12, 11))
    assert {(r["case"], r["role"]) for r in rows} == {
        ("202312345", "DEF"), ("202312345", "PLT"), ("202312345", "IVD")}  # fmt: skip
    assert {r["filed"] for r in rows} == {"2023-03-01"}  # the case's earliest party date
    ann = next(r for r in rows if r["role"] == "DEF")
    assert ann["street_address"] == "123 TEST ST" and ann["zip"] == "77002"
    assert "street_address" not in next(r for r in rows if r["role"] == "PLT")
    with pytest.raises(ValueError, match="not a Parties JWEB row"):
        read_rows(io.StringIO("007202312345 short\r\n"), date(2016, 12, 11))


def test_normalize_addresses_parties_and_case() -> None:
    out = _norm(read_rows(io.StringIO(TEXT, newline=""), date(2016, 12, 11)))
    (case,) = _of(out, "court_case")
    assert case["case_uid"] == "tx.harris.district:202312345"  # the civil_judgments case uid
    assert case["court_id"] == "tx.harris.district.80" and case["filed_on"] == date(2023, 3, 1)
    assert case["case_type"] == "DEBT/CONTRACT - DEBT/CONTRACT"
    (addr,) = {a["address_id"]: a for a in _of(out, "address")}.values()
    assert (addr["line1"], addr["city"], addr["state"], addr["zip5"]) == (
        "123 TEST ST", "HOUSTON", "TX", "77002")  # fmt: skip
    parties = {p["raw_name"]: p for p in _of(out, "party")}
    assert parties["TESTOWNER ANN"]["address_id"] == addr["address_id"]
    assert parties["TESTOWNER BANK NA"]["address_id"] is None
    roles = Counter(cp["role"] for cp in _of(out, "case_party"))
    assert roles == Counter({"defendant": 1, "plaintiff": 1, "intervenor": 1})


def test_fixture() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(HarrisDistrictCivilPartyAddresses.source_id, path.as_uri(), AT, 200,
                path.read_bytes(), "")  # fmt: skip
    out = [(r.table, dict(r.row)) for r in HarrisDistrictCivilPartyAddresses().normalize(f)]
    t = Counter(table for table, _ in out)
    assert t["court_case"] == t["source_record"] > 0 and t["address"] > 0
    assert t["case_party"] == t["party"] > t["court_case"]
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _of(out, "party"))
    assert all(a["line1"] is None or a["line1"].endswith(" TEST ST") for a in _of(out, "address"))


class _Client:
    def __init__(self, page: str, payload: bytes) -> None:
        self.page, self.payload = page, payload
        self.posted: dict[str, str] = {}

    def now(self) -> datetime:
        return AT

    def get(self, url: str) -> Response:
        return Response(url, 200, self.page.encode(), "text/html", AT)

    def post_form(self, url: str, fields: dict[str, str]) -> Response:
        self.posted = fields
        return Response(url, 200, self.payload, "text/plain", AT)


def test_fetch_partitions_polls_and_health() -> None:
    page = ('<input type="hidden" name="__VIEWSTATE" value="v" />'
            "<a onclick=\"DownloadDoc('Civil\\\\Civil Parties_daily JWEB 20261221.txt');\">D</a>"
            "<a onclick=\"DownloadDoc('Civil\\\\Civil Parties_monthly JWEB 20230905.txt');\">D</a>"
            "<a onclick=\"DownloadDoc('Civil\\\\PartyMods_Daily-2026-12-22.txt');\">D</a>"
            )  # fmt: skip
    client = _Client(page, TEXT.encode())
    a = HarrisDistrictCivilPartyAddresses(client)  # type: ignore[arg-type]
    assert list(a.partitions()) == [{"file": "Civil Parties_monthly JWEB 20230905.txt"},
                                    {"file": NAME}]  # fmt: skip
    assert a.health().ok
    f = a.fetch(FetchRequest({"poll": "2026-12-23T06:00:00+00:00", "limit": "1"}))
    assert client.posted["hiddenDownloadFile"] == f"Civil\\{NAME}"  # newest file
    assert client.posted["__VIEWSTATE"] == "v"
    assert {r["case"] for r in json.loads(f.content)["rows"]} == {"202312345"}
    with pytest.raises(ValueError, match="not a Parties JWEB file"):
        a.fetch(FetchRequest({"file": "PartyMods_Daily-2026-12-22.txt"}))


def test_registered() -> None:
    cls = by_source_id("tx.harris.district.civil_party_addresses")
    assert cls is HarrisDistrictCivilPartyAddresses
