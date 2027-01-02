# Cheap paid data that covers every county

Checked 2027-01-01. `OPENED` = the page was read today by plain HTTP. `READ ABOUT` = another page or a search result says so. No account, trial, form or purchase was made, so **no seller's data was sampled**: coverage and fill rates are the sellers' own claims. Every linked page below was `OPENED` unless the line says `READ ABOUT`; repo reports are marked as such. Time estimates and totals marked "ours" are our arithmetic.

## Does any seller offer national data for about $50 a month, or a similar one-time price, that we could load?

### Takeaway
**No.** Nothing found sells all or nearly all US counties as loadable data for about $50 a month or $50 once. For property owners, the cheapest route with published prices is about **$4,600 to $4,900 for one national pull** (RentCast API, our arithmetic, untested), and it leaves out most commercial and farm property. For recorded documents, liens and judgments, no seller publishes a national bulk price at all.

### Cited Findings

**What about $50 to $100 a month really buys (property, all OPENED)**

| Seller | Price | What the plan allows | Time to cover the country at that price (ours) |
|---|---|---|---|
| RentCast | No $50 plan: $0, $74, $199, $449 a month | 50 / 1,000 / 5,000 / 25,000 requests; extra requests $0.20 / $0.06 / $0.03 / $0.015 ([pricing](https://www.rentcast.io/api)); up to 500 records a request ([docs](https://developers.rentcast.io/reference/pagination)) | $74 = up to 500,000 records a month, so 300 months for 150M |
| Realie | $50 a month | 1,250 tokens; 1 token = 1 successful call, up to 100 parcels ([pricing docs](https://docs.realie.ai/api-reference/pricing.md)) | 125,000 parcels a month, so 1,312 months for 164M |
| GetParcelData | $29 / $99 / $299 a month | 1,000 / 5,000 / 25,000 credits; an area query costs 3 credits, returns up to 1,000 parcels, box of 25 km² at most ([API](https://getparceldata.com/api)) | See arithmetic below |
| PropRaven | $99 a month | 100,000 lookups; its terms bar compiling a database without written permission ([pricing](https://propraven.com/pricing), [terms](https://propraven.com/terms)) | 1,913 months for 191.3M, if 1 lookup = 1 parcel (not confirmed) |
| PropStream | $99 a month | 25,000 saves and exports; extra exports "from 10¢ each" ([pricing](https://www.propstream.com/pricing)) | 6,000 months for 150M |
| PropertyRadar | $119 a month ($99 if prepaid yearly) | 10,000 exports ([pricing](https://www.propertyradar.com/pricing)) | Not possible: capped at 1,000,000 records a month and 50% of any county in 30 days ([agreement](https://www.propertyradar.com/user-agreement)) |
| PropertyReach | $39 a month | 2,500 exports; no commercial or land data on this plan ([pricing](https://www.propertyreach.com/pricing/)); terms bar "excessive collection of our data for any purpose" ([terms](https://www.propertyreach.com/terms/)) | Not allowed |
| DealMachine | From $119 a month | 10,000 data credits ([pricing](https://www.dealmachine.com/pricing)); no use of stored API data after the plan ends ([terms](https://www.dealmachine.com/terms-of-service)) | Not practical |
| AssessorSearch | $50 a month (READ ABOUT, search result; its page loads plans by script) | 500 credits, one property at a time; bulk is separate | Not practical |

**True national files: real prices**

| Seller | National price | Status |
|---|---|---|
| Landstats (formerly landrecords.us) | By quote. Advertised as "Up to 80% off Regrid", which it lists at "$90,000/yr+" ([home](https://landstats.com/)) | OPENED |
| AssessorSearch | From $3,000 a month for residential and land ([bulk](https://assessorsearch.com/bulk-property-data)) | OPENED |
| PropertyLayer | $80,000 a year ([home](https://propertylayer.com/)); a pilot at $3,000 a month, data deleted at the end ([terms](https://propertylayer.com/terms)) | OPENED |
| HouseCanary on AWS | $135,000 for 12 months ([listing](https://aws.amazon.com/marketplace/pp/prodview-s7thtnohhjhki)) | OPENED |
| BatchData | $10,000 a month for 3,000,000 records a month ([pricing](https://batchdata.io/pricing)) | OPENED |
| Regrid | No price on its own pages, sales contact only ([parcels](https://regrid.com/global/us-parcels)). Third party: about $25,000 to $65,000 a year ([guide](https://scoutdata.com/guides/regrid-pricing), page opened) | Price READ ABOUT |
| GetParcelData | By quote ([pricing](https://getparceldata.com/pricing)); a search result gave $25,000 to $30,000 a year, not seen on the pages opened | Price READ ABOUT |
| Realie bulk, ReportAll national, ATTOM | By quote ([Realie](https://www.realie.ai/pricing), [ReportAll](https://reportallusa.com/store), [ATTOM](https://www.attomdata.com/solutions/delivery/property-data-api/)) | OPENED, no price |

### Inferences
- The owner's doubt is right. Cheap plans are metered, so "nationwide" means "look up anywhere", not "take everything".
- The exception worth knowing is sellers that charge per request rather than per record (RentCast, Realie, GetParcelData). That makes filling particular gaps cheap even though the whole country is not.

### Gaps
- Datarade, Propwire and Cobalt returned 403 on robots.txt, so they were not opened. Snowflake Marketplace was searched but not seen.
- Searches for Gumroad, Etsy, eBay and Kaggle "all US parcels" files found no such listing. That is a search result, not proof that none exist.

## What are the five nearest options, and what would "every county" really cost?

### Takeaway
RentCast is the cheapest and has the loosest licence, but lacks most commercial and farm property. Landstats is the cleanest true bulk file, with published state prices that add up to **$85,185 one-time**. Both are far more useful for filling our gap states than for buying the nation.

### Cited Findings

**1. RentCast (API, pages of up to 500)**
- Billing is per successful request: "It doesn't matter how much data you retrieve via each API request" ([billing](https://developers.rentcast.io/reference/billing-and-pricing)). The docs have a "Retrieving Bulk Property Data" section; searches go by state, city, ZIP or radius, not by county ([search queries](https://developers.rentcast.io/reference/search-queries)).
- Fields: owner names (a list), owner type, owner mailing address, owner-occupied flag, assessor ID, county FIPS, sale and tax history ([property data](https://developers.rentcast.io/reference/property-data)).
- Coverage: aims for at least 96% of residential property. "We do not have property records coverage for office, retail, industrial, manufacturing, agricultural, or other non-residential commercial properties", and large rural land is thinner ([property data](https://developers.rentcast.io/reference/property-data)).
- Licence: may "use and/or store the API Data", combine it with other sources, and even resell it; data already obtained may be kept after termination. It bars an "unreasonable load" and lets RentCast limit calls or end access at any time. The words "debt" and "FCRA" do not appear; use must follow "applicable consumer reporting laws" and state limits on solicitation ([API terms](https://www.rentcast.io/terms-api)).
- Arithmetic: 150M ÷ 500 = 300,000 requests. One month on Scale: $449 + (275,000 × $0.015) = **$4,574**. Adding about 19,000 part-empty pages (one per ZIP, half full) gives about **$4,859**. Each later full refresh costs the same again.

**2. Realie (API, pages of up to 100)**
- Claims 164M+ parcels and 3,100+ counties ([API page](https://www.realie.ai/real-estate-data-api)).
- Arithmetic: 164M ÷ 100 = 1,640,000 tokens. Tier 3: $350 + (1,610,000 × $0.012) = **$19,670**.
- Licence: the data licence allows storing records "with no time limit" and automated calls, but all data must be deleted within 30 days of the plan ending ([data licence](https://www.realie.ai/data-license)). The general terms also bar systematic retrieval to build a database without written permission ([terms](https://www.realie.ai/terms)), so written permission would be needed.
- It says "AI agents collect and verify public records directly" ([API page](https://www.realie.ai/real-estate-data-api)). That likely breaks the project's rule against AI products as a source.

**3. Landstats (bulk GeoPackage, GeoParquet or GeoJSON, ready in about 30 minutes)**
- 161,440,320 parcels in 3,230 county units including territories; owner name on 98%, owner address on 91% ([coverage](https://landstats.com/documentation/coverage)). In its coverage file, 23 of 3,144 counties outside the territories have owner names on under half of parcels ([CSV](https://landstats.com/documentation/coverage/coverage.csv)).
- Each state page shows a price, such as Ohio at $2,185 once or $3,825 a year with quarterly updates ([Ohio](https://landstats.com/documentation/coverage/states/39-ohio)).
- Arithmetic: the 50 states plus DC add up to **$85,185 once** or **$149,100 a year**, from all 51 pages. "80% off" $90,000 would be about $18,000 a year, but that is an advertising line, not a quote.
- Licence: "any purpose except reselling the data directly"; store with "no fixed retention limit"; keep the data after cancelling. In Idaho, Kansas and South Carolina, owner details may not be used to contact owners to sell or offer to buy. No mention of debt collection or FCRA ([terms](https://landstats.com/terms-of-service)).

**4. GetParcelData (files and API)**
- 148.6M parcels, 2,777 counties. A whole county is $199 at any size, and a state is $2,000 to $4,000 a year ([pricing](https://getparceldata.com/pricing)). Some counties are marked not for sale; Louisiana has 40 parishes, 18 of them not for sale, and Rhode Island has 1 county ([coverage](https://getparceldata.com/coverage)).
- Arithmetic, files: 2,777 × $199 = **$552,623** (upper bound, as some are not for sale). API: about 9.15M km² ÷ 25 = 366,000 boxes, plus about 148,600 extra full pages, × 3 credits × $0.012 = about **$18,500** (rough). Above 25,000 credits a month it asks buyers to talk to it first.
- Licence: internal use "without restriction", no bulk resale, no FCRA use; the licence to use the data ends on termination. The operator is a sole trader under Polish law ([terms](https://getparceldata.com/terms)).

**5. ReportAll USA (bulk files)**
- 162.0M parcels, 3,230 counties ([store](https://reportallusa.com/store)). Ohio is $5,000, with counties at $200 to $250 and six months of updates ([Ohio](https://reportallusa.com/store/ohio)).
- Arithmetic: the 51 state pages add up to **$210,700 once**. The 2,859 counties priced singly add up to $640,550.
- Licence: commercial use allowed, no resale ([terms](https://reportallusa.com/terms-of-service)).

**Using them only to fill our gaps** (our arithmetic; gap states from the repo's `reports/Data gaps list.md`, partly fixed since)

| Target | Landstats, one-time | RentCast, one month |
|---|---|---|
| 12 states listed as having no statewide owner names (CA DE HI IN MD NE NH NJ RI TN UT WA), 34.6M parcels | $18,485 | 69,268 requests = about $1,113 |
| 10 thin owner-priority states (CA LA MI GA AL SC PA IN OH NJ), 52.0M parcels | $19,635 | 103,930 requests = about $1,633 |
| All 15 owner-priority states | $30,340 | Not worked out |
| One county of 50,000 parcels | $100 to $350 | 100 requests = $6 at the $74 plan's overage rate |

Landstats' stated owner-name fill in those states: CA 97%, IN 98%, OH 99%, GA 99% (owner address only 59%), LA 97%, MI 99%, AL 98%, SC 99%, PA 99%, NJ 91% ([CSV](https://landstats.com/documentation/coverage/coverage.csv)).

### Inferences
- RentCast figures use Landstats' parcel counts, which include commercial land RentCast lacks, so the real request count should be lower.
- What it would link: owner name + mailing address + parcel, the exact key the matcher uses. Effort: one new paged-API adapter for RentCast; a small GeoParquet adapter for Landstats.
- A cheap test exists. RentCast's free plan gives 50 requests a month, or up to 25,000 records, enough to measure owner-name fill in the gap states. It needs an account, so it is the owner's decision.
- New Jersey owner names carry Daniel's Law risk whoever sells them, so get a legal read before loading them.

### Gaps
- RentCast publishes no owner-name fill rate by state or county, and deep paging over a whole state was not tested.
- No seller's record of where its names come from was checked. Landstats says any county or state limit on using the data is a question for the buyer's own counsel ([FAQ](https://landstats.com/documentation/faq.md)).
- Whether any seller is comfortable with debt-collection use was not asked. Silence in the terms is not consent.

## Which property sellers are ruled out, and why?

### Takeaway
BatchData is out on its terms, whatever its price. Most others are screens, metered lookups or quote-only.

### Cited Findings
- **BatchData:** bars use of its services or derived data "for debt collection or marketing/selling debt relief products", as part of its FCRA clause; breach is uncapped ([terms](https://batchdata.io/terms-of-service)).
- **PropertyLayer:** bars skip tracing or debt collection "in a way that violates the law", not all collection. Counties from $160 ([terms](https://propertylayer.com/terms)).
- **Regrid:** Data Store files are licensed for one year, then use must stop or the data be deleted ([store licence](https://app.regrid.com/store/license)). The free "Data With Purpose" programme is not for business use ([programme](https://regrid.com/purpose)). Self-serve API starts at 2,000 records a month ([plans](https://support.regrid.com/reference/plan-options)); the price did not load.
- **RealEstateAPI:** $599 a month for 30,000 records, or $0.10 a record pay-as-you-go ([pricing](https://www.realestateapi.com/pricing/)).
- **PropMix:** ownership and assessment $79 a month for 1,000 calls; mortgages or deeds $129 each ([pricing](https://pubrec.propmix.io/pricingplan)).
- **Melissa:** Property API $1,760 a year for 100,000 records ([pricing](https://www.melissa.com/pricing)).
- **TaxNetUSA:** Texas and Florida bulk only ([data](https://www.taxnetusa.com/data/)); lists $35 for 1,000 records up to $500 for 40,000 ([pricing](https://www.taxnetusa.com/pricing/)). Both states are already held.
- **Land Owl:** counties from $150, states from $3,000, by quote ([home](https://www.landowl.com/)).
- **FreeParcelData:** free, but by earned credits. About 1,986 counties, many snapshots from 2017 to 2020; automated downloading is banned ([home](https://www.freeparceldata.com/), [terms](https://www.freeparceldata.com/legal/terms/)).
- **Estated** is now part of ATTOM ([home](https://estated.com/)). **Dewey** rates are for academic research ([pricing](https://www.deweydata.io/pricing)).
- **Doubtful origin:** Bright Data sells a Propwire dataset ([page](https://brightdata.com/products/datasets/propwire)) and Apify hosts Propwire scrapers ([example](https://apify.com/solidcode/propwire-com-scraper)). These are scraped from a site that blocks robots. Do not use.

### Gaps
- Blocked (403 or robots): Zillow ZTRAX, First American DataTree, CountyOffice, the NETR data store, PropStream's terms.
- Pages that failed or were not reached: Warren Group, Datafiniti pricing, CLILU (HTTP 402; READ ABOUT at $49 to $499 a county).
- Not checked: LightBox, CoreLogic/Cotality bulk pricing, DataTrace, RealtyMole. Acres, LandGlide and SalesGenie gave no bulk-data price on the pages opened.

## Is there cheap national data on recorded documents, liens or judgments?

### Takeaway
**No published national price was found.** What exists is per-lookup, sales-quoted, or state by state.

### Cited Findings
- **UniCourt:** search plans $59, $199 and $399 a month; API and bulk need an Enterprise plan from sales ([pricing](https://unicourt.com/pricing)). About $2,250 a month is READ ABOUT (search summary of software listing sites).
- **Docket Alarm:** $39.99 a month plus use fees, or $99 per user ([pricing](https://www.docketalarm.com/pricing)).
- **RealEstateAPI involuntary liens:** $0.50 to $1 a lookup on top of a plan ([pricing](https://www.realestateapi.com/pricing/)).
- **Searchbug judgment, bankruptcy and lien search:** $7 each ([pricing](https://www.searchbug.com/pricing.aspx)).
- **Apify "Deed & Lien Search":** from $4.25 per 1,000 documents, 652 jurisdictions in 42 states and territories, by name or address lookup only ([page](https://apify.com/shelvick/property-deed-records)). A community scraper of public recorder sites; it would sidestep the project's own per-site access rules. Do not use.
- **Landstats transactions:** 321M+ sale records with grantor and grantee, as CSV, no price shown ([page](https://landstats.com/transactions)). Sales, not liens or judgments.
- **NoticeRegistry:** foreclosure notices, $79, $199 or $399 a month, one state in full on Basic ([pricing](https://www.noticeregistry.com/pricing)).
- **Accutrend:** no price; sales contact ([home](https://www.accutrend.com/)).

### Inferences
- State court and recorder bulk in the repo's earlier price table remains the cheapest real route for judgments.

### Gaps
- Trellis redirects to sign-up; TLO, IRB and CourtListener's site returned 403; Tracers failed to connect; LexisNexis publishes no price. The locate services are per-search tools needing a permissible purpose, not bulk data (general knowledge, not read today).

## What do people, address and company files cost?

### Takeaway
No full national consumer file has a published price. Cheap offers are per match or per thousand, and voter files depend on state law.

### Cited Findings
- **Versium:** $250 for 5,000 match credits, down to $0.02 each at 500,000 ([pricing](https://versium.com/pricing/)).
- **Melissa:** change-of-address API $2,205 a year for 1,000,000 records; phone and address append $14,300 a year for 1,000,000 ([pricing](https://www.melissa.com/pricing)).
- **RealEstateAPI skip trace** $0.05 a match ([pricing](https://www.realestateapi.com/pricing/)); **Tracerfy** from $0.02 a hit ([pricing](https://www.tracerfy.com/pricing)).
- **Consumer lists:** about $50 to $85 per 1,000 names (READ ABOUT, [guide](https://www.mailpro.org/post/mailing-list-pricing/)).
- **Warning (READ ABOUT):** reporting describes about 200 million consumer profiles offered for about $600 on the dark web ([CSO](https://www.csoonline.com/article/3149713/data-enrichment-records-for-200-million-people-up-for-sale-on-the-darknet.html)). A very cheap "all US consumers" file is more likely stolen than a bargain.
- **OpenCorporates:** £2,250 a year for 500 calls a month ([pricing](https://opencorporates.com/pricing/)). Already turned down.
- **OpenSOSData:** $2.50 per 1,000 company records down to $1.20 above 20M; 33M records, "53 US jurisdictions" ([datasets](https://opensosdata.com/datasets/)). All 33M at $1.20 = about $39,600, though orders above 25M need a quote. Officers are not listed and registered agent is "coming soon", so it adds little to matching.
- **VerifySOS:** $0.05 a lookup ([pricing](https://verifysos.com/pricing)). **Enigma:** $20 a month for 2,100 credits ([pricing](https://www.enigma.com/pricing)). Both are lookups.

### Gaps
- No price obtained: L2, Aristotle, TargetSmart, Data Axle, Exact Data, Infutor, People Data Labs, Trestle, Whitepages, Enformion, Cobalt, Middesk, BizAPI (blocked, failed or not published). Voter vendors' eligibility terms were not read.

## Which government files are the best value in the owner's states?

### Takeaway
The best value is free: voter files in NC, OH and FL, plus MI on request. Paid items worth a look are county-level and already in the repo's price table.

### Cited Findings

| State | File | Price | Commercial use | Status |
|---|---|---|---|---|
| NC, OH | Statewide voter file | Free download | No limit found | Prior repo report, not rechecked today |
| FL | Statewide voter extract (has full birth dates, phone, email) | Free, one request a year | No limit found | Prior repo report |
| MI | Voter file by records request | Not stated | No limit found | Prior repo report |
| NJ, TX, SC | Voter file | NJ county list up to $375; TX from $93.75 + $0.0005 a voter; SC $25 to $2,500 | Limited: no solicitation or advertising; SC needs a registered SC voter | Prior repo report |
| GA, AL, WV, NY, PA, CA, LA, IN | Voter file | GA $485; AL capped at $1,000; WV $500 | Barred or likely barred | Prior repo report; WV price READ ABOUT |
| GA | Full corporations database | $1,000 once, or $100 setup + $500 a month by FTP | Needs a signed data agreement (not read) | OPENED, [georgia.gov](https://georgia.gov/bulk-corporations-data) |
| IN | Full business entity file | $9,500 + $500 a monthly update | Not read | READ ABOUT; INBiz returned 403 |
| CA | Business entity "Master Unload" | $100 | Owners not included | Price READ ABOUT, [Kyckr](https://kyckr.com/guides-and-reports/california-company-registry) |
| TX | Weekly new business filings | $20 a week, past 8 weeks only | Not read | READ ABOUT; page returned 404 to us |
| WV | Monthly bulk file of business entities and UCC filings | Not shown before login | Account agreement required (not read) | OPENED as far as the login, [WV SOS](https://apps.wv.gov/SOS/BulkData) |
| NC | Business registration subscription | Not on the page | By contract | OPENED, [NC SOS](https://www.sosnc.gov/online_services/data_subscriptions) |
| FL | Sunbiz company files | Free | Owner said "not now" | OPENED, [Sunbiz](https://dos.fl.gov/sunbiz/other-services/data-downloads/) |

- Voter details come from the repo's `reports/Voter file access by state.md`. County court and recorder bulk (Alachua FL $30 a month, Miami-Dade $110 a folder, Orange County CA $50 a CD, Fresno $70, San Bernardino $0.10 a title, Indiana courts $0.01 a closed case) is in `reports/Nationwide recorder and judgment sweep.md` and was not rechecked.
- No statewide parcel or assessment file for sale was found for AL, GA, LA, MI, PA or SC in one search. The cheapest statewide files seen there are Landstats: AL $1,880, GA $2,050, LA $1,815, MI $2,080, PA $2,145, SC $1,850, together **$11,820** ([coverage pages](https://landstats.com/documentation/coverage)).

### Inferences
- California's $100 company file, if the price holds, is the best paid value here. Check the state's own order page first.
- Georgia's $1,000 file is the next candidate, if it includes officers and their addresses. The page does not say.

### Gaps
- Company bulk prices for AL, LA, MI, NJ, NY, OH, PA and SC were not found; West Virginia's sits behind a login.
- Nothing here is legal advice. Collection use of voter files and of Idaho, Kansas and South Carolina owner data needs counsel.
