---
name: search-index-ops
description: Build, refresh, compact, benchmark, export and pull the equity search index (data/search_index.duckdb) - which command, in what order, how long, and how much disk. Use when the index is missing, stale, slow, or another session needs it.
---

# Search index operations

| Goal | Command | Notes |
|---|---|---|
| Everything, unattended (for a scheduled task) | `uv run python -m equity.search_index refresh` | pulls if there is no local index, builds, loads matcher output and supplements, checks the watchlist, then compacts and exports only if something changed; stops below 3 GB free |
| Get the shared index (fastest) | `uv run python -m equity.search_index pull` | replaces the local file; downloads about 34 GB of billed egress, so only when the task needs the index. Skips the download when the local file already is the current export (`--force` to override); `--cache data/search_index_parts` on a machine that keeps its disk reuses unchanged parts (about 34 GB more disk) |
| Index more states | `uv run python -m equity.search_index build --remote --states NY FL --workers 8` | re-indexes only changed sources; ~260 bytes per name of disk |
| After any build | `uv run python -m equity.search_index compact` | sorts lookup tables (3x faster), stores the `STORED_VIEWS`, leads and judgments, and the row locators the keyed lookups use (`--only locators` just those) |
| Re-sort or rebuild one table | `uv run python -m equity.search_index compact --only addresses` | `--only word_edits` rebuilds the one-edit word table from `word_sounds` |
| Measure | `uv run python -m equity.search --bench 60` | name/record recall, as written and with one typo, p50/p95 |
| Share | `uv run python -m equity.search_index export` | sorted Parquet parts in a new folder under `_search_index/` in the lake bucket, the manifest switched last; refused when the shared index has sources or rows this one lost (`--accept-losses` only on the owner's word). Never delete the last export's folder unasked |
| Rows a removed source left | `uv run python -m equity.search_index leftovers` | read-only |
| Status | `uv run python -m equity.search_index status` | read-only |

- One writer at a time (DuckDB): while build/compact runs, MCP queries wait or fail on the
  lock. Run builds when nobody is querying.
- `compact` sorts each table through Parquet in key-range chunks (`sort_table`): peak extra
  disk is one compressed copy of the largest table (`names`, about 5 GB at 173M names).
- Disk: check `df -h .` first. `export` frees each table's Parquet after upload and `pull` loads
  one table at a time, so neither needs twice the index. The whole lake (662M names on 2026-12-24) is about 145 GB (docs/search.md, "Size"): build by state.
- A `pull` cut off part-way: run it again, it goes on where it stopped. The stored tables after the
  download take over two hours on 4 CPUs.
- Time the lookups: `uv run python -m equity.search_timing --out data/derived/search_timing/x.json`
  (`--against` an earlier file compares the answers too).
- A layout change bumps `INDEX_VERSION` in `src/equity/search_index.py`; the next build then
  re-indexes every source.
- `data/catalog.duckdb` is a different file (`equity.lake`'s views): never point the search
  index at it.
