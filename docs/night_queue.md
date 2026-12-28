# Night queue

Long-running work for each session, written 2026-12-28 about 05:30 UTC. Three rules shape it:

- **No overlap.** Each website has one session, and each session has its own files.
- **No waiting on a merge.** Every task can start from a branch that exists today. If one gets stuck, go to the next.
- **Finish first.** A session carries on with what it is doing now. The new tasks come after that, or beside it.

This page is a plan. No session has been told about it and nothing here was started by writing it.

## Fix these first: three sites are being loaded twice

A session and the GitHub loader (every 6 hours) were both working on these. Two loaders ask the same office for the
same days, which wastes effort and doubles the load on the site.

| Source | Session loading it too | Days left | Do this |
|---|---|---|---|
| York PA civil judgments | Loop endpoint task | 1,039 of 3,656 | Session stops, GitHub loader finishes |
| Williamson TX justice court judgments | Free Search pt 3 | 851 of 3,514 | Session stops, GitHub loader finishes |
| Polk IA sheriff writs | Loop endpoint task | 223 of 530 | Session stops, GitHub loader finishes |

Check a fourth: Mississippi counties is re-reading 493 days of Augusta GA while the GitHub loader reads new Augusta days.
The days should not overlap, but both save to the same source, so confirm the new days survive its upload.

The session is the one to stop because taking a source off the GitHub loader needs a merge. Every finished day is
already stored, so stopping loses nothing.

**Utah County UT is stuck.** The GitHub loader tries it every 6 hours and the build stops with an error after about
15 minutes. It moved 5 days in the last few runs and has 3,132 of 4,718 parts left. PR 341 stops one bad part from
blocking a whole source, which should free it (not tested on Utah). It is the fourth biggest gain below.

## What each session does tonight and next

### Sessions that load counties

| Session | Keep going | Then | Then |
|---|---|---|---|
| Loop endpoint task | Its 12 recorders and Tooele UT. Drop York PA and Polk IA | Iron UT, when Box Elder UT finishes | Walla Walla WA, then Jefferson WA |
| Free Searches 4 | The Tyler line, both places: Wichita TX now | Lancaster PA in the empty second place, tonight. Swap to Oklahoma County OK once its certificate is renewed | Williamson TX recorder, then McLennan TX |
| US real estate data coverage | Orange CA | Forsyth NC, beside it | Broomfield CO |
| Free Search pt 3 | Clatsop OR. Drop Williamson TX justice court | Lucas OH, beside it | Trumbull OH (220 days left) |
| Treys List | Erie NY, done about 29 December | Martin FL, beside it | Henderson KY |
| Mississippi counties | Augusta GA re-read, done about 07:00 UTC | Delaware OH | Pacific WA, then Whitman WA (one website, so one at a time) |
| Free Search 1 | Modoc CA | Imperial CA, beside it (20 seconds between requests) | Cochise, Graham and Greenlee AZ (79 days left in all), then Payette ID |

### Sessions that build and check

None of these loads a county from the table below.

