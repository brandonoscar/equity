# When an agreement changes the order of liens

Liens rank by recording date. In a subordination, one lender agrees to stand behind another.
The lien stack (`equity.forensic`, field `lien_order`) shows both orders: `by_recording`, and
`as_subordinated`, the order the recorded papers state. When the record leaves the second one
open, `status` is `not_settled`, `as_subordinated` is empty and `why` says what is missing. The
rules are in the docstring of `equity.matching.lien_order`.

| Field | Meaning |
|---|---|
| `status` | `as_recorded`, `changed` or `not_settled` |
| each row's `amount_recorded` | the amount on the lien as first recorded |
| each row's `changed_by` | later papers on the same debt (corrections, modifications, consolidations), each with the amount it states |
| each row's `amount_counted`, `note` | the one amount counted for the debt ([same_debt](same_debt.md)) |
| `subordinations` | each paper: what it puts `behind` and `ahead`, its `effect`, `why`, `liens_between`, and `also_held` (the two lenders' other liens, which the paper does not cite) |
| `doubts` | what else may change the order, though nothing here settles it (below) |
| each position's `as_subordinated` | rank, what is ahead, the amount and the equity behind, in the stated order; only when `status` is `changed` |

The existing rank, amounts and equity still follow recording order. Nothing is reordered in them.

## When the order can't be settled

`doubts` names the liens and papers behind each doubt. The order shown and the equity stay as they
are, and the title report lists each doubt under its gaps.

| `why` | Meaning |
|---|---|
| `loan_not_held` | papers on the parcel point to a loan that is not loaded (`loans_not_held`): it may be open and ahead |
| `judgment_lapsed` | an open judgment is past the state's lien term, counted from its last recording here. It may have lapsed, or a renewal may not be loaded |
| `date_unknown` | the judgment, or a renewal of it, has no recording date |
| `term_unknown` | `config/sol.yaml` has no confirmed lien term for the state, so whether its judgments lapsed can't be told |

A loan is not missing when a mortgage here explains the paper: its lender or a later holder signed
it before that mortgage was paid. Assignments are followed from one holder to the next, and every
spelling of MERS is one name. A holder whose cited assignment passed the loan on explains nothing
later, except the same assignment made once more. A second loan by the same lender, if it isn't
loaded, is missed. Nor is it missing when it was paid since: a later payoff that cites nothing
names the holder the paper leaves the loan with, no mortgage, lien, land contract or financing
statement here could be what it paid, and there is a payoff for each loan it may be for.

On 150 Dauphin parcels drawn by hash, 18 showed a missing loan before those rules and 10 after. All
18 were read by hand: none of the 8 dropped was a missing loan still open.

The judgment rows appear only when another debt is open too. Renewals of renewals count; a later
recording that no paper ties to the judgment does not. The term is counted from the recording, so where a state counts it from the day of judgment, a lien can lapse some time before
it is listed here.

## Financing statements

`fixture_filings` lists the financing statements (UCC filings in the land records) on the parcel:
`open`, `ended` by a termination that cites it or one of its continuations, or `may_have_ended`
when a later or undated termination cites nothing and names the same secured party. A filing and
its continuations are one row. They state no amount, so no total, rank or equity figure
counts them, and the title report names those not ended under its gaps. A filing usually lapses
after some years unless it is continued. That term is not applied: `last_recorded` gives the day to
count from.

## The citation does not say who gives way

The lake links a subordination to the document it cites with `subordinates`. That reads as "this
one is put behind", and the stack's notes used to say so. New York City's records show the
opposite. 178 subordinations there cite one mortgage and name one other lender with a loan on
the lot. The city's open data prints which party is on which side. In the 84 where a lien moves
behind a later one, the cited loan is the one moving **ahead** in 79 and the one giving way in 5.

So the order comes from the two sides' names, and a citation only helps choose between several
liens of one side.

## Which counties can be settled

The rule needs the index to print the sides. 232 of the 346 subordination codes in
`config/recorders/` give the first party as `lender`, the side giving way. The other 114 give both parties
one role, `other`, and always read `sides_not_recorded`.

New York City is one of those today. Its loader stores both parties as `other`, though the city
publishes the side. With the sides added by hand, the 178 read:

| Result | Papers |
|---|---:|
| changes the order (10 of them only settle two liens of one day) | 94 |
| confirms the recording order | 20 |
| no effect now (one lien left open) | 11 |
| not settled: another lien stands between | 20 |
| not settled: no lien here for one side | 16 |
| not settled: one side is only a nominee or unnamed | 9 |
| not settled: the cited loan's holder is not named | 6 |
| not settled: one lender on both sides | 2 |

Without them, 167 read `sides_not_recorded` and 11 have no effect.

50 of the 178, drawn at random, were read by hand against every mortgage on the lot. None was
put in an order the names contradict. The scanned agreements were not read.

The same 178 were then loaded into a small private index and read through the lien stack, one
lot at a time. 166 gave the same result. In the other 12 the stack knew more: 5 had an earlier
or same-day agreement that had already moved the lien between, and 7 had a lien paid by a
release that cites nothing.

## Limits

- Only recorded papers count. A lender can agree to stand behind another without recording it.
- The limits an agreement sets (up to an amount, or for one loan only) are in the paper, not in
  the index.
- With a third lien between, how the three share is state law. The stack names that lien and
  stops there.
- Tax liens and lis pendens are left out of both orders. They keep their place in `rank`.
