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

Until then the county reads as `searched`: `equity.mortgage_search.county_sql` counts a mortgage as
tied when it has any lot number, on the roll or not. Dauphin's roll prints no total value, so no
wrong equity figure is shown there, but in a county with values every property would look debt free.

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

## Butler PA and Erie NY

Not traced. Butler's recorder prints a parcel number only inside the legal text and Erie's index
names no lot, so both would need their own tie first, and Erie's papers alone are about 740 MB.
