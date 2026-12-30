# Reading stored names: tested on real records

The match-time name reader (`src/equity/matching/names.py`: `owner_name_variants`,
`debtor_name_variants`, `is_company`) splits an owner or debtor string into the people it
names, or calls it a company. On 2026-12-28 it was scored on 600 real stored names, labelled
by hand. 56 more from 13 Washington counties were added after a first pass, so the sample
reached 656. These are not the made-up cases in `tests/matching/data/name_reading_cases.yaml`.
The real names stay out of the repository.

## The sample

- **656 names**, drawn from the local lake's `party` tables. They come from **31 counties**
  in NC, TX, WA, OR, NJ, MS, OH, IN and NV, plus a New Mexico state list and one federal
  list.
- **Debtor names:** debtors, borrowers and grantors of liens and judgments.
- **Owner names:** grantees, and grantors of anything else.
- The names were sorted by shape (co-owners, trusts, estates, companies, two-part surnames,
  plain) and by side (owner or debtor). There are about 54 of each, spread across sources.
  Only 13 debtor estates exist locally.
- **Labelling:** each name was labelled by hand without seeing what the reader made of it.
  The label gives the people the name prints, the kind of reading, and whether it names a
  company. 44 names were marked unsure, mostly cut-off or garbled strings. They are left out
  of the scores below.
- **Scoring is by the matcher's own comparison** (`name_key`: distinct words, sorted, STOP
  words out):
  - A reading with no variants means the matcher uses the raw string itself.
  - A single person read out of a tag or a second copy counts the same as a label of one
    plain person.

## Result

|                                       | before | after |
| ------------------------------------- | ------ | ----- |
| sure names read right (of 612)        | 504 (82.4%) | 597 (97.5%) |
| all names read right (of 656)         | 519    | 613   |
| co-owners, debtor side (of 44)        | 9      | 41    |
| estates, owner side (of 64)           | 44     | 62    |
| trusts (of 106)                       | 94     | 105   |
| companies (of 119)                    | 114    | 118   |

## What it missed, and what changed (match time only)

- **Names printed twice.** Three Texas eDocTec counties (Camp, Comanche, Falls) store each
  name cell as its sort form and its display form together ("SMITH, JOHN A JOHN A SMITH").
  - Their stored raw data already holds both forms, so the doubling comes from the site.
  - A plain name keys the same either way.
  - But a doubled joint trust ("JOHN AND MARY SMITH TRUST JOHN AND MARY SMITH TRUST") read
    as one made-up person.
  - Fix: `_undouble` keeps one copy before reading.
- **Signing roles read as names.** For example INDIVIDUALLY, ATTORNEY IN FACT, AIF,
  SUCCESSOR, BY TRUSTEE, BY INDEPENDENT EXECUTOR and (PR).
  - Fix: `ROLES` takes these out.
  - BY counts only before a role, so FLOWERS BY JANE stays whole.
  - TOD counts only at the end, because TOD is also a given name.
- **Estate marks.** HEIR and a closing DEC ("SMITH JOHN DEC", "(DEC)") now mark an estate.
- **Trustee of a named trust.** In "SMITH JOHN TRUSTEE OF THE ROBERT & ANN JONES TRUST", the
  trustee and the trust's people are now read apart. Before, the trust's name ran into the
  last person's name. A trust name that only repeats the trustee's words adds nobody.
- **VANDER, VANDEN and VANDE** now open a two-word surname, as VAN does.
- **Companies with no legal form.** For example "SMITH SAND & GRAVEL", "J & W TRUCKING",
  "ACME REAL ESTATE", "ZORBEK ST PRESBYTERIAN", "XYZ SERIES IV TRUST", and a firm signing
  "PC AIF".
  - Before, these were split into fake people ("GRAVEL SAND").
  - Fix: `MATCH_BUSINESS_WORDS` and `_MATCH_BUSINESS`, used by `is_company` only. Load time
    (`classify`, `vesting_form`) reads exactly as before.
  - A trade word before a comma and a given name is a surname: "QUARRY, JOHN Q" stays a
    person.

## Across every local name

The old and new readers were both run on all 6,215,825 distinct stored names in the local
lake (39 sources).

- **Companies:** 62,175 names (1.0%) are newly read as companies.
  - First hand check, 60 names: 59 companies. The one person, a trade-word surname, is now
    kept by the comma rule.
  - Second check on the final code, 50 names: 50 companies.
  - A person DBA a business still splits into both names.
- **Other readings:** 54,381 debtor readings changed.
  - First hand check, 80 names: 4 kinds of mistake (TOD as a given name, BY inside a business
    name, AS left before TRUSTEE, a trust's settlors dropped). All four are fixed, and each
    has a made-up test case.
  - Second check on the final code, 50 names: 45 better. The other 5 were odd strings (a typo
    in a role, "CLAIMING SUCCESSOR", a lease party), read no better and no worse than before.

## Still missed (left as they are)

- **Law firms of surnames only** ("SMITH JONES & BROWN"): nothing tells them apart from
  three co-owners.
- **Hyphenated given names** ("ZOU AN-LI & MEI-RU"): the second person gets no surname.
- **A two-word second owner after a LAST FIRST owner** ("SMITH JOHN H JR & ANN LEE"): it
  could be ANN LEE or ANN LEE SMITH.
- **Life-estate wording** ("SMITH JOHN W LIFE ESTATE FOR SMITH MARY").
- **A surname that is an organization word**, such as CHURCH (an existing load-time word).

## Lines for the owner (files this change does not touch)

- `resolve.py` `VARIANT_MARK` decides which raw strings are read at all.
  - It lacks HEIR, a closing DEC, TOD, AIF, INDIVIDUALLY and SUCCESSOR.
  - So "SMITH JOHN HEIR" or "SMITH MARY C TOD" is never passed to the reader, and keys with
    the extra word.
  - `names.ROLE_MARK` holds the words (HEIR, DEC, TOD, AIF, POA, INDIVIDUALLY, SUCCESSOR, the
    executor and administrator words, ATTORNEY IN FACT), with a test each
    (`tests/matching/test_name_marks.py`). The line: `NAME_MARK = VARIANT_MARK + "|" +
    ALIAS_MARK + "|" + names.ROLE_MARK`.
  - Measured on Westchester and Dauphin (982,103 distinct names, 2026-12-30): 5,396 more
    names would be read; 4,455 give a person (2,230 capped as estate, 2,219 an alias: a lone
    party signing BY AIF is the party), 941 none. 40 read by hand: 37 better, 3 equal
    (companies and an office give none), 0 worse.
  - The third review of this (27 cases, `tests/matching/test_name_break_rolemark.py`): BY AIF
    gives an alias only for one lone principal, never beside a second name or a company;
    POA associations, offices and an opening EXEC or ADM before a business give no person.
    Left: 'SMITH JOHN A TOD' stays an uncapped alias (both such hand-labelled names read TOD
    as transfer on death); initials-only names with a role word ('SMITH J EXEC') give none.
- **The eDocTec adapter** (`src/equity/adapters/edoctec_records.py`, `parse_rows`) joins a
  name cell's two forms.
  - Keeping only the sort form would store one copy from the next load.
  - Stored rows are unchanged either way. The reader's `_undouble` handles both.
- **`collect_grade.py`** treats any variant as "several names or an alias: search each one".
  - A name with signing roles taken out now has one variant (the cleaned name). Its
    bankruptcy check therefore says "unknown" rather than a pass.
  - A doubled plain name does not: it keys the same and gets no variant.
