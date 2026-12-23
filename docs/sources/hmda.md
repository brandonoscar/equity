# HMDA loan records and candidate loan terms (`hmda_loan`, `mortgage_loan_candidate`, V0050)

Checked 2026-12-14. Cost: $0. No login, no key, no token. ffiec.cfpb.gov robots.txt:
`User-agent: * / Disallow:` (everything allowed); the CSV is served from files.ffiec.cfpb.gov
after a 301.

Recorded mortgages say who lent, when, and (in some counties) how much. They do not say the
interest rate, the term, the program (conventional, FHA, VA, USDA), whether it is an ARM or
the occupancy. Lenders report every loan they make under the Home Mortgage Disclosure Act, and
the FFIEC publishes those records with no borrower name and no property address. This source
loads the published loan terms; `equity.hmda_candidates` proposes which loaded HMDA loans could
be a given recorded mortgage. Every column is defined in `docs/definitions.md` ("HMDA loans").

## What is loaded, and what is not

| Loaded (`hmda_loan`) | Never loaded |
|---|---|
| activity year, LEI and the institution's name, state, county, census tract | applicant and co-applicant ethnicity, race, sex, age (every column) |
| action taken (originated only), purchaser type, loan type, purpose, lien status | income, debt-to-income ratio |
| reverse, open-end, business purpose, HOEPA status | credit score type |
| loan amount (published as the midpoint of its $10,000 interval), LTV, interest rate, rate spread, term, intro rate period, prepayment penalty term | denial reasons, automated underwriting system |
| negative amortization, interest only, balloon, other non-amortizing | tract population, minority share, income ratios and other tract demographics |
| property value, construction method, occupancy, units, manufactured home fields, the Data Browser's derived product type and dwelling category | total loan costs, points and fees, origination charges, discount points, lender credits, preapproval, submission and payable-to fields |

The excluded columns are dropped inside `fetch()`, before the content is stored: they never
reach the raw store, the lake or a fixture (`tests/test_hmda_candidates.py` checks this).

## Source

| source_id | Endpoint | Partition |
|---|---|---|
| `us.ffiec.hmda_lar` | `https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?years=YYYY&counties=CCCCC&actions_taken=1` and `/view/filers?years=YYYY&counties=CCCCC` (LEI to name) | one activity year and county; counties and years in `config/hmda.yaml` |

Counties: those whose recorder index names the lender (205 on 2026-12-22, listed in
`config/hmda.yaml`; 33 before). All US counties would be about 73 million loans and roughly
15 GB (measured on Utah County 2023: 17,074 loans, 3.3 MB, 13 s): not loaded, the owner's call. Years: 2018 (the first year of the
current record format, with interest rate and term) to 2025. Utah County 2023: 17,074
originations. Refreshed quarterly (`config/refresh.yaml`): a year's records are revised when
the snapshot is replaced by the one-year and three-year datasets.

Source kind `loan_disclosure` is added to `source.kind`.

## Candidate loan terms (`mortgage_loan_candidate`, rule `hmda.loan_candidate` v1)

    uv run python -m equity.hmda_candidates --county 49049

Run per county after the HMDA rows, the recorder and `equity.area_points` are loaded. A loan is
a candidate for a recorded MORTGAGE or DEED_OF_TRUST when it is in the same county, of the
signing year (or the recording year, or the year before for a January or February recording),
from a lender whose name key equals a lender or beneficiary party's, of the document's
$10,000 amount interval when the document states an amount, and in the tract of one of the
document's parcels when a parcel has one (2018-2021 loans use 2010 tracts: the parcel's
tiger2010 tract, or the Census 2020-to-2010 relationship file). The full rule is in the
module's docstring and `docs/definitions.md`.

What a candidate is not: a fact. The public file names no borrower, so even one candidate is a
loan that fits, not the loan. Use the terms as "a loan like this one", cite the HMDA row
(`loan_row_id`), and read the recorded document or the note before relying on a rate.

Known limits:
* MERS. Most mortgages since the late 1990s name Mortgage Electronic Registration Systems as
  mortgagee or beneficiary, as nominee. The originating lender is often a second party on the
  index (ACRIS, many TX and FL indexes) but not always; with MERS alone the document gets
  `candidates` 0.
* Name keys are exact after normalization: a recorder's truncated or misspelled lender name
  finds nothing (no candidate, never a wrong one by spelling).
* NYC, Ohio, DC, Maine, North Dakota and the Socrata parcel sources have no `parcel_geometry`,
  so no tract: their candidates are county-level (`tract_basis` = `county`) and there are
  more of them.
* Loans a lender bought (action taken 6) and non-originations are not loaded. Lenders below
  the HMDA reporting thresholds (small banks and credit unions) are not in the file at all.
* A refinance and a purchase loan by the same lender in the same tract, interval and year are
  both candidates: `candidates` and `loan_candidate_of` say how unique a link is.

Not in the search index yet: the table is a lake view (like `parcel_well_distance`), read with
the lake catalog or SQL over `data/lake/us.ffiec.hmda_lar/mortgage_loan_candidate/`.
