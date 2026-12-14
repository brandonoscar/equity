-- What a building permit, rental licence or short-term rental registration says about the work
-- or the units, kept as instrument_fact rows (docs/definitions.md, `instrument_fact.fact`).
-- Each value is copied as the source gives it, from the column source_field names:
--   permit_status   the permit's, licence's or registration's status (issued, finaled, expired...)
--   work_class      the source's class or type of work (new, alteration, roof, HVAC...)
--   square_feet     square feet the source gives for the work
--   dwelling_units  dwelling units the source gives for the permit or registration
--   units_added     dwelling units the source says the work adds
--   units_removed   dwelling units the source says the work removes

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_fact with the wider fact list.
CREATE TABLE instrument_fact_v46 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description', 'sale_qualified', 'sale_validity', 'parcels_in_sale', 'multi_parcel_sale', 'outstanding_mortgage', 'related_party_sale', 'court_ordered_sale', 'sale_in_lieu_of_foreclosure', 'permit_status', 'work_class', 'square_feet', 'dwelling_units', 'units_added', 'units_removed')),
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

INSERT INTO instrument_fact_v46 SELECT * FROM instrument_fact;
DROP TABLE instrument_fact;
ALTER TABLE instrument_fact_v46 RENAME TO instrument_fact;
