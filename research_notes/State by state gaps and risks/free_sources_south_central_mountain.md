# Free public data sources not yet in the equity repo: South-Central and Mountain states (TX, OK, AR, LA, NM, AZ, CO, UT, NV)

Method and labels. I checked the repo first: `config/**` (by state prefix and by FIPS county file), `config/debt_kinds.yaml`, `src/equity/adapters/` and `docs/gaps.md`, plus the earlier notes in `reports/` and `research_notes/`. Then I searched the web and probed hosts from this environment on 2026-12-01.
- **[LIVE]**: I fetched it from here on 2026-12-01.
- **[SEARCH]**: taken from search results only.
- **[PRIOR]**: taken from earlier repo research. The file is named in each case.
- **[CONFIG]**: already configured in the repo.

Robots checks used Python's `urllib.robotparser` with a generic user agent (`equity-research-bot`) and with `ClaudeBot`/`Claude-User`.

## Per state: which free sources exist per category, and which are already in config/?

### Takeaway
All nine states already have parcel owner coverage in `config/`. Texas, Arizona and Colorado also have a solid set of tax-delinquency and lien lists. Other categories are thin: recorded deeds, mortgages, releases, abstracts, mechanics liens, HOA liens, child support liens, probate and private civil judgments are essentially absent in all nine. No free bulk source exists for any of them, because county recorders and clerks sell those indexes or block automated access.

The useful *missing* free items are:
- Texas appraisal-district exports, which add homestead and exemption flags plus deed references.
- Bexar County's foreclosure-notice ArcGIS layer.
- The Clark County NV delinquent-tax publication.
- New Mexico's statewide delinquent-tax auction PDFs.
- Salt Lake County tax-sale results.
- Arkansas Commissioner of State Lands auction catalogs.
- Two state "delinquent taxpayer" lists (CO and OK). CO is behind a Cloudflare challenge, and OK's URL was not found.

### Cited Findings

**What the repo already has (by state) [CONFIG]**
- **TX**
  - Statewide parcels with owner and mailing address: `tx.statewide.parcels`, TxGIO StratMap via the S3 copy (`config/bulk/tx.stratmap.yaml`).
  - County parcel layers: Collin, Dallas city, Montgomery, Travis, Williamson.
  - Courts and tax lists: Harris JP and District civil judgments (`config/courts_state/`), Harris delinquent taxes and tax judgments, Dallas/Tarrant/Travis tax-roll delinquents (adapters `src/equity/adapters/tx/dallas_trw.py`, `tarrant_taxroll.py`, `tx_travis_delinquent.py`).
  - Agency lists: TCEQ civil judgments and administrative orders, TABC credit-law delinquents.
  - Licenses: CPA franchise, sales-tax and fuel taxpayers, SOS notaries, TABC, TDI, TDLR, TMB, TREC, TXRC.
  - Unclaimed property.
  - Permits: Austin, College Station, Collin CAD, Fort Worth, Williamson CAD, plus the Williamson CAD last-transfer table.
  - Bankruptcy RSS for all TX districts.
  - `docs/gaps.md` shows TX with no deeds and no business registry.
- **OK**
  - Parcels: Canadian, Oklahoma, Tulsa (3 of 77 counties).
  - `ok.oklahoma.deed_filings`.
  - Treasurer unclaimed property and unclaimed insurance.
  - Bankruptcy RSS.
  - No debt lists (`docs/gaps.md`).
- **AR**
  - Statewide parcel owners: `config/states/ar.yaml`, plus Pulaski (`05119`).
  - Nothing else. No debts and no bankruptcy feed listed in `docs/gaps.md`.
- **LA**
  - Parcels for 7 parishes.
  - EBR adjudicated parcels, EBR building permits, ABC licenses and registered businesses.
  - NOLA code cases, code-hearing judgments, permits, business licenses and STR data.
  - Shreveport adjudicated property.
- **NM**
  - Parcels: Bernalillo, Chaves, Doña Ana, Grant, Sandoval.
  - Albuquerque building permits.
  - Valencia delinquent-tax auction (ArcGIS).
- **AZ**
  - Parcels for all 15 counties, including the Maricopa Assessor.
  - Tax lists: Maricopa delinquent tax parcels and unsold liens, Cochise tax liens and deed auction, Coconino tax liens, Navajo back-tax auction, Yavapai tax sale, Mohave excess proceeds.
  - Code: Tucson code liens and code cases, Mesa and Glendale code compliance.
  - Permits: Mesa, Peoria, Tempe; Scottsdale STR.
- **CO**
  - Statewide parcels.
  - `co.sos.business` and `co.sos.ucc`. The UCC entry is doc-type filtered to federal tax and statutory liens (`config/debt_kinds.yaml`: `co.sos.ucc: statutory_lien`).
  - Tax lien sales: Douglas, Lake, Saguache.
  - Property sales: Adams, Denver, Douglas, Weld.
  - Licenses: CDOR liquor and tobacco, DORA, DRE, SOS charities and notaries, Denver business licenses.
  - Permits: Boulder and Denver.
- **UT**
  - Parcels: the statewide UGRC layer, which is a draft because robots.txt answers 403 (`config/states/ut.yaml`), plus the LIR layer, Salt Lake County and Utah County.
  - Box Elder tax sale.
