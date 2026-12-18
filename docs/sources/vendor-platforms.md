# Vendor platforms: which ones one adapter can load

Most county recorders and many clerks publish through a handful of vendors, so one generic
adapter plus a YAML config per county is the way to scale. This page records, per vendor, how
many counties the county coverage survey (`config/county_record_sources/<ST>.yaml` on the
`claude/bold-ritchie-anlm7o` branch, also the "County records coverage" artifact) lists with a
free search on it, and whether the owner's access rulings
([access-rulings.md](access-rulings.md)) let a loader use it.

Checked 2026-12-15 from this container with plain HTTP (user agent
`equity-records-bot/0.1`, 2 s or more between requests): robots.txt, the terms or disclaimer
text, CAPTCHA and bot-wall markers, whether a login is needed, and whether the search takes a
recording date (or a document type) with no name, which is what makes a bulk load possible.
Raw probe responses were kept out of the repository (they hold real names).

## Verdicts

| Platform | Counties in the survey | Verdict | Why |
|---|---|---|---|
| Tyler Self-Service (`*.tylerhost.net/web/`) | 85 | **Built**, 12 + 11 + 10 counties | Disclaimer click-through, then a search by recording date. Of the 73 not first configured: 32 put a CAPTCHA on the disclaimer, 13 offer no public land-records search (menu has only marriage or vital records), 7 did not answer, 2 are Virginia (held, below) and 21 passed. All 21 are configured: 11 in Texas, and Yuma AZ, Montrose CO, Ada, Blaine, Teton and Valley ID, Wexford MI, Orleans NY, Garfield and Lincoln WA, whose lien directions are neutral until sampled (below). Garfield's result rows print the parties' names where the document type goes: its config reads them with `row_layout: parties_heading` (below). |
| LandmarkWeb, AcclaimWeb, RecorderWorks, NewVision BrowserView | 22, 21, 5, 1 | **Built** (`landmarkweb.py`, `acclaim.py`, `recorderworks.py`, `newvision_browserview.py`): 8, 16, 4 and 2 counties registered | On 2026-12-17 the 41 survey counties on these platforms not yet built were checked. **18 built:** Okeechobee FL, Merrimack NH, Churchill and Elko NV (LandmarkWeb); Brevard and Highlands FL, Hudson NJ, Dauphin PA, Pickens SC, Nevada CA, Eagle and Grand CO, Chelan, Douglas and Pend Oreille WA (AcclaimWeb; Pend Oreille's form still says "Released through 09/29/2021" while later days are indexed, so its config sets `trust_released_through: false` and loads later rows as `index_unverified`); Modoc and Siskiyou CA (RecorderWorks); Osceola FL (BrowserView). **2 held** (`enabled: false`): Larimer CO (frequent-user agreement, skipped for now) and Contra Costa CA (county terms unread), see [access-rulings.md](access-rulings.md). **21 out:** Citrus FL and Clark WA (disclaimers ban high-volume or automated access and data mining); Douglas KS (live reCAPTCHA, plus a K.S.A. 45-220 certification); Marion FL (reCAPTCHA v3 after 5 searches); Polk FL (search fields RSA-encrypted in the browser, an open question); Pinal AZ and Baker FL (Cloudflare); Chaffee CO, Clay, Escambia and Monroe FL and Clarendon SC (robots.txt plus a challenge); Hancock ME (reCAPTCHA); San Diego CA and Lee FL (HTTP 403); Putnam OH (robots.txt disallows the search); Carson City NV (robots.txt unreachable, read as disallow); Lincoln NM and Mercer OH (port 8443, which this container's proxy cannot reach); Adams CO (TLS certificate does not verify); Ellis TX (the search answers HTTP 500). The last four are technical, not rulings: recheck them from another network. |
| Nebraska Deeds Online (MIPS, `nebraskadeedsonline.us`) | 61 (NE) | **Built** (`ne.<county>.recorder_index`) | No robots.txt (404), no login, no CAPTCHA or CDN. A date-range search with every type box ticked and no name returns the window's instruments, 20 a page: number, filing date, legal, grantor and grantee columns, type code; a detail page adds remarks (e.g. a reconveyance citing its deed of trust, not read). Each county's codes and names come from its own type list (`equity.adapters.nebraska_deeds_scaffold`). Tax lien notices name only the taxpayer. Its footer reads "Copyright 2009 MIPS Inc. All rights reserved": not a bar under the 2026-12-15 ruling. |
| USLandRecords / Neumo i2 (`i2*.uslandrecords.com`) | 29 | **Not built**: challenge served | The 2026-12-17 ruling allows the Cloudflare Bot Management cookies only while no challenge is served. Re-probed 2026-12-17 (one request each to five hosts: RI, Gloucester NJ, Kent DE, Bandera and Upton TX): every search page answered HTTP 403 with a Cloudflare "Just a moment..." challenge, and robots.txt is now Cloudflare's managed file, which disallows ClaudeBot and other named crawlers. Stopped and raised (access-rulings.md); no adapter. Before the challenge: date search with no name (100 rows a page), names one request per document. Nassau NY's terms ban "automated data search and programs" (out under any ruling); TexasLandRecords.com's terms ("by any means other than through the interface") are an open question for the Texas hosts. |
| Compiled Technologies IDX (OH, WV) | 53 counties (52 probed 2026-12-17; Gallia OH not, per the ruling) | **Built**, 37 counties (`compiled_idx.py`: 3 OH, 34 WV) | Under the 2026-12-17 ruling the adapter posts one fixed session id, the SHA-256 of the project's declared user agent, to `Default.aspx/setsession` (never a browser fingerprint, never rotated). Then a date-range search with no name (two DevExpress callbacks) and, on 23 hosts, the Excel export of every row; 14 older builds export only PDF, so the adapter reads their results grid instead (`results: grid`), 100 rows a page, turning pages with the grid's own "next page" callback (checked 2026-12-17: 1,371 of 1,371 rows over five days in Tyler WV). One row per party pair (CREDITOR/DEBTOR, GRANTOR/GRANTEE). robots.txt is 404 on the built hosts and none shows terms; compiled-technologies.com has no terms page. Vital, family, guardianship, criminal and Medicaid types are excluded. Left out (16): robots.txt disallows the search (Barbour, Calhoun, McDowell, Morgan, Upshur, Wyoming WV), login (Hampshire, Kanawha, Mercer, Raleigh WV), paid subscription (Berkeley WV), no date-range search (Monroe, Wetzel WV; Harrison and Monongalia WV, reCAPTCHA slider), Cloudflare (Gallia OH). |
| Fidlar AVA / Direct Search | 76 rows (~70 counties) | **Out** | Every search sends a reCAPTCHA v3 token (`FidlarCaptchaSolution` header); the vendor's FAQ says the CAPTCHA is "to prevent data mining". Clare MI, surveyed as county-built, is Fidlar too (clareclerkrod.com links Laredo and Tapestry, checked 2026-12-18). |
| GovOS / Kofile PublicSearch (`*.publicsearch.us`) | 116 rows | **Out** | robots.txt disallows `/` and names Claude crawlers; the search answers 403 with a challenge. |
| OKCountyRecords (KellPro) | 66 (OK) | **Out** | Home page answers 403 with a challenge page. |
| Kofile CountyFusion | 63 rows | **Out** | Search is behind a guest login. Shiawassee MI, surveyed as county-built, is CountyFusion too (its "Search Public Records" link is countyfusion2.kofiletech.us loginDisplay, checked 2026-12-18). |
| Cott Systems | 47 rows | **Out** | "Sign in as Guest" plus reCAPTCHA. |
| SearchIQS | 52 rows | **Out** | "Search as Guest" session. |
| Courthouse Computer Systems (NC, OH, SC) | 35 | **Out** | Cloudflare challenge. Lincoln NC (lincolnrod.com, a county page whose site-config.js points at `us5.courthousecomputersystems.com/lincolnnc2/`), checked 2026-12-18: the hosted search page carries a reCAPTCHA ("Please Verify You are Not a Robot") behind Cloudflare's challenge script; not attempted. The same vendor's older ASP index on a county's own host is a separate row (Surry NC, built). |
| Ingenuity probate (AL) | 50 | **Out** | Site terms prohibit bots, scrapers and other automated tools. |
| LGS Online, MyFloridaCounty, Landex, iDocMarket | 32, 22, 30, 20 | **Out** | robots.txt disallows `/`. |
| GMD Solutions (IA) | 9 | **Out** | robots.txt disallows `/drupal/BasicShell` (the search), citing crawler load. |
| SCLandRecords (Avenu Insights) | 12 (SC) | **Out** | Account login, and the login page bans data mining, robots and spiders. |
| Civitek Florida OCRS (clerk case search) | 31 (FL) | **Out** | Cloudflare Turnstile on the search page; the person search also needs a name. |
| Judici (IL circuit clerks) | 82 (IL) | **Out** | The case search sits under `/courts/cases/`, which robots.txt disallows. Judici sells a "Civil Dispositions" subscription (judgments by period, with amounts): a paid, phase 3 route. |
| BIS "The Lookup" (checked 2026-12-17; `search.<county>deeds.com`, `*.bislandrecords.com`) | 12 (NC) | **Built**, 6 counties (`bis_lookup.py`) | Disclaimer "Accept" POST, then the name form with both names blank and one recording day: one row per searched party (book, page, type code, legal, side), with `var totalRecords` as the day's total (the answer stops at 1000 rows, so a full day is flagged). The disclaimers limit liability and do not mention automation. Avery, Columbus, McDowell, Robeson, Transylvania and Yancey are configured. Bertie, Clay, Haywood, Macon and Mitchell answer robots.txt `Disallow: /` (out); Forsyth runs the name-pick layout (next row). Satisfactions name lenders on both sides, so they load as releases with neutral roles. |
| BIS name-pick search (`forsythdeeds.com`) | 1 (NC) | **Built**, 1 county (`bis_namepick.py`) | PHP, a "LEGAL DISCLAIMER" (accuracy and liability, no automation clause) accepted by a button, no login, no CAPTCHA, robots.txt 404. A search with no name and one recording day lists the day's names, each with its record count and a checkbox ("N Names Found", `totalReturned`, 941 records for 537 names on 2025-06-02; "0 Names Found" on a closed day); posting every name shows each document under each name's "(Grantor)" or "(Grantee)" header with its instrument number, book code, book and page, type name, description and the cited instrument (loaded as an instrument ref). The page shows at most 2,000 records an answer, so names go in batches under that (the busiest of 36 sampled days had 1,605). The adapter refuses a day whose rows differ from the count: once in 36 days the count changed between the two requests and matched when read again. Configured: Forsyth (checked 2026-12-17). |
| BIS Online Record System (SC) | 6 (SC) | **Out** | robots.txt disallows `/` on all six (Abbeville, Barnwell, Florence, Georgetown, Laurens, York). |
| eDocTec PublicRecords (`edoctecinc.com/<County>PublicRecords/`, `mclennan.edoctec.com`) | 9 (TX) | **Built**, 9 counties (`edoctec_records.py`) | ASP.NET MVC form (anti-forgery token) searched by a date range with no name: "N Documents" and "M Total Records" are printed, 200 rows a page, and the adapter refuses a day whose merged documents differ from N. No disclaimer or terms page (terms.html is 404), robots.txt allows. Seven counties share one host and two another, so they wait 5 s and should run one at a time. Abstracts of judgment name the creditor as grantor in the live rows. |
| DuProcess Web Inquiry (`<host>/DuProcessWebInquiry/`) | 17 probed (MS) | **Built**, 2 counties (`duprocess.py`) | A JSON API behind the page: a count call ("Count", "Max") and a list call for one file date, no name. The page first asks `Account/isLoginRequired`; 14 counties answer true and show a login (out, and the adapter checks it before every search). Copiah and Lowndes answer false and carry a "Disclaimer and User Agreement" with no automation clause. The list gives only the first grantor and grantee of each instrument. Forrest, Pike and Tate answer 403, Pearl River 404, Rankin's robots.txt 500, Noxubee did not answer, Madison's API answers an HTML page (out). Marion runs a newer single-page app whose disclaimer could not be read (held). |
| Delta Computer Systems (`deltacomputersystems.com`) | 4 (MS) | **Out** | Terms ban automated access, scraping and bots. |
| EagleWeb (Tyler) | 23 (CA, CO, MI, MT, NC, PA, UT, WA) | **Out** | Search needs a guest login. Four more surveyed as county-built are EagleWeb too (`/recorder/web/login.jsp`, "Public Login" posts guest=true): Spokane WA (checked 2026-12-18), Whitman WA, Grant NM, Sevier UT, and El Dorado CA (its Official Records Index page links recorderclerkservice.edcgov.us/elweb/, checked 2026-12-18). |
| eSearch (`<host>/External/LandRecords/protected/v4/SrchName.aspx`) | 7 (NC 5, NY 1, KY 1) | **Out** | ASP.NET. The search pages sit under /protected/ and redirect to /External/User/Login.aspx, which either asks for an account (Pitt NC, Tioga NY: "eSearch | Account Sign In") or silently issues a "Guest User" session cookie and returns to the search (Buncombe NC, checked 2026-12-18; Granville, Jackson, Wayne NC redirect the same way; Hardin KY's hccoky.org/eSearch/ lands on protected/SrchQuickName.aspx as "Guest User" with reCAPTCHA, checked 2026-12-18). The search page also loads reCAPTCHA. Guest sessions are out in Phase 1; it offers a Date Range search, so it would be a day adapter if a guest session were ever allowed. |
| Inttek Register of Deeds online records (`<county>-live.inttek.net`) | 1 (NC) | **Out** | The entry page (Brunswick NC, checked 2026-12-18) says "Login and password no longer required!" but posts to login.ntk only with the answer to a math-problem CAPTCHA ("tests whether you are a human or a computer program"); robots.txt is 404. A CAPTCHA is never solved or got around, so nothing behind it was probed. |
| Land Records Search, county-hosted (`lrs.dekalbrecorder.com`, API `lrscoreapi-dekalb-prod.azurewebsites.net`) | 1 (IL) | **Out** | Angular app over a JSON API (DeKalb IL, checked 2026-12-18). The app's settings say login is not enforced (checkLoginSettings answers ENFORCE_LOGIN 0) and reCAPTCHA appears only on the registration form, but every search call (searchByQuickname, searchByDocNumber, searchByPin, entryBookSearch, effectiveDates) is refused with HTTP 400 without a JWT, including the empty bearer token the page itself sends; the only token source in the app is api/Authentication/authenticate (an account). There is no date search: name, document number, PIN, book and subdivision only. robots.txt is 404 on the API host; no disclaimer text in the app. |
| Kane County Recorder site (`www.kanecountyrecorder.net`) | 1 (IL) | **Out** | Every path, robots.txt included, answers HTTP 202 with a meta refresh to `/.well-known/sgcaptcha/` (SiteGround's bot check; checked 2026-12-18). A bot wall is never got around, so the search product, terms and coverage were not seen. |
| County-built recorder indexes behind Cloudflare (`publicapps.lakecountyca.gov/RecordersIndex`, `apps.marincounty.gov/RecordersIndexSearch`) | 2 (CA) | **Out** | Checked 2026-12-18. Lake CA answers HTTP 403 with a Cloudflare "Just a moment..." JavaScript challenge (the survey had seen a no-name date-range search, 150 results an answer); Marin CA answers 403 "Sorry, you have been blocked" (Cloudflare) on the search and on robots.txt. A bot wall is never got around. |
| GRM "Phoenix" official records search (`<host>/SearchService/api/`, AngularJS) | 3 (CA) | **Held** | Sacramento CA (recordersdocumentindex.saccounty.gov), Solano CA (recorderonline.solanocounty.gov) and San Francisco CA (recorder.sfgov.org), checked 2026-12-18: the same app (Config.js names `GRM.Phoenix` viewer paths, a SecureKey handshake, CaptchaService, login and shopping cart). SearchConfiguration and SearchConfiguration/GetSecureKey answer `null` to a plain client on all three, so the disclaimer (a template filled from that call) cannot be read and nothing was searched; GetMinMaxDate answers HTTP 500. Held for a browser trace (see Sacramento CA index below); the key handshake is not worked around. |
| Napa County Official Records, county-built (`services.napacounty.gov/OfficialRecords/`) | 1 (CA) | **Out**: name only | ASP.NET MVC with Kendo UI (checked 2026-12-18): robots.txt redirects to a 404 page; no CAPTCHA for the public search (the login is for the paid subscription area). The one public form (Home/NameSearch) requires a full name (the page's validator marks Name required; From and To dates are optional filters), and the page says it gives "the limited index display of official records only". No date, number or type search, so it stays a seeded lookup at most (decision-tree step 4), not a bulk source. The disclaimer is a hold-harmless and accuracy notice and does not mention automation. |
| California pages that lead to platforms already ruled on | 5 (CA) | **Out** | Followed from the county pages the survey listed (checked 2026-12-18): Santa Cruz (santacruzcountyca-web.tylerhost.net/web), Sonoma (crarecords.sonomacounty.ca.gov/selfserviceweb/) and Inyo (inyococa-web.tylerhost.net/web, linked from the county's recorded-documents page) are Tyler Self-Service, out of this scope; Imperial (recorder.co.imperial.ca.us/RecorderWorksInternet/) and Stanislaus (crweb.stancounty.com, a RecorderWorks app) are RecorderWorks, handled with that platform. El Dorado is in the EagleWeb row and San Francisco in the GRM row. |
| Pages outside California that lead to platforms already ruled on | 1 (MA) | **Out** | Plymouth MA (titleview.org/plymouthdeeds/, checked 2026-12-18): Avenu Insights' "20/20 Perfect Vision Land Records I2", the i2 product of the USLandRecords row, handled with that platform; printing needs a paid TitleView subscription. robots.txt is 404. |
| DRMS American Land Records (`www.americanlandrecords.com`, county pages `<county>records.kylandrecords.com`) | 2 (KY) | **Out** | Taylor and Webster KY, checked 2026-12-18. The county page's click-through says "All data mining is strictly prohibited" and "By selecting I AGREE you are stating that you will not systematically download data or images from this site"; americanlandrecords.com's robots.txt says "The API behind them is not for crawling: reading the county indexes in bulk gets an address banned" and that section XI of its Terms of Service forbids bots, scrapers and bulk copying. Taylor's page offers "Bulk Downloads" through a contact form (name, email, phone): a records request, Phase 2. |
| Latah County Property Records Research (`latahcountyid.gov/auditor/audrecordsearch/`, API `api.latah.id.us/web/GetRecords`) | 1 (ID) | **Not built**: no dates | Checked 2026-12-18: robots.txt 404 on both hosts, no login or CAPTCHA, terms of use are a no-liability notice. The page's script calls GetRecords?name=&inst=<n>, so an instrument-number walk works with no name (instrument 600000 answered; 650000 and 680000 "No Records Found.", so the current number is between). Each row gives document number, book and page (NA lately), party name and type (GRANTOR/GRANTEE), document type and page count, but no recording date, and the documents are images (not read). Without a date a row cannot become a dated instrument, so it is not built (owner's call below). |
| Logan Systems | 28 (NC 19, VA 9) | **Out** | Blazor app over a SignalR socket: no HTTP search to call; Albemarle's robots.txt disallows. Warren NC (warrenrod.org) added 2026-12-18: the same app. |
| masslandrecords.com, nylandrecords.com | 8 (MA), 2 (NY) | **Out** | Challenge page on the search. |
| crmspublic.com, arcountyrecords.com | 3 (MS), 2 (AR) | **Out** | robots.txt disallows the search; arcountyrecords' robots.txt names Claude. |
| NJ county clerks (NewVision SearchNG, PRESS) | 8 (NJ) | **Out** here | Atlantic, Camden and Bergen offer BrowserView (another session's platform) or a desktop client; Passaic needs a guest login or disallows in robots.txt; Monmouth answers 403, Cape May's robots.txt 503, Essex did not answer. Rechecked 2026-12-18: Ocean's SearchNG page launches a ClickOnce desktop client, and its "Free Search" button leads to a BrowserView page with a reCAPTCHA on every search; Mercer's SearchNG page offers a registered desktop client, and its other button leads to mercercounty.org/publicsearch, which answers HTTP 403 (Akamai). Burlington was built instead (the PRESS row below). |
| Helion Digital Research Room (`<host>/DigitalResearchRoom[Public]/`) | 30 probed (OR 24, NV 3, WA 2, ID 1) | **Built**, 12 counties (`helion_drr.py`) | ASP.NET MVC. A disclaimer with "I Agree" (accuracy and liability only, no automation clause) or none at all, then a recording-date form with no name: "N Results Found", 50 documents a page, then 500 a page. Each document gives its number, date, type, every DIRECT (grantor) and INDIRECT (grantee) party, legal fields and the documents it cites (loaded as instrument refs). Configured (checked 2026-12-17): Esmeralda NV; Benton, Harney, Klamath, Lincoln, Malheur, Polk, Tillamook, Umatilla, Wasco, Wheeler, Yamhill OR. Out: a reCAPTCHA on the disclaimer (Canyon ID; Clackamas, Coos, Crook, Hood River, Jackson, Josephine OR), a Cloudflare challenge (Douglas OR), robots.txt disallows (Deschutes, Marion OR; San Juan WA) or does not answer (Lincoln, White Pine NV; Curry, Jefferson, Sherman OR; Skamania WA). |
| Mediciland (`search.<county>.utah.gov.mediciland.com`) | 2 (UT) | **Out** | A React app whose data API (`titlecache.mediciland.com/api/v2/documents`, robots.txt 404) answers 401 to a search with no Auth0 token (Morgan, 2026-12-17): a login gate. The index fields are machine-extracted by the vendor ("DocAI") and one search stops at 500 results. Morgan and Piute: the recorder's own export (phase 2). |
| theCountyRecorder.com (Saul's Creek Engineering) | 6 (AZ) | Held | robots.txt 404; the disclaimer is informational use and liability only; the public search is free. The search takes a recording date range with no name, but two plain form posts for one Navajo day answered the site's "Unrecoverable Error" page (2026-12-17), so it was left there rather than send more; the page's own request would have to be traced in a browser. The "Index Book" pages are scanned images (OCR: out). Web Subscriptions and Corporate Services are the paid route. |
| Computer Arts Recorded Documents (`recording.<county>/`) | 2 (ID) | **Built**, 1 county (`computer_arts.py`) | ASP.NET MVC, no login, no CAPTCHA, no disclaimer or terms (a copyright footer), robots.txt 404. A GET with a recording date and no name lists every document of the day in one page (number, date, pages, submitter, type, description; no total beyond the rows; a name search stops at 1,000 rows, the cap assumed); each document's `Home/InstDetails/<number>` page gives its names by side (R grantor, E grantee) and the description, whose cited numbers ("#252042") load as instrument refs. A day costs one search plus one page per kept document (9 a day on average, at most 26 in 90 sampled days). Configured: Washington ID (checked 2026-12-17). Adams ID answers a search with no name with "No records were found" (dates filter only beside a name): no day search. Its instrument numbers are sequential and `InstDetails` answers by number with the type, date and names, so a number walk (about 1,500 a year) would cover it; not built. |
| mtcounty.com Document Search (`webx.mtcounty.com/bmsrdl.php?customer_id=<n>`) | 1 (MT) | **Built**, 1 county (`mtcounty_webx.py`) | PHP, no login, no CAPTCHA, no disclaimer or terms (a copyright footer), robots.txt 404. A GET with a recording date range and no name lists every document received in it in one page: number, document date, receipt date, type code, grantor and grantee names (one per line) and the legal description. Every search answer comes with HTTP 500: the page stops right after the results table (the footer never renders), so the adapter accepts a 500 only for a whole answer and still retries and raises any other. No count beyond the rows; a hidden cap answers an oversized range with "No records returned" (three months, 1,339 rows, answer in full; six months do not), far above a day (about 20). Each document's detail page gives book, page and "Reference from Other Document (to)", read only for types with a ref (releases, assignments, substitutions, modifications). Configured: Lincoln MT (customer 188, checked 2026-12-18). The host's root is a hosting default page and the survey lists no other county on it. |
| Missoula County Land Records Research (`gis.missoulacounty.us/Research/DOC/ByAdvanced`) | 1 (MT) | **Built**, 1 county (`missoula_research.py`) | County-built page over a JSON API (`/ResearchAPI/api/ResearchAPI/`): no login, no CAPTCHA, robots.txt 404, a page disclaimer that the material is informational and unwarranted (nothing forbids automation). GetRecordsByAdvanced with no name and no type, the day as both dates, lists every document recorded that day: recording number, date, type code, book type, book and page, grantor and grantee names, legal summary, and the documents it cites by book and page. 500 documents an answer ("Limited to 500 results"; a two-week search returned its first 500 in date order); a day holds about 80 (82 on 2025-06-02, 69 on 2016-12-12, current to the day before), and a capped day is searched one type at a time from the 136-code type lookup. Documents are keyed by book and page (what citations use), with the recording number kept as the instrument number. Checked 2026-12-18. |
| Courthouse Computer Systems ASP "Consolidated Land Index", county-hosted (`<host>/<county>ncnwpub/SearchService.asp`) | 1 (NC) | **Built**, 1 county (`ccs_asp.py`) | Surry NC (rod.co.surry.nc.us/surryncnwpub/), checked 2026-12-18: no disclaimer or terms, no CAPTCHA, robots.txt 404; a login on the page starts a print session only and is not used. The page's script calls an XML service that keeps the last search in the ASP session: cmd=search with no name and the day as both dates counts the day's index rows (one per grantor and grantee pair) and documents, and cmd=getpage reads them 500 a page: instrument number, date, kind code, book and page, description, grantor and grantee (last and given names), and the one document a row cites (book kind, book, page). maxrecordcount is the page's own 10,000-row cap (a smaller value cuts the count; June 2025 held 2,807 rows, 740 documents); a day holds about 170 rows (168 rows, 39 documents on 2025-06-02; 270 rows on 2016-12-12; current to 2026-12-16). Documents are keyed by book kind, book and page (citations name the Record Book), plats by the plat book. |
| Burlington County Clerk PRESS (`press.burlingtoncountynj.gov/Press/clerk/ClerkHome.aspx`, ASP.NET) | 1 (NJ) | **Built**, 1 county (`burlington_press.py`), monthly partitions | Checked 2026-12-18: robots.txt 404, no CAPTCHA, a login offered but not needed to search; terms of use are a security-monitoring notice and a disclaimer of warranty, the disclaimer calls the index information-only and notes a limited number of concurrent connections (one connection is used). Daniel's Law redactions and removals are not in the index. The name search needs a last name, and block-and-lot with no block returned only 19 of a day's ~226 instruments, so the adapter uses "By Document Type": county wide, one of 211 types, a date range, at most 2000 rows ("Total Records"), 100 a page through the grid's postbacks (a larger page size answers HTTP 500; a search posted from a results page answers 500, so each type posts the form page's own fields). Rows pair one direct (grantor) and one indirect (grantee) party with instrument number, date, town, block, lot, book and page; no citations. June 2025 swept: 314 requests in about 55 minutes (about 10 s each, the searches slow on the server), 54 types with rows, and DEED, DIS, MTG and NSM each reached the 2000-row cap, so those are re-searched by half-months. A month costs about 400 requests (about 70 minutes); loading 2016-12 to now is about 140 hours at one connection. |
| BIS The Lookup, Tennessee form (`search.register.<county>.tn.us/search/content.php?state=tn&county=<key>`) | 1 (TN) | **Built**, 1 county (`bis_davidson.py`) | The same product as the NC Lookup with a different search form (`davidson_form`, `searchType=davidson`). PHP, no login, no CAPTCHA, no disclaimer or terms page; robots.txt disallows paths outside `/search/` and names only GPTBot. A POST with a recording date range, no name, every category checkbox and every document type lists one row per document: instrument number, recording date, grantors, grantees, type code, property description, cross-references (`<number>-<code>`), consideration. With no category checked the answer is "No results found." One answer stops at 1000 rows without saying so (a three-day search returned the first day's 728 and 272 of the next); a day that reaches 1000 is searched again by halves of the type list until each part comes back under it. The menu names all 105 types. Configured: Shelby TN (checked 2026-12-18; about 730 documents on a June 2025 Monday, 2.7 MB). |
| landweb.dll (IntraWeb), LandShark, landTract (MI) | 11 (MI) | Held / **Out** | `landweb.dll` (Chippewa, Lake, Lapeer, Mackinac, Newaygo, Otsego, and Dickinson, Iron and Ontonagon, whose county pages lead to rod.dickinsoncountymi.gov, ironcountyrecords.com and rod.ontonagoncounty.org/landweb.dll, checked 2026-12-18; robots.txt 404, or Lake's content-signal comments with no disallow) serves a script shell that opens a stateful IntraWeb session with `/landweb.dll/$/StartCheck`; that call answered 500 twice to plain requests (2026-12-17), so it was left there: tracing it needs a browser (held, owner's call). Arenac's LandShark is an account app (login page, a guest user name, billing): out. Livingston's landTract charges "$1.50" per search: out (paid). |
| Tyler Self-Service, Virginia circuit clerks | 3 | Owner's call | Hanover, Rockingham and Harrisonburg pass every technical check, but Rockingham's disclaimer cites Va. Code 17.1-293: data "is not to be sold or posted on any other website or in any way redistributed to any third party". |

## Adding a Compiled Technologies IDX county

`uv run python -m equity.adapters.compiled_idx_scaffold --county <fips> <Name> <base URL>
--samples <dir> --write` checks robots.txt, refuses a login page, a challenge or a host with no
"Date Range" search, reads the type list, and samples three weekdays (counts only: org or
person per side, never names) to set each type's party directions; a type whose direction the
pooled samples do not show stays other/other, and anything unclear loads as OTHER. A host whose
Results menu offers only a PDF export is written with `results: grid` (the results grid,
paged). Then
wire it in `config/sources.yaml`, `config/debt_kinds.yaml` and `config/refresh.yaml`, record its
fixture (`uv run python -m equity.adapters.record <source_id> day=2026-11-02 limit=1`) and
regenerate `docs/gaps.md`, `docs/coverage_by_county.md` and `docs/categories.md`. No
`judgment_filings.yaml` entry for OH or WV until the owner rules on judgment liens there.

## Clerk judgment searches (first pass, 2026-12-17)

From the survey's free-search court sites (TN 67, WV 34, FL 30, CA 28, TX 23 rows read), by
page markers, robots.txt and one county per cluster; no adapter came out of it.

| Platform | Rows | Verdict | Why |
|---|---|---|---|
| Local Government Corporation court records (`<county>.tncrtinfo.com`) | 64 (TN) | **Out** | robots.txt is `Disallow: /` (Bedford read; the file starts with a byte-order mark, which hid the rule from Python's robots parser until `http.py` was fixed), and the search sits behind a "check the box" CAPTCHA. |
| Compiled Technologies IDX (WV) | 29 | Built above | The same county clerk index as the verdicts table's IDX row (34 WV counties built under the 2026-12-17 ruling); its judgment, abstract and execution rows load as court orders with neutral roles until the owner rules on WV judgment liens. Harrison, Monongalia and Wetzel show a reCAPTCHA (out). |
| eDocTec PublicRecords (TX) | 7 | Built above | The county clerk's records search; abstracts of judgment load through the recorder adapter. |
| California superior courts | 28 | **Out** | 18 load reCAPTCHA, one a Cloudflare challenge, the rest need an account (Sacramento, Placer) or search by name or case only. |
| Florida clerks | 30 | **Out** for now | Most carry reCAPTCHA, Turnstile or a Cloudflare challenge; the rest need a login (Alachua, Lake, Polk, Sarasota) or were not traced. |

## Owner decisions from the 2026-12-17 pass

- **DuProcess logins.** 14 Mississippi counties answer `isLoginRequired: true` while their
  search API still answers without one. Read as a login gate (out); a few count calls were sent
  to them before the flag was found, and nothing from them was kept.
- **One host, many counties.** Seven eDocTec counties share `www.edoctecinc.com`, two share
  `mclennan.edoctec.com`: 5 s apart each, and they should not run in parallel.
- **Types that are guesses.** Yancey NC's `MI` is excluded as a military discharge; NC
  satisfactions (`SAT`, `SF`, `SATIS`) load as releases with neutral roles; DuProcess releases
  read lender to borrower from live rows. Each config's TODO header lists them.
- **Judgment liens in NC and MS.** No `judgment_filings.yaml` entry: which recorded documents
  are judgment liens there is the owner's call. Texas abstracts on eDocTec are listed.
- **Thin rows.** DuProcess lists only the first grantor and grantee per instrument; the parcel
  id it prints stays in the legal text (no instrument-to-parcel link yet).
- **Held.** Marion MS (new app, disclaimer not readable),
  theCountyRecorder, Adams ID (Computer Arts, number walk only) and the six landweb.dll
  counties in Michigan (rows above).
- **Helion types.** Most counties' type lists are long (Tillamook 846, Umatilla 604) and most
  names match no reviewed mapping, so they load as OTHER until reviewed; releases and
  reconveyances keep neutral roles. Which recorded documents are judgment liens in Oregon and
  Nevada is left open (no `judgment_filings.yaml` entry).
- **theCountyRecorder and landweb.dll traces.** Tracing either search in a browser would load
  the page's assets faster than 2 s apart on that host: the owner's call.
- **Washington ID types.** The site lists only filter groups, so the config holds the 54 types
  seen in 90 sampled days; others load as OTHER. LIEN - INDIGENT (a county lien for indigent
  medical care) is excluded as medical; whether to keep it as a debt is the owner's call.
- **Adams ID number walk.** A walk of `InstDetails` from the first number of 2016-12-11 to the
  top (about 15,000 pages at 3 s, 13 hours) would load Adams; build it or skip it.
- **Forsyth types.** The listing prints type names (82 seen in 36 sampled days); satisfactions
  load as releases, assignments and substitutions keep neutral roles, JUDGMENT and CONSENT
  JUDGMENT load as court orders, and SEPARATION AGREEMENT is excluded as a family record.
  A day is three requests, the last about 1 MB.
- **Lincoln MT types.** The site prints 10-character type codes and lists none, so the config
  holds the 56 seen in 16 sampled months (7,734 rows). 17 codes whose meaning is not certain
  (RL, CA, TJT, NPI, PERM/FILE, TRUST/SALE, TERM.SALE and others) load as OTHER until named;
  LIENS and RIGHT/LIEN stay OTHER; DD 214 is excluded as military. Montana judgment liens are
  docketed with the district court clerk (MCA 25-9-301), so JUDGMENT stays a court order.
- **Pasco FL terms.** The Clerk's disclaimers page (pascoclerk.com/124, read 2026-12-18) says
  the site "is intended for personal use of the public for informational purposes only. The User
  is prohibited from reproducing, publishing on-line, selling, reselling, or otherwise
  disseminating data or information accessed pursuant to this disclaimer agreement, except as
  permitted by law." The 2026-12-09 ruling covers personal-use terms that say nothing of
  automation; this one also bars reproducing the data, so it is the owner's call. Technically it
  is a number walk: the name search needs a name, but the instrument list
  (`appdot-public-sup-svcs-results-or-instrument-list-v2.asp`, a self-submitting form POST)
  shows 100 documents an answer from a starting instrument number, in order, with both parties,
  date, type, book, page and legal (about 1,500 answers a year). robots.txt on app.pascoclerk.com
  is 404; no login, no CAPTCHA. Not built.
- **Volusia FL terms.** The Official Records inquiry (app02.clerk.org/or_m/) opens on a
  click-through disclaimer (read 2026-12-18) with the same clause as Pasco: "The User (you) are
  expressly prohibited from reproducing, publishing on-line, selling, reselling or otherwise
  disseminating data or information accessed pursuant to this Disclaimer Agreement, except as
  permitted by law." robots.txt is 404, no CAPTCHA; the index runs from 1988-04-04. Held with
  Pasco: the owner's answer on Pasco decides both. The disclaimer was not accepted and the
  search was not probed.
- **Hinds MS robots.** The county site (co.hinds.ms.us/pgs/newindex.asp) links the Chancery
  Clerk's General Index, sectional indexes, Judgment Roll and circuit and county civil cases, all
  under /pgs/apps/, which robots.txt disallows (with a 10-second crawl delay). Its one exception,
  "Allow: pgs/apps/gindex.asp", has no leading slash, so standard parsers (Python's robotparser,
  which PoliteClient uses) ignore it, and the query page gindex_query.asp would stay disallowed
  either way. Not probed (checked 2026-12-18). Only the county fixing robots.txt, or giving
  written permission, would open it; the disclaimer itself is about accuracy only.
- **Sacramento CA index.** The county's Online Index of Recorded Documents (since 1849) is an
  AngularJS app at recordersdocumentindex.saccounty.gov (robots.txt 404) over a JSON API
  (SearchService/api/: SearchConfiguration, Search/GetSearchResults). The disclaimer text and
  the sign-on flag come from the SearchConfiguration call, and the search page first fetches
  SearchConfiguration/GetSecureKey and sends its EncryptedKey and Password back as headers. To a
  plain client both calls answer `null` (checked 2026-12-18), so the disclaimer could not be
  read and nothing was searched. The app also ships a CAPTCHA service (where it applies is not
  known). Held: a browser trace would show whether the public search needs only the disclaimer
  or more; the key handshake is not worked around. Solano CA (recorderonline.solanocounty.gov)
  runs the same app and answers the same way (checked 2026-12-18); one trace would settle both.
- **Sarpy NE history.** RODLookup is indexed only to 2026-03-11 and needs its date picker traced
  (access-rulings.md); the current index is on Tyler behind an account.
- **Skagit WA terms.** The county-built recording search (classic.skagitcountywa.gov/search/Recording)
  says "By using this search, you are agreeing to Skagit County's terms and conditions", but the
  linked terms page (/Departments/Home/draftTermsandConditions.htm#recordeddocs) is a 404 on both
  the classic and www hosts (checked 2026-12-18), so the terms cannot be read and quoted. Held as
  with Marion MS. Technically: robots.txt is 404, no login or CAPTCHA; an ASP.NET form (about
  91 KB of ViewState) whose script accepts a date range with no name, 246 document types, sort by
  file number, and a cross-page postback to Results.aspx with paging. One date-only postback
  answered "No query parameters provided"; the postback needs a browser trace before it can be built.
- **Latah ID undated index.** A number walk of api.latah.id.us/web/GetRecords would load every Latah document's type and parties (one request per number; which number starts 2016-12-11 cannot be told, since no row carries a date), but the index has no recording date. Load it with recorded dates left empty (instrument order only), or skip it? Not built until you decide.
- **Missoula MT liens.** Montana dockets judgment liens with the district court clerk (MCA 25-9-301), so JUD (Judgment) stays COURT_ORDER and gets no judgment_filings.yaml entry; ATT (attachments and writs), CTL (county tax lien), LM (liens miscellaneous) and NRL stay OTHER until you rule. FTL (13 in 2025 H1) names the IRS on the grantor side; ML (26) names the claimant on the grantor side.
- **Surry NC liens.** North Carolina dockets judgment liens with the clerk of superior court (G.S. 1-233), so JGMT and JGMTNPF (judgments recorded with the register of deeds) stay COURT_ORDER with no judgment_filings.yaml entry; LIEN and FORC stay OTHER until you rule. SEP AGMT, MEMO SEP and DS (separation agreements) are excluded as SEP/A is in the BIS counties.
- **Burlington NJ load cost and liens.** PRESS can only be read one document type at a time, so loading 2016-12 to now is about 140 hours of one-connection crawling (a month about 70 minutes; the monthly refresh the same). Run the backfill, or load only recent years first? Judgments (JUDG, FJD, CCJ, COJ, AMJ, AJUD) stay COURT_ORDER with no judgment_filings.yaml entry (a docketed Superior Court judgment is a statewide lien, N.J.S.A. 2A:16-1); TSL (tax sale certificate), CL, MCL, CLN, NUB, WAR, WOE and WLF (welfare lien) stay as drafted until you rule. CRIM, DYFS, MSR, SHR, MGB and SHB are excluded.
- **Shelby TN court decrees.** CRTD (COURT DECREE) is the largest type, 222 of 728 documents on
  2025-06-02: people on the grantor side, 30 distinct organizations (banks, debt buyers, finance
  companies) on the grantee side, no legal description. Tennessee judgment liens are made by
  recording a certified copy of the judgment with the register (T.C.A. 25-5-101), so these look
  like recorded money judgments. Loaded as COURT_ORDER with other/other roles; whether to list
  them in judgment_filings.yaml (debtor = grantor) is the owner's call.
- **Phase 2 or 3 channels seen.** Logan Systems and the EagleWeb, masslandrecords,
  nylandrecords and Delta counties would need the office's own bulk export or a records
  request; Judici sells civil dispositions (above). Nothing was sent.

## Adding a Tyler Self-Service county

`uv run python -m equity.adapters.tyler_scaffold --state TX --county <Name> --fips <5 digits>
--url <any URL on the county's tylerhost site>` reads the site (robots.txt, disclaimer, menu,
search forms, the form's document type list), stops on a CAPTCHA, robots rule or terms clause,
prints the disclaimer, and drafts the config: each type is mapped by its description from the
reviewed configs, then by fixed patterns, else OTHER. Read the printed disclaimer, then run it
again with `--read-terms --write`. Then wire the source in `config/sources.yaml`,
`config/debt_kinds.yaml`, `config/judgment_filings.yaml` (Texas abstracts) and
`src/equity/gaps.py`, record its fixture
(`uv run python -m equity.adapters.record <source_id> day=2025-06-02 limit=1`), and regenerate
`docs/coverage.md` and `docs/gaps.md`.

Outside Texas the draft learns only from the Texas configs and keeps no direction Texas alone
showed: a creditor side comes only from the United States' name, and judgments, abstracts (a
transcript of judgment included), state and local liens and any release that names no mortgage
or deed of trust are other/other. Which recorded documents are judgment liens in that state is
left open: no `judgment_filings.yaml` entry until the owner settles it.

A county whose result rows read "number • grantors • grantees", with no type column (Garfield
WA), takes `row_layout: parties_heading`. The adapter then reads each row's type from its
document page (one more request a row), and puts a heading with one group of names, which
could be either side, to the search form's Grantor and then Grantee name field for the same
day; neither listing the row keeps the names with role other and a `party_side_unknown` issue.
Before setting it, check the side order on a few rows with those two fields. The fixture
recorder refuses any row whose heading names no configured type, so a county laid out this way
and missed is never written as a fixture.
