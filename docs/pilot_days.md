# Are the pilot counties' days complete?

Checked 30 December 2026: Dauphin PA, Butler PA, Westchester NY and Erie NY. Storage was only read.
Every finding is in `docs/pilot_days.csv`, one row a day.

**Short answer:** no day is missing and no counted file is absent. 46 days were cut short by the
site: 26 in Erie, 20 in Westchester. Pull request 427 should fix 44 of them and recovers papers on
a 45th. "Should", because only three of those days were tried. It is not on main yet.

## How to read the tables

- **Short**: the site counted more rows than we read. It counts one row per party, so rows are not
  papers.
- **Suspect empty**: a working day with nothing, where that weekday usually has 8 or more and no
  closure explains it. Storms, Covid (16 March to 30 June 2020) and days when both of a county's
  indexes are empty are not counted. Nor is a holiday on which the source is usually empty.
- **Low**: under a third of what that weekday usually has.

Every planned day has been read in all eight sources, with no gap between the first and last day.

## Dauphin PA

| Source | Planned | Read | Last day | Short | Rows missing | Suspect empty | Low | Would a re-read help? |
|---|---:|---:|---|---:|---:|---:|---:|---|
| Recorder | 3,654 | 3,654 | 2026-12-12 | 0 | 0, and 1 paper dropped | 1 | 3 | No |
| Prothonotary judgments | 3,656 | 3,656 | 2026-12-14 | 0 | can't tell | 9 | 236 | Can't tell; no for the 3 days asked again |

**The pilot can rest on the recorder. The judgments show no sign of a cut, but can't prove it:**
that loader never compares what it read with the site's count. The recorder warned of one missing
row on 13 days. Pull request 427 read those days again and found entries the site lists twice. The
empty recorder day, 2026-10-28, is still empty on the site.

One recorder paper of 2019-12-10 is missing. The site lists it without a document number, and our
loader drops such a paper each time, so a re-read does not help.

Some judgments that ended look open here: see "For the owner" below.

## Butler PA

| Source | Planned | Read | Last day | Short | Rows missing | Suspect empty | Low | Would a re-read help? |
|---|---:|---:|---|---:|---:|---:|---:|---|
| Recorder | 3,651 | 3,651 | 2026-12-09 | 0 | 0 | 0 | 2 | No |
| Prothonotary judgments | 3,663 | 3,663 | 2026-12-21 | 0 | can't tell | 35 | 137 | Can't tell; no for the 4 days asked again |

**The pilot can rest on the recorder. The judgments show no sign of a cut, but can't prove it, as
in Dauphin.** Two judgments, opened 2018-12-17 and 2020-02-11, are left out because the site gave
no filing date. The county closes on Flag Day; those empty days are holidays.

A caution that is not about days: no judgment here is marked as ended. The site does say so for a
few, in words our settings do not read (see "For the owner"). It marks only 9 of 27,799 as
satisfied, so check with the county whether a judgment is still owed.

Butler Ohio is a different county. Its court source with two cut days is not part of this.

## Westchester NY

| Source | Planned | Read | Last day | Short | Rows missing | Suspect empty | Low | Would a re-read help? |
|---|---:|---:|---|---:|---:|---:|---:|---|
| Clerk, land records | 3,644 | 3,644 | 2026-12-02 | 19 | 1,535 | 5 | 4 | It should for the 19, with 427; no for 3 empty days asked again |
| Civil judgments | 3,644 | 3,644 | 2026-12-02 | 1 | 3 | 11 | 285 | No for the short day; can't tell for 9 empty days |
| Notices of pendency (weeks) | 521 | 521 | week of 2026-11-23 | 0 | 0 | 0 | 4 | No |

**The pilot can rest on it once the 19 land days are read again.** They run from June 2017 to
December 2021. A day stays cut if one side of a document group alone passes 1,000 rows. How many
papers are missing can't be told before that: on the one day 427 tried, 92 missing rows were 29
papers. Two judgments, filed 2017-02-22 and 2018-10-22, would not open. The land index's empty days
look like days it was down: the next day is usually far busier.

## Erie NY

| Source | Planned | Read | Last day | Short | Rows missing | Suspect empty | Low | Would a re-read help? |
|---|---:|---:|---|---:|---:|---:|---:|---|
| Clerk (land, judgments, liens) | 3,636 | 3,636 | 2026-11-24 | 26 | 6,547 | 0 | 2 | It should for 25 days and does in part for one, with 427; no on main |

**Not yet.** The cut falls on the papers a lead rests on:

