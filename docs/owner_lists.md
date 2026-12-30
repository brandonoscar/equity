# Stored owner lists put into the weekly match

**2026-12-30:** main had since given five of these lists to their runs itself (`ne.adams.parcels`,
`nv.humboldt.assessor_roll`, `sc.jasper.parcels`, `sc.calhoun.parcels`, `va.wise.parcels`). Naming a
list twice stops the matcher, so they are taken out of `config/match_sources/owners/`; the runs still
read them. `nv.lander.assessor_roll` is out too: main reads the county through `nv.lander.parcels`,
whose numbers are printed another way, so each parcel would count twice. The tables below count them as added.

Piece 23 of `docs/next_five.md`. Counted from the lake bucket on 2026-12-28 against the runs in
`src/equity/matching/resolve.py` on PR 338's branch: **136** stored sources with an `owner_snapshot`
table were read by no match run, holding **6,387,651** owner rows.

- **Added:** 113 lists, 5,162,533 owner rows, through the files in
  `config/match_sources/owners/` (one per run).
- **Left out:** 23 duplicates, 1,225,118 rows. Each repeats the owners of a
  list a run already reads, or of the list added in its place, so no owner is left unread by them.
  Unread rows fall from 6,387,651 to 1,225,118; the rest are these duplicates.
- **No names:** none. Every one of the 136 has an owner name on every row.
- **Held for terms:** none. Each list's terms note (the `source` table's `terms_summary`) was read.
  The use limits it records (no resale, no commercial name and address lists, no mailing lists, one
  internal use only) are the same as on lists the runs already read (for example 22 Kansas rolls
  with `no_mailing_list,no_resale`, 15 Washington rolls with `no_commercial_name_address_lists`);
  matching debts to owners for the owner's own recovery is none of those uses.
- **Not registered:** 81 of the added lists are registered neither on `main` nor in PR 343.
  The match reads them from storage all the same; the hosted loader only builds registered
  sources, so these are not refreshed until registered. Listed below for the session that
  registers sources.

## How each choice was made

- A list joins its state's general run: the only run of the state, or `TX-COUNTIES`,
  `IL-COUNTIES`, `VA-COUNTIES`, `NV-COUNTIES`, `MI-COUNTIES`, `MD-COUNTIES`, `NE-COUNTIES` or `PA`.
- **Duplicate:** a run already reads a list for the same county (same name, the same county code
  in `config/counties/` on main, PR 343 or PR 338's branch, or the same owner count and county
  code), or two unread lists cover one county. The one kept has mailing addresses;
  with both mailing, the larger and newer.
- **County list and statewide list:** where the run reads a statewide roll that covers the county,
  the statewide roll's owners in that county were checked for mailing addresses (the county's parts
  only were downloaded):
  - Indiana `in.dlgf.parcels` (Allen, Delaware, Monroe, Adams: 99 to 100% mailing) and New York
    `ny.local_rolls.parcels` (Saratoga, Niagara: 100%): the statewide roll is kept, the county list
    left out.
  - Arkansas `ar.statewide.parcels` (Benton: 0 of 18,006 sampled with mailing): `ar.benton.parcels`
    (100%) is added beside it.
  - Mississippi `ms.statewide.parcels` (Winston: 3,218 of 16,580 with mailing, 19%):
    `ms.winston.parcels` (99%) is added to all four MS runs, each of which reads the statewide roll.
  - Texas: `tx.statewide.parcels` holds Bexar's owners with mailing on 100%. The 27 Texas county
    rolls go to `TX-COUNTIES`, which reads county rolls and not the statewide one; the county-named
    runs (TX-BEXAR and the others) already read the statewide roll and are left as they are.
