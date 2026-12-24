# Four pieces of work for four sessions

Chosen 2026-12-24 from the research in [next_steps.md](next_steps.md), most valuable first.
"Measured" numbers were read that day from storage state files, the index manifest or GitHub job
logs. "Reported" means another session said so and it was not re-checked.

| # | Work | Why | Owns |
|---|---|---|---|
| 1 | Make the weekly match finish | 5 of 78 state runs finished | `match.yml`, the functions in `resolve.py` |
| 2 | Bring the unmerged sources onto main | 1,995 of 3,639 stored sources are not registered there | merging, `config/`, `STATES` in `resolve.py` |
| 3 | Make the search index hold everything, and stay fast | the index lacks 76% of judgments | `search_index.py`, `search.py` |
| 4 | Stop bad or changed data being stored unnoticed | field changes only raise an advisory alert | the check code and its tests |

**Shared file.** About 25 unmerged branches edit `src/equity/matching/resolve.py`, mostly to add
sources. Session 2 alone edits its `STATES` table; session 1 alone edits its functions.

**Left out.** The federal count is answered: 36,319 federal civil judgments in ten years, already
loaded. The PR 310 check is small: its author sampled 28 Orleans NY judgments (25 creditor to
person, none reversed), and it fits inside session 2.

## 1. Make the weekly match finish

Measured, run 50778706763: 69 of 78 state runs were cut off at the 4-hour limit, 4 failed, 5
finished (AZ-COCHISE, AZ-PIMA, LA-EBR, NH, NJ, about 25 minutes each). FL, NY and TX-HARRIS each
filled the 30 GB temporary-space cap set by `TEMP_LIMIT` in `resolve.py`; MI-DETROIT died on a
broken download. Why the 69 are slow is not proven. National debtor lists are the suspect.

```text
Repo brandonoscar/equity. Read docs/four_sessions.md and docs/next_steps.md on branch claude/sweet-sagan-tgmsto first. You are session 1 of 4: make the weekly match finish for every state.

Facts: GitHub run 50778706763 finished 5 of 78 states. 69 hit the 4-hour limit. FL, NY and TX-HARRIS filled the 30 GB temp cap (TEMP_LIMIT in src/equity/matching/resolve.py). MI-DETROIT died on a broken download that was not retried.

Do this in order:
1. Add step timing, run one slow small state (AK) here, and name the slow query with its measured time. Do not guess the cause.
2. Fix that query, the temp-space use and the download retry. Prove on AK and one state that already finishes (NH) that matches are identical before and after, or explain every difference.
3. Open a pull request with before and after times. Do not merge it.

You own .github/workflows/match.yml and the functions in resolve.py. Do not edit its STATES table (session 2 owns it), search_index.py, or adapters. Changes under .github/ need my review. Write nothing to storage: compare results locally. Ask me before starting a full 78-state run. Do not message other sessions.
```

## 2. Bring the unmerged sources onto main

Measured: the 1,995 unregistered sources hold 32.5M parcel rows, 28.1M owner rows, 35.7M
documents and 598,433 judgments (sources can overlap). Largest branches: `parcel-owner-layers`
557, eight `clear-*` 388, `county-parcels-r2` 344, four `lane-*` 283, `quirky-curie` 249.

**Pasting this message approves merging those branches to main.**

```text
Repo brandonoscar/equity. Read docs/four_sessions.md and docs/next_steps.md on branch claude/sweet-sagan-tgmsto first. You are session 2 of 4, and the only one that merges source branches.

Goal: get the 1,995 stored sources that main does not know about registered on main.

1. List each branch, its sources, and which sources appear on more than one branch. Skip any branch a running session is still pushing to.
2. Merge in small pull requests: parcel-owner-layers, county-parcels-r2, quirky-curie, the four lane-* branches, then the eight clear-* branches. I approve merging these once CI is green and no check was weakened.
3. Where two branches built the same county, or a merge would drop a source, stop and ask me which to keep.
4. After each merge, report how many stored sources are still unregistered.

Leave PR 308 and great-fermi to the session already on them. Do not merge PR 299, 302, 310 or 311. For PR 310, check the Orleans NY JUDG and Wayne NY debtor and creditor sides against its fixtures and tell me the result.
You own config/ source lists and the STATES table in src/equity/matching/resolve.py. Do not edit that file's other functions, match.yml, search_index.py or the check code; if a branch changes them, leave that part out and list it. Do not load or delete stored data, delete branches, or message other sessions.
```

