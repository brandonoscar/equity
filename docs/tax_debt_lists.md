# Tax debt lists in the weekly match

Added 2026-12-28: 88 stored tax debt lists (343,456 debts) that no run read before; three were taken
out again (below). Each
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
| GA | 7 | 5,711 |
| ID | 1 | 35 |
| IL-COUNTIES | 4 | 35,804 |
| MS-LAUDERDALE | 6 | 12,599 |
| MT | 1 | 744 |
| OH-COUNTIES | 14 | 3,770 |
| OK | 2 | 25,649 |
| PA | 18 | 22,383 |
| TX-COUNTIES | 3 | 9,495 |
| TX-REAL | 10 | 54,313 |
| VA-COUNTIES | 5 | 24,416 |
| WI-KENOSHA | 2 | 1,499 |
| WV | 1 | 105,534 |

Taken out again on 2026-12-30, because the run already read the same debts in another list and each
would count twice: `ky.jefferson.tax_sale_bills` (the same PDF as `ky.jefferson.delinquent_tax_bills`)
and `dc.otr.tax_lien_sale` (the same lots as `dc.otr.delinquent_taxes`). `tx.harris.constable_sales`
is out too: it states no amount and no debtor, and its own config says the same taxes may be in
`tx.harris.delinquent_taxes`, which TX-HARRIS reads. That leaves 85 lists.

Not checked: whether a parcel is on two of the four Clayton County GA sale lists (98 rows in all). If
one is, its tax counts twice in the open totals.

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
Bucks PA tax sale results, Hopewell VA, Harris TX constable sales (taken out again), and Boone and St. Clair IL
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

## Recount 2026-12-29 (search session)

Re-derived the unread set from the committed config, not from a saved list. Method: take every
`tax_delinquency` and `tax_lien` source in `config/debt_kinds.yaml` (652), subtract every source
any run already reads — the 852 debtor sources hand-listed in `STATES`
(`src/equity/matching/resolve.py`) plus the 161 entries in `config/match_sources/debtors/` (PRs
338, 361, 391, all in this branch's base) — leaving **17** stored tax lists that no run reads. The
load state of each was read from the lake's stored bundle (a finished load), and a run was chosen
with the same rule as above, counting the owner lists PR 353 adds as well as those already in
`STATES`.

Result: of the 17, **one is connectable and is added here** — `nm.valencia.tax_auction` (69 debts,
all `TAX_LIEN_STATE`, all name a debtor, all tied to a parcel), to NM, whose run already reads
`nm.valencia.parcels`. The other **16 have no owner list for their county**, even with PR 353's
owner lists counted, so a debtor there could match only by parcel id or by name statewide; they
wait for that county's owner list. They are the 15 already listed under "Left out" above, plus
`ok.county_treasurers.tax_resale` (stored since).

None of the 17 is among the 55 source ids paused on their site's terms by PRs 371, 376, 405, 406,
408 and 409 (PR 367 adds a source; it pauses none).

This count (17 unread, 1 connectable) **differs from a 92-list / 88,518-debt figure reported
elsewhere**. Against the current committed config almost every stored tax list is already read: the
92 most likely counted PR 376's 111 newly registered lists (not in this branch, and PR 376 itself
pauses a subset of them on their terms) and/or predated the growth of the `STATES` debtor lists.
Connecting PR 376's lists is a separate step that needs PR 376 merged first.

### Before and after (2026-12-29, stored data, NM scoped to Valencia owners)

| Run (scope) | Debtor parties | Matches before | After | New | Lost |
|---|---|---|---|---|---|
| NM / `nm.valencia.parcels` | 0 → 69 | 0 | 6 (1 auto, 5 review) | 6 | 0 |

Owner parties unchanged at 9,320. NM's only prior debtor source, `nm.ptd.tax_auctions`, is stored
with no records, so NM had no debtor matches before; adding `nm.valencia.tax_auction` is purely
additive — it adds debtors and matches and removes none, as adding any debtor source must, since
the matcher unions debtor sources and leaves the owners and the other debtors untouched.

