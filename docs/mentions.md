# The mentions table

One row for every time a value — a name, an address, a parcel, a document, a case or a
business — appears anywhere in the lake, with the role it played, the record it came from, the
source and a date. It is the "search across many columns" in one place: find any value, then
step from a record to everything else that record mentions, without scanning whole columns.

This file is the **contract**. Piece 6 ("everyone tied to this debt") and the reader
(`src/equity/remote_lookup.py`) build on the column names and the physical layout below. Treat
the six canonical columns as fixed; the derived columns and the on-disk layout can gain fields
but not lose them.

## The six canonical columns

| Column | Type | What it is |
|---|---|---|
| `value` | VARCHAR | The mention's text as the record carries it: a person or business name (`raw_name`), a formatted address, a parcel id (`parcel_uid`), a document number (`instrument_number`), or a case number. Never normalised — the raw string, for display and for re-deriving the fact. |
| `kind` | VARCHAR | Exactly one of `name`, `address`, `parcel`, `document`, `case`, `business`. `business` is a name whose party is an organisation; `name` is a person. |
| `role` | VARCHAR | The part the value played in its record, lower-case, from the source: for a name, the `instrument_party.role` (grantor, grantee, debtor, creditor, …) or `owner` for a parcel/owner row; for an address, `mailing` or `situs`; for a parcel, `subject`; for a document, its `doc_type`; for a case, `case`. `''` when the source gives none. |
| `record` | VARCHAR | The ref that re-derives the fact, in the repo's citation form (see CLAUDE.md): `source_id:party_id` for a party, `instrument_uid` for a document or case, `parcel_uid` for a parcel, `address_id` for a standalone address. One record can own many mention rows. |
| `source` | VARCHAR | The `source_id` the row came from (e.g. `oh.crawford.recorder_index`). |
| `date` | DATE | The date that best places the mention in time: `recorded_on` for a document/case, else the parcel's or party's `retrieved_at` date, else `NULL`. |

## Derived columns (written, not canonical)

These are computed from the six above and stored alongside them. A reader needs `value_key`
and `n_records`; the rest are for the block map.

| Column | Type | What it is |
|---|---|---|
| `value_key` | VARCHAR | The normalised lookup/sort key. For `name`/`business`: `name_key(value)` (upper-case name words, letters and digits only, sorted, stop-words and generational suffixes dropped — the matcher's key, `equity.matching.resolve`). For `address`: `street_norm(line1) \| zip5` (same as `review.street_norm`). For `parcel`: `parcel_uid`. For `document`/`case`: the number upper-cased and stripped to letters and digits. Empty keys are dropped. |
| `n_records` | BIGINT | How many distinct records share this `value_key` within its kind — the **hub count**. One address carried 6,333 names in the index; a reader uses `n_records` to stop at a hub instead of returning 42,452 rows. |
| `party` | VARCHAR | The resolved entity the row belongs to, in the repo's citation form `source_id:party_id`, for a `name`, `business` or party-`mailing`-address row; `NULL` for `parcel`, `document`, `case` and `situs` rows, which belong to no party. It is what lets a connection go **two steps precisely**: a `value_key` lookup groups every party that shares a name, so stepping on `value_key` alone over-connects same-named strangers; `party` names the one entity, so a reader can take only that entity's records (its rows' `record`s) to the second step. Piece 6 (PR 346) uses it; without it the connection stops at one step. |

## Physical layout

The table is written **three times**, once per sort order, so that each way we search reads a
sorted column (cheap) instead of scanning (expensive):

- `value` — every row, sorted by `value_key`. Serves a lookup of any name, business, parcel,
  document, case or address string. (The spec called this "by name"; it is generalised to
  every value so a parcel or a document number is directly findable, not only reachable through
  a record. See the decision note below.)
- `address` — the `address` rows only, sorted by `value_key`. A convenience/performance copy so
  "everything at this address" and address-range scans never read name blocks.
- `record` — every row, sorted by `record`. Given a record ref, read every value it mentions —
  the second step of a two-step connection search (value → records → their other values).

Within each sort order the rows are **split into 256 groups by hash** of `value_key` (for
`value`/`address`) or of `record` (for `record`): `group = hash(key) % 256`, zero-padded to
three digits. A lookup computes the group from its key and never touches the other 255.

Within a group the rows are written in **blocks of about 20,000 rows**, each block its own
Parquet file, so a reader downloads only the blocks it needs:

```
mentions/<build>/<order>/<ggg>/<bbbb>.parquet     order in {value, address, record}
mentions/<build>/<order>/<ggg>/_map.json          one group's block map
mentions/<build>/_manifest.json                   orders, group count, block size, row totals
mentions/<build>/_staging/<source>.parquet         one source's extracted rows (build cache)
```

Each source's rows are cached under `_staging/` as they are extracted, so one source can be
re-extracted (`build --update <source>`) and the build reassembled without re-scanning the
others. A reader ignores `_staging/`; it is a build detail, not part of the lookup layout.

The **block map** (`_map.json`) lists, per block, its lowest and highest key and its row count:

```json
{"order": "value", "group": "042", "key": "value_key", "block_rows": 20000,
 "blocks": [{"block": "0000", "min": "AABLE JOHN", "max": "ACME LLC", "rows": 20000}, ...]}
```

A reader for key `K` in order `value`: `group = hash(K) % 256` → fetch that group's `_map.json`
→ keep blocks where `min <= K <= max` → download only those `<bbbb>.parquet` → filter rows to
`value_key = K` (exact) or `value_key LIKE K || '%'` (prefix). Because a block is ~20k rows and
a few hundred KB, a point lookup reads one or two blocks — well under the 20 MB target.

## What becomes a mention

Drawn from the lake tables (`equity.matching.resolve` uses the same ones), leaving out sources
marked restricted (`config` restricted flag):

| kind | from | value | role | record | date |
|---|---|---|---|---|---|
| `name` | `party` (`party_kind` ≠ org) joined to `instrument_party` | `raw_name` | `instrument_party.role`, else `owner`/`party` | `source:party_id` | party `retrieved_at` |
| `business` | `party` (`party_kind` = org) joined to `instrument_party` | `raw_name` | role as above | `source:party_id` | party `retrieved_at` |
| `address` | `address` (referenced by a party as mailing, a parcel as situs) | `line1 [line2] city state zip5` | `mailing` / `situs` | `address_id` | — |
| `parcel` | `parcel` | `parcel_uid` (and `parid_raw`) | `subject` | `parcel_uid` | `retrieved_at` |
| `document` | `instrument` | `instrument_number` | `doc_type` | `instrument_uid` | `recorded_on` |
| `case` | `instrument` whose `book_type`/`doc_type` names a court case, or a court/judgment source | case number | `case` | `instrument_uid` | `recorded_on` |

A party with several roles yields one mention row per role, so "each time a name appears with
its role" is literal. A value that appears in many records appears in many rows; `n_records`
carries the hub size so a caller can cap.

## Decision for Brandon

- The spec said three copies "sorted by name, by address and by record." I generalised the
  name copy to **every value**, so a parcel id, a document number or a business is directly
  findable in the `value` order, not only reachable through a record. If you want the first
  copy restricted to person/business names only (smaller, but parcels/documents then reachable
  only via `record`), say so and I will split it.
- `case` coverage depends on each source carrying a court-case number; Ohio recorder data
  rarely does, so in the Ohio build `case` rows come mainly from the civil-judgment sources.
