# Document chains and company identity: what is linked, what is not, and what work would close it

Labels: **measured** = counted from stored files on 2026-12-28 (n given). **Quoted** = from a PR or doc. **Estimated** = sample share times the stored document count. "Acting document" = release, partial release, assignment, modification, extension, subordination or substitute trustee. "[measured: x]" names the scratch script that counted it; the scripts are not kept in the repo. Text patterns are masked (9 = digits, w = a word).

## What share of acting documents carry a stored reference, what evidence exists for the rest, and in what formats?

### Takeaway
About one acting document in six points at the paper it acts on. About one in thirteen prints the book and page in stored text that nothing reads. The other three quarters print no reference, so only names, dates and sometimes land text can tie them.

### Cited Findings
- Stored inventory: 267 clerk indexes have documents and 110 have a reference table. Of 178 with counts, 129 have no reference at all, and they hold 47.0M of 58.6M documents (80%). measured: links/inv.json
- Estimated split of 15.4M acting documents (114 sampled indexes with counts): stored reference 16.6% (2.56M), printed but unread citation 7.6% (1.17M), land text only 25.0%, other words 11.2%, nothing 39.4%. measured: chains/final.txt
- The unread citations sit in 39 indexes: 26 in West Virginia, 6 in Florida (Putnam is already read, see below), 3 in Ohio, 2 in Texas, 1 each in NC and SC. measured: chains/final.txt

| Index (docs sampled / acting) | Stored ref | Printed, unread | Land text | Nothing |
|---|---|---|---|---|
| Fayette KY (601 / 167) | 100% | 0 | 0 | 0 |
| Chester PA (1,263 / 433) | 100% | 0 | 0 | 0 |
| Forsyth NC (580 / 165) | 98% | 0 | 2% | 0 |
| Newton GA (37,720 / 10,264) | 97% | 0 | 2% | 0 |
| Humboldt NV (whole: 67,110 / 8,239) | 97% | 0 | 2% | 1% |
| Dougherty GA (whole: 171,847 / 62,196) | 96% | 0 | 3% | 0 |
| New Castle DE (2,881 / 1,060) | 96% | 0 | 0 | 0 |
| Shelby TN (1,903 / 662) | 95% | 0 | 0 | 3% |
| Lubbock TX (1,545 / 401) | 87% | 0 | 7% | 0 |
| Osceola FL (1,761 / 308) | 60% | 0 | 13% | 10% |
| Washington UT (671 / 247) | 59% | 0 | 40% | 1% |
| Westchester NY (922 / 267) | 4% | 0 | 0 | 64% |
| Wood WV (5,874 / 1,692) | 0 | 99% | 1% | 0 |
| Highlands FL (1,822 / 254) | 0 | 97% | 1% | 0 |
| Gadsden FL (whole: 83,658 / 14,069) | 0 | 95% | 1% | 0 |
| Cabell WV (whole: 181,826 / 54,121) | 0 | 93% | 0 | 0 |
| Noble OH (whole: 30,077 / 4,521) | 0 | 89% | 6% | 0 |
| Hall NE (1,286 / 483) | 0 | 0 | 90% | 2% |
| Burlington NJ (20,897 / 5,685) | 0 | 0 | 83% | 1% |
| Hamilton OH (6,114 / 2,879) | 0 | 2% | 68% | 19% |
| Brevard FL (6,893 / 1,276) | 0 | 3% | 36% | 61% |
| Hudson NJ (4,786 / 564) | 0 | 0 | 7% | 83% |
| Horry SC (8,818 / 2,052) | 0 | 0 | 3% | 83% |
| Orange CA (24,626 / 9,737) | 0 | 0 | 0 | 100% |
| San Mateo CA (2,741 / 1,285) | 0 | 0 | 0 | 100% |
| Stanislaus CA (648 / 161) | 0 | 0 | 0 | 100% |

(Rows leave out "other words", so some do not add to 100%.) measured: chains/final.txt

**Four whole counties, printed page looked up among stored documents (none of these links is stored today):**

