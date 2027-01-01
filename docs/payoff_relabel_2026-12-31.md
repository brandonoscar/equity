# Payoff labels corrected in seven county recorder indexes (2026-12-31)

A reconveyance is how a paid-off deed of trust is recorded. Seven recorder configs filed it as
`OTHER`, so a paid-off loan could look open. The owner approved relabeling it on 2026-12-31.

- **Configs:** 15 document names in ca.mendocino, mt.lewis_and_clark, ut.summit, ut.tooele,
  wa.clallam, wa.jefferson and wa.spokane now map to `RELEASE` (with `ref: releases`) or
  `PARTIAL_RELEASE`. Party roles stay `other`, as `docs/type_corrections.md` asks.
- **Stored rows:** only `doc_type` changes, with `fact_hash` and `row_id` recomputed by the loader's
  own rule. `doc_type_raw` (the county's wording) is untouched. Each old file is saved first under
  `derived/repair_backup/<source>/2026-12-31T1735/instrument/` in the lake bucket.
- **Do not push** a local copy of these seven sources made before the relabel: it would put the
  old labels back.
- **Not done:** the document a stored reconveyance cites was not kept when its type was `OTHER`, so
  stored rows gain no `instrument_ref`; days read from now on do. Other releases and satisfactions
  still filed as `OTHER`, and documents listed under two types, are separate decisions.
