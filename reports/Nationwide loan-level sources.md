# There is no CourtListener of mortgages, but HUD and the SEC publish two commercial slices

Checked live on 2026-12-15. **No free source aggregates recorded mortgages nationwide.** Single-family
loan data is either anonymous (HMDA, FHFA, the GSE performance files) or behind a login. What does
exist, free and in bulk, covers two slices of *commercial* real estate. Both name the property,
give a street address, and give the original amount, the origination date, the **maturity date**,
the rate and a current balance:

1. **HUD's FHA multifamily insured-mortgage files** (hud.gov, monthly Excel). There are **15,792
   active loans** (apartments, nursing homes and assisted living under Section 232, and 77
   hospitals) with $219.2bn in original amounts. A further **58,982 terminated loans** go back to
   the 1930s, each with a termination type: prepaid, matured, or assigned to HUD after a claim.
   A companion HUD file gives a street address for 15,790 of the 15,792 active loans. A third
   names the owner of record (normally the mortgagor, not proven by the file) for 4,200 of them.
2. **SEC EDGAR Form ABS-EE, Exhibit 102**, the asset-level XML that every SEC-registered
   commercial mortgage-backed security (CMBS) trust files each month. **392 CMBS-named trusts**
   filed in 2026 Q4 (to 2026-12-15). That works out to an estimated 17,000 to 18,000 live loans,
   each with the property name and address, appraised value, current balance, delinquency status,
   special servicing, modification and liquidation or loss. The exhibit does **not** name the
   borrower.

Two smaller federal sets add borrower names: **USDA Rural Development's Section 514/515 direct
loans** (12,372 rows, with entity borrower name, amount, rate and maturity) and its **Section 538
guaranteed loans** (1,561 rows, with borrower, lender, street address, amount and closing date).

Everything that would cover the rest is closed under the access rulings:

- **Logins or registration:** Fannie Mae's DUS Disclose, Freddie Mac's MLPD and its investor
  access tool (MSIA), Ginnie Mae's disclosure downloads, and FDIC loan-sale data rooms.
- **Bot wall:** Fannie Mae's capital-markets site serves a Cloudflare challenge.

The GSE files would not have helped much anyway: Freddie Mac's MLPD carries only state and metro,
not an address.

For a commercial debtor, the use is direct. Find the debtor's apartment, nursing home or CMBS-financed
building in the parcel graph, then read the senior loan's amount, balance and maturity from HUD or
EDGAR by street address. The FHA project number or the trust's loan id is the citation.

## Summary

Rows are as counted in the live files on 2026-12-15 unless marked.

| Rank | Source | Publisher | Rows | Borrower named? | Property street address? | Maturity? | Format, size | Cadence | Access | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | FHA multifamily insured mortgages, active + terminated (`FHA-BF90-RM-A/T.xlsx`) | HUD Housing, Multifamily Insurance Operations | 15,792 active; 58,982 terminated | No in this file; owner org for 4,200 active loans via the Section 8 file (rank 1b) | Not in this file (city, state, ZIP); yes via the address file (15,790 of 15,792 active) | **Yes**, plus rate, term, first payment, P&I, amortized UPB | xlsx, 2.7 MB + 9.8 MB | Monthly ("as of 2026-11-30", files dated 2026-12-02) | No login; hud.gov robots allows `/sites/` | **BUILDABLE** |
| 1a | Insured active multifamily FHA property addresses | HUD | 19,390 | No | **Yes** | n/a (join on FHA number) | xlsx, 2.1 MB | Monthly (as of 2026-12-01) | Same | **BUILDABLE** (join file) |
| 1b | MF properties with assistance and Section 8 contracts | HUD | 24,311 | **Owner organization name and address** (23,563 rows) | Yes | No (contracts, not loans) | xlsx, 11.2 MB | Monthly (as of 2026-12-01) | Same | **BUILDABLE** (owner names; drop individual contact fields) |
| 1c | FHA MF firm commitments and initial endorsements FY01 to FY26 Q4 | HUD Multifamily Production | 25,780 firm; 23,386 endorsements | No (lender at firm and at endorsement) | No (city, state) | No | xlsx, 9.5 MB | Quarterly (data run 2026-10-08) | Same | **BUILDABLE** (originating lender history) |
| 1d | Section 202 direct loans | HUD | 685 | **Owner Organization Name** | **Yes** | **Yes** | xlsx, 0.15 MB | Dated 2026-12-01 | Same | **BUILDABLE** (small) |
| 2 | EDGAR ABS-EE EX-102 asset data, CMBS | SEC (filed by each trust) | 392 CMBS-named trusts filing in 2026 Q4; about 45 live loans per trust in a 14-filing sample (estimate) | **No** (prospectus prose names "Borrower Sponsors" for the largest loans) | **Yes** (`propertyAddress`; blank on 17% of sampled live property rows) | **Yes**, plus balance, delinquency, modification, liquidation, loss, valuation | XML, 0.17 to 0.94 MB per trust per month | Monthly per trust | No login; robots allows `/Archives/edgar/data`; **User-Agent must be declared** | **BUILDABLE** (owner decides the User-Agent) |
| 3 | USDA RD Multi-Family Housing 514/515 program exit data + active projects | USDA Rural Development | 12,372 exit; 12,394 active | **Borrower Name** (entities; the 257 "Individual" rows are blank) | Exit file: city and ZIP; active-projects file: **yes** | **Yes** (`Natural Maturity`, `UPB Maturity`), plus rate and amount | xlsx, 3.5 MB + 2.8 MB | Exit 2026-09-30; active 2026-11-17 | No login; robots 404; "for public use" | **BUILDABLE** |
| 4 | USDA RD Section 538 guaranteed rural rental loans | USDA Rural Development | 1,561 | **Borrower_Name** and **Lender_Name** | **Yes** | No (closing date only) | xls, 0.97 MB | As of 2026-11-18 | Same | **BUILDABLE** |
| 5 | DC Housing Finance Agency portfolio | DC HFA (ArcGIS) | 216 | Sponsor (`SPONSORED_BY`) | **Yes** | **Yes** (`MATURITY_DATE`), plus closing date and original balance | ArcGIS FeatureServer | Last edit 2024-06-12 | Anonymous ArcGIS | **BUILDABLE** (DC only, small) |
| 6 | CT DECD business assistance, brownfield and capital-project portfolios | Connecticut DECD (data.ct.gov) | 2,204; 311; 434 | **Company / applicant name** | **Yes** | No | Socrata | Updated 2026-01 | Socrata, no login | **BUILDABLE** (CT only; security interest not stated) |
| 7 | NY Local Development Corporation loans | NY Authorities Budget Office (data.ny.gov) | 13,929 (8 fiscal years, a loan repeats per year) | **Recipient name** | No (city, ZIP) | Loan length in years only | Socrata | Annual | Socrata, no login | **BUILDABLE**, low value (NY only, may be unsecured) |
| 8 | Fannie Mae DUS Disclose; Fannie multifamily loan performance data | Fannie Mae | n/a | n/a | n/a | n/a | Web app | n/a | Login required; Cloudflare challenge | **BLOCKED** |
| 9 | Freddie Mac MLPD; MSIA; K-deal documents | Freddie Mac | n/a | No | No (MLPD has state and metro only) | Yes (MLPD) | Registration form; per-CUSIP PDF lookup | n/a | Registration; non-commercial terms | **BLOCKED** (and not useful) |
| 10 | Ginnie Mae disclosure data downloads (multifamily included) | Ginnie Mae | n/a | n/a | n/a | n/a | Bulk files | n/a | Downloads redirect to a login on 401/403 | **BLOCKED** |
| 11 | FDIC failed-bank loan sales | FDIC and its sale advisors | n/a | Yes, inside data rooms | n/a | n/a | Data rooms | Per sale | Registration plus confidentiality agreement (search results, not fetched) | **BLOCKED** |
| 12 | CDFI Fund NMTC public data release | Treasury CDFI Fund | 21,202 notes; 8,439 projects | No (the lender, i.e. the CDE, is named; the borrower is not) | No (city, ZIP, tract) | No | xlsx, 2.5 MB | Yearly (FY2025 release, 2003 to 2023 data) | No login | **NOT USEFUL** |
| 13 | SSBCI transactions | Treasury | not counted | No | No (ZIP) | No | csv | Last modified 2017 (data.gov) | No login | **NOT USEFUL** |
| 14 | USAspending direct and guaranteed loans (USDA B&I, Community Facilities, RUS, 515 obligations) | Treasury | n/a | Yes (businesses) | Recipient address | No | API | Daily | Already loaded as `us.usaspending.recipients` (loans group) | **ALREADY LOADED** |

