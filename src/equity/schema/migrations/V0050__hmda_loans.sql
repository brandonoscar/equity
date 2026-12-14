-- Home Mortgage Disclosure Act loan records as the FFIEC HMDA Data Browser publishes them
-- (the public modified LAR, originated loans only), and candidate links from a recorded
-- mortgage to the HMDA loans that could be it (equity.hmda_candidates). docs/definitions.md
-- defines every column; docs/sources/hmda.md says where the rows come from and what is not
-- loaded.
--
-- Only loan terms are loaded. The applicant's ethnicity, race, sex, age, income, debt-to-
-- income ratio, credit score type, denial reasons, automated underwriting system and the
-- tract demographics are in the published file and are never loaded. The public file names
-- no borrower and no property: a link from a named mortgage to an HMDA loan is a candidate
-- that meets a written rule, never a fact about the borrower.

-- DuckDB cannot alter a CHECK constraint: rebuild source with one more kind.
--   loan_disclosure  publishers of loan-level disclosure data that name no borrower (HMDA)
CREATE TABLE source_v50 (
    source_id         VARCHAR PRIMARY KEY CHECK (source_id <> ''),
    kind              VARCHAR NOT NULL CHECK (kind IN (
                          'recorder', 'assessor', 'parcel_statewide', 'court', 'bankruptcy',
                          'sos', 'tax', 'fixture', 'zoning', 'flood', 'aircraft', 'vessel',
                          'government_sale', 'federal_loan', 'price_index', 'vital_record',
                          'building', 'area_statistics', 'boundary', 'environmental',
                          'designation', 'oil_gas_regulator', 'loan_disclosure')),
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
INSERT INTO source_v50 SELECT * FROM source;
DROP TABLE source;
ALTER TABLE source_v50 RENAME TO source;

-- One HMDA loan record (one row of the published file for one activity year and county).
--   loan_uid          activity_year ':' county_fips ':' the first 16 hex of the SHA-256 of the
--                     row's loaded columns as published, then ':' and its occurrence (1, 2, ...)
--                     when identical rows repeat
--   respondent_name   the institution's name for its LEI and year, from the Data Browser's
--                     filers list (NULL when the list does not name the LEI)
--   census_tract      the 11-digit tract as published; NULL when published as NA.
--                     tract_vintage: '2010' for activity years 2018-2021, '2020' from 2022
--   codes             loan_type, loan_purpose, lien_status and the other integer columns
--                     carry the publisher's code (1111 = exempt) exactly as published
--   loan_amount       the published value: the midpoint of the $10,000 interval holding the
--                     amount (floor(amount / 10,000) * 10,000 + 5,000)
--   numbers           interest_rate, rate_spread, loan_to_value_ratio, loan_term,
--                     intro_rate_period, prepayment_penalty_term and property_value as
--                     published; NULL where the file says NA or Exempt
--   total_units       as published ('1' to '4', '5-24', '25-49', '50-99', '100-149', '>149')
CREATE TABLE hmda_loan (
    row_id                          VARCHAR PRIMARY KEY,
    loan_uid                        VARCHAR NOT NULL CHECK (loan_uid <> ''),
    activity_year                   INTEGER NOT NULL CHECK (activity_year >= 2018),
    lei                             VARCHAR NOT NULL CHECK (lei <> ''),
    respondent_name                 VARCHAR,
    state                           VARCHAR NOT NULL CHECK (length(state) = 2),
    county_fips                     VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    census_tract                    VARCHAR CHECK (census_tract IS NULL
                                                   OR regexp_full_match(census_tract, '[0-9]{11}')),
    tract_vintage                   VARCHAR NOT NULL CHECK (tract_vintage IN ('2010', '2020')),
    action_taken                    INTEGER NOT NULL,
    purchaser_type                  INTEGER,
    loan_type                       INTEGER,
    loan_purpose                    INTEGER,
    lien_status                     INTEGER,
    reverse_mortgage                INTEGER,
    open_end_line_of_credit         INTEGER,
    business_or_commercial_purpose  INTEGER,
    hoepa_status                    INTEGER,
    negative_amortization           INTEGER,
    interest_only_payment           INTEGER,
    balloon_payment                 INTEGER,
    other_nonamortizing_features    INTEGER,
    construction_method             INTEGER,
    occupancy_type                  INTEGER,
    manufactured_home_secured_property_type  INTEGER,
    manufactured_home_land_property_interest INTEGER,
    derived_loan_product_type       VARCHAR,
    derived_dwelling_category       VARCHAR,
    loan_amount                     DOUBLE CHECK (loan_amount IS NULL OR loan_amount >= 0),
    interest_rate                   DOUBLE,
    rate_spread                     DOUBLE,
    loan_to_value_ratio             DOUBLE,
    loan_term                       INTEGER,
    intro_rate_period               INTEGER,
    prepayment_penalty_term         INTEGER,
    property_value                  DOUBLE,
    total_units                     VARCHAR,
    dataset                         VARCHAR NOT NULL CHECK (dataset <> ''),
    CHECK (tract_vintage = CASE WHEN activity_year <= 2021 THEN '2010' ELSE '2020' END),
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

-- Derived (rule hmda.loan_candidate, equity.hmda_candidates): for one recorded MORTGAGE or
-- DEED_OF_TRUST of the county, recorded or signed in a year whose HMDA records are loaded,
-- the HMDA loans that meet every test of the rule (same county, year, lender name key,
-- amount interval when the document states an amount, tract when a parcel of the document
-- has one). One row per (document, candidate loan) when there are 1 to 10 candidates; one
-- row with no loan when there are none or more than 10. candidates counts them either way.
-- tract_basis, the weakest test used over the years searched: 'tract' (a parcel of the
-- document lies in the loan's tract, of the loan's tract vintage), 'tract_2010_overlap' (the
-- loan's 2010 tract shares area with the parcel's 2020 tract in the Census relationship file),
-- 'county' (no tract of the needed vintage: county-level only). parcel_tracts lists the
-- document's parcel tracts as vintage:geoid.
CREATE TABLE mortgage_loan_candidate (
    row_id                VARCHAR PRIMARY KEY,
    rule_id               VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version          VARCHAR NOT NULL CHECK (rule_version <> ''),
    computed_on           DATE NOT NULL,
    instrument_uid        VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    instrument_source_id  VARCHAR NOT NULL CHECK (instrument_source_id <> ''),
    instrument_row_id     VARCHAR NOT NULL CHECK (instrument_row_id <> ''),
    county_fips           VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    doc_type              VARCHAR NOT NULL CHECK (doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')),
    recorded_on           DATE NOT NULL,
    executed_on           DATE,
    principal_amount      DECIMAL(14,2),
    lender_keys           VARCHAR NOT NULL CHECK (lender_keys <> ''),
    tract_basis           VARCHAR NOT NULL CHECK (tract_basis IN (
                              'tract', 'tract_2010_overlap', 'county')),
    parcel_tracts         VARCHAR,
    years_searched        VARCHAR NOT NULL CHECK (years_searched <> ''),
    candidates            INTEGER NOT NULL CHECK (candidates >= 0),
    loan_row_id           VARCHAR,
    loan_uid              VARCHAR,
    loan_source_id        VARCHAR,
    loan_candidate_of     INTEGER,
    activity_year         INTEGER,
    lei                   VARCHAR,
    respondent_name       VARCHAR,
    census_tract          VARCHAR,
    loan_amount           DOUBLE,
    loan_type             INTEGER,
    loan_purpose          INTEGER,
    lien_status           INTEGER,
    open_end_line_of_credit INTEGER,
    interest_rate         DOUBLE,
    rate_spread           DOUBLE,
    loan_term             INTEGER,
    intro_rate_period     INTEGER,
    balloon_payment       INTEGER,
    interest_only_payment INTEGER,
    occupancy_type        INTEGER,
    loan_to_value_ratio   DOUBLE,
    property_value        DOUBLE,
    CHECK ((loan_row_id IS NULL) = (candidates = 0 OR candidates > 10)),
    CHECK ((loan_row_id IS NULL) = (loan_uid IS NULL)),
    CHECK ((loan_row_id IS NULL) = (loan_candidate_of IS NULL))
);
