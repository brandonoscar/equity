# Free public data sources for the Southeast (VA, WV, NC, SC, GA, FL, AL, MS, TN, KY): what exists, what the repo already has, and what is still missing

Scope and method. The repo inventory comes from `config/**` (file names by state prefix, `config/counties/<FIPS>.yaml`, `config/states/*.yaml`, `config/sources.yaml`), the adapter IDs in `src/equity/adapters/**`, `docs/gaps.md`, and `docs/sources/*.md`. The web research ran on 2026-12-01. "Verified" means fetched or downloaded in this session. "Repo doc" means a claim already in `docs/sources/` or `reports/`. Anything I could not confirm is under Gaps. Robots.txt was fetched on 2026-12-01 for the hosts named below. Abbreviations: OR = official records, TPP = tangible personal property, RA = registered agent.

## Per state: which free sources exist per category, and which are already in config/?

### Takeaway
The repo's Southeast coverage is mostly parcels plus local tax-delinquency and code-lien layers. Every one of the 10 states has a parcel source, but most do not cover the whole state. There are free official-records indexes only for three Florida counties (Hillsborough, Hernando, Putnam) and state court civil data only for three Florida counties. For SE states the repo has **no** business registry, UCC, probate, mechanic's-lien, child-support or HOA-lien source. The free bulk sources still missing are mainly county or state tax files (Hamilton TN, FL DOR SDF/NAP, KY clerk certificate lists, AL DOR transcripts), license lists (VA DPOR) and a few city or county code layers. For liens, judgments, UCC and probate, almost every Southeast state is either paid or per-search only.

### Cited Findings

**What the repo already has (inventory, 2026-12-01)**
- Parcel sources: statewide FL (`config/states/fl.yaml`, Florida_Statewide_Cadastral), NC (`config/states/nc.yaml`, NC OneMap), MS (`config/states/ms.yaml`, MARIS Aug 2024), TN (`config/states/tn.yaml` land use, plus `tn_owners.yaml` Comptroller "Public Use" owners for 86 counties) and WV (`wv.statewide.parcels` in `config/sources.yaml`). The other states are covered county by county. AL has 16 counties (01003…01125). GA has 14 (Bartow, Bibb, Chatham, Cherokee, Clarke, Clayton, Cobb, DeKalb, Dougherty, Forsyth, Fulton, Gwinnett, Lowndes, Richmond). KY has 4 (Boone, Campbell, Kenton, Pendleton). SC has 13 (Beaufort, Berkeley, Charleston, Dorchester, Georgetown, Greenville, Horry, Lancaster, Lexington, Pickens, Spartanburg, Sumter, York). TN has 5 county files (Davidson, Hamilton, Rutherford, Washington, Williamson). VA has 22 counties and cities. — [docs/gaps.md](/home/user/equity/docs/gaps.md); `config/counties/`
- Per [coverage_notes.yaml](/home/user/equity/config/coverage_notes.yaml): VA's statewide VGIN layer has no owner names and its robots.txt disallows `/arcgis/`; Fairfax, Arlington, Chesapeake, Hampton and Poquoson publish no owner names. KY's statewide layer is for state agencies only, and the free Louisville (LOJIC) and Lexington layers lack owners. The Shelby TN owner service needs a token or a Cloudflare challenge, and Knox (KGIS) returns 401.
- Liens, tax and debt sources by state (`config/liens/`, `config/deeds/`, `config/recorders/`, `config/courts_state/`):
  - **VA**: Fauquier, Virginia Beach, Norfolk and Richmond delinquent taxes; Fairfax real-estate sales and building records; Virginia Beach property sales and permits; Norfolk transfers, permits and code violations; Lynchburg permits, last sale and code violations.
  - **WV**: `wv.statewide.delinquent`, `wv.bluefield.tax_delinquent`, and the Monongalia assessor (ArcGIS plus ParcelWeb HTML).
  - **NC**: Pitt and Guilford delinquent taxes, Buncombe unpaid bills, Charlotte municipal liens, Mecklenburg and Raleigh permits.
  - **SC**: York tax sale, Horry delinquent tax sale, Beaufort delinquent taxes, Spartanburg and York last deed.
  - **GA**: Albany, Augusta-Richmond, DeKalb and Gwinnett delinquent taxes; DeKalb excess funds and surplus property; Fulton superior court pending civil cases.
  - **FL**: DOR tax warrants (`fl.dor.tax_warrants`) and Broward tax certificates. Code, building and waste liens and judgments for Miami-Dade (5 layers), Lee nuisance liens and surplus lands, Orlando code cases and permits, Cape Coral permits, and Orange tax-deed sales. Official-records daily indexes for Hillsborough, Hernando and Putnam, plus Hillsborough, Hernando and Citrus civil court data and Hillsborough garnishments.
  - **AL**: Madison, Houston and Lauderdale last deed.
  - **MS**: Harrison tax-sale parcels and tax sale 2026.
  - **TN**: Rutherford last sale; Nashville building, trade and short-term-rental permits.
  - **KY**: Louisville metro foreclosures, code final orders and short-term rentals.
