# The private search page

Type a name, a street address or a parcel number and see the property, the debts, the owners and
the linked names in one place, in a browser, on one machine. `src/equity/search_page.py` finds the
records, `src/equity/search_page_web.py` draws and serves them. Fixed rules over the search index
(`docs/search.md`): no model, no writes, nothing loaded from the internet.

```bash
uv run python -m equity.search_page_web --db data/wv.duckdb                # http://127.0.0.1:8765
uv run python -m equity.search_page_web --db data/wv.duckdb --read-dates   # once after each build
```

**It answers on this machine only** (127.0.0.1) and has no option to change that. Hosting, cost
and logins are the owner's decision. A request that names any other host is refused, so a web site
cannot read it through the browser. What was asked is not logged, and pages are not cached.

## The search file

It reads any search file. One file holds one state, or several (`--states AR LA AL`), made on this
machine from the stored source files, so no one needs the 34 GB index. Forty-five places are
built and checked; see below:

```bash
uv run python -m equity.search_index --db data/wv.duckdb build --remote --states WV --workers 8
uv run python -m equity.search_index --db data/wv.duckdb compact
```

Use the state's own code for the file name and `--states`. The county recorder indexes are kept as about 1,560 small files each, so a remote build opens some
54,000 of them. Copying the needed tables to a local lake first (45 minutes at 8 downloads at a
time, about 1.5 GB) and building from that took a few minutes. The shared index is not touched.

`--read-dates` asks the lake when each source was read (`fetch_log.retrieved_at`) and keeps the
days beside the search file (`wv.read.json`): the index does not hold them. Without it the page
says that it does not know.

## What each page shows

| Page | Shows |
|---|---|
| Results | properties with their value and owner; lists that print the address asked for; names, one line per set of name words (JR and SR share a line, and it says so), with the properties, debt papers (how many are paid off, how many do not print the side), mortgages and papers under it. The county is applied before a list is cut, and a cut list says how many there are |
| Property | value as printed (appraised or assessed, and the year), owners, papers and tax lists that print this parcel number, and apart from those, debts, mortgages and court judgments under an owner's name. Where a state and a county each have a roll, the address is one roll's and the value is the newest year's that prints one; where two lists disagree on that year, both values are shown. A number only a paper or a tax list prints has a page too, which says it is not on the roll. Sheriff's sales, code violations and utility charges that print a street address and no owner or parcel number are listed apart when the street line is the property's, in its county, with the same ZIP or town: a lead, and the page says so when several properties share the address |
| Name | properties, court judgments and cases (the judgments the name owes, those that do not say who owes, those it won, those another party owes, and cases with none held), debts, mortgages, payoffs, deeds and other papers by the side the name is on; linked names; addresses |
| What it covers | per county: properties, recorded papers and their dates, papers held with no name and no parcel number, tax lists, and the first and last day its sources were read |

## What it never says

- **Same name is not the same person.** A paper that does not print the parcel is listed apart,
  with the matcher's own grade (`equity.search.grade_pair`): A tied by the records, B check, C a
  lead only. Linked names are leads too.
- **Nothing found is not nothing there.** The page says which counties have no recorded papers in
  the file, how many papers can only be found by name, and how many properties are held without a
  street address.
- **None held means looked for.** A list that is cut says how many there are. An owner whose name is
  one word or marked is named as not looked up, and a page of one county says so.
- **A county whose papers number parcels another way** than its roll says so on every property, with
  how many: a mortgage there can be missing from the property's own list.
- **No debt is called open.** A payoff often does not say which paper it pays. "Paid off" is shown
  only where a recorded release cites the paper, or the record itself says satisfied.
- **Who owes a judgment** is the court's own list of debtors where the source prints one, else the
  party it files as the debtor. A court that files only a plaintiff and a defendant does not say
  who owes, so its judgment is listed apart and not counted against either. Satisfied or vacated is
  shown only where that is the last word in the court's record: a later revival undoes it.
- **A judgment stored twice** is one judgment, with every amount printed for it.
- **No court judgment found** says which counties' courts are held.
- **No total, equity or score** is worked out. Amounts and values are as printed.
- **A date after today** is printed and said to be still to come or a slip in the source. It never
  counts as how far a county's records go.
- Names on the private do-not-show list (`equity.suppression`) are withheld wherever they would show, joint records
  and care-of lines too, and
  restricted sources withhold their names. Where that list is not on the machine, the page says so.

