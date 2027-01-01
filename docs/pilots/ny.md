# New York pilot: Westchester

What the stored records of Westchester County can and cannot say about a debtor's land, counted on a
private copy on 2026-12-30. Nothing here was written to the shared data. No names, addresses or case
numbers: those stay in `data/derived/`.

## What is stored

| Source | Rows | Covers |
|---|---|---|
| `ny.westchester.clerk_index` | 779,968 documents | recorded since 2016-12-12 |
| `ny.westchester.civil_judgments` | 101,244 money judgments | docketed since the same week |
| `ny.westchester.notices_of_pendency` | 19,207 notices | the same |
| `ny.statewide.parcels`, Westchester | 257,387 parcels, 257,068 with an owner | deed numbers to about 2025-11-30, owner names to about 2025-02-28 |

Each count equals the number of rows stored in the shared data on that day.

- **40,894 endings are not 40,894 paid judgments.** They are 39,246 satisfactions, 869 vacated
  judgments and 779 part payments, on 36,188 different judgments: 34,808 paid, 728 only set aside, and
  652 only paid in part, which are still open.
- **The owner list is a year old, and its names are older.** In every town, deeds up to November 2025
  are on it and no deed of December 2025 is. But of the deeds it prints, the buyer is the listed owner
  for 82% to 91% of each month up to February 2025, 72% in April and 32% in September: the number is
  new and the name still the seller's. A sale since then shows only as a deed out by the owner's name.
- **The clerk's index prints a town and nothing else about the land**: no lot, address or loan amount.
- **A deed's number says when it was received**: `53 012 3456` is day 12 of 2013 (53 + 1960). On all
  678,983 numbered documents that day is on or before the recording date. The owner list prints the
  number of the last deed, so it dates purchases older than the index. 97,002 parcels print none.
- **The market value column is not always one.** Eight towns leave it empty, and in six more (White
  Plains, Mount Pleasant, New Castle, Eastchester, Somers and Lewisboro) the typical value is far too
  small to be a market value. Use it in Bedford, Cortlandt, Mamaroneck, Mount Kisco, New Rochelle,
  Peekskill, Pelham, Pound Ridge, Rye Town, Scarsdale and Yonkers.
