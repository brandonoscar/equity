# Weekly match: can it be switched on?

Read 2027-01-01, 1:00 AM ET. The match is off (`match.yml`, switched off Dec 27). Its next date would be
Monday, Jan 4, 5:13 AM ET.

**Answer today: no. Leave it off on Jan 4.** Switched on now, all 85 runs would download their lists, up to
$23 each Monday, then stop with nothing stored: `main` needs an owner lookup that has never been built (#400, in
`main` since #493). In the second test nobody found a wrong match in Ohio, one Texas run (TX-REAL) or Baton Rouge
(LA-EBR). Pennsylvania failed: 12 of the 50 matches read by hand were wrong.

## What switching on needs, in order

| Step | Where it stands | Whose |
|---|---|---|
| 1. Merge the match lists (#468), then the fixes built on it: #503 memory, #504 sold at tax sale, #505 public bodies | all open. #468 brings in #361, #392 and #418 | owner's yes |
| 2. Merge #500, so Ohio's first run isn't held by mistake | open | owner's yes |
| 3. Merge the owner check (#531): a debt that names a property goes to review when today's owner is someone else | open, not run on stored data yet | owner's yes |
| 4. Test Pennsylvania again, with 1 to 3 in | waits for 3 | |
| 5. Build the owner lookup once, for every run | 75 to 90 GB, $6.80 to $8.10, and it is stored | owner's yes |
| 6. Three runs still held for missing data | below | owner accepts a gap, or waits |

**In step 1, point #503, #504 and #505 at `main` once #468 is in.** They are based on #468's branch, and this
repo keeps a merged branch. Merged without that, they go into the old branch: GitHub says "merged" and `main`
doesn't have them.

Done since Dec 30: the hold on a run with missing data (#386), and keeping strangers with one name apart (#381,
#357), are in `main` through #493. "Held" keeps the last stored result, but only 7 of the 85 runs have one
(NH, NJ, LA-EBR, AZ-PIMA, AZ-COCHISE, PA-ALLEGHENY, OH). For the rest it means there is still no result.

## The 85 runs

All 85 pass the made-up cases from start to finish. That proves the rules, not the data.

| Group | Runs | Which |
|---|---:|---|
| Tested on stored data with the fixes, no wrong match found | 3 | OH, TX-REAL, LA-EBR |
| Tested with the fixes, too many wrong | 1 | PA |
| Finished on stored data on Dec 28 with an earlier mix of these PRs | 17 | AK, AZ-COCHISE, AZ-PIMA, CA, DE, LA-LAFAYETTE, MD-PRINCE-GEORGES, NH, NJ-MONMOUTH, NV-WASHOE, PA-WASHINGTON, PR, RI, TX-BEXAR, TX-COLLIN, TX-SABINE, VA-RICHMOND |
| Hit the matcher's 30 GB temp disk limit in December; fixed by #318, not tried on GitHub since | 3 | FL, NY, TX-HARRIS |
| Held for a missing source | 3 | MT, TX-DENTON, UT |
| Never finished as a whole with this code | 58 | the rest |

### Held today: 3 runs, down from 6 on Dec 30 and 11 on Dec 28

| Run | Source | What it needs |
|---|---|---|
| MT | `co.saguache.delinquent_taxes` | paused, with nothing to load before 2027-06-16. Someone then has to lift the pause and load it. Accept the gap, or MT is held until that's done |
| MT | `wy.lincoln.delinquent_taxes` | the load to finish; its reader was fixed on Dec 31 (#487) |
| TX-DENTON | `tx.denton.county_civil_judgments` | 3,519 of 3,520 days stored. The court's site cuts off the last one. Accept the gap, or it is held every week |
| UT | `ut.utah.recorder_index` | its site is paused, so it never finishes. Accept the gap, or UT is held every week |

NC, PA and SD were held on Dec 30 and are complete now. A gap is accepted by one line in `config/match_gate.yaml`.

**Three is the least.** A run is also held when its matches fall by more than half, and the new rules drop some on
purpose, so the first run of the 7 with a stored result may be held too. `match.yml` has no box to release one.

**One bad owner list can hold nearly all 85.** If a list never got into the owner lookup, every run that doesn't
read that list itself is held. Accepting a gap in `config/match_gate.yaml` doesn't lift this hold.

## Second test, Dec 31: with #468, #503, #504 and #505

| | PA | OH | TX-REAL | LA-EBR |
|---|---:|---:|---:|---:|
| Matches read by hand: right / wrong / can't tell | 36 / 12 / 2 | 28 / 0 / 2 | 30 / 0 / 0 | 50 / 0 / 0 |
| Confirmed debts where the debtor is not on today's roll | 19,407 of 106,677 | 1,906 of 59,339 | 468 of 26,653 | 5 of 4,496 |

All 12 wrong ones are debts tied to a property whose owner has changed since. Most come from Philadelphia's tax
list, which is from January 2022. Step 3 is the fix. No wrong match in 30 still leaves room for about 1 in 10.
These were drawn from all confirmed matches, so they can't be compared with the first test's new matches. The
second row is an upper estimate: a misspelled name looks like a new owner. The owner check would move about as
many debts to review as that row shows, including some that are right, such as a debt in a spouse's name.

## First test, Dec 30, before the fixes (nothing was stored)

Run on Dec 30 by another session on a 15 GB machine; GitHub's have 16. "Before" is `main` (43216de3).
"After" is #468 (ef8ae9fa) with #386 and #381, the code that would be switched on.

| | PA | NY, Westchester only | OH | TX-REAL |
|---|---:|---:|---:|---:|
| **Ready?** | **no** | not shown | **no** | **no** |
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
new matches and nobody could tell on any of them, so nothing was proven wrong and nothing was proven right.

### Not tested

- New York City, the local rolls and a few upstate lists. So Westchester says little about the NY run.
- Download time on GitHub's machines. With a 150-minute limit it is still a risk for PA and OH.
- The other 81 runs with today's code.
- The owner lookup, the owner check and the fixes all together, on any run.

## Dollars

Storage charges $0.09 a GB once the month's 250 GB are used. What's left of it this month is not known here.

| What | GB | At most |
|---|---:|---:|
| The Dec 30 test | 21 | $1.90 spent |
| One full run of all 85, with #468 | about 270 | about $24 |
| Every week after that | about 270 | about $24 a week, $97 to $122 a month |
| The owner lookup, needed once before the first run | 75 to 90 | $6.80 to $8.10 |
| Its upkeep | 5 to 9 | $0.40 to $0.80 a week |

**From today to the end of the first full run: about $36 to $38**, plus the Pennsylvania retest. That is the lookup,
the two small runs, NY, and all 85 once.

The full run is #350's 255 GB plus about 15 GB for the lists #468 adds. The lookup measured 75 GB before #468, so
90 is the most it could be with it. The weekly upkeep comes on top of the monthly figure. The bankruptcy file is
the largest part: 9.8 GB, downloaded once on each of eight machines. GitHub's machines are free here.

## Minutes

- **All 85:** at most 11 hours. Eight machines work four at a time, and each stops after 5.5 hours. Runs
  it did not reach keep their old result.
- **Tightest machines:** the one that starts with NY, and the one from MS to NV. Each had 281 minutes of
  downloads at December's speed, before any matching. Downloads now take 48 files at a time, not 12;
  nobody has timed that on GitHub.
- **Each run also stops at 150 minutes, download included.** At December's download speed NY (211), IN
  (169) and FL (141, plus 16 to match) would not finish, and nothing would be stored for them.
- **PA and OH have too many files, not too much data:** about 219,000 for PA and 308,000 for OH, against
  about 3,000 for a run like Colorado. They took 30 and 51 minutes to download on a session's machine.
- **Last three Monday tries (Dec 7, 14, 21):** 5 of 78 runs finished each time. Of the rest, nearly all
  were cut off at the four-hour limit. On Dec 21 most had finished downloading within 30 minutes and
  then spent three hours or more matching.
- **Why, and the fix:** one name comparison met every debtor with every owner. #318, merged Dec 27,
  rewrote it. On a 4-core machine with 16 GB, matching alone then took 47 minutes for New York, 16 for
  Florida, 11 for Harris County, TX and under a minute for Alaska. No Monday run on GitHub has used it yet.

## Once the six steps are done

1. **Copy the stored results of NH and AZ-PIMA first.** The next step is the first time everything runs together,
   and it publishes: it replaces what is stored, with no undo in the matcher.
2. On a Tuesday, switch the workflow on and start those two by hand (about 22 GB, $2). Either may be held, as
   above, and then its old result stays.
3. Then NY alone (about 39 GB, $3.50), also published, to see whether GitHub's disk is large enough and the
   download is fast enough.
4. Then all 85, by leaving the workflow on for Monday (about $24).

**Switching it on also brings back the Monday schedule.** All 85 start by themselves the next Monday at
5:13 AM ET, whether or not the small runs went well. Switch it off again by Sunday night if they didn't.

## Not checked

- The test numbers are the report of the session that ran them. They were not run a second time.
- "Complete" means the load's own finish marker is in storage, looked up on Dec 31 for every list the 85 runs
  read. The hold check also compares row counts, which needs the files.
- Sizes and file counts for runs that were not rehearsed come from storage's file list.
