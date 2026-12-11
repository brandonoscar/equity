# Southeast recorder and civil-judgment sweep: GA, NC, SC, AL, MS, TN, KY, VA, WV, AR, LA

Checked 2026-12-10. Method: web search to find each office's platform, then light live checks from this
container with an honest, non-browser user agent (`equity-records-survey/1.0 (non-browser research client;
robots-respecting)`): robots.txt, one landing page, and at most one small sample. Exceptions, stated for the
record: `www.fayettedeeds.com` got 6 requests (robots, home, search page, contact page, and the Daily
Notebook page twice, once to read it and once to save a copy for counting); `www.titlesearcher.com` got about
10 small page loads (home, pricing, robots, six state listing pages that all returned the same content). No
login, account, CAPTCHA, form submission, records request, email or payment was made. No search form was
submitted. No real person's name or address is copied here; samples are reduced to counts.

Earlier notes read first and not repeated (their verdicts stand unless a row says "rechecked"):
`Court judgment survey/south_atlantic.md`, `south_central.md`, `recorder_indexes.md`, `summary.md`;
`Recorder data records laws by state/mid_atlantic_southeast.md`, `south_central.md`; all of
`Republished court judgment datasets/` and `More free judgment sources/`. Already settled and skipped per the
brief: Wake NC Register of Deeds (Tyler Self-Service, SEARCH-ONLY), Shelby TN Register (HTTP 429), Arkansas
judiciary OPAD API (403 explicit deny), Fayette KY commissioner past sales (bot challenge), New Orleans code
hearing judgments (loaded).

Tags: **BUILDABLE** (free, no login, robots and terms allow a scripted fetch), **SEARCH-ONLY** (interactive
search; says what a scripted per-day search would need), **PAID** (price), **BLOCKED** (why), **NOT USEFUL**.

---

## 1. Per state: statewide land-records and court indexes

### Takeaway
None of the 11 states has a free, no-login statewide land-records index or civil-judgment file that a script may
load. Every statewide court system was already found BLOCKED or PAID on 2026-12-07 and nothing changed on recheck.
The statewide land-records systems are paid (GA GSCCCA, VA SRA), or free but behind an account (LA eClerks LA).
Kentucky now has a statute (KRS 65.032) that requires every county clerk to run an online portal, priced at cost.

