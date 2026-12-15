# Open civic and investigative projects that built ownership, landlord, lien or court-record networks (US), and what equity can borrow

Scope note: researched 2026-12-14. Code facts marked "(read in code)" come from shallow clones of the public repos read in this session (last-commit dates are the HEAD commit dates seen on 2026-12-14). No private person's name or address is recorded here; academic methods are cited by paper.

## 1. Landlord / ownership network tools: what they do and how they link owners

### Takeaway
The best open, copyable owner-linking methods are rule-based graph clustering over **owner name + owner mailing address + business-registry principal/agent address**, with curated "do not link through this" lists. Milwaukee's mke-owner-networks is fully deterministic (exact matches, connected components, stable IDs) and the closest match to equity's rules. JustFix Who Owns What is mostly rule-based but uses trigram similarity and Louvain splitting, so it is not deterministic as written. MIT's Who Owns Massachusetts and Landlord Mapper use cosine similarity and community detection. Evictorbook's code is still not public.

### Cited Findings

**JustFix "Who Owns What" (NYC) — GPL-3.0, active (last commit 2026-09-24)** — [repo](https://github.com/JustFixNYC/who-owns-what)
- Input: NYC HPD multiple-dwelling registrations and contacts. For each BBL it takes only the most recent registration (latest `registrationenddate`, then `lastregistrationdate`) and **one contact per BBL**, by role priority IndividualOwner > HeadOfficer > JointOwner > CorporateOwner, with a name sort as the final tiebreak "to ensure sorting is deterministic". Contacts need a business house number or street (length > 2) and a first or last name. — [landlords_to_standardize.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_to_standardize.sql) (read in code)
- Address normalization: NYC DCP Geosupport normalizes house number, street and ZIP. Apartment/suite goes through a hand-written regex ladder (e.g. `GRNDFL|GRFLO|GDFL… → GROUND FL`, `SUITE → STE`, `12 FLR → 12 FL`, `APT/APART n → APT n`, `BSMNT|BSMT → BSMT`), because the geocoder does not cover units. — [landlords_to_standardize.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_to_standardize.sql); [standardize.py](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/standardize.py) (read in code)
- Edge rule A, **business address**: exact house+street, same ZIP, and the same apartment *digits*, or either apartment blank. Weight = 2 + pg_trgm name similarity (0–1). — [landlords_with_connections.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_with_connections.sql) (read in code)
- Edge rule B, **name**: exact name, same ZIP, and either house+street trigram similarity > 0.9, or > 0.8 with matching apartment digits. Weight = 1 + similarity + 0.5 × apt match. The comment reads "In general we are less confident in name matches, so only match if in addition to exact name match there is also a close partial match on bizaddr." — [landlords_with_connections.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_with_connections.sql) (read in code)
- Portfolios are networkx **connected components**. Any component over **300 BBLs** is split again and again with `nx.community.louvain_communities(resolution=0.1, weight=…)` until it is under 300 or cannot split. — [graph.py](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/graph.py); [table.py](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/table.py) (read in code)
- UI pattern: in the portfolio graph JSON, any name or business address shared by more than 4 nodes becomes a "parent"/compound node, with the address taking priority. — [graph.py](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/graph.py) (read in code)
- The how-it-works page (whoownswhat.justfix.org/en/how-it-works) is JavaScript-rendered and returned no text to the fetcher; the code above is the primary source.

**nycdb (NYC housing data loader behind WOW and ANHD) — AGPL-3.0, active (last commit 2026-12-09)** — [repo](https://github.com/nycdb/nycdb)
- It ships loaders (dataset YAML definitions) for, among others: `acris` (NYC deeds, mortgages and liens), `dof_tax_lien_sale_list`, `dof_property_charges_balance`, `dos_active_corporations`, `hpd_registrations`, `oca` (housing court), `marshal_evictions`, `pluto_*` and `rentstab`. (read in code: `datasets/*.yml` list)

**ANHD Displacement Alert Project (DAP) Portal (NYC)** — [backend repo](https://github.com/ANHD-NYC-Code/anhd-council-backend)
- Django + Celery + PostgreSQL. Data comes from NYC Open Data (Socrata), OCA Housing Court files on AWS S3, and manual uploads. Active (last commit 2026-12-11). No LICENSE file at the repo root, so reuse rights are unclear. — [README](https://github.com/ANHD-NYC-Code/anhd-council-backend) (read in code)

**Milwaukee owner networks (mkepropertyownership.com)** — [repo](https://github.com/jdjohn215/mke-owner-networks); [site](https://www.mkepropertyownership.com/)
- Active (last commit 2026-12-14). **No LICENSE file**, so the code is all-rights-reserved by default: copy the method, not the code. (read in code)
- Nodes are the MPROP (assessor) owner name, the MPROP owner mailing address, and the WDFI (Wisconsin corporate registry) principal-office address. Edges: owner→mailing address (each parcel row); owner→WDFI principal address (exact owner-name = cleaned corp-name match); MPROP address→WDFI address (exact standardized match). Networks are **igraph connected components**, with no fuzzy step. — [README](https://github.com/jdjohn215/mke-owner-networks); [identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R) (read in code)
- Curated stop-lists turn a node into a per-row unique node, so it cannot chain: `useless-addresses.csv` (220 addresses), `useless-names.csv` (7), `edges-to-break.csv` (11 owner/address pairs). — [identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R) (read in code)
- **Common-name rule:** names from a repeated-names list (about 209,800 rows) that appear with more than one distinct mailing address are "not used for matching". They get a row-number suffix, and the display name gets " -- <address>" appended. — [identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R) (read in code)
- **Registered-agent rule:** an agent address is "not useful" when the agent appears in a curated list (`WDFI_notes.xlsx`) or the agent name matches `\bLAW\b|\bLAWYERS?\b|\bATTORNEY\b|TAX|\bACCOUNTING\b|\bINCORPORATING\b|\bAGENTS?\b|CORPORATE SERV`. Corp records whose principal office equals such an address are dropped, and those addresses are appended to the useless-address list. — [wdfi-standardize-addresses.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/wdfi-standardize-addresses.R) (read in code)
- **Stable IDs:** igraph component numbers churn between runs, so each network ID is replaced with the **lowest TAXKEY (parcel ID) in the network**, with a check that no two networks collide. — [identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R) (read in code)
- Other rules: owner-name lines starting with `C/O|ATTN|CARE OF` are blanked; a PO-box mailing address means "not owner occupied"; PO boxes are canonicalized (`P O BOX|POBOX|P0 BOX → PO BOX`, leading zeros dropped, `#` removed); ZIP+4 is cut to 5 digits. Addresses are standardized through Geocodio, a paid geocoder. — [fetch-mprop.R / normalize-po-box.R / README](https://github.com/jdjohn215/mke-owner-networks/tree/main/processing-scripts) (read in code)

**Who Owns Massachusetts (MIT Spatial Action) — MIT license; processing repo last commit 2026-01-20, app repo 2025-05-21** — [processing repo](https://github.com/mit-spatial-action/who-owns-mass-processing)
- Data: the MassGIS standardized assessors' parcels plus OpenCorporates bulk companies and officers, obtained under OpenCorporates' "public-benefit project" program. A full statewide run takes about 13 hours on an M1 Max. — [README](https://github.com/mit-spatial-action/who-owns-mass-processing)
- Method: heavy address standardization so addresses are network entities; **cosine similarity** on names (`COSINE_THRESH` 0.85; `INDS_THRESH` 0.95 for individuals, address-bounded); communities via igraph **fast-greedy modularity**. Cited lineage: Hangen & O'Brien (2024), Shelton & Seymour (2024), Gomory (2021), Evictorbook, Preis (2024). — [README](https://github.com/mit-spatial-action/who-owns-mass-processing)
- Its predecessor TenantPower and Immergluck et al. (2020) used the **`dedupe` ML package**, which is banned in equity. — [README](https://github.com/mit-spatial-action/who-owns-mass-processing); [Immergluck et al. 2020](https://www.tandfonline.com/doi/full/10.1080/02673037.2019.1639635)
- MIT-licensed **agent/lawyer flags** (copyable): `std_flag_agent` marks a name as agent if it matches `(^C ?T ?CORP)|( REGISTERED A)|( AGENTS?)|(CORPORAT(E|ION) SERVICE)|(INC(ORP(ORATING)?)? SERVICES)|(BUSINESS FILL?INGS)|(CORPORATION COMPANY)|(PRENTICE[-\s]?HALL CORP)|(COGENCY GLOB)`, if the officer position matches `AGENT|SIGNATORY`, or if the name matches `\b(LAW|ATTORNEY|LLP|ESQ(UIRE)?)\b`. `std_flag_lawyers` adds `( PC)|(… AND … LLP)|(ESQ(UIRE)?$)|(LAW (OFFICES?|LLC|LLP|GROUP))|(ATTORNEY)`. PO box regex: `\bP ?O( ?BO?X)?[ \-]*(?=[A-Z]?[0-9]) → "PO BOX "`. C/O, DBA and ATTN are parsed out of owner names. — [R/standardizers.R](https://github.com/mit-spatial-action/who-owns-mass-processing/blob/main/R/standardizers.R) (read in code)

**Anti-Eviction Mapping Project: Evictorbook (SF/Oakland) and SF Residential Ownership Map**
- Evictorbook combines ownership, landlord, eviction, property and corporation data for SF and Oakland. It can be searched by address, owner, neighborhood or a "corporate network bound by common shell companies or rental properties or owners". Partners are the SF Anti-Displacement Coalition and the Oakland Preservation Table. — [Local News Matters 2022](https://localnewsmatters.org/2022/10/12/evictorbook-unmasks-corporate-landlords-in-oakland-and-sf-logs-their-eviction-histories/); [AEMP](https://antievictionmap.com/blog/evictorbook)
- **Code not public.** AEMP's documentation repo (last commit 2023-08-06) says it is "a temporary repo to host the Wiki for Evictorbook, until the code in the main repo becomes open source and public". — [evictorbook-documentation](https://github.com/antievictionmappingproject/evictorbook-documentation) (read in code)
- The SF Residential Ownership Map (2025) is "built on parcel-level data", uses owner mailing location, unit count and network size, and drops rows that lack an owner mailing address. — [about page](https://sfownership.antievictionmap.com/about.html)

**Landlord Mapper (New America)**
- Built from bulk assessor owner names and addresses ("primary source") plus bulk business filings. It "links the name and address records to create a web of associations between people, companies, and mailing addresses", calls the result a "hypothesis", and draws "particularly on the Gomory method". No matching rules, code location or license are published in the article (dated 2026-11-10). — [New America](https://www.newamerica.org/insights/behind-the-curtain-of-landlord-obscurity/)

**landlord-networks (SignalForHumanity) — MIT/Apache-2.0 dual (LICENSE-MIT and LICENSE-APACHE files), Rust CLI, last commit 2026-10-02, 0 stars (new and unproven)** — [repo](https://github.com/SignalForHumanity/landlord-networks)
- Works on any county parcel CSV. It links parcels sharing a normalized mailing address or a normalized **entity** owner name and follows chains. Defaults: `--link-names entities` ("Two private individuals called 'SMITH JOHN' are **not** merged unless they share an address"); `--ignore-addresses file` for registered agents, payment services, banks and government offices; `--max-names-per-address N`; text after `C/O`, `ATTN` or `%` is split off as a care-of party, which links only with `--link-care-of` ("managed-by networks, not strict ownership"); `--drop-unit` comes with a warning not to use it on condo buildings; `--skip-owner-occupied` (mailing = site). It does **not** link through state business filings (agents, officers). — [README](https://github.com/SignalForHumanity/landlord-networks) (read in code)

**Property Praxis (Detroit, University of Michigan-Dearborn)**
- Classifies "speculators" from City of Detroit assessor owner names plus LLC owner/member names. Published criteria include owning 3+ parcels in an area where the owner has no taxable address, and an out-of-state or international address on a vacant property. Annual coded datasets from 2015 onward (CSV; 2024 GeoJSON) are on DetroitData under **CC BY-SA** (share-alike). Version 2.0 (Nov 2024) has 10 years of data. — [DetroitData](https://detroitdata.org/dataset/property-praxis-detroit); [Model D](https://www.modeldmedia.com/features/mapping-detroit-how-much-land-in-the-city-is-owned-by-land-speculators.aspx); [UM-Dearborn](https://umdearborn.edu/news/mapping-detroit-new-tool-aims-identify-property-speculation-motor-city)

**Academic and methods cautions**
- NBER WP 35258 (Kestelman, Diamond, Humphries et al., 2026) finds that aggregating by owner mailing address "both under- and over-states portfolio size in systematic ways". It proposes tracing via deeds, assessments, the Census Business Register, IRS K-1s and SEC REIT filings (the restricted data is not available to equity). — [NBER](https://www.nber.org/papers/w35258)
- HUD Cityscape notes that treating a shared address as the same owner is an assumption. — [Cityscape vol 26 no 1 ch 17](https://huduser.gov/Portal/periodicals/cityscape/vol26num1/ch17.pdf)
- Method lineage papers: [Gomory 2021, Social Forces](https://doi.org/10.1093/sf/soab063); [Hangen & O'Brien 2024](https://www.tandfonline.com/doi/full/10.1080/02673037.2024.2325508); [Shelton & Seymour 2024](https://doi.org/10.1080/24694452.2023.2278690); [Preis 2024](https://doi.org/10.1080/24694452.2023.2277810)
- Eviction Lab's "top evictors" counts filings per **parcel** and labels each parcel with the plaintiff name most often seen there; filings with no parcel match are grouped by address. This is address-keyed, not name-merged. — [Eviction Lab ETS methods](https://evictionlab.org/eviction-tracking/methods/)
- An Allentown PA top-evictor study merged plaintiff names with Levenshtein distance ≤ 3 plus manual corrections (fuzzy). — [Allentown RIDP technical appendix](https://www.allentownpa.gov/Portals/0/adam/Content/5ToD3rLQPEG-DuEP1YiAUA/Url/Appendix%202%20RIDP%20Technical%20Report.pdf)

### Inferences
- **ML/fuzzy flags.** Who Owns What's trigram thresholds are deterministic given the inputs, but Louvain without a fixed seed is not reproducible. Copy only its exact business-address rule, or pin a seed and record it. MIT Who Owns Mass (cosine plus modularity) is not ML-trained, but it is fuzzy and its threshold-based merges are not "evidenced links" in equity's sense. TenantPower and Immergluck et al. used `dedupe` and cannot be copied. The Milwaukee and SignalForHumanity methods are the only fully exact, rule-based ones found.
- Equity already caps hub degree at 50 (`HUB_MAX_DEGREE` in `/home/user/equity/src/equity/matching/graph.py`). Milwaukee and MIT show the next step: a **named** agent/law-firm stop-list and regex, kept as data with a rule ID, alongside the degree cap. The degree cap alone misses small-volume agents and law firms.
- No project links debts or liens to owner networks. All of them target landlords and tenants, so equity's debtor → parcel → lien priority layer has no open equivalent to borrow.

### Gaps
- The exact Gomory (2021) rules and Landlord Mapper's code and license were not found.
- No open "Who Owns Chicago", Philadelphia or Boston city tool with public code was confirmed in this session. Boston is covered by MIT Who Owns Mass. A Chicago "Find My Landlord" tool is mentioned in a README but could not be verified.
- "Who Owns My Neighborhood" was not found.
- Urban Institute deterministic landlord-ID papers were not reviewed.

## 2. Investigative graph projects (Aleph/OpenAleph, OpenSanctions, LittleSis, ICIJ, OpenOwnership, beneficial-ownership context)

### Takeaway
None of these carry US parcel, lien or civil-judgment data. Their value to equity is the **schema and tooling**: FollowTheMoney (MIT), rigour name/identifier normalization (MIT), and nomenklatura's rule-based `logic-v2` matcher. Their US *data* is sanctions, exclusions and enforcement lists, and much of it is NC (non-commercial) or SA (share-alike) licensed. US beneficial-ownership filings are not a source either: FinCEN exempted all US companies in March 2025.

### Cited Findings
- **OCCRP Aleph → Aleph Pro / OpenAleph.** OCCRP's own development moved to closed-source Aleph Pro (released Dec 2025, "free for non-profit journalists"). Legacy Aleph maintenance ended after Dec 2025, and the `alephdata/aleph` repo's last commit was 2025-12-19 (MIT). The Data and Research Center (DARC) runs OpenAleph, a soft fork that stays FtM-compatible and is MIT-licensed (last commit 2026-12-12). — [OCCRP announcement](https://occrp.org/en/announcement/occrp-announces-a-new-chapter-for-its-investigative-data-platform-aleph-pro); [OpenAleph blog](https://openaleph.org/blog/2025/openaleph-commits-to-the-commons/); [GIJN tutorial](https://gijn.org/stories/aleph-pro-tutorial-occrp-updated-investigative-data-platform/); repos [alephdata/aleph](https://github.com/alephdata/aleph), [openaleph/openaleph](https://github.com/openaleph/openaleph) (dates read via git)
- **FollowTheMoney** is now maintained at `opensanctions/followthemoney` (MIT, last commit 2026-12-12). The `alephdata/followthemoney` copy last moved on 2025-06-27. — [repo](https://github.com/opensanctions/followthemoney) (dates read via git)
- **OpenSanctions US datasets** in the crawler repo cover OFAC SDN and consolidated lists; BIS denied/entity lists; DDTC; FinCEN enforcement, MSB and special measures; FINRA; Fed, OCC and CFTC enforcement; HHS-OIG and **state Medicaid exclusion lists** for most states; FARA; Congress; the trade CSL; FBI, DEA and ICE wanted lists; CMS NPI; and more. **None are property, lien or court-judgment datasets.** `us_corpwatch` (SEC EX-21 subsidiaries) is `disabled: true`. — [opensanctions/datasets/us](https://github.com/opensanctions/opensanctions/tree/main/datasets/us) (read in code)
- OpenSanctions data is **CC BY-NC 4.0**. "Any use inside a for-profit business requires a data license"; exemptions exist for journalists and activists. Crawler code is MIT (last commit 2026-12-14). — [OpenSanctions FAQ: free and non-commercial use](https://www.opensanctions.org/faq/32/); [commercial FAQ](https://www.opensanctions.org/docs/commercial/faq)
- **nomenklatura matchers:** `logic-v2` is "Rule-based, explainable, multi-script name matching" (screening). `er-unstable` is "a logistic-regression matcher trained from the judgement pairs" and `regression-v1` is a legacy regression model; **both are ML and cannot be used**. — [matching.md](https://github.com/opensanctions/nomenklatura/blob/main/docs/reference/matching.md); [erun README](https://github.com/opensanctions/nomenklatura/blob/main/nomenklatura/matching/erun/README.md) (read in code)
- **rigour** (MIT, last commit 2026-12-07): "Data cleaning and validation functions" for person and company names, corporate and tax identifiers, and territories. It bundles the older `fingerprints` library (company-name legal-form normalization) and an address formatter derived from OpenCage's `worldwide.yml`. — [repo README](https://github.com/opensanctions/rigour) (read in code)
- **LittleSis:** API with no key needed (rate-limited) plus bulk data. Data is **CC BY-SA 4.0**; code (littlesis-rails) is GPL-3.0, last commit 2026-12-10. — [API](https://littlesis.org/api); [disclaimer](https://littlesis.org/disclaimer); [repo](https://github.com/public-accountability/littlesis-rails)
- **ICIJ Offshore Leaks:** bulk CSVs (one per node type plus relationships) and Neo4j dumps covering Offshore Leaks, Panama, Bahamas, Paradise and Pandora Papers. Licensed **ODbL**, with contents under CC BY-SA; cite ICIJ. — [ICIJ download page](https://offshoreleaks.icij.org/pages/database)
- **OpenOwnership register** code is AGPL-3.0, last commit 2024-10-30 (stale). — [repo](https://github.com/openownership/register) (date read via git)
- **US beneficial ownership:** a FinCEN interim final rule (published 2025-03-26) exempts "all entities created in the United States … and their beneficial owners" from BOI reporting, so there is no US domestic BOI data. — [FinCEN release](https://www.fincen.gov/news/news-releases/fincen-removes-beneficial-ownership-reporting-requirements-us-companies-and-us); [Federal Register 2025-05199](https://www.federalregister.gov/documents/2025/03/26/2025-05199/beneficial-ownership-information-reporting-requirement-revision-and-deadline-extension)
- **FinCEN Residential Real Estate rule** (non-financed transfers to entities and trusts) was postponed from 2025-12-01 to 2026-03-01. — [FinCEN](https://www.fincen.gov/news/news-releases/fincen-announces-postponement-residential-real-estate-reporting-until-march-1)

### Inferences
- FtM is already in equity (`src/equity/ftm.py`). The cheap win is to align it with the **current** FtM home (opensanctions/followthemoney) and keep the export loadable into OpenAleph for investigators.
- rigour's `fingerprints`-style legal-form canonicalization (LIMITED LIABILITY COMPANY → LLC and so on) is deterministic and MIT-licensed. It is worth vendoring or depending on after its dependency tree is checked against `ci/blocklist.toml`.
- OpenSanctions state Medicaid exclusion and enforcement lists might give debtor flags, but CC BY-NC blocks for-profit use without a paid license.
- LittleSis (CC BY-SA) and ICIJ (ODbL/CC BY-SA) are share-alike: merging them into a redistributed database would put share-alike duties on that derived data. Use them for lookups only.
- FinCEN GTO and RRE filings are Bank Secrecy Act reports. The inference (not verified here) is that they are not public.

### Gaps
- Whether the FinCEN RRE rule took effect on 2026-03-01 or was delayed again was not confirmed.
- I found no source on whether FinCEN GTO data is public. I believe it is confidential BSA data, but this is unverified.
- Transparency International (US) real-estate-secrecy outputs were not reviewed.
- Whether any OpenAleph or Aleph public collection holds US county property or court data was not verified.

## 3. Court and judgment transparency projects

### Takeaway
Free case-level **state civil (debt) court** data exists in only a few places. Princeton's Debt Collection Lab offers CSV downloads for 7 states. LSC's CCDI is huge but closed. CourtListener/RECAP is federal-only and fits bankruptcy and federal judgments, not state money judgments. Big Local News' court-scraper is stale. Pew and Texas Appleseed show that a few plaintiffs file most debt suits, so a "creditor portfolio" view (equity's `--portfolios`) can be checked against these sources.

### Cited Findings
- **Debt Collection Lab (Princeton):** CSV downloads for California (Jan 2009–Nov 2023), Connecticut (2021–Jan 2025), Indiana (2021–Dec 2024), Minnesota (2021–Jan 2026), Missouri (2021–Jan 2025), North Dakota (2021–May 2026) and Virginia (2021–Oct 2024). Arizona, Colorado, Ohio and Texas are listed without downloads. No license is stated on the page. Citation: "Debt Collection Tracker", Princeton University, 2024. — [Get the data](https://debtcollectionlab.org/get-the-data)
- The Lab's data is collected and prepared by January Advisors through scraping and court FOIA requests. — [tracker page](https://student-debt-research--debt-collection-lab.netlify.app/lawsuit-tracker/texas/harris-county/census-tract-33501); NCLC lists Lab coverage as AZ (Maricopa), CA (21 counties), CO (Denver), CT, IN, MN, MO, ND, OH (Hamilton), PA (Philadelphia), TX (5 counties) and VA. — [NCLC](https://www.nclc.org/resources/state-policy-resources-consumer-debt-collection/)
- **Pew (2025):** up to 4.7 million debt collection suits were filed in 2022. In Connecticut, 10 plaintiffs account for 80% of the debt docket. Texas is in Pew's figures only as aggregate counts. — [Pew 2025](https://www.pew.org/en/research-and-analysis/articles/2025/09/02/debt-collection-lawsuits-surge-to-pre-pandemic-highs)
- **Texas Appleseed:** 62% of Harris County debt suits (2018 to mid-2020) were filed by five plaintiffs. — [report](https://texasappleseed.org/sites/default/files/2023-05/debt-access-to-justice-and-racial-equity-final.pdf)
- **LSC Civil Court Data Initiative:** records from about 60 court websites, 1,290+ counties, 31 states and territories, and 30M+ records since 2016, covering eviction and debt. Collection uses scraping plus data-sharing agreements; public sharing terms are not stated. — [CCDI](https://civilcourtdata.lsc.gov/about); [LSC](https://lsc.gov/initiatives/civil-court-data-initiative)
- **Georgetown Civil Justice Data Commons:** eviction and consumer-debt court data for **authorized researchers** on a secure platform. — [Georgetown](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/)
- **CourtListener / RECAP (Free Law Project):** bulk files are "free of known copyright restrictions" and regenerated quarterly. RECAP is federal (PACER) only. Repos are active: courtlistener (last commit 2026-12-14) and juriscraper (2026-12-11, BSD-style license text). — [bulk data](https://courtlistener.com/help/api/bulk-data/); [RECAP coverage](https://courtlistener.com/help/coverage/recap/); [juriscraper](https://github.com/freelawproject/juriscraper) (dates read via git)
- **Big Local News court-scraper:** "downloads case information from U.S. county courts". ISC license, but the **last commit was 2022-12-13** (unmaintained). — [repo](https://github.com/biglocalnews/court-scraper) (read via git)
- **Open Justice Oklahoma `ojodb`:** an R package for OJO analysts to access their court, jail and prison database (built by scraping and bulk downloads). GPL, last commit 2026-11-10. — [repo](https://github.com/openjusticeok/ojodb) (read via git)
- **ProPublica Data Store "debt collection datasets"** requires agreeing to ProPublica's Data Terms of Use before download. — [ProPublica](https://www.propublica.org/datastore/dataset/debt-collection-datasets)

### Inferences
- Debt Collection Lab CSVs are the cheapest new **plaintiff-side** data for equity. They are useful for ranking creditors' judgment books by state (the `--portfolios` feature) and as a cross-check on equity's own judgment counts. Defendant-level reuse depends on the fields and terms in the Lab's data dictionary, which was not read.
- RECAP and CourtListener help with federal judgments, abstracts and bankruptcy flags, and are already phase-appropriate (free bulk). PACER pulls remain phase 3, per the user's memory note on judgment-sourcing phases.
- ojodb's access is presumably credentialed for OJO analysts. Oklahoma's OSCN source itself is the target, not the package. This is an inference from the README wording.

### Gaps
- The Debt Collection Lab data dictionary (which fields, whether defendant names or addresses are present) and its methodology report were not read.
- The ProPublica dataset's contents and price were not loaded (the page redirected to a JavaScript app).
- I found no maintained, open, multi-state eviction or debt court scraper on GitHub. Searches returned nothing current.
- January Advisors' own scraper code was not found public.

## 4. Tax-sale / surplus-funds open projects

### Takeaway
There is no open, parcel-level national surplus or tax-foreclosure dataset. Pacific Legal Foundation's home-equity-theft research gives state-level aggregates built partly on a proprietary AVM and FHFA index adjustment, which breaks equity's "never index-adjusted" rule. The only reusable open loader found is nycdb's NYC `dof_tax_lien_sale_list`.

### Cited Findings
- PLF's national study (Nov 2022) found at least 12 "home equity theft" states with no process to return surplus. — [PLF press release](https://pacificlegal.org/press-release/report-shows-tax-laws-in-several-states-allow-home-equity-theft/)
- The PLF appendix covers homes sold in tax foreclosure from 2014-01-01 to 2021-12-31: counts, equity lost and surplus kept. Sources are **Estated (proprietary AVM values)**, the FHFA House Price Index, Census ACS/TIGER and Geocodio. No download link and no data license are given. — [homeequitytheft.org appendix](https://homeequitytheft.org/appendix-data)
- PLF's state reports (MN, NJ, MA) were built from public-records requests. For example, NJ covered 19 large cities from 2014 to 2020. — [PLF NJ](https://pacificlegal.org/size-and-scope-of-home-equity-theft-new-jersey/); [PLF MN](https://pacificlegal.org/minnesota-home-equity-theft/)
- nycdb includes a `dof_tax_lien_sale_list` loader for NYC. — [nycdb](https://github.com/nycdb/nycdb) (read in code; AGPL-3.0)
- GitHub results for "surplus funds" are commercial lead-generation repos with no license (e.g. n8n/Firecrawl pipelines), not civic datasets. — GitHub search 2026-12-14 (no single canonical URL)

### Inferences
- For equity's tax-sale aggregator idea (the user's memory note on the tax-sale aggregator), the PLF reports are useful as a **legal-regime list** (which states keep surplus), not as data. Their index-adjusted values must not enter the lake under equity's rule.

### Gaps
- No open scraper or dataset of tax-sale calendars was found in this pass. Another research thread covers the government source map.
- Whether PLF will share its parcel-level records was not determined.

## 5. Rules worth copying (normalization, agent and address clustering, common names, PO boxes, law firms)

### Takeaway
The copyable, deterministic rule set is: exact standardized-address links; entity-only name links (never person names alone); common person names unusable across different addresses; a **named** registered-agent and law-firm stop-list plus regex (not just a degree cap); care-of parties split off as "managed-by"; unit digits compared but never dropped for condos; and stable network IDs taken from the minimum parcel ID.

### Cited Findings
- Exact address edge: same house+street, same ZIP, same unit digits or one side blank (Who Owns What business-address rule). — [landlords_with_connections.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_with_connections.sql)
- A name link needs the same ZIP plus a near-identical address (Who Owns What). — same source
- Person names are never merged without a shared address; only entity names link on name alone. — [landlord-networks README](https://github.com/SignalForHumanity/landlord-networks)
- Common names seen at more than one address are excluded from matching. — [mke identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R)
- Agent and law-firm regex lists (MIT-licensed): see section 1. — [MIT standardizers.R](https://github.com/mit-spatial-action/who-owns-mass-processing/blob/main/R/standardizers.R); Milwaukee's agent regex and curated list — [wdfi-standardize-addresses.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/wdfi-standardize-addresses.R)
- Care-of handling: Milwaukee blanks `C/O|ATTN|CARE OF` owner lines; landlord-networks splits them into a separate, opt-in managed-by link. — [fetch-mprop.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/fetch-mprop.R); [landlord-networks](https://github.com/SignalForHumanity/landlord-networks)
- PO-box canonical forms: see section 1 (both the Milwaukee and MIT regexes).
- Unit normalization ladder (FL/STE/APT/BSMT): see section 1 (Who Owns What).
- Stable network ID = min parcel ID, with a collision check. — [mke identify-owner-networks.R](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R)
- One contact per parcel registration, chosen by a fixed role priority with a deterministic tiebreak. — [WOW landlords_to_standardize.sql](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_to_standardize.sql)
- Address parsers to avoid: `usaddress` and `probablepeople` (DataMade, MIT, CRF models) and libpostal are already banned in equity's `ci/blocklist.toml` as trained statistical models. (read in `/home/user/equity/ci/blocklist.toml`)
- Caution: mailing-address aggregation is systematically biased. — [NBER w35258](https://www.nber.org/papers/w35258)

### Inferences
- These map onto equity's existing grades. Same name + same address is grade A. Same name + ZIP is B, and Who Owns What's ZIP + 0.9-similar address is roughly a "B with address evidence". "Same name, same state" stays a C lead.
- The new piece equity lacks, judging from its current code, is a **versioned stop-list file** (agents, law firms, management companies, banks, government payment centers) in `config/` with rule IDs. Rows would be added by evidence, never by judgment, which fits the objective-data rule in the user's memory note on objective data layers.

### Gaps
- No project published a measured false-link rate for its rules. Only NBER measured bias, and it used restricted federal data.

## 6. Ranking by payoff ÷ effort (for equity)

### Takeaway
Borrow methods and small lists first. Data with share-alike or non-commercial licenses goes last, and is used for lookups only.

### Cited Findings
(Each row restates findings cited in sections 1–5. Effort and payoff are my estimates.)
1. **MIT agent and lawyer regex plus Milwaukee agent regex → `config/` stop-list with rule IDs** (MIT license; Milwaukee method only, since that repo has no license). Effort: hours. Payoff: high; stops false chains through CT Corp-style agents and law firms that sit under the degree-50 cap. — [MIT standardizers.R](https://github.com/mit-spatial-action/who-owns-mass-processing/blob/main/R/standardizers.R); [mke](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/wdfi-standardize-addresses.R)
2. **Common-name guard** (a person name at ≥2 distinct addresses cannot link on name; entity names can). Effort: hours. Payoff: high for the C-grade noise from "same name, same state". — [mke](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R); [landlord-networks](https://github.com/SignalForHumanity/landlord-networks)
3. **Stable network ID = min(parcel_uid)**. Effort: under an hour. Payoff: medium; refs stay re-derivable across builds. — [mke](https://github.com/jdjohn215/mke-owner-networks/blob/main/processing-scripts/identify-owner-networks.R)
4. **Unit and PO-box normalization ladders** (WOW SQL regex is GPL, so re-implement it; the MIT regex can be copied). Effort: hours. Payoff: medium (more exact-address A links). — [WOW](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/sql/landlords_to_standardize.sql); [MIT](https://github.com/mit-spatial-action/who-owns-mass-processing/blob/main/R/standardizers.R)
5. **Care-of split as a separate "managed_by" edge type** (not ownership). Effort: hours. Payoff: medium. — [landlord-networks](https://github.com/SignalForHumanity/landlord-networks)
6. **Debt Collection Lab CSVs (7 states)** for plaintiff and creditor-portfolio checks. Effort: about a day per state. Payoff: medium-high; the license must be confirmed first. — [DCL](https://debtcollectionlab.org/get-the-data)
7. **FtM alignment with opensanctions/followthemoney plus OpenAleph import test.** Effort: a day. Payoff: medium (a shareable investigator workflow). — [FtM](https://github.com/opensanctions/followthemoney); [OpenAleph](https://github.com/openaleph/openaleph)
8. **rigour legal-form fingerprints** for business-name keys (MIT). Effort: a day, including a dependency check against the blocklist. Payoff: medium. — [rigour](https://github.com/opensanctions/rigour)
9. **nycdb loaders (ACRIS, DOF tax lien sale list, DOS corporations)** if NYC is in scope. AGPL, so use them as a reference or run them as a separate process. Effort: days. Payoff: high for NYC only. — [nycdb](https://github.com/nycdb/nycdb)
10. **CourtListener/RECAP bulk** for federal judgments and bankruptcy. Effort: days. Payoff: medium. — [bulk data](https://courtlistener.com/help/api/bulk-data/)
11. **Who Owns What UI pattern**: compound "parent" nodes for any name or address shared by more than 4 owners in the network view. Effort: hours (UI only). Payoff: low-medium. — [graph.py](https://github.com/JustFixNYC/who-owns-what/blob/master/portfoliograph/graph.py)
12. **Property Praxis Detroit coded data** (CC BY-SA). Effort: low. Payoff: low (Detroit only, and the share-alike terms). — [DetroitData](https://detroitdata.org/dataset/property-praxis-detroit)
13. Low or blocked: OpenSanctions data (CC BY-NC), LittleSis (CC BY-SA), ICIJ (ODbL/SA), LSC CCDI and Georgetown CJDC (closed), Evictorbook (no code), PLF surplus (aggregate, AVM-based), Big Local News court-scraper (stale since 2022), MIT cosine dedupe, Who Owns What Louvain (fuzzy and non-deterministic), and dedupe-based tools (banned).

### Inferences
- The top five items are all rule and config changes to equity's existing matcher and graph (`src/equity/matching/`). Together they take under a week and no new data, and each can be tested with pseudonymized fixtures in `tests/e2e`.

### Gaps
- License terms for the Debt Collection Lab data, the ANHD backend and the Milwaukee repo were not found. Ask the maintainers before reusing code.
