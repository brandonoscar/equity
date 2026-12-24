-- One more thing a sales file says about a sale, kept as an instrument_fact row
-- (docs/definitions.md, `instrument_fact.fact`):
--   sale_mortgage  dollars of mortgage the source lists with the sale (Maryland SDAT keeps one
--                  per transfer), copied as given
-- It is not a MORTGAGE instrument: the source names no lender and no recorded mortgage, never
-- says one was paid, and leaves most counties' amounts at 0, so a sale without the fact says
-- nothing about a mortgage and an amount is not an open balance.

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_fact with the wider fact list.
CREATE TABLE instrument_fact_v62 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description', 'sale_qualified', 'sale_validity', 'parcels_in_sale', 'multi_parcel_sale', 'outstanding_mortgage', 'related_party_sale', 'court_ordered_sale', 'sale_in_lieu_of_foreclosure', 'permit_status', 'work_class', 'square_feet', 'dwelling_units', 'units_added', 'units_removed', 'case_status', 'case_status_on', 'case_approved_on', 'hearing_on', 'zoning_from', 'zoning_requested', 'variance_type', 'lots_proposed', 'units_proposed', 'sale_mortgage')),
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

INSERT INTO instrument_fact_v62 SELECT * FROM instrument_fact;
DROP TABLE instrument_fact;
ALTER TABLE instrument_fact_v62 RENAME TO instrument_fact;
