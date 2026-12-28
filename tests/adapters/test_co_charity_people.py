"""Colorado's charity people and trade names: one dated role per person, role and organization,
no phone numbers. Offline, made-up names."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import co_charity_people as cp
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.lake import EXTRA_SOURCES, parcel_sources

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 12, 27, tzinfo=UTC)
FILINGS = [{"entityid": "1", "documentid": d, "registrationapproveddate": f"{y}-03-01T00:00:00.000"}
           for d, y in (("11", 2019), ("12", 2020), ("13", 2021), ("14", 2022))]  # fmt: skip


def _row(doc: str, last: str = "ONE", title: str = "", kind: str = "NOTSPCFD",
         **more: str) -> dict[str, str]:  # fmt: skip
    return {"entityid": "1", "documentid": doc, "firstname": "TESTOWNER", "lastname": last,
            "title": title, "persontype": kind, **more}  # fmt: skip


def _normalize(rows: list[dict[str, str]], filings: list[dict[str, str]] = FILINGS
               ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    body = canonical_json({"where": "", "rows": rows, "filings": filings})
    f = Fetched("co.sos.charity_people", "https://x.test", AT, 200, body, "application/json")
    out: dict[str, list[dict[str, Any]]] = {}
    for r in cp.ColoradoCharityPeople().normalize(f):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_one_role_for_ten_years_of_the_same_list() -> None:
    got = _normalize([_row("11", title="SECRETARY"), _row("12", title="TREASURER"),
                      _row("14", title="TREASURER"), _row("12", title="TREASURER")])  # fmt: skip
    (role,), (person,) = got["business_role"], got["party"]
    assert role["sos_id"] == "CO-CHAR:1" and role["party_id"] == person["party_id"]
    assert (role["role"], role["title"]) == ("officer", "TREASURER")  # the last filing's words
    assert role["valid_from"] == date(2019, 3, 1) and role["valid_to"] is None
    assert (person["first_name"], person["last_name"]) == ("TESTOWNER", "ONE")


def test_a_role_ends_when_a_later_list_leaves_the_person_out() -> None:
    got = _normalize([_row("11", title="DIRECTOR"), _row("12", title="DIRECTOR"),
                      _row("13", "TWO", "DIRECTOR"), _row("14", "TWO", "DIRECTOR")])  # fmt: skip
    ends = {r["valid_from"]: r["valid_to"] for r in got["business_role"]}
    assert ends == {date(2019, 3, 1): date(2021, 3, 1), date(2021, 3, 1): None}


def test_a_filing_that_lists_nobody_ends_no_role() -> None:
    (role,) = _normalize([_row("11", title="DIRECTOR")])["business_role"]
    assert role["valid_to"] is None  # filings 12 to 14 print no people


def test_a_filing_without_a_date_starts_on_the_day_of_reading() -> None:
    (role,) = _normalize([_row("99", title="DIRECTOR")])["business_role"]
    assert role["valid_from"] == AT.date() and role["valid_to"] is None


@pytest.mark.parametrize(("title", "kind", "role"), [
    ("REGISTERED AGENT", "REGAGNT", "registered_agent"),
    ("BOARD MEMBER", "NOTSPCFD", "director"),
    ("PRESIDENT", "BODCHR", "officer"),
    ("", "BODCHR", "director"),
    ("CUSTODIAN OF FINANCIAL RECORDS", "CUSTODIAN", "other"),
    ("", "", "other"),
])  # fmt: skip
def test_roles(title: str, kind: str, role: str) -> None:
    assert cp.role_for({"title": title, "persontype": kind}) == role


def test_the_last_printed_address_and_a_company_agent() -> None:
    got = _normalize([
        _row("11", "", "REGISTERED AGENT", "REGAGNT", firstname="", businessname="TESTOWNER A LLC",
             principaladdress="1 TEST ST", principalcity="TESTVILLE", principalstate="CO",
             principalzipcode="80000-1234"),
        _row("12", "", "REGISTERED AGENT", "REGAGNT", firstname="", businessname="TESTOWNER A LLC"),
        _row("12", "---", firstname=""),
    ])  # fmt: skip
    (party,), (addr,) = got["party"], got["address"]
    assert party["party_kind"] == "org" and party["last_name"] is None
    assert party["address_id"] == addr["address_id"] and addr["zip5"] == "80000"


class _Portal:
    """A stand-in for the open-data portal."""

    def __init__(self, orgs: int) -> None:
        self.rows = [{**_row("11", f"P{i}"), "entityid": f"{i:05d}"} for i in range(orgs)]
        self.selects: list[str] = []

    def __call__(self, url: str, headers: Mapping[str, str], timeout: float
                 ) -> tuple[int, bytes, str]:  # fmt: skip
        from urllib.parse import parse_qs, urlsplit

        if url.endswith("robots.txt"):
            return 404, b"", "text/plain"
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.selects.append(q["$select"])
        ids = re.findall(r"entityid (>=|<=|<) '(\d+)'", q["$where"])
        low = [v for op, v in ids if op == ">="]
        rows = [r for r in self.rows if not low or r["entityid"] >= low[0]]
        rows = [r for r in rows if all(r["entityid"] < v for op, v in ids if op == "<")]
        rows = [r for r in rows if all(r["entityid"] <= v for op, v in ids if op == "<=")]
        if "distinct" in q["$select"]:
            rows = [{"k": r["entityid"]} for r in rows]
        at = int(q["$offset"])
        return 200, json.dumps(rows[at : at + int(q["$limit"])]).encode(), "application/json"


def test_parts_cover_every_organization_once_and_no_phone_is_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cp, "PLAN_KEYS", 3)
    portal = _Portal(7)
    client = PoliteClient(transport=portal, sleep=lambda s: None)
    adapter = cp.ColoradoCharityPeople(client)
    parts = list(adapter.partitions())
    assert [p["lo"] for p in parts] == ["00000", "00003", "00006"] and parts[-1]["hi"] == ""
    read = [r["entityid"] for p in parts
            for r in json.loads(adapter.fetch(FetchRequest(p)).content)["rows"]]  # fmt: skip
    assert read == [r["entityid"] for r in portal.rows]
    assert not any("phone" in s for s in portal.selects)
    cut = json.loads(adapter.fetch(FetchRequest({"lo": "00000", "limit": "3"})).content)
    assert [r["entityid"] for r in cut["rows"]] == ["00000", "00001"]  # whole organizations only
    assert adapter.health().ok


def test_the_recorded_sample() -> None:
    path = next((FIX / "co.sos.charity_people").glob("*.json"))
    body = json.loads(path.read_text())
    assert "phone" not in path.read_text()
    got = _normalize(body["rows"], body["filings"])
    roles = got["business_role"]
    assert len(roles) == len(got["party"]) < len(body["rows"])
    assert {r["sos_id"] for r in roles} == {"CO-CHAR:20083000016", "CO-CHAR:20083000099"}
    assert all(r["valid_from"] < AT.date() for r in roles)


def test_trade_names_name_their_registrant() -> None:
    path = next((FIX / "co.sos.trade_names").glob("*.json"))
    f = Fetched("co.sos.trade_names", path.as_uri(), AT, 200, path.read_bytes(), "")
    adapter = by_source_id("co.sos.trade_names")()  # type: ignore[abstract]
    rows = [(r.table, dict(r.row)) for r in adapter.normalize(f)]
    n = Counter(t for t, _ in rows)
    assert n["business"] == n["business_role"] == n["party"] == 20
    names = [r for t, r in rows if t == "business"]
    assert all(r["sos_id"].startswith("CO-TN:") and r["status"] is None for r in names)
    assert {r["title"] for t, r in rows if t == "business_role"} == {"TRADE NAME REGISTRANT"}


def test_the_hosted_loader_builds_both() -> None:
    assert "co.sos.charity_people" in EXTRA_SOURCES
    assert {"co.sos.charity_people", "co.sos.trade_names"} <= set(parcel_sources())
