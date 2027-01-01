# Repairing the days that were cut short

35 sources hold days for which the site counted more rows than were stored. The days came from a
read-only scan of the stored warnings (pull request 407, `docs/short_days.csv`). This page says,
for each source, what is missing, what was fixed and what to run. **Erie, Westchester and six Oregon
sources are replaced (see the end); the others are not.** Replacing stored days needs the owner's
yes, source by source.

## What to run

    uv run python -m equity.quality.repair_days read    <source>          # reads the site, stores nothing
    uv run python -m equity.quality.repair_days replace <source>          # shows what it would do
    uv run python -m equity.quality.repair_days replace <source> --yes    # stores the ready days
    uv run python -m equity.quality.repair_days undo    <source> <stamp> --yes

The days of each source are in `docs/repair_days.csv` (182 days). `read` can be stopped and started
again. `replace` saves the old files under `derived/repair_backup/` first, checks the copies,
touches only days that lose nothing, and deletes nothing. If it stops half way, it prints the
`undo` command that puts the old files back. A day is left alone when a stored document, its type,
or a name, creditor, link or amount on it would be missing afterwards.

`undo` changes nothing when a saved file is missing, or when a day was stored again since. Of two
repairs of one day, undo the later one first. After an undo the days must be read again. After a
crash, another machine can undo once the lock has lapsed, at most 3 hours later.

`replace` refuses a source that has not finished loading, for the machine that loads it would put
the old days back. Run it only while no load of that source is running. A machine that still holds
an older copy can't put the old days back: its push is refused until it pulls the state. The six
Oregon sources repaired on 29 December 2026 were stored before that rule, so an older copy of those
must not be pushed. The search index shows the new rows after its next build.

## Ready, in this order

One day of each was read end to end on 28 December 2026 and compared with what is stored.

| Source | Days | Stored now | Reading time | Trial day: stored, then read | Command |
|---|---|---|---|---|---|
| Osceola FL recorder | 124 | 65 MB, 1,113 files | 12 to 20 hours | 2020-07-23: 439, then 459 documents and 2,462, then 12,756 names | `read fl.osceola.recorder_index` |
| Modoc CA recorder | 1 | 28 KB, 7 files | 5 minutes | 2023-06-07: 3, then 391 documents | `read ca.modoc.recorder_index` |
| Sandusky OH liens | 3 | 0.9 MB, 42 files | 1 hour | 2017-10-13: 198, then 233 judgments | `read oh.sandusky.judgment_liens` |
| Butler OH area 2 court | 2 | 57 KB, 17 files | 10 minutes | 2019-05-28: 1, then 3 judgments | `read oh.butler_area2.county_civil_judgments` |
| Missoula MT recorder | 7 | 2.5 MB, 49 files | not measured | not read yet. The site gives no count, so these days keep a warning | `read mt.missoula.recorder_index` |

Reading times are estimates from the trial days. Every trial day kept all it had.

- **Osceola and Erie** show 1,000 rows of a search and no more. A code that goes over is now asked
  again by the first letter of the party name, then the second, until it is whole. The largest day,
  11,305 rows of one code, came back whole.
- **Modoc** keeps its warning too: the site says it cut the deeds of that day.
- **Sandusky and Butler** read only the first 250 rows. All pages are read now. On both sites a
  case opens only while the page that lists it is the last one shown, so cases are opened page by
  page. Seven other Sandusky days were cut too, but the missing pages hold no new case.

## Orange CA: do not repair yet, there is a larger fault

Its 11 days are the eight busy days of 12 to 21 December 2016 (cut deeds, reconveyances and
substitutions) and 2020-09-01, 2021-09-08 and 2021-10-21 (cut state tax liens or releases).

Checking them turned up a fault in every day read since the source began to read by document
number. A paper that is both a substitution of trustee and a **reconveyance**, the release of the
deed of trust, shows in that search as a substitution only. The release and the borrower's name
are not stored, so a paid-off loan still looks open.

- On the eight 2016 days, read by type, 3,194 papers carry the substitution code and only 181 of
  them are not reconveyances as well: 94% are both.
- In every 25th stored day file from 2019 to 2026 there are 22,717 papers stored as substitutions.
  Carried over to all 1,871 days with documents, that is **about half a million releases missed**.
  This is an estimate, not a count.

