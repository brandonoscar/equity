# Federal multifamily loans: HUD FHA, HUD 202, USDA 514/515 and 538

Checked 2026-12-15. Cost: $0. No login, no key, no challenge. Research and the sources not built
(HUD's Section 8 owner file, SEC EDGAR CMBS, Fannie Mae, Freddie Mac, Ginnie Mae, state lists):
`reports/Nationwide loan-level sources.md`.

These files say which properties carry a HUD-insured, HUD direct or USDA Rural Development
multifamily loan, with its amount, dates (maturity included), rate and, for HUD, the current
amortized balance, holder and servicer. A loan here is **not a recorded instrument**: as with
the SBA loan files (`us.sba.7a_504_loans`, `us.sba.ppp_loans`), no `instrument` row is written.
The loan row stays in the raw record exactly as printed; the graph gets the project, the
property's street address and the named parties, so a later step can match the address to
parcels. Nothing is computed: no equity, no netting, no legal effect. Whether a disclosed
loan may be netted against equity is owner decision 2 in the report.

Adapter: `src/equity/adapters/federal/mf_loans.py`. Tests: `tests/adapters/test_mf_loans.py`.

## Sources

| Source | File (publisher) | Rows on 2026-12-15 | Key and joins |
|---|---|---|---|
| `us.hud.fha_mf_active_loans` | `FHA-BF90-RM-A.xlsx` (HUD Housing; "as of" month end, updated monthly) | 15,792 loans; maturity on all; street address on 15,785 | `HUD PROJECT NUMBER`; joined to `InsuredActiveMultifamilyFHAPropertyAddresses.xlsx` (19,274 rows) on `fha_number` |
| `us.hud.fha_mf_terminated_loans` | `FHA-BF90-RM-T.xlsx` (same) | 58,982 loans; maturity on all; street address on 546 (the address file covers insured properties) | same; one project number printed twice: numbered `~2` |
| `us.hud.sec202_direct_loans` | `202directloans.xlsx` (HUD, Northridge Loan Accounting System) | 559 rows; maturity on 557; street address on all | `Project FHA Number` + suffix; 10 rows repeat: numbered |
| `us.usda.mfh_514_515_loans` | `USDA_RD_MFH_Program_Exit-<date>.xlsx` (RD, 2026-09-30) | 12,372 loans; `Natural Maturity` and `UPB Maturity` on all; street address on 12,326 | `Borrower ID`-`Project ID`; joined to `USDA_RD_MFH_Active_Projects-<date>.xlsx` (12,394 rows, 2026-11-17) on `#Borrower_ID` + `Project_ID` for the street and county FIPS |
| `us.usda.mfh_538_loans` | `USDA_RD_MFHG_538_<date>.xls` (RD, BIFF, 2026-11-18) | 1,561 loans; no maturity in the file; street address on 1,544 | `Prj Gls Id Key`:`Fcly Gls Id Key`:`Date_Loan_Closing`:`Loan_Amount` (a project can have several loans) |

USDA file names carry their date: each fetch reads the latest one the dataset page links
(`sc.egov.usda.gov/data/MFH.html`, `MFH_section_515.html`). HUD's names are fixed. The HUD BF90
files print their id and row count above the header; a fetch fails if either does not match.
`config/refresh.yaml` rebuilds all five monthly; the hosted loader builds them
(`equity.lake.HOSTED_FEDERAL`). No match run reads them yet.

## Rows (existing tables only)

| Table | What |
|---|---|
| `source_record` | the loan row as printed (blank cells left out, cells trimmed, numbers in their shortest form, date cells as ISO dates) with the joined address or project rows: `{"loan": {...}, "addresses" \| "projects": [...]}`. Record types `hud_fha_mf_active_loan`, `hud_fha_mf_terminated_loan`, `hud_202_direct_loan`, `usda_mfh_514_515_loan`, `usda_mfh_538_loan` |
| `business` | the financed project. `sos_id` `HUD-FHA-<FHA number>` (both BF90 files, so a project's active and terminated loans meet), `HUD-202-<FHA number>`, `USDA-MFH-<Borrower ID>-<Project ID>`, `USDA-538-<key>`. `name` = the property (project) name as printed, or the key when it is blank (1,448 terminated rows); it is **not** the borrower. `principal_address_id` = the property's street address, else its city, state and ZIP. `status` / `status_date` = the terminated file's `TERMINATION TYPE DESCRIPTION` / `TERM_DATE` (Prepayment, Assignment, Maturity, Acquired, Conveyance, ...); no other file prints a status. `valid_from` = the initial endorsement date (HUD), the closing date (538) or the file's `Report Date` (514/515: the file dates no loan) |
| `party` + `business_role` | each name the file prints for the loan, role `other`: `BORROWER` (USDA), `OWNER` (202 `Owner Organization Name`), `HOLDER` and `SERVICER` (HUD; one party holding both gets one row titled `HOLDER, SERVICER`), `LENDER` (538). The holder and servicer are those of the file's date; HUD dates no transfer of a loan |
| `address` | normalized property and party addresses (party addresses are city and state only) |

`jurisdiction` is the county FIPS where the file gives one (USDA active projects), else the
state FIPS.

## Not loaded

- USDA borrowers of type `Individual` (257 rows): the "nopii" sheet leaves the name blank; the
  loan and the property are loaded without a person.
- Placeholder names (`No Data Available`, 9,406 terminated servicer cells).
- Management agents (USDA `Management Name` can be a person) and the 202 file's project phone.
- HUD's Section 8 owner file (individual owner names: owner decision 3 in the report) and the
  firm-commitment / endorsement database (originating lender; no address or maturity).

## Caveats as published

- HUD: "UPB is based on the current month's amortization schedule in our system and is
  assumed to remain unchanged. Actual UBP may differ". Holder and servicer names are cut at 30
  characters in the BF90 files and owner names at 50 in the 202 file, as printed.
- A claim-type termination (`TYPE (Claim/Non Claim)` = `CLAIM`: Assignment, Acquired,
  Conveyance, ...) is HUD's record that the insured loan went to claim; it is stored as printed,
  not as a finding of default.
- The report counted 685 rows in the 202 file and 19,390 in the address file on 2026-12-15;
  the files read later that day held 559 and 19,274.

## Access

hud.gov robots.txt disallows only Drupal paths (`/core/`, `/admin/`, `/search/`, `/user/...`),
not `/sites/`; the data pages disclaim completeness and set no use restriction.
sc.egov.usda.gov has no robots.txt (404) and says "RD is offering the following datasets for
public use". All are U.S. government works. The adapters use the project's `PoliteClient`
(robots.txt checked on each host, two seconds between requests, the project User-Agent).
