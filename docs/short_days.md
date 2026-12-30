# Days a county site cut short

Read 2026-12-28 by `python -m equity.quality.completeness`, which changes nothing in storage. 695 sources built by date, 846,900 days or periods; 175 sources have a short one. Every day is in the CSV beside this page.

- **Warned**: the loader itself noted that the site held more, or that the answer was as long as the site allows. This read did not yet look for four such notes, so their days are not listed: `day_types_unread` (Acclaim, as Pickens SC), `unparsed_result_rows` (Union NJ), `unparsed_rows` and `record_count_mismatch` (Fayette KY).
- **Pinned**: days that stop at one round number, or pile up just under it with next to none beyond. Not every such day is short.
- **Empty**: a working day with nothing, among days that hold several. A closed office looks the same.
- **Known missing**: rows the site counted and the loader did not read. Some sites count a row per name, so a document can be several. Blank where the site gives no count, which does not mean none.

| Source | Warned | Pinned | Empty | Known missing | Days read | What the loader said |
|---|---:|---:|---:|---:|---:|---|
| `fl.osceola.recorder_index` | 124 |  | 12 | 93,067 | 1,464 | the answer was as long as the site allows (124) |
| `ut.tooele.recorder_index` | 1 |  | 4 | 10,500 | 1,327 | fewer rows read than the site counted (1) |
| `ny.erie.clerk_index` | 23 |  | 19 | 5,317 | 3,433 | the answer was as long as the site allows (23) |
| `ny.westchester.clerk_index` | 19 |  | 26 | 1,535 | 3,644 | the answer was as long as the site allows (19); fewer rows read than the site counted (19) |
| `oh.sandusky.judgment_liens` | 10 |  | 34 | 1,451 | 3,663 | the answer was as long as the site allows (10) |
| `nj.hudson.recorder_index` | 485 |  | 265 | 1,401 | 29,197 | fewer rows read than the site counted (485) |
| `co.grand.recorder_index` | 691 |  | 3 | 1,155 | 3,654 | fewer rows read than the site counted (691) |
| `fl.santa_rosa.recorder_index` | 728 |  | 83 | 936 | 21,010 | fewer rows read than the site counted (728) |
| `fl.duval.recorder_index` | 553 |  | 63 | 666 | 16,382 | fewer rows read than the site counted (553) |
| `ca.nevada.recorder_index` | 170 |  | 27 | 254 | 14,587 | fewer rows read than the site counted (170) |
| `oh.butler_area2.county_civil_judgments` | 2 |  | 19 | 59 | 3,664 | the answer was as long as the site allows (2) |
| `wa.douglas.recorder_index` | 30 |  | 29 | 42 | 19,821 | fewer rows read than the site counted (30) |
| `sc.pickens.recorder_index` | 37 |  | 11 | 38 | 3,651 | fewer rows read than the site counted (37) |
| `pa.dauphin.recorder_index` | 13 |  | 3 | 13 | 3,654 | fewer rows read than the site counted (13) |
| `sc.horry.recorder_index` | 8 |  | 62 | 11 | 20,188 | fewer rows read than the site counted (8) |
| `nc.yancey.recorder_index` | 1 |  | 27 | 7 | 3,650 | fewer rows read than the site counted (1) |
| `ny.westchester.civil_judgments` | 1 |  | 32 | 3 | 3,644 | the answer was as long as the site allows (1) |
| `wa.chelan.recorder_index` | 1 |  | 312 | 1 | 53,555 | fewer rows read than the site counted (1) |
| `or.klamath.recorder_index` |  | 855 | 2 |  | 3,650 | 855 days lie at or just under 50 |
| `or.lincoln.recorder_index` |  | 731 | 1 |  | 3,650 | 731 days lie at or just under 50 |
| `or.umatilla.recorder_index` |  | 519 | 2 |  | 3,650 | 519 days lie at or just under 50 |
| `or.tillamook.recorder_index` |  | 254 | 14 |  | 3,650 | 254 days lie at or just under 50 |
| `or.malheur.recorder_index` |  | 42 | 2 |  | 3,650 | 42 days lie at or just under 50 |
| `ca.orange.recorder_index` | 11 |  | 11 |  | 2,745 | the answer was as long as the site allows (11) |
| `fl.gilchrist.property_sales` | 11 |  |  |  | 11 | fewer rows read than the site counted (11) |
| `fl.wakulla.property_sales` | 11 |  |  |  | 11 | fewer rows read than the site counted (11) |
| `fl.suwannee.property_sales` | 10 |  |  |  | 11 | fewer rows read than the site counted (10) |
| `ms.madison.recorder_index` |  | 8 | 31 |  | 3,652 | 8 days stop at 2,000 |
| `mt.missoula.recorder_index` | 7 | 7 | 12 |  | 3,650 | the answer was as long as the site allows (7); 7 days stop at 500 |
| `nj.burlington.recorder_index` | 6 |  |  |  | 120 | the answer was as long as the site allows (6) |
| `nv.eureka.property_sales` | 6 |  |  |  | 11 | fewer rows read than the site counted (6) |
| `oh.hamilton.recorder_index` |  | 3 | 94 |  | 32,545 | 3 days stop at 1,500 |
| `ca.modoc.recorder_index` | 1 |  | 38 |  | 2,738 | the site refused the search as too large (1) |
| `nc.avery.recorder_index` | 1 |  | 15 |  | 3,650 | the answer was as long as the site allows (1) |
| `ms.lowndes.recorder_index` | 1 |  | 11 |  | 3,650 | the answer was as long as the site allows (1) |
| `nv.clark.justice_civil_judgments` |  |  | 324 |  | 3,170 |  |
| `oh.warren.judgment_liens` |  |  | 233 |  | 3,664 |  |
| `oh.wayne.judgment_liens` |  |  | 233 |  | 3,664 |  |
| `co.ouray.recorder_index` |  |  | 186 |  | 1,390 |  |
| `co.costilla.recorder_index` |  |  | 185 |  | 1,276 |  |
| `oh.washington.judgment_liens` |  |  | 184 |  | 3,662 |  |
| `co.eagle.recorder_index` |  |  | 129 |  | 20,980 |  |
| `pa.indiana.civil_judgments` |  |  | 123 |  | 3,662 |  |
| `pa.lycoming.civil_judgments` |  |  | 118 |  | 3,662 |  |
| `tx.donley.recorder_index` |  |  | 114 |  | 19,238 |  |
| `nv.esmeralda.recorder_index` |  |  | 111 |  | 3,650 |  |
| `oh.columbiana.municipal_civil_judgments` |  |  | 92 |  | 3,665 |  |
| `pa.butler.civil_judgments` |  |  | 88 |  | 3,663 |  |
| `pa.lebanon.civil_judgments` |  |  | 86 |  | 3,662 |  |
| `oh.allen.judgment_liens` |  |  | 68 |  | 3,662 |  |
| `tx.falls.recorder_index` |  |  | 64 |  | 3,653 |  |
| `pa.lackawanna.civil_judgments` |  |  | 59 |  | 3,658 |  |
| `mt.glacier.recorder_index` |  |  | 56 |  | 3,652 |  |
| `nm.rio_arriba.recorder_index` |  |  | 53 |  | 3,651 |  |
| `tx.somervell.recorder_index` |  |  | 53 |  | 4,739 |  |
| `ky.fayette.recorder_index` |  |  | 51 |  | 3,655 |  |
| `oh.portsmouth.municipal_civil_judgments` |  |  | 50 |  | 3,664 |  |
| `nm.grant.recorder_index` |  |  | 48 |  | 3,650 |  |
| `co.san_miguel.recorder_index` |  |  | 41 |  | 969 |  |
| `nc.robeson.recorder_index` |  |  | 40 |  | 3,651 |  |
| `fl.okeechobee.recorder_index` |  |  | 38 |  | 3,646 |  |
| `pa.chester.recorder_index` |  |  | 37 |  | 3,645 |  |
| `pa.lancaster.civil_judgments` |  |  | 34 |  | 3,656 |  |
| `pa.york.civil_judgments` |  |  | 34 |  | 2,717 |  |
| `tx.camp.recorder_index` |  |  | 33 |  | 3,651 |  |
| `fl.walton.recorder_index` |  |  | 32 |  | 3,651 |  |
| `tx.delta.recorder_index` |  |  | 32 |  | 591 |  |
| `or.harney.recorder_index` |  |  | 30 |  | 3,650 |  |
| `de.newcastle.recorder_index` |  |  | 28 |  | 3,651 |  |
| `oh.wayne.municipal_civil_judgments` |  |  | 28 |  | 3,664 |  |
| `ms.copiah.recorder_index` |  |  | 27 |  | 3,652 |  |
| `ok.canadian.recorder_index` |  |  | 27 |  | 3,651 |  |
| `ky.henderson.recorder_index` |  |  | 26 |  | 3,651 |  |
| `ri.cumberland.recorder_index` |  |  | 26 |  | 3,644 |  |
| `oh.columbiana.judgment_liens` |  |  | 25 |  | 3,664 |  |
| `oh.perrysburg.municipal_civil_judgments` |  |  | 25 |  | 3,664 |  |
| `tn.shelby.recorder_index` |  |  | 24 |  | 3,650 |  |
| `tx.hardeman.recorder_index` |  |  | 24 |  | 3,652 |  |
| `tx.tom_green.recorder_index` |  |  | 24 |  | 3,651 |  |
| `fl.indian_river.recorder_index` |  |  | 23 |  | 3,643 |  |
| `nh.merrimack.recorder_index` |  |  | 23 |  | 3,647 |  |
| `tx.comanche.recorder_index` |  |  | 23 |  | 3,651 |  |
| `tx.fayette.recorder_index` |  |  | 23 |  | 3,651 |  |
| `fl.citrus.recorder_index` |  |  | 22 |  | 3,652 |  |
| `fl.highlands.recorder_index` |  |  | 22 |  | 3,653 |  |
| `nc.orange.recorder_index` |  |  | 22 |  | 3,651 |  |
| `tx.dallam.recorder_index` |  |  | 22 |  | 1,365 |  |
| `de.sussex.recorder_index` |  |  | 21 |  | 3,643 |  |
| `nc.columbus.recorder_index` |  |  | 21 |  | 3,651 |  |
| `ms.desoto.recorder_index` |  |  | 20 |  | 3,650 |  |
| `nc.surry.recorder_index` |  |  | 20 |  | 3,650 |  |
| `nc.transylvania.recorder_index` |  |  | 20 |  | 3,650 |  |
| `sc.greenwood.recorder_index` |  |  | 20 |  | 3,650 |  |
| `tx.carson.recorder_index` |  |  | 20 |  | 1,484 |  |
| `nj.salem.recorder_index` |  |  | 19 |  | 3,659 |  |
| `fl.wakulla.recorder_index` |  |  | 18 |  | 3,643 |  |
| `pa.cumberland.civil_judgments` |  |  | 18 |  | 3,662 |  |
| `tx.coryell.recorder_index` |  |  | 16 |  | 3,649 |  |
| `ut.kane.recorder_index` |  |  | 16 |  | 3,651 |  |
| `ut.sevier.recorder_index` |  |  | 16 |  | 3,649 |  |
| `nc.mcdowell.recorder_index` |  |  | 15 |  | 3,651 |  |
| `pa.greene.civil_judgments` |  |  | 15 |  | 3,662 |  |
| `fl.brevard.recorder_index` |  |  | 14 |  | 3,653 |  |
| `nv.churchill.recorder_index` |  |  | 14 |  | 3,647 |  |
| `pa.bradford.civil_judgments` |  |  | 14 |  | 3,662 |  |
| `tx.wise.civil_judgments` |  |  | 14 |  | 3,515 |  |
| `co.rio_grande.recorder_index` |  |  | 13 |  | 1,219 |  |
| `ms.marion.recorder_index` |  |  | 13 |  | 3,652 |  |
| `nc.forsyth.recorder_index` |  |  | 13 |  | 3,650 |  |
| `oh.hancock.judgment_liens` |  |  | 13 |  | 3,662 |  |
| `ca.siskiyou.recorder_index` |  |  | 12 |  | 3,654 |  |
| `id.washington.recorder_index` |  |  | 12 |  | 3,650 |  |
| `pa.centre.civil_judgments` |  |  | 12 |  | 3,662 |  |
| `nv.elko.recorder_index` |  |  | 11 |  | 3,650 |  |
| `nv.lyon.recorder_index` |  |  | 11 |  | 3,652 |  |
| `pa.butler.recorder_index` |  |  | 11 |  | 3,651 |  |
| `pa.dauphin.civil_judgments` |  |  | 11 |  | 3,656 |  |
| `ut.box_elder.recorder_index` |  |  | 11 |  | 2,896 |  |
| `oh.lucas.recorder_index` |  |  | 10 |  | 3,651 |  |
| `nm.hidalgo.recorder_index` |  |  | 9 |  | 3,651 |  |
| `oh.rocky_river.municipal_civil_judgments` |  |  | 9 |  | 3,664 |  |
| `ut.washington.recorder_index` |  |  | 9 |  | 3,651 |  |
| `ca.trinity.recorder_index` |  |  | 8 |  | 851 |  |
| `wa.pend_oreille.recorder_index` |  |  | 8 |  | 3,657 |  |
| `co.garfield.recorder_index` |  |  | 7 |  | 3,651 |  |
| `oh.crawford.judgment_liens` |  |  | 7 |  | 3,662 |  |
| `oh.trumbull.recorder_index` |  |  | 7 |  | 3,651 |  |
| `pa.beaver.recorder_index` |  |  | 7 |  | 1,087 |  |
| `ca.mendocino.recorder_index` |  |  | 6 |  | 2,110 |  |
| `fl.okaloosa.recorder_index` |  |  | 6 |  | 1,073 |  |
| `oh.hillsboro.municipal_civil_judgments` |  |  | 6 |  | 3,664 |  |
| `tx.lampasas.recorder_index` |  |  | 6 |  | 3,651 |  |
| `oh.warren.county_civil_judgments` |  |  | 5 |  | 3,664 |  |
| `or.wasco.recorder_index` |  |  | 5 |  | 3,650 |  |
| `tx.wood.recorder_index` |  |  | 5 |  | 1,403 |  |
| `ca.del_norte.recorder_index` |  |  | 4 |  | 667 |  |
| `nc.johnston.recorder_index` |  |  | 4 |  | 1,014 |  |
| `oh.auglaize.municipal_civil_judgments` |  |  | 4 |  | 3,664 |  |
| `oh.union.recorder_index` |  |  | 4 |  | 3,652 |  |
| `tx.montgomery.district_civil_judgments` |  |  | 4 |  | 3,515 |  |
| `ut.utah.recorder_index` |  |  | 4 |  | 1,586 |  |
| `ca.calaveras.recorder_index` |  |  | 3 |  | 3,651 |  |
| `ny.orleans.recorder_index` |  |  | 3 |  | 535 |  |
| `oh.meigs.judgment_liens` |  |  | 3 |  | 3,662 |  |
| `or.benton.recorder_index` |  |  | 3 |  | 3,651 |  |
| `or.clatsop.recorder_index` |  |  | 3 |  | 3,371 |  |
| `tx.aransas.recorder_index` |  |  | 3 |  | 680 |  |
| `tx.burnet.recorder_index` |  |  | 3 |  | 311 |  |
| `tx.calhoun.recorder_index` |  |  | 3 |  | 1,022 |  |
| `ca.san_mateo.recorder_index` |  |  | 2 |  | 3,650 |  |
| `ga.muscogee.recorder_index` |  |  | 2 |  | 3,651 |  |
| `id.payette.recorder_index` |  |  | 2 |  | 1,681 |  |
| `mt.lewis_and_clark.recorder_index` |  |  | 2 |  | 2,157 |  |
| `oh.coshocton.municipal_civil_judgments` |  |  | 2 |  | 3,664 |  |
| `oh.delaware.recorder_index` |  |  | 2 |  | 3,652 |  |
| `ok.oklahoma.recorder_index` |  |  | 2 |  | 241 |  |
| `pa.lackawanna.recorder_index` |  |  | 2 |  | 180 |  |
| `tx.lubbock.recorder_index` |  |  | 2 |  | 3,651 |  |
| `ca.lake.recorder_index` |  |  | 1 |  | 246 |  |
| `co.broomfield.recorder_index` |  |  | 1 |  | 906 |  |
| `ia.hamilton.recorder_index` |  |  | 1 |  | 1,087 |  |
| `ks.reno.recorder_index` |  |  | 1 |  | 849 |  |
| `mt.lincoln.recorder_index` |  |  | 1 |  | 992 |  |
| `ny.westchester.notices_of_pendency` |  |  | 1 |  | 521 |  |
| `oh.auglaize.judgment_liens` |  |  | 1 |  | 3,662 |  |
| `oh.gallipolis.municipal_civil_judgments` |  |  | 1 |  | 3,664 |  |
| `oh.south_euclid.municipal_civil_judgments` |  |  | 1 |  | 3,664 |  |
| `or.yamhill.recorder_index` |  |  | 1 |  | 3,650 |  |
| `tx.wichita.recorder_index` |  |  | 1 |  | 1,136 |  |
| `ut.iron.recorder_index` |  |  | 1 |  | 373 |  |
| `ut.summit.recorder_index` |  |  | 1 |  | 577 |  |
| `wa.clallam.recorder_index` |  |  | 1 |  | 1,905 |  |
| `wa.cowlitz.recorder_index` |  |  | 1 |  | 3,652 |  |
| `wa.grant.recorder_index` |  |  | 1 |  | 488 |  |
| `wa.pacific.recorder_index` |  |  | 1 |  | 723 |  |

## Warnings read in part

Their warning files are large, so the fullest days and an even spread of the rest were read.

- `co.rio_grande.recorder_index`: 689 of 707
- `oh.hamilton.recorder_index`: 398 of 21,475
- `sc.horry.recorder_index`: 397 of 11,796
