# Query-shape techniques: turning a lookup-only public records portal into a bulk collection

*Scope note (researcher, 2026-12-17).* The project already runs several of these shapes. Its
`docs/sources/vendor-platforms.md` and `docs/sources/access-rulings.md` cover recording-date
partitions on Tyler Self-Service, LandmarkWeb, AcclaimWeb, RecorderWorks, BrowserView and
Nebraska Deeds Online. Its adapters also use first-letter grantor splits (Harris TX), an
XHR JSON grid (AcclaimWeb), published daily and monthly clerk files (Hillsborough, Hernando,
Citrus FL; Harris TX), court calendars (Vermont), weekly judgment books (Hamilton IN), sale
notices and daily open-data snapshots (Fulton GA). The new material below is:

- sequential case and instrument number enumeration,
- wildcard and prefix enumeration on court sites,
- hearing, calendar and judgment-date searches,
- weekly and daily state and county judgment reports that replace search,
- seeded lookups,
- completeness checks.

The owner's rules apply throughout: no logins, CAPTCHAs, bot walls, robots-disallowed paths,
anti-automation terms or OCR. Each technique is flagged where it typically crosses one of them.
Claims marked "(search-result excerpt)" come from a search-engine summary because the page
itself refused the fetch (403) or could not be read. Treat them as weaker.

## 1. Date-range and per-day partitioning, and handling result caps

### Takeaway
A search by filing or recording date with no name is the standard bulk shape wherever a portal
offers it. Result caps are beaten in two steps. First shrink the window, from a year down to
one day. Then split a capped day by a second dimension: document or case type, then name
prefix. Detect the cap either from a "Total" count or from exactly N rows returned. The best
documented recursive version is Case Harvester for Maryland, which splits any query that hits
the 500-result cap into narrower queries until the whole search space is covered.

