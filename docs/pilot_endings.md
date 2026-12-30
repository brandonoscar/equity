# What each pilot court can prove about a judgment being paid

Measured 2026-12-30 from stored lake rows, counts only (no party table read, no names or case
numbers). Commands:

    uv run python -m equity.quality.endings measure --lake LAKE SOURCE ...   # judgments, endings
    uv run python -m equity.quality.endings index --lake LAKE SOURCE ...     # recorder indexes

## The rule

An open judgment reads **unpaid** only when its source records payments. Everywhere else it reads
**payoffs not checked**, the words `equity.matching.payoffs` already writes for Florida. Code:
`equity.debt_status.payment_reading(status, records_payments)`, with `records_payments` from
`equity.quality.endings.records_payments(measure)`:

- yes: the source ended at least one of its judgments (a satisfaction, vacatur or release that
  names the judgment);
- no: it holds 100 judgments or more (`MIN_JUDGMENTS`) and ended none (`never prints endings`);
- can't tell: fewer than 100 judgments and none ended (`too few judgments to tell`), or the
  source was not measured. Can't tell reads *payoffs not checked*, never *unpaid*.

A closed status (paid, vacated, released, dismissed, written off) is shown as printed.

## Court judgment sources (where the judgments are)

The judgments are in the courts' own sources. Every ending below is a `judgment_event` row that
carries the judgment's own id, so it is **linked by ref**: none relies on matching party names.

| Source | Judgments | Ended | satisfied | vacated | Partly paid | Share ended | Entered | Endings dated | Records payments | Open judgment reads |
|---|---:|---:|---:|---:|---:|---:|---|---|---|---|
| pa.butler.civil_judgments | 27,799 | 0 | 0 | 0 | 0 | 0.0% | 1987-05-15 to 2026-12-21 | none | no | payoffs not checked |
| pa.dauphin.civil_judgments | 84,879 | 22,978 | 22,978 | 0 | 0 | 27.1% | 1988-04-21 to 2026-12-21 | 2006-04-14 to 2026-12-23 | yes | unpaid |
| ny.westchester.civil_judgments | 101,244 | 35,536 | 34,798 | 738 | 754 | 35.1% | 2014-03-03 to 2026-12-02 | 2016-05-09 to 2026-12-22 | yes | unpaid |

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
