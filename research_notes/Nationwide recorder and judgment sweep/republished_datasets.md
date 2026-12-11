# Republished, research and civic-tech datasets of US state civil money judgments (sweep of 2026-12-10)

Scope: free, downloadable datasets of state-court civil cases with judgment outcomes, amounts and party names
(debt collection, small claims, landlord-tenant money judgments, consumer debt), beyond what earlier notes settled.
Earlier notes read first: every file in `research_notes/Republished court judgment datasets/`,
`research_notes/More free judgment sources/` and `research_notes/Court judgment survey/summary.md`.

Provenance tags: **[LIVE]** = fetched or queried myself on 2026-12-10; **[SEARCH]** = web-search snippet only;
**[PRIOR]** = settled in an earlier note (cited, not re-checked unless stated). Verdict tags as the brief defines
them: **BUILDABLE**, **RESTRICTED**, **PAID**, **NOT USEFUL**. Client: an honest non-browser user agent
(`equity-records-research/1.0`), light requests only, no logins, no click-through agreements, no accounts.

## Q1. Which datasets exist, and what is their coverage, fields, format, size, terms, cadence and URL?

### Takeaway
The research and civic-tech world still publishes no free, named, amount-bearing civil-judgment dataset. Every
research source checked is aggregated, de-identified, plaintiff-only, or held behind a data-sharing agreement:
LSC, Eviction Lab, Debt Collection Lab, ProPublica, Pew, New Mexico Searchlight, MassLandlords, Georgetown CJDC,
ICPSR, Zenodo, Hugging Face and Dataverse. The one new BUILDABLE find came out of the "state court open-data"
part of the sweep. It is a county clerk's own publication: **Hamilton County, Indiana Clerk "Judgment Dockets
and Small Claims Judgments"**. These are weekly PDFs from 2015-07 to the present. Each judgment names the
debtor ("Judgment Against") and the creditor ("Judgment In Favor") and gives the case number, the amount, the
entry date and the book and page. The companion Index adds the **debtor's street address**. The same Odyssey
Index report is posted statewide for about 111 Indiana court groups at `public.courts.in.gov/JB`. That
statewide site is RESTRICTED: the Indiana Supreme Court's online-services terms bar robots, aggregation and
commercial use, and its robots.txt disallows `/*.pdf`.

### Cited Findings

#### Dataset table (checks dated 2026-12-10 unless marked [PRIOR])

