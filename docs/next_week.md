# Next week's queue

Forty jobs, ranked, written 28 December 2026 about 23:00 UTC. Planning only: writing this merged nothing, started nothing
and changed no stored data.

**How to read the claims.** Five reviewers each checked one area of the code, the open pull requests and storage. File and
line references were checked against main at `ba361158`. Numbers quoted from a pull request were not measured again.
Hours are rough guesses. How many leads each job adds was not measured, because no match was run.

**Rules for every job.** Merge, load, replace, publish or pay only after Brandon's yes, named in the job. Work on your own
branch. Use made-up names in tests. No AI in the product. Public, free sources that allow it. Contact nobody. Before
starting, check that no open pull request or session already has the job: this list ages fast.

**Changed since it was written** (checked 29 December, 00:10 UTC). PRs 371 and 356 are merged, so skip them below. New pull
requests already cover part of some jobs, judging by their titles only: 419 (job 6), 416 (jobs 12 and 29), 417 (job 17)
and 418 (job 29). Merge 414 with 402, and 415 with 404: each says it fixes the other.

## Do these first

1. **The test queue is jammed.** At 22:45 UTC, 47 runs were waiting on GitHub. The last finished test run on main started
   at 09:22 UTC, and at least 15 merges have gone in since. (Job 1)
2. **Federal court filings are being missed.** Each court feed shows about 24 hours. The refresh reads the feeds last, and
   some runs end before reaching them. (Job 4)
3. **The weekly match is off.** Its last full try, on 21 December, finished 5 of 78 state jobs. (Jobs 5, 6 and 7)
4. **There is no second copy of the data.** The backup has never run. (Job 8)
5. **Every judgment would grade F** once the action gate is switched on, because no state's licence rule is set. (Job 9)

## Order of work

Two jobs in the same round never edit the same file. That was checked by a script against the file lists below. Finish a
round before starting a job from the next one, unless the job's "waits on" line is already met and nobody running shares
its files. Merging an existing pull request can still touch more files than its job lists.

| Round | Jobs that can run side by side | Rough hours |
|---|---|---|
| 1 | 1, 4, 5, 6, 8, 9, 10, 14 | 34 |
| 2 | 2, 3, 7, 11, 13, 17, 18, 20 | 42 |
| 3 | 12, 15, 19, 22, 23, 24, 28, 31 | 39 |
| 4 | 16, 25, 30, 32, 34, 36, 37, 38 | 35 |
| 5 | 21, 26, 35, 40 | 24 |
| 6 | 27, 29 | 12 |
| 7 | 33 | 4 |
| 8 | 39 | 5 |

Total: about 195 session hours. Rounds 6 to 8 are short because those jobs all edit the matcher's main file, `resolve.py`.
Job 13 makes that wait shorter for later work.

## What needs Brandon

| Job | His yes |
|---|---|
| 1 | Merge PRs 371, 405, 406, 408, 409 and 389 (389 changes protected files). Cancel test runs that a newer commit has made pointless. |
| 2 | A change to .github/workflows/ci.yml (protected). |
| 3 | Merge PRs 401, 410, 411, 374, 383, 407, 385 and 299. Close 359 and 302. |
| 4 | Merging a change to a protected workflow file. |
| 5 | Merge PRs 338, 381, 386, 400, 361, 391, 392, 353, 393, 384 and 390. Close 357. One line in the protected match.yml. |
| 6 | Which missing sources are acceptable for now. Only Brandon adds a line to config/match_gate.yaml. |
| 7 | 1) Build the owner lookup: 75.4 GB, about $6.80. 2) A first full run: about 255 GB, about $23. 3) Which unfinished sources may be missing, listed in config/match_gate.yaml. 4) Turning match.yml on, which also restarts the Monday 10:13 UTC schedule. |
| 8 | Brandon opens the Backblaze account and bucket, adds the three secrets and two variables named at the top of backup.yml, and confirms the one-time $35 download limit plus the monthly storage bill (not measured). |
| 10 | Merge PRs 331, 354, 394, 399, 402, 397, 339, 355, 358, 388, 403, 404, 398, 373, 368, 380, 396 and 412. Close 360, 378 and 379. Choose whether a judgment tied to a payoff by names alone reads 'paid' or 'maybe paid'. |
| 12 | Whether a dismissed or written-off debt counts as closed (PR 403 ships both as 'no'). |
| 15 | One made-up lock file written to the real storage and removed, and lines in two protected workflow files. |
| 16 | Turning the switch on, and the workflow lines written in PR 410. |
| 18 | Only for the later publish; the code needs none |
| 19 | Publishing a new shared index: one 34 GB pull (about $3 past the monthly allowance), the new parts uploaded, and the old copy kept beside it (about $0.72 a month) |
| 20 | Replacing stored ny.nyc.acris.real and ny.nyc.tax_lien_sale. Adding the 70 skipped document ranges. How notices of one tax are counted. How a sold tax lien ranks: 'not decided' or first. |
| 21 | Unfreezing the lists, and merging the workflow change. |
| 24 | Trey or Brandon approves each state's years, line by line, with the statute open; Brandon approves the edit to the protected file |
| 25 | The rule itself, review only (PR 338, decision 4). Whether a debtor in a judgment with several debtors counts; that also decides if Volusia, Indian River and Osceola FL can be read. |
| 26 | Yes to show leads from an index that is still loading, with the covered dates printed on each lead. |
| 30 | Brandon supplies the lists; the code needs no approval |
| 31 | Replacing the listed days in storage, as docs/stored_damage.md asks. |
| 33 | Moving existing automatic company matches down to review (PR 390 asks for this). |
| 34 | About an hour of Brandon's or Trey's time to confirm the unclear cases. |
| 36 | Every state value: Trey or Brandon signs each rule. config/sol.yaml is a protected file. |
| 37 | About 14.6 GB of downloads, about $1.30 at 9 cents a GB. |
| 38 | The 977 confident corrections, then uploading each retyped county. |
| 39 | Letting the day check stop a live load. Printing what it would refuse needs no stop. |

Two settings only he can change: opening the backup storage account (job 8), and protecting main on GitHub so nothing merges
untested. Protect main after job 1, or the slow queue would stop everything.

## The forty jobs

"Usage" is how much of the plan's allowance a job is likely to need. "Normal limits" says whether it is still worth doing
once the double allowance ends.

| # | Job | Usage | Normal limits | Round |
|---|---|---|---|---|
| 1 | Unblock the test queue and stop reading barred sites (merge waves 1 and 2) | small | yes | 1 |
| 2 | Get one finished test run on main, and keep main's runs from being cancelled | small | yes | 2 |
| 3 | Land the data-loss fixes (merge wave 3) | medium | yes | 2 |
| 4 | Read the federal court feeds first, so bankruptcy filings stop being lost | small | yes | 1 |
| 5 | Combine, test and land the weekly match changes (merge wave 4) | medium | yes | 1 |
| 6 | Fix the unfinished loads that would hold 11 weekly match runs | medium | yes | 1 |
| 7 | Switch the weekly match back on and run it once for every state | medium | yes | 2 |
| 8 | Run the first backup and prove one source can be put back | small | yes | 1 |
| 9 | Stop grading every judgment F because no state licence is set | small | yes | 1 |
| 10 | Combine, test and land the paid-debt, lien-order and search changes (waves 5 and 6) | large | yes | 1 |
| 11 | Run the death check, action gate and saved searches after every match | medium | yes | 2 |
| 12 | Close paid debts, drop city debtors and fix run dates | medium | yes | 3 |
| 13 | Move the matcher's county lists out of its one big file | medium | yes | 2 |
| 14 | Show what is owed today, and stop the payoff code from crashing the packet | small | yes | 1 |
| 15 | Turn on the loader locks and one loader per website | medium | yes | 3 |
| 16 | Add the missing recent weeks to 198 finished county indexes | medium | yes | 4 |
| 17 | Read the 92 stored tax debt lists no weekly run reads | medium | yes | 2 |
| 18 | Make a pull of the shared search finish with leads ready | medium | yes | 2 |
| 19 | Put the 1.88 million missing judgments into the shared search | large | yes | 3 |
| 20 | Reload New York City property records with the fixes already built | large | yes | 2 |
| 21 | Bring back the 850 frozen lists, and give the refresh enough room for them | medium | yes | 5 |
| 22 | Fill the court, case number and other blanks in the buyer's sheet | medium | yes | 3 |
| 23 | Count a judgment's deadline from the day it was entered | medium | yes | 3 |
| 24 | Get the judgment time limits confirmed for the eight blank buyer states | small | yes | 3 |
| 25 | Find people by full name in the county where they were sued | medium | yes | 4 |
| 26 | Use county judgment indexes that are only partly loaded | medium | yes | 5 |
| 27 | Register 13 finished county record indexes that nothing can read | medium | yes | 6 |
| 28 | Join the new owner lists to the tax debts that were waiting for them | small | yes | 3 |
| 29 | Settle the parcel numbers that still do not line up | medium | yes | 6 |
| 30 | Keep protected and do-not-contact names out of the buyer's files | small | yes | 4 |
| 31 | Put the full days back in six Oregon counties, Falls TX and Missoula MT | small | yes | 3 |
| 32 | Say 'not checked' instead of 'no' on death, homestead and tax | small | yes | 4 |
| 33 | Use the new name, company and vacated-judgment rules in the matcher | medium | yes | 7 |
| 34 | Check 200 new matches by hand and turn them into permanent tests | medium | yes | 4 |
| 35 | Print payoffs and lien order in the reports Brandon reads | small | yes | 5 |
| 36 | Stop calling revivable Ohio judgments expired | small | yes | 4 |
| 37 | Mark judgments where a payoff would never show | medium | yes | 4 |
| 38 | Apply corrected document types to records already stored | medium | only if spare | 4 |
| 39 | Turn on the impossible-date and odd-day checks, warning only | medium | only if spare | 8 |
| 40 | Walk 25 real judgments from search to a buyer's file | medium | yes | 5 |

### 1. Unblock the test queue and stop reading barred sites (merge waves 1 and 2)

**What he gets:** Pull requests get a test answer much sooner, and the loader stops visiting sites whose rules bar it.  
**Why it has to be done:** Every other pull request waits in this queue.  
**Waits on:** Nothing.  
**Needs his yes:** Merge PRs 371, 405, 406, 408, 409 and 389 (389 changes protected files). Cancel test runs that a newer commit has made pointless.  
**Size:** about 2 hours, small usage  
**Files:** no new files; lands PR 389

**Checked:**

- gh api actions/runs, 2026-12-28 22:32 UTC: all 20 running jobs were ci jobs; 206 more ci jobs and all 18 county loading jobs were waiting. The loading run was created at 18:30
- Seven successful ci runs sampled: each of the two test jobs took 55 to 105 minutes; single jobs waited up to 155 minutes
- PR 389 - runs tests on every core: 42 min 54 s on 4 workers on a busy machine; its time on GitHub is not measured
- gh api refresh.yml runs: no scheduled refresh has started since 00:56 UTC on 28 December, though it is set for every 6 hours; cause not found
- main .github/workflows/lake.yml:69 - loading may use 20 jobs at once, the same number seen running

**Brief:** First merge the five site pauses, 371, 405, 406, 408, 409, in that order. Count waiting and running jobs again first, because the queue may have drained. Review PR 389 line by line for any weakened check, floor or skipped test; its text says there is none. With Brandon's yes, cancel waiting runs only for commits that are no longer a branch's head or for branches about to be updated. Let PR 389's own run finish and compare its two test jobs with the 55 to 105 minutes before. If it is not clearly faster, stop and report. After merging, check that the pages job filled the coverage-pages branch, since that job has never run. Then see whether the loader's jobs started. Leave the loader's workflow file alone.

### 2. Get one finished test run on main, and keep main's runs from being cancelled

**What he gets:** You know main works after today's merges, and each later merge gets its own answer.  
**Why it has to be done:** Everything new is built on main, and nobody has seen it pass since this morning.  
**Waits on:** Job 1.  
**Needs his yes:** A change to .github/workflows/ci.yml (protected).  
**Size:** about 2 hours, small usage  
**Files:** `.github/workflows/ci.yml`

