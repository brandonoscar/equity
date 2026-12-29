# Tax debt lists in the weekly match

Added 2026-12-28: 88 stored tax debt lists (343,456 debts) that no run read before. Each
is stored with a finished load, registered, and has a debt kind in `config/debt_kinds.yaml`
(`tax_delinquency` or `tax_lien`). Each is read for its debt document type only
(`TAX_LIEN_STATE`, or `EXECUTION` for a sheriff's or constable's sale), so a release or court
order in the same list is never read as a debt. The run files are in
`config/match_sources/debtors/`.

A run was chosen for each list by where its county's owners are read: the run that reads that
county's owner list, else the state's statewide owner list. Texas lists covered only by
`tx.statewide.parcels` go to TX-REAL, one of the runs that reads it, so each list is read once.

| Run | Lists | Debts |
|---|---|---|
| AK | 6 | 2,304 |
| AL | 5 | 34,187 |
| DC | 1 | 1,313 |
| GA | 7 | 5,711 |
| ID | 1 | 35 |
| IL-COUNTIES | 4 | 35,804 |
| KY | 1 | 3,569 |
| MS-LAUDERDALE | 6 | 12,599 |
| MT | 1 | 744 |
| OH-COUNTIES | 14 | 3,770 |
| OK | 2 | 25,649 |
| PA | 18 | 22,383 |
| TX-COUNTIES | 3 | 9,495 |
| TX-HARRIS | 1 | 131 |
| TX-REAL | 10 | 54,313 |
| VA-COUNTIES | 5 | 24,416 |
| WI-KENOSHA | 2 | 1,499 |
| WV | 1 | 105,534 |

## Left out

15 lists are stored and kinded but no run reads an owner list for their county, so a
debtor there could only match by parcel id or by name statewide against other counties' owners.
They wait for that county's owner list:

- `md.caroline.tax_sale_2026` (104)
- `md.howard.tax_sale_2026` (296)
- `or.tillamook.tax_foreclosures` (39)
- `pa.armstrong.upset_sale` (373)
- `pa.cambria.unsold_tax_properties` (3,412)
- `pa.lehigh.tax_sale_results` (910)
- `pa.scranton.treasurer_sale_results` (484)
- `pa.wayne.private_sale_list` (193)
- `pa.wayne.repository_list` (1,592)
- `tn.cumberland.delinquent_tax_properties` (990, stored as document type OTHER)
- `va.buchanan.delinquent_taxes` (47,827)
- `va.cumberland.delinquent_taxes` (2,689)
- `va.giles.delinquent_taxes` (3,834)
- `va.surry.delinquent_taxes` (1,858)
- `va.sussex.delinquent_taxes` (2,625)

Nine of the 103 lists name no debtor, only a parcel. Six are added, each to a run that has
`parcel_on_lien` on, so they match through the parcel's owner: Schuylkill PA delinquent taxes,
Bucks PA tax sale results, Hopewell VA, Harris TX constable sales, and Boone and St. Clair IL
certificates. The other three (Caroline and Howard MD, Cumberland TN) are in the list above.

Mercer PA and Marion OH tax lists are not here: their code is in PR 344, which is not merged.

## Before and after (2026-12-28, stored data, three runs)

| Run | Matches before | After | New | Lost |
|---|---|---|---|---|
| AK | 2,192 | 4,618 | 2,426 (1,853 auto: the lien names the parcel; 573 review) | 0 |
| OK | 7,920 | 192,030 | 184,110 (19,044 auto; 165,066 review: same business name in the county) | 0 |
| KY | 13,339 | 13,339 | 0 | 0 |

Debtors matched auto: AK 24 to 1,877, OK 65 to 19,109. In AK and OK the parcel the lien names
was checked against that parcel's owner: the same name on 535 of 734 AK parcels and 14,696 of
19,024 OK parcels, the same first word on 706 and 18,455. A different owner usually means a
sale since the bill; the matcher shows the transfer badges.

OK's run now has `parcel_on_lien` on: without it the Oklahoma County roll matched only by
name, and with it every one of the 19,044 new auto matches comes from that roll.

KY gains nothing yet. `ky.jefferson.tax_sale_bills` carries 14-digit parcel ids and
`ky.jefferson.parcels` 12-digit ones, so no parcel joins, and by name its debtors match no
owner under the matcher's rules. Turning `parcel_on_lien` on for KY adds 7,925 auto matches,
but all from lists KY already read, so it is left for the matcher's owners to decide.


## PR 376's registered tax lists wired 2026-12-29 (search session)

