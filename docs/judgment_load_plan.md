# Loading the missing judgments into the shared index

Plan of 2026-12-30, rewritten 2027-01-01 for loading them as an *addition*
(`equity.index_additions`): the shared index is not rebuilt, pulled or moved. **Publishing needs
the owner's yes.** All four steps were published on 2027-01-01 and 2027-01-02 with that yes.

## Published

| Step | Addition | Sources | Judgments | Time to download and read |
|---|---|---|---|---|
| 1 | `add-20270101T171450747701Z` | 16 | 766,021 | 6 minutes |
| 2 | `add-20270101T174545175913Z` | 4 | 274,398 | 52 minutes |
| 3 and 4 | `add-20270101T205518046900Z` | 10 | 719,146 | 56 minutes |
| 3 and 4 | `add-20270101T220107453484Z` | 10 | 235,748 | 72 minutes |
| 3 and 4 | `add-20270101T231442600700Z` | 10 | 114,861 | 73 minutes |
| 3 and 4 | `add-20270102T002541387085Z` | 9 | 69,047 | 70 minutes |
| 3 and 4 | `add-20270102T013649133793Z` | 11 | 46,818 | 71 minutes |
| `pa.york.civil_judgments`, loaded since the plan | `add-20270102T014708768554Z` | 1 | 187,133 | 10 minutes |

Steps 3 and 4 and York downloaded 3.7 GB ($0.33 at list price). Together they are six additions, so
taking all of them back is six `undo` commands.

Checked: the rows read match the rows stored, but for Hamilton IN (below); judgments picked at
random, at least one from each court, were each found by the debtor's name and by reference; and
the judgments, their ids and their endings, downloaded again from the shared index, equal the files
published. Not checked: a pull of the whole index with them, which is a 34 GB download.

- York was being read again when the load began, so its stored files were old ones and new ones
  mixed. `--only` did not check for that and would have added them; it now leaves such a source
  out, as `--judgments` always did, and both leave out one that starts over while it downloads.
  York was added after its reading had finished. For the other 50, each progress file was compared
  again before publishing: only Polk's had changed, by a note that a refresh had failed.
- 253 rows are a judgment that storage holds twice: 184 in Montgomery PA, 45 in Polk IA, 19 in
  Lebanon PA, 4 in Centre PA and 1 in Butler OH area 2. They were added as stored. This was not
  counted for steps 1 and 2.
- Not in the index: `tx.denton.county_civil_judgments` (13,541 judgments), whose first build
  finished after the owner's yes, and what the courts already in it have filed since they were read.

- `in.hamilton.judgment_dockets` has 55,253 judgments and a stored count of 51,640. The progress
  files of two yearly folders (small claims 2020 and 2022) count no judgments, while their files
  hold 3,613. They were indexed.
- The first try stopped when storage answered HTTP 500 for one file of thousands. A build now
  downloads each file first and asks again for one that is refused.

## What was missing

70 stored sources with 2,217,965 judgments are not in the shared index (exported 2026-11-28), by
the counts in `docs/judgment_coverage.md` (2026-12-30), which hold 2,707,606 judgments in all. For
62 of them the file counts and sizes of the tables the index reads were listed from storage on
2026-12-30. The other eight were loaded since and were not listed: their size below is an estimate
at the same bytes a judgment, and `plan` gives the real one.

| Newer source | Judgments |
|---|---|
| `ia.polk.sheriff_writs` (each row is a writ the sheriff received; one judgment can have several) | 261,933 |
| `nv.clark.justice_civil_judgments` | 44,002 |
| `tx.williamson.jp_civil_judgments` | 39,391 |
| `ut.courts.judgment_documents` | 26,473 |
| `ga.clayton.court_judgments` | 6,237 |
| `ga.richmond.civil_judgments` | 3,947 |
| `ga.dougherty.magistrate_judgments` | 3,346 |
| `oh.sandusky.county_civil_judgments` | 2,857 |

The export of 2026-11-28 is also too old to have a table of court endings, so judgments already in
it can look open when they were paid. `plan` lists the courts in it that have endings in storage,
to be read again; they are not in the counts and sizes here.

None of the 70 is in `config/paused_sources.yaml`. Their terms were not read again for this plan.
`ca.dir.labor_judgments` stays out: it is not loaded and its paid status is not read.

