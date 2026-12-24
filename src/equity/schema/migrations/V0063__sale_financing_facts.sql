-- Two more things a certificate of real estate value says about a sale, kept as instrument_fact
-- rows (docs/definitions.md, `instrument_fact.fact`), copied as given:
--   financing_type  how the purchase was paid for (Wisconsin: Financial institution -
--                   conventional, Obtained from seller, ...)
--   down_payment    dollars the certificate prints as the down payment; not price minus loan:
--                   many mortgaged sales print 0.00, which writes no row

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_fact with the wider fact list.
CREATE TABLE instrument_fact_v63 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description', 'sale_qualified', 'sale_validity', 'parcels_in_sale', 'multi_parcel_sale', 'outstanding_mortgage', 'related_party_sale', 'court_ordered_sale', 'sale_in_lieu_of_foreclosure', 'permit_status', 'work_class', 'square_feet', 'dwelling_units', 'units_added', 'units_removed', 'case_status', 'case_status_on', 'case_approved_on', 'hearing_on', 'zoning_from', 'zoning_requested', 'variance_type', 'lots_proposed', 'units_proposed', 'sale_mortgage', 'financing_type', 'down_payment')),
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

INSERT INTO instrument_fact_v63 SELECT * FROM instrument_fact;
DROP TABLE instrument_fact;
ALTER TABLE instrument_fact_v63 RENAME TO instrument_fact;
