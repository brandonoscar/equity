# Large company judgments in the stored court files

Counted 29 December 2026, 01:30 to 02:05 UTC, from storage. This fills the gap the report names
("large company judgments beyond four counties"). Counts only; no name or case is listed here.

## How

- Every stored source with a judgment table: 75 sources. 15 more have "judgment" in the name but
  hold no judgment table (Chicago, Kane and DeKalb IL, New Orleans, Detroit and so on: code, tax and
  hearing files, and the list of federal registrations).
- 60 files spread evenly over each source, or all of them where there are 60 or fewer. A judgment
  counts when its stored amount is $30,000 or more (the buyer's floor, `config/buy_box.yaml`) and a
  debtor is a company.
- "Estimate" scales the sample to the stored total (York by its number of files: its judgments were
  never counted). Where the sample holds a few cases, it is rough:
  25 cases give about 20% either way, 3 cases say little more than "some".
- The files show no payments, so none of these is known to be open.

## Counties and files, by estimate

| File | Judgments stored | Read | With a company debtor | $30,000+ owed by a company | Estimate | Median amount |
|---|---:|---:|---:|---:|---:|---:|
| Federal civil case file (IDB) | 430,832 | all | 109,625 | 63,790 (63,790 cases) | 63,790 | $188,000 |
| Westchester NY | 101,244 | 2,727 | 1,172 | 154 (149 cases) | about 5,717 | $49,956 |
| Hamilton IN | 55,121 | all | 6,080 | 3,753 (3,610 cases) | 3,753 | $87,000 |
| California labor commissioner | 26,739 | 13,953 | 8,395 | 1,582 (1,582 cases) | about 3,032 | $58,215 |
| Cumberland PA | 70,647 | 1,466 | 489 | 62 (62 cases) | about 2,988 | $93,898 |
| York PA | not counted | 9,711 | 842 | 83 (57 cases) | about 2,516 | $116,044 |
| Montgomery PA | 34,350 | 3,582 | 753 | 208 (208 cases) | about 1,995 | $114,259 |
| Dauphin PA | 84,879 | 2,317 | 276 | 50 (25 cases) | about 1,832 | $253,137 |
| Lancaster PA | 60,285 | 1,817 | 222 | 40 (36 cases) | about 1,327 | $75,609 |
| Lackawanna PA | 25,538 | 579 | 76 | 30 (30 cases) | about 1,323 | $138,519 |
| Northampton PA | 52,716 | 27,557 | 3,908 | 412 (401 cases) | about 788 | $92,554 |
| Utah court documents | 26,473 | 2,608 | 118 | 74 (74 cases) | about 751 | $76,609 |
| Butler PA | 27,799 | 647 | 55 | 17 (15 cases) | about 730 | $173,110 |
| Washington PA | 43,386 | 5,352 | 904 | 83 (82 cases) | about 673 | $99,134 |
| Lycoming PA | 18,979 | 514 | 80 | 16 (15 cases) | about 591 | $73,325 |
| Washington OH | 25,264 | 843 | 205 | 17 (17 cases) | about 509 | $47,234 |
| Northampton PA, suits | 9,334 | 4,954 | 311 | 187 (170 cases) | about 352 | $143,088 |
| Centre PA | 7,973 | 225 | 54 | 9 (5 cases) | about 319 | $128,534 |
| Davidson TN | 1,969 | 495 | 108 | 75 (74 cases) | about 298 | $81,413 |
| Indiana PA | 15,065 | 506 | 38 | 10 (6 cases) | about 298 | $80,823 |
| Lebanon PA | 16,216 | 463 | 53 | 8 (5 cases) | about 280 | $114,371 |
| Auglaize OH | 12,697 | 767 | 163 | 11 (11 cases) | about 182 | $64,427 |
| Wayne PA | 7,706 | all | 929 | 162 (160 cases) | 162 | $91,014 |
| Montgomery TX | 14,360 | 377 | 29 | 3 (3 cases) | about 114 | $59,275 |
| Bradford PA | 6,765 | 194 | 11 | 3 (3 cases) | about 105 | $38,055 |
| Sandusky OH | 23,057 | 799 | 99 | 3 (3 cases) | about 87 | $33,710 |
| Crawford OH | 14,166 | 576 | 128 | 3 (3 cases) | about 74 | $81,619 |
| Greene PA | 7,428 | 250 | 20 | 1 (1 cases) | about 30 | $452,762 |
| Meigs OH | 6,000 | 219 | 54 | 1 (1 cases) | about 27 | $30,005 |
| Hancock OH | 19,960 | 810 | 262 | 1 (1 cases) | about 25 | $35,313 |

## Files that hold judgments but no amounts

They cannot be ranked by size: Harris TX district courts (25,647 judgments, 7,532 with a company
debtor), Tarrant, Dallas, Denton, Wise, Calhoun and Angelina TX county and district courts, Utah's
weekly list, Warren and Wayne OH liens, Columbiana OH liens, and Columbia, Oconee, Dougherty and
Richmond GA. Small-claims courts (Harris, Travis and Denton TX justice courts, the Ohio municipal
courts, Georgia's magistrate courts) hold almost no company judgment of that size.

## What it means for the county guides

| County | Can its judgments meet a parcel through recorded documents? |
|---|---|
| Dauphin PA, Butler PA | Yes. The recorder's index prints the parcel number; guides are written |
| Westchester NY | Partly. The index prints only the town, but a deed's number is the state roll's deed book and page: 4,580 of 7,514 sampled deeds tie. Added to `config/deed_links.yaml` |
| Lancaster PA, Lackawanna PA | Not yet. The stored index covers only December 2016 to early 2017 and prints no land text |
| Cumberland, York, Montgomery, Northampton, Washington and Lycoming PA, Hamilton IN | No recorder index is stored |
| Crawford OH | The index prints lots, no parcel number |

By size alone the next indexes worth loading are Hamilton IN, Cumberland PA, York PA and Montgomery PA.
