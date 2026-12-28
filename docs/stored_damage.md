# Stored recorder data that needs replacing

Checked 2026-12-28. Nothing on this page has been replaced or deleted: each row needs the
owner's yes. The days are in [stored_damage_days.csv](stored_damage_days.csv), as dates and
counts only.

## Damaged

| Source | What is wrong | Days | Stored | After rereading | State |
|---|---|---|---|---|---|
| `or.klamath.recorder_index` | Reading stopped at 50 documents a day | 618 short, of 745 reread | 36,085 | 51,004 | Reread, ready to replace |
| `or.lincoln.recorder_index` | Same | 496 short, of 632 reread | 30,666 | 39,749 | Reread, ready to replace |
| `or.umatilla.recorder_index` | Same | 299 short, of 409 reread | 19,854 | 25,520 | Reread, ready to replace |
| `or.tillamook.recorder_index` | Same | 179 short, of 304 reread | 14,537 | 16,662 | Reread, ready to replace |
| `or.malheur.recorder_index` | Same | 33 short, of 45 reread | 2,208 | 4,271 | Reread, ready to replace |
| `or.wasco.recorder_index` | Same | 7 short, of 19 reread | 904 | 1,212 | Reread, ready to replace |
| `tx.falls.recorder_index` | Files left over from an earlier read on days the build records as empty: 9,215 of 39,241 instrument rows | 568 | | | Full reread under way |
| `mt.missoula.recorder_index` | The site returns at most 500 rows, and these days hit it | 7 | | | Full reread under way |
| `ms.madison.recorder_index` | The site returns at most 2,000 rows, and these days hit it | 10 | | | Not reread: no config on main |
| `mi.detroit.blight_judgments` | An unfinished refresh left 4 files (222,978 tickets) beside the 19 good ones. 221,948 tickets are stored twice, under two different ids | not split by day | 810,772 rows | 588,824 different tickets | Needs a decision |

The Oregon counts cover the reread days only. On every reread day in the six counties the
number read equals the total the county's site prints, and no day has fewer documents than
the stored copy.

Detroit: `equity.search_index` keeps rows by `superseded_at IS NULL`, and no row in either set
of files is superseded, so both copies of a ticket can be read. Whether doubled tickets
reached the leads was not measured.

## How the check was done

1. Build records of 251 sources stored by date were searched for repeated counts, the
   pattern found in Chester PA. No other source had it.
2. File listings of 369 sources were compared with their build records.
3. Up to three stored partitions of each source were fetched again from the live site and
   compared document by document.

A sample of three partitions can miss damage limited to other days.
