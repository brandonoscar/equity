# Stored data audit

Read 2026-12-24 to 2026-12-25 by `python -m equity.quality.stored`, which changes nothing in storage. 3,628 sources, 789,879 finished parts. A source is counted once per problem, by its main table (documents before their parties); every table is in the CSV.

| Problem | Sources | Count |
|---|---:|---:|
| Rows whose file is not in storage | 8 | 407,583 rows |
| Files that cannot be read | 0 | 0 files |
| Rows stored under a day they do not belong to | 4 | 329,463 rows |
| Marked finished with planned parts not built | 0 | 0 parts |
| Rows whose marker counts none in the table | 163 | 6,821,775 rows |
| Rows in parts the build record does not list | 6 | 5,378,956 rows |
| Files that hold another number of rows than their marker says | 38 | 2,286,625 rows |
| Dates before 1700 or after the file was read | 145 | 238 files |
| Working days stored with no records | 163 | 8,044 days |
| Files built before a column existed | 464 | 1,659 files |
| Files with no build record | 1 | 2 files |

## Rows whose file is not in storage

The part's marker counts the rows, so no load will read them again.

| Source | Rows | Where |
|---|---:|---|
| wa.douglas.recorder_index | 398,395 | instrument: 12,657 of 13,596 parts; 427,420 rows counted |
| ca.los_angeles.lahd_tenant_buyouts | 6,433 | source_record: 10 of 10 parts; 6,433 rows counted |
| tx.delta.recorder_index | 1,581 | party: 100 of 289 parts; 5,168 rows counted |
| wa.chelan.recorder_index | 528 | source_record: 38 of 36,918 parts; 1,261,206 rows counted |
| co.rio_grande.recorder_index | 216 | instrument: 22 of 819 parts; 9,660 rows counted |
| us.mssb.rss | 213 | court_case: 1 of 28 parts; 2,715 rows counted |
| us.mied.rss | 147 | court_case: 1 of 36 parts; 2,286 rows counted |
| us.usaspending.recipients | 70 | source_record: 1 of 8,494 parts; 29,250,353 rows counted |

## Rows stored under a day they do not belong to

The part was loaded for one day (or month) and holds another's records.

| Source | Rows | Where |
|---|---:|---|
| pa.chester.recorder_index | 327,826 | instrument: 2,317 parts; mostly -14 days off; e.g. asked 2017-05-24, holds 2017-05-23 to 2017-05-24 |
| wv.marshall.recorder_index | 1,119 | instrument: 7 parts; mostly +4 days off; e.g. asked 2024-03-17, holds 2024-03-25 to 2024-03-29 |
| wv.cabell.recorder_index | 515 | instrument: 1 parts; mostly +6 days off; e.g. asked 2025-09-28, holds 2025-10-06 to 2025-10-10 |
| tx.lampasas.recorder_index | 3 | instrument: 2 parts; mostly +1 days off; e.g. asked 2024-10-02, holds 2024-10-02 to 2024-10-03 |

## Rows whose marker counts none in the table

The file is an old one, left when its part was loaded again, or the marker is the old one. The search index goes by the marker; so did the weekly match from #303 until #319.