**Checked:**

- gh api ci.yml runs?branch=main: the last finished run is ff9f50d8, created 09:22 UTC on 2026-12-28; of the 16 runs on main created after it, 14 were cancelled and 2 were still waiting
- git rev-list --first-parent ff9f50d8..main: 15 merges since, 567 files changed
- main .github/workflows/ci.yml:14-16 - a new push to main cancels the run before it

**Brief:** Check first whether a main run has finished since 09:22 UTC on 28 December. If not, run make check on a clean copy of main and keep the result. Fix any failure on its own branch, starting with a test that shows it. Then change the concurrency rule so a push to main no longer cancels the run before it, while pull requests still cancel their own older runs. GitHub keeps only one waiting run per group, so give main's runs a group per commit. Run actionlint. Prove it with two merges close together: both runs must finish. Do not touch the test list or any floor.

### 3. Land the data-loss fixes (merge wave 3)

**What he gets:** The loaders stop reading sites that bar them, and two loaders can no longer overwrite each other's days.  
**Why it has to be done:** The pauses follow your own rule, and lost days are silent.  
**Waits on:** Job 1.  
**Needs his yes:** Merge PRs 401, 410, 411, 374, 383, 407, 385 and 299. Close 359 and 302.  
**Size:** about 5 hours, medium usage  
**Files:** no new files; resolves src/equity/lake.py on the branches of PRs 401 and 411

**Checked:**

- PRs 371, 405, 406, 408, 409 - 56 sources named in config/paused_sources.yaml at the end of the stack
- PR 401 - in made-up histories a stored fetch was lost or replaced in 94% on main and none with the fix; not tried on the real bucket
- merge_order.json - 401 conflicts with 371 in src/equity/lake.py, and 411 with 410 in the same file

**Brief:** Refetch every branch, since heads move, and merge in the order listed for wave 3. Change each PR's base to main first and use merge commits. In lake.py keep both PR 371's paused check and PR 401's upload rules; PR 411's text says which lines must survive. Run the tests of each PR you had to resolve, then wait for CI. Leave the county top-ups, the website lease and the day-shape check off: jobs 15, 16 and 39 turn them on. Stop at any conflict in meaning rather than text, and report it.

### 4. Read the federal court feeds first, so bankruptcy filings stop being lost

**What he gets:** New bankruptcy filings and orders are read several times a day whatever else is slow. Today the 104 court feeds wait behind county lists, and what a feed drops before we read it cannot be read from the feed again.  
**Why it has to be done:** A feed holds only about 24 hours, so every missed day is a permanent hole in the bankruptcy check on every lead.  
**Waits on:** Nothing. Land it before job 3.  
**Needs his yes:** Merging a change to a protected workflow file.  
**Size:** about 3 hours, small usage  
**Files:** `.github/workflows/refresh.yml`, `src/equity/refresh.py`, `config/alarms.yaml`, `src/equity/alarms.py`, `tests/test_refresh.py`, `tests/test_alarms.py`

**Checked:**

- src/equity/adapters/federal/ecf_rss.py:4 - each feed covers roughly the last 24 hours, so history comes from polling
- Stored poll times of all 104 feeds, read 2026-12-28 22:45 UTC: all 104 have gaps over 25 hours since Dec 3, 658 gaps in all; one ran about 186 hours from Dec 15 (from midday Dec 15 to Dec 22 every refresh run was cancelled but one, which failed). 80 feeds were then more than 24 hours past their last poll
- Refresh run 52198534110 (Dec 28 00:56 UTC): builds began 01:28, the first court feed began 02:37, and 80 of 104 feeds were not read. Run 52111020560 read none
- src/equity/lake.py:48 and :700 - builds are ordered by state prefix and 'us.' is not in the list, so feeds come last; .github/workflows/refresh.yml 'refresh' step puts feeds and lists in one 50-minute lane

**Brief:** First step: list the poll times in each us.*.rss/_state.json in storage and reproduce the gap table (small files, about 1.4 MB in all). Then give the feeds their own step or job that runs, finishes and uploads before any county list starts; keep the 6-hour schedule. Do not let two jobs write the same source at once: PR 401 explains why. Add an alarm for any feed whose last stored poll is over 20 hours old. Prove it with a test in which slow lists fill every slot and the feeds are still read; it must fail on today's code. After the merge, check two scheduled runs: 104 of 104 feeds read. The hold on 850 lists, merged Dec 28, already makes the queue shorter, so tonight's run may look fine; the fault returns when those lists come back. Do not try to refill old gaps here (separate job), and touch no stored rows.

### 5. Combine, test and land the weekly match changes (merge wave 4)

**What he gets:** One reviewed branch that reads the county judgments, tax lists and owner lists already collected, stops merging strangers, holds bad runs back, and looks in other counties and states. Today these sit in eight open PRs that depend on each other.  
**Why it has to be done:** The match cannot be switched back on usefully until these land together, and the older branches already conflict with the newer one.  
**Waits on:** Nothing to start. Merging goes faster after job 1.  
**Needs his yes:** Merge PRs 338, 381, 386, 400, 361, 391, 392, 353, 393, 384 and 390. Close 357. One line in the protected match.yml.  
**Size:** about 5 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `docs/judgment_coverage.md`, `tests/test_resolve.py`

**Checked:**

- src/equity/matching/resolve.py:3861 - state_sources lists no courts or writs, and match_lanes downloads only that list; computed from main's STATES, 84 of 85 runs name court files the job never downloads (PR 338 fixes it)
- PR 381 - GitHub reports it as conflicting ('dirty') with its base, PR 338; git merge-tree shows PR 386 and PR 400 also conflict with PR 338 in src/equity/matching/resolve.py
- git merge-tree against main on 2026-12-28 - PRs 353, 361, 381, 386, 391, 393 and 400 each conflict only in docs/judgment_coverage.md
- PR 400 - 'Do not turn the weekly match on with this merged until the lookup has been built once'

**Brief:** Start a new branch from main and merge in the wave 4 order; 381 already carries 357. Do not rewrite the PR branches. The real conflicts are in resolve.py, where 338 gained the 'payoffs not checked' label after 381 and 386 branched: keep both sides. Regenerate docs/judgment_coverage.md instead of hand-merging it, and check which form PR 404 wants so that one version wins. Prove it with tests/match_runs (all 85 runs on planted cases), test_match_sources, test_match_wiring, test_identity, test_run_gate, test_crossstate, test_match_lanes and test_resolve. Then run NH and UT on stored files if the download fits the limit, and compare with the counts printed in PRs 381 and 386. Recount how many runs PR 386's check would hold, because its 11 of 85 was counted before 353, 361 and 391 were added. As a separate commit for Brandon's review, add the workflow input that passes --accept. Stop at a green PR: do not enable the workflow, upload results or build the lookup. Landing is a second step, after Brandon's yes: merge from the bottom of the stack up, changing each PR's base to main first.

### 6. Fix the unfinished loads that would hold 11 weekly match runs

**What he gets:** Fresh weekly results for GA, IA, MT, NC, NV, OH, PA, SD, UT and two Texas runs, instead of last week's.  
**Why it has to be done:** PR 386 stops a run with an unfinished source, so these runs stay held until each load is finished or accepted.  
**Waits on:** Nothing.  
**Needs his yes:** Which missing sources are acceptable for now. Only Brandon adds a line to config/match_gate.yaml.  
**Size:** about 6 hours, medium usage  
**Files:** `src/equity/adapters/itax.py`, `tests/adapters/test_itax.py`, `src/equity/adapters/state_parcels.py`, `src/equity/adapters/ut/utah_recorder_index.py`

**Checked:**

- PR 386 - 11 of 85 runs would be held today, with the source list for each
- Loader run 52295877864 (Dec 28) - ut.utah stopped on HTTP 500; wy.albany, wy.fremont and wy.lincoln stopped at src/equity/adapters/itax.py:251 because one account's payoff page was another's; pa.sullivan, sd.moody and sd.roberts parcels cannot be planned; one range of nc.craven times out
- Stored state, Dec 28 - ut.utah 1,586 of 4,718 parts; tx.denton 676 of 3,520; ga.richmond 1,039 of 3,302; oh.sandusky 2,233 of 3,664; pa.york 2,717 of 3,656; nv.clark 3,170 of 3,664
- Storage check 28 December: us.irs.990_officers, which every run names, has 71 of 72 parts; tx.denton.county_civil_judgments 676 of 3,520

**Brief:** First step: rebuild PR 386's list from storage, since some loads may have finished. Sort it into three: fix, wait, accept. In itax.py, set one account with the wrong payoff page aside and report it instead of failing the whole county, with a small limit so a broken site still stops. For Utah, find which day answers 500 and make one bad day skip as PR 341 intended; it is about 474,000 documents short by the night queue's rough estimate. For Craven, ask for a smaller range. For Sullivan, Moody and Roberts, find out why the service refuses its id list, or record that the publisher is down. Each fix gets a saved-answer test that fails first. Do not load anything a session or GitHub is already loading. End with a short table for Brandon: source, days left, rate a day, and finish or accept. Finish the nonprofit officers file first: it is one part short and every run names it. Never run a second loader on a source the GitHub loader or another session holds.

### 7. Switch the weekly match back on and run it once for every state

**What he gets:** Fresh debtor-to-property matches for all 85 runs. The last weekly run finished 5 of its 78 state jobs, so most states have no current answer.  
**Why it has to be done:** Every improvement to the matcher stays invisible until this job completes once.  
**Waits on:** Jobs 5 and 6. The full run also waits for job 12.  
**Needs his yes:** 1) Build the owner lookup: 75.4 GB, about $6.80. 2) A first full run: about 255 GB, about $23. 3) Which unfinished sources may be missing, listed in config/match_gate.yaml. 4) Turning match.yml on, which also restarts the Monday 10:13 UTC schedule.  
**Size:** about 8 hours, medium usage  
**Files:** `config/match_gate.yaml`, `docs/ops/weekly-sync.md`

**Checked:**

- GitHub Actions - match.yml is disabled_manually since 2026-12-28 03:09 UTC; run 50778706763 (21 December) finished 5 of 78 state jobs, with 69 cancelled and 4 failed
- PR 318 (merged) - found the slow query behind the 4-hour timeouts; New York now matches in 47 minutes, but 'the full 78-state run has not been tried'
- PR 386 - 11 of 85 runs would be held today because a source is unfinished or missing (GA, IA, MT, NC, NV-COUNTIES, OH, PA, SD, TX-COUNTIES, TX-DENTON, UT)
- PR 400 - every run stops until the owner lookup is built once: 75.4 GB, about $6.80; PR 350 - a full weekly match downloads about 255 GB, about $23 (computed, not billed)

**Brief:** Check these are all true first: the combined branch is on main, the lookup is stored under derived/_national/owners_elsewhere, each held run has a finished source or Brandon's accepted gap, and PR 344's backup holds the stored results. Build the lookup with the command in PR 400's body, one run at a time into empty folders, then push it. GitHub cannot start a disabled workflow, so after Brandon's yes enable match.yml well before a Monday 10:13 UTC and start it by hand with two small runs (NH AZ-PIMA). Next start the big ones that ran out of disk in December (NY, FL, TX-HARRIS). Each lane holds 10 or 11 runs and stops after 330 minutes (match_lanes.py:29). One lane has SC, SD, TN and seven Texas runs, so read those times before trusting the schedule. Then run every state. Prove it with a table of 85 rows: done, held (with the reason) or failed, minutes, and open matches before and after. Never use --accept without Brandon reading that run's reasons. Stop and turn the workflow off again if two lanes fail for the same cause. The search index shows the new matches only after its own rebuild, which is another job. Run the two small states as soon as jobs 5 and 6 are in. Hold the full paid run until job 12 lands, so it is paid for once.

### 8. Run the first backup and prove one source can be put back

