# Tying recorded documents to parcels: how many, by which rule, what is left

Tags: **[M]** measured here on 2026-12-28, read-only; **[Q]** quoted; **[E]** estimated. Counts only. File names such as `lotpos.json` are scratch files that are not kept in the repo.

Bottom line: about 33M documents print a legal description and have no parcel [E]. Of the 129 finished builds that look ready, a rule is measured for 12 (5.9M documents) and likely for 8 more (5.2M). Another 35 (3.0M) need a public parcel layer read again, which is an outside step. For the other 74 (19.4M) I found no roll-side match yet. The parcel number reliably holds the lot in only one of the 35 non-Florida counties in `deed_links.yaml` that have ties stored. At full scale the limit is reading the files, not finding agents.

## 1. How many documents have legal text and no parcel link?

### Takeaway

About 15.9M in 205 indexes with no link table, plus at least 17M in indexes that have one. Judgments gain little: only about 19% of recorded judgments and liens print legal text.

### Cited Findings

| Indexes sampled [M] | Documents | With legal text [E] | Deeds + mortgages (with text) [E] | Releases + assignments (with text) [E] | Judgments, liens, lis pendens (with text) [E] | Link rows [M] |
|---|---|---|---|---|---|---|
| 205 with no link table | 31.4M | 15.9M | 14.2M (8.0M) | 6.6M (2.6M) | 2.0M (0.5M) | 0 |
| 34 with a link table | 35.6M | 22.3M | 11.9M (10.3M) | 11.2M (6.7M) | 5.1M (0.9M) | 5.2M |

- [M] 302 folders: 285 `recorder_index`, 14 `archive_land_records`, 3 `clerk_index`. 267 hold documents; 59 have a link table and 208 do not (`inv.json`).
- [E] Method: each index's exact document count times the shares seen in its sampled files, usually 2 (701,716 documents read in all, `table.json`).
- [M] 146 indexes with no link table print text on at least a fifth of deeds and mortgages: 15.5M documents with text.

### Inferences

- "At least 17M" is 22.3M with text minus 5.2M link rows.

### Gaps

- 28 indexes were not in this sample: 25 in West Virginia (with deed ties) and 3 in Nebraska.

## 2. Of the ready builds, how many rolls can really be matched?

### Takeaway

12 are measured, 8 likely, 35 possible after a re-read, 74 not shown. The search agent's rule (its list) now gives 129 builds, because one more has been sampled.

### Cited Findings

| Group | Builds | Documents [M] | Which |
|---|---|---|---|
| Prints the parcel number, matched to the roll [M] | 7 | 2,816,625 | Burlington NJ, Chester PA, Butler PA, Cowlitz WA, Whatcom WA, DeSoto MS, Cabell WV |
| Tied by lot, measured [M] | 5 | 3,064,669 | Canadian OK, Gadsden FL, Brevard FL, Jefferson WV, Newton GA |
| Likely | 8 | 5,232,484 | Missoula MT and Kane UT print the number, not matched yet (Kane: 3 of 3 sampled). Citrus, Highlands, Walton FL are in PR 358. Volusia, Santa Rosa, Wakulla FL are untested |
| The roll's public layer prints legal text we did not keep [Q] | 35 | 2,990,126 | 30 WV; Lubbock, Fayette, Tom Green TX; Garfield CO; Hall NE |
| Nebraska: only a last-sale date per parcel [Q] | 37 | 628,870 | All other NE |
| Street address only | 1 | 546,522 | Fayette KY |
| No roll-side match found | 36 | 18,230,650 | Duval FL is 10.5M of it; also Shelby TN, Eagle CO, Chelan WA, Washington UT, NC, OH, OR |

- [M] The stored roll has no legal description, subdivision, lot or block column, and `source_record` keeps only a hash. [`replay`](../../src/equity/lake.py) needs raw files on the loading machine, so storage cannot supply the raw record.
- [Q] West Virginia's layer has `FullLegalDescription` and `LegalDescription1/2/3` ([catalog](../../docs/parcel-catalog/states-M-W.md), [wells-minerals.md](../../docs/sources/wells-minerals.md)).
- [M] The Texas file has `LEGAL_DESC`, filled on 25 of 25 rows of the saved test response, all from one county ([fixture folder](../../tests/fixtures/adapters/tx.statewide.parcels)). It would also serve 16 more unlinked Texas indexes with text.
- [M] Shelby TN has no roll stored: the statewide roll has no Shelby part.

### Inferences

- "Not found" for the 36 means the repo's notes mention no such field. It does not mean the county lacks one.

### Gaps

- Colorado, Montana and Oregon numbers may hold the section. Not measured.

## 3. Where ties exist, does the parcel number hold the lot?

### Takeaway

Reliably only in DeSoto MS, which prints the parcel number anyway. Partly in Jefferson WV. Not in the rest of West Virginia or in North Carolina, so do not build on that check there.

### Cited Findings

Test [M]: documents tied to one parcel that print one lot. The best fixed position is picked on half and scored on the other half; the control is a shuffled parcel of the same county (`lotpos.json`).

