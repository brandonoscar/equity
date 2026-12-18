-- What a land-use case says about itself, kept as instrument_fact rows (docs/definitions.md,
-- `instrument_fact.fact`). A land-use case (rezoning, site plan, subdivision plat, board of
-- adjustment variance) is an OTHER instrument on the parcel its source names. Each value is
-- copied as the source gives it, from the column source_field names:
--   case_status       the case's status (Approved, Denied, Withdrawn, Expired, In Review...)
--   case_status_on    the date the source gives for that status
--   case_approved_on  the date in the source's approval-date column
--   hearing_on        the hearing date the source prints
--   zoning_from       the zoning district the source gives as existing on the land
--   zoning_requested  the district the case requests or proposes (not the district adopted)
--   variance_type     the kind of variance requested (setback, height, parking...)
--   lots_proposed     lots the source says the plan proposes
--   units_proposed    dwelling units the source says the plan proposes

-- DuckDB cannot alter a CHECK constraint: rebuild instrument_fact with the wider fact list.
CREATE TABLE instrument_fact_v59 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description', 'sale_qualified', 'sale_validity', 'parcels_in_sale', 'multi_parcel_sale', 'outstanding_mortgage', 'related_party_sale', 'court_ordered_sale', 'sale_in_lieu_of_foreclosure', 'permit_status', 'work_class', 'square_feet', 'dwelling_units', 'units_added', 'units_removed', 'case_status', 'case_status_on', 'case_approved_on', 'hearing_on', 'zoning_from', 'zoning_requested', 'variance_type', 'lots_proposed', 'units_proposed')),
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

INSERT INTO instrument_fact_v59 SELECT * FROM instrument_fact;
DROP TABLE instrument_fact;
ALTER TABLE instrument_fact_v59 RENAME TO instrument_fact;
