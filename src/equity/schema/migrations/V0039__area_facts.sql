-- Area-level facts: statistics a publisher states for a whole area (a state, county, census
-- tract, ZIP Code Tabulation Area, ZIP code or HUD Fair Market Rent area), the area's boundary
-- where one is published, and which area a parcel point lies in. Rents (HUD FMR and Small Area
-- FMR), American Community Survey 5-year estimates and LSC eviction filing counts first
-- (docs/sources/area-facts.md). docs/definitions.md defines every geo_type, measure and code.
--
-- Nothing here is about a person. A value is copied as the publisher states it: no index,
-- ratio, adjustment or score is computed (a search can divide two measures; the table never
-- stores the result).

-- DuckDB cannot alter a CHECK constraint: rebuild source with two more kinds.
--   area_statistics  publishers of statistics by area (Census ACS, HUD FMR, LSC)
--   boundary         publishers of area boundaries (Census TIGER/Line)
CREATE TABLE source_v39 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'building', 'area_statistics', 'boundary')),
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
INSERT INTO source_v39 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v39 RENAME TO source;

-- One published statistic: one measure for one area and period.
--   geo_type / geoid  the area, by the publisher's own code (state 2 digits, county 5,
--                     tract 11, zcta 5, zip 5, hud_fmr_area the HUD area code)
--   parent_geoid      the area the row is published within, when the publisher repeats a
--                     geoid under several parents (a Small Area FMR ZIP under each FMR area
--                     it is listed in); NULL otherwise
--   value / moe       the estimate and its margin of error (90 percent, ACS) as published;
--                     NULL when the publisher prints a code instead (value_code / moe_code)
--   period_start/end  the period the statistic describes (an ACS 5-year span, a HUD fiscal
--                     year, an LSC month)
--   vintage           the release it comes from (acs5_2024, fy2026, the tracker's update date)
CREATE TABLE area_fact (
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
                           'eviction_filings')),
    value              DOUBLE,
    moe                DOUBLE,
    value_code         BIGINT,
    moe_code           BIGINT,
    unit               VARCHAR NOT NULL CHECK (unit IN (
                           'count', 'usd', 'usd_per_month', 'usd_per_year', 'year')),
    period_start       DATE NOT NULL,
    period_end         DATE NOT NULL,
    vintage            VARCHAR NOT NULL CHECK (vintage <> ''),
    dataset            VARCHAR NOT NULL CHECK (dataset <> ''),
    publisher_variable VARCHAR NOT NULL CHECK (publisher_variable <> ''),
    CHECK (period_end >= period_start),
    CHECK (value IS NOT NULL OR value_code IS NOT NULL),
    CHECK (value_code IS NULL OR value IS NULL),
    CHECK (moe_code IS NULL OR moe IS NULL),
    -- provenance (required on every fact table; checked by quality.gates)
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash        VARCHAR,
    -- transaction time
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

-- One published area boundary: the polygon's rings as JSON ([[[lon, lat], ...], ...], outer
-- rings and holes in one list; the even-odd rule subtracts holes), 6 decimals, in coord_datum,
-- with its bounding box. land_m2 / water_m2 and the internal point are the publisher's own
-- (TIGER ALAND, AWATER, INTPTLON, INTPTLAT); NULL when not published.
CREATE TABLE area_boundary (
    row_id        VARCHAR PRIMARY KEY,
    geo_type      VARCHAR NOT NULL CHECK (geo_type IN ('tract', 'hud_fmr_area')),
    geoid         VARCHAR NOT NULL CHECK (geoid <> ''),
    geo_name      VARCHAR,
    vintage       VARCHAR NOT NULL CHECK (vintage <> ''),
    land_m2       DOUBLE,
    water_m2      DOUBLE,
    intpt_lon     DOUBLE,
    intpt_lat     DOUBLE,
    coord_datum   VARCHAR NOT NULL CHECK (coord_datum IN ('NAD83', 'WGS84')),
    geom_rings    VARCHAR NOT NULL CHECK (geom_rings <> ''),
    vertex_count  INTEGER NOT NULL CHECK (vertex_count >= 3),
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

-- Derived: which loaded area_boundary polygon of each geo_type contains a parcel point, by
-- the even-odd point-in-polygon rule (equity.area_points, rule area.point_in_polygon). One row
-- per (point, containing polygon); a point inside the extent of the geo_type's polygons read
-- (boundaries_loaded of them) but in none of them gets one row with no area (geoid NULL). A
-- point outside that extent gets no row for the geo_type.
CREATE TABLE point_in_area (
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
    geo_type          VARCHAR NOT NULL CHECK (geo_type IN ('tract', 'hud_fmr_area')),
    geoid             VARCHAR,                -- the containing area; NULL: inside no polygon
    boundary_row_id   VARCHAR,                -- the area_boundary row cited
    boundary_source_id VARCHAR,
    boundary_vintage  VARCHAR,
    boundaries_loaded INTEGER NOT NULL CHECK (boundaries_loaded >= 1),
    CHECK ((geoid IS NULL) = (boundary_row_id IS NULL)),
    CHECK ((boundary_row_id IS NULL) = (boundary_vintage IS NULL))
);
