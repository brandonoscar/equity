# Purchase and return ledger: schema (audit H5)

Approved as drafted on 2026-12-09 and built: `src/equity/ledger/` (migration
`V0001__ledger.sql`, CSV import, `returns`). The answers taken as drafted: the categories
below; a contingency fee is a cost and recoveries are gross; `acquired_on` is the assignment's
signing date; a resale is status `resold` with a recovery row; CSV import (the column names
below are the header). The bid model's numbers are still the owner's to set (see "The bid
model"); nothing prices a bid yet.

    uv run python -m equity.ledger import acquisition acquisitions.csv
    uv run python -m equity.ledger returns

## Where it lives

The lake holds what public sources say, with provenance on every row. The ledger holds what
the business did: bids, purchases, money spent, money recovered. Keep it apart:
`data/private/ledger.duckdb` (git-ignored, like the rest of `data/`), with its own numbered
migrations under `src/equity/ledger/migrations/`. Rows are entered by hand or loaded from a CSV
the owner keeps. The run reads it only to show what is already owned or bid on, and never
writes to it.

Rows are never updated in place. A correction is a new row that points at the row it replaces
(`replaces_id`), so the history of what was entered stays.

## Tables

### bid
One row per offer made on a claim, won or not.

| column | type | note |
|---|---|---|
| bid_id | VARCHAR PK | |
| claim_uid | VARCHAR NOT NULL | `claims.claim_uid` (judgment or lien) |
| bid_on | DATE NOT NULL | |
| amount | DECIMAL(14,2) NOT NULL | what was offered |
| face_amount | DECIMAL(14,2) | the claim's balance as the seller states it |
| outcome | VARCHAR NOT NULL | `pending`, `won`, `lost`, `withdrawn` |
| run_id | VARCHAR | the derived run the bid was priced from |
| equity_est, equity_share_est, open_amount | DECIMAL(14,2) | the run's figures at bid time, copied so a later run cannot change them |
| notes | VARCHAR | |
| replaces_id | VARCHAR | |

### acquisition
One row per claim bought.

| column | type | note |
|---|---|---|
| acquisition_id | VARCHAR PK | |
| claim_uid | VARCHAR NOT NULL | |
| bid_id | VARCHAR | the winning bid, when there was one |
| acquired_on | DATE NOT NULL | the assignment's signing date |
| seller_name | VARCHAR NOT NULL | as on the assignment |
| price_paid | DECIMAL(14,2) NOT NULL | |
| face_amount | DECIMAL(14,2) | balance at purchase |
| assignment_recorded_on | DATE | when recorded or filed with the court |
| assignment_ref | VARCHAR | book/page, instrument number or docket entry |
| status | VARCHAR NOT NULL | `held`, `collecting`, `closed_paid`, `closed_partial`, `closed_written_off`, `resold` |
| closed_on | DATE | |
| replaces_id | VARCHAR | |

### cost
Money spent on an acquisition after buying it.

| column | type | note |
|---|---|---|
| cost_id | VARCHAR PK | |
| acquisition_id | VARCHAR NOT NULL | |
| spent_on | DATE NOT NULL | |
| category | VARCHAR NOT NULL | proposed: `recording_fee`, `court_filing_fee`, `service_of_process`, `sheriff_or_levy_fee`, `attorney_fee`, `title_report`, `document_copies`, `abstract_or_certificate`, `travel`, `other` |
| amount | DECIMAL(14,2) NOT NULL | |
| payee | VARCHAR | |
| replaces_id | VARCHAR | |

### recovery
Money received on an acquisition.

| column | type | note |
|---|---|---|
| recovery_id | VARCHAR PK | |
| acquisition_id | VARCHAR NOT NULL | |
| received_on | DATE NOT NULL | |
| amount | DECIMAL(14,2) NOT NULL | gross, before any contingency fee (that fee is a `cost`) |
| method | VARCHAR NOT NULL | proposed: `voluntary_payment`, `settlement`, `wage_garnishment`, `bank_levy`, `execution_sale`, `payoff_at_sale_or_refinance`, `surplus_claim`, `bankruptcy_distribution`, `estate_claim`, `other` |
| parcel_uid | VARCHAR | the parcel a sale, payoff or surplus came from |
| reference | VARCHAR | check number, docket entry, closing statement |
| replaces_id | VARCHAR | |

### returns (`python -m equity.ledger returns`)
Per acquisition: price paid, total cost, total recovered, net (recovered minus paid minus
cost), days held (to `closed_on`, or to today while open), and recovered as a share of face
amount. Only the rows not replaced by a later row count; a cost or recovery entered against an
acquisition that was later replaced counts toward the replacement.

## The bid model

The schema only records what a bid was priced from. The model itself (what share of
`equity_share_est`, or of face amount, to offer, and how lien position, age or a bankruptcy
flag change it) is a set of numbers for the owner to set in config, the same way search
thresholds are settings. Once the ledger has closed acquisitions, a saved search can compare
past bids with what they recovered, by method and state, to show how those numbers did.

## Questions for the owner

1. Are the cost and recovery categories right? What is missing?
2. Is an attorney's contingency fee recorded as a cost (as proposed), or should recoveries
   be entered net?
3. Is `acquired_on` the assignment's signing date or the day the money was paid?
4. Should resales of a claim be tracked (sale price, buyer) or is `resold` with a recovery row
   enough?
5. Which inputs should the bid model use, and in what order?
6. CSV import or hand entry? If CSV, the column names above become its header.
