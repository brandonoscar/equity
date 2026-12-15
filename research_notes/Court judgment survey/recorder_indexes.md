# Free recorder indexes for mortgages, releases, judgments, assignments and renewals

Checked 2026-12-07. This survey looked for recorder, register-of-deeds and clerk official-records indexes that are free and can be fetched automatically. Rules applied:
- no login, including free accounts and shared public credentials;
- no CAPTCHA or bot challenge;
- no fee.

Robots and terms were read for every host where they could be reached.

The survey does not repeat these sources, which are already loaded or researched:
- NYC ACRIS
- Hillsborough, Hernando and Putnam FL official records
- Cook IL recorder files, 2011-2015
- Philadelphia RTT
- CT CAMA, CO, IN, MN and other sales files
- every source covered in `Recorder data records laws by state/`, `Republished court judgment datasets/recorded_judgment_indexes.md` and `More free judgment sources/recorders_nonprofit_foia.md`

Tags:
- **BUILDABLE**: free, no login, and robots and terms allow automated fetching.
- **SEARCH-ONLY**: an interactive search that a bulk pipeline cannot reasonably build on.
- **PAID**: costs money.
- **REQUEST**: available only through a records request.
- **BLOCKED**: robots, terms, a login or a bot wall forbids or prevents automated access. The quote is given.

Names in the sample rows are replaced with `<name>`.

## Summary

| Source | State | Tag | Why |
|---|---|---|---|
| Utah County Recorder land-records pages | UT | **BUILDABLE** | One GET per day lists every recorded entry with its kind of instrument and both parties. A per-entry page adds the amount, the parcel serial and a link to the entry it releases. History back to 1979. Robots allows all. |
| Socrata federated catalog / ArcGIS Hub sweep | all | — | No current recorder index on any portal. The only hits are Cook 2011-15 (loaded) and Macoupin IL 2015, which has no party names. |
| Broward FL official-records SFTP | FL | BLOCKED (login) | A shared public username and password on `BCFTP.Broward.org:22`. The web pages return 403 (Cloudflare), and port 22 is unreachable from here. |
| Pinellas FL `publicfiles.mypinellasclerk.gov` | FL | BLOCKED (robots) | Public `OFFICIAL_RECORDS/INDEXES_DAILY/` directory, but robots.txt says `User-agent: * / Disallow: /`. |
| Pasco FL subscription downloads | FL | PAID / login | The OR index link redirects to `appdot-private-login-v2.asp`. |
| Maricopa AZ Recorder | AZ | BLOCKED | Legacy robots says `Disallow: /recdocdata/`. The new site shows a Cloudflare challenge. |
| Pima AZ Recorder | AZ | PAID + BLOCKED | Bulk costs $500/yr plus $8,000 one-time. The site shows a Cloudflare challenge. |
| Harris TX County Clerk real-property search | TX | SEARCH-ONLY (bulk PAID) | No login and robots allows it, but each search returns at most 200 rows. Bulk is sold through the clerk's data-sales desk. |
| GovOS `*.publicsearch.us` (Dallas, Bexar, Tarrant, Denton, Collin TX; Franklin OH) | TX, OH | BLOCKED | Cloudflare returns 403 to this client. robots sets `Content-Signal: ... use=reference`. |
| King WA Recorder (LandmarkWeb) | WA | BLOCKED (terms) | Terms forbid "high volume, automated, electronic processes" and "Data Mining (mass downloading)". |
| Alaska DNR Recorder's Office (statewide) | AK | BLOCKED (robots) | `Disallow: /ssd/recoff/search`. |
| Hawaii Bureau of Conveyances (statewide) | HI | BLOCKED (login) | Index search needs a free account. |
| Cook IL Clerk recordings (`crs.cookcountyclerkil.gov`) | IL | BLOCKED | Cloudflare "you have been blocked". |
| OKCountyRecords.com (most OK counties) | OK | BLOCKED | Cloudflare block. robots says `Disallow: /document/` and disallows `Claude-User` and `ClaudeBot`. |
| masslandrecords.com (MA registries) | MA | BLOCKED | Incapsula bot wall. |
| Sacramento CA and Lake CA recorder indexes | CA | BLOCKED | Cloudflare "Just a moment..." challenge. |
| Wake NC Register of Deeds (Tyler Self-Service) | NC | SEARCH-ONLY | A disclaimer must be accepted, and the site is a session-based search. |
| Shelby TN Register | TN | SEARCH-ONLY | Returned HTTP 429 ("rate limited") on the first page. |
| Franklin OH Recorder | OH | SEARCH-ONLY / REQUEST | The search is on GovOS (blocked, above). Data files are available only by public-records request (prior note). |
| Salt Lake UT, Davis UT, Weber UT | UT | PAID | A $5 data package with login (Salt Lake). REDI-Web and title records are subscriptions (Davis, Weber). |
| Lee, Palm Beach, Miami-Dade, Lake, St. Lucie FL | FL | PAID | Lee costs $2,660/yr. The others are subscriptions (prior notes, reconfirmed by search). |
| Benton WA "recording indexes", Alachua FL index books | WA, FL | not useful | Scanned historical index books, not data. |
| Fort Bend TX document server, `County_Clerk` folder | TX | not useful | Monthly foreclosure-notice PDFs, not an index. |
| Allegheny PA (WPRDC) | PA | not useful | No recorder index. Only foreclosures, tax liens and sales, already known. |

