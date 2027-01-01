# County reading guides

Each county writes the parcel on a recorded deed, loan or release in its own way: its parcel
number, a street address, a lot in a plat, or only the page of the loan it pays off. A guide
(`config/county_guides/<source_id>.yaml`) says how one county does it. One shared reader
(`equity.county_guides`) applies all of them, and one scorer (`equity.county_guide_score`) says how
often each rule is right. Patterns, fixed steps and lookup tables only: no AI, no scores.

```bash
uv run python -m equity.county_guides check                              # every guide is well formed
uv run python -m equity.county_guide_score pa.butler.recorder_index      # how often it is right
uv run python -m equity.county_guides run --source pa.butler.recorder_index   # write its links
uv run python -m equity.county_guide_table --write                       # the tables below
```

`run` needs every stored file of the index, of the owner list and of a second list that a rule reads
on this machine (`equity.lake_sync`: `pull-state`, then `pull`). Part of a county gives wrong links,
not only fewer: a number that two parcels share looks like one parcel's. So a county with a file
missing is not run and keeps the links it has. One file has no record to compare with,
`deed_links.parquet`: if its download failed, a deed's link could be written a second time, so look at
what `pull` says first.

`--sample` runs on part of a county in a folder of its own, never in `data/lake`. `run` writes only on
this machine (`data/lake/<source>/`), after `equity.deed_links` and before `equity.mortgage_links`,
which ties only documents that have no parcel yet. Publishing is a separate step for the owner.

## What a result means

- **links**: right at least 98 times in 100, over 150 or more documents checked with a fact the
  rule did not use. Only these are written.
- **possible**: under that, or too few documents to check. Shown in the tables, never written. A rule
  also stays possible when a check of 150 or more is under 95%, or one of 20 or more under 90%. The
  documents that no earlier rule ties, which are the ones a rule adds, get the same test by themselves
  (`alone`). Deeds are left out of that one after a rule on the list's last deed: a recent deed that is
  no parcel's last deed is seldom a sale.
- A document that names several parcels is counted apart (`several`): right when the owner check finds a
  right parcel and no wrong one. A rule that reads a lot writes such documents only with 95% of 20 or
  more right; any other rule, unless that check fails it. An index prints two lots for a house on one
  lot and a strip of the next, whose parcel is the neighbor's: in Canadian OK, 8 of 44 were right.
- Nothing is a score of a person or a debt. A document no rule reaches stays without a parcel.

The files of an index are split in two: a guide is written on the even ones and judged once on the
odd ones (`--half held`). `chance`, in each guide, is what the same check gives after the parcels
are shuffled among the documents.

| Check | What it compares |
|---|---|
| `owner` | the owner's side of the document with the names the owner list has for the parcel, on documents of the 6 months before the list's own date (`owners_as_of`). Someone who sold the parcel later counts as its owner, but a second list's own word on that sale does not count for the rule that reads that list |
| `deed` | the last deed the owner list prints for the parcel |
| another rule | two rules that read different facts (a number and a street) give the same parcel. For a lot learned from other documents, the rule that taught it counts only when that rule passed itself for that kind of document |
| `same_name`, `any_name`, `amount` | a release or assignment and the paper it names |

A rule on the county's own parcel number that passes on one kind of document counts as passed on the
others (`tested_on` says on which), unless that kind has a check of its own: 150 or more documents, 20
or more that are under 95%, or 5 or more that are mostly wrong. Such a kind is judged by its own check.

The figures carry the number of the rules they were measured with (`rules`). A guide whose rules
changed since (the order of its fields counts too), or that has no figures yet, is not run: the county
keeps the links it has until the guide is scored again (`check` says so).

## What `run` leaves out

A loan that is wrongly marked as paid looks like equity, so a release or another paper is not linked to
the loan it names when the two disagree:

- the release names less land than the loan: a builder's loan on 40 lots, released lot by lot. Text
  about the loan's land that the guide cannot read counts as more land, unless the release prints it too
- a partial release does not name exactly one whole parcel, or it is not one of the loan's
- the two papers are on different land: no parcel in common or, where one of them has none that is
  known, no printed number or lot
- the owners' names on the two papers have none in common, in the counties and for the kinds of paper
  where the check by names passed

`run` prints how many links it left out, and why, and how many it wrote the time before.

A street address ties nothing when both sides print a direction and they differ (12 N Main St, 12 S
Main St), whatever the guide's key leaves out.

**Waiting for the owner.** Rules that read a lot out of the legal text are measured and not
written: `docs/definitions.md` asks for an approved rule first. They are the column `lot rule`. That
includes a parcel number put together from a printed lot and block (`reads_lot: true`: Brevard FL,
and New Jersey, where town, block and lot are the parcel number). The owner approves them by putting
the day in `config/lot_rule.yaml`; from then on `run` writes the ones that passed, with the method
`legal_desc_rule`, so they can always be told apart, counted and taken out again.

## Second check by hand

