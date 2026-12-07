# Opportunity category sources: free, automated, bulk or date-range

Checked 2026-12-07. Every URL below was fetched live from this session with a generic
user agent (`Mozilla/5.0 (compatible; records-research/1.0)`), no login, no API key, no
person's name or email in any request, and no records requests sent. Sample rows are shown
as field shapes with names and street addresses replaced by placeholders (`NAME`, `ADDR`).
Row counts come from the live service (Socrata `count(*)`, file line counts, or ATOM paging).

**Tags.** BUILDABLE = free, no login, no CAPTCHA, robots and terms allow scripted fetch, and the
rows carry a name, address or parcel key we can match. SEARCH-ONLY = an interactive lookup
only. PAID = fee or subscription. REQUEST = needs a records request, an emailed form or a CD.
BLOCKED = robots, terms, CAPTCHA or a login rule stops it (quote given).

**Not legal advice.** Where a statute, terms clause or use question comes up it is quoted and
flagged `LEGAL?` for the owner; nothing here decides it. Every source is for ranking recovery
on debts the business holds or may buy, never a consumer report (FCRA; see CLAUDE.md).

## What the repo already has (grep of `config/` and `src/equity/adapters`)

| Category | Already loaded |
|---|---|
| Patents / trademarks | `us.uspto.trademark_owners` (TRTDXFAP) and `us.uspto.patent_assignments` (PASDL) in `src/equity/adapters/federal/uspto.py`, **manual drop only** (docstring says ODP links hit an AWS WAF challenge). No trademark *assignments*. |
| Government receivables | `us.usaspending.recipients` (`federal/usaspending.py`, custom award download API). No FPDS, SAM, or state/city checkbooks. |
| Mineral / royalty | `tx.tarrant.mineral_interests` (Tarrant Tax Office roll). Nothing else. |
| Probate / death | Cook County ME lists in `death_records.py` (death signal only). No probate index. |
| Overpaid taxes | `ny.nyc.tax_commission_actions` (NYC `4nft-bihw`), `pa.philadelphia.appeals`. No refund lists, no Cook BOR. |
| Surplus / excess | `az.mohave.excess_proceeds`, `nv.washoe.excess_proceeds`, `ga.dekalb.excess_funds`, `ga.gwinnett.excess_funds` (+ surplus *land* lists). |
| Unclaimed property | CA SCO, Orange Co CA, MO, NJ, OH, OK (property + insurance), TX comptroller, Providence RI, College Station TX, Framingham MA, Raleigh NC, Madison WI. |
| Vacant / land bank | Detroit, Baltimore, Syracuse, St Paul, Chicago vacant-building judgments, DC vacant/blighted, Las Vegas abandoned registry; land banks Genesee, Cleveland, Lucas, Mahoning, Kansas City. |
| Bankruptcy | `us.courtlistener.bankruptcy_dockets`. No unclaimed-funds lists. |

---

## 1. Patents and trademarks

### 1a. USPTO Open Data Portal file route (fixes the manual-drop limit) — BUILDABLE (owner check)
- **URL pattern:** `https://data.uspto.gov/ui/datasets/products/files/<PRODUCT>/<file>` returns
  JSON `{"Location": "https://data.uspto.gov/files/<PRODUCT>/<file>?Expires=...&Signature=..."}`;
  GET that signed URL for the file. No WAF challenge, no key, no login (tested 2026-12-07).
  This is the same link form the uspto.gov research-dataset pages publish (e.g.
  `.../files/TRASECO/2013/tm_assignee.csv.zip` on the Trademark Assignment Dataset page).
- **Verified files:** `TRTDXFAP/apc261204.zip` (104,125 B), `PASDL/ad20261204.zip`
  (404,612 B), `TRTDXFAG/asb261204.zip` (119,115 B), `TRTDXFAG/asb261203.zip` (154,537 B).
  A missing file returns a signed URL that serves the 12,258-byte SPA HTML page, so a fetcher
  must check `Content-Type` (real files: `application/zip` or `application/octet-stream`).
- **Listing:** the product listing API (`api.uspto.gov/api/v1/datasets/products/...`) needs a
  key (403 `Missing Authentication Token`), so fetch by predictable daily names
  (`apcYYMMDD`, `adYYYYMMDD`, `asbYYMMDD`) over a date range.
- **robots:** `data.uspto.gov/robots.txt` serves the SPA HTML (no robots rules);
  `api.uspto.gov` 403; `bulkdata.uspto.gov` does not resolve (retired 2025-04-11).
- **Terms:** USPTO terms (`www.uspto.gov/terms-use-uspto-websites`): "Any activity or
  operation, whether generated automatically or manually, that results in or has the
  potential to result in denial or decrease of service for other customers may be denied
  access..." and "USPTO's online databases are not designed or intended to be a source for bulk
  downloads of USPTO data when accessed through the website's interfaces." The data.gov
  catalog entry for the ODP bulk datasets lists license CC0 1.0. `LEGAL?/owner check`: the
  files are USPTO's published bulk products, but the `/ui/` route is the portal's front-end
  path, not the documented keyed API. Polite single-file daily fetches are low load; the owner
  should confirm this route is acceptable before the adapter switches from manual drop.