- Licenses and identifiers in the repo:
  - Licenses (`config/licenses/`): FL DBPR (4 lists), FL FWC recreational and commercial licenses, Orlando and Gainesville business tax receipts, Orlando short-term rentals, Norfolk and Richmond VA business licenses, Columbia SC business licenses.
  - Voter-file adapters `fl.dos.voter_file`, `ms.sos.voter_file` and `nc.sbe.voter_file` exist in code.
  - `nc.raleigh.uncashed_checks` is a person list.
  — `src/equity/adapters/voter_files.py`; `config/person_lists/`
- Federal coverage: ECF bankruptcy RSS for every SE federal court is in [courts.yaml](/home/user/equity/config/courts.yaml). For SE states, `config/business/` holds nothing (it has only CO, CT, IA, NY, OR, PA, RI), and so do the UCC, probate and mechanic's-lien categories. — `config/business/`

**Virginia, missing sources**
- **Licenses (missing, free bulk).** DPOR regulant lists are free tab-delimited `.txt` files, one per license type (e.g. `…/Regulant%20List/0401__crnt.txt` for architects). They are updated every 5 business days (page updated 2026-11-30). Phone numbers are excluded, and the page does not list the other columns. — [DPOR Regulant Lists](https://www.dpor.virginia.gov/RegulantLists)
- **Court civil cases (missing).** virginiacourtdata.org has bulk compressed CSVs for Circuit Civil and District (GDC) Civil cases, current through hearings at the end of 2024 (last updated 2025-04-04). Fairfax and Alexandria circuit courts are absent. Public files are **anonymized**: names, case numbers and DOB are removed. Un-anonymized data needs an account and is limited to journalists, nonprofits, researchers and government. — [virginiacourtdata.org](https://virginiacourtdata.org/)
- **Court case lookup.** The official GDC Online Case Information System is a per-case search by name, case number or hearing date, with no bulk export. — [VA GDC](https://courts.state.va.us/courts/gd/home)
- **Business registry and UCC.** Both are in SCC CIS. Robots.txt on cis.scc.virginia.gov and www.scc.virginia.gov disallows `/` (checked 2026-11-25). — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- **Records requests.** VA clerks charge up to $2 per transaction plus per-image fees for remote access, and VFOIA is limited to citizens. — [repo: Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md), citing [Va. Code § 17.1-276](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-276/)

**West Virginia, missing sources**
- **Business registry.** WV SOS bulk data is a paid monthly account, listed at $25 plus $0.05 per record (not verified). — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md); [WV file descriptions](https://apps.wv.gov/SOS/BulkData/Forms/FileDescriptions.aspx)
- **Recorder.** No WV recorder bulk source was found. — [repo: recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)

**North Carolina, missing sources**
- **Court data (AOC).** The AOC sells bulk court data only through the Remote Public Access (RPA) extract licence: a $495 setup fee if no historical extract is bought, plus a $5,000 performance bond. RPA online access costs $495 to connect plus $0.21 per transaction. — [NCcourts RPA extract](https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access); [RPA online](https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access)
- **Why the AOC can charge.** The AOC database is governed by G.S. 7A-109(d), not the Public Records Act (*LexisNexis v. NC AOC*). — [UNC SOG blog](https://canons.sog.unc.edu/2015/08/aoc-database-is-not-subject-to-the-public-records-law/); [NC Supreme Court opinion](https://nccourts.gov/documents/appellate-court-opinions/lexisnexis-risk-data-mgmt-inc-v-nc-aoc)
- **Business registry.** NC SOS data subscriptions cost $750 setup plus $2,000 a year, and scripted searching is banned (not verified). — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- **Wake real estate data file.** It is a daily file with ownership, sale and deed book/page, but `services.wake.gov` answered 403. — [repo: blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- **Code enforcement, Charlotte (candidate).** Charlotte publishes an "HNS/CodeEnforcementCasesAll" ArcGIS MapServer. I did not check whether it duplicates `nc.charlotte.municipal_liens` or whether it carries owner names. — [gis.charlottenc.gov item](https://gis.charlottenc.gov/arcgis/rest/services/HNS/CodeEnforcementCasesAll/MapServer/info/iteminfo?f=pjson)
- **Mechanic's liens.** In NC, claims of lien on real property are filed with the clerk of superior court (judgment docket), not the register of deeds. — [repo: Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md)

**South Carolina, missing sources**
- **State tax liens.** The SCDOR top-delinquent list says every listed taxpayer has a filed lien, but the list is served by MyDORWAY (`mydorway.dor.sc.gov`), which was proxy-blocked. — [repo: blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md); [SCDOR news](https://dor.sc.gov/news/scdor-updates-top-delinquent-taxpayer-lists-january-2026)
- **Business registry.** SC SOS bulk data was $12,000 a year (a 2015–19 figure). — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- **Court index.** The SC Judicial Public Index host (`publicindex.sccourts.org`) answered robots.txt with HTTP 400, so it counts as disallowed. — fetched 2026-12-01
- **Recorder.** No SC recorder bulk source was found. — [repo: recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)

**Georgia, missing sources**
- **GSCCCA lien index.** The lien index covers liens filed in all counties since at least 2004-01-01 and can be searched by county, region or statewide. It is free only on terminals in clerk offices. Online access is by subscription, single-use or limited-use, and the prices were not shown. — [GSCCCA lien index](https://gsccca.org/learn/search-systems/lien-index); [GSCCCA service descriptions](https://account.gsccca.org/ServiceDescriptions.asp)
- **GSCCCA UCC, deeds and PT-61.** All are subscription only. — [GSCCCA UCC](https://www.gsccca.org/learn/projects-programs/ucc-system); [repo: recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)
- **Business registry.** GA SOS bulk data costs $1,000 one-time plus a monthly fee and a signed agreement (not verified). — [georgia.gov bulk corporations data](https://georgia.gov/bulk-corporations-data)
- **Code enforcement, DeKalb (candidate).** DeKalb County publishes a `Code_Enforcement_Cases` ArcGIS MapServer that is not in config. My field query this session failed to parse, so whether it carries owner names is unknown. — [DeKalb GIS](https://gis.dekalbcountyga.gov/arcgis/rest/services/Applications/Code_Enforcement_Cases/MapServer/layers)

**Florida, missing sources**
- **FL DOR property tax files (NAL, SDF, NAP).** DOR's data portal publishes the NAL (real property roll), SDF (sale data file) and NAP (tangible personal property roll: name, address, property) as CSV, plus GIS shapefiles. There is no fee and no login. The page says "There are no restrictions on the use of tax rolls or public records unless specified here." Owner records exempt under § 119.071 are excluded. Preliminary rolls are posted July 1, initial final rolls in October, and final rolls after certification. Only the current version is posted, and prior years are by request. — [FL DOR data portal](https://floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx); [Tax Roll Data Files directory](https://floridarevenue.com/property/dataportal/Pages/default.aspx?path=/property/dataportal/Documents/PTO%20Data%20Portal/Tax%20Roll%20Data%20Files); [2026 NAL/SDF/NAP user guide](https://floridarevenue.com/property/dataportal/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf)
  - Robots.txt on floridarevenue.com lists only specific `/_layouts/`-type and fuel-list paths in the block shown. The data portal path was not disallowed in what I saw. — fetched 2026-12-01
- **Miami-Dade clerk.** Bulk data is paid: the Official Records image FTP costs $420/month. A clerk "developers" page exists but returned 503. — [Miami-Dade Clerk commercial data services](https://www.miamidade.gov/clerk/commercial-data-services.page); [developers](https://www2.miamidadeclerk.gov/developers)
- **Palm Beach clerk.** The clerk runs an Electronic Distribution Index Service: a single daily file of verified documents, kept at least 45 days. Pricing was not visible, and the page and robots.txt returned 403. — [Palm Beach EDIS](https://www.mypalmbeachclerk.com/records/official-records/electronic-distribution-index-service)
- **Broward clerk.** Broward sells Official Records FTP files (index plus images). Price was not shown. Broward robots.txt allows `*` but disallows several AI crawlers by name. — [Broward bulk data files](https://www.broward.org/RecordsTaxesTreasury/Records/Pages/IndexFiles-Completed.aspx)
- **Lake clerk.** The subscription fee conflicts between pages: $75 setup plus $275/year versus $60 plus $850/year. — [Lake clerk subscribers](https://lakecountyclerk.org/subscribers)
- **Sunbiz bulk data.** Sunbiz quarterly and daily files (corporations with up to 6 officers plus the RA) are free. They are delivered through `sftp.floridados.gov` with a published shared username and password. `dos.fl.gov` answered 403 here. — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md); [Sunbiz data downloads](https://dos.fl.gov/sunbiz/other-services/data-downloads/)
- **Probate notices.** Florida's statewide public-notice site must be searchable by party name under Fla. Stat. 50.0211, but it is search only, with no bulk file. — [repo: blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md); [Fla. Stat. 50.0211](https://www.flsenate.gov/Laws/Statutes/2022/0050.0211)

**Alabama, missing sources**
- **ALDOR state inventory transcripts.** ALDOR publishes a weekly PDF per county of tax-delinquent land in state inventory ("transcripts"); Jefferson is split into Bessemer and Birmingham files. They contain no property street address. ALDOR also has a search by county, CS number, parcel or person's name. The two transcripts I downloaded (counties 04 and 37, dated 11/25/2026) were header-only 2.6 KB PDFs. ALDOR robots.txt disallows only `/wp-admin/`. — [ALDOR tax-delinquent property](https://www.revenue.alabama.gov/property-tax/tax-delinquent-property-and-land-sales/); fetched 2026-12-01
- **Business registry.** The AL SOS "Business Downloads" page holds forms and a registered-agent PDF only. — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)
- **Records requests.** AL records requests require Alabama domicile. — [repo: Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)

**Mississippi, missing sources**
- **MS DOR State Tax Lien Registry.** The registry is at `www.liens.ms.gov` and searches by lien number or debtor name (narrowed by city or county). It lists **all** state tax liens enrolled since 2015-01-01 for any DOR-administered tax, and it is "a public site… searched by anyone at any time". Liens do not identify a parcel, and administratively cancelled liens are not displayed. — [MS DOR State Tax Lien Registry](https://www.dor.ms.gov/news/state-tax-lien-registry); [35 Miss. Code R. 1-06](https://law.cornell.edu/regulations/mississippi/title-35/part-1/chapter-06)
- **SOS Tax-Forfeited Inventory.** A map view was added in May 2025. Applying needs an account. There were about 6,960 tax-forfeited parcels statewide, 1,651 in Hinds. County lists are available by phone. — [MS SOS public lands](https://sos.ms.gov/node/70); [MS SOS May 2025 news](https://sos.ms.gov/node/1763); [Clarion Ledger via Yahoo](https://www.yahoo.com/news/articles/mississippi-counties-most-tax-forfeited-201013399.html)
- **Business registry.** The SOS "Business Reports" tool exports Excel from a search UI, so it is not a bulk feed. — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md)

**Tennessee, missing sources**
- **Hamilton County (Chattanooga) downloads.** Free, no login, refreshed this week. — [Hamilton County Download Records](https://www.hamiltontn.gov/DownloadRecords.aspx); fetched 2026-12-01
  - *Trustee delinquent tax file*: text and CSV, about 20 MB, "Last updated 12/1/2026" ([CSV zip](https://www.hamiltontn.gov/_downloadsTrusteeDelinquent/CTRUDELQCSV.zip), [layout PDF](https://www.hamiltontn.gov/_downloadsTrusteeDelinquent/CTRUDELQ.PDF)). The layout lists Owner Name 1 and 2, Property Address, Municipal Amount, County Amount and Mortgage Company Name.
  - *Assessor export*: about 22 MB, updated 11/28/2026 ([CSV zip](https://www.hamiltontn.gov/_downloadsAssessor/AssessorExportCSV.zip)). The layout lists OwnerName1–3, the full mailing address and sales information.
  - *Current tax-roll file*: CBIL2026.ZIP, updated 9/22/2026.
  - Hamilton robots.txt allows `/` for `*`.
- **Memphis code enforcement.** Memphis code-enforcement service-request layers are on `maps.memphistn.gov` (e.g., "All Code SR", EE Notice of Violation Reports). The "Tolemi_Feed" service returned **499 Token Required**. The host's robots.txt returned 404, which the repo's own rule (see `docs/sources/gap-states.md`) treats as disallowed only when it is unreachable, not when it is missing. — [Memphis All Code SR](https://maps.memphistn.gov/hosted/rest/services/PublicWorks/Code_POC/MapServer/0); [EE NOV reports](https://maps.memphistn.gov/mapping/rest/services/PublicWorks/Code_EnvEnf_Services_Prod/MapServer/15)
- **Trustee delinquent lists elsewhere.** Publishing the delinquent list is at each county trustee's discretion (one or more newspapers). — [CTAS](https://www.ctas.tennessee.edu/eli/delinquent-tax-deputies-and-delinquent-tax-list)
- **Business registry and UCC.** TN SOS business data is paid (a vendor cites $1,000). The TNBEAR UCC "DBDownload" page exists but returned 503. — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md); [TNBEAR DBDownload](https://TNBEAR.TN.gov/UCC/Ecommerce/DBDownload.aspx)

**Kentucky, missing sources**
- **Jefferson County Clerk (Louisville) delinquent taxes.** The clerk posts a delinquent-property listing and a TDDP (bills not extended) XLSX, and distributes bulk purchase files by FTP (price not seen). Past listings carry bill number, parcel ID, tax year, property address and amount due. The sheriff hands over the list each April 15. Bidders register with KY DOR 60 days before a sale and pay $5 per bill (priority list) or $10 per bill (lottery). Robots.txt disallows only a few CMS paths. — [Jefferson Clerk Delinquent Taxes](https://www.jeffersoncountyclerk.org/Legal-Records/Delinquent-Taxes); [FTP instructions](https://www.jeffersoncountyclerk.org/Legal-Records/Delinquent-Taxes/FTP-Instructions); [2025 listing](https://jeffersoncountyclerk.org/jefferson-county-delinquent-property-listing/)
- **Other KY clerks.** Clerks post certificate-of-delinquency lists before sales; Anderson County updates weekly from one month before the sale. — [Anderson Co. Clerk](https://andersoncountyclerk.ky.gov/Pages/Delinquent-Taxes.aspx); [Woodford Co. Clerk](https://woodfordcountyclerk.ky.gov/?p=151)
- **Business registry.** KY SOS bulk data is free for non-commercial users with a subscriber agreement, and $2,000/month for commercial business records. — [repo: business-registry-sources.md](/home/user/equity/docs/sources/business-registry-sources.md); [KY SOS Bulk Data](https://www.sos.ky.gov/bus/Pages/Bulk-Data-Service.aspx)
- **Recorder.** Jefferson PVA sales reports are paid. — [repo: recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)

### Inferences
- **Category-by-category picture across the 10 states.** No state has a free bulk feed of private civil judgments, mechanic's liens, HOA liens, child-support liens, recorded federal tax liens or probate. In these states those records sit in clerk or register indexes that are paid (GSCCCA, Miami-Dade, Palm Beach, Broward, NC AOC), per-search only (VA, SC, MS DOR registry, FL public-notice site) or anonymized (virginiacourtdata.org). Hillsborough-style free daily OR files remain the Florida exception, and the repo already has Hillsborough, Hernando and Putnam.
- **Hamilton TN is the strongest new find.** It closes the TN gap where the repo noted Hamilton is absent from the Comptroller owner layer: owner names and mailing address from the assessor export, plus a named, dollar-valued delinquency list from the trustee.
- **FL DOR NAP.** NAP is the TPP roll, so it should add statewide business owner names and mailing addresses for TPP accounts. The repo's `fl.statewide.parcels` is a cadastral layer and does not carry NAP or SDF. This is an inference from the file name ("Name–Address–Property") and DOR's description; the columns were not opened this session.
- **FL DOR SDF.** SDF would give statewide sale dates, prices and (per the user guide's purpose) OR book/page for deed joins. Its columns were not opened this session.

### Gaps
- I could not verify these sources, so they need a direct check before use:
  - Fields and owner names in VA DPOR files.
  - Prices of GSCCCA subscriptions, Palm Beach EDIS, Broward FTP and the Jefferson KY FTP files.
  - Whether Sunbiz data downloads include Federal Lien Registration (Fla. Stat. 713.901) and UCC files: `dos.fl.gov` was 403.
  - Florida Secured Transaction Registry bulk UCC: no source found.
- I did not check these county and city candidates this session, so they are not listed as findings:
  - Delinquent or tax-sale lists for Fulton, Cobb, Mecklenburg, Wake, Durham, Charleston, Greenville, Richland, Jefferson AL, Shelby TN, Knox TN, Fayette KY, Duval FL, Pinellas FL and Palm Beach FL.
  - Open-data code-enforcement layers for Atlanta and Lexington.
  - Missing large-county parcel layers, notably Richland SC (45079), Henrico VA (51087), Jefferson KY owner names, and Mobile/Jefferson AL completeness.
- No reliable source was found for these, beyond "not public as bulk":
  - A free child-support lien list in any of the 10 states.
  - HOA-lien data anywhere (HOA liens appear only as recorded documents in OR indexes).
  - A free probate bulk index.
- I found no evidence of a public lien or warrant list from the VA, NC, GA, AL, TN or KY revenue departments. The absence is not confirmed by an official statement.

## Which missing sources are buildable now (free, no login, robots-allowed, bulk/API), and which are blocked and why?

### Takeaway
About eight missing sources look buildable now. In priority order: Hamilton County TN trustee delinquent CSV and assessor CSV; FL DOR NAP and SDF (and NAL for mailing addresses); VA DPOR regulant lists; Jefferson County KY clerk delinquent XLSX/listing and other KY clerk certificate lists (small, PDF or XLSX); ALDOR state-inventory transcripts (PDF, currently near-empty); DeKalb GA and Charlotte NC code-enforcement layers, once their fields are checked. Everything else in the lien, judgment, UCC and probate categories is blocked by fees, login, robots, anonymization or per-search-only access.

### Cited Findings
**Buildable now (free, no login, robots allows, bulk):**
| Priority | Source | State | Format | Names and addresses | Update | Evidence |
|---|---|---|---|---|---|---|
| 1 | Hamilton Co. Trustee delinquent tax file (`CTRUDELQCSV.zip`) | TN | CSV/fixed-width zip, about 20 MB | Owner 1 and 2, property address, county and municipal amounts, mortgage company | Updated 12/1/2026 (frequent) | [Hamilton downloads](https://www.hamiltontn.gov/DownloadRecords.aspx); [layout](https://www.hamiltontn.gov/_downloadsTrusteeDelinquent/CTRUDELQ.PDF) |
| 1 | Hamilton Co. Assessor export (`AssessorExportCSV.zip`) | TN | CSV zip, about 22 MB | Owner 1–3, full mailing address, sales | About every 30 days (11/28/2026) | [layout](https://www.hamiltontn.gov/_downloadsAssessor/AssessorExtractLayout.pdf) |
| 2 | FL DOR NAP (TPP roll), SDF (sales), NAL (real property roll) | FL | CSV per county; DBF also | NAL and NAP: owner name and mailing address; 119.071-exempt owners removed | Preliminary July, final October and after certification | [FL DOR portal](https://floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx) |
| 3 | VA DPOR regulant lists | VA | Tab-delimited TXT per license type | Licensee lists; columns not stated; no phones | Every 5 business days | [DPOR](https://www.dpor.virginia.gov/RegulantLists) |
| 4 | Jefferson Co. KY Clerk delinquent listing and TDDP XLSX | KY | XLSX/HTML; bulk by FTP purchase | Bill, parcel, property address, amount (past notices) | Annual (April) plus updates | [Jefferson Clerk](https://www.jeffersoncountyclerk.org/Legal-Records/Delinquent-Taxes) |
| 5 | ALDOR state-inventory transcripts | AL | PDF per county | Assessed-name search exists; PDF carries no street address | Weekly | [ALDOR](https://www.revenue.alabama.gov/property-tax/tax-delinquent-property-and-land-sales/) |
| 6 | DeKalb GA code-enforcement cases; Charlotte NC CodeEnforcementCasesAll | GA, NC | ArcGIS MapServer | Unknown (check fields) | Unknown | [DeKalb](https://gis.dekalbcountyga.gov/arcgis/rest/services/Applications/Code_Enforcement_Cases/MapServer/layers); [Charlotte](https://gis.charlottenc.gov/arcgis/rest/services/HNS/CodeEnforcementCasesAll/MapServer/info/iteminfo?f=pjson) |

**Blocked or not freely usable:**
| Source | State | Blocker | Evidence |
|---|---|---|---|
| GSCCCA lien, deed, UCC and PT-61 indexes (state tax executions, FIFAs, mechanic's liens, lis pendens) | GA | Paid subscription; free only at clerk-office terminals | [GSCCCA](https://gsccca.org/learn/search-systems/lien-index) |
| NC AOC court data (judgment docket, liens, special proceedings and estates) | NC | Paid licence: $495 setup, $5,000 bond, $0.21/transaction online; not a public record under G.S. 7A-109(d) | [NCcourts](https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access); [SOG](https://canons.sog.unc.edu/2015/08/aoc-database-is-not-subject-to-the-public-records-law/) |
| virginiacourtdata.org civil cases | VA | Public files anonymized (no names); identified data needs an account and a qualifying requester type | [VCD](https://virginiacourtdata.org/) |
| VA SCC business entities and UCC | VA | robots.txt `Disallow: /` | [repo doc](/home/user/equity/docs/sources/business-registry-sources.md) |
| VA GDC/Circuit online case info; SC Public Index; MS DOR Lien Registry (`liens.ms.gov`); FL statewide public-notice site | VA, SC, MS, FL | Per-search HTML only. SC robots.txt answered HTTP 400 (treated as disallowed). | [VA GDC](https://courts.state.va.us/courts/gd/home); [MS DOR](https://www.dor.ms.gov/news/state-tax-lien-registry) |
| SCDOR top delinquents (MyDORWAY) | SC | Host proxy-blocked here | [repo doc](/home/user/equity/docs/sources/blocked-alternatives.md) |
| Miami-Dade OR FTP; Palm Beach EDIS; Broward OR FTP; Lake subscriptions; Pinellas, Orange and Duval clerks | FL | Paid subscriptions ($420/mo Miami-Dade; Lake $275–$850/yr); Palm Beach 403; others need a request | [Miami-Dade](https://www.miamidade.gov/clerk/commercial-data-services.page); [Lake](https://lakecountyclerk.org/subscribers) |
| Sunbiz quarterly and daily | FL | Free, but a shared published SFTP login; repo policy question ("does a shared public credential count as a login") | [repo doc](/home/user/equity/reports/Data%20source%20gap%20analysis.md) |
| Business registries: GA ($1,000 plus monthly), NC ($750 plus $2,000/yr), SC ($12,000/yr), TN (paid), WV ($25 plus $0.05/record), KY (free non-commercial with agreement, $2,000/mo commercial), AL (none), MS (search export only) | all | Fee or agreement | [repo doc](/home/user/equity/docs/sources/business-registry-sources.md) |
| Memphis Tolemi feed | TN | Token required (HTTP 499) | fetched 2026-12-01 |
| Shelby and Knox TN owner layers; KY statewide parcels; VA VGIN | TN, KY, VA | Token or Cloudflare; agency-only; robots disallow | [coverage_notes.yaml](/home/user/equity/config/coverage_notes.yaml) |
| Wake NC real estate data file | NC | 403 | [repo doc](/home/user/equity/docs/sources/blocked-alternatives.md) |
| MS SOS tax-forfeited inventory | MS | Map and search with an account to apply; no bulk export confirmed | [MS SOS](https://sos.ms.gov/node/70) |

### Inferences
- **Hamilton fit.** Hamilton TN fits the repo's existing patterns: a zip/CSV bulk-file adapter like `federal/bulk_zip.py`, and a delinquency `liens` config like the other county tax-delinquent sources. It also supplies owner names for a county the Comptroller owner layer omits.
- **FL DOR NAP fit.** NAP is the cheapest statewide owner-address enrichment for businesses in the region, and it plausibly bridges to Sunbiz officers if the Sunbiz login question is resolved.
- **What tax lists can and cannot give.** Tax-delinquency and tax-sale lists are the only Southeast lien class that is reliably free and bulk. They give government-creditor debts tied to parcels, not private judgments. This matches the earlier repo conclusion in [More free judgment sources.md](/home/user/equity/reports/More%20free%20judgment%20sources.md).
- **Remaining routes.** For the paid or request-only classes (GA GSCCCA, NC AOC, FL clerks), the realistic routes are the records-request programme already ranked in `reports/Recorder data records laws by state.md` (FL #1, GA #4, NC #6, WV #7) or a budget decision.

### Gaps
- The DeKalb GA and Charlotte NC code layers need a field check (owner name, amount, lien status) before I can call them buildable.
- The ALDOR transcripts sampled this session were header-only, so their row volume is uncertain.
- The robots status for `maps.memphistn.gov` (404, i.e., no robots file) and `gis.charlottenc.gov` (404) should be confirmed against the repo's rule. The repo notes treat an *unreachable* robots.txt as disallowed; a 404 normally means allowed.
- The Jefferson KY FTP bulk purchase price and terms were not seen.

## State-specific limits (e.g., Florida public-records exemptions, Georgia GSCCCA paid lien index, NC AOC data licensing)?

### Takeaway
The binding Southeast limits are:
- **FL**: § 119.071 owner exemptions, which DOR strips from the rolls, and clerk subscription fees for bulk OR data.
- **GA**: the GSCCCA monopoly on statewide liens, UCC and deeds, paid online and free only on clerk-office terminals.
- **NC**: AOC data that falls outside the Public Records Act, sold under licence.
- **VA, KY, TN and AL**: residency or citizenship limits on records requests.
- **SC**: § 30-2-50's criminal bar on commercial solicitation with public-records personal data.
- **MS and FL**: DOR lien data that exists but only as per-search registries or $100k+ lists.

### Cited Findings
- **FL:**
  - DOR rolls exclude owner records exempt under § 119.071 (protected classes such as law enforcement and judges), and prior-year rolls are request-only "to protect exempt identifying information". — [FL DOR portal](https://floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx)
  - Chapter 119 sets duplication cost, with a special service charge only for "extensive" IT use. — [repo: Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md); [FL AGO](https://www.myfloridalegal.com/ag-opinions/records-imposition-of-special-service-charge)
  - FL DOR's free delinquent-taxpayer list covers only unsatisfied warrants or liens of $100k or more (the repo has `fl.dor.tax_warrants`). — [repo: More free judgment sources.md](/home/user/equity/reports/More%20free%20judgment%20sources.md); [FL DOR](https://floridarevenue.com/taxes/compliance/Pages/delinquent_taxpayer.aspx)
  - Mechanic's liens are coded under the generic `LN` doc type in FL clerk indexes, so they cannot be separated. — [repo: blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)
- **GA:**
  - Statewide liens since 2004, plus UCC, deeds and PT-61, are behind a GSCCCA subscription. Free access exists only on clerk-office terminals. — [GSCCCA](https://gsccca.org/learn/search-systems/lien-index)
  - O.C.G.A. § 50-18-71 requires export via existing programs in flat-file form, which is the hook for a request to an individual superior court clerk. — [repo: Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md); [§ 50-18-71](https://law.justia.com/codes/georgia/title-50/chapter-18/article-4/section-50-18-71/)
- **NC:**
  - The AOC database is not subject to the Public Records Act. Remote access is by paid licence under G.S. 7A-109(d), with a $5,000 bond for extracts. — [SOG](https://canons.sog.unc.edu/2015/08/aoc-database-is-not-subject-to-the-public-records-law/); [NCcourts](https://www.nccourts.gov/services/rpa-extract-access)
  - Journalists report that criminal extract data that used to be free now costs hundreds a month. — [NC Newsline](https://ncnewsline.com/briefs/journalists-transparency-advocates-call-on-aoc-to-make-certain-criminal-case-data-free/)
- **VA:**
  - VFOIA is for citizens only, and clerks' remote access costs up to $2 per transaction plus image fees. — [repo report](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
  - SCC robots.txt bars business and UCC scraping. — [repo doc](/home/user/equity/docs/sources/business-registry-sources.md)
  - The only free bulk court data is anonymized. — [VCD](https://virginiacourtdata.org/)
- **KY, TN, AL:**
  - The repo's request-law ranking scores KY (residents only; curable by registering a foreign entity), TN (citizens only; paid remote access is the route) and AL (domicile proof; local acts let probate judges sell the index) at 1 for a non-resident. — [repo report](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
  - TN § 10-7-506 allows a commercial-value fee for GIS data. — same report
- **SC:**
  - § 30-2-50 makes it a crime to knowingly obtain or use personal information from public records for commercial solicitation. — [repo report](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
- **MS:**
  - State tax liens have lived only in DOR's online registry since 2015. It is public and name-searchable, but has no bulk export and no parcel link. — [MS DOR](https://www.dor.ms.gov/news/state-tax-lien-registry)
  - The MS Public Records Act lets fees reflect commercial value. — [repo report](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
- **WV:**
  - The 2015 FOIA amendment bars search and retrieval fees, which makes WV the cheapest request state in the region. — [repo report](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)
- **TN Comptroller owner layer:**
  - Its description says "intended for use by state agencies with approved access". The repo loaded it on the owner's decision (2026-11-25). — [coverage_notes.yaml](/home/user/equity/config/coverage_notes.yaml); [Data source gap analysis.md](/home/user/equity/reports/Data%20source%20gap%20analysis.md)

### Inferences
- **SC risk.** SC § 30-2-50 bears on any SC-sourced contact list. That makes SC tax-sale and parcel data lower-value for outreach even where it is free.
- **MS DOR registry.** It is the most complete state tax-lien dataset in the region, but under the brief it can be used only one lookup at a time (no scraping). Batch matching would need a records request to MS DOR.
- **Records requests.** For VA, KY, TN and AL, records requests need a resident or registered-entity requester, so the free bulk route there runs through county open-data files (e.g., Hamilton TN, Jefferson KY clerk).

### Gaps
- I did not confirm whether Florida's Federal Lien Registration Act filings (federal tax liens against corporations and partnerships filed with the Department of State) are in the Sunbiz downloads, because `dos.fl.gov` returned 403.
- I did not find current GSCCCA subscription prices or the terms of Palm Beach EDIS.
- No legal read exists yet on whether using DOR-exempt-filtered Florida data or SC data for outreach complies with § 119.071 or § 30-2-50; that is outside this research's scope.
