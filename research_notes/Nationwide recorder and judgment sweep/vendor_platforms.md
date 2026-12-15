# Vendor platforms behind US county recorder / register of deeds / clerk land-records indexes

Checked 2026-12-10. All live checks used a plain, honest, non-browser user agent
(`equity-records-survey/0.1 (research; non-browser; robots-respecting)`), made a few GET requests per
host, and did not log in, accept a disclaimer, solve a challenge, run a search form, or pay. "[LIVE]"
means this session fetched it on 2026-12-10. "[PRIOR]" means it comes from an earlier note in this
repository. No real person's name or address is copied here.

Tags (same as `Court judgment survey/recorder_indexes.md`):
- **BUILDABLE**: free, no login, no CAPTCHA, no click-through, and robots and terms allow automated fetching.
- **SEARCH-ONLY**: an interactive search. The tag says what a scripted per-day search would need.
- **PAID**: costs money (price given where found).
- **BLOCKED**: robots, terms, a login, a CAPTCHA or a bot wall stops automated access (reason given).
- **NOT USEFUL**: not an index, or e-recording only.

Note on method: the web-search budget for this session ran out partway through. After that, findings
come only from direct fetches of vendor, county and help-center pages and their robots.txt. Some
counts and prices therefore stay as gaps (listed under each question).

## Q1. Which vendor platforms host county land-records indexes, and what is each one's access model (hosts, counties, search mechanics, login/CAPTCHA/disclaimer, robots, terms, bulk cost)?

### Takeaway
No major vendor platform is loadable for free and automatically as a platform.
- GovOS (now part of Neumo) publicsearch.us returns a Cloudflare 403 on every host tested, in 10 states.
- GovOS/Kofile CountyFusion's robots.txt is `Disallow: /` on every host tested.
- Fidlar sits behind an F5 bot-defense script and reCAPTCHA v3, and its other products are paid.
- iDocMarket and Manatron (Mecklenburg) disallow all crawling in robots.txt.
- US Land Records (Avenu, also Neumo), SearchIQS and masslandrecords are behind Cloudflare, logins or subscriptions.
- The statewide portals are paid or need a login.

Three platforms vary county by county:
- **Tyler EagleWeb / Self-Service:** the disclaimer differs by county, and some sites add reCAPTCHA.
- **Pioneer/Catalis LandmarkWeb:** the default disclaimer bans automation, but a few counties shortened it.
- **Harris Acclaim:** some counties add reCAPTCHA or a login.

All three require a disclaimer click-through before searching. That makes them SEARCH-ONLY at best, and only after an owner decision.

### Cited Findings

#### Platform table

