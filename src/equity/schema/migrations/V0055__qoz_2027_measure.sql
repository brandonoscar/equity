-- The 2027 Qualified Opportunity Zone list (us.treasury.qoz_2027, 2020 tracts) loads into
-- area_fact like the 2018 list (V0040), with one more measure:
--   qoz_rural_tract  1: Treasury lists the zone as "Rural", 0: "Non-Rural" (unit flag)
--
-- DuckDB cannot alter a CHECK constraint: rebuild area_fact with the wider measure list
-- (columns and every other constraint unchanged from V0040).
CREATE TABLE area_fact_v55 (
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
                           'qoz_eligibility_acs_end_year', 'qoz_rural_tract')),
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
INSERT INTO area_fact_v55 SELECT * FROM area_fact;
DROP TABLE area_fact;
ALTER TABLE area_fact_v55 RENAME TO area_fact;
