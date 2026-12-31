# Judgment coverage

Rebuilt on 2026-12-30 by `uv run python -m equity.judgment_coverage --counts-only` from each judgment source's row counts in the lake (`_counts.json`):
counts only, no party name is read. A *court* source holds judgment rows; a *list or
index* source holds recorded documents (a lien list, or a recorder index whose
instruments include deeds and mortgages, so its instrument count is not a count of
judgments). *Endings* rows are the events and filings that can end a judgment
(`judgment_event`, `judgment_lien_filing`), not endings themselves: the measured
endings are below.

## By state

| State | Court sources | Judgments | Event rows | Filing rows | List or index sources | Their instruments |
|---|---:|---:|---:|---:|---:|---:|
| AL | 0 | 0 | 0 | 0 | 1 | 102,396 |
| CA | 0 | 0 | 0 | 30,532 | 7 | 3,288,160 |
| CO | 0 | 0 | 0 | 0 | 3 | 1,545,284 |
| CT | 0 | 0 | 0 | 0 | 1 | 612,863 |
| DE | 0 | 0 | 0 | 0 | 2 | 1,207,438 |
| FL | 3 | 25,589 | 26 | 2,201,539 | 15 | 18,525,104 |
| GA | 6 | 21,799 | 12,004 | 0 | 3 | 753,661 |
| IA | 1 | 261,933 | 261,933 | 0 | 0 | 0 |
| ID | 0 | 0 | 0 | 168 | 1 | 35,505 |
| IL | 0 | 0 | 0 | 0 | 3 | 422,155 |
| IN | 1 | 51,640 | 0 | 52,788 | 0 | 0 |
| KY | 0 | 0 | 0 | 0 | 3 | 621,012 |
| LA | 0 | 0 | 0 | 0 | 1 | 14,754 |
| MA | 0 | 0 | 0 | 0 | 1 | 23,100 |
| MI | 0 | 0 | 0 | 0 | 1 | 587,794 |
| MS | 0 | 0 | 0 | 0 | 5 | 782,240 |
| MT | 0 | 0 | 0 | 0 | 3 | 242,231 |
| NC | 0 | 0 | 0 | 0 | 9 | 1,217,299 |
| NE | 0 | 0 | 0 | 0 | 47 | 867,164 |
| NH | 0 | 0 | 0 | 0 | 1 | 236,081 |
| NJ | 0 | 0 | 0 | 0 | 7 | 4,170,661 |
| NM | 0 | 0 | 0 | 0 | 2 | 75,933 |
| NV | 1 | 44,002 | 4,550 | 12 | 5 | 529,761 |
| NY | 1 | 101,244 | 40,894 | 223,977 | 7 | 21,907,292 |
| OH | 28 | 351,237 | 49,156 | 244,433 | 9 | 7,657,282 |
| OK | 0 | 0 | 0 | 0 | 1 | 413,983 |
| OR | 0 | 0 | 0 | 37 | 12 | 1,051,021 |
| PA | 16 | 489,066 | 113,424 | 489,066 | 2 | 601,200 |
| RI | 0 | 0 | 0 | 0 | 1 | 51,095 |
| SC | 0 | 0 | 0 | 0 | 2 | 5,254,444 |
| TN | 1 | 1,969 | 2,124 | 0 | 1 | 1,287,213 |
| TX | 13 | 890,078 | 34,250 | 13,167 | 15 | 2,028,254 |
| UT | 2 | 30,602 | 0 | 0 | 2 | 554,588 |
| WA | 0 | 0 | 0 | 0 | 6 | 2,349,792 |
| WV | 0 | 0 | 0 | 1,870 | 34 | 2,343,194 |

## States with no state or local judgment source loaded (16)

Federal district courts cover these states only through the federal sources.

AK, AR, AZ, DC, HI, KS, MD, ME, MN, MO, ND, SD, VA, VT, WI, WY

## Every judgment source loaded

