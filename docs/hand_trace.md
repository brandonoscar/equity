# 102 properties traced by hand

On 2026-12-28, 102 properties in nine counties were read by hand from the recorded papers we hold,
without seeing the code's answer: every mortgage, assignment, agreement, payoff, judgment and lien,
the debt still open, and the lien order. The lots were picked for having several papers, so they
are harder than an average lot. The code's lien list was then compared.

A property counts as right when every lien's state, the open debt, the lien order and any
older loan the papers point to all agree.

| County | Properties | Right before | Right after |
|---|---:|---:|---:|
| Bronx, NY | 10 | 1 | 7 |
| Brooklyn, NY | 10 | 1 | 4 |
| Queens, NY | 10 | 4 | 7 |
| Okeechobee, FL | 12 | 9 | 9 |
| Trumbull, OH | 12 | 10 | 10 |
| Delaware, OH | 12 | 12 | 12 |
| Sussex, DE | 12 | 11 | 11 |
| Utah County, UT | 14 | 12 | 12 |
| Sanpete, UT | 10 | 6 | 8 |
| **All** | **102** | **66** | **80** |

| | Before | After |
|---|---:|---:|
| Liens with the right state | 197 of 214 | 206 of 214 |
| Properties with the right open debt | 80 of 102 | 89 of 102 |
| Properties with the right lien order | 93 of 102 | 93 of 102 |
| Older loans the papers point to, shown | 4 of 14 | 10 of 14 |

**The "after" column flatters the fixes**: they were written from the misses on these same lots.
Delaware, OH and Sussex, DE were traced after the rules were written, and nothing changed there.
The larger tests in [release_links](release_links.md) and [same_debt](same_debt.md) use other lots.
The equity figure could be checked only through the open debt it subtracts.

## What was wrong, and what was done

| Cause | Now |
|---|---|
| A release weeks after a refinance closed the new loan, not the old one | fixed: [release_links](release_links.md) |
| A release under another lender's name left the owners' only loan open | fixed when their purchase is on the record |
| An agreement that cites nothing was not tied to the loan signed with it | fixed: [same_debt](same_debt.md); needs the signing date in the index |
| An agreement for more than every loan held was ignored | fixed: its amount is counted |
| A reverse mortgage's copy to HUD counted twice | fixed |
| Releases of condominium liens were not read | fixed |
| Papers about a loan the index does not hold were not mentioned | listed in `loans_not_held` |
| Sussex, DE: 19,806 mortgages labelled `MORTGAGE` (December 2016 to August 2018) loaded as `OTHER` | config fixed; stored rows need a relabel |

## Still wrong

| Cause | Properties | Why it stays |
|---|---:|---|
| An older loan counted at its first amount, not the paid-down one (3 to 7% too much debt) | 6 | joining it would, when wrong, hide a whole loan |
| Chains of agreements split or spread over several lots | 1 | no rule read from the names is safe |
| An agreement that restates a loan of the same day on other lots, citing nothing | 1 | not certain by hand either |
| A foreclosure judgment after the court sale has no satisfaction | 2 | the sale is shown (`court_sales_after`); the judgment may still be owed in part |
| The lender's name is misspelled, or a partial release cites nothing | 2 | flagged or left open |
| Two loans, and one release that fits both | 2 | shown as `one_of_n`, both counted |
| Lien order that hangs on a loan the index does not hold, or on a lien that may have lapsed | 8 | the hand answer is "not settled"; the code gives the recorded order |