**What he gets:** A second copy of everything collected. If a load wipes a county again, it can be restored instead of read again for days.  
**Why it has to be done:** Storage keeps no old versions, and six sources already lost their earlier reads on Dec 25.  
**Waits on:** The storage account only Brandon can open.  
**Needs his yes:** Brandon opens the Backblaze account and bucket, adds the three secrets and two variables named at the top of backup.yml, and confirms the one-time $35 download limit plus the monthly storage bill (not measured).  
**Size:** about 4 hours, small usage  
**Files:** `src/equity/backup.py`, `tests/test_backup.py`, `docs/ops/runbook.md`

**Checked:**

- gh api .../workflows/backup.yml/runs - total 0: the backup has never run
- PR 344 (merged Dec 28) - 'Merging this copies nothing'; needs secrets that were not set, never tried against a real Backblaze bucket; whole first copy expected to need about 379 GB
- src/equity/backup.py:68 - all runs together may download 388 GB ever, so there is about 9 GB to spare on that estimate and the lake has grown since
- config/refresh.yaml 'held' - 850 sources are frozen 'until the second copy of the lake is made and checked'

**Brief:** First step: run `python -m equity.backup plan` and compare the size with the 388 GB limit; if it will not fit, stop and tell Brandon the number before copying. Whether the secrets exist could not be checked from a session, so ask him. Start the workflow by hand with one small source; it copies it and reads every byte back. Then restore that source into a new local folder and compare row counts and file digests with storage. Only then start the full copy; it resumes after each time limit. Finish with `verify` over all sources and write the date and count in the runbook. The lake is only read. Never prune, and never raise the limit without Brandon's yes.

### 9. Stop grading every judgment F because no state licence is set

**What he gets:** Judgments keep a real collect grade once the action gate runs. A question you have not answered yet shows as 'unknown', and one failed check is named instead of hiding under 'licensing'.  
**Why it has to be done:** The licensing list is empty for every state, so the first index built with gate results would grade every gated judgment F.  
**Waits on:** Nothing.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 2 hours, small usage  
**Files:** `src/equity/collect_grade.py`, `tests/test_collect_grade.py`

**Checked:**

- src/equity/collect_grade.py:274-277 - any gate result of false is recorded as a failed 'licensing' check; line 283 turns any failed check into grade F
- config/action_gate.yaml - licensing is null for every state (loaded and counted: none set); src/equity/matching/gate.py:64 blocks such rows with licensing_unknown
- Ran the real function on one made-up Ohio judgment: grade C with no gate result, grade F with the block licensing_unknown, all else equal
- The published index manifest (exported 2026-11-28) has no m_action_gate table, so the fault does not show yet

**Brief:** First write a test: one made-up recorded judgment graded with no gate result, then with gate_blocks ['licensing_unknown']; today it goes from C to F. Then make the licensing check read gate_blocks: only licensing_required fails, licensing_unknown is unknown. List every other block in gate.py's module text and decide per block whether a check in collect_grade already covers it (expired, released, assigned, homestead, bankruptcy, death); a '*_unknown' or '*_not_checked' block must never fail anything. An assigned or homestead claim must be flagged, not failed, by this check, following CLAUDE.md rule 3. A protected_person or use_restricted block must stay visible in the row. Prove it with a table test over every block name, so a new block without a decision breaks the test. Do not fill in action_gate.yaml, change the draft rubric or touch gate.py. Stop when the table test passes and tests/e2e/test_judgments.py still passes. Pull request only: do not merge, publish or delete anything.

### 10. Combine, test and land the paid-debt, lien-order and search changes (waves 5 and 6)

**What he gets:** One lien stack that closes loans paid by a release that cites nothing, frees released lots, counts each debt once and shows agreed changes in order. Seven open PRs edit the same file.  
**Why it has to be done:** They all change src/equity/forensic.py, so each one that waits makes the others harder to merge.  
**Waits on:** Nothing to start. Merging goes faster after job 1.  
**Needs his yes:** Merge PRs 331, 354, 394, 399, 402, 397, 339, 355, 358, 388, 403, 404, 398, 373, 368, 380, 396 and 412. Close 360, 378 and 379. Choose whether a judgment tied to a payoff by names alone reads 'paid' or 'maybe paid'.  
**Size:** about 9 hours, large usage  
**Files:** `src/equity/forensic.py`, `tests/test_search_index.py`, `tests/e2e/as_of_today.json`

**Checked:**

- PR 331 - on hidden New York citations, 97.8% of loans called paid are right, against 65% with today's rule
- PR 399 - a $100,000 mortgage recorded twice counted as $200,000 against a property
- config/accuracy_floors.yaml:28 - lien order is right in 6 of the 49 real cases that can be known
- git merge-tree 2026-12-28 - 360 conflicts with 331, 354, 394, 397, 399 and 402 in src/equity/forensic.py; 394, 399 and 402 conflict with main in tests/test_search_index.py

**Brief:** Start a new branch from main and merge 331, 354, 394, 399, 402, then 397. PR 399 already carries PR 360's commit, so close 360 instead of merging it twice. Keep both sides of the test_search_index.py conflicts. Regenerate the as_of_today snapshot and explain each changed line: PRs 399 and 402 say theirs only add fields. Run tests/matching, tests/e2e, test_resolve and test_search_index. Then prove the whole does what the parts claimed: rerun PR 331's New York hidden-citation test and PR 354's Texas test if their data fits the download limit, and compare with the numbers in each PR. Review for one risk above all: a loan shown paid when it is not makes equity look too high. Post what you find in the new PR. PR 397's rule is called by nothing, so say that plainly instead of wiring it in. Stop at a green PR; upload nothing. Then do the same for the rest of waves 5 and 6 in the listed order. PR 368 conflicts with 373 and 355 in search_index.py.

### 11. Run the death check, action gate and saved searches after every match

