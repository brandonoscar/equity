# Midwest recorder and civil-judgment sweep (OH, MI, IN, IL outside Cook, WI, MN, IA, MO)

Checked 2026-12-10. Tags on each line:
- **[LIVE]**: I fetched it in this session with `curl` and an honest non-browser User-Agent (`equity-records-research/0.1 (non-browser research script; honors robots.txt)`). I did not log in, solve or bypass a CAPTCHA, pay, or submit any request form. Each site got a few light requests.
- **[SEARCH]**: web-search snippets only; not fetched.
- **[PRIOR]**: settled in earlier notes, listed so this file stands alone. Those notes are `Court judgment survey/midwest.md`, `Court judgment survey/recorder_indexes.md`, `Recorder data records laws by state/midwest.md` and `Republished court judgment datasets/*.md`.

Source tags: **BUILDABLE**, **SEARCH-ONLY**, **PAID**, **BLOCKED**, **NOT USEFUL**. **UNVERIFIED** means the host could not be reached from here.

Method note: earlier sweeps sent `Mozilla/5.0`. This one used a non-browser UA, so some 403s below may be WAF rules keyed on the User-Agent: Kent MI, Lake IL, Milwaukee County and the Cuyahoga GovOS page. No browser UA was tried. Summit OH EagleWeb gave a proxy 502. Montgomery OH RISS and Akron Municipal Court reset the connection, so all three are UNVERIFIED. No real person's name or address appears below.

**Bottom line:** the only new BUILDABLE source in these eight states is the **Hamilton County OH Recorder's Acclaim "Record Date" index**. It returns every instrument recorded on a given day as JSON, with no login and no CAPTCHA for that search type, back to at least 1996. Everything else falls into one of these groups:
- a vendor platform that is CAPTCHA-gated, paid or robots-disallowed (Fidlar DirectSearch/AVA, Tapestry, Laredo, GovOS CountyFusion, GovOS PublicSearch, RecordEASE, LandShark, USLandRecords);
- a login (Iowa Land Records, re:SearchOH);
- a search-only portal (DuPage, Oakland, Macomb, Iowa Courts Online, MN eCRV).

No Ohio clerk or municipal court was found with a bulk or open certificate-of-judgment or civil-judgment file.

---

## Q1. Per state: statewide land-records or judgment indexes

### Takeaway
Only Iowa has a statewide land-records index (Iowa Land Records, all 99 counties). It is free, but every user needs an account, so it is BLOCKED (login). Iowa Courts Online is the only statewide court docket here open without registration, and it is a per-case/per-name search (SEARCH-ONLY). Every other statewide court system is CAPTCHA-gated, robots-blocked, login-only or paid (settled earlier). The WI and MN statewide transfer-return systems are deed-only. WI's is behind a cookie-gated tax portal; MN offers search by parcel ID only, and its download API is for local governments.

