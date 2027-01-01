# Payoffs that name no lot, tied by their parties

`equity.matching.county_payoffs` decides which mortgage a payoff (satisfaction) pays when the
payoff prints no lot and cites nothing. It reads the whole county index, by exact rules. It runs
only for the sources listed in `config/county_payoffs.yaml`: today, Hernando, Indian River and Walton Counties, FL.

It adds to [release_links](release_links.md), which needs both papers on one lot. Where that rule
says anything about a loan, its answer stays.

## Why the names are not enough

Hernando's index starts on 2024-07-17. Most payoffs recorded since then pay loans made before it,
which the index does not hold. Putnam County FL prints the book and page each payoff pays, so it
shows what happens: cut Putnam to windows the length of Hernando's index, and a payoff that shares
a loan's borrower and lender pays that loan only 33% to 55% of the time. Matched through MERS (the
registry named for thousands of lenders) it is 1% to 9%.

So a loan is called paid only with all of these:

1. Same source, loan recorded on or before the payoff, no citation on either, and a shared lot
   when both print lots.
2. The same borrowers on both papers.
3. The payoff's lender is the loan's lender, or the new lender on a recorded assignment. MERS
   alone never closes a loan.
4. The loan was at least 180 days old. An earlier payoff usually pays the loan it replaced.
5. A reason this loan was the one paid: the borrower bought within 5 days of the loan, or sold or
   borrowed again within 120 days of the payoff, on the same lot when both print lots.
6. No judgment or lien of the same two parties that the payoff could pay instead.

One payoff pays one loan. Anything less closes nothing and says why:

| `release_note` | Meaning |
|---|---|
| `one_of_n` | A payoff by this loan's lender could pay it or another of the group's loans (`release_candidates` is N) |
| `maybe_older` | A payoff could pay this loan, or as well a loan or lien older than the index |

The loan stays open and its amount stays counted in both cases. No date ever picks a loan.
`release_basis` says what tied them (`county_lender`, `county_assignee`, `county_mers`, ...) and
`party_release_uid` names the payoff, so the tie can be re-derived.

## Scores with the answers hidden

`python -m equity.matching.county_payoffs <lake folder> <source> <start:end> ...` cuts a source to
a window, hides every citation from the rule, then compares. "Right" is right over right plus
wrong. A payoff that pays a loan outside the window counts as wrong when the rule puts it on one
inside. "No answer" is a payoff whose citation can't be resolved.

The six Putnam windows from 2008 to 2024-05 and New York 1997-07 to 1999-11 were used to choose the
rule. The rest were not, except that the full runs overlap them.

| Source and window | Used to choose | Called paid | Right | Wrong | No answer | Right % |
|---|---|---:|---:|---:|---:|---:|
| Putnam FL, six windows of 28 months | yes | 534 | 505 | 20 | 9 | 96.2 |
| New York City 1997-07 to 1999-11 | yes | 1,472 | 1,409 | 44 | 19 | 97.0 |
| Putnam FL 2024-07-17 to 2026-11-17 | no | 152 | 149 | 3 | 0 | 98.0 |
| Okeechobee FL, three windows of 28 months | no | 298 | 269 | 4 | 25 | 98.5 |
| New York City 1995-01 to 1997-05 | no | 848 | 793 | 46 | 9 | **94.5** |
| Okeechobee FL 2016 to 2026 | overlaps | 2,164 | 1,860 | 45 | 259 | 97.6 |
| Putnam FL 2006 to 2026 | overlaps | 6,768 | 6,484 | 179 | 105 | 97.3 |
| Gadsden FL 2016-12 to 2026-12 | no | 1,160 | 1,107 | 34 | 19 | 97.0 |

- Gadsden was added on 2027-01-01, with the book and page read from its legal text. Of its 34 wrong,
  8 pay a loan older than the index, 14 cite another paper (an assignment, a modification, a deed)
  and 12 cite a page that is not in the index. All are counted as wrong.
- **Florida passes 97% on the windows not used to choose the rule (1,525 of 1,566, 97.4%). New York
  does not (94.5%)**, and the six older Putnam windows, pooled, are just under (96.2%).
  New York is not listed in the config: its payoffs carry lots, so release_links covers them.
- New York's dense citations end in 1999; only 0.5% to 1% of recent payoffs there cite a loan.
- Some "wrong" answers are clerks' misprints: in the full Putnam run, 81 of 170 examined cite a
  number one character off the matched loan's own. They are still counted as wrong above.