**Result:** one new BUILDABLE source, Utah County UT, which adds Utah. Everything else is search-only, paid, or behind robots rules, terms or bot walls. Free bulk recorder indexes remain rare. The Florida clerk files already loaded (Hillsborough, Hernando, Putnam) are still the best class of source.

---

## Utah County, UT: Recorder land-records pages — **BUILDABLE**

- **Daily list URL:**
  - `https://www.utahcounty.gov/LandRecords/EntryRecDate.asp?avEntryDate=MM%2FDD%2FYYYY&Submit3=+Search+`
  - Form page: `EntryRecForm.asp`, labelled "Entry Record Search - Search Recorded documents/Parties in Entry Number order".
- **Per-entry detail URL:** `https://www.utahcounty.gov/LandRecords/document.asp?aventry=<n>&avyear=<yyyy>`
- **Other pages:**
  - `RecordingsDate.asp`: the same day list, with fees, submitter and pages, but no parties.
  - `DocKoi.asp?avKoi=<code>&avEntryDate=`: search by kind of instrument. It returned no rows for `TD` on the test date.
- **Contents:**
  - Every instrument recorded by the Utah County Recorder. Population is about 700k, the second-largest county in Utah.
  - The day list gives entry number (`95169-2026`), recorded timestamp, KOI code, Party 1 (grantor) and Party 2 (grantee).
  - The detail page adds:
    - instrument date
    - **Consideration**, which carries the loan or judgment amount
    - Kind of Inst (code and description)
    - recording party and tax address
    - all grantors and grantees
    - **Serial Number(s)**, the parcel ID, e.g. `67:227:0464`
    - Tie Entry(s)
    - **Releases**, a link to the entry being released, e.g. `Type R Entry 72885 Year 2025`
    - abbreviated legal description
- **Doc types seen on 2026-12-01** (393 entries, KOI counts):

  | Code | Count | Description |
  |---|---|---|
  | WD | 73 | warranty deed |
  | D TR | 66 | deed of trust |
  | NL | 63 | notice of location (mining) |
  | REC | 36 | reconveyance (deed of) |
  | QCD | 17 | quitclaim deed |
  | FN ST | 14 | financing statement |
  | SUB TEE | 13 | substitution of trustee |
  | J LN | 9 | judgment lien notice |
  | TR D | 9 | trust deed |
  | RSUBTEE | 8 | trustee substitution and deed of reconveyance |
  | AS | 6 | deed of trust / trust deed assignment |
  | J DEF | 5 | judgment by default |
  | ASSIGN | 4 | assignment |
  | RELFTLN | 4 | release of federal tax lien |
  | R LN | 4 | lien release |
  | N FT LN | 3 | notice of federal tax lien |
  | N LN | 3 | lien notice |
  | MTGE | 1 | mortgage |
  | MOD AGR | 6 | modification agreement |

  Coverage by kind:
  - **mortgage**: D TR, TR D, MTGE
  - **release / satisfaction**: REC, RSUBTEE, R LN, RELFTLN
  - **assignment**: AS, ASSIGN
  - **judgment**: J LN, J DEF
  - **renewal**: no renewal code was seen on the sample day; it needs a check of the full KOI list.
