-- A source kind for environmental registries (EPA ECHO Exporter).
CREATE TABLE source_v35 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'environmental')),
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
INSERT INTO source_v35 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v35 RENAME TO source;

-- Sites EPA tracks under a program (audit H7, approved by the owner 2026-12-10): a facility
-- in an EPA civil judicial case, an ECHO-regulated facility, a Superfund site or a
-- brownfield property, at a street address. A run ties a site to a parcel only when its
-- street address is one parcel's property address (docs/epa_site_parcel_proposal.md).
-- A site row says EPA tracked the location under a program, nothing about liability or liens.
CREATE TABLE environmental_site (
    row_id           VARCHAR PRIMARY KEY,
    site_uid          VARCHAR NOT NULL CHECK (site_uid <> ''),
    program           VARCHAR NOT NULL CHECK (program IN ('judicial_case', 'echo', 'superfund_npl', 'superfund_other', 'brownfield')),
    registry_id       VARCHAR,
    program_id        VARCHAR,
    name              VARCHAR,
    address_id        VARCHAR,
    status            VARCHAR,
    status_on         DATE,
    lat               DOUBLE CHECK (lat IS NULL OR lat BETWEEN -90 AND 90),
    lon               DOUBLE CHECK (lon IS NULL OR lon BETWEEN -180 AND 180),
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