- The rule finds few: 25% to 30% of the loans paid inside a 28-month window.

## Hernando, before and after

12,663 mortgages tied to a property (ties not loaded in the shared lake; run on a private copy):

| | Before | After |
|---|---:|---:|
| Paid | 0 | 359 (on 350 properties) |
| Open, `one_of_n` | 0 | 262 |
| Open, `maybe_older` | 0 | 2,126 |
| Open, no payoff could be theirs | 12,663 | 9,916 |

Of the 359, 355 were paid by the loan's own lender and 4 by a recorded new lender.

100 of the 359, drawn in a fixed hash order, were read against every other paper of the same
borrowers (names masked):

| Reading | Count |
|---|---:|
| Contradicted by the record | 0 |
| Supported, and the payoff prints the loan's lot, or the lot was sold or borrowed against again within 120 days | 76 |
| Consistent, but resting on borrower, lender and purchase alone | 24 |

## Indian River

Its index starts on 2016-12-11 and has no citation between papers. Over the whole index (read
2027-01-01, 65,958 mortgages) the rule gives:

| | Mortgages |
|---|---:|
| Paid | 9,908 |
| Open, `one_of_n` | 5,582 |
| Open, `maybe_older` | 17,447 |
| Open, no payoff could be theirs | 33,021 |

Of the 9,908, the loan's own lender paid 9,664 and a recorded new lender 244. Two settings are its
own:

- Only a paper coded `SATISFACTION` closes a loan. The clerk's other code, `RELEASE`, would close
  about 2,700 more, but it also ends a lis pendens or an assignment of rents, and in Gadsden only 1%
  of closings rest on one, so how often it is right is not known. It can still leave a loan open.
- A payoff that prints a court case number ends that case or its judgment, and takes no part.

What was checked:

- **80 closings, drawn in a fixed hash order, were read against every other paper of the same
  borrowers**, before those two settings: 70 supported, 9 consistent only, 0 contradicted, 1 can't
  tell. That only bounds the error below about 4%. A search for contradictions in all of them found
  7 wrong or likely wrong: 3 payoffs of a foreclosure case, 2 papers on different property, 2 loans
  assigned to somebody else. The two settings remove the first kind; the rest stand.
- With the lots hidden from the rule, 487 of its closings print a lot on both papers. 451 print the
  same one. The other 36 were read one by one: 30 are the same lot spelled another way, 2 are
  another property, and 4 can't be told. Few payoffs print a lot (about 7%), and those name MERS
  less often than the rest, so they are not a fair sample. It shows the right property, not the
  right loan on it.
- For the loan, the 97% is inferred from Putnam, Okeechobee and Gadsden, as it is for Hernando.
  Gadsden is alike in borrowers per loan, purchases and MERS. At Indian River's mix of evidence its
  score is 96.9%.

## Walton

Its index starts on 2016-12-12 and has no citation between papers. Payoffs print no land. Over the
whole index (read 2027-01-01, 63,811 mortgages):

| | Mortgages |
|---|---:|
| Paid | 6,150 |
| Open, `one_of_n` | 4,240 |
| Open, `maybe_older` | 21,763 |
| Open, no payoff could be theirs | 31,658 |

Only `SATISFACTION` closes a loan. `RELEASE` is 41% of the payoffs and seems to follow the lender's
own wording, so many paid loans stay open: it would close about 2,700 more. A payoff that names
another county takes no part.

What was checked:

- **80 closings, drawn in a fixed hash order, were read against every other paper of the same
  borrowers**: 68 supported, 11 consistent only, 0 contradicted, 1 can't tell. That only bounds the
  error below about 4%.
- A search for contradictions in all of them found 3 likely wrong: 2 where the same bank recorded a
  second payoff that fits better (the loan is paid either way), and 1 payoff of a loan in another
  county, which the setting above now leaves out. A payoff of a loan older than the index by the same
  lender would leave no trace, so this search would miss it.
- The 97% is inferred from Gadsden. At Walton's mix of evidence Gadsden's score is 96.9%. Walton has
  more MERS loans (53% against 46%) and more purchase loans (59% against 49%).

Brevard, Duval and Santa Rosa FL are not listed: their indexes keep one name on each side of a paper.
With Gadsden cut down to the first name on each side the score is 742 of 770 (96.4%), under the bar.

## Not checked

- The papers themselves. Both checks read the clerks' indexes.
- The listed counties' own share right: they print no citations, so 97% there is inferred from
  Putnam, Okeechobee and Gadsden.
- Any county outside Florida and New York City.
