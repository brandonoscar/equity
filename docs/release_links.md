# Tying releases to mortgages when the release cites nothing

`equity.matching.release_links` decides which mortgage an uncited release (satisfaction) pays.
The rules are in the module's docstring. In short: a release may pay a mortgage on the same lot,
recorded on or before it, with a shared borrower, when the release's lender-side party is the
mortgage's lender, a recorded assignee of it, or MERS named on both. One release closes one
mortgage. A mortgage is called paid only when every pairing that ties the most releases needs it.
Otherwise it is `one_of_n`: one of the group's N candidate mortgages is paid, and the records
don't say which. Dates break a tie in two cases only, both below.

## What never closes a loan

| Case | What happens |
|---|---|
| A vague payoff beside a clear one, and two loans both could fit | Neither loan closes. The vague one may pay a loan the index does not hold, so it cannot push the clear one onto a particular loan. Before, both closed. |
| PAT TESTOWNER SR's payoff and PAT TESTOWNER JR's loan | Not a candidate. When only one of the two papers prints JR or SR it is a doubt, unless another shared borrower settles it. A co-borrower they share does not settle a JR against a SR, and the son's purchase says nothing of the father's loan. |
| One payoff loaded from two indexes | One payoff. Copies are papers of two indexes, on one lot and day, with the same borrowers. Two ids in one index are two papers, even on one day. A loan loaded twice closes in both copies. |
| One payoff recorded on two lots | It pays one loan. The loans of the other lot are read too, then those of any further lot that lot's payoffs name, so the answer does not depend on which lot is asked about. |

The first rule sits in `resolve`, which judgments (`judgment_releases`), county-wide payoffs and
condominium liens share: one vague satisfaction no longer closes two judgments either.

The weekly match and the lien stack give the same answers; tests/matching/test_wrong_payoffs.py runs
the cases through both.

A lender printed as one word (MERS, PSECU) names a lender. It was dropped as if the paper named
none, and in Dauphin County PA that was half the mortgages (47,057 of 97,839), so clear payoffs
closed nothing. A word of the trade (BANK, HOME) or under four letters still names nobody, and a
borrower still needs two words.

One pairing now answers for every loan in a group. A lot with 200 loans and 200 payoffs takes under
a second; before, each loan needed its own search and the time grew with the cube of the count.

## The owners' purchase, and releases that come too soon

A release with no citation may pay a loan made before the index starts. Whether that is possible
decides two cases:

- **The purchase is on the record** (basis `purchase`). Every borrower the release names bought the
  lot by one recorded deed, and none of them conveyed it on or before that deed. If they have one
  mortgage on the lot, recorded 90 days or more before the release, the release pays it, even when
  the lender names tie only loosely. Of 10,011 New York releases by such owners, 224 (2.2%) have no
  mortgage of theirs on the lot. That is how often the index misses the loan.
- **The release came within 90 days of the loan** and the purchase is not on the record. It is only
  a doubt for that loan, whatever its lender. A refinance's new loan is recorded weeks before the
  release of the old one.
- **Both loans are on the record.** A loan under 60 days old is no candidate when the borrower has
  another one recorded 90 days or more before the release.

Why the second rule exists. In a sixth of New York's lots, among releases with one candidate loan
that were tied by MERS alone:

| | Released within 60 days of the loan |
|---|---:|
| purchase on the record | 5 of 399 (1%) |
| purchase not on the record | 440 of 721 (61%) |

The old rule called all of those loans paid. On those lots the new rules leave 1,287 loans unpaid
that it had closed. 1,151 of them ($2.3 billion as recorded) are now `one_of_n`. They close 2,942
others ($2.2 billion), 2,277 of them by `purchase`.

Why the third holds. In four counties that print the loan each release pays, among releases of a
borrower with one loan under 60 days old and exactly one of 90 days or more, the older one was paid
in 31,313 of 31,533:

| County | Older loan paid |
|---|---:|
| Utah County, UT | 26,919 of 27,060 |
| Trumbull, OH | 4,024 of 4,102 |
| Okeechobee, FL | 313 of 314 |
| Sanpete, UT | 57 of 57 |

The few New York releases that cite a loan are not typical: there it was 63 of 75.

On the hidden-citation test below, run over lots recorded from August 2015 to October 2026 with
deeds loaded (2026-12-28), the paid calls that could be scored were right 540 of 548 times (98.5%),
against 480 of 488 (98.4%) for the rules without this section. All 46 scored `purchase` ties were
right.

## Condominium liens

`equity.matching.lien_releases` ties a release that cites nothing to a statutory or association
lien when it names both the lien's creditor and its debtor, company suffixes aside. 98% of New
York's terminations of common-charge liens cite no lien. Of the 66 ties that a citation can check,
65 are right. It closes 3,931 liens there.
The lien stack shows it as `released_by_parties`, basis `both_names`.

Payoffs that name no lot at all are tied county-wide by their parties: see
[county_payoffs](county_payoffs.md).

One debt recorded several times is counted once: see [same_debt](same_debt.md).

Mortgages whose lender is only loosely tied to the release still count as possible answers
(tie `doubt`), but a release never closes one. Loose ties are: MERS on one side only, the two
lender names share a word that isn't generic (`BANK CITIZENS NA` and `BANK CITIZENS`), or either
side names no lender. A release that names a candidate's own lender besides MERS ('LENDER X,
MERS as nominee') is tied by MERS to no other mortgage.

## Foreclosure judgments

A foreclosure judgment usually ends in a court sale and no satisfaction is recorded. The lien stack
lists the clerk's or sheriff's deeds recorded after each judgment (`court_sales_after`, with
`to_creditor`). It is a flag: the judgment stays unreleased, since a personal balance may be left.
In Okeechobee, FL, 79 of the 183 judgments recorded on a lot are followed there by a clerk's deed to
their own creditor, half of them within 62 days.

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
