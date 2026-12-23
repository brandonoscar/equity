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
| AZ | `az.maricopa.last_sale` (new) | Maricopa County | latest deed and sale | DEED_DATE, all years | 1,760,318 deeds, 871,170 with a price | none | `AZ-MARICOPA` |
| AZ | `az.coconino.property_sales` (batch 5) | Coconino County | assessor recent sales (validity code) | 2025-01 to 2026-11 | 4,612 | none | `AZ-COUNTIES` |
| CO | `co.statewide.last_sale` (new) | 22 of the 44 public counties send a sale | latest sale | all years | 1,414,187 dated sales | none | `CO` |
| CO | `co.adams.property_sales` | Adams County | every sale | 1901 on | 770,885 | seller, buyer | `CO` |
| CO | `co.denver.property_sales` | Denver | every sale | 2010 on | 315,528 | seller, buyer | `CO` |
| CO | `co.douglas.property_sales` | Douglas County | every sale | all years | 686,995 | seller, buyer | `CO` |
| CO | `co.weld.property_sales` | Weld County | every sale | 2010 on | 244,141 | seller, buyer | `CO` |
| CO | `co.cheyenne.account_sales` (batch 3) | Cheyenne County | every sale | all years | 28,065 | seller, buyer | not read (Cheyenne is not in `co.statewide.parcels`) |
| CO | `co.arapahoe.assessor_sales` (batch 6) | Arapahoe County | assessor sales of the 2023 and 2025 reappraisals (qualified flag), 2 layers | 2020-07 to 2024-06 | 30,328 + 18,567 | none | `CO` |
| CT | `ct.cama.sales` | statewide (169 towns) | latest sale | all years | 1,359,259 parcels | seller, buyer | `CT` |
| CT | `ct.cama.prior_sales` (batch 7) | statewide (169 towns) | the sale before the latest (book/page) | all years | 918,597 parcels with a dated prior sale that differs from the latest | none | `CT` |
| DC | `dc.otr.property_sales` | District | every sale (CAMA history) | all years | 423,969 | none | `DC` |
| DE | `de.new_castle.property_sales` (batch 5) | New Castle County | residential sales (deed book/page), 15 yearly layers | 1982-84, 2013 to 2026 | 111,117 | none | `DE` |
| FL | `fl.dor.sdf` | statewide (67 counties) | every sale in the roll year | current roll | not counted | none | `FL` |
| FL | `fl.hillsborough.or`, `fl.hernando.or`, `fl.putnam.or` | 3 counties | recorder index | per config | not counted | grantor, grantee | `FL` |
| FL | `fl.hillsborough.property_sales` (batch 3) | Hillsborough County | each parcel's latest sale in the year (5 yearly layers) | 2022 to 2026 | 37,313 + 34,838 + 37,275 + 41,353 + 33,532 | none (OWNER is the current owner) | `FL` |
| IA | `ia.pottawattamie.assessor_sales` (batch 4) | Pottawattamie County | assessor sales (recording number) | to 2026-11 | 16,255 | none | `IA` |
| IL | `il.ptax.transfers` | statewide | every deed (PTAX-203) | 2014 on | not counted | seller, buyer | `IL-COOK` |
| IL | `il.cook.sales` | Cook County | every sale | 1971 on | 2.69M | seller, buyer | `IL-COOK` |
| IL | `il.whiteside.parcel_sales` (batch 4) | Whiteside County | every sale (document number) | 2023-11 to 2026-10 | 2,260 | none (published empty) | `IL-COUNTIES` |
| IL | `il.morgan.sales_info` (batch 6) | Morgan County | every assessor sale (document number), 14 yearly layers | 2013 to 2026-12 | 11,982 | none | not read (`il.morgan.parcels` is on the county-parcels branch) |
| IL | `il.stclair.parcel_sales` (batch 6) | St. Clair County | assessor sales (document number, sale type, valid flag) | 2021-07 to 2026-04 | 25,709 | none | not read (`il.stclair.parcels` is on the county-parcels branch) |
| IN | `in.dlgf.sales_disclosures` | statewide | every sale (SDF) | 2008 on | about 3.5M forms | seller, buyer | `IN` (record_owners) |
| IN | `in.st_joseph.transfer_history` | St. Joseph County | every transfer | per config | 473,210 | seller, buyer | `IN`, `IN-STJOSEPH` |
| MA | `ma.statewide.last_sale` (new) | statewide (351 towns) | latest sale | all years | 2,183,537 with a price | none | `MA` |
| MD | `md.sdat.transfers_1`, `_2`, `_3` | statewide | three latest transfers per account | 1950 on | 2.43M accounts | seller | `MD-BALTIMORE`, `MD-COUNTIES` |
| MI | `mi.detroit.property_sales` | Detroit | every sale | 2011 on | 545,455 | seller, buyer | `MI-DETROIT` |
| MI | `mi.midland.parcel_sales` (batch 5) | Midland County | equalization sales (liber/page, instrument type) | 1950 to 2026-12 | 23,849 (19,471 with a seller) | seller, buyer | not read (no Midland owner layer) |
| MN | `mn.statewide.last_sale` (new) | 60 of 87 counties (open-data opt-in) | latest sale | all years | 1,020,097 dated, 970,668 priced | none | `MN` |
| MN | `mn.grant.parcel_sales`, `mn.isanti.parcel_sales`, `mn.polk.parcel_sales` | 3 counties | every sale | per config | 7,260; 38,323; 26,223 | seller, buyer | `MN` |
| MN | `mn.wright.parcel_sales` (batch 3) | Wright County | sales (eCRV number) | 1900 to 2026-10 | 56,421 | seller, buyer | `MN` |
| MN | `mn.mower.comparable_sales` (batch 4) | Mower County | assessor sales (recording and eCRV numbers) | to 2026-12 | 29,736 | none | `MN` |
| MN | `mn.clay.parcel_sales` (batch 5) | Clay County | assessor sales (deed type) | 1988-07 to 2026-09 | 18,257 | seller, buyer | `MN` |
| MN | `mn.minneapolis.property_sales` (+ 3 archive layers) | Minneapolis | every sale (eCRV) | 2002-2017, 2021-2025 | 38,566 + 82,357 | seller, buyer | `MN` |
| NC | `nc.buncombe.property_sales` (batch 3) | Buncombe County | every sale (deed book/page) | 1807 to 2026-12 | 394,216 | seller, buyer | `NC` |
| NC | `nc.chatham.parcel_sales` (batch 3) | Chatham County | every sale | 2020 on | 27,203 | seller, buyer | `NC` |
| NC | `nc.pitt.parcel_sales` (batch 4) | Pitt County | every sale (deed book/page) | 1796 to 2026-12 | 286,617 | none | `NC` |
| NC | `nc.wilson.three_year_sales` (batch 6) | Wilson County | recent sales (deed book/page, deed type) | 2018-01 to 2026 | 8,455 | seller | `NC` |
| NE | `ne.statewide.last_sale` (new) | statewide (93 counties) | latest sale | all years | 824,607 dated, 559,414 priced | none | `NE-COUNTIES`, `NE-DOUGLAS` |
| NE | `ne.lancaster.property_sales_2013_2018` | Lancaster County | every sale | 2013-2018 | 7,000 | seller, buyer | `NE-COUNTIES` |
| NE | `ne.sarpy.parcel_sales` (batch 4) | Sarpy County | latest sale (book-page) | to 2023-12 (layer last edited) | 76,863 parcels, 50,364 dated | none (owner columns are the current owner) | `NE-COUNTIES` |
| NJ | `nj.treasury.sr1a` (new) | statewide (21 counties) | every deed (SR1A) | recorded 2019 to 2026-10 | 1,446,181 deeds, 1,422,932 priced (8 files, counted 2026-12-10) | none (published blank) | `NJ` |
| NV | `nv.clark.property_sales` | Clark County | every sale | 1950 on | 1,971,674 | seller, buyer | `NV-COUNTIES` |
| NY | `ny.nyc.acris.real` | New York City | every recorded document | per adapter | not counted | grantor, grantee | `NY` |
| OH | `oh.cuyahoga.last_transfer` | Cuyahoga County | latest transfer | all years | 560,993 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.cuyahoga.parcel_sales` | Cuyahoga County | every sale | 2021 on | 138,445 | none | `OH-COUNTIES` |
| OH | `oh.clermont.property_sales` | Clermont County | every sale | 2016 on | 63,104 | seller, buyer | `OH`, `OH-COUNTIES` |
| OH | `oh.franklin.transfers_010`, `_020_277`, `_410_610` | Franklin County | every transfer | 1980s on | 428,170 (one of three) | buyer | `OH-COUNTIES` |
| OH | `oh.montgomery.qualified_sales` (batch 3) | Montgomery County | qualified sales | 2020-01 to 2026-06 | 29,016 + 24,274 (overlap in 2023) | none (published empty) | `OH` |
| OH | `oh.stark.property_sales` | Stark County | every sale | 2001 on | 306,601 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.summit.parcel_sales_2014_2020` (batch 5) | Summit County | sales of the 2014-2020 cycle (no instrument number) | 2014-01 to 2020-12 | 52,497 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.licking.transfers` (batch 5) | Licking County | every transfer, each parcel's latest (T1) read, 10 yearly layers | 2022 to 2026 | 19,570 (valid and not valid) | seller, buyer | `OH-COUNTIES` |
| OH | `oh.lake.parcel_sales_2018_2022` (batch 6) | Lake County | auditor transfers (instrument type, validity code) | 2018-01 to 2022-12 | 17,786 | none (DeededOwner is the current owner) | `OH-COUNTIES` |
| OK | `ok.creek.sales_history` (batch 5) | Creek County | every assessor sale (book-page, clerk instrument number) | 1980-06 to 2026-09 | 85,608 | seller | not read (no Creek owner layer) |
| OR | `or.jackson.latest_sales` | Jackson County | latest sale | 2002 on | 60,577 | seller, buyer | `OR` |
| OR | `or.deschutes.sales_1`, `_2` (batch 6) | Deschutes County | the two latest sales per taxlot (recording number, ratio-study code) | 1928 to 2026-12 | 102,217 + 91,802 dated | seller, buyer | `OR` |
| OR | `or.crook.taxlot_sales` (batch 6) | Crook County | every assessor sale (book and number) | 1975-01 to 2026-12 | 41,393 | seller, buyer | not read (`or.crook.parcels` is on the county-parcels branch) |
| PA | `pa.philadelphia.rtt` | Philadelphia | every document (realty transfer tax) | per adapter | not counted | grantor, grantee | `PA` |
| PA | `pa.allegheny.property_sales` | Allegheny County | every deed | 2012 on | 508,924 | none | `PA-ALLEGHENY` |
| SC | `sc.spartanburg.last_deed`, `sc.york.last_deed` | 2 counties | latest sale | as the roll | 182,642; 129,091 | seller, owner | `SC` |
| TN | `tn.rutherford.last_sale` | Rutherford County | latest sale | as the roll | 123,418 | seller, buyer | `TN` |
| TX | `tx.williamson.sales_history` (batch 3) | Williamson County (CAD) | every transfer, no price | 2003 to 2026-03 | 146,432 | none | `TX-COUNTIES` |
| VA | `va.charlottesville.property_sales` (batch 3) | Charlottesville | every sale | 1900 to 2026-12 | 66,471 | none | not read (no Charlottesville owner layer) |
| VA | `va.fairfax.real_estate_sales` | Fairfax County | every sale | 1867 on | 1,448,305 | none | not read (no run has a Fairfax owner layer) |
| VA | `va.virginia_beach.property_sales` | Virginia Beach | every sale | all years | 598,161 | none | `VA-COUNTIES` |
| VA | `va.norfolk.property_transfers` | Norfolk | every transfer | all years | 74,295 | seller, buyer | `VA-COUNTIES` |
| VA | `va.lynchburg.last_sale` | Lynchburg | latest sale | as the roll | 32,620 | seller, owner | `VA-COUNTIES` |
| VT | `vt.tax.property_transfers`, `vt.tax.property_transfers_archive` | statewide | every transfer-tax return | 2019 on (+ archive) | 238,242 | seller, buyer | `VT` |
| WA | `wa.benton.sales_history` | Benton County | every sale | 1900 to 2022-04 | 360,381 | seller, buyer | not read (no run has a Benton owner layer) |
| WA | `wa.clark.taxlot_sales` | Clark County | latest sale (REET affidavit) | 1957 on | 178,779 | none | not read (keyed to `wa.statewide.parcels`, which no run reads) |
| WA | `wa.grant.parcel_sales` | Grant County | every qualifying sale | 2014 and older to 2025 | about 78,000 | seller | `WA` |
| WA | `wa.douglas.parcel_sales` (batch 4) | Douglas County | every sale (auditor file number) | 1997 to 2026-11 | 28,636 | none | not read (keyed to `wa.statewide.parcels`, which no run reads) |
| WA | `wa.yakima.sales_history` (batch 4) | Yakima County | assessor sales (excise affidavit number), 3 layers | 2010 to 2024 | 23,340 + 1,911 + 3,440 | seller | not read (keyed to `wa.statewide.parcels`, which no run reads) |
| WI | `wi.outagamie.sales_history` (batch 3) | Outagamie County | every recorded sale | 1997 to 2026-12 | 41,029 | seller, buyer | not read (`wi.statewide.parcels` is read only by `WI-MILWAUKEE`) |
| WI | `wi.waupaca.comparative_sales` (batch 4) | Waupaca County | every recorded conveyance (document number, instrument type) | 2013 to 2026-12 | 24,993 | none | not read (`wi.statewide.parcels` is read only by `WI-MILWAUKEE`) |
| WI | `wi.wood.transfer_returns` (batch 4) | Wood County | every transfer return (eRETR copy) | 2020 to 2026-10 | 20,023 | seller, buyer | `WI-COUNTIES` deeds (with `wi.wood.delinquent_taxes`) |
| WI | `wi.lincoln.last_sale` (WI counties pass) | Lincoln County | latest sale (tax roll: price, transfer fee, document number) | 1986 to 2026-12 | 15,316 | none | `WI-COUNTIES` deeds (with `wi.lincoln.delinquent_taxes`) |

Deed indexes without a price, for transfer dates only: `tx.harris.clerk.rp` (Harris County
TX), `tx.williamson.cad_last_transfer`, `ut.utah.recorder_index`, `al.madison.last_deed`.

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
Layers whose date is text in a form with no year window are read in 2,000-id windows (new
read-whole `date_format` values `mmddyyyy`, `dd-mon-yyyy` and `mon d yyyy` in
`equity.adapters.deeds`). Row counts are the layer's on 2026-12-10 (rows with the date field
filled, of all rows); they count parcel rows, not distinct sales.

| State | Source id | Parcel layer | Dated rows (of all) | Date | Price | Reference | Parties | Read by run |
|---|---|---|---|---|---|---|---|---|
| AL | `al.morgan.last_sale` | `al.morgan.parcels` | 73,864 (76,972) | `LastSalesDate` (date field) | `SoldTotalPrice` | `LastDeed`, `Book1`, `Page1` | none | `AL` |
| GA | `ga.bibb.last_sale` | `ga.bibb.parcels` | 68,347 (71,505) | `SALEDATE` (date field) | `SALEPRICE` | `DEEDPAGE` | none | `GA` |
| GA | `ga.clayton.last_sale` | `ga.clayton.parcels` | 92,099 (92,100) | `SALEDATE` (yyyymmdd text) | `SALEPRICE` | `CURRENTDEEDBOOK`, `CURRENTDEEDPAGE`, `DEEDYEAR` | none | `GA` |
| IA | `ia.scott.last_sale` | `ia.scott.parcels` | 34,234 (75,501) | `SaleDate` (date field) | `SalePrice` | `Instr_Number`, `DeedDoc` | none | `IA` |
| IA | `ia.woodbury.last_sale` | `ia.woodbury.parcels` | 45,348 (55,596) | `sales_date` (ISO text) | `sale_price` | `deed_roll`, `deed_image`, `deed_filed_date` | none | `IA` |
| IN | `in.vanderburgh.last_sale` | `in.vanderburgh.parcels` | 61,110 (79,407) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IN` |
| KY | `ky.boone.last_sale` | `ky.boone.parcels` | 50,454 (55,364) | `SALEDATE1` (M/D/YYYY text) | `SALEPRICE1` | `DEEDBKPG1` | none | `KY` |
| LA | `la.livingston.last_sale` | `la.livingston.parcels` | 65,119 (83,119) | `SaleDate` ('Mon D YYYY' text (id windows)) | `SalesPrice` | `Book`, `Page`, `DeedNumber` | none | `LA-COUNTIES` |
| LA | `la.tangipahoa.last_sale` | `la.tangipahoa.parcels` | 75,329 (75,443) | `transfer_date` (date field) | `purchase_price` | `conv_book`, `conv_folio`, `instru_no` | none | `LA-COUNTIES` |
| MD | `md.baltimore_city.last_sale` | `md.baltimore_city.parcels` | 237,515 (237,515) | `SALEDATE` (MMDDYYYY text (id windows)) | `SALEPRIC` | `DEEDBOOK`, `DEEDPAGE` | none | `MD-BALTIMORE` |
| MD | `md.montgomery.last_sale` | `md.montgomery.parcels` | 260,620 (282,537) | `TRANSFER_DATE` (date field) | `SALES_PRICE` | `LIBER`, `FOLIO` | none | `MD-COUNTIES` |
| MI | `mi.grand_traverse.last_sale` | `mi.grand_traverse.parcels` | 38,945 (56,797) | `Last_Sale_Date` (date field) | `Last_Sale_Price` | `Last_Sale_Liber_page` | none | `MI-COUNTIES` |
| MI | `mi.wayne.last_sale` | `mi.wayne.parcels` | 340,038 (377,940) | `sale_date` (date field) | `amt_sale_price` | none | none | `MI-DETROIT` |
| NV | `nv.washoe.last_sale` | `nv.washoe.parcels` | 194,316 (194,495) | `SALEDATE` (M/D/YYYY text) | `SALEPRICE` | none | none | `NV-WASHOE` |
| OH | `oh.fairfield.last_sale` | `oh.fairfield.parcels` | 69,468 (75,141) | `SALEDT` (date field) | `PRICE` | `INSTRUNO`, `BOOK`, `PAGE` | none | `OH-COUNTIES` |
| OH | `oh.greene.last_sale` | `oh.greene.parcels` | 77,825 (77,955) | `Sale_Date` (date field) | `Sale_Price` | none | none | `OH-COUNTIES` |
| OH | `oh.holmes.last_sale` | `oh.holmes.parcels` | 28,548 (28,902) | `Sales_Date` (date field) | `Sales_Amount` | `Conveyance_Number`, `Sales_Count` | none | `OH-COUNTIES` |
| OH | `oh.lorain.last_sale` | `oh.lorain.parcels` | 152,607 (202,027) | `LASTSALEDATE` (date field) | `LASTSALEPRICE` | `INSTRUMENTNUM` | none | `OH-COUNTIES` |
| OH | `oh.mahoning.last_sale` | `oh.mahoning.parcels` | 159,000 (160,739) | `SALEDATE` (date field) | `SALEAMOUNT` | `DEEDNUMBER` | none | `OH`, `OH-COUNTIES` |
| OH | `oh.tuscarawas.last_sale` | `oh.tuscarawas.parcels` | 60,765 (60,765) | `Date_Conve` (M/D/YYYY text) | `Considerat` | `Deed_Volum`, `Deed_Page` | none | `OH-COUNTIES` |
| OK | `ok.tulsa.last_sale` | `ok.tulsa.parcels` | 194,132 (285,168) | `SaleDate` (MM-DD-YYYY text (id windows)) | `SalePrice` | `DocumentDate`, `SaleConfirmation` | none | `OK` |
| OR | `or.josephine.last_sale` | `or.josephine.parcels` | 30,160 (41,768) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALE_TYPE` | none | `OR` |
| OR | `or.klamath.last_sale` | `or.klamath.parcels` | 51,369 (61,233) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALEBK` | none | `OR` |
| OR | `or.multnomah.last_sale` | `or.multnomah.parcels` | 166,886 (284,560) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_DATE` | none | `OR` |
| OR | `or.yamhill.last_sale` | `or.yamhill.parcels` | 42,399 (51,333) | `saledate` (MM-DD-YYYY text (id windows)) | `saleprice` | none | none | `OR` |
| PA | `pa.berks.last_sale` | `pa.berks.parcels` | 156,838 (156,838) | `DEED_DATE` (date field) | `DEEDAMOUNT` | `DEEDBOOK`, `DEEDPAGE` | none | `PA` |
| PA | `pa.chester.last_sale` | `pa.chester.parcels` | 194,771 (194,771) | `DEED_REC_D` (ISO text) | `LAST_SALE_` | `BOOK`, `PAGE` | none | `PA` |
| PA | `pa.cumberland.last_sale` | `pa.cumberland.parcels` | 100,222 (104,605) | `SALEDATE` (date field) | `SALEPRICE` | `DB_PG` | none | `PA` |
| PA | `pa.franklin.last_sale` | `pa.franklin.parcels` | 69,098 (69,390) | `SALE_DATE` (date field) | `SLH_PRICE` | `SLH_DEED_B`, `Conveyance` | none | `PA` |
| PA | `pa.montgomery.last_sale` | `pa.montgomery.parcels` | 302,343 (310,164) | `SALE_DATE_` (date field) | `CONSIDERAT` | `DEED_BOOK`, `DEED_PAGE` | none | `PA` |
| PA | `pa.york.last_sale` | `pa.york.parcels` | 173,180 (176,509) | `SALEDT` (DD-MON-YYYY text (id windows)) | `PRICE` | `DEED_BK`, `DEED_PG` | seller | `PA` |
| RI | `ri.portsmouth.last_sale` | `ri.portsmouth.parcels` | 9,544 (9,574) | `SALE_DATE` (ISO text) | `PRICE` | `Book` | none | `RI` |
| SC | `sc.beaufort.last_sale` | `sc.beaufort.parcels` | 138,522 (141,584) | `GisFile_SaleDate` (M/D/YYYY text) | `GisFile_SalePrice` | `GisFile_Book`, `GisFile_Page`, `GisFile_RecordDate` | none | `SC` |
| SC | `sc.berkeley.last_sale` | `sc.berkeley.parcels` | 122,695 (123,521) | `SaleDate` (date field) | `SalePrice` | `DeedBook`, `DeedPage` | none | `SC` |
| SC | `sc.dorchester.last_sale` | `sc.dorchester.parcels` | 76,399 (80,335) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED`, `RECORDING_` | seller, buyer | `SC` |
| SC | `sc.georgetown.last_sale` | `sc.georgetown.parcels` | 55,892 (57,312) | `SaleDate` (date field) | `SalePrice` | none | none | `SC` |
| SC | `sc.greenville.last_sale` | `sc.greenville.parcels` | 244,932 (244,932) | `DEEDDATE` (date field) | `SLPRICE` | `CUBOOK`, `CUPAGE` | none | `SC` |
| SC | `sc.lexington.last_sale` | `sc.lexington.parcels` | 147,082 (147,217) | `SaleDate` (date field) | `SalePrice` | `CAMA_DeedBook`, `CAMA_DeedPage` | none | `SC` |
| TN | `tn.davidson.last_sale` | `tn.davidson.parcels` | 288,042 (288,093) | `OwnDate` (date field) | `SalePrice` | `OwnInstr` | none | `TN` |
| TN | `tn.hamilton.last_sale` | `tn.hamilton.parcels` | 170,316 (170,316) | `SALE1DATE` (date field) | `SALE1CONSD` | `SALE1BOOK`, `SALE1PAGE` | none | `TN` |
| TN | `tn.washington.last_sale` | `tn.washington.parcels` | 61,159 (61,532) | `SALEDATE` (M/D/YYYY text) | `PRICE` | `DEEDBKPG` | none | `TN` |
| VA | `va.albemarle.last_sale` | `va.albemarle.parcels` | 51,034 (51,036) | `lastsaledate` (date field) | `lastsaleprice` | none | none | `VA-COUNTIES` |
| VA | `va.chesapeake_city.last_sale` | `va.chesapeake_city.parcels` | 92,867 (92,870) | `TRANSFER` (date field) | `CONSIDERATION` | `DEEDBK`, `DEEDPG` | none | `VA-COUNTIES` |
| VA | `va.chesterfield.last_sale` | `va.chesterfield.parcels` | 150,442 (151,040) | `SaleDate` (ISO text) | `SalePrice` | `DeedBook`, `Page` | none | `VA-COUNTIES` |
| VA | `va.fauquier.last_sale` | `va.fauquier.parcels` | 36,328 (36,328) | `LASTSALEDA` (ISO text) | `LASTSALEPR` | none | none | `VA-COUNTIES` |
| VA | `va.henrico.last_sale` | `va.henrico.parcels` | 124,391 (124,457) | `LAST_SALE_DATE` (date field) | `LAST_SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | `VA-COUNTIES` |
| VA | `va.roanoke_county.last_sale` | `va.roanoke_county.parcels` | 47,261 (47,572) | `SaleDateYMD1` (date field) | `SalePrice1` | `SaleLegalReference1`, `SaleInstrumentType1` | none | `VA-COUNTIES` |
| VA | `va.spotsylvania.last_sale` | `va.spotsylvania.parcels` | 69,550 (69,550) | `TRANSFERDATE` (M/D/YYYY text) | `SALEPRICE` | `BOOKNUM`, `PAGE` | none | `VA-COUNTIES` |
| WA | `wa.thurston.last_sale` | `wa.thurston.parcels` | 82,564 (131,382) | `SALE_DATE` (M/D/YYYY text) | `SALE_PRICE` | none | seller | `WA` |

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
| ND | listed as non-disclosure by most sources (one says it changed in 2013) | `nd.statewide.parcels`, no price column |
| TX | no price disclosure; appraisal districts' sale data are confidential | CAD rolls and `tx.harris.clerk.rp` carry no price |
| UT | no price disclosure | `ut.utah.recorder_index` carries no price |
| WY | statement of consideration to the assessor; not public | `wy.statewide.parcels` (its fields were not listed: the layer did not answer on 2026-12-10) |

Some lists also name Indiana (its sales disclosure forms are published: `in.dlgf.sales_disclosures`)
and South Dakota (Beadle, Codington and Miner county layers carry a sale price column; checked
in batch 2 and not loaded, see below).

## Checked in batch 1 and not loaded

| Candidate | Why not |
|---|---|
| Wisconsin DOR real estate transfer returns (eRETR) | The historical data page now redirects to My Tax Account (tap.revenue.wi.gov), a JavaScript session app; no plain file. Phase 2 (portal). |
| Minnesota eCRV weekly sales extract | Given on request (ecrv.support@state.mn.us); the public eCRV search is per record. Phase 2. Statewide MN prices come from `mn.statewide.last_sale` instead (60 counties). |
| New York ORPTS SalesWeb (sales outside NYC, 10 years) | An application in the Municipal Data Portal behind a NY.gov ID login. No bulk file found. |
| King County WA assessor sales | The data download page requires accepting an acknowledgment of RCW 42.56.070(9) (no use of lists of individuals for commercial purposes) before the files. Not loaded. |
| Connecticut OPM "Real Estate Sales 2001-2024 GL" (data.ct.gov 5mzw-sjtu) | Town, address, price and dates, but no parcel id: it can be linked only by address. Checked in batch 2: not linked (see below). |
| Maine GeoLibrary last sale (`me.statewide.parcels` LS_PRICE) | 66,078 of 522,253 rows have a price above zero. Deferred. |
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
| `co.weld.property_sales` | `CO` | PARCELNO = `co.statewide.parcels` parcel_id (12-digit Weld parcel number) |
| `mn.minneapolis.property_sales` and its 2002-2016, 2014-2015 and 2017 layers | `MN` | PIN cut or padded to the 13-digit Hennepin PIN = `mn.metro.parcels` COUNTY_PIN |
| `oh.cuyahoga.parcel_sales` | `OH-COUNTIES` | PARCEL_ID ('00101007') = `oh.cuyahoga.parcels` parcel_id |
| `oh.clermont.property_sales` | `OH`, `OH-COUNTIES` | parid = `oh.clermont.parcels` PIN |
| `oh.franklin.transfers_010`, `_020_277`, `_410_610` | `OH-COUNTIES` | parcel number rewritten to `oh.franklin.parcels` PARCELID |
| `oh.stark.property_sales` | `OH-COUNTIES` | PARID = `oh.stark.parcels` PIN |
| `or.jackson.latest_sales` | `OR` | AccountId = `or.jackson.parcels` ACCOUNT |
| `ne.lancaster.property_sales_2013_2018` | `NE-COUNTIES` | Parcel_ID without dashes = `ne.lancaster.parcels` PARCELID |
| `sc.spartanburg.last_deed`, `sc.york.last_deed` | `SC` | the owner layers themselves |
| `va.virginia_beach.property_sales` | `VA-COUNTIES` | GPIN ('24251321530000') = `va.virginia_beach_city.parcels` PARCELID |
| `va.lynchburg.last_sale` | `VA-COUNTIES` | the owner layer itself |
| `dc.otr.property_sales` | `DC` | SSL = `dc.statewide.parcels` SSL |
| `pa.allegheny.property_sales` | `PA-ALLEGHENY` | PARID = `pa.allegheny.parcels` PIN (16 characters, '0102P00193000000') |
| `wa.grant.parcel_sales` | `WA` | PARCELNUMBER = `wa.grant.parcels` PARCEL (9 digits) |
| `fl.dor.sdf` | `FL` | `<FIPS5>-<PARCEL_ID>`, the key of `fl.dor.nal` (the same DOR roll) |
| `md.sdat.transfers_1`, `_2`, `_3` | `MD-COUNTIES` (added; `MD-BALTIMORE` already read them) | SDAT's acctid ('2201003739', '2305028280') = the Washington (CountyCode + TaxAccNo), Wicomico, Charles and St. Mary's layers' keys; Montgomery's DISTRICT + ACCT lacks SDAT's county code '16', so Montgomery gets `md.montgomery.last_sale` instead |

Not wired: `va.fairfax.real_estate_sales` (no run has a Fairfax owner layer),
`wa.benton.sales_history` (no Benton owner layer) and `wa.clark.taxlot_sales` (keyed to
`wa.statewide.parcels`, which no run reads as owners). These configs did not change, so no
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

`va.chesapeake_city.last_sale`: its fixture was recorded on 2026-12-10, but the live fetch later that day got HTTP 503 "User couldn't access this resource" from the City's MapServer for every query, the parcel layer `va.chesapeake_city.parcels` reads included; not counted.

## Batch 3: what to cover next

1. Earlier sales the county layers keep beside the latest, one config per slot: Boone KY
   (sales 2-3), Hamilton TN (2-4), Roanoke County VA (2-6), Grand Traverse MI (Last2_*),
   Franklin PA (PREVIOUS_*), Washington TN (V_*: the last valid sale), York PA (PREV_PRICE).
2. Owner layers for Fairfax VA, Benton WA and Clark WA, so their loaded sales are read.
3. Connecticut OPM sales history (needs the address rule above) and Chatham GA (a date from
   three fields): owner decisions.
4. Whole-state files still missing: North Carolina and Georgia county sales files, Ohio
   county auditor transfer files beyond those loaded, and the phase 2 sources (WI eRETR, MN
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

