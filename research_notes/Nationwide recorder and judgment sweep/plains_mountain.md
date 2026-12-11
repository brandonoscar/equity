# Recorder land-records and civil money-judgment sources: KS, NE, SD, ND, OK, CO, WY, MT, ID, UT, NV, NM, AZ

Checked 2026-12-10, from this container. Every live check used the honest user agent
`equity-records-research/1.0 (non-browser; public-records source survey)`. Earlier surveys used `Mozilla/5.0`, which is a
browser spoof; some results changed because of that (OSCN below). No logins with credentials, no CAPTCHAs, no payments,
no accounts, no records requests, emails or search-form submissions. Search pages were only loaded (GET), never submitted.
No real person's name or address is copied here.

Tags: **BUILDABLE** (free, no login, robots and terms allow automated fetching), **SEARCH-ONLY** (interactive search; says
what a scripted per-day search would need), **PAID** (price), **BLOCKED** (why), **NOT USEFUL**. [LIVE] = fetched by me on
2026-12-10. [SEARCH] = web-search result only. [PRIOR 12-07] = carried from `Court judgment survey/*.md` (2026-12-07) and
not re-checked. Settled items from the brief (Utah County recorder, Salt Lake/Davis/Weber, Maricopa and Pima recorders,
OKCountyRecords, Larimer sheriff sales, SD and ND court data, Maricopa unsold tax liens, Clark NV owner data) are listed
once for completeness and not re-researched.

## 1. Statewide systems: is there a free statewide land-records or judgment index in any of the 13 states?

### Takeaway
No. None of the 13 states has a free, loadable statewide recorder index or civil-judgment feed. Two items changed since
2026-12-07, both for the worse. Colorado's robots.txt now disallows `/dockets`, so the statewide hearing-calendar CSV is
BLOCKED. OSCN now serves a Cloudflare Turnstile challenge on every path, including robots.txt.