### 1b. us.uspto.trademark_assignments (TRTDXFAG) — BUILDABLE (new; same route as 1a)
- **Contents:** daily Trademark Assignment XML (USPTO Trademark Assignments DTD v0.4): every
  recorded conveyance of a mark. `asb261204.xml`: 1,192,933 bytes, 357 `<assignment-entry>`.
  A weekend file is ~1.6 KB (empty). Annual backfile exists on the same product (1955–).
- **Fields (live sample, names/addresses replaced):**
  `<assignment>` reel-no 9447, frame-no 0371, last-update-date 20261204, date-recorded
  20260427, conveyance-text `ASSIGNS THE ENTIRE INTEREST`, correspondent NAME/ADDR;
  `<assignor>` NAME, execution-date, legal-entity-text `CORPORATION`, nationality;
  `<assignee>` NAME, address-1 ADDR, city, country-name, postcode, legal-entity-text,
  nationality; `<property>` serial-no, registration-no, tlt-mark-name.
- **Why:** shows trademark portfolios moving between debtors and new owners (assignee with
  an address), including security interests ("SECURITY INTEREST") and releases.
  `LEGAL?`: whether and how a judgment creditor reaches a trademark is a state-law question.
- **Coverage:** US, all registrations; ~250–400 entries per business day (~90k/yr).

### 1c. PatentsView — BLOCKED (moved)
- `patentsview.org/download/data-download-tables` now 301s to
  `data.uspto.gov/support/transition-guide/patentsview`; the old S3 bucket
  `s3.amazonaws.com/data.patentsview.org/...` returns 403. robots on patentsview.org:
  `User-agent: * Allow: /` but `User-agent: ClaudeBot Disallow: /` (and other AI crawlers).
  Use ODP (1a) instead.

## 2. Government receivables (payments owed or flowing to a debtor)

These are payment ledgers: they show which debtors are paid by a government (a levy or
garnishment target), not money still owed, except where a balance column is noted.
`LEGAL?` whether a payment stream can be levied, and against which government, is a legal
question for counsel.

### 2a. USAspending — already loaded (`us.usaspending.recipients`)
- Re-verified live: `POST api.usaspending.gov/api/v2/search/spending_by_award_count/` 200;
  OH, Oct–Nov 2026: contracts 1,244, grants 1,496, loans 5,494, direct payments 206,587.
  robots: `api.usaspending.gov/robots.txt` 404 (no rules). Nothing new to add.

### 2b. us.fpds.contract_actions (FPDS ATOM feed) — BUILDABLE but sunsetting
- **URL:** `https://www.fpds.gov/ezsearch/FEEDS/ATOM?FEEDNAME=PUBLIC&q=LAST_MOD_DATE:[2026/12/01,2026/12/02]&start=0`
  (10 entries per page). Live 200, `application/xml`; one day's modifications page to
  `start=7340` (~7,350 actions/day).
- **Fields (235 tags):** PIID, signedDate, effectiveDate, obligatedAmount,
  totalObligatedAmount, vendorName, vendorLegalOrganizationName, vendorLocation
  (streetAddress, city, state, ZIPCode, phoneNo), UEI, UEILegalBusinessName, ultimateParentUEI,
  stateOfIncorporation, placeOfPerformanceZIPCode, createdDate, lastModifiedDate.
- **robots:** `www.fpds.gov/robots.txt` 404. **Terms:** none found on the feed. GSA notices
  (FPDS newsroom; SAM.gov "Contract awards data and searching now SAM.gov", updated
  2026-03-18): ezSearch decommissioned 2026-02-24; the ATOM feed is to be replaced by the
  SAM.gov Contract Awards API "later in FY 2026" (one vendor says 2026-07-31, unverified). It
  still answered on 2026-12-07. Adds daily contract *modifications* with vendor address;
  mostly duplicates USAspending contracts, so build only if daily freshness matters.

### 2c. SAM.gov entity extracts / Entity API — BLOCKED (login rule)
- open.gsa.gov Entity API: "The SAM.gov Federal or non-Federal registered users must obtain
  the API Key" from the SAM.gov account page (one-time password); "Non-federal user with no
  Role in SAM.gov ... 10 requests/day." Unauthenticated calls to
  `api.sam.gov/data-services/v1/extracts` and `/entity-information/v4/entities` return 404.
  Free, but needs an account login, which this project excludes. sam.gov robots allows `/`
  apart from admin, search and user paths.

### 2d. State checkbooks on Socrata — BUILDABLE
All on Socrata: anonymous SODA `GET https://<domain>/resource/<id>.json?$limit=&$offset=&$order=:id`
(the repo's `adapters/socrata.py`). Socrata robots (same on every portal checked:
data.ct.gov, data.delaware.gov, data.cityofchicago.org, data.texas.gov):
`User-agent: * / Crawl-delay: 1`, disallows only `/browse?…`, `/catalog/…`, `/OData.svc/`,
`/api/odata/`, `/login`, `/tiles/`; `/resource/` and `/api/views/` are allowed.