| | Gadsden FL | Cabell WV | Noble OH | Wirt WV |
|---|---|---|---|---|
| Releases that print a page | 9,483 of 9,977 | 44,286 of 45,121 | 3,698 of 3,750 | 1,672 of 2,354 |
| One fitting document found | 3,387 | 21,586 | 1,436 | 851 |
| Stored mortgages this closes | 31% | 34% | 34% | 27% |

- The rest mostly cite papers older than the index, which starts in December 2016. Of 2016-2018 mortgages, 50-64% close in Gadsden, Cabell and Noble. measured: gads.py, typed.py
- Accuracy signs. Loans in Cabell: the next page over fits 8 times in 24,097. Tax and court liens in Cabell: the dollar amount printed on the release equals the amount on the cited lien 12,325 of 12,518 times (98.5%), against 2.7% for the next page. Gadsden: 98.6% of 3,446 releases share a name with the paper at the printed page, against 15% for a random mortgage. measured: typed.py, amt.py, gads.py
- **Florida's big indexes print citations only in some years.** Duval: 2001-2004 (estimated 454,000 documents, 90% range 144,000-800,000, 44 spread days). Santa Rosa: 1984-2001 (118,000; 73,000-169,000). West Virginia, 33 counties: 414,000 (396,000-437,000). measured: spread.py, wv2.py
- About ten format families (table). measured: fmt.py

| Printed form (masked) | Where |
|---|---|
| `TRUST DEED BOOK 999 PAGE 999 [amount]`, `LIEN BOOK 999 PAGE 999 9,999.99` | Cabell, Marion, Ohio WV |
| `w/L 999/999`; `TRUST BK 999/999` | Wood WV; Jefferson WV |
| `REL DT BK 999-999 99/99/9999` | Marshall WV |
| `RECORDED IN BOOK 99, PAGE 99` | Taylor, Ritchie WV |
| `REL OR VOL 999 PG 999`; `w V999 P999` | Noble OH; Meigs OH |
| `OR [BK] 9999 [PG] 999` | Six Florida indexes |
| `MTG 9999/999`; bare `9999/999` | Pickens SC; Surry NC |
| `DOC#9999-99999`, `VOL 9999 PAGE 999`; `#999999 #999999` | Taylor TX; Dallam TX |

- Stored references also dangle: 66% of Dougherty GA's release references and 45% of Humboldt NV's reach a stored document. Partial releases there carry none (0 of 119 in Humboldt): the schema wants a parcel for that type. measured: dangle.py, [V0004](../../src/equity/schema/migrations/V0004__instruments.sql)
- Court case numbers: 6 of 48 indexes with enough court papers print one on 20% or more of them (Citrus, Indian River, Highlands FL; Marion, Wirt WV; Williamson TX). measured: cases.py
- Deed to deed, Gadsden: 48% of 18,715 deeds have a seller who bought by an earlier stored deed (exact name); 11% also print the same land text. 48% of 8,712 mortgages have exactly one same-day deed to the borrower. measured: deeds.py

### Inferences
- Reading the printed pages would add very roughly 700,000 exact links to the 3.02M stored (my estimate, 0.4M to 1.1M: citing documents times the share found, 47% in West Virginia and about 83% in Duval, whose estimate drives the spread). It is about 40 counties and ten patterns: valuable, but small.
- The larger gap, about 11.7M acting documents, needs matching by names.

### Gaps
- Most samples are 1-14 files per index; Surry NC (41 documents) and similar rows are thin. 84 of the 267 indexes had too few acting documents in the sample to classify.
- Counts are missing for many indexes, so totals cover 114.
- Nebraska's 61 indexes and 6 NC ones show citations on their sites that the adapters do not store ([bis_lookup.py](../../src/equity/adapters/bis_lookup.py), [nebraska_deeds_online.py](../../src/equity/adapters/nebraska_deeds_online.py)). Getting them needs new website loads.

## What do the existing modules and open PRs already do, and what is left?

### Takeaway
The rules exist, but each runs on a handful of places. A config-driven reader of printed pages is already on main and covers two Florida sources.

### Cited Findings

