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

It reads any search file. It was built and checked on West Virginia only, from a file of its own:

```bash
uv run python -m equity.search_index --db data/wv.duckdb build --remote --states WV --workers 8
uv run python -m equity.search_index --db data/wv.duckdb compact
```

The county recorder indexes are kept as about 1,560 small files each, so a remote build opens some
54,000 of them. Copying the needed tables to a local lake first (45 minutes at 8 downloads at a
time, about 1.5 GB) and building from that took a few minutes. The shared index is not touched.

`--read-dates` asks the lake when each source was read (`fetch_log.retrieved_at`) and keeps the
days beside the search file (`wv.read.json`): the index does not hold them. Without it the page
says that it does not know.

## What each page shows

| Page | Shows |
|---|---|
| Results | properties with their value and owner; names, one line per set of name words (JR and SR share a line, and it says so), with the properties, debt papers (how many are paid off, how many do not print the side), mortgages and papers under it. The county is applied before a list is cut, and a cut list says how many there are |
| Property | value as printed (appraised or assessed, and the year), owners, papers and tax lists that print this parcel number, and apart from those, debts and mortgages under an owner's name. A number only a paper or a tax list prints has a page too, which says it is not on the roll |
| Name | properties, debts, mortgages, payoffs, deeds and other papers by the side the name is on; linked names; addresses |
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

## West Virginia: what the file cannot answer

- The state roll (`wv.statewide.parcels`) is stored without the property's street address, though
  the state prints one (`FullPhysicalAddress`). An address therefore finds a property only when
  its owner gets mail there, and the page lists it under that heading.
- 81% of the owner addresses on that roll repeat the city, state and ZIP on the street line
  (`OwnerAddress2` or `3` repeats `OwnerCity`). The page reads them (`search_page.unsplit_at`);
  the matcher's "same name, same address" rule does not, so a true A can show as a C.
- Of 2,341,557 recorded papers, 160,853 print a parcel number. The rest are found by name only, and
  162,130 are held with neither a name nor a parcel number, so no search finds them.
- 21 of the 55 counties have no recorded papers in the file, and no county has court cases,
  business registrations or bankruptcies there. 15,497 parcel numbers printed on the state's
  tax and land lists are not on its roll.

## Checked

On the full West Virginia file (31 December 2026: 1,503,369 properties, 1.5 GB),
4 processors, one question at a time, 100 of each:

| Question | Middle | 19 of 20 within |
|---|---|---|
| Name | 1.0 s | 1.7 s |
| Address | 0.4 s | 0.8 s |
| Parcel number | 0.6 s | 0.6 s |
| Property page | 0.3 s | 0.6 s |
| Name page | 0.3 s | 0.8 s |

Most of a name search is the index's own name scoring (`equity.search.rank`). A post office box in
wide use takes about 2 seconds.

- **Against the stored source files**, read apart from the index: 200 name pages and 150 property
  pages, with the 1,095 properties, owners, values and papers on them. No difference.
- **Against the state's own roll, live**: 150 properties. Owner, value and year the same on all.
- **Typed back in**: 138 names, 87 addresses and 60 parcel numbers taken from the records. Each
  found its own record.
