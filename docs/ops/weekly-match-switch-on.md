# Weekly match: can it be switched on?

Read 2026-12-30, 11:50 PM ET. The match is off (`match.yml`, switched off Dec 27, 10 PM ET). Its next date would be
Monday, Jan 4, 5:13 AM ET.

**Answer today: no. Leave it off on Jan 4.** Four runs were rehearsed on stored data on Dec 30, and only
Westchester, NY is ready. As the code stands, Pennsylvania and Ohio run out of memory, and too many of the
new Pennsylvania and Texas matches read by hand were wrong. Four fixes come first (below).

## What switching on needs

| Step | Where it stands | Whose |
|---|---|---|
| 266 more debt lists and 107 more owner lists, each debt read once | #468, open; it contains #392. `main` starts without it, but #353 merged alone would stop every run | Brandon merges |
| A run with missing data is held, not published | #386, open | session 6, then Brandon |
| Strangers with one name stay two people | #381, open; it contains #357 | session 6, then Brandon |
| Four rehearsals on stored data | done Dec 30: 1 of 4 ready | four fixes, then rehearse PA, OH and TX-REAL again |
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

## The four rehearsals (nothing was stored)

Run on Dec 30 by another session on a 15 GB machine; GitHub's have 16. "Before" is `main` (43216de3).
"After" is #468 (ef8ae9fa) with #386 and #381, the code that would be switched on.

| | PA | NY, Westchester only | OH | TX-REAL |
|---|---:|---:|---:|---:|
| **Ready?** | **no** | **yes** | **no** | **no** |
| Finishes as the code stands | no (`main` does) | yes | no (nor does `main`) | yes |
| Confirmed debts, before → after | 90,833 → 111,063 | 38,040 → 37,978 | 61,149 → 60,257 | 1,753 → 26,347 |
| Debts to review, before → after | 36,941 → 35,830 | 69,479 → 57,584 | 24,902 → 23,432 | 8,328 → 15,159 |
| New matches read by hand: right / wrong / can't tell | 17 / 10 / 23 | 0 / 0 / 16 | 24 / 1 / 25 | 47 / 3 / 0 |
| Matching minutes, before → after | 20 → 10* | 20 → 19 | 6* → 5* | 13 → 10 |
| Download minutes | 30 | 4 | 51 | under 1, most files were already there |
| Temp disk at most | 3.0 GB | 0 | 0 | 0.2 GB |
| Lists read as empty | 2 | 0 of the 21 downloaded | 0 | 0 |
| Cost | $0.78 | $0.57 | $0.50 | under $0.01 |

*Finished only after each list's small files were packed into one. Pennsylvania's "before" used the unpacked
files, so its two times can't be compared.

A run is not ready if it doesn't finish, or if more than 2 of 50 new matches are wrong. Westchester had only 16
new matches, all for review.

### Fix before switching on

1. **Memory (PA, OH).** Court lists are stored as one small file per day. The match opens them all each time it
   reads a list, and was stopped at about 13 GB. Packing each list into one file after the download let both
   finish, with no change to the matching.
2. **Properties already sold (PA).** 3,252 of about 20,000 newly confirmed debts are on properties listed as
   already sold at a tax sale. All 10 wrong matches were of this kind.
3. **Public bodies (TX, OH).** County trustees, housing authorities and land banks still get through. They are few
   debts, but about 40 to 50% of the confirmed match rows.
4. **The hold (OH).** #386 would hold Ohio's first run for the wrong reason: the old stored result doesn't say
   which list each match came from.

### Not tested

- New York City, the local rolls and a few upstate lists. So Westchester's yes is not a yes for the NY run.
- Download time on GitHub's machines. With a 150-minute limit it is still a risk for PA and OH.
- The 5 PA and 3 OH lists added to #468 after the rehearsals began.
- What `main` gained since 43216de3, such as the new name rules (#384), and the other 81 runs.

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
- **PA and OH have too many files, not too much data:** about 218,000 for PA and 307,000 for OH, against
  about 3,000 for a run like Colorado. They took 30 and 51 minutes to download on a session's machine.
- **Last three Monday tries (Dec 7, 14, 21):** 5 of 78 runs finished each time. Of the rest, nearly all
  were cut off at the four-hour limit. On Dec 21 most had finished downloading within 30 minutes and
  then spent three hours or more matching.
- **Why, and the fix:** one name comparison met every debtor with every owner. #318, merged Dec 27,
  rewrote it. On a 4-core machine with 16 GB, matching alone then took 47 minutes for New York, 16 for
  Florida, 11 for Harris County, TX and under a minute for Alaska. No Monday run on GitHub has used it yet.

## Once the four fixes are in and PA, OH and TX-REAL pass again

1. Merge #381, then #386 after pointing it at `main` (it points at #381's branch now), then #468.
2. On a Tuesday, switch the workflow on and start two small runs by hand: NH and AZ-PIMA (about 22 GB, $2).
   **This publishes: it replaces their stored results and there is no undo.**
3. Then NY alone (about 39 GB, $3.50), also published, to see whether GitHub's disk is large enough and the
   download is fast enough.
4. Then all 85, by leaving the workflow on for Monday (about $24).

**Switching it on also brings back the Monday schedule.** All 85 start by themselves the next Monday at
5:13 AM ET, whether or not steps 2 and 3 went well. Switch it off again by Sunday night if they didn't.

## Not checked

- The rehearsal numbers are the other session's report. They were not run a second time.
- "Complete" means the load's own finish marker is in storage today. For the lists already on `main` it
  leans on #386's check of Dec 28, corrected for what finished since.
- Sizes and file counts for runs that were not rehearsed come from storage's file list.