| Source | State | Kind | judgment | judgment_event | judgment_lien_filing | instrument | court_case |
|---|---|---|---:|---:|---:|---:|---:|
| al.dekalb.recorder_index | AL | recorded_judgment_or_lien | 0 | 0 | 0 | 102,396 | 0 |
| ca.calaveras.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 0 | 148,357 | 0 |
| ca.lassen.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 1 | 47,698 | 0 |
| ca.modoc.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 289 | 25,187 | 0 |
| ca.nevada.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 0 | 1,464,973 | 0 |
| ca.san_mateo.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 11,279 | 870,969 | 0 |
| ca.siskiyou.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 0 | 85,369 | 0 |
| ca.stanislaus.recorder_index | CA | recorded_judgment_or_lien | 0 | 0 | 18,963 | 645,607 | 0 |
| co.eagle.recorder_index | CO | recorded_judgment_or_lien | 0 | 0 | 0 | 1,304,269 | 0 |
| co.garfield.recorder_index | CO | recorded_judgment_or_lien | 0 | 0 | 0 | 133,158 | 0 |
| co.grand.recorder_index | CO | recorded_judgment_or_lien | 0 | 0 | 0 | 107,857 | 0 |
| ct.sots.liens | CT | recorded_judgment_or_lien | 0 | 0 | 0 | 612,863 | 0 |
| de.newcastle.recorder_index | DE | recorded_judgment_or_lien | 0 | 0 | 0 | 665,739 | 0 |
| de.sussex.recorder_index | DE | recorded_judgment_or_lien | 0 | 0 | 0 | 541,699 | 0 |
| fl.brevard.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 74,705 | 2,161,765 | 0 |
| fl.citrus.civil | FL | court_judgment | 25,528 | 0 | 0 | 0 | 79,862 |
| fl.dor.tax_warrants | FL | tax_warrant | 0 | 0 | 0 | 1,760 | 0 |
| fl.duval.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 1,853,256 | 10,516,072 | 0 |
| fl.gadsden.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 0 | 83,658 | 0 |
| fl.hernando.or | FL | recorded_judgment_or_lien | 0 | 0 | 0 | 169,015 | 0 |
| fl.highlands.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 16,415 | 414,895 | 0 |
| fl.hillsborough.civil.cases | FL | court_judgment | 35 | 0 | 0 | 0 | 78,191 |
| fl.hillsborough.or | FL | recorded_judgment_or_lien | 0 | 0 | 0 | 83,974 | 0 |
| fl.indian_river.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 60,254 | 683,192 | 0 |
| fl.miami_dade.waste_judgments | FL | administrative_judgment | 0 | 0 | 0 | 1,143 | 0 |
| fl.okeechobee.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 6,733 | 123,408 | 0 |
| fl.palm_beach.sheriff_writ_sales | FL | court_judgment | 26 | 26 | 0 | 0 | 26 |
| fl.putnam.or | FL | recorded_judgment_or_lien | 0 | 0 | 0 | 449,142 | 0 |
| fl.santa_rosa.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 119,812 | 2,199,622 | 0 |
| fl.volusia.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 65,901 | 1,083,025 | 0 |
| fl.wakulla.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 4,463 | 101,553 | 0 |
| fl.walton.recorder_index | FL | recorded_judgment_or_lien | 0 | 0 | 0 | 452,880 | 0 |
| ga.clayton.court_judgments | GA | court_judgment | 6,237 | 6,064 | 0 | 0 | 6,983 |
| ga.columbia.court_judgments | GA | court_judgment | 2,739 | 1,535 | 0 | 0 | 2,739 |
| ga.dougherty.magistrate_judgments | GA | court_judgment | 3,346 | 984 | 0 | 0 | 3,277 |
| ga.dougherty.recorder_index | GA | recorded_judgment_or_lien | 0 | 0 | 0 | 171,847 | 0 |
| ga.magistrate.civil_judgments | GA | court_judgment | 5,366 | 785 | 0 | 0 | 7,602 |
| ga.muscogee.recorder_index | GA | recorded_judgment_or_lien | 0 | 0 | 0 | 334,293 | 0 |
| ga.newton.recorder_index | GA | recorded_judgment_or_lien | 0 | 0 | 0 | 247,521 | 0 |
| ga.oconee.magistrate_judgments | GA | court_judgment | 164 | 122 | 0 | 0 | 161 |
| ga.richmond.civil_judgments | GA | court_judgment | 3,947 | 2,514 | 0 | 0 | 5,021 |
| ia.polk.sheriff_writs | IA | court_judgment | 261,933 | 261,933 | 0 | 0 | 157,878 |
| id.washington.recorder_index | ID | recorded_judgment_or_lien | 0 | 0 | 168 | 35,505 | 0 |
| il.chicago.doah_judgments | IL | administrative_judgment | 0 | 0 | 0 | 408,501 | 0 |
| il.chicago.doe_judgments | IL | administrative_judgment | 0 | 0 | 0 | 12,716 | 0 |
| il.chicago.vacant_building_judgments | IL | administrative_judgment | 0 | 0 | 0 | 938 | 0 |
| in.hamilton.judgment_dockets | IN | court_judgment | 51,640 | 0 | 52,788 | 0 | 49,457 |
| ky.fayette.recorder_daily_notebook | KY | recorded_judgment_or_lien | 0 | 0 | 0 | 612 | 0 |
| ky.fayette.recorder_index | KY | recorded_judgment_or_lien | 0 | 0 | 0 | 546,522 | 0 |
| ky.henderson.recorder_index | KY | recorded_judgment_or_lien | 0 | 0 | 0 | 73,878 | 0 |
| la.nola.code_hearing_judgments | LA | administrative_judgment | 0 | 0 | 0 | 14,754 | 0 |
| ma.bristol_north.recorder_liens | MA | recorded_judgment_or_lien | 0 | 0 | 0 | 23,100 | 0 |
| mi.detroit.blight_judgments | MI | administrative_judgment | 0 | 0 | 0 | 587,794 | 0 |
| ms.copiah.recorder_index | MS | recorded_judgment_or_lien | 0 | 0 | 0 | 38,468 | 0 |
| ms.desoto.recorder_index | MS | recorded_judgment_or_lien | 0 | 0 | 0 | 347,508 | 0 |
| ms.lowndes.recorder_index | MS | recorded_judgment_or_lien | 0 | 0 | 0 | 96,797 | 0 |
| ms.madison.recorder_index | MS | recorded_judgment_or_lien | 0 | 0 | 0 | 257,747 | 0 |
| ms.marion.recorder_index | MS | recorded_judgment_or_lien | 0 | 0 | 0 | 41,720 | 0 |
| mt.glacier.recorder_index | MT | recorded_judgment_or_lien | 0 | 0 | 0 | 11,617 | 0 |
| mt.golden_valley.recorder_index | MT | recorded_judgment_or_lien | 0 | 0 | 0 | 4,028 | 0 |
| mt.missoula.recorder_index | MT | recorded_judgment_or_lien | 0 | 0 | 0 | 226,586 | 0 |
| nc.avery.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 62,688 | 0 |
| nc.columbus.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 63,063 | 0 |
| nc.forsyth.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 520,471 | 0 |
| nc.mcdowell.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 66,482 | 0 |
| nc.orange.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 187,563 | 0 |
| nc.robeson.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 113,667 | 0 |
| nc.surry.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 97,663 | 0 |
| nc.transylvania.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 71,588 | 0 |
| nc.yancey.recorder_index | NC | recorded_judgment_or_lien | 0 | 0 | 0 | 34,114 | 0 |
| ne.adams.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 44,335 | 0 |
| ne.antelope.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 15,377 | 0 |
| ne.banner.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 2,990 | 0 |
| ne.boone.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 12,185 | 0 |
| ne.box_butte.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 16,769 | 0 |
| ne.boyd.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 4,557 | 0 |
| ne.brown.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 7,110 | 0 |
| ne.burt.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,532 | 0 |
| ne.butler.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 18,201 | 0 |
| ne.cass.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 57,240 | 0 |
| ne.cedar.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 17,602 | 0 |
| ne.clay.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 12,969 | 0 |
| ne.colfax.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,864 | 0 |
| ne.cuming.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 17,711 | 0 |
| ne.dakota.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 23,670 | 0 |
| ne.dawes.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 13,557 | 0 |
| ne.dawson.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 36,293 | 0 |
| ne.fillmore.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,534 | 0 |
| ne.frontier.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 6,789 | 0 |
| ne.gage.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 37,583 | 0 |
| ne.garden.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 4,804 | 0 |
| ne.garfield.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 4,336 | 0 |
| ne.gosper.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 6,210 | 0 |
| ne.greeley.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 5,424 | 0 |
| ne.hall.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 83,604 | 0 |
| ne.hamilton.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 21,626 | 0 |
| ne.harlan.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 9,084 | 0 |
| ne.hitchcock.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 7,963 | 0 |
| ne.howard.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,201 | 0 |
| ne.jefferson.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,212 | 0 |
| ne.johnson.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 8,783 | 0 |
| ne.kearney.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 12,808 | 0 |
| ne.keith.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 19,951 | 0 |
| ne.knox.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 17,579 | 0 |
| ne.madison.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 54,279 | 0 |
| ne.merrick.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 17,610 | 0 |
| ne.nance.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 7,930 | 0 |
| ne.nemaha.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 13,202 | 0 |
| ne.nuckolls.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 8,666 | 0 |
| ne.pawnee.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 6,426 | 0 |
| ne.perkins.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 8,567 | 0 |
| ne.phelps.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 17,377 | 0 |
| ne.pierce.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 14,884 | 0 |
| ne.platte.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 55,063 | 0 |
| ne.red_willow.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 18,661 | 0 |
| ne.rock.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 3,821 | 0 |
| ne.saline.recorder_index | NE | recorded_judgment_or_lien | 0 | 0 | 0 | 21,225 | 0 |
| nh.merrimack.recorder_index | NH | recorded_judgment_or_lien | 0 | 0 | 0 | 236,081 | 0 |
| nj.burlington.recorder_index | NJ | recorded_judgment_or_lien | 0 | 0 | 0 | 786,274 | 0 |
| nj.dol.wage_watchlist | NJ | administrative_judgment | 0 | 0 | 0 | 1,299 | 0 |
| nj.dol.wall | NJ | administrative_judgment | 0 | 0 | 0 | 426 | 0 |
| nj.hudson.recorder_index | NJ | recorded_judgment_or_lien | 0 | 0 | 0 | 3,298,962 | 0 |
| nj.salem.recorder_index | NJ | recorded_judgment_or_lien | 0 | 0 | 0 | 83,487 | 0 |
| nj.taxation.top_debtors_business | NJ | tax_warrant | 0 | 0 | 0 | 136 | 0 |
| nj.taxation.top_debtors_individual | NJ | tax_warrant | 0 | 0 | 0 | 77 | 0 |
| nm.hidalgo.recorder_index | NM | recorded_judgment_or_lien | 0 | 0 | 0 | 11,967 | 0 |
| nm.rio_arriba.recorder_index | NM | recorded_judgment_or_lien | 0 | 0 | 0 | 63,966 | 0 |
| nv.churchill.recorder_index | NV | recorded_judgment_or_lien | 0 | 0 | 0 | 62,669 | 0 |
| nv.clark.justice_civil_judgments | NV | court_judgment | 44,002 | 4,550 | 0 | 0 | 42,848 |
| nv.elko.recorder_index | NV | recorded_judgment_or_lien | 0 | 0 | 0 | 151,305 | 0 |
| nv.esmeralda.recorder_index | NV | recorded_judgment_or_lien | 0 | 0 | 12 | 54,433 | 0 |
| nv.humboldt.recorder_index | NV | recorded_judgment_or_lien | 0 | 0 | 0 | 67,143 | 0 |
| nv.lyon.recorder_index | NV | recorded_judgment_or_lien | 0 | 0 | 0 | 194,211 | 0 |
| ny.dtf.tax_warrants | NY | tax_warrant | 0 | 0 | 0 | 988,626 | 0 |
| ny.dutchess.clerk_index | NY | recorded_judgment_or_lien | 0 | 0 | 0 | 475,849 | 0 |
| ny.erie.clerk_index | NY | recorded_judgment_or_lien | 0 | 0 | 122,733 | 1,350,987 | 0 |
| ny.nyc.acris.personal | NY | recorded_judgment_or_lien | 0 | 0 | 0 | 573,094 | 0 |
| ny.nyc.acris.real | NY | recorded_judgment_or_lien | 0 | 0 | 0 | 14,000,242 | 0 |
| ny.nyc.oath.judgments | NY | administrative_judgment | 0 | 0 | 0 | 3,738,526 | 0 |
| ny.westchester.civil_judgments | NY | court_judgment | 101,244 | 40,894 | 101,244 | 0 | 72,149 |
| ny.westchester.clerk_index | NY | recorded_judgment_or_lien | 0 | 0 | 0 | 779,968 | 0 |
| oh.allen.judgment_liens | OH | court_judgment | 31,601 | 0 | 34,728 | 0 | 31,594 |
| oh.auglaize.judgment_liens | OH | court_judgment | 12,697 | 0 | 14,505 | 0 | 12,693 |
| oh.auglaize.municipal_civil_judgments | OH | court_judgment | 4,927 | 2,547 | 0 | 0 | 4,911 |
| oh.butler_area1.county_civil_judgments | OH | court_judgment | 3,557 | 884 | 0 | 0 | 3,557 |
| oh.butler_area2.county_civil_judgments | OH | court_judgment | 5,785 | 820 | 0 | 0 | 5,785 |
| oh.butler_area3.county_civil_judgments | OH | court_judgment | 5,815 | 1,149 | 0 | 0 | 5,815 |
| oh.cambridge.municipal_civil_judgments | OH | court_judgment | 5,214 | 1,135 | 0 | 0 | 5,214 |
| oh.columbiana.judgment_liens | OH | court_judgment | 9,941 | 2,378 | 9,941 | 0 | 9,941 |
| oh.columbiana.municipal_civil_judgments | OH | court_judgment | 18,728 | 5,887 | 0 | 0 | 18,696 |
| oh.coshocton.municipal_civil_judgments | OH | court_judgment | 4,691 | 1,566 | 0 | 0 | 4,691 |
| oh.crawford.judgment_liens | OH | court_judgment | 14,166 | 0 | 15,908 | 0 | 14,166 |
| oh.crawford.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 57,891 | 0 |
| oh.delaware.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 378,484 | 0 |
| oh.gallia.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 38,243 | 0 |
| oh.gallipolis.municipal_civil_judgments | OH | court_judgment | 4,067 | 719 | 0 | 0 | 4,067 |
| oh.hamilton.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 6,656,620 | 0 |
| oh.hancock.judgment_liens | OH | court_judgment | 19,960 | 0 | 21,909 | 0 | 19,960 |
| oh.hillsboro.municipal_civil_judgments | OH | court_judgment | 5,280 | 1,691 | 0 | 0 | 5,280 |
| oh.knox.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 103,931 | 0 |
| oh.lebanon.municipal_civil_judgments | OH | court_judgment | 3,756 | 1,248 | 0 | 0 | 3,756 |
| oh.meigs.judgment_liens | OH | court_judgment | 6,000 | 0 | 6,840 | 0 | 5,967 |
| oh.meigs.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 29,074 | 0 |
| oh.noble.county_civil_judgments | OH | court_judgment | 1,157 | 422 | 0 | 0 | 1,157 |
| oh.noble.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 30,077 | 0 |
| oh.perrysburg.municipal_civil_judgments | OH | court_judgment | 9,325 | 3,385 | 0 | 0 | 9,325 |
| oh.portsmouth.municipal_civil_judgments | OH | court_judgment | 10,831 | 2,304 | 0 | 0 | 10,831 |
| oh.rocky_river.municipal_civil_judgments | OH | court_judgment | 9,313 | 2,526 | 0 | 0 | 9,313 |
| oh.sandusky.county_civil_judgments | OH | court_judgment | 2,857 | 16 | 0 | 0 | 2,857 |
| oh.sandusky.judgment_liens | OH | court_judgment | 23,057 | 2,716 | 23,057 | 0 | 23,057 |
| oh.south_euclid.municipal_civil_judgments | OH | court_judgment | 7,390 | 2,426 | 0 | 0 | 7,390 |
| oh.trumbull.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 245,208 | 0 |
| oh.union.recorder_index | OH | recorded_judgment_or_lien | 0 | 0 | 0 | 117,754 | 0 |
| oh.warren.county_civil_judgments | OH | court_judgment | 6,126 | 2,201 | 0 | 0 | 6,126 |
| oh.warren.judgment_liens | OH | court_judgment | 55,667 | 5,623 | 55,667 | 0 | 55,667 |
| oh.washington.judgment_liens | OH | court_judgment | 25,264 | 0 | 28,900 | 0 | 25,264 |
| oh.wayne.judgment_liens | OH | court_judgment | 32,978 | 3,642 | 32,978 | 0 | 32,978 |
| oh.wayne.municipal_civil_judgments | OH | court_judgment | 11,087 | 3,871 | 0 | 0 | 11,082 |
| ok.canadian.recorder_index | OK | recorded_judgment_or_lien | 0 | 0 | 0 | 413,983 | 0 |
| or.benton.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 7 | 114,480 | 0 |
| or.clatsop.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 85,660 | 0 |
| or.harney.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 15,098 | 0 |
| or.klamath.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 3 | 138,329 | 0 |
| or.lincoln.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 3 | 115,718 | 0 |
| or.malheur.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 46,165 | 0 |
| or.polk.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 3 | 136,872 | 0 |
| or.tillamook.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 2 | 72,047 | 0 |
| or.umatilla.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 19 | 109,570 | 0 |
| or.wasco.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 42,918 | 0 |
| or.wheeler.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 2,975 | 0 |
| or.yamhill.recorder_index | OR | recorded_judgment_or_lien | 0 | 0 | 0 | 171,189 | 0 |
| pa.bradford.civil_judgments | PA | court_judgment | 6,765 | 2,282 | 6,765 | 0 | 6,670 |
| pa.butler.civil_judgments | PA | court_judgment | 27,799 | 0 | 27,799 | 0 | 21,281 |
| pa.butler.recorder_index | PA | recorded_judgment_or_lien | 0 | 0 | 0 | 259,881 | 0 |
| pa.centre.civil_judgments | PA | court_judgment | 7,973 | 931 | 7,973 | 0 | 7,826 |
| pa.cumberland.civil_judgments | PA | court_judgment | 70,647 | 9,243 | 70,647 | 0 | 69,790 |
| pa.dauphin.civil_judgments | PA | court_judgment | 84,879 | 22,978 | 84,879 | 0 | 47,348 |
| pa.dauphin.recorder_index | PA | recorded_judgment_or_lien | 0 | 0 | 0 | 341,319 | 0 |
| pa.greene.civil_judgments | PA | court_judgment | 7,428 | 96 | 7,428 | 0 | 6,151 |
| pa.indiana.civil_judgments | PA | court_judgment | 15,065 | 305 | 15,065 | 0 | 10,296 |
| pa.lackawanna.civil_judgments | PA | court_judgment | 25,538 | 9,817 | 25,538 | 0 | 25,444 |
| pa.lancaster.civil_judgments | PA | court_judgment | 60,285 | 13,275 | 60,285 | 0 | 44,756 |
| pa.lebanon.civil_judgments | PA | court_judgment | 16,216 | 4,918 | 16,216 | 0 | 12,156 |
| pa.lycoming.civil_judgments | PA | court_judgment | 18,979 | 3,659 | 18,979 | 0 | 11,926 |
| pa.montgomery.civil_judgments | PA | court_judgment | 34,350 | 0 | 34,350 | 0 | 34,166 |
| pa.northampton.civil_judgments | PA | court_judgment | 52,716 | 25,058 | 52,716 | 0 | 49,499 |
| pa.northampton.suit_judgments | PA | court_judgment | 9,334 | 2,121 | 9,334 | 0 | 9,251 |
| pa.washington.civil_judgments | PA | court_judgment | 43,386 | 15,943 | 43,386 | 0 | 46,588 |
| pa.wayne.civil_judgments | PA | court_judgment | 7,706 | 2,798 | 7,706 | 0 | 15,312 |
| ri.cumberland.recorder_index | RI | recorded_judgment_or_lien | 0 | 0 | 0 | 51,095 | 0 |
| sc.greenwood.recorder_index | SC | recorded_judgment_or_lien | 0 | 0 | 0 | 103,648 | 0 |
| sc.horry.recorder_index | SC | recorded_judgment_or_lien | 0 | 0 | 0 | 5,150,796 | 0 |
| tn.davidson.circuit_judgments | TN | court_judgment | 1,969 | 2,124 | 0 | 0 | 1,894 |
| tn.shelby.recorder_index | TN | recorded_judgment_or_lien | 0 | 0 | 0 | 1,287,213 | 0 |
| tx.angelina.district_civil_judgments | TX | court_judgment | 70 | 0 | 0 | 0 | 70 |
| tx.calhoun.district_civil_judgments | TX | court_judgment | 66 | 0 | 0 | 0 | 65 |
| tx.camp.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 249 | 28,519 | 0 |
| tx.comanche.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 353 | 32,013 | 0 |
| tx.dallas.county_civil_judgments | TX | court_judgment | 3,899 | 0 | 0 | 0 | 3,875 |
| tx.denton.jp_civil_judgments | TX | court_judgment | 79,997 | 14,192 | 0 | 0 | 94,747 |
| tx.donley.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 43 | 52,886 | 0 |
| tx.falls.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 360 | 30,026 | 0 |
| tx.fayette.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 0 | 86,704 | 0 |
| tx.fort_bend.constable_sales | TX | court_judgment | 11 | 11 | 0 | 0 | 11 |
| tx.hardeman.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 46 | 10,182 | 0 |
| tx.harris.clerk.rp | TX | recorded_judgment_or_lien | 0 | 0 | 0 | 6,460 | 0 |
| tx.harris.district.civil_judgments | TX | court_judgment | 25,631 | 0 | 0 | 0 | 73,516 |
| tx.harris.jp.civil_judgments | TX | court_judgment | 623,178 | 0 | 0 | 0 | 682,445 |
| tx.harris.jp.judgments | TX | court_judgment | 0 | 0 | 0 | 855,858 | 0 |
| tx.harris.tax_judgments | TX | court_judgment | 0 | 0 | 0 | 1,934 | 0 |
| tx.lampasas.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 134 | 16,741 | 0 |
| tx.llano.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 529 | 82,329 | 0 |
| tx.lubbock.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 7,810 | 552,506 | 0 |
| tx.montgomery.district_civil_judgments | TX | court_judgment | 14,360 | 4,404 | 0 | 0 | 31,266 |
| tx.tarrant.constable3_writ_sales | TX | court_judgment | 23 | 0 | 0 | 0 | 23 |
| tx.tarrant.county_civil_judgments | TX | court_judgment | 483 | 0 | 0 | 0 | 482 |
| tx.tceq.civil_judgments | TX | court_judgment | 0 | 0 | 0 | 238 | 0 |
| tx.tom_green.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 2,877 | 188,750 | 0 |
| tx.travis.jp_civil_judgments | TX | court_judgment | 98,288 | 9,563 | 0 | 0 | 118,117 |
| tx.washington.recorder_index | TX | recorded_judgment_or_lien | 0 | 0 | 766 | 83,108 | 0 |
| tx.williamson.jp_civil_judgments | TX | court_judgment | 39,391 | 5,244 | 0 | 0 | 104,424 |
| tx.wise.civil_judgments | TX | court_judgment | 4,681 | 836 | 0 | 0 | 9,380 |
| us.epa.echo.judicial_cases | US | court_judgment | 7,602 | 0 | 0 | 0 | 6,895 |
| us.fjc.idb.civil_judgments | US | court_judgment | 13 | 0 | 0 | 0 | 13 |
| us.fjc.idb.direct.civil_judgments | US | court_judgment | 430,832 | 0 | 0 | 0 | 430,832 |
| ut.courts.judgment_documents | UT | court_judgment | 26,473 | 0 | 0 | 0 | 40,537 |
| ut.courts.tax_liens | UT | tax_warrant | 0 | 0 | 0 | 17,165 | 0 |
| ut.courts.weekly_judgments | UT | court_judgment | 4,129 | 0 | 0 | 0 | 4,127 |
| ut.washington.recorder_index | UT | recorded_judgment_or_lien | 0 | 0 | 0 | 537,423 | 0 |
| wa.chelan.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 1,261,201 | 0 |
| wa.cowlitz.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 226,521 | 0 |
| wa.douglas.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 421,586 | 0 |
| wa.pend_oreille.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 33,258 | 0 |
| wa.wahkiakum.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 30,788 | 0 |
| wa.whatcom.recorder_index | WA | recorded_judgment_or_lien | 0 | 0 | 0 | 376,438 | 0 |
| wv.boone.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 38,078 | 0 |
| wv.brooke.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 62,936 | 0 |
| wv.cabell.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 181,826 | 0 |
| wv.doddridge.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 65,801 | 0 |
| wv.fayette.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 94,501 | 0 |
| wv.gilmer.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 1,870 | 17,674 | 0 |
| wv.grant.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 27,409 | 0 |
| wv.greenbrier.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 77,165 | 0 |
| wv.hancock.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 58,336 | 0 |
| wv.jefferson.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 157,742 | 0 |
| wv.lewis.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 80,588 | 0 |
| wv.lincoln.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 30,535 | 0 |
| wv.logan.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 63,575 | 0 |
| wv.marion.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 178,843 | 0 |
| wv.marshall.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 114,176 | 0 |
| wv.mason.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 55,678 | 0 |
| wv.mineral.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 58,314 | 0 |
| wv.mingo.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 40,548 | 0 |
| wv.nicholas.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 54,928 | 0 |
| wv.ohio.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 109,903 | 0 |
| wv.pendleton.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 18,950 | 0 |
| wv.pleasants.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 23,352 | 0 |
| wv.pocahontas.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 37,684 | 0 |
| wv.preston.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 77,516 | 0 |
| wv.randolph.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 62,245 | 0 |
| wv.ritchie.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 53,685 | 0 |
| wv.roane.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 34,831 | 0 |
| wv.summers.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 28,722 | 0 |
| wv.taylor.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 43,555 | 0 |
| wv.tucker.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 23,352 | 0 |
| wv.tyler.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 92,137 | 0 |
| wv.wayne.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 62,600 | 0 |
| wv.wirt.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 15,331 | 0 |
| wv.wood.recorder_index | WV | recorded_judgment_or_lien | 0 | 0 | 0 | 200,678 | 0 |