| Platform | Hosts | States / counties | Search mechanics | Login / CAPTCHA / disclaimer | Robots (live 2026-12-10) | Terms on automation | Bulk / cost | Tag |
|---|---|---|---|---|---|---|---|---|
| **GovOS (Kofile) Cloud Search "PublicSearch"** (GovOS is now part of Neumo) | `<county>.<st>.publicsearch.us` | About 101 recording offices: TX 51 county clerks (+2 district clerks), OH 13, MI 10, NM 5, CO 4, PA 4, SC 4, CT 2 towns, ID, ME, VA (Arlington), RI, UT (San Juan), AR, VT, USVI 1 each | JS single-page app. Quick/advanced search, doc-type filters. "Export All Results" exports 50 rows per page as an ordered PDF | Search and view without an account; download needs a free account; Wayne MI full search is pay-as-you-go | `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`; ClaudeBot, anthropic-ai, Claude-Web, GPTBot etc. `Disallow: /` | Berrien MI notice: no access that "by-pass[es] the software's ability to capture image information" | Subscriptions per county (Dallas: monthly single/multi-user). Wayne: $6/15 min, $24/hr; commercial $150 setup + $21/hr | **BLOCKED** (Cloudflare 403 "Attention Required!" on all 10 hosts tested in 10 states) |
| **GovOS/Kofile CountyFusion** (legacy) | `countyfusionN.govos.com`, `countyfusionN.kofiletech.us` | Many OH, IL, MI, PA, IN counties (Clermont OH, Preble OH, Madison OH, Hillsdale MI; Denver CO in 2014; Tarrant TX had a guide) | Java web app (`/countyweb/loginDisplay.action?countyname=...`), "Login as Guest" | Guest login + disclaimer | `User-agent: * / Disallow: /` on 7 of 7 hosts tested | not read | Per-county subscriptions | **BLOCKED** (robots) |
| **Fidlar AVA** | `newava.fidlar.com`, `ava.fidlar.com` | IA, IL, MI, OH, IN, MO, KS, TX, AR, WI. Fidlar says 150+ county partners | Angular SPA over a JSON API | F5 "TSPD" bot-defense JavaScript on the page | `newava.fidlar.com/robots.txt` returns the app page (no robots); `fidlar.com/robots.txt` disallows only Monarch pages | not found | AVA search is free (Scott IA: "FREE") | **BLOCKED** (bot-defense challenge) |
| **Fidlar DirectSearch** | `<cty>.fidlar.com/<ST><County>/DirectSearch/` (e.g. City of St. Louis MO) | Some Fidlar counties | Angular SPA; API calls carry a bearer token and a `FidlarCaptchaSolution` header | reCAPTCHA v3 on API calls | 404 (none) | not found | Copies sold via Tapestry | **BLOCKED** (CAPTCHA) |
| **Fidlar Tapestry / Tapestry EON** | `tapestry.fidlar.com` (`landrecords.com` / `.net` redirect here) | All Fidlar counties | Pay per search | Credit card or prepaid account | none (404) | — | Howard IN: $8.75 per search + $1/page | **PAID** |
| **Fidlar Laredo / Laredo Anywhere** | desktop client | Fidlar counties | Subscription client | Account | — | — | Winnebago IL: $400/month unlimited | **PAID** |
| **Tyler Technologies EagleWeb (Eagle Recorder)** | `<host>/recorder/web/` (`erecording.weld.gov`, `egov.broomfield.org`, `crpubrecords.garfieldcountyco.gov:8443`, `erecord.lubbockcounty.gov`) | CO (Weld, Broomfield, Garfield, Montezuma→moved, Morgan), TX (Lubbock), NM (Chaves "Tyler Web") | JSP; guest login (`loginPOST.jsp?guest=true`) then a search form | Guest login + disclaimer; Lubbock: "must be a registered user"; Morgan CO: subscription | none (404) on hosts tested | Weld CO: "Users may not use any type of automated searches ... 'screen scraper', 'robot', 'spider'" | Some counties sell subscriptions | **SEARCH-ONLY / BLOCKED by county** (Weld blocked by terms) |
| **Tyler Self-Service** (successor to EagleWeb) | `<host>/web/` with `/web/user/disclaimer`, `/web/search/DOCSEARCH...` (`records.sbcrecorder.com`, `rodrecords.wake.gov`, `recordspublicaccess.co.montezuma.co.us:8445`) | CA (Santa Barbara), NC (Wake), CO (Montezuma), more | jQuery Mobile app; search by document type and recording-date range; `disclaimerAccepted` cookie; `isThresholdReached` response header | Disclaimer click-through (cookie). Wake loads reCAPTCHA v2 | none (404) | Default disclaimer (Santa Barbara, Wake): indemnify / hold harmless; **no** automation clause | Some counties sell subscriptions | **SEARCH-ONLY** (needs the click-through; Wake has CAPTCHA) |
| **Pioneer Technology Group LandmarkWeb** (newer footers say "Catalis Courts & Land Records, LLC") | `<host>/LandmarkWeb` (`recordsearch.kingcounty.gov`, `e-docs.clark.wa.gov`, `apps.douglas.co.us`) | FL (Citrus, Palm Beach, Walton, Wakulla, Charlotte, Monroe, St. Johns), CO (Douglas, Larimer, Mesa "24th" CO county, Jackson), WA (King, Clark), TX (Hays), KS (Douglas), AL (Mobile), DE (Sussex) | ASP.NET MVC; name, document, book/page, consideration, **record date**, reception and legal searches | Disclaimer must be accepted (`/LandmarkWeb/Search/SetDisclaimer`); Douglas CO shows Cloudflare passive JS | none (404) on 3 hosts | Default text (King WA, Clark WA, Citrus FL): no "high volume, automated, electronic processes ... not engage in Data Mining (mass downloading)". Douglas CO's disclaimer has **no** such clause | Palm Beach sells bulk (prior: about $600/yr) | **BLOCKED by terms** where the default text is used; **SEARCH-ONLY** elsewhere (needs the click-through) |
| **Harris Recording Solutions AcclaimWeb** | `<host>/AcclaimWeb` (`recorderecomm.clarkcountynv.gov`, `landrecords.desotocountyms.gov`, `officialrecords.broward.org`, `acclaim.eaglecounty.us`, `arcc-acclaim.sdcounty.ca.gov`) | NV (Clark), MS (DeSoto), FL (Broward), CO (Eagle), CA (San Diego), WA (Douglas kiosk) | ASP.NET MVC; Name, Record Date, Doc Type, Book/Page, Parcel, Consideration searches | Disclaimer accept. Clark NV: invisible reCAPTCHA v3. DeSoto MS: Doc Type search page loads (200), Record Date returns 401 | Broward: Cloudflare Content-Signal (ClaudeBot disallowed); others none | DeSoto disclaimer: accuracy only, no automation clause | — | **Mixed: BLOCKED** (Clark NV CAPTCHA; Broward and San Diego Cloudflare) / **SEARCH-ONLY** (DeSoto, needs the click-through) |
| **iDocMarket** | `www.idocmarket.com` | ND (Williams, Grand Forks), other rural counties | — | Subscription ($15/month, Williams ND) | `User-agent: * / Disallow: /`; home page 403 | — | $15/month per county (Williams) | **BLOCKED** (robots) + **PAID** |
| **US Land Records (Avenu Insights & Analytics; Avenu is now part of Neumo)** | `www.uslandrecords.com/{ohlr3,ctlr,oklr,valr,wvlr}`, `de./mi./pa.uslandrecords.com`, `i2a/i2b/i2d/i2e.uslandrecords.com` (ME, RI, VT, NJ-Gloucester), `illandrecords.com`, `nylandrecords.com`, `texaslandrecords.com`, `sclandrecords.com`, `masslandrecords.com` | CT, DE, IL, MA, ME, MI, NJ, NY, OH (41-county directory), OK, PA, RI, SC, TX, VA, VT, WV | Java/JSP. State pages redirect in JS; the Ohio page links some counties out to CountyFusion | Register / Login / subscription on the Ohio page; Cloudflare script on every page | none (404) | "Terms of Service" sits behind a JS click, not read | Subscription (price not found) | **BLOCKED / PAID** (login + subscription; masslandrecords now returns a Cloudflare "Attention Required" captcha page) |
| **Cott Systems RECORDhub** | `cotthosting.com` | "350+ counties, parishes and towns across 20 states" (vendor). CT towns, NY, more | Subscription portal | Subscription accounts per office | `cotthosting.com` root and robots return 403 | — | "subscription plans and rates ... tailored to meet your office's revenue generation goals"; pay-as-you-go | **PAID** |
| **Catalis (Courts & Land Records)** | — (LandmarkWeb footers; Catalis official-records product) | see LandmarkWeb | — | — | — | — | Pricing "set on the Order Form" | see LandmarkWeb |
| **Aumentum / Manatron "ROD Web Access"** | `meckrod.manatron.com` (Mecklenburg NC) | NC (Mecklenburg); others not confirmed | ASP.NET | Login links + disclaimer | `User-agent: * / Disallow: /` | — | — | **BLOCKED** (robots) |
| **DuProcess Web Inquiry** (MS chancery clerks) | `www2.rankincounty.org/DUPROCESSWEBINQUIRY` | MS (Rankin; others likely) | jqGrid search: name, begin/end date, "Recently Filed Last 7/30/90", instrument type, book/page, parcel, consideration | "Click to accept terms of usage" | Rankin: robots.txt returns HTTP 500 | Disclaimer: index "not official"; indemnify / hold harmless; no automation clause in the text read | — | **SEARCH-ONLY** (needs the click-through) |
| **TitleSearcher.com (Business Information Systems)** | `www.titlesearcher.com` | TN (most listed), AR, NC, SC, KY, VA | Subscription portal | Member sign-up; subscription per county or pay-per-copy | Cloudflare-managed file with Content-Signal comments only, no directives | — | "Different counties have different price based mainly on how much data is present and the population" | **PAID** |
| **SearchIQS (Info Quick Solutions)** | `www.searchiqs.com` | NY, CT towns | — | Cloudflare "Just a moment..." (403) | Content-Signal `Allow: /`; AI bots disallowed | — | — | **BLOCKED** (bot wall) |
| **NewVision Systems RecordsNG / BrowserView** | `cefile.sussex.nj.us/publicsearch/`, `ecclerk.erie.gov/recordsng_web/` | NJ (Sussex), NY (Erie) | BrowserView web search; Erie's main RecordsNG client needs Windows + IE/Edge | Sussex: reCAPTCHA (13 references on the page) | none (404) | — | Images for registered users only (Erie) | **BLOCKED** (CAPTCHA) |
| **RecorderWorks** (vendor not confirmed) | `cr.occlerkrecorder.gov/RecorderWorksInternet`, `apps.smcacre.org/recorderworks` | CA (Orange, San Mateo) | jQuery AJAX POSTs to `Presentors/*.aspx`; Name, Document Number, **Document Type**, **Recording Date** tabs; doc types include JUDGMENT, FED TAX LIEN | No click-through seen on the landing page; client JS has CAPTCHA code (`RefreshCaptcha`, used by downloads/purchases; search use not verified) | none (404) | none seen | Copies $1/page | **SEARCH-ONLY** |
| **Courthouse Computer Systems** | not identified | NC: "more than 30 counties" (Greene, Craven, Beaufort, Duplin) | not checked | not checked | — | — | — | unverified |
| **Simplifile (ICE)**, **CSC eRecording** | — | nationwide | e-recording submission only | — | — | — | — | **NOT USEFUL** (no public index) |

#### Statewide portals

