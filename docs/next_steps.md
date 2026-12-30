# Next steps: one ordered plan

Written 2026-12-24, about 22:30 UTC, while other sessions were still loading. Planning only: nothing
in storage, on another branch or in a pull request was changed.

**How to read the numbers.** "Measured" means read that day from storage (all 3,639 stored
sources' state files), GitHub or the federal lender data. "Session" means another session
reported it and it was not re-checked. Row counts include overlapping sources, so they are not
unique people or parcels. Loads are still running, so counts move.

## The short version

1. **Most of the data is stored but not usable yet.** The search index holds 864 of 3,639 stored
   sources. The weekly matching job has not completed in any of its four scheduled runs.
2. **Over half the stored sources (1,995) have no code on `main`.** The scheduled refresh runs from
   `main`, so it cannot keep them current.
3. **Free county sites are nearly used up.** Sessions checked about 1,300 "free, not built" gaps
   and found about 7 that could be built. More data now has to come from elsewhere (step 5).
4. **Federal judgments: a real but small set, and we already have it.** 36,319 in ten years.
5. **Federally backed mortgages: huge (14.9 million), but published with no name or address,** so
   they cannot be tied to a parcel. The real mortgage gap is county recordings: we hold about 5%.

| # | Step | What it gets us | Depends on | Your decision |
|---|---|---|---|---|
| 1 | Finish the loads that matter | about 49,000 judgment parts and 283,000 recorder days left | sessions running now | D1 |
| 2a | Merge the branches | 1,995 sources become maintainable | D2 | D2 |
| 2b | Repair damaged data | at least 8 damaged sources, one missing 93% of its documents | 2a for some | D3 |
| 2c | Clear held and duplicate data | 4 sources held against their terms, 4 duplicate sets | your answers | D4 |
| 3 | Tests and schema-drift guards | bad columns stopped before they replace good data | none; can start now | D5 |
| 4a | Fix the weekly match | current matches for 78 runs, up from 5 | none | none |
| 4b | Rebuild the search index | 2,775 more sources searchable | 2a, 2b, a bigger machine | D6 |
| 4c | Speed up slow queries | parcel lookup 8 s and fact sheet 30 s, both to about 1-2 s (target) | 4b | none |
| 5 | Research the gaps, count first | see the count table | 4b for some counts | D7, D8 |

## Step 1. Finish the data loads

154 sources are unfinished (measured). Order them by value, not by which session has them.

**Judgments first.** 26 unfinished judgment loads: 39,869 of 88,865 parts done, mostly one day each.
Judgments are the product, and this is the smallest block of work left.

**Then recorder indexes, ten years only.** 108 are unfinished. 25 of them are planned back as far as
1899, against the ten-year rule used everywhere else:

| | Days left to read |
|---|---:|
| As planned today | 893,886 |
| If the 25 stop at 2016-12-11 | 282,843 |
| **Saved** | **611,043 (68%)** |

The plans read 2016 onward first, so nothing loaded is wasted. The largest are Lancaster PA, Morgan CO,
Williamson TX, Mille Lacs MN and Rio Grande CO, each with about 46,500 days planned.
Leave out Mille Lacs MN and Garfield WA altogether: both stopped at a bot check.

**Loads that stopped for fixable reasons (session):**

- The 2-hour limit on cloud jobs stops most loads, and someone has to restart them. The hosted loader
  (`config/hosted_recorders.yaml`) already runs unattended every 6 hours: move them there.
- Paused on your offline PC: Otero NM (3,369 of 3,651 days), Monmouth NJ, Lancaster NE, Adams OH,
  the Chester PA reload (2,005 of 3,651), Dougherty GA and Payette ID. Do not delete those folders.
- Orange CA hits a 350-row cap. The fix is on `claude/great-fermi-hnt3kv`, not merged.

## Step 2. Regroup

### 2a. Merge the branches

**Gain (measured):** 1,995 stored sources are not registered on `main`. They hold 32.5M parcel rows,
28.1M owner rows, 35.7M recorded documents and 598,433 judgments.

Three branches hold 1,150 of them, so start there after the open pull requests:

| Order | Branch | Sources it adds | Files in conflict with `main` |
|---|---|---:|---:|
| 1 | Open PRs 308, 309 (you said merge when green), then 310, 311 | about 15 | generated docs, plus 1 in 308 |
| 2 | `claude/parcel-owner-layers-179800963718845` | 557 | 16 |
| 3 | `claude/county-parcels-r2-1797615061` | 344 | 8 |
| 4 | `claude/quirky-curie-jiyd18` | 249 | 6 |
| 5 | `lane-east`, `lane-midwest`, `lane-plains-west`, `lane-south` | 283 | 5 to 12 each |
| 6 | The eight `clear-*` branches | 388 | 2 to 12 each |
| 7 | `claude/great-fermi-hnt3kv` | 48 | 11 |
| 8 | The rest | about 100 | mostly 0 to 1 |

"Adds" counts each source once, in the largest branch that has it. Conflicts exclude generated docs.

- Merge one at a time and regenerate the coverage docs after each. Those pages conflict every time.
- `great-fermi` reuses schema number V0061, which `main` already has. It must be renumbered first
  (its session is doing that).
- `clear-pa-de-wv-nh` and `clear-oh-mi-ky-tn` overlap. Keep the second one's `dts_paxworld.py`.
- 15 stored sources were found on no branch by name. Find their code or mark them as frozen.
- Close PR 302: PR 303 already put a newer version of its test file on `main`.
- Stop opening new source branches until this is done.

### 2b. Repair damaged data (session)

| Source | Problem |
|---|---|
| Douglas WA recorder | 398,395 of 427,420 documents missing, yet marked finished. Cause unknown: trace it before reloading |
| Chester PA recorder | 327,826 of 578,503 rows under the wrong day |
| Falls TX recorder | 12,557 documents stored twice |
| Missoula MT recorder | 30 working days stored empty |
| Lampasas TX recorder | 1,853 days with no records |
| Louisiana tenant buyouts | 2,833 of 6,433 parcel links missing |
| Madison MS recorder | one day missing 1,248 of 3,248 |
| Monmouth NJ recorder | old copy of 57,457 documents marked "don't use" |

Do this before step 4b, or the index will copy the damage.

### 2c. Clear held and duplicate data

- **Held against the site's terms (session):** Denver CO 7,250 rows, Oswego NY 1,464, San Luis Obispo
  CA 155, Sumter FL 124. You want to play by the rules, so these should go.
- **Two copies of one source (session):** Gregg, Wilson and Real TX tax rolls; Butler MO tax sale.

## Step 3. Tests and schema-drift guards

**What already works:** a wrong type or an unknown column in our tables fails the load; schema changes
are numbered and tested; a refresh that comes back empty or under half its rows is refused; a daily
health check compares each source's columns with the day before.

**What gets through (measured 2026-12-24):**

- The column check only warns. It does not stop a load. Today it flagged Harris County TX justice
  courts, our largest judgment source (625,981 rows), for dropping `Post-Judg Int Rate`. It also
  flagged Cincinnati permits for losing its address and ZIP columns.
- The refresh guard counts rows, not contents. A file with every row but an empty owner or amount
  column would replace good data.
- Stored files have different shapes. In a sample of 29 parcel files, 12 lack the 7 newer columns
  (year built, living area and so on). Six other tables, 163 files, all matched today's schema.

**Build, in this order:**

1. **Column contract per source.** Record the columns each config needs. If one goes missing or is
   renamed, refuse the load and keep the last good copy. New extra columns only warn.
2. **Fill-rate guard.** Refuse a refresh when a key field (owner, amount, date, address, parcel number)
   falls sharply from the last good build.
3. **Stored-file check.** After each build, compare the files with the current schema and list the ones
   that need rebuilding.
4. **Check stored data after every county load:** missing working days, days with no records, one number
   on two documents, and our count against the site's own total. This would have caught
   Douglas, Falls, Missoula and Lampasas.
5. **Merge PR 299** (config gaps, lost days, shared numbers), once you settle the document codes (D5).
6. **Require branches to be current with `main` before merging,** so two good merges cannot break it.
7. **Split the test run into parallel parts.** One full local run took 1 h 37 min (session);
   CLAUDE.md says about 25 minutes.

Items 1 to 4 need no data, so they can start now. Items 6 and 7 touch protected files, so you review them.

## Step 4. Make it fast

### 4a. Fix the weekly match first

This is the worst break found. In the run of 2026-12-21, **5 of 78 jobs finished**: 69 were cut off
at the 4-hour limit and 4 failed (measured). The three runs before it did not complete either.
The Ohio results in storage date from 2026-11-23.

Alaska, a small state, also ran the full 4 hours, and only 8 minutes of that was downloading. So the
likely cost is the national debtor lists that every state re-reads, not the state's own data.

1. Time one small state to confirm where the 4 hours go.
2. Prepare the national lists once, split by state, and let every job reuse them.
3. Save finished stages, so a cut-off job resumes instead of starting over.
4. Fix the known failures: Florida, New York and Harris TX each filled the 30 GB temporary-space cap
   (`TEMP_LIMIT` in `resolve.py`); Detroit died on one broken download that was not retried.

### 4b. Rebuild the search index

**Gain (measured).** The shared index was last exported 2026-11-28. It is missing:

| | Stored | Not searchable |
|---|---:|---:|
| Sources | 3,639 | 2,775 (76%) |
| Judgments | 2,049,830 | 1,560,130 (76%) |
| Recorded judgment filings | 3,006,787 | all |
| Recorded documents | 244.4M | 164.2M (67%) |
| Parcel rows | 180.6M | 54.6M (30%) |
| Name rows | 749.0M | 485.9M (65%) |

The national bankruptcy dockets (25.2M cases) and Harris TX judgments are among the missing sources.

**The catch is size.** The last index was 48 GB for 272.7M names. At that rate, all 749M would be
about 130 GB (estimate). This machine has 60 GB free. Options are in D6. Leaving four bulk national
lists (PPP loans, doctor payments, provider registry, federal award recipients) in a separate index
would take out 97.7M names, 13%, that rarely help find a debtor.

After the first rebuild, schedule it weekly, after the match.

### 4c. Speed up the slow queries

From `docs/search.md`, on the old 864-source index. Not re-timed: that needs a 34 GB billed download.

| Query | Time | Fix |
|---|---:|---|
| Name search | 1.2 s typical, 2.6 s slow | keep; re-time after the rebuild |
| One parcel | about 8 s | store owners sorted by parcel as well as by name |
| Fact sheet | about 30 s | same fix, then store the slow parts ahead of time |
| `v_*` views | can time out | use stored tables, one state at a time |

The index will hold nearly three times the names, so every time above gets worse without this work. That is
where your one-minute searches would come from. Add a speed test with fixed limits (for example 2 s for a
name, 2 s for a parcel, 5 s for a fact sheet).

## Step 5. Research the gaps, counting first

### The two you asked about

**Federal judgments: small, and already loaded.** The federal courts' own file has 430,832 money
judgments with an amount, 1984 to June 2026. All are stored and searchable.

| | Judgments | $30,000 or more |
|---|---:|---:|
| Last 20 years | 110,596 | 59,361 |
| Last 10 years | 36,319 | 21,485 |
| New each year (2023-2025) | 3,391 to 3,864 | |

Last 10 years by court state: NY 6,660, CA 4,268, IL 3,386, FL 2,426, NJ 2,398, PA 1,858, TX 1,622,
GA 951, MD 819, MI 750, WA 741, VA 629, OH 606. The state is the court's, not where the debtor owns land.

- **Verdict:** not a mega gap. Do not look for more. The weakness is use: the file has no debtor
  address, so match these by name and pull dockets only for the best ones.
- **Rule problem:** the court statistics site's robots.txt blocks scripts from this file, and the stored copy was
  fetched by a script during development. The next copy must be downloaded by a person (D7).

**Federal mortgages: two different things.**

| | Count | Name and address? | Verdict |
|---|---:|---|---|
| Home loans backed by FHA, VA or USDA, 2018-2025 | 14,927,633 (20% of 73,957,410) | neither | huge, but cannot be tied to a parcel |
| Apartment and care-home loans insured by HUD, active | 15,792 | address; owner for some | small, already stored |
| Rural rental loans, USDA | 13,933 | borrower, for most | small, already stored |

New federally backed home loans in 2025, by state: TX 167,336, FL 136,746, CA 90,371, GA 75,365, NC 71,105,
VA 58,568, OH 53,376, AZ 50,700 (highest of the 22 states checked).

Loading every county's anonymous loans would add about 67M rows and 15 GB, and net no equity. Skip it.

**A better federal list, already stored:** 234,018 SBA loans charged off as unpaid, $29.6 billion in
total, with borrower names and mostly with addresses. 41,604 date from the last ten years. Addresses are most
common in CA, TX, FL and NY. These are debts, not judgments, but an address makes them far easier to match.

### Where the mega gaps are

Shares are from `reports/US data coverage by item.md` (2026-12-22).

| Gap | We hold | US total | Share |
|---|---:|---:|---:|
| State court judgments, 2024 | about 180,000 | about 7.8M (rough) | about 2% |
| Mortgages, 2016-2025 | 4.09M | 89.7M | 4.6% |
| Mortgage releases, 2024 | 321,000 | about 7M (rough) | about 5% |
| Federal tax liens, 2016-2025 | 160,000 | 3.12M | 5% |
| Parcels with an owner name | 102.5M | 159.5M | 64% |

Mortgages and releases decide whether equity is real: outside the loaded counties, "no mortgage found"
means "we have no mortgage data".

### Research order

1. **Count what the finished loads already add.** Re-run the table above after step 4b. It costs nothing.
2. **Statewide bulk files and records requests** for judgments, mortgages and releases. One state file
   can beat hundreds of county sites.
3. **Paid statewide court data,** priced per judgment. Earlier quotes: SD $2,500 a year, ND $4,200,
   MN about $750 plus $150 a month, MD $2,775 plus $500 a month, WI $12,500 (D8).
4. **Missing owner names** in the largest states: CA, MI, PA, GA, KY, VA, MO and LA hold 57% of missing parcels.

**Rule for every idea:** before building, write down the number of records, the states, and whether it has
a name and an address. Fewer than 10,000 records, or no name, means skip unless it fills one specific need.

**Do not spend more time on free county sites one by one.** Three batches (528, 520 and 291 gaps, which may overlap) gave
3, 3 and 1 buildable. The inventory's "free, not built" counts (551 for deeds, 492 for mortgages, 800 for
judgments) are therefore far too high.