Ranking is by value to the question "which mortgages sit behind a commercial debtor's property",
then coverage, then effort.

## What the owner must decide

1. **SEC User-Agent.** SEC's fair-access page asks for a declared User-Agent of the form
   "Sample Company Name AdminContact@\<sample company domain\>.com" and allows at most 10
   requests a second. This session's generic browser-style User-Agent (`Mozilla/5.0 (research)`)
   got a 403 "Request Rate Threshold Exceeded" page on its first request. The project's existing
   User-Agent (`equity-records/0.1 (public records research; respects robots.txt)`, no contact
   address) got 200 on every one of about 55 file and page requests to www.sec.gov and
   data.sec.gov. The repo's other SEC adapters already
   use it (the `sec_edgar.py` docstring says sec.gov accepted it on 2026-11-25). Keeping it works
   today but does not meet SEC's stated format, and SEC can block it at any time. The alternative
   is a role or business contact address. No personal address was used here, and none should be
   put in the repo.
2. **Whether a disclosed loan may be netted against equity.** CLAUDE.md nets "recorded
   mortgages still open". A HUD-insured or CMBS loan is evidence that a mortgage exists, with a
   stated balance, but it is not a recorded instrument. Two options:
   - Net it, citing the FHA project number or the accession number and asset number.
   - Show it only as a flagged senior lien until a recorded mortgage is found on the parcel.
3. **Individual names in HUD's Section 8 owner file.** The file carries
   `owner_individual_first/middle/last/full_name`, phone, fax and email next to
   `owner_organization_name`. The recommendation is to load the organization name and its
   address only, and drop the individual and contact columns. The management-agent columns have
   the same shape.
4. **CMBS prospectus prose.** The 424B2 prospectus names "Borrower Sponsor(s)" for each of
   the largest loans, as text inside loan summary tables; one sampled prospectus was a 17.6 MB
   HTML file. The sponsors include people. Parsing that text is optional and fragile. The
   recommendation is to load the EX-102 XML only and link loans to owners through the
   property address.
5. **Non-mortgage state loans.** NY LDC loans, CT DECD loans and Maryland Commerce awards
   do not say whether they are secured. Decide whether such loans belong in the graph at all,
   as distinct from a lien.

## 1. HUD FHA multifamily insured mortgages (BUILDABLE)

