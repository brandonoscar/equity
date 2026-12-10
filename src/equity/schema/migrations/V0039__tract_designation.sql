-- A census tract on a published list of designated areas, as the list prints it: today the
-- Treasury list of Qualified Opportunity Zones designated for 2027 (IRC 1400Z-1).
--
-- tract_geoid     11-digit census tract GEOID (state, county, tract) as listed
-- designation     what the list designates (qualified_opportunity_zone)
-- designation_id  the list's own id for the area (QOZID, e.g. R01001020700-27)
-- list_name       which list (qoz_2027)
-- tract_vintage   the census tract vintage the list's GEOIDs follow, when the publisher's
--                 method states it (2020 for qoz_2027: eligibility read the 2020-2024 ACS)
-- area_class      the list's own class (Rural / Non-Rural)
-- valid_from      the first day the list says the designation applies
CREATE TABLE tract_designation (
    row_id            VARCHAR PRIMARY KEY,
    tract_geoid       VARCHAR NOT NULL CHECK (regexp_full_match(tract_geoid, '[0-9]{11}')),
    designation       VARCHAR NOT NULL CHECK (designation <> ''),
    designation_id    VARCHAR,
    list_name         VARCHAR NOT NULL CHECK (list_name <> ''),
    tract_vintage     INTEGER,
    area_class        VARCHAR,
    county_name       VARCHAR,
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
