# Court judgment survey: West (AK, AZ, CA, HI, NM, NV, OR, WA)

Checked 2026-12-07. All live fetches were made from this container on that date unless tagged [SEARCH] (web-search snippet only).
Personal names in sample rows are replaced with placeholders such as `[DEFENDANT]`.

## Summary

No state in this region publishes a free, loginless, bulk **money-judgment** index. The court-side channels are:
- name-search portals (several have a CAPTCHA, need a login, or have terms that forbid bulk use);
- paid bulk programs (OR, AZ Maricopa JC, CA per court, WA AOC);
- written-request programs (AK, HI, NM, WA).

What can be built is narrower:
- **Alaska** publishes a rolling 7-day *General Civil Cases Filed* PDF, refreshed daily. It names each defendant and tags the case type, and about 56% of rows are "Debt Collection". These are filings, not judgments.
- **Sheriff execution and foreclosure sale lists** in OR (statewide OSSA notices site, plus Tyler CivilView for Deschutes and Josephine), WA (Snohomish via CivilView, Thurston), NV (Clark County, by year back to 2013, with case number and APN but no names), CA (San Bernardino) and AZ (Maricopa via CivilView, empty today). Most rows are judicial foreclosures; some are writs of execution on money judgments.

Prior notes already cover these, so they are not repeated here:
- Oregon TopEvictors 2021 scrape (`github_and_data_repos.md`)
- King County microfiche index `vu5j-8bgd` (`recorders_nonprofit_foia.md`)
- Santa Clara and Fresno case-index CDs, Maricopa JC bulk (`recorders_nonprofit_foia.md`); live price details are added below
- WA PDC, Mesa and Maricopa tax layers (`open_network_sweep.md`)

---

## Alaska (AK)