| source_id | Domain / id | Rows | Updated | Payee fields | Amount / date | License (metadata) |
|---|---|---|---|---|---|---|
| ct.osc.open_expenditures | data.ct.gov `ajdm-rvz7` | 6,359,612 | 2026-12 | vendor, vendor_id, vendor_type | amount, payment_date, contract_number | Public Domain |
| de.dof.checkbook | data.delaware.gov `5s6n-7hpx` | 18,361,445 | 2026-12-06 | vendor (payroll rows have no vendor) | amount, check_date | Public Domain |
| vt.finance.vendor_payments | data.vermont.gov `786x-sbp3` | 2,621,872 | 2026-10 | vendor, vno, **city, state** | amt, qtrending (quarter) | ODbL |
| or.das.agency_expenditures | data.oregon.gov `y9g9-xsxs` | 758,789 | 2026-11 | vendor, vendor_st | expense, fiscal_year | Public Domain US Gov |
| md.comptroller.payments | opendata.maryland.gov `7syw-q4cy` | 414,273 | FY2008–FY2024 | vendor_name, **vendor_zip** | amount, date | Public Domain |
| mo.oa.state_expenditures_2025 | data.mo.gov `fzgp-ixr3` | 108,334 | FY2025 | vendor_name | payments_total | none stated |
| nj.treasury.agency_purchasing | data.nj.gov `ubnu-tqu7` | 660,425 | FY2026 | vendor_name | ytd_amt | none stated |
| ny.abo.procurement_state_authorities | data.ny.gov `ehig-g5x3` | 275,763 | 2025-12 | vendor_name, **vendor_address_1/2, city, state, postal_code** | contract_amount, amount_expended_to_date, **current_or_outstanding_balance**, award/end dates | none stated |
| ny.abo.procurement_local_authorities | data.ny.gov `8w5p-k45m` | 65,467 | 2025-12 | vendor name + full address | contract_amount, amount_expended_for_fiscal_year | none stated |

The NY Authorities Budget Office procurement reports are the closest to a *receivable*: each
contract row has the vendor's street address and the balance still outstanding.

### 2e. City and county checkbooks on Socrata — BUILDABLE

| source_id | Domain / id | Rows | Payee fields | Notes |
|---|---|---|---|---|
| il.chicago.payments | data.cityofchicago.org `s4vu-giwb` | 492,865 | vendor_name | amount, check_date, contract_number. Chicago data disclaimer: "the data provided at this site is being used at one's own risk." |
| il.cook.check_register | datacatalog.cookcountyil.gov `4h27-5s9x` | 445,937 | vendor_name, vendor_number | check_amount, check_date |
| oh.cincinnati.vendor_payments | data.cincinnati-oh.gov `qrj9-83t8` | 1,262,298 | vendor_name | amount, record_date |
| tx.dallas.vendor_payments | www.dallasopendata.com `x5ih-idh7` | 1,167,807 | vendor, vcode, **zip5** | includes claim payees under object "Judgements & Damages" (individuals; privacy) |
| ca.los_angeles.checkbook | controllerdata.lacity.org `pggv-e4fn` | 6,648,096 | vendor_name, vendor_id, **zip** | has a `settlement_judgment` column; CC BY 4.0 |
| tx.austin.echeckbook | datahub.austintexas.gov `8c6z-qnmj` | 2,155,761 | lgl_nm, vend_cust_cd | amount, chk_eft_iss_dt |
| md.montgomery.county_spending | data.montgomerycountymd.gov `vpf9-6irq` | 3,362,398 | vendor, vendor_id, **vendor_zip** | contract_num, payment_date |
| la.baton_rouge.open_checkbook | data.brla.gov `7qhq-wwsg` | 818,509 | vendor_name, **vendor_zip** | check_date, line_item_amount |
| ga.fulton.vendor_payments | data.fultoncountyga.gov `mxhc-krcg` | 235,432 | vendor_legal_name (vendor_code hashed), **city** | disb_date, amount; CC BY 4.0 |

Live sample shape (CT, names replaced): `{fiscal_year: 2027, department: …, vendor: NAME,
vendor_id: 00000NNNNN, payment_method: Automated Clearing House, payment_status:
Paid-Unreconciled, payment_date: 2026-10-03, amount: …}`.

