"""Electrical substations mapped in OpenStreetMap (`power=substation`), for the PJM states and
the District of Columbia, read through a public Overpass API instance as JSON.

One fetch asks the instance once per state, `STATE_SPACING_S` seconds apart:

    [out:json][timeout:300];
    area["ISO3166-2"="US-OH"]["boundary"="administrative"]->.a;
    nwr["power"="substation"](area.a);
    out center tags;

and merges the answers into one JSON body: per state, the instance's `timestamp_osm_base` (the
moment of the OSM data the answer reflects: the date of the extract) and the elements; an element
returned for two states (it straddles the line) is kept once, under the first state in
alphabetical order, with every state that returned it listed.

What is emitted, from existing tables only (no migration):

- a facility (facility_kind `substation`, facility_uid `osm:<type>/<id>`, e.g. `osm:node/123`):
  facility_name = the `name` tag, operator_name = the `operator` tag, sector = the `substation`
  tag (OSM's own classification: transmission, distribution, minor_distribution, industrial,
  traction, converter, ...), latitude / longitude = the node's coordinates, or for a way or
  relation the `center` Overpass returns for it (the centre of the element's bounding box, not
  an area-weighted centroid), rounded to 7 decimals; valid_from = the date (UTC) of the state
  answer's `timestamp_osm_base`; county_fips empty (Overpass does not say which county).
  Every other tag (voltage, ref, frequency, ...) stays in the raw record.

Licence: OpenStreetMap data, (c) OpenStreetMap contributors, Open Database License (ODbL) 1.0
(https://www.openstreetmap.org/copyright). Anything shown from these rows must carry that
attribution; a database derived from them and made public is itself ODbL.

Host (checked 2026-12-15): the instance at overpass.private.coffee (formerly
overpass.kumi.systems), whose published usage policy on the OSM wiki's Overpass API page reads
"Feel free to use our service in any project, there is no rate limit in place. Please notify us
in advance if you intend to use our service in a large scale project". robots.txt: 404 (no
rules). The main instance (overpass-api.de, FOSSGIS) is not used: its usage policy allows
one-off queries and OSM QA scripts only and calls commercial use against the policy, and it
reset every connection from this environment on 2026-12-15. Geofabrik's state .pbf extracts
would need a PBF parser (not a dependency) and were unreachable from here the same day.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.geo import state_fips

ENDPOINT = "https://overpass.private.coffee/api/interpreter"
POLICY = "https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances"
COPYRIGHT = "https://www.openstreetmap.org/copyright"
ATTRIBUTION = "(c) OpenStreetMap contributors, ODbL 1.0"
CHECKED_ON = "2026-12-15"
# PJM's footprint, wholly or in part (PJM's own list of states it serves), and DC.
STATES = ("DC", "DE", "IL", "IN", "KY", "MD", "MI", "NC", "NJ", "OH", "PA", "TN", "VA", "WV")
STATE_SPACING_S = 20.0
KINDS = ("node", "way", "relation")
NAMES = ("name", "operator")  # a substation's name or operator can name a person (fixtures)


def query(state: str) -> str:
    if state not in STATES:
        raise ValueError(f"not a state of this source: {state!r}")
    return ('[out:json][timeout:300];'
            f'area["ISO3166-2"="US-{state}"]["boundary"="administrative"]->.a;'
            'nwr["power"="substation"](area.a);out center tags;')  # fmt: skip


def answer(body: bytes) -> dict[str, Any]:
    """An Overpass JSON answer, refusing an error page or a runtime-error remark (a timeout or
    memory error answers 200 with a partial element list and a `remark`)."""
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise RuntimeError(f"not Overpass JSON: {body[:200]!r}") from exc
    if not isinstance(data, dict) or "elements" not in data:
        raise RuntimeError(f"not Overpass JSON: {str(data)[:200]}")
    if remark := data.get("remark"):
        raise RuntimeError(f"Overpass remark (answer incomplete): {remark}")
    if not (data.get("osm3s") or {}).get("timestamp_osm_base"):
        raise RuntimeError("Overpass answer without osm3s.timestamp_osm_base")
    return data


def merge(answers: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """One body from the per-state answers: each element once, under the first state (in
    alphabetical order) that returned it, with `states` = every state that did."""
    seen: dict[tuple[str, int], dict[str, Any]] = {}
    bases: dict[str, str] = {}
    for st in sorted(answers):
        data = answers[st]
        bases[st] = str(data["osm3s"]["timestamp_osm_base"])
        for el in data.get("elements") or []:
            key = (str(el.get("type")), int(el.get("id", 0)))
            if key in seen:
                seen[key]["states"].append(st)
            else:
                seen[key] = {"state": st, "states": [st], "element": el}
    items = sorted(seen.values(), key=lambda r: (KINDS.index(r["element"]["type"])
                                                 if r["element"]["type"] in KINDS else 9,
                                                 int(r["element"]["id"])))  # fmt: skip
    return {"endpoint": ENDPOINT, "attribution": ATTRIBUTION, "osm_base": bases,
            "items": items}  # fmt: skip


def point(el: Mapping[str, Any]) -> tuple[float, float] | None:
    """(lon, lat): a node's own coordinates, else the `center` Overpass gives a way or
    relation (the centre of its bounding box); None when neither is printed."""
    src = el if el.get("type") == "node" else el.get("center") or {}
    try:
        lon, lat = float(src["lon"]), float(src["lat"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return None
    return round(lon, 7), round(lat, 7)


def _tag(tags: Mapping[str, Any], key: str) -> str | None:
    v = tags.get(key)
    return None if v is None else (" ".join(str(v).split()) or None)


def osm_base_date(stamp: str) -> date:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).date()


class OsmSubstations(Adapter):
    source_id: ClassVar[str] = "us.osm.power_substations"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = NAMES

    def __init__(self, client: PoliteClient | None = None) -> None:
        # The client spaces requests to one host by STATE_SPACING_S.
        self.client = client or PoliteClient(min_interval_s=STATE_SPACING_S, timeout_s=360.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "building",  # nearest kind: mapped physical structures
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": ENDPOINT,
            "terms_url": COPYRIGHT,
            "terms_summary": (
                f"OpenStreetMap power=substation features, {ATTRIBUTION}; attribution required "
                "on anything shown, share-alike on a public derived database. Read from the "
                "overpass.private.coffee Overpass instance (usage policy: free for any project, "
                "no rate limit; notify before large-scale use), one query per state, 20 s "
                f"apart; robots.txt 404. States: {', '.join(STATES)}. Policy: {POLICY}"
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        # One partition for every state: an element straddling a state line is returned by
        # both states' queries, and partitions of one source must not share domain keys.
        yield {"states": ",".join(STATES)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: states (comma-separated postal codes, default every state of the source);
        limit (fixtures: the first elements of each state's answer)."""
        p = request.params
        states = sorted({s.strip().upper() for s in p.get("states", ",".join(STATES)).split(",")
                         if s.strip()})  # fmt: skip
        limit = int(p["limit"]) if "limit" in p else None
        answers: dict[str, dict[str, Any]] = {}
        retrieved = datetime.now(UTC)
        for st in states:
            resp = self.client.get(ENDPOINT, {"data": query(st)})
            if resp.status != 200:
                raise RuntimeError(f"{st}: HTTP {resp.status} from {ENDPOINT}")
            data = answer(resp.content)
            if limit is not None:
                data["elements"] = data["elements"][:limit]
            answers[st] = data
            retrieved = resp.retrieved_at
        request_url = f"{ENDPOINT}?states={','.join(states)}"
        return Fetched(self.source_id, request_url, retrieved, 200,
                       canonical_json(merge(answers)), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.federal.bulk_files import scrub_json

        return scrub_json(content, NAMES, ())

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        bases = {str(k): osm_base_date(str(v)) for k, v in (data.get("osm_base") or {}).items()}
        for item in data.get("items") or []:
            el = item.get("element") or {}
            kind, oid = str(el.get("type") or ""), el.get("id")
            st = str(item.get("state") or "")
            if kind not in KINDS or not isinstance(oid, int) or st not in bases:
                continue
            tags = el.get("tags") or {}
            if tags.get("power") != "substation":
                continue
            uid = f"osm:{kind}/{oid}"
            ctx = RecordContext(fetched, state_fips(st), f"{kind}/{oid}", "osm_substation", item)
            yield ctx.source_record()
            pt = point(el)
            yield ctx.fact(
                "facility", facility_uid=uid, facility_kind="substation",
                facility_name=_tag(tags, "name"), operator_sos_id=None,
                operator_name=_tag(tags, "operator"), business_sos_id=None, address_id=None,
                county_fips=None, latitude=None if pt is None else pt[1],
                longitude=None if pt is None else pt[0], naics=None,
                sector=_tag(tags, "substation"), capacity_mw=None,
                valid_from=bases[st], valid_to=None,
            )  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            resp = self.client.get(ENDPOINT, {"data": query("DC")})
            data = answer(resp.content) if resp.status == 200 else None
        except (OSError, RuntimeError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        if data is None:
            return HealthReport(self.source_id, False, now, f"HTTP {resp.status}")
        n = len(data["elements"])
        return HealthReport(self.source_id, n > 0, now,
                            f"DC: {n} substations, osm_base "
                            f"{data['osm3s']['timestamp_osm_base']}", rows=n)  # fmt: skip
