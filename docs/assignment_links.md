# Tying assignments to the mortgage they assign when the assignment cites nothing

`equity.matching.assignment_links` decides which mortgage an uncited assignment of mortgage
assigns, so the holder of record survives an uncited transfer. The rules are in the module's
docstring. In short, a mortgage on the same lot is a candidate when, in order:

1. **seller:** the assignment's assignor is the mortgage's holder of record at that date. That
   is its lender until a known assignment, then the latest assignee. MERS counts on both sides
   when both name the same lender (or one names none).
2. **borrower:** where the assignment prints a borrower, the two share one.
3. **date:** the mortgage was recorded on or before the assignment (an undated one is a
   doubt).
4. **later:** no later cited assignment of the mortgage comes from the holder the assignment
   would have sold it away from.

Where the holder isn't known for sure (no readable lender or assignee, an undated or undecided
assignment that may have moved the loan, or another assignment the same day), a seller who may
hold it is only a loose tie.

An assignment is tied (`linked`) only when it has exactly one candidate and the tie is not a
loose one. Otherwise it gets a status, and no candidate is ever picked by date:

- `one_of_n`: several candidates, or one held only by a loose tie (a shared distinctive word).
- `coverage_gap`: one candidate among the loaded records, but a mortgage that isn't loaded
  could be the one: the records begin after the lot's owner took title, or an earlier
  assignment on the lot that ties to no loaded mortgage moved a loan to this seller.
- `no_candidate`: nothing fits. The mortgage isn't loaded, or the seller isn't its holder of
  record (an unrecorded transfer).

An assignment that names several lots is tied only when every lot that finds a candidate names
the same mortgage, and that decision is made before any later assignment reads it. `chain_gaps` lists the known transfers whose assignor wasn't the holder at
the time, where the record skips a step.

## The New York test (2026-12-28)

These numbers were measured before the review's fixes (below) and haven't been re-measured.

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

## The review of this PR (2026-12-30)

A code review found 19 cases where the rule tied an assignment the records don't settle, or
scored the test wrongly. Each one is a test in `tests/matching/test_assignment_links_review.py`
(invented names). What changed:

- **Holder not known.** A cited assignment with no readable assignee, or a mortgage with no
  readable lender, leaves the holder unknown: any seller is then a loose tie, and `for_lot`
  reports no holder. Before, the seller stayed holder and the lender-less mortgage was
  skipped.
- **Same day.** Assignments of one day are read in no order (they used to be read in uid
  order). Each is decided from the records at the start of the day; another transfer that may
  move the same loan that day makes the tie loose. Known transfers of one day are chained when
  only one order works; otherwise the holder is unknown.
- **Undecided transfers count.** A `one_of_n` or `coverage_gap` assignment may have moved each
  of its candidates, so their holder is uncertain from then on. A `no_candidate` or
  `coverage_gap` assignment, or a cited one whose document isn't a loaded mortgage, may have
  moved a loan that isn't loaded to its buyer. That buyer's next sale on the lot is then a
  `coverage_gap`, not a tie.
- **Later cited sales.** A tie is dropped when a later cited assignment shows the old holder
  still selling the loan.
- **Names.** Two MERS names for different lenders no longer tie. MERS as nominee for a lender
  against that lender, and names that differ only by generic words (`INC`), are loose ties.
  Before, they weren't candidates at all.
- **Undated documents** are read: an undated mortgage is a loose candidate, and an undated
  cited assignment makes its mortgage's holder uncertain.
- **Coverage.** An owner whose first loaded deed shows them as grantor owned the lot before the
  records. Deeding out and back is no new title.
- **Several lots.** Mortgages are one object across lots, so a cited transfer counts on every
  lot of its mortgage. An assignment is decided over all its lots before later ones read it.
  `candidates` counts distinct mortgages, and a lone loose candidate is reported as 1, not 2.
  `combine` now takes each lot's candidate uids instead of a count.
- **The New York test.** `truth_not_loaded` now counts every test assignment that isn't
  scored, because any tie it gets is wrong. Before, it counted only those whose cited document
  was missing, so a tie through a modification of an unloaded mortgage went uncounted. The
  other assignments' citations now reach through modifications and earlier assignments, the
  same way the answer does.

### Second round (2026-12-30)

An adversarial reviewer then wrote 11 cases against those fixes. All 11 are fixed, each kept as
a test in `tests/matching/test_assignment_links_break.py` (invented names):

- **Name variants.** A borrower printed as the other's name plus words (`DOE JANE` and
  `DOE JANE M`) is a loose tie, not a different borrower. It used to drop the true loan and tie
  another.
- **Coverage.** A deed that keeps a grantor on title, such as adding a spouse or re-titling
  under a name variant, is no new title for anyone on it.
- **Several lots.** An assignment tied, or `one_of_n`, on one lot may have moved a loan that
  isn't loaded on its other lots, as a cited one already did. A buy cited the same day as the
  buyer's sale now counts too.
- **MERS** printed beside its lender stands for that lender, so MERS for another lender no
  longer ties.
- **Re-recording.** A later cited assignment with the same parties may be the same sale, so it
  no longer rules the true mortgage out.
- **A past holder sells again.** A later sale on the lot that finds no candidate, made by
  someone who held a mortgage and assigned it away, makes that mortgage's holder uncertain.
- **Speed.** Each mortgage's state is read once per day instead of once per assignment. 300
  same-day assignments on one lot took 22 s and now take about 0.3 s, growing as n² (600 take
  about 1.2 s).

Still open (no repro covers them, so the rule doesn't guess):

- Releases (satisfactions) are never read. A released mortgage stays a candidate, and its
  holder is still reported.
- An undated uncited assignment isn't decided and gets no row. It doesn't make anything
  uncertain either.
- An unplaced transfer whose buyer isn't readable doesn't block later sales on the lot.
- Undated deeds aren't read for coverage.
- A name variant counts only as the other's name plus words. Misspellings and initials in
  place of first names (`DOE J`) aren't read as the same borrower.
- Every fix ties fewer assignments, and the NY numbers above weren't re-measured.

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
- Pass undated documents too, with `recorded_on` None, rather than dropping them, and cite
  modifications as they are recorded: `for_lot` reads both (review fixes).

`matching/holders.py` (this file is mine; the change waits for the same yes): add
`assignment_links` rows with basis `linked` to `build()`'s union, so `claim_assignment`
carries them for the collect grade.