On 29 December 2026, Claude agents that had not seen the guides judged 3,006 links in 44 counties, one
by one: held-out links of the rules that passed, mixed with false ones (another document's parcel).
Each was shown as the paper's own text beside the owner list's row.

| Links | Shown | Right | Cannot tell | Wrong |
|---|---:|---:|---:|---:|
| Rules that read no lot | 1,383 | 1,297 | 83 | 3 |
| Rules that read a lot (not written yet) | 892 | 675 | 189 | 28 |
| False ones mixed in | 731 | 655 caught | 75 | 1 taken for right |

The 3 are one rule in McLennan TX that did not look at the last word of a street, so a paper on Oak Rd
could take the parcel on Oak Dr. A paper that prints another last word than the list is not tied any
more. Of the 28, seven were one rule in Cumberland RI, taken out since; six are Pickens SC, where the
paper and the list print different numbers for a tract (probably the number before a split); three are
Brevard FL, the lot next door; the others are one or two in a county. The false one taken for right was
in Lucas OH, where the paper prints only the neighborhood.

## Adding a county

1. Take about 120 files spread over the whole index, and every file of the 6 months before the day
   the owner list runs to (most of the checks come from those).
2. Read 30 documents of each kind on the even files, and 10 parcel numbers of the owner list.
3. Write the rules, most exact first, and score them on the even half:
   `... county_guide_score <source> --half tune --show wrong` (also `--show misses`, `--show list-day`).
   What it prints holds names: for the screen, never for a file.
4. One run with `--half held --save` writes the figures into the guide. Never type a figure.
5. Write what cannot be reached under `not_possible`, with a count.
6. `uv run python -m equity.county_guide_table --write`.

A guide never holds a person's or company's name, a street address or a case number. Plat and town
names are fine.

## The file

```yaml
version: 1
source_id: pa.butler.recorder_index
roll:
  source_id: pa.butler.parcels    # the owner list
  county: "42019"                 # first five digits of parcel_uid
  owners_as_of: 2023-04-10        # the last day its owner names are known to be right
  owners_as_of_how: "..."
names: {split: '/\s*', skip: ['^IN RE$']}   # only when the index joins or decorates names
sides: {ASSIGNMENT: [assignor]}   # which stored role is the owner of the land, when not the default
tables: {district: {ADAMS TWP: "010"}}      # lookup tables for the step {table: name}
ties: []                          # tried in order; the first rule that gives a parcel wins
citations: []                     # how a document names an earlier paper
checks: []                        # facts the ties do not use
not_possible: [{what: , why: }]
measured:                         # written by --save
```

### Rules (`ties`)

| kind | A document gets a parcel when |
|---|---|
| `stored` | the loader already gave it one |
| `list_deed` | the owner list prints this document's book and page as a parcel's last deed |
| `same_paper` | a second stored list (`paper: {source_id, pattern}`) holds this very paper with its parcels: by book and page, by our document number, or (with a `document` reader) by a number of that list printed in our text. Its date must be within a year of ours |
| `number` | a key read from the document equals a key read from the owner list: a parcel number, town + block + lot, a street address |
| `same_lot` | it prints the same lot as documents the rules above tied to one parcel each |
| `lot_in_number` | the parcel number holds the lot, and the plat only as a code that documents tied above teach |
| `cited` | the paper it names (`citations`) has one |

A key that two parcels share ties nothing, and so does a lot whose teachers disagree. A `number` rule
that reads the document's own book and page needs the only document of its kind at that page, recorded
by the day the owner list was read. Every rule can
carry `doc_types: [DEED]` or `raw: [CODE]`, a `why`, and `fact: word` when it reads something else
than it seems to (rules on the same fact do not check each other). A `number` rule whose key holds a
lot or block read out of the legal text must say `reads_lot: true`, and a rule that reads the owner list's own legal text (`legal_desc_raw`) is
refused without it: it is measured, and written only
once the owner has approved that (`config/lot_rule.yaml`).

### Reading text (`document`, `roll`)

```yaml
document:
  from: legal_desc_raw       # or stored_parcel, instrument_number, book_page ('BOOK/PAGE')
  split: '\|'                # cut the text into pieces first
  skip: 'MINERAL'            # a piece that matches is not read
  carry: {town: 'TOWN: (\w+)'}    # printed once, in force for the pieces after it
  pattern: 'PARCEL: (?P<n>\S+)'   # named groups are the fields; every match counts
  part: 'P/O|PT OF'          # says it is part of a parcel: kept as a mark on the link
  steps: {n: [keep_alnum], town: [{table: district}]}
  key: '{town}|{n}'          # '{block?}' may be missing
roll:
  fields:
    n: {from: parid_raw, pattern: '^(\d{9})000$', steps: [keep_alnum]}
    # from: parid_raw, parcel_tail (parcel_uid without the county), legal_desc_raw (the land as the list describes it), situs_line1, situs_city, situs_zip5, deed
  key: '{n}'
```

Text is upper-cased and runs of spaces become one before a pattern is applied. Steps: `upper`,
`keep_alnum`, `strip_zeros`, `street` (one spelling of street words), `words` (sorted, distinct),
`{drop_left: 2}`, `{drop_right: 2}`, `{pad_left: 4}`, `{replace: {pattern: , with: }}`,
`{insert: {at: 3, text: '-'}}`, `{prefix: {when: , with: }}`, `{suffix: {when: , with: }}`,
`{keep: 'regex'}` (missing unless the whole value matches), `{table: name}` (missing when not in the
table), `{table_or_same: name}`.

For `lot_in_number`, `document.pattern` gives `plat` and the number's fields, and `roll.fields` gives
`code` and fields of the same names. `owner_teaches: true` also lets an owner who holds one parcel
with that lot teach the code (never an owner of more than 30 parcels). `min_teachers` sets how many
documents must agree.

### Naming an earlier paper (`citations`)

```yaml
citations:
  - id: printed_page
    document: {pattern: 'BK (?P<book>\d+) PG (?P<page>\d+)'}   # or (?P<number>...)
    doc_types: {RELEASE: releases, ASSIGNMENT: assigns, PARTIAL_RELEASE: partial_release}
    finds: [MORTGAGE, DEED_OF_TRUST]
  - {id: stored, stored: true}    # the index's own cross-reference
```

With `tests_ties: true`, a stored cross-reference also tests the parcels of releases, which the owner
list cannot: a release is right when the rule ties the one loan it cites to the same parcel. Loans
must have passed a check of their own first. The clerk may copy the land from the cited paper, so
test the releases that cite nothing by something else before relying on it, and say so in `why`.

The paper must be the only one of the wanted kinds at that place and recorded on or before the one
that names it. What `run` leaves out is listed above.

## Results

Every figure is from the held-out half. A document counts once, under the first rule that ties it:

- `stored`: the loader's own link, or a deed that `equity.deed_links` ties by book and page
- `run`: a rule that passed, written by `equity.county_guides run`. A link that is stored already is not
  written again: in trial runs that was nearly all of them in Trumbull OH and Douglas WA, and more than
  half in Forsyth NC, where these figures say how right the stored links are
- `lot rule`: passed, waits for the owner's approval
- `its loan`: a release or assignment with the parcel of the loan it names (passed)
- `unproven`: possible, not written

An index that is only partly loaded, or a sample of a large one, shows less than the whole index
would: lots are taught by other documents, and a release needs its loan.

<!-- tables: equity.county_guide_table -->

### Documents tied to a parcel, held-out half

| County | Kind | Documents | stored | run | lot rule | its loan | unproven | no parcel | main rule right |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Nevada CA | deeds | 1,875 |  |  |  |  | 20% | 80% | no check |
| Nevada CA | loans | 1,846 |  |  |  |  |  | 100% |  |
| Nevada CA | releases | 2,184 |  |  |  |  |  | 100% |  |
| Nevada CA | assignments | 470 |  |  |  |  |  | 100% |  |
| Garfield CO | deeds | 401 |  |  |  |  | 19% | 81% | 59 of 64 (owner) |
| Garfield CO | loans | 442 |  |  |  |  | 31% | 69% | 117 of 122 (owner) |
| Garfield CO | releases | 627 |  |  |  |  | 0% | 100% | no check |
| Garfield CO | assignments | 65 |  |  |  |  | 3% | 97% | no check |
| San Miguel CO | deeds | 203 |  |  |  |  | 90% | 10% | no check |
| San Miguel CO | loans | 119 |  |  |  |  |  | 100% |  |
| San Miguel CO | releases | 204 |  |  |  |  |  | 100% |  |
| New Castle DE | deeds | 3,098 | 92% | 1% | 0% |  |  | 8% | 4,001 of 4,037 (street_loose) |
| New Castle DE | loans | 4,509 | 1% | 91% | 1% |  |  | 7% | 2,563 of 2,577 (owner) |
| New Castle DE | releases | 4,817 | 0% |  |  | 0% | 89% | 11% | 1 of 1 (printed_number) |
| New Castle DE | assignments | 857 | 0% |  |  |  | 66% | 34% | no check |
| Sussex DE | deeds | 4,361 | 1% |  |  |  | 97% | 2% | 4,963 of 5,004 (deed) |
| Sussex DE | loans | 3,331 |  |  |  |  | 98% | 2% | 2,430 of 2,561 (owner) |
| Sussex DE | releases | 3,009 |  |  |  | 0% | 81% | 19% | no check |
| Sussex DE | assignments | 456 |  |  |  |  | 80% | 20% | no check |
| Brevard FL | deeds | 9,854 | 8% |  | 66% |  | 10% | 16% | 14,535 of 14,660 (deed) |
| Brevard FL | loans | 7,035 |  |  | 0% |  | 89% | 10% | 3,855 of 3,951 (owner) |
| Brevard FL | releases | 9,566 |  |  |  |  | 27% | 73% | no check |
| Brevard FL | assignments | 1,145 |  |  |  |  | 26% | 74% | no check |
| Citrus FL | deeds | 3,831 | 13% | 2% |  |  |  | 85% | 2,544 of 2,556 (printed_block) |
| Citrus FL | loans | 1,774 |  |  |  |  |  | 100% |  |
| Citrus FL | releases | 2,091 |  | 2% |  |  |  | 98% | 143 of 143 (printed_block) |
| Citrus FL | assignments | 244 |  |  |  |  |  | 100% |  |
| Duval FL | deeds | 7,602 | 2% | 14% | 32% |  | 1% | 51% | 50,135 of 50,447 (printed_number) |
| Duval FL | loans | 8,816 |  | 10% | 39% |  | 2% | 49% | 48,689 of 49,004 (printed_number) |
| Duval FL | releases | 10,679 |  | 2% | 5% | 1% | 2% | 89% | 11,244 of 11,324 (printed_number) |
| Duval FL | assignments | 3,858 |  | 1% | 11% | 3% | 1% | 85% | 1,376 of 1,382 (printed_number) |
| Gadsden FL | deeds | 9,224 | 11% |  |  |  | 22% | 68% | 178 of 184 (deed) |
| Gadsden FL | loans | 4,326 |  |  |  |  | 38% | 62% | 36 of 38 (owner) |
| Gadsden FL | releases | 4,940 |  |  |  |  | 12% | 88% | no check |
| Gadsden FL | assignments | 1,422 |  |  |  |  | 10% | 90% | 13 of 14 (owner) |
| Highlands FL | deeds | 2,280 | 13% |  |  |  |  | 87% | 2,830 of 2,879 (printed_block) |
| Highlands FL | loans | 812 |  |  |  |  |  | 100% |  |
| Highlands FL | releases | 1,286 |  |  |  |  |  | 100% |  |
| Highlands FL | assignments | 200 |  |  |  |  |  | 100% |  |
| Osceola FL | deeds | 21,431 |  |  |  |  |  | 100% |  |
| Osceola FL | loans | 7,454 |  |  |  |  |  | 100% |  |
| Osceola FL | releases | 8,140 |  |  |  |  |  | 100% |  |
| Osceola FL | assignments | 2,382 |  |  |  |  |  | 100% |  |
| Santa Rosa FL | deeds | 2,069 | 6% |  | 43% |  | 1% | 50% | 3,722 of 3,768 (deed) |
| Santa Rosa FL | loans | 1,715 |  |  | 53% |  | 0% | 46% | 1,276 of 1,295 (owner) |
| Santa Rosa FL | releases | 1,942 |  |  |  |  | 14% | 86% | no check |
| Santa Rosa FL | assignments | 488 |  |  |  |  | 22% | 78% | no check |
| Volusia FL | deeds | 31,250 | 12% |  | 38% |  | 3% | 47% | 6,817 of 6,860 (deed) |
| Volusia FL | loans | 19,583 |  |  | 54% |  | 11% | 35% | 1,974 of 1,992 (owner) |
| Volusia FL | releases | 22,285 |  |  |  |  | 6% | 94% | no check |
| Volusia FL | assignments | 3,913 |  |  |  |  | 12% | 88% | no check |
| Wakulla FL | deeds | 12,051 | 0% | 93% | 1% |  |  | 7% | 410 of 412 (owner) |
| Wakulla FL | loans | 7,068 |  |  |  |  | 1% | 99% | no check |
| Wakulla FL | releases | 6,904 |  |  |  |  | 0% | 100% | no check |
| Wakulla FL | assignments | 1,448 |  |  |  |  |  | 100% |  |
| Dougherty GA | deeds | 13,578 |  |  |  |  | 20% | 80% | 125 of 126 (plat_lot) |
| Dougherty GA | loans | 9,283 |  | 33% | 14% |  |  | 53% | 1,025 of 1,034 (plat_lot) |
| Dougherty GA | releases | 32,404 |  |  |  | 2% | 64% | 34% | 88 of 89 (plat_lot) |
| Dougherty GA | assignments | 4,138 |  |  |  | 6% | 36% | 58% | 84 of 85 (plat_lot) |
| Newton GA | deeds | 24,052 | 42% | 13% | 24% |  |  | 21% | 2,122 of 2,141 (printed_street) |
| Newton GA | loans | 24,900 |  | 42% | 37% |  |  | 21% | 468 of 470 (owner) |
| Newton GA | releases | 36,015 |  | 46% | 2% | 12% | 0% | 41% | 192 of 194 (printed_number) |
| Newton GA | assignments | 6,990 |  |  |  | 20% | 42% | 37% | 73 of 73 (owner) |
| Washington ID | deeds | 349 |  |  |  |  |  | 100% |  |
| Washington ID | loans | 214 |  |  |  |  |  | 100% |  |
| Washington ID | releases | 235 |  |  |  |  |  | 100% |  |
| Washington ID | assignments | 38 |  |  |  |  |  | 100% |  |
| Fayette KY | deeds | 2,080 |  |  |  |  | 90% | 10% | no check |
| Fayette KY | loans | 3,024 |  |  |  |  | 94% | 6% | no check |
| Fayette KY | releases | 4,574 |  |  |  | 1% | 48% | 51% | no check |
| Fayette KY | assignments | 254 |  |  |  |  | 71% | 29% | no check |
| Muskegon MI | deeds | 282 |  | 84% |  |  | 4% | 13% | 137 of 139 (printed_town_lot) |
| Muskegon MI | loans | 288 |  | 85% |  |  | 2% | 12% | 158 of 159 (printed_town_lot) |
| Muskegon MI | releases | 325 |  | 8% |  |  |  | 92% | as on mortgage |
| Muskegon MI | assignments | 94 |  | 64% |  |  | 5% | 31% | 39 of 39 (printed_town_lot) |
| Copiah MS | deeds | 256 |  |  |  |  |  | 100% |  |
| Copiah MS | loans | 144 |  |  |  |  |  | 100% |  |
| Copiah MS | releases | 163 |  | 71% |  |  |  | 29% | 252 of 256 (section) |
| DeSoto MS | deeds | 1,849 | 43% | 45% | 0% |  |  | 12% | 2,098 of 2,110 (deed) |
| DeSoto MS | loans | 2,371 |  | 88% | 1% |  |  | 12% | 1,438 of 1,448 (owner) |
| DeSoto MS | releases | 2,548 |  | 14% |  |  |  | 86% | as on deed of trust, deed |
| DeSoto MS | assignments | 257 |  |  |  |  |  | 100% |  |
| Lowndes MS | deeds | 467 |  |  |  |  |  | 100% |  |
| Lowndes MS | loans | 421 |  |  |  |  |  | 100% |  |
| Lowndes MS | releases | 646 |  | 30% |  |  |  | 70% | 759 of 763 (township) |
| Lowndes MS | assignments | 61 |  |  |  |  |  | 100% |  |
| Lewis and Clark MT | deeds | 749 |  |  |  |  | 8% | 92% | 45 of 45 (section) |
| Lewis and Clark MT | loans | 826 |  |  |  |  | 19% | 81% | 144 of 146 (section) |
| Lewis and Clark MT | releases | 132 |  |  |  |  | 8% | 92% | 8 of 8 (section) |
| Lewis and Clark MT | assignments | 85 |  |  |  |  | 26% | 74% | 20 of 21 (section) |
| Missoula MT | deeds | 1,004 |  | 3% |  |  | 11% | 86% | 64 of 64 (owner) |
| Missoula MT | loans | 1,025 |  | 8% |  |  | 10% | 82% | 96 of 98 (owner) |
| Missoula MT | releases | 1,133 |  | 1% |  |  | 10% | 90% | 10 of 10 (geo_code) |
| Missoula MT | assignments | 86 |  | 3% |  |  | 9% | 87% | 2 of 2 (geo_code) |
| Forsyth NC | deeds | 2,788 | 20% | 54% | 1% |  |  | 24% | 1,484 of 1,484 (owner) |
| Forsyth NC | loans | 3,021 |  |  | 29% |  |  | 71% | 641 of 641 (owner) |
| Forsyth NC | releases | 3,651 |  |  |  |  |  | 100% |  |
| Forsyth NC | assignments | 333 |  |  |  |  | 2% | 98% | 1 of 2 (owner) |
| Orange NC | deeds | 3,746 |  |  |  |  |  | 100% |  |
| Orange NC | loans | 4,101 |  |  |  |  |  | 100% |  |
| Orange NC | releases | 4,512 |  |  |  |  |  | 100% |  |
| Orange NC | assignments | 383 |  |  |  |  |  | 100% |  |
| Surry NC | deeds | 2,502 | 64% |  |  |  | 3% | 33% | 32 of 32 (street) |
| Surry NC | loans | 1,888 |  |  |  |  | 13% | 87% | no check |
| Surry NC | releases | 2,240 |  |  |  |  |  | 100% |  |
| Surry NC | assignments | 312 |  |  |  |  |  | 100% |  |
| Burlington NJ | deeds | 15,850 |  |  |  |  | 96% | 4% | no check |
| Burlington NJ | loans | 20,724 |  |  |  |  | 90% | 10% | no check |
| Burlington NJ | releases | 20,575 |  |  |  |  | 22% | 78% | no check |
| Burlington NJ | assignments | 5,243 |  |  |  |  | 22% | 78% | no check |
| Monmouth NJ | deeds | 3,739 |  |  | 84% |  | 1% | 16% | 558 of 569 (owner) |
| Monmouth NJ | loans | 4,664 |  |  | 81% |  | 0% | 19% | 822 of 831 (owner) |
| Monmouth NJ | releases | 6,627 |  |  |  |  | 21% | 79% | no check |
| Monmouth NJ | assignments | 2,712 |  |  |  |  | 23% | 77% | no check |
| Crawford OH | deeds | 7,552 |  |  |  |  |  | 100% |  |
| Crawford OH | loans | 6,536 |  |  |  |  |  | 100% |  |
| Crawford OH | releases | 6,928 |  |  |  |  |  | 100% |  |
| Crawford OH | assignments | 832 |  |  |  |  |  | 100% |  |
| Delaware OH | deeds | 1,687 | 88% |  | 1% |  |  | 11% | 1,395 of 1,399 (owner) |
| Delaware OH | loans | 2,460 | 0% |  | 38% |  |  | 62% | 936 of 940 (owner) |
| Delaware OH | releases | 2,914 |  |  |  | 1% | 8% | 91% | 1 of 1 (stored) |
| Delaware OH | assignments | 139 |  |  |  |  | 8% | 92% | no check |
| Hamilton OH | deeds | 3,205 | 51% |  | 1% |  | 0% | 48% | 3,898 of 3,971 (owner) |
| Hamilton OH | loans | 4,716 | 40% | 0% | 1% |  | 0% | 59% | 1 of 1 (owner) |
| Hamilton OH | releases | 4,827 | 23% |  |  |  | 2% | 75% | no check |
| Hamilton OH | assignments | 1,115 | 13% |  |  |  | 1% | 86% | no check |
| Lucas OH | deeds | 3,830 |  | 28% |  |  |  | 72% | 1,288 of 1,302 (owner) |
| Lucas OH | loans | 3,084 |  |  |  |  |  | 100% |  |
| Lucas OH | releases | 2,914 |  |  |  |  |  | 100% |  |
| Lucas OH | assignments | 663 |  |  |  |  |  | 100% |  |
| Meigs OH | deeds | 4,238 | 7% | 87% |  |  |  | 6% | 2,159 of 2,163 (town) |
| Meigs OH | loans | 2,774 |  |  |  |  |  | 100% |  |
| Meigs OH | releases | 2,858 |  |  |  |  |  | 100% |  |
| Meigs OH | assignments | 344 |  |  |  |  |  | 100% |  |
| Noble OH | deeds | 3,063 |  |  |  |  |  | 100% |  |
| Noble OH | loans | 2,091 |  |  |  |  |  | 100% |  |
| Noble OH | releases | 1,960 |  |  |  |  |  | 100% |  |
| Noble OH | assignments | 214 |  |  |  |  |  | 100% |  |
| Trumbull OH | deeds | 1,731 |  | 98% | 0% |  |  | 1% | 1,270 of 1,280 (owner) |
| Trumbull OH | loans | 1,204 |  | 89% | 2% |  |  | 10% | 1,125 of 1,133 (owner) |
| Trumbull OH | releases | 1,125 |  | 10% | 1% | 10% |  | 78% | 272 of 273 (printed_number) |
| Trumbull OH | assignments | 204 |  | 21% |  |  | 6% | 73% | as on deed, mortgage |
| Union OH | deeds | 1,906 |  |  |  |  |  | 100% |  |
| Union OH | loans | 2,438 |  |  |  |  |  | 100% |  |
| Union OH | releases | 2,162 |  |  |  |  |  | 100% |  |
| Union OH | assignments | 169 |  |  |  |  |  | 100% |  |
| Canadian OK | deeds | 44,277 |  |  | 76% |  |  | 24% | 1,036 of 1,043 (owner) |
| Canadian OK | loans | 42,238 |  |  | 83% |  |  | 17% | 1,355 of 1,366 (owner) |
| Canadian OK | releases | 44,330 |  |  | 64% |  |  | 36% | 331 of 332 (cited_loan) |
| Canadian OK | assignments | 4,692 |  |  |  |  | 79% | 21% | no check |
| Wasco OR | deeds | 204 |  |  |  |  | 49% | 51% | 46 of 46 (owner) |
| Wasco OR | loans | 151 |  |  |  |  | 51% | 49% | 63 of 64 (owner) |
| Wasco OR | releases | 78 |  |  |  |  | 10% | 90% | no check |
| Wasco OR | assignments | 22 |  |  |  |  | 23% | 77% | no check |
| Butler PA | deeds | 1,504 |  | 88% | 2% |  |  | 11% | 2,059 of 2,086 (printed_number) |
| Butler PA | loans | 1,809 |  | 95% | 0% |  |  | 5% | 3,809 of 3,835 (printed_street) |
| Butler PA | releases | 2,072 |  | 83% | 4% |  | 0% | 13% | 2,302 of 2,315 (printed_street) |
| Butler PA | assignments | 192 |  | 88% |  |  | 1% | 12% | 354 of 358 (printed_street) |
| Chester PA | deeds | 3,453 | 10% | 79% |  |  | 1% | 10% | 7,942 of 7,950 (deed) |
| Chester PA | loans | 6,420 |  | 96% |  |  |  | 4% | 22,646 of 22,652 (printed_town) |
| Chester PA | releases | 5,998 |  | 95% |  |  |  | 5% | 21,532 of 21,537 (printed_town) |
| Chester PA | assignments | 592 |  | 95% |  |  |  | 5% | 2,340 of 2,341 (printed_town) |
| Dauphin PA | deeds | 1,863 |  | 99% |  |  |  | 1% | 1,238 of 1,246 (owner) |
| Dauphin PA | loans | 2,355 |  | 100% |  |  |  | 0% | 1,726 of 1,742 (owner) |
| Dauphin PA | releases | 3,003 |  | 100% |  |  |  | 0% | as on mortgage, deed |
| Dauphin PA | assignments | 391 |  | 100% |  |  |  |  | as on mortgage, deed |
| Cumberland RI | deeds | 259 | 85% |  |  |  |  | 15% | no check |
| Cumberland RI | loans | 359 | 89% |  |  |  | 1% | 11% | no check |
| Cumberland RI | releases | 489 | 88% |  |  |  |  | 12% | no check |
| Cumberland RI | assignments | 42 | 93% |  |  |  |  | 7% | no check |
| Horry SC | deeds | 9,360 | 11% | 6% |  |  | 1% | 82% | 10,609 of 10,644 (deed) |
| Horry SC | loans | 6,862 | 0% |  | 9% |  |  | 91% | 1,956 of 1,992 (owner) |
| Horry SC | releases | 4,846 | 0% |  |  |  |  | 100% | no check |
| Horry SC | assignments | 622 |  |  |  |  |  | 100% |  |
| Pickens SC | deeds | 29,516 | 82% |  | 1% |  |  | 17% | 972 of 992 (owner) |
| Pickens SC | loans | 20,288 | 82% |  | 4% |  |  | 14% | 729 of 737 (owner) |
| Pickens SC | releases | 20,600 | 4% |  |  | 32% | 0% | 64% | 415 of 418 (stored_number) |
| Pickens SC | assignments | 2,783 | 13% |  |  | 26% |  | 62% | 151 of 153 (stored_number) |
| Dallam TX | deeds | 885 |  |  |  |  |  | 100% |  |
| Dallam TX | loans | 680 |  |  |  |  |  | 100% |  |
| Dallam TX | releases | 706 |  |  |  |  |  | 100% |  |
| Dallam TX | assignments | 77 |  |  |  |  |  | 100% |  |
| Fayette TX | deeds | 1,541 |  |  |  |  |  | 100% |  |
| Fayette TX | loans | 854 |  |  |  |  |  | 100% |  |
| Fayette TX | releases | 825 |  |  |  |  |  | 100% |  |
| Fayette TX | assignments | 147 |  |  |  |  |  | 100% |  |
| Lubbock TX | deeds | 3,501 |  |  |  |  |  | 100% |  |
| Lubbock TX | loans | 3,064 |  |  |  |  |  | 100% |  |
| Lubbock TX | releases | 3,262 |  |  |  |  |  | 100% |  |
| Lubbock TX | assignments | 563 |  |  |  |  |  | 100% |  |
| McLennan TX | deeds | 2,357 |  | 9% |  |  | 2% | 89% | 190 of 192 (town) |
| McLennan TX | loans | 1,916 |  | 52% |  |  | 5% | 43% | 1,925 of 1,942 (town) |
| McLennan TX | releases | 1,770 |  | 37% |  |  | 7% | 56% | 1,318 of 1,328 (town) |
| McLennan TX | assignments | 246 |  |  |  |  | 30% | 70% | 117 of 120 (town) |
| Taylor TX | deeds | 3,301 |  |  |  |  |  | 100% |  |
| Taylor TX | loans | 3,141 |  |  |  |  |  | 100% |  |
| Taylor TX | releases | 2,669 |  |  |  |  |  | 100% |  |
| Taylor TX | assignments | 164 |  |  |  |  |  | 100% |  |
| Wichita TX | deeds | 1,336 |  |  |  |  | 35% | 65% | no check |
| Wichita TX | loans | 893 |  |  |  |  |  | 100% |  |
| Wichita TX | releases | 1,268 |  |  |  |  |  | 100% |  |
| Wichita TX | assignments | 190 |  |  |  |  |  | 100% |  |
| Williamson TX | deeds | 3,517 |  | 93% | 1% |  | 0% | 6% | 310 of 310 (town) |
| Williamson TX | loans | 3,735 |  |  | 52% |  | 1% | 48% | 152 of 152 (town) |
| Williamson TX | releases | 4,293 |  |  |  |  | 4% | 96% | 14 of 14 (town) |
| Williamson TX | assignments | 520 |  |  |  |  | 7% | 93% | no check |
| Iron UT | deeds | 960 |  |  |  |  | 94% | 6% | no check |
| Iron UT | loans | 674 |  |  |  |  | 94% | 6% | no check |
| Iron UT | releases | 22 |  |  |  |  | 91% | 9% | no check |
| Iron UT | assignments | 65 |  |  |  |  | 91% | 9% | no check |
| Kane UT | deeds | 403 |  |  |  |  | 100% | 0% | no check |
| Kane UT | loans | 119 |  |  |  |  | 100% |  | no check |
| Kane UT | releases | 59 |  |  |  |  | 98% | 2% | no check |
| Sevier UT | deeds | 459 |  | 99% |  |  |  | 1% | 146 of 148 (owner) |
| Sevier UT | loans | 276 |  | 99% |  |  |  | 1% | 160 of 162 (owner) |
| Sevier UT | assignments | 25 |  | 96% |  |  |  | 4% | as on deed of trust |
| Summit UT | deeds | 1,947 |  |  |  |  | 98% | 2% | no check |
| Summit UT | loans | 894 |  |  |  |  | 98% | 2% | no check |
| Summit UT | releases | 178 |  |  |  |  | 67% | 33% | no check |
| Summit UT | assignments | 109 |  |  |  |  | 97% | 3% | no check |
| Tooele UT | deeds | 990 |  |  |  |  | 99% | 1% | no check |
| Tooele UT | loans | 1,158 |  |  |  |  | 99% | 1% | no check |
| Tooele UT | releases | 82 |  |  |  |  | 66% | 34% | no check |
| Utah UT | deeds | 9,489 | 94% |  |  |  |  | 6% | 4,117 of 4,149 (plat_and_lot) |
| Utah UT | loans | 10,783 | 98% |  |  |  |  | 2% | 5,369 of 5,420 (plat_and_lot) |
| Utah UT | releases | 9,528 | 96% |  |  | 0% |  | 4% | 4,428 of 4,478 (plat_and_lot) |
| Utah UT | assignments | 511 | 95% |  |  |  |  | 5% | 172 of 177 (plat_and_lot) |
| Benton WA | deeds | 4,280 |  |  |  |  |  | 100% |  |
| Benton WA | loans | 5,283 |  |  |  |  |  | 100% |  |
| Benton WA | releases | 5,176 |  |  |  |  |  | 100% |  |
| Benton WA | assignments | 491 |  |  |  |  |  | 100% |  |
| Cowlitz WA | deeds | 956 |  | 98% |  |  |  | 2% | 353 of 357 (owner) |
| Cowlitz WA | loans | 1,245 |  | 98% |  |  |  | 2% | 503 of 503 (owner) |
| Cowlitz WA | releases | 1,449 |  | 35% |  |  |  | 65% | as on deed of trust, deed |
| Cowlitz WA | assignments | 126 |  | 56% |  |  |  | 44% | as on deed of trust, deed |
| Douglas WA | deeds | 485 |  | 48% | 14% |  |  | 38% | 410 of 413 (stored_number) |
| Douglas WA | loans | 431 |  | 57% | 8% |  | 2% | 34% | 307 of 307 (owner) |
| Douglas WA | releases | 506 |  | 12% | 3% |  |  | 85% | as on deed, deed of trust |
| Douglas WA | assignments | 41 |  | 10% |  |  | 12% | 78% | 21 of 21 (stored_number) |
| Island WA | deeds | 1,020 |  | 96% |  |  |  | 4% | 767 of 777 (printed_block_lot) |
| Island WA | loans | 1,200 |  | 96% |  |  |  | 4% | 956 of 973 (printed_block_lot) |
| Island WA | releases | 718 |  | 1% |  |  | 4% | 95% | 1 of 1 (printed_block_lot) |
| Island WA | assignments | 90 |  | 3% |  |  | 4% | 92% | 2 of 2 (printed_number) |
| Jefferson WA | deeds | 247 |  | 96% |  |  |  | 4% | 178 of 178 (printed_plat) |
| Jefferson WA | loans | 372 |  | 97% |  |  |  | 3% | 374 of 375 (printed_plat) |
| Jefferson WA | assignments | 60 |  | 58% |  |  |  | 42% | 30 of 30 (printed_plat) |
| Lewis WA | deeds | 1,020 |  |  |  |  | 95% | 5% | no check |
| Lewis WA | loans | 1,020 |  |  |  |  | 97% | 3% | no check |
| Lewis WA | releases | 1,123 |  |  |  |  | 47% | 53% | no check |
| Lewis WA | assignments | 127 |  |  |  |  | 69% | 31% | no check |
| Pacific WA | deeds | 517 |  |  |  |  | 80% | 20% | no check |
| Pacific WA | loans | 249 |  |  |  |  |  | 100% |  |
| Pacific WA | releases | 320 |  |  |  |  |  | 100% |  |
| Pacific WA | assignments | 46 |  |  |  |  |  | 100% |  |
| Spokane WA | deeds | 4,395 |  |  |  |  | 92% | 8% | 474 of 485 (printed_section) |
| Spokane WA | loans | 5,221 |  | 96% |  |  |  | 4% | 567 of 578 (printed_section) |
| Spokane WA | releases | 1,207 |  | 1% |  |  | 2% | 97% | 1 of 1 (printed_number) |
| Spokane WA | assignments | 678 |  | 2% |  |  | 6% | 92% | 1 of 1 (printed_section) |
| Walla Walla WA | deeds | 413 |  |  |  |  | 93% | 7% | 146 of 149 (printed_block) |
| Walla Walla WA | loans | 410 |  |  |  |  | 94% | 6% | 149 of 152 (printed_block) |
| Walla Walla WA | releases | 475 |  |  |  |  | 2% | 98% | 2 of 2 (printed_plat) |
| Walla Walla WA | assignments | 49 |  |  |  |  | 4% | 96% | 1 of 1 (printed_plat) |
| Whatcom WA | deeds | 1,652 |  | 94% |  |  |  | 6% | 958 of 971 (owner) |
| Whatcom WA | loans | 1,902 |  | 97% |  |  |  | 3% | 904 of 910 (owner) |
| Whatcom WA | releases | 1,327 |  | 68% |  |  |  | 32% | as on deed of trust, deed |
| Whatcom WA | assignments | 124 |  | 83% |  |  |  | 17% | as on deed of trust, deed |
| Boone WV | deeds | 150 | 48% |  |  |  |  | 52% | 11 of 11 (owner) |
| Boone WV | loans | 40 |  |  |  |  |  | 100% |  |
| Boone WV | releases | 132 |  |  |  |  |  | 100% |  |
| Cabell WV | deeds | 14,101 | 58% | 27% |  |  | 7% | 9% | 3,528 of 3,587 (printed_number) |
| Cabell WV | loans | 11,281 |  |  |  |  | 20% | 80% | 79 of 83 (owner) |
| Cabell WV | releases | 22,632 |  |  |  |  | 5% | 95% | 45 of 46 (same_address) |
| Cabell WV | assignments | 3,256 |  |  |  |  | 6% | 94% | 13 of 13 (owner) |
| Fayette WV | deeds | 238 | 68% |  |  |  |  | 32% | 37 of 37 (owner) |
| Fayette WV | loans | 127 |  |  |  |  |  | 100% |  |
| Fayette WV | releases | 312 |  |  |  |  |  | 100% |  |
| Fayette WV | assignments | 30 |  |  |  |  |  | 100% |  |
| Grant WV | deeds | 92 | 71% | 11% |  |  | 8% | 11% | 212 of 214 (printed_number) |
| Grant WV | loans | 44 |  |  |  |  | 2% | 98% | no check |
| Grant WV | releases | 128 |  |  |  |  |  | 100% |  |
| Greenbrier WV | deeds | 272 | 54% |  |  |  | 25% | 21% | 1,378 of 1,437 (printed_number) |
| Greenbrier WV | loans | 144 |  |  |  |  |  | 100% |  |
| Greenbrier WV | releases | 340 |  |  |  |  |  | 100% |  |
| Greenbrier WV | assignments | 21 |  |  |  |  |  | 100% |  |
| Hancock WV | deeds | 162 | 66% |  |  |  |  | 34% | 11 of 11 (owner) |
| Hancock WV | loans | 121 |  |  |  |  |  | 100% |  |
| Hancock WV | releases | 206 |  |  |  |  |  | 100% |  |
| Hancock WV | assignments | 25 |  |  |  |  |  | 100% |  |
| Jefferson WV | deeds | 12,493 | 54% |  | 4% |  | 8% | 34% | 485 of 485 (owner) |
| Jefferson WV | loans | 14,551 |  |  | 28% |  | 8% | 64% | 153 of 153 (owner) |
| Jefferson WV | releases | 21,808 |  |  |  |  | 9% | 91% | no check |
| Jefferson WV | assignments | 1,729 |  |  |  |  | 12% | 88% | 16 of 16 (owner) |
| Lewis WV | deeds | 145 | 43% |  |  |  |  | 57% | 21 of 21 (owner) |
| Lewis WV | loans | 64 |  |  |  |  |  | 100% |  |
| Lewis WV | releases | 148 |  |  |  |  |  | 100% |  |
| Lincoln WV | deeds | 120 | 60% |  |  |  | 11% | 29% | 190 of 228 (printed_sub) |
| Lincoln WV | loans | 40 |  |  |  |  |  | 100% |  |
| Lincoln WV | releases | 105 |  |  |  |  |  | 100% |  |
| Marion WV | deeds | 101 |  |  |  |  |  | 100% |  |
| Marion WV | loans | 81 |  |  |  |  |  | 100% |  |
| Marion WV | releases | 166 |  |  |  |  |  | 100% |  |
| Marshall WV | deeds | 91 |  |  |  |  |  | 100% |  |
| Marshall WV | loans | 45 |  |  |  |  |  | 100% |  |
| Marshall WV | releases | 137 |  |  |  |  |  | 100% |  |
| Mason WV | deeds | 31 |  |  |  |  |  | 100% |  |
| Mason WV | loans | 20 |  |  |  |  |  | 100% |  |
| Mason WV | releases | 74 |  |  |  |  |  | 100% |  |
| Mineral WV | deeds | 145 | 68% |  |  |  | 21% | 11% | 631 of 659 (printed_number) |
| Mineral WV | loans | 128 |  |  |  |  |  | 100% |  |
| Mineral WV | releases | 208 |  |  |  |  |  | 100% |  |
| Nicholas WV | deeds | 162 | 52% |  |  |  |  | 48% | 11 of 11 (owner) |
| Nicholas WV | loans | 86 |  |  |  |  |  | 100% |  |
| Nicholas WV | releases | 193 |  |  |  |  |  | 100% |  |
| Nicholas WV | assignments | 24 |  |  |  |  |  | 100% |  |
| Ohio WV | deeds | 206 | 61% |  |  |  |  | 39% | 13 of 13 (owner) |
| Ohio WV | loans | 175 |  |  |  |  |  | 100% |  |
| Ohio WV | releases | 363 |  |  |  |  |  | 100% |  |
| Ohio WV | assignments | 21 |  |  |  |  |  | 100% |  |
| Pendleton WV | deeds | 65 | 65% |  |  |  | 15% | 20% | 173 of 183 (printed_sub) |
| Pendleton WV | loans | 31 |  |  |  |  |  | 100% |  |
| Pendleton WV | releases | 52 |  |  |  |  |  | 100% |  |
| Pleasants WV | deeds | 45 | 51% |  |  |  |  | 49% | no check |
| Pleasants WV | loans | 24 |  |  |  |  |  | 100% |  |
| Pleasants WV | releases | 66 |  |  |  |  |  | 100% |  |
| Pocahontas WV | deeds | 167 | 63% |  |  |  |  | 37% | 11 of 11 (owner) |
| Pocahontas WV | loans | 69 |  |  |  |  |  | 100% |  |
| Pocahontas WV | releases | 151 |  |  |  |  |  | 100% |  |
| Preston WV | deeds | 265 | 74% | 11% |  |  | 8% | 8% | 725 of 729 (printed_number) |
| Preston WV | loans | 134 |  |  |  |  |  | 100% |  |
| Preston WV | releases | 253 |  |  |  |  |  | 100% |  |
| Randolph WV | deeds | 189 | 59% |  |  |  |  | 41% | 8 of 8 (owner) |
| Randolph WV | loans | 124 |  |  |  |  |  | 100% |  |
| Randolph WV | releases | 244 |  |  |  |  |  | 100% |  |
| Randolph WV | assignments | 31 |  |  |  |  |  | 100% |  |
| Ritchie WV | deeds | 136 | 37% |  |  |  |  | 63% | 3 of 3 (owner) |
| Ritchie WV | loans | 32 |  |  |  |  |  | 100% |  |
| Ritchie WV | releases | 46 |  |  |  |  |  | 100% |  |
| Ritchie WV | assignments | 24 |  |  |  |  |  | 100% |  |
| Roane WV | deeds | 150 | 54% |  |  |  | 13% | 33% | 222 of 238 (printed_number) |
| Roane WV | loans | 51 |  |  |  |  |  | 100% |  |
| Roane WV | releases | 107 |  |  |  |  |  | 100% |  |
| Taylor WV | deeds | 106 | 53% |  |  |  |  | 47% | 6 of 6 (owner) |
| Taylor WV | loans | 53 |  |  |  |  |  | 100% |  |
| Taylor WV | releases | 140 |  |  |  |  |  | 100% |  |
| Tucker WV | deeds | 84 | 56% |  |  |  | 1% | 43% | 6 of 6 (owner) |
| Tucker WV | loans | 49 |  |  |  |  |  | 100% |  |
| Tucker WV | releases | 62 |  |  |  |  |  | 100% |  |
| Tyler WV | deeds | 263 | 14% |  |  |  | 17% | 69% | 139 of 146 (deed) |
| Tyler WV | loans | 39 |  |  |  |  | 3% | 97% | no check |
| Tyler WV | releases | 93 |  |  |  |  |  | 100% |  |
| Wayne WV | deeds | 199 | 75% |  |  |  |  | 25% | 21 of 21 (owner) |
| Wayne WV | loans | 119 |  |  |  |  |  | 100% |  |
| Wayne WV | releases | 334 |  |  |  |  |  | 100% |  |
| Wayne WV | assignments | 23 |  |  |  |  |  | 100% |  |
| Wirt WV | deeds | 1,785 | 49% |  |  |  |  | 51% | 19 of 20 (owner) |
| Wirt WV | loans | 563 |  |  |  |  |  | 100% |  |
| Wirt WV | releases | 1,137 |  |  |  |  |  | 100% |  |
| Wirt WV | assignments | 114 |  |  |  |  |  | 100% |  |
| Wood WV | deeds | 329 | 59% |  |  |  |  | 41% | 56 of 56 (owner) |
| Wood WV | loans | 375 |  |  |  |  |  | 100% |  |
| Wood WV | releases | 744 |  |  |  |  |  | 100% |  |
| Wood WV | assignments | 65 |  |  |  |  |  | 100% |  |

`stored` counts the deeds `equity.deed_links` ties by the page the owner list prints. Not in `config/deed_links.yaml` yet, so not written: Citrus FL, Osceola FL.

### Papers tied to the earlier paper they name, held-out half

| County | Kind | Rule | Documents | name a paper | found | same person on both | result |
|---|---|---|---:|---:|---:|---|---|
| San Miguel CO | release | stored | 204 | 97% | 5% | 9 of 9 (any_name) | possible |
| New Castle DE | release | stored | 4,817 | 95% | 2% | 266 of 267 (any_name) | links |
| New Castle DE | assignment | stored | 857 | 95% | 2% | 133 of 134 (any_name) | possible |
| Sussex DE | release | stored | 3,009 | 79% | 4% | 239 of 241 (any_name) | links |
| Sussex DE | assignment | stored | 456 | 47% | 3% | 41 of 43 (any_name) | possible |
| Sussex DE | partial release | stored | 174 | 59% | 6% | 13 of 13 (same_name) | possible |
| Sussex DE | release | printed_loan | 3,009 | 95% | 5% | 243 of 245 (any_name) | links |
| Sussex DE | assignment | printed_loan_assigned | 456 | 67% | 3% | 39 of 41 (any_name) | possible |
| Sussex DE | partial release | printed_statement | 174 | 97% | 6% | 17 of 17 (same_name) | possible |
| Duval FL | release | printed_page | 10,679 | 26% | 5% | 510 of 525 (any_name) | possible |
| Duval FL | assignment | printed_page | 3,858 | 37% | 10% | 1,172 of 1,187 (amount) | possible |
| Duval FL | partial release | printed_page_part | 744 | 34% | 21% | 194 of 214 (any_name) | possible |
| Gadsden FL | release | printed_page | 4,940 | 94% | 34% | 1,586 of 1,589 (any_name) | links |
| Gadsden FL | assignment | printed_page | 1,422 | 95% | 21% | 301 of 301 (any_name) | links |
| Gadsden FL | partial release | printed_page | 110 | 95% | 39% | 35 of 35 (any_name) | possible |
| Highlands FL | release | loan_page | 1,286 | 94% | 13% | 1,146 of 1,155 (any_name) | links |
| Highlands FL | assignment | loan_page | 200 | 78% | 10% | 86 of 223 (any_name) | possible |
| Highlands FL | partial release | loan_page | 40 | 92% | 48% | 125 of 132 (same_name) | possible |
| Highlands FL | release | lien_page | 1,286 | 94% | 2% | 306 of 309 (any_name) | possible |
| Highlands FL | partial release | lien_page | 40 | 92% | 2% | 7 of 7 (any_name) | possible |
| Highlands FL | release | builders_lien_page | 1,286 | 94% | 1% | 57 of 60 (any_name) | possible |
| Osceola FL | release | stored | 8,140 | 79% | 6% | 419 of 426 (any_name) | links |
| Santa Rosa FL | release | printed_page | 1,942 | 19% | 12% | 1,010 of 1,026 (any_name) | possible |
| Santa Rosa FL | assignment | printed_page | 488 | 27% | 9% | 733 of 836 (any_name) | possible |
| Santa Rosa FL | partial release | printed_page | 149 | 26% | 3% | 84 of 85 (any_name) | possible |
| Dougherty GA | release | stored | 32,404 | 100% | 72% | 22,944 of 22,994 (any_name) | links |
| Dougherty GA | assignment | stored | 4,138 | 72% | 23% | 813 of 827 (any_name) | links |
| Newton GA | release | stored | 36,015 | 100% | 57% | 19,920 of 20,022 (any_name) | links |
| Newton GA | assignment | stored | 6,990 | 89% | 40% | 2,484 of 2,502 (any_name) | links |
| Washington ID | release | printed_number | 235 | 99% | 39% | 171 of 171 (any_name) | links |
| Washington ID | assignment | printed_number | 38 | 100% | 11% | 4 of 6 (any_name) | possible |
| Fayette KY | release | stored | 4,574 | 100% | 2% | 453 of 458 (any_name) | links |
| Fayette KY | assignment | stored | 254 | 100% | 4% | 34 of 43 (any_name) | possible |
| Lewis and Clark MT | release | stored | 132 | 31% | 3% | no check | possible |
| Lewis and Clark MT | assignment | stored | 85 | 60% | 13% | 8 of 9 (any_name) | possible |
| Forsyth NC | release | stored | 3,651 | 99% | 4% | 140 of 140 (any_name) | possible |
| Forsyth NC | assignment | stored | 333 | 98% | 6% | 34 of 34 (any_name) | possible |
| Orange NC | release | printed_page | 4,512 | 100% | 8% | 336 of 336 (same_name) | links |
| Orange NC | assignment | printed_page | 383 | 71% | 5% | 19 of 20 (same_name) | possible |
| Orange NC | partial release | printed_page | 89 | 100% | 8% | 7 of 7 (same_name) | possible |
| Surry NC | release | printed_page | 2,240 | 100% | 12% | 619 of 620 (any_name) | links |
| Surry NC | assignment | printed_page | 312 | 74% | 8% | 63 of 64 (any_name) | possible |
| Surry NC | partial release | printed_page | 20 | 100% | 20% | 14 of 14 (same_name) | possible |
| Crawford OH | release | printed_page | 6,928 | 99% | 34% | 2,278 of 2,291 (any_name) | links |
| Crawford OH | assignment | printed_page | 832 | 98% | 34% | 265 of 271 (any_name) | possible |
| Crawford OH | partial release | printed_page | 189 | 99% | 52% | 93 of 94 (same_name) | possible |
| Delaware OH | release | stored | 2,914 | 98% | 7% | 899 of 900 (any_name) | links |
| Delaware OH | assignment | stored | 139 | 96% | 11% | 55 of 55 (any_name) | possible |
| Lucas OH | release | stored | 2,914 | 90% | 10% | 458 of 459 (any_name) | links |
| Lucas OH | assignment | stored | 663 | 75% | 13% | 151 of 155 (any_name) | possible |
| Meigs OH | release | printed_page | 2,858 | 91% | 31% | 874 of 884 (any_name) | links |
| Meigs OH | assignment | printed_page | 344 | 77% | 11% | 38 of 38 (any_name) | possible |
| Meigs OH | partial release | printed_page | 92 | 45% | 16% | 13 of 13 (any_name) | possible |
| Noble OH | release | printed_page | 1,960 | 98% | 40% | 779 of 781 (any_name) | links |
| Noble OH | assignment | printed_page | 214 | 63% | 13% | 23 of 25 (any_name) | possible |
| Noble OH | partial release | printed_page | 109 | 6% | 2% | 2 of 2 (same_name) | possible |
| Trumbull OH | release | stored | 1,125 | 96% | 17% | 1,035 of 1,042 (any_name) | links |
| Trumbull OH | assignment | stored | 204 | 89% | 5% | 101 of 103 (any_name) | possible |
| Union OH | release | stored | 2,162 | 70% | 10% | 310 of 310 (any_name) | links |
| Union OH | assignment | stored | 169 | 46% | 8% | 18 of 18 (any_name) | possible |
| Canadian OK | release | cited_loan | 44,330 | 4% | 2% | 839 of 860 (any_name) | possible |
| Canadian OK | assignment | cited_loan | 4,692 | 8% | 6% | 216 of 239 (any_name) | possible |
| Wasco OR | release | stored | 78 | 97% | 1% | 11 of 11 (any_name) | possible |
| Butler PA | release | stored | 2,072 | 85% | 7% | 192 of 192 (any_name) | links |
| Butler PA | assignment | stored | 192 | 97% | 6% | 39 of 40 (same_name) | possible |
| Chester PA | release | stored | 5,998 | 99% | 7% | 413 of 414 (any_name) | links |
| Chester PA | assignment | stored | 592 | 97% | 6% | 105 of 105 (any_name) | possible |
| Pickens SC | release | mortgage_page | 20,600 | 94% | 39% | 7,916 of 7,982 (any_name) | links |
| Pickens SC | assignment | mortgage_page | 2,783 | 100% | 36% | 959 of 972 (any_name) | links |
| Pickens SC | partial release | mortgage_page | 1,176 | 99% | 68% | 736 of 799 (same_name) | possible |
| Pickens SC | release | deed_page | 20,600 | 3% | 2% | 353 of 354 (any_name) | links |
| Pickens SC | release | lien_page | 20,600 | 3% | 2% | 404 of 406 (any_name) | links |
| Dallam TX | release | printed_number | 706 | 73% | 32% | 166 of 172 (any_name) | possible |
| Dallam TX | assignment | printed_number | 77 | 39% | 19% | 13 of 14 (any_name) | possible |
| Dallam TX | partial release | printed_number | 43 | 77% | 47% | 14 of 14 (same_name) | possible |
| Fayette TX | release | volume_page | 825 | 39% | 16% | 199 of 200 (any_name) | links |
| Fayette TX | assignment | volume_page | 147 | 21% | 4% | 3 of 3 (same_name) | possible |
| Fayette TX | release | instrument_number | 825 | 35% | 16% | 170 of 170 (any_name) | links |
| Fayette TX | assignment | instrument_number | 147 | 14% | 2% | 2 of 2 (same_name) | possible |
| Lubbock TX | release | stored | 3,262 | 91% | 7% | 650 of 660 (any_name) | links |
| Lubbock TX | assignment | stored | 563 | 51% | 4% | 56 of 76 (any_name) | possible |
| McLennan TX | release | stored | 1,770 | 88% | 14% | 187 of 187 (any_name) | links |
| McLennan TX | assignment | stored | 246 | 69% | 8% | 19 of 19 (any_name) | possible |
| Taylor TX | release | printed_number | 2,669 | 31% | 1% | 26 of 28 (any_name) | possible |
| Williamson TX | assignment | stored | 520 | 65% | 5% | 26 of 26 (any_name) | possible |
| Iron UT | assignment | stored | 65 | 85% | 9% | 3 of 4 (any_name) | possible |
| Iron UT | release | stored | 22 | 100% | 9% | no check | possible |
| Kane UT | release | stored | 59 | 95% | 22% | 17 of 18 (any_name) | possible |
| Sevier UT | assignment | stored | 25 | 88% | 8% | 2 of 2 (any_name) | possible |
| Summit UT | release | stored | 178 | 94% | 12% | 1 of 1 (any_name) | possible |
| Summit UT | assignment | stored | 109 | 51% | 12% | 3 of 4 (any_name) | possible |
| Tooele UT | release | stored | 82 | 98% | 10% | 8 of 8 (any_name) | possible |
| Utah UT | release | stored | 9,528 | 99% | 10% | 448 of 450 (any_name) | links |
| Utah UT | assignment | stored | 511 | 84% | 7% | 18 of 20 (any_name) | possible |
| Utah UT | partial release | stored | 243 | 67% | 9% | 4 of 4 (any_name) | possible |
| Benton WA | release | stored | 5,176 | 100% | 9% | 465 of 465 (any_name) | links |
| Benton WA | assignment | stored | 491 | 81% | 6% | 28 of 28 (any_name) | possible |
| Island WA | release | stored | 718 | 100% | 4% | 31 of 31 (any_name) | possible |
| Island WA | assignment | stored | 90 | 100% | 7% | 6 of 6 (any_name) | possible |
| Jefferson WA | assignment | stored | 60 | 95% | 5% | 11 of 11 (any_name) | possible |
| Lewis WA | release | stored | 1,123 | 99% | 3% | 29 of 30 (any_name) | possible |
| Lewis WA | assignment | stored | 127 | 80% | 8% | 9 of 9 (any_name) | possible |
| Spokane WA | release | stored | 1,207 | 100% | 8% | 82 of 83 (any_name) | possible |
| Spokane WA | assignment | stored | 678 | 99% | 7% | 26 of 36 (any_name) | possible |
| Walla Walla WA | release | stored | 475 | 98% | 4% | 15 of 17 (any_name) | possible |
| Walla Walla WA | assignment | stored | 49 | 96% | 2% | 1 of 1 (any_name) | possible |
| Boone WV | release | trust_deed_book | 132 | 14% | 2% | 107 of 111 (same_name) | possible |
| Boone WV | release | tax_lien_book | 132 | 24% | 17% | 215 of 219 (any_name) | links |
| Boone WV | release | judgment_book | 132 | 8% | 2% | 26 of 26 (same_name) | possible |
| Cabell WV | release | trust_deed_book | 22,632 | 54% | 18% | 4,008 of 4,013 (any_name) | links |
| Cabell WV | assignment | trust_deed_book | 3,256 | 58% | 15% | 476 of 479 (any_name) | links |
| Cabell WV | partial release | trust_deed_book | 160 | 76% | 49% | 74 of 75 (same_name) | possible |
| Cabell WV | release | lien_book | 22,632 | 41% | 29% | 6,317 of 6,455 (any_name) | links |
| Cabell WV | partial release | lien_book | 160 | 10% | 9% | 9 of 9 (same_name) | possible |
| Cabell WV | release | assignment_book | 22,632 | 5% | 2% | 495 of 496 (any_name) | links |
| Cabell WV | assignment | assignment_book | 3,256 | 5% | 1% | 29 of 34 (same_name) | possible |
| Cabell WV | partial release | assignment_book | 160 | 35% | 22% | 34 of 34 (same_name) | possible |
| Cabell WV | partial release | deed_book | 160 | 2% | 1% | 2 of 2 (same_name) | possible |
| Fayette WV | release | trust_deed_book | 312 | 41% | 6% | 297 of 298 (any_name) | links |
| Fayette WV | assignment | trust_deed_book | 30 | 90% | 20% | 189 of 190 (any_name) | links |
| Fayette WV | release | tax_lien_book | 312 | 42% | 12% | 496 of 502 (any_name) | links |
| Fayette WV | release | judgment_book | 312 | 9% | 2% | 200 of 204 (any_name) | links |
| Grant WV | release | trust_deed_book | 128 | 49% | 6% | 168 of 169 (any_name) | links |
| Grant WV | release | tax_lien_book | 128 | 16% | 5% | 169 of 173 (any_name) | possible |
| Grant WV | release | judgment_book | 128 | 34% | 9% | 223 of 224 (any_name) | links |
| Greenbrier WV | release | trust_deed_book | 340 | 50% | 4% | 466 of 474 (same_name) | links |
| Greenbrier WV | assignment | trust_deed_book | 21 | 95% | 10% | 55 of 58 (any_name) | possible |
| Greenbrier WV | release | judgment_book | 340 | 41% | 9% | 475 of 488 (any_name) | possible |
| Greenbrier WV | release | no_series | 340 | 6% | 1% | 96 of 100 (any_name) | possible |
| Hancock WV | release | record_book | 206 | 49% | 3% | 254 of 254 (same_name) | links |
| Hancock WV | assignment | record_book | 25 | 64% | 12% | 48 of 50 (same_name) | possible |
| Jefferson WV | release | trust_book | 21,808 | 58% | 26% | 5,572 of 5,577 (any_name) | links |
| Jefferson WV | assignment | trust_book | 1,729 | 98% | 32% | 529 of 532 (same_name) | links |
| Jefferson WV | partial release | trust_book | 794 | 79% | 60% | 452 of 475 (same_name) | possible |
| Jefferson WV | release | judgment_book | 21,808 | 40% | 27% | 5,887 of 5,935 (any_name) | links |
| Jefferson WV | release | deed_book | 21,808 | 2% | 1% | 324 of 324 (any_name) | links |
| Jefferson WV | partial release | deed_book | 794 | 11% | 8% | 64 of 66 (any_name) | possible |
| Lewis WV | release | trust_deed_book | 148 | 44% | 6% | 172 of 172 (any_name) | links |
| Lewis WV | release | judgment_book | 148 | 52% | 20% | 392 of 393 (same_name) | links |
| Marion WV | release | trust_deed_book | 166 | 57% | 8% | 399 of 401 (any_name) | links |
| Marion WV | release | tax_lien_book | 166 | 36% | 14% | 708 of 725 (any_name) | links |
| Marion WV | release | judgment_book | 166 | 3% | 1% | 25 of 25 (same_name) | possible |
| Marshall WV | release | trust_deed_book | 137 | 33% | 3% | 199 of 201 (any_name) | links |
| Marshall WV | release | tax_lien_book | 137 | 38% | 12% | 288 of 294 (same_name) | possible |
| Mason WV | release | tax_lien_book | 74 | 38% | 14% | 361 of 367 (any_name) | links |
| Mason WV | release | judgment_book | 74 | 15% | 1% | 213 of 213 (same_name) | links |
| Mineral WV | release | trust_deed_book | 208 | 63% | 5% | 319 of 319 (any_name) | links |
| Mineral WV | release | judgment_book | 208 | 35% | 12% | 523 of 530 (any_name) | links |
| Nicholas WV | release | trust_deed_book | 193 | 25% | 6% | 170 of 173 (same_name) | links |
| Nicholas WV | release | tax_lien_book | 193 | 10% | 3% | 174 of 179 (same_name) | possible |
| Ohio WV | release | trust_deed_book | 363 | 48% | 7% | 466 of 471 (same_name) | links |
| Ohio WV | assignment | trust_deed_book | 21 | 95% | 33% | 156 of 156 (same_name) | links |
| Ohio WV | release | judgment_book | 363 | 18% | 6% | 434 of 439 (same_name) | links |
| Ohio WV | release | tax_lien_book | 363 | 32% | 11% | 554 of 561 (same_name) | links |
| Pendleton WV | release | trust_deed_book | 52 | 48% | 6% | 118 of 118 (same_name) | possible |
| Pendleton WV | release | judgment_book | 52 | 40% | 15% | 177 of 178 (same_name) | links |
| Pleasants WV | release | trust_deed_book | 66 | 70% | 20% | 182 of 182 (any_name) | links |
| Pleasants WV | release | judgment_book | 66 | 21% | 3% | 37 of 37 (same_name) | possible |
| Pocahontas WV | release | trust_deed_book | 151 | 56% | 11% | 170 of 172 (same_name) | links |
| Pocahontas WV | release | tax_lien_book | 151 | 13% | 9% | 71 of 73 (any_name) | possible |
| Pocahontas WV | release | judgment_book | 151 | 23% | 7% | 163 of 163 (same_name) | links |
| Pocahontas WV | release | assignment_book | 151 | 8% | 3% | 29 of 31 (same_name) | possible |
| Pocahontas WV | release | miscellaneous_book | 151 | 7% | 4% | 104 of 105 (any_name) | possible |
| Preston WV | release | trust_deed_book | 253 | 46% | 8% | 322 of 322 (any_name) | links |
| Preston WV | release | tax_lien_book | 253 | 38% | 13% | 412 of 416 (same_name) | links |
| Preston WV | release | judgment_book | 253 | 15% | 2% | 235 of 237 (same_name) | links |
| Randolph WV | release | trust_deed_book | 244 | 40% | 5% | 173 of 174 (any_name) | links |
| Randolph WV | assignment | trust_deed_book | 31 | 26% | 6% | 53 of 53 (same_name) | possible |
| Randolph WV | release | tax_lien_book | 244 | 38% | 12% | 287 of 288 (same_name) | links |
| Randolph WV | release | judgment_book | 244 | 13% | 3% | 208 of 208 (same_name) | links |
| Ritchie WV | release | trust_deed_book | 46 | 35% | 7% | 61 of 61 (same_name) | possible |
| Ritchie WV | release | judgment_book | 46 | 65% | 22% | 177 of 180 (same_name) | links |
| Roane WV | release | trust_deed_book | 107 | 60% | 21% | 332 of 339 (any_name) | possible |
| Roane WV | release | judgment_book | 107 | 9% | 4% | 145 of 149 (same_name) | possible |
| Taylor WV | release | trust_deed_book | 140 | 56% | 7% | 167 of 174 (same_name) | links |
| Taylor WV | release | tax_lien_book | 140 | 23% | 10% | 204 of 205 (any_name) | links |
| Taylor WV | release | judgment_book | 140 | 16% | 7% | 174 of 177 (same_name) | links |
| Tucker WV | release | trust_deed_book | 62 | 65% | 10% | 168 of 170 (same_name) | links |
| Tucker WV | release | tax_lien_book | 62 | 10% | 3% | 101 of 104 (any_name) | possible |
| Tucker WV | release | judgment_book | 62 | 10% | 2% | 37 of 37 (same_name) | possible |
| Tucker WV | release | miscellaneous_book | 62 | 5% | 2% | 1 of 1 (any_name) | possible |
| Tyler WV | release | trust_deed_book | 93 | 9% | 4% | 59 of 59 (any_name) | possible |
| Tyler WV | release | tax_lien_book | 93 | 22% | 9% | 101 of 101 (any_name) | possible |
| Tyler WV | release | judgment_book | 93 | 10% | 9% | 63 of 63 (same_name) | possible |
| Wayne WV | release | trust_deed_book | 334 | 28% | 4% | 213 of 214 (any_name) | links |
| Wayne WV | assignment | trust_deed_book | 23 | 83% | 4% | 43 of 44 (any_name) | possible |
| Wayne WV | release | judgment_book | 334 | 44% | 13% | 542 of 566 (same_name) | possible |
| Wayne WV | release | no_series | 334 | 19% | 1% | 58 of 59 (same_name) | possible |
| Wayne WV | assignment | no_series | 23 | 4% | 4% | 1 of 1 (same_name) | possible |
| Wirt WV | release | trust_deed_book | 1,137 | 37% | 14% | 158 of 163 (same_name) | links |
| Wirt WV | assignment | trust_deed_book | 114 | 24% | 2% | 2 of 2 (same_name) | possible |
| Wirt WV | release | lien_book | 1,137 | 19% | 15% | 170 of 174 (same_name) | possible |
| Wood WV | release | record_book | 744 | 100% | 21% | 3,255 of 3,299 (any_name) | links |
| Wood WV | assignment | record_book | 65 | 74% | 9% | 157 of 158 (any_name) | links |

<!-- end of tables -->
