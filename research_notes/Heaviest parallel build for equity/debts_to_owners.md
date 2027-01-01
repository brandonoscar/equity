# Why stored state and county debts do not reach a property or an owner

**Measured** = counted by me from stored files on 2026-12-28. **Quoted** = from a PR or doc. **Estimated** = scaled or modeled. Script names refer to scratch files that are not kept in the repo. "Roll" = a county's list of property owners. "Writ" = Georgia's recorded judgment or tax execution (FiFa). Text patterns are masked.

## Which fixes need per-source reading by many agents, and which are one engine change?

### Takeaway
The largest gain I measured is reading the text already stored in each county index, and that is the job for many agents. In two Georgia counties it ties 31,260 recorded debts to a parcel, from zero today. Two small changes belong with it: a name rule for people with no address, and reading Georgia's writs as debts. None of this ties most court judgments to land. In the one county tested, about three in four court-judgment debtors show no property under their name.

### Cited Findings

| Cause | Measured size | Gain if fixed | Work |
|---|---|---|---|
| Address or parcel printed in stored text, never read | Dougherty GA: 31,982 of 51,853 writs print a street address. Newton GA: 8,835 of 36,102 print a parcel number (measured, whole indexes, `last.py`, `newt2.py`) | 22,769 Dougherty writs (44%) fit exactly one parcel; 8,491 Newton writs (24%) fit a parcel on the roll | Many agents, one county each |
| Person debtor with no address | 76% of debts in 68 county indexes name no company (4,383 of 5,805 sampled, counted from PR 391). Every person rule needs an address, ZIP, or printed parcel ([resolve.py](../../src/equity/matching/resolve.py)) | Newton court writs, 17,573 person debtors: 7.7% have the exact name of an owner on the roll; 14.7% if buyers and borrowers in the same index count too (measured, `ceiling.py`) | One rule, plus the repo owner's approval (decision 4 in PR 338) |
| Georgia writs not read as debts | 87,955 writs in those two counties are typed `EXECUTION`. No run on main reads either index; PR 391 reads only their federal tax liens (GA.yaml (branch `claude/judgment-index-wiring`)) | All 87,955 become readable. In Georgia, the two rows above depend on it | Small change, then a check per source (90 index configs use the type) |
| Case number, or book and page, printed but not linked | Gadsden FL: case number on 7,085 of 7,186 judgments; book and page on 9,418 of 9,977 releases (measured, `gads.py`, `xref.py`) | Release status and case links, not a parcel | Many agents, one county each |
| Index not stored, or load unfinished | 71 and 69 of the 299 indexes no run read (quoted, PR 391) | Not measured | Needs county websites: not labor-bound |
| No owner list, or no debtor named | 26 and 16 of 299 (quoted, PR 391) | Not measured | New loads or reader fixes |
| Parcel numbers printed two ways | 31 of 136 list and county pairs joined 0% | 7,577 more numbers join with open PR 418 (quoted) | Mostly done |

- **The links look right.** In Dougherty the debtor has the exact name of an owner of the matched parcel on 2,938 of 4,551 writs (65%), against 71 (1.6%) for a random parcel (measured, `doug2.py`, 5 of 41 quarters). In Newton it is 5,616 of 8,491 (66%) (measured, `newt3.py`).
- **They are mostly small county bills.** Dougherty County is the creditor on 5,913 of 5,943 sampled writs that print a street (measured, `cred.py`). The median is $531 on writs tied to a parcel and $1,917 on writs that name a court (measured, `last.py`).
- **A looser name rule finds more, but less reliably.** Allowing extra words in the owner's line lifts Newton's 7.7% to 20.1%. About 5.4 points of that look like chance, judged by trying the same names on Dougherty's roll. With the index added the total is 25.2% (measured, `ceiling.py`; chance share estimated).

### Inferences
- **The build:** one agent per county index reads its stored text by document type, then writes one small pattern file and a test. Fields: parcel number, lot, street, case number, amount, book and page. No shared files and no new loads.
- **Its accuracy test is built in:** compare the debtor's name with the parcel's owner, against random parcels, on records held back from rule writing.
- **Size:** about 110 of 285 indexes have any debt text, and about 65 have an unread fact on a fifth of their debts (estimated from the 68-index sample below, which is not random). Deed lot text covers more counties (shared context: 94% to 100% of deeds in seven sampled counties), so it is probably the larger half.
- In Georgia the printed places mostly show the county's own claims on a parcel. They help with what is owed ahead of us more than with judgments to buy.
- Settle overlap first with open PRs 331, 354, 394 and 397 (releases) and 358 (Florida lots).

