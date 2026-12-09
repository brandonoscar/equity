# Court judgment survey: South Atlantic (DC, DE, MD, VA, WV, NC, SC, GA)

Checked: 2026-12-07. All fetches were made from this container with a browser User-Agent. Names were never typed into any search form. No forms were submitted.

Already covered elsewhere, so not repeated here: virginiacourtdata.org (anonymized), VirginiaJusticeData (criminal only), Case Harvester (MD, licensed), MD eviction Socrata `mvqb-b4hf`, Fulton GA Socrata pending cases, and the GSCCCA lien index price (all in `Republished court judgment datasets/` and `More free judgment sources/`). The repo has no state-court sources loaded for these 8 states (`config/courts_state/` holds only FL and TX); `config/courts.yaml` lists only federal courts for them.

**Bottom line: none of the 8 states has a BUILDABLE court-judgment source.** Every statewide portal is behind a CAPTCHA, a login, a WAF bot wall or a robots disallow, or its terms forbid automated, commercial or bulk use. The bulk products that do exist are paid, licensed, or by request, and Virginia's statute strips names from bulk reports.

Tags: BUILDABLE / SEARCH-ONLY / PAID / REQUEST / BLOCKED (why).

---

## DC: District of Columbia

### DC Superior Court Portal (Tyler Odyssey): civil, landlord and tenant, small claims, tax civil, probate
- URL: https://portal-dc.tylertech.cloud/Portal (linked from https://www.dccourts.gov/services/cases-online, "Last Updated: 02/13/2026")
- Holds: civil cases, including L&T and Small Claims. Per the dccourts page, "You can view most case information anonymously without registration".
- robots.txt: `https://portal-dc.tylertech.cloud/robots.txt` returns HTTP 404 (no file).
- Live check: `/Portal/Home/Dashboard/29` (smart search) returned **HTTP 405 with an AWS WAF CAPTCHA page** (`captcha.awswaf.com/.../captcha.js`, `<div id="captcha-container">`).
- Terms (dccourts page): "The Superior Court does not warrant or guarantee the accuracy ... and is not liable for errors, omissions, or inaccuracies or for the use of information".
- Tag: **BLOCKED** (CAPTCHA on search; name or case-number search only).

### DC Superior Court eAccess (criminal, DV, criminal tax)
- URL: https://eaccess.dccourts.gov/eaccess/ returns HTTP 302 to `home.page;jsessionid=...`. Robots returns 404.
- Holds: criminal, DV and tax-criminal only. Civil moved to the Portal, so it is out of scope.
- Tag: **SEARCH-ONLY** / out of scope.

### DC Courts Data Requests (Strategic Management Division)
- URL: https://www.dccourts.gov/node/27401 (HTTP 200, "Last Updated: 02/09/2026")
- Process: "Public (non-government): Use Form A". "Please allow at least 2 weeks for review." If approved, "you may have to sign a Data Use Agreement. By signing, you agree to: Use the data only for the project you described; Keep the data private — don't share it with anyone else". Also: "The District of Columbia Courts is not subject to federal or local Freedom of Information Act requests."
- Tag: **REQUEST** (with a DUA). Open question for the owner: whether a research-style DUA allows our use; it looks aimed at IRB/research projects.

### dccourts.gov robots.txt (main site)
- Standard Drupal file: `User-agent: *`, then `Disallow: /core/`, `/admin/`, `/search/`, `/user/login` and similar. It does not affect the pages above.

**DC verdict: blocked.** The civil portal has an AWS WAF CAPTCHA, and the only bulk path is a DUA-bound data request.

---

## DE: Delaware