### AK-1 Alaska Court System "General Civil Cases Filed" (rolling 7 days) — BUILDABLE (filings, not judgments)
- URL: https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf (linked from https://courts.alaska.gov/trialcourts/index.htm#rpts, "Recent Filings & Case Dispositions")
- Live: HTTP 200, `application/pdf`, 81,644 bytes, `Last-Modified: Mon, 07 Dec 2026 06:01:49 GMT`. Header reads "Cases Filed: 11/30/2026 to 12/6/2026", listed by court location: Anchorage, Fairbanks, Juneau, Kenai, Ketchikan, Palmer, Sitka, Tok, Utqiagvik, Valdez.
- Page text: "General Civil Cases Filed (updated daily at 9:00 p.m.) Lists general civil cases filed in the past seven days".
- Fields: case number, case type (under the case number), party type (Plaintiff/Defendant), party name, file date. No address, no amount, no judgment.
- This week: 210 defendant rows, 118 typed "Debt Collection". Other types: Other Contract, Foreclosure, Legal Malpractice, Wrongful Death and so on.
- Sample (text layer, `pdftotext -layout`):
  ```
  3AN-26-10763CI   Plaintiff   [DEBT BUYER LLC]   11/30/2026
  Debt Collection  Defendant   [DEFENDANT]
  ```
- Robots (`https://public.courts.alaska.gov/robots.txt`):
  ```
  User-agent: *   # All robots
  Allow: /app
  Allow: /web
  # Disallow: /
  ```
- Terms:
  - The courts.alaska.gov footer links "Terms of Use" to http://doa.alaska.gov/resources/privacy.html. That page returned 403 behind a JS bot wall ("Please enable JS and disable any ad blocker"), so it was **not read**.
  - Admin Rule 37.8(b)(2) (https://courts.alaska.gov/rules/docs/adm.pdf, read live): "Bulk distribution of case information is permitted, unless the information is not publicly available in electronic form under subsection (a) of this rule."
  - Rule 37.8(c)(2): "Information routinely compiled by the court may be made available unless the compiled information is privileged or reveals information that is confidential, sealed, or not available to the public".
- How to load: there is no archive, because the file is overwritten daily. Fetch it once a day (after 21:00 AKT) and de-duplicate on case number.
- Value: these are debt-collection *filings*. A default judgment usually follows, but this source never shows it. Use the rows for debtor discovery, then confirm the judgment some other way.
- Open question for the owner: whether the unread doa.alaska.gov terms of use restrict automated retrieval.

### AK-2 Alaska "Forcible Entry and Detainer Cases Filed" (monthly) — BUILDABLE (eviction filings)
- URL: https://public.courts.alaska.gov/web/scheduled/docs/fedfiled.pdf. HTTP 200, 83,126 bytes. Covers "Cases Filed: 11/1/2026 to 11/30/2026".
- Page text: "Reports run on the first day of each month and are updated weekly on Monday."
- Fields: case number, PLNTF/DFNDT, party name, file date.
- Same robots and terms as AK-1. These are eviction filings, not money judgments. Sealing risk: see the eviction-sealing notes in `github_and_data_repos.md`.
- The same page also lists criminal, divorce, estate and change-of-name reports. Those are out of scope.

### AK-3 CourtView public access (records.courts.alaska.gov) — BLOCKED
- `https://records.courts.alaska.gov/robots.txt` reads `User-agent: *` / `Disallow: /`. Robots disallows the whole host, so the source is blocked.

### AK-4 Bulk distribution under Admin Rule 37.8(b) — REQUEST
- Bulk distribution of public electronic case information is permitted by rule. Fees are under 37.8(d) ("The administrative director may establish fees").
- Administrative Bulletin 12 [SEARCH] says other compiled-information requests need the administrative director's approval.
- No price is published. No request was sent.

---

## Arizona (AZ)

### AZ-1 Public Access to Court Information (statewide, 177 of 184 courts) — BLOCKED (CAPTCHA)
- URL: https://apps.azcourts.gov/publicaccess/caselookup.aspx (HTTP 200). `apps.supremecourt.az.gov` did not answer.
- The page says: "To improve performance and to prevent excessive high-volume use, we have implemented randomly generated verification words that must be entered before running a search. For questions or technical issues or to discuss options for high-volume access, please Contact Us." It carries a `CaptchaImage` field.
- `https://apps.azcourts.gov/robots.txt` returns 404 (no robots file).

### AZ-2 eAccess (Superior Court documents) — PAID
- [SEARCH] $10 per document, or subscriptions of $80, $200 or $360 a month (https://www.azcourts.gov/eaccess/FAQs). Account required.

### AZ-3 Maricopa County Justice Courts monthly bulk files — PAID
- Source: https://justicecourts.maricopa.gov/media/ttigz4w1/bulk-data.pdf (live, form ADMIN-003 R: 11/06/26).
- Form text: "a set of monthly files is available containing details of all new justice court case filings and case terminations, as well as current detailed information on all pending justice court cases".
- Requirements: "must sign a court-provided Data Dissemination Agreement (DDA) and provide proof of liability insurance".
- Price: "The fee for each monthly release is $33.00."
- The requester must certify the commercial purpose under Ariz. Sup. Ct. Rule 123(j).
- [SEARCH] Rule 123 related text bars republishing the data for unrestricted Internet access with the personal identifiers listed in 123(j)(4).
- Live notes: `justicecourts.maricopa.gov/robots.txt` returned 404. The older `records-request-info.pdf` link now returns 404.

### AZ-4 AOC bulk / compiled data (Rule 123) — REQUEST / PAID
- [SEARCH] Recurring bulk data from the AOC covers traffic and criminal data only, under a bulk records license plus a performance bond.
- Compiled civil data goes through a separate compilation request, with an affidavit where identifiable information is involved.
- Custodians may sell subscriptions "with a fee in an amount the custodian specifies." No civil judgment product was found.

### AZ-5 Maricopa Superior Court / Clerk — BLOCKED
- `https://www.superiorcourt.maricopa.gov/robots.txt` has `Disallow: /search/` and `Disallow: /Docket/`.
- `www.clerkofcourt.maricopa.gov/robots.txt` returned an Akamai "Access Denied".

### AZ-6 Maricopa County Sheriff sales on Tyler CivilView — BUILDABLE (empty today)
- URL: https://salesweb.civilview.com/Sales/SalesSearch?countyId=47 (HTTP 200).
- Today the page shows "No search results found." Same platform and terms as WA-4 below.
- Header: "This site is provided as a public service by the Maricopa County Sheriffs Office and is only intended to be general summary information to the public."

---

## California (CA)

### Statewide rule (Cal. Rules of Court 2.503, read live at courts.ca.gov)
- (f): "The court may only grant electronic access to an electronic record when the record is identified by the number of the case, the caption of the case, or the name of a party, and only on a case-by-case basis. This case-by-case limitation does not apply to the court's electronic records of a calendar, register of actions, or index."
- (g): "The court may provide bulk distribution of only its electronic records of a calendar, register of actions, and index."
- Effect: each superior court decides for itself, and bulk data comes only as index, register or calendar products. Owner question: whether scraping a court's online *calendar or index* pages counts as "bulk distribution" that the court must provide, or is simply permitted access.

### CA-1 Los Angeles Superior Court Civil Index / PAOS — BLOCKED (login, fees, case-by-case terms)
- URL: https://www.lacourt.ca.gov/paos/v2web3/CivilIndex/Search (HTTP 200). The form has `UserID` and `Password` fields, and accounts are Regular, Prepayment, or Guest.
- `www.lacourt.ca.gov/robots.txt` returns 404.
- PAOS User Agreement (https://lascpubstorage.blob.core.windows.net/cpw/LIBSVCCourtTechnology-13-PAOSUserAgreement.pdf, ¶10): "information provided by and obtained from this web site, intended for use on a case-by-case basis, does not constitute the official record of the court".
- [SEARCH] Name searches carry a fee.

### CA-2 Santa Clara Superior Court Civil Case Index — PAID
- Page: https://santaclara.courts.ca.gov/online-services/case-information-online/requesting-cd-civil-case-index (live).
- Fields: party names and types, case number, title, file and disposition dates, status, events.
- Format and frequency: "tab delimited ASCII text format", updated quarterly.
- Fee: "The actual cost of producing the disk, and Administrative costs". A Justia copy of the form lists $150 [SEARCH].
- Limit: "may not be requested by the same individual or organization more than once per calendar quarter".

### CA-3 Fresno Superior Court case index — PAID
- Page: https://fresno.courts.ca.gov/online-services/case-information/case-index-ordering (live).
- Price: "The cost is $70.00 per report and each report shall not exceed one month of data." Ordered by mail.
- Excluded from the index: address, government ID, driver's license number and date of birth, among others.

### CA-4 Other county portals — SEARCH-ONLY or not checked
- [SEARCH] Riverside: name search carries a fee.
- [SEARCH] Sacramento: free portal.
- [SEARCH] San Benito: the portal offers CSV export of a filed-documents notice page.
- None was verified live for robots, terms or a date-range mode. They are listed as leads only.

### CA-5 San Bernardino County Sheriff "Property Sales Listing" — BUILDABLE (low volume)
- URL: https://wp.sbcounty.gov/sheriff/property-sales-listings/ (HTTP 200).
- Each listing block has: Sale Date & Time (with postponed or rescheduled notes), Sheriff's No., Court Case No. (e.g. `CIVSB25xxxxx`), property (street address and APN, or a vehicle), and a "View Sale Notice" PDF.
- About 4 or 5 active sales today. Non-foreclosure sales under writ of execution (CCP 701.540) are included.
- The notice PDFs are scanned images (JPEG with no text layer, verified), so debtor names would need OCR.
- The WordPress media API lists the notices: `https://wp.sbcounty.gov/sheriff/wp-json/wp/v2/media?search=sale&mime_type=application/pdf` (X-WP-Total 23).
- Robots (`wp.sbcounty.gov/robots.txt`): `User-agent: *` / `Disallow: /wp-admin/` / `Allow: /wp-admin/admin-ajax.php`. SemrushBot is disallowed entirely.
- Terms: no site terms page was found on the listing.

### CA-6 data.ca.gov (CKAN) — no court datasets
- Catalog searches for judgment, small claims, civil case and court filings returned nothing relevant.
- Note: `data.ca.gov/robots.txt` has `Disallow: /api/`. I made 4 catalog queries before reading it; no data was loaded.

---

## Hawaii (HI)

### HI-1 eCourt Kōkua — BLOCKED
- `jimspss1.courts.state.hi.us/robots.txt` returns 404.
- The disclaimer page (`/eCourt/ECC/ECCDisclaimer.iface`) redirect-loops for non-browsers.
- [SEARCH] The disclaimer page carries a CAPTCHA: "By accessing eCourt Kōkua, you agree that you have read, understood and will abide by all statements set forth in this disclaimer."
- `www.courts.state.hi.us` returns 403 to this container for all paths, robots.txt included.

### HI-2 Bulk / compiled data under Hawai'i Court Records Rule 10.17 — REQUEST
- Read via a courtrules.net mirror, because the judiciary host returned 403.
- Requests go in writing to the Administrative Director, and the requestor pays programming and other costs.
- "A requestor should not be granted direct access to any production computer system or data base in the usual course."
- The Director may take steps against automated data mining.
- 10.17(f): "Personal information shall be safeguarded". Bulk releases may include only the zip code of a home address.
- [SEARCH] Existing bulk channels run through the Hawai'i Information Consortium (Tyler) and cover traffic abstracts. Their terms forbid combining the data with other databases.

---

## New Mexico (NM)

### NM-1 Case Lookup (caselookup.nmcourts.gov) — BLOCKED (terms)
- The host did not answer from the shell (HTTP 000). WebFetch read the page.
- Disclaimer: "Use of this site for any purpose other than viewing individual electronic court records" and "attempts to download multiple records per transaction, are strictly prohibited". Data use "is subject to NMSA 1978, Sec. 14-3-15.1".
- No CAPTCHA was seen.

### NM-2 re:SearchNM / bulk — BLOCKED / REQUEST
- [SEARCH] The Case Access Policy states "bulk record download is prohibited by New Mexico Supreme Court Order No. 10-8500 dated September 15, 2010 and No. 13-8500 dated August 28, 2013".
- re:SearchNM requires an account and an NDA.
- [SEARCH] Statewide compiled-data requests go to the AOC under its "Guidelines on Data Compilation Requests".
- Owner question: whether an AOC compiled-data request for civil judgments is possible at all under those orders.

---

## Nevada (NV)

### NV-1 Clark County Sheriff Civil "Sheriff's Sales" (yearly pages, 2013–2026) — BUILDABLE (no debtor names)
- URLs: `https://www.clarkcountynv.gov/government/departments/sheriff_civil/sheriff_s_sales/{YYYY}-sales` for 2013–2025 (HTTP 200), plus 2026 (HTTP 200, 24 KB). Index page: `.../sheriff_s_sales/index.php`.
- Fields: sale date, case number, property address, APN, law firm and phone, status (SCHEDULED / CONTINUED / CANCELLED / COMPLETED).
  - Case numbers include District Court `A-xx-xxxxxx-C/-F/-B` and Justice Court style `25CN001229` / `21C017270`.
  - Some rows are "CHOSE IN ACTION" sales, i.e. sales of the debtor's claims or rights to sue.
- Rows: about 51 dated rows on 2026 (39 with an APN) and about 50 on 2025.
- Sample: `01/07/2026 | A-24-89xxxx-C | [ADDRESS] LAS VEGAS, NV 891xx | APN:125-18-xxx-xxx | [LAW FIRM] | SCHEDULED 9:00 AM`.
- No debtor name or amount. Join on APN to Clark parcel owners to get a name.
- Robots (`www.clarkcountynv.gov/robots.txt`): `User-agent: *` / `Allow: /` / `Sitemap: https://www.clarkcountynv.gov/sitemap.xml`.
- Terms: no disclaimer or terms page was found (`/disclaimer` returns 404).

### NV-2 Las Vegas Justice Court records inquiry — SEARCH-ONLY
- URL: https://lvjcpa.clarkcountynv.gov/Anonymous/default.aspx (Tyler Odyssey; HTTP 200, no CAPTCHA seen).
- Modes: Civil Records search and Court Calendar.
- Footer: "Copyright 2023 Tyler Technologies. All rights Reserved." No usage terms were found. `robots.txt` returns 404.
- It is a search portal, so it is not scraped under the brief.

### NV-3 Eighth Judicial District Court public access (cvpublicaccess.clarkcountynv.gov) — SEARCH-ONLY
- Wicket app with a browser-info redirect. The robots.txt path returns the app HTML (no robots file).
- [SEARCH] The EJDC administrative records policy "does not apply to case records". No bulk product or price was found.

### NV-4 Nevada AOC (nvcourts.gov) — not reachable
- Cloudflare "Just a moment..." challenge (403).

---

## Oregon (OR)

### OR-1 Oregon State Sheriffs' Association notices site (oregonsheriffssales.org) — BUILDABLE (listing metadata only)
- Purpose: statewide posting site for sheriff's sale notices under ORS 18.860–18.993 (writs of execution and judicial foreclosure).
- Live counts by county: Multnomah 6, Lane 4, Clackamas 3, Deschutes 3, Jackson 3, others 0–2. 33 active listings.
- WordPress REST API (HTTP 200, no auth):
  - `GET https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100` (X-WP-Total 33). Each listing has `title` (the case caption "PLAINTIFF vs. DEFENDANTS"), `date`, `county` (taxonomy id) and `property_types`.
  - Property types: 753 "28-day Real Property Notice (Sheriff's Sale)" = 32; 715 "10-day Personal Property Notice" = 1.
  - `.../wp/v2/county?per_page=100` returns 36 counties.
  - `acf` is empty, so the sale date and address must be parsed from the HTML listing page. The page shows "Court Case Name", "Address", "Sale Date", "Sale Time", "Notice Of Sale" and "Writ/General Judgment" links.
  - `.../wp/v2/media?mime_type=application/pdf` (X-WP-Total 2,629, earliest 2022-09-16) lists every uploaded writ, judgment and notice PDF. Filenames often carry the case number (e.g. `26CVxxxxx-NJS.pdf`).
- **PDF downloads are behind a JS bot challenge.** A direct GET returned an HTML "One moment, please..." page. Do not try to defeat it, so the PDFs are not loadable. Only the listing JSON and HTML are.
- Sample listing title: `[LENDER], Plaintiff, vs. [DEFENDANT]; [DEFENDANT]; ... Defendants.` with `[ADDRESS] Portland Oregon 972xx`, `Sale Date: 01/05/2027`.
- Robots (Yoast): `User-agent: *` / `Disallow: /wp-admin/` / `Allow: /wp-admin/admin-ajax.php`.
- Terms:
  - "© 2026 Oregon Sheriffs Sales. All Rights Reserved."
  - "OSSA's sole function in relation to Sheriffs' Sales ... is to post legal notices as authorized by ORS 18.924."
  - "Not all pending Sheriffs' Sales are posted on this site."
  - No clause addresses automated access.
- Value: mostly judicial foreclosures (lender or HOA plaintiffs), with some money-judgment executions (e.g. LLC v. corporation, "Writ/General Judgment"). There is no amount on the listing, so classify each row as foreclosure or execution from the title.
- Owner question: whether "All Rights Reserved" on a statutory legal-notice site bars reuse of the captions.

### OR-2 Tyler CivilView: Deschutes (countyId=30) and Josephine (countyId=54) — BUILDABLE
- Same platform as WA-4.
- Deschutes: 5 open sales. Columns: Sheriff #, Sales Date, Plaintiff, Defendant, Address, Attorney Name.
- Josephine: 2 open sales, and it adds the court case number (e.g. `25CVxxxxx`).

### OR-3 OJCIN / OECI (Oregon Judicial Case Information Network) — PAID
- Fee schedule (https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf, "OJCIN Online Fees - September 1, 2025", read live):
  - Monthly subscription: $36 a month (General Access, no documents), up to $2,325 a month (Data Reseller with Bulk Data).
  - "$29.00 Daily Reports (Judgment Index Reports, New Case Index)". **A daily judgment index exists, but only for subscribers.**
  - "$1,200.00 Bulk Data Administrative Fee (set up fee)" and "$575.00 Monthly Bulk Data Fee". Bulk data needs a separate application and agreement.
- OJCIN Terms of Use ¶5: "Unless You have subscribed to OJCIN as a 'Data Reseller' ... You shall not access or use of OJCIN: As part of your business as a Data Broker ... For obtaining data for inclusion in a database that is acces[sible by third parties]".
- `www.courts.oregon.gov/robots.txt` is the oregon.gov SharePoint file. It disallows only layouts and search pages.
- Owner question: the cheapest legitimate judgment feed is probably the $29 add-on to an OJCIN subscription. Our internal-only use may or may not fall outside the "Data Reseller" definition.

---

## Washington (WA)

### WA-1 dw.courts.wa.gov (statewide case, person and attorney search) — SEARCH-ONLY
- Robots: `User-agent: GPTBot` / `Disallow: /`. Nothing else is disallowed.
- The page says: "This site is a search engine for cases filed in the municipal, district, superior, and appellate courts of the state of Washington."
- It also warns: "Some case information may not display correctly at this time, including dockets, judgments, or document links."
- There is no date-range or bulk mode. Name or case search only.

### WA-2 AOC JIS data dissemination — REQUEST / PAID, with a commercial-solicitation bar and no addresses
- Policy (https://www.courts.wa.gov/datadis/docs/DataDisseminationPolicy.pdf, read live):
  - III.C: "The use of JIS records or JIS reports for the purpose of commercial solicitation of individuals named in the court records is prohibited. Requests for JIS data for this purpose will be denied."
  - III.G: index reports exclude "party addresses and telephone numbers" among other items.
- Fee schedule (https://www.courts.wa.gov/dataDis/?fa=datadis.feeSchedule): Data Warehouse Evaluation/Research/Programming $68.00/hour; Data Reporting $67.00/hour; CPU $15.00/minute; Administrative Fee $62.00/report; electronic file no charge.
- Robots: `www.courts.wa.gov/robots.txt` disallows `/publicftp/` and other paths that do not matter here.
- Owner question: whether owner outreach to debtors counts as "commercial solicitation of individuals named".

### WA-3 King County / other county portals — SEARCH-ONLY / not checked
- [SEARCH] King County Superior Court (DJA eCourt), King County District Court eCourt, Pierce LINX and the Odyssey Portal for 37 counties are all case-search portals, and some need an account. They are not scraped.
- King County Socrata `sem2-idbn` "Ex-Parte via the Clerk" was last updated 2015. Not evaluated further.

### WA-4 Snohomish County Sheriff sales on Tyler CivilView (countyId=26) — BUILDABLE
- URL: https://salesweb.civilview.com/Sales/SalesSearch?countyId=26 (HTTP 200, "last updated: 12/7/2026 10:01:00 AM").
- Today: 4 open sales. Columns: Sheriff #, Sales Date, Plaintiff, Defendant (full party string with names), Address (with city and zip).
- The county page says: "Sheriffs office sales are judicial foreclosures (or executions) on real property to satisfy a monetary judgment."
- Sample: `26002577 | 12/11/2026 10:00 AM | [HOA] | [DEFENDANT] AND [SPOUSE]...; MORTGAGE ELECTRONIC REGISTRATION SYSTEMS... | SALE FOR REAL PROPERTY LOCATED AT [ADDRESS], BOTHELL, WA 98012`.
- Access:
  - A plain GET returns open sales.
  - Sold or cancelled history needs the page's own POST search form (`IsOpen=false`, `MonthNumber`, `PropertyStatusDate`), which sends no personal data.
  - Detail pages (`/Sales/SaleDetails?PropertyId=...`) need the county session and return the county list without it.
- Robots: `https://salesweb.civilview.com/robots.txt` returns 404 (none).
- Terms: the page disclaimer says "This site is provided as a public service by the Snohomish County Sheriffs Office and is only intended to be general summary information to the public ... does not warrant the accuracy, completeness, or timeliness". No usage restriction was found.
- `snohomishcountywa.gov/robots.txt` disallows Baidu and Yandex entirely, and only admin and search paths for `*`.
- The same CivilView platform hosts 67 jurisdictions nationwide (NJ, OH, TX constables, and others). Relevant to other regions' researchers.

### WA-5 Thurston County Sheriff sales page — BUILDABLE (small, html)
- URL: https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales (HTTP 200).
- Per sale: date, address, Cause No. (`26-2-02853-34`), "Public Notice of Sale" link labelled with the defendant surname, Redemption months, Opening Bid (e.g. `$21,676.71`, which approximates the judgment), Sold For, Sold To (e.g. "Judgment Creditor"), and CANCELLED flags.
- History stays on the page (back to at least July 2026).
- Robots: Drupal default. Disallows only admin, search and user paths for `*`.

### WA-6 Clark County (WA) Sheriff upcoming sales — BLOCKED
- `clark.wa.gov/robots.txt` reads `User-agent: *` / `Disallow: /`.

### WA-7 Pierce County Sheriff upcoming sales — not parsed
- `piercecountywa.gov/2945/Upcoming-Sheriff-Sales` returned no PDF links or sale rows in static HTML. Content is probably in CivicPlus widgets. The robots file lists `User-agent: *` with no blanket disallow. Left for follow-up.
- King County sheriff real property sales moved to `king.wa.sheriffsaleauctions.com` (403 to this container) [SEARCH].

---

## Verdicts

- **AK: covered-possible.** Daily general-civil and debt-collection *filings* PDF, with names, no amounts and no judgments. CourtView is blocked by robots. Bulk is by request.
- **AZ: covered-possible (weak).** Only the Maricopa sheriff CivilView list, empty today. The statewide portal has a CAPTCHA; Maricopa JC bulk is paid ($33/month, plus a DDA and insurance).
- **CA: covered-possible (weak).** Only the San Bernardino sheriff sale listing (case number, APN, scanned notices). Court indexes are paid per court (Santa Clara, Fresno). LA needs an account, and its terms say "case-by-case".
- **HI: blocked.** eCourt Kōkua has a CAPTCHA and an anti-mining rule. Judiciary hosts return 403. Bulk is by written request with addresses stripped.
- **NM: blocked.** Case Lookup terms forbid anything beyond viewing individual records, and Supreme Court orders forbid bulk download.
- **NV: covered-possible.** Clark County sheriff sales 2013–2026 (case number, APN, status; no names).
- **OR: covered-possible.** OSSA statewide sale listings via WP JSON, plus CivilView for Deschutes and Josephine. The real judgment index is the paid OJCIN product ($29/month daily judgment index add-on, on top of a subscription).
- **WA: covered-possible.** Snohomish CivilView and Thurston sheriff sales. AOC bulk is paid, bars commercial solicitation, and excludes addresses.

```yaml
- state: AK
  source_id: ak.courts.general_civil_filed
  url: https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf
  format: pdf
  fields: [case_number, case_type, party_type, party_name, file_date, court_location]
  rows_estimate: ~210 defendant rows per rolling 7 days (~118 Debt Collection); ~10k/yr
  notes: GET daily after 21:00 AKT (file overwritten; Last-Modified header); pdftotext -layout; case_type line follows case_number; dedupe on case_number. Filings only, not judgments. No archive.
- state: AK
  source_id: ak.courts.fed_filed
  url: https://public.courts.alaska.gov/web/scheduled/docs/fedfiled.pdf
  format: pdf
  fields: [case_number, party_type, party_name, file_date, court_location]
  rows_estimate: one month of eviction filings per file (prior month; refreshed weekly Mondays)
  notes: monthly eviction filings; GET on the 2nd of each month; eviction sealing risk.
- state: OR
  source_id: or.ossa.sheriff_sales
  url: https://oregonsheriffssales.org/wp-json/wp/v2/property-listing?per_page=100
  format: json
  fields: [case_caption, county, property_type, posted_date, listing_url, sale_date, address]
  rows_estimate: ~33 active; ~2,600 PDFs uploaded since 2022-09 (PDFs not fetchable, JS bot challenge)
  notes: JSON gives caption/county/type/date; sale_date and address parsed from listing_url HTML; county ids via /wp-json/wp/v2/county?per_page=100; do NOT fetch wp-content PDFs. Mostly judicial foreclosure; classify writ-of-execution rows.
- state: OR
  source_id: or.deschutes.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=30
  format: html-table
  fields: [sheriff_number, sale_date, plaintiff, defendant, address, attorney]
  rows_estimate: ~5 open
  notes: GET = open sales; sold/cancelled via page POST form IsOpen=false. Daily.
- state: OR
  source_id: or.josephine.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=54
  format: html-table
  fields: [sheriff_number, case_number, sale_date, plaintiff, defendant, address]
  rows_estimate: ~2 open
  notes: as Deschutes.
- state: WA
  source_id: wa.snohomish.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=26
  format: html-table
  fields: [sheriff_number, sale_date, plaintiff, defendant, address]
  rows_estimate: ~4 open; executions and judicial foreclosures
  notes: GET daily; history via POST form IsOpen=false + MonthNumber. Defendant field is the full party string.
- state: WA
  source_id: wa.thurston.sheriff_sales
  url: https://www.thurstoncountywa.gov/departments/sheriff/support-services-bureau/sheriff-sales
  format: html-table
  fields: [sale_date, address, cause_number, defendant_surname, redemption_months, opening_bid, sold_for, sold_to, status]
  rows_estimate: ~10-20 per year on page
  notes: single page, parse text blocks; opening_bid approximates the judgment amount.
- state: NV
  source_id: nv.clark.sheriff_sales
  url: https://www.clarkcountynv.gov/government/departments/sheriff_civil/sheriff_s_sales/2026-sales
  format: html-table
  fields: [sale_date, case_number, address, apn, law_firm, status]
  rows_estimate: ~50 per year, 2013-2026 (~600 total)
  notes: one page per year ({YYYY}-sales, 2013..2026); no debtor names (join APN to Clark parcels); includes justice-court and chose-in-action sales.
- state: CA
  source_id: ca.sanbernardino.sheriff_sales
  url: https://wp.sbcounty.gov/sheriff/property-sales-listings/
  format: html-table
  fields: [sale_datetime, sheriff_number, court_case_number, property_address, apn, notice_pdf_url]
  rows_estimate: ~5 active
  notes: parse listing blocks; notice PDFs are scanned images (OCR for debtor names); media list via /sheriff/wp-json/wp/v2/media?search=sale&mime_type=application/pdf.
- state: AZ
  source_id: az.maricopa.sheriff_sales
  url: https://salesweb.civilview.com/Sales/SalesSearch?countyId=47
  format: html-table
  fields: [sheriff_number, sale_date, plaintiff, defendant, address]
  rows_estimate: 0 open on 2026-12-07
  notes: same CivilView adapter; low yield.
```

Per-state verdicts (one line each):
- AK covered-possible (filings PDF, not judgments)
- AZ covered-possible-weak (Maricopa CivilView only; court data CAPTCHA or paid)
- CA covered-possible-weak (San Bernardino sheriff only; court indexes paid or login)
- HI blocked (CAPTCHA, 403, request-only bulk)
- NM blocked (terms and Supreme Court orders forbid bulk)
- NV covered-possible (Clark sheriff sales, no names)
- OR covered-possible (OSSA + CivilView; judgment index paid via OJCIN)
- WA covered-possible (Snohomish CivilView, Thurston; AOC bulk paid and restricted)