**What he gets:** Each weekly result arrives with its 41 match-run searches, the reasons not to act, and the death check already done, for county runs such as Harris TX too.  
**Why it has to be done:** The hosted match never runs these steps, so the intake sheet's lead flags and commercial label stay empty unless someone remembers them by hand.  
**Waits on:** Jobs 5 and 9.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/match_lanes.py`, `src/equity/rules/searches.py`, `tests/test_match_lanes.py`, `tests/test_search_pack.py`

**Checked:**

- src/equity/match_lanes.py:94-101 - the steps are download, join decisions, match, join, upload; no gate, deaths or saved searches
- Listing of storage derived/ on 2026-12-28 - 7 match runs stored, none with action_gate.parquet, death_flags.parquet or a searches folder
- src/equity/lead_export.py:539-545 and 776 - lead_flags and 'commercial' are read from the run's searches folder
- src/equity/rules/searches.py:137 - only two-letter runs get a state. Ran days_left_bands on one made-up Texas judgment: 1 row as run TX, 0 rows and no warning as TX-HARRIS. 44 of 85 runs have longer names

**Brief:** First write two failing tests: a made-up TX-HARRIS run must give days_left_bands the same row a TX run gives, and match_lanes must call the follow-up steps between the match and the upload. Take the state from the part before the first dash in searches.py, for both run_info and court_land_rows, which today reads every state's court rows for a county run. Then add steps after the match: equity.matching.deaths only for runs in its COVERAGE (IL-COOK today), then equity.matching.gate, then equity.rules.searches for the run. A failed follow-up step must be named in the job summary but must not throw away a good match. Check that a search skipped for a missing table is reported as skipped, not as zero rows. Time the added steps on one small local run (New Hampshire's stored result is small) and write the minutes in the pull request. Do not edit resolve.py or .github, and do not start the hosted match. Stop when both tests pass and one real run's searches folder has its files. Pull request only: do not merge, publish or delete anything.

### 12. Close paid debts, drop city debtors and fix run dates

**What he gets:** The match stops listing vacated and paid-in-full debts as open, stops matching a city or county to its own land as if it owed the money, and stops dating a run years in the future.  
**Why it has to be done:** The fixes are written in four PRs but nothing in the matcher calls them, so the first full run would repeat known wrong answers.  
**Waits on:** Jobs 5 and 13, and PRs 388, 398 and 403.  
**Needs his yes:** Whether a dismissed or written-off debt counts as closed (PR 403 ships both as 'no').  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `src/equity/matching/derived_facts.py`, `src/equity/matching/lien_status.py`, `src/equity/matching/decisions.py`, `src/equity/matching/bankruptcy.py`, `tests/match_runs/test_every_run.py`, `tests/test_resolve.py`

**Checked:**

- src/equity/matching/resolve.py:849 and :878 - a court judgment closes only on event = 'satisfied'; PR 388 counted 404 judgments in 16 sources that this rule leaves open
- PR 393 - a city named as debtor gets an automatic match to its own parcel in all 85 runs; the test is marked as an expected failure
- PR 398 - 3 of the 6 dated stored runs carry a future date (Cochise AZ 2029, New Jersey 2028, Allegheny PA 2027); 'It is not switched on'
- PR 403 - lists the resolve.py lines that must become debt_closed(...); git grep finds that function used in no matcher file on its branch

**Brief:** Do three small commits on the combined match branch. First, closed debts: accept 'vacated' beside 'satisfied' in both court inserts, and swap the '(satisfied)' text checks for debt_closed after installing PR 403's functions. Second, creditors: leave out a debtor whose name is the record's own creditor or a government body, using the pattern PR 393 gives. Then remove its expected-failure mark, which is the test that fails first. Real city debtors do exist, so count what the rule removes in one stored run and list the record ids. Third, dates: apply lines 2, 3 and 4 of docs/date_rules.md so an impossible date never orders liens or dates a run. Plant a year-7202 debt in a test and show the run date stays sane. Leave the search index lines (its item 5), the loader line and source configs to their owners. Compare UT before and after and explain every lost match. Do not reload any source.

### 13. Move the matcher's county lists out of its one big file

**What he gets:** Several sessions can improve matching at the same time. Today they queue behind one file.  
**Why it has to be done:** Every new source or rule edits this file, so it will keep blocking work until it is split.  
**Waits on:** Job 5 merged, because it lands most of the 13 PRs. Before job 12 and every later job that edits this file.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `config/match_sources/runs/`, `src/equity/match_wiring.py`, `tests/test_match_sources.py`

**Checked:**

- src/equity/matching/resolve.py is 3,941 lines; its STATES settings start at line 2340 and run about 1,350 lines
- 13 open PRs change it: 333, 338, 353, 357, 361, 381, 384, 386, 390, 391, 392, 393, 400
- 14 commits to it on main since 14 December
- PR 338 already reads extra lists from config/match_sources/, so the pattern exists

**Brief:** Start after job 5 is on main. First save the full settings of all 85 runs, as the code sees them today, to a scratch file. Move STATES, COUNTY_LAST_SALES and COUNTY_SALES_HISTORY into one YAML file per run under config/match_sources/, keeping the comments that explain an owner's ruling. Load them with the reader PR 338 added. Prove it by comparing the loaded settings with the saved ones: all 85 must be identical, and the planted-case tests from PR 393 must give the same matches. Change no rule, no source list and no grade in this job. Stop there: splitting the rules themselves is a separate decision.

### 14. Show what is owed today, and stop the payoff code from crashing the packet

**What he gets:** The claim packet prints principal plus interest to today for a judgment whose court prints a rate, line by line, and says why when it can't.  
**Why it has to be done:** PR 332 and the packet now on main do not fit together: merging 332 as it stands makes every claim packet fail.  
**Waits on:** Nothing to start: work on PR 332's branch. Do not merge PR 332 without this.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 3 hours, small usage  
**Files:** `src/equity/claim_package.py`, `tests/test_payoff_in_packet.py`

**Checked:**

- src/equity/claim_package.py:361-377 - calls payoff(con, judgment_ref, as_of) as soon as a module named equity.payoff exists, and unpacks the answer as a dictionary
- PR 332, src/equity/payoff.py - payoff(principal, entered_on, as_of, annual_rate, ...) returns a Payoff object
- Ran main's packet function against 332's file: TypeError, missing argument 'annual_rate'
- PR 332 body - 'payoff.py is not yet wired into any caller'; it was last updated before PR 347 (the packet) merged

**Brief:** First reproduce the crash: merge main into 332's branch and build a claim packet in the synthetic test world; it fails with a TypeError. Write the adapter in claim_package.py: read the judgment's entry date, principal and printed rate from the stored judgment terms, call payoff(), and turn both the result and PayoffRefused into the packet's own fact line. The schema stores a rate as a fraction (0.08 is 8%); check that three court readers really do so, and refuse a rate of 1 or more. For a recorded lien with no linked court judgment, say not calculated and why: the recording date is not the entry date. A partial payment on record with no amount must also make it refuse, never understate. State the method (simple interest, actual/365) beside the number. Prove it with one hand-worked example, one refusal per missing fact, and a full packet that still builds. Do not add a state rate; none is approved. Tell PR 332's session not to merge alone. Pull request only: do not merge, publish or delete anything.

### 15. Turn on the loader locks and one loader per website

**What he gets:** Two loaders can no longer read the same website or save over each other.  
**Why it has to be done:** A finished index goes stale from the day it finishes.  
**Waits on:** Jobs 3 and 4.  
**Needs his yes:** One made-up lock file written to the real storage and removed, and lines in two protected workflow files.  
**Size:** about 5 hours, medium usage  
**Files:** `config/refresh.yaml`, `.github/workflows/refresh.yml`, `.github/workflows/lake.yml`

**Checked:**

- PR 410 - 198 finished indexes can be extended; median 20 days behind, worst 155; extend.on is false in config/refresh.yaml
- PR 411 - nothing sets SITE_LEASE yet (its src/equity/site_lease.py:17-18)
- main src/equity/source_lock.py:18 - try the lock on one made-up source before turning LAKE_LOCKS on
- docs/night_queue.md on the planning branch - three sites were being loaded twice

**Brief:** Start with the storage: with two processes, ask for one made-up lock at the same moment and confirm that exactly one gets it. If both do, stop; nothing else here is safe. Then set LAKE_LOCKS and SITE_LEASE in lake.yml and refresh.yml, and tell Brandon every session needs them too. Prove it by starting a session load on a site the GitHub loader holds: it must refuse without contacting the site. Remove the made-up lock. Leave the county top-ups off; job 16 turns those on.

### 16. Add the missing recent weeks to 198 finished county indexes

**What he gets:** New deeds, mortgages, judgments and payoffs from the last weeks appear for counties that were loaded once and then left.  
**Why it has to be done:** Without it every finished county falls one more day behind each day, and a sold or paid-off property still looks like a lead.  
**Waits on:** Job 15.  
**Needs his yes:** Turning the switch on, and the workflow lines written in PR 410.  
**Size:** about 6 hours, medium usage  
**Files:** `config/refresh.yaml`, `.github/workflows/refresh.yml`, `src/equity/extend.py`, `tests/test_extend.py`

**Checked:**

- PR 410 - 332 day-by-day indexes can be extended, 198 of them finished; median 20 days behind, worst 155, 82 more than 20 days behind; 4,503 county-days to read
- config/refresh.yaml:4 - on main, recorder indexes are 'loaded once and never refreshed on a schedule'
- PR 410 - switched off, no county's site was contacted and nothing ran on the real bucket

**Brief:** First step: pick one small finished county, compare its stored part markers with its plan, and run the hand trial in PR 410 (`python -m equity.refresh --trial pull|start|finish <id>`). Confirm old parts are unchanged byte for byte, new days are present, and a second run adds nothing. Try four more on different software, then ask Brandon to turn it on. Go worst first within the limit of 6 a run, and work out how many weeks the catch-up takes at that rate before promising a date. Skip paused and stopped sources, and keep Tyler counties to two at once. Report counties caught up and days added. Stop at a CAPTCHA, login or refusal. Never rebuild a finished county to catch it up.

### 17. Read the 92 stored tax debt lists no weekly run reads

**What he gets:** About 88,500 tax debts already in storage get checked against property owners, mostly in Utah, New York, New Jersey, Colorado and Nevada. Today no weekly run looks at them.  
**Why it has to be done:** The data is already loaded, and tax debts usually name the parcel, so this is a cheap route to strong matches.  
**Waits on:** Job 5. Can start now on PR 361's branch.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 6 hours, medium usage  
**Files:** `config/match_sources/debtors/UT.yaml`, `config/match_sources/debtors/NY.yaml`, `config/match_sources/debtors/NJ.yaml`, `config/match_sources/debtors/CO.yaml`, `config/match_sources/debtors/NV-COUNTIES.yaml`, `config/match_sources/debtors/CA.yaml`, `docs/tax_debt_lists.md`

**Checked:**

- Count of _counts.json in the storage bucket on 2026-12-28 against resolve.py on main plus PRs 338, 353, 361 and 391: 92 lists, 88,518 stored debts, unread. UT 24,381; NY 22,216; NJ 17,742; CO 17,370; NV 3,489
- config/debt_kinds.yaml:987, 1408, 1412, 1414 - Utah County, Monroe, Buffalo and Camden City lists are already labelled as tax debts
- PR 361 - wires 88 other lists into config/match_sources/debtors/ and leaves out 15 whose counties have no owner list
- resolve.STATES on main - NJ and NY have parcel_on_lien unset; CO, UT, CA and NV-COUNTIES have it on

**Brief:** Start on PR 361's branch and read its docs/tax_debt_lists.md, because this repeats its method on lists it did not cover. First list every registered, stored source of kind tax_delinquency or tax_lien that no run reads; expect about 92. Drop any source paused by PRs 371, 405, 406, 408, 409 or 376, and check that each list really names an owner: Camden City appears to name only the creditor. Put each list in the run that reads its county's owner list. For five of the largest lists, run the match before and after and count new auto matches, then check 30 new ones per state against the parcel's owner. Add a test that fails when a stored tax list has neither a run nor a written reason. For New Jersey and New York, measure whether parcel numbers join before proposing parcel_on_lien, and leave it off if owners disagree. Stop when every list has a run or a reason, and change no stored data and load no county site.

### 18. Make a pull of the shared search finish with leads ready

**What he gets:** Getting search onto a new machine takes the 19-minute download and not two more hours of work, and the leads table is there at the end.  
**Why it has to be done:** Every session that needs leads repeats the same hours of calculation, and the last measured pull stopped before it reached the leads.  
**Waits on:** Job 10. Can start now on PR 374's branch.  
**Needs his yes:** Only for the later publish; the code needs none  
**Size:** about 5 hours, medium usage  
**Files:** `src/equity/search_index.py`, `tests/test_search_index.py`, `docs/search.md`

**Checked:**

- docs/search.md:44-56 - measured: 19 minutes to load, then stored tables one after another; leads about 80 minutes (estimate); bankruptcy_facts 'not finished', out of disk with 11 GB free
- src/equity/search_index.py, pull() - the steps run in order and bankruptcy_facts comes before leads and judgments, so a stop there leaves no leads
- src/equity/search_index.py, TABLES - the export holds no stored table (leads, parcel_equity, judgments_ranked)
- src/equity/bankruptcy_facts.py:158-227 - PR 336 (merged) narrowed that step, but docs/search.md still gives the older failure; the new version is not measured on the full index

**Brief:** First write a test on the small synthetic index: export, pull into a new file, and check that leads, judgments_ranked, court_judgments and parcel_equity are equal row for row without their build steps being called. Add the stored tables to the export with the code version that built each one, and rebuild a table on pull only when that version differs from the local code. Ages in leads and judgments use the day they were built, so either recompute those columns on pull or show the build date; do not ship stale 'days left' silently. An old export without these tables must still pull as today. Move leads and judgments ahead of any optional step, and let a failed optional step be named and skipped, not end the pull. If a machine already has the index, time bankruptcy_facts there and correct docs/search.md; do not download it just for this. Report the extra gigabytes the export would carry. Pull request only: do not merge, publish or delete anything.

### 19. Put the 1.88 million missing judgments into the shared search

**What he gets:** Search and leads would see four times as many court judgments: 2.37 million instead of 0.49 million. Harris, Travis, Westchester and Dauphin counties are among the missing.  
**Why it has to be done:** The shared index was last built on 2026-11-28 and every search, lead and packet reads it.  
**Waits on:** Job 18, and PR 374.  
**Needs his yes:** Publishing a new shared index: one 34 GB pull (about $3 past the monthly allowance), the new parts uploaded, and the old copy kept beside it (about $0.72 a month)  
**Size:** about 8 hours, large usage  
**Files:** no code files; docs/search.md

**Checked:**

- Shared index manifest read 2026-12-28 - exported 2026-11-28, 864 sources; storage lists 3,871 source folders, 3,007 of them not in it
- Row counts read from storage the same day (134 folders have no count file) - 2,371,283 judgments stored, 1,881,642 (79%) in 64 sources the index lacks; tx.harris.jp.civil_judgments alone has 623,178
- docs/search.md:87-88 - adding the missing judgment sources first was estimated at about 0.4 GB, when 43 were missing
- PR 374 - today's export overwrites the shared copy file by file, so one cut short leaves a mix

**Brief:** First list the 64 sources (stored judgment rows, not in the manifest) and take out any that are paused, barred by their terms, held (for example ca.dir.labor_judgments, whose paid status is not read) or unfinished; show the final list with row counts before loading. Pull the index on a machine with well over 60 GB free, with --cache, then run search_index build --remote --only on that list; never plain refresh, which would try all 3,007. Prefer to merge the sources stored as thousands of tiny files last, since fetching them is the slow part. Run compact, then prove it: judgment count per source in the index equals the stored count, and ten judgments picked at random from ten sources are found by name with the right amount and date. Run PR 377's audit on the added sources and require zero differences. Export only after Brandon's yes, using 374's safe export, then pull once into a new folder and repeat the ten lookups. Stop and report if free disk drops under 5 GB or any existing table loses rows.

### 20. Reload New York City property records with the fixes already built

**What he gets:** New York City mortgages show as paid when they were paid, sold tax liens appear, and about 557,000 older documents that were skipped come in. In the 600-case check, right mortgage answers rose from 40% to 90% with the links alone.  
**Why it has to be done:** The code is merged but the stored records predate it, and no schedule ever reloads this source.  
**Waits on:** PR 399, landed by job 10. The notice fix can start now.  
**Needs his yes:** Replacing stored ny.nyc.acris.real and ny.nyc.tax_lien_sale. Adding the 70 skipped document ranges. How notices of one tax are counted. How a sold tax lien ranks: 'not decided' or first.  
**Size:** about 8 hours, large usage  
**Files:** `config/liens/ny.nyc.tax_lien_sale.yaml`, `tests/adapters/test_liens.py`, `tests/accuracy/world.py`, `config/accuracy_floors.yaml`

**Checked:**

- PR 336 (merged) - with the new links on a private copy: mortgage 40% to 90%, title 29% to 55%, lien order 12% to 31%; with the sold tax lien mapping simulated, tax sale 30% to 82%
- PR 336 - 'the ACRIS reload should wait for that forensic change' (a partial release frees its own lot), which is PR 360, still a draft
- config/refresh.yaml:1395 - ny.nyc.acris.real: null, so it is never refreshed automatically
- config/liens/ny.nyc.tax_lien_sale.yaml:13 - the id includes month and cycle, so one unpaid tax becomes up to five open liens; PR 336 counts 18 lien-order cases with this cause

**Brief:** First check that the partial-release change is on main, because without it the sold tax liens make equity unknown on whole batches of lots. Work on a private copy of the stored source. Run python -m equity.adapters.ny.acris amend-plan, read its dry run, then write it and build only the 70 new parts. Changing TLS and DTL codes needs their records rebuilt: use equity.retype only if its faithfulness test covers this source, else reload those parts. Then run python -m equity.ref_links run --source ny.nyc.acris.real. Separately, make the 90, 60, 30, 10-day and final notices of one lot and sale year one debt that keeps every notice date, with a test that fails first. Rescore the private 600 cases with equity.audit_software and compare with PR 336's table; the private cases are in the session that wrote PR 336, so ask Brandon where they are if they are not on your machine. Raise the floors only to what was measured. Upload only after Brandon's yes, with PR 344's backup in place, and never over a fuller stored copy (PR 359).

### 21. Bring back the 850 frozen lists, and give the refresh enough room for them

**What he gets:** Tax debt, sheriff sale and foreclosure lists become current again instead of staying as they were on Dec 28.  
**Why it has to be done:** Paid tax debts and finished sales keep showing as live leads for as long as these lists are frozen.  
**Waits on:** Jobs 4 and 8, and PRs 371 and 376, which keep barred lists off.  
**Needs his yes:** Unfreezing the lists, and merging the workflow change.  
**Size:** about 6 hours, medium usage  
**Files:** `config/refresh.yaml`, `.github/workflows/refresh.yml`, `src/equity/refresh.py`, `tests/test_refresh.py`

**Checked:**

- config/refresh.yaml 'held' - 850 source ids; 538 have 'tax' or 'delinquent' in the name, 52 are foreclosure or sheriff lists
- Issue 363 (Dec 28) - 202 refreshes refused; 196 of them because the build did not finish. 194 of the 202 are on the frozen list
- .github/workflows/refresh.yml:67 - at most 6 weekly rebuilds a run, 168 a week. By the rules in refresh.yaml, 302 weekly lists are live now and 179 more are frozen
- Run 52198534110 - the frozen sources took 141 build-minutes of that run, the other lists 34

**Brief:** First step: from refresh.yaml, count how many rebuilds a week each cadence needs and compare with the slots; write the number in the PR. Split the refresh into several jobs by website, so one slow site holds only its own job and each source is still written by one job. Then sort the 194 refused lists by cause using the run logs: starved of time, site down, or our reader broken. Unfreeze in waves of about 100, sale lists first, and wait for two clean runs between waves. Prove it with a test that every live source gets a turn within its cadence, and with a before-and-after count of sources older than twice their cadence (not measured today). Refresh guards must stay on. Stop a wave if more than 10% is refused. Do not hand-edit stored rows.

### 22. Fill the court, case number and other blanks in the buyer's sheet

**What he gets:** Rows carry the county, court, case number, date pulled, interest rate, shared liability, and appeal or vacate dates where a court prints them. Trey can open the case without hunting for it.  
**Why it has to be done:** A judgment row without its court and case number can't be checked or priced by the buyer.  
**Waits on:** Job 5. Can start now on PR 338's branch.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 6 hours, medium usage  
**Files:** `src/equity/lead_export.py`, `src/equity/intake_court.py`, `config/intake_template.yaml`, `tests/test_lead_export.py`

**Checked:**

- config/intake_template.yaml - 119 columns, 69 with no field; the blank ones include County (28), Court name (29), Case number (41), Joint and several (111) and Post-judgment interest rate (121)
- src/equity/matching/resolve.py, CLAIMS_SQL - the claims table keeps case type and nature of suit but not the court or case number
- Schema - court_case holds court_id and case_number_raw, judgment_detail the vacate and appeal dates, judgment_obligor the liability
- Row counts in storage 2026-12-28 - 1,258,211 judgment_detail, 1,361,982 judgment_obligor, 3,131,880 judgment_lien_filing rows; how many have each field filled is not measured

**Brief:** First make a table of the 69 blank columns: which stored table and field could fill each, which are the buyer's own (review status, assigned to), and which we do not hold. Count how often each field is really filled in five court sources from five states, reading only those small tables (under 300 MB), and skip a column nothing fills. Read the extra facts from the claims' own source files in the lake in a new module, joined on the judgment id, the way assignments are read today; do not edit resolve.py. Fill only from a record, leave the cell blank otherwise, and never write 'no' for 'not collected'. Two sources that disagree go in the notes, not in the cell. Prove it with a made-up judgment that fills each new column, a second one with nothing that stays blank, and a before-and-after count of filled cells on one real run kept under data/derived. Do not add holder phone or email. Stop when each of the 69 is either filled or listed with the reason. Pull request only: do not merge, publish or delete anything.

### 23. Count a judgment's deadline from the day it was entered

**What he gets:** Days left will not be overstated when a judgment was recorded with the county months or years after the court entered it.  
**Why it has to be done:** The buyer's first question is whether a judgment is still alive, and today's clock can answer yes too long.  
**Waits on:** Job 10.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/collect.py`, `src/equity/search.py`, `src/equity/search_index.py`, `tests/e2e/test_judgments.py`