## Judgment sources with nothing in the lake (123)

Listed in config/debt_kinds.yaml with a judgment kind, but the lake holds no judgment
or instrument rows for them (not built yet, or built under another name).

al.shelby.recorder_index, az.gila.recorder_index, az.yuma.recorder_index, ca.del_norte.recorder_index, ca.humboldt.recorder_index, ca.inyo.recorder_index, ca.lake.recorder_index, ca.orange.recorder_index, ca.san_benito.recorder_index, ca.san_luis_obispo.recorder_index, ca.trinity.recorder_index, co.costilla.recorder_index, co.montrose.recorder_index, co.ouray.recorder_index, co.rio_grande.recorder_index, co.san_miguel.recorder_index, fl.duval.sheriff_writ_sales, fl.hillsborough.garnishment, fl.martin.recorder_index, fl.okaloosa.recorder_index, fl.osceola.recorder_index, ia.cerro_gordo.recorder_index, ia.hamilton.recorder_index, id.ada.recorder_index, id.blaine.recorder_index, id.bonneville.recorder_index, id.payette.recorder_index, id.teton.recorder_index, id.valley.recorder_index, ks.reno.recorder_index, mi.muskegon.recorder_index, mi.wexford.recorder_index, mn.mille_lacs.recorder_index, mt.gallatin.recorder_index, mt.lake.recorder_index, mt.lincoln.recorder_index, ne.chase.recorder_index, ne.furnas.recorder_index, ne.lancaster.recorder_index, ne.saunders.recorder_index, ne.scotts_bluff.recorder_index, ne.seward.recorder_index, ne.sioux.recorder_index, ne.stanton.recorder_index, ne.thayer.recorder_index, ne.thurston.recorder_index, ne.valley.recorder_index, ne.washington.recorder_index, ne.wayne.recorder_index, ne.webster.recorder_index, ne.york.recorder_index, nj.monmouth.recorder_index, nj.union.recorder_index, nm.otero.recorder_index, nv.nye.recorder_index, ny.orleans.recorder_index, ny.wayne.recorder_index, oh.adams.recorder_index, oh.lucas.recorder_index, ok.cleveland.recorder_index, ok.oklahoma.recorder_index, pa.beaver.recorder_index, pa.cambria.recorder_index, pa.lackawanna.recorder_index, pa.lancaster.recorder_index, pa.york.civil_judgments, sc.marlboro.recorder_index, sc.pickens.recorder_index, tx.andrews.recorder_index, tx.aransas.recorder_index, tx.burnet.recorder_index, tx.calhoun.recorder_index, tx.carson.recorder_index, tx.colorado.recorder_index, tx.coryell.recorder_index, tx.dallam.recorder_index, tx.delta.recorder_index, tx.denton.county_civil_judgments, tx.ector.recorder_index, tx.kaufman.recorder_index, tx.lamar.recorder_index, tx.lavaca.recorder_index, tx.mclennan.recorder_index, tx.mills.recorder_index, tx.mitchell.recorder_index, tx.navarro.recorder_index, tx.palo_pinto.recorder_index, tx.potter.recorder_index, tx.randall.recorder_index, tx.rockwall.recorder_index, tx.somervell.recorder_index, tx.taylor.recorder_index, tx.wichita.recorder_index, tx.williamson.recorder_index, tx.winkler.recorder_index, tx.wood.recorder_index, us.courtlistener.dockets, ut.juab.recorder_index, ut.sanpete.recorder_index, ut.utah.recorder_index, wa.adams.archive_land_records, wa.benton.archive_land_records, wa.clallam.archive_land_records, wa.clark.archive_land_records, wa.courts.superior_judgments, wa.franklin.archive_land_records, wa.garfield.recorder_index, wa.grays_harbor.archive_land_records, wa.island.archive_land_records, wa.jefferson.archive_land_records, wa.klickitat.archive_land_records, wa.lewis.archive_land_records, wa.lincoln.recorder_index, wa.mason.archive_land_records, wa.okanogan.archive_land_records, wa.pacific.archive_land_records, wa.pierce.archive_land_records, wa.snohomish.archive_land_records, wa.spokane.archive_land_records, wa.thurston.archive_land_records, wa.walla_walla.archive_land_records, wa.whatcom.archive_land_records, wa.whitman.archive_land_records