| Piece | Does | Where | Accuracy (quoted unless marked) |
|---|---|---|---|
| [ref_links.py](../../src/equity/ref_links.py) | Resolves citations to a stored paper | New York City only | Exact, one target |
| [claim_citations.yaml](../../config/claim_citations.yaml) | Reads printed book/page | Hillsborough, Putnam FL | Not stated |
| [case_links.yaml](../../config/case_links.yaml) | Recorded paper to court case by number | Hillsborough, Hernando FL | Exact |
| [chain_of_title.py](../../src/equity/chain_of_title.py) | Deed to deed | Only deeds tied to a parcel (4.3M ties for 58.6M documents, measured) | Not stated |
| PR 331 (open) | Release to mortgage: lot, borrower, lender | NYC, Philadelphia | 361 of 369 right in NYC; none measured in Philadelphia |
| PR 354 (open) | Satisfaction to judgment by names | 2 TX, 7 FL counties | Texas: 653 right, 1 wrong, 153 unproven. Okeechobee: 108 right, 2 wrong. Other Florida not scored |
| PR 394 (open) | Payoff to loan by borrower and lender | Hernando FL | 98.0-98.5% in two FL tests, 94.5% in NYC; marks 359 of 12,663 Hernando loans paid |
| PR 397 (open) | Assignment to mortgage | NYC | 97.9%; ties 36,994 of 354,513 |
| PR 370 (merged) | Who owes on a judgment, from the name | Tested on Dutchess NY | 97.9%, answers 52% |
| PR 369 (draft) | Type for 1,957 lien/release codes | 232 counties | 977 confident, 980 for review |

- PR 354's doc says the Florida indexes store no citation, "so every satisfaction cites nothing". That is true of the reference table but not of the text: 95% of Gadsden's releases print a page. Its name rule paid 249 Gadsden judgments and left 422 as "one of N"; it leaves mortgage payoffs out. The printed page closes 2,673 mortgages and reaches 302 judgment liens. judgment_releases.md on the PR branch (branch `claude/judgment-releases`), measured: gads.py
- How far names alone go, against an answer key (Newton GA, 2,603 releases with the true reference hidden): borrower and lender match exactly one loan 35% of the time, 99.0% right; borrower alone 25%, 99.5% right; 49-62% fit several loans. measured: newton.py

### Inferences
- Left undone: printed pages in 38 indexes, and the name rules in roughly 75 indexes that print nothing. If Newton's 35% held, names could tie 3M to 4M more documents. One county is thin evidence for that.

### Gaps
- None of the PRs read scores a name rule on Hamilton OH, Horry SC, Hudson NJ or the big California indexes, and those hold no answer key of their own. Same-state indexes that do (Lucas OH, Calaveras CA) are the nearest stand-ins.

## How many documents sit under OTHER, how many codes, how many matter, and how heavy is reading them?

### Takeaway
About 8M to 9M documents (15%) sit under OTHER. Roughly a fifth have names that mention a debt, lien, sale, release or assignment. A few hundred codes hold most of the volume, so this is less work than the code count suggests.

### Cited Findings
- 294 county code tables hold 50,908 codes; 34,486 map to OTHER, under 19,031 distinct names. [measured from config/recorders](../../config/recorders)
- Estimated 9.27M of 58.6M documents are OTHER (172 indexes). Names that mention a debt, lien, sale, release or transfer of a debt: 1.67M (18%). measured: other2.py
- **50 county-code pairs hold 55% of that volume, 200 hold 75%, 800 hold 92%.** The largest are notices of commencement (Duval, Brevard) and settlement (NJ), which are not debts. Hidden debts include DELINQUENT TAXES in Dutchess NY (268,000) and TAX WARRANT in Klamath OR (91,000). measured: other2.py
- PR 352 found 1,916 clear lien or release codes in 227 counties; PR 369 proposes types for 1,957. PR 352, PR 369
- PR 372 can retype stored rows without a reload, but refuses the compiled-index family (West Virginia and some Ohio) and has applied nothing. PR 372
- **Who owes is missing on specific types, not everywhere.** Neither side is named on 83% of lis pendens, 45% of court orders, 41% of statutory liens and 17% of releases (24 indexes name no side on any release), but on 0-12% of judgment and tax liens. n = 30,688 documents, 180 indexes, one file each (the sampled file with the most liens). measured: sides.py

