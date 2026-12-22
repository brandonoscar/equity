# Lake catalog (DuckLake)

`equity.lake_catalog` keeps a small [DuckLake](https://ducklake.select) catalog over the lake's
Parquet parts where they already are, in the Supabase bucket `lake`
(`lake/<source_id>/<table>/<part>.parquet`). Another session attaches one file and queries
lake tables with plain SQL, without the search index pull (about 34 GB). Nothing is copied:
each part is registered with `ducklake_add_data_files`, and queries read it from the bucket over
HTTPS range requests.

DuckLake is DuckDB's `ducklake` extension (MIT, Stichting DuckDB Foundation). `INSTALL
ducklake` downloads it from DuckDB's extension repository, like `httpfs` and `fts`. It is not a
PyPI dependency, so `pyproject.toml` is unchanged. The repo pins DuckDB 2.0.0, which writes
DuckLake spec 1.1.

```bash
uv run python -m equity.lake_catalog build --tables parcel owner_snapshot parcel_assessment \
    judgment court_case case_party            # these tables, every state
uv run python -m equity.lake_catalog build --states WV          # every table of one state
uv run python -m equity.lake_catalog refresh  # the stored scope: add new parts, drop vanished
uv run python -m equity.lake_catalog status   # tables, files, rows, bytes, built/refreshed
uv run python -m equity.lake_catalog sql "SELECT count(*) FROM parcel WHERE source_id = ?" \
    wv.statewide.parcels                      # one read-only query (tsv, --format csv|json)
uv run python -m equity.lake_catalog publish  # upload to the index store (_lake_catalog/)
uv run python -m equity.lake_catalog pull     # another machine: download it (SHA-256 checked)
uv run python -m equity.lake_catalog attach   # print the ATTACH snippet below
```

The catalog file is `data/lake_catalog/lake.ducklake`. `data/` is git-ignored, and the file
must never be committed: its column min/max statistics hold real values from the lake.

## Attach it from SQL

```sql
INSTALL ducklake; INSTALL httpfs;       -- once per machine
LOAD ducklake; LOAD httpfs;
SET GLOBAL parquet_metadata_cache = true; SET GLOBAL enable_http_metadata_cache = true;
ATTACH 'ducklake:data/lake_catalog/lake.ducklake' AS lake (READ_ONLY);
USE lake;
SELECT count(*) FROM parcel WHERE source_id = 'wv.statewide.parcels';
```

From Python, `equity.lake_catalog.connect()` returns a connection set up this way.

**Access.** The parts are read at their Storage object URLs
(`https://<project>.supabase.co/storage/v1/object/lake/...`). In the cloud session the
network proxy adds the credentials, so no key appears in code or in the catalog. Elsewhere,
`connect()` sends `SUPABASE_SECRET_KEY` (when set) as a temporary DuckDB HTTP secret scoped to
the bucket URL. The secret is never written to disk. The S3-compatible endpoint is not used,
because it needs S3 access keys.

**Speed.** `count(*)` and other questions DuckLake can answer from its metadata return at
once. A filter on a column (`source_id = ...`, `parcel_uid = ...`) skips every part whose
min/max cannot match, so a keyed lookup opens only a few parts. A query that reads a column
across the whole table reads that column from every part over HTTPS, which takes minutes for a
national table. For that kind of work, use the search index or `lake_sync pull-parts`.

**Sharing.** `publish` uploads the catalog the way the search index export is shared: to the
store `config/index_store.yaml` names (now the lake bucket), under `_lake_catalog/`, in parts of
at most 40 MB, with a manifest that holds the file's SHA-256. `pull` downloads the parts and
checks the hash. The catalog is tens of MB, so a pull takes seconds.

## Measured (2026-12-22, cloud session, through the proxy)

| Step | Result |
|---|---|
| `build --tables parcel owner_snapshot parcel_assessment judgment court_case case_party --workers 24` | 40,947 parts (478 million rows, 52.5 GB of Parquet) from 1,530 sources in 29 minutes, none skipped |
| `build --states WV` on top of that | 529 more parts (10 more tables) in 63 s |
| `refresh` with nothing new | 37 s (most of it is listing 1,530 source folders) |
| catalog file | 48 MB (about 1.2 KB per part) |
| `publish` / `pull` | 4 s / 3 s |
| `count(*)` of any table | 0.01 s (from metadata) |
| one `parcel_uid` in the national `parcel`, `owner_snapshot`, and a `parcel` x `parcel_assessment` join | 0.16 s, 0.29 s, 0.21 s |
| one state's parcels (`source_id` range, 19 sources, 9 million rows) | 4.9 s |
| a column of every `judgment` part (5,362 parts) grouped by state | 80 s (more DuckDB threads did not help) |

Row counts matched the lake's own `_counts.json` for 440 of 468 parcel sources and 417 of 444
owner_snapshot sources. They matched the local search index (an earlier export) for 292 of 296
parcel sources and 269 of 275 owner sources; the rest changed after that export. Polled court
feeds count only their latest poll in `_counts.json`, so case tables differ there.

## What `build` and `refresh` do

1. List the bucket: each source folder (`<state>.<place>.<dataset>`; `_search_index`,
   `derived`, `archive` and `test.*` are skipped), then each in-scope table folder's parts and
   sizes. The source's `_counts.json`, the lake's own row counts, is kept for `status`.
2. Read every new part's Parquet footer in parallel (`--workers`, default 16). That is one HEAD
   request and one range GET of about 16 KB per part. The footers are cached, and
   `ducklake_add_data_files` registers the parts from the cache, 2,000 parts per transaction.
3. Tables are the lake's own, with the names `equity.schema` defines and the search index
   reads. A table's columns are the schema's columns, plus any other column a part has. A part
   that lacks a column reads it as NULL. A column's type is the schema's type when any part has
   it, otherwise the type most parts have. DuckLake judges each part whose type differs: it
   widens INTEGER to BIGINT, for example, but refuses VARCHAR for DATE. A part it refuses is
   skipped and listed under `status` with the reason. It is tried again on each refresh.
4. `refresh` lists the stored scope again. New parts are added. If a part vanished from the
   bucket, or was rewritten at another size, its table is registered again from scratch
   (DuckLake must read a part to retire it, and a vanished part cannot be read). Each
   `build --tables/--states/--sources` widens the stored scope. `build --fresh` starts over.
   While `build` or `refresh` runs, it holds the file for writing, so readers attach after
   it finishes or use a pulled copy.

`status` gives each table's files, rows (from the footers) and bytes, the build and refresh
times, the scope, the snapshot count, and a `lake_version` (a hash of the registered paths and
sizes). It also gives, per table, the rows the lake's `_counts.json` files report for the
sources registered, beside the rows registered for those sources. The two differ where a source
appends polls or was rebuilt after its counts were written.

## What it is not

- **Not the search index.** None of the search index's tables are here (`names`,
  `name_words`, `leads`, `debtor_owner_candidates`, the matcher's `m_*`, ...). The catalog holds
  only the lake's own rows, as the writer stored them. Use the search index for name search,
  leads and grading.
- **Not deduplicated.** Lookup and provenance tables (`source`, `address`, `fetch_log`, ...)
  repeat across parts, as in `equity.lake`'s views, so use `DISTINCT`. Fact tables keep every
  version of a row, so filter `superseded_at IS NULL` for the current ones.
- **Not a writer.** The lake writer (`equity.lake`, `equity.lake_sync`) stays the source of
  truth. Readers attach `READ_ONLY`, and `sql` takes one SELECT, DESCRIBE or EXPLAIN. Never run
  DuckLake's maintenance on this catalog (`ducklake_expire_snapshots`,
  `ducklake_cleanup_old_files`, `ducklake_merge_adjacent_files`,
  `ducklake_rewrite_data_files`). DuckLake treats registered files as its own, and those calls
  can delete or rewrite them. The bucket's HTTPS endpoint refuses deletes, but a local lake
  would not.
- **Not the whole lake yet.** The whole lake is about 2.0 million parts (286 GB), most of them
  small recorder-index and provenance parts. At the measured rate (about 23 parts a second,
  1.2 KB of catalog per part), registering all of it would take about a day and make a catalog
  of about 2.4 GB. Register the tables a task needs (`--tables`) or a state (`--states`).