### 2f. Non-Socrata state checkbooks — not buildable
- **Ohio Checkbook** (`checkbook.ohio.gov`): TLS handshake failed through the proxy ("unable
  to get local issuer certificate"); `www.checkbook.ohio.gov` 502. Unverified; recheck.
- **Texas Comptroller "Where the Money Goes"**: QlikView viewer at `bivisual.cpa.texas.gov`
  linked from `comptroller.texas.gov/transparency/spending/`; no file download found.
  robots on comptroller.texas.gov: `Disallow: /*/` with `Allow: /transparency/`. SEARCH-ONLY.
- **NY Open Book** (`www.openbooknewyork.com` robots 302) and **Checkbook NYC**
  (`www.checkbooknyc.com/robots.txt` 403): not verified; treat as unverified/BLOCKED until a
  browserless path is confirmed.

## 3. Mineral and royalty rights

### 3a. tx.fort_bend.mineral_roll — BUILDABLE
- **URL:** `https://www.fbcad.org/wp-content/uploads/2026/12/12-1_Website-MineralRoll.csv`
  (linked from `https://www.fbcad.org/certified-and-supplements-reports/`; also 2023–2026
  certified mineral rolls as XLSX). 200, 7,263,577 bytes, 14,982 data rows.
- **Fields (66):** tax year, PropertyNumber (`M-V<lease>-<owner>-<RI|OR|WI>`), OwnerQuickRefID,
  TaxingUnitList, PartyNameo (NAME), PartyAddress (ADDR), InterestTypeCode/Desc (`RI` Royalty
  Interest, `OR` Overriding Interest, working interest), PercentOwnership, fLeaseName,
  fOperator, fRRCNumber (Railroad Commission lease), fMineralValue, fTotMktValue,
  TxNROwner_MineralValue, TxNROwner_EstimatedTax, DOB/Email/Phone columns (blank in sample).
- **robots:** `Disallow: /wp-admin/` only. **Terms:** none posted on the page.
  `LEGAL?` Tex. Tax Code §22.27 makes renditions confidential; this is the appraisal roll the
  district publishes, but the owner should confirm redistribution limits. Contains royalty
  owners who are individuals: privacy rules apply.

### 3b. Other Texas CAD exports — checked, no minerals found
- Johnson CAD `2026-Preliminary-Data-06-16-26-1.zip` (44 MB, 12 `.tab` files, 110,739 NAL
  rows): only 43 rows mention mineral/royalty; minerals are not in the export.
- Nueces CAD `Certified-Public-Export-2026.zip` (PACS export, layout 8.0.33): not downloaded;
  PACS exports can carry `prop_type MN` rows. Unverified lead.
- TexasFile bulk mineral rolls (200 counties): PAID. Tarrant (TAD TXT rolls 2019–2022; Tax
  Office roll) already loaded.

### 3c. West Virginia severed minerals — REQUEST
- The WVGISTC `WV_Parcels` MapServer (already loaded as parcels) has layers 0, 1, 5, 11 only,
  no mineral layer. `FullLegalDescription LIKE '%MINERAL%'` counts 5,894 surface parcels
  (reservation language, not mineral accounts). Tax Dept "Oil and Gas Appraisals" page offers
  only valuation calculators (`OilAndGas.Calculation.Royalty.2025.xlsx`). mapwv.gov: mineral
  parcels "for select counties"; State Auditor directs mineral questions to the Property Tax
  Division's Mined Mineral GIS Section. tax.wv.gov robots 404.
  `LEGAL?` W. Va. Code §11-1C-14 makes information natural-resource owners give tax officials
  confidential. Digital Courthouse: PAID.

### 3d. Oklahoma Mineral Owners Escrow Account — PAID / SEARCH-ONLY
- OCC page: an "Escrow Account Owner Search" plus the MOEA database on CD for a $20 fee.
  HB 1371 (signed 2026-05-06) creates an Oklahoma Mineral Owner's Fund at the Treasurer; OK
  unclaimed property is already loaded.
- OK, ND and PA do not tax severed minerals ad valorem, so no county mineral rolls exist
  there; CO assessor rolls value producing interests under the operator. Nothing buildable
  found.

## 4. Inherited property / probate

### 4a. vt.courts.probate_calendars — BUILDABLE (forward window only)
- **URL:** `https://www.vtcourts.gov/courts/court-calendars/<code>_cal.htm`, one page per
  court; probate pages end in `p` (`anp` Addison, `bnp` Bennington, `cap` Caledonia, `cnp`
  Chittenden, `exp` Essex, ...; index at `https://www.vtcourts.gov/court-calendars`).
- **Contents:** upcoming hearings: date/time, courtroom, "Estate of: NAME", docket
  (`24-PR-02946`), parties with roles (Administrator, Executor, Creditor, Petitioner) and
  attorneys. Live: Chittenden 33 estate mentions, Addison 17. Pages are UTF-16 HTML.
- **Coverage:** Vermont, all 14 probate units, a rolling window of the next few weeks; a daily
  snapshot builds a history.
- **robots:** Drupal defaults (admin/search/user paths only). **Terms**
  (`/about-vermont-judiciary/terms-use`): no clause on automated access or reuse found.
- Decedent names without addresses: a lead to check (CLAUDE.md grade C at best), not proof.

### 4b. Others
- Ramsey County MN "Missing Heirs" (data.ramseycountymn.gov `t2fe-qrnd`): 36 rows
  (date_received, heir, dollar_amount, estate_of, court_file). BUILDABLE but tiny.
- Santa Clara "County Probate Cases" (`rh64-rgza`): archival (1800s–1900s). Not useful.
- Statewide county probate filing indexes with date-range listing: none found (Socrata,
  ArcGIS and web search; consistent with `Data source gap analysis/courts.md` §5). Notices
  to creditors sit on press-association public-notice sites (terms unread; SEARCH-ONLY).
- `death_records.py` covers only Cook County ME lists; no other free death index found.

## 5. Overpaid property taxes (refunds, appeal decisions)

| source_id | Source | Rows | Fields | Tag |
|---|---|---|---|---|
| ny.nyc.dof_property_tax_refunds | data.cityofnewyork.us `w5ea-ydu3` "DOF: Refund List - Real Property Tax" | 697,556 (updated 2026-12) | case_number, issue_date, check_number, **bbl**, effective_date, refund_year, refund_number, amount | BUILDABLE (parcel-keyed, no name: join on BBL) |
| il.cook.bor_appeal_decisions | datacatalog.cookcountyil.gov `7pny-nedm` Board of Review Appeal Decision History | 6,933,428 (updated 2026-06) | pin, tax_year, appealtype, assessor_* vs bor_* land/improvement/total values, result, changereason, **appellant, appellant_address, city, state, zip**, attorney | BUILDABLE |
| il.cook.assessor_appeals | datacatalog.cookcountyil.gov `y282-6ig3` Assessor - Appeals | 2,202,762 (updated 2026-12) | pin, year, case_no, mailed vs certified values, change, reason, agent_name | BUILDABLE |
| oh.clermont.bor_appeals | internal.opendata.clermontauditor.org `w729-m8j6` | 8,205 (updated 2026-12) | parid, taxyr, caseno, appdate, resdate, valdisp, noticval, txpyval, hearing_type (Board of Revision) | BUILDABLE |
| ny.nyc.article7_petitions | data.cityofnewyork.us `aht6-vxai` Open Article 7 Petitions | 393,620 | borough/block/lot, petition_year, index number, petitioner_name, attorney | BUILDABLE (open tax certiorari cases; a win means a refund) |

A reduced value on appeal after the bill was paid usually produces a refund, but the data
does not say whether one was issued or is still owed: treat as a lead. Cook County
"Certificate of Error" refunds and treasurer overpayment search are SEARCH-ONLY.

## 6. Surplus funds / excess proceeds

No new machine-readable official list was found. Checked: Socrata and ArcGIS Online searches
("excess proceeds", "excess funds", "surplus funds", "overbid", "tax sale surplus": no
county list layers; one survey form only); Erie County NY `www4.erie.gov/surplusfunds/` (the
three ZIPs `countynew.zip`, `citynew.zip`, `mortgage.zip` hold claim *forms*, .docx/.pdf, dated
2015–2017; the list itself is a street search: SEARCH-ONLY); Wise County TX monthly
`SEPTEMBER-2026-EXCESS-PROCEEDS-REPORT-PDF` (PDF, buildable with `pdf_lists.py` like Washoe;
not parsed here); Harris County District Clerk `ExcessFunds.aspx` now redirects to an error
page; Michigan MCL 211.78t remaining-proceeds lists are per-county notices, none
downloadable found. Aggregators (yoursurplusfunds.com, surplusfundshq.com, LienSuite) are
not official and LienSuite is PAID. Next step is county-by-county PDF adapters
(Clayton, Cobb, Henry, Athens-Clarke GA tax commissioners; Wise TX), each verified first.

## 7. Unclaimed property

### 7a. nc.dst.unclaimed_property_annual — BUILDABLE (PDF text)
- **URL:** `https://www.nccourts.gov/documents/publications/unclaimed-property-by-last-name-all-counties`
  lists 14 PDFs (`/assets/documents/publications/<range>.pdf?VersionId=...`), "provided
  annually by the State Treasurer's Office", published 2026-07-23, 17–39 MB each.
- **Shape:** "2026 Unclaimed Property Annual Listing", Microsoft Print-To-PDF with a text
  layer; first file 2,084 pages, ~48 rows/page (≈1.2M rows across all files, estimate).
  Columns: OwnerLastName, OwnerFirstName, OwnerMi, OwnerAddress1–3, OwnerCity, OwnerState,
  OwnerZipCode, OwnerCountyName, PropertyID, HolderName, HolderAddress1, HolderCity,
  HolderState, HolderZipCode. Parses with `pdftotext -layout` fixed columns.
- **robots:** nccourts.gov Drupal defaults plus `/judicial-directory`; PDFs allowed.
  **Terms:** none read on the page beyond the listing. Name + address + county: matcher
  grade A/B possible.

### 7b. Others
- Austin TX `datahub.austintexas.gov h3i4-5e5v` Unclaimed Property: 47,822 rows, fields
  `last`, `first` only (no amount, no address). BUILDABLE but weak (grade C only).
- NY OSC owner-name file: request form, secure FTP link emailed. REQUEST.
- Texas: data.texas.gov `3un9-h9it` is a placeholder ("send a request to ..."). REQUEST
  (TX comptroller list already loaded some other way: `tx.comptroller.unclaimed_property`).
- Nova Scotia unclaimed estates (`367t-nqiz`): out of scope (Canada).

## 8. Deficiency judgments, mechanic's liens, vacant/abandoned, bankruptcy unclaimed funds

- **Vacant: oh.cincinnati.vacant_foreclosed_registration** — data.cincinnati-oh.gov
  `w3jp-dfxy`, 7,200 rows, updated 2026-12-07, Public Domain. Fields: number_key
  (VFP…), comp_type_desc "Vacant Foreclosed Property Registration", sub_type (FORECLOS /
  vacant), entered_date, data_status_display, full_address, latitude/longitude. No owner:
  join on address/parcel. BUILDABLE.
- Winnipeg vacant-building orders, Orlando city-owned lots, KC land bank (loaded): skipped.
- **Mechanic's liens:** no open-data registry found (Socrata "mechanic lien" 0 results);
  they are recorded or filed with county clerks. Recorder/clerk channels only (see
  `config/recorders/`). SEARCH-ONLY / REQUEST.
- **Deficiency judgments:** no separate dataset; they are court judgments (already pursued
  through civil-court adapters).
- **Bankruptcy unclaimed funds — BLOCKED:** `ucf.uscourts.gov` (national locator) requires a
  CAPTCHA on every search and states: "This is a restricted government system for official
  judiciary business only. All activities on this system ... may be recorded and monitored."
  District pages checked (LAMB, AZB, LAWB, COB, NYEB, NYSB) link to the locator and claim forms
  only; no downloadable list. Guam district (`gud.uscourts.gov`) reportedly offers a list
  download (not verified).

---

## BUILDABLE sources

```yaml
# checked 2026-12-07; all free, no login, no CAPTCHA; robots/terms quoted above
- category: patents_trademarks
  state: US
  source_id: us.uspto.trademark_assignments
  url: https://data.uspto.gov/ui/datasets/products/files/TRTDXFAG/asbYYMMDD.zip
  format: zip of XML (Trademark Assignments DTD v0.4)
  fields: [reel_no, frame_no, date_recorded, conveyance_text, assignor_name, assignor_entity, execution_date, assignee_name, assignee_address, assignee_city, assignee_postcode, assignee_country, serial_no, registration_no, mark_name]
  rows_estimate: ~350 per business day (~90k/yr); annual backfile 1955-
  how_to_fetch: GET the /ui/ URL -> JSON {Location: signed URL}; GET Location; reject text/html (missing file); loop dates. Owner to confirm /ui/ route (see 1a).
- category: patents_trademarks
  state: US
  source_id: us.uspto.trademark_owners  # existing adapter, make automatic
  url: https://data.uspto.gov/ui/datasets/products/files/TRTDXFAP/apcYYMMDD.zip
  format: zip of XML
  fields: [serial_no, filing_date, status, mark, owner_name, owner_entity_type, owner_address]
  rows_estimate: daily file ~100 KB zipped
  how_to_fetch: same signed-redirect route as above, replaces data/manual drop
- category: patents_trademarks
  state: US
  source_id: us.uspto.patent_assignments  # existing adapter, make automatic
  url: https://data.uspto.gov/ui/datasets/products/files/PASDL/adYYYYMMDD.zip
  format: zip of XML
  fields: [reel_frame, recorded_date, conveyance, assignor_name, execution_date, assignee_name, assignee_address, patent_numbers]
  rows_estimate: daily file ~400 KB zipped
  how_to_fetch: same signed-redirect route
- category: government_receivables
  state: US
  source_id: us.fpds.contract_actions
  url: https://www.fpds.gov/ezsearch/FEEDS/ATOM?FEEDNAME=PUBLIC&q=LAST_MOD_DATE:[YYYY/MM/DD,YYYY/MM/DD]&start=N
  format: Atom XML, 10 entries/page
  fields: [PIID, signedDate, obligatedAmount, totalObligatedAmount, vendorName, UEI, ultimateParentUEI, streetAddress, city, state, ZIPCode, phoneNo, lastModifiedDate]
  rows_estimate: ~7,350 actions/day
  how_to_fetch: page start=0,10,... to the rel=last link; one day per window. Sunsetting (GSA: replaced by SAM.gov Contract Awards API, keyed) - build only if needed beyond USAspending.
- category: government_receivables
  state: NY
  source_id: ny.abo.procurement_state_authorities
  url: https://data.ny.gov/resource/ehig-g5x3.json
  format: Socrata SODA JSON
  fields: [authority_name, fiscal_year_end_date, vendor_name, vendor_address_1, vendor_city, vendor_state, vendor_postal_code, contract_amount, amount_expended_to_date, current_or_outstanding_balance, award_date, end_date, status]
  rows_estimate: 275763
  how_to_fetch: adapters/socrata.py paging, order by :id
- category: government_receivables
  state: NY
  source_id: ny.abo.procurement_local_authorities
  url: https://data.ny.gov/resource/8w5p-k45m.json
  format: Socrata SODA JSON
  fields: [authority_name, vendor_name, vendor_address_1, vendor_city, vendor_state, vendor_postal_code, contract_amount, amount_expended_for_fiscal_year, award_date, end_date]
  rows_estimate: 65467
  how_to_fetch: Socrata paging
- category: government_receivables
  state: CT
  source_id: ct.osc.open_expenditures
  url: https://data.ct.gov/resource/ajdm-rvz7.json
  format: Socrata SODA JSON
  fields: [vendor, vendor_id, vendor_type, amount, payment_date, payment_status, contract_number, department]
  rows_estimate: 6359612
  how_to_fetch: Socrata paging; filter payment_date > last run for increments
- category: government_receivables
  state: DE
  source_id: de.dof.checkbook
  url: https://data.delaware.gov/resource/5s6n-7hpx.json
  format: Socrata SODA JSON
  fields: [vendor, amount, check_date, department, category]
  rows_estimate: 18361445
  how_to_fetch: Socrata paging; skip rows with check_number=PAYROLL or no vendor
- category: government_receivables
  state: VT
  source_id: vt.finance.vendor_payments
  url: https://data.vermont.gov/resource/786x-sbp3.json
  format: Socrata SODA JSON
  fields: [vendor, vno, city, state, amt, qtrending, govtunit]
  rows_estimate: 2621872
  how_to_fetch: Socrata paging
- category: government_receivables
  state: OR
  source_id: or.das.agency_expenditures
  url: https://data.oregon.gov/resource/y9g9-xsxs.json
  format: Socrata SODA JSON
  fields: [vendor, vendor_st, expense, fiscal_year, agency_1]
  rows_estimate: 758789
  how_to_fetch: Socrata paging
- category: government_receivables
  state: MD
  source_id: md.comptroller.payments
  url: https://opendata.maryland.gov/resource/7syw-q4cy.json
  format: Socrata SODA JSON
  fields: [vendor_name, vendor_zip, amount, date, agency_name, fiscal_year]
  rows_estimate: 414273
  how_to_fetch: Socrata paging (FY2008-FY2024)
- category: government_receivables
  state: MO
  source_id: mo.oa.state_expenditures_2025
  url: https://data.mo.gov/resource/fzgp-ixr3.json
  format: Socrata SODA JSON
  fields: [vendor_name, payments_total, agency_name, fiscal_year]
  rows_estimate: 108334
  how_to_fetch: Socrata paging
- category: government_receivables
  state: NJ
  source_id: nj.treasury.agency_purchasing
  url: https://data.nj.gov/resource/ubnu-tqu7.json
  format: Socrata SODA JSON
  fields: [vendor_name, ytd_amt, fiscal_year, department_agency_desc]
  rows_estimate: 660425
  how_to_fetch: Socrata paging
- category: government_receivables
  state: IL
  source_id: il.chicago.payments
  url: https://data.cityofchicago.org/resource/s4vu-giwb.json
  format: Socrata SODA JSON
  fields: [vendor_name, amount, check_date, contract_number, department_name, voucher_number]
  rows_estimate: 492865
  how_to_fetch: Socrata paging
- category: government_receivables
  state: IL
  source_id: il.cook.check_register
  url: https://datacatalog.cookcountyil.gov/resource/4h27-5s9x.json
  format: Socrata SODA JSON
  fields: [vendor_name, vendor_number, check_amount, check_date, invoices_paid]
  rows_estimate: 445937
  how_to_fetch: Socrata paging
- category: government_receivables
  state: OH
  source_id: oh.cincinnati.vendor_payments
  url: https://data.cincinnati-oh.gov/resource/qrj9-83t8.json
  format: Socrata SODA JSON
  fields: [vendor_name, amount, record_date, check_no, dept_desc]
  rows_estimate: 1262298
  how_to_fetch: Socrata paging
- category: government_receivables
  state: TX
  source_id: tx.dallas.vendor_payments
  url: https://www.dallasopendata.com/resource/x5ih-idh7.json
  format: Socrata SODA JSON
  fields: [vendor, vcode, zip5, chksubtot, rundate, department, object]
  rows_estimate: 1167807
  how_to_fetch: Socrata paging
- category: government_receivables
  state: CA
  source_id: ca.los_angeles.checkbook
  url: https://controllerdata.lacity.org/resource/pggv-e4fn.json
  format: Socrata SODA JSON
  fields: [vendor_name, vendor_id, zip, dollar_amount, transaction_date, settlement_judgment, department_name, po_num]
  rows_estimate: 6648096
  how_to_fetch: Socrata paging
- category: government_receivables
  state: TX
  source_id: tx.austin.echeckbook
  url: https://datahub.austintexas.gov/resource/8c6z-qnmj.json
  format: Socrata SODA JSON
  fields: [lgl_nm, vend_cust_cd, amount, chk_eft_iss_dt, dept_nm]
  rows_estimate: 2155761
  how_to_fetch: Socrata paging
- category: government_receivables
  state: MD
  source_id: md.montgomery.county_spending
  url: https://data.montgomerycountymd.gov/resource/vpf9-6irq.json
  format: Socrata SODA JSON
  fields: [vendor, vendor_id, vendor_zip, amount, payment_date, contract_num]
  rows_estimate: 3362398
  how_to_fetch: Socrata paging
- category: government_receivables
  state: LA
  source_id: la.baton_rouge.open_checkbook
  url: https://data.brla.gov/resource/7qhq-wwsg.json
  format: Socrata SODA JSON
  fields: [vendor_name, vendor_zip, line_item_amount, check_date, department]
  rows_estimate: 818509
  how_to_fetch: Socrata paging
- category: government_receivables
  state: GA
  source_id: ga.fulton.vendor_payments
  url: https://data.fultoncountyga.gov/resource/mxhc-krcg.json
  format: Socrata SODA JSON
  fields: [vendor_legal_name, city, amount, disb_date, check_status, department_name]
  rows_estimate: 235432
  how_to_fetch: Socrata paging
- category: mineral_royalty
  state: TX
  source_id: tx.fort_bend.mineral_roll
  url: https://www.fbcad.org/wp-content/uploads/2026/12/12-1_Website-MineralRoll.csv
  format: CSV (monthly; certified XLSX per year on the same page)
  fields: [PropertyNumber, PartyNameo, PartyAddress, InterestTypeCode, PercentOwnership, fLeaseName, fOperator, fRRCNumber, fMineralValue, fTotMktValue, TxNROwner_MineralValue, TxNROwner_EstimatedTax]
  rows_estimate: 14982
  how_to_fetch: scrape https://www.fbcad.org/certified-and-supplements-reports/ for the newest *MineralRoll* link, GET it
- category: probate
  state: VT
  source_id: vt.courts.probate_calendars
  url: https://www.vtcourts.gov/courts/court-calendars/<court>p_cal.htm
  format: HTML (UTF-16), one page per probate unit
  fields: [hearing_datetime, courtroom, estate_name, docket_number, party_name, party_role, attorney]
  rows_estimate: ~20-40 estate hearings per unit per window; 14 units
  how_to_fetch: daily snapshot of each *p_cal.htm listed on https://www.vtcourts.gov/court-calendars; keep history
- category: probate
  state: MN
  source_id: mn.ramsey.missing_heirs
  url: https://data.ramseycountymn.gov/resource/t2fe-qrnd.json
  format: Socrata SODA JSON
  fields: [date_received, heir, dollar_amount, estate_of, court_file, write_off]
  rows_estimate: 36
  how_to_fetch: Socrata single page
- category: overpaid_taxes
  state: NY
  source_id: ny.nyc.dof_property_tax_refunds
  url: https://data.cityofnewyork.us/resource/w5ea-ydu3.json
  format: Socrata SODA JSON
  fields: [bbl, amount, issue_date, effective_date, refund_year, refund_number, check_number, case_number]
  rows_estimate: 697556
  how_to_fetch: Socrata paging; join to parcels on BBL
- category: overpaid_taxes
  state: IL
  source_id: il.cook.bor_appeal_decisions
  url: https://datacatalog.cookcountyil.gov/resource/7pny-nedm.json
  format: Socrata SODA JSON
  fields: [pin, tax_year, appealtype, assessor_totalvalue, bor_totalvalue, result, changereasondescription, appellant, appellant_address, appellant_city, appellant_state, appellant_zip, attorney_firmname]
  rows_estimate: 6933428
  how_to_fetch: Socrata paging; filter tax_year
- category: overpaid_taxes
  state: IL
  source_id: il.cook.assessor_appeals
  url: https://datacatalog.cookcountyil.gov/resource/y282-6ig3.json
  format: Socrata SODA JSON
  fields: [pin, year, case_no, mailed_tot, certified_tot, change, reason_desc1, agent_name]
  rows_estimate: 2202762
  how_to_fetch: Socrata paging
- category: overpaid_taxes
  state: OH
  source_id: oh.clermont.bor_appeals
  url: https://internal.opendata.clermontauditor.org/resource/w729-m8j6.json
  format: Socrata SODA JSON
  fields: [parid, taxyr, caseno, appdate, resdate, valdisp, noticval, txpyval, hearing_type]
  rows_estimate: 8205
  how_to_fetch: Socrata paging
- category: overpaid_taxes
  state: NY
  source_id: ny.nyc.article7_petitions
  url: https://data.cityofnewyork.us/resource/aht6-vxai.json
  format: Socrata SODA JSON
  fields: [borough_code, block_number, lot_number, petition_year, petition_index_number, petitioner_name, attorney_name]
  rows_estimate: 393620
  how_to_fetch: Socrata paging; build BBL from borough/block/lot
- category: unclaimed_property
  state: NC
  source_id: nc.dst.unclaimed_property_annual
  url: https://www.nccourts.gov/documents/publications/unclaimed-property-by-last-name-all-counties
  format: 14 PDFs with text layer (fixed columns)
  fields: [owner_last, owner_first, owner_mi, owner_address_1_3, owner_city, owner_state, owner_zip, owner_county, property_id, holder_name, holder_address, holder_city, holder_state, holder_zip]
  rows_estimate: ~1.2M (2,084 pages x ~48 rows in file 1; 14 files)
  how_to_fetch: scrape the page for /assets/documents/publications/*.pdf links; pdftotext -layout; parse by header column offsets (adapters/pdf_table.py). Annual (published 2026-07-23).
- category: unclaimed_property
  state: TX
  source_id: tx.austin.unclaimed_property
  url: https://datahub.austintexas.gov/resource/h3i4-5e5v.json
  format: Socrata SODA JSON
  fields: [last, first]
  rows_estimate: 47822
  how_to_fetch: Socrata paging (names only; grade C leads)
- category: vacant_abandoned
  state: OH
  source_id: oh.cincinnati.vacant_foreclosed_registration
  url: https://data.cincinnati-oh.gov/resource/w3jp-dfxy.json
  format: Socrata SODA JSON
  fields: [number_key, sub_type_desc, entered_date, data_status_display, full_address, latitude, longitude]
  rows_estimate: 7200
  how_to_fetch: Socrata paging; match on address to parcels
```