**Left out, because the site blocks us or its terms do:** publicsearch.us, searchiqs.com, Kofile CountyFusion,
CitiSen Portal (TN), LandWeb, Landex PA, Virginia district courts, Maryland case search. Also left out, because you
already said no: bankruptcy email notices, Florida's shared-login business files, SEC loan files.

## Decisions for you

| # | Question | Recommendation |
|---|---|---|
| D1 | Stop the 25 long recorder loads at 2016-12-11? | Yes. Saves 611,043 days of reading. Add older years later, county by county |
| D2 | May one session merge the branches in the order above, each when its checks pass? | Yes, and pause new source branches meanwhile |
| D3 | Reload the damaged sources, replacing what is stored? | Yes, but trace Douglas WA first |
| D4 | Delete the 4 sources held against their terms, and one copy of each duplicate? | Delete the 4. For duplicates, keep the more complete copy |
| D5 | What do the unclear notice-of-default and abstract-of-judgment codes mean (19 counties)? | Needs a short list from us to mark up. It blocks PR 299 |
| D6 | Where does the bigger index live? | A machine with about 200 GB, exporting to storage with no download fee (Cloudflare R2 is already supported). Price it first |
| D7 | Will you download the federal judgment file by hand each quarter, or ask the FJC for permission to script it? | Ask for permission; download by hand until they answer |
| D8 | Open the paid phase? | Not until step 5.1 shows what is still missing |

**Smaller ones still open (session):**

- Confirm deleting the 13 South Dakota District III sources, and one birth date stored from an Alaska court list.
- Drop the slow Clark and Pierce WA archive loads (about 4 hours per county-year)?
- Is a Georgia fi. fa. (a court's writ to collect) a judgment, a tax lien or its own type? It affects about 100,000 rows in three counties.
- Raise the wait to 2 seconds between requests on every source? It is kinder to the sites and slows every load.
- Washington's limit on commercial use of public lists (RCW 42.56.070(8)) needs a lawyer.

## What this plan could not confirm

- `loop_stops.md` is on no branch. Stops came from the newest messages of 19 sessions, so older ones may be missing.
- The 1,995 figure comes from matching source ids to `main`'s registry. The branch split is a text search for each id.
- Damaged-data counts are the sessions' own. Only the storage, index, match-job and federal counts were measured here.
- No search was timed for this plan.