**Checked:**

- src/equity/search_index.py:2234 - years_left is the state's years minus the time since recorded_on, the recording date
- src/equity/collect.py:76 and judgment_sheet - the clock starts from 'the record's date as the source gives it (docketing or recording)'
- src/equity/court_judgments.py:285 - court rows already use the entry date, so the two kinds of row follow different rules
- docs/search.md, supplements table - instrument_cases already links recorded judgments to their court case where the case number is printed

**Brief:** First write the failing case: a made-up Texas judgment entered in 2016 and recorded in 2020 must not show ten years from 2020. Split the start date in two: enforcement counts from the court's entry date, the lien from the recording or docketing date. Take the entry date from the linked court case (instrument_cases) or from the document when the source stores it. When no entry date is known, show the recording-date answer as 'at most' and say the entry date is not known. Never move a deadline later than today's answer. Carry the same rule into years_left and the collect grade's enforce_window check, where an 'at most' date still in the future is unknown, not a pass. Measure how often it matters: on two small stored counties that print the case number, count recorded judgments with a linked case and the gap in days. Do not change config/sol.yaml, and leave Ohio dormancy to the job that owns it. Pull request only: do not merge, publish or delete anything.

### 24. Get the judgment time limits confirmed for the eight blank buyer states

**What he gets:** Deadlines would work in Louisiana, New Jersey, Indiana, Michigan, Alabama, North Carolina, South Carolina and Pennsylvania, where today the answer is 'unknown'.  
**Why it has to be done:** No code can fill these; a person has to approve them, and eight of the buyer's 14 states have no enforcement period.  
**Waits on:** Nothing to start.  
**Needs his yes:** Trey or Brandon approves each state's years, line by line, with the statute open; Brandon approves the edit to the protected file  
**Size:** about 3 hours, small usage  
**Files:** `docs/state_sheets/buyer_deadlines.md`, `config/sol.yaml`

**Checked:**

- config/sol.yaml - an enforcement period is set for 9 states (CA, FL, GA, IL, IA, NY, OH, TX, UT); of config/buy_box.yaml's 14 states, LA, NJ, IN, MI, AL, NC, SC and PA have none
- config/sol.yaml - every filled buyer state says 'accepted unverified research ... check against the statute'
- config/state_rules_proposed.yaml - counted 1,632 state draft rules, 0 approved; all eight states have a drafted enforcement period (LA, MI, NC and PA read from statute text, the other four from weaker sources)
- tests/test_state_rules_proposed.py:75 - a set approval in the draft file fails the build by design

**Brief:** First re-read the statute for the eight states at the official site, or at a named copy when it refuses, and note the date read. Make one page with one row per state: years to enforce, years the lien lasts, how it renews, the exact quote, the link, and OK / change. Put the six states already in use on the same page, since their values are marked unverified, and show where the draft and the value in use disagree. Say plainly where a period is a dormancy that can be revived and not an end. Leave interest rates off this page: they change by date and need their own layout. Stop there and wait for the marks. Copy only the marked rows into config/sol.yaml with the statute and who confirmed it, and show how many stored judgments per state gain a deadline (or 'not measured' without an index). Do not set approved_by in the draft file and do not write a value from memory. This is research for a decision-maker, not legal advice.

### 25. Find people by full name in the county where they were sued

**What he gets:** A review list of people whose full three-word name owns property in the same county as the judgment. In Duval FL that is about 1,700 names the match does not report today.  
**Why it has to be done:** County judgment indexes print no address, so without this rule almost no person in them can ever be matched.  
**Waits on:** Job 13.  
**Needs his yes:** The rule itself, review only (PR 338, decision 4). Whether a debtor in a judgment with several debtors counts; that also decides if Volusia, Indian River and Osceola FL can be read.  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `docs/definitions.md`, `tests/test_resolve.py`, `tests/match_runs/test_every_run.py`

**Checked:**

- src/equity/matching/resolve.py:946 - the only same-name-in-county rule is for companies (org_name_county); no person rule by county exists
- PR 338 - 1,707 of 44,660 Duval debtor names also own there, against 127 expected by chance; about 93 to 98% right across five counties, with a floor of 85% and 59% where the address is known
- PR 391 - 'a person can match only by parcel or name'; its three before-and-after runs gained 69 matches, all companies
- PR 338 - decision 4 asks Brandon whether to add this as review only

**Brief:** Add one rule, person_name_county, always 'review' and never automatic. It needs the same full name of three or more words, no JR/SR conflict, the debt filed in the parcel's county, and no company on either side. Skip names borne by more than one owner in that county, and print on each row how many owners share it. Write the planted cases first: a match, a two-word name, a JR against a SR, two owners of one name, and a neighbouring county. Measure on Duval and one other clerk's index with the wrong-county test from PR 338: the same names looked up in other counties show how many hits are chance. Report the rows added per county, because a flood of weak leads is a failure. Then read 50 rows by hand from stored records and give the right rate per county. Keep it off in any county where the chance rate is above one in ten. Do not raise the grade of any existing match.

### 26. Use county judgment indexes that are only partly loaded

**What he gets:** Judgments already stored for counties such as Orange CA and Erie NY become usable now, clearly marked as covering only part of the ten years.  
**Why it has to be done:** Some of these loads have years of crawling left, and their judgments are useful before the last day is in.  
**Waits on:** Job 13, and PR 386.  
**Needs his yes:** Yes to show leads from an index that is still loading, with the covered dates printed on each lead.  
**Size:** about 10 hours, medium usage  
**Files:** `src/equity/match_wiring.py`, `src/equity/lake.py`, `src/equity/matching/resolve.py`, `config/match_sources/partial_indexes.yaml`, `tests/test_match_wiring.py`

**Checked:**

- PR 391, config/match_sources/judgment_indexes.yaml - 69 indexes left out as 'load unfinished', including ny.erie.clerk_index 3,413 of 3,636 parts and ca.orange.recorder_index 2,734 of 3,650
- Same file - oh.lucas is 1 part short, nc.forsyth and ut.sevier 2, sc.pickens 3; 14 of the 69 are at least half loaded
- PR 391, docs/judgment_wiring.md - says unfinished loads are left out because wiring one makes the hosted loader start building it
- src/equity/lake.py:728 - match_run_sources() makes every source a run reads a loader target

**Brief:** Start on PR 391's branch. Add a small list of indexes a run may read while partial, and keep that list out of match_run_sources so nothing starts a load. Write that test first: today, wiring an unfinished index adds it to the loader. Read only parts the stored state marks finished, and record the first and last day and the missing days with the source. Print 'loaded for these dates only' on each match and in coverage. Never let a missing day be read as 'no release found': a judgment whose later years are not loaded must say its release was not checked. Pilot on Lucas OH, Forsyth NC, Erie NY and Orange CA with PR 391's debtor-side checks, and report new matches by grade; most recorder names carry no address, so expect mainly grade C. Stop after the pilot counts and let Brandon decide on the rest, and change no stored data and load no county site.

### 27. Register 13 finished county record indexes that nothing can read

**What he gets:** About 2.96 million recorded documents already in storage, from counties such as Citrus FL, Stanislaus CA and Washington UT, become available to the registry, the refresh and the weekly match.  
**Why it has to be done:** The crawling is done; only the setup files are missing from the main code.  
**Waits on:** Nothing. Good filler for a session that runs out of work.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 6 hours, medium usage  
**Files:** `config/recorders/ca.lassen.recorder_index.yaml`, `config/recorders/ca.stanislaus.recorder_index.yaml`, `config/recorders/co.garfield.recorder_index.yaml`, `config/recorders/landmarkweb/fl.citrus.recorder_index.yaml`, `config/recorders/ms.madison.recorder_index.yaml`, `config/recorders/ms.marion.recorder_index.yaml`, `config/recorders/mt.glacier.recorder_index.yaml`, `config/recorders/mt.golden_valley.recorder_index.yaml`, `config/recorders/nc.orange.recorder_index.yaml`, `config/recorders/nj.salem.recorder_index.yaml`, `config/recorders/nv.lyon.recorder_index.yaml`, `config/recorders/oh.knox.recorder_index.yaml`, `config/recorders/ut.washington.recorder_index.yaml`, `config/refresh.yaml`, `tests/fixtures/adapters/<the 13 source ids>/`, `docs/sources/vendor-platforms.md`

