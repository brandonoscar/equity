# Judgment type-rule coverage (beyond West Virginia)

A recorded judgment is labelled by `config/judgment_classes.yaml`: a rule set, chosen by the
`source_id` prefix, reads the printed type and index text and assigns a `judgment_class`
(`state_money_judgment`, `federal_money_judgment`, `judgment_lien`, `tax_lien`, `other_lien`,
`criminal_case_judgment`) or leaves it `unclear`. The owner's rule: *label by the exact type the
entry prints; when it does not say, mark unclear, never guess.*

## The gap (from config — `quality/judgment_type_coverage.py`)

- **141** judgment sources in `config/judgment_filings.yaml`.
- **46** have a rule set — `wv.` (34 WV counties), `fl.walton.`, `fl.gadsden.`, and now `or.`
  (the Oregon clerk's-lien rule added below).
- **95** have none, so every one of their judgments is `unclear`.

Untyped sources by state: tx 37 · ca 11 · fl 14 · co 8 · id 5 · nv 4 · ny 4 · ok 3 · wa 3 ·
az 2 · ut 2 · nm 1 · tn 1. Run `uv run python quality/judgment_type_coverage.py` for the full
list with each family's printed types, or `--json`. A rule set does not mean every entry is
classified — most Oregon entries still resolve to `unclear` (see below).

## What the stored records actually show (sampled 2026-12-28)

With the owner's go-ahead, the stored index text was sampled directly (a few hundred MB, biggest
sources first, well under the 2 GB he authorised; no full-index pull). For each of the 14 state
families the biggest source's `instrument` rows were read and filtered to that source's judgment
types. The classifier reads only two stored fields — `doc_type_raw` (the printed type) and
`legal_desc_raw` (the index text) — so those are what was examined.

The result is clear and consistent across families:

- **`doc_type_raw` is the generic printed type**: `ABSTRACT OF JUDGMENT`, `TRANSCRIPT OF JUDGMENT`,
  `CERTIFIED COPY OF COURT JUDGMENT`, bare `JUDGMENT`, `FOREIGN JUDGMENT`, `RENEWAL`,
  `ASSIGNMENT OF JUDGMENT`. None names the court or says the judgment is for money.
- **`legal_desc_raw` is a property description, not case information.** Where it is populated at
  all it holds a lot / subdivision / tax-account reference, or a placeholder such as
  `SEE INSTRUMENT` or `No Legal`. It never carries a case number, a court, or a creditor type.
- For most sources it is **empty on judgment rows**: e.g. of the judgment rows sampled, Orange CA
  134 → 0 with any text, Erie NY 229 → 0, Duval FL 851 → 14 (all property descriptions).

So the case number and court that the `wv.` rules rely on to separate a state money judgment from
a federal one, a criminal case, or a dropped family-court/fines record **are not in these
sources' stored data at all.** They were never indexed. No rule — and no later reload, since the
page is gone — can recover from these rows what the county never captured. This is exactly the
case the owner's `fl.walton` set leaves `unclear`.

## What the entry does settle: Oregon clerk's liens

The one positive label the printed type itself supports, under the owner's precedent (the `wv.`
set classifies an explicit `JUDGMENT LIEN` type as `judgment_lien`), is Oregon's clerk's-lien
entry, which prints that the judgment is recorded **as a lien**:

```yaml
or.:
  - {class: judgment_lien, in: type, pattern: '^JUDGE?MENT ACTING AS LIEN$'}
  - {class: judgment_lien, in: type, pattern: '^CLERKS - LIEN TRANSCRIPT OF JUDGE?MENT$'}
```

Assignments and extensions of such a lien are modifiers, not a new lien, so they stay `unclear`,
as does every other Oregon judgment type. This is the only rule set the stored text justified
adding; `tests/test_judgment_classes_families.py` pins it and proves it leaves `wv.`/`fl.walton.`/
`fl.gadsden.` untouched.

## Why the other 95 stay unclear (not a deferral — a finding)

For the remaining families the stored text does not say what kind of judgment each entry is, so
labelling them would be guessing — which the owner's rule forbids. A few printed types *look*
suggestive (`CIVIL JUDGMENT`, `STATE OF TEXAS ABSTRACT OF JUDGMENT`, `FOREIGN JUDGMENT`) but the
`fl.walton` precedent deliberately leaves even `FINAL JUDGMENT` `unclear` because it "does not say
it is for money", so these are left `unclear` too rather than promoted. To classify them would
take a source that indexes the court and case number (like WV), not these recorder indexes.

## Applying to stored records

The Oregon labels (and any future rule) reach stored judgments **without reloading the counties**:
`judgment_class` is a pure function of the stored `doc_type_raw` + `legal_desc_raw` (see
`docs/retype.md`, proven on 2,447/2,447 judgment rows). Turning that on over stored data is the
owner's call.
