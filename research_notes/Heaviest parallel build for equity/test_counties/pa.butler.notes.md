# Butler County, Pennsylvania: timed test of one reading guide

Measured 2026-12-29 on 120 day files (12,221 documents, 2016-12-12 to 2026-11-06). Rules were tuned on 60 files. Unless marked, numbers are from the other 60 (6,050 documents). "Chance" is the same check with parcels shuffled between documents, 20 times. No names, addresses or case numbers here.

**Result:** the guide works. The printed number is right on about 98 to 99% of mortgages and satisfactions. By number or address it ties 95.6% of mortgages, 85.0% of deeds, 84.5% of satisfactions and 85.1% of mortgage assignments to a roll parcel.

## The four-zeros claim
True, but not the whole rule. Adding "-0000" puts 6,701 of 7,409 printed numbers on the roll (90.4%). Removing "part of" marks, turning spaces into dashes, padding the first block to three digits and filling a missing first block from the municipality brings it to 6,905 (93.2%).

## Parcel number, held-out
| Group | Documents | Print a number | Exactly one parcel | Several | None on roll | Right | Chance |
|---|---|---|---|---|---|---|---|
| Deeds | 1,354 | 1,211 | 1,051 | 86 | 74 | 523 of 563 (92.9%) | 0.01% |
| Mortgages | 1,631 | 1,574 | 1,426 | 84 | 64 | 877 of 890 (98.5%) | 0 of 17,774 |
| Satisfactions | 1,701 | 1,097 | 982 | 48 | 67 | 404 of 410 (98.5%) | 0 of 8,181 |
| Mortgage assignments | 201 | 166 | 140 | 11 | 15 | 72 of 75 (96.0%) | 0 of 1,477 |
| One-lot releases (MTG. RELEASE) | 209 | 109 | 74 | 11 | 24 | not proven (6 of 40) | 0 of 768 |
| Judgments and liens | 0 | - | - | - | - | none in this index | - |

"Right" = buyer or borrower is the roll's owner, on one-parcel documents recorded to 2023-04-13 whose parcel has no later sale (for satisfactions, no sale after the loan). Without that filter the same check gives 75.6% of 722 deeds, 86.3% of 1,054 mortgages and 62.4% of 727 satisfactions, because owners sold later.

Two checks that do not depend on who owns the parcel now:
- The county's own parcel layer lists the latest deed's number for each parcel. It names the same parcel on 536 of 541 deeds (99.1%, chance 0%).
- Where the document prints a street and the roll has one (2,891 documents): same street 2,616, same house number with another spelling 226, another house number 49 (1.7%), chance 0%.

## Releases and assignments to the loan they act on
| Held-out | Satisfactions | Mortgage assignments |
|---|---|---|
| Documents | 1,701 | 201 |
| Print the loan's number | 1,661 (97.6%) | 193 (96.0%) |
| Loan is older than the first loaded day | 1,006 | 128 |
| **Can be tied to a loaded loan** | **655 (38.5%)** | **65 (32.3%)** |
| Looked up / found / is a mortgage | 102 / 102 / 102 | 10 / 10 / 10 |
| Same borrower / same parcel number | 102 of 102 / 69 of 69 | 9 of 10 / 8 of 8 |
| Control: next document | 7 of 100 / 4 of 58 | 0 of 10 / 2 of 6 |

- These links are already stored (`instrument_ref`). The limit is the ten-year window, not reading.
- Borrower plus lender picks one loan on 79 of 102 satisfactions, right on all 79. That is among only 200 of 2,477 days of mortgages. Over the whole index a pair shares about 0.7 other loans on average (scaled up), so it will pick one less often. Use it only where no number is printed.

## Forty links by eye, names masked
None looks clearly wrong. 36 agree by name, street or the county's deed number. Two more are explained by other documents on the same parcel (a mineral lease with several lessors, and a 2022 resale). Two stay open: a late 2023 sale by companies the April 2023 roll does not show as owners, and an assignment of rents marked "part of", which covers only a piece of the parcel.

## Found on the way
- **The roll is an April 2023 release, but its stored owner date says 2026-12-23.** On 263 of 316 later deeds (83.2%) the seller is still the roll's owner. The tied deeds would supply the newer owner.
- **Parcel numbers arrive late.** Deeds and mortgages print one on 92 to 100% through July 2026 and on 16 to 34% from August (24 to 66 documents a month, all 120 files). Days younger than about five months need a second read.
- On mortgage assignments the borrower is stored as an assignor (a person is there on 409 of 415, all 120 files).

## Time and cost
Machine clock, 00:04 to about 00:19 UTC: reading notes and files 3 min, rules 5.5 min, checking 2 min, writing the guide and re-running it from the file 4 min. New download 75 MB in about 800 requests; 10 MB of that (assessments) was not needed. `check_guide.py` reads only `guide.yaml` and gives the same held-out counts for all 9 groups.

Estimate for the whole index: about 191,000 of 222,000 deeds, mortgages, satisfactions, one-lot releases and mortgage assignments would tie to a parcel (259,881 documents, from the earlier note, times the sample shares).

## Not finished
- One-lot releases are not proven, and the loan number they print is not stored.
- Printed numbers missing from the roll (504 of 7,409): half are after the roll's date; the rest were not traced.
- Lot key: 145 of 152 same-lot pairs print the same number, but how many documents it would add over the whole index is not measured.
- Borrower plus lender was not tested against every mortgage.
