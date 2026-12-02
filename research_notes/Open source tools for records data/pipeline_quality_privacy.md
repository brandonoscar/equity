# Open-source pipeline, data-quality, lakehouse, privacy and fetch-hygiene tools for the equity records database (late 2026)

Context checked in the repo (2026-12-02): runtime deps are only `duckdb>=1.1`, `pyyaml`, `rapidfuzz`, `pytz`; `requires-python = ">=3.12"` (pyproject.toml). CI has a `no-ai-guard` job (`make noai` -> `ci/check_no_ai.py`, .github/workflows/ci.yml). Fetching is stdlib-only (`src/equity/adapters/http.py`: `urllib.robotparser`, per-host minimum interval, fixed User-Agent, RFC 9309 "unreachable robots = disallow"). Lake = scratch DuckDB -> zstd Parquet at `data/lake/<source_id>/<table>.parquet`, catalog `data/catalog.duckdb` of views only (`src/equity/lake.py`); pushed to a Supabase Storage bucket with plan + finished-part markers for resume (`lake_sync.py`); per-source cadence and mode (rebuild/listing/append) in `config/refresh.yaml` driven by `refresh.py` and GitHub Actions (`nightly.yml`, `refresh.yml`, `lake.yml`); 51 entries under `src/equity/adapters/`. Health/drift: `health_history.py` alerts `went_down`, `row_drop` (>10%), `fields_changed`, `refresh_drop`. Gates: `quality/gates.py` (`provenance_violations`, `invariant_violations`, SQL over `equity.schema.catalog`). Privacy: deterministic pseudonyms in `adapters/record.py`; exact-name-key suppression in `suppression.py` ("Exact rules, no AI"); 0600/0700 perms, action log, retention prune in `security.py`, which says "Encryption at rest is the disk's job."

Method note: GitHub's API was blocked in this session (403 "GitHub access to this repository is not enabled"), so star counts and last-commit dates could not be pulled. Latest-release dates below come from the PyPI JSON API (queried 2026-12-02) and are the activity proxy; licenses come from PyPI metadata and the raw LICENSE files on raw.githubusercontent.com.

## Orchestration: which suit a small team, 1,000+ small sources, incremental loads and asset lineage? Licenses?

### Takeaway
Every orchestrator on the list is permissively licensed (Apache-2.0 or MIT); none is BSL/ELv2/SSPL at the core, though dbt Fusion (not dbt Core) is ELv2. For this repo the best-fitting pieces are libraries, not servers. dlt (Apache-2.0, library) fits the "many small sources, incremental cursor" shape. Dagster (Apache-2.0) is the strongest asset-lineage option but adds a webserver/daemon. SQLMesh or dbt-duckdb would only help the derived-table layer. The current refresh.py + YAML + GitHub Actions design already covers scheduling, so a full orchestrator is optional.

