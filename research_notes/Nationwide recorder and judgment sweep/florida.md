# Florida: Clerk official-records indexes and civil judgment data, all 67 counties

Checked 2026-12-10. This sweep covers the 55 counties earlier surveys did not settle, plus a correction for Alachua.

**Settled earlier and skipped:**
- **Loaded:** Hillsborough, Hernando, Putnam, Citrus civil.
- **Login:** Broward (SFTP).
- **Robots:** Pinellas.
- **Paid:** Pasco, Lee, Palm Beach, Miami-Dade, Lake, St. Lucie.
- **Scanned index books only:** Alachua.

**Method:**
- For each clerk host I fetched `robots.txt` and the homepage, then the clerk's own records-search page. For each official-records (OR) platform host I fetched `robots.txt` and the landing page.
- That is two or three light GETs per host, with the honest user agent `equity-records-survey/1.0 (public records research; non-browser)`.
- I sent no logins, forms, CAPTCHA attempts or record searches, and downloaded no sample records.
- Platform terms were read only where the landing page shows them. Web search filled gaps where a host was walled.

**Tags:**
- **BUILDABLE:** free, no login, automation allowed.
- **SEARCH-ONLY:** an interactive search with no ban seen.
- **PAID:** costs money.
- **BLOCKED:** robots, terms, login, CAPTCHA or a bot wall.
- **NOT USEFUL:** nothing we can use.
- **UNRESOLVED:** I could not identify the platform.

## Q1. Per county: OR platform, bulk/data/subscription page, URL, price, account

### Takeaway
None of the 55 remaining counties posts official-records index files openly the way Hernando and Putnam do. The open "subscription / data files" page pattern did not turn up anywhere else. The only bulk OR index offers found are paid or need an account:
- **Citrus:** "Subscription Service", a secured site with an initial fee plus an annual fee.
- **Alachua:** "Clerk BBS", which carries OR index extracts at $30 a month and needs the clerk to activate the account. This corrects the earlier "scanned books only" verdict.
- **Leon:** a subscription for images, invoiced monthly.

About 19 small counties send OR search to the statewide `myfloridacounty.com`, whose robots.txt is `Disallow: /`. Most mid-size counties run LandmarkWeb, AcclaimWeb, BrowserView, DuProcess or Tyler Self-Service searches. Several of these are behind a CAPTCHA, a Cloudflare challenge or terms that ban automation.

Tally of the 55:
- **BUILDABLE:** 0
- **SEARCH-ONLY:** 16
- **BLOCKED:** 32
- **PAID:** 1 (Citrus OR)
- **UNRESOLVED:** 6

### Cited Findings

**Per-county table.** Every row was checked 2026-12-10. "robots" is the OR platform host's robots.txt unless the row says otherwise. "CF-managed" means the Cloudflare-managed robots.txt, which has three parts:
- `User-agent: * Allow: /`
- `Content-Signal: search=yes,ai-train=no,use=reference`
- Disallow groups for ClaudeBot, GPTBot, CCBot and other AI crawlers.

The full set of cells (platform, URL, record types, history, format/access, robots/terms, cost, tag, notes) appears in the extended table further down. The summary table below keeps the columns that drive the verdict.

