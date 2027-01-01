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

It reads any search file. One file holds one state, made on this machine from the stored source
files, so no one needs the 34 GB index. West Virginia and Indiana are built and checked:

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
| Results | properties with their value and owner; names, one line per set of name words (JR and SR share a line, and it says so), with the properties, debt papers (how many are paid off, how many do not print the side), mortgages and papers under it. The county is applied before a list is cut, and a cut list says how many there are |
| Property | value as printed (appraised or assessed, and the year), owners, papers and tax lists that print this parcel number, and apart from those, debts, mortgages and court judgments under an owner's name. Where a state and a county each have a roll, the address is one roll's and the value is the newest year's that prints one. A number only a paper or a tax list prints has a page too, which says it is not on the roll |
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
- **No debt is called open.** A payoff often does not say which paper it pays. "Paid off" is shown
  only where a recorded release cites the paper, or the record itself says satisfied.
- **Who owes a judgment** is the court's own list of debtors where the source prints one, else the
  party it files as the debtor. A court that files only a plaintiff and a defendant does not say
  who owes, so its judgment is listed apart and not counted against either. Satisfied or vacated is
  shown only where that is the last word in the court's record: a later revival undoes it.
- **A judgment stored twice** is one judgment, with every amount printed for it.
- **No court judgment found** says which counties' courts are held.
- **No total, equity or score** is worked out. Amounts and values are as printed.
- Names on the private do-not-show list (`equity.suppression`) are withheld wherever they would show, joint records
  and care-of lines too, and
  restricted sources withhold their names. Where that list is not on the machine, the page says so.

- **Child-support and hospital / medical liens** in the county recorder indexes find nobody (owner,
  31 December 2026): kept in the file, left out of names, tallies and addresses, and listed on a
  property without their names. In West Virginia, 204 papers. They are told apart by the type the
  county prints (`recorder_platform.support_or_medical_lien`, and two types it misses).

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
- 17,397 listed papers have neither a name nor a parcel number. Some sales carry a date in the
  future (to 2091), shown as the state prints it.

## Checked

4 processors, one question at a time, 100 of each. Middle, and 19 of 20 within:

| Question | West Virginia (1,503,369 properties) | Indiana (3,819,915 properties) |
|---|---|---|
| Name | 1.1 s, 1.7 s | 1.3 s, 2.3 s |
| Address | 0.4 s, 0.7 s | 0.9 s, 2.0 s |
| Parcel number | 0.3 s, 0.3 s | 1.1 s, 1.4 s |
| Property page | 0.2 s, 0.8 s | 0.3 s, 0.7 s |
| Name page | 0.5 s, 1.3 s | 0.6 s, 1.4 s |

Most of a name search is the index's own name scoring (`equity.search.rank`). A post office box in
wide use takes 2 seconds in West Virginia and up to 7 in Indiana.

- **Against the stored source files**, read apart from the index: West Virginia, 300 name pages and
  250 property pages; Indiana, 400 name pages, 200 of them of court debtors with 239 judgments,
  and 150 property pages. No difference left in either.
- **Against West Virginia's own roll, live**: 150 properties. Owner, value and year the same on all.
- **Typed back in**: West Virginia, 138 names, 387 addresses and 60 parcel numbers; Indiana, 60
  names, 120 addresses and 60 parcel numbers, all taken from the records. Each found its own
  record but two: a street name with no house number, and a house number with a one-letter street.