| Session | Keep going | Then | Then |
|---|---|---|---|
| Schema drift and data damage | Scan every stored recorder for damage like Chester PA's | List each damaged county with the days to re-read. Replace nothing | Write the re-run of Chester's deed-to-parcel links and test it on made-up data |
| Search indexing optimization | Speed up the ranked judgments list | Time every saved search and list the ten slowest | Fix those one at a time on its own branch |
| Weekly debtor-property match | The overnight check | Trial match on five states, compared with the last full run. Publish nothing | Explain every state whose lead count moved over 10% |
| Fix test_resolve | Re-score with the New York City links | Hand-check a sample of 200 matches, spread over the states | Repeat for paid and dismissed debts |
| US real estate data coverage gaps | Piece 24: count documents hidden under OTHER | List the 200 most common unread document names, by county | Propose a type for each, for review |
| Data coverage by item type | The 200-lookup checker, on Ohio | The same lookup build for Florida | Then Pennsylvania |
| County data free search adapter | Kentucky delinquent tax lists | The sale and delinquent-tax files on `claude/county-deeds-1797640258` (about 45). Check each one's terms first, and skip any PR 343 already covers | The files on `claude/surplus-lists-179804491826312` |
| Fable-level amplification | Piece 22: mortgages that name no parcel | Match by legal description in the next five Florida counties | Measure what share it catches in each |
| County data inventory check | Live check of 75 county configs | Humboldt and Lander NV: finish and test the configs | Load Humboldt NV, then Lander NV |
| Free Search Pt 2 | Re-run Brevard and Santa Rosa FL payoffs | The same payoff links for the other Florida counties | Hand-check 100 payoffs per state done |
| Merge session 2 | The merges already approved | Compare each registered source with what is stored, and list the gaps | List duplicate source names across all branches. Delete nothing |
| Federal records (this one) | The other 38 court files, from 29 December 01:00 UTC | Court files for rows 101 to 220, at the free limit of 125 requests a day | Hand-check the award and payoff on each |

Older sessions that are stopped on a question have no night work until Brandon answers. The questions are at the end.

## Counties ranked by what is left to add

Read these numbers as rough. Each one is the documents per day stored so far, times the days left, times the share of
each type in a sample. They cover the ten years from December 2016. "0" means none turned up in the sample. "Days
left" counts filing days still to read. "Free" means no session was seen loading it.

