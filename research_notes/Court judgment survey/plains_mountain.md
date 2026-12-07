# Court judgment survey: Plains and Mountain states (KS, NE, ND, SD, MT, WY, CO, UT, ID)

Checked: 2026-12-07. Method: live curl from this container (UA `Mozilla/5.0`), robots.txt fetched for every host
considered, terms/disclaimer pages read where reachable, plus web search for fee schedules. No logins, no
CAPTCHAs solved, no personal names typed into any form. Names in sample rows are replaced with placeholders.

Before this, I skimmed `research_notes/Republished court judgment datasets/*.md`, `research_notes/More free judgment sources/*.md`,
`config/courts_state/` (FL and TX only) and `config/debt_kinds.yaml`. The only earlier hits for these states were:
`data.colorado.gov` has no debtor-level money datasets (reachable_portals_sweep.md); a Colorado eviction scraper repo
(`jonathanlamar/case-scraper`, code only); ND appears in Debt Collection Lab state downloads (de-identified); Idaho SOS
UCC/lien bulk is paid; Salt Lake recorder is paid; no UT/CO recorder judgment feed on open-data platforms.

Tags: BUILDABLE, SEARCH-ONLY, PAID, REQUEST, BLOCKED (reason).

---

## Kansas (KS)

**1. Kansas District Court Public Access Portal** — https://prodportal.kscourts.gov/ (redirects to casesearch.kscourts.gov)
- Holds: statewide district court case index (civil, limited actions/small claims), registers of action, documents.
- Access: needs a registered user account ("A user account must be established to access the Portal"; the portal
  page says to "select Register in the top right corner"). Per-document fees on the old INK service ($1/search, $1/record,
  $95/yr) are historical; K.S.A. 20-3 0071(k) limits extra fees for electronic access (not verified as applied today).
- Live: HTTP 403, Cloudflare "Sorry, you have been blocked / You are unable to access kscourts.gov" for
  `prodportal.kscourts.gov/`, `/ProdPortal/` and even `www.kscourts.gov/Cases-Decisions/Case-Search`.
- robots.txt (prodportal.kscourts.gov and www.kscourts.gov, identical, Cloudflare managed):
  `User-agent: *` / `Content-Signal: search=yes,ai-train=no,use=reference` / `Allow: /`; then `Disallow: /` for
  Amazonbot, Applebot-Extended, Bytespider, CCBot, ClaudeBot, Diffbot, Google-Extended, GPTBot, omgili.
- Bulk: Kansas Supreme Court Rule 22 (amended 2025-03-24, Admin. Order 2025-RL-027): a clerk "will not compile
  information or provide bulk distribution of information under Rule 106B(e)". Judicial Branch guidance says it cannot fill
  requests like "all judgments in eviction cases last year".
- Tag: **BLOCKED** (login required; Cloudflare blocks automated clients; bulk distribution barred by Rule 22/106B).

**2. Shawnee County Sheriff — Foreclosure Sales Listing (CivilView)** — https://salesweb.civilview.com/Sales/SalesSearch?countyId=56
- Holds: sheriff sales under orders of sale after judgments of foreclosure (judicial foreclosure in KS). List columns:
  Sheriff #, Sales Date, Plaintiff, Defendant, Address. Detail page (`/Sales/SaleDetails?PropertyId=<id>`) adds
  **Court Case #** (e.g. `SN-2026-CV-000348`), **Approx. Judgment** (shown `$0.00` on the sampled row; footnote
  "*Excludes Judgment Interest and Sheriff Fees"), Parcel #, Attorney, status history (Scheduled / Sold / Cancelled).
- Coverage: current/upcoming sales plus a "Sold\Cancelled" status filter; 8 open rows on 2026-12-07; page says
  "last updated: 12/7/2026 12:34:02 PM". Filter by sale date or sale month (no name needed).
- Live: HTTP 200, plain HTML table, no login, no CAPTCHA. Detail page needs the session cookie from the list page.
- Sample row (placeholders): `View Details | 26024829 | 12/8/2026 | <LENDER NAME> | <DEFENDANT NAME> | <street> Topeka KS 66611`
  → detail `Court Case #: SN-2026-CV-000348 | Approx. Judgment*: $0.00 | Attorney: <name>`.
