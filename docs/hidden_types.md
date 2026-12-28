# Documents hidden under OTHER

Piece 24 (steps 1–4 of piece 18). **Draft — nothing here changes a config, and no line is a
legal conclusion.** Pull request only.

## The problem

A county labels a recorded document in its own words. A recorder config maps each raw label to
a canonical `doc_type` (DEED, MORTGAGE, JUDGMENT_LIEN, RELEASE, …); a label the config does not
map falls to `default`, which is `OTHER`. Lien and judgment searches read the canonical type,
so a label that lands in OTHER is invisible to them — even when its own words say LIEN or
JUDGMENT. In one earlier sample, 4,077 of 205,112 documents sat in OTHER while their name said
deed, lien, release or judgment.

## What this adds

- `quality/hidden_types.py` — recounts, from stored sample files, every raw label that lands in
  OTHER, with its source, label and document count (largest first), and tags each by what its
  **name** says. The build guard `--check` exits non-zero when a label whose name says
  **lien, judgment or release** sits in OTHER.
- `tests/test_hidden_types.py` — proves the guard with a planted case (`ABSTRACT OF JUDGMENT
  LIEN` left unmapped → caught; once mapped → clears).
- `tests/formats/` — hand-written "what this sample says" tests for the most-used reader kinds
  (in progress; see below).

## Columns of the recount

| column | meaning |
|---|---|
| `source_id` | the county index the label came from |
| `raw_value` | the county's own label (the code/name), kept verbatim |
| `count` | how many sample documents carried that label into OTHER |
| `name_says` | `misfiled` (words say lien/judgment/release), `deed-like`, or `unclear` |

## How a label is judged (and the "never guess" rule)

Classification mirrors the adapter exactly: `value.strip().upper()`, looked up in the config
map, else `default`. The name test keys on **whole words**, never a short code:

- `LIEN`, `JUDGMENT`, `RECONVEYANCE`, `SATISFACTION` → **misfiled** (a reconveyance/satisfaction
  is the release of a lien).
- `RELEASE` → misfiled **only** with a lien object beside it (LIEN, MORTGAGE, DEED, TRUST, TAX,
  …). This is the "never guess" rule in reverse: the NY DOT label `Release of Maintenance
  Jurisdiction` is a road record, not a lien release, so it is **not** flagged. Finding that
  false positive in the sample is why the rule is narrowed.
- `DEED`, `MORTGAGE`, `CONVEYANCE` → **deed-like**: reported, not failed, because a config may
  deliberately park blank master forms in OTHER (`MASTER FORM DEED OF TRUST`).
- a bare short code (`NA`, `C/S`, `TU`, `PMP`) → **unclear**: never guessed from the code alone.

## Measured (two sources, no download)

**1. Code tables (`codes: {CODE: {name, doc_type}}`, the compiled-index family).** Each config
declares every code, its printed name and the canonical type it assigns, so the audit reads the
config's *own* mapping and needs no documents:

- **288 counties** carry a code table — well past the ≥100-county bar.
- 33,703 codes are filed as `OTHER`. Of those, **1,916 across 227 counties read as a clear lien
  or release** whose name a lien/judgment search misses (986 `lien`, 930 `release`); another
  2,205 read as `deed`.
- The remaining ~29,600 OTHER codes are `unclear` and left alone: short code tokens
  (`TAXLIEN`, `LIENST`), and lien-ish-but-not-a-lien labels (`LIEN WAIVER`, `SUBORDINATION OF
  LIEN`, `AMENDMENT TO JUDGMENT`, `RELEASE OF CHATTEL MORTGAGE`) that the EXCLUDE rule holds
  back for human review — never auto-flagged.

Top counties by clear misses: `or.umatilla` (205), `tx.fayette` (96), `or.tillamook` (92),
`or.benton` (70), `wa.kitsap` (45), `oh.crawford` (40), `or.lincoln` (38), `ne.hamilton` (26).

**2. Field/map/default family (`src/equity/adapters/liens.py`), over stored fixtures.** 92
configs; 23 have OTHER labels in their sample, all short local codes — after narrowing the
release rule, none read as a clear lien/judgment/release (the planted case is what proves the
guard still bites). Sample-scale, not the full lake.

## Proposed label fixes (for review — change nothing yet)

The 1,916 clear misses are candidates to re-map out of OTHER: a `lien` code to the right lien
type (`JUDGMENT_LIEN`, `TAX_LIEN_FEDERAL`, `MECHANICS_LIEN`, `STATUTORY_LIEN`, …, by its name)
and a `release` code to `RELEASE`. The exact subtype is a human call — the audit never guesses
it. Regenerate the full, reproducible list (grouped, largest first) with:

```bash
uv run python -m quality.hidden_types --json          # every flagged code with its verdict
uv run python -m quality.hidden_types --limit 60      # readable, clear liens/releases first
```

Caveats for the reviewer: a few carry `UCC`/chattel wording (personal property, not real
property) and should stay OTHER; `(R)`/fee annotations are noise in the label. **Document
counts** (how many records each change moves) still need a bounded lake sample (≤5 GB) and are
not in this pass. `config/doc_types.yaml` and every adapter config stay unchanged until Brandon
says yes.

## The 200 most common unread names

Beyond the clear lien/release misses, `docs/unread_names.md` lists the 200 document names most
widely filed under OTHER (by county), each with the type its words suggest, for review. Most are
genuinely `unclear` (PLAT, AGREEMENT, NOTICE, ORDINANCE) and rightly stay OTHER; a handful read
as deed, lien or release. Regenerate with `uv run python -m quality.hidden_types --names 200`.

## Done elsewhere in this PR

- **`tests/formats/`** (+ `docs/formats.md`) — the real readers driven over hand-built samples:
  who owes, who is owed, date, amount, parcel, with swap-the-sides and role_by_type checks.

## Still to do

- A bounded lake sample for the per-code document counts (turns county prevalence into "how many
  documents each change would move").

## Running it

```bash
uv run python -m quality.hidden_types --limit 60     # OTHER codes read as lien/release/deed
uv run python -m quality.hidden_types --check        # non-zero if a clear lien/release is in OTHER
```
