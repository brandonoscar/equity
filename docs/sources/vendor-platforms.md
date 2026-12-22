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
| Tyler Self-Service (`*.tylerhost.net/web/`) | 85 | **Built**, 12 + 11 + 10 counties | Disclaimer click-through, then a search by recording date. Of the 73 not first configured: 32 put a CAPTCHA on the disclaimer, 13 offer no public land-records search (menu has only marriage or vital records), 7 did not answer, 2 are Virginia (held, below) and 21 passed. All 21 are configured: 11 in Texas, and Yuma AZ, Montrose CO, Ada, Blaine, Teton and Valley ID, Wexford MI, Orleans NY, Garfield and Lincoln WA, whose lien directions are neutral until sampled (below). Garfield's result rows print the parties' names where the document type goes: its config reads them with `row_layout: parties_heading` (below). On 2026-12-18 seven survey counties serving Tyler Self-Service from their own domain (not `tylerhost.net`) were checked with the scaffold: **San Luis Obispo CA and Cleveland OK built** (disclaimers on accuracy, liability and indemnity only; Cleveland's headings put book type, book and page before the number, which the parser now reads); Santa Barbara CA and Kittitas WA put a CAPTCHA on the disclaimer; Lyon NV offers no recording-date search; Santa Cruz CA and Skagit WA are not Tyler search pages (a county page and an IQS search). |
| LandmarkWeb, AcclaimWeb, RecorderWorks, NewVision BrowserView | 22, 21, 5, 1 | **Built** (`landmarkweb.py`, `acclaim.py`, `recorderworks.py`, `newvision_browserview.py`): 8, 16, 4 and 2 counties registered | On 2026-12-17 the 41 survey counties on these platforms not yet built were checked. **18 built:** Okeechobee FL, Merrimack NH, Churchill and Elko NV (LandmarkWeb); Brevard and Highlands FL, Hudson NJ, Dauphin PA, Pickens SC, Nevada CA, Eagle and Grand CO, Chelan, Douglas and Pend Oreille WA (AcclaimWeb; Pend Oreille's form still says "Released through 09/29/2021" while later days are indexed, so its config sets `trust_released_through: false` and loads later rows as `index_unverified`); Modoc and Siskiyou CA (RecorderWorks); Osceola FL (BrowserView). **2 held** (`enabled: false`): Larimer CO (frequent-user agreement, skipped for now) and Contra Costa CA (county terms unread), see [access-rulings.md](access-rulings.md). Palm Beach FL (LandmarkWeb at erec.mypalmbeachclerk.com, checked 2026-12-18) is held, not built: its own disclaimer has no automation clause and no CAPTCHA was seen, but the clerk's linked Privacy Policy & Terms of Use and its robots.txt answer HTTP 403, so the terms are unread (the Contra Costa rule). **21 out:** Citrus FL and Clark WA (disclaimers ban high-volume or automated access and data mining); Douglas KS (live reCAPTCHA, plus a K.S.A. 45-220 certification); Marion FL (reCAPTCHA v3 after 5 searches); Polk FL (search fields RSA-encrypted in the browser, an open question); Pinal AZ and Baker FL (Cloudflare); Chaffee CO, Clay, Escambia and Monroe FL and Clarendon SC (robots.txt plus a challenge); Hancock ME (reCAPTCHA); San Diego CA and Lee FL (HTTP 403); Putnam OH (robots.txt disallows the search); Carson City NV (robots.txt unreachable, read as disallow); Lincoln NM and Mercer OH (port 8443, which this container's proxy cannot reach); Adams CO (TLS certificate does not verify); Ellis TX (the search answers HTTP 500). The last four are technical, not rulings: recheck them from another network. |
| Nebraska Deeds Online (MIPS, `nebraskadeedsonline.us`) | 61 (NE) | **Built** (`ne.<county>.recorder_index`) | No robots.txt (404), no login, no CAPTCHA or CDN. A date-range search with every type box ticked and no name returns the window's instruments, 20 a page: number, filing date, legal, grantor and grantee columns, type code; a detail page adds remarks (e.g. a reconveyance citing its deed of trust, not read). Each county's codes and names come from its own type list (`equity.adapters.nebraska_deeds_scaffold`). Tax lien notices name only the taxpayer. Its footer reads "Copyright 2009 MIPS Inc. All rights reserved": not a bar under the 2026-12-15 ruling. |
| USLandRecords / Neumo i2 (`i2*.uslandrecords.com`) | 29 | **Not built**: challenge served | The 2026-12-17 ruling allows the Cloudflare Bot Management cookies only while no challenge is served. Re-probed 2026-12-17 (one request each to five hosts: RI, Gloucester NJ, Kent DE, Bandera and Upton TX): every search page answered HTTP 403 with a Cloudflare "Just a moment..." challenge, and robots.txt is now Cloudflare's managed file, which disallows ClaudeBot and other named crawlers. Stopped and raised (access-rulings.md); no adapter. Before the challenge: date search with no name (100 rows a page), names one request per document. Nassau NY's terms ban "automated data search and programs" (out under any ruling); TexasLandRecords.com's terms ("by any means other than through the interface") are an open question for the Texas hosts. |
| Compiled Technologies IDX (OH, WV) | 53 counties (52 probed 2026-12-17; Gallia OH not, per the ruling) | **Built**, 37 counties (`compiled_idx.py`: 3 OH, 34 WV) | Under the 2026-12-17 ruling the adapter posts one fixed session id, the SHA-256 of the project's declared user agent, to `Default.aspx/setsession` (never a browser fingerprint, never rotated). Then a date-range search with no name (two DevExpress callbacks) and, on 23 hosts, the Excel export of every row; 14 older builds export only PDF, so the adapter reads their results grid instead (`results: grid`), 100 rows a page, turning pages with the grid's own "next page" callback (checked 2026-12-17: 1,371 of 1,371 rows over five days in Tyler WV). One row per party pair (CREDITOR/DEBTOR, GRANTOR/GRANTEE). robots.txt is 404 on the built hosts and none shows terms; compiled-technologies.com has no terms page. Vital, family, guardianship, criminal and Medicaid types are excluded. Left out (16): robots.txt disallows the search (Barbour, Calhoun, McDowell, Morgan, Upshur, Wyoming WV), login (Hampshire, Kanawha, Mercer, Raleigh WV), paid subscription (Berkeley WV), no date-range search (Monroe, Wetzel WV; Harrison and Monongalia WV, reCAPTCHA slider), Cloudflare (Gallia OH). |
| Fidlar AVA / Direct Search | 76 rows (~70 counties) | **Out** | Every search sends a reCAPTCHA v3 token (`FidlarCaptchaSolution` header); the vendor's FAQ says the CAPTCHA is "to prevent data mining". |
| GovOS / Kofile PublicSearch (`*.publicsearch.us`) | 116 rows | **Out** | robots.txt disallows `/` and names Claude crawlers; the search answers 403 with a challenge. |
| OKCountyRecords (KellPro) | 66 (OK) | **Out** | Home page answers 403 with a challenge page. |
| Kofile CountyFusion | 63 rows | **Out** | Search is behind a guest login. |
| Cott Systems | 47 rows | **Out** | "Sign in as Guest" plus reCAPTCHA. |
| SearchIQS | 52 rows | **Out** | "Search as Guest" session. |
| Courthouse Computer Systems (NC, OH, SC) | 34 | **Out** | Cloudflare challenge. |
| Ingenuity probate (AL) | 50 | **Out** | Site terms prohibit bots, scrapers and other automated tools. |
| Surry County public records search (`rod.co.surry.nc.us/surryncnwpub/`) | 1 (NC) | **Built** | `nc.surry.recorder_index` (`nc_nwpub.py`). No login (offered only for printing), no CAPTCHA or disclaimer, robots.txt 404. The page's XML service answers a day's grantor search and grantee search with no name (`cmd=search`, then `cmd=getall`); grantors are read from the first, grantees from the second, because the site's party call lists every name on both sides. Releases and agreements are cross-indexed (every party on both sides). |
| Courthouse Computer Systems (`*.courthousecomputersystems.com`) | 32 (NC) | **Out** | robots.txt names ClaudeBot, anthropic-ai and Claude-Web (and other AI agents) to keep out. Not probed past robots.txt. |
| Cott eSearch (`cotthosting.com/nc*`, county-hosted `/External/LandRecords/`) | 19 (NC) | **Out** | Runs as a "Guest User" session and loads Google reCAPTCHA (v3) on the search page (checked on Jones, Onslow and Rowan; Pitt opens on a login page; same as Hardin KY). Wayne's page answered empty on 2026-12-22 (not checked). |
| Logan Systems Public Records, Blazor app (`*ncrod.org`, `*corod.org`, `*rod.org`) | 14 (NC: Ashe, Cabarrus, Catawba, Chatham, Cumberland, Davie, Hoke, Lee, Martin, Sampson, Union, Vance, Wilkes, Yadkin) | **Out** | A Blazor Server app: the page is drawn over a websocket, so the search cannot be posted as a form; reading it would need a headless browser. Owner decision 2026-12-22: plain HTTP only, no headless browser. robots.txt 404. |
| Logan Systems Public Records, ASP app (`Opening.asp`/`Welcome.asp`) | 6 (NC) | **Out** / **Held** | Anson, Bladen, Cherokee, Northampton and Swain: robots.txt allows only Opening.asp and Welcome.asp (out). Warren (robots 404): the full-system search is a Visual WebGui app that answers the declared client "Browser Is Not Supported" (held; the user agent is not changed). |
| BIS name-pick layout (Davidson `davidsondeeds.com`, Guilford `rdlxweb.guilfordcountync.gov`, New Hanover `search.newhanoverdeeds.com`) | 3 (NC) | **Out** | robots.txt `Disallow: /`. |
| Other NC registers of deeds | 10 (NC) | **Out** | Wake and Durham (Tyler Self-Service): reCAPTCHA on the disclaimer (`/web/checkHuman`). Johnston: Tyler EagleWeb guest login. Mecklenburg, Moore, Carteret (Aumentum): robots.txt `Disallow: /`. Orange: 403 with a CAPTCHA page. Brunswick (inttek): CAPTCHA and login. Chowan: did not answer (503) on 2026-12-22. Not yet checked: Stokes (no answer), Lincoln (a page drawn by script), Franklin and Wilson (no search link found on the county page). |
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
| EagleWeb (Tyler) | 23 (CA, CO, MI, MT, NC, PA, UT, WA) | **Out** | Search needs a guest login. |
| Logan Systems | 27 (NC 18, VA 9) | **Out** | Blazor app over a SignalR socket: no HTTP search to call; Albemarle's robots.txt disallows. |
| masslandrecords.com, nylandrecords.com | 8 (MA), 2 (NY) | **Out** | Challenge page on the search. |
| crmspublic.com, arcountyrecords.com | 3 (MS), 2 (AR) | **Out** | robots.txt disallows the search; arcountyrecords' robots.txt names Claude. |
| NJ county clerks (NewVision SearchNG, PRESS) | 9 (NJ) | **Out** here | Atlantic, Camden, Mercer, Ocean and Bergen offer BrowserView (another session's platform) or a desktop client; Burlington and Passaic need a guest login or disallow in robots.txt; Monmouth answers 403, Cape May's robots.txt 503, Essex did not answer. |
| Helion Digital Research Room (`<host>/DigitalResearchRoom[Public]/`) | 30 probed (OR 24, NV 3, WA 2, ID 1) | **Built**, 13 counties (`helion_drr.py`) | ASP.NET MVC. A disclaimer with "I Agree" (accuracy and liability only, no automation clause) or none at all, then a recording-date form with no name: "N Results Found", 50 documents a page, then 500 a page. Each document gives its number, date, type, every DIRECT or GRANTOR party (the grantor side) and INDIRECT or GRANTEE party (the grantee side), legal fields and the documents it cites (loaded as instrument refs). Configured (checked 2026-12-17): Esmeralda NV; Benton, Harney, Klamath, Lincoln, Malheur, Polk, Tillamook, Umatilla, Wasco, Wheeler, Yamhill OR; Whatcom WA (added 2026-12-18 at recording.whatcomcounty.us: GRANTOR/GRANTEE labels, and a view-switch form with SearchId before the pager, so paging posts the form that has Start). Out: a reCAPTCHA on the disclaimer (Canyon ID; Clackamas, Coos, Crook, Hood River, Jackson, Josephine OR), a Cloudflare challenge (Douglas OR), robots.txt disallows (Deschutes, Marion OR; San Juan WA) or does not answer (Lincoln, White Pine NV; Curry, Jefferson, Sherman OR; Skamania WA). |
| Mediciland (`search.<county>.utah.gov.mediciland.com`) | 2 (UT) | **Out** | A React app whose data API (`titlecache.mediciland.com/api/v2/documents`, robots.txt 404) answers 401 to a search with no Auth0 token (Morgan, 2026-12-17): a login gate. The index fields are machine-extracted by the vendor ("DocAI") and one search stops at 500 results. Morgan and Piute: the recorder's own export (phase 2). |
| theCountyRecorder.com (Saul's Creek Engineering) | 6 (AZ) | Held | robots.txt 404; the disclaimer is informational use and liability only; the public search is free. The search takes a recording date range with no name, but two plain form posts for one Navajo day answered the site's "Unrecoverable Error" page (2026-12-17), so it was left there rather than send more; the page's own request would have to be traced in a browser. The "Index Book" pages are scanned images (OCR: out). Web Subscriptions and Corporate Services are the paid route. |
| Computer Arts Recorded Documents (`recording.<county>/`) | 2 (ID) | **Built**, 1 county (`computer_arts.py`) | ASP.NET MVC, no login, no CAPTCHA, no disclaimer or terms (a copyright footer), robots.txt 404. A GET with a recording date and no name lists every document of the day in one page (number, date, pages, submitter, type, description; no total beyond the rows; a name search stops at 1,000 rows, the cap assumed); each document's `Home/InstDetails/<number>` page gives its names by side (R grantor, E grantee) and the description, whose cited numbers ("#252042") load as instrument refs. A day costs one search plus one page per kept document (9 a day on average, at most 26 in 90 sampled days). Configured: Washington ID (checked 2026-12-17). Adams ID answers a search with no name with "No records were found" (dates filter only beside a name): no day search. Its instrument numbers are sequential and `InstDetails` answers by number with the type, date and names, so a number walk (about 1,500 a year) would cover it; not built. |
| mtcounty.com Document Search (`webx.mtcounty.com/bmsrdl.php?customer_id=<n>`) | 1 (MT) | **Built**, 1 county (`mtcounty_webx.py`) | PHP, no login, no CAPTCHA, no disclaimer or terms (a copyright footer), robots.txt 404. A GET with a recording date range and no name lists every document received in it in one page: number, document date, receipt date, type code, grantor and grantee names (one per line) and the legal description. Every search answer comes with HTTP 500: the page stops right after the results table (the footer never renders), so the adapter accepts a 500 only for a whole answer and still retries and raises any other. No count beyond the rows; a hidden cap answers an oversized range with "No records returned" (three months, 1,339 rows, answer in full; six months do not), far above a day (about 20). Each document's detail page gives book, page and "Reference from Other Document (to)", read only for types with a ref (releases, assignments, substitutions, modifications). Configured: Lincoln MT (customer 188, checked 2026-12-18). The host's root is a hosting default page and the survey lists no other county on it. |
| Missoula County Land Research (`gis.missoulacounty.us/Research/`) | 1 (MT) | **Built**, 1 county (`missoula_research.py`) | The county's own site; no login, click-through or CAPTCHA; an informational-use footer; robots.txt 404 (checked 2026-12-18). Its advanced document search calls a JSON API that, with a blank name and type, answers every document filed in a date range, at most 500, so one recording day is one GET: number, date, type code (136 named codes from the API's lookup), book/page, every grantor and grantee, county tax ids, a legal summary and the book/page of related documents. The tax ids go in the legal text: the statewide parcels are keyed by geocode. |
| Clatsop County Records (`records.clatsopcounty.gov`) | 1 (OR) | **Built**, 1 county (`clatsop_records.py`) | The county's own single-page app over a public GraphQL endpoint; no login, click-through or CAPTCHA; a disclaimer on accuracy and liability only; robots.txt 404 (checked 2026-12-18). The one query needs a name, matched anywhere in it, and stops at 250 rows, with an exclusive end date: a day is 36 searches (each letter and digit as the name) whose union is every party row, one per party with the type by name, the Direct or Indirect side, legal text, the original instrument it acts on (loaded as an instrument ref) and a consideration amount (loaded as the price or the principal by doc type). An answer at the cap refuses the day. |
| Greenwood County Document Search (`www.greenwoodsc.gov/docsearchrod/`) | 1 (SC) | **Built**, 1 county (`greenwood_docsearch.py`) | The county's own single-page app over one JSON endpoint; an Agree/Disagree accuracy disclaimer, no login or CAPTCHA; robots.txt disallows map and test folders, not `/docsearchrod/`. A blank-name search over one recorded day answers every deed, mortgage, plat and federal and state tax lien in pages of 300 with a total. The app asks the server whether the visitor's address is one of the county's (`isValidIP`); the adapter sends false, as for any public visitor, and never looks the address up. Deeds carry a consideration amount and tax liens their amount in the legal text. Judgments, lis pendens and mechanics liens are with the Clerk of Court. |
| SC Courts Case Records Search (`publicindex.sccourts.org`) | 46 (SC) | **Held** | Where SC counties index judgments, lis pendens, mechanics liens and claim and delivery. The site (behind a Varnish cache) answered 400 Bad Request to this project's declared user agent on 2026-12-18, robots.txt included; the agent is not changed to get past it. Owner question: ask the SC Judicial Branch about bulk or automated access. |
| Hardin County Clerk eSearch (`hccoky.org/eSearch/`) | 1 (KY) | **Held** | The record search redirects every page to `User/Login.aspx` (checked 2026-12-18): a login, which Phase 1 does not use. |
| Records US (`recordsus.myomnitech.com`) | 1 (Pike AL) | **Held** | Pike's index page sends the browser to `index2.php` with a shared account in the address (`un=pike&an=...&us=...`): a logged-in session under a common account, which Phase 1 does not use (checked 2026-12-18). |
| Walton County Clerk Official Record Search (`waltonclerkfl.gov/recordsearch`) | 1 (FL) | **Out** | robots.txt names AI agents (ClaudeBot, GPTBot, CCBot and others) to keep out; the search is a Kofile/Catalis page with a login. Not probed past robots.txt. |
| Minnesota eCRV public Custom Search (`ecrvsearch.revenue.mn.gov`) | 87 (MN, statewide) | **Built** | `mn.statewide.ecrv` (`src/equity/adapters/mn_ecrv.py`). No login, CAPTCHA or click-through; robots.txt 404; one disclaimer on the sales study. A form post by county and sale-date range returns every completed eCRV (buyer, seller, date, gross price). Ranges over the site's maximum are halved. No parcel id (that is one request per sale). |
| Alaska DNR Recorder's Office search (`dnr.alaska.gov/ssd/recoff/search`) | 30 (AK, statewide recording districts) | **Out** | robots.txt disallows `/ssd/recoff/search`, `/ssd/recoff/ucc/search` and `/ssd/recoff/sag/`. Not probed past robots.txt. |
| Ingenuity probate/land records (`ingprobate.com`, `altags.com`) | 49 (AL) | **Out** | The terms forbid automation ("Prohibited Conduct – Automation and Scraping: You agree not to use any automated system, including… bots, spiders, scrapers…") and the page loads a bot-detection script. |
| DuPage County Recorder Online Docs (`recorder.dupageco.org`) | 1 (IL) | **Out** | The search page carries an ASP.NET AJAX "NoBot" control (an anti-bot challenge and timer) and needs a name, address, PIN or document number (checked 2026-12-18). |
| DeKalb County Land Records Search (`lrs.dekalbrecorder.com`) | 1 (IL) | Held | An Angular app over an Azure API that runs on a JWT session from `api/Authentication` with a per-county "enforce login" setting (checked 2026-12-18): a guest session, outside phase 1. |
| Latah County Property Records Research (`latahcountyid.gov/auditor/audrecordsearch/`) | 1 (ID) | **Out** | Searches by name or instrument number only, and a result row has no recording date (document, book/page, party, party type, type, pages), so a day cannot be read (checked 2026-12-18). |
| American Land Records (`americanlandrecords.com`) | 13 rows (KY, TN) | **Out** | robots.txt disallows `/api/` and says Section XI of the Terms of Service forbids bots, scrapers and bulk copying of the records (checked 2026-12-18). |
| landweb.dll (IntraWeb), LandShark, landTract (MI) | 8 (MI) | Held / **Out** | `landweb.dll` (Chippewa, Lake, Lapeer, Mackinac, Newaygo, Otsego; robots.txt 404, or Lake's content-signal comments with no disallow) serves a script shell that opens a stateful IntraWeb session with `/landweb.dll/$/StartCheck`; that call answered 500 twice to plain requests (2026-12-17), so it was left there: tracing it needs a browser (held, owner's call). Arenac's LandShark is an account app (login page, a guest user name, billing): out. Livingston's landTract charges "$1.50" per search: out (paid). |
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