### Cited Findings
**Iowa**
- **Iowa Land Records** (all 99 counties):
  - The site says: "To help keep the system secure, all users are required to create a free account. There are no fees associated with Iowa Land Records Search." [LIVE] — [iowalandrecords.org/resources/search](https://iowalandrecords.org/resources/search/)
  - robots.txt disallows only `/wp/wp-admin/`. [LIVE] — [robots](https://iowalandrecords.org/robots.txt)
  - Passwords must change every 90 days, accounts go inactive after 120 days without a login, and there is a daily limit on views/downloads, with a request form for more. [SEARCH] — [ILR search page](https://iowalandrecords.org/search-records/)
  - **BLOCKED (login).**
- **Iowa Courts Online** (statewide docket):
  - The page says: "Anyone with Internet access can view the public docket. Registration or subscription is not required." Documents can be viewed only "on a public access terminal" at the courthouse. [LIVE] — [ESAWebApp/DefaultFrame](https://www.iowacourts.state.ia.us/ESAWebApp/DefaultFrame)
  - `/robots.txt` redirects to `/ESAWebApp/robots.txt`, which is 404 (no rules). [LIVE]
  - The paid "Advanced Case Search" subscription still gives no document access. [SEARCH] — [jbconnect: registered user](https://jbconnect.iowacourts.gov/support/solutions/articles/15000065512-what-is-a-registered-user-)
  - The login page warns that use "implies consent to monitoring". [SEARCH] — [ESALogin](https://www.iowacourts.state.ia.us/ESAWebApp/ESALogin.jsp)
  - **SEARCH-ONLY.**

**Wisconsin**
- **WI DOR Real Estate Transfer Return (RETR):**
  - `propertyinfo.revenue.wi.gov` redirects to `tap.revenue.wi.gov/mta/?Link=RETRSearch`, and the eRETR data page redirects to `?Link=RETRHistoric`. Both return "Your browser appears to have cookies disabled. Cookies are required to use this site." [LIVE] — [eRETR data home](https://revenue.wi.gov/Pages/ERETR/data-home.aspx)
  - DOR says five years of RETR data is available to the public, with a historical download. A new system launched in January 2026. [SEARCH] — [WI property sales info](https://propertyinfo.revenue.wi.gov); [RETR status update](https://www.revenue.wi.gov/Pages/SLF/Assessor-News/2026-02-24.aspx)
  - Deed transfers only (no mortgages or liens). **SEARCH-ONLY / UNVERIFIED download.**
- **WCCA:** CAPTCHA; REST costs $12,500/yr. [PRIOR] — [REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)

**Minnesota**
- **eCRV public search:** HTTP 200 at `ecrvsearch.revenue.mn.gov/openParcelIdSearch`. robots.txt returns a JSON 404 (no rules). [LIVE] — [eCRV search](https://ecrvsearch.revenue.mn.gov/openParcelIdSearch)
- **eCRV Web Services download:** returns at most 100 eCRVs per request, and "a user is only able to download eCRVs for their local government agency". [SEARCH] — [eCRV Web Services API](https://revenue.state.mn.us/book/export/html/14521)
- **SEARCH-ONLY** (by parcel ID; transfers only).
- **MCRO** bans bots in its terms; the judgments extract is about $750 plus $150/month. [PRIOR] — [MCRO terms](https://publicaccess.courts.state.mn.us/Home/Terms)

**Michigan, Indiana, Illinois, Missouri, Ohio**
- No statewide recorder index in any of them. Recording is county-by-county (statutes in [PRIOR] `Recorder data records laws by state/midwest.md`).
- Statewide courts, all settled earlier [PRIOR]:
  - MiCOURT: hCaptcha, and the API needs a key plus OAuth.
  - Indiana MyCase: terms and robots ban robots; OJA bulk is $0.01–$0.15/case or $88/hr.
  - re:SearchIL: needs an account.
  - Missouri Case.net: robots disallow plus COR 2.02 scraper ban.
- **Ohio re:SearchOH (Tyler):** `researchoh.tylerhost.net` returned 403 to `/` and `/robots.txt`. [LIVE] Lucas County moved its general-division case information to "re:SearchOH and Justice Case Access" on 2026-01-06. [SEARCH] — [Lucas Online Dockets](https://lucascountyoh.gov/3707/Online-Dockets). **BLOCKED** (403; Tyler re:Search portals require registration, per [PRIOR] re:SearchIL).
- **Indiana Gateway** (`gateway.ifionline.org`): the "Indiana Gateway for Government Units" home page has login links, and robots.txt is 404. [LIVE] — [Gateway](https://gateway.ifionline.org/) It carries local-government finance reporting. Sales disclosures are already loaded as `in.dlgf.sales_disclosures`. **NOT USEFUL** for recorder or judgment data.

### Inferences
- Iowa is the one state where a free account would open a statewide recorder index, but the project rule treats even free accounts as a login. If the owner ever relaxes that rule for Iowa Land Records, the daily view cap still rules out bulk use.
- The statewide transfer systems (WI RETR, MN eCRV) add deeds and prices only. They neither help with mortgages and releases nor replace a recorder index. The parcel and sales loads already cover most of their value.

### Gaps
- I did not walk Iowa Courts Online's frameset past `SelectFrame` (the second fetch returned an empty body). So I did not confirm whether its trial-court search has a CAPTCHA or terms, or whether it can search by filing date rather than by name or case number. A scripted daily search would need a filing-date or judgment-date search mode; I did not confirm one exists.
- I did not confirm whether the WI RETR historic download works with only a cookie (no login), or what its file layout is.

## Q2. Per big county: platform, bulk files or open index pages, robots/terms, cost

### Takeaway
Of about 25 big-county recorders checked, one is buildable: **Hamilton OH (Harris Acclaim)**. Its one-day "Record Date" search returns JSON with grantor, grantee, document type, instrument number, book/page, recording date and (from about 2000 on) the auditor parcel number. It lists 900+ instruments per weekday and works back to at least 1996.

The rest:
- **CAPTCHA-gated:** St. Louis City (Fidlar DirectSearch, reCAPTCHA v3 on every search); Oakland MI (reCAPTCHA keys wired into the app; not confirmed per search).
- **Bot-walled:** Cuyahoga (GovOS behind Cloudflare). Kent, Lake IL and Milwaukee County returned 403 to this UA (possibly UA-based).
- **Bot check on a search-only form:** DuPage (ASP.NET NoBot control).
- **Paid:** Wayne MI ($6 per 15 minutes), Lake IN (Onyx account and cart), Dane (Tapestry/Laredo), Hennepin and Ramsey (RecordEASE), MN LandShark counties.
- **Search-only:** Macomb (free name search; advanced search $25/day).
- **Unreachable from here:** Summit EagleWeb, Montgomery RISS.

### Cited Findings
**Ohio**

*Hamilton County Recorder (Acclaim)*
- Search: `https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/Search/SearchTypeRecordDate`. The page says "Select a recording date to see all documents recorded on that date. Only one day may be viewed at a time." It shows "Welcome, Guest" (no login). [LIVE]
- **CAPTCHA:** the page loads the reCAPTCHA v3 script (`recaptcha/api.js?render=...`). The search-button handler's captcha branch is rendered as `if (false === true)`, with the comment "Captcha logic will get execute if it applicable for search type". So no CAPTCHA token is requested for this search type. [LIVE]
- **Test:** I POSTed `Date=12/01/2026` to the form, then POSTed `page=1&pageSize=500` to `/AcclaimWebLive/Search/GetSearchResults` (Kendo grid, `X-Requested-With: XMLHttpRequest`). It returned JSON with `Total: 363`. [LIVE]
- **Fields:** `DirectName` (grantor), `IndirectName` (grantee), `DocTypeDescription`, `InstrumentNumber` (e.g. `2026-0096446`), `BookPage`, `RecordDate`, `ParcelNumber` (Auditor #), `DocLegalDescription`, `Series8Data`, `TransactionItemId`. **No consideration or amount field.** [LIVE]
- **Doc-type mix on 2026-12-01:** [LIVE]
  - DEED 114, MORTGAGE 95, RELEASE 81, MISCELLANEOUS 16, ASSIGNMENT 8, FEDERAL TAX LIEN 7
  - PARTIAL RELEASE OF MORTGAGE 5, CHILD SUPPORT LIEN 3, RELEASE CHILD SUPPORT LIEN 4, RELEASE OF FEDERAL TAX LIEN 2, NOTICE OF COMMENCEMENT 1
  - 69 of 363 rows carried a ParcelNumber.
- **History depth:** [LIVE]

  | Date | Total | Parcel numbers (first 500 rows) | Main types |
  |---|---|---|---|
  | 2005-06-01 | 904 | 425 of 500 | MORTGAGE 172, RELEASE 137, DEED 101, ASSIGNMENT 9, BOND LIEN 9 |
  | 1996-06-03 | 969 | none | RELEASE 93, FINANCING STATEMENT 93, RELEASE OF FEDERAL TAX LIEN 62, MORTGAGE 43, FEDERAL TAX LIEN 41 |

  Days over 500 need page 2. The Recorder says document indexes run from 1789 to present online [SEARCH] — [history page](https://recordersoffice.hamilton-co.org/about_the_recorder/history_of_this_office.html).
- **Robots:** `acclaim-web.hamiltoncountyohio.gov/robots.txt` is 404 (none). The Recorder's main site `recordersoffice.hamilton-co.org/robots.txt` has `User-agent: * / Disallow: /hcro-pdi/`, which is the old Public Document Inquiry path. [LIVE]
- **Terms:** the main-site footer has only a generic "DISCLAIMER: The Hamilton County Recorder's Office presents the information on this web site as a service to the public...". I found no automation or commercial clause. [LIVE] Acclaim launched on 2025-07-21. [SEARCH] — [launch page](https://www.recordersoffice.hamilton-co.org/system-launch-acclaim-2025-07-21.html)
- **BUILDABLE**, with the owner flags in Inferences.

*Other Ohio recorders and clerks*
- **Cuyahoga Recorder:** `recorder.cuyahogacounty.us` redirects to `cuyahoga.oh.publicsearch.us` (GovOS), which returns Cloudflare "Attention Required!" (HTTP 403) for both `/` and `/robots.txt`. [LIVE] The county says recorded documents run from 1810. [SEARCH] — [Recorded Documents](https://www.cuyahogacounty.gov/fiscal-officer/departments/recorded-documents). **BLOCKED.**
- **Summit Recorder:** EagleWeb (Tyler) at `eagleweb.summitoh.net`, covering 1988-03-20 to present, searchable by recording date, reception number, book/page and parcel. [SEARCH] — [Summit recorded documents FAQ](https://fiscaloffice.summitoh.net/recorded-documents/faqs) The proxy returned `CONNECT tunnel failed, response 502`. [LIVE] **UNVERIFIED.**
- **Montgomery Recorder:** RISS ("Recorder's Information Search System") at `riss.mcrecorder.org`. [SEARCH] — [ohiorecorders.com](https://www.ohiorecorders.com/?p=1175) Connection reset by peer. [LIVE] **UNVERIFIED.**
- **Montgomery Clerk of Courts (PRO system, `pro.mcohio.org`):** robots.txt is 404. [LIVE] Its Public Record Statement (an "I Agree" gate) says [LIVE] — [statement](https://montgomerycountyclerkoh.gov/ClerkOfCourts/PublicRecordStatement.cshtml):
  - "They are not intended to be a source for bulk downloads of PRO System data. Efforts to mine large quantities of data from the PRO System without prior approval of the Clerk of Courts office will be detected and stopped."
  - "Users formulating or constructing their own search or query URLs ... will be permanently denied access".
  - Data files are by contacting the Director of Information Services.
  - **BLOCKED (terms) / REQUEST.**
- **Lucas:** the clerk uses re:SearchOH (BLOCKED, Q1). I found no Lucas recorder search URL. Guessed hostnames failed in [PRIOR] notes.
- **Franklin Recorder (GovOS):** BLOCKED [PRIOR, settled].

**Michigan**
- **Oakland Register of Deeds "Super Index":**
  - `ocmideeds.com` redirects to `www.ocmideeds.com/MIOakland/MVPSearch.WebSite/super-index` (HTTP 200, Angular app). robots.txt is 404. [LIVE]
  - The app bundle (`main.704e883536bbc9e3.js`, 3.5 MB) defines `SC_RE_CAPTCHA_V2_SITE_KEY` and `SC_RE_CAPTCHA_V3_SITE_KEY`. It also has a plans note: "User can subscribe to a monthly plan instead of having to use the checkout". [LIVE]
  - The county says about 18M land records, 13.7M of them since 1964, are searchable online for free, by name, address or parcel. [SEARCH] — [Legal News](https://www.legalnews.com/Oakland/1389335); [oakgov property records](https://oakgovprod.enqbator.com/government/clerk-register-of-deeds/property-land/property-records)
  - **SEARCH-ONLY** (free search; reCAPTCHA is wired in, so scripted use is likely blocked; I did not confirm per-search enforcement).
- **Wayne Register of Deeds:**
  - GovOS PublicSearch at `wayne.mi.publicsearch.us`, launched 2025-08-18. [SEARCH] — [Kofile help](https://kofilehelp.zendesk.com/hc/en-us/articles/34294820439063-Launch-support-for-Commercial-Accounts-Wayne-County-Register-of-Deeds)
  - robots.txt is `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`, plus `Disallow: /` for ClaudeBot, anthropic-ai, Claude-Web, GPTBot and others. [LIVE]
  - The county page says you "pay $6 to search our database for 15 minutes (or $24 for 60 minutes) and pay $2 per page". [SEARCH] — [Wayne Land Records](https://www.waynecountymi.gov/Services/Records/Land-Records)
  - **PAID / BLOCKED.**
- **Macomb Register of Deeds:**
  - Free "Basic document search", described as "The easiest method to perform a FREE search of land records (by name)", with documents at $6 each. [LIVE] — [Macomb search options](https://www.macombgov.org/departments/clerk-register-deeds/register-deeds/search-options)
  - Advanced search (parcel ID, address, legal description) costs $25 per 24 hours, $75 per week or $250 per month. [LIVE]
  - Host: `hosted.uslandrecords.com` (County=8025) [SEARCH]. It returned Cloudflare `error code: 523`. [LIVE]
  - **SEARCH-ONLY / PAID.**
- **Kent Register of Deeds:** `accesskent.com/RegisterofDeeds` redirects to `www.kentcountymi.gov/RegisterofDeeds`, which returned HTTP 403 to this UA. [LIVE] A third party says searches carry a fee and a minimum processing fee. [SEARCH] — [Access Kent ROD](https://accesskent.com/RegisterofDeeds) **BLOCKED (403) / PAID (unverified).**

**Indiana**
- **Marion Recorder:** the `indy.gov` agency page is a 4 KB JavaScript shell with no search link found. [LIVE] — [indy.gov recorder](https://www.indy.gov/agency/marion-county-recorders-office) Platform not identified (gap). The Marion sheriff "full list" costs $13. [PRIOR]
- **Lake IN Recorder:** the county page links `www.lcrecorder.com`. [LIVE] — [lakecountyin.gov recorder](https://lakecountyin.gov/departments/recorder) That site (Onyx Electronics) has Register, Login and Cart links and loads a Braintree payment script. Its disclaimer is a "LAKE COUNTY RECORDER OF DEEDS DISCLAIMER AND ONYX ELECTRONICS" notice. robots.txt is 404. [LIVE] An aggregator calls it a "Paid Search". [SEARCH] **PAID / login.**
- **Statewide rule:** bulk recorder data is by contract under IC 36-2-7-10.1, about $0.10/page, with no commercial transfer to third parties. [PRIOR]

**Illinois (outside Cook)**
- **DuPage Recorder:**
  - `recorder.dupageco.org/Search.aspx` returned HTTP 200. robots.txt is 404. [LIVE]
  - The form says "Please complete at least one field below" (name, bank name, trust number, subdivision or property). It carries an ASP.NET AJAX `NoBot` anti-bot control (`ctl00$MainContent$NoBot1$NoBot1_NoBotExtender_ClientState`). [LIVE]
  - Doc-class checkboxes include judgments/lis pendens releases, mechanics' liens, government liens, mortgagor and release. [LIVE]
  - **SEARCH-ONLY / BLOCKED (bot check).** There is no all-documents-for-a-date mode.
- **Lake IL Recorder:** `www.lakecountyil.gov/258/Recorder-of-Deeds` returned HTTP 403 to this UA. [LIVE] **UNVERIFIED.**
- **Will Recorder:** `willcountyrecorder.com` per a directory, "search ... by party name or document type". [SEARCH] — [searchsystems Will](https://www.searchsystems.net/us/il/county/will) Not fetched. **UNVERIFIED.**
- **Kane Recorder:** no reliable URL found. **Gap.**

**Wisconsin**
- **Dane Register of Deeds:** offers "Tapestry EON" (pay per search; the cost is shown before you search) and "Laredo Anywhere" (subscription). Index from 1975-01-01. [SEARCH] — [Dane online record search](https://rod.danecounty.gov/real-estate/online-record-search); [Tapestry page](https://rod.danecounty.gov/real-estate/online-record-search/tapestry) **PAID.**
- **Milwaukee County Register of Deeds:** `county.milwaukee.gov/EN/Register-of-Deeds/Real-Estate-Records` returned HTTP 403 to this UA. [LIVE] The county says deeds from 1948-04-01 can be searched by grantor, grantee, tract or document number, and copies go through Tapestry. [SEARCH] — [Milwaukee Real Estate Records](https://county.milwaukee.gov/EN/Register-of-Deeds/Real-Estate-Records) **BLOCKED (403) / PAID copies.**

**Minnesota**
- **Hennepin:**
  - `recordeasepublicsearch.hennepin.us` returned the bare "IIS Windows Server" page at `/`, and robots.txt is 404. [LIVE]
  - The county page describes "RecordEASE Pro: fee per item subscription service ... View recorded documents: $2.50 per document". You get a user ID and password after a subscription agreement. [LIVE] — [Hennepin land title records access](https://www.hennepincounty.gov/services/property/land-title-records-access)
  - A free public search gives "limited access to search indexes". [SEARCH]
  - **SEARCH-ONLY / PAID.**
- **Ramsey:** "RecordEASE is the county's commercial product for accessing land records". [SEARCH] — [Ramsey Access to Recorded Documents](https://www.ramseycounty.us/node/4056) **PAID.**
- **LandShark counties** [SEARCH] — **PAID**:
  - Olmsted: $200 start-up, $100/month and $0.10 per detail page; it "prohibits large, mass, or continuous downloading". — [Olmsted research/copies](https://www.olmstedcounty.gov/residents/land-property/recording-abstracting/research-request-and-copy-recorded-documents)
  - McLeod: $50 set-up, $50/month and $2 per image. — [McLeod LandShark](https://mcleodcountymn.gov/government/recorder/property_search_landshark.php)
  - Waseca: $50, $50/month and $2 per view; occasional users pay $5 plus $2 per view. — [Waseca LandShark](https://www.wasecacounty.gov/221/LandShark)

**Iowa**
- **Polk and every other county:** recorder documents go through Iowa Land Records (login, Q1). The Polk sheriff writs are already loaded [PRIOR].

**Missouri**
- **City of St. Louis Recorder:**
  - "Direct Land Record Search: A free, online search of recorded land documents in the City of St. Louis", at `https://mostlouiscity.fidlar.com/MOStLouis/DirectSearch/#!/search`. Copies are bought through Tapestry. [LIVE] — [St. Louis Land Records](https://www.stlouis-mo.gov/government/departments/recorder/land/index.cfm)
  - The app is Fidlar Direct Search 5.0.10 (`appConfig.json` gives `webApiBase: .../MOStLouis/Scrap.WebService.DirectSearch/`). Its bundle calls `this.recaptchaV3.execute("search")` before every `Search` POST. robots.txt is 404. [LIVE]
  - **BLOCKED (CAPTCHA).**
- **Jackson County MO Recorder:** "recorded documents dating back to the early 1960's and plats dating back to 1826. All online documents are available, free of charge for viewing and printing." [LIVE] — [Jackson Searching Documents Online](https://www.jacksongov.org/Government/Departments/Recorder-of-Deeds/Searching-Documents-Online) I found no outbound link to the search app in the page HTML. **UNVERIFIED** (platform unknown).
- **St. Louis County Recorder:** no official search page found. One directory calls it a paid service. [SEARCH] — [searchsystems MO](https://www.searchsystems.net/us/mo/recorded-documents) **UNVERIFIED.**

### Inferences
- **Hamilton OH would be the first recorder-index source in Ohio.** Its mortgages, releases, partial releases, assignments and federal tax liens would let the graph net equity for Hamilton parcels: open mortgages minus releases, matched by name plus the auditor parcel number from about 2000 on. It has no amounts, so mortgage balances stay unknown. The release-to-mortgage link has to be inferred (book/page or instrument references are not in the grid; the document detail page was not tested).
- **Owner flags before building Hamilton:**
  1. The county's main site disallows the *old* search path (`/hcro-pdi/`) in robots.txt. That signals the county did not want bots on its earlier search. The new Acclaim host has no robots.txt.
  2. reCAPTCHA v3 is loaded and switched off only per search type. The county can turn it on for Record Date at any time, and then the source becomes BLOCKED.
  3. There are no explicit terms; the disclaimer is generic.

  Suggested fetch plan: one POST plus one or two grid POSTs per recording day, about 1 request/second, about 250 days per year. A backfill to 1996 is about 7.5k days, or about 20k requests.
- **Judgment liens in Ohio are not at the recorder.** Certificates of judgment are docketed by the clerk of common pleas (ORC 2329.02). So Hamilton's recorder index will not carry judgment liens. Hamilton's clerk-side certified-judgment search sits under robots-disallowed `/data/` [PRIOR].
- Several hosts returned 403 only to this honest UA: Kent, Lake IL, Milwaukee County, and the Cuyahoga GovOS page. A scripted source there would hit the same wall, so treat them as blocked for automation regardless of the reason.

### Gaps
- Unreachable from this session: Summit EagleWeb, Montgomery RISS, Akron Municipal Court. Each may be scriptable (EagleWeb normally needs a disclaimer click and a session), but I could not verify robots, CAPTCHA or terms.
- Platforms not identified: Marion IN, Kane IL, Will IL (unfetched), Lucas OH recorder, St. Louis County MO, Jackson MO (search app URL).
- I did not test Hamilton's document-detail endpoint for amounts or release references, and did not page beyond 500 rows.

## Q3. Ohio: clerk certificate-of-judgment dockets and municipal court civil judgments

### Takeaway
No Ohio clerk of common pleas or municipal court was found with a bulk download, open data, or a robots- and terms-clean judgment list. The large clerks are each blocked in a different way:
- Montgomery: terms ban mining.
- Hamilton: robots disallow `/data/`.
- Franklin Municipal Court: robots disallow `/storage/shared/`.
- Cuyahoga: reCAPTCHA.
- Lucas: re:SearchOH (403, registration).
- Dayton: terms ban bots.

Cleveland, Toledo and Akron publish no judgment lists. Their case lookups are interactive, and Akron was unreachable. Statewide statistics are aggregate only.

### Cited Findings
- **Certificates of judgment:** ORC 2329.02 makes a judgment a lien on land in any county once a certificate is filed with that county's clerk of common pleas. Lower-court judgments reach that status via 2329.04. [SEARCH] — [ORC 2329.02](https://codes.ohio.gov/ohio-revised-code/section-2329.02)
- **Summit Clerk** (`clerkweb.summitoh.net`):
  - robots.txt is standard Drupal: it disallows only `/core/`, `/profiles/` and README files. [LIVE] — [robots](https://clerkweb.summitoh.net/robots.txt)
  - Judgment liens are filed with the clerk at $55.50, and releases need full payment of costs. [SEARCH] — [Summit releasing liens](https://clerkweb.summitoh.net/releasing-liens)
  - I found no public lien list or download. **Gap / SEARCH-ONLY at best.**
- **Montgomery Clerk PRO:** terms bar bulk mining without prior approval (quoted in Q2). [LIVE] **BLOCKED (terms) / REQUEST.** Its monthly mortgage/tax foreclosure PDF reports are filings, not judgments. [PRIOR]
- **Hamilton Clerk** (courtclerk.org): the "Common Pleas Certified Judgements/Liens" search and the "Civil Certified Judgement Debtor Name Search" exist [SEARCH] — [certified judgments/liens](https://www.courtclerk.org/records-search/common-pleas-certified-judgements-liens). Their data endpoints sit under robots `Disallow: /data/`. [PRIOR] **BLOCKED.**
- **Cuyahoga CP docket:** reCAPTCHA. [PRIOR] Its disclaimer says it is "not intended as a source of information for those seeking copies of large quantities of records". [SEARCH] — [cpdocket](https://cpdocket.cp.cuyahogacounty.gov/) **BLOCKED.**
- **Lucas CP:** re:SearchOH and Justice Case Access since 2026-01-06. [SEARCH] — [Lucas Online Dockets](https://lucascountyoh.gov/3707/Online-Dockets) re:SearchOH returned 403. [LIVE] **BLOCKED.**
- **Cleveland Municipal Court:**
  - Case information requires accepting terms, then a "Smart Search". [SEARCH] — [University Circle guide](https://www.universitycircle.org/clevelandcourtcityresources); [CMC public access](https://clevelandmunicipalcourt.org/public-access)
  - The public-access page links only a public-records-request page; I found no data file. [LIVE] robots.txt is `Allow: /`. [PRIOR]
  - **SEARCH-ONLY.**
- **Toledo Municipal Court:**
  - The case lookup is at `tools.tmc-clerk.com/caseinformation/`. [SEARCH] — [TMC criminal/traffic](https://tools.tmc-clerk.com/caseinformation/criminaltraffic/default.aspx)
  - robots.txt is 404, and my guessed civil path `/caseinformation/civil/` was 404. [LIVE]
  - **UNVERIFIED / SEARCH-ONLY.**
- **Akron Municipal Court:** the case information page is at `courts.akronohio.gov/AkronCaseInformation`, and verified records need a written request. [SEARCH] — [Akron Municipal Clerk](https://courts.akronohio.gov/AkronCaseInformation) Connection reset by peer. [LIVE] **UNVERIFIED.**
- **Other municipal courts** [PRIOR]: Franklin County Municipal Court (Columbus) F.E.D. CSVs are blocked by `Disallow: /storage/shared/*`; Dayton's terms ban bots.
- **Statewide statistics:** the Ohio Supreme Court publishes aggregate Courts Statistical Reports and an eStats court list (e.g. MC0260 Akron, MC0283 Cleveland). No case-level data. [SEARCH] — [eStats court list](https://www.supremecourt.ohio.gov/eStatsSubmission/Files/eStats%20Court%20List.pdf) **NOT USEFUL.**
- **Sheriff sales:** RealAuction `*.sheriffsaleauction.ohio.gov` robots returns 403 [PRIOR]. Cuyahoga sales are online-only on RealAuction. [SEARCH] — [Cuyahoga foreclosure sales](https://www.cuyahogacounty.gov/how-do-i/view/foreclosure-sales) The Allen, Lorain, Medina and Stark sale lists are already loaded.

### Inferences
- In Ohio, free money-judgment data would realistically come from a public-records request to a clerk for an index extract. Several clerks invite this: Montgomery's "contact the Director of Information Services", and Franklin CIO's records request [PRIOR]. Ohio scores best on fees for such requests [PRIOR]. This sweep did not send requests, per the constraints.
- Summit's clerk site has no robots or terms barrier on the main host. If its CourtView/case search has a date-range civil judgment mode without a CAPTCHA, it would be the best Ohio candidate. That is unverified.

### Gaps
- I did not inspect Summit's or Toledo's civil case search apps for CAPTCHA, terms or a filing-date mode.
- I did not check Stark, Butler, Lorain or Mahoning clerk dockets this pass ([PRIOR]: Butler 403; Stark and Lorain hostnames not found).

## Q4. Vendor platforms serving the rest of the counties

### Takeaway
Every vendor platform serving the smaller Midwest counties blocks scripted harvesting:
- **GovOS CountyFusion:** robots `Disallow: /` for all agents.
- **GovOS PublicSearch:** Cloudflare, with a `use=reference` content signal and AI-agent disallows; some counties also charge per session.
- **Fidlar Direct Search/AVA:** reCAPTCHA v3 on every search.
- **Fidlar Tapestry:** pay per search.
- **Fidlar Laredo:** subscription.
- **LandShark and RecordEASE:** paid subscriptions with no-mass-download clauses.
- **USLandRecords:** Cloudflare 523.
- **Tyler re:Search:** 403 / registration.

**Harris Acclaim is the exception, as configured in Hamilton OH.** Other Acclaim counties may expose the same Record Date search.

### Cited Findings
- **GovOS CountyFusion** (`countyfusion5.kofiletech.us`): robots.txt is `User-agent: * / Disallow: /`. [LIVE] **BLOCKED (robots)** for every CountyFusion county. CountyFusion is the GovOS/Kofile product many small Midwest recorders use.
- **GovOS PublicSearch** (`*.publicsearch.us`):
  - Cuyahoga: Cloudflare 403. Wayne MI: robots content signal `use=reference`, `Disallow: /` for ClaudeBot and anthropic-ai, plus $6 per 15 minutes. [LIVE] / [SEARCH]
  - Franklin OH: BLOCKED. [PRIOR]
  - **BLOCKED / PAID.**
- **Fidlar:**
  - `www.fidlar.com/robots.txt` disallows only `/MonarchInfo.aspx` and `/MonarchDatabaseLogon.aspx`. `tapestry.fidlar.com` and `ava.fidlar.com` have no robots.txt (404). [LIVE]
  - The Direct Search build (St. Louis City) runs `recaptchaV3.execute("search")` on each search and `recaptchaV3.execute("creditcardpreauth")` on card pre-auth. It also has a `grant_type=password` login call and a `DateRangeSearchEnabled` config flag. [LIVE]
  - Tapestry is pay-per-search; Dane says the cost per search is shown before you search. [SEARCH] — [Dane Tapestry](https://rod.danecounty.gov/real-estate/online-record-search/tapestry)
  - Laredo is by subscription and user agreement. [SEARCH] — [Big Stone MN Laredo User Agreement](https://bigstonecounty.gov/wp-content/uploads/2024/09/Laredo-User-Agreement-11-2022.pdf)
  - **BLOCKED (CAPTCHA) / PAID.**
- **Tyler re:SearchOH:** 403. [LIVE] re:SearchIL needs an account. [PRIOR] **BLOCKED.**
- **Tyler EagleWeb** (Summit OH): unreachable (proxy 502). [LIVE] **UNVERIFIED.**
- **Harris Recording Solutions Acclaim** (Hamilton OH): Record Date search works without a CAPTCHA or login (Q2). [LIVE] **BUILDABLE** there.
- **RecordEASE** (Hennepin, Ramsey, Dakota, Washington, Goodhue, Le Sueur MN):
  - Hennepin charges $2.50 per document. [LIVE]
  - Dakota's subscriber agreement makes password sharing grounds for immediate termination. [SEARCH] — [Dakota RecordEASE agreement](https://www.co.dakota.mn.us:443/HomeProperty/PropertyRecords/Documents/RecordEASESubscriberAgreement.pdf)
  - Washington County treats RecordEASE as "commercial value" data under Minn. Stat. 13.03 subd. 3(d). [PRIOR]
  - **PAID.**
- **LandShark** (many MN counties): subscription fees as in Q2; Olmsted bans mass or continuous downloading. [SEARCH] **PAID.**
- **USLandRecords** (Macomb MI): `hosted.uslandrecords.com` returns Cloudflare 523. [LIVE] **SEARCH-ONLY / UNVERIFIED.**
- **Onyx Electronics** (Lake IN, `lcrecorder.com`): account and cart. [LIVE] **PAID.**

### Inferences
- A per-vendor adapter is not a path here: the two vendors with the widest Midwest reach, Fidlar and GovOS, are CAPTCHA-gated or robots-disallowed. Recorder coverage would have to come county by county from the rare open configurations (like Hamilton's Acclaim), or from records requests.
- Other counties running Harris Acclaim are worth a cheap follow-up check of their `SearchTypeRecordDate` pages and robots. Acclaim's CAPTCHA is a per-search-type setting, so each county's configuration differs.

### Gaps
- I did not build a list of which Midwest counties run Acclaim, EagleWeb or another open product. A vendor client-list search is the next step.
- I did not check Fidlar AVA instances other than the St. Louis City Direct Search build. AVA is a separate Fidlar product and probably shares the reCAPTCHA v3 service, but that is not verified.

## Q5. Republished and civic-tech datasets with money judgments for these states

### Takeaway
Nothing new. The known projects either publish aggregates without defendant names or are scrapers of portals the project may not scrape:
- Debt Collection Lab: IN, MN and MO collector-level aggregates.
- Eviction Lab: aggregates only.
- The Cleveland eviction scraper.
- The Franklin County OH F.E.D. CSVs: robots-blocked.

NEO CANDO (Case Western, Cleveland) is a research data system; I did not confirm whether it exposes case-level foreclosure or eviction rows without registration.

### Cited Findings
- **Debt Collection Lab:** per-collector aggregates for IN (Jan 2021–Dec 2024), MN (Jan 2021–Jan 2026) and MO (Jan 2021–Jan 2025), with no defendants. OH is listed without a download, and WI is not listed. [PRIOR] — [debtcollectionlab.org](https://debtcollectionlab.org/get-the-data/) **NOT USEFUL.**
- **Eviction Lab:** public downloads are aggregated; name-level data only under agreement. [PRIOR] — [Eviction Lab data request](https://evictionlab.org/data-request) **NOT USEFUL.**
- **`sdl60660/cleveland_eviction_scraper`:** uses Selenium against the Cleveland Municipal Court site (portal scraping; no licence). [PRIOR] — [repo](https://github.com/sdl60660/cleveland_eviction_scraper) **BLOCKED** (derived from a portal scrape).
- **Franklin County Municipal Court F.E.D. CSVs:** case number, file date, first plaintiff and defendant with addresses, last disposition. They sit under robots `Disallow: /storage/shared/*`. [PRIOR] — [fcmcclerk evictions](https://www.fcmcclerk.com/reports/evictions) **BLOCKED (robots).**
- **NEO CANDO** ([neocando.case.edu](https://neocando.case.edu)): a Case Western data system whose auditor data comes from Cleveland State's Center on Housing Research and Policy. Researchers have used sheriff deeds as the foreclosure endpoint. [SEARCH] — [Coulton et al., Boston Fed](https://www.bostonfed.org/-/media/Documents/commdev/REO-and-vacant-properties/47-Coulton-Schramm-Hirsh.pdf) Access terms not verified.
- **Open data already found and mostly loaded** [PRIOR]: Milwaukee delinquent RE tax (CKAN), Independence MO special assessments, MO child-support lien list, Cuyahoga/Summit/Lucas tax-delinquent and forfeited-land layers.

### Inferences
- For these eight states, the republished-data route is exhausted. Named, current money-judgment data exists only in court systems that bar bulk harvesting or sell it (MN $750 + $150/month, WI $12,500/yr, IN per-case fees).

### Gaps
- I did not check NEO CANDO's current login requirement or whether it carries court judgment rows.

## Deliverable: per-state table and ranked BUILDABLE list

### Takeaway
One new BUILDABLE source: Hamilton County OH recorder record-date index. Everything else is tagged below. Earlier BUILDABLE Midwest sources (IN Grant/Morgan sheriff lists, WI Waukesha/Wood sheriff lists) are already loaded or carry an owner question [PRIOR].

### Cited Findings
The URL column is the source for each row. Checks are dated 2026-12-10 unless the row is tagged [PRIOR].

| State | Source | URL | Record types | History | Format/access | Robots/terms | Cost | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|
| OH | Hamilton Recorder, Acclaim Record Date search | https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/Search/SearchTypeRecordDate | deeds, mortgages, releases, partial releases, assignments, federal tax liens and releases, child-support liens, notices of commencement, UCC fixture filings, plats | ≥1996 tested (969 docs on 1996-06-03); indexes 1789+ [SEARCH] | form POST plus JSON grid (`GetSearchResults`, pageSize 500); no login; no CAPTCHA for this search type | no robots on Acclaim host; main site disallows old `/hcro-pdi/`; generic disclaimer | free | **BUILDABLE** | no amounts; ParcelNumber on ~19% of rows (2026), ~85% (2005), 0% (1996); owner flags in Q2 |
| OH | Cuyahoga Recorder (GovOS PublicSearch) | https://cuyahoga.oh.publicsearch.us/ | all recorded docs | 1810+ [SEARCH] | Cloudflare 403 | n/a | free search | BLOCKED | bot wall |
| OH | Summit Recorder (Tyler EagleWeb) | https://eagleweb.summitoh.net/ | all recorded docs | 1988-03-20+ [SEARCH] | proxy 502 from here | unread | free search [SEARCH] | UNVERIFIED | has recording-date search per county FAQ |
| OH | Montgomery Recorder RISS | https://riss.mcrecorder.org/ | deeds, mortgages, liens [SEARCH] | unknown | connection reset | unread | free search [SEARCH] | UNVERIFIED | |
| OH | Montgomery Clerk PRO | https://pro.mcohio.org/ | civil, criminal and domestic dockets | unknown | "I Agree" gate | terms: no bulk; mining "will be detected and stopped" | data files by request | BLOCKED (terms) / REQUEST | |
| OH | Lucas CP (re:SearchOH) | https://lucascountyoh.gov/3707/Online-Dockets | civil dockets | from 2026-01-06 on re:SearchOH | 403 | n/a | registration | BLOCKED | |
| OH | Hamilton Clerk certified judgments/liens | https://www.courtclerk.org/records-search/common-pleas-certified-judgements-liens | certificates of judgment | unknown | search | robots `Disallow: /data/` [PRIOR] | free | BLOCKED | |
| OH | Cuyahoga CP docket | https://cpdocket.cp.cuyahogacounty.gov/ | civil dockets, judgments | unknown | reCAPTCHA [PRIOR] | "not intended ... large quantities" | free | BLOCKED | |
| OH | Summit Clerk | https://clerkweb.summitoh.net/ | judgment liens ($55.50 filing) | unknown | case search not inspected | Drupal robots (core paths only) | free | UNVERIFIED | best Ohio clerk candidate to inspect next |
| OH | Cleveland Municipal Court | https://clevelandmunicipalcourt.org/public-access | civil, housing cases | unknown | terms acceptance then Smart Search [SEARCH] | robots Allow [PRIOR] | free | SEARCH-ONLY | no data files |
| OH | Toledo Municipal Court | https://tools.tmc-clerk.com/caseinformation/ | civil, criminal cases | unknown | case lookup | robots 404 | free | UNVERIFIED | civil path not found |
| OH | Akron Municipal Court | https://courts.akronohio.gov/AkronCaseInformation | civil cases | unknown | connection reset | unread | free | UNVERIFIED | |
| OH | Franklin Muni F.E.D. CSVs | https://www.fcmcclerk.com/reports/evictions | evictions (filings, last disposition) | 13 months | CSV | robots `Disallow: /storage/shared/*` [PRIOR] | free | BLOCKED | |
| OH | re:SearchOH (statewide Tyler) | https://researchoh.tylerhost.net/ | court cases | n/a | 403 | n/a | registration | BLOCKED | |
| MI | Oakland ROD Super Index | https://www.ocmideeds.com/MIOakland/MVPSearch.WebSite/super-index | all recorded docs | 1964+ online (13.7M) [SEARCH] | Angular SPA; reCAPTCHA v2/v3 keys in bundle | robots 404 | free search; plans for copies | SEARCH-ONLY (likely CAPTCHA) | |
| MI | Wayne ROD (GovOS PublicSearch) | https://wayne.mi.publicsearch.us/ | all recorded docs | index from 1703 [SEARCH] | timed paid sessions | `use=reference`; ClaudeBot disallowed | $6 per 15 min, $24 per hr, $2/page [SEARCH] | PAID / BLOCKED | |
| MI | Macomb ROD (USLandRecords) | https://www.macombgov.org/departments/clerk-register-deeds/register-deeds/search-options | all recorded docs | unknown | free name search; advanced paid | host Cloudflare 523 | $25/day, $75/wk, $250/mo advanced; $6/doc | SEARCH-ONLY / PAID | |
| MI | Kent ROD | https://www.kentcountymi.gov/RegisterofDeeds | all recorded docs | unknown | 403 to this UA | unread | fee per search [SEARCH] | BLOCKED / PAID | |
| MI | MiCOURT | https://micourt.courts.michigan.gov/ | court cases | n/a | hCaptcha; API needs key and OAuth [PRIOR] | n/a | n/a | BLOCKED | |
| IN | Marion Recorder | https://www.indy.gov/agency/marion-county-recorders-office | all recorded docs | unknown | JS shell; no search link found | unread | unknown | UNVERIFIED | sheriff list $13 [PRIOR] |
| IN | Lake IN Recorder (Onyx) | https://www.lcrecorder.com/ | all recorded docs | unknown | Register, Login, Cart | robots 404 | paid [SEARCH] | PAID | |
| IN | Indiana Gateway | https://gateway.ifionline.org/ | local-government finance | n/a | login links | robots 404 | free | NOT USEFUL | sales disclosures already loaded |
| IN | MyCase / OJA bulk | https://public.courts.in.gov/mycase/ | court cases | n/a | robots and terms ban bots [PRIOR] | | $0.01–$0.15/case [PRIOR] | BLOCKED / PAID | |
| IL | DuPage Recorder | https://recorder.dupageco.org/Search.aspx | all recorded docs incl. judgment/LP releases, mechanics' liens | unknown | needs a name or property field; NoBot anti-bot control | robots 404 | free | SEARCH-ONLY / BLOCKED (bot check) | no by-date listing |
| IL | Lake IL Recorder | https://www.lakecountyil.gov/258/Recorder-of-Deeds | all recorded docs | unknown | 403 to this UA | unread | unknown | UNVERIFIED | |
| IL | Will Recorder | willcountyrecorder.com [SEARCH] | all recorded docs | 1836+ [SEARCH] | not fetched | unread | "free direct search" [SEARCH] | UNVERIFIED | |
| IL | re:SearchIL | (statewide Tyler) | court cases | n/a | account required [PRIOR] | | | BLOCKED | |
| WI | Dane ROD (Tapestry, Laredo) | https://rod.danecounty.gov/real-estate/online-record-search | all recorded docs | 1975+ index [SEARCH] | pay per search or subscription | n/a | per search (Tapestry) / subscription (Laredo) | PAID | |
| WI | Milwaukee County ROD | https://county.milwaukee.gov/EN/Register-of-Deeds/Real-Estate-Records | all recorded docs | 1948-04-01+ by name [SEARCH] | 403 to this UA | unread | copies via Tapestry | BLOCKED / PAID | |
| WI | DOR RETR (sales) | https://propertyinfo.revenue.wi.gov | deed transfers | 5 yrs public [SEARCH] | My Tax Account; cookies required; historic download [SEARCH] | unread | free | SEARCH-ONLY / UNVERIFIED | deeds only |
| WI | WCCA / WCCA REST | https://wcca.wicourts.gov/ | judgment docket | n/a | CAPTCHA [PRIOR] | REST agreement | $12,500/yr [PRIOR] | BLOCKED / PAID | |
| MN | Hennepin RecordEASE | https://www.hennepincounty.gov/services/property/land-title-records-access | all recorded docs, Torrens | unknown | free limited public index [SEARCH]; Pro by agreement | robots 404 | $2.50/doc | SEARCH-ONLY / PAID | |
| MN | Ramsey RecordEASE | https://www.ramseycounty.us/node/4056 | all recorded docs | unknown | commercial product | n/a | paid | PAID | |
| MN | LandShark counties (Olmsted, McLeod, Waseca...) | https://www.olmstedcounty.gov/residents/land-property/recording-abstracting/research-request-and-copy-recorded-documents | all recorded docs | varies | subscription | no mass download (Olmsted) | $50–$200 setup plus $50–$100/mo plus per view | PAID | |
| MN | eCRV public search | https://ecrvsearch.revenue.mn.gov/openParcelIdSearch | deed transfers (CRVs) | 2014+ (eCRV) [SEARCH] | search by parcel ID | robots 404 | free | SEARCH-ONLY | API download for local governments only |
| MN | MCRO / bulk extracts | https://publicaccess.courts.state.mn.us/ | court cases, judgments | n/a | terms ban bots [PRIOR] | | ~$750 + $150/mo [PRIOR] | BLOCKED / PAID | |
| IA | Iowa Land Records (statewide) | https://iowalandrecords.org/resources/search/ | all recorded docs, 99 counties | varies by county | free account required; daily view cap | robots allows | free | BLOCKED (login) | |
| IA | Iowa Courts Online | https://www.iowacourts.state.ia.us/ESAWebApp/DefaultFrame | statewide docket incl. judgments | unknown | no registration; per-case/name search | robots none | free (Advanced paid) | SEARCH-ONLY | CAPTCHA and date mode unverified |
| MO | St. Louis City Recorder (Fidlar Direct Search) | https://mostlouiscity.fidlar.com/MOStLouis/DirectSearch/ | all recorded docs | unknown | Angular plus REST; reCAPTCHA v3 per search | robots 404 | free search; Tapestry copies | BLOCKED (CAPTCHA) | |
| MO | Jackson County Recorder | https://www.jacksongov.org/Government/Departments/Recorder-of-Deeds/Searching-Documents-Online | recorded docs | early 1960s+ | "free of charge for viewing and printing" | unread | free | UNVERIFIED | search app URL not found |
| MO | St. Louis County Recorder | (not found) | recorded docs | unknown | unknown | unread | paid per directory [SEARCH] | UNVERIFIED | |
| MO | Case.net | https://www.courts.mo.gov/cnet/ | court cases | n/a | robots Disallow plus COR 2.02 [PRIOR] | | | BLOCKED | |
| all | GovOS CountyFusion | https://countyfusion5.kofiletech.us/robots.txt | all recorded docs | varies | guest login | `User-agent: * / Disallow: /` | free search | BLOCKED (robots) | applies to every CountyFusion county |
| all | Fidlar Tapestry / Laredo / AVA / Direct Search | https://tapestry.fidlar.com/ | all recorded docs | varies | pay per search / subscription / reCAPTCHA v3 | robots 404 | paid or CAPTCHA | BLOCKED / PAID | |

**Ranked BUILDABLE sources (new this sweep):**

```yaml
- rank: 1
  state: OH
  source_id: oh.hamilton.recorder_index
  url: https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/Search/SearchTypeRecordDate
  data_url: https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/Search/GetSearchResults
  format: HTML form POST (Date=MM/DD/YYYY, IsRegisteredLand=false), then Kendo grid JSON POST
          (sort=&page=N&pageSize=500&group=&filter=&isFromDocDetail=false, X-Requested-With: XMLHttpRequest),
          with one cookie session per day
  fields: [RecordDate, InstrumentNumber, BookPage, DocTypeDescription, DirectName (grantor),
           IndirectName (grantee), ParcelNumber (auditor #, from ~2000), DocLegalDescription, TransactionItemId]
  doc_types_seen: [DEED, MORTGAGE, RELEASE, PARTIAL RELEASE OF MORTGAGE, ASSIGNMENT, FEDERAL TAX LIEN,
                   RELEASE OF FEDERAL TAX LIEN, CHILD SUPPORT LIEN, RELEASE CHILD SUPPORT LIEN, BOND LIEN,
                   NOTICE OF COMMENCEMENT, REAL ESTATE ON FINANCING STATEMENT, AFFIDAVIT, POWER OF ATTORNEY, PLAT]
  rows_estimate: 363 (2026-12-01), 904 (2005-06-01), 969 (1996-06-03); ~100-230k/yr
  date_range: at least 1996 to same day (older not tested; indexes 1789+ per Recorder)
  robots: Acclaim host has none (404); recordersoffice.hamilton-co.org disallows /hcro-pdi/ (old search)
  terms: generic site disclaimer; no automation or commercial clause found
  captcha: reCAPTCHA v3 script present but disabled for the Record Date search type (re-check before each run)
  gaps: no amounts; release-to-mortgage link not in grid (detail endpoint untested); no judgment liens
        (Ohio certificates of judgment are filed with the clerk, not the recorder)
  owner_question: OK to automate given the robots Disallow on the county's old search path?
  checked_on: 2026-12-10
```

**Already BUILDABLE in these states from earlier notes (not re-checked):** `in.grant.sheriff_sales` and `in.morgan.sheriff_sales` (loaded); `wi.waukesha.sheriff_foreclosure_sales` (owner question: "noncommercial public use"); `wi.wood.sheriff_sales` (tiny). [PRIOR]

### Inferences
- Hamilton gives Ohio its first mortgage and release history for a county of about 830k people. It is not a judgment source. The money-judgment gap in all eight states stays open for free sources; paid options are MN ~$750 + $150/month, WI $12,500/yr, and IN per case [PRIOR].
- Next cheap checks, in order:
  1. Summit Recorder EagleWeb and Summit Clerk case search, from a network that can reach them.
  2. Other Harris Acclaim counties in the region, for the same Record Date endpoint.
  3. Iowa Courts Online trial-court search: CAPTCHA, and whether a date mode exists.
  4. Jackson MO Recorder's search app.

### Gaps
- I could not reach Summit, Montgomery RISS or Akron. Kent, Lake IL and Milwaukee County returned 403 to the honest UA. Marion IN, Kane IL, Will IL and St. Louis County MO platforms were not identified.