**Checked:**

- Storage against registry on 2026-12-28 - 13 finished recorder indexes, 2,959,324 documents, are not registered on main: Citrus FL 711,134; Stanislaus CA 645,607; Washington UT 537,423; Madison MS 257,747; Lyon NV 194,211; Orange NC 187,563; Garfield CO 133,158; Knox OH 103,931; Salem NJ 83,487; Lassen CA 47,698; Marion MS 41,720; Glacier MT 11,617; Golden Valley MT 4,028
- git ls-tree on remote branches - configs are on unmerged branches, such as origin/claude/lane-recheck-1797997239 (Garfield, Madison, Marion MS, Orange NC, Washington UT) and origin/claude/three-county-sources-1798094804 (Citrus)
- PR 343 (merged) - did the same for 182 sources and left the rest; none of the 13 is in the config files of PRs 333, 356, 376, 387, 395 or 413

**Brief:** First list finished recorder indexes in storage that the registry on main does not know, then find the branch holding each config with git ls-tree. Bring over only the config, its fixture and any adapter lines it needs, following PR 343. Check each against docs/sources/access-rulings.md, vendor-platforms.md and the pause PRs; if a source is barred, leave it out and say so. Add each to the held list in config/refresh.yaml so merging starts no reload. The registry contract test on each id is the failing test. Then sample the stored judgments and liens to check that the debtor side is right, and list which could join PR 391's wiring. Ten more indexes in the same position are unfinished, such as Imperial CA and Cochise AZ: list them and do not register them here. Stop when all 13 are registered or have a written reason, and change no stored data and load no county site.

### 28. Join the new owner lists to the tax debts that were waiting for them

**What he gets:** Tax debts in Scranton, Buchanan County VA and other counties get matched to property, because the owner lists they needed now exist.  
**Why it has to be done:** PRs 387 and 395 load owners but leave the weekly match unchanged, so no lead changes until this is done.  
**Waits on:** Job 17, and PRs 387 and 395.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 5 hours, small usage  
**Files:** `config/match_sources/owners/VA-COUNTIES.yaml`, `config/match_sources/owners/PA.yaml`, `config/match_sources/debtors/VA-COUNTIES.yaml`, `config/match_sources/debtors/PA.yaml`, `config/match_sources/judgment_indexes.yaml`, `docs/tax_debt_lists.md`

**Checked:**

- PR 387 - six owner lists loaded; measured against their debt lists, 46,645 of 47,827 Buchanan VA debts, 7,442 in Scranton, 2,686 in Cumberland VA and 2,623 in Sussex VA would get a parcel; 'Lines for the owner' says the match has to list them
- PR 361 - 15 debt lists left out, among them Buchanan, Cumberland and Sussex VA, Scranton, Cambria and Lehigh PA, waiting for owner lists
- PR 391 - 26 indexes have no owner list for their county; PR 353 adds owner lists for Adams NE, Churchill NV and Cowlitz WA among them

**Brief:** First check which of the owner lists in PRs 387 and 395 have a _counts.json; Surry VA was still loading on December 28. Add each finished one to its state's owners file, and add the debt list that waited for it to the debtors file. Run the VA and PA matches before and after, and report new matches by grade. Check 50 new auto matches against the owner on the tax bill, and state the owner list's date, because Scranton's owners are as of January 2023. If owner and debtor disagree often, keep that county at review. Then rerun PR 391's match_wiring measure and write, so indexes that now have an owner list are picked up. Add a test that fails when a debt list is excused for lacking an owner list that now exists. Stop at the counties named in these PRs, and change no stored data and load no county site.

### 29. Settle the parcel numbers that still do not line up

**What he gets:** More tax debts land on the right property in Louisville KY, Bond, Boone and Jefferson counties IL, Macon AL, Adams and Bradford PA and Nebraska.  
**Why it has to be done:** A debt recorded against a parcel is the strongest match there is, and a different way of printing the number hides it.  
**Waits on:** Job 13, and PR 392.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 6 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `config/parcel_id_rules.yaml`, `tests/test_parcel_crosswalk.py`

**Checked:**

- PR 392, docs/parcel_crosswalk.md - two proposed lines in resolve.py, not applied, take Kentucky automatic matches from 271 to 10,181
- PR 392 - unconfirmed rules with counts: Bond IL 183 of 183, Boone IL 271 of 278, Jefferson IL 600 of 643, Macon AL 817 of 822, Bradford PA 83 of 165, seven Nebraska counties; 20 county and list pairs have no rule
- PR 361 - Louisville's list prints 14 digits and the owner list 12, so no parcel joins today

**Brief:** Start on PR 392's branch and rerun its join measurement to get the same baseline. Apply the two Kentucky lines first, then compare owner names on 100 of the newly joined debts. A rule is confirmed only if the debt's name agrees with the parcel's owner far more often than for randomly paired parcels, so report both rates. Do the same for each unconfirmed county rule, and leave out any that fails. Then look at the 20 pairs with no rule, at most 20 minutes each. Never shorten a number when two parcels would become the same. Add a planted case for every accepted rule and one collision case, and report automatic matches before and after by state. Stop at 300 MB of downloads, and change no stored data and load no county site.

### 30. Keep protected and do-not-contact names out of the buyer's files

**What he gets:** A person on your protected, do-not-contact or deletion list never appears in the lead file, the intake sheet, a packet or a title report.  
**Why it has to be done:** Some states shield judges' and officers' addresses by law, and these files are the ones that leave the building.  
**Waits on:** Jobs 14 and 22.  
**Needs his yes:** Brandon supplies the lists; the code needs no approval  
**Size:** about 3 hours, small usage  
**Files:** `src/equity/lead_export.py`, `src/equity/claim_package.py`, `src/equity/title_report.py`, `tests/test_export_suppression.py`

**Checked:**

- src/equity/suppression.py:1 - says the lists are 'applied at every export'
- Search for 'suppress' in src/equity/lead_export.py, title_report.py, forensic.py, collect.py and docket_pull.py - no match; claim_package.py only borrows a name-key helper
- src/equity/facts.py:190-193 and src/equity/mcp_server.py:162 - fact sheets and the leads tool do apply the lists
- config/private in the clean checkout holds only README.md, so no list is loaded there

**Brief:** First write a test with a made-up list naming one TESTOWNER, then export leads, the intake sheet, a claim packet and a title report; today the name comes out in the files. Use the helpers in equity.suppression, not a new match rule. In the lead and intake files drop a row when any debtor on it is listed, and print only a count of rows withheld. In packets and title reports, write a short 'withheld' file for a listed debtor, as fact sheets do, and blank a listed co-owner or other party. The intake sheet's side files (excluded rows and the docket queue) must follow the same rule, as must its 'other claims' text. With no list folder, say 'not checked' on the output, never 'clear'. Prove it by searching every written file for the planted name. Do not commit any list, and do not change what is stored. Pull request only: do not merge, publish or delete anything.

### 31. Put the full days back in six Oregon counties, Falls TX and Missoula MT

**What he gets:** About 34,000 missing Oregon documents and about 4,400 in Missoula go in, and 9,215 leftover Falls rows go out.  
**Why it has to be done:** The county sites printed more documents than we stored, so mortgages and judgments are missing on those days.  
**Waits on:** Jobs 3 and 8.  
**Needs his yes:** Replacing the listed days in storage, as docs/stored_damage.md asks.  
**Size:** about 4 hours, small usage  
**Files:** no code files; stored parts of or.klamath, or.lincoln, or.umatilla, or.tillamook, or.malheur, or.wasco, tx.falls and mt.missoula .recorder_index, `docs/stored_damage.md`

**Checked:**

- PR 407, docs/stored_damage.md - 1,632 short Oregon days (Klamath 618, Lincoln 496, Umatilla 299, Tillamook 179, Malheur 33, Wasco 7); reread totals equal the count each site prints
- PR 407, docs/stored_damage.md - Missoula: 30 working days stored empty hold 3,586 documents, and 7 days stop at 500; four of those are still short
- Storage listing, Dec 28 - tx.falls.recorder_index has 2,975 instrument files but only 2,407 parts that count instruments, so the leftovers are still there
- src/equity/lake_sync.py pull_parts - takes every stored file whatever its marker counts, so the match reads the Falls leftovers

**Brief:** First step: find the reread copies. PR 407 says they are ready but not where; if the machine that held them is gone, read only the days in docs/stored_damage_days.csv again. Copy the stored parts to be replaced to a separate folder first. For each day compare new with old: the new day must contain every old document and equal the site's printed count, or it is skipped and listed. Upload one small county (Wasco), download it again and compare, then do the rest. For Falls, set the 568 leftover days' files aside. Report documents, mortgages and judgments added per county. Leave ms.madison alone: it has no reader on main.

### 32. Say 'not checked' instead of 'no' on death, homestead and tax

**What he gets:** A lead will not read 'no death record' or 'no homestead' when nobody looked. Today a blank and a real no look the same.  
**Why it has to be done:** A packet that states a check passed when it was never made is worse than one that leaves it open.  
**Waits on:** Job 10.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 3 hours, small usage  
**Files:** `src/equity/search_index.py`, `src/equity/mcp_server.py`, `tests/e2e/scenarios/unchecked_is_not_no.yaml`

**Checked:**

- src/equity/search_index.py:2058 - deceased_flag is false whenever no death row is found, with no test of whether a death list covers the state
- src/equity/matching/deaths.py:43 - death lists cover one run, IL-COOK; the published index has no death table at all
- src/equity/collect_grade.py:270-273 - a false flag is recorded as 'pass: no death record matched' (seen when run)
- src/equity/search_index.py:2052 - homestead_any turns 'the roll has no homestead column' into false, and tax_delinquent_parcels into 0 beside it

**Brief:** First add a made-up lead in a state with no death list and a parcel roll with no homestead column; today it reads deceased false, homestead false, and the death check passes. Make each value three-way in the leads query: yes, no, or empty when no loaded source could have answered. Death: no only where matching.deaths.COVERAGE covers the lead's run. Homestead: no only when every owned parcel's roll states it. Tax: 0 only where a delinquent list covers the county. The exclude_homestead filter in the leads tool must say what it does with unknowns: keep them and label them, since leads are flagged and never dropped. Check every reader of these three columns (fact sheet, packet, collect grade, exports) prints 'not checked' and does not crash on empty. Prove it with the scenario plus one lead where each answer is a true no. Do not download the index. Pull request only: do not merge, publish or delete anything.

### 33. Use the new name, company and vacated-judgment rules in the matcher

**What he gets:** The match stops linking different companies such as SMITH CO and SMITH LLC automatically, and stops inventing people out of trusts, co-owners and law firms.  
**Why it has to be done:** The rules are written and tested, but on their own branches nothing in the weekly match uses the company check.  
**Waits on:** Jobs 12 and 13.  
**Needs his yes:** Moving existing automatic company matches down to review (PR 390 asks for this).  
**Size:** about 4 hours, medium usage  
**Files:** `src/equity/matching/resolve.py`, `tests/test_resolve.py`, `tests/match_runs/test_every_run.py`

**Checked:**

- PR 390 - 'Nothing calls it yet'; in New York's registry 99.0% of name pairs with conflicting forms are two companies
- git grep on PR 390's branch - org_conflict appears only in its own module under src/
- PR 384 - 311 hand-labelled names: main reads 105 right, the branch 311; 'No match run' was done
- PR 384 and PR 390 - both print the resolve.py lines for the match's owner