### Cited Findings
**Changes found on 2026-12-10**
- **Colorado docket calendar CSV is now BLOCKED (robots).** `www.coloradojudicial.gov/robots.txt` (`last-modified: Thu, 10 Dec 2026 01:32:08 GMT`) now has `Disallow: /dockets`, `Disallow: /index.php/dockets` and `Disallow: /sealed-case` under `User-agent: *`. That covers `/dockets/export`. The 2026-12-07 survey had found `/dockets` allowed and tagged `co.state.docket_calendar` BUILDABLE. [LIVE] — [robots.txt](https://www.coloradojudicial.gov/robots.txt)
  - Disclosure: I made **one** GET of the export (statewide county civil, today) *before* reading the new robots file. It returned HTTP 200, `text/csv`, 878 data rows. The file was deleted and nothing was loaded. — [export endpoint](https://www.coloradojudicial.gov/dockets/export)
  - `co.state.docket_calendar` is not in `config/` (grep found no `coloradojudicial` or `docket_calendar`), so nothing has to be switched off.
- **OSCN (Oklahoma) now challenges every request.** `https://www.oscn.net/robots.txt`, `/` and `/applications/oscn/start.asp` all returned an "OSCN Turnstile" page (Cloudflare Turnstile widget, HTTP 201) to the honest UA. [LIVE] — [oscn.net](https://www.oscn.net/robots.txt). Details in section 3.

**Statewide table** (court and recorder systems; carried rows say so)

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| KS | District Court Public Access Portal (now includes Johnson County, from 2024-11-05) | https://casesearch.kscourts.gov/ | civil, limited actions, judgments, documents | Johnson indexed to 1980 [SEARCH] | Search portal, account required [PRIOR 12-07] | Cloudflare-managed robots `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`, but the site returns "Attention Required! / Sorry, you have been blocked" (HTTP 403) [LIVE]. Rule 22 bars bulk [PRIOR 12-07] | free with account | BLOCKED (bot wall, login, Rule 22) | [Johnson go-live](https://kscourts.gov/eCourt/Centralized-Case-Management-System/Johnson-County-District-Court-go-live) [SEARCH] |
| KS | AG consumer-protection judgments | https://ag.ks.gov/divisions/public-protection/resources/consumer-judgments | final KCPA judgments by year (PDF) | by year | PDF list | not checked | free | SEARCH-ONLY [PRIOR, state_agency_lists.md] | AG cases only |
| NE | JUSTICE trial-court search | https://www.nebraska.gov/justicecc/ccname.cgi | statewide county and district cases, judgments | — | per-search | terms: no redistribution | $17/search; $1,000/month bulk plan | PAID [PRIOR 12-07] | |
| NE | Multi-court calendar | https://www.nebraska.gov/courts/calendar/index.cgi | hearing calendars | today and later | form | reCAPTCHA | free | BLOCKED [PRIOR 12-07] | |
| SD | UJS civil money-judgment query | https://ujsjudgmentquery.sd.gov/ | statewide judgment docket with debtor address | inactive from 2004 | login | — | $2,500/yr; XML history $3,000 | PAID (settled) | |
| ND | Court bulk data | bulkdata.ndcourts.gov | weekly civil + criminal CSV | early 1990s | SFTP | no resale, no solicitation | $4,200/yr | PAID (settled) | NDCRI free search is bot-challenged [PRIOR 12-07] |
| ND | NDRIN statewide recorder index | https://ndrinweb3.hplains.state.nd.us/ | recorded instruments, most ND counties | county-dependent | login | — | $30/month or $7/day | PAID [PRIOR, Recorder laws plains_mountain.md] | McKenzie, Mountrail, Williams left NDRIN |
| OK | OSCN | https://www.oscn.net/ | dockets for all 77 district courts | — | — | robots `Disallow: /`; Turnstile on every path; 2009 OK 78 bars bulk | free to view | BLOCKED | section 3 |
| OK | ODCR (KellPro) | https://www.odcr.com/ | county court dockets | — | — | Cloudflare block | subscription | BLOCKED [PRIOR 12-07] | |
| OK | OKCountyRecords.com | — | recorder indexes, most counties | — | — | robots disallows `/document/`, `Claude-User` | — | BLOCKED (settled) | |
| CO | Docket calendar CSV | https://www.coloradojudicial.gov/dockets/export | hearing calendar, all county and district courts | today and later | CSV | **robots now `Disallow: /dockets`** | free | **BLOCKED (robots, new 2026-12-10)** | was BUILDABLE on 12-07 |
| CO | Court records via vendors (cocourts.com) | https://www.cocourts.com/cocourts/ | case index | — | vendor | CJD 05-01 bars named bulk | per search | PAID [PRIOR 12-07] | |
| CO | SOS UCC (federal tax and statutory liens) | data.colorado.gov | liens | — | Socrata | — | free | loaded (`co.sos.ucc`) | |
| WY | Trial courts | https://www.wyocourts.gov/ | — | — | no remote access to district or circuit records; terminals only | robots returns "Access denied: Automated access detected" [PRIOR 12-07] | — | BLOCKED (does not exist online) | June 2026 RFI for a remote-access system under 2026 HB 93; set-up estimate $1.18M–$3.6M plus $957k–$1.4M/yr. [RFI](https://www.wyocourts.gov/app/uploads/2026/06/2026-WJB-01-Remote-Public-Access-RFI.pdf); [considerations memo](https://wyoleg.gov/InterimCommittee/2026/01-2026081012-03WJB-RemotePublicAccessConsiderations.pdf) [SEARCH] |
| MT | District Court portal (FullCourt) | https://dcportal.pubcourts.mt.gov/ | case index (party, case no.) | — | portal; page shows "Log In to Public Access Portal"; "DATA IN THE PUBLIC PORTAL IS REFRESHED EVERY 24 HOURS" | robots.txt 404 (WebFetch). curl fails TLS (server omits the intermediate certificate) | free | BLOCKED (login, unverified) | [WebFetch of portal](https://dcportal.pubcourts.mt.gov/) [LIVE] |
| ID | iCourt | https://icourt.idaho.gov/ | statewide Odyssey cases | — | — | Cloudflare "Just a moment" even on robots.txt [LIVE]; ICAR 32 bars bulk [PRIOR 12-07] | free | BLOCKED | |
| UT | XChange | https://www.utcourts.gov/xchange/ | statewide case index | — | login | — | $25 setup + $40/month | PAID [PRIOR 12-07] | calendars robots-disallowed |
| NV | AOC / statewide | nvcourts.gov | — | — | — | Cloudflare challenge | — | BLOCKED [PRIOR 12-07] | no statewide trial index |
| NM | Case Lookup / re:SearchNM | caselookup.nmcourts.gov | statewide | — | — | terms ban multi-record download; Supreme Court orders bar bulk | — | BLOCKED [PRIOR 12-07] | |
| AZ | Public Access to Court Information | https://apps.azcourts.gov/publicaccess/ | 177 of 184 courts | — | form | CAPTCHA | free | BLOCKED [PRIOR 12-07] | |
| AZ | eAccess (Superior Court) | https://azcourts.gov/eaccess/ | civil filed on or after 2010-07-01 | 2010– | account | — | $10/doc or $80/$200/$360 per month | PAID [PRIOR 12-07] | [eAccess](https://azcourts.gov/eaccess/) [SEARCH] |

### Inferences
- These states are now **less** loadable than on 2026-12-07. The one forward-looking statewide court feed (Colorado) went
  behind robots the same week, apparently on purpose. The robots file was edited at 01:32 GMT on 2026-12-10 and also adds
  `/sealed-case`.
- The CO change also means the earlier note's open policy question about CJD 05-01 §4.30 is moot. The court has now said no
  through robots.txt.
- WY, MT, ID, NM and KS have no free statewide trial-court route at all. Judgment data there is PAID (SD, ND, UT, NE),
  vendor-only (CO, AZ) or does not exist remotely (WY).

### Gaps
- I did not re-check NE JUSTICE, SD, ND NDCRI, UT XChange, NM or AZ Public Access today. They are carried from 2026-12-07.
- Whether WY 2026 HB 93 passed, and any go-live date, is not confirmed.
- Montana: whether the portal allows anonymous search without the "Log In" step could not be checked, because curl cannot
  validate the server's incomplete TLS chain. I did not disable verification.

## 2. Most populous counties: recorder and clerk land records, and county court data

### Takeaway
Only one new county recorder source qualifies as BUILDABLE: **Sarpy County NE "Daily Filings"**. It is a free date-range
list of every recorded document, with no robots file, no login, no CAPTCHA and no automation clause. It works through an
ASP.NET form postback, and its output is described in the county's how-to PDF; I did not see it live. Every other big
county is BLOCKED (robots `Disallow: /`, CAPTCHA, terms, login) or PAID. Ada County ID's daily court calendar is the one new
BUILDABLE court-side item, and it covers hearings only.

### Cited Findings
**Per-county table** (all [LIVE] 2026-12-10 unless tagged)

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| KS | Johnson County Register of Deeds | https://www.jocogov.org/department/register-deeds | land-records index | 1920– | subscriber search; free public terminal in office | — | $175/month or $500/quarter | PAID [SEARCH] | Moving to "Enterprise Records Management", go-live expected fall 2026. [fees](https://www.jocogov.org/department/treasury-taxation-and-vehicles/register-deeds/recording-fees); [library](https://www.jocogov.org/department/treasury-taxation-and-vehicles/register-deeds/johnson-county-register-deeds-document-library) |
| KS | Sedgwick County Register of Deeds (Fidlar Laredo Anywhere) | https://www.sedgwickcounty.org/register-of-deeds/online-land-record-search/laredo/ | land records | index from 1969-01-01 | registration form with K.S.A. 45-230 acknowledgment; remote access paid since the 2025-02-03 system change | — | Laredo subscription, 2-month minimum | PAID [SEARCH] | [news release](https://www.sedgwick.gov/communications/news-releases/register-of-deeds-upgrades-land-records-system-feb-3-2025/); [registration](https://roddocs.sedgwickcounty.org/RODSearch/PublicUserRegistration.aspx) |
| KS | Shawnee sheriff sales (CivilView) | salesweb.civilview.com countyId=56 | foreclosure sale judgments | current | HTML | no robots | free | BUILDABLE (loaded, `ks.shawnee.sheriff_sales`) | |
| NE | Douglas County (Omaha) Register of Deeds, LandmarkWeb | https://landmarkweb.douglascounty-ne.gov/LandmarkWeb/ | deeds, mortgages | 1854– (books); post-1989 additions online [SEARCH] | Redirects to `/Account/LogOn` (username + password). Disclaimer: "Data is available only by permission of the Douglas County Assessor/Register of Deeds." | robots 404 | — | BLOCKED (login) | |
| NE | **Sarpy County Register of Deeds, RODLookup "Daily Filings"** | https://apps.sarpy.gov/RODLookup/ | every document received: instrument no., grantor, grantee, legal, remarks, type (PDF: "Deeds, DOTs (deeds of trust) DORs (deeds of reconveyance)"; the page also links "How to Search for NOD"), free image | date search (range not stated); index books 1857–1990 also online | ASP.NET page: "Continue" past the disclaimer, then a Beginning/Ending Date "Daily Filings" search. Per the how-to PDF: "This will bring up the list of documents from that date that were received and accepted into our system." | `apps.sarpy.gov/robots.txt` 404 (none). Disclaimer covers accuracy and liability only; no automation, bulk or commercial clause. | free | **BUILDABLE (postback; output not seen live)** | [how-to PDF](https://apps.sarpy.gov/RODLookup/HowToSearchDeeds.pdf). Sarpy is Nebraska's third-largest county, in the Omaha suburbs [background, not checked]. |
| NE | Lancaster County (Lincoln) Register of Deeds | https://www.lancaster.ne.gov/154/Register-of-Deeds | — | — | county site returned HTTP 403 to this UA | — | — | not verified | Not in the Nebraska Deeds Online county list |
| NE | Nebraska Deeds Online (MIPS), 61 counties | https://www.nebraskadeedsonline.us/ | index: instrument, date, type, grantor, grantee, legal; images if scanned | county-dependent; "Records last updated on 12/09/2026" | Search by grantor/grantee name or by legal (Sec-Twn-Rng, town, subdivision, block, lot). **No date or document-type search** on the form. | robots 404; no CAPTCHA; no login for the index. Home page: "Our site allows all users to view the document's general information online for free." | index free; images paid | SEARCH-ONLY | A scripted sweep would have to enumerate every section/township/range per county. Counties include Hall, Platte, Madison, Dakota, Cass, Buffalo, Scotts Bluff, Saunders and 53 more. |
| SD | Minnehaha County (Sioux Falls) Register of Deeds | https://www.minnehahacounty.gov/dept/rd/rd.php | — | — | no online index found; records "available for review by the public on-site" | — | — | NOT USEFUL (not online) [SEARCH] | |
| ND | Cass, Burleigh and others | NDRIN | — | — | login | — | $30/month | PAID [PRIOR] | |
| OK | Oklahoma County Clerk (okcc.online) | https://okcc.online/ | real estate and UCC: search by instrument no., grantor/grantee, document type, **recorded date** [SEARCH] | — | HTML app | `robots.txt`: `User-agent: * / Disallow: /` | free | BLOCKED (robots) | [county page](https://oklahomacounty.org/Offices/County-Clerk) [SEARCH] |
| OK | Tulsa County Clerk (Harris AcclaimWeb) | https://acclaim.tulsacounty.org/AcclaimWeb/ | land records | — | `Search/SearchTypeRecordDate` redirects to `Account/Login`; reCAPTCHA script loaded | robots 404 | registration/pay [SEARCH] | BLOCKED (login) | |
| OK | Oklahoma County assessor deed filings | AGOL | deed filings per parcel per year | 2017–2025 | ArcGIS | — | free | loaded (`ok.oklahoma.deed_filings`) | |
| CO | Denver Clerk & Recorder (GovOS CountyFusion) | https://countyfusion3.govos.com/countyweb/loginDisplay.action?countyname=Denver | recorded documents | "all records ... digitized" [SEARCH] | guest login form | `countyfusion3.govos.com/robots.txt`: `User-agent: * / Disallow: /` | free search; $1/doc + $0.25/page copies [SEARCH] | BLOCKED (robots) | [find records](https://www.denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Denver-Clerk-and-Recorder/Recording-Division/find-records) |
| CO | El Paso County Clerk & Recorder (Harris Aumentum) | https://publicrecordsearch.elpasoco.com/ | real estate, marriage | — | login form plus "acknowledge the disclaimer" | `robots.txt`: `User-agent: * / Disallow: /` | search free; remote-access subscription; index $1,000/month [PRIOR] | BLOCKED (robots) / PAID | |
| CO | Jefferson County Clerk & Recorder (Harris Aumentum) | https://landrecords.co.jefferson.co.us/ | real estate | — | login; "For subscription information please call" | `robots.txt`: `User-agent: * / Disallow: /` | daily index + images $1,000/month; archive $500/month [PRIOR] | BLOCKED (robots) / PAID | |
| CO | Arapahoe County (CountyFusion) | countyfusion8.kofiletech.us (third-party link [SEARCH]) | real estate | — | — | `countyfusion8.kofiletech.us/robots.txt`: `User-agent: * / Disallow: /`; `arapahoeco.gov` returned 403 to this UA | — | BLOCKED (robots) | link unverified on a county page |
| CO | Boulder County (GovOS publicsearch.us) | https://boulder.co.publicsearch.us/ | recorded documents | — | — | Cloudflare-managed robots `Allow: /` with `Content-Signal: search=yes,ai-train=no,use=reference`, but the home page returns "Sorry, you have been blocked" | — | BLOCKED (bot wall) | |
| CO | Larimer County "Easy Access" | larimer.gov/clerk/recording/easy-access | index by name, legal, doc type, reception no.; anonymous users get "only ... data, without the capacity to view or print images" | 1939– (conflicting: 1971–) [SEARCH] | — | `larimer.gov` returned 403 to this UA; search host and robots not found | free | not verified | [Easy Access](https://www.larimer.gov/clerk/recording/easy-access) [SEARCH] |
| CO | Douglas, Larimer sheriff sales | dcsheriff.net; CivilView 48 | foreclosure judgments | current | PDF / HTML | crawl-delay 30 / none | free | BUILDABLE (loaded) | |
| WY | Laramie County Clerk (ArcaSearch) | https://www.arcasearch.com/ | recorded documents | — | — | `arcasearch.com/robots.txt` `User-agent: *` has `Disallow: /search` and `Disallow: /account/` | third-party says paid subscription [SEARCH] | BLOCKED (robots) | [county guide](https://www.laramiecountywy.gov/files/sharedassets/public/v/1/commissioners/documents/arcasearch-guide.pdf) [SEARCH] |
| MT | **Yellowstone County (Billings) Clerk & Recorder, Tyler EagleWeb** | https://crdocs.yellowstonecountymt.gov/recorder/web/ | recorded documents. Doc types include DEED OF TRUST, LIEN/FEDERAL TAX (+ RELEASE, WITHDRAWAL), LIEN/GENERAL, LIEN/CONSTRUCTION, LIEN/RELEASE, LIS PENDENS (+ RELEASE), ASSIGNMENT OF RENTS, ATTACHMENT RELEASES | — | Guest entry (`loginPOST.jsp?guest=true`, no credentials), then `eagleweb/docSearch.jsp` with `RecordingDateIDStart`/`RecordingDateIDEnd` and document-type fields | robots 404. Disclaimer: "Searching the index is free." Also: "Preset site system monitoring will automatically alert and block access to the site when the system experiences excessive access usage rates ... unrestricted use will only be permitted to those IP addresses that can demonstrate by way of testing and confirmation that the use in question is legitimate." | index free; images $2 first page + $0.25/page, or $100/yr | **SEARCH-ONLY** | A per-day pull needs: guest session cookie, one date-range search per day per doc-type set, result paging, and a low rate (or county IP approval for anything heavier). |
| MT | Lewis & Clark County (Helena), Tyler EagleWeb | https://eagle-web.lccountymt.gov/recorder/web/ | recorded documents | — | disclaimer, then search | robots 404; no CAPTCHA seen | — | SEARCH-ONLY (not profiled) | same platform as Yellowstone |
| ID | Ada County (Boise) Recorder, Tyler Self-Service | https://adacountyid-web.tylerhost.net/web/user/disclaimer | document number, parties [SEARCH] | — | disclaimer page carries `g-recaptcha` | robots 404 | free index; copies in office [SEARCH] | BLOCKED (CAPTCHA) | [Ada property records](https://adacounty.id.gov/clerk/property-records/) |
| ID | **Ada County Court Calendar** | https://apps.adacounty.id.gov/courtcalendarsearch | today's hearings for Ada courts: time, room, case no., description/defendant, type, judge, case type. Today's page held CR and CV cases (CV01-26 most common) with hearing types including "Eviction", "Judgment" and "Default Hearing". | today only ("Daily Court Calendar for 12-10-2026 last updated at 09:10 AM") | plain GET, HTML table, no login, no CAPTCHA | Cloudflare-managed robots: `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`, with AI crawlers disallowed | free | **BUILDABLE (calendar, one snapshot a day)** | Hearings only. No amounts or addresses. |
| ID | Kootenai County Recorder (Harris Aumentum) | https://recorder.kcgov.us/RealEstate/SearchEntry.aspx | recorded documents "available for viewing free of charge" [SEARCH] | 1881– [SEARCH] | login/browser-test page | `robots.txt`: `User-agent: * / Disallow: /` | free view | BLOCKED (robots) | [recorder page](https://kcgov.us/343/Recorder) |
| ID | Canyon sheriff sales | CivilView 68 | foreclosure judgments | current | HTML | none | free | BUILDABLE (loaded) | |
| UT | Utah County recorder | utahcounty.gov LandRecords | full daily index | 1979– | GET | allow all | free | BUILDABLE (settled, being loaded) | |
| UT | Salt Lake, Davis, Weber | — | — | — | — | — | subscriptions | PAID (settled) | |
| UT | Washington County (St. George) Recorder, Medici Land Governance | https://search.washington.utah.gov.mediciland.com/ | records, parcels, parties; the bundle also names `/api/court-documents` | — | React app with a JSON API (`/api/parcels`, `/api/party/entities`, `/api/legacy/properties`). Auth0 login ("Not authorized. Redirecting to login...") for documents; subscription checkout endpoints. | `robots.txt`: `User-agent: * / Disallow:` (allows all) | subscription for documents | SEARCH-ONLY (anonymous scope unverified) | I read the JS bundle only and called no API. [recorder page](https://www.washco.utah.gov/recorder) |
| UT | Sevier County, Tyler EagleWeb | https://qdocs.sevier.utah.gov/recorder/web/ | recorded documents | — | guest entry | robots 404 | — | SEARCH-ONLY (not profiled) | small county |
| NV | Clark County (Las Vegas) Recorder, Harris AcclaimWeb | https://recorderecomm.clarkcountynv.gov/AcclaimWeb/ | index summaries; search by name, parcel, instrument, doc type, book/page, **record date**, consideration, legal | indexing lags 1–3 days [SEARCH] | Every search page loads Google reCAPTCHA (invisible, `grecaptcha.execute()` on submit, hidden `captcha` field) | robots 404 | search free; copies $1/page + $4 certify + 2% + $1.25 [SEARCH] | BLOCKED (CAPTCHA) | [FAQ](https://www.clarkcountynv.gov/government/elected_officials/county_recorder/faqs.php) |
| NV | Washoe County (Reno) Recorder, Tyler Self-Service | https://icris.washoecounty.us/ssrecorder/user/disclaimer | real estate | index 1991-11–; images 1999-08-16– [SEARCH] | disclaimer acceptance; name + date search only | robots 404. Terms: "Users agree not to: Access or attempt to access the system using automated tools, bots, or scraping technology." and "Bulk downloads, systematic copying, or large-scale commercial use require prior approval and a separate licensing agreement." | free search; bulk licensed | BLOCKED (terms) | [online search FAQ](https://www.washoecounty.gov/recorder/faq/general/online_search.php) |
| NV | Washoe Second Judicial District Court "Case Inquiry" | https://www.washoecourts.com/ | caption, docket, upcoming events (civil over $15,000) | — | search | robots 404 | free; documents via paid eFlex subscription | SEARCH-ONLY [SEARCH] | New case management system from 2026-05-01. [FAQ](https://www.washoecourts.com/Main/CourtFAQs) |
| NV | Clark sheriff civil sales (yearly pages) | clarkcountynv.gov sheriff_s_sales | sale date, case no., address, APN (no names, no amounts) | 2013– | HTML | `Allow: /` | free | BUILDABLE [PRIOR 12-07; not in config] | join on APN |
| NV | Las Vegas Justice Court, Eighth JD | lvjcpa / cvpublicaccess.clarkcountynv.gov | civil records | — | search | — | free | SEARCH-ONLY [PRIOR 12-07] | |
| NM | Bernalillo County (Albuquerque) Clerk, Tyler Self-Service | https://eagleweb.bernco.gov/recorder/web → https://bernalillocountynm-web.tylerhost.net/web/user/disclaimer | recorded documents | — | disclaimer page carries reCAPTCHA (several markers) | `eagleweb.bernco.gov/robots.txt` redirects to the disclaimer | — | BLOCKED (CAPTCHA) | |
| AZ | Pinal County Recorder (Harris AcclaimWeb) | https://acclaim.pinalcountyaz.gov/AcclaimWeb/ | search by party, fee number, doc types, **single-day record date** [SEARCH] | — | `Search/SearchTypeRecordDate` returned HTTP 403 "Just a moment..." (Cloudflare) | robots 404 | — | BLOCKED (bot challenge) | |
| AZ | Yavapai County Recorder | https://www.yavapaiaz.gov/Mapping-and-Properties/Recorders-Office/Documents-Search | name, reception no., date range [SEARCH] | — | `yavapaiaz.gov` returned HTTP 403 to this UA | — | — | not verified | |
| AZ | Pima Consolidated Justice Court case search | https://www.jp.pima.gov/CaseSearch/ | civil (justice-court limit), traffic, criminal; search by name, case or citation number | — | form carries `g-recaptcha` | robots 404 | free | BLOCKED (CAPTCHA) | Page cites Ariz. Sup. Ct. Rule 123 |
| AZ | Pima Superior Court clerk (ECR) | https://eclerk.cosc.pima.gov/ECRPublic/About.aspx | case documents for parties | — | driver's-licence validation or account | — | — | BLOCKED (login) [SEARCH] | |
| AZ | Maricopa Justice Courts monthly bulk | justicecourts.maricopa.gov | new filings, terminations, pending cases | monthly | file + Data Dissemination Agreement + liability insurance | Rule 123 | $33/month | PAID [PRIOR 12-07] | |
| AZ | Maricopa sheriff CivilView | salesweb.civilview.com countyId=47 | sheriff sales | current | HTML | none | free | BUILDABLE (empty on 12-07) [PRIOR; not in config] | |

### Inferences
- Every large-county recorder in the region that offers a recording-date search (Oklahoma County, Clark, Pinal, Tulsa,
  Denver, El Paso, Jefferson, Kootenai) closes it with robots, a CAPTCHA, a bot wall or a login. Sarpy NE is the exception.
- Sarpy is the best new lead: free, no robots file, no automation clause, a per-day list of every instrument with grantor,
  grantee, type and a free image. Its document types include DOT and DOR (reconveyance), which give mortgage open/close events, and
  probably NOD (notice of default, inferred from the page's "How to Search for NOD" link). A scripted per-day pull needs: GET the page for `__VIEWSTATE`, POST "Continue",
  then POST the Daily Filings range for one day. Before building, the owner should decide whether an ASP.NET search
  postback counts as automated *fetching* (like the Utah County GET) or as a form submission.
- Ada's daily calendar adds Idaho's most populous county [background] as a hearing-level lead source ("Judgment", "Default Hearing",
  "Eviction" rows). It is the same class of data as the now-blocked Colorado CSV, but only one day at a time.
- Nebraska and Montana are "D" states: judgments are docketed in the district court, not recorded. Recorder sources there
  give mortgages, releases, federal tax liens, construction liens and lis pendens, but few judgment liens. In "R" states
  (AZ, CO, NV, NM, OK, UT, WY, ID) the blocked recorder indexes are where judgment liens would be.

### Gaps
- Sarpy Daily Filings output was **not observed**. I did not submit the form; the columns come from the county's how-to
  PDF. The page's date default of `3/11/2026` and the full document-type code list were not decoded.
- Larimer CO, Yavapai AZ and Lancaster NE returned HTTP 403 to the honest UA on their county sites, so their portals
  could not be checked.
- Not checked for lack of budget: Wyandotte and Shawnee KS ROD; Pennington SD; Natrona WY; Gallatin and Missoula MT;
  Canyon ID; Doña Ana, Sandoval and Santa Fe NM; Mohave, Yuma and Coconino AZ; Cleveland OK; Adams CO; Cache UT.
- Ada calendar: whether past or future dates can be requested by GET was not tested. The meaning of
  `Content-Signal: use=reference` (a Cloudflare-managed line) for a private records graph is an owner question.

## 3. OSCN in particular (robots, terms on automated access, daily filing lists, judgment data)

### Takeaway
OSCN is closed to automated loading on three grounds. Its robots.txt disallows the whole site except `/rss/` and
`/recaptcha/`. Since this week it serves a Cloudflare Turnstile challenge on every path to an honest client. And the 2009
OK 78 order bars bulk distribution of OSCN and ODCR case data. No trial-court RSS, daily filing list or judgment export is
reachable.

### Cited Findings
- 2026-12-10 [LIVE], honest UA: `https://www.oscn.net/robots.txt`, `https://www.oscn.net/` and
  `https://www.oscn.net/applications/oscn/start.asp?viewType=COURTS` each returned HTTP 201 with an "OSCN Turnstile" page.
  The page loads `challenges.cloudflare.com/turnstile/v0/api.js` and a form that POSTs the original path back with a
  `cf-turnstile` widget. Not solved. — [oscn.net](https://www.oscn.net/)
- robots.txt content, read through WebFetch on 2026-12-10: `User-agent: *` / `Disallow: /` / `Allow: /rss/` /
  `Allow: /recaptcha/`. Named exceptions: `Browsershots` and `dtSearchSpider` (no disallow), `facebookexternalhit`
  (`Allow: /notices`) and `Elastic-Crawler` 7.15.1 (empty Disallow). The 2026-12-07 curl read (with a `Mozilla/5.0` UA) shows
  the same `*` rules, and `/rss/` carried only appellate-opinion feeds. — [robots.txt](https://www.oscn.net/robots.txt);
  [PRIOR 12-07, south_central.md]
- Court order: *In re Public Access to Electronic Case Information*, 2009 OK 78 (SCAD-2009-92). As reported, it defines bulk
  distribution as distributing all or a significant subset of electronic case information from OSCN or ODCR, and says it
  "is not allowed". [PRIOR 12-07] — [Justia](https://law.justia.com/cases/oklahoma/supreme-court/2009/457676.html);
  [FOI Oklahoma](https://foioklahoma.org/blog/2009/10/19/oklahoma-supreme-court-bars-bulk-distribution-of-electronic-case-information)
- No OSCN terms-of-use page addressing automation turned up in search, and the site itself cannot be read past Turnstile.
  [SEARCH]
- Civic-tech reuse: Open Justice Oklahoma's `ojodb` R package queries an OJO database (credentials needed). `ojo_civ_cases`
  uses civil case types CS, SC and CJ. OJO says OSCN data is "available ... in near-real time". —
  [ojodb](https://github.com/openjusticeok/ojodb); [ojo_civ_cases](https://rdrr.io/github/openjusticeok/ojodb/man/ojo_civ_cases.html);
  [OJO](https://openjustice.okpolicy.org/) [SEARCH]
- A secondary report puts Oklahoma debt-collection filings at 340,998 cases in 2018–2022. —
  [Oklahoma Watch](https://oklahomawatch.org/2023/10/02/minority-oklahomans-disproportionately-sued-over-debt/) [SEARCH]

### Inferences
- The Turnstile change probably explains why the 12-07 survey could read robots.txt and today's honest-UA request could
  not. Either way the answer is the same: robots forbids everything but `/rss/`, so daily filing lists and judgment dockets
  are off limits whether or not they exist.
- Oklahoma money judgments remain reachable only indirectly: sheriff sales (`ok.okcounties.sheriff_sales`,
  `ok.bryan.sheriff_sales`, loaded) and the OTC top-100 delinquencies (loaded). OK is an "R" state (12 O.S. 706), so the
  lien index is the county clerk's. Those are OKCountyRecords (blocked), okcc.online (robots `Disallow: /`) and Tulsa
  AcclaimWeb (login).

### Gaps
- My web-search budget ran out before two planned queries: whether OSCN exposes per-county "daily filings" or
  filed-date docket reports, and the 2009 OK 78 order text (to quote it directly rather than through FOI Oklahoma). Both
  would only add detail; robots already decides the question.
- Whether OJO would share data under an agreement, and whether that conflicts with 2009 OK 78, is an owner question. No
  contact was made.

## 4. Republished or civic-tech datasets with money judgments for these states

### Takeaway
None found. What exists is aggregate (eviction dashboards), behind credentials (OJO), paid (Maricopa Justice Courts) or
code-only scrapers. No free, named, case-level money-judgment dataset was found for any of the 13 states.

### Cited Findings
- Open Justice Oklahoma: database access through `ojodb` with credentials; no public file download found. [SEARCH] — [ojodb](https://github.com/openjusticeok/ojodb)
- `darrenjaworski/oscn-scraper` holds scanned docket TIFFs only; `OK-Data-Exchange/oscn_scraper` is code only. [PRIOR, github_and_data_repos.md]
- Colorado: the Judicial Branch eviction page is a statistics dashboard (FED filings), not case records. [SEARCH] — [CO eviction filings](https://www.coloradojudicial.gov/eviction-filings)
- Arizona: statewide eviction counts are dashboards. Case-level data is the Maricopa Justice Courts monthly file ($33/month with a Data Dissemination Agreement). [SEARCH] — [Maricopa JC bulk form](https://justicecourts.maricopa.gov/media/ttigz4w1/bulk-data-request.pdf)
- Eviction Lab's tracking-resource list (October 2025) names Utah and Nevada among states with no tracking resource found. [SEARCH] — [Eviction Lab](https://evictionlab.org/eviction-tracking/acknowledgements/)
- Debt Collection Lab: ND state download is de-identified. ProPublica debt-collection data sits behind a terms gate. [PRIOR] — [ProPublica](https://www.propublica.org/datastore/dataset/debt-collection-datasets)
- Already loaded and relevant: `az.tucson.code_liens` (Pima recorder code liens), `az.maricopa.unsold_tax_liens`, `ne.dor.delinquent_taxpayers`, `sd.dor.top_delinquent_business`, `ok.otc.top100_delinquencies` (from `config/`).

### Inferences
- In this region, republished data will not stand in for court feeds. Any statewide judgment data will be bought (SD
  $2,500/yr, ND $4,200/yr, UT $40/month, NE $1,000/month) or will come from recorder indexes in "R" states, which are
  mostly blocked.

### Gaps
- No search was run for Kansas, Nebraska, Idaho or Montana eviction or debt-case datasets specifically.

## 5. Vendor platforms serving the long tail, and their access rules

### Takeaway
Every vendor platform seen in this region is closed to automated loading at the platform level except two. **Tyler
EagleWeb** (the legacy JSP version) has no robots file and offers a guest date-range search. **MIPS Nebraska Deeds Online**
is free with no robots file, but has no date search. GovOS/Kofile CountyFusion, Harris Aumentum, Tyler iDocMarket and
ArcaSearch disallow crawling in robots.txt. Harris AcclaimWeb and Tyler Self-Service rely on reCAPTCHA, Cloudflare, logins
or terms.

### Cited Findings (all [LIVE] 2026-12-10 unless tagged)

| Platform | Counties seen in this region | Robots | Gate | Tag |
|---|---|---|---|---|
| GovOS / Kofile **CountyFusion** | Denver CO (`countyfusion3.govos.com`), Arapahoe CO (`countyfusion8.kofiletech.us`) | `User-agent: * / Disallow: /` on `countyfusion3.govos.com`, `countyfusion3.kofiletech.us`, `countyfusion8.kofiletech.us` | guest login | BLOCKED (robots) |
| GovOS **publicsearch.us** | Boulder CO | Cloudflare-managed `Allow: /` + `use=reference` | Cloudflare "Sorry, you have been blocked" | BLOCKED |
| Harris **Aumentum Recorder** (`RealEstate/SearchEntry.aspx`) | Jefferson CO, El Paso CO, Kootenai ID | `User-agent: * / Disallow: /` on all three | login / disclaimer / subscription | BLOCKED (robots) |
| Harris **AcclaimWeb** | Clark NV, Pinal AZ, Tulsa OK | 404 on all three | Clark: invisible reCAPTCHA on submit; Pinal: Cloudflare challenge; Tulsa: login | BLOCKED |
| Tyler **Self-Service** (`/web/user/disclaimer`, often `*.tylerhost.net`) | Bernalillo NM, Ada ID, Washoe NV | 404 / redirect | Bernalillo, Ada: reCAPTCHA. Washoe: terms ban "automated tools, bots, or scraping technology" | BLOCKED |
| Tyler **EagleWeb** (legacy, `/recorder/web/`, `/recorder/eagleweb/docSearch.jsp`) | Yellowstone MT, Lewis & Clark MT, Sevier UT | 404 on all three | Disclaimer plus guest entry. Yellowstone: free index, automatic blocking on "excessive access usage rates" | SEARCH-ONLY |
| Tyler **iDocMarket** | counties in CO, KS, MT, WY and "Dakota" (state names matched on its home page; North or South not resolved) | `User-agent: * / Disallow: /` | sign-in (Tyler Identity) | BLOCKED (robots, login) |
| Pioneer **LandmarkWeb** | Douglas NE | 404 | `/Account/LogOn` | BLOCKED (login) |
| MIPS **Nebraska Deeds Online** | 61 NE counties | 404 | none for the index; name/legal search only | SEARCH-ONLY |
| Fidlar **Laredo / Tapestry / AVA** | Sedgwick KS (Laredo), Buffalo NE (Laredo) [SEARCH] | `ava.fidlar.com` and `tapestry.fidlar.com` 404 | Laredo subscription; Tapestry pay-per-search | PAID |
| **ArcaSearch** | Laramie WY | `Disallow: /search`, `/account/` | — | BLOCKED (robots) |
| **Medici Land Governance** | Washington UT | `Disallow:` (allows all) | Auth0 login for documents; subscriptions | SEARCH-ONLY |
| KellPro **OKCountyRecords** | most OK counties | `Disallow: /document/`; `Claude-User` disallowed | Cloudflare block | BLOCKED (settled) |
| **NDRIN** | most ND counties | — | login | PAID $30/month [PRIOR] |
| **CivilView** sheriff sales | Shawnee KS, Larimer CO, Canyon ID, Maricopa AZ | 404 | none | BUILDABLE (mostly loaded) |

### Inferences
- The only vendor family worth a pilot is **Tyler EagleWeb legacy**. Each instance would need its own terms check: the
  Yellowstone text allows free index searching but auto-blocks heavy use and reserves "unrestricted use" for approved IPs. A
  light per-day pull (one date, a handful of lien, lis-pendens and deed-of-trust document types, paged) would stay well
  inside that. The guest entry needs no credentials, but the owner should confirm that a guest session is not a "login"
  under the project's rule.
- CountyFusion, Aumentum and iDocMarket disallow robots across the whole platform, so every county on them is out. That
  rules out most of Colorado's Front Range and much of the Mountain West's long tail.

### Gaps
- No Fidlar AVA instance was found for these states, and the vendor-to-county mapping for KS, SD, WY, NM and AZ rural
  counties is incomplete.
- Per-instance EagleWeb terms were read only for Yellowstone. Lewis & Clark and Sevier disclaimers were seen but not read in
  full.

## 6. Ranked BUILDABLE sources (and the best SEARCH-ONLY candidates)

### Takeaway
This sweep found two new BUILDABLE sources, Sarpy NE Daily Filings and the Ada ID court calendar, and lost one
(Colorado's statewide docket CSV, now robots-blocked). Two earlier BUILDABLE sale feeds are still unloaded. The best
SEARCH-ONLY candidates are on Tyler EagleWeb.

### Cited Findings
**BUILDABLE, ranked by value to "does this debtor own reachable property with equity behind our lien?"**
1. **Sarpy County NE Register of Deeds "Daily Filings"**: every recorded instrument per day (grantor, grantee, type, legal,
   remarks, free image). Adds deeds, deeds of trust and reconveyances (and probably notices of default) for a county of roughly 200k people [population: background, not checked]. Postback
   fetch; output to verify first. — [RODLookup](https://apps.sarpy.gov/RODLookup/); [how-to PDF](https://apps.sarpy.gov/RODLookup/HowToSearchDeeds.pdf)
   ```yaml
   - state: NE
     source_id: ne.sarpy.rod_daily_filings
     url: https://apps.sarpy.gov/RODLookup/
     format: html (ASP.NET WebForms postback)
     fields: [status_DPI, instrument_number, grantor, grantee, legal, remarks, doc_type, image_link]
     robots: none (404)
     terms: disclaimer of accuracy and liability only; no automation clause
     how_to_fetch: GET page (viewstate) -> POST ctl00$Button1=Continue -> POST Daily Filings begin=end=<date>; ~1 req/s
     verify_first: output columns, document-type codes, how far back the date search reaches
     checked_on: 2026-12-10
   ```
2. **Ada County ID Court Calendar**: today's hearings across Ada courts (civil and criminal) with case type and hearing
   type. Pre-judgment and judgment-hearing leads for Ada County (Boise), Idaho's most populous county [background]. — [calendar](https://apps.adacounty.id.gov/courtcalendarsearch)
   ```yaml
   - state: ID
     source_id: id.ada.court_calendar
     url: https://apps.adacounty.id.gov/courtcalendarsearch
     format: html table (one GET per day; today only)
     fields: [time, room, case_number, description_or_defendant, hearing_type, judge, case_type]
     filter: case numbers CV*; hearing types like Judgment, Default Hearing, Eviction
     robots: "User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /"
     checked_on: 2026-12-10
   ```
3. **Clark County NV sheriff civil sales** (yearly pages 2013–2026; case no., APN, address, status; no names). BUILDABLE on
   2026-12-07, not in `config/`. [PRIOR] — [2026 sales](https://www.clarkcountynv.gov/government/departments/sheriff_civil/sheriff_s_sales/2026-sales)
4. **Maricopa AZ sheriff sales (CivilView countyId=47)**: same fetcher as the loaded CivilView feeds; empty on 12-07. [PRIOR] — [CivilView](https://salesweb.civilview.com/Sales/SalesSearch?countyId=47)
5. Already loaded or settled, still valid: Utah County recorder index; CivilView Shawnee KS, Larimer CO, Canyon ID; Douglas
   CO sheriff PDFs; Oklahoma County deed filings.
- **Demoted:** `co.state.docket_calendar` is BLOCKED (robots `Disallow: /dockets`, 2026-12-10). — [robots.txt](https://www.coloradojudicial.gov/robots.txt)

**Best SEARCH-ONLY candidates (owner decision needed before any build)**
1. Yellowstone MT EagleWeb: guest session plus a daily `RecordingDateIDStart`/`End` search over lien, lis pendens, deed of
   trust and release types; low rate, or ask the county for IP approval. — [crdocs](https://crdocs.yellowstonecountymt.gov/recorder/web/)
2. Lewis & Clark MT and Sevier UT EagleWeb: same pattern; terms not yet read in full.
3. Nebraska Deeds Online (61 counties): name or legal search only. A section-by-section sweep is feasible but heavy. — [NDO](https://www.nebraskadeedsonline.us/)
4. Washington County UT (Medici): robots allows all; anonymous API scope and terms unknown. — [Medici search](https://search.washington.utah.gov.mediciland.com/)

### Inferences
- Sarpy and Ada are small but real, and both are on hosts with no robots barrier. Build them only after confirming output
  (Sarpy) and the past-date question (Ada).
- For the big R-state counties (Maricopa, Clark, Pima, Bernalillo, Denver, El Paso, Oklahoma, Tulsa, Salt Lake), loading a
  recorder index will mean paying or getting permission. Known prices: Jefferson CO $1,000/month daily index + images;
  El Paso CO $1,000/month index; Douglas CO $0.04 per index entry; Pima $500/yr + $8,000; Johnson KS $175/month search
  (not bulk).

### Gaps
- None of the new candidates was test-loaded. Row counts for Sarpy (instruments per day) and Ada (civil hearings per day)
  were not measured. Today's Ada page held 93 `CV01-26` case-number matches among roughly 460 case-number matches in all (a grep count; one case can appear more than once).

**Hosts touched 2026-12-10:** www.oscn.net, okcc.online, recorderecomm.clarkcountynv.gov, eagleweb.bernco.gov,
bernalillocountynm-web.tylerhost.net, landmarkweb.douglascounty-ne.gov, www.denvergov.org, clerkandrecorder.elpasoco.com,
publicrecordsearch.elpasoco.com, adacounty.id.gov, adacountyid-web.tylerhost.net, apps.adacounty.id.gov,
www.washoecounty.gov, icris.washoecounty.us, www.arapahoeco.gov, www.jeffco.us, landrecords.co.jefferson.co.us,
www.tulsacounty.org, countyclerk.tulsacounty.org, acclaim.tulsacounty.org, www.lancaster.ne.gov, countyfusion3.govos.com,
crdocs.yellowstonecountymt.gov, apps.sarpy.gov, www.sarpy.gov, www.nebraskadeedsonline.us, nebraskadeedsonline.us,
acclaim.pinalcountyaz.gov, countyfusion8.kofiletech.us, countyfusion3.kofiletech.us, www.idocmarket.com, ava.fidlar.com,
tapestry.fidlar.com, www.uslandrecords.com, www.searchiqs.com, www.arcasearch.com, www.thecountyrecorder.com,
www.larimer.gov, www.yavapaiaz.gov, kcgov.us, recorder.kcgov.us, www.washco.utah.gov,
search.washington.utah.gov.mediciland.com, outpost.washco.utah.gov, dcportal.pubcourts.mt.gov (TLS fail; WebFetch),
coljportal.pubcourts.mt.gov, www.coloradojudicial.gov, www.washoecourts.com, www.jp.pima.gov, casesearch.kscourts.gov,
icourt.idaho.gov, eagle-web.lccountymt.gov, qdocs.sevier.utah.gov, bouldercounty.gov, boulder.co.publicsearch.us.