This branch merges PR 376 (which registered 111 debt lists and sale files) into the PR 391 chain
and wires the tax debt lists among them that the weekly match can use. Same method as above:
every `tax_delinquency`/`tax_lien` source in `config/debt_kinds.yaml` that no run reads (155 with
PR 376 merged), kept only when stored with a finished load, not paused on its site's terms, and
with an owner list for its county (counting PR 353's owner lists). Each is read for its debt
document type only (`TAX_LIEN_STATE`).

**111 lists wired**, by run:

| Run | Lists |
|---|---|
| AZ-COUNTIES | 2 |
| CA | 5 |
| CO | 18 |
| CT | 1 |
| FL | 1 |
| GA | 1 |
| LA-LAFAYETTE | 1 |
| MN | 1 |
| MO | 2 |
| NC | 2 |
| NJ | 37 |
| NV-COUNTIES | 1 |
| NY | 6 |
| OH | 3 |
| OH-COUNTIES | 2 |
| OR | 1 |
| PA | 5 |
| TX-BEXAR | 1 |
| UT | 3 |
| VA-COUNTIES | 1 |
| WI-KENOSHA | 18 |

### Left out (named, not wired)

- **35 owner-less** — no owner list for their county even with PR 353 counted; they
  wait for that county's owner list. By state: {'ca': 6, 'ks': 1, 'ky': 6, 'md': 2, 'ok': 1, 'or': 1, 'pa': 7, 'tn': 1, 'ut': 5, 'va': 5}.
- **1 paused on site terms** — `ca.san_luis_obispo.defaulted_tax` (PR 371; noncommercial-use-only).
- **2 sale-notice only** — `ca.lake.tax_auction`, `ca.shasta.tax_auction` hold only `NOTICE_OF_SALE`
  records (no debt document type), so there is nothing to read as a debt.
- **1 registered without a refresh rule** — `ca.lake.defaulted_tax` (747 debts, all named) is stored
  but PR 376 registered no `config/refresh.yaml` rule for it, so a wired entry would sit at its first
  download unrefreshed (`test_refresh.py::test_every_match_run_debtor_is_refreshed_or_loaded_once_on_purpose`).
  Left out until its refresh rule is added; then it wires into CA like the rest.
- **4 parcel-only on a run without `parcel_on_lien`** — `nj.berlin_twp.tax_sale`,
  `nj.camden_city.municipal_liens`, `nj.west_new_york.tax_sale`, `ny.buffalo.tax_arrears` name no
  debtor; their run matches by name/address, not by the parcel the lien names, so they could not
  match. They wait for `parcel_on_lien` on their run or a debtor name in the list.

### Before and after (2026-12-29, stored data, scoped to one county's owners)

| Run / owners | Debtor parties | Before | After | New | Lost |
|---|---|---|---|---|---|
| OH-COUNTIES / `oh.ashtabula.parcels` | 0 → 3,123 | 0 | 247 (review) | 247 | 0 |
| NM / `nm.valencia.parcels` (PR 417) | 0 → 69 | 0 | 6 (1 auto, 5 review) | 6 | 0 |

Owner parties unchanged (73,557 for Ashtabula). Adding a debtor source is purely additive: the
matcher unions debtor sources and leaves owners and the other debtors untouched, so no existing
match is lost. The full run would read every county's owners; a per-county scope keeps the
before/after inside tonight's download limit.

### Merge order and the owner's lines

Merge order: **PR 338 → 361 → 391 → 376 → this.** This branch already contains a merge of PR 376,
so once 376 lands this reduces to the wiring. The wiring also depends on **PR 353** (owner lists)
for the counties whose owner coverage comes only from 353; without 353 those entries simply match
nothing (no error).

**Lines for the owner:** merging 376 into the 391 chain left six recorder indexes 376 registered
(`ne.lancaster`, `nj.monmouth`, `nv.humboldt`, `ny.wayne`, `ut.juab`, `ut.sanpete` — all
`.recorder_index`) with no verdict in `config/match_sources/judgment_indexes.yaml`, which
`tests/test_match_wiring.py` requires. They are held by hand (`hold:`) pending
`python -m equity.match_wiring measure`, which is PR 391's judgment-index job, not this tax-list
PR's. Re-measure and replace the holds when 376 and 391 are reconciled.

**Known failing test, not this PR's change (`test_refresh.py::test_the_hosted_loader_builds_every_match_run_source`):**
PR 376 ships `wa.courts.superior_judgments` as `enabled: false` (its config, "awaiting an owner
ruling") yet also lists it in the WA run's `courts`. The chain's `state_sources` now includes
`courts`, so the test counts it among sources that must be built, while the hosted loader rightly
skips an `enabled: false` source — a contradiction. This reproduces on the **bare merge of PR 376
into the chain, before any wiring in this PR** (so it is not caused by the tax-list changes).
The fix belongs to PR 376 / the WA-run owner: either enable the source, drop it from the WA
`courts` list until it is enabled, or have `test_refresh` exclude `enabled: false` sources from
`wanted` (as `match_run_sources` already does). This PR leaves it untouched.
