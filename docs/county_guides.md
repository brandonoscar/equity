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

`run` needs every stored file of the index and of the owner list on this machine, and writes only
here (`data/lake/<source>/`). Publishing is a separate step for the owner.

## What a result means

- **links**: right at least 98 times in 100, over 150 or more documents checked with a fact the
  rule did not use. Only these are written.
- **possible**: under that, or too few documents to check. Shown in the tables, never written.
- Nothing is a score of a person or a debt. A document no rule reaches stays without a parcel.

The files of an index are split in two: a guide is written on the even ones and judged once on the
odd ones (`--half held`). `chance`, in each guide, is what the same check gives after the parcels
are shuffled among the documents.

| Check | What it compares |
|---|---|
| `owner` | the owner's side of the document with the names the owner list has for the parcel, on documents of the 6 months before the list's own date (`owners_as_of`) |
| `deed` | the last deed the owner list prints for the parcel |
| another rule | two rules that read different facts (a number and a street) give the same parcel |
| `same_name`, `any_name`, `amount` | a release or assignment and the paper it names |

A rule on the county's own parcel number that passes on one kind of document counts as passed on the
others (`tested_on` says on which), unless 20 or more of that kind's own documents are under 95%.

**Waiting for the owner.** Rules that read a lot out of the legal text are measured and never
written: `docs/definitions.md` asks for an approved rule first. They are the column `lot rule`. That
includes a parcel number put together from a printed lot and block (`reads_lot: true`: Brevard FL,
and New Jersey, where town, block and lot are the parcel number).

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
| `same_paper` | a second stored list (`paper: {source_id, pattern}`) holds this very paper with its parcels |
| `number` | a key read from the document equals a key read from the owner list: a parcel number, town + block + lot, a street address |
| `same_lot` | it prints the same lot as documents the rules above tied to one parcel each |
| `lot_in_number` | the parcel number holds the lot, and the plat only as a code that documents tied above teach |
| `cited` | the paper it names (`citations`) has one |

A key that two parcels share ties nothing, and so does a lot whose teachers disagree. Every rule can
carry `doc_types: [DEED]` or `raw: [CODE]`, a `why`, and `fact: word` when it reads something else
than it seems to (rules on the same fact do not check each other). A `number` rule whose key holds a
lot or block read out of the legal text must say `reads_lot: true`: it is measured and not written.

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
    # from: parid_raw, parcel_tail (parcel_uid without the county), situs_line1, situs_city, situs_zip5, deed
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

The paper must be the only one of the wanted kinds at that place and recorded on or before the one
that names it.

## Results

Every figure is from the held-out half. A document counts once, under the first rule that ties it:

- `stored`: the loader's own link, or a deed that `equity.deed_links` ties by book and page
- `run`: a rule that passed, written by `equity.county_guides run`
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
| Newcastle DE | deeds | 3,098 | 92% | 1% | 0% |  |  | 8% | 4,002 of 4,040 (street_loose) |
| Newcastle DE | loans | 4,509 | 1% | 91% | 1% |  |  | 7% | 2,562 of 2,576 (owner) |
| Newcastle DE | releases | 4,817 | 0% |  |  | 0% | 89% | 11% | 1 of 1 (printed_number) |
| Newcastle DE | assignments | 857 | 0% |  |  |  | 66% | 34% | no check |
| Brevard FL | deeds | 9,854 | 8% |  | 65% |  | 11% | 16% | 14,535 of 14,660 (deed) |
| Brevard FL | loans | 7,035 |  |  | 81% |  | 9% | 10% | 3,849 of 3,946 (owner) |
| Brevard FL | releases | 9,566 |  |  | 23% |  | 4% | 73% | as on deed |
| Brevard FL | assignments | 1,145 |  |  | 21% |  | 4% | 74% | as on deed |
| Gadsden FL | deeds | 9,224 | 11% |  |  |  | 22% | 68% | 178 of 184 (deed) |
| Gadsden FL | loans | 4,326 |  |  |  |  | 38% | 62% | 36 of 38 (owner) |
| Gadsden FL | releases | 4,940 |  |  |  |  | 12% | 88% | no check |
| Gadsden FL | assignments | 1,422 |  |  |  |  | 10% | 90% | 13 of 14 (owner) |
| Santa Rosa FL | deeds | 2,069 | 6% |  | 43% |  | 1% | 50% | 3,722 of 3,768 (deed) |
| Santa Rosa FL | loans | 1,715 |  |  | 53% |  | 0% | 46% | 1,275 of 1,294 (owner) |
| Santa Rosa FL | releases | 1,942 |  |  |  |  | 14% | 86% | no check |
| Santa Rosa FL | assignments | 488 |  |  |  |  | 22% | 78% | no check |
| Volusia FL | deeds | 31,250 | 12% |  | 38% |  | 3% | 47% | 6,817 of 6,860 (deed) |
| Volusia FL | loans | 19,583 |  |  | 54% |  | 11% | 35% | 1,974 of 1,992 (owner) |
| Volusia FL | releases | 22,285 |  |  |  |  | 6% | 94% | no check |
| Volusia FL | assignments | 3,913 |  |  |  |  | 12% | 88% | no check |
| Wakulla FL | deeds | 12,051 | 0% | 93% | 1% |  |  | 6% | 452 of 453 (owner) |
| Wakulla FL | loans | 7,068 |  |  |  |  | 1% | 99% | no check |
| Wakulla FL | releases | 6,904 |  |  |  |  | 0% | 100% | no check |
| Newton GA | deeds | 24,052 | 42% | 13% | 24% |  |  | 21% | 2,124 of 2,143 (printed_street) |
| Newton GA | loans | 24,900 |  | 42% | 37% |  |  | 21% | 469 of 471 (owner) |
| Newton GA | releases | 36,015 |  | 46% | 2% | 12% | 0% | 41% | 192 of 194 (printed_number) |
| Newton GA | assignments | 6,990 |  |  | 6% | 20% | 36% | 37% | 73 of 73 (owner) |
| Fayette KY | deeds | 2,080 |  |  | 2% |  | 88% | 10% | no check |
| Fayette KY | loans | 3,024 |  |  | 0% |  | 94% | 6% | no check |
| Fayette KY | releases | 4,574 |  |  |  | 1% | 48% | 51% | no check |
| Fayette KY | assignments | 254 |  |  |  |  | 71% | 29% | no check |
| Desoto MS | deeds | 1,849 | 43% | 45% | 0% |  |  | 12% | 2,098 of 2,110 (deed) |
| Desoto MS | loans | 2,371 |  | 88% | 1% |  |  | 12% | 1,437 of 1,447 (owner) |
| Desoto MS | releases | 2,548 |  | 14% |  |  |  | 86% | as on deed of trust, deed |
| Missoula MT | deeds | 1,004 |  | 3% |  |  | 11% | 86% | 70 of 71 (owner) |
| Missoula MT | loans | 1,025 |  | 8% |  |  | 9% | 82% | 97 of 99 (owner) |
| Missoula MT | releases | 1,133 |  | 1% |  |  | 10% | 90% | 10 of 10 (geo_code) |
| Missoula MT | assignments | 86 |  | 3% |  |  | 9% | 87% | 2 of 2 (geo_code) |
| Burlington NJ | deeds | 12,082 |  |  |  |  | 96% | 4% | no check |
| Burlington NJ | loans | 16,282 |  |  |  |  | 91% | 9% | no check |
| Burlington NJ | releases | 16,006 |  |  |  |  | 22% | 78% | no check |
| Burlington NJ | assignments | 3,801 |  |  |  |  | 23% | 77% | no check |
| Monmouth NJ | deeds | 3,739 |  |  | 84% |  | 1% | 16% | 574 of 585 (owner) |
| Monmouth NJ | loans | 4,664 |  |  | 81% |  | 0% | 19% | 822 of 831 (owner) |
| Monmouth NJ | releases | 6,627 |  |  | 21% |  | 0% | 79% | as on mortgage, deed |
| Monmouth NJ | assignments | 2,712 |  |  | 23% |  |  | 77% | as on mortgage, deed |
| Hamilton OH | deeds | 3,205 | 51% | 0% | 1% |  | 0% | 48% | 3,815 of 3,923 (owner) |
| Hamilton OH | loans | 4,716 | 40% | 0% | 1% |  | 0% | 59% | 1 of 1 (owner) |
| Hamilton OH | releases | 4,827 | 23% |  | 2% |  | 0% | 75% | no check |
| Hamilton OH | assignments | 1,115 | 13% |  |  |  | 1% | 86% | no check |
| Canadian OK | deeds | 2,050 |  |  | 74% |  |  | 26% | 623 of 631 (owner) |
| Canadian OK | loans | 1,928 |  |  | 81% |  |  | 19% | 784 of 793 (owner) |
| Canadian OK | releases | 1,998 |  |  |  |  | 66% | 34% | no check |
| Canadian OK | assignments | 237 |  |  |  |  | 76% | 24% | no check |
| Butler PA | deeds | 1,504 |  | 88% | 2% |  |  | 11% | 2,015 of 2,042 (printed_number) |
| Butler PA | loans | 1,809 |  | 95% | 0% |  |  | 5% | 3,698 of 3,723 (printed_street) |
| Butler PA | releases | 2,072 |  | 83% | 4% |  | 0% | 13% | 2,193 of 2,205 (printed_street) |
| Butler PA | assignments | 192 |  | 88% |  |  | 1% | 12% | 339 of 342 (printed_street) |
| Chester PA | deeds | 3,453 | 10% | 79% |  |  | 1% | 10% | 7,942 of 7,950 (deed) |
| Chester PA | loans | 6,420 |  | 96% |  |  |  | 4% | 22,646 of 22,652 (printed_town) |
| Chester PA | releases | 5,998 |  | 95% |  |  |  | 5% | 21,532 of 21,537 (printed_town) |
| Chester PA | assignments | 592 |  | 95% |  |  |  | 5% | 2,340 of 2,341 (printed_town) |
| Dauphin PA | deeds | 1,863 |  | 99% |  |  |  | 1% | 1,242 of 1,250 (owner) |
| Dauphin PA | loans | 2,355 |  | 100% |  |  |  | 0% | 1,724 of 1,740 (owner) |
| Dauphin PA | releases | 3,003 |  | 100% |  |  |  | 0% | as on mortgage, deed |
| Dauphin PA | assignments | 391 |  | 100% |  |  |  |  | as on mortgage, deed |
| Cumberland RI | deeds | 259 | 85% |  | 1% |  |  | 14% | no check |
| Cumberland RI | loans | 359 | 89% |  | 1% |  | 1% | 10% | no check |
| Cumberland RI | releases | 489 | 88% |  | 0% |  |  | 12% | no check |
| Cumberland RI | assignments | 42 | 93% |  |  |  |  | 7% | no check |
| Williamson TX | deeds | 3,517 |  | 93% | 1% |  | 0% | 6% | 310 of 310 (town) |
| Williamson TX | loans | 3,735 |  |  | 52% |  | 1% | 48% | 152 of 152 (town) |
| Williamson TX | releases | 4,293 |  |  |  |  | 4% | 96% | 14 of 14 (town) |
| Williamson TX | assignments | 520 |  |  |  |  | 7% | 93% | no check |
| Kane UT | deeds | 403 |  |  |  |  | 100% | 0% | no check |
| Kane UT | loans | 119 |  |  |  |  | 100% |  | no check |
| Kane UT | releases | 59 |  |  |  |  | 98% | 2% | no check |
| Cowlitz WA | deeds | 956 |  | 98% |  |  |  | 2% | 355 of 359 (owner) |
| Cowlitz WA | loans | 1,245 |  | 98% |  |  |  | 2% | 503 of 503 (owner) |
| Cowlitz WA | releases | 1,449 |  | 35% |  |  |  | 65% | as on deed of trust, deed |
| Cowlitz WA | assignments | 126 |  | 56% |  |  |  | 44% | as on deed of trust, deed |
| Whatcom WA | deeds | 1,652 |  | 94% |  |  |  | 6% | 957 of 972 (owner) |
| Whatcom WA | loans | 1,902 |  | 97% |  |  |  | 3% | 903 of 909 (owner) |
| Whatcom WA | releases | 1,327 |  | 68% |  |  |  | 32% | as on deed of trust, deed |
| Whatcom WA | assignments | 124 |  | 83% |  |  |  | 17% | as on deed of trust, deed |
| Cabell WV | deeds | 14,101 | 58% | 27% |  |  | 7% | 9% | 3,528 of 3,587 (printed_number) |
| Cabell WV | loans | 11,281 |  |  |  |  | 20% | 80% | 79 of 83 (owner) |
| Cabell WV | releases | 22,632 |  |  |  |  | 5% | 95% | 45 of 46 (same_address) |
| Cabell WV | assignments | 3,256 |  |  |  |  | 6% | 94% | 13 of 13 (owner) |
| Jefferson WV | deeds | 12,493 | 54% |  | 4% |  | 8% | 34% | 488 of 488 (owner) |
| Jefferson WV | loans | 14,551 |  |  | 28% |  | 8% | 64% | 153 of 153 (owner) |
| Jefferson WV | releases | 21,808 |  |  |  |  | 9% | 91% | no check |
| Jefferson WV | assignments | 1,729 |  |  |  |  | 12% | 88% | 16 of 16 (owner) |