| # | County | Mortgages | Deeds | Judgments | Total | Days left | Now | Next |
|---|---|---|---|---|---|---|---|---|
| 1 | Oklahoma OK (Tyler) | 272,000 | 354,000 | 0 | 626,000 | 3,410 | free | Tyler line |
| 2 | Orange CA | 283,000 | 302,000 | 39,000 | 624,000 | 1,129 | US real estate data coverage |  |
| 3 | Osceola FL | 120,000 | 277,000 | 130,000 | 527,000 | 2,294 | GitHub loader |  |
| 4 | Utah UT | 245,000 | 223,000 | 6,200 | 474,000 | 2,058 | GitHub loader | runs by itself once PR 341 is in |
| 5 | Williamson TX (Tyler) | 192,000 | 177,000 | 13,000 | 382,000 | 3,522 | free | Tyler line |
| 6 | Spokane WA | 200,000 | 162,000 | 0 | 362,000 | 3,348 | Loop endpoint task |  |
| 7 | Lancaster PA (Tyler) | 203,000 | 115,000 | 0 | 318,000 | 3,597 | free | Tyler line |
| 8 | Lucas OH | 92,000 | 147,000 | 0 | 239,000 | 2,954 | free | Free Search pt 3 |
| 9 | Thurston WA | 119,000 | 95,000 | 0 | 214,000 | 3,158 | Loop endpoint task |  |
| 10 | Forsyth NC | 97,000 | 91,000 | 0 | 187,000 | 2,884 | free | US real estate data coverage |
| 11 | Kitsap WA | 101,000 | 81,000 | 0 | 183,000 | 3,151 | Loop endpoint task |  |
| 12 | Delaware OH | 88,000 | 67,000 | 0 | 155,000 | 3,147 | free | Mississippi counties |
| 13 | Johnston NC | 75,000 | 79,000 | 0 | 154,000 | 2,746 | Loop endpoint task |  |
| 14 | Martin FL | 52,000 | 78,000 | 17,000 | 148,000 | 3,627 | free | Treys List |
| 15 | Shelby AL (Tyler) | 74,000 | 64,000 | 9,100 | 146,000 | 3,545 | free | Tyler line |
| 16 | Gallatin MT (Tyler) | 71,000 | 61,000 | 0 | 132,000 | 3,627 | free | Tyler line |
| 17 | McLennan TX (Tyler) | 53,000 | 67,000 | 4,500 | 125,000 | 2,522 | free | Tyler line |
| 18 | Benton WA | 60,000 | 48,000 | 0 | 108,000 | 2,632 | Loop endpoint task |  |
| 19 | Lancaster NE (Tyler) | 64,000 | 43,000 | 0 | 107,000 | 1,413 | free | Tyler line |
| 20 | Imperial CA | 42,000 | 53,000 | 6,300 | 101,000 | 3,614 | free | Free Search 1 |
| 21 | Lackawanna PA (Tyler) | 51,000 | 50,000 | 0 | 101,000 | 3,464 | free | Tyler line |
| 22 | Okaloosa FL (Tyler) | 31,000 | 51,000 | 17,000 | 99,000 | 2,570 | free | Tyler line |
| 23 | Erie NY | 39,000 | 34,000 | 26,000 | 99,000 | 554 | Treys List |  |
| 24 | Summit UT | 30,000 | 67,000 | 0 | 97,000 | 3,145 | Loop endpoint task |  |
| 25 | Taylor TX (Tyler) | 43,000 | 43,000 | 7,300 | 93,000 | 3,199 | free | Tyler line |
| 26 | Randall TX (Tyler) | 40,000 | 43,000 | 8,100 | 92,000 | 2,731 | free | Tyler line |
| 27 | Iron UT | 30,000 | 52,000 | 0 | 82,000 | 3,277 | free | Loop endpoint task |
| 28 | Beaver PA (Tyler) | 41,000 | 39,000 | 0 | 80,000 | 2,556 | free | Tyler line |
| 29 | Lake CA (Tyler) | 22,000 | 56,000 | 1,100 | 79,000 | 3,399 | free | Tyler line |
| 30 | Tooele UT | 35,000 | 33,000 | 100 | 68,000 | 2,471 | Loop endpoint task |  |
| 31 | Wichita TX (Tyler) | 23,000 | 37,000 | 2,200 | 62,000 | 2,740 | Free Searches 4 |  |
| 32 | Potter TX (Tyler) | 22,000 | 32,000 | 6,600 | 61,000 | 3,627 | free | Tyler line |
| 33 | Monmouth NJ | 33,000 | 27,000 | 0 | 60,000 | 93 | paused on Brandon's PC, which is offline |  |
| 34 | Island WA | 27,000 | 30,000 | 0 | 57,000 | 2,388 | Loop endpoint task |  |
| 35 | Cambria PA (Tyler) | 27,000 | 28,000 | 0 | 56,000 | 3,374 | free | Tyler line |
| 36 | Gila AZ (Tyler) | 20,000 | 34,000 | 1,600 | 56,000 | 3,264 | free | Tyler line |
| 37 | Broomfield CO | 31,000 | 22,000 | 2,100 | 55,000 | 3,026 | free | US real estate data coverage |
| 38 | Burnet TX (Tyler) | 21,000 | 31,000 | 1,600 | 54,000 | 3,332 | free | Tyler line |
| 39 | San Benito CA (Tyler) | 19,000 | 19,000 | 7,700 | 45,000 | 3,404 | free | Tyler line |
| 40 | Lewis WA | 22,000 | 22,000 | 0 | 44,000 | 2,103 | Loop endpoint task |  |
| 41 | Montrose CO (Tyler) | 20,000 | 22,000 | 500 | 43,000 | 3,200 | free | Tyler line |
| 42 | Clallam WA | 20,000 | 18,000 | 0 | 38,000 | 1,917 | Loop endpoint task |  |
| 43 | Reno KS (Tyler) | 19,000 | 18,000 | 0 | 37,000 | 2,795 | free | Tyler line |
| 44 | Mendocino CA | 12,000 | 21,000 | 2,700 | 36,000 | 1,794 | Loop endpoint task |  |
| 45 | Grant WA (Tyler) | 22,000 | 14,000 | 0 | 36,000 | 3,163 | free | Tyler line |
| 46 | Lewis and Clark MT | 18,000 | 14,000 | 0 | 32,000 | 1,749 | Loop endpoint task |  |
| 47 | Walla Walla WA | 15,000 | 16,000 | 0 | 31,000 | 3,482 | free | Loop endpoint task |
| 48 | Cerro Gordo IA (Tyler) | 14,000 | 15,000 | 0 | 29,000 | 3,147 | free | Tyler line |
| 49 | Aransas TX (Tyler) | 11,000 | 15,000 | 600 | 27,000 | 2,963 | free | Tyler line |
| 50 | Orleans NY (Tyler) | 7,900 | 8,500 | 10,000 | 27,000 | 3,110 | free | Tyler line |
| 51 | Pacific WA | 7,600 | 19,000 | 0 | 26,000 | 3,413 | free | Mississippi counties |
| 52 | Wood TX (Tyler) | 7,500 | 17,000 | 1,200 | 26,000 | 2,241 | free | Tyler line |
| 53 | Lake MT (Tyler) | 9,800 | 15,000 | 0 | 25,000 | 3,087 | free | Tyler line |
| 54 | Jefferson WA | 16,000 | 8,500 | 0 | 24,000 | 3,276 | free | Loop endpoint task |
| 55 | Morgan CO (Tyler) | 10,000 | 12,000 | 1,400 | 24,000 | 3,019 | free | Tyler line |
| 56 | Box Elder UT | 11,000 | 9,700 | 100 | 21,000 | 1,082 | Loop endpoint task |  |
| 57 | Costilla CO (Tyler) | 1,000 | 19,000 | 0 | 20,000 | 2,369 | free | Tyler line |
| 58 | Lincoln MT | 6,600 | 13,000 | 0 | 19,000 | 2,658 | GitHub loader |  |
| 59 | Henderson KY | 9,500 | 8,300 | 0 | 18,000 | 1,929 | free | Treys List |
| 60 | Del Norte CA (Tyler) | 5,800 | 10,000 | 100 | 16,000 | 2,978 | free | Tyler line |
| 61 | Colorado TX (Tyler) | 3,700 | 12,000 | 300 | 16,000 | 3,570 | free | Tyler line |
| 62 | Payette ID | 6,200 | 8,700 | 0 | 15,000 | 1,970 | free | Free Search 1 |
| 63 | Trinity CA (Tyler) | 3,700 | 8,200 | 100 | 12,000 | 2,794 | free | Tyler line |
| 64 | Calhoun TX (Tyler) | 2,800 | 8,700 | 200 | 12,000 | 2,621 | free | Tyler line |
| 65 | Hamilton IA (Tyler) | 5,100 | 6,300 | 0 | 11,000 | 2,558 | free | Tyler line |
| 66 | Whitman WA | 10,000 | 900 | 0 | 11,000 | 3,406 | free | Mississippi counties |
| 67 | Rio Grande CO (Tyler) | 2,900 | 6,500 | 100 | 9,400 | 2,410 | free | Tyler line |
| 68 | Trumbull OH | 3,700 | 5,000 | 0 | 8,700 | 220 | free | Free Search pt 3 |
| 69 | Clatsop OR | 3,100 | 4,300 | 0 | 7,400 | 627 | Free Search pt 3 |  |
| 70 | San Miguel CO (Tyler) | 2,600 | 4,000 | 100 | 6,700 | 2,676 | free | Tyler line |
| 71 | Ouray CO (Tyler) | 2,400 | 4,000 | 0 | 6,400 | 2,255 | free | Tyler line |
| 72 | Modoc CA | 700 | 4,800 | 200 | 5,600 | 1,171 | Free Search 1 |  |
| 73 | Delta TX (Tyler) | 2,000 | 2,600 | 200 | 4,700 | 3,052 | free | Tyler line |
| 74 | Carson TX (Tyler) | 1,500 | 2,800 | 0 | 4,400 | 2,159 | free | Tyler line |
| 75 | Dallam TX (Tyler) | 1,300 | 1,600 | 300 | 3,200 | 2,278 | free | Tyler line |

