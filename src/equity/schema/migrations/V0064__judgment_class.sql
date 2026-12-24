-- What a recorded judgment is, as its own index entry prints it (docs/definitions.md,
-- judgment_lien_filing.judgment_class): a state money judgment, a federal one, a judgment
-- lien, a tax lien, another lien filed among the judgments, a criminal case's judgment
-- (fines, costs, restitution), or unclear when the entry does not say. NULL: no labelling rule covers the recorder yet
-- (config/judgment_classes.yaml).
--
-- DuckDB cannot add a column with a CHECK: rebuild the table (every other column and
-- constraint unchanged from V0025).
CREATE TABLE judgment_lien_filing_v64 (
    row_id           VARCHAR PRIMARY KEY,
    judgment_uid     VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    county_fips      VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    venue            VARCHAR NOT NULL CHECK (venue IN ('court', 'land_records')),
    filing_kind      VARCHAR NOT NULL CHECK (filing_kind IN ('docketed', 'certified_copy', 'abstract', 'certificate', 'transcript', 'renewal', 'revival', 'foreign_registration', 'assignment', 'partial_satisfaction', 'satisfaction', 'release', 'vacated')),
    filed_on         DATE NOT NULL,
    instrument_uid   VARCHAR,
    judgment_class   VARCHAR CHECK (judgment_class IS NULL OR judgment_class IN ('state_money_judgment', 'federal_money_judgment', 'judgment_lien', 'tax_lien', 'other_lien', 'criminal_case_judgment', 'unclear')),
    index_reference  VARCHAR,  -- book/page or instrument number as indexed
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);
INSERT INTO judgment_lien_filing_v64 (row_id, judgment_uid, county_fips, venue, filing_kind, filed_on, instrument_uid, index_reference, source_record_id, source_id, jurisdiction, record_key, source_uri, retrieved_at, content_sha256, ingested_at, superseded_at, fact_hash)
SELECT row_id, judgment_uid, county_fips, venue, filing_kind, filed_on, instrument_uid, index_reference, source_record_id, source_id, jurisdiction, record_key, source_uri, retrieved_at, content_sha256, ingested_at, superseded_at, fact_hash
FROM judgment_lien_filing;
DROP TABLE judgment_lien_filing;
ALTER TABLE judgment_lien_filing_v64 RENAME TO judgment_lien_filing;
