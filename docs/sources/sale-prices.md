# Sale prices and transfer-tax records: coverage by state

Checked 2026-12-10 (batch 1 of the property-context loop). Counts and source ids only; no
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
| CO | `co.statewide.last_sale` (new) | 22 of the 44 public counties send a sale | latest sale | all years | 1,414,187 dated sales | none | `CO` |
| CO | `co.adams.property_sales` | Adams County | every sale | 1901 on | 770,885 | seller, buyer | `CO` |
| CO | `co.denver.property_sales` | Denver | every sale | 2010 on | 315,528 | seller, buyer | `CO` |
| CO | `co.douglas.property_sales` | Douglas County | every sale | all years | 686,995 | seller, buyer | `CO` |
| CO | `co.weld.property_sales` | Weld County | every sale | 2010 on | 244,141 | seller, buyer | not read |
| CT | `ct.cama.sales` | statewide (169 towns) | latest sale | all years | 1,359,259 parcels | seller, buyer | `CT` |
| DC | `dc.otr.property_sales` | District | every sale (CAMA history) | all years | 423,969 | none | not read |
| FL | `fl.dor.sdf` | statewide (67 counties) | every sale in the roll year | current roll | not counted | none | not read |
| FL | `fl.hillsborough.or`, `fl.hernando.or`, `fl.putnam.or` | 3 counties | recorder index | per config | not counted | grantor, grantee | `FL` |
| IL | `il.ptax.transfers` | statewide | every deed (PTAX-203) | 2014 on | not counted | seller, buyer | `IL-COOK` |
| IL | `il.cook.sales` | Cook County | every sale | 1971 on | 2.69M | seller, buyer | `IL-COOK` |
| IN | `in.dlgf.sales_disclosures` | statewide | every sale (SDF) | 2008 on | about 3.5M forms | seller, buyer | `IN` (record_owners) |
| IN | `in.st_joseph.transfer_history` | St. Joseph County | every transfer | per config | 473,210 | seller, buyer | `IN`, `IN-STJOSEPH` |
| MA | `ma.statewide.last_sale` (new) | statewide (351 towns) | latest sale | all years | 2,183,537 with a price | none | `MA` |
| MD | `md.sdat.transfers_1`, `_2`, `_3` | statewide | three latest transfers per account | 1950 on | 2.43M accounts | seller | `MD-BALTIMORE` |
| MI | `mi.detroit.property_sales` | Detroit | every sale | 2011 on | 545,455 | seller, buyer | `MI-DETROIT` |
| MN | `mn.statewide.last_sale` (new) | 60 of 87 counties (open-data opt-in) | latest sale | all years | 1,020,097 dated, 970,668 priced | none | `MN` |
| MN | `mn.grant.parcel_sales`, `mn.isanti.parcel_sales`, `mn.polk.parcel_sales` | 3 counties | every sale | per config | 7,260; 38,323; 26,223 | seller, buyer | `MN` |
| MN | `mn.minneapolis.property_sales` (+ 3 archive layers) | Minneapolis | every sale (eCRV) | 2002-2017, 2021-2025 | 38,566 + 82,357 | seller, buyer | not read |
| NE | `ne.statewide.last_sale` (new) | statewide (93 counties) | latest sale | all years | 824,607 dated, 559,414 priced | none | `NE-COUNTIES`, `NE-DOUGLAS` |
| NE | `ne.lancaster.property_sales_2013_2018` | Lancaster County | every sale | 2013-2018 | 7,000 | seller, buyer | not read |
| NJ | `nj.treasury.sr1a` (new) | statewide (21 counties) | every deed (SR1A) | recorded 2019 to 2026-10 | 1,446,181 deeds, 1,422,932 priced (8 files, counted 2026-12-10) | none (published blank) | `NJ` |
| NV | `nv.clark.property_sales` | Clark County | every sale | 1950 on | 1,971,674 | seller, buyer | not read |
| NY | `ny.nyc.acris.real` | New York City | every recorded document | per adapter | not counted | grantor, grantee | `NY` |
| OH | `oh.cuyahoga.last_transfer` | Cuyahoga County | latest transfer | all years | 560,993 | seller, buyer | `OH-COUNTIES` |
| OH | `oh.cuyahoga.parcel_sales` | Cuyahoga County | every sale | 2021 on | 138,445 | none | not read |
| OH | `oh.clermont.property_sales` | Clermont County | every sale | 2016 on | 63,104 | seller, buyer | not read |
| OH | `oh.franklin.transfers_010`, `_020_277`, `_410_610` | Franklin County | every transfer | 1980s on | 428,170 (one of three) | buyer | not read |
| OH | `oh.stark.property_sales` | Stark County | every sale | 2001 on | 306,601 | seller, buyer | not read |
| OR | `or.jackson.latest_sales` | Jackson County | latest sale | 2002 on | 60,577 | seller, buyer | not read |
| PA | `pa.philadelphia.rtt` | Philadelphia | every document (realty transfer tax) | per adapter | not counted | grantor, grantee | `PA` |
| PA | `pa.allegheny.property_sales` | Allegheny County | every deed | 2012 on | 508,924 | seller, buyer | not read |
| SC | `sc.spartanburg.last_deed`, `sc.york.last_deed` | 2 counties | latest sale | as the roll | 182,642; 129,091 | seller, owner | not read |
| TN | `tn.rutherford.last_sale` | Rutherford County | latest sale | as the roll | 123,418 | seller, buyer | `TN` |
| VA | `va.fairfax.real_estate_sales` | Fairfax County | every sale | 1867 on | 1,448,305 | seller, buyer | not read |
| VA | `va.virginia_beach.property_sales` | Virginia Beach | every sale | all years | 598,161 | seller, buyer | not read |
| VA | `va.norfolk.property_transfers` | Norfolk | every transfer | all years | 74,295 | seller, buyer | `VA-COUNTIES` |
| VA | `va.lynchburg.last_sale` | Lynchburg | latest sale | as the roll | 32,620 | seller, owner | not read |
| VT | `vt.tax.property_transfers`, `vt.tax.property_transfers_archive` | statewide | every transfer-tax return | 2019 on (+ archive) | 238,242 | seller, buyer | `VT` |
| WA | `wa.benton.sales_history` | Benton County | every sale | 1900 to 2022-04 | 360,381 | seller, buyer | not read |
| WA | `wa.clark.taxlot_sales` | Clark County | latest sale (REET affidavit) | 1957 on | 178,779 | none | not read |
| WA | `wa.grant.parcel_sales` | Grant County | every qualifying sale | 2014 and older to 2025 | about 78,000 | seller | not read |