- Duplicate choices: `tn.rutherford.parcels`: duplicate of tn.rutherford.cama, which TN reads (both 100% mailing; the cama roll is larger and newer); `il.st_clair.parcels`: duplicate of il.stclair.parcels, which IL-COUNTIES reads (same county, same owners, both mailing); `il.danville.parcels`: duplicate of il.vermilion.parcels, which IL-COUNTIES reads (the same 25,004 owners); `il.de_witt.parcels`: duplicate of il.dewitt.parcels, which IL-COUNTIES reads (the same 10,543 owners); `tx.guadalupe.cad_roll`: duplicate of tx.guadalupe.parcels, which TX-COUNTIES reads (same county, both mailing); `tx.gregg.parcels`: duplicate of tx.gregg.cad_roll, added here instead (both mailing; the CAD roll has 2,026 more owners); `nv.carson_city.parcels`: duplicate of nv.carsoncity.parcels, which NV-COUNTIES reads; `nv.white_pine.parcels`: duplicate of nv.whitepine.parcels, which NV-COUNTIES reads; `nv.elko.parcels`: duplicate of nv.elko.assessor_roll, which NV-COUNTIES reads (this one has no mailing addresses); `nv.humboldt.parcels`: duplicate of nv.humboldt.assessor_roll, added here instead (this one has no mailing addresses); `nv.lander.parcels`: duplicate of nv.lander.assessor_roll, added here instead (same mailing share; the roll is larger and newer); `in.allen.parcels`: duplicate of in.dlgf.parcels, which IN reads (statewide, mailing on 100% of Allen's owners); `in.delaware.parcels`: duplicate of in.dlgf.parcels, which IN reads (statewide, mailing on 100% of Delaware's owners); `in.monroe.parcels`: duplicate of in.dlgf.parcels, which IN reads (statewide, mailing on 99% of Monroe's owners); `in.adams.parcels`: duplicate of in.dlgf.parcels, which IN reads (statewide, mailing on 100% of Adams's owners); `ny.saratoga.parcels`: duplicate of ny.local_rolls.parcels, which NY reads (statewide, mailing on 100% of Saratoga's owners); `ny.niagara.parcels`: duplicate of ny.local_rolls.parcels, which NY reads (statewide, mailing on 100% of Niagara's owners); `ak.ketchikan_gateway.parcels`: duplicate of ak.ketchikan.parcels, which AK reads (county 02130; 9,281 owners there); `ak.kodiak_island.parcels`: duplicate of ak.kodiak.parcels, which AK reads (county 02150; 6,841 owners there); `va.franklin.parcels`: duplicate of va.franklin_county.parcels, which VA-COUNTIES reads (county 51067); `va.charlottesville.parcels`: duplicate of va.charlottesville_city.parcels, which VA-COUNTIES reads (county 51540; the same 15,792 owners); `va.winchester.parcels`: duplicate of va.winchester_city.parcels, which VA-COUNTIES reads (county 51840); `va.harrisonburg.parcels`: duplicate of va.harrisonburg_city.parcels, which VA-COUNTIES reads (county 51660).

## All 136, largest first

Owners: rows in the list's `owner_snapshot`. Mailing: share of its owner rows whose party has a
mailing street line. Read: newest `fetch_log.retrieved_at`. Registered: on `main`, only in PR 343, or
neither.

