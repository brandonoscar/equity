# Loading the missing judgments into the shared index

Plan of 2026-12-30. Nothing here has been run on the shared index. **Publishing it needs the
owner's yes.**

62 stored sources with 1,828,430 judgments are not in the shared index (exported 2026-11-28).
Counts are from `docs/judgment_coverage.md` (2026-12-28). File counts and sizes were listed from
storage on 2026-12-30 for the tables the index reads. Sources loaded since (a sheriff's writ list in
Polk County, Iowa, Las Vegas justice court and others) are not counted: list them again on the day.

None of the 62 is in `config/paused_sources.yaml`. Their terms were not read again for this plan.
`ca.dir.labor_judgments` stays out: its paid status is not read.

## In what order

| Step | Sources | Judgments | Files | Download | Fetch and index |
|---|---|---|---|---|---|
| 1. Those stored in few files | 16 | 759,431 (42%) | 5,905 | 0.66 GB | about 6 minutes |
| 2. The pilot counties | 4 | 274,207 (15%) | 74,308 | 0.56 GB | 50 to 75 minutes |
| 3. The rest | 42 | 794,792 (43%) | 521,438 | 2.83 GB | 5.5 to 9 hours |
| All | 62 | 1,828,430 | 601,651 | 4.05 GB | 6.5 to 10 hours |

The time goes on the number of files, not their size: 1,000 to 1,570 files a minute in two county
builds on 2026-12-30. Step 3 would take minutes if its small files were merged in storage first.
Merging rewrites stored data, so it needs its own yes.

## What the whole job takes

| Part | Time | Cost |
|---|---|---|
| Pull the shared index (33.6 GB) and work out its stored tables | about 2.5 hours (`docs/search.md`; the download is 19 minutes of it) | $3.02 past the plan's 250 GB a month |
| Fetch and index the 62 sources (4.05 GB) | 6.5 to 10 hours; steps 1 and 2 alone, 1 to 1.5 hours | $0.36; steps 1 and 2 alone, $0.11 |
| Work out the stored tables again (`compact`) | 2.5 to 4 hours (estimate: not timed whole) | none |
| Publish beside the old copy | not measured; uploads are not billed | $0.72 a month while both are kept |
| Pull once more, to check what was published | about 2.5 hours | $3.02 |

- **Steps 1 and 2 only:** about 9 to 11 hours of machine time and $6.16 once, then $0.72 a month.
- **All three:** about 14 to 19 hours and $6.41 once, then $0.72 a month.
- **Disk:** about 200 GB (estimate). The index is 57 GB before the load and about 2 GB more after,
  sorting its largest table takes a second copy of that table, the parts kept for reuse are 34 GB,
  and the check at the end is a second index. A cloud session has about 60 GB, so it cannot do this.
- The machine itself is not priced. Costs are list prices past the monthly allowance: inside it the
  downloads cost nothing.

## Steps

0. Merge PR 415 first: without it the build does not read the courts' endings, and paid judgments
   are listed as open. The fix that gives each debtor of a group filing their own judgment should be
   in too. Otherwise `compact` has to be run and published again.
1. `uv run python -m equity.search_index pull --cache data/search_index_parts`
2. `cp data/search_index.manifest.json <somewhere safe>`: the list the load is undone with. The
   export writes over the first one.
3. `uv run python -m equity.search_index build --remote --workers 6 --only <the sources of a step>`.
   Never plain `build` or `refresh`: they would load all 3,007 missing sources. Until 2026-12-30
   `--only` did not hold for supplements either, and one 2.6 MB source started a download of
   everything; `tests/test_index_only.py` now covers it.
4. `uv run python -m equity.search_index compact`. It has run out of disk with 11 GB free
   (`bankruptcy_facts`).
5. Check, before anything is shared:
   - each source's judgments, cases and names equal the stored counts;
   - ten judgments picked at random from each of ten sources are found by name, with the right
     amount and date;
   - no table has lost rows.
6. **Stop. Ask the owner.** Then `export`. It writes a folder of its own and switches the manifest last.
7. `uv run python -m equity.search_index --db data/check.duckdb pull` and repeat the ten lookups.
   Without `--db` it would replace the index just built.

