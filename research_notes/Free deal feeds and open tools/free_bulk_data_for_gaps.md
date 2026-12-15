# Free bulk, open or API data that fills the equity graph's biggest gaps (checked 2026-12-14)

## 1. Which free sources give the most payoff for the least effort (the 20/80 list)?

### Takeaway
The cheapest wins are fields in datasets the lake already reads: New York's local assessment rolls carry exemption codes (STAR is the homestead proxy) and Maryland's SDAT open data carries a Homestead Qualification Code. Both are config-only changes. The next tier is new national files that name the people behind companies: CMS "All Owners" for Medicare facilities, and GLEIF Level 1 and 2. Then come deterministic address tools: the Overture addresses theme, which the repo's Overture pipeline already supports, and the Census batch geocoder. No free bulk source was found that closes the two biggest gaps: statewide recorded deeds/mortgages and court money judgments.

### Cited Findings

**How this was checked.** Tags used below:
- **[LIVE]**: the dataset's API or metadata was read from this session on 2026-12-14.
- **[SEARCH]**: the claim comes from search results or a fetched official page, without opening the data.
- **[REPO]**: the claim comes from earlier research already in this repo (`docs/sources/*.md`, checked 2025-11 to 2026-12).

**Effort scale:**
- **S**: a config or field mapping on a source the lake already reads, or a Socrata/CKAN API the repo already has an adapter pattern for.
- **M**: a new adapter for a simple file or API.
- **L**: large files, a new parser, or new join logic.

**Ranked list (payoff ÷ effort):**

| Rank | Source | Gap it fills | Effort | Status |
|---|---|---|---|---|
| 1 | NY ORPTS "Property Assessment Data from Local Assessment Rolls" (`data.ny.gov` 7vem-aaz7): map exemption codes 1–10 to homestead (STAR) | Homestead: NY is statewide for owners but homestead is not mapped | S (already loaded via `config/socrata_parcels/ny.local_rolls.parcels.yaml`) | [LIVE] |
| 2 | Maryland "Real Property Assessments" (`opendata.maryland.gov` ed4q-f8tm): Homestead Qualification Code and date, Owner Occupancy Code | Homestead: MD is statewide but homestead is not mapped | S (the same dataset already feeds `config/liens/md.sdat.transfers_*.yaml`) | [LIVE] |
| 3 | CMS "All Owners" files (SNF, Hospital, Hospice, RHC, FQHC; HHA unconfirmed) on data.cms.gov | Business-owner links: individual owners of Medicare facilities, nationwide | S–M (same data API as the existing `cms_lists.py`) | [SEARCH] + dictionary read |
| 4 | GLEIF golden copy, Level 1 (entities) and Level 2 (parent relationships) | Business registry and corporate parents, national; CC0 | M | [LIVE] count |
| 5 | Overture Maps addresses theme | Address points for deterministic address matching, national | S–M (the repo already ingests Overture buildings) | [SEARCH] |
| 6 | Census Geocoder batch API | Deterministic standardization plus tract/block for debtor addresses | M | [SEARCH] |
| 7 | Wisconsin DOR Real Estate Transfer Return (RETR) historical files | Deeds/transfers: WI has none loaded | M, after verification | [SEARCH], fields and login unverified |
| 8 | TCEQ "Civil Judgments Issued" (data.texas.gov, FY2024 `9j7r-qtur`, FY2026 `dxw6-ap8k`) | A small set of state-agency money judgments | S (Socrata) | [SEARCH], fields unverified |
| 9 | USDOT National Address Database (NAD) Release 19 | Address points, if Overture is not used | M–L | [SEARCH] |

