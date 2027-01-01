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
| `tx.falls.recorder_index` | Files left over from an earlier read on days the build records as empty: 9,215 of 39,241 instrument rows | 568 | 39,241 | 30,026 | Reread, ready to replace |
| `mt.missoula.recorder_index` | 30 working days stored empty that hold 3,586 documents: the site answers an empty list when its index is down | 30 | 0 | 3,586 | Reread, ready to replace |
| `mt.missoula.recorder_index` | The site returns at most 500 rows, and these days hit it | 7 | 3,500 | 4,304 so far | 3 days complete, 4 still short |
| `ms.madison.recorder_index` | The site returns at most 2,000 rows, and these days hit it | 10 | | | Not reread: no config on main |
| `mi.detroit.blight_judgments` | An unfinished refresh left 4 files (222,978 tickets) beside the 19 good ones. 221,948 tickets are stored twice, under two different ids | not split by day | 810,772 rows | 588,824 different tickets | Needs a decision |

The Oregon counts cover the reread days only. On every reread day in the six counties the
number read equals the total the county's site prints, and no day has fewer documents than
the stored copy.

Falls: all 3,656 days were read again. Every day equals the count the county's site prints, and
apart from the leftover files and one new day nothing differs from the stored copy.

Missoula: all 3,656 days were read again, and no day has fewer documents than the stored copy. The
site prints no count, so a full day was asked again one document type at a time:

| Day | Stored | Read by type | Free document numbers | |
|---|---:|---:|---:|---|
| 2017-06-20 | 500 | 565 | 1,665 | type MIS alone fills an answer |
| 2018-08-01 | 500 | 633 | 679 | county tax liens (CTL) alone fill one |
| 2018-08-31 | 500 | 678 | 678 | complete |
| 2024-08-02 | 500 | 507 | 507 | complete |
| 2025-08-01 | 500 | 714 | 818 | county tax liens alone fill one |
| 2025-09-26 | 500 | 539 | 538 | complete |
| 2026-08-03 | 500 | 668 | 769 | county tax liens alone fill one |

"Free document numbers" is how many of the county's running numbers lie between the documents of
the days before and after. It matches the three complete days, so it is a fair estimate of the
other four: about 1,350 documents still not read. It is not proof: 892 of the 2,506 days stored with
documents also hold some numbered outside that series, so all seven days keep their warning. The extra tax liens on those four days came from
name searches, which match whole words only and cannot prove a day complete.

Every ordinary weekday that came back empty in the six Oregon counties (32) and Falls (95) was
asked a second time: all are empty.

Detroit: `equity.search_index` keeps rows by `superseded_at IS NULL`, and no row in either set
of files is superseded, so both copies of a ticket can be read. Whether doubled tickets
reached the leads was not measured.

## Cut short, not reread

From [short_days.md](short_days.md), which lists every day. "Missing" is rows the site counted and
the loader did not read. These sites count a row per name, so a document can be several rows.

| Source | Days | Missing | Why |
|---|---:|---:|---|
| `fl.osceola.recorder_index` | 124 | 93,067 | The site gives 1,000 rows a search and no second page. The loader already asks one document type at a time; on these days one type alone is over 1,000. Two days in July 2020 miss 18,112 |
| `ut.tooele.recorder_index` | 1 | 10,500 | The site counted 10,500 rows for Saturday 2017-06-10 and none were read. Not explained |
| `ny.erie.clerk_index` | 23 | 5,317 | As Osceola, the same software |
| `ny.westchester.clerk_index` | 19 | 1,535 | The answer was as long as the site allows |
| `oh.sandusky.judgment_liens` | 10 | 1,451 | The site gives 250 rows a search |

`nj.hudson`, `co.grand`, `fl.santa_rosa`, `fl.duval` and `ca.nevada` miss a few rows a day, most often
one, on 2,627 days in all. That may be how the sites count; it was not traced.

For `oh.hamilton.recorder_index` and `sc.horry.recorder_index` a sample of about 400 warning
files each was read.

Reading any of these again needs the owner's yes.

## Looked into, not damage

- `ny.nyc.oath.judgments`: November 2026 is stored with 58,003 judgments and the city now lists
  31,398. The city moves recent dockets to the end of the current month: of 150 of the missing
  ones, 135 are now dated 2026-12-31. Loading December would leave them in both months, so the
  last two months should be read together.
- Small differences on single days, not traced further: `id.washington`, `ca.nevada`, `co.eagle`,
  `fl.walton` and `il.chicago.doah_judgments`.

## How the check was done

1. Build records of 251 sources stored by date were searched for repeated counts, the
   pattern found in Chester PA. No other source had it.
2. File listings of 369 sources were compared with their build records.
3. Up to three stored partitions of each source were fetched again from the live site and
   compared document by document: 357 sources tried, 206 compared, 194 the same.

Not compared:

- 101 sources hold no recorded documents, and 31 have no loader on main.
- 19 did not answer. Five could not be reached from the cloud machine (Payette ID, Benton OR,
  Hidalgo NM, Pocahontas WV, Tucker WV): the loader reports this as "robots.txt disallows",
  because an unreachable robots.txt counts as a no, but none was seen to forbid reading. Four
  answered 403 (both Fayette KY lists, Hamilton OH, Utah County UT). Four in North Carolina showed
  a bot check (Avery, McDowell, Robeson, Yancey), and none was pressed further. The rest gave
  errors: Forsyth NC, Lewis and Clark MT, Lincoln MT, Harris TX justice courts, Shelby TN and
  Wood WV. Clatsop OR refused one name search as over its 250-row limit.
- 42 Tyler Self-Service sources were checked from their build records only.

A sample of three partitions can miss damage limited to other days. `equity.quality.completeness`
reads the loaders' own warnings for every day; see [short_days.md](short_days.md).
