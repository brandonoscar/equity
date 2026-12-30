# Keys for federal records

Federal records rarely print a parcel or an address. These five keys tie them to a person, a
company or another record without one. Code: `src/equity/federal_keys.py`. Settings:
`config/federal_keys.yaml`. Measured on the stored records on 2026-12-27.

```
uv run python -m equity.federal_keys run --remote               # every key, from storage
uv run python -m equity.federal_keys run --key ein --remote     # one key
```

The first run reads about 3.9 GB of columns from storage and keeps them; the next downloads
nothing. Matches go to `data/derived/federal_keys/` (private, never committed), one row each,
with both records' refs, the names as printed, the fields that matched and a grade.

## Grades

| Grade | Means |
|---|---|
| proven | An official number agrees **and** a name on it agrees |
| likely | Several fields agree, and the same rule run on impossible pairs is wrong 2% of the time or less |
| possible | A lead to look up. Never use it as a fact |

These are not the matcher's A, B and C, and change nothing in it. A name match alone is never
proof that someone is liable or owns a property.

## Results

| Key | Matches | Wrong-match check | Grade |
|---|---|---|---|
| Court + case number | 363,292 of 430,845 federal judgments tied to a docket | 0.12% share a name when the court is wrong | proven, or possible when no name agrees |
| Two people on a bankruptcy, both owners of one parcel | 12,003 matches in 10 counties | by county, below | likely or possible |
| EIN inside a Texas taxpayer number | 34,929 companies shared with Form 5500, 26,548 with IRS nonprofits | with the number off by one, 0.4% have the same name | proven with the same name, likely with a shared word |
| Federal judgment recorded at a county | 26 in Westchester NY, 0 in Warren OH | 0 with creditors shuffled | likely |
| Federal case number printed by a county | **0** | | stopped |

### Court and case number

At least one name must agree before a match is proven; "United States" does not count, since it
is in thousands of cases. Of 30 `possible` rows read, most were the same case with a misspelled,
cut or missing name.

**Judgments entered after June 2021 had almost no docket until 2026-12-28.** The first docket
load kept only cases on an older list of judgments, which ends there. The loader now reads the
judgments already in storage and adds only the dockets storage lacks
(`courtlistener_dockets.py plan-new`):

| Entered | Judgments | Docket before | Docket after |
|---|---|---|---|
| Through June 2021 | 413,040 | 345,161 (83.6%) | 345,497 (83.6%) |
| July to December 2021 | 1,854 | 18 | 1,854 |
| 2022 | 3,266 | 8 | 3,266 |
| 2023 | 3,391 | 7 | 3,389 |
| 2024 | 3,570 | 7 | 3,569 |
| 2025 | 3,864 | 6 | 3,861 |
| January to June 2026 | 1,847 | 0 | 1,842 |
| **After June 2021, all** | **17,792** | **46** | **17,781 (99.9%)** |

It added 18,044 dockets in 34 parts and changed no stored data file. 20 of 20 sampled new dockets
agree with CourtListener's own site on court, number, filing date and case name.

### Two people together

Both full names must agree: word order ignored, two or more words each, no conflicting middle
initial or suffix. Companies are left out, and so are bankruptcies and parcels with other than
two people. Three checks run the same rule where a match should be chance: couples whose first
names are swapped within one court and surname, a nearby court, and courts in other states. A
county is `likely` only when all three are 2% or less and 50 or more cases matched.

| County | Matched | Swapped couples | Nearby court | Other states | Grade |
|---|---|---|---|---|---|
| Franklin OH | 4,134 | 1.4% | 2.3% | 1.1% | possible |
| Baltimore County MD | 2,380 | 1.0% | 1.3% | 0.7% | likely |
| Anne Arundel MD | 1,171 | 0.9% | 1.9% | 1.4% | likely |
| Polk IA | 1,093 | 0.5% | 1.2% | 0.6% | likely |
| El Paso CO | 1,021 | 0.2% | 2.7% | 3.4% | possible |
| Gwinnett GA | 872 | 0.8% | 3.2% | 3.0% | possible |
| Harford MD | 868 | 1.0% | 1.1% | 1.1% | likely |
| Chester PA | 368 | 3.9% | 5.6% | 2.0% | possible |
| Greenville SC | 69 | 3.5% | 6.4% | 7.4% | possible |
| Rutherford TN | 27 | 4.4% | 0.5% | 1.9% | possible |

