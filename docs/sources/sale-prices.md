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
| CO | `co.statewide.last_sale` (new) | 22 of the 44 public counties send a sale | latest sale | all years | 1,414,187 dated sales | none | `CO` |
| CO | `co.adams.property_sales` | Adams County | every sale | 1901 on | 770,885 | seller, buyer | `CO` |
| CO | `co.denver.property_sales` | Denver | every sale | 2010 on | 315,528 | seller, buyer | `CO` |
| CO | `co.douglas.property_sales` | Douglas County | every sale | all years | 686,995 | seller, buyer | `CO` |
| CO | `co.saguache.property_sales` | Saguache County | every sale | 2022 on | 3,591 (2,206 priced) | seller, buyer | `CO` |
| CO | `co.boulder.recorded_documents` | Boulder County | every document tied to an account (deed codes with a plain meaning read as DEED, the rest OTHER) | 1901 on | 756,379 rows (390,050 priced) | none | `CO` |
| CO | `co.san_miguel.sales_documents` | San Miguel County | every deed | 1920 on | 38,052 documents, 22,831 priced | seller, buyer | `CO` |
| CO | `co.washington.property_sales` | Washington County | every document in the assessor's history | 2016-12-11 on | 6,922 | seller, buyer | `CO` |
| CO | `co.weld.property_sales` | Weld County | every sale | 2010 on | 244,141 | seller, buyer | `CO` |
| CT | `ct.cama.sales` | statewide (169 towns) | latest sale | all years | 1,359,259 parcels | seller, buyer | `CT` |
| DC | `dc.otr.property_sales` | District | every sale (CAMA history) | all years | 423,969 | none | `DC` |
| FL | `fl.dor.sdf` | statewide (67 counties) | every sale in the roll year | current roll | not counted | none | `FL` |
| FL | `fl.franklin.property_sales` | Franklin County | every sale | 2016-12-11 on | 18,669 | seller, buyer | `FL` |
| FL | `fl.hillsborough.or`, `fl.hernando.or`, `fl.putnam.or` | 3 counties | recorder index | per config | not counted | grantor, grantee | `FL` |
| FL | `fl.orange.property_sales` | Orange County (Orlando) | every sale, one row per parcel | 2022 on | 218,688 (136,709 above $100) | seller, buyer | `FL` |
| ID | `id.bear_lake.property_transfers` | Bear Lake County | every transfer | most from 2000 on | 32,652 (718 priced) | seller, buyer | `ID` |
| IL | `il.ptax.transfers` | statewide | every deed (PTAX-203) | 2014 on | not counted | seller, buyer | `IL-COOK`, `IL-COUNTIES` |
| IL | `il.cook.sales` | Cook County | every sale | 1971 on | 2.69M | seller, buyer | `IL-COOK` |
| IA | `ia.johnson.iowa_city_sales` | Iowa City | every listed sale | most from 1995 on | 37,283 (34,689 sales, one row per parcel) | sellers, buyers | `IA` |
| IN | `in.dlgf.sales_disclosures` | statewide | every sale (SDF) | 2008 on | about 3.5M forms | seller, buyer | `IN` (record_owners) |
| IN | `in.st_joseph.transfer_history` | St. Joseph County | every transfer | per config | 473,210 | seller, buyer | `IN`, `IN-STJOSEPH` |
| MA | `ma.statewide.last_sale` (new) | statewide (351 towns) | latest sale | all years | 2,183,537 with a price | none | `MA` |
| MD | `md.sdat.transfers_1`, `_2`, `_3` | statewide | three latest transfers per account | 1950 on | 2.43M accounts | seller | `MD-BALTIMORE`, `MD-COUNTIES` |
| MI | `mi.detroit.property_sales` | Detroit | every sale | 2011 on | 545,455 | seller, buyer | `MI-DETROIT` |
| MI | `mi.sault_ste_marie.transfers_1`, `_2`, `_3` | Sault Ste. Marie (Chippewa County) | latest three sales, one source each | 1931 on | 5,411; 3,977; 2,667 | seller, buyer | `MI-COUNTIES` |
| MN | `mn.statewide.last_sale` (new) | 60 of 87 counties (open-data opt-in) | latest sale | all years | 1,020,097 dated, 970,668 priced | none | `MN` |
| MN | `mn.grant.parcel_sales`, `mn.isanti.parcel_sales`, `mn.polk.parcel_sales` | 3 counties | every sale | per config | 7,260; 38,323; 26,223 | seller, buyer | `MN` |
| MN | `mn.minneapolis.property_sales` (+ 3 archive layers) | Minneapolis | every sale (eCRV) | 2002-2017, 2021-2025 | 38,566 + 82,357 | seller, buyer | `MN` |
| ND | `nd.cass.property_sales` | Cass County outside Fargo | sales the county judged usable | most from 2010 on | 12,578 | seller, buyer | `ND` |
| NE | `ne.statewide.last_sale` (new) | statewide (93 counties) | latest sale | all years | 824,607 dated, 559,414 priced | none | `NE-COUNTIES`, `NE-DOUGLAS` |
| NE | `ne.lancaster.property_sales_2013_2018` | Lancaster County | every sale | 2013-2018 | 7,000 | seller, buyer | `NE-COUNTIES` |
| NJ | `nj.treasury.sr1a` (new) | statewide (21 counties) | every deed (SR1A) | recorded 2019 to 2026-10 | 1,446,181 deeds, 1,422,932 priced (8 files, counted 2026-12-10) | none (published blank) | `NJ` |
| NV | `nv.clark.property_sales` | Clark County | every sale | 1950 on | 1,971,674 | seller, buyer | `NV-COUNTIES` |
| NV | `nv.douglas.property_sales` | Douglas County | every document in the assessor's history | 2016-12-11 on | 44,509 | seller, buyer | `NV-COUNTIES` |
| NV | `nv.humboldt.property_sales` | Humboldt County | every document in the assessor's history | 2016-12-11 on | 25,185 | seller, buyer | `NV-COUNTIES` |
| NV | `nv.lander.property_sales` | Lander County | every document in the assessor's history | 2016-12-11 on | 8,828 | seller, buyer | `NV-COUNTIES` |
| NY | `ny.nyc.acris.real` | New York City | every recorded document | per adapter | not counted | grantor, grantee | `NY` |
| OH | `oh.cuyahoga.last_transfer` | Cuyahoga County | latest transfer | all years | 560,993 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.cuyahoga.parcel_sales` | Cuyahoga County | every sale | 2021 on | 138,445 | none | `OH-COUNTIES` |
| OH | `oh.clermont.property_sales` | Clermont County | every sale | 2016 on | 63,104 | seller, buyer | `OH`, `OH-COUNTIES` |
| OH | `oh.franklin.transfers_010`, `_020_277`, `_410_610` | Franklin County | every transfer | 1980s on | 428,170 (one of three) | buyer | `OH-COUNTIES` |
| OH | `oh.stark.property_sales` | Stark County | every sale | 2001 on | 306,601 | seller, buyer | `OH-COUNTIES` |
| OR | `or.jackson.latest_sales` | Jackson County | latest sale | 2002 on | 60,577 | seller, buyer | `OR` |
| PA | `pa.philadelphia.rtt` | Philadelphia | every document (realty transfer tax) | per adapter | not counted | grantor, grantee | `PA` |
| PA | `pa.allegheny.property_sales` | Allegheny County | every deed | 2012 on | 508,924 | none | `PA-ALLEGHENY` |
| NE | `ne.richardson.property_sales` | Richardson County | every sale | Oct 2023 to Feb 2026 | 330 | seller, buyer | `NE-COUNTIES` |
| PR | `pr.bayamon.property_sales` | Bayamon, Puerto Rico | latest sale | 1928 on | 52,635 (37,703 above $1) | seller, buyer | `PR` |
| NC | `nc.haywood.property_sales` | Haywood County | qualified sales | 2018 to 2020 | 4,839 (4,828 priced) | none | `NC` |
| SC | `sc.spartanburg.last_deed`, `sc.york.last_deed` | 2 counties | latest sale | as the roll | 182,642; 129,091 | seller, owner | `SC` |
| SD | `sd.lincoln.property_sales` | Lincoln County | every sale | most from 1995 on | 100,659 (83,797 sales, one row per parcel) | seller, buyer | `SD` |
| TN | `tn.rutherford.last_sale` | Rutherford County | latest sale | as the roll | 123,418 | seller, buyer | `TN` |
| NY | `ny.sullivan.conveyances` | Sullivan County | deeds as the tax map office logs them | most from 2006 on | 70,157 (no prices) | buyer | `NY` |
| OH | `oh.union.sales` | Union County | every sale | 1970 on | 68,544 rows, all priced | buyer | `OH-COUNTIES` |
| VA | `va.fairfax.real_estate_sales` | Fairfax County | every sale | 1867 on | 1,448,305 | none | not read (no run has a Fairfax owner layer) |
| VA | `va.virginia_beach.property_sales` | Virginia Beach | every sale | all years | 598,161 | none | `VA-COUNTIES` |
| VA | `va.norfolk.property_transfers` | Norfolk | every transfer | all years | 74,295 | seller, buyer | `VA-COUNTIES` |
| VA | `va.richmond_city.property_sales` | Richmond City | every transfer | Oct 2021 to Oct 2024 | 13,938, all priced | none | `VA-RICHMOND` |
| VA | `va.charles_city.property_sales` | Charles City County | sales history | 1900 on | 3,459 (1,333 priced) | buyer | `VA-COUNTIES` |
| VA | `va.bedford.transfers_1`, `_2`, `_3` | Bedford County | latest three sales, one source each | most from 1991 on | 43,484; 34,251; 24,719 (26,502; 19,392; 13,260 priced) | seller | not read yet (its owner layer is on another branch) |
| VA | `va.roanoke_city.property_transfers` | Roanoke City | every transfer | 1901 on | 214,866 (129,667 priced) | seller, buyer | not read yet (its owner layer is on another branch) |
| VA | `va.lynchburg.last_sale` | Lynchburg | latest sale | as the roll | 32,620 | seller, owner | `VA-COUNTIES` |
| VT | `vt.tax.property_transfers`, `vt.tax.property_transfers_archive` | statewide | every transfer-tax return | 2019 on (+ archive) | 238,242 | seller, buyer | `VT` |
| WI | `wi.racine.sales_history` | Racine County | every priced sale | Dec 2024 on (about two years) | 8,679 | seller, buyer | not read yet (no Racine owner layer) |
| WI | `wi.revenue.retr` | statewide (72 counties) | every transfer return | 2021 on (the tool keeps five to six years) | about 15,000 a month | seller, buyer | not read yet |
| WA | `wa.benton.sales_history` | Benton County | every sale | 1900 to 2022-04 | 360,381 | seller, buyer | not read (no run has a Benton owner layer) |
| WA | `wa.clark.taxlot_sales` | Clark County | latest sale (REET affidavit) | 1957 on | 178,779 | none | not read (keyed to `wa.statewide.parcels`, which no run reads) |
| WA | `wa.grant.parcel_sales` | Grant County | every qualifying sale | 2014 and older to 2025 | about 78,000 | seller | `WA` |
| WA | `wa.douglas.property_sales` | Douglas County | every sale in TaxSifter's Sales Search | 2016-12 on | 17,705 (10,284 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.ferry.property_sales` | Ferry County | every sale in TaxSifter's Sales Search | 2016-12 on | 5,417 (2,440 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.garfield.property_sales` | Garfield County | every sale in TaxSifter's Sales Search | 2025-10 on | 64 (41 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.grays_harbor.property_sales` | Grays Harbor County | every sale in TaxSifter's Sales Search | 2016-12 on | 43,532 (28,246 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.lincoln.property_sales` | Lincoln County | every sale in TaxSifter's Sales Search | 2016-12 on | 8,463 (4,516 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.pacific.property_sales` | Pacific County | every sale in TaxSifter's Sales Search | 2016-12 on | 18,303 (9,546 with a price) | none (names are not read) | not read yet (no owner layer for the county) |
| WA | `wa.skamania.property_sales` | Skamania County | every sale in TaxSifter's Sales Search | 2016-12 on | 5,948 (2,736 with a price) | none (names are not read) | not read yet (no owner layer for the county) |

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
Layers whose date is text in a form with no year window are read in 2,000-id windows (new
read-whole `date_format` values `mmddyyyy`, `dd-mon-yyyy` and `mon d yyyy` in
`equity.adapters.deeds`); a date split over number columns is joined by `date_parts`. Row
counts are the layer's on 2026-12-10 (rows with the date field filled, of all rows), 2026-12-23
for the rows added that day (Durham's is the rows read); they count parcel rows, not distinct
sales. "Not read yet": the county's owner layer is on another branch, or publishes no owner
(Marion County OR).

| State | Source id | Parcel layer | Dated rows (of all) | Date | Price | Reference | Parties | Read by run |
|---|---|---|---|---|---|---|---|---|
| AL | `al.morgan.last_sale` | `al.morgan.parcels` | 73,864 (76,972) | `LastSalesDate` (date field) | `SoldTotalPrice` | `LastDeed`, `Book1`, `Page1` | none | `AL` |
| GA | `ga.bibb.last_sale` | `ga.bibb.parcels` | 68,347 (71,505) | `SALEDATE` (date field) | `SALEPRICE` | `DEEDPAGE` | none | `GA` |
| GA | `ga.chatham.last_sale` | `ga.chatham.parcels` | not counted | `SALE_DATE` (date field) | `Sale_Price` | `Sale_Book`, `Sale_Page` | none | `GA` |
| GA | `ga.clayton.last_sale` | `ga.clayton.parcels` | 92,099 (92,100) | `SALEDATE` (yyyymmdd text) | `SALEPRICE` | `CURRENTDEEDBOOK`, `CURRENTDEEDPAGE`, `DEEDYEAR` | none | `GA` |
| IA | `ia.scott.last_sale` | `ia.scott.parcels` | 34,234 (75,501) | `SaleDate` (date field) | `SalePrice` | `Instr_Number`, `DeedDoc` | none | `IA` |
| IA | `ia.woodbury.last_sale` | `ia.woodbury.parcels` | 45,348 (55,596) | `sales_date` (ISO text) | `sale_price` | `deed_roll`, `deed_image`, `deed_filed_date` | none | `IA` |
| IL | `il.bureau.last_sale` | `il.bureau.parcels` | 14,782 (27,950) | `Date_Sold` (date field) | `Sale_Price` | `Document_Number` | none | not read yet |
| IL | `il.jasper.last_sale` | `il.jasper.parcels` | 2,741 (19,053) | `date_last_sale` (date field) | `gross_sale_price` | none | none | not read yet |
| IL | `il.rock_island.last_sale` | `il.rock_island.parcels` | 46,747 (65,900) | `date_last_sale` (date field) | `gross_sale_price` | none | none | not read yet |
| IL | `il.schuyler.last_sale` | `il.schuyler.parcels` | not counted (9,131) | `date_last_sale` (M/D/YYYY text (id windows)) | `gross_sale_price` | none | none | not read yet |
| IL | `il.warren.last_sale` | `il.warren.parcels` | 7,276 (14,193) | `SaleDate` (date field) | `NetConsideration` | `DocumentNumber` | none | not read yet |
| IN | `in.monroe.last_sale` | `in.monroe.parcels` | 32,028 (65,678) | `Latest_Sale_Date` (date field) | `Latest_Sale_Price` | none | none | not read yet |
| IN | `in.vanderburgh.last_sale` | `in.vanderburgh.parcels` | 61,110 (79,407) | `LastSaleDate` (date field) | `LastSalePrice` | none | none | `IN` |
| KY | `ky.boone.last_sale` | `ky.boone.parcels` | 50,454 (55,364) | `SALEDATE1` (M/D/YYYY text) | `SALEPRICE1` | `DEEDBKPG1` | none | `KY` |
| LA | `la.ascension.last_sale` | `la.ascension.parcels` | 34,280 (59,961) | `SaleDate` (date field) | `SalesPrice` | `DeedNumber` | none | `LA-COUNTIES` |
| LA | `la.livingston.last_sale` | `la.livingston.parcels` | 65,119 (83,119) | `SaleDate` ('Mon D YYYY' text (id windows)) | `SalesPrice` | `Book`, `Page`, `DeedNumber` | none | `LA-COUNTIES` |
| LA | `la.st_charles.last_sale` | `la.st_charles.parcels` | 32,446 (40,431) | `date_` (M/D/YYYY text (id windows)) | `salesprice` | none | none | not read yet |
| LA | `la.tangipahoa.last_sale` | `la.tangipahoa.parcels` | 75,329 (75,443) | `transfer_date` (date field) | `purchase_price` | `conv_book`, `conv_folio`, `instru_no` | none | `LA-COUNTIES` |
| MD | `md.baltimore_city.last_sale` | `md.baltimore_city.parcels` | 237,515 (237,515) | `SALEDATE` (MMDDYYYY text (id windows)) | `SALEPRIC` | `DEEDBOOK`, `DEEDPAGE` | none | `MD-BALTIMORE` |
| MD | `md.montgomery.last_sale` | `md.montgomery.parcels` | 260,620 (282,537) | `TRANSFER_DATE` (date field) | `SALES_PRICE` | `LIBER`, `FOLIO` | none | `MD-COUNTIES` |
| MI | `mi.bay.last_sale` | `mi.bay.parcels` | 36,385 (52,297) | `lastSaleDa` (date field) | `lastSalePr` | `liberpage` | none | not read yet |
| MI | `mi.grand_traverse.last_sale` | `mi.grand_traverse.parcels` | 38,945 (56,797) | `Last_Sale_Date` (date field) | `Last_Sale_Price` | `Last_Sale_Liber_page` | none | `MI-COUNTIES` |
| MI | `mi.lapeer.last_sale` | `mi.lapeer.parcels` | 28,102 (43,573) | `DateSold` (date field) | `SaleAmt` | `LiberPage` | none | not read yet |
| MI | `mi.wayne.last_sale` | `mi.wayne.parcels` | 340,038 (377,940) | `sale_date` (date field) | `amt_sale_price` | none | none | `MI-DETROIT` |
| MO | `mo.benton.last_sale` | `mo.benton.parcels` | 32,001 (32,456) | `date_acquire` (date field) | `consider` | `deed_bkpg` | none | not read yet |
| MO | `mo.christian.last_sale` | `mo.christian.parcels` | 41,898 | `sldate` (date field) | `slamt` | none | none | not read yet |
| MO | `mo.polk.last_sale` | `mo.polk.parcels` | 1,830 (19,873) | `sldate` (date field) | `slamt` | none | none | not read yet |
| MO | `mo.webster.last_sale` | `mo.webster.parcels` | 23,008 (23,128) | `date_acquire` (date field) | `consider` | `deed_bkpg` | none | not read yet |
| NC | `nc.durham.last_sale` | `nc.statewide.parcels` | 52,058 (134,160) | `DEED_DATE` (date field) | `PKG_SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | `NC` |
| NC | `nc.guilford.last_sale` | `nc.statewide.parcels` | 159,635 (223,605) | `PKG_SALE_DATE` (date field) | `PKG_SALE_PRICE` | none (the layer's deed book and page belong to the current deed) | none | `NC` |
| NC | `nc.onslow.last_sale` | `nc.statewide.parcels` | 96,940 (97,013) | `SALEDATE` (DD-MON-YY text) | `SALEPRICE` | `SALEBOOK`, `SALEPAGE` | none | `NC` |
| NE | `ne.cass.last_sale` | `ne.cass.parcels` | 15,783 (20,484) | `SaleDate` (date field) | `SaleAmount` | `DeedBook`, `DeedPage` | none | `NE-COUNTIES` |
| NV | `nv.washoe.last_sale` | `nv.washoe.parcels` | 194,316 (194,495) | `SALEDATE` (M/D/YYYY text) | `SALEPRICE` | none | none | `NV-WASHOE` |
| OH | `oh.fairfield.last_sale` | `oh.fairfield.parcels` | 69,468 (75,141) | `SALEDT` (date field) | `PRICE` | `INSTRUNO`, `BOOK`, `PAGE` | none | `OH-COUNTIES` |
| OH | `oh.greene.last_sale` | `oh.greene.parcels` | 77,825 (77,955) | `Sale_Date` (date field) | `Sale_Price` | none | none | `OH-COUNTIES` |
| OH | `oh.holmes.last_sale` | `oh.holmes.parcels` | 28,548 (28,902) | `Sales_Date` (date field) | `Sales_Amount` | `Conveyance_Number`, `Sales_Count` | none | `OH-COUNTIES` |
| OH | `oh.lorain.last_sale` | `oh.lorain.parcels` | 152,607 (202,027) | `LASTSALEDATE` (date field) | `LASTSALEPRICE` | `INSTRUMENTNUM` | none | `OH-COUNTIES` |
| OH | `oh.mahoning.last_sale` | `oh.mahoning.parcels` | 159,000 (160,739) | `SALEDATE` (date field) | `SALEAMOUNT` | `DEEDNUMBER` | none | `OH`, `OH-COUNTIES` |
| OH | `oh.tuscarawas.last_sale` | `oh.tuscarawas.parcels` | 60,765 (60,765) | `Date_Conve` (M/D/YYYY text) | `Considerat` | `Deed_Volum`, `Deed_Page` | none | `OH-COUNTIES` |
| OK | `ok.cleveland.last_sale` | `ok.cleveland.parcels` | 111,464 (122,153) | `SaleDate` (date field) | `SalePrice` | `LegalReference` | seller, buyer | `OK` |
| OK | `ok.tulsa.last_sale` | `ok.tulsa.parcels` | 194,132 (285,168) | `SaleDate` (MM-DD-YYYY text (id windows)) | `SalePrice` | `DocumentDate`, `SaleConfirmation` | none | `OK` |
| OR | `or.clackamas.last_sale` | `or.clackamas.parcels` | 154,755 | `SALEDATE` (YYYYMM text, month only, stored as the 1st (id windows)) | `SALEPRICE` | none | none | not read yet |
| OR | `or.josephine.last_sale` | `or.josephine.parcels` | 30,160 (41,768) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALE_TYPE` | none | `OR` |
| OR | `or.klamath.last_sale` | `or.klamath.parcels` | 51,369 (61,233) | `SALE_DATE` (date field) | `SALE_PRICE` | `SALEBK` | none | `OR` |
| OR | `or.marion.last_sale` | `or.marion.parcels` | 106,848 (115,870) | `INSTDATE` (date field) | `SALEPRICE` | `INSTNUM` | none | not read yet |
| OR | `or.multnomah.last_sale` | `or.multnomah.parcels` | 166,886 (284,560) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_DATE` | none | `OR` |
| OR | `or.washington.last_sale` | `or.washington.parcels` | 180,720 | `SALEDATE` (YYYYMM text, month only, stored as the 1st (id windows)) | `SALEPRICE` | none | none | not read yet |
| OR | `or.yamhill.last_sale` | `or.yamhill.parcels` | 42,399 (51,333) | `saledate` (MM-DD-YYYY text (id windows)) | `saleprice` | none | none | `OR` |
| PA | `pa.bedford.last_sale` | `pa.bedford.parcels` | 34,101 (34,225) | `SALE_CENTU`, `SALE_YEAR`, `SALE_MTH`, `SALE_DAY` (number columns (id windows)) | `SALE_AMT` | `DEED_BOOK`, `DEED_PAGE` | none | not read yet |
| PA | `pa.berks.last_sale` | `pa.berks.parcels` | 156,838 (156,838) | `DEED_DATE` (date field) | `DEEDAMOUNT` | `DEEDBOOK`, `DEEDPAGE` | none | `PA` |
| PA | `pa.butler.last_sale` | `pa.butler.parcels` | 95,401 (96,584) | `LastSaleDa` (date field) | `LastSalePr` | `Instruno` | none | not read yet |
| PA | `pa.cameron.last_sale` | `pa.cameron.parcels` | 3,604 (5,425) | `SaleCn`, `Saleyr`, `SaleMo`, `SaleDa` (number columns (id windows)) | `SaleAmt` | `DeedBook`, `DeedPage` | seller | not read yet |
| PA | `pa.centre.last_sale` | `pa.centre.parcels` | 61,394 (62,247) | `DateSale` (M/D/YYYY text (id windows)) | `SalePrice` | none | none | not read yet |
| PA | `pa.chester.last_sale` | `pa.chester.parcels` | 194,771 (194,771) | `DEED_REC_D` (ISO text) | `LAST_SALE_` | `BOOK`, `PAGE` | none | `PA` |
| PA | `pa.cumberland.last_sale` | `pa.cumberland.parcels` | 100,222 (104,605) | `SALEDATE` (date field) | `SALEPRICE` | `DB_PG` | none | `PA` |
| PA | `pa.franklin.last_sale` | `pa.franklin.parcels` | 69,098 (69,390) | `SALE_DATE` (date field) | `SLH_PRICE` | `SLH_DEED_B`, `Conveyance` | none | `PA` |
| PA | `pa.lebanon.last_sale` | `pa.lebanon.parcels` | 54,327 (54,441) | `SALE_DATE` (date field) | `SALE_PRICE` | `DEED_BOOK_` | none | not read yet |
| PA | `pa.mercer.last_sale` | `pa.mercer.parcels` | 46,630 (58,076) | `LAST_SALE_DATE` (date only) | `LAST_SALE_PRICE` | `DEED_REFERENCE` | none | `PA` |
| PA | `pa.montgomery.last_sale` | `pa.montgomery.parcels` | 302,343 (310,164) | `SALE_DATE_` (date field) | `CONSIDERAT` | `DEED_BOOK`, `DEED_PAGE` | none | `PA` |
| PA | `pa.perry.last_sale` | `pa.perry.parcels` | 22,460 (22,489) | `SLH_SALE_D` (date field) | `SLH_PRICE` | `SLH_BOOK` | none | not read yet |
| PA | `pa.snyder.last_sale` | `pa.snyder.parcels` | 15,433 (24,187) | `SaleCn`, `SaleYr`, `SaleMo`, `SaleDa` (number columns (id windows)) | `SaleAmt` | `DeedBook`, `DeedPage` | none | not read yet |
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
| VA | `va.franklin_county.last_sale` | `va.franklin_county.parcels` | 49,027 (49,475) | `consider_1` (date field) | `considerat` | `deed_book`, `deed_page` | seller | not read yet |
| VA | `va.henrico.last_sale` | `va.henrico.parcels` | 124,391 (124,457) | `LAST_SALE_DATE` (date field) | `LAST_SALE_PRICE` | `DEED_BOOK`, `DEED_PAGE` | none | `VA-COUNTIES` |
| VA | `va.mathews.last_sale` | `va.mathews.parcels` | 12,019 (12,163) | `Sale1D` (M/D/YYYY text (id windows)) | `Sale1Amt` | none | none | not read yet |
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
| `sc.spartanburg.last_deed`, `sc.york.last_deed` | `SC` | the owner layers themselves |
| `va.virginia_beach.property_sales` | `VA-COUNTIES` | GPIN ('24251321530000') = `va.virginia_beach_city.parcels` PARCELID |
| `va.lynchburg.last_sale` | `VA-COUNTIES` | the owner layer itself |
| `dc.otr.property_sales` | `DC` | SSL = `dc.statewide.parcels` SSL |
| `pa.hampton_twp.property_sales` (Hampton Township, 25,287 deeds 1931 to 2026 with seller and buyer) | `PA-ALLEGHENY` | PARCELID '618-H-228' written as `pa.allegheny.parcels` PIN '0618H00228000000' (195 of 200 sampled parcels are in that layer) |
| `pa.allegheny.property_sales` | `PA-ALLEGHENY` | PARID = `pa.allegheny.parcels` PIN (16 characters, '0102P00193000000') |
| `il.ptax.transfers` | `IL-COUNTIES` (added; `IL-COOK` already read it) | primary PIN, no dashes = `il.coles.parcels`, `il.ogle.parcels` Parcel (8,731 of 9,778 Coles deeds, 10,273 of 11,043 Ogle deeds, 2017 on) |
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
