-- Objective reshape (owner decision, 2026-12-01; docs/definitions.md): stored values are facts
-- and derived facts anyone would compute the same way; opinions (labels such as "transfer to
-- insider", "nominal", "approaching", "commercial", a lien "expired") move to saved searches.

-- judgment_detail: claim_class (commercial / consumer) is a search over party kinds and case
-- type, not a stored fact. DuckDB cannot drop a constrained column: rebuild.
CREATE TABLE judgment_detail_v26 (
    row_id                 VARCHAR PRIMARY KEY,
    judgment_uid           VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    entry_method           VARCHAR NOT NULL CHECK (entry_method IN ('default', 'consent', 'agreed', 'summary', 'trial', 'arbitration_award', 'confession', 'other', 'unknown')),
    court_level            VARCHAR NOT NULL CHECK (court_level IN ('small_claims', 'justice', 'municipal', 'county', 'district', 'circuit', 'superior', 'federal_district', 'federal_bankruptcy', 'administrative', 'other')),
    service_method         VARCHAR CHECK (service_method IS NULL OR service_method IN ('personal', 'substitute', 'mail', 'publication', 'posting', 'waiver', 'unknown')),
    served_on              DATE,
    defendant_appeared     BOOLEAN,
    defendant_represented  BOOLEAN,
    vacate_motion_on       DATE,
    vacate_result          VARCHAR CHECK (vacate_result IS NULL OR vacate_result IN ('granted', 'denied', 'pending', 'withdrawn')),
    appeal_filed_on        DATE,
    appeal_result          VARCHAR CHECK (appeal_result IS NULL OR appeal_result IN ('affirmed', 'reversed', 'modified', 'dismissed', 'pending')),
    source_record_id       VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id              VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction           VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key             VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri             VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at           TIMESTAMPTZ NOT NULL,
    content_sha256         VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at            TIMESTAMPTZ NOT NULL,
    superseded_at          TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash              VARCHAR
);
INSERT INTO judgment_detail_v26 SELECT row_id, judgment_uid, entry_method, court_level, service_method, served_on, defendant_appeared, defendant_represented, vacate_motion_on, vacate_result, appeal_filed_on, appeal_result, source_record_id, source_id, jurisdiction, record_key, source_uri, retrieved_at, content_sha256, ingested_at, superseded_at, fact_hash FROM judgment_detail;
DROP TABLE judgment_detail;
ALTER TABLE judgment_detail_v26 RENAME TO judgment_detail;

-- lien_status: statuses that only say what was found; legal form, creditor and what the debt
-- attaches to (config/debt_kinds.yaml attributes) replace the business class; the statutory
-- deadline is a date with its cited rule, never an "expired" label. Derived rows: rebuilt.
DROP TABLE lien_status;
CREATE TABLE lien_status (
    row_id            VARCHAR PRIMARY KEY,
    run_id            VARCHAR NOT NULL CHECK (run_id <> ''),
    lien_uid          VARCHAR NOT NULL CHECK (lien_uid <> ''),
    lien_kind         VARCHAR NOT NULL CHECK (lien_kind IN ('instrument', 'judgment')),
    parcel_uid        VARCHAR,
    county_fips       VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    status            VARCHAR NOT NULL CHECK (status IN ('release_matched', 'no_release_found', 'releases_not_loaded')),
    release_uid       VARCHAR,
    release_problem   BOOLEAN NOT NULL,
    legal_form        VARCHAR NOT NULL CHECK (legal_form IN ('court_judgment', 'administrative_finding', 'administrative_order', 'tax_warrant', 'recorded_lien', 'recorded_mortgage', 'municipal_charge', 'compiled_list', 'court_case', 'loan_record')),
    creditor          VARCHAR NOT NULL CHECK (creditor IN ('private', 'government', 'any')),
    attaches_to       VARCHAR NOT NULL CHECK (attaches_to IN ('person', 'property', 'both')),
    restricted        BOOLEAN NOT NULL,  -- privacy category (child support, medical)
    amount            DECIMAL(14,2) CHECK (amount IS NULL OR amount >= 0),
    amount_basis      VARCHAR NOT NULL CHECK (amount_basis IN ('actual', 'estimated', 'unknown')),
    statutory_deadline DATE,     -- under deadline_rule_ref; empty when no approved rule is loaded
    deadline_rule_ref VARCHAR,
    as_of             DATE NOT NULL,
    citations         JSON NOT NULL CHECK (json_array_length(citations) >= 1),
    CHECK (status = 'release_matched' OR release_uid IS NULL),
    CHECK ((statutory_deadline IS NULL) = (deadline_rule_ref IS NULL))
);

-- judgment_clock: the deadline and the days to it, with the rule cited; "approaching" and
-- "looks expired" are searches on days_to_deadline.
DROP TABLE judgment_clock;
CREATE TABLE judgment_clock (
    row_id           VARCHAR PRIMARY KEY,
    run_id           VARCHAR NOT NULL CHECK (run_id <> ''),
    judgment_uid     VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    clock            VARCHAR NOT NULL CHECK (clock IN ('judgment_life', 'lien_life', 'execution')),
    county_fips      VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    started_on       DATE,
    deadline         DATE,
    days_to_deadline INTEGER,  -- deadline minus as_of; negative when past
    as_of            DATE NOT NULL,
    rule_ref         VARCHAR,  -- the owner-approved state rule; empty when none is loaded
    citations        JSON NOT NULL CHECK (json_array_length(citations) >= 1),
    CHECK (clock <> 'lien_life' OR county_fips IS NOT NULL),
    CHECK ((deadline IS NULL) = (rule_ref IS NULL)),
    CHECK (deadline IS NULL OR days_to_deadline IS NOT NULL)
);

-- flag -> derived_fact: values (numbers, dates, yes/no, short text) instead of labels, each
-- defined in docs/definitions.md and cited to its rows.
DROP TABLE flag;
CREATE TABLE derived_fact (
    row_id       VARCHAR PRIMARY KEY,
    run_id       VARCHAR NOT NULL CHECK (run_id <> ''),
    rule_id      VARCHAR NOT NULL CHECK (rule_id <> ''),
    rule_version VARCHAR NOT NULL CHECK (rule_version <> ''),
    subject_kind VARCHAR NOT NULL CHECK (subject_kind IN ('party', 'entity', 'parcel', 'instrument', 'judgment', 'case', 'sale', 'business', 'claim_holder')),
    subject_id   VARCHAR NOT NULL CHECK (subject_id <> ''),
    related_kind VARCHAR CHECK (related_kind IS NULL OR related_kind IN ('party', 'entity', 'parcel', 'instrument', 'judgment', 'case', 'sale', 'business')),
    related_id   VARCHAR,
    fact         VARCHAR NOT NULL CHECK (fact IN ('deed_days_after_suit_filed', 'deed_days_after_judgment', 'deed_consideration', 'grantee_shares_mailing_address', 'grantee_shares_surname', 'grantor_holds_grantee_registry_role', 'grantee_company_age_days', 'grantor_still_mailing_address', 'lien_age_days', 'days_past_maturity', 'lien_recorded_during_debtor_ownership', 'deed_out_days_after_lien', 'release_after_deed_out', 'new_mortgage_after_deed_out', 'judgment_recorded_in_parcel_county', 'parcel_acquired_days_after_judgment_recorded', 'surplus_minus_junior_liens', 'junior_liens_without_surplus_claim', 'days_to_surplus_deadline', 'winning_bid_minus_debt', 'residential_parcels_owned', 'homestead_exemption_parcels', 'counties_with_parcels', 'counties_with_judgment_recorded', 'judgments_against', 'judgments_satisfied', 'days_since_last_satisfaction', 'co_owner_on_same_judgment', 'owner_sources_disagree', 'name_frequency_in_state', 'holder_registry_status', 'index_document_mismatch', 'instrument_unmatched')),
    value_num    DOUBLE,
    value_bool   BOOLEAN,
    value_date   DATE,
    value_text   VARCHAR,
    as_of        DATE NOT NULL,
    citations    JSON NOT NULL CHECK (json_array_length(citations) >= 1),
    CHECK ((related_kind IS NULL) = (related_id IS NULL)),
    CHECK ((value_num IS NOT NULL)::INT + (value_bool IS NOT NULL)::INT
           + (value_date IS NOT NULL)::INT + (value_text IS NOT NULL)::INT = 1)
);
