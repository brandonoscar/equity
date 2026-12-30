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
| `ny.statewide.parcels`, Westchester | 257,387 parcels, 257,068 with an owner | owners as of about 2025-11-30 |

Each count equals the number of rows stored in the shared data on that day.

- **40,894 endings are not 40,894 paid judgments.** They are 39,246 satisfactions, 869 vacated
  judgments and 779 part payments, on 36,188 different judgments: 34,808 paid, 728 only set aside, and
  652 only paid in part, which are still open.
- **The owner list is a year old.** In every town, deeds up to November 2025 are on it and no deed of
  December 2025 is. A sale since then shows only as a deed out by the owner's name.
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
| `town_loan.same_owner_town`: the one parcel the borrower owns in the loan's town | 51,626 more | 30% |
| both | **106,353** | **62%** |

Why the rest have no parcel ("can't tell", never "no loan"):

| Reason | Mortgages |
|---|---|
| the borrower is no known owner in that town (land sold before the owner list, a new spelling) | 43,669 |
| two or more parcels fit | 9,550 |
| a deed to the borrower there is tied to no parcel | 8,711 |
| the borrower deeded land there away later, or after the owner list was made | 3,578 |
| no single town that the settings name | 898 |
| the borrower bought land there within the next 30 days | 56 |
| no usable borrower name | 23 |

How often the second rule is right (the first two by `uv run python -m equity.town_loans check`):

| Check | Right | Of | |
|---|---|---|---|
| The land, by the owner list: loans whose parcel the deed recorded with them gives. Those deeds were hidden, and the rule had to land on the same parcel without them | 37,590 | 37,714 | **99.7%** |
| The person: the rule run on one borrower; another borrower of the loan is printed on that parcel, spelled the same | 20,434 | 22,527 | 90.7% |
| The same, on 150 drawn at random, Claude reading the 12 that are not spelled the same: initials, misspellings, short names | 150 | 150 | 100% |
| A harder one: loans recorded with a deed that no parcel is known for, its buyer hidden. The rule tied 3,028; 968 of those parcels have a deed of their own to compare | 947 | 968 | 97.8% |

What the checks do not show:

- The first one tests the owner list almost alone, on land that is still owned by the borrower.
- 150 of 150 still allows about 2 wrong in 100.
- 13,510 links (26%) rest on one name: 10,704 on one person, 2,806 on one company. No second fact
  confirms them. Two people of the same name in one town would look like one.
- 32,448 links (63%) rest on the owner list alone, and 31,138 of those are on a parcel with no tied
  deed. Nothing in this index says when the borrower bought it.
- In the last check the rule could not see a deed that it does see in use, where it says "can't tell".

Two rounds by a separate agent broke earlier versions: loans tied to homes already sold, or bought later
under another spelling; names with an apostrophe or a middle name; company names with short forms. Those
cases are tests now. Each condition was also changed on a copy, one at a time (94 changes): the tests
caught 80, and tests were added for the rest, except 2 where the change makes no difference.

The rule is **not approved** (`approved: null` in `config/town_loans.yaml`), so `run` refuses. It also
needs `same_owner_town` in the list of `instrument_parcel.method` (a migration, as V0066 did for
`same_day_deed`); until then `run` stops with nothing written. Pages that show a link must print its
label, `linked by rule`.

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
- Not checked, because it is not stored: state tax warrants, property tax debts, mechanics' liens. For a
  judgment sent from another court, the day that court filed it: the ten years may run from that day.
- A separate agent counted every step again with its own code. Steps 1 to 5, 7 and 8 at grade A agree.
  At step 6 it has one more (27), and 8 at the end for A or B: it does not count a seller's open loan
  agreement as a loan, and this count does.
- The matcher changes still open that day (pull requests 381 and 423) were tried on the same copy: no new
  judgment reaches step 5, 59 wrong grade B matches go, and 13 grade A matches of two debtors become B.