### Gaps
- Two Georgia counties are not the country. Only 6 of 68 sampled indexes print a place on 10% or more of their debts.
- Dougherty's roll may be out of date: debtor and owner share two name words on 94% of 2018 writs but 61% of 2025 writs.
- Not checked: whether these writs are already released, and agent time per county.

## How many debts do the main sources hold, and what do they carry?

### Takeaway
Nearly all name a debtor. City and state lists carry an address. County recorder indexes carry none, and neither do 33 of 77 court and warrant sources.

### Cited Findings
Measured from 1 or 2 stored parts per source (`court.py`), except the first row (`fields2.py`):

| Source | n | Debtor | Address | Amount | Parcel |
|---|---:|---:|---:|---:|---:|
| 65 county recorder indexes, debt records | 9,335 | 93% (PR 391 sample) | 0 | 18% | not counted |
| PA civil judgments: Butler, Lancaster, York, Montgomery | 247 | 100% | 0 | 95% | 0 |
| Harris TX district court | 25,647 | 100% | 0 | 0 | 0 |
| Dallas and Tarrant TX county courts | 843 | 99.8% | 0 | 0 | 0 |
| Utah weekly judgments | 2,864 | 99.9% | 0 | 0 | 0 |
| Georgia magistrate judgments | 248 | 100% | 0 | 98% | 0 |
| Hamilton IN judgment dockets | 4,959 | 99.6% | 99% | 99% | 0 |
| NY tax warrants | 8,657 | 100% | 100% | 100% | 0 |
| Chicago hearing judgments | 59,508 | 100% | 100% | 99.8% | 0 |
| Detroit blight judgments | 62,987 | 100% | 100% | 70% | 97% |
| Allegheny PA tax liens | 96,166 | 0 | 0 | 100% | 99% |