- robots.txt: `https://salesweb.civilview.com/robots.txt` → HTTP 404 (none). No terms link on the site; only banner:
  "This site is provided as a public service by the Shawnee County Sheriff's Office and is only intended to be general
  summary information to the public. The Shawnee County Sheriff's Office does not warrant the accuracy, completeness,
  or timeliness of this information."
- Tag: **BUILDABLE** (small; mortgage-foreclosure judgments, not unsecured money judgments).

**3. Other KS sheriff sales** — Sedgwick County Sheriff says "mortgage foreclosure sales are subject to change on a
day-to-day basis, we do not maintain a list" (https://www.sedgwickcounty.org/sheriff/administration-bureau/sheriff-sales/);
Wyandotte page (wycokck.org) HTTP 403 to curl; Johnson County KS sheriff sale page not found (404s). Douglas County KS
has a "Sheriff's Sale of Foreclosures" info page (dgcoks.gov) with no list. Tag: not usable / none found.

**4. Kansas bulk/compiled data from OJA** — Tag: **BLOCKED** (Rule 22/106B: no bulk or compiled distribution).

Verdict KS: **covered-possible (small)** — only Shawnee County sheriff foreclosure sales (CivilView) is BUILDABLE;
statewide court data blocked.

---

## Nebraska (NE)

