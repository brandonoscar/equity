# Weekly match: can it be switched on?

Read 2026-12-30, 6 PM ET. The match is off (`match.yml`, disabled Dec 28). Its next date would be
Monday, Jan 4, 5:13 AM ET.

**Answer today: not yet.** The four rehearsals below have not run, and three code changes are not merged.

## What switching on needs

| Step | Where it stands | Whose |
|---|---|---|
| Matcher starts, and reads each debt and parcel once | #468, open and not merged (needs #392 judged ready) | Brandon merges |
| A run with missing data keeps last week's result | #386, bugs being fixed | session 6, then Brandon |
| Strangers with one name stay two people | #381 and #357, bugs being fixed | session 6, then Brandon |
| Four rehearsals on stored data | not run: up to 40 GB, $3.60 | Brandon's yes |
| The six held runs below | finish the load, or accept the gap | Brandon accepts a gap |

Without #386 a run whose source is missing still replaces its last result, and nobody is told.

## The 85 runs

All 85 pass the made-up cases from start to finish. That proves the rules, not the data.

| Group | Runs | Which |
|---|---:|---|
| Finished on stored data on Dec 28, and every source is complete | 19 | AK, AZ-COCHISE, AZ-PIMA, CA, DE, LA-EBR, LA-LAFAYETTE, MD-PRINCE-GEORGES, NH, NJ-MONMOUTH, NV-WASHOE, PA-WASHINGTON, PR, RI, TX-BEXAR, TX-COLLIN, TX-REAL, TX-SABINE, VA-RICHMOND |
| Every source is complete, never finished with this code | 57 | the rest |
| Every source is complete, but GitHub's machine ran out of disk in December | 3 | FL, NY, TX-HARRIS |
| Would be held by #386 | 6 | below |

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

## The four rehearsals (nothing is stored)

| Run | Finishes? | What's missing | Confirmed: main → branch | Review: main → branch | 50 new matches read by hand | Minutes |
|---|---|---|---|---|---|---:|
| PA | | | | | | |
| NY, Westchester only | | | | | | |
| OH | | | | | | |
| TX-REAL | | | | | | |

There is no earlier PA, NY or Texas result in storage to compare with, and Ohio's is from Nov 23. So the
"before" is main's code on the same files.

## Dollars

Storage charges $0.09 a GB once the month's 250 GB are used. What's left of it this month is not known here.

| What | GB | At most |
|---|---:|---:|
| The four rehearsals | 38 | $3.60 |
| One full run of all 85 | about 270 | about $24 |
| Every week after that | about 270 | about $24 a week, $105 a month |
| The owner lookup, only if #400 is merged | 75, once | $6.80 |

The full run is #350's 255 GB plus about 15 GB for the lists this week's PR adds. The bankruptcy file is
the largest part: 9.8 GB, downloaded once on each of eight machines. GitHub's machines are free here.

## Minutes

- **All 85:** at most 11 hours. Eight machines work four at a time, and each stops after 5.5 hours. Runs
  it did not reach keep their old result.
- **Tightest machines:** the one that starts with NY, and the one from MS to NV. Each had 281 minutes of
  downloads at December's speed, before any matching. Downloads now take 48 files at a time, not 12;
  nobody has timed that on GitHub.
- **Last three Monday tries (Dec 7, 14, 21):** 5 of 78 runs finished each time. Of the rest, nearly all
  were cut off at the four-hour limit. On Dec 21 most had finished downloading within 30 minutes and
  then spent three hours or more matching.
- **Why, and the fix:** one name comparison met every debtor with every owner. #318, merged Dec 27,
  rewrote it. On a 4-core machine with 16 GB, matching alone then took 47 minutes for New York, 16 for
  Florida, 11 for Harris County, TX and under a minute for Alaska. No Monday run on GitHub has used it yet, so
  these minutes are the main thing the rehearsals check.

## If the four rehearsals pass

1. Merge the three changes above.
2. Switch the workflow on and start two small runs by hand: NH and AZ-PIMA (about 22 GB, $2).
3. Then NY alone, to see whether GitHub's disk is large enough.
4. Then all 85.

Switching it on also brings back the Monday schedule, so do step 2 on a day other than Monday.

## Not checked

- "Complete" means the load's own finish marker is in storage today. For the lists already on main it
  leans on #386's check of Dec 28, corrected for what finished since.
- Sizes are from storage's file list. Nothing was downloaded, so nothing here says the new matches are right.
