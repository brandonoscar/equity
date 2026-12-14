-- Four document types for records the recorder indexes already carry but that loaded as OTHER
-- (docs/definitions.md, 'Document types added in V0044'):
--   NOTICE_OF_DEFAULT    a recorded notice that a deed of trust, mortgage or land contract is in
--                        default (California and Nevada notice of default / breach and election
--                        to sell, Utah notice of default, Texas notice of default and
--                        cancellation of a contract for deed)
--   NOTICE_OF_SALE       a recorded or posted notice of a trustee's or substitute trustee's sale
--                        under a power of sale (notice of trustee's sale, notice of foreclosure
--                        sale)
--   ASSIGNMENT_OF_RENTS  an assignment of leases and/or rents given as security for a loan
--   EASEMENT             a grant of an easement or right of way (not its release, amendment or
--                        correction, which stay OTHER)
-- What a document is, as the index names it; nothing here says whether the default is real,
-- the sale went ahead or the easement burdens a given parcel.

-- DuckDB cannot alter a CHECK constraint: rebuild instrument with the wider doc_type list.
CREATE TABLE instrument_v44 (
    row_id           VARCHAR PRIMARY KEY,
    instrument_uid    VARCHAR NOT NULL CHECK (instrument_uid <> ''),
    instrument_number VARCHAR,
    book_type         VARCHAR,
    book              VARCHAR,
    page              VARCHAR,
    doc_type_raw      VARCHAR NOT NULL CHECK (doc_type_raw <> ''),
    doc_type          VARCHAR NOT NULL CHECK (doc_type IN ('DEED', 'DEED_OF_TRUST', 'MORTGAGE', 'ASSIGNMENT', 'MODIFICATION', 'EXTENSION', 'SUBORDINATION', 'RELEASE', 'PARTIAL_RELEASE', 'SUBSTITUTE_TRUSTEE', 'TRUSTEE_REPORT', 'JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION', 'LIS_PENDENS', 'MECHANICS_LIEN', 'HOA_LIEN', 'STATUTORY_LIEN', 'TAX_LIEN_STATE', 'TAX_LIEN_FEDERAL', 'FIXTURE_FILING', 'LAND_CONTRACT', 'LEASE', 'POWER_OF_ATTORNEY', 'COURT_ORDER', 'AFFIDAVIT', 'NOTICE_OF_DEFAULT', 'NOTICE_OF_SALE', 'ASSIGNMENT_OF_RENTS', 'EASEMENT', 'OTHER')),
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
INSERT INTO instrument_v44 SELECT * FROM instrument;
DROP TABLE instrument;
ALTER TABLE instrument_v44 RENAME TO instrument;