| Source | Rows | Where |
|---|---:|---|
| in.statewide.parcels | 929,421 | address: 73 files |
| ar.statewide.parcels | 903,357 | address: 93 files |
| nh.statewide.parcels | 521,455 | address: 38 files |
| mi.oakland.parcels | 490,808 | parcel_assessment: 10 files |
| az.pima.parcels | 389,242 | address: 9 files |
| tx.fort_bend.parcels | 387,808 | parcel_geometry: 8 files |
| mi.macomb.parcels | 323,510 | address: 7 files |
| al.jefferson.parcels | 320,266 | parcel_assessment: 9 files |
| id.statewide.parcels | 289,470 | parcel: 20 files |
| ga.cobb.parcels | 275,579 | parcel_assessment: 6 files |
| fl.volusia.recorder_index | 253,042 | data_issue: 54 files |
| az.pinal.parcels | 223,512 | address: 6 files |
| dc.dlcp.business | 207,243 | business: 9 files |
| la.eastbatonrouge.parcels | 201,098 | parcel_assessment: 5 files |
| az.mohave.parcels | 154,363 | address: 6 files |
| mn.statewide.parcels | 120,499 | parcel: 7 files |
| nm.dona_ana.parcels | 96,711 | parcel_assessment: 2 files |
| az.yuma.parcels | 79,428 | address: 2 files |
| ia.blackhawk.parcels | 75,342 | parcel_assessment: 2 files |
| ia.scott.parcels | 75,180 | parcel_assessment: 2 files |
| ak.kenai_peninsula.parcels | 65,962 | parcel_assessment: 2 files |
| va.montgomery.parcels | 63,781 | party: 1 files |
| az.cochise.parcels | 50,542 | address: 3 files |
| oh.shelby.parcels | 31,502 | parcel_geometry: 1 files |
| oh.carroll.parcels | 28,086 | parcel_geometry: 1 files |
| or.benton.recorder_index | 25,521 | instrument_ref: 2,269 files |
| ne.adams.parcels | 17,713 | parcel_geometry: 1 files |
| wv.wood.recorder_index | 16,890 | judgment_lien_filing: 513 files; written by judgment_filings backfill |
| fl.walton.recorder_index | 13,701 | judgment_lien_filing: 2,347 files; written by judgment_filings backfill |
| wv.greenbrier.recorder_index | 10,555 | judgment_lien_filing: 509 files; written by judgment_filings backfill |
| wv.hancock.recorder_index | 10,042 | judgment_lien_filing: 473 files; written by judgment_filings backfill |
| wv.jefferson.recorder_index | 9,591 | judgment_lien_filing: 510 files; written by judgment_filings backfill |
| wv.marion.recorder_index | 9,040 | judgment_lien_filing: 481 files; written by judgment_filings backfill |
| wv.ohio.recorder_index | 7,756 | judgment_lien_filing: 490 files; written by judgment_filings backfill |
| wv.cabell.recorder_index | 7,692 | judgment_lien_filing: 482 files; written by judgment_filings backfill |
| ok.canadian.recorder_index | 7,502 | judgment_lien_filing: 1,543 files; written by judgment_filings backfill |
| wv.fayette.recorder_index | 7,489 | judgment_lien_filing: 465 files; written by judgment_filings backfill |
| wv.mingo.recorder_index | 7,393 | judgment_lien_filing: 405 files; written by judgment_filings backfill |
| wv.logan.recorder_index | 7,203 | judgment_lien_filing: 376 files; written by judgment_filings backfill |
| fl.gadsden.recorder_index | 7,026 | judgment_lien_filing: 521 files; written by judgment_filings backfill |

123 more are in the CSV.

## Rows in parts the build record does not list

The weekly match reads them; counts and later loads do not know them. They repeat current rows, or are found nowhere else because the record is of another build: compare before deleting any.

| Source | Rows | Where |
|---|---:|---|
| in.statewide.parcels | 2,226,632 | parcel: 139 files |
| in.dlgf.sales_disclosures | 2,030,554 | instrument: 1,004 files |
| ar.statewide.parcels | 527,931 | parcel: 34 files |
| mn.statewide.parcels | 350,419 | parcel: 23 files |
| mi.detroit.blight_judgments | 222,978 | instrument: 4 files |
| il.coles.parcels | 20,442 | instrument: 28 files |

## Files that hold another number of rows than their marker says

File and marker are from different builds; the rows may be fine.