- **Child-support and hospital / medical liens** in the county recorder indexes find nobody (owner,
  31 December 2026): kept in the file, left out of names, tallies and addresses, and listed on a
  property without their names. In West Virginia, 204 papers. They are told apart by the type the
  county prints (`recorder_platform.support_or_medical_lien`, and two types it misses).
- **Court cases about support, medical or hospital bills, children (juvenile, custody) and
  protective orders** are left out of names, tallies and addresses the same way: 68 in
  Pennsylvania. A malpractice claim is not a medical bill and stays. Every name's page says that
  these kinds are held and never shown by name.

It is for recovering debts the business holds or may buy: never for credit, insurance, employment
or housing decisions (FCRA).

## What each state's file holds, and what it cannot answer

**West Virginia** (1.6 GB, 31 December 2026)

- 1,384,413 of 1,503,369 properties have their street address, 915,430 with a house number. The
  rest are found by owner or parcel number.
- Of 2,341,557 recorded papers, 160,853 print a parcel number. The rest are found by name only, and
  162,130 are held with neither a name nor a parcel number, so no search finds them.
- 21 of the 55 counties have no recorded papers in the file, and no county has court cases,
  business registrations or bankruptcies there. 15,497 parcel numbers printed on the state's
  tax and land lists are not on its roll.

**Indiana** (3.6 GB, 1 January 2027)

- 3,790,012 of 3,819,915 properties, in all 92 counties, have their street address. The state has
  two rolls and nine counties have their own.
- No county's recorded papers are held, so no mortgage or recorded lien shows. 2,742,592 sales the
  state or a county lists stand in for deeds.
- Court judgments are held for one county of 92: Hamilton, 55,203 judgments, September 2005 to
  December 2026. Its dockets do not say which are paid.
- 19,132 listed papers have neither a name nor a parcel number. Some sales carry a date in the
  future (to 2091), shown as the state prints it.

**Pennsylvania** (6.3 GB, 1 January 2027)

- 4,891,994 properties in 53 of the 67 counties; 3,386,336 have their street address.
- Recorded papers are held for 7 counties: Philadelphia most of them, then Chester, Dauphin and
  Butler, and lists from legal journals for Carbon, Susquehanna and Wayne. 1,475,234 print no
  parcel number, and 41,970 listed papers have neither that nor a name.
- All 82,057 parcel numbers printed on Dauphin's papers are longer than the ones on its roll, so none
  of its papers shows on a property's own page. They are found by name, and each Dauphin property
  says so. In Philadelphia 862 of 495,975 are not on the roll.
- Court judgments are held for 16 counties (York 186,557, Dauphin 84,879, Cumberland 70,647, and
  others). Tax or code lists are held for all 67.
- The recorder indexes of Beaver, Cambria, Lackawanna and Lancaster had not finished loading, so
  they are not in the file.
- Allegheny County lists its values apart from its roll. 848 of those numbers are on no roll: the
  page gives the value and says that the owner is not known.
- Seven judgments carry impossible dates (to the year 5022), shown as printed and marked.

**Alaska, Hawaii, Kansas, Maine, North Dakota, South Dakota, Vermont and Wyoming**, one file
(1.9 GB, 1 January 2027)

- 4,249,363 properties in 174 of 312 counties; 1,889,888 of them have no street address.
- No county's recorded papers or court judgments are held. 157 counties have tax or code lists.
- 32,772 listed papers have neither a name nor a parcel number, and 33,475 sales and lines on lists
  give the state and no county, so no county's count has them. The page says both.