**URL:** [Insured Multifamily Mortgages page](https://www.hud.gov/hud-partners/multifamily-fhasl-active).
It links:

- the active file, `https://www.hud.gov/sites/default/files/Housing/documents/FHA-BF90-RM-A.xlsx`;
- the terminated file, `.../FHA-BF90-RM-T.xlsx`;
- the Section of the Act code list, `https://www.hud.gov/sites/documents/soa_list.xlsx` (1,017
  rows).

**Publisher:** HUD Office of Housing. The page says the files "are updated once per month after
month-end closing activities" and that the data "is extracted from the FHA Subsidiary
Ledger-Revenue Management database". The current files say "Current as of November 30, 2026"
(HTTP Last-Modified 2026-12-02).

**Format and size:** one sheet each. Row 1 is the file id and row count (`FHA_BF90_RM_A`,
`15792`) and row 2 is the header. Active 2,687,067 bytes; terminated 9,838,201 bytes.

**Fields, read live, active file (27):** `HUD PROJECT NUMBER`, `PROPERTY NAME`, `PROPERTY CITY`,
`PROPERTY STATE`, `PROPERTY ZIP`, `UNITS`, `INITIAL ENDORSEMENT DATE`, `FINAL ENDORSEMENT DATE`,
`ORIGINAL MORTGAGE AMOUNT`, `FIRST PAYMENT DATE`, `MATURITY DATE`, `TERM IN MONTHS`,
`INTEREST RATE`, `CURRENT PRINCIPAL AND INTEREST`, `AMORITIZED PRINCIPAL BALANCE` (sic), `HOLDER
NAME`, `HOLDER CITY`, `HOLDER STATE`, `SERVICER NAME`, `SERVICER CITY`, `SERVICER STATE`, `SECTION
OF ACT CODE`, `SOA CATEGORY/SUB CATEGORY`, `TE` (tax-exempt bonds), `TC` (LIHTC), `BUSINESS_TYPE`,
`SA_TYPE_CODE`.

**Terminated file (30):** the same loan fields, without `CURRENT PRINCIPAL AND INTEREST` and the
balance, plus `TERM_TYPE`, `TERMINATION TYPE DESCRIPTION`, `TYPE (Claim/Non Claim)`,
`TERM_DATE` and `Status`.

HUD's balance caveat, quoted from the page: "UPB is based on the current month's amortization
schedule in our system and is assumed to remain unchanged. Actual UBP may differ".

**Coverage, counted live:**

- **Active:** 15,792 loans in 53 states and territories. By `BUSINESS_TYPE`: 11,659
  `MF Residential`, 4,056 `MF Healthcare` (Section 232) and 77 `MF Hospitals` (Section 242).
  Original amounts total $219.2bn. Endorsed 1980s to 2026; 14,278 of the loans were endorsed in
  2010 or later. Maturities run from the 2020s to the 2070s. Most common states: TX 1,273, CA 1,016,
  OH 980, IL 811, MA 781, NY 702.
- **Terminated:** 58,982 loans endorsed 1930s to 2020s, with $274.4bn original.
- **Termination types:** Prepayment 41,995; Assignment (claim) 6,389; Maturity 3,171; Voluntary
  1,512; OMHAR re-engineering with partial claim 1,485; Acquired (claim) 1,250; Conveyance
  (claim) 658; and smaller codes. Terminations ran about 400 to 2,100 a year from 2015 to 2026.
  A claim-type termination is HUD's record that the insured loan defaulted, a fact worth keeping
  as printed.

**Borrower:** not in these files. **Property address:** city, state and ZIP only. Both gaps
are filled by the companion files below, joined on the 8-character FHA number.

Since HUD's 542(c) risk-sharing program is in the SOA list, state housing finance agency loans
that HUD co-insures appear here too.

### 1a. Property addresses (join file)

**URL:** `https://www.hud.gov/sites/default/files/Housing/documents/InsuredActiveMultifamilyFHAPropertyAddresses.xlsx`,
linked from [Multifamily Property / Contract / Rent datasets](https://www.hud.gov/hud-partners/multifamily-preservation).

**Size and coverage:** 2,116,998 bytes; 19,390 rows, as of 2026-12-01.

**Fields (13):** `property_name_text`, `address_line1_text`, `address_line2_text`,
`city_name_text`, `state_code`, `zip_code`, `property_id`, `fha_number`, `soa_code`,
`soa_numeric_name`, `soa_description_text`, `is_primary_fha_ind`, `is_insured_ind`.

**Join:** 15,790 of the 15,792 active FHA numbers matched on `fha_number`; 15,785 have a
non-blank street. Terminated loans have no address file, so they need a match on property name,
city and ZIP.

### 1b. Owners: MF properties with assistance and Section 8 contracts

**URL:** `https://www.hud.gov/sites/dfiles/Housing/documents/MF-Properties-with-Assistance-Sec8-Contracts1.xlsx`,
from [Multifamily Assistance & Section 8 Database](https://www.hud.gov/hud-partners/multifamily-assist-section8-database).

**Size and coverage:** 11,150,577 bytes, as of 2026-12-01; 24,311 properties. 23,563 rows
carry `owner_organization_name`. `owner_company_type` is Profit Motivated 11,925, Non-Profit
10,743 or Limited Dividend 910.

**Fields (74), read live:**

- property identity and street address;
- financing: `primary_financing_type`, `associated_financing_Number` (the FHA number for
  insured properties), the insured and 202 flags;
- owner: `ownership_effective_date`, `owner_participant_id`, `owner_company_type`,
  `owner_individual_*` names and title, `owner_organization_name`, `owner_address_line1/2`,
  `owner_city_name`, `owner_state_code`, `owner_zip_code`, owner phone, fax and email;
- the same set for the management agent.

**Join:** 4,200 of the 15,792 active insured loans join on `associated_financing_Number`. The
file covers assisted properties only, so market-rate FHA loans have no owner here.

**Privacy:** load the organization owner and its address; drop the individual name, phone, fax
and email columns (owner decision 3).

### 1c. Firm commitments and initial endorsements, FY2001 to FY2026 Q4

**URL:** `https://www.hud.gov/sites/default/files/Housing/documents/FHA-MF-Firm-Commitments-and-Endorsements-Database-FY01-FY26-Q4.xlsx`,
linked from [Multifamily Data](https://www.hud.gov/hud-partners/multifamily-data).

**Size and date:** 9,499,855 bytes; header text "Data run: 010/8/2026" (sic); source system PLUS.

**Sheets:**

- `Firm Commitments` (25,780 rows): `FHA Number`, `Project Name`, `Project City`, `Project
  State`, `Program Type`, `Program Category`, `Activity Description`, `Activity Group`,
  `Facility Type`, `Program Subcategory`, `Firm Activity`, `Lender Name for Firm Activity`,
  `Mortgage Amount`, `Total Units`, `Firm Activity Date`, `Fiscal Year at Firm Activity`,
  `MAP or TAP`, `LIHTC`, `Tax Exempt Bonds`, `Home`, `CDBG`, `Refi 202`, `IRP Decoupling`,
  `Hope VI`, `Current Status`.
- `Initial Endorsements` (23,386 rows): the same identity columns plus `Lender at Initial
  Endorsement`, `Mortgage at IE`, `Units at IE`, `Date of IE`, `Fiscal Year at IE`, `Mortgage
  at Firm`, `Firm Issued Date`, `Lender at Firm`, `Current Status`.
- `HFA FFB Usage`: a small pivot table.

**Use:** the originating lender per loan, which the BF90 files do not give (they give holder and
servicer).

### 1d. Section 202 direct loans

**URL:** `https://www.hud.gov/sites/default/files/Housing/documents/202directloans.xlsx`, from
[202 Direct Loans](https://www.hud.gov/hud-partners/multifamily-202-direct-loans).

**Size and coverage:** 148,449 bytes; 685 active loans, dated 2026-12-01, from HUD's Northridge
Loan Accounting System.

**Fields (28):** `Hub`, `Servicing Site`, `REMS Proerty ID` (sic), `Property Name`, `Project
Street Address 1`, `Project Street Address 2`, `Project City Address`, `Project State`, `Project
Zip Code`, `Project Zip Code Plus 4`, `Project Phone Number`, `Project Occupancy Date`, `Project
FHA Number`, `Project FHA Number Suffix`, `Mortgage Holder Name`, `Servicing Mortgagee Name`,
`Section Act Code`, `SOA Numeric Name`, `SOA Description`, `Project Number of Units`, `Project
Number of Assisted Units`, `Initial Endorsement Date`, `Final Endorsement Date`, `Loan Maturity
Date`, `Original Mortgage Amount`, `Original Interest Rate`, `Amortized Unpaid Principal
Balance`, `Owner Organization Name`.

This is the only HUD file with borrower, street address and maturity in one row. The borrowers
are non-profit sponsors of elderly and disabled housing, so it is of low value to a judgment
buyer.

### Also on the HUD pages (not needed)

- `activeportfoliopropdata.xlsx` (17.4 MB): 37,466 property rows with county and program
  flags, and a second sheet of 36,815 property-to-FHA-number links. No owner and no loan amounts.
- Contract renewal and rent files.
- Per-state "Maturing Subsidized Mortgages" PDFs, a subset of the BF90 data.

**Access and terms:**

- No login, cookie or challenge. Every hud.gov download in this session returned 200 to a
  generic User-Agent.
- hud.gov robots.txt disallows only Drupal paths (`/core/`, `/admin/`, `/search/`,
  `/user/...`), not `/sites/`.
- The data pages carry a disclaimer that the data "is being furnished for the convenience of
  interested parties" and "does not purport to be complete". There is no use restriction and
  no licence text. These are U.S. government works.
- Separately, huduser.gov (HUD's research site, a different host) serves an AWS WAF challenge
  (docs/sources/area-facts.md). None of the files here is on that host.

**Verdict: BUILDABLE.** Four HTTP GETs a month: the active, terminated, address and Section 8
files. Key the loan on `HUD PROJECT NUMBER`, cite it, and match the street address to parcels.

## 2. SEC EDGAR ABS-EE, Exhibit 102, CMBS asset-level data (BUILDABLE, User-Agent decision)

**What it is:** under Regulation AB II, every registered public ABS deal has filed an
asset-level XML exhibit (EX-102) with Form ABS-EE alongside each monthly 10-D since November
2016. Asset-level reporting started on 2016-11-23 ([SEC
notice](https://www.sec.gov/oit/announcement/regabii-asset-level-requirements-compliance.html)).
For CMBS the XML namespace is `http://www.sec.gov/edgar/document/absee/cmbs/assetdata`. The
schema is the EDGAR ABS XML Technical Specification, file `eis_ABS_CMBSAssetData.xsd` ([spec
index](https://www.sec.gov/info/edgar/specifications/absxml.htm); not read this session).

**Enumerating filings (tested live):**

- **Quarterly form index.** `https://www.sec.gov/Archives/edgar/full-index/YYYY/QTRn/form.gz`
  is 3.5 to 4.8 MB a quarter; filter form type `ABS-EE`. The `daily-index/` folder gives the
  same rows day by day.
- **Per-trust submissions.** `https://data.sec.gov/submissions/CIK##########.json` lists every
  ABS-EE accession. The oldest one is the pool at securitization, so a trust's first and latest
  EX-102 together cover every loan it ever held.
- **Filing folder.** `https://www.sec.gov/Archives/edgar/data/<cik>/<accession>/index.json`
  names the exhibit file, which varies (`exh_102.xml`, `ex102.xml`). The folder also holds
  EX-103 (free-text asset notes) and the 10-D.

**Counts.** ABS-EE filers by quarter, classified as CMBS by trust name. This is a heuristic, not
the XML namespace.

| Quarter | ABS-EE filings | Distinct filers | CMBS-named filers |
|---|---|---|---|
| 2017 Q4 | 420 | 133 | 64 |
| 2019 Q4 | 1,308 | 352 | 162 |
| 2021 Q4 | 1,749 | 471 | 218 |
| 2023 Q4 | 1,849 | 526 | 267 |
| 2025 Q4 | 2,395 | 661 | 350 |
| 2026 Q3 | 2,390 | 706 | 379 |
| 2026 Q4 (to 12-15) | 1,781 | 712 | 392 |

The union of CMBS-named filers across these quarters is 398, a lower bound on the trusts since
2017. The other filers are auto, lease and equipment trusts and a few depositors. No residential
mortgage trust filed ABS-EE in the sampled quarters.

**Sample:** 14 EX-102 files from September 2026, picked at random among the CMBS-named
filings, 0.17 to 0.94 MB each (mean 0.45 MB). They held 1,126 asset rows (a fifteenth file,
read first for the field list, held 35):

- **497 are stubs.** Each stub carries only `assetTypeNumber`, `assetNumber`, the reporting
  dates, a `property` block (usually name, address and city) and `assetAddedIndicator`. These
  are loans already gone from the pool.
- **629 are live loans** (about 45 per trust) with 983 property records. 17% of those property
  records have a blank `propertyAddress`. 55 live loans carry a `liquidationPrepaymentCode`.
  53 carry a `mostRecentSpecialServicerTransferDate`.
- **Payment status codes:** `0` 498; `B` 15; `3` 12; `A` 5; `5` 1; none 98.
- **Property types (`propertyTypeCode`):** retail `RT` 494, lodging `LO` 144, office `OF` 133,
  industrial `IN` 117, multifamily `MF` 111, self-storage `SS` 71, manufactured housing `MH` 66,
  mixed use `MU` 50, and others.

Taking about 45 live loans across 392 trusts gives an **estimated 17,000 to 18,000 live
loans**. That is an extrapolation from a sample, not a count.

**Size:**

- A full monthly pull for all trusts is roughly 180 MB of XML.
- Loading each trust's first and latest EX-102 is about 800 files, or about 0.4 GB.
- Every monthly file since 2017 would be on the order of 10 to 15 GB. That is an estimate, and
  not needed.

**Fields, read live:** 87 loan-level and 54 property-level element names seen in the sample.

Loan level: `assetTypeNumber`, `assetNumber`, `GroupID`, `reportingPeriodBeginningDate`,
`reportingPeriodEndDate`, `originatorName`, `originationDate`, `originalLoanAmount`,
`originalTermLoanNumber`, `maturityDate`, `originalAmortizationTermNumber`,
`originalInterestRatePercentage`, `interestRateSecuritizationPercentage`,
`interestAccrualMethodCode`, `originalInterestRateTypeCode`, `originalInterestOnlyTermNumber`,
`firstLoanPaymentDueDate`, `underwritingIndicator`, `lienPositionSecuritizationCode`,
`loanStructureCode`, `paymentTypeCode`, `periodicPrincipalAndInterestPaymentSecuritizationAmount`,
`scheduledPrincipalBalanceSecuritizationAmount`, `paymentFrequencyCode`,
`NumberPropertiesSecuritization`, `NumberProperties`, `graceDaysAllowedNumber`,
`interestOnlyIndicator`, `balloonIndicator`, `prepaymentPremiumIndicator`,
`negativeAmortizationIndicator`, `modifiedIndicator`, `armIndexRatePercentage`,
`armMarginNumber`, `lifetimeRateCapPercentage`, `lifetimeRateFloorPercentage`,
`periodicRateIncreaseLimitPercentage`, `periodicRateDecreaseLimitPercentage`,
`periodicPaymentAdjustmentMaximumAmount`, `periodicPaymentAdjustmentMaximumPercent`,
`indexLookbackDaysNumber`, `nextInterestRatePercentage`,
`maximumNegativeAmortizationAllowedAmount`, `maximumNegativeAmortizationAllowedPercentage`,
`negativeAmortizationDeferredInterestCapAmount`, `prepaymentLockOutEndDate`,
`yieldMaintenanceEndDate`, `prepaymentPremiumsEndDate`, `deferredInterestCumulativeAmount`,
`deferredInterestCollectedAmount`, `assetAddedIndicator`, `reportPeriodModificationIndicator`,
`reportPeriodBeginningScheduleLoanBalanceAmount`, `totalScheduledPrincipalInterestDueAmount`,
`reportPeriodInterestRatePercentage`, `servicerTrusteeFeeRatePercentage`,
`scheduledInterestAmount`, `scheduledPrincipalAmount`, `unscheduledPrincipalCollectedAmount`,
`otherPrincipalAdjustmentAmount`, `otherInterestAdjustmentAmount`,
`reportPeriodEndActualBalanceAmount`, `reportPeriodEndScheduledLoanBalanceAmount`,
`paidThroughDate`, `hyperAmortizingDate`, `servicingAdvanceMethodCode`,
`nonRecoverabilityIndicator`, `totalPrincipalInterestAdvancedOutstandingAmount`,
`totalTaxesInsuranceAdvancesOutstandingAmount`, `otherExpensesAdvancedOutstandingAmount`,
`paymentStatusLoanCode`, `primaryServicerName`, `mostRecentMasterServicerReturnDate`,
`assetSubjectDemandIndicator`, `repurchaseAmount`, `prepaymentPremiumYieldMaintenanceReceivedAmount`,
`liquidationPrepaymentCode`, `liquidationPrepaymentDate`, `realizedLossToTrustAmount`,
`lastModificationDate`, `modificationCode`, `postModificationInterestPercentage`,
`postModificationPaymentAmount`, `postModificationMaturityDate`,
`postModificationAmortizationPeriodAmount`, `mostRecentSpecialServicerTransferDate`,
`workoutStrategyCode`.

Property level (one block per property): `propertyName`, `propertyAddress`, `propertyCity`,
`propertyState`, `propertyZip`, `propertyCounty`, `propertyTypeCode`,
`netRentableSquareFeetNumber`, `netRentableSquareFeetSecuritizationNumber`,
`unitsBedsRoomsNumber`, `unitsBedsRoomsSecuritizationNumber`, `yearBuiltNumber`,
`yearLastRenovated`, `valuationSecuritizationAmount`, `valuationSourceSecuritizationCode`,
`valuationSecuritizationDate`, `mostRecentValuationAmount`, `mostRecentValuationDate`,
`mostRecentValuationSourceCode`, `physicalOccupancySecuritizationPercentage`,
`mostRecentPhysicalOccupancyPercentage`, `propertyStatusCode`, `defeasanceOptionStartDate`,
`DefeasedStatusCode`, `largestTenant`, `squareFeetLargestTenantNumber`,
`leaseExpirationLargestTenantDate`, `secondLargestTenant`, `squareFeetSecondLargestTenantNumber`,
`leaseExpirationSecondLargestTenantDate`, `thirdLargestTenant`,
`squareFeetThirdLargestTenantNumber`, `leaseExpirationThirdLargestTenantDate`,
`financialsSecuritizationDate`, `mostRecentFinancialsStartDate`, `mostRecentFinancialsEndDate`,
`revenueSecuritizationAmount`, `operatingExpensesSecuritizationAmount`,
`netOperatingIncomeSecuritizationAmount`, `netCashFlowFlowSecuritizationAmount`,
`netOperatingIncomeNetCashFlowSecuritizationCode`, `netOperatingIncomeNetCashFlowCode`,
`debtServiceCoverageNetOperatingIncomeSecuritizationPercentage`,
`debtServiceCoverageNetCashFlowSecuritizationPercentage`, `debtServiceCoverageSecuritizationCode`,
`mostRecentRevenueAmount`, `operatingExpensesAmount`, `mostRecentNetOperatingIncomeAmount`,
`mostRecentNetCashFlowAmount`, `mostRecentDebtServiceAmount`,
`mostRecentDebtServiceCoverageNetOperatingIncomePercentage`,
`mostRecentDebtServiceCoverageNetCashFlowpercentage`, `mostRecentDebtServiceCoverageCode`,
`mostRecentAnnualLeaseRolloverReviewDate`.

Code values (payment status, workout strategy, property status, liquidation code) are defined in
the SEC technical specification and Schedule AL. They were not decoded this session and should
be stored as printed.

**Borrower:** not in EX-102. The prospectus (424B2) names "Borrower Sponsor(s)" for each of the
largest loans in prose summary tables (see owner decision 4). **Property address:** present but
uneven; 17% of live property rows in the sample were blank.

**Data quirks:**

- `propertyZip` drops leading zeros, so it must be left-padded to five digits.
- Dates are `MM-DD-YYYY`.
- Rates are fractions, e.g. `.02792000`.
- A pari-passu loan split across trusts (`loanStructureCode` `PP`) appears in several trusts.
  Its `originalLoanAmount` may be only the note that trust holds; this was not verified.
  Deduplicate by property address and origination date before netting.

**Coverage limits:** only SEC-registered conduit and some single-asset deals. 144A
single-asset/single-borrower deals, Freddie Mac K-deals, Fannie DUS and bank-held loans are not
on EDGAR.

**Access:**

- **Robots and terms.** sec.gov robots.txt has `Allow: /Archives/edgar/data` and disallows
  `/cgi-bin` (so `browse-edgar` is out); `/Archives/edgar/full-index` is not disallowed.
  data.sec.gov robots.txt is 404 (no restrictions). efts.sec.gov (full-text search) returns 403
  for robots.txt; it was not used and is not needed.
- **Fair-access text**, quoted from [Accessing EDGAR
  data](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data):
  "Current max request rate: 10 requests/second", "Please declare your user agent in request
  headers", sample "User-Agent: Sample Company Name AdminContact@\<sample company domain\>.com",
  and "Anyone can access and download this information for free".
- **User-Agent results:** see owner decision 1.

**Verdict: BUILDABLE**, after the owner rules on the User-Agent. Per partition: one quarterly
`form.gz`, then per trust one `index.json` and one EX-102. Cite `accession:assetNumber`.

## 3. Fannie Mae DUS Disclose and multifamily loan performance (BLOCKED)

**DUS Disclose** (`https://mfdusdisclose.fanniemae.com/`) is a single-page app with no
robots.txt (404). Its routes `search`, `search/:portfolioId` and `transaction/:id` are guarded,
and the unauthorized page says "You must be logged in to access the requested page." The bundle
loads Auth0 and Google reCAPTCHA. Only the `home` and `resources/*` pages are open, and they
hold program documents, not loan files.

The **Multifamily Loan Performance Data** page on `capitalmarkets.fanniemae.com` answered with a
Cloudflare "Just a moment..." challenge (HTTP 403). A web search suggests the files are for
registered users and carry no address; the fields are UNVERIFIED.

**Verdict: BLOCKED** (login; bot wall).

## 4. Freddie Mac MLPD, MSIA and K-deal documents (BLOCKED; not useful anyway)

[Securities Performance & Lookup](https://mf.freddiemac.com/investors/performance-lookup):

- **MSIA** (Multifamily Securities Investor Access) is described as "a complimentary online
  tool". It is an account-based investor portal; its registration steps were not read
  (UNVERIFIED).
- **MLPD** opens through [a registration form](https://pages.infofreddiemac.com/MLPDRegForm)
  that requires first and last name, company, role and email. It says "Use of the dataset
  continues to be free for non-commercial, academic/research and for limited use."
- The [MLPD data dictionary](https://mf.freddiemac.com/docs/MLPD_data_dictionary.pdf), read
  live, has `lnno`, `quarter`, `mrtg_status`, `amt_upb_endg`, `liq_dte`, `dt_sold`, `dt_fund`,
  `dt_mty`, `rate_int`, `rate_ltv`, `rate_dcr`, `code_st` (state), `geographical_region` (metro),
  `Dealname`, `Securitized`, `Credit_loss`, the REO expense fields and others. There is **no
  property name or address and no borrower**.
- The **Security Lookup** is a per-CUSIP web form that returns offering-circular PDFs.
- The [K-deals page](https://mf.freddiemac.com/investors/k-deals) links only marketing PDFs, no
  loan tapes.
- mf.freddiemac.com robots.txt disallows only Drupal and search paths.

**Verdict: BLOCKED** (registration; non-commercial terms). Even if opened it would be **NOT
USEFUL** (no address).

## 5. Ginnie Mae disclosure data (BLOCKED)

The [download files page](https://www.ginniemae.gov/disclosure/disclosure-data/disclosure-data-download-files)
is a single-page app. Its bundle sends any file request that gets 401 or 403 to
`/disclosure/download-login`. robots.txt disallows `/disclosure/download-login`,
`/disclosure/create-account`, `/api/` and the other account paths, and sets `Crawl-delay: 1`. A
per-pool multifamily search tool exists, but it is not bulk. Field lists were not read
(UNVERIFIED).

**Verdict: BLOCKED** (login).

## 6. USDA Rural Development multifamily (BUILDABLE)

The [RD dataset site](https://www.sc.egov.usda.gov/data/MFH.html) says "RD is offering the
following datasets for public use". robots.txt is 404. data.gov metadata lists the older 515
dataset as CC0, a search-result statement that was not read live.

**Program exit data** (`files/MFH/USDA_RD_MFH_Program_Exit-2026-09-30.xlsx`, 3,482,072 bytes;
sheet `mfhd_property_nopii`; 12,372 rows). Fields: `Report Date`, `Borrower ID`, `Project ID`,
`Project Check Digit`, `Estimated Property Exit Date`, `State`, `Property Name`, `City`, `Zip
Code`, `Number of Total Units`, `Rental Type`, `Rural Housing/Labor Housing - Section of Housing
Act`, `Revitalization Indicator`, `Tax Credit Indicator`, `Management Name`, `Vacant Units`,
`Rental Assistance Units`, `Year Restrictive Clause Expires`, `Borrower Name`, `Borrower Type`,
`Borrower City State`, `FY of Loan Obligation`, `Interest Rate at Loan Closing %`, `Loan Amt`,
`Balloon Pmt Ind`, `Remaining Term Days`, `Orig Loan Term`, `Prepay Eligible`, `Prepay Eligible
Date Yr`, `Loan Payoff Year`, `Estimated Property Exit Year`, `Latitude`, `Longitude`, `Date of
Operation`, `Tax Credit Expires`, `Natural Maturity`, `UPB Maturity`, `Project Mfis Id Key`.

What the rows hold:

- **Programs:** 515 Rural Housing 11,924, 514 Off-Farm 325, 514 On-Farm 123; 53 states and
  territories; `Loan Amt` totals $8.59bn.
- **Borrower types:** Limited Partnership 8,467, Corporation 1,956, Other 640, Public Body
  544, General Partnership 277, Individual 257 (name blank, as the sheet name says) and others.
- **Natural maturity:** mostly in the 2030s and 2040s.

**Active projects** (`files/MFH_Section_515/ActiveProjects/USDA_RD_MFH_Active_Projects-2026-11-17.xlsx`,
2,817,404 bytes, 12,394 rows). It gives the street address (`Main_Address_Line1..3`, `City`,
`State_Abbreviation`, `Zip_Code`), `State_County_FIPS_Code`, `Latitude`, `Longitude`,
`Management_Name` and unit counts. It joins to the exit file on `#Borrower_ID` + `Project_ID` or
`Project_Mfis_Id_Key`. The page's "Transfer Info" link served a tenant-statistics sheet
(`mfhd_tenant_info_all_properties`, 12,393 rows) on 2026-12-15, so the transfer file was not seen.

**Section 538 guaranteed loans** (`files/MFH_Section_538/USDA_RD_MFHG_538_2026-11-18.xls`,
973,312 bytes, BIFF .xls, 1,561 rows, 49 states, $2.73bn, FY1995 to 2026). Fields: `Report
Date`, `FY Obligation Year`, `Lender_Name`, `Borrower_Name`, `Project Name`,
`Main_Address_Line1..3`, `City`, `State Abbreviation`, `Zip_Code`, `Date_Loan_Closing`,
`Loan_Amount`, `Tax_Credit_Indicator`, `Total_Development_Cost`, `Colonia_Tribal_Indicator`,
`EZ/EC_Indicator`, `Population_Obligation`, `Median_Household_Income_Obligation`,
`Project_Size`, five bedroom-count and five average-rent columns, `Construction_Type`,
`Latitude`, `Longitude`, `Loan_to_Cost`, `Project_Type`, `Loan Asst Type Cd`, `Loan Asst Type
Desc`, `Term Rsn Cd`, `Borr Gls Id Key`, `Prj Gls Id Key`, `Fcly Gls Id Key`, `Sect 515 Type
Cd`, `Sect 515 Type Desc`. There is no maturity date.

**Other USDA files:**

- **Single-family Section 502 files:** county and district aggregates from 2016, no names.
  NOT USEFUL.
- **Community Facilities:** a 2016 xls, superseded by USAspending.
- **ARRA / Non-ARRA obligation CSVs:** 2014 to 2016.
- **Business & Industry loans:** no RD list was found. B&I obligations reach USAspending, which
  is already loaded.

**Verdict: BUILDABLE**, three files. Borrower names are entities (limited partnerships and
corporations), which is exactly the commercial debtor type.

## 7. State housing-finance and economic-development lists (BUILDABLE, small)

No state publishes a bulk file of HFA mortgages with borrower, address and maturity outside DC.
CalHFA posts loan tables per bond indenture as PDFs (search result only; UNVERIFIED). Minnesota
Housing posts a PDF summary. HUD's 542(c) risk-sharing loans, which state HFAs originate, are
already in HUD's file (section 1).

These were read live:

| Source | URL | Rows | Fields that matter | Notes |
|---|---|---|---|---|
| DC Housing Finance Agency portfolio | [FeatureServer/0](https://services.arcgis.com/neT9SoYxizqTHZPH/arcgis/rest/services/Housing_Finance_Agency_Portfolio/FeatureServer/0) | 216 | `PROJECTS`, `ADDRESS_ORIGINAL`, `CITY`, `STATE`, `ZIPCODE`, `SPONSORED_BY`, `BONDHOLDER`, `LOAN_STATUS`, `LOAN_CLOSING_DATE`, `ORIGINAL_LOAN_BALANCE`, `MATURITY_DATE`, `MARID` (DC master address id), lat/long | Last edit 2024-06-12. The contact columns (`PROPERTY_MANAGER_CONTACT`, `SPONSOR_CONTACT`) should be dropped. The only state-level file with borrower, address, amount and maturity together |
| CT DECD Business Assistance portfolio | data.ct.gov `xnw3-nytd` | 2,204 | `company_name`, `company_address`, `municipality`, `zip_code`, `contract_execution_date`, `loan_amount`, `grant_amount`, `funding_source`, `statutory_reference` | No maturity; security not stated |
| CT DECD Brownfield portfolio | data.ct.gov `t2xi-dmhg` | 311 | `applicant`, `applicant_address`, `project_address`, `project_name`, `contract_execution_date`, `loan_amount`, `parcel_count` | Project address ties the loan to land |
| CT DECD Capital Projects portfolio | data.ct.gov `5jrt-794p` | 434 | `applicant`, `address`, `closing_date`, `grant_amount`, `total_assistance` (the catalog also lists `Loan Amount`) | Mostly grants |
| NY Local Development Corporation loans | data.ny.gov `vp83-gfyz` | 13,929 | `recipient_name`, `recipient_city`, `recipient_postal_code`, `date_loan_awarded`, `original_loan_amount`, `interest_rate`, `loan_length` (years), `amount_repaid`, `loan_purpose`, `loan_terms_completed` | 8 fiscal years, so one loan repeats each year; no street; often small business loans |
| NY IDA project data | data.ny.gov `9rtk-3fkw` | not counted | Per the catalog columns (not row-sampled): `Applicant Name`, `Applicant City`, `Applicant Postal Code`, `Project Name`, `Project Address`, `Bond/Note Amount`, `Mortgage Recording Tax Exemption Amount`, `Date IDA Took Title To Property` | An MRT exemption implies a recorded mortgage on the project; a lead, not the loan (UNVERIFIED beyond the column list) |
| Maryland Commerce consolidated finance tracker | opendata.maryland.gov `cf3i-xdgb` | 7,300 | `recipient`, `program_name_level_*`, `approved_amount`, `incentive_type`, `city`, `county`, `fiscal_year` | No address, no dates beyond the fiscal year |
| Oregon Land Acquisition revolving loans | data.oregon.gov `kj3t-mx9d` | 38 | `deal_name`, `developer_name`, `city`, `repaid_maturity_month_year` | Tiny |
| Montgomery County MD multifamily loans | data.montgomerycountymd.gov `n724-uy7d` | 1,015 | `sponsor`, `projectname`, unit counts | No amounts or dates; NOT USEFUL |

Socrata robots.txt on data.ny.gov, data.ct.gov and opendata.maryland.gov disallows only
`/browse` query variants and sets `Crawl-delay: 1`.

**Verdict:**

- **BUILDABLE**, small: DC HFA, the three CT DECD sets and NY LDC.
- **Lead only**: NY IDA.
- **NOT USEFUL**: the rest.

Each is one jurisdiction. Whether unsecured economic-development loans belong in the graph is
owner decision 5.

## 8. Other federal candidates

- **CDFI Fund NMTC public data release.**
  [Data releases](https://www.cdfifund.gov/documents/data-releases); the file
  `NMTC_Public_Data_Release_includes_FY2003_FY_2023_Data_Final_08062026.xlsx` is 2.45 MB. Sheet
  1 has 21,202 financial notes; sheet 2 has 8,439 projects. Columns read live: `Project ID`,
  `Name` (a report id, not a borrower), `Transaction ID`, `2020 Census Tract`, `Metro/Non-Metro`,
  `Origination Year`, `Community Development Entity (CDE) Name`, `QLICI Amount`, `City`, `State`,
  `Zip Code`, `Purpose of Investment`, `QALICB Type`, `Multi-Tract QLICI`. No borrower, no
  address, no maturity. **NOT USEFUL.**
- **Treasury SSBCI transactions.**
  `https://home.treasury.gov/system/files/256/SSBCI-Transactions-Dataset.csv`; header read with a
  3 KB range request. There is no borrower name: `unique_id`, `disbursement_date`,
  `loan_investment_amount`, `zip_code`, `naics_code`, `lender_name`, ... `optional_business_city`.
  Last modified in 2017 per data.gov. **NOT USEFUL.**
- **FDIC failed-bank loan sales.** Search results (not fetched) say loan-level and
  borrower-identifying data go only to bidders who register on the sale advisor's site and sign
  the FDIC confidentiality agreement ([loan sales](https://www.fdic.gov/resources/resolutions/asset-sales/loan-sales)).
  **BLOCKED.**
- **USAspending loans** (assistance types 07 and 08). These cover USDA B&I, Community
  Facilities, Rural Utilities and 515 obligations, and other direct and guaranteed loans, with
  recipient name, address and face value. They are **already loaded** by
  `us.usaspending.recipients` (loans group); individual recipients are redacted at the source.
  There is no maturity or collateral.
- **SBA 7(a), 504 and PPP:** already loaded (`us.sba.7a_504_loans`, `us.sba.ppp_loans`).
- **Not checked live:**
  - **EB-5 regional centers:** USCIS lists centers, not projects or loans.
  - **Farm Credit System:** no public loan-level file is known.
  - **HUD Section 108 loan guarantees:** the borrowers are municipalities.
  - **DOE Loan Programs Office:** a handful of project loans.

  None is expected to name a private borrower against a parcel in bulk (UNVERIFIED).
- **EDGAR residential (RMBS) ABS-EE:** no residential trust filed ABS-EE in the sampled
  quarters. Registered private-label RMBS has been essentially absent since 2016.

## How the buildable sets reach a commercial debtor

1. **HUD (sections 1 and 1a).** FHA number to street address, address to parcel (the existing
   address-normalizing and parcel-matching code), parcel to owner of record. The Section 8 file
   (1b) and the 202 file (1d) add the owner entity directly for some loans. That allows a name
   check against the parcel owner, and an A-grade address match where the owner's mailing
   address matches. A claim-type termination, or a `TERM_DATE` after the judgment date, is a
   dated fact for the timeline.
2. **EDGAR (section 2).** `propertyAddress`, city, state and ZIP to parcel. The loan gives
   current balance, maturity, delinquency, special servicing and, uniquely, an appraised value
   with its date and source code. Store the valuation as the filing prints it, not as a parcel
   value: it is the lender's appraisal, not the assessor's.
3. **USDA (sections 3 and 4).** Borrower name plus street address. These are the strongest
   name-plus-address pairs of the three, but the properties are small rural rentals.

None of these replaces the recorder: they cover FHA-insured multifamily, healthcare and
hospitals, public CMBS, and USDA rural rental. Bank portfolio loans, life-company loans, debt
funds, private-label single-asset CMBS and every single-family loan are still only in county
mortgage indexes.

## Method and limits

- **Date and identity.** Checked 2026-12-15 from one container through the session proxy.
  Non-SEC hosts were fetched with `User-Agent: Mozilla/5.0 (research)`, one request every 1.2
  to 3 seconds per host. SEC was fetched with the project's existing User-Agent for the reason
  given in owner decision 1. No personal name or email was sent anywhere.
- **Downloads.** Whole files were downloaded only when small (the largest was HUD's 17.4 MB
  property file). EDGAR: seven quarterly `form.gz` indexes, 15 EX-102 files and one prospectus
  (17.6 MB).
- **Unverified items:**
  - the EDGAR loan total (an extrapolation);
  - the CMBS code meanings;
  - the pari-passu amount semantics;
  - the Fannie, Freddie MSIA and Ginnie field lists;
  - FDIC data-room terms (search only);
  - NY IDA row contents;
  - CalHFA tables;
  - the USDA CC0 licence (data.gov metadata via search);
  - the EB-5, Farm Credit, Section 108 and DOE notes.
- **What was not done.** No adapter, config or other file in the repo was changed. Raw samples
  stayed in the session scratchpad and were not added to the repo.
