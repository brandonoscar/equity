"""What each table is, so loaders, gates and as-of queries treat them uniformly."""

from __future__ import annotations

from dataclasses import dataclass

# Columns every fact table carries. The provenance gate fails the build if any is null/empty.
PROVENANCE_COLUMNS: tuple[str, ...] = (
    "source_record_id",
    "source_id",
    "jurisdiction",
    "record_key",
    "source_uri",
    "retrieved_at",
    "content_sha256",
)
TRANSACTION_COLUMNS: tuple[str, ...] = ("ingested_at", "superseded_at")
# Columns the loader owns. Callers never pass them.
LOADER_COLUMNS: tuple[str, ...] = ("row_id", "fact_hash", *TRANSACTION_COLUMNS)


@dataclass(frozen=True)
class FactTable:
    name: str
    # Natural key of one fact *within one source*. A new version with the same key
    # supersedes the old one. source_id is always prepended.
    domain_key: tuple[str, ...]
    # Valid-time column(s): a single event date, or a (valid_from, valid_to) interval.
    event_date: str | None = None
    interval: bool = False
    # Date columns that must not be later than the retrieval date.
    not_after_retrieval: tuple[str, ...] = ()
    # Columns excluded from change detection: the first loaded value is kept (e.g. the date a
    # snapshot value was first observed).
    unhashed: tuple[str, ...] = ()
    # Columns added after rows were stored: part of change detection only where they are filled.
    # Hashed when empty too, they would give every stored row another fact_hash, and the next
    # poll of each source would store all its rows a second time.
    hashed_if_filled: tuple[str, ...] = ()


FACT_TABLES: dict[str, FactTable] = {
    t.name: t
    for t in (
        FactTable("party", ("party_id",)),
        FactTable("party_identifier", ("party_id", "sos_id", "id_type", "id_value")),
        FactTable("data_issue", ("record_key", "issue_code")),
        FactTable("business", ("sos_id", "valid_from"), interval=True),
        FactTable("business_role", ("sos_id", "party_id", "role", "valid_from"), interval=True),
        FactTable("parcel", ("parcel_uid",), hashed_if_filled=("legal_desc_raw",)),  # V0067
        # One current location per (source, parcel); valid_from = first observed (V0037).
        FactTable("parcel_geometry", ("parcel_uid",), interval=True, unhashed=("valid_from",)),
        FactTable("zoning_district", ("zone_uid",)),
        FactTable("facility", ("facility_uid", "valid_from"), interval=True),  # V0054
        FactTable("code_link", ("jurisdiction_uid",)),
        FactTable("parcel_link", ("from_parcel_uid", "link_type")),
        FactTable("house_price_index", ("geo_level", "geo_id", "year", "period")),
        FactTable("building_footprint", ("building_uid",)),
        # V0038: FEMA National Flood Hazard Layer polygons (us.fema.nfhl).
        FactTable("flood_hazard_area", ("area_uid",)),
        FactTable("flood_map_panel", ("panel_uid",)),
        # V0039: area-level statistics (ACS, HUD FMR/SAFMR, LSC) and area boundaries.
        FactTable(
            "area_fact",
            ("geo_type", "geoid", "parent_geoid", "measure", "period_start", "period_end"),
        ),
        FactTable("area_boundary", ("geo_type", "geoid", "vintage")),
        # V0040: EPA sites and boundaries, NWI wetlands, Census 2010-2020 tract relationship.
        FactTable("tract_relationship", ("tract_2020", "tract_2010", "relationship_vintage")),
        FactTable("env_site", ("site_uid",)),
        FactTable("env_site_boundary", ("boundary_uid",)),
        FactTable("wetland_area", ("wetland_uid",)),
        # V0041: oil and gas wells as each regulator publishes them (config/wells/).
        FactTable("oil_gas_well", ("well_uid",)),
        # V0050: HMDA loan records (FFIEC Data Browser, loan terms only).
        FactTable("hmda_loan", ("loan_uid",)),
        FactTable(
            "assessment_ratio", ("geo_level", "geo_id", "year", "property_class", "ratio_kind")
        ),
        FactTable(
            "death_record", ("case_number", "record_kind"), not_after_retrieval=("death_date",)
        ),
        FactTable("parcel_assessment", ("parcel_uid", "tax_year"), interval=True),
        FactTable(
            "ownership_period",
            ("parcel_uid", "owner_seq", "valid_from"),
            interval=True,
            not_after_retrieval=("valid_from",),
        ),
        FactTable(
            "owner_snapshot",
            ("parcel_uid", "owner_seq"),
            not_after_retrieval=("observed_on",),
            unhashed=("observed_on",),
        ),
        # V0061: the bank, mortgage company or tax service a tax roll names for the parcel.
        FactTable(
            "parcel_lender_listing",
            ("parcel_uid",),
            not_after_retrieval=("observed_on",),
            unhashed=("observed_on",),
        ),
        FactTable(
            "instrument",
            ("instrument_uid",),
            event_date="recorded_on",
            not_after_retrieval=("recorded_on", "executed_on"),
        ),
        FactTable("instrument_party", ("instrument_uid", "role", "seq")),
        FactTable("instrument_parcel", ("instrument_uid", "parcel_uid")),
        FactTable("instrument_ref", ("from_uid", "to_uid", "ref_type")),
        FactTable("instrument_image", ("instrument_uid", "page_no")),
        # Documents an index dates only by year (V0059): recorded_year is a year, not a date.
        FactTable("instrument_year", ("instrument_uid",)),
        FactTable("instrument_year_party", ("instrument_uid", "role", "seq")),
        FactTable(
            "court_case",
            ("case_uid",),
            event_date="filed_on",
            not_after_retrieval=("filed_on", "closed_on"),
        ),
        FactTable("case_party", ("case_uid", "role", "party_id")),
        FactTable(
            "judgment",
            ("judgment_uid",),
            event_date="entered_on",
            not_after_retrieval=("entered_on",),
        ),
        FactTable(
            "judgment_event",
            ("judgment_uid", "event", "event_date"),
            event_date="event_date",
            not_after_retrieval=("event_date",),
        ),
        FactTable(
            "bankruptcy",
            ("case_uid",),
            event_date="petition_on",
            not_after_retrieval=("petition_on", "discharge_on", "dismissed_on", "converted_on"),
        ),
        FactTable(
            "docket_entry",
            ("case_uid", "entry_no", "entry_date", "text"),
            event_date="entry_date",
            not_after_retrieval=("entry_date",),
        ),
        FactTable("tax_bill", ("parcel_uid", "tax_year", "ticket"), event_date="as_of"),
        FactTable(
            "tax_delinquency_snapshot",
            ("parcel_uid", "certificate_no"),
            not_after_retrieval=("observed_on",),
            unhashed=("observed_on",),
        ),
        # One lien (record_key) can print several stages, tax years and certificates for a
        # parcel on one day; the stage leads status_raw (equity.adapters.tax_sale_events).
        FactTable(
            "tax_sale_event",
            (
                "record_key",
                "parcel_uid",
                "event",
                "event_date",
                "tax_year",
                "certificate_no",
                "status_raw",
            ),
            event_date="event_date",
            not_after_retrieval=("event_date",),
        ),
        # V0025: claims, liens and clocks (the buyer's answers, 2026-12-01).
        FactTable(
            "record_coverage",
            ("county_fips", "record_class"),
            not_after_retrieval=("refreshed_on",),
        ),
        FactTable("judgment_obligor", ("judgment_uid", "party_id")),
        FactTable(
            "judgment_lien_filing",
            ("judgment_uid", "county_fips", "venue", "filing_kind", "filed_on"),
            event_date="filed_on",
            not_after_retrieval=("filed_on",),
        ),
        FactTable(
            "clock_event",
            ("judgment_uid", "event", "event_date"),
            event_date="event_date",
            not_after_retrieval=("event_date",),
        ),
        FactTable("claim_holder", ("claim_uid", "claim_kind", "holder_party_id")),
        FactTable("judgment_detail", ("judgment_uid",)),
        FactTable("instrument_terms", ("instrument_uid",)),
        FactTable("instrument_fact", ("instrument_uid", "fact")),  # V0029
        FactTable(
            "title_vesting",
            ("parcel_uid", "party_id", "valid_from"),
            interval=True,
            not_after_retrieval=("valid_from",),
        ),
        FactTable(
            "value_estimate",
            ("parcel_uid", "basis", "provider", "as_of"),
            event_date="as_of",
            not_after_retrieval=("as_of",),
        ),
        FactTable("forced_sale", ("sale_uid",)),
        FactTable(
            "surplus_claim",
            ("sale_uid", "claimant_party_id", "filed_on"),
            event_date="filed_on",
            not_after_retrieval=("filed_on",),
        ),
        FactTable(
            "bankruptcy_event",
            ("case_uid", "event", "event_date"),
            event_date="event_date",
            not_after_retrieval=("event_date",),
        ),
    )
}

