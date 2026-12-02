# Open-source tools for US address parsing, geocoding, and name parsing (for the equity matching engine)

Scope note. Researched 2026-12-02. Package versions, licenses, dependencies and upload dates come from the PyPI JSON API, read on that date. The GitHub REST API was blocked from this session, so star and commit counts come from GitHub web pages fetched with WebFetch, and exact last-commit dates are mostly missing (see Gaps). Items marked "[Local test]" were run by the researcher on 2026-12-02 in a throwaway uv venv (Python 3.13) with usaddress 0.5.16, usaddress-scourgify 0.7.1, probablepeople 0.5.6, python-crfsuite 0.9.12, nameparser 3.2.1, cleanco 2.3, jellyfish 1.3.0 and nicknames 1.0.1. The probe script is at /tmp/claude-0/-home-user-equity/f37f2be5-9448-52f2-9961-ecbb78a9dddb/scratchpad/probe.py, which is scratch space and may be cleared.

Project context, from reading the repo:
- The project has no-AI guard. `ci/check_no_ai.py` with `ci/blocklist.toml` states "Non-negotiable 1: no LLM calls, no embeddings, no ML models in the runtime". It blocks scikit-learn, spacy, nltk, dedupe, splink, recordlinkage, onnx and similar. It does **not** list `python-crfsuite`, `usaddress`, `probablepeople` or `postal`. Those packages would therefore pass the scanner but break the written rule, because each one runs a trained CRF model.
- Current dependencies are duckdb, pyyaml, rapidfuzz and pytz (pyproject.toml).
- Address normalization lives in `src/equity/matching/review.py`. `WORDS` is a dict of about 50 Pub 28 suffix and direction spellings plus ordinal words. The `street_norm`, `po_box` and `house_no` DuckDB macros sit beside it.
- `name_key` is the sorted-distinct word set macro in `src/equity/matching/resolve.py:401`. `suffix_key` handles JR/SR/II–V.
- Nicknames are in `src/equity/matching/nicknames.py`: a hand table that leaves out ambiguous nicknames such as CHRIS, PAT and SAM.
- Joint, trust, estate and DBA splitting plus tenancy tags are in `src/equity/matching/names.py`, all rules-based.
- Org classification is in `src/equity/matching/orgs.py`: entity-form markers, and it "never guesses that a name is a person".
- The Census batch geocoder client is `src/equity/geocode.py` (10,000 per request), and `src/equity/matching/review_geo.py` labels same_segment, same_zip and multi_unit pairs using TIGER line id and side.

## Q1. Address parsing and standardization: what each tool does, license, activity, determinism, ML vs rules

