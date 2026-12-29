# Review of pull requests 401, 410, 411 and 359

Read on 28 December 2026 by a session that wrote none of them, looking for ways to lose stored
data. Read at `7c9fb91a` (401), `62c85d0b` (410), `aec03b8e` (411) and `83a91feb` (359), each
merged with main at `ba361158`. The first three gained one commit during the review (`74630581`, a
Windows fix): the review tests were run again on it with the same result. Nothing was changed on
their branches, in storage or on any site.

| Pull request | Verdict |
|---|---|
| 401, uploads that replace nothing newer | **Do not merge as it is.** One new way to delete stored data (finding 1), and five more new faults. |
| 411, one load per website at a time | Carries 401, so it waits for 401. Safe switched off. Do not switch it on (`SITE_LEASE=1`) before findings 1 to 3. |
| 410, add new days to a finished source | Carries 401, so it waits for 401. Safe switched off. Do not switch it on before findings 1 to 4. |
| 359 | No new fault found. The older faults that 401 sets out to fix are still there. |

## Tests

The three test files here fail **on purpose**: each failure is one finding. They are kept out of
`tests/` so no build runs them. To see a finding, on the pull request's branch:

    cp docs/reviews/2026-12-28/*.py tests/          # from this branch
    uv run pytest --no-cov tests/test_review_401.py

| File | Result on its branch, run again by the reviewer |
|---|---|
| `test_review_401.py` | 401: 10 fail, 7 pass. On 359: 4 fail, 13 pass. On main: the same 4 fail |
| `test_review_410.py` (with `frozen_410.py`) | 33 fail (22 are finding 3), 30 pass, 8 skipped |
| `test_review_411.py` | 7 fail, 3 pass |

The repository's own full suite, with each pull request merged into main:

| | Passed | Failed |
|---|---|---|
| 401 | 7,568 | 0 |
| 410 | 7,593 | 1: `test_only_limits_push_and_pull_to_the_named_sources`, finding 2 of 401. It passes most times |
| 411 | 7,587 | 0 |
| 359 | 7,545 | 0 |

## 401: uploads

Lines are of `src/equity/lake_sync.py` at `7c9fb91a`.

1. **New: a plain push can delete a longer stored build.** A machine holds an old, once refreshed
   copy without a `_base.json` (every copy made before this change). Its push counts as a mirror,
   so stored days it lacks are deleted. `_newer_rebuild` 551, `_replaces` 732, `_make_room` 786.
   Test: `test_a_plain_push_of_an_old_refreshed_copy_deletes_no_longer_build`.
   Fix: without a base only `--mirror` may replace, and a push is refused when storage has
   finished days the copy lacks.
2. **New: pushing many sources at once stops now and then** with "dictionary changed size during
   iteration" (`_unstored`, 858): all sources of one push share a table that each walks while the
   others add to it. It came up by itself in a full test run of 410. No data is lost, but the push
   stops with rows stored and their state not, and sources not yet started are skipped. 410 and
   411 carry the same code; 359 does not. Test:
   `test_many_sources_pushed_at_once_do_not_trip_over_each_other`.
   Fix: walk only this source's folders, or keep one table per source.
3. **Older, not closed: an old copy replaces a newer stored refresh.** New with 401: `pull-state`
   marks such a copy as level with storage when it is not. `_missing` 471, `_merge` 1015.
   Test: `test_a_stale_legacy_copy_does_not_replace_a_newer_stored_refresh`.
4. **New: a refused `--mirror` push is refused for good.** The claim that a copy that is behind
   "can always go on" is false.
   Test: `test_a_mirror_refused_as_behind_can_go_on_after_a_pull_state`.
5. **New: a refresh whose upload fails is never refreshed again by the schedule.** `_withdraw` 810
   takes `_counts.json` away, and `refresh.due` skips a source without it. 133 sources that the
   hosted loader does not rebuild would wait for a person.
   Test: `test_a_refresh_push_that_failed_is_still_refreshed_by_the_schedule`.
6. **New: a large state file can be stored once and never again.** Storage names a file sent in
   pieces with a tag that is no MD5, and `_store_state` 905 compares it with one. The size at which
   the real bucket does that was not tried.
   Test: `test_a_large_state_file_can_be_pushed_again`.
7. **New, unlikely: a source whose state has more finished days than its plan loses their only
   copy.** `_make_room` 797, `_delete_parts` 840. A read-only scan would tell whether any has.
   Test: `test_a_legacy_state_with_a_shorter_plan_keeps_its_data`.
8. **Older, now wider: a refresh beside an idle push leaves old rows under new markers.**
   Test: `test_one_refresh_beside_an_idle_push_keeps_its_data`.
9. **Older: two loads of one source at once can mix one day.** The claim that only two refreshes
   can is false. Test: `test_two_loads_at_once_do_not_mix_one_day`.

Its own 67 storage tests pass. Its simulator never models old markers, old code beside new,
polled sources, failed requests or tags that are no MD5, which is where the findings are. A full
`pull-state` makes about 3,660 more list requests. Its 24,300 histories were not run again.

## 411: one load per website

No data loss found. Switched off, nothing changes but the limit on Tyler sites. The claimed 19
tests and 3,000 histories were run and pass.

1. **A storage request that hangs lets a load read past its lease**, by up to about 36 minutes, so
   two loads can read one site. `site_lease.py` 125-146.
2. **One build that is killed ends the run for every other source of its website.** `run_all`.
3. **"The site is busy" counts as a failed refresh** (`refresh.py` 427-432) **and as a failed job
   in the alarms** (`alarms.py`, `count_work`). Both are claimed not to happen.
4. **Sources of one website get different leases**: five of `data.fcc.gov`, and those of
   `data.cms.gov` and `data.transportation.gov` (`_host`, `lake.py` 634); five sites are named
   both with and without `www`.
5. **A take whose answer is lost locks the site for 30 minutes.**

To confirm: the Tyler group also holds nine Colorado treasurer lists and five EagleWeb counties,
because they are on `tylerhost.net`.

## 410: extending a finished source

Nothing run here overwrote or deleted a finished part.

1. **A day that failed drops out of the plan, and "checked through" then covers it.** Any one-day
   site error does this. `extend.py` 270-318, read by `source_dates.py` 101-121. Related: for
   sources planned by from and to, the date becomes the day of the run.
   Tests: `test_a_failed_day_is_not_reported_as_read`,
   `test_a_window_source_is_not_reported_as_read_through_the_run_date`.
2. **A one-day window stops a source for good.** `tn.davidson.circuit_judgments`, run weekly, is
   refused from its second week. `ga.dougherty` and `ga.newton` can be. `extend.py` 100-122.
   Test: `test_weekly_runs_keep_a_real_county_going`.
3. **Stopped while it renumbers files, it files days under the wrong date**, silently, on a machine
   that keeps its disk. Unlikely. `extend.py` 294-304.
   Test: `test_finish_stopped_anywhere_mixes_up_no_days`.
4. **One failed day throws the whole second reading away**, and nothing says so. `extend.py` 354.
   Test: `test_one_failed_day_does_not_hide_the_whole_second_reading`.
5. **An evening run reads a day that is not over in the county.** 23 sources have a lag of one day,
   and one of the four daily runs starts at 00:47 UTC. `extend.py` 159.
6. **The guard against empty answers is weak**: it takes the usual volume from the oldest days in
   the 72 plans that list the newest first, and lets a small source lose every document.
7. **A month read before it ended is later taken as whole.** No configured plan does this today.

The other claims checked hold: 163 of 167 hosted sources, a second run on one day adds nothing,
finished parts keep their numbers. For 332 of 337 the reviewer counted 331.

## Not checked

The real bucket and stored plans, live sites, a full disk, a clock that is wrong (read in the code
only), 410's 3,000 random histories, and how these four work together or with 371.