| County | Platform (OR search) | Source URL | Robots / terms | Tag |
|---|---|---|---|---|
| Baker | unknown | [bakerclerk.com](https://www.bakerclerk.com/) | robots.txt and homepage both return Cloudflare "Attention Required" (403) | BLOCKED (Cloudflare) |
| Bay | LandmarkWeb | [records2.baycoclerk.com/Recording/](https://records2.baycoclerk.com/Recording/) | Host robots 404. `www` robots only covers WordPress admin. No CAPTCHA on the landing page. | SEARCH-ONLY |
| Bradford | MyFloridaCounty (statewide portal), `orisearch/04` | [myfloridacounty.com/orisearch/04](https://www.myfloridacounty.com/orisearch/04) | MFC robots: `User-Agent: * / Disallow: /` | BLOCKED (robots) |
| Brevard | AcclaimWeb | [vaclmweb1.brevardclerk.us/AcclaimWeb/](https://vaclmweb1.brevardclerk.us/AcclaimWeb/) | Host did not connect from here. The page links a `/Login`. | BLOCKED (unreachable). Court reports are behind a shared login (earlier note). |
| Calhoun | MyFloridaCounty `orisearch/07` | [myfloridacounty.com/orisearch/07](https://www.myfloridacounty.com/orisearch/07) | MFC robots Disallow / | BLOCKED (robots) |
| Charlotte | custom "Clerk of Court – Official Records" | [recording.charlotteclerk.com](https://recording.charlotteclerk.com/) | CF-managed. The page has a CAPTCHA and an "Agent Login". | BLOCKED (CAPTCHA) |
| Citrus (OR) | LandmarkWeb, plus a paid "Subscription Service" | [search.citrusclerk.org/LandmarkWeb](https://search.citrusclerk.org/LandmarkWeb); [Subscription Service](https://www.citrusclerk.org/399/Subscription-Service) | Terms forbid "high volume, automated, electronic processes". The subscription is a password-protected site. | PAID (subscription); search BLOCKED (terms) |
| Clay | LandmarkWeb | [landmark.clayclerk.com/LandmarkWeb](https://landmark.clayclerk.com/LandmarkWeb) | CF-managed robots, but the page returns a 403 Cloudflare challenge with CAPTCHA | BLOCKED (Cloudflare) |
| Collier | "COR Access" | [cor.collierclerk.com/coraccess/](https://cor.collierclerk.com/coraccess/) | CF-managed; the page has a CAPTCHA | BLOCKED (CAPTCHA) |
| Columbia | not identified (the search page links only eCertify ordering) | [columbiaclerk.com/online-services/search-records/](https://columbiaclerk.com/online-services/search-records/) | `www` robots covers WordPress admin only | UNRESOLVED |
| DeSoto | MyFloridaCounty `orisearch/14` | [desotoclerk.com search-records](https://www.desotoclerk.com/online-services/search-records/) | MFC robots Disallow / | BLOCKED (robots) |
| Dixie | MyFloridaCounty `orisearch/15`, plus Kofile QuickLinks (`DixieFL`) | [dixieclerk.com online services](https://dixieclerk.com/departments-services/online-services/) | MFC Disallow /. `kofilequicklinks.com` robots 404. | BLOCKED (MFC robots); Kofile SEARCH-ONLY |
| Duval | Acclaim-style "Duval County Public Records Search" | [or.duvalclerk.com](https://or.duvalclerk.com/) | robots.txt 200 with no rules. Accept-disclaimer flow; agent logins are optional. | SEARCH-ONLY. Bulk is a "complex records request" (earlier note). |
| Escambia | LandmarkWeb | [dory.escambiaclerk.com/LandmarkWeb](https://dory.escambiaclerk.com/LandmarkWeb) | CF-managed robots, but the page is a "Just a moment..." challenge. Homepage 403. | BLOCKED (Cloudflare) |
| Flagler | unknown | [flaglerclerk.gov](https://flaglerclerk.gov/) | Homepage 403. robots.txt is WordPress rules plus `ia_archiver`/`archive.org_bot` Disallow /. | BLOCKED (bot wall) |
| Franklin | Kofile QuickLinks (`FranklinFL`); also links MyFloridaCounty | [franklinclerk.com records-search](https://www.franklinclerk.com/online-services/records-search/) | `www` CF-managed. Kofile robots 404. | SEARCH-ONLY (Kofile) |
| Gadsden | not identified. The homepage is an Excel-exported frameset; the "OFFICIAL RECORDS" page has no search link. | [gadsdenclerk.com OR page](https://www.gadsdenclerk.com/Official_Records/OFFICIAL%20RECORDS.htm) | robots 404 | UNRESOLVED |
| Gilchrist | MyFloridaCounty `orisearch/21` | [gilchristclerk.com](https://gilchristclerk.com/) | MFC Disallow / | BLOCKED (robots) |
| Glades | MyFloridaCounty `orisearch/22` | [gladesclerk.com](https://gladesclerk.com/) | MFC Disallow / | BLOCKED (robots) |
| Gulf | MyFloridaCounty `orisearch/23` | [gulfclerk.com/record-search/](https://www.gulfclerk.com/record-search/) | MFC Disallow / | BLOCKED (robots) |
| Hamilton | MyFloridaCounty `orisearch/24` | [hamiltonclerk.com/official-record-search/](https://hamiltonclerk.com/official-record-search/) | MFC Disallow / | BLOCKED (robots) |
| Hardee | not identified. Civitek OCRS (`/ocrs/county/25`) covers court records only. | [hardeeclerk.com official links](https://www.hardeeclerk.com/home/online-options/official-links/) | `www` robots covers WordPress admin only | UNRESOLVED |
| Hendry | MyFloridaCounty `orisearch/26`, plus Kofile QuickLinks (`HendryFL`) | [hendryclerk.org records-search](https://www.hendryclerk.org/online-services/records-search/) | MFC Disallow /. Kofile robots 404. | BLOCKED (MFC); Kofile SEARCH-ONLY |
| Highlands | AcclaimWeb | [acclaim.highlandsclerkfl.gov/AcclaimWeb](https://acclaim.highlandsclerkfl.gov/AcclaimWeb) | robots 404; the page has a CAPTCHA. A `ftp1.hcclerk.org/ThinClient/WTM/public` login FTP is also linked. | BLOCKED (CAPTCHA / login) |
| Holmes | MyFloridaCounty `orisearch/30` | [holmesclerk.com](https://holmesclerk.com/) | MFC Disallow / | BLOCKED (robots) |
| Indian River | LandmarkWeb | [ori.indian-river.org](https://ori.indian-river.org/) | robots 404. The landing disclaimer covers accuracy only. | SEARCH-ONLY |
| Jackson | MyFloridaCounty `orisearch/32` | [jacksonclerk.com](https://www.jacksonclerk.com/) | MFC Disallow /; `www` CF-managed | BLOCKED (robots) |
| Jefferson | not identified. Civitek OCRS `/33` covers court only. | [jeffersonclerk.com records-search](https://www.jeffersonclerk.com/online-services/records-search/) | `www` robots covers WordPress admin only | UNRESOLVED |
| Lafayette | MyFloridaCounty `orisearch/34` | [lafayetteclerk.com](https://www.lafayetteclerk.com/) | MFC Disallow / | BLOCKED (robots) |
| Leon | custom `lforms.leonclerk.com/official_records/` | [leonclerk.com official records](https://leonclerk.com/helpful-resources/records/official-records/) | `lforms` did not connect from here. `cvweb.leonclerk.com` returns 403 (Akamai). | BLOCKED (unreachable). Images by monthly-invoiced subscription: PAID. |
| Levy | LandmarkWeb | [online.levyclerk.com/LandmarkWeb](https://online.levyclerk.com/LandmarkWeb) | CF-managed; no CAPTCHA on landing | SEARCH-ONLY |
| Liberty | MyFloridaCounty `orisearch/39` | [libertyclerk.com official records](https://libertyclerk.com/clerk-services/official-records/) | MFC Disallow / | BLOCKED (robots) |
| Madison | MyFloridaCounty `orisearch/40` | [madisonclerk.com](https://www.madisonclerk.com/) | MFC Disallow / | BLOCKED (robots) |
| Manatee | custom `records.manateeclerk.com` | [records.manateeclerk.com/Home/Terms](https://records.manateeclerk.com/Home/Terms) (seen in search) | Host and `www` return 403 bot walls. The terms mention "public or subscription access". | BLOCKED (bot wall) |
| Marion | BrowserView (NewVision Systems) | [nvweb.marioncountyclerk.org/BrowserView/](https://nvweb.marioncountyclerk.org/BrowserView/) | robots: `Disallow: /browserview/api/records-export/`. The page has reCAPTCHA ("Please verify that you are not a robot"). | BLOCKED (CAPTCHA + robots on export) |
| Martin | LandmarkWeb, plus Kofile QuickLinks (`MartinFL`) | [or.martinclerk.com/landmarkweb/](https://or.martinclerk.com/landmarkweb/) | robots.txt redirects (301); `www` uses the CivicPlus default | SEARCH-ONLY |
| Monroe | LandmarkWeb | [or.monroe-clerk.com/LandmarkWeb](https://or.monroe-clerk.com/LandmarkWeb) | CF-managed | SEARCH-ONLY |
| Nassau | MyFloridaCounty `orisearch/45`. `files.nassauclerk.com` holds historic scanned books. | [nassauclerk.com records search](https://www.nassauclerk.com/191/RECORDS-SEARCH); [files.nassauclerk.com](https://files.nassauclerk.com/default.cfm?site=OR) | MFC Disallow /. The files host's robots returns 404. | BLOCKED (MFC); files site NOT USEFUL |
| Okaloosa | Tyler Self-Service (Eagle) | [okaloosacountyfl-web.tylerhost.net](https://okaloosacountyfl-web.tylerhost.net/web/user/disclaimer) | robots 404; no CAPTCHA or ban text on the disclaimer page | SEARCH-ONLY |
| Okeechobee | unknown | [clerk.co.okeechobee.fl.us](https://www.clerk.co.okeechobee.fl.us/) (listed by FL DOS) | Did not connect over http or https. `okeechobeeclerk.com` redirects to myfloridacounty.com. | UNRESOLVED |
| Orange | Tyler Self-Service | [selfservice.or.occompt.com](https://selfservice.or.occompt.com/ssweb/user/disclaimer) | Terms: "Automated Data Collection Prohibited". The page has a CAPTCHA. `occompt.com` is a Cloudflare 403. | BLOCKED (terms + CAPTCHA) |
| Osceola | BrowserView (NewVision) plus `searchng` | [officialrecords.osceolaclerk.org/browserview/](https://officialrecords.osceolaclerk.org/browserview/) | robots 404. Images need a login. No CAPTCHA marker on landing, though Marion's BrowserView has one. | SEARCH-ONLY (CAPTCHA risk) |
| Polk | not identified. PRO (`pro.polkcountyclerk.net/PRO`) is court-only; `apps.polkcountyclerk.net` hosts PropertyAlert. | [polkclerkfl.gov/101/Records](https://www.polkclerkfl.gov/101/Records) | `www` uses the CivicPlus default | UNRESOLVED (OR). Court bulk is PAID ($75/month per division, earlier note). |
| St. Johns | LandmarkWeb | [apps.stjohnsclerk.com/Landmark](https://apps.stjohnsclerk.com/Landmark) | robots.txt redirects (302) | SEARCH-ONLY |
| Santa Rosa | AcclaimWeb | [acclaim.srccol.com/AcclaimWeb/](https://acclaim.srccol.com/AcclaimWeb/) | robots 404; accept-disclaimer flow | SEARCH-ONLY |
| Sarasota | custom "Official Records", anonymous public access | [secure.sarasotaclerk.com/ORWelcome.aspx](https://secure.sarasotaclerk.com/ORWelcome.aspx) | Host robots 404. The main `www.sarasotaclerk.com` returns an Akamai 403. | SEARCH-ONLY (main site walled) |
| Seminole | DuProcess | [recording.seminoleclerk.org/DuProcessWebInquiry/](https://recording.seminoleclerk.org/DuProcessWebInquiry/) | CF-managed robots, but the page is a "Just a moment..." challenge | BLOCKED (Cloudflare) |
| Sumter | MyFloridaCounty `orisearch/60` | [sumterclerk.com records-search](https://www.sumterclerk.com/online-services/records-search/) | MFC Disallow /; `www` CF-managed | BLOCKED (robots) |
| Suwannee | MyFloridaCounty `orisearch/61` | [suwgov.org](https://www.suwgov.org/) | MFC Disallow / | BLOCKED (robots) |
| Taylor | DuProcess, `pubrecs.taylorclerk.com` PublicInquiry and MyFloridaCounty | [duprocess.taylorclerk.com](https://duprocess.taylorclerk.com/DuProcessWebInquiry/) | robots.txt returned 502, so it could not be verified | SEARCH-ONLY (robots unverified) |
| Union | unknown | [unionclerk.com](https://www.unionclerk.com/) | Homepage 403; robots CF-managed | BLOCKED (bot wall) |
| Volusia | custom `or_m` | [app02.clerk.org/or_m/](https://app02.clerk.org/or_m/) | robots 404. The disclaimer says the data is "not intended to be used for commercial resale". | SEARCH-ONLY (resale restriction) |
| Wakulla | LandmarkWeb | [wakullaclerk.com/landmarkweb](http://www.wakullaclerk.com/landmarkweb) (linked from [wakullaclerk.org](https://wakullaclerk.org/)) | `wakullaclerk.org/robots.txt` returns HTML, so there is no robots file. The Landmark host was not fetched. | SEARCH-ONLY (unverified) |
| Walton | LandmarkWeb, plus Kofile QuickLinks (`waltonfl`) | [orsearch.clerkofcourts.co.walton.fl.us](https://orsearch.clerkofcourts.co.walton.fl.us/) | Host robots 404. `www` robots blocks ClaudeBot, GPTBot and other AI crawlers, and allows `*`. | SEARCH-ONLY |
| Washington | MyFloridaCounty `orisearch/67`, plus Kofile QuickLinks (`Washington-FL_CC`) | [washingtonclerk.com records-search](https://www.washingtonclerk.com/clerk-services/records-search/) | MFC Disallow /. `www` robots lists ClaudeBot, anthropic-ai and Claude-Web among AI agents. | BLOCKED (robots) |
| Alachua (correction) | "Clerk BBS" | [clerk-bbs.alachuaclerk.org](http://clerk-bbs.alachuaclerk.org/) | robots disallows only `/Photoshare/list/` and `/blogs/list/` | PAID ($30/month) and login (account activated by the clerk) |

**Extended cells.** These are the columns not shown above.
- **Record types:** every OR search covers the full Florida OR index: deeds, mortgages, satisfactions, assignments, judgments, liens and lis pendens.
- **Format/access:** interactive HTML search unless the notes say otherwise.

| County | Record types / history / format | Cost |
|---|---|---|
| Citrus (OR) | "All record indexes ... and images of recorded documents from January 1, 1980 forward" on a password-protected site | "initial subscription fee plus an annual usage fee" (amount not on page) |
| Alachua BBS | "Official Records (Land Records) Index", also civil, criminal and civil traffic cases and jail logs. "Extracts or Reports are available daily, weekly or monthly." | "$30 per month". "You must contact the Clerk's Office directly to fully activate this service." |
| Manatee | Index "January 1, 1978, to the present" | Subscription tier exists; price not found |
| Martin | OR index after 1986-01-01, "beginning at Book 660" (search snippet). Older records are in Kofile QuickLinks. | free search |
| Nassau files site | "1840 to 1934 Index Books", deed records, plat books; scanned with OCR text search | free, NOT USEFUL (historic images) |
| Osceola | "Online Historical Records Index", book/page lookup only; images by email request | free, NOT USEFUL for bulk |
| Marion | Historic OR books (pre-1959) page; BrowserView for the modern index | — |
| Volusia | OR index online. The plat library is on "the Clerk's FTP site via an annual subscription agreement". | plats PAID |
| Leon | "Subscription Site Agreement for Electronic Access to Official Record Image(s)" PDF | invoiced monthly (images) |
| Duval, Santa Rosa, Highlands (Acclaim) | The search menus offer Name, Book/Page, Doc Type, Instrument #, **Consideration**, Record Date, Legal and Case # | free search |

Sources for the extended cells:
- [Citrus Subscription Service](https://www.citrusclerk.org/399/Subscription-Service)
- [Alachua Clerk BBS](http://clerk-bbs.alachuaclerk.org/)
- [Manatee terms (search result)](https://records.manateeclerk.com/Home/Terms)
- [Martin Records Search](https://www.martinclerk.com/335/Records-Search)
- [Nassau files](https://files.nassauclerk.com/default.cfm?site=OR)
- [Osceola historical index](https://osceolaclerk.com/historical-records-index/)
- [Marion records](https://www.marioncountyclerk.org/departments/records-recording/)
- [Volusia OR page](https://www.clerk.org/official-records.aspx)
- [Leon OR page](https://leonclerk.com/helpful-resources/records/official-records/)
- [Duval OR](https://or.duvalclerk.com/), [Santa Rosa Acclaim](https://acclaim.srccol.com/AcclaimWeb/), [Highlands Acclaim](https://acclaim.highlandsclerkfl.gov/AcclaimWeb)

**Statewide and vendor findings:**
- **MyFloridaCounty.com** is jointly operated by the Florida Court Clerks & Comptrollers as a cross-county OR search. Its robots.txt is `User-Agent: * / Disallow: /`, fetched directly and also reached through the `suwanneeclerk.com` redirect. — [MyFloridaCounty OR search](https://www3.myfloridacounty.com/official_records/index.html); [robots.txt](https://www.myfloridacounty.com/robots.txt)
- **Civitek OCRS** (`civitekflorida.com/ocrs/county/NN`) is the court-records search linked by most small counties. Its robots.txt is 404. — [Civitek OCRS](https://www.civitekflorida.com/ocrs/county/)
- **Large-county bulk programs** confirmed by search are all paid or registration-gated:
  - Miami-Dade: $110 per folder per month, plus a notarized form.
  - Lake: FTP setup fee plus an annual fee; its pages conflict on the amounts.
  - Palm Beach: EDIS FTP subscription.
  - Broward: SFTP plus a paid court API.
  - Sources: [Miami-Dade Developers](https://www2.miamidadeclerk.gov/developers), [Lake subscribers](https://lakecountyclerk.org/subscribers), [Palm Beach EDIS](https://www.mypalmbeachclerk.com/records/official-records/electronic-distribution-index-service), [Broward API](https://www.browardclerk.org/web2/services/aboutapi)
- **Hernando** still describes its OR weekly index as needing no account. This is the pattern that was searched for and not found elsewhere. — [Hernando Clerk Data Subscriptions](https://hernandoclerk.com/additional-services/subscribers/clerk-data-subscriptions/)
- **Bay** links a SharePoint folder (`bayclerk-my.sharepoint.com/:f:/g/personal/taskbot365_...`) from its homepage menu, next to "Value Adjustment Board". It is not an OR data folder. — [Bay OR page](https://www.baycoclerk.com/public-records/search-official-records/)

### Inferences
- The Hernando/Putnam pattern looks specific to those offices:
  - Hernando runs a home-grown subscriber host.
  - Putnam's files sit on the county BOCC's open-data page.
- No other clerk on the same vendors exposes a file directory:
  - LandmarkWeb (Pioneer Technology Group): Bay, Citrus, Clay, Escambia, Indian River, Levy, Martin, Monroe, St. Johns, Wakulla, Walton.
  - AcclaimWeb: Brevard, Highlands, Santa Rosa, Duval-style.
  - BrowserView (NewVision): Marion, Osceola.
  - DuProcess: Seminole, Taylor.
  - Tyler Self-Service: Okaloosa, Orange.
- "Subscription" pages in Florida generally mean the secured-access tier created after the Legislature limited what clerks may post publicly. They are paid and password-protected (Citrus says this in so many words). Expect the same from the subscription tiers mentioned by Manatee, Martin and Osceola.
- **What a scripted per-day search would need on the SEARCH-ONLY platforms:**
  - It would accept the disclaimer through a session cookie.
  - It would run a "Record Date" search for one day (filtered by doc type where the UI allows) and page through the JSON or HTML results.
  - It would stay at a low request rate.
  - Unverified this session: LandmarkWeb endpoint names and per-search row caps. No sample searches were run.
- **Before scripting any LandmarkWeb county, read its search disclaimer.** The Citrus instance carries the vendor's template text banning "high volume, automated, electronic processes". The other instances load their disclaimer only after clicking Search, so I could not read it from the landing page.

### Gaps
- Six counties are UNRESOLVED:
  - Columbia, Hardee, Jefferson: no OR link on the pages fetched. They are probably MyFloridaCounty or Kofile, but that is not confirmed.
  - Gadsden: frameset site.
  - Okeechobee: host unreachable.
  - Polk: OR host not identified.
- Brevard's AcclaimWeb host, Leon's `lforms` host and Okeechobee's host did not connect from this environment. This may be network or geo filtering. Their terms were not read.
- Subscription prices for Citrus, Manatee, Martin and Osceola were not published on the pages read.
- Kofile QuickLinks content (index or only digitized historical books) and its terms of use were not verified; only the privacy page was read.

## Q2. robots.txt and terms on automated access, per host

### Takeaway
No county among the 55 is "free, no login, automation allowed" for OR data. The robots and terms picture is:
- **MyFloridaCounty** forbids all crawling, which covers about 19 small counties.
- **Bot walls:** seven OR or clerk hosts sit behind Cloudflare or Akamai challenges: Baker, Clay, Escambia, Flagler, Manatee, Seminole, Union. Sarasota's main site and Leon's `cvweb` host are also walled, and `occompt.com` returns a Cloudflare 403.
- **CAPTCHAs:** five platforms show one on the search page: Charlotte, Collier, Highlands, Marion, Orange.
- **Terms bans:** two sets of terms explicitly ban automation (Citrus LandmarkWeb, Orange Tyler). Volusia bars commercial resale.
- **AI-crawler disallows:** many clerk sites use Cloudflare's managed robots.txt, which allows `*` but disallows ClaudeBot, GPTBot and others and sets `ai-train=no,use=reference`.

### Cited Findings
- **MyFloridaCounty:** `User-Agent: * / Disallow: /`. — [robots.txt](https://www.myfloridacounty.com/robots.txt)
- **Citrus LandmarkWeb terms:** "under no circumstances will you use this information to enable high volume, automated, electronic processes that apply to the Citrus County Clerk of Courts Office (or its computer systems. You agree not to use high-volume, automated, electronic processes to access or query the database". — [Citrus LandmarkWeb](https://search.citrusclerk.org/LandmarkWeb)
- **Orange Comptroller terms:** "Automated Data Collection Prohibited: The use of automated tools, including web scraping software, robots, bots, crawlers, scripts, or similar technologies, to systematically access, extract, download, or collect information from this website is prohibited". The page also loads a CAPTCHA. — [Orange Self-Service disclaimer](https://selfservice.or.occompt.com/ssweb/user/disclaimer)
- **Marion:**
  - BrowserView `robots.txt` reads `User-agent: * / Disallow: /browserview/api/records-export/`.
  - The search page shows "Please verify that you are not a robot".
  - Sources: [robots](https://nvweb.marioncountyclerk.org/robots.txt), [BrowserView](https://nvweb.marioncountyclerk.org/BrowserView/)
- **Volusia disclaimer:** "The information accessed is not intended to be used for commercial resale, except as permitted by law." — [Volusia OR](https://app02.clerk.org/or_m/)
- **Cloudflare-managed robots** (`Allow: /` for `*`, `Content-Signal: search=yes,ai-train=no,use=reference`, Disallow for ClaudeBot, GPTBot, CCBot, Amazonbot and others):
  - OR hosts: `cor.collierclerk.com`, `cms.collierclerk.com`, `dory.escambiaclerk.com`, `landmark.clayclerk.com`, `online.levyclerk.com`, `or.monroe-clerk.com`, `recording.charlotteclerk.com`, `recording.seminoleclerk.org`.
  - Clerk main sites: Collier, Escambia, Franklin, Jackson, Lafayette, Levy, Okaloosa, Seminole, Sumter, Union.
  - Sources: [Collier robots](https://www.collierclerk.com/robots.txt), [Levy OR robots](https://online.levyclerk.com/robots.txt)
- **Walton** `www` robots: the AI-bot group (GPTBot, ClaudeBot, CCBot and others) gets `Disallow: /`, while `User-agent: *` gets an empty Disallow. — [Walton robots](https://www.waltonclerk.com/robots.txt)
- **Washington** `www` robots lists ClaudeBot, anthropic-ai, Claude-Web and about 35 other AI agents in a disallow group. — [Washington robots](https://www.washingtonclerk.com/robots.txt)
- **CAPTCHA markers** (reCAPTCHA or similar) were found in the landing HTML of Charlotte, Collier, Highlands, Marion and Orange. Cloudflare challenge pages (403 "Just a moment..." / "Attention Required") were found at Escambia (`dory`), Clay (`landmark`), Seminole (`recording`) and Baker. — the per-county URLs in Q1
- **Platform hosts with no robots file (404):**
  - OR search hosts: Bay `records2`, Indian River `ori`, Osceola, Santa Rosa `acclaim.srccol.com`, Walton `orsearch`, Highlands, Okaloosa `tylerhost`, Sarasota `secure`, Volusia `app02`.
  - Other hosts: Citrus `search` (OR, terms ban), Polk `pro` (court) and `kofilequicklinks.com`.
  - Martin `or` redirects robots.txt (301), St. Johns `apps` redirects it (302), and Taylor `duprocess` returned 502.
  - Duval `or` returns an empty 200 (no rules).
  - Source: robots fetches on 2026-12-10, e.g. [Duval OR robots](https://or.duvalclerk.com/robots.txt)

### Inferences
- **What the project owner must decide.** The Cloudflare-managed robots allows generic agents but disallows Anthropic's crawlers by name. Our honest non-browser user agent is not one of the named bots, so a narrow reading permits fetching. But the `ai-train=no` content signal and the named Claude disallows say the publisher does not want AI-associated collection. Prior notes treated these hosts as fetchable for a few confirmation requests only. A recurring scraper there should be cleared with the owner first.
- With 0 BUILDABLE counties, any further Florida OR coverage beyond the four loaded counties needs one of two routes:
  - a paid subscription (Citrus, Alachua BBS, or the larger counties' FTP programs);
  - a public-records request for a bulk index extract under ch. 119. That route was not used here because requests were out of scope.

### Gaps
- The search disclaimers on the LandmarkWeb instances other than Citrus, and on the Acclaim and Tyler instances other than Orange, could not be read without entering the search flow.
- Terms for Kofile QuickLinks, Civitek OCRS and DuProcess were not found.
- I did not confirm whether CAPTCHAs on Osceola BrowserView or Okaloosa Tyler appear at search time; only the landing pages were checked.

## Q3. History depth, format, and fields (amounts, parcel IDs, related instrument for releases)

### Takeaway
Because nothing is bulk-downloadable, only the search UIs and subscription descriptions are evidence for history and format.

**Depth:**
- Manatee: from 1978.
- Citrus subscription: from 1980.
- Martin LandmarkWeb: from 1986, with older records in Kofile.
- Alachua BBS: daily, weekly or monthly extracts.

**Fields:**
- **Amounts:** the Acclaim instances (Duval, Santa Rosa, Highlands) offer a "Consideration" search, so they hold an amount field.
- **Parcel IDs:** none of the landing pages show a parcel-ID field.
- **Release-to-instrument links:** none were seen.

### Cited Findings
- Citrus subscription: "All record indexes ... and images of recorded documents from January 1, 1980 forward". — [Citrus Subscription Service](https://www.citrusclerk.org/399/Subscription-Service)
- Manatee: "the current index of the documents recorded in the official records of Manatee County, Florida, (January 1, 1978, to the present)". This is from a search snippet; the host is walled. — [Manatee terms](https://records.manateeclerk.com/Home/Terms)
- Martin: "Official Records index for final judgments, land records ... recorded after January 1, 1986 ... beginning at Book 660". This is from a search snippet. — [Martin Records Search](https://www.martinclerk.com/335/Records-Search)
- Alachua BBS: "Official Records (Land Records) Index ... Extracts or Reports are available daily, weekly or monthly", at $30 a month. — [Alachua Clerk BBS](http://clerk-bbs.alachuaclerk.org/)
- Acclaim-style search menus list "Name, Book/Page, Doc Type, Instrument #, Consideration, Record Date, Legal Description, Case#". — [Highlands Acclaim](https://acclaim.highlandsclerkfl.gov/AcclaimWeb), [Duval OR](https://or.duvalclerk.com/), [Santa Rosa Acclaim](https://acclaim.srccol.com/AcclaimWeb/)
- Nassau's historic site covers "1840 to 1934 Index Books", deed records and plat books as scanned images with OCR text search. — [Nassau files](https://files.nassauclerk.com/default.cfm?site=OR)
- Indian River's LandmarkWeb disclaimer advises "search on all possible spelling variations of proper names". The index is name-based. — [Indian River ORI](https://ori.indian-river.org/)

### Inferences
- Florida OR indexes share the statewide doc-type vocabulary already mapped for Hillsborough, Hernando and Putnam (JUD, CCJ, LN, SAT, LP, MTG, D...). Any county that later becomes reachable should fit `config/recorders/fl.*.or.yaml` with little new mapping. This is an inference from the three loaded counties; it was not checked per county.
- Parcel IDs are generally not in Florida clerk OR indexes; legal description is. Joins would stay name or legal based, then go through `fl.statewide.parcels`.

### Gaps
- No sample records were pulled, so field layouts for the SEARCH-ONLY platforms were not confirmed. That includes whether satisfactions reference the satisfied instrument number.

## Q4. County civil judgment bulk data (same 55 counties)

### Takeaway
None of the 55 counties publishes free bulk civil judgment data. What exists:
- **Monthly report viewers of filings:** Collier's SSRS Report Portal.
- **Foreclosure-filing PDFs:** Osceola.
- **Shared-login report servers:** Brevard (SAP BusinessObjects).
- **Paid court-data subscriptions:** Polk at $75/month per division (earlier note); Alachua BBS civil extracts at $30/month.
- **Statewide paid case search:** through the Florida Courts E-Filing Portal.

Civil cases in the small counties are searchable one at a time through Civitek OCRS (SEARCH-ONLY). Hillsborough, Hernando and Citrus (all loaded) remain the only free civil bulk sources in Florida.

### Cited Findings
- Collier Report Portal (`cms.collierclerk.com/reportportal`) is linked from the records-search page. Its robots is CF-managed. Earlier notes found it holds "Monthly Civil Cases Filed" and "Foreclosure Sales By Year" reports, which are filings, not judgments. — [Collier records search](https://www.collierclerk.com/records-search/)
- Osceola posts `CivilMortgageForeclosuresWeb.pdf` and `AnimalCrueltyReportWeb.pdf` reports on `courts.osceolaclerk.com/reports/`. — [Osceola historical index page (links)](https://osceolaclerk.com/historical-records-index/)
- Brevard's "Download Court Related & Miscellaneous Reports" page is still linked. An earlier note found it goes to an SAP BusinessObjects login with a published shared username. — [Brevard reports](https://www.brevardclerk.us/services/reports/download-court-related-miscellaneous-reports/)
- The Alachua BBS lists "Civil, Criminal and Civil Traffic Cases" extracts at $30/month, and the account must be activated by the clerk. — [Alachua Clerk BBS](http://clerk-bbs.alachuaclerk.org/)
- A statewide subscription case search across all 67 counties exists through the E-Filing Portal (paid). — [Florida Bar News](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/)
- Civitek OCRS court search is linked by Bradford, Calhoun, Dixie, Gilchrist, Glades, Gulf, Hardee, Hendry, Holmes, Jefferson, Lafayette, Liberty, Madison, Marion, Nassau, Santa Rosa, Sumter and Wakulla. — [Civitek OCRS](https://www.civitekflorida.com/ocrs/county/)
- Search found no other Florida clerk publishing civil judgment CSVs. Hillsborough's civil bulk CSVs and Miami-Dade's and Broward's paid feeds are the only bulk civil sources it surfaced. — [Hillsborough public data files](https://www.hillsclerk.com/records-and-reports/public-data-files); [Miami-Dade commercial data](https://www.miamidadeclerk.gov/clerk/commercial-data-services.page)

### Inferences
- Florida judgments are recorded in Official Records as certified judgments (JUD/CCJ). Any OR index route would therefore also carry the judgment liens. A separate civil-court feed adds disposition detail but is not needed to find recorded judgment liens.

### Gaps
- Court-data subscription prices for the mid-size counties (Sarasota, Manatee, Seminole, Volusia, Escambia, Leon, Osceola) were not found. Their sites were walled or the search returned nothing.
- Civitek OCRS terms and rate limits were not read.

## Q5. Ranked BUILDABLE sources

### Takeaway
**No new BUILDABLE Florida source was found among the 55 counties.** The ranked BUILDABLE list for Florida is unchanged:

1. Hillsborough OR daily index plus civil bulk (loaded).
2. Putnam ORI history zips (loaded).
3. Hernando OR weekly index plus civil daily (loaded).
4. Citrus civil bulk export (loaded).

Next-best options, ranked for the owner to decide. None of these is BUILDABLE.

1. **Alachua Clerk BBS:** $30/month, account activation. Carries OR index extracts plus civil extracts, daily, weekly or monthly. This is the cheapest Florida bulk OR index found. — [Alachua BBS](http://clerk-bbs.alachuaclerk.org/)
2. **Citrus OR Subscription Service:** initial fee plus an annual fee; index and images from 1980. It would add OR coverage in a county whose civil data is already loaded. — [Citrus](https://www.citrusclerk.org/399/Subscription-Service)
3. **SEARCH-ONLY LandmarkWeb and Acclaim counties** with no CAPTCHA seen and no bot wall: Bay, Indian River, Levy, Martin, Monroe, St. Johns, Walton, Wakulla, Santa Rosa, Duval. Each needs its search disclaimer read first, since Citrus's instance of the same product bans automation.
4. **Other SEARCH-ONLY platforms:** Okaloosa (Tyler), Osceola (BrowserView, CAPTCHA risk), Sarasota (`secure` OR host), Volusia (no commercial resale), Taylor (DuProcess) and Franklin (Kofile).

### Cited Findings
- Loaded Florida sources and their adapters: `src/equity/adapters/fl/hillsborough_or.py`, `hernando_or.py`, `hernando_civil.py`, `putnam_or.py` and `citrus_civil.py`, per the earlier note `research_notes/Republished court judgment datasets/clerk_bulk_live.md`. — [Hernando data subscriptions](https://hernandoclerk.com/additional-services/subscribers/clerk-data-subscriptions/)
- The evidence for each option is in Q1 and Q2 above.

### Inferences
- In Florida, OR coverage pays off through paid feeds or ch. 119 bulk-extract requests, not scraping. Most mid-size counties either wall their search (Cloudflare, Akamai, CAPTCHA) or carry the vendor's anti-automation template.

### Gaps
- Whether the owner treats published shared credentials (Broward SFTP, Brevard SAP BO) or clerk-activated free accounts as allowed is still open.
- Whether ch. 119 extract requests to the SEARCH-ONLY counties would be cheaper than subscriptions was not explored, because sending requests was out of scope.
