# Weekly match: can it be switched on?

Read 2026-12-30, 6 PM ET. The match is off (`match.yml`, switched off Dec 27, 10 PM ET). Its next date would be
Monday, Jan 4, 5:13 AM ET.

**Answer today: not yet.** The four rehearsals below have not run, and three PRs are not merged.

## What switching on needs

| Step | Where it stands | Whose |
|---|---|---|
| 266 more debt lists and 107 more owner lists, each debt read once | #468, open; it contains #392. `main` starts without it, but #353 merged alone would stop every run | Brandon merges |
| A run with missing data is held, not published | #386, open | session 6, then Brandon |
| Strangers with one name stay two people | #381, open; it contains #357 | session 6, then Brandon |
| Four rehearsals on stored data | not run: up to 40 GB, $3.60 | Brandon's yes |
| The six held runs below | finish the load, or accept the gap | Brandon accepts a gap |

Without #386 a run whose source is missing still replaces its last result. The job stays green and names
the source only in its log. "Held" keeps the last result, but only about 7 of the 85 runs have one (NH, NJ,
LA-EBR, AZ-PIMA, AZ-COCHISE, PA-ALLEGHENY, OH). For the rest it means there is still no result.

## The 85 runs

All 85 pass the made-up cases from start to finish. That proves the rules, not the data.

| Group | Runs | Which |
|---|---:|---|
| Finished on stored data on Dec 28 with an earlier mix of these PRs, and every source is complete | 19 | AK, AZ-COCHISE, AZ-PIMA, CA, DE, LA-EBR, LA-LAFAYETTE, MD-PRINCE-GEORGES, NH, NJ-MONMOUTH, NV-WASHOE, PA-WASHINGTON, PR, RI, TX-BEXAR, TX-COLLIN, TX-REAL, TX-SABINE, VA-RICHMOND |
| Every source is complete, never finished as a whole with this code | 57 | the rest |
| Every source is complete, but GitHub's machine ran out of disk in December | 3 | FL, NY, TX-HARRIS |
| Would be held by #386 for a missing source | 6 | below |

The disk problem has a fix on main (#318) that was measured on one session's machine, never on GitHub.

### Held today: 6 runs, down from 11 on Dec 28

| Run | Source | What it needs |
|---|---|---|
| MT | `co.saguache`, `wy.albany`, `wy.lincoln` (`.delinquent_taxes`) | the loads to finish |
| NC | `nc.craven.parcels` | not stored; on Dec 28 one range timed out |
| PA | `pa.york.civil_judgments`; `pa.sullivan.parcels` | York's load to finish; Sullivan's site refuses the plan |
| SD | `sd.moody.parcels`, `sd.roberts.parcels` | the same service refuses the plan |
| TX-DENTON | `tx.denton.county_civil_judgments` | the load to finish |
| UT | `ut.utah.recorder_index` | **never finishes: its site is paused.** Accept the gap, or UT is held every week |

GA, IA, NV-COUNTIES, OH and TX-COUNTIES were held on Dec 28 and are complete now.

**Six is the least.** #386 also holds a run whose matches fall by more than half. The new rules drop some
matches on purpose, so the first run of the 7 with a stored result may be held too. Someone then reads
why and releases it, and `match.yml` has no box for that yet (#386 gives the line).

## The four rehearsals (nothing is stored)

"Branch" is #468, #386 and #381 together, the code that would be switched on. On made-up cases the three
work together.

| Run | Finishes? | What's missing | Confirmed: main → branch | Review: main → branch | 50 new matches read by hand | Minutes |
|---|---|---|---|---|---|---:|
| PA | **no with the branch: out of memory, twice** (yes on `main`) | | 90,833 debts → none | 36,941 debts → none | none to read | 20 → none |
| NY, Westchester only | yes | NYC, the local rolls and some upstate lists were left out, so this does not show the full NY run finishes | 38,040 → 37,978 debts | 69,479 → 57,584 debts | only 16 were new, all for review; none looked wrong | 20 → 19 |
| OH | **no: out of memory on `main` and on the branch** | | | | | |
| TX-REAL | yes | | | | | 13 → 10 |

There is no earlier PA, NY or Texas result in storage to compare with, and Ohio's is from Nov 23. So the
"before" is main's code on the same files.

## Dollars

Storage charges $0.09 a GB once the month's 250 GB are used. What's left of it this month is not known here.

| What | GB | At most |
|---|---:|---:|
| The four rehearsals, on one machine | 21 | $1.90 spent |
| One full run of all 85 | about 270 | about $24 |
| Every week after that | about 270 | about $24 a week, $97 to $122 a month |
| The owner lookup, only if #400 is merged | 75, once | $6.80 |

The full run is #350's 255 GB plus about 15 GB for the lists this week's PR adds. The bankruptcy file is
the largest part: 9.8 GB, downloaded once on each of eight machines. GitHub's machines are free here.

## Minutes

- **All 85:** at most 11 hours. Eight machines work four at a time, and each stops after 5.5 hours. Runs
  it did not reach keep their old result.
- **Tightest machines:** the one that starts with NY, and the one from MS to NV. Each had 281 minutes of
  downloads at December's speed, before any matching. Downloads now take 48 files at a time, not 12;
  nobody has timed that on GitHub.
- **Each run also stops at 150 minutes, download included.** At December's download speed NY (211), IN
  (169) and FL (141, plus 16 to match) would not finish, and nothing would be stored for them.
- **PA and OH are the worst for download time, because of how many files they have, not their size.** Their
  court lists are stored one small file per day and table: about 218,000 files for PA and 307,000 for OH,
  against about 3,000 for a run like Colorado. OH's took 51 minutes to download in the rehearsal, on a session's machine. Until those files
  are combined, or the limit is raised, expect both to be cut off.
- **Last three Monday tries (Dec 7, 14, 21):** 5 of 78 runs finished each time. Of the rest, nearly all
  were cut off at the four-hour limit. On Dec 21 most had finished downloading within 30 minutes and
  then spent three hours or more matching.
- **Why, and the fix:** one name comparison met every debtor with every owner. #318, merged Dec 27,
  rewrote it. On a 4-core machine with 16 GB, matching alone then took 47 minutes for New York, 16 for
  Florida, 11 for Harris County, TX and under a minute for Alaska. No Monday run on GitHub has used it yet, so
  these minutes are the main thing the rehearsals check.

## If the four rehearsals pass

1. Merge #381, then #386 after pointing it at `main` (it points at #381's branch now), then #468.
2. On a Tuesday, switch the workflow on and start two small runs by hand: NH and AZ-PIMA (about 22 GB, $2).
   **This publishes: it replaces their stored results and there is no undo.**
3. Then NY alone (about 39 GB, $3.50), also published, to see whether GitHub's disk is large enough and the
   download is fast enough.
4. Then all 85, by leaving the workflow on for Monday (about $24).

**Switching it on also brings back the Monday schedule.** All 85 start by themselves the next Monday at
5:13 AM ET, whether or not steps 2 and 3 went well. Switch it off again by Sunday night if they didn't.

## Not checked

- "Complete" means the load's own finish marker is in storage today. For the lists already on main it
  leans on #386's check of Dec 28, corrected for what finished since.
- Sizes are from storage's file list. Nothing was downloaded, so nothing here says the new matches are right.
