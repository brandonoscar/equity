# Tying releases to mortgages when the release cites nothing

`equity.matching.release_links` decides which mortgage an uncited release (satisfaction) pays.
The rules are in the module's docstring. In short: a release may pay a mortgage on the same lot,
recorded on or before it, with a shared borrower, when the release's lender-side party is the
mortgage's lender, a recorded assignee of it, or MERS named on both. One release closes one
mortgage. A mortgage is called paid only when every pairing that ties the most releases needs it.
Otherwise it is `one_of_n`: one of the group's N candidate mortgages is paid, and the records
don't say which. No tie is broken by date.

Payoffs that name no lot at all are tied county-wide by their parties: see
[county_payoffs](county_payoffs.md).

One debt recorded several times is counted once: see [same_debt](same_debt.md).

Mortgages whose lender is only loosely tied to the release still count as possible answers
(tie `doubt`), but a release never closes one. Loose ties are: MERS on one side only, the two
lender names share a word that isn't generic (`BANK CITIZENS NA` and `BANK CITIZENS`), or either
side names no lender. A release that names a candidate's own lender besides MERS ('LENDER X,
MERS as nominee') is tied by MERS to no other mortgage.

## The New York test

ACRIS (`ny.nyc.acris.real`) releases that cite exactly one mortgage, with the citation hidden.
Both rules see the same records. Run it with:

```bash
uv run python -m equity.matching.release_links <folder holding ny.nyc.acris.real's parts>
```

The folder needs the `instrument`, `instrument_ref`, `instrument_parcel`, `instrument_party` and
`party` parts. Pulling every month is about 10 GB, so the run below used the months from 2016-01 to
2024-12 (1.6 GB).

### Score on 2026-12-27 (recorded months 2016-01 to 2024-12; cited mortgages from 2016)

| | Today's rule (`party_release` in `matching/equity.py`) | `release_links` |
|---|---:|---:|
| Test releases | 730 | 730 |
| Mortgages called paid, right | 391 of 602 (65%) | 361 of 369 scored (97.8%) |
| Called paid, can't be scored | 0 | 18 |
| Test mortgages called paid | 391 | 368 |
| Test mortgages left `one_of_n` | n/a | 235 |

"Can't be scored": an uncited release outside the test could also pay that mortgage, and nobody
knows the right answer for it. Count all 18 as wrong and the rate is 361 of 387 (93.3%).

Before MERS ties were narrowed (a release naming a lender besides MERS ties only that lender's
loans), the score was 345 of 354 (97.5%) with 31 unscorable.

How it was measured: a called-paid mortgage counts as right when a test release cites it. It
counts as wrong when no test release cites it and every release that could pay it is a test
release whose citation names a different mortgage.

An earlier measurement of today's rule (501 of 1,074, in `docs/fifteen_sessions.md` on branch
`claude/sweet-sagan-tgmsto`) used a different window. Its months and test filter aren't
recorded, so the two figures don't compare directly.

What the 9 misses had in common, before `doubt` ties were added (16 misses then): the right
mortgage didn't qualify, so the release took the only mortgage that did. Causes: lender-name
spellings (`CITIZENS NA` and `CITIZENS`, `FCU` and `FEDERAL CREDIT UNION`), no lender named on
the right mortgage, MERS releasing a loan that doesn't name it, and servicers with no recorded
assignment.

## Philadelphia (2026-12-27)

`pa.philadelphia.rtt` records no citations, so every payoff there goes through this rule. Its
records stream into about 150 MB of mortgages, payoffs and their names (the full source is 3 GB).

| | Today's rule | `release_links` |
|---|---:|---:|
| Mortgages | 1,217,990 | 1,217,990 |
| Payoffs | 1,152,440 | 1,152,440 |
| Mortgages called paid | 624,127 | 581,244 |
| Payoffs used | 898,739 (several on one loan) | at most one loan each |
| Paid by both rules | 415,728 | 415,728 |
| Paid before, open now | 208,399 (138,401 of them `one_of_n`) | |
| Open before, paid now | 165,516 | |

Across all of Philadelphia, both rules see the same records. These counts are not limited to the
weekly match's matched parcels.

### Hand check of 40

20 drawn from "open before, paid now" and 20 from "paid before, open now", in a fixed hash order.
They were read against the lot's own recorded documents (dates, borrowers by masked key, lender
names), not against the paper documents. The working file, with names, stays under
`data/derived/` (git-ignored).

| Call | Count |
|---|---:|
| Open before, paid now: the records support the payoff (the payoff's lender is the loan's, or one lender's payoffs equal its loans) | 20 of 20 |
| Paid before, open now: right, today's rule had credited a payoff from another lender | 10 of 20 |
| Paid before, open now: one of several loans, the records don't say which | 3 of 20 |
| Paid before, open now: can't be settled from the index (a servicer or successor bank with no recorded assignment) | 4 of 20 |
| Paid before, open now: too cautious, likely paid (lender name variants such as `BANK DV SUSQUEHANNA`, and one misspelt name) | 3 of 20 |

The first hand check, before MERS ties were narrowed, found 7 too-cautious cases out of 20. Four
of them were a release naming its lender and MERS, which tied it to every MERS loan on the lot.
That rule is now narrowed.

What this doesn't measure: the share of Philadelphia calls that are right overall. Philadelphia
has no citations, so it has no answer key.