- **Sample rows** (names replaced):
  - Day list: `95169-2026 | 12/1/2026 8:34:50 AM | J LN | <name> | <creditor LLC>`
  - Judgment detail: `Consideration:$5,971.90 | J LN - JUDGMENT LIEN NOTICE | Grantor: <debtor> | Grantee: <creditor> | Serial: (none) | NO LEGAL DESCRIPTION`
  - Default judgment: `J DEF - JUDGMENT BY DEFAULT | Consideration $9,042.32`
  - Mortgage detail: `Consideration:$426,903.00 | D TR - DEED OF TRUST | Serial Number(s): 67:227:0464 | Lot 464 - <subdivision>`
  - Release detail: `REC - RECONVEYANCE (DEED OF) | Serial 66:904:0308 | Releases: Type R Entry 72885 Year 2025`
- **Row counts and date range:**
  - Daily counts: 393 (2026-12-01), 602 (2008-06-02), 128 (1988-01-04), 172 (1979-01-05).
  - The day list works back to at least 1979. Images run from 1957 (Recorder site).
  - Estimate: about 100k entries/yr now, and about 3-4M entries since 1979.
- **Access:**
  - Plain GET requests: no login, no CAPTCHA, no cookies needed.
  - HTML tables, about 250 KB per day page.
- **robots.txt** (`www.utahcounty.gov/robots.txt`):
  ```
  User-agent: *
  Disallow:
  ```
  (allows everything)
- **Terms** (`https://www.utahcounty.gov/disclaimer.html`):
  - "Anyone may view, copy or distribute information found within these web pages ... for personal or informational use without owing an obligation to the County if the documents are not modified in any respect".
  - "The County may elect to charge a fee for accessing or using information from the County's computer system, or may suspend or discontinue making the information available."
  - "All County computer systems are subject to monitoring ... The County reserves the right to use any legally appropriate measures to prevent and investigate anyone attempting to ... abuse a County website".
  - Nothing forbids automated access.
  - **Flag (not decided here):** whether "personal or informational use" covers this project's use is a legal question for the owner. The terms also note that access to public records is governed by Utah's GRAMA (Utah Code Title 63G, Chapter 2).
- **Recorder FAQ caveat:** "there may be other liens and judgments or encumbrances affecting your property that will not be found in the Recorder's records". In Utah, judgments may also be docketed in the district court.
- **How to fetch:**
  - One GET per day to `EntryRecDate.asp` for the index: about 250 requests per year, about 12k for 1979 to now.
  - For KOIs in {D TR, TR D, MTGE, REC, RSUBTEE, AS, ASSIGN, SUB TEE, J LN, J DEF, R LN, N LN, N FT LN, RELFTLN, MOD AGR}, also fetch `document.asp`. That is about 40-50% of entries, and it yields the amount, parcel serial and release link.
  - Rate-limit politely, for example 1 request per second.
- **Tag:** BUILDABLE. Utah currently has no deeds/mortgages source. Utah parcels are loaded statewide, and the serial format matches Utah County parcel IDs.

## Platform sweeps (Socrata, ArcGIS) — no new source

- **Socrata federated catalog** (`api.us.socrata.com/api/catalog/v1`, all domains):
  - Searched: "recorded documents", "mortgage", "satisfaction of mortgage", "register of deeds", "recorder", "official records", "deed of trust", "lis pendens", "grantor", "UCC", "liens", "judgment lien", "tax lien", "federal tax lien", "releases".
  - Recorder hits:
    - Cook 2011-2015 (loaded).
    - Macoupin IL 2015 (`xmyw-6p96` mortgages, 1,585 rows; `y9ed-ydgx` quitclaims, 445 rows; `ighx-ur68` foreclosures, 77 rows). Fields are only `document_s, type, recording_date, legal`. There are **no party names** and the data is stale, so it is not useful.
  - Statewide UCC/lien sets are already loaded: CO `co.sos.ucc`, OR `or.sos.ucc`, CT `ct.sots.liens`.
