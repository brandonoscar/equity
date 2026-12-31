# Company names that agree but should not match on that alone

`equity.matching.org_conflict` holds three checks for the matcher's company rules. Those rules
compare `org_name`, the name with its legal form taken off (`SMITH LLC` and `SMITH CO` are both
`SMITH`). Exact word lists and patterns, no model.

| Check | What it says | Effect it is built for |
|---|---|---|
| `forms_conflict(a, b, conversions)` | Both names print a legal form, and the forms are of different kinds (`INC` vs `LLC`, `LP` vs `LLP`, `LP` vs `INC`). `CO` and `LTD` name no kind (a Texas `LTD` is a limited partnership, `LTD CO` an LLC), so they conflict with nothing; a stated kind (`, A TEXAS LIMITED PARTNERSHIP`, `, A PROFESSIONAL CORPORATION`) is read as the form, but a kind that belongs to another company (`, A SUBSIDIARY OF QUELLIN CORPORATION`) is cut off. A US `PLC` is a professional LLC, the kind of `PLLC`. One form spelled two ways (`LLC`, `L.L.C.`, `L L C`, `LTD LIABILITY CO`) is no conflict, and neither is `INC` vs `CORP`. A state registry that shows one entity carrying both forms (a conversion, `conversions_from_history`) takes the conflict away. | `auto` falls to `review`, even with an address in common. |
| `weak_org_name(org_name)` | `one_word`: one distinctive word once generic business and trade words are set aside (`SMITH`, `SMITH PROPERTIES`, `THE SMITH GROUP`, `SMITH PLUMBING`, and the shortened `SMITH PROPS`, `SMITH MGMT`, `SMITH HLDGS`; `SMITH REVOCABLE TRUST`; `SMITH II`, `SMITH 1ST`; `SMITH OF TEXAS`); `no_words`: none at all. A number of three digits or more is a distinctive word (`4821 SMITH` is two). | Not enough alone: `auto` falls to `review` unless a second link (same street address, the lien on the parcel) backs it. |
| `org_role(raw)` | `bank` (banks, credit unions, savings and loans, trust companies, Fannie Mae, Freddie Mac) or `public` (cities, counties, townships, boroughs, states, departments, housing and other authorities and commissions, districts, Texas ISDs, school boards, county land banks and land reutilization corporations, county treasurers and sheriffs, the United States and its agencies acting through others, IRS, SBA, HUD, VA, USDA). A tax bill sent "c/o" (or `C O`, `C/0`, `%`) a bank names its owner, not the bank; a bank as trustee of a securitization (`... AS TRUSTEE FOR QUELLIN SECURITIES LLC ...`) is read on the bank's own name, before `AS TRUSTEE`. A string with aliases is the entity its first name is. Neither label goes on a name held for a private owner (an IRA custodian, `FBO`, a bank as trustee of a family trust), a family's own trust (`ZORVAN BANK FAMILY TRUST`), a person surnamed Bank (`BANK QUILLAN J`, `BANK JOHN`, `JOHN A BANK`, `JOHN AND MARY BANK`), a homeowners' association, condominium, estates or partnership named for a town or a bank of a river, a church named `CITY OF ... TEMPLE` or `STATE OF GRACE ...`, or a shop named `TOWN OF ... PIZZA`. In doubt, no label: a creditor left unlabelled is the safer error than a debtor kept out of leads. | A label that keeps the name out of leads. It never changes a match decision. |

`org_pair_check(debtor_raw, owner_raw, decision, conversions, corroborated)` applies the three
checks. It only ever lowers a decision: `auto` to `review`. On a string that prints aliases
(`SMITH HERON LLC DBA QUELLIN TILE CO`) it reads the form and the weakness from the alias that
agreed with the other side, not from the end of the whole string; of aliases that agree, one that
agrees in form too comes first (`SMITH HERON INC AKA SMITH HERON LLC` against `SMITH HERON LLC`).
`DBA:` with a colon is an alias. The bank and public labels are read on the whole strings.

## Measured (2026-12-28, local copy of the search index's `businesses` table)

**Conflicting forms.** Every base name the registry prints with forms of two kinds:

| Registry | Rows read | Base names printed with two kinds of form | Two different entities | One entity (a conversion in its name history) |
|---|---:|---:|---:|---:|
| New York (`ny.sos.business` and `ny.sos.name_history`) | 11,779,588 | 163,617 | 162,013 (99.0%) | 1,604 (1.0%) |
| Colorado (`co.sos.business`, no history) | 3,142,084 | 18,690 | 18,690 (100%) | 0 |

So a conflict of forms means two companies 99.0% of the time in New York. The 1.0% that are
one company are exactly the conversions `conversions_from_history` finds, so with New York's
history loaded none of them is sent to review.

**Weak names.** If two names that agree are a random pair of the registered entities that share
that base name, a match is right with chance 1/k, where k entities share it. Averaged over
entities, that is the number of base names divided by the number of entities:

| Registry | Two or more distinctive words | One word | Generic words only |
|---|---:|---:|---:|
| New York | 96.6% (5,125,954 names, 5,304,061 entities) | 90.9% (1,878,562 / 2,066,213) | 89.3% (78,079 / 87,391) |
| Colorado | 99.4% (1,212,224 / 1,219,972) | 96.6% (363,503 / 376,427) | 93.3% (12,794 / 13,714) |

