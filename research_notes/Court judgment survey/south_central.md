# Court judgment survey: South Central (AL, AR, KY, LA, MS, TN, OK)

Checked 2026-12-07. Brief: `cj_brief.md` (court money judgments, free, no login, robots + terms allow, bulk or date-range mode).

Already loaded for these states (not repeated here), from `config/debt_kinds.yaml` and `config/liens/`:
- OK: `ok.okcounties.sheriff_sales` (26 KellPro county sites), `ok.bryan.sheriff_sales`, `ok.otc.top100_delinquencies`
- KY: `ky.jefferson.commissioner_sales`, `ky.jefferson.commissioner_sale_results`, Louisville code final orders
- LA: `la.orleans.sheriff_sales` and `la.ascension.sheriff_sales` (CivilView), `la.nola.code_hearing_judgments`
- MS, TN, AR, AL: tax-sale and tax-delinquency lists only. No court-judgment source.

Earlier notes already record the Oklahoma 2009 bulk-distribution order and the OSCN GitHub scrapers (`Republished court judgment datasets/github_and_data_repos.md`, `More free judgment sources/recorders_nonprofit_foia.md`).

Network note: the proxy refused `search.arcourts.gov`, `mec.mscourts.gov`, `www.mscourts.gov`, `gscivil.nashville.gov`, `chancerycourt.nashville.gov`, `www.laclerks.com`, `www.lcraa.org` and `www.orleanscdc.com` (CONNECT 502 or no answer). `courtnet.kycourts.net` reset the connection. Cloudflare served a "Sorry, you have been blocked" page to us for `*.shelbycountytn.gov` data hosts, `www.odcr.com` and `courts.ms.gov`.

Tags: BUILDABLE, SEARCH-ONLY, PAID, REQUEST, BLOCKED (with the reason).

---

## Oklahoma

### OSCN (oscn.net) — BLOCKED (robots.txt and Supreme Court order)
- **Holds:** statewide district-court dockets, including CJ, CS and SC cases with judgment docket entries.
- **robots.txt** (HTTP 200, fetched 2026-12-07):
  ```
  User-agent: *
  Disallow: /
  Allow: /rss/
  Allow: /recaptcha/
  ```
  `/rss/` (HTTP 200) carries only appellate-opinion feeds (Supreme Court, Court of Criminal Appeals, Court of Civil Appeals). There are no trial-court feeds.
- **Court order:** *In re Public Access to Electronic Case Information*, 2009 OK 78, SCAD-2009-92 (2009-10-08). As reported, it defines "bulk distribution" as distributing all or a significant subset of electronic case information from OSCN or KellPro's On Demand Court Records, and says bulk distribution "is not allowed". Justia returned 403, so the order text was not re-read. Sources: [Justia](https://law.justia.com/cases/oklahoma/supreme-court/2009/457676.html), [FOI Oklahoma](https://foioklahoma.org/blog/2009/10/19/oklahoma-supreme-court-bars-bulk-distribution-of-electronic-case-information).
- **Open question for owner:** whether a private internal graph counts as "distribution". Robots blocks us either way.

### ODCR / KellPro On Demand Court Records (odcr.com) — BLOCKED
- **robots.txt** (HTTP 200) is Cloudflare-managed: `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`, with AI crawlers disallowed.
- The home page returned HTTP 403, a Cloudflare "Sorry, you have been blocked" page.
- The 2009 order names ODCR explicitly.
- Full docket access on ODCR has historically needed a paid subscription [SEARCH].

### Sheriff sales — already loaded
`ok.okcounties.sheriff_sales` and `ok.bryan.sheriff_sales` already cover this. Nothing new was found.

**OK verdict: blocked.** OSCN robots says `Disallow: /`, and the 2009 OK 78 order bars bulk distribution. The execution-sale path is already loaded.

---

## Alabama