- **ArcGIS Hub v3 search** and layer probes:
  - Searched: "recorded documents", "mortgage recordings", "satisfaction of mortgage", "deed of trust", "recorder of deeds", "register of deeds", "grantor grantee", "recorded instruments", "release of mortgage", "abstract of judgment", "official records index".
  - Results were only lookup apps (Minnesota LandShark, Fidlar) and small layers:

    | Layer | Rows | Contents |
    |---|---|---|
    | Henderson NV `REAL_PROPERTY_RECORDS/FeatureServer/1` | 622 | instrument number, date, link; city-owned property |
    | Delaware Co OH `Recorded_Document/FeatureServer/0` | 1,255 | plats |
    | Kewaunee WI `Document_Search_Tables/FeatureServer/3` | 1,004 | links to scanned index books |
    | Sibley MN `RecordedDocParcels` | — | parcels with a `DOC_INFO` string |
    | Pro-West parcel-fabric `Records` | 4,322 | — |
- **WPRDC (CKAN):** no recorder index. Allegheny mortgage foreclosures, tax liens and sales are already known.

## Florida clerks

### Broward: official records FTP — **BLOCKED (login; unverified)**
- **URLs:**
  - `https://www.broward.org/RecordsTaxesTreasury/Records/Pages/IndexFiles-Completed.aspx`
  - Daily extract examples: `.../DailyIndexExtractFiles.aspx`
  - Both now redirect to `/RecordsTaxesTreasury` and return 403 from Cloudflare.
- **Contents** (from search snippets): pipe-delimited daily index extracts plus images. Files are kept 7 days (one page) or 10 days (another page). Index since 1978.
- **Price:** one search summary says "no charge".
- **Access:** SFTP at `BCFTP.Broward.org` port 22, with "the public username and password shown on the page".
  - That is a login, even though it is shared and public, so it fails the no-login rule. **Flag for the owner.**
  - Port 22 is not reachable from this sandbox (only HTTPS goes through the proxy), so nothing was verified.
- **robots** (`www.broward.org`): `User-agent: * / Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`. `ClaudeBot` and `anthropic-ai` are disallowed.

### Pinellas: `publicfiles.mypinellasclerk.gov` — **BLOCKED (robots)**
- **URL:** `https://publicfiles.mypinellasclerk.gov/download/OFFICIAL_RECORDS/INDEXES_DAILY/` (directory listing, last modified 12/5/2026).
- **Contents:** per a search snippet, the OR index covers "Official Record Instrument, Book and Page numbers, Types of Documents Recorded, Date of Recording, & a Name reference".
- **robots.txt:**
  ```
  User-agent: *
  Disallow: /
  ```
- Files were not downloaded. Whether the clerk would allow use is a question for the owner to raise; no request was sent.

### Pasco — **PAID / login**
- `https://www.pascoclerk.com/526/Subscription-Download-Data` lists "Official Records – Daily and weekly indexing data" and weekly "Sales Data".
- The OR link (`app.pascoclerk.com/appdot-private-subsc-download-or-data-official-records.asp`) redirects to `appdot-private-login-v2.asp` ("Subscriber Login").

### Other Florida clerks
- **PAID:**
  - Lee: "Recording Data and Images · $2,660/yr".
  - Palm Beach: EDIS FTP, subscription.
  - Miami-Dade: per-folder monthly fees.
  - Lake: $75 setup + $275/yr or $850/yr; the pages conflict.
  - St. Lucie: Data Download Center, account plus subscription.
  - Polk: its bulk subscription ($75/month per division) is for court data.
- **Search only** (seen in search; not bulk): Manatee, Sarasota, Martin, Seminole, Baker, Bay, Hardee, Nassau, Hendry, Wakulla. Seminole, Broward (Acclaim) and similar hosts have Cloudflare-managed robots.
- **Citrus:** `apps.citrusclerk.org/BulkDataExport/` is free, but it covers court cases only, not official records.

## Arizona

### Maricopa Recorder — **BLOCKED**
- **URLs:** `https://legacy.recorder.maricopa.gov/recdocdata/` (search, "Name data available: 6/1/1871 thru 12/3/2026") and `https://recorder.maricopa.gov`.
- **robots** (legacy host):
  ```
  User-agent: *
  Disallow: /recdocdata/
  ```
- The new host returns a Cloudflare "Just a moment..." challenge, even for robots.txt.

### Pima Recorder — **PAID / BLOCKED**
- The `www.recorder.pima.gov` subscription-fees page (via search) lists "$500.00 annual maintenance fee and an $8,000.00 one-time charge for historical images and data".
- The host shows a Cloudflare challenge.

## Texas

