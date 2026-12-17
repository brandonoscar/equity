# Vendor platforms behind US recorder, clerk and court search portals: which search modes allow bulk-style collection

Scope: fills in what `docs/sources/vendor-platforms.md` (recorder platforms, probed 2026-12-15) lacks, mainly the
court-side, statewide and tax-sale platforms. Researched 2026-12-17.

Evidence tags used on every finding:
- **[LIVE 2026-12-17]**: seen on the live page from this container (plain HTTP, user agent `equity-records-bot/0.1`,
  2 s or more between requests; only robots.txt, page titles, CAPTCHA/bot-wall markers and form field names were
  read; no login, no CAPTCHA attempted, no result rows kept).
- **[DOC]**: read in full from a vendor, court or county document.
- **[SNIPPET]**: from a search engine's summary of the page; the page itself was not read in full (treat as weaker).
- **[REPO]**: the project's own docs or adapter code (path given), which record earlier live probes.

Owner's rules applied (from `docs/sources/access-rulings.md`): disclaimer click-throughs and form POSTs are allowed;
logins (guest sessions included), CAPTCHAs, bot walls, robots.txt disallows, terms banning automation and OCR are out.
Nothing below describes how to get past any of these; it only records where each platform puts them.

---

## Platform-by-platform notes and bulk-friendliness ranking

### Takeaway
Bulk-friendly free search lives almost entirely on the **recorder** side (Tyler Self-Service, LandmarkWeb, AcclaimWeb,
RecorderWorks, Nebraska Deeds Online, BrowserView), and even there per county. On the **court** side every major
platform has a date-driven mode (Odyssey Portal "Search Hearings" and "Judgment Search", Odyssey PublicAccess "Date
Filed", Case.net "Filing Date Search", WCCA advanced search, UJS "Date Filed", JTI eCourt filings report, Benchmark
"file date range"), but almost every deployment puts a CAPTCHA, a robots.txt disallow, an account or an
anti-automation clause in front of it. The single clean court-side exception found is the **Pennsylvania UJS portal**
(date-filed search, no login, robots 404, no CAPTCHA marker), which excludes Common Pleas civil cases.

### Ranking (most to least bulk-friendly under the owner's rules)

| Rank | Platform | No-name date search on free tier? | What stands in the way | Verdict for a loader |
|---|---|---|---|---|
| 1 | Nebraska Deeds Online (MIPS) | Yes, all types, 20 rows a page | Nothing found | Built (`ne.<county>.recorder_index`) [REPO] |
| 2 | Tyler Self-Service / EagleWeb (recorder) | Yes, recording date, 100 rows a page | reCAPTCHA on 32 of 73 surveyed counties; some menus empty | Built in ~33 counties, per-county [REPO] |
| 3 | LandmarkWeb (Pioneer, now Catalis) | Yes, record-date search, DataTables JSON | reCAPTCHA in some FL counties (Bay, St. Johns); Cloudflare at Douglas CO | Built, per-county [REPO] |
| 4 | AcclaimWeb (Harris Recording Solutions) | Yes, Record Date or Doc Type + one-day range; 500-row JSON grid | Varies: 401 on record date (DeSoto MS), guest search (Horry SC), invisible reCAPTCHA (Clark NV) | Built, per-county [REPO] |
| 5 | RecorderWorks | Yes, date + doc-type search | Server refuses ranges it finds too large | Built [REPO] |
| 6 | NewVision BrowserView | Yes, JSON API | 1,000-row cap; reCAPTCHA flags can switch on (Bergen NJ) | Built, per-county [REPO] |
| 7 | Pennsylvania UJS portal (AOPC, in-house) | Yes, "Date Filed", max 180-day range | Common Pleas civil not shown; terms not reviewed here | Buildable pending owner's choice [REPO] |
| 8 | CivilView (sheriff sales) | Lists every sale per county | Nothing found by the project | Loaded already [REPO] |
| 9 | USLandRecords / Neumo i2 | Yes, 100 rows a page, no names in list | Cloudflare Bot Management cookies (no challenge); Nassau NY terms ban automation | Owner's call [REPO] |
| 10 | Compiled Technologies IDX (OH, WV) | Yes | Browser fingerprint posted to server | Owner's call [REPO] |
| 11 | Tyler Odyssey Portal / Enterprise Justice (courts) | Hearings by date range; Judgment Search by date (WA); Smart Search needs a name or case number | reCAPTCHA common; 200-result cap; some states account-only | Mostly out (CAPTCHA) |
| 12 | Tyler Odyssey PublicAccess (legacy courts) | "Date Filed" mode in some courts; ND has a "Judgments Search" | Automatic anonymous login; CAPTCHA on Tarrant TX search; ND search 403 to a bot UA | Out or owner's call per court |
| 13 | Benchmark (Pioneer/Catalis courts) | "File Date Range" filter with no search term (Flagler FL) | reCAPTCHA (Wichita KS), Cloudflare (Flagler) | Out where seen |
| 14 | Journal Technologies eCourt | Filings report by date + case type, 5-day window (Sacramento) | Online account + math CAPTCHA; Fresno says date range not available | Out |
| 15 | Missouri Case.net (in-house) | Filing Date Search, 7-day window, per court | robots.txt disallows `/cnet/`; Cloudflare challenge | Out |
| 16 | Wisconsin WCCA (in-house) | Advanced search by filing date (30-day limit) | CAPTCHA; paid REST ($12,500 a year) | Out (free tier) / paid |
| 17 | Oklahoma OSCN (in-house) | Not confirmed this pass | robots `Disallow: /`; Turnstile; 2009 directive | Out |
| 18 | MiCOURT (Michigan, in-house + REST API) | API has `fileDateFrom`/`fileDateTo` filters | Starter subscription returns only first 10 results | Out (account) |
| 19 | Virginia OCIS / GDC (in-house) | Hearing-date search, one court at a time | CAPTCHA + Accept page; terms ban scripts and robots | Out |
| 20 | Maryland Judiciary Case Search (in-house) | Judgment & Liens search has a filing-date range | 403 with CAPTCHA page (DataDome per sweep) | Out |
| 21 | re:SearchTX / re:SearchIL / re:SearchGA (Tyler) | n/a | Account required | Out |
| 22 | GovOS / Kofile PublicSearch | Has a date API | robots disallows `/`, names Claude; 403 challenge | Out [REPO] |
| 23 | Fidlar AVA / Laredo / Tapestry | AVA: reCAPTCHA v3; Laredo/Tapestry paid | CAPTCHA "to prevent data mining"; $8.75 a search, $400 a month | Out / paid [REPO] |
| 24 | Kofile CountyFusion | n/a | Guest login; robots disallow on every host | Out [REPO] |
| 25 | iDocket (TX) | n/a | Subscription; some counties allow 1 free search a day | Out |
| 26 | RealAuction (RealForeclose / RealTaxDeed) | Auction calendars are public to browsers | 403 to a bot UA even on robots.txt | Out as probed |
| 27 | Bid4Assets; Grant Street LienHub | n/a | 403 to a bot UA on robots.txt | Out as probed |
| 28 | C-Track (Thomson Reuters), CourtView (equivant), Aumentum (Harris) | C-Track: case number, attorney, party; CourtView: not found; Aumentum: robots disallow | see below | Not useful / out |

