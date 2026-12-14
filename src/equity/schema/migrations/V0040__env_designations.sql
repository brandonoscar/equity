-- Environmental sites and area designations: EPA Superfund NPL sites (points and published
-- site boundaries), EPA brownfield properties (ACRES, as Cleanups in My Community publishes
-- them), ECHO regulated facilities with their published inspection, violation, enforcement
-- and penalty counts, USFWS National Wetlands Inventory polygons, the 2018 Qualified
-- Opportunity Zone tract list (as area_fact rows) and the Census 2010-2020 tract
-- relationship file. docs/sources/environment-designations.md says where each comes from;
-- docs/definitions.md defines every column and value.
--
-- Nothing here is a risk label, score or buffer: a site's status, dates and counts are copied
-- as the publisher states them, and a parcel is tied to a polygon only by the plain even-odd
-- point-in-polygon rule (equity.env_points). Screens ("NPL site within X m", "wetland on
-- the parcel") are saved searches (config/searches/).

-- DuckDB cannot alter a CHECK constraint: rebuild source with two more kinds.
--   environmental  publishers of environmental site, facility or resource records (EPA, USFWS)
--   designation    publishers of lists of designated areas (Treasury / CDFI Fund QOZ list)
CREATE TABLE source_v40 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'building', 'area_statistics', 'boundary', 'environmental',
                          'designation')),
    jurisdiction      VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    access_method     VARCHAR NOT NULL CHECK (access_method IN (
                          'bulk', 'api', 'arcgis', 'feed', 'html', 'manual', 'fixture')),
    base_url          VARCHAR NOT NULL CHECK (base_url <> ''),
    terms_url         VARCHAR,
    terms_summary     VARCHAR NOT NULL CHECK (terms_summary <> ''),
    terms_checked_on  DATE,
    robots_checked_on DATE,
    cost_model        VARCHAR NOT NULL CHECK (cost_model <> '')
);
INSERT INTO source_v40 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v40 RENAME TO source;