**Brief:** Merge 384 and 390 into the combined match branch; both already contain PR 357. Commit one: pass each source's measured name order into the name-variant step and read company forms with read_org, following PR 384's four numbered lines. Commit two: call org_pair_check once per distinct debtor name, owner name and rule, for the five automatic company rules, using New York's name history for companies that changed form. It may only lower 'auto' to 'review'. Add tests that fail first: SMITH CO against SMITH LLC at different addresses, one company that converted, a one-word name, and a law firm with P.A. Then run two states with many companies (UT and one more that fits the download limit) before and after. Report automatic matches moved to review and matches gained or lost, by rule, and read 50 moved ones by hand. If more than one in ten moved ones were plainly right, stop and ask before going on. Leave the search index's own name flag to the search session. Also connect PR 388's reader, so a vacated or dismissed judgment closes the debt.

### 34. Check 200 new matches by hand and turn them into permanent tests

**What he gets:** A right rate for each new kind of match, from real records, and the first real cases kept as tests. Then Brandon knows which leads to trust first.  
**Why it has to be done:** The new sources and rules were tested mostly by counts, and no real verified case is in the test set yet.  
**Waits on:** Job 7. Can start with stored output from a small state.  
**Needs his yes:** About an hour of Brandon's or Trey's time to confirm the unclear cases.  
**Size:** about 5 hours, medium usage  
**Files:** `config/match_floors.yaml`, `tests/e2e/scenarios/golden_*.yaml`

**Checked:**

- PR 400 - 'I did not check individual new matches by hand' for property found in other counties and states
- PR 361 - 165,066 of Oklahoma's 184,110 new matches are review rows from a company name in the same county
- PR 381 - whether a sample of the split-up people really are different was not checked
- tests/e2e/scenarios - 0 files named golden_*, though docs/golden-cases.md says verified cases are promoted there

**Brief:** Draw 200 matches with a fixed seed, spread by rule: out-of-county and out-of-state property, tax lists (361), county judgment indexes (391), owner lists (353), and people who were split apart (381). For each, compare names, addresses, dates and creditor in the stored records, and write yes, no or unclear with the reason and the refs. Keep the list under data/derived/, which git ignores. Report the right rate for each rule with its count, never one overall number. Put the unclear ones on one short page for Brandon or Trey. Use the golden-session skill and equity.golden promote for confirmed cases; it replaces every name, street and id, and you must read each file before committing. A case where the software disagrees with the person should fail a test first, then the rule is fixed in its own PR. Any rule under 80% right should be named with a proposed change, not changed here. Do not touch tests/golden, which is protected, and contact nobody.

### 35. Print payoffs and lien order in the reports Brandon reads

**What he gets:** The title report and claim package say when a judgment looks paid, when a debt was counted twice, and when lenders agreed to change places. Today those answers are computed and not printed.  
**Why it has to be done:** A buyer reads the report, not the code, so an unprinted 'this looks paid' costs real money.  
**Waits on:** Jobs 10, 14 and 30.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 3 hours, small usage  
**Files:** `src/equity/title_report.py`, `src/equity/claim_package.py`, `tests/test_report_findings.py`

**Checked:**

- git grep on PR 402's branch - no mention of lien_order, judgment_release_link, release_link or mortgage_debts in title_report.py, claim_package.py or lead_export.py
- PR 354 - gives the exact claim_package.py lines for 'paid by matching parties' and left them unedited
- PR 402 - 'print lien_order where they print the stack'; the claims' liens_ahead 'still ranks by recording date only'
- PR 382 - gives title_report.py lines for the foreclosure stage and left that file alone because PR 347 was open; PR 347 merged on 2026-12-28

**Brief:** Start on the combined lien branch. In the claim package, under 'what could defeat it', print the judgment's payoff link with its label and the satisfaction's reference. In both reports, print two orders when they differ: by recording date and as the recorded agreements state, with 'not settled' and the reason when it is open. Print each debt once with the other papers under it, and name look-alikes that were not joined. Add the foreclosure stage with 'not covered here' kept apart from 'none found'. Write the tests first on planted records: a paid judgment, a mortgage recorded twice, a subordination, and an unsettled one. Never write that a lien survives or is wiped out, because that is a legal conclusion. PR 355 also edits claim_package.py, so keep the change small. Do not change how anything is computed.

### 36. Stop calling revivable Ohio judgments expired

**What he gets:** Ohio judgments over five years old read 'dormant, can be revived' instead of 'expired'. One page per priority state is also ready for a yes or no, so the time limits stop being guesses.  
**Why it has to be done:** Ohio's rule is applied today with the wrong meaning, and 42 of 51 places have no time limit at all.  
**Waits on:** Job 24, and PR 332.  
**Needs his yes:** Every state value: Trey or Brandon signs each rule. config/sol.yaml is a protected file.  
**Size:** about 4 hours, small usage  
**Files:** `config/sol.yaml`, `src/equity/matching/gate.py`, `src/equity/schema`, `tests/test_gate.py`, `docs/state_sheets/PA.md`

**Checked:**

- config/sol.yaml:296 - Ohio judgment_enforceable_years: 5, citing the dormancy and revival law, accepted as 'unverified research'
- src/equity/matching/gate.py:255 - past that limit with no renewal, the debt is marked 'expired'; there is no dormant answer
- PR 332 - its re-read of ORC 2329.07 says 5 years is a dormancy trigger, 'i.e. not expired'; PA not read, NY and GA read only on unofficial copies
- config/sol.yaml - counted: 42 of 51 entries have judgment_enforceable_years empty

**Brief:** Start on PR 332's branch and read docs/sol_schema_proposal.md first. Add an optional dormancy period to the state rules, kept apart from the outer time limit. In gate.py return 'dormant' when that period has passed with no renewal act seen, and 'expired' only when an approved outer limit has passed. Write the tests first: an Ohio judgment of six years is dormant, one with a recent renewal is neither, and a state with no approved rule still says the limit is unknown. Find every reader of the 'expired' value (gate, leads, facts, lead export, saved searches) and make each show the new word. Then finish the re-reads PR 332 lists as owed: Pennsylvania's PDF, and official pages for New York and Georgia, stopping at any site that refuses. Put the eight priority states on one page with yes, no or fix for each rule. Count how many stored Ohio debts change answer in one run. Approve nothing, and state no legal conclusion beyond the date arithmetic.

### 37. Mark judgments where a payoff would never show

**What he gets:** Each judgment says whether its court or clerk ever records payments. An open judgment from an office that never records them is shown as 'payoffs not checked', in every state.  
**Why it has to be done:** Without the mark, 'open' is read as 'unpaid', and that is the main thing Brandon pays for.  
**Waits on:** Job 5, and PRs 388 and 404.  
**Needs his yes:** About 14.6 GB of downloads, about $1.30 at 9 cents a GB.  
**Size:** about 4 hours, medium usage  
**Files:** `config/payoffs.yaml`, `src/equity/matching/payoffs.py`, `docs/judgment_coverage.md`, `tests/test_payoffs.py`

**Checked:**

- PR 404 - Citrus FL printed no ending on any of 25,571 judgments; the measure ran on 16 sources only and needs about 14.6 GB for the rest
- PR 338, config/payoffs.yaml - the 'payoffs not checked' label exists for Florida only
- PR 404 - 'The alarm is not wired into loads'
- src/equity/matching/gate.py:262 - the buy check already marks some debts release_unknown, from a fixed list of sources (line 483), not from measured endings

**Brief:** Merge 338, 388 and 404 into one branch. Run equity.quality.endings measure on every court judgment source, a few at a time, deleting each copy after it is counted so the disk stays small. Keep counts only, by source and year entered. A source with at least 100 judgments older than two years and no ending at all gets the label; a smaller one reads 'not measured'. Extend payoffs.yaml to any state from those counts, and keep PR 338's exceptions for lists that show only what is still owed. Write the test first: a planted state whose source never prints an ending must be labelled, and one that prints endings must not. Count how many open debts gain the label per state in two stored runs. Drop no lead and change no amount. Rebuild the coverage page with the finished table. Leave wiring the alarm into the loader to the data session, with the lines PR 404 already gives.

### 38. Apply corrected document types to records already stored

**What he gets:** Liens, judgments and releases that a county code filed under OTHER become findable without reading the county again.  
**Why it has to be done:** A corrected code only helps new loads; everything already stored keeps the old label.  
**Waits on:** Jobs 3 and 8, and PR 369.  
**Needs his yes:** The 977 confident corrections, then uploading each retyped county.  
**Size:** about 6 hours, medium usage  
**Files:** `src/equity/retype.py`, `tests/test_retype.py`, `config/type_corrections.yaml`, `src/equity/lake.py`

**Checked:**

- PR 369 (draft) - 1,957 clear lien or release codes sit in OTHER across 232 counties; 977 are confident; nothing is applied
- docs/retype.md - retype matches a fresh load on every stored sample for judgment class (2,447 of 2,447 rows) and for 84 sources' document types; 14 sources are refused
- docs/retype.md, 'Not done' - the module writes nothing, and the version stamp in lake.py is not in place

**Brief:** First step: count, on stored files of three counties, how many documents carry one of the 977 codes; the number of documents is not measured, only the number of codes. If it is small, say so and stop. Then write a pass that makes a retyped copy in a separate local folder, for the counties the refuse list allows, changing only the type and judgment class. Prove that row counts, ids and every other column are identical, and that only OTHER rows moved. Sides stay as they are: PR 369 says who owes is not known for these rows, so report how many cannot become leads yet for that reason. Bring Brandon a table by county and type before any upload. Leave the 980 codes in review alone.

### 39. Turn on the impossible-date and odd-day checks, warning only

**What he gets:** A future or impossible date can no longer change a lien's age, and a damaged county day is caught before it is stored.  
**Why it has to be done:** One bad date redates a whole match run.  
**Waits on:** Jobs 3, 13 and 33.  
**Needs his yes:** Letting the day check stop a live load. Printing what it would refuse needs no stop.  
**Size:** about 5 hours, medium usage  
**Files:** `src/equity/ingest.py`, `src/equity/lake.py`, `src/equity/lake_sync.py`, `src/equity/refresh.py`, `src/equity/matching/resolve.py`, `src/equity/matching/derived_facts.py`, `src/equity/search_index.py`

**Checked:**

- PR 398 - three of six stored runs with a date are dated in the future; 12,346 impossible dates in 59 sources; no reader uses the rule
- PR 385 - 44 of 7,469 good days wrongly flagged (0.6%); 2,127 of 2,343 damaged real days caught or stopped; not switched on
- PR 404 - its alarm on a sharp drop in recorded payments is not called after a load

**Brief:** Begin with the dates: follow 'Lines for the owner' in docs/date_rules.md, one reader at a time. Plant a year-1 mortgage and a year-7202 sale, and show the run date and lien order are wrong before and right after. Recompute the run dates of Cochise AZ, New Jersey and Allegheny PA from stored files, without storing them. Then add the day check from docs/day_shape.md with on=False, so it only prints. Report a week of what it would have refused before asking for the stop. Change no stored row. Start in warning mode. Refusing a day is a second, later yes.

### 40. Walk 25 real judgments from search to a buyer's file

**What he gets:** A plain list of where a buyer gets stuck: for 25 real judgments, which of the packet's eight questions we can answer, which we can't, and why.  
**Why it has to be done:** The packet, dates and intake sheet were tested on made-up people only, and nobody has measured how many real judgments reach a decision.  
**Waits on:** Jobs 14, 22 and 23.  
**Needs his yes:** No, apart from the merge.  
**Size:** about 5 hours, medium usage  
**Files:** `docs/buyer_walkthrough.md`

**Checked:**

- PR 347 (merged) - 'Not run on real data: no real deal_ledger.jsonl or lake was on the machine'
- PR 333 - seven of the nine unusual-link searches 'have run on made-up data only'
- src/equity/claim_package.py:361-368 - payoff is 'not calculated' on every packet today
- PR 380 - a private index of three real counties was enough to test the search tools, so the 34 GB download is not needed