### Cited Findings

#### Tyler Technologies: Odyssey Portal (now branded "Enterprise Justice")
- Tyler now markets the Odyssey portal as "Enterprise Justice Portal" — [Tyler product page](https://www.tylertech.com/products/odyssey/portal) [SNIPPET].
- Anonymous public users can only view public information; what case data they see depends on the roles each court configures — [Odyssey Portal product sheet](https://www.tylertech.com/Portals/0/OpenContent/Files/3651/ODYSSEY-Portal-Product-Sheet.pdf) [SNIPPET].
- **Search modes (Washington's statewide superior-court Odyssey Portal guide)** [DOC]: registration "is not required"; anonymous users see case information but no documents; three portlets: Smart Search ("type a case number or a party name"; advanced filters "File Date Start and File End Date", Case Type, Case Status; then "Enter Captcha"), Search Hearings ("specify a date range", location, hearing type, search type), and **Judgment Search** ("Use the From Date and To Date fields"; results include "Active and Inactive judgments ... both criminal and non-criminal"). Wildcards ("Slat*"; minimum 3 characters of a last name) "is not available to anonymous users"; registered access is fee-based per county — [WA Odyssey Portal User Guide with judgment search](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf). The same guide says Chrome "will reduce issues with reCAPTCHA".
- **Result cap:** Travis County TX and Cook County IL guides both say a maximum of 200 search results are displayed — [Travis County Odyssey Portal User Guide](https://countyclerk.traviscountytx.gov/wp-content/uploads/court/TravisCountyOdysseyPortal-UserGuide-v1.2.pdf); [Cook County Odyssey Portal guide](https://www.cookcountyclerkofcourt.org/sites/g/files/ywwepo221/files/document/file/2022-04/OdysseyPortalUserGuidePublicUsersv5.pdf) [SNIPPET]. A UNC library review of North Carolina's Odyssey portal also reports a 200-result Smart Search maximum — [UNC Law Library](https://library.law.unc.edu/2024/10/exploring-north-carolinas-new-trial-court-docket-portal/) [SNIPPET].
- Kansas's Odyssey public portal requires "a record (case) number or name ... for all searches", with file date range only as a filter — [Kansas 11th JD Smart Search guide](https://11jd.kscourts.gov/KSCourts/media/KsCourts/eCourt/How-to-Use-Public-Portal-Smart-Search.pdf) [SNIPPET].
- Alameda CA: anonymous users still get Smart Search and Search Hearings; hearings searchable by case and hearing type, judicial officer, attorney or party — [Alameda Odyssey Portal guide](https://www.alameda.courts.ca.gov/sites/default/files/alameda/default/2022-04/Odyssey_Portal_User_Guide.pdf) [SNIPPET].
- **URL patterns** [LIVE 2026-12-17 unless noted]: `odysseyportal.courts.wa.gov/ODYPORTAL/` (robots 404, page loads); `odysseyweb.traviscountytx.gov/Portal/` (robots 404); `portal-nc.tylertech.cloud/Portal/` (HTTP 403 to this client; robots 404); `courtsportal.dallascounty.org/DALLASPROD/Home/Dashboard/29` ([REPO] sweep, CAPTCHA); court-scraper docs suggest searching for `tylerhost.net/Portal/` to find portals — [court-scraper site discovery](https://court-scraper.readthedocs.io/en/latest/site-discovery.html) [SNIPPET].
- In the 2021 judyrecords episode Tyler said harvesting of public Odyssey Portal sites exposed a vulnerability it worked with clients to fix — [Tyler data-harvest notice](https://www.tylertech.com/dataharvest) [SNIPPET].
- Open-source scrapers: [open-austin/indigent-defense-stats](https://github.com/open-austin/indigent-defense-stats) (Odyssey case pages to HTML, then parser); [biglocalnews/court-scraper](https://github.com/biglocalnews/court-scraper) (91 stars, updated 2026-11-19; has an Odyssey platform class) [LIVE 2026-12-17 via GitHub search].

#### Tyler Technologies: Odyssey PublicAccess (legacy, "PublicAccess/default.aspx")
- Search menu is `Search.aspx?ID=100` (criminal/traffic), `ID=200` (civil, family, probate), `ID=300` (**Judgments Search**, North Dakota), `ID=900` (court calendar) — [ND publicsearch](https://publicsearch.ndcourts.gov/default.aspx) [LIVE 2026-12-17]. Opening `default.aspx` passes through an automatic anonymous `Login.aspx?ReturnUrl=` redirect with no credentials (Tarrant TX) [LIVE 2026-12-17]; whether that counts as a "guest session" under the owner's rules is an open question.
- North Dakota's help says a date-filed search takes a "Date Filed" range, with Case Status and Case Types optional — [ND Courts public access help, civil](https://www.ndcourts.gov/public-access/help/civil) [SNIPPET]. The ND `Search.aspx?ID=200` and `ID=300` pages answered HTTP 403 to this client after the menu loaded [LIVE 2026-12-17].
- Tarrant County TX moved its PublicAccess to `portal-txtarrant.tylertech.cloud/PublicAccess/`; its case-records search page (`Search.aspx?ID=200`) answered 405 and carries CAPTCHA markup [LIVE 2026-12-17].
- Lehigh County PA's guide describes civil searches by a filed-date range, sortable by filing date — [Lehigh County guide](https://www.lehighcounty.org/DesktopModules/Expasys/Documents/Download.aspx?ID=5383) [SNIPPET].
- Indiana's MyCase (Odyssey) falls under Indiana Supreme Court terms that prohibit "spiders, robots ... or any other means of extracting data"; the Odyssey judgment index report is posted for 111 court groups at public.courts.in.gov/JB — [REPO `reports/Nationwide recorder and judgment sweep.md`], citing [Indiana online-services terms](https://www.in.gov/courts/policies/tou/).

#### Tyler Technologies: re:SearchTX (also re:SearchIL, re:SearchGA)
- "In order to access re:SearchTX, you must be registered on either the eFileTexas or re:SearchTX sites" — [re:SearchTX FAQ](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/faq/TX_faq_Jan_1_2022.html) [SNIPPET; page answered 403 to WebFetch]. A 2019 report: account free; documents 10 cents a page up to $6 — [Law.com](https://law.com/texaslawyer/2019/08/21/texas-launches-public-portal-to-make-most-civil-court-records-available-online) [SNIPPET].
- `research.txcourts.gov/robots.txt` answered 403 [LIVE 2026-12-17]. re:SearchIL needs an account [REPO sweep]. Georgia court e-access portals need accounts [REPO sweep].

#### Tyler Technologies: Eagle Recorder / Self-Service (recorder)
- Covered in `docs/sources/vendor-platforms.md`: 85 counties in the survey; disclaimer click-through then recording-date search; 32 of 73 unconfigured counties put a CAPTCHA on the disclaimer [REPO]. Adapter reads 100 rows a page ("Showing page N of M for T Total Results") — [REPO `src/equity/adapters/tyler_selfservice.py`]. The scaffolder reads each county's document-type list via the form's own `search/documentTypes/{id}?searchText=&maxValues=1000` call — [REPO `src/equity/adapters/tyler_scaffold.py`]. Fort Bend, Kimble, Polk and Washington TX accept 5-year recording-date ranges ("the site's maximum range") — [REPO `docs/sources/access-rulings.md`].
- No public GitHub scraper found for `tylerhost.net` recorder sites (GitHub search "tylerhost", "eagleweb recorder": no results) [LIVE 2026-12-17].

#### Kofile / GovOS (PublicSearch, CountyFusion)
- GovOS PublicSearch (`*.publicsearch.us`): about 101 offices (TX 51 county clerks + 2 district clerks, OH 13, MI 10, NM 5, CO 4, PA 4, SC 4, CT 2, one each in ID, ME, VA, RI, UT, AR, VT, USVI) per the [GovOS directory](https://kofilehelp.zendesk.com/hc/en-us/categories/4416665665815-GovOS-Cloud-Search-Sites) — [REPO sweep]. robots.txt disallows `/` and names Claude crawlers; search answers 403 with a challenge — [REPO vendor-platforms.md].
- CountyFusion: guest login; robots `Disallow: /` on 7 of 7 hosts ([countyfusion14 robots](https://countyfusion14.govos.com/robots.txt)) — [REPO sweep].
- Kofile's legacy search (`search.prod1.kofile.com/<id>/...`) shows department-scoped searches and a "Register" link — [Kofile search page](https://search.prod1.kofile.com/69999/Home/Index/1) [SNIPPET].
- Scrapers: [Zeeshanahmad4/Scraper--Bot-bexar.tx.publicsearch.us](https://github.com/Zeeshanahmad4/Scraper--Bot-bexar.tx.publicsearch.us); [aaron-ms/WebScraping_CountyFusion](https://github.com/aaron-ms/WebScraping_CountyFusion) (Selenium) [LIVE 2026-12-17 via GitHub search].

#### Fidlar Technologies (AVA, DirectSearch, Laredo, Tapestry)
- AVA/DirectSearch: every search sends a reCAPTCHA v3 token; Fidlar's FAQ says the CAPTCHA is "to prevent data mining"; ~70 counties in survey; "150+" partners in IA, IL, MI, OH, IN, MO, KS, TX, AR, WI, NH; Tapestry $8.75 a search (Howard IN), Laredo $400 a month (Winnebago IL) — [REPO vendor-platforms.md and sweep], citing [Winnebago remote access](https://wincoil.gov/images/departments/recorder/search/Winnebago%20County%20Recorder%20Remote%20Access%202026-2.pdf).
- No public GitHub scraper found (GitHub search "fidlar", "laredo fidlar" returned only unrelated repos) [LIVE 2026-12-17].

#### Harris Recording Solutions: AcclaimWeb
- One ASP.NET product in three generations (Telerik 2012, Kendo 2023, Kendo 2025); a guest posts the disclaimer, then a Record Date search or a Document Type search with a one-day range; results grid JSON "up to 500 rows a page"; rows carry instrument number, record date, book/page, type, direct/indirect party and, per county, parcel, legal, consideration or case number — [REPO `src/equity/adapters/acclaim.py`].
- Per-county gates: Hamilton OH open record-date search; Horry SC guest search; DeSoto MS record date returns 401 to anonymous; Clark NV invisible reCAPTCHA ([Clark NV](https://recorderecomm.clarkcountynv.gov/AcclaimWeb/Search/SearchTypeDocType)) — [REPO sweep]. Hamilton's own help documents "Searching for Documents by Date Range And Document Type" — [Hamilton search help](https://recordersoffice.hamilton-co.org/search_help/searchdatedoctype.htm) [SNIPPET].
- No public GitHub scraper found (search "acclaimweb", "acclaim county recorder scraper": none) [LIVE 2026-12-17].

#### Pioneer Technology Group, now Catalis Courts & Land Records: LandmarkWeb and Benchmark
- LandmarkWeb footers now read "Catalis Courts & Land Records"; flow: landing → `POST Search/SetDisclaimer` → `POST Search/RecordDateSearch` (beginDate, endDate, recordCount) → `POST Search/GetSearchResults` (DataTables JSON `{recordsTotal, data}`); a record-date search returns at most the largest "Show first N records" option; rows carry names, record date, type, book/page, instrument, legal, sometimes DocLinks; no amounts — [REPO `src/equity/adapters/landmarkweb.py`]. Bay and St. Johns FL load reCAPTCHA on the search page — [REPO access-rulings.md].
- Catalis describes its courts and land-records suite as court case management, jury, online dispute resolution and land/official records — [Catalis Courts & Land Records](https://catalisgov.com/courts-land-records/) [SNIPPET]; DeKalb County GA superior court clerk moved land records to a Catalis platform in Nov 2023 — [Catalis/DeKalb](https://tours.catalisgov.com/answers/catalis-modernizes-land-records-management-for-dekalb-county-superior-court) [SNIPPET].
- **Benchmark** is the court case-management system behind clerk sites titled "Pioneer Technology Group" (Flagler FL, Wichita KS municipal) — [Flagler "What is Benchmark?"](https://flaglerclerk.gov/?p=397); [Flagler about page](https://cases.flaglerclerk.gov/Home.aspx/About); [Wichita about page](https://webcourts.wichita.gov/Home.aspx/About) [SNIPPET]. Flagler's guide describes searching "without a specific term" for all cases matching filters (File Date Range, Court Type, Statute) [SNIPPET].
- Live gates: `cases.flaglerclerk.gov` answered 403 with a "Security check" page (Cloudflare `challenge-platform`); `webcourts.wichita.gov` redirects to `Home.aspx/Search` and loads reCAPTCHA plus sign-in fields [LIVE 2026-12-17].
- No public GitHub scraper found for LandmarkWeb or BenchmarkWeb (only unrelated repos by those names) [LIVE 2026-12-17].

#### Catalis "formerly Avenu / CountyFusion"
- Not confirmed. CountyFusion is a Kofile/GovOS product ([countyfusion14.govos.com](https://countyfusion14.govos.com/robots.txt), REPO sweep). Avenu Insights' US Land Records merged into **Neumo** (Arlington Capital, Aug 2025) — [REPO sweep]. SCLandRecords (Avenu) requires an account and its login page bans data mining — [REPO vendor-platforms.md]. No source found tying Catalis to Avenu or CountyFusion.

#### Journal Technologies (eCourt / eCourt Online public portal)
- Sacramento Superior Court: Terms read "To perform a search, you must have an online account"; "Public Reports (Filings) Search" by filing date and case type with a 5-day window redirects to a login with a math CAPTCHA; terms add "Automated data mining above a Court determined threshold is not an activity that is supported by this system" — [REPO access-rulings.md], [Sacramento portal](https://prod-portal-sacramento-ca.journaltech.com/public-portal/?q=Home).
- Fresno County's new eCourt portal (April 2026): the court said "date range searches are not a default search criteria, therefore such a search is not available" — [GV Wire](https://gvwire.com/2026/04/06/fresno-countys-new-ecourt-system-frustrates-lawyers-amid-rocky-rollout/) [SNIPPET].
- URL pattern: `prod-portal-<court>-<st>.journaltech.com/public-portal/` [REPO]. No GitHub scraper found (search "journal technologies ecourt": none) [LIVE 2026-12-17].

#### Thomson Reuters C-Track (appellate)
- Public access lets people search public case information "by case number, attorney, or party" — [Thomson Reuters C-Track release](https://www.thomsonreuters.com/en/press-releases/2014/c-track-case-management-solution.html) [SNIPPET]. Used by appellate courts: DC Court of Appeals, Tennessee appellate courts ("current only as of the prior business day"), Illinois Supreme and appellate courts, Minnesota, South Carolina (`ctrack.sccourts.org/public/caseSearch.do`) — [DC](https://www.dccourts.gov/node/50180); [Tennessee](https://www.tncourts.gov/node/7163568); [Illinois](https://www.legalcurrent.com/?p=7256); [MN QRG](https://www.mncourts.gov/mncourtsgov/media/Appellate/Clerk-of-the-Appellate-Courts/CTrack/QRG-Searching-for-Cases-in-C-Track.pdf); [SC](https://ctrack.sccourts.org/public/caseSearch.do) [SNIPPET]. Appellate only, so not a money-judgment source.

#### equivant CourtView
- Alaska's online public index is CourtView — [NCSC statewide portals FAQ](https://ncsc.org/information-and-resources/trending-topics/trending-topics-landing-pg/tech-series-faq-who-has-statewide-portals-for-trial-court-online-docket-or-document-access) [SNIPPET]; Muskingum County OH implemented CourtView3 — [equivant](https://www.equivant.com/?p=3230) [SNIPPET]; Nevada AOC publishes CourtView training — [NV courts](https://nvcourts.gov/aoc/information_technology/trial_court/training/case_management) [SNIPPET]. Equivant says its eAccess portals "can be completely tailored" per user role — [equivant eServices](https://www.equivant.com/eservices/) [SNIPPET]. Alaska bulk is at the administrative director's discretion (Admin R. 37.8) — [REPO `docs/sources/judgment-sources.md`].

#### iDocket (Texas)
- Listed as an eFileTexas service provider — [efiletexas iDocket](https://efiletexas.gov/Service-Providers/iDocket.htm) [SNIPPET]. A directory says iDocket covers 70+ TX counties and that for some (e.g., Parmer) "Basic Access" allows one search a day, more needing a paid subscription — [searchsystems directory](https://publicrecords.searchsystems.net/Free_Public_Records_by_Type_of_Record/Court_Records/Texas_Court_Records/page-2.html) [SNIPPET; third party]. `idocket.com/robots.txt` is `User-agent: * / Disallow:` (allows all) [LIVE 2026-12-17]; the search itself is account-based.

#### "JusticeWeb", "ClerkNet", Granicus
- No product page or deployment found for "JusticeWeb" or "ClerkNet" (see Gaps). The closest match, Nebraska's **JUSTICE** statewide court search, charges $15 a search and returns up to 30 records — [Nebraska.gov JUSTICE FAQ](https://www.nebraska.gov/faqs/justice/index.html) [SNIPPET].

#### Aumentum (property tax / recorder)
- Aumentum Technologies (formerly Thomson Reuters Aumentum) is now a business unit of Harris Computer's Public Sector Group — [Harris Computer](https://www.harriscomputer.com/news/en/ma-resourcesaumentum) [SNIPPET]; its "Public Access" product is a constituent-facing tax view/pay site — [Aumentum help](https://help.aumentumtech.com/Content/_Getting_Started/01_What%20is%20Aumentum.htm) [SNIPPET]. Aumentum/Manatron recorder hosts (Jefferson and El Paso CO, Kootenai ID, Mecklenburg NC, Gregg TX) disallow crawling in robots.txt — [REPO sweep].

#### Tax-sale and sheriff-sale platforms
- **RealAuction (RealForeclose / RealTaxDeed):** one registration works across all RealForeclose/RealTaxDeed county sites — [Pasco clerk](https://pascoclerk.com/648) [SNIPPET]; used in FL (e.g., Hillsborough tax deeds), WA (King), TX (Travis), MD, AZ (Pima, Pinal), NJ — [Hillsborough](https://hillsclerk.com/About-Us/News-Center/Tax-Deed-Online-Auctions); [King County](https://kingcounty.gov/es-es/dept/executive-services/buildings-property/treasury-operations/tax-foreclosures/auctions); [Travis tax office FAQ](https://tax-office.traviscountytx.gov/properties/foreclosed/faq); [realauction.com](https://www.realauction.com) [SNIPPET]. `www.miamidade.realforeclose.com/robots.txt` and `/index.cfm` both answered **403** ("403 Forbidden", 118 bytes) to this client [LIVE 2026-12-17]; terms of use not found. Scrapers: [glb32/DrixTaxDeeds](https://github.com/glb32/DrixTaxDeeds) ("Tax Deed and Foreclosure scraping tool for realforeclosure.com and realtaxdeed.com"); [figlesias7/realforeclose](https://github.com/figlesias7/realforeclose) and per-county forks [LIVE 2026-12-17 via GitHub search].
- **Bid4Assets:** `www.bid4assets.com/robots.txt` answered 403 [LIVE 2026-12-17]; terms with an automation clause not found — [Bid4Assets seller policies](https://www.bid4assets.com/mvc/public/content/help/sellerpolicies) [SNIPPET]. Scrapers: [mikleg/bid4assets_scraper](https://github.com/mikleg/bid4assets_scraper); an [Apify actor](https://apify.com/crawlerbros/bid4assets-scraper.md) [SNIPPET].
- **LienHub (tax lien sales):** `lienhub.com/robots.txt` answered 403 (5,175-byte page) [LIVE 2026-12-17].
- **CivilView (sheriff sales, `salesweb.civilview.com/Sales/SalesSearch?countyId=N`):** already fetched by the project's loaded CivilView feeds — [REPO sweep], e.g. [Maricopa countyId=47](https://salesweb.civilview.com/Sales/SalesSearch?countyId=47).

### Inferences
- The court-side vendors all *have* a date-driven mode; the binding constraint is per-deployment gating, not search design. Odyssey Portal's Judgment Search (date-range, no name, per the WA guide) is the most valuable mode found, but every Odyssey Portal checked either ships reCAPTCHA (WA guide, Dallas, Travis per sweep) or blocks a bot UA (NC), so it is out under the owner's rules wherever that holds.
- "Consolidation" cuts both ways: Pioneer→Catalis and Avenu→Neumo mean the LandmarkWeb/Benchmark and USLandRecords lines may converge on a newer cloud product; the sweep already observed that counties moving to cloud products tend to lose open access.
- Tax-sale platforms (RealAuction, Bid4Assets, LienHub) all answered 403 to an honest bot user agent before robots.txt could be read, which under RFC 9309 and the project's `PoliteClient` behaviour means "do not crawl"; county clerks' own sale lists (PDF/CSV) remain the realistic route.

### Gaps
- No vendor customer lists for Odyssey Portal, PublicAccess, Benchmark, JTI eCourt or CourtView: counts per state are unknown beyond the sweep's GovOS and Fidlar figures.
- "JusticeWeb", "ClerkNet" and Granicus: no deployment or product page found in two searches; Granicus is known mainly for agenda and public-records-request (GovQA) software, but that was not verified this pass.
- Catalis ownership of Pioneer is inferred from LandmarkWeb footers (REPO) and Catalis's product scope; no acquisition announcement was found.
- Grant Street Group's ownership of LienHub and the RealAuction/Bid4Assets terms of use were not readable (403 to this client; WebFetch not tried on unknown terms URLs).
- Odyssey Portal Judgment Search fields outside Washington (does it exist in TX, NC, CA portals?) not checked.

---

## Which platforms allow a no-name date-range search on their free public tier, and which force a name or number?

### Takeaway
Free, no-name, date-range searches exist on the recorder platforms (Tyler Self-Service, LandmarkWeb, AcclaimWeb,
RecorderWorks, BrowserView, NE Deeds Online, USLandRecords, Compiled IDX) and on several court systems (PA UJS,
Case.net, WCCA, Odyssey Portal hearings/judgments, ND Odyssey PublicAccess, Benchmark, Virginia GDC hearing date).
Forced name-or-number designs: Odyssey Portal Smart Search, Kansas portal, Maryland Case Search (partial name with
`%` after at least one letter), MiCOURT (name or case number; filters only), C-Track, NC hearing search.

### Cited Findings
- **Allow no-name date search (free tier):**
  - Tyler Self-Service recorder: disclaimer click-through then recording-date search — [REPO vendor-platforms.md].
  - Nebraska Deeds Online: date range with every type ticked and no name — [REPO vendor-platforms.md].
  - LandmarkWeb `RecordDateSearch` (beginDate/endDate) — [REPO landmarkweb.py]. AcclaimWeb Record Date or Doc Type search — [REPO acclaim.py]. RecorderWorks FromDate/ToDate + DocumentTypes — [REPO recorderworks.py].
  - USLandRecords i2: date search with no name, all types — [REPO vendor-platforms.md]. Compiled IDX: date-range search with no name — [REPO vendor-platforms.md].
  - **PA UJS portal:** "Search By" options include Date Filed, Participant Name, Organization, Docket Number, OTN, SID, Incident Number, Calendar Event; form fields `FiledStartDate`/`FiledEndDate`; rule data `data-aopc-maxAllowedLimit="180"` applied when `SearchBy` is `DateFiled`; robots.txt 404; no reCAPTCHA/hCaptcha/Turnstile markup — [UJS CaseSearch](https://ujsportal.pacourts.us/CaseSearch) [LIVE 2026-12-17]. Help bubble: "some case and calendar event information will not display ... juvenile cases, expunged cases, limited access cases (Act 5 of 2016), and civil cases in the Courts of Common Pleas" [LIVE 2026-12-17]. Magisterial district civil and landlord-tenant dockets carry money judgments up to $12,000 with amounts, by date filed — [REPO sweep].
  - **Missouri Case.net Filing Date Search:** a start date returns cases filed in the 7-day period from it (or one day); location required ("All Participating Courts" not available); case type filter (Criminal, Civil, Probate, Traffic/Municipal, Infraction) — [Case.net Public Inquiry help](https://www.courts.mo.gov/page.jsp?id=98876) [SNIPPET]. Court Operating Rule 2 makes public indexes by "Case number, File date, Party name, Calendar date and Judgment Against" — [Remote Public Access](https://www.courts.mo.gov/page.jsp?id=195713) [SNIPPET].
  - **WCCA:** advanced search by filing date, statewide or by county, class code, case status; filing-date searches "limited to 30 days" — [WCCA](https://wcca.wicourts.gov/site.html) [SNIPPET].
  - **Odyssey Portal:** Search Hearings by date range; Judgment Search by From/To date (WA) — [WA guide](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf) [DOC].
  - **North Dakota Odyssey PublicAccess:** Date Filed range with optional status and case types — [ND help](https://www.ndcourts.gov/public-access/help/civil) [SNIPPET].
  - **Benchmark (Flagler FL):** search "without a specific term" by File Date Range — [Flagler about](https://cases.flaglerclerk.gov/Home.aspx/About) [SNIPPET].
  - **Virginia GDC OCIS:** hearing-date search, one court at a time — [OCIS Search Help](https://eapps.courts.state.va.us/help/robo/ocis/OCIS_Search_Help/OCIS_Search_Help.htm) [SNIPPET].
  - Massachusetts trial court dockets: a case-type search by date "cannot exceed one month" — [mass.gov](https://www.mass.gov/how-to/how-to-search-court-dockets) [SNIPPET].
- **Force a name or number:**
  - Odyssey Portal Smart Search ("type a case number or a party name"; file dates are only filters) — [WA guide](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf) [DOC]; Kansas: name or record number "required for all searches" — [KS guide](https://11jd.kscourts.gov/KSCourts/media/KsCourts/eCourt/How-to-Use-Public-Portal-Smart-Search.pdf) [SNIPPET].
  - Maryland Case Search: exact names by default; partial needs at least the first letter plus `%` — [MD Case Search FAQ](https://www.mdcourts.gov/casesearch2/faq) [SNIPPET; page 403 to WebFetch].
  - MiCOURT API: lookup "by case number or participant name", with `fq` filters (caseType, caseYear, caseStatus, judge...) and `fileDateFrom`/`fileDateTo` — [MiCOURT Case Search API](https://developer.micourt.courts.michigan.gov/docs/case-search) [DOC]; whether a filter-only query runs is not stated.
  - NC Search Hearings: by case number, party name, business name, attorney name or bar number, judicial officer or courtroom — [NC Portal FAQs](https://www.nccourts.gov/assets/documents/publications/Portal-FAQs-20230207.pdf) [DOC].
  - C-Track: case number, attorney or party — [Thomson Reuters](https://www.thomsonreuters.com/en/press-releases/2014/c-track-case-management-solution.html) [SNIPPET].
  - Iowa Courts Online: name, case ID or citation only — [REPO access-rulings.md].
  - Civitek OCRS (FL): person search needs a name — [REPO vendor-platforms.md].

### Inferences
- The recorder side is where "free search → bulk" works today; on the court side the only clean candidate found is PA UJS (MDJ level). Case.net, WCCA and Odyssey hearings/judgments are designed for date searches but are fenced off by robots, CAPTCHA or Cloudflare.
- Where a date mode exists only as a *filter* on a required name (Odyssey Smart Search, MiCOURT), it gives no bulk route under the owner's rules: a wildcard or alphabet sweep would be needed, and Odyssey withholds wildcards from anonymous users.

### Gaps
- OSCN's docket search form could not be read (robots `Disallow: /`); whether it has a filed-date range was not confirmed from a primary source.
- Whether the MiCOURT API accepts a date-only query was not stated in its docs.

---

## Which platforms paywall or account-gate bulk or date searches (e.g. subscriptions) while leaving name lookup free?

### Takeaway
The common pattern is "name lookup free, date/filing search or bulk sold": Broward FL's advanced filing-date search
needs a notarized commercial agreement and purchased units; Judici sells "Civil Dispositions"; MiCOURT's API returns 10
results on a Starter subscription; WCCA sells REST access; Fidlar sells Laredo/Tapestry; Washington's Odyssey Portal
reserves wildcards for fee-paying registered users; Sacramento's JTI filings report sits behind an account.

### Cited Findings
- **Broward County Clerk (FL):** advanced "Filing Information" search (Court Type, Filing Date Range) is a subscription: "you will be prompted to log in or register", a notarized Commercial Data Services registration agreement, and "This service will require the purchase of Units" — [Broward About Advanced Search](https://www.browardclerk.org/Web2/Services/AboutAdvancedSearch) [DOC]. Broward's robots.txt does not disallow the Web2 search pages except `CaseNumberSearchResults` [LIVE 2026-12-17].
- **Judici (IL, 82 circuit clerks):** case search under a robots-disallowed path; sells a "Civil Dispositions" subscription (judgments by period, with amounts) — [REPO vendor-platforms.md].
- **MiCOURT API:** "developers with a Starter subscription will only be returned the first 10 results of a search" and `limit`/`offset` have no effect; default 20 per request, up to 500 "with permissions to the court tenant" — [MiCOURT API](https://developer.micourt.courts.michigan.gov/docs/case-search) [DOC].
- **WCCA:** web search free (CAPTCHA); REST interface $12,500 a year — [REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf) via [REPO sweep].
- **Washington Odyssey Portal:** wildcards "not available to anonymous users"; registered access "Fees must be paid to each county" — [WA guide](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf) [DOC].
- **Journal Technologies, Sacramento:** filings report by date and case type requires an online account — [REPO access-rulings.md].
- **Fidlar:** Tapestry $8.75 a search; Laredo $400 a month — [REPO sweep].
- **iDocket:** one free search a day in some counties, more by subscription — [searchsystems directory](https://publicrecords.searchsystems.net/Free_Public_Records_by_Type_of_Record/Court_Records/Texas_Court_Records/page-2.html) [SNIPPET; third party].
- **Nebraska JUSTICE:** $15 a search, up to 30 records — [Nebraska.gov](https://www.nebraska.gov/faqs/justice/index.html) [SNIPPET].
- **Florida statewide:** CCIS is a secured statewide portal run by the clerks' association; a separate subscription service, CaseAccess, lets attorneys and researchers search all 67 counties through the E-Filing Portal — [Florida Bar News](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/); [Florida Bar News on CCIS](https://www.floridabar.org/the-florida-bar-news/court-clerks-push-for-funding-as-ccis-expansion-nears/) [SNIPPET].
- **Georgia GSCCCA:** $5 single use, $14.95 or $29.95 a month; terms ban robots and compiling — [REPO sweep], [GSCCCA](https://www.gsccca.org/). `search.gsccca.org/robots.txt` answered HTTP 500 [LIVE 2026-12-17] (treated as disallow-all under RFC 9309 per the project's `PoliteClient`, REPO access-rulings.md).
- **Maryland District Court judgment feed:** $2,775 for 12 years plus $500 an update — [DCA-107](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf) via [REPO judgment-sources.md].
- **re:SearchTX:** free account, paid documents — [re:SearchTX FAQ](https://research.txcourts.gov/CourtRecordsSearch/Assets/site/faq/TX_faq_Jan_1_2022.html) [SNIPPET].

### Inferences
- Paywalls sit specifically on the modes a bulk loader needs (date range, wildcard, result depth), which makes "paid search" a different product from "bulk file": subscriptions often still forbid scripts (GSCCCA), so buying search access does not buy automation rights.

### Gaps
- Pricing and terms of the Florida CaseAccess subscription, and whether it permits automated use, were not read.

---

## What result caps and paging behaviours exist, and how do they constrain per-day partitioning?

### Takeaway
Caps range from 10 (MiCOURT Starter) and 200 (Odyssey Portal) to 500 (Acclaim pages), 1,000 (BrowserView) and the
"Show first N" option (LandmarkWeb); court systems also cap the *date window* (Sacramento 5 days, Case.net 7 days,
WCCA 30 days, UJS 180 days, Massachusetts one month). One-day partitions fit every recorder platform the project runs;
on Odyssey Portal a busy county's day can exceed 200 and would need a second split (case type or location).

### Cited Findings
| Platform | Cap / paging | Source |
|---|---|---|
| Odyssey Portal | Max 200 results displayed | [Travis guide](https://countyclerk.traviscountytx.gov/wp-content/uploads/court/TravisCountyOdysseyPortal-UserGuide-v1.2.pdf), [Cook guide](https://www.cookcountyclerkofcourt.org/sites/g/files/ywwepo221/files/document/file/2022-04/OdysseyPortalUserGuidePublicUsersv5.pdf) [SNIPPET] |
| Tyler Self-Service | 100 rows a page; "Showing page N of M for T Total Results"; 5-year max range at some TX counties | [REPO tyler_selfservice.py, access-rulings.md] |
| LandmarkWeb | At most the largest "Show first N records" option per search; DataTables paging; 66–246 docs a day seen in enabled counties, cap never reached | [REPO landmarkweb.py] |
| AcclaimWeb | Up to 500 rows a JSON page, total returned | [REPO acclaim.py] |
| NewVision BrowserView | At most 1,000 rows, no next page; split code by code | [REPO newvision_browserview.py] |
| RecorderWorks | "System may timeout due to the large range of documents"; split code by code | [REPO recorderworks.py] |
| Nebraska Deeds Online | 20 rows a page | [REPO vendor-platforms.md] |
| USLandRecords i2 | 100 rows a page; names cost one request per document | [REPO vendor-platforms.md] |
| PA UJS | Date Filed range at most 180 days | [UJS CaseSearch](https://ujsportal.pacourts.us/CaseSearch) [LIVE 2026-12-17] |
| Case.net | 7-day filing window per court | [Case.net help](https://www.courts.mo.gov/page.jsp?id=98876) [SNIPPET] |
| WCCA | Filing-date searches limited to 30 days | [WCCA](https://wcca.wicourts.gov/site.html) [SNIPPET] |
| JTI eCourt (Sacramento) | Filings report, 5-day window | [REPO access-rulings.md] |
| Massachusetts dockets | Case-type-by-date search ≤ one month | [mass.gov](https://www.mass.gov/how-to/how-to-search-court-dockets) [SNIPPET] |
| MiCOURT API | 20 default, 500 max with court-tenant rights; Starter: first 10 only | [MiCOURT API](https://developer.micourt.courts.michigan.gov/docs/case-search) [DOC] |
| Nebraska JUSTICE | Up to 30 records per $15 search | [Nebraska.gov](https://www.nebraska.gov/faqs/justice/index.html) [SNIPPET] |
| Broward Web2 | Number search up to 200 numbers at a time | [Broward](https://www.browardclerk.org/Web2/Services/AboutAdvancedSearch) [DOC] |
| Bergen NJ BrowserView | `maxSearchCountBeforeExpired: 5` (reCAPTCHA v3 after five searches) | [REPO access-rulings.md] |

### Inferences
- A hard cap without paging (Odyssey 200, BrowserView 1,000, LandmarkWeb "first N") silently truncates a large day; the adapters' pattern of recording `day_capped`/`search_capped` issues and re-splitting by document or case type is the right shape for any court platform added later.
- Window caps (5, 7, 30, 180 days) are all wider than one day, so they do not bind a per-day loader; per-search counters (Bergen's five searches before reCAPTCHA) do.

### Gaps
- Odyssey PublicAccess, Benchmark and Case.net per-search row caps were not found.
- Whether Odyssey's 200 cap applies to Judgment Search and Search Hearings (vs Smart Search only) is not stated in the guides read.

---

## Which statewide court portals allow searches by filing date or case type, and what do their terms say about automation?

### Takeaway
Pennsylvania UJS is the only statewide portal found with a no-name filing-date search and no CAPTCHA, login or robots
bar (terms not yet reviewed). Missouri (Case.net), Wisconsin (WCCA), Washington (Odyssey Portal), North Dakota and
Virginia offer date-based searches but each is blocked by robots.txt, CAPTCHA, a bot wall or terms that ban scripts.
Texas, Illinois and Georgia (re:Search) and Michigan (MiCOURT API) require accounts; Maryland, North Carolina,
Oklahoma answered with bot walls or robots bans.

### Cited Findings
| State / portal | Date or case-type search? | Gate observed or documented | Terms on automation |
|---|---|---|---|
| **PA UJS** (`ujsportal.pacourts.us`) | Date Filed (≤180 days), docket type, county; Common Pleas civil excluded | robots 404; no CAPTCHA markup; page shows login links for optional accounts [LIVE 2026-12-17] | Not reviewed here; sweep says buildable pending owner's choice vs AOPC bulk (~$80 an hour) [REPO sweep]. Scraper: [rileynwong/docket-scraper](https://github.com/rileynwong/docket-scraper) (2018, MDJ docket sheets) |
| **MO Case.net** | Filing Date Search (7 days, per court, case type) [SNIPPET](https://www.courts.mo.gov/page.jsp?id=98876) | robots `Disallow: /cnet/`, `/casenet/`; `cnet/searchResult.do` → 403 Cloudflare challenge [LIVE 2026-12-17] | Court rule bars per sweep [REPO]. Scraper: [JedIV/missouri_courts](https://github.com/JedIV/missouri_courts) |
| **WI WCCA** | Advanced search by filing date (30 days), county or statewide, class code [SNIPPET](https://wcca.wicourts.gov/site.html) | robots 404; JS app; CAPTCHA per sweep [LIVE/REPO] | Paid REST $12,500/yr [REPO] |
| **OK OSCN** | Not confirmed | robots `User-agent: * / Disallow: /` (only RSS, recaptcha and named bots allowed) [LIVE 2026-12-17](https://www.oscn.net/robots.txt); Turnstile [REPO] | 2009 OK 78 restricts bulk [REPO]. Scrapers: [darrenjaworski/oscn-scraper](https://github.com/darrenjaworski/oscn-scraper), [OK-Data-Exchange/oscn_scraper](https://github.com/OK-Data-Exchange/oscn_scraper) |
| **MD Case Search** | Judgment & Liens search has filing-date range (from/to) [SNIPPET](https://jportal.mdcourts.gov/judgment/) | `casesearch.courts.state.md.us` → 403 with a CAPTCHA page, robots.txt also 403 [LIVE 2026-12-17]; DataDome per sweep [REPO] | Paid District Court judgment feed [REPO] |
| **VA OCIS / GDC** | Hearing date, one court at a time [SNIPPET](https://eapps.courts.state.va.us/help/robo/ocis/OCIS_Search_Help/OCIS_Search_Help.htm) | Landing page shows Captcha and Accept/Terms [LIVE 2026-12-17] | OCIS 2.0 §3.7 bans "any form or automated scripting", "robots or similar data-gathering or extraction methods" and "misuse [of] search criteria ... to gather information" [DOC](https://eapps.courts.state.va.us/help/robo/ocis/OCIS_Terms_and_Conditions/OCIS_Terms_and_Conditions.htm). Aggregated-data requests to OES under [Va. Code 16.1-69.54:1](https://law.lis.virginia.gov/vacode/title16.1/chapter8/section16.1-69.54%3A1/) [SNIPPET]. Scrapers: [bschoenfeld/va-court-scraper](https://github.com/bschoenfeld/va-court-scraper) |
| **NC eCourts Portal** (Tyler Odyssey) | Smart Search with filing-date filter; Search Hearings by name/number/courtroom [DOC](https://www.nccourts.gov/assets/documents/publications/Portal-FAQs-20230207.pdf) | `portal-nc.tylertech.cloud/Portal/` → 403 to a bot UA [LIVE 2026-12-17]; WAF CAPTCHA per sweep [REPO] | Registration "not required for anonymous users" [DOC] |
| **WA Odyssey Portal** | Judgment Search by date range; hearings by date range [DOC] | reCAPTCHA on Smart Search [DOC]; robots 404 [LIVE] | — |
| **ND Odyssey PublicAccess** | Date Filed with case types; Judgments Search [SNIPPET/LIVE] | Search pages 403 to this client [LIVE] | — |
| **TX re:SearchTX** | n/a | Account; robots 403 [LIVE] | — |
| **TX counties** | Odyssey Portal / PublicAccess per county | Dallas, Travis CAPTCHA [REPO]; Tarrant PublicAccess CAPTCHA [LIVE] | — |
| **MI MiCOURT** | API filters `fileDateFrom`/`fileDateTo`, caseType | Starter subscription, 10 results [DOC] | Terms page not read |
| **FL county clerks** | Broward: filing-date search paid [DOC]; Flagler (Benchmark) file-date filter [SNIPPET] | Orange `myeclerk` reCAPTCHA (`g-recaptcha-response`); Palm Beach eCaseView `RecaptchaToken`; Hillsborough HOVER empty reply; Flagler Cloudflare [LIVE 2026-12-17]; Civitek OCRS Turnstile [REPO] | Statewide CCIS secured; CaseAccess subscription [SNIPPET] |
| **GA** | No statewide free court search | re:SearchGA account [REPO]; GSCCCA robots 500 [LIVE] | GSCCCA terms ban robots [REPO] |
| **OH county clerks** | Varies by county | Hamilton `courtclerk.org`: robots disallows `/case-summary/` and `/data/`, records-search page loads Turnstile/reCAPTCHA scripts; Cuyahoga `cpdocket`: Yes/No terms click-through and a reCAPTCHA reference; Franklin `fcdcfcjs`: robots 403 [LIVE 2026-12-17] | Montgomery's public-records statement bans mining [REPO sweep] |
| **IN MyCase** (Tyler Odyssey) | — | — | Terms ban spiders and robots [REPO sweep] |
| **IA Courts Online** | Name, case ID or citation only | reCAPTCHA v2; robots disallows Claude crawlers [REPO] | — |

### Inferences
- Statewide court portals are, as a group, less open than county recorders: the states that designed good date searches (MO, WI, OK) are the ones that added robots bans, CAPTCHAs or paid APIs, which suggests the date mode is exactly what they are protecting.
- Pennsylvania UJS is worth an owner decision and a terms read before anything else on the court side; Virginia's terms are an explicit bar regardless of the CAPTCHA.

### Gaps
- PA UJS terms of use (and AOPC policy on automated portal use) were not read in this pass.
- Georgia, Ohio and Michigan county-level court portals were sampled, not surveyed.
- Case.net court-rule text on automated access, and the MiCOURT terms of use, were not read in full.
