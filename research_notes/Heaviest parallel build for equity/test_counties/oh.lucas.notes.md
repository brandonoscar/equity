# Lucas County OH: what the test found (2026-12-29)

**Keep this county.** About 6 in 10 deeds and 7 in 10 mortgages tie to one parcel by exact rules, right about 97 to 99% of the time by checks the rules did not use. No rule was changed after the held-out half was run. None of these links is stored today. All numbers are measured here on the held-out half (60 days, 13,199 documents) unless marked.

## Why it works
- Deeds print `TransNo:`, the Auditor's transfer number. The first part of the sale number in the stored `oh.lucas.parcel_sales` is the same number, and that list carries the parcel. It starts 2021-01-01 and holds priced sales only.
- Those deeds also print the plat name. Lucas numbers parcels plat by plat, so tied deeds teach which numbers belong to which plat (13,700 labelled parcels, 3,900 plats, from 430 days).
- Plat plus owner name then ties documents that print no number.

## Results
| Group | Documents | Print what the rule needs | Exactly one parcel | Right | By chance |
|---|---|---|---|---|---|
| Deeds, transfer number | 4,470 | 4,199 (1,387 on the list) | 1,271, plus 116 with a set | 95.0% same buyer; 98.7% buyer or seller | 0.4%; next number 0.5% |
| Deeds, plat + name | 4,470 | 4,415 (3,950 with a learned plat) | 2,285 | 889 of 900 (98.8%) | 1.0% tie with a shuffled plat |
| Mortgages, same-day deed | 3,476 | 1,424 have one such deed | 1,106 | same plat on 93.8% of 1,411, before the rule asks for it | 2.1% |
| Mortgages, plat + name | 3,476 | 3,326 (2,935 learned) | 2,275 | 560 of 566 (98.9%) | 0.6% tie with a shuffled plat |
| Releases, stored citation | 3,367 | 2,642 (999 cite a loan inside the load) | 32 of 49 cited loans at hand are tied | borrower 49 of 50, lender 50 of 50 | next number 0 of 50 |
| Court entries (foreclosure), plat + name | 104 | 82 (79 learned) | 20 | 26 of 28 sold within 18 months, 21 to a buyer named on the entry (both halves, since 2020-12) | 1 and 0 of 28 for a lot nearby; 1 of 79 tie with a shuffled plat |
| Liens of all kinds | 251 | 80 (62 learned) | 24 | not scored | 1 of 62 with a shuffled plat |

All steps together: **deeds 59.5% to one parcel (61.8% with sets), mortgages 68.8%.** By age: 2016-2020 deeds 42.7%, mortgages 60.9%; 2021-2026 deeds 70.9%, mortgages 74.2%.

- Before 2021 there is no direct answer key. Ties by roll owner alone were contradicted by a later sale by someone else on 0.6% of 511 deeds and 0.5% of 583 mortgages, against 24% and 22% for a lot nearby. That implies about 2.4% wrong.
- Name alone, one parcel in the county: it lies in the printed plat 85% (deeds) and 90% (mortgages). Not safe without the plat.
- Whole county, estimated (sample share times type totals): 112,000 deeds, 94,000 mortgages, 25,000 releases, 4,500 assignments.
- More days help. Share of mortgages with a printed plat that the plat rule ties: 38% with 60 days learned, 53% with 120, 62% with 240, 68% with 430. There are 1,235 such days.

## Releases and assignments
- 78% of releases and 64% of assignments have a stored citation. Every one whose day was at hand was found (143 and 41).
- 63% cite a loan recorded before the load begins (2016-12-12).
- Borrower plus lender is unsafe here: names fit the cited loan 84 of 90 times, but for private borrowers the same search also met 73 other loans (both halves).

## 40 links by eye, names masked
None looks wrong (so up to about 7% could be). Four are weaker: three where the "plat" is a whole town, one at a plat's edge. Mix: 19 deeds, 16 mortgages, 5 liens or court entries.

## Problems in the stored data
1. **LIEN sides.** The landowner sits on the stored "creditor" side on 44 of 80 liens where one side could be tied (both halves). The index lists either side first, in every year.
2. **Joined names.** The page joins two parties as `A/ B`; the loader splits only ` / `. It affects 44% of mortgage lender rows, 27% of court-entry rows, 1.6% of borrower rows.
3. `IN RE TO` is stored as a party. It is a filler.
4. Court entries and partial releases have no stored citation (0 of 209 and 0 of 153, both halves). The settings file says the page shows one on 62 of 63 court entries. Getting it needs a reload.

## What the shared code must do that the draft format lacks
- Go from a printed number to a parcel through another stored source, not only the roll.
- Learn a table from the county's own tied deeds (plat to parcel numbers) and look up the nearest labelled parcel.
- Run steps in a fixed order; later steps use earlier ties.
- Know who held a parcel on a date: roll owner, listed buyers and sellers.
- Return a set of parcels, and "one of several" as its own answer (367 deeds, 196 mortgages).
- Split and skip party names, clean plat spellings, allow one-letter aliases.
- Choose the debtor's side by evidence. Use citations already stored as rows.

## Not finished
- Liens have no accuracy score, only the chance rate and 3 looked at by eye.
- Earlier owners read from the index's own deeds: with 204 of about 1,001 older days, 34 more deeds and 22 more mortgages tied (2%). Perhaps 10 points in the whole county (estimated); where it could be compared it agreed only 11 of 15 times, so it is not in the guide.
- The one-parcel mortgage ties through a deed with several parcels were not tried.

## Cost
19 minutes (00:04 to 00:23 UTC): about 3 reading files, 8 on rules, 6 checking, 2 writing. 131 MB in 1,419 files. Beyond the 120 measured days: 400 days of the instrument table to learn plats, and 180 older days for the test under "Not finished". Rerun: `build.py`, `learn.py`, `final.py 0`, `final.py 1`. Scripts: `build.py`, `learn.py`, `tie.py`, `final.py`, `cite.py`, `old_check.py`, `curve.py`, `chain.py`, `eye.py`, `replay.py` (replays the guide's patterns: same counts).