### Takeaway
The only offline, rules-based options that fit the no-ML rule are data tables, not parsers:
- USPS Pub 28 Appendix C1 and C2, either directly or through the MIT-licensed `scourgify.address_constants` (548 suffix variants against the project's ~50 `WORDS`)
- the PostGIS PAGC address_standardizer (lex/gaz/rules tables)
- the Census geocoder, already used, as an external deterministic-per-benchmark standardizer

usaddress, probablepeople and libpostal are all CRF models. Their output is fixed for a fixed model file: the researcher verified identical output hashes across runs. But they are machine-learned and conflict with "no ML models in the runtime". scourgify cannot be installed without pulling in usaddress and its CRF.

### Cited Findings
**usaddress (DataMade)**
- MIT; version 0.5.16 uploaded 2025-08-07; requires Python >=3.9; depends on `python-crfsuite>=0.7` and `probableparsing`. — [PyPI usaddress](https://pypi.org/project/usaddress/)
- About 1.6k stars, 310 forks, 463 commits. The README says it uses "parserator … python-crfsuite's implementation of conditional random fields" and "cannot identify address components with perfect accuracy". It gives no accuracy figures. — [GitHub datamade/usaddress](https://github.com/datamade/usaddress)
- 27 labels based on the US Thoroughfare, Landmark, and Postal Address Data Standard (FGDC), including AddressNumber, StreetNamePreDirectional, StreetNamePostType, OccupancyType/Identifier, USPSBoxType/ID, PlaceName, StateName, ZipCode and others.
  - `parse()` returns per-token labels.
  - `tag()` merges them and returns an address type (Street Address / Intersection / PO Box / Ambiguous).
  - `tag()` raises `RepeatedLabelError` when one label occurs twice and cannot be merged.
  — [usaddress docs](https://usaddress.readthedocs.io/en/latest/)
- [Local test] The shipped model is `usaddress/usaddr.crfsuite` (133,768 bytes); the package is 156 KB.
  - It labelled "123 NORTH MAIN STREET APT 4B, ALBANY NY 12207", "PO BOX 12, TROY NY 12180" (type PO Box), "2-14 47TH RD LONG ISLAND CITY NY 11101" and an intersection correctly.
  - It does not standardize anything: it labels raw tokens, so NORTH and STREET stay as written.
  - Two separate interpreter runs over 1,000 parses gave an identical SHA-256.

**usaddress-scourgify (GreenBuildingRegistry)**
- Version 0.7.1 uploaded 2026-08-07, so it is still being released. The PyPI license field is empty, but the repo says MIT. Depends on `usaddress>=0.5.9` and `yaml-config`. — [PyPI usaddress-scourgify](https://pypi.org/project/usaddress-scourgify/); [GitHub](https://github.com/GreenBuildingRegistry/usaddress-scourgify)
- 248 stars, 57 commits, no GitHub releases.
- It targets USPS Pub 28 and RESO: uppercase output, directional and street-type abbreviation, units moved to line 2 with standard occupancy abbreviations, ZIP/ZIP+4 padding, and constants customizable through `address_constants.yaml`.
- It performs no validation. The usaddress base can misread multi-word city and street names (for example "1509 Via Christina, Vista, CA").
- Its `get_geocoder_normalized_addr()` calls Google and needs an API key.
— [GitHub](https://github.com/GreenBuildingRegistry/usaddress-scourgify)
- [Local test] What the tables contain:

  | Table | Entries |
  |---|---|
  | `STREET_TYPE_ABBREVIATIONS` | 548 |
  | `LONGHAND_STREET_TYPES` | 202 |
  | `OCCUPANCY_TYPE_ABBREVIATIONS` | 25 |
  | `STATE_ABBREVIATIONS` | 94 |
  | `DIRECTIONAL_REPLACEMENTS` | 8 |
  | `AMBIGUOUS_DIRECTIONALS` | 4 |

- [Local test] Behaviour on test addresses:
  - "123 NORTH MAIN STREET APT 4B" became "123 N MAIN ST" with line2 "APT 4B".
  - "PO BOX 12, TROY NY 12180" raised `UnParseableAddressError`.
  - "88TH ST AND 3RD AVE" became "88TH ST AND AVE": it **dropped "3RD"**.
  - "1 FIFTH AVENUE" stayed "1 FIFTH AVE". It does not convert numbered streets, which the project's `WORDS` and ordinal-drop step already do.

**USPS Publication 28 Appendix C1 (street suffixes)**
- About 200 primary suffix names. Each maps "commonly used" variants to one standard, for example AVENUE ← AV, AVEN, AVENU, AVN, AVNUE → AVE, and CENTER ← CEN, CENT, CENTR, CENTRE, CNTER, CNTR → CTR. — [USPS Pub 28 App. C1](https://pe.usps.com/text/pub28/28apc_002.htm)

**libpostal / pypostal (openvenues)**
- libpostal is MIT, with about 4.9k stars and 5,501 commits.
  - The parser is a CRF. The language classifier is multinomial logistic regression (FTRL-Proximal).
  - Reported accuracy is "99.45% correct full parses" on held-out data.
  - Model data is fetched from S3 at build: about 1.8 GB for the default model, about 2.2 GB for the alternative Senzing model, which reports 4.3% better parsing on Senzing's 12,950-address test set.
  - Normalization can return multiple expansions per input.
  - The design target is under 1 GB RAM per process; the parser runs 10–30k addresses/s single-threaded.
  — [GitHub openvenues/libpostal](https://github.com/openvenues/libpostal)
- The latest GitHub release is v1.1 "Walla Walla" (09 May; the page does not show the year). v1.0.0 introduced the CRF, which replaced an averaged perceptron. — [libpostal releases](https://github.com/openvenues/libpostal/releases)
- The Python binding `postal` is version 1.1.11, uploaded 2025-10-29, MIT, and ships **sdist only**. It needs the libpostal C library and its data installed separately. — [PyPI postal](https://pypi.org/project/postal/)
- Pelias runs libpostal as a service at 3 GB RAM and about 4 GB disk per instance, at 8,000+ RPS per core. — [Pelias full-planet considerations](https://github.com/pelias/documentation/blob/master/full_planet_considerations.md)

**pyusps**
- Version 0.0.7, last upload 2018-01-23, MIT, depends on lxml. It is a client for the USPS address API, so it is online. — [PyPI pyusps](https://pypi.org/project/pyusps/)

**postal-address (Scaleway)**
- Version 22.4.22.1, last upload 2022-04-22. License field "BSD-2", but the classifiers list both "BSD License" and "Other/Proprietary License". Depends on pycountry pinned ==22.3.5, Faker and boltons. It is an international postal-address object model, not a US parser. — [PyPI postal-address](https://pypi.org/project/postal-address/)

**smartystreets-python-sdk**
- Version 8.3.0, uploaded 2026-10-30, Apache-2.0. Depends on requests. It is only a client for Smarty's paid hosted service. — [PyPI smartystreets-python-sdk](https://pypi.org/project/smartystreets-python-sdk/)

**PostGIS address_standardizer and tiger geocoder**
- The address_standardizer is described as a "rules based standardizer (pagc_normalize_address)". The tiger geocoder ships editable `tiger.pagc_rules`, `tiger.pagc_gaz` and `tiger.pagc_lex` tables. `CREATE EXTENSION address_standardizer` can replace `Normalize_Address`. — [PostGIS install docs](https://postgis.net/docs/manual-3.5/postgis_installation.html)

**Census geocoder as a standardizer**
- It returns `addressComponents`: preDirection, preType, streetName, suffixType, suffixDirection, pre- and suffixQualifier, from- and toAddress, ZIP, city and state. It also returns tigerLine id and side and a matchedAddress.
- Benchmarks are "benchmarked twice yearly" (for example Public_AR_Current).
- The documentation does not describe fuzzy matching, scoring or tie-breaking.
— [Census Geocoding Services API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)

### Inferences
- **Determinism of CRF tools.**
  - CRF decoding (Viterbi in python-crfsuite) is a pure function of the input tokens and the shipped `.crfsuite` file, so output is fixed for a pinned package version. The local hash test is consistent with this.
  - Output changes whenever a release ships a retrained model, so any use would need exact pins, which `uv.lock` already enforces, plus a golden-output test.
  - The model is still learned weights, not reviewable rules. That is exactly what "no ML models in the runtime" excludes.
  - Recommendation: do not add usaddress, probablepeople, libpostal or scourgify as runtime dependencies. Also consider adding `python-crfsuite`, `usaddress`, `probablepeople`, `postal`, `deepparse` and `usaddress-scourgify` to `ci/blocklist.toml` so the rule is enforced rather than implied. `deepparse` 1.0.0 (2026-11-02) depends on torch and transformers, which the blocklist already catches through its dependencies. — [PyPI deepparse](https://pypi.org/project/deepparse/)
- **Best concrete improvement to `review.py WORDS`.**
  - Grow `WORDS` from the 548-entry Pub 28 C1 variant table, and add C2 secondary unit designators and state names. Source the table either directly from USPS or by vendoring scourgify's `address_constants.py` dicts as data, which is MIT so attribution must be kept.
  - This stays a plain lookup inside the existing `street_norm` macro.
  - Watch out for C1 variants that are also real street names or words, such as "STR" or "CT". The project already handles SAINT→ST collisions by position, and should do the same here.
- The PostGIS PAGC rules would be a second deterministic standardizer, but only inside Postgres. That means a new runtime service beside DuckDB.

### Gaps
- Exact last-commit dates for usaddress, probablepeople, libpostal and scourgify: the GitHub API was blocked and the web pages did not show dates.
- The year of libpostal v1.1: the page shows "09 May" only (likely 2018, unconfirmed).
- No independent accuracy benchmark of usaddress or scourgify on US addresses was found.
- Whether the USPS Web Tools API that pyusps wraps is still live: not checked.
- The Pub 28 revision date: not shown on the page fetched.

## Q2. Offline geocoding at scale (10M+ addresses): Census batch, PostGIS TIGER, DeGAUSS, Nominatim, Pelias, Photon, OpenAddresses and NAD with DuckDB

### Takeaway
For a deterministic pipeline the realistic options are:
- (a) Keep the Census batch geocoder, which caps at 10,000 records per file, so 10M addresses is about 1,000 requests.
- (b) Self-host TIGER range geocoding (PostGIS tiger geocoder or DeGAUSS). Both are rules plus fuzzy text matching, use no learned model, and are reproducible for a fixed TIGER vintage.
- (c) Join directly against address-point files (NAD or OpenAddresses) in DuckDB.

Pelias and Nominatim/Photon are heavy services: hundreds of GB of disk and 64–128 GB RAM for a full planet. Pelias embeds the libpostal CRF. A 2026 benchmark found open-source geocoders trail commercial ones by up to 49 points of recall on messy addresses.

### Cited Findings
**Census batch geocoder**
- "There is currently an upper limit of 10,000 records per batch file."
- Input is ID, street, city, state, ZIP.
- Batch geography lookup returns only state, county, tract and block.
- Coverage is the US, Puerto Rico and the Island Areas.
- Coordinates are "calculated along an address range".
- No rate limit is documented.
— [Census Geocoding Services API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)

**censusgeocode (Python client)**
- Version 0.5.3, uploaded 2026-02-08, **GPL-3.0**. Depends on requests and requests-toolbelt. — [PyPI censusgeocode](https://pypi.org/project/censusgeocode/)

**PostGIS tiger geocoder**
- `Loader_Generate_Script` loads per-state TIGER tables. The nation load covers 3,235 counties, 56 states and 33,933 ZCTA5s.
- The ZCTA5 load "takes quite a bit of disk space" and takes 20–60 minutes.
- The docs give no GB figures.
— [PostGIS install docs](https://postgis.net/docs/manual-3.5/postgis_installation.html)

**DeGAUSS geocoder**
- "Offline street-range address geocoding using Census TIGER/Line files", built on **2021** TIGER/Line address ranges. The database is hosted on Harvard Dataverse and run through Docker.
- Outputs:
  - `precision`: range / street / intersection / zip / city
  - `score`: a 0–1 text match
  - `geocode_result`: geocoded / imprecise_geocode / po_box / non_address_text
- lat/lon are blank below score 0.5 by default. Fuzzy matching tolerates misspellings.
- The image is "in maintenance mode"; development has moved to the `addr` and `geomarker` packages.
— [DeGAUSS geocoder](https://degauss.org/geocoder/)

**Nominatim**
- Version 5.3.3 docs.
- A full planet needs "128GB of RAM or more … strongly recommended" and "at least 1TB" of disk, and takes about 2.5 days to import on NVMe (4–5 days on SSD). — [Nominatim installation](https://nominatim.org/release-docs/latest/admin/Installation/)
- US TIGER house numbers can be added from `tiger-nominatim-preprocessed-latest.csv.tar.gz`. "The entire US adds about 10GB to your database." — [Nominatim TIGER](https://nominatim.org/release-docs/latest/customize/Tiger/)

**Pelias**
- A full planet is more than 600M documents and about 450 GB in Elasticsearch, and takes about 16 hours on 36 cores.
- Per-service resources:

  | Service | RAM | Disk | Throughput |
  |---|---|---|---|
  | libpostal | 3 GB | ~4 GB | 8,000+ RPS per core |
  | PIP | ~12 GB | ~30 GB | — |
  | Interpolation | 3 GB | ~50 GB | ~200 RPS per instance |

- The example query cluster serves 250 RPS on 2× m5.2xlarge.
— [Pelias full-planet considerations](https://github.com/pelias/documentation/blob/master/full_planet_considerations.md)

**Photon (komoot)**
- Apache-2.0, about 3.2k stars, built on Nominatim/OSM data.
- A planet needs about 95 GB of disk (2026, growing about 10%/yr) and 64 GB RAM is recommended. Weekly dumps come from GraphHopper.
- It is a search-as-you-type geocoder; house-number geocoding is not described.
— [GitHub komoot/photon](https://github.com/komoot/photon)

**Accuracy evidence**
- "MESSY STREETS" (Gaere & von Wangenheim, arXiv 2609.01612, submitted 2026-06-16) tested Pelias, Photon and Nominatim against nine commercial geocoders.
  - The strongest commercial geocoders beat open-source by "up to 49 percentage points in recall".
  - Non-canonical surface form alone costs up to 25 points.
  - Once a candidate is returned, positional accuracy is broadly comparable.
  - Nominatim's conjunctive matching lets one unrecognized token zero out a query.
  — [arXiv 2609.01612](https://arxiv.org/abs/2609.01612)
- No head-to-head US study of Pelias vs Nominatim vs Census was found. — [search summary; see arXiv above](https://arxiv.org/pdf/2609.01612)

**OpenAddresses**
- Per-source licenses differ. Many require attribution and many carry share-alike. Per-source terms are in `state.txt` and the sources JSON. — [Geocode Earth data sources](https://geocode.earth/docs/reference/data_sources/)
- The project's metadata and source list are CC0. — [OSM wiki: OpenAddresses](https://wiki.openstreetmap.org/wiki/OpenAddresses)

**National Address Database (NAD, USDOT)**
- Release 19 is about 90M records. It is aggregated from state data, which is aggregated from local data. — [USDOT NAD](https://www.transportation.gov/NAD)
- data.gov entries are tagged public domain (us-pd) and dated 2026, for example a text file compiled 2026-09-30. — [data.gov NAD text file](https://catalog.data.gov/dataset/national-address-database-nad-text-file)
- USDOT's June 2025 participation map says some areas "may have data that is not in the public domain": Hawaii, Michigan, Minnesota, New Hampshire, Oregon, South Carolina and South Dakota (the map text is internally inconsistent).
- It is "not intended for use as a mailing list".
— [USDOT NAD disclaimer](https://www.transportation.gov/gis/national-address-database/national-address-database-nad-disclaimer)

### Inferences
- **10M+ through Census.** That is about 1,000 batch calls. `geocode.py` already caches by address_id and never resends, so this is a throughput question, not a design one.
  - Output is deterministic only within one benchmark (Public_AR_Current changes twice yearly). Record the benchmark name with each row so reruns are explainable.
- **Best offline deterministic upgrade.** Load NAD (public-domain states) plus OpenAddresses (only sources whose license allows internal use) as address points into DuckDB.
  - Join on the project's own normalized key: `house_no` + `street_norm` + ZIP5.
  - This gives exact rooftop or parcel-point matches with no model and no network.
  - DuckDB's spatial extension can then do point-in-parcel joins against parcel polygons where the project has them. This last point is an inference; spatial extension docs were not fetched.
- **TIGER range geocoding.** PostGIS tiger or DeGAUSS is the offline twin of the Census service, which uses the same TIGER data. Use it as a fallback when address points miss.
  - DeGAUSS's 2021 vintage and maintenance-mode status argue for PostGIS with a current TIGER year instead.
- **Pelias.** Not recommended: it embeds the libpostal CRF parser (ML), and its infrastructure is out of proportion to a batch DuckDB project.
- **Nominatim/Photon.** Deterministic search engines (rules and ranking, no learned model). But they are OSM-centric, weak on US house numbers without TIGER, and need 64–128 GB RAM for a planet. A US-only extract would be smaller; that size was not measured.

### Gaps
- No published Census batch throughput (seconds per 10k batch) or daily cap was found.
- PostGIS tiger disk size for the full US was not found.
- No current NAD state-by-state license table for 2026 was found; the June 2025 map is the latest statement.
- The OpenAddresses US share of share-alike vs attribution-only sources was not quantified.
- Pelias's US-only import size and time were not given.

## Q3. Name parsing, normalization, nickname and phonetic tools and name datasets

### Takeaway
Rules-only options that fit the project:
- nameparser 3.2.1, a full rewrite released 2026-12-01: lexicon plus policy, pure Python, LGPL-2.1-or-later
- cleanco, a business-suffix term table (MIT)
- jellyfish phonetic encoders (Soundex / Metaphone / NYSIIS / MRA; MIT, Rust core)
- carltonnorthern/nicknames, a CSV of has_nickname triples (Apache-2.0)
- Census 2010 surnames (162,253 names)

probablepeople is a CRF (ML) that treats "TR", "ET AL" and "JR" strings as corporations. "humanname" is not a PyPI package; HumanName was nameparser's old class, and 3.2.1 no longer exports it.

### Cited Findings
**nameparser (python-nameparser)**
- Version 3.2.1, uploaded **2026-12-01**. `license_expression` is **LGPL-2.1-or-later**. Requires Python >=3.11. No runtime dependencies (optional `ja` extra). — [PyPI nameparser](https://pypi.org/project/nameparser/)
- 721 stars, 2,803 commits.
- Version 3.2 adds a `Lexicon` of word readings (titles, particles, credentials) and a `Policy` for name order. Results are immutable, ambiguities are reported, and it is pure Python.
- It supports "Last, First" with comma, for example "Smith, John V., Jr., MD, PhD".
- `&` joint names and business names are not addressed.
— [GitHub derek73/python-nameparser](https://github.com/derek73/python-nameparser)
- [Local test] The 3.2.1 API is `nameparser.parse`, `Parser(policy=Policy(name_order=FAMILY_FIRST))`. There is **no `HumanName`**, so code written for 1.x breaks.
  - Default order on "SMITH JOHN A" gives given=SMITH, middle=JOHN, family=A. That is wrong for owner rolls.
  - With `FAMILY_FIRST` it gives given=JOHN, middle=A, family=SMITH, and "SMITH JOHN A JR" gives suffix JR. That is correct.
  - "SMITH, JOHN A" parses correctly with the default order.
  - "O BRIEN PATRICK J" with FAMILY_FIRST gives family=O, given=BRIEN. It mis-splits the particle.
  - "SMITH JOHN A & JANE B" gives middle "A & JANE B": it does not split joint names.

**probablepeople (DataMade)**
- Version 0.5.6, uploaded 2024-10-29, MIT. Depends on `python-crfsuite`, `probableparsing` and `doublemetaphone`. — [PyPI probablepeople](https://pypi.org/project/probablepeople/)
- 622 stars, 467 commits, 63 open issues.
- It is a CRF (python-crfsuite) with separate person and company training data and `person`, `company` and `generic` models. `tag()` returns Person, Corporation or Household.
- "It cannot identify components with perfect accuracy". No accuracy figures are published.
— [GitHub datamade/probablepeople](https://github.com/datamade/probablepeople)
- [Local test] Three `.crfsuite` model files ship with it: generic 544 KB, person 239 KB, company 251 KB. Output was identical across runs.

**cleanco**
- Version 2.3, uploaded 2024-05-15, MIT, no dependencies. — [PyPI cleanco](https://pypi.org/project/cleanco/)
- 363 stars, 165 commits. It strips organization-type terms using a term database, and `matches()` classifies the type (for example "Limited Liability Company") and candidate countries. — [GitHub psolin/cleanco](https://github.com/psolin/cleanco)
- [Local test] "ACME HOLDINGS, L.L.C." becomes "ACME HOLDINGS", and "SMITH & JONES INC" becomes "SMITH & JONES".

**jellyfish**
- Version 1.3.0, uploaded 2026-10-16, MIT classifier. Requires Python >=3.11, no dependencies. The repository moved to **Codeberg** (codeberg.org/jpt/jellyfish). — [PyPI jellyfish](https://pypi.org/project/jellyfish/)
- Provides Levenshtein, Damerau-Levenshtein, Jaro, Jaro-Winkler, Jaccard, Hamming and Match Rating comparison, plus American Soundex, Metaphone, NYSIIS and Match Rating Codex.
- **No Double Metaphone.**
- Rust by default; the Python implementations are a "remnant" slated for removal.
— [jellyfish docs](https://jpt.sh/projects/jellyfish/)
- [Local test] Encodings:

  | Name | Soundex | Metaphone | NYSIIS |
  |---|---|---|---|
  | SMITH | S530 | SM0 | SNAT |
  | SMYTHE | S530 | SM0 | SNYT |
  | CATHERINE | C365 | K0RN | CATARAN |
  | KATHRYN | K365 | K0RN | CATRYN |

  Metaphone unifies the C/K pair; Soundex does not.

**Double Metaphone**
- Available as the `doublemetaphone` package, a probablepeople dependency. — [PyPI probablepeople](https://pypi.org/project/probablepeople/)
- Alternatives: `metaphone` 0.6 (BSD, last upload 2016-08-24) — [PyPI metaphone](https://pypi.org/project/metaphone/). `abydos` 0.5.0 (GPLv3+, 2020, numpy) — [PyPI abydos](https://pypi.org/project/abydos/). `pyphonetics` 0.5.3 (MIT, 2020) — [PyPI pyphonetics](https://pypi.org/project/pyphonetics/).

**rapidfuzz** (already a project dependency)
- Version 3.14.7, uploaded 2026-12-01, MIT. — [PyPI rapidfuzz](https://pypi.org/project/rapidfuzz/)

**carltonnorthern/nicknames**
- Apache-2.0, 330 stars, "roughly 1100 canonical names". `names.csv` holds (name1, has_nickname, name2) triples.
- Built by Old Dominion University's Web Science and Digital Libraries group and mined from a genealogy page.
- The README warns the data is biased toward some name groups and that many names are old.
— [GitHub carltonnorthern/nicknames](https://github.com/carltonnorthern/nicknames)
- PyPI `nicknames` 1.0.1, uploaded 2026-03-06, Apache-2.0. — [PyPI nicknames](https://pypi.org/project/nicknames/)
- [Local test] `names.csv` is 2,692 lines.
  - `canonicals_of('chris')` returns 18 formal names, including christopher, christine, crystal and kristen.
  - `canonicals_of('bob')` returns bert, bobby and robert.
  - The table is many-to-many, unlike the project's one-to-one table that excludes ambiguous names.

**Census 2010 surnames**
- 162,253 surnames that occur 100 or more times, as Excel and CSV. Last revised 2021-10-08; no 2020 surname file is mentioned. — [Census 2010 surnames](https://www.census.gov/topics/population/genealogy/data/2010_surnames.html)

### Inferences
- **nicknames.py.** carltonnorthern/nicknames could audit or extend the project's table, but it cannot replace it. Its many-to-many mappings (CHRIS→18 names, BOB→BERT) would merge different people, which the project deliberately avoids.
  - Use it offline to propose additions to `GROUPS` where a nickname has exactly one canonical name.
  - Apache-2.0 needs attribution and the license kept if rows are vendored.
- **Phonetics.** jellyfish encoders are deterministic pure functions. Uses:
  - a blocking key, or a review-queue label beside the `one_letter` typo rule (SMITH/SMYTHE)
  - Metaphone for C/K and PH/F, NYSIIS for surnames
  - Pin the version, because a Rust port change could alter codes. No such change is documented.
  - rapidfuzz, already a dependency, covers edit distance, so jellyfish is only needed for phonetic codes.
- **orgs.py.** The cleanco term list (MIT) can seed a larger entity-form set. Use its terms as data, not its heuristics: the `basename` stripping is regex and rules-based but drops country-ambiguous terms.
- **nameparser 3.2.1.** It is rules-based, so it fits the no-ML rule. But it only helps after names.py has split joint and trust strings, and it needs `FAMILY_FIRST` for LAST FIRST rolls.
  - Its 3.2 rewrite (published one day before this research) means a new API with little field history.
  - LGPL-2.1-or-later is fine for internal, unmodified use as a library.
- **Census surnames.** Useful as a "known surname" signal to decide LAST FIRST vs FIRST LAST order in names.py, and to resolve "O BRIEN" spacing.

### Gaps
- No SSA baby-names source was fetched, so its license and size are unconfirmed here.
- No accuracy benchmark for nameparser or probablepeople on owner rolls was found.
- carltonnorthern/nicknames commit dates were not available (GitHub API blocked).
- Whether jellyfish 1.x changed any phonetic output relative to 0.x: no changelog was fetched.

## Q4. Which tools handle owner-roll formats ("SMITH JOHN A & JANE B", "JOHN A SMITH REVOCABLE TRUST", "ACME LLC C/O ...")?

### Takeaway
None of the open-source tools handles the full owner-roll grammar. The project's own rules-based `names.py` already covers more, including trusts, tenancy tags and estates, than any library tested.

probablepeople (ML) gets joint households right but classifies person-trustee strings as corporations. nameparser (rules) handles one person's LAST FIRST order with a policy setting but not joints or trusts. cleanco only strips entity suffixes.

### Cited Findings
- [Local test] probablepeople 0.5.6, `tag()` results:

  | Input | Type | Components |
  |---|---|---|
  | "SMITH JOHN A & JANE B" | Household | Surname SMITH, GivenName JOHN, MiddleInitial A, And &, SecondGivenName JANE, SecondMiddleInitial B (correct) |
  | "JOHN A & JANE B SMITH" | Household | correct |
  | "JOHN A SMITH REVOCABLE TRUST" | Corporation | CorporationName "JOHN A SMITH REVOCABLE" + CorporationNameOrganization "TRUST" (no person extracted) |
  | "ACME LLC C/O JOHN DOE" | Corporation | CorporationName ACME, LegalType LLC, PrefixOther C/O, GivenName JOHN, Surname DOE (useful) |
  | "SMITH JOHN A TR" | Corporation | wrong |
  | "DOE JANE ET AL" | Corporation | wrong |
  | "O BRIEN PATRICK J JR" | Corporation | wrong |
  | "SMITH FAMILY TRUST" | Corporation | — |

- [Local test] nameparser 3.2.1 with the default order mis-parses every LAST FIRST string. With `FAMILY_FIRST` it handles "SMITH JOHN A (JR)" but folds "& JANE B", "TR" and "C/O …" into the middle name.
- [Local test] cleanco strips LLC and INC but does not handle C/O, TR, ET AL or trusts.
- The project's `names.py` docstring already splits joint strings in both orders, extracts settlors from "… REVOCABLE TRUST", "… TR", "… TRUSTEE" and "… LIVING TRUST DTD …", and drops and records ET UX, ET VIR, ET AL, JTWROS, JT TEN, TEN COM, H/W, L/E, LIFE ESTATE and C/O. It never splits entity-form names. — local file `src/equity/matching/names.py`
- probablepeople's label set includes PrefixMarital, GivenName, Nickname, Surname, SuffixGenerational, CorporationName and CorporationLegalType. — [GitHub datamade/probablepeople](https://github.com/datamade/probablepeople)

### Inferences
- **Keep names.py as the parser.**
  - The useful borrowings are probablepeople's **labeled training XML** as a test corpus: read it as fixtures in tests, never as a model.
  - Its "Household" shape confirms the two joint orders names.py already handles.
- **probablepeople as an offline audit tool.** Run once outside the runtime to find owner strings where it says Household but names.py produced no variants. Keep it out of `uv.lock` (for example, a throwaway venv). This is the only defensible use under the no-AI rule, and should be cleared with the project owner first.

### Gaps
- No public labeled corpus of county owner-roll name strings with gold splits was found to benchmark names.py against tools.

## Q5. Where each tool would plug in, and what it would replace (fit with the no-AI guard)

### Takeaway
Ranked by value for risk:
1. Pub 28 C1/C2 tables, from USPS or vendored from scourgify constants → `review.py WORDS` / `street_norm`.
2. NAD and permissive OpenAddresses address points in DuckDB → a new offline standardizer and geocoder beside `geocode.py`.
3. jellyfish NYSIIS/Metaphone → a new phonetic review label beside `one_letter`.
4. cleanco terms → `orgs.py` and `names._business` entity forms.
5. nicknames CSV, unambiguous rows only → `nicknames.py GROUPS`.
6. Census surnames → the name-order decision in `names.py`.

Excluded as ML: usaddress, probablepeople, libpostal/pypostal, deepparse and Pelias (which embeds libpostal). Excluded as online or paid: smartystreets, pyusps.

### Cited Findings
- Licenses and versions for each tool are as cited in Q1–Q3:
  - scourgify MIT — [GitHub](https://github.com/GreenBuildingRegistry/usaddress-scourgify)
  - jellyfish MIT — [PyPI](https://pypi.org/project/jellyfish/)
  - cleanco MIT — [PyPI](https://pypi.org/project/cleanco/)
  - nicknames Apache-2.0 — [PyPI](https://pypi.org/project/nicknames/)
  - nameparser LGPL-2.1-or-later — [PyPI](https://pypi.org/project/nameparser/)
  - censusgeocode GPL-3.0 — [PyPI](https://pypi.org/project/censusgeocode/)
  - NAD us-pd with state exceptions — [data.gov](https://catalog.data.gov/dataset/national-address-database-nad-text-file)
  - OpenAddresses per-source — [Geocode Earth](https://geocode.earth/docs/reference/data_sources/)
- usaddress and probablepeople depend on `python-crfsuite`. — [PyPI usaddress](https://pypi.org/project/usaddress/); [PyPI probablepeople](https://pypi.org/project/probablepeople/)
- libpostal uses a CRF parser and a logistic-regression language classifier. — [GitHub libpostal](https://github.com/openvenues/libpostal)
- The project blocklist bans `dedupe`, `splink`, `recordlinkage` and `sklearn`, but not `python-crfsuite`, `usaddress`, `probablepeople` or `postal`. — local file `ci/blocklist.toml`

### Inferences
- **License flags for internal commercial use.**
  - censusgeocode is GPL-3.0. Internal use is fine, but distributing a combined work is not. The project's own `geocode.py` already does its job.
  - abydos is GPL-3.0+.
  - nameparser is LGPL: fine as an unmodified dependency.
  - OpenAddresses share-alike sources may impose terms on derived databases that are shared.
  - Some NAD states may not be public domain.
  - All other listed code is MIT or Apache-2.0.
- **Determinism summary.**

  | Tool | Kind | Deterministic? |
  |---|---|---|
  | Pub 28 tables, cleanco, nameparser, jellyfish, nicknames CSV, PostGIS PAGC | rules or data | Fully deterministic, reviewable |
  | Census geocoder | external service | Deterministic per benchmark vintage, but the matcher is undocumented |
  | Nominatim, Photon | search ranking, no trained model | Deterministic for a fixed index |
  | usaddress, probablepeople, libpostal | CRF | Fixed output for a pinned model file, but learned weights |
  | Pelias | embeds libpostal CRF | Inherits libpostal's ML status |
  | deepparse | neural (torch) | Already blocked through torch and transformers |