## How to undo it

- **Before the export:** nothing shared has changed. Delete the local file.
- **After it:** put the manifest saved in step 2 back. The old parts are never overwritten or
  deleted, so the next `pull` gets the old index whole. No command does this yet: it is one upload,
  `store.upload("_search_index/manifest.json", <the saved file>)` on the store that
  `config/index_store.yaml` names. It needs the owner's yes, and it has not been rehearsed.
- Delete neither copy until the new one has been in use for a while: that is what the $0.72 a month
  buys.

## Tried on a few sources

Each was built into a small index of its own (`equity.county_index`, PR 457) and compared with storage.

| Source | Compared | Result |
|---|---|---|
| `ny.westchester.civil_judgments` | 196,572 parties, 72,149 cases, 101,244 judgments, 40,894 events | equal |
| `pa.butler.civil_judgments` | parties, cases, judgments | equal |
| `ny.westchester` pending actions | 75,763 parties, 19,207 documents, 12,171 cases, 6,794 links | equal |

Fifty records picked at random in each county were all found by reference. By name, 46 of 50 in
Westchester and 41 of 50 in Butler were in the first 200 hits; the others are names with more
records than that, such as banks.

A fourth trial (`ut.courts.weekly_judgments`) was stopped because of the `--only` fault above, and
its counts were not compared. No trial used the full index, so the `compact` time and the final size
are estimates.

## What a load changes for the reader

- With the court's endings read (PR 415), 17,709 Westchester, 14,364 Dauphin and 9,297 Lancaster
  cases are listed as paid or vacated instead of open.
- Butler has no endings stored, so its judgments show as open whether paid or not: the record
  cannot say.

## The sources

### Step 1: few files

| Source | Judgments | Endings and other events | Files | MB |
|---|---|---|---|---|
| `tx.harris.jp.civil_judgments` | 623,178 | 0 | 1,210 | 492 |
| `pa.northampton.civil_judgments` | 52,716 | 25,058 | 942 | 60 |
| `in.hamilton.judgment_dockets` | 51,558 | 0 | 185 | 54 |
| `pa.northampton.suit_judgments` | 9,334 | 2,121 | 936 | 15 |
| `pa.wayne.civil_judgments` | 7,706 | 2,798 | 9 | 11 |
| `ga.magistrate.civil_judgments` | 5,366 | 785 | 526 | 7 |
| `tx.dallas.county_civil_judgments` | 3,899 | 0 | 95 | 3 |
| `ut.courts.weekly_judgments` | 2,864 | 0 | 12 | 3 |
| `tn.davidson.circuit_judgments` | 1,969 | 2,124 | 1,604 | 9 |
| `tx.tarrant.county_civil_judgments` | 483 | 0 | 5 | under 1 |
| `ga.oconee.magistrate_judgments` | 164 | 122 | 244 | 1 |
| `tx.angelina.district_civil_judgments` | 70 | 0 | 29 | under 1 |
| `tx.calhoun.district_civil_judgments` | 66 | 0 | 81 | under 1 |
| `fl.palm_beach.sheriff_writ_sales` | 26 | 26 | 7 | under 1 |
| `tx.tarrant.constable3_writ_sales` | 23 | 0 | 6 | under 1 |
| `tx.fort_bend.constable_sales` | 9 | 9 | 14 | under 1 |

### Step 2: the pilot counties

| Source | Judgments | Endings and other events | Files | MB |
|---|---|---|---|---|
| `ny.westchester.civil_judgments` | 101,244 | 40,894 | 20,074 | 173 |
| `pa.dauphin.civil_judgments` | 84,879 | 22,978 | 19,322 | 151 |
| `pa.lancaster.civil_judgments` | 60,285 | 13,275 | 18,457 | 139 |
| `pa.butler.civil_judgments` | 27,799 | 0 | 16,455 | 99 |

### Step 3: the rest

