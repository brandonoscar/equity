-- The purchase and return ledger (docs/ledger_schema_proposal.md, approved 2026-12-09): what
-- the business bid, bought, spent and recovered. Kept apart from the lake in
-- data/private/ledger.duckdb. Rows are never updated: a correction is a new row whose
-- replaces_id names the row it replaces, and only rows nothing replaces are current.

CREATE TABLE bid (
    bid_id          VARCHAR PRIMARY KEY CHECK (bid_id <> ''),
    claim_uid       VARCHAR NOT NULL CHECK (claim_uid <> ''),
    bid_on          DATE NOT NULL,
    amount          DECIMAL(14,2) NOT NULL CHECK (amount >= 0),
    face_amount     DECIMAL(14,2) CHECK (face_amount IS NULL OR face_amount >= 0),
    outcome         VARCHAR NOT NULL CHECK (outcome IN ('pending', 'won', 'lost', 'withdrawn')),
    run_id          VARCHAR,
    equity_est      DECIMAL(14,2),
    equity_share_est DECIMAL(14,2),
    open_amount     DECIMAL(14,2),
    notes           VARCHAR,
    replaces_id     VARCHAR REFERENCES bid (bid_id),
    entered_at      TIMESTAMPTZ NOT NULL
);

CREATE TABLE acquisition (
    acquisition_id  VARCHAR PRIMARY KEY CHECK (acquisition_id <> ''),
    claim_uid       VARCHAR NOT NULL CHECK (claim_uid <> ''),
    bid_id          VARCHAR REFERENCES bid (bid_id),
    acquired_on     DATE NOT NULL,                -- the assignment's signing date
    seller_name     VARCHAR NOT NULL CHECK (seller_name <> ''),
    price_paid      DECIMAL(14,2) NOT NULL CHECK (price_paid >= 0),
    face_amount     DECIMAL(14,2) CHECK (face_amount IS NULL OR face_amount >= 0),
    assignment_recorded_on DATE,
    assignment_ref  VARCHAR,
    status          VARCHAR NOT NULL CHECK (status IN ('held', 'collecting', 'closed_paid',
                        'closed_partial', 'closed_written_off', 'resold')),
    closed_on       DATE CHECK (closed_on IS NULL OR closed_on >= acquired_on),
    replaces_id     VARCHAR REFERENCES acquisition (acquisition_id),
    entered_at      TIMESTAMPTZ NOT NULL
);

CREATE TABLE cost (
    cost_id         VARCHAR PRIMARY KEY CHECK (cost_id <> ''),
    acquisition_id  VARCHAR NOT NULL REFERENCES acquisition (acquisition_id),
    spent_on        DATE NOT NULL,
    category        VARCHAR NOT NULL CHECK (category IN ('recording_fee', 'court_filing_fee',
                        'service_of_process', 'sheriff_or_levy_fee', 'attorney_fee',
                        'title_report', 'document_copies', 'abstract_or_certificate', 'travel',
                        'other')),
    amount          DECIMAL(14,2) NOT NULL CHECK (amount >= 0),
    payee           VARCHAR,
    replaces_id     VARCHAR REFERENCES cost (cost_id),
    entered_at      TIMESTAMPTZ NOT NULL
);

-- Gross amounts: a contingency fee taken from a recovery is a cost (attorney_fee).
CREATE TABLE recovery (
    recovery_id     VARCHAR PRIMARY KEY CHECK (recovery_id <> ''),
    acquisition_id  VARCHAR NOT NULL REFERENCES acquisition (acquisition_id),
    received_on     DATE NOT NULL,
    amount          DECIMAL(14,2) NOT NULL CHECK (amount >= 0),
    method          VARCHAR NOT NULL CHECK (method IN ('voluntary_payment', 'settlement',
                        'wage_garnishment', 'bank_levy', 'execution_sale',
                        'payoff_at_sale_or_refinance', 'surplus_claim',
                        'bankruptcy_distribution', 'estate_claim', 'other')),
    parcel_uid      VARCHAR,
    reference       VARCHAR,
    replaces_id     VARCHAR REFERENCES recovery (recovery_id),
    entered_at      TIMESTAMPTZ NOT NULL
);

CREATE VIEW current_bid AS
SELECT * FROM bid WHERE bid_id NOT IN (SELECT replaces_id FROM bid WHERE replaces_id IS NOT NULL);
CREATE VIEW current_acquisition AS
SELECT * FROM acquisition WHERE acquisition_id NOT IN (
    SELECT replaces_id FROM acquisition WHERE replaces_id IS NOT NULL);
CREATE VIEW current_cost AS
SELECT * FROM cost WHERE cost_id NOT IN (
    SELECT replaces_id FROM cost WHERE replaces_id IS NOT NULL);
CREATE VIEW current_recovery AS
SELECT * FROM recovery WHERE recovery_id NOT IN (
    SELECT replaces_id FROM recovery WHERE replaces_id IS NOT NULL);
