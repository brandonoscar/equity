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
| each position's `as_subordinated` | rank, what is ahead, the amount and the equity behind, in the stated order; only when `status` is `changed` |

The existing rank, amounts and equity still follow recording order. Nothing is reordered in them.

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