| County | Tied documents with text | One lot | Scored | Agree | By chance |
|---|---|---|---|---|---|
| DeSoto MS | 188 | 162 | 81 | 97.5% | 6.2% |
| Gadsden FL | 1,899 | 608 | 304 | 78.9% | 4.9% |
| Brevard FL | 203 | 173 | 87 | 55.2% | 1.1% |
| Jefferson WV | 323 | 225 | 113 | 54.0% | 0.9% |
| Newton GA (tied here by deed book and page) | 19,999 tied | 13,529 | 6,765 | 35.0% | 0.5% |
| Wirt WV | 1,258 | 101 | 51 | 29.4% | 2.0% |
| Tucker WV | 77 | 40 | 20 | 20.0% | 0% |
| Preston WV | 230 | 73 | 37 | 16.2% | 0% |
| Wood WV | 271 | 113 | 57 | 12.3% | 0% |
| Randolph WV | 139 | 25 | 13 | 7.7% | 0% |
| Fayette WV | 201 | 60 | 30 | 6.7% | 0% |
| Cabell WV | 14,508 | 6,347 | 3,174 | 3.1% | 4.0% |
| Wayne WV | 210 | 64 | 32 | 3.1% | 3.1% |
| Ohio WV | 172 | 74 | 37 | 2.7% | 0% |
| Forsyth NC | 412 | 265 | 133 | 0.8% | 0.8% |
| Duval FL | 227 | 178 | 89 | 0% | 4.5% |
| Mineral, Greenbrier, Logan, Boone, Pocahontas, Nicholas, Lewis, Mingo WV | 85 to 242 each | 12 to 47 | 6 to 24 | 0% | 0 to 8.3% |
| Brooke, Grant, Summers WV; Surry NC | 68 to 120 | 42, 12, 9; 16 | - | no position ever matched | - |
| Doddridge, Hancock, Lincoln, Pendleton, Pleasants, Ritchie, Roane, Taylor, Tyler WV; Santa Rosa, Wakulla FL | 8 to 134 | 0 to 8 | - | too few pairs | - |
| Dutchess NY, Chester PA | 322, 177 | 0 | - | print no lot | - |

- [M] Avery, Columbus, McDowell and Transylvania NC are in [`config/deed_links.yaml`](../../config/deed_links.yaml) but have no link table stored.

### Inferences

- Elsewhere, let a tied deed lend its parcel to documents printing the same lot (section 5).

### Gaps

- Most West Virginia counties rest on 14 sampled files, so small rows are weak.

## 4. Where nothing is tied, what comes first?

### Takeaway

The printed parcel number where there is one. Next, the roll's legal text, read again. Buyer name alone is not safe.

### Cited Findings

- [M] Spokane WA: the printed number ties 92.6% of deeds and 95.6% of mortgages. A buyer matching the owner of exactly one parcel is right on only 57.2% of 208 deeds and 62.8% of 258 mortgages (2016-17 documents, 2026 owners).
- [M] Canadian OK: names plus the lot work. In 295 name matches, block and lot in the parcel number equal the printed ones 88.8% of the time. Learned from 31 days, the rule ties 30.5% of mortgages on 31 other days and picks the buyer's own parcel on 85.2% of 115 deeds. With all 62 days it ties 53.8%.
- [M] Lubbock TX: names are not enough. 1,046 matches cover 719 lots, and only 10 lots have two on different days (8 agree). `LEGAL_DESC` is the better first step.
- [Q] Last-sale lists already stored: Nebraska (824,607 of 1,154,898 parcels dated), Colorado (1,414,187 of 2,599,954), North Carolina (2,275,179, with deed book and page) ([config/deeds](../../config/deeds)).
- [M] Nebraska index deeds carry no price (0 of 802 sampled); 87 of 194 Colorado deeds do.

### Inferences

- For Nebraska, sale date plus lot could seed ties. It cannot be checked by name on the statewide roll, which has no owners.

### Gaps

- Lucas OH, the Nebraska and Colorado sale-date step, and Fayette KY by address: not tested.

## 5. Prototype: what share ties by an exact rule, and is it right?

### Takeaway

Printed numbers tie 89 to 100% of mortgages in 15 of 16 counties tried. Same-lot spreading ties 47.7% of Newton GA mortgages, with a 97.8% name check against 0.9% by chance.

### Cited Findings

"Tied" means at least one printed number is exactly on the stored roll.

| Printed number against the stored roll [M] | Deeds | Mortgages | Releases | Sample (deeds / mortgages) |
|---|---|---|---|---|
| Thurston WA | 99.0% | 99.1% | 0.5% | 197 / 222 |
| Box Elder UT | 100% | 100% | - | 27 / 31 |
| Whatcom WA | 93.9% | 100% | 68.8% | 49 / 60 |
| Cowlitz WA | 92.3% | 100% | 66.7% | 26 / 28 |
| Jefferson WA | 78.1% | 100% | - | 32 / 29 |
| Chester PA | 78.3% | 97.5% | 96.3% | 429 / 718 |
| Island WA | 97.9% | 96.2% | 3.9% | 95 / 130 |
| Spokane WA | 92.6% | 95.6% | 1.4% | 954 / 1,159 |
| Lewis WA | 95.3% | 95.3% | 58.1% | 43 / 43 |
| Iron UT | 100% | 95.2% | - | 46 / 21 |
| Summit UT | 92.3% | 94.6% | - | 52 / 37 |
| Butler PA (add four zeros) | 86.0% | 92.2% | 68.5% | 100 / 141 |
| Tooele UT | 100% | 90.9% | - | 11 / 22 |
| Burlington NJ | 97.2% | 90.7% | 19.9% | 3,277 / 4,357 |
| Walla Walla WA | 90.9% | 89.5% | 4.5% | 22 / 19 |
| Mendocino CA | 58.0% | 0% | 0% | 119 / 60 |