### Harris County Clerk real-property search — **SEARCH-ONLY** (bulk **PAID**)
- **URL:** `https://www.cclerk.hctx.net/Applications/WebSearch/RP.aspx`. An ASP.NET postback with fields for date from/to, grantor, grantee, instrument type, and legal description fields.
- **Access:** no login needed to search. Images and copies need an account.
- **Test** (date 12/01/2026):
  - instrument type `A/J` (abstract of judgment): exactly 200 rows
  - `D/T`: 200 rows
  - `REL`: 200 rows
  - `ASSIGN`: 0 rows
  - No pager was found, so **results are capped at 200 per search** and a full day cannot be listed.
- **Row shape:** `RP-2026-477716 | 12/01/2026 | A/J | Grantor : <name> | Grantee : <name>`.
- **robots:** `User-agent: * / Disallow: /Forms/`, so the search is allowed.
- **Page text:** "For bulk data sales or to inquire about FTP access, contact the Data Sales desk at datasales@cco.hctx.net". That makes bulk PAID. No request was sent.
- Texas Property Code §52.004 makes this the debtor/creditor index for abstracts of judgment.

### GovOS `*.tx.publicsearch.us` (Dallas, Bexar, Tarrant, Denton, Collin) and `franklin.oh.publicsearch.us` — **BLOCKED**
- **robots:**
  ```
  User-agent: *
  Content-Signal: search=yes,ai-train=no,use=reference
  Allow: /
  ```
  plus `Disallow: /` for ClaudeBot, GPTBot and others.
- The Dallas home page returns HTTP 403 from Cloudflare to this client.
- `travis.tx.publicsearch.us` did not resolve or connect.
- A probe of the site's search API was refused by this session's permission check, so it was not pursued.

## Washington

### King County Recorder (LandmarkWeb) — **BLOCKED (terms)**
- **URL:** `https://recordsearch.kingcounty.gov/LandmarkWeb/`
- **Terms** (on the disclaimer shown before search):
  - "under no circumstances will you use this information to enable high volume, automated, electronic processes that apply to the King County Recorder's Office or its computer systems. You agree not to use high-volume, automated, electronic processes to access or query the database ... You agree not to engage in Data Mining (mass downloading) of images and index information."
  - The disclaimer also says the information "has not been compiled or linked for commercial purposes."

## Alaska (statewide recorder)

### DNR Recorder's Office — **BLOCKED (robots)**
- **URL:** `https://dnr.alaska.gov/ssd/recoff/search/DateMenu`. It is a date search by district (POST plus an anti-forgery token), covering 34 districts.
- **robots** (`dnr.alaska.gov`), `User-agent: *` section:
  ```
  Disallow: /ssd/recoff/search
  Disallow: /ssd/recoff/ucc/search
  ```

## Hawaii (statewide)

### Bureau of Conveyances — **BLOCKED (login)**
- `https://boc.ehawaii.gov/LandShark`. Search snippets say access "requires a free account"; downloads cost $1/page or need a subscription. Not fetched.

## Illinois

### Cook County Clerk recordings (`crs.cookcountyclerkil.gov`) — **BLOCKED**
- Returns Cloudflare "Sorry, you have been blocked" (HTTP 403).
- robots is the Cloudflare-managed `Content-Signal: search=yes,ai-train=no,use=reference / Allow: /`.

## Oklahoma

### OKCountyRecords.com — **BLOCKED**
- The home page returns Cloudflare "Sorry, you have been blocked".
- **robots:**
  ```
  User-Agent: *
  Disallow: /document/
  Disallow: /document-download/
  Disallow: /document-raw/
  ```
  plus `User-agent: Claude-User / Disallow: /`.

## Massachusetts

### masslandrecords.com — **BLOCKED**
- robots.txt and the home page return an Incapsula "Request unsuccessful" bot wall.

## California

- **Sacramento** (`ccr.saccounty.gov` online index): Cloudflare challenge. **BLOCKED.**
- **Lake CA** (`publicapps2.lakecountyca.gov/RecordersIndex/`): Cloudflare challenge. **BLOCKED.**
- **San Diego** (`arcc-acclaim.sdcounty.ca.gov`): robots returns 403. **BLOCKED / unverified.**

## North Carolina