| Portal | State | Access | Robots / wall | Cost | Tag |
|---|---|---|---|---|---|
| GSCCCA real estate and lien index | GA | `search.gsccca.org/RealEstate/` shows login and subscription | robots returns HTTP 500 | Premium $29.95/mo; Regular $14.95/mo; $5 single use. UCC bulk $200/day, $750/week, $1,500/month [PRIOR] | **PAID** |
| Secure Remote Access (SRA), per circuit court | VA | Subscription with each clerk; Arlington runs SRA on GovOS | — | Va. Code § 17.1-276 caps the clerk fee at $50/month per subscriber; Tazewell $50/mo; Alexandria $50/mo or $500/yr | **PAID** |
| Iowa Land Records | IA (all 99) | "all users are required to create a free account"; daily view/download limit | robots allows the WP site | free with an account | **BLOCKED** (login) |
| Minnesota LandShark (per county) | MN | Subscription | — | Benton: fee schedule PDF; subscription "January 1, 2001 to the present" | **PAID** |
| OKCountyRecords (Kellpro) | OK (most counties) | Cloudflare 403 "Attention Required!" | `User-Agent: * / Disallow: /document/ /document-download/ /document-raw/ /document-choose/ ...`; Claude-User and ClaudeBot `Disallow: /` | images paid | **BLOCKED** |
| MyFloridaCounty | FL | statewide clerk services | `User-Agent: * / Disallow: /` | — | **BLOCKED** (robots) |
| MDLandRec | MD | redirects to `landrec.msa.maryland.gov/Pages/Login.aspx` | — | free account | **BLOCKED** (login) |
| masslandrecords.com | MA | Cloudflare "Attention Required!" captcha page (was Incapsula on 2026-12-07) | — | — | **BLOCKED** |
| eCCLIX Central | KY (many counties) | subscription; reCAPTCHA on site | none (404) | $200 setup for the first county; $20 per additional county; $75 per month per county; $10 per extra user; day pass $15 per county | **PAID** |
| NDRIN | ND | subscription | — | $30/month or $7 day pass [PRIOR] | **PAID** |
| DoxPop | IN, MI | court records portal; recorder coverage not confirmed | `Disallow: /prod/api/` and court detail paths | — | unverified |
| Alaska DNR Recorder | AK | — | `Disallow: /ssd/recoff/search` [PRIOR] | — | **BLOCKED** (robots) |
| Hawaii Bureau of Conveyances | HI | free account [PRIOR] | — | — | **BLOCKED** (login) |
| TexasFile, CourthouseDirect | TX (+ others) | private aggregators; accounts | TexasFile robots lists only a sitemap | subscriptions | **PAID** (aggregator) |
| Ohio, Michigan | — | no statewide index portal found. Ohio counties split mainly between GovOS (13 Cloud Search, many on CountyFusion) and Fidlar AVA. Michigan: GovOS (10), Fidlar | — | — | — |

