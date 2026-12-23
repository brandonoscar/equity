-- The bank, mortgage company or tax service a parcel's tax or assessment roll names
-- (docs/definitions.md, "Lender named on the tax roll"). Rolls carry it so the tax bill reaches
-- whoever pays it from a mortgage escrow account. It is not a recorded mortgage: the roll gives
-- no amount, date or borrower, so nothing here is netted against value.
--
-- listed_as     the value exactly as published (a name, or a code the publisher does not explain)
-- code_name     the name the state's own published code book gives the code in listed_as, when
--               there is one (New Jersey's Bank Billing Code Book); else empty
-- listing_kind  what kind of value it is, by the written rules of config/lender_listings.yaml
-- source_field  the publisher's column
-- tax_year      the roll year, when the source gives one
-- observed_on   the first date we saw this value; a change supersedes the row
CREATE TABLE parcel_lender_listing (
    row_id           VARCHAR PRIMARY KEY,
    parcel_uid       VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    listed_as        VARCHAR NOT NULL CHECK (listed_as <> ''),
    code_name        VARCHAR CHECK (code_name <> ''),
    listing_kind     VARCHAR NOT NULL CHECK (listing_kind IN ('tax_service', 'lender_name', 'code', 'none_stated', 'other_name')),
    source_field     VARCHAR NOT NULL CHECK (source_field <> ''),
    tax_year         INTEGER CHECK (tax_year IS NULL OR tax_year BETWEEN 1800 AND 2200),
    observed_on      DATE NOT NULL,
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