- **NV**
  - Parcels: Clark, Lyon, Washoe.
  - Clark property sales.
  - Las Vegas: abandoned-property registry, code enforcement, 2020 foreclosure notices, STR data.
  - Henderson STR data.
  - Washoe excess proceeds.

**Texas: missing free sources**
- **Appraisal-district (CAD) exports. Free, bulk, and they name owners with mailing addresses.**
  - Dallas CAD "Data Products" [LIVE]:
    - Free ZIP downloads, including "2027 Data Files (Most Current Ownership)" and 2022–2026 certified data with supplemental changes (comma-delimited).
    - Also BPP, ARB and annual appraisal-notice mail files.
    - The page says it is "unable to provide technical support for your use of the data". Robots.txt has no disallow — [DCAD Data Products](https://www.dallascad.org/DataProducts.aspx).
  - Travis CAD "Public Information" [LIVE]:
    - 2026 Certified Appraisal Export (07/18/2026), a Certified Special Export in JSON, and a Supplemental Roll Export.
    - The Supplemental Special Export (JSON) is dated 11/06/2026.
    - The page states no price or terms — [TCAD Public Information](https://traviscad.org/publicinformation).
  - Harris CAD "pdata" [LIVE]: "HCAD's data files are available to users for import… ASCII tab-delimited text files". The schedule is January (All Values Pending) and April (Preliminary Values). The actual download host `download.hcad.org` is a JS app, and its file URLs were not read — [HCAD pdata](https://hcad.org/hcad-online-services/pdata/).
  - Denton CAD has a "Data Downloads" page. I did not open it [SEARCH] — [Denton CAD](https://www.dentoncad.com/data-downloads).
  - Tarrant AD lists certified data downloads on its "Data Download" page [SEARCH] — [TAD](https://www.tad.org/resources/data-download.php).
  - Bexar AD: no official download page was found [SEARCH].
  - Legal basis: one guide cites Tax Code § 25.19 for public availability of the roll [SEARCH].
- **County clerk foreclosure (notice of trustee sale) postings.** These are required by Tex. Prop. Code § 51.002, filed at least 21 days before the first-Tuesday sale [SEARCH].
  - Bexar County Clerk publishes an ArcGIS MapServer behind its foreclosure map [LIVE]:
    - Service: `https://maps.bexar.org/arcgis/rest/services/CC/ForeclosuresProd/MapServer`.
    - Layer 0 "Mortgage" has 479 rows for 2026-12, and layer 1 "Tax" has 19 rows.
    - Fields: `ADDRESS`, `DOC_NUMBER`, `YEAR`, `MONTH`, `SCHOOL_DIST`, `TYPE`, `CITY`, `ZIP`. There are no party names.
    - maxRecordCount is 1000. `maps.bexar.org/robots.txt` is a 404, which means allow.
    - The map is "updated twice a month" [SEARCH] — [Bexar foreclosure notices](https://www.bexar.org/foreclosure-notices).
  - Dallas County Clerk [LIVE]:
    - Monthly folders of per-city PDFs, for example `/department/countyclerk/media/foreclosure/November/DALLAS_6.pdf`.
    - Notices filed on or after 2026-02-24 moved to `dallas.tx.publicsearch.us`, whose robots.txt is `Disallow: /` except the root [LIVE] — [Dallas foreclosures](https://www.dallascounty.org/government/county-clerk/recording/foreclosures.php).
  - Tarrant County Clerk: notices are viewable through its official-records search, which is `tarrant.tx.publicsearch.us`. Its robots.txt also disallows everything [LIVE] — [Tarrant foreclosures](https://www.tarrantcountytx.gov/en/county-clerk/real-estate-records/foreclosures.html).
  - Travis County Clerk has a foreclosure-notices page; its format was not confirmed [SEARCH] — [Travis](https://countyclerk.traviscountytx.gov/?p=483).
  - Harris County Clerk FRCL search [PRIOR, `research_notes/Data source gap analysis/courts.md`]: free, no login or CAPTCHA, robots disallows only `/Forms/`, ASP.NET form, postings through 11/20/2026. Robots re-checked [LIVE]: allowed — [Harris FRCL](https://www.cclerk.hctx.net/applications/websearch/FRCL_R.aspx).
- **Abstracts of judgment, mechanics liens, state and federal tax liens, child support liens, deeds and mortgages.**
  - All of these are recorded with county clerks.
  - The clerks' indexes either sit on GovOS `publicsearch.us` (robots-disallowed; Dallas and Tarrant checked [LIVE]) or are sold: Harris clerk bulk is sold, Tarrant charges $8 per abstract [PRIOR, `docs/sources/recorder-sources.md`, `research_notes/More free judgment sources/recorders_nonprofit_foia.md`].
- **Business officers.**
  - The Texas SOS bulk "Master Unload" is paid, about $1,350.
  - The Comptroller's FTOFFDIR officer file needs a `data-secure.comptroller.texas.gov` account [PRIOR, `docs/sources/business-registry-sources.md`].
- **Probate**: Harris County Clerk probate search only. No bulk [PRIOR, courts.md].

**Oklahoma: missing free sources**
- **State tax warrants.**
  - The Oklahoma Tax Commission files warrants with county clerks, and the filing creates a lien for 10 years.
  - The Commission's "register of warrants" is a public record but is open for inspection only at its Oklahoma City office.
  - 68 O.S. § 205.5 requires an online list of delinquent taxpayers. Per secondary sources, it is in practice the 100 largest accounts, with name, address, tax type and amount [SEARCH] — [OTC tax warrants FAQ](https://oklahoma.gov/tax/helpcenter/taxwarrants.html); [68 O.S. 205.5](https://law.justia.com/codes/oklahoma/title-68/section-68-205-5/); [TaxCure note](https://wp.taxcure.com/?p=181).
  - HB2170 (2025–26) would make the list discretionary. Its status is unknown [SEARCH] — [HB2170](https://oklegislature.gov/cf_pdf/2025-26%20INT/hB/HB2170%20INT.PDF).
  - My guessed URL for the list returned 404 [LIVE].
- **County clerk records** (deeds, liens, mechanics liens, judgments): OKCountyRecords.com's robots.txt disallows all paths for `*` and names ClaudeBot and Claude-User [LIVE] — [robots](https://okcountyrecords.com/robots.txt). Mechanics liens are filed with the county clerk [PRIOR, property_land.md].
- **Courts**: bulk distribution of OSCN data is prohibited by a 2009 Supreme Court order [PRIOR] — [Justia](https://law.justia.com/cases/oklahoma/supreme-court/2009/457676.html).
- No free bulk source was found for tax sales, foreclosures, business officers or UCC in this pass (see Gaps).

**Arkansas: missing free sources**
- **Tax-delinquent land (statewide).**
  - The Commissioner of State Lands (COSL) posts a public auction catalog and post-auction sale lists for each county as HTML, for example `https://cosl.org/Home/PostSaleResult?county=PULA` [LIVE].
  - The sold-parcel table shows Parcel, Amount and Bidder LastName [LIVE]. Whether the pre-sale catalog carries the delinquent owner's name was not confirmed.
  - A rules notice says "Effective July 1, 2023, parcels sold through the Commissioner of State Lands office cannot be redeemed" [LIVE] — [COSL catalog](https://cosl.org/Home/Contents).
  - Robots.txt is a 404, which means allow [LIVE].
- **Business registry and UCC.**
  - Corporation bulk data is sold through a Tyler/INA account (FTP), and the list builder is priced per record ($20 per 200 records).
  - A separate "UCC bulk records data download" service exists. Its price was not confirmed [SEARCH] — [AR corp bulk](https://portal.arkansas.gov/service/ar-corp-bulk-data-download/); [AR UCC bulk](https://portal.arkansas.gov/service/ar-ucc-bulk-records-data-download).
- **Recorder**: the earlier law ranking scores AR 1 because FOIA is for citizens only, which blocks a non-resident [PRIOR, `reports/Recorder data records laws by state.md`].

**Louisiana: missing free sources**
- **Business registry**: the SOS Commercial API costs $500 per year. The "Complete Corporation Information Computer Data Transfer" was $2,500 for the initial load under a 2017 rule. Current 2024/2026 amounts are unverified [SEARCH] — [LA API notice](https://www.sos.la.gov/BusinessServices/PublishedDocuments/API%20NOTICE%20OF%20INTENT%20.pdf); [2017 fee rule](https://www.sos.la.gov/OurOffice/PublishedDocuments/Title4PartIChapter4DepartmentOfStateNonStatutoryFeesRule122017.pdf).
- **Parish recorders**: LCRAA image subscriptions run about $50–$100 per month (Sabine charges $1,200 per year). Only the free statewide index search is available [PRIOR, recorder laws report].
- **NOLA "Sheriff Sales – Lien Foreclosures" (`d52w-8nva`)**: stale since 2018 [PRIOR, government_sales.md].
- **ArcGIS**: the sweep found only EBR adjudicated and tax parcels (2023), which are already configured [LIVE].

**New Mexico: missing free sources**
- **Delinquent property-tax auctions (statewide, all counties).**
  - The Taxation and Revenue Department's Property Tax Division posts one PDF per county sale. Current examples:
    - `AuctionAdvertisement-12.18.26.pdf` (Socorro, 12 pages)
    - `AuctionAdvertisement-Valencia-12.15.26-2.pdf`
    - `AuctionAdvertisement-12.17.26-3.pdf`
  - Each item lists Account, Case, UPC, **"Delinquent Owner"** (for example "LOUISA A MUTO, MAURO R MUTO"), Minimum Bid and the legal description, and marks "REMOVED" items [LIVE] — [NM PTD auctions](https://www.tax.newmexico.gov/businesses/property-tax-overview/delinquent-property-tax-auctions).
  - Robots.txt has no disallow [LIVE].
  - Only Valencia's ArcGIS copy is configured (`nm.valencia.tax_auction`).
- **Courts**: Case Lookup is free per case, but "bulk record download is prohibited by New Mexico Supreme Court Order No. 10-8500… and No. 13-8500". Compiled data goes through the AOC [SEARCH] — [NM case access policy](https://selfrepresentation.nmcourts.gov/wp-content/uploads/sites/62/2024/01/Final-Case-Access-Policy-for-Online-Court-Records-03102023-1.pdf).
- **County clerks**: IPRA carves out database sales "with royalties and use limits" (§§ 14-3-15.1, 14-3-18) [PRIOR, recorder laws report].
- **Bernalillo**: robots.txt was unreachable, which the repo treats as disallowed. The parcel layer is nevertheless configured via ArcGIS Online (`35001.yaml`) [PRIOR, `docs/sources/gap-states.md`].

**Arizona: missing free sources**
- **Recorder.** Maricopa sells previous-day bulk for $250 per day and bulk images at $0.08. A 2026 account application asks for a $300 deposit [SEARCH] — [Maricopa recording fees](https://recorder.maricopa.gov/recording/recording-fees.html). Pima runs web subscriptions [SEARCH] — [Pima fees](https://www.recorder.pima.gov/SubscriptionFees).
- **Courts.** Maricopa Justice Courts charge $28 per monthly bulk release, down from the $33 cited earlier [SEARCH] — [bulk data request](https://justicecourts.maricopa.gov/media/ttigz4w1/bulk-data-request.pdf). Rule 123 bulk needs a dissemination contract, and Pima Justice Court charges $3,000 per year [PRIOR, `docs/sources/judgment-sources.md`].
- **Business registry.** eCorp was replaced by "Arizona Business Connect" on 2026-01-12. No bulk file was found. The ACC says "requests for customized reports and/or data may be denied", and commercial requests need a notarized statement [SEARCH] — [ACC announcement](https://www.azcc.gov/news/home/2025/12/17/coming-soon---arizona-business-connect-to-launch-on-january-12--2026); [ACC public records](https://azcc.gov/public-records-request).
- **Identifiers.** The Registrar of Contractors "posting list" page offers downloadable active-contractor lists (all, commercial, dual), and azroc.gov lists CSVs of new licenses and disciplinary actions [SEARCH] — [ROC posting list](https://roc.az.gov/posting-list). From here the page answered HTTP 403 [LIVE].
- **Pima code-lien layer** (`Lien_Sequence_Number`, `Customer_1..4`, `Amount_Due`): this is the Tucson code-liens source already configured as `az.tucson.code_liens` [PRIOR, arcgis_socrata_sweep.md].

**Colorado: missing free sources**
- **State tax liens.** C.R.S. § 24-35-117 requires DOR to publish online, annually, a list of delinquent taxpayers owing more than $20,000. The list carries name, address, tax types, the month and year of the distraint warrant, and the amount [SEARCH] — [C.R.S. 24-35-117](https://colorado.public.law/statutes/crs_24-35-117). `tax.colorado.gov/delinquent-taxpayer-list` returned a Cloudflare managed challenge (HTTP 403, "Enable JavaScript and cookies") [LIVE].
- **Foreclosures.**
  - Colorado foreclosures are handled by county public trustees.
  - Denver's Public Trustee moved to "GTS" foreclosure software on 2026-05-01 [SEARCH] — [Denver Public Trustee](https://denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Denver-Clerk-and-Recorder/Recording-Division/Denver-Public-Trustee).
  - Adams County posts "New Foreclosure Report" PDFs (NED filings), for example `New Foreclosure Report 06-02-2026.pdf` [SEARCH] — [Adams report](https://apps.adcogov.org/PTForeclosureSearch/Report_Files/New%20Foreclosure%20Report%2006-02-2026.pdf). `apps.adcogov.org/PTForeclosureSearch/` returned 403 from here [LIVE].
  - Statewide "Foreclosure Sales in Colorado 2016" (`tn2f-pf3u`) is stale [PRIOR, government_sales.md].
- **Courts.** Real-property judgment liens are recorded with county recorders. There is no free bulk [PRIOR, judgment-sources.md]. The statute indicates DOR warrants can be docketed with district court clerks (C.R.S. 39-21-114), but this is unverified [SEARCH].
- **Recorder**: "Statutory daily bulk copy at full cost; $500–$1,000/month" [PRIOR, recorder laws report].
- **SOS site**: robots.txt on `www.coloradosos.gov` disallows `/biz/` search pages for generic agents [LIVE]. The Socrata copies on data.colorado.gov are what the repo uses.

**Utah: missing free sources**
- **Tax sale.** Salt Lake County publishes "2026 Tax Sale Results" as a PDF with Parcel, Type, **Owner Name** and Balance [LIVE] — [SLCo 2026 results](https://www.saltlakecounty.gov/globalassets/1-site-files/property-tax/property-tax-sale/tax-sale-results/2026-tax-sale-results.pdf).
  - The pre-sale list "will be published four weeks before the date of the Tax Sale and is updated weekly". The 2027 information arrives April 2027 [SEARCH] — [SLCo tax sale](https://www.saltlakecounty.gov/property-tax/property-tax-sale/).
  - Utah County's May tax-sale list answered 401 (login) earlier [PRIOR, `docs/sources/blocked-alternatives.md`]. Its legacy page also exists [SEARCH] — [Utah County list](https://utahcounty.gov/Dept/Auditor/TaxAdmin/taxsale/PropertiesList.asp).
- **Courts.** XChange is paid: $25 setup plus $40 per month for 500 searches, and $0.35 per extra search from 2025-07-01 [SEARCH] — [XChange subscribe](https://utcourts.gov/xchange/subscribe/); [KSL](https://www.ksl.com/article/51327555/the-cost-to-access-court-records-in-utah-is-about-to-go-up).
- **Business registry.** No free bulk file was found. Principal lookups are per-entity, and principal searches may carry $1–$3 fees [SEARCH] — [Utah corporations searches](https://commerce.utah.gov/corporations/searches/).
- **Mechanics liens.** The State Construction Registry holds notices (commencement, preliminary, completion). The liens themselves are recorded with county recorders [PRIOR, property_land.md].
- **Recorder**: the Salt Lake Recorder's data services are paid [PRIOR, recorder-sources.md].

**Nevada: missing free sources**
- **Delinquent property taxes (Clark).** The Treasurer's NRS 361.565 annual publication is a free 488-page PDF (2.2 MB) with **Parcel, Name of Owner, Taxes** [LIVE]. Example rows include "176-16-811-007 1 STOP MONEY SHOP L L C 6,898.56" — [Clark notice page](https://www.clarkcountynv.gov/government/elected_officials/county_treasurer/notice-of-delinquent-taxes-nrs-361-565); [PDF](https://www.clarkcountynv.gov/adobe/assets/urn:aaid:aem:9779802d-60e6-46f7-a3ee-577665a9b13e/original/as/annual-delinquency-publication.pdf). Robots allows it [LIVE].
- **Clark owner roll.** Assessor data files cost $300 per month by subscription. Full GISMO parcel data costs $2,500 [SEARCH] — [Clark data for purchase](https://www.clarkcountynv.gov/government/departments/geographic_info_systems/services/data-for-purchase). The repo already gets Clark owners via a City of Las Vegas copy (`32003.yaml`).
- **Business registry and UCC.** The SOS lists a "bulk data download service" for Corporations and UCC. Price is unverified: a third party says $125 for a full corporations dump. One third party says SilverFlume was replaced by ORION on 2026-09-14, which is unverified [SEARCH] — [NV SOS public records](https://nvsosuat.nv.gov/sos-information/public-records-requests). `www.nvsos.gov/robots.txt` answered 403 [LIVE], which the repo's client treats as disallow-all.
- **Foreclosures.** The Las Vegas `Parcel_Foreclosures` layer (Clark recorder NOTs with trustor names) is already configured and stale since 2020 (`nv.las_vegas.foreclosure_notices_2020`). The Clark recorder index FTP is paid [PRIOR].

### Inferences
- Across all nine states, the "debt" categories the project most wants are private civil judgments, abstracts, mechanics liens, HOA liens, child support liens and recorded federal or state tax liens. All of these live in county recorder or clerk indexes, and none of the nine publishes a free bulk copy. The free, configurable universe is therefore tax delinquency, tax sales, code liens, a few foreclosure-notice feeds and agency enforcement lists. That is a structural limit, not a search gap.
- Texas HOA foreclosures are generally non-judicial and go through the same county-clerk sale-notice postings as mortgage foreclosures, so the Bexar, Dallas and Harris feeds may contain HOA sales. This is inference: the Bexar layer's `TYPE` field shows only MORTGAGE and TAX.
- The repo's TX statewide parcels come from StratMap, which carries owner and mailing address but no exemption flags. `docs/gaps.md` shows "Homestead mapped" for only 13 states, and TX is not among them. CAD exports (DCAD, TCAD, HCAD) would add homestead, over-65 and other exemption codes plus deed or instrument references. That matters for Texas's unlimited-value homestead exemption.
- Colorado's federal tax liens are already covered through `co.sos.ucc`. In the other eight states, federal tax liens are filed with county recorders or clerks, so no free bulk equivalent exists.

### Gaps
- **Child support liens**: I found no published list in any of the nine states. These are recorded or filed liens (TX OAG liens filed with county clerks, for example), and I did not run a dedicated search per state, so treat this as "none found", not "confirmed none".
- **HOA and mechanics liens**: no state publishes a separate list. Utah's SCR holds notices, not liens. No free bulk source was found anywhere.
- **Probate and estates**: no free bulk source was found in any of the nine states (Harris search only). I did not search Maricopa, Clark, Denver or Salt Lake probate portals specifically.
- Not researched in this pass:
  - Oklahoma, New Mexico and Arkansas SOS business bulk products. Only Arkansas was checked, and it is paid.
  - Oklahoma county treasurer tax-sale lists (Oklahoma, Tulsa).
  - Louisiana parish tax-sale lists (e.g., CivicSource; host unreachable, connection failed from here).
  - Professional and occupational license bulk data for OK, AR, NM, UT, NV.
- The CAD export layouts (whether DCAD/TCAD/HCAD exports carry owner mailing address, exemption codes and deed volume/page) were not opened. They are documented in the ZIPs' layout files.
- The OK §205.5 top-100 list URL and the CO DOR list contents were not retrieved.
- Harris FRCL result-grid fields and terms are still unread.

## Which missing sources are buildable now (free, no login, robots-allowed, bulk/API), and which are blocked and why?

### Takeaway
About eight missing sources can be built now with existing adapter patterns (ArcGIS, PDF table, bulk ZIP, HTML table). The strongest are:
1. Clark NV delinquent-tax PDF (named owners plus amounts, large county)
2. NM statewide tax-auction PDFs (named delinquent owners)
3. Bexar foreclosure-notice ArcGIS layer (address only, joins to the TX parcel owner)
4. DCAD and TCAD bulk exports (exemptions, current ownership)
5. Salt Lake tax-sale results PDF

The blocked items fall into a few groups:
- GovOS `publicsearch.us` robots rules: Texas clerk official records for Dallas, Tarrant and similar counties.
- OKCountyRecords robots rules.
- Cloudflare challenges: CO DOR list, Tarrant AD.
- Paid recorder bulk: Maricopa, Clark, Salt Lake, LA parishes.
- Paid SOS bulk: TX, AR, LA, NV.
- Court bulk bans or fees: OK, NM, UT, AZ.

### Cited Findings

**Buildable now (verified from this environment unless noted)**

| # | Source | URL | Format | Names / addresses | Update | Cost | Repo pattern |
|---|---|---|---|---|---|---|---|
| 1 | Clark County NV Treasurer delinquent-tax publication (NRS 361.565) | [PDF](https://www.clarkcountynv.gov/adobe/assets/urn:aaid:aem:9779802d-60e6-46f7-a3ee-577665a9b13e/original/as/annual-delinquency-publication.pdf) | PDF, 488 pages, fixed columns | Owner name + APN + taxes; no mailing address | Annual (FY2026 list as of 2026-05-06 per [SEARCH]) | Free | `pdf_table.py` → `tax_delinquency` |
| 2 | NM Property Tax Division delinquent-tax auctions (all counties) | [page](https://www.tax.newmexico.gov/businesses/property-tax-overview/delinquent-property-tax-auctions) | One PDF per sale; labelled blocks (Account, UPC, Delinquent Owner, Minimum Bid) | Delinquent owner name + account/UPC; no address | Per sale, several a month in late 2026 | Free | `pdf_lists.py` → `tax_delinquency` |
| 3 | Bexar County Clerk foreclosure notices | [MapServer](https://maps.bexar.org/arcgis/rest/services/CC/ForeclosuresProd/MapServer) | ArcGIS (layers 0 Mortgage, 1 Tax) | Property address + clerk doc number; **no names** (join to `tx.statewide.parcels` owner by address) | Twice monthly [SEARCH] | Free; robots 404 | `arcgis.py` → `foreclosure` |
| 4 | Dallas CAD data products | [page](https://www.dallascad.org/DataProducts.aspx) | Bulk ZIP, CSV | Current ownership (fields per included layout docs; not opened) | Annual certified + supplemental; "current ownership" file | Free | New bulk adapter like `stratmap.py` |
| 5 | Travis CAD exports | [page](https://traviscad.org/publicinformation) | Bulk ZIP (legacy fixed-width + JSON special export) | Owner (layout not opened) | Certified July; supplements (latest 2026-11-06) | Free | Same |
| 6 | Harris CAD pdata | [page](https://hcad.org/hcad-online-services/pdata/) | Tab-delimited ASCII ZIPs via `download.hcad.org` (JS app; file URLs not yet read) | Owner (per HCAD) | January/April + certified | Free; robots allows (Crawl-Delay 3) | Same |
| 7 | Salt Lake County tax-sale results (and the pre-sale list each April–May) | [2026 results PDF](https://www.saltlakecounty.gov/globalassets/1-site-files/property-tax/property-tax-sale/tax-sale-results/2026-tax-sale-results.pdf) | PDF | Parcel + owner name + balance | Annual (May sale) | Free | `pdf_table.py` → `tax_delinquency` |
| 8 | Arkansas COSL auction catalog + post-sale results by county | [catalog](https://cosl.org/Home/Contents) | HTML tables per county | Parcel + amount (+ bidder on post-sale); owner on catalog unverified | Per county auction cycle | Free; robots 404 | `html_table.py` → `tax_delinquency` |
| 9 | Harris County Clerk foreclosure notices (FRCL) [PRIOR + robots LIVE] | [form](https://www.cclerk.hctx.net/applications/websearch/FRCL_R.aspx) | ASP.NET search form | Notice images carry borrower; grid fields unread | Monthly (sale-month postings) | Free | Custom form adapter; read grid and terms first |

- Dallas County Clerk per-city foreclosure PDFs are free and robots-allowed [LIVE]. But the PDFs are scanned notices, one per city, and only cover notices before 2026-02-24. Later filings are on `publicsearch.us`, which is robots-blocked. Low value now — [Dallas page](https://www.dallascounty.org/government/county-clerk/recording/foreclosures.php).

**Blocked, with the reason**

| Source | State | Blocker | Evidence |
|---|---|---|---|
| GovOS `*.tx.publicsearch.us` official records (Dallas, Tarrant; likely other TX counties on the platform) | TX | robots.txt `User-agent: * / Allow: /$ / Disallow: /` | [LIVE] robots read 2026-12-01 |
| Tarrant Appraisal District data download | TX | Cloudflare bot challenge on the page. Robots allows generic UA but disallows ClaudeBot and about 30 AI agents. | [LIVE] |
| TX SOS Master Unload; Comptroller FTOFFDIR officers | TX | Fee (~$1,350); login | [PRIOR] business-registry-sources.md |
| Harris County Clerk real-property bulk; Tarrant abstracts ($8 each); Fort Bend clerk data | TX | Fee / request-only | [PRIOR] |
| OKCountyRecords.com (county clerk indexes and images) | OK | robots.txt disallows `*` and names Claude-User/ClaudeBot | [LIVE] |
| OSCN court data | OK | 2009 Supreme Court order prohibits bulk distribution | [PRIOR] |
| OTC register of warrants | OK | Inspection only at the OKC office; online top-100 list URL not found | [SEARCH] |
| AR SOS corporations / UCC bulk | AR | Tyler/INA account and fee | [SEARCH] |
| AR FOIA for non-residents | AR | Citizens-only statute | [PRIOR] recorder laws report |
| LA SOS Commercial API / data transfer | LA | $500/yr API; $2,500 initial bulk (2017 rule) | [SEARCH] |
| LA parish clerk images (LCRAA) | LA | Subscription | [PRIOR] |
| NM court records | NM | Supreme Court orders 10-8500 and 13-8500 prohibit bulk download | [SEARCH] |
| NM county clerk databases | NM | Statutory database sales with royalties/use limits | [PRIOR] |
| Maricopa Recorder bulk | AZ | $250/day | [SEARCH] |
| Maricopa Justice Courts bulk | AZ | $28/monthly release + dissemination agreement | [SEARCH] |
| AZ ACC business data | AZ | No bulk; custom data "may be denied"; commercial-purpose statement | [SEARCH] |
| AZ ROC posting list | AZ | HTTP 403 from this environment (bot wall, apparently) | [LIVE] |
| Maricopa Assessor commercial use | AZ | License needs written authorization; commercial use needs sublicense (A.R.S. 39-121.03) | [PRIOR] gap-states.md |
| CO DOR delinquent taxpayer list | CO | Cloudflare managed challenge | [LIVE] |
| CO SOS web search (`/biz/`) | CO | robots disallow (use the Socrata copies, already configured) | [LIVE] |
| CO county recorders | CO | Statutory bulk at full cost, $500–$1,000/month | [PRIOR] |
| Adams County Public Trustee foreclosure reports | CO | HTTP 403 from here | [LIVE] |
| Utah XChange courts | UT | $25 + $40/month | [SEARCH] |
| Utah County tax-sale list | UT | 401 login | [PRIOR] |
| UGRC statewide parcels (`services1.arcgis.com`) | UT | robots.txt 403 treated as disallow by repo client | [CONFIG] `config/states/ut.yaml` |
| Salt Lake Recorder data | UT | Paid | [PRIOR] |
| Clark County Assessor data files | NV | $300/month subscription | [SEARCH] |
| Clark Recorder index FTP | NV | Paid | [PRIOR] |
| NV SOS bulk data | NV | Price unverified; `www.nvsos.gov` robots 403 | [SEARCH]/[LIVE] |

### Inferences
- Load-first order for this region:
  1. Clark NV delinquency PDF (NV has zero debt lists in `docs/gaps.md`; this adds tens of thousands of named delinquent owners in the largest NV county).
  2. NM PTD auction PDFs (NM has zero debt lists).
  3. Bexar foreclosure layer (first TX foreclosure source; address join).
  4. DCAD/TCAD/HCAD exports for TX homestead and exemption fields.
  5. Salt Lake tax-sale results (UT has one debt list).
  6. AR COSL catalogs (AR has zero debt lists).
- The page count is my estimate of scale: 488 pages at about 50–60 rows per page suggests roughly 25k rows, but I did not count them.
- Bexar's layer is a current-month snapshot (YEAR/MONTH fields; 479 rows for 2026-12). A refresh job must archive each pull to build history.
- The `publicsearch.us` robots rule is the single largest Texas blocker. Any county clerk index on that platform should be treated as off-limits for automation. The only route is a PIA request for an export (LGC § 118.011(e) prices electronic copies at cost [PRIOR]).

### Gaps
- Not checked: whether the Clark PDF row layout is consistent across all 488 pages, the NM PDFs' parse quality across counties, and whether the COSL catalog includes owner names.
- DCAD, TCAD and HCAD file layouts and terms were not opened. HCAD file URLs sit behind a JS app.
- I did not search for Oklahoma County or Tulsa County treasurer tax-sale lists, Louisiana parish tax-sale lists (CivicSource was unreachable), Denver Public Trustee data after the GTS migration, or Pima/Maricopa Treasurer lists beyond those already configured.

## State-specific limits on use (e.g., Texas appraisal district confidentiality, Nevada/Arizona redaction)?

### Takeaway
Several of these states have rules that limit use of the data:
- **Texas** withholds the name and home address of qualified owners from appraisal records, so CAD exports and StratMap will silently omit some owners.
- **Arizona** layers redaction for about 25 classes of "eligible persons" (expanded in 2026) on top of a mandatory commercial-purpose regime.
- **Nevada** lets judges, prosecutors and others, and by court petition anyone, make recorder data confidential.
- **New Mexico, Oklahoma and Utah** limit court bulk access by court order or fee.
- **Arkansas and Louisiana** restrict access through residency (AR) or monetization (LA).

### Cited Findings
- **TX Tax Code § 25.025**:
  - Appraisal-record information identifying the home address of qualified individuals is "confidential and is available only for the official use of the appraisal district, this state, the comptroller, and taxing units".
  - The Attorney General reads this to require withholding the owner's **name** as well as the home address.
  - Qualified groups include current and former peace officers, county jailers, judges and address-confidentiality program participants. The list was amended in 2025.
  - Property-address-only disclosure is still allowed under subsection (d).
  - Elections last until rescinded on Comptroller Form 50-284.
  - Sources [SEARCH]: [Tex. Tax Code 25.025](https://texas.public.law/statutes/tex._tax_code_section_25.025); [AG ruling OR2022-27393](https://www2.texasattorneygeneral.gov/opinions/openrecords/51paxton/orl/2022/pdf/or202227393.pdf); [Form 50-284](https://Comptroller.Texas.Gov/forms/50-284.pdf).
- **TX courts and clerks**: the PIA excludes the judiciary (Gov't Code 552.003) [PRIOR, UNVERIFIED]. County-clerk electronic real-property copies are priced at cost under LGC § 118.011(e) [PRIOR, recorder laws report].
- **AZ A.R.S. §§ 11-483 / 11-484**:
  - Eligible persons can have identifying information restricted by the recorder (11-483) and by the assessor and treasurer (11-484) for five years, via a superior-court order.
  - About 25 categories are eligible, including health professionals, election officers, public officials, peace officers and victims.
  - The 2026 HB 2327 (Laws ch. 198) broadened protected records to "any data that may be used directly or indirectly to identify that person".
  - Maricopa's assessor redacts within 10 days of an order.
  - Sources [SEARCH]: [A.R.S. 11-483](https://www.azleg.gov/ars/11/00483.htm); [A.R.S. 11-484](https://www.azleg.gov/ars/11/00484.htm); [HB2327 summary](https://www.azleg.gov/legtext/57leg/2R/summary/H.HB2327_061926_SIGNED.DOCX.htm); [Maricopa redactions](https://mcassessor.maricopa.gov/page/home/redactions).
- **AZ commercial purpose**: A.R.S. § 39-121.03 sets the commercial-purpose fee. SB 1372 (2025) requires every requester to affirm non-commercial use or state their commercial purpose, with treble damages [PRIOR, recorder laws report]. The Maricopa Assessor license requires written authorization and a sublicense for commercial use [PRIOR, gap-states.md].
- **NV NRS 247.540 / 247.530 / 247.545**:
  - Listed persons can have personal information in county recorder records kept confidential by court order. Listed persons include justices and judges, AG prosecutors and domestic-violence shelters.
  - The recorder "shall not… disclose… and may not post it online".
  - NRS 247.545 lets any other person petition a district court.
  - AB 225 (2023) added a route for address-confidentiality participants without a court order.
  - Sources [SEARCH]: [NRS 247.540](https://law.justia.com/codes/nevada/chapter-247/statute-247-540/); [NRS ch. 247](https://www.leg.state.nv.us/nrs/NRS-247.html).
- **NV records act**: the extraordinary-use fee was repealed in 2019, but counties still sell bulk (Clark charges under NRS 239.052) [PRIOR].
- **OK**:
  - The OSCN bulk ban (2009 order) [PRIOR].
  - The Open Records Act allows a search fee for solely commercial requests [PRIOR].
  - The OTC delinquent list excludes taxpayers on payment plans or under bankruptcy stays [SEARCH] — [Sales Tax Institute](https://www.salestaxinstitute.com/resources/oklahoma-posting-delinquent-taxpayers-online).
- **NM**: court bulk download is prohibited (Orders 10-8500, 13-8500) [SEARCH]. IPRA allows database sales with royalties and use limits [PRIOR].
- **UT**:
  - GRAMA owes an electronic copy only "without reformatting or conversion".
  - Salt Lake County recorder subscription licenses are "limited and revocable" [PRIOR, recorder laws report].
  - XChange is paid [SEARCH].
- **CO**:
  - CORA gives the first hour free, then $41.37 per hour.
  - Recorder bulk is at full cost [PRIOR].
  - The DOR list is limited to liabilities over $20,000 and to taxpayers warned by mail [SEARCH].
- **AR**: FOIA for citizens only, which blocks non-residents [PRIOR].
- **LA**: LCRAA monetization of parish records [PRIOR].
- **Robots / AI-agent clauses that matter here**:
  - Bexar County's robots.txt names Claude-SearchBot and ClaudeBot (crawl-delay groups). The generic `*` group disallows only admin and search paths and sets Crawl-delay 10 [LIVE].
  - Tarrant AD disallows ClaudeBot and about 30 AI agents [LIVE].
  - OKCountyRecords disallows everyone [LIVE].

### Inferences
- Because Texas withholds the owner *name* for § 25.025 electees, CAD-derived owner tables will have blank or "confidential" owners. Match runs should treat those parcels as unknown-owner, not as non-matches.
- Arizona's 2026 redaction expansion and the commercial-purpose affirmation mean any Arizona records request for bulk data has to state the commercial use truthfully. Existing ArcGIS-based Arizona sources (ADWR copies, Maricopa Assessor) should get a terms re-check before commercial use.
- For internal, non-redistributed use, the free sources recommended above (Treasurer and PTD publications, Bexar layer, CAD exports) are statutory public notices or published rolls. I found no use restriction on them beyond the Texas confidentiality carve-out, but none of their terms pages were read.

### Gaps
- The full current text of Tex. Tax Code § 25.025(a) after the 2025 amendments was not read.
- Whether CAD exports mark confidential accounts with a flag or simply blank them was not checked.
- Terms of use for the DCAD, TCAD and HCAD downloads, the Bexar ArcGIS service and the Clark and NM PDFs were not found or read.
- Utah and Colorado recorder or assessor redaction statutes, analogous to AZ and NV, were not researched.
