# Checks and corrections by the coordinator

Checked directly between 23:16 UTC on 2026-12-28 and 00:45 UTC on 2026-12-29. Where another note disagrees, use this page.

## Checked directly
- 67 pull requests are open (counted through GitHub's API at 23:45 UTC). Earlier text saying 58 is wrong.
- `docs/definitions.md` lines 581-583: legal description parts are not stored, and reading them out of the text "is legal-description matching, which needs an approved rule". Building and measuring on a branch does not need the approval. Loading does.
- The shared search copy's manifest says it was exported 2026-11-28 with 864 sources. None is a `recorder_index`.
- Federal county bug, traced in code: both federal civil adapters store the file's county as the record's jurisdiction; `COURT_COUNTY_SQL` in `resolve.py` uses it as the debtor's county. The source config itself says the field is the plaintiff's or defendant's "depending on the case". The rule only makes matches for review. The counts (91%, 8 of 30) are the federal notes' own and were not re-measured.
- Storage answered HTTP 500 to six of eight sampling scripts sending up to 64 requests at once. With all agents capped at 4, then 8 from 23:49 UTC, no error was logged. At 8, one script read 24 small files in 3.2 seconds.

- **Dauphin PA parcel numbers.** 60 spread files: 0 of 7,530 stored numbers are on the owner list as stored; without their last seven digits 7,477 are (99.3%). PR 418's rule file does not name Dauphin.
- **Old owner lists.** 90 county lists are a year or more old by their own settings file, 42 are two years or more, and all 42 are stored as November or December 2026 ([list](owner_list_dates.md)). `src/equity/matching/resolve.py` names 35 of the 42 and has no age check; open PR 353 would add the other seven. This counts the lists PR 356 registered on December 28. Without them it was 85 and 40.
- **Thurston WA is out.** PR 371 paused its owner list on December 28: its terms bar using the data to make sales leads of property owners (`config/paused_sources.yaml`). Tie rates for Thurston in these notes were measured before that was seen. None of the 23 counties is on the paused list.
- **Large company judgments.** 90 spread files per source, counting only judgments a company itself owes (`judgment_obligor`, party kind `org`), $30,000 or more: Dauphin PA 97 of 2,823, Lancaster PA 76 of 2,129, Butler PA 38 of 1,319, Crawford OH 3 of 928. A first count of 122 of 2,036 and 34 of 774 also took people sued beside a company. Citrus FL shows an amount on 3 of 6,293.
- **Lucas OH** (65,924 documents): 46,241 of 49,669 deeds print the transfer number. 6,683 of 17,444 mortgage lender rows hold two names as one. Of 1,195 raw liens, a private name sits only on the debtor side in 176 and only on the creditor side in 172.
- **Lancaster PA land index:** 47 days loaded, 9,042 documents. Its parcel layer's last deeds are complete (189,150).
- **Storage speed:** 320 uncached small files in 18 seconds, 8 at once, with nothing else reading (17.7 a second).

## Superseded
- "128 builds, 33.5M documents" is a ceiling: text and some roll are stored. The document-to-parcel notes give the workable size: 12 builds measured (5.9M documents), 8 likely (5.2M), 35 that need a new outside read (3.0M), 74 with no matching field found (19.4M).
- "The 39 counties outside Florida that already tie deeds by book and page are the first wave" is wrong. In the West Virginia and North Carolina counties scored, the parcel number mostly does not hold the lot (Cabell 3.1%, Forsyth 0.8%, both about chance).
- Three notes (chains, debts, document-to-parcel) separately end at the same unit of work: one small settings file per county index, read by shared code, checked against that county's own answer key.
- "Time and cost for one county: not yet measured" is replaced by the three timed tests in the report.