A one-word company name is wrong about 2.7 times as often as a longer one in New York (9.1%
against 3.4%), and 5.7 times as often in Colorado (3.4% against 0.6%). These are statewide
figures; the rules that use them also need a ZIP, county or town, which narrows k.

**Bank and public labels.** A fixed random 400,000 registry names (seed 41). 161 were labelled
bank and 74 public. Hand check of 50 of each:

| Label | Right | Wrong |
|---|---:|---:|
| bank | 45 of 50 (90%) | a book bank, "BANK REPO'S", two "bank & statutory trust" shells, a credit union foundation |
| public | 47 of 50 (94%) | a lawn care LLC named "TOWN OF ...", a medical school fund, a lapsed "Department of Financing" |

Those eight misses became exclusions after the count (`NOT_BANK`, `NOT_PUBLIC`; each has a test),
so the rates above are from before that fix. Two earlier rounds, which were checked by hand on
other seeds, set the exclusions for bare `NA`, `SAVINGS`, `NATIONAL ASSOCIATION`, food banks,
`BANK STREET`, law offices, veterans' posts, churches and anything registered as an LLC or a
partnership. The working files, with names, stay under `data/derived/org_conflict/`.

## The review of this PR (2026-12-28)

Every case the review found is a test (`tests/matching/test_org_conflict_review.py`, invented
names): banks and public bodies labelled wrongly or missed, forms that can be one company
(`LTD` and `LP`, `CO` and `CORP`, `LTD CO` and `LLC`), the alias whose form decides, a number
as a distinctive word, trade words, and ids pooled across registries. Two of this PR's own
tests changed with it: `CO` and `LTD` against `LLC` or `INC` no longer conflict, and `123 MAIN`
is no longer weak. The measured counts above were taken before these changes.

## The second review (2026-12-30)

An adversarial review wrote 83 failing cases; all 83 hold now
(`tests/matching/test_org_conflict_break.py`, invented names), with guards for what the fixes
must not change (`CITY OF TEMPLE`, `TOWN OF CHAPEL HILL` stay public). They cover people
surnamed Bank, family trusts, HOAs and churches labelled wrongly, missed public bodies and
securitization trustees, stated kinds, abbreviations and numerals in weak names, aliases, a
`None` name, and history rows with no registry or id. No earlier test changed.

### Not caught yet

- A given name alone before `BANK` (`MARVA BANK`, a person) is still labelled `bank`: it reads
  as `LIBERTY BANK` or `DAKOTA BANK` does. An initial or a second given name takes it off.
- A church or trade word inside a place's name, but not right after `OF` (`CITY OF FALLS
  CHURCH`), takes the public label off: a missed label, not a false one.
- School districts by other states' short forms (`USD 259`, `UFSD`, `CSD`) and Texas
  municipal utility districts (`MUD NO 5`): the letters are also company names'.
- A bare `<given name> TOWNSHIP` or `<given name> BOROUGH` is left unlabelled, as a person.

## Not measured

- How many of the matcher's current `auto` company matches would fall to review: there is no
  local match run with company rules (the local `oh` run has none). That needs a match run
  after the lines below are in, and **moving existing auto matches to review waits for
  Brandon's own yes**.
- How right the checks are on debtor and owner names, as opposed to registry names. Registry
  names are cleaner than recorder indexes.
- Registries other than New York and Colorado. Only New York has a name history, so only New
  York's conversions are known.

## Lines for the owner (`matching/resolve.py`, the weekly debtor-property match session)

1. After `candidates` is built and before decisions are set, check each company pair once in
   Python, as `name_variant_table` does for names:

   ```python
   from equity.matching.org_conflict import org_pair_check, conversions_from_history

   ORG_RULES = {
       "org_name_address",
       "org_name_address_unit",
       "org_name_zip",
       "org_name_street_town",
       "org_name_loose_address",
   }
   CORROBORATED = {"org_name_address", "org_name_address_unit", "org_name_loose_address"}
   # rows: DISTINCT d.raw_name, o.raw_name, c.rule_id FROM candidates c JOIN debtors d ... JOIN owners o ...
   #       WHERE c.rule_id IN ORG_RULES
   check = org_pair_check(debtor_raw, owner_raw, "auto", conversions, rule_id in CORROBORATED)
   ```

   Load the rows where `check.decision == 'review'` into a temp table
   `org_check(debtor_raw, owner_raw, rule_id, reasons)`. Apply it **after** the step that
   raises a `review` match to `auto` when a second link agrees, as the last word on a
   company pair's decision: applied before it, that step undoes the downgrade (the review of
   this PR ran `ZORVAN HERON CO` against `ZORVAN HERON LLC` at one address through the matcher
   and it ended `auto`). The matcher has no evidence column for the reasons today: keep them
   in the temp table, or add a column, which is that session's call.
2. `conversions`: `conversions_from_history(rows)` over `(registry, entity id, name)` rows of
   every `*.sos.name_history` source the run reads (today, `ny.sos.name_history`), once per
   run. A row without its registry is skipped: one id in two registries is two entities.
   Colorado's and Connecticut's name changes are in the repository and not read yet.
3. Owners and debtors: put `org_role(raw_name)` in a column `org_role` of the run's own owner
   and debtor tables. `name_flag` cannot read a matcher table today, so the search index needs
   the column copied with the match (`search_index.py`'s change, for the search session) for
   `'bank'` and `'public'` to join `'government'` and stay out of `leads`. The public list here
   and PR 416's should become one list; until then, keep this one as a label only.
4. `org_name_county` and `org_name_loose_zip` are already `review`: they need nothing.