| What was cut | Days | Rows missing |
|---|---:|---:|
| State tax warrants | 17 | 4,345 |
| Judgment transcripts | 8 | 1,385 |
| Deeds (2019-10-28) | 1 | 817 |

Until these days are read again, "no other lien found" is not safe in Erie. How many papers are
missing can't be told: 19 missing rows on 2025-09-10 were 3 papers, 817 on 2019-10-28 were 67.

The deed day, 2019-10-28, will not become whole: 427 read 588 papers where 521 are stored, and still
warns. One deed names one city 1,476 times and the site shows 1,000 of those rows.

This check found three days that 427's list lacked: 2026-06-25, 2026-10-30 and 2026-11-19. They
were added on 30 December, and the list now has all 26. The 11 empty days outside Covid match
storms, the 2024 eclipse and the day of mourning of 9 January 2025. Those reasons are likely, not
confirmed with the county.

## For the owner: endings our settings do not read

The two Pennsylvania judgment sources store a judgment's ending only when its exact words are listed
under `dispositions:`. Other words are kept as a warning, `judgment_disposition_unmapped`, and
**those judgments can look open**. Counts are judgments stored with that warning.

`config/courts_state/pa.dauphin.civil_judgments.yaml` lists only "Satisfied", and 22,978 judgments
have that ending. Not read:

- Look like an ending: "Released" 607, "Vacated" 318, "Stricken" 161, "Voided" 5, "Judgment
  Stricken" 1.
- Your call, as the config says, since the words may be about the case: "Dissolved" 1,316,
  "Settled" 1,235, "Discontinued" 943, "Withdrawn" 184, "Dismissed" 168, "Closed" 154, "Terminated"
  76, "Removed" 16, "Discharged" 15, "Money Made" 3.
- "Satisfied" 1, because the site gives no date for it. Mapping does not help that one.

`config/courts_state/pa.butler.civil_judgments.yaml` lists "SATISFIED", a wording the site has not
used so far. Not read:

- Look like an ending: "S - Satisfied" 8, "SATISFACTION" 1, "P - Partial Satisfaction" 2, "RELEASE
  OF LIEN" 1, "K - Stricken" 4, "V - Vacated" 1.
- Your call: "DISCONTINUE" 4, "DISCHARGED" 3, "R - Removed" 2, "W - Withdrawn" 1, "AVOIDED" 1.

Other counties already map some of these: Greene reads "K - Stricken" as vacated, Lancaster
"S - Satisfied" as satisfied, Washington "Released" as satisfied. Nothing was changed here. A new
mapping reaches stored judgments only when the source is built again.

## What remains unknown

- **Pennsylvania judgments.** The loader does not compare what it read with the site's count, so a
  short answer would leave no trace. No day comes near the site's limit of 2,000 cases.
- **Low judgment days.** 658 in three sources. Their counts swing widely from day to day, so most
  are probably real. In Westchester some are low because criminal fines are left out.
- **Judgments entered later.** The Pennsylvania sources are filed by the day the case opened. A
  judgment entered after our read (17 to 26 December) on an older case is not here. A refresh of
  both had started on 30 December and was not finished.
- **Westchester's last days.** 30 November to 2 December hold 33 judgments, few for three days.
  They were not asked again.

## Other sources that cover these counties

Six are read by year: state tax and child support warrants (all New York), Buffalo's code cases,
housing court and last sales, and Butler's last sales. Every year is read, with no gap, absent file
or stored warning. Their rows can't be checked by day or, for the state lists, by county. Butler's
last sales hold nothing after 2023; use the recorder for newer deeds.

Federal court feeds also cover these counties. They were not part of this check.

Lists read whole (sheriff and tax sales, Pennsylvania unemployment liens) have no days to check.

## What was checked, and how

- All eight build records, the name of every stored file and all 8,505 stored warning files. Row
  counts matched in those files and in 165 record files opened.
- No source has days piled up at or just under a round number.
- 20 days were asked again of the county sites. 19 used main's loader: none held a paper we should
  have and lack. The other, Erie 2025-09-10, was read with 427's loader: 701 papers became 704 and
  the warning went away.
- The other re-reads named here are from `docs/repair_days.md` in 427. They were not repeated.

To run it again (about 50 MB):

    uv run python -m equity.quality.pilot_days --to docs/pilot_days.csv

To repair, on the branch of 427. `read` stores nothing; replacing days needs the owner's yes:

    uv run python -m equity.quality.repair_days read ny.westchester.clerk_index
    uv run python -m equity.quality.repair_days read ny.erie.clerk_index