## Endings measured (16 court sources, 2026-12-28)

From `uv run python -m equity.quality.endings measure` on a stored slice of 16 court
sources: judgments, and those the source itself ends (judgment_event, judgment_lien_filing),
by what ended them. *never prints endings*: an open judgment there is not evidence it is owed.
The sources not listed were not measured.

| Source | Label | Judgments | Ended | satisfied | vacated | Partly paid | Assigned | Renewed | Years |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| fl.citrus.civil | never prints endings | 25,571 | 0 | 0 | 0 | 0 | 0 | 0 | 2006-2026 |
| ga.clayton.court_judgments | prints endings | 2,850 | 87 | 85 | 2 | 0 | 0 | 0 | 2025-2026 |
| ga.columbia.court_judgments | prints endings | 2,739 | 556 | 553 | 3 | 0 | 0 | 0 | 2017-2026 |
| ga.magistrate.civil_judgments | prints endings | 5,366 | 554 | 552 | 2 | 0 | 0 | 0 | 2013-2026 |
| ga.oconee.magistrate_judgments | prints endings | 164 | 58 | 58 | 0 | 0 | 0 | 0 | 2017-2026 |
| ga.richmond.civil_judgments | prints endings | 1,227 | 200 | 200 | 0 | 0 | 0 | 0 | 2017-2025 |
| oh.auglaize.municipal_civil_judgments | prints endings | 4,927 | 2,547 | 2,547 | 0 | 0 | 0 | 0 | 2017-2024 |
| oh.hillsboro.municipal_civil_judgments | prints endings | 5,280 | 1,691 | 1,691 | 0 | 0 | 0 | 0 | 2017-2026 |
| oh.wayne.municipal_civil_judgments | prints endings | 11,087 | 3,871 | 3,871 | 0 | 0 | 0 | 0 | 2017-2026 |
| pa.bradford.civil_judgments | prints endings | 6,765 | 2,282 | 2,282 | 0 | 0 | 0 | 120 | 2016-2026 |
| pa.greene.civil_judgments | prints endings | 7,428 | 96 | 38 | 58 | 0 | 0 | 199 | 2016-2026 |
| pa.lackawanna.civil_judgments | prints endings | 25,538 | 5,927 | 5,675 | 252 | 0 | 0 | 0 | 2016-2026 |
| pa.wayne.civil_judgments | prints endings | 7,706 | 2,183 | 2,126 | 57 | 0 | 9 | 2 | 2019-2026 |
| tn.davidson.circuit_judgments | prints endings | 1,969 | 155 | 126 | 29 | 0 | 0 | 0 | 2017-2026 |
| tx.williamson.jp_civil_judgments | prints endings | 36,713 | 4,621 | 4,618 | 3 | 0 | 0 | 0 | 2018-2026 |
| tx.wise.civil_judgments | prints endings | 4,681 | 662 | 662 | 0 | 0 | 0 | 0 | 2016-2026 |

# Detail from the full run of 2026-12-09

Not rebuilt here: these sections need every source's judgment tables (about 14.6 GB to download). Counts as of that run.

### Federal courts by district

| Source | District | States | Judgments | Earliest | Latest | With amount | Satisfied | Refreshed |
|---|---|---|---:|---|---|---:|---:|---|
| us.epa.echo.judicial_cases | us.district | AK, AL, AR, AS, AZ, CA, CO, CT, DC, DE, FL, GA, GU, HI, IA, ID, IL, IN, KS, KY, LA, MA, MD, ME, MI, MN, MO, MP, MS, MT, NC, ND, NE, NH, NJ, NM, NV, NY, OH, OK, OR, PA, PR, RI, SC, SD, TN, TX, UT, VA, VI, VT, WA, WI, WV, WY | 7,602 | 1973-06-05 | 2026-10-21 | 65% | 0% | 2026-11-23 |
| us.fjc.idb.civil_judgments | us.idd | ID | 1 | 2021-05-28 | 2021-05-28 | 100% | 0% | 2026-11-23 |
| us.fjc.idb.civil_judgments | us.njd | NJ | 1 | 2020-12-07 | 2020-12-07 | 100% | 0% | 2026-11-23 |
| us.fjc.idb.civil_judgments | us.ohnd | OH | 11 | 2005-03-14 | 2007-02-22 | 82% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.akd | AK | 1,036 | 1987-07-04 | 2026-05-28 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.almd | AL | 1,299 | 1984-10-01 | 2025-08-21 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.alnd | AL | 3,520 | 1985-08-20 | 2026-06-23 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.alsd | AL | 1,904 | 1987-07-01 | 2026-06-29 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ared | AR | 2,146 | 1987-07-02 | 2026-04-17 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.arwd | AR | 1,573 | 1987-07-06 | 2026-06-05 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.azd | AZ | 5,544 | 1987-07-01 | 2026-06-29 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.cacd | CA | 23,817 | 1987-07-02 | 2026-06-29 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.caed | CA | 1,353 | 1987-07-02 | 2026-01-15 | 90% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.cand | CA | 11,511 | 1985-09-20 | 2026-06-29 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.casd | CA | 3,166 | 1986-01-31 | 2026-06-24 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.cod | CO | 3,437 | 1987-07-07 | 2026-06-26 | 85% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ctd | CT | 4,653 | 1985-01-25 | 2026-06-17 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.dcd | DC | 5,858 | 1984-09-13 | 2026-06-30 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ded | DE | 1,156 | 1987-07-02 | 2026-06-25 | 67% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.flmd | FL | 10,679 | 1986-07-17 | 2026-06-30 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.flnd | FL | 1,990 | 1985-01-02 | 2026-06-17 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.flsd | FL | 14,001 | 1985-12-17 | 2026-06-30 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.gamd | GA | 1,284 | 1986-06-25 | 2026-05-28 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.gand | GA | 6,078 | 1985-09-09 | 2026-06-29 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.gasd | GA | 1,004 | 1986-04-21 | 2026-04-17 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.gud | GU | 255 | 1987-07-02 | 2025-02-20 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.hid | HI | 1,552 | 1987-07-29 | 2024-03-27 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.iand | IA | 1,459 | 1986-12-10 | 2026-04-09 | 85% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.iasd | IA | 1,557 | 1987-07-07 | 2026-06-17 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.idd | ID | 1,114 | 1984-10-03 | 2026-06-10 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ilcd | IL | 2,026 | 1987-07-01 | 2026-06-26 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ilnd | IL | 25,011 | 1985-11-12 | 2026-06-30 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ilsd | IL | 1,752 | 1985-03-14 | 2026-03-10 | 84% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.innd | IN | 4,262 | 1984-12-05 | 2026-06-22 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.insd | IN | 4,891 | 1987-07-01 | 2026-06-30 | 99% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ksd | KS | 3,710 | 1986-02-27 | 2026-06-24 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.kyed | KY | 2,051 | 1986-01-31 | 2026-06-22 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.kywd | KY | 2,230 | 1987-07-01 | 2026-06-18 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.laed | LA | 5,458 | 1986-11-26 | 2026-06-29 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.lamd | LA | 693 | 1987-02-17 | 2026-03-30 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.lawd | LA | 2,599 | 1985-07-18 | 2026-04-29 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mad | MA | 5,525 | 1987-07-07 | 2026-05-22 | 89% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mdd | MD | 8,390 | 1987-07-01 | 2026-06-26 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.med | ME | 1,098 | 1987-07-07 | 2026-05-21 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mied | MI | 22,140 | 1986-07-15 | 2026-06-17 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.miwd | MI | 2,864 | 1987-07-01 | 2026-06-25 | 99% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mnd | MN | 4,715 | 1985-08-22 | 2026-06-17 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.moed | MO | 4,958 | 1985-09-17 | 2026-06-26 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mowd | MO | 3,016 | 1985-06-11 | 2026-04-27 | 84% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.msnd | MS | 1,218 | 1987-07-01 | 2026-03-31 | 86% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mssd | MS | 2,508 | 1987-07-02 | 2026-06-10 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.mtd | MT | 1,033 | 1985-12-17 | 2026-06-19 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nced | NC | 2,989 | 1985-03-11 | 2026-03-31 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ncmd | NC | 1,494 | 1985-03-25 | 2024-04-23 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ncwd | NC | 2,187 | 1987-07-06 | 2026-06-30 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ndd | ND | 1,506 | 1987-07-08 | 2026-06-16 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ned | NE | 2,026 | 1987-07-02 | 2026-03-13 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nhd | NH | 828 | 1984-10-31 | 2025-12-11 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.njd | NJ | 17,452 | 1987-07-02 | 2026-06-30 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nmd | NM | 1,613 | 1987-07-01 | 2026-04-20 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nmid | MP | 167 | 1987-11-16 | 2026-01-26 | 87% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nvd | NV | 2,792 | 1985-04-18 | 2026-06-15 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nyed | NY | 20,345 | 1987-07-01 | 2026-06-30 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nynd | NY | 2,153 | 1987-07-08 | 2026-05-18 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nysd | NY | 23,117 | 1984-12-12 | 2026-06-30 | 89% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.nywd | NY | 2,125 | 1985-05-21 | 2026-05-21 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ohnd | OH | 7,433 | 1985-10-15 | 2026-05-29 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ohsd | OH | 4,388 | 1987-07-01 | 2026-06-18 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.oked | OK | 1,104 | 1987-07-02 | 2026-06-29 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.oknd | OK | 1,950 | 1987-07-01 | 2026-02-19 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.okwd | OK | 2,941 | 1987-07-16 | 2026-06-30 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.ord | OR | 3,717 | 1986-07-28 | 2026-06-18 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.paed | PA | 14,540 | 1987-07-01 | 2026-06-22 | 77% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.pamd | PA | 3,807 | 1987-07-02 | 2026-06-16 | 85% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.pawd | PA | 8,652 | 1987-07-02 | 2026-06-26 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.prd | PR | 9,949 | 1985-02-12 | 2026-06-18 | 98% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.rid | RI | 1,245 | 1987-07-08 | 2026-01-14 | 75% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.scd | SC | 4,411 | 1987-07-01 | 2026-06-26 | 92% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.sdd | SD | 689 | 1985-04-01 | 2026-06-30 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.tned | TN | 2,250 | 1985-09-12 | 2026-05-01 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.tnmd | TN | 1,635 | 1985-11-05 | 2026-05-20 | 91% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.tnwd | TN | 1,731 | 1987-07-08 | 2026-04-24 | 86% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.txed | TX | 2,246 | 1985-03-12 | 2026-06-18 | 93% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.txnd | TX | 7,884 | 1986-06-20 | 2026-06-18 | 94% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.txsd | TX | 13,000 | 1985-08-23 | 2026-06-30 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.txwd | TX | 5,464 | 1984-05-03 | 2026-06-25 | 89% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.utd | UT | 2,290 | 1984-10-19 | 2026-05-11 | 90% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.vaed | VA | 7,460 | 1985-04-17 | 2026-06-17 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.vawd | VA | 1,548 | 1987-07-08 | 2026-06-18 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.vid | VI | 724 | 1987-07-03 | 2026-05-29 | 85% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.vtd | VT | 498 | 1984-10-15 | 2026-02-04 | 76% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.waed | WA | 746 | 1987-03-16 | 2025-05-21 | 89% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wawd | WA | 5,040 | 1987-05-22 | 2026-06-30 | 90% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wied | WI | 2,556 | 1985-06-14 | 2026-06-30 | 96% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wiwd | WI | 2,210 | 1987-07-08 | 2026-03-09 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wvnd | WV | 607 | 1987-07-02 | 2026-05-11 | 95% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wvsd | WV | 1,559 | 1985-09-12 | 2025-10-23 | 97% | 0% | 2026-11-23 |
| us.fjc.idb.direct.civil_judgments | us.wyd | WY | 670 | 1987-07-01 | 2026-05-27 | 85% | 0% | 2026-11-23 |