- **19 days of land papers and one of judgments are cut short**, by 1,535 rows and 3
  ([pull request 454](https://github.com/brandonoscar/equity/pull/454)); a row is one name on a
  paper. A deed, loan or payoff of those days may be missing here.

## Deeds

`equity.deed_links` ties 94,315 of 154,987 deeds to a parcel (61%): the owner list prints one deed a
parcel, its last. The town printed on the deed is the parcel's town in 94,282 of 94,313. Claude read 50
drawn at random: all 50 were right.

The list prints wrong numbers. On 2,123 more parcels its number leads to a deed that shares no name with
the listed owner. `named: true` in `config/deed_links.yaml` leaves those out.

## Mortgages

The two rules, on 172,838 mortgages:

| Rule | Tied | Share |
|---|---|---|
| none (before) | 0 | 0% |
| `mortgage_link.same_day_deed`: the deed recorded the same day | 54,727 | 32% |
| `town_loan.same_owner_town`: the one parcel the borrower owns in the loan's town | 51,620 more | 30% |
| both | **106,347** | **62%** |

Why the rest have no parcel ("can't tell", never "no loan"):

| Reason | Mortgages |
|---|---|
| the borrower is no known owner in that town (land sold before the owner list, a new spelling) | 43,669 |
| two or more parcels fit | 9,550 |
| a deed to the borrower there is tied to no parcel | 8,711 |
| the borrower deeded land there away later, or after the owner list was made | 3,579 |
| no single town that the settings name | 898 |
| the borrower bought land there within the next 30 days | 56 |
| no usable borrower name | 23 |
| a deed that day names a buyer much like the borrower | 5 |

How often the second rule is right (the first two by `uv run python -m equity.town_loans check`):

| Check | Right | Of | |
|---|---|---|---|
| The land, by the owner list: loans whose parcel the deed recorded with them gives. Those deeds were hidden, and the rule had to land on the same parcel without them | 37,589 | 37,713 | 99.7% |
| The person: the rule run on one borrower; another borrower of the loan is printed on that parcel, spelled the same | 20,433 | 22,526 | 90.7% |
| The same, on 150 drawn at random, Claude reading the 12 that are not spelled the same: initials, misspellings, short names | 150 | 150 | 100% |
| A harder one: loans recorded with a deed that no parcel is known for, its buyer hidden. The rule tied 3,028; 968 of those parcels have a deed of their own to compare | 947 | 968 | 97.8% |

**How many links are wrong: probably about 3 in 1,000 (179 of 51,620).** The first check cannot say.
Where the borrower's name still leads to the right parcel the rule can only be right, so 99.7% measures
the owner list. A link goes wrong where the name does not lead there (sold since, held by a trust, spelled
in another way) and leads to other land. Of 8,668 test loans like that, 124 got a link (1.4%): 45 up to
2024, against 1,231 where no name fits any parcel and nothing is in doubt, and 79 against 1,796 in 2025.
In use the second kind counts 3,883 loans up to 2024 and 847 later; at the same rates 179 links are wrong.
That takes a refinance to go wrong as often as a purchase. It leaves out a purchase whose own deed spells
the buyer in another way, which the test cannot hold.

**Against another hand trace.** 25 Westchester properties were drawn at random and their papers read by
hand for pull request 458, without seeing any link. Of the 19 open loans placed on those properties, the
same-day rule ties 2 to them and this rule 8 more; 9 stay "can't tell" (two or more parcels fit 3, no
known owner 4, a deed with no known parcel 2). All 17 loans of the trace that this rule ties agree with it:
9 on the property, 8 on other land. The trace went by owner, town and date too, so it is a second reading
of the same papers, not a second source.

What the checks do not show:

- 150 of 150 still allows about 2 wrong in 100.
- About 13,500 links (26%) print one borrower, about 2,900 of them a company. No second fact
  confirms them. Two people of the same name in one town would look like one.
- 32,443 links (63%) rest on the owner list alone, and 31,134 of those are on a parcel with no tied
  deed. Nothing in this index says when the borrower bought it.
- In the last check the rule could not see a deed that it does see in use, where it says "can't tell".

Four rounds by separate agents broke earlier versions: loans tied to homes already sold, or bought later
under another spelling; names with an apostrophe or a middle name; company names with short forms; a
purchase whose deed, recorded beside the loan, spells the buyer in another way; an owner list whose names
are older than its deeds. Those cases are tests now. Each condition was also changed on a copy, one at a
time (119 changes): the tests catch all but 2, where the change makes no difference.

The rule is **not approved** (`approved: null` for each clerk in `config/town_loans.yaml`), so `run`
refuses. It also needs `same_owner_town` in the list of `instrument_parcel.method` (a migration, as
V0066 did for `same_day_deed`); until then `run` stops with nothing written. Pages that show a link must
print its label, `linked by rule`.

```bash
uv run python -m equity.lake_sync pull-state --help        # then pull-parts: the clerk and the owner list
uv run python -m equity.deed_links run --source ny.westchester.clerk_index
uv run python -m equity.mortgage_links run --source ny.westchester.clerk_index
uv run python -m equity.town_loans check                   # counts and measures, writes nothing
```

## From judgments to leads

Counted on 2026-12-30 from the stored records only. "Companies" are judgments with at least one company
debtor. Grade A is the same name at the same address (the matcher's automatic rules); grade B needs a
person to confirm it.

| Step | All | Companies | People only |
|---|---|---|---|
| 1. Money judgments stored | 101,244 | 39,706 | 61,538 |
| 2. $30,000 or more | 9,622 | 5,398 | 4,224 |
| 3. Not paid in full or set aside | 7,770 | 4,408 | 3,362 |
| 4. Docketed in the last ten years (the lien on land) | 7,634 | 4,321 | 3,313 |
| 5. A debtor owns a parcel on the list, grade A (A or B) | 272 (578) | 99 (204) | 173 (374) |
| 6. The loans on it are known | 26 (53) | 11 (20) | 15 (33) |
| 7. The printed value is above what is ahead | 3 (9) | 3 (5) | 0 (4) |
| 8. No bankruptcy case under the name | 3 (7) | 3 (5) | 0 (2) |

Where the 272 grade A judgments stop at step 6 (one can stand under two reasons through two parcels):

| Reason | Judgments |
|---|---|
| bought before December 2016, so older loans cannot be seen | 90 |
| the owner list prints no deed, so nothing says when they bought | 85 |
| the deed is from a relative, themselves or their own company: older loans may stand | 26 |
| an owner deeded land in that town away after the owner list was made | 17 |
| the debtor deeded this parcel away | 11 |
| a loan in that town that no rule could place, or a payoff that fits two loans | 12 |
| a suit over land names an owner in another case | 5 |
| the seller had a loan there with no payoff found | 4 |
| the last deed does not name the debtor | 1 |
| the debtor is a public body | 2 |

Of the 26 that pass step 6, 23 stop at step 7: an open loan, and the index prints no loan amounts.
Four of the 7 left are owed to a city, whose judgments may not be for sale.

- **The two walls are data, not matching.** The index starts in December 2016, and it prints no loan
  amount. A title search answers both, one parcel at a time.
- Names are read loosely against a lead and strictly for it: a loan, sale, lien or bankruptcy under the
  same name with another middle initial counts against it.
- A loan the seller took before December 2016 cannot be seen, paid or not. A normal sale pays it off; only
  a title search proves it. The same holds for Erie below.
- Not checked, because it is not stored: state tax warrants, property tax debts, mechanics' liens. For a
  judgment sent from another court, the day that court filed it: the ten years may run from that day.
- A separate agent counted every step again with its own code. Steps 1 to 5, 7 and 8 at grade A agree.
  At step 6 it has one more (27), and 8 at the end for A or B: it does not count a seller's open loan
  agreement as a loan, and this count does.
- The matcher changes still open that day (pull requests 381 and 423) were tried on the same copy: no new
  judgment reaches step 5, 59 wrong grade B matches go, and 13 grade A matches of two debtors become B.

### Two matcher changes, tried on the private copy only

Neither is in the code: `names.py` and `resolve.py` belong to other work, and the lines are in the pull
request that added this section. Counted 2026-12-31.

1. **A name that ends in DBA, AKA, FKA, NKA or T/A.** The clerk ends a party's name with the word
   and prints the trade name as the next party. `debtor_name_variants` returns nothing for such a name, so
   it never matches. 10,300 debtor entries on the stored Westchester judgments end so.
2. **The buyer on the deed that the owner list cites.** The list often prints one owner of two, or cuts a
   name short. The deed it cites, by number, names every buyer in full. The change adds those buyers as
   owners beside the list's names, with the list's address, only where the list prints the surname (or
   the company's first word) of somebody who bought by that deed: 89,298 of the 94,315 tied deeds.

| | Main | With 1 | With 1 and 2 |
|---|---|---|---|
| Debtors matched, grade A | 3,362 | 3,536 | **3,922** |
| Step 5, grade A (A or B) | 272 (578) | 289 (588) | **310 (620)** |
| Step 6 | 26 (53) | 27 (54) | 33 (62) |
| Step 7 | 3 (9) | 3 (10) | 3 (10) |
| Step 8 | 3 (7) | 3 (8) | 3 (8) |

- **Is a buyer the list leaves out still an owner?** On parcels where the list prints one of two buyers,
  6,655 later loans (more than 30 days after the deed): the buyer it leaves out signs 94.0%, the one it
  prints 98.1%. Where it prints both, each signs 97%.
- **Are the new matches right?** 50 of the grade A ones that change 2 adds, drawn at random and read by
  Claude: 49 right, 1 cannot be told, none wrong. 3 of the 50 debtors are public bodies.
- No grade A match is lost.
- 28,206 of the 52,679 parcels whose cited deed has two or more people as buyers print only one person
  on the list.
- The end of the count hardly moves: the one judgment added at step 8 is grade B and owed to a very
  large bank. More matches do not help while old loans and loan amounts cannot be seen.

## The backup county: Erie

Counted on 2026-12-31 on a private copy. Nothing was loaded or changed. Steps 5 to 8 are for companies only.

**What differs from Westchester.** Erie's index prints the amount of every judgment, tax lien and loan,
and a satisfaction cites the judgment it ends. It prints no debtor address and no town for a loan. So a
company can only be matched by its name (grade B), and every open loan under the name anywhere in the
county counts as ahead.

| Step | All | Companies | People only |
|---|---|---|---|
| 1. Judgments docketed since 12 December 2016 | 194,022 | 16,139 | 177,883 |
| 2. $30,000 or more | 10,074 | 7,585 | 2,489 |
| 3. No satisfaction, vacatur or cancellation cites it | 8,339 | 6,181 | 2,158 |
| 4. Docketed in the last ten years | 8,294 | 6,151 | 2,143 |
| 5. A debtor company's name is an owner's on the parcel list (grade B) | | 99 | |
| 6. The loans on it since December 2016 are known | | 18 | |
| 7. The printed value is above everything that may be ahead | | 9 | |
| 8. No New York bankruptcy under the name | | 9 | |

Where the 99 stop at step 6 (one can stand under two reasons through two parcels):

| Reason | Judgments |
|---|---|
| bought before December 2016, or no deed that can be found | 73 |
| the debtor deeded the parcel away | 9 |
| the deed the list prints does not name the debtor | 8 |
| the debtor deeded land away after the owner list was made, parcel not known | 6 |
| no real price on the deed, or from themselves | 3 |
| a suit over land names the debtor | 3 |

Of the 18, 7 stop at step 7 because what may be ahead is more than the value, and 2 because the parcel is
on the county's tax foreclosure list: it may be sold, and those deeds do not name the owner. Six of the
nine left are owed to a public body, so three may be for sale.

- **A company's name is read without the clerk's closing word** (DBA, AKA) and a legal form counts
  against a match only when both sides print one and they differ.
- **Six of the nine rest on a name with one distinctive word**, by `equity.matching.org_conflict` (pull
  request 390), among them all three that may be for sale. Many companies share such a name: look the
  company up in the state's register before acting on one.
- **Which loan a payoff ends is not printed.** Each payoff ends one earlier loan of that lender; where
  loans are left, the largest that can still be open count as ahead.
- **A separate agent counted every step again, twice.** Its last count has the same 18
  and 9, and each difference at steps 1, 2 and 5 was traced and settled.
  It found errors in the first two versions: a payoff rule that kept paid loans open, a loan under a
  shortened name, people's own names taken for companies, and the tax foreclosure list.

### Mortgages, with their amounts

Erie prints an amount on 249,417 of its 249,428 mortgages and nothing about where the land is. The rule
above (`equity.town_loans`) works there with the county in place of the town: a loan takes the one parcel
its borrower owns in the county. It is off for Erie too (`approved: null`).

| | Mortgages | Share |
|---|---|---|
| All, 12 December 2016 to 24 November 2026 | 249,428 | |
| Same-day deed rule (on main, not run) | 67,498 | 27% |
| The one parcel the borrower owns in the county | 48,643 | 20% |
| **Both** | **116,141** | **47%** |

Of the rest: two or more parcels fit 58,254; the borrower is no known owner 53,061; a deed to them has no
known parcel 15,124; they deeded land away 6,538; bought within 30 days 204; the owner list's deed is
newer than the loan 45; no usable name 42; a deed that day names a buyer much like them 19.

**About 1 link in 100 is probably wrong**, two to three times Westchester's rate, because no town narrows
it down. Worked out as above it is 366 of 48,643: 98 wrong links against 802 test loans up to 2024, and
261 against 2,876 in 2025; in use, 2,537 and 616. An agent that had not seen this put it at about 1%
(0.3% to 3%).

| Check | Right | Of | |
|---|---|---|---|
| The deed recorded with the loan hidden (measures the owner list, as above) | 28,311 | 28,670 | 98.7% |
| Only where no name leads to the right land: the rule should say nothing | 10,438 | 10,797 | 96.7% |
| The person: a second borrower printed on the parcel, spelled the same | 23,672 | 26,016 | 91.0% |
| 150 at random with two or more names on both sides, Claude reading the 28 not spelled the same | 147 | 150 | 98% |

- Of the 3 not confirmed in 150, two parcels print only one of the borrowers and one names another
  co-owner. None is shown to be wrong. Nor were any of 120 more that an agent read; 2 were in doubt.
- The agent found 7 wrong links, all purchases whose deed, numbered just before the loan, spells the buyer
  in another way. The rule now stops at those.
- The owner list names buyers up to about October 2024, though it prints deeds up to November 2025.
- 33,959 of the 48,643 rest on the owner list alone: nothing printed says when the borrower bought. About
  25,600 print one borrower, so nobody else can confirm them.
- **A stranger of the same name:** with the borrowers of random Westchester loans in place of Erie's own,
  the rule ties 0.77% of the loans.

### How far a name alone goes for a person

Westchester prints addresses, so it can check a name match.
A stranger's rate comes from matching each county's debtors to the other county's owners.

| The owner's and debtor's names, owner on one parcel | Same street address, Westchester | Same address or town | Right, by the strangers' rate (Erie; Westchester) |
|---|---|---|---|
| Three words or more, all the same | 71% of 45 | 82% | 98%; 96% |
| Two words and the same middle initial | 73% of 525 | 84% | 92%; 95% |
| Two words, an initial on one side only | 43% of 2,621 | 54% | 64%; 55% |
| Two words, no initial | 52% of 3,234 | 65% | 77%; 72% |

- The strangers' rate is the kinder figure: family names cluster in one county, and it cannot see that.
  An address that differs is not proof of a stranger either: people move.
- Two people named together on one judgment who own one parcel together: 60 of 77 pairs (78%) also share a
  street address. Across the two counties only one pair met by chance.
- So a middle initial makes a lead worth checking, not a match. Without one, a quarter to a half
  can be somebody else.
