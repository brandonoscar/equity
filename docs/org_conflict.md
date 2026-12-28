# Company names that agree but should not match on that alone

`equity.matching.org_conflict` holds three checks for the matcher's company rules. Those rules
compare `org_name`, the name with its legal form taken off (`SMITH LLC` and `SMITH CO` are both
`SMITH`). Exact word lists and patterns, no model.

| Check | What it says | Effect it is built for |
|---|---|---|
| `forms_conflict(a, b, conversions)` | Both names print a legal form, and the forms are of different kinds (`LLC` vs `CO`, `INC` vs `LLC`, `LP` vs `LLP`). One form spelled two ways (`LLC`, `L.L.C.`, `L L C`, `LTD LIABILITY CO`) is no conflict, and neither is `INC` vs `CORP`. A state registry that shows one entity carrying both forms (a conversion, `conversions_from_history`) takes the conflict away. | `auto` falls to `review`, even with an address in common. |
| `weak_org_name(org_name)` | `one_word`: one distinctive word once generic business words are set aside (`SMITH`, `SMITH PROPERTIES`, `THE SMITH GROUP`); `no_words`: none at all. | Not enough alone: `auto` falls to `review` unless a second link (same street address, the lien on the parcel) backs it. |
| `org_role(raw)` | `bank` (banks, credit unions, savings and loans, trust companies, Fannie Mae, Freddie Mac) or `public` (cities, counties, states, departments, housing and other authorities, districts, the United States, IRS, SBA, HUD). A tax bill sent "c/o" a bank names its owner, not the bank. | A label that keeps the name out of leads. It never changes a match decision. |

`org_pair_check(debtor_raw, owner_raw, decision, conversions, corroborated)` applies the three
checks. It only ever lowers a decision: `auto` to `review`.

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
   `org_check(debtor_raw, owner_raw, rule_id, reasons)`. In the step that sets `decision`, set
   'review' for those, and keep `reasons` in the evidence ("forms_conflict: LLC vs CO").
2. `conversions`: `conversions_from_history(rows)` over the `(sos_id, name)` rows of every
   `*.sos.name_history` source the run reads (today, `ny.sos.name_history`), once per run.
3. Owners and debtors: put `org_role(raw_name)` in a column `org_role`. The search index's
   `name_flag` can read it (`'bank'` and `'public'` join `'government'`), so these names stay
   out of `leads`. That is `search_index.py`'s change, for the search session.
4. `org_name_county` and `org_name_loose_zip` are already `review`: they need nothing.
