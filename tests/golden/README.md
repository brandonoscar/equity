# Golden cases

Hand-verified, written by Brandon. CODEOWNERS-protected: changes need Brandon's review.

Each file in `cases/` is one judgment traced by hand from the source documents:
debtor → parcels the debtor (or the debtor's entities) owned → liens on each parcel in priority
order → estimated equity → flags. The pipeline must reproduce it **exactly**.

1. Copy `TEMPLATE.yaml` to `cases/<state>-<county>-<case-number>.yaml`.
2. Fill every field from the documents themselves (deed books, docket, assessor card), not from
   this system's output.
3. Cite every fact (`source`: county + instrument number / case number / parcel id, and the date
   you looked).

`test_golden.py` runs every case through the Phase 5 query. Until that query exists, any case
file makes the test fail. That is intended: golden cases are the acceptance test for Phase 5.

Do not put real people's names in this public repo. Either keep `cases/` local (it's tracked, so
add them only once the repo is private), or replace names with stable pseudonyms and keep a
private mapping.

## Pilot lead check (Westchester NY, Dauphin PA, Butler PA)

A separate, independent check of the pilot leads lives in `docs/pilots/check_log.md` (totals and
causes only). Its 30+ hand-checkable cases — one yes/no each, with the raw records beside the
question and `verified_by` left empty for Brandon — are written to `data/derived/pilots/golden/`
(git-ignored, because they carry real names and addresses). The checker reads only the **claim**
(debtor, case, parcel) and the **raw records**, never the builder's grade, equity or reasons.

The verdict rules it applies are pinned by `tests/pilots/test_lead_check_rules.py` (synthetic,
in CI): a satisfied or vacated judgment is a REJECT; a lien past its state life (PA 5 yrs, NY
10 yrs) with no revival is a REJECT; a debtor who owns no confirmable parcel in the lien's county
is CAN'T-TELL (coverage gaps are not proof of non-ownership); and a county that stores no payoff
data leaves "still unpaid" CAN'T-TELL even when ownership and an in-date lien both hold. A debt
that is not a money judgment (e.g. a tax lien) is CAN'T-TELL, outside these judgment checks.