Deed indexes without a price, for transfer dates only: `tx.harris.clerk.rp` (Harris County
TX), `tx.williamson.cad_last_transfer`, `ut.utah.recorder_index`, `al.madison.last_deed`.

Statewide price coverage after batch 1: CT, FL (no names, not read by the run), IL, IN, MA,
MD, NE, NJ, VT, plus CO and MN for the counties their open layers carry.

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
| LA | no disclosure required (some sources: price public only when the act of sale states it) | Ascension, Livingston and Tangipahoa parish layers carry a sale price column (not loaded) |
| MS | no price disclosure | `ms.statewide.parcels`, no price |
| MO | no statewide disclosure; some counties (sources name St. Louis County and Jackson County) require it | no price loaded |
| MT | realty transfer certificate to the state; price not public | `mt.statewide.parcels`, no price |
| NM | sworn transfer declaration to the assessor; not public | no price |
| ND | listed as non-disclosure by most sources (one says it changed in 2013) | `nd.statewide.parcels`, no price column |
| TX | no price disclosure; appraisal districts' sale data are confidential | CAD rolls and `tx.harris.clerk.rp` carry no price |
| UT | no price disclosure | `ut.utah.recorder_index` carries no price |
| WY | statement of consideration to the assessor; not public | `wy.statewide.parcels` (its fields were not listed: the layer did not answer on 2026-12-10) |

