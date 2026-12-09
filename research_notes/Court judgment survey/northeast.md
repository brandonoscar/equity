# Court judgment survey: Northeast (CT, ME, MA, NH, NJ, NY, PA, RI, VT)

Checked 2026-12-07. Brief: `cj_brief.md` (court money judgments, small-claims / magisterial judgments, judgment dockets, writs of execution, sheriff execution sales).
Tags: [LIVE] fetched in this session; [SEARCH] web-search snippets only; [UNVERIFIED] inference.

Already covered elsewhere (not repeated): NYC ACRIS recorded judgments; OCA landlord-tenant XML (de-identified, `Republished court judgment datasets/ny_courts_lt.md`); NJ DOL WALL / Wage Violation Watchlist; PA L&I lists; Allegheny WPRDC tax liens; Washington Co PA sheriff-sale ArcGIS layer (`More free judgment sources/arcgis_socrata_sweep.md` #4); Philadelphia Carto tax balances; Debt Collection Lab CT aggregates.

## Summary

| State | Best court-judgment source | Tag |
|---|---|---|
| PA | UJS Web Portal, Magisterial District civil (MJ-CV) and landlord-tenant (MJ-LT) dockets, Date Filed search + PDF docket sheets with judgment amount | BUILDABLE (search portal with date-range mode; see caveats) |
| PA | Tyler CivilView sheriff sales: Philadelphia, Montgomery, Lehigh | BUILDABLE (mostly mortgage-foreclosure and tax writs) |
| NJ | Tyler CivilView sheriff sales: 17 counties | BUILDABLE (writs of execution, almost all foreclosure) |
| NJ | Civil Judgment and Order Docket (statewide liens) | BLOCKED online (Incapsula + bot notice); PAID as reports |
| NY | WebCivil / eCourts / NYSCEF / county clerk dockets | BLOCKED (Cloudflare, NYSCEF terms); OCA LT XML has no names |
| CT | civilinquiry.jud.ct.gov (civil + small claims) | BLOCKED (robots `Disallow: /`) |
| MA | MassCourts (Odyssey) | BLOCKED (Trial Court Rule 4 bars bulk; attorney terms bar scraping) |
| ME | re:SearchMaine | BLOCKED (account required) |
| NH | Case Access Portal / LUCIE | BLOCKED (host 403 to us; account required per search) |
| RI | publicportal.courts.ri.gov | BLOCKED (DataDome CAPTCHA) |
| VT | portal.vtcourts.gov | BLOCKED (reCAPTCHA on search) |

---

## Pennsylvania

### PA-1. UJS Web Portal (statewide Magisterial District Judge civil and LT dockets) [LIVE]

- URL: https://ujsportal.pacourts.us/CaseSearch (note `.us`; `ujsportal.pacourts.gov` does not resolve).
- What it holds: every PA magisterial district court (MDJ) case, plus Common Pleas criminal/misc. MDJ civil (`MJ-xxxxx-CV-nnnnnnn-yyyy`, claims up to $12,000) and landlord-tenant (`MJ-xxxxx-LT-...`) are the money-judgment dockets. Common Pleas civil (prothonotary) cases are not in it (portal notice: "...civil cases in the Courts of Common Pleas" do not display).
- Access: no login, no CAPTCHA (checked the search page HTML: no captcha/recaptcha/turnstile markup). Search by **Date Filed** with optional County / MDJS Court Office; `data-aopc-maxAllowedLimit="180"` days per query. POST form with an ASP.NET `__RequestVerificationToken` from a GET of the same page (cookie jar needed).
- Live tests (HTTP 200):
  - Dauphin, filed 2026-11-02..03: 559 result rows (309 MJ-TR, 79 MJ-LT, 49 MJ-CR, 46 MJ-CV, ...).
  - Allegheny, filed 2026-11-03 (one day): 581 rows (64 CV, 66 LT).
  - Allegheny, 2026-11-02..13: only 840 rows, 523 of them dated 11/13 -> **results are truncated** for wide windows. Query one county per day; split by MDJS Court Office when a day is large.
- Result grid columns: Docket Number, Court Type, Case Caption ("Plaintiff v. Defendant"), Case Status, Filing Date, Primary Participant(s), Date Of Birth(s) (blank for civil), County, Court Office, plus links `/Report/MdjDocketSheet?docketNumber=...&dnh=...` and `/Report/MdjCourtSummary?...`.
- Docket sheet (PDF, `pdftotext -layout` parses cleanly), sample MJ-12101-CV-0000282-2026 with names replaced:
  ```
  Claim Amount: $7,519.96   Judgment Amount: $7,743.21   File Date: 06/02/2026  Case Status: Closed  County: Dauphin
  CASE PARTICIPANTS: Defendant <DEFENDANT NAME>  Harrisburg, PA 17110 | Plaintiff <CREDITOR LLC>  Los Angeles, CA 90010
  DISPOSITION: Default Judgment for Plaintiff  07/28/2026
  JUDGMENT DETAILS: Defendant <NAME>  Plaintiff <CREDITOR>  Joint/Several $0.00  Individual $7,743.21  Net Judgment $7,743.21
  Judgment Components: Costs $223.25; Civil Judgment $7,519.96
  ATTORNEY: name, bar no., firm address
  DOCKET ENTRIES: 07/28/2026 Judgment Entered ...
  ```
  LT docket sheets also carry Monthly Rent and possession judgments.
- Fields available: docket number, court office, filing date, parties (name, role), party **city/state/ZIP only** (street address excluded by policy), claim amount, judgment amount and components, disposition and date, joint/several, attorney, docket entries (later satisfaction / appeal / transfer to Common Pleas entries appear here).
- Volume [UNVERIFIED estimate]: ~50-65 MJ-CV plus ~65-80 MJ-LT filings per weekday in Allegheny alone; statewide likely 200k-300k MJ civil + LT filings a year.
- robots.txt: `https://ujsportal.pacourts.us/robots.txt` returns the portal's HTML "Error Page" (no robots file). No disallow.
- Terms (`/Home/Terms`, quoted): "Users of this system assume all risks associated with its use..." and "The Unified Judicial System and its related personnel make no representation as to the accuracy, completeness, or utility, and assume no liability for any general or specific use of the information provided herein." Nothing on automated access, bulk download or commercial use.
- Policy: Electronic Case Record Public Access Policy of the UJS (amended, eff. 1/1/2022), https://www.pacourts.us/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf:
  - §2.00(B) "The public may inspect and obtain electronic case records, except as provided by law or as set forth in this policy."
  - §3.00(F) excludes "a party's street address, except the city, state, and ZIP code may be released".
  - §1.00(K) a bulk request is "any request, regardless of the format ... for all or a subset of electronic case records"; §3.10(A) bulk distribution "shall be permitted for data that is not excluded from public access", "to the extent that adequate resources and technical capabilities exist".
  - Fees for AOPC bulk requests [SEARCH]: older notices $78/hour ($28 staff + $50 computer), a later amendment $80/hour staff only. Tag the official bulk route **REQUEST/PAID** (AOPC, not sent).
- Tag: **BUILDABLE**, with owner questions below. It is a search portal, but robots and terms do not forbid automation and it has a date-range mode.
- Owner questions:
  - The policy routes "all or a subset" requests to AOPC bulk distribution. Is systematic Date-Filed harvesting through the web portal acceptable, or should we buy the AOPC bulk extract instead? Not decided here.
  - Limited-access cases (Act 5 of 2016 etc.) drop out of the portal. Re-check and delete when cases vanish. Check whether PA has enacted eviction-record limited access for MJ-LT cases [UNVERIFIED].
  - Rate: keep it slow (one county-day per request, several seconds apart). Each docket sheet is a separate PDF fetch.

### PA-2. Tyler CivilView sheriff sales: Philadelphia, Montgomery, Lehigh [LIVE]

See NJ-1 for the platform, robots and terms. PA county ids: Philadelphia 60, Montgomery 23, Lehigh 51.
- Philadelphia (countyId=60): 1,400 open listings. List columns: Book & Writ, OPA #, Address, Plaintiff. 562 have plaintiff "CITY OF PHILADELPHIA" (tax/municipal-claim writs). Detail page fields: Sheriff #, Court Case # (e.g. `240102618`), Book & Writ, Sales Date, Attorney, Plaintiff, OPA #, Property Address, Ward, **Debt Amount**, Minimum Bid, **Sale Type** (e.g. "MORTGAGE FORECLOSURE"), status history. **No defendant name** on Philadelphia pages, so it joins only via OPA #.
- Montgomery (23): 193 open listings; plaintiffs include municipalities and school districts (municipal claims) and mortgagees.
- Lehigh (51): 157 open listings; the list carries Attorney, Parcel #, Court Case #. Includes non-mortgage judgment-creditor executions, e.g. sample detail: Plaintiff <INDIVIDUAL>, Defendant <INDIVIDUAL>, Court Case 2021-FC-0844, Debt Amount $26,112.30, Parcel, status history.
- Tag: **BUILDABLE** (html-table). Kind is mainly `foreclosure` / `tax_lien`. Where Sale Type or plaintiff shows a judgment writ, the row is a court money judgment.

### PA-3. Other PA court indexes

- Philadelphia FJD Civil Docket Access, https://fjdefile.phila.gov/efsfjd/zk_fjd_public_qry_00.zp_main_idx [LIVE]: robots.txt 404, but the page runs Google reCAPTCHA (`grecaptcha.execute(...)`). **BLOCKED** (CAPTCHA). Bulk is **PAID** under the FJD Nonrecurring Request process ($85/hour programming + $300/report [SEARCH], https://www.courts.phila.gov/pdf/accesspolicy/Nonrecurring-Request-Form.pdf).
- Montgomery County prothonotary PSI viewer, https://courtsapp.montcopa.org/psi/v/search/case [LIVE]: redirects to `/psi/auth/init`, Cloudflare Turnstile challenge. **BLOCKED** (CAPTCHA).
- Allegheny Department of Court Records, https://dcr.alleghenycounty.us/ [LIVE]: Civil/Family search is offered next to "Register / User Logon". **SEARCH-ONLY**. Not pursued further (name search; no date mode seen).
- Other prothonotaries: per earlier notes, bulk is priced or in-office only. Use PA Right-to-Know requests (**REQUEST**).

PA verdict: **covered-possible** (UJS MDJ civil/LT; CivilView sheriff sales).

---

## New Jersey

### NJ-1. Tyler CivilView "Sales Web" sheriff sales (writs of execution) [LIVE]

- URL: https://salesweb.civilview.com/ (county index), list `GET /Sales/SalesSearch?countyId=N`, detail `GET /Sales/SaleDetails?PropertyId=N`. The detail page 302-redirects unless the session cookie from the county list is present (use a cookie jar). History: `POST /Sales/SalesSearch?countyId=N` with `IsOpen=false` returns Sold/Cancelled. Bergen gave 340 rows dated 12/10/2025..9/8/2026, so about one year back.
- NJ counties and open-listing counts (2026-12-07): Atlantic 25 (65), Bergen 7 (115), Burlington 3 (69), Camden 1 (150), Cape May 52 (32), Cumberland 6 (45), Essex 2 (170), Gloucester 19 (164), Hudson 10 (71), Hunterdon 32 (24), Middlesex 73 (182), Monmouth 8 (87), Morris 9 (107), Ocean 85 (0; last updated 2/27/2026), Passaic 17 (100), Salem 20 (25), Union 15 (66). About 1,470 open, plus about a year of sold/cancelled history. Not on CivilView: Mercer, Somerset, Sussex, Warren.
- List columns: Sheriff #, (Status), Sales Date, Plaintiff, Defendant, Address. Lists refresh every 30 minutes, and each county page carries a "last updated" stamp.
- Detail fields: Sheriff #, Court Case # (Superior Court docket, e.g. `F0031322`), Sales Date, Plaintiff, Defendant(s), Address, full sale-notice text ("By virtue of the above stated Writ of Execution ..."), "approximate amount due on this execution is $NNN", Approx. Upset, Attorney, Parcel # (Lot/Block), status history.
  Sample (names replaced): `F-25003031 | 12/11/2026 | <PLAINTIFF TRUST> | <DEFENDANT 1> AND <DEFENDANT 2> | <street> HILLSDALE NJ 07642 | Docket F0031322 | amount due $453,221.77 | LOT 4, BLOCK 1118`.
- Content: almost all are Chancery **foreclosure** writs (F-dockets). A few dozen per county have non-mortgage plaintiffs (condo associations, individuals, municipalities). Some may be money-judgment executions; check the docket prefix in the detail (F = foreclosure; DJ/J/L/DC = law-division money judgments).
- robots.txt: `https://salesweb.civilview.com/robots.txt` returns an IIS 404 page (no robots file).
- Terms: no terms-of-use link on the site. The county header text (e.g. Bergen) says: "This site is provided as a public service by the Bergen County Sheriff's Office and is only intended to be general summary information to the public. The Bergen County Sheriff's Office does not warrant the accuracy, completeness, or timeliness of this information." No prohibition on automated access.
- Tag: **BUILDABLE** (html-table). Mostly `foreclosure` kind ("counted, not added to open amounts" in debt_kinds.yaml).
- Owner question: the NJ Judiciary's 2024 bot notice (below) covers "Judiciary systems". CivilView is run by county sheriffs and Tyler, not the Judiciary, so it does not appear to apply. Owner to confirm.

### NJ-2. NJ Judiciary Judgment Search / Civil Judgment and Order Docket (CJOD)

- URL: https://portal.njcourts.gov/webe40/JudgmentWeb/jsp/judgmentSearch.faces [LIVE]: HTTP 200 with body "Request unsuccessful. Incapsula incident ID: ...". Bot wall.
- portal.njcourts.gov/robots.txt returns the NJCourts Online **Login** page.
- NJ Judiciary notice "Reminder: Prohibition of use of technology scripts or bots to capture or transmit data" (dated March 19, 2024), https://njcourts.gov/notices/notice-reminder-prohibition-of-use-of-technology-scripts-or-bots-capture-or-transmit-data [LIVE via fetch]: "effective Monday, March 25, 2024, any user who attempts to access or transmit Judiciary data and information using automation" will have their access "to all Judiciary systems immediately revoked."
- Civil/foreclosure case jacket search requires registration [SEARCH].
- Paid routes [SEARCH]: Electronic Access Program at $4/minute, screen-by-screen, no download. "Data Reports for Sale" from the Superior Court Clerk's Office: CJOD statewide lien judgments 1984-present, mostly on paper, price by estimate (record layout: https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf).
- Tag: **BLOCKED** (bot notice + Incapsula + login) for the portal; **PAID** for CJOD reports.

NJ verdict: **covered-possible** (CivilView sheriff writ sales, foreclosure-heavy). There is no free source of general money judgments.

---

## New York

- nycourts.gov, ww2.nycourts.gov, iapps.courts.state.ny.us (WebCivil Local / Supreme, eCourts) [LIVE]: robots.txt fetch returns **HTTP 403** (Cloudflare challenge). NYSCEF FAQ (per earlier note): data "may not be mined or sold, or used in any pay-for-use application", and bots are barred. Tag **BLOCKED**.
- OCA landlord-tenant XML: de-identified (no names). Covered in `ny_courts_lt.md`, not built.
- County clerk judgment dockets (lien-bearing Supreme / County / transcripted Civil Court judgments): per-county name search. **SEARCH-ONLY**, no free bulk found (see `recorded_judgment_indexes.md`).
- Sheriff execution sales of real property (CPLR 5236) [SEARCH/LIVE]: Erie County Sheriff Civil Enforcement page (https://www4.erie.gov/sheriff/civil-enforcement-division; robots allows `/sheriff/`) has no sales list on the page today. Notices are one-off PDFs (e.g. `.../files/2025-09/453600b.pdf`). Rockland and Monroe post single PDFs too. NYC Finance auctions page is stale (2021). Not a feed. Tag **SEARCH-ONLY** (ad hoc PDFs).
- NYC Open Data (catalog searched for judgment / small claims / eviction / civil case / court): only the already-known sets (Evictions, OATH, Housing Litigations, `pjgc-h7uv`). Nothing new.

NY verdict: **blocked** (Cloudflare and NYSCEF terms on court systems; OCA bulk is de-identified).

---

## Connecticut

- Civil / Housing / Small Claims case look-up, https://civilinquiry.jud.ct.gov/ [LIVE] robots.txt:
  ```
  User-agent: *
  Disallow: /
  Allow: /LegalNoticeList.aspx
  ```
  **BLOCKED** (robots).
- Pending foreclosure sales, https://sso.eservices.jud.ct.gov/foreclosures/Public/PendPostbyTownList.aspx [LIVE]: robots.txt `User-agent: * / Disallow: /`. **BLOCKED** (robots).
- www.jud.ct.gov robots.txt: only specific PDFs disallowed for `*`, but `User-agent: ClaudeBot / Disallow: /` and `User-agent: anthropic-ai / Disallow: /`. There is no judgment data on that host anyway.
- data.ct.gov (catalog searched): only Eviction Lab aggregates (`iwqf-7atz`, `j5dt-tcp7`: tract/week counts, no names) and DEEP enforcement (already known). No court judgment data.
- Debt Collection Lab CT case files: request-only (see earlier notes). **REQUEST**.

CT verdict: **blocked** (robots disallow on all judicial case hosts).

---

## Massachusetts

- MassCourts (Tyler Odyssey), https://www.masscourts.org/ [LIVE]: robots.txt allows everything except one honeypot path, with `Crawl-delay: 60`. But:
  - Trial Court Rule XIV, Uniform Rules on Public Access, Rule 4 [LIVE, mass.gov]: "Requests for bulk distribution of court record information shall not be granted except where explicitly required by law, court rule, or court order." Note: "It is the policy of the Trial Court not to provide bulk distribution of electronic court data. An attempt to duplicate in whole or substantial part any of the case management databases would be burdensome..."
  - Rule 5(a)(1)(ii): "Civil cases may be searched by party name, case number, or other criteria as set by the Chief Justice of the Trial Court." Remote access is "subject to ... terms and conditions for use of the public portal website".
  - Attorney Portal terms [SEARCH]: no "data scraping", meaning "the use of a computer program or other automated process or technique to extract or collect data from the Trial Court's case management system".
  - Tag **BLOCKED** (Rule 4 policy against bulk; scraping prohibition). The public-portal terms themselves could not be read (the Wicket app needs JS).
- MA civil filing statistics (XLSX by county/month): aggregate only, no names.

MA verdict: **blocked** (court rule).

---

## Maine

- re:SearchMaine (Tyler), described at https://courts.maine.gov/ecourts/access.html [LIVE]: "To search for an electronic court record remotely on re:SearchMaine you must first register for an account. There is no fee to register and conduct searches." The public sees only the Registry of Actions, and only in eFiling counties.
- courts.maine.gov robots.txt: 404. researchme.tylerhost.net: 403.
- Bulk: governed by Maine Rules of Electronic Court Systems (https://courts.maine.gov/rules/text/mrecs.pdf); operative bulk provisions not confirmed [SEARCH]. Tag **REQUEST** at most.
- Tag **BLOCKED** (login required).

ME verdict: **blocked** (account required).

---

## New Hampshire

- www.courts.nh.gov: robots.txt returned **HTTP 403** (Akamai edge block) to this container.
- Public case access [SEARCH]: the old Case Access Portal covered Superior civil and Circuit e-filed civil/small claims. A replacement, "LUCIE", reportedly launched in 2026 and needs a free account (third-party source, unverified).
- Tag **BLOCKED** (account required per search; host refuses us).

NH verdict: **blocked**.

---

## Rhode Island

- Public Portal, https://publicportal.courts.ri.gov/PublicPortal/ [LIVE]: HTTP 403 with DataDome challenge (`ct.captcha-delivery.com/c.js`). robots.txt 404.
- www.courts.ri.gov robots.txt: `Disallow: /*AllItems.aspx`, `Disallow: /Lists/`. No case data there.
- Tag **BLOCKED** (CAPTCHA / bot wall).

RI verdict: **blocked**.

---

## Vermont

- Public Portal, https://portal.vtcourts.gov/Portal/Home/Dashboard/29 [LIVE]: page settings `{"CaptchaEnabled":true,"CaptchaDisabledForAuthenticated":true,...}` and a Google reCAPTCHA widget on Smart Search. robots.txt 404. (`publicportal.courts.vt.gov` does not answer.)
- Scope [SEARCH]: anonymous users may view Civil Division and Judicial Bureau case summaries. Vermont Rules for Public Access to Court Records allow remote access to civil records only, not criminal/family/probate (12 V.S.A. § 5).
- Tag **BLOCKED** (CAPTCHA unless logged in).

VT verdict: **blocked**.

---

## Per-state verdicts

- CT: blocked: robots `Disallow: /` on civilinquiry and foreclosure hosts.
- ME: blocked: re:SearchMaine needs an account.
- MA: blocked: Trial Court Rule 4 bars bulk; scraping prohibited.
- NH: blocked: account-based portal; host 403.
- NJ: covered-possible: CivilView sheriff writ sales (foreclosure-heavy). Judiciary judgment search blocked (bot notice); CJOD reports PAID.
- NY: blocked: Cloudflare + NYSCEF terms; OCA bulk de-identified.
- PA: covered-possible: UJS MDJ civil/LT date-filed search + docket PDFs; CivilView sheriff sales (Phila, Montgomery, Lehigh).
- RI: blocked: DataDome CAPTCHA.
- VT: blocked: reCAPTCHA on portal search.

## BUILDABLE sources

```yaml
- state: PA
  source_id: pa.ujs.mdj.civil_judgments
  url: https://ujsportal.pacourts.us/CaseSearch
  format: html-table   # result grid; per-case docket sheet is PDF (pdftotext -layout)
  fields: [docket_number, court_office, county, filing_date, case_status, caption, plaintiff, defendant,
           party_city, party_state, party_zip, claim_amount, judgment_amount, judgment_components,
           disposition, disposition_date, joint_several, attorney, docket_entries]
  rows_estimate: "~200k-300k MJ civil + LT filings/yr statewide (unverified); Allegheny ~65 CV + ~65 LT per weekday"
  notes: >
    GET /CaseSearch (keep cookies) -> read __RequestVerificationToken; POST /CaseSearch with
    SearchBy=DateFiled, AdvanceSearch=true, FiledStartDate=YYYY-MM-DD, FiledEndDate=YYYY-MM-DD,
    County=<name> (optional MDJSCourtOffice). Max 180-day window, but results truncate (~840 rows
    seen), so query one county per day and split by court office if large. Keep rows whose docket
    contains -CV- or -LT-; fetch /Report/MdjDocketSheet?docketNumber=..&dnh=.. (dnh from the grid)
    for judgment amounts. No street address (policy 3.00F). Re-poll closed cases for satisfactions;
    drop cases that disappear (limited access). Owner to confirm portal harvesting vs AOPC bulk
    request (policy 3.10). Date range: MDJS history back to the 1990s+ (unverified); start with
    rolling 2-3 years.
- state: PA
  source_id: pa.civilview.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=60   # also 23 (Montgomery), 51 (Lehigh)
  format: html-table
  fields: [sheriff_number, book_writ, court_case_number, sale_date, plaintiff, defendant, address,
           opa_or_parcel, attorney, debt_amount, minimum_bid, sale_type, status_history]
  rows_estimate: "~1,750 open (Phila 1,400, Montgomery 193, Lehigh 157) + ~1 yr sold/cancelled"
  notes: >
    GET list per countyId (cookie jar), then GET /Sales/SaleDetails?PropertyId=N with the same
    session. Sold/cancelled history: POST /Sales/SalesSearch?countyId=N, IsOpen=false.
    Philadelphia detail has no defendant name (join by OPA #); Sale Type distinguishes mortgage
    foreclosure / tax / judgment writs. Mostly foreclosure + municipal-claim kinds.
- state: NJ
  source_id: nj.civilview.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=7
  format: html-table
  fields: [sheriff_number, court_case_number, sale_date, status, plaintiff, defendant, address,
           parcel_lot_block, attorney, amount_due_on_execution, upset_price, status_history]
  rows_estimate: "~1,470 open across 17 counties + ~1 yr sold/cancelled (Bergen 340)"
  notes: >
    countyIds: Atlantic 25, Bergen 7, Burlington 3, Camden 1, Cape May 52, Cumberland 6, Essex 2,
    Gloucester 19, Hudson 10, Hunterdon 32, Middlesex 73, Monmouth 8, Morris 9, Ocean 85 (stale),
    Passaic 17, Salem 20, Union 15. Same endpoints as PA. "Amount due on this execution" is parsed
    from the notice text. Docket prefix F = foreclosure (kind foreclosure); keep non-F dockets as
    court_judgment writs. Refreshed every 30 min on weekdays.
```