### Inferences
- Reading the top 800 codes against sample documents is a bounded job, not an impossible one. The other 33,000 or so codes cover about 8% of the volume.

### Gaps
- Volumes come from small samples; one odd day can move a county's figure.
- "Side named" includes plain grantor/grantee, which does not always say who owes.

## How many companies and officers are stored, how many company owners tie to a registry, and what blocks the rest?

### Takeaway
About three quarters of owner names with a company form match the state registry exactly. Better name rules would add about 5 to 7 points. The rest are not in the stored state list, and 43 jurisdictions have no registry stored at all.

### Cited Findings
- 12,561,190 businesses and 16,064,382 officer or agent roles in 8 jurisdictions: NY, CO, PA, CT, OR, DC, IA, RI. measured: biz.json, [gaps.md](../../docs/gaps.md)

| Distinct owner names with a company form | Linn IA (4,725) | Scott IA (3,864) | Deschutes OR (6,536) | Jackson OR (4,349) |
|---|---|---|---|---|
| Exact match | 78.7% | 76.7% | 77.4% | 74.9% |
| Same words, different form or spacing, one company | 5.3% | 4.1% | 3.7% | 3.9% |
| Cut short on the roll | 1.5% | 0.9% | 0.8% | 1.0% |
| Not in the state's list | 13.1% | 17.1% | 17.4% | 19.1% |

measured: biz4.py
- LLCs match best (78-84%), INC names 54-65%. Iowa's file lists active companies only. measured: biz2.py, biz3.py

### Inferences
- "Not in the list" is probably dissolved, out-of-state or misspelled companies. More labor on stored data will not fix most of it.
- The company gap is mainly missing registries, which is external.

### Gaps
- Shares are by distinct name, not by parcel. The causes inside "not in the state's list" were not separated.

## Which builds split into 100+ independent units, and what is a fair accuracy check?

### Takeaway
Only one does: a reader card for every clerk index, one file per county, feeding shared exact linkers. About 60 indexes that store the true reference can serve as an answer key.

### Cited Findings
- 61 of 183 classified indexes carry a reference on half or more of their acting documents; 78 have only names or land text; 39 print an unread page; 5 are partly linked. measured: chains/final.txt
- Party tables are the heavy download: 45 MB for Gadsden's 83,658 documents, and 3.9 GB for Duval (quoted). measured: dl.log, PR 354 doc (branch `claude/judgment-releases`)

**Ranked builds**

| Rank | Build | Units | Expected gain | Limits |
|---|---|---|---|---|
| 1 | County reader cards: codes that matter, which side owes, citation pattern and book series, what a payoff pays, case number and lot patterns. Then run the page linker and the borrower-and-lender linker everywhere | About 267 indexes, one file each | About 0.7M exact links, plus possibly 3M to 4M by names (both estimates); debts out of OTHER; sides on lis pendens and court orders | Party tables cost roughly 30 GB of billed download (estimate); overlaps PRs 331, 354, 369, 394, 397 |
| 2 | Printed pages only | About 40 counties | About 0.7M links (0.4M to 1.1M) | Small; the best first slice of rank 1 |
| 3 | Top 800 OTHER codes | 800 codes | 92% of OTHER volume read | Builds on PR 369 |
| 4 | Company name forms | 8 registries | 5 to 7 points | Not a 100-unit job |

**Fair checks**
- Hide the stored reference in the answer-key indexes and grade each rule. Report share answered and share right separately.
- Loans: look up the next page over; it should almost never fit.
- Liens: the next page is usually another lien, so compare the printed dollar amount and the debtor's name instead.
- Every card: a second agent reads a fresh sample without seeing the first card, and the two are compared.

### Inferences
- Rank 1 can start without approval as files on a branch. Uploading links, retyping stored rows or editing `config/doc_types.yaml` needs the owner's yes.
- The shared linkers must be written once, before the county agents start, or units will collide.

### Gaps
- No county card has been timed, so there is no measured cost per unit.
- The 30 GB figure scales one county and was not measured across indexes.
