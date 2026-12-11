# Nationwide recorder and judgment sweep: Northeast and Mid-Atlantic (NY outside NYC, NJ, PA, MD, DE, DC, CT, RI, MA, VT, NH, ME)

Checked 2026-12-10. Scope: (a) recorder / county clerk / register of deeds / town clerk land-record indexes (deeds, mortgages, discharges, assignments, judgment liens, tax liens, mechanic's liens, lis pendens) and (b) civil money-judgment data that can be loaded with no login, CAPTCHA or fee.

Method and limits:
- Live checks (marked **[LIVE 2026-12-10]**) were plain GETs of public pages, robots.txt files and one JavaScript bundle. They used an honest non-browser user agent (`equity-records-survey/0.1 (research; non-browser)`) and made a few requests per host. No search form was submitted, nothing was logged into, no CAPTCHA was touched, and no records request, email or form was sent.
- **[SEARCH]** means the item comes from web-search snippets only. **[EARLIER]** means it was settled in earlier notes, cited by file, and not re-checked.
- Names of real people were not copied from any page.
- Skipped as already settled or loaded:
  - Records: NYC ACRIS, Philadelphia RTT, MD SDAT transfers, NJ SR-1A deeds, NJ DOL wage judgments, NY DTF tax warrants, CT SOTS liens.
  - Known items: masslandrecords.com (blocked), Allegheny WPRDC, Maryland judgment bulk (PAID).
  - Sheriff sales: CivilView configs already in `config/liens/`.
  - Parcel and transfer layers: `dc.otr.property_sales`, `vt.tax.property_transfers`, `ct.cama.sales`.
- Hosts unreachable from this container on 2026-12-10, so not verified: `mcrecords.co.middlesex.nj.us`, `press.essexregister.com`, `sng.co.ocean.nj.us` (proxy tunnel closed mid-exchange), `epin.chesco.org`, `www.carrollcountynhdeeds.gov`, `www.hcrdnh.org`.

## Per state: is there a statewide land-records or judgment index, and what can be loaded?

### Takeaway
None of the 12 jurisdictions has a free, no-login, automation-permitted statewide land-records or money-judgment index. The statewide systems all block automated access:
- MDLandRec needs a login.
- masslandrecords sits behind Incapsula.
- The DC Recorder runs on GovOS behind Cloudflare.
- The NJ, NY, MD, DC, CT, RI, VT, NH and ME court portals have bot walls, CAPTCHAs, logins or robots bans.

The one new **BUILDABLE** source is county-level: the **Union County NJ Clerk's date-range land-records search**. Its terms set an explicit quota (500 searches a day) rather than banning automation. Three more county searches can be scripted by day but need an owner decision and a live test: **Sussex DE** (LandmarkWeb), **Bergen NJ** and **Erie NY** (BrowserView). Erie is the only one with **money judgments**, and its anonymous search is expected to be replaced by a paid system in early 2027.

### Cited Findings

#### Per-state table

| State | Source | URL | Record types | History | Format / access | Robots / terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| NY | UCS court portals (WebCivil, eCourts, NYSCEF) | nycourts.gov / iapps.courts.state.ny.us | civil cases, judgments | — | search portals | Cloudflare 403; NYSCEF data "may not be mined" | free | BLOCKED | [EARLIER] `Court judgment survey/northeast.md`; [NYSCEF FAQ](https://iappscontent.courts.state.ny.us/nyscef/live/faq.htm) |
| NY | OCA landlord-tenant XML | nycourts.gov | LT cases, judgment amounts | rolling 5 yrs | XML | de-identified (no names) | free | NOT USEFUL | [EARLIER] `Republished court judgment datasets/ny_courts_lt.md` |
| NY | Erie County Clerk, "Official Records Public Search" (RecordsNG "BrowserView") | https://ecclerk.erie.gov/BrowserView/default.aspx | land records **and docketed judgments**: TRANSCRIPT, JUDGMENT ROLL, SATISFACTION, ASSIGN JUDGMENT, RENEWAL JUDGMENT, STATE TAX LIEN, WARRANT, executions | land records from 1986-01-01 [SEARCH] | Angular page with Document Type + Date Range forms (`docSearchForm`, `fromdate`/`todate`) and name search; images for registered users only | no robots file (404); disclaimer only; reCAPTCHA widgets present but disabled (`ng-if=0`) | index free now; bulk from early Q1 2027: $250/mo (one doc type), $1,000/mo (table index), $5,000/mo (images), per recording month | SEARCH-ONLY (scriptable now) / PAID bulk | [LIVE](https://ecclerk.erie.gov/BrowserView/default.aspx); [doc types LIVE](https://ecclerk.erie.gov/recordsng_web/document_types.html); [bulk prices](https://www4.erie.gov/clerk/records-access) |
| NY | Westchester County Clerk, Westchester Records Online (WRO) | https://wro.westchesterclerk.com/ | deeds (from 1680), mortgages (from 1950), money judgments and liens indexed by name | 1680+ / 1950+ [SEARCH] | every path, including robots.txt, redirects to `/Login/Login.aspx` | login wall | weekly judgment/lien reports "available for purchase" (price not found) | BLOCKED (login); PAID reports | [LIVE](https://wro.westchesterclerk.com/); [Clerk judgments page](https://www.westchesterclerkny.gov/judgment-and-liens) |
| NY | Nassau County Clerk land records (Avenu `i2p.uslandrecords.com`) | https://i2p.uslandrecords.com/ | recorded land documents | — | — | HTTP 403 | — | BLOCKED | [LIVE](https://i2p.uslandrecords.com/); [Nassau land records page](https://www.nassaucountyny.gov/3998/Land-Records) |
| NY | Nassau Land Records Viewer (assessment) | https://lrv.nassaucountyny.gov/ | assessment roll, tax maps, photos | — | viewer | — | free | NOT USEFUL | assessment only, no recorded documents [SEARCH](https://lrv.nassaucountyny.gov/) |
| NY | Suffolk County Clerk kiosk | https://clerk.suffolkcountyny.gov/kiosk/ | land records | 1987+ [SEARCH] | HTTP 403 "Server Maintenance" page | robots `Content-Signal: search=yes,ai-train=no,use=reference`; ClaudeBot disallowed | paid subscription option | BLOCKED | [LIVE robots](https://clerk.suffolkcountyny.gov/robots.txt); [Suffolk online records](https://suffolkcountyny.gov/Departments/CountyClerk/OnlineRecords) |
| NY | Monroe County Clerk "Online Office Records" (IQS) | https://www.monroecounty.gov/clerk-records | land records and judgments | early 1970s+ [SEARCH] | links "Search Online Records - IQS" and "Online Records Subscription" | IQS host behind Cloudflare challenge; robots bans ClaudeBot | subscription | BLOCKED | [LIVE](https://www.monroecounty.gov/clerk-records) |
| NJ | Judiciary Judgment Search / Civil Judgment and Order Docket (CJOD) | portal.njcourts.gov | statewide docketed money judgments (NJ judgments are liens via the Superior Court docket, not county clerks) | CJOD 1984+ | portal | Incapsula; 2024 bot-ban notice | CJOD reports PAID | BLOCKED / PAID | [EARLIER] `Court judgment survey/northeast.md`; [bot notice](https://njcourts.gov/notices/notice-reminder-prohibition-of-use-of-technology-scripts-or-bots-capture-or-transmit-data) |
| NJ | **Union County Clerk, Public Land Records (UCPA)** | https://clerk.ucnj.org/UCPA/DocIndex | Deed, Mortgage, Mortgage Cancellation, Assignment, Discharge, Release, Lis Pendens, Foreclosure, Federal Tax Lien and Release, Construction Lien (and amendment, discharge, bond release, partial release), Notice of Unpaid Balance, UCC, Trade Name, Notice of Settlement | 1977-06-01 to 2026-12-08 | HTML. "Date Range Search" form `POST /UCPA/DateResults`, fields `dt` (doc type), `from`, `to`, `rpp` (results per page), `pOpt` (grantor/grantee). No name required | no robots file (404); Terms allow up to "150 searches per hour and 500 searches per day"; index "copyrighted ... All rights reserved"; no CAPTCHA | free | **BUILDABLE** | [LIVE home](https://clerk.ucnj.org/UCPA/DocIndex?ls=In); [LIVE terms](https://clerk.ucnj.org/UCPA/DocIndex?s=terms); [LIVE date form](https://clerk.ucnj.org/UCPA/DocIndex?s=date) |
| NJ | Bergen County Clerk, Land Records Public Search (BrowserView, same platform as Erie) | https://bclrs.co.bergen.nj.us/BrowserView/ | deeds, mortgages, assignments, discharges, lis pendens, construction and federal liens, tax sale certificates | 1970-01-01+ | Angular page with Document Type + Date Range forms; "log in as Guest" needed to export or print | no robots file (404); disclaimer; 13 reCAPTCHA widgets present but disabled (`ng-if=0`) | free index | SEARCH-ONLY (scriptable) | [LIVE](https://bclrs.co.bergen.nj.us/landrecords/); [record types](https://www.bergencountyclerk.gov/Services/45) |
| NJ | Hudson County Register (Harris Recording Solutions search) | https://hudsoncountyregister.org/property-search-2/ | land records | — | search page carries CAPTCHA markup | — | — | BLOCKED (CAPTCHA) | [LIVE](https://hudsoncountyregister.org/property-search-2/) |
| NJ | Essex Register PRESS; Middlesex Clerk records search; Ocean Clerk SearchNG | press.essexregister.com/prodpress; mcrecords.co.middlesex.nj.us/recordssearch; sng.co.ocean.nj.us/searchapplication | land records (Ocean from 1977-04-01 [SEARCH]) | — | search systems (Ocean "requires software download" [SEARCH]) | unreachable from here | — | SEARCH-ONLY (unverified) | [Essex PRESS](https://press.essexregister.com/prodpress/index.aspx); [Middlesex](https://middlesexcountynj.gov/government/departments/department-of-community-services/office-of-county-clerk/land-records-search); [Ocean](https://sng.co.ocean.nj.us/searchapplication) |
| NJ | Monmouth Clerk OPRS | https://oprs.co.monmouth.nj.us/ | land records (address, block/lot search [SEARCH]) | — | "Website Maintenance" page on 2026-12-10 | no robots file (404) | — | SEARCH-ONLY (unverified) | [LIVE](https://oprs.co.monmouth.nj.us/) |
| PA | UJS Web Portal, Magisterial District civil (MJ-CV) and landlord-tenant (MJ-LT) dockets | https://ujsportal.pacourts.us/CaseSearch | MDJ money judgments with amounts (claims up to $12,000) | 1990s+ (unverified) | Date Filed search (180-day window, results truncate) + PDF docket sheets | no robots file; terms silent on automation; ECR policy routes "bulk" to AOPC | free (AOPC bulk ~$80/hr) | BUILDABLE (owner decision pending) | [EARLIER] `Court judgment survey/northeast.md` |
| PA | Allegheny Dept. of Real Estate, Online Land Records Search | alleghenycounty.us | recorded documents | — | "casual and commercial users register" | registration required | per-page copies; fee schedule | BLOCKED (login) | [SEARCH](https://alleghenycounty.us/Services/Property-Assessment-and-Real-Estate/Recording-Documents/Fee-Schedule/Payment-Options-Online) |
| PA | Allegheny Dept. of Court Records (civil) | https://dcr.alleghenycounty.us/ | civil cases, judgments | — | name search | — | free | SEARCH-ONLY | [EARLIER] `Court judgment survey/northeast.md` |
| PA | Montgomery Recorder of Deeds, Public Access System | montgomerycountypa.gov | deeds, mortgages, satisfactions | — | "members of the public must create an account" | account required | free registration [SEARCH] | BLOCKED (login) | [SEARCH](https://northpennnow.com/news/2024/dec/31/a-montgomery-county-recorder-of-deeds-responsible-for-far-more-than-one-document) |
| PA | Montgomery Prothonotary PSI | https://courtsapp.montcopa.org/psi/v/search/case | civil judgments | — | — | Cloudflare Turnstile | — | BLOCKED | [EARLIER] `Court judgment survey/northeast.md` |
| PA | Bucks Recorder of Deeds (Landex) | https://www.landex.com/ | deeds and land records | 1684+ [SEARCH] | Landex web app | robots.txt `User-agent: * / Disallow: /` | subscription | BLOCKED (robots) | [LIVE robots](https://www.landex.com/robots.txt); [Bucks expansion](https://levittownnow.com/2020/01/25/county-expands-online-deed-records-back-to-1684/) |
| PA | Delaware County Recorder of Deeds (GovOS) | https://delaware.pa.publicsearch.us/ | land records | ~240 years [SEARCH] | GovOS search | robots `Content-Signal ... use=reference`; ClaudeBot and anthropic-ai disallowed; GovOS hosts return Cloudflare 403 | — | BLOCKED | [LIVE robots](https://delaware.pa.publicsearch.us/robots.txt); [Delco GovOS launch](https://delcopa.gov/news/delaware-countys-recorder-deeds-office-launches-govos-cloud-search-tool) |
| PA | Delaware County Office of Judicial Support, C-Track Public Access (Thomson Reuters) | https://delcopublicaccess.co.delaware.pa.us/ | Common Pleas civil dockets and **judgment index** | — | JavaScript single-page app; "public user" option per county guide [SEARCH] | robots.txt path returns the app HTML (no robots file) | free | SEARCH-ONLY (unverified) | [LIVE](https://delcopublicaccess.co.delaware.pa.us/); [county open-records page](https://delcopa.gov/open-records) |
| PA | Chester County EPIN (Recorder "Instruments and Index") | https://epin.chesco.org/ | recorded documents | to county founding [SEARCH] | — | unreachable from here | unknown | SEARCH-ONLY (unverified) | [SEARCH](https://epin.chesco.org/EPIN/help/Hlp_HelpIndex.aspx?FAQ=HLPFAQ) |
| PA | Philadelphia FJD civil docket | https://fjdefile.phila.gov/ | civil, judgments | — | — | reCAPTCHA | bulk $85/hr + $300/report | BLOCKED / PAID | [EARLIER] `Court judgment survey/northeast.md` |
| PA | Monroe County PA prothonotary C-Track judgment index | monroecountypa.gov | judgment index by party, status or case | — | search | — | — | SEARCH-ONLY | [SEARCH](https://monroecountypa.gov/departments/prothonotary/resources/c-track) |
| MD | MDLandRec (statewide land records, all circuit courts) | https://landrec.msa.maryland.gov/ | all recorded land instruments | — | `/` → `/Pages/Search.aspx` → `/Pages/Login.aspx` | login wall | free with account | BLOCKED (login) | [LIVE](https://landrec.msa.maryland.gov/) |
| MD | Judiciary Case Search | casesearch.courts.state.md.us | civil judgments | — | — | DataDome + CAPTCHA | — | BLOCKED | [EARLIER] `Court judgment survey/south_atlantic.md` |
| MD | District Court civil judgment data (DCA-107) | mdcourts.gov | District Court judgments and satisfactions | current | weekly email | — | $2,775 + $500/mo | PAID | [EARLIER] settled |
| MD | District Court eviction data `mvqb-b4hf` | opendata.maryland.gov | eviction events | 2023+ | Socrata | — | free | NOT USEFUL (no names, no amounts) | [EARLIER] `Court judgment survey/south_atlantic.md` |
| DE | Judiciary CourtConnect Judgment Search | https://courtconnect.courts.delaware.gov/ | Superior, CCP and JP judgments, with status and date range | — | last name required | "Any commercial use of data obtained through the use of this site is strictly prohibited." | free | BLOCKED (terms) | [EARLIER] `Court judgment survey/south_atlantic.md` |
| DE | **Sussex County Recorder of Deeds, LandmarkWeb (Pioneer Technology Group v1.5.93)** | https://deeds.sussexcountyde.gov/LandmarkWeb | all recorded instruments; anonymous users see the full index plus watermarked images | — | searches by name, document, book/page, consideration, parcel id, **record date**, instrument number and legal; accept-disclaimer click (`Search/SetDisclaimer`) | no robots file (404); disclaimer is warranty and liability text only, no automation clause; no CAPTCHA markup on the page | anonymous index free; $1/doc download; $50/mo; $300/mo corporate | SEARCH-ONLY (scriptable; BUILDABLE candidate) | [LIVE](https://deeds.sussexcountyde.gov/LandmarkWeb); [FAQ / tiers](https://sussexcountyde.gov/node/17051) |
| DE | New Castle County Recorder | https://www.newcastlede.gov/ | land records | — | — | Cloudflare "Attention Required" CAPTCHA, even on robots.txt | — | BLOCKED | [LIVE](https://www.newcastlede.gov/robots.txt) |
| DE | Kent County Recorder | — | land records | — | paid subscription [SEARCH] | — | subscription (price not found) | PAID | [SEARCH](https://www.searchsystems.net/us/de/recorded-documents) |
| DC | Recorder of Deeds "Online Public Records" (GovOS) | https://washington.dc.publicsearch.us/ | index and images of all recorded documents | since August 1921 | GovOS search | Cloudflare "Attention Required" CAPTCHA (HTTP 403); robots `use=reference`; ClaudeBot disallowed | — | BLOCKED | [LIVE](https://washington.dc.publicsearch.us/); [OTR page](https://otr.cfo.dc.gov/service/recorder-deeds-document-images) |
| DC | Superior Court Portal (Odyssey) / data requests | portal-dc.tylertech.cloud | civil, L&T, small claims | — | — | AWS WAF CAPTCHA; bulk only by request under a data use agreement (DUA) | — | BLOCKED | [EARLIER] `Court judgment survey/south_atlantic.md` |
| CT | Judicial civil / small claims inquiry | civilinquiry.jud.ct.gov | civil, small claims | — | — | robots `Disallow: /` | — | BLOCKED | [EARLIER] `Court judgment survey/northeast.md` |
| CT | 169 town clerk land records on vendor portals (USLandRecords, SearchIQS, Cott RecordHub "CT Town Clerks Portal") | uslandrecords.com, searchiqs.com, recordhub.cottsystems.com | deeds, mortgages, releases, judgment liens, lis pendens (judgment liens are recorded in town land records) | varies by town (e.g. Glastonbury index to 1693 [SEARCH]) | name search; guest login for index | USLandRecords: Cloudflare JS challenge; SearchIQS: Cloudflare challenge, ClaudeBot disallowed; RecordHub: robots `Disallow: /` | free index with guest login; printing paid | BLOCKED | [LIVE uslandrecords](https://www.uslandrecords.com/); [LIVE searchiqs robots](https://www.searchiqs.com/robots.txt); [LIVE RecordHub robots](https://recordhub.cottsystems.com/robots.txt); [CATIC town list](https://catic.com/agents/resources/land-records/connecticut) |
| RI | 39 city/town land evidence records (25 online) on USLandRecords, IQS and Kofile CountyFusion | uslandrecords.com, searchiqs.com, countyfusion10.kofiletech.us | land evidence records | varies | Providence uses `countyfusion10.kofiletech.us/countyweb/login.do?...town=ProvidenceRI` (a guest login page) | Cloudflare on USLR and IQS; Kofile requires login | — | BLOCKED | [ri.gov count](https://ri.gov/towns/landtaxdata/); [LIVE Providence page](https://www.providenceri.gov/recorder-of-deeds/) |
| RI | Judiciary Public Portal | publicportal.courts.ri.gov | civil | — | — | DataDome | — | BLOCKED | [EARLIER] |
| MA | masslandrecords.com (most of the 21 registries) | masslandrecords.com | all registry records | ~1948+ searchable | — | Incapsula | — | BLOCKED | [EARLIER] |
| MA | Registries with their own sites: Essex South (salemdeeds), Norfolk, Barnstable | salemdeeds.com, norfolkdeeds.org, search.barnstabledeeds.org | registry index and images | — | — | Salem: Incapsula. Norfolk: robots allows all but the site serves a Cloudflare CAPTCHA. Barnstable search: robots `Disallow: /` plus a "Confirm You Are Not A Robot" page | Barnstable index stated free | BLOCKED | [LIVE salem](https://www.salemdeeds.com/); [LIVE norfolk](https://www.norfolkdeeds.org/); [LIVE barnstable](https://search.barnstabledeeds.org/) |
| MA | Plymouth and Bristol North (Taunton) registries | plymouthdeeds.org, tauntondeeds.com | registry index | — | Plymouth "Search Records" link errored; site shows Login/Subscribe | CivicPlus robots (admin paths only) | Bristol North: registration, setup fee, per-minute charges [SEARCH] | PAID / unverified | [LIVE](https://www.plymouthdeeds.org/); [SEARCH](https://www.searchsystems.net/us/ma/recorded-documents) |
| MA | MassCourts | masscourts.org | civil | — | — | Trial Court Rule 4 refuses bulk; scraping banned | — | BLOCKED | [EARLIER] |
| VT | ~246 town clerks (113 with an online portal in 2022), many on Cott RecordHub | recordhub.cottsystems.com | land records | varies (e.g. Brattleboro to 1813 [SEARCH]) | guest sign-in for index | RecordHub robots `Disallow: /` | guest index free; out-of-office access by subscription in some towns | BLOCKED | [LIVE robots](https://recordhub.cottsystems.com/robots.txt); [VT search results](https://calaisvermont.gov/land-records/); [2022 fee report](https://legislature.vermont.gov/Documents/2022/WorkGroups/House%20Ways%20and%20Means/Reports%20and%20Resources/W~Municipal%20Clerks%20and%20Treasurers%20Association~Municipal%20Statutory%20Fee%20Report~1-14-2022.pdf) |
| VT | Judiciary portal | portal.vtcourts.gov | civil | — | — | reCAPTCHA | — | BLOCKED | [EARLIER] |
| NH | nhdeeds.org | https://www.nhdeeds.org/ | directory of registries | — | — | HTTP 403 | — | BLOCKED | [LIVE](https://www.nhdeeds.org/) |
| NH | Fidlar AVA: Hillsborough, Rockingham, Strafford registries | https://ava.fidlar.com/NHHillsborough/AvaWeb/ (also NHRockingham, NHStrafford) | registry index (Hillsborough index to 1952 [SEARCH]) | — | Angular app with StartDate/EndDate/DocumentType search | no robots file (404); the app bundle loads Google reCAPTCHA v3 and has `ShowCaptchaDialog` / `validCaptchaRequiredResultAction` | index free, prints paid [SEARCH] | BLOCKED (CAPTCHA in search flow) | [LIVE app](https://ava.fidlar.com/NHHillsborough/AvaWeb/) |
| NH | Courts | courts.nh.gov | civil | — | — | Akamai 403; account | — | BLOCKED | [EARLIER] |
| ME | Maine Registry of Deeds Association hub | https://www.maineregistryofdeeds.com/ | links to the 17 county registries | — | information only | robots allows all | — | NOT USEFUL | [LIVE](https://www.maineregistryofdeeds.com/searching) |
| ME | Cumberland (Avenu i2k + SearchIQS), York (SearchIQS login), Aroostook (subscription) | i2k.uslandrecords.com/ME/Cumberland/D/Default.aspx; searchiqs.com/MECBL, /MEYOR | registry index | Knox 1760+ [SEARCH] | — | i2k returned 503; IQS behind Cloudflare and login | subscriptions | BLOCKED / PAID | [LIVE Cumberland links](https://www.cumberlandcountyme.gov/departments/registry_of_deeds/); [LIVE York links](https://www.yorkcountymaine.gov/registry-of-deeds) |
| ME | re:SearchMaine courts | — | civil | — | — | account required | — | BLOCKED | [EARLIER] |

Supporting facts:
- Union NJ terms, verbatim: "You may perform up to 150 searches per hour and 500 searches per day. Exceeding this will result in your being denied access to the web site." The footer adds "This Index is copyrighted 1997-2026. County of Union, New Jersey -- Union County Clerk. All rights reserved." — [LIVE terms](https://clerk.ucnj.org/UCPA/DocIndex?s=terms)
- Union NJ coverage text: "information recorded into the Official Land Records of Union County, New Jersey from June 1, 1977 through December 8, 2026 ... the data included on this web site will permit a searcher to locate documents by name within a specific time period". Imaging before January 1986 is in progress. — [LIVE](https://clerk.ucnj.org/UCPA/DocIndex?ls=In)
- Erie County NY announced changes "anticipated to take effect when the new system goes live in early Q1 2027":
  - Subscriptions: $10/day, $65/week, $250/month, $2,500/year, "one concurrent login".
  - Bulk "Single Document Index" (one doc type, one recording month): $250/month. Fields: recording date, file number, doc type, consideration, legal description.
  - "Table Index Data" (multiple doc types, one recording month, machine-readable): $1,000/month.
  - Public images: $5,000/month.
  - An escrow deposit of at least $250 is required.
  - Source: [Erie Clerk records-access page](https://www4.erie.gov/clerk/records-access)
- Erie's current rules page: "Anyone may log on directly to our website to search thousands of Erie County records." Images are viewable only on public terminals or by registered users. — [Erie general rules](https://www4.erie.gov/clerk/general-rules-requesting-information); [LIVE doc-types page](https://ecclerk.erie.gov/recordsng_web/document_types.html)
- Sussex DE disclaimer, verbatim excerpt: "The Sussex County Recorder of Deeds Office presents the information on this web site as a service ... The Recorder of Deeds and Sussex County make no warranty or guarantee concerning the accuracy or reliability of the content". It has no automation, bulk or commercial clause. — [LIVE](https://deeds.sussexcountyde.gov/LandmarkWeb)
- Sussex DE tiers: anonymous browsing "Can see all index information and watermarked images", with no download or print. Registered users pay $1 per document. Individual unlimited is $50/month; corporate is $300/month. — [Sussex FAQ](https://sussexcountyde.gov/node/17051)
- DC: "When you click 'Online Public Records' you will leave the District of Columbia Government website and go to a private website". The index runs from August 1921. — [OTR Recorder page](https://otr.cfo.dc.gov/service/recorder-deeds-document-images)

### Inferences
- New Jersey county clerks do not index court money judgments. Union's doc-type list has no judgment type, and NJ judgments are docketed statewide in the Superior Court CJOD. So NJ county sources add mortgages, discharges, assignments, lis pendens, construction liens and federal tax liens, not judgments.
- In New York, money judgments become liens when docketed with the county clerk. That makes Erie the only NY county seen with an anonymously searchable judgment docket that supports doc-type plus date queries. That window probably closes in early 2027, when Erie's new system and its paid bulk tiers arrive.
- The Union quota (500 searches a day) is enough for a daily incremental of about 24 doc types at one search each. A backfill would take weeks. Example: one search per doc type per month is about 288 searches per year of history, so about 14,000 searches for 1977-2026, or about 28 days at quota, before pagination. The maximum `rpp` was not tested.

#### Ranked BUILDABLE (and near-BUILDABLE) sources
1. **Union County NJ Clerk, UCPA Date Range Search**: BUILDABLE, and new.
   - Free, no login, no CAPTCHA, no robots file.
   - Its terms set a quota instead of banning automation.
   - Covers mortgages, discharges, assignments, lis pendens, construction liens and federal tax liens back to 1977.
   - Owner question: the "copyrighted ... All rights reserved" notice on the index.
2. **PA UJS portal, MDJ civil and landlord-tenant judgments**: BUILDABLE, carried from `Court judgment survey/northeast.md`. The owner still has to decide between portal harvesting and the AOPC bulk policy.
3. **Tyler CivilView sheriff sales, NJ and PA**: BUILDABLE and already loaded. Nothing new here.
4. **Sussex DE LandmarkWeb record-date search**: near-BUILDABLE. Free anonymous index, no robots file, no automation clause, and a record-date search mode. It still needs one live test of the record-date search: accept the disclaimer, then read the results JSON.
5. **Bergen NJ BrowserView doc-type + date search**: near-BUILDABLE. reCAPTCHA is built in but switched off, so it can be turned on without notice.
6. **Erie NY BrowserView, land records plus judgments**: near-BUILDABLE until the early-2027 system change. After that the alternative is PAID: $1,000/month for Table Index Data, or $250/month per doc type.

```yaml
- state: NJ
  source_id: nj.union.clerk_land_records
  url: https://clerk.ucnj.org/UCPA/DocIndex?s=date
  format: html-table (form POST /UCPA/DateResults; fields dt, from, to, rpp, pOpt)
  doc_types: {1: Deed, 2: Mortgage, 3: Mortgage Cancellation, 4: Assignment, 6: Discharge, 5: Release,
              7: Lis Pendens, 17: Foreclosure, 10: Federal Tax Lien, 30: Fed Tax Release, 32: Construction Lien,
              33: Const Lien Amend, 35: Const Lien Discharge, 34: Const Lien Bond Rel, 36: Const Lien Partial Rel,
              31: Notice of Unpaid Bal, 50: NUB Discharge, 59: NUB Amendment, 11: UCC, 15: Notice of Settlement}
  date_range: 1977-06-01 to present (index current to the prior business day on 2026-12-10)
  robots: none (404)
  terms: "up to 150 searches per hour and 500 searches per day"; index "copyrighted ... All rights reserved" (owner question)
  how_to_fetch: one POST per doc type per day for increments (about 24/day); backfill by month windows within quota; slow pacing (>=30 s between searches keeps under 150/hour)
  checked_on: 2026-12-10 (pages read, search not submitted)
```

### Gaps
- No search was submitted anywhere, so these are not confirmed:
  - Union's maximum results per page, the result columns (consideration, block/lot) and whether a detail page exists.
  - Whether LandmarkWeb's record-date search or the BrowserView API needs a CAPTCHA token on the server side.
- Not reached from this container: Middlesex, Essex and Ocean NJ, Chester PA, and the Carroll and Hillsborough NH registry home pages. Their access rules are unverified.
- Not checked: the other NJ counties (Passaic PRESS, Morris, Camden, Somerset, Mercer and others), the NY counties beyond the big five (Onondaga, Albany, Orange, Rockland, Dutchess), the PA counties beyond the Philadelphia collar and Allegheny, Kent DE pricing, the Allegheny and Montgomery PA subscription prices, and Westchester's weekly judgment report price.
- The vendor behind RecordsNG/BrowserView (Erie, Bergen; Cape May is referenced in Bergen's page comments) is not named on the pages. It was not identified.

## Per big county: platform, bulk files or open index pages, robots/terms, cost

### Takeaway
Most of the populous counties are behind a login or a bot wall, or sell their data:
- **Login or bot wall:** Nassau, Suffolk, Westchester and Monroe in NY; Hudson in NJ; Allegheny, Montgomery, Bucks and Delaware in PA; New Castle in DE; MD statewide.
- **Paid:** Erie's 2027 bulk tiers; Kent DE and Bristol North MA subscriptions.

Four big counties expose an anonymous index with doc-type plus date queries: Union NJ, Bergen NJ, Erie NY and Sussex DE. Of these, only Erie includes money judgments.

### Cited Findings
- New York:
  - **Erie**: Angular BrowserView with Document Type and Date Range search, reCAPTCHA disabled, no robots file. Doc types include judgments and satisfactions. Bulk becomes PAID in early 2027 — [LIVE](https://ecclerk.erie.gov/BrowserView/default.aspx); [prices](https://www4.erie.gov/clerk/records-access)
  - **Westchester**: WRO redirects every path to a login page [LIVE](https://wro.westchesterclerk.com/). Judgments and liens are "indexed by name", and weekly reports are sold — [Clerk page](https://www.westchesterclerkny.gov/judgment-and-liens)
  - **Nassau**: Avenu `i2p.uslandrecords.com` returns 403 [LIVE](https://i2p.uslandrecords.com/)
  - **Suffolk**: kiosk returns a 403 maintenance page; robots bans ClaudeBot; paid subscription — [LIVE](https://clerk.suffolkcountyny.gov/robots.txt); [Paid subscription instructions](https://clerk.suffolkcountyny.gov/kiosk/Instructions/pdf/Paid%20Subscription%20Instructions.pdf)
  - **Monroe**: IQS search plus "Online Records Subscription" — [LIVE](https://www.monroecounty.gov/clerk-records)
- New Jersey:
  - **Union**: BUILDABLE (see the first section) — [LIVE](https://clerk.ucnj.org/UCPA/DocIndex?s=terms)
  - **Bergen**: BrowserView from 1970, reCAPTCHA disabled, guest login for export — [LIVE](https://bclrs.co.bergen.nj.us/BrowserView/)
  - **Hudson**: CAPTCHA on the property search page — [LIVE](https://hudsoncountyregister.org/property-search-2/)
  - **Essex**: PRESS [SEARCH](https://press.essexregister.com/prodpress/index.aspx). **Middlesex** [SEARCH](https://middlesexcountynj.gov/government/departments/department-of-community-services/office-of-county-clerk/land-records-search). **Ocean** SearchNG from 1977 [SEARCH](https://sng.co.ocean.nj.us/searchapplication). All three were unreachable here.
  - **Monmouth**: OPRS was down for maintenance — [LIVE](https://oprs.co.monmouth.nj.us/)
- Pennsylvania:
  - **Allegheny**: land-records search needs registration — [SEARCH](https://alleghenycounty.us/Services/Property-Assessment-and-Real-Estate/Recording-Documents/Fee-Schedule/Payment-Options-Online)
  - **Montgomery**: account required — [SEARCH](https://northpennnow.com/news/2024/dec/31/a-montgomery-county-recorder-of-deeds-responsible-for-far-more-than-one-document)
  - **Bucks**: Landex, robots `Disallow: /` — [LIVE](https://www.landex.com/robots.txt)
  - **Delaware Co**: GovOS, ClaudeBot disallowed — [LIVE](https://delaware.pa.publicsearch.us/robots.txt)
  - **Delaware Co OJS**: C-Track judgment index is an app (unverified) — [LIVE](https://delcopublicaccess.co.delaware.pa.us/)
  - **Chester**: EPIN, unreachable — [SEARCH](https://epin.chesco.org/EPIN/help/Hlp_HelpIndex.aspx?FAQ=HLPFAQ)
- Mid-Atlantic:
  - **Maryland, all counties**: MDLandRec login — [LIVE](https://landrec.msa.maryland.gov/)
  - **Delaware**:
    - New Castle: Cloudflare CAPTCHA — [LIVE](https://www.newcastlede.gov/robots.txt)
    - Sussex: anonymous LandmarkWeb — [LIVE](https://deeds.sussexcountyde.gov/LandmarkWeb)
    - Kent: paid — [SEARCH](https://www.searchsystems.net/us/de/recorded-documents)
  - **DC**: GovOS with a Cloudflare CAPTCHA — [LIVE](https://washington.dc.publicsearch.us/)
- New England:
  - **Massachusetts registries**:
    - Salem: Incapsula [LIVE](https://www.salemdeeds.com/)
    - Norfolk: Cloudflare CAPTCHA [LIVE](https://www.norfolkdeeds.org/)
    - Barnstable: robots `Disallow: /` plus a bot check [LIVE](https://search.barnstabledeeds.org/robots.txt)
  - **Maine**: Cumberland and York are on IQS or Avenu — [LIVE](https://www.cumberlandcountyme.gov/departments/registry_of_deeds/); [LIVE](https://www.yorkcountymaine.gov/registry-of-deeds)
  - **New Hampshire**: Hillsborough, Rockingham and Strafford are on Fidlar AVA, whose bundle includes reCAPTCHA v3 — [LIVE](https://ava.fidlar.com/NHHillsborough/AvaWeb/)
  - **Providence RI**: Kofile CountyFusion login — [LIVE](https://www.providenceri.gov/recorder-of-deeds/)

### Inferences
- The county platforms that remain open (Union's in-house UCPA, the RecordsNG/BrowserView deployments, and Sussex's LandmarkWeb) are older on-premises systems. Counties migrating to GovOS, IQS, Avenu or Fidlar lose open access, because those clouds add Cloudflare, reCAPTCHA or robots bans. Erie's 2027 change follows the same pattern, so any build on Erie or Bergen should expect to break.
- For NY judgments specifically, the realistic legal routes are paid or by request:
  - Erie bulk at $1,000/month or $250 per doc type per month.
  - Westchester weekly reports (price unknown).
  - FOIL requests for index exports (see `Recorder data records laws by state/northeast.md`, NY score 4).

### Gaps
- No bulk price was found for Nassau, Suffolk, Westchester, Monroe, any NJ county, or any PA county except Erie NY's.
- Whether Bergen sells bulk index data (as Erie will) was not found.

## Republished or civic-tech datasets with money judgments

### Takeaway
No new named, amount-bearing judgment dataset was found for these states. Every civic-tech or official dataset is aggregated, has had names removed, or is licensed:
- **Aggregated:** MassLandlords, MA Trial Court c.239 §15 reports, LSC CCDI.
- **Names removed:** NY OCA landlord-tenant data, MD `mvqb-b4hf`.
- **Licensed:** Case Harvester (MD), Eviction Lab, Georgetown Civil Justice Data Commons.

### Cited Findings
- MassLandlords publishes monthly eviction filing and outcome reports but states "We currently do not report on individual renter names". Its 2021 outcomes report covered 22,783 cases — [MassLandlords eviction data](https://masslandlords.net/policy/eviction-data/); [Outcomes 2021](https://masslandlords.net/policy/eviction-data/outcomes-2021/)
- The MA Trial Court publishes monthly G.L. c. 239 §15 summary process reports. They give counts of default judgments and executions, with supplementary data on Tableau. They are aggregates only — [Oct 2026 report](https://www.mass.gov/doc/chapter-239-section-15-monthly-report-october-2026/download)
- Eviction Lab's records include party names, addresses and money judgments, but access is by agreement. The Georgetown Civil Justice Data Commons serves "authorized researchers" only. LSC CCDI's eviction tracker offers aggregate downloads — [Eviction Lab methods](https://evictionlab.org/methods/); [LSC CCDI](https://civilcourtdata.lsc.gov/data/eviction); [Georgetown](https://www.law.georgetown.edu/tech-institute/?p=538)
- Already settled in [EARLIER] notes:
  - NY OCA landlord-tenant XML and its Housing Data Coalition copy have names removed (copy is CC BY-NC-SA).
  - MD eviction data `mvqb-b4hf` has no names or amounts.
  - Case Harvester MD is licensed.
  - Debt Collection Lab CT is aggregates only.
  - Sources: `Republished court judgment datasets/ny_courts_lt.md`, `github_and_data_repos.md`, `Court judgment survey/south_atlantic.md`.
- Already loaded and relevant: NJ DOL WALL and Watchlist, NY DTF warrants, MD MHIC Guaranty Fund awards, NYC OATH judgments, DE and VT top-100 delinquent lists (all in `config/liens/`).

### Inferences
- Named eviction and debt-collection data in the Northeast has moved behind licences, with names removed, or behind sealing laws. MD sealing came in 2024, per [EARLIER] notes. A judgment graph should not expect a civic-tech shortcut here.

### Gaps
- Philadelphia, Pittsburgh, Boston and NJ were not searched beyond one broad query this round. Earlier notes found only analysis repositories (Philadelphia) and WPRDC foreclosure and tax-lien sets (Pittsburgh).

## Vendor platforms covering the long tail and their access rules

### Takeaway
Every land-records vendor that serves the long tail of Northeast towns and counties blocks automated access in some way:
- **robots ban:** Landex, Cott RecordHub.
- **Cloudflare plus a ClaudeBot ban:** SearchIQS, GovOS.
- **Cloudflare or 403:** Avenu/Catalis USLandRecords.
- **Login:** Kofile CountyFusion.
- **reCAPTCHA in the app:** Fidlar AVA.

The exceptions are single-county deployments: Pioneer LandmarkWeb in Sussex DE (anonymous), and RecordsNG/BrowserView in Erie and Bergen, where reCAPTCHA is present but switched off.

### Cited Findings

| Vendor / platform | Where seen in region | Live finding (2026-12-10) | Tag |
|---|---|---|---|
| Avenu/Catalis USLandRecords (`www`, `i2p`, `i2k`.uslandrecords.com) | CT towns (Watertown, Barkhamsted), RI (North Providence, Newport), NY Nassau, ME Cumberland | www: Cloudflare JS challenge; i2p: 403; i2k: 503; robots 404 — [LIVE](https://www.uslandrecords.com/) | BLOCKED |
| IQS SearchIQS | CT (Waterbury and others), RI (Smithfield, Richmond), NY Monroe, ME York and Cumberland | Cloudflare "Just a moment"; robots `Content-Signal: search=yes,ai-train=no,use=reference`; ClaudeBot, anthropic-ai and Claude-Web disallowed; guest or subscription login — [LIVE robots](https://www.searchiqs.com/robots.txt) | BLOCKED |
| Cott Systems RecordHub ("CT Town Clerks Portal") | CT (Newington, Clinton, Manchester), VT towns | robots.txt `User-agent: * / Disallow: /` — [LIVE](https://recordhub.cottsystems.com/robots.txt) | BLOCKED (robots) |
| Kofile CountyFusion | Providence RI | `login.do` guest login entry — [LIVE link source](https://www.providenceri.gov/recorder-of-deeds/) | BLOCKED (login) |
| GovOS / Kofile `*.publicsearch.us` | DC Recorder, Delaware Co PA | Cloudflare CAPTCHA 403 (DC); robots `use=reference` with ClaudeBot disallowed — [LIVE DC](https://washington.dc.publicsearch.us/); [LIVE Delco robots](https://delaware.pa.publicsearch.us/robots.txt) | BLOCKED |
| Landex | Bucks PA (and other PA counties per [EARLIER]) | robots `User-agent: * / Disallow: /` — [LIVE](https://www.landex.com/robots.txt) | BLOCKED (robots) |
| Fidlar AVA | NH Hillsborough, Rockingham, Strafford | no robots file; the app bundle loads Google reCAPTCHA v3 (`ShowCaptchaDialog`, `validCaptchaRequiredResultAction`) — [LIVE](https://ava.fidlar.com/NHHillsborough/AvaWeb/) | BLOCKED (CAPTCHA) |
| Pioneer Technology Group LandmarkWeb | Sussex DE | anonymous index, record-date search, no robots file, disclaimer has no automation clause — [LIVE](https://deeds.sussexcountyde.gov/LandmarkWeb). In King WA, by contrast, LandmarkWeb terms ban "high volume, automated" use — [EARLIER] `Court judgment survey/recorder_indexes.md` | SEARCH-ONLY (scriptable; per-county terms decide) |
| RecordsNG / SearchNG "BrowserView" (vendor not named on pages) | Erie NY, Bergen NJ (Cape May NJ referenced in Bergen's page comments) | doc-type + date-range search; reCAPTCHA wired but `ng-if=0`; no robots file — [LIVE Erie](https://ecclerk.erie.gov/BrowserView/default.aspx); [LIVE Bergen](https://bclrs.co.bergen.nj.us/BrowserView/) | SEARCH-ONLY (scriptable) |
| Harris Recording Solutions | Hudson NJ | CAPTCHA on search page — [LIVE](https://hudsoncountyregister.org/property-search-2/) | BLOCKED |
| Thomson Reuters C-Track public access | Delaware Co PA, Monroe Co PA prothonotary judgment indexes | single-page app; public-user option [SEARCH]; not exercised — [LIVE](https://delcopublicaccess.co.delaware.pa.us/) | SEARCH-ONLY (unverified) |
| Infocon | PA prothonotaries (Monroe PA links it) | subscription [SEARCH] — [Monroe PA](https://www.monroecountypa.gov/Departments/Prothonotary/Resources/Infocon) | PAID (price not found) |
| Tyler CivilView (sheriff sales) | 17 NJ counties; Philadelphia, Montgomery, Lehigh PA | already loaded — [EARLIER] | BUILDABLE (loaded) |
| Tyler Odyssey court portals | DC Superior, VT, ME (re:Search) | CAPTCHA or account — [EARLIER] | BLOCKED |

### Inferences
- There is no vendor-level route to the long tail in this region: each multi-county vendor either bans our class of client in robots.txt or puts a bot wall in front.
- The legal routes for CT, RI, VT, NH and ME land records are paid subscriptions or public-records requests for index exports. Those requests are covered in `Recorder data records laws by state/northeast.md`, where MA, NY and CT score highest. No request was sent.
- SearchIQS and GovOS list `use=reference` content signals and name ClaudeBot. Even if their Cloudflare challenge were lifted, an automated pull would go against their stated signals.

### Gaps
- Vendor terms of service were not read for Avenu, IQS, Cott, Kofile or Fidlar: the pages were behind challenges or would need a login. Their robots files and challenges were enough to tag them.
- Which RI, VT and ME towns or registries run self-hosted systems (for example Knox ME, Brattleboro VT, Belknap NH) was not checked one by one. One of them could be an open exception.