Fixed for days read from now on: the substitutions are searched by type as well and take the title
and names shown there. That search shows 320 to 470 papers a day; the ones beyond it are marked
`search_capped`. The days already stored stay wrong until they are read again. That is most of the
source, so it is the owner's decision and has no command here. Until then an open deed of trust in
Orange is not evidence that the loan is unpaid.

## No repair needed

- **Hudson NJ, Grand CO, Santa Rosa FL, Duval FL, Nevada CA, Douglas WA, Pickens SC, Dauphin PA,
  Horry SC, Chelan WA** (2,716 days). The site lists some entries twice and counts both. Read
  again: every day of Pickens (37), Douglas (30), Dauphin (13), Horry (8) and Chelan (1), and 40
  days each of Hudson, Grand, Santa Rosa, Duval and Nevada. In every one the gap was those repeats
  and nothing was missing. The other days were not read. New loads no longer warn about repeats;
  the stored warnings stay.
- **Lowndes MS** (1 day): all 2,055 rows are stored. The warning was wrong (fixed in 407).

## Cannot be repaired from here

| Source | Days | Why |
|---|---|---|
| Gilchrist, Wakulla, Suwannee FL and Eureka NV sales | 38 periods | The site counts sales it lists on no page |
| Yancey and Avery NC | 2 | The site now shows a bot check. Stopped there |
| Hamilton OH | 3 | The site refuses us |
| Burlington NJ | 6 months | In June 2023 one court decree fills the 2,000 rows shown. No sign of a lost document, no proof either. The other five months were not looked at |
| Madison MS | 8 | Stopped at 2,000 documents. No settings for this county are on main |
| Tooele UT | 1 | 10,500 items on 2017-06-10. The five pages looked at hold only "SCANNED IMAGES", so probably a bulk import |
| Westchester NY judgments | 1 | 3 of 1,127 rows, under names no letter search reaches |

## Replaced on 29 December 2026, with the owner's yes

Klamath, Lincoln, Umatilla, Tillamook, Malheur and Wasco OR. Their loads had stopped at the site's
50 documents a day. 1,635 days were replaced and nothing was deleted. The old files are under
`derived/repair_backup/<source>/<stamp>/`; `undo <source> <stamp> --yes` puts them back.

| Source | Days | Documents before | After | Stamp |
|---|---|---|---|---|
| or.klamath.recorder_index | 618 | 123,410 | 138,329 | 20261229T040147Z |
| or.lincoln.recorder_index | 496 | 106,635 | 115,718 | 20261229T035451Z |
| or.umatilla.recorder_index | 302 | 103,904 | 109,570 | 20261229T034258Z |
| or.tillamook.recorder_index | 179 | 69,922 | 72,047 | 20261229T033506Z |
| or.malheur.recorder_index | 33 | 44,102 | 46,165 | 20261229T033148Z |
| or.wasco.recorder_index | 7 | 42,610 | 42,918 | 20261229T032949Z |

Umatilla's old files hold 34 masked or whole private numbers inside names, from before
`equity.privacy` cut them. The new files do not; the saved copies still do.

## Replaced on 1 January 2027, with the owner's yes

Every short day of two New York clerks. Nothing already stored was lost: every document, its type and
every name on it is in the new files too. The saved copies were compared byte by byte with the old
files, and the stored files with the new reading. The counts are of the replaced days only.

| Source | Days | Documents before | After | Files saved | Reading time | Stamp |
|---|---|---|---|---|---|---|
| ny.westchester.clerk_index | 19 | 12,004 | 12,482 | 152 | 12 minutes | 20270101T002012Z |
| ny.erie.clerk_index | 26 | 24,688 | 26,405 | 234 | 5.7 hours | 20270101T055040Z |

- **Westchester** gained 204 mortgages, 131 assignments, 29 releases and 114 others. No warning is
  left on these days. The one short day of its judgments, a separate source, is not repaired.
- **Erie** gained 1,395 state tax liens, 255 judgments and 67 deeds. Two days keep their warning,
  because the site still shows only part of them: 2019-10-28 (1,341 of 1,817 deed rows; one deed
  names one city 1,476 times, and the site shows 1,000 of those) and 2026-10-30 (1,159 of 1,348 rows
  of one code of state tax liens, `108T`).
