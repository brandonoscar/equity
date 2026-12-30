# Mentions table — build and lookup benchmark

What `equity.mentions` (the build) and `equity.remote_lookup` (the reader) cost in practice,
measured on a real multi-county Ohio slice. This is piece 3 of `docs/fifteen_sessions.md`:
one big table of every mention, read a few blocks at a time from storage.

See `docs/mentions.md` for the table's columns and physical layout.

## What was built

Ten Ohio sources pulled from the lake into `data/lake` (recorder indexes for Crawford, Gallia,
Knox, Meigs, Noble and Union; parcels for Meigs and Noble; Noble civil judgments; Noble
delinquent taxes), covering all six mention kinds. Downloaded ~313 MB over 8 connections, well
under the 5 GB cap.

Build: **1,482,984 mention rows** in **17 s** (table assembly; writing the three sorted,
block-split copies to disk is separate and one-off).

| kind | rows |
|---|---|
| name | 662,462 |
| document | 377,946 |
| business | 308,446 |
| parcel | 123,030 |
| address | 9,943 |
| case | 1,157 |

Three sort orders written (`value`, `address`, `record`), each hashed into 256 groups of
~20k-row Parquet blocks with a `_map.json` per group. The `address` order holds only the 9,943
address rows, so address lookups read a far smaller copy.

## 200 lookups vs scanning the source files

200 point lookups across all seven lookup kinds. Each was checked against the full in-memory
table: **200 / 200 returned exactly the right rows, zero mismatches.** The reader recomputes the
hash group with the same DuckDB `hash(key) % 256` the build used, reads one group map, and opens
only the blocks whose [min, max] span the key.

Per-kind cost (lookup = read blocks; scan = filter the raw lake parquet for the same key):

| lookup kind | n | median s | median MB | blocks | median rows | source scan s | source scan MB |
|---|---|---|---|---|---|---|---|
| name | 40 | 0.004 | 0.14 | 1 | 1 | 10.4 | 313 |
| business | 30 | 0.004 | 0.14 | 1 | 1 | 10.3 | 313 |
| document | 35 | 0.004 | 0.14 | 1 | 1 | 10.3 | 313 |
| parcel | 35 | 0.005 | 0.14 | 1 | 1 | 10.1 | 313 |
| case | 20 | 0.004 | 0.14 | 1 | 1 | 10.0 | 313 |
| address | 20 | 0.003 | 0.003 | 1 | 1 | 10.5 | 313 |
| record | 20 | 0.005 | 0.18 | 1 | 123 | 9.2 | 313 |

A lookup reads **one block of ~0.14 MB in ~4 ms**; the address order's block is ~0.003 MB.
Scanning the source parquet to answer the same question costs **~10 s and touches all 313 MB**,
because the key is computed (`name_key`, `ident_key`, …) so nothing pushes down. That is roughly
**2,500× faster and 2,000× less data read** per lookup.

Record lookups (the first half of a connection step) returned a median of 123 co-mentioned rows,
up to 3,186 for a hub record, still from a single block.

### Targets

- **Local, under 0.2 s:** met. Median 3–5 ms across every kind.
- **From storage, under 2 s and under 20 MB:** met, measured end to end (see below): 48/48
  storage lookups under both, median 0.59 s / 0.14 MB.
- The `_max` seconds column (~0.9 s, not shown) is the first lookup in each process paying
  DuckDB's one-time Parquet-reader warmup; every later lookup is at the median.

## Two steps of connection

A name lookup, then a lookup on one of the records it named:

1. A name → its **3 records** (two parcels, one recorded instrument) in **5.4 ms, 0.14 MB**.
2. One of those parcels → everything that parcel mentions (its owner name and parcel
   identifiers) in **4.0 ms, 0.18 MB**.

So "who else is tied to this record" is two block reads, ~9 ms and ~0.3 MB total — the path
piece 6 needs. (Values redacted here: the repository is public.)

## Reading straight from storage

The reader has a storage backend (`StoreBlocks`) that fetches a block over plain HTTPS; in the
cloud session the proxy injects the bucket key. With the owner's go-ahead, the `oh1` build was
uploaded once to a scratch `mentions/` prefix in the Supabase bucket (82.5 MB, 1,539 objects, 49
s with 8 connections) and the same lookups were run against it:

| | median | p90 | max | under 2 s | under 20 MB |
|---|---|---|---|---|---|
| 48 storage lookups | 0.59 s / 0.14 MB | 1.08 s | 1.37 s | 48/48 | 48/48 |

So the storage targets hold end to end. A lookup is two HTTPS GETs — the group's `_map.json`,
then one ~0.14 MB block — and the ~0.6 s is almost all round-trip latency, not data; the bytes
read match the local figure exactly. (The test copy stays at `lake/mentions/oh1/`; it can be
deleted anytime.)

The piece asked whether storage can read part of a file. **Supabase storage honors HTTP byte
ranges:** `remote_lookup.probe_range` on a real uploaded block returned `206` with the requested
16 bytes, and a `HEAD` on a lake object returns `accept-ranges: bytes`. R2 (the index backend
option in `config/index_store.yaml`, S3-compatible) honors ranges the same way, though
`r2_store.download` currently fetches whole objects. This design does not depend on ranged reads
— each block is its own small file, so a block read is one whole-object GET of ~0.14 MB — but
ranged reads are available if we later want Parquet row-group reads within a block.

## How to reproduce

```bash
uv run python -m equity.mentions build --sources <oh sources...> --out data/mentions --build-id oh1
uv run python -m equity.remote_lookup --out data/mentions --build oh1 --value "ACME LLC" --kind business
uv run python -m equity.remote_lookup --out data/mentions --build oh1 --record <record id>
```

## Updating one source without rebuilding the rest

The build is two phases. `stage_source` extracts one source's rows to
`data/mentions/<build>/_staging/<source>.parquet`, scanning only that source's lake tables.
`assemble` unions the staged files, adds the hub count, and writes the sorted block copies.

`build --update <source>` re-extracts only the named sources and reuses every other source's
staged Parquet, so the rest is never re-scanned:

| run | re-extracted | seconds | rows |
|---|---|---|---|
| full build (10 OH sources) | 10 | 18 | 1,482,984 |
| update one source | 1 | 11 | 1,482,984 (unchanged) |

The assemble-and-write phase always runs (keys hash across all 256 groups, so a source's rows
scatter everywhere), so the win is skipping the unchanged sources' lake scans — small here, but
it grows with the number and size of the sources left alone.

## A second state

Added North Carolina (Avery recorder) to the existing Ohio build by staging only the new source
(`build --update nc.avery.recorder_index`, the ten Ohio staged files reused):

- add-a-state run: **12 s**, re-extracted **1** source.
- combined table: **1,754,029 rows** — Ohio 1,482,984 + NC 271,045, in one set of blocks.
- an NC lookup returned its row from a single 0.16 MB block in 4 ms, with the record carrying
  its `nc.avery.recorder_index` source — states coexist and route correctly with no code change.

## Open question for the owner

The table keys **every** value (names, businesses, addresses, parcels, documents, cases), not
just names, so a parcel id or a document number is directly findable and the record step reaches
all of them. If the intent was name-only, say so and the non-name kinds come out.