**Brief:** First pick one county where we hold court or recorded judgments, owners, values and a deed index, small enough to stay under 2 GB, and build a private index from storage for it. Choose 25 judgments by a fixed rule written down beforehand: over $30,000, five from each of five strata (graded A on the parcel, graded A by address, graded B, a company debtor, and one with a transfer or bankruptcy flag). For each, run the judgment sheet, claim packet, title report and intake row. Mark each of the eight questions answered, answered 'unknown' with a reason, or wrong, and read the stored records behind every answer marked as fact. Put real packets only under data/derived. The page gives counts by question and the top reasons, with the file and line that causes each, and nothing that names a person or parcel. Fix nothing in this job: list each fault with one made-up case that shows it. Stop at 25, or earlier if the same fault hits ten in a row.

## Merge order for the open pull requests

Use merge commits, not squash, for pull requests stacked on each other: a trial replay hit text conflicts at 9 with merge
commits and 29 with squash. Change a stacked pull request's base to main first, or it lands on its parent's branch.
No combination was run as code. Check the list again before using it: pull requests were still opening and merging.

| Wave | Pull requests, in order | Why |
|---|---|---|
| 1 | 371, 405, 406, 408, 409 | Stops reading sites whose terms or robots.txt bar it. Small, and each branch sits on the one before, so merge in exactly this order. The loader queued now still reads from main without them. |
| 2 | 389 | Faster tests, coverage pages out of git, and a check on database step numbers. Everything after it queues for less time. 14 open PRs change coverage-family pages and most will show a one-time 'deleted by main' conflict: accept the deletion. |
| 3 | 401, 410, 411, 374, 383, 407, 385, 299 | Stops loads and index exports losing data. 401 replaces 359. 401 conflicts with 371 in lake.py; 411 conflicts with 410 in lake.py. 410, 411 and 385 arrive switched off. |
| 4 | 338, 381, 386, 400, 361, 391, 392, 353, 393, 384, 390 | The weekly match, bottom of the stack first. 381 carries 357. 386 conflicts with the current 338 in resolve.py. Once 400 is in, every match run stops until its owner lookup is built once, so do not turn the weekly match on before that. The hosted match is switched off today, so merging starts nothing. |
| 5 | 331, 354, 394, 399, 402, 397, 339, 355, 358, 388, 403, 404, 398 | Which debts are paid, counted once, and in what order; mortgages tied to parcels. 399 carries 360. 394 conflicts with main in tests/test_search_index.py. 339 adds database step V0066, the only new number open. |
| 6 | 373, 368, 380, 396, 412 | Search answers and lead values. 380 carries 378 and 379. 368 conflicts with 373 and with 355 in search_index.py. |
| 7 | 356, 376, 387, 395, 413, 333, 332 | Mostly configuration and new sources. 376 conflicts with 403 in liens.py; 376, 387, 395 and 413 all add lines to docs/sources/blocked-alternatives.md (keep every line). 333 and 332 ask in their own text not to be merged before the owner reads them. |

**Close, after a look:**

- PR 302: All of its tests are in main's tests/test_data_loss.py (the only names that differ are extra ones on main). Conflicts with main.
- PR 359: 401 contains its commits and its text says to merge 401 instead.
- PR 360: 399 carries its one commit. Close once 399 is in.
- PR 357: 381, 384 and 390 contain it. Close once 381 is in.
- PR 378: 380 contains it. Close once 380 is in.
- PR 379: 380 contains it. Close once 380 is in.
- PR 367: Bowling Green KY. A project note dated 2026-12-28 says the city's site policy bars re-use without written permission. The PR checked robots.txt; re-read the policy page before closing.

**Leave open for now:**

- PR 330: draft; prototype nothing else reads
- PR 351: draft on 330; last CI run failed; its text says nothing to merge
- PR 369: draft; needs a yes to apply
- PR 375: draft
- PR 382: draft; no caller yet

## Only with spare usage

Real work, but it can wait. Not worth it at normal limits unless a job above runs dry.

- **Use Florida mortgages in the match and load their property links.** Equity in Florida counties starts to account for mortgages the clerks recorded. Today the match reads mortgages from four places in the whole country, and none is in Florida.
- **Use late and corrected county documents instead of only setting them aside.** A judgment or payoff the county indexed late, or corrected, reaches search and the match.
- **Read the Osceola and Erie days that are over the site's 1,000-row limit.** At least 98,000 missing name rows from Osceola FL and Erie NY, on their busiest recording days.
- **Remove the doubled Detroit tickets and settle files from two different builds.** 221,948 Detroit judgments stop counting twice, and search and the match read the same rows for the statewide parcel lists.
- **Give the command line the same fixed answers as the search tools.** Looking someone up from the command line shows what was searched and how old it is, and no longer loses the debtor behind a big company agent.
- **Read the sheriff sale lists and unpaid utility bills we already store.** Foreclosed owners on 14 Pennsylvania sheriff sale lists, and people with unpaid city bills in Minnesota and Ohio, become visible as debts tied to a property.
- **Repair the doubled names in nine Texas counties.** Company judgment debtors in counties such as Washington, Llano and Falls TX can match a property owner. Today their names are stored twice in a row, so they never do.
- **Use Volusia and Indian River judgments that name one debtor.** Judgments from two Florida counties whose indexes hold about 1.77 million documents can produce leads, without pulling in garnished employers or other lenders by mistake.
- **Register the finished debt lists still outside the system.** Roughly 60 finished tax, water and court lists in Wisconsin, Ohio, Kentucky, Virginia and California can be used, including 26,739 California wage judgments.
- **Say who owes on indexes that do not label the sides.** Judgments in places such as Fayette KY and Marion WV can suggest a debtor for review, where today they name nobody as owing.
- **Keep both Texas and national Tyler loads working on judgments first.** The two allowed loading places stay busy with counties that hold the most judgments, and Wayne County NY judgments arrive with amounts and addresses.
- **Find what the old branches still hold, then clear them.** Any county source built and then forgotten is found, and the branch list is short enough to read.

## Drop

Looked at and left out.

- **Wire the assignment rule (PR 397) and debtor-side guess (PR 370) into live answers.** Both work, but each waits for Brandon's own yes and neither changes which leads are found this week. PR 370 is a proposal from names alone.
- **Store which side gave way on New York subordinations.** PR 402 shows it would settle 94 of 178 sampled papers, but it needs a third reload of the same source. Add it to the New York City reload only if the loader change is ready by then.
- **Reload NYC OATH judgments by hand so 2.5 million paid ones close.** config/refresh.yaml:1273 already rebuilds it on the weekly rule, and PR 336 merged the paid mark on 2026-12-28. PR 403 closes 912,787 more. Check that the refresh ran instead of adding a load.
- **Read dismissal dates for CourtListener bankruptcies.** PR 336 counts 13 of 50 bankruptcy cases with this cause, but it is a federal adapter change and belongs to that area.
- **Store person facts behind 'same name, not confirmed' in search.** PR 381 writes same_name.parquet and asks the search session to load it. It explains a lead but changes none.
- **Close the 118 old alert issues.** PR 335 replaced them with one self-updating issue; closing the old ones changes no lead. The alarms workflow had 0 runs at 22:30 UTC Dec 28, a few hours after its merge, so press 'Run workflow' once.
- **Reload Douglas WA, Chester PA and the six sources lost on Dec 25.** Already done. Storage on Dec 28: Douglas 13,594 of 13,594 instrument files, Chester 638,177 documents, and Butler, Copiah, Polk OR, Falls, Comanche and Forsyth all marked finished.
- **Fill the December bankruptcy gaps by hand.** The feeds no longer hold those days. CourtListener's quarter-end docket file is already due for a quarterly rebuild (config/refresh.yaml) and should cover cases opened to Dec 31, though not discharges or dismissals. Check it in January.
- **Repair LA tenant buyouts, Delta TX, Rio Grande CO, Chelan WA, Marshall and Cabell WV.** Small: 70 to 6,433 rows each. Only on spare usage, as part of the next stored-data audit.
- **Stop the nightly check reporting 52 Tyler sites as down.** They answer 403 to GitHub's machines, while sessions load them. Noise in the alarm, no lead changes.
- **Retry Chase and Furnas NE, Lincoln MT and the last days of Coryell and Mitchell TX and Pickens SC.** The sites answer with errors or short lists; the loader already retries them every 6 hours.
- **A plan for all 73 unfinished counties.** docs/night_queue.md already ranks and assigns them; repeating it would create double loads.
- **Run a second random-history study of the loader.** PR 401 ran 24,300 histories. The remaining risk is the real bucket, which is in the merge job.
- **Add the documents search to the search tools.** PR 340 left it, but no shared document text is stored: it was proven on 60 federal opinions kept locally, and Utah text is switched off (src/equity/documents.py). It would find nothing about a debtor today.
- **Finish the mentions table so search reads straight from storage.** PRs 330 and 351 are drafts with 200 of 200 Ohio lookups right. It is a second way to search costing about 225 GB of downloads for the country; add the missing judgments to the existing index first, then decide.
- **Build the full 145 GB index in state slices.** docs/search.md recommends it, but it needs a rented machine with about 250 GB and a decision; the judgments are the part that changes leads now.
- **Approve all the drafted state rules.** 1,632 state drafts, 563 of them with no value. Only the time limits change an answer today.
- **More saved searches.** 47 exist, 41 of them over match runs, and none runs by itself. Running them comes first.
- **Check property for the 12,595 ranked federal judgments.** PR 333 says property is not checked. Worth doing after the index holds the missing sources; federal records belong to another area.
- **Search patents, receiverships or trademarks faster.** PR 412: the index has no rows for patents and no source for receiverships.
- **Reminders and calendar entries from the deal ledger.** Nice to have; changes no lead. Renewal deadlines need approved state rules first.
- **Fold the holder's phone and email into the intake sheet.** The project's plan says never to store phone numbers or emails; leave blank.
- **Give special assessment lists to the weekly match.** 18 stored lists, but these are levies and not unpaid debts (config/debt_kinds.yaml:19).
- **Read the six Medicare owner files and Form 5500 in the match.** Stored and unread, but PR 337 estimated under 1% usable matches and the Medicare files give companies no address.
- **Join Harris County TX district court addresses to its judgments.** Measured on 2026-12-28: only 951 of 25,647 stored judgments appear in the address file, and 850 have a defendant address. Worth revisiting as daily files build up.
- **Use New York City landlord registration contacts.** 822,451 stored names, but tying them to a building needs a second dataset that is not loaded, and the gain is not measured.
- **Load mortgages for GA, NC, AL, LA, MI and IN.** docs/sources/recorder-sources.md:453-468: the main sources are paid, behind a login or closed by robots.txt.
- **Load Washington State superior court judgments.** Held for an owner and lawyer ruling, so there is nothing to code yet.
- **Load King County WA sales.** PR 395: 114,242 sales need Brandon to accept a public records law statement first. A decision, not a job.
- **Work through the 664 catalog finds ranked by title.** PR 395 has not opened them, so the yield is unknown. Use what is already stored first.
- **Read HUD homes and federal judgment registrations.** 622 and 1,567 rows; too small to change many leads.
- **Load Bowling Green KY fines.** PR 367 is an open draft with about 632 citations. A saved memory note says the site's terms rule it out, so that conflict must be settled there.
- **Add last sale, permit and zoning layers to the match.** Stored and unread on purpose: they name no debt.
- **Privacy sweep of the saved test samples.** Checked: 448 sources have JSON samples the privacy test skips because they declare no name fields. A search of their named columns found three with names, two land-bank owner columns and one plaintiff column. Values were not reviewed, and names inside raw HTML were not checked.
- **Renumber clashing database steps.** No live clash. 339 alone adds V0066; 351's old V0064 clears when it takes main. PR 389 adds the check.
- **Tests for the 140 code changes the nightly check says no test notices.** Issue 362 lists 140: liens_ahead 55, claim_events 40, holders 35, resolve 9, orgs 1. Real gaps, but PRs 354, 388, 399 and 403 rewrite part of that code. Recount after wave 5.
- **Merge the lookup-from-storage prototype (330, 351).** Drafts that nothing reads; 351 says nothing to merge.
- **Pay for more GitHub machines.** A paid step. Measure PR 389 first.