### State and local sources by county

| State | County | FIPS | Source | Court or office | Kind | Legal form | Judgments | Earliest | Latest | With amount | Satisfied | Refreshed | History |
|---|---|---|---|---|---|---|---:|---|---|---:|---:|---|---|
| CT | statewide | 09000 | ct.sots.liens | ct.sots.liens | recorded_judgment_or_lien | recorded_lien | 214 | 2010-09-10 | 2026-11-04 | 0% | 0% | 2026-11-25 | from 1888 (partial) |
| FL | statewide | 12000 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 1 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Alachua County | 12001 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 15 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Baker County | 12003 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Bay County | 12005 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 1 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Bradford County | 12007 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 21 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Brevard County | 12009 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 105 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Broward County | 12011 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 27 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Calhoun County | 12013 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Charlotte County | 12015 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 19 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Citrus County | 12017 | fl.citrus.civil | fl.5th_circuit.citrus.civil | court_judgment | court_judgment | 25,571 | 2006-01-04 | 2026-11-23 | 0% | 0% | 2026-12-05 | start not stated (partial) |
| FL | Citrus County | 12017 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 14 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Clay County | 12019 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 41 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Collier County | 12021 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 16 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Columbia County | 12023 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 115 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | DeSoto County | 12027 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Dixie County | 12029 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 7 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Duval County | 12031 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 57 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Escambia County | 12033 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Flagler County | 12035 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 4 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Franklin County | 12037 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Gadsden County | 12039 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Gilchrist County | 12041 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Glades County | 12043 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 11 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Gulf County | 12045 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hamilton County | 12047 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hardee County | 12049 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 8 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hendry County | 12051 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hernando County | 12053 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 23 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hernando County | 12053 | fl.hernando.or | fl.hernando.or | recorded_judgment_or_lien | recorded_lien | 21,545 | 2024-07-17 | 2026-11-17 | 0% | 0% | 2026-11-23 | start not stated (partial) |
| FL | Highlands County | 12055 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 13 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hillsborough County | 12057 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 142 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Hillsborough County | 12057 | fl.hillsborough.civil.cases | fl.13th_circuit.hillsborough.civil | court_judgment | court_judgment | 37 | 2025-12-03 | 2026-11-05 | 0% | 0% | 2026-12-09 | start not stated (partial) |
| FL | Hillsborough County | 12057 | fl.hillsborough.or | fl.hillsborough.or | recorded_judgment_or_lien | recorded_lien | 18,189 | 2022-09-14 | 2026-11-04 | 0% | 0% | 2026-11-16 | start not stated (partial) |
| FL | Holmes County | 12059 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Indian River County | 12061 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 4 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Jackson County | 12063 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 10 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Jefferson County | 12065 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Lafayette County | 12067 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Lake County | 12069 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 21 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Lee County | 12071 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 77 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Leon County | 12073 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 15 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Levy County | 12075 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 4 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Madison County | 12079 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Manatee County | 12081 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 35 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Marion County | 12083 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 20 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Martin County | 12085 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 12 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Miami-Dade County | 12086 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 376 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Miami-Dade County | 12086 | fl.miami_dade.waste_judgments | fl.miami_dade.waste_judgments | administrative_judgment | administrative_finding | 1,143 | 2026-11-26 | 2026-11-26 | 100% | 0% | 2026-11-26 | current list |
| FL | Monroe County | 12087 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Nassau County | 12089 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Okaloosa County | 12091 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 22 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Okeechobee County | 12093 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 5 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Orange County | 12095 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 5 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Osceola County | 12097 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 24 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Palm Beach County | 12099 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 56 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.broward.circuit | court_judgment | court_judgment | 3 | 2024-10-17 | 2026-03-04 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.hillsborough.circuit | court_judgment | court_judgment | 1 | 2025-01-24 | 2025-01-24 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.lee.circuit | court_judgment | court_judgment | 1 | 2025-07-23 | 2025-07-23 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.miami-dade.circuit | court_judgment | court_judgment | 2 | 2025-06-06 | 2026-03-25 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.miami-dade.county | court_judgment | court_judgment | 1 | 2025-04-02 | 2025-04-02 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.palm_beach.circuit | court_judgment | court_judgment | 12 | 2024-05-28 | 2026-04-10 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Palm Beach County | 12099 | fl.palm_beach.sheriff_writ_sales | fl.palm_beach.county | court_judgment | court_judgment | 6 | 2023-04-24 | 2026-02-12 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| FL | Pasco County | 12101 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 33 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Pinellas County | 12103 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 50 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Polk County | 12105 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 62 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Putnam County | 12107 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 7 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Putnam County | 12107 | fl.putnam.or | fl.putnam.or | recorded_judgment_or_lien | recorded_lien | 9,763 | 2006-01-03 | 2026-11-18 | 46% | 0% | 2026-11-23 | start not stated (partial) |
| FL | St. Johns County | 12109 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 12 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | St. Lucie County | 12111 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 5 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Santa Rosa County | 12113 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 19 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Sarasota County | 12115 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 92 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Seminole County | 12117 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 14 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Sumter County | 12119 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 12 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Suwannee County | 12121 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 10 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Taylor County | 12123 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 3 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Union County | 12125 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 5 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Volusia County | 12127 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 19 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Wakulla County | 12129 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Walton County | 12131 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 16 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| FL | Washington County | 12133 | fl.dor.tax_warrants | fl.dor.tax_warrants | tax_warrant | tax_warrant | 6 | 2026-12-04 | 2026-12-04 | 100% | 0% | 2026-12-09 | current list |
| IA | Polk County | 19153 | ia.polk.sheriff_writs | ia.polk.district | court_judgment | court_judgment | 2,440 | 2026-12-02 | 2026-12-02 | 100% | 0% | 2026-12-02 | start not stated (partial) |
| IL | Cook County | 17031 | il.chicago.doah_judgments | il.chicago.doah_judgments | administrative_judgment | administrative_finding | 407,973 | 2008-01-10 | 2026-11-25 | 100% | 0% | 2026-11-26 | from 2008 |
| IL | Cook County | 17031 | il.chicago.doe_judgments | il.chicago.doe_judgments | administrative_judgment | administrative_finding | 12,648 | 1992-06-30 | 2026-08-31 | 100% | 0% | 2026-11-26 | from 1990 |
| IL | Cook County | 17031 | il.chicago.vacant_building_judgments | il.chicago.vacant_building_judgments | administrative_judgment | administrative_finding | 938 | 2011-01-04 | 2025-08-03 | 17% | 60% | 2026-11-26 | from 2010 |
| LA | Orleans Parish | 22071 | la.nola.code_hearing_judgments | la.nola.code_hearing_judgments | administrative_judgment | administrative_finding | 14,758 | 2009-01-02 | 2026-09-16 | 100% | 0% | 2026-11-26 | from 2005 |
| MI | Wayne County | 26163 | mi.detroit.blight_judgments | mi.detroit.blight_judgments | administrative_judgment | administrative_finding | 587,954 | 2005-01-27 | 2026-11-25 | 62% | 38% | 2026-11-26 | from 2004 |
| NJ | statewide | 34000 | nj.dol.wage_watchlist | nj.dol.wage_watchlist | administrative_judgment | administrative_finding | 1,299 | 2022-06-01 | 2026-06-29 | 100% | 38% | 2026-11-26 | start not stated (partial) |
| NJ | statewide | 34000 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 54 | 2023-09-07 | 2026-07-02 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Atlantic County | 34001 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 9 | 2023-09-07 | 2026-09-04 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Bergen County | 34003 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 30 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Burlington County | 34005 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 10 | 2023-11-03 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Camden County | 34007 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 24 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Cape May County | 34009 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 7 | 2024-06-05 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Cumberland County | 34011 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 2 | 2025-05-05 | 2026-01-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Essex County | 34013 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 47 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Gloucester County | 34015 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 16 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Hudson County | 34017 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 30 | 2023-11-03 | 2026-09-04 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Hunterdon County | 34019 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 2 | 2023-12-05 | 2025-02-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Mercer County | 34021 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 12 | 2023-12-05 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Middlesex County | 34023 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 31 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Monmouth County | 34025 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 21 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Morris County | 34027 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 19 | 2023-09-07 | 2026-08-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Ocean County | 34029 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 28 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Passaic County | 34031 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 32 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Salem County | 34033 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 4 | 2024-08-05 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Somerset County | 34035 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 13 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Sussex County | 34037 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 3 | 2023-09-07 | 2025-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Union County | 34039 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 30 | 2023-09-07 | 2026-11-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NJ | Warren County | 34041 | nj.dol.wall | nj.dol.wall | administrative_judgment | administrative_finding | 2 | 2023-09-07 | 2026-05-05 | 100% | 0% | 2026-11-26 | start not stated (partial) |
| NY | Albany County | 36001 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 109,298 | 2003-08-06 | 2026-11-25 | 100% | 24% | 2026-11-26 | from 1982 |
| NY | Allegany County | 36003 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 624 | 2005-09-08 | 2026-11-25 | 100% | 34% | 2026-11-26 | from 1982 |
| NY | Bronx County | 36005 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 67,785 | 2004-02-19 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | Bronx County | 36005 | ny.nyc.oath.judgments | ny.nyc.oath.judgments | administrative_judgment | administrative_finding | 877,402 | 1987-08-11 | 2026-11-30 | 34% | 0% | 2026-12-06 | from 1987 |
| NY | Broome County | 36007 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 3,072 | 2005-07-18 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | Cattaraugus County | 36009 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,199 | 2002-08-09 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Cayuga County | 36011 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,228 | 2005-07-20 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Chautauqua County | 36013 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 2,001 | 2005-08-25 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Chemung County | 36015 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,466 | 2005-07-18 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | Chenango County | 36017 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 639 | 2005-09-12 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Clinton County | 36019 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,400 | 2005-06-29 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Columbia County | 36021 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,379 | 2003-01-14 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Cortland County | 36023 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 753 | 2005-08-08 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Delaware County | 36025 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 739 | 2005-07-29 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Dutchess County | 36027 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 7,450 | 2005-07-08 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Erie County | 36029 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 19,651 | 2005-07-14 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Essex County | 36031 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 737 | 2005-07-18 | 2026-11-25 | 100% | 33% | 2026-11-26 | from 1982 |
| NY | Franklin County | 36033 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 771 | 2005-07-08 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Fulton County | 36035 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,076 | 2005-06-22 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Genesee County | 36037 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 866 | 2005-06-27 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Greene County | 36039 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,090 | 2005-08-23 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Hamilton County | 36041 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 64 | 2006-01-06 | 2026-11-25 | 100% | 20% | 2026-11-26 | from 1982 |
| NY | Herkimer County | 36043 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 987 | 2005-08-29 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Jefferson County | 36045 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,684 | 2005-07-20 | 2026-11-25 | 100% | 24% | 2026-11-26 | from 1982 |
| NY | Kings County | 36047 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 107,895 | 1983-11-08 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Kings County | 36047 | ny.nyc.oath.judgments | ny.nyc.oath.judgments | administrative_judgment | administrative_finding | 1,126,543 | 1987-11-27 | 2026-11-30 | 31% | 0% | 2026-12-06 | from 1987 |
| NY | Lewis County | 36049 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 256 | 2005-08-31 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | Livingston County | 36051 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 833 | 2005-08-22 | 2026-11-25 | 100% | 31% | 2026-11-26 | from 1982 |
| NY | Madison County | 36053 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,008 | 2005-07-15 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Monroe County | 36055 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 17,469 | 2005-06-16 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Montgomery County | 36057 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,197 | 2005-06-22 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Nassau County | 36059 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 43,053 | 2004-12-08 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | New York County | 36061 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 78,663 | 1986-04-30 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | New York County | 36061 | ny.nyc.oath.judgments | ny.nyc.oath.judgments | administrative_judgment | administrative_finding | 978,111 | 1987-05-19 | 2026-11-30 | 27% | 0% | 2026-12-06 | from 1987 |
| NY | Niagara County | 36063 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 3,995 | 2005-07-25 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Oneida County | 36065 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 4,115 | 2005-08-03 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Onondaga County | 36067 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 9,369 | 2005-07-21 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Ontario County | 36069 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,774 | 2005-05-04 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Orange County | 36071 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 11,775 | 2005-04-27 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Orleans County | 36073 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 614 | 2005-09-19 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Oswego County | 36075 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 2,086 | 2005-07-14 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Otsego County | 36077 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 749 | 2005-06-02 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Putnam County | 36079 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 2,734 | 2005-07-22 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Queens County | 36081 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 85,735 | 2004-08-30 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Queens County | 36081 | ny.nyc.oath.judgments | ny.nyc.oath.judgments | administrative_judgment | administrative_finding | 756,470 | 1987-02-25 | 2026-11-30 | 34% | 0% | 2026-12-06 | from 1987 |
| NY | Rensselaer County | 36083 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 3,581 | 2002-10-04 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Richmond County | 36085 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 15,544 | 2002-12-17 | 2026-11-25 | 100% | 26% | 2026-11-26 | from 1982 |
| NY | Rockland County | 36087 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 10,683 | 2004-02-09 | 2026-11-25 | 100% | 31% | 2026-11-26 | from 1982 |
| NY | St. Lawrence County | 36089 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,394 | 2005-05-24 | 2026-11-25 | 100% | 25% | 2026-11-26 | from 1982 |
| NY | Saratoga County | 36091 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 4,056 | 2004-07-21 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Schenectady County | 36093 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 3,577 | 2005-08-19 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Schoharie County | 36095 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 498 | 2005-09-12 | 2026-11-25 | 100% | 30% | 2026-11-26 | from 1982 |
| NY | Schuyler County | 36097 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 258 | 2005-08-25 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Seneca County | 36099 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 487 | 2005-08-08 | 2026-11-25 | 100% | 24% | 2026-11-26 | from 1982 |
| NY | Steuben County | 36101 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,271 | 2005-08-26 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Suffolk County | 36103 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 45,813 | 1982-08-25 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Sullivan County | 36105 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 2,120 | 2005-03-10 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Tioga County | 36107 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 774 | 2005-07-18 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Tompkins County | 36109 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,349 | 2005-06-20 | 2026-11-25 | 100% | 24% | 2026-11-26 | from 1982 |
| NY | Ulster County | 36111 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 4,354 | 2005-07-25 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Warren County | 36113 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,324 | 2005-07-13 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Washington County | 36115 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,188 | 2005-07-13 | 2026-11-25 | 100% | 24% | 2026-11-26 | from 1982 |
| NY | Wayne County | 36117 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 1,476 | 2005-07-27 | 2026-11-25 | 100% | 27% | 2026-11-26 | from 1982 |
| NY | Westchester County | 36119 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 32,418 | 2005-06-29 | 2026-11-25 | 100% | 29% | 2026-11-26 | from 1982 |
| NY | Wyoming County | 36121 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 482 | 2005-07-27 | 2026-11-25 | 100% | 28% | 2026-11-26 | from 1982 |
| NY | Yates County | 36123 | ny.dtf.tax_warrants | ny.dtf.tax_warrants | tax_warrant | tax_warrant | 284 | 2005-10-11 | 2026-11-25 | 100% | 33% | 2026-11-26 | from 1982 |
| TX | statewide | 48000 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 10 | 2016-08-15 | 2022-07-28 | 90% | 0% | 2026-11-27 | from 2015 |
| TX | Angelina County | 48005 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 4 | 2023-03-02 | 2026-05-06 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Atascosa County | 48013 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-05-04 | 2017-05-04 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Bandera County | 48019 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2018-09-19 | 2020-04-16 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Bell County | 48027 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-08-07 | 2017-08-07 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Bexar County | 48029 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 11 | 2018-01-30 | 2026-06-08 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Brazoria County | 48039 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 5 | 2016-01-22 | 2025-04-02 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Brazos County | 48041 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2025-11-19 | 2025-11-19 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Calhoun County | 48057 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2024-08-21 | 2024-08-21 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Cass County | 48067 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2016-01-28 | 2024-04-18 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Chambers County | 48071 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2018-05-03 | 2021-05-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Cherokee County | 48073 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2025-04-02 | 2025-04-02 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Collin County | 48085 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-01-10 | 2018-01-10 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Colorado County | 48089 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2025-06-06 | 2025-06-06 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Coryell County | 48099 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2025-12-10 | 2025-12-10 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Dallas County | 48113 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 6 | 2016-09-22 | 2024-12-12 | 83% | 0% | 2026-11-27 | from 2015 |
| TX | Deaf Smith County | 48117 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2016-04-06 | 2016-04-06 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Denton County | 48121 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-09-20 | 2017-09-20 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | DeWitt County | 48123 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-10-18 | 2018-10-18 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Dickens County | 48125 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-05-25 | 2022-05-25 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Dimmit County | 48127 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2025-04-16 | 2025-04-16 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Ector County | 48135 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 14 | 2015-10-07 | 2021-07-28 | 93% | 0% | 2026-11-27 | from 2015 |
| TX | Ellis County | 48139 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2019-05-15 | 2019-05-15 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | El Paso County | 48141 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2017-12-02 | 2022-07-13 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Erath County | 48143 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-09-07 | 2021-09-07 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Fort Bend County | 48157 | tx.fort_bend.constable_sales | tx.fort_bend.district.240 | court_judgment | court_judgment | 2 | 2024-11-12 | 2025-11-12 | 100% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Fort Bend County | 48157 | tx.fort_bend.constable_sales | tx.fort_bend.district.400 | court_judgment | court_judgment | 2 | 2026-04-21 | 2026-06-08 | 100% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Fort Bend County | 48157 | tx.fort_bend.constable_sales | tx.fort_bend.district.434 | court_judgment | court_judgment | 1 | 2026-08-07 | 2026-08-07 | 100% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Fort Bend County | 48157 | tx.fort_bend.constable_sales | tx.fort_bend.district.502 | court_judgment | court_judgment | 2 | 2025-03-04 | 2026-07-17 | 100% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Fort Bend County | 48157 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-11-19 | 2018-11-19 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Galveston County | 48167 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-04-15 | 2022-04-15 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Gillespie County | 48171 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2023-06-20 | 2023-06-20 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Gonzales County | 48177 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-01-12 | 2017-01-12 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Grayson County | 48181 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2015-09-29 | 2016-02-05 | 50% | 0% | 2026-11-27 | from 2015 |
| TX | Guadalupe County | 48187 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-06-06 | 2022-06-06 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Hardin County | 48199 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2019-04-11 | 2019-04-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.clerk.rp | tx.harris.clerk.rp | recorded_judgment_or_lien | recorded_lien | 374 | 2026-11-30 | 2026-12-03 | 0% | 0% | 2026-12-06 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.11 | court_judgment | court_judgment | 974 | 2015-01-20 | 2026-11-18 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.113 | court_judgment | court_judgment | 1,055 | 2015-04-20 | 2026-11-05 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.125 | court_judgment | court_judgment | 1,110 | 2015-04-17 | 2026-11-20 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.127 | court_judgment | court_judgment | 1,076 | 2003-12-04 | 2026-11-06 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.129 | court_judgment | court_judgment | 1,113 | 2015-03-13 | 2026-11-16 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.133 | court_judgment | court_judgment | 1,065 | 2015-07-01 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.151 | court_judgment | court_judgment | 1,161 | 2015-02-18 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.152 | court_judgment | court_judgment | 870 | 2015-06-05 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.157 | court_judgment | court_judgment | 1,142 | 2009-10-03 | 2026-11-05 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.164 | court_judgment | court_judgment | 914 | 2010-08-18 | 2026-11-12 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.165 | court_judgment | court_judgment | 1,074 | 2015-03-24 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.189 | court_judgment | court_judgment | 1,095 | 2015-04-23 | 2026-11-16 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.190 | court_judgment | court_judgment | 987 | 1984-04-18 | 2026-11-11 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.215 | court_judgment | court_judgment | 1,108 | 2015-03-23 | 2026-11-16 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.234 | court_judgment | court_judgment | 1,058 | 2015-03-04 | 2026-11-17 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.246 | court_judgment | court_judgment | 1 | 2015-12-04 | 2015-12-04 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.269 | court_judgment | court_judgment | 1,195 | 2002-05-14 | 2026-11-21 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.270 | court_judgment | court_judgment | 903 | 2011-10-31 | 2026-10-26 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.281 | court_judgment | court_judgment | 1,079 | 2015-04-08 | 2026-11-17 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.295 | court_judgment | court_judgment | 1,085 | 2015-03-27 | 2026-11-20 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.312 | court_judgment | court_judgment | 1 | 2025-07-22 | 2025-07-22 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.333 | court_judgment | court_judgment | 1,073 | 2015-04-08 | 2026-11-20 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.334 | court_judgment | court_judgment | 1,134 | 2008-05-12 | 2026-11-16 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.513 | court_judgment | court_judgment | 13 | 2024-09-26 | 2026-11-22 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.514 | court_judgment | court_judgment | 28 | 2019-01-22 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.515 | court_judgment | court_judgment | 18 | 2025-12-02 | 2026-11-23 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.516 | court_judgment | court_judgment | 27 | 2015-05-18 | 2026-11-11 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.517 | court_judgment | court_judgment | 24 | 2019-12-23 | 2026-11-12 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.55 | court_judgment | court_judgment | 1,013 | 2011-11-14 | 2026-10-29 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.61 | court_judgment | court_judgment | 1,157 | 2012-03-29 | 2026-11-09 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.district.civil_judgments | tx.harris.district.80 | court_judgment | court_judgment | 1,094 | 2007-06-29 | 2026-10-28 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.1-1 | court_judgment | court_judgment | 45,563 | 2016-12-02 | 2026-12-08 | 91% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.1-2 | court_judgment | court_judgment | 35,181 | 2016-12-05 | 2026-12-08 | 96% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.2-1 | court_judgment | court_judgment | 23,753 | 2016-12-06 | 2026-12-08 | 92% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.2-2 | court_judgment | court_judgment | 21,478 | 2016-12-13 | 2026-12-08 | 97% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.3-1 | court_judgment | court_judgment | 39,785 | 2016-12-01 | 2026-12-08 | 93% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.3-2 | court_judgment | court_judgment | 15,554 | 2016-12-07 | 2026-12-03 | 99% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.4-1 | court_judgment | court_judgment | 100,971 | 2016-12-06 | 2026-12-08 | 98% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.4-2 | court_judgment | court_judgment | 48,890 | 2016-12-02 | 2026-12-08 | 97% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.5-1 | court_judgment | court_judgment | 89,371 | 2016-12-01 | 2026-12-08 | 97% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.5-2 | court_judgment | court_judgment | 89,036 | 2016-12-05 | 2026-12-08 | 97% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.6-1 | court_judgment | court_judgment | 9,476 | 2016-12-13 | 2026-12-08 | 86% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.6-2 | court_judgment | court_judgment | 6,057 | 2016-12-05 | 2026-12-07 | 93% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.7-1 | court_judgment | court_judgment | 29,932 | 2016-12-01 | 2026-12-08 | 92% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.7-2 | court_judgment | court_judgment | 28,689 | 2016-12-06 | 2026-12-08 | 74% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.8-1 | court_judgment | court_judgment | 35,562 | 2016-12-01 | 2026-12-08 | 95% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.civil_judgments | tx.harris.jp.8-2 | court_judgment | court_judgment | 6,683 | 2016-12-05 | 2026-12-03 | 95% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.jp.judgments | tx.harris.jp.judgments | court_judgment | court_judgment | 858,649 | 2010-01-01 | 2026-12-09 | 100% | 0% | 2026-12-09 | start not stated (partial) |
| TX | Harris County | 48201 | tx.harris.tax_judgments | tx.harris.tax_judgments | court_judgment | court_judgment | 1,934 | 2006-08-30 | 2026-04-17 | 100% | 5% | 2026-11-27 | from 2000 |
| TX | Harris County | 48201 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 85 | 2015-09-11 | 2026-08-26 | 99% | 0% | 2026-11-27 | from 2015 |
| TX | Henderson County | 48213 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2015-12-09 | 2023-03-27 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Hidalgo County | 48215 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 7 | 2016-07-14 | 2025-12-10 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Hopkins County | 48223 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2017-05-05 | 2017-11-27 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Houston County | 48225 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2020-05-12 | 2020-05-12 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Hunt County | 48231 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2017-02-01 | 2020-08-27 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Jack County | 48237 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2019-04-08 | 2019-07-29 | 50% | 0% | 2026-11-27 | from 2015 |
| TX | Jefferson County | 48245 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 7 | 2015-11-17 | 2026-02-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Jim Wells County | 48249 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2016-02-01 | 2026-03-25 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Karnes County | 48255 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-08-08 | 2018-08-08 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Kaufman County | 48257 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2016-06-09 | 2018-01-31 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Knox County | 48275 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-06-05 | 2021-06-05 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Lamar County | 48277 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-11-22 | 2017-11-22 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Lampasas County | 48281 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-07-21 | 2018-07-21 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Lavaca County | 48285 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2019-04-30 | 2019-04-30 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Leon County | 48289 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-06-14 | 2018-06-14 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Liberty County | 48291 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2023-11-01 | 2023-11-01 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Limestone County | 48293 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-09-14 | 2017-09-14 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Live Oak County | 48297 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-12-12 | 2018-12-12 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Lubbock County | 48303 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2018-05-03 | 2021-09-24 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | McCulloch County | 48307 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-06-14 | 2021-06-14 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | McLennan County | 48309 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2017-04-12 | 2019-11-21 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Medina County | 48325 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-09-12 | 2022-09-12 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Menard County | 48327 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-07-18 | 2022-07-18 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Midland County | 48329 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2016-07-15 | 2016-07-15 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Montague County | 48337 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2019-01-11 | 2019-01-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Montgomery County | 48339 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2021-05-11 | 2025-10-01 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Nacogdoches County | 48347 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2016-07-19 | 2016-07-19 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Navarro County | 48349 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-11-29 | 2021-11-29 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Nolan County | 48353 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2024-12-19 | 2024-12-19 | 0% | 0% | 2026-11-27 | from 2015 |
| TX | Nueces County | 48355 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 4 | 2018-11-19 | 2025-09-10 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Ochiltree County | 48357 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-12-27 | 2017-12-27 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Panola County | 48365 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2020-09-30 | 2020-09-30 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Parker County | 48367 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2019-11-14 | 2019-11-14 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Polk County | 48373 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2017-11-07 | 2024-02-01 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Rains County | 48379 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-03-07 | 2017-03-07 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Rusk County | 48401 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2015-12-08 | 2015-12-08 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Sabine County | 48403 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2016-11-02 | 2016-11-02 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | San Patricio County | 48409 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-01-11 | 2022-01-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Smith County | 48423 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2019-09-16 | 2023-01-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.dallas.district | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.141 | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.153 | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.17 | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.236 | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.342 | court_judgment | court_judgment | 1 | 2026-11-03 | 2026-11-03 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.348 | court_judgment | court_judgment | 2 | 2026-11-03 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.352 | court_judgment | court_judgment | 2 | 2026-11-03 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.67 | court_judgment | court_judgment | 2 | 2026-11-03 | 2026-11-03 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.district.96 | court_judgment | court_judgment | 1 | 2026-12-01 | 2026-12-01 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.jp.1 | court_judgment | court_judgment | 1 | 2026-11-03 | 2026-11-03 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tarrant.constable3_writ_sales | tx.tarrant.unknown_court | court_judgment | court_judgment | 1 | 2026-11-03 | 2026-11-03 | 0% | 0% | 2026-12-03 | start not stated (partial) |
| TX | Tarrant County | 48439 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2023-01-05 | 2023-01-05 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Tom Green County | 48451 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 3 | 2016-05-23 | 2022-04-25 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Travis County | 48453 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 6 | 2015-11-06 | 2024-03-26 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Trinity County | 48455 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2016-09-02 | 2016-09-02 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Tyler County | 48457 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-10-18 | 2018-10-18 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Uvalde County | 48463 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2017-09-11 | 2017-09-11 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Van Zandt County | 48467 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-12-29 | 2021-12-29 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Victoria County | 48469 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 2 | 2017-01-23 | 2018-05-30 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Waller County | 48473 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2025-02-26 | 2025-02-26 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Webb County | 48479 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-02-13 | 2018-02-13 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Wharton County | 48481 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2018-01-10 | 2018-01-10 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Wichita County | 48485 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2021-11-17 | 2021-11-17 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Williamson County | 48491 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 1 | 2022-11-29 | 2022-11-29 | 100% | 0% | 2026-11-27 | from 2015 |
| TX | Wise County | 48497 | tx.tceq.civil_judgments | tx.tceq.civil_judgments | court_judgment | court_judgment | 4 | 2016-11-09 | 2026-07-08 | 100% | 0% | 2026-11-27 | from 2015 |

