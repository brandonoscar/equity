-- Recorded documents an index dates only by year (docs/definitions.md, "Year-dated recorded
-- documents"). The Washington State Archives' land-records index names each document's
-- parties, type, year and legal description, but not its recording date or instrument number
-- (both are on the record page). instrument.recorded_on is a day, and a day made up for such a
-- document would be a guess, so these documents get tables of their own:
--   instrument_year        one row per document: the source's record id, the year it was
--                          recorded, its type and legal description
--   instrument_year_party  its parties, with the same roles as instrument_party
-- Nothing that reads instrument sees them; a query that wants them reads these tables and
-- treats recorded_year as a year, never as a date.

CREATE TABLE instrument_year (
    row_id            VARCHAR PRIMARY KEY,
    instrument_uid    VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    record_id         VARCHAR NOT NULL CHECK (record_id <> ''),
    recorded_year     SMALLINT NOT NULL CHECK (recorded_year BETWEEN 1800 AND 2200),
    doc_type_raw      VARCHAR NOT NULL CHECK (doc_type_raw <> ''),
    doc_type          VARCHAR NOT NULL CHECK (doc_type IN ('DEED', 'DEED_OF_TRUST', 'MORTGAGE', 'ASSIGNMENT', 'MODIFICATION', 'EXTENSION', 'SUBORDINATION', 'RELEASE', 'PARTIAL_RELEASE', 'SUBSTITUTE_TRUSTEE', 'TRUSTEE_REPORT', 'JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION', 'LIS_PENDENS', 'MECHANICS_LIEN', 'HOA_LIEN', 'STATUTORY_LIEN', 'TAX_LIEN_STATE', 'TAX_LIEN_FEDERAL', 'FIXTURE_FILING', 'LAND_CONTRACT', 'LEASE', 'POWER_OF_ATTORNEY', 'COURT_ORDER', 'AFFIDAVIT', 'NOTICE_OF_DEFAULT', 'NOTICE_OF_SALE', 'ASSIGNMENT_OF_RENTS', 'EASEMENT', 'TRANSFER_ON_DEATH_DEED', 'LIEN_RELEASE_BOND', 'HOMESTEAD_DECLARATION', 'AFFIDAVIT_OF_AFFIXATION', 'RESTRICTIVE_COVENANT', 'NOTICE_TO_PRESERVE_INTEREST', 'OTHER')),
    legal_desc_raw    VARCHAR,
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    fact_hash        VARCHAR,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);

CREATE TABLE instrument_year_party (
    row_id            VARCHAR PRIMARY KEY,
    instrument_uid    VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    party_id          VARCHAR NOT NULL CHECK (party_id <> ''),
    role              VARCHAR NOT NULL CHECK (role IN ('grantor', 'grantee', 'borrower', 'lender', 'trustee', 'beneficiary', 'creditor', 'debtor', 'assignor', 'assignee', 'owner', 'other')),
    seq               INTEGER NOT NULL CHECK (seq >= 1),
    source_record_id VARCHAR NOT NULL CHECK (source_record_id <> ''),
    source_id        VARCHAR NOT NULL CHECK (source_id <> ''),
    jurisdiction     VARCHAR NOT NULL CHECK (jurisdiction <> ''),
    record_key       VARCHAR NOT NULL CHECK (record_key <> ''),
    source_uri       VARCHAR NOT NULL CHECK (source_uri <> ''),
    retrieved_at     TIMESTAMPTZ NOT NULL,
    content_sha256   VARCHAR NOT NULL CHECK (length(content_sha256) = 64),
    ingested_at      TIMESTAMPTZ NOT NULL,
    superseded_at    TIMESTAMPTZ,
    fact_hash        VARCHAR,
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
