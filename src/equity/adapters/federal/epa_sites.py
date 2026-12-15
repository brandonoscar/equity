"""EPA environmental sites (V0040: env_site, env_site_boundary), as EPA publishes them:

  us.epa.npl_sites         Superfund National Priorities List sites with their status and
                           dates (EPA's ArcGIS Online layer "Superfund National Priorities List
                           (NPL) Sites with Status Information", one point per site)
  us.epa.npl_boundaries    site boundary polygons ("National NPL Superfund Site Boundaries,
                           U.S. EPA (Public)", layer FAC_Superfund_Site_Boundaries_EPA_Public)
  us.epa.cimc_brownfields  brownfield properties tracked in ACRES, as EPA's Cleanups in My
                           Community (CIMC) "Sites" layer publishes them (rows with a
                           BF_PROPERTY_ID), with CIMC's assessment / cleanup indicators
  us.epa.echo.facilities   every facility in the ECHO Exporter (echo_exporter.zip): location,
                           the programs it is regulated under and ECHO's own counts of
                           inspections, informal and formal enforcement actions, penalties,
                           quarters in noncompliance and federal enforcement cases

Status and indicator text is copied as published ("NPL Site", "Deleted NPL Site"; Y, N, U).
Counts and amounts are ECHO's, over ECHO's own windows (the last five years; the last twelve
quarters), as of the file's date; nothing is summed, scored or classed here.

All four are U.S. government works (public domain), free, no login or key. EPA's ArcGIS
Online organisation (services.arcgis.com) answers robots.txt with 403 (no restrictions,
RFC 9309); geopub.epa.gov disallows /arcgis/ and is not used. echo.epa.gov robots.txt sets
Crawl-delay 10 and does not disallow /files/echodownloads/.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from equity.adapters.arcgis import ArcGISQuery, fetch_all, get_json
from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import boundary_columns, number
from equity.adapters.federal.bulk_zip import DownloadClient, file_time, locate_zip, member_lines
from equity.adapters.federal.fcc_uls import OTHER, state_partition, us_states
from equity.adapters.http import PoliteClient
from equity.adapters.licenses import US_STATES
from equity.adapters.rows import RecordContext, canonical_json

EPA_AGOL = "https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/"
CHECKED_ON = "2026-12-11"
AGOL_TERMS = (
    "U.S. EPA layer on EPA's ArcGIS Online organisation, free, no login or key. U.S. "
    "government work (17 U.S.C. 105, public domain); EPA disclaims completeness and "
    "timeliness (epa.gov/web-policies-and-procedures/epa-disclaimers). services.arcgis.com "
    "robots.txt: 403 (no restrictions, RFC 9309)."
)
DISCLAIMERS = "https://www.epa.gov/web-policies-and-procedures/epa-disclaimers"

# Every env_site column an adapter may leave out (NULL).
SITE_COLUMNS = (
    "registry_id", "epa_id", "site_name", "street", "city", "state_code", "zip5",
    "county_fips", "county_name", "lon", "lat", "coord_datum", "coord_method",
    "coord_reference_point", "coord_accuracy_m", "status",
    "npl_hrs_score", "npl_proposed_on", "npl_listed_on", "npl_construction_completed_on",
    "npl_noid_on", "npl_deleted_on", "npl_partial_deletion",
    "bf_property_name", "bf_assess_ind", "bf_cleanup_ind", "bf_rlf_ind", "bf_ic_code",
    "bf_ready_for_reuse_ind", "cimc_refreshed_on",
    "echo_active_flag", "echo_major_flag", "echo_federal_flag", "echo_programs",
    "echo_program_ids", "inspection_count", "last_inspection_on", "informal_action_count",
    "last_informal_action_on", "formal_action_count", "last_formal_action_on", "penalty_count",
    "total_penalties_usd", "last_penalty_on", "last_penalty_usd", "qtrs_with_nc",
    "programs_with_snc", "compliance_status", "snc_flag", "fec_case_ids", "fec_case_count",
    "fec_last_case_on", "fec_total_penalties_usd", "naics_codes", "sic_codes",
)  # fmt: skip


def site_row(ctx: RecordContext, program: str, program_site_id: str,
             **cols: Any) -> NormalizedRow:  # fmt: skip
    unknown = set(cols) - set(SITE_COLUMNS)
    if unknown:
        raise KeyError(f"not env_site columns: {sorted(unknown)}")
    full = {c: cols.get(c) for c in SITE_COLUMNS}
    return ctx.fact("env_site", site_uid=f"{program}:{program_site_id}", program=program,
                    program_site_id=program_site_id, **full)  # fmt: skip


# -- value parsers -------------------------------------------------------------------------


def text(v: Any) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return s or None


def link_text(v: Any) -> str | None:
    """The text of a value EPA wraps in an HTML link ('<a href=...>Yes</a>' -> 'Yes')."""
    return text(re.sub(r"<[^>]*>", " ", str(v))) if v is not None else None


def mdy(v: Any) -> date | None:
    """'03/31/1989' -> date; anything else -> None."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text(v) or "")
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def epoch_date(v: Any) -> date | None:
    """An ArcGIS date (milliseconds since 1970-01-01 UTC) as its UTC calendar date."""
    if not isinstance(v, int | float) or isinstance(v, bool):
        return None
    return datetime.fromtimestamp(v / 1000, UTC).date()


