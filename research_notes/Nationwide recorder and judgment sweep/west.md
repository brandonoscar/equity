# Nationwide recorder and judgment sweep: West (CA, OR, WA, AK, HI)

Checked 2026-12-10 from this container with an honest non-browser user agent (`equity-records-research/0.1 (non-browser; public-records source survey)`), one or two light requests per host. No logins, accounts, CAPTCHAs, payments, records requests or form submissions; no searches were submitted on any search portal. Tags: **[LIVE]** = fetched today; **[SEARCH]** = web-search snippet only (the shared web-search budget ran out mid-sweep, so some county facts rest on snippets); **[prior]** = earlier notes in this repo, not re-checked unless stated. No personal names or addresses are copied here.

Already settled and skipped (per brief and prior notes): King WA LandmarkWeb (terms), Alaska DNR Recorder (robots), Hawaii BOC LandShark (login), Sacramento and Lake CA recorders (Cloudflare), Benton WA (scanned books), Oregon OJCIN ($29/month add-on), CA parcel owner-name redaction.

## 1. Per-state source tables (statewide systems, big counties, vendor platforms)

### Takeaway
No new free, automation-permitted bulk land-records or money-judgment feed exists in CA, OR, WA, AK or HI. Every big-county recorder is search-only, paid, behind a CAPTCHA, login or bot wall, or forbidden by robots/terms. The new findings are: the Washington State Digital Archives (a state-run, free, search-only host of county auditor indexes, including Pierce and Snohomish, whose own sites are blocked); two California RecorderWorks sites with date-range searches for liens, abstracts and notices of default (San Mateo, Orange); and cheap paid California products (Orange Superior Court case-index CDs at $50, San Bernardino recorder index at $0.10 per title).

### Cited Findings