- The coverage doc lists 7.09 million stored state and local judgments, 63% of them in New York; 42 states had none (quoted, refreshed 2026-12-09, [judgment_coverage.md](../../docs/judgment_coverage.md)).
- None of 64 recorder indexes checked has an address table. Of 77 court and warrant sources, 44 have one and 33 do not, including 14 in PA, 6 in GA, and Harris district, Dallas and Tarrant TX (measured by folder listing, `invall.py`).
- Every court source stores a case number: the table requires it ([V0005](../../src/equity/schema/migrations/V0005__courts.sql)).
- 24 county indexes hold about 425,000 debts, about 298,000 of them against people only (estimated: PR 391's samples scaled by stored part count).

### Inferences
- The 33 sources with no address can never match on address. Without a name rule, only their company debtors can match, for review.

### Gaps
- Delinquent tax lists were not sampled. PR 361 counts 343,456 debts in 88 lists (PR 361).

## Which useful fields are stored raw but never parsed?

### Takeaway
The original record is not stored, only its fingerprint, so there is no raw table to re-read. The free gains sit in one text column, `legal_desc_raw`, which the matcher never reads. About one sampled index in four has an unread fact there on at least a fifth of its debts.

### Cited Findings
- `source_record` keeps a hash, not the record ([V0001](../../src/equity/schema/migrations/V0001__provenance.sql)). The loader keeps the printed type and index text and "discards the original page" ([retype.md](../../docs/retype.md)).
- Of 68 county indexes with 5 or more sampled debts, 41 store no text on debts and 27 store some. **16 (24%) have an unread case number, amount, parcel, lot or address on 20% or more of debts** (measured, `fields2.py`).

| Index | Debts read | Unread fact in the text | Masked pattern |
|---|---:|---|---|
| Dougherty GA | 52,426 | street address 28,612 by a loose pattern; case number 7,715 | `A# 9-9 $9.9 9 A AVE` |
| Newton GA | 36,440 | parcel number 8,835; lot 6,109 | `LT 9 A \| COUNTY TAX LIEN - 9A 9 9 9` |
| Gadsden FL | 8,292 | case number 7,031; amount 664; address 592 | `99999999AAA COUNTY COURT` |
| Putnam FL | 688 | amount 612; case number 180 | `9-9-9 $9,9.9 A` |
| Wood WV | 528 | amount 528 | `9.9 - A - 9/9/9` |
| Pickens SC | 144 | amount 144 | `$9,9.9 9` |
| Highlands, Citrus, Okeechobee, Wakulla, Santa Rosa FL | 60 | case number 44 | `CASE # 9-9-A` |
| Hudson NJ | 25 | lot, block or address 10 | `LOT: BLK: ADDRESS: 9 A ST` |
| Lubbock TX, Canadian OK | 93 | none | `SEE INSTRUMENT` |

- **Releases often print the book and page they release.** 29 of 155 indexes with 20 or more releases or assignments do so on at least half, 19 of them in West Virginia (measured, `rel2.py`; I set aside 5 more whose numbers looked like survey or parcel numbers). Cabell WV: 48,851 of 52,004. Gadsden FL: 12,465 of 12,993.
- Gadsden stores no document-to-document links. Reading its text ties 2,709 releases to a mortgage and 309 to a judgment (measured, `xref.py`).
- Only Hillsborough and Hernando FL have a case-number pattern today ([case_links.yaml](../../config/case_links.yaml)).

### Inferences
- Some readers drop fields on purpose, such as remarks, counsel and aliases (their own notes in `src/equity/adapters/psi_prothonotary.py` and `courtview_municipal.py`). Getting those back needs a new load.

### Gaps
- These counts come from patterns, not hand-read records. The 68 indexes are the ones agents had already downloaded, most of them in part.

## What share of debts are matched today, and at what grade?

### Takeaway
For the three Florida clerks where it can be worked out, under 0.4%, and only with an open PR applied. No run publishes a match rate.

### Cited Findings
- Debts matched with PR 338 applied, over debts stored: Duval 3,109 of 1,879,297 (0.17%), Santa Rosa 354 of 119,946 (0.30%), Brevard 267 of 74,705 (0.36%) (counts quoted from PR 338, rates worked out here).
- PRs 338, 361, 391, 392, 400 and 418 were all still open when checked, so none of their gains are on main.

| Run | Debtors matched automatically, before → with the PR | Review only, before → with the PR | Quoted from |
|---|---:|---:|---|
| Florida | 22,898 → 24,930 | 13,732 → 20,434 | PR 338 |
| California | 112,725 → 112,769 | 7,975 → 8,980 | PR 338 |
| Utah | 13,645 → 13,741 | 377 → 599 | PR 338 |
| Oklahoma | 65 → 19,109 | not given | PR 361 |
| Alaska | 24 → 1,877 | not given | PR 361 |

- Wiring county indexes in OK, KY and MT added 69 matches, all company names for review (PR 391).
- Kentucky goes from 271 to 10,181 automatic matches with two lines not yet committed (PR 392).
- Looking in other counties and states confirmed at most 2 more debtors in each of four runs (PR 400).

### Inferences
- Printed parcel numbers produced the big jumps (Oklahoma, Kentucky). Wiring name-only indexes produced almost nothing.

### Gaps
- No full weekly match has run with these PRs, so there is no national rate.

## Can the same index supply the debtor's parcel, court case and satisfaction?

### Takeaway
Partly. In Newton GA and Gadsden FL, 12% to 14% of person judgment debtors also bought or mortgaged land in the same index. Most of those hits look like the same person; two-word names are the weak spot.

### Cited Findings

| Whole index | Person debtor rows | Also a buyer or borrower there | Hits that look like chance (estimated) |
|---|---:|---:|---|
| Gadsden FL, judgments and tax liens | 10,206 | 14.0% | about 5% |
| Newton GA, court-judgment writs | 17,573 | 11.9% | about 22% |
| Newton GA, all writs and federal liens | 39,651 | 20.6% | two-word names about 20%, three-word about 3% |
| Wahkiakum WA, judgments and federal liens | 60 | 47% | see the parcel test |

- **Chance** was estimated by looking up the same debtor names among buyers in another county's index, scaled for its size (`same.py`, `ceiling.py`).
- **Parcel test, Wahkiakum:** every record there prints a parcel. Of 30 debtors (people and companies) who also bought or borrowed, 27 did so on the parcel their own lien prints (measured, `wahk2.py`).
- **Ambiguity, Gadsden:** 990 of the 1,428 person hits point to a single property text (measured, `same.py`).
- **Roll test, Newton:** on writs that print a parcel, a person's name found on exactly one roll parcel was the printed one for 2,096 of 2,244 three-word names (93%) and 1,268 of 1,413 two-word names (90%) (measured, `newt3.py`).
- **Satisfaction:** 422 of 7,037 Gadsden judgments share a printed case number with a later release (measured, `gads.py`).
- **Court case:** only 14 counties store both a recorder index and a court source (measured from folder names).

### Inferences
- Newton and Gadsden hold about ten years of records, so earlier buyers are missed. Wahkiakum goes back to 1860, which may explain its higher share.
- Case numbers can tie documents to each other now, but few to a court record until more court sources are loaded.

### Gaps
- The roll test uses tax debtors, who own land by definition. Accuracy for court debtors is probably lower.
- No test can separate a parent and child, or two locals, with the same name.
