# Judgment type-rule coverage (beyond West Virginia)

A recorded judgment is labelled by `config/judgment_classes.yaml`: a rule set, chosen by the
`source_id` prefix, reads the printed type and index text and assigns a `judgment_class`
(`state_money_judgment`, `federal_money_judgment`, `judgment_lien`, `tax_lien`, `other_lien`,
`criminal_case_judgment`) or leaves it `unclear`. The owner's rule: *label by the exact type the
entry prints; when it does not say, mark unclear, never guess.*

## The gap (from config, no download — `quality/judgment_type_coverage.py`)

- **140** judgment sources in `config/judgment_filings.yaml`.
- **36** have a rule set — all under three prefixes: `wv.` (34 WV counties), `fl.walton.`,
  `fl.gadsden.`.
- **104** have none, so every one of their judgments is currently `unclear`.

Untyped sources by state: tx 37 · ca 11 · or 10 · co 8 · id 5 · fl 14 · nv 4 · ny 3 · ok 3 ·
wa 3 · az 2 · ut 2 · nm 1 · tn 1. Run `uv run python quality/judgment_type_coverage.py` for the full
list with each family's printed types, or `--json`.

## Why the rules are not written here

Look at what the untyped sources actually print: almost entirely **`ABSTRACT OF JUDGMENT`**,
**`TRANSCRIPT OF JUDGMENT`**, **`CERTIFIED COPY OF COURT JUDGMENT`**, bare **`JUDGMENT`**,
**`ASSIGNMENT OF JUDGMENT`**, **`FOREIGN JUDGMENT`**, **`RENEWAL OF JUDGMENT`**. None of these say
which court ruled or that the judgment is for money — exactly the case the owner's `fl.walton`
set deliberately leaves `unclear`. The signal that separates a state money judgment from a
federal one, a criminal case, or a dropped family-court/fines record is the **case number and
court in the index text** (as the `wv.` rules use), and that text lives in the lake, not in these
configs and not in the pseudonymized fixtures.

So writing and *validating* the money/criminal rules needs the lake and a hand-read sample per
family — which this session did not pull (the shared index is a ~34 GB download, and the owner's
standing rule is not to pull it without his say). This file is the groundwork: the inventory, and
the one rule shape that is safe without the lake.

## Proposed safe scaffold (NOT active — needs lake validation and your sign-off)

The only rules that are safe to add without reading real text are the owner's own demonstrated
filters from `fl.walton`/`fl.gadsden`: they never invent a money class, they only drop clearly
non-money records and mark clearly criminal ones. Per state family, the proposal is:

```yaml
# PROPOSAL — do not paste into judgment_classes.yaml until validated against the lake.
<state>.:
  - {class: drop, in: text, pattern: '\bFINES?\b|\bCOSTS?\b'}
  - {class: drop, in: text, pattern: '\bSUPPORT\b|\bALIMONY\b|\bDISSOLUTION\b|\bPATERNITY\b|\bADOPTION\b|\b(CHANGE OF NAME|NAME CHANGE)\b'}
  - {class: criminal_case_judgment, in: text, pattern: '\bPROBATION\b|\bRESTITUTION\b'}
  # then the state's own criminal case-number pattern (CR/CF/MM/CT...), confirmed on a sample
```

A bare `ABSTRACT OF JUDGMENT`/`TRANSCRIPT OF JUDGMENT`/`JUDGMENT` with no such text stays
`unclear`, by design. These patterns read the index **text**, so their effect — and whether each
state's case-number format is right — can only be confirmed against the lake. Nothing here is
wired into `judgment_classes.yaml`.

## Applying to stored records

Once rules are written and validated, the stored judgments can be relabelled **without reloading
the counties**: `judgment_class` is a pure function of the stored `doc_type_raw` + `legal_desc_raw`
(see `docs/retype.md`, proven on 2,447/2,447 judgment rows). Turning that on is the owner's call.