Some lists also name Indiana (its sales disclosure forms are published: `in.dlgf.sales_disclosures`)
and South Dakota (Beadle, Codington and Miner county layers carry a sale price column).

## Checked in batch 1 and not loaded

| Candidate | Why not |
|---|---|
| Wisconsin DOR real estate transfer returns (eRETR) | The historical data page now redirects to My Tax Account (tap.revenue.wi.gov), a JavaScript session app; no plain file. Phase 2 (portal). |
| Minnesota eCRV weekly sales extract | Given on request (ecrv.support@state.mn.us); the public eCRV search is per record. Phase 2. Statewide MN prices come from `mn.statewide.last_sale` instead (60 counties). |
| New York ORPTS SalesWeb (sales outside NYC, 10 years) | An application in the Municipal Data Portal behind a NY.gov ID login. No bulk file found. |
| King County WA assessor sales | The data download page requires accepting an acknowledgment of RCW 42.56.070(9) (no use of lists of individuals for commercial purposes) before the files. Not loaded. |
| Connecticut OPM "Real Estate Sales 2001-2024 GL" (data.ct.gov 5mzw-sjtu) | Town, address, price and dates, but no parcel id: it can be linked only by address. Batch 2 candidate. |
| Maine GeoLibrary last sale (`me.statewide.parcels` LS_PRICE) | 66,078 of 522,253 rows have a price above zero. Deferred. |
| Wayne County MI parcel layer (sale_date, amt_sale_price; 273,969 priced) | Detroit's own sales are loaded (`mi.detroit.property_sales`); deferred to batch 2. |
| `nj.statewide.parcels` MOD-IV last sale (SALE_PRICE, DEED_DATE) | The SR1A file carries every deed since 2019 with its price. |

`www.nj.gov` answers bursts of downloads with a bot check's HTML page (Imperva); the SR1A
adapter spaces requests 30 seconds apart and fails a partition whose body is not a zip, so a
build retries it rather than reading the page.

## Batch 2: what to cover next

1. Wire the loaded sales sources no match run reads yet (table above, "not read"): Clark NV,
   Fairfax and Virginia Beach VA, DC, Allegheny PA, Franklin, Stark, Clermont and Cuyahoga
   OH, Weld CO, Minneapolis, the WA counties, `fl.dor.sdf`; each needs its run's owner layer
   to key parcels the same way (check before wiring).
2. Sale columns of county parcel layers already loaded (found 2026-12-10 by listing every
   parcel config's fields): OH Franklin, Summit, Lorain, Mahoning, Fairfield, Greene, Holmes,
   Tuscarawas; PA Montgomery, Berks, York, Cumberland, Franklin, Chester; OK Oklahoma, Tulsa;
   OR Multnomah, Josephine, Klamath, Yamhill, Marion; NV Washoe; TN Davidson, Hamilton,
   Washington, Williamson; VA Henrico, Chesterfield, Albemarle, Fauquier, Spotsylvania,
   Chesapeake, Roanoke County; SC Beaufort, Berkeley, Dorchester, Georgetown, Greenville,
   Lexington, Pickens, Lancaster; GA Chatham, Clayton, Bibb; MD Montgomery, Washington,
   Wicomico, Baltimore City; MI Wayne, Grand Traverse; IA Scott, Woodbury; KY Boone; LA
   Ascension, Livingston, Tangipahoa; WA Thurston; NE Cass; SD Beadle, Codington, Miner; IN
   Vanderburgh; AL Morgan; RI Portsmouth.
3. Whole-state files still missing: Connecticut OPM sales history (address-linked), North
   Carolina and Georgia county sales files (no statewide file found), Ohio county auditor
   transfer files beyond those loaded, and the phase 2 sources above (WI eRETR, MN eCRV
   extract, NY SalesWeb) once the owner moves to phase 2.
