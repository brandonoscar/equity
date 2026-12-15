# Deterministic open-source tools a small team could add to equity (status as of 2026-12-14)

Method: package metadata (version, upload date, license, core dependencies, extras) was pulled from the PyPI JSON API on 2026-12-14. Last-commit dates, licenses and source files were read from shallow git clones of each repository on the same day (GitHub's REST API was blocked from this session, so star counts are not available). The DuckDB community-extension catalog (474 extensions) was read from `duckdb/community-extensions` at HEAD. A few facts come from web pages, cited inline. "Core deps" means dependencies installed without extras. Effort and payoff ratings are my inferences and are labelled that way. The local guard is `ci/blocklist.toml`, which checks `uv.lock`, `pyproject.toml`, imports and hostnames, so **transitive** dependencies count.

## Overall: which tools give the most payoff per unit of effort?

### Takeaway
The best value comes from a few **DuckDB community extensions** you can install with SQL (a rules-only US address standardizer, keyed table diffs, Wayback lookups, phonetic and edit-distance functions), from **tiny notification and cron-monitoring tools** (Apprise, ntfy over plain HTTP, Healthchecks pings), and from **pdfplumber** and **courts-db**. Most of the famous "entity/graph" stack (nomenklatura, yente, ftmq, investigraph, OpenAleph, changedetection.io) fails the no-AI rule through a transitive dependency (scikit-learn, fasttext, litellm), or comes with an AGPL or source-available license.

### Cited Findings
- The DuckDB community extension `us_address_standardizer` (v0.2.1, MIT) offers two rule-based US address parsers in SQL. One is `addrust_parse` (Eviction Lab's Rust parser). The other is `parse_address`/`standardize_address`, ported from the PostGIS PAGC address_standardizer, whose lexicon, gazetteer and rules tables are embedded in the binary — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/us_address_standardizer/description.yml); [README](https://github.com/ericmanning/duckdb-address-standardizer/blob/HEAD/README.md)
- addrust is a pipeline of "rewrite" and "extract" steps configured in TOML. Its only parsing dependencies are `regex` and `fancy-regex`, and it is MIT (2026) — [addrust README](https://github.com/EvictionLab/addrust/blob/HEAD/README.md); [Cargo.toml](https://github.com/EvictionLab/addrust/blob/HEAD/Cargo.toml); [LICENSE](https://github.com/EvictionLab/addrust/blob/HEAD/LICENSE)
- Apprise 2.4.0 (2026-12-06) is BSD-2-Clause. Its core deps are requests, urllib3, requests-oauthlib, click, markdown, PyYAML, certifi and tzdata — [PyPI apprise](https://pypi.org/project/apprise/). The repo has 212 files under `apprise/plugins/` — [apprise plugins](https://github.com/caronc/apprise/tree/HEAD/apprise/plugins)
- The ntfy server is dual-licensed Apache-2.0 and GPLv2 — [ntfy README](https://github.com/binwiederhier/ntfy/blob/HEAD/README.md). The PyPI package named `ntfy` is a different project (dschep/ntfy, GPLv3, last release 2025-03-05) — [PyPI ntfy](https://pypi.org/project/ntfy/)
- Healthchecks is "a cron job monitoring service" that "listens for HTTP requests and email messages ('pings')" and alerts when a ping is late, with 25+ integrations. It is BSD-style licensed and its last commit was 2026-12-14 — [Healthchecks README](https://github.com/healthchecks/healthchecks/blob/HEAD/README.md); [LICENSE](https://github.com/healthchecks/healthchecks/blob/HEAD/LICENSE)
- pdfplumber 0.11.11 (2026-11-21, MIT) has three core deps: `pdfminer.six==20260107`, Pillow>=13 and pypdfium2>=5.15.2 — [PyPI pdfplumber](https://pypi.org/project/pdfplumber/). equity already depends on `pdfminer-six>=20260107` and `duckdb>=2.0` — [pyproject.toml](pyproject.toml) (local)
- courts-db 0.10.29 (2026-12-08, BSD-2-Clause) has one core dependency, typing-extensions — [PyPI courts-db](https://pypi.org/project/courts-db/)
- nomenklatura 4.18.1 lists `scikit-learn==1.9.1` as a core dependency — [PyPI nomenklatura](https://pypi.org/project/nomenklatura/). yente 5.6.0 pins `nomenklatura==4.18.1` and needs Elasticsearch or OpenSearch — [PyPI yente](https://pypi.org/project/yente/). `scikit-learn` and `sklearn` are on equity's `[ai]` blocklist — [ci/blocklist.toml](ci/blocklist.toml) (local)
- changedetection.io (0.71.3, 2026-12-11, Apache-2.0) requires `litellm` and `pyppeteerstealth` in its `requirements.txt` — [requirements.txt](https://github.com/dgtlmoon/changedetection.io/blob/HEAD/requirements.txt). `litellm` is on equity's blocklist — [ci/blocklist.toml](ci/blocklist.toml) (local)

### Inferences
Ranked by payoff divided by effort. Effort: XS is under half a day, S is 1–2 days, M is about a week, L is several weeks. All ratings are my judgment.

| # | Tool | Deterministic? | License | Effort | Payoff | Why it fits equity |
|---|---|---|---|---|---|---|
| 1 | `us_address_standardizer` DuckDB ext (PAGC + addrust) | Yes: rules, lexicon/gazetteer tables, regex | MIT | S (load, compare with `street_norm` on fixtures) | High | Splits debtor and owner addresses into number, predir, name, suffix, unit and ZIP inside SQL. That sharpens the A-grade "same address" rule and the B-grade "one extra middle initial at same address" rule without usaddress/libpostal |
| 2 | Healthchecks ping + ntfy/Apprise alert | Yes | BSD / Apache-GPLv2 / BSD-2 | XS | Med-High | A dead-man switch for `refresh`/build cron, and `equity.watch` diffs pushed to phone or email. A ping is just an HTTP GET; ntfy needs only an HTTP POST, so no new Python dependency |
| 3 | pdfplumber | Yes | MIT | S–M | High | Delinquent-tax and sheriff-sale PDFs read by coordinates; reuses the pdfminer.six already locked |
| 4 | courts-db | Yes (regex/JSON data) | BSD-2 | S | Medium | Maps free-text court names on state judgment lists to stable court IDs used by CourtListener |
| 5 | `duck_diff`, `html_query`, `web_archive` DuckDB exts | Yes | MIT | XS each | Medium | Keyed table diffs for `equity.watch`. CSS selectors inside SQL. Wayback/Common Crawl CDX lookups to backfill old county sale-list pages |
| 6 | `splink_udfs` / `rapidfuzz` DuckDB exts | Yes (Soundex, Double Metaphone, Levenshtein, RapidFuzz) | MIT | XS to install; needs an owner rule decision | Medium | Phonetic and edit-distance columns for a review-only candidate tier |
| 7 | `oscn` (Code for Tulsa) | Yes (HTML parsing) | MIT | S–M | High *if* Oklahoma is in scope | The only actively released state trial-court docket parser found (0.0.99, 2026-06-18) |
| 8 | Juriscraper PACER parsers (claims register, list of creditors, RSS) | Yes | BSD-2 | M | Medium | Parses bankruptcy creditor lists and claims for the bankruptcy flag; do not use its PACER login code |
| 9 | urlwatch | Yes | BSD-3 | S | Medium | Cron-driven page and CSV watcher with minimal deps, for county pages that have no API |
| 10 | DuckPGQ | Yes (graph algorithms) | MIT | S–M | Medium | SQL/PGQ path queries over existing party–parcel–entity edges |
| 11 | Datasette (on a SQLite export) | Yes | Apache-2.0 | S–M | Medium | Private faceted browsing for a human reviewer; must never be exposed publicly |
| 12 | pandera, or DuckDB `dq`/`dqtest` exts | Yes | MIT | M | Medium | Adapter-output contracts |
| 13 | OCRmyPDF + Tesseract | **No by default** (LSTM); `--oem 0` legacy only | MPL-2.0 / Apache-2.0 (Ghostscript AGPL) | M + owner decision | High for scanned lists | Gives scanned sheriff-sale PDFs a text layer |
| 14 | Camelot (lattice/stream only) | Core yes; `[ml]` and `[ocr]` extras are neural | MIT | M | Medium | Ruled tables. Heavy: OpenCV, pandas, numpy |
| 15 | dlt / SQLMesh / dbt-duckdb / Great Expectations | Mostly yes | Apache-2.0 | M–L | Low–Med | Each duplicates what `refresh.py` and the lake already do, with heavy dependency trees |
| ✗ | changedetection.io, webchanges, n8n, nomenklatura/yente, ftmq/investigraph/OpenAleph ingest, PyMuPDF/x-ray, Soda Core, names-dataset, Kuzu, MD Case Search scrapers | — | — | — | — | Reject: AI or stealth dependencies, AGPL or source-available licenses, leaked-data provenance, archived, or CAPTCHA-gated (details below) |

- Compared with the earlier internal report `reports/Open source tools for records data.md`, these notes add or update four things. (a) The PAGC standardizer no longer requires Postgres, because it now ships as a DuckDB extension. (b) DuckPGQ's license is MIT, per its catalog descriptor, at v1.0.0. (c) `rapidfuzz` is no longer in `pyproject.toml`; the only core deps are duckdb, pyyaml, pytz, python-calamine and pdfminer-six. (d) changedetection.io and OpenAleph's analysis step carry hard AI dependencies.
- DuckDB extensions bypass the package-name guard entirely, so items 1, 5, 6 and 10 need a written extension allow-list. The ML-flavoured extensions to keep off that list are named in the data-plumbing section.

### Gaps
- No public accuracy benchmark exists for PAGC or addrust on county owner rolls or court debtor addresses. Run them on equity's pseudonymized fixtures before adopting.
- GitHub stars and issue activity could not be read, because the API was blocked. Activity here is inferred from last commit and last release.
- Healthchecks.io hosted free-tier limits and ntfy.sh public-server limits were not checked.

## Court scraping: Juriscraper, courts-db, reporters-db, eyecite, doctor, x-ray, and other court scrapers

### Takeaway
Juriscraper is very active and BSD-2. It mostly scrapes **opinions**: 210 state opinion scrapers, mostly appellate, plus a few trial-level courts in NY, MA, DE, NC and TX. Docket scraping is limited to PACER reports, four state appellate systems (FL, TX, NY Court of Appeals) and LA Superior Court. No maintained OSS scraper covers state trial-court civil judgments broadly. The exception is Oklahoma's OSCN, through the active `oscn` package. Maryland's Case Search is CAPTCHA-gated, which rules out scraping under equity's access rule.

### Cited Findings
- **Juriscraper** 4.0.6 (2026-11-26, BSD-2-Clause, Python ≥3.11); last commit 2026-12-11. Core deps: certifi, chardet, charset-normalizer, cssselect, dateparser, feedparser, geonamescache, html5lib, lxml, nh3, pydantic, python-dateutil, httpx[http2] — [PyPI juriscraper](https://pypi.org/project/juriscraper/)
- Its README says it scrapes "a variety of pages and reports within the PACER system", "opinions from all major appellate Federal courts", "opinions from all state courts of last resort except for Georgia", and federal appellate oral arguments — [README](https://github.com/freelawproject/juriscraper/blob/HEAD/README.rst)
- The state opinion directory holds 210 scraper modules. Besides appellate courts, they include trial-level or special courts such as `masslandct` (MA Land Court), `masssuperct`, `delch` (DE Chancery), `delsuperct`, `ncbizct`, `texbizct`, `nysupct`, `nysupct_commercial`, `nycivct`, `nydistct`, `nysurct` and `njtaxct`. Federal directories: appellate 23, district 3, bankruptcy 6, special 16 modules — [opinions/united_states/state](https://github.com/freelawproject/juriscraper/tree/HEAD/juriscraper/opinions/united_states/state)
- **Docket** scrapers (not opinions): `juriscraper/state/florida` uses the "public Florida case management API at acis-api.flcourts.gov" (Supreme Court and district courts of appeal); `juriscraper/state/texas/tames.py` targets search.txcourts.gov (Supreme Court, Court of Criminal Appeals, courts of appeals); `state/new_york/nycourts_gov` parses NY Court of Appeals "Court-PASS"; `lasc/` queries media.lacourt.org (LA Superior Court) — [florida/scraper.py](https://github.com/freelawproject/juriscraper/blob/HEAD/juriscraper/state/florida/scraper.py); [texas/tames.py](https://github.com/freelawproject/juriscraper/blob/HEAD/juriscraper/state/texas/tames.py); [nycourts_gov/vocabularies.py](https://github.com/freelawproject/juriscraper/blob/HEAD/juriscraper/state/new_york/nycourts_gov/vocabularies.py); [lasc/http.py](https://github.com/freelawproject/juriscraper/blob/HEAD/juriscraper/lasc/http.py)
- PACER modules include `docket_report`, `appellate_docket`, `acms_docket`, `claims_register`, `claims_activity`, `list_of_creditors`, `rss_feeds`, `case_query`, `free_documents` and `docket_history_report` — [juriscraper/pacer](https://github.com/freelawproject/juriscraper/tree/HEAD/juriscraper/pacer)
- The NY Court-PASS module reports an unrecognized value "rather than guessed at". It is a deterministic, enumerated-vocabulary design — [vocabularies.py](https://github.com/freelawproject/juriscraper/blob/HEAD/juriscraper/state/new_york/nycourts_gov/vocabularies.py)
- Juriscraper's `dateparser` dependency (1.5.1, 2026-11-17) is regex-based at its core. It has an **optional** `langdetect` extra, a statistical language detector, which Juriscraper does not request — [PyPI dateparser](https://pypi.org/project/dateparser/)
- **courts-db** 0.10.29 (2026-12-08), BSD-2, sole dep typing-extensions; last commit 2026-12-08 — [PyPI courts-db](https://pypi.org/project/courts-db/). **reporters-db** 3.2.70 (2026-12-08), BSD-2, no deps — [PyPI reporters-db](https://pypi.org/project/reporters-db/)
- **eyecite** 2.7.8 (2026-07-01, BSD-2). Deps: courts-db, reporters-db, pyahocorasick, regex, lxml, fast-diff-match-patch. Last commit 2026-11-20 — [PyPI eyecite](https://pypi.org/project/eyecite/). Its default tokenizer is `eyecite.tokenizers.default_tokenizer`, and the README documents its tokenization logic as pattern matching — [README](https://github.com/freelawproject/eyecite/blob/HEAD/README.rst)
- **doctor** is Free Law Project's Docker microservice ("docker run -d -p 5050:5050 freelawproject/doctor:latest"). It extracts text from PDF, RTF, DOC, DOCX, WPD, HTML and TXT, makes thumbnails and converts audio, using "ffmpeg, pdftotext, tesseract, ghostscript". It is BSD-2, last commit 2026-11-26 — [doctor README](https://github.com/freelawproject/doctor/blob/HEAD/README.md). The PyPI package named `doctor` is an unrelated 2020 project — [PyPI doctor](https://pypi.org/project/doctor/)
- **x-ray** 0.4.0 (2026-10-14) is BSD-2 and finds bad redactions in PDFs, but pins `PyMuPDF==1.24.14` (AGPL) — [PyPI x-ray](https://pypi.org/project/x-ray/); [x-ray README](https://github.com/freelawproject/x-ray/blob/HEAD/README.md)
- **oscn** 0.0.99 (2026-06-18, MIT, from Code for Tulsa) is "a python library for scraping case information from the Oklahoma State Courts Network". It moved to Selectolax parsing in 04/2025 and had releases in 2025-10 and 2026-04 — [PyPI oscn](https://pypi.org/project/oscn/); [GitHub codefortulsa/oscn](https://github.com/codefortulsa/oscn)
- **court-scraper** (Big Local News, ISC) supports `odyssey`, `oscn`, `wicourts` (Wisconsin CCAP) and `ia` platforms, but its last release was 0.1.4 on 2022-12-13, the same day as its last commit — [PyPI court-scraper](https://pypi.org/project/court-scraper/); [platforms](https://github.com/biglocalnews/court-scraper/tree/HEAD/court_scraper/platforms)
- **civic-scraper** 1.1.0 (2026-05-22, Apache-2.0) scrapes government meeting agendas and minutes (deps include `scraper-legistar`), not courts — [PyPI civic-scraper](https://pypi.org/project/civic-scraper/)
- **openstates-scrapers** is GPL-3.0 and covers legislatures — [LICENSE](https://github.com/openstates/openstates-scrapers/blob/HEAD/LICENSE)
- **Maryland**: Case Harvester scrapes MD Judiciary Case Search, and its README asks people not to run their own instance, to spare the site load — [Case Harvester README](https://github.com/openjusticebaltimore/CaseHarvester/blob/master/README.md). The Judiciary "implemented CAPTCHA technology to confirm users are not robots" — [MD Case Search FAQ](https://www.mdcourts.gov/casesearch2/faq). Case Harvester 1.2 notes "a workaround for a new anti-scraping measure" — [release 1.2](https://github.com/dismantl/CaseHarvester/releases/tag/1.2). Close-Crawl (BNIA) scrapes MD Case Search records — [Close-Crawl](https://github.com/BNIA/Close-Crawl)
- equity's `[access]` blocklist bans CAPTCHA solvers and stealth browsers. Its stated rule is "no CAPTCHA solving, no login automation against public portals" — [ci/blocklist.toml](ci/blocklist.toml) (local)

### Inferences
- Juriscraper's direct payoff for money judgments against individuals is modest, because most coverage is appellate opinions. Its best pieces for equity are the **PACER `claims_register` and `list_of_creditors` parsers**, run on files fetched by an allowed route, plus the MA Land Court and NY trial-level opinion scrapers, which carry real-property disputes. Effort M: the dependency tree is moderate, with pydantic, lxml and httpx, and no ML.
- courts-db is the cheapest Free Law Project win: one dependency, pure data plus regex, about a day to wire into judgment adapters as a normalized `court_id` column.
- eyecite adds little. Debtor judgments are identified by docket numbers, not reporter citations.
- doctor is a good *pattern* for an offline OCR pre-step (text layer first, OCR only when empty), but its OCR is Tesseract's LSTM unless reconfigured. Run it as a container, never as a library.
- MD Case Search, and any portal behind CAPTCHA, is off-limits under equity's `[access]` rule. Prefer bulk or official channels.
- Wisconsin CCAP and Odyssey support exists only in the dormant court-scraper. Expect breakage; treat it as reference code, not a dependency.

### Gaps
- Not checked: OSCN's terms of use and robots.txt, and whether `oscn` handles judgment and lien-docket (JDL) case types.
- No maintained open scraper was found for Wisconsin CCAP's REST interface, Odyssey portals in 2026, or the new Maryland portal.
- LASC's media portal access terms (account or fees) were not reviewed.

## Name and entity normalization: which libraries are rule-based and safe?

### Takeaway
Safe and deterministic: **jellyfish, rapidfuzz, cleanco, fingerprints, normality, rigour** (with license and native-dependency caveats) and **nameparser** (LGPL). OpenSanctions' current best matcher, **logic-v2, is rule-based**, but it ships inside nomenklatura, which hard-requires scikit-learn and also contains two trained regression matchers. yente, ftmq and investigraph inherit that dependency. **names-dataset is built from the 2021 Facebook leak** and should be rejected.

### Cited Findings
- nomenklatura's algorithm list: `LogicV1`, `LogicV2`, `NameMatcher`, `NameQualifiedMatcher`, `OFACMatcher`, `RegressionV1`, `EntityResolveRegression`, with `DefaultAlgorithm = RegressionV1` and `DedupeAlgorithm = EntityResolveRegression` — [matching/__init__.py](https://github.com/opensanctions/nomenklatura/blob/HEAD/nomenklatura/matching/__init__.py)
- LogicV2 is "a rule-based matching system that generates a set of basic scores via name and identifier-based matching, and then qualifies that score using supporting or contradicting features… uses cultural reference data for precise and explainable cross-language and cross-script matching". Its features include `name_match`, `address_entity_match`, and identifier matchers for LEI, BIC, ISIN, NPI, UEI, INN, OGRN and IMO — [logic_v2/model.py](https://github.com/opensanctions/nomenklatura/blob/HEAD/nomenklatura/matching/logic_v2/model.py)
- LogicV1 "has been superseeded by logic-v2 and is no longer recommended for new integrations" — [logic_v1/model.py](https://github.com/opensanctions/nomenklatura/blob/HEAD/nomenklatura/matching/logic_v1/model.py)
- RegressionV1 is "a simple matching algorithm based on a regression model". It imports `sklearn.pipeline.Pipeline` and loads a pickled trained pipeline — [regression_v1/model.py](https://github.com/opensanctions/nomenklatura/blob/HEAD/nomenklatura/matching/regression_v1/model.py)
- yente defaults: `DEFAULT_ALGORITHM = "best"` and `BEST_ALGORITHM = "logic-v2"` (both env-configurable) — [yente/settings.py](https://github.com/opensanctions/yente/blob/HEAD/yente/settings.py)
- nomenklatura 4.18.1 (2026-11-24, MIT) core deps include `scikit-learn==1.9.1`, duckdb<2.0, followthemoney, rigour, fingerprints, textual and sqlalchemy — [PyPI nomenklatura](https://pypi.org/project/nomenklatura/)
- **rigour** 2.6.3 (2026-11-29, MIT) is built with maturin, so it has a compiled Rust core (`rigour/_core.pyi`). Modules: `names` (tagging, org_types, ordering, compare), `addresses` (cleaning, normalize, format, compare), `ids` (stdnum wrappers, IMO, NPI, OGRN, UEI), `text` (distance, phonetics, translit, stopwords) and `territories`. Core deps: pyyaml, normality, prefixdate, orjson, **python-stdnum**, jinja2 — [PyPI rigour](https://pypi.org/project/rigour/); [pyproject.toml](https://github.com/opensanctions/rigour/blob/HEAD/pyproject.toml)
- **python-stdnum** 2.2 (2026-01-04) is LGPL-2.1 — [PyPI python-stdnum](https://pypi.org/project/python-stdnum/); [LICENSE](https://github.com/arthurdejong/python-stdnum/blob/HEAD/COPYING). followthemoney 4.13.0 (2026-12-12, MIT) depends on rigour, normality, networkx<3.7, rdflib, sqlalchemy, phonenumberslite, pydantic and others — [PyPI followthemoney](https://pypi.org/project/followthemoney/)
- **normality** 3.1.0 (2026-03-08, MIT) lists `pyicu>=2.10.0` as a core dependency. PyICU 2.17 (2026-10-23) is "Python extension wrapping the ICU C++ API" — [normality pyproject](https://github.com/pudo/normality/blob/HEAD/pyproject.toml); [PyPI pyicu](https://pypi.org/project/pyicu/)
- **fingerprints** 1.3.1 (2025-08-01, MIT) depends only on normality<4 — [PyPI fingerprints](https://pypi.org/project/fingerprints/)
- **nameparser** 3.2.1 (2026-12-01): LGPL-2.1-or-later, no deps, optional `ja` extra — [PyPI nameparser](https://pypi.org/project/nameparser/)
- **jellyfish** 1.3.0 (2026-10-16): MIT, no deps; the project now lives on Codeberg — [PyPI jellyfish](https://pypi.org/project/jellyfish/)
- **rapidfuzz** 3.14.7 (2026-12-01): MIT, no core deps — [PyPI rapidfuzz](https://pypi.org/project/rapidfuzz/)
- **cleanco** 2.3 (2024-05-15): MIT, no deps. It strips "terms indicating organization type (such as 'Ltd.' or 'Corp')". Its last commit was 2026-06-23 ("ISO3166 Country Names"), unreleased — [PyPI cleanco](https://pypi.org/project/cleanco/); [README](https://github.com/psolin/cleanco/blob/HEAD/README.md)
- **names-dataset** 3.3.1 (2025-04-08; deps pycountry and numpy) has "730K first names and 983K last names, extracted from the Facebook massive dump (533M users)". The GitHub repo LICENSE is Apache-2.0, while PyPI says MIT — [README](https://github.com/philipperemy/name-dataset/blob/HEAD/README.md); [PyPI names-dataset](https://pypi.org/project/names-dataset/)
- DuckDB `splink_udfs` (v0.0.11, MIT, UK Ministry of Justice) provides `soundex`, `strip_diacritics`, `unaccent`, `double_metaphone`, `ngrams`, and rapidfuzz-cpp-backed `levenshtein` and `damerau_levenshtein`. It is a set of functions, not the Splink probabilistic model — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/splink_udfs/description.yml); [README](https://github.com/moj-analytical-services/splink_udfs/blob/HEAD/README.md)
- DuckDB `rapidfuzz` extension (MIT, version 2025120401, query-farm) offers "high-performance fuzzy string matching functions" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/rapidfuzz/description.yml). Another catalog entry, `duckdb_rphonetic`, covers "phonetic algorithms for German and European name matching" — [community-extensions](https://github.com/duckdb/community-extensions/tree/HEAD/extensions/duckdb_rphonetic)
- Splink 5.0.0 (2026-09-28) is "fast probabilistic data linkage at scale" — [PyPI splink](https://pypi.org/project/splink/)

### Inferences
- **logic-v2 is the most sophisticated deterministic name/entity matcher in this ecosystem, but it cannot be installed as-is**, because nomenklatura brings scikit-learn and would fail CI. Two options exist: read logic-v2's feature list as a design reference, or vendor individual MIT-licensed comparison functions after owner review. Either one changes matching rules, so it needs the owner's approval. Effort M–L.
- rigour is deterministic (no model files found; it is a Rust core plus data tables) and is MIT. Adding it, though, pulls in **python-stdnum (LGPL)** and **PyICU, which needs the ICU C++ library**. The LGPL package that keeps followthemoney out of equity is very likely python-stdnum, inherited through rigour. Reading rigour's org-type and stopword *data* and porting it is lower risk than depending on it.
- The phonetic and edit-distance DuckDB extensions are the cheapest way to compute Double Metaphone, Soundex and Levenshtein columns at scale in SQL. Under CLAUDE.md's grading rules, any use for candidate generation must remain a lead or review tier and never auto. That is an owner decision.
- names-dataset: reject on provenance (data from a breach), whatever the license says.
- nameparser is rule-based and safe, but LGPL. The earlier internal report found equity's own `names.py` better on owner-roll grammar, so its value is low.

### Gaps
- Whether logic-v2's `name_match` reference data lives in rigour (installable without sklearn) or only in nomenklatura was not traced.
- Whether PyICU now ships binary wheels on PyPI for Linux, macOS and Windows (CI runs on Windows) was not verified.

## Address normalization without ML: what rule-based alternatives exist to usaddress/libpostal?

### Takeaway
The standout is the **DuckDB `us_address_standardizer` extension**. It puts the PostGIS PAGC rules engine (editable lexicon, gazetteer and rules tables) and Eviction Lab's regex/TOML `addrust` parser directly inside equity's database engine, with no model. pyap is regex-based but abandoned since 2020. The Census Geocoder (already used) is deterministic but capped at 10,000 rows per batch. NYC has a deterministic BBL geocoder extension.

### Cited Findings
- `us_address_standardizer` v0.2.1 (MIT; C/Rust; maintainers ericmanning and sj-io; excluded on osx_amd64 and wasm). Example: `SELECT addrust_parse('123 N Main St Apt 4, Springfield IL 62704')` and `SELECT load_us_address_data(); SELECT standardize_address('us_lex','us_gaz','us_rules', '123 Main Street','Kansas City, MO 45678')` — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/us_address_standardizer/description.yml)
- The extension's README says "The upstream PostGIS address standardizer on which this extension is built is released under the MIT license". It documents `parse_address` as a "simple regex-based address parser (PAGC)" and `standardize_address` as "full PAGC rule-based standardization" over reference tables. Its last commit was 2026-09-18 — [README](https://github.com/ericmanning/duckdb-address-standardizer/blob/HEAD/README.md)
- addrust output fields: street_number, pre_direction, street_name, suffix, post_direction, unit_type, unit, po_box, building. It can parse a DuckDB table directly (`addrust parse --duckdb mydata.duckdb --input-table raw_addresses`). Last commit 2026-05-08 — [addrust README](https://github.com/EvictionLab/addrust/blob/HEAD/README.md)
- usaddress 0.5.16 depends on `python-crfsuite` (a trained CRF), which equity blocks — [PyPI usaddress](https://pypi.org/project/usaddress/); [ci/blocklist.toml](ci/blocklist.toml) (local)
- The PyPI name `scourgify` now resolves to a different project (1.12.0, 2026-08-02, github.com/elfensky/scourgify, sole dep `rich`), not the usaddress-based `usaddress-scourgify` — [PyPI scourgify](https://pypi.org/project/scourgify/)
- pyap 0.3.1 (MIT, regex-based US/CA/GB address detection) was last released and last committed on 2020-09-30 — [PyPI pyap](https://pypi.org/project/pyap/)
- rigour's `addresses` module (`normalize.py`) is plain Python using `re`, `unicodedata`, normality and rigour's transliteration, with no model — [rigour/addresses/normalize.py](https://github.com/opensanctions/rigour/blob/HEAD/rigour/addresses/normalize.py)
- Census Geocoder: "There is currently an upper limit of 10,000 records per batch file". Input is CSV/Excel (Unique ID, Street address, City, State, ZIP). Benchmarks look like `Public_AR_Current`, and the examples need no API key — [Census Geocoding Services API](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)
- DuckDB `geosupport` (v0.3.0, MIT) offers "NYC address, BBL, and BIN geocoding with explicitly versioned Geosupport engine and data bundles". The quarterly data "have separate terms and are not included" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/geosupport/description.yml)
- DuckDB `gridpin_ext` (v0.12.0, Apache-2.0) does offline forward and reverse geocoding from one country file (US included) and "tolerates typos". Data files come from gridpin.dev — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/gridpin_ext/description.yml)
- DuckDB `overture` (v0.1.0, MIT) adds Overture Maps helpers, including address reader macros and geocoding — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/overture/description.yml)

### Inferences
- **Highest-value address change: run `addrust_parse` and PAGC `standardize_address` over debtor addresses, owner mailing addresses and situs, then compare components.** For example, house number, street name with normalized suffix, unit and ZIP5 against equity's `street_norm`. Measure agreement on fixtures before letting either feed a grade. Both are deterministic, so outputs are reproducible for a pinned extension version, which fits the "cite every fact" rule. Effort S to evaluate, M to wire in.
- PAGC's rule tables can be edited (they are SQL tables after `load_us_address_data()`), so county quirks can be fixed by data change rather than code. That is better than a trained CRF for auditability.
- gridpin "tolerates typos", which is fuzzy matching, and its data license is unstated in the descriptor. Treat any hit as a lead-level fact. geosupport is valuable only for NYC parcels (BBL).
- Census batch geocoding stays useful for TIGER-based geography, but at 10,000 per request it suits candidates, not the whole lake.

### Gaps
- The PAGC `us_rules` provenance (hand-written versus derived) and its accuracy on rural routes, PO boxes and "C/O" mailing lines were not tested.
- gridpin.dev data licensing and sources were not checked.
- Whether the Census batch response includes match type (Exact or Non_Exact) and TIGER side fields is not stated in the API doc fetched.

## Change detection and alert plumbing: what is light enough for a cron + DuckDB system?

### Takeaway
For equity's cron + DuckDB design, the right weight class is **Healthchecks (a ping per job) + ntfy or Apprise (push the `equity.watch` diff) + urlwatch** for the few pages with no API, plus DuckDB's `duck_diff` and `web_archive` extensions for diffs and historical snapshots. **changedetection.io now installs `litellm` and a stealth-browser plugin**, and its fork-cousin webchanges advertises AI summaries, so neither fits. n8n is fair-code. Huginn (Ruby), Node-RED (Node.js) and RSS-Bridge (PHP) work but add a whole second runtime.

### Cited Findings
- **changedetection.io** 0.71.3 (2026-12-11, Apache-2.0; last commit 2026-12-14). `requirements.txt` includes `litellm>=1.106.2` ("LLM intent-based change evaluation (multi-provider via litellm)"), `selenium~=4.52.0`, `pyppeteer-ng==2.0.0rc16`, `pyppeteerstealth>=0.0.5` and `apprise==2.3.0` — [requirements.txt](https://github.com/dgtlmoon/changedetection.io/blob/HEAD/requirements.txt). The README advertises "AI change detection rules" and "AI change summaries" via any LLM, plus an MCP server, and says AI features are opt-in ("If you choose to enable AI / LLM features…") — [README](https://github.com/dgtlmoon/changedetection.io/blob/HEAD/README.md)
- **urlwatch** (BSD-3) last released 2.29 on 2024-12-10, but its last commit was 2026-11-25 ("Add executable_path to browser jobs"). Core deps: minidb, PyYAML, requests, keyring, platformdirs, lxml, cssselect — [PyPI urlwatch](https://pypi.org/project/urlwatch/); [GitHub thp/urlwatch](https://github.com/thp/urlwatch). No `openai`, `gemini` or `llm` string was found in its tree (git grep, 2026-12-14).
- **webchanges** 3.40.1 (2026-11-23, MIT and BSD-3-Clause), whose summary is "Web Changes Delivered. AI-Summarized. Totally Anonymous." — [PyPI webchanges](https://pypi.org/project/webchanges/)
- **Apprise** 2.4.0 (2026-12-06, BSD-2): light core deps (requests, markdown, PyYAML, click, requests-oauthlib, certifi, tzdata), extras `all-plugins` and `windows` — [PyPI apprise](https://pypi.org/project/apprise/)
- **ntfy** server: Apache-2.0 and GPLv2 dual license; last commit 2026-12-14 — [ntfy README](https://github.com/binwiederhier/ntfy/blob/HEAD/README.md)
- **Healthchecks**: cron monitoring by HTTP and email "pings", 25+ notification integrations, BSD-style license; last commit 2026-12-14 — [README](https://github.com/healthchecks/healthchecks/blob/HEAD/README.md)
- **n8n** LICENSE: "Source code files that contain '.ee.' in their filename… are NOT licensed under the Sustainable Use License" and need an Enterprise License. The rest is under the Sustainable Use License (fair-code, not OSI) — [LICENSE.md](https://github.com/n8n-io/n8n/blob/HEAD/LICENSE.md)
- **Node-RED**: Apache-2.0 (OpenJS Foundation); last commit 2026-12-14 — [LICENSE](https://github.com/node-red/node-red/blob/HEAD/LICENSE)
- **Huginn**: MIT; last commit 2026-12-14 — [LICENSE](https://github.com/huginn/huginn/blob/HEAD/LICENSE)
- **RSS-Bridge**: Unlicense ("free and unencumbered software released into the public domain"); last commit 2026-12-14 — [UNLICENSE](https://github.com/RSS-Bridge/rss-bridge/blob/HEAD/UNLICENSE)
- DuckDB `duck_diff` (v0.4.0, MIT) will "diff two relations (tables, queries) off a primary key, reporting per-key status (identical/different/left_only/right_only), a JSON summary of changed columns" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/duck_diff/description.yml)
- DuckDB `web_archive` (MIT) can "Query Common Crawl and Wayback Machine web archive CDX APIs directly from SQL" via `wayback_machine()` — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/web_archive/description.yml)
- DuckDB `html_query` (v0.6.0, MIT) handles "Query HTML using CSS selectors, extract JSON from LD+JSON, JavaScript variables" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/html_query/description.yml)
- equity's `[access]` blocklist names `selenium-stealth` and `playwright-stealth` but not `pyppeteerstealth` — [ci/blocklist.toml](ci/blocklist.toml) (local)

### Inferences
- **Lowest-effort high-value setup (XS):**
  1. Add a Healthchecks ping (`curl` with retry) at the start and end of each `refresh` source run, so a silently stalled county feed triggers an alert.
  2. Send `equity.watch`'s "what's new" summary through ntfy (one HTTP POST, no library) or Apprise (one dependency, 100+ channels).
  
  Both are deterministic transport, with no AI. Keep notification bodies free of names and addresses, since they leave the machine: send counts and refs only (privacy rule).
- urlwatch fits "watch a county sale-list page or CSV for changes" with minimal deps. The lack of a PyPI release since 2024-12 means pinning a git commit or vendoring. Effort S.
- changedetection.io: even with AI features off, a `pip install` would put `litellm` (blocked) into the lock. Run as a separate Docker sidecar, it is still "AI in the system" in spirit, and its stealth-browser dependency conflicts with the `[access]` rule. Reject. Separately, consider adding `pyppeteerstealth` and `pyppeteer-stealth` to the blocklist.
- `web_archive` is an under-used free deal feed. Wayback CDX can list past captures of county delinquent-tax and sheriff-sale pages, letting equity backfill historical sale lists deterministically. Check Internet Archive terms and rate limits first.
- n8n's Sustainable Use License restricts commercial redistribution and service use, and Huginn, Node-RED and RSS-Bridge each add a second runtime (Ruby, Node.js, PHP). None beats cron + Python for equity's scale.

### Gaps
- Internet Archive CDX API rate limits and terms for automated bulk queries were not reviewed.
- Self-hosted versus hosted (healthchecks.io, ntfy.sh) quotas and pricing were not checked.

## Data plumbing that fits DuckDB: which give big wins for little effort?

### Takeaway
equity already has the core (DuckDB 2.0 and Parquet). The cheap wins are **DuckDB extensions** (spatial, h3, `duck_diff`, the `dq`/`dqtest` quality tests, `duck_lineage` for OpenLineage events) and, if contracts are wanted in Python, **pandera's light core**. dlt, SQLMesh, dbt-duckdb and Great Expectations are well maintained and permissive but heavy relative to their marginal gain. **Soda Core is now Elastic License 2.0**, Sling's CLI is GPL-3.0, and some catalog extensions are ML or BSL.

### Cited Findings
- **dlt** 1.33.0 (2026-12-02, Apache-2.0) has about 30 core deps (click, croniter, fsspec, gitpython, orjson, pendulum, pluggy, sqlglot, tenacity, tomlkit, …) — [PyPI dlt](https://pypi.org/project/dlt/). Its repo's `agent` dependency group lists `pydantic-ai-slim[anthropic,openai,google,mcp,spec]`, and `workspace-deps` include fastmcp and marimo. These are dependency groups for development, not PyPI extras — [pyproject.toml](https://github.com/dlt-hub/dlt/blob/HEAD/pyproject.toml)
- **Sling** CLI (sling-cli) is licensed GNU GPL v3; last commit 2026-12-12 — [LICENSE](https://github.com/slingdata-io/sling-cli/blob/HEAD/LICENSE)
- **dbt-duckdb** 1.12.0 (2026-12-14, Apache-2.0) depends on dbt-core≥1.8, dbt-adapters, dbt-common and duckdb≥1.1 — [PyPI dbt-duckdb](https://pypi.org/project/dbt-duckdb/)
- **SQLMesh** 0.237.0 (2026-12-11, Apache-2.0): "SQLMesh is a project of the Linux Foundation". Core deps include pandas<3, ipywidgets, `rich[jupyter]`, `sqlglot~=30.8.0` and `duckdb<2` — [README](https://github.com/SQLMesh/sqlmesh/blob/HEAD/README.md); [PyPI sqlmesh](https://pypi.org/project/sqlmesh/)
- **Great Expectations** 1.25.0 (2026-11-12, Apache-2.0). Core deps include altair, pandas, numpy, scipy, marshmallow and pydantic; its project URLs point to github.com/fivetran/great_expectations — [PyPI great-expectations](https://pypi.org/project/great-expectations/)
- **pandera** 0.36.0 (2026-11-10, MIT). Core deps: packaging, pydantic, typeguard, typing_extensions, typing_inspect. Backends (pandas, polars, ibis, pyarrow, …) and a `torch` extra are opt-in — [PyPI pandera](https://pypi.org/project/pandera/)
- **Soda Core** 4.34.0 (2026-12-08) has PyPI license "Proprietary", and its repo LICENSE is "Elastic License 2.0" — [PyPI soda-core](https://pypi.org/project/soda-core/); [LICENSE](https://github.com/sodadata/soda-core/blob/HEAD/LICENSE)
- **openlineage-python** 1.56.0 (2026-12-10, Apache-2.0); deps attrs, python-dateutil, pyyaml, requests, httpx2, packaging — [PyPI openlineage-python](https://pypi.org/project/openlineage-python/)
- DuckDB `duck_lineage` (v0.4.1, MIT) "automatically captures data lineage from every DuckDB query and emits OpenLineage events" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/duck_lineage/description.yml)
- DuckDB `dq` (v0.1.0, MIT) is a "data quality assertion framework — SQL-native expect_* rules, profiling, and persisted quality reports" (excluded on Windows) — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/dq/description.yml). `dqtest` (v1.0.3, MIT) lets you "define and run data-quality tests inside DuckDB" — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/dqtest/description.yml)
- DuckDB `anofox_tabular` does data quality and **anomaly detection** under **BSL 1.1** — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/anofox_tabular/description.yml)
- DuckDB spatial (MIT, last commit 2026-11-25) and h3-duckdb (Apache-2.0, last commit 2026-11-27) — [duckdb-spatial LICENSE](https://github.com/duckdb/duckdb-spatial/blob/HEAD/LICENSE); [h3-duckdb LICENSE](https://github.com/isaacbrodsky/h3-duckdb/blob/HEAD/LICENSE)
- ML or LLM extensions in the same catalog: `quackformers` ("Bert-based embedding extension"), `open_prompt` ("Interact with LLMs"), `flock` ("LLM & RAG extension"), `infera` ("in-database inference"), `faiss`, `mlpack`, and `finetype` ("Semantic type classification", whose example output includes "model confidence") — [community-extensions catalog](https://github.com/duckdb/community-extensions/tree/HEAD/extensions)

### Inferences
- Cheapest real win: `duck_diff` (feeding `equity.watch`), plus `dqtest` or plain `CHECK`-style SQL gates for source contracts. Both are XS–S and add no Python dependency.
- `duck_lineage` could emit OpenLineage events with zero code changes, but only pays off if something consumes them (for example a Marquez server). Low priority.
- pandera's core is light enough for adapter-output schemas, but the backend extras add pandas or polars. Choose the `pyarrow` or `ibis` backend to stay near DuckDB. Effort M.
- dlt, SQLMesh, dbt-duckdb and GX each add 20–30 transitive packages, and some notebook or UI dependencies. SQLMesh still pins `duckdb<2` while equity requires `duckdb>=2.0`, an incompatibility for now. Not worth it at equity's scale.
- A written **DuckDB extension allow-list** in CI should explicitly deny `quackformers`, `open_prompt`, `flock`, `infera`, `faiss`, `vss`, `mlpack`, `finetype`, `querio_jev` and BSL-licensed `anofox_*`.

### Gaps
- Whether `dq` or `dqtest` is mature enough (small maintainers, v0.x/v1.0) was not assessed beyond descriptors.
- dlt's `dlthub` CLI features and whether any default code path calls an LLM were not traced.

## Graph and visual exploration of FtM data: what is usable without ML or copyleft traps?

### Takeaway
For FtM-shaped data, **OpenAleph** is the open continuation of Aleph after OCCRP closed-sourced Aleph Pro. Its ingest and analysis layer is AGPL and uses **fasttext (ML) as a core dependency, with optional spaCy, Flair, GLiNER and transformers NER**. ftmq and ftm-lakehouse are AGPL, and ftmq pulls nomenklatura, hence scikit-learn. **DuckPGQ (MIT, v1.0.0)** gives graph queries inside DuckDB. Kuzu is archived; LadybugDB is its active MIT fork. Datasette is the lightest faceted read-only viewer but is SQLite-native. Gephi is GPL-3 desktop software and fine for offline visual review.

### Cited Findings
- OCCRP announced **Aleph Pro**, a closed platform, and said it will not contribute to open-source Aleph post-launch — [OCCRP announcement](https://occrp.org/en/announcement/occrp-announces-a-new-chapter-for-its-investigative-data-platform-aleph-pro). OpenAleph is DARC's fork, sharing the FtM schema — [OpenAleph blog](https://openaleph.org/blog/2025/openaleph-commits-to-the-commons/); [Aleph discourse: introducing OpenAleph](https://aleph.discourse.group/t/introducing-openaleph-and-the-data-and-research-center-darc/214). alephdata/aleph's last commit was 2025-12-19, and openaleph/openaleph's was 2026-12-12 (git clone, 2026-12-14) — [alephdata/aleph](https://github.com/alephdata/aleph); [openaleph/openaleph](https://github.com/openaleph/openaleph)
- The openaleph core is MIT, but its `pyproject.toml` requires `ftmq[postgres]` and `ftm-lakehouse[postgres]` — [pyproject.toml](https://github.com/openaleph/openaleph/blob/HEAD/pyproject.toml). openaleph/ingest-file is AGPL-3.0-or-later — [pyproject.toml](https://github.com/openaleph/ingest-file/blob/HEAD/pyproject.toml)
- openaleph/ftm-analyze ("Analyze FollowTheMoney entities", AGPL-3.0-or-later) has core deps including `fasttext-numpy2`, `countrytagger`, `juditha`, ftmq and rigour. Optional extras are `ner-spacy`, `ner-flair` (flair+torch), `ner-gliner` (gliner+torch) and `ner-transformers` (transformers+torch) — [pyproject.toml](https://github.com/openaleph/ftm-analyze/blob/HEAD/pyproject.toml)
- **ftmq** 5.5.1 (2026-12-11) is AGPL-3.0-or-later. Core deps include nomenklatura≥4.18.1, numpy, scipy, followthemoney and rigour; extras cover duckdb, lake, postgres, search and sql — [PyPI ftmq](https://pypi.org/project/ftmq/). **ftm-lakehouse** 0.11.3 (2026-12-09) is AGPL-3.0-or-later — [PyPI ftm-lakehouse](https://pypi.org/project/ftm-lakehouse/)
- **investigraph** 0.9.0 (2026-08-26) is MIT but depends on ftmq (AGPL), ftm-lakehouse (AGPL), memorious4 and dateparser — [PyPI investigraph](https://pypi.org/project/investigraph/)
- **followthemoney-store** 3.1.0 was last released on 2024-03-28, which is also its last commit — [PyPI followthemoney-store](https://pypi.org/project/followthemoney-store/)
- **alephclient** 2.7.0 (2026-03-05, MIT) is the "Command-line client for Aleph API" — [PyPI alephclient](https://pypi.org/project/alephclient/)
- **DuckPGQ** v1.0.0, MIT: "adds support for SQL/PGQ and graph algorithms" (e.g. `MATCH p = ANY SHORTEST ...`). The cwida repo's last commit was 2026-12-14 — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/duckpgq/description.yml); [LICENSE](https://github.com/cwida/duckpgq-extension/blob/HEAD/LICENSE)
- Other DuckDB graph extensions in the catalog: `onager` ("graph data analytics"), `petgraph_ext` (PageRank, shortest path, SCC, MST), `duckgql`, and `quack_weave` (queries Ladybug, RelateDB and Neo4j graphs from DuckDB) — [community-extensions catalog](https://github.com/duckdb/community-extensions/tree/HEAD/extensions)
- **Kuzu**'s README says "We are archiving the KuzuDB project"; its last commit and the 0.11.3 release were both on 2025-10-10 — [kuzu README](https://github.com/kuzudb/kuzu/blob/HEAD/README.md); [PyPI kuzu](https://pypi.org/project/kuzu/); [The Register](https://www.theregister.com/2025/10/14/kuzudb_abandoned/). The `ladybug` fork is at 0.23.1 (2026-11-29, MIT) with dev builds through 2026-12-08 — [PyPI ladybug](https://pypi.org/project/ladybug/). RyuGraph's last release was 2025-12-06 — [PyPI ryugraph](https://pypi.org/project/ryugraph/)
- **Datasette** 0.65.7 (2026-12-08) is stable and 1.0a48 (2026-12-09) is the latest alpha, under Apache-2.0 — [PyPI datasette](https://pypi.org/project/datasette/). The DuckDB/Parquet plugin `datasette-parquet` was last released 0.6.1 on 2023-07-22 — [PyPI datasette-parquet](https://pypi.org/project/datasette-parquet/)
- **Gephi** latest tag v0.11.4; its `LICENSE.md` is the GNU GPL v3 text, and the repo also carries `COPYING.txt`. Last commit 2026-12-06 — [Gephi LICENSE.md](https://github.com/gephi/gephi/blob/HEAD/LICENSE.md)

### Inferences
- **OpenAleph as a *viewer* only:** pushing equity's hand-written FtM JSON through alephclient's entity-write path would skip the document ingest pipeline, but the server stack still installs ftm-analyze (fasttext) and AGPL components. It is a separate service the user would run, and "no AI in the system" argues against it unless the owner rules that a reviewer-side viewer is outside the system. Effort L (Postgres, OpenSearch/Elasticsearch, workers).
- The **best fit is DuckPGQ** (in-process, MIT, SQL), or `petgraph_ext` for components and shortest paths over the existing party–parcel–company edges. Effort S–M. For visual review, export an edge list to Gephi offline, fine internally under GPL-3.
- Datasette suits a reviewer UI only through a SQLite export, because the DuckDB plugin is stale. Effort S–M. Never publish it: the repo is public and the data includes person names.
- Do not adopt Kuzu. If an embedded graph DB is ever needed, LadybugDB is the active fork but young.

### Gaps
- Whether OpenAleph can be deployed with ftm-analyze disabled was not verified.
- Aleph Pro's license terms ("open license… free for non-profit journalists") were not read in full.

## PDF and table extraction, deterministic: which tools for county delinquent-tax and sheriff-sale lists?

### Takeaway
**pdfplumber** is the clear first choice: MIT, deterministic, and built on the pdfminer.six version equity already uses. **pypdfium2** (already a pdfplumber dependency) handles fast rendering and text. **Camelot's lattice and stream modes are rule-based**, but Camelot 2.x ships optional neural `ml` (Table Transformer via torch) and `ocr` (RapidOCR/ONNX) extras, and its core needs OpenCV and pandas. **OCRmyPDF requires Tesseract and Ghostscript**, and Tesseract ≥4 recognizes text with an LSTM neural network unless run with the legacy `--oem 0` engine. **PyMuPDF 2.x installs onnxruntime and layout models** and is AGPL.

### Cited Findings
- pdfplumber 0.11.11 (2026-11-21, MIT): deps `pdfminer.six==20260107`, Pillow, pypdfium2; last commit 2026-11-20 — [PyPI pdfplumber](https://pypi.org/project/pdfplumber/)
- pypdfium2 5.15.2 (2026-11-09) is licensed "BSD-3-Clause, Apache-2.0, dependency licenses" with no Python deps — [PyPI pypdfium2](https://pypi.org/project/pypdfium2/)
- Camelot 2.2.0 (2026-11-21, MIT; Python ≥3.11) core deps: click, numpy, openpyxl, pandas, tabulate, typing-extensions, **opencv-python-headless**, pypdfium2, pillow, playa-pdf. Extras: plot, ml, ocr, ghostscript — [PyPI camelot-py](https://pypi.org/project/camelot-py/). The `ml` extra is an "Optional neural backend for flavor='ml' (Table Transformer / TATR via HuggingFace transformers). Heavy (pulls torch)", and `ocr` is `rapidocr-onnxruntime` — [pyproject.toml](https://github.com/camelot-dev/camelot/blob/HEAD/pyproject.toml)
- tabula-py 2.11.0 (2026-11-09, MIT) wraps tabula-java, whose last commit was 2025-03-19 — [PyPI tabula-py](https://pypi.org/project/tabula-py/); [tabula-java](https://github.com/tabulapdf/tabula-java)
- OCRmyPDF 17.15.1 (2026-12-06, MPL-2.0). Core deps include pdfminer-six, pikepdf, pypdfium2, pillow, fpdf2 and uharfbuzz. Optional extras: `rapidocr` (rapidocr + onnxruntime), `watcher` and `webservice` (streamlit). The README says it "requires external program installations of Ghostscript and Tesseract OCR". Built-in plugins: tesseract_ocr, rapidocr_ocr, ghostscript, pypdfium, null_ocr — [PyPI ocrmypdf](https://pypi.org/project/ocrmypdf/); [README](https://github.com/ocrmypdf/OCRmyPDF/blob/HEAD/README.md); [builtin_plugins](https://github.com/ocrmypdf/OCRmyPDF/tree/HEAD/src/ocrmypdf/builtin_plugins)
- Tesseract 4.0 "added a new OCR engine based on LSTM neural networks". The `tessdata` 4.0.0 set supports "both the legacy recognizer with `--oem 0` and for LSTM models with `--oem 1`", while `tessdata_best` and `tessdata_fast` are LSTM-only — [Tesseract docs](https://tesseract-ocr.github.io/tessdoc/). The latest release tag is 5.5.5 (git ls-remote, 2026-12-14); Tesseract is Apache-2.0 — [tesseract](https://github.com/tesseract-ocr/tesseract)
- PyMuPDF 2.2 (2026-11-25): "Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial". Core deps include `onnxruntime`, `pymupdf-layout==2.2` and `pymupdf4llm==2.2` — [PyPI pymupdf](https://pypi.org/project/pymupdf/)
- pdftotext 4.0.0 (2026-06-26, MIT) is a Python binding to Poppler — [PyPI pdftotext](https://pypi.org/project/pdftotext/)
- DuckDB `pdf` extension (v0.10.3) can "Read, OCR (Tesseract or Apple Vision), inspect, transform, and write PDFs in SQL", under **GPL-2.0-or-later** — [descriptor](https://github.com/duckdb/community-extensions/blob/HEAD/extensions/pdf/description.yml)
- equity's blocklist includes `onnxruntime*`, `rapidocr*`, `torch`, `transformers` and `timm`, and notes "Tesseract is left to Brandon" — [ci/blocklist.toml](ci/blocklist.toml) (local)

### Inferences
- **Do first:** pdfplumber on text-layer PDFs, using `extract_words()` plus explicit column cuts per county config. Pin the version and add golden-file tests. Effort S–M; high payoff for delinquent-tax and sheriff-sale lists.
- Camelot lattice only if ruled tables defeat pdfplumber. Install the bare package and add a CI assertion that the `ml` and `ocr` extras never appear; blocked `torch`, `timm` and `rapidocr*` would catch them anyway. OpenCV is not on the blocklist, and lattice uses image morphology to find ruling lines, not a model.
- OCR decision for the owner: (a) **Tesseract `--oem 0` (legacy, non-neural) with `tessdata` 4.0.0 models**, the only rules-and-features path, with lower accuracy; (b) LSTM as a pinned offline pre-step that stores the text layer; (c) no OCR. OCRmyPDF also needs Ghostscript (AGPL, external program). The DuckDB `pdf` extension's OCR path is GPL-2.0+ and bypasses the Python guard, so add it to the extension allow-list decision.
- Avoid PyMuPDF, and x-ray, which pins it, on both AGPL and onnxruntime grounds.

### Gaps
- No benchmark found on county tax-sale or sheriff-sale PDFs. Accuracy must be measured on equity's own pseudonymized fixtures.
- Whether OCRmyPDF's new `pypdfium` plugin removes the Ghostscript requirement for non-PDF/A output was not confirmed.