### Wake County Register of Deeds — **SEARCH-ONLY**
- `rodcrpi.wake.gov/booksweb/` now redirects to Tyler Self-Service at `rodrecords.wake.gov/web/user/disclaimer`.
- An "I Accept" disclaimer is required before a session-based search. robots returns 404.
- The disclaimer says: "By using this service, in any form, the user agrees to indemnify and hold harmless the County". It has no automation clause.
- Not a bulk file. The Wake **tax** office's daily parcel files are a separate source with no mortgages.

## Tennessee

### Shelby County Register — **SEARCH-ONLY**
- `register.shelby.tn.us` returned HTTP 429: "Your request for this resource has been rate limited."
- robots disallows `/searchresults.aspx` and `/store_*` (Googlebot section).
- No bulk file was found. Davidson County is a subscription ($50/month, per search).

## Ohio

- **Franklin County Recorder:** the search is on GovOS (blocked, above). Data files are available only by public-records request (prior note). **REQUEST.**
- **Lorain County Recorder:** the `loraincountyrecorder.gov/reports` page has monthly statistics only. robots allows all. Not an index.
- ORC 317.19 requires a daily register "open to the inspection of the public". Asking for it would be a records request, so none was sent. **REQUEST.**

## Utah: other counties

- **Salt Lake:** data services sell a "$5" small data package with temporary login credentials. **PAID.**
- **Davis:** "REDI-Web ... subscription-based". **PAID.**
- **Weber:** title records by subscription. **PAID.**

## Not useful (checked)

- **Benton WA "recording indexes":** a Dropbox folder of scanned old index books.
- **Alachua FL `ORindex.cfm`:** scanned index books, 1848-1971.
- **Fort Bend TX** `fbctxdocs.fortbendcountytx.gov/County_Clerk/`: monthly foreclosure-notice PDFs (SEPT2023.pdf and so on). No robots file (404).

## Hosts reachable now (for later checks)
`www.utahcounty.gov`, `www.cclerk.hctx.net`, `publicfiles.mypinellasclerk.gov` (robots forbids), `app.pascoclerk.com`, `fbctxdocs.fortbendcountytx.gov`, `dnr.alaska.gov`, `recordsearch.kingcounty.gov`, `rodrecords.wake.gov`, `data.wprdc.org`, `api.us.socrata.com`, `hub.arcgis.com`.

## BUILDABLE sources

```yaml
- state: UT
  source_id: ut.utah.recorder_index
  url: https://www.utahcounty.gov/LandRecords/EntryRecDate.asp?avEntryDate={MM}%2F{DD}%2F{YYYY}&Submit3=+Search+
  detail_url: https://www.utahcounty.gov/LandRecords/document.asp?aventry={entry}&avyear={year}
  format: HTML tables (one page per recording day; one detail page per entry)
  fields:
    day_list: [entry_number, entry_year, recorded_at, koi_code, party1_grantor, party2_grantee]
    detail: [entry_number, recorded_at, pages, instrument_date, consideration_amount, koi_code, koi_description,
             recording_party, tax_address, grantors, grantees, parcel_serials, tie_entries,
             releases_entry (type/entry/year of the released instrument), legal_description_abbrev]
  doc_types:
    mortgage: ["D TR", "TR D", "MTGE", "MOD AGR"]
    release: ["REC", "RSUBTEE", "R LN", "RELFTLN"]
    assignment: ["AS", "ASSIGN", "SUB TEE"]
    judgment: ["J LN", "J DEF"]
    lien: ["N LN", "N FT LN", "FN ST"]
    renewal: []   # none seen on the sample day; check the full KOI code list
  rows_estimate: ~100k entries/yr now (393 on 2026-12-01, 602 on 2008-06-02); ~3-4M since 1979
  date_range: 1979-01 (at least) to present, same-day
  robots: "User-agent: * / Disallow:"  (allows everything)
  terms: https://www.utahcounty.gov/disclaimer.html ("personal or informational use" wording; flagged for owner)
  how_to_fetch: >
    GET the day list for each business day (no login, no cookies, no CAPTCHA); parse rows of
    entry/recorded/KOI/party1/party2. For entries whose KOI is in the mortgage/release/assignment/
    judgment/lien sets, GET document.asp for amount ("Consideration"), parcel serial(s) and the
    "Releases" link (released entry id) to close out mortgages and judgments. ~1 req/s; backfill
    ~12k day pages plus selected detail pages; daily incremental thereafter.
  checked_on: 2026-12-07
```