- [M] Right parcel? In DeSoto MS the printed number equals the parcel tied by book and page on 158 of 158 deeds (0 by chance). In Cabell WV it does on 73.9% of 13,615 with a rough reader.
- [M] Newton GA, same lot: 47.7% of mortgages, 62.6% of deeds, only 1.7% of releases. The borrower is the tied deed's buyer on 97.8% of 10,446 mortgages within a year (0.9% by chance). [Q] PR 339's same-day rule reaches 22.6% there.
- [M] Cabell WV, same lot: only 7.1% of mortgages. Two documents of different days with the same lot print the same number 88.2% of the time (n=1,656, 0% by chance).
- [Q] PR 339 leaves Chester mortgages at 25.6% and DeSoto at 20.4%. The printed number ties 97.5% in Chester and is printed on 87% in DeSoto [M].

### Inferences

- [E] In nine finished counties (Burlington, Chester, Butler, Cowlitz, Whatcom, DeSoto, Newton, Canadian, Cabell) these shares would tie about 517,000 of 634,000 deeds and 671,000 of 792,000 mortgages: document count, times class share in the sample, times share tied. About 94,000 deed links are already stored in three of them (DeSoto, Chester, Cabell).
- Ten of the 16 reach the owner's 95% mortgage line in the sample. Eight samples have under 50 mortgages.

### Gaps

- All shares come from sampled days, not whole counties.

## 6. Free answer keys: indexes that print a number and a legal description

### Takeaway

26 counties: 12 print both in one text, and 15 have their own parcel table plus legal text (Trumbull OH is in both).

### Cited Findings

| Prints number and lot together [M] | Lot sits in the number | By chance | Scored |
|---|---|---|---|
| DeSoto MS | 99.6% | 0% | 241 |
| Thurston WA | 84.5% | 1.8% | 110 |
| Muskegon MI | 81.2% | 6.2% | 16 |
| Walla Walla WA | 77.8% | 0% | 9 |
| Spokane WA | 69.2% | 4.7% | 786 |
| Island WA | 67.1% | 2.9% | 70 |
| Jefferson WA | 66.7% | 5.6% | 18 |
| Lewis WA | 48.7% | 2.6% | 39 |
| Butler PA | 38.8% | 0% | 49 |
| Cabell WV | 2.9% | 2.8% | 6,097 |
| Whatcom WA, Trumbull OH | 0% | 0% | 51, 9 |
| Own parcel table, text on 86 to 100% of deeds and mortgages: New Castle, Sussex DE; Indian River, Okeechobee FL; Delaware, Hamilton, Trumbull OH; Cumberland RI; Horry, Pickens SC; Sanpete, Sevier, Utah UT; Douglas, Pend Oreille WA | New Castle 0%, others not scored | 1.7% | 116 |

- [M] Others print the number but were not scored: Cowlitz WA, Missoula MT, Chester PA, Box Elder, Iron, Summit, Tooele, Kane UT, Mendocino CA, Esmeralda NV. New Jersey's block and lot are the parcel number.

### Inferences

- Run any lot reader blind on these, then compare with the printed number.

### Gaps

- The other 13 own-table counties were not scored for lot position.

## 7. Format families, and what existing work covers

### Takeaway

One engine with about five readers and a small settings file per county looks right. Existing work ties deeds by book and page and reads lots in six Florida counties. I found nothing that reads a parcel number printed inside a longer legal text.

### Cited Findings

- [M] Families, from masked samples: printed number (~25 counties); street address (Shelby TN 76%, Fayette KY 88% of deeds and mortgages); lot, block and subdivision (~110); section only or Texas survey; town name only.
- [M] 42 Nebraska counties share one grammar.
- [M] Loaders can read a parcel number that stands alone on its line (`parcel_pattern`), but only Indian River, Okeechobee FL and Sussex DE set it. Sevier UT prints a number on 22 of 22 sampled deeds and mortgages and has 89 links for 51,491 documents.

| Existing work [Q] | What it does | Result |
|---|---|---|
| `config/deed_links.yaml`, on main | Deed book and page, 43 recorders | Buyer equals owner on 89 to 100%, 0.2 to 7% by chance |
| PR 339, open | Same-day deed rule, 12 more counties | Mortgages tied: WV 20.3%, nine FL counties 34.8 to 48.8%, Hamilton OH 31.7%, Erie NY 28.5% |
| PR 355, open | A "possible mortgage" answer, not a tie | Philadelphia: 99.8% of hidden mortgages caught |
| PR 358, open | Lot reading, six Florida counties | Ties only Hernando: 63.5% of mortgages, 99.5% right |

### Inferences

