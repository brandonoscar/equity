# Open-source entity resolution, record linkage and graph tools for the equity records database

Scope: tools that could improve debtor -> property-owner matching, company -> officer links and
cross-source person merging in /home/user/equity (Python, DuckDB 2.0.0 locked in uv.lock, Parquet).
Researched 2026-12-02. Release dates come from PyPI JSON (`https://pypi.org/pypi/<pkg>/json`),
read directly on 2026-12-02. GitHub's API and Atom feeds were blocked from this session, so exact
last-commit dates and star counts come from GitHub web pages where they were visible, and are
otherwise listed as gaps.

Project facts that shape every recommendation (read from the repo, not the web):
- `src/equity/matching/resolve.py` docstring: "Deterministic debtor -> property-owner matching over the lake (no fuzzy scores, no AI)". Keys are computed in SQL (`name_key`, `suffix_key`, `org_name`, `addr_key`, `town_key`). A `RULES` table (line 236) gives each rule a rank and decision (`auto` / `review`). `EVIDENCE_KIND` (line 1379: place, former_address, company_mailing) promotes a pair to `auto` when two independent review kinds agree, and records them in `matches.corroborated_by`. `PEOPLE_SQL` (line 831) merges debtor parties into people. Every rule in the docstring carries an owner approval date, for example "approved by the project owner 2026-11-22".
- `src/equity/matching/graph.py`: an edge list (`graph_edges`: src, dst, link, rule_id, decision) over typed nodes (debtor:, person:, owner:, parcel:, company:, officer:, case:). Connected components are computed twice, `comp_auto` over auto edges and `comp_any` over all edges, by SQL min-label propagation in `_components()` capped at `MAX_PASSES = 200`. Hubs (`HUB_MAX_DEGREE = 50`, marked "TODO(Brandon): confirm 50") are excluded from chains, and parcels end chains.
- `src/equity/matching/entities.py`: "Exact joins only, no scores." An org key joins owner companies to SOS registry entities. Debtor-to-company rules: `org_name_registry`, `org_name_registry_loose`, `person_officer_address` (auto), and `person_officer_zip`, `person_officer_nickname` and `person_officer_typo` (review).
- `src/equity/matching/review.py`: the review queue labels each candidate with fixed, re-derivable categories. "Nothing here accepts or rejects a match."
- `src/equity/matching/gate.py`: the action gate. "A fuzzy name does not count as the name" for `min_identifiers`.
- **No-AI guard:** `ci/check_no_ai.py` fails the build on blocklisted packages, imports or hosts, and `ci/blocklist.toml` says "Grow it; never shrink it without Brandon's review". The `[ai]` package blocklist already names **`dedupe`, `dedupe-*`, `splink`, `recordlinkage`, `zingg*`, `scikit-learn`, `sklearn`, `nltk`, `spacy`, `transformers`, `torch`, `sentence-transformers`, `faiss*`, `ollama`**, and others. Adopting any of these requires the owner to change the blocklist, and so does adopting any package that depends on them (see the dependency findings below).
- Current runtime dependencies (pyproject.toml): `duckdb>=1.1`, `pyyaml`, `rapidfuzz>=3.9`, `pytz`.

## Record linkage / entity resolution tools: which support deterministic rules, blocking and explainability, and which run on DuckDB at ~100M rows?

### Takeaway
Splink is the only mature ER library that runs natively on DuckDB. It is MIT-licensed and has an explicit rules-only `deterministic_link()` mode, and its probabilistic mode is Fellegi-Sunter estimated with EM, which is statistical but explainable. Splink, dedupe, recordlinkage and zingg are all already blocked by name in the project's no-AI guard. dedupe, recordlinkage, nomenklatura and pyJedAI also pull in scikit-learn or deep-learning packages, so they would fail the guard even if renamed. zingg is AGPL-3.0, Senzing is proprietary, and Ditto is a BERT model. At 100M rows, Splink's own docs point to Spark, and no tool documents DuckDB at 100M+ rows for ER. The project's hand-written SQL rules are already what Splink's deterministic mode would produce.

### Cited Findings

