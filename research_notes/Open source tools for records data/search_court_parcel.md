# Open-source search, court-data and parcel/open-data tools for the equity records database

Scope note: metadata (license, stars, last push) was pulled on 2026-12-02 from the ecosyste.ms repository API (a GitHub mirror; `gh api` and github.com pages were blocked in this session) and from the PyPI JSON API. "Last push" = most recent push to any branch, a proxy for commit activity. Release dates come from ecosyste.ms release lists, which sometimes surface a maintenance-branch release ahead of the newest major (flagged where seen). Repo context: `pyproject.toml` runtime deps are only duckdb, pyyaml, rapidfuzz, pytz; `ci/blocklist.toml` (the no-AI guard, run by `ci/check_no_ai.py`) bans LLM/embedding/ML packages, including `scikit-learn`, `spacy`, `dedupe`, `splink`, `recordlinkage`, `faiss*`, `lancedb`, `qdrant-client`, `onnxruntime*`, and bans CAPTCHA/login automation (`[access]`, "no login automation against public portals"). `rapidfuzz` is declared but not imported anywhere under `src/` today (grep, 2026-12-02). No `create_fts_index`/`match_bm25`/spatial usage exists in `src/`.

ML flag legend: **[DET]** deterministic (no trained model). **[ML]** uses a trained model or embeddings; would conflict with the no-AI guard's intent even if not on the blocklist by name. **[ML-optional]** deterministic core with optional ML features that can be left off.

## Search and indexing: which engines give fast name/address search over 100M+ party rows, with fuzzy/typo tolerance, embedded, and under what license?

### Takeaway
For an embedded, deterministic stack that stays inside DuckDB/Parquet, the two best fits are DuckDB's own `fts` extension (MIT, BM25, no typo tolerance, index lives in the DuckDB file) and Tantivy via `tantivy` on PyPI (MIT, embedded, Levenshtein fuzzy queries up to distance 2, can be built from Parquet as a side index keyed on party_id). Server engines with built-in typo tolerance (Meilisearch, Typesense, Manticore, OpenSearch/Elasticsearch) add a service to run, and several carry copyleft or source-available licenses (GPL-3.0, AGPL-3.0, SSPL, BUSL-1.1); Meilisearch, Typesense, OpenSearch and Elasticsearch also ship vector/hybrid (ML) search that would need to stay switched off.