### Cited Findings

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| GA | GSCCCA real estate, lien, UCC, PT-61 indexes (all 159 superior court clerks) | https://www.gsccca.org/ | deeds, security deeds, liens incl. fi.fa./judgments, lis pendens, UCC | liens since 2004 | per-user web search | terms ban robots and compiling ("legal action ... civil, criminal and injunctive") | $14.95/mo Regular, $29.95/mo Premium, $5 single-use; free only on clerk-office terminals | PAID + BLOCKED | Settled 2026-12-07 ([south_atlantic.md](../Court%20judgment%20survey/south_atlantic.md)); not re-fetched |
| GA | Statewide court e-access (re:SearchGA, PeachCourt and others) | https://georgiacourts.gov/eaccess/ | civil cases | varies | vendor portals | "must have an account to search" | free/paid accounts | BLOCKED (account) | Settled 2026-12-07 |
| NC | NC eCourts Portal (Tyler Odyssey); judgment docket incl. mechanic's liens | https://portal-nc.tylertech.cloud/Portal/ | civil cases, judgments, claims of lien | statewide since rollout | search | AWS WAF CAPTCHA; nccourts.gov terms "noncommercial use" | free | BLOCKED | Settled 2026-12-07 |
| NC | NCAOC RPA extracts | https://www.nccourts.gov/services/remote-public-access-program/rpa-civil-extracts | civil extract = federal tax liens only | historical + weekly | licensed file | licence + $5,000 bond | $2,355 historical; $365/mo weekly; $495 setup | PAID | No civil-judgment extract; settled |
| NC | Recorders | — | — | — | — | — | — | none statewide | 100 county registers of deeds; see section 2 |
| SC | SC Judicial Public Index (judgments enrolled here) | https://publicindex.sccourts.org/ | civil index, judgments | county by county | search | sccourts.org robots `Disallow: /`; scraping ban; Rule 610 bars commercial bulk | free | BLOCKED | Settled 2026-12-07 |
| SC | Recorders | — | — | — | — | — | — | none statewide | 46 county ROD/clerk offices; see section 2 |
| VA | GDC Online Case Information; OCIS 2.0 | https://eapps.courts.state.va.us/gdcourts/landing.do | warrants in debt, judgments | statewide | search | GDC verification-code CAPTCHA; OCIS terms ban "automated scripting" and data mining; Va. Code 16.1-69.54:1(C) strips names from bulk | free | BLOCKED | Settled 2026-12-07 |
| VA | Secure Remote Access (SRA) to circuit-court land records, now at `risweb.vacourts.gov/jsra` | https://www.courts.state.va.us/online/sra/home | deeds, deeds of trust, judgment lien docket, releases (per clerk) | per clerk | per-clerk subscription; images only for subscribers "authorized by individual Clerks" | courts.state.va.us robots allows (`User-agent: *` with only asset Allow lines, checked 2026-12-10); Va. Code 17.1-279 says remote access "shall be by paid subscription service" | per clerk; 17.1-276 caps the convenience fee (earlier note: up to $2 per transaction plus image fee) | PAID | Live page checked 2026-12-10 ([SRA](https://www.courts.state.va.us/online/sra/home); [§ 17.1-279](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-279/); [§ 17.1-276](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-276/)) |
| WV | Magistrate Court Case Record Search; WVPASS circuit records | https://mcrsearch.courtswv.gov/ | civil cases, judgments | statewide | search | "CaptchaEntry" gate, 30-row cap; WVPASS needs registration | free | BLOCKED | Settled 2026-12-07 |
| WV | Recorders | — | — | — | — | — | — | none statewide | 55 county clerks; see section 2 |
| KY | KCOJ / KYeCourts public records; CourtNet 2.0 | https://kcoj.kycourts.net/ | civil cases | statewide | search | robots `User-agent: * / Disallow: /`; CourtNet for justice community only | free / AOC $25 per record report | BLOCKED | Settled 2026-12-07 |
| KY | KRS 65.032 county-clerk online portals (statutory, per county) | https://apps.legislature.ky.gov/law/statutes/statute.aspx?id=54154 | all recorded instruments | deeds, HOA liens, bail bonds online by 2024-06-30; leases, POAs, land contracts, wills etc. from 1966 by 2026-06-30 | each clerk's own portal | fees "shall not exceed the actual cost of providing and maintaining the portal" | at cost (varies) | statute, not a source | Per search summary of the statute ([Justia 65.032](https://law.justia.com/codes/kentucky/chapter-65/section-65-032/)); a 2021 bill (HB 151) to make access free was not enacted |
| TN | No statewide court or recorder index | — | — | — | — | T.C.A. 10-7-123: remote access must be offered to all payers at a uniform cost-based fee | county subscriptions ($40-$50/mo) | none statewide | See section 2 |
| AL | Alacourt (statewide trial courts) | https://www.alacourt.com/ | civil cases, judgments | statewide | pay per search | — | ~$9.99 per search | PAID | Settled 2026-12-07 |
| AL | Recorders | — | — | — | — | local acts let probate judges sell index data (Mobile, Elmore) | — | none statewide | 67 probate judges; see section 2 |
| MS | Mississippi Electronic Courts (MEC) | https://www.pamecapps.mec.ms.gov/onlinereg/main.do | circuit, chancery, county civil dockets | varies | login | terms bar "automated process" | $10/yr + $0.20/page | PAID + BLOCKED | Settled 2026-12-07 |
| MS | Recorders | — | — | — | — | — | — | none statewide | 82 chancery clerks; see section 2 |
| AR | ARCourts OPAD case search | https://caseinfo.arcourts.gov/opad | civil cases, dockets | statewide | API | anonymous call: 403 explicit deny; AO 19 governs bulk | free / AO 19 request | BLOCKED | Settled per brief |
| AR | Recorders | — | — | — | — | — | — | none statewide | 75 circuit clerks; see section 2 |
| LA | eClerks LA (LCRAA statewide portal) | https://www.eclerksla.com/ | land records (mortgage, conveyance), marriage, civil index | per parish | home page says "Statewide Portal FREE - Quickly locate Land Records, Marriage Licenses, and Civil Information", but `/eclerks/statewideportal` redirects to an account login ("Register as a new user") | robots `User-Agent: * / Allow: /` (checked 2026-12-10) | free account; images by parish subscription | BLOCKED (login) | Live check 2026-12-10 ([eClerks LA](https://www.eclerksla.com/home)). R.S. 13:754 required every district clerk on the portal by 2026-01-01 ([R.S. 13:754](https://legis.la.gov/Legis/Law.aspx?d=78062)). Act 446 of 2026 (HB 916) adds a $5 fee under 13:754(F)(3) effective 2027-01-01 to 2029-08-01 per its digest; whether it applies to searches or recordings was not confirmed ([digest search result](https://www.legis.la.gov/Legis/ViewDocument.aspx?d=1484464)) |

