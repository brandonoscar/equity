# Tying releases to mortgages when the release cites nothing

`equity.matching.release_links` decides which mortgage an uncited release (satisfaction) pays.
The rules are in the module's docstring. In short: a release may pay a mortgage on the same lot,
recorded on or before it, with a shared borrower, when the release's lender-side party is the
mortgage's lender, a recorded assignee of it, or MERS named on both. One release closes one
mortgage. A mortgage is called paid only when every pairing that ties the most releases needs it.
Otherwise it is `one_of_n`: one of the group's N candidate mortgages is paid, and the records
don't say which. No tie is broken by date.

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