def integer(v: Any) -> int | None:
    n = number(v)
    return None if n is None or n != int(n) else int(n)


def money(v: Any) -> Decimal | None:
    s = (text(v) or "").replace(",", "").replace("$", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01")) if d.is_finite() else None


def zip5(v: Any) -> str | None:
    z = (text(v) or "")[:5]
    return z if re.fullmatch(r"\d{5}", z) else None


def county_fips_of(v: Any) -> str | None:
    s = text(v) or ""
    return s if re.fullmatch(r"\d{5}", s) else None


def coords(lon: Any, lat: Any) -> tuple[float | None, float | None]:
    """A published lon/lat pair, or (None, None) when either is missing, zero or out of
    range (ECHO and CIMC print 0 or blank for a facility without a coordinate)."""
    x, y = number(lon), number(lat)
    if x is None or y is None or (x == 0 and y == 0):
        return None, None
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        return None, None
    return x, y


def state_jurisdiction(state: str | None) -> str:
    from equity.geo import state_fips

    try:
        return state_fips(state) if state else "US"
    except KeyError:
        return "US"


def county_lookup(state: str | None, county: str | None) -> str | None:
    """The county FIPS of a county name in a state (USPS code), when the bundled Census table
    names exactly one; None otherwise (no guessing)."""
    from equity.geo import county_by_name

    if not state or not county:
        return None
    try:
        return county_by_name(state, county).fips5
    except KeyError:
        return None


# -- ArcGIS-hosted EPA layers --------------------------------------------------------------


class _EpaLayer(Adapter):
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "arcgis"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # sites and properties, not people
    layer_url: ClassVar[str]
    title: ClassVar[str]
    out_fields: ClassVar[tuple[str, ...]]
    order_field: ClassVar[str] = "OBJECTID"
    where: ClassVar[str] = "1=1"
    geometry: ClassVar[bool] = False
    page_size: ClassVar[int] = 1000

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "environmental",
            "jurisdiction": "US",
            "access_method": "arcgis",
            "base_url": self.layer_url,
            "terms_url": DISCLAIMERS,
            "terms_summary": f"{self.title}: {AGOL_TERMS}",
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def _where(self, params: Mapping[str, str]) -> str:
        return self.where

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (fixtures: the first N features), plus each layer's own filters."""
        p = request.params
        limit = int(p["limit"]) if p.get("limit") else None
        query = ArcGISQuery(self.layer_url, self._where(p), self.out_fields, (self.order_field,),
                            min(limit or self.page_size, self.page_size),
                            return_geometry=self.geometry,
                            geometry_precision=6 if self.geometry else None)  # fmt: skip
        feats, responses = fetch_all(self.client, query, max_pages=1 if limit else 10_000,
                                     sample=bool(limit))  # fmt: skip
        if limit:
            feats = feats[:limit]
        body = {
            "layer_url": self.layer_url,
            "where": query.where,
            "features": [{"attributes": f.get("attributes") or {},
                          **({"geometry": f.get("geometry") or {}} if self.geometry else {})}
                         for f in feats],
        }  # fmt: skip
        return Fetched(self.source_id, responses[0].url, responses[0].retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        meta = get_json(self.client, self.layer_url, {"f": "json"})
        names = tuple(sorted(f.get("name", "") for f in meta.get("fields") or []))
        count = get_json(self.client, self.layer_url + "/query",
                         {"where": self.where, "returnCountOnly": "true", "f": "json"})  # fmt: skip
        n = int(count.get("count") or 0) if isinstance(count, dict) else 0
        ok = all(f in names for f in self.out_fields) and n > 0
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"{n} rows", shape=names,
                            rows=n)  # fmt: skip


def _features(fetched: Fetched) -> list[dict[str, Any]]:
    data = json.loads(fetched.content)
    feats: list[dict[str, Any]] = data.get("features") or []
    return feats


class EpaNplSites(_EpaLayer):
    source_id: ClassVar[str] = "us.epa.npl_sites"
    layer_url: ClassVar[str] = (
        EPA_AGOL + "Superfund_National_Priorities_List_(NPL)_Sites_with_Status_Information/"
        "FeatureServer/0"
    )
    title: ClassVar[str] = "Superfund National Priorities List (NPL) Sites with Status Information"
    order_field: ClassVar[str] = "ObjectId2"
    out_fields: ClassVar[tuple[str, ...]] = (
        "ObjectId2", "Site_Name", "Site_Score", "Site_EPA_ID", "SEMS_ID", "Region_ID", "State",
        "City", "County", "Status", "Longitude", "Latitude", "Proposed_Date", "Listing_Date",
        "Construction_Completion_Date", "NOID_Date", "Deletion_Date",
        "Site_has_had_a_Partial_Deletion",
    )  # fmt: skip

    def _where(self, params: Mapping[str, str]) -> str:
        ids = [i for i in (params.get("epa_ids") or "").split(",") if i]
        if any(not re.fullmatch(r"[A-Z0-9]{12}", i) for i in ids):
            raise ValueError(f"{self.source_id}: epa_ids are 12-character EPA ids")
        return "1=1" if not ids else "Site_EPA_ID IN (" + ", ".join(f"'{i}'" for i in ids) + ")"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[str] = set()
        for f in sorted(_features(fetched), key=canonical_json):
            a = f.get("attributes") or {}
            epa_id = text(a.get("Site_EPA_ID"))
            if not epa_id or epa_id in seen:
                continue
            seen.add(epa_id)
            state = US_STATES.get((text(a.get("State")) or "").upper())
            county = text(a.get("County"))
            fips = county_lookup(state, county)
            lon, lat = coords(a.get("Longitude"), a.get("Latitude"))
            ctx = RecordContext(fetched, fips or state_jurisdiction(state), epa_id, "npl_site", a)
            yield ctx.source_record()
            yield site_row(
                ctx, "superfund_npl", epa_id, epa_id=epa_id, site_name=text(a.get("Site_Name")),
                city=text(a.get("City")), state_code=state, county_fips=fips,
                county_name=county, lon=lon, lat=lat, status=text(a.get("Status")),
                npl_hrs_score=number(a.get("Site_Score")),
                npl_proposed_on=mdy(a.get("Proposed_Date")),
                npl_listed_on=mdy(a.get("Listing_Date")),
                npl_construction_completed_on=mdy(a.get("Construction_Completion_Date")),
                npl_noid_on=mdy(a.get("NOID_Date")), npl_deleted_on=mdy(a.get("Deletion_Date")),
                npl_partial_deletion=link_text(a.get("Site_has_had_a_Partial_Deletion")),
            )  # fmt: skip


class EpaNplBoundaries(_EpaLayer):
    source_id: ClassVar[str] = "us.epa.npl_boundaries"
    layer_url: ClassVar[str] = EPA_AGOL + "FAC_Superfund_Site_Boundaries_EPA_Public/FeatureServer/0"
    title: ClassVar[str] = "National NPL Superfund Site Boundaries, U.S. EPA (Public)"
    # SITE_CONTACT_NAME, PRIMARY_TELEPHONE_NUM and SITE_CONTACT_EMAIL (EPA staff) are not read.
    out_fields: ClassVar[tuple[str, ...]] = (
        "OBJECTID", "EPA_ID", "SITE_NAME", "SITE_FEATURE_CLASS", "SITE_FEATURE_TYPE",
        "SITE_FEATURE_NAME", "SITE_FEATURE_SOURCE", "NPL_STATUS_CODE",
        "FEDERAL_FACILITY_DETER_CODE", "LAST_CHANGE_DATE", "ORIGINAL_CREATION_DATE",
        "STATE_CODE", "COUNTY", "GIS_AREA", "GIS_AREA_UNITS",
    )  # fmt: skip
    geometry: ClassVar[bool] = True
    page_size: ClassVar[int] = 100  # polygons: keep each page small

    def _where(self, params: Mapping[str, str]) -> str:
        st = params.get("state")
        if st is None:
            return "1=1"
        if not re.fullmatch(r"[A-Z]{2}", st):
            raise ValueError(f"{self.source_id}: state is a 2-letter USPS code")
        return f"STATE_CODE = '{st}'"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[str] = set()
        for f in sorted(_features(fetched), key=lambda f: canonical_json(f.get("attributes"))):
            a = f.get("attributes") or {}
            epa_id, oid = text(a.get("EPA_ID")), a.get("OBJECTID")
            rings: Sequence[Any] = [r for r in (f.get("geometry") or {}).get("rings") or []
                                    if len(r) >= 3]  # fmt: skip
            if not epa_id or oid is None or not rings:
                continue
            uid = f"{epa_id}:{oid}"
            if uid in seen:
                continue
            seen.add(uid)
            state = text(a.get("STATE_CODE"))
            fips = county_lookup(state, text(a.get("COUNTY")))
            ctx = RecordContext(fetched, fips or state_jurisdiction(state), uid,
                                "npl_site_boundary", f)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact(
                "env_site_boundary", boundary_uid=uid, site_uid=f"superfund_npl:{epa_id}",
                epa_id=epa_id, site_name=text(a.get("SITE_NAME")),
                feature_class=text(a.get("SITE_FEATURE_CLASS")),
                feature_type=text(a.get("SITE_FEATURE_TYPE")),
                feature_name=text(a.get("SITE_FEATURE_NAME")),
                feature_source=text(a.get("SITE_FEATURE_SOURCE")),
                npl_status_code=text(a.get("NPL_STATUS_CODE")),
                federal_facility_code=text(a.get("FEDERAL_FACILITY_DETER_CODE")),
                last_changed_on=epoch_date(a.get("LAST_CHANGE_DATE")),
                created_on=epoch_date(a.get("ORIGINAL_CREATION_DATE")),
                gis_area=number(a.get("GIS_AREA")), gis_area_units=text(a.get("GIS_AREA_UNITS")),
                **boundary_columns(rings, "WGS84"),
            )  # fmt: skip


class EpaCimcBrownfields(_EpaLayer):
    source_id: ClassVar[str] = "us.epa.cimc_brownfields"
    layer_url: ClassVar[str] = EPA_AGOL + "Cleanups_in_my_Community_Sites/FeatureServer/0"
    title: ClassVar[str] = "Cleanups in My Community, Sites layer (brownfield properties, ACRES)"
    where: ClassVar[str] = "BF_PROPERTY_ID IS NOT NULL"
    out_fields: ClassVar[tuple[str, ...]] = (
        "OBJECTID", "REGISTRY_ID", "BF_PROPERTY_ID", "BF_PROPERTY_NAME", "PRIMARY_NAME",
        "LOCATION_ADDRESS", "CITY_NAME", "STATE_CODE", "POSTAL_CODE", "COUNTY_NAME",
        "LATITUDE", "LONGITUDE", "BF_ASSESS_IND", "BF_CLEANUP_IND", "BF_RLF_IND", "BF_IC_CODE",
        "BF_READY_FOR_REUSE_IND", "DATA_REFRESH_DT",
    )  # fmt: skip
    page_size: ClassVar[int] = 2000

    def _where(self, params: Mapping[str, str]) -> str:
        st = params.get("state")
        if st is None:
            return self.where
        if not re.fullmatch(r"[A-Z]{2}", st):
            raise ValueError(f"{self.source_id}: state is a 2-letter USPS code")
        return f"{self.where} AND STATE_CODE = '{st}'"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[str] = set()
        for f in sorted(_features(fetched), key=canonical_json):
            a = f.get("attributes") or {}
            pid = integer(a.get("BF_PROPERTY_ID"))
            if pid is None or str(pid) in seen:
                continue
            seen.add(str(pid))
            state = text(a.get("STATE_CODE"))
            county = text(a.get("COUNTY_NAME"))
            fips = county_lookup(state, county)
            lon, lat = coords(a.get("LONGITUDE"), a.get("LATITUDE"))
            ctx = RecordContext(fetched, fips or state_jurisdiction(state), str(pid),
                                "brownfield_property", a)  # fmt: skip
            yield ctx.source_record()
            yield site_row(
                ctx, "brownfield_acres", str(pid), registry_id=text(a.get("REGISTRY_ID")),
                site_name=text(a.get("PRIMARY_NAME")), street=text(a.get("LOCATION_ADDRESS")),
                city=text(a.get("CITY_NAME")), state_code=state,
                zip5=zip5(a.get("POSTAL_CODE")), county_fips=fips, county_name=county,
                lon=lon, lat=lat, bf_property_name=text(a.get("BF_PROPERTY_NAME")),
                bf_assess_ind=text(a.get("BF_ASSESS_IND")),
                bf_cleanup_ind=text(a.get("BF_CLEANUP_IND")),
                bf_rlf_ind=text(a.get("BF_RLF_IND")), bf_ic_code=text(a.get("BF_IC_CODE")),
                bf_ready_for_reuse_ind=text(a.get("BF_READY_FOR_REUSE_IND")),
                cimc_refreshed_on=epoch_date(a.get("DATA_REFRESH_DT")),
            )  # fmt: skip


# -- ECHO Exporter -------------------------------------------------------------------------

ECHO_PAGE = "https://echo.epa.gov/tools/data-downloads"
ECHO_URL = "https://echo.epa.gov/files/echodownloads/echo_exporter.zip"
ECHO_COLUMNS_DOC = "https://echo.epa.gov/system/files/echo_exporter_columns_7-16-2025_0.xlsx"
# The columns kept from ECHO_EXPORTER.csv (2.2 GB, about 140 columns): identity, location,
# flags and ECHO's facility-level counts. Demographic columns (FAC_PERCENT_MINORITY,
# FAC_POP_DEN) and per-statute detail are left out.
ECHO_KEEP = (
    "REGISTRY_ID", "FAC_NAME", "FAC_STREET", "FAC_CITY", "FAC_STATE", "FAC_ZIP", "FAC_COUNTY",
    "FAC_FIPS_CODE", "FAC_LAT", "FAC_LONG", "FAC_COLLECTION_METHOD", "FAC_REFERENCE_POINT",
    "FAC_ACCURACY_METERS", "FAC_FEDERAL_FLG", "FAC_MAJOR_FLAG", "FAC_ACTIVE_FLAG",
    "FAC_INSPECTION_COUNT", "FAC_DATE_LAST_INSPECTION", "FAC_INFORMAL_COUNT",
    "FAC_DATE_LAST_INFORMAL_ACTION", "FAC_FORMAL_ACTION_COUNT", "FAC_DATE_LAST_FORMAL_ACTION",
    "FAC_TOTAL_PENALTIES", "FAC_PENALTY_COUNT", "FAC_DATE_LAST_PENALTY", "FAC_LAST_PENALTY_AMT",
    "FAC_QTRS_WITH_NC", "FAC_PROGRAMS_WITH_SNC", "FAC_COMPLIANCE_STATUS", "FAC_SNC_FLG",
    "AIR_FLAG", "NPDES_FLAG", "SDWIS_FLAG", "RCRA_FLAG", "TRI_FLAG", "GHG_FLAG",
    "AIR_IDS", "NPDES_IDS", "RCRA_IDS", "SDWA_IDS", "TRI_IDS", "GHG_IDS",
    "FEC_CASE_IDS", "FEC_NUMBER_OF_CASES", "FEC_LAST_CASE_DATE", "FEC_TOTAL_PENALTIES",
    "FAC_NAICS_CODES", "FAC_SIC_CODES",
)  # fmt: skip
# Program flag column -> the program name stored in echo_programs (ECHO's own labels).
ECHO_PROGRAMS = (("AIR_FLAG", "CAA"), ("NPDES_FLAG", "CWA"), ("SDWIS_FLAG", "SDWA"),
                 ("RCRA_FLAG", "RCRA"), ("TRI_FLAG", "TRI"), ("GHG_FLAG", "GHG"))  # fmt: skip
ECHO_ID_COLUMNS = ("AIR_IDS", "NPDES_IDS", "RCRA_IDS", "SDWA_IDS", "TRI_IDS", "GHG_IDS")


def id_list(v: Any) -> list[str]:
    """A space- or comma-separated id list as published, split, order kept, duplicates out."""
    out: list[str] = []
    for part in re.split(r"[\s,]+", text(v) or ""):
        if part and part not in out:
            out.append(part)
    return out


def echo_rows(lines: Iterator[str], state: str, limit: int | None) -> list[dict[str, str]]:
    """The kept columns of the exporter's rows whose FAC_STATE is in the partition."""
    out: list[dict[str, str]] = []
    for r in csv.DictReader(lines):
        if state_partition(r.get("FAC_STATE")) != state:
            continue
        out.append({k: v for k in ECHO_KEEP if (v := " ".join((r.get(k) or "").split()))})
        if limit is not None and len(out) >= limit:
            break
    return out


class EchoFacilities(Adapter):
    source_id: ClassVar[str] = "us.epa.echo.facilities"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # regulated facilities (FRS), not people
    max_age_s: ClassVar[float] = 6 * 24 * 3600.0  # weekly file; one build reuses one download

    def __init__(self, client: DownloadClient | None = None) -> None:
        self.client = client or DownloadClient(min_interval_s=10.0, timeout_s=3600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "environmental",
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": ECHO_URL,
            "terms_url": DISCLAIMERS,
            "terms_summary": (
                "EPA ECHO Exporter (echo_exporter.zip, one CSV row per FRS facility with ECHO "
                "program data; refreshed weekly; columns defined in " + ECHO_COLUMNS_DOC + "). "
                "Free, no login or key; U.S. government data, public domain; EPA disclaims "
                "completeness and timeliness. echo.epa.gov robots.txt: Crawl-delay 10, "
                "/files/echodownloads/ not disallowed."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for st in (*us_states(), OTHER):
            yield {"state": st}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: state (a partition: a USPS code or 'other'); limit (fixtures); path (a
        hand-saved echo_exporter.zip read instead of downloading)."""
        p = request.params
        state = p.get("state", "")
        if state != OTHER and state not in us_states():
            raise ValueError(f"unknown state partition {state!r}")
        limit = int(p["limit"]) if p.get("limit") else None
        path, url, status = locate_zip(self.client, self.source_id, ECHO_URL, p, self.max_age_s)
        rows = echo_rows(member_lines(path, "ECHO_EXPORTER.csv"), state, limit)
        body = {"file": "echo_exporter.zip", "url": url, "state": state,
                "file_time": file_time(path).isoformat(), "rows": rows}  # fmt: skip
        return Fetched(self.source_id, f"{url}#state={state}", file_time(path), status,
                       canonical_json(body), "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the downloads page still links the exporter."""
        now = datetime.now(UTC)
        try:
            resp = self.client.get(ECHO_PAGE)
        except OSError as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = resp.status == 200 and b"echo_exporter.zip" in resp.content
        return HealthReport(self.source_id, ok, now, f"HTTP {resp.status}",
                            ("echo_exporter.zip",) if ok else ())  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        seen: set[str] = set()
        for r in sorted(data.get("rows") or [], key=canonical_json):
            rid = text(r.get("REGISTRY_ID"))
            if rid is not None and not rid.isdigit():
                continue
            key = rid or echo_fallback_id(r)
            if key is None or key in seen:
                continue
            seen.add(key)
            state = text(r.get("FAC_STATE"))
            fips = county_fips_of(r.get("FAC_FIPS_CODE"))
            lon, lat = coords(r.get("FAC_LONG"), r.get("FAC_LAT"))
            ctx = RecordContext(fetched, fips or state_jurisdiction(state), key,
                                "echo_facility", r)  # fmt: skip
            yield ctx.source_record()
            yield site_row(ctx, "echo_facility", key, **echo_columns(r, rid, fips, lon, lat))


def echo_fallback_id(r: Mapping[str, str]) -> str | None:
    """For a row without an FRS registry id (about 1 % of the file: permits not yet linked in
    FRS), its first program id, as '<column>:<id>' (e.g. NPDES_IDS:OHGQ00367)."""
    for col in ECHO_ID_COLUMNS:
        ids = id_list(r.get(col))
        if ids:
            return f"{col}:{ids[0]}"
    return None


def echo_columns(r: Mapping[str, str], rid: str | None, fips: str | None, lon: float | None,
                 lat: float | None) -> dict[str, Any]:  # fmt: skip
    programs = [name for col, name in ECHO_PROGRAMS if text(r.get(col)) == "Y"]
    ids = [f"{col}:{i}" for col in ECHO_ID_COLUMNS for i in id_list(r.get(col))]
    return {
        "registry_id": rid, "site_name": text(r.get("FAC_NAME")),
        "street": text(r.get("FAC_STREET")), "city": text(r.get("FAC_CITY")),
        "state_code": text(r.get("FAC_STATE")), "zip5": zip5(r.get("FAC_ZIP")),
        "county_fips": fips, "county_name": text(r.get("FAC_COUNTY")),
        "lon": lon, "lat": lat, "coord_datum": "NAD83" if lon is not None else None,
        "coord_method": text(r.get("FAC_COLLECTION_METHOD")),
        "coord_reference_point": text(r.get("FAC_REFERENCE_POINT")),
        "coord_accuracy_m": number(r.get("FAC_ACCURACY_METERS")),
        "status": text(r.get("FAC_COMPLIANCE_STATUS")),
        "echo_active_flag": text(r.get("FAC_ACTIVE_FLAG")),
        "echo_major_flag": text(r.get("FAC_MAJOR_FLAG")),
        "echo_federal_flag": text(r.get("FAC_FEDERAL_FLG")),
        "echo_programs": programs, "echo_program_ids": ids,
        "inspection_count": integer(r.get("FAC_INSPECTION_COUNT")),
        "last_inspection_on": mdy(r.get("FAC_DATE_LAST_INSPECTION")),
        "informal_action_count": integer(r.get("FAC_INFORMAL_COUNT")),
        "last_informal_action_on": mdy(r.get("FAC_DATE_LAST_INFORMAL_ACTION")),
        "formal_action_count": integer(r.get("FAC_FORMAL_ACTION_COUNT")),
        "last_formal_action_on": mdy(r.get("FAC_DATE_LAST_FORMAL_ACTION")),
        "penalty_count": integer(r.get("FAC_PENALTY_COUNT")),
        "total_penalties_usd": money(r.get("FAC_TOTAL_PENALTIES")),
        "last_penalty_on": mdy(r.get("FAC_DATE_LAST_PENALTY")),
        "last_penalty_usd": money(r.get("FAC_LAST_PENALTY_AMT")),
        "qtrs_with_nc": integer(r.get("FAC_QTRS_WITH_NC")),
        "programs_with_snc": integer(r.get("FAC_PROGRAMS_WITH_SNC")),
        "compliance_status": text(r.get("FAC_COMPLIANCE_STATUS")),
        "snc_flag": text(r.get("FAC_SNC_FLG")),
        "fec_case_ids": id_list(r.get("FEC_CASE_IDS")),
        "fec_case_count": integer(r.get("FEC_NUMBER_OF_CASES")),
        "fec_last_case_on": mdy(r.get("FEC_LAST_CASE_DATE")),
        "fec_total_penalties_usd": money(r.get("FEC_TOTAL_PENALTIES")),
        "naics_codes": id_list(r.get("FAC_NAICS_CODES")),
        "sic_codes": id_list(r.get("FAC_SIC_CODES")),
    }  # fmt: skip