### Delaware Judiciary CourtConnect (Superior Court, Court of Common Pleas, Justice of the Peace civil): includes a "Judgment Search"
- URL: https://courtconnect.courts.delaware.gov/cc/cconnect/ck_public_qry_main.cp_main_idx (HTTP 200, frameset)
- Judgment search form: `ck_public_qry_judg.cp_judgment_srch_setup`. Fields are `last_name` (**required**), `first_name`, `middle_name`, `begin_date`, `end_date` (judgment date range) and `sat_ind` (All / Not Satisfied / SATISFIED / VACATED / ...). A date range alone is not enough because a last name or company name is required.
- robots.txt: `https://courtconnect.courts.delaware.gov/robots.txt` returns HTTP 404. `www.courts.delaware.gov/robots.txt` disallows only specific opinion IDs and `/_declt`.
- Terms (`/cconnect/docs/disclaim.htm`, HTTP 200), verbatim: **"Any commercial use of data obtained through the use of this site is strictly prohibited."** The search page footer adds "User Accepts/Agrees to Disclaimer".
- Tag: **BLOCKED** (terms ban commercial use; also SEARCH-ONLY because a name is required). Open question for the owner: whether our internal records graph counts as "commercial use". The fields (judgment status, judgment date range) would otherwise be very good.

