# Write one reading guide per county

**The pick: write one small "reading guide" for each county's index of recorded documents.** A guide is a settings file. It says how that county prints a parcel number, a lot, or the loan being paid off. One shared program reads the guides and ties deeds, mortgages and payoffs to the right parcel. It wins because the files are already stored, every agent works in its own file, and it fills the biggest hole in the data. Today 58.6 million documents in 190 finished indexes carry at most 4.6 million parcel links ([stored counts](../research_notes/Heaviest%20parallel%20build%20for%20equity/search_reach.md)). **The honest size is 23 counties, not 129: 15 tested on samples (7.3 million documents) and 8 that look likely (5.2 million).** Three timed counties took 14 to 19 minutes each, so one machine can draft the list tonight. Weak counties should not be added to make it longer. The guides help show which loans sit ahead of a judgment and which are paid. They will not find property for most judgments, or for federal judgments on their own.

## Twenty-three counties can work now, not 129

The 129 counted every finished index with some legal text and some owner list stored. Testing cut it down ([corrections](../research_notes/Heaviest%20parallel%20build%20for%20equity/coordinator_checks.md), [parcel notes](../research_notes/Heaviest%20parallel%20build%20for%20equity/document_to_parcel_links.md)).

| Counties | Documents (counted) | Status |
|---|---|---|
| 8 print the parcel number | 3.2M | Tested |
| 5 match by lot | 3.1M | Tested, weaker |
| Lucas OH, through a stored sales list | 0.5M | Tested |
| Lubbock TX, by number order | 0.6M | Tested, weakest |
| 8 likely | 5.2M | Not tested, or in PR 358 |
| 34 need a new outside read | 2.4M | Leave out for now |
| 74 show no matching field (Duval FL is 10.5M of it) | 19.4M | Leave out for now |
| 9 half-loaded WA and UT counties print the number | 0.6M so far | Tie on samples; wait for the loads |
| Thurston WA, half-loaded | 0.1M so far | Leave out: its owner list was paused on December 28, because its terms bar sales leads |

Three of the likely eight (Citrus, Highlands and Walton FL) belong to PR 358. That leaves 20 free to build, and the three timed ones already have a draft. About 33 more counties, 24 of them in West Virginia, print the book and page of the loan being paid off. A guide there can tie payoffs to loans, but not yet to a parcel. In four counties read in full, printed pages close 27% to 34% of stored mortgages ([payoff notes](../research_notes/Heaviest%20parallel%20build%20for%20equity/chains_and_identity.md)).

"Tied" means the document lands on a parcel in the stored owner list. Equity is shown only where 95% of a county's mortgages are tied ([search doc](../docs/search.md)). Five counties pass that line on samples. This is also where the project is weakest: in its own 600-case test it got lien order right 6 of 49 times and mortgages 32 of 80, against 71 of 100 for judgments ([scores](../config/accuracy_floors.yaml)).

| County | Mortgages tied | Sample |
|---|---|---|
| Dauphin PA | 99.5% | 2,181 |
| Chester PA | 97.5% | 1,427 |
| Whatcom WA | 97.4% | 1,440 |
| Cowlitz WA | 97.0% | 865 |
| Butler PA | 95.6% | 1,631 |
| Burlington NJ | 90.7% | 4,357 |
| Lucas OH | 68.8% | 3,476 |
| Newton GA | 47.7% | all 50,186 |

**Dauphin is a new find, made while checking this report.** Its loader already stored 323,460 parcel numbers, but none of the 7,530 sampled documents joins the owner list. The recorder prints two extra groups of digits. Dropping them puts 7,477 of the 7,530 on the list (99.3%), with a one-line guide. On 505 of 572 mortgages since 2024 the borrower then shares a name with today's owner, against 2 for random parcels.

**What it will not do.** Only about 19% of recorded judgments and liens print any legal text (estimate from samples), so most cannot be tied this way. In Newton GA only 25.2% of 17,573 court-judgment debtors show any property under their name, even at the loosest count ([debt notes](../research_notes/Heaviest%20parallel%20build%20for%20equity/debts_to_owners.md)). Federal judgments number 36,319 since December 2016 and print no address. Tests found 4 of 895 recorded at the county in Newton GA and 0 of 144 in Gadsden FL ([federal notes](../research_notes/Heaviest%20parallel%20build%20for%20equity/federal_links.md)). The guides also skip split lots, condos and land described by distances and directions.

**The checks also found faults in stored data.** The first two are risks for any county's guide.

| Fault | Evidence |
|---|---|
| Old owner lists are stored as current | By their own settings, 90 county lists are a year or more old and 42 are two years or more (about 1.39 million parcels). All 42 are stored as November or December 2026. The weekly match reads 35 of them with no age check, and open PR 353 would add the other seven. The oldest, Lebanon PA, is from June 2017 and sits beside 16,216 court judgments. In Butler, from April 2023, the seller still shows as owner on 263 of 316 later deeds ([full list](../research_notes/Heaviest%20parallel%20build%20for%20equity/owner_list_dates.md)) |
| Butler's newest papers lack a parcel number | 16% to 34% print one from August 2026, against 92% to 100% before. Recent days need a second read |
| Lucas puts many lien debtors on the wrong side | About half of the liens naming a private person (172 of 348) |
| Lucas stores two names as one | 38% of 17,444 mortgage lender rows |
| A federal case's county is read as the debtor's | The source's own notes say it depends on the case (traced in code; it only makes matches for review) |

