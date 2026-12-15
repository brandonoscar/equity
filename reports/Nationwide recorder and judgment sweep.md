# Seven county feeds open as platforms close

A sweep of all 50 states and DC on 2026-12-10 found **seven new free sources that a script may load, every one of them a single county**. No state has a free, automation-permitted statewide recorder index or civil-judgment feed. The most valuable find is the **Hamilton County, Indiana clerk's weekly judgment books and indexes (July 2015 to now)**. It is the first free source outside Florida, Texas, Iowa and Connecticut that names the debtor and the creditor, gives the amount and, in the companion index, the debtor's street address. Four of the seven are recorder indexes:

- **Hamilton County OH** Acclaim record-date search: mortgages, releases, assignments and federal tax liens from at least 1996, with auditor parcel numbers.
- **Fayette County KY** same-day "Daily Notebook": every instrument, judgment liens included.
- **Union County NJ** date-range index: from 1977, under a posted quota of 500 searches a day.
- **Sarpy County NE** Daily Filings.

The other two are Bexar County TX justice-court eviction judgments republished by a housing nonprofit, and Ada County ID's daily court calendar.

Most other counties are closed by their software vendor, not by the county:

- About 101 GovOS PublicSearch offices sit behind Cloudflare.
- Every GovOS CountyFusion host disallows all crawling.
- Fidlar puts bot defense or reCAPTCHA in front of its free search.
- The statewide portals are paid, behind a login or barred by robots.txt: Georgia's GSCCCA, Iowa Land Records, MDLandRec, eClerks LA, Hawaii's Bureau of Conveyances and MyFloridaCounty.