## How many are searchable

| | Judgments | Of 2,707,606 |
|---|---|---|
| Before (counted in a pulled copy, 2027-01-01) | 489,680 | 18% |
| With steps 1 and 2 | 1,530,099 | 56% |
| With steps 3 and 4 | 2,715,719 | all |
| **Now: with York PA, loaded since** | 2,902,852 | |

It is over the total of 2026-12-30 because courts have filed more since, York was not in that total
and Hamilton held more than it counted. 261,933 of them are Polk IA's writs, where one judgment can
have several.

## In what order

| Step | Sources | Judgments | Files | Download | Fetch and index |
|---|---|---|---|---|---|
| 1. Those stored in few files | 16 | 759,431 (42%) | 5,905 | 0.66 GB | about 6 minutes |
| 2. The pilot counties | 4 | 274,207 (15%) | 74,308 | 0.56 GB | 50 to 75 minutes |
| 3. The rest | 42 | 794,792 (43%) | 521,438 | 2.83 GB | 5.5 to 9 hours |
| Steps 1 to 3 | 62 | 1,828,430 | 601,651 | 4.05 GB | 6.5 to 10 hours |
| 4. The eight newer sources | 8 | 388,186 | not listed | about 0.9 GB (estimate) | not known |

The time goes on the number of files, not their size: 1,000 to 1,570 files a minute in two county
builds on 2026-12-30. Step 3 would take minutes if its small files were merged in storage first.
Merging rewrites stored data, so it needs its own yes.

## What it takes

| | As an addition | As a full rebuild (the plan of 2026-12-30) |
|---|---|---|
| Download | about 4.9 GB, $0.44 | 71 GB, $6.41 |
| Time | 6.5 to 10 hours and step 4; steps 1 and 2 alone, 1 to 1.5 | 14 to 19 hours |
| Disk | a few GB: any machine, a GitHub one too | about 200 GB |
| Kept in storage | the addition, under 2 GB (estimate): about $0.04 a month | a second copy: $0.72 a month |
| To take it back | one command | one upload by hand |

Costs are list prices past the monthly allowance: inside it the downloads cost nothing. Each later
pull of the index downloads the additions too. Checking what was published with a pull of the whole
index is $3.02 and about 2.5 hours; the next session that needs the index does the same work.

## Steps

0. Merge PR 415 first (done 2026-12-31): without it the courts' endings are not read, and paid
   judgments are listed as open.
1. `uv run python -m equity.index_additions plan --judgments`: what is new or changed, its size
   and cost. It lists files and downloads none.
2. `uv run python -m equity.index_additions build --only <the sources of a step>`: reads them into
   `data/index_additions.duckdb`. It prints the judgments read beside those stored, and leaves out
   a source with under half of them or without its courts' endings.
3. Look up ten judgments picked at random in that file (`equity.search --db`).
4. **Stop. Ask the owner.** Then `uv run python -m equity.index_additions publish`. The shared
   manifest is switched last: until then a pull gets the index as it was.
5. Repeat the lookups in the next pulled copy.

Every session's code must have this change before it pulls: older code still works, and loads the
index without the additions.

## Keeping it current

`.github/workflows/judgment-index.yml` does steps 1, 2 and 4 by itself on Tuesdays, Thursdays and
Saturdays: new sources first, then the ones longest unread, at most 200,000 files and 6 GB a run.
It is **off** until the owner sets the repository variable `INDEX_ADDITIONS` to `on`. If every
source changed each week that is about 5 GB, $0.44 a week past the allowance. Step 3 alone is more
files than one run reads, so it would take three runs.

An addition whose every source was read again later is skipped by a pull; one that is partly
replaced is still downloaded whole. A full `refresh` folds them all into a new export.

## How to undo it

`uv run python -m equity.index_additions undo` takes back the last addition and puts the manifest
from before it in place. Nothing stored is deleted. It needs the owner's yes. It is refused when
something else was published since. Rehearsed in `tests/e2e/test_index_additions.py`, not on the
shared store.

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
its counts were not compared.

The addition itself was tried on 2027-01-01 with real rows from a local copy of the index: two
court sources (Citrus County FL and Harris County TX, 51,196 judgments) added to an index of three
others. The pulled result was compared with a full export of all five: 83 tables and 3,582,992
rows, no difference.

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