When both middle initials are printed and agree, the match is `likely` in every county: 5,249
matches, 0.3% wrong by swapped couples. That one check was measured over all ten counties
together, and it was not run against other courts. The nearby-court figure overstates error,
because some of those couples really did move.

The first test found 6,021 because it read half of the bankruptcy files.

Two debtors on one Westchester judgment, against co-owners: 70 matched, 2.3% wrong, so
`possible`.

### EIN

Texas builds a company's 11-digit number on its EIN and puts a 1 in front. A 7 marks a person's
number, a 3 a payee with neither. The Comptroller's pages do not explain a 2. Only 1 is read; no
other number leaves the query. The pages also don't say which digits are the EIN. The names do:
78% of the numbers shared with Form 5500 carry the same name, against 0.4% when shifted by one.

A shared word alone turns up on 9.4% of shifted numbers, so it is weak by itself. It is `likely`
here only because the number agrees too. Of 50 matches with no word in common, many were a
renamed company, a parent, initials or a spelling slip, and the rest cannot be told from the
names. They stay `possible`.

### Judgments recorded at a county

Same debtor, a creditor word in common that isn't a common one, amount within 5% (or $500, since
the federal file rounds to $1,000), entered at the county within two years after. All 26 matches
were read: the debtor and creditor agree on every one. One county record matched two federal
cases for the same amount, so at least one of that pair is wrong. The plan asked for 50, so the
key stays `likely`. Without the amount it is `possible`.

Florida was not run: three county indexes were sampled (Volusia, Duval, Santa Rosa) and none
prints a judgment amount.

### Printed case numbers

Dougherty and Newton GA, Clatsop OR, Calhoun and Williamson TX. 1,008 documents print something
shaped like a federal number, 37 match a number in the right court, and no name agrees on any.
Those read were the counties' own case numbers, such as child support cases. Dropped.

## Newest judgments first

```
uv run python -m equity.federal_recent --remote      # every judgment since July 2021
```

Writes `data/derived/federal_recent/judgments.csv` (private). Each of the 17,792 judgments
entered since July 2021 has its full names from the docket when a name agrees (17,554 do).

- **Order:** the buyer's own rule in `config/buy_box.yaml`: how many of the buyer's flags it
  meets, then the amount, then oldest first. No new score.
- **Shown apart, with the reason:** the intake screens (intellectual property 2,879, placeholder
  debtors 1,417, solvent debtors 701, mega-bank creditors 407, debtor column naming the
  creditor's side 36), governments 613, big companies 329, insurers 262 and seized property
  104. Some have two reasons. 12,595 are left in the ranking, and 1,030 of them meet all four flags that can be checked here.
- **Not checked, and counted for no row:** linked property, a bankruptcy under the name, a
  release. Some of these judgments are already paid.
- **Amounts are not the award.** They are the statistics file's, in thousands. 2,408 ranked rows
  have only its top code, so they rank as if they had no amount.
- The big-company names are a short list made by hand from the ranked rows
  (`config/federal_keys.yaml`, `recent`), so some big companies are still in the ranking.

`--dockets 100` then reads the free CourtListener entries of the top 100, newest first, back to
the judgment: `top_dockets.csv` has each award, payoff, assignment and bankruptcy entry found.
The account allows 125 requests a day, so run it again the next day to finish.

## Limits

- Matches were read by Claude, not by a person. Names agreeing on paper is all that was checked.
- The control rates are estimates of chance, not a count of errors found.
- The bankruptcy and parcel records are from different dates. A match says the couple owned the
  parcel when the county file was made, not when they filed.
- Fannie Mae, Freddie Mac and Ginnie Mae loan files are never matched: their terms forbid it.