**Alabama, Arkansas, D.C., Idaho, Louisiana and Missouri**, one file (4.2 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Alabama | 29 of 67 | 2,181,657 | 1,308,544 | 1 |
| Arkansas | 75 of 75 | 2,320,148 | 1,971,959 | 0 |
| D.C. | 1 of 1 | 221,713 | 0 | 0 |
| Idaho | 18 of 44 | 531,190 | 234,444 | 1 |
| Louisiana | 20 of 64 | 1,420,514 | 1,133,937 | 1 |
| Missouri | 69 of 115 | 2,708,733 | 2,133,334 | 0 |

- No court judgments are held in any of the six.
- D.C.'s roll as read here has the owner's tax-billing address and not the property's own, so a
  D.C. property is found by owner or parcel number only.

**Michigan, New Hampshire, Rhode Island, Virginia and Wisconsin**, one file (5.2 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Michigan | 45 of 83 | 3,496,834 | 2,997,455 | 0 |
| New Hampshire | 10 of 10 | 777,372 | 759,484 | 1 (Merrimack) |
| Rhode Island | 5 of 5 | 470,717 | 162,083 | 1 (Providence) |
| Virginia | 83 of 133 | 2,781,320 | 2,109,629 | 0 |
| Wisconsin | 72 of 72 | 3,514,577 | 1,840,490 | 0 |

- No court cases are held in any of the five.
- 17,910 listed papers have neither a name nor a parcel number.
- The recorder index of Muskegon, Michigan had not finished loading, so it is not in the file.

**Oklahoma, Iowa and Kentucky**, one file (2.0 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Oklahoma | 10 of 77 | 1,063,933 | 953,282 | 1 (Canadian) |
| Iowa | 31 of 99 | 1,220,444 | 853,050 | 0 |
| Kentucky | 13 of 120 | 750,217 | 746,731 | 2 (Fayette and Henderson) |

- Court judgments are held for one county, Polk in Iowa: 261,888, January 2019 to
  December 2026, all from the sheriff's list of writs. 383 of its cases are listed under two court numbers, and the page shows both.
- The recorded papers of the three counties print no parcel number the page can use, so they are
  found by name only.
- The recorder indexes of Oklahoma County in Oklahoma (stopped for good) and of Cerro Gordo and
  Hamilton in Iowa had not finished loading, so they are not in the file.

**New Mexico, Montana and Delaware**, one file (1.6 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| New Mexico | 20 of 33 | 1,173,407 | 636,807 | 3 (Grant, Hidalgo and Rio Arriba) |
| Montana | 56 of 56 | 887,716 | 520,853 | 4 (Glacier, Golden Valley, Lewis and Clark, Missoula) |
| Delaware | 3 of 3 | 455,864 | 286,776 | 2 (New Castle and Sussex) |

- No court cases are held in any of the three.
- New Mexico's and Montana's papers print no parcel number the page can use, so they are found by
  name only. In Delaware half of them (600,089 of 1,207,437) print one. 10,696 of New Castle's
  118,334 numbers and 6,037 of Sussex's 108,461 are not on the roll, and the page says so.
- The recorder indexes of Gallatin, Lake, Liberty, Lincoln, Mineral and Valley in Montana had not
  finished loading, so they are not in the file.

**Mississippi** (0.9 GB, 1 January 2027)

- 2,004,767 properties in all 82 counties; all but 21 have their street address.
- Recorded papers are held for 5 counties: DeSoto (347,508), Madison (257,740), Lowndes, Marion and
  Copiah, December 2016 to December 2026. Only 35,394, all DeSoto's, print a parcel number; the rest
  are found by name only.
- No court cases are held.

**Arizona and Connecticut**, one file (3.6 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Arizona | 15 of 15 | 3,485,099 | 2,977,562 | 0 |
| Connecticut | 8 of 8 | 1,283,177 | 290,000 | 0 |

- No court judgments are held. 3,761,474 sales the states and counties list stand in for deeds, and
  610,972 lien filings at Connecticut's Secretary of the State are found by name.
- Only New Haven County's properties have a street address in Connecticut, and none of Cochise
  County's do in Arizona: see *Addresses the stored rolls lack*.
- 131,529 listed papers have neither a name nor a parcel number: 47,283 of them are Pima County's
  eviction cases, which print neither.
- The recorder indexes of Cochise, Gila, Graham and Greenlee had not finished loading, so they are
  not in the file.

**Minnesota** (1.8 GB, 1 January 2027)

- 3,036,501 properties in 75 of the 87 counties; 1,341,122 have their street address. The state's
  roll is read without one; the Twin Cities' and the counties' own have it.
- No recorded papers or court judgments are held. 2,844,671 listed sales stand in for deeds, and 25
  counties have tax or code lists.
- The recorder index of Mille Lacs had not finished loading, so it is not in the file.

**Maryland and Massachusetts**, one file (4.1 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Maryland | 24 of 24 | 3,746,744 | 1,652,602 | 0 |
| Massachusetts | 14 of 14 | 2,547,639 | 2,150,333 | 1 (Bristol) |

- No court judgments are held. 9,438,458 listed sales stand in for deeds.
- Bristol's 23,100 papers print no parcel number the page can use, so they are found by name only.
- Maryland's state roll has no street address here: see *Addresses the stored rolls lack*.
- 31,252 listed papers have neither a name nor a parcel number.

**Illinois** (7.1 GB, 1 January 2027)

- 4,953,772 properties in 71 of the 102 counties; 4,381,366 have their street address.
- Recorded papers are held for Cook County only: 857,803, January 2011 to March 2015, all with a
  parcel number. 31,853 of its 696,470 numbers are not on today's roll.
- No court judgments are held as court cases. 8,534,967 lines of other lists are, most of
  them Cook County's value appeals and Chicago's permits and violations, and 5,950,677 listed sales
  stand in for deeds.
- 1,320 listed papers have neither a name nor a parcel number.

**Tennessee and Georgia**, one file (3.7 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Tennessee | 91 of 95 | 2,869,688 | 2,863,185 | 1 (Shelby) |
| Georgia | 69 of 159 | 3,346,495 | 2,344,329 | 3 (Dougherty, Muscogee, Newton) |

- 2,040,873 recorded papers, December 2016 to December 2026. None prints a parcel number the page can
  use, so they are found by name only.
- Court judgments are held for Davidson County in Tennessee (1,969) and 32 Georgia counties (21,799
  in all). Clayton 6,237, Richmond 3,947, Dougherty 3,346 and Columbia 2,739 are most of them; eleven
  of the 32 start in September 2026.
- Where a state's roll and a county's print different values for one year, as in Sevier County, the
  page shows both.

**Nevada and Utah**, one file (2.5 GB, 1 January 2027)

| | Counties with property | Properties | With a street address | Counties with recorded papers |
|---|---|---|---|---|
| Nevada | 14 of 17 | 760,851 | 726,353 | 6 (Churchill, Douglas, Elko, Esmeralda, Humboldt, Lyon) |
| Utah | 29 of 29 | 1,577,428 | 1,521,064 | 4 (Box Elder, Kane, Sevier, Washington) |

- 1,345,041 recorded papers, December 2016 to December 2026: 574,276 in Nevada and 770,765 in Utah.
  Douglas County's 44,527 are tied to their property. The rest are found by name only.
- 36,217 papers have neither a name nor a parcel number. Nearly all are Lyon County's declarations
  of value (35,697).
- Court judgments: 44,002 in Clark County, Nevada, from January 2017, and 30,483 in 26 Utah
  counties, all from late June 2026 on. Salt Lake (15,366) and Utah County (6,818) are most of them.
- The recorder indexes of Iron, Millard, Sanpete, Summit, Tooele and Utah counties had not finished
  loading, so they are not in the file.
- Most Utah addresses are a number and a direction, twice ("455 S 1200 E"). The page took them for
  parcel numbers and 7 of 44 tried did not find the property. They are read as addresses now, and
  92 of 92 tried are found.

**North Carolina** (3.6 GB, 2 January 2027)

- 5,948,958 properties in 99 of the 100 counties (none for Clay); 2,807,655 have their street
  address. The state roll's stored copy lacks the rest (next section).
- 1,217,292 recorded papers, December 2016 to December 2026, in nine counties: Avery, Columbus,
  Forsyth, McDowell, Orange, Robeson, Surry, Transylvania and Yancey. 87,162 of them, in Forsyth and
  Surry, are tied to their property. The rest are found by name only.
- The recorder index of Johnston had not finished loading, so it is not in the file.
- No court judgments are held as court cases.
- 109,201 code violations in Greensboro and Fayetteville print an address only, and their counties'
  rolls hold no street address, so they are found by typing the address and not on a property.

**Nebraska** (0.8 GB, 2 January 2027)

- 1,169,930 properties in all 93 counties; 561,999 have their street address. The state roll's stored
  copy has none (next section), so these come from counties' own rolls.
- 1,140,815 recorded papers in 61 counties, December 2016 to December 2026 (Furnas from October 2020,
  Chase from July 2021, Valley from April 2023). None prints a parcel number the page can use, so
  they are found by name only, and 1,637 have neither. The recorder index of Lancaster (Lincoln)
  had not finished loading, and none is held for Douglas (Omaha) or Sarpy.
- No court judgments are held as court cases.

**Oregon** (1.3 GB, 2 January 2027)

- 1,647,466 properties in 25 of the 36 counties. No roll is held for Clatsop, Curry, Grant, Lincoln,
  Linn, Malheur, Morrow, Sherman, Tillamook, Union and Wallowa.
- 1,092,794 have their street address. Ten of the 25 rolls hold none: Baker, Benton, Deschutes,
  Douglas, Gilliam, Hood River, Lake, Lane, Wasco and Wheeler.
- Eight rolls print a value: Clackamas, Harney, Hood River, Jackson, Marion, Multnomah, Polk and
  Washington. The other 17 show none.
- 1,051,021 recorded papers in 12 counties, December 2016 to December 2026: Benton, Clatsop, Harney,
  Klamath, Lincoln, Malheur, Polk, Tillamook, Umatilla, Wasco, Wheeler and Yamhill. None is tied to a
  property, so they are found by name only, and 2,716 have neither a name nor a parcel number.
- The state's 203,188 business-loan filings (UCC) print no county, so a county filter leaves them out.
- No court judgments are held as court cases.

**South Carolina** (2.5 GB, 2 January 2027)

- 2,652,215 properties in 32 of the 46 counties. No roll is held for Abbeville, Aiken, Allendale,
  Bamberg, Cherokee, Chester, Chesterfield, Clarendon, Fairfield, Lee, Marion, Marlboro, Newberry and
  Union.
- 1,217,249 have their street address. Eleven rolls hold none: Anderson, Charleston, Darlington,
  Dillon, Greenville, Horry, McCormick, Oconee, Orangeburg, Richland and Williamsburg.
- Nine rolls print a value: Anderson, Calhoun, Greenville, Hampton, Kershaw, Lexington, Saluda,
  Williamsburg and York. The other 23 show none.
- 5,437,912 recorded papers in three counties: Horry 5,134,251, from 1971 (few before 1980) to
  December 2026, and Pickens 200,014 and Greenwood 103,647, from December 2016. 340,946 of them, in
  Horry and Pickens, are tied to their property. The rest are found by name only.
- 15,059 of Horry's papers are ones the county blanked. They are marked "expunged" and print almost no
  names.
- No court judgments are held as court cases.

**New Jersey** (1.8 GB, 2 January 2027)

- 3,484,227 properties in all 21 counties; 3,096,047 have their street address.
- Owners are held for Monmouth only. The state blanks owner names on its parcel layer by law
  (Daniel's Law), so in the other 20 counties a name does not find a property and a property shows no
  owner. Search the address there.
- No property shows a value. The state's layer prints values and no tax year, so they are not stored.
- 1,465,648 sales come from the state's sales list (SR-1A).
- 4,168,722 recorded papers in three counties: Hudson 3,298,961, from 1947 to December 2026,
  Burlington 786,274 and Salem 83,487, from December 2016. None is tied to a property, so they are
  found by name only. The recorder index of Monmouth had not finished loading.
- No court judgments are held as court cases.

**Colorado** (4.9 GB, 2 January 2027)

- 2,614,315 properties in 50 of the 64 counties. No roll is held for Alamosa, Baca, Bent, Conejos,
  Crowley, Delta, Fremont, Jackson, Kiowa, Lincoln, Mineral, Otero, Phillips and Prowers.
- 375,952 have their street address, in nine counties. The state roll's stored copy lacks the rest
  (next section), Denver included.
- 1,684,441 recorded papers in four counties: Eagle 1,304,267, from 1969 to December 2026, and
  Broomfield, Garfield and Grand, from December 2016. None is tied to a property, so they are found
  by name only. The recorder indexes of Montrose, Morgan, Costilla, Ouray, San Miguel and Rio Grande
  had not finished loading.
- The state's list of business loans, federal tax liens and other liens is in, without a county, so a
  county filter leaves it out. Its 540,893 releases mark their filing "paid off" and are not listed
  on their own. 292,106 of its papers print neither a name nor a parcel number.
- 99,520 hospital liens are stored and kept out of every page.
- No court judgments are held as court cases.

## Addresses the stored rolls lack

Some rolls were stored before their configs named the address field, as West Virginia's was. On
1 January 2027 the ends of the stored files of all 1,126 rolls were read (up to 60 of each), and
each roll with whole files that hold no address was asked for one count: how many of its rows have a
street address today. Twenty-three give about 13.6 million that the stored copies lack:

| Roll | Addresses stored | Addresses at the source |
|---|---|---|
| North Carolina | 2,293,846 | 5,132,800 |
| Los Angeles County, California | 0 | 2,304,480 |
| Maryland | 0 | 2,205,890 |
| Colorado | 0 | 1,902,025 |
| Washington | 1,590,586 | 2,823,731 |
| Nebraska | 0 | 800,067 |
| Connecticut | 290,111 | 1,069,509 |
| Wisconsin | 1,754,146 | 2,495,752 |
| Wayne, Michigan | 0 | 377,909 |
| 14 more counties | 0 | 413,554 |

The 14: Calcasieu LA, Cochise AZ, Pike PA, St. Clair AL, Leavenworth, Harvey, Ford and Geary KS,
Louisa, Dinwiddie and Lunenburg VA, Fulton and Schuyler IL, Sumter GA. Where 60 files were read of
more, the stored count is an estimate. Texas has the same gap and its own change
(brandonoscar/equity#535). Filling them in means reading the rolls again and replacing stored rows,
which is the owner's decision. Until then those properties are found by owner or parcel number.

## Checked

4 processors, one question at a time. Middle, and 19 of 20 within:

| Question | West Virginia | Indiana | Pennsylvania | Eight small states | AL AR DC ID LA MO | MI NH RI VA WI | OK IA KY | NM MT DE | Mississippi |
|---|---|---|---|---|---|---|---|---|---|
| Properties | 1,503,369 | 3,819,915 | 4,891,994 | 4,249,363 | 9,383,955 | 11,040,820 | 3,034,594 | 2,516,987 | 2,004,767 |
| Name | 1.1 s, 1.7 s | 1.3 s, 2.3 s | 1.6 s, 3.2 s | 1.0 s, 1.5 s | 1.3 s, 2.3 s | 1.7 s, 3.5 s | 1.1 s, 1.6 s | 1.0 s, 1.6 s | 0.9 s, 1.5 s |
| Address | 0.4 s, 0.7 s | 0.9 s, 2.0 s | 1.6 s, 3.6 s | 0.8 s, 1.4 s | 1.4 s, 2.2 s | 2.0 s, 3.2 s | 0.7 s, 1.3 s | 0.4 s, 0.8 s | 0.4 s, 0.7 s |
| Parcel number | 0.3 s, 0.3 s | 1.1 s, 1.4 s | 1.2 s, 1.5 s | 0.8 s, 0.9 s | 1.5 s, 1.8 s | 2.0 s, 2.6 s | 0.5 s, 0.6 s | 0.5 s, 0.5 s | 0.3 s, 0.3 s |
| Property page | 0.2 s, 0.8 s | 0.3 s, 0.7 s | 1.1 s, 2.3 s | 0.4 s, 0.6 s | 0.5 s, 1.0 s | 0.5 s, 1.2 s | 0.3 s, 0.5 s | 0.2 s, 0.6 s | 0.2 s, 0.3 s |
| Name page | 0.5 s, 1.3 s | 0.6 s, 1.4 s | 0.5 s, 1.5 s | 0.5 s, 1.0 s | 0.6 s, 1.3 s | 0.7 s, 1.7 s | 0.3 s, 0.4 s | 0.2 s, 0.7 s | 0.2 s, 0.3 s |

| Question | AZ CT | Minnesota | MD MA | Illinois | TN GA | NV UT | N. Carolina | Nebraska | Oregon | S. Carolina | New Jersey | Colorado |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Properties | 4,768,276 | 3,036,501 | 6,294,383 | 4,953,772 | 6,216,183 | 2,338,279 | 5,948,958 | 1,169,930 | 1,647,466 | 2,652,215 | 3,484,227 | 2,614,315 |
| Name | 1.8 s, 3.0 s | 0.9 s, 1.6 s | 1.2 s, 2.5 s | 1.8 s, 3.1 s | 1.6 s, 2.6 s | 1.4 s, 2.1 s | 1.4 s, 2.5 s | 0.8 s, 1.3 s | 1.0 s, 1.9 s | 1.4 s, 2.1 s | 0.9 s, 1.8 s | 2.0 s, 3.7 s |
| Address | 1.5 s, 2.5 s | 0.6 s, 0.9 s | 1.1 s, 1.6 s | 0.9 s, 2.7 s | 2.0 s, 3.3 s | 0.9 s, 1.5 s | 1.1 s, 1.8 s | 0.3 s, 0.5 s | 0.4 s, 0.6 s | 0.6 s, 0.9 s | 0.5 s, 0.9 s | 0.9 s, 1.8 s |
| Parcel number | 1.1 s, 1.4 s | 0.7 s, 0.7 s | 1.4 s, 1.6 s | 1.3 s, 1.9 s | 1.3 s, 1.8 s | 0.6 s, 0.8 s | 1.3 s, 1.5 s | 0.3 s, 0.3 s | 0.3 s, 0.3 s | 0.6 s, 0.6 s | 0.5 s, 0.7 s | 0.8 s, 1.0 s |
| Property page | 0.7 s, 1.2 s | 0.3 s, 0.6 s | 0.7 s, 0.7 s | 0.7 s, 1.8 s | 0.5 s, 1.1 s | 0.2 s, 1.0 s | 0.7 s, 1.0 s | 0.2 s, 0.3 s | 0.3 s, 0.4 s | 0.4 s, 0.9 s | 0.1 s, 0.3 s | 0.7 s, 0.9 s |
| Name page | 0.4 s, 0.9 s | 0.3 s, 0.6 s | 0.4 s, 1.0 s | 0.1 s, 0.6 s | 0.5 s, 1.1 s | 0.4 s, 0.7 s | 0.5 s, 0.7 s | 0.1 s, 0.4 s | 0.1 s, 0.4 s | 0.3 s, 0.9 s | 0.2 s, 0.4 s | 0.3 s, 1.1 s |

MD MA, Illinois and the states from North Carolina on were timed after short lists of papers were looked up by position
(2 January): property pages took 1.1 s and 1.5 s in the first two before it. The other files were
timed before.

Most of a name search is the index's own name scoring (`equity.search.rank`). Slower than that: a
post office box in wide use (2 seconds in West Virginia, up to 10 in the larger files), the page of
a name with hundreds of records (up to 7 in Pennsylvania), and a bank's or registry's with hundreds
of thousands (up to 20). Starting on Pennsylvania takes half a
minute.

- **Against the stored source files**, read apart from the index. Every difference was traced, and
  each fault in the page fixed:

| | Name pages | Property pages | Judgments |
|---|---|---|---|
| West Virginia | 300 | 250 | none held |
| Indiana | 400 | 150 | 239 |
| Pennsylvania | 240 | 220 | 435 |
| Eight small states | 200 | 200 | none held |
| AL AR DC ID LA MO | 200 | 200 | none held |
| MI NH RI VA WI | 200 | 200 | none held |
| OK IA KY | 200 | 200 | 430 |
| NM MT DE | 200 | 200 | none held |
| Mississippi | 200 | 200 | none held |
| AZ CT | 200 | 200 | none held |
| Minnesota | 200 | 200 | none held |
| MD MA | 200 | 200 | none held |
| Illinois | 200 | 200 | none held |
| TN GA | 200 | 200 | 225 |
| NV UT | 200 | 200 | 222 |
| North Carolina | 200 | 200 | none held |
| Nebraska | 200 | 200 | none held |
| Oregon | 200 | 200 | none held |
| South Carolina | 200 | 200 | none held |
| New Jersey | 200 | 200 | none held |
| Colorado | 300 | 200 | none held |

- **Printed with an address only**: 71 such records in Minnesota, North Carolina, Illinois and
  Maryland, each matched to a property by street, county and ZIP or town. All 71 were found by
  address, 66 on the property's page; the other five are past the newest 60 a page lists.
- **Values alone**: 3,000 more properties in each of the last nineteen files but New Jersey's, which
  holds no values, all the source's own.
- **Nothing left out**: in the last sixteen files the page's own totals are every property, paper, sale
  and judgment in storage, but for 10,536 redemptions on Linn County, Iowa's tax-sale list, which
  are on their property's page and not in the totals, and two kinds of release that mark their paper
  "paid off" on the debtor's page: 5,376 of Utah tax warrants and 540,893 of Colorado state filings.
- **Against West Virginia's own roll, live**: 150 properties. Owner, value and year the same on all.
- **Typed back in**: names, addresses and parcel numbers taken from the records, 585 in West
  Virginia, 240 in Indiana, Tennessee and Georgia, and Nevada and Utah, 200 in Pennsylvania and 180 in each
  of the others. All found their own record but three: a street name with no house number, a house number with a one-letter street, and
  a four-digit parcel number, which is read as a name.
- **Mail in Canada**: 25 owners' addresses typed with their province, all found. About 9,700 addresses in
  the Arizona and Connecticut file are in Canada.