## 3. Make the search index hold everything, and stay fast

Measured: the shared index (exported 2026-11-28) has 864 sources and lacks 2,775 stored ones: 76% of
judgments (1,560,130), 67% of documents, 65% of names and 30% of parcels. From `docs/search.md`,
not re-timed: name search 1.21 s median, parcel lookup about 8 s, fact sheet about 30 s.
Estimate: a full index would be about 130 GB, against 48 GB now. Each pull is billed.

**Pasting this message approves one billed index download of up to about 49 GB.**

```text
Repo brandonoscar/equity. Read docs/four_sessions.md, docs/next_steps.md (branch claude/sweet-sagan-tgmsto) and docs/search.md first. You are session 3 of 4: make the search index able to hold every stored source and answer faster.

Facts: the shared index lacks 2,775 of 3,639 stored sources, including 76% of judgments. A full one is estimated at 130 GB. Parcel lookup takes about 8 s and a fact sheet about 30 s on the old index.

1. Check free disk, then pull the index once. I approve that one download.
2. Time name, address, parcel, fact sheet and lead searches, cold and warm. Save the numbers.
3. Fix the slowest ones. Results must stay identical.
4. Add a sample of the missing sources locally and measure real size and build time per million names. Recommend one full index or a split (for example by state), with costs.
5. Open a pull request. Do not merge it, and do not publish or rebuild the shared index: that waits for session 2's merges and my yes.

You own src/equity/search_index.py, search.py and docs/search.md. Before editing, check the open branches great-fermi, search/lead-searches-q3a, search/lien-stack-q3b and search/court-land-index-q1, which touch the same files. Do not edit the matcher, workflows or adapters. Do not message other sessions.
```

## 4. Stop bad or changed data being stored unnoticed

Measured: refreshes refuse only an empty result or one that lost over half its rows. A dropped
field raises an advisory alert. Harris TX civil judgments lost `Post-Judg Int Rate`, and Cincinnati
permits lost address and ZIP. 12 of 29 sampled parcel files lack 7 newer columns.
Reported: Douglas WA is missing 398,395 of 427,420 documents, and 327,826 Chester PA rows carry
the wrong day.

```text
Repo brandonoscar/equity. Read docs/four_sessions.md and docs/next_steps.md on branch claude/sweet-sagan-tgmsto first. You are session 4 of 4: guard against schema drift and find damaged stored data.

Facts: refusal() in src/equity/refresh.py checks row counts only. fields_changed in health_history.py is advisory. Harris TX judgments lost Post-Judg Int Rate and Cincinnati permits lost address and ZIP.

1. Read PR 299, PR 302 and branches refresh-data-loss, empty-sale-lists and the lane-* changes to refresh.py. Reuse what works and do not rebuild it.
2. Add a check that refuses a refresh when a field we use disappears or goes mostly blank, and keeps the last good copy. Test it with the Harris and Cincinnati cases.
3. Write a read-only audit of stored files: missing columns, missing parts, wrong dates. Use at most 8 connections. Run it over every source and give me the list, worst first, with counts. Confirm Douglas WA and Chester PA.
4. Open a pull request. Do not merge it.

You own refresh.py, health_history.py, the storage checks in lake.py, src/equity/quality/ and their tests. Do not edit the matcher, search code or config source lists. Changes under ci/, .github/, tests/golden/ or Makefile need my review. Do not reload, repair or delete stored data: list what needs it and ask me. Do not message other sessions.
```

## Not checked

- Why the 69 match runs are slow, and whether 30 GB is the runners' real ceiling.
- Search times on the current index, and the 130 GB estimate.
- Whether the largest branches still pass CI against today's main.
- The damaged-county counts, apart from being reported by other sessions.
