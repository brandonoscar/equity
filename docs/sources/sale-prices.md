# Sale prices and transfer-tax records: coverage by state

Checked 2026-12-10 (batches 1 and 2 of the property-context loop). Counts and source ids only; no
names. Row counts are as published on the date in each source's config (the publisher's own
count, or a live fetch where marked); they are not lake counts.

Every source below loads a sale as a `DEED` instrument (`LAND_CONTRACT` where the record says
so) with the price as `consideration`, linked to the parcel key of that state's parcel layer.
A match run that lists the source under `deeds` (`equity.matching.resolve.STATES`) reads it
for the transfer facts (`derived_fact`: `deed_consideration`, `deed_days_after_judgment`, ...)
and writes each one-lot deed's price on an auto-matched parcel as a `value_estimates` row with
basis `sale` (`SALE_VALUE_SQL`). Prices are stored as the record prints them, nominal amounts
included; screening them is a search (`rules.yaml` `nominal_consideration_max`).

"Every sale" sources hold the history of transfers; "latest sale" sources hold one sale per
parcel (the one the assessor roll carries), so an earlier sale is not in them.

## Coverage table

| State | Source id | Scope | Kind | Years | Rows (as published) | Parties | Read by run |
|---|---|---|---|---|---|---|---|
| AL | `al.houston.last_deed` | Houston County | latest sale | as the roll | not counted | seller, owner | `AL` |
| AL | `al.lauderdale.last_deed` | Lauderdale County | latest sale | as the roll | not counted | seller, owner | `AL` |
| AZ | `az.santa_cruz.property_sales` | Santa Cruz County (Nogales) | every sale, one row per parcel and document | 1930 on | 101,485 (61,794 with a price) | none (the county's name columns hold one repeated value) | `AZ-COUNTIES` |
| AZ | `az.maricopa.last_sale` (new) | Maricopa County | latest deed and sale | DEED_DATE, all years | 1,760,318 deeds, 871,170 with a price | none | `AZ-MARICOPA` |
| AZ | `az.coconino.property_sales` (batch 5) | Coconino County | assessor recent sales (validity code) | 2025-01 to 2026-11 | 4,612 | none | not read yet |
| AZ | `az.mohave.affidavit_sales` | Mohave County | every sale with an affidavit of value (month) | 2016-12-11 on | 119,872 | none | not read yet |
| CO | `co.statewide.last_sale` (new) | 22 of the 44 public counties send a sale | latest sale | all years | 1,414,187 dated sales | none | `CO` |
| CO | `co.adams.property_sales` | Adams County | every sale | 1901 on | 770,885 | seller, buyer | `CO` |
| CO | `co.denver.property_sales` | Denver | every sale | 2010 on | 315,528 | seller, buyer | `CO` |
| CO | `co.douglas.property_sales` | Douglas County | every sale | all years | 686,995 | seller, buyer | `CO` |
| CO | `co.saguache.property_sales` | Saguache County | every sale | 2022 on | 3,591 (2,206 priced) | seller, buyer | `CO` |
| CO | `co.boulder.recorded_documents` | Boulder County | every document tied to an account (deed codes with a plain meaning read as DEED, the rest OTHER) | 1901 on | 756,379 rows (390,050 priced) | none | `CO` |
| CO | `co.san_miguel.sales_documents` | San Miguel County | every deed | 1920 on | 38,052 documents, 22,831 priced | seller, buyer | `CO` |
| CO | `co.washington.property_sales` | Washington County | every document in the assessor's history | 2016-12-11 on | 6,922 | seller, buyer | `CO` |
| CO | `co.weld.property_sales` | Weld County | every sale | 2010 on | 244,141 | seller, buyer | `CO` |
| CO | `co.cheyenne.account_sales` (batch 3) | Cheyenne County | every sale | all years | 28,065 | seller, buyer | not read yet |
| CO | `co.arapahoe.assessor_sales` (batch 6) | Arapahoe County | assessor sales of the 2023 and 2025 reappraisals (qualified flag), 2 layers | 2020-07 to 2024-06 | 30,328 + 18,567 | none | not read yet |
| CO | `co.gunnison.property_sales` | Gunnison County | every sale | 2016-12-11 on | 19,691 | seller, buyer | not read yet |
| CO | `co.boulder.recent_sales` | Boulder County | every sale with a price | 2022 on | 18,019 | seller, buyer | not read yet |
| CO | `co.mesa.last_sale` | Mesa County | latest sale | 2016-12-11 on | 35,564 | seller, buyer | not read yet |
| CO | `co.el_paso.last_sale` | El Paso County | latest sale | 2016-12-11 on | 186,144 | none | not read yet |
| CO | `co.el_paso.recent_sales` | El Paso County | every sale, last 3 months | 2026-09 on | 3,922 | none | not read yet |
| CO | `co.el_paso.valuation_sales` | El Paso County | sales used for the 2025 reappraisal | 2022-07 to 2024-06 | 24,524 | none | not read yet |
| CO | `co.teller.property_sales` | Teller County | every sale | 2022 on | 7,091 | none | not read yet |
| CO | `co.delta.valuation_sales` | Delta County | sales used for the 2025 reappraisal | 2022-01 to 2024-06 | 924 | none | not read yet |
| CT | `ct.cama.sales` | statewide (169 towns) | latest sale | all years | 1,359,259 parcels | seller, buyer | `CT` |
| CT | `ct.cama.prior_sales` (batch 7) | statewide (169 towns) | the sale before the latest (book/page) | all years | 918,597 parcels with a dated prior sale that differs from the latest | none | not read yet |
| DC | `dc.otr.property_sales` | District | every sale (CAMA history) | all years | 423,969 | none | `DC` |
| DE | `de.new_castle.property_sales` (batch 5) | New Castle County | residential sales (deed book/page), 15 yearly layers | 1982-84, 2013 to 2026 | 111,117 | none | not read yet |
| FL | `fl.dor.sdf` | statewide (67 counties) | every sale in the roll year | current roll | not counted | none | `FL` |
| FL | `fl.franklin.property_sales` | Franklin County | every sale | 2016-12-11 on | 18,669 | seller, buyer | `FL` |
| FL | `fl.hillsborough.or`, `fl.hernando.or`, `fl.putnam.or` | 3 counties | recorder index | per config | not counted | grantor, grantee | `FL` |
| FL | `fl.orange.property_sales` | Orange County (Orlando) | every sale, one row per parcel | 2022 on | 218,688 (136,709 above $100) | seller, buyer | `FL` |
| IA | `ia.butler.last_sale` | Butler County (2026-06) | latest sale | 2024-01 to 2026-05 | 2,277 | none | not read (the layer names no owner) |
| IA | `ia.clinton.last_sale` | Clinton County, part (copy of 2024) | latest sale | 2016-12 to 2024-11 | 5,727 | none | not read (dated copy) |
| IA | `ia.johnson.iowa_city_sales` | Iowa City | every listed sale | most from 1995 on | 37,283 (34,689 sales, one row per parcel) | sellers, buyers | `IA` |
| IA | `ia.warren.last_sale` | Warren County (copy of 2023-05) | latest sale | 2016-12 to 2023-05 | 15,800 | none | not read (no run has a Warren owner layer) |
| IA | `ia.wayne.last_sale` | Wayne County (copy of 2024-01) | latest sale | 2016-12 to 2024-01 | 6,203 | none | not read (no run has a Wayne owner layer) |
| ID | `id.bear_lake.property_transfers` | Bear Lake County | every transfer | most from 2000 on | 32,652 (718 priced) | seller, buyer | `ID` |
| IL | `il.cook.sales` | Cook County | every sale | 1971 on | 2.69M | seller, buyer | `IL-COOK` |
| IL | `il.dekalb.parcel_sales` | DeKalb County | every sale | 2023 to 2026-09 | 3,518 | none | not read (`il.ptax.transfers` carries the same sales with names) |
| IL | `il.ptax.transfers` | statewide | every deed (PTAX-203) | 2014 on | not counted | seller, buyer | `IL-COOK`, `IL-COUNTIES` |
| FL | `fl.hillsborough.property_sales` (batch 3) | Hillsborough County | each parcel's latest sale in the year (5 yearly layers) | 2022 to 2026 | 37,313 + 34,838 + 37,275 + 41,353 + 33,532 | none (OWNER is the current owner) | not read yet |
| IA | `ia.pottawattamie.assessor_sales` (batch 4) | Pottawattamie County | assessor sales (recording number) | to 2026-11 | 16,255 | none | not read yet |
| IL | `il.whiteside.parcel_sales` (batch 4) | Whiteside County | every sale (document number) | 2023-11 to 2026-10 | 2,260 | none (published empty) | not read yet |
| IL | `il.morgan.sales_info` (batch 6) | Morgan County | every assessor sale (document number), 14 yearly layers | 2013 to 2026-12 | 11,982 | none | not read yet |
| IL | `il.stclair.parcel_sales` (batch 6) | St. Clair County | assessor sales (document number, sale type, valid flag) | 2021-07 to 2026-04 | 25,709 | none | not read yet |
| IN | `in.dlgf.sales_disclosures` | statewide | every sale (SDF) | 2008 on | about 3.5M forms | seller, buyer | `IN` (record_owners) |
| IN | `in.st_joseph.transfer_history` | St. Joseph County | every transfer | per config | 473,210 | seller, buyer | `IN`, `IN-STJOSEPH` |
| MA | `ma.statewide.last_sale` (new) | statewide (351 towns) | latest sale | all years | 2,183,537 with a price | none | `MA` |
| MD | `md.sdat.transfers_1`, `_2`, `_3` | statewide | three latest transfers per account | 1950 on | 2.43M accounts | seller | `MD-BALTIMORE`, `MD-COUNTIES` |
| MI | `mi.detroit.property_sales` | Detroit | every sale | 2011 on | 545,455 | seller, buyer | `MI-DETROIT` |
| MI | `mi.sault_ste_marie.transfers_1`, `_2`, `_3` | Sault Ste. Marie (Chippewa County) | latest three sales, one source each | 1931 on | 5,411; 3,977; 2,667 | seller, buyer | `MI-COUNTIES` |
| MN | `mn.statewide.last_sale` (new) | 60 of 87 counties (open-data opt-in) | latest sale | all years | 1,020,097 dated, 970,668 priced | none | `MN` |
| NC | `nc.statewide.last_sale` | 28 counties of `nc.statewide.parcels` | latest sale | all years | 2,125,897 dated, no prices, deed book/page | none | `NC` |
| NC | `nc.statewide.last_sale_text` | 21 more counties, date sent as text | latest sale | all years | no prices, deed book/page | none | `NC` |
| MN | `mn.grant.parcel_sales`, `mn.isanti.parcel_sales`, `mn.polk.parcel_sales` | 3 counties | every sale | per config | 7,260; 38,323; 26,223 | seller, buyer | `MN` |
| MN | `mn.wright.parcel_sales` (batch 3) | Wright County | sales (eCRV number) | 1900 to 2026-10 | 56,421 | seller, buyer | not read yet |
| MN | `mn.mower.comparable_sales` (batch 4) | Mower County | assessor sales (recording and eCRV numbers) | to 2026-12 | 29,736 | none | not read yet |
| MN | `mn.clay.parcel_sales` (batch 5) | Clay County | assessor sales (deed type) | 1988-07 to 2026-09 | 18,257 | seller, buyer | not read yet |
| MN | `mn.minneapolis.property_sales` (+ 3 archive layers) | Minneapolis | every sale (eCRV) | 2002-2017, 2021-2025 | 38,566 + 82,357 | seller, buyer | `MN` |
| MN | `mn.moorhead.property_sales` | Moorhead (copy of 2023-10) | latest sale | 2016-12 to 2023-10 | 4,423 | seller, buyer | `MN` |
| MO | `mo.bates.last_deed` | Bates County | last deed of each parcel | 1901 on | 13,059 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.buchanan.last_deed` | Buchanan County (St. Joseph) | last deed of each parcel | 1901 to October 2025 | 39,458 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.cooper.last_deed` | Cooper County | last deed of each parcel | 1901 on | 8,513 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.greene.last_sale` | Greene County (Springfield) | last sale of each parcel | 1901 to 2026 | 120,011 (loaded 2026-12-23; no price) | none | `MO` |
| MO | `mo.henry.last_deed` | Henry County | last deed of each parcel | 1901 on | 16,258 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.johnson.last_deed` | Johnson County | last deed of each parcel | 1901 on | 26,457 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.laclede.last_deed` | Laclede County | last deed of each parcel | 1901 on | 19,799 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.lawrence.last_deed` | Lawrence County | last deed of each parcel | 1901 on | 21,586 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| MO | `mo.osage.last_deed` | Osage County | last transfer of the other parcels | to September 2026 | 9,522 (loaded 2026-12-23; no type on most) | none | not read (no run has this county's owner layer) |
| MO | `mo.osage.property_sales` | Osage County | last sale where the buyer is named | to September 2026 | 1,886 (loaded 2026-12-23; few prices) | seller, buyer | not read (no run has this county's owner layer) |
| MO | `mo.saline.last_deed` | Saline County | last deed of each parcel | 1902 on | 15,573 (loaded 2026-12-23; no price) | none | not read (no run has a Saline owner layer) |
| MO | `mo.st_charles.wentzville_sales_1`, `mo.st_charles.wentzville_sales_2`, `mo.st_charles.wentzville_sales_3`, `mo.st_charles.wentzville_sales_4` | the Wentzville part of St. Charles County | up to four sales of each parcel | to 2026 | 23,786; 17,874; 12,503; 8,238 (loaded 2026-12-23) | seller | `MO` |
| MO | `mo.st_louis_city.property_sales` | St. Louis City | every sale | 2009 to 2026-07 | 111,969 | none | `MO` |
| MO | `mo.taney.last_deed` | Taney County (Branson) | last recorded document of each parcel, with its type | 1901 to December 2026 | 45,905 (loaded 2026-12-23; no price) | none | not read (no run has this county's owner layer) |
| ND | `nd.cass.property_sales` | Cass County outside Fargo | sales the county judged usable | most from 2010 on | 12,578 | seller, buyer | `ND` |
| NC | `nc.buncombe.property_sales` (batch 3) | Buncombe County | every sale (deed book/page) | 1807 to 2026-12 | 394,216 | seller, buyer | not read yet |
| NC | `nc.chatham.parcel_sales` (batch 3) | Chatham County | every sale | 2020 on | 27,203 | seller, buyer | not read yet |
| NC | `nc.pitt.parcel_sales` (batch 4) | Pitt County | every sale (deed book/page) | 1796 to 2026-12 | 286,617 | none | not read yet |
| NC | `nc.wilson.three_year_sales` (batch 6) | Wilson County | recent sales (deed book/page, deed type) | 2018-01 to 2026 | 8,455 | seller | not read yet |
| NE | `ne.statewide.last_sale` (new) | statewide (93 counties) | latest sale | all years | 824,607 dated, 559,414 priced | none | `NE-COUNTIES`, `NE-DOUGLAS` |
| NE | `ne.lancaster.property_sales_2013_2018` | Lancaster County | every sale | 2013-2018 | 7,000 | seller, buyer | `NE-COUNTIES` |
| NE | `ne.sarpy.parcel_sales` (batch 4) | Sarpy County | latest sale (book-page) | to 2023-12 (layer last edited) | 76,863 parcels, 50,364 dated | none (owner columns are the current owner) | not read yet |
| NJ | `nj.treasury.sr1a` (new) | statewide (21 counties) | every deed (SR1A) | recorded 2019 to 2026-10 | 1,446,181 deeds, 1,422,932 priced (8 files, counted 2026-12-10) | none (published blank) | `NJ` |
| NV | `nv.clark.property_sales` | Clark County | every sale | 1950 on | 1,971,674 | seller, buyer | `NV-COUNTIES` |
| ND | `nd.ramsey.recorded_sales` | Ramsey County | recorded deeds the county lists | January 2017 to July 2024 (the table stops there) | 4,454 (loaded 2026-12-23) | seller, buyer | `ND` |
| NM | `nm.colfax.last_deed` | Colfax County | last deed, where the layer has one | 2004 to 2010 | 616 (loaded 2026-12-23; no price) | none | `NM` |
| NM | `nm.torrance.last_deed_2024` | Torrance County | last deed of each parcel, no type | September 2023 to 2024 | 1,089 (loaded 2026-12-23; no price) | none | `NM` |
| NM | `nm.torrance.last_deed` | Torrance County | last deed of each parcel | 1964 to September 2023 | 13,903 (loaded 2026-12-23; no price) | none | `NM` |
| NV | `nv.douglas.property_sales` | Douglas County | every document in the assessor's history | 2016-12-11 on | 44,509 | seller, buyer | `NV-COUNTIES` |
| NV | `nv.humboldt.property_sales` | Humboldt County | every document in the assessor's history | 2016-12-11 on | 25,185 | seller, buyer | `NV-COUNTIES` |
| NV | `nv.lander.property_sales` | Lander County | every document in the assessor's history | 2016-12-11 on | 8,828 | seller, buyer | `NV-COUNTIES` |
| NY | `ny.nyc.acris.real` | New York City | every recorded document | per adapter | not counted | grantor, grantee | `NY` |
| OH | `oh.cuyahoga.last_transfer` | Cuyahoga County | latest transfer | all years | 560,993 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.cuyahoga.parcel_sales` | Cuyahoga County | every sale | 2021 on | 138,445 | none | `OH-COUNTIES` |
| OH | `oh.clermont.property_sales` | Clermont County | every sale | 2016 on | 63,104 | seller, buyer | `OH`, `OH-COUNTIES` |
| OH | `oh.franklin.transfers_010`, `_020_277`, `_410_610` | Franklin County | every transfer | 1980s on | 428,170 (one of three) | buyer | `OH-COUNTIES` |
| OH | `oh.montgomery.qualified_sales` (batch 3) | Montgomery County | qualified sales | 2020-01 to 2026-06 | 29,016 + 24,274 (overlap in 2023) | none (published empty) | not read yet |
| OH | `oh.stark.property_sales` | Stark County | every sale | 2001 on | 306,601 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.summit.parcel_sales_2014_2020` (batch 5) | Summit County | sales of the 2014-2020 cycle (no instrument number) | 2014-01 to 2020-12 | 52,497 | seller, buyer | not read yet |
| OH | `oh.licking.transfers` (batch 5) | Licking County | every transfer, each parcel's latest (T1) read, 10 yearly layers | 2022 to 2026 | 19,570 (valid and not valid) | seller, buyer | not read yet |
| OH | `oh.lake.parcel_sales_2018_2022` (batch 6) | Lake County | auditor transfers (instrument type, validity code) | 2018-01 to 2022-12 | 17,786 | none (DeededOwner is the current owner) | not read yet |
| OK | `ok.creek.sales_history` (batch 5) | Creek County | every assessor sale (book-page, clerk instrument number) | 1980-06 to 2026-09 | 85,608 | seller | not read yet |
| OR | `or.jackson.latest_sales` | Jackson County | latest sale | 2002 on | 60,577 | seller, buyer | `OR` |
| OR | `or.deschutes.sales_1`, `_2` (batch 6) | Deschutes County | the two latest sales per taxlot (recording number, ratio-study code) | 1928 to 2026-12 | 102,217 + 91,802 dated | seller, buyer | not read yet |
| OR | `or.crook.taxlot_sales` (batch 6) | Crook County | every assessor sale (book and number) | 1975-01 to 2026-12 | 41,393 | seller, buyer | not read yet |
| PA | `pa.philadelphia.rtt` | Philadelphia | every document (realty transfer tax) | per adapter | not counted | grantor, grantee | `PA` |
| PA | `pa.allegheny.property_sales` | Allegheny County | every deed | 2012 on | 508,924 | none | `PA-ALLEGHENY` |
| NE | `ne.richardson.property_sales` | Richardson County | every sale | Oct 2023 to Feb 2026 | 330 | seller, buyer | `NE-COUNTIES` |
| PR | `pr.bayamon.property_sales` | Bayamon, Puerto Rico | latest sale | 1928 on | 52,635 (37,703 above $1) | seller, buyer | `PR` |
| NC | `nc.haywood.property_sales` | Haywood County | qualified sales | 2018 to 2020 | 4,839 (4,828 priced) | none | `NC` |
| SC | `sc.spartanburg.last_deed`, `sc.york.last_deed` | 2 counties | latest sale | as the roll | 182,642; 129,091 | seller, owner | `SC` |
| SD | `sd.beadle.last_deed`, `sd.deuel.last_deed`, `sd.edmunds.last_deed`, `sd.hamlin.last_deed`, `sd.hand.last_deed`, `sd.kingsbury.last_deed` | 6 counties | deed of record of each parcel | as the roll | 13,716; 4,649; 6,171; 6,710; 8,154; 6,570 (loaded 2026-12-23; prices only where the sale number is of the filing year, none in Deuel and Edmunds) | none | `SD` (Beadle) |
| SD | `sd.dor.property_sales_2021_2022` | all 66 counties (state Department of Revenue) | the same, with the kind of document; the instrument's date, no recording date | assessment years 2021 and 2022 | 95,501 (loaded 2026-12-23) | none | `SD` |
| SD | `sd.dor.property_sales` | all 66 counties (state Department of Revenue) | every sale reported for the sales ratio study, with the state's verdict | assessment years 2023 to 2025 | 116,587 (loaded 2026-12-23) | none | `SD` |
| SD | `sd.grant.property_sales` | Grant County | recent sales | 2024 and 2025 | 250 (loaded 2026-12-23) | seller, buyer | not read (no run has a Grant owner layer) |
| SD | `sd.lincoln.property_sales` | Lincoln County | every sale | most from 1995 on | 100,659 (83,797 sales, one row per parcel) | seller, buyer | `SD` |
| SD | `sd.minnehaha.property_sales`, `sd.minnehaha.residential_sales_2025`, `sd.minnehaha.commercial_sales_2025`, `sd.minnehaha.property_sales_2021`, `sd.minnehaha.property_sales_2020`, `sd.minnehaha.property_sales_2019`, `sd.minnehaha.property_sales_2018` | Minnehaha County | sales the assessor lists by year | November 2017 to October 2025, less November 2021 to October 2022 (no layer) | 5,517; 2,637; 112; 3,609; 3,747; 3,850; 3,932 (loaded 2026-12-23) | none | `SD` |
| SD | `sd.pennington.last_deed` | Pennington County | last instrument of each parcel | 1927 on | 41,663 (loaded 2026-12-23; no price) | grantee | `SD` |
| TN | `tn.rutherford.cama_last_sale` | Rutherford County | latest sale | as the roll | 137,287 | seller, buyer | `TN` (in place of `tn.rutherford.last_sale`, the city copy) |
| NY | `ny.sullivan.conveyances` | Sullivan County | deeds as the tax map office logs them | most from 2006 on | 70,157 (no prices) | buyer | `NY` |
| OH | `oh.union.sales` | Union County | every sale | 1970 on | 68,544 rows, all priced | buyer | `OH-COUNTIES` |
| TX | `tx.williamson.sales_history` (batch 3) | Williamson County (CAD) | every transfer, no price | 2003 to 2026-03 | 146,432 | none | not read yet |
| VA | `va.charlottesville.property_sales` (batch 3) | Charlottesville | every sale | 1900 to 2026-12 | 66,471 | none | not read yet |
| VA | `va.fairfax.real_estate_sales` | Fairfax County | every sale | 1867 on | 1,448,305 | none | not read (no run has a Fairfax owner layer) |
| VA | `va.virginia_beach.property_sales` | Virginia Beach | every sale | all years | 598,161 | none | `VA-COUNTIES` |
| SC | `sc.york.sales_history` | York | every transfer | 1900 on | 453,106 | seller, buyer | `SC` |
| GA | `ga.dekalb.sales_history` | DeKalb | every sale the assessor keeps | 1901 on | 262,702 | seller, buyer | `GA` |
| MN | `mn.wright.sales_history` | Wright | every priced sale | 1900 on | 138,562 | seller, buyer | `MN` |
| OH | `oh.meigs.transfers` | Meigs | every deed reference (no price) | to March 2026 | 116,671 | buyer | `OH` |
| VA | `va.norfolk.property_transfers` | Norfolk | every transfer | all years | 74,295 | seller, buyer | `VA-COUNTIES` |
| VA | `va.bedford.transfers_1`, `_2`, `_3` | Bedford County | latest three sales, one source each | most from 1991 on | 43,484; 34,251; 24,719 (26,502; 19,392; 13,260 priced) | seller | not read yet (its owner layer is on another branch) |
| VA | `va.charles_city.property_sales` | Charles City County | sales history | 1900 on | 3,459 (1,333 priced) | buyer | `VA-COUNTIES` |
| VA | `va.lynchburg.last_sale` | Lynchburg | latest sale | as the roll | 32,620 | seller, owner | `VA-COUNTIES` |
| VA | `va.norfolk.property_transfers_2019_2026` | Norfolk | sales since resold (the current file no longer lists them) | 1911 on, mostly 2012 to 2024 | 46,371 | seller, buyer | `VA-COUNTIES` |
| VA | `va.richmond_city.property_sales` | Richmond City | every transfer | Oct 2021 to Oct 2024 | 13,938, all priced | none | `VA-RICHMOND` |
| VA | `va.roanoke_city.property_transfers` | Roanoke City | every transfer | 1901 on | 214,866 (129,667 priced) | seller, buyer | not read yet (its owner layer is on another branch) |
| VA | `va.halifax.sales_history` | Halifax County | up to six sales per parcel | as the roll | 73,901 | buyer | `VA-COUNTIES` (joins once `va.halifax.parcels` is on main) |
| VA | `va.roanoke_county.sales_history` | Roanoke County | last six sales per parcel | 1901 on | 164,019 | none | `VA-COUNTIES` (in place of `va.roanoke_county.last_sale`) |
| TN | `tn.hamilton.sales_history` | Hamilton County | last four sales per parcel | 1901 on | 568,983 | none | `TN` (in place of `tn.hamilton.last_sale`) |
| KY | `ky.boone.sales_history` | Boone County | last three sales per parcel | 1901 on | 112,325 | none | `KY` (in place of `ky.boone.last_sale`) |
| ID | `id.valley.sales_history` | Valley County | last three transfers per parcel, no price | 1962 on | 44,288 | seller | `ID` |
| CO | `co.riogrande.last_sale` | Rio Grande County | latest sale, where the seller is named | 2006 to March 2025 | 3,769 | seller, buyer | `CO` |
| VT | `vt.tax.property_transfers`, `vt.tax.property_transfers_archive` | statewide | every transfer-tax return | 2019 on (+ archive) | 238,242 | seller, buyer | `VT` |
| WA | `wa.benton.sales_history` | Benton County | every sale | 1900 to 2022-04 | 360,381 | seller, buyer | `WA` (with `wa.benton.parcels`) |
| WI | `wi.racine.sales_history` | Racine County | every priced sale | Dec 2024 on (about two years) | 8,679 | seller, buyer | not read yet (no Racine owner layer) |
| WI | `wi.revenue.retr` | statewide (72 counties) | every transfer return | 2021 on (the tool keeps five to six years) | about 15,000 a month | seller, buyer | not read yet |
| WA | `wa.clark.taxlot_sales` | Clark County | latest sale (REET affidavit) | 1957 on | 178,779 | none | not read (keyed to `wa.statewide.parcels`, which no run reads) |
| WA | `wa.grant.parcel_sales` | Grant County | every qualifying sale | 2014 and older to 2025 | about 78,000 | seller | `WA` |
| WA | `wa.douglas.property_sales` | Douglas County | every sale in TaxSifter's Sales Search | 2016-12 on | 17,705 (10,284 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.ferry.property_sales` | Ferry County | every sale in TaxSifter's Sales Search | 2016-12 on | 5,417 (2,440 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.garfield.property_sales` | Garfield County | every sale in TaxSifter's Sales Search | 2025-10 on | 64 (41 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.grays_harbor.property_sales` | Grays Harbor County | every sale in TaxSifter's Sales Search | 2016-12 on | 43,532 (28,246 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.lincoln.property_sales` | Lincoln County | every sale in TaxSifter's Sales Search | 2016-12 on | 8,463 (4,516 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.pacific.property_sales` | Pacific County | every sale in TaxSifter's Sales Search | 2016-12 on | 18,303 (9,546 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.skamania.property_sales` | Skamania County | every sale in TaxSifter's Sales Search | 2016-12 on | 5,948 (2,736 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WY | `wy.converse.last_deed` | Converse County | last deed of each parcel | 1940 on | 7,966 (loaded 2026-12-23; no price) | none | `WY` |
| WY | `wy.green_river.last_deed` | City of Green River | last deed of each parcel | to September 2026 | 4,642 (loaded 2026-12-23; no price) | none | `WY` |
| WY | `wy.hot_springs.last_deed` | Hot Springs County | last deed of each parcel | to June 2026 | 3,273 (loaded 2026-12-23; no price) | none | `WY` |
| WY | `wy.natrona.parcel_deeds` | Natrona County | recorded instrument noted on a parcel | mostly 2016 to May 2026 | 5,093 (loaded 2026-12-23; no price) | none | `WY` |
| WY | `wy.sheridan.last_deed` | Sheridan County | last deed of each parcel | 1892 on | 17,376 (loaded 2026-12-23; no price) | none | `WY` |
| WA | `wa.douglas.parcel_sales` (batch 4) | Douglas County | every sale (auditor file number) | 1997 to 2026-11 | 28,636 | none | not read yet |
| WA | `wa.yakima.sales_history` (batch 4) | Yakima County | assessor sales (excise affidavit number), 3 layers | 2010 to 2024 | 23,340 + 1,911 + 3,440 | seller | not read yet |
| WI | `wi.outagamie.sales_history` (batch 3) | Outagamie County | every recorded sale | 1997 to 2026-12 | 41,029 | seller, buyer | not read yet |
| WI | `wi.waupaca.comparative_sales` (batch 4) | Waupaca County | every recorded conveyance (document number, instrument type) | 2013 to 2026-12 | 24,993 | none | not read yet |
| WI | `wi.wood.transfer_returns` (batch 4) | Wood County | every transfer return (eRETR copy) | 2020 to 2026-10 | 20,023 | seller, buyer | not read yet |
| WI | `wi.lincoln.last_sale` (WI counties pass) | Lincoln County | latest sale (tax roll: price, transfer fee, document number) | 1986 to 2026-12 | 15,316 | none | `WI-COUNTIES` deeds (with `wi.lincoln.delinquent_taxes`) |

Deed indexes without a price, for transfer dates only: `tx.harris.clerk.rp` (Harris County
TX), `tx.williamson.cad_last_transfer`, `ut.utah.recorder_index`, `al.madison.last_deed`.
`tx.williamson.recorded_transfers` (521,569 recorded documents since 2003, no names) ties the
clerk's document numbers to Williamson parcels: 253,838 parcels, 634,318 links.

Statewide price coverage after batch 1: CT, FL (no names, not read by the run), IL, IN, MA,
MD, NE, NJ, VT, plus CO and MN for the counties their open layers carry. Batch 2 wires
`fl.dor.sdf` into the `FL` run and adds the last sales of 49 county parcel layers in 18
states (next section); the batch 1 "Parties" cells for Allegheny, Fairfax and Virginia Beach
said seller, buyer, but those tables publish no names (corrected above).

## County parcel layers' last sales (batch 2)

Each source reads the sale columns of a county parcel layer a run already reads as owners,
keyed exactly as that layer keys its parcels (same field, same county, the same prefix or
joined fields), and is read by that run as `deeds` (`COUNTY_LAST_SALES` in
`equity.matching.resolve`). One DEED instrument per parcel and sale date (a deed of several
parcels is one instrument per parcel: the layers do not say which rows share a deed), the
price as consideration as printed (0 or blank is none), the deed reference kept in the source
record. Year windows start in 1901: several layers print 1899-12-30 or 1900-01-01 for no date.
Sources marked `single_partition` read the whole layer in one pass, which is much quicker than
one query per year. A run of `none yet` means the county's owner parcels are loaded but their
config is not on this branch: when it arrives, add the source to that run's list in
`COUNTY_LAST_SALES` (`src/equity/matching/resolve.py`).

Layers whose date is text in a form with no year window are read in 2,000-id windows (new
read-whole `date_format` values `mmddyyyy`, `dd-mon-yyyy` and `mon d yyyy` in
`equity.adapters.deeds`); a date split over number columns is joined by `date_parts`. Row
counts are the layer's on 2026-12-10 (rows with the date field filled, of all rows), 2026-12-23
for the rows added that day (Durham's is the rows read); they count parcel rows, not distinct
sales. "Not read yet": the county's owner layer is on another branch, or publishes no owner
(Marion County OR).

| State | Source id | Parcel layer | Dated rows (of all) | Date | Price | Reference | Parties | Read by run |
|---|---|---|---|---|---|---|---|---|
| AK | `ak.anchorage.last_sale` | `ak.anchorage.parcels` | 94,160 (99,809) | `Deed_Date` (date field) | none | `Deed_Book`, `Deed_Page` | none | `AK` |
| AL | `al.morgan.last_sale` | `al.morgan.parcels` | 73,864 (76,972) | `LastSalesDate` (date field) | `SoldTotalPrice` | `LastDeed`, `Book1`, `Page1` | none | `AL` |
| AL | `al.tuscaloosa.last_sale` | `al.tuscaloosa.parcels` | 110,888 (111,811) | `deedDATE` (date field) | none | `deedBOOK`, `deedPAGE` | none | `AL` |
| GA | `ga.bibb.last_sale` | `ga.bibb.parcels` | 68,347 (71,505) | `SALEDATE` (date field) | `SALEPRICE` | `DEEDPAGE` | none | `GA` |
| GA | `ga.chatham.last_sale` | `ga.chatham.parcels` | not counted | `SALE_DATE` (date field) | `Sale_Price` | `Sale_Book`, `Sale_Page` | none | `GA` |
| GA | `ga.clayton.last_sale` | `ga.clayton.parcels` | 92,099 (92,100) | `SALEDATE` (yyyymmdd text) | `SALEPRICE` | `CURRENTDEEDBOOK`, `CURRENTDEEDPAGE`, `DEEDYEAR` | none | `GA` |
| GA | `ga.columbia.last_sale` | `ga.columbia.parcels` | 68,743 (69,013) | `Tax_Last_Sale_Date` (M/D/YYYY text) | `Tax_SaleAmount` | `Tax_Deed_Book`, `Tax_Deed_Page`, `Tax_SaleInstrument` | none | none yet |
| GA | `ga.douglas.last_sale` | `ga.douglas.parcels` | 55,769 (55,769) | `DEED_DATE` (date field) | `SALEPRICE` | `DEED_REASO` | none | none yet |
| GA | `ga.effingham.last_sale` | `ga.effingham.parcels` | 33,417 (34,373) | `SalesDate` (date field) | none | `DEEDPAGE` | none | none yet |
| GA | `ga.floyd.sales` | `ga.floyd.parcels` | 309,941 sales, 1901 to 2025-02 (snapshot 2025-07-17; zero books and UNREC/WILL/DEATH CERT refs dropped) | `SALEDATE` (date field) | `SALEPRICE` | `DEEDPAGE` (book-page) | grantor, grantee | `GA` |
| GA | `ga.newton.last_sale` | `ga.newton.parcels` | 47,858 (47,860) | `SaleDate` (MM-DD-YYYY text (id windows)) | `SalesPrice` | `DeedBook`, `DeedPage`, `Qualifying` | none | `GA` |
| GA | `ga.sumter.last_sale` | `ga.sumter.parcels` | 16,367 (16,367) | `SALEDATE` (M/D/YYYY text) | `SALEPRICE` | none | `GRANTOR` | none yet |
| IA | `ia.muscatine.last_sale` | `ia.muscatine.parcels` | 0 (24,930) | `SLSDATE` (date field) | `SLSAMT` | `BOOK_PAGE` | `SELLER` | none yet |
| IA | `ia.scott.last_sale` | `ia.scott.parcels` | 34,234 (75,501) | `SaleDate` (date field) | `SalePrice` | `Instr_Number`, `DeedDoc` | none | `IA` |
| IA | `ia.woodbury.last_sale` | `ia.woodbury.parcels` | 45,348 (55,596) | `sales_date` (ISO text) | `sale_price` | `deed_roll`, `deed_image`, `deed_filed_date` | none | `IA` |
| IL | `il.bureau.last_sale` | `il.bureau.parcels` | 14,782 (27,950) | `Date_Sold` (date field) | `Sale_Price` | `Document_Number` | none | not read yet |
| IL | `il.jasper.last_sale` | `il.jasper.parcels` | 2,741 (19,053) | `date_last_sale` (date field) | `gross_sale_price` | none | none | not read yet |
| IL | `il.lee.last_sale` | `il.lee.parcels` | 15,014 (28,776) | `dbo_gis_data_date_of_sale` (date field) | `dbo_gis_data_sale_amount` | `dbo_gis_data_document_no1` | none | `IL-COUNTIES` |
| IL | `il.macoupin.last_sale` | `il.macoupin.parcels` | 27,701 (38,009) | `date_last_sale` (date field) | `gross_sale_price` | none | none | `IL-COUNTIES` |
| IL | `il.rock_island.last_sale` | `il.rock_island.parcels` | 46,747 (65,900) | `date_last_sale` (date field) | `gross_sale_price` | none | none | not read yet |
| IL | `il.schuyler.last_sale` | `il.schuyler.parcels` | not counted (9,131) | `date_last_sale` (M/D/YYYY text (id windows)) | `gross_sale_price` | none | none | not read yet |
| IL | `il.warren.last_sale` | `il.warren.parcels` | 7,276 (14,193) | `SaleDate` (date field) | `NetConsideration` | `DocumentNumber` | none | not read yet |
| IN | `in.monroe.last_sale` | `in.monroe.parcels` | 32,028 (65,678) | `Latest_Sale_Date` (date field) | `Latest_Sale_Price` | none | none | not read yet |
| IN | `in.vanderburgh.last_sale` | `in.vanderburgh.parcels` | 61,110 (79,407) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IN` |
| KY | `ky.boone.last_sale` | `ky.boone.parcels` | 50,454 (55,364) | `SALEDATE1` (M/D/YYYY text) | `SALEPRICE1` | `DEEDBKPG1` | none | `KY` |
| LA | `la.ascension.last_sale` | `la.ascension.parcels` | 34,280 (59,961) | `SaleDate` (date field) | `SalesPrice` | `DeedNumber` | none | `LA-COUNTIES` |
| LA | `la.livingston.last_sale` | `la.livingston.parcels` | 65,119 (83,119) | `SaleDate` ('Mon D YYYY' text (id windows)) | `SalesPrice` | `Book`, `Page`, `DeedNumber` | none | `LA-COUNTIES` |
| LA | `la.st_bernard.last_sale` | `la.st_bernard.parcels` | 21,766 (21,779) | `SaleDate` (date field) | `SalesPrice` | `DeedNumber`, `Book`, `Page`, `Qualified` | none | `LA-COUNTIES` |
| LA | `la.st_charles.last_sale` | `la.st_charles.parcels` | 32,446 (40,431) | `date_` (M/D/YYYY text (id windows)) | `salesprice` | none | none | not read yet |
| LA | `la.tangipahoa.last_sale` | `la.tangipahoa.parcels` | 75,329 (75,443) | `transfer_date` (date field) | `purchase_price` | `conv_book`, `conv_folio`, `instru_no` | none | `LA-COUNTIES` |
| MD | `md.baltimore_city.last_sale` | `md.baltimore_city.parcels` | 237,515 (237,515) | `SALEDATE` (MMDDYYYY text (id windows)) | `SALEPRIC` | `DEEDBOOK`, `DEEDPAGE` | none | `MD-BALTIMORE` |
| MD | `md.montgomery.last_sale` | `md.montgomery.parcels` | 260,620 (282,537) | `TRANSFER_DATE` (date field) | `SALES_PRICE` | `LIBER`, `FOLIO` | none | `MD-COUNTIES` |
| MA | `ma.cambridge.property_sales` | `ma.statewide.parcels` | 16,408 in the data window (twelve yearly rolls, FY2016-FY2027) | `saledate` (date field) | `saleprice` | none | none (`book_page` in the raw rows) | `MA` |
| ME | `me.bangor.last_sale` | `me.statewide.parcels` | 6,319 in the data window (11,845) | `SALE_DATE` (date field) | `SALE_PRICE` | none | none | `ME` |
| ME | `me.statewide.last_sale` | `me.statewide.parcels` | 16,073 in the data window (8,945 priced), sent by some towns only: York 7,779 and Franklin 2,495 sales, one in Waldo | `LS_DATE` (date field) | `LS_PRICE` | none | none | `ME` |
| MI | `mi.bay.last_sale` | `mi.bay.parcels` | 36,385 (52,297) | `lastSaleDa` (date field) | `lastSalePr` | `liberpage` | none | not read yet |
| MI | `mi.cass.last_sale` | `mi.cass.parcels` | 8,161 (36,105) | `SaleDate` (date field) | `SalePrice` | `SaleLP` | `Grantor` | `MI-COUNTIES` |
| MI | `mi.grand_traverse.last_sale` | `mi.grand_traverse.parcels` | 38,945 (56,797) | `Last_Sale_Date` (date field) | `Last_Sale_Price` | `Last_Sale_Liber_page` | none | `MI-COUNTIES` |
| MI | `mi.lapeer.last_sale` | `mi.lapeer.parcels` | 28,102 (43,573) | `DateSold` (date field) | `SaleAmt` | `LiberPage` | none | not read yet |
| MI | `mi.midland.parcel_sales` | `mi.midland.parcels` | 23,860 sales, 1950-2026 (one confidential row not read; loaded as OTHER, codes undefined) | `SaleDate` (date field) | `SalePrice` | `LiberPage` (instrument number from 2025) | grantor, grantee | `MI-COUNTIES` |
| MI | `mi.st_clair.last_sale` | `mi.st_clair.parcels` | 88,410 (88,522) | `lastSaleDate` (date field) | `lastSalePrice` | `liberpage` | none | none yet |
| MI | `mi.st_joseph.last_sale` | `mi.st_joseph.parcels` | 24,295 (28,346) | `SSALEDATE` (date field) | none | none | none | none yet |
| MI | `mi.wayne.last_sale` | `mi.wayne.parcels` | 340,038 (377,940) | `sale_date` (date field) | `amt_sale_price` | none | none | `MI-DETROIT` |
| MO | `mo.benton.last_sale` | `mo.benton.parcels` | 32,001 (32,456) | `date_acquire` (date field) | `consider` | `deed_bkpg` | none | not read yet |
| MO | `mo.bollinger.last_sale` | `mo.bollinger.parcels` | 12,563 (12,563) | `deeddate` (ISO text) | none | `book`, `page` | none | `MO` |
| MO | `mo.camden.last_sale` | `mo.camden.parcels` | 57,621 (59,507) | `SALES_DATE` (date field) | none | `RECORDING` | none | none yet |
| MO | `mo.christian.last_sale` | `mo.christian.parcels` | 41,898 | `sldate` (date field) | `slamt` | none | none | not read yet |
| MO | `mo.jasper.last_sale` | `mo.jasper.parcels` | 48,398 (60,742) | `SaleDt` (DD-MON-YY text (id windows)) | `Price` | `SaleBook`, `SalePage` | none | none yet |
| MO | `mo.jefferson.last_sale` | `mo.jefferson.parcels` | 104,476 (106,701) | `deed_date` (date field) | none | `deed_book`, `deed_page`, `deed_document` | none | `MO` |
| MO | `mo.lincoln.last_sale` | `mo.lincoln.parcels` | 32,467 (33,508) | `SALE_DATE` (date field) | `SALE_AMOUNT` | `RECORDING`, `SALE_TYPE` | `SELLER` | none yet |
| MO | `mo.polk.last_sale` | `mo.polk.parcels` | 1,830 (19,873) | `sldate` (date field) | `slamt` | none | none | not read yet |
| MO | `mo.webster.last_sale` | `mo.webster.parcels` | 23,008 (23,128) | `date_acquire` (date field) | `consider` | `deed_bkpg` | none | not read yet |
| NC | `nc.durham.last_sale` | `nc.statewide.parcels` | 52,058 (134,160) | `DEED_DATE` (date field) | `PKG_SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | `NC` |
| NC | `nc.guilford.last_sale` | `nc.statewide.parcels` | 159,635 (223,605) | `PKG_SALE_DATE` (date field) | `PKG_SALE_PRICE` | none (the layer's deed book and page belong to the current deed) | none | `NC` |
| NC | `nc.onslow.last_sale` | `nc.statewide.parcels` | 96,940 (97,013) | `SALEDATE` (DD-MON-YY text) | `SALEPRICE` | `SALEBOOK`, `SALEPAGE` | none | `NC` |
| NC | `nc.swain.last_sale` | `nc.swain.parcels` | 12,351 (13,588) | `Deed_Date` (M/D/YYYY text) | none | `Deed_Book`, `Deed_Page` | none | `NC` |
| NE | `ne.cass.last_sale` | `ne.cass.parcels` | 15,783 (20,484) | `SaleDate` (date field) | `SaleAmount` | `DeedBook`, `DeedPage` | none | `NE-COUNTIES` |
| NV | `nv.lincoln.last_sale` | `nv.lincoln.parcels` | 3,129 (5,193) | `dos` (MM-DD-YYYY text (id windows)) | `price` | `DOCNUM` | none | none yet |
| NV | `nv.washoe.last_sale` | `nv.washoe.parcels` | 194,316 (194,495) | `SALEDATE` (M/D/YYYY text) | `SALEPRICE` | none | none | `NV-WASHOE` |
| NY | `ny.saratoga.last_sale` | `ny.saratoga.parcels` | 53,270 (102,623) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | none yet |
| OH | `oh.auglaize.last_sale` | `oh.auglaize.parcels` | 28,877 (29,035) | `Transfer_Date` (date field) | none | `VOL`, `PAGE` | none | `OH` |
| OH | `oh.butler.last_sale` | `oh.butler.parcels` | 155,609 (167,909) | `SALEDT` (DD-MON-YY text (id windows)) | `PRICE` | `SALETYPE`, `SALEVAL` | none | `OH` |
| OH | `oh.clark.last_sale` | `oh.clark.parcels` | 3,910 (67,200) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.clinton.last_sale` | `oh.clinton.parcels` | 26,699 (27,197) | `Date_Conveyed` (M/D/YYYY text) | `Consideration` | `Deed_Volume`, `Deed_Page`, `Valid_Sale` | none | `OH` |
| OH | `oh.columbiana.last_sale` | `oh.columbiana.parcels` | 67,073 (74,985) | `SaleDate` (date field) | none | `ValidSale` | none | `OH` |
| OH | `oh.darke.last_sale` | `oh.darke.parcels` | 2,378 (31,732) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.defiance.last_sale` | `oh.defiance.parcels` | 2,920 (27,164) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.delaware.last_sale` | `oh.delaware.parcels` | 719,163 (853,323) | `SALEDATE` (date field) | `SALEPRICE` | none | none | `OH-COUNTIES` |
| OH | `oh.erie.last_sale` | `oh.erie.parcels` | 46,044 (46,813) | `SaleDate` (date field) | `SaleAmount` | `Deed_Volume`, `Deed_Page`, `Conveyance_Number`, `Instrument` | none | `OH` |
| OH | `oh.fairfield.last_sale` | `oh.fairfield.parcels` | 69,468 (75,141) | `SALEDT` (date field) | `PRICE` | `INSTRUNO`, `BOOK`, `PAGE` | none | `OH-COUNTIES` |
| OH | `oh.gallia.last_sale` | `oh.gallia.parcels` | 1,967 (27,398) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.greene.last_sale` | `oh.greene.parcels` | 77,825 (77,955) | `Sale_Date` (date field) | `Sale_Price` | none | none | `OH-COUNTIES` |
| OH | `oh.guernsey.last_sale` | `oh.guernsey.parcels` | 3,938 (40,751) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.henry.last_sale` | `oh.henry.parcels` | 18,975 (19,833) | `SALEDATE` (date field; 858 rows are 1900-01-01) | `PURPRICE` | `BOOK`, `PAGE` | none | `OH-COUNTIES` |
| OH | `oh.highland.last_sale` | `oh.highland.parcels` | 3,210 (32,073) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.holmes.last_sale` | `oh.holmes.parcels` | 28,548 (28,902) | `Sales_Date` (date field) | `Sales_Amount` | `Conveyance_Number`, `Sales_Count` | none | `OH-COUNTIES` |
| OH | `oh.logan.last_sale` | `oh.logan.parcels` | 37,162 (37,296) | `Date_Conve` (M/D/YYYY text) | `Considerat` | `Deed_Volum`, `Deed_Page`, `Valid_Sale` | none | `OH` |
| OH | `oh.lorain.last_sale` | `oh.lorain.parcels` | 152,607 (202,027) | `LASTSALEDATE` (date field) | `LASTSALEPRICE` | `INSTRUMENTNUM` | none | `OH-COUNTIES` |
| OH | `oh.madison.last_sale` | `oh.madison.parcels` | 19,361 (26,176) | `XFER_DATE` (date field) | none | `DEED`, `VOLUME`, `PAGE` | none | `OH` |
| OH | `oh.mahoning.last_sale` | `oh.mahoning.parcels` | 159,000 (160,739) | `SALEDATE` (date field) | `SALEAMOUNT` | `DEEDNUMBER` | none | `OH`, `OH-COUNTIES` |
| OH | `oh.miami.last_sale` | `oh.miami.parcels` | 5,170 (55,442) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.monroe.last_sale` | `oh.monroe.parcels` | 1,194 (17,575) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.muskingum.last_sale` | `oh.muskingum.parcels` | 57,363 (57,710) | `DateConvey` (M/D/YYYY text) | `Considerat` | `DeedVolume`, `DeedPage` | none | `OH` |
| OH | `oh.putnam.last_sale` | `oh.putnam.parcels` | 2,501 (30,579) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.tuscarawas.last_sale` | `oh.tuscarawas.parcels` | 60,765 (60,765) | `Date_Conve` (M/D/YYYY text) | `Considerat` | `Deed_Volum`, `Deed_Page` | none | `OH-COUNTIES` |
| OH | `oh.van_wert.last_sale` | `oh.van_wert.parcels` | 2,018 (20,011) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.washington.last_sale` | `oh.washington.parcels` | 5,593 (62,617) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.wayne.last_sale` | `oh.wayne.parcels` | 4,001 (57,808) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH-COUNTIES` |
| OH | `oh.williams.last_sale` | `oh.williams.parcels` | 1,992 (26,232) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OK | `ok.cleveland.last_sale` | `ok.cleveland.parcels` | 111,464 (122,153) | `SaleDate` (date field) | `SalePrice` | `LegalReference` | seller, buyer | `OK` |
| OK | `ok.kay.last_sale` | `ok.kay.parcels` | 26,534 (30,464) | `saledate` (M/D/YYYY text) | none | `bookpage` | `grantor` | `OK` |
| OK | `ok.mcclain.last_sale` | `ok.mcclain.parcels` | 20,750 (28,158) | `saledate` (M/D/YYYY text) | none | `bookpage` | `grantor` | `OK` |
| OK | `ok.tulsa.last_sale` | `ok.tulsa.parcels` | 194,132 (285,168) | `SaleDate` (MM-DD-YYYY text (id windows)) | `SalePrice` | `DocumentDate`, `SaleConfirmation` | none | `OK` |
| OR | `or.clackamas.last_sale` | `or.clackamas.parcels` | 154,755 | `SALEDATE` (YYYYMM text, month only, stored as the 1st (id windows)) | `SALEPRICE` | none | none | not read yet |
| OR | `or.douglas.last_sale` | `or.douglas.parcels` | 64,625 (68,849) | `SaleDate` (ISO text) | none | none | none | none yet |
| OR | `or.josephine.last_sale` | `or.josephine.parcels` | 30,160 (41,768) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALE_TYPE` | none | `OR` |
| OR | `or.klamath.last_sale` | `or.klamath.parcels` | 51,369 (61,233) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALEBK` | none | `OR` |
| OR | `or.marion.last_sale` | `or.marion.parcels` | 106,848 (115,870) | `INSTDATE` (date field) | `SALEPRICE` | `INSTNUM` | none | not read yet |
| OR | `or.multnomah.last_sale` | `or.multnomah.parcels` | 166,886 (284,560) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_DATE` | none | `OR` |
| OR | `or.washington.last_sale` | `or.washington.parcels` | 180,720 | `SALEDATE` (YYYYMM text, month only, stored as the 1st (id windows)) | `SALEPRICE` | none | none | not read yet |
| OR | `or.yamhill.last_sale` | `or.yamhill.parcels` | 42,399 (51,333) | `saledate` (MM-DD-YYYY text (id windows)) | `saleprice` | none | none | `OR` |
| PA | `pa.bedford.last_sale` | `pa.bedford.parcels` | 34,101 (34,225) | `SALE_CENTU`, `SALE_YEAR`, `SALE_MTH`, `SALE_DAY` (number columns (id windows)) | `SALE_AMT` | `DEED_BOOK`, `DEED_PAGE` | none | not read yet |
| PA | `pa.berks.last_sale` | `pa.berks.parcels` | 156,838 (156,838) | `DEED_DATE` (date field) | `DEEDAMOUNT` | `DEEDBOOK`, `DEEDPAGE` | none | `PA` |
| PA | `pa.bradford.last_sale` | `pa.bradford.parcels` | 35,020 (35,020) | `SALEDATE` (M/D/YYYY text) | `PRICE` | `DEEDBOOK`, `DEEDPAGE`, `Instrument` | none | none yet |
| PA | `pa.butler.last_sale` | `pa.butler.parcels` | 95,401 (96,584) | `LastSaleDa` (date field) | `LastSalePr` | `Instruno` | none | not read yet |
| PA | `pa.cameron.last_sale` | `pa.cameron.parcels` | 3,604 (5,425) | `SaleCn`, `Saleyr`, `SaleMo`, `SaleDa` (number columns (id windows)) | `SaleAmt` | `DeedBook`, `DeedPage` | seller | not read yet |
| PA | `pa.carbon.last_sale` | `pa.carbon.parcels` | 43,250 | `DeedDate` (date field) | `SalePrice` | `DeedBook` | none | none |
| PA | `pa.centre.last_sale` | `pa.centre.parcels` | 61,394 (62,247) | `DateSale` (M/D/YYYY text (id windows)) | `SalePrice` | none | none | not read yet |
| PA | `pa.lancaster.last_sale` | `pa.lancaster.parcels` | 189,150 | `SALE_DATE` (yyyymmdd number, id windows) | `SALE_PRICE` | `DEED_BK_PG` | none | none |
| PA | `pa.pike.last_sale` | `pa.pike.parcels` | 61,527 | `StebDate` (id windows) | `StebCon` | `DeedBook`, `DeedPage` | seller | none |
| PA | `pa.chester.last_sale` | `pa.chester.parcels` | 194,771 (194,771) | `DEED_REC_D` (ISO text) | `LAST_SALE_` | `BOOK`, `PAGE` | none | `PA` |
| PA | `pa.clearfield.last_sale` | `pa.clearfield.parcels` | 69,274 (69,274) | `sale_date` (ISO text) | `sale_amoun` | `deed`, `doc_number` | `grantor` | none yet |
| PA | `pa.cumberland.last_sale` | `pa.cumberland.parcels` | 100,222 (104,605) | `SALEDATE` (date field) | `SALEPRICE` | `DB_PG` | none | `PA` |
| PA | `pa.fayette.last_sale` | `pa.fayette.parcels` | 77,806 (77,806) | `SALEDATE` (ISO text) | `PRICE` | `BOOK` | none | none yet |
| PA | `pa.franklin.last_sale` | `pa.franklin.parcels` | 69,098 (69,390) | `SALE_DATE` (date field) | `SLH_PRICE` | `SLH_DEED_B`, `Conveyance` | none | `PA` |
| PA | `pa.huntingdon.last_sale` | `pa.huntingdon.parcels` | 28,944 (30,138) | `SaleDate2` (date field) | `Sale_Price` | `Deed_Book`, `Deed_Page` | none | none yet |
| PA | `pa.indiana.last_sale` | `pa.indiana.parcels` | 43,993 (43,993) | `SALE_DATE` (M/D/YYYY text) | `SALE_PRICE` | `DEED_REF` | none | none yet |
| PA | `pa.lebanon.last_sale` | `pa.lebanon.parcels` | 54,327 (54,441) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_BOOK_` | none | not read yet |
| PA | `pa.mercer.last_sale` | `pa.mercer.parcels` | 46,630 (58,076) | `LAST_SALE_DATE` (date only) | `LAST_SALE_PRICE` | `DEED_REFERENCE` | none | `PA` |
| PA | `pa.monroe.last_sale` | `pa.monroe.parcels` | 98,072 (98,200) | `SALEDATE` (M/D/YYYY text) | `SALEAMT` | `DEEDBOOK`, `DEEDPAGE` | none | none yet |
| PA | `pa.montgomery.last_sale` | `pa.montgomery.parcels` | 302,343 (310,164) | `SALE_DATE_` (date field) | `CONSIDERAT` | `DEED_BOOK`, `DEED_PAGE` | none | `PA` |
| PA | `pa.northampton.last_sale` | `pa.northampton.parcels` | 122,958 (123,453) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED`, `SALE_VALIDITY_CODE` | none | none yet |
| PA | `pa.northumberland.last_sale` | `pa.northumberland.parcels` | 45,945 (52,611) | `SALE_DATE` (date field) | `SALE_PRICE` | `INSTRUMENT_NUMBER` | none | `PA` |
| PA | `pa.perry.last_sale` | `pa.perry.parcels` | 22,460 (22,489) | `SLH_SALE_D` (date field) | `SLH_PRICE` | `SLH_BOOK` | none | not read yet |
| PA | `pa.snyder.last_sale` | `pa.snyder.parcels` | 15,433 (24,187) | `SaleCn`, `SaleYr`, `SaleMo`, `SaleDa` (number columns (id windows)) | `SaleAmt` | `DeedBook`, `DeedPage` | none | not read yet |
| PA | `pa.york.last_sale` | `pa.york.parcels` | 173,180 (176,509) | `SALEDT` (DD-MON-YYYY text (id windows)) | `PRICE` | `DEED_BK`, `DEED_PG` | seller | `PA` |
| RI | `ri.cranston.last_sale` | `ri.cranston.parcels` | 20,830 in the data window (36,632) | `CAMAExtract_LastSaleDate` (date field) | `CAMAExtract_LastSalePrice` | `CAMAExtract_LastBook`, `CAMAExtract_LastPage` | none | `RI` |
| RI | `ri.foster.last_sale` | `ri.foster.parcels` | 1,057 in the data window (2,319 parcels) | `SLH_RECORD_DATE` (date field) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE` | none | `RI` |
| RI | `ri.portsmouth.last_sale` | `ri.portsmouth.parcels` | 9,544 (9,574) | `SALE_DATE` (ISO text) | `PRICE` | `Book` | none | `RI` |
| SC | `sc.beaufort.last_sale` | `sc.beaufort.parcels` | 138,522 (141,584) | `GisFile_SaleDate` (M/D/YYYY text) | `GisFile_SalePrice` | `GisFile_Book`, `GisFile_Page`, `GisFile_RecordDate` | none | `SC` |
| SC | `sc.berkeley.last_sale` | `sc.berkeley.parcels` | 122,695 (123,521) | `SaleDate` (date field) | `SalePrice` | `DeedBook`, `DeedPage` | none | `SC` |
| SC | `sc.dorchester.last_sale` | `sc.dorchester.parcels` | 76,399 (80,335) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED`, `RECORDING_` | seller, buyer | `SC` |
| SC | `sc.georgetown.last_sale` | `sc.georgetown.parcels` | 55,892 (57,312) | `SaleDate` (date field) | `SalePrice` | none | none | `SC` |
| SC | `sc.greenville.last_sale` | `sc.greenville.parcels` | 244,932 (244,932) | `DEEDDATE` (date field) | `SLPRICE` | `CUBOOK`, `CUPAGE` | none | `SC` |
| SC | `sc.lexington.last_sale` | `sc.lexington.parcels` | 147,082 (147,217) | `SaleDate` (date field) | `SalePrice` | `CAMA_DeedBook`, `CAMA_DeedPage` | none | `SC` |
| SC | `sc.mccormick.last_sale` | `sc.mccormick.parcels` | 12,538 (12,729) | `taxInstrmn` (M/D/YYYY text) | `taxConside` | `taxDeedBoo`, `taxDeedPag` | none | `SC` |
| SD | `sd.codington.last_sale` | `sd.codington.parcels` | 0 (18,486) | `INSTRUMENT` (M/D/YYYY text) | none | `BOOK`, `PAGE`, `DEED_TYPE` | none | `SD` |
| SD | `sd.miner.last_sale` | `sd.miner.parcels` | 0 (5,302) | `INSTRUMENT` (M/D/YYYY text) | none | `BOOK`, `PAGE`, `DEED_TYPE` | none | `SD` |
| TN | `tn.davidson.last_sale` | `tn.davidson.parcels` | 288,042 (288,093) | `OwnDate` (date field) | `SalePrice` | `OwnInstr` | none | `TN` |
| TN | `tn.hamilton.last_sale` | `tn.hamilton.parcels` | 170,316 (170,316) | `SALE1DATE` (date field) | `SALE1CONSD` | `SALE1BOOK`, `SALE1PAGE` | none | `TN` |
| TN | `tn.montgomery.last_sale` | `tn.montgomery.parcels` | 99,945 (99,962) | `SalesDate` (date field) | `SalesPrice` | `DeedBook`, `DeedPage`, `InstrumentNumber`, `InstrumentType` | `Grantor` | none yet |
| TN | `tn.washington.last_sale` | `tn.washington.parcels` | 61,159 (61,532) | `SALEDATE` (M/D/YYYY text) | `PRICE` | `DEEDBKPG` | none | `TN` |
| TX | `tx.travis.last_sale` | `tx.travis.parcels` | 360,384 (373,683) | `deed_date` (date field) | none | `deed_num`, `deed_book_id`, `deed_book_page` | none | `TX-COUNTIES` |
| VA | `va.albemarle.last_sale` | `va.albemarle.parcels` | 51,034 (51,036) | `lastsaledate` (date field) | `lastsaleprice` | none | none | `VA-COUNTIES` |
| VA | `va.botetourt.last_sale` | `va.botetourt.parcels` | 17,192 (21,613) | `Sale1D` (date field) | `Sale1Amt` | `Doc1Ref` | `Grantor1` | none yet |
| VA | `va.bristol.last_sale` | `va.bristol.parcels` | 13,585 (13,586) | `SALE_DATE` (M/D/YYYY text) | `SALE_PRICE` | `DEED_BK`, `DEED_PG` | none | none yet |
| VA | `va.chesapeake_city.last_sale` | `va.chesapeake_city.parcels` | 92,867 (92,870) | `TRANSFER` (date field) | `CONSIDERATION` | `DEEDBK`, `DEEDPG` | none | `VA-COUNTIES` |
| VA | `va.chesterfield.last_sale` | `va.chesterfield.parcels` | 150,442 (151,040) | `SaleDate` (ISO text) | `SalePrice` | `DeedBook`, `Page` | none | `VA-COUNTIES` |
| VA | `va.danville_city.last_sale` | `va.danville_city.parcels` | 24,520 (25,340) | `SALEDATE` (M/D/YYYY text) | `SALEPRICE` | `BOOK`, `PAGE` | none | `VA-COUNTIES` |
| VA | `va.fauquier.last_sale` | `va.fauquier.parcels` | 36,328 (36,328) | `LASTSALEDA` (ISO text) | `LASTSALEPR` | none | none | `VA-COUNTIES` |
| VA | `va.franklin_county.last_sale` | `va.franklin_county.parcels` | 49,027 (49,475) | `consider_1` (date field) | `considerat` | `deed_book`, `deed_page` | seller | not read yet |
| VA | `va.fredericksburg.last_sale` | `va.fredericksburg.parcels` | 9,301 (9,315) | `MostRecentSaleDate` (date field) | none | none | none | none yet |
| VA | `va.henrico.last_sale` | `va.henrico.parcels` | 124,391 (124,457) | `LAST_SALE_DATE` (date field) | `LAST_SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | `VA-COUNTIES` |
| VA | `va.culpeper.last_sale` | `va.culpeper.parcels` | 9,294 in the data window (17,617 parcels) | `Sale_Date_Start` (M/D/YYYY text) | `Sale_Price` | `Book`, `Page`, `Instr_Num` | none | `VA-COUNTIES` |
| VA | `va.lunenburg.last_sale` | `va.lunenburg.parcels` | 10,180 (16,429) | `Most_Recent_Sale_Date` (M/D/YYYY text) | `Most_Recent_Consideration` | `Most_Recent_Instrument` | `Most_Recent_Grantor` | none yet |
| VA | `va.manassas.last_sale` | `va.manassas.parcels` | 13,503 (13,646) | `SALE_DATE` (M/D/YYYY text) | `SALE_PRICE` | `DEED_BOOK_PAGE` | none | none yet |
| VA | `va.manassas_park.last_sale` | `va.manassas_park.parcels` | 5,142 (5,417) | `SALE_DATE_1` (date field) | `SALE_PRICE_1` | `DEED_BOOK`, `DEED_PAGE`, `VALIDITY_1` | none | none yet |
| VA | `va.mathews.last_sale` | `va.mathews.parcels` | 12,019 (12,163) | `Sale1D` (M/D/YYYY text (id windows)) | `Sale1Amt` | none | none | not read yet |
| VA | `va.mecklenburg.last_sale` | `va.mecklenburg.parcels` | 32,742 (34,461) | `TransferDate` (date field) | `Consideration` | `InstrumentNumber` | `Grantor` | none yet |
| VA | `va.montgomery.last_sale` | `va.montgomery.parcels` | 45,830 (45,841) | `SALE_DATE` (DD-MON-YY text (id windows)) | `NSALE_PRIC` | `DEEDBOOK`, `DEEDPAGE` | none | `VA-COUNTIES` |
| VA | `va.new_kent.last_sale` | `va.new_kent.parcels` | 12,698 in the data window (18,993) | `SLH_SALE_DATE` (date field) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE` | none | `VA-COUNTIES` |
| VA | `va.orange.last_sale` | `va.orange.parcels` | 17,973 (22,632) | `LatestSaleDate` (date field) | `LatestSalePrice` | `Deed` | none | none yet |
| VA | `va.pittsylvania.last_sale` | `va.pittsylvania.parcels` | 0 (50,381) | `Date_Recorded` (date field) | `Sale_Price` | none | none | none yet |
| VA | `va.pulaski.last_sale` | `va.pulaski.parcels` | 22,401 (26,954) | `pxfer_date` (date field) | `considerat` | `deed_type`, `deed_book`, `deed_page` | `grantor` | none yet |
| VA | `va.roanoke_city.last_sale` | `va.roanoke_city.parcels` | 44,517 (44,522) | `SALEDATE1` (date field) | `SALEAMT1` | `DOCNUM1` | `GRANTOR1` | none yet |
| VA | `va.roanoke_county.last_sale` | `va.roanoke_county.parcels` | 47,261 (47,572) | `SaleDateYMD1` (date field) | `SalePrice1` | `SaleLegalReference1`, `SaleInstrumentType1` | none | `VA-COUNTIES` |
| VA | `va.shenandoah.last_sale` | `va.shenandoah.parcels` | 37,644 (38,675) | `SaleDate` (date field) | none | `MDBOOK`, `MDPAGE` | none | none yet |
| VA | `va.smyth.last_sale` | `va.smyth.parcels` | 35,365 (35,841) | `Sale_Date` (date field) | `Sale_Price` | `INSTRUMENT`, `Deed_Book`, `Deed_Page` | `Grantor` | none yet |
| VA | `va.spotsylvania.last_sale` | `va.spotsylvania.parcels` | 69,550 (69,550) | `TRANSFERDATE` (M/D/YYYY text) | `SALEPRICE` | `BOOKNUM`, `PAGE` | none | `VA-COUNTIES` |
| WA | `wa.skagit.last_sale` | `wa.skagit.parcels` | 69,454 (83,103) | `SaleDate` (date field) | `SalePrice` | `SaleDeedType` | none | none yet |
| WA | `wa.thurston.last_sale` | `wa.thurston.parcels` | 82,564 (131,382) | `SALE_DATE` (M/D/YYYY text) | `SALE_PRICE` | none | seller | `WA` |
| NC | `nc.craven.property_sales` | `nc.craven.parcels` | 195,585 sales, every transfer | `SALE_DATE` | `STPRIC` | book/page | seller, buyer | none yet |
| GA | `ga.cobb.parcel_sales` | `ga.cobb.parcels` | 946,493 sales, every sale | `SALEDT` | `PRICE` | none | none | `GA` |
| GA | `ga.richmond.property_sales` | `ga.richmond.parcels` | 114,741 sales | `saledate` | `saleprice` | book/page | seller, buyer | `GA` |
| KS | `ks.atchison.last_sale` | `ks.atchison.parcels` | 9,879 rows | `SaleDate` | `Price` | none | none | none yet |
| CA | `ca.alameda.ownership_transfers` | `ca.alameda.parcels` | 197,567 rows, 2 years | `transfer_dt` | `value_from_trans_tax` | document number | none | `CA` |
| NE | `ne.lancaster.recent_sales` | `ne.lancaster.parcels` | 3,582 sales, 1 year | `SaleDate` | `SalePrice` | instrument number | seller, buyer | `NE-COUNTIES` |
| OH | `oh.harrison.property_sales` | `oh.harrison.parcels` | 57,952 rows | `RESASALDTE` | `RESAAMOUNT` | conveyance number | seller, buyer | `OH` |
| OH | `oh.lucas.parcel_sales` | `oh.lucas.parcels` | 63,026 sales | `TRANSDT` | `SALEAMNT` | conveyance number | seller, buyer | `OH` |
| OH | `oh.seneca.valid_sales` | `oh.seneca.parcels` | 880 sales of 2025 | `F2025_Va_11` | `F2025_Va_13` | volume/page | none | `OH` |
| PA | `pa.berks.deed_transfers` | `pa.berks.parcels` | 709 deeds, 4 weeks (Nov 23 to Dec 18, 2026), grows weekly | `recorded` | `price` | instrument number | grantors, grantees | `PA` |
| OR | `or.benton.parcel_sales` | `or.benton.parcels` | 7,640 sales | `DATE_SALE` | `SALE_PRICE` | deed number | none | none yet |
| VA | `va.albemarle.property_sales` | `va.albemarle.parcels` | 175,663 rows, every transfer | `saledate` | `saleprice` | book/page | none | `VA-COUNTIES` |
| WA | `wa.cowlitz.parcel_sales` | `wa.cowlitz.parcels` | 10,959 sales | `SaleDate` | `SalePrice` | excise number | none | none yet |
| WA | `wa.spokane.property_sales` | `wa.spokane.parcels` | about 153,000 sales, 2015 on | `document_date` | `gross_sale_price` | excise affidavit number | none | `WA` |
| NC | `nc.forsyth.property_sales` | `nc.statewide.parcels` | 82,707 transfers since 2021 | `XFER_XFERDATE` | `XFER_SALEPRICE` | book, page | none | `NC` |
| NC | `nc.burke.property_sales` | `nc.statewide.parcels` | 1,669 transfers, June 2023 to May 2024 | `DATE` | `Sale_Price` | `BK_PG`, `TYPE` | `GRANTOR` (and the buyer, `GRANTEE`) | `NC` |
| AL | `al.colbert.last_sale` | `al.colbert.parcels` | 24,100 (43,381) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | none yet |
| AL | `al.cullman.last_sale` | `al.cullman.parcels` | 55,986 (63,048) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | `AL` |
| AL | `al.franklin.last_sale` | `al.franklin.parcels` | 23,063 (23,536) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | none yet |
| AL | `al.lawrence.last_sale` | `al.lawrence.parcels` | 19,782 (25,218) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | none yet |
| AL | `al.marshall.last_sale` | `al.marshall.parcels` | 50,445 (62,183) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | `AL` |
| AL | `al.talladega.last_sale` | `al.talladega.parcels` | 50,270 (58,013) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | `AL` |
| AL | `al.winston.last_sale` | `al.winston.parcels` | 27,578 (31,459) | `DeedRecorded` (date field) | none | `DeedBook`, `DeedPage` | none | none yet |
| AL | `al.calhoun.last_sale` | `al.calhoun.parcels` | 57,504 (75,194) | `SALE_DATE` (date field) | `SALE_PRICE` | `LAST_DEED_BOOK`, `LAST_DEED_PAGE`, `GOOD_SALE` | none | none yet |
| AL | `al.st_clair.last_sale` | `al.st_clair.parcels` | 53,941 (61,242) | `SALE_DATE` (date field) | `SALE_PRICE` | `LAST_DEED_`, `LAST_DEED1`, `GOOD_SALE` | none | none yet |
| AL | `al.hale.last_sale` | `al.hale.parcels` | 15,576 (16,418) | `DEED_DATE` (date field) | none | `DEED_BOOK`, `DEED_PAGE` | none | none yet |
| MI | `mi.mason.last_sale` | `mi.mason.parcels` | 18,503 (24,760) | `LatestSale` (date field) | `SalePrice` | `Liberpage` | `Grantor` | none yet |
| MI | `mi.oceana.last_sale` | `mi.oceana.parcels` | 13,415 (26,672) | `SaleDate` (date field) | `SalePrice` | `Liber_Page` | `Grantor` | none yet |
| MI | `mi.manistee.last_sale` | `mi.manistee.parcels` | 15,677 (24,693) | `lastSaleDa` (date field) | `lastSalePr` | none | none | none yet |
| VA | `va.halifax.last_sale` | `va.halifax.parcels` | 37,676 (38,209) | `SALE_DATE_1` (MMDDYYYY text) | `SALE_PRICE_1` | `BOOK_PAGE_1`, `VALIDITY_CODE_1` | none | none yet |
| VA | `va.lynchburg_city.last_sale` | `va.lynchburg_city.parcels` | 32,166 (32,621) | `Sale1dt` (date field) | `Sale1Amt` | none | `Grantor1` | `VA-COUNTIES` |
| VA | `va.campbell.last_sale` | `va.campbell.parcels` | 34,886 (37,742) | `SALE1D` (date field) | `SALE1AMT` | `INSTRUMENT` | `GRANTOR1` | none yet |
| LA | `la.de_soto.last_sale` | `la.de_soto.parcels` | 36,008 (42,019) | `SaleDate` (date field) | `SalesPrice` | `DeedNumber`, `Book`, `Page`, `Qualified` | none | none yet |
| LA | `la.terrebonne.last_sale` | `la.terrebonne.parcels` | 54,451 (55,552) | `SaleDate` (date field) | `SalesPrice` | `DeedNumber`, `Book`, `Page`, `Qualified` | none | none yet |
| NM | `nm.lea.last_sale` | `nm.lea.parcels` | 42,415 (44,036) | `GPRDAT` (YYYYMMDD) | none | none | none | none yet |
| PA | `pa.wyoming.last_sale` | `pa.wyoming.parcels` | 16,564 (16,796) | `Sale_Date` (date field) | `Sale_Price` | `Deed_Book_` | none | none yet |
| PA | `pa.juniata.last_sale` | `pa.juniata.parcels` | 13,523 (13,624) | `Sale_Date` (date field) | `Sale_Price` | `Deed_Book`, `Deed_Page`, `Instrument` | `Grantor` | none yet |
| PA | `pa.potter.last_sale` | `pa.potter.parcels` | 16,035 (17,702) | `Sale_Date` (date field) | `Sale_Amount` | `Deed_Book`, `Deed_Page` | none | none yet |
| PA | `pa.tioga.last_sale` | `pa.tioga.parcels` | 26,848 (27,291) | `SLH_SALE_DATE` (date field) | `SLH_PRICE` | `SLH_BOOK_PG`, `SLH_INSTRUMENT`, `SLH_QUALIFIED` | none | none yet |
| PA | `pa.union.last_sale` | `pa.union.parcels` | 20,246 (20,403) | `SALE_DATE` (M/D/YYYY text) | `PRICE` | `BOOK`, `PAGE` | none | none yet |
| KS | `ks.montgomery.last_sale` | `ks.montgomery.parcels` | 5,468 (23,124) | `SaleDate` (date field) | `SalePrice` | `Book`, `Page`, `ValidSale` | none | none yet |
| KS | `ks.doniphan.last_sale` | `ks.doniphan.parcels` | 6,614 (7,894) | `SaleDate` (date field) | `Price` | `Book`, `Page`, `TransferValidityDesc` | none | none yet |
| KS | `ks.republic.last_sale` | `ks.republic.parcels` | 6,277 (7,279) | `SaleDate` (date field) | `Price` | `Book`, `Page`, `TransferValidityDesc` | none | none yet |
| KY | `ky.laurel.last_sale` | `ky.laurel.parcels` | 31,931 (33,020) | `Sale1Date` (M/D/YYYY text) | `Sale1Price` | `Deed`, `Sale1Reason` | none | none yet |
| TX | `tx.jefferson.last_sale` | `tx.jefferson.parcels` | 128,635 (128,635) | `deed_dt` (text) | none | `deed_type_cd`, `deed_num`, `deed_book_page` | `grantor_cv` | none yet |
| TX | `tx.grayson.last_sale` | `tx.grayson.parcels` | 92,411 (93,899) | `DeedDate` (M/D/YYYY text) | none | `DeedVolume`, `DeedPage`, `DeedNumber` | none | none yet |
| TX | `tx.denton.last_sale` | `tx.denton.parcels` | 361,845 (387,777) | `deedDt` (YYYYMMDD) | none | `instrumentNum`, `page`, `deedType` | none | none yet |
| SC | `sc.barnwell.last_sale` | `sc.barnwell.parcels` | 16,586 (16,761) | `Instrmnt_Dt_YYYYMMDD` (YYYYMMDD) | none | `Deed_Book`, `Deed_Page`, `True_Sale_Code` | none | none yet |
| SC | `sc.hampton.last_sale` | `sc.hampton.parcels` | 14,031 (15,985) | `Instrmnt_Dt` (YYYYMMDD) | none | `Deed_Book`, `Deed_Page`, `True_Sale` | none | none yet |
| ND | `nd.bismarck.last_sale` | `nd.bismarck.parcels` | 27,636 (27,636) | `SALE_DATE` (text) | `SALE_PRICE` | none | none | none yet |
| IN | `in.allen.last_sale` | `in.allen.parcels` | 161,488 (166,726) | `TransferDate` (date field) | none | none | none | none yet |
| MO | `mo.callaway.last_sale` | `mo.callaway.parcels` | 25,559 (26,674) | `SALE_DATE` (date field) | `SALE_AMOUNT` | `RECORDING`, `SALE_TYPE` | `SELLER` | none yet |
| MO | `mo.warren.last_sale` | `mo.warren.parcels` | 26,978 (27,295) | `SALE_DATE` (date field) | `SALE_AMOUNT` | `RECORDING`, `SALE_TYPE` | `SELLER` | none yet |
| MO | `mo.cedar.last_sale` | `mo.cedar.parcels` | 11,757 (12,620) | `SALE_DATE` (date field) | `SALE_AMOUNT` | `RECORDING`, `SALE_TYPE` | `SELLER` | none yet |
| MO | `mo.macon.last_sale` | `mo.macon.parcels` | 13,576 (13,864) | `SALE_DATE` (date field) | `SALE_AMOUNT` | `RECORDING`, `SALE_TYPE` | `SELLER` | none yet |
| MO | `mo.pulaski.last_sale` | `mo.pulaski.parcels` | 19,409 (20,158) | `SALEDATE` (date field) | `SALEAMT` | `RECORDING` | none | none yet |
| MO | `mo.livingston.last_sale` | `mo.livingston.parcels` | 10,824 (10,884) | `SALEDATE` (date field) | `SALEAMT` | `RECORDING` | none | none yet |
| MO | `mo.ralls.last_sale` | `mo.ralls.parcels` | 9,432 (9,540) | `SALEDATE` (date field) | `SALEAMT` | `RECORDING` | none | none yet |
| MO | `mo.atchison.last_sale` | `mo.atchison.parcels` | 5,789 (6,179) | `REALDATA_SALEDATE` (date field) | `REALDATA_SALEAMT` | `REALDATA_RECORDING` | none | none yet |
| TN | `tn.sevier.last_sale` | `tn.sevier.parcels` | 84,257 (86,193) | `SALEDATE` (date field) | `PRICE` | `DEED_BOOK`, `DEED_PAGE`, `TYPEINSTR` | none | none yet |
| TN | `tn.hamblen.last_sale` | `tn.hamblen.parcels` | 30,983 (30,983) | `V_SALEDATE` (M/D/YYYY text) | `V_PRICE` | `V_DEEDBKPG` | none | none yet |
| OR | `or.baker.last_sale` | `or.baker.parcels` | 16,682 (16,682) | `SALEDATE` (YYYYMMDD) | `SALEPRICE` | none | none | none yet |

## Assessor layers' last sales, southern counties (2026-12-23)

Five more county parcel layers in Louisiana, read the same way: one DEED per parcel
and sale date, the price as printed, no parties. Two differences from the tables above: only sales
dated 2016-12-11 on are read (the project's data window), and only rows with a price above zero.
No run reads them yet: their parcel keys are those of configs on branch
`claude/county-parcels-r2-1797615061`, not on main.
Counts are the sales loaded on 2026-12-23: where a parcel has several shapes with the same sale, it
counts once. Jefferson Davis has no sale after 2022.

| State | Source id | Rows with a price in the window (of all) | Date | Price | Reference | Parties |
|---|---|---|---|---|---|---|
| LA | `la.acadia.last_sale` | 8,288 (46,684) | `transfer_date` | `purchase_price` | `instru_no` | none |
| LA | `la.jefferson_davis.last_sale` | 1,870 (24,797) | `SaleDate` (M/D/YYYY text) | `SalesPrice` | `DeedNumber`, `Book`, `Page` | none |
| LA | `la.st_james.last_sale` | 1,832 (10,489) | `TransferDa` | `Purchase_P` | `Instrument`, `Book`, `Page` | none |
| LA | `la.west_baton_rouge.last_sale` | 1,867 (13,181) | `AISSaleDat` | `AISSalesPr` | `AISDeedNum`, `AISBook`, `AISPage` | none |
| LA | `la.west_feliciana.last_sale` | 1,591 (6,611) | `SaleDate` | `SalesPrice` | `Book`, `Page` | none |

## Added in batch 1

One live fetch per source on 2026-12-10 (the partition named), normalized with the adapter:

| Source | Live fetch | Rows | Priced | Lots linked |
|---|---|---|---|---|
| `nj.treasury.sr1a` | `YTDSR1A2027`, county 13 (Monmouth) | 4,283 | 4,283 | 4,370 |
| `az.maricopa.last_sale` | deeds recorded in 2024 | 135,349 | 65,272 | 135,349 |
| `co.statewide.last_sale` | sales dated 2024 | 77,484 rows, 76,876 sales (repeated rows merged) | 58,705 | 76,876 |
| `mn.statewide.last_sale` | sales dated 2024 | 56,838 rows, 56,809 sales | 49,515 | 56,809 |
| `ne.statewide.last_sale` | sales dated 2024 | 66,033 | 41,102 | 66,033 |
| `ma.statewide.last_sale` | object ids 1,500,000-1,501,999 | 1,944 | 1,690 | 1,944 |

The SR1A files counted whole (downloaded 2026-12-10, parsed with the adapter, no network):
Sales2020 204,689 deeds; Sales2021 244,019; Sales2022 246,261; Sales2023 194,389; Sales2024
167,598; Sales2025 171,949; Sales2026 170,664; YTDSR1A2027 46,612. Together 1,446,181 deeds
recorded 2019-2026 (2 in 2018), 1,422,932 with a reported price above zero, 1,497,181 lot
links.

The four "last sale" sources read the sale columns of parcel layers the project already loads
(`ma.statewide.parcels`, `co.statewide.parcels`, `mn.statewide.parcels`,
`ne.statewide.parcels`, `az.maricopa.parcels`), keyed exactly as those layers key their
parcels: the new lien-config key `county_from` reads a row's county the way the named parcel
layer does (its field and code_map), and `config/deeds` now windows an ArcGIS layer's
`M/D/YYYY` text dates by year with `LIKE '%/<year>'` (Colorado). Massachusetts is read in
object id windows (new `partition: oid`): its `LS_DATE` is text, so a date window pages by
offset over an unindexed scan (about 50 seconds a page at offset 5,000; a month of 9,883 rows
took 631 seconds), while a 2,000-id window answers in about 5 seconds (1,281 windows).

## States where sale prices are not public

These states do not require the price on the deed or keep the price statement confidential,
so no sale price exists in public records to load; none is loaded. The list is the one
secondary sources agree on (2025-2026 guides and a Florida State University working paper,
Feb. 2025); the statutes were not read in this batch.

| State | What the sources say | What this repo holds |
|---|---|---|
| AK | no price disclosure | parcel layers, no price columns |
| ID | no price disclosure | `id.statewide.parcels`, no price |
| KS | sales validation questionnaire goes to the assessor; not public | no price |
| LA | no disclosure required (some sources: price public only when the act of sale states it) | Livingston and Tangipahoa parish layers' sale columns are loaded (`la.*.last_sale`, batch 2); Ascension's stop in 2017 and are not |
| MS | no price disclosure | `ms.statewide.parcels`, no price |
| MO | no statewide disclosure; some counties (sources name St. Louis County and Jackson County) require it | no price loaded |
| MT | realty transfer certificate to the state; price not public | `mt.statewide.parcels`, no price |
| NM | sworn transfer declaration to the assessor; not public | no price |
| ND | listed as non-disclosure by most sources (one says it changed in 2013) | `nd.statewide.parcels`, no price column; `nd.cass.property_sales` has prices for Cass County outside Fargo |
| TX | no price disclosure; appraisal districts' sale data are confidential | CAD rolls and `tx.harris.clerk.rp` carry no price |
| UT | no price disclosure | `ut.utah.recorder_index` carries no price |
| WY | statement of consideration to the assessor; not public | `wy.statewide.parcels` (its fields were not listed: the layer did not answer on 2026-12-10) |

Some lists also name Indiana (its sales disclosure forms are published: `in.dlgf.sales_disclosures`)
and South Dakota (Beadle, Codington and Miner county layers carry a sale price column; checked
in batch 2 and not loaded, see below).

## Checked in batch 1 and not loaded

| Candidate | Why not |
|---|---|
| Wisconsin DOR real estate transfer returns (eRETR) | Rechecked 2026-12-22: monthly statewide CSV/XML files (Jan 2021 to Nov 2026, about 15k returns and 20 MB a month; grantor and grantee names and addresses, parcel, price, document type) download through a guest (not logged-on) My Tax Account session (tap.revenue.wi.gov): no login, no CAPTCHA in the flow, robots 404. The DOR site terms say its material is "for the noncommercial use of the general public": owner's call before loading. |
| Minnesota eCRV weekly sales extract | Given on request (ecrv.support@state.mn.us); the public eCRV search is per record. Phase 2. Statewide MN prices come from `mn.statewide.last_sale` instead (60 counties). |
| New York ORPTS SalesWeb (sales outside NYC, 10 years) | Rechecked 2026-12-22: no longer behind a login; an anonymous JSON service (`pad.tax.ny.gov/api/nimu-pad-sales-web/...`) answers searches by county and sale-date range (2,739,375 sales since 2016-11; buyer and seller names, price, SWIS and print key, address). The tax.ny.gov copyright page says the material "is not to be reproduced, used, or disclosed except upon written authorization": owner's call before loading. |
| King County WA assessor sales | The data download page requires accepting an acknowledgment of RCW 42.56.070(9) (no use of lists of individuals for commercial purposes) before the files. Not loaded. |
| Connecticut OPM "Real Estate Sales 2001-2024 GL" (data.ct.gov 5mzw-sjtu) | Town, address, price and dates, but no parcel id: it can be linked only by address. Checked in batch 2: not linked (see below). |
| Maine GeoLibrary last sale (`me.statewide.parcels` LS_PRICE) | 66,078 of 522,253 rows have a price above zero. Loaded 2026-12-23 as `me.statewide.last_sale`, sales from 2016-12-11 on. |
| Wayne County MI parcel layer (sale_date, amt_sale_price; 273,969 priced) | Detroit's own sales are loaded (`mi.detroit.property_sales`); loaded in batch 2 as `mi.wayne.last_sale`. |
| `nj.statewide.parcels` MOD-IV last sale (SALE_PRICE, DEED_DATE) | The SR1A file carries every deed since 2019 with its price. |

`www.nj.gov` answers bursts of downloads with a bot check's HTML page (Imperva); the SR1A
adapter spaces requests 30 seconds apart and fails a partition whose body is not a zip, so a
build retries it rather than reading the page.

## Batch 2: loaded sales sources wired into their runs

Each was loaded but read by no run. Checked 2026-12-10 that the source keys lots as the run's
owner layer keys parcels (a live sample of both ids, or the same layer):

| Source | Run | Key check |
|---|---|---|
| `nv.clark.property_sales` | `NV-COUNTIES` | PARCEL is the 11-digit APN padded with spaces; `nv.clark.parcels` PARCEL the same digits (whitespace is removed from both) |
| `nv.douglas.property_sales` | `NV-COUNTIES` | Property ID = `nv.douglas.assessor_roll` Property ID (19,158 of 19,759 parcels) |
| `co.washington.property_sales` | `CO` | Property ID = `co.statewide.parcels` parcel_id (73 of 80 sampled) |
| `fl.franklin.property_sales` | `FL` | Property ID without dashes = `fl.statewide.parcels` PARCEL_ID (79 of 80 sampled) |
| `nv.humboldt.property_sales` | `NV-COUNTIES` | Property ID without dashes = `nv.humboldt.parcels` Name (90 of 90 sampled) |
| `nv.lander.property_sales` | `NV-COUNTIES` | Property ID = `nv.lander.parcels` dsp_strap (84 of 90 sampled) |
| `co.weld.property_sales` | `CO` | PARCELNO = `co.statewide.parcels` parcel_id (12-digit Weld parcel number) |
| `mn.minneapolis.property_sales` and its 2002-2016, 2014-2015 and 2017 layers | `MN` | PIN cut or padded to the 13-digit Hennepin PIN = `mn.metro.parcels` COUNTY_PIN |
| `oh.cuyahoga.parcel_sales` | `OH-COUNTIES` | PARCEL_ID ('00101007') = `oh.cuyahoga.parcels` parcel_id |
| `oh.clermont.property_sales` | `OH`, `OH-COUNTIES` | parid = `oh.clermont.parcels` PIN |
| `oh.franklin.transfers_010`, `_020_277`, `_410_610` | `OH-COUNTIES` | parcel number rewritten to `oh.franklin.parcels` PARCELID |
| `oh.stark.property_sales` | `OH-COUNTIES` | PARID = `oh.stark.parcels` PIN |
| `or.jackson.latest_sales` | `OR` | AccountId = `or.jackson.parcels` ACCOUNT |
| `ne.lancaster.property_sales_2013_2018` | `NE-COUNTIES` | Parcel_ID without dashes = `ne.lancaster.parcels` PARCELID |
| `sc.spartanburg.last_deed`, `sc.york.last_deed` | `SC` (York's replaced in the match by `sc.york.sales_history`) | the owner layers themselves |
| `sc.york.sales_history` | `SC` | the assessor's property number, looked up in the PropMain table = `sc.york.parcels` ParcelID |
| `ga.dekalb.sales_history` | `GA` | PARID = `ga.dekalb.parcels` PARCELID |
| `mn.wright.sales_history` | `MN` | PARID = `mn.statewide.parcels` county PIN |
| `oh.meigs.transfers` | `OH` | Parcel without dashes = `oh.meigs.parcels` ParcelID |
| `va.virginia_beach.property_sales` | `VA-COUNTIES` | GPIN ('24251321530000') = `va.virginia_beach_city.parcels` PARCELID |
| `va.lynchburg.last_sale` | `VA-COUNTIES` | the owner layer itself |
| `dc.otr.property_sales` | `DC` | SSL = `dc.statewide.parcels` SSL |
| `pa.hampton_twp.property_sales` (Hampton Township, 25,287 deeds 1931 to 2026 with seller and buyer) | `PA-ALLEGHENY` | PARCELID '618-H-228' written as `pa.allegheny.parcels` PIN '0618H00228000000' (195 of 200 sampled parcels are in that layer) |
| `pa.allegheny.property_sales` | `PA-ALLEGHENY` | PARID = `pa.allegheny.parcels` PIN (16 characters, '0102P00193000000') |
| `il.ptax.transfers` | `IL-COUNTIES` (added; `IL-COOK` already read it) | primary PIN, no dashes = `il.coles.parcels`, `il.ogle.parcels` Parcel (8,731 of 9,778 Coles deeds, 10,273 of 11,043 Ogle deeds, 2017 on) |
| `mo.greene.last_sale` | `MO` | PIN = `mo.greene.parcels` PIN (12 digits) |
| `mo.st_charles.wentzville_sales_1` to `_4` | `MO` | Parcel_ID = `mo.st_charles.parcels` Parcel_ID |
| `mo.st_louis_city.property_sales` | `MO` | parcelnumber = `mo.st_louis_city.parcels` HANDLE (11 digits) |
| `nd.ramsey.recorded_sales` | `ND` | PARCEL '26-0000-07161-000', the county tax roll's number (40 of 60 found in `nd.statewide.parcels`, 2026-12-23) |
| `nm.colfax.last_deed`, `nm.torrance.last_deed`, `nm.torrance.last_deed_2024` | `NM` | UPC, the number of the county's own parcels in `nm.colfax.parcels` and `nm.torrance.parcels` |
| `sd.beadle.last_deed` | `SD` | RECORD = `sd.beadle.parcels` PARCEL_ID (40 of 40 tested, 2026-12-23) |
| `sd.dor.property_sales_2021_2022` | `SD` | Parcel No., as in `sd.dor.property_sales`. Ids of 20 characters are cut off in the file and left unlinked |
| `sd.dor.property_sales` | `SD` | StatePID: the county's own number in Beadle, Deuel, Edmunds, Grant, Hamlin, Hand, Kingsbury and Lincoln (51 to 94% of the 2025 numbers found, 2026-12-23), another number in Minnehaha and Pennington (none found), the rest not compared |
| `sd.lincoln.property_sales` | `SD` | PARCEL_ID = `sd.lincoln.parcels` Parcel_ID (45 of the 51 newest parcel ids tested were on the layer, 2026-12-23) |
| `sd.minnehaha.*` sales (7) | `SD` | TAG = `sd.minnehaha.parcels` TAG inside Sioux Falls (26 to 36 of 40 tested per layer, 2026-12-23), `sd.minnehaha_county.parcels` TAG outside it |
| `sd.pennington.last_deed` | `SD` | the owner layer itself |
| `wy.converse.last_deed`, `wy.sheridan.last_deed`, `wy.hot_springs.last_deed` | `WY` | the 14-digit state parcel number = `wy.statewide.parcels` parcelnb (58, 59 and 56 of 60 tested, 2026-12-23) |
| `wy.green_river.last_deed` | `WY` | the same 14-digit number (60 of 60 tested, 2026-12-23) |
| `wy.natrona.parcel_deeds` | `WY` | the same 14-digit number (57 of 60 tested, 2026-12-23) |
| `wa.grant.parcel_sales` | `WA` | PARCELNUMBER = `wa.grant.parcels` PARCEL (9 digits) |
| `fl.dor.sdf` | `FL` | `<FIPS5>-<PARCEL_ID>`, the key of `fl.dor.nal` (the same DOR roll) |
| `md.sdat.transfers_1`, `_2`, `_3` | `MD-COUNTIES` (added; `MD-BALTIMORE` already read them) | SDAT's acctid ('2201003739', '2305028280') = the Washington (CountyCode + TaxAccNo), Wicomico, Charles and St. Mary's layers' keys; Montgomery's DISTRICT + ACCT lacks SDAT's county code '16', so Montgomery gets `md.montgomery.last_sale` instead |

Not wired: `va.fairfax.real_estate_sales` (no run has a Fairfax owner layer),
`va.bedford.transfers_1`-`_3` and `va.roanoke_city.property_transfers` (no Bedford or Roanoke City
owner layer; keyed as `va.bedford.parcels` MapLink and `va.roanoke_city.parcels` TAXID will be),
`wa.benton.sales_history` (no Benton owner layer) and `wa.clark.taxlot_sales` (keyed to
`wa.statewide.parcels`, which no run reads as owners). The seven `wa.<county>.property_sales`
(TaxSifter) wait for a parcel layer of their counties. These configs did not change, so no
live fetch was made for them.

## Batch 2: county layers checked and not mapped

| Layer | Why not |
|---|---|
| `ga.chatham.parcels` | The sale date is three number fields (Sale_YY, Sale_MM, Sale_DD); no config key composes a date from parts. |
| `la.ascension.parcels` | SaleDate is not kept current: 897 sales dated 2017, 6 in 2018, none in 2019-2025, plus dates in 2029 and 2054 (2026-12-10), so it is not the parcel's latest sale. |
| `md.washington.parcels`, `md.wicomico.parcels` | Their sale columns are SDAT's; read through `md.sdat.transfers_1`-`_3` (same keys, with the grantor), now wired into `MD-COUNTIES`. |
| `ne.cass.parcels` | Cass County's sales are in `ne.statewide.last_sale`, which the same runs read. |
| `oh.franklin.parcels` | SALEDATE / SALEPRICE is the latest of the transfers `oh.franklin.transfers_*` carry in full. |
| `oh.summit.parcels` | SaleDate holds a year only ('2024'), on 17,256 of 260,934 rows. |
| `ok.oklahoma.parcels` | saledate holds a year only; RecordedDate is filled on 592 rows. |
| `or.marion.parcels` | SALEPRICE with no sale date, and no run reads Marion owners. |
| `sc.lancaster.parcels` | LegalRefDate (the current deed's date) is blank on all 31,436 rows. |
| `sc.pickens.parcels` | SALEDT is blank on all 66,842 rows. |
| `sd.beadle.parcels` | SALE_DATE is blank and INSTRUMENT holds dates ('07/14/2026'): the columns do not hold what their names say. |
| `sd.codington.parcels`, `sd.miner.parcels` | SALE_YEAR only, no sale date. |
| `tn.williamson.parcels` | Consideration and deed book and page, but no date field. |

## Connecticut sales history by address: not linked

The OPM file (data.ct.gov 5mzw-sjtu: town, address, price, recorded date, 2001-2024) names no
parcel. The repo has no deterministic rule that links an instrument to a parcel by address:
address keys (`addr_key`, `situs_key` in `equity.matching.resolve`) grade a debtor against an
owner, and `instrument_parcel.method` allows only `book_page_xref`, `assessor_deed_ref`,
`legal_desc_rule`, `index_parcel_id` and `manual` (`V0004__instruments.sql`). Linking the file
needs a new rule and method value the owner approves, including what an address shared by
several parcels (condominium units) or a parcel with no situs links to. Connecticut's latest
sale per parcel stays read through `ct.cama.sales`.

## Added in batch 2

One live fetch per new source on 2026-12-10 (the partition its fixture was recorded from, read
whole), normalized with the adapter. Rows a parcel drawn as several polygons repeats are one
instrument (same parcel and sale date).

| Source | Live fetch | Rows | Instruments | Priced | Lots linked |
|---|---|---|---|---|---|
| `al.morgan.last_sale` | sales dated 2025 | 2,557 | 2,314 | 2,314 | 2,314 |
| `ga.bibb.last_sale` | sales dated 2024 | 2,882 | 2,747 | 1,900 | 2,747 |
| `ga.clayton.last_sale` | sales dated 2025 | 5,603 | 5,603 | 2,999 | 5,603 |
| `in.vanderburgh.last_sale` | sales dated 2025 | 4,040 | 4,040 | 3,954 | 4,040 |
| `ia.scott.last_sale` | sales dated 2025 | 2,850 | 2,850 | 1,542 | 2,850 |
| `ia.woodbury.last_sale` | sales dated 2025 | 3,998 | 3,998 | 1,652 | 3,998 |
| `ky.boone.last_sale` | sales dated 2025 | 3,709 | 3,709 | 3,322 | 3,709 |
| `la.livingston.last_sale` | object ids 0-1,999 | 1,620 | 1,581 | 917 | 1,581 |
| `la.tangipahoa.last_sale` | sales dated 2025 | 4,507 | 4,110 | 2,523 | 4,110 |
| `md.montgomery.last_sale` | sales dated 2025 | 14,404 | 14,403 | 8,176 | 14,403 |
| `md.baltimore_city.last_sale` | object ids 0-1,999 | 1,999 | 1,992 | 1,431 | 1,992 |
| `mi.grand_traverse.last_sale` | sales dated 2025 | 1,841 | 1,841 | 977 | 1,841 |
| `mi.wayne.last_sale` | sales dated 2025 | 24,987 | 24,987 | 17,315 | 24,987 |
| `nv.washoe.last_sale` | sales dated 2025 | 8,877 | 8,877 | 8,877 | 8,877 |
| `oh.fairfield.last_sale` | sales dated 2025 | 5,252 | 5,252 | 3,045 | 5,252 |
| `oh.greene.last_sale` | sales dated 2025 | 2,926 | 2,926 | 2,926 | 2,926 |
| `oh.holmes.last_sale` | sales dated 2025 | 1,738 | 1,738 | 958 | 1,738 |
| `oh.lorain.last_sale` | sales dated 2025 | 230 | 217 | 146 | 217 |
| `oh.mahoning.last_sale` | sales dated 2025 | 10,099 | 10,079 | 4,912 | 10,079 |
| `oh.tuscarawas.last_sale` | sales dated 2025 | 3,921 | 3,921 | 1,951 | 3,921 |
| `or.josephine.last_sale` | sales dated 2025 | 202 | 202 | 202 | 202 |
| `or.klamath.last_sale` | sales dated 2025 | 2,078 | 2,078 | 2,078 | 2,078 |
| `or.multnomah.last_sale` | sales dated 2025 | 10,724 | 10,724 | 10,690 | 10,724 |
| `or.yamhill.last_sale` | object ids 8,484,000-8,485,999 | 564 | 564 | 317 | 564 |
| `pa.berks.last_sale` | sales dated 2025 | 7,892 | 7,892 | 7,574 | 7,892 |
| `pa.chester.last_sale` | sales dated 2025 | 9,747 | 9,736 | 9,601 | 9,736 |
| `pa.cumberland.last_sale` | sales dated 2025 | 5,783 | 5,728 | 5,660 | 5,728 |
| `pa.franklin.last_sale` | sales dated 2025 | 3,779 | 3,776 | 2,744 | 3,776 |
| `pa.montgomery.last_sale` | sales dated 2025 | 13,957 | 13,911 | 13,163 | 13,911 |
| `pa.york.last_sale` | object ids 0-1,999 | 1,942 | 1,942 | 1,922 | 1,942 |
| `ri.portsmouth.last_sale` | sales dated 2025 | 667 | 667 | 288 | 667 |
| `sc.beaufort.last_sale` | sales dated 2025 | 11,686 | 11,109 | 10,304 | 11,109 |
| `sc.berkeley.last_sale` | sales dated 2025 | 11,464 | 11,464 | 9,744 | 11,464 |
| `sc.dorchester.last_sale` | sales dated 2025 | 6,335 | 6,332 | 5,616 | 6,332 |
| `sc.georgetown.last_sale` | sales dated 2025 | 3,729 | 3,705 | 3,262 | 3,705 |
| `sc.greenville.last_sale` | sales dated 2025 | 20,705 | 20,705 | 17,596 | 20,705 |
| `sc.lexington.last_sale` | sales dated 2025 | 11,637 | 11,632 | 11,632 | 11,630 |
| `tn.davidson.last_sale` | sales dated 2025 | 22,692 | 22,690 | 13,025 | 22,690 |
| `tn.hamilton.last_sale` | sales dated 2025 | 12,919 | 12,601 | 6,756 | 12,601 |
| `tn.washington.last_sale` | sales dated 2025 | 2,423 | 2,423 | 2,423 | 2,423 |
| `va.albemarle.last_sale` | sales dated 2025 | 3,954 | 3,954 | 2,482 | 3,954 |
| `va.chesterfield.last_sale` | sales dated 2025 | 10,700 | 10,566 | 7,023 | 10,566 |
| `va.fauquier.last_sale` | sales dated 2025 | 2,417 | 2,412 | 1,576 | 2,412 |
| `va.henrico.last_sale` | sales dated 2025 | 7,862 | 7,862 | 5,217 | 7,862 |
| `va.roanoke_county.last_sale` | sales dated 2022 | 2,481 | 2,439 | 1,445 | 2,439 |
| `va.spotsylvania.last_sale` | sales dated 2025 | 4,720 | 4,711 | 3,053 | 4,711 |
| `wa.thurston.last_sale` | sales dated 2025 | 4,159 | 4,061 | 4,061 | 4,061 |
| `ok.tulsa.last_sale` | object ids 0-1,999 | 1,118 | 1,118 | 923 | 1,118 |
| VA | `va.petersburg_city.last_sale` | `va.petersburg_city.parcels` | 14,385 (14,721) | `Sale_Date` (date field) | `Sale_Price` | `Document`, `Sale_Type` | none | `VA-COUNTIES` |
| VA | `va.salem_city.last_sale` | `va.salem_city.parcels` | 10,519 (10,683) | `date_of_transfer` (M/D/YYYY text) | `sale_price` | `deed_book_ref` | `prev_owner` | `VA-COUNTIES` |
| VA | `va.hopewell_city.last_sale` | `va.hopewell_city.parcels` | 10,249 (10,271) | `Sale1D` (M/D/YYYY text) | `Sale1Amt` | `Doc1Num`, `Doc1Ref` | none | `VA-COUNTIES` |
| AL | `al.macon.last_sale` | `al.macon.parcels` | 15,679 (18,517) | `DEED_DATE` (date field) | none | `DEED_BOOK`, `DEED_PAGE` | none | `AL` |
| VA | `va.wythe.last_sale` | `va.wythe.parcels` | 25,159 (28,460) | `LS_DATE` (date field) | `LS_PRICE` | `LS_BOOK`, `LS_PAGE` | none | `VA-COUNTIES` |
| SC | `sc.dillon.last_sale` | `sc.dillon.parcels` | 20,921 (20,921) | `taxSaleDat` (M/D/YYYY text) | `taxSalesPr` | `taxDeedBoo`, `taxDeedPag` | `taxPrevOwn` | `SC` |
| SC | `sc.williamsburg.last_sale` | `sc.williamsburg.parcels` | 18,927 (28,824) | `taxSaleDat` (M/D/YYYY text) | `taxSalesPr` | `taxDeedBoo`, `taxDeedPag` | none | `SC` |
| SC | `sc.kershaw.last_sale` | `sc.kershaw.parcels` | 40,294 (42,968) | `taxSaleDat` (date field) | `taxSalePri` | `taxDeedBoo`, `taxSaleTyp` | `taxGrantor` | `SC` |
| SC | `sc.edgefield.last_sale` | `sc.edgefield.parcels` | 19,400 (19,438) | `Instrmnt_D` (YYYYMMDD number) | `Considerat` | `Deed_Book`, `Deed_Page` | `Prev_Owner` | `SC` |
| OH | `oh.ashland.last_sale` | `oh.ashland.parcels` | 2,958 (36,231) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.champaign.last_sale` | `oh.champaign.parcels` | 2,091 (26,588) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.hocking.last_sale` | `oh.hocking.parcels` | 2,427 (23,158) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.jackson.last_sale` | `oh.jackson.parcels` | 2,594 (32,635) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.lawrence.last_sale` | `oh.lawrence.parcels` | 3,303 (55,944) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.marion.last_sale` | `oh.marion.parcels` | 2,410 (34,805) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.mercer.last_sale` | `oh.mercer.parcels` | 2,456 (25,786) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.morrow.last_sale` | `oh.morrow.parcels` | 3,305 (28,525) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.paulding.last_sale` | `oh.paulding.parcels` | 1,678 (17,963) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.perry.last_sale` | `oh.perry.parcels` | 2,439 (30,500) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.ross.last_sale` | `oh.ross.parcels` | 3,295 (45,164) | `PPSaleDate` (date field) | `PPAmount` | none | none | `OH` |
| OH | `oh.ashtabula.last_sale` | `oh.ashtabula.parcels` | 16,876 (16,876) | `Sale_Date` (date field) | `Sale_Price_Int` | none | none | `OH` |
| NH | `nh.rochester.last_sale` | `nh.rochester.parcels` | 13,328 (13,748) | `LegalRefDate` (date field) | `SalePrice` | `LegalReference`, `Salecode` | `Grantor` | `NH` |
| NH | `nh.bristol.last_sale` | `nh.bristol.parcels` | 1,333 (2,971) | `SALEDATE` (date field) | `SALEPRICE` | none | none | `NH` |
| NH | `nh.londonderry.last_sale` | `nh.londonderry.parcels` | 10,582 (10,870) | `SaleDate` (date field) | none | `BookPage` | none | `NH` |
| NH | `nh.dover.last_sale` | `nh.dover.parcels` | 8,235 (8,755) | `DEED_DATE` (YYYYMMDD number) | none | `DEED_BOOK`, `DEED_PAGE` | none | `NH` |
| NH | `nh.peterborough.last_sale` | `nh.peterborough.parcels` | 3,004 (3,083) | `SLH_SALE_DATE` (ISO text) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE`, `SLH_QUALIFIED` | none | `NH` |
| RI | `ri.glocester.last_sale` | `ri.glocester.parcels` | 4,105 (5,138) | `RDate` (date field) | `SaleP` | `Book`, `Page` | none | `RI` |
| ME | `me.orono.last_sale` | `me.orono.parcels` | 1,578 (2,254) | `SLH_SALE_DATE` (YYYY/MM/DD text) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE`, `SLH_QUALIFIED` | none | `ME` |
| ME | `me.brunswick.last_sale` | `me.brunswick.parcels` | 9,837 (10,098) | `SLH_SALE_DATE` (date field) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE` | none | `ME` |
| ME | `me.jay.last_sale` | `me.jay.parcels` | 1,841 (3,046) | `SaleDate` (date field) | `SalePrice` | `BookPage` | none | `ME` |
| ME | `me.durham.last_sale` | `me.durham.parcels` | 1,633 (2,176) | `Sale_Date` (date field) | `Sale_Price` | `BookPage` | none | `ME` |
| ME | `me.auburn.last_sale` | `me.auburn.parcels` | 9,304 (9,464) | `Assess_Legal_Reference_Sale_Date` (M/D/YYYY text) | `Assess_Sale_Price` | `Assess_Legal_Reference_Number`, `Assess_NAL_Description` | `Assess_Grantor` | `ME` |
| KY | `ky.campbell.last_sale` | `ky.campbell.parcels` | 37,309 (38,060) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_BOOK_1`, `DEED_PAGE_1`, `SALES_CODE`, `SALES_CODE_NAME` | none | `KY` |
| KY | `ky.pendleton.last_sale` | `ky.pendleton.parcels` | 8,888 (9,047) | `DeedDate` (date field) | none | `Deed` | none | `KY` |
| MN | `mn.beltrami.last_sale` | `mn.beltrami.parcels` | 30,032 (41,632) | `SALE_DATE` (date field) | `SALE_VALUE` | none | none | `MN` |
| MN | `mn.brown.last_sale` | `mn.brown.parcels` | 17,321 (18,486) | `LST_SALE_DTE` (date field) | none | none | none | `MN` |
| SC | `sc.horry.last_sale` | `sc.horry.parcels` | 275,029 (303,003) | `SaleDate` (date field) | none | `DeedBook`, `DeedPage` | none | `SC` |
| KS | `ks.shawnee.last_sale` | `ks.shawnee.parcels` | 58,827 (77,017) | `recordeddate` (date field) | none | none | none | `KS` |
| IA | `ia.story.last_sale` | `ia.story.parcels` | 40,399 (42,146) | `DeededDate` (date field) | none | `DeededBook`, `DeededPage` | none | `IA` |
| IA | `ia.linn.last_sale` | `ia.linn.parcels` | 104,727 (105,898) | `RecorderDate` (date field) | none | `RecorderInstrumentNumber` | none | `IA` |
| WA | `wa.walla_walla.last_sale` | `wa.walla_walla.parcels` | 28,735 (31,112) | `deed_book_dt` (date field) | none | `deed_num` | none | `WA` |
| VA | `va.prince_william.last_sale` | `va.prince_william.parcels` | 157,459 (160,182) | `RECORD_DATE` (date field) | none | `DEED_BOOK`, `DEED_PAGE` | none | `VA-COUNTIES` |
| CA | `ca.losangeles.last_sale` | `ca.losangeles.parcels` | 2,412,409 (4,856,866) | `RecordingDate` (date field) | none | none | none | `CA` |
| CO | `co.archuleta.last_sale` | `co.archuleta.parcels` | 16,360 (18,742) | `saledate` (date field) | `saleprice` | `saledocumentnumber`, `saledocumenttype` | `salegrantor` | `CO` |
| CO | `co.garfield.last_sale` | `co.garfield.parcels` | 23,349 (28,713) | `SALEDATE` (date field) | `SALEPRICE` | none | none | `CO` |
| CO | `co.kitcarson.last_sale` | `co.kitcarson.parcels` | 8,073 (9,818) | `SALEDT` (US text) | `SALEP` | `DEEDTYPE`, `RECEPTION_NO` | none | `CO` |
| IL | `il.fayette.last_sale` | `il.fayette.parcels` | 16,243 (22,036) | `SaleDate` (US text) | `NetConsideration` | `DocumentNumber` | none | `IL-COUNTIES` |
| IL | `il.ford.last_sale` | `il.ford.parcels` | 5,714 (10,691) | `LastSaleDate` (date field) | `LastSaleGrossPrice` | `LastSaleNetPrice` | none | `IL-COUNTIES` |
| IL | `il.iroquois.last_sale` | `il.iroquois.parcels` | 12,322 (28,244) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IL-COUNTIES` |
| IL | `il.jackson.last_sale` | `il.jackson.parcels` | 14,831 (34,252) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IL-COUNTIES` |
| IL | `il.lawrence.last_sale` | `il.lawrence.parcels` | 9,847 (14,914) | `LastSaleDate` (date field) | `LastSalePrice` | `Book`, `Page`, `Document`, `DocumentType` | none | `IL-COUNTIES` |
| IL | `il.putnam.last_sale` | `il.putnam.parcels` | 3,087 (7,538) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IL-COUNTIES` |
| IL | `il.wayne.last_sale` | `il.wayne.parcels` | 13,545 (20,542) | `SaleDate` (US text) | `NetConsideration` | `DocumentNumber` | none | `IL-COUNTIES` |
| IL | `il.woodford.last_sale` | `il.woodford.parcels` | 14,958 (26,042) | `Sale_Date` (date field) | `Net_Sale_Price` | `Document_Number` | none | `IL-COUNTIES` |
| PA | `pa.adams.last_sale` | `pa.adams.parcels` | 46,435 (46,908) | `SALE_DATE` (US text) | none | none | none | `PA` |
| PA | `pa.crawford.last_sale` | `pa.crawford.parcels` | 57,542 (59,842) | `SLH_SALE_DATE` (date field) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE` | none | `PA` |
| TX | `tx.ellis.last_sale` | `tx.ellis.parcels` | 98,242 (101,505) | `deeddt` (date field) | none | `volume`, `page`, `instrument` | none | `TX-COUNTIES` |
| TX | `tx.rockwall.last_sale` | `tx.rockwall.parcels` | 53,484 (56,963) | `deeddt` (date field) | none | `volume`, `page`, `instrument` | none | `TX-COUNTIES` |
| TX | `tx.mclennan.last_sale` | `tx.mclennan.parcels` | 128,220 (143,753) | `deed_dt` (date field) | none | `CURRENT_DOC`, `deed_type_cd_1` | none | `TX-COUNTIES` |
| VA | `va.amherst.last_sale` | `va.amherst.parcels` | 23,380 (26,323) | `RecordedDate` (date field) | none | `DeedBookPage` | none | `VA-COUNTIES` |
| VA | `va.lexington_city.last_sale` | `va.lexington_city.parcels` | 3,130 (3,130) | `SLH_SALE_DATE` (US text) | `SLH_PRICE` | `SLH_BOOK`, `SLH_PAGE` | none | `VA-COUNTIES` |
| ID | `id.clearwater.last_sale` | `id.clearwater.parcels` | 9,205 (11,593) | `Deed_Date` (date field) | none | none | none | `ID` |
| NY | `ny.niagara.last_sale` | `ny.niagara.parcels` | 8,921 (94,318) | `SaleDate` (US text) | `SalePrice` | `Book`, `Page` | none | `NY` |
| SC | `sc.saluda.last_sale` | `sc.saluda.parcels` | 12,333 (15,628) | `Deed_Ref_Dt_YYYYMMDD` (YYYYMMDD number) | `Consideration__` | `Deed_Book`, `Deed_Page` | `Prev_Owner` | `SC` |
| MO | `mo.st_louis_city.last_sale` | `mo.st_louis_city.parcels` | 70,741 (134,290) | `ResSaleDate` (date field) | `ResSalePrice` | `RecBookNum`, `RecPageNum` | none | `MO` |
| WA | `wa.jefferson.last_sale` | `wa.jefferson.parcels` | 15,565 (32,832) | `Sale_Date` (date field) | `Sale_Price` | `Sale_Reet`, `Sale_Deed`, `Sale_RCode`, `Sale_RDesc` | none | `WA` |
| WA | `wa.pend_oreille.last_sale` | `wa.pend_oreille.parcels` | 15,640 (16,840) | `sl_dt` (M/D/YYYY text) | `sl_price` | `deed_number` (Auditor File Number) | none | `WA` |
| PA | `pa.beaver.last_sale` | `pa.beaver.parcels` | 89,905 (90,313) | `Sale_Date` (newest 2023-12-20) | `Sale_Amount` | `Book` + `Page` | none | `PA` |
| AK | `ak.lakepen.last_sale` | `ak.lakepen.parcels` | 2,939 (4,186) | `DeedRecordDate` (date field) | none | `DeedType`, `DeedRecordNumber`, `RecordDistrict` | none | `AK` |
| ME | `me.auburn.previous_sale` | `me.auburn.parcels` | 7,027 (9,464) | `Assess_Previous_Legal_Reference_Sale_Date` (M/D/YYYY text) | `Assess_Previous_Sale_Price` | `Assess_Previous_Legal_Reference_Number`, `Assess_Previous_NAL_Description` | `Assess_Previous_Grantor` | `ME` |

`va.chesapeake_city.last_sale`: its fixture was recorded on 2026-12-10, but the live fetch later that day got HTTP 503 "User couldn't access this resource" from the City's MapServer for every query, the parcel layer `va.chesapeake_city.parcels` reads included; not counted.

## Batch 3: what to cover next

1. Earlier sales the county layers keep beside the latest, one config per slot: Boone KY
   (sales 2-3), Hamilton TN (2-4), Roanoke County VA (2-6), Grand Traverse MI (Last2_*),
   Franklin PA (PREVIOUS_*), Washington TN (V_*: the last valid sale), York PA (PREV_PRICE).
2. Owner layers for Fairfax VA, Benton WA and Clark WA, so their loaded sales are read.
3. Connecticut OPM sales history (needs the address rule above) and Chatham GA (a date from
   three fields): owner decisions.
4. Whole-state files still missing: North Carolina and Georgia county sales files, Ohio
   county auditor transfer files beyond those loaded, and the phase 2 sources (MN
   eCRV extract, NY SalesWeb) once the owner moves to phase 2.

## Batch 3: county sales files (2026-12-19)

Free county sales layers from the 2026-12-19 survey, added as config/deeds sources. Terms and
robots.txt were re-read on 2026-12-19 (each config's `terms`). Key checks against the owner
layer, from a live sample of both ids:

| Source | Run | Key check |
|---|---|---|
| `nc.buncombe.property_sales` | `NC` | PINN without dashes ('8685-71-3969-00000' -> '868571396900000') = `nc.statewide.parcels` parno |
| `nc.chatham.parcel_sales` | `NC` | parcel_number ('0003228') = `nc.statewide.parcels` parno |
| `fl.hillsborough.property_sales` | `FL` | STRAP = `fl.statewide.parcels` PARCEL_ID (CO_NO 39) |
| `mn.wright.parcel_sales` | `MN` | PARID = `mn.statewide.parcels` county_pin (12 digits) |
| `oh.montgomery.qualified_sales` | `OH` | parcelid ('O67 28804 0010') = `oh.statewide.parcels` LocalParcelID (County 'Montgomery') |
| `tx.williamson.sales_history` | `TX-COUNTIES` | propertyid = `tx.williamson.parcels` parcel_id, as `tx.williamson.cad_last_transfer` |

Not wired: `wi.outagamie.sales_history` (PARCELID = `wi.statewide.parcels` PARCELID, but only
the Milwaukee run reads that layer), `co.cheyenne.account_sales` (Cheyenne County is not in
the public Colorado parcels layer) and `va.charlottesville.property_sales` (no Charlottesville
owner layer).

Checked and not added:

| Candidate | Why not |
|---|---|
| Arlington VA Property Sale History (download.data.arlingtonva.us SalesHistory.txt) | The open-data notice the county catalog links (topics.arlingtonva.us/open-government-resources/terms/) now redirects to the site's A-Z index; the county website's Terms & Conditions (read 2026-12-19) allow download "for non commercial, personal use only" and bar selling or redistributing content. Owner decision. |
| Yavapai AZ ASR Recent Sales 5 years | licenseInfo (read 2026-12-19): "Access is granted to public agencies, educational institutions, non-profit organizations and private individuals for non-commercial purpose. For commercial use of the data see Arizona Revised Statutes 39-121.03." |

Code meanings TODO(Brandon): Hillsborough SALE1_DEED and Wright INSTRTYP codes are not defined
in their layers; every code is loaded as `DEED` with the code kept as doc_type_raw.

## Batch 4: more county sales files (2026-12-19)

A second pass on 2026-12-19: state revenue departments, the Socrata catalog and ArcGIS Online
searches for sales, transfers, deeds, conveyances and mortgages in counties with no deed
source. No state revenue department publishes a free bulk sale file that the repo does not
already read (the WA DOR posts excise affidavit forms only; NY, WI and MN stay behind logins
or requests). Terms and robots.txt were read on 2026-12-19 (each config's `terms`). Key
checks against the owner layer, from a live sample of both ids:

| Source | Run | Key check |
|---|---|---|
| `nc.pitt.parcel_sales` | `NC` | PARCEL_NUM ('59618') is Pitt's account number (= NC OneMap altparno); the config looks it up in the county parcel table (ParcelNumber '059618' -> PinNum '4679347968') = `nc.statewide.parcels` parno |
| `mn.mower.comparable_sales` | `MN` | ParcelID with dashes for dots ('07.028.0020' -> '07-028-0020') = `mn.statewide.parcels` county_pin |
| `ia.pottawattamie.assessor_sales` | `IA` | GISNUM ('754425356006') = `ia.pottawattamie.parcels` PIN |
| `ne.sarpy.parcel_sales` | `NE-COUNTIES` | PIN ('011183179') = `ne.sarpy.parcels` PARCELID |
| `il.whiteside.parcel_sales` | `IL-COUNTIES` | PARCELID ('1419151015') = `il.whiteside.parcels` PARCELID |
| `wi.wood.transfer_returns` | `WI-COUNTIES` | ParcelNumber without dashes ('34-04092' -> '3404092') = `wi.statewide.parcels` PARCELID |
| `wi.lincoln.last_sale` | `WI-COUNTIES` | PIN ('00233070129995') = `wi.statewide.parcels` PARCELID: 147 of 150 sampled (2026-12-23) |

Not wired: `wa.douglas.parcel_sales` and `wa.yakima.sales_history` (ParcelNumb and ASSESSOR_N
= `wa.statewide.parcels` ORIG_PARCEL_ID, which no run reads), `wi.waupaca.comparative_sales`
(PAR_NUM = `wi.statewide.parcels` PARCELID): only the Milwaukee and Wood County
(`WI-COUNTIES`) runs read the Wisconsin layer, and Waupaca has no debt list in either.

Checked and not added:

| Candidate | Why not |
|---|---|
| Boulder County CO Assessor "All Sales CSV" (assessor.boco.solutions Sales.csv) | The data download page's disclaimer says the data was "developed solely for internal use only by Boulder County". |
| Steele County MN Tax Parcel Sales (gis.steele.mn) | robots.txt answers 500 (treated as disallow). |
| Rock Island County IL All Parcel Sales | No Rock Island parcel source in the repo for the ids to link to. |
| Fulton County OH Property Sales 2023-2025 | Item description: "To be used for tax appraisal purposes." |
| Lake County FL Sales History (gis.lakecountyfl.gov SaleHistory) | The service answers 404 (removed). |
| Martin County FL Parcel Sales (geoweb.martin.fl.us) | The server resets the connection. |
| Summit County OH TaxParcelSales_PublicView | The public view exposes only OBJECTID. |
| Hubbard MN; Kenosha WI; Leon FL; Alamance NC | Hubbard names the taxpayer, not the parties (12,584 rows); Kenosha lists one week (196 rows); Leon is a 5,246-row label layer; Alamance's is a 2023 parcel snapshot with the latest sale only. |
| Washington DOR real estate excise data | No bulk download; affidavits are filed with the counties. |

Code meanings TODO(Brandon): Pitt SALE_TYPE codes (SLTYPKG, SLTYLND, ...) and the Mower and
Pottawattamie NUTC codes are not defined in their tables; loaded as published.

## Batch 5: more county sales files (2026-12-22)

A third pass on 2026-12-22: the batch 4 survey's remaining candidates, then ArcGIS Online and
Hub searches for sales, transfers, deeds, conveyances and sales history layers published by
counties, and the Socrata Discovery API (nothing new there). Terms and robots.txt were read on
2026-12-22 (each config's `terms`). Key checks against the owner layer, from a live sample of
both ids:

| Source | Run | Key check |
|---|---|---|
| `mn.clay.parcel_sales` | `MN` | PIN with dashes added ('010011401' -> '01-001-1401') = `mn.statewide.parcels` county_pin |
| `oh.summit.parcel_sales_2014_2020` | `OH-COUNTIES` | parcelid ('4601371') = `oh.summit.parcels` parcelid (found) |
| `oh.licking.transfers` | `OH-COUNTIES` | Parcel ('001-000336-00.012') = `oh.licking.parcels` Parcel (same server) |
| `de.new_castle.property_sales` | `DE` | PARCELID ('0600400010') = `de.newcastle.parcels` PARCELNO (found) |
| `az.coconino.property_sales` | `AZ-COUNTIES` | APN ('11357202') = `az.coconino.parcels` APN (found) |

Wired: `mi.midland.parcel_sales` (ParcelNumber) joins `mi.midland.parcels` in `MI-COUNTIES`
(13,200 of 13,355 sale parcels match). Not wired: `ok.creek.sales_history` is keyed by the
Assessor account number, while `ok.creek.parcels` maps `parcelid` as its parcel id; every sale
account matches the layer's `account` field, so wiring needs that layer's id changed first.

Held, not added: Nassau FL sales history (the Property Appraiser sells its CAMA and GIS
extracts) and Ottawa MI arm's-length sales (Ottawa sources wait on the owner).

Checked and not added:

| Candidate | Why not |
|---|---|
| Mecklenburg County NC | robots.txt names ClaudeBot. |
| King County WA | Terms require an RCW acknowledgement before use. |
| Weld County CO Sales (856k rows) | "developed solely for internal use only by Weld County". |
| Kitsap County WA Date_of_Sale_Table | licenseInfo: non-commercial use. |
| Lynchburg VA Transfers (196k rows) | The policy page sits behind a Cloudflare bot check. |
| Forsyth County NC SalesApp_Hosted | The Hub "Terms of Use" link is a placeholder (dead link). |
| Alameda County CA Ownership Transfer List | The Hub terms page renders only with JavaScript and could not be read. |
| Peoria County IL Residential_Sales | licenseInfo says only "License Agreement" with no text. |
| Greene County OH Sales | "appraisal and taxing purposes only". |
| Marion County FL sales | A staff member's personal account (not the county org), month-only dates. |
| Snohomish County WA Recent Property Sales | Three years of residential sales, no names, month-only dates. |
| City of St. Louis MO sales | Its date format needs an adapter change. |
| Benton County WA Sales_chg_of_owner | Ends in 2022 and duplicates `wa.benton.sales_history`. |
| Hartford CT Real Estate Sales | ParcelID ('121-698-063') does not match the CT CAMA_Link; no link. |
| Lowndes GA Sales23 | One year (2022, 5,972 rows) from a regional commission account. |
| Small or unlinkable layers | Pasquotank NC, Muskegon MI, Tompkins NY, Lane OR (under 5k rows each); Union OH (latest sale per parcel); Sarasota FL (no names or instrument); Dukes MA (no parcel id); Tazewell IL (sales-ratio sample); Clarke GA (2018 only); Dougherty GA (no names). |

Code meanings TODO(Brandon): Nassau instr_cd and qu_cd, Coconino VALIDITY and Summit saletype
codes are not defined in their layers; loaded as published.

## Batch 6: more county sales files (2026-12-22)

A fourth pass on 2026-12-22: ArcGIS Online and Hub title searches for sales, sales history,
transfers, deeds and mortgages layers published by counties (no recorded mortgage or lien
layer with a parcel id turned up), and the Socrata Discovery API (nothing new). Terms and
robots.txt were read on 2026-12-22 (each config's `terms`). Key checks against the owner layer:
up to 2,000 distinct sale parcel ids per source, looked up in the owner layer (counts only):

| Source | Run | Key check |
|---|---|---|
| `or.deschutes.sales_1`, `_2` | `OR` | Taxlot = `or.deschutes.parcels` MAP_TAXLOT: 2,000 of 2,000 found |
| `oh.lake.parcel_sales_2018_2022` | `OH-COUNTIES` | PIN = `oh.lake.parcels` PIN: 2,000 of 2,000 |
| `co.arapahoe.assessor_sales` | `CO` | PIN = `co.statewide.parcels` parcel_id (countyFips 005): 1,979 of 2,000 (2023 layer), 1,995 of 2,000 (2025 layer) |
| `nc.wilson.three_year_sales` | `NC` | PIN = `nc.statewide.parcels` parno (stcntyfips 37195): 2,000 of 2,000 |
| `or.crook.taxlot_sales` | not wired | ACCOUNT = the county taxlot layer's ACCOUNT (`or.crook.parcels`): 1,896 of 2,000 |
| `il.morgan.sales_info` | not wired | pin (2025 layer) = the county TaxParcels pin (`il.morgan.parcels`): 809 of 820 |
| `il.stclair.parcel_sales` | not wired | PARCEL_NUMBER = `il.stclair.parcels` parcel_number: 2,000 of 2,000 |

Not wired: Crook, Morgan and St. Clair key to owner layers that are on the county-parcels
branch (`or.crook.parcels`, `il.morgan.parcels`, `il.stclair.parcels`), not on this one; add
them to `OR` and `IL-COUNTIES` when the branches meet.

Notes for the owner: Deschutes publishes each taxlot's two latest sales in one row, read as two
sources (`_1` the latest, `_2` the one before); a sale moves from `_1` to `_2` when the taxlot
sells again, so one recording can appear in both. 37 slot-1 dates are future typos (2044,
4004) and are filtered out. Lake's DeededOwner and Wilson's Name1 are the current owner, not the
buyer, and are not read. Wilson repeats a sale for each polygon of a parcel (the uid collapses
them).

Checked and not added:

| Candidate | Why not |
|---|---|
| Delaware County OH TriennialRecentSales | The licence requires users to acknowledge Delaware County in their use. |
| Hall County NE / Grand Island Sales Outputs | "Secondary dissemination ... is not licensed". |
| Spokane County WA sales | CC BY-NC-SA (non-commercial). |
| Logan County CO Sales | 1,354 dated sales in a 2017 snapshot. |
| Jackson County OR PropertySales | Same data as `or.jackson.latest_sales`. |
| Wayne County IN, Castle Pines CO | Duplicate `in.dlgf.sales_disclosures` and `co.douglas.property_sales`. |
| Maui County HI sales | MLS-sourced. |
| Ashtabula OH, Muskingum OH, Macoupin IL | No owner layer for the county. |
| Jackson County MO sales verification | A survey form, not a sales file. |
| Small layers | Bedford VA, Oswego NY, Linn IA, Volusia FL, Lake IN, DeKalb GA, Cass NE, Burke NC, Fayette GA, Oakland Twp MI (under 2,300 rows each, or one year); Medina and Lawrence PA (no rows public); Tucson AZ code liens (517, no parcel id). |

Code meanings TODO(Brandon): Lake SALEVAL (0, 7, 9) and Arapahoe qu_flg (Q, U) are not defined in
their layers; loaded as published.

## Batch 7: statewide files (2026-12-22)

A pass over state agencies for statewide or many-county sale and transfer files: the Socrata
Discovery API (sales, transfers, transfer tax, sales ratio, deeds), the sale columns of every
statewide parcel layer in `config/states/`, and state revenue department pages. Most states
that publish one are already loaded (CO, CT, IL, IN, MA, MD, MN, NE, NJ, VT, DC). Terms and
robots.txt were read on 2026-12-22 (each config's `terms`). Key checks: 2,000 distinct parcel
ids per source looked up in the owner layer (counts only):

| Source | Run | Key check |
|---|---|---|
| `ct.cama.prior_sales` | `CT` | link = `ct.statewide.parcels` CAMA_Link: 1,913 of 2,000 (a random sample of the first 50,000 rows with a distinct prior sale) |
| `il.ptax.transfers` additional PINs | `IL-COOK` | PTAX-203 Additional PINs (ay2h-5hx3) of Cook declarations = `il.cook.parcels` pin (3723-97qp): 1,986 of 2,000 |

`il.ptax.transfers` now links every parcel of a declaration: the Illinois Department of
Revenue's "PTAX-203 Additional PINs" dataset (644,372 PINs in 284,616 declarations, Public
Domain) is joined by declaration_id (enrich) and each PIN is a lot of the same instrument
(a pin spec's list of fields now takes `split`). Before, a deed of several parcels was linked
to its primary PIN only, so its whole price read as that one parcel's sale.

Checked and not added:

| Candidate | Why not |
|---|---|
| Maine GeoLibrary last sale (`me.statewide.parcels` LS_DATE/LS_PRICE/LS_BOOK/LS_PAGE) | licenseInfo: "for assessing and planning purposes only" and attribution ("Maine Office of GIS") required. The same text covers `me.statewide.parcels`: owner decision. |
| NJ MOD-IV last sale (`nj.statewide.parcels` DEED_DATE/SALE_PRICE) | licenseInfo asks for acknowledgement of NJOGIS in derived products; SR1A (`nj.treasury.sr1a`) has every deed since 2019. |
| Florida statewide cadastral SALE_PRC1/2 | Month and year only (SALE_YR1, SALE_MO1): no day, so no date; `fl.dor.sdf` holds the same sales. |
| NC OneMap parcels saledate | A date only (2,275,179 of 5,945,204 parcels): no price, book/page or parties. |
| NY ORPS SalesWeb | The extract is behind the Sales Web application (as in batch 1). |
| WI eRETR / propertyinfo.revenue.wi.gov | Redirects to My Tax Account (tap.revenue.wi.gov), a cookie session app. |
| MN DOR sales ratio | Interactive aggregate reports; the sales listings go to assessors, and the eCRV extract is on request. |
| NC DOR sales ratio database | One Access file (salesratio.accdb) last modified 2021-08-16; no reader in the adapter. |
| TN Comptroller | "We do not provide statewide extracts"; county files on request. |
| WA, PA, NH, KY, SC, IA, VA, OH revenue departments | No free bulk sale file found (forms, aggregates or county offices only). |

## Wisconsin WI-COUNTIES deeds pass (2026-12-23)

Goal: deeds for the `WI-COUNTIES` delinquent-tax parcels (Wood, Calumet, Clark, Lincoln,
Manitowoc, Marathon, Ozaukee, Trempealeau, Walworth, Sauk, Shawano). Wood already had
`wi.wood.transfer_returns`.

Added: `wi.lincoln.last_sale`, the Lincoln County tax roll's latest sale per parcel from the
county's public parcel map service (maps.co.lincoln.wi.us `WebMerc_ParBase_Js` layer 7):
15,316 parcels with a sale (1986-11-04 to 2026-12-11; 7,458 parcels with a sale from 2016 on),
price, transfer fee and register of deeds document number. DEED_TYPE and SALE_TYPE are blank
on every row, so every row is a DEED with no code to map; no seller or buyer is published.
Key check: PIN = `wi.statewide.parcels` PARCELID (PARCELFIPS 069) for 147 of 150 sampled
parcels with a sale from 2016 on; 131 of the 428 parcels on the 2026-12-22 Lincoln Counter
Book have a last sale from 2016 on. Terms: an accuracy and liability disclaimer only (config
`terms`).

Checked and not added:

| Candidate | Why not |
|---|---|
| WI DOR eRETR (statewide) | Still no file: www.revenue.wi.gov/Pages/ERETR/data-home.aspx and propertyinfo.revenue.wi.gov redirect to My Tax Account (tap.revenue.wi.gov/RETRHistoric, RETRSearch), a JavaScript-only session app ("Javascript must be enabled"). |
| Ascent Land Records 'Sales History Report' (Calumet, Clark, Lincoln, Manitowoc, Marathon, Ozaukee, Trempealeau, Walworth, Sauk, Shawano) | PropertyListing/SalesHistoryReport redirects to the Ascent login on all ten; Sales Finder is a role-gated feature. No public sales or transfer report. |
| Manitowoc parcel layers (manitowocmaps.info ParAsmt_Final) | Deed document number, volume and page only: no date or price. |
| Sauk tax parcels (gis.co.sauk.wi.us LREOpenGovData) | DOCUMENT1-3 numbers only: no date or price. |
| Marathon Tax_Parcels (gis2.co.marathon.wi.us) | DEED_TYPE and volume/page only: no date or price. A 2,522-row 'Parcels_2026 View Only' layer with SALE_DATE sits under an individual's ArcGIS account (not a county item). |
| Clark County WI | Parcel data is on Schneider Beacon (vendor-hosted) and Ascent; no county open-data layer found. |
| Calumet, Ozaukee, Trempealeau, Walworth, Shawano county GIS services | Every layer of the county ArcGIS servers and ArcGIS Online orgs was scanned for sale, deed, transfer or document fields: none with a sale date and price. |
| Walworth 'Client_Combined_Sales_2019_2023' (ArcGIS Online, owner kaulme) | Not a county account; the publisher is not identified. |
| WI register of deeds indexes | No machine-readable index file found on the eleven counties' sites or GIS services. |