### Papers tied to the earlier paper they name, held-out half

| County | Kind | Rule | Documents | name a paper | found | same person on both | result |
|---|---|---|---:|---:|---:|---|---|
| Newcastle DE | release | stored | 4,817 | 95% | 1% | 266 of 267 (any_name) | links |
| Newcastle DE | assignment | stored | 857 | 95% | 2% | 133 of 134 (any_name) | possible |
| Gadsden FL | release | printed_page | 4,940 | 94% | 34% | 1,586 of 1,590 (any_name) | links |
| Gadsden FL | assignment | printed_page | 1,422 | 95% | 21% | 301 of 301 (any_name) | links |
| Gadsden FL | partial release | printed_page | 110 | 95% | 39% | 35 of 35 (any_name) | possible |
| Santa Rosa FL | release | printed_page | 1,942 | 19% | 12% | 1,010 of 1,080 (any_name) | possible |
| Santa Rosa FL | assignment | printed_page | 488 | 27% | 9% | 733 of 847 (any_name) | possible |
| Santa Rosa FL | partial release | printed_page | 149 | 26% | 3% | 75 of 86 (same_name) | possible |
| Newton GA | release | stored | 36,015 | 100% | 57% | 19,920 of 20,051 (any_name) | links |
| Newton GA | assignment | stored | 6,990 | 89% | 40% | 2,484 of 2,502 (any_name) | links |
| Fayette KY | release | stored | 4,574 | 100% | 2% | 453 of 458 (any_name) | links |
| Fayette KY | assignment | stored | 254 | 100% | 4% | 34 of 43 (any_name) | possible |
| Butler PA | release | stored | 2,072 | 85% | 6% | 192 of 192 (any_name) | links |
| Butler PA | assignment | stored | 192 | 97% | 6% | 39 of 40 (same_name) | possible |
| Chester PA | release | stored | 5,998 | 99% | 7% | 413 of 414 (any_name) | links |
| Chester PA | assignment | stored | 592 | 97% | 6% | 105 of 105 (any_name) | possible |
| Williamson TX | assignment | stored | 520 | 65% | 5% | 26 of 26 (any_name) | possible |
| Kane UT | release | stored | 59 | 95% | 22% | 17 of 18 (any_name) | possible |
| Cabell WV | release | trust_deed_book | 22,632 | 54% | 18% | 4,008 of 4,014 (any_name) | links |
| Cabell WV | assignment | trust_deed_book | 3,256 | 58% | 15% | 476 of 479 (any_name) | links |
| Cabell WV | partial release | trust_deed_book | 160 | 76% | 49% | 74 of 75 (same_name) | possible |
| Cabell WV | release | lien_book | 22,632 | 41% | 29% | 6,317 of 6,479 (any_name) | links |
| Cabell WV | partial release | lien_book | 160 | 10% | 9% | 9 of 9 (same_name) | possible |
| Cabell WV | release | assignment_book | 22,632 | 5% | 2% | 477 of 496 (same_name) | links |
| Cabell WV | assignment | assignment_book | 3,256 | 5% | 1% | 29 of 34 (same_name) | possible |
| Cabell WV | partial release | assignment_book | 160 | 35% | 22% | 34 of 34 (same_name) | possible |
| Cabell WV | partial release | deed_book | 160 | 2% | 1% | 2 of 2 (same_name) | possible |
| Jefferson WV | release | trust_book | 21,808 | 58% | 26% | 5,572 of 5,581 (any_name) | links |
| Jefferson WV | assignment | trust_book | 1,729 | 98% | 32% | 529 of 532 (same_name) | links |
| Jefferson WV | partial release | trust_book | 794 | 79% | 60% | 452 of 475 (same_name) | possible |
| Jefferson WV | release | judgment_book | 21,808 | 40% | 27% | 5,887 of 5,948 (any_name) | links |
| Jefferson WV | release | deed_book | 21,808 | 2% | 1% | 324 of 324 (any_name) | links |
| Jefferson WV | partial release | deed_book | 794 | 11% | 8% | 64 of 66 (any_name) | possible |

<!-- end of tables -->