## The lists of #376 (2026-12-30, from #426)

#426 chose a run for 111 tax debt lists that #376 registers. All are registered on main now.
Of the first 72, their runs read 71; `ut.utah.delinquent_taxes` stays out, because its site is paused
(`config/paused_sources.yaml`):

| Run | Lists |
|---|---:|
| AZ-COUNTIES | 2 |
| CA | 2 |
| CO | 18 |
| CT | 1 |
| FL | 1 |
| NC | 1 |
| NJ | 37 |
| NV-COUNTIES | 1 |
| NY | 6 |
| UT | 2 |

The other 39 came with #376 and are read since it merged. All 39 are stored with a finished load
(storage's file list, 2026-12-30). A list chosen before its source is registered waits in
`config/match_sources/waiting.yaml`, and one command moves it:

```bash
uv run python -m equity.match_wiring promote
```

| Run | Came with #376 |
|---|---|
| CA | `ca.colusa.impending_power_to_sell`, `ca.colusa.tax_default_list` |
| GA | `ga.camden.tax_sale` |
| LA-LAFAYETTE | `la.lafayette.adjudicated_property` |
| MN | `mn.sibley.delinquent_taxes` |
| MO | `mo.franklin.tax_sale_2023`, `mo.franklin.tax_sale_2024` |
| NC | `nc.wilkesboro.tax_liens_2025` |
| OH | `oh.ashtabula.delinquent_manufactured_homes`, `oh.ashtabula.delinquent_taxes`, `oh.marion.delinquent_taxes` |
| OH-COUNTIES | `oh.montgomery.washington_twp_delinquent_taxes`, `oh.tuscarawas.delinquent_taxes` |
| OR | `or.lake.tax_foreclosures` |
| PA | `pa.beaver.judicial_sale`, `pa.beaver.repository_list`, `pa.erie.upset_sale`, `pa.mercer.repository_list`, `pa.mercer.unsold_at_upset_sale` |
| TX-BEXAR | `tx.tyler.delinquent_properties` |
| VA-COUNTIES | `va.chesapeake_city.tax_delinquent_parcels` |
| WI-KENOSHA | `wi.calumet.delinquent_taxes`, `wi.clark.delinquent_taxes`, `wi.iron.delinquent_taxes`, `wi.lafayette.delinquent_taxes`, `wi.lincoln.delinquent_taxes`, `wi.manitowoc.delinquent_taxes`, `wi.marathon.delinquent_taxes`, `wi.marinette.delinquent_taxes`, `wi.milwaukee.delinquent_personal_property`, `wi.oneida.delinquent_taxes`, `wi.ozaukee.delinquent_taxes`, `wi.racine.delinquent_taxes`, `wi.sauk.delinquent_taxes`, `wi.shawano.delinquent_taxes`, `wi.trempealeau.delinquent_taxes`, `wi.vilas.delinquent_taxes`, `wi.walworth.delinquent_taxes`, `wi.wood.delinquent_taxes` |

`tx.tyler.delinquent_properties` names no owner, only the parcel. TX-BEXAR matches by parcel and reads
the statewide roll; TX-REAL, which reads the other lists of that roll, does not match by parcel.

Left out by #426, with its reasons: 35 lists with no owner list for their county; four that name only
a parcel, on a run that does not match by parcel (`nj.berlin_twp.tax_sale`,
`nj.camden_city.municipal_liens`, `nj.west_new_york.tax_sale`, `ny.buffalo.tax_arrears`); two that hold
only sale notices (`ca.lake.tax_auction`, `ca.shasta.tax_auction`); `ca.lake.defaulted_tax`, which has no
refresh rule; and `ca.san_luis_obispo.defaulted_tax`, paused on its site's terms.

Checked on stored data by #426 (2026-12-29, one county's owners): OH-COUNTIES with Ashtabula went
from 0 to 247 review matches and lost none. The other 110 were not run on stored data.
