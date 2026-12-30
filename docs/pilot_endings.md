# What each pilot court can prove about a judgment being paid

Measured 2026-12-30 from stored lake rows, counts only (no party table read, no names or case
numbers). Commands:

    uv run python -m equity.quality.endings measure --lake LAKE SOURCE ...   # judgments, endings
    uv run python -m equity.quality.endings index --lake LAKE SOURCE ...     # recorder indexes

## The rule

An open judgment reads **unpaid** only when its source records payments for the year it was
entered. Everywhere else it reads **payoffs not checked**, the words `equity.matching.payoffs`
already writes for Florida. One with a recorded partial payment reads **partly paid, balance not
checked**, never plain *unpaid*. Code: `equity.debt_status.payment_reading`, called through
`equity.quality.endings.reading(measure, status, entered_on, partly_paid)`.

**From when a source records payments** (`records_payments_since`): an entry year is *dense*
when, against the judgments entered in it, both (1) its judgments that ended and (2) the endings
dated in it are at least 10 (`DENSE_ENDED`) and at least 5% (`DENSE_SHARE`). The answer is the
earliest year from which every later year is dense, passing over the 2 most recent years
(`YOUNG_YEARS`, still young) and years after today (typos). Test (2) matters because a court that
began recording satisfactions in 2016 cannot show a 2010 judgment paid in 2012.

- Judgments entered before that year, with no entry date, or dated after today read *payoffs not
  checked*.
- No dense year: the source reads *payoffs not checked* throughout. It is `no` when it has 100
  judgments or more and no ending, and *can't tell* otherwise (too few, or only stray endings).
  One stray ending never makes a source *yes*.

A closed status (paid, vacated, released, dismissed, written off) is shown as printed.

## Court judgment sources (where the judgments are)

The judgments are in the courts' own sources. Every ending below is a `judgment_event` row that
carries the judgment's own id, so it is **linked by ref**: none relies on matching party names.

| Source | Judgments | Ended | satisfied | vacated | Partly paid | Share ended | Entered | Endings dated | Records payments from |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| pa.butler.civil_judgments | 27,799 | 0 | 0 | 0 | 0 | 0.0% | 1987-05-15 to 2026-12-21 | none | never |
| pa.dauphin.civil_judgments | 84,879 | 22,978 | 22,978 | 0 | 0 | 27.1% | 1988-04-21 to 2026-12-21 | 2006-04-14 to 2026-12-23 | 2016 |
| ny.westchester.civil_judgments | 101,244 | 35,536 | 34,798 | 738 | 754 | 35.1% | 2014-03-03 to 2026-12-02 | 2016-05-09 to 2026-12-22 | 2017 |

What the open (not ended) judgments read under the first version of this rule (any ending
meant yes) and now:

| Source | Open judgments | "unpaid" before | "unpaid" after | payoffs not checked | partly paid, balance not checked |
|---|---:|---:|---:|---:|---:|
| pa.butler.civil_judgments | 27,799 | 0 | 0 | 27,799 | 0 |
| pa.dauphin.civil_judgments | 61,901 | 61,901 | 59,709 | 2,192 (entered before 2016) | 0 |
| ny.westchester.civil_judgments | 65,708 | 65,708 | 64,439 | 617 (614 entered before 2017, 3 dated after today) | 652 |

Endings by the year they are dated: Dauphin 91 in 2006-2015, then 101 in 2016 (5.9% of that
year's 1,714 entries) and 3,009 in 2017; Westchester 2 in 2016, then 1,435 in 2017. Westchester
records partial payments only from 2023-01-06.

Entry dates past today are typos in the source, counted and not corrected: 5 in Butler, 5 in
Westchester, and 1 Westchester ending. 98% of entries fall in 2017-2026 (Butler), 2007-2026
(Dauphin) and 2016-2026 (Westchester).

Butler's portal prints the docket step in the disposition field (judgment, writ of execution,
writ of possession); the adapter config reads `SATISFIED` as a satisfaction but none appeared in
27,799 judgments. Its judgment_lien_filing rows are the judgments' own docketings and
transcripts, not endings.

## Recorder and clerk indexes (named in the pilot)

None of the three indexes holds a judgment: in Pennsylvania judgments are docketed with the
Prothonotary, and Westchester's judgment docket is its own source (each index's config says so).
Their endings are releases of mortgages and other liens. Measured on the stored 15-day slice of
`instrument` (one day in about 243; the whole table was not downloaded) and the whole
`instrument_ref` table:

| Source | Records | Judgments | Endings by type | Dates | Endings citing what they end | Linked |
|---|---:|---:|---|---|---:|---|
| pa.butler.recorder_index | 1,577 | 0 | RELEASE 528 | 2016-12-12 to 2026-04-10 | 479 (91%) | by ref |
| pa.dauphin.recorder_index | 1,985 | 0 | RELEASE 695 | 2016-12-12 to 2026-04-13 | no refs stored | by parties only |
| ny.westchester.clerk_index | 4,660 | 0 | RELEASE 1,121, PARTIAL_RELEASE 21 | 2016-12-12 to 2026-04-03 | 47 (4%) | by ref |

In the whole `instrument_ref` tables, Butler stores 72,182 release references and Westchester
36,534; neither stores a `satisfies_judgment` reference. A release that cites nothing can be tied
to its debt only by the parties' names, which the matcher does not do. As judgment sources these
indexes measure *no judgments*, so an open judgment attributed to one would read *payoffs not
checked*.
