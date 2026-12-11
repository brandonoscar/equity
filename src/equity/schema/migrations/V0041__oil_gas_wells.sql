-- Oil and gas wells as state regulators (and the USGS orphaned well database) publish them,
-- and the distance from each parcel point to the nearest published well in its county
-- (equity.well_distance). docs/definitions.md defines every column; docs/sources/
-- wells-minerals.md says where the rows come from and what is not loaded.
--
-- V0040 (environmental sites and designations) also rebuilt `source`; this rebuild keeps its
-- kinds (environmental, designation) and adds one.
--
-- Nothing here is a judgment: a well's type, status and dates are copied as published;
-- orphan_list is set only where the publisher's own status or list names the well orphaned
-- or abandoned (the exact published values per source are in config/wells/); the parcel link
-- stores distances in meters and counts, never a near / far label.

-- DuckDB cannot alter a CHECK constraint: rebuild source with one more kind.
--   oil_gas_regulator  publishers of oil and gas well records (state commissions, USGS)
CREATE TABLE source_v41 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'building', 'area_statistics', 'boundary', 'environmental',
                          'designation', 'oil_gas_regulator')),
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
INSERT INTO source_v41 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v41 RENAME TO source;

-- One well record as one publisher lists it (one row of one layer or file). The same physical
-- well can appear in several sources (a state list and the USGS orphan database) and, in a
-- few states, in two layers of one publisher; api10 joins them.
--   well_uid         publisher_layer + ':' + the publisher's own row key (API, permit, record id)
--   api_raw / api10  the identifier as published, and the 10-digit API well number (state 2,
--                    county 3, sequence 5) read from it by the source's stated rule; NULL when
--                    it cannot be read or its state code is not the well's state's
--   orphan_list      'orphaned' / 'abandoned' only where the publisher's status or list says so
--   lon / lat        the publisher's point as its map service serves it in WGS84 (outSR 4326);
--                    source_srid is the layer's own spatial reference
CREATE TABLE oil_gas_well (
    row_id                 VARCHAR PRIMARY KEY,
    well_uid               VARCHAR NOT NULL CHECK (well_uid <> ''),
    publisher_layer        VARCHAR NOT NULL CHECK (publisher_layer <> ''),
    state                  VARCHAR NOT NULL CHECK (length(state) = 2),
    county_fips            VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    county_name            VARCHAR,
    api_raw                VARCHAR,
    api10                  VARCHAR CHECK (api10 IS NULL OR regexp_full_match(api10, '[0-9]{10}')),
    permit_number          VARCHAR,
    well_name              VARCHAR,
    well_number            VARCHAR,
    lease_name             VARCHAR,
    field_name             VARCHAR,
    operator_name          VARCHAR,
    operator_id            VARCHAR,
    well_type              VARCHAR,
    well_type_code         VARCHAR,
    status                 VARCHAR,
    status_code            VARCHAR,
    status_date            DATE,
    orphan_list            VARCHAR CHECK (orphan_list IS NULL
                                          OR orphan_list IN ('orphaned', 'abandoned')),
    orphan_program_status  VARCHAR,
    permit_date            DATE,
    spud_date              DATE,
    completion_date        DATE,
    plug_date              DATE,
    last_production_date   DATE,
    last_production_year   INTEGER,
    cum_oil_bbl            DOUBLE,
    cum_gas_mcf            DOUBLE,
    cum_water_bbl          DOUBLE,
    total_depth_ft         DOUBLE,
    well_config            VARCHAR,
    unconventional         BOOLEAN,
    mineral_lease_type     VARCHAR,
    mineral_owner_type     VARCHAR,
    federal_mineral_rights VARCHAR,
    surface_owner_type     VARCHAR,
    lon                    DOUBLE CHECK (lon IS NULL OR lon BETWEEN -180 AND 180),
    lat                    DOUBLE CHECK (lat IS NULL OR lat BETWEEN -90 AND 90),
    location_method        VARCHAR CHECK (location_method IS NULL
                                          OR location_method IN ('service_point')),
    source_srid            INTEGER,
    CHECK ((lon IS NULL) = (lat IS NULL)),
    CHECK ((lon IS NULL) = (location_method IS NULL)),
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

-- Derived (rule well.nearest_in_county, equity.well_distance): for one parcel point and one
-- well source, the great-circle distance in meters to the nearest well of that source whose
-- county_fips is the parcel's county, and to the nearest such well with an orphan_list value.
-- wells_searched counts the source's wells with a point in that county; a parcel in a county
-- where the source has none gets no row (nothing was searched). wells_in_parcel counts the
-- wells searched that lie inside the parcel's polygon where parcel_geometry keeps one, NULL
-- where it does not.
CREATE TABLE parcel_well_distance (
    row_id                   VARCHAR PRIMARY KEY,
    rule_id                  VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version             VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on              DATE NOT NULL,
    parcel_uid               VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    subject_source_id        VARCHAR NOT NULL CHECK (subject_source_id <> ''),
    subject_row_id           VARCHAR NOT NULL CHECK (subject_row_id <> ''),  -- parcel_geometry row
    county_fips              VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    point_method             VARCHAR NOT NULL CHECK (point_method IN (
                                 'server_centroid', 'ring_centroid', 'source_point')),
    lon                      DOUBLE NOT NULL CHECK (lon BETWEEN -180 AND 180),
    lat                      DOUBLE NOT NULL CHECK (lat BETWEEN -90 AND 90),
    well_source_id           VARCHAR NOT NULL CHECK (well_source_id <> ''),
    wells_searched           INTEGER NOT NULL CHECK (wells_searched >= 1),
    nearest_well_row_id      VARCHAR NOT NULL CHECK (nearest_well_row_id <> ''),
    nearest_well_uid         VARCHAR NOT NULL CHECK (nearest_well_uid <> ''),
    nearest_api10            VARCHAR,
    nearest_distance_m       DOUBLE NOT NULL CHECK (nearest_distance_m >= 0),
    listed_wells_searched    INTEGER NOT NULL CHECK (listed_wells_searched >= 0),
    nearest_listed_row_id    VARCHAR,
    nearest_listed_uid       VARCHAR,
    nearest_listed_api10     VARCHAR,
    nearest_listed_list      VARCHAR CHECK (nearest_listed_list IS NULL
                                            OR nearest_listed_list IN ('orphaned', 'abandoned')),
    nearest_listed_distance_m DOUBLE CHECK (nearest_listed_distance_m IS NULL
                                            OR nearest_listed_distance_m >= 0),
    polygon_kept             BOOLEAN NOT NULL,
    wells_in_parcel          INTEGER CHECK (wells_in_parcel IS NULL OR wells_in_parcel >= 0),
    CHECK ((listed_wells_searched = 0) = (nearest_listed_row_id IS NULL)),
    CHECK ((nearest_listed_row_id IS NULL) = (nearest_listed_distance_m IS NULL)),
    CHECK ((nearest_listed_row_id IS NULL) = (nearest_listed_list IS NULL)),
    CHECK (polygon_kept = (wells_in_parcel IS NOT NULL))
);