- Reading by hand is needed for subdivision spellings, cut-off text (West Virginia, small Ohio) and number padding (Butler adds four zeros, Muskegon's roll adds two digits).

### Gaps

- Family counts were made by eye from about 228 sampled indexes.

## 8. Unit of work, time and risks

### Takeaway

One county per agent, one settings file per county. Start with the 14 builds that print a number or tie by lot. All 129 cannot be read tonight at the speeds seen.

### Cited Findings

- [M] The 129 builds have at most about 316,000 files per table: 80 builds hold 41 to 522 each, 49 hold about 3,650 or more.
- [M] Speed seen tonight: 3 files a second ([search notes](search_reach.md)) to 9 (mine, at best).
- [E] One table of all 129 takes 10 to 29 hours; the first 14 (about 34,600 files) take 1.1 to 3.2 hours. Files divided by those speeds, an upper bound.

### Inferences

- Pull each county once to shared disk, then let agents work offline.
- Put the number reader in the loaders too, so unfinished counties (Spokane, Thurston, Island, Lewis, Box Elder, Tooele, Summit) tie as they load.

What can go wrong:

- **Paid loans look open.** Releases rarely print text (Newton 4.2% print a lot, Spokane 1.4% tie), so they must be tied through the mortgage they cite. Without that, equity is understated.
- **A zero can be a reader bug.** Cabell mortgages showed 0% three times until I fixed the reader.
- **Tied deeds cannot check each other.** The roll names only the last deed per parcel. Check with printed numbers or with borrower equals buyer.
- Splits, multi-parcel deeds, part lots, condos, repeated subdivision names.
- Links change what search shows: loading them needs the owner's yes.

### Gaps

- No whole county was run end to end, so agent time per county is not measured.
- My downloads reached or passed the 600 MB cap: at most 761 MB (the shared log does not name agents). I stopped at 23:49 UTC and then used only files on disk.

## Appendix: every sampled index

Text columns: share of sampled documents with legal text. "Evidence": share of deeds and mortgages showing a parcel number, lot, section, survey or street address (20% or more, approximate pattern match). "-": under five documents, or nothing found.

| County | Documents | Deeds + mortgages text % | Releases text % | Judgments, liens text % | Link table | Evidence % | Roll stored | Sample |
|---|---|---|---|---|---|---|---|---|
| al.dekalb | 102,396 | 0 | 0 | 0 | yes | - | county: owners, deed ref | 172 |
| al.shelby | 10,580 | 0 | 0 | 0 | no | - | none stored | 569 |
| az.cochise | 289,951 | 0 | 0 | 0 | no | - | county: owners | 1,258 |
| az.gila | 13,011 | 0 | 0 | 0 | no | - | county: owners | 532 |
| az.graham | 72,434 | 0 | 0 | - | no | - | county: owners | 1,272 |
| az.greenlee | 11,336 | 0 | - | - | no | - | county: owners | 605 |
| ca.calaveras | 148,357 | 0 | 0 | 0 | no | - | none stored | 3,324 |
| ca.del_norte | 9,409 | 0 | 0 | 0 | no | - | county: no owners | 417 |
| ca.imperial | 2,717 | 0 | 0 | 0 | no | - | none stored | 557 |
| ca.lake | 11,370 | 0 | 0 | 0 | no | - | county: no owners | 498 |
| ca.lassen | 47,698 | 0 | 0 | - | no | - | none stored | 149 |
| ca.mendocino | 107,043 | 63 | 0 | 0 | no | - | county: no owners | 472 |
| ca.modoc | 20,212 | 0 | 0 | - | no | - | none stored | 338 |
| ca.nevada | 1,464,973 | 0 | 0 | 0 | yes | - | county: no owners | 1,280 |
| ca.orange | 3,039,663 | 0 | 0 | 0 | no | - | county: no owners | 24,626 |
| ca.san_benito | 7,909 | 0 | 0 | 0 | no | - | none stored | 373 |
| ca.san_mateo | 870,969 | 0 | 0 | 0 | no | - | county: no owners | 2,741 |
| ca.siskiyou | 85,369 | 0 | 0 | 0 | no | - | county: no owners | 228 |
| ca.stanislaus | 645,607 | 0 | 0 | 0 | no | - | none stored | 648 |
| ca.trinity | 9,357 | 0 | 0 | - | no | - | county: no owners | 349 |
| co.broomfield | 40,907 | 0 | 0 | 0 | no | - | state: owners | 253 |
| co.costilla | 12,803 | 0 | 0 | - | no | - | county: owners | 317 |
| co.eagle | 1,304,269 | 96 | 13 | 11 | no | lot 92 | state: owners | 979 |
| co.garfield | 133,158 | 100 | 14 | 0 | no | lot 55 section 21 | county: owners | 89 |
| co.grand | 107,857 | 100 | 17 | - | no | lot 34 | state: owners | 63 |
| co.montrose | 12,697 | 0 | 0 | 0 | no | - | county: owners | 281 |
| co.morgan | 10,727 | 0 | 0 | - | no | - | state: owners | 218 |
| co.ouray | 8,569 | 0 | 0 | - | no | - | state: owners | 75 |
| co.rio_grande | 9,660 | 0 | 0 | - | no | - | state: owners | 75 |
| co.san_miguel | 13,448 | 0 | - | - | no | - | state: owners | 818 |
| de.newcastle | 665,739 | 100 | 95 | 0 | yes | lot 75 | county: owners | 2,881 |
| de.sussex | 541,699 | 95 | 100 | - | yes | - | county: owners, deed ref | 177 |
| fl.brevard | 2,161,765 | 100 | 37 | 47 | yes | lot 79 section 99 | state: owners, deed ref | 6,893 |
| fl.citrus | 711,134 | 100 | 18 | 84 | no | lot 89 | state: owners, deed ref | 3,137 |
| fl.duval | 10,516,072 | 89 | 60 | 14 | yes | lot 70 | state: owners, deed ref | 11,146 |
| fl.gadsden | 83,658 | 100 | 100 | 100 | yes | lot 50 section 46 | state: owners, deed ref | 6,358 |
| fl.highlands | 414,895 | 100 | 100 | 100 | no | lot 87 section 26 | state: owners, deed ref | 1,822 |
| fl.indian_river | 683,192 | 99 | 20 | 91 | yes | lot 71 | state: owners, deed ref | 622 |
| fl.martin | 1,846 | 100 | 100 | 100 | no | lot 75 | state: owners, deed ref | 468 |
| fl.okaloosa | 122,428 | 0 | 0 | 0 | no | - | state: owners, deed ref | 976 |
| fl.okeechobee | 123,408 | 100 | - | 91 | yes | lot 100 section 38 | state: owners, deed ref | 37 |
| fl.osceola | 465,583 | 81 | 48 | 17 | no | - | state: owners, deed ref | 1,761 |
| fl.santa_rosa | 2,199,622 | 100 | 55 | 53 | yes | section 33 | state: owners, deed ref | 2,985 |
| fl.volusia | 1,083,025 | 100 | 100 | 99 | no | lot 69 | state: owners, deed ref | 13,229 |
| fl.wakulla | 101,553 | 69 | 9 | 100 | yes | lot 50 | state: owners, deed ref | 50 |
| fl.walton | 452,880 | 100 | 78 | 100 | no | lot 71 | state: owners, deed ref | 712 |
| ga.dougherty | 171,847 | 100 | 80 | 100 | no | lot 85 address 33 | county: owners | 169,337 |
| ga.muscogee | 334,293 | 98 | 9 | 50 | no | lot 95 section 41 | none stored | 446 |
| ga.newton | 247,521 | 100 | 77 | 100 | no | lot 79 address 35 | county: owners, deed ref | 242,333 |
| ia.cerro_gordo | 11,739 | 0 | 0 | - | no | - | county: owners | 155 |
| ia.hamilton | 10,935 | 0 | 0 | 0 | no | - | none stored | 130 |
| id.payette | 23,314 | 100 | 7 | - | no | lot 86 section 23 | state: owners | 181 |
| id.washington | 35,505 | 100 | 100 | - | no | section 22 | state: owners | 24 |
| ks.reno | 20,481 | 0 | 0 | 0 | no | - | county: owners | 171 |
| ky.fayette | 546,522 | 100 | 87 | 69 | no | lot 87 address 88 | county: no owners | 601 |
| ky.henderson | 73,878 | 97 | 5 | - | no | lot 69 | none stored | 60 |
| mi.muskegon | 2,716 | 100 | 9 | 0 | no | number 81 lot 48 section 90 | county: owners | 489 |
| mn.mille_lacs | 5,282 | 0 | 0 | - | no | - | county: owners | 156 |
| ms.copiah | 38,468 | 100 | - | - | no | section 100 | state: owners, deed ref | 13 |
| ms.desoto | 347,508 | 100 | 33 | - | yes | number 88 lot 88 section 100 | state: owners, deed ref | 170 |
| ms.lowndes | 96,797 | 100 | 100 | - | no | lot 45 section 68 | state: owners, deed ref | 74 |
| ms.madison | 257,747 | 100 | 100 | 80 | no | lot 75 section 25 | state: owners, deed ref | 150 |
| ms.marion | 41,720 | 100 | - | - | no | lot 23 section 77 | state: owners, deed ref | 21 |
| mt.gallatin | 1,845 | 100 | 98 | - | no | lot 84 | state: owners | 445 |
| mt.glacier | 11,617 | 100 | 100 | - | no | section 20 | state: owners | 69 |
| mt.golden_valley | 4,028 | - | - | - | no | section 100 | state: owners | 95 |
| mt.lake | 10,588 | 0 | 0 | - | no | - | state: owners | 164 |
| mt.lewis_and_clark | 110,162 | 100 | 100 | - | no | lot 77 section 41 | state: owners | 476 |
| mt.liberty | 3,096 | 100 | - | - | no | lot 47 section 100 | state: owners | 34 |
| mt.lincoln | 14,769 | 100 | 100 | - | no | section 33 | state: owners | 201 |
| mt.mineral | 6,514 | 100 | - | - | no | lot 27 section 64 | state: owners | 304 |
| mt.missoula | 226,586 | 100 | 100 | - | no | number 65 lot 75 | state: owners | 207 |
| mt.valley | 53 | - | - | - | no | section 67 | state: owners | 19 |
| nc.avery | 62,688 | 65 | 3 | - | no | lot 41 | state: owners, deed ref | 62 |
| nc.columbus | 63,063 | 95 | 0 | - | no | - | state: owners, deed ref | 44 |
| nc.forsyth | 520,471 | 100 | 43 | - | yes | lot 66 section 22 | state: owners, deed ref | 1,735 |
| nc.johnston | 105,584 | 100 | 27 | - | no | lot 82 section 53 | state: owners, deed ref | 536 |
| nc.mcdowell | 66,482 | 94 | 29 | - | no | lot 31 address 38 | state: owners, deed ref | 36 |
| nc.orange | 187,563 | 100 | 100 | - | no | lot 77 | state: owners, deed ref | 139 |
| nc.robeson | 113,667 | 100 | 3 | - | no | lot 37 | state: owners, deed ref | 676 |
| nc.surry | 97,663 | 100 | 100 | - | yes | lot 33 | state: owners, deed ref | 41 |
| nc.transylvania | 71,588 | 100 | 100 | - | no | lot 39 | state: owners, deed ref | 46 |
| nc.yancey | 34,114 | 100 | - | - | no | lot 33 | state: owners, deed ref | 13 |
| ne.adams | 44,335 | 100 | 91 | - | no | lot 93 | county: owners | 148 |
| ne.antelope | 15,377 | 100 | 100 | - | no | lot 38 section 69 | state: no owners | 66 |
| ne.banner | 2,990 | - | - | - | no | - | county: owners | 5 |
| ne.boone | 12,185 | 100 | 100 | - | no | lot 28 section 84 | state: no owners | 48 |
| ne.box_butte | 16,769 | 100 | 100 | - | no | lot 62 section 33 | state: no owners | 50 |
| ne.boyd | 4,557 | 100 | - | - | no | - | county: owners | 16 |
| ne.brown | 7,110 | 100 | 100 | - | no | - | county: owners | 40 |
| ne.burt | 14,532 | 100 | 100 | - | no | lot 71 section 29 | state: no owners | 57 |
| ne.butler | 18,201 | 100 | 100 | - | no | lot 27 section 82 | state: no owners | 69 |
| ne.cass | 57,240 | 100 | 96 | - | no | lot 84 section 30 | county: owners, deed ref | 210 |
| ne.cedar | 17,602 | 100 | 100 | - | no | lot 50 section 50 | state: no owners | 54 |
| ne.clay | 12,969 | 100 | - | - | no | lot 58 section 37 | county: owners | 31 |
| ne.colfax | 14,864 | 100 | 100 | - | no | lot 57 section 35 | county: owners | 52 |
| ne.cuming | 17,711 | 100 | 100 | - | no | lot 41 section 71 | county: owners | 90 |
| ne.dakota | 23,670 | 100 | 94 | - | no | lot 86 section 26 | state: no owners | 126 |
| ne.dawes | 13,557 | 100 | 100 | - | no | lot 33 section 80 | state: no owners | 46 |
| ne.dawson | 36,293 | 100 | 97 | 0 | no | lot 85 section 23 | county: owners | 132 |
| ne.fillmore | 14,534 | 100 | - | - | no | lot 47 section 47 | state: no owners | 35 |
| ne.frontier | 6,789 | 100 | 80 | - | no | - | state: no owners | 25 |
| ne.gage | 37,583 | 100 | 100 | - | no | lot 54 section 49 | state: no owners | 143 |
| ne.garden | 4,804 | 100 | - | - | no | - | state: no owners | 11 |
| ne.garfield | 4,336 | - | - | - | no | - | state: no owners | 9 |
| ne.gosper | 6,210 | 100 | - | - | no | - | county: owners | 25 |
| ne.greeley | 5,424 | - | - | - | no | - | county: owners | 12 |
| ne.hall | 83,604 | 100 | 98 | - | no | lot 93 | county: owners | 1,286 |
| ne.hamilton | 21,626 | 100 | 100 | - | no | lot 52 section 48 | state: no owners | 55 |
| ne.harlan | 9,084 | 100 | - | - | no | - | state: no owners | 39 |
| ne.hitchcock | 7,963 | 100 | 100 | - | no | - | state: no owners | 23 |
| ne.howard | 14,201 | 100 | 100 | - | no | lot 74 section 26 | state: no owners | 46 |
| ne.jefferson | 14,212 | 100 | 83 | - | no | lot 77 section 41 | county: owners | 37 |
| ne.johnson | 8,783 | 100 | - | - | no | lot 80 section 20 | state: no owners | 28 |
| ne.kearney | 12,808 | 100 | 100 | - | no | lot 58 section 54 | county: owners | 39 |
| ne.keith | 19,951 | 100 | 100 | 40 | no | lot 75 section 40 | county: owners | 47 |
| ne.knox | 17,579 | 100 | 100 | - | no | lot 43 section 50 | state: no owners | 62 |
| ne.lancaster | 357,656 | 96 | 100 | - | no | lot 93 section 37 | county: owners | 1,015 |
| ne.madison | 54,279 | 100 | 98 | - | no | lot 72 section 29 | state: no owners | 192 |
| ne.merrick | 17,610 | 100 | 100 | - | no | lot 71 section 58 | county: owners | 78 |
| ne.nance | 7,930 | 100 | 100 | - | no | - | state: no owners | 32 |
| ne.nemaha | 13,202 | 100 | 100 | 100 | no | lot 62 section 50 | state: no owners | 85 |
| nh.merrimack | 236,081 | 100 | 16 | 100 | no | lot 33 address 26 | state: no owners | 265 |
| nj.burlington | 786,274 | 100 | 99 | 74 | no | lot 96 | state: no owners, deed ref | 20,897 |
| nj.hudson | 3,298,962 | 6 | 17 | 37 | no | - | state: no owners, deed ref | 4,786 |
| nj.monmouth | 57,457 | 100 | 100 | 100 | no | lot 95 | county: owners | 5,046 |
| nj.salem | 83,487 | 0 | 0 | 0 | no | - | state: no owners, deed ref | 49 |
| nm.grant | 52,600 | 0 | 0 | - | no | - | county: owners | 1,639 |
| nm.hidalgo | 11,967 | 80 | - | - | no | lot 40 section 20 address 20 | none stored | 838 |
| nm.rio_arriba | 63,966 | 94 | 44 | 83 | no | section 65 | county: owners | 46 |
| nv.churchill | 62,669 | 100 | 11 | - | no | number 26 lot 41 section 33 | county: owners ? | 1,313 |
| nv.elko | 151,305 | 0 | 0 | - | no | - | county: owners ? | 78 |
| nv.esmeralda | 54,433 | - | - | - | no | number 100 | none stored | 78 |
| nv.humboldt | 67,143 | 99 | 10 | 9 | no | lot 53 section 57 | county: owners ? | 20,779 |
| nv.lyon | 194,211 | 0 | 0 | - | no | - | county: owners, deed ref | 126 |
| ny.dutchess (clerk) | 475,849 | 100 | 100 | 0 | yes | - | state: owners, deed ref | 4,280 |
| ny.erie (clerk) | 1,322,773 | 0 | 0 | 0 | no | - | state: owners, deed ref | 2,442 |
| ny.orleans | 10,189 | 0 | 0 | 0 | no | - | state: owners, deed ref | 137 |
| ny.westchester (clerk) | 779,968 | 100 | 31 | 0 | no | - | state: owners, deed ref | 922 |
| oh.crawford | 57,891 | 100 | 100 | - | no | lot 82 section 20 | state: owners | 207 |
| oh.delaware | 378,484 | 100 | 88 | 100 | yes | lot 97 section 53 | county: owners | 131 |
| oh.gallia | 38,243 | 100 | 92 | - | no | section 65 | county: owners | 181 |
| oh.hamilton | 6,656,620 | 86 | 81 | 4 | yes | - | county: owners | 6,114 |
| oh.knox | 103,931 | 100 | 3 | - | no | - | county: owners, deed ref | 357 |
| oh.lucas | 530,734 | 98 | 1 | 17 | no | - | county: owners | 3,491 |
| oh.meigs | 29,074 | 100 | 100 | - | no | section 63 | county: owners, deed ref | 86 |
| oh.noble | 30,077 | 100 | 100 | - | no | - | county: owners | 2,269 |
| oh.trumbull | 245,208 | 100 | 14 | - | yes | lot 46 section 44 | county: owners | 99 |
| oh.union | 117,754 | 100 | 15 | - | no | section 27 | county: owners | 78 |
| ok.canadian | 413,983 | 100 | 100 | 100 | no | lot 87 section 39 | county: owners | 464 |
| ok.oklahoma | 100,623 | 0 | 0 | 0 | no | - | county: owners | 2,089 |
| or.benton | 114,480 | - | - | - | no | lot 50 | county: owners ? | 71 |
| or.clatsop | 83,553 | 98 | 10 | - | no | lot 59 | none stored | 346 |
| or.harney | 15,098 | - | - | - | no | - | county: owners ? | 6 |
| or.klamath | 123,410 | 99 | 11 | 92 | no | lot 76 | county: owners | 1,170 |
| or.lincoln | 106,635 | 0 | 0 | - | no | - | none stored | 88 |
| or.malheur | 44,102 | 100 | - | - | no | lot 80 section 60 | none stored | 28 |
| or.polk | 136,872 | 98 | 0 | - | no | lot 65 section 23 | county: owners ? | 84 |
| or.tillamook | 69,922 | 100 | - | - | no | lot 52 | none stored | 47 |
| or.umatilla | 103,904 | 35 | - | - | no | lot 33 | county: owners | 87 |
| or.wasco | 42,610 | 100 | - | - | no | number 28 lot 44 section 44 | county: owners ? | 41 |
| or.wheeler | 2,975 | 92 | - | - | no | lot 31 section 54 | county: owners ? | 19 |
| or.yamhill | 171,189 | 100 | 0 | - | no | lot 72 section 26 | county: owners | 100 |
| pa.beaver | 61,585 | 0 | 0 | - | no | - | county: owners, deed ref | 340 |
| pa.butler | 259,881 | 100 | 99 | - | no | number 97 lot 52 survey 22 address 73 | county: owners | 413 |
| pa.cambria | 10,115 | 0 | 0 | - | no | - | county: owners ? | 272 |
| pa.chester | 638,177 | 100 | 100 | - | yes | section 77 | county: owners, deed ref | 2,303 |
| pa.dauphin | 341,319 | 0 | 0 | - | yes | - | county: owners | 119 |
| pa.lackawanna | 9,888 | 0 | 0 | - | no | - | none stored | 290 |
| pa.lancaster | 9,042 | 0 | 0 | - | no | - | county: owners, deed ref | 903 |
| ri.cumberland | 51,095 | 90 | - | - | yes | address 90 | state: no owners | 12 |
| sc.greenwood | 103,648 | 100 | 100 | - | no | lot 80 | county: owners, deed ref | 102 |
| sc.horry | 5,150,796 | 100 | 17 | 0 | yes | - | county: owners, deed ref | 8,818 |
| sc.pickens | 199,736 | 100 | 100 | 100 | yes | lot 58 | county: owners | 405 |
| tn.shelby | 1,287,213 | 98 | 31 | 36 | no | address 75 | state: no owners | 1,903 |
| tx.aransas | 12,693 | 100 | 94 | - | no | lot 84 | state: owners | 149 |
| tx.burnet | 10,885 | 99 | 41 | 8 | no | lot 80 | state: owners | 339 |
| tx.calhoun | 12,201 | 100 | 100 | - | no | lot 69 address 31 | state: owners | 147 |
| tx.camp | 28,519 | 0 | - | - | no | - | state: owners | 31 |
| tx.carson | 5,462 | 100 | 100 | - | no | lot 50 section 29 survey 50 | state: owners | 64 |
| tx.colorado | 1,023 | 100 | 75 | - | no | lot 43 survey 43 | state: owners | 186 |
| tx.comanche | 32,013 | 0 | - | - | no | - | state: owners | 19 |
| tx.coryell | 104,936 | 0 | 0 | 0 | no | - | state: owners | 336 |
| tx.dallam | 4,857 | 100 | 100 | - | no | - | state: owners | 52 |
| tx.delta | 1,795 | 100 | 90 | - | no | lot 33 survey 33 | state: owners | 71 |
| tx.donley | 52,886 | 40 | - | - | no | lot 40 | state: owners | 14 |
| tx.falls | 30,026 | - | - | - | no | - | state: owners | 9 |
| tx.fayette | 86,704 | 100 | 100 | - | no | lot 33 survey 63 | state: owners | 118 |
| tx.hardeman | 10,182 | - | - | - | no | - | state: owners | 8 |
| tx.lampasas | 16,741 | 0 | 0 | - | no | - | state: owners | 37 |
| tx.llano | 82,329 | 0 | - | - | no | - | state: owners | 26 |
| tx.lubbock | 552,506 | 100 | 100 | 100 | no | lot 83 | state: owners | 4,674 |
| tx.mclennan | 133,333 | 100 | 95 | 28 | no | lot 71 survey 24 address 34 | county: owners, deed ref | 825 |
| tx.mitchell | 18,140 | 0 | - | - | no | - | state: owners | 213 |
| tx.potter | 1,025 | 100 | 69 | 0 | no | lot 95 | state: owners | 230 |
| tx.randall | 55,222 | 99 | 38 | 2 | no | lot 93 | state: owners | 396 |
| tx.somervell | 31,181 | 100 | 100 | - | no | lot 71 survey 27 | state: owners | 95 |
| tx.taylor | 26,201 | 100 | 100 | 100 | no | - | state: owners | 335 |
| tx.tom_green | 188,750 | 99 | 55 | 30 | no | lot 80 section 31 address 34 | state: owners | 510 |
| tx.washington | 83,108 | 0 | 0 | - | no | - | state: owners | 48 |
| tx.wichita | 66,646 | 100 | 71 | 37 | no | lot 82 section 25 | county: owners | 418 |
| tx.williamson | 38,685 | 100 | 100 | 100 | no | lot 76 section 27 | county: owners | 1,585 |
| tx.wood | 46,435 | 100 | 100 | - | no | lot 50 survey 53 | state: owners | 906 |
| ut.box_elder | 117,855 | 100 | - | - | no | - | state: no owners | 1,054 |
| ut.iron | 15,329 | 100 | - | - | no | survey 31 | county: owners | 311 |
| ut.kane | 42,789 | - | - | - | no | section 33 | state: no owners | 7 |
| ut.sanpete | 14,668 | 100 | 98 | - | yes | - | state: no owners | 182 |
| ut.sevier | 51,491 | 100 | 100 | - | yes | section 59 | county: owners | 72 |
| ut.summit | 36,885 | 100 | 83 | - | no | - | county: owners ? | 688 |
| ut.tooele | 104,510 | 100 | - | - | no | section 33 | county: owners ? | 1,503 |
| ut.utah | 676,095 | 100 | 100 | 71 | yes | lot 90 | county: owners | 3,624 |
| ut.washington | 537,423 | 94 | 97 | 100 | no | lot 89 | state: no owners | 671 |
| wa.benton | 117,607 | 0 | 0 | 100 | no | - | county: owners | 666 |
| wa.chelan | 1,261,201 | 79 | 48 | 25 | no | lot 57 | county: owners | 633 |
| wa.clallam | 94,239 | 0 | - | - | no | - | county: owners ? | 566 |
| wa.cowlitz | 226,521 | 100 | 72 | - | no | number 59 section 37 | county: owners ? | 163 |
| wa.douglas | 421,586 | 100 | 60 | - | yes | lot 75 section 25 | county: owners | 18 |
| wa.garfield | 3,378 | - | - | - | no | - | state: no owners | 54 |
| wa.grant | 20,528 | 0 | - | - | no | - | county: owners | 430 |
| wa.island | 84,689 | 100 | 4 | - | no | number 100 lot 84 section 36 | county: owners | 404 |
| wa.jefferson | 8,620 | 100 | - | - | no | number 100 lot 54 section 44 | county: owners ? | 162 |
| wa.kitsap | 100,065 | 30 | 2 | - | no | - | county: owners | 867 |
| wa.lewis | 101,980 | 100 | 59 | - | no | number 100 lot 53 section 58 | state: no owners | 363 |
| wa.pacific | 17,437 | 0 | 0 | - | no | - | state: no owners | 148 |
| wa.pend_oreille | 33,258 | - | - | - | yes | lot 100 | county: owners | 7 |
| wa.spokane | 105,843 | 100 | 6 | 20 | no | number 100 lot 77 | county: owners | 7,808 |
| wa.thurston | 96,093 | 100 | 4 | 0 | no | number 100 lot 87 | county: owners | 869 |
| wa.wahkiakum | 30,788 | 0 | 0 | 0 | yes | - | county: owners | 30,788 |
| wa.walla_walla | 4,477 | 100 | 4 | - | no | number 98 lot 63 section 100 | county: owners | 158 |
| wa.whatcom | 376,438 | 100 | 77 | 67 | no | number 100 | county: owners | 267 |
| wa.whitman | 3,955 | 0 | - | - | no | - | county: owners | 106 |
| wv.cabell | 181,826 | 100 | 100 | 100 | yes | number 54 lot 68 address 51 | state: owners, deed ref | 13,258 |
| wv.jefferson | 157,742 | 100 | 100 | 14 | yes | lot 83 | state: owners, deed ref | 231 |
| wv.marion | 178,843 | 100 | 100 | 100 | no | lot 45 address 22 | state: owners, deed ref | 967 |
| wv.marshall | 114,176 | 100 | 100 | 100 | no | lot 31 section 32 | state: owners, deed ref | 388 |
| wv.mason | 55,678 | 100 | 100 | - | no | lot 30 | state: owners, deed ref | 266 |
| wv.ohio | 109,903 | 100 | 100 | 100 | yes | lot 77 | state: owners, deed ref | 319 |
| wv.wirt | 15,331 | 100 | 100 | 100 | yes | - | state: owners, deed ref | 1,149 |
| wv.wood | 200,678 | 100 | 100 | 100 | yes | lot 66 | state: owners, deed ref | 2,207 |