Also on the GitHub loader, not ranked because their judgments were not sampled: Augusta GA (2,809 days left),
Sandusky OH county court (3,657), Clark NV justice court (717), Clayton and Dougherty GA courts, and the last few days
of several Nebraska and Texas counties. No session should take any source named in `config/hosted_recorders.yaml`.

Montana's Valley, Mineral and Liberty counties share one website with Lincoln MT, which the GitHub loader reads. They
wait for Lincoln to finish.

## The Tyler line

Counties on Tyler's shared servers allow two loads at a time across all sessions: one in Texas and one elsewhere.
Free Searches 4 holds both places, so nobody else starts one.

1. **Texas:** Wichita, Williamson, McLennan, Taylor, Randall, Potter, Burnet, then the rest in table order.
2. **Elsewhere:** Oklahoma County when its certificate works, Lancaster PA, Shelby AL, Gallatin MT, Lancaster NE,
   Lackawanna PA, Okaloosa FL, Beaver PA, Lake CA, then the rest in table order.

Never bypass Oklahoma's expired certificate. Check it once at the start of each round.

**Worth changing:** Williamson TX would add about 108 documents for each day read, and Wichita about 23. Wichita stays
first only because sessions were told to carry on with what they have.

### Cleared but nothing stored yet

Each has its terms read and an owner decision in its config. Their size was not measured, so they are not ranked. They
join the end of the Tyler line:

