# Search and queries

Three pieces, all deterministic (fixed rules, no models), all under permissive licenses:

| Piece | What it is | License |
|---|---|---|
| `equity.search_index` | One local DuckDB file (`data/search_index.duckdb`; not `equity.lake`'s views catalog) indexing the lake: names, owners, parcels, values, documents, cases, businesses, addresses | this repo |
| `equity.search` | Name and address search over the catalog, every hit scored by a named rule and listed with its links | this repo |
| `equity-search` MCP server (`.mcp.json`) | [mcp-server-motherduck](https://github.com/motherduckdb/mcp-server-motherduck) 1.1.1 over the search index, read-only, so any Claude session can run SQL against it | MIT |

## Build the catalog

```bash
uv run python -m equity.search_index build --remote          # every built source in object storage
uv run python -m equity.search_index build                   # or the local data/lake
uv run python -m equity.search_index build --remote --states OH NY --workers 8
uv run python -m equity.search_index compact                 # sort the lookup tables (faster)
uv run python -m equity.search_index compact --only addresses # re-sort one table
uv run python -m equity.search_index status
uv run python -m equity.search_index leftovers        # rows of sources the index no longer lists
uv run python -m equity.search_index export            # share: sorted Parquet parts in storage
uv run python -m equity.search_index copy-index        # once: lake bucket -> config/index_store.yaml
uv run python -m equity.search_index pull              # another machine: load the shared index
                                                       # (skipped if already current; --cache DIR
                                                       # reuses unchanged parts; ~34 GB billed)
uv run python -m equity.search_index refresh           # all of it, unattended: pull if missing,
                                                       # build, compact and export when changed
```

`export` writes every table, sorted by its lookup key, as zstd Parquet parts of at most 40 MB
under `_search_index/` in the store `config/index_store.yaml` names (the Supabase lake bucket,
which takes 50 MB per object and bills egress, or a Cloudflare R2 bucket, which does not;
`equity.r2_store`), with a manifest of the source versions it holds, including the matcher
tables (`m_*`), and each part's SHA-256. `copy-index` moves an export from the lake bucket to
the configured store once, adding the hashes. Each table's local copy
is deleted once uploaded, and `pull` loads one table at a time, so neither needs twice the
index's disk. `pull` downloads them and loads a fresh local index, so the
data and cross-linking sessions can search without rebuilding; a later `build --remote`
re-indexes only the sources that changed since the export. A `pull` that is cut off goes on
where it stopped when run again: the tables already loaded are not downloaded again, and the
stored tables keep the states they finished (`_pull_state` in the half-loaded
`data/search_index.pull.duckdb`).

**An export never replaces a better one by accident.** Its parts go into a folder of their own
(`_search_index/export-<time>/`), are listed back and their sizes compared, and the manifest names
that folder last: until then, or if the export stops, a `pull` gets the last export whole. The last
export's files stay in storage (about 34 GB; deleting them is the owner's call). `export` is
refused, before anything is uploaded, when the shared index has a source this one lacks (unless it
was dropped because its folder is gone, below), when a source has none of its rows left, or when a
table has over 5% fewer rows; `--accept-losses` overrides, on the owner's word. `pull` checks each
part's SHA-256 (a damaged one is downloaded once more, then refused) and each table's row count.
`refresh` stops when the shared index cannot be read, where it used to build a new one from
scratch. Parts are named by their content (`data_0-<hash>.parquet`), so a checkout from before
2026-12-28 cannot pull an export in a folder: it stops at the first part, and its index is left as
it was. Just before the manifest is switched it is read again: an export another machine finished
meanwhile is not replaced by one that lacks what it has. When an export is refused or cut off,
`refresh` notes it beside the index (`data/search_index.unshared`) and tries again next time,
returning 1 until the changes are shared.

**How long a pull takes** (the 2026-11-28 export, 4 CPUs, 16 GB of memory, 2026-12-24): 19
minutes to download and load 33.6 GB of Parquet (845 parts), then the stored tables, which the
export does not carry and every machine works out for itself:

| Stored table | Time | Before |
|---|---|---|
| `debtor_owner_candidates` | 16 min | stopped after 10 min on New York alone (now about 1 min) |
| `parcel_equity` | 8 min | unchanged |
| `parcel_facts` | 20 min | out of disk with 13 GB free |
| `ownership_periods` | 8 min | unchanged |
| `chain_facts` | 8 min | out of disk with 12 GB free, on Illinois |
| `bankruptcy_facts` | not finished | still runs out with 11 GB free (needs a fix in that module) |
| `leads` | about 80 min (estimate: 9 chunks took 11 min) | unchanged |
| judgments, trust facts, locators | 9 min (judgments for the eight states with leads) | locators are new |

The loaded file is 60 GB with locators (49 GB of tables before the stored ones).

`--workers` fetches that many sources at once (each into local Parquet of only the columns
the index needs, deleted after) while one writer indexes them: Delaware's 14 sources take
3.3 minutes with 8 workers, 8.5 serially.

**Size.** The shared index takes about 220 bytes per party name, everything included. On
2026-12-24 the lake held 3,472 finished sources with 662M names; the index lacked 2,610 of them
(402M names, and 1,184,878 of the 1,674,578 judgments). A sample of 60 missing sources (8.8M
names), indexed and compacted in five small files on that machine:

| Kind of source | Names in the sample | Bytes per name | Index and compact, per million names | Missing names | Estimated size |
|---|---|---|---|---|---|
| Recorder and lien indexes | 2.0M | 200 | 26 s | 219.2M | 43.8 GB |
| Parcels | 1.8M | 316 | 33 s | 41.5M | 13.1 GB |
| Courts | 1.2M | 136 | 21 s | 35.8M | 4.9 GB |
| Businesses and licenses | 1.9M | 260 | 27 s | 78.5M | 20.4 GB |
| Other lists | 1.8M | 95-118 | 15 s | 27.0M | 2.9 GB |

So a full index is about **145 GB** (60 GB now and 85 GB more; the national stored tables grow
too, by an amount the sample cannot show), and its export about 80 GB at today's ratio. Indexing
the missing sources is about 3 hours of work at the sample's rate, before the stored tables and
the download. The download can be the longer part: eight small court sources in the sample are
stored as 5,000 to 12,000 Parquet files each (65,000 files for about 0.4M names, against 4,000
for the other six), and storage served 30 to 50 files a second. Merge those parts in the lake
first.

**One index or a split** (recommendation, 2026-12-25; the owner decides):

1. **Add the 43 missing sources that hold judgments first.** All 1,184,878 missing judgments are
   in 3.1M names, about 0.4 GB: the index stays the size it is.
   `docs/judgment_load_plan.md` has the sources, hours, cost and undo (2026-12-30: 62 sources,
   1,828,430 judgments).
2. **Then one full index, built on one machine with about 250 GB of disk, exported in slices**:
   one per state and one for the national sources (`us.*`). A session pulls its state and,
   when it needs them, the national lists. A cloud session has about 60 GB of disk, so it cannot
   hold the full index. Estimated size on disk: New York 25 GB, national 18 GB, Florida 14 GB,
   Texas 11 GB, Ohio 9 GB, Illinois 7 GB, Pennsylvania 7 GB; 46 of 53 slices are under 5 GB. What a
   slice loses: the same name in another state. That question goes to the full index.
3. **Export the stored tables too**, so a pull stops after loading instead of spending over two
   hours working out what the build machine already has.

| Cost (list prices, 2026-12-25) | Today | Full, one file | Full, in slices |
|---|---|---|---|
| Download per pull | 34 GB | 80 GB | Ohio 5 GB, New York 14 GB, national 10 GB |
| Supabase, per pull past the plan's 250 GB a month ($0.09/GB) | $3.02 | $7.20 | $0.45 to $1.30 |
| Pulls a month inside the 250 GB | 7 | 3 | 17 or more |
| Cloudflare R2, per pull | $0 | $0 | $0 |
| Keeping the export: Supabase ($0.0213/GB a month) / R2 ($0.015) | $0.72 / $0.50 | $1.70 / $1.20 | same as one file |

The 250 GB is shared with everything else the project downloads.
[Supabase egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress),
[Supabase storage](https://supabase.com/docs/guides/storage/pricing),
[R2](https://developers.cloudflare.com/r2/pricing/). The build machine is not priced here.

A source is re-indexed only when its version changed (the `_state.json` bundle remotely, the
part markers locally), so `build` is cheap to re-run. A source is dropped only when its folder is
confirmed gone (storage lists nothing under it): one that could not be read, is being built again,
or whose Parquet is not there (`_offloaded`) keeps its rows, and the log says so. When more than 2%
of the sources (at least 5) look gone at once, none is dropped. A drop clears every table with a
`source_id`, and the addresses and words only that source used, and is noted in `dropped_sources`;
`compact` then stores the leads again. The matcher's tables (`m_*`) are per state, not per source:
they change with the state's next match. `leftovers` lists rows of unlisted sources (the 2026-11-28
export has none; 2.4M of its 134M addresses are of no record, and lead nowhere; 1 to 3 minutes). Each source is replaced in one transaction. The file (`data/search_index.duckdb`, git-ignored)
is written in DuckDB's v1.5 storage format so the MCP server, which pins its own DuckDB, can
open it.

### One county without the 34 GB pull (`equity.county_index`)

```bash
uv run python -m equity.county_index plan "Butler, PA"    # sources, files and GB; downloads little
uv run python -m equity.county_index build "Butler, PA"   # or 42019, or pa.butler
uv run python -m equity.search --db data/county/pa.butler.duckdb "NAME"
```

The same tables, keys, rules and leads as the shared index, holding the sources registered in the
county and its cities, and the county's own parts of a statewide source built by county
(`ny.statewide.parcels`). `--with <source>` adds one whole. No matcher output is loaded.

Its `county_index` table names every source it holds or leaves out, and why. Three notes matter:

| Note | Meaning |
|---|---|
| `NOT WHOLE: ...` | storage lists fewer files than the source's build counted, or a statewide source's parts for this county hold another county's parcels, or some of its files are in no county's plan |
| `an earlier copy: ...` | the rows are from an earlier build: the source could not be read this time |
| not held | statewide or national, never loaded, unfinished, or without its files |

The build prints the ones it should hold and does not hold whole as `MISSING`, and ends with 1.
Every search of such a file says that it holds one county, so nothing found there means "not in
these sources", never "no".

| County (2026-12-30, 4 CPUs) | Sources | Download | Index | Time |
|---|---|---|---|---|
| Butler, PA | 9 | 0.43 GB, 26,562 files | 193 MB | 27 min, the bucket busy |
| Westchester, NY | 5 | 1.03 GB, 33,005 files | 569 MB | 21 min |

The bucket answers 429 and 500 above about 8 to 40 files a second, so the count of files sets the
time. A build goes on where it stopped, and a second one reads only the sources that changed.
`--max-gb` (2) refuses a larger one. Build it once and hand the file on (Butler's downloads in 6
seconds):

```bash
uv run python -m equity.lake_sync push-dir <a folder holding only that file> derived/pilots/pa-butler
uv run python -m equity.lake_sync pull-dir derived/pilots/pa-butler data/county
```

It holds names, so it stays private, and `search_index export` refuses to publish one.

### Adding sources without rebuilding it

`equity.index_additions` reads only the sources asked for from the lake and publishes them beside
the shared export as an *addition*. It needs a few GB of disk, and no pull. A `pull` loads the
export, then the additions: a source read again replaces the one from before. The leads and other
stored tables are worked out by the pull, so they cover the added sources; the matcher's output is
not in an addition.

```
uv run python -m equity.index_additions plan --judgments    # what is new or changed, size, cost
uv run python -m equity.index_additions build --judgments   # into data/index_additions.duckdb
uv run python -m equity.index_additions publish             # needs the owner's yes
uv run python -m equity.index_additions undo                # take the last one back (same)
```

Name other sources with `--only`. `judgment-index.yml` does this three times a week once the owner
switches it on ([the load plan](judgment_load_plan.md)).

## Search

```bash
uv run python -m equity.search "JOHN A SMITH" --state OH
uv run python -m equity.search "ACME HOLDINGS LLC" --kind org --json
uv run python -m equity.search --show <source_id>:<party_id>
uv run python -m equity.search --address "123 Main St" --zip 43215
uv run python -m equity.search --network <source_id>:<party_id> --hops 2
uv run python -m equity.search --parcel 39049-010-001234       # or the county's own id
uv run python -m equity.search --bench 60
```

`--parcel` shows each source's record of a parcel (situs, latest value, homestead), its
owners, and every document recorded against it with its parties (`instrument_parcels`:
deeds, mortgages, liens, lis pendens). `value_summary` lists every value the index holds for
the parcel, each with its basis, source and year: each source's latest `appraised` and
`assessed` value, and the stated price (`sale_price`) of each deed that conveys this parcel
alone. Per basis it gives the count, low, high, average and spread (high minus low). Bases are
never mixed, and no value is adjusted, converted or indexed. `acres` is the acreage each
geometry source states (`parcel_acres`, from `parcel_geometry`; empty in
the shared index of 2026-11-28, because a build with several workers did not fetch it: a source
has it once it is indexed again).

`context` (`equity.parcel_context`, `docs/definitions.md` "Parcel context") is what loaded
listings and parcel points say around the parcel, never a ranking input: `listings` by kind
(`rental_registry`, `short_term_rental`, `building_permit`; which sources are which:
`config/parcel_context.yaml`), each with its count, the sources searched in the parcel's
county, first and last date as printed, listings per year, the sum of printed job values, and
the listings with their number, date column and parties (a party with an owner's name key is
marked: a lead); `nearest`, the `k` nearest other parcels by point with distance and owners
(`--nearest K`, default 5, out to 2,000 m); and `not_computed` (adjacency and a landlocked
check: no parcel polygons or road layer are loaded). `--show` adds `listings_same_name`:
permits and registrations anywhere naming the same name key (leads), and
`exempt_org_same_name`: organizations the IRS Exempt Organizations Business Master File
(`us.irs.eo_bmf`) lists under the same name key, with the EIN (`sos_id`) and exemption status
as the file prints them (a lead that the obligor may be a recognized tax-exempt
organization; what that means is the buyer's call). Fact sheets (version 6) carry both per
lead. The address table the
`situs_address` listings come from, `listing_sites`, is stored by `compact` and `pull`
(`compact --only listing_sites` rebuilds just it); the points and numbers are supplements,
loaded by the next `build`.

`values_by_year` is the parcel's whole value history, newest year first: one row per value
with its `basis` (`appraised`, `assessed`, `appraised_land`, `appraised_improvement`,
`sale_price`, or a `value_estimate`'s own basis), `source_id`, `year` and `year_of` (`tax_year`
for a roll value, `sale_date` or `as_of` otherwise), `dated`, `provider` and `source_field`
(the lake column the value is; a deed price also has its `ref`). It reads `v_value_history`
(every roll year, land and improvement values, a period's stated sale price, value
estimates) and adds the stated price of each one-lot deed. `value_summary.latest_year` gives,
per basis, that basis's latest year with its `count`, `sources`, `low`, `high` and `spread`
across sources (`docs/definitions.md`, "Value history"). Thresholds on a spread belong in a
saved search.

Each owner in `--parcel`, and the party itself in `--show`, carries `trust_facts`: what its
printed name states about a trust (`trust_name`, `trust_revocability`, `trust_date`), each
with the text read (`printed`) and `source_field` (`party.raw_name`); empty when the name
prints none (`docs/definitions.md`, "Trust facts"). Fact sheets list them per parcel as
`owner_trust_facts`, beside `values_by_year` and `value_latest_year` (sheet version 3).

`--network` walks a party's links outward, breadth first: parcels and their other owners,
documents and their other parties, cases, businesses and their officers, parties at the same
address, and the same name in other sources. Edges are labelled (`owns`, `party_to:<role>`,
`in_case:<role>`, `role:<role>`, `co_owner`, `co_grantee`, `same_address`, `same_name`).
`co_owner` joins two owners of record of one parcel and `co_grantee` two grantees of one
DEED: what the records print (shared title), not a relationship. `same_address` and
`same_name` are leads, not established identity.

Names are compared on the matcher's `name_key` (upper-case words, punctuation and
JR/SR/AND/TR... dropped, de-duplicated, sorted), so "Smith, John A." and "JOHN A SMITH" are the
same key. Rules, best first:

| Rule | When | Score |
|---|---|---|
| `exact` | same name_key | 1.00 |
| `all_words` | every query word is in the name, plus 1–2 more | 0.95 / 0.90 |
| `typo` | same word count, every query word but one is in the name, and that one is one edit (a letter dropped, added, changed, or two swapped) from a name word; 4+ letters | 0.88 |
| `initial` | all query words but one are in the name, that one is an initial of a name word (or the reverse), and every full name word is accounted for | 0.85 |
| `sounds_like` | every query word is in the name or has the same Soundex code and Jaro-Winkler similarity of at least 0.80 with a name word (3+ letters), word counts within one | 0.82, less 0.03 for an extra name word |
| `joint_name` | the record names several people (`SMITH JOHN R & MARY ELLEN`), has three or more words that were not typed, and one of its people, alone or with the surname at the record's start or end, has every word typed plus at most two; never for a company | 0.86, less 0.01 for each word not typed |
| `similar` | each query word's best Jaro-Winkler match among the name's words, averaged, is at least 0.90, and the word counts differ by at most one | 0.80 × similarity |

**Written another way** (`equity.name_spellings`). `name_key` splits a word at every character
that is not a letter or a digit, so O'BRIEN is `BRIEN O`, L.L.C. is `C L` and MUÑOZ is `MU OZ`,
and none meets OBRIEN, LLC or MUNOZ. The matcher links records by that key, so it stays; search
reads the question in the other ways a record may be written instead, which needs no new column
and no rebuilt index. Each hit says what was changed (`change`, printed as "read as: BILL ->
WILLIAM"):

| Rule | The record is written | Score |
|---|---|---|
| `accent` | without the accents typed, or with one or two that were not | 0.97 |
| `joined_word` | as one word or as two: OBRIEN and O'BRIEN, MCDONALD, DELACRUZ, VAN DYKE, SMITHJONES | 0.96 |
| `company_form` | with the same legal form in other words: LLC, L.L.C., LIMITED LIABILITY COMPANY | 0.96 |
| `abbreviation` | with a word cut short or in full: WM, CHAS, PROPS, MGMT, NATL, 1ST | 0.93 |
| `nickname` | with an equivalent given name: BILL for WILLIAM | 0.90 |
| `other_form` | with another legal form or none (ACME LLC, ACME INC): it may well be another company | 0.80 |
| `fewer_words` | without a middle word of the three or four typed: the first and last stay, as one of them is the surname | 0.74 |

One or two extra words in the record cost 0.05 each, an initial typed for a name 0.05, and each
change after the first 0.03; the least certain change names the rule. A record must bear the rule
out as printed: JOHN C L SMITH is not JOHN SMITH LLC. A hit is a lead whatever its score.

`uv run python -m equity.search_benchmark` asks for 34 made-up names written another way, each
with a least score and namesakes that must rank below it; `--db FILE --real 15` asks the index at
hand for its own names, written another way, and prints how many come back in the first ten and
how long that took (no name is printed). On the 2026-11-28 index (273M names, 4 CPUs,
4 GB), 177 names asked for in eleven other ways and as written: 159 in the first ten, against 91
before; the other 18 match too, behind ten or more records spelled exactly as asked. The median
search took 1.9 to 3.3 s by kind of change, against 1.2 to 3.5 s before.

Candidates come first from every name holding all the query's words in some form: the word,
an equivalent given name, an indexed word with the same Soundex code and Jaro-Winkler
similarity of at least 0.85 (`word_sounds`; American Soundex as a SQL macro), or an indexed word
one edit away (`word_edits`: every word of 4+ letters stored under itself and each one-letter
deletion of it, so a query word's own deletions meet it there; the symmetric-delete method,
implemented here in SQL). A dropped letter that changes the Soundex code (MAIA for MARIA) is
still found.
That list is not capped, so a typo in "ROBINSON" among 111,000 Robinsons still finds the right
one. Only when it finds fewer than 50 names does search add the capped lists: names with one of
the query's two rarest words, or a word that sounds like one of its two longest.
Registered businesses are searched alongside parties: their refs read
`<source_id>:business:<sos_id>` and `--show` lists officers, agents and members. Each hit lists
parcels owned (with the latest value), debts and amounts, documents, cases and business roles;
`--show` lists them in full with same-name parties in other sources. A same name in two sources
is a candidate, not a match: linking is the matcher's job (address and ZIP rules).

Address search standardizes the street with the matcher's `street_norm` (USPS Publication 28
words: STREET → ST and so on) and finds parcels at that situs and parties whose address it is,
including addresses kept as one unsplit line. The question may be a whole address on one line
(`equity.address_lines`): `--address "8 Main Street, Springfield, OH 45501"` is read as its
street, city, state and ZIP. With a ZIP, the street and ZIP decide, because a post office's city
is often not the record's; without one, the city must be the same. Each source's `street_key`
was written under the spelling rules of the day it was indexed (BRANCH was once kept, and is now
BR), so a street is looked up under every spelling it may be stored as and compared in one, which
needs no rebuilt index. When no record gives the unit asked for (APT 2), the building's records
answer. `notes` in the answer says so, and names a list that was cut at the limit.

Most sources do not say whether a party is a person or a company (`unknown`: about 72% of the
stored names, against 0.4% marked `person`), so `--kind person` leaves out only parties known to
be another kind, and each hit shows its own.

**Questions asked of the real index.** 316 questions made from stored records of 38 states were
asked on 2026-12-29, and each answer was checked against the stored rows. What they missed, and
now find:

| Asked | Found before | Found now |
|---|---|---|
| a whole address on one line | 0 of 14 | 14 of 14 |
| an address with a unit no record gives | 0 of 14 | 14 of 14 |
| a street spelled out, with its ZIP or city | 26 of 28 | 28 of 28 |
| the first person of a joint record | 8 of 15 | 12 of 15 (the other 3 asked for part of a bank's name or a first name alone) |

### Measured

`uv run python -m equity.search --bench 60` samples real indexed names, searches each as
written and with one typo (a letter dropped from the longest word), and reports how often the
sampled name and record are in the top 10. On the Delaware index (818k names), after `compact`:

| Query | Recall in top 10 | Median | 95th percentile |
|---|---|---|---|
| as written | 1.00 | 0.23 s | 0.55 s |
| one typo | 0.95 | 0.20 s | 0.42 s |

Before `compact` the median was 0.63 s: sorting the lookup tables lets DuckDB skip blocks.

On Ohio, Kentucky and Louisiana (81 sources, 13.5M names, 2.7 GB), 80 sampled names:

| Query | Name in top 10 | Record in top 10 | Median | 95th percentile |
|---|---|---|---|---|
| as written | 1.00 | 0.79 | 0.62 s | 1.18 s |
| one typo | 0.94 | 0.75 | 0.65 s | 1.15 s |

On 16 states (OH KY LA FL TX PA NC IL MI WI MN GA MD VA AZ CO: 457 sources, 152M names,
48.7 GB after `compact`), 60 sampled names:

| Query | Name in top 10 | Record in top 10 | Median | 95th percentile |
|---|---|---|---|---|
| as written | 1.00 | 0.82 | 1.00 s | 1.61 s |
| one typo | 0.98 | 0.78 | 0.83 s | 1.56 s |

Every built source (864 sources, all states, 272.7M names; 48 GB after `compact`), 60 sampled
names:

| Query | Name in top 10 | Record in top 10 | Median | 95th percentile |
|---|---|---|---|---|
| as written | 1.00 | 0.75 | 1.21 s | 2.64 s |
| one typo | 0.97 | 0.70 | 1.18 s | 2.25 s |

Read-only connections cap DuckDB's memory at 4 GB (`EQUITY_DUCKDB_MEMORY`), because agents run
several searches at once and each DuckDB otherwise caches up to 80% of RAM. Point lookups read
the big tables (names, addresses, instruments) by literal keys and never join them, which would
make DuckDB build a hash table over all of one.

**Every kind of lookup** (`uv run python -m equity.search_timing --out
data/derived/search_timing/x.json`): the shared index of 2026-11-28 (864 sources, 272.7M names)
on a 4-CPU, 16 GB machine, on 2026-12-24. Cold is a new connection with the system's file cache
dropped, warm the same question again; medians of 6, the slowest in brackets.

| Lookup | Cold, before | Cold, now | Warm, before | Warm, now |
|---|---|---|---|---|
| name as written | 2.6 s (3.5) | 2.5 s (3.1) | 1.6 s | 1.5 s |
| name, one typo | 3.0 s (3.1) | 2.8 s (3.2) | 1.7 s | 1.9 s |
| address | 17.0 s (23.5) | 0.2 s (0.3) | 14.6 s | 0.1 s |
| one party (`--show`) | 256 and 285 s | 1.3 s (1.5) | not run | 0.9 s |
| one parcel (`--parcel`) | 290 and 291 s | 1.2 s (1.5) | not run | 0.9 s |
| fact sheet | 525 s | 3.8 s (8.7) | not run | 3.2 s |
| a state's 50 best leads | under 0.1 s | under 0.1 s | under 0.1 s | under 0.1 s |

The old party, parcel and fact-sheet lookups were timed on two, two and one of the six
questions, with 12 GB of memory: with the usual 4 GB they spilled to disk until it was full. A
fact sheet costs about 1.3 s per parcel on it. Every answer both versions gave is the same
(SHA-256 of the whole answer; `--against` compares two runs). The leads table held eight states
(69,021 leads); every other table read was whole, except `bankruptcy_facts`, which was not built
(see "Build the catalog"). What made the difference:

- **Row locators.** A table is sorted by one key, so a lookup by another was a scan: a parcel's
  owners (`owners` is sorted by party), a document's parties, an address's parcels.
  `compact` and `pull` now store `at_<table>_<column>` for each of `LOCATED`: a 32-bit hash of
  the value and the row's position, sorted by hash, about 5.4 bytes a row (6.5 GB and 64 s for
  this index). `by_key(con, table, col, values)` writes the condition: the positions, and the
  column's own test, so a hash collision cannot add a row. It scans as before when the index has
  no locator, the table changed since, or more than 20,000 rows match. `build` drops them; the
  next `compact` stores them again (`compact --only locators` stores just them). Without them a
  parcel takes about 22 s.
- **Category tags on the party's own rows.** `--show`, `--parcel` and the fact sheet tag a party
  or parcel with the 28 category queries. Each used to read the whole country's tables; they
  now read temp tables of the rows tied to that party or parcel (`opportunities._scope`).

**Judgments, businesses and categories** (the same index with its locators, the same machine at
4 GB, 2026-12-28; medians of 6 questions, 36 for categories, the slowest in brackets). Tests ran
beside part of the "before" run, so its cold times are high; the warm ones compare.

| Lookup | Cold, before | Cold, now | Warm, before | Warm, now |
|---|---|---|---|---|
| name as written | 22.7 s (38.1) | 3.1 s (3.9) | 1.3 s (1.9) | 1.1 s (1.9) |
| name, one typo | 7.2 s | 3.5 s (4.4) | 1.7 s (2.2) | 1.4 s (2.0) |
| address | 0.4 s | 0.2 s (0.3) | 0.1 s (0.2) | 0.1 s (0.2) |
| one party | 3.2 s | 1.3 s (2.0) | 0.7 s (0.9) | 0.5 s (0.7) |
| one parcel | 4.6 s | 1.3 s (1.6) | 0.9 s (0.9) | 0.7 s (0.8) |
| fact sheet | 7.1 s | 3.2 s (7.4) | 2.6 s (6.0) | 1.9 s (5.2) |
| a state's or a debt type's judgments | 6.9 s (7.3) | 0.5 s (0.6) | 1.9 s (2.3) | 0.2 s (0.3) |
| one judgment | 0.1 s (13.8) | 0.1 s (5.7) | under 0.1 s (8.4) | under 0.1 s (4.0) |
| one business | 14.1 s (20.7) | 2.1 s (8.5) | 4.2 s (15.4) | 0.6 s (3.0) |
| a category | 17 of 36 failed | 7.1 s (60.9) | 17 of 36 failed | 3.4 s (54.9) |

17 of the 36 category questions (18 categories, in Ohio and in every state) used to fill the
memory and then the disk (2.6 GB free) and answer nothing. All 36 now answer. The 19 that did
answer went from up to 40 s to at most 6.5 s warm. The slowest left were every-state questions;
they now pick the first rows before any name is read (below). Each category asked once, before
and now:

| Category | Every state | One state, median (slowest) |
|---|---|---|
| Abandoned property | 60 s, now 16 s | 13.7 s (44), now 6.4 s (26) |
| Inherited property | 38 s, now 5 s | 7.0 s (24), now 3.0 s (7) |
| Overpaid property taxes | 37 s, now 14 s | 8.5 s (30), now 1.7 s (14) |
| Tax liens | 37 s, now 15 s | 14.3 s (40), now 7.4 s (17) |
| Tax deeds | 17 s, now 3 s | 0.1 s (17), now 0.1 s (6) |

These five and patents (no rows in this index) gave the same rows before and now in all 318
questions: each category in every state together and in each of 52. On a machine just started,
with none of the file in memory (55 MB/s disk), the first overpaid-taxes question took 539 s,
before this last change. No lookup filters by county, so none was timed.

Every answer is the same as before, but for one that was never stable: a case's judgment types
were listed in no fixed order. For the 17 that failed, the old code with 13 GB finished 6, all
the same; the other 11 have no old answer, and were compared with the new code reading every
matching record instead of the newest. What made the difference:

- **Categories read the newest records first.** A rule shows its newest rows, so the rule's
  record ids and dates are read, then only the parties, names and addresses of the first few
  hundred. They are the answer when the last row shown comes before every record left out;
  else ten times as many are read, then all (`opportunities._newest`). A list dated one day, or
  not dated, is read in the order of its parties, as it is shown.
- **Owners of a name or type: whole sources at a time.** Such rows sort by day, source and party,
  so the most recently observed sources come first; their matching names are read until they give enough
  rows, not all 273M names (`opportunities._owners`). A one-day or undated list of documents is
  read by the first parties of its first source (`_who_first`).
- **`at_names_unlinked`**, stored with the locators: the 371 sources that name somebody outside
  their documents and cases. A category looked through every name to find that out (17 s). It
  takes about a minute to store. An index without it answers the same, slower.
- **Locators where they were not used**: the owners of a judgment's parcels, a business's roles,
  and addresses by id (`at_addresses_address_id`, new: 0.8 GB). `addresses` is sorted by id, but
  300 of them lie all over it.

**Saved searches over the index** (`config/searches/`, `over: index`; second run, 4 GB, the
state with the most to read; the machine had 1.8 GB of disk free):

| Saved search | State | Before | Now | Rows |
|---|---|---|---|---|
| `lender_sued_mortgagor` | FL | failed, disk full | 31 s | 52 |
| `debtor_holds_mortgage_or_contract` | FL | failed, disk full | 34 s | 12,725 |
| `debtor_plaintiff_pending` | FL | 13 s | 12 s (not changed) | 14,648 |
| `tax_lien_vs_value` | PA | 3.8 s | 3.3 s | 169,788 |
| `upcoming_sale_with_junior` | all tried | under 0.1 s | under 0.1 s | 0: this copy has no scheduled sale |

The two that failed did so in every state tried, even one with nothing to find: they listed the
parcels of every document in the index to look up a few. They now start from the state's few
matching names and read only those documents. The old SQL, given only Florida's records, returns
the same rows in the same order; so do 400 sets of made-up records with parcels, owners and
releases, which Florida's mortgages here lack (none is tied to a parcel). `tax_lien_vs_value`
added its amounts in no fixed order, so the last digits of a sum, and with them the order of
rows, changed between runs: the sum is now rounded to the cent.

Before the uncapped all-words candidates and `word_edits`, one-typo name recall at this size was
0.68 (a typo in a surname held by 100,000 names fell outside the capped lists), and fetching
every record of all 500 scored names put the median at 3.4 s; records are now fetched one score
tier at a time until the page is full.

Record recall is lower than name recall when many records share one name (a common name
can have hundreds): the right name comes back, and `--state` or `--kind` narrows it.

## What the index adds on top of names

- **The matcher's verdicts.** `build` also loads each state's matcher output
  (`data/derived/<state>/` or `derived/<state>/` in the bucket: matches, debtor_summary,
  people, person_of, bankruptcy_flags, transfer_flags, mortgage_status) into `m_*` tables. A
  hit then shows `matcher: auto lien_names_parcel` (decision and rule), its merged person and
  any bankruptcy flag; `--show` lists the links, the debtor summary (open amount, equity when
  the state's recorder data allows) and transfer flags. Name-only leads are still name-only.
  The action gate (`action_gate.parquet`, `equity.matching.gate`) and death list flags
  (`death_flags.parquet`, `equity.matching.deaths`) load the same way: a debtor's hit shows
  `gate eligible` or `gate blocked: <reasons>` and `DECEASED FLAG`, `--show` lists the
  gated rows and death records, and leads carry `gate_eligible`, `gate_blocks`,
  `deceased_flag` and `death_date`. Death lists run per county run (`IL-COOK`), not per
  state, so they load only where a state folder holds `death_flags.parquet`. Each claim's
  assignments of record (`claim_assignment.parquet`, `equity.matching.holders`) load as
  `m_claim_assignment`, read by the collect grade's holder check.
- **Name flags.** Each printed name gets `name_flag`: `placeholder` (no real word: Ohio's
  statewide `39005 | <parcel id>`), `withheld`, `continued` (`... (CONT'D #1 OF #4)`),
  `government` (cities, counties, treasurers: usually the creditor) or `one_word`. Flagged
  names still come back in search (after clean ones) but never as leads.
- **Restricted debt kinds.** A source whose kind is in `config/debt_kinds.yaml`
  `restricted_kinds` (child support, medical: docs/definitions.md) is kept out of every
  search across people: name search, `--show` (refused), `--grade` (`reject
  restricted_record`), candidates and leads, `--network`, `--address` parties, the forensic
  same-name, entity-ring and household expansions, and the watchlist. A parcel's own lien
  list (`--parcel`) still lists the document, with `restricted: true` and its parties
  withheld. The config is read at query time (`EQUITY_DEBT_KINDS` overrides the path), so
  restricting a kind hides leads an older build stored at once; `refresh` or `compact`
  stores the list (`restricted_sources`) so the rebuilt candidates leave them out.
- **Child-support and medical liens in county recorder indexes, and Colorado's hospital liens**
  (`equity.restricted_docs`). They sit beside a county's deeds or a state's UCC filings
  (`co.sos.ucc`), so they are told apart by the printed type
  (`recorder_platform.support_or_medical_lien`, read through the county's own code list where
  it prints codes), releases and amendments included, and so is a release, correction,
  extension, modification, assignment or subordination that cites only such liens, unless its
  own type names another kind of lien (a mortgage, a tax). A number two documents share is
  hidden only when both are such liens. The index keeps the document and its parcel, and leaves
  out who is named on it: no name search, lead, candidate, network, address or category reaches
  a person through one. Someone also named on another document stays, with that one only.
  `--parcel` lists it with `restricted: true` and its parties withheld, and it still counts as
  a lien ahead there. The lake keeps every row. Applied as a source is indexed, and by a full
  `compact`, or the `pull` of a new export, to rows an older index stored (`restricted_types`
  lists the printed types, `restricted_documents` the documents, `restricted_parties` the ids
  taken out); a pull that finds nothing new to download changes nothing. When a type stops
  being hidden, the next `build` reads that source, and its state's matcher rows, again. Only
  sources with a file in `config/recorders/`, and `co.sos.ucc`: elsewhere a printed type can be
  a business's name.
- **Suppression lists.** Lead reports leave out debtors whose name is on the private
  suppression lists (`config/private/suppression/`, `equity.suppression`: protected person,
  do not contact, deletion request): the `leads` MCP tool, `equity.facts --top` and `--out`
  (a listed lead's sheet says only that it is withheld) and golden samples. Fact sheets,
  golden sessions and watch alerts are recorded in the action log
  (`data/audit/actions.jsonl`, counts only). With no list folder, sheets say
  `suppression_checked: false`.
- **Nicknames.** A query word is also tried as each equivalent given name (BOB <-> ROBERT;
  `equity/data/nicknames.csv`, Apache-2.0): rule `nickname`, score 0.90.
- **Business aliases.** `--show` on a business lists every other name filed under its id
  (former and assumed names from `ny.sos.name_history`).
- **History.** `value_history` keeps every tax year; `owner_history` keeps superseded owner
  snapshots. `--parcel <id> --as-of 2024-06-30` adds who owned it then: snapshot owners in
  force on that date and the grantees of the last deed recorded by then. Before the first
  snapshot and the first deed the answer is empty, not a guess.
- **Chain of title.** `compact` stores each parcel's deed chain per source
  (`ownership_periods`: each deed's grantees hold from its recording date to the next deed's)
  and its facts (`chain_facts`: grantor not the prior grantee, a grantor conveying again
  without reacquiring, co-owners changed, owner unknown, no deed loaded), both from the
  index's own deeds (`equity.chain_of_title`; definitions in docs/definitions.md "Chain of
  title"), with the deed subtype the recorder's code table names (`deed_subtypes`, refilled
  from `config/recorders/` by `compact` and `pull`) and the tenancy the grantee string prints.
  `--parcel` shows them as `chain` (periods, open holders, sole-owner windows, facts) and,
  with `--as-of`, `as_of.chain_owners`; the title report adds who the chain vests the parcel
  in on each lien's recording date. `compact --only ownership_periods` (or `chain_facts`)
  rebuilds one. `uv run python -m equity.chain_of_title lake` writes the periods to the lake
  as `ownership_period` rows of each recorder source.
- **Net equity.** Where the county has recorder data in the index, `parcel_equity` (stored
  by `compact`) is the latest value minus mortgages and deeds of trust recorded against the
  parcel that no recorded release points at (`instrument_refs`). A mortgage with no amount
  makes `equity_est` NULL (`principal_unknown`). A county where no mortgage is tied to a parcel
  gets no row: senior debt there is unknown, not zero. Where under 95% of the loaded mortgages
  are tied to a parcel (`mortgage_search` = `partly_searched`; rule in
  `equity.mortgage_search`, counts per county in `v_mortgage_search`), `equity_est` is NULL
  too, and `equity_partial_est` holds the value less the mortgages that were found.
  `mortgage_check` answers for the one property: `searched`, `possible_mortgage` (a mortgage that
  names no parcel could be on it: `v_possible_mortgages`, filtered on `parcel_uid`) or `unknown`.
  `equity_checked_est` is the value where that reads `searched` and no mortgage is on record: an
  estimate, always shown with `equity_label`
  (`docs/mortgage_search.md`). It does not change `equity_est`. Net equity stays gross value minus recorded open
  mortgages: delinquent property tax is shown beside it, never netted from it
  (`parcel_equity.tax_delinquency_listings`, `leads.tax_delinquent_parcels`: counts of the
  `tax_delinquencies` listings, which print no amount).
- **What is ahead of a lien.** `senior_items` (`judgments_ranked`, `court_judgments`) lists
  each line ahead of the judgment on its parcel, labelled by `kind`: `mortgage` and
  `recorded_debt` (open, recorded on or before it), `tax_lien` (`TAX_LIEN_STATE`, whatever its
  date) and `delinquent_property_tax` (a `tax_delinquencies` listing: `ref` is
  `source_id:certificate_no`, with `status_raw` and `observed_on` as listed and `amount`
  empty, since the listings print none; no interest or penalty is computed). An item with no
  amount counts in `senior_unknown`, so `equity_behind_lien` and `recoverable` stay empty
  for a listed parcel, as in `--stack`; the leads' `equity_behind_lien` follows the same rule.
  Whether unpaid property tax outranks every lien is `config/rules.yaml`
  `priority.property_tax_first`, still unset (null): an unknown amount ahead leaves the figure
  unknown, which holds whichever way it is decided. Code liens (`STATUTORY_LIEN`) keep their
  recording date's place: no approved rule ranks them ahead of earlier liens (that varies by
  state and is the owner's rule), so they are not moved to the front. Changed fields
  (P11): the `kind`, `observed_on` and `status_raw` keys of `senior_items`, `senior_unknown`
  and `equity_behind_lien` where a listing exists, and the two count columns above.

## Supplements: lake tables beside the core

`build` then loads lake tables the core leaves out into their own tables, per source, under
a version per table (`supplement_runs`, `SUPPLEMENT_VERSIONS`): adding or changing one reloads
only that table, and never re-indexes the core tables.

| Table | From | Shown in |
|---|---|---|
| `bankruptcies` | federal bankruptcy court feeds: chapter, petition, discharge, dismissal, conversion | `--show` cases |
| `bankruptcy_events` | a bankruptcy case's dated events: petition, dismissal, discharge, conversion, closing, and stay relief, reopening, abandonment and lien avoidance where the CM/ECF entry prints them (`docs/definitions.md`, "Bankruptcy events") | `bankruptcy_facts` (filing date) |
| `judgment_terms` | judgment interest, costs, rate, the lien it was docketed as (rows with any of them) | `--show` cases |
| `judgment_ids` | every court judgment by its own uid: case, date, principal, type (`judgments` has no uid) | the obligor views |
| `judgment_obligors` | every party a court source prints as owing a judgment (`judgment_obligor`): role and liability as printed (`docs/definitions.md`) | `--show` cases (`obligors`), `court_judgments.obligors`, `v_judgment_obligors`, `v_creditor_debtor_judgments` |
| `docket_entries` | case docket text (FL counties, federal courts) | `--show` cases (count) |
| `tax_delinquencies` | delinquent-tax listings (WV statewide) | `--parcel` |
| `forced_sales` | forced sales a sale list prints (`forced_sale`: sheriff, tax deed, trustee and other sales): status, scheduled and held dates, the parcel and the lien or judgment enforced where printed, bids and surplus as printed | `--parcel` (`forced_sales`), saved search `upcoming_sale_with_junior` |
| `tax_sale_events` | a parcel's tax-sale stages as a tax-sale list prints them (delinquent, certificate sold or struck off, forfeited, adjudicated, offered, deed, redeemed), dated as printed or as of the list's date; `status_raw` starts with the stage (`docs/definitions.md`) | `--parcel` |
| `parcel_links` | splits, merges, condo units (HI, NYC) | `--parcel` |
| `value_parts` | land and building value, tax class | `--parcel` |
| `ownership_sales` | a sale price a source states per ownership period (`ownership_period.sale_price`, e.g. WV ParcelWeb's transfer history), rows with a price | `--parcel` `values_by_year` (`v_value_history`) |
| `value_estimates` | every value a source gives with its basis (`value_estimate`: assessed, appraised, market_estimate, sale_price, broker_opinion) and provider; no adapter writes it yet | `--parcel` `values_by_year` (`v_value_history`) |
| `owner_types` | owner type where the source gives one (person, trust, LLC...) | `--parcel` |
| `instrument_facts` | what a source publishes about a document beyond its columns, as given: a sale's qualified flag, validity code and parcel count; an Illinois PTAX-203 declaration's outstanding mortgage and related-party, court-ordered and in-lieu-of-foreclosure boxes; a building permit's or rental registration's status, work class, square feet and units; an administrative judgment's status (`docs/definitions.md`) | `--parcel` (each document's `facts`); a declared mortgage is never netted from equity |
| `house_prices` | FHFA house price index by ZIP and tract | reference only (SQL): never applied to a parcel's value (the buyer's answers Q16) |
| `business_addresses` | a registered business's principal and mailing address ids | `--ring`: `registered_at_debtor_address` |
| `role_last_seen` | registry roles with a `valid_to`: as the source prints it, or the last day a registry snapshot listed a role its latest snapshot does not (`equity.registry_history`, `docs/definitions.md`) | `--show` (`role_valid_to` beside a business role) |
| `assessment_ratios` | NY and CT published assessment ratios (assessed / market) | reference only: never applied to a parcel's value (Q16); read by the `assessment_ratio` category rule, which compares two published numbers |
| `parcel_points` | each parcel's current point (`parcel_geometry` lon, lat, `location_method`) | `--parcel` `context.nearest` |
| `listing_numbers` | the number a listing prints (registration, licence, permit), for the sources `config/parcel_context.yaml` lists only | `--parcel` `context.listings`, `--show` `listings_same_name` |
| `instrument_cases` | rule output `instrument_case` (`equity.case_links`): a recorded judgment, lis pendens, release, assignment or extension linked to its court case by the case number its recorder's index prints; `source_id` is the recorder source | `--show` documents (`linked_cases`) and cases (`recorded_documents`), `--judgments` (`linked_cases`, `recorded_documents`), the title report, `judgment_totals`, `v_instrument_case` |
| `court_land` | rule output `rule_output` rows of rules `court_land.*` (`equity.court_land`: `satisfaction_dates`, `renewal_dates`, `renewal_pair`) from each court source's `court_land.parquet`: `subject_id` the court judgment_uid, `result` the rule's JSON | with each linked case and court judgment row (`court_land`: each side's satisfaction and renewal dates), `v_court_land` |

The two rule outputs are written into a source's lake folder after its build (by `case_links
run` and `court_land run`), so they are not in its version: they reload whenever the files
they read change (names, sizes and times locally, names and sizes in the bucket), without a
rebuild of the source.

## Forensic tracing

`equity.forensic` gathers what a judgment-recovery investigator assembles, by fixed rules; it
lists facts and named signs and never concludes fraud, alter ego or identity:

| Command | What |
|---|---|
| `--stack <parcel> [--lien <instrument_uid>] [--as-of DATE]` | every encumbrance on a parcel by recording date, released or open; for a lien, its rank, senior and junior items, and the equity behind it net of only senior debt (tax liens counted senior, delinquent property tax at an unknown amount). With `--csv PATH`, one row per open position: rank, amounts ahead, equity behind, the parties as printed, `holder_of_record` (the assignees of the latest recorded assignment, `equity.matching.holders` rule; blank when none is loaded or the latest names none, never the creditor of record), `assignments`, `vesting_at_recording` (who the deed chain vests the parcel in on its recording date, with the tenancy printed; blank before the first loaded deed or with no chain built), `release_status` (`partial_release_recorded`, `no_release_linked`, or `source_links_no_releases` when its source links no release to any document), `partial_releases`, and `renewal_links` (`extends` / `re_records` references, `by` a later document or `of` an earlier one); each document in the JSON also has `subordination_links` (recorded `subordinates` references, listed, never used to reorder). The JSON gives `values_by_source` (each value source's latest value as given, appraised or assessed, never averaged) and `equity_by_value` (each of those less the open mortgages' stated principal). On a recorded judgment (`JUDGMENT_LIEN`, `ABSTRACT_OF_JUDGMENT`), each position (and `position` for `--lien`) carries `mortgages_between_recordings`: the mortgages and deeds of trust on the parcel recorded strictly between one recording of the judgment and its next (its own date and those of the documents that renew or re-record it, `renewal_links` `by`) whose borrower or grantor has a debtor's name key, each with `ref`, the two recordings and `days_after_recording`; the index-level counterpart of the run fact `deed_between_judgment_filings`, with no lapse period applied (the claim package lists them under `4_what_defeats`). The owner share is the stack's equal split of owners of record (`owner_share_basis`): the index stores no stated shares. With `--as-of`, the stack on that date (below) |
| `--badges <ref>` | deeds out by the debtor's name from 180 days before the first debt, each with badges: same-name or name-word grantee, grantee organization, grantee run by the debtor (registry role), grantee at the debtor's address, no or nominal consideration (`rules.yaml` threshold, only when set), quitclaim, debtor still listed after, timing; and `facts`: the objective transfer facts of docs/definitions.md (`deed_consideration`, `deed_days_after_judgment`, `grantee_shares_mailing_address`, `grantor_holds_grantee_registry_role`, `grantee_company_age_days`), with no threshold applied |
| `--ring <ref>` | businesses the name holds a role in, their parcels, formation after the first debt, deeds from the debtor into them (organizations compared by `org_key`: punctuation and legal form ignored) |
| `--timeline <ref>` | one dated list: documents, cases, judgments, bankruptcy events, business formations, deeds and mortgages on owned parcels |
| `--rights-map <ref> --as-of-petition DATE` | the debtor's rights map on a petition date: parcels its name held then with each stack as of the date, judgments entered by then, suits pending then, lis pendens open then, sales on those parcels before or on/after the date, businesses formed by then and the timeline up to the date (`docs/definitions.md`, "Subordinations, value sources and the petition-date rights map") |
| `--household <ref>` | owners mailed at the debtor's address, parcels at it, the same name owning in other states with the same mailing ZIP (leads) |
| `--portfolios <STATE>` | creditors holding open judgments against A/B leads with equity: portfolio-purchase prospects |

The `leads` table carries `equity_behind_lien` (the debtor's own lien on an owned parcel:
value minus only what is senior to it) and ranks on it where known. The `forensic-trace`
skill and the `asset-trace` workflow (gather, investigate, a skeptic per finding, dossier
under `data/derived/forensic/`) build on these; the `equity-tools` MCP server exposes them.

## Title report and claim package as of a date

`uv run python -m equity.title_report <parcel> --as-of YYYY-MM-DD` and
`uv run python -m equity.claim_package <judgment_ref> --as-of YYYY-MM-DD` (and
`equity.forensic --stack <parcel> --as-of`, MCP `lien_stack` with `as_of`) cut the lien stack
to the date. The same code builds today's stack (`forensic.priority_stack`); without a date
its output, the title report and the claim package are unchanged
(`tests/e2e/test_as_of.py` holds them to a copy written before the cut existed).

**The as-of rule.** Valid time is the recording date the source prints (a court case's filing
and closing dates; a docket entry's date). A document counts on the date when it was recorded
on or before it; one recorded the same day counts (the index has no time of day). A document
with no recording date loaded is left out and counted (`undated_left_out`). Precisely:

| On the date | Rule |
|---|---|
| encumbrances | mortgages, deeds of trust and debts recorded against the parcel on or before the date |
| released | only when a release or satisfaction pointing at it (`instrument_refs` `releases`, `satisfies_judgment`) is loaded with a recording date on or before the date. A release recorded later is shown (`release_recorded_on`) and not counted; a release with no recording date, and the undated `(satisfied)` mark some sources print in the document type, are flagged (`release_without_date`) and not counted |
| assignments | those recorded on or before the date; in the claim package, later assignments and releases of the judgment are listed apart (`assignments_after_as_of`, `releases_after_as_of`) |
| value | the latest tax year up to the date's year, current or superseded (`value_history`), appraised else assessed, with its basis and year; never adjusted |
| owners | snapshot owners in force on the date (`owners_as_of`), else the grantees of the last deed recorded by then; the deed chain's holders on the date; the owner share is an equal split of those names |
| mortgages open | mortgages and deeds of trust in the cut stack with no release counted (`mortgages_open`: refs, principal stated, how many state none) |
| tax delinquency | listings observed on or before the date (a listing says nothing about earlier dates) |
| suits pending | a court case filed on or before the date with no disposition (`closed_on`) on or before it, naming a holder on the date by exact `name_key` in the parcel's state in a debtor or defendant role (a lead, not identity); a lis pendens on the parcel recorded on or before the date with no release counted |
| funds preserved | rows of the surplus/excess-funds lists (`surplus_funds` sources in `config/opportunity_categories.yaml`) recorded against the parcel on or before the date, as the list states them; garnishment answers (`docket_events` `garnishment_answer`, `garnishment_answer_nothing_held`) docketed on or before the date in those court cases |

**No transaction-time history.** The index loads the current lake rows of documents, parties,
parcel links, references and cases (`superseded_at IS NULL`); it keeps no record of when such
a row was loaded, corrected or replaced (the lake's `retrieved_at` is not indexed, and
superseded rows are dropped). Only owner snapshots keep their replaced versions
(`owner_history`, used by `owners_as_of`). An as-of report is therefore today's records cut
by their recording dates, not what the records showed on that date: a document recorded by
then but loaded later is counted, and a row the source has since corrected shows only its
correction.

**Not loaded, so not shown** (each report lists them under `not_loaded`): registry-of-court
deposits (no source); surplus claims and whether a surplus was claimed, paid or escheated
(`forced_sale`, `surplus_claim` are lake tables only); garnishment rows (`judgment_event`) and
garnishment answers outside courts with a `docket_events` table. A recorded document is tied to
its court case only where its recorder's index prints the case number (`instrument_case`) or
the court names it as its judgment's lien instrument; the report lists those links under the
encumbrances, with each side's satisfaction and renewal dates (`court_land`). Any other case is
tied to the parcel only by a holder's name.

## Judgments and their collectability

`--judgments STATE|ALL` lists the stored `judgments_ranked` table (one row per open judgment of
an A or B lead: creditor and its type, grade and rule, name frequency, senior debt itemized,
value basis and tax year, equity behind the lien and the recoverable amount where the
county's mortgages are loaded, years left, homestead, deeds after the debt, bankruptcy).
Filters: `--min-amount`, `--min-value` (parcel value), `--creditor-type`. A row whose amount or
parcel value is not in the source is left out by these filters, never assumed to meet them.
MCP tool `judgments` (`min_amount`, `min_value`).

It also lists `court_judgments` (module `equity.court_judgments`): court money judgments from
case records (Citrus and Hillsborough FL civil, Harris TX district, FJC federal civil, EPA
judicial cases), one row per parcel of an owner with the debtor's exact name key in the same
state, graded A (same address), B (same ZIP, or a business on a parcel in the court's county)
or C (same name in the state). Each row carries the court, case number, case type, status,
the amount and where it came from (`judgment`, `judgment_terms` or `docket_text`), and how
the case ended: the source's own `judgment_event` rows first (satisfied or vacated once every
judgment of the case has ended; `satisfaction_text` then reads `judgment_event: satisfied`;
a partial payment, or a case where only some judgments ended, is a partial satisfaction with
the amount paid where the source prints it), else the first docket entry mentioning a
satisfaction or vacatur. The index reads the events from `judgment_events`, loaded from the
lake's `judgment_event` table; a source with no such events falls back to the docket text.
An ending does not count when the judgment was renewed or revived after it, when the docket sets
that satisfaction aside or gives it as one defendant's, or when its date is in the future or
before the judgment was entered: the case stays open and `partial_satisfaction_text` says why.
`debt_status` and `debt_status_reason` give one
status per case (`equity.debt_status`): paid or vacated from a dated ending, else the case's
printed status word as `config/debt_status.yaml` maps it (open, paid, dismissed, ...); a word
the config does not list stops the build. A partial satisfaction (the entry
says partial, or "AS TO <one defendant>", not "AS TO ALL") is `partial_satisfied_on` /
`partial_satisfaction_text` instead: the judgment stands against the others and stays on the
list. `obligors` lists every party the source prints as owing the case's judgments
(`judgment_obligors`: ref, name, role, liability), or, for a source that writes none yet, the
debtor side with an empty role; `released_on` marks the obligor whose name key equals the name
a partial satisfaction gives after "AS TO" (exact key, else nothing is marked). The text output
prints them as "owed by ...". Where one case number holds several debtors' separate judgments
(Westchester files up to 95 under one) and the source names who owes each, every debtor's row
carries only the judgments that name them (`judgment_uids`): their amount, date, ending and
co-debtors, and a claim each in the totals. Where it does not, the case stands as one, at its
largest amount. The amount and date are those of the judgments still standing, where any is: not
of one already paid or vacated. A debtor who owes several judgments shows the largest, so the
totals are a floor. The claim package carries each one's printed role, liability and
release under question 3. `--grades ABC` widens the default
`A`; `--court-only` keeps only court judgments. Every row carries the statute dates
(`enforce_until`, `lien_until`, days left to each, the statute). Leads are flagged, never
dropped (the buyer's answers Q4, Q10, Q14): rows past the last day to enforce, in
bankruptcy, assigned or on a homestead are shown with the flag (`--hide-expired`, MCP
`hide_expired`, leaves out the expired on request). Court judgments with a recorded
satisfaction or vacatur stay off the list unless MCP `include_satisfied`. `--as-of DATE`
moves the clock. Rebuild with `search_index compact --only court_judgments` (about 5 minutes).

`creditor_is_debtor` is true on a row where one of the creditors has the debtor's name key (two
or more words): the record cannot tell the two sides apart. The row is flagged and kept; nothing
guesses which side is which.

Every row has an `amount_label`: `actual` when the source states the amount (`amount_basis`
says where: a court row's `judgment`, `judgment_terms` or `docket_text`, a recorded row's
`recorded_index`), or `unknown` when it states none. No amount is estimated. The text output
opens with a totals line that counts each claim once: rows with the same `judgment_ref` are one
claim, and a recorded judgment that corrects or re-records another listed one joins it, at the
latest member's stated amount (`--totals --json` gives `{"totals", "rows"}`; MCP
`with_totals`). A recorded judgment tied to a court case (`v_instrument_case`: the case number
its index prints, or the court naming it as its judgment's lien instrument) joins the case's
court judgment row when that row is listed; two recorded judgments tied to one case join when
the case holds exactly one judgment (`judgment_ids`). So an abstract and the court judgment it
abstracts count once; `merge_basis` names the rule that joined each merged row
(`same_claim_ref`, `instrument_case`, `judgment.lien_instrument_uid`).

Each recorded judgment row carries `linked_cases` (case ref, number, `link`, `link_ref`, and
the case's `court_land` entries: per judgment, `satisfaction` and `renewals` as the rules
wrote them, null where no row was written), and each court judgment row
`recorded_documents` (the documents tied to the case) and `court_land`. `--show` adds the same
to a party's documents and cases. A document with no link is not shown to have no case: only
the recorders `config/case_links.yaml` lists are read.

### Collect grade (A-F, DRAFT)

The identity grade (A, B, C above) says only that the debtor and the owner are the same. Every
judgment row also carries a **collect grade** (module `equity.collect_grade`): a checklist of
what must be true before the judgment can be acted on, applied at query time to the row's
stored facts. Nothing it decides is stored; its settings are in `config/collect_grade.yaml`
(owner-set, DRAFT until approved). Each check is pass, fail or unknown and names the fact it
read; unknown means the fact is not collected yet, never that it is fine.

| Check | Pass | Fail | Unknown today when |
|---|---|---|---|
| identity | identity grade A | no owner matched | B or C (they cap the grade at C and D) |
| money_judgment | a court money judgment (debt kind court_judgment), or a recorded judgment from a recorder index | tax suits (Harris tax judgments), tax liens and warrants, administrative fines, code liens, foreclosure, eminent domain, quiet title, eviction (federal suit codes 210 condemnation, 220 foreclosure) | the source has no debt kind, or the case type is not given |
| amount | amount in the source | | the source gives none (Citrus, Harris) |
| standing | default judgment or judgment entered, or a recorded lien with no release | satisfied, vacated, dismissed, closed for bankruptcy | case status says neither |
| enforce_window | before the last day to enforce | past it | no confirmed state rule |
| lien_recorded | a recorded judgment lien names the debtor | its lien period ended | a court case with no recorded lien linked |
| holder | a loaded assignment of record names who holds it now (its latest assignee: `m_claim_assignment`) | | no assignment loaded (the creditor of record may have sold it in a record not loaded), or the latest one names no assignee |
| senior_debt | equity behind the lien > 0 | equity <= 0 | the county's mortgages are not loaded |
| title | the debtor is the only owner of record | | co-owners (tenancy by the entireties possible) |
| homestead | no exemption on the roll | exemption in an unlimited-homestead state | exemption elsewhere, or not on the roll |
| transfers | no deed out after the debt | a deed out after the debt | the county's deeds are not loaded |
| bankruptcy | no bankruptcy case with this name, and every bankruptcy court of the state checked to within `bankruptcy_max_age_days` (30) of today (`bankruptcy_coverage`) | linked by the matcher | same-name bankruptcy cases; a court's history or recent filings are not all loaded (the fact gives the date checked to and the courts); the record holds several names or an alias |
| deceased | no death record matched | | a death record matched, or not checked |
| licensing | the action gate allows it | the gate blocks it | licensing not set (`config/action_gate.yaml`) |

Grade: **F** when any check fails; otherwise the worse of the identity cap and the number of
unknown checks (A none, B up to 2, C up to 5, else D). `--judgments` keeps every grade by
default, F included, so a failed check is a flag on the lead; it leaves out only rows the
record says are not a live money judgment (the money_judgment check fails, or the case was
dismissed). `--collect-grades ABCD` keeps only the grades named. It prints each row's grade,
its failed checks and what is missing; `--judgment <ref>` prints the whole checklist; the MCP tools
carry `collect_grade`, `collect_checks` and `collect_missing`. Filling the unknowns is the
data session's work (official records, assignments, tax certificates, dockets).

`--judgment <judgment_ref> [--as-of DATE]` (MCP tool `judgment`, module `equity.collect`) is
one judgment's collectability sheet: the confirmed state rule (`config/sol.yaml`) applied to
the record's date (last day to enforce, last day of the lien, days left to each), the draft
state rules with cites and confidence (`config/state_rules_proposed.yaml`, none approved yet),
the proposed homestead exemption (`config/exemptions_proposed.yaml`, unverified), each
parcel's county, situs, land use, values, owners with their names and whether each owner's
name key equals the debtor's, the documents on the parcel, and a closing list of everything
it could not fill. It states dates and rules, never "collectable" or "expired"; the amount is
what the source said was owed at its last extract, so re-pull the record before acting.

## Saved searches over the index

A file in `config/searches/` with `over: index` is a saved search over this index rather than
a match run (`equity.rules.searches`; `docs/definitions.md` "Searches" for each screen's
rule). It opens the index read-only, binds its parameters by name (`--param name=value`, read
as YAML, overrides the file's), leaves out restricted debt kinds and writes
`data/derived/index/searches/<name>.parquet` (git-ignored); `state` is required:

    uv run python -m equity.rules.searches --index --search tax_lien_vs_value --param state=OH
    uv run python -m equity.rules.searches --index --param state=FL     # every index search

| Search | Rows | Refs |
|---|---|---|
| `tax_lien_vs_value` | per parcel: open recorded tax liens and their stated amounts, delinquent-tax listings, the latest tax-sale amount, beside the latest value as given (`value_basis`, `value_tax_year`) | `tax_lien_refs`, `delinquency_refs`, `tax_sale_ref`, `value_source_id` |
| `upcoming_sale_with_junior` | per scheduled forced sale on or after `as_of`: the open liens of record behind the enforced lien (`liens_basis`) | `sale_ref`, `enforced_ref`, `lien_refs` |
| `debtor_plaintiff_pending` | per lead with open debts and same-name plaintiff on a case with no judgment: the case (name-match lead) | `debtor_refs`, `plaintiff_ref`, `case_ref`, `defendant_refs` |
| `debtor_holds_mortgage_or_contract` | per lead with open debts whose name is the lender on an open mortgage or deed of trust, or the vendor on a land contract, on another's parcel: a note receivable (name-match lead) | `debtor_refs`, `holder_ref`, `document_ref`, `parcel_uids`, `obligor_refs` |
| `lender_sued_mortgagor` | per open mortgage whose lender later sued a party with the borrower's name (name-match lead) | `mortgage_ref`, `lender_ref`, `borrower_ref`, `case_ref`, `plaintiff_ref`, `defendant_ref` |
| `open_mortgage_same_lender_prior` | per open mortgage, parcel and earlier mortgage on that parcel from a lender of the same name: a refinance whose earlier loan may be paid (release missing or late) or two loans that stack, with the earlier one's release of record; the lead fact sheet lists the same rows per parcel (`open_mortgages_same_lender_prior`) | `mortgage_ref`, `prior_ref`, `prior_release_ref`, `lender_ref`, `prior_lender_ref`, `parcel_uid` |

`--parcel` also carries `bankruptcy_facts` (the stored `co_owner_in_bankruptcy` rows of the
parcel: an owner of record with the name of a bankruptcy debtor of the state while another
owner is listed; a lead) and `forced_sales` (the sale lists' rows on it, newest first). Fact
sheets carry the parcel's rows per parcel and in `bankruptcy_facts` (sheet version 5).

## Opportunity categories

`uv run python -m equity.search --category <id> [--state XX] [--name "..."] [--limit N] [--json]`
lists the records in one of the 18 opportunity categories of
`config/opportunity_categories.yaml` (money judgments, dormant mortgages, deficiency
judgments, tax liens, tax deeds, surplus funds, unclaimed property, overpaid property taxes,
mechanic's liens, bankruptcy claims, fraudulent transfers, abandoned property, inherited
property, mineral rights, revivable liens, charged-off business loans, government
receivables, patents and trademarks; `--categories` lists them). Module
`equity.opportunities`. Each category is a list of objective selectors (source ids and debt
kinds, doc types, judgment types, docket text, bankruptcy cases, gate blocks, death and
transfer flags, leads columns, parcel land use, owner names and types, delinquency listings,
assessment ratios); each row names the rule that put it there and carries its refs
(`ref` = source_id:party_id, `parcel_uid`, `instrument_uid`, `case_uid`), date, amount and
what the record says. A court judgment shows what that party owes and, in `debt_status` and the
detail, whether it is open, paid or vacated, as the judgment list has it (several awards in one
case: the largest). `--limit` applies per rule. A rule whose owner parameter is null (how
many years make a mortgage dormant; how far above the town ratio counts as over-assessed) is
not run and is listed under `skipped` as "parameter not set". Creditor roles and government
names are never tagged, and restricted debt kinds never come back.

A rule shows its first rows (25, or `--limit`), newest first. When it has more, `cut` in the
answer names the rule and the text output says "cut: the first 25 are shown".

`--show <ref>` and `--parcel <id>` carry `categories`: each category the record's own
documents, cases, list entries and matcher rows (and, for a party, the parcels it owns) fall
in, with the rule and up to five records. The `equity-tools` MCP server has the same as the
`category` tool (no `category`: the list). Which sources feed each category, in how many
states, and the gaps are in the generated `docs/categories.md`
(`uv run python -m equity.opportunities --coverage > docs/categories.md`; built, not committed).
A category tag is a reason to look, never a finding or a score.

## Docket text search

`uv run python -m equity.search --docket "final judgment" [--state FL] [--json]` searches the
text of docket entries (273k entries today, mostly Citrus County civil, Hillsborough
garnishments and bankruptcy court feeds) with DuckDB's full-text extension (`fts`, MIT): BM25
ranking with English stemming, so "garnishment" also finds "garnishments". Each hit carries
the case (number, court, filing date), its parties with their roles, and `case_ref`. Use it
to find judgments, writs and satisfactions that the structured tables lack (many courts
publish a judgment only as a docket line). `compact` builds the text index
(`compact --only docket_fts` rebuilds just it, in seconds); without network on first use the
extension cannot install and the build skips it. Restricted debt kinds are left out.

## FollowTheMoney export (OpenAleph and other FtM tools)

`uv run python -m equity.ftm --ref <source_id:party_id>` or `--lead <lead_id>` writes what the
index holds as FollowTheMoney entities (one JSON object per line) under `data/derived/ftm/`:
the party (Person, Company or LegalEntity), its addresses, parcels (RealEstate) and Ownership
links, debts (Debt: debtor, amount, recording date, document id), court cases
(CourtCase, CourtCaseParty) and business roles (Directorship). Every entity names its source
in `publisher`; ids are deterministic, so repeated exports merge. `--creditors` also names
each debt's creditor (a scan by document: minutes on a cold national index).

FtM is the MIT-licensed data model of OpenAleph (MIT), OpenSanctions and OCCRP's tools, so
the file loads into an OpenAleph collection with its client's entity-import command, or into
any FtM tool, for cross-referencing against other collections. The FtM library itself is not
a dependency (it pulls in an LGPL package); the entities' schemas and property names were
checked against FtM 4.11's schema files. Exports refuse names on a suppression list, never
include restricted debt kinds, and are recorded in the action log.

## Watchlists

`uv run python -m equity.watch` checks `config/private/watchlist.yaml` (git-ignored; template
`docs/watchlist-template.yaml`), and every `build` runs it at the end. Entries are a name in a
state, one record (`ref`), or a parcel. For each it collects documents (type, date, amount),
cases, judgments and bankruptcy events, owned parcels and, for a parcel, its owners, the
documents recorded against it and tax delinquency listings; compares them with the last
check (`data/derived/watch/state.json`) and writes what is new to
`data/derived/watch/alerts-<date>.md`. A name held by more than 200 records in the state is
too common to watch and is reported as such.

List rows are reported by kind, the lists named in `config/watch.yaml`:

| Kind | What is reported | Read from |
|---|---|---|
| `sale` | tax-sale stages of a watched parcel, or of a watched record's parcels; rows of forced-sale lists (sheriff, constable, writ, tax, forfeited-land, upset, judicial sales) recorded against those parcels | `tax_sale_events`; `instruments` of the `forced_sale_sources` globs |
| `surplus` | rows of surplus-funds lists on those parcels | `instruments` of the `surplus_funds` category's sources |
| `payee` | government payee records: checkbooks, vendor payments, federal awards (one item per payee partition, so a new month of payments is new) | `businesses` / `business_roles` of the `government_receivables` category's sources |
| `ucc` | UCC filings | `instruments` of `ucc_doc_types` (FIXTURE_FILING) |

A watched record's parcels are the ones it is listed owner of and the ones the matcher linked
to it automatically (`m_matches`, decision auto). For a `ref` entry, payee, UCC, surplus and
sale rows of other records with the same name in the state are reported too, each with the
grade `--grade` gives the pair (C `name_only` is a lead, never proof; rejected pairs, such as a
JR against an SR, are left out); a `name` entry already covers every record of the name. The
index does not hold the lake's `forced_sale` table (sale dates, bids, surplus amounts and
claim deadlines), so those fields are not reported; the payment rows of a payee list are not
indexed either (only the payee and its partition). A kind an older `state.json` did not hold
starts with a baseline, so upgrading reports nothing old as new.

**Open claims.** An `auto` block in the watchlist adds, at every check, one `ref` entry per
debtor party and one `parcel` entry per auto-matched parcel of each open claim, labelled
`claim <uid>`: with `contact_log: true` every claim whose latest contact-log line
(`equity.lead_export log`) is not channel `closed`, and with `exports: [NY, ...]` every claim
in each run's latest leads export (`data/derived/<run>/exports/leads_<date>.csv`). Claims are
read from the runs' `claims.parquet` and `matches.parquet`; a claim no run holds is listed with
that note. Log `--channel closed` to stop watching a claim.

**Pre-offer recheck.** `uv run python -m equity.watch recheck <claim_uid | lead_id>
[--since YYYY-MM-DD] [--json]` re-reads one lead (a run's claim: its debtor parties and
auto-matched parcels; or a `leads` row: its debtor and owner records and parcels) and lists,
by group and each with its ref, everything dated on or after the day it was first exported or
logged: transfers, releases and satisfactions (also those pointing at the claim), bankruptcies
(the debtors' own and the matcher's name matches), judgments, liens, UCC filings, sales and
tax-sale stages, surplus rows, value changes (by tax year), owners first observed or dropped,
tax delinquency listings, case filings and classified docket entries. A lead id has no export
date, so it needs `--since` unless the contact log names it. Only dates are compared: a record
dated earlier but loaded later is not listed (the daily alerts catch those). It gives no
deadline alerts: those wait on approved rules (`config/rules.yaml`, `config/sol.yaml`).

## Grades and the golden set

`uv run python -m equity.search --grade <debtor_ref> <owner_ref>` applies the matcher's rules
in order and returns the grade with its evidence: A `lien_names_parcel` (a debt document of the
debtor is recorded against a parcel the owner record owns), A `matcher_auto`, A `name_address`,
B `matcher_review`, B `name_zip`, C `name_only`, or `reject` (different names, or a flagged
name). Agents use it instead of grading by eye. A row of `leads` whose debtor and owner records
carry different generations (a JR's debt, a SR's parcel) is graded `reject`, rule
`suffix_conflict`; the `leads` tool leaves it out unless `grades` asks for it.

`tests/e2e/questions/*.yaml` holds 267 questions put to every tool over a made-up town
(`tests/e2e/town.py`), each with the answer the town's records give. `pytest
tests/e2e/test_questions.py` asks them all. Add a question there when a tool answers wrongly.

`uv run python -m equity.search_golden` scores hand-verified cases from
`config/private/golden_search/` (git-ignored: cases name real people; template
`docs/golden-search-template.yaml`): records that must and must not come back for a query, and
the grade each debtor-owner pair must get. It exits 1 on any failure, so a change to the search
rules can be checked against what a person established from the documents. The pipeline's own
acceptance cases stay in the owner-protected `tests/golden/`.

## Match review (a person's decisions)

`uv run python -m equity.match_review` records a person's decision on a debtor-owner pair in
the run's append-only `match_decision_log.parquet` (`data/derived/<run>/`, git-ignored: it
names people and reviewers), the same log the rules write (`equity.matching.decisions`):

    uv run python -m equity.match_review show --run OH --debtor <debtor_ref> --owner <owner_ref>
    uv run python -m equity.match_review decide --run OH --debtor <ref> --owner <ref> \
        --level rejected --by <reviewer> --reason "the deed gives another middle name"
    uv run python -m equity.match_review undo --run OH --decision <decision_id> \
        --by <reviewer> --reason "recorded on the wrong pair"
    uv run python -m equity.match_review history --run OH [--debtor <ref>] [--by <reviewer>]

- **Levels** (`match_decision.level`, docs/definitions.md): `confirmed`, `likely`, `possible`
  (name only, the C grade: no rule writes it, a person can store it) and `rejected`.
- **Who, when, why:** `--by` and `--reason` are required; the time is the clock's (UTC).
  decided_by is never read from git or the environment, and cannot start with `rule:`.
- **Pair:** a debtor party, its instrument, the owner (or, for a lot no source names an owner
  for, the parcel) and the parcel, as on a rule's row. Without `--instrument` and `--parcel`
  the decision is written on every pair the run's rules hold for the debtor and owner; a pair
  no rule made (a C lead) must be named and is checked against the index first.
- **Undo:** `undo` appends a row naming the decision it withdraws (`evidence.undoes`, born
  superseded); the pair's earlier decision, if any, is in force again. No row is ever deleted
  or changed: a person's later row on a pair supersedes the earlier one, and rule runs never
  supersede a person's row.
- **show** lays the debtor and owner side by side (name, name_key, address, ZIP, record
  county), then each pair's instrument, parcel and county, the rule that matched with its
  evidence, the review queue's label, the grade from the code (`--grade`) with the level that
  grade has by definition (A confirmed, B likely, C possible), the person's decision in force
  and the pair's decision history. `--json` for the same as JSON.
- **Name frequency is display only.** Beside each pair, `show` counts the party records in the
  index with the same name_key in the run's state, and in the parcel's county (a record from
  that county's source, or owning a parcel there; restricted sources not counted). The counts
  never lift or lower a grade or a level: using name rarity in a grade needs the owner's
  sign-off.
- **Not applied downstream.** A person's `rejected` or `confirmed` is recorded and shown only;
  leads, totals and exports do not read it. Whether they should is the owner's decision.

## SQL (CLI, notebooks, or the MCP server)

The catalog keeps `name_key()` and `street_norm()` as macros, plus these views:

| View | Rows |
|---|---|
| `v_party` | every party with its state and address |
| `v_owner_parcels` | owner → parcel → latest value and situs |
| `v_party_documents` | party → recorded document or debt-list item |
| `v_party_cases` | party → court case → judgment |
| `v_judgment_obligors` | each obligor of a court judgment (`judgment_obligors`): ref, name, name key, role, liability, the judgment's case, date, amount and type, and how many obligors it has. Filter on `party_id`, `name_key` or `case_uid` |
| `v_creditor_debtor_judgments` | several judgments of one creditor against one debtor: one row per debtor name key, creditor name key and state, with `judgment_count`, `case_count`, `total_amount` (judgments that state one), `judgments_without_amount`, first and last dates and the judgments (judgment and case refs, date, amount). Each judgment counts once per pair however many of its obligors or creditors share the keys. Debtors are the judgment's obligors, else (a source that writes none) the case's debtors, or its defendants on a default, money, deficiency or consent judgment in a case that names no debtor or creditor; creditors are the case's creditors, else its plaintiffs. Same name key is a lead, not proof of one person; two judgments of one case (a judgment and its amended judgment) can be one debt, so read the list. Filter on `debtor_key` or `creditor_key`; `judgment_count >= 2` for repeats |
| `v_instrument_case` | each recorded document tied to a court case: `instrument_source_id`, `instrument_uid`, `case_ref`, court and case number, `link` (`instrument_case`, or `judgment.lien_instrument_uid` where the court names the document; its source is then not given) and `link_ref`. Filter on `instrument_uid` or `case_uid` |
| `v_court_land` | the `court_land` rule rows with the judgment's `case_uid` / `case_ref` (`judgment_ids`); `result` is the rule's JSON (`docs/definitions.md`, "Court record beside land record"). Filter on `case_ref` or `judgment_uid` |
| `v_parcel_equity` / `parcel_equity` | net equity per parcel where recorder data exists |
| `bankruptcy_coverage` | stored with `leads` and `court_judgments`: one row per bankruptcy court with the end of its national docket history, the last unbroken run of its own feed and the date it is checked through. Where that date is old, a `same_name_bankruptcies` of 0 is not "no bankruptcy" (`docs/definitions.md`, "Same-name bankruptcies") |
| `bankruptcy_facts` | stored by `compact` and `pull` (one national pass, per state): earlier filings under the same debtor name, days between filings, the trustee, a debt's holder that is a bankruptcy debtor, an organization debtor's officer who is one (`docs/definitions.md`, "Bankruptcy facts"); `--show` lists those of the record, its cases and documents |
| `v_value_history` | every value of a parcel, one row per value: basis, source, year, `source_field` (roll totals, land and improvement, a period's stated sale price, value estimates; deed prices are added by `--parcel`). Filter on `parcel_uid` (`docs/definitions.md`, "Value history") |
| `trust_facts` | stored by `compact` and `pull` (`compact --only trust_facts` rebuilds it): per indexed name that prints them, its trust name, revocability and trust date, with the text read, `source_field` and `rule_version`; filter on `party_id` (`docs/definitions.md`, "Trust facts") |
| `docket_events` | stored by `compact` and `pull`: each docket entry of a court with a `docket_events` table in its config (Citrus and Hillsborough garnishment, FL), classified as printed: clock events, writs of execution and garnishment and their returns, answers and outcomes, motions to vacate and their results, appellate decisions (`docs/definitions.md`, "Docket events"); `--show` lists those of the record's cases |
| `v_parcel_facts` / `parcel_facts` | per parcel: owner mailing address is the situs (yes/no), owner mailing address in the parcel's state (yes/no), deeds loaded, last deed date (`docs/definitions.md`, "Parcel facts"); stored by `compact` |
| `leads` | stored by `compact`: one ranked row per debtor_owner_candidates row with the identity grade (best debtor-owner pair by the matcher's rules: `lien_names_parcel`, `matcher_auto`, `name_address`, `matcher_review`, `name_zip`, `name_only`), net equity over owned parcels where recorder data exists, open mortgage principal, homestead, deeds recorded after the first debt, the matcher's bankruptcy flags and same-name bankruptcy cases, and the debt's age. Ranked by grade, known net equity, then debt amount. `parcels`, `parcel_value`, `owned_parcels`, net equity, open mortgage principal, homestead and owner-occupied count only the graded owners (`graded_owner_refs`: the owner records whose own pair with the debtor reaches the lead's grade); same-name owners who grade lower are other people until shown otherwise. A name-only lead grades every same-name owner alike and keeps the state-wide sum. `same_name_parcels` and `same_name_parcel_value` keep that sum for every lead; transfers and liens on owned parcels still look at every same-name owner |
| `v_debtor_owner_candidates` | one row per name and state: debtor-side parties (debtor, borrower, grantor) on a judgment, lien or lis pendens whose exact name also owns parcels in the same state, with debts and parcels aggregated (name-only leads; on Ohio, Kentucky and Louisiana: 53,252 names, about 2 s) |

```sql
-- Names that owe on a judgment or lien and own property worth $100k+ in Ohio (one row per
-- name and state, debts and parcels aggregated; refs lead to --show)
SELECT debtor_name, debts, debt_amount, doc_types, parcels, parcel_value,
       debtor_refs, owner_refs
FROM v_debtor_owner_candidates
WHERE state = 'OH' AND parcel_value >= 100000 AND parcels <= 5
ORDER BY debt_amount DESC NULLS LAST LIMIT 50;

-- Every judgment one creditor holds against one debtor name, each counted once
SELECT creditor_key, state, judgment_count, case_count, total_amount, judgments
FROM v_creditor_debtor_judgments
WHERE debtor_key = name_key('Smith, John A') AND judgment_count >= 2;

-- Everything one name owns, across every source
SELECT * FROM v_owner_parcels WHERE ref IN (
  SELECT ref FROM v_party WHERE name_key = name_key('Smith, John A'));

-- Owners mailed at one street address
SELECT raw_name, line1, city, zip5 FROM v_party
WHERE street_norm(line1) = street_norm('123 Main Street') AND zip5 = '43215';
```

A second project server, `equity-tools` (`uv run python -m equity.mcp_server`), offers the
search functions themselves as tools: `search`, `show`, `parcel`, `grade`, `network`, `leads`,
`facts`, `address` and `category`, each returning the same data as the CLI. Every search answer
ends with a Coverage text (below). It implements MCP's
JSON-RPC over stdio directly (no MCP library, no new dependency) and opens the index read-only
per call.

The MCP server starts from `.mcp.json` (Claude Code asks before using a project server). It is
read-only by default, caps results at 500 rows and 120 seconds, and opens a fresh connection per
query (`--ephemeral-connections`), so it holds no lock between queries. DuckDB allows one
writer per file: while `build` or `compact` runs, queries wait for it (`status`, `export` and
search only read).

### Pages, forms and counts

Every `equity-tools` answer is one page of whole records (`equity.answer_pages`). A record is
never cut. The last line says what is shown:

```
Showing: page 1 of 5: rows 1-109 of 500. Next: page=2, or form=short for smaller pages. More than 500 match for a rule; narrow the search: no higher limit.
```

| Argument | Gives |
|---|---|
| `page` | the next records; the related names and the Coverage text come with page 1 only |
| `form: full` (default) | the tool's own JSON, up to 40,000 characters a page |
| `form: short` | up to 10,000 characters a page. Empty fields are left out, and a list inside a record keeps its first 3 items, with `<field>_total` saying how many there are |

Short lists, such as `skipped` or `cut`, come on page 1 before the records. A list the search itself
stops is named: `household` gives up to 100 of each kind of lead and says which kinds have more.

A page is made by running the search again, so pages taken either side of a new index build may
not line up.

The server counts how searches end in `data/derived/search_counts.jsonl` (git-ignored): the day,
the tool, `found`, `nothing_found`, `not_covered` or `error`, and a fixed reason such as
`source_not_loaded`. Nothing searched for is kept.

```bash
uv run python -m equity.search_counts --days 30
```

### What an answer covered (`equity.search_coverage`)

An empty list alone cannot say whether a name is absent or was never collected. Each answer of
the `equity-tools` server ends with one of three lines, and what it looked in:

| Line | Means |
|---|---|
| `found 3 in 41 sources for OH` | records came back. `found at least 25` when the answer is as long as its limit |
| `nothing found in 41 sources for OH through 2026-11-30` | sources that could have answered are loaded and hold no match. The date is where the kind of record that stops soonest stops; `(one only through 2019-04-02)` names the source that stops first |
| `not covered: ...` | nothing loaded could have answered, and why: no source is registered there, one is registered but not in this index, its kind is kept out of searches, a table was never built or has no row for that state, no record has that ZIP. Also when the call itself could match nothing: a name where a ref belongs, a document given to `show`, a state spelled out |

```
Coverage: nothing found in 2 sources for OH through 2021-01-05. No match here means not collected here, not that it does not exist.
Looked in: documents (1, 2020-06-01 to 2021-01-05); owners (1, 2026-11-01 to 2026-11-01); oldest indexed 2026-12-28.
Filters used: min_debt. Without them there may be more.
Registered for OH and not in this index: 286 (oh.adams.recorder_index, ...).
```

The `coverage` tool, and the command, list the sources themselves: county, kind of record,
first and last date, day read, and what is registered but not loaded.

```bash
uv run python -m equity.search_coverage --state OH --county Trumbull
```

A source counts for one county when the registered list says so, or when its id names one county
of its state (`nc.buncombe.unpaid_taxes`). `parcels` are the parcel lists that print no owner names.

Dates before 1700 or after the build are typos in the record and are left out. "indexed" in
place of "read" means the build did not store the day the source was read (`note_read`). The
list is measured from the index once per process, or read from its `source_coverage` table when
a build stored one (`store`). What is registered comes from the adapter registry; that list is
kept in `data/derived/registered_sources.json` until a config or source file changes, and the
first answer after that takes about 10 seconds longer.

## Licenses of what this uses

Only permissive, redistributable licenses: DuckDB and its `httpfs` and `fts` extensions (MIT),
mcp-server-motherduck (MIT), and data files with their notices in `src/equity/data/README.md`
(the nickname list, Apache-2.0 as declared; the English legal forms of fingerprints'
company-type table, MIT, used by `org_key`). Nothing copyleft and nothing on `ci/blocklist.toml` (no ML
matching libraries). Before adding DuckDB's `spatial` extension, note it bundles GEOS (LGPL).
