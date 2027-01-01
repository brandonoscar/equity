# Judgments the court ended in words we don't read

`equity.quality.endings.readings(lake, source)` gives every judgment of a court source one
reading: `paid` (or another printed ending), `unpaid`, `payoffs not checked`, `partly paid,
balance not checked`, and now two more for the CountySuite prothonotaries (Dauphin, Lancaster,
Lebanon, Butler, York and the rest on that platform):

| reading | when | why not `unpaid` |
|---|---|---|
| `court disposition not read` | the court printed a disposition on the judgment that its config does not map (Settled, Discontinued, Dissolved, Released, Vacated, Stricken, Withdrawn, a Satisfied with no date...) | the judgment's own record says something happened to it |
| `case closed, payoff not stated` | the court marks the case closed and the judgment has no disposition | the case ended and the record doesn't say how |

Both are statements in `equity.matching.claim_events` (reasons `disposition_not_read` and
`case_closed`, kind NULL). They are never releases: the action gate, the derived facts and
the leads don't change. `claim_event_ending` gains `unread_dispositions`, `unread_words` and
`case_closed`. The words come from `equity.debt_status` (`DISPOSITION_NOT_READ`,
`CASE_CLOSED`).

Where the data comes from:

- **Dispositions**: the adapter writes a `data_issue` `judgment_disposition_unmapped` with
  the printed word for every disposition its config does not map, or a mapped one with no date.
  Until now nothing read it back.
- **Closed cases**: `court_case.status` is the portal's own open/closed flag
  (`equity.adapters.countysuite`). It is read only for sources whose court config is on a
  CountySuite platform (`claim_events.closed_case_sources`). Other platforms write
  `court_case.status` with other meanings, so it is not read there.

## Hand check: Dauphin PA, 50 judgments read `unpaid`

Dauphin had the largest gap among the courts on hand: 59,709 judgments read `unpaid`, and
13,623 of them had a disposition we didn't read or a closed case.

Sample: 50 drawn at random (fixed seed) from the 59,709. For each one, every stored record
was read: the judgment, its events, its printed disposition, its case (type, status), the
other judgments of the case and their dispositions, its debtor and creditor, and other cases
naming the debtor. "Can't tell" counts as right when the code says not checked.

| what the records support | judgments |
|---|---:|
| unpaid, nothing recorded (open case, no disposition, court records satisfactions from 2016) | 37 |
| can't tell: case closed, no disposition on the judgment (11), or the court's own "Settled" (1) | 12 |
| paid: a garnishee line whose debtor's judgments in the same case were satisfied | 1 |

| | agree | share |
|---|---:|---:|
| before (origin/main) | 37 of 50 | 74% |
| after | 49 of 50 | 98% |

The one still wrong is a garnishee line (below). Whole county, before and after:

| reading | before | after |
|---|---:|---:|
| paid | 22,978 | 22,978 |
| unpaid | 59,709 | 46,086 |
| court disposition not read | - | 5,630 |
| case closed, payoff not stated | - | 8,867 |
| payoffs not checked | 2,192 | 1,318 |

Lancaster's `unpaid` falls from 46,829 to 33,722 (12,475 closed cases, 687 dispositions), and
Lebanon's from 11,278 to 10,835. Bradford (not CountySuite), Butler (it reads `payoffs not
checked` throughout; its case table wasn't on hand) and Westchester are unchanged.

## Known limits

- **Garnishee lines.** CountySuite lists a writ of attachment's garnishee (a bank) as a
  judgment debtor, one judgment per debtor and creditor. In the sample, 2 of 50 were garnishee
  lines. The adapter would need to tell them apart, which this change doesn't do.
- **The words themselves.** Which unmapped words mean paid (Satisfied with no date, Money
  Made), vacated (Vacated, Stricken, Voided) or nothing about payment (Opened, Consolidated)
  is the owner's call, in each court's `dispositions` config. Until then they all read
  `court disposition not read`.
- **Closed is not paid.** A closed case with no disposition reads "not stated", never paid.
  In Dauphin, 22,191 of the 22,978 satisfied judgments are in closed cases, so closing usually
  follows an ending. The index can't say which ending.

## A co-debtor's line satisfied, this one silent

A CountySuite judgment entered against several debtors is listed once per debtor, each line
with its own judgment id and its own disposition. When the court marks one debtor's line
`Satisfied` and prints nothing on another line of the same judgment, the silent line reads
`co-debtor's line satisfied, this one not stated` (`debt_status.CO_DEBTOR_SATISFIED`, reason
`co_debtor_satisfied` in `claim_events`, `from_uid` the satisfied line). Whether this debtor
still owes isn't stated: a satisfaction may be of the whole judgment or a release of one
defendant. It wins over `case closed`, and a disposition printed on the line itself wins over it.

Lines of one judgment are tied only when they share the case, the entry date, the amount and the
creditors. Lines with no amount aren't tied. A co-debtor line that reads vacated, withdrawn or
stricken says nothing of this one, because a judgment is often vacated as to one defendant only.
A satisfaction the source has since superseded ties nothing.

Who each line is against (`judgment_obligor`, then `party`) decides which reading it gets:

| the two lines | reading |
|---|---|
| name no debtor in common (party id, or the words of the name in any order) | `co-debtor's line satisfied, this one not stated` |
| share a debtor (the same debtor listed twice, or a second judgment the record doesn't tell apart) | `same debtor's other line satisfied, this one not stated` (never paid) |
| either has no debtor stored | `a line of this judgment satisfied, whose not stored` |
| either names a garnishee or a bank | as before the twin rule (a garnishee owes nothing on the judgment) |

A garnishee is known by the role `garnishee` (`judgment_obligor.role` or `case_party.role`)
where an adapter writes one. No PA CountySuite source does today (obligor role is `principal`,
case party role `debtor`), so it is known by its name: `... - Garnishee`, `- Garn`, or
CountySuite's cut at 50 characters (`- Garnish`, `- Garnishe`). CountySuite also lists a writ's
bank with no such mark, so a line whose party name has a bank word (`claim_events.BANK_WORDS`:
BANK, CREDIT UNION, CU, FCU, N A, SAVINGS, TRUST COMPANY, PSECU, FARGO and the like) is read the
same way, and so is a person whose only satisfied twin is such a line. A bank that really is a
co-debtor loses the label too, and reads as before.

Names are compared word for word. One debtor typed two ways (one letter apart) reads as two
debtors, so that line reads co-debtor where "same debtor" is right. No fuzzy match is made.

Measured on stored rows, as of 2026-12-31 (lines moved from PR 523's reading):

| court | unpaid before | unpaid after | co-debtor | same debtor | whose not stored |
|---|---:|---:|---:|---:|---:|
| Lancaster | 33,722 | 33,667 | 63 | 5 | 56 |
| Dauphin | 46,086 | 46,037 | 106 | 215 | 9 |
| Lebanon | 10,835 | 10,812 | 0 | 0 | 23 (no `judgment_obligor` stored) |

Bradford, Butler and Westchester are unchanged.