### Delaware AOC / court public-access policies
- https://www.courts.delaware.gov/help/recordaccess.aspx describes per-court access policies. Search found no bulk-data product or price.
- `courts.delaware.gov` (the bare host) returned an F5 "Request Rejected" page to curl.
- Tag: **REQUEST** (process and price unknown; would go through the AOC or each court's clerk).

### data.delaware.gov (Socrata)
- Catalog searches for `judgment`, `court`, `civil`, `lien` and `garnish` found nothing court-related (only an inmate population set).
- Tag: none.

**DE verdict: blocked.** The only judgment index is CourtConnect, which needs a name and whose terms prohibit commercial use.

---

## MD: Maryland

### Maryland Judiciary Case Search (casesearch.courts.state.md.us / casesearch.mdcourts.gov)
- Live check: every host (`casesearch.courts.state.md.us`, `casesearch.mdcourts.gov`, `www.mdcourts.gov`, `www.courts.state.md.us`), including `/robots.txt`, returns **HTTP 403 DataDome** ("Please enable JS and disable any ad blocker", `geo.captcha-delivery.com`). robots.txt could not be read.
- Judiciary CAPTCHA notice (mdcourts.gov/casesearch2/faq, via search snippet): the Judiciary "implemented CAPTCHA technology to confirm users are not robots or other automated systems in order to access and use CaseSearch". Searches are capped at 500 results.
- Disclaimer (search snippet): the Judiciary "will seek indemnification, including costs and attorneys' fees" for "improper or illegal use of information obtained from its computerized systems".
- Tag: **BLOCKED** (CAPTCHA plus DataDome bot wall).

### District Court of Maryland: Civil Judgment and Satisfaction Data (form DCA-107)
- URL: https://www.mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf (DataDome 403 from here; content taken from search-engine snippets of the official PDF, rev. 10/2023).
- Holds: "current civil judgments and satisfactions recorded and indexed in the District Court of Maryland". The initial report includes only open and renewed (unsatisfied) judgments. Weekly updates are sent by email.
- Price: **$2,775 initial package** (includes the first monthly update), then **$500 per month**, paid one month in advance. Initial data "must be purchased by all new or lapsing customers". Payment by check to "District Court of Maryland", sent to the Traffic Processing Center Ticket Room, Attn: Civil J/S Data, Annapolis.
- Tag: **PAID**. This is the best paid product in the region: statewide District Court judgments with weekly updates. Field layout and licence terms are unknown because the PDF is unreadable from here.

### opendata.maryland.gov `mvqb-b4hf` (District Court Eviction Case Data)
- Verified live this time (the earlier note could not read it).
- Columns: `eventdate, eventtype, eventcomment, county, location, tenantcity, tenantstate, tenantzipcode, casetype, casenumber, evicteddate, year, evictionyear`. Count is 835,075 rows.
- Sample row: `{"eventtype":"Warrant of Restitution - Return of Service - Evicted","county":"Baltimore City","tenantzipcode":"21202","casetype":"Failure to Pay Rent","casenumber":"22- 313632",...}`.
- It has **no party names and no amounts**. robots.txt allows `/resource/` (`User-agent: * / Crawl-delay: 1`; only `/browse?...` facets are disallowed).
- Tag: not a judgment-debtor source. Usable only for aggregates; it has case numbers but no names.

**MD verdict: blocked** for free sources. Statewide District Court judgments are available as PAID ($2,775 plus $500 per month).

---

## VA: Virginia

### General District Court Online Case Information System (GDC civil: warrants in debt, unlawful detainer, judgments)
- URL: https://eapps.courts.state.va.us/gdcourts/landing.do?landing=landing (HTTP 200)
- robots.txt: `https://eapps.courts.state.va.us/robots.txt` returns 302 to `/unavailable/unauthorized.html` (no readable file).
- Live page: "Terms and Conditions of Use" with an Accept click-through. Per the page, after a timeout "you will be required to accept the site's terms and conditions and enter a new **verification code** to begin a new search". The page HTML contains "Captcha".
- Terms quote: "OES may monitor the use of this system for illegal, criminal, and unauthorized activities ... Users of this system expressly consent to monitoring by OES."
- Tag: **BLOCKED** (CAPTCHA "verification code"; search-only by name, case number or hearing date per court).

### OCIS 2.0 (statewide Circuit and District court name search)
- URL: https://eapps.courts.state.va.us/ocis/landing (HTTP 200, JS app)
- Terms (`/help/robo/ocis/OCIS_Terms_and_Conditions/OCIS_Terms_and_Conditions.htm`), verbatim: users may not "**execute any form or automated scripting against the system**; or **gather or mine data using robots or similar data-gathering or extraction methods** in connection with OCIS 2.0 or its contents."
- Tag: **BLOCKED** (terms ban automation).

### Circuit court Secure Remote Access / VA Dept of Courts bulk (OES)
- Va. Code § 16.1-69.54:1(C), fetched from law.lis.virginia.gov: requests for "reports of aggregated, nonconfidential case data fields" go to the OES, and "**Such reports of aggregated case data shall not include the name, date of birth, or social security number of any party** ... nothing in this section shall be construed to permit any reports or aggregated case data to be sold or posted on any other website or in any way redistributed to any third party." Costs are set by the Executive Secretary (§ 16.1-69.54:1(D)).
- The help page `/help/robo/dobcon/qrg_violations/qrg_violations.htm` (for the paid Circuit subscriber systems) says: "Automation applications used to operate any part of the system are prohibited and violate the Terms and Conditions of Use." Violations lead to temporary or permanent bans.
- Tag: **REQUEST**, but the statute strips names, so the result is useless for debtor names. Circuit Secure Remote Access is a **PAID** subscription with an automation ban.

### data.virginia.gov (CKAN)
- robots.txt includes `Disallow: /api/` and `Disallow: /datastore/`. That blocks the CKAN API for automated use. The prior note says its "Judgments" set is Library of Virginia historical (archival).
- Tag: **BLOCKED** (robots) / not current.

**VA verdict: blocked.** Both portals ban automation or use a CAPTCHA, and the statute forbids names in bulk reports.

---

## WV: West Virginia

### Magistrate Court Case Record Search (statewide, all 55 counties)
- URL: https://mcrsearch.courtswv.gov/ redirects (HTTP 200) to `/Inquiry/CaptchaEntry?ReturnUrl=%2f`. The gate is named "CaptchaEntry", with a checkbox plus Submit (DevExpress), before any search.
- robots.txt: `https://mcrsearch.courtswv.gov/robots.txt` returns HTTP 404.
- Holds (court release): search by first or last name or case number. It "will generate a list of up to **30 records**" and shows court dates, "bond or fine amounts, judgments and people involved".
- Terms (`/Home/Disclaimer`, HTTP 200): a liability disclaimer only ("If you do not think they are reasonable, you must not use this website"). No automation clause was found. `courtswv.gov/terms-use` likewise has no automation clause.
- Tag: **SEARCH-ONLY / BLOCKED** (CAPTCHA-named gate, name search capped at 30 rows, no date-range mode).

### WVPASS (circuit court records, all 55 counties, since 1999)
- URL: https://wvpass.courtswva.com/ (HTTP 200, Blazor app). Robots returns 404.
- Per the Court release (Feb 2025): "registration to use the new system is free"; search is "free for registered users"; documents cost $0.25 per page.
- Tag: **BLOCKED** (login required, even though it is free).

### courtswv.gov robots.txt
- Drupal standard: `Disallow: /search/`, `/search?`, `/user/login` and similar.

**WV verdict: blocked.** The magistrate search is gated and capped at 30 records, and circuit search needs registration.

---

## NC: North Carolina

### NC eCourts Portal (Tyler Odyssey, statewide since the eCourts rollout)
- URL: https://portal-nc.tylertech.cloud/Portal/ (HTTP 200). Robots returns 404.
- Live check: `/Portal/Home/Dashboard/29` (smart search) returned **HTTP 405 with an AWS WAF CAPTCHA** (`captcha.awswaf.com`).
- nccourts.gov terms (https://www.nccourts.gov/legal-notices-disclaimers-and-terms-use), verbatim: "The material on the North Carolina Judicial Branch website is for the **noncommercial use** of the general public." Also: "the North Carolina Judicial Branch computer system employs software programs to monitor network traffic".
- nccourts.gov robots.txt: `Disallow: /search/`, `/search-results`, `/judicial-directory`, `/sites/files/*.pdf` and similar.
- Tag: **BLOCKED** (CAPTCHA; terms say noncommercial).

### NCAOC Remote Public Access (RPA) extracts (G.S. 7A-109(d))
- URL: https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access (HTTP 200)
- Civil extracts offered (https://www.nccourts.gov/services/remote-public-access-program/rpa-civil-extracts): **only federal tax liens (IRSL issue code)**. "Civil Historical Tax Liens Extract - $2,355" and "Civil Weekly Tax Liens Extract - $365/month". There is **no civil judgment extract**.
- Terms: "a $495 setup fee is required if a historical extract is not purchased", plus "a $5,000 performance bond is necessary in order to execute an extract licensing agreement". Licence agreement sample: https://www.nccourts.gov/assets/inline-files/Sample-extract-agreement.pdf.
- RPA online access (real-time, licensed) is a separate paid licence.
- Tag: **PAID** (and no judgment product: only IRS liens plus criminal).

**NC verdict: blocked.** The portal has a CAPTCHA and noncommercial terms, and the paid extracts carry no civil judgments.

---

## SC: South Carolina

### SC Judicial Branch Public Index (county-by-county trial court index; judgments are enrolled here)
- URL: https://publicindex.sccourts.org/ returns **HTTP 406** to every request, including `/robots.txt`, with browser headers (WAF).
- www.sccourts.org robots.txt, verbatim: `User-agent: *` / `Disallow: /` / `Crawl-delay: 120000` (also `User-agent: GPTBot` / `Disallow: /`).
- Policy: SC Court Administration bans "scraping" of the Public Index (terms bar software to harvest data). That ban was challenged in *SC NAACP v. Kohn*, No. 3:22-cv-01007 (D.S.C.). The motion to dismiss was denied in Jan 2023, and the case was later settled, with the NAACP getting eviction records. The ACLU lists the case as closed. The ban itself stands.
- SCACR Rule 610 (bulk distribution): the Department "shall not provide bulk distribution of or compiled information from judicial records where those records are sought for any **commercial purpose**", and may deny a request if the information is obtainable through public search.
- Tag: **BLOCKED** (robots `Disallow: /`, scraping ban, WAF 406; bulk refused for commercial purpose).

### County clerk sites (Charleston, Greenville, Richland, Horry and others)
- Most SC counties run their civil and judgment index through the same Public Index host. No county-published judgment file was found in search.
- Tag: not found.

**SC verdict: blocked** (robots disallow-all, explicit scraping ban, Rule 610 bars commercial bulk).

---

## GA: Georgia

### GSCCCA (statewide lien index: judgments, FiFa, liens; since 2004)
- URL: https://www.gsccca.org/ (HTTP 200). `/robots.txt` returns 302 to `/page-not-found` (no file). `search.gsccca.org/robots.txt` returns 500.
- Terms (https://www.gsccca.org/terms-of-use), verbatim: "None of the materials contained on this site or any part thereof ... may be compiled, bundled, grouped, reproduced, sha[red]..." and "unauthorized use of any robot, spider or other automated device on the site, will be investigated and appropriate legal action will be taken, including without limitation civil, criminal and injunctive redress."
- Accounts: "$14.95 per calendar month" (Regular), "$29.95" (Premium), or "Single-Use ... $5.00", which expires in 4 hours. UCC bulk was $200/day, $750/week or $1,500/month (2018 form, already noted). No lien-index bulk price was found.
- Tag: **PAID + BLOCKED** (login plus robot ban).

### Georgia statewide e-access (re:SearchGA, PeachCourt and others)
- https://georgiacourts.gov/eaccess/ (HTTP 200), verbatim: "You'll be redirected to the provider's website and must have an account to search court records."
- Tag: **BLOCKED** (account required).

### Cobb County Magistrate Court Records Search
- URL: https://courts.cobbcounty.gov/MagistrateCourtRecordSearch/SearchMag (HTTP 200). Robots returns 404.
- Civil case types include BANK GARNISHMENT, CONTINUING GARNISHMENT, DISPOSSESSORY, JUDGMENT / DOMESTICATION, SUIT - ACCOUNT and SUIT - NOTE. It has a "Case Filing Dates" range picker, but submitting requires "**Security Verification. Please complete the reCAPTCHA verification.**"
- Tag: **BLOCKED** (reCAPTCHA).

### Fulton County Socrata (`u8gi-zru8`, pending cases)
- Already covered: case captions only, with no judgments or amounts. Tag: not a judgment source.

### Henry County Sheriff "Judicial Sale List" (sales under writs of fieri facias)
- URL: https://henrycountysheriffga.gov/sheriffs-sales/ (HTTP 200). PDF: `/wp-content/uploads/2026/08/JudicialSale_9.1.26_revised.pdf` (HTTP 200, 1 page).
- robots.txt, verbatim: `User-agent: *` / `Disallow:` (allows everything).
- Content: columns are `Sheriff's Sale Number | Tax Parcel ID | Situs | Minimum Bid`, with 2 rows on the 2026-09-01 list (for example: `25019783 | 609B03060000 | <situs address>, Stockbridge GA | $236,768.15`). There is **no defendant name, no case number, and no court or judgment-versus-tax marker**. The companion PDF explains that judgments must be converted to a Fi-Fa by the clerk before levy.
- Tag: not BUILDABLE as a judgment source (too thin and ambiguous; it could only be joined to an owner by parcel). It is recorded as an example of the GA sheriff-sale format. Other GA sheriffs publish similar sale lists in the county legal organ, and most of them are tax FiFa sales.

**GA verdict: blocked.** GSCCCA is paid and bans robots, the statewide e-access needs accounts, and the county magistrate search has reCAPTCHA.

---

## Open questions for the owner
1. MD DCA-107 ($2,775 plus $500 per month, weekly statewide District Court judgments and satisfactions): this is the only bulk product in the region that holds named judgment debtors. Is it worth buying? Its licence terms could not be read here because of DataDome.
2. DE CourtConnect: does "Any commercial use of data ... is strictly prohibited" cover an internal-only records graph? If not, its judgment search has date-range and status filters, but it still requires a name.
3. DC Data Requests: is a DUA limited to "the project you described" acceptable?
4. VA § 16.1-69.54:1(C) forbids names in OES aggregated reports, so only per-case clerk copies carry names. No action is possible.

## BUILDABLE sources

```yaml
# No BUILDABLE sources found in DC, DE, MD, VA, WV, NC, SC or GA (checked 2026-12-07).
[]
```

Per-state verdicts:
- DC: blocked (Odyssey Portal has an AWS WAF CAPTCHA; bulk only via a DUA data request)
- DE: blocked (CourtConnect judgment search requires a name; terms: "Any commercial use of data ... strictly prohibited")
- MD: blocked (Case Search has CAPTCHA plus DataDome; statewide District Court judgments are PAID via DCA-107 at $2,775 plus $500 per month)
- VA: blocked (GDC has a CAPTCHA; OCIS terms ban automated scripting and data mining; § 16.1-69.54:1 strips names from bulk reports)
- WV: blocked (magistrate search has a CaptchaEntry gate and a 30-row cap; WVPASS needs registration)
- NC: blocked (eCourts Portal has an AWS WAF CAPTCHA and noncommercial terms; RPA civil extracts are only IRS tax liens, PAID)
- SC: blocked (sccourts.org robots `Disallow: /`; Public Index scraping ban and WAF 406; Rule 610 bars commercial bulk)
- GA: blocked (GSCCCA is paid and bans robots; e-access needs accounts; Cobb magistrate has reCAPTCHA)