- Rechecked 2026-12-10: no statewide court system in the 11 states has changed status since the 2026-12-07 survey; the rows above marked "Settled" were not re-fetched, per the brief — [south_atlantic.md](../Court%20judgment%20survey/south_atlantic.md); [south_central.md](../Court%20judgment%20survey/south_central.md)
- VA: Fairfax Circuit Court's CPAN (case information, land development, assessment) costs "a flat rate of $50.00 ... per month, per authorized Subscriber", invoiced quarterly — [CPAN user agreement](https://myffx.fairfaxcounty.gov/circuit/sites/circuit/files/Assets/Documents/PDF/cpan-user-agmt.pdf) (search summary; PDF not fetched)
- VA: Alexandria lets SRA be paid through VJOPS with a 4% convenience fee — [Alexandria](https://www.alexandriava.gov/go/7915) (search summary)

### Inferences
- The only statewide shortcut worth money in the region is still GSCCCA (one subscription covers 159 Georgia counties, liens since 2004), but its terms forbid robots, so even a paid account does not make it loadable by script.
- Kentucky's KRS 65.032 means every KY clerk now has to expose recorded instruments online at cost. That is why KY is the one state where a free county page turned up (Fayette, section 2); other KY counties chose subscription vendors (eCCLIX, Courthouse Computer Systems).
- The eClerks LA "FREE" statewide portal is free only after creating an account, which our rules exclude.

### Gaps
- The text of Act 446 (LA, 2026) was not read; the scope of the $5 fee is unknown.
- VA SRA per-clerk prices were not collected beyond Fairfax ($50/month) and the statutory cap.
- GSCCCA was not re-fetched; any 2026 price change is unverified.

---

## 2. Per big county/parish: platform, open index pages, robots/terms, cost

### Takeaway
Of about 40 county recorder and clerk offices looked at (about 25 live, the rest by search only), one has a free, no-login, GET-able daily list of
everything recorded: **Fayette County KY (Lexington), the BIS "Daily Notebook"**, which carries instrument type
(deed, mortgage, release, assignment, judgment lien, federal/state tax lien, mechanic's lien, lis pendens), book
and page, recording time and party names. A handful more offer guest searches by record date and document type
(Horry SC and DeSoto MS on AcclaimWeb, Rankin MS on DuProcess) that a scripted per-day search could use but which
are search portals. The rest need a login, a subscription, or sit behind robots rules, reCAPTCHA or a bot
challenge.

### Cited Findings

Per-state county table (checked 2026-12-10 unless marked "prior").

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| KY | **Fayette County Clerk: BIS "Daily Notebook"** | https://www.fayettedeeds.com/nontemp.php | every instrument recorded today: DEED, MORTGAGE, RELEASE, ASSIGNMENT/MORT, AGREEMENT TO DEED/MTG, FED LIEN, FED TAX RELEASE, LIS PENDENS, MECHANICS LIEN, ENC RELEASE, ORDER, etc. | today only (page header "Last update: December 10, 2026 02:56:30 PM") | one GET, HTML table; columns Recording Date, Recording Time, Instrument Code, Book Code, Book#, Page#, Last Name, First Name, Image; grantees shown in red | robots.txt 404 (no rules); no terms page on the host; the only terms seen are Google reCAPTCHA terms on the contact form; no login, no CAPTCHA on this page | free | **BUILDABLE** | Sample 2026-12-10 (through 2:56 pm): 398 party rows, 145 instruments: 33 DEED, 24 MORTGAGE, 16 RELEASE, 14 AGREEMENT TO DEED, 11 MORT W/ASSIGNMT, 6 AGREEMENT TO MTG, 5 FED LIEN, 4 ASSIGNMENT/MORT, 3 LIS PENDENS, 2 FED TAX RELEASE, 1 MECHANICS LIEN and others. Book codes DB 63, MB 42, RB 20, EB 8. No amount, no parcel ID |
| KY | Fayette County Clerk: BIS land records search | https://www.fayettedeeds.com/landrecords/index.php | full instrument list incl. JUDGEMENT LIEN, STATE TAX LIEN, CHILD SUPP LIEN OUT OF STATE, LOCAL CTY LIEN, MECHANICS LIEN, LIS PENDENS, MORTGAGE, RELEASE, ASSIGNMENT/MORT, DEL TAX RELEASE, CERT DEL ASSIGN | 1990 to present per press report ([Herald-Leader via Yahoo](https://news.yahoo.com/fayette-county-land-records-deeds-171434542.html)); old index books 1794-1903 as images | POST form (`searchType=davidson`), filters: grantor/grantee, address, instrument #, book/page, **"Recorded Between" begin/end date**, consideration range, instrument groups/types; "Land record searches are limited to 1000 individual records"; "Instruments Verified Through: 2:56 pm on 12/10/2026" | as above | free | SEARCH-ONLY | A scripted per-day search (one date, one instrument group such as MTG, REL, LIEN) would stay under the 1,000 cap and could backfill history; it needs a POST per day per group, so owner decision. Detail pages exist (`index.php?searchType=details&inst_num=...` in the page script) |
| KY | Jefferson County Clerk (Louisville), BIS | https://search.jeffersondeeds.com/ | land records, tax liens | since Aug 1984 ([clerk page](https://jeffersoncountyclerk.org/on-line-land-records/)) | redirects to `login.php` ("Enter your username and password ... Create New Account") | robots `User-agent: * / Disallow:` (allows) | account (price not seen) | BLOCKED (login) | |
| KY | Kenton County Clerk | https://www.kentondeeds.com/ | land records | — | redirects to `authorize.courthousecomputersystems.com` login ("access your subscription"), page carries CAPTCHA markup | robots 404 | subscription | BLOCKED (login + CAPTCHA) | Vendor Courthouse Computer Systems |
| KY | eCCLIX counties (Boone, Campbell, Daviess, Warren, Oldham, McCracken, Madison, Scott and 76 more) | https://ecclix.com/ECCLIXWhatAvailable.aspx | land records | per county | login; residents' free account in some counties (Scott); non-subscriber public searches limited to 5 per day (Scott, Oldham, Butler) | ecclix.com robots 404; has Terms of Service | subscription | PAID / BLOCKED (login) | Live list 2026-12-10 shows 84 counties; [Scott Co. clerk](https://scottcountyclerk.ky.gov/services/public-records/) |
| TN | Davidson Register of Deeds (Nashville) | https://www.nashville.gov/ (old Internet Services page now 404) | land records | — | subscription | — | $50/month first user, $25/month each extra user (search summary of the county page) | PAID | prior note said $50/month too |
| TN | Hamilton Register of Deeds (Chattanooga) | https://register.hamiltontn.gov/OnlineRecordSearch/Home/Welcome.aspx | land records | — | password after payment | — | $50/month ("The $50 fee must be paid before passwords are distributed") | PAID | search summary |
| TN | Knox Register of Deeds | https://rod.knoxcounty.org/internet-service-subscription/ | land records | — | subscription | — | $40/month + $25 setup (prior) | PAID | prior note |
| TN | Shelby Register | https://register.shelby.tn.us/ | land records | — | search | HTTP 429 (prior) | free | BLOCKED / SEARCH-ONLY | settled |
| TN | Wilson Register of Deeds (BIS) | https://search.wilsondeeds.com | land records | — | accounts + monthly subscription (2019 notice); `nontemp.php` 404 | robots 404 | subscription (amount not read) | PAID | |
| TN | Rutherford, Williamson | https://rutherfordcountytn.gov/rod-title-search | land records | — | Rutherford links out to an external system; Williamson listed as subscription by directories | — | unverified | unverified | gap |
| NC | Mecklenburg Register of Deeds (Aumentum/Manatron) | https://meckrod.manatron.com/ | index 1990-present; images 1763-1990 ([county page](https://deeds.mecknc.gov/services/real-estate-records)) | 1763- | disclaimer click-through, then search | **robots `User-agent: * / Disallow: /`**; deeds.mecknc.gov robots is Cloudflare-managed (`Content-Signal: search=yes,ai-train=no,use=reference`, ClaudeBot disallowed) | free | BLOCKED (robots) | |
| NC | Forsyth Register of Deeds | https://www.forsythdeeds.com/ | land records | — | meta-refresh to disclaimer, then a name-search form (`forsythNameSearch.php`) | robots 404; disclaimer is a no-warranty notice, no automation clause | free | SEARCH-ONLY (name search only) | A per-day script would need a date or instrument search, which was not seen |
| NC | Guilford Register of Deeds (vendor i3 Verticals / BIS) | https://www.guilfordcountync.gov/online-records-services-notice | land records | — | public search host not found from the county pages; a BIS change log mentions a "Not Temp" button (the same Daily Notebook feature as Fayette) ([notice PDF](https://www.guilfordcountync.gov/notice-bis-online-publicpdf/open)) | — | free (directory claim) | unverified | Outage notice from 2026-01-21. Worth one follow-up to find the host and test its `nontemp` page |
| NC | Durham Register of Deeds | https://dconc.gov/Register-of-Deeds/Real-Estate-Records/Online-Public-Records-Search | land records | — | search | dconc.gov robots disallows all crawlers (repo [blocked-alternatives.md](../../docs/sources/blocked-alternatives.md)) | free | BLOCKED (robots) | prior |
| NC | Cumberland Register of Deeds | https://www.ccrod.org/ | land records | — | "Records Search" behind a disclaimer and "First Time User" page; platform not identified | robots `User-agent: * / Disallow:` (allows) | free | SEARCH-ONLY (unverified) | |
| NC | Buncombe Register of Deeds | https://buncombecounty.org/governing/depts/register-of-deeds | deeds back to the late 1700s (county page) | 1700s- | online lookup | not checked | free | unverified | gap |
| SC | Charleston ROD Day Book | https://roddaybook.charlestoncounty.gov/ | real-time list: record date/time, maker, recipient, instrument type (Deed/Mortgage/Misc., UCC/Lien, Plat), book-page | current only: "Effective November 3, 2025, you will not have access to previous recordings on the Day Book!" | search form with a hidden `searchEntity.reCaptchaToken` field (reCAPTCHA Enterprise) | `.gov` robots 404; the `.org` host (`rod.charlestoncounty.org/robots.txt`) answered "You are blocked from accessing this Web page" | free | BLOCKED (reCAPTCHA) | Document index from 1978 ([county search result](https://www.charlestoncounty.org/departments/rod/faqs.php)) |
| SC | Charleston Clerk of Court Day Book (court filings, judgments enrolled with the clerk) | https://cocdaybook.charlestoncounty.gov/ | court filings | — | search; page carries captcha markup | robots 404 | free | BLOCKED (CAPTCHA, not fully verified) | |
| SC | Horry ROD (Myrtle Beach) on AcclaimWeb | https://acclaimweb.horrycounty.org/AcclaimWeb | official records | — | "Welcome Guest"; search by Name, Book/Page, Legal, **Document Type**, Consideration, **Record Date**; cookies and disclaimer acceptance required | robots 404; disclaimer is no-warranty only, no automation clause seen | free index; image redaction removal on purchase | SEARCH-ONLY | A per-day script needs: accept disclaimer (cookie), submit Record Date + Document Type criteria, read the results grid; result caps not tested |
| SC | Greenville ROD | https://www.greenvillecountysc.gov/rod/ | — | — | — | proxy CONNECT 502 (unreachable from here) | — | unverified | |
| SC | Richland ROD | — | — | — | "Inquiry Systems ... requires subscription" (directory, unverified) | — | — | PAID (unverified) | |
| SC | Lexington ROD | https://lex-co.sc.gov/register-deeds | data 1984-08-01-, images 1997-01-01- (county page, search summary) | 1984- | online search | not checked | free | unverified | |
| VA | Fairfax Circuit Court CPAN | https://www.fairfaxcounty.gov/circuit/online-services/court-public-access-network | land records, civil and criminal case info | — | login | subscriber agreement | $50/month per subscriber | PAID | |
| VA | Other circuit clerks (Virginia Beach, Prince William, Loudoun, Henrico, Chesterfield, Chesapeake, Norfolk, Richmond) | https://www.courts.state.va.us/online/sra/home | land records | — | SRA subscription per clerk; Prince William has its own "land records online" page ([pwcva.gov](https://www.pwcva.gov/department/circuit-court/land-records-online)) | Va. Code 17.1-279 | per clerk | PAID | Repo already loads Norfolk transfers and Fairfax / Virginia Beach sales |
| WV | Monongalia County Clerk | https://searchrecords.monongaliacountyclerk.com/ | deeds, liens | — | redirects to `reCAPTCHA.aspx` (even `/robots.txt` returns the reCAPTCHA "Access Denied" page) | robots unreadable | free | BLOCKED (reCAPTCHA) | |
| WV | Berkeley County Clerk "Electronic Record Search" | https://berkeleywv.org/541/Electronic-Record-Search | deeds 1945-, deeds of trust 1918-, **liens & judgments 1998-**, releases 1992- | 1918- | account | — | "User Fee: $15.00 per Month" | PAID ($15/mo) | |
| WV | Kanawha, Cabell, Wood, Putnam, Jefferson | https://kanawha.us/county-clerk/ ; https://www.jeffersoncountywv.org/county-government/elected-officials/document-inquiry-system | — | — | Kanawha clerk page reachable, no online land search found; Jefferson has a "Document Inquiry System"/public research portal (not tested); Putnam launched a portal (GovTech, not checked) | — | — | unverified | gap |
| AL | Jefferson County Probate (Birmingham, Bessemer) on Landmark Web | https://landmarkweb.jccal.org/LandmarkWeb/Home/Index | land records, public filings | — | "Log On"; county text: "Subscribers to the Landmark Web service have access"; a directory says free registration | robots 404; Incapsula marker on page | free registration or subscription (unclear) | BLOCKED (account) | |
| AL | Mobile County Probate on Landmark WEB | https://probate.mobilecountyal.gov/records-search | real property 1813-present | 1813- | "register and search the Land Records index remains FREE"; images $0.10/page | robots `Allow: /` (except `/tools/`) | free account | BLOCKED (login) | |
| AL | Madison, Baldwin, Montgomery, Shelby, Tuscaloosa probate | — | — | — | not located or not checked; Montgomery lists a $5 real-property index fee (prior) | — | — | unverified | gap |
| MS | Harrison Chancery Clerk (DuProcess Web Inquiry) | https://landrecords.co.harrison.ms.us/DuProcessWebInquiry/ | land records | online since 2021-09-20 | — | HTTP 403 Cloudflare "Just a moment..." challenge | free index (directory) | BLOCKED (bot challenge) | Gulfport/Biloxi |
| MS | Rankin Chancery Clerk (DuProcess Web Inquiry) | https://www2.rankincounty.org/DUPROCESSWEBINQUIRY | deeds, deeds of trust, construction liens, federal tax liens, lis pendens | — | accept terms, then search by name, **begin/end date, "Recently Filed" last 7/30/90 days, instrument type**, parcel ID, consideration; Login/Subscriptions for images | robots 500 (unreadable); terms: index "not official", user agrees to indemnify; no automation clause seen | free index | SEARCH-ONLY | Per-day script needs: accept terms, query date + instrument type via the jqGrid search, read JSON grid |
| MS | DeSoto Chancery Clerk (AcclaimWeb) | https://landrecords.desotocountyms.gov/acclaimweb | official records + non-indexed search | — | guest search by Name, **Record Date**, Book/Page, Document Type, legal; disclaimer | robots 404; no-warranty disclaimer | free | SEARCH-ONLY | DeSoto circuit civil records need a Delta Computer Systems subscription (directory) |
| MS | Hinds, Madison, Jackson | — | — | — | not checked | — | — | unverified | gap |
| AR | Pulaski Circuit Clerk (Little Rock) | https://pulaskiclerkar.gov/departments/real-estate/ | deeds, mortgages, liens, leases | — | "Search real estate records" link; new land-records system from 2026-10-05; free Property Fraud Alert | robots `Crawl-delay: 10`, disallows site search only | — | unverified | search host not identified |
| AR | Benton Circuit Clerk (BIS) | https://www.bentoncircuitclerk.com/search-records/ | deeds 1945-, mortgages 1970-, **judgments 1992-** (images 1970-), liens 2002-, lis pendens 2007-, UCC 2002- | 1945- | "Create Search Account"; billing via BIS Online Services | site robots allows | account; images paid | BLOCKED (login) | |
| LA | East Baton Rouge Clerk Connect | https://www.ebrclerk.com/online-access | civil, family, probate, criminal, mortgage, conveyance, UCC | — | subscription | robots disallows `/search`, `/api/` | 24-hour $20; 30-day $65; 12-month $780; +$25/month per extra; copies $0.60/page | PAID | |
| LA | Caddo Clerk (Shreveport) | https://www.caddoclerk.com/web-inquiry/web-access-accounts/ | land, civil | — | web access accounts; site links "FREE RECORD SEARCH (eClerk)" (the statewide login portal) | Cloudflare-managed robots | $20/day; $50/month (2026 court-costs page, search summary) | PAID | |
| LA | Jefferson (JeffNet), Lafayette, Orleans CDC, St. Tammany | — | — | — | JeffNet $100 setup + $50/month; Lafayette $10/day, $25/month, $300/year (prior); Orleans CDC and lcraa.org unreachable (prior and today: lcraa.org CONNECT 502) | — | — | PAID | St. Tammany online price not found |

- Fayette KY Daily Notebook live content and counts: fetched 2026-12-10 — [Daily Notebook](https://www.fayettedeeds.com/nontemp.php); search page and instrument list — [land records search](https://www.fayettedeeds.com/landrecords/index.php); footer "Software service provided by Business Information Systems" — [fayettedeeds.com](https://www.fayettedeeds.com/)
- Fayette land records are free online, 1990 to present — [Lexington Herald-Leader via Yahoo](https://news.yahoo.com/fayette-county-land-records-deeds-171434542.html) (search summary)
- Kentucky judgment liens are on the clerk's instrument list as "JUDGEMENT LIEN" (Fayette search page, 2026-12-10) — [Fayette search](https://www.fayettedeeds.com/landrecords/index.php)
- Rankin MS search panel and terms text — [Rankin Official Records Inquiry](https://www2.rankincounty.org/DUPROCESSWEBINQUIRY)
- Horry SC guest search menu and disclaimer — [Horry AcclaimWeb](https://acclaimweb.horrycounty.org/AcclaimWeb)
- DeSoto MS guest search menu and disclaimer — [DeSoto AcclaimWeb](https://landrecords.desotocountyms.gov/acclaimweb); county page link — [DeSoto Land Records](https://desotocountyms.gov/674/Land-Records)
- Charleston SC Day Book form fields and the Nov 3, 2025 notice — [ROD Day Book](https://roddaybook.charlestoncounty.gov/)
- Berkeley WV price and history — [Electronic Record Search](https://berkeleywv.org/541/Electronic-Record-Search)
- EBR LA prices — [EBR Online Access](https://www.ebrclerk.com/online-access)
- Benton AR coverage table and BIS billing — [Benton Circuit Clerk](https://www.bentoncircuitclerk.com/search-records/)
- Mecklenburg NC robots `Disallow: /` — [meckrod.manatron.com/robots.txt](https://meckrod.manatron.com/robots.txt)

### Inferences
- Fayette's Daily Notebook is a same-day snapshot, so a loader has to run once each business day after the office closes (the sample was last updated at 2:56 pm and the office kept adding rows). Missed days can be filled later only through the land-records search (SEARCH-ONLY, owner decision).
- The Notebook has no amount and no parcel ID. In KY that is a real limit: the repo's Lexington parcel layer has no owner names (`config/coverage_notes.yaml`), so rows would match by name to debtors, not to parcels. Deed grantees would at least give a fresh owner-of-record signal; JUDGEMENT LIEN, FED LIEN and STATE TAX LIEN rows give senior/junior lien signals; MORTGAGE, ASSIGNMENT and RELEASE rows show encumbrances opening and closing.
- AcclaimWeb (Horry, DeSoto) and DuProcess (Rankin) both offer the per-day "record date + document type" query a loader needs, with only a no-warranty disclaimer. They are still interactive search portals, so they belong on the owner-decision list, not the build list.
- The "free online records" claims in aggregator directories were wrong more often than right: Jefferson KY, Mobile and Jefferson AL, Benton AR and eClerks LA are free only after creating an account.

### Gaps
- Not located or not tested: Guilford NC public host (BIS "Not Temp"), Buncombe NC, Greenville SC (proxy 502), Richland SC, Lexington SC, Kanawha, Cabell, Wood, Putnam and Jefferson WV, Madison, Baldwin, Montgomery, Shelby and Tuscaloosa AL, Hinds, Madison and Jackson MS, Washington, Sebastian and Faulkner AR, Pulaski AR's new search host, Rutherford and Williamson TN, St. Tammany LA online price.
- Georgia county clerks were not checked individually; earlier notes say they index through GSCCCA.
- AcclaimWeb and DuProcess result caps and the exact search endpoints were not tested (no form was submitted).

---

## 3. Republished datasets for these states

### Takeaway
Nothing new and usable. virginiacourtdata.org is unchanged (anonymized, through 2024). Southeastern eviction
projects publish anonymized or aggregate data, with raw or case-level data only by request or data-sharing
agreement.

### Cited Findings
- virginiacourtdata.org, rechecked 2026-12-10: "All cases heard through the end of 2024 have been added." Files are "Anonymized: Case numbers, names, and dates of birth have been removed"; un-anonymized data needs an account and a request. Robots 404. Tag NOT USEFUL (no names); already covered — [virginiacourtdata.org](https://virginiacourtdata.org/); earlier: [github_and_data_repos.md](../Republished%20court%20judgment%20datasets/github_and_data_repos.md)
- Georgia Tech Southeastern Evictions Data Collective (Atlanta, Macon, Savannah): "tract level and anonymized case level data APIs are freely available; raw data is available upon request." Tag NOT USEFUL (anonymized) / request — [SEDC](https://sites.gatech.edu/planningproperty/research-areas-2/southeastern-evictions-data-collective)
- Georgia has no statewide eviction filing data, per the Georgia courts' eviction policy report — [Georgia Eviction Policy Report](https://assets.georgiacourts.gov/2/wp-content/uploads/2024/11/19110418/Georgia-Eviction-Policy-Report.pdf) (search summary)
- Innovate Memphis runs a dataset that "monitors eviction court cases in Shelby County, Tennessee, handled by the General Sessions Civil Court, updated frequently" (listed by Eviction Lab); its contents, names and licence were not verified — [Eviction Lab acknowledgements](https://evictionlab.org/eviction-tracking/acknowledgements/)
- LSC Civil Court Data Initiative publishes county eviction trends (e.g., Shelby TN) and offers case-level data only under data-sharing agreements — [LSC Shelby](https://civilcourtdata.lsc.gov/data/eviction/tennessee/shelby/); [LSC FAQ](https://civilcourtdata.lsc.gov/about/faq)
- Eviction Lab reports it could not find a judicial-branch contact in Tennessee, Louisiana and South Carolina — [Eviction Lab 50-state request](https://evictionlab.org/we-made-a-simple-eviction-data-request-to-all-50-states-this-is-what-we-learned/) (search summary)
- Already covered earlier and not repeated: Debt Collection Lab / January Advisors VA files (anonymized), VirginiaJusticeData (criminal), GitHub Atlanta eviction scrapers (code only) — [github_and_data_repos.md](../Republished%20court%20judgment%20datasets/github_and_data_repos.md)

### Inferences
- The republished route is closed for named civil judgments in all 11 states; the only remaining named sources are the official ones in sections 1-2.

### Gaps
- The Innovate Memphis dataset's host, fields and licence were not found; worth one check if Shelby County eviction judgments matter.

---

## 4. Vendor platforms covering the long tail

### Takeaway
The long tail runs on a few vendors. Only BIS has shown a free, no-login daily list (Fayette's Daily Notebook), and
only where the county has chosen free public access; BIS's own aggregator (Titlesearcher) and most BIS county
sites are paid or need accounts. Every other vendor seen is login, subscription, or search-only.

### Cited Findings

| Vendor / platform | States and counties seen | Access rules | Cost | Tag |
|---|---|---|---|---|
| BIS (Business Information Systems, Piney Flats TN; "The Registry") county sites | KY Fayette (free, Daily Notebook), KY Jefferson (login), AR Benton (account), TN Wilson (subscription), NC Guilford (host not found; has "Not Temp"); vendor says it serves TN, NC, SC, AR, KY and VA | per county: free public, account, or subscription; Fayette has robots 404 and no terms | per county | BUILDABLE only for Fayette's Daily Notebook; others BLOCKED/PAID — [BIS](https://bisonline.com/?p=5239) |
| Titlesearcher.com (BIS aggregator) | AR, KY, NC, SC, TN, VA counties | subscription by county tier (population, years of data); pay-per-copy account from a $5 deposit; images $2.00-$3.00 each; robots.txt is a Cloudflare content-signal file | tiered monthly (amounts not shown in page text) | PAID — [pricing](https://www.titlesearcher.com/pricingpage.php) |
| eCCLIX (Software Management LLC) | 84 KY counties | login; 5 free searches/day for non-subscribers in some counties; residents' free account in some | subscription | PAID / BLOCKED (login) — [eCCLIX coverage](https://ecclix.com/ECCLIXWhatAvailable.aspx) |
| Courthouse Computer Systems | KY Kenton | login portal with CAPTCHA; "New user? Contact your local Register of Deeds or County Clerk" | subscription | BLOCKED — [CCS portal](https://authorize.courthousecomputersystems.com/) |
| US Title Search Network | TN (e.g., Blount, Overton) | subscription | not published | PAID — [Blount County](https://blounttn.gov/1685/Online-Services) |
| Harris Recording Solutions AcclaimWeb | SC Horry, MS DeSoto | guest search by record date and document type after a disclaimer | free index | SEARCH-ONLY |
| DuProcess Web Inquiry | MS Rankin (guest search), MS Harrison (Cloudflare challenge) | accept terms; date range, "Recently Filed", instrument type | free index; images by subscription | SEARCH-ONLY / BLOCKED |
| Landmark Web (Pioneer) | AL Jefferson, AL Mobile | registration or subscription | free registration (Mobile) | BLOCKED (login) |
| Aumentum / Manatron | NC Mecklenburg | robots `Disallow: /` | free | BLOCKED |
| Delta Computer Systems | MS (about 10 counties in 2002; Covington, Bolivar recent) | DeSoto circuit civil needs a Delta subscription (directory) | subscription | PAID (unverified) — [Vicksburg Post](https://www.vicksburgpost.com/?p=438395); [RDS Covington](https://www.revolutiondatasystems.com/success-story-covington-county-chancery-clerk) |
| Clerk Connect | LA East Baton Rouge | subscription | $20/day to $780/year | PAID |
| eClerks LA (LCRAA) | LA all parishes | free account required; parish subscriptions for images | free account | BLOCKED (login) |
| GSCCCA | GA all counties | subscription; robots banned by terms | $14.95-$29.95/month | PAID + BLOCKED |
| VA SRA / CPAN | VA circuit clerks | per-clerk subscription by statute | e.g., Fairfax $50/month | PAID |
| Tyler Self-Service | NC Wake | disclaimer + session search | free | SEARCH-ONLY (settled) |

### Inferences
- If more free BIS county sites exist, each would likely carry the same `nontemp.php` Daily Notebook. The ones checked so far are free only in Fayette; Wilson TN's `nontemp.php` returned 404 behind a subscription site. Finding Guilford NC's public host is the one concrete follow-up.
- In KY the vendor choice decides access: Fayette (BIS, free), Jefferson (BIS, login), Kenton (CCS, login), and 84 counties on eCCLIX (subscription).

### Gaps
- No complete list of BIS public county sites was found; Titlesearcher's state pages render their county lists by script, so the page text did not list them.
- Titlesearcher's tier prices are in the page layout but the dollar figures did not appear in the extracted text.

---

## 5. Ranked BUILDABLE sources (and the near-misses)

### Takeaway
One new BUILDABLE source in the 11 states: the Fayette County KY Daily Notebook. Everything else is
SEARCH-ONLY (owner decision), PAID or BLOCKED. Earlier BUILDABLE finds in these states (Pulaski AR CivilView
sheriff sales, Knox TN civil sessions dockets, Fayette KY upcoming commissioner sales) stand as listed in
`Court judgment survey/south_central.md`.

### Cited Findings

**BUILDABLE**

1. **`ky.fayette.recorder_daily_notebook`** — Fayette County Clerk (Lexington KY), BIS Daily Notebook.
   - URL: https://www.fayettedeeds.com/nontemp.php (one GET, HTML table, today's recordings only)
   - Fields: recording_date, recording_time, instrument_code, book_code, book, page, last_name, first_name, image flag; grantee rows styled red (page legend "Grantees are in red")
   - Volume: 145 instruments / 398 party rows by 2:56 pm on 2026-12-10
   - Debt-relevant codes seen or listed: MORTGAGE, MORT W/ASSIGNMT, ASSIGNMENT/MORT, RELEASE, ENC RELEASE, FED LIEN, FED TAX RELEASE, STATE TAX LIEN, JUDGEMENT LIEN, MECHANICS LIEN, LIS PENDENS, CHILD SUPP LIEN OUT OF STATE, LOCAL CTY LIEN, DEL TAX RELEASE, CERT DEL ASSIGN
   - Robots: `/robots.txt` 404 (no rules). Terms: none on the host beyond Google reCAPTCHA terms on the contact form. No login, no CAPTCHA on the page.
   - How: snapshot once each business day after close (e.g., 6 pm ET), key instruments on (book_code, book, page), group party rows, take role from the red style.
   - Limits: no amount, no parcel ID, no legal description; history only via the search page.
   - Source: live fetch 2026-12-10 — [Daily Notebook](https://www.fayettedeeds.com/nontemp.php)

**Near-misses for the owner (SEARCH-ONLY; scripted per-day search possible, each needs a decision on portal use)**

2. Fayette KY land records search — date range + instrument type, 1,000-record cap, free, no login; backfill from 1990 — [search](https://www.fayettedeeds.com/landrecords/index.php)
3. Horry SC AcclaimWeb — guest Record Date / Document Type search; disclaimer, cookies — [Horry](https://acclaimweb.horrycounty.org/AcclaimWeb)
4. DeSoto MS AcclaimWeb — guest Record Date search and non-indexed search — [DeSoto](https://landrecords.desotocountyms.gov/acclaimweb)
5. Rankin MS DuProcess — accept terms; date range, "Recently Filed" 7/30/90 days, instrument type — [Rankin](https://www2.rankincounty.org/DUPROCESSWEBINQUIRY)
6. Cumberland NC — robots allows all; search platform behind a disclaimer not identified — [ccrod.org](https://www.ccrod.org/)

**Cheapest paid routes seen (for an owner budget decision)**
- Berkeley WV $15/month (liens & judgments from 1998); Knox TN $40/month + $25; Davidson TN and Hamilton TN $50/month; Fairfax VA CPAN $50/month; EBR LA $65 per 30 days or $780/year; Caddo LA $50/month; GSCCCA GA $14.95-$29.95/month (but its terms ban robots).

### Inferences
- The yield is thin: one county page among 11 states. The other recorder routes in the region are paid or account-gated, and the courts are closed, so for named judgments the realistic paths remain records requests (GA, NC and WV score best in the earlier law notes) or an owner budget decision.
- If the Fayette Notebook is built, finding other free BIS county sites with the same page is the cheapest way to add counties, since the parser would carry over.

### Gaps
- Fayette's land-records search terms of use (if any exist on the Fayette County Clerk's main site, fayettekyclerk.gov) were not found; the clerk's home page mentions land records but no terms text was seen.
- Whether the Daily Notebook keeps the full day after close or resets at midnight was not observed (one sample only).

```yaml
- state: KY
  source_id: ky.fayette.recorder_daily_notebook
  url: https://www.fayettedeeds.com/nontemp.php
  format: html-table
  fields: [recording_date, recording_time, instrument_code, book_code, book, page, last_name, first_name, image, role_from_red_style]
  rows_estimate: ~150 instruments / ~400 party rows per business day (2026-12-10 sample through 2:56 pm)
  doc_types:
    mortgage: [MORTGAGE, "MORT W/ASSIGNMT", "COND MORTGAGE", "AGREEMENT TO MTG"]
    release: [RELEASE, "ENC RELEASE", "FED TAX RELEASE", "STATE TAX REL", "DEL TAX RELEASE", "LOCAL CTY REL"]
    assignment: ["ASSIGNMENT/MORT", "ASSIGNMENT RENTS"]
    judgment: ["JUDGEMENT LIEN"]
    lien: ["FED LIEN", "STATE TAX LIEN", "MECHANICS LIEN", "LOCAL CTY LIEN", "CHILD SUPP LIEN OUT OF STATE", "LIS PENDENS"]
    deed: [DEED, "CONDO DEED", "DEED OF CORR", "AGREEMENT TO DEED"]
  robots: "404 (no robots.txt)"
  terms: "none found on host (contact form shows Google reCAPTCHA terms only)"
  how_to_fetch: one GET per business day after office close; today's recordings only; no amounts or parcel ids
  checked_on: 2026-12-10
```
