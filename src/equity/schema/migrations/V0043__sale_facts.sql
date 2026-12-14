-- What a sales file or transfer declaration says about a sale, kept as instrument_fact rows
-- (docs/definitions.md, `instrument_fact.fact`). Each value is copied as the source gives it;
-- no fact here says a sale was or was not at arm's length, only that the source said so:
--   sale_qualified               the source's own qualified / arm's-length / valid indicator
--   sale_validity                the source's sale validity or qualification code or text
--   parcels_in_sale              the number of parcels the source says the sale conveyed
--   multi_parcel_sale            the source's flag that the sale conveyed more than one parcel
--   outstanding_mortgage         dollars of mortgage the property stays subject to, as declared
--   related_party_sale           the declaration's related-party box (stored when checked)
--   court_ordered_sale           the declaration's court-ordered sale box (stored when checked)
--   sale_in_lieu_of_foreclosure  the declaration's in-lieu-of-foreclosure box (when checked)

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_fact with the wider fact list.
CREATE TABLE instrument_fact_v43 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description', 'sale_qualified', 'sale_validity', 'parcels_in_sale', 'multi_parcel_sale', 'outstanding_mortgage', 'related_party_sale', 'court_ordered_sale', 'sale_in_lieu_of_foreclosure')),
    value_num        DECIMAL(14,2),
    value_date       DATE,
    value_text       VARCHAR,
    source_field     VARCHAR NOT NULL CHECK (source_field <> ''),
    CHECK ((value_num IS NOT NULL)::INT + (value_date IS NOT NULL)::INT
           + (value_text IS NOT NULL)::INT = 1),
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
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

INSERT INTO instrument_fact_v43 SELECT * FROM instrument_fact;
DROP TABLE instrument_fact;
ALTER TABLE instrument_fact_v43 RENAME TO instrument_fact;