# Provenance backbone tables, loaded insert-if-absent by primary key.
PROVENANCE_TABLES: dict[str, str] = {
    "source": "source_id",
    "fetch_log": "fetch_id",
    "source_record": "source_record_id",
}

# Lookup/derived tables that are not source facts.
OTHER_TABLES: dict[str, str] = {
    "address": "address_id",
    "entity": "entity_id",
    "entity_link": "link_id",
    "review_queue": "link_id",
    "rule_run": "run_id",
    "rule_output": "row_id",
    # V0025 derived rows of a rule run, and the append-only match decision log.
    "lien_status": "row_id",
    "judgment_clock": "row_id",
    "derived_fact": "row_id",  # V0026: replaces flag
    "match_decision": "decision_id",
    # V0038: the flood zone of a parcel point or building centroid (equity.flood_zones).
    "flood_zone_point": "row_id",
    # V0039: the area (census tract, HUD FMR area) a parcel point lies in (equity.area_points).
    "point_in_area": "row_id",
    # V0040: the NPL site boundary or NWI wetland a parcel point lies in (equity.env_points).
    "point_in_env_area": "row_id",
    # V0041: distance from a parcel point to the nearest well in its county (equity.well_distance).
    "parcel_well_distance": "row_id",
    # V0042: a recorded document's court case, by its printed case number (equity.case_links).
    "instrument_case": "row_id",
    # V0050: HMDA loans that could be a recorded mortgage (equity.hmda_candidates).
    "mortgage_loan_candidate": "row_id",
    # V0065: documents read page by page so their text can be searched (equity.documents). The
    # PDF is never stored, only its scrubbed text per page.
    "document": "document_uid",
    "document_page": "row_id",
}


def primary_key(table: str) -> str:
    if table in FACT_TABLES:
        return "row_id"
    if table in PROVENANCE_TABLES:
        return PROVENANCE_TABLES[table]
    if table in OTHER_TABLES:
        return OTHER_TABLES[table]
    raise KeyError(f"unknown table {table!r}")


def all_tables() -> list[str]:
    return sorted([*FACT_TABLES, *PROVENANCE_TABLES, *OTHER_TABLES])
