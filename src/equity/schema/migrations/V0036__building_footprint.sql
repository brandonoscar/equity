-- Building footprints (Overture Maps buildings theme): one row per building, assigned to the
-- county whose boundary contains its centroid. A source kind for building-footprint
-- publishers. No geometry is stored here: the raw extract (data/raw) keeps each footprint's
-- WKB, so the centroid and area can be re-derived. Per-parcel building facts need parcel
-- polygons (parcel_geometry), which no adapter loads yet (docs/sources/building-footprints.md).

-- DuckDB cannot alter a CHECK constraint: rebuild source with the wider kind list.
CREATE TABLE source_v36 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'building')),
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
INSERT INTO source_v36 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v36 RENAME TO source;

CREATE TABLE building_footprint (
    row_id                 VARCHAR PRIMARY KEY,
    building_uid           VARCHAR NOT NULL CHECK (building_uid <> ''),  -- the publisher's id (Overture GERS id)
    county_fips            VARCHAR NOT NULL CHECK (length(county_fips) = 5),  -- county containing the centroid
    release                VARCHAR NOT NULL CHECK (release <> ''),  -- publisher release read
    feature_version        INTEGER,                -- the publisher's version of this feature
    datasets               VARCHAR[] NOT NULL,     -- datasets the footprint comes from, as named by the publisher
    centroid_lon           DOUBLE NOT NULL CHECK (centroid_lon BETWEEN -180 AND 180),
    centroid_lat           DOUBLE NOT NULL CHECK (centroid_lat BETWEEN -90 AND 90),
    footprint_m2           DOUBLE NOT NULL CHECK (footprint_m2 >= 0),
    height_m               DOUBLE CHECK (height_m IS NULL OR height_m >= 0),
    height_dataset         VARCHAR,                -- dataset the height comes from, when the publisher names one
    num_floors             INTEGER CHECK (num_floors IS NULL OR num_floors >= 0),
    num_floors_underground INTEGER CHECK (num_floors_underground IS NULL OR num_floors_underground >= 0),
    is_underground         BOOLEAN,
    subtype                VARCHAR,                -- as given (residential, commercial, outbuilding...)
    class                  VARCHAR,                -- as given (house, garage, church...)
    -- provenance (required on every fact table; checked by quality.gates)
    source_record_id       VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id              VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction           VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key             VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri             VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at           TIMESTAMPTZ NOT NULL,
    content_sha256         VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    fact_hash              VARCHAR,
    -- transaction time
    ingested_at            TIMESTAMPTZ NOT NULL,
    superseded_at          TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