### Cited Findings
- **Dagster**: latest 1.13.31 (2026-11-19), license Apache-2.0, Python >=3.11,<3.15 — [PyPI](https://pypi.org/project/dagster/); LICENSE file is Apache 2.0 — [LICENSE](https://raw.githubusercontent.com/dagster-io/dagster/master/LICENSE). It is a full orchestration platform with scheduling, lineage and a UI. A dagster-dlt integration turns dlt sources into Dagster assets. Caveat: that page is an unvetted comparison site — [modern-datatools](https://www.modern-datatools.com/compare/dagster-vs-dlthub).
- **Prefect**: 3.9.6 (2026-11-30), Apache-2.0, Python >=3.11,<3.16 — [PyPI](https://pypi.org/project/prefect/).
- **Apache Airflow**: 3.4.0 (2026-11-06), Apache-2.0, Python >=3.11 (not 3.15) — [PyPI](https://pypi.org/project/apache-airflow/).
- **Kestra**: no PyPI package (JVM server, YAML flows); repo LICENSE is Apache License 2.0 — [LICENSE](https://raw.githubusercontent.com/kestra-io/kestra/develop/LICENSE).
- **Hamilton** (`sf-hamilton`): 1.90.0 (2026-04-25), Apache-2.0, Python >=3.10.1 — [PyPI](https://pypi.org/project/sf-hamilton/). It is a library: dataflow DAGs built from Python functions, with no server.
- **dlt (data load tool)**: 1.32.0 (2026-10-29), Apache-2.0, Python >=3.10,<3.15 — [PyPI](https://pypi.org/project/dlt/); Apache 2.0 LICENSE — [LICENSE](https://raw.githubusercontent.com/dlt-hub/dlt/devel/LICENSE.txt). dlt has no orchestration or monitoring UI of its own; teams run it inside Dagster assets. Incremental loads need a cursor column, or dlt reloads the whole table — [modern-datatools](https://www.modern-datatools.com/compare/dagster-vs-dlthub); [dev.to ETL guide](https://dev.to/gjdickens/choosing-an-etl-tool-in-2026-34hp). One guide says the managed dltHub platform is priced for larger teams; a small, budget-limited Python team should start with dlt + dbt Core — [dev.to](https://dev.to/gjdickens/choosing-an-etl-tool-in-2026-34hp).
- **Meltano**: 4.4.1 (2026-10-07), MIT, Python >=3.10 — [PyPI](https://pypi.org/project/meltano/). **Singer SDK**: 0.54.9 (2026-10-19), Apache-2.0 — [PyPI](https://pypi.org/project/singer-sdk/).
- **SQLMesh**: 0.236.4 (2026-10-22), Apache License 2.0, Python >=3.9 — [PyPI](https://pypi.org/project/sqlmesh/). Fivetran bought Tobiko Data (the SQLMesh maker) in September 2025, then announced in March 2026 that it would donate SQLMesh to the Linux Foundation — [The New Stack](https://thenewstack.io/fivetran-donates-sqlmesh-lf/?p=22818219).
- **dbt-core**: 1.12.7 (2026-11-12), Apache-2.0 — [PyPI](https://pypi.org/project/dbt-core/). **dbt-duckdb**: 1.11.1 (2026-10-26), Apache-2 (OSI Apache classifier) — [PyPI](https://pypi.org/project/dbt-duckdb/). The Fivetran–dbt Labs merger completed (press release dated June 1, 2026) — [Fivetran press](https://www.fivetran.com/press/fivetran-dbt-labs-complete-merger-to-create-the-data-infrastructure-for-trusted-ai-agents). dbt Core and dbt Fusion "will both continue to be shipped under their current licenses", and Fusion is source-available, not OSI open source. This is from the search summary of the dbt post and was not re-read in full — [dbt blog](https://getdbt.com/blog/fivetran-and-dbt-are-one-company-now-here-s-what-that-means).
- dbt-duckdb incremental models written to Delta/Parquet can break into many small files and keep superseded versions unless maintenance runs. That claim is from a third-party adapter, not dbt-duckdb itself — [search summary, duckrun on PyPI](https://pypi.org/project/duckrun/0.3.13/).

### Inferences
- **Small team, 1,000+ small sources.** The repo already expresses sources as adapters plus YAML cadence rules. A per-source DAG/task model in Airflow or Prefect would add a metadata database and server for little gain. Dagster's asset model maps cleanly onto "one asset per `<source_id>/<table>`": partitioned assets, freshness policies and lineage would replace `refresh.py due/start/finish` and part of `health_history.py`. It needs a daemon, a webserver and a run-storage database, though SQLite works locally. Operating weight, lightest first: Hamilton/dlt/SQLMesh/dbt are libraries or CLIs runnable from GitHub Actions; Dagster can also run as a library (`dagster asset materialize`) without the UI; Prefect needs a Prefect server or Prefect Cloud for scheduling state; Airflow and Kestra are servers (Kestra on the JVM).
- **dlt** plugs into `src/equity/adapters/*` and `lake.py` ingest. It offers declarative incremental cursors (would replace parts of `append` mode and `lake.drop_known`), schema inference with schema-change alerts/contracts (overlaps `fields_changed`), and a DuckDB/filesystem-Parquet destination. Risks: dlt's own state and schema files would duplicate the repo's plan/part markers; resume-across-machines (`lake_sync pull-state`) would have to be redone on dlt's state; and dlt's default HTTP helper does not honor robots.txt the way `adapters/http.py` does (inference, not verified).
- **SQLMesh vs dbt-duckdb.** Both fit only the derived layer (`schema/migrations/V0007__derived.sql`, owner/tax snapshots), not ingestion. SQLMesh's virtual environments and column-level lineage suit a small team. Its governance moved from a startup to Fivetran to the Linux Foundation within six months, so watch for churn. dbt Core remains Apache-2.0; avoid making Fusion-only features a dependency.
- Meltano/Singer: the tap ecosystem targets SaaS APIs, not county ArcGIS/HTML records, so it is a poor fit here.

### Gaps
- Star counts, contributor counts and last-commit dates are missing because the GitHub API was blocked. Adoption figures (stars, downloads) were not collected; pypistats/GitHub should be checked before deciding.
- I found no primary source for whether Hamilton moved to an Apache-incubator PyPI name after 1.90.0 (April 2026 is its newest `sf-hamilton` release).
- Kestra's latest release date and its OSS vs Enterprise feature split were not verified.
- I found no credible head-to-head benchmark of orchestrators for 1,000+ tiny sources; the comparison blogs found were vendor or personal posts.

## Data quality and validation: GX, Soda Core, pandera, Pydantic, dbt tests, Frictionless, whylogs, DuckDB constraints, data contracts, schema-drift detection

### Takeaway
**License alert: Soda Core is now Elastic License 2.0** (PyPI license field "Proprietary"; the LICENSE file is ELv2). That is source-available, not OSI open source. Internal production use is still allowed. Best rules-based, permissive fits for a DuckDB/Parquet repo: datacontract-cli (MIT, YAML contracts that run checks via DuckDB), pandera (MIT), Great Expectations (Apache-2.0, heavier), and plain DuckDB constraints plus the existing SQL gates. whylogs is effectively stale (last release Dec 2024).

### Cited Findings
- **Soda Core**: 4.32.0 (2026-11-25), PyPI license "Proprietary", no OSI classifier — [PyPI](https://pypi.org/project/soda-core/). The repo LICENSE begins "Elastic License 2.0" — [LICENSE](https://raw.githubusercontent.com/sodadata/soda-core/main/LICENSE). Soda's post says the license moved from Apache-2.0 to ELv2. Internal use, including production, is allowed. Restricted: offering it to third parties as a hosted/managed service, circumventing license keys, and removing notices. The page byline says Jan 27, 2026 but its metadata says Nov 30, 2026, and it does not name the first ELv2 version — [Soda blog](https://soda.io/blog/soda-core-license-update-moving-to-elastic-license). A competitor's post claims the switch was in 2023, which conflicts with the blog and is biased — [dev.to](https://dev.to/andreahlert/soda-moved-to-elv2-provero-is-apache-20-42l9).
- **Great Expectations (GX Core)**: 1.25.0 (2026-11-12), Apache-2.0, Python >=3.10,<3.15 — [PyPI](https://pypi.org/project/great-expectations/).
- **pandera**: 0.36.0 (2026-11-10), MIT, Python >=3.10 — [PyPI](https://pypi.org/project/pandera/).
- **Pydantic**: 2.14.4 (2026-11-19), MIT — [PyPI](https://pypi.org/project/pydantic/).
- **Frictionless (frictionless-py)**: 5.21.0 (2026-10-15), MIT, Python >=3.8 — [PyPI](https://pypi.org/project/frictionless/).
- **whylogs**: latest 1.6.4 dated 2024-12-03, Apache-2.0 — [PyPI](https://pypi.org/project/whylogs/). It is statistical profiling, not ML inference, but it is unmaintained by release cadence.
- **datacontract-cli**: 1.2.11 (2026-11-17), MIT, Python >=3.10,<3.15 — [PyPI](https://pypi.org/project/datacontract-cli/).
- Other rules-based validators: **pointblank** 1.3.0 (2026-11-12), MIT — [PyPI](https://pypi.org/project/pointblank/); **cuallee** 0.15.4 (2025-10-07), Apache-2.0 — [PyPI](https://pypi.org/project/cuallee/); **dataframely** 3.1.3 (2026-11-18), BSD-3-Clause (LICENSE "BSD 3-Clause License, Copyright (c) 2025, QuantCo"), Python >=3.11, Polars-based — [PyPI](https://pypi.org/project/dataframely/), [LICENSE](https://raw.githubusercontent.com/Quantco/dataframely/main/LICENSE); **patito** 0.8.6 (2026-02-04), MIT — [PyPI](https://pypi.org/project/patito/); **ibis-framework** 12.0.0 (2026-02-07), Apache-2.0 — [PyPI](https://pypi.org/project/ibis-framework/).
- **dbt tests** ship with dbt-core (Apache-2.0, 1.12.7) — [PyPI](https://pypi.org/project/dbt-core/). A 2026 guide covers incremental-model tests that catch duplicates on DuckDB — [levelup](https://levelup.gitconnected.com/how-to-build-reliable-dbt-incremental-models-late-data-microbatch-and-tests-that-catch-duplicates-804312455456).

### Inferences
- **Where each plugs in.**
  - datacontract-cli: one YAML contract per source/table, run against the Parquet files in CI. It would formalize what `health_history.fields_changed` and `quality/gates.py` do by hand, and is the closest fit for "schema drift detection for upstream sources" in a deterministic, rules-only repo.
  - pandera or Pydantic: validate adapter output rows/frames before export in `lake.py`. Pydantic suits the per-record adapter layer; pandera suits frame-level checks. Each adds a dependency to a deliberately 4-dependency runtime.
  - Great Expectations: covers similar ground with far more machinery (context, stores, data docs). It is likely too heavy for a small team when DuckDB SQL gates already exist.
  - Frictionless Table Schema: could describe the raw CSV/ZIP inputs plus source metadata, overlapping the adapter registry.
- **DuckDB constraints.** `NOT NULL`/`CHECK`/`PRIMARY KEY` in `schema/migrations/V000x__*.sql` cost nothing, but only on materialized tables, not on views over Parquet. Gates stay necessary for the view catalog.
- **Soda Core.** ELv2 permits this project's internal use. It still breaks a strict "OSS-only" rule and would block any future hosted offering of the checks, so prefer datacontract-cli/pandera.
- **No-AI guard.** All validators listed are rules-based. GX, Soda and pointblank have optional LLM/"AI assistant" features in their commercial or newer versions (unverified for each). Check `ci/check_no_ai.py` against their optional extras before adopting.

### Gaps
- Not verified: whether GX Core 1.x and pointblank add LLM features by default or only through extras. The text of the repo's `ci/check_no_ai.py` rules was not inspected.
- WhyLabs' corporate status (the reason whylogs went quiet) was not verified.
- Adoption numbers (stars/downloads) are missing because the GitHub API was blocked.

## Lakehouse, storage and versioning: DuckLake, Iceberg (pyiceberg), Delta (delta-rs), MotherDuck, lakeFS, DVC, Nessie

### Takeaway
DuckLake reached 1.0 (production-ready, backward-compatible) on 2026-04-13. It is MIT-licensed, keeps metadata in a SQL catalog (DuckDB, SQLite or Postgres), inlines small writes, and can register existing Parquet files without copying. It is the most natural upgrade from "Parquet folder + DuckDB views." **License alert: lakeFS is now BSL 1.1**, with production use limited to unmodified, internal use. Iceberg/Delta are Apache-2.0 but heavier. MotherDuck is commercial SaaS, not OSS.

### Cited Findings
- **DuckLake 1.0** was released 2026-04-13 as a production-ready, backward-compatible spec plus the `ducklake` extension in DuckDB 1.5.2 — [DuckDB blog](https://duckdb.org/2026/04/13/ducklake-10); [DuckLake 1.0 post](https://ducklake.select/2026/04/13/ducklake-10/). From the 1.0 post:
  - The catalog can be SQLite, PostgreSQL or DuckDB ("any system that speaks SQL").
  - Data inlining is on by default with a 10-row threshold: small inserts, updates and deletes stay in the catalog until `CHECKPOINT`.
  - Existing Parquet files can be added without a deep copy.
  - Community clients exist for DataFusion, Spark, Trino and Pandas.
  - Limitations: deletion vectors are experimental; geometry file pruning is not implemented; Git-like branching and roles are deferred to 2.0.

  Source: [DuckLake 1.0 post](https://ducklake.select/2026/04/13/ducklake-10/). The repo LICENSE is MIT ("Copyright 2018-2025 Stichting DuckDB Foundation") — [LICENSE](https://raw.githubusercontent.com/duckdb/ducklake/main/LICENSE). MotherDuck offers managed DuckLake 1.0 in preview — [MotherDuck](https://motherduck.com/blog/announcing-ducklake-1-0-on-motherduck).
- **DuckDB** on PyPI: 2.0.1 (2026-11-20), MIT classifier, Python >=3.11 — [PyPI](https://pypi.org/project/duckdb/). The repo pins `duckdb>=1.1`.
- **pyiceberg**: 0.12.0 (2026-09-01), Apache-2.0 — [PyPI](https://pypi.org/project/pyiceberg/). DuckDB 1.4 LTS added Iceberg writes — [linuxiac](https://linuxiac.com/duckdb-1-4-lts-released-with-database-encryption/).
- **deltalake (delta-rs)**: 1.7.0 (2026-11-23), Apache classifier, Python >=3.11 — [PyPI](https://pypi.org/project/deltalake/).
- **lakeFS**: the LICENSE is "Business Source License 1.1", Licensor Treeverse Labs Ltd., Licensed Work "lakeFS 1.87.0". The Additional Use Grant allows production use only of the *unmodified* work, "solely for the internal business purposes of Your organization", and bars offering or hosting it for third parties — [LICENSE](https://raw.githubusercontent.com/treeverse/lakeFS/master/LICENSE).
- **DVC**: 3.67.1 (2026-03-31), Apache-2.0 — [PyPI](https://pypi.org/project/dvc/).
- **Project Nessie**: the LICENSE is Apache License 2.0 — [LICENSE](https://raw.githubusercontent.com/projectnessie/nessie/main/LICENSE).

### Inferences
- **DuckLake fit.** It replaces the hand-built catalog in `lake.py` (`data/catalog.duckdb` views), the per-source snapshot JSONs and `_snapshots/<date>/` listing copies (`refresh.py`), and some of `lake_sync.py`'s part bookkeeping:
  - Snapshots/time travel give the "dated snapshot of each refresh" natively.
  - Inlining helps the `append`-mode RSS polls every 2 hours, which otherwise create tiny Parquet parts.
  - Parquet stays the storage format, so existing files can be registered in place.
  - The catalog database could be the Supabase Postgres already used for storage.
  - Risk: requires DuckDB >=1.5.2 (the repo floor is 1.1). Time travel also conflicts with deletion requests in `suppression.py`: old snapshots keep deleted people unless expired or compacted.
- **Iceberg/Delta** add multi-engine interop the project does not currently need, plus a REST catalog (Iceberg) or log-compaction chores (Delta). Iceberg is lower priority than DuckLake for a DuckDB-only team.
- **Versioning.** lakeFS (BSL, server) is heavy and license-restricted. Plain internal use is allowed, but a modified fork or hosting it for others is not. DVC (Apache-2.0, CLI) suits versioning fixtures and small reference files, not a multi-GB lake. Nessie (Apache-2.0, JVM server) only matters with Iceberg. DuckLake snapshots plus object-storage versioning cover most needs.

### Gaps
- DuckLake encryption support and exact snapshot-expiry semantics were not in the fetched 1.0 post. Check the DuckLake spec before relying on it for deletion-request compliance.
- lakeFS's BSL Change Date and Change License were not read (only the first ~40 lines of the LICENSE were fetched). The lakeFS version that first switched to BSL is not established.
- Release dates for Nessie and lakeFS could not be fetched (GitHub API blocked).

## Privacy and PII: Presidio, scrubadub, pseudonymization, Faker, FPE (ff3), Parquet and DuckDB encryption, age/sops, ARX, OpenDP

### Takeaway
For a deterministic, no-AI repo, the strongest additions are built into tools already in use:
- **DuckDB database encryption** (AES-256-GCM via `ATTACH ... (ENCRYPTION_KEY ...)`, since DuckDB 1.4) for `catalog.duckdb` and scratch databases.
- **DuckDB/pyarrow Parquet modular encryption** for lake files (single footer key in DuckDB; about 2.5x slower).
- **sops** (MPL-2.0) + **age** (BSD-3-Clause) for `config/private/` suppression lists and secrets.

Faker (MIT) or Mimesis (MIT) could generate fixture pseudonyms. **Presidio is ML** (spaCy NER by default) and its docs have moved off Microsoft's domain. scrubadub is stale.

### Cited Findings
**Rules-based / deterministic**
- **DuckDB database encryption**:
  - Added in DuckDB 1.4.0. Defaults to AES with a 256-bit key in GCM mode. Usage: `ATTACH 'encrypted.db' AS enc_db (ENCRYPTION_KEY '...')`.
  - Encrypts the main file, the WAL and temp files. The blog says it does not yet meet official NIST requirements.

  Sources: [DuckDB blog](https://duckdb.org/2025/11/19/encryption-in-duckdb); [ATTACH docs](https://duckdb.org/docs/current/sql/statements/attach). CTR (unauthenticated) must be requested explicitly to prevent silent cipher downgrade — [DuckDB test, Debian sources](https://sources.debian.org/src/duckdb/1.5.1-2/test/sql/attach/attach_encryption_downgrade_prevention.test).
- **DuckDB Parquet encryption**:
  - Register keys with `PRAGMA add_parquet_key('name','key')`; write with `COPY ... (ENCRYPTION_CONFIG {footer_key: 'name'})`; read with `read_parquet(..., encryption_config=...)`.
  - DuckDB reads uniformly encrypted files written by Arrow C++/PyArrow.
  - Per-column keys are "not yet implemented" (error).
  - Reads and writes were about 2.5x slower on TPC-H SF1 lineitem.

  Source: [DuckDB docs 2.0](https://duckdb.org/docs/2.0/data/parquet/encryption.html). **pyarrow**: 26.0.1 (2026-11-03), Apache-2.0, Python >=3.11 — [PyPI](https://pypi.org/project/pyarrow/).
- **sops**: LICENSE is Mozilla Public License 2.0 — [LICENSE](https://raw.githubusercontent.com/getsops/sops/main/LICENSE). **age**: BSD-style 3-clause text ("Redistribution and use in source and binary forms...", Copyright 2019 The age Authors / Google LLC, 2022 Filippo Valsorda) — [LICENSE](https://raw.githubusercontent.com/FiloSottile/age/main/LICENSE).
- **ff3 (mysto/python-fpe)**: 1.0.3 (2026-01-26), Apache classifier and Apache 2.0 LICENSE — [PyPI](https://pypi.org/project/ff3/), [LICENSE](https://raw.githubusercontent.com/mysto/python-fpe/main/LICENSE).
- **Faker**: 40.63.0 (2026-11-20), MIT, Python >=3.10 — [PyPI](https://pypi.org/project/faker/). **Mimesis**: 22.2.0 (2026-09-23), MIT — [PyPI](https://pypi.org/project/mimesis/).
- **ARX** (Java desktop/library for k-anonymity, l-diversity and t-closeness): LICENSE is Apache 2.0 — [LICENSE](https://raw.githubusercontent.com/arx-deidentifier/arx/master/LICENSE).
- **OpenDP** (differential privacy library, rules/statistics, not ML): 0.16.0 (2026-10-06), MIT — [PyPI](https://pypi.org/project/opendp/).

**ML-based or stale (listed separately)**
- **Presidio (ML)**: presidio-analyzer 2.2.366 (2026-10-27), MIT, Python >=3.11,<3.15 — [PyPI](https://pypi.org/project/presidio-analyzer/). Its recognizers use "regex, Named Entity Recognition and other types of logic". NER runs through spaCy, Stanza or Hugging Face transformers, and the engine loads a spaCy model by default. `PatternRecognizer` (regex + context words + validation) is the rules-based part — [Presidio docs](https://presidio.dataprivacystack.org/analyzer/). The old microsoft.github.io/presidio docs now redirect to data-privacy-stack.github.io and then presidio.dataprivacystack.org, and the site links a "Project transition update" that I did not read — [redirect chain observed 2026-12-02](https://microsoft.github.io/presidio/analyzer/).
- **scrubadub**: latest 2.0.1 dated 2023-09-01, MIT — [PyPI](https://pypi.org/project/scrubadub/). Its optional detectors use spaCy/Stanford NER (from memory, not verified this session).
- **DataFog**: 4.12.0 (2026-11-16), MIT — [PyPI](https://pypi.org/project/datafog/). It is marketed as PII detection with NLP/ML options (not verified in detail).
- **anonympy**: last release 0.3.7 (2022-05-01) — [PyPI](https://pypi.org/project/anonympy/). Stale.

### Inferences
- **Where each plugs in.**
  - DuckDB `ENCRYPTION_KEY` covers `data/catalog.duckdb` and the scratch databases in `lake.py`. That moves "encryption at rest is the disk's job" (`security.py`, docs/ops/pii_security.md) to file-level encryption that survives copies and backups.
  - Parquet modular encryption would protect lake files in the Supabase bucket (`lake_sync.py`). It needs DuckDB >=1.4/2.0, key management (sops+age or an environment secret), a single-key design and about 2.5x I/O cost. Encrypting only person-name tables is a reasonable split.
  - sops+age would let `config/private/suppression/*.csv` be committed encrypted instead of git-ignored. That gives versioned, reviewable suppression lists while keeping names private, and pairs with the existing `secrets` CI job.
- **Fixtures.** `adapters/record.py` already pseudonymizes deterministically. Faker/Mimesis with a seed derived from an HMAC of the input would give realistic-looking names/addresses while staying deterministic. That is a quality upgrade, not a necessity.
- **FPE.** ff3 would allow reversible, format-preserving tokens for IDs such as parcel numbers. Unless reversibility is needed, a keyed HMAC is simpler and safer (see Gaps on FF3 standard status).
- **ARX/OpenDP.** These matter only if aggregate statistics or de-identified releases are published. ARX is Java (heavy); OpenDP is a Python library. Neither fits the row-level suppression model in `suppression.py`.
- **No-AI rule.** Presidio's default path conflicts with the no-AI CI guard and with `suppression.py`'s "Exact rules, no AI". At most, its `PatternRecognizer` alone could scan exports for SSN/phone/email leakage, if it can be configured without loading spaCy (not confirmed by docs).

### Gaps
- Not confirmed in docs: whether Presidio Analyzer can run with no NLP engine loaded. The content of Presidio's "Project transition update" (apparent move from Microsoft to a "Data Privacy Stack" org) was not read.
- NIST's current status for FF3/FF3-1 (I recall a 2025 SP 800-38G revision draft dropping FF3-1 after cryptanalysis) was not verified this session. Treat ff3 as a cryptographic risk until checked.
- Whether DuckDB-written encrypted Parquet is readable by pyarrow is not stated in the docs.
- Release dates for sops, age and ARX could not be fetched (GitHub API blocked).

## Web-fetching hygiene: robots.txt parsers, HTTP caching, rate limiting

### Takeaway
Protego (BSD-3-Clause, released 2026-09-21) implements RFC 9309 plus Crawl-delay/Request-rate. Its README reports stdlib `urllib.robotparser` as 75% slower to match and 71% slower to parse, and missing Request-rate/Visit-time/Host. reppy is dead (last release 2019). requests-cache and hishel target requests/httpx, not the stdlib `urllib` used here. pyrate-limiter or limits (both MIT) could replace the hand-rolled per-host interval if needed.

### Cited Findings
- **Protego**: 0.7.0 (2026-09-21), BSD-3-Clause, Python >=3.10 — [PyPI](https://pypi.org/project/protego/). The README says it implements RFC 9309 parsing and URL matching plus Crawl-delay, Request-rate, Visit-time and Host. Both it and `RobotFileParser` support wildcards, length-based precedence, Crawl-delay and sitemaps; only Protego has Request-rate, Visit-time and Host. RobotFileParser is "75% slower" at matching and "71% slower" at parsing on the author's 100-site benchmark. 98 stars — [GitHub README](https://github.com/scrapy/protego).
- **reppy**: last release 0.4.14 (2019-09-16), MIT — [PyPI](https://pypi.org/project/reppy/). Unmaintained.
- **requests-cache**: 1.3.3 (2026-07-03), BSD-2-Clause — [PyPI](https://pypi.org/project/requests-cache/). **hishel** (httpx/RFC 9111 caching): 2.0.0 (2026-11-05), BSD classifier — [PyPI](https://pypi.org/project/hishel/).
- **pyrate-limiter**: 4.6.0 (2026-11-26), MIT — [PyPI](https://pypi.org/project/pyrate-limiter/). **limits**: 5.8.0 (2026-02-05), MIT — [PyPI](https://pypi.org/project/limits/).

### Inferences
- `src/equity/adapters/http.py` uses stdlib `urllib.robotparser`. The stdlib parser lacks `Request-rate` and has historically implemented `*`/`$` and precedence imperfectly relative to RFC 9309 (the Protego README's feature table contradicts that on wildcards, so treat this as unconfirmed). Swapping in Protego is a small, deterministic, pure-Python change (one dependency, BSD-3-Clause). It would let the per-host minimum interval also honor `Request-rate`. Protego only parses; `http.py` would keep its fetch, retry and "unreachable = disallow" policy.
- Caching: the project already stores raw responses gzipped under `data/raw/` and has append/drop_known logic, so a transparent HTTP cache adds little. hishel would fit only if adapters moved to httpx. Conditional requests (ETag/If-Modified-Since) could be added in `http.py` directly.
- Rate limiting: the injectable clock/sleep design in `http.py` is already testable. pyrate-limiter/limits help only with multiple processes sharing a budget (e.g. `lake run --max-parallel 6` hitting the same host).

### Gaps
- No independent test of `urllib.robotparser` against RFC 9309 edge cases was found; the only comparison is Protego's own README.
- Adoption numbers for requests-cache, hishel and pyrate-limiter (stars/downloads) were not collected (GitHub API blocked).