#### California

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| CA | Cal. Rules of Court 2.503(f),(g) (statewide rule) | [courts.ca.gov rule 2.503](https://courts.ca.gov/cms/rules/index/two/rule2_503) | court calendars, registers of action, indexes | n/a | Bulk distribution allowed only for calendar, register of actions and index; other e-records case-by-case [prior: Court judgment survey/west.md] | n/a | per court | n/a | Every superior court decides its own bulk index product. |
| CA | Judicial Council Court Statistics Report | [CSR dashboard](https://courts.ca.gov/news-reference/research-data/court-statistics/csr-dashboard-page) | filings and dispositions counts by county and case type | since FY2015-16 | CSV, aggregate [SEARCH] | not checked | free | NOT USEFUL | Counts only, no parties. |
| CA | Attorney General "Reported Residential Foreclosure Sales to Eligible Bidders" (Civ. Code 2924m) | [oag.ca.gov/residential-foreclosure-sales](https://oag.ca.gov/residential-foreclosure-sales) | trustee sales made to "eligible bidders" | rolling; ~46 HTML pages [LIVE] | HTML table: county, address, city/ZIP, winning bidder, grantee, sale date, deemed-final date, bidder category [LIVE] | robots `Crawl-delay: 10`, path not disallowed [LIVE] | free | NOT USEFUL | Address, APN and grantee show "[Redacted for Privacy]" in every sampled row [LIVE]; only 2924m eligible-bidder sales, not all trustee sales. Cannot be joined to a parcel. |
| CA | data.ca.gov (CKAN) | data.ca.gov | — | — | — | `Disallow: /api/` [prior] | — | NOT USEFUL | No court or recorder datasets [prior]; not queried today. |
| CA | Los Angeles RR/CC recorder | [lavote.gov FAQ](https://lavote.gov/home/recorder/real-estate-records/faqs) | grantor/grantee index | — | "property records maintained by this department are not accessible online" [SEARCH]; index searched in person at Norwalk [prior] | — | bulk index price not published [SEARCH] | BLOCKED (no online index) | CourthouseDirect resells LA grantor/grantee indexes, monthly update, paid [SEARCH] ([CourthouseDirect](https://www.courthousedirect.com/PropertySearch/California/LosAngeles)). |
| CA | Los Angeles Superior Court PAOS / Case Summary | [lacourt.ca.gov](https://www.lacourt.ca.gov/paos/v2web3/CivilIndex/Search) | civil, small claims index | — | login, name-search fees [prior] | robots.txt 404 [LIVE]; PAOS agreement "case-by-case basis" [prior] | per search | BLOCKED | No official bulk new-filings file found [SEARCH]; Trellis and Lex Machina sell LA civil data (commercial, prices not seen) [SEARCH]. |
| CA | San Diego ARCC recorder (Acclaim) | [arcc-acclaim.sdcounty.ca.gov](https://arcc-acclaim.sdcounty.ca.gov/search) | official records index | grantor/grantee index "updated daily" [SEARCH] | Acclaim search | robots.txt returns Akamai "Access Denied" 403 [LIVE] | subscription for "Map and Official Records data" exists; price not found [SEARCH] | BLOCKED (bot wall) | Same as prior note. |
| CA | San Diego Superior Court Register of Actions | odyroa.sdcourt.ca.gov | civil register of actions | — | landing page 403 (Cloudflare) [LIVE] | robots: `User-agent: *` / `Content-Signal: search=yes,ai-train=no,use=reference` / `Allow: /`; ClaudeBot, GPTBot, CCBot and others `Disallow: /` [LIVE] | — | BLOCKED (bot wall) | |
| CA | Orange County Clerk-Recorder RecorderWorks | [cr.occlerkrecorder.gov/RecorderWorksInternet](https://cr.occlerkrecorder.gov/RecorderWorksInternet/) | grantor/grantee index; doc types include FED TAX LIEN, DLQNT TAX NT, deeds | "property documents recorded since 1982" [LIVE] | search tabs Name, Document Number, Document Type, Map, Recording Date [LIVE]; results via POST `Presentors/AjaxPresentor.aspx` [LIVE, client JS] | robots.txt 404 (none) [LIVE]; no automation clause seen on the landing page; CAPTCHA code only in the payment presenter [LIVE] | free to search; copies $1/page in office [LIVE] | SEARCH-ONLY | Scripted per-day search needs: GET landing page for session cookie, then POST AjaxPresentor with Recording Date from=to=day (optionally a doc type), 100 rows per page. Not tested (no searches submitted). |
| CA | Orange County Superior Court case index CDs | [occourts.org order-case-indexes](https://www.occourts.org/online-services/order-case-indexes) | civil and small claims name index (limited and unlimited) | "Legacy CD contains all index data for prior years, back to the earliest index data residing in the database" [LIVE] | plain-text files on CD with readme layout; Monthly CD generated ~15th, cumulative for the year [LIVE] | court product | "$50.00 each" [LIVE] | PAID ($50 per CD) | Cheapest CA court index found. Whether it carries judgment/disposition fields is unknown (readme not seen). Online case access has reCAPTCHA [LIVE] (BLOCKED for scripts). |
| CA | Riverside ACR recorder | [rivcoacr.org](https://www.rivcoacr.org/) | grantor/grantee search, index from 1975 at offices [SEARCH] | 1975+ | online "Records Index Search", fee-based copies [SEARCH] | robots `crawl-delay: 5`; `anthropic-ai`, `Claude-Web`, `GPTBot`, `ChatGPT-User` disallowed entirely [LIVE] | copies $7 first page [SEARCH]; assessor data downloads "contact ... for fee" [SEARCH] | SEARCH-ONLY (unverified host) | The AI-bot disallow is a flag for any Claude-run checks; a non-AI pipeline would fall under `*`. Index host not identified. |
| CA | Riverside Superior Court public portal | epublic-access.riverside.courts.ca.gov | civil cases | — | 403 to this client, page contains "captcha" [LIVE] | robots 404 [LIVE] | name search fee [prior] | BLOCKED | |
| CA | San Bernardino ARC recorder web index | [arcselfservice.sbcounty.gov/web](https://arcselfservice.sbcounty.gov/web/) | official records index | — | Tyler Self-Service; "I Accept" disclaimer, session search [LIVE] | robots.txt 404 [LIVE]; disclaimer has no automation clause ("indemnify and hold harmless the County") [LIVE] | free | SEARCH-ONLY | |
| CA | San Bernardino ARC bulk Image/Index subscription | [arc.sbcounty.gov/recorderclerksubscriptions](https://arc.sbcounty.gov/recorderclerksubscriptions/) | full official-records index and images | OR images "within 2 business days" of recording; maps monthly [LIVE] | "provided in bulk only. Subscriptions cannot be customized, filtered, or limited to selected document types" [LIVE]; signed agreement | — | "$125.00" set-up, "$.10" per index (title), "$.10" per image; card surcharge 3.5% [LIVE] | PAID ($125 + $0.10/title) | An older snippet said $0.05 [SEARCH]; the live page says $0.10. Only CA recorder bulk-index price found. |
| CA | San Bernardino Superior Court CAP | [cap.sb-court.org](https://cap.sb-court.org/) | civil case access | — | reCAPTCHA plus LOGIN/REGISTER [LIVE] | robots 404 | — | BLOCKED | Sheriff property-sales listing is a prior BUILDABLE (scanned notices) [prior]. |
| CA | Santa Clara Clerk-Recorder | [clerkrecorder.santaclaracounty.gov records search](https://clerkrecorder.santaclaracounty.gov/official-records/records-search) | grantor/grantee index | 1981+ | "no longer offering an online search of the Official Record Index as of 11/5/2018" [SEARCH]; grantor/grantee index sold as a text file by subscription [SEARCH] | data-sales pages return 403 to curl and WebFetch [LIVE] | price not found | PAID (price unknown) | [Data sales page](https://clerkrecorder.santaclaracounty.gov/official-records/subscribe-data-sales-reports). Court civil index CD $150/quarter [prior]. |
| CA | Alameda Clerk-Recorder index | rechart1.acgov.org | name, doc type, recording-date index | 1969+ [SEARCH] | — | robots `User-agent: *` / `Disallow: /` [LIVE] | — | BLOCKED (robots) | [County page](https://acgov.org/auditor/clerk/propertysearch.htm). Court eportal robots 403 [LIVE]. |
| CA | Sacramento Superior Court Public Case Access | [services.saccourt.ca.gov/PublicCaseAccess](https://services.saccourt.ca.gov/PublicCaseAccess/) | civil, probate, small claims, UD, family | — | "discontinued all fees associated with online searches and document downloads"; account needed only to subscribe to cases [LIVE]; "Search by Filing Date" links exist for Family and Historical sections [LIVE] | robots 404 [LIVE]; no CAPTCHA element on landing page [LIVE]; use policy not read | free | SEARCH-ONLY | Civil filing-date mode not confirmed. Recorder is Cloudflare-blocked (settled). |
| CA | Contra Costa Clerk-Recorder | [disclaimer page](https://www.contracostavote.gov/recorder/search-property-documents-disclaimer-page/) | index of liens, releases, other official records | online index back to 1986 [SEARCH] | redirects to "the RecorderWorks website" [SEARCH] | site returned an empty 202 to curl and 403 to WebFetch [LIVE] | free search | SEARCH-ONLY (unverified) | "California law prohibits the Clerk-Recorder's office from posting images online" [SEARCH]. |
| CA | Fresno Recorder | [Recorded Documents](https://www.fresnocountyca.gov/Departments/Recorder/Recorded-Documents) | grantor/grantee index | 1/1/1981+ [SEARCH] | Tyler portal `fresnocountyca-web.tylerhost.net` [SEARCH] | county host robots returns Akamai 403 [LIVE] | — | SEARCH-ONLY (unverified) | Court index $70 per one-month report [prior]. |
| CA | Kern Recorder | recorderonline.co.kern.ca.us | official records index | — | legacy CGI (`.mbr`) search | robots disallows `/cgi-bin/osearchg01.mbr/`, `/cgi-bin/oresultg01.MBR/`, `/cgi-bin/oindex.mbr/` and other search/result scripts [LIVE] | — | BLOCKED (robots) | APN search removed 12/9/2024 citing AB 1785 [SEARCH] ([Kern page](https://www.kerncounty.com/government/departments/assessor-recorder/records/search-for-recorded-documents-or-maps)); kerncounty.com returns Akamai 403 [LIVE]. |
| CA | San Francisco Assessor-Recorder "Records Manager" | [sf.gov get copies](https://www.sf.gov/get-copies-recorded-documents) | official records | 1990+ online; pre-1990 in person [SEARCH] | keyword/advanced search; free view [SEARCH] | host not verified | $1.76 or $1.81 per document download (sources differ) [SEARCH] | SEARCH-ONLY (unverified) | SF Superior Court case info redirects to a CAPTCHA page: "verify that a person is seeking to view case information and not an automated computer program" [LIVE] (BLOCKED). |
| CA | Ventura Clerk-Recorder | [real estate records search](https://clerkrecorder.venturacounty.gov/county-recorder/real-estate-records-search/) | index only, name or doc number | — | self-service search after a disclaimer; APN search in person only [SEARCH] | site returned empty 202/403 [LIVE] | free search | SEARCH-ONLY (unverified) | |
| CA | San Mateo ACRE RecorderWorks | [apps.smcacre.org/recorderworks](https://apps.smcacre.org/recorderworks/) | grantor/grantee index; doc types include NOTICE OF DEFAULT, NOTICE OF FEDERAL TAX LIEN, NOTICE OF ATTACHMENT, DEED OF TRUST, abstracts [LIVE] | "recorded since 1985"; pre-1985 by document number/recording date only [LIVE] | tabs Name, Document Number, Document Type, Map, Recording Date, Book and Page, **Predefined Search** with date range: "1. This search is for liens-state, federal, abstract of judgment. 2. This search is for Notice of Default, Trustees Deed, Notice of Bulk Sale, and Notice of Trustee." [LIVE] | robots.txt 404 [LIVE]; disclaimer "Online information is for reference only" with no automation clause [LIVE] | free | SEARCH-ONLY (best CA lead) | Scripted per-day search needs: session from the landing page, POST `Presentors/AjaxPresentor.aspx` with predefined type 1 or 2 and from=to=day. No images online "for privacy reasons" [SEARCH]. |
| CA | San Joaquin ARCC | [self-service portal page](https://www.sjgov.org/department/assessor/recorder-county-clerk-information/recorder/recorded-documents-maps/self-service-portal) | grantor/grantee index | 1/1/1968+ [SEARCH] | Tyler Self-Service `sanjoaquincountyca-web.tylerhost.net/Web/` and `sser.sjgov.org/Web/user/disclaimer` [LIVE] | disclaimer gate | free search | SEARCH-ONLY | |

#### Oregon

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| OR | OJCIN / OECI | [OJCIN fee schedule](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf) | statewide circuit-court cases; daily Judgment Index Reports | — | subscription | ToU bars data brokers unless "Data Reseller" [prior] | $29/month daily reports add-on; bulk $1,200 + $575/month [prior] | PAID | Settled. |
| OR | Oregon State Sheriffs' Association sale notices | [oregonsheriffssales.org WP JSON](https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100) | sheriff's sales (writs of execution, judicial foreclosure) | since 2022-09 | WordPress REST JSON + HTML listing | robots allows; "All Rights Reserved" [prior] | free | BUILDABLE [prior] | Not yet configured in `config/` (checked today). |
| OR | data.oregon.gov Foreclosure Avoidance Program Beneficiary Exemption Affidavits | e.g. [xyak-25e9 (2026)](https://data.oregon.gov/d/xyak-25e9) | lender-level affidavits: beneficiary, contact, mailing address, prior-year foreclosure count | 2013-2026 yearly sets [LIVE] | Socrata | robots `Crawl-delay: 1` [LIVE] | free | NOT USEFUL | No debtor or property fields. |
| OR | Multnomah County DART, MultcoRecords.com | [research online](https://multco.us/info/research-online) → [multcorecords.com](https://multcorecords.com/Disclaimer) | recorded documents | Feb 2002+ online [SEARCH]; deed index 1855+ on lobby terminals [SEARCH] | Helion Software "Digital Research Room" [LIVE] | disclaimer page carries Google reCAPTCHA ("verify that you are not a robot") [LIVE]; robots 404 | free in the public research room [LIVE] | BLOCKED (CAPTCHA) | |
| OR | Washington County Recording | [copies of documents](https://www.washingtoncountyor.gov/at/recording/copies-documents) | recorded documents | — | "You may view documents on the computers in our customer service lobby free of charge" [LIVE]; no online index link found | — | copies paid | NOT AVAILABLE online (in person) | |
| OR | Clackamas Digital Research Room | [apps.clackamas.us/DigitalResearchRoomPublic](https://apps.clackamas.us/DigitalResearchRoomPublic/) | deeds, mortgages, liens, releases [SEARCH] | — | Helion DRR [LIVE] | Google reCAPTCHA on the disclaimer [LIVE] | search $3.75 + copies [SEARCH] | BLOCKED (CAPTCHA) | |
| OR | Lane County Deeds and Records | [lanecountyor.gov/deeds](https://www.lanecountyor.gov/deeds) | property information incl. recordings | — | "Subscribe to the Regional Land Information Database" (RLID) [LIVE]; rlid.org needs JavaScript [LIVE] | — | subscription, price not read | PAID (price unknown) | |
| OR | Marion County Clerk Digital Research Room | [Records page](https://co.marion.or.us/CO/Pages/Records.aspx) → lrmw-marioncountygcc.msappproxy.net/DigitalResearchRoomPublic/ | recorded documents | 1974+ [LIVE]; deed search 1855-1976 separate [LIVE] | Helion DRR, "I Agree" click-through; no reCAPTCHA element found [LIVE] | disclaimer only | free search; recording standards suggest bulk users "buy access to our online records tool" [SEARCH] | SEARCH-ONLY (bulk PAID, price unknown) | |
| OR | Deschutes, Josephine CivilView sheriff sales | salesweb.civilview.com countyId 30, 54 | sheriff sales | open sales | HTML | robots 404 | free | BUILDABLE (already loaded) | CivilView lists no other OR county [LIVE]. |

#### Washington

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| WA | AOC JIS data dissemination | [policy](https://www.courts.wa.gov/datadis/docs/DataDisseminationPolicy.pdf) | statewide court index data | — | request | bars "commercial solicitation of individuals named"; no addresses [prior] | $67-68/hour plus fees [prior] | PAID / REQUEST | Settled. |
| WA | dw.courts.wa.gov | dw.courts.wa.gov | statewide case/person search | — | name or case search only [prior] | robots blocks GPTBot only [prior] | free | SEARCH-ONLY | Settled. |
| WA | **Washington State Archives, Digital Archives** (county auditor indexes) | [digitalarchives.wa.gov](https://digitalarchives.wa.gov/Collections/TitleInfo/27) | grantor/grantee indexes; doc types include Judgment, Release Of Judgement, Lien, Lis Pendens, Federal Tax Lien, Abstract, Notice of Trustee Sale, Deed of Trust, Assignment [LIVE] | Spokane Recorded Land Records 1960-2026 (TitleInfo/4); Spokane Misc 1973-2026 (/6); Pierce Land 1984-2026 (/27); Pierce Misc 1975, 1984-2026 (/30); Thurston Land 1979-2026 (/316); Walla Walla Land 1986-2026 (/242); Whitman Land 1987-2026 (/2107); Lewis Land 1965-2026 (/1545); Skamania Land 2008-13, 2016+ (/1188); Clark Land 1998-2021 (/1241); Island Land 2001-2023 (/2162); Snohomish Land and Misc (/2883, /2882); Jefferson Misc 1982-2026 (/16); Grays Harbor Misc 1981+ (/283) [LIVE] | search by party last/company, first, middle, soundex, party type (grantor/grantee), year from/to; AJAX POST to `/Collections/Search` or `/Search/DetailedSearch` [LIVE] | robots disallows `/Record/` (detail pages), `/Order/`, `/include/` [LIVE]; [policies](https://digitalarchives.wa.gov/StaticContent/da_policies): bulk export requests are answered with "currently available free of charge at http://www.digitalarchives.wa.gov/, consequently, we consider your request to be fulfilled"; records "can be searched, viewed, printed and downloaded free of charge" [LIVE]; no automation clause found | free | SEARCH-ONLY (best WA lead) | Auditors transfer "periodically"; "the current year may not be complete" [LIVE]. Scripted search needs a POST per collection × year (and per surname prefix if a name is required); only list-level fields are usable, because the `/Record/` detail pages are robots-disallowed. |
| WA | King County Recorder LandmarkWeb | recordsearch.kingcounty.gov | — | — | — | terms forbid automation [prior] | — | BLOCKED | Settled. King is not among the Digital Archives collections sampled. |
| WA | Pierce County Auditor | armsweb.co.pierce.wa.us; [piercecountywa.gov recording](https://www.piercecountywa.gov/359/Recording) | deeds, deeds of trust, assignments [SEARCH] | online from 1984 [SEARCH] | — | `armsweb` robots `User-agent: *` / `Disallow: /` [LIVE]; piercecountywa.gov returns 403 [LIVE] | certified copies paid | BLOCKED (robots) | Covered by Digital Archives 1984-2026 [LIVE]. |
| WA | Snohomish County Auditor | [Search Recorded Documents](https://snohomishcountywa.gov/5840/Search-Recorded-Documents) | recorded land records | "Most documents recorded since July 1976" [LIVE] | name, doc type, recording date, parcel and other searches [LIVE] | "Beginning March 2, 2026, a free account is required to access the recorded documents search system" [LIVE] | free account | BLOCKED (login) | Digital Archives holds Snohomish collections [LIVE]. Sheriff CivilView already loaded. |
| WA | Spokane County Auditor | [recording.spokanecounty.org/recorder/web](https://recording.spokanecounty.org/recorder/web/) | full index | — | Tyler EagleWeb (version 2024.1) with `login.jsp` entry [LIVE] | robots 404 [LIVE]; disclaimer: "indexing information is available for all documents on-line"; images limited to plats and surveys [LIVE]; no automation clause | free; copies $1/page [LIVE] | SEARCH-ONLY | Whether `login.jsp` is a guest click-through was not verified. Digital Archives 1960-2026 [LIVE]. |
| WA | Clark County Auditor LandmarkWeb | [e-docs.clark.wa.gov/LandmarkWeb](https://e-docs.clark.wa.gov/LandmarkWeb/) | recorded documents | — | Landmark search | robots 404 [LIVE]; terms: "you agree not to use high-volume, automated, electronic processes to access or query the database ... not to engage in Data Mining (mass downloading) of images and index information" [LIVE] | free | BLOCKED (terms) | clark.wa.gov robots `Disallow: /` [prior]. Digital Archives 1998-2021 [LIVE]. |
| WA | Thurston Sheriff sales | [thurstoncountywa.gov sheriff sales](https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales) | execution sales with cause number, opening bid | page history | HTML | Drupal default robots [prior] | free | BUILDABLE [prior] | Not yet configured (checked today). |
| WA | data.kingcounty.gov, data.seattle.gov, data.wa.gov | Socrata | — | — | catalog queries for foreclosure, notice of default, trustee, lis pendens, judgment, lien, unlawful detainer, recorded, deed, court, eviction [LIVE] | robots `Crawl-delay: 1` [LIVE] | free | NOT USEFUL | Only King `nx4x-daw6` foreclosure parcels (prior). No recorder or court sets. |

#### Alaska

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| AK | DNR Recorder's Office (statewide; there are no borough recorders) | dnr.alaska.gov/ssd/recoff | all recordings, by recording district | — | date search | robots `Disallow: /ssd/recoff/search` [prior] | bulk under 11 AAC 05.200 [prior] | BLOCKED | Settled. |
| AK | Court System "General Civil Cases Filed" | [gencivfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf) | civil filings with case type (about 56% "Debt Collection"), party names, file date | rolling 7 days, overwritten daily | PDF; `Last-Modified: Thu, 10 Dec 2026 06:01:58 GMT`, 71,868 bytes [LIVE] | robots allows `/web` [prior]; Admin Rule 37.8(b)(2) permits bulk distribution [prior] | free | BUILDABLE | Filings, not judgments. Not yet configured. |
| AK | Court System "Forcible Entry and Detainer Cases Filed" | [fedfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/fedfiled.pdf) | eviction filings | monthly | PDF | same | free | BUILDABLE | Eviction sealing risk [prior]. |
| AK | Court System report list | [trialcourts index](https://courts.alaska.gov/trialcourts/index.htm) | also lists change-of-name, criminal filed/dispositions, divorces granted, estate cases filed [LIVE] | — | PDFs | — | free | NOT USEFUL (for judgments) | No civil disposition or judgment report [LIVE]. |
| AK | CourtView | records.courts.alaska.gov | cases | — | — | robots `Disallow: /` [prior] | — | BLOCKED | Settled. |

#### Hawaii

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| HI | Bureau of Conveyances RecordEASE (document search and ordering) | [bocdataext.hi.wcicloud.com](https://bocdataext.hi.wcicloud.com/login.aspx?ReturnUrl=%2f) | statewide recordings (Regular System and Land Court) | "Documents recorded from 1976 are available online" [LIVE] | "All users are required to create an user account" [LIVE] | robots `User-agent: *` / `Disallow: /` [LIVE]; "Automated access — scripting, scraping, crawling, bulk downloading, or any systematic retrieval of records, images, or index data — is not permitted without our prior written authorization." [LIVE] | "$1 per page"; subscriptions "Unlimited, $1000 per month and Public, $50 per month and $3 per document" [LIVE] | BLOCKED (login, robots, terms); PAID | Bulk-data contact by email only (not contacted). Resolves the prior-note conflict: the search needs an account. |
| HI | Judiciary (eCourt Kōkua, courts.state.hi.us) | www.courts.state.hi.us | cases | — | CAPTCHA [prior] | robots.txt returns 403 to this client [LIVE] | — | BLOCKED | Bulk by written request under Court Records Rule 10.17 [prior]. |
| HI | data.honolulu.gov | Socrata | — | — | catalog queries [LIVE] | standard Socrata robots [LIVE] | free | NOT USEFUL | No recorder, foreclosure or judgment datasets matched. |

#### Vendor platforms serving the rest

| Platform | Seen at | Access pattern | Tag |
|---|---|---|---|
| RecorderWorks | Orange, San Mateo, Contra Costa (per county page) CA | No robots file; POST `Presentors/AjaxPresentor.aspx`; CAPTCHA only at payment; Recording Date and (San Mateo) Predefined lien/NOD searches [LIVE] | SEARCH-ONLY |
| Tyler Self-Service (`*-web.tylerhost.net`, `/web/user/disclaimer`) | San Bernardino, San Joaquin, Fresno CA | "I Accept" disclaimer, session-based search; "© Copyright 2014-2026 Tyler Technologies" [LIVE] | SEARCH-ONLY |
| Tyler EagleWeb (`/recorder/web/`, `login.jsp`) | Spokane WA | login page, index for all documents [LIVE] | SEARCH-ONLY |
| LandmarkWeb | King, Clark WA | terms forbid "high volume, automated, electronic processes" and data mining [LIVE for Clark; prior for King] | BLOCKED |
| Helion Software Digital Research Room | Multnomah, Clackamas, Marion OR | Google reCAPTCHA in Multnomah and Clackamas; Marion click-through only [LIVE] | BLOCKED / SEARCH-ONLY |
| Acclaim | San Diego CA | Akamai 403 [LIVE] | BLOCKED |
| WCI RecordEASE | Hawaii BOC | login, robots `Disallow: /`, automation ban [LIVE] | BLOCKED |
| Legacy `.mbr` CGI | Kern CA | robots disallows search CGIs [LIVE] | BLOCKED |
| Tyler CivilView sheriff sales | Deschutes, Josephine OR; Snohomish WA only, among these five states [LIVE index](https://salesweb.civilview.com/) | GET open sales | BUILDABLE (loaded) |
| WA State Digital Archives | 10+ WA county auditors | free, POST search, `/Record/` disallowed [LIVE] | SEARCH-ONLY |

### Inferences
- The West's recorder layer cannot be loaded in bulk for free. The realistic routes are: (a) an owner decision to run polite, scripted date-range searches on the few hosts with no robots or terms bar (San Mateo and Orange RecorderWorks, WA Digital Archives, Spokane EagleWeb, Marion DRR, San Bernardino and San Joaquin Tyler Self-Service); or (b) cheap paid feeds (San Bernardino $125 + $0.10 per title; Orange court CDs $50).
- RecorderWorks and Tyler Self-Service have no automation clause, but they are interactive search portals. Under the project's "no search-portal scraping" rule in earlier notes, they stay SEARCH-ONLY until the owner decides otherwise.
- The WA Digital Archives policy treats the website as the fulfilment of bulk-export requests. That reads as an invitation to use the site, not a prohibition. It is the closest thing to a statewide WA recorder index, and it covers counties whose own hosts are blocked (Pierce robots, Snohomish login, Clark terms).

### Gaps
- Not verified because the web-search budget ran out: the actual RecorderWorks host for Contra Costa, the SF Records Manager host, Riverside's index host, Fresno's Tyler host robots, and the Santa Clara recorder text-file price (the county host returns 403).
- San Mateo Superior Court's Odyssey portal (`odyportal-ext.sanmateocourt.org`) returned 200 but was not inspected for CAPTCHA.
- Sacramento court's use and privacy policy (the URL guessed returned 404) and whether its civil section has a filing-date search.
- Whether Spokane's `login.jsp` is a guest click-through or a real account.
- Whether a WA Digital Archives search works with a year range and no name (the page says "It is also possible to search by year"), and what list-level fields the results show. No search was submitted.

## 2. Statewide land-records or judgment index per state: URL, access rules, history, format

### Takeaway
Only AK and HI have a single statewide recorder, and both are closed to automation (AK by robots, HI by login, robots and terms). CA, OR and WA record at county level. WA has a de facto statewide index host in the State Archives (search-only). No state has a free statewide money-judgment index. The court-side options are paid (OR OJCIN, WA AOC) or filings-only (AK daily PDF).

### Cited Findings
- **California:** there is no statewide recorder. Court bulk is limited by rule 2.503(g) to calendar, register of actions and index ([rule 2.503](https://courts.ca.gov/cms/rules/index/two/rule2_503)). The AG's 2924m foreclosure-sale list is public but redacts address, APN and grantee ([oag.ca.gov](https://oag.ca.gov/residential-foreclosure-sales)) [LIVE].
- **Oregon:** OJCIN sells a daily Judgment Index ($29/month add-on) and bulk ($1,200 setup + $575/month) ([fee schedule](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf)) [prior]. The OSSA sheriff-sale JSON is free ([oregonsheriffssales.org](https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100)) [prior].
- **Washington:** the AOC dissemination is paid and bars commercial solicitation ([policy](https://www.courts.wa.gov/datadis/docs/DataDisseminationPolicy.pdf)) [prior]. The State Digital Archives hosts county auditor indexes, free, POST search, with `/Record/` disallowed ([TitleInfo/27](https://digitalarchives.wa.gov/Collections/TitleInfo/27); [policies](https://digitalarchives.wa.gov/StaticContent/da_policies)) [LIVE].
- **Alaska:** the DNR Recorder is robots-blocked [prior]. The court's daily civil filings PDF was updated today, `Last-Modified: Thu, 10 Dec 2026 06:01:58 GMT` ([gencivfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf)) [LIVE].
- **Hawaii:** the BOC RecordEASE requires an account, robots is `Disallow: /`, the terms ban automation, and fees are $1/page or $50/month + $3/document or $1,000/month unlimited ([RecordEASE](https://bocdataext.hi.wcicloud.com/login.aspx?ReturnUrl=%2f)) [LIVE]. The Judiciary host returns 403 [LIVE].

### Inferences
- For HI, the only lawful machine route is a written bulk request (BOC email, Judiciary Rule 10.17), which the brief forbids sending. HI therefore stays blocked until the owner asks.
- WA's RCW 42.56.070(8) bar on commercial lists [prior: Recorder data records laws/west.md] applies to agencies providing lists. Its effect on reading the Digital Archives website is a legal question for the owner, not settled here.

### Gaps
- WA DFI trustee reports and newspaper public-notice sites (e.g. Seattle Times classifieds, which carry RCW 61.24 trustee-sale notices [SEARCH] ([example](https://classifieds.seattletimes.com/wa/public-notices/search?limit=240))): robots and terms were not checked.

## 3. Big-county recorder platforms, bulk files, robots/terms and cost

### Takeaway
Of the 15 large CA counties, 4 recorders are blocked by robots or bot walls (Alameda, Kern, San Diego, Sacramento), 1 has no online index (LA), and 1 stopped its online index and sells a text file (Santa Clara). The other 9 are search-only, and only San Bernardino publishes a bulk index price ($0.10 per title). Of the OR big five, 2 sit behind reCAPTCHA (Multnomah, Clackamas), 1 is in-person only (Washington), 1 is subscription-only (Lane) and 1 is search-only (Marion). Of the WA big five, 4 are blocked (King and Clark by terms, Pierce by robots, Snohomish by login) and 1 is search-only (Spokane). Pierce, Snohomish, Spokane and Clark indexes are mirrored in the State Digital Archives.

### Cited Findings
- San Bernardino: "$.10" per index title and image, "$125.00" setup, bulk only and unfiltered ([subscriptions](https://arc.sbcounty.gov/recorderclerksubscriptions/)) [LIVE].
- San Mateo: predefined date-range searches for "liens-state, federal, abstract of judgment" and "Notice of Default, Trustees Deed, Notice of Bulk Sale, and Notice of Trustee" ([RecorderWorks](https://apps.smcacre.org/recorderworks/)) [LIVE].
- Orange: grantor/grantee index "recorded since 1982", with Recording Date and Document Type searches ([RecorderWorks](https://cr.occlerkrecorder.gov/RecorderWorksInternet/)) [LIVE].
- Alameda robots `Disallow: /` (rechart1.acgov.org) and Kern robots disallowing the search CGIs (recorderonline.co.kern.ca.us) [LIVE].
- Santa Clara stopped its online index on 11/5/2018 and sells the index as a text file ([records search](https://clerkrecorder.santaclaracounty.gov/official-records/records-search)) [SEARCH].
- Multnomah and Clackamas Helion DRRs carry `g-recaptcha` ([multcorecords.com](https://multcorecords.com/Disclaimer); [Clackamas DRR](https://apps.clackamas.us/DigitalResearchRoomPublic/)) [LIVE].
- Snohomish requires a free account from 2026-03-02 ([county page](https://snohomishcountywa.gov/5840/Search-Recorded-Documents)) [LIVE]. Pierce `armsweb` robots `Disallow: /` [LIVE]. Clark LandmarkWeb terms ban automation ([e-docs](https://e-docs.clark.wa.gov/LandmarkWeb/)) [LIVE].

### Inferences
- Recorder bulk prices in California remain mostly unpublished. The single published one (San Bernardino, $0.10 per index title) scales with recording volume, and no daily volume was found, so no cost estimate is given.

### Gaps
- Bulk index prices for LA, Orange, San Diego, Riverside, Santa Clara, Alameda, Contra Costa, Fresno, Kern, SF, Ventura, San Mateo and San Joaquin recorders: none published or found.
- WA and OR county bulk index products and prices: none found (Lane RLID price not read; Marion "buy access" price not found).

## 4. California: notices of default/trustee sale, abstracts of judgment, superior court civil judgment data

### Takeaway
No California county publishes notices of default, trustee-sale notices or abstracts of judgment as open data. The only machine-reachable routes are the San Mateo and Orange RecorderWorks date searches (search-only). The AG's statewide 2924m list is redacted. Court civil judgment data is paid per court (Orange $50 CD, Santa Clara $150 per quarter, Fresno $70 per month) or sits behind CAPTCHAs and logins (LA, SF, San Bernardino, Riverside, San Diego, Orange online). Sacramento's free case access is the one open court portal seen.

### Cited Findings
- San Mateo RecorderWorks predefined searches cover liens and abstracts of judgment (type 1) and notices of default and trustee deeds (type 2) by date range ([RecorderWorks](https://apps.smcacre.org/recorderworks/)) [LIVE].
- The AG 2924m list redacts address, APN and grantee ([oag.ca.gov](https://oag.ca.gov/residential-foreclosure-sales)) [LIVE].
- Socrata catalog sweeps of data.lacity.org, data.sf.gov, data.sccgov.org and other West portals found no NOD, trustee-sale, abstract or court-judgment datasets. Only LAHD registered foreclosures and eviction look-ups appear, and those are already loaded ([LAHD 2026 foreclosures](https://data.lacity.org/d/5nzp-isg9)) [LIVE].
- Orange Superior Court index CDs, "$50.00 each", monthly and legacy, plain text ([occourts.org](https://www.occourts.org/online-services/order-case-indexes)) [LIVE]. Santa Clara civil index CD $150 per quarter; Fresno $70 per monthly report ([Santa Clara](https://santaclara.courts.ca.gov/online-services/case-information-online/requesting-cd-civil-case-index); [Fresno](https://fresno.courts.ca.gov/online-services/case-information/case-index-ordering)) [prior + SEARCH].
- SF court case info sits behind a CAPTCHA page ([webapps.sftc.org](https://webapps.sftc.org/ci/CaseInfo.dll)); San Bernardino CAP has reCAPTCHA and a login ([cap.sb-court.org](https://cap.sb-court.org/)); Riverside's portal returns 403 with a captcha [LIVE].
- Sacramento court has "discontinued all fees associated with online searches and document downloads" ([Public Case Access](https://services.saccourt.ca.gov/PublicCaseAccess/)) [LIVE].
- CA SOS judgment liens on personal property (JL1) are a paid bulk order with no price seen [prior].

### Inferences
- The best low-cost California court pilot is the Orange Superior Court civil index CD: about $50 per monthly cumulative file in plain text. It covers OC's limited and unlimited civil cases (where most debt-collection suits sit), but it is an index, so judgment status must be checked.
- Unlawful-detainer cases are sealed unless the landlord wins within 60 days [prior], so UD data carries a high sealing risk.

### Gaps
- Whether the Orange and Santa Clara index files carry disposition or judgment date fields (layouts not seen).
- Statewide newspaper public-notice sites (capublicnotice.com and similar) carrying trustee-sale notices: robots and terms not checked (search budget exhausted).

## 5. Republished and civic-tech datasets with money judgments

### Takeaway
No republished dataset names California, Oregon, Washington, Alaska or Hawaii judgment debtors with amounts in bulk. The known projects publish aggregates or analyses only.

### Cited Findings
- Debt Collection Lab: CA aggregate CSVs without names [prior]. Its tracker reports 295,206 CA lawsuits, 98.3% of defendants unrepresented and 55.6% default judgments ([tracker](https://student-debt-research--debt-collection-lab.netlify.app/lawsuit-tracker/california)) [SEARCH]. Snippets disagree on whether the window ends Nov 2023 or March 2025.
- Big Local News analyzed more than 45,000 lawsuits filed in Santa Clara and San Mateo, 2017 through Q1 2021 ([localnewsmatters.org](https://localnewsmatters.org/?p=65679)) [SEARCH]. No public case-level file was found.
- CalMatters ran commentary only: the top 20 debt buyers filed nearly 440,000 cases in the 10 largest counties, 2012-2017 ([CalMatters](https://calmatters.org/commentary/2021/08/california-must-end-legal-abuse-of-borrowers-by-collection-agencies/)) [SEARCH].
- NCLC: 15 card issuers and debt buyers made up 76.2% of collection suits in 16 CA counties ([NCLC 2021](https://www.nclc.org/wp-content/uploads/2022/08/IB_CA_2021_collection_lawsuits-1.pdf)) [SEARCH].
- Oregon TopEvictors 2021 scrape: 9,036 rows, names and addresses, lien flag, no license [prior].

### Inferences
- Those analyses imply the underlying court index data is obtainable by request or purchase per court (e.g. the Santa Clara and San Mateo indexes), consistent with the CA court index products above.

### Gaps
- Anti-Eviction Mapping Project repositories and Big Local News platform datasets were not checked (search budget exhausted; Big Local News datasets are believed to need a sign-in, unverified).

## 6. Ranked BUILDABLE sources (with near-buildable and cheapest paid options)

### Takeaway
This sweep found no new BUILDABLE source in the five states. The BUILDABLE list consists of earlier finds that are still not configured, plus loaded CivilView feeds. The next tier needs an owner decision: polite date-range searches (WA Digital Archives, San Mateo and Orange RecorderWorks) or small purchases (Orange court CD $50; San Bernardino index $0.10 per title).

### Cited Findings
Ranked BUILDABLE (free, no login, robots and terms allow):
1. **AK Court System General Civil Cases Filed PDF**: statewide, daily, about 118 debt-collection defendants a week, filings only. Updated today ([gencivfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf)) [LIVE + prior]. Not configured.
2. **OR OSSA sheriff-sale listings (WP JSON)**: statewide writs of execution and judicial foreclosures; captions name the parties ([JSON](https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100)) [prior]. Not configured; owner question on "All Rights Reserved".
3. **WA Thurston sheriff sales page**: cause number, opening bid approximating the judgment ([page](https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales)) [prior]. Not configured.
4. **AK Forcible Entry and Detainer filings PDF**: monthly evictions, sealing risk ([fedfiled.pdf](https://public.courts.alaska.gov/web/scheduled/docs/fedfiled.pdf)) [prior].
5. **CA San Bernardino sheriff property sales**: about 5 active; notices are scanned ([listing](https://wp.sbcounty.gov/sheriff/property-sales-listings/)) [prior].
6. Already loaded: OR Deschutes and Josephine and WA Snohomish CivilView sheriff sales; CivilView has no CA, AK or HI county ([CivilView](https://salesweb.civilview.com/)) [LIVE].

Near-buildable (SEARCH-ONLY, no robots or terms bar seen; owner decision):
- **WA State Digital Archives** county auditor indexes: 10+ counties including Pierce, Spokane, Thurston, Snohomish and Clark. Needs POST searches per collection and year; list fields only ([Digital Archives](https://digitalarchives.wa.gov/Collections/TitleInfo/4)) [LIVE].
- **San Mateo RecorderWorks** predefined lien/abstract and NOD/trustee-deed date searches ([RecorderWorks](https://apps.smcacre.org/recorderworks/)) [LIVE].
- **Orange RecorderWorks** recording-date and document-type search ([RecorderWorks](https://cr.occlerkrecorder.gov/RecorderWorksInternet/)) [LIVE].
- **Spokane EagleWeb**, **Marion DRR**, **San Bernardino** and **San Joaquin** Tyler Self-Service: disclaimer click-through search portals [LIVE].
- **Sacramento Superior Court Public Case Access**: free, no CAPTCHA seen on the landing page [LIVE].

Cheapest PAID:
- Orange Superior Court civil/small-claims index CD: $50 each ([occourts.org](https://www.occourts.org/online-services/order-case-indexes)) [LIVE].
- San Bernardino recorder bulk index: $125 setup + $0.10 per index title (+ $0.10 per image) ([ARC](https://arc.sbcounty.gov/recorderclerksubscriptions/)) [LIVE].
- Fresno court index: $70 per month of data; Santa Clara court CD: $150 per quarter [prior].
- Oregon OJCIN daily Judgment Index: $29/month add-on to a subscription [prior].
- Hawaii BOC: $50/month + $3/document. This buys documents, not a bulk index, and automation is banned ([RecordEASE](https://bocdataext.hi.wcicloud.com/login.aspx?ReturnUrl=%2f)) [LIVE].

### Inferences
- Under the current rules, the five states add almost nothing to the recorder and judgment layers. The highest-value next steps are an owner decision on the WA Digital Archives (a state archive whose policy points bulk users to its own website), a $50 Orange court index CD trial, and configuring the four free BUILDABLE feeds above, which have been ready since 2026-12-07.

### Gaps
- Daily recording volumes for San Bernardino (needed to price the $0.10 per title feed) were not found.
- Process notes:
  - The shared web-search budget ran out mid-sweep, so several county facts are [SEARCH] only and could not be confirmed live.
  - The federated Socrata catalog (`api.us.socrata.com`) returned 404 for this query shape, so per-portal catalogs were used instead.
  - One California AG page fetch displayed real winning-bidder names in tool output; none are copied here.