| Source | Rows | Where |
|---|---:|---|
| mo.st_louis_county.parcels | 481,101 | address: 0 fewer, 481,101 more |
| mo.jackson.parcels | 286,824 | address: 0 fewer, 286,824 more |
| id.statewide.parcels | 224,998 | parcel: 200,607 fewer, 24,391 more |
| oh.trumbull.transfers | 215,398 | party: 0 fewer, 215,398 more |
| al.madison.parcels | 171,709 | address: 0 fewer, 171,709 more |
| in.statewide.parcels | 166,166 | parcel: 162,055 fewer, 4,111 more |
| la.eastbatonrouge.parcels | 158,542 | address: 0 fewer, 158,542 more |
| ga.gwinnett.parcels | 108,695 | address: 0 fewer, 108,695 more |
| il.dupage.parcels | 100,934 | address: 0 fewer, 100,934 more |
| nm.dona_ana.parcels | 80,029 | address: 0 fewer, 80,029 more |
| mn.statewide.parcels | 73,753 | parcel: 49,368 fewer, 24,385 more |
| ia.scott.parcels | 63,513 | address: 0 fewer, 63,513 more |
| ak.kenai_peninsula.parcels | 44,832 | address: 0 fewer, 44,832 more |
| ky.boone.parcels | 44,494 | address: 0 fewer, 44,494 more |
| ar.statewide.parcels | 23,511 | parcel: 20,804 fewer, 2,707 more |
| md.sdat.transfers_1 | 17,647 | instrument: 7,066 fewer, 10,581 more |
| de.statewide.parcels | 14,822 | parcel: 6,979 fewer, 7,843 more |
| ak.fairbanks_north_star.parcels | 5,155 | parcel: 2,720 fewer, 2,435 more |
| md.baltimore_city.parcels | 1,724 | parcel: 833 fewer, 891 more |
| ne.douglas.parcels | 832 | parcel: 0 fewer, 832 more |
| az.maricopa.unsold_tax_liens | 790 | instrument: 0 fewer, 790 more |
| ga.fulton.parcels | 557 | parcel: 84 fewer, 473 more |
| oh.columbus.code_enforcement | 328 | instrument: 0 fewer, 328 more |
| ga.cobb.parcels | 75 | parcel: 40 fewer, 35 more |
| fl.miami_dade.code_liens | 44 | instrument: 26 fewer, 18 more |
| al.jefferson.parcels | 38 | parcel: 19 fewer, 19 more |
| az.coconino.parcels | 28 | parcel: 14 fewer, 14 more |
| ia.linn.parcels | 21 | parcel: 0 fewer, 21 more |
| ia.blackhawk.parcels | 18 | parcel: 3 fewer, 15 more |
| ga.dekalb.parcels | 11 | parcel: 11 fewer, 0 more |
| ia.johnson.parcels | 8 | party: 6 fewer, 2 more |
| fl.miami_dade.building_liens | 7 | instrument: 7 fewer, 0 more |
| nd.statewide.parcels | 6 | parcel: 0 fewer, 6 more |
| il.lake.parcels | 5 | parcel: 5 fewer, 0 more |
| dc.statewide.parcels | 4 | parcel: 0 fewer, 4 more |
| mi.oakland.parcels | 4 | parcel: 0 fewer, 4 more |
| ak.anchorage.parcels | 1 | parcel: 1 fewer, 0 more |
| us.federalregister.realty_notices | 1 | instrument: 0 fewer, 1 more |

## Dates before 1700 or after the file was read

A typing error at the source, a due date, or a misread field.

