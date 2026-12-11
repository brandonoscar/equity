"""USFWS National Wetlands Inventory (NWI) polygons for one county's extent (V0040:
wetland_area), from the public Wetlands map service, so a parcel point can be placed in a
mapped wetland (equity.env_points).

Layer: https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/
MapServer/0 (www.fws.gov/wetlandsmapservice redirects there), polygons with ATTRIBUTE (the
Cowardin classification code, e.g. PFO1A), WETLAND_TYPE (FWS's eight display groups:
Freshwater Emergent Wetland, Freshwater Forested/Shrub Wetland, Freshwater Pond, Lake,
Riverine, Estuarine and Marine Wetland, Estuarine and Marine Deepwater, Other), QAQC_CODE,
ACRES and GlobalID. 500 features per page. Table 1 (NWI_Wetland_Codes) decodes ATTRIBUTE into
system, class, water regime and modifiers; it is not loaded (docs/sources/
environment-designations.md, follow-ups).

fetch(county_fips=SSCCC) asks for every polygon meeting the county's bounding box (WGS84,
outSR=4326, geometryPrecision 6), so polygons of neighbouring counties inside the box come
too; the box is the county's own record box in the Census TIGER/Line 2024 county shapefile
(tl_2024_us_county.zip, read once with Range requests for its .shp and .dbf, and kept as
data/work/us.fws.nwi/county_boxes_2024.json). bbox=xmin,ymin,xmax,ymax replaces the box;
limit keeps the first page's first N polygons (fixtures).

The statewide geodatabase / geopackage downloads (documentst.ecosphere.fws.gov, 45 MB for
Hawaii to 3.3 GB for Texas, Albers equal-area) are not used: they need a projection and a
GeoPackage reader this project does not have, and the service serves the same polygons.

U.S. government work (public domain), free, no login or key. The service host's robots.txt
redirects to an HTML page on www.fws.gov (no rules); www.fws.gov robots.txt does not
disallow /wetlandsmapservice/.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import boundary_columns, number
from equity.adapters.http import PoliteClient, RangeClient
from equity.adapters.rows import RecordContext, canonical_json

LAYER = ("https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/"
         "MapServer/0")  # fmt: skip
TERMS = "https://www.fws.gov/program/national-wetlands-inventory/data-download"
COUNTY_ZIP = "https://www2.census.gov/geo/tiger/TIGER2024/COUNTY/tl_2024_us_county.zip"
BOX_CACHE = Path("data") / "work" / "us.fws.nwi" / "county_boxes_2024.json"
OUT_FIELDS = ("OBJECTID", "GlobalID", "ATTRIBUTE", "WETLAND_TYPE", "QAQC_CODE", "ACRES")
PAGE_SIZE = 500
CHECKED_ON = "2026-12-11"


class NwiError(RuntimeError):
    pass


def county_boxes(client: RangeClient, cache: Path = BOX_CACHE) -> dict[str, list[float]]:
    """{county GEOID: [xmin, ymin, xmax, ymax]} (NAD83 degrees) from the TIGER/Line county
    shapefile's own record boxes; cached on disk after the first read."""
    import io

    from equity.adapters.dbf import read_records
    from equity.adapters.remote_zip import Fetcher, read_members
    from equity.adapters.shapefile import record_boxes

    if cache.is_file():
        data: dict[str, list[float]] = json.loads(cache.read_text())
        return data
    _, members = read_members(Fetcher(client, COUNTY_ZIP),
                              ["tl_2024_us_county.shp", "tl_2024_us_county.dbf"])  # fmt: skip
    shp, dbf = members.get("tl_2024_us_county.shp"), members.get("tl_2024_us_county.dbf")
    if shp is None or dbf is None:
        raise NwiError(f"{COUNTY_ZIP}: no .shp / .dbf")
    geoids = {i: str(a.get("GEOID") or "") for i, a in read_records(io.BytesIO(dbf))}
    out = {geoids[i]: [round(v, 6) for v in box] for i, box in record_boxes(shp)
           if box is not None and re.fullmatch(r"\d{5}", geoids.get(i, ""))}  # fmt: skip
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, sort_keys=True))
    return out


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    parts = [float(v) for v in text.split(",")]
    if len(parts) != 4 or not (parts[0] < parts[2] and parts[1] < parts[3]):
        raise ValueError(f"bbox must be xmin,ymin,xmax,ymax: {text!r}")
    return parts[0], parts[1], parts[2], parts[3]


