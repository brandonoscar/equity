-- Six document types for records the recorder indexes carry but that loaded as OTHER or
-- AFFIDAVIT (docs/definitions.md, 'Document types added in V0057'):
--   TRANSFER_ON_DEATH_DEED       a deed naming who takes the property on the owner's death
--                                (transfer on death deed, beneficiary deed); not its revocation
--   LIEN_RELEASE_BOND            a bond recorded to release property from a recorded lien, the
--                                claim then running against the bond (Texas bond to indemnify,
--                                mechanic's lien surety bond, bond to release a mechanic's lien)
--   HOMESTEAD_DECLARATION        an owner's recorded declaration, designation or notice of the
--                                property claimed as homestead
--   AFFIDAVIT_OF_AFFIXATION      an affidavit that a manufactured home is affixed to land and is
--                                to be treated as real property
--   RESTRICTIVE_COVENANT         a recorded covenant, restriction or declaration of covenants,
--                                conditions and restrictions on the use of land (not its
--                                release, amendment or correction)
--   NOTICE_TO_PRESERVE_INTEREST  a notice recorded under a marketable record title act to
--                                preserve an interest the act would otherwise extinguish (no
--                                loaded index prints one yet)
-- What a document is, as the index names it; nothing here says whether the death occurred, the
-- lien was bonded off, the homestead claim holds or the covenant binds a given parcel.

-- DuckDB cannot alter a CHECK constraint: rebuild instrument with the wider doc_type list.
CREATE TABLE instrument_v57 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid    VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    instrument_number VARCHAR,
    book_type         VARCHAR,
    book              VARCHAR,
    page              VARCHAR,
    doc_type_raw      VARCHAR NOT NULL CHECK (doc_type_raw <> ''),
    doc_type          VARCHAR NOT NULL CHECK (doc_type IN ('DEED', 'DEED_OF_TRUST', 'MORTGAGE', 'ASSIGNMENT', 'MODIFICATION', 'EXTENSION', 'SUBORDINATION', 'RELEASE', 'PARTIAL_RELEASE', 'SUBSTITUTE_TRUSTEE', 'TRUSTEE_REPORT', 'JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION', 'LIS_PENDENS', 'MECHANICS_LIEN', 'HOA_LIEN', 'STATUTORY_LIEN', 'TAX_LIEN_STATE', 'TAX_LIEN_FEDERAL', 'FIXTURE_FILING', 'LAND_CONTRACT', 'LEASE', 'POWER_OF_ATTORNEY', 'COURT_ORDER', 'AFFIDAVIT', 'NOTICE_OF_DEFAULT', 'NOTICE_OF_SALE', 'ASSIGNMENT_OF_RENTS', 'EASEMENT', 'TRANSFER_ON_DEATH_DEED', 'LIEN_RELEASE_BOND', 'HOMESTEAD_DECLARATION', 'AFFIDAVIT_OF_AFFIXATION', 'RESTRICTIVE_COVENANT', 'NOTICE_TO_PRESERVE_INTEREST', 'OTHER')),
    recorded_on       DATE NOT NULL,
    recorded_seq      BIGINT,
    executed_on       DATE,
    consideration     DECIMAL(14,2) CHECK (consideration IS NULL OR consideration >= 0),
    principal_amount  DECIMAL(14,2) CHECK (principal_amount IS NULL OR principal_amount >= 0),
    max_secured_amount DECIMAL(14,2) CHECK (max_secured_amount IS NULL OR max_secured_amount >= 0),
    maturity_date     DATE,
    amount_source     VARCHAR CHECK (amount_source IS NULL OR amount_source IN ('index', 'ocr', 'assessor', 'manual')),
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
    CHECK (instrument_number IS NOT NULL OR (book IS NOT NULL AND page IS NOT NULL)),
    CHECK (superseded_at IS NULL OR superseded_at >= ingested_at)
);
INSERT INTO instrument_v57 SELECT * FROM instrument;
DROP TABLE instrument;
ALTER TABLE instrument_v57 RENAME TO instrument;
