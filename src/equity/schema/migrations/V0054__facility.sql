-- A facility: a physical site a register names (a power plant, later a data center, a
-- permitted emitter), with the coordinates and operator the register publishes.
--
-- facility_uid   <register>:<its id>, e.g. eia-plant:1
-- facility_kind  what the register says the site is (power_plant); a non-empty word, so a
--                new register adds kinds without rebuilding the table
-- operator_sos_id / operator_name  the operator as the register names it; operator_sos_id is
--                the business row of the same source (EIA-UTIL:<id>)
-- business_sos_id  the business row the same source emits for the site itself, if any
-- address_id     the site's street address as published (not geocoded)
-- county_fips    the county the register names, when it resolves to a FIPS code
-- latitude / longitude  as published, WGS84 degrees
-- naics, sector  the register's own codes and labels
-- capacity_mw    nameplate capacity of the site's operating units as published, when read
CREATE TABLE facility (
    row_id            VARCHAR PRIMARY KEY,
    facility_uid      VARCHAR NOT NULL CHECK (facility_uid <> ''),
    facility_kind     VARCHAR NOT NULL CHECK (facility_kind <> ''),
    facility_name     VARCHAR,
    operator_sos_id   VARCHAR,
    operator_name     VARCHAR,
    business_sos_id   VARCHAR,
    address_id        VARCHAR,
    county_fips       VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    latitude          DOUBLE CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude         DOUBLE CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    naics             VARCHAR,
    sector            VARCHAR,
    capacity_mw       DOUBLE CHECK (capacity_mw IS NULL OR capacity_mw >= 0),
    valid_from        DATE NOT NULL,
    valid_to          DATE,
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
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
