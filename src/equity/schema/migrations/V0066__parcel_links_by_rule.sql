-- Two more ways a document is tied to a parcel, both worked out by a rule and never printed on
-- the record (equity.mortgage_links): same_day_deed, a mortgage takes the parcel of the one deed
-- recorded with it to its borrower; cited_document, a payoff or assignment takes the parcel of
-- the mortgage it cites.

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_parcel with the wider list.
CREATE TABLE instrument_parcel_v0066 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid    VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    parcel_uid        VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    method            VARCHAR NOT NULL CHECK (method IN ('book_page_xref', 'assessor_deed_ref', 'legal_desc_rule', 'index_parcel_id', 'manual',
                                                       'same_day_deed', 'cited_document')),
    evidence          JSON NOT NULL,
    -- provenance (required on every fact table; checked by quality.gates)
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    -- transaction time
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    fact_hash        VARCHAR,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
INSERT INTO instrument_parcel_v0066 BY NAME SELECT * FROM instrument_parcel;
DROP TABLE instrument_parcel;
ALTER TABLE instrument_parcel_v0066 RENAME TO instrument_parcel;
