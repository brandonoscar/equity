# 50 pilot properties traced by hand: Dauphin PA and Westchester NY

On 2026-12-30, 25 properties in Dauphin County, PA and 25 in Westchester County, NY were drawn at
random and read by hand from the recorded papers we hold, without seeing the code's answer. None is
among the 102 of 2026-12-28. The code's lien list was then compared.

**With the data as stored today, 13 of the 50 are fully right.** In both counties the lien list shows
no loan at all, because no recorded paper is tied to a property. All 13 are properties where the
hand trace found no loan on record either.

A property counts as right when every loan and lien, its state, and the open debt agree. In
Westchester the index prints no amounts, so there it is every paper and its state.

| Fully right | Dauphin (25) | Westchester (25) | All (50) |
|---|---:|---:|---:|
| Data as stored | 5 | 8 | **13** |
| Papers tied to properties (below), code on main | 18 | 10 | 28 |
| The same, with PR 421 | 21 | 10 | 31 |
| The same, with PR 421 and the wrong-payoff fixes | 24 | 10 | 34 |

The last Dauphin figure flatters the fix: one-word lenders were found in these same lots. A second
random draw of 25 Dauphin lots, traced before it was scored and not used for any fix, gives 16 on
main, 20 with PR 421 and 23 with the fixes.

No version called a live loan paid on any of the 75 properties. The error here is loans not shown,
which makes equity read too high just the same.

How they were drawn: Dauphin, among the roll's properties with a recorded loan, payoff or lien;
Westchester, among those whose owner's name is on such a paper (136,883 of 259,990). So these are
scores for properties with papers, not for the whole roll.

## Why Dauphin shows no loan

The recorder prints a property as `DD-MMM-PPP-UUU-UUUU` and the tax roll as `DD-MMM-PPP`. Compared
whole, 0 of 82,057 recorded lots are on the roll. On the first three parts, 80,837 (98.5%) are.
The check: the roll's owner shares a name word with the buyer on the lot's latest deed for 49,735 of
50,764 lots (98.0%), against 249 of 51,413 (0.5%) when lots are paired at random. 67,710 of the
roll's 114,393 properties would gain their loans and payoffs.

Until then the county is not searched: none of the recorder's numbers are on the roll
(`unjoined_recorders`, [mortgage_search.md](mortgage_search.md)). Before that rule it read as
`searched`. Dauphin's roll prints no total value, so no
wrong equity figure is shown there, but in a county with values every property would have looked debt free.

What is still wrong once they are tied (3 of 50 lots with the fixes): the borrower or the lender is
spelled differently on the loan and on its payoff.

## Why Westchester shows no loan

The clerk's index names no lot. Its nine-digit control number is the roll's deed book (five digits)
and page (four), so the existing deed rule ties 92,576 deeds to 92,576 properties. The check: the
buyer shares a name word with the roll's owner on 85,565 of 92,338 (92.7%), against 534 of 92,369
(0.6%) at random. `equity.mortgage_links` then ties 53,450 of 172,838 mortgages, those recorded with
the purchase.

That lifts the score only from 8 to 10. Of 19 open loans the hand trace found, 4 are shown. The other 15
are mostly refinances: the index does not say which property they are on, and the trace placed them by
owner, town and date. Of the 25 hand answers, 7 are certain, 14 likely and 4 a guess.
Westchester stays a county where the honest answer for a refinance is "can't tell".

## The same gap elsewhere

Every recorder source that stores lot numbers was sampled against the county's roll (20 sources):

| Recorder | Lots on the roll |
|---|---|
| Dauphin PA | none; 98.5% on the first three parts |
| Nevada County CA | none of 1,374; 1,337 (97.3%) once `000` is added: the recorder prints 9 digits, the roll 12 |
| Trumbull OH | 72% |
| Sanpete UT | 79% |
| Pickens SC | 87% |
| Susquehanna and Wayne PA | no roll loaded to compare |
| the other 13 | 92% to 100% |

The county guides, measured later on more papers, correct two of these. Trumbull prints numbers as
its roll does: 25,295 of 26,114 (97%) are on it. Nevada County prints a number on deeds and some
affidavits only, never on a loan, so adding `000` ties no loan there.

## Butler PA: 25 more

Traced the same way on the same day (the fallback county, not part of the 50). The draw is from the
57,987 properties with a loan or payoff once the papers are tied.

| Fully right | Butler (25) |
|---|---:|
| Data as stored | **3** |
| Papers tied to properties, on main or with PR 421 and the fixes | 20 |
| The same with the fixes, and `MTG. RELEASE` read as a partial release | 21 |

**No loan is shown today**, because no recorded paper is tied to a property. The papers do say which
one they are on: the legal text prints `Parcel:` and the roll's own number (without its final
`-0000`, and sometimes without a leading zero). That ties 66,039 of 72,041 mortgages, 48,215 of
59,363 deeds and 48,831 of 85,132 payoffs, and 27,034 payoffs also cite a tied loan. Two checks:

- The county's parcel file prints the recorder's document number of each property's latest sale, at
  the end of a longer number. On the 23,648 papers that have both and name one property, 23,030
  (97.4%) agree. Those sales alone tie 28,206 deeds, and the buyer is the roll's owner on 32,025 of
  32,228 properties (99.4%), against 399 (1.2%) at random.
- By the printed parcel number, the latest buyer is the roll's owner on 95% to 98% of properties
  last sold in 2017 to 2022, and on 29% to 43% after that: the roll is from 2023, so newer owners
  are not on it.

**One live home loan is called paid**, on every version of the code. The county records
`MTG. RELEASE` when a lender frees one piece of land, and `pa.butler.recorder_index` loads it as a
full payoff. None of its 9,635 cites a loan, while 4,883 of 5,000 sampled satisfactions do; and
8,327 (86%) have a deed by the same borrower within 30 days, against 966 of 5,000 (19%). Read as a
partial release it closes nothing. The cost: on two lots, three gas-company loans that were freed
from the lot read as open.

What was still wrong on the other lots: financing statements that the lien list did not show. They are
now listed in `fixture_filings` ([lien_order](lien_order.md)); these lots were not scored again.

The roll has only an assessed value, so no equity figure was checked.

## Erie NY

Not traced: its index names no lot, and its papers alone are about 740 MB, over the download limit.

## Butler, PA

On 2026-12-31, 60 Butler properties with a recorded loan were drawn at random and traced by hand, then
50 more. Only the list of open loans was compared: the county's values were not checked. Most misses
were loans gas companies took on thousands of leased lots ([other_interest.md](other_interest.md)).

| Open loans fully right | Before that rule | After |
|---|---:|---:|
| First 60 (seen while the rule was written) | 44 | 59 |
| Next 50 (answers saved first) | 39 | **49** |

After that draw a review made the rule stricter (the borrower's name must say energy, mining or
the like). It still finds the same 27 loans, and both scores stayed the same.