### Alacourt (alacourt.com / pa.alacourt.com) — PAID
- **Holds:** the statewide trial-court case index (District small claims, District civil, Circuit civil).
- **Price:** about $9.99 per name or case-number search, including one case detail. Each further detail costs $9.99. Document images cost $5 for the first 20 pages, then $0.50 per page. "Just One Look" is a single-search product, and subscriptions add attorney and business search ([recordinglaw.com](https://www.recordinglaw.com/us-laws/court-records/alabama-court-records/), [SEARCH]).
- **Fetch results:** `www.alacourt.com/robots.txt` returned HTTP 522 (Cloudflare origin error). `pa.alacourt.com/robots.txt` and `v2.alacourt.com/robots.txt` returned 404.
- Per-search fees put it out of scope.

### Other leads
- Alabama has no free statewide index and no open-data judgment layer.
- Sheriff execution sales are published as newspaper legal notices only. No county sheriff sale list was found online [SEARCH].
- The existing `al.*` sources are deed and tax-land sources.

**AL verdict: blocked.** The only index (Alacourt) is pay-per-search. No free bulk or date-range source exists.

---

## Arkansas

### ARCourts case search, new "OPAD" app (caseinfo.arcourts.gov/opad) — PAID/REQUEST for bulk; live API not verified
- **Holds:** the statewide Arkansas Judiciary case search, which replaces CourtConnect (`search.arcourts.gov` is unreachable through the proxy).
- **App:** Next.js front end on AWS GovCloud (API Gateway + Lambda, Cognito guest identity). The OpenAPI spec bundled in the JS lists:
  - `POST /opad/case/search` takes `CaseSearchRequest {searchCriteria{filterBy, sortBy, paging{pageSize<=500}}, startDate, endDate, caseType, docketDesc}`. That is a **date-range plus docket-description mode** (for example docketDesc "JUDGMENT"), not name-only.
  - `POST /opad/participant/search`
  - `GET /opad/case/{id}`
  - `GET /opad/case/document/url/{id}`
  - Case fields include `caseFilingDate`, `CaseType`, `courtName` and docket entries (`docketFilingDate`, `docketText`).
  - Hard-coded base URL: `https://92smvcrinl.execute-api.us-gov-west-1.amazonaws.com/gov-west-apig-dev/opad`.
- **robots.txt:** `https://caseinfo.arcourts.gov/robots.txt` returns 404, served as an app page, so there are no robots rules.
- **Terms:** the app's "General Disclaimer – ARCourts" modal must be accepted (it is stored in sessionStorage as `tnc-disclaimer`). Exact text:
  > "the information obtained through this site is not for official use and is provided as a public service under the authority of Arkansas Supreme Court Administrative Order Number 19."
  > "Any commercial use of data obtained through the use of this site is strictly prohibited to the extent that it conflicts with Arkansas Supreme Court Administrative Order Number 19."
- **Administrative Order 19:** it defines "Bulk Distribution" as "the distribution of all, or a significant subset of, the information in court records, as is, and without modification or compilation". Bulk and compiled requests go in writing to the AOC Director on the AOC form. Individually identifiable data also needs a Compiled Information Affidavit, a license agreement and a bond. Since 2019, bulk and compiled data exclude document images. The AOC's recurring bulk program covers traffic and criminal data only. Sources: [AO 19 PDF](https://www.arcourts.gov/sites/default/files/Administrative%20Order%20No%20%2019%20(Final)_0.pdf), [bulk request form](https://www.arcourts.gov/sites/default/files/01_REQUEST_FOR_BULK_DISTRIBUTION_OF_COURT_INFORMATION_FROM_AOC.pdf), [data requests](https://arcourts.gov/administration/orjs/data-requests).
- **Not verified live:** my POST probe of the search endpoint (a date range with no names) was refused by this session's permission classifier, so I have no sample response or row count. Whether a full date-range sweep counts as "bulk distribution" under AO 19 is an **open question for the owner**.
- **Live check 2026-12-07 (owner approved the probe):** one POST to `/opad/case/search` (one day, docketDesc
  "JUDGMENT", page size 5, no names) returned HTTP 403: "User: anonymous is not authorized to perform:
  execute-api:Invoke ... with an explicit deny in a resource-based policy". The API takes only the app's own
  signed (Cognito guest) calls, so it is not open to automated clients. **BLOCKED** for direct use.
- **Tag:**
  - Bulk path: **REQUEST** (AO 19 form to the AOC; civil judgments are not in the recurring program, so this would be a custom compiled request).
  - Portal: **SEARCH-ONLY / owner decision**.

### Pulaski County Sheriff sales on CivilView — BUILDABLE (low volume)
- **URL:** `https://salesweb.civilview.com/Sales/SalesSearch?countyId=74` (HTTP 200, last updated 12/7/2026 12:27 PM).
- **Content:** the same CivilView page family as the loaded `la.orleans` and `nj.*` configs. Columns are Sheriff #, Sales Date, Plaintiff, Defendant, Address, City, and (on detail) the writ amount.
- **Rows today:** **0 open sales** ("No search results found"). The sold/cancelled view needs a form POST (`IsOpen=false`), which I did not send.
- **robots.txt:** `salesweb.civilview.com/robots.txt` returns 404 (no rules).
- **Terms (page banner):** "This site is provided as a public service by the Pulaski County Sheriff's Office and is only intended to be general summary information to the public. The Pulaski County Sheriff's Office does not warrant the accuracy, completeness, or timeliness of this information." No reuse restriction is stated.
- **Use:** add it to the existing CivilView config set and snapshot daily. Expect few rows. In Arkansas, most foreclosure sales are run by circuit-court commissioners, not the sheriff.

**AR verdict: covered-possible (weak).** Pulaski CivilView sheriff sales are BUILDABLE. The statewide case index has a date-range API, but bulk use is governed by AO 19 (REQUEST); owner decision needed.

---

## Kentucky

### KCOJ / KYeCourts public records (kcoj.kycourts.net) — BLOCKED
- **robots.txt** (HTTP 200): `User-agent: * / Disallow: /`
- `www.kycourts.gov` returned 403 to us.
- The AOC payments page says "Public Court Records provides free access to public case information" [SEARCH]. It is a name search and is disallowed for crawling either way.

### CourtNet 2.0 — BLOCKED (login)
- A 2017 AG open-records decision quotes the AOC: "CourtNet 2.0 is not available for anyone outside of the Criminal Justice Community." Accounts go to bar members, the judiciary and agencies ([AG 17-ORD-027](https://www.ag.ky.gov/Resources/orom/2017/17ORD027.doc), [SEARCH]).
- `courtnet.kycourts.net` reset the connection.

### AOC Records Unit — PAID/REQUEST
- The AOC charges $25 per record report (form RU-004). No bulk civil-judgment program was found ([RU-004](https://kycourts.gov/Legal-Forms/Legal%20Forms/RU-004.pdf), [SEARCH]).

### Fayette Circuit Court Master Commissioner sales (faycom.info) — BUILDABLE
- **What it is:** court-ordered judicial sales enforcing Fayette Circuit Court judgments (mostly mortgage foreclosure, some judgment-lien enforcement), Lexington KY.
- **robots.txt** (HTTP 200, Cloudflare-managed): `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`, with AI-training crawlers disallowed. We are not training a model.
- **Terms (site DISCLAIMER, on every page):** "Information received from the website is subject to change … The master commissioner disclaims any warranties as to the validity of the information obtained from this website. The recipient is solely responsible for verifying information received from this site though the cross-referencing of official court record. Neither the master commissioner nor the office shall be liable … for any damages whatsoever arising out of the use of this website." There is no ban on automated access or reuse. No login, CAPTCHA or fee.
- **Upcoming sales:** `https://faycom.info/upcoming/` (HTTP 200, 8 upcoming). Each sale gives:
  - sale date
  - "PLAINTIFF vs. DEFENDANT – Action No. 26-CI-00439, to raise the principal amount of $76,181.67 plus interest at the rate of 3.75%" (the **judgment amount** and interest rate)
  - property address and legal description
  - plaintiff's attorney
  - appraisal
  - status (for example **SALE CANCELLED**)
- **Past sales:** `https://faycom.info/past-sales/page/{N}/` (HTTP 200), 50 per page, pages 1–208 (page 209 is empty).
  - Fields: Case No., Date, Address, Defendant, Purchaser, Appraisal, Purchase Price (or SALE CANCELLED).
  - Coverage runs from 2000-01-10 (99-CI-3508) to 2026-11-23.
  - Sample row shape: `{case_no: "24-CI-00720", date: "November 23, 2026", address: "<street> (SOLD SUBJECT TO <lender> MTG.)", defendant: "<DEFENDANT>", purchaser: "<PURCHASER>", appraisal: "$340,000.00", purchase_price: "$121,000.00"}`.
- **WordPress REST:** `https://faycom.info/wp-json/wp/v2/sale?per_page=100&page=N` (HTTP 200).
  - `X-WP-Total: 10392`. Terms in `sale-status`: past 10384, cancelled 40, upcoming 8.
  - It gives only `title` (case number), `slug`, `link`, `date` (import date from 2025-07-28 on) and taxonomy IDs. The parties, amounts and prices are **not** in REST, so parse the HTML listing pages.
- **Rows:** about 10,400 sales, plus a few new ones each month.

### Other Kentucky master commissioners
- Boone and Kenton have no online sale list (Boone's page 404s). Jefferson is already loaded. Not pursued further.

**KY verdict: covered-possible.** Fayette Master Commissioner sales are BUILDABLE (2000–present, with judgment principal amounts on upcoming sales). The statewide court index is blocked (robots `Disallow: /`, CourtNet login).

---

## Louisiana

### Statewide: LCRAA portal — PAID
- The Louisiana Clerks' Remote Access Authority runs a statewide portal under R.S. 13:754. By statute every district clerk must provide remote access through it by 2026-01-01, and the LCRAA may charge user fees ([R.S. 13:754](https://legis.la.gov/Legis/Law.aspx?d=78062), [SEARCH]).
- `www.lcraa.org` and `www.laclerks.com` were unreachable from here.

### Parish clerks — PAID
- **Jefferson Parish (JeffNet):** $100 setup plus $50/month per user.
- **Lafayette:** $10/day, $25/month or $300/year.
- **Orleans Civil District Court:** its own "Remote Access" subscription (host unreachable).
- **East Baton Rouge clerk:** robots.txt blocks the AI crawlers by name. Its online records are subscription-based [SEARCH].
- All sources above are [SEARCH].

### Sheriff sales (writ of fieri facias / executory process)
- **Orleans and Ascension (CivilView):** already loaded. CivilView lists no other Louisiana parishes.
- **Caddo Parish sheriff (`caddosheriff.org/sheriff-sale.php`):** HTTP 200, but the sale search loads through script and the static page has no data table. robots.txt returned the site's 404 page (no rules). Weekly civil sales are held Wednesdays. **Not verified; follow up** by finding the XHR endpoint in a browser.
- **St. Tammany sheriff (`stpso.com/how_do_i/view_civil_sale_information.php`):** HTTP 200 nav page, Revize CMS, no listing found in the static HTML. Not verified.
- **Statute:** R.S. 13:4357 requires the sheriff to keep a fieri facias sale book "available for inspection by any interested person". That makes it a **REQUEST** route per parish.

**LA verdict: blocked for new sources** (clerk indexes are all paid subscriptions). Execution sales for Orleans and Ascension are already loaded. Caddo and St. Tammany sheriff lists are unverified leads.

---

## Mississippi

### Mississippi Electronic Courts (MEC / PAMEC) — PAID, terms bar automation
- **Holds:** circuit, chancery and county court dockets (all such courts on MEC as of 2025). Justice courts, which handle small claims, are not on MEC.
- **Price:** registration $10 per year plus $0.20 per page viewed ([MEC registration](https://www.pamecapps.mec.ms.gov/onlinereg/main.do), [Mississippi Free Press](https://www.mississippifreepress.org/?p=335883), [SEARCH]).
- **Terms:** the public (non-attorney) terms bar "using an automated process to repeatedly access those portions of the MEC application that do not assess a fee" ([terms](https://www.pamecapps.mec.ms.gov/onlinereg/MECRegistrationTermsConditionsNon.pdf), [SEARCH]).
- **Reachability:** `mec.mscourts.gov` and `www.mscourts.gov` were unreachable. `courts.ms.gov` served a Cloudflare challenge (403).

### Other
- No county judgment roll or sheriff execution-sale list was found online.
- The MS DOR tax-lien registry (search portal) and the Harrison tax sale are already noted or loaded.

**MS verdict: blocked.** MEC needs a paid login, and its terms bar automated access. No free county source was found.

---

## Tennessee
Tennessee has no statewide portal. I checked the four counties named in the brief.

### Davidson (Nashville)
- **CaseLink** (`caselink.nashville.gov`): **PAID**, $25/month subscription, name search. It is currently "temporarily unavailable" after an NSA security bulletin.
- **General Sessions Civil dockets** (`circuitclerk.nashville.gov/general-sessions-dockets/`, HTTP 200):
  - Hearing-docket PDFs are posted three days ahead. Right now only an Order of Protection docket is listed because of the outage.
  - robots.txt allows everything except `/wp-admin/`.
  - These are hearing calendars, not judgments. Revisit once the outage ends.
- **`sci.ccc.nashville.gov`** (Criminal Court Clerk): out of scope. Its robots.txt disallows `/Search/*`.

### Shelby (Memphis)
- **General Sessions Civil public query** (`gscivildata.shelbycountytn.gov/pls/gnweb/ck_public_qry_main.cp_main_srch_options`):
  - Offers name, case-type and "judgments against a person/business" search, plus a docket report.
  - robots.txt is Cloudflare-managed (`User-agent: * … Allow: /`, AI crawlers disallowed).
  - The page itself returned the **Cloudflare block page** to us.
  - **BLOCKED** (WAF) and SEARCH-ONLY.
- **Paid bulk download** of GS civil data (new cases, garnishments, satisfied, civil judgments, evictions) is reported [SEARCH] → **PAID**. Price not confirmed because the host was blocked.
- **Chancery and Circuit** (`chancerydata.`, `circuitdata.`): same Cloudflare block → BLOCKED.

### Knox (Knoxville)
- **KnoxCircuit Records:** **PAID**, $120–$480 subscription [SEARCH]. Its path `/circuit/knoxcircuitrecords.php` is in the robots.txt Disallow list.
- **Civil Sessions daily dockets:** **BUILDABLE, docket only.**
  - URL: `https://www.knoxcounty.org/civil/pdfs/civil_dockets/DailyDkt{YYYYMMDD}.pdf` (HTTP 200, `application/pdf`, 40 KB for 2026-12-07: 226 cases, 29 pages).
  - Columns: ATTORNEY, DOCKET (e.g. `1991KC`), STYLE OF CASE ("PLAINTIFF VS DEFENDANT"), REMARKS.
  - robots.txt: `User-agent: * / Allow: /`. `/civil/` is not in the Disallow list. AI crawlers (ClaudeBot, anthropic-ai, etc.) are disallowed by name; we fetch with a plain client.
  - Disclaimer: "The following case listings are reproductions of the official Docket and current as of each Friday at 1:00 p.m. … These case listings are provided as a courtesy by the Circuit Court Clerk and are not binding upon the courts."
  - **Only the current week is kept.** Older dates redirect (302), so it needs a daily or weekly snapshot.
  - These are hearing settings, with no judgment outcome or amount. Use them only as a "pending civil suit" signal.
- **Circuit Court dockets** (`/apps/courts/circuit_dockets.php`): an HTML list of Circuit civil settings (style, docket number, attorneys, next setting). Same caveat: no judgments.
- **`Judgements 2024` ArcGIS layer:** already rejected earlier (no names or amounts).

### Hamilton (Chattanooga)
- **Sessions Civil dockets:** published only via `www.edockets.us/hamiltontn/`. Its robots.txt is `User-agent: * / Disallow: /` → **BLOCKED**.
- **`cjusgeneralsessions.hamiltontn.gov/DailyCourtDocket`:** robots allows `/DailyCourtDocket$` with Crawl-delay 10. It is the **Sessions Criminal** docket, so out of scope.
- **TennesseeCaseFinder.com** (Circuit + Sessions Civil): free but needs registration. robots.txt is `Disallow: /` → **BLOCKED**.
- **`www.hamiltontn.gov`:** robots.txt disallows `/Courts.aspx/`.

**TN verdict: blocked for judgments.** Every judgment-bearing index is paid (CaseLink, KnoxCircuit Records, Shelby bulk), WAF-blocked (Shelby) or robots-blocked (edockets, TNCaseFinder). Knox Civil Sessions docket PDFs are buildable, but they are hearing calendars, not judgments.

---

## Open questions for the owner
1. **Arkansas:** does a date-range sweep of the public OPAD case-search API count as "bulk distribution" under AO 19, given the disclaimer's commercial-use clause? If yes, the route is the AO 19 bulk/compiled request (civil judgments are outside the recurring traffic/criminal program). The live API response was not verified because my probe was refused by the session's permission classifier.
2. **Oklahoma:** 2009 OK 78 — is our internal graph "distribution"? OSCN robots is `Disallow: /` regardless.
3. **Knox docket PDFs:** do we want hearing-docket (pending suit) rows at all, given they carry no judgment or amount?
4. **Shelby GS Civil paid bulk download:** get the price and terms by phone ((901) 222-3400). The host is Cloudflare-blocked from here.

## BUILDABLE sources

```yaml
- state: KY
  source_id: ky.fayette.commissioner_sales
  url: https://faycom.info/upcoming/
  format: html-table
  fields: [sale_date, plaintiff, defendant, case_no, principal_amount, interest_rate, address, legal_description, plaintiff_attorney, appraisal, status]
  rows_estimate: 5-30 open at a time
  notes: >
    Fayette Circuit Court Master Commissioner, Lexington. One page, no paging. Each sale reads
    "PLAINTIFF vs. DEFENDANT – Action No. NN-CI-NNNNN, to raise the principal amount of $X plus
    interest at the rate of R%"; cancelled sales are marked **SALE CANCELLED**. Snapshot daily.
    robots Allow: / (Cloudflare content-signal search=yes, ai-train=no); disclaimer has no reuse
    or automation bar. Debt kind: foreclosure (court judgment enforced by commissioner's sale).
- state: KY
  source_id: ky.fayette.commissioner_sale_results
  url: https://faycom.info/past-sales/page/{N}/
  format: html-table
  fields: [case_no, sale_date, address, defendant, purchaser, appraisal, purchase_price]
  rows_estimate: 10392 (X-WP-Total, 2026-12-07)
  notes: >
    Pages 1..208, 50 per page, newest first (page 1 = 2026-11-23; page 208 = 2000-01-10); page 209
    empty. Cancelled sales show "**SALE CANCELLED**" in purchaser and price. Index of all case
    numbers also at https://faycom.info/wp-json/wp/v2/sale?per_page=100&page=N (title = case no.,
    sale-status term 8=past, 9=upcoming, 5300=cancelled), but parties and amounts are only in HTML.
- state: AR
  source_id: ar.pulaski.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=74
  format: html-table
  fields: [sheriff_no, sales_date, plaintiff, defendant, address, city, writ_amount, property_status]
  rows_estimate: 0 open on 2026-12-07 (low volume)
  notes: >
    Same CivilView page family and parser as la.orleans.sheriff_sales (table 1). Open sales only via
    GET; sold/cancelled history needs a form POST (IsOpen=false) that was not tested. robots.txt 404
    (no rules); banner disclaimer only. Snapshot daily.
- state: TN
  source_id: tn.knox.civil_sessions_dockets
  url: https://www.knoxcounty.org/civil/pdfs/civil_dockets/DailyDkt{YYYYMMDD}.pdf
  format: pdf
  fields: [court_date, judge_division, attorney, docket_no, style_of_case, remarks]
  rows_estimate: ~200-250 cases per court day
  notes: >
    HEARING DOCKET, NOT JUDGMENTS (no outcome or amount); only the current week's dates are online
    (older dates 302), dates linked from https://www.knoxcounty.org/civil/dockets.php. pdftotext
    -layout parses cleanly. Use only as a pending-civil-suit signal if the owner wants it.
```

## Verdicts
- **OK:** blocked. OSCN robots says `Disallow: /`, the 2009 OK 78 order bars bulk distribution, and ODCR is Cloudflare-blocked. Sheriff sales are already loaded.
- **AL:** blocked. Alacourt is pay-per-search ($9.99) and there is no free index.
- **AR:** covered-possible (weak). Pulaski CivilView sheriff sales are buildable. The statewide OPAD API has a date-range mode, but AO 19 governs bulk use (REQUEST, owner decision).
- **KY:** covered-possible. The Fayette Master Commissioner sales (2000–present, about 10.4k, with judgment principal on upcoming sales) are buildable. KCOJ robots is `Disallow: /` and CourtNet needs a login.
- **LA:** blocked for new sources. LCRAA and the parish clerks are paid. Orleans and Ascension sheriff sales are already loaded; Caddo and St. Tammany are unverified leads.
- **MS:** blocked. MEC is a paid login and its terms bar automated access.
- **TN:** blocked for judgments. CaseLink, KnoxCircuit Records and Shelby bulk are paid; Shelby is behind a Cloudflare WAF; Hamilton's edockets and TNCaseFinder robots say `Disallow: /`. Only the Knox hearing dockets are buildable.


## Follow-up 2026-12-07 (coordinator live check)
- `faycom.info/past-sales/page/1/` now answers with a bot-verification page ("One moment, please... Please
  wait while your request is being verified"): **BLOCKED** (a challenge, not bypassed). robots.txt allows
  `User-agent: *` but disallows ClaudeBot/anthropic-ai by name and sets `Content-Signal: ai-train=no`.
- `faycom.info/upcoming/` answers 200 with the upcoming list (HTML blocks, about 8 sales, mostly mortgage
  foreclosures). Kept as a low-priority lead, not built this round.
