-- Explicit tables for what the claims buyer needs (Trey's answers, 2026-12-01). Facts stay
-- facts (loaded from sources, with provenance and two clocks); conclusions are derived rows
-- of a rule run (run_id) that cite their evidence. Nothing here decides a legal question:
-- statuses and flags are screening facts for review.

-- Which records a source covers, per county and record class, and for which years. A lien is
-- 'open' (no release found) only where releases were covered for its whole life; otherwise
-- its status is 'unknown'.
CREATE TABLE record_coverage (
    row_id           VARCHAR PRIMARY KEY,
    county_fips      VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    record_class     VARCHAR NOT NULL CHECK (record_class IN ('deed', 'mortgage', 'assignment', 'release', 'judgment', 'judgment_renewal', 'satisfaction', 'lis_pendens', 'tax_lien', 'federal_tax_lien', 'mechanics_lien', 'hoa_lien', 'ucc', 'court_docket', 'bankruptcy', 'probate', 'forced_sale', 'surplus', 'business_registry', 'parcel_owner')),
    covered_from     DATE,
    covered_to       DATE,
    complete         BOOLEAN NOT NULL,  -- every record of the class in [from, to] is loaded
    refreshed_on     DATE NOT NULL,
    note             VARCHAR,
    CHECK (covered_to IS NULL OR covered_from IS NULL OR covered_to >= covered_from),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- One judgment, every party who owes it. Totals count the judgment once.
CREATE TABLE judgment_obligor (
    row_id           VARCHAR PRIMARY KEY,
    judgment_uid     VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    party_id         VARCHAR NOT NULL CHECK (party_id <> ''),
    role             VARCHAR NOT NULL CHECK (role IN ('principal', 'guarantor', 'co_defendant', 'spouse', 'successor', 'other')),
    liability        VARCHAR NOT NULL CHECK (liability IN ('joint_and_several', 'several', 'partial', 'unknown')),
    liable_amount    DECIMAL(14,2) CHECK (liable_amount IS NULL OR liable_amount >= 0),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Every event that could make a judgment a lien, or keep or end it, by place: in the court
-- (venue 'court') and in each county's land records (venue 'land_records'), separately.
CREATE TABLE judgment_lien_filing (
    row_id           VARCHAR PRIMARY KEY,
    judgment_uid     VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    county_fips      VARCHAR NOT NULL CHECK (length(county_fips) = 5),
    venue            VARCHAR NOT NULL CHECK (venue IN ('court', 'land_records')),
    filing_kind      VARCHAR NOT NULL CHECK (filing_kind IN ('docketed', 'certified_copy', 'abstract', 'certificate', 'transcript', 'renewal', 'revival', 'foreign_registration', 'assignment', 'partial_satisfaction', 'satisfaction', 'release', 'vacated')),
    filed_on         DATE NOT NULL,
    instrument_uid   VARCHAR,
    index_reference  VARCHAR,  -- book/page or instrument number as indexed
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Events that may pause, extend or end a judgment's clocks, captured for review; which ones
-- toll, and for how long, is the state rule set's question.
CREATE TABLE clock_event (
    row_id           VARCHAR PRIMARY KEY,
    judgment_uid     VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    event            VARCHAR NOT NULL CHECK (event IN ('renewal_motion_filed', 'renewal_granted', 'revival_motion_filed', 'revived', 'bankruptcy_stay_began', 'bankruptcy_stay_ended', 'appeal_filed', 'appeal_decided', 'enforcement_stayed', 'stay_lifted', 'injunction', 'debtor_died', 'estate_opened', 'debtor_left_state', 'registered_other_state', 'registered_other_district')),
    event_date       DATE NOT NULL,
    related_case_uid VARCHAR,
    note             VARCHAR,
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Who holds a claim (a judgment, or a recorded lien instrument), from when, and how they got
-- it; the attorney of record is the usual way in.
CREATE TABLE claim_holder (
    row_id            VARCHAR PRIMARY KEY,
    claim_uid         VARCHAR NOT NULL CHECK (claim_uid <> ''),
    claim_kind        VARCHAR NOT NULL CHECK (claim_kind IN ('judgment', 'instrument')),
    holder_party_id   VARCHAR NOT NULL CHECK (holder_party_id <> ''),
    holder_type       VARCHAR NOT NULL CHECK (holder_type IN ('original_creditor', 'bank', 'debt_buyer', 'law_firm', 'business', 'individual', 'estate', 'trust', 'bankruptcy_trustee', 'receiver', 'government', 'unknown')),
    held_from         DATE,
    via               VARCHAR NOT NULL CHECK (via IN ('original', 'recorded_assignment', 'court_assignment', 'succession', 'merger', 'receivership', 'unknown')),
    via_uid           VARCHAR,  -- the assignment instrument or order
    attorney_party_id VARCHAR,
    source_record_id  VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id         VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction      VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key        VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri        VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at      TIMESTAMPTZ NOT NULL,
    content_sha256    VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at       TIMESTAMPTZ NOT NULL,
    superseded_at     TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash         VARCHAR
);

-- How a judgment was won and in what court, and whether it is commercial: facts that affect
-- price and risk, never filters.
CREATE TABLE judgment_detail (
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
    claim_class            VARCHAR NOT NULL CHECK (claim_class IN ('commercial', 'consumer', 'government', 'unknown')),
    claim_class_basis      VARCHAR,  -- the objective fact it was read from (party kinds, case type)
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

-- What a lien instrument says about its amount: whether the amount is actual, estimated or
-- unknown, and the clauses that let it secure more than its face.
CREATE TABLE instrument_terms (
    row_id                VARCHAR PRIMARY KEY,
    instrument_uid        VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    amount_basis          VARCHAR NOT NULL CHECK (amount_basis IN ('actual', 'estimated', 'unknown')),
    amount_method         VARCHAR,  -- how an estimate was worked out, with its inputs
    future_advance_clause BOOLEAN,
    open_end              BOOLEAN,
    interest_rate         DECIMAL(9,6) CHECK (interest_rate IS NULL OR interest_rate >= 0),
    source_record_id      VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id             VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction          VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key            VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri            VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at          TIMESTAMPTZ NOT NULL,
    content_sha256        VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at           TIMESTAMPTZ NOT NULL,
    superseded_at         TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash             VARCHAR
);

-- How each owner held title over an interval, as the deed states it. A share the deed does
-- not state is NULL with share_stated false, never an assumed equal split.
CREATE TABLE title_vesting (
    row_id           VARCHAR PRIMARY KEY,
    parcel_uid       VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    party_id         VARCHAR NOT NULL CHECK (party_id <> ''),
    tenancy_form     VARCHAR NOT NULL CHECK (tenancy_form IN ('sole', 'entireties', 'joint_survivorship', 'in_common', 'community', 'community_survivorship', 'life_estate', 'remainder', 'trust', 'company', 'estate', 'spouses', 'unknown')),
    share_pct        DECIMAL(7,4) CHECK (share_pct IS NULL OR (share_pct > 0 AND share_pct <= 100)),
    share_stated     BOOLEAN NOT NULL,
    vesting_raw      VARCHAR,
    valid_from       DATE NOT NULL,
    valid_to         DATE,
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Every value of a parcel from every source, as the source gives it, never adjusted.
CREATE TABLE value_estimate (
    row_id           VARCHAR PRIMARY KEY,
    parcel_uid       VARCHAR NOT NULL CHECK (parcel_uid <> ''),
    basis            VARCHAR NOT NULL CHECK (basis IN ('assessed', 'appraised', 'market_estimate', 'sale_price', 'broker_opinion')),
    provider         VARCHAR NOT NULL CHECK (provider <> ''),
    as_of            DATE NOT NULL,
    value            DECIMAL(14,2) NOT NULL CHECK (value >= 0),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Forced sales of every kind: the moment equity turns into cash and is paid in lien order.
CREATE TABLE forced_sale (
    row_id                 VARCHAR PRIMARY KEY,
    sale_uid               VARCHAR NOT NULL CHECK (sale_uid <> ''),
    sale_type              VARCHAR NOT NULL CHECK (sale_type IN ('tax_deed', 'tax_lien_certificate', 'sheriff_execution', 'mortgage_judicial', 'trustee_power_of_sale', 'hoa', 'bankruptcy_trustee', 'receiver', 'partition', 'estate', 'government_surplus', 'other')),
    parcel_uid             VARCHAR,
    case_uid               VARCHAR,
    foreclosed_uid         VARCHAR,  -- the lien instrument or judgment being enforced
    foreclosing_party_id   VARCHAR,
    status                 VARCHAR NOT NULL CHECK (status IN ('scheduled', 'postponed', 'held', 'cancelled', 'redeemed', 'confirmed', 'set_aside', 'unknown')),
    scheduled_on           DATE,
    held_on                DATE,
    opening_bid            DECIMAL(14,2) CHECK (opening_bid IS NULL OR opening_bid >= 0),
    opening_bid_basis      VARCHAR,  -- the debt, a statutory minimum, a court order, as stated
    winning_bid            DECIMAL(14,2) CHECK (winning_bid IS NULL OR winning_bid >= 0),
    credit_bid             BOOLEAN,
    buyer_party_id         VARCHAR,
    redemption_deadline    DATE,
    surplus_amount         DECIMAL(14,2) CHECK (surplus_amount IS NULL OR surplus_amount >= 0),
    surplus_holder         VARCHAR CHECK (surplus_holder IS NULL OR surplus_holder IN ('clerk', 'county', 'trustee', 'sheriff', 'court_registry', 'state', 'other')),
    surplus_status         VARCHAR CHECK (surplus_status IS NULL OR surplus_status IN ('held', 'claimed', 'paid', 'escheated', 'unknown')),
    surplus_claim_deadline DATE,
    deadline_basis         VARCHAR CHECK (deadline_basis IS NULL OR deadline_basis IN ('document', 'rule_set')),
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

CREATE TABLE surplus_claim (
    row_id             VARCHAR PRIMARY KEY,
    sale_uid           VARCHAR NOT NULL CHECK (sale_uid <> ''),
    claimant_party_id  VARCHAR NOT NULL CHECK (claimant_party_id <> ''),
    filed_on           DATE NOT NULL,
    amount_claimed     DECIMAL(14,2) CHECK (amount_claimed IS NULL OR amount_claimed >= 0),
    basis_uid          VARCHAR,  -- the lien or judgment the claim rests on
    result             VARCHAR NOT NULL CHECK (result IN ('pending', 'granted', 'denied', 'withdrawn', 'unknown')),
    paid_amount        DECIMAL(14,2) CHECK (paid_amount IS NULL OR paid_amount >= 0),
    paid_on            DATE,
    source_record_id   VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id          VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction       VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key         VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri         VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at       TIMESTAMPTZ NOT NULL,
    content_sha256     VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at        TIMESTAMPTZ NOT NULL,
    superseded_at      TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash          VARCHAR
);

-- A bankruptcy case's life as dated events (the bankruptcy table keeps the case summary).
CREATE TABLE bankruptcy_event (
    row_id           VARCHAR PRIMARY KEY,
    case_uid         VARCHAR NOT NULL CHECK (case_uid <> ''),
    event            VARCHAR NOT NULL CHECK (event IN ('petition', 'converted', 'stay_began', 'stay_relief', 'stay_ended', 'schedules_filed', 'claims_bar_date', 'trustee_sale_motion', 'abandonment', 'lien_avoided', 'discharged', 'dismissed', 'closed', 'reopened')),
    event_date       DATE NOT NULL,
    chapter_to       VARCHAR CHECK (chapter_to IS NULL OR chapter_to IN ('7', '9', '11', '12', '13', '15')),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at),
    fact_hash        VARCHAR
);

-- Derived: each lien's status as of a rule run, with the reason and evidence. Released liens
-- stay on file; 'unknown' means releases were not searched for the lien's whole life.
CREATE TABLE lien_status (
    row_id         VARCHAR PRIMARY KEY,
    run_id         VARCHAR NOT NULL CHECK (run_id <> ''),
    lien_uid       VARCHAR NOT NULL CHECK (lien_uid <> ''),
    lien_kind      VARCHAR NOT NULL CHECK (lien_kind IN ('instrument', 'judgment')),
    parcel_uid     VARCHAR,
    county_fips    VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    status         VARCHAR NOT NULL CHECK (status IN ('released', 'open', 'expired_not_released', 'unknown')),
    reason         VARCHAR NOT NULL CHECK (reason IN ('release_matched', 'no_release_found', 'past_time_limit', 'past_maturity', 'missed_renewal', 'releases_not_searched', 'rule_set_missing')),
    release_uid    VARCHAR,
    release_problem BOOLEAN NOT NULL,
    record_class   VARCHAR NOT NULL CHECK (record_class IN ('claim', 'lien_ahead', 'signal', 'pointer')),
    restricted     BOOLEAN NOT NULL,  -- child support, medical: title report only, never exported
    amount         DECIMAL(14,2) CHECK (amount IS NULL OR amount >= 0),
    amount_basis   VARCHAR NOT NULL CHECK (amount_basis IN ('actual', 'estimated', 'unknown')),
    as_of          DATE NOT NULL,
    citations      JSON NOT NULL CHECK (json_array_length(citations) >= 1)
);

-- Derived: a judgment's separate clocks (its own life, its lien in each county, execution).
CREATE TABLE judgment_clock (
    row_id        VARCHAR PRIMARY KEY,
    run_id        VARCHAR NOT NULL CHECK (run_id <> ''),
    judgment_uid  VARCHAR NOT NULL CHECK (judgment_uid <> ''),
    clock         VARCHAR NOT NULL CHECK (clock IN ('judgment_life', 'lien_life', 'execution')),
    county_fips   VARCHAR CHECK (county_fips IS NULL OR length(county_fips) = 5),
    started_on    DATE,
    deadline      DATE,
    status        VARCHAR NOT NULL CHECK (status IN ('current', 'approaching', 'looks_expired_check_tolling', 'rule_set_missing')),
    rule_ref      VARCHAR,  -- the state rule-set entry, with who approved it
    citations     JSON NOT NULL CHECK (json_array_length(citations) >= 1),
    CHECK (clock <> 'lien_life' OR county_fips IS NOT NULL)
);

-- Every match decision, by a rule or a person, at a level: confirmed (merged and totalled),
-- likely (shown and ranked, not merged), possible (name only: shown for review, never
-- counted). Append-only, so a decision is never reviewed twice and can be undone.
CREATE TABLE match_decision (
    decision_id   VARCHAR PRIMARY KEY,
    left_kind     VARCHAR NOT NULL CHECK (left_kind IN ('party', 'entity')),
    left_id       VARCHAR NOT NULL CHECK (left_id <> ''),
    right_kind    VARCHAR NOT NULL CHECK (right_kind IN ('party', 'entity', 'parcel', 'business')),
    right_id      VARCHAR NOT NULL CHECK (right_id <> ''),
    level         VARCHAR NOT NULL CHECK (level IN ('confirmed', 'likely', 'possible', 'rejected')),
    evidence      JSON NOT NULL,
    decided_by    VARCHAR NOT NULL CHECK (decided_by <> ''),  -- 'rule:<id>@<version>' or a person
    decided_at    TIMESTAMPTZ NOT NULL,
    reason        VARCHAR,
    superseded_at TIMESTAMPTZ
);

-- Derived: the screening flags that make a row a lead, each with its evidence.
CREATE TABLE flag (
    row_id       VARCHAR PRIMARY KEY,
    run_id       VARCHAR NOT NULL CHECK (run_id <> ''),
    subject_kind VARCHAR NOT NULL CHECK (subject_kind IN ('party', 'entity', 'parcel', 'instrument', 'judgment', 'case', 'sale', 'business')),
    subject_id   VARCHAR NOT NULL CHECK (subject_id <> ''),
    flag         VARCHAR NOT NULL CHECK (flag IN ('expired_not_released', 'release_problem', 'lien_survived_sale', 'renewal_deadline_approaching', 'looks_expired_check_tolling', 'judgment_not_recorded_where_owned', 'property_acquired_after_judgment', 'transfer_after_suit', 'transfer_to_insider', 'nominal_consideration', 'grantee_formed_recently', 'debtor_still_occupies', 'successor_company', 'entireties_one_spouse_debtor', 'survivorship_event', 'community_property', 'fractional_interest', 'life_estate', 'homestead_assumed', 'multiple_homes', 'surplus_unclaimed_junior', 'sale_upcoming_junior', 'paid_one_still_owes', 'bankruptcy_dismissed', 'discharged_lien_survives', 'federal_tax_lien', 'hoa_superpriority', 'stale_lis_pendens', 'default_service_issue', 'public_debtor', 'dissolved_holder', 'deceased_holder', 'failed_bank_holder', 'holder_in_bankruptcy', 'owner_unknown', 'owner_layers_disagree', 'index_document_mismatch', 'unmatched_instrument', 'restricted_record')),
    detail       JSON NOT NULL,
    citations    JSON NOT NULL CHECK (json_array_length(citations) >= 1)
);