| Source | Files | Where |
|---|---:|---|
| ut.utah.recorder_index | 17 | instrument: executed_on from 2000-05-20 to 9202-05-18 |
| tx.dallas.cad_roll | 16 | instrument: recorded_on from 0001-10-02 to 9999-01-01 |
| ny.nyc.acris.real | 15 | instrument: executed_on from 0112-10-12 to 2018-08-13 |
| ma.statewide.last_sale | 12 | instrument: recorded_on from 0001-01-01 to 2111-01-01 |
| va.giles.delinquent_taxes | 11 | instrument: recorded_on from 0001-01-01 to 2026-12-07 |
| ia.county_sites.sheriff_sales | 8 | instrument: recorded_on from 2018-01-16 to 2027-03-03 |
| tx.county_sites.sale_notices | 8 | instrument: recorded_on from 2017-01-03 to 2027-02-02 |
| ia.more_county_sites.sheriff_sales | 7 | instrument: recorded_on from 2020-01-21 to 2027-03-09 |
| ok.okcounties.sheriff_sales | 4 | instrument: recorded_on from 2017-01-10 to 2027-01-28 |
| oh.marion.sheriff_sales | 2 | instrument: recorded_on from 2027-01-13 to 2027-01-15 |
| pa.carbon.last_sale | 2 | instrument: recorded_on from 1955-04-21 to 2029-01-25 |
| sd.kingsbury.last_deed | 2 | instrument: recorded_on from 1907-03-01 to 2075-06-08 |
| tx.denton.last_sale | 2 | instrument: recorded_on from 1951-04-07 to 2050-03-22 |
| ak.lakepen.parcels | 1 | instrument: recorded_on from 0199-12-11 to 2025-12-17 |
| az.cochise.tax_liens | 1 | instrument: recorded_on from 2009-01-01 to 2029-01-01 |
| az.scottsdale.short_term_rentals | 1 | instrument: recorded_on from 2026-02-03 to 2026-12-31 |
| ca.sacramento.short_term_rentals | 1 | instrument: recorded_on from 2024-01-04 to 2027-11-27 |
| ca.san_bernardino.sheriff_sales | 1 | instrument: recorded_on from 2026-11-10 to 2027-01-19 |
| ca.san_diego.short_term_rentals | 1 | instrument: recorded_on from 2026-11-24 to 2029-01-23 |
| co.boulder.rental_licenses | 1 | instrument: recorded_on from 2026-01-01 to 2026-12-29 |
| co.clear_creek.foreclosure_notices | 1 | instrument: recorded_on from 2026-02-12 to 2027-03-11 |
| co.denver.property_sales | 1 | instrument: recorded_on from 2026-01-02 to 2026-12-30 |
| co.larimer.sheriff_sales | 1 | instrument: recorded_on from 2027-01-14 to 2027-04-01 |
| de.new_castle.sheriff_sales | 1 | instrument: recorded_on from 2027-01-12 to 2027-02-09 |
| de.sussex.sheriff_sales | 1 | instrument: recorded_on from 2027-01-19 to 2027-02-16 |
| ga.clayton.last_sale | 1 | instrument: recorded_on from 2026-01-01 to 2026-12-29 |
| ga.columbia.last_sale | 1 | instrument: recorded_on from 1901-01-01 to 2027-01-02 |
| ga.douglas.last_sale | 1 | instrument: recorded_on from 1919-02-01 to 6201-12-22 |
| ga.newton.last_sale | 1 | instrument: recorded_on from 1971-04-30 to 2054-07-09 |
| ga.sumter.last_sale | 1 | instrument: recorded_on from 1900-01-01 to 5022-05-27 |
| ia.johnson.sheriff_sales | 1 | instrument: recorded_on from 2026-12-01 to 2027-02-16 |
| ia.pottawattamie.sheriff_sales | 1 | instrument: recorded_on from 2027-01-08 to 2027-02-26 |
| ia.story.sheriff_sales | 1 | instrument: recorded_on from 2026-12-29 to 2027-01-26 |
| id.canyon.sheriff_sales | 1 | instrument: recorded_on from 2027-01-13 to 2027-01-13 |
| il.adams.sheriff_sales | 1 | instrument: recorded_on from 2027-01-25 to 2027-05-24 |
| il.chicago.doah_judgments | 1 | instrument: recorded_on from 2026-01-02 to 2026-12-28 |
| il.cook.me_indigent_cremations | 1 | death_record: death_date from 1900-02-18 to 2027-10-27 |
| il.kane.sheriff_sales | 1 | instrument: recorded_on from 2027-01-07 to 2027-04-15 |
| il.lake.sheriff_sales | 1 | instrument: recorded_on from 2027-01-05 to 2027-05-04 |
| in.grant.sheriff_sales | 1 | instrument: recorded_on from 2027-01-26 to 2027-01-26 |

105 more are in the CSV.

## Working days stored with no records

The days around each hold several. A closed office looks the same.

