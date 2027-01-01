# Findings from the county build, 29 December 2026

Seen while writing the 96 guides in `config/county_guides/`. How each county did is in
`docs/county_guides.md`. Counts are from stored samples unless a line says otherwise. Nothing here
has been changed in the data.

## What the links would add

- Trial runs on stored samples, scaled to each whole index: about 2.15 million documents get a parcel
  they do not have, in 25 counties. Another 0.5 million is estimated without a trial, nearly all of it
  Duval FL (0.46 million).
- Trumbull OH and Douglas WA pass their tests but add almost nothing: the loader stores those links.
- Largest: Chester PA 471,000; Whatcom WA 283,000; Dauphin PA 281,000; Butler PA 213,000; New Castle DE
  175,000; Cowlitz WA 146,000; DeSoto MS 139,000. Together 1.7 million documents, 3.4 GB and about
  74,000 stored files to read.
- Dauphin's stored links hold numbers that are not on its owner list, so today none reaches a parcel.
- Lot rules that passed would add about 2.8 million more (estimate, no trial run). The check by hand
  found 28 wrong of the 703 that could be judged.
- Duval's 10.5 million documents do not fit in the memory of a 15 GB machine at once.

## Owner lists older than they look

Dougherty GA December 2017; Butler PA April 2023; Mississippi December 2023 and January 2024; Iron UT
February 2025; West Virginia July 2025; Garfield CO and Sevier UT the end of December 2025; Forsyth NC
7 January 2026; Surry NC May 2026; Florida about June 2026.

`STILL_MAILING_SQL`, `connections.py`, `opportunities.py` and `lead_recheck.py` still date an owner by
the day the list was read, and `resolve.py` does not look at a list's age.

## Fields a second read of an outside site would add (not approved)

- New Jersey sales: `nj_sr1a.py` reads the deed book and page and stores neither.
- Mississippi's state list read on 2026-11-20 has no deed pages; about 70 requests.
- North Carolina's state list for Orange, Robeson and Johnston.
- Klamath and Yamhill OR publish the recorder's number of each parcel's last deed (about 21,900 and
  23,800 parcels). Klamath: 25 of 25 test rows matched.
- Knox OH has printed deed pages since December 2026.
- Shelby TN is missing from both stored Tennessee lists.

## Counties whose exact numbers cannot be proven

Kane, Tooele, Summit and Iron UT, San Miguel CO, Pacific and Lewis WA print the county's own parcel
number, and it is on the list, but too little else is printed to check 150 documents.

## Document types and parties

- West Virginia: about 104,000 of 312,000 releases could be tied to their loan once whole counties are
  read. The bank is stored as the borrower on 205 of 261 trust deeds of Tyler WV.
- Horry SC: 423 of 1,809 "mortgages" before 2007 are satisfactions.
- Pickens SC: 2,454 satisfactions (`L/SAT`) are stored as OTHER.
- Gadsden FL: the two sides are swapped on 245 of 837 liens.
- Duval FL: TERMINATION is not a release of a loan.
- Sevier UT: subordinations store private persons as the lender.
- Spokane WA: on both modifications in the check the loan servicer is stored as the borrower.
- Trumbull OH: a paper's title is stored as a party's name on some documents.
- Lowndes MS: the clerk's abbreviation is stored as a party.
- Delaware OH: 593 owners are stored as "|".
- Preston WV: "TOD" is stored as an owner on some parcels.

## Loads

- Monmouth NJ's index stops in the middle of a month.
- Salem's loader drops the block and the lot.
- `state_parcels.py` keeps one row per parcel number: 168,639 of Sussex's 208,124.
- Taylor TX: 645 ids stand for two papers each. Dallam TX: 25 notices share one id.
- Lubbock TX: some stored references to earlier papers are wrong.

## Federal judgments and the plaintiff's county

The rule now ignores the plaintiff's county: matches go from 555 to 7. About 126 judgments that pointed
to a company that is probably right are lost with it. A small rule for distinctive names could bring
back 67 to 82. Suits by federal agencies lose their county too (379 company judgments).