### Loaded, but holding no judgments

Listed with a judgment kind and loaded, but no row is a judgment (in a mixed recorder
index only JUDGMENT_LIEN and ABSTRACT_OF_JUDGMENT count). Most common doc types:

- ny.nyc.acris.personal: TAX_LIEN_FEDERAL (FL), RELEASE (RFL), STATUTORY_LIEN (FTL), EXTENSION (CNFL)
- ny.nyc.acris.real: MORTGAGE (MTGE), DEED (DEED), RELEASE (SAT), ASSIGNMENT (ASST)

## Every judgment source

al.dekalb.recorder_index, al.shelby.recorder_index, az.cochise.recorder_index, az.gila.recorder_index, az.graham.recorder_index, az.greenlee.recorder_index, az.yuma.recorder_index, ca.calaveras.recorder_index, ca.del_norte.recorder_index, ca.humboldt.recorder_index, ca.inyo.recorder_index, ca.lake.recorder_index, ca.lassen.recorder_index, ca.modoc.recorder_index, ca.nevada.recorder_index, ca.orange.recorder_index, ca.san_benito.recorder_index, ca.san_luis_obispo.recorder_index, ca.san_mateo.recorder_index, ca.siskiyou.recorder_index, ca.stanislaus.recorder_index, ca.trinity.recorder_index, co.costilla.recorder_index, co.eagle.recorder_index, co.garfield.recorder_index, co.grand.recorder_index, co.montrose.recorder_index, co.ouray.recorder_index, co.rio_grande.recorder_index, co.san_miguel.recorder_index, ct.sots.liens, de.newcastle.recorder_index, de.sussex.recorder_index, fl.brevard.recorder_index, fl.citrus.civil, fl.dor.tax_warrants, fl.duval.recorder_index, fl.duval.sheriff_writ_sales, fl.gadsden.recorder_index, fl.hernando.or, fl.highlands.recorder_index, fl.hillsborough.civil.cases, fl.hillsborough.garnishment, fl.hillsborough.or, fl.indian_river.recorder_index, fl.martin.recorder_index, fl.miami_dade.waste_judgments, fl.okaloosa.recorder_index, fl.okeechobee.recorder_index, fl.osceola.recorder_index, fl.palm_beach.sheriff_writ_sales, fl.putnam.or, fl.santa_rosa.recorder_index, fl.volusia.recorder_index, fl.wakulla.recorder_index, fl.walton.recorder_index, ga.clayton.court_judgments, ga.columbia.court_judgments, ga.dougherty.magistrate_judgments, ga.dougherty.recorder_index, ga.magistrate.civil_judgments, ga.muscogee.recorder_index, ga.newton.recorder_index, ga.oconee.magistrate_judgments, ga.richmond.civil_judgments, ia.cerro_gordo.recorder_index, ia.hamilton.recorder_index, ia.polk.sheriff_writs, id.ada.recorder_index, id.blaine.recorder_index, id.bonneville.recorder_index, id.payette.recorder_index, id.teton.recorder_index, id.valley.recorder_index, id.washington.recorder_index, il.chicago.doah_judgments, il.chicago.doe_judgments, il.chicago.vacant_building_judgments, in.hamilton.judgment_dockets, ks.reno.recorder_index, ky.fayette.recorder_daily_notebook, ky.fayette.recorder_index, ky.henderson.recorder_index, la.nola.code_hearing_judgments, ma.bristol_north.recorder_liens, mi.detroit.blight_judgments, mi.muskegon.recorder_index, mi.wexford.recorder_index, mn.mille_lacs.recorder_index, ms.copiah.recorder_index, ms.desoto.recorder_index, ms.lowndes.recorder_index, ms.madison.recorder_index, ms.marion.recorder_index, mt.gallatin.recorder_index, mt.glacier.recorder_index, mt.golden_valley.recorder_index, mt.lake.recorder_index, mt.lincoln.recorder_index, mt.missoula.recorder_index, nc.avery.recorder_index, nc.columbus.recorder_index, nc.forsyth.recorder_index, nc.mcdowell.recorder_index, nc.orange.recorder_index, nc.robeson.recorder_index, nc.surry.recorder_index, nc.transylvania.recorder_index, nc.yancey.recorder_index, ne.adams.recorder_index, ne.antelope.recorder_index, ne.banner.recorder_index, ne.boone.recorder_index, ne.box_butte.recorder_index, ne.boyd.recorder_index, ne.brown.recorder_index, ne.burt.recorder_index, ne.butler.recorder_index, ne.cass.recorder_index, ne.cedar.recorder_index, ne.chase.recorder_index, ne.clay.recorder_index, ne.colfax.recorder_index, ne.cuming.recorder_index, ne.dakota.recorder_index, ne.dawes.recorder_index, ne.dawson.recorder_index, ne.fillmore.recorder_index, ne.frontier.recorder_index, ne.furnas.recorder_index, ne.gage.recorder_index, ne.garden.recorder_index, ne.garfield.recorder_index, ne.gosper.recorder_index, ne.greeley.recorder_index, ne.hall.recorder_index, ne.hamilton.recorder_index, ne.harlan.recorder_index, ne.hitchcock.recorder_index, ne.howard.recorder_index, ne.jefferson.recorder_index, ne.johnson.recorder_index, ne.kearney.recorder_index, ne.keith.recorder_index, ne.knox.recorder_index, ne.lancaster.recorder_index, ne.madison.recorder_index, ne.merrick.recorder_index, ne.nance.recorder_index, ne.nemaha.recorder_index, ne.nuckolls.recorder_index, ne.pawnee.recorder_index, ne.perkins.recorder_index, ne.phelps.recorder_index, ne.pierce.recorder_index, ne.platte.recorder_index, ne.red_willow.recorder_index, ne.rock.recorder_index, ne.saline.recorder_index, ne.saunders.recorder_index, ne.scotts_bluff.recorder_index, ne.seward.recorder_index, ne.sioux.recorder_index, ne.stanton.recorder_index, ne.thayer.recorder_index, ne.thurston.recorder_index, ne.valley.recorder_index, ne.washington.recorder_index, ne.wayne.recorder_index, ne.webster.recorder_index, ne.york.recorder_index, nh.merrimack.recorder_index, nj.burlington.recorder_index, nj.dol.wage_watchlist, nj.dol.wall, nj.hudson.recorder_index, nj.monmouth.recorder_index, nj.salem.recorder_index, nj.taxation.top_debtors_business, nj.taxation.top_debtors_individual, nj.union.recorder_index, nm.hidalgo.recorder_index, nm.otero.recorder_index, nm.rio_arriba.recorder_index, nv.churchill.recorder_index, nv.clark.justice_civil_judgments, nv.elko.recorder_index, nv.esmeralda.recorder_index, nv.humboldt.recorder_index, nv.lyon.recorder_index, nv.nye.recorder_index, ny.dtf.tax_warrants, ny.dutchess.clerk_index, ny.erie.clerk_index, ny.nyc.acris.personal, ny.nyc.acris.real, ny.nyc.oath.judgments, ny.orleans.recorder_index, ny.wayne.recorder_index, ny.westchester.civil_judgments, ny.westchester.clerk_index, oh.adams.recorder_index, oh.allen.judgment_liens, oh.auglaize.judgment_liens, oh.auglaize.municipal_civil_judgments, oh.butler_area1.county_civil_judgments, oh.butler_area2.county_civil_judgments, oh.butler_area3.county_civil_judgments, oh.cambridge.municipal_civil_judgments, oh.columbiana.judgment_liens, oh.columbiana.municipal_civil_judgments, oh.coshocton.municipal_civil_judgments, oh.crawford.judgment_liens, oh.crawford.recorder_index, oh.delaware.recorder_index, oh.gallia.recorder_index, oh.gallipolis.municipal_civil_judgments, oh.hamilton.recorder_index, oh.hancock.judgment_liens, oh.hillsboro.municipal_civil_judgments, oh.knox.recorder_index, oh.lebanon.municipal_civil_judgments, oh.lucas.recorder_index, oh.meigs.judgment_liens, oh.meigs.recorder_index, oh.noble.county_civil_judgments, oh.noble.recorder_index, oh.perrysburg.municipal_civil_judgments, oh.portsmouth.municipal_civil_judgments, oh.rocky_river.municipal_civil_judgments, oh.sandusky.county_civil_judgments, oh.sandusky.judgment_liens, oh.south_euclid.municipal_civil_judgments, oh.trumbull.recorder_index, oh.union.recorder_index, oh.warren.county_civil_judgments, oh.warren.judgment_liens, oh.washington.judgment_liens, oh.wayne.judgment_liens, oh.wayne.municipal_civil_judgments, ok.canadian.recorder_index, ok.cleveland.recorder_index, ok.oklahoma.recorder_index, or.benton.recorder_index, or.clatsop.recorder_index, or.harney.recorder_index, or.klamath.recorder_index, or.lincoln.recorder_index, or.malheur.recorder_index, or.polk.recorder_index, or.tillamook.recorder_index, or.umatilla.recorder_index, or.wasco.recorder_index, or.wheeler.recorder_index, or.yamhill.recorder_index, pa.beaver.recorder_index, pa.bradford.civil_judgments, pa.butler.civil_judgments, pa.butler.recorder_index, pa.cambria.recorder_index, pa.centre.civil_judgments, pa.cumberland.civil_judgments, pa.dauphin.civil_judgments, pa.dauphin.recorder_index, pa.greene.civil_judgments, pa.indiana.civil_judgments, pa.lackawanna.civil_judgments, pa.lackawanna.recorder_index, pa.lancaster.civil_judgments, pa.lancaster.recorder_index, pa.lebanon.civil_judgments, pa.lycoming.civil_judgments, pa.montgomery.civil_judgments, pa.northampton.civil_judgments, pa.northampton.suit_judgments, pa.washington.civil_judgments, pa.wayne.civil_judgments, pa.york.civil_judgments, ri.cumberland.recorder_index, sc.greenwood.recorder_index, sc.horry.recorder_index, sc.marlboro.recorder_index, sc.pickens.recorder_index, tn.davidson.circuit_judgments, tn.shelby.recorder_index, tx.andrews.recorder_index, tx.angelina.district_civil_judgments, tx.aransas.recorder_index, tx.burnet.recorder_index, tx.calhoun.district_civil_judgments, tx.calhoun.recorder_index, tx.camp.recorder_index, tx.carson.recorder_index, tx.colorado.recorder_index, tx.comanche.recorder_index, tx.coryell.recorder_index, tx.dallam.recorder_index, tx.dallas.county_civil_judgments, tx.delta.recorder_index, tx.denton.county_civil_judgments, tx.denton.jp_civil_judgments, tx.donley.recorder_index, tx.ector.recorder_index, tx.falls.recorder_index, tx.fayette.recorder_index, tx.fort_bend.constable_sales, tx.hardeman.recorder_index, tx.harris.clerk.rp, tx.harris.district.civil_judgments, tx.harris.jp.civil_judgments, tx.harris.jp.judgments, tx.harris.tax_judgments, tx.kaufman.recorder_index, tx.lamar.recorder_index, tx.lampasas.recorder_index, tx.lavaca.recorder_index, tx.llano.recorder_index, tx.lubbock.recorder_index, tx.mclennan.recorder_index, tx.mills.recorder_index, tx.mitchell.recorder_index, tx.montgomery.district_civil_judgments, tx.navarro.recorder_index, tx.palo_pinto.recorder_index, tx.potter.recorder_index, tx.randall.recorder_index, tx.rockwall.recorder_index, tx.somervell.recorder_index, tx.tarrant.constable3_writ_sales, tx.tarrant.county_civil_judgments, tx.taylor.recorder_index, tx.tceq.civil_judgments, tx.tom_green.recorder_index, tx.travis.jp_civil_judgments, tx.washington.recorder_index, tx.wichita.recorder_index, tx.williamson.jp_civil_judgments, tx.williamson.recorder_index, tx.winkler.recorder_index, tx.wise.civil_judgments, tx.wood.recorder_index, us.courtlistener.dockets, us.epa.echo.judicial_cases, us.fjc.idb.civil_judgments, us.fjc.idb.direct.civil_judgments, ut.courts.judgment_documents, ut.courts.tax_liens, ut.courts.weekly_judgments, ut.juab.recorder_index, ut.sanpete.recorder_index, ut.utah.recorder_index, ut.washington.recorder_index, wa.adams.archive_land_records, wa.benton.archive_land_records, wa.chelan.recorder_index, wa.clallam.archive_land_records, wa.clark.archive_land_records, wa.courts.superior_judgments, wa.cowlitz.recorder_index, wa.douglas.recorder_index, wa.franklin.archive_land_records, wa.garfield.recorder_index, wa.grays_harbor.archive_land_records, wa.island.archive_land_records, wa.jefferson.archive_land_records, wa.klickitat.archive_land_records, wa.lewis.archive_land_records, wa.lincoln.recorder_index, wa.mason.archive_land_records, wa.okanogan.archive_land_records, wa.pacific.archive_land_records, wa.pend_oreille.recorder_index, wa.pierce.archive_land_records, wa.snohomish.archive_land_records, wa.spokane.archive_land_records, wa.thurston.archive_land_records, wa.wahkiakum.recorder_index, wa.walla_walla.archive_land_records, wa.whatcom.archive_land_records, wa.whatcom.recorder_index, wa.whitman.archive_land_records, wv.boone.recorder_index, wv.brooke.recorder_index, wv.cabell.recorder_index, wv.doddridge.recorder_index, wv.fayette.recorder_index, wv.gilmer.recorder_index, wv.grant.recorder_index, wv.greenbrier.recorder_index, wv.hancock.recorder_index, wv.jefferson.recorder_index, wv.lewis.recorder_index, wv.lincoln.recorder_index, wv.logan.recorder_index, wv.marion.recorder_index, wv.marshall.recorder_index, wv.mason.recorder_index, wv.mineral.recorder_index, wv.mingo.recorder_index, wv.nicholas.recorder_index, wv.ohio.recorder_index, wv.pendleton.recorder_index, wv.pleasants.recorder_index, wv.pocahontas.recorder_index, wv.preston.recorder_index, wv.randolph.recorder_index, wv.ritchie.recorder_index, wv.roane.recorder_index, wv.summers.recorder_index, wv.taylor.recorder_index, wv.tucker.recorder_index, wv.tyler.recorder_index, wv.wayne.recorder_index, wv.wirt.recorder_index, wv.wood.recorder_index