### Cited Findings
- The LSC Civil Court Data Initiative states its rule for courts. Where a site allows
  date-range searches, its software searches each date and then each case. Where it does not,
  it works out the court's case-numbering pattern and collects every number in that pattern.
  It aims to "systematically identify all cases filed from 2016 through the present." —
  [LSC CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- Case Harvester (Maryland Judiciary Case Search) splits work between a spider and a scraper:
  - The spider discovers case numbers by submitting search queries and iterating through the
    results.
  - "The MJCS only returns a maximum of 500 results." A query at the cap is split "into a set
    of more narrowed queries", each "split again if more than 500 results are returned, and so
    forth", until the MJCS "is exhaustively searched for case numbers."
  - The README does not say which dimension is split.
  - Source: [CaseHarvester README](https://github.com/dismantl/CaseHarvester)
- Big Local News `court-scraper` has two search modes:
  - `search_by_date(start_date, end_date)`, which defaults to the current day and returns only
    results-page metadata unless `case_details=True`.
  - A case-number search.
  - Its docs say some sites "only offer basic search by party or case number, whereas others
    support advanced search", and they mention a 500-record cap as the reason to split.
  - Source: [court-scraper usage docs](https://github.com/biglocalnews/court-scraper/blob/main/docs/usage.md)
- Harris County TX Clerk Real Property search (ASP.NET form), as the project already uses it:
  - One search is one recording day and one instrument type.
  - It "shows at most 200 rows and an anonymous session cannot page past them".
  - The full search is therefore split by the first letter of a grantor name (A-Z, 0-9). A
    letter still at the cap is split again by its first two characters.
  - Source: [`src/equity/adapters/tx/harris_clerk_rp.py`](../../src/equity/adapters/tx/harris_clerk_rp.py),
    against https://www.cclerk.hctx.net/Applications/WebSearch/RP.aspx
- AcclaimWeb (Hamilton County OH), as the project already uses it: one recording day is a form
  POST, then `POST Search/GetSearchResults`. That returns Kendo grid JSON sorted by instrument
  number, 500 rows a page, with `{"Data": [...], "Total": N}`. `Total` makes cap and paging
  checks exact. — [`src/equity/adapters/oh/hamilton_recorder_index.py`](../../src/equity/adapters/oh/hamilton_recorder_index.py)
- Page sizes and window limits on platforms the project surveyed:
  - Nebraska Deeds Online: 20 rows a page.
  - USLandRecords i2: 100 rows a page, with no names in the list.
  - Tyler Self-Service: 5 years is "the site's maximum range".
  - Source: [docs/sources/vendor-platforms.md](../../docs/sources/vendor-platforms.md),
    [docs/sources/access-rulings.md](../../docs/sources/access-rulings.md)
- Sussex County (NJ) RecordsNG search help:
  - Optional "Date Received by the County Recorder" From/To range, with 7-, 30- and 90-day
    presets.
  - Document-type selection by checkbox or comma-separated codes.
  - A "Limit Search" setting in multiples of 100 rows, and 25-row display pages.
  - Source: [Sussex RecordsNG help](https://cefile.sussex.nj.us/RecordsNG_Web/HelpBV.htm)
- Delta County CO AcclaimWeb lists separate Party Name, Doc Type and "Record Date search on a
  single day" searches (search-result excerpt) —
  [acclaimweb.deltacountyco.gov](https://acclaimweb.deltacountyco.gov)
- Sacramento Superior Court shows a date-and-type search that sits behind a login. The Journal
  Technologies portal offers a "Public Reports (Filings) Search" by filing date and case type
  with a 5-day window, but it redirects to a login with a math CAPTCHA (out). —
  [docs/sources/access-rulings.md](../../docs/sources/access-rulings.md)
- Washington Superior Courts Odyssey Portal (guide updated December 2, 2026):
  - Smart Search "Advanced Filtering Options" can filter by File Date Start and File End Date,
    Case Type, Case Status and Location.
  - The steps then say "Enter Captcha" before Submit, so this date-filtered search sits behind
    a CAPTCHA (out under the rules).
  - Source: [WA Odyssey Portal User Guide w judgment search](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf)

### Inferences
- The cap-splitting order that wastes the fewest requests is:
  1. Window. Go from year to month to day. Below a day only works where a time filter exists;
     none was documented in the sources found.
  2. Document or case type.
  3. Name prefix: one character, then two.
  Prefix splitting multiplies requests by about 36 per level, so keep it for capped days only.
- Detect a cap from an explicit total where the endpoint gives one (Acclaim `Total`). Where it
  does not, treat exactly N rows (200, 500) as "possibly truncated" and split again. A result
  set that is exactly the cap size is never proof of completeness.
- A date-only search is the cheapest complete shape: one request per day per page. Every other
  technique below is a fallback for portals without it.

### Gaps
- No source documented an hour or time-of-day filter on a public recorder or court search, so
  per-hour splitting could not be confirmed as a real option.
- Case Harvester's README does not name the dimension it narrows on. Its spider source could
  not be fetched (404 on the raw path, and GitHub API access to the repo is not enabled for
  this session).

## 2. Document-type, case-type, hearing and judgment-date searches as the only criterion

### Takeaway
Court portals often have no "all cases filed on date X" search but do have one of these:
- a case type plus location plus year (or filed-date) filter,
- a "new case list by day/week",
- a hearing or calendar search by date range and courtroom or judicial officer,
- on some Odyssey portals, a judgment search by From/To date.
Each of these lists cases without a name. The hearing and judgment searches matter most for
judgment collection, because they surface post-judgment activity: garnishment hearings,
debtor exams and judgment entries.

### Cited Findings
- Searchlight New Mexico collected eviction cases from SOPA:
  - The scraper ran a "'wildcard' search that includes the court location, case type, and
    year".
  - It looped over every magistrate court plus the Bernalillo Metropolitan Court, and four
    eviction case types (Landlord Tenant, Mobile Home Park, Forcible Detainer, Interpleader).
  - Years were "hardcoded in" (2010-2021), then the case summary pages were downloaded and
    parsed.
  - Source: [searchlightdata/New-Mexico-evictions-database](https://github.com/searchlightdata/New-Mexico-evictions-database)
- The WA Odyssey Portal guide lists four relevant functions:
  - "Additional Advanced Search Functions: New Case List (by day/week)".
  - A Search Hearings portlet. You "specify a date range", pick a Location or "all of the
    Superior Courts using Odyssey", a Hearing Type or all types, and a Search Type, with "_"
    as a single-character wildcard. Results toggle between calendar and list views.
  - A Judgment Search portlet with "From Date and To Date fields". Results include "Active and
    Inactive judgments" and "both criminal and non-criminal judgments", with a "View Judgement"
    detail page.
  - The guide's anonymous-access section mentions reCAPTCHA. Whether Search Hearings and
    Judgment Search each need a CAPTCHA was not stated for every portlet.
  - Source: [WA Odyssey Portal User Guide w judgment search](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf)
- Other Odyssey Portal guides describe the same Search Hearings tool (search-result excerpts):
  - Cook County Clerk of Court: Search Hearings is "used to search for court hearings for a
    specified date range", separate from Smart Search.
  - Alameda Superior Court: the parameters include judicial officer.
  - Nebraska: you select the judicial officer, the case categories and both dates of the
    range.
  - Minnesota MCRO: exact date or range.
  - Sources: [Cook County public portal guide](https://www.cookcountyclerkofcourt.org/sites/g/files/ywwepo221/files/document/file/2022-04/OdysseyPortalUserGuidePublicUsersv5.pdf),
    [Alameda Odyssey Portal User Guide](https://www.alameda.courts.ca.gov/sites/default/files/alameda/default/2022-04/Odyssey_Portal_User_Guide.pdf),
    [Nebraska calendar help](https://www.ndcourts.gov/public-access/help/calendar),
    [MN MCRO hearings QRG](https://www.mncourts.gov/mncourtsgov/media/MCRO/QRG-Searching-for-Hearings-in-MCRO.pdf)
- court-scraper's Wisconsin (wicourts) platform takes a `case_types` argument that "accepts a
  list of one or more case types" together with a date search. —
  [court-scraper usage docs](https://github.com/biglocalnews/court-scraper/blob/main/docs/usage.md)
- Vermont Superior Court, as the project already uses it: one calendar page per court unit,
  regenerated overnight. It lists the hearings set for the next few weeks, grouped by day and
  judge: date, time, courtroom, caption, docket number, proceeding, parties and attorneys. —
  [`src/equity/adapters/vt_probate_calendars.py`](../../src/equity/adapters/vt_probate_calendars.py)
  (source https://www.vtcourts.gov/court-calendars)

### Inferences
- A hearing search by date range over "all locations / all hearing types" is a complete
  enumeration of every case with a hearing in the window. It is not a complete list of
  filings: default judgments entered without a hearing do not appear.
- Over a long backfill, hearing searches also reach older cases that are still active
  (post-judgment garnishments, debtor exams). That makes them a strong seed for judgment
  creditors' collection activity.
- A judgment search by date window, where it exists without a CAPTCHA, is the most direct
  judgment-only feed a lookup portal can offer. Check each Odyssey state's portal for it
  before building a case-number crawler.
- Case-type filters are what let a crawler skip family, criminal and sealed categories, which
  the project excludes anyway. Use them to cut request volume, not only to target.

### Gaps
- It is unconfirmed which WA Odyssey portlets (Search Hearings, Judgment Search) are usable
  anonymously without the CAPTCHA. The guide puts "Enter Captcha" in the advanced Smart Search
  steps and mentions reCAPTCHA in the anonymous-access section. A live check is needed.
- No source gave the maximum date span or the result caps for Odyssey Search Hearings.

## 3. Wildcard and prefix name searches (alphabet enumeration)

### Takeaway
Prefix enumeration works where a portal accepts a partial name with a short minimum, but it is
the most expensive and least clean shape:
- Minimums differ by portal. WA Odyssey requires 3 characters of a last name; Maryland accepts
  1 character plus `%` (search-result excerpt); some recorders accept any partial last name
  with no wildcard character at all.
- Names with spaces, hyphens, digits and punctuation escape a letter-only alphabet.
- A multi-party document comes back once per matching prefix and has to be de-duplicated by
  its document or case number.
- On some portals wildcards are reserved for registered users, which is out under the rules.

### Cited Findings
- WA Odyssey Portal wildcard rules:
  - "The Wildcard feature allows you to search for incomplete names and case numbers ... type
    an asterisk (*) at the end."
  - "There is a minimum of one character in a first name, three characters in a last name,
    and four characters in a case number."
  - Names with a space or hyphen "might need to conduct more than one search".
  - Wildcards and Soundex cannot be used together.
  - "Smart Search capabilities using wildcards is not available to anonymous users. Anonymous
    users wanting to search using wildcards, will need to register for an account." Under the
    rules this is out.
  - Case-number wildcard form: "YR-#* (18-2*= 2018, Case Type and * for wildcard)".
  - Source: [WA Odyssey Portal User Guide w judgment search](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf)
- Maryland Judiciary Case Search:
  - Name searches default to exact names. A partial search needs "at least the first
    character of the last name, followed by a % symbol" (search-result excerpt; the FAQ page
    returned 403 to fetch).
  - An MSBA article states a stricter rule (first two characters of the last name and one of
    the first name), which conflicts with the FAQ.
  - Sources: [MD Case Search FAQ](https://www.mdcourts.gov/casesearch2/faq),
    [MSBA article](https://archived.msba.org/news/maryland-judiciary-case-search-recent-updates-and-search-results)
- Sussex County (NJ) RecordsNG accepts partial names with no wildcard character: "The full
  name is not required, but the last name must go first." —
  [Sussex RecordsNG help](https://cefile.sussex.nj.us/RecordsNG_Web/HelpBV.htm)
- Harris County TX Clerk RP, as the project already uses it:
  - The capped day is split by grantor first letter over A-Z and 0-9, then by two characters
    for letters still capped.
  - "A document with grantors under several letters comes back from each: rows are kept once
    per file number."
  - Source: [`src/equity/adapters/tx/harris_clerk_rp.py`](../../src/equity/adapters/tx/harris_clerk_rp.py)
- Searchlight's SOPA crawl used a wildcard on the case-number side (location + type + year),
  not on names, so it avoided the name-alphabet problem. —
  [searchlightdata/New-Mexico-evictions-database](https://github.com/searchlightdata/New-Mexico-evictions-database)

### Inferences
- With a 3-character minimum, a full two-letter-prefix-equivalent sweep needs AAA-ZZZ: 17,576
  prefixes before digits and punctuation. Without a date filter that is impractical at polite
  pacing. Prefix enumeration is only realistic as a sub-split inside a date window (the Harris
  pattern) or where the minimum is 1-2 characters.
- Completeness holes in alphabet sweeps:
  - names beginning with digits or punctuation (e.g. "1st Choice ...");
  - leading articles indexed as entered ("THE ...");
  - names with leading spaces or hyphens;
  - portals that index only the first party per side.
  Sweeping one side only (grantor) misses documents whose grantor field is blank or held in a
  related-party table. Sweep the other side for the same window and compare counts.
- Prefer a case-number wildcard (year + type + `*`) over a name wildcard wherever both exist.
  It cannot miss names and needs far fewer queries.

### Gaps
- No public source found for recorder-side minimum wildcard lengths on LandmarkWeb or Tyler
  Self-Service name fields.
- Maryland's portal was replaced on 2026-03-14 by a combined portal (search-result excerpt,
  [MD press release](https://www.mdcourts.gov/media/news/2026/pr20260303)). From this
  container on 2026-12-17, `mdcourts.gov/casesearch2/notice` answered "Please enable JS and
  disable any ad blocker", a JavaScript challenge page, which suggests a bot wall now. The
  current partial-name rules and caps are unverified.

## 4. Sequential identifier enumeration (case numbers, instrument numbers, parcel ids)

### Takeaway
Most US court case numbers and recorder instrument numbers are a year-scoped consecutive
sequence (county or court + year + type + sequence). That makes "fetch number 1 to the highest
issued" a complete enumeration where the portal answers a direct number lookup. Two research
groups used this as their standard method: Open Justice Oklahoma and the Franklin County OH
Civil Justice Data Commons scraper. LSC CCDI names it as its fallback when there is no date
search.

How it works:
1. Find the upper bound: the latest issued number, from a recent-date or calendar search, a
   daily list, or probing.
2. Walk the range.
3. Log gaps: void, sealed or unassigned numbers.
4. Re-walk recent tails, because numbers keep being issued.

The cost is one request per number. At polite pacing that limits it to modest-volume courts or
long-running backfills.

### Cited Findings
- LSC CCDI: where date searches are absent, it identifies "the court's case-numbering pattern"
  and builds software that collects every case number in that pattern. —
  [LSC CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- Open Justice Oklahoma (`ojo` R package):
  - Documented call: `oscn_scrape(oscn_counties, c("CF", "CM"), 2008:2015, 1:1000, updatedb = TRUE, update_freq = 100)`,
    which walks courts × case types × years × sequence numbers.
  - `oscn_scrape_open()` re-scrapes the sequence numbers of cases still `OPEN` in the database.
  - `oscn_scrape_all()` and `oscn_scrape_remaining()` are named but not documented on the page.
  - Source: [ojo oscn_scrape_open.R](https://rdrr.io/github/openjusticeok/ojo/src/R/oscn_scrape_open.R)
  - A related ojo helper is described as searching OSCN "for the last case filed for the
    specified courts, case types, and years, then scrapes all numbers from 1 to the last case"
    (search-result excerpt from the same package's docs).
- Code for Tulsa's `oscn` Python library requests cases by county, year and number:
  `oscn.request.Case(county='tulsa', year='2018', number=84)` (search-result excerpt). —
  [codefortulsa/oscn-query](https://github.com/codefortulsa/oscn-query)
- OSCN is now bot-walled (researcher's own observation). A plain request for
  `https://www.oscn.net/robots.txt` from this container on 2026-12-17 returned an "OSCN
  Turnstile" page loading `challenges.cloudflare.com/turnstile`, a Cloudflare Turnstile bot
  wall. The OJO-style sequential crawl of OSCN is therefore out under the owner's rules today.
  — https://www.oscn.net/robots.txt
- Franklin County OH (Civil Justice Data Commons) scraper:
  - `bulk_scrape(driver, year, code, start, end, pause, jitter, ...)` walks a case-number range
    for a year and case code. The code is "almost always CVI for civil cases"; defaults are
    1998 and 3000-6000.
  - Pacing is a 2 s pause plus up to 5 s of jitter.
  - The README warns "overzealous requests will likely result in an IP block" and says to use
    it only "with full permission of the Franklin Co. Court".
  - The README does not say how gaps are handled.
  - Source: [franklin_county_court_scraper](https://github.com/Civil-Justice-Data-Commons/franklin_county_court_scraper)
- Recorder numbering is consecutive by law in some states. Iowa Code 331.606(1) says the
  recorder "may start with number one on the first working day of the calendar year and
  continue to number the instruments consecutively until the last working day of the calendar
  year". The alternative is consecutive numbering between annual settlements. —
  [Iowa Code 331.606](https://www.legis.iowa.gov/docs/code/2025/331.606.pdf)
- Real examples of year + sequence instrument numbers in project sources:
  - Harris County TX Clerk: `RP-YYYY-NNNNNN`.
  - Hamilton County OH AcclaimWeb: `2026-0096446`. Entries sharing an instrument number are one
    document, including VOID entries.
  - Sources: [`src/equity/adapters/tx/harris_clerk_rp.py`](../../src/equity/adapters/tx/harris_clerk_rp.py),
    [`src/equity/adapters/oh/hamilton_recorder_index.py`](../../src/equity/adapters/oh/hamilton_recorder_index.py)
- Sussex County (NJ) RecordsNG has an Instrument Number tab. The number is "a number given by
  the County pertaining to one specific record". —
  [Sussex RecordsNG help](https://cefile.sussex.nj.us/RecordsNG_Web/HelpBV.htm)
- The WA Odyssey case-number wildcard (`YR-#*`, minimum 4 characters) would list a year and
  case type at once, but it is registered-users-only. —
  [WA Odyssey Portal guide](https://www.courts.wa.gov/subsite/sccms/docs/Odyssey_Portal_User_Guide%20w%20judgment%20search.pdf)

### Inferences
- Finding the range:
  - Take the year's last number from the highest number seen on the last day's list or
    calendar.
  - Or use an exponential-then-binary probe for the first number that answers "not found"
    several times in a row.
  - Keep a run-length tolerance (e.g. 50 to 200 consecutive misses) before declaring the end,
    because voids and sealed cases punch holes.
  - Re-check the tail of the current year on every run.
- Gaps should be recorded as their own outcome (not found, sealed, void), not dropped. The gap
  rate is itself a completeness signal against published filing counts.
- Parcel-roll enumeration is the same idea with an external key list. A tax collector portal
  that looks up one parcel id at a time becomes complete over the assessor roll (see section
  8).
- Sequential crawls are where terms and robots checks most often bite: high request counts and
  per-record pages. The two named court examples are now walled (OSCN) or carry a
  permission-only README (Franklin).

### Gaps
- No public, open-source recorder scraper that enumerates instrument numbers was found.
- The rule for detecting the end of a range is not documented in any source found. The figure
  above is an inference.

## 5. Blank searches, sort and paging parameters, and export buttons

### Takeaway
On several recorder platforms a date window with every document type ticked and no name is,
in effect, the blank search that returns everything. Where a list has an "export to
CSV/Excel" or "print all pages" button, one export per window replaces page-by-page scraping.
Paging and sort parameters (instrument-number order, page size) give stable cursors for
resuming.

### Cited Findings
- Nebraska Deeds Online: "A date-range search with every type box ticked and no name returns
  the window's instruments, 20 a page". USLandRecords i2: a "date search with no name (all
  types, 100 rows a page)". — [docs/sources/vendor-platforms.md](../../docs/sources/vendor-platforms.md)
- The AcclaimWeb results grid JSON comes back "sorted by instrument number, 500 rows a page"
  with a `Total`. — [`src/equity/adapters/oh/hamilton_recorder_index.py`](../../src/equity/adapters/oh/hamilton_recorder_index.py)
- Collier County FL Clerk's Official Records search lets users "Export a list of search
  results in standard Microsoft Excel format". — [Collier Clerk](https://collierclerk.com/?p=12498)
- San Diego County's AcclaimWeb user guide has a section "Exporting to CSV Before Printing"
  (search-result excerpt; the PDF returned 403). —
  [Using AcclaimWeb Search Features (San Diego)](https://arcc-acclaim.sdcounty.ca.gov/Documents/Support/UsingAcclaimWebSearchFeatures.pdf)
- Sussex County (NJ) RecordsNG offers "PDF/Print Page and PDF/Print All Pages" to "create a
  PDF document for the current page or for all pages". —
  [Sussex RecordsNG help](https://cefile.sussex.nj.us/RecordsNG_Web/HelpBV.htm)
- Citrus County FL Clerk "Court Records Search - Bulk Data", as the project already uses it:
  - A public export form: pick filings or dispositions, a date window and court types.
  - It returns `export.zip` with Case, Party and other CSVs.
  - Source: [`src/equity/adapters/fl/citrus_civil.py`](../../src/equity/adapters/fl/citrus_civil.py)
- St. Lucie County FL Clerk publishes a "Download and Filter Data" guide for its self-service
  downloads (search-result excerpt). —
  [St. Lucie guide](https://docs.stlucieclerk.gov/Self-Service/Download%20and%20Filter%20Data.pdf)

### Inferences
- Look for an export button before writing any row parser. An export of a date window is
  usually one request per window instead of one per page. It also keeps fields the HTML grid
  hides.
- A PDF "print all pages" export is a text PDF generated from the index, not a scanned image.
  Parsing it is not OCR, so it stays inside the no-AI rule. Confirm it has a text layer.
- Use the portal's stable sort key (instrument or case number) as the resume cursor. Never
  page by offset over a sort that can change as new rows are indexed.

### Gaps
- No source confirmed export caps (maximum rows per export) for AcclaimWeb or Collier.
- No portal was found that returns all records for a truly empty form (no date at all). Every
  documented "blank" search still takes a date window.

## 6. Hidden JSON/XHR endpoints behind the search UI

### Takeaway
Many modern portals fill the results grid from a JSON request. Calling that same request (same
parameters, same pacing, after the same disclaimer click-through) is usually the cleanest
parse. The project already does this for AcclaimWeb.

Legally and under the project's rules, it is treated like the page it comes from:
- RFC 9309 matches robots rules against any URI path, so an API path under a disallowed prefix
  is disallowed.
- Terms that require access "through the interface" exclude it.
- An XHR that carries a CAPTCHA token or a browser-fingerprint hash cannot be reproduced
  without crossing the rules.

Under US anti-hacking law (the CFAA), public pages carry no "without authorization" problem
after hiQ v. LinkedIn, but terms-of-use (contract) claims are a separate question.

### Cited Findings
- AcclaimWeb, as the project already uses it: `POST Search/GetSearchResults` returns Kendo
  grid JSON `{"Data": [...], "Total": N}` after the record-date form POST. reCAPTCHA v3 is
  loaded but switched off for that search type, and the adapter raises if it is switched on. —
  [`src/equity/adapters/oh/hamilton_recorder_index.py`](../../src/equity/adapters/oh/hamilton_recorder_index.py)
- NewVision BrowserView, Bergen County NJ: the config endpoint `api/search/clientinfo` exposed
  `useRecaptchaV3: 1`, `enableServerRecaptcha: 1` and `maxSearchCountBeforeExpired: 5`. The
  JSON endpoint itself reveals that the search is CAPTCHA-gated, so Bergen is out. —
  [docs/sources/access-rulings.md](../../docs/sources/access-rulings.md)
- Fidlar AVA: "Every search sends a reCAPTCHA v3 token (`FidlarCaptchaSolution` header)",
  which the vendor says is "to prevent data mining". So the XHR cannot be replayed (out). —
  [docs/sources/vendor-platforms.md](../../docs/sources/vendor-platforms.md)
- Compiled Technologies IDX posts a FingerprintJS2 hash to `Default.aspx/setsession`. A loader
  "would have to send an invented device id" (owner's call). —
  [docs/sources/vendor-platforms.md](../../docs/sources/vendor-platforms.md)
- TexasLandRecords.com's terms say not to access the service "by any means other than through
  the interface". That clause excludes direct endpoint calls. —
  [docs/sources/vendor-platforms.md](../../docs/sources/vendor-platforms.md)
- RFC 9309 (robots exclusion):
  - Crawlers "MUST match the paths in 'allow' and 'disallow' rules against the URI", starting
    at the first octet of the path.
  - On a 4xx for robots.txt "the crawler MAY access any resources". On a 5xx it "MUST assume
    complete disallow".
  - A cached robots.txt "SHOULD NOT" be used for more than 24 hours.
  - "These rules are not a form of access authorization."
  - Source: [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html)
- hiQ Labs v. LinkedIn:
  - The Ninth Circuit held in 2019, and reaffirmed in 2022 after the Supreme Court's remand in
    light of Van Buren (2021), that scraping publicly accessible data likely does not violate
    the CFAA's "without authorization".
  - Contract (user agreement) claims were not resolved by that holding, and the case ended in
    a settlement.
  - Sources: [Wikipedia: hiQ Labs v. LinkedIn](https://en.wikipedia.com/wiki/HiQ_Labs_v._LinkedIn),
    [IAPP](https://iapp.org/news/b/us-appeals-court-upholds-public-data-scraping)

### Inferences
- Treat an XHR endpoint as part of the page:
  - Same disclaimer click-through and session cookie.
  - Same robots check on its own path. A `/api/` disallow blocks it even when the HTML page is
    allowed.
  - Same terms reading. "Through the interface", "automated" and "data mining" clauses all
    apply.
  - Same pacing.
- A JSON config endpoint (like BrowserView `clientinfo`, or Acclaim's form flags) is a cheap
  pre-flight that reveals CAPTCHA and limit flags before any search. Read it first and refuse
  when the flags are on.
- An endpoint that needs a token minted by front-end JavaScript (CAPTCHA, fingerprint,
  anti-bot cookie) cannot be called without crossing the rules. It is not a loophole.

### Gaps
- No court decision found that distinguishes calling an undocumented JSON endpoint from
  fetching the rendered HTML for public government records. The legal analysis above rests on
  the general hiQ line and on RFC 9309, not on records-specific rulings.

## 7. Daily and weekly published lists that replace search

### Takeaway
Many courts and clerks publish what their search can't do in bulk. The list:
- daily new-case reports
- weekly judgment and disposition reports
- "new cases filed today" pages
- court calendars
- auction and sheriff sale calendars
- paid daily index feeds
- open-data extracts

These are the cheapest complete feeds. The catch is that many keep only a short rolling
window (days to weeks), so history is lost unless a collector harvests on every publication.

Two new judgment-bearing feeds not in the project:
- Utah's statewide weekly district court Judgment, Disposition and Filing reports (CSV).
- Snohomish County WA's daily Judgments Added, Judgments Changed and New Case reports.

### Cited Findings
- Utah State Courts weekly district case reports. There are three reports:
  - Case Filings Report: case type, case number, location, filing date, party codes, party
    names.
  - Judgment Disposition Report: adds disposition date and type.
  - Judgment Report: judgments "issued during the prior week", with judgment code.
  - Domestic case types are excluded, and only cases classified Public under UCJA Rule
    4-202.02 are included.
  - Reports are "posted each Monday, excluding holidays".
  - Source: [Utah Weekly District Case Reports](https://legacy.utcourts.gov/records/weeklyreports/)
- The Utah listing page on 2026-12-17 showed only the two most recent weeks of each report
  (researcher's own check), so it is a rolling window:
  - `current/judgments/Week_50-Judgments_Report-2026.csv` (12/7/2026, 333 KB)
  - `current/judgments/Week_51-Judgments_Report-2026.csv` (12/14/2026, 356 KB)
  - the matching filings and dispositions files
  - Source: [Utah weekly reports view](https://legacy.utcourts.gov/records/weeklyreports/view.php)
- Snohomish County WA Clerk daily reports, "previously only available in hard copy". Current
  listings ran 2026-11-18 to 2026-12-16, weekdays, with an archive link. Per the FAQ:
  - Daily New Case Report: cases entered into SCOMIS on the date.
  - Judgments Added Report: new judgments entered on the date.
  - Judgments Changed Report: judgments changed on the date.
  - Filed dates are on each data line, and readers are told to "Use the new case number or
    the judgment number provided in our reports" to look up dockets on the WA courts site.
  - Sources: [Snohomish Daily Reports](https://snohomishcountywa.gov/5516/Daily-New-Case-and-Judgment-Audit-Report),
    [Snohomish FAQ](https://snohomishcountywa.gov/FAQ.aspx?QID=339)
- Other new-case pages and feeds (search-result excerpts):
  - Manatee County FL Clerk: a "New Cases Filed Today" page covering county civil,
    misdemeanors and traffic infractions, with no search keywords needed.
    [Manatee Clerk news](https://manateeclerk.com/clerks-news/the-manatee-county-clerk-s-office-introduces-a-new-service-new-cases-filed-today/)
  - Kansas courts: a civil filings webpage where documents "remain on the Kansas Civil Filings
    webpage for three days, unless they are rejected".
    [12th Judicial District news](https://12jd.kscourts.gov/Newsroom/News-Releases/News/2025-News-Releases/April/New-webpage-gives-access-to-new-civil-case-filings)
  - Lake County FL Clerk: daily circuit and county civil feeds for subscribers "for a nominal
    fee" (paid, phase 3). [Lake County Clerk](https://www.lakecountyclerkfl.gov/?p=6061)
  - Broward Clerk: a paid Report Catalog of daily, weekly and monthly reports.
    [Broward Clerk](https://www.browardclerk.org/Clerkwebsite/BCCOC2/faqbbs.aspx)
- Published feeds the project already uses:
  - Hillsborough FL: daily "CivilFiling" files (every party of each new case, kept about a
    month) and a monthly "Bulk Data Case File".
  - Hernando FL: a daily pipe-delimited Civil Data Index.
  - Harris County TX JP courts: a "Judgments Entered" CSV public extract.
  - Harris County District Clerk: CaseSummaryMods datasets.
  - Hamilton County IN: weekly Judgment Book PDFs.
  - Fulton GA: daily Odyssey-extracted "Current Pending Cases" on open data.
  - Sources: [`src/equity/adapters/fl/hillsborough_civil.py`](../../src/equity/adapters/fl/hillsborough_civil.py),
    [`fl/hernando_civil.py`](../../src/equity/adapters/fl/hernando_civil.py),
    [`tx_harris_jp.py`](../../src/equity/adapters/tx_harris_jp.py),
    [`tx/harris_district.py`](../../src/equity/adapters/tx/harris_district.py),
    [`in_hamilton_judgments.py`](../../src/equity/adapters/in_hamilton_judgments.py),
    [`config/liens/ga.fulton.superior_pending_civil.yaml`](../../config/liens/ga.fulton.superior_pending_civil.yaml)
- Sale calendars:
  - Florida clerks run judicial and tax-deed auctions on county RealForeclose and RealTaxDeed
    subdomains. Brevard holds foreclosure sales on Wednesdays at 11:00. Sarasota lists "all
    scheduled tax deed sales ... on the auction calendar by case number" and shows
    postponement and redemption status changes. (Search-result excerpts.)
    [Brevard Clerk](https://www.brevardclerk.us/foreclosures-auction),
    [Sarasota Clerk](https://www.sarasotaclerk.com/e-services/online-property-auctions/tax-deed-services/tax-deed-auctions)
  - New Jersey: Atlantic County advertises sheriff sales on its website and the "Sales-Web
    Civil View" site (search-result excerpt).
    [Atlantic County NJ](https://www.atlanticcountynj.gov/government/county-government/atlantic-county-sheriff-s-office/services/sheriff-sales)
  - Sale-notice adapters the project already has: [`writ_sales.py`](../../src/equity/adapters/writ_sales.py),
    [`sale_listings.py`](../../src/equity/adapters/sale_listings.py).
- NYC ACRIS is a lookup portal with an open-data twin. "ACRIS - Real Property Master"
  (bnx9-e6tj, with Parties 636b-3b5g and Legals 8h5j-fqxa) is on NYC Open Data:
  - Metadata read 2026-12-17: "Update Frequency: Monthly", rows updated 2026-12-09, made
    public 9/23/2013.
  - A third-party page says the extract can lag the live City Register by weeks.
  - Sources: [NYC Open Data API metadata](https://data.cityofnewyork.us/api/views/bnx9-e6tj.json),
    [Firecrawl provider page](https://www.firecrawl.dev/alexandria/agents/providers/data-cityofnewyork-us)

### Inferences
- Before building any crawler against a lookup-only portal, check the same agency for:
  - "reports", "daily", "weekly", "new cases", "calendar", "dockets", "bulk data", "public
    extracts" or "subscription" pages;
  - the state open-data portal.
  Two of the most useful judgment feeds found here (Utah, Snohomish) have no search-side
  equivalent at all.
- Rolling-window lists need a scheduled harvester that runs at least as often as the window is
  short: weekly for Utah, daily for Snohomish and Hillsborough, at least every 3 days for
  Kansas. A missed window is lost unless the agency keeps an archive.
- A published list plus a per-number lookup is the strongest pairing (see section 8). The list
  gives completeness, and the lookup gives the fields the list omits (amounts, addresses,
  satisfactions).

### Gaps
- Field layouts of the Utah judgment CSV (whether amounts and creditor/debtor roles are
  included) and the Snohomish judgment reports were not read. Only the page descriptions were.
  Both need a sample pull.
- The terms of use for Utah's weekly reports beyond the Rule 4-202.02/.03 references were not
  found. The page "includes no other terms of use".

## 8. Pivoting: seeded lookups from a bulk source, and estimating completeness

### Takeaway
A seeded lookup turns a lookup-only portal into a near-complete source by feeding it keys from
a bulk list. Examples of seeds:
- case and judgment numbers from a daily report;
- case numbers from a sale calendar;
- parcel ids from an assessor roll;
- docket references from the FJC IDB, as the project's `docket_pull` already does.

Completeness then equals the seed list's completeness. Measure it against independent counts:
court annual reports by year, county and case type, as LSC CCDI does.

### Cited Findings
- Snohomish County tells readers to "Use the new case number or the judgment number provided
  in our reports" to look up the docket on the Washington courts site. This is an official
  seed-to-lookup pairing. — [Snohomish FAQ](https://snohomishcountywa.gov/FAQ.aspx?QID=339)
- Sarasota's tax deed auction calendar lists sales "by case number" (search-result excerpt).
  This seed feeds clerk case lookups. —
  [Sarasota Clerk](https://www.sarasotaclerk.com/e-services/online-property-auctions/tax-deed-services/tax-deed-auctions)
- AcclaimWeb rows in Hamilton County OH carry the Auditor's parcel number, which keys the
  county's delinquent-tax and parcel sources. This is a recorder-to-parcel pivot. —
  [`src/equity/adapters/oh/hamilton_recorder_index.py`](../../src/equity/adapters/oh/hamilton_recorder_index.py)
- The project's CourtListener docket pull is seeded from the FJC IDB and paced at 5/min,
  50/h and 125/day. — [CLAUDE.md](../../CLAUDE.md)
- LSC CCDI completeness checks:
  - It compares annual filing counts by county and case type with courts' annual reports.
  - It flags any annual rate that deviates more than 10% from the multi-year average.
  - It compiled county counts from more than 30 states into a public Baseline Court
    Statistics dataset.
  - It names known gaps: sealed cases, pre-2016 digitization, case-type changes, numbering
    irregularities.
  - Sources: [LSC CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology),
    [Baseline Court Statistics](https://civilcourtdata.lsc.gov/research/our-work/baseline-court-statistics)
- ProPublica and The Texas Tribune combined two routes:
  - They scraped the 7 counties with online justice-court portals (Collin, Denton, El Paso,
    Fort Bend, Harris, Tarrant, Travis).
  - They sent public records requests for counties without online records.
  - Result: 1.45 million records from 62 justice courts.
  - Plaintiff matching was hard because one lender's name "appeared more than 70 ways".
  - Source: [KSAT/Texas Tribune "how we found out"](https://www.ksat.com/news/texas/2020/08/31/oportun-inc-has-filed-nearly-10000-lawsuits-this-year-against-lower-income-texans-this-is-how-we-found-out/)

### Inferences
- Common seed sources, from strongest to weakest:
  1. A sequential number range (complete by construction, minus voids).
  2. Official daily or weekly lists.
  3. A parcel roll, which is complete for parcel-keyed portals such as tax bills.
  4. Calendars, which cover only cases with hearings.
  5. Party lists from other documents (biased toward already-known debtors).
- To estimate the completeness of a seeded collection, use either check:
  - Compare its counts per year, county and type with published court statistics (the LSC
    method).
  - Run two independent seed routes (e.g. a calendar plus a number range) and treat the
    overlap as a capture-recapture style check. This is a standard statistical idea, not one
    found applied in these sources.
- Party-list seeding, such as searching a recorder for every judgment debtor's name, is a
  lookup per name. It does not make the portal bulk. It is acceptable as targeted enrichment
  but should never be described as complete coverage.

### Gaps
- No source found that publishes a completeness estimate for a seeded-lookup collection built
  from a recorder or tax portal.

## 9. Change detection: keeping a collection current

### Takeaway
Three things change after first collection:
- New records. Handle them by re-running recent days past the index lag.
- Index corrections and late-indexed documents. Handle them with a rolling re-query window and
  by honoring "verified, released or indexed through" dates.
- Case status: judgments entered, satisfied or vacated. Handle this by re-fetching open cases
  (OJO `oscn_scrape_open`), by keeping versioned snapshots (Case Harvester), and by diffing
  daily list snapshots (the project's Fulton GA listing mode).

### Cited Findings
- Index lag figures:
  - Yolo County CA: index updates and corrections "usually occur within 3 business days of
    the recording date" (search-result excerpt).
    [Yolo County](https://ace.yolocounty.gov/222/Document-Search)
  - Utah guidance sets a target for counties of the third through sixth class of "within 5
    business days for indexing" and 10 for completion, and calls the indexing date "the
    preferred and most useful date for title companies" (search-result excerpt).
    [Utah DOPL](https://dopl.utah.gov/wp-content/uploads/2025/04/visibility-and-effect-of-recorded-documents.pdf)
- "Through" dates published on recorder pages:
  - Solano CA: "Recent Index Information Has Been Verified Through" a date.
    [Solano Recorder](https://recorderonline.solanocounty.com/SiteAssets/DisclaimerPage/Disclaimer.html)
  - Cuyahoga OH: a "Certified through" date (search-result excerpt).
    [Cuyahoga](https://it.cuyahogacounty.gov/how-do-i/view/deed-information)
  - Sarpy NE RODLookup: "Indexed Thru: 3/11/2026", marking a frozen archive.
    [docs/sources/access-rulings.md](../../docs/sources/access-rulings.md)
- The project's AcclaimWeb adapter reads the form's "Released through date" and refuses any day
  after it. — [`src/equity/adapters/acclaim.py`](../../src/equity/adapters/acclaim.py)
- OJO's `oscn_scrape_open()` filters the database for `disp_case == "OPEN"` cases filed after a
  cutoff and re-scrapes their sequence numbers. —
  [ojo oscn_scrape_open.R](https://rdrr.io/github/openjusticeok/ojo/src/R/oscn_scrape_open.R)
- Case Harvester keeps "version information for each case, including a timestamp of when each
  version was downloaded". — [CaseHarvester README](https://github.com/dismantl/CaseHarvester)
- In the project's Fulton GA pending-cases source, "a case drops out of the table once it
  closes". The list is snapshotted daily, and "the first day a case is missing dates its
  closing". — [`config/liens/ga.fulton.superior_pending_civil.yaml`](../../config/liens/ga.fulton.superior_pending_civil.yaml)
- Snohomish publishes a separate daily "Judgments Changed Report", which is a change feed for
  judgments. — [Snohomish FAQ](https://snohomishcountywa.gov/FAQ.aspx?QID=339)
- Sarasota's auction calendar shows status changes such as postponement and redemption
  (search-result excerpt). —
  [Sarasota Clerk](https://www.sarasotaclerk.com/e-services/online-property-auctions/tax-deed-services/tax-deed-auctions)
- RFC 9309: a cached robots.txt should not be used for more than 24 hours, so robots must be
  re-read on each daily run. — [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html)
- LSC CCDI aims to capture records "across the full lifecycle" from filing to closure. —
  [LSC CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)

### Inferences
- A practical refresh policy for date-partitioned recorder sources:
  - Each run re-queries the last N business days, with N at least the county's stated lag
    plus a margin (e.g. 10 business days where the lag is 3-5).
  - It never fetches past the published "through" date.
  - It diffs per-day counts against the previous run. A changed count is the trigger to
    re-ingest that day.
- For court sources, case status changes long after filing. Re-walk open cases on a slower
  cadence (weekly or monthly), or subscribe to judgment and disposition lists (Utah,
  Snohomish) where they exist. That is far cheaper than re-crawling every open case.
- Rolling-window lists must be harvested on schedule. Keep the raw files, because the agency
  will not.

### Gaps
- No source gave measured lag distributions (for example the share of documents indexed after
  day N) for any county. Only stated targets and typical figures were found.
- Eviction Lab's methods page (weekly tracking, recent-week revisions) returned 403 and could
  not be used.