-- area_fact gains the Opportunity Zone measures and the units they need (rebuilt the same way;
-- columns and every other constraint unchanged from V0039).
--   qoz_designated                1: the tract is on the list (unit flag)
--   qoz_contiguous_tract          1: listed as "Non-LIC Contiguous", 0: "Low-Income Community"
--   qoz_eligibility_acs_end_year  the last year of the ACS 5-year span the list names
CREATE TABLE area_fact_v40 (
    row_id             VARCHAR PRIMARY KEY,
    geo_type           VARCHAR NOT NULL CHECK (geo_type IN (
                           'state', 'county', 'tract', 'zcta', 'zip', 'hud_fmr_area')),
    geoid              VARCHAR NOT NULL CHECK (geoid <> ''),
    parent_geoid       VARCHAR,
    geo_name           VARCHAR,
    measure            VARCHAR NOT NULL CHECK (measure IN (
                           'population', 'median_household_income', 'median_gross_rent',
                           'median_home_value', 'median_year_built', 'housing_units',
                           'occupied_units', 'vacant_units', 'owner_occupied_units',
                           'renter_occupied_units', 'vacant_for_rent',
                           'vacant_rented_not_occupied', 'vacant_for_sale',
                           'vacant_sold_not_occupied', 'vacant_seasonal',
                           'vacant_migrant_workers', 'vacant_other',
                           'poverty_status_determined', 'below_poverty_level',
                           'fmr_0br', 'fmr_1br', 'fmr_2br', 'fmr_3br', 'fmr_4br',
                           'safmr_0br', 'safmr_1br', 'safmr_2br', 'safmr_3br', 'safmr_4br',
                           'eviction_filings',
                           'qoz_designated', 'qoz_contiguous_tract',
                           'qoz_eligibility_acs_end_year')),
    value              DOUBLE,
    moe                DOUBLE,
    value_code         BIGINT,
    moe_code           BIGINT,
    unit               VARCHAR NOT NULL CHECK (unit IN (
                           'count', 'usd', 'usd_per_month', 'usd_per_year', 'year', 'flag')),
    period_start       DATE NOT NULL,
    period_end         DATE NOT NULL,
    vintage            VARCHAR NOT NULL CHECK (vintage <> ''),
    dataset            VARCHAR NOT NULL CHECK (dataset <> ''),
    publisher_variable VARCHAR NOT NULL CHECK (publisher_variable <> ''),
    CHECK (period_end >= period_start),
    CHECK (value IS NOT NULL OR value_code IS NOT NULL),
    CHECK (value_code IS NULL OR value IS NULL),
    CHECK (moe_code IS NULL OR moe IS NULL),
    CHECK (unit <> 'flag' OR value IN (0, 1)),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
INSERT INTO area_fact_v40 SELECT * FROM area_fact;
DROP TABLE area_fact;
ALTER TABLE area_fact_v40 RENAME TO area_fact;

-- One row of the Census Bureau's 2020 census tract to 2010 census tract relationship file:
-- a 2020 tract and a 2010 tract that share land or water, with the shared part's area and
-- both tracts' whole areas (square metres), as published. A 2020 tract can have several rows
-- (one per 2010 tract it overlaps) and so can a 2010 tract. No share or weight is stored: a
-- search divides arealand_part by arealand_2010 (or _2020) itself.
CREATE TABLE tract_relationship (
    row_id           VARCHAR PRIMARY KEY,
    tract_2020       VARCHAR NOT NULL CHECK (regexp_full_match(tract_2020, '[0-9]{11}')),
    tract_2010       VARCHAR NOT NULL CHECK (regexp_full_match(tract_2010, '[0-9]{11}')),
    name_2020        VARCHAR,
    name_2010        VARCHAR,
    arealand_2020    DOUBLE,
    areawater_2020   DOUBLE,
    arealand_2010    DOUBLE,
    areawater_2010   DOUBLE,
    arealand_part    DOUBLE,
    areawater_part   DOUBLE,
    relationship_vintage VARCHAR NOT NULL CHECK (relationship_vintage <> ''),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- One site or facility as an EPA program publishes it. Columns common to every program
-- first; then each program's own columns (NULL for the other programs):
--   program  superfund_npl     Superfund National Priorities List site (SEMS)
--            brownfield_acres  brownfield property in ACRES, as Cleanups in My Community
--                              publishes it
--            echo_facility     facility in the ECHO Exporter (FRS registry id)
-- Indicator and status text is stored as published (Y, N, U...; "NPL Site", "Deleted from
-- the Final NPL"...); counts and amounts are ECHO's own, over ECHO's own windows (five
-- years, twelve quarters), as of the file's date.
CREATE TABLE env_site (
    row_id            VARCHAR PRIMARY KEY,
    site_uid          VARCHAR NOT NULL CHECK (site_uid <> ''),  -- <program>:<program_site_id>
    program           VARCHAR NOT NULL CHECK (program IN (
                          'superfund_npl', 'brownfield_acres', 'echo_facility')),
    program_site_id   VARCHAR NOT NULL CHECK (program_site_id <> ''),
    registry_id       VARCHAR,                -- EPA Facility Registry Service id
    epa_id            VARCHAR,                -- SEMS EPA id (12 characters, e.g. OHD000000000)
    site_name         VARCHAR,
    street            VARCHAR,
    city              VARCHAR,
    state_code        VARCHAR,
    zip5              VARCHAR,
    county_fips       VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    county_name       VARCHAR,
    lon               DOUBLE CHECK (lon IS NULL OR lon BETWEEN -180 AND 180),
    lat               DOUBLE CHECK (lat IS NULL OR lat BETWEEN -90 AND 90),
    coord_datum       VARCHAR CHECK (coord_datum IS NULL OR coord_datum IN ('NAD83', 'WGS84')),
    coord_method      VARCHAR,                -- the publisher's collection method text
    coord_reference_point VARCHAR,
    coord_accuracy_m  DOUBLE,
    status            VARCHAR,                -- the program's status text as published
    -- superfund_npl (EPA "Superfund NPL Sites with Status Information")
    npl_hrs_score     DOUBLE,                 -- Hazard Ranking System score (Site_Score)
    npl_proposed_on   DATE,
    npl_listed_on     DATE,
    npl_construction_completed_on DATE,
    npl_noid_on       DATE,                   -- Notice of Intent to Delete
    npl_deleted_on    DATE,
    npl_partial_deletion VARCHAR,             -- as published
    -- brownfield_acres (Cleanups in My Community, sites with a brownfield property id)
    bf_property_name  VARCHAR,
    bf_assess_ind     VARCHAR,
    bf_cleanup_ind    VARCHAR,
    bf_rlf_ind        VARCHAR,
    bf_ic_code        VARCHAR,
    bf_ready_for_reuse_ind VARCHAR,
    cimc_refreshed_on DATE,                   -- DATA_REFRESH_DT
    -- echo_facility (ECHO Exporter)
    echo_active_flag  VARCHAR,
    echo_major_flag   VARCHAR,
    echo_federal_flag VARCHAR,
    echo_programs     VARCHAR[],              -- CAA, CWA, SDWA, RCRA, TRI, GHG flagged Y
    echo_program_ids  VARCHAR[],              -- '<column>:<id>' from AIR_IDS, NPDES_IDS...
    inspection_count  INTEGER,
    last_inspection_on DATE,
    informal_action_count INTEGER,
    last_informal_action_on DATE,
    formal_action_count INTEGER,
    last_formal_action_on DATE,
    penalty_count     INTEGER,
    total_penalties_usd DECIMAL(18, 2),
    last_penalty_on   DATE,
    last_penalty_usd  DECIMAL(18, 2),
    qtrs_with_nc      INTEGER,
    programs_with_snc INTEGER,
    compliance_status VARCHAR,
    snc_flag          VARCHAR,
    fec_case_ids      VARCHAR[],              -- ICIS federal enforcement case numbers
    fec_case_count    INTEGER,
    fec_last_case_on  DATE,
    fec_total_penalties_usd DECIMAL(18, 2),
    naics_codes       VARCHAR[],
    sic_codes         VARCHAR[],
    CHECK ((lon IS NULL) = (lat IS NULL)),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- One site boundary polygon EPA publishes ("National NPL Superfund Site Boundaries"): the
-- polygon's rings as JSON ([[[lon, lat], ...], ...], outer rings and holes in one list), 6
-- decimals, WGS84 as the layer serves them with outSR=4326, with its bounding box. EPA's
-- site contact name, telephone and e-mail are not loaded.
CREATE TABLE env_site_boundary (
    row_id            VARCHAR PRIMARY KEY,
    boundary_uid      VARCHAR NOT NULL CHECK (boundary_uid <> ''),
    site_uid          VARCHAR NOT NULL CHECK (site_uid <> ''),  -- superfund_npl:<epa_id>
    epa_id            VARCHAR NOT NULL CHECK (epa_id <> ''),
    site_name         VARCHAR,
    feature_class     VARCHAR,                -- SITE_FEATURE_CLASS as published
    feature_type      VARCHAR,
    feature_name      VARCHAR,
    feature_source    VARCHAR,
    npl_status_code   VARCHAR,
    federal_facility_code VARCHAR,
    last_changed_on   DATE,
    created_on        DATE,
    gis_area          DOUBLE,
    gis_area_units    VARCHAR,
    coord_datum       VARCHAR NOT NULL CHECK (coord_datum IN ('NAD83', 'WGS84')),
    geom_rings        VARCHAR NOT NULL CHECK (geom_rings <> ''),
    vertex_count      INTEGER NOT NULL CHECK (vertex_count >= 3),
    xmin DOUBLE NOT NULL,
    ymin DOUBLE NOT NULL,
    xmax DOUBLE NOT NULL,
    ymax DOUBLE NOT NULL,
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- One National Wetlands Inventory polygon as the USFWS Wetlands map service publishes it:
-- the Cowardin classification code (ATTRIBUTE), FWS's WETLAND_TYPE group, ACRES as given,
-- and the polygon (WGS84 as served with outSR=4326, 6 decimals). fetch_window is the box
-- the polygon was fetched for (a county's extent); a polygon is listed once per fetch that
-- meets it.
CREATE TABLE wetland_area (
    row_id            VARCHAR PRIMARY KEY,
    wetland_uid       VARCHAR NOT NULL CHECK (wetland_uid <> ''),  -- the layer's GlobalID
    attribute         VARCHAR,                -- Cowardin code as published, e.g. PFO1A
    wetland_type      VARCHAR,                -- as published, e.g. Freshwater Pond
    qaqc_code         VARCHAR,
    acres             DOUBLE,                 -- as published
    fetch_county_fips VARCHAR NOT NULL CHECK (length(fetch_county_fips) = 5),
    coord_datum       VARCHAR NOT NULL CHECK (coord_datum IN ('NAD83', 'WGS84')),
    geom_rings        VARCHAR NOT NULL CHECK (geom_rings <> ''),
    vertex_count      INTEGER NOT NULL CHECK (vertex_count >= 3),
    xmin DOUBLE NOT NULL,
    ymin DOUBLE NOT NULL,
    xmax DOUBLE NOT NULL,
    ymax DOUBLE NOT NULL,
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- Derived: which loaded environmental polygon of each layer contains a parcel point, by the
-- even-odd point-in-polygon rule (equity.env_points, rule env.point_in_polygon). One row per
-- (point, containing polygon); a point inside the extent of the layer's polygons read
-- (features_loaded of them) but in none of them gets one row with no feature (feature_uid
-- NULL); a point outside that extent gets no row for the layer.
--   layer  npl_site_boundary  env_site_boundary (us.epa.npl_boundaries)
--          nwi_wetland        wetland_area (us.fws.nwi)
CREATE TABLE point_in_env_area (
    row_id            VARCHAR PRIMARY KEY,
    rule_id           VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version      VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on       DATE NOT NULL,
    subject_kind      VARCHAR NOT NULL CHECK (subject_kind IN ('parcel')),
    subject_id        VARCHAR NOT NULL CHECK (subject_id <> ''),       -- parcel_uid
    subject_source_id VARCHAR NOT NULL CHECK (subject_source_id <> ''),
    subject_row_id    VARCHAR NOT NULL CHECK (subject_row_id <> ''),   -- parcel_geometry row
    county_fips       VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    point_method      VARCHAR NOT NULL CHECK (point_method IN (
                          'server_centroid', 'ring_centroid', 'source_point')),
    lon               DOUBLE NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat               DOUBLE NOT NULL CHECK (lat BETWEEN -90 AND 90),
    layer             VARCHAR NOT NULL CHECK (layer IN ('npl_site_boundary', 'nwi_wetland')),
    feature_uid       VARCHAR,                -- boundary_uid / wetland_uid; NULL: in none
    feature_row_id    VARCHAR,                -- the env_site_boundary / wetland_area row cited
    feature_source_id VARCHAR,
    site_uid          VARCHAR,                -- npl_site_boundary: the env_site it bounds
    attribute         VARCHAR,                -- nwi_wetland: copied from the cited row
    wetland_type      VARCHAR,                -- nwi_wetland: copied from the cited row
    features_loaded   INTEGER NOT NULL CHECK (features_loaded >= 1),
    CHECK ((feature_uid IS NULL) = (feature_row_id IS NULL)),
    CHECK ((feature_row_id IS NULL) = (feature_source_id IS NULL))
);