#### Sources for the tables
- **GovOS directory:** the Cloud Search state lists name each county host: TX 53 links, OH 14, MI 10, NM 5, CO 4, PA 4, SC 4, CT 2, and ID, ME, VA, RI, UT, AR, VT, USVI 1 each; NY's Livingston was "Coming in 2024!" [LIVE, help-center API] — [GovOS Cloud Search Sites](https://kofilehelp.zendesk.com/hc/en-us/categories/4416665665815-GovOS-Cloud-Search-Sites); [Texas](https://kofilehelp.zendesk.com/hc/en-us/articles/4416674036375-Texas); [Ohio](https://kofilehelp.zendesk.com/hc/en-us/articles/4416674581143-Ohio); [Michigan](https://kofilehelp.zendesk.com/hc/en-us/articles/4416659370263-Michigan); [Colorado](https://kofilehelp.zendesk.com/hc/en-us/articles/4416665953815-Colorado); [article API](https://kofilehelp.zendesk.com/api/v2/help_center/en-us/articles.json)
- **GovOS Texas hosts in the directory:** anderson, bee, bell, bexar (+bexardistrict), blanco, brazos, brewster, burleson, cameron, chambers, cochran, coleman, collin, dallas, denton, freestone, gillespie, goliad, grayson, grimes, hidalgo, hockley, jefferson, jimhogg, jimwells, johnson, kendall, leon, liveoak, llano, matagorda, medina, midland, milam, montgomery, nacogdoches, nueces, potter, reagan, reeves, refugio, rusk, sanpatricio, smith, starr, tarrant (+tarrantdistrict), walker, williamson, wilson, young, zapata `.tx.publicsearch.us`. Travis is not in the list. — [Texas](https://kofilehelp.zendesk.com/hc/en-us/articles/4416674036375-Texas)
- **GovOS Ohio hosts:** butler, carroll, clark, cuyahoga, franklin, greene, hardin, harrison, jefferson, logan (commissioners' minutes), monroe, ottawa, sandusky, washington. **Michigan:** calhoun, hillsdale, isabella, lenawee, mecosta, oceana, presqueisle, roscommon, tuscola, wayne. **New Mexico:** colfax, donaana, eddy, lea, union. **Colorado:** arapahoe, boulder, pitkin, routt. **Pennsylvania:** berks, delaware, indiana, lawrence. **South Carolina:** beaufort, greenville, greenwood, oconee. — [Ohio](https://kofilehelp.zendesk.com/hc/en-us/articles/4416674581143-Ohio); [Michigan](https://kofilehelp.zendesk.com/hc/en-us/articles/4416659370263-Michigan); [Colorado](https://kofilehelp.zendesk.com/hc/en-us/articles/4416665953815-Colorado); [category](https://kofilehelp.zendesk.com/hc/en-us/categories/4416665665815-GovOS-Cloud-Search-Sites)
- **GovOS Cloudflare block:** williamson.tx, hidalgo.tx, cuyahoga.oh, boulder.co, greenville.sc, berks.pa, sanjuan.ut, kennebec.me, eddy.nm and arlington.va `.publicsearch.us` all returned HTTP 403 "Attention Required! | Cloudflare" to this client. Each robots.txt `User-agent: *` group reads `Content-Signal: search=yes,ai-train=no,use=reference / Allow: /` [LIVE] — e.g. [williamson robots](https://williamson.tx.publicsearch.us/robots.txt); [dallas robots](https://dallas.tx.publicsearch.us/robots.txt)
- **GovOS robots, AI bots:** ClaudeBot, anthropic-ai, Claude-Web, GPTBot, CCBot, Google-Extended and others get `Disallow: /`. The file is identical on dallas.tx and wayne.mi, and on www.searchiqs.com, so it is Cloudflare's managed robots [LIVE] — [dallas robots](https://dallas.tx.publicsearch.us/robots.txt); [wayne robots](https://wayne.mi.publicsearch.us/robots.txt)
- **Conflict with an earlier note:** `State by state gaps and risks/free_sources_south_central_mountain.md` recorded Dallas/Tarrant robots as `Allow: /$ / Disallow: /` on 2026-12-01. Today's file is the Cloudflare `Allow: /` version. The Cloudflare 403 blocks this client either way.
- **GovOS accounts:** "You can search for documents and view them using the image viewer without an account, but you'll have to create an account in order to download files" — [GovOS help](https://kofilehelp.zendesk.com/hc/en-us/articles/360051880013-Do-I-need-an-account-to-search-and-download-files)
- **GovOS export:** "The Export All Results feature will export 50 rows of results per page", through "Place Your Order" — [GovOS help](https://kofilehelp.zendesk.com/hc/en-us/articles/360005308034-How-do-I-export-all-results)
- **Wayne MI pay-as-you-go:** "$6 for 15 minutes; $24 for 1 hour" for registered users; commercial accounts pay a "one-time, $150 setup fee", then "$6 per 15 minutes, or $21 per hour" — [PAYG](https://kofilehelp.zendesk.com/hc/en-us/articles/34628445870231-Pay-As-You-Go-sessions-What-to-expect); [Commercial](https://kofilehelp.zendesk.com/hc/en-us/articles/34425297222551-Commercial-Accounts-How-to-get-a-multi-user-subscription)
- **Dallas subscriptions:** "a standard monthly fee", single-user and multi-user — [GovOS help](https://kofilehelp.zendesk.com/hc/en-us/articles/1500005171222-Dallas-County-Subscription-Details)
- **Berrien MI terms:** "You may not access/download/print document images ... in any way that by-pass the software's ability to capture image information ... Violations ... will result in termination of account privileges, the blocking of IP addresses" — [Berrien terms](https://kofilehelp.zendesk.com/hc/en-us/articles/8565417443351-Terms-Conditions-Berrien-County-Michigan)
- **Neumo merger:** Arlington Capital Partners formed Neumo in August 2025 by merging Avenu Insights & Analytics and Intellectual Technology (ITI) and buying GovOS — [Lincoln International](https://www.lincolninternational.com/transactions/arlington-capital-partners-has-formed-neumo-a-new-leader-in-integrated-software-and-payments-solutions-for-local-state-federal-governments/); [PE Professional](https://peprofessional.com/2025/08/arlington-launches-neumo/)
- **Neumo redirect:** govos.com pages now 301-redirect to neumo.com [LIVE] — [govos.com](https://govos.com/?p=7904)
- **Neumo scale:** reported as "more than 4,500 customers"; this figure comes from search summaries, not a primary page — [GovConWire](https://www.govconwire.com/articles/arlington-govtech-neumo-michael-lustbader-paul-colangelo)
- **GovOS customer terms:** they restrict use of the services to "Customer's internal use". These govern the county as customer, not public searchers — [GovOS General Terms of Use (DLT)](https://dlt.com/sites/default/files/documents/2025-04/GovOS-General-Terms-of-Use.pdf)
- **CountyFusion robots:** `User-agent: * / Disallow: /` (Last-Modified 2014-06-04) on countyfusion1, 3, 5, 10 and 14`.govos.com` and countyfusion3 and 5`.kofiletech.us`. Note these hosts return an empty HTTP/2 body to curl; HTTP/1.1 works [LIVE] — [countyfusion14 robots](https://countyfusion14.govos.com/robots.txt); [countyfusion3.kofiletech robots](https://countyfusion3.kofiletech.us/robots.txt)
- **CountyFusion users:** Clermont OH sends searchers to CountyFusion and Kofile support — [Clermont](https://recorder.clermontcountyohio.gov/search-instructions/). Denver installed CountyFusion in 2014 — [ALTA](https://alta.org/news-and-publications/news/20140415-Denver-Clerk--Recorder-Implements-CountyFusion-Records-Management-Software). Madison OH's link on the US Land Records Ohio page goes to `countyfusion14.govos.com/countyweb/loginDisplay.action?countyname=MadisonOH` [LIVE] — [USLR Ohio](https://www.uslandrecords.com/ohlr3/)
- **Fidlar AVA bot defense:** `newava.fidlar.com` serves an Angular app wrapped in F5 bot-defense script (`<APM_DO_NOT_TOUCH>`, `/TSPD/...` loader). Its `/robots.txt` returns the same HTML app, not a robots file [LIVE] — [newava](https://newava.fidlar.com/)
- **Fidlar AVA users:** AVA is "FREE" in Scott IA — [Scott County IA](https://www.scottcountyiowa.gov/recorder/land-records). Fairfield OH uses AVA at newava.fidlar.com — [Fairfield OH guide](https://www.co.fairfield.oh.us/Recorder/Old-Deed-Index-User-Guide.html). Jasper IA moved to Fidlar in July 2024 — [Jasper County IA](https://jasperia.org/recorder/new_technology)
- **Fidlar robots:** `fidlar.com/robots.txt` disallows only `/MonarchInfo.aspx` and `/MonarchDatabaseLogon.aspx` [LIVE] — [robots](https://fidlar.com/robots.txt)
- **Fidlar DirectSearch:** the City of St. Louis Recorder links to `mostlouiscity.fidlar.com/MOStLouis/DirectSearch/`. Its main JS calls `recaptchaV3.execute(...)` before API calls and sends a `FidlarCaptchaSolution` header [LIVE] — [St. Louis land records](https://www.stlouis-mo.gov/government/departments/recorder/land/index.cfm); [DirectSearch](https://mostlouiscity.fidlar.com/MOStLouis/DirectSearch/)
- **Tapestry:** retired in favour of Tapestry EON, which "will still allow for non-member searching with your credit card" — [Fidlar Tapestry](https://fidlar.com/Tapestry.aspx). `www.landrecords.com` and `www.landrecords.net` redirect to `tapestry.fidlar.com` [LIVE]. Howard IN: "$8.75 per search plus $1.00 per page" — [Howard County IN](https://www.in.gov/counties/howard/departments/recorder/online-records-search/)
- **Laredo:** "$400.00/mo for unlimited use" in Winnebago IL — [Winnebago remote access PDF](https://wincoil.gov/images/departments/recorder/search/Winnebago%20County%20Recorder%20Remote%20Access%202026-2.pdf)
- **Fidlar scale:** "150+ partners" — [Fidlar company history](https://fidlar.com/CompanyHistory.aspx)
- **Fidlar v. LPS:** Fidlar sued a data company that "designed a 'web-harvester'" for Laredo. The 7th Circuit affirmed judgment for LPS on the CFAA, Illinois computer-crime and trespass claims — [Fidlar v. LPS, 7th Cir. 2016](https://law.justia.com/cases/federal/appellate-courts/ca7/15-1830/15-1830-2016-01-21.html); [commentary](https://blog.ericgoldman.org/?p=15615)
- **Tyler EagleWeb, Weld CO:** the disclaimer says "Users may not use any type of automated searches to access, acquire or copy documents or information from this website. Automated searching includes 'screen scraper', 'robot', 'spider' or any similar process." Coverage is "since January 1, 1865" [LIVE] — [Weld EagleWeb](https://erecording.weld.gov/recorder/web/)
- **Tyler EagleWeb, other counties:** Montezuma CO's EagleWeb now says "This site has been upgraded" and points to a Tyler Self-Service host [LIVE] — [Montezuma](https://eagleweb.co.montezuma.co.us/recorder/web/). Lubbock: "You must be a registered user" — [Lubbock EagleWeb about](https://erecord.lubbockcounty.gov/recorder/web/about.jsp). Morgan CO points to a subscription — [Morgan County](https://morgancounty.colorado.gov/recording-department). Broomfield and Garfield run EagleWeb — [Broomfield](https://egov.broomfield.org/recorder/web/); [Garfield](https://crpubrecords.garfieldcountyco.gov:8443/recorder/web). Chaves NM: "Tyler Web" — [Chaves](https://chavescounty.gov/your-county/departments/clerk-s-office/public-document-search)
- **Tyler Self-Service disclaimer (Santa Barbara CA, Wake NC):** the same template: "By using this service, in any form, the user agrees to indemnify and hold harmless the County ... the index is similar to a library card catalogue". It has no automation clause. The page script keeps a `disclaimerAccepted` cookie and reloads on an `isThresholdReached` header [LIVE] — [Santa Barbara](https://records.sbcrecorder.com/web/user/disclaimer); [Wake](https://rodrecords.wake.gov/web/user/disclaimer)
- **Tyler Self-Service CAPTCHA:** Wake's Self-Service home page loads Google reCAPTCHA v2 (`g-recaptcha`, `onReturnRecaptchaCallback`) [LIVE] — [Wake Self-Service](https://rodrecords.wake.gov/web/)
- **LandmarkWeb default terms (Clark WA):** "under no circumstances will you use this information to enable high volume, automated, electronic processes ... You agree not to engage in Data Mining (mass downloading) of images and index information ... Any users detected mining information via this website will be denied access immediately." Footer: "© Pioneer Technology Group 2026" [LIVE] — [Clark WA LandmarkWeb](https://e-docs.clark.wa.gov/LandmarkWeb). King WA has the same text [PRIOR] and footer "© Catalis Courts & Land Records, LLC 2026" [LIVE] — [King WA](https://recordsearch.kingcounty.gov/LandmarkWeb). Citrus FL has the same clause [PRIOR, `docs/sources/recorder-sources.md`].
- **LandmarkWeb, Douglas CO:** the disclaimer is short: "deemed reliable but its accuracy can not be guaranteed ... should not be relied upon or used as a substitute for title insurance", with **no** automation clause. Searches offered: name, document, book and page, consideration, **record date**, reception number, legal. The page script posts to `/LandmarkWeb/Search/SetDisclaimer`. Footer: "© Catalis Courts & Land Records, LLC 2026" [LIVE] — [Douglas CO LandmarkWeb](https://apps.douglas.co.us/LandmarkWeb)
- **LandmarkWeb customers:** Douglas CO (2014), Larimer CO (2015) — [ALTA](https://alta.org/news-and-publications/news/20140923-Pioneer-Technology-Group-Expands-into-Colorado). Mesa CO was "24th" in Colorado — [Kiosk Marketplace](https://www.kioskmarketplace.com/news/mesa-county-colo-uses-land-record-software-to-streamline-public-records). Hays TX was the first Texas contract — [PRWeb](https://www.prweb.com/releases/hays_county_clerk_pioneers_the_future_of_land_records_management_and_access_in_texas/prweb13370653.htm). Mobile AL — [PR.com](https://www.pr.com/press-release/738819). Wakulla FL — [PRWeb](https://www.prweb.com/releases/2014/04/prweb11773279.htm). Walton FL — [PRWeb](https://www.prweb.com/releases/landmark_official_records_system_from_pioneer_technology_group_now_live_in_walton_county_fl/prweb12522856.htm). St. Johns FL — [PRWeb](https://www.prweb.com/releases/pioneer_technology_group_announces_new_agreement_for_installation_of_landmark_official_records_system_in_st_johns_county_fl/prweb11618003.htm). Sussex DE — [Sussex County](https://sussexcountyde.gov/node/17051). Palm Beach FL — [Palm Beach Clerk](https://www.mypalmbeachclerk.com/home/showpublisheddocument/3730/638919957222300000). Clark WA (2021) — [Clark County GIS](https://gis.clark.wa.gov/gishome/auditor)
- **AcclaimWeb, Clark NV:** the Doc Type search page loads `www.google.com/recaptcha/api.js?render=...` with an invisible `g-recaptcha` and `grecaptcha.execute()` [LIVE] — [Clark NV AcclaimWeb](https://recorderecomm.clarkcountynv.gov/AcclaimWeb/Search/SearchTypeDocType). It shows summaries only; copies go through NIC ("2% + $1.25") — [Clark County Recorder](https://www.clarkcountynv.gov/government/elected_officials/county_recorder/order-copies-online)
- **AcclaimWeb, DeSoto MS:** the disclaimer covers accuracy only; the page offers "Record Date" and Name searches; `/AcclaimWeb/Search/SearchTypeDocType` returned 200 and `/AcclaimWeb/Search/SearchTypeRecordDate` returned 401 to an anonymous client [LIVE] — [DeSoto AcclaimWeb](https://landrecords.desotocountyms.gov/acclaimweb)
- **AcclaimWeb, Broward FL:** robots is Cloudflare Content-Signal [LIVE] — [Broward robots](https://officialrecords.broward.org/robots.txt). Broward names Harris Recording Solutions as its land records vendor — [Broward eRecording](https://www.broward.org/RecordsTaxesTreasury/RecordingClerk/Pages/ElectronicRecording.aspx)
- **Harris kiosk, Douglas WA:** the kiosk page carries a Harris Recording Solutions copyright — [Douglas WA kiosk](https://edocs.douglascountywa.gov/MarriageKiosk/)
- **iDocMarket:** `User-agent: * / Disallow: /` and the home page returns 403 [LIVE] — [robots](https://www.idocmarket.com/robots.txt). Williams ND: subscription "$15 per month" — [Williams County ND](https://williamsnd.com/search-recorded-documents)
- **US Land Records:** the footer reads "© 2023 Avenu Insights & Analytics". The state picker links CT, DE, IL, MA, ME, MI, NJ (Gloucester), NY, OH, OK, PA, RI, SC, TX, VA, VT, WV [LIVE] — [USLR](https://www.uslandrecords.com/uslr/UslrApp/index.jsp). The Ohio page lists 41 counties (Adams ... Wyandot) and shows Register/Login and a subscription [LIVE] — [USLR Ohio](https://www.uslandrecords.com/ohlr3/)
- **Cott RECORDhub:** "Indexing data and images ... are made available through subscriptions your office establishes"; "subscription plans and rates that can be tailored to meet your office's revenue generation goals" [LIVE] — [Cott RECORDhub](https://cottsystems.com/recordhub/). `cotthosting.com` returns 403 [LIVE].
- **Cott scale and owner:** "350+ counties, parishes and towns across 20 states" and the 2024 Valsoft acquisition come from a search summary of cottsystems.com, not checked on a primary page — [Cott Systems](https://cottsystems.com/)
- **Catalis pricing:** "set on the Order Form" — [G2 Catalis pricing](https://www.g2.com/products/catalis-courts-land-records/pricing)
- **Manatron, Mecklenburg NC:** "Mecklenburg NC ROD Web Access" robots.txt is `User-agent: * / Disallow: /` [LIVE] — [robots](https://meckrod.manatron.com/robots.txt)
- **DuProcess, Rankin MS:** the page offers "Begin Date End Date Recently Filed Last 7 Last 30 Last 90 ... Instrument Type ... Consideration Value". Disclaimer: "this index is not official ... By using this service the user agrees to indemnify and hold harmless". Button: "Click to accept terms of usage" [LIVE] — [Rankin DuProcess](https://www2.rankincounty.org/DUPROCESSWEBINQUIRY)
- **TitleSearcher:** footer "©1999-2026 Business Information Systems". State pages exist for VA, TN, SC, NC, KY and AR. FAQ: "Different counties have different price based mainly on how much data is present and the population of the county" [LIVE] — [TitleSearcher](https://www.titlesearcher.com/)
- **SearchIQS:** home page returns 403 "Just a moment..." [LIVE] — [SearchIQS](https://www.searchiqs.com/)
- **NewVision BrowserView, Sussex NJ:** `cefile.sussex.nj.us/RecordsNG_Web/` redirects to `/publicsearch/`, titled "Search - BrowserView", footer "Copyright © 2022 by NewVision Systems Corporation", with reCAPTCHA [LIVE] — [Sussex NJ](https://cefile.sussex.nj.us/publicsearch/)
- **NewVision RecordsNG, Erie NY:** "requires you to be using a windows computer and Internet Explorer or Edge"; "Only Registered Users can view images" [LIVE] — [Erie NY](https://ecclerk.erie.gov/recordsng_web/)
- **RecorderWorks, Orange CA:** "Grantor/Grantee index for online searches of property documents recorded since 1982". Tabs: Name / Document Number / Document Type / Map / Recording Date. The client script posts to `Presentors/AjaxPresentor.aspx` and has CAPTCHA functions [LIVE] — [OC RecorderWorks](https://cr.occlerkrecorder.gov/RecorderWorksInternet/); [San Mateo RecorderWorks](https://apps.smcacre.org/recorderworks/)
- **Courthouse Computer Systems:** "supports land records in more than 30 counties statewide" in NC — [Greene County NC](https://greenecountync.gov/new-land-records-management-system-now-live/)
- **Virginia SRA:** "contact the local individual Circuit Court Clerk's office(s)" — [Virginia SRA](https://courts.state.va.us/online/sra/home). Tazewell: "$50.00 per month per individual" — [Tazewell SRA](https://www.courts.state.va.us/courts/circuit/Tazewell/sra.html). Alexandria: $50/month or $500/year — [Alexandria](https://alexandriava.gov/sites/default/files/2024-12/Alexandria%20OCRA.pdf). Fee statute — [Va. Code § 17.1-276](https://law.lis.virginia.gov/vacode/title17.1/section17.1-276/)
- **Iowa Land Records:** "all users are required to create a free account. There are no fees" [LIVE] — [ILR search page](https://iowalandrecords.org/search-records/). The meta description says "with one secure login"; the search page mentions a daily limit — [ILR](https://iowalandrecords.org/)
- **Minnesota LandShark (Benton):** "subscription-based online access to land records between the dates of January 1, 2001 to the present" [LIVE] — [Benton County MN](https://bentoncountymn.gov/246/LandShark---Subscription-Based-Online-La)
- **OKCountyRecords:** robots and Cloudflare 403 as in the table [LIVE] — [robots](https://okcountyrecords.com/robots.txt)
- **MyFloridaCounty:** robots `User-Agent: * / Disallow: /` [LIVE] — [robots](https://www.myfloridacounty.com/robots.txt)
- **MDLandRec:** redirects to Login.aspx [LIVE] — [MDLandRec](https://landrec.msa.maryland.gov/Pages/Login.aspx)
- **masslandrecords.com:** returns Cloudflare "Attention Required!" [LIVE] — [masslandrecords](https://www.masslandrecords.com/)
- **eCCLIX Central:** prices as in the table [LIVE] — [eCCLIX](https://ecclix.com/)
- **GSCCCA:** the RealEstate page shows login and subscription [LIVE] — [GSCCCA search](https://search.gsccca.org/RealEstate/)
- **DoxPop robots:** disallows `/prod/api/` and court detail pages [LIVE] — [robots](https://www.doxpop.com/robots.txt)
- **TexasFile:** "Create Free Account"; the page also has pricing and subscriptions [LIVE] — [TexasFile](https://www.texasfile.com/)

### Inferences
- **Vendor ownership is consolidating:**
  - GovOS (publicsearch.us and CountyFusion) and Avenu (US Land Records) now belong to one company, Neumo.
  - LandmarkWeb footers now read "Catalis Courts & Land Records".
  - Cott is privately owned (Valsoft, per a search summary).
  - Platform-wide policy changes, such as Cloudflare managed robots or a switch to subscriptions, can now flip hundreds of counties at once.
- **The blockers that hold across a whole platform:**
  - GovOS publicsearch.us: Cloudflare 403 plus AI-bot robots.
  - CountyFusion: robots `Disallow: /`.
  - Fidlar: F5 bot defense, reCAPTCHA v3, or paid.
  - iDocMarket: robots `Disallow: /`.
  - SearchIQS and masslandrecords: bot walls.
- **The blockers that vary county by county:**
  - Tyler: automation clause and reCAPTCHA are county settings.
  - LandmarkWeb: the default "Data Mining" clause is in King, Clark WA and Citrus; Douglas CO removed it.
  - AcclaimWeb: reCAPTCHA in Clark NV, Cloudflare in Broward and San Diego, a 401 on record-date search in DeSoto.
- **Click-throughs:** Tyler, LandmarkWeb, Acclaim and DuProcess all need a disclaimer click-through (a cookie or a `SetDisclaimer` POST) before any search runs. Under this project's no-click-through rule they are SEARCH-ONLY even where the terms are silent on automation. Building any of them needs an owner decision, as Utah County's "personal or informational use" terms did.
- **Price anchors for a buy decision:**
  - VA SRA: $50 per month per court.
  - eCCLIX KY: $75 per month per county.
  - Wayne MI: $21-24 per hour.
  - Laredo: $400 per month per county.
  - GSCCCA: $29.95 per month statewide.
  - GSCCCA is the cheapest statewide paid route. Per county, everything else is expensive at scale.

### Gaps
- **Exact county counts:** not found for Tyler EagleWeb / Self-Service, LandmarkWeb, AcclaimWeb, iDocMarket, CountyFusion, US Land Records, Cott and TitleSearcher. No vendor customer list could be fetched, and the web-search budget ran out.
- **Vendor history not verified:**
  - Aumentum (Thomson Reuters to Harris) and Manatron ownership.
  - Hart InterCivic's records business.
  - "Recorder iDocs".
  - Whether Pioneer Technology Group was acquired by or rebranded to Catalis. Only the footers show it.
  - Whether DuProcess comes from Business Information Systems or another vendor.
- **Terms not read:** publicsearch.us (the 403 blocks the page), US Land Records ("Terms of Service" sits behind a JS click), Fidlar AVA, and RecorderWorks.
- **Bulk index export prices:** none found for GovOS, Tyler, Fidlar, Harris or Catalis. Only subscription and per-search prices were found. Harris TX, Tarrant, Dallas and Wayne bulk are by quote only [PRIOR].
- **Montana:** no statewide portal and no per-county vendor information was found.
- **DoxPop:** whether it carries Indiana recorder indexes is unverified; its page renders in JavaScript.

## Q2. Which specific counties on loadable platforms exist, and which known blockers generalize to a whole platform versus vary by county?

### Takeaway
No platform is BUILDABLE as a whole. Loadable counties are exceptions:
- **Homegrown sites:** Utah County UT (built), Harris TX (built), and maybe Maricopa AZ's anonymous JSON API and Shelby TN's PHP search host.
- **Single counties on mixed platforms whose terms are silent:** Orange CA and San Mateo CA RecorderWorks; Douglas CO LandmarkWeb; Rankin MS DuProcess; Santa Barbara CA Tyler Self-Service; DeSoto MS AcclaimWeb. All of these except RecorderWorks need a disclaimer click-through.

Every GovOS, CountyFusion, Fidlar, iDocMarket, SearchIQS and US Land Records county is blocked.

### Cited Findings

#### County list: platforms and counties checked live on 2026-12-10

| County | Platform | Host | What a scripted per-day pull would need | Robots / terms / walls | Tag |
|---|---|---|---|---|---|
| Utah County UT | homegrown ASP | `www.utahcounty.gov/LandRecords/` | One GET per day (`EntryRecDate.asp`) plus per-entry `document.asp` | robots allows all; "personal or informational use" terms (owner approved 2026-12-09) | **BUILDABLE (built)** [PRIOR] |
| Harris TX | homegrown ASP.NET | `www.cclerk.hctx.net/Applications/WebSearch/RP.aspx` | One day × one instrument type, split by grantor initial past the 200-row cap | robots disallows only `/Forms/`; FAQ "no cost to search the index" | **SEARCH-ONLY, built** [PRIOR] |
| Maricopa AZ | homegrown JSON API | `publicapi.recorder.maricopa.gov` | Anonymous JSON by date and document code (424 deeds of trust on 2026-12-01) [PRIOR]. No grantor/grantee roles, amounts or parcels | API host has no robots.txt (404 JSON). Legacy robots `Disallow: /recdocdata/`. Main site behind Cloudflare, so terms cannot be read | **Candidate, terms unverified** |
| Shelby TN | homegrown PHP | `search.register.shelby.tn.us/search/index.php` | Date-range fields by instrument type (`start_date_it`/`end_date_it`), UCC, property | Search host robots `*`: disallows `/imgView.php`, `/courtrecords/` etc., **not** `/search/`. Main-domain robots names Claude-Code, ClaudeBot, Claude-Web and anthropic-ai `Disallow: /`, with `Crawl-delay: 30` for `*`. Returned HTTP 429 on 2026-12-07 | **SEARCH-ONLY; owner decision** |
| Orange CA | RecorderWorks | `cr.occlerkrecorder.gov/RecorderWorksInternet/` | AJAX POST per Document Type × Recording Date; grantor/grantee index since 1982 | robots 404; no click-through seen; CAPTCHA code present for other functions | **SEARCH-ONLY** |
| San Mateo CA | RecorderWorks | `apps.smcacre.org/recorderworks/` | Same as Orange | robots 404; disclaimer text on page | **SEARCH-ONLY** |
| Douglas CO | LandmarkWeb | `apps.douglas.co.us/LandmarkWeb` | `SetDisclaimer` POST, then record-date and doc-type search (JSON grid) | robots 404; short disclaimer with no automation clause; Cloudflare passive JS | **SEARCH-ONLY (click-through; owner decision)** |
| Rankin MS | DuProcess | `www2.rankincounty.org/DUPROCESSWEBINQUIRY` | Accept terms, then Begin/End Date × Instrument Type | robots 500; disclaimer has no automation clause | **SEARCH-ONLY (click-through)** |
| Santa Barbara CA | Tyler Self-Service | `records.sbcrecorder.com/web/` | Disclaimer cookie, then document-type × recording-date search | robots 404; default disclaimer (no automation clause); threshold header | **SEARCH-ONLY (click-through)** |
| DeSoto MS | AcclaimWeb | `landrecords.desotocountyms.gov/AcclaimWeb` | Doc Type search (200). Record Date search 401 anonymous | robots 404; accuracy-only disclaimer | **SEARCH-ONLY (click-through; record date needs login)** |
| Wake NC | Tyler Self-Service | `rodrecords.wake.gov/web/` | — | reCAPTCHA v2 on page | **BLOCKED (CAPTCHA)** |
| Weld CO | Tyler EagleWeb | `erecording.weld.gov/recorder/web/` | — | Terms ban "screen scraper", "robot", "spider" | **BLOCKED (terms)** |
| King WA, Clark WA, Citrus FL | LandmarkWeb | `recordsearch.kingcounty.gov`, `e-docs.clark.wa.gov` | — | Default terms ban "Data Mining (mass downloading)" | **BLOCKED (terms)** |
| Clark NV | AcclaimWeb | `recorderecomm.clarkcountynv.gov` | — | Invisible reCAPTCHA v3 | **BLOCKED (CAPTCHA)** |
| Mecklenburg NC | Manatron ROD Web Access | `meckrod.manatron.com` | — | robots `Disallow: /` | **BLOCKED (robots)** |
| Hamilton OH | homegrown | `recordersoffice.hamilton-co.org` | — | robots `Disallow: /hcro-pdi/` (the search) | **BLOCKED (robots)** |
| Jefferson KY | homegrown PHP | `search.jeffersondeeds.com` | — | Redirects to `login.php` | **BLOCKED (login)** |
| City of St. Louis MO | Fidlar DirectSearch | `mostlouiscity.fidlar.com` | — | reCAPTCHA v3 tokens on API calls | **BLOCKED (CAPTCHA)** |
| Sussex NJ | NewVision BrowserView | `cefile.sussex.nj.us/publicsearch/` | — | reCAPTCHA | **BLOCKED (CAPTCHA)** |
| Erie NY | NewVision RecordsNG | `ecclerk.erie.gov/recordsng_web/` | Windows/IE client; BrowserView alternative not checked | — | **SEARCH-ONLY / unverified** |
| All ~101 GovOS Cloud Search offices (TX 51, OH 13, MI 10, NM 5, CO 4, PA 4, SC 4, CT 2, ID, ME, VA-Arlington, RI, UT-San Juan, AR, VT, USVI) | GovOS publicsearch.us | `*.publicsearch.us` | — | Cloudflare 403 | **BLOCKED** |
| All CountyFusion counties (OH, IL, PA, MI, IN ...; e.g. Clermont, Preble, Madison OH) | GovOS CountyFusion | `countyfusionN.govos.com` | — | robots `Disallow: /` | **BLOCKED** |
| All Fidlar AVA counties (e.g. Scott IA, Fairfield OH, Jasper IA) | Fidlar | `newava.fidlar.com` | — | F5 bot defense | **BLOCKED** |
| Most OK counties | OKCountyRecords | `okcountyrecords.com` | — | Cloudflare 403 + robots | **BLOCKED** |

#### Sources for the county list
- **Utah County and Harris TX:** status and mechanics are in the repo configs [PRIOR] — `config/recorders/ut.utah.recorder_index.yaml`, `config/recorders/tx.harris.clerk.rp.yaml`; [Utah County disclaimer](https://www.utahcounty.gov/disclaimer.html); [Harris FAQ](https://www.cclerk.hctx.net/Applications/WebSearch/FAQ.aspx)
- **Maricopa robots:** the API host `/robots.txt` returns `{"status":404,"error":"Not Found","path":"/robots.txt"}`. `legacy.recorder.maricopa.gov/robots.txt` reads `Disallow: /recdocdata/`. `recorder.maricopa.gov/robots.txt` returns a Cloudflare "Just a moment..." 403 [LIVE] — [API robots](https://publicapi.recorder.maricopa.gov/robots.txt); [legacy robots](https://legacy.recorder.maricopa.gov/robots.txt)
- **Maricopa search scope:** the Recorder's own page says the document search "will allow you to pull data for the last two years" — [Maricopa document search](https://recorder.maricopa.gov/recording/document-search.html)
- **Shelby TN:** the robots content and the search host's date fields are as in the table [LIVE] — [register robots](https://register.shelby.tn.us/robots.txt); [search robots](https://search.register.shelby.tn.us/robots.txt); [search page](https://search.register.shelby.tn.us/search/index.php)
- **Hamilton OH robots** [LIVE] — [robots](https://recordersoffice.hamilton-co.org/robots.txt)
- **Jefferson KY login redirect** [LIVE] — [Jefferson County Clerk search](https://search.jeffersondeeds.com/)
- **Other rows:** sources are under Q1.

#### Ranked list of BUILDABLE sources and near-buildable candidates

Ranked by value (county size times doc coverage) and by how few owner decisions each needs:

1. **Utah County UT**: BUILDABLE, built. One GET per day plus detail pages. Has amounts, parcel serials and release links. [PRIOR]
2. **Harris TX**: built as a scripted search (day × instrument type), robots-allowed, no click-through. No amounts. [PRIOR]
3. **Maricopa AZ public API**: anonymous JSON by recording date and doc code, no robots on the API host. Next step: the owner decides whether the main site's terms (blocked by Cloudflare) govern the API, or asks the Recorder in writing. No roles, amounts or parcels; deeds of trust, releases and judgments would load by code and date.
4. **Orange CA RecorderWorks** (a large county; population not checked this session): doc-type × recording-date AJAX search, no click-through or automation clause seen. Next step: read the FAQ and help pages for terms, and confirm one anonymous doc-type/date search works without CAPTCHA (needs owner OK to run searches).
5. **Shelby TN** (Memphis): date range × instrument type on the PHP search host. Next step: the owner rules on the main domain's named AI-agent disallow and the 30-second crawl-delay; the earlier 429 means a slow pace.
6. **San Mateo CA RecorderWorks**: same mechanics as Orange.
7. **Douglas CO LandmarkWeb**: record-date and doc-type search with no automation clause. Needs the `SetDisclaimer` click-through (owner decision).
8. **Santa Barbara CA Tyler Self-Service**: default disclaimer with no automation clause, but a click-through cookie and a search-threshold mechanism.
9. **Rankin MS DuProcess**: date range × instrument type, "Recently Filed" lists. Click-through.
10. **DeSoto MS AcclaimWeb**: doc-type search only for anonymous users. Click-through.

### Inferences
- **Blockers that generalize:**
  - GovOS Cloudflare 403: 10 of 10 hosts in 10 states.
  - CountyFusion robots: 7 of 7 hosts.
  - Fidlar F5 bot defense (AVA) and reCAPTCHA v3 (DirectSearch).
  - iDocMarket robots `Disallow: /`.
  - Every GovOS Cloud Search office should be treated as blocked; the directory lists about 101.
- **Blockers that vary by county:**
  - LandmarkWeb terms: the default "Data Mining" clause is in King, Clark WA and Citrus; Douglas CO uses a short disclaimer.
  - Tyler: automation clause and reCAPTCHA are per county (Weld bans automation; Wake has reCAPTCHA; Santa Barbara has neither).
  - AcclaimWeb: CAPTCHA in Clark NV, Cloudflare in Broward and San Diego, login for record date in DeSoto.
- **Where to look for more:** the most productive search for new loadable counties is homegrown county sites, like Utah County, Harris TX, Shelby TN and Maricopa, not vendor platforms. The remaining mixed-platform counties (Tyler, Landmark, Acclaim, DuProcess) can only be cleared one by one, by reading each disclaimer and checking for reCAPTCHA. Even then they need an owner decision on the click-through.
- **Shared Tennessee platform:** Shelby's search code points to image paths under `/img/tn/shelby/` and a stylesheet named for "haywood", which suggests a Tennessee platform shared with other counties. This is unconfirmed.

### Gaps
- **Unchecked searches:** no anonymous search was run on Orange, San Mateo, Douglas CO, Rankin, Santa Barbara, DeSoto or Shelby. So the row caps, paging, CAPTCHA-on-search and per-day volumes are unknown. Running searches needs owner approval (form submissions; click-throughs for most).
- **Large homegrown recorders not checked:** for example Riverside, San Bernardino, Kern and other California counties; Milwaukee WI; Hennepin MN; Oakland MI; DC; Bernalillo NM. The web-search budget ran out before their URLs could be found.
- **Platform reach:** how many other Tennessee counties share Shelby's search platform, and how many other California counties run RecorderWorks, is unknown.
- **Maricopa API:** whether the API is documented or covered by any published terms was not found.

## Q3. Does any open-data portal (Socrata, ArcGIS Hub, CKAN, data.gov) publish a current recorder index?

### Takeaway
No. A live recheck on 2026-12-10 of the Socrata federated catalog and ArcGIS Hub again found only Cook IL (2011–2015, stale) and Macoupin IL (2015, no party names). ArcGIS hits are lookup apps (Minnesota LandShark map apps, register-of-deeds link pages), not index data.

### Cited Findings
- **Socrata searches:** the catalog (`only=dataset`) was searched for "recorded documents" (1,196 results), "register of deeds" (4), "recorder of deeds" (50), "official records" (514), "grantor grantee" (64), "deed of trust" (1), "mortgage satisfaction" (2), "lis pendens" (0) and "recorded instruments" (577) [LIVE] — [Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=recorder%20of%20deeds&only=dataset)
- **Socrata recorder hits:**
  - Cook County Recorder of Deeds mortgages, foreclosures and quitclaims 2011–2012, and a 2015 combined set (`4f2q-h3b7`, last updated 2015-04-07).
  - Macoupin IL `xmyw-6p96`, `y9ed-ydgx` and `ighx-ur68` (2015).
  - Nothing current.
- **Other Socrata hits:** San Mateo's "Clerk-Recorder ... Clients Served" performance measure and NYC vital-record indexes, neither of which is a recorder index [LIVE] — [Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=recorded%20documents&only=dataset)
- **ArcGIS Hub searches:**
  - "recorded documents" (365,890 items): the top hits are Minnesota county "Recorded Documents" and "Recorded Documents - LandShark" web maps and apps (Grant, Sibley, Steele, Isanti, Chisago).
  - "register of deeds index": hits are link pages (a "Register of Deeds Online (Tapestry)" document link, Mecklenburg and Onslow ROD pages, Racine and Waupaca apps).
  - None is an index layer [LIVE] — [ArcGIS Hub search](https://hub.arcgis.com/api/v3/search?q=recorded%20documents)
- **Earlier sweeps:** they reached the same result and also listed small layers (Henderson NV 622 city-property records, Delaware OH plats, Kewaunee WI scanned index links) [PRIOR] — `research_notes/Court judgment survey/recorder_indexes.md`
- **Pinellas FL:** it publishes daily OR index files at `publicfiles.mypinellasclerk.gov/download/OFFICIAL_RECORDS/INDEXES_DAILY/`, but robots is `User-agent: * / Disallow: /` [PRIOR]. It is not an open-data portal but is the nearest thing to one.

### Inferences
- Free recorder indexes do not come from open-data portals. The free routes remain:
  - Florida clerk daily files (Hillsborough, Hernando, Putnam are loaded; Pinellas is robots-blocked; Broward needs a shared login).
  - Homegrown county pages (Utah County).
  - Scripted searches (Harris).
- A new open-data recorder index would most likely appear as a county clerk's own file directory, not on Socrata or ArcGIS.

### Gaps
- CKAN instances other than WPRDC and data.gov were not rechecked this session. The web-search budget ran out. Earlier notes found nothing there [PRIOR].
