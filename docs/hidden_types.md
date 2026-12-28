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

## Measured so far (stored samples, no download)

From the in-repo adapter fixtures, over the config-driven `doc_type: {field, map, default}`
family (`src/equity/adapters/liens.py`):

- 92 configs use that form; 23 have at least one OTHER label in their sample.
- The largest OTHER labels are short, local codes (`NA`, `C/S`, `CLOSED`, `TU`, `PMP`, …) —
  rightly `unclear`, not misfiled.
- After narrowing the release rule, **no** sampled label whose name says lien/judgment/release
  sits in OTHER; `--check` passes. The planted case is what proves the guard still bites on
  real drift.

These counts are **sample-scale** (the fixtures are small `limit-N` pulls), not the full lake.

## Not yet measured / next steps (in this PR)

1. **Compiled-index family (`compiled_idx`, ~284 counties with fixtures).** It maps labels
   through a shared lexicon (`equity.adapters.compiled_idx_scaffold.map_type` /
   `pooled`), not a per-config map, so its OTHER bucket needs that path wired into
   `recount`. This is how coverage reaches the **≥100 counties** bar.
2. **A bounded lake sample** for real document counts (kept under 5 GB, per the session rules),
   to turn sample-scale counts into "how many documents each change would move".
3. **`tests/formats/`** — hand-written tests for the ten most-used reader kinds: for one saved
   sample each, assert the fields, who owes, who is owed, the dates, amounts and parcel.
   Swapping the two sides must fail the test.
4. **Proposed code changes** — a list of (config, label, canonical type, documents moved) for
   Brandon's review. Empty so far: the sampled field/map/default counties had no genuine
   misfiled label. `config/doc_types.yaml` and every adapter config stay unchanged until he
   says yes.

## Running it

```bash
uv run python -m quality.hidden_types --limit 40     # list OTHER labels, largest first
uv run python -m quality.hidden_types --check        # non-zero if lien/judgment/release in OTHER
```