- **Texas:** Andrews, Ector, Kaufman, Lamar, Lavaca, Mills, Navarro, Palo Pinto, Rockwall, Winkler.
- **Elsewhere:** Yuma AZ; Humboldt and Inyo CA; Ada, Blaine, Bonneville, Teton and Valley ID; Wexford MI; Nye NV;
  Cleveland OK (its own website, same software); Lincoln WA; Fremont WY; Juab UT.

Not on Tyler's servers, free for the first load session that runs out: Marlboro SC, and Sanpete UT
(config on `claude/funny-maxwell-vk6h3k`). Check the branch list for both before starting.

## Left out on purpose

| County | Why |
|---|---|
| Muskegon MI | The site showed a CAPTCHA on 23 December |
| Contra Costa CA | Its site terms could not be read. Needs Brandon to read them in a browser |
| Larimer CO | Wants a signed frequent-user agreement |
| Polk FL | Search fields are encrypted by the page. Not decided |
| Mille Lacs MN, Garfield WA | Stopped for good |
| San Luis Obispo CA | On the list of data waiting for a delete decision |
| Union NJ | Copyright question is open |
| Washington State digital archives | State law on commercial use of lists is an open question |
| Monmouth NJ, Otero NM, Adams OH | Partly loaded on Brandon's PC, which is offline. Starting again here could overwrite it |

## Before starting any county

1. Check every branch and storage for the same source name, and `config/hosted_recorders.yaml`.
2. Pull what is stored first: `uv run python -m equity.lake_sync pull-state --only <source>`. Never build over a fuller copy.
3. If the config is only on a branch, start a new branch from it. Imperial CA is on `claude/elegant-gauss-l8h3p3`;
   Broomfield CO and the three Arizona counties are on `claude/charming-galileo-hribtb`; Lancaster NE is on
   `claude/funny-maxwell-vk6h3k`; Morgan CO is on `claude/clever-pasteur-uotygw`.
4. Run it as a tracked background task in rounds of 2 hours or less, and upload after each round.
5. Stop at a CAPTCHA, a login or a refusal. Write it down and take the next county.
6. Replace or delete nothing already stored. Merge nothing. Contact nobody. Spend nothing.

## Waiting for Brandon

These hold something up, but no task above depends on them.

- PR 338, the county clerks' judgments for the weekly match.
- PRs 335, 310 and 303.
- Pausing the GitHub refresh until PR 343 is in.
- Reloading 10 damaged sources and rebuilding the New York index.
- The terms questions in "Left out on purpose".
- Approving the older cleanup lists: duplicates, and the data proposed for deletion.