| Source | Judgments | Endings and other events | Files | MB |
|---|---|---|---|---|
| `tx.travis.jp_civil_judgments` | 98,288 | 9,563 | 16,714 | 157 |
| `tx.denton.jp_civil_judgments` | 79,997 | 14,192 | 16,798 | 142 |
| `pa.cumberland.civil_judgments` | 70,647 | 9,243 | 19,876 | 176 |
| `oh.warren.judgment_liens` | 55,667 | 5,623 | 14,649 | 96 |
| `pa.washington.civil_judgments` | 43,386 | 15,943 | 4,699 | 72 |
| `pa.montgomery.civil_judgments` | 34,350 | 0 | 3,139 | 43 |
| `oh.wayne.judgment_liens` | 32,978 | 3,642 | 15,954 | 91 |
| `oh.allen.judgment_liens` | 31,601 | 0 | 13,274 | 81 |
| `pa.lackawanna.civil_judgments` | 25,538 | 9,817 | 17,217 | 102 |
| `oh.washington.judgment_liens` | 25,264 | 0 | 13,261 | 75 |
| `oh.sandusky.judgment_liens` | 23,057 | 2,716 | 14,330 | 75 |
| `oh.hancock.judgment_liens` | 19,960 | 0 | 11,639 | 65 |
| `pa.lycoming.civil_judgments` | 18,979 | 3,659 | 15,051 | 81 |
| `oh.columbiana.municipal_civil_judgments` | 18,728 | 5,887 | 18,127 | 91 |
| `pa.lebanon.civil_judgments` | 16,216 | 4,918 | 16,283 | 86 |
| `pa.indiana.civil_judgments` | 15,065 | 305 | 14,229 | 77 |
| `tx.montgomery.district_civil_judgments` | 14,360 | 4,404 | 15,760 | 92 |
| `oh.crawford.judgment_liens` | 14,166 | 0 | 11,391 | 56 |
| `oh.auglaize.judgment_liens` | 12,697 | 0 | 8,771 | 46 |
| `oh.wayne.municipal_civil_judgments` | 11,087 | 3,871 | 17,536 | 79 |
| `oh.portsmouth.municipal_civil_judgments` | 10,831 | 2,304 | 13,152 | 59 |
| `oh.columbiana.judgment_liens` | 9,941 | 2,378 | 18,194 | 69 |
| `oh.perrysburg.municipal_civil_judgments` | 9,325 | 3,385 | 14,242 | 62 |
| `oh.rocky_river.municipal_civil_judgments` | 9,313 | 2,526 | 16,632 | 71 |
| `pa.centre.civil_judgments` | 7,973 | 931 | 13,029 | 64 |
| `pa.greene.civil_judgments` | 7,428 | 96 | 12,508 | 59 |
| `oh.south_euclid.municipal_civil_judgments` | 7,390 | 2,426 | 9,252 | 41 |
| `pa.bradford.civil_judgments` | 6,765 | 2,282 | 13,912 | 71 |
| `oh.warren.county_civil_judgments` | 6,126 | 2,201 | 13,142 | 54 |
| `oh.meigs.judgment_liens` | 6,000 | 0 | 8,156 | 36 |
| `oh.butler_area3.county_civil_judgments` | 5,815 | 1,149 | 10,427 | 44 |
| `oh.butler_area2.county_civil_judgments` | 5,785 | 820 | 10,827 | 45 |
| `oh.hillsboro.municipal_civil_judgments` | 5,280 | 1,691 | 10,520 | 44 |
| `oh.cambridge.municipal_civil_judgments` | 5,214 | 1,135 | 11,417 | 47 |
| `oh.auglaize.municipal_civil_judgments` | 4,927 | 2,547 | 9,217 | 39 |
| `oh.coshocton.municipal_civil_judgments` | 4,691 | 1,566 | 11,179 | 45 |
| `tx.wise.civil_judgments` | 4,681 | 836 | 10,591 | 50 |
| `oh.gallipolis.municipal_civil_judgments` | 4,067 | 719 | 9,547 | 38 |
| `oh.lebanon.municipal_civil_judgments` | 3,756 | 1,248 | 9,801 | 39 |
| `oh.butler_area1.county_civil_judgments` | 3,557 | 884 | 8,808 | 35 |
| `ga.columbia.court_judgments` | 2,739 | 1,535 | 3,347 | 17 |
| `oh.noble.county_civil_judgments` | 1,157 | 422 | 4,840 | 18 |
