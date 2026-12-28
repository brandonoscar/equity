# The 200 most common unread document names (for review)

Document names that **no config reads as a type** -- they sit in `OTHER`, so a search by type
never sees them. Ranked by how many counties file each name under OTHER (cross-county
prevalence, countable from config with no download); document-level counts need a lake sample
and are not here. "Proposed" is only what the name's words suggest, for a human to confirm --
the audit never guesses a subtype, and **no label is changed**. Generated 2026-12-28 by
`uv run python -m quality.hidden_types --names 200`.

Of these 200: 183 unclear (left in OTHER for review), 8 deed-like, 6 lien, 3 release.
Short all-caps tokens (e.g. `UFN`, `UCC`) are the county's code, not a prose name; treat with care.

| # | name | counties | codes | says | proposed | example counties |
|---|---|---|---|---|---|---|
| 1 | PLAT | 159 | 160 | unclear | review / leave OTHER | az.gila.recorder_index, az.yuma.recorder_index, co.montrose.recorder_index |
| 2 | AGREEMENT | 150 | 152 | unclear | review / leave OTHER | de.newcastle.recorder_index, fl.gadsden.recorder_index, ga.dougherty.recorder_index |
| 3 | NOTICE | 137 | 139 | unclear | review / leave OTHER | al.dekalb.recorder_index, az.yuma.recorder_index, co.ouray.recorder_index |
| 4 | ORDINANCE | 125 | 125 | unclear | review / leave OTHER | fl.gadsden.recorder_index, mt.missoula.recorder_index, nc.johnston.recorder_index |
| 5 | BILL OF SALE | 120 | 121 | unclear | review / leave OTHER | fl.gadsden.recorder_index, mt.lewis_and_clark.recorder_index, mt.missoula.recorder_index |
| 6 | RESOLUTION | 116 | 117 | unclear | review / leave OTHER | fl.gadsden.recorder_index, mi.muskegon.recorder_index, mt.lincoln.recorder_index |
| 7 | CONTRACT | 98 | 99 | unclear | review / leave OTHER | az.yuma.recorder_index, co.costilla.recorder_index, co.ouray.recorder_index |
| 8 | WAIVER | 92 | 92 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.copiah.recorder_index, ms.lowndes.recorder_index |
| 9 | CERTIFICATE | 89 | 89 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.copiah.recorder_index, mt.lewis_and_clark.recorder_index |
| 10 | DECLARATION | 88 | 88 | unclear | review / leave OTHER | de.newcastle.recorder_index, ms.lowndes.recorder_index, nc.forsyth.recorder_index |
| 11 | AMENDMENT | 85 | 87 | unclear | review / leave OTHER | al.dekalb.recorder_index, de.newcastle.recorder_index, ms.lowndes.recorder_index |
| 12 | SURVEY | 83 | 85 | unclear | review / leave OTHER | co.costilla.recorder_index, co.ouray.recorder_index, id.washington.recorder_index |
| 13 | TERMINATION | 83 | 85 | unclear | review / leave OTHER | nc.forsyth.recorder_index, nc.surry.recorder_index, ne.antelope.recorder_index |
| 14 | DISCLAIMER | 83 | 83 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.copiah.recorder_index, ms.lowndes.recorder_index |
| 15 | BOND | 77 | 77 | unclear | review / leave OTHER | al.dekalb.recorder_index, al.shelby.recorder_index, az.yuma.recorder_index |
| 16 | CEMETERY DEED | 73 | 73 | deed | DEED or MORTGAGE (from the name) | ms.copiah.recorder_index, nc.surry.recorder_index, ne.banner.recorder_index |
| 17 | LIEN | 72 | 72 | lien | a lien type (subtype from the name) | al.shelby.recorder_index, az.gila.recorder_index, ca.del_norte.recorder_index |
| 18 | WILL | 72 | 72 | unclear | review / leave OTHER | az.gila.recorder_index, az.yuma.recorder_index, co.costilla.recorder_index |
| 19 | SECURITY AGREEMENT | 69 | 69 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.copiah.recorder_index, ms.lowndes.recorder_index |
| 20 | MINERAL DEED | 66 | 66 | deed | DEED or MORTGAGE (from the name) | fl.gadsden.recorder_index, ky.henderson.recorder_index, mi.muskegon.recorder_index |
| 21 | UCC | 64 | 67 | unclear | review / leave OTHER | al.dekalb.recorder_index, az.gila.recorder_index, co.ouray.recorder_index |
| 22 | UFN | 63 | 63 | unclear | review / leave OTHER | al.shelby.recorder_index, az.gila.recorder_index, az.yuma.recorder_index |
| 23 | OPTION | 62 | 62 | unclear | review / leave OTHER | co.costilla.recorder_index, ga.dougherty.recorder_index, ga.newton.recorder_index |
| 24 | SEVERANCE AGREEMENT | 61 | 61 | unclear | review / leave OTHER | ne.adams.recorder_index, ne.antelope.recorder_index, ne.banner.recorder_index |
| 25 | CONSENT | 60 | 60 | unclear | review / leave OTHER | ca.del_norte.recorder_index, co.costilla.recorder_index, mt.lewis_and_clark.recorder_index |
| 26 | INDENTURE | 60 | 60 | unclear | review / leave OTHER | nc.forsyth.recorder_index, nc.surry.recorder_index, ne.antelope.recorder_index |
| 27 | MEMO | 60 | 60 | unclear | review / leave OTHER | az.yuma.recorder_index, ca.del_norte.recorder_index, co.montrose.recorder_index |
| 28 | MISCELLANEOUS | 59 | 62 | unclear | review / leave OTHER | al.dekalb.recorder_index, ga.dougherty.recorder_index, ga.newton.recorder_index |
| 29 | ADDENDUM | 54 | 57 | unclear | review / leave OTHER | ne.banner.recorder_index, ne.box_butte.recorder_index, ne.burt.recorder_index |
| 30 | MEMORANDUM | 53 | 53 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, nc.forsyth.recorder_index, nc.johnston.recorder_index |
| 31 | PATENT | 53 | 53 | unclear | review / leave OTHER | co.costilla.recorder_index, co.ouray.recorder_index, ms.copiah.recorder_index |
| 32 | PROMISSORY NOTE | 52 | 52 | unclear | review / leave OTHER | fl.gadsden.recorder_index, mt.lewis_and_clark.recorder_index, mt.missoula.recorder_index |
| 33 | PERMIT | 51 | 51 | unclear | review / leave OTHER | co.costilla.recorder_index, co.ouray.recorder_index, ms.copiah.recorder_index |
| 34 | NOTICE OF CONTRACT | 50 | 50 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boone.recorder_index |
| 35 | MISC | 48 | 48 | unclear | review / leave OTHER | az.gila.recorder_index, az.yuma.recorder_index, ca.calaveras.recorder_index |
| 36 | RENUNCIATION | 48 | 48 | unclear | review / leave OTHER | nc.surry.recorder_index, ne.antelope.recorder_index, ne.boone.recorder_index |
| 37 | TRUST | 48 | 48 | unclear | review / leave OTHER | al.dekalb.recorder_index, al.shelby.recorder_index, co.montrose.recorder_index |
| 38 | DISCHARGE | 47 | 55 | unclear | review / leave OTHER | al.dekalb.recorder_index, nc.surry.recorder_index, ne.boone.recorder_index |
| 39 | RIGHT OF FIRST REFUSAL | 47 | 47 | unclear | review / leave OTHER | ms.lowndes.recorder_index, nc.forsyth.recorder_index, ne.antelope.recorder_index |
| 40 | CERTIFICATE OF MERGER | 45 | 47 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 41 | NOTE | 45 | 45 | unclear | review / leave OTHER | al.shelby.recorder_index, co.costilla.recorder_index, co.montrose.recorder_index |
| 42 | REVOCATION OF DEATH TRANSFER | 45 | 45 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boone.recorder_index, ne.boyd.recorder_index |
| 43 | REPLAT | 44 | 44 | unclear | review / leave OTHER | co.costilla.recorder_index, ne.antelope.recorder_index, ne.banner.recorder_index |
| 44 | REVOCATION | 42 | 42 | unclear | review / leave OTHER | al.dekalb.recorder_index, ca.calaveras.recorder_index, mt.lincoln.recorder_index |
| 45 | MERGER | 41 | 41 | unclear | review / leave OTHER | de.newcastle.recorder_index, fl.gadsden.recorder_index, ms.lowndes.recorder_index |
| 46 | OPTION TO PURCHASE | 41 | 41 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boone.recorder_index |
| 47 | REQUEST | 41 | 41 | unclear | review / leave OTHER | co.rio_grande.recorder_index, ky.henderson.recorder_index, mt.lewis_and_clark.recorder_index |
| 48 | ACKNOWLEDGEMENT | 40 | 40 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, nc.surry.recorder_index, ne.adams.recorder_index |
| 49 | BANKRUPTCY | 40 | 40 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.lowndes.recorder_index, mt.lewis_and_clark.recorder_index |
| 50 | UCC TERMINATION | 40 | 40 | release | RELEASE | ne.adams.recorder_index, ne.boyd.recorder_index, ne.cedar.recorder_index |
| 51 | EASEMENTS | 39 | 39 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 52 | FINANCING STATEMENT | 39 | 39 | unclear | review / leave OTHER | ms.copiah.recorder_index, ne.banner.recorder_index, ne.boone.recorder_index |
| 53 | NOTICE OF COMMENCE | 39 | 39 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.burt.recorder_index, ne.butler.recorder_index |
| 54 | OATH | 39 | 39 | unclear | review / leave OTHER | al.shelby.recorder_index, az.gila.recorder_index, az.yuma.recorder_index |
| 55 | ASSUMPTION AGREEMENT | 38 | 39 | unclear | review / leave OTHER | ms.lowndes.recorder_index, mt.missoula.recorder_index, ne.boone.recorder_index |
| 56 | TRUST AGREEMENT | 38 | 38 | unclear | review / leave OTHER | ms.copiah.recorder_index, ms.lowndes.recorder_index, ne.boone.recorder_index |
| 57 | DEDICATION | 37 | 37 | unclear | review / leave OTHER | az.gila.recorder_index, nc.forsyth.recorder_index, nc.surry.recorder_index |
| 58 | RATIFICATION | 37 | 37 | unclear | review / leave OTHER | ms.copiah.recorder_index, ne.adams.recorder_index, ne.banner.recorder_index |
| 59 | AFFIDAVITS | 36 | 36 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index |
| 60 | CERTIFICATION OF TRUST | 35 | 38 | unclear | review / leave OTHER | nc.forsyth.recorder_index, ne.boone.recorder_index, ne.boyd.recorder_index |
| 61 | APPLICATION | 35 | 35 | unclear | review / leave OTHER | ne.box_butte.recorder_index, ne.brown.recorder_index, ne.chase.recorder_index |
| 62 | DISCHARGE SEVERANCE AGR | 35 | 35 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 63 | MAP | 35 | 35 | unclear | review / leave OTHER | az.yuma.recorder_index, ca.del_norte.recorder_index, ca.inyo.recorder_index |
| 64 | RESIGNATION OF TRUSTEE | 35 | 35 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.butler.recorder_index, ne.dawes.recorder_index |
| 65 | VACATION | 35 | 35 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.cass.recorder_index |
| 66 | CANCELLATION | 34 | 35 | unclear | review / leave OTHER | al.dekalb.recorder_index, ms.copiah.recorder_index, ms.lowndes.recorder_index |
| 67 | NOT | 34 | 34 | unclear | review / leave OTHER | al.shelby.recorder_index, az.gila.recorder_index, ca.trinity.recorder_index |
| 68 | NOTICE OF FORCLOSURE | 34 | 34 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index |
| 69 | REQUEST FOR DEED OF RECONVEYAN | 34 | 34 | deed | DEED or MORTGAGE (from the name) | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index |
| 70 | UCC-FINANCE STMNT | 33 | 33 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 71 | STATEMENT | 32 | 32 | unclear | review / leave OTHER | nc.surry.recorder_index, ne.brown.recorder_index, ne.butler.recorder_index |
| 72 | ASSIGNMENT OF LEASE | 31 | 31 | unclear | review / leave OTHER | ne.brown.recorder_index, ne.butler.recorder_index, ne.chase.recorder_index |
| 73 | CANCELLATION NOTICE OF DEFAUL | 31 | 31 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index |
| 74 | REQUEST FOR NOTICE | 31 | 31 | unclear | review / leave OTHER | nc.forsyth.recorder_index, ne.adams.recorder_index, ne.antelope.recorder_index |
| 75 | TERMINATION OF LEASE | 31 | 31 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.dakota.recorder_index |
| 76 | AMENDMENT FINANCING STATEMENT | 30 | 30 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.brown.recorder_index, ne.cedar.recorder_index |
| 77 | CERT | 30 | 30 | unclear | review / leave OTHER | al.shelby.recorder_index, ca.calaveras.recorder_index, ca.del_norte.recorder_index |
| 78 | NOTICE OF SUIT | 30 | 30 | unclear | review / leave OTHER | ne.box_butte.recorder_index, ne.burt.recorder_index, ne.butler.recorder_index |
| 79 | RETURN OF APPRAISERS | 29 | 32 | unclear | review / leave OTHER | ne.adams.recorder_index, ne.antelope.recorder_index, ne.boone.recorder_index |
| 80 | ADMIN SUBDIVISION | 29 | 29 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 81 | SUB APPROVAL | 29 | 29 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 82 | ARTICLES OF INCORPORATION | 28 | 28 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.clay.recorder_index, ne.hitchcock.recorder_index |
| 83 | CERTIFIED COPIES | 28 | 28 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.banner.recorder_index, ne.boyd.recorder_index |
| 84 | LICENSE | 28 | 28 | unclear | review / leave OTHER | al.dekalb.recorder_index, co.costilla.recorder_index, ne.cass.recorder_index |
| 85 | MASTER DEED OF TRUST | 28 | 28 | deed | DEED or MORTGAGE (from the name) | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 86 | MINUTES | 28 | 28 | unclear | review / leave OTHER | co.costilla.recorder_index, mt.lewis_and_clark.recorder_index, ne.boone.recorder_index |
| 87 | RIDER | 28 | 28 | unclear | review / leave OTHER | al.shelby.recorder_index, co.costilla.recorder_index, co.montrose.recorder_index |
| 88 | APPOINTMENT | 27 | 29 | unclear | review / leave OTHER | de.newcastle.recorder_index, nc.surry.recorder_index, ne.cuming.recorder_index |
| 89 | CERTIFICATE OF TRUST | 27 | 29 | unclear | review / leave OTHER | ms.copiah.recorder_index, ms.lowndes.recorder_index, nc.forsyth.recorder_index |
| 90 | RELEASE OF EASEMENT | 27 | 28 | unclear | review / leave OTHER | ms.lowndes.recorder_index, mt.lewis_and_clark.recorder_index, ne.boone.recorder_index |
| 91 | BYLAWS | 27 | 27 | unclear | review / leave OTHER | ca.san_benito.recorder_index, mt.missoula.recorder_index, ne.brown.recorder_index |
| 92 | RESIGNATION | 27 | 27 | unclear | review / leave OTHER | ca.mendocino.recorder_index, nc.johnston.recorder_index, nc.surry.recorder_index |
| 93 | SETTLEMENT | 27 | 27 | unclear | review / leave OTHER | ne.saunders.recorder_index, tx.rockwall.recorder_index, wv.boone.recorder_index |
| 94 | CERTIFICATE/PROCEED | 26 | 26 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.burt.recorder_index |
| 95 | CONVEYANCE | 26 | 26 | deed | DEED or MORTGAGE (from the name) | nc.surry.recorder_index, ne.antelope.recorder_index, ne.banner.recorder_index |
| 96 | PETITION | 26 | 26 | unclear | review / leave OTHER | co.ouray.recorder_index, ne.cass.recorder_index, ne.frontier.recorder_index |
| 97 | PROOF OF PUBLICATION | 26 | 26 | unclear | review / leave OTHER | mt.missoula.recorder_index, ne.boone.recorder_index, ne.burt.recorder_index |
| 98 | RELINQUISHMENT | 26 | 26 | unclear | review / leave OTHER | nc.surry.recorder_index, ne.boone.recorder_index, ne.box_butte.recorder_index |
| 99 | TERM | 26 | 26 | unclear | review / leave OTHER | al.dekalb.recorder_index, az.gila.recorder_index, ca.del_norte.recorder_index |
| 100 | ASSUMPTION | 25 | 25 | unclear | review / leave OTHER | nc.forsyth.recorder_index, ne.greeley.recorder_index, oh.adams.recorder_index |
| 101 | CON | 25 | 25 | unclear | review / leave OTHER | az.gila.recorder_index, ca.del_norte.recorder_index, co.montrose.recorder_index |
| 102 | SMALL ESTATE INTESTATE | 25 | 25 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.cabell.recorder_index, wv.doddridge.recorder_index |
| 103 | SMALL ESTATE RESCISSION | 25 | 25 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.cabell.recorder_index, wv.fayette.recorder_index |
| 104 | SMALL ESTATE TESTATE | 25 | 25 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.cabell.recorder_index, wv.doddridge.recorder_index |
| 105 | UCC CONTINUATION | 25 | 25 | unclear | review / leave OTHER | ne.dakota.recorder_index, ne.dawson.recorder_index, ne.hall.recorder_index |
| 106 | WAIVER OF HOMESTEAD | 25 | 25 | unclear | review / leave OTHER | ne.banner.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index |
| 107 | ARTICLES OF MERGER | 24 | 24 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.cass.recorder_index |
| 108 | ASSUMED NAME | 24 | 24 | unclear | review / leave OTHER | nc.forsyth.recorder_index, nc.johnston.recorder_index, nc.surry.recorder_index |
| 109 | DECLARATION OF TRUST | 24 | 24 | unclear | review / leave OTHER | ne.antelope.recorder_index, ne.boyd.recorder_index, ne.butler.recorder_index |
| 110 | REV | 24 | 24 | unclear | review / leave OTHER | az.gila.recorder_index, co.montrose.recorder_index, co.san_miguel.recorder_index |
| 111 | ADDENDUM,TRUST DEED | 23 | 23 | deed | DEED or MORTGAGE (from the name) | ne.boyd.recorder_index, ne.brown.recorder_index, ne.chase.recorder_index |
| 112 | DECL | 23 | 23 | unclear | review / leave OTHER | az.gila.recorder_index, ca.san_benito.recorder_index, mn.mille_lacs.recorder_index |
| 113 | LETTER | 23 | 23 | unclear | review / leave OTHER | al.dekalb.recorder_index, co.ouray.recorder_index, nc.surry.recorder_index |
| 114 | RES | 23 | 23 | unclear | review / leave OTHER | al.shelby.recorder_index, ca.calaveras.recorder_index, co.costilla.recorder_index |
| 115 | VOID | 23 | 23 | unclear | review / leave OTHER | co.montrose.recorder_index, ne.cass.recorder_index, ne.hall.recorder_index |
| 116 | APPOINTMENT AFFIDAVIT | 22 | 22 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.doddridge.recorder_index, wv.fayette.recorder_index |
| 117 | CERTIFICATION | 22 | 22 | unclear | review / leave OTHER | ga.dougherty.recorder_index, ga.newton.recorder_index, mi.muskegon.recorder_index |
| 118 | NOTICE OF COMMENCEMENT | 22 | 22 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ne.banner.recorder_index, ne.boone.recorder_index |
| 119 | OPT | 22 | 22 | unclear | review / leave OTHER | az.yuma.recorder_index, ca.calaveras.recorder_index, ca.trinity.recorder_index |
| 120 | PAT | 22 | 22 | unclear | review / leave OTHER | al.shelby.recorder_index, az.yuma.recorder_index, ca.calaveras.recorder_index |
| 121 | STIPULATION | 22 | 22 | unclear | review / leave OTHER | mi.muskegon.recorder_index, ne.box_butte.recorder_index, ne.boyd.recorder_index |
| 122 | AG | 21 | 21 | unclear | review / leave OTHER | az.gila.recorder_index, ca.calaveras.recorder_index, ca.humboldt.recorder_index |
| 123 | APPRAISEMENT | 21 | 21 | unclear | review / leave OTHER | wv.boone.recorder_index, wv.brooke.recorder_index, wv.cabell.recorder_index |
| 124 | DEC | 21 | 21 | unclear | review / leave OTHER | ca.calaveras.recorder_index, co.costilla.recorder_index, co.ouray.recorder_index |
| 125 | FS | 21 | 21 | unclear | review / leave OTHER | az.yuma.recorder_index, co.costilla.recorder_index, co.rio_grande.recorder_index |
| 126 | OATH OF OFFICE | 21 | 21 | unclear | review / leave OTHER | mt.missoula.recorder_index, nm.hidalgo.recorder_index, nm.otero.recorder_index |
| 127 | ORD | 21 | 21 | unclear | review / leave OTHER | az.gila.recorder_index, co.rio_grande.recorder_index, ks.reno.recorder_index |
| 128 | RELEASE OF LEASE | 21 | 21 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ms.lowndes.recorder_index, ne.cass.recorder_index |
| 129 | TAX LIEN | 21 | 21 | lien | a lien type (subtype from the name) | ne.nuckolls.recorder_index, or.malheur.recorder_index, tx.hardeman.recorder_index |
| 130 | UCC AMENDMENT | 21 | 21 | unclear | review / leave OTHER | de.newcastle.recorder_index, ne.dakota.recorder_index, ne.dawson.recorder_index |
| 131 | VARIANCE | 21 | 21 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, mt.missoula.recorder_index, nc.johnston.recorder_index |
| 132 | ADD | 20 | 20 | unclear | review / leave OTHER | az.yuma.recorder_index, co.san_miguel.recorder_index, mi.wexford.recorder_index |
| 133 | BS | 20 | 20 | unclear | review / leave OTHER | az.gila.recorder_index, az.yuma.recorder_index, ca.del_norte.recorder_index |
| 134 | CERTIFICATE OF REDEMPTION | 20 | 20 | unclear | review / leave OTHER | nj.burlington.recorder_index, nm.otero.recorder_index, nv.esmeralda.recorder_index |
| 135 | CONSERVATION EASEMENT | 20 | 20 | unclear | review / leave OTHER | ne.banner.recorder_index, ne.butler.recorder_index, ne.cass.recorder_index |
| 136 | PET | 20 | 20 | unclear | review / leave OTHER | az.gila.recorder_index, ca.del_norte.recorder_index, co.montrose.recorder_index |
| 137 | PURCHASE AGREEMENT | 20 | 20 | unclear | review / leave OTHER | ne.burt.recorder_index, ne.hamilton.recorder_index, ne.kearney.recorder_index |
| 138 | RESCISSION | 20 | 20 | unclear | review / leave OTHER | mt.lincoln.recorder_index, nc.johnston.recorder_index, nc.surry.recorder_index |
| 139 | UCC ASSIGNMENT | 20 | 20 | unclear | review / leave OTHER | de.newcastle.recorder_index, ne.dakota.recorder_index, ne.dawson.recorder_index |
| 140 | MEMO OF LEASE | 19 | 20 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 141 | CERTIFICATE OF SALE | 19 | 19 | unclear | review / leave OTHER | fl.gadsden.recorder_index, ne.phelps.recorder_index, or.klamath.recorder_index |
| 142 | CONTINUATION | 19 | 19 | unclear | review / leave OTHER | ky.henderson.recorder_index, nc.surry.recorder_index, ne.cuming.recorder_index |
| 143 | DISCLAIMER OF HOMESTEAD | 19 | 19 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.brown.recorder_index, ne.chase.recorder_index |
| 144 | MEMO OF AGREEMENT | 19 | 19 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 145 | REVOCATION OF POWER OF ATTORNEY | 19 | 19 | unclear | review / leave OTHER | ky.henderson.recorder_index, mt.lewis_and_clark.recorder_index, nc.forsyth.recorder_index |
| 146 | AMENDED PLAT | 18 | 18 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 147 | ANNEXATION | 18 | 18 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, nc.surry.recorder_index, ne.adams.recorder_index |
| 148 | APP | 18 | 18 | unclear | review / leave OTHER | co.costilla.recorder_index, co.ouray.recorder_index, co.san_miguel.recorder_index |
| 149 | BOUNDARY LINE AGREEMENT | 18 | 18 | unclear | review / leave OTHER | ga.dougherty.recorder_index, ga.newton.recorder_index, ne.keith.recorder_index |
| 150 | DIS | 18 | 18 | unclear | review / leave OTHER | co.rio_grande.recorder_index, co.san_miguel.recorder_index, fl.okaloosa.recorder_index |
| 151 | ESTOPPEL AFFIDAVIT | 18 | 18 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 152 | FARM LEASE | 18 | 18 | unclear | review / leave OTHER | ne.brown.recorder_index, ne.cass.recorder_index, ne.chase.recorder_index |
| 153 | FEDERAL TAX REFILE | 18 | 18 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 154 | NOTICE OF AGREEMENT | 18 | 18 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.brown.recorder_index, ne.butler.recorder_index |
| 155 | REQUEST FOR NOTICE OF DEFAULT | 17 | 18 | unclear | review / leave OTHER | ne.box_butte.recorder_index, ne.brown.recorder_index, ne.butler.recorder_index |
| 156 | ABANDONMENT | 17 | 17 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, ne.dawson.recorder_index, ne.frontier.recorder_index |
| 157 | ANCILLARY AFFIDAVIT INTESTATE | 17 | 17 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.cabell.recorder_index, wv.doddridge.recorder_index |
| 158 | ANCILLARY AFFIDAVIT TESTATE | 17 | 17 | unclear | review / leave OTHER | wv.brooke.recorder_index, wv.cabell.recorder_index, wv.doddridge.recorder_index |
| 159 | ASSIGNMENT OF CONTRACT | 17 | 17 | unclear | review / leave OTHER | ne.burt.recorder_index, ne.knox.recorder_index, ne.pawnee.recorder_index |
| 160 | ASSIGNMENT OF EASEMENT | 17 | 17 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 161 | DECLARATION OF FORFEITURE | 17 | 17 | unclear | review / leave OTHER | or.yamhill.recorder_index, wa.adams.archive_land_records, wa.island.recorder_index |
| 162 | DECLARATION OF PAYMENT | 17 | 17 | unclear | review / leave OTHER | wa.benton.recorder_index, wa.clallam.recorder_index, wa.clark.archive_land_records |
| 163 | MASTER DEED | 17 | 17 | deed | DEED or MORTGAGE (from the name) | mi.muskegon.recorder_index, ne.boone.recorder_index, ne.butler.recorder_index |
| 164 | MEMO OF CONTRACT | 17 | 17 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 165 | PARTIAL ASSIGNMENT | 17 | 17 | unclear | review / leave OTHER | ne.cass.recorder_index, ne.hitchcock.recorder_index, ne.howard.recorder_index |
| 166 | PARTNERSHIP | 17 | 17 | unclear | review / leave OTHER | fl.gadsden.recorder_index, nc.forsyth.recorder_index, nc.surry.recorder_index |
| 167 | REQUEST FOR RECONVEYANCE | 17 | 17 | release | RELEASE | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 168 | TRUST DEED ADDENDUM | 17 | 17 | deed | DEED or MORTGAGE (from the name) | ne.antelope.recorder_index, ne.boone.recorder_index, ne.burt.recorder_index |
| 169 | WRIT | 17 | 17 | unclear | review / leave OTHER | co.costilla.recorder_index, co.rio_grande.recorder_index, mi.wexford.recorder_index |
| 170 | RIGHT OF REFUSAL | 16 | 17 | unclear | review / leave OTHER | mt.lewis_and_clark.recorder_index, ne.box_butte.recorder_index, ne.burt.recorder_index |
| 171 | AGR | 16 | 16 | unclear | review / leave OTHER | az.gila.recorder_index, az.yuma.recorder_index, co.costilla.recorder_index |
| 172 | BL | 16 | 16 | unclear | review / leave OTHER | ca.calaveras.recorder_index, co.san_miguel.recorder_index, ga.muscogee.recorder_index |
| 173 | CC | 16 | 16 | unclear | review / leave OTHER | ca.calaveras.recorder_index, mn.mille_lacs.recorder_index, tx.calhoun.recorder_index |
| 174 | CLAIM | 16 | 16 | unclear | review / leave OTHER | al.shelby.recorder_index, ne.burt.recorder_index, ne.frontier.recorder_index |
| 175 | COR | 16 | 16 | unclear | review / leave OTHER | co.montrose.recorder_index, co.san_miguel.recorder_index, mi.wexford.recorder_index |
| 176 | CORRECTIVE EASEMENT | 16 | 16 | unclear | review / leave OTHER | ne.brown.recorder_index, ne.butler.recorder_index, ne.cass.recorder_index |
| 177 | FED TAX REVOCATION | 16 | 16 | release | RELEASE | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 178 | INC | 16 | 16 | unclear | review / leave OTHER | az.yuma.recorder_index, ca.trinity.recorder_index, co.costilla.recorder_index |
| 179 | JUDGEMENT | 16 | 16 | lien | a lien type (subtype from the name) | ms.copiah.recorder_index, mt.lewis_and_clark.recorder_index, nc.johnston.recorder_index |
| 180 | LICENSE AGREEMENT | 16 | 16 | unclear | review / leave OTHER | ne.box_butte.recorder_index, ne.brown.recorder_index, ne.cass.recorder_index |
| 181 | MIN | 16 | 16 | unclear | review / leave OTHER | az.gila.recorder_index, ca.del_norte.recorder_index, co.montrose.recorder_index |
| 182 | PARTY WALL AGREEMENT | 16 | 16 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 183 | RECEIPT | 16 | 16 | unclear | review / leave OTHER | co.rio_grande.recorder_index, ne.fillmore.recorder_index, ne.frontier.recorder_index |
| 184 | ST TAX LIEN RENEWAL | 16 | 16 | lien | a lien type (subtype from the name) | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 185 | STATE TAX LIEN CONT | 16 | 16 | lien | a lien type (subtype from the name) | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 186 | UNUSED FILE NUMBER | 16 | 16 | unclear | review / leave OTHER | ca.mendocino.recorder_index, mi.muskegon.recorder_index, mt.lewis_and_clark.recorder_index |
| 187 | AMD | 15 | 15 | unclear | review / leave OTHER | az.gila.recorder_index, co.san_miguel.recorder_index, de.newcastle.recorder_index |
| 188 | AMENDED AGREEMENT | 15 | 15 | unclear | review / leave OTHER | ne.banner.recorder_index, ne.box_butte.recorder_index, ne.johnson.recorder_index |
| 189 | ARTICLES | 15 | 15 | unclear | review / leave OTHER | nc.johnston.recorder_index, ne.burt.recorder_index, ne.dawson.recorder_index |
| 190 | CAN | 15 | 15 | unclear | review / leave OTHER | az.gila.recorder_index, ca.del_norte.recorder_index, tx.burnet.recorder_index |
| 191 | CHANGE OF NAME | 15 | 15 | unclear | review / leave OTHER | nj.burlington.recorder_index, wv.brooke.recorder_index, wv.fayette.recorder_index |
| 192 | CHURCH TRUSTEES | 15 | 15 | unclear | review / leave OTHER | wv.grant.recorder_index, wv.jefferson.recorder_index, wv.lincoln.recorder_index |
| 193 | CORRECTIVE AFFIDAVIT | 15 | 15 | unclear | review / leave OTHER | ne.banner.recorder_index, ne.boone.recorder_index, ne.butler.recorder_index |
| 194 | EST | 15 | 15 | unclear | review / leave OTHER | az.gila.recorder_index, ga.muscogee.recorder_index, tx.aransas.recorder_index |
| 195 | FEDRAL ESTATE | 15 | 15 | unclear | review / leave OTHER | ne.colfax.recorder_index, ne.dawes.recorder_index, ne.fillmore.recorder_index |
| 196 | MD | 15 | 15 | unclear | review / leave OTHER | az.gila.recorder_index, co.san_miguel.recorder_index, ok.cleveland.recorder_index |
| 197 | MEM | 15 | 15 | unclear | review / leave OTHER | az.gila.recorder_index, co.rio_grande.recorder_index, nv.nye.recorder_index |
| 198 | MEMO OF ASSIGNMENT | 15 | 15 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.box_butte.recorder_index, ne.butler.recorder_index |
| 199 | ST TAX LIEN CORRECT | 15 | 15 | lien | a lien type (subtype from the name) | ne.boone.recorder_index, ne.butler.recorder_index, ne.gage.recorder_index |
| 200 | STATEMENT OF AUTHORITY | 15 | 15 | unclear | review / leave OTHER | ne.boone.recorder_index, ne.butler.recorder_index, ne.cass.recorder_index |
