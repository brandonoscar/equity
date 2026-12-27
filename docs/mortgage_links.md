# Mortgages tied to parcels: what was measured, and what still has to read it

Rules: `docs/definitions.md`, "Recorded mortgage ↔ parcel, linked by rule". Code:
`equity.deed_links`, then `equity.mortgage_links`. Measured 2026-12-27 on downloaded copies.
**Nothing was written to the shared bucket: the links below are not in the index yet.**

## Before: which recorder sources tie documents to parcels

Share of documents with a parcel in the 20 largest recorder sources (evenly spread files;
personal-property records left out):

| Source | Deeds | Mortgages | Payoffs | Assignments |
|---|---|---|---|---|
| New York City (`ny.nyc.acris.real`) | 100% | 100% | 100% | 100% |
| Utah County UT | 100% | 100% | 98% | 99% |
| Indian River FL | 77% | 73% | 0% | 0% |
| Hamilton OH | 45% | 33% | 22% | 17% |
| Nevada County CA | 16% | 0% | 0% | 0% |
| Horry SC | 12% | 0% | 0% | 0% |
| Brevard FL | 10% | 0% | 0% | 0% |
| Duval FL | 3% | 0% | 0% | 0% |
| Santa Rosa FL | 2% | 0% | 0% | 0% |
| Hudson NJ, Orange CA (partial build), Eagle CO, Shelby TN, Chelan WA, Erie NY (partial build), Volusia FL, San Mateo CA, Burlington NJ, Westchester NY, Citrus FL | 0% | 0% | 0% | 0% |

## After: deeds and mortgages, by county

"Roll" is the parcel roll's one deed per parcel; "sales" adds Florida's sale file. Florida's
counties are all recorded days since 2024-12-26: the state prints no older deed, so mortgages
recorded before 2025 there still have no parcel.

| Florida | Deeds tied: roll | with sales | Mortgages: before | after | Mortgages tied |
|---|---|---|---|---|---|
| Duval | 55.9% | 80.4% | 0% | 38.4% | 21,011 of 54,669 |
| Brevard | 53.6% | 75.9% | 0% | 39.2% | 16,531 of 42,195 |
| Volusia (adapter not merged) | 48.5% | 69.1% | 0% | 40.2% | 14,860 of 36,955 |
| Santa Rosa | 60.0% | 86.1% | 0% | 44.5% | 6,927 of 15,560 |
| Citrus (adapter not merged) | 58.1% | 83.3% | 0% | 40.0% | 5,538 of 13,852 |
| Walton | 58.8% | 80.9% | 0% | 47.3% | 5,104 of 10,792 |
| Highlands | 59.9% | 76.6% | 0% | 34.8% | 2,322 of 6,671 |
| Wakulla | 59.5% | 87.2% | 0% | 48.8% | 1,361 of 2,788 |
| Gadsden | 53.0% | 76.3% | 0% | 36.0% | 563 of 1,563 |

| Elsewhere | Read | Deeds: before | after | Mortgages: before | after | Payoffs after | Assignments after |
|---|---|---|---|---|---|---|---|
| Erie NY | all loaded (build unfinished) | 0% | 61.1% (114,524) | 0% | 28.5% (58,564) | 0% | 0% |
| Newton GA | all | 0% | 42.4% | 0% | 22.6% | 5.0% | 15.1% |
| Meigs OH | all | 0% | 66.8% | 0% | 16.2% | 0% | 0% |
| Cass NE | all | 0% | 41.9% | 0% | 12.1% | 0% | 0% |
| Cerro Gordo IA | all loaded (build unfinished) | 0% | 36.7% | 0% | 17.5% | 0.6% | 4.3% |
| Greenwood SC | 600 days | 0% | 46.6% | 0% | 26.3% | 0% | 0% |
| Horry SC | 500 days | 11.6% | 17.3% | 0.1% | 9.1% | 0.2% | 0% |
| Chester PA | all | 66.9% | 66.9% | 0% | 25.6% | 2.4% | 5.0% |
| DeKalb AL | 250 weeks | 59% | 59% | 0% | 24.1% | 0% | 0% |
| DeSoto MS | 60 days | 45.9% | 45.9% | 0% | 20.4% | 0% | 0% |
| Dutchess NY | 60 days | 47.7% | 47.7% | 0% | 28.3% | 0% | 0% |
| Surry NC | 60 days | 63.1% | 63.1% | 0% | 2.3% | 0% | 0% |
| New Castle DE (adapter not merged) | 60 days | 99.1% | 99.1% | 0.6% | 41.9% | 0% | 0.6% |
| Indian River FL | 60 days | 76.1% | 76.1% | 72.5% | 83.4% | 0.1% | 0.7% |
| Hamilton OH | 60 days | 44.3% | 44.3% | 30.6% | 31.7% | 23.3% | 12.8% |
| Sussex DE | 60 days | 82.9% | 82.9% | 96.8% | 97.6% | 77.9% | 78.3% |
| Nevada CA | 60 days | 15.8% | 15.8% | 0% | 5.8% | 0% | 0% |
| West Virginia, 30 counties | 40 weeks each | 49.5% | 49.5% | 0% | 20.3% (3% Lewis to 29% Jefferson) | 0% | 0% |