| Source | Owners | Names | Mailing | Read | Registered | Terms note | Result |
|---|---:|---:|---:|---|---|---|---|
| `tx.bexar.parcels` | 723,652 | 100% | 100% | 2026-12-24 | no | none recorded | added to TX-COUNTIES |
| `co.el_paso.parcels` | 416,142 | 100% | 100% | 2026-12-23 | PR 343 | none recorded | added to CO |
| `tn.rutherford.parcels` | 181,206 | 100% | 100% | 2026-11-22 | main | none recorded | left out: duplicate |
| `ar.benton.parcels` | 174,276 | 100% | 100% | 2026-12-23 | no | none recorded | added to AR |
| `tx.bell.cad_roll` | 167,011 | 100% | 54% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `in.allen.parcels` | 166,728 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | left out: duplicate |
| `tx.nueces.cad_roll` | 157,453 | 100% | 100% | 2026-12-15 | no | none recorded | added to TX-COUNTIES |
| `il.sangamon.parcels` | 148,823 | 100% | 100% | 2026-12-24 | no | none recorded | added to IL-COUNTIES |
| `il.st_clair.parcels` | 147,755 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `mo.clay.parcels` | 128,746 | 100% | 100% | 2026-12-14 | no | none recorded | added to MO |
| `ny.saratoga.parcels` | 102,021 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `tx.guadalupe.cad_roll` | 100,545 | 100% | 100% | 2026-12-15 | no | none recorded | left out: duplicate |
| `tx.kaufman.cad_roll` | 99,840 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `ca.butte.parcels` | 95,814 | 100% | 100% | 2026-12-14 | no | none recorded | added to CA |
| `ca.shasta.parcels` | 94,365 | 100% | 97% | 2026-12-14 | no | none recorded | added to CA |
| `ny.niagara.parcels` | 93,478 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `mi.st_clair.parcels` | 88,267 | 100% | 99% | 2026-12-14 | no | none recorded | added to MI-COUNTIES |
| `mi.berrien.parcels` | 85,907 | 100% | 100% | 2026-12-14 | no | none recorded | added to MI-COUNTIES |
| `tx.brazos.cad_roll` | 81,301 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `wa.skagit.parcels` | 73,493 | 100% | 92% | 2026-12-14 | no | no_commercial_name_address_lists, no_mailing_list, no_resale | added to WA |
| `or.douglas.parcels` | 68,786 | 100% | 97% | 2026-12-14 | no | none recorded | added to OR |
| `il.rock_island.parcels` | 65,708 | 100% | 81% | 2026-12-14 | no | none recorded | added to IL-COUNTIES |
| `nm.taos.parcels` | 65,063 | 100% | 100% | 2026-12-14 | no | none recorded | added to NM |
| `tx.gregg.cad_roll` | 63,720 | 100% | 100% | 2026-12-23 | no | none recorded | added to TX-COUNTIES |
| `sc.oconee.parcels` | 63,025 | 100% | 100% | 2026-12-14 | no | none recorded | added to SC |
| `ne.adams.parcels` | 61,781 | 100% | 100% | 2026-12-23 | no | none recorded | added to NE-COUNTIES |
| `tx.gregg.parcels` | 61,694 | 100% | 100% | 2026-12-23 | no | none recorded | left out: duplicate |
| `in.delaware.parcels` | 58,656 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | left out: duplicate |
| `wa.cowlitz.parcels` | 57,822 | 100% | 99% | 2026-12-14 | no | no_commercial_name_address_lists, no_mailing_list, no_resale | added to WA |
| `in.monroe.parcels` | 55,789 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | left out: duplicate |
| `nm.eddy.parcels` | 52,675 | 100% | 98% | 2026-12-14 | no | none recorded | added to NM |
| `va.roanoke_city.parcels` | 52,423 | 100% | 100% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `ia.dallas.parcels` | 52,393 | 100% | 99% | 2026-12-23 | main | none recorded | added to IA |
| `va.pittsylvania.parcels` | 50,150 | 100% | 99% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `va.bedford.parcels` | 49,798 | 100% | 99% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `wa.clallam.parcels` | 49,774 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | added to WA |
| `tx.waller.cad_roll` | 49,106 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `md.cecil.parcels` | 48,296 | 100% | 100% | 2026-12-15 | no | none recorded | added to MD-COUNTIES |
| `tx.hardin.cad_roll` | 47,435 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `nv.elko.parcels` | 45,434 | 100% | 0% | 2026-12-24 | no | none recorded | left out: duplicate |
| `ut.summit.parcels` | 43,866 | 100% | 100% | 2026-12-14 | no | none recorded | added to UT |
| `va.franklin.parcels` | 43,144 | 100% | 98% | 2026-12-14 | no | none recorded | left out: duplicate |
| `il.dekalb.parcels` | 43,129 | 100% | 93% | 2026-12-14 | no | none recorded | added to IL-COUNTIES |
| `or.coos.parcels` | 42,477 | 100% | 0% | 2026-12-14 | no | none recorded | added to OR |
| `al.colbert.parcels` | 42,469 | 100% | 100% | 2026-12-14 | no | none recorded | added to AL |
| `sc.darlington.parcels` | 41,597 | 100% | 100% | 2026-12-14 | no | none recorded | added to SC |
| `tx.san_patricio.cad_roll` | 41,580 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.walker.cad_roll` | 40,619 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.hill.cad_roll` | 39,280 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `or.benton.parcels` | 38,716 | 100% | 100% | 2026-12-14 | no | none recorded | added to OR |
| `va.wise.parcels` | 37,815 | 100% | 100% | 2026-12-23 | no | none recorded | added to VA-COUNTIES |
| `mo.cole.parcels` | 35,713 | 100% | 100% | 2026-12-14 | no | none recorded | added to MO |
| `or.polk.parcels` | 35,407 | 100% | 100% | 2026-12-24 | no | internal_use_only, no_redistribution | added to OR |
| `ut.tooele.parcels` | 34,888 | 100% | 100% | 2026-12-14 | no | none recorded | added to UT |
| `il.jackson.parcels` | 33,815 | 100% | 100% | 2026-12-14 | no | none recorded | added to IL-COUNTIES |
| `tx.upshur.cad_roll` | 32,950 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.wilson.cad_roll` | 32,813 | 100% | 100% | 2026-12-23 | no | none recorded | added to TX-COUNTIES |
| `tx.gillespie.cad_roll` | 32,589 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `wa.jefferson.parcels` | 32,083 | 100% | 0% | 2026-12-14 | no | attribution_required, no_commercial_name_address_lists, no_resale | added to WA |
| `mi.cheboygan.parcels` | 30,315 | 100% | 100% | 2026-12-14 | no | none recorded | added to MI-COUNTIES |
| `md.queen_annes.parcels` | 27,786 | 100% | 99% | 2026-12-15 | no | none recorded | added to MD-COUNTIES |
| `il.iroquois.parcels` | 27,645 | 100% | 0% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `tx.trinity.cad_roll` | 26,454 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.aransas.cad_roll` | 26,406 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `il.woodford.parcels` | 25,567 | 100% | 85% | 2026-12-14 | no | none recorded | added to IL-COUNTIES |
| `il.danville.parcels` | 25,006 | 100% | 100% | 2026-12-23 | no | none recorded | left out: duplicate |
| `ks.crawford.parcels` | 24,880 | 100% | 0% | 2026-12-14 | no | no_mailing_list, no_resale | added to KS |
| `nm.san_miguel.parcels` | 24,847 | 100% | 100% | 2026-12-23 | no | none recorded | added to NM |
| `ia.muscatine.parcels` | 24,784 | 100% | 99% | 2026-12-14 | no | none recorded | added to IA |
| `mn.todd.parcels` | 23,723 | 100% | 0% | 2026-12-14 | no | none recorded | added to MN |
| `tx.washington.cad_roll` | 23,515 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `pa.perry.parcels` | 22,460 | 100% | 100% | 2026-12-15 | no | none recorded | added to PA |
| `tx.howard.cad_roll` | 22,405 | 100% | 99% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `ia.mahaska.parcels` | 22,346 | 100% | 99% | 2026-12-23 | main | none recorded | added to IA |
| `va.smyth.parcels` | 21,990 | 100% | 100% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `nv.carson_city.parcels` | 21,729 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `va.orange.parcels` | 21,196 | 100% | 100% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `va.botetourt.parcels` | 21,137 | 100% | 99% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `tx.shelby.cad_roll` | 21,109 | 100% | 96% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `il.shelby.parcels` | 21,097 | 100% | 0% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `tx.lavaca.cad_roll` | 20,779 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.titus.cad_roll` | 20,630 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `ms.winston.parcels` | 20,061 | 100% | 99% | 2026-12-23 | no | none recorded | added to MS-HARRISON, MS-HINDS, MS-JACKSON, MS-LAUDERDALE |
| `il.wayne.parcels` | 19,839 | 100% | 100% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `in.adams.parcels` | 19,763 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | left out: duplicate |
| `wa.yakima.parcels` | 19,196 | 100% | 100% | 2026-12-14 | no | no_commercial_name_address_lists, no_mailing_list, no_resale | added to WA |
| `il.jasper.parcels` | 19,049 | 100% | 0% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `sc.jasper.parcels` | 18,934 | 100% | 100% | 2026-12-23 | PR 343 | none recorded | added to SC |
| `ks.mcpherson.parcels` | 18,436 | 100% | 100% | 2026-12-14 | no | no_mailing_list, no_resale | added to KS |
| `nv.humboldt.assessor_roll` | 18,013 | 100% | 98% | 2026-12-23 | no | none recorded | added to NV-COUNTIES |
| `nv.humboldt.parcels` | 17,790 | 100% | 0% | 2026-12-23 | no | none recorded | left out: duplicate |
| `ia.benton.parcels` | 17,684 | 100% | 99% | 2026-12-23 | main | none recorded | added to IA |
| `ks.pottawatomie.parcels` | 17,643 | 100% | 100% | 2026-12-14 | no | no_mailing_list, no_resale | added to KS |
| `mn.meeker.parcels` | 17,598 | 100% | 100% | 2026-12-14 | no | none recorded | added to MN |
| `sc.calhoun.parcels` | 16,980 | 100% | 100% | 2026-12-23 | PR 343 | none recorded | added to SC |
| `mn.nicollet.parcels` | 16,507 | 100% | 100% | 2026-12-14 | no | none recorded | added to MN |
| `tx.newton.cad_roll` | 16,506 | 100% | 99% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `va.waynesboro.parcels` | 15,851 | 100% | 100% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `va.charlottesville.parcels` | 15,792 | 100% | 100% | 2026-12-14 | no | attribution_required | left out: duplicate |
| `sc.barnwell.parcels` | 15,532 | 100% | 99% | 2026-12-15 | no | none recorded | added to SC |
| `or.wasco.parcels` | 15,407 | 100% | 100% | 2026-12-24 | no | none recorded | added to OR |
| `il.lawrence.parcels` | 14,617 | 100% | 0% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `va.king_george.parcels` | 14,594 | 100% | 100% | 2026-12-15 | no | none recorded | added to VA-COUNTIES |
| `va.winchester.parcels` | 13,866 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `nv.churchill.parcels` | 13,848 | 100% | 100% | 2026-12-24 | no | none recorded | added to NV-COUNTIES |
| `wa.asotin.parcels` | 13,571 | 100% | 98% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | added to WA |
| `va.harrisonburg.parcels` | 13,507 | 100% | 100% | 2026-12-14 | no | none recorded | left out: duplicate |
| `va.manassas.parcels` | 13,505 | 100% | 0% | 2026-12-15 | no | none recorded | added to VA-COUNTIES |
| `va.bristol.parcels` | 13,412 | 100% | 100% | 2026-12-15 | no | none recorded | added to VA-COUNTIES |
| `ia.clinton.parcels` | 12,275 | 100% | 99% | 2026-12-23 | main | none recorded | added to IA |
| `mn.sibley.parcels` | 12,031 | 100% | 0% | 2026-12-14 | no | none recorded | added to MN |
| `ut.juab.parcels` | 11,853 | 100% | 0% | 2026-12-15 | no | none recorded | added to UT |
| `tx.dimmit.cad_roll` | 10,828 | 100% | 99% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `or.harney.parcels` | 10,581 | 100% | 89% | 2026-12-24 | no | none recorded | added to OR |
| `il.de_witt.parcels` | 10,543 | 100% | 0% | 2026-12-15 | no | none recorded | left out: duplicate |
| `il.ford.parcels` | 10,439 | 100% | 0% | 2026-12-15 | no | none recorded | added to IL-COUNTIES |
| `ks.atchison.parcels` | 9,871 | 100% | 0% | 2026-12-14 | no | no_mailing_list, no_resale | added to KS |
| `tx.kimble.cad_roll` | 9,738 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `tx.mason.cad_roll` | 9,622 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `ks.cloud.parcels` | 9,362 | 100% | 0% | 2026-12-15 | no | no_mailing_list, no_resale | added to KS |
| `va.fredericksburg.parcels` | 9,246 | 100% | 100% | 2026-12-14 | no | none recorded | added to VA-COUNTIES |
| `va.martinsville.parcels` | 8,618 | 100% | 100% | 2026-12-15 | no | none recorded | added to VA-COUNTIES |
| `ak.ketchikan_gateway.parcels` | 8,333 | 100% | 99% | 2026-12-15 | no | none recorded | left out: duplicate |
| `ut.morgan.parcels` | 8,287 | 100% | 97% | 2026-12-15 | no | none recorded | added to UT |
| `nv.lander.assessor_roll` | 7,925 | 100% | 93% | 2026-12-23 | no | none recorded | added to NV-COUNTIES |
| `nv.lander.parcels` | 7,802 | 100% | 93% | 2026-12-15 | no | none recorded | left out: duplicate |
| `nv.white_pine.parcels` | 7,694 | 100% | 100% | 2026-12-15 | no | none recorded | left out: duplicate |
| `tx.yoakum.cad_roll` | 6,992 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `ak.kodiak_island.parcels` | 6,843 | 100% | 100% | 2026-12-15 | no | none recorded | left out: duplicate |
| `tx.shackelford.cad_roll` | 5,964 | 100% | 100% | 2026-12-23 | main | none recorded | added to TX-COUNTIES |
| `mn.mahnomen.parcels` | 5,391 | 100% | 0% | 2026-12-15 | no | none recorded | added to MN |
| `va.manassas_park.parcels` | 5,113 | 100% | 99% | 2026-12-15 | no | none recorded | added to VA-COUNTIES |
| `mn.nobles.parcels` | 5,077 | 100% | 100% | 2026-12-23 | main | none recorded | added to MN |
| `wa.columbia.parcels` | 5,034 | 100% | 0% | 2026-12-14 | no | no_commercial_name_address_lists, no_resale | added to WA |
| `mn.rock.parcels` | 3,017 | 100% | 100% | 2026-12-23 | main | none recorded | added to MN |
| `or.wheeler.parcels` | 2,564 | 100% | 100% | 2026-12-24 | no | none recorded | added to OR |

## Added but not registered (for PR 343's session)

`al.colbert.parcels`, `ar.benton.parcels`, `ca.butte.parcels`, `ca.shasta.parcels`, `ia.muscatine.parcels`, `il.dekalb.parcels`, `il.ford.parcels`, `il.iroquois.parcels`, `il.jackson.parcels`, `il.jasper.parcels`, `il.lawrence.parcels`, `il.rock_island.parcels`, `il.sangamon.parcels`, `il.shelby.parcels`, `il.wayne.parcels`, `il.woodford.parcels`, `ks.atchison.parcels`, `ks.cloud.parcels`, `ks.crawford.parcels`, `ks.mcpherson.parcels`, `ks.pottawatomie.parcels`, `md.cecil.parcels`, `md.queen_annes.parcels`, `mi.berrien.parcels`, `mi.cheboygan.parcels`, `mi.st_clair.parcels`, `mn.mahnomen.parcels`, `mn.meeker.parcels`, `mn.nicollet.parcels`, `mn.sibley.parcels`, `mn.todd.parcels`, `mo.clay.parcels`, `mo.cole.parcels`, `ms.winston.parcels`, `ne.adams.parcels`, `nm.eddy.parcels`, `nm.san_miguel.parcels`, `nm.taos.parcels`, `nv.churchill.parcels`, `nv.humboldt.assessor_roll`, `nv.lander.assessor_roll`, `or.benton.parcels`, `or.coos.parcels`, `or.douglas.parcels`, `or.harney.parcels`, `or.polk.parcels`, `or.wasco.parcels`, `or.wheeler.parcels`, `pa.perry.parcels`, `sc.barnwell.parcels`, `sc.darlington.parcels`, `sc.oconee.parcels`, `tx.bexar.parcels`, `tx.gregg.cad_roll`, `tx.nueces.cad_roll`, `tx.wilson.cad_roll`, `ut.juab.parcels`, `ut.morgan.parcels`, `ut.summit.parcels`, `ut.tooele.parcels`, `va.bedford.parcels`, `va.botetourt.parcels`, `va.bristol.parcels`, `va.fredericksburg.parcels`, `va.king_george.parcels`, `va.manassas.parcels`, `va.manassas_park.parcels`, `va.martinsville.parcels`, `va.orange.parcels`, `va.pittsylvania.parcels`, `va.roanoke_city.parcels`, `va.smyth.parcels`, `va.waynesboro.parcels`, `va.wise.parcels`, `wa.asotin.parcels`, `wa.clallam.parcels`, `wa.columbia.parcels`, `wa.cowlitz.parcels`, `wa.jefferson.parcels`, `wa.skagit.parcels`, `wa.yakima.parcels`

## Before and after: Kansas, New Mexico, Alaska

Run on one machine (4 CPUs) on PR 338's branch as it stands and on this branch, against the same
downloaded copy of each run's sources (2.3 GB). Left out of both runs to stay under the 5 GB
download limit: `us.courtlistener.bankruptcy_dockets` (11.3 GB), `us.courtlistener.dockets` and the
optional national people registries, which the matcher reads as empty when absent. The test first added 10
lists: 5 Kansas (3 with no mailing address), 3 New Mexico, 2 Alaska. A later check by county code
found both Alaska lists to repeat lists AK already reads under other ids (`ak.ketchikan.parcels`,
`ak.kodiak.parcels`), so they were taken out and AK run again: it now adds no list, and its matches
are the same 2,192 before and after.

| Run | Owner parties | Matches | New | Lost | Seconds | Output | Peak memory |
|---|---|---:|---:|---:|---|---|---|
| KS | 800,711 → 880,903 | 407,086 → 407,415 | 331 | 0 (2 changed decision) | 72 → 68 | 484 MB → 484 MB | 4.1 → 4.2 GB |
| NM | 1,029,617 → 1,171,997 | 16,078 → 16,802 | 730 | 6 | 64 → 65 | 440 MB → 441 MB | 3.9 → 4.1 GB |
| AK (first try, with the 2 duplicate lists) | 404,149 → 419,325 | 2,192 → 2,245 | 53 | 0 | 50 → 50 | 438 MB → 438 MB | 3.6 → 3.7 GB |
| AK (duplicates taken out) | 404,149 → 404,149 | 2,192 → 2,192 | 0 | 0 | 50 → 74 | 438 MB → 438 MB | 3.6 → 3.7 GB |

New matches by rule (decision): KS org_name_county 208 (review), person_at_org_owner_mailing 70
(review), org_name_address 32 (auto), org_name_zip 8 (auto), person_name_address 4 (auto) and 1
(review), 8 more review; NM org_name_zip 339 (auto), org_name_county 225 (review),
person_at_org_owner_mailing 129 (review), person_name_address 30 (auto), 6 more. (The first AK try's 53 came from the two duplicate lists.) Debts matched automatically: KS 751 → 761 (open amount
$16,239,520 → $16,388,262), NM 76 → 85 ($4,036,770 → $5,303,445), AK unchanged.

**Lost or changed, and why** (the matcher's own rules, not a fault in a list):

- NM, 6 review matches (`person_at_org_owner_mailing`), all one debtor at one out-of-state mailing
  address. The rule drops an address that takes tax bills for more than `MAIL_SHARED_MAX` (10) owner
  names, as a manager's, lawyer's or bank's office. Four lists the run read already have 7 names
  there; `nm.eddy.parcels` adds 3, so the address now counts as such an office and the 6 leads drop.
  This is the one match loss. Keeping it would mean leaving out Eddy's 52,675 owners.
- KS, 2 matches kept with a changed decision: the same debtor, debt, owner and parcel, matched on a
  different form of the owner's name now that more owners are read. One moved from review to auto,
  one from auto to review.

## 30 new matches checked against the stored records

Sampled across the three runs (up to 3 per rule in each), each checked on the stored party,
address, parcel and debt rows: is the debtor's name (or company name) the owner's, and is the
address, ZIP or county the rule names the same?

**29 of 30 hold up.** The 8 Alaska ones came from the two lists later found to be duplicates: they
hold up on the records, but repeat leads AK already had through the other lists. Of the 22 from Kansas
and New Mexico, 21 hold up. The one that does not: a New Mexico `person_at_org_owner_mailing` lead where
the debtor's address has no unit and the company's mailing address names a unit in the same
building (a large building, so not the same mailbox). Six more looked different at first and hold
up on reading: "HIGHWAY" for "HWY", "NORTH ... SUITE" for "N ... STE", a joint owner record naming
the debtor as one of two people, and a debtor name with a trailing doing-business-as part.

Holding up means the records show what the rule says, nothing more. Review matches (org_name_county,
person_at_org_owner_mailing, person_name_zip) stay leads; a name match alone is never proof.