def wetland_uid(attrs: Mapping[str, Any]) -> str | None:
    """The layer's GlobalID without braces, upper case (the polygon's id in the NWI)."""
    gid = str(attrs.get("GlobalID") or "").strip().strip("{}").upper()
    return gid if re.fullmatch(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", gid) else None


class FwsNwi(Adapter):
    source_id: ClassVar[str] = "us.fws.nwi"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "arcgis"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # wetland polygons name nobody

    def __init__(self, client: PoliteClient | None = None,
                 box_client: RangeClient | None = None) -> None:  # fmt: skip
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)
        self.box_client = box_client or RangeClient(min_interval_s=1.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "environmental",
            "jurisdiction": "US",
            "access_method": "arcgis",
            "base_url": LAYER,
            "terms_url": TERMS,
            "terms_summary": (
                "U.S. Fish and Wildlife Service National Wetlands Inventory, Wetlands map "
                "service layer 0 (public), free, no login or key; U.S. government work, public "
                "domain. FWS: NWI maps are not a jurisdictional wetland determination. Service "
                "host robots.txt redirects to an HTML page (no rules); www.fws.gov robots.txt "
                "does not disallow /wetlandsmapservice/."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        from equity.geo import counties

        for c in counties():
            yield {"county_fips": c.fips5}

    def window(self, params: Mapping[str, str]) -> tuple[float, float, float, float]:
        if params.get("bbox"):
            return parse_bbox(params["bbox"])
        fips = params.get("county_fips") or ""
        if not re.fullmatch(r"\d{5}", fips):
            raise ValueError(f"{self.source_id}: county_fips must be 5 digits")
        box = county_boxes(self.box_client).get(fips)
        if box is None:
            raise NwiError(f"{self.source_id}: county {fips} is not in {COUNTY_ZIP}")
        return box[0], box[1], box[2], box[3]

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: county_fips (a partition); bbox (overrides the county box); limit."""
        p = request.params
        fips = p.get("county_fips") or ""
        if not re.fullmatch(r"\d{5}", fips):
            raise ValueError(f"{self.source_id}: county_fips must be 5 digits")
        box = self.window(p)
        limit = int(p["limit"]) if p.get("limit") else None
        query = ArcGISQuery(LAYER, "1=1", OUT_FIELDS, ("OBJECTID",),
                            min(limit or PAGE_SIZE, PAGE_SIZE), return_geometry=True,
                            geometry_precision=6, envelope=box)  # fmt: skip
        feats, responses = fetch_all(self.client, query, max_pages=1 if limit else 100_000,
                                     sample=bool(limit))  # fmt: skip
        if limit:
            feats = feats[:limit]
        body = {
            "layer_url": LAYER, "county_fips": fips, "window": list(box),
            "features": [{"attributes": f.get("attributes") or {},
                          "rings": (f.get("geometry") or {}).get("rings") or []}
                         for f in feats],
        }  # fmt: skip
        return Fetched(self.source_id, responses[0].url, responses[0].retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        fips = str(data.get("county_fips") or "")
        if not re.fullmatch(r"\d{5}", fips):
            return
        seen: set[str] = set()
        for f in data.get("features") or []:
            a = f.get("attributes") or {}
            uid = wetland_uid(a)
            rings: Sequence[Any] = [r for r in f.get("rings") or [] if len(r) >= 3]
            if uid is None or uid in seen or not rings:
                continue
            seen.add(uid)
            ctx = RecordContext(fetched, fips, uid, "nwi_polygon", f)
            yield ctx.source_record()
            yield ctx.fact(
                "wetland_area", wetland_uid=uid, attribute=_text(a.get("ATTRIBUTE")),
                wetland_type=_text(a.get("WETLAND_TYPE")), qaqc_code=_text(a.get("QAQC_CODE")),
                acres=number(a.get("ACRES")), fetch_county_fips=fips,
                **boundary_columns(rings, "WGS84"),
            )  # fmt: skip

    def health(self) -> HealthReport:
        meta = get_json(self.client, LAYER, {"f": "json"})
        names = tuple(sorted(f.get("name", "") for f in meta.get("fields") or []))
        ok = all(f in names for f in OUT_FIELDS)
        return HealthReport(self.source_id, ok, datetime.now(UTC),
                            f"{len(names)} fields", shape=names)  # fmt: skip


def _text(v: Any) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return s or None
