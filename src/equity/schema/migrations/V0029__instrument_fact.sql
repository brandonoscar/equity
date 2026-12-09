-- Published status facts about one instrument that have no column of their own: an
-- administrative judgment's hearing status and result, the penalty imposed, the amount paid,
-- the compliance status and the charge (NYC OATH). One row per instrument and fact, exactly one
-- typed value, with the usual provenance and transaction time. Nothing is inferred here: each
-- value is copied from the named source field.
CREATE TABLE instrument_fact (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid   VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    fact             VARCHAR NOT NULL CHECK (fact IN ('hearing_status', 'hearing_result', 'penalty_imposed', 'paid_amount', 'compliance_status', 'charge_description')),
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