| Dataset | Publisher | URL | States/counties | Years | Names? | Amounts? | Format | License/terms | Updated | Tag | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Hamilton County IN Judgment Dockets: Judgment Book + Index (Circuit, Superior 1, 2, 3; Superior D05) [LIVE] | Hamilton County Clerk | https://secure2.hamiltoncounty.in.gov/judgmentdocuments (landing: https://www.hamiltoncounty.in.gov/1053/Judgment-Dockets-and-Small-Claims-Judgme) | IN: Hamilton County | 2015-07-02 to 2026-12-05 | Yes: debtor and creditor; Index adds the debtor's street address | Yes (Judgment Book) | Weekly text-layer PDFs (GrapeCity ActiveReports); JSON folder listing | County Terms of Use: lawful use only; no robots.txt on the host | Weekly (latest file 2026-12-05) | **BUILDABLE** | About 50 judgments per weekly book (sampled). No satisfaction field. |
| Hamilton County IN Small Claim Judgments: Judgment Book + Index (Superior 4, 6, 7; earlier "4, 5 and 6") [LIVE] | Hamilton County Clerk | same app, folder "Small Claim Judgments" | IN: Hamilton County | 2016-01-01 to 2026 (folder modified 2026-12-09) | Yes, plus address in the Index | Yes | Weekly PDFs | Same | Weekly | **BUILDABLE** | Mix of CC (civil collection), SC, EV, PL cases |
| Indiana Judgment Book Index (statewide, from Odyssey) [LIVE] | Indiana Supreme Court site; county clerks' data | https://public.courts.in.gov/JB | IN: 135 court groups listed, 111 with 2026 weekly files, Marion included | Periods from "2010 Annual" to "2026 Weekly" | Yes (Index layout: debtor, address, creditor) [inferred from Hamilton's identical report] | No (Index only) | PDF via JSON API | Supreme Court Online Services Terms: no robots or "other means of extracting data", no aggregating; "not intended for commercial use"; robots.txt `Disallow: /*.pdf` | Weekly (latest 2026-12-05) | **RESTRICTED** | Bulk route is the OJA paid bulk program [PRIOR] |
| LSC Civil Court Data Initiative: Eviction Tracker downloads [LIVE] | Legal Services Corporation | https://civilcourtdata.lsc.gov/data/eviction | 30 states and territories, ~1,250 counties | Multi-year to 2026 | No (counts) | No | CSV (monthly or weekly, county or state) | "free to use ... in any way you see fit" | Data last updated 2026-10-12 | **NOT USEFUL** | Fields: fips, name, date, filings_count, percent_of_historical_average, renters, poverty |
| LSC CCDI case-level data (data-sharing agreement) [LIVE FAQ] | LSC | civilcourtdata@lsc.gov | CCDI states | — | At LSC's discretion | — | — | DSA; "LSC reserves the right to withhold personally identifiable information"; usually academics and federal agencies | — | **RESTRICTED** | DSA required |
| LSC Baseline Court Statistics [SEARCH] | LSC | https://civilcourtdata.lsc.gov/research/our-work/baseline-court-statistics | 30+ states | Annual | No (county filing counts) | No | Download with codebook | Public | — | **NOT USEFUL** | Counts only |
| Zenodo re-publications of court counts (LSC eviction filings by county; state trial-court filings by county) [LIVE] | Probative Growth (a law-firm marketing agency) | https://zenodo.org/records/23963459 ; https://zenodo.org/records/23964136 | 34 states (eviction); TX, WA, MD, IN, WI, VA, PA, OR, WV, NE, ME, CA, LA, HI (filings) | 2016-01 to 2025-09; FY2012-2025 | No | No | CSV/JSON | CC BY 4.0 | 2026-11-04 | **NOT USEFUL** | Aggregates |
| Eviction Lab national court-record database [PRIOR + SEARCH] | Princeton Eviction Lab | https://evictionlab.org/methods/ ; https://evictionlab.org/data-request | 50 states + DC | 2000-2018 | Held internally; public files are aggregates; data merges return de-identified rows | Held internally | CSV aggregates | Data request with a no-re-identification pledge | — | **RESTRICTED** (merge) / **NOT USEFUL** (public) | |
| Debt Collection Lab "Get the data" [PRIOR, LIVE 2026-11-23] | Princeton / January Advisors | https://debtcollectionlab.org/get-the-data/ | CA, CT, IN, MN, MO, ND, VA | 2009-2026 | No (one row per collector) | Collector dollar totals | CSV | No licence; citation requested | 2026 | **NOT USEFUL** | Case-level only by email request |
| ProPublica "Debt Collection Datasets" (`kiel-groeger-debt-data.zip`) [LIVE] | ProPublica Data Store (archive) | https://static.propublica.org/projects/datastore-archive/kiel-groeger-debt-data.zip | Files named NJ, MIA (Miami), NM, IN, MO counties; MO and NE garnishments | 1996-2014 | **No**: plaintiff (creditor) counts per year only | Garnishment totals per plaintiff only | 8 CSVs, 458 KB zip | Data Store terms: no stand-alone redistribution, no resale or sub-licence, cite ProPublica | Archive "not actively updated" (files dated 2016-05-04) | **NOT USEFUL** | Settles an earlier open gap |
| Pew debt-collection court research [PRIOR] | Pew Charitable Trusts | https://www.pew.org/research-and-analysis/reports/2020/05/how-debt-collectors-are-transforming-the-business-of-state-courts | Multi-state | — | No | Aggregate | Report | — | — | **NOT USEFUL** | 2025 piece uses Debt Collection Lab data |
| New Mexico Searchlight eviction database [LIVE] | New Mexico Searchlight (newsroom) | https://github.com/searchlightdata/New-Mexico-evictions-database | NM: all magistrate courts + Bernalillo Metro | 2010-01 to 2021-08-24 | **Plaintiff only**; defendants withheld | No | CSV, 190,428 rows, 21.9 MB | `data/` public domain; `output/` CC BY 4.0; code MIT | Stale (2021) | **NOT USEFUL** | Columns: caseNumber, filename, caseType, dateFiled, location, judicialOfficer, plaintiff1 |
| UChicago thesis, Orange County FL evictions 2024 [LIVE] | UChicago Knowledge | https://knowledge.uchicago.edu/records/j2dc5-jam85 | FL: Orange | 2024 | Dataset not released | — | Thesis PDF only | UChicago standard distribution licence | 2026-06 | **NOT USEFUL** | 15,039 cases scraped; only the PDF is public |
| MassLandlords eviction data [SEARCH] | MassLandlords | https://masslandlords.net/policy/eviction-data/ | MA Housing Court | Recent | **No** (names released only under court order) | Not shown | Case-level files on request plus reports | Unknown | Weekly and monthly reports | **NOT USEFUL** | Has property address and execution status |
| Georgetown Civil Justice Data Commons [SEARCH] | Georgetown Law | https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/ | Eviction and consumer-debt court data, including a "Maricopa County Arizona – Full Detail" set | — | For authorized researchers only | Yes (judgment vs claim amounts studied) | Secure platform | Closed to new access applications | — | **RESTRICTED** | |
| ICPSR Civil Justice Survey of State Courts 2005 (23862); 1992 (6587) [SEARCH] | BJS / ICPSR | https://www.icpsr.umich.edu/web/NACJD/studies/23862 | National sample of general-jurisdiction courts | 1992-2005 | Not stated | Trial awards | Restricted files | SAP application required | Stale | **RESTRICTED** / **NOT USEFUL** | Tort, contract and real-property trials only; not debt or eviction |
| NCSC Landscape of Civil Litigation in State Courts (2015) [SEARCH] | NCSC | cited in https://www.cambridge.org/core/services/aop-cambridge-core/content/view/D9C1D9EAD0E2E8ACF1DF7FDEB2BB0875/9781009255356c16_368-388.pdf/the-civil-justice-data-gap.pdf | Sample of urban counties | ~2012-13 | No public microdata found | — | Report | — | Stale | **NOT USEFUL** | |
| NYS OCA landlord-tenant extract and HDC copy [PRIOR] | NY UCS / Housing Data Coalition | https://github.com/housing-data-coalition/oca | NY statewide (no town or village courts) | Rolling 5 years | No (hashed index number) | Yes | CSV/XML | CC BY-NC-SA 4.0 (HDC) | Weekly | **NOT USEFUL** | |
| virginiacourtdata.org civil [PRIOR] | virginiacourtdata.org (individual maintainer) | https://github.com/bschoenfeld/virginia-court-data | VA GD + Circuit civil | through 2024 | Anonymized; named data by approval | Yes | CSV | Approval for named data | 2025-04 | **RESTRICTED** | |
| Maryland Case Harvester [PRIOR] | Case Harvester | https://github.com/dismantl/CaseHarvester | MD | — | Licensed; tenants withheld | — | API/CSV | Licensed access | — | **RESTRICTED** | |
| Maryland District Court Eviction Case Data `mvqb-b4hf` [PRIOR LIVE; seen again in catalog 2026-11-30] | MD Judiciary | https://opendata.maryland.gov/d/mvqb-b4hf | MD | 2023 to now | No (tenant city/state/zip) | — | Socrata | — | 2026-11-30 | **NOT USEFUL** | |
| Oregon TopEvictors2021; Cleveland eviction_data [PRIOR] | personal GitHub repos | see `github_and_data_repos.md` | OR (Multnomah); Cleveland OH | 2014-2021 | Yes | No (lien flag or costs only) | CSV | No licence (all rights reserved) | Frozen | **NOT USEFUL** | Stale, no amounts |
| January Advisors Harris County eviction data [PRIOR] | January Advisors | see `github_and_data_repos.md` | TX: Harris | 2020 to now | De-identified | — | Dashboard | — | — | **NOT USEFUL** | Harris JP already loaded |
| Austin "LEMI 2016 eviction filings by tract" `bgdw-w784` [LIVE] | City of Austin / BASTA | https://datahub.austintexas.gov/d/bgdw-w784 | TX: Austin tracts | 2016 | No | No | Socrata | — | 2026-08-03 | **NOT USEFUL** | Tract counts of default, dismissed, ruling |
| Ohio Court of Claims open data, "Cases Filed -- From CASE INDEX" `etc6-cwcf` [LIVE catalog] | Ohio Court of Claims | https://data.ohiocourtofclaims.gov/d/etc6-cwcf | OH | — | party ids | — | Socrata | — | 2026-12-10 | **NOT USEFUL** | Court of Claims hears claims against the State, so the State is the debtor |
| Hugging Face, Harvard Dataverse, Zenodo keyword sweeps [LIVE] | various | API searches (see below) | — | — | — | — | — | — | — | **NOT USEFUL** | No US case-level civil-judgment data found |
| Big Local News (Stanford) [LIVE + SEARCH] | Stanford BLN | https://purl.stanford.edu/ng393gh8007 | Collection of newsroom datasets | — | No civil-judgment dataset found | — | — | SDR use condition: content "will not be used to infringe the privacy" of individuals | — | not found | See Gaps |