**1. JUSTICE: Nebraska Trial Courts Case Search (one-time)** — https://www.nebraska.gov/justicecc/ccname.cgi
- Holds: statewide county + district court cases, parties, register of actions, judgments, costs; "updated nightly" (FAQ).
- Terms (https://www.nebraska.gov/justicecc/terms_and_conditions.html, live 200): "You ("the User") ARE NOT allowed to
  redistribute, republish, or retransmit any of the information obtained from using the Service in any manner or form."
  "You will be required to pay a $17.00 fee in order to access any information from the Service." "If your search results
  in no records being found, you will still be charged the $17.00 fee". Max 30 results per search.
- Subscriber plan: $100/yr + $2.00 per case detail; monthly bulk plan $1,000/month for up to 20,000 records (fee change
  effective 2026-01-01 per nebraska.gov notice; from search results, not opened).
- robots.txt (www.nebraska.gov): `User-agent: *` / `Disallow: /demo/billtrack/` / `Disallow: /app-fsp/` / `Allow: /`.
- Tag: **PAID** (and terms forbid redistribution → BLOCKED for our use even if paid).

**2. Multi-Court Case Calendar** — https://www.nebraska.gov/courts/calendar/index.cgi
- Holds: county/district court hearing calendars (case number, parties, hearing type), incl. juvenile calendars.
  "Search By Date is limited to current and future dates only." Some district courts excluded (Douglas, Lancaster, etc.).
- Live: 200. The POST form includes a `g-recaptcha-response` field (Google reCAPTCHA).
- Tag: **BLOCKED** (CAPTCHA; also calendar only, no judgments).

**3. Douglas County (Omaha) Sheriff civil sales** — per news reports, sales are advertised in the Daily Record and on the
Sheriff's site/Facebook. Not located/verified as a list. Tag: not verified.

Verdict NE: **blocked** — statewide data is pay-per-search with a no-redistribution term; free calendar is CAPTCHA-gated.

---

## North Dakota (ND)

**1. North Dakota Courts Records Inquiry (NDCRI, Tyler Odyssey legacy public access)** — https://publicsearch.ndcourts.gov/
- Holds: statewide district + municipal courts. Policies page: "The information available on NDCRI is limited to case
  search results, registers of action, **civil judgments**, and court calendars". Has a dedicated **"Judgments Search"**
  (`Search.aspx?ID=300`). FAQ: "NDCRI is made available to the general public, free of charge."
- Live: `/default.aspx` 302 → guest auto-login → 200 (landing page lists Criminal/Traffic, Civil/Family/Probate,
  Judgments Search, Court Calendar). Opening `Search.aspx?ID=300` returned **HTTP 403 "Security Check — Enable JavaScript
  and cookies to continue"** (bot challenge).
- robots.txt: `https://publicsearch.ndcourts.gov/robots.txt` → 404 (none). www.ndcourts.gov/robots.txt → 302 to an error page.
- Terms: disclaimer "The customer agrees that the use of this service is entirely at the user's risk ... as is, without
  warranty"; policies page: "YOU ARE RESPONSIBLE for understanding the meaning of the case record information ... and for
  the appropriate and lawful use of such information." No explicit anti-automation line found.
- Tag: **BLOCKED** (JS/bot challenge on the search pages; name/date search portal → would be SEARCH-ONLY anyway).

**2. ND Court System Bulk Data subscription** — https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf (live 200)
- "North Dakota Court System sells bulk data through an annual subscription that runs from January through December, at a
  current rate of $4,200 year." Weekly zipped CSVs (criminal + civil) "back to ... early 1990's", via user-id/password web
  or SFTP (bulkdata.ndcourts.gov, login page live). Requires $1M/$2M insurance certificate. "Subscribers ... are prohibited
  from reselling the data in bulk format and from using the data for commercial solicitation of individuals." DOB/street
  address only with FCRA/GLBA/DPPA certifications. Agreement form dated 09/14/2026; must re-download within 48 hours of
  each update and purge sealed data.
- Tag: **PAID** ($4,200/yr; strongest paid option in this region — owner decision).

**3. Written clerk record search** — Admin. Rule 47; "$10 for each name and kind of record". Tag: **REQUEST** (per name).

Verdict ND: **blocked** (free portal is bot-challenged; full statewide civil CSV exists but is PAID $4,200/yr).

---

## South Dakota (SD)

**1. UJS Civil Money Judgment Query** — https://ujsjudgmentquery.sd.gov/ (info PDF: /Content/PublicInformation.pdf, live 200)
- Holds: statewide judgment docket (replaces docket cards, SDCL 16-2-29.6 / 15-16-6): all active judgments, inactive from
  2004-04-19; debtor name and address ("the judgment docket indicates the person or company's address at the time the
  judgment was issued"); entered "in realtime". Searchable by name **or by date range**, statewide or by county.
- Access: "register online and obtain a user ID and password" ... "$4.00 per name or date range search and an additional
  $1.00 charge to access the judgment docket." Subscriber: "monthly subscription is $250; ... yearly subscription is $2500"
  with "bulk downloading". Historical XML extract: "$3,000", delivered within 2 weeks via ujsesupport@ujs.state.sd.us.
- robots.txt → 302 to Error.aspx (none served).
- Tag: **PAID** (best-structured paid source in the region: name + address + amount + date-range bulk).

**2. UJS eCourts** — https://ecourts.sd.gov/ — robots.txt request redirects to `/Account/Login.aspx` (login wall). Docket
view needs free registration. Tag: **BLOCKED** (login).

**3. ujs.sd.gov** robots: `User-agent: *` / `Allow: /` — information pages only, no data.

Verdict SD: **blocked** (all judgment data is login + per-search fee or $250/mo / $2,500/yr subscription).

---

## Montana (MT)

**1. Montana District Court Public Access Portal (FullCourt Enterprise)** — https://dcportal.pubcourts.mt.gov ; Courts of
Limited Jurisdiction portal — https://coljportal.pubcourts.mt.gov/ (both linked from https://courts.mt.gov/Courts/portals, live 200)
- Rules (https://courts.mt.gov/external/fullcourt/rules/public-access.pdf, live 200): "Every member of the public will
  have the same access, at no cost"; "'Public Portal' is a web-based searchable case index, which provides the case number,
  case type, party names, and the name of the court ... The public portal is not the court record." §4.00: "shall allow the
  public to search by court, by name of the party, or by the case number." §4.20 includes "(b) Listings of new case
  filings, including the names of the parties" and "(d) Calendars or dockets of court proceedings".
  Portals page: "THIS SITE IS SUBJECT TO STANDARD SECURITY & ACCESS CONTROLS."
- Live: from this container TLS failed ("unable to get local issuer certificate" — server sends an incomplete chain);
  WebFetch got HTTP 503 for both `/` and `/robots.txt`. Could not read robots or see whether a "new filings" list exists.
- Tag: **SEARCH-ONLY** (no amounts; robots unverified). Open question: whether the §4.20(b) "new case filings" listing is
  exposed as a browseable list — re-check from a host with a full CA chain.

**2. courts.mt.gov** robots.txt → 404 page (none).

Verdict MT: **blocked** (search-only index without judgment amounts; portal unreachable for verification).

---

## Wyoming (WY)

**1. Wyoming Judicial Branch** — https://www.wyocourts.gov/
- robots.txt: HTTP 403 body "Access denied: Automated access detected".
- No online access to district/circuit court records: the branch "does not currently offer remote public access to filings
  in circuit or district courts"; courthouse/State Law Library terminals only. 2026 RFI (`2026-WJB-01-Remote-Public-Access-RFI.pdf`)
  says it is evaluating a Remote Public Access system. Chancery court: paid File & ServeXpress. Clerk search $10.
- Tag: **BLOCKED** (no remote access; host denies automated clients). Watch the 2026 RPA project.

Verdict WY: **blocked** (no online trial-court records exist).

---

## Colorado (CO)

**1. Colorado Courts Record Search (LexisNexis cocourts.com) / Tessera Data** — https://www.cocourts.com/cocourts/
- Access Guide (https://www.coloradojudicial.gov/access-guide-public-records): "Limited access to court records is
  available online through the third-party vendors ... Access to court records is not available directly through the
  Colorado Judicial Branch website." "There are charges for these services."
- Tag: **PAID**.

**2. CJD 05-01 bulk / compiled data** (amended eff. 2026-11-09) — §4.30: "It is the policy of the Department that bulk
data not be released to individuals, government agencies, or private entities." §3.11: "Compiled Data shall not contain any
names of parties associated with a case." Requests via Addendum A to courtdatarequests@judicial.state.co.us.
- Tag: **BLOCKED** for named bulk; REQUEST for de-identified compiled data (useless for us).

**3. Colorado Judicial Branch Docket Search (statewide hearing calendars) with CSV export** — https://www.coloradojudicial.gov/dockets
- Holds: scheduled hearings for all state county + district courts (Denver County Court excluded; it is separate).
  Fields in export: `Date, Time, Duration, Name, Case Number, Hearing Type, Location, Appearance Type, Courtroom`.
  One row per party per hearing (plaintiff and defendant names, no addresses, no amounts).
- Coverage: **today and future only** ("Today", "1 Week", "1/3/6 Months", "Specific Date"); a past date range returned
  HTTP 204 empty. Needs at least one filter besides date (case class or county works).
- Live (no CAPTCHA, no login, plain GET):
  - `GET /dockets?county=18&court=C&date_range=1_week&case_class=C` → 200, "Showing 1-20 of 338 results", with link
  - `GET /dockets/export?courtType=C&datesEventScheduled[0]=20261207&datesEventScheduled[1]=20261214&caseClass=C&courtLocations[0]=18`
    → 200 `text/csv`, `content-disposition: attachment; filename="docket-search-results.csv"`, 338 rows.
  - Statewide county civil, one day: `/dockets/export?courtType=C&datesEventScheduled[0]=20261207&datesEventScheduled[1]=20261207&caseClass=C`
    → 200, 544 rows, 23 locations. Hearing types: "Return Date on Summons" 387, restraining order hearings 73, "Garnishment
    Objection Hearing" 2, etc.
  - Statewide district civil, 5 days (`courtType=D ... caseClass=CV`) → 200, 3,367 rows (mostly "Hearing", "Jury Trial",
    "Rule 120 Hearing" = foreclosure-sale orders).
  - Sample row (placeholders): `2026-12-07,"9:30 AM","1 Hour(s)","<COLLECTION PLAINTIFF LLC>",2026C36588,"Return Date on Summons","Douglas County",,"DIV F"`
    and the paired defendant row `...,"<FIRST LAST>",2026C36588,...`.
- robots.txt (www.coloradojudicial.gov): `User-agent: *` ... `Disallow: /search/` (plus /core/, /profiles/, /admin/,
  /user/*, /node/add/, /comment/reply/, /filter/tips, /media/oembed). `/dockets` and `/dockets/export` are **not**
  disallowed. Content: no terms or disclaimer on the docket pages; the Access Guide vendor disclaimer says data "does not
  constitute the official record of the court" and is "as is".
- What it is for us: **lawsuit-filed / pre-judgment lead feed** (county civil class C = collection suits up to $25k), plus a
  few post-judgment hearings (garnishment objection). It does **not** give judgments or amounts.
- Open questions for owner: (a) CJD 05-01 §4.30 bars release of bulk data and §5/7 route remote access through vendors —
  does a daily pull of the public docket export amount to building bulk data the policy intends to restrict? (b) rows include
  restraining-order and juvenile/DR parties unless filtered — restrict to classes C and CV.
- Tag: **BUILDABLE** (calendar-only, forward-looking; not a judgment index).

**4. Larimer County Sheriff — Foreclosure Sales Listing (CivilView)** — https://salesweb.civilview.com/Sales/SalesSearch?countyId=48
- Same platform as Shawnee KS. 7 rows on 2026-12-07 ("last updated: 12/7/2026 1:30:00 PM"). Detail adds Court Case #
  (e.g. `25CV30916`), "Debt Amount", Attorney, status (Postponed etc.). Colorado sheriff sales are judicial foreclosures /
  executions (most CO mortgages go through the Public Trustee instead, which is not a court judgment).
- robots: none (404). Terms: none beyond disclaimer. Tag: **BUILDABLE** (tiny).

**5. Douglas County (CO) Sheriff's Civil Sales** — https://dcsheriff.net/sheriffs-office/divisions/civil-and-warrants/sheriffs-civil-sales/
- Holds: PDF notices (4 on 2026-12-07: `/documents/sheriff-sale-26000170.pdf/`, `sheriff-sale-26001177.pdf/`,
  `sheriff-sale-no-26001434.pdf/`, `26002185-notice-of-sheriff-sale.pdf/`). Sample PDF text: "CIVIL ACTION NO.2025CV30446",
  "SHERIFF'S SALE NO. 26002185", plaintiff, defendant(s) (debtor + junior lienholders), legal description, account #,
  street address, "Under a Judgement and Decree of Foreclosure entered on August 26, 2026", "Recorded Transcripts of
  Judgement are in the amount of $362,840.00", sale date.
- robots.txt: `User-agent: *` / `Crawl-delay: 30` (nothing disallowed). No terms found on the page.
- Tag: **BUILDABLE** (tiny, PDF parsing, honour 30 s crawl delay).

**6. Denver County Court public portal** — https://public.denvercountycourt.org/ (Case/Quick, Docket/Docket)
- Search by case/AB number or name+DOB; docket by courtroom/date with Export button; "Results displayed for cases with
  active future court dates only." Pages carry Google reCAPTCHA. robots (public.*) 404; www.denvercountycourt.org robots
  `User-agent: *` / `Disallow:`.
- Tag: **BLOCKED** (reCAPTCHA).

**7. Denver Sheriff foreclosure auctions** — denvergov.org page describes sales and a "pending sale list" but no list link
was found in the page HTML. Jefferson County sheriff-sales page (jeffcosheriffco.gov) had no list links in static HTML
(robots disallow only /api/, /_app/). Tag: not found.

Verdict CO: **covered-possible** — statewide forward hearing calendar CSV (lawsuit leads, not judgments) + two tiny sheriff
foreclosure-sale feeds. Court judgments themselves are PAID (vendors) and bulk is barred by CJD 05-01.

---

## Utah (UT)

**1. Utah Courts XChange** — https://www.utcourts.gov/xchange/ (subscription)
- Statewide district + justice court case index and dockets. Fees: $25 setup + $40/month incl. 500 searches; extra searches
  $0.35 and documents $1.00 (fee change reported by KSL; Utah Code 78A-2-301 eff. 2026-05-06). Login required.
- www.utcourts.gov returns HTTP 406 to curl (incl. robots.txt), so robots could not be read on that host.
- Tag: **PAID**.

**2. Utah court calendars** — https://legacy.utcourts.gov/cal/ (search by case/party/judge/attorney/date, updated weekdays 5:30am)
- robots.txt (legacy.utcourts.gov): "# Don't search PDF calendars" / `Disallow: /cal/` / `Disallow: /cal/*` (plus one
  line per court calendar PDF).
- Tag: **BLOCKED** (robots disallows /cal/).

**3. Utah County Sheriff sales page** — https://sheriff.utahcounty.gov/supportServices/judicial/sheriffSales now renders
"Page Not Found". Salt Lake County Sheriff publishes only a civil fee schedule ($600 writ-of-execution deposit on real
property). Tag: none found.

**4. MyCase** — free but only for the user's own cases (login). Tag: BLOCKED (login).

Verdict UT: **blocked** — XChange is paid; free calendars are robots-disallowed.

---

## Idaho (ID)

**1. iCourt Portal public case search** — https://mycourts.idaho.gov/ (301 → icourt.idaho.gov); legacy portal "available until 12/01/2026".
- Holds: statewide Odyssey case index/registers, judgments. Public users need no registration.
- Live: every request (`/`, `/robots.txt`, `/node/7` terms) → HTTP 403 Cloudflare managed challenge ("Just a moment...
  Enable JavaScript and cookies to continue"). WebFetch of the terms page also 403.
- Terms (from search snippet of https://icourt.idaho.gov/node/7, not read live): users must not "engage in, or allow, any
  activity that could compromise iCourt Portal security or iCourt Portal data"; data may not be used "for any illegal or
  unethical purposes".
- Bulk: ICAR 32 — bulk distribution of electronic court data is not allowed except at the court's discretion
  (scholarly, journalistic, political, governmental purposes). isc.idaho.gov/requests: "court rule does not require compiled
  data requests to be granted." isc.idaho.gov robots: `Disallow: /admin`, `/cdn-cgi/`, `/isc-network/`, `/__preview`,
  `/api/cms-page-preview`.
- Tag: **BLOCKED** (Cloudflare challenge; bulk barred by ICAR 32; REQUEST route is discretionary and purpose-limited).

**2. Canyon County Sheriff — Sales Listings (CivilView)** — https://salesweb.civilview.com/Sales/SalesSearch?countyId=68
- 1 row on 2026-12-07 ("last updated: 12/6/2026 4:15:00 PM"). Detail: Sheriff # `26-007997`, Court Case # `CV14-26-06139`,
  Opening Credit Bid, plaintiff, defendant(s), attorney. Idaho deeds of trust are mostly non-judicial, so sheriff sales here
  are judicial foreclosures/executions.
- robots: none (404). Tag: **BUILDABLE** (tiny).

Verdict ID: **covered-possible (tiny)** — only Canyon County sheriff sales; statewide portal blocked.

---

## Cross-state notes

- CivilView (`salesweb.civilview.com`, Pioneer/CivilView platform) county IDs in this region: Shawnee KS = 56,
  Larimer CO = 48, Canyon ID = 68. One fetcher covers all three (and other states' counties: NJ, PA, OH, IA, MN, TX
  constables, etc.). List page HTML table; details need the list-page session cookie.
- All three sheriff-sale feeds are **mortgage/judicial-foreclosure** judgments. Their "Approx. Judgment"/"Debt Amount"
  fields were `$0.00` on the sampled rows, so amounts may often be missing. They fit a "judgment foreclosure" debt kind,
  not unsecured consumer money judgments.
- Best paid options if the owner ever buys: SD judgment query ($2,500/yr, name + address + amount, date-range bulk; $3,000
  historical XML) and ND bulk CSV ($4,200/yr, weekly full civil file, but no commercial solicitation / resale).

## Hostnames touched

prodportal.kscourts.gov, casesearch.kscourts.gov, www.kscourts.gov, salesweb.civilview.com, www.snco.gov, www.dgcoks.gov,
www.jocogov.org, wycokck.org, www.nebraska.gov, publicsearch.ndcourts.gov, www.ndcourts.gov, bulkdata.ndcourts.gov,
ujs.sd.gov, ecourts.sd.gov, ujsjudgmentquery.sd.gov, courts.mt.gov, dcportal.pubcourts.mt.gov, www.wyocourts.gov,
www.coloradojudicial.gov, dcsheriff.net, www.denvercountycourt.org, public.denvercountycourt.org, www.denvergov.org,
www.jeffcosheriffco.gov, legacy.utcourts.gov, www.utcourts.gov, sheriff.utahcounty.gov, mycourts.idaho.gov,
icourt.idaho.gov, isc.idaho.gov.

## BUILDABLE sources

```yaml
- state: CO
  source_id: co.state.docket_calendar
  url: https://www.coloradojudicial.gov/dockets/export
  format: csv
  fields: [date, time, duration, name, case_number, hearing_type, location, appearance_type, courtroom]
  rows_estimate: "~550/day county civil (class C) statewide; ~670/day district civil (CV); forward window up to 6 months"
  notes: >
    GET /dockets/export?courtType=C&datesEventScheduled[0]=YYYYMMDD&datesEventScheduled[1]=YYYYMMDD&caseClass=C
    (optionally &courtLocations[0]=<county id>, e.g. 18=Douglas). Also courtType=D&caseClass=CV.
    Today/future only (past ranges return HTTP 204). Hearing calendar = lawsuit-filed / pre-judgment leads, one row per
    party; no judgments, amounts or addresses. Excludes Denver County Court. robots allows /dockets; open policy question
    under CJD 05-01 sec 4.30 (bulk). Filter to classes C/CV only (drop DR/JV/restraining orders).
- state: CO
  source_id: co.larimer.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=48
  format: html-table
  fields: [sheriff_no, sale_date, plaintiff, defendant, address, court_case_no, debt_amount, attorney, parcel_no, status_history]
  rows_estimate: "~5-10 open at a time"
  notes: >
    List page then /Sales/SaleDetails?PropertyId=<id> with the list-page cookie. Judicial foreclosure sales.
    No robots.txt (404), no terms.
- state: CO
  source_id: co.douglas.sheriff_sales
  url: https://dcsheriff.net/sheriffs-office/divisions/civil-and-warrants/sheriffs-civil-sales/
  format: pdf
  fields: [civil_action_no, sheriff_sale_no, plaintiff, defendants, legal_description, account_no, address, decree_date, judgment_amount, sale_date, attorney]
  rows_estimate: "~4 notices at a time"
  notes: >
    Scrape page for links matching /documents/*sheriff-sale*.pdf/ and parse with pdftotext. robots Crawl-delay: 30.
- state: KS
  source_id: ks.shawnee.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=56
  format: html-table
  fields: [sheriff_no, sale_date, plaintiff, defendant, address, court_case_no, approx_judgment, attorney, parcel_no, status_history]
  rows_estimate: "~8-15 open at a time; weekly sales"
  notes: >
    Same CivilView fetcher. Status filter Open / Sold\Cancelled. Case numbers like SN-2026-CV-000348.
- state: ID
  source_id: id.canyon.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=68
  format: html-table
  fields: [sheriff_no, sale_date, plaintiff, defendant, address, court_case_no, opening_credit_bid, attorney, parcel_no, status_history]
  rows_estimate: "~1-5 open at a time"
  notes: Same CivilView fetcher. Case numbers like CV14-26-06139.
```

Per-state verdicts:
- KS: covered-possible (Shawnee sheriff foreclosure sales only; statewide portal login + Cloudflare, bulk barred by Rule 22).
- NE: blocked (JUSTICE $17/search with no-redistribution term; free calendar has reCAPTCHA).
- ND: blocked (NDCRI judgment search behind bot challenge; full civil CSV is PAID $4,200/yr).
- SD: blocked (judgment query login + $4/search or $2,500/yr; eCourts login).
- MT: blocked (search-only name/case index, no amounts; portal unreachable to verify robots).
- WY: blocked (no remote trial-court access; host denies automated access).
- CO: covered-possible (statewide forward hearing-calendar CSV = suit leads; Larimer + Douglas sheriff sales; judgments PAID via vendors).
- UT: blocked (XChange paid; calendars robots-disallowed).
- ID: covered-possible (Canyon sheriff sales only; iCourt behind Cloudflare, bulk barred by ICAR 32).