| Source | Days | Where |
|---|---:|---|
| oh.warren.judgment_liens | 484 | of 3,664 days; e.g. 2016-12-21, 2016-12-28, 2017-01-04 |
| oh.washington.judgment_liens | 386 | of 3,600 days; e.g. 2016-12-13, 2017-01-04, 2017-01-27 |
| pa.indiana.civil_judgments | 316 | of 3,662 days; e.g. 2017-02-07, 2017-02-28, 2017-03-01 |
| wa.chelan.recorder_index | 312 | of 53,555 days; e.g. 1892-02-17, 1892-02-18, 1892-09-09 |
| oh.columbiana.judgment_liens | 296 | of 3,664 days; e.g. 2016-12-15, 2017-01-04, 2017-01-05 |
| nj.hudson.recorder_index | 265 | of 29,197 days; e.g. 1947-05-30, 1947-11-04, 1948-02-12 |
| oh.allen.judgment_liens | 265 | of 2,985 days; e.g. 2017-01-13, 2017-01-18, 2017-01-27 |
| oh.perrysburg.municipal_civil_judgments | 257 | of 3,664 days; e.g. 2016-12-13, 2016-12-16, 2017-01-10 |
| oh.sandusky.judgment_liens | 252 | of 3,013 days; e.g. 2018-10-05, 2018-10-10, 2018-10-11 |
| oh.portsmouth.municipal_civil_judgments | 242 | of 3,175 days; e.g. 2018-04-17, 2018-06-05, 2018-06-06 |
| oh.wayne.judgment_liens | 216 | of 2,135 days; e.g. 2021-02-23, 2021-03-05, 2021-03-25 |
| pa.lycoming.civil_judgments | 198 | of 3,662 days; e.g. 2016-12-15, 2017-01-03, 2017-01-06 |
| pa.lebanon.civil_judgments | 190 | of 3,662 days; e.g. 2016-12-20, 2017-01-10, 2017-02-28 |
| co.ouray.recorder_index | 186 | of 1,390 days; e.g. 2016-12-16, 2017-01-06, 2017-01-13 |
| co.costilla.recorder_index | 185 | of 1,276 days; e.g. 2016-12-16, 2017-01-06, 2017-01-13 |
| oh.butler_area2.county_civil_judgments | 180 | of 3,617 days; e.g. 2017-02-17, 2017-04-10, 2017-04-19 |
| pa.greene.civil_judgments | 155 | of 3,662 days; e.g. 2016-12-13, 2017-02-23, 2017-02-27 |
| pa.bradford.civil_judgments | 145 | of 3,662 days; e.g. 2017-01-19, 2017-03-14, 2017-03-21 |
| pa.centre.civil_judgments | 135 | of 3,662 days; e.g. 2017-01-10, 2017-01-18, 2017-03-30 |
| oh.crawford.judgment_liens | 134 | of 3,662 days; e.g. 2017-10-17, 2017-10-24, 2017-12-20 |
| co.eagle.recorder_index | 129 | of 20,980 days; e.g. 1969-07-07, 1969-07-11, 1969-07-21 |
| oh.hillsboro.municipal_civil_judgments | 116 | of 3,664 days; e.g. 2017-09-28, 2017-11-09, 2017-11-22 |
| tx.donley.recorder_index | 114 | of 19,238 days; e.g. 1974-11-21, 1974-12-20, 1976-01-30 |
| oh.hancock.judgment_liens | 113 | of 3,076 days; e.g. 2017-03-01, 2017-03-23, 2017-03-28 |
| nv.esmeralda.recorder_index | 111 | of 3,650 days; e.g. 2017-01-24, 2017-01-27, 2017-02-01 |
| oh.rocky_river.municipal_civil_judgments | 99 | of 2,710 days; e.g. 2019-08-02, 2019-09-17, 2019-09-18 |
| oh.warren.county_civil_judgments | 99 | of 2,020 days; e.g. 2021-09-30, 2022-06-16, 2022-08-09 |
| oh.auglaize.municipal_civil_judgments | 95 | of 3,664 days; e.g. 2017-01-10, 2017-01-12, 2017-01-13 |
| oh.hamilton.recorder_index | 94 | of 32,545 days; e.g. 1956-06-22, 1956-11-06, 1957-05-08 |
| oh.cambridge.municipal_civil_judgments | 89 | of 3,664 days; e.g. 2017-02-28, 2017-05-10, 2017-06-13 |
| fl.santa_rosa.recorder_index | 83 | of 21,010 days; e.g. 1969-06-23, 1970-08-12, 1970-09-02 |
| fl.duval.recorder_index | 63 | of 16,382 days; e.g. 1987-12-28, 1987-12-29, 1987-12-30 |
| sc.horry.recorder_index | 62 | of 20,188 days; e.g. 1980-03-03, 1980-05-30, 1981-01-05 |
| oh.coshocton.municipal_civil_judgments | 59 | of 3,664 days; e.g. 2017-02-24, 2017-03-09, 2017-06-07 |
| tx.wise.civil_judgments | 58 | of 3,515 days; e.g. 2017-01-04, 2017-01-09, 2017-04-11 |
| oh.south_euclid.municipal_civil_judgments | 56 | of 3,664 days; e.g. 2016-12-16, 2016-12-19, 2017-04-18 |
| nm.rio_arriba.recorder_index | 53 | of 3,651 days; e.g. 2016-12-27, 2016-12-28, 2016-12-29 |
| tx.somervell.recorder_index | 53 | of 4,739 days; e.g. 2013-12-19, 2014-04-04, 2014-06-16 |
| ky.fayette.recorder_index | 51 | of 3,655 days; e.g. 2017-12-29, 2018-05-22, 2018-11-06 |
| pa.lancaster.civil_judgments | 42 | of 3,656 days; e.g. 2018-03-07, 2018-03-21, 2020-03-25 |

