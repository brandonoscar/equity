# Format tests: does each reader put the facts in the right place?

A reader turns a county's raw row into graph facts: an instrument with a type, date and amount,
the parties on each side (who owes, who is owed), and the parcel. A format test drives the
**real** reader over a hand-built sample and asserts those facts by hand, with the expected
values known exactly because the row was written in the test. No network, no stored download.

Each reader also gets the two checks the suite exists for:

- **swap the sides** — exchange the two party fields in the config; the debtor and creditor must
  exchange with them. A reader that confused who-owes with who-is-owed could never pass.
- **role_by_type** (where a reader has it) — the same fields mean opposite sides on different
  document types (an against-party owes on a lien, is owed on a release), and the reader must
  flip them.

Tests live in `tests/formats/`; the harness (`_harness.py`) writes a minimal config, runs
`<reader>_facts(cfg, rows)`, and reads the facts back by kind.

## Readers covered

| Reader | Config family | Fields asserted | Sensitivity |
|---|---|---|---|
| recorder-index lien (`liens.LienAdapter`) | `config/liens`, `config/recorders` (≈1,384) | debtor, creditor, doc_type, recorded date, amount, parcel | swap sides; role_by_type on a release |
| deed / sale (`deeds`) | `config/deeds` (440) | grantor, grantee, consideration, recorded date, parcel | swap seller/buyer |
| money judgment (config-driven lien family) | `config/courts_state`, judgment liens | creditor (plaintiff), debtor (defendant), amount, filing date | swap plaintiff/defendant |

These three are the repo's most-used record readers by config count — together the majority of
all sources — and they are the readers that carry who-owes / who-is-owed, which is what a
format test most needs to pin down. The lien and judgment cases are the **same** config-driven
reader exercised on different document shapes; most other lien-family configs (tax liens,
evictions, UCC, tax-sale lists) are that reader again with different fields, and already have
their own adapter tests under `tests/adapters/`.

## Most-used reader families, and where each is tested

Ranked by config count; "here" = `tests/formats/`, "adapters" = an existing `tests/adapters/`
test, "owner-only" = a parcel/owner reader with no debtor/creditor to swap.

1. recorder-index / liens (≈1,384) — **here** (`test_lien_reader.py`)
2. arcgis parcels / `config/counties` (≈890) — owner-only (owner + value + parcel; no two sides)
3. deeds (440) — **here** (`test_deed_reader.py`)
4. pdf tax rolls / tax-sale lists (≈314) — adapters (`test_tax_sale_lists.py`, `test_tax_sale_events.py`)
5. courts_state money judgments (76) — **here** (`test_judgment_reader.py`)
6. itax / tn_trustee / treasurer tax (≈80) — owner-only / adapters
7. socrata + ckan datasets (≈28) — adapters (`test_evictions.py` and others)
8. compiled_idx code tables (288 counties) — audited by `quality/hidden_types.py`, not a field reader
9. business registry (7) — adapters
10. federal courts / CourtListener (7) — adapters

So every family that has a debtor and a creditor is covered here; the rest are either owner-only
parcels (nothing to swap) or already have a dedicated adapter test. Adding a new family here is
one config dict plus a row in the harness.

## Running it

```bash
uv run python -m pytest tests/formats -q
```
