# Tying assignments to the mortgage they assign when the assignment cites nothing

`equity.matching.assignment_links` decides which mortgage an uncited assignment of mortgage
assigns, so the holder of record survives an uncited transfer. The rules are in the module's
docstring. In short, a mortgage on the same lot is a candidate when, in order:

1. **seller:** the assignment's assignor is the mortgage's holder of record at that date. That
   is its lender until a known assignment, then the latest assignee. MERS counts on both sides.
2. **borrower:** where the assignment prints a borrower, the two share one.
3. **date:** the mortgage was recorded on or before the assignment.

An assignment is tied (`linked`) only when it has exactly one candidate and the tie is not a
loose one. Otherwise it gets a status, and no candidate is ever picked by date:

- `one_of_n`: several candidates, or one held only by a loose tie (a shared distinctive word).
- `coverage_gap`: one candidate among the loaded records, but the records begin after the
  lot's owner took title, so an older mortgage that isn't loaded could be the one.
- `no_candidate`: nothing fits. The mortgage isn't loaded, or the seller isn't its holder of
  record (an unrecorded transfer).

An assignment that names several lots is tied only when every lot that finds a candidate names
the same mortgage. `chain_gaps` lists the known transfers whose assignor wasn't the holder at
the time, where the record skips a step.

## The New York test (2026-12-28)

ACRIS (`ny.nyc.acris.real`), on the same local months PR 331 used: recorded 2016-01 to 2024-12,
1.6 GB, already on disk. The test set is every assignment from 2016 on that cites exactly one
document. The citation is hidden from the rule, and every other assignment keeps its citation.
The answer is the cited mortgage. Where the cited document is an earlier assignment, the answer
is the mortgage that one cites; where it is a modification, the mortgages it modifies. The rule
ran with `covered_from = 2016-01-01`. Run it with:

```bash
uv run python -m equity.matching.assignment_links <folder holding ny.nyc.acris.real's parts>
```

| | Count |
|---|---:|
| Test assignments | 21,828 |
| Scored (an answer mortgage is loaded on a lot the assignment names) | 13,256 |
| **Tied (`linked`)** | **3,286** |
| **Tied right** | **3,249 (98.9%)** |
| Tied to a loaded mortgage while the answer isn't loaded (all wrong) | 34 |
| **Right, counting those 34 as wrong** | **3,249 of 3,320 (97.9%)** |
| `one_of_n` | 5,535 |
| `coverage_gap` | 3,850 |
| `no_candidate` | 585 |

The rule ties a quarter of the scored assignments and leaves the rest marked. Over every
uncited assignment in the months held (354,513 after combining lots), it ties 36,994. It marks
47,866 `one_of_n` and 35,970 `coverage_gap`; the rest find no candidate.

How the rule got there, each step on the same test:

| Version | Tied | Right among loaded answers | Wrong ties where the answer isn't loaded |
|---|---:|---:|---:|
| Seller, borrower, date | 6,882 | 6,838 (99.4%) | 439 |
| Plus coverage (owner took title inside the records) | 3,307 | 3,278 (99.1%) | 150 |
| Plus a deed counts only from another grantor, and answers through modifications and earlier assignments | 3,286 | 3,249 (98.9%) | 34 |

The 439 in the first row show what the coverage rule is for. When the loaded records begin
after a loan was made, the lender's only loaded mortgage on the lot looks like a sure answer,
and often isn't.

## Not checked

- No hand check of the 37 wrong ties among loaded answers.
- Sources other than ACRIS. ACRIS assignments print no borrower, so the borrower step wasn't
  exercised on real data; it has unit tests only.
- A source with its whole history loaded would run without `covered_from`. That wasn't
  measured: the local copy holds nine years.

## Lines for the owners

**Showing these in live answers waits for Brandon's own yes.** Nothing here changes a stored
table or a live answer.

`forensic.py` (search session), in the lien stack beside `_party_releases`:

```python
from equity.matching import assignment_links

# per parcel: the mortgages (uid, recorded_on); the parcel's ASSIGNMENT documents (uid,
# recorded_on); names as (uid, role, printed name) for roles borrower, lender, assignor,
# assignee, grantee, grantor; cited as (assignment uid, mortgage uid) from instrument_refs
# 'assigns'; the parcel's deeds; covered_from, the first date the source holds
links, holders = assignment_links.for_lot(mtgs, assigns, names, cited, deeds, covered_from)
```

- For each mortgage, add `assignment_links` (the uncited assignments that `linked` to it, with
  basis).
- Set `holder_of_record` from `holders` only where today's `_holder_of_record` is empty. It
  stays a list of name keys.
- Show a mortgage whose lot has a `one_of_n` or `coverage_gap` assignment from its lender or
  holder with the flag "an uncited assignment may have moved this loan".
- Pass `deeds` and `covered_from`, the earliest recorded date the parcel's source holds.
  Left out, `for_lot` assumes the whole history is loaded.

`matching/holders.py` (this file is mine; the change waits for the same yes): add
`assignment_links` rows with basis `linked` to `build()`'s union, so `claim_assignment`
carries them for the collect grade.