### Cited Findings
**DuckDB `fts` extension [DET]**
- License MIT; repo duckdb/duckdb-fts, last push 2026-11-25 (45 stars; it is a core extension, so adoption tracks DuckDB itself: duckdb/duckdb 43,550 stars, MIT) — [ecosyste.ms duckdb-fts](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/duckdb%2Fduckdb-fts); [ecosyste.ms duckdb](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/duckdb%2Fduckdb)
- DuckDB 2.0.0 LTS ("Cinnamon Teal") announced 2026-10-21, supported until at least October 2027; latest release v2.0.1 (2026-11-20); PyPI `duckdb` 2.0.1, requires Python >=3.11 — [DuckDB 2.0.0 announcement](https://duckdb.org/2026/10/21/announcing-duckdb-200); [PyPI duckdb](https://pypi.org/project/duckdb/)
- Index built with `PRAGMA create_fts_index(table, id, cols...)`, stored in a schema `fts_main_<table>`; queried with the `match_bm25` macro (Okapi BM25, k=1.2, b=0.75 defaults; `fields` and `conjunctive` options); Porter stemmer by default, ~25 languages or `'none'`; English stopword list (571 words) by default; `strip_accents` and `lower` on by default — [DuckDB FTS docs (2.0)](https://duckdb.org/docs/2.0/core_extensions/full_text_search.html)
- "By default, the FTS index will not update automatically when the input table changes"; an `incremental = 1` option maintains it via triggers but needs a NOT NULL / PRIMARY KEY id; otherwise rebuild — [DuckDB FTS docs (2.0)](https://duckdb.org/docs/2.0/core_extensions/full_text_search.html)
- No fuzzy/typo-tolerance feature is documented; the accent example ("Muhleisen" finds "Mühleisen") is accent stripping, not edit distance — [DuckDB FTS docs (2.0)](https://duckdb.org/docs/2.0/core_extensions/full_text_search.html)

**Tantivy / tantivy-py [DET]**
- quickwit-oss/tantivy (Rust library, Lucene-like): MIT, 16,512 stars, last push 2026-12-01; latest GitHub release 0.26.1 (2026-05-10) — [ecosyste.ms tantivy](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/quickwit-oss%2Ftantivy); [docs.rs tantivy 0.26.1](https://docs.rs/crate/tantivy/0.26.1/source/src/query/fuzzy_query.rs)
- Python bindings quickwit-oss/tantivy-py: MIT, 436 stars, last push 2026-11-30; PyPI `tantivy` 0.27.0 released 2026-10-22, requires Python >=3.11 — [ecosyste.ms tantivy-py](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/quickwit-oss%2Ftantivy-py); [PyPI tantivy](https://pypi.org/project/tantivy/)
- `FuzzyTermQuery::new(term, distance, transposition_cost_one)` matches terms within a Levenshtein distance; a `new_prefix` variant exists — [docs.rs FuzzyTermQuery](https://docs.rs/tantivy/0.16.1/tantivy/query/struct.FuzzyTermQuery.html)
- tantivy-py exposes it: `Query.fuzzy_term_query(...)` with optional prefix mode, and `Index.parse_query(..., fuzzy_fields={field: (prefix, distance, transpose_cost_one)})` — [tantivy-py source src/query.rs, src/index.rs](https://github.com/quickwit-oss/tantivy-py)

**SQLite FTS5 (via Python's built-in `sqlite3`) [DET]**
- sqlite-utils (Apache-2.0, 2,250 stars, PyPI 4.2.2 on 2026-11-29) and Datasette (Apache-2.0, 11,668 stars, PyPI 0.65.6 / GitHub 1.0a43 both 2026-11-15) are the common Python tooling around SQLite FTS — [ecosyste.ms sqlite-utils](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/simonw%2Fsqlite-utils); [ecosyste.ms datasette](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/simonw%2Fdatasette); [PyPI sqlite-utils](https://pypi.org/project/sqlite-utils/); [PyPI datasette](https://pypi.org/project/datasette/)

**Xapian [DET]**
- xapian/xapian mirror: 882 stars, last push 2026-11-25; xapian-core `COPYING` is GNU GPL version 2; ecosyste.ms reports no SPDX license detected — [ecosyste.ms xapian](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/xapian%2Fxapian); [xapian-core/COPYING](https://raw.githubusercontent.com/xapian/xapian/master/xapian-core/COPYING)
- PyPI `xapian-bindings` is 0.1.0 from 2020-05-23 (a stub/installer, not maintained bindings) — [PyPI xapian-bindings](https://pypi.org/project/xapian-bindings/)

**Sonic [DET]**
- valeriansaliou/sonic: MPL-2.0, 21,397 stars, last push 2026-11-10, release v1.10.1 (2026-09-25) — [ecosyste.ms sonic](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/valeriansaliou%2Fsonic)
- "Sonic is an identifier index, rather than a document index; when queried, it returns IDs"; it "holds a word graph for auto-completion and typo corrections" and retries alternate words when exact matches are few. Runs as a separate server (Rust) — [Sonic README](https://raw.githubusercontent.com/valeriansaliou/sonic/master/README.md)

**Meilisearch [ML-optional]**
- meilisearch/meilisearch: 60,046 stars, last push 2026-11-26, release v1.58.0 (2026-11-23). License file: `SPDX-License-Identifier: MIT AND OpenLDAP AND BUSL-1.1` — Enterprise Edition parts are under Business Source License 1.1, the rest MIT, LMDB connector (heed) adds OpenLDAP — [ecosyste.ms meilisearch](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/meilisearch%2Fmeilisearch); [Meilisearch LICENSE](https://raw.githubusercontent.com/meilisearch/meilisearch/main/LICENSE)
- Features typo tolerance out of the box plus "Hybrid search: Combine the best of both semantic & full-text search" (semantic = embeddings, ML); indexing is asynchronous — [Meilisearch README](https://raw.githubusercontent.com/meilisearch/meilisearch/main/README.md)
- Python client `meilisearch` 0.43.0 (2026-07-22), MIT — [PyPI meilisearch](https://pypi.org/project/meilisearch/)

**Typesense [ML-optional]**
- typesense/typesense: GPL-3.0, 27,186 stars, last push 2026-11-27, release v30.2 (2026-04-19); describes itself as "Open Source alternative to Algolia + Pinecone" (Pinecone = vector DB) — [ecosyste.ms typesense](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/typesense%2Ftypesense)
- "Typo Tolerance: Handles typographical errors elegantly, out-of-the-box"; README benchmark lines show indexes held in RAM ("about 900MB of RAM", "about 14GB of RAM" for its sample datasets) — [Typesense README](https://raw.githubusercontent.com/typesense/typesense/v30/README.md)
- Python client `typesense` 2.2.0 (2026-11-25), Apache-2.0 — [PyPI typesense](https://pypi.org/project/typesense/)

**OpenSearch [ML-optional]**
- opensearch-project/OpenSearch: Apache-2.0, 14,076 stars, last push 2026-11-26; most recent release object seen 2.19.7 (2026-10-20, a 2.x maintenance release) — [ecosyste.ms OpenSearch](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opensearch-project%2FOpenSearch)
- Python client `opensearch-py` 3.2.0 (2026-04-27), Apache-2.0 — [PyPI opensearch-py](https://pypi.org/project/opensearch-py/)

**Elasticsearch [ML-optional]; license history**
- Current LICENSE: default triple license "GNU Affero General Public License v3.0 only", "Server Side Public License, v 1", and "Elastic License 2.0"; x-pack code is Elastic License 2.0 only — [Elasticsearch LICENSE.txt](https://raw.githubusercontent.com/elastic/elasticsearch/main/LICENSE.txt)
- History: relicensed from Apache-2.0 to SSPL + Elastic License in 2021 (neither OSI-approved); AGPLv3 added as a third option announced 2024-08-29; client libraries remain Apache-2.0 — [Simon Willison, 2024-08-29](https://feeds.simonwillison.net/2024/Aug/29/elasticsearch-is-open-source-again/); [Business Wire](https://businesswire.com/news/home/20240829537786/en)
- elastic/elasticsearch: 78,823 stars, last push 2026-11-29; release object seen v8.19.25 (2026-11-10, 8.x maintenance); Python client `elasticsearch` 9.5.1 (2026-09-09), Apache-2.0 — [ecosyste.ms elasticsearch](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/elastic%2Felasticsearch); [PyPI elasticsearch](https://pypi.org/project/elasticsearch/)

**Quickwit [DET]**
- quickwit-oss/quickwit: Apache-2.0 (per ecosyste.ms), 11,823 stars, last push 2026-11-27, release v0.9.3 (2026-10-22); "Cloud-native OSS search engine for observability" (built on Tantivy, distributed, object-storage oriented) — [ecosyste.ms quickwit](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/quickwit-oss%2Fquickwit)

**Manticore Search [ML-optional]** and **ParadeDB [ML-optional]**
- manticoresoftware/manticoresearch: GPL-3.0, 12,107 stars, last push 2026-11-28, release 29.9.0 (2026-09-11); "full-text, vector, and hybrid search" — [ecosyste.ms manticore](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/manticoresoftware%2Fmanticoresearch)
- paradedb/paradedb (Postgres full-text via Tantivy): AGPL-3.0, 9,573 stars, last push 2026-11-29 — [ecosyste.ms paradedb](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/paradedb%2Fparadedb)

**Vector search (ML, list separately)**
- duckdb/duckdb-vss (HNSW vector index for DuckDB): MIT, 272 stars, last push 2026-11-25 — [ecosyste.ms duckdb-vss](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/duckdb%2Fduckdb-vss). `lancedb`, `faiss*`, `qdrant-client`, `chromadb`, `weaviate*`, `pinecone*` are already blocklisted — [ci/blocklist.toml](https://github.com/brandonoscar/equity/blob/main/ci/blocklist.toml)

**Deterministic fuzzy-matching libraries (complement to any index)**
- RapidFuzz: MIT, 4,227 stars, PyPI 3.14.7 (2026-12-01), already a declared dependency — [ecosyste.ms RapidFuzz](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/rapidfuzz%2FRapidFuzz); [PyPI RapidFuzz](https://pypi.org/project/RapidFuzz/)
- jellyfish (phonetic: Soundex/Metaphone/NYSIIS, edit distances): MIT, PyPI 1.3.0 (2026-10-16) — [PyPI jellyfish](https://pypi.org/project/jellyfish/)

### Inferences
- Best fit for "embedded + deterministic + DuckDB/Parquet": (1) DuckDB `fts` for token/BM25 search inside the existing DuckDB file, rebuilt per lake refresh (rebuild is natural for a batch lake; `incremental` triggers are unnecessary); (2) a Tantivy side index (one directory per build, doc = party_id + normalized name + address tokens) for typo-tolerant lookups, with hits joined back to Parquet by id. Both are MIT and add no ML. Tantivy's fuzzy distance tops out at 2 edits (per the "valid range" check in the source), which matches typical name typos.
- Typo tolerance at 100M+ rows without a server: neither DuckDB FTS nor SQLite FTS5 does edit-distance matching natively; the deterministic pattern is blocking (exact token / phonetic key via jellyfish, or trigram/prefix) followed by RapidFuzz scoring on the candidate set, which the repo's matching rules already resemble.
- Typesense keeps its index in RAM (README), so 100M+ party rows would need a large-memory server; Meilisearch and Typesense are services, not embedded, and their relicensing/edition split (BUSL-1.1 for Meilisearch EE; GPL-3.0 for Typesense server) matters only if the project redistributes or modifies them.
- AGPL-3.0/SSPL (Elasticsearch, ParadeDB) and GPL-3.0 (Typesense, Manticore) do not restrict internal commercial use, but they do impose source-sharing obligations if the project offers a modified engine over a network (AGPL/SSPL) or distributes it. Elastic License 2.0 forbids offering the software as a managed service. OpenSearch (Apache-2.0), Quickwit (Apache-2.0), Tantivy (MIT) and DuckDB (MIT) carry none of these.
- Where each plugs in: a new `src/equity/search/` builder reading the party/parcel Parquet outputs; saved searches in `src/equity/rules/queries.py` and the pending `config/searches/*.yaml` could gain a `text:` clause compiled to `match_bm25` (DuckDB) or a Tantivy query.

### Gaps
- No published benchmark found for DuckDB FTS or tantivy-py at 100M+ short name/address documents; index size and build time need a local test.
- Whether DuckDB 2.0 added any FTS changes beyond the 2.0 docs page (no fuzzy feature found).
- Tantivy's exact maximum fuzzy distance in 0.26 was not confirmed from current docs (older source shows a fixed range).
- OpenSearch 3.x and Elasticsearch 9.x latest release dates were not captured (ecosyste.ms surfaced maintenance releases); Quickwit's earlier AGPL-3.0 licensing and the date it became Apache-2.0 were not verified in this session.
- SQLite FTS5 trigram tokenizer/spellfix1 capabilities were not re-verified from sqlite.org in this session.

## Court data: what Free Law Project, PACER and other tools could add coverage or parse dockets the repo doesn't?

### Takeaway
The highest-value additions are the official `courtlistener-api-client` (BSD-2-Clause, Nov 2026) for party/attorney detail that the quarterly bulk docket CSVs do not carry, `courts-db` (BSD-2-Clause) to normalize free-text court names in state lists to CourtListener court ids, and `juriscraper` (BSD-2-Clause, active) as a reference for PACER report parsers. All are deterministic. CourtListener's server code is AGPL-3.0 (only relevant if self-hosted). PACER docket pages themselves sit behind login, which the repo's `[access]` rule forbids automating.

### Cited Findings
**CourtListener bulk and API**
- Bulk files: Courts, Dockets ("high-level case information like the docket number, case name, etc."), Opinion Clusters/Opinions, Citations Map, Parentheticals, Integrated DB (FJC), Financial Disclosures, Judges, Oral Arguments, Case Law Embeddings (ML). Regenerated quarterly "on the last day of March, June, September, and December"; "snapshots, not deltas"; CSV via PostgreSQL COPY with schema.sql; "free of known copyright restrictions" under a Public Domain Mark 1.0. The page does not list party or attorney bulk files — [Free Law wiki: bulk legal data](https://wiki.free.law/c/courtlistener/help/api/bulk-data/bulk-legal-data)
- freelawproject/courtlistener: AGPL-3.0-or-later ("either version 3 of the License, or (at your option) any later version"), 1,075 stars, last push 2026-11-19 — [CourtListener LICENSE.txt](https://raw.githubusercontent.com/freelawproject/courtlistener/main/LICENSE.txt); [ecosyste.ms courtlistener](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fcourtlistener)
- `courtlistener-api-client` "Official Python SDK for the CourtListener API": BSD-2-Clause, PyPI 2.0.2 (2026-11-30), Python >=3.10; repo 33 stars, last push 2026-11-25 — [PyPI courtlistener-api-client](https://pypi.org/project/courtlistener-api-client/); [ecosyste.ms](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fcourtlistener-api-client)

**juriscraper [DET]**
- BSD-2-Clause, PyPI 4.0.6 (2026-11-26), Python >=3.11; 665 stars, last push 2026-11-23 — [PyPI juriscraper](https://pypi.org/project/juriscraper/); [ecosyste.ms juriscraper](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fjuriscraper)
- Scrapes "a variety of pages and reports within the PACER system", "opinions from all major appellate Federal courts", "opinions from all state courts of last resort except for Georgia", and federal appellate oral arguments — [juriscraper README](https://raw.githubusercontent.com/freelawproject/juriscraper/main/README.rst)

**Other Free Law Project libraries**
- eyecite (legal citation extraction): BSD-2-Clause, PyPI 2.7.8 (2026-07-01), 305 stars, last push 2026-11-20 — [PyPI eyecite](https://pypi.org/project/eyecite/); [ecosyste.ms eyecite](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Feyecite)
- reporters-db: BSD-2-Clause, PyPI 3.2.69 (2026-11-30); courts-db ("A database of courts"): BSD-2-Clause, PyPI 0.10.28 (2026-11-28), last push 2026-11-25 — [PyPI reporters-db](https://pypi.org/project/reporters-db/); [PyPI courts-db](https://pypi.org/project/courts-db/); [ecosyste.ms courts-db](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fcourts-db)
- doctor ("microservice for converting, extracting and modifying documents"): BSD-2-Clause, last push 2026-11-09; extracts text from PDF/RTF/DOC/DOCX/WPD/HTML/TXT using `pdftotext`, `tesseract` (OCR), `ghostscript`, `ffmpeg` — [doctor README](https://raw.githubusercontent.com/freelawproject/doctor/main/README.md); [ecosyste.ms doctor](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fdoctor)
- seal-rookery (court seal images): PyPI 2.3.1 (2025-02-13), BSD classifier; GitHub license "other"; 37 stars — [PyPI seal-rookery](https://pypi.org/project/seal-rookery/); [ecosyste.ms seal-rookery](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fseal-rookery)
- RECAP browser extension (recap-chrome): GPL-3.0, 79 stars, last push 2026-02-19 — [ecosyste.ms recap-chrome](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Frecap-chrome)
- Big Cases bot 2 (bigcases2): AGPL-3.0-or-later, 30 stars, last push 2026-04-21 — [bigcases2 LICENSE](https://raw.githubusercontent.com/freelawproject/bigcases2/main/LICENSE); [ecosyste.ms bigcases2](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/freelawproject%2Fbigcases2)

**PACER tooling outside Free Law Project**
- scales-okn/PACER-tools (SCALES project): GPL-3.0, 27 stars, last push 2026-03-19 — [ecosyste.ms PACER-tools](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/scales-okn%2FPACER-tools)
- PyPI `pacer-tools` 0.1.15 uploaded 2026-03-19; PyPI metadata has no summary, license or home page — [PyPI pacer-tools](https://pypi.org/project/pacer-tools/)
- biglocalnews/court-scrapers: not found on ecosyste.ms ("Repository not found") — [ecosyste.ms lookup](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/biglocalnews%2Fcourt-scrapers)

**Project constraint**
- `ci/blocklist.toml` `[access]`: "no CAPTCHA solving, no login automation against public portals" — [ci/blocklist.toml](https://github.com/brandonoscar/equity/blob/main/ci/blocklist.toml)

### Inferences
- `courtlistener-api-client` plugs in beside `src/equity/adapters/federal/courtlistener_dockets.py` / `courtlistener_bankruptcy.py`: the bulk Dockets CSV gives case name, court and docket number only, so per-party names, roles and attorneys for kept judgment/bankruptcy dockets would come from the API (RECAP-sourced party data) for the subset already selected by `judgment_keys`. Needs an API token and the client's network calls kept out of PR CI (the repo uses `--disable-socket`).
- `courts-db` (deterministic regex lookup of court names) fits the state-court list adapters and `config/courts_state` to map free-text court strings to stable CourtListener court ids, so state cases can join to CourtListener records.
- juriscraper's PACER report parsers (docket report, RSS) could be used as a cross-check or replacement for the hand-written parsing in `src/equity/adapters/federal/ecf_rss.py`; juriscraper's state coverage is appellate opinions (courts of last resort), which carry few money judgments against individuals, so it adds little to lien/judgment coverage at the trial-court level.
- doctor's text extraction overlaps `pdf_lists.py`/`pdf_table.py`; its OCR path uses tesseract, whose current engine is an LSTM neural network (my knowledge, not verified here) — treat the OCR path as [ML] and use only the `pdftotext` path if adopted.
- eyecite, reporters-db, seal-rookery and bigcases2 are low relevance (opinion citations, reporter metadata, seal images, social-media bot). Bigcases2's "follow a case" pattern is the CourtListener alert/webhook model, which could replace polling for a watched-docket list.
- PACER-tools (SCALES) and juriscraper's PACER downloaders log into PACER; using them to fetch would conflict with the repo's `[access]` rule and PACER fees. Their parsers alone (on files obtained otherwise, e.g. RECAP via CourtListener) are usable. The PyPI `pacer-tools` upload date matches the SCALES repo's last push (2026-03-19), suggesting it is the same project, but PyPI metadata does not confirm it.

### Gaps
- CourtListener API v4 rate limits, token terms, and the exact party/attorney endpoints were not fetched in this session.
- No current, maintained open-source scraper for state trial-court civil judgment dockets was found (biglocalnews/court-scrapers not found; "openlaw" not checked).
- SCALES PACER-tools README could not be retrieved (404 on main), so its exact parser coverage and license file text are unverified beyond the GPL-3.0 SPDX from ecosyste.ms.
- FJC IDB tooling: no dedicated open-source FJC IDB parser was researched; the repo already has `fjc_idb.py` and `fjc_idb_direct.py`, and CourtListener bulk includes the IDB table.
- Latest juriscraper changelog (which PACER reports changed in 4.x) not reviewed.

## Parcel, property and geo: which free tools and datasets help (Regrid, OpenAddresses, Overture, Microsoft footprints, ArcGIS scrapers, GDAL, DuckDB spatial, GeoParquet, H3)?

### Takeaway
DuckDB's spatial extension (MIT; GEOMETRY became a core type in DuckDB 1.5) plus GeoParquet (Apache-2.0 spec, v2.0.0-rc.1) is the natural geo layer for this stack, with H3 (Apache-2.0, DuckDB community extension) for cheap point-in-area joins. OpenAddresses and Overture add address points, but their data licenses vary by source; Overture buildings and Microsoft US footprints are ODbL (share-alike) and the footprints are ML-derived. Regrid is not open data; its nonprofit "Data With Purpose" program is discounted, not free, and not for business use. Address parsers usaddress, probablepeople, libpostal and usaddress-scourgify all use trained CRF models [ML].

### Cited Findings
**DuckDB spatial, GeoParquet, H3**
- duckdb/duckdb-spatial: MIT, 725 stars, last push 2026-11-25 (versioned with DuckDB) — [ecosyste.ms duckdb-spatial](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/duckdb%2Fduckdb-spatial)
- The GEOMETRY type moved from the spatial extension into DuckDB core in v1.5; the spatial extension still provides spatial functions and `ST_Read` (GDAL-backed file reading) — [DuckDB GEOMETRY type docs](https://www.duckdb.org/docs/current/sql/data_types/geometry); [DuckDB 1.4 spatial docs](https://duckdb.org/docs/1.4/core_extensions/spatial/overview)
- opengeospatial/geoparquet: Apache-2.0, 1,105 stars, last push 2026-11-05, release v2.0.0-rc.1 (2026-07-19) — [ecosyste.ms geoparquet](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opengeospatial%2Fgeoparquet). (PyPI `geoparquet` 0.0.3 from 2019 is unrelated/stale — [PyPI geoparquet](https://pypi.org/project/geoparquet/))
- uber/h3: Apache-2.0, 6,765 stars, release v4.5.0 (2026-05-21); h3-py: Apache-2.0, PyPI `h3` 4.5.1 (2026-11-18); isaacbrodsky/h3-duckdb (DuckDB bindings): Apache-2.0, 257 stars, last push 2026-11-19 — [ecosyste.ms h3](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/uber%2Fh3); [PyPI h3](https://pypi.org/project/h3/); [ecosyste.ms h3-duckdb](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/isaacbrodsky%2Fh3-duckdb)

**GDAL/OGR and Python wrappers [DET]**
- OSGeo/gdal: "In general GDAL/OGR is licensed under an MIT style license" (some components carry other licenses, listed in LICENSE.TXT); 6,183 stars; release v3.13.3 (2026-08-18); PyPI `GDAL` 3.13.3 — [GDAL LICENSE.TXT](https://raw.githubusercontent.com/OSGeo/gdal/master/LICENSE.TXT); [ecosyste.ms gdal](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/OSGeo%2Fgdal); [PyPI GDAL](https://pypi.org/project/GDAL/)
- GDAL's ESRIJSON driver reads ArcGIS FeatureServer results spread over multiple pages (servers >= 10.3) using `resultOffset`, enabled with the `FEATURE_SERVER_PAGING` open option — [GDAL ESRIJSON driver doc](https://raw.githubusercontent.com/OSGeo/gdal/master/doc/source/drivers/vector/esrijson.rst)
- pyogrio 0.13.0 (2026-06-26, MIT); geopandas 1.2.0 (2026-09-28, BSD-3-Clause) — [PyPI pyogrio](https://pypi.org/project/pyogrio/); [PyPI geopandas](https://pypi.org/project/geopandas/)

**Esri-free ArcGIS scrapers [DET]**
- openaddresses/pyesridump (installs the `esri2geojson` CLI): MIT, 364 stars, last push 2024-07-11; PyPI `esridump` 1.13.0 (2023-02-01) — [ecosyste.ms pyesridump](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/openaddresses%2Fpyesridump); [PyPI esridump](https://pypi.org/project/esridump/)
- pyesridump notes `resultOffset` pagination (ArcGIS 10.3+) is unreliable outside Esri-hosted layers "because the backend SQL engine must also be configured to support it", and falls back to "objectId Field Chunking" — [pyesridump README](https://raw.githubusercontent.com/openaddresses/pyesridump/master/README.md)
- arcgis2geojson (Esri JSON to GeoJSON): PyPI 3.1.3 (2026-09-26), MIT; 55 stars, last push 2026-11-10 — [PyPI arcgis2geojson](https://pypi.org/project/arcgis2geojson/); [ecosyste.ms arcgis2geojson](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/chris48s%2Farcgis2geojson)
- koopjs/koop (Esri-compatible feature-service translator, Node.js): Apache-2.0, 713 stars, last push 2026-04-04 — [koop LICENSE](https://raw.githubusercontent.com/koopjs/koop/master/LICENSE); [ecosyste.ms koop](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/koopjs%2Fkoop)

**OpenAddresses**
- openaddresses/openaddresses ("A global repository of open address, building, and parcel data"): 3,307 stars, last push 2026-11-27. Repo BSD-3-Clause; `sources/` JSON is CC0-1.0; output data "is not relicensed from the original sources. Individual sources will have their own licenses", summarized per source JSON — [OpenAddresses README](https://raw.githubusercontent.com/openaddresses/openaddresses/master/README.md); [ecosyste.ms openaddresses](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/openaddresses%2Fopenaddresses)

**Overture Maps**
- overturemaps-py (CLI/downloader): MIT, 281 stars, PyPI `overturemaps` 2.1.1 (2026-11-10), Python >=3.11 — [ecosyste.ms overturemaps-py](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/OvertureMaps%2Foverturemaps-py); [PyPI overturemaps](https://pypi.org/project/overturemaps/)
- Licenses by theme: Addresses — no single license, "All carry permissive open licenses. Some have special terms or require attribution" (CC BY 4.0, CC0, Open Government Licences by source); Buildings — ODbL ("© OpenStreetMap contributors"), with other sources under CC BY 4.0 (Esri Community Maps, Google Open Buildings) and ODbL (Microsoft); Base, Divisions, Transportation — ODbL; Places — mostly CDLA Permissive 2.0 (Foursquare Apache-2.0, AllThePlaces CC0) — [Overture attribution page](https://docs.overturemaps.org/attribution/)

**Microsoft building footprints [ML-derived data]**
- USBuildingFootprints: "licensed by Microsoft under the Open Data Commons Open Database License (ODbL)"; 129,591,852 footprints across 50 states + DC; generated by deep neural network segmentation of satellite imagery then polygonization; repo archived, last push 2024-11-07 — [USBuildingFootprints README](https://raw.githubusercontent.com/microsoft/USBuildingFootprints/master/README.md); [ecosyste.ms USBuildingFootprints](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/microsoft%2FUSBuildingFootprints)
- GlobalMLBuildingFootprints LICENSE: "Data in this repository has been licensed by Microsoft under CLDA Permissive 2.0" (sic; CDLA-Permissive-2.0); last push 2026-11-18 — [GlobalML LICENSE](https://raw.githubusercontent.com/microsoft/GlobalMLBuildingFootprints/main/LICENSE); contradicted by Overture's attribution page, which lists Microsoft Global ML Building Footprints under ODbL — [Overture attribution](https://docs.overturemaps.org/attribution/)

**Regrid (not OSS)**
- "Data With Purpose": discounted / "pay what you can" parcel data for researchers, academics and nonprofits, "not for business purposes"; Project License or General Use License; 47 new organizations in 2025 — [Regrid Data With Purpose](https://regrid.com/purpose); [Regrid 2025 EOY report](https://regrid.com/hubfs/Regrid%202025%20EOY%20Report.pdf); [Regrid blog announcement](https://regrid.com/blog/announcing-data-with-purpose)
- Regrid's homepage notes a free parcel boundary tile layer in Esri Living Atlas / Feature Service (boundaries, not owner attributes) — [Regrid homepage](https://regrid.com/)

**Address/name parsers (all [ML])**
- usaddress: "Using a probabilistic model"; built on parserator / python-crfsuite conditional random fields, ships `usaddr.crfsuite` model; MIT, PyPI 0.5.16 (2025-08-07), 1,640 stars — [usaddress README](https://raw.githubusercontent.com/datamade/usaddress/main/README.md); [PyPI usaddress](https://pypi.org/project/usaddress/)
- probablepeople (person/company name parsing): same CRF approach; MIT, PyPI 0.5.6 (2024-10-29) — [probablepeople README](https://raw.githubusercontent.com/datamade/probablepeople/main/README.md); [PyPI probablepeople](https://pypi.org/project/probablepeople/)
- libpostal: "uses machine learning (Conditional Random Fields) and is trained on over 1 billion addresses"; MIT, 4,929 stars, last tagged release v1.1 (2018-05-09), last push 2026-05-13; Python binding `postal` 1.1.11 — [libpostal README](https://raw.githubusercontent.com/openvenues/libpostal/master/README.md); [ecosyste.ms libpostal](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/openvenues%2Flibpostal)
- usaddress-scourgify ("Clean US addresses following USPS pub 28 and RESO guidelines"): MIT, PyPI 0.7.1 (2026-08-07), 248 stars — [ecosyste.ms scourgify](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/GreenBuildingRegistry%2Fusaddress-scourgify); [PyPI usaddress-scourgify](https://pypi.org/project/usaddress-scourgify/)

### Inferences
- `src/equity/adapters/arcgis.py` already pages ArcGIS REST; pyesridump's objectId-range chunking is a known-good fallback for servers where `resultOffset` fails, and could be borrowed as a pattern (pyesridump itself is stale since 2023/2024). GDAL's ESRIJSON driver is an alternative loader but adds a heavy native dependency for little gain over the existing pager.
- DuckDB spatial + GeoParquet would let `state_parcels.py` keep parcel geometry (currently attribute-only per its config keys) and join liens/judgments that carry only a situs point or address to parcels via `ST_Contains` or an H3 cell key, all in SQL, no new service.
- ODbL (Overture buildings/base/divisions/transportation, Microsoft US footprints) is share-alike for derived databases that are publicly used/distributed; internal use is fine but a published database mixing ODbL data must offer the derived database under ODbL. OpenAddresses requires per-source license checks before republishing.
- Microsoft footprints are model outputs (ML-derived data, not ML code). Ingesting them adds no ML at runtime, but the project may want to label them as non-authoritative.
- usaddress, probablepeople, libpostal (and scourgify, which is built around usaddress per its name; dependency not verified) load trained CRF models at runtime. `python-crfsuite`/`usaddress` are not on `ci/blocklist.toml` today, but they violate the stated non-negotiable "no ML models in the runtime"; the deterministic path is the repo's own rule-based normalizers (USPS Pub 28 suffix tables) — consider adding these package names to the blocklist explicitly.
- Regrid data cannot be used if the project is a business use case; its free Living Atlas tiles give boundaries only.

### Gaps
- Overture's US address theme coverage counts and whether it includes county parcel-derived owner data (it does not appear to carry owner names) were not verified.
- The GlobalML footprint license conflict (CDLA-Permissive-2.0 in repo vs ODbL per Overture) is unresolved; check the dataset's current terms before use.
- Whether usaddress-scourgify depends on usaddress could not be confirmed (setup files not retrieved).
- DuckDB 2.0-specific spatial changes were not confirmed beyond the 1.5 core GEOMETRY move.
- Regrid current 2026 pricing/terms and Living Atlas tile terms not retrieved.

## Open-data catalogs, scrapers and investigative-data tools: sodapy, ckanapi, Scrapy, city-scrapers, Aleph/followthemoney/memorious, OpenSanctions, Datasette

### Takeaway
For the repo's Socrata/CKAN adapters, `ckanapi` (MIT, active) is a usable dependency, while `sodapy` (MIT) has had no PyPI release since 2022. Scrapy (BSD-3-Clause, very active) is the mainstream crawler with built-in robots.txt handling but would replace, not extend, the repo's adapter pattern. In the investigative-data family, the deterministic name-normalization library `rigour` (MIT) and the FollowTheMoney entity model (MIT) are the most reusable pieces; OCCRP's open-source Aleph reached end of support on 2025-12-31 (community fork OpenAleph continues), and OpenSanctions data is CC BY-NC 4.0, which restricts commercial use.

### Cited Findings
**Socrata / CKAN clients**
- sodapy: afeld/sodapy MIT, 432 stars, last push 2026-07-06; latest PyPI release 2.2.0 (2022-08-31) — [ecosyste.ms sodapy](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/afeld%2Fsodapy); [PyPI sodapy](https://pypi.org/project/sodapy/)
- ckanapi: PyPI 4.11 (2026-03-20), MIT, Python >=3.9; repo 211 stars, last push 2026-11-06 (GitHub license detected as "other") — [PyPI ckanapi](https://pypi.org/project/ckanapi/); [ecosyste.ms ckanapi](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/ckan%2Fckanapi)

**Scrapy and city-scrapers [DET]**
- Scrapy: BSD-3-Clause, 65,637 stars, last push 2026-11-25; PyPI 2.20.0 (2026-11-06), Python >=3.11 — [ecosyste.ms scrapy](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/scrapy%2Fscrapy); [PyPI Scrapy](https://pypi.org/project/Scrapy/)
- City-Bureau/city-scrapers: MIT, 380 stars, last push 2026-11-05; scrapes and standardizes public meeting listings from local-government websites for the Documenters program (Scrapy-based) — [city-scrapers README](https://raw.githubusercontent.com/City-Bureau/city-scrapers/main/README.md); [ecosyste.ms city-scrapers](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/City-Bureau%2Fcity-scrapers)

**Aleph / OpenAleph / followthemoney / memorious**
- OCCRP ended maintenance of open-source Aleph after December 2025 to focus on Aleph Pro, which "will not be released as open-source"; README: "after this date, no further updates, bug fixes, or support will be provided by the core team" (2025-12-31). DARC maintains OpenAleph, a soft fork, as free and open source — [OCCRP Aleph Pro announcement](https://occrp.org/en/announcement/occrp-announces-a-new-chapter-for-its-investigative-data-platform-aleph-pro); [Aleph SUPPORT.md](https://github.com/alephdata/aleph/blob/main/SUPPORT.md); [OpenAleph blog](https://openaleph.org/blog/2025/openaleph-commits-to-the-commons/)
- alephdata/aleph: MIT, 2,500 stars, last push 2026-02-20 — [ecosyste.ms aleph](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/alephdata%2Faleph)
- followthemoney (entity data model: Person, Company, Ownership, etc.): now opensanctions/followthemoney, MIT, last push 2026-11-20; PyPI 4.11.3 (2026-11-07), Python >=3.11 — [ecosyste.ms followthemoney](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opensanctions%2Ffollowthemoney); [PyPI followthemoney](https://pypi.org/project/followthemoney/)
- memorious (scraping toolkit): MIT, 315 stars, last push 2026-05-20; PyPI 2.6.5 (2024-01-10) — [ecosyste.ms memorious](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/alephdata%2Fmemorious); [PyPI memorious](https://pypi.org/project/memorious/)

**OpenSanctions stack**
- opensanctions/opensanctions: code MIT; "Data files produced by OpenSanctions are licensed under CC BY-NC 4.0", some `datasets/` files are third-party copies that cannot be licensed; commercial use via their licensing page; 885 stars, last push 2026-11-27 — [OpenSanctions README](https://raw.githubusercontent.com/opensanctions/opensanctions/main/README.md); [ecosyste.ms opensanctions](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opensanctions%2Fopensanctions)
- rigour ("Data cleaning and validation functions for ... human and company names, language, territory", address formatting from OpenCage templates): MIT, PyPI 2.6.3 (2026-11-29), last push 2026-11-26 — [rigour README](https://raw.githubusercontent.com/opensanctions/rigour/main/README.md); [PyPI rigour](https://pypi.org/project/rigour/)
- fingerprints (name fingerprinting): MIT, PyPI 1.3.1 (2025-08-01); repo description "Now included in rigour" — [ecosyste.ms fingerprints](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opensanctions%2Ffingerprints); [PyPI fingerprints](https://pypi.org/project/fingerprints/)
- nomenklatura (FtM integration and dedupe: "Build an inverted index of the entities for dedupe blocking"; README links to the dedupe library): MIT, PyPI 4.18.1 (2026-11-24) — [nomenklatura README](https://raw.githubusercontent.com/opensanctions/nomenklatura/main/README.md); [PyPI nomenklatura](https://pypi.org/project/nomenklatura/)
- yente (entity search and bulk-matching API): MIT, 189 stars, last push 2026-11-26 — [ecosyste.ms yente](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/opensanctions%2Fyente)
- zavod (crawler framework) latest PyPI 0.7.3 is from 2023-07-07 — [PyPI zavod](https://pypi.org/project/zavod/)

**Datasette**
- Apache-2.0, 11,668 stars, PyPI 0.65.6 and GitHub 1.0a43 (both 2026-11-15); "An open source multi-tool for exploring and publishing data" (SQLite-backed, FTS-aware) — [ecosyste.ms datasette](https://repos.ecosyste.ms/api/v1/hosts/GitHub/repositories/simonw%2Fdatasette); [PyPI datasette](https://pypi.org/project/datasette/)

### Inferences
- `src/equity/adapters/socrata.py` and the CKAN adapter already speak the APIs directly; adopting sodapy adds little (no release since 2022). ckanapi is maintained but also optional. Neither is ML.
- Scrapy's robots.txt middleware (`ROBOTSTXT_OBEY`) is a real feature, but the repo's adapters already record robots.txt checks by hand (e.g. the `ecf_rss.py` docstring: "robots.txt absent (404, checked 2026-11-15)"). Python's stdlib `urllib.robotparser` gives the same check without a framework; a health-check step in `adapters/health.py` could assert it per source.
- rigour's name/company normalization (deterministic tables, MIT, very active) and fingerprints are the most directly reusable pieces for the party-name matching rules; check that neither pulls an ML dependency before adding (not verified).
- nomenklatura's matching/dedupe layer references the ML `dedupe` library and OpenSanctions' matchers include scored models (my knowledge, not verified here); treat nomenklatura matching as [ML-possible] and use only its deterministic blocking/inverted-index ideas. yente runs on Elasticsearch/OpenSearch (my knowledge, not verified).
- OpenSanctions data (CC BY-NC 4.0) cannot be used for a commercial product without a paid license; the repo's own `federal/ofac.py` uses the primary public-domain OFAC source, which avoids this.
- Aleph should not be adopted fresh (EOL); OpenAleph is the open path if a document-search UI is wanted, but it is a heavy multi-service stack. Datasette is a lightweight way to publish/browse a SQLite export of the lake for reviewers, with FTS on name/address columns.

### Gaps
- OpenAleph's current release cadence, license and whether memorious moved under it were not checked.
- Whether sodapy is formally archived/unmaintained (vs. just not released) was not confirmed.
- rigour's dependency tree (ML-free or not) and nomenklatura's exact matching algorithms not verified from source.
- Socrata's 2026 API changes (SODA3 / app-token requirements) were not researched.