That leaves about 60 county search portals with no automation ban, mostly on Tyler, LandmarkWeb, Acclaim, RecorderWorks and DuProcess. Each needs a disclaimer click, a guest session or a form postback, and whether those are allowed is the owner's decision. Three sources got worse since the 2026-12-07 survey: Colorado's statewide docket CSV is now barred by robots.txt, the Oklahoma State Courts Network (OSCN) now challenges every request, and Wake County NC added a reCAPTCHA. The cheapest paid search account is $15 a month (Berkeley County WV liens and judgments). The cheapest bulk file is $30 a month (Alachua County FL's official-records index extracts).

## Seven county feeds pass every test, and none is statewide

The bar was strict:

- free to use;
- no login, CAPTCHA or bot wall;
- robots.txt and published terms that do not forbid automated fetching.

The sweep built on the 2026-12-07 court and recorder surveys and skipped what they settled. Nine regional and topical teams (Florida, Texas, Midwest, Northeast, Plains and Mountain, Southeast, West, vendor platforms, republished datasets) checked live from one container with an honest non-browser user agent.

Seven new sources pass. Four are plain downloads: one GET per page or file, or a folder listing. The other three work through a search-form postback, the same pattern the project already uses to load the Harris County TX real-property index. Sarpy NE's form also sits behind a "Continue" click past a disclaimer. The table ranks the seven by value to the business question: does a debtor own reachable property with equity behind our lien?

| Rank | Source and place | URL | Record types | History | Format and access | Robots and terms | Cost | Tag |
|---|---|---|---|---|---|---|---|---|
| 1 | Hamilton County Clerk, Judgment Dockets and Small Claim Judgments (Indiana) | [Judgment Documents app](https://secure2.hamiltoncounty.in.gov/judgmentdocuments) | Civil money judgments: debtor, creditor, case number, amount, entry date, book and page; the Index adds the debtor's street address | Dockets 2015-07-02 to 2026-12-05; small claims from 2016-01-01; weekly | Weekly text-layer PDFs; a JSON folder listing from one POST per folder, then GET per file; no login, cookie or CAPTCHA | No robots file on the host; county terms bar only unlawful use | Free | **BUILDABLE** |
| 2 | Hamilton County Recorder, Acclaim "Record Date" search (Ohio) | [SearchTypeRecordDate](https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/Search/SearchTypeRecordDate) | Deeds, mortgages, releases, partial releases, assignments, federal tax liens and releases, child-support liens, notices of commencement | Tested back to 1996; parcel numbers on about 85% of 2005 rows, 19% of 2026 rows, none in 1996 | Form POST of one date, then a JSON grid POST of up to 500 rows per page; "Welcome, Guest"; no login | No robots file on the Acclaim host; the main site disallows only the old `/hcro-pdi/` path; generic disclaimer | Free | **BUILDABLE** (postback; owner flags) |
| 3 | Fayette County Clerk "Daily Notebook" (Kentucky) | [nontemp.php](https://www.fayettedeeds.com/nontemp.php) | Every instrument recorded today: deeds, mortgages, releases, assignments, federal and state tax liens, judgment liens, mechanic's liens, lis pendens | Today only | One GET, HTML table: recording date and time, instrument code, book code, book, page, last and first name; grantees shown in red | No robots file; no terms on the host | Free | **BUILDABLE** |
| 4 | Union County Clerk, Public Land Records date-range search (New Jersey) | [UCPA date search](https://clerk.ucnj.org/UCPA/DocIndex?s=date) | Deeds, mortgages, cancellations, assignments, discharges, lis pendens, foreclosures, federal tax liens and releases, construction liens, notices of unpaid balance | 1977-06-01 to the prior business day | Form POST to `/UCPA/DateResults` by doc type and date range, no name needed; HTML | No robots file; terms allow "150 searches per hour and 500 searches per day"; index marked "copyrighted ... All rights reserved" | Free | **BUILDABLE** (postback; owner flag on copyright) |
| 5 | Bexar County JP eviction judgments, republished by Texas Housers (Texas) | [2024 layer](https://services6.arcgis.com/rGCExTjHPh7S4Hx0/arcgis/rest/services/2024_Bexar_County_Evictions__2__WFL1/FeatureServer/0); [2023 layer](https://services6.arcgis.com/rGCExTjHPh7S4Hx0/arcgis/rest/services/2023_all_eviction_filings/FeatureServer/0) | Justice-court eviction cases: defendant name and address, plaintiff, judgment date, disposition, judgment amount | 2023 and 2024 snapshots | ArcGIS FeatureServer query, 2,000 rows per page, anonymous | No licence or access text on the items | Free | **BUILDABLE** (third-party; housing records) |
| 6 | Sarpy County Register of Deeds "Daily Filings" (Nebraska) | [RODLookup](https://apps.sarpy.gov/RODLookup/) | Every document received: instrument number, grantor, grantee, legal, remarks, type (deeds, deeds of trust, reconveyances), free image | Range of the date search not stated; index books 1857–1990 also online | ASP.NET postback: "Continue" past a disclaimer, then a begin/end-date search; output columns from the [how-to PDF](https://apps.sarpy.gov/RODLookup/HowToSearchDeeds.pdf), not seen live | No robots file; disclaimer covers accuracy only | Free | **BUILDABLE candidate** (click-through and postback; output unverified) |
| 7 | Ada County Court Calendar (Idaho) | [courtcalendarsearch](https://apps.adacounty.id.gov/courtcalendarsearch) | Today's hearings: case number, defendant, hearing type ("Judgment", "Default Hearing", "Eviction"), judge, case type | Today only | One GET, HTML table | Cloudflare-managed robots: `Allow: /` for all agents, `use=reference`, AI crawlers disallowed | Free | **BUILDABLE** (hearings only) |

### Hamilton County IN fills the debtor-address gap

**The Hamilton County IN judgment books are the strongest find.** Each weekly Judgment Book lists who the judgment is against and in whose favor, the case number, the amount, the entry date and the book and page. The matching Index adds the **debtor's street, city and state**, so joining the two on case number gives name, address and amount together ([sample Judgment Book](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/Judgment%20Dockets/2026/2026%201204%20Judgment%20Book%28Hamilton%20County%20Circuit,%20Superior%201,%202%20and%203%29.pdf); [sample Index](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/Small%20Claim%20Judgments/2026/9-25-26%20Index%20%28Hamilton%20County%20Superior%204,%206%20and%207%29.pdf)). The sampled book for 2026-12-04 held 50 judgments, 44 of them civil collections, ranging from about $4.5k to $124k. The researcher estimates **roughly 5,000 to 7,000 judgments a year, and 50,000 or more since mid-2015**. That is a projection from two sampled weeks, not a count.

The debtor address is what makes the books valuable. It lets the matcher's grade-A rule (same name, same address) fire against the statewide Indiana parcel file the project already holds. The county's [Terms of Use](https://www.hamiltoncounty.in.gov/125/Terms-of-Use) bar only unlawful activity. Three limits apply:

- File names are hand-typed and inconsistent, so dates must come from the PDF text.
- No satisfaction field was seen.
- Whether docketing makes the judgment a lien on county real estate was not confirmed this session.

The same Odyssey index report is posted for **111 Indiana court groups, Marion County included, at [public.courts.in.gov/JB](https://public.courts.in.gov/JB)**. But that site falls under the Indiana Supreme Court's [online-services terms](https://www.in.gov/courts/policies/tou/). They prohibit "spiders, robots ... or any other means of extracting data" and "aggregating", and its robots.txt disallows `/*.pdf`. The statewide copy is therefore **BLOCKED (terms)**. The paid route is the OJA bulk program: $0.01 per closed case, $0.10 per open case, or $88 an hour ([IOCS bulk data](https://www.in.gov/courts/iocs/statistics/bulk-data/)). Other Indiana clerks may post their own copies on county hosts the way Hamilton does, and that is worth a county-by-county search.

### Three recorder indexes add open and closed mortgages in three new states

**Hamilton County OH gives Ohio its first mortgage-and-release history.** A one-day search on 2026-12-01 returned 363 instruments:

- 114 deeds, 95 mortgages and 81 releases;
- 8 assignments;
- 7 federal tax liens.

Days in 2005 and 1996 returned 904 and 969 rows. The grid carries grantor, grantee, document type, instrument number, book and page, and the auditor parcel number. It has **no amount field**, so open-mortgage balances stay unknown. It also has no judgment liens, because Ohio certificates of judgment are filed with the clerk of common pleas, not the recorder ([ORC 2329.02](https://codes.ohio.gov/ohio-revised-code/section-2329.02)). The page loads reCAPTCHA v3, but the captcha branch is switched off for the record-date search type, and the county can switch it on at any time.

This sweep's vendor note tagged Hamilton BLOCKED because the recorder's main site disallows `/hcro-pdi/`. The Midwest note shows that path is the county's *old* search on a different host. The Acclaim system, launched 2025-07-21, has no robots file ([launch notice](https://www.recordersoffice.hamilton-co.org/system-launch-acclaim-2025-07-21.html)). The owner should decide whether the old-path disallow signals intent that carries over. A backfill to 1996 is about 7,500 days, or about 20,000 requests at one a second.

**Fayette County KY's Daily Notebook lists every instrument recorded that day**, including judgment liens, federal and state tax liens, mechanic's liens and lis pendens. On 2026-12-10, by 2:56 pm, it showed:

- 145 instruments across 398 party rows;
- 33 deeds, 24 mortgages and 16 releases;
- 5 federal liens and 3 lis pendens.

It shows only the current day, so a loader has to take a snapshot every business day after close. Missed days can be filled only through the clerk's [land-records search](https://www.fayettedeeds.com/landrecords/index.php). That search offers a "Recorded Between" date filter back to 1990 and is capped at 1,000 records per search. It is a postback, so it is an owner decision. The Notebook carries no amounts and no parcel IDs. The Lexington parcel layer has no owner names, so matches will be by debtor name, not by parcel.

**Union County NJ is the only county seen whose terms set a quota instead of banning automation.** The terms say "You may perform up to 150 searches per hour and 500 searches per day" ([terms](https://clerk.ucnj.org/UCPA/DocIndex?s=terms)). A daily increment needs about 24 searches, one per document type. A backfill to 1977 at one search per type per month needs about 14,000 searches, or about four weeks at the quota. Union indexes no judgments, because New Jersey dockets money judgments statewide in the Superior Court. What it adds is mortgages, discharges, assignments, lis pendens, construction liens and federal tax liens. The index footer reads "copyrighted 1997-2026 ... All rights reserved", and what that means for a derived graph is an owner question. No search was submitted, so the result columns are unconfirmed.

### Bexar, Sarpy and Ada are smaller or narrower

**The two Bexar County eviction layers are case-level money judgments with defendant addresses**:

- **2024:** 25,688 rows, 14,595 with an amount (9,695 default judgments, 5,391 judgments for the plaintiff).
- **2023:** 22,927 rows, 11,992 with an amount.

Source: [2024 item](https://www.arcgis.com/home/item.html?id=c5faca7f620b44e8ba54732f72de4b8a); [2023 item](https://www.arcgis.com/home/item.html?id=c983bb378a1c46a28c2e32fb33b06f4d). The Harris JP mapping should carry over. The caveats are serious, though:

- A third party republished the data with no licence and no statement of how it got the records.
- The snapshots are static.
- Eviction judgments are housing records. The project's FCRA rule already bars any housing use, and sealing rules may apply.

**Sarpy NE** is the one large-county recorder in the Plains and Mountain states (KS, NE, SD, ND, OK, CO, WY, MT, ID, UT, NV, NM, AZ) with a free per-day list of every instrument. Its deeds of trust and reconveyances give mortgage open and close events. But its output was never seen live, and it needs a "Continue" click-through before the search. **Ada County ID's calendar** gives hearing-level leads only: no amounts or addresses, one day at a time. On the day checked it held 93 civil case-number matches among about 460 in total.

### Nine earlier finds are buildable but still not configured

Earlier surveys left eight free feeds and one pending decision that are still missing from `config/`. Most are filings or sale lists, not judgment dockets. They remain the cheapest coverage to add, and the owner questions marked below are still open.

| Source | URL | What it carries | Tag and open question |
|---|---|---|---|
| Pennsylvania UJS portal, magisterial district civil and landlord-tenant dockets | [UJS CaseSearch](https://ujsportal.pacourts.us/CaseSearch) | Money judgments up to $12,000 with amounts, by date filed | BUILDABLE pending the owner's choice between portal harvesting and the AOPC bulk policy |
| Alaska Court System "General Civil Cases Filed" | [gencivfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf) | Rolling seven days of statewide civil filings with party names; about 56% debt collection; refreshed daily (last modified 2026-12-10) | BUILDABLE (filings, not judgments) |
| Oregon State Sheriffs' Association sale notices | [WP JSON](https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100) | Statewide writs of execution and judicial foreclosures since 2022-09 | BUILDABLE; owner question on its "All Rights Reserved" notice |
| Thurston County WA sheriff sales | [page](https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales) | Execution sales with cause number and opening bid | BUILDABLE |
| Clark County NV sheriff civil sales | [2026 sales](https://www.clarkcountynv.gov/government/departments/sheriff_civil/sheriff_s_sales/2026-sales) | Case number, APN and address, 2013 onward; no names | BUILDABLE (join on APN) |
| Maricopa County AZ sheriff sales, CivilView | [countyId=47](https://salesweb.civilview.com/Sales/SalesSearch?countyId=47) | Same fetcher as the loaded CivilView feeds | BUILDABLE (empty on 2026-12-07) |
| Alaska "Forcible Entry and Detainer Cases Filed" | [fedfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/fedfiled.pdf) | Monthly eviction filings | BUILDABLE; sealing risk |
| San Bernardino County CA sheriff property sales | [listing](https://wp.sbcounty.gov/sheriff/property-sales-listings/) | About five active sales, as scanned notices | BUILDABLE (tiny) |
| Utah County UT recorder index | configured | Daily index with amounts, parcel serials and release links back to 1979 | BUILDABLE; the 10-year load is pending |

## Platform owners, not counties, now decide most of the map

The biggest finding is structural. Most county land-records indexes run on a few vendor platforms, and several of those platforms block automated access everywhere they run. Consolidation is making this worse. Arlington Capital Partners formed **Neumo** in August 2025 by merging Avenu Insights & Analytics (US Land Records) with ITI and buying GovOS (PublicSearch and CountyFusion) ([Lincoln International](https://www.lincolninternational.com/transactions/arlington-capital-partners-has-formed-neumo-a-new-leader-in-integrated-software-and-payments-solutions-for-local-state-federal-governments/)). LandmarkWeb footers now read "Catalis Courts & Land Records". A single platform policy, such as Cloudflare's managed robots file or a switch to paid sessions, can now flip hundreds of counties at once.

| Platform | Footprint seen | What decides access | Verdict |
|---|---|---|---|
| GovOS PublicSearch (`*.publicsearch.us`) | About 101 offices: TX 51 county clerks plus 2 district clerks, OH 13, MI 10, NM 5, CO 4, PA 4, SC 4, CT 2, and one each in ID, ME, VA, RI, UT, AR, VT and the US Virgin Islands ([GovOS directory](https://kofilehelp.zendesk.com/hc/en-us/categories/4416665665815-GovOS-Cloud-Search-Sites)) | Cloudflare 403 on 10 of 10 hosts in 10 states; robots names ClaudeBot and anthropic-ai with `Disallow: /` and sets `use=reference` ([Dallas robots](https://dallas.tx.publicsearch.us/robots.txt)); Wayne MI charges $6 per 15 minutes | **BLOCKED** platform-wide |
| GovOS/Kofile CountyFusion | Many OH, IL, MI, PA, IN counties; Denver and Arapahoe CO | robots `User-agent: * / Disallow: /` on 7 of 7 hosts ([countyfusion14](https://countyfusion14.govos.com/robots.txt)) | **BLOCKED** platform-wide |
| Fidlar AVA and DirectSearch | "150+" partners in IA, IL, MI, OH, IN, MO, KS, TX, AR, WI, NH | AVA wrapped in F5 bot defense; DirectSearch sends reCAPTCHA v3 tokens with every API call ([St. Louis City](https://mostlouiscity.fidlar.com/MOStLouis/DirectSearch/)) | **BLOCKED**; Tapestry ($8.75 a search in Howard IN) and Laredo ($400 a month in Winnebago IL) **PAID** |
| US Land Records (Avenu, now Neumo), SearchIQS | CT, RI, ME, NY, NJ, OH, MI and others | Cloudflare challenges, logins and subscriptions; SearchIQS robots names Claude agents ([SearchIQS robots](https://www.searchiqs.com/robots.txt)) | **BLOCKED** |
| Cott RecordHub | "350+" offices in 20 states, many CT and VT towns | robots `Disallow: /` ([RecordHub robots](https://recordhub.cottsystems.com/robots.txt)); rates "tailored to meet your office's revenue generation goals" | **BLOCKED / PAID** |
| iDocMarket, Aumentum/Manatron, ArcaSearch, LGS, OKCountyRecords, MyFloridaCounty | Rural CO, KS, MT, ND, WY; Jefferson and El Paso CO, Kootenai ID, Mecklenburg NC, Gregg TX; Laramie WY; Ellis TX; most OK counties; about 19 small FL counties | All disallow crawling in robots.txt, wholly or on the search paths ([MyFloridaCounty robots](https://www.myfloridacounty.com/robots.txt); [iDocMarket robots](https://www.idocmarket.com/robots.txt)) | **BLOCKED** |
| Tyler Self-Service and EagleWeb | 48 working Texas hosts plus counties in CA, CO, NC, NM, ID, NV, MT, UT, WA | Set per county. The default disclaimer is indemnity only, with no automation clause ([Santa Barbara](https://records.sbcrecorder.com/web/user/disclaimer)). Some counties add reCAPTCHA (Wake NC, Ada ID, Bernalillo NM). Weld CO bans "screen scraper, robot, spider" ([Weld](https://erecording.weld.gov/recorder/web/)). Washoe NV bans "automated tools, bots, or scraping technology" ([Washoe](https://icris.washoecounty.us/ssrecorder/user/disclaimer)) | **SEARCH-ONLY or BLOCKED by county** |
| Pioneer/Catalis LandmarkWeb | FL (11 counties), CO, WA, DE, NE, AL, KS, TX | The default text bans "Data Mining (mass downloading)" (King and Clark WA, Citrus FL; [Clark WA](https://e-docs.clark.wa.gov/LandmarkWeb)). Douglas CO and Sussex DE use a short disclaimer with no such clause ([Douglas CO](https://apps.douglas.co.us/LandmarkWeb)) | **BLOCKED by terms** where the default is used; **SEARCH-ONLY** elsewhere |
| Harris Recording Solutions AcclaimWeb | OH, OK, NV, AZ, SC, MS, FL, CA, CO, NJ | Set per county: open record-date search in Hamilton OH; guest search in Horry SC; record date returns 401 to anonymous users in DeSoto MS; invisible reCAPTCHA in Clark NV ([Clark NV](https://recorderecomm.clarkcountynv.gov/AcclaimWeb/Search/SearchTypeDocType)); Cloudflare in Pinal AZ; login in Tulsa OK | **Mixed** |
| NewVision BrowserView / RecordsNG | Erie NY, Bergen and Sussex NJ, Marion and Osceola FL | reCAPTCHA is a per-county switch: off in Erie and Bergen ([Bergen](https://bclrs.co.bergen.nj.us/BrowserView/)), on in Sussex NJ and Marion FL ([Sussex NJ](https://cefile.sussex.nj.us/publicsearch/)) | **SEARCH-ONLY or BLOCKED by county** |
| RecorderWorks, DuProcess, Helion Digital Research Room, Medici | Orange, San Mateo and Contra Costa CA; Rankin, Harrison MS and Seminole, Taylor FL; Multnomah, Clackamas and Marion OR; Washington County UT | No robots files. Click-throughs on DuProcess and Helion; reCAPTCHA in Multnomah and Clackamas; Cloudflare in Harrison | **SEARCH-ONLY or BLOCKED by county** |
| Business Information Systems (BIS) county sites and TitleSearcher | KY, TN, NC, SC, AR, VA | Fayette KY is free with the Daily Notebook; Jefferson KY and Benton AR need accounts; Wilson TN is a subscription; TitleSearcher is priced per county ([TitleSearcher](https://www.titlesearcher.com/pricingpage.php)) | **One BUILDABLE county**; the rest **PAID** or behind a login |

Two patterns follow from the table. First, the counties that remain open run older or home-grown systems: Utah County's ASP pages, the Harris TX search, Union NJ's in-house UCPA, Fayette's BIS page and Hamilton's freshly configured Acclaim. Counties that move to a cloud product tend to lose open access, and Erie NY's planned 2027 switch to paid bulk follows the same path.

Second, the platforms whose rules vary by county can be cleared only one county at a time: Tyler, LandmarkWeb, Acclaim, NewVision and DuProcess. For each one, read the disclaimer, check for a reCAPTCHA, and get the owner's ruling on the click-through. Fidlar's own history is relevant background. It sued a data company that built a "web-harvester" for its Laredo product, and the Seventh Circuit affirmed judgment for the defendant on the federal computer-fraud, Illinois computer-crime and trespass claims ([Fidlar v. LPS, 7th Cir. 2016](https://law.justia.com/cases/federal/appellate-courts/ca7/15-1830/15-1830-2016-01-21.html)). This report draws no legal conclusion from that case.

Open-data portals do not change the picture. A live recheck of the Socrata federated catalog and ArcGIS Hub found only Cook County IL (2011–2015, already loaded) and Macoupin County IL (2015, no party names). Every other hit was a lookup app or a link page, not an index layer ([Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=recorder%20of%20deeds&only=dataset); [ArcGIS Hub](https://hub.arcgis.com/api/v3/search?q=recorded%20documents)). The research and civic-tech world also publishes no free, named, amount-bearing judgment data. LSC, Eviction Lab, Debt Collection Lab, ProPublica, New Mexico Searchlight, MassLandlords and the Georgetown Civil Justice Data Commons all aggregate, strip names or require an agreement. New Mexico Searchlight, for example, says it "did not publish the details of these defendants to protect their identity" ([README](https://raw.githubusercontent.com/searchlightdata/New-Mexico-evictions-database/main/README.md)). Named judgments now come from clerk publications, not from research republications.

## About 60 search portals wait on owner rulings

Roughly 60 county portals carry no automation ban and no CAPTCHA on the pages checked, but each is an interactive search. Whether they can be used turns on a short list of questions that only the owner can answer. The table states each question and what a yes would unlock. It does not answer any of them.

| Owner decision | What a "yes" would unlock | Evidence and precedent |
|---|---|---|
| Does a **search-form postback** with no login and no click-through count as automated fetching? | Hamilton OH and Union NJ (above); Orange and San Mateo CA RecorderWorks; the Fayette KY date search; the WA Digital Archives; the Shelby TN date search; Iowa Courts Online | The Harris TX real-property search is already loaded this way. Union's terms contemplate repeated searches by setting a quota. |
| Does a **disclaimer click-through** (a cookie or a `SetDisclaimer` POST) count as allowed? | Sarpy NE; Sussex DE; Douglas CO; Rankin and DeSoto MS; Horry SC; 18 Texas Tyler counties; San Bernardino, San Joaquin and Santa Barbara CA; Marion OR; about 10 Florida LandmarkWeb and Acclaim counties | Most of these disclaimers are warranty or indemnity text only. Utah County's "personal or informational use" terms were approved by the owner on 2026-12-09. |
| Is a **credential-free guest session** a login? | Tom Green TX (index since 1982); Yellowstone, Lewis & Clark MT; Sevier UT; Bergen NJ export; Erie NY; possibly Spokane WA | Yellowstone says index searching is free, but auto-blocks "excessive access usage rates" and grants unrestricted use only to approved IP addresses ([Yellowstone](https://crdocs.yellowstonecountymt.gov/recorder/web/)) |
| Do **Cloudflare-managed robots files** that allow all agents but name Claude crawlers and set `ai-train=no, use=reference` permit a deterministic pipeline that Claude operates? | Ada ID calendar; Levy, Monroe and Walton FL; Broward FL; Shelby TN (main domain names Claude-Code, ClaudeBot, Claude-Web and anthropic-ai, with a 30-second crawl delay for all agents) | Earlier notes treated these hosts as fine for a few confirmation requests only ([Shelby robots](https://register.shelby.tn.us/robots.txt); [Walton robots](https://www.waltonclerk.com/robots.txt)) |
| Do **use-limiting notices** bar a private records graph? | Union NJ "copyrighted ... All rights reserved"; OSSA "All Rights Reserved"; Volusia FL "not intended to be used for commercial resale" ([Volusia](https://app02.clerk.org/or_m/)); Waukesha WI "noncommercial public use" | None of these bans automation outright |
| Do **free accounts or published shared credentials** count as logins? | Iowa Land Records (all 99 counties, with a daily view cap) ([ILR](https://iowalandrecords.org/resources/search/)); eClerks LA (every parish); Mobile AL; Snohomish WA; Broward FL SFTP; Brevard FL report server | The project rule so far treats all of these as logins |
| Should **unlicensed third-party republications and housing records** be loaded? | Bexar TX evictions; eviction rows in Hamilton IN small claims; Alaska eviction filings; Ada eviction hearings | The FCRA housing ban already applies, and sealing rules may also apply |
| Do **statutory limits on name-and-address lists** reach these uses? | Hamilton IN debtor addresses (IC 5-14-3-3(f) and the repo's existing Indiana flags); the WA Digital Archives (RCW 42.56.070(8)) | Legal questions; not decided here |
| Should the business **write for permission** (not a records request)? | Indiana statewide judgment index; Maricopa AZ Recorder API (terms unreadable behind Cloudflare); Pinellas FL daily index files (robots `Disallow: /`); Yellowstone IP approval; Hawaii's Bureau of Conveyances | Writing to an office was outside the sweep's scope |

The strongest search-only candidates follow, ranked by value to the business question and by how few rulings each needs. "Per-day pull" means what a script would do once each recording day.

| Rank | Candidate | URL | Records and history | Per-day pull needs | Rulings needed |
|---|---|---|---|---|---|
| 1 | Erie County Clerk NY, BrowserView | [BrowserView](https://ecclerk.erie.gov/BrowserView/default.aspx) | Land records from 1986 **and docketed judgments**: transcripts, judgment rolls, satisfactions, assignments, renewals, state tax liens, warrants ([doc types](https://ecclerk.erie.gov/recordsng_web/document_types.html)) | Doc-type plus date-range form; reCAPTCHA present but disabled | Postback; expected to become paid in early Q1 2027 |
| 2 | Maricopa County Recorder AZ public API | [API host](https://publicapi.recorder.maricopa.gov/robots.txt) | Anonymous JSON by recording date and document code (424 deeds of trust on 2026-12-01); "data for the last two years" ([Recorder](https://recorder.maricopa.gov/recording/document-search.html)) | One call per date and code; no roles, amounts or parcels | Whether terms on the Cloudflare-walled main site govern the API |
| 3 | Washington State Digital Archives, county auditor indexes | [Pierce collection](https://digitalarchives.wa.gov/Collections/TitleInfo/27) | Grantor and grantee indexes for Pierce, Spokane, Thurston, Snohomish, Clark, Lewis, Walla Walla, Whitman and others, mostly from the 1960s–80s to 2026; types include Judgment, Lien, Lis Pendens, Federal Tax Lien | POST per collection and year; `/Record/` detail pages disallowed in robots | Postback; RCW 42.56.070(8). The archive's policy treats its free site as the fulfilment of bulk requests ([policies](https://digitalarchives.wa.gov/StaticContent/da_policies)) |
| 4 | San Mateo CA RecorderWorks | [RecorderWorks](https://apps.smcacre.org/recorderworks/) | Grantor and grantee index since 1985; predefined date searches for "liens-state, federal, abstract of judgment" and for notices of default and trustee deeds | Session, then POST `Presentors/AjaxPresentor.aspx` with the predefined type and one date | Postback |
| 5 | Orange CA RecorderWorks | [RecorderWorks](https://cr.occlerkrecorder.gov/RecorderWorksInternet/) | Grantor and grantee index since 1982; doc types include federal tax lien and judgment | Same mechanics, 100 rows per page | Postback |
| 6 | Sussex County DE LandmarkWeb | [LandmarkWeb](https://deeds.sussexcountyde.gov/LandmarkWeb) | Full anonymous index with watermarked images; record-date search ([tiers](https://sussexcountyde.gov/node/17051)) | `SetDisclaimer` POST, then record-date JSON | Click-through |
| 7 | Fayette KY land-records search | [search](https://www.fayettedeeds.com/landrecords/index.php) | 1990 to now; instrument groups incl. judgment liens | One date and one instrument group per POST, under the 1,000-row cap | Postback (backfill for the Notebook) |
| 8 | McLennan and Taylor TX plus 16 smaller Tyler counties | [McLennan](https://mclennancountytx-web.tylerhost.net/web/user/disclaimer) | All real-property instruments, including abstracts of judgment | Disclaimer POST, then doc-type and one-day search; check for `g-recaptcha` each run | Click-through |
| 9 | Shelby County Register TN | [search host](https://search.register.shelby.tn.us/search/index.php) | Date range by instrument type | Slow pace; the host returned HTTP 429 on 2026-12-07 | Postback; named-AI disallow on main domain |
| 10 | Douglas CO LandmarkWeb | [LandmarkWeb](https://apps.douglas.co.us/LandmarkWeb) | Record-date and doc-type search; no automation clause | `SetDisclaimer` POST; Cloudflare passive JS | Click-through |
| 11 | Yellowstone County MT EagleWeb | [crdocs](https://crdocs.yellowstonecountymt.gov/recorder/web/) | Deeds of trust, federal tax liens, construction liens, lis pendens, attachment releases | Guest session, then a recording-date range per doc-type set | Guest session; IP approval for heavy use |
| 12 | Tom Green TX EagleWeb | [EagleWeb](https://tomgreentx.countygovernmentrecords.com/TomGreenTXRecorder/web/) | All real-property instruments since 1982 | Guest login link, then date search | Guest session |
| 13 | Bergen County NJ BrowserView | [BrowserView](https://bclrs.co.bergen.nj.us/BrowserView/) | Deeds, mortgages, discharges, lis pendens, construction and federal liens from 1970 | Doc-type plus date form; guest login only to export | Postback; guest session |
| 14 | Rankin MS DuProcess; Horry SC and DeSoto MS AcclaimWeb | [Rankin](https://www2.rankincounty.org/DUPROCESSWEBINQUIRY); [Horry](https://acclaimweb.horrycounty.org/AcclaimWeb); [DeSoto](https://landrecords.desotocountyms.gov/acclaimweb) | Deeds of trust, construction and federal tax liens, lis pendens | Accept terms, then date by instrument type. DeSoto allows anonymous doc-type search only | Click-through |
| 15 | Florida LandmarkWeb and Acclaim counties: Bay, Indian River, Levy, Martin, Monroe, St. Johns, Walton, Wakulla, Santa Rosa, Duval | e.g. [Indian River](https://ori.indian-river.org/); [Duval](https://or.duvalclerk.com/) | Full Florida official-records index, including certified judgments | Each disclaimer must be read first: Citrus's instance of the same product bans "high volume, automated, electronic processes" ([Citrus](https://search.citrusclerk.org/LandmarkWeb)) | Click-through; per-county terms |
| 16 | Iowa Courts Online; Sacramento Superior Court | [Iowa](https://www.iowacourts.state.ia.us/ESAWebApp/DefaultFrame); [Sacramento](https://services.saccourt.ca.gov/PublicCaseAccess/) | Statewide Iowa docket "without registration"; Sacramento fees dropped | A filing-date or judgment-date mode was not confirmed for either | Postback |

## Paid coverage starts at $15 a month, but bulk starts higher

Paid options split into two kinds that are easy to confuse. **Search subscriptions** are cheap but often forbid scripts even for paying users. GSCCCA bans robots in its terms, Dakota MN's RecordEASE agreement makes password sharing grounds for termination, and Olmsted MN prohibits "large, mass, or continuous downloading". **Bulk files** cost more but come as data. The cheapest bulk options are Alachua FL at $30 a month, Oregon's daily Judgment Index at a $29 add-on, Orange County CA court CDs at $50 each, and San Bernardino's recorder feed at $0.10 a title.

| Price | Source | What you get | Bulk or search | URL |
|---|---|---|---|---|
| $5 single use; $14.95 or $29.95 a month | GSCCCA, Georgia (all 159 counties) | Real estate, lien (since 2004), UCC and PT-61 indexes | Search only; terms ban robots and compiling | [GSCCCA](https://www.gsccca.org/) |
| $15 a month | Berkeley County Clerk WV | Deeds from 1945, deeds of trust from 1918, **liens and judgments from 1998**, releases from 1992 | Search account | [Berkeley](https://berkeleywv.org/541/Electronic-Record-Search) |
| $25 setup + $40 a month | Utah XChange | Statewide court case index | Search account | [XChange](https://www.utcourts.gov/xchange/) |
| $29 a month add-on | Oregon OJCIN | **Daily Judgment Index Reports**, statewide (full bulk $1,200 + $575 a month); terms bar data brokers unless registered as a "Data Reseller" | Bulk report | [fee schedule](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf) |
| $30 a month | Alachua County Clerk BBS, Florida | **Official-records index plus civil case extracts, daily, weekly or monthly**; account activated by the clerk | Bulk extracts | [Clerk BBS](http://clerk-bbs.alachuaclerk.org/) |
| $30 a month or $7 a day | NDRIN, North Dakota | Most counties' recorder index | Search account | [NDRIN](https://ndrinweb3.hplains.state.nd.us/) |
| $33 a month | Maricopa County Justice Courts, Arizona | Monthly new filings, terminations and pending cases; requires a data dissemination agreement and liability insurance | Bulk file | [request form](https://justicecourts.maricopa.gov/media/ttigz4w1/bulk-data-request.pdf) |
| $40 a month + $25 | Knox County Register, Tennessee | Land records | Search account | [Knox](https://rod.knoxcounty.org/internet-service-subscription/) |
| $50 a month per court | Virginia Secure Remote Access; Fairfax CPAN | Circuit-court land records and judgment lien dockets; fee capped by [Va. Code § 17.1-276](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-276/) | Search account | [SRA](https://www.courts.state.va.us/online/sra/home) |
| $50 a month | Hamilton County Register TN; Caddo Parish LA | Land records | Search account | [Hamilton TN](https://register.hamiltontn.gov/OnlineRecordSearch/Home/Welcome.aspx); [Caddo](https://www.caddoclerk.com/web-inquiry/web-access-accounts/) |
| $50 per CD | Orange County Superior Court, California | **Civil and small-claims name index, plain text**; monthly cumulative CD plus a legacy CD back to the earliest data | Bulk file; judgment fields unknown | [order page](https://www.occourts.org/online-services/order-case-indexes) |
| $50 + $50 a month + $2 an image | McLeod County MN LandShark | Land records | Search account | [McLeod](https://mcleodcountymn.gov/government/recorder/property_search_landshark.php) |
| $65 per 30 days or $780 a year | East Baton Rouge Clerk Connect, Louisiana | Civil, mortgage, conveyance and UCC records | Search account | [EBR](https://www.ebrclerk.com/online-access) |
| $70 per month of data | Fresno Superior Court, California | Case index report | Bulk file | [Fresno](https://fresno.courts.ca.gov/online-services/case-information/case-index-ordering) |
| $200 setup + $75 a month per county | eCCLIX, 84 Kentucky counties | Land records | Search account | [eCCLIX](https://ecclix.com/) |
| $110 per folder a month | Miami-Dade Clerk, Florida | Official-records and court data folders | Bulk files | [developers](https://www2.miamidadeclerk.gov/developers) |
| $125 setup + $0.10 per index title + $0.10 per image | San Bernardino County Recorder, California | **Full official-records index and images**, unfiltered, within two business days | Bulk feed | [subscriptions](https://arc.sbcounty.gov/recorderclerksubscriptions/) |
| $150 a quarter | Santa Clara Superior Court, California | Civil case index CD | Bulk file | [Santa Clara](https://santaclara.courts.ca.gov/online-services/case-information-online/requesting-cd-civil-case-index) |
| $250 a month per doc type; $1,000 a month for the table index (from early Q1 2027) | Erie County Clerk, New York | One recording month per purchase; fields include consideration and legal description | Bulk file | [records access](https://www4.erie.gov/clerk/records-access) |
| $400 a month | Winnebago County IL, Fidlar Laredo | Unlimited land-records use | Search client | [Winnebago](https://wincoil.gov/images/departments/recorder/search/Winnebago%20County%20Recorder%20Remote%20Access%202026-2.pdf) |
| $1,000 a month | Jefferson County CO; Nebraska JUSTICE | Daily recorder index and images (Jefferson); statewide trial-court bulk plan (Nebraska) | Bulk | [Jefferson](https://landrecords.co.jefferson.co.us/); [JUSTICE](https://www.nebraska.gov/justicecc/ccname.cgi) |
| $2,500 a year (XML history $3,000) | South Dakota UJS | **Statewide money-judgment docket with debtor address** | Bulk | [UJS judgment query](https://ujsjudgmentquery.sd.gov/) |
| $0.01 per closed case, $0.10 per open case, or $88 an hour | Indiana OJA | Statewide court bulk under a user agreement | Bulk | [IOCS](https://www.in.gov/courts/iocs/statistics/bulk-data/) |
| About $750 + $150 a month | Minnesota MCRO judgments extract | Statewide judgments | Bulk | [MCRO terms](https://publicaccess.courts.state.mn.us/Home/Terms) |
| $2,355 historical + $365 a month + $495 setup and a $5,000 bond | North Carolina RPA civil extract | **Federal tax liens only**; no civil-judgment extract | Bulk | [NCAOC](https://www.nccourts.gov/services/remote-public-access-program/rpa-civil-extracts) |
| $12,500 a year | Wisconsin WCCA REST | Statewide circuit-court data | Bulk API | [REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf) |
| $50 a month + $3 a document, or $1,000 a month unlimited | Hawaii Bureau of Conveyances | Statewide recordings from 1976; automation still banned without written consent | Search account | [RecordEASE](https://bocdataext.hi.wcicloud.com/login.aspx?ReturnUrl=%2f) |

Ranked by fit to the business question, three purchases stand out. South Dakota's $2,500 a year buys a whole state's money-judgment docket with debtor addresses. Alachua's $30 a month buys a Florida county's official-records index, which in Florida carries certified judgments, plus its civil extracts. San Bernardino's $0.10-per-title feed buys a recorder index for a large California county. No daily recording volume was found for San Bernardino, so its monthly cost cannot be estimated yet.

## Three doors closed in the week since the last survey

Several earlier verdicts changed, and most changes went against open access. The table lists them, newest evidence first.

| Source | Earlier verdict | Now | Evidence |
|---|---|---|---|
| Colorado Judicial statewide docket calendar CSV | BUILDABLE (2026-12-07) | **BLOCKED (robots).** `Disallow: /dockets` was added to robots.txt, last modified 2026-12-10 01:32 GMT. One export GET was made before the new file was read; the 878-row file was deleted and nothing was loaded. | [robots.txt](https://www.coloradojudicial.gov/robots.txt) |
| OSCN, Oklahoma | BLOCKED by robots and the 2009 OK 78 order (robots readable on 2026-12-07) | Cloudflare Turnstile challenge on every path, robots.txt included | [oscn.net](https://www.oscn.net/robots.txt) |
| Wake County Register of Deeds NC | SEARCH-ONLY (2026-12-07) | **BLOCKED:** reCAPTCHA v2 on the Self-Service home page | [Wake](https://rodrecords.wake.gov/web/) |
| masslandrecords.com | BLOCKED by Incapsula | BLOCKED by a Cloudflare "Attention Required" captcha | [masslandrecords](https://www.masslandrecords.com/) |
| Alachua County Clerk FL | Scanned index books only | **PAID:** $30 a month Clerk BBS with official-records index and civil extracts | [Clerk BBS](http://clerk-bbs.alachuaclerk.org/) |
| Hawaii Bureau of Conveyances | "free account" per snippets | Account required, robots `Disallow: /`, automation banned; $50 a month + $3 a document or $1,000 a month | [RecordEASE](https://bocdataext.hi.wcicloud.com/login.aspx?ReturnUrl=%2f) |
| Hamilton County Recorder OH | BLOCKED (robots on the old search path) | **BUILDABLE** on the new Acclaim host, launched 2025-07-21, with owner flags | [launch notice](https://www.recordersoffice.hamilton-co.org/system-launch-acclaim-2025-07-21.html) |
| GovOS Dallas and Tarrant robots | `Allow: /$` then `Disallow: /` (2026-12-01) | Cloudflare-managed `Allow: /` with content signals; still HTTP 403 | [Dallas robots](https://dallas.tx.publicsearch.us/robots.txt) |
| Snohomish County Auditor WA | Open search | Free account required from 2026-03-02 | [Snohomish](https://snohomishcountywa.gov/5840/Search-Recorded-Documents) |
| Lucas County Common Pleas OH | Own docket | Moved to re:SearchOH (HTTP 403, registration) on 2026-01-06 | [Lucas](https://lucascountyoh.gov/3707/Online-Dockets) |
| Charleston County ROD Day Book SC | Real-time list | Earlier days removed from 2025-11-03; reCAPTCHA Enterprise token on the form | [Day Book](https://roddaybook.charlestoncounty.gov/) |
| Sedgwick County KS; Wayne County MI | Free or county search | Remote access paid since 2025-02-03 (Sedgwick); GovOS pay-per-session since 2025-08-18 (Wayne) | [Sedgwick](https://www.sedgwick.gov/communications/news-releases/register-of-deeds-upgrades-land-records-system-feb-3-2025/); [Wayne](https://www.waynecountymi.gov/Services/Records/Land-Records) |
| Erie County Clerk NY | Not surveyed | Paid bulk tiers and subscriptions expected in early Q1 2027 | [Erie](https://www4.erie.gov/clerk/records-access) |
| Kern County Recorder CA | Not surveyed | APN search removed 2024-12-09, citing AB 1785 | [Kern](https://www.kerncounty.com/government/departments/assessor-recorder/records/search-for-recorded-documents-or-maps) |
| Kentucky county clerks | Not surveyed | KRS 65.032 requires every clerk to run an online portal, priced at cost; older instruments were due online by 2026-06-30 | [Justia 65.032](https://law.justia.com/codes/kentucky/chapter-65/section-65-032/) |
| Wyoming courts | No remote access | A June 2026 request for information for a remote-access system, estimated at $1.18M–$3.6M to set up | [RFI](https://www.wyocourts.gov/app/uploads/2026/06/2026-WJB-01-Remote-Public-Access-RFI.pdf) |

The Colorado change matters most. It was the one forward-looking statewide court feed in the Plains and Mountain states, and it closed in the same week the project tagged it buildable. It was not in `config/`, so nothing has to be switched off. Other systems are mid-migration: Johnson County KS (fall 2026), Pulaski County AR (from 2026-10-05), Wisconsin's transfer-return system (January 2026) and Montezuma County CO (EagleWeb to Self-Service). They should be rechecked once they settle.

## Every state and DC, side by side

The table gives the best free route in each jurisdiction for recorded land documents and for court money judgments, the cheapest paid or request route, and what the project already loads (FJC federal judgments, loaded for every state, are not repeated). **Bold** marks a new BUILDABLE source. Rows for sources settled in earlier surveys are shortened.

| State | Land records: best free route (tag) | Court money judgments: best free route (tag) | Cheapest paid or other route | Already loaded |
|---|---|---|---|---|
| AL | Mobile and Jefferson probate LandmarkWeb need an account ([Mobile](https://probate.mobilecountyal.gov/records-search)): BLOCKED (login) | Alacourt: PAID per search | Alacourt (~$9.99 a search) | — |
| AK | DNR statewide recorder, robots disallow search: BLOCKED | Court civil-filings PDF: BUILDABLE (filings), not configured | DNR bulk by regulation | — |
| AZ | Maricopa Recorder anonymous JSON API: SEARCH-ONLY candidate; Pinal Cloudflare; Pima paid | Public Access CAPTCHA: BLOCKED; Maricopa sheriff CivilView BUILDABLE, not configured | Maricopa Justice Courts $33 a month | Tucson code liens; Maricopa unsold tax liens |
| AR | Benton BIS account; Pulaski's new host not found: BLOCKED / unverified | OPAD API 403: BLOCKED | TitleSearcher (per county) | — |
| CA | San Mateo and Orange RecorderWorks; San Bernardino, San Joaquin and Santa Barbara Tyler: SEARCH-ONLY. LA has no online index; Alameda and Kern disallow by robots | Sacramento case access: SEARCH-ONLY; others CAPTCHA or login | San Bernardino $0.10 per title; Orange court CD $50 | — |
| CO | Douglas LandmarkWeb: SEARCH-ONLY; Denver and Arapahoe CountyFusion, Jefferson and El Paso Aumentum, Boulder GovOS, Weld terms: BLOCKED | Docket CSV now robots-blocked: BLOCKED | Jefferson $1,000 a month | — |
| CT | 169 town clerks on USLandRecords, SearchIQS, Cott: BLOCKED | Civil inquiry robots `Disallow: /`: BLOCKED | Records requests | SOTS liens |
| DE | Sussex LandmarkWeb record-date search: SEARCH-ONLY; New Castle Cloudflare CAPTCHA | CourtConnect: "Any commercial use ... is strictly prohibited": BLOCKED | Sussex $50 a month | — |
| DC | Recorder on GovOS, index since 1921 ([OTR](https://otr.cfo.dc.gov/service/recorder-deeds-document-images)): BLOCKED | Superior Court WAF CAPTCHA: BLOCKED | Data request under a use agreement | — |
| FL | 55 unloaded counties: 0 BUILDABLE, 16 SEARCH-ONLY, 32 BLOCKED (about 19 through MyFloridaCounty robots), 1 PAID, 6 unresolved | No other free civil bulk | Alachua $30 a month; Miami-Dade $110 per folder | Hillsborough, Hernando, Putnam OR; Hillsborough, Hernando, Citrus civil |
| GA | GSCCCA statewide: PAID, terms ban robots | Court e-access portals need accounts: BLOCKED | GSCCCA $14.95 a month | — |
| HI | Bureau of Conveyances: login, robots, automation ban: BLOCKED | Judiciary CAPTCHA: BLOCKED | BOC $50 a month + $3 a doc | — |
| ID | Ada Tyler reCAPTCHA ([Ada](https://adacountyid-web.tylerhost.net/web/user/disclaimer)); Kootenai Aumentum robots: BLOCKED | **Ada County court calendar: BUILDABLE (hearings)**; iCourt Cloudflare | — | — |
| IL | DuPage name-only search with an anti-bot control: SEARCH-ONLY / BLOCKED; Lake, Will, Kane unverified | re:SearchIL account: BLOCKED | Winnebago Laredo $400 a month | Cook 2011–15; PTAX |
| IN | Lake IN Onyx paid; Marion platform not found | **Hamilton County judgment books and index: BUILDABLE**; statewide index BLOCKED by terms | OJA $0.01–$0.10 a case | Sales disclosures |
| IA | Iowa Land Records (99 counties), free account: BLOCKED (login) | Iowa Courts Online: SEARCH-ONLY | — | Polk sheriff writs |
| KS | Johnson subscription; Sedgwick Laredo: PAID | Portal Cloudflare block and account: BLOCKED | Johnson $175 a month (search) | — |
| KY | **Fayette Daily Notebook: BUILDABLE**; Fayette date search SEARCH-ONLY; Jefferson and Kenton login | KCOJ robots `Disallow: /`: BLOCKED | eCCLIX $75 a month per county | — |
| LA | eClerks LA statewide portal needs an account ([eClerks](https://www.eclerksla.com/home)): BLOCKED | Same parish systems | EBR $65 per 30 days; Caddo $50 a month | — |
| ME | Cumberland i2k 503; York SearchIQS login; Kennebec GovOS: BLOCKED | re:SearchMaine account: BLOCKED | Registry subscriptions (unpriced) | — |
| MD | MDLandRec login ([MDLandRec](https://landrec.msa.maryland.gov/)): BLOCKED | Case Search DataDome: BLOCKED | District Court judgment feed $2,775 + $500 a month ([mdcourts.gov](https://mdcourts.gov)) | SDAT transfers |
| MA | masslandrecords captcha; Salem, Norfolk walls; Barnstable robots: BLOCKED | MassCourts Rule 4: BLOCKED | Bristol North per-minute (unpriced) | — |
| MI | Oakland Super Index (reCAPTCHA keys present) and Macomb free name search: SEARCH-ONLY; Wayne GovOS paid; Kent 403 | MiCOURT hCaptcha: BLOCKED | Wayne $21 an hour commercial; Macomb $25 a day | — |
| MN | Hennepin limited index; eCRV transfers by parcel: SEARCH-ONLY; Ramsey, LandShark: PAID | MCRO bans bots: BLOCKED | LandShark $50 + $50 a month; MCRO ~$750 + $150 a month | — |
| MS | Rankin DuProcess, DeSoto Acclaim: SEARCH-ONLY; Harrison Cloudflare | MEC paid, bots barred: PAID / BLOCKED | MEC $10 a year + $0.20 a page | — |
| MO | St. Louis City Fidlar reCAPTCHA v3: BLOCKED; Jackson free viewing, app not found | Case.net robots and court rule: BLOCKED | Tapestry copies | — |
| MT | Yellowstone and Lewis & Clark EagleWeb guest search: SEARCH-ONLY | District Court portal login: BLOCKED (unverified) | Yellowstone images $100 a year | — |
| NE | **Sarpy Daily Filings: BUILDABLE candidate**; Nebraska Deeds Online (61 counties, name or legal only) ([NDO](https://www.nebraskadeedsonline.us/)): SEARCH-ONLY; Douglas login | JUSTICE $17 a search: PAID | JUSTICE $1,000 a month bulk | — |
| NV | Clark Acclaim reCAPTCHA; Washoe terms ban bots: BLOCKED | Washoe and Las Vegas Justice Court search: SEARCH-ONLY; Clark sheriff sales BUILDABLE, not configured | Washoe bulk by licence | — |
| NH | Hillsborough, Rockingham, Strafford on Fidlar AVA ([AVA](https://ava.fidlar.com/NHHillsborough/AvaWeb/)): BLOCKED | Akamai 403 and account: BLOCKED | — | — |
| NJ | **Union UCPA date-range index: BUILDABLE**; Bergen BrowserView SEARCH-ONLY; Hudson, Sussex CAPTCHA | Statewide judgment docket: Incapsula and bot-ban notice: BLOCKED | Judgment docket reports (unpriced) | SR-1A deeds |
| NM | Bernalillo Tyler reCAPTCHA; five GovOS counties: BLOCKED | Case Lookup terms and court orders: BLOCKED | — | — |
| NY | Erie BrowserView index and judgments: SEARCH-ONLY until 2027; Westchester login; Nassau, Suffolk, Monroe walls | County judgment dockets as at left; UCS Cloudflare | Erie $250 a month per doc type from 2027 | NYC ACRIS |
| NC | Forsyth name search, Cumberland: SEARCH-ONLY; Wake reCAPTCHA; Mecklenburg, Durham robots: BLOCKED | eCourts WAF CAPTCHA: BLOCKED | RPA extract (federal tax liens) $365 a month | — |
| ND | NDRIN statewide: PAID | Court bulk CSV: PAID | NDRIN $30 a month; court $4,200 a year | — |
| OH | **Hamilton Acclaim record-date index: BUILDABLE**; Cuyahoga, Franklin and 11 other GovOS counties, CountyFusion counties: BLOCKED; Summit, Montgomery unreachable | No clerk with free bulk; Montgomery terms ban mining ([PRO statement](https://montgomerycountyclerkoh.gov/ClerkOfCourts/PublicRecordStatement.cshtml)): BLOCKED | Records requests | — |
| OK | OKCountyRecords, okcc.online robots `Disallow: /`, Tulsa login: BLOCKED | OSCN robots, Turnstile and 2009 OK 78: BLOCKED | ODCR subscription | — |
| OR | Marion Helion click-through: SEARCH-ONLY; Multnomah, Clackamas reCAPTCHA | OSSA sheriff-sale JSON BUILDABLE, not configured | OJCIN $29 a month add-on | — |
| PA | Bucks Landex robots; Delaware GovOS; Allegheny, Montgomery accounts: BLOCKED; Chester unreachable | UJS MDJ dockets: BUILDABLE pending owner decision | AOPC bulk ~$80 an hour | Philadelphia RTT |
| RI | 39 towns on USLandRecords, SearchIQS, CountyFusion ([Providence](https://www.providenceri.gov/recorder-of-deeds/)): BLOCKED | DataDome: BLOCKED | — | — |
| SC | Horry Acclaim guest search: SEARCH-ONLY; Charleston Day Book reCAPTCHA; four GovOS counties | Public Index robots `Disallow: /`: BLOCKED | Richland subscription (unverified) | — |
| SD | Minnehaha on-site only: not online | UJS judgment docket: PAID | $2,500 a year | — |
| TN | Shelby date search: SEARCH-ONLY (owner ruling); Davidson, Hamilton, Knox subscriptions | No statewide; Knox hearing dockets only | Knox $40 a month + $25 | — |
| TX | 18 no-CAPTCHA Tyler counties and Tom Green guest EagleWeb: SEARCH-ONLY; 53 GovOS counties, El Paso, Gregg, Ellis robots: BLOCKED | **Bexar JP eviction judgments: BUILDABLE**; Dallas, Travis Odyssey CAPTCHA; re:SearchTX 403 ([Dallas portal](https://courtsportal.dallascounty.org/DALLASPROD/Home/Dashboard/29)) | iDocket subscriptions; Harris data sales | Harris RP; Harris district and JP judgments |
| UT | Utah County: BUILDABLE; Washington County Medici, Sevier EagleWeb: SEARCH-ONLY; Salt Lake, Davis, Weber: PAID | XChange: PAID | XChange $40 a month | Utah County configured |
| VT | About 246 town clerks, many on Cott RecordHub (robots `Disallow: /`): BLOCKED | reCAPTCHA: BLOCKED | Town subscriptions | — |
| VA | Secure Remote Access per circuit clerk, paid by statute ([§ 17.1-279](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-279/)): PAID | GDC CAPTCHA; OCIS bans scripting: BLOCKED | $50 a month per court | — |
| WA | State Digital Archives and Spokane EagleWeb: SEARCH-ONLY; King and Clark terms, Pierce robots, Snohomish account: BLOCKED | AOC dissemination PAID; Thurston sheriff page BUILDABLE, not configured | AOC hourly fees | — |
| WV | Berkeley liens and judgments: PAID; Monongalia reCAPTCHA | Magistrate search CAPTCHA: BLOCKED | Berkeley $15 a month | — |
| WI | Dane Tapestry and Laredo: PAID; Milwaukee 403; DOR transfer returns cookie-gated: SEARCH-ONLY | WCCA CAPTCHA: BLOCKED | WCCA REST $12,500 a year | — |
| WY | Laramie ArcaSearch robots `Disallow: /search` ([robots](https://www.arcasearch.com/robots.txt)): BLOCKED | No remote access to trial records: BLOCKED | — | — |

Read across the table, the counts are stark. **Nine states now have at least one free, loadable recorder source**:

- **Already in the project:** Florida, New York (NYC), Pennsylvania (Philadelphia), Texas (Harris) and Utah.
- **New in this sweep:** Ohio, Kentucky, New Jersey and Nebraska.

Only **three states have a free, named, amount-bearing state-court judgment source**: Florida, Texas and, new this sweep, Indiana. Iowa (Polk sheriff writs) and Connecticut (state lien filings) add narrower judgment-related feeds. Thirty-odd jurisdictions have no free automated route for either record class. There the choice is between paying, filing records requests (which this sweep did not send), or leaving the state uncovered.

## What the sweep could not see

Several hosts never answered from this container, so their rules are unknown:

- Summit County OH EagleWeb (proxy 502);
- Montgomery County OH's recorder search and Akron Municipal Court (connection reset);
- Middlesex, Essex and Ocean NJ;
- Chester PA's EPIN;
- the Carroll and Hillsborough NH registries;
- Brevard, Leon and Okeechobee FL;
- Lubbock, Galveston, Comal, Bastrop, Coryell and Parker TX;
- Greenville SC.

Other hosts returned 403 to the honest user agent and may be keyed on it: Kent MI, Lake IL, Milwaukee County, Lancaster NE, Larimer and Arapahoe CO, Yavapai AZ and Santa Clara CA. Summit OH stands out among the unknowns. Its recorder index has a recording-date search, and its clerk's main site has no robots barrier.

Some platforms were never identified: the Marion County IN recorder, Kane and Will IL, the Lucas OH recorder, St. Louis County MO, Jackson County MO's search app, Pulaski AR's new host, and Columbia, Hardee, Jefferson, Gadsden and Polk FL. **Guilford NC is the most promising of these.** Its vendor's change log mentions a "Not Temp" button, the same Daily Notebook feature that made Fayette KY buildable ([Guilford notice](https://www.guilfordcountync.gov/notice-bis-online-publicpdf/open)). About 150 small Texas counties were not matched to any platform.

Vendor footprints are known only roughly. No customer list could be fetched for Tyler, LandmarkWeb, Acclaim, Cott or US Land Records. The terms of GovOS PublicSearch, US Land Records, Fidlar AVA and RecorderWorks could not be read past their walls. Three follow-ups look cheapest:

- other Acclaim counties with an open record-date search, like Hamilton OH;
- other BIS counties with a public Daily Notebook, like Fayette KY;
- other Indiana clerks posting judgment books on county hosts, like Hamilton IN.

Several facts behind the new sources are still unverified, because almost no searches were submitted:

- Sarpy's output columns and how far back its date search reaches;
- whether the Ada calendar accepts past dates;
- Union's maximum results per page and its result columns;
- Hamilton OH's document-detail endpoint and whether it carries amounts or release links;
- row caps on every search-only portal;
- whether Indiana docketing creates a real-estate lien (IC 34-55-9-2).

Repository-side gaps remain too. Kaggle, data.world and openICPSR need accounts and were not searched. Big Local News bars Anthropic agents in its robots file and was left alone. The CPAL North Texas eviction repository returned 404, and the Innovate Memphis eviction dataset was not found.

Several process facts belong on the record:

- **Searches submitted:** the Midwest researcher submitted Hamilton OH's record-date search for three dates to confirm the output. No other researcher submitted a search.
- **Calls before terms were read:** one Colorado export GET preceded the reading of the new robots file. The file was deleted. About six Indiana statewide index API calls preceded the reading of the Supreme Court terms. No document was downloaded and nothing was loaded.
- **Scratchpad downloads:** the Hamilton IN PDFs and a ProPublica archive were downloaded to the scratchpad only.
- **Search budget:** web-search budgets ran out in the Texas, West, Plains and Mountain, and vendor passes, so some facts rest on search snippets.
- **User agent:** earlier surveys sent a browser string and this one sent an honest non-browser string, which explains some results that differ from the 2026-12-07 notes. OSCN is one example.

## Conclusion

The map of free recorder and judgment data is no longer shaped mainly by state law or county choice. It is shaped by a handful of vendors, and they are consolidating behind bot walls and paid sessions. So the open sources that remain are residues: older systems, in-house builds, or a single county that left a CAPTCHA switched off. Each can close without notice, as Colorado's docket did this week and Erie's index will in early 2027. Any loader built on them should check robots.txt, CAPTCHA markers and terms on every run and stop on a change, not just fail quietly.

The decisions that would move coverage most are no longer about finding sources. They are four owner rulings: postbacks, click-throughs, guest sessions, and Cloudflare's AI-agent content signals. A yes on postbacks and click-throughs alone would turn roughly 40 already-identified county indexes into loadable sources. Next come a short list of purchases where money buys real bulk data rather than a search seat: South Dakota's judgment docket at $2,500 a year, Alachua's index at $30 a month, Oregon's daily judgment index at a $29 add-on, Orange County's court CDs at $50, and San Bernardino's recorder feed at $0.10 a title. Building the seven new county feeds and the nine earlier ones that are ready but not configured comes first, because it needs neither ruling nor money.