123 more are in the CSV.

## Files built before a column existed

Read as blank until the source is rebuilt.

| Source | Files | Where |
|---|---:|---|
| ak.juneau.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ar.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| az.maricopa.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ca.losangeles.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| ca.riverside.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| ca.sanbernardino.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ca.sandiego.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| co.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| ct.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| de.newcastle.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| fl.dor.nal | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ga.fulton.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| hi.honolulu.owners | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| hi.maui.owners | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ia.polk.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| id.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| il.cook.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| in.dlgf.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| in.marion.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| in.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ks.butler.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| md.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| me.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| mn.kandiyohi.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| mn.metro.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| mn.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| mo.st_louis_county.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| mt.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| nd.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ne.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| nh.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| nj.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ny.local_rolls.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ny.nyc.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ny.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| oh.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| pa.allegheny.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| pa.philadelphia.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |
| ri.statewide.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, land_use_code, land_use_desc, living_sqft, residential_units, situs_address_id, year_built, zoning |
| tn.owners.parcels | 12 | parcel: of 12 read: building_count, census_block, effective_year_built, land_sqft, living_sqft, residential_units, year_built |

424 more are in the CSV.

## Files with no build record

Not counted, resumed or refreshed.

| Source | Files | Where |
|---|---:|---|
| us.census.geocoder | 2 |  |

## Looked into and not counted as wrong dates

- fl.citrus.civil: planned by the case's disposition month; its judgments have their own day.
- ga.magistrate.civil_judgments: planned by the month a case is listed under; its judgments have their own day.
- ia.linn.tax_sale_certificates: planned by the sale; the release carries its redemption day.
- ny.dtf.child_support_warrants: planned by the filing; the release carries its own day.
- ny.dtf.tax_warrants: planned by the filing; the release carries its own day.
- ny.westchester.civil_judgments: eight single judgments entered on another day than listed.
- ny.westchester.notices_of_pendency: a part is a week named by its Monday; the release carries its own day.
- tx.potter.recorder_index: posted sale notices only, dated before the day they are listed.
- va.virginia_beach.building_permit_applications: each year's window holds the next year, complete from 2023.