Where only some days were read, payoffs and assignments are undercounted: the mortgage they cite
is often on a day that was not read. Most indexes here cite no document
at all, and Erie's cite only for tax liens and judgments. Not measured:
Okeechobee FL, Forsyth, Avery, Columbus, McDowell and Transylvania NC.

Why the rest stay untied: a refinance has no deed beside it, the roll prints only a parcel's
latest deed, and many names differ by a middle initial. Surry's index names the borrower on
one deed of trust in eleven.

## How the mortgage rule was tested

1. **Against the parcel the index itself prints.** Where a mortgage has its own, the rule's answer
   was compared with it. Random: another deed of the same day.

   | County | Rule agrees | Random |
   |---|---|---|
   | New York City | 4,002 of 4,006 (99.9%) | 5.0% |
   | Utah UT | 3,822 of 3,841 (99.5%) | 0.6% |
   | Indian River FL | 449 of 461 (97.4%) | 3.7% |
   | Sussex DE | 1,413 of 1,469 (96.2%) | 1.5% |
   | Hamilton OH | 411 of 432 (95.1%) | 0.9% |

   Many of the misses are the index's own typing: of the 117 in Utah, Sussex and Indian River
   (before the check below was added), 64 print the same lot numbers in both legal descriptions
   beside two parcel numbers that often differ by one digit.
2. **Against the legal description** both documents print, in counties with no parcel on
   mortgages. Same words on the mortgage and its deed, before that check was added: Brevard
   98.6%, Santa Rosa 98.3%, Citrus 97.1%, Cass 95.2%, Highlands 93.3%, Volusia 93.1%, Walton
   92.6%, Duval 78.4%, Gadsden 64.5%, Meigs 47.5%, Newton 41.1% (those last four add or cut
   words; 93% to 99% share a number). Random deeds of the same day: 0.3% or less everywhere.
   Because of this the rule now refuses a pair whose descriptions share no number (0.05% to
   3.4% of pairs). In Utah that dropped 25 wrong links and 9 right ones.
3. **By hand:** 50 links in 11 counties, names and streets masked. All 50 fit; where the index
   prints a legal description the land is the same, and in 44 the mortgage is the next document
   recorded after its deed.
4. **By recording order.** In Duval 18,313 of the 21,011 mortgages (87%) are the very next
   document after their deed and 20,932 (99.6%) are within five. The rule does not use this.

Two deeds that fit make no link, counting deeds tied to no parcel (630 mortgages in Duval, 388 in
Brevard); `tests/test_mortgage_links.py` holds this. How the deed links were tested is in
`config/deed_links.yaml`.

## Hooks: what has to change where these links are read

Not changed here. Until the first two are in, loading these links can make equity look wrong.

1. Which counties count as searched for mortgages. The weekly match reads mortgages only from the
   recorder sources its state config names (New York City, Philadelphia, Utah County, Pend
   Oreille WA), so none of the counties above is counted there today. The search index
   (`search_index.py`, `v_parcel_equity`) reads every source, and counts a county as soon as one
   mortgage or release there has a parcel: Horry SC, with 0.1% of its mortgages tied, already
   gets an equity figure. Links by rule would add Duval at 38% and many more. Both places need a
   minimum share of mortgages tied, and "partly searched" below it.
2. `src/equity/matching/equity.py`, `party_release`: a payoff that cites nothing closes a mortgage only on a shared
   lot, and payoffs in these counties have no lot. A mortgage tied by rule would stay open after
   it was paid. For a lot whose method is `same_day_deed`, look for the payoff by borrower's
   name and lender in the county, or say "payoff not searched". (`cited` works as it is.)
3. `src/equity/matching/resolve.py`, `d_lot` (and `ro_lot`): a parcel tied by `same_day_deed` or
   `cited_document` must not count as "the debt is recorded against the parcel" (grade A).
4. `src/equity/search_index.py`: `instrument_parcels` keeps `method` but not `evidence`. Show
   "linked by rule" beside a parcel whose method is `same_day_deed` or `cited_document`, in
   `--parcel`, `--show`, the title report and the claim package.
5. After any recorder build, run `equity.deed_links`, then `equity.mortgage_links`.