Evidence for each row:
- **NY rolls.** The roll covers "more than 4.7 million parcels", submitted by 996 local governments, and excludes New York City. It has owner first/MI/last names (primary owner plus 3 additional), mailing address, deed book/page, `exemption_code_1..10` with county/city/school exemption amounts, and full market value. Data last updated 2026-11-19. — [data.ny.gov 7vem-aaz7 metadata](https://data.ny.gov/api/views/7vem-aaz7.json)
- **MD SDAT.** 221 columns, licence "Public Domain". The fields include:
  - Homestead Qualification Code (HOMQLCOD, SDAT field 259) and Homestead Qualification Date (HOMQLDAT, field 260).
  - Owner Occupancy Code (OOI, SDAT field 6).
  - Exempt class, and county/state/municipal exempt class and percentage.
  - Three sales segments, each with grantor name, transfer date, consideration, "Mortgage" amount and grantor deed liber/folio.

  The published name is "Maryland Real Property Assessments_Hidden Property Owner Names" (this open-data version hides owner names). Data last updated 2026-12-04. — [opendata.maryland.gov ed4q-f8tm metadata](https://opendata.maryland.gov/api/views/ed4q-f8tm.json)
- **SDAT refresh cadence.** The SDAT search system updates Tuesday–Saturday. The "Real Property Public Data Record is created semiannually." — [SEARCH: dat.maryland.gov services](https://dat.maryland.gov/pages/services.aspx)
- **CMS SNF All Owners fields** (data dictionary read 2026-12-14):
  - Enrollment ID, PAC ID, organization name, owner PAC ID.
  - `TYPE - OWNER` (I individual / O organization), owner role code and text, `ASSOCIATION DATE - OWNER`.
  - Individual owner first, middle and last name, and title.
  - Organizational owner name, DBA and mailing address.
  - `PERCENTAGE OWNERSHIP`, plus flags for "created for acquisition", LLC, holding company, investment firm, and others.
  - The data comes from PECOS, the Medicare enrollment system of record. It is self-reported.

  — [SNF All Owners Data Dictionary](https://data.cms.gov/sites/default/files/2023-02/c5782ade-85f0-4724-8b66-e8db3951f60a/SNF_All_Owners_Data_Dictionary_2023.02.01.pdf); [SNF Data Guidance](https://data.cms.gov/sites/default/files/2026-07/SNF_Data_Guidance.pdf)
- **Other CMS All Owners files.** Hospice, Rural Health Clinic and FQHC All Owners files are published, with 2026 releases (for example Hospice 2026-01-02; RHC through 2026-04-01; FQHC dictionary v1.4, July 2026). Hospital All Owners and Hospital/SNF CHOW owner files also exist. — [Hospice All Owners (catalog.data.gov)](https://catalog.data.gov/dataset/hospice-all-owners); [RHC All Owners](https://catalog.data.gov/dataset/rural-health-clinic-all-owners); [FQHC All Owners dictionary 2026-07](https://data.cms.gov/sites/default/files/2026-07/FQHC_All_Owners_Data_Dictionary.pdf); [Hospital CHOW Data Guidance](https://data.cms.gov/sites/default/files/2026-07/Hospital_CHOW_Data_Guidance.pdf)
- **CMS home health owners.** In April 2023 CMS said it would publish ownership for more than 6,000 hospices and 11,000 home health agencies, updated quarterly. — [CMS press release 2023-04-20](https://www.cms.gov/newsroom/press-releases/first-time-hhs-making-ownership-data-all-medicare-certified-hospice-home-health-agencies-publicly)
- **CMS coverage in the repo.** The repo's CMS adapters read only the Opt-Out Affidavits, the Revoked Providers file and NPPES. No All Owners file is read. — [REPO `src/equity/adapters/federal/cms_lists.py`, `cms_nppes.py`]
- **GLEIF.** The live API count of LEIs with a US legal address is **367,720**, read on 2026-12-14. — [api.gleif.org lei-records, filter country=US](https://api.gleif.org/api/v1/lei-records?filter%5Bentity.legalAddress.country%5D=US&page%5Bsize%5D=1). The licence is CC0, confirmed earlier on gleif.org. The golden-copy zip is about 488 MB, and no adapter is built yet. — [REPO docs/sources/blocked-alternatives.md]
- **Overture addresses (licensing and sources).**
  - The theme has no single overall licence. Each source carries a permissive open licence, some with attribution terms.
  - Each record's `sources` field carries a `license` property, so a filter on licence can run per row.
  - Overture uses the USDOT NAD and its state contributors, and credits OpenAddresses.
  - The guide says the theme is compiled from "over 175 sources" (an older blog post says nearly 200).

  — [Overture attribution](https://docs.overturemaps.org/attribution); [Addresses guide](https://docs.overturemaps.org/guides/addresses/); [Overture address theme blog](https://overturemaps.org/blog/2024/introducing-overture-maps-address-theme/)
- **Overture in the repo.** The repo already ingests Overture buildings. — [REPO `src/equity/adapters/federal/overture_buildings.py`]
- **Census Geocoder batch.** Up to 10,000 addresses per batch, files up to 5 MB, free. The geographies endpoint returns tract and block. — [Census Geocoder documentation](https://www.census.gov/programs-surveys/geography/technical-documentation/complete-technical-documentation/census-geocoder.html); [Geocoding Services API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)
- **NAD.** USDOT says Release 19 has 90 million records. Partner states contribute voluntarily and coverage is incomplete. The participation map is dated June 2025. Data.gov compile dates disagree (2025-12-31, 2026-03-31, 2026-06-30). — [USDOT NAD](https://www.transportation.gov/gis/national-address-database); [NAD text file (catalog.data.gov)](https://catalog.data.gov/dataset/national-address-database-nad-text-file)
- **TCEQ civil judgments.** Texas posts "Civil Judgments Issued" datasets for FY2024 and FY2026. These are environmental-enforcement judgments, not general civil cases. — [FY2026](https://data.texas.gov/dataset/Civil-Judgments-Issued-Fiscal-Year-2026/dxw6-ap8k); [FY2024](https://data.texas.gov/dataset/Civil-Judgments-Issued-Fiscal-Year-2024/9j7r-qtur)

**Already loaded, so not new work:**
- FMCSA Company Census, which carries COMPANY_OFFICER_1 and _2. Dataset az4n-8mr2 has 147 columns and was updated 2026-12-14. — [data.transportation.gov az4n-8mr2 metadata](https://data.transportation.gov/api/views/az4n-8mr2.json); [REPO fmcsa.py]
- NPPES, including the authorized-official name fields. The 2026-12-14 full file is 1,084.84 MB. — [CMS NPI Files](https://download.cms.gov/nppes/NPI_Files.html); [REPO cms_nppes.py]
- Harris County JP "Judgments Entered" extract. — [REPO `src/equity/adapters/tx_harris_jp.py`]
- NY tax and child-support warrants, NYC OATH, and Allegheny WPRDC liens. — [REPO docs/sources/judgment-sources.md]

### Inferences
- Ranks 1 and 2 are the only items that move a gaps-table number with a config edit:
  - Homestead "mapped" would go from 15 to 17 states.
  - Rank 2 also gives Maryland an "owner-occupied" code and the original mortgage amount at each of the last three transfers.
  - Both are facts as the source states them, which fits the "objective facts only" rule. Store the raw code plus the code's definition, not a label.
- CMS All Owners links named individuals, with ownership percentages and association dates, to operating companies (nursing homes, hospices, clinics). These are a debtor class that often holds real estate through affiliated LLCs. It is the only free national file found that gives individual beneficial-owner-style names with percentages. Its payoff is narrow, healthcare only, but the cost is one adapter on an API the repo already calls.
- GLEIF's 367,720 US entities are mostly entities active in financial markets. Expect few small-business judgment debtors. Its value is Level 2 "ultimate parent" links for larger corporate debtors and creditors (for example, finding which fund owns a creditor). That is moderate payoff for M effort.
- The repo's no-AI guard already blocks usaddress, probablepeople and libpostal (`ci/blocklist.toml` lines 23–43). So address standardization must use deterministic tools. Point files (Overture/NAD) plus the Census geocoder are the compliant route.

### Gaps
- No row count was taken for MD homestead codes or NY STAR codes. The share of parcels carrying a homestead code was not measured.
- The CMS Home Health Agency "All Owners" dataset name and current release were not confirmed.
- The NAD licence wording was not read; the disclaimer page was not fetched.
- The TCEQ judgment fields (respondent name, amount) were not opened.

## 2. Court money judgments: which judiciaries or aggregators publish free bulk civil case or judgment data?

### Takeaway
As of 2026-12-14, no state judiciary publishes a free statewide bulk file of civil money judgments. Every state on the list resolves to one of: paid bulk, bulk by application, search-only, or (Virginia's volunteer project) anonymized files with names removed. The free court-side wins are already loaded (Harris JP, NY warrants/OATH, Allegheny liens, LSC evictions), so the remaining judgment volume is phase 2 or phase 3.

### Cited Findings

**State by state (the states the brief asked about):**
- **Texas.** OCA publishes only aggregate statistics. The Harris County JP Public Data Extract is free and loaded. Harris District Clerk "Public Datasets" may need a login. Tarrant and Fort Bend bulk is paid. Abstracts of judgment are recorded in county real-property records, with no free bulk found. — [REPO docs/sources/judgment-sources.md §Texas]; [Harris District Clerk Public Datasets](https://hcdistrictclerk.com/common/e-services/PublicDatasets.aspx)
- **Oklahoma (OSCN).** Case-by-case only; a 2009 directive restricts bulk distribution. — [REPO judgment-sources.md, OK row]
- **Wisconsin (WCCA/CCAP).** The REST interface is a paid subscription. — [REPO judgment-sources.md, WI row]
- **Pennsylvania (UJS/AOPC).** Statewide bulk is paid at hourly or per-file fees. Philadelphia FJD charges $85/hour plus $300 per report, per a 2012 schedule. Allegheny's WPRDC tax-lien dockets (3.25M rows) and mortgage foreclosures (40.7k rows) are CC0 and free. — [PA courts](https://www.pacourts.us/page/1624); [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/FJD-Public-Access-Policy-with-Exhibits-and-Fee-Schedule.pdf); [WPRDC tax liens](https://data.wprdc.org/dataset/allegheny-county-tax-liens-filed-and-satisfied)
- **Ohio.**
  - Franklin County Municipal Court publishes eviction CSVs nightly (13 months).
  - The Franklin Common Pleas, Cuyahoga and Hamilton portals say they are not for bulk download; data files go through public-records requests.
  - Certificates of judgment are filed with each county's Common Pleas clerk.
  - The Ohio Court of Claims runs a Socrata open-data portal of filings, judgments and dispositions. Those are claims against the State, so the state is the judgment debtor.

  — [FCMC eviction reports](https://fcmcclerk.com/reports/evictions); [Ohio Court of Claims open data](https://ohiocourtofclaims.gov/resources/open-data/)
- **Florida.**
  - The Broward Official Records index FTP (daily text index, 1978–present, files kept 7–10 days) is free-status unverified.
  - Palm Beach is a subscription. Miami-Dade costs $80, then $110 per folder per month.
  - The Department of State Judgment Lien File is search-only.

  — [Broward index files](https://www.broward.org/RecordsTaxesTreasury/Records/Pages/IndexFiles-Completed.aspx); [REPO judgment-sources.md §Florida]
- **Maryland.** District Court civil-judgment bulk costs $2,775 up front plus $500 per update. — [REPO judgment-sources.md, MD row]
- **Virginia: official.** Only aggregate caseload statistics; the GDC site is search-only. — [REPO judgment-sources.md, VA row]
- **Virginia Court Data (volunteer project, not affiliated with the Commonwealth).**
  - It offers bulk downloads of Circuit and District civil and criminal cases. Alexandria and Fairfax Circuit are missing.
  - It was last updated 2025-04-04 and covers cases "heard through the end of 2024".
  - **Public files are anonymized: "Case numbers, names, and dates of birth have been removed."**
  - Un-anonymized data needs an account and is offered to journalists, non-profits, research institutions and government bodies.
  - The records are described as free of copyright and reusable "without seeking any form of permission".

  — [virginiacourtdata.org](https://virginiacourtdata.org/)
- **North Carolina.** NCAOC extracts are paid and need a $5,000 bond. — [REPO judgment-sources.md, NC row]
- **Indiana (MyCase).** Bulk is by application under Admin. Rule 9 / Access Rule 5, with possible fees and no redistribution. — [REPO judgment-sources.md, IN row]
- **Iowa.** Iowa Courts Online is search-only (unverified). — [REPO judgment-sources.md, IA row]
- **Alaska.** CourtView is search-only. Bulk is at the administrative director's discretion (Admin. R. 37.8). — [REPO judgment-sources.md, AK row]
- **Washington.** AOC data dissemination charges fees, and JIS-Link is paid. — [REPO judgment-sources.md, WA row]
- **Statewide judgment-lien filing systems with free bulk.** Only CT and NY:
  - CT SOTS judgment liens on personal property, `data.ct.gov` xfev-8smz.
  - NY DOS tax and child-support warrants, which have had judgment effect since 2025-07-01.
  - CA (JL1), FL, ME, GA (GSCCCA) and MN are paid or search-only.

  — [REPO judgment-sources.md §State-level judgment-lien filing systems]

**Aggregators:**
- **Georgetown Civil Justice Data Commons.** A secure repository of court data, focused on eviction and consumer debt, for authorized researchers on Redivis. Newer program pages say it is "currently closed for new access applications as we reorient our data storage solutions"; older pages say it is open. — [CJDC program page](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/); [CJDC launch post](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/cjdc-blog/the-cjdc-has-officially-launched/)
- **LSC Civil Court Data Initiative.** It collects civil records from nearly 60 public court websites, and its files are downloadable. It is already loaded as `us.lsc.evictions`. — [LSC CCDI FAQ](https://civilcourtdata.lsc.gov/about/faq)
- **Harvard Caselaw Access Project.** About 6.5 million published state and federal decisions. The Ravel access limits expired in 2024, the old site and API sunset on 2024-09-01, and the data is mirrored under CC0. — [LIL transitions post](https://lil.law.harvard.edu/blog/2024/03/26/transitions-for-the-caselaw-access-project); [CAP](https://lil.law.harvard.edu/our-work/caselaw-access-project)
- **Free Law Project / CourtListener bulk data.** Already loaded (dockets and bankruptcy). — [CourtListener bulk data](https://courtlistener.com/help/api/bulk-data/)
- **Big Local News (Stanford).** It aggregates local data and archives it with Stanford Libraries. One library guide dates the archived collections as of September 2021. No civil-judgment dataset was found. — [Stanford guide](https://guides.library.stanford.edu/journalism/big_local_news); [GitHub](https://github.com/biglocalnews)
- **Bulk court data in general.** Most state court case-level data is per-case portals. BJS/ICPSR state court statistics are aggregates. — [NYU Law court data guide](https://nyulaw.libguides.com/c.php?g=773847&p=5552030); [Duke Law court data sources](https://law.duke.edu/lib/facultyservices/empirical/links/courts/)

### Inferences
- Virginia Court Data's public files cannot be matched to owners (no names). A debt buyer is not in its list of eligible account holders, so in practice it is not a source for this business.
- CAP is published appellate opinions. Trial-court money judgments are rarely published, so CAP adds almost nothing to the judgment layer.
- CJDC is research-only and closed. It is not a route for a commercial user even when open.
- The judgment layer can only grow through:
  - (a) more county recorder indexes that carry abstracts or transcripts of judgment, using the recorder platforms already supported;
  - (b) phase 2 extracts (Harris District Clerk, Broward OR FTP, Ohio records requests);
  - (c) phase 3 paid state bulk (MD $2,775, NC with bond, WI WCCA, PA AOPC).

### Gaps
- Eviction Lab case-level data terms were not checked this session.
- January Advisors' Texas datasets were not checked this session.
- Measures for Justice was not checked; it is criminal-focused and out of scope.
- Code for America court projects were not checked.
- Not re-verified this session (relying on 2025-11 to 2026-12 repo research): Iowa, Kansas, Michigan, Nebraska and South Carolina statuses (all marked unverified in the repo).
- Not confirmed: whether the Harris District Clerk "Public Datasets" need a login, and whether Broward's OR FTP is free.

## 3. Business registries and owner links: which free bulk files name officers, agents or owners?

### Takeaway
State SOS bulk files are still mostly paid or behind logins. The repo's 2025-11 survey stands: free bulk exists for CO, CT, DC, IA, NY, OR, PA and RI (loaded); Florida Sunbiz is behind published SFTP credentials. The new free, national, no-login additions are CMS All Owners and GLEIF L1/L2. OpenCorporates is ODbL share-alike and gives free bulk only to users who share their results openly, which this private, commercial use does not.

### Cited Findings
- **Repo survey (2025-11-25).** Per-state status, all states plus DC:
  - **Paid:** CA bulk; TX SOS $1,350; GA $1,000 plus monthly; NC $750 setup plus $2,000/yr; WY $10,200/yr.
  - **Login or agreement:** FL Sunbiz SFTP with published credentials; KY and MN free to non-commercial users with an account; TX Comptroller FTOFFDIR officers with an account.
  - **Blocked:** AK (DataDome CAPTCHA), NV (Incapsula), OH (Cloudflare 403).
  - **Retired:** WA (the extract is gone).

  — [REPO docs/sources/business-registry-sources.md, summary table]
- **OpenCorporates terms:**
  - All data is ODbL: credit OpenCorporates and license derived data under the same terms.
  - Share-alike API keys are free to "Permitted Users" who show they contribute back under an open licence.
  - Bulk data is free "if your use means you are able to freely share your results under the terms of our Open Data licence". Otherwise a paid non-share-alike licence applies.
  - Bulk updates are monthly or quarterly, by contacting OpenCorporates.

  — [OpenCorporates terms of use](https://opencorporates.com/terms-of-use-2/); [OpenCorporates bulk legal entity data](https://assets.opencorporates.com/legal/bulk_core_legal_entity_data)
- **GLEIF.** CC0, with Level 1 (who is who) and Level 2 (who owns whom). There are 367,720 US-address LEIs (live count). The free API needs no key. — [api.gleif.org](https://api.gleif.org/api/v1/lei-records?filter%5Bentity.legalAddress.country%5D=US&page%5Bsize%5D=1); [REPO blocked-alternatives.md]
- **CMS All Owners.** Individual owner names, roles, percentages and association dates for Medicare-enrolled SNFs, hospitals, hospices, RHCs and FQHCs. See §1 for fields and links. — [SNF All Owners dictionary](https://data.cms.gov/sites/default/files/2023-02/c5782ade-85f0-4724-8b66-e8db3951f60a/SNF_All_Owners_Data_Dictionary_2023.02.01.pdf)
- **Already loaded federal owner/officer sources:**
  - FMCSA census (2 officers per carrier), NPPES (authorized official), IRS 990 officers.
  - SEC submissions, Form D, insiders and IAPD.
  - FAA aircraft registry, FCC ULS, ATF FFL.
  - USPTO trademark owners and assignments, Senate LDA, USAspending recipients.

  — [REPO `src/equity/adapters/` registered `us.*` source ids]
- **Free UCC bulk exists only in CO, CT and OR.** The CO and OR UCC files carry IRS federal tax liens, hospital liens and statutory liens, but no judgments. — [REPO judgment-sources.md §State-level judgment-lien filing systems; business-registry-sources.md §Colorado UCC, §Oregon UCC]
- **Texas Comptroller franchise-tax data.** Entity-only on data.texas.gov (`9cir-efmm`); the officers file (FTOFFDIR) needs an account. — [REPO business-registry-sources.md, TX Comptroller rows]

### Inferences
- **OpenCorporates.** The repo is public, but the derived data and the use are private and commercial. Under ODbL, publicly using a derived database would trigger share-alike. Free bulk is conditioned on open sharing. Treat OpenCorporates as phase 3 (commercial licence) unless the owner decides to publish derived company data openly.
- **Business-registry payoff.** For the gaps table, the next big jumps remain:
  - Florida Sunbiz (phase 2: published SFTP credentials). Up to 6 officers per entity, in a large LLC-property state.
  - The Texas Comptroller officers file (phase 2: account).
  - CA, TX SOS and GA (phase 3, paid).
- **Healthcare and professional-license owner files** (CMS) are the most reachable free people-to-business links not yet loaded.

### Gaps
- SAM.gov entity extracts (public V2; free API key, so phase 2) were not checked for point-of-contact names.
- State professional-licence bulk files were not surveyed. Examples: contractor boards, Florida DBPR, Texas TDLR, liquor licensing.
- The repo already has a `licenses.py` adapter; its coverage was not reviewed here.
- No new free state UCC bulk source was found beyond CO, CT and OR.

## 4. Deeds, mortgages and liens statewide: which free bulk recorder or transfer files exist?

### Takeaway
No free statewide recorder index was found for any state. The closest free statewide substitutes are transfer-tax or sales-disclosure files, and most are already loaded: NJ SR1A, IL PTAX/MyDec, IN DLGF, MD SDAT, VT PTTR and MN eCRV. Wisconsin's DOR RETR files are the best unloaded candidate: statewide, monthly, and possibly with party names, but unverified. Washington data carries a statutory ban on commercial use of lists of individuals.

### Cited Findings
- **Wisconsin DOR RETR.**
  - DOR posts monthly historical RETR files. Records older than five years must be requested from county offices.
  - In January 2026 the system moved into "My Tax Account" (MTA), with "a more robust, user-friendly public search" and "more options to download historical files".
  - The old data page now redirects to `tap.revenue.wi.gov/RETRHistoric`.
  - DOR's layout notes list grantor state, ZIP, grantor type and a grantor/grantee relationship field. Whether names are included was not confirmed.

  — [WI DOR RETR data home](https://www.revenue.wi.gov/Pages/ERETR/data-home.aspx); [DOR notice 2026-01-26](https://www.revenue.wi.gov/Pages/SLF/COTVC-News/2026-01-26.aspx); [DOR notice 2026-02-24](https://www.revenue.wi.gov/Pages/SLF/Assessor-News/2026-02-24.aspx); [XML schema change 2024](https://www.revenue.wi.gov/Pages/SLF/COTVC-News/2024-07-25c.aspx)
- **Illinois MyDec.** The data files moved to `data.illinois.gov` in June 2025. They cover 2013 to present and update weekly. The repo already loads `il.ptax.transfers`. — [IDOR MyDec data files](https://tax.illinois.gov/localgovernments/property/mydecdatafiles.html); [REPO docs/gaps.md]
- **Maryland SDAT open data (statewide).** It carries the last three transfers per parcel: grantor name, date, consideration, mortgage amount and grantor deed liber/folio. Already loaded as `md.sdat.transfers_1..3`. — [ed4q-f8tm metadata](https://opendata.maryland.gov/api/views/ed4q-f8tm.json)
- **King County, WA (Assessor data download).**
  - Users must acknowledge RCW 42.56.070(9), which "prohibits the use of lists of individuals for commercial purposes", defined as intending "that the list will be used for general business purposes". The page says "I understand that I may be liable".
  - The Assessor's property detail carries sales history from the mid-1980s.
  - The Recorder's online index shows grantor/grantee only for 1976 to 1991-07-31.

  — [King County Assessor data download](https://info.kingcounty.gov/assessor/DataDownload/default.aspx); [King County recorded documents](https://kingcounty.gov/ru-ru/dept/executive-services/data-information-services/archives/find-it-in-archives/recorded-documents)
- **Philadelphia open data.** Real estate transfers with grantor and grantee per transaction. Already loaded as `pa.philadelphia.rtt`. — [OpenDataPhilly real estate transfers](https://opendataphilly.org/datasets/real-estate-transfers/)
- **Recorder bulk elsewhere.**
  - Already loaded: NYC ACRIS real and personal, Cook recorder 2011–2015 sets, MA statewide last sale.
  - Paid: Cook County Clerk transfer data $400/yr, Maricopa Recorder bulk $250/day, Harris County Clerk real-property data.

  — [REPO docs/gaps.md; judgment-sources.md]
- **Federal tax liens.** No free national bulk found. The CO and OR SOS UCC open data carries IRS liens. — [REPO judgment-sources.md]

### Inferences
- **WI RETR is the single best free candidate for adding a whole state's transfer history.** WI currently has no deeds layer. Verify first:
  - (a) whether the MTA download is anonymous or needs an account (an account makes it phase 2);
  - (b) whether grantor/grantee names are in the file.

  Without names it still gives parcel-level sale date and price, useful for transfer badges if it joins to the loaded WI statewide parcel ids.
- **Washington.** Treat bulk lists of individuals from WA agencies (King County Assessor, WA courts) as off-limits for this commercial use until a lawyer reads RCW 42.56.070(9). That includes the loaded WA statewide parcels if they came from an agency list request. Flag for the owner.
- **HMDA.** Per the brief it is tract-level only, with no names or addresses. It cannot attach a mortgage to a parcel, so it adds nothing to equity netting.

### Gaps
- WI RETR file fields were not confirmed (`RETRmlist.pdf` returned HTML), nor whether the MTA historical download needs a login.
- The King County sales-file columns (seller/buyer names) were not confirmed this session.
- Not checked: other state transfer files (WA DOR REET affidavit data, IA DOR declarations of value, MI property transfer affidavits, GA PT-61).
- Not checked: Massachusetts registries (masslandrecords) and the DC Recorder of Deeds for bulk terms.

## 5. Homestead and exemptions: which statewide assessor files carry an exemption flag?

### Takeaway
Two loaded statewide files already carry homestead-type fields that are not mapped: NY (exemption codes, STAR) and MD (Homestead Qualification Code plus Owner Occupancy Code). Mapping them is the cheapest gaps-table gain in this research. NY's STAR exemption closed to new applicants in 2016, so the roll undercounts owner-occupants who bought after 2016.

### Cited Findings
- **NY local rolls.** `exemption_code_1` through `exemption_code_10`, each with an application number and county/city/school amounts, on 4.7M parcels outside NYC. Last updated 2026-11-19. — [data.ny.gov 7vem-aaz7 metadata](https://data.ny.gov/api/views/7vem-aaz7.json)
- **NY STAR codes.** Code 41854 is Basic STAR, RPTL §425(3). — [ORPTS assessor manual §4.25](https://www.tax.ny.gov/research/property/assess/manuals/vol4/pt1/sec4_01/sec425.htm)
- **NY STAR closure.** "Beginning with the assessment rolls used to levy school taxes for the 2016-2017 school year, the current STAR exemption program will be closed to new applicants". New applicants get a state credit (check or direct deposit) instead. Existing exemption holders keep it and can upgrade to Enhanced. — [NY 2016-17 budget summary of provisions](https://www.tax.ny.gov/pdf/stats/sumprovisions/Summary_of_Provisions-2016-17_FINAL.pdf); [DTF STAR assessor guide](https://www.tax.ny.gov/pit/property/star/assessorguide.htm)
- **MD fields.** Homestead Qualification Code (HOMQLCOD) and Date (HOMQLDAT), Owner Occupancy Code (OOI), and exempt classes and percentages; public domain. — [ed4q-f8tm metadata](https://opendata.maryland.gov/api/views/ed4q-f8tm.json)
- **MD semantics.** Homestead credit status is visible in SDAT's Real Property search. An owner-occupancy code that marks a rental makes the property ineligible. — [SDAT homestead](https://dat.maryland.gov/realproperty/Pages/Maryland-Homestead-Tax-Credit.aspx)
- **States with homestead mapped today:** CA, DC, FL, HI, IA, ID, LA, MI, MN, OH, PA, SC, SD, TX, WA. NY and MD are not among them. — [REPO docs/gaps.md]

### Inferences
- **Store the raw codes and definitions:**
  - NY: `exemption_code`, `exemption_amount`.
  - MD: `HOMQLCOD`, `HOMQLDAT`, `OOI`.

  Let a saved query derive "homestead on roll". For NY, a missing STAR code after 2016 does not mean "not owner-occupied". Record that as a documented limitation, not as a false flag.
- The MD Homestead Tax Credit is a cap on assessment increases, not a creditor exemption. The NY STAR exemption is a school-tax exemption. Both are evidence of owner-occupancy, not of a homestead protected from execution. This matches the CLAUDE.md rule: flag, never subtract.

### Gaps
- Not confirmed: the code for Enhanced STAR (believed 41834) and the HOMQLCOD value list. Read the ORPTS code list and the MD "Fields Reference" PDF before mapping.
- NYC (DOF exemption datasets) was not checked.
- No other statewide file with an exemption flag was surveyed this session. Candidates to check: IN DLGF deduction files, NJ MOD-IV, GA, TN Comptroller.

## 6. Addresses and identifiers for deterministic matching

### Takeaway
Use the Overture addresses theme as the national address-point layer, filtered per row on its `license`. It already folds in NAD and OpenAddresses-derived sources, and the repo already ingests Overture. Use the Census Geocoder batch API for deterministic standardization and tract/block of debtor addresses. HUD's ZIP crosswalk and OpenAddresses' batch site both need a free account or token (phase 2). USPS ZIP+4 is not free. RESO UPI is a standard, not a dataset.

### Cited Findings
- **Overture addresses.** Over 175 sources with per-source permissive licences and a per-record `license` property. NAD is included. Overture replaces some NAD coverage with direct sources (for example NYC Open Data). — [Overture addresses guide](https://docs.overturemaps.org/guides/addresses/); [Overture attribution](https://docs.overturemaps.org/attribution)
- **NAD.** Release 19 has 90M records. State participation is voluntary and incomplete; the participation map is dated June 2025. It comes as a file geodatabase and a text file on data.gov. — [USDOT NAD](https://www.transportation.gov/gis/national-address-database); [NAD FGDB](https://catalog.data.gov/dataset/national-address-database-nad-file-geodatabase)
- **OpenAddresses.**
  - The batch site needs a token. A shared default token exists, but heavy users are told to create their own account.
  - Licences are per source, and pipeline output "is not relicensed". Metadata and the source list are CC0.

  — [Pelias openaddresses README](https://unpkg.com/pelias-openaddresses@6.6.0/README.md); [openaddresses/batch GitHub](https://github.com/openaddresses/batch)
- **Census Geocoder.** Batch up to 10,000 records per file (5 MB). There are `locations` and `geographies` endpoints, and benchmark names follow `Public_AR_Current`. — [Census Geocoder docs](https://www.census.gov/programs-surveys/geography/technical-documentation/complete-technical-documentation/census-geocoder.html); [Geocoding Services API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)
- **HUD-USPS ZIP crosswalk API.**
  - Requires a HUD User account and a bearer token created after login. The base URL is `huduser.gov/hudapi/public/usps`.
  - The files "remain available to all users".
  - The separate USPS vacancy (NCWM) API is restricted to government, education and non-profit users.

  — [HUD User crosswalk API](https://www.huduser.gov/portal/dataset/uspsncwm-api.html); [HUD USPS crosswalk app](https://huduser.gov/apps/public/uspscrosswalk/home)
- **Address parsers.** The repo's no-AI blocklist already bans the trained-model parsers usaddress, probablepeople, postal/pypostal and crfsuite. — [REPO ci/blocklist.toml lines 23–43]

### Inferences
- The Census geocoder interpolates on TIGER address ranges, so it is deterministic: same input, same output. It is compliant with the no-AI rule.
- Address points (Overture/NAD) give an exact-match key (normalized number + street + ZIP) for the "same address" grade-A rule. They also let unit-level addresses resolve to a parcel by point-in-polygon on loaded parcel geometry.
- HUD's crosswalk adds little over TIGER tract/ZCTA joins for this use. Skip it unless ZIP-to-county apportioning is needed.

### Gaps
- The NAD licence and disclaimer text were not read.
- The Overture address count for the US and the share of records with each licence were not measured.
- Not confirmed: whether HUD crosswalk files can be downloaded without login.
- The RESO Universal Property Identifier was not researched beyond noting that it is a standard.

## 7. Deaths, estates and probate

### Takeaway
No free bulk death index with identifiers was found. Probate indexes are search-only per county, or sold (Orange County CA index CDs at $50). Placer County CA publishes six-monthly index files back to 2018; whether they are free was not confirmed. The repo already loads Cook County Medical Examiner death lists and Vermont probate calendars. Treat probate as phase 2.

### Cited Findings
- **Connecticut Probate.** Case lookup for decedent estates from 2011-01-05 to present, search only. — [CT Probate case lookup](https://www.ctprobate.gov/case-lookup)
- **Franklin County OH Probate.** A general case index search, web only. — [Franklin County Probate general case index](https://probate.franklincountyohio.gov/record-search/general-case-index)
- **Orange County CA Superior Court.** Sells case index data on CDs at $50 each. — [OC Courts order case indexes](https://www.occourts.org/online-services/order-case-indexes)
- **Placer County CA Superior Court.** Index files are produced every six months, each covering the prior six months, back to 2018. — [Placer court case index files](https://www.placer.courts.ca.gov/general-information/court-case-index)
- **King County WA Superior Court.** An index of microfiche-era probate and civil records (historical) on data.gov. — [catalog.data.gov superior court records from microfiche](https://catalog.data.gov/dataset/superior-court-records-from-microfiche)
- **Already in the repo:** a Cook County death-list flag (built 2026-12-01 as a warning) and `vt_probate_calendars.py`. — [REPO docs/death_flag_proposal.md]

### Inferences
- A death list without date of birth or address cannot identify a debtor; the repo's Cook analysis shows 242 of 247 shared names are two words. Any new death or probate source should be judged first on whether it carries an address or DOB. Probate case indexes carry a decedent name and often a filing date, but rarely an address.

### Gaps
- SSA Death Master File access rules were not re-verified this session. It is understood to need NTIS certification and fees, which makes it phase 3.
- Not found: a free statewide probate bulk file for any state.

## 8. What is phase 2 (scrape/login/request) and phase 3 (paid, for reference)?

### Takeaway
Most of the remaining volume, for judgments, Florida officers and Wisconsin transfers, sits behind a published or free login, an application, or a records request. List these for the owner rather than acting, per the phased sourcing order.

### Cited Findings

**Phase 2 (login, account, application, scrape or records request):**

| Source | What it needs | Payoff | Citation |
|---|---|---|---|
| Florida Sunbiz quarterly/daily | SFTP with published credentials | Up to 6 officers plus RA for every FL entity | [REPO business-registry-sources.md] |
| Texas Comptroller FTOFFDIR | data-secure.comptroller.texas.gov account | Officers of all TX franchise taxpayers | [REPO business-registry-sources.md] |
| Harris County District Clerk Public Datasets | Possibly a free login | Large civil datasets | [hcdistrictclerk.com Public Datasets](https://hcdistrictclerk.com/common/e-services/PublicDatasets.aspx) |
| Broward Official Records FTP index | Free status unverified; host blocked here | Daily recorded judgments and liens | [Broward index files](https://www.broward.org/RecordsTaxesTreasury/Records/Pages/IndexFiles-Completed.aspx) |
| Wisconsin RETR historical files | Possibly an MTA account | Statewide transfers | [WI DOR notice 2026-01-26](https://www.revenue.wi.gov/Pages/SLF/COTVC-News/2026-01-26.aspx) |
| virginiacourtdata.org un-anonymized | Account; eligibility limited to journalists, non-profits, research and government | Named VA civil cases through 2024 | [virginiacourtdata.org](https://virginiacourtdata.org/) |
| Georgetown CJDC | Researcher application; currently closed | Eviction and consumer-debt cases | [CJDC](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/) |
| HUD-USPS ZIP crosswalk | Free account and token | ZIP to tract/county | [HUD User API](https://www.huduser.gov/portal/dataset/uspsncwm-api.html) |
| OpenAddresses batch | Token or account | Address points | [Pelias README](https://unpkg.com/pelias-openaddresses@6.6.0/README.md) |
| MN SOS bulk; KY SOS bulk | Registered account or subscriber agreement; free for non-commercial use only | Entity filings | [REPO business-registry-sources.md] |
| Indiana courts bulk; WA AOC; AK Admin R. 37.8 | Application or discretion | Court cases | [REPO judgment-sources.md] |
| Ohio Common Pleas (Franklin, Cuyahoga, Hamilton) data files | Public-records request | Civil and judgment dockets | [REPO judgment-sources.md §Ohio] |
| CT Probate, Franklin OH Probate | Search portals | Decedent estates | [CT Probate](https://www.ctprobate.gov/case-lookup); [Franklin Probate](https://probate.franklincountyohio.gov/record-search/general-case-index) |

**Phase 3 (paid, for reference):**
- **OpenCorporates** commercial, non-share-alike licence. — [OpenCorporates terms](https://opencorporates.com/terms-of-use-2/)
- **MD District Court** civil judgments: $2,775 plus $500 per update. — [REPO]
- **NC AOC** extracts: paid, with a $5,000 bond. — [REPO]
- **WI WCCA** REST subscription. — [REPO]
- **PA AOPC** hourly or per-file fees; **Philadelphia FJD** $85/hour plus $300 per report. — [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/FJD-Public-Access-Policy-with-Exhibits-and-Fee-Schedule.pdf)
- **Maricopa** Justice Courts $33/month; Maricopa Recorder $250/day. — [REPO]
- **Cook County Clerk** transfers $400/yr. — [REPO]
- **Miami-Dade Clerk** $80, then $110 per folder per month. — [REPO]
- **SOS bulk:** CA bizfile (price not found), TX SOS $1,350, GA $1,000 plus monthly, NC $2,750 in year one, WY $10,200/yr. — [REPO business-registry-sources.md]
- **Orange County CA** probate index CDs, $50 each. — [OC Courts](https://www.occourts.org/online-services/order-case-indexes)

### Inferences
Phase 2 ranked by payoff:
1. Sunbiz: Florida officers, the largest LLC-property state.
2. TX Comptroller officers.
3. Harris District Clerk datasets.
4. Broward OR FTP.
5. WI RETR, if login-gated.

Virginia Court Data's un-anonymized tier is likely unavailable to a commercial debt buyer because of its eligibility list.

### Gaps
- No phase 2 terms were read in full this session (Sunbiz SFTP, Comptroller, Harris).
- Phase 3 prices come from the repo's 2025-11 research and may have changed.
