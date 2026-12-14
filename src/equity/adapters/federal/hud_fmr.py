"""HUD Fair Market Rents (by FMR area, with the area's polygon) and Small Area Fair Market Rents
(by ZIP code within an FMR area), from HUD's own ArcGIS Online open-data layers.

HUD Policy Development and Research publishes FMRs (gross rent: shelter rent plus all tenant-
paid utilities except telephone, cable or satellite television and internet; 42 U.S.C. 1437f)
for every metropolitan area, HUD Metro FMR Area and non-metropolitan county or county
equivalent, for 0 to 4 bedrooms, effective each federal fiscal year (October 1 - September 30).
huduser.gov (the xlsx files and the token API) answers this project's client with an AWS WAF
challenge (HTTP 202, empty body; 2026-12-11) and is not used. HUD's eGIS open-data copies on
ArcGIS Online (owner: HUD, tag HUD.Official.Content) are read instead:

  us.hud.fmr    Fair_Market_Rents/FeatureServer/0: one polygon per FMR area, FMR_CODE,
                FMR_AREANAME, FMR_0BDR...FMR_4BDR (2,622 areas, FY2026 on 2026-12-11)
  us.hud.safmr  HUD_PDR_Small_Area_Fair_Market_Rents/FeatureServer/1 (a table): one row per
                (FMR area, ZIP code): HUD_CODE, FMR_NAME, ID (the ZIP), SAFMR_0BR...SAFMR_4BR
                (51,895 rows, 38,601 ZIPs; a ZIP is listed under every FMR area it touches)

The fiscal year is not a field: it is read from the layer's ArcGIS item description ("Date of
Coverage: FY2026"), and a fetch without one fails. The layers' 90 % and 110 % payment-standard
columns (SAFMR_xBR_90_Payment_Standard...) are HUD's arithmetic on the SAFMR and are not
loaded.

normalize() writes one area_fact row per area (or ZIP) and bedroom count, unit usd_per_month,
period the fiscal year, and for us.hud.fmr one area_boundary row per polygon (WGS84, the
layer's polygons as served with outSR=4326, 6 decimals).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import (
    area_fact,
    boundary_columns,
    fiscal_year_period,
    number,
)
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json

SERVICES = "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/"
ITEMS = "https://www.arcgis.com/sharing/rest/content/items/"
_COVERAGE = re.compile(r"Date of Coverage\s*:?\s*(?:FY\s*|Fiscal Year\s*)(20\d\d)", re.I)
_TAG = re.compile(r"<[^>]+>")
_CODE = re.compile(r"[A-Z0-9]{16}")


class HudFmrError(RuntimeError):
    pass


def fiscal_year(description: str) -> int:
    """2026 from an item description holding 'Date of Coverage: FY2026' (or 'Fiscal Year
    2026'), tags and entities removed first."""
    text = " ".join(html.unescape(_TAG.sub(" ", description)).split())
    m = _COVERAGE.search(text)
    if m is None:
        raise HudFmrError("the item description states no 'Date of Coverage' fiscal year")
    return int(m.group(1))


def county_of(code: str) -> str | None:
    """The county FIPS of a non-metropolitan county FMR area (NCNTY01005N01005 -> 01005)."""
    if code.startswith("NCNTY") and code[5:10].isdigit():
        return code[5:10]
    return None


class _HudLayer(Adapter):
    """One HUD ArcGIS layer read whole: item metadata (fiscal year) and every feature."""

    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "arcgis"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # area rents name nobody
    layer_url: ClassVar[str]
    item_id: ClassVar[str]
    out_fields: ClassVar[tuple[str, ...]]
    code_field: ClassVar[str]
    geometry: ClassVar[bool] = False
    page_size: ClassVar[int] = 1000
    title: ClassVar[str]

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "area_statistics",
            "jurisdiction": "US",
            "access_method": "arcgis",
            "base_url": self.layer_url,
            "terms_url": ITEMS + self.item_id,
            "terms_summary": (
                f"HUD {self.title} on HUD's ArcGIS Online open-data site (owner HUD, "
                "HUD.Official.Content), free, no login. U.S. government work (17 U.S.C. 105, "
                "public domain); HUD's licence note disclaims warranty only. huduser.gov "
                "answers this client with a WAF challenge and is not used. "
                "services.arcgis.com robots.txt: 403 (no restrictions, RFC 9309)."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def _where(self, params: Mapping[str, str]) -> str:
        codes = [c for c in (params.get("codes") or "").split(",") if c]
        if any(not _CODE.fullmatch(c) for c in codes):
            raise ValueError(f"{self.source_id}: codes are 16-character HUD area codes")
        if not codes:
            return "1=1"
        return f"{self.code_field} IN (" + ", ".join(f"'{c}'" for c in codes) + ")"

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        item = get_json(self.client, ITEMS + self.item_id, {"f": "json"})
        if not isinstance(item, dict) or "error" in item:
            raise HudFmrError(f"{self.source_id}: item {self.item_id}: {item}")
        fy = fiscal_year(str(item.get("description") or ""))
        limit = int(p["limit"]) if p.get("limit") else None
        query = ArcGISQuery(self.layer_url, self._where(p), self.out_fields, ("OBJECTID",),
                            min(limit or self.page_size, self.page_size),
                            return_geometry=self.geometry,
                            geometry_precision=6 if self.geometry else None)  # fmt: skip
        feats, responses = fetch_all(self.client, query, max_pages=1 if limit else 10_000,
                                     sample=bool(limit))  # fmt: skip
        if limit:
            feats = feats[:limit]
        body = {
            "fiscal_year": fy,
            # The item's title and edit time; its id (32 hex characters) is the source's
            # terms_url and is left out of the body (the secrets scan reads fixtures).
            "item": {"title": item.get("title"), "modified": item.get("modified")},
            "layer_url": self.layer_url,
            "features": [{"attributes": f.get("attributes") or {},
                          **({"rings": (f.get("geometry") or {}).get("rings") or []}
                             if self.geometry else {})} for f in feats],
        }  # fmt: skip
        return Fetched(self.source_id, responses[0].url, responses[0].retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        meta = get_json(self.client, self.layer_url, {"f": "json"})
        names = tuple(sorted(f.get("name", "") for f in meta.get("fields") or []))
        count = get_json(self.client, self.layer_url + "/query",
                         {"where": "1=1", "returnCountOnly": "true", "f": "json"})  # fmt: skip
        n = int(count.get("count") or 0) if isinstance(count, dict) else 0
        ok = all(f in names for f in self.out_fields) and n > 1000
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"{n} rows", shape=names,
                            rows=n)  # fmt: skip


class HudFmr(_HudLayer):
    source_id: ClassVar[str] = "us.hud.fmr"
    layer_url: ClassVar[str] = SERVICES + "Fair_Market_Rents/FeatureServer/0"
    item_id: ClassVar[str] = "12d2516901f947b5bb4da4e780e35f07"
    code_field: ClassVar[str] = "FMR_CODE"
    out_fields: ClassVar[tuple[str, ...]] = (
        "FMR_CODE", "FMR_AREANAME", "FMR_0BDR", "FMR_1BDR", "FMR_2BDR", "FMR_3BDR", "FMR_4BDR",
    )  # fmt: skip
    geometry: ClassVar[bool] = True
    page_size: ClassVar[int] = 100  # polygons: keep each page small
    title: ClassVar[str] = "Fair Market Rents (FMR areas with polygons)"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        fy = int(data["fiscal_year"])
        start, end = fiscal_year_period(fy)
        seen: set[str] = set()
        for f in data.get("features") or []:
            a = f.get("attributes") or {}
            code = str(a.get("FMR_CODE") or "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            name = str(a.get("FMR_AREANAME") or "").strip() or None
            ctx = RecordContext(fetched, county_of(code) or "US", f"fy{fy}:{code}",
                                "fmr_area", f)  # fmt: skip
            yield ctx.source_record()
            for n in range(5):
                v = number(a.get(f"FMR_{n}BDR"))
                if v is None:
                    continue
                yield area_fact(ctx, geo_type="hud_fmr_area", geoid=code, geo_name=name,
                                measure=f"fmr_{n}br", unit="usd_per_month", period_start=start,
                                period_end=end, vintage=f"fy{fy}", dataset="hud_fmr",
                                variable=f"FMR_{n}BDR", value=v)  # fmt: skip
            rings: Sequence[Any] = [r for r in f.get("rings") or [] if len(r) >= 3]
            if rings:
                yield ctx.fact("area_boundary", geo_type="hud_fmr_area", geoid=code,
                               geo_name=name, vintage=f"fy{fy}", land_m2=None, water_m2=None,
                               intpt_lon=None, intpt_lat=None,
                               **boundary_columns(rings, "WGS84"))  # fmt: skip


class HudSafmr(_HudLayer):
    source_id: ClassVar[str] = "us.hud.safmr"
    layer_url: ClassVar[str] = SERVICES + "HUD_PDR_Small_Area_Fair_Market_Rents/FeatureServer/1"
    item_id: ClassVar[str] = "6458c67bad2a4cc7aa97514ef7ba8a0e"
    code_field: ClassVar[str] = "HUD_CODE"
    out_fields: ClassVar[tuple[str, ...]] = (
        "HUD_CODE", "FMR_NAME", "ID", "SAFMR_0BR", "SAFMR_1BR", "SAFMR_2BR", "SAFMR_3BR",
        "SAFMR_4BR",
    )  # fmt: skip
    page_size: ClassVar[int] = 2000
    title: ClassVar[str] = "Small Area Fair Market Rents (table by FMR area and ZIP code)"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        fy = int(data["fiscal_year"])
        start, end = fiscal_year_period(fy)
        seen: set[str] = set()
        for f in data.get("features") or []:
            a = f.get("attributes") or {}
            code = str(a.get("HUD_CODE") or "").strip()
            zip5 = str(a.get("ID") or "").strip()
            key = f"{code}:{zip5}"
            if not code or not re.fullmatch(r"\d{5}", zip5) or key in seen:
                continue
            seen.add(key)
            ctx = RecordContext(fetched, "US", f"fy{fy}:{key}", "safmr_row", a)
            yield ctx.source_record()
            for n in range(5):
                v = number(a.get(f"SAFMR_{n}BR"))
                if v is None:
                    continue
                yield area_fact(ctx, geo_type="zip", geoid=zip5, parent_geoid=code,
                                measure=f"safmr_{n}br", unit="usd_per_month", period_start=start,
                                period_end=end, vintage=f"fy{fy}", dataset="hud_safmr",
                                variable=f"SAFMR_{n}BR", value=v)  # fmt: skip