## Judgments put Dauphin and Butler first

The notes do not support a ranking by judgment size, because they never counted large company judgments by county. They do support stored totals and tie rates. This report sampled four court files to start the count, using the buyer's $30,000 floor ([buy box](../config/buy_box.yaml)).

| County | Stored court judgments | $30,000+ owed by a company, in the sample |
|---|---|---|
| Dauphin PA | 84,879 | 97 of 2,823 (3.4%) |
| Lancaster PA | 60,285 | 76 of 2,129 (3.6%) |
| Butler PA | 27,799 | 38 of 1,319 (2.9%) |
| Crawford OH | 14,166 | 3 of 928 (0.3%) |

That suggests about 2,900 in Dauphin, 2,200 in Lancaster and 800 in Butler. These are estimates: paid and expired ones are not removed, and one case can hold several judgments. Dauphin and Butler are the only two counties where we hold a large county court file with amounts and a land index a guide can tie today. Lancaster's land index has 47 days loaded, so it has to wait. Citrus FL has a court file too, but only 3 of 6,293 sampled judgments show an amount. Butler's land index holds no judgments itself: its guide adds property history, and the judgments come from the court file.

| Next | Why there |
|---|---|
| Chester PA, Burlington NJ, Lucas OH | Buyer's states, best remaining tie rates, no stored court judgments found |
| Newton GA | 8,491 of 36,102 recorded writs (Georgia's recorded debts) print a parcel we hold |
| Brevard, Volusia, Santa Rosa FL | 260,418 stored judgment and lien records; lot test weak or not run |
| Lubbock TX, Gadsden and Wakulla FL | Buyer's states, weak or untested |
| Eight others, such as Whatcom WA | Outside the buyer's states; useful as proof |

**The rule: sort by large company judgments, then share of mortgages tied, then whether payoffs can be linked.** Document count only breaks ties. The first job is to run the same sample on all 64 stored judgment files, about 25 minutes (estimate). Done on 29 December: see [the count](../research_notes/Heaviest%20parallel%20build%20for%20equity/judgment_count.md). Florida cannot be ranked by size yet: only 18% of 9,335 sampled debts in county indexes show an amount.

## Shared code first, then one file per county

| Stage | Time and agents | Files, all new |
|---|---|---|
| 1. Shared reader and scorer, plus the judgment count | 2 hours, 2 agents (estimate) | `src/equity/county_guides.py`, `tests/test_county_guides.py` |
| 2. County guides, started at the same time | 14 to 19 min each, 8 agents at once | `config/county_guides/<source>.yaml`, one per agent |
| 3. Second check by an agent that has not seen the guide | About as long again (estimate) | None; it returns counts |
| 4. One full check, then one pull request if you ask for it, switched off | 45 min, 1 agent (estimate) | Only the files above |

No open pull request touches these paths (66 of the 68 open at 00:09 UTC checked). Payoff rules stay in PRs 331, 354, 394, 397, 399 and 402, document codes in 369, Florida lots in 358 and deed links in 339.

| Timed county | Time | Result on files kept back |
|---|---|---|
| Butler PA, prints the number | About 14 min | 95.6% of mortgages, 85.0% of deeds tied. Right on 877 of 890 mortgages |
| Lucas OH, type unknown | 19 min | 68.8% of mortgages, 59.5% of deeds tied. Right on 560 of 566 checked, for its main rule |
| Lubbock TX, hard | About 14 min | 11% of 3,925 one-lot deeds and loans placed. Right on 121 of 143 |

**Three counties are a small sample, picked one per type and not at random.** The three draft guides and their test notes are [kept with the research](../research_notes/Heaviest%20parallel%20build%20for%20equity/test_counties). Lubbock prints no parcel number, so its links are inferred from parcel numbers running in lot order and must be marked that way. The tests also showed what the shared code must do: follow a printed number through a second stored list, learn which parcels belong to a plat (a recorded map of lots), and know who held a parcel on a given date.

**Accuracy is proven on answers the guide has not seen.** Each guide is written on half the sampled files and scored on the other half. The score uses a fact the guide did not read, such as the owner's name. The same check runs on shuffled pairs, so the chance rate sits beside every result: in Butler, 0 of 17,774. The county's own deed numbers agreed on 536 of 541 Butler deeds. Claiming 98% right takes 149 checks with no miss, and 99% takes 299 (95% confidence, standard formula). Checks must come from different subdivisions, because mistakes cluster.

| Result in a county | What it means (proposed) |
|---|---|
| Under 98% right, or under 150 checks | "Possible" only, never a link. Lubbock stays here |
| No better than chance | Drop that part. Cabell WV's lot test got 3.1%, against 4.0% by chance |
| No links at all | Read 20 raw lines first; it may be a reading bug |
| Owner list has no matching field | Look for a stored sales list, as in Lucas. If none, leave the county out |
| No owner list or no legal text stored | Leave the county out |
| Payoffs cannot be linked | Show "paid status unknown", never "still open" |

## Building can start now; loading needs a yes

The project's rules allow writing code and guides on a branch, reading stored samples, scoring and the judgment count without approval. The build still waits for your go-ahead. These need a separate yes:

| Needs your yes | Why |
|---|---|
| The rule for reading lots out of legal text | [Definitions](../docs/definitions.md) ask for an approved rule |
| Loading links into shared storage or search | Changes stored data |
| Opening the pull request | Only when you ask for one |
| Merging | Always yours |
| Reading whole counties, or adding machines | Live loads share the storage. About 7 to 12 GB, roughly $1 (estimate) |
| Re-reading public parcel maps for the 34 counties | Outside sites |
| Publishing a new search copy | The November 28 copy holds no county document index |

**Storage and tests set tonight's pace.** Storage failed for six of eight scripts that sent up to 64 requests at once. Capped at 8, it logged no error and served 13 to 18 small files a second with little else reading (measured). That suits samples, not whole counties: all 23 need about 171,000 files, or roughly 3 to 6 hours (estimate). One machine runs 8 agents at once (tool limit). At 00:09 UTC, 40 test runs were waiting and 5 were running, so a new pull request waits about 10 hours for its first result (estimate, [limits notes](../research_notes/Heaviest%20parallel%20build%20for%20equity/collisions_and_limits.md)).

**Realistic by 05:00 UTC on December 29, if it starts by about 01:00: 25 to 40 guides scored on samples, on one branch, with nothing new in search** (estimate from the three timed counties). That covers the 20 free counties and some payoff-only ones. Good counties can continue tomorrow, so weak ones are not worth starting tonight. If agents sit idle, the judgment count and the two-names rule below are better uses.

## Why the runner-ups lost

Counts are measured unless marked, and come from the [federal](../research_notes/Heaviest%20parallel%20build%20for%20equity/federal_links.md), [debt](../research_notes/Heaviest%20parallel%20build%20for%20equity/debts_to_owners.md), [search](../research_notes/Heaviest%20parallel%20build%20for%20equity/search_reach.md) and [payoff](../research_notes/Heaviest%20parallel%20build%20for%20equity/chains_and_identity.md) notes.

| Task | Evidence | Why it lost |
|---|---|---|
| Two people named together, tied to the parcel they co-own (bankruptcies, federal tax liens) | 25 of 216 couples in Newton GA, 11 of 127 in Lucas OH. By chance: 0 of 1,351 and 3 of 17,210 | One short rule, and it overlaps PRs 333 and 384. It finds bankrupt and tax debtors, not judgments to buy. Best next job |
| Missing judgments in search | 1,881,642 stored judgments are outside a copy that holds 489,680 | Needs about 145 GB of disk (60 are free), 11 to 18 hours (estimate) and a yes. One person's job |
| Printed loan citations alone | About 0.7M links in about 40 counties (estimate) | Too small alone; now part of each guide |
| Exact-name rule for debtors with no address | 7.7% of 17,573 debtors in Newton GA | One rule, waiting on a decision in PR 338 |
| Sorting documents filed as "other" | 200 county and code pairs hold 75% of them | PR 369 is doing it |
| Federal judgments straight to a parcel | 15% name a full person; no address | Too few, too thin |

### What is still not measured

| Not measured | Why it matters |
|---|---|
| Time for a typical county | Three hand-picked counties are a thin base |
| Large company judgments beyond four counties | They set the order. Counted since, on 29 December ([the count](../research_notes/Heaviest%20parallel%20build%20for%20equity/judgment_count.md)) |
| Right parcel, not just a listed one, in Burlington, Whatcom and Cowlitz | A wrong town code can still land on a real parcel |
| Whole counties (all but Newton are sampled days) | Shares may shift |
| Volusia, Santa Rosa, Wakulla FL; Missoula MT; Kane UT | "Likely" is not tested |
| How many of the 74 have a stored sales list | Lucas suggests some can come back |
| Share of paid loans that would show as paid | In Butler only 38.5% of payoffs point to a loan inside our ten years |

## Conclusion

The guides are the right build, but they expose the next gap: large court files and land indexes we can tie overlap in only two counties. Lancaster PA holds 60,285 court judgments, about 2,200 of them large and owed by companies (estimate), and its land index has only 47 days loaded. Finishing indexes like that one could do more for this buyer than another weak guide. It means reading a county site, so it sits outside this job.

**One small fix should come first, whichever build is chosen: store each owner list's real date.** Without it a past owner looks current. The flag for a debtor who still shows as owner after a deed is also wrong in those counties (traced in code, not counted).
