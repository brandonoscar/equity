# Review of PRs 385, 398 and 407 (December 28, 2026)

Three reviewers who had not built the changes tried to break them, one per PR. The findings marked
**rerun** were reproduced a second time. Nothing in the three branches was changed. The tests that
show each fault are next to this page as `.py.txt` files: copy one into `tests/` of the PR's branch
and run it. The ones for 385 and 398 need the PR's owner lines added first (`test_zz_review_398.py`
prints the lien order; run it with and without them), and 385's needs `PYTHONPATH=src:tests`.

| PR | Verdict |
|---|---|
| 407, short days | **Do not merge as it is.** One fix it describes is not in the code, and one can lose documents without a warning |
| 398, impossible dates | Safe to merge: nothing uses it. **Do not add its "Lines for the owner" yet**: they overstate equity |
| 385, wrong-shaped days | Safe to merge: nothing uses it. **Do not switch it on**, and do not trust its trial mode yet |

## PR 407: days cut short

1. **The BIS split does not exist (rerun).** The PR says the BIS loader asks a full day again by
   document type. `bis_lookup.py` is unchanged and nothing calls `by_type` for it: a full day still
   makes one search and stays cut. Avery NC 2024-02-13 is such a day.
   *Reproduce:* `test_bis_full_day_is_split`.
2. **Missoula MT can lose documents and drop the warning (rerun).** The site answers an empty list
   when its index is down. The whole-day answer is guarded against that, the per-type answers are
   not (`missoula_research.py`, `ask`). An outage part way stored 5 of 7 documents with no issue;
   the old loader always flagged a full day. A split makes about 135 requests over 7 minutes.
   *Reproduce:* `test_missoula_index_down_mid_split_is_flagged`.
   *Smallest fix:* refuse the day when a type returns fewer documents than the whole-day answer
   already held of it, and ask the health day again after the split.
3. **Unread warnings are not disclosed.** `codes_of()` in `completeness.py` returns nothing for a
   source with no loader on the branch, so its warnings are never opened and the report does not
   say so. 16 such sources have warnings on 12,874 days. Madison MS is missing 9,134 rows and
   shows a blank; it would rank third. Stanislaus CA is not on the list, though 12 of 200 sampled
   days were refused as too large.
   *Smallest fix:* for a source without a loader, look for every code in `SHORT_CODES`.
4. **Missoula: a type in neither the config nor the first 500 rows is lost silently (rerun).**
   Unlikely today, as the config lists all 136 types. *Reproduce:*
   `test_missoula_type_not_in_config_nor_first_answer_is_flagged`.
5. **LandmarkWeb counts rows, not documents (rerun).** A page that repeats one row and leaves
   another out passes. *Reproduce:* `test_landmark_repeated_row_hides_a_missing_document`.
6. **DuProcess gives a false alarm (rerun):** documents of excluded types still count in the site's
   total, so a whole day is marked short. No data is lost.

Its other counts match its own files. A bot check in the middle of a split stops the source and
stores nothing. The published lists hold only source ids, dates, codes and counts.

## PR 398: impossible dates

All of these appear only once the lines in `docs/date_rules.md` are added.

1. **A senior mortgage with an old bad date stops counting (rerun).** The lien order needs a date,
   and the lines blank a bad one. A $150,000 mortgage dated year 1, ahead of our judgment on a
   $200,000 property: equity behind the judgment goes from $50,000 to **$200,000**, in the leads
   table, in `judgments_ranked` and in the lien stack, with no flag.
   *Reproduce:* `test_show[mortgage0001]`, with and without the lines.
   *Smallest fix, before line 5 goes in:* count an open lien without a date as an unknown amount
   ahead, so equity is unknown and not gross.
2. **A lien dated in the far future jumps from last to first.** A judgment dated 7202 goes from
   rank 4 with equity unknown to rank 1 with $200,000.
   *Smallest fix:* give a lien without a date no rank and no equity.
3. **An open lien can vanish (rerun).** Line 7 leaves an undated lien out of
   `temporal.open_encumbrances_as_of` with no count. *Reproduce:* `test_temporal`.
4. **`latest()` can still date a run by a listed sale.** It compares with today, not with the day
   the file was read: the same New Jersey files give 2026-12-07 now and 2027-06-17 if run next June.
5. **Vermont's probate calendars hold future hearings on purpose** in `docket_entry.entry_date`,
   which has a past-only rule. Not stored yet, but in `config/refresh.yaml`.
6. A sale date in 2120 (`forced_sale.scheduled_on`) or 2099 (`tax_sale_event.event_date`) passes.

**How likely:** rare. In the 28 late-dated sources read, no impossible recording date was on a
mortgage. Nine of the PR's counts were read from storage again and are exact. The gate change
fails no build.

## PR 385: wrong-shaped days

All of these appear only once the lines in `docs/day_shape.md` are added.

1. **The trial mode hides what the stop would do (rerun).** With `on=False` refused days enter the
   history, and one all-or-nothing day blinds that measure. Ten damaged days gave three warnings.
   On Falls TX's real days, `on=True` stops the load at 121 of 201 days; `on=False` prints one
   warning. So "no source would have been stopped" is not true for one of its eight counties.
   *Smallest fix:* keep flagged days out of the history in both modes, and print "would have
   stopped".
2. **One odd day keeps a source unfinished for ever (rerun).** If the county gives the same answer
   again, the day is refused on every build, `_counts.json` is never written, and the weekly match
   counts the source as missing. The only way out, `accept`, turns that measure off for 20 days.
   *Smallest fix:* accept one day, or store a day whose second answer is the same, with its note.
3. **"The last 100 days" are the 100 highest part numbers, not the latest dates (rerun).** 75 of
   the 361 sources planned offline load newest first, so they would be compared with 2016. After a
   new plan numbered from 0, new days never enter the history.
4. **Ordinary loads would stop:** Knox OH at part 208 of about 500, Volusia FL at part 81 of 340.
5. **The lines for `refresh.py` crash.** `STOPPED` is not imported there: every scheduled refresh
   would fail with a `NameError`.
6. **`accept` fails on another machine (rerun):** it reads files `pull-state` does not bring.
   Loads run on GitHub, so that is the usual case.
7. Its own tests fail once the lines are in: 5 with `on=False`, 2 with `on=True`.

The 0.6% of false alarms cannot be remeasured from the PR: no command in it judges each day against
the 100 before. The history file holds counts and patterns, no names or numbers.

## All three together

The three merge onto `main` (ba361158) without conflict. The whole suite passes with all of them applied and
the owner lines not added: 7,609 passed, 1 skipped. So no existing test sees any fault listed here.

## Not checked

- No county site was contacted, so the live runs PR 407 reports were not repeated.
- PR 407: 449 build records were not downloaded (limit on downloads), so more unread sources may
  exist.
- PR 398: the full 12,346 / 59 / 86 totals, New York ACRIS, the Massachusetts sales list,
  `sale_watch` and the source configs it lists.
- PR 385: Klamath, Lincoln, Malheur, Tillamook, Umatilla, Wasco and Missoula; two machines at once.
- Findings without "rerun" were seen by one reviewer only.