#### Details behind the table

**Hamilton County, Indiana Clerk: Judgment Dockets and Small Claims Judgments [LIVE]**
- The Clerk's page says: "Hamilton County Judgment Dockets and Indexes are available starting 7/1/15", with links to the JudgmentDockets and SmallClaimJudgments apps — [Clerk page](https://www.hamiltoncounty.in.gov/1053/Judgment-Dockets-and-Small-Claims-Judgme)
- The old `SmallClaimJudgments` URL returns a "Down for Maintenance" page that points to the new "Judgment Documents" app — [old URL](https://secure2.hamiltoncounty.in.gov/SmallClaimJudgments); [new app](https://secure2.hamiltoncounty.in.gov/judgmentdocuments)
- Listing API: a Kendo FileManager that reads `POST https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/FileManagerData/Read` with form field `target=<folder path>`. It returns JSON with Name, Path, Extension, IsDirectory, Size and Modified. Files are served at `https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/<folder>/<year>/<file>.pdf` (`application/pdf`). No login, cookie or CAPTCHA was needed — [app](https://secure2.hamiltoncounty.in.gov/judgmentdocuments)
- Folders:
  - `Judgment Dockets/2015`–`2026`: 46 files in 2015 (first is 2015-07-02), 104 in 2020 and 192 in 2026. The latest file is dated 2026-12-05.
  - `Small Claim Judgments/2016`–`2026`: about 105 files per year (2016, 2021, 2026). The 2026 folder was modified 2026-12-09.
  - Each week has a "Judgment Book(...)" and an "Index (...)" for each court group: "Hamilton County Circuit, Superior 1, 2 and 3", "Hamilton County - D05", and "Superior 4, 6 and 7" (earlier "Superior 4, 5 and 6").
  - File names are hand-typed and inconsistent (for example "2026 1204 ...", "9-25-26 ...", and typos such as "25026 0220" and "2027 1127"). The parser should take dates from the PDF content, not the file name.
  - Source: [listing API](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/FileManagerData/Read)
- **Judgment Book layout** (text layer, extracted with `pdftotext -layout`):
  - Columns: "Judgment Against | Judgment In Favor | Case Number | Amount | Entered | Signed | Book | Page | RJO | Details | Amended?".
  - Details lines: "Costs?", "Interest Begins", clerk-fee lines and free text such as "plus costs" or "plus attorney fees interest and costs".
  - The 2026-12-04 Circuit/Superior 1–3 book has 13 pages and 50 judgments: case types 44 CC, 4 PL, 1 DN, 1 JP. Sampled amounts run from about $4.5k to $124k.
  - The 2026-09-25 small-claims book has 14 pages and 49 cases: 30 CC, 13 SC, 4 EV, 1 PL, 1 CT.
  - Source: [sample Judgment Book](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/Judgment%20Dockets/2026/2026%201204%20Judgment%20Book(Hamilton%20County%20Circuit,%20Superior%201,%202%20and%203).pdf); [sample small-claims book](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/Small%20Claim%20Judgments/2026/9-25-26%20Judgment%20Book(Hamilton%20County%20Superior%204,%206%20and%207).pdf)
- **Index layout:**
  - Columns: "Judgment Against | Address | Judgment In Favor | Case Number | Entered | Signed | Book | Page". The Address is the debtor's street, city and state.
  - It has no dollar amounts: 0 `$` characters in the 2026-09-25 index, against 54 case-number rows.
  - Join the Index and the Book on case number to get name + address + amount.
  - Source: [sample Index](https://secure2.hamiltoncounty.in.gov/JudgmentDocuments/documents/Small%20Claim%20Judgments/2026/9-25-26%20Index%20(Hamilton%20County%20Superior%204,%206%20and%207).pdf)
- **Terms and robots:**
  - The county Terms of Use say only that visitors "will not use the Website for any unlawful activity" and must comply with county, state and federal law. They contain no automation, copying or commercial-use bar — [Terms of Use](https://www.hamiltoncounty.in.gov/125/Terms-of-Use)
  - `secure2.hamiltoncounty.in.gov/robots.txt` returns an HTML "Page Not Found" page, so there is no robots file.
  - `www.hamiltoncounty.in.gov/robots.txt` disallows only admin, search and support paths (plus Baidu and Yandex entirely) — [robots](https://www.hamiltoncounty.in.gov/robots.txt)
- **What the docket is:** Indiana's judgment docket is a list of all judgments for the recovery of money or costs, indexed alphabetically and open to public inspection, maintained by the clerk [SEARCH] — [IOCS trial court judgment docket guide](https://www.in.gov/judiciary/iocs/files/pubs-trial-court-judgment-docket.pdf)

**Indiana statewide Judgment Book Index, public.courts.in.gov/JB [LIVE]**
- The page says: "This online index of judgments is an unofficial clerk record made available as a convenience to the public. The official judgment book and index of judgments may only be obtained from the clerk of the courts in each county/jurisdiction." — [JB](https://public.courts.in.gov/JB)
- An AngularJS app calls these endpoints:
  - `GET /jb/api/courtgroups/`: 135 groups, including Marion County Civil, the township small-claims courts and city courts.
  - `GET /jb/api/reportingperiods/`: 39 periods, from "2010 Annual" through "2026 Weekly".
  - `POST /jb/api/search/` with `{NodeSettingsID, Description}`.
  - Documents at `/jb/document/ViewDocument?GUID=`, served as an `application/pdf` attachment.
  - Source: [app](https://public.courts.in.gov/JB)
- The "2026 Weekly" period lists 1,054 files from 111 court groups. All are `Index (...).pdf` (IndexType "Weekly"), and the latest is 2026-12-05.
- Marion County Civil has annual index files for 2017–2022 (3.0–4.5 MB each). "Marion County - All" has weekly files in 2026 of up to 351 KB — [search API](https://public.courts.in.gov/jb/api/search/)
- robots.txt does not disallow `/jb` or `/JB`, but it does disallow `/*.pdf` and `/*.tif*`, plus the MyCase case, party and attorney paths — [robots.txt](https://public.courts.in.gov/robots.txt)
- **Terms:** the Indiana Supreme Court "Online Services Terms of Use" names public.courts.in.gov among "the Applications". It says: "The Applications are not intended for commercial use. If user or user's organization require access to bulk records, please visit the bulk data applications page." It also says: "When retrieving information from the Applications, user is prohibited from (1) using any software other than a web browser to search and view data; (2) using or attempting to use spiders, robots ... or any other means of extracting data; (3) aggregating, copying or duplicating any of the materials ..." — [Indiana courts Terms of Use](https://www.in.gov/courts/policies/tou/)
- The paid bulk route is the OJA bulk program under Access to Court Records Rule 5 with a user agreement: $0.01 per closed case, $0.10 per open or new case, or $88/hour one-off. Fee waivers apply only to non-commercial use [PRIOR] — [midwest.md](../Court%20judgment%20survey/midwest.md); [IOCS bulk data](https://www.in.gov/courts/iocs/statistics/bulk-data/)

**LSC CCDI [LIVE]**
- The Eviction Tracker covers "1,250 counties and municipalities in 30 states and territories". "Data last updated October 12, 2026". Downloads are `/downloads/monthly_county_data_download.csv`, `monthly_state_…`, `weekly_county_…` and `weekly_state_…` — [Eviction Tracker](https://civilcourtdata.lsc.gov/data)
- FAQ: "You are free to use the data available on this website in any way you see fit." Case-level data comes only under "data-sharing agreements under which LSC may provide you more granular information about cases, parties, and events … LSC reserves the right to withhold personally identifiable information. LSC commonly enters into these agreements with academic researcher and federal agencies." — [CCDI FAQ](https://civilcourtdata.lsc.gov/about/faq)
- `civilcourtdata.lsc.gov/robots.txt` is a 404 (no robots file).

**ProPublica Debt Collection Datasets [LIVE]**
- The Data Store is now an archive: "The information in this archive of the Data Store is not actively updated."
- The entry is listed under free datasets. It was used for the ProPublica graphic "So Sue Them" and is served as a direct zip link with no click-through — [Data Store](https://projects.propublica.org/datastore/#debt-collection-datasets)
- The zip holds 8 CSVs, all dated 2016-05-04:
  - `CHART1_NJ` (1996–2011), `CHART3_MIA` (2000–2014), `CHART4_NM` (1996–2014), `CHART5_IN` (2010–2014) and `CHART2_MO_COUNTIES` (2001–2013): suits per cleaned plaintiff per year.
  - `CHART6_MO_GARN`, `CHART6_NE_GARN` and `CHART7_MO_GARN_LONGTAIL`: dollars garnished per plaintiff or per year.
  - No defendant field anywhere.
  - Source: [zip](https://static.propublica.org/projects/datastore-archive/kiel-groeger-debt-data.zip)
- Terms: "You can't republish the raw data in its entirety or otherwise distribute the data (in whole or in part) on a stand-alone basis … You can't sub-license or resell the data to others." — [Data Store terms](https://projects.propublica.org/datastore/terms/)

**Repository sweeps [LIVE]**
- **Harvard Dataverse** (`/api/search`, type=dataset) for "eviction court records", "debt collection lawsuits", "small claims court", "default judgment" and "civil court cases judgment": only unrelated datasets came back (health records, Chinese and Swedish court studies, default-risk papers) — [Dataverse search API](https://dataverse.harvard.edu/api/search?q=eviction%20court%20records&type=dataset)
- **Zenodo** (`/api/records`, type=dataset): only aggregates.
  - Examples: LSC eviction counts and state filing counts (Probative Growth), CFPB complaint rankings, and a "U.S. Settlement, Claim & Enforcement Records" set that publishes only four aggregate CSVs.
  - Source: [Zenodo 23963459](https://zenodo.org/records/23963459); [Zenodo 23964136](https://zenodo.org/records/23964136); [Zenodo 20575702](https://zenodo.org/records/20575702)
- **Hugging Face** (`/api/datasets?search=`) for eviction, court records, debt collection, small claims and docket: annotation sets, foreign archival court records, CFPB complaint aggregates, small-claims dollar limits, and federal or foreign docket corpora. No US state civil-judgment records — [HF API](https://huggingface.co/api/datasets?search=eviction)
- **Socrata Discovery** (all domains, 15 court terms, 200 results each), keeping only datasets whose columns name a defendant, respondent, debtor, tenant, party or plaintiff: 62 datasets.
  - Every one with names plus amounts was already known: Chicago DOE `yqn4-3th2`, NYC OATH `jz4z-kudi`, NY tax and child-support warrants, NYC HPD Housing Litigations, Chicago Scofflaw.
  - The rest are criminal caseloads, archival court indexes (CT historical collections, Macoupin 2016) or tract aggregates.
  - Source: [Socrata catalog API](https://api.us.socrata.com/api/catalog/v1?q=small%20claims&only=dataset)
- **CKAN portals** (WPRDC, Boston, Milwaukee): no eviction or small-claims case data. WPRDC's Allegheny mortgage-foreclosure and conservatorship filings are already loaded (`config/liens/pa.allegheny.foreclosures.yaml`, `pa.allegheny.conservatorship_filings.yaml`) — [WPRDC](https://data.wprdc.org/dataset/allegheny-county-mortgage-foreclosure-records)
- **GitHub:** unauthenticated `api.github.com/search/repositories` worked but returned noise. `orgs/<org>/repos` was refused by this session's GitHub binding ("sessions are bound to their configured repositories").
  - New Mexico Searchlight was found through web search and read on raw.githubusercontent.com: 190,428 rows, columns as in the table, and the README says "New Mexico Searchlight did not publish the details of these defendants to protect their identity."
  - Source: [README](https://raw.githubusercontent.com/searchlightdata/New-Mexico-evictions-database/main/README.md)

**Other sources [SEARCH]**
- Georgetown CJDC "is closed for new access applications as we reorient our data storage solutions". It gives eviction and consumer-debt court data "to authorized researchers on a secure data platform". A student project used its "Maricopa County Arizona – Full Detail" dataset to compare judgment and claim amounts — [CJDC](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/); [CJDC datafest post](https://www.law.georgetown.edu/tech-institute/initiatives/georgetown-justice-lab/civil-justice-data-commons/cjdc-blog/featured-participant-of-the-cjdc-datafest-avery-tamura/)
- ICPSR CJSSC 2005 covers "general civil cases … tort, contract, and real property … disposed of by bench or jury trial". It is restricted: users "must complete an application through the Standard Application Process (SAP) Portal" — [ICPSR 23862](https://www.icpsr.umich.edu/web/NACJD/studies/23862)
- MassLandlords' data key lists a defendant field, but names "are not released except under court order". Its case-level fields include court division, dates, execution status and property address. The Trial Court's own dashboards are aggregate — [MassLandlords](https://masslandlords.net/policy/eviction-data/); [Mass. civil court dashboards](https://mass.gov/info-details/civil-court-reports-and-dashboards)
- Eviction Lab's records include defendant and plaintiff names, defendant address and monetary judgments, but its public downloads are aggregated — [Eviction Lab methods](https://evictionlab.org/methods/)
- A Stanford Law study of San Mateo County evictions got full case records only by court order, with tenant information anonymized — [Stanford Law](https://law.stanford.edu/stanford-lawyer/articles/evictions-on-the-rise-stanford-law-study-sheds-light-on-tenant-struggles-in-san-mateo-county)

#### Process notes (2026-12-10)
- **public.courts.in.gov/JB:** before reading the Indiana Supreme Court terms, I made about six light API calls (court groups, reporting periods, four searches) and one HEAD request on a document. robots.txt does not disallow those paths. No document was downloaded from that host and nothing was loaded. The terms (quoted above) bar automated extraction, so no further calls should be made there without the owner's decision.
- **biglocalnews.org:** its robots.txt allows `User-agent: *` but disallows ClaudeBot and anthropic-ai and sets `ai-train=no`. I fetched only robots.txt and one 404 page with the research user agent. Treat the host as off-limits to this agent.
- I downloaded the ProPublica zip (a free direct link with no click-through) into the scratchpad only. It is not redistributed or stored in the repository.
- I downloaded the Hamilton County PDFs into the scratchpad only. No names or addresses from them appear in these notes.

### Inferences
- The Hamilton County Book plus Index pair is the first free source outside FL, TX, IA and CT that gives debtor name, debtor address and judgment amount together. The debtor address supports the matcher's grade-A rule (same name and same address) against `in.dlgf.parcels`, which has owner and mailing addresses for all 92 counties (`docs/coverage.md`).
- Rough volume from two sampled weeks: about 50 judgments per book, with two or three books a week. That is roughly 5,000–7,000 judgments a year and on the order of 50,000+ since mid-2015. This is an estimate, not a count.
- The statewide JB Index and Hamilton's own Index are the same Odyssey report: same title, same "Index (<court group>).pdf" naming, same weekly cadence. So the statewide files very likely carry debtor addresses too. Only Hamilton publishes them on a host whose terms permit automated use.
- Other Indiana clerks may post their own copies on county hosts the way Hamilton does. Those copies would not fall under the Supreme Court's "Applications" terms. Worth a targeted search per county.
- Every research and civic project that holds named case-level data (Eviction Lab, LSC, Debt Collection Lab, CJDC, MassLandlords, NM Searchlight) deliberately withholds defendant names. This is now a stable norm, not an accident of access.

### Gaps
- **Kaggle, data.world, openICPSR:** search engines returned none of their pages for these queries, and I did not use their APIs, which need an account or token. I found no evidence of a named US civil-judgment dataset on them, but that is weak evidence of absence.
- **ICPSR study 39468** (an openICPSR curated study surfaced by search) returned a Cloudflare challenge (HTTP 403). Its subject is unknown.
- **CPAL North Texas Eviction Project** (`childpovertyactionlab/cpal-evictions`): README returns 404 on both `main` and `master` via raw.githubusercontent.com. The repo may be private or renamed, so its contents are unknown.
- **Big Local News:** no civil-judgment dataset was found in its Stanford Digital Repository collection page. The BLN platform's own catalog was not browsed, because its robots.txt bars Anthropic agents.
- **NCSC Landscape** microdata: no public release found. Whether NCSC shares it on request is unknown.
- **Hamilton County:** satisfaction and release of judgments are not shown in the PDFs; the "Amended?" column and blank lines may hold notations, which is unverified. Exact total row counts across 2015–2026 were not computed.
- **Indiana lien effect:** whether entry in the judgment docket makes the judgment a lien on the debtor's real estate in that county (IC 34-55-9-2) was not fetched this session [UNVERIFIED].
- Commercial aggregators (UniCourt, Trellis, judyrecords and similar) were out of scope and not priced.

## Q2. Are names redacted or hashed?

### Takeaway
Almost always yes for research datasets. Names are withheld or hashed in LSC public files, Eviction Lab, Debt Collection Lab, NYS OCA (hashed index number), virginiacourtdata.org, New Mexico Searchlight (plaintiff only), MassLandlords, January Advisors and the MD eviction set. ProPublica's file is creditor-level only. Named data exists only in clerk publications: Hamilton County IN (free, BUILDABLE) and the Indiana statewide JB Index (RESTRICTED by terms). It also exists in frozen, unlicensed GitHub scrapes (OR, Cleveland) [PRIOR].

### Cited Findings
- NM Searchlight's published CSV drops defendants: "New Mexico Searchlight did not publish the details of these defendants to protect their identity." [LIVE] — [README](https://raw.githubusercontent.com/searchlightdata/New-Mexico-evictions-database/main/README.md)
- ProPublica's debt file has only "Clean Plaintiff", "Plaintiff Type" and yearly counts or garnished dollars [LIVE] — [zip](https://static.propublica.org/projects/datastore-archive/kiel-groeger-debt-data.zip)
- LSC public downloads are county or state counts. Case-level data comes by agreement, and "LSC reserves the right to withhold personally identifiable information" [LIVE] — [CCDI FAQ](https://civilcourtdata.lsc.gov/about/faq)
- MassLandlords: defendant names "not released except under court order" [SEARCH] — [MassLandlords](https://masslandlords.net/policy/eviction-data/)
- NYS OCA: hashed `IndexNumberId`; parties carry role only [PRIOR] — [ny_courts_lt.md](../Republished%20court%20judgment%20datasets/ny_courts_lt.md)
- Debt Collection Lab: one row per collector; the older site CSV is de-identified to census tract [PRIOR] — [broward_franklin_dcl.md](../Republished%20court%20judgment%20datasets/broward_franklin_dcl.md)
- Hamilton County IN Judgment Book and Index carry the debtor's name ("Judgment Against"), the creditor's name ("Judgment In Favor") and, in the Index, the debtor's street address [LIVE] — [Judgment Documents app](https://secure2.hamiltoncounty.in.gov/judgmentdocuments)

### Inferences
- For this project, any "research dataset" lead should be assumed nameless until proven otherwise. The productive path for named judgments is clerk-published judgment dockets (Hamilton IN, and the FL clerks already loaded), not academic or civic republications.

### Gaps
- I could not confirm, without breaching the Indiana Supreme Court terms, that every county's statewide JB Index carries addresses. That rests on Hamilton's identical report.

## Q3. Does any of it cover states where we have no state or local civil judgments yet (we have FL, TX, IA, CT and some city administrative lists)?

### Takeaway
Yes, one: **Indiana, via Hamilton County** (BUILDABLE). It has weekly judgment books with name and amount, indexes with debtor address, history from 2015-07, and statewide owner parcels already in the repo. The statewide Indiana JB Index would cover about 111 court groups, Marion County included, but it is RESTRICTED by court terms. The only paths there are the OJA paid bulk program or an owner-approved request. Every other new-state dataset found (NM Searchlight, MassLandlords, Georgetown CJDC's Maricopa AZ set, ProPublica's NJ, NM, MO and NE aggregates) is nameless, restricted or aggregate.

### Cited Findings
- Hamilton County IN: judgment dockets and indexes from 2015-07-01, weekly to 2026-12-05 [LIVE] — [Clerk page](https://www.hamiltoncounty.in.gov/1053/Judgment-Dockets-and-Small-Claims-Judgme)
- Indiana parcel coverage already in the repo: `in.dlgf.parcels` (owners, mailing addresses and AV for all 92 counties), plus `in.statewide.parcels`, `in.marion.parcels` and others. Restrictions recorded: attribution, no commercial name and address lists, no mailing list, no resale [LIVE, repo] — `docs/coverage.md` (IN row)
- Indiana is listed only as "sale lists" in the December court survey, so the Hamilton docket is new [PRIOR] — [summary.md](../Court%20judgment%20survey/summary.md)
- Statewide JB Index: 111 court groups with 2026 weekly files; terms bar robots and commercial use [LIVE] — [JB](https://public.courts.in.gov/JB); [Terms](https://www.in.gov/courts/policies/tou/)
- Georgetown CJDC holds a Maricopa County AZ "Full Detail" set but is closed to new applicants [SEARCH] — [CJDC](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/)

### Inferences

#### Ranked list of BUILDABLE datasets
1. **Hamilton County IN Clerk, Judgment Dockets: Judgment Book + Index (Circuit, Superior 1–3, D05)** — new state (IN). Weekly from 2015-07. Gives name, amount and debtor address, joined on case number, and links to `in.dlgf.parcels`. Needs a PDF text parser (fixed ActiveReports layout) and a listing walker (one POST per folder).
2. **Hamilton County IN Clerk, Small Claim Judgments: Judgment Book + Index (Superior 4, 6, 7)** — same app and layout, from 2016. Smaller dollar amounts, many debt-buyer and collection cases (CC/SC); EV (eviction) rows should be dropped or flagged.

No other dataset in this sweep is BUILDABLE.

#### Owner decisions raised
- **Indiana statewide JB Index:** RESTRICTED. Either apply to the OJA bulk program (paid, user agreement, commercial use affects fee waiver) or ask the Indiana Supreme Court / OJA for written permission to fetch the weekly Index files by script. Do not automate `public.courts.in.gov/jb` under current terms.
- **Hamilton County:** confirm that IC 5-14-3-3(f) (commercial use of name and address lists) and the repo's existing Indiana restriction flags (`no_commercial_name_address_lists`, `no_mailing_list`) also govern the debtor addresses in the Index. Earlier notes read 3(f) as narrower [PRIOR, midwest.md].
- **Sealing and FCRA:** small-claims EV rows are eviction judgments. Keep the project's FCRA limits (recovery of debts the business holds or may buy only), and drop or quarantine eviction-only judgments if Indiana sealing rules apply [UNVERIFIED for Indiana].

### Gaps
- Whether other Indiana county clerks publish their own judgment-book PDFs on county hosts (outside public.courts.in.gov), as Hamilton does, was not checked county by county.
- No new BUILDABLE source was found for any of the other 45 states without judgments.
