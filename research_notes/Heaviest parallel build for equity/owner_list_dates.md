# Owner lists that are older than the date we store

Checked 2026-12-29, 00:25 to 00:45 UTC, on main with the 81 owner lists PR 356 registered. County-level facts only.

**90 county owner lists are a year or more old by their own settings file. 42 are two years or more. All 42 store their owners as of November or December 2026.**

- **How it was found:** I read every comment in `config/counties/*.yaml` that dates the data ("last edited", "owners are as of", "release", "snapshot"), listed the counties by hand, then confirmed by script that the date is in the file and that an owner is mapped. Counties whose settings give no date are not in this list, so the true number can be higher. Statewide lists were not checked.
- **How the stored date was checked:** one `owner_snapshot` file read for each of the 42. The stored `observed_on` runs from 2026-11-25 to 2026-12-23 in all of them. That is the day we read the list. The schema says so ("the date we first" saw it), and `src/equity/ingest.py` (`title_vesting`) carries the same day into ownership dates.
- **Weekly match:** `src/equity/matching/resolve.py` names 35 of the 42 and has no age check. Open PR 353 would add the other seven: Mahaska, Benton, Dallas and Clinton IA, Nobles MN, Berrien MI and San Miguel NM.
- **Rows:** the 42 lists state 1,393,251 parcels in total (one states no count).
- **What it can break:**
  - A person who sold since then still shows as today's owner. In Butler PA the seller is still the listed owner on 263 of 316 later deeds.
  - `src/equity/forensic.py` (line 879) adds the flag `debtor_still_listed` when the debtor is on an owner list stored with a date after the deed. With an old list that flag is wrong for any deed recorded between the list's real date and the day we read it. Traced in code, not counted.
  - Lebanon PA holds 16,216 stored court judgments, and its owner list was last edited in June 2017.
- **Fix, not started:** add an "owners as of" date to each county's settings, store it beside the day we read the list, and use it in the owner search, the lead sheet and that flag. It touches shared files, so it needs a check against open pull requests first.

## Two years or more

| Owner list | Data from | Parcels stated |
|---|---|---|
| pa.lebanon.parcels | 2017-06 | 52,276 |
| pa.clearfield.parcels | 2020-08 | 69,274 |
| ks.labette.parcels | 2022-02 | 15,408 |
| pa.warren.parcels | 2022-05 | 31,245 |
| pa.venango.parcels | 2022-06 | 36,272 |
| mo.jasper.parcels | 2022-06 | 60,742 |
| ia.wayne.parcels | 2023-01 | 14,002 |
| nd.mcintosh.parcels | 2023-02 | not stated |
| il.warren.parcels | 2023-03 | 14,193 |
| pa.butler.parcels | 2023-04 | 96,584 |
| ga.meriwether.parcels | 2023-05 | 16,511 |
| ga.chattahoochee.parcels | 2023-05 | 1,785 |
| nm.san_miguel.parcels | 2023-06 | 29,612 |
| pa.bedford.parcels | 2023-07 | 34,225 |
| il.edwards.parcels | 2023-07 | 7,574 |
| pa.fayette.parcels | 2023-09 | 77,806 |
| sd.dewey.parcels | 2023-10 | 12,523 |
| ga.clay.parcels | 2023-10 | 3,063 |
| mo.bollinger.parcels | 2023-12 | 12,563 |
| ga.evans.parcels | 2024-02 | 6,636 |
| ga.douglas.parcels | 2024-02 | 55,769 |
| mi.cass.parcels | 2024-03 | 36,105 |
| ok.kay.parcels | 2024-04 | 30,464 |
| ia.mahaska.parcels | 2024-04 | 22,455 |
| il.fulton.parcels | 2024-05 | 27,610 |
| mn.wadena.parcels | 2024-06 | 11,332 |
| ia.benton.parcels | 2024-06 | 17,744 |
| wy.natrona.parcels | 2024-08 | 42,718 |
| pa.juniata.parcels | 2024-08 | 13,624 |
| nm.torrance.parcels | 2024-08 | 29,169 |
| ga.twiggs.parcels | 2024-08 | 7,069 |
| mi.ingham.parcels | 2024-09 | 101,733 |
| mi.branch.parcels | 2024-09 | 26,860 |
| ga.barrow.parcels | 2024-09 | 38,071 |
| mn.nobles.parcels | 2024-10 | 5,164 |
| mi.lapeer.parcels | 2024-10 | 43,573 |
| mi.hillsdale.parcels | 2024-10 | 33,531 |
| ia.dallas.parcels | 2024-10 | 53,150 |
| ca.merced.parcels | 2024-10 | 90,129 |
| mi.berrien.parcels | 2024-11 | 86,327 |
| ia.clinton.parcels | 2024-11 | 12,405 |
| va.powhatan.parcels | 2024-12 | 15,955 |

## One to two years

va.danville_city (2025-01), ut.iron (2025-02), va.shenandoah (2025-03), va.radford_city (2025-03), mi.roscommon (2025-03), ks.barber (2025-03), ga.houston (2025-03), or.josephine (2025-04), mo.franklin (2025-04), mn.rock (2025-04), mn.nicollet (2025-04), id.bonneville (2025-04), mi.huron (2025-05), ga.telfair (2025-05), ga.chatham (2025-05), va.colonial_heights_city (2025-06), ut.morgan (2025-06), nm.santa_fe (2025-06), ks.crawford (2025-06), ga.newton (2025-06), az.yavapai (2025-06), ga.turner (2025-07), ga.taylor (2025-07), ga.jefferson (2025-07), ga.decatur (2025-07), mi.saginaw (2025-08), la.ouachita (2025-08), id.twin_falls (2025-08), ia.floyd (2025-08), co.cheyenne (2025-08), mn.le_sueur (2025-09), il.clinton (2025-09), ga.mcintosh (2025-09), ga.laurens (2025-09), ga.greene (2025-09), ga.chattooga (2025-09), ca.richmond (2025-09), sc.williamsburg (2025-10), sc.kershaw (2025-10), la.st_tammany (2025-10), ga.brantley (2025-10), al.st_clair (2025-10), al.hale (2025-10), tx.webb (2025-11), sc.mccormick (2025-11), sc.greenwood (2025-11), sc.edgefield (2025-11), ga.walker (2025-12).
