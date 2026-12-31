# Lubbock TX reading guide: notes from the timed test (2026-12-29)

All numbers measured on stored files. Held-out = the 60 day files the rules were not tuned on. Lubbock's roll here is the statewide Texas file.

## The property link is not blocked
- No stored Texas source prints a lot for Lubbock. The statewide roll keeps parcel number, owner, mailing address and value. No county appraisal roll or sales file for Lubbock is stored.
- But parcel numbers run in lot order inside each plat phase. "Parcel number minus lot number" stays the same for hundreds of lots, then steps to a new value.
- Two buyers whose names match the owner of exactly one parcel fix that difference. Every lot between them can then be placed.
- Held-out: 422 of 3,925 one-lot deeds and loans placed (11%). For people in 2022-2024, the roll owner is the buyer or borrower on 121 of 143 (85%). Only 92% of such buyers are on the roll at all. The parcels one and two numbers away: 4 of 1,440 (0.3%).
- With all 120 days: 19% placed. In plats with 40 or more fixed lots: 64%. The index has 2,484 days, so a full run should place more. How much was not measured.
- Names alone (the earlier note's test) were not enough. Names plus number order are.
- This is an inferred link. `docs/definitions.md` says legal-description matching needs an approved rule before loading.

## The roll is older than its label
- It says tax year 2026. Its owners are as of about early 2025: 2024 buyers are on it, late-2025 buyers are not. Any owner check on this file must stop at the end of 2024.

## Judgments and tax liens
- Every one names a debtor, on the grantee side (326 of 326 held-out). Nothing else is printed: no case number, court, amount, address or lot.
- Debtor also a buyer or borrower on the sampled days: judgments 4 of 207 people (1.1% by chance), tax liens 7 of 107 (0.3% by chance). They lead to one printed lot 3 and 6 times. The sample is 4.8% of the days, so these are floors.
- Debtor on the roll as an owner: judgments 30% (8.8% by chance), tax liens 45% (5.7% by chance). With a middle initial on both sides: 11% and 21% (under 1% by chance).

## Releases and assignments
- 92.5% of releases store the number of the document they act on. 55% point at a document inside the index's years; the rest are mostly older.
- 133 of 133 references that fall on a sampled day were found. 98 of 100 releases share the borrower's name with that document, against 2 of 99 for a random one.
- Assignments: 55% store a number. The other 45% name no borrower, so nothing ties them safely.

## Faults in the stored data
- 194 of 8,347 references point at "...", the site's own cut mark.
- The reader keeps related numbers only for codes with a `ref` setting. Foreclosure postings, appointments, transfers and terminations have none, so theirs are lost.
- Foreclosure postings keep both sides as "other". The owner has to be picked by name.
- MECHANICS LIEN is 84% city liens (889 of 1,053), not contractors'.
- 716 assumed-name filings have no names stored.

## 40 random held-out links read by eye, names masked
- Stored reference (14): all look right. One is a partial release: one lot freed from a three-lot loan.
- Lot to parcel (16): 9 show the buyer as owner. 7 show someone else, all documents from 2018-2022: a resale or a wrong lot, cannot tell.
- Debtor to owner (10): 4 have a second fact (same initial or same spouse). 6 rest on first and last name only.
- None is clearly wrong; 13 cannot be settled.

## Cautions
- Days are uneven: one held-out day holds 262 city liens. Count days as well as documents.
- The first look at held-out placements came before the final settings were picked on the tuning half. The settings changed little.

## Scripts
`pull.py` (fetch), `lub.py` and `plat.py` (shared parts), `heldout.py`, `a7.py`, `a10.py`, `a14.py`, `a19.py`, `eye.py` (the numbers above), `check_guide.py` (runs the guide's own patterns).