**Splink (UK Ministry of Justice)**
- Latest release 5.0.0, uploaded to PyPI 2026-09-28. It is MIT (PyPI `license_expression: MIT`) and requires Python >=3.10,<4. The 4.x line is still patched: 4.0.17 came out 2026-09-03. — [PyPI splink](https://pypi.org/pypi/splink/json)
- Splink 5.0.0's base dependencies are only `duckdb>=0.9.2`, `pyarrow>=18`, `sqlglot>=17.6`. The extras are altair, igraph, postgres (psycopg2/sqlalchemy), spark (pyspark) and sqlite (rapidfuzz). There is **no scikit-learn, torch or other ML library dependency**. — [PyPI splink](https://pypi.org/pypi/splink/json)
- The 5.0.0 release notes list these changes: the implicit cache was removed in favour of explicit cache-table functions, salting was removed, `find_matches_to_new_records` was removed, pandas is no longer required, tables must be registered as SplinkDataFrames (the Splink 4-style call now errors), new `predict_between`/`predict_within`/`score_pair`/`score_pairs` functions were added, Athena support was dropped, `DuckDBAPIWithProfiling` was added, Arrow/DuckDB table input is supported, and chunking was added. (The notes list PR titles without "breaking" labels, so which changes break code is an inference from those titles.) — [Splink releases](https://github.com/moj-analytical-services/splink/releases)
- The docs list DuckDB, Spark, SQLite and PostgreSQL backends. They claim Splink links "a million records on a laptop in approximately one minute" and that big-data backends are for 100+ million records. Named users include ONS, NHS England, MoJ, the Australian Bureau of Statistics, Destatis, the European Medicines Agency, UNHCR and Harvard researchers. Awards include Civil Service Awards 2025 (Innovation winner) and OpenUK 2025. — [Splink docs home](https://moj-analytical-services.github.io/splink/index.html)
- Backend guidance: DuckDB is "recommended for most users". It can "link up to around 5 million records on a modern laptop (4 core/16GB RAM)" and "link tens of millions of records on high spec cloud computers". Use Spark for "very large linkages, especially where DuckDB is performing poorly or running out of memory". The guide gives no DuckDB figure for 100M+ rows (the docs navigation has a "reproducible DuckDB benchmark: one billion records" page that I did not read). — [Splink backends guide](https://moj-analytical-services.github.io/splink/topic_guides/splink_fundamentals/backends/backends.html)
- Benchmarks: deduplicating 7M records took just over 2 minutes on AWS EC2 for under $1. A user reported 11M records taking about 3 hours to train and predict on DuckDB and questioned the DuckDB-first advice. Runtime is driven by the number of comparisons, not the number of rows. — [Robin Linacre, fast deduplication](https://robinl.github.io/fast_deduplication/); [Splink discussion #2209](https://github.com/moj-analytical-services/splink/discussions/2209)
- **Deterministic mode:** Splink "includes functionality to perform deterministic (i.e. rules based) linkage". Rules go in `blocking_rules_to_generate_predictions` as `block_on(...)` exact-equality conditions. "No probabilistic model is trained": linkage "is based solely on these rules". `linker.inference.deterministic_link()` gives each pair match probability 1 and a `match_key` saying which rule fired, and `cluster_pairwise_predictions_at_threshold(df_predict, threshold_match_probability=1)` assigns `cluster_id`. `chart_comparisons_from_blocking_rules` estimates comparison counts before the run. — [Splink deterministic dedupe example](https://moj-analytical-services.github.io/splink/demos/examples/duckdb/deterministic_dedupe.html)
- Probabilistic mode is the Fellegi-Sunter model, which "can be trained using an unsupervised approach" (expectation maximisation, per the "EM Training Session API"). — [Splink docs home](https://moj-analytical-services.github.io/splink/index.html)

**dedupe (dedupe.io)**
- "dedupe is a python library that uses machine learning to perform fuzzy matching, deduplication and entity resolution." It "takes in human training data and comes up with the best rules for your dataset" (from Bilenko's learnable-similarity work). License MIT, about 4.5k stars. — [dedupe GitHub](https://github.com/dedupeio/dedupe)
- Latest release 3.0.3, 2024-08-15, so there has been no release in about 27 months. Its dependencies include **scikit-learn**, affinegap, doublemetaphone, highered, BTrees and zope.index. — [PyPI dedupe](https://pypi.org/pypi/dedupe/json)

**recordlinkage (Python Record Linkage Toolkit)**
- BSD-3-Clause. It offers blocking and sorted-neighbourhood indexing, many string/number/date comparators, a supervised Logistic Regression classifier and an unsupervised ECM classifier. Its dependencies include pandas, numpy, scipy and **scikit-learn**. About 1.1k stars. — [recordlinkage GitHub](https://github.com/J535D165/recordlinkage)
- Latest release 0.16, 2023-07-20 (no release in about 3.4 years). — [PyPI recordlinkage](https://pypi.org/pypi/recordlinkage/json)

**Zingg**
- "an ML based tool for master data management and entity resolution". It uses active learning to build training data, a learned blocking model and a classifier "similarity model". It runs on Spark (and reads/writes Snowflake), and DuckDB is not mentioned. License **AGPL-3.0** ("Need a different license? Write to us"). About 1.3k stars. — [zingg GitHub](https://github.com/zinggAI/zingg)
- Python package 0.7.0, 2026-08-10 (the PyPI classifier is GNU Affero GPL v3). — [PyPI zingg](https://pypi.org/pypi/zingg/json)

**fastLink (R)**
- CRAN version 0.6.1, published 2023-11-17, license GPL (>= 3) (SPDX GPL-3.0-or-later). It imports stringdist, data.table, Rcpp and others. — [CRAN fastLink](https://cran.r-project.org/web/packages/fastLink/index.html)

**JedAI / pyJedAI**
- pyJedAI 0.3.6, 2025-11-03, Apache-2.0. Its install dependencies include **transformers, sentence-transformers, faiss-cpu, nltk, ollama, ray**, networkx and pandas. — [PyPI pyjedai](https://pypi.org/pypi/pyjedai/json)

**OpenSanctions nomenklatura / followthemoney**
- nomenklatura 4.18.1, 2026-11-24, MIT: "Make record linkages in followthemoney data". Its dependencies include **`scikit-learn==1.9.1`**, **`duckdb<2.0.0,>=1.2.0`**, followthemoney, rigour and textual (an interactive terminal UI for reviewing candidate pairs). — [PyPI nomenklatura](https://pypi.org/pypi/nomenklatura/json)
- The OpenSanctions matcher algorithms are implemented in nomenklatura 4.18.0. `logic-v2` builds base scores from name and identifier matches, then adjusts them by supporting or contradicting features, each with a published weight. `ofac` emulates OFAC's search, taking the max name score with penalties for DOB, country and gender mismatches. `logic-v1` is "no longer recommended". `name-based` (Jaro-Winkler + soundex, 0.5/0.5) and `name-qualified` are deprecated. `regression-v1` (deprecated) is "based on a regression model" with fitted weights (e.g. name_match 0.91, dob_year_disjoint -0.52). "Both the training data and the code are fully public." — [OpenSanctions matcher](https://www.opensanctions.org/matcher/)
- followthemoney 4.11.3, 2026-11-07, MIT, Python >=3.11. Its dependencies include `networkx<3.7`, `rigour`, `normality`, `phonenumbers`, `rdflib` and `sqlalchemy`, but **no scikit-learn**. — [PyPI followthemoney](https://pypi.org/pypi/followthemoney/json)

**Senzing**
- Senzing is commercial and not open source. The engine is distributed in object-code form under an EULA. Without a license it runs in evaluation mode, limited to 500 records, and Senzing will email a free evaluation license for more. Paid subscriptions run from $58,560/yr for 10M data-source records to $1,497,000/yr for 1B, across 51 tiers. — [Senzing API pricing](https://senzing.com/pricing/senzing-api/)
- Free allowances conflict across sources. An older support article says 100,000 records, a marketplace listing says 100,000, and an Azure release says 250,000. A pricing tracker dated 2026-11-02 reports the 500-record limit as a recent change. — [WebSearch summary of Senzing sources](https://pricingsaas.com/companies/senzing/diffs/2026W45); [Senzing Azure release](https://www.businesswire.com/news/home/20251124057292/en/Senzing-Entity-Resolution-AI-Now-Available-on-Microsoft-Marketplace-for-Risk-Fraud-Detection-and-KYC)
- The `senzing` PyPI package (4.1.2, 2026-05-07) is Apache-2.0, but it is only the "Python SDK method definitions" and needs the proprietary engine. — [PyPI senzing](https://pypi.org/pypi/senzing/json)

**Ditto (Megagon Labs)**
- Entity matching with pre-trained language models (BERT/DistilBERT/ALBERT), framed as fine-tuned sequence-pair classification. Apache-2.0. Requires PyTorch 1.9, HuggingFace Transformers 4.9.2, spaCy and NVIDIA Apex. 29 commits, 321 stars. Paper: arXiv:2004.00584. — [ditto GitHub](https://github.com/megagonlabs/ditto)

### Inferences
- **Splink is the only candidate worth an owner decision.** Its `deterministic_link()` mode is exactly what `resolve.py` already does (exact-equality rules, a rule id per pair via `match_key`, clustering at p=1). Adopting it for deterministic linking would add a dependency and an API (which broke between 4 and 5) without new matching power. Its real value would be (a) `chart_comparisons_from_blocking_rules` / comparison-count estimates as an audit of blocking cost, and (b) a **shadow, report-only** probabilistic run whose Fellegi-Sunter match weights (m/u per comparison level, waterfall charts) rank the existing `review` queue. Even then it must never set `decision`. Both require removing `splink` from `ci/blocklist.toml`, which is an owner decision. Splink 5 does not pull in scikit-learn, so the change would be narrow.
- To make a Splink probabilistic model reproducible: freeze the fitted m/u parameters to a JSON settings file committed to the repo, as `config/*.yaml` rules are today, and load them instead of re-running EM each time. Re-running EM or random-sample u-estimation can drift with data and sampling. Whether `estimate_u_using_random_sampling` takes a seed in 5.0 should be verified (see Gaps).
- dedupe, recordlinkage, pyJedAI and nomenklatura fail the no-AI guard through their dependencies (scikit-learn, transformers, faiss, ollama), not only by name. nomenklatura also pins `duckdb<2.0`, which conflicts with the project's locked duckdb 2.0.0. dedupe and recordlinkage are also stale (last releases in 2024 and 2023).
- zingg (AGPL-3.0, ML, Spark) and Ditto (deep learning) fail on two grounds each. Senzing is proprietary and paid at the project's scale. Senzing's "principle-based" ER is a closed engine, so its rules cannot be audited the way `RULES` is.
- fastLink is R and GPL-3.0-or-later. It is usable only as an offline benchmark, for example to estimate what share of `review` pairs a probabilistic model would accept, and never in the pipeline.
- At ~100M rows no tool gives a documented DuckDB ER benchmark. The project's design (block on exact keys in SQL, then compare inside blocks) is already the scalable pattern, and comparison count, not row count, is the cost driver.

### Gaps
- Splink, dedupe, recordlinkage and nomenklatura star counts and last-commit dates: GitHub API and Atom feeds were blocked, so only PyPI release dates are verified (dedupe about 4.5k stars, recordlinkage about 1.1k, zingg about 1.3k, Ditto 321, from GitHub page text).
- I did not read the Splink "one billion records" DuckDB benchmark page, so DuckDB-at-100M for Splink is unverified.
- Whether Splink 5's EM training and u-sampling are bit-for-bit reproducible with a seed was not verified in the docs.
- JedAI Java toolkit (scify/JedAIToolkit) license and activity were not verified. Only pyJedAI's PyPI metadata was read.
- Senzing's free-tier size is contradictory across sources (500 / 100k / 250k records).

## String similarity and phonetics: rapidfuzz, jellyfish, textdistance (determinism, licenses, activity)

### Takeaway
All three libraries are MIT, pure algorithms with no models, and deterministic: the same inputs always give the same output. rapidfuzz (already a dependency) is the most active, with a release yesterday. jellyfish adds phonetic codes (Soundex/Metaphone/NYSIIS/Match Rating) and has zero dependencies. textdistance has not had a release since 2024. A DuckDB `rapidfuzz` community extension exists, but its page is incomplete.

### Cited Findings
- rapidfuzz 3.14.7, uploaded 2026-12-01, MIT, Python >=3.11, no required dependencies. — [PyPI rapidfuzz](https://pypi.org/pypi/rapidfuzz/json)
- jellyfish 1.3.0, uploaded 2026-10-16, MIT (OSI classifier), Python >=3.11, no required dependencies. — [PyPI jellyfish](https://pypi.org/pypi/jellyfish/json)
- textdistance 4.6.3, uploaded 2024-07-16, MIT. — [PyPI textdistance](https://pypi.org/pypi/textdistance/json)
- The OpenSanctions `name-based` matcher combines Jaro-Winkler with soundex on name parts (0.5/0.5 weights). This is an example of phonetic plus edit-distance name matching in a production sanctions matcher. — [OpenSanctions matcher](https://www.opensanctions.org/matcher/)
- The DuckDB community extension `rapidfuzz` (maintainer rustyconover) is described as "high-performance fuzzy string matching functions" and lists builds for DuckDB 1.5.5–2.0.1. Its page also says "This extension does not add any functions" and gives no license, so its function list is unverified. — [DuckDB community extension rapidfuzz](https://duckdb.org/community_extensions/extensions/rapidfuzz)
- Splink's sqlite extra pulls in rapidfuzz for string comparators. Older Splink docs noted that Jaro-Winkler was missing in some backends, but the current guide says DuckDB has complete coverage of Splink's comparison functions. — [PyPI splink](https://pypi.org/pypi/splink/json); [Splink backends guide](https://moj-analytical-services.github.io/splink/topic_guides/splink_fundamentals/backends/backends.html)

### Inferences
- These libraries do not threaten determinism. The risk is in policy: `gate.py` already says "a fuzzy name does not count as the name", and resolve.py's typo rule is an exact "one letter added/dropped/changed/swapped" test, which is Damerau-Levenshtein distance 1 written as SQL. Any similarity *threshold* (e.g. Jaro-Winkler >= 0.92) is a new rule and needs owner approval like the 2026-11-22 rules. It should enter as a `review` rule with a fixed threshold constant in `RULES`, never as `auto`.
- jellyfish phonetic codes (NYSIIS/Metaphone) could serve as a **blocking key only**: they generate candidate pairs that existing exact rules then confirm, or they feed a new `review` category in `review.py` (e.g. `phonetic_surname`). This is auditable because the code is a pure function of the name and can be stored as a column next to `name_key`.
- Prefer DuckDB's built-in string functions or the existing rapidfuzz before adding jellyfish or textdistance. textdistance is stale and adds nothing over rapidfuzz for edit distances.

### Gaps
- DuckDB built-in similarity functions (jaro_winkler_similarity, levenshtein, damerau_levenshtein, jaccard) were not re-verified against DuckDB 2.0 docs in this pass.
- The exact functions in the DuckDB rapidfuzz community extension (see query.farm docs) were not verified.
- GitHub commit activity for jellyfish/textdistance was not verified (GitHub blocked).

## Graph analysis: DuckDB graph features, NetworkX, igraph, graph-tool, rustworkx, Kuzu, Neo4j, Memgraph (connected components at scale, ownership chains)

### Takeaway
For `graph.py`, the cheapest deterministic upgrades stay inside DuckDB: `USING KEY` recursive CTEs (DuckDB >=1.3; semantics changed in 2.0) or the DuckPGQ extension's `weakly_connected_component` could replace the 200-pass label-propagation loop. For Python, rustworkx (Apache-2.0) and NetworkX (BSD-3-Clause) are permissive and give exact connected components. igraph (GPL), graph-tool (LGPLv3, no pip/Windows) and Neo4j Community (GPLv3) carry copyleft terms. Memgraph Community is BUSL-1.1. Kuzu was archived on 2025-10-10, and its MIT fork LadybugDB is active.

### Cited Findings
**DuckDB-native**
- `USING KEY` in recursive CTEs shipped in DuckDB v1.3.0. It treats the recursion's working table as a keyed dictionary that is updated in place instead of an ever-growing union, and connected components (key = node id, state = component) is a cited use case. — [DuckDB blog: USING KEY](https://duckdb.org/2025/05/23/using-key.html); [Grust talk slides](https://blobs.duckdb.org/events/duckdb-in-science-london-meetup/torsten-grust-ducks-love-running-in-circles.pdf)
- A DuckDB post dated 2026-08-25 says v2.0 changes `USING KEY ... UNION` semantics: UNION now makes new keys and keys whose finalized payload changed visible to the next iteration. — [How DuckDB runs recursive CTEs faster](https://duckdb.org/2026/08/25/how-duckdb-runs-recursive-ctes-faster)
- Min-label connected components in plain recursive CTEs (the pattern graph.py uses iteratively in Python). — [Max Halford: graph components in DuckDB](https://maxhalford.github.io/blog/graph-components-duckdb)
- DuckPGQ (CWI, maintainer Dtenwolde) is a DuckDB community extension adding SQL/PGQ (`GRAPH_TABLE ... MATCH`, `ANY SHORTEST`) and functions including `weakly_connected_component`, `pagerank`, `local_clustering_coefficient`, `shortestpath`, `cheapest_path_length` and `reachability`. It lists builds for DuckDB 1.5.5, 1.5.6, 2.0.0 and 2.0.1. **From DuckDB v2.0 users must opt in with `SET active_grammar_extensions = ['duckpgq'];`**. It warns that some features "may still be under development" (research project), and function descriptions are empty. — [DuckPGQ extension page](https://duckdb.org/community_extensions/extensions/duckpgq)
- DuckPGQ paper: PVLDB vol. 16 (2023). — [VLDB paper](https://www.vldb.org/pvldb/vol16/p4034-wolde.pdf)

**Python libraries**
- NetworkX 3.7, 2026-09-21, BSD-3-Clause, Python >=3.12 (!=3.14.1), no required dependencies. — [PyPI networkx](https://pypi.org/pypi/networkx/json)
- rustworkx 0.18.1, 2026-07-30, Apache-2.0, depends only on numpy. — [PyPI rustworkx](https://pypi.org/pypi/rustworkx/json)
- igraph (Python) 1.0.0, 2025-10-23, license "GNU General Public License (GPL)" per PyPI. It depends only on texttable. Splink lists igraph as an optional extra. — [PyPI igraph](https://pypi.org/pypi/igraph/json); [PyPI splink](https://pypi.org/pypi/splink/json)
- graph-tool is "released as Free Software under the LGPLv3 license". Its C++ core is built on the Boost Graph Library, with performance "comparable ... to that of a pure C/C++ library". It installs via conda, Pixi, Homebrew, MacPorts, distro packages or Docker, **not pip**, and no Windows install is listed. The site shows version 4.1. — [graph-tool site](https://graph-tool.skewed.de/)

**Graph databases**
- Kuzu (embedded, Cypher, MIT): the repository was archived on **2025-10-10** and is read-only, with last release 0.11.3. The Register reported that Kùzu Inc abandoned it. PuppyGraph says Apple acquired the company, which is not confirmed by a primary source. — [The Register](https://www.theregister.com/2025/10/14/kuzudb_abandoned/); [OneUptime: Kuzu archived](https://oneuptime.com/blog/post/2026-08-12-kuzu-archived-pin-0-11-3-fork-or-migrate/view); [PuppyGraph](https://www.puppygraph.com/blog/what-is-kuzudb)
- The last Kuzu PyPI release is 0.11.3, uploaded 2025-10-10. — [PyPI kuzu](https://pypi.org/pypi/kuzu/json)
- **LadybugDB**, a fork "formerly known as Kuzu", ships the PyPI package `ladybug` 0.23.1 (2026-11-29), MIT, with nightly dev builds through 2026-12-01. Repo github.com/LadybugDB/ladybug, docs at docs.ladybugdb.com. Another fork is RyuGraph (predictable-labs). — [PyPI ladybug](https://pypi.org/pypi/ladybug/json); [DBDB LadybugDB](https://dbdb.io/db/ladybugdb); [RyuGraph](https://github.com/predictable-labs/ryugraph)
- Neo4j Community Edition is GPLv3. Neo4j's licensing page says that for a database application running inside your organization you can use Community Edition whether or not your software is closed source. A forum reply (not an official statement) says GDS Community uses the same GPLv3 license. — [Neo4j licensing](https://neo4j.com/licensing/?ref=blog); [Neo4j open-core blog](https://neo4j.com/blog/news/open-core-licensing-model-neo4j-enterprise-edition/); [Neo4j community forum on GDS](https://community.neo4j.com/t/license-model-of-gds/23664/3)
- The neo4j Python driver 6.4.1 (2026-10-15) is "Apache-2.0 AND Python-2.0". — [PyPI neo4j](https://pypi.org/pypi/neo4j/json)
- Memgraph: "Memgraph Community is available under the BSL license"; "Memgraph Enterprise is available under the MEL license". About 4.7k stars. — [Memgraph GitHub](https://github.com/memgraph/memgraph)
- Memgraph's BSL parameters: Licensor MEMGRAPH LTD; Licensed Work "MEMGRAPH COMMUNITY EDITION (MCE) version 2.0"; Additional Use Grant "You may use the Licensed Work in production ... solely for any Authorised Purpose"; Change Date "2030-21-10" (sic); Change License Apache-2.0. — [Memgraph BSL.txt](https://raw.githubusercontent.com/memgraph/memgraph/master/licenses/BSL.txt)
- Enterprise features (RBAC, HA, audit logging, multi-tenancy) need a license key, and writes are blocked once tracked memory reaches the license `memory_limit`. — [Memgraph licensing docs](https://memgraph.com/docs/getting-started/licensing)

### Inferences
- **Where it plugs in:** `graph.py::_components()` (lines 289–330) runs up to `MAX_PASSES = 200` full-table label-propagation passes and cuts longer chains. Three drop-in options keep the output (smallest node id per component) and its determinism:
  1. A `USING KEY` recursive CTE in DuckDB 2.0. This adds no dependency, but the semantics changed in 2.0, so it needs a test against the current loop's output.
  2. DuckPGQ `weakly_connected_component`. This needs an extension install and the 2.0 grammar opt-in, and is marked research-grade.
  3. Export `g_adj` to Arrow and run `rustworkx.connected_components` or `networkx.connected_components`, which are exact union-find/BFS with no iteration cap, then relabel each component by its min node id so output is order-independent. rustworkx (Apache-2.0, Rust) is the scale choice and NetworkX the readability choice. Note that followthemoney pins `networkx<3.7`, so both cannot be at latest together.
- Ownership chains and beneficial ownership (company -> officer that is itself a company -> ...): DuckPGQ `ANY SHORTEST` or `cheapest_path_length` over `graph_edges`, or bounded recursive CTEs, can return the explicit path, and each hop already carries `rule_id` and `decision`. That supports the docstring's "shown with its weakest step" without a separate graph database.
- A separate graph database (LadybugDB/Neo4j/Memgraph) adds a second store and sync step for a pipeline that rebuilds the graph every run from Parquet. It is not justified unless interactive Cypher exploration is wanted. If it is: LadybugDB (MIT, embedded, but a young fork of an abandoned project), Neo4j Community (GPLv3 internal use is fine, but distributing a modified version triggers copyleft), Memgraph (BUSL-1.1, where "Authorised Purpose" must be read before any commercial use: owner or legal decision).
- igraph (GPL) and graph-tool (LGPLv3) are fine for internal unmodified use. They matter only if the project is redistributed, and graph-tool's lack of pip/Windows conflicts with the project's Windows/PowerShell CI.
- None of these graph tools use ML for connected components or paths. PageRank or clustering coefficients are deterministic numerics, but using them to make decisions would be a new rule (owner decision). A hub threshold derived from degree centrality could replace the TODO'd `HUB_MAX_DEGREE = 50` only as a documented, fixed constant.

### Gaps
- No primary benchmark found for connected components on 100M-edge graphs in DuckDB (USING KEY or DuckPGQ) against rustworkx or igraph.
- DuckPGQ's license and latest version were not on its extension page (GitHub blocked).
- The exact SPDX ids for igraph (likely GPL-2.0-or-later) and graph-tool (LGPL-3.0, "only" vs "or-later") were not confirmed from license files. graph-tool's "4.1" version and its date were not confirmed.
- The definition of "Authorised Purpose" in Memgraph's BSL text was not extracted.
- Whether Apple acquired Kùzu Inc is unconfirmed (secondary sources only).

## Corporate ownership / beneficial ownership data models and data: FollowTheMoney, OpenCorporates, BODS, GLEIF LEI

### Takeaway
FollowTheMoney (MIT, no ML dependencies) is the most practical schema to borrow for Company/Person/Ownership/Directorship edges. BODS v0.4 (schema Apache-2.0, not in active development) is the standard for interoperable beneficial-ownership statements. GLEIF LEI Level 2 gives free parent/ultimate-parent links (reported as CC0) but covers few small LLCs. OpenCorporates data is ODbL share-alike with a "Permitted Users" restriction that excludes corporations and financial institutions, so commercial use needs a paid contract.

### Cited Findings
- followthemoney 4.11.3 (2026-11-07, MIT) is the OpenSanctions/Aleph data model library. Its dependencies (rigour, normality, phonenumbers, networkx<3.7, rdflib, sqlalchemy) contain no scikit-learn. — [PyPI followthemoney](https://pypi.org/pypi/followthemoney/json)
- OpenCorporates database: ODbL. Use requires a hyperlink attribution "from OpenCorporates", and improvements or combined datasets must be published under ODbL share-alike, with a non-share-alike licence available on request. "Permitted Users" are the general public for personal use, journalists, NGOs and academics doing public-benefit research. "Financial institutions, corporations, government departments, and regulators are not Permitted Users", and others need a paid Subscriber contract. Scraping is prohibited, and bulk data is available on contact. Free share-alike API keys require contributing back under an open licence. — [OpenCorporates terms](https://opencorporates.com/terms-of-use-2/)
- BODS: current version v0.4 (dated 2024-05-08 in the changelog), developed by Open Ownership with Open Data Services. Its schema is Apache-2.0, while the Open Ownership Register's schema content is AGPL-3.0. A localized page says BODS "is not in active development at the moment". — [BODS v0.4](https://standard.openownership.org/en/latest/); [BODS changelog](https://standard.openownership.org/en/main/standard/changelog.html); [BODS 0.4 about](https://standard.openownership.org/en/0.4.0/about); [Open Ownership launch post](https://openownership.org/en/blog/an-open-solution-for-interoperability-the-launch-of-version-04-of-the-beneficial-ownership-data-standard)
- GLEIF LEI: Level 1 is "who is who" (legal name, registered address), and Level 2 is "who owns whom" (direct and ultimate parents, plus reporting exceptions when a parent has no LEI or opts out). Golden Copy and delta files are updated three times daily, and an API offers search including fuzzy name/address matching. — [GLEIF access and use](https://www.gleif.org/en/lei-data/access-and-use-lei-data)
- The AWS Open Data registry lists LEI data under CC0. A 2018 GLEIF document says the files are free to any user "subject to the LEI Data Terms of Use". — [AWS registry: LEI](https://registry.opendata.aws/lei/); [GLEIF Golden Copy spec](https://www.gleif.org/lei-data/gleif-golden-copy/2022-02-23_gleif-golden-copy-and-delta-files_v2.2-final.pdf)

### Inferences
- **Where it plugs in:** `entities.py` outputs (`owner_companies`, `company_people`, `debtor_companies`) and `graph.py` edge types map cleanly onto FtM schemata: `company:` -> Company/LegalEntity, `officer:` -> Person, role -> Directorship, plus Ownership, with Address as a property or entity. Exporting `graph_edges` as FtM entities (without adopting nomenklatura) would make the graph readable by OpenSanctions/Aleph tooling and give a vetted vocabulary for "role holder that is itself a company". This is a modeling choice, not a matching change, so it is low-risk. Because the outputs name people, they stay git-ignored.
- BODS is the better *export* format if beneficial-ownership chains (percent interests, indirect control) are ever published or exchanged. It is stable but frozen at v0.4.
- GLEIF Level 2 can add `company -> parent company` edges joined **by LEI**, an exact identifier, so it slots into `IDENT_SQL` in graph.py as one more identifier. CC0 means no license friction (confirm on GLEIF's own terms page). Coverage of the small LLCs that own lien-burdened houses is likely low.
- OpenCorporates bulk or API data is effectively closed to this project unless it qualifies as a "Permitted User" (journalist/NGO/academic) and publishes improvements under ODbL. Commercial or internal-business use needs a paid Subscriber contract (owner/legal decision). State SOS registries, already in use, avoid this.

### Gaps
- GLEIF's own current LEI Data Terms of Use were not fetched, so CC0 rests on the AWS registry listing.
- The current total number of LEIs and Level 2 relationship records was not verified (search snippets showed about 601k relationship records on 2025-10-07 and about 654k on 2026-06-23 from possibly cached pages).
- BODS documentation license (vs schema) was not confirmed.
- The OpenCorporates Subscriber pricing is not public.

## How each tool could be used deterministically and auditably in this project, and what needs an owner decision

### Takeaway
The project's current design (exact SQL keys, a ranked `RULES` table with auto/review decisions, evidence-kind corroboration, a labeled review queue, auto-only vs any-edge components, an action gate that ignores fuzzy names) already implements the "deterministic linkage + blocking + review queue" pattern that Splink's deterministic mode and the OpenSanctions logic matcher formalize. Every tool that adds probabilistic or ML scoring is blocked by `ci/blocklist.toml`. The safe additions are dependency-light, permissive and model-free: rustworkx/NetworkX or DuckDB USING KEY/DuckPGQ for components and paths, jellyfish for phonetic blocking keys, and FtM/BODS/GLEIF for the ownership model and data.

### Cited Findings
- The no-AI blocklist already names `splink`, `dedupe`, `recordlinkage`, `zingg*`, `scikit-learn`, `nltk`, `spacy`, `transformers`, `torch`, `sentence-transformers`, `faiss*` and `ollama`, and must not shrink "without Brandon's review". — repo file `/home/user/equity/ci/blocklist.toml` (local)
- Splink deterministic mode: exact `block_on` rules, `match_key` per pair, no model training, p=1 clustering. — [Splink deterministic dedupe](https://moj-analytical-services.github.io/splink/demos/examples/duckdb/deterministic_dedupe.html)
- OpenSanctions publishes per-feature weights for its rule-based `logic-v2` matcher, and the code and training data are public (nomenklatura). — [OpenSanctions matcher](https://www.opensanctions.org/matcher/)
- nomenklatura requires `scikit-learn==1.9.1` and `duckdb<2.0`. — [PyPI nomenklatura](https://pypi.org/pypi/nomenklatura/json)
- pyJedAI requires transformers, sentence-transformers, faiss-cpu, nltk and ollama. — [PyPI pyjedai](https://pypi.org/pypi/pyjedai/json)
- dedupe requires scikit-learn. — [PyPI dedupe](https://pypi.org/pypi/dedupe/json)

### Inferences
Per-tool plug-in map (file -> use -> deterministic mode -> owner decision):

| Tool | License (SPDX) | Latest release (PyPI) | ML? | Plug-in point | Deterministic/auditable use | Owner decision needed |
|---|---|---|---|---|---|---|
| Splink | MIT | 5.0.0, 2026-09-28 | Optional: Fellegi-Sunter + EM (statistical, explainable m/u weights); deterministic mode has none | `resolve.py` RULES (shadow only); `review.py` ordering | `deterministic_link()` with `block_on` rules mirroring RULES; or frozen m/u JSON used only to *sort* review rows, never to set `decision` | Remove `splink` from blocklist; whether any score may be shown to reviewers |
| dedupe | MIT | 3.0.3, 2024-08-15 | Yes: active learning, learned rules, scikit-learn | none recommended | Not really (learned model) | Blocklisted twice (name + sklearn); reject |
| recordlinkage | BSD-3-Clause | 0.16, 2023-07-20 | Classifiers (LogReg, ECM) via sklearn; indexing/compare are rule-based | none recommended | Blocking + compare vectors only, but sklearn dependency still trips guard | Reject (stale + sklearn) |
| zingg | AGPL-3.0-only (PyPI classifier AGPLv3; exact "only/or-later" unverified) | 0.7.0, 2026-08-10 | Yes: active learning, learned blocking, classifier | none | No | Reject (AGPL + ML + Spark) |
| fastLink (R) | GPL-3.0-or-later | 0.6.1, 2023-11-17 | Fellegi-Sunter EM | offline benchmark only | Offline comparison of review queue | Optional research use only |
| pyJedAI | Apache-2.0 | 0.3.6, 2025-11-03 | Yes (embeddings, LLM via ollama) | none | No | Reject |
| nomenklatura | MIT | 4.18.1, 2026-11-24 | Mixed: logic-v2 rule-based with published weights; regression-v1 fitted; sklearn dependency | none directly; borrow ideas (feature list, textual review UI) | Re-implement selected logic-v2 features as SQL rules | Blocked by sklearn and duckdb<2.0 |
| followthemoney | MIT | 4.11.3, 2026-11-07 | No | `entities.py` / `graph.py` export schema | Pure data model | Adopt as export vocabulary (low risk); networkx<3.7 pin |
| Senzing | Proprietary EULA (SDK stubs Apache-2.0) | SDK 4.1.2, 2026-05-07 | Vendor markets "AI & ML" and "principle-based ER" | none | Closed engine, not auditable at rule level | Reject (not OSS, paid) |
| Ditto | Apache-2.0 | n/a (GitHub only) | Yes: BERT fine-tuning | none | No | Reject |
| rapidfuzz | MIT | 3.14.7, 2026-12-01 | No | existing | Fixed-threshold distance as a review rule | Any new threshold = new rule approval |
| jellyfish | MIT | 1.3.0, 2026-10-16 | No | `resolve.py` blocking keys / `review.py` category | Phonetic code as stored column; blocking only, exact rules confirm | Approve as blocking key or review category |
| textdistance | MIT | 4.6.3, 2024-07-16 | No | none | — | Not needed (overlaps rapidfuzz, stale) |
| NetworkX | BSD-3-Clause | 3.7, 2026-09-21 | No | `graph.py::_components` | Exact connected components, min-id relabel | Low risk; new dependency |
| rustworkx | Apache-2.0 | 0.18.1, 2026-07-30 | No | `graph.py::_components` | Same, faster (Rust) | Low risk; new dependency (numpy) |
| igraph | GPL (PyPI; likely GPL-2.0-or-later) | 1.0.0, 2025-10-23 | No | `graph.py` | Exact components | Copyleft review if redistributed |
| graph-tool | LGPL-3.0 (site: "LGPLv3") | site lists 4.1 | No | — | — | No pip/Windows; skip |
| DuckDB USING KEY | MIT (DuckDB) | DuckDB 2.0.1, 2026-11-20 | No | `graph.py::_components` | SQL-only, no new dependency | Low risk; test vs current output |
| DuckPGQ | not stated on page | builds for DuckDB 2.0.1 | No | `graph.py` components, ownership-chain paths | `weakly_connected_component`, `ANY SHORTEST` | Research-grade extension; extension install policy |
| Kuzu | MIT | 0.11.3, 2025-10-10 (archived) | No | — | — | Do not adopt (abandoned) |
| LadybugDB | MIT | 0.23.1, 2026-11-29 | No | optional exploration store | Cypher over exported edges | Only if interactive graph exploration is wanted |
| Neo4j Community | GPL-3.0-only (per Neo4j: "GPLv3") | driver 6.4.1, 2026-10-15 | No (GDS has ML pipelines, optional) | optional exploration store | Cypher | Copyleft + second store |
| Memgraph Community | BUSL-1.1 (Change License Apache-2.0, Change Date "2030-21-10") | n/a | No | — | — | BSL "Authorised Purpose" legal review |
| BODS | Apache-2.0 (schema) | v0.4, 2024-05-08 | n/a | export format | — | Only if publishing BO data |
| GLEIF LEI | CC0-1.0 (per AWS registry) | 3x daily golden copy | n/a | `graph.py` IDENT_SQL (LEI as identifier) | Exact LEI joins | Add source (low risk) |
| OpenCorporates | ODbL-1.0 + Permitted-User terms | n/a | n/a | `entities.py` registries | Exact joins | Paid contract unless Permitted User; share-alike |

- **Deterministic patterns to keep regardless of tool:** (1) blocking keys stored as columns, so every candidate pair can be re-derived; (2) every rule as a row in `RULES` with an approval date, and any similarity threshold or phonetic code as a named constant, not a learned value; (3) probabilistic or weighted scores, if ever allowed, used only to *order* the `review.py` queue and never to set `auto`, consistent with `gate.py` ignoring fuzzy names; (4) if a Fellegi-Sunter model is used, its m/u parameters are frozen in a committed settings file, with a determinism test like the existing "Reliability tests: determinism" item; (5) components keyed to the min node id so results do not depend on edge order.
- **Owner decisions in one list:** (a) whether `splink` may leave the blocklist, even for a shadow or deterministic-only use; (b) whether phonetic (jellyfish) keys may be used for blocking or a review category; (c) any new fuzzy threshold rule; (d) adding rustworkx/NetworkX, or DuckPGQ (an extension install), versus a SQL-only USING KEY rewrite of `_components`; (e) confirming `HUB_MAX_DEGREE = 50` and `ID_MAX_SHARED = 20` (already TODO'd in graph.py); (f) the OpenCorporates license path; (g) adding GLEIF as an identifier source; (h) adopting FtM as the export vocabulary.

### Gaps
- No primary source compares these tools head-to-head on US public-records data (liens, parcels, SOS registries).
- Whether nomenklatura's `logic-v2` features could be reused without importing nomenklatura (re-implementing them in SQL) was not checked line by line.
