"""OpenStreetMap substations through Overpass (equity.adapters.osm_substations): the query, the
merge of per-state answers, points for nodes / ways / relations, and the facility rows, on
synthetic answers (made-up ids and coordinates)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.osm_substations import (
    ENDPOINT,
    STATES,
    OsmSubstations,
    answer,
    merge,
    osm_base_date,
    point,
    query,
)

AT = datetime(2026, 12, 15, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / OsmSubstations.source_id


def _answer(base: str, *elements: dict[str, object]) -> dict[str, object]:
    return {"version": 0.6, "osm3s": {"timestamp_osm_base": base,
                                      "copyright": "ODbL"}, "elements": list(elements)}  # fmt: skip


def _node(n: int, lon: float, lat: float, **tags: str) -> dict[str, object]:
    return {"type": "node", "id": n, "lon": lon, "lat": lat,
            "tags": {"power": "substation", **tags}}  # fmt: skip


def test_query_names_the_state_and_tag() -> None:
    q = query("OH")
    assert '"ISO3166-2"="US-OH"' in q and 'nwr["power"="substation"]' in q
    assert q.endswith("out center tags;") and "[out:json]" in q
    with pytest.raises(ValueError, match="not a state"):
        query("TX")
    assert "PA" in STATES and "DC" in STATES and len(STATES) == 14


def test_answer_refuses_errors() -> None:
    good = json.dumps(_answer("2026-12-15T00:00:00Z")).encode()
    assert answer(good)["elements"] == []
    with pytest.raises(RuntimeError, match="not Overpass JSON"):
        answer(b"<html>runtime error</html>")
    with pytest.raises(RuntimeError, match="remark"):
        answer(json.dumps({**_answer("2026-12-15T00:00:00Z"), "remark": "timeout"}).encode())
    with pytest.raises(RuntimeError, match="timestamp_osm_base"):
        answer(json.dumps({"elements": []}).encode())


def test_merge_keeps_a_straddling_element_once() -> None:
    shared = _node(5, -75.7, 39.7)
    body = merge({"MD": _answer("2026-12-15T00:01:00Z", shared, _node(6, -76.0, 39.0)),
                  "DE": _answer("2026-12-14T23:59:00Z", shared)})  # fmt: skip
    assert body["osm_base"] == {"DE": "2026-12-14T23:59:00Z", "MD": "2026-12-15T00:01:00Z"}
    items = body["items"]
    assert [i["element"]["id"] for i in items] == [5, 6]
    assert items[0]["state"] == "DE" and items[0]["states"] == ["DE", "MD"]


def test_point() -> None:
    assert point({"type": "node", "lon": -75.123456789, "lat": 39.5}) == (-75.1234568, 39.5)
    assert point({"type": "way", "center": {"lon": -75.0, "lat": 39.0}}) == (-75.0, 39.0)
    assert point({"type": "relation"}) is None
    assert point({"type": "node", "lon": 200.0, "lat": 39.0}) is None
    assert osm_base_date("2026-12-14T23:59:00Z") == date(2026, 12, 14)


def test_normalize_fixture() -> None:
    path = FIX / "limit-4.json"
    fetched = Fetched(OsmSubstations.source_id, path.as_uri(), AT, 200, path.read_bytes(),
                      "application/json")  # fmt: skip
    rows = list(OsmSubstations().normalize(fetched))
    fac = [r.row for r in rows if r.table == "facility"]
    # the power=plant element is not a substation
    assert [f["facility_uid"] for f in fac] == ["osm:node/900000001", "osm:way/900000002",
                                                "osm:relation/900000003"]  # fmt: skip
    a, b, c = fac
    assert a["facility_kind"] == "substation" and a["sector"] == "distribution"
    assert (a["longitude"], a["latitude"]) == (-75.5000002, 39.1000001)
    assert a["valid_from"] == date(2026, 12, 14) and a["jurisdiction"] == "10"
    assert a["county_fips"] is None and a["capacity_mw"] is None
    assert b["latitude"] == 39.4512345 and b["facility_name"] is None
    assert c["latitude"] is None and c["valid_from"] == date(2026, 12, 15)
    assert c["jurisdiction"] == "24"
    assert sum(1 for r in rows if r.table == "source_record") == 3


class _Transport:
    def __init__(self, bodies: dict[str, bytes]) -> None:
        self.bodies = bodies
        self.urls: list[str] = []

    def __call__(self, url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        self.urls.append(url)
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        for st, body in self.bodies.items():
            if f"US-{st}" in url.replace("%22", '"').replace("%3D", "="):
                return 200, body, "application/json"
        return 500, b"", "text/plain"


def test_fetch_merges_states_politely() -> None:
    bodies = {
        "DE": json.dumps(_answer("2026-12-15T00:00:00Z", _node(1, -75.5, 39.1),
                                 _node(2, -75.6, 39.2))).encode(),
        "MD": json.dumps(_answer("2026-12-15T00:00:00Z", _node(2, -75.6, 39.2))).encode(),
    }  # fmt: skip
    transport = _Transport(bodies)
    waits: list[float] = []
    client = PoliteClient(min_interval_s=20.0, transport=transport, sleep=waits.append,
                          monotonic=lambda: 0.0)  # fmt: skip
    fetched = OsmSubstations(client).fetch(FetchRequest({"states": "md,DE", "limit": "5"}))
    body = json.loads(fetched.content)
    assert sorted(body["osm_base"]) == ["DE", "MD"] and len(body["items"]) == 2
    assert fetched.request == f"{ENDPOINT}?states=DE,MD"
    assert sum(1 for u in transport.urls if "interpreter" in u) == 2
    assert waits and all(w == 20.0 for w in waits)  # the client spaces the two queries
    with pytest.raises(RuntimeError, match="HTTP 500"):
        OsmSubstations(client).fetch(FetchRequest({"states": "OH"}))
