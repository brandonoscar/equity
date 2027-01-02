# Open-data catalog sweep: datasets that tie a person's name to an address or a parcel

Swept 2027-01-01 and 2027-01-02. `OPENED` means the live service answered and about 200 rows were sampled for fill rates only. `READ ABOUT` means a page or search result described it. "Persons" is the share of sampled rows whose name field looks like a person's name, by a word-list test, so it is approximate. "Date" is the catalog's last-changed month, not the age of the newest record. Wells, business-name filings, company, FAA, IRS, FCC and voter files are left to the other notes in this folder.

**How much was finished.** The scan is partial.

| Catalog | Searched | Opened | Not finished |
|---|---|---|---|
| [Socrata, all US portals](https://api.us.socrata.com/api/catalog/v1?only=dataset&limit=1) | 43,143 datasets on 284 domains, every column list | 3,372 had a name plus an address or parcel column; 269 of the best sampled | 4 sets timed out |
| [ArcGIS Online search](https://www.arcgis.com/sharing/rest/search?f=json&q=parcels&num=1) | 33,200 items, 31,998 services | 10,924 services read (34%), 3,859 layers sampled | 21,074 services not read, many with off-topic titles; 1,500-item cap per state |
| [data.gov](https://catalog.data.gov/search?q=parcels) | 40 terms, 3 government types, 201 items | none beyond the above | 10 to a page, first pages only |
| CKAN city and state portals | 14 dataset lists | 2 California files | 6 portals refused the file download (403), so Boston, Milwaukee, San Antonio, Denton, Phoenix and Birmingham rows are unseen |
| OpenDataSoft, Junar | none | none | OpenDataSoft's robots.txt bars its API; Junar was not tried |

The long list is `open_data_leads.csv` in this folder: the sets of 1,000 rows or more, out of 2,789 found and 2,669 not matched to a held source (titles left out). That match is by dataset id, service address and item id, so **a copy of held data under another address still shows as "no"**. Many ArcGIS rows are student or consultant copies. Treat the CSV as leads, not as 2,669 usable sources.

## Which new datasets tie a person to an address or parcel?

### Takeaway
The best gain is county coverage: 37 layers with owner and parcel number reach 40 counties that have no stored parcel source. After that, the best finds are city and county permit files with owner names, one Colorado owner file that includes mobile homes and personal property, and older rolls that show past owners.

### Cited Findings

Ranked by likely use. All OPENED. None needs a login. Cost is zero.

| # | Dataset | Rows | Where | Name field (filled / persons) | Address, parcel | Second name | Date | Terms | Effort |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Parcel layers for uncovered counties (next table) | 1,003,651 | 40 counties, 14 states | owner | most have both | 13 of 37 | 2023-03 to 2026-12 | almost none stated | config each |
| 2 | [Agriculture and timber exemptions](https://data.texas.gov/d/4uks-rvt8) (also in state_registers.md) | 425,462 | Texas, statewide | `taxpayer_name` 100% / 93% | `master_street_address`; no parcel | none | 2027-01 | Public Domain | config |
| 3 | [Assessor owner table](https://storage.googleapis.com/lc-public/asr/assessor-public-owner.csv) | 179,527 | Larimer CO | `NAME1` 100% / 69% on real property, 91% on mobile homes | `MAILADDRESS2`, `PARCELNO` | `NAME2` | 2027-01-01 | ["for assessment purposes only"](https://larimer.gov//assessor/publicdata) | config |
| 4 | [Permits other than buildings](https://services.arcgis.com/v400IkDOw1ad7Yad/arcgis/rest/services/Permits_Other_Than_Buildings/FeatureServer/0) | 740,067 | Raleigh, Wake NC | `parcelownername` 96% / 40% | `originaladdressfull`, owner address, `cntyacctnum` | `grouptenantname` | 2026-10 | none stated | config |
| 5 | [Building permits](https://services1.arcgis.com/MiBZ4u97DWldovjI/arcgis/rest/services/BuildingPermitsCS/FeatureServer/0) | 219,021 | Alachua FL | `OwnerName` 100% / 71% | `FULLADDR`, `Parcel` | applicant company | 2026-10 | none stated | config |
| 6 | [Permits](https://bcgisdata.baltimorecountymd.gov/arcgis/rest/services/DevelopmentManagement/ActiveDevelopment/MapServer/0) | 165,089 | Baltimore County MD | `OWNER_NAME` 100% / 62% | `P_ADDRESS`, `OWNER_ADD`, `PARCEL` | `FORM_OWNER` (former owner) 79% | 2026-11 | none stated | config |
| 7 | [Permits](https://data.everettwa.gov/d/3w3u-656c) | 194,463 | Everett, Snohomish WA | `ownername` 99% / 51% | `siteaddress` | `tenantname` 20% | 2026-12 | "provided as is" | config |
| 8 | [Building permit report](https://data.roseville.ca.us/d/jksn-wr6f) | 143,845 | Roseville, Placer CA | `owner` 96% / 53% | `address`, `apn` 80% | `applicant_full_name` 49% | 2026-12 | none stated | config |
| 9 | [Rental property file](https://services1.arcgis.com/Mnt8FoJcogKtoVBs/arcgis/rest/services/TolemiRental/FeatureServer/1) | 52,956 | Columbia, Richland SC | `Owner` 100% / 69% | `Address1` | none | 2027-01 | none stated | config |
| 10 | [Septic permits](https://gis.randolphcountync.gov/arcgis/rest/services/EH/EH_Permits/FeatureServer/2) | 41,801 | Randolph NC | `Applicant` 99% / 94% | `ParcelNumber` | none | 2023-05 | none stated | config |
| 11 | [Code enforcement, water violations](https://services.arcgis.com/apTfC6SUmnNfnxuF/arcgis/rest/services/CodeEnforcementCasesMapService/FeatureServer/6) | 14,136 | Hillsborough FL | `Owner` 99% / 87% | `Address`, `Parcel` | none | 2027-01 | none stated | config |
| 12 | [Rental registrations](https://services1.arcgis.com/mg5xPlZs10O6tWPP/arcgis/rest/services/COB_RentalReg_Locations/FeatureServer/1) | 5,498 | Bellingham, Whatcom WA | `CONTACT_NAME` 100% / 82% | `SITE_ADDR`, `SITE_APN` | none | 2026-12 | warranty disclaimer | config |
| 13 | [Rental properties](https://services6.arcgis.com/qsfT0E2It2u5vqBg/arcgis/rest/services/Cochise_County_Rental_Properties/FeatureServer/0) | 7,999 | Cochise AZ | `OWNER_NAME` 100% / 74% | `SITUS_ADDR`, `apn` | none | 2026-09 | none stated | config |
| 14 | [Short-term rental licences](https://services1.arcgis.com/t1pOARESVtLutuqb/arcgis/rest/services/Short_Term_Rental_Portal_Data/FeatureServer/1) | 6,726 | Hilton Head, Beaufort SC | `Owner` 100% / 69% | `Physical_Address` | none | 2026-12 | none stated | config |
| 15 | [Manufactured homes](https://services6.arcgis.com/toubSXwoan3LMhOW/arcgis/rest/services/PP_Manufactured_Homes/FeatureServer/5) and [personal property](https://services6.arcgis.com/toubSXwoan3LMhOW/arcgis/rest/services/Personal_Property/FeatureServer/16) | 2,104 and 2,089 | Yamhill OR | `owner` 100% / 94%; `owner1` 100% / 50% | `situs_address_1`, `mailing_address_1`, `taxlot` | `owner_1` 55% | 2026-12 | none stated | config |
| 16 | [Mobile homes](https://services.arcgis.com/su8ic9KbA7PYVxPS/arcgis/rest/services/Mobile_Homes_in_Harris_County/FeatureServer/0) | 11,744 | Harris TX | `owner_name_1` 100% / 96% | `mail_addr_1`, `LOWPARCELID` | `owner_name_2` 15% | 2024-07 | "informational purposes" | config |
| 17 | [Business licences](https://maps.commerce.alaska.gov/server/rest/services/Economics_Related/Business_Licenses/MapServer/2) | 85,918 | Alaska, statewide | `Owners` 100% / 47% | `MailingLine1` | owners in one field | 2026-05 | disclaimer | config |
| 18 | [Property tax rolls 2002 to 2023](https://data.providenceri.gov/d/fd8d-n74v) | about 43,000 to 44,400 a year | Providence RI | owner first and last, 74% to 100% | formatted address, plat-lot | none | 2026-12 | Public Domain or ODC-BY on many | small adapter: columns change by year |
| 19 | [Sales with previous owner](https://data.wcad.org/d/pvyy-mm8r) | 667,393 | Williamson TX | `prevownername` 100% / 66% | none in the sample | none | 2027-01 | none stated | config; may repeat held sales |
| 20 | [Appraisal data 2024](https://data.texas.gov/d/6dqt-e958), [2023](https://data.texas.gov/d/khef-anha), [2022](https://data.texas.gov/d/vtby-uz4n), [2021](https://data.texas.gov/d/cwex-zmku) | 403,857 to 455,294 a year | Collin TX | `ownername` 100% / 49% to 92% | owner mailing | none | 2027-01 | none stated | config |
| 21 | [Archived sales 1997 to 2020](https://datacatalog.cookcountyil.gov/d/93st-4bxh) | 1,950,885, about 777,500 with names | Cook IL | `seller_name`, `buyer_name` 36% | `pin` | both parties | 2021-01 | none stated | config |
| 22 | [Permit applications](https://services5.arcgis.com/JisFYcK2mIVg9ueP/arcgis/rest/services/Permit_Applications_Point/FeatureServer/0) | 167,265 | Bend, Deschutes OR | `Owner` 99% / 23% | `Address`, `TAXLOT` | none | 2027-01 | none stated | config |

**Parcel layers for counties with no stored parcels.** All OPENED. The project's own county coverage file was checked by county code for each one. Row counts suggest whole counties, but no count was compared with an official parcel total. Row links go to the layer.

| State | County | Rows | Name | Address | Parcel | Date | Publisher |
|---|---|---|---|---|---|---|---|
| GA | Ben Hill | [11,619](https://services5.arcgis.com/HA2thkMWRBDb77XN/arcgis/rest/services/BH_Property/FeatureServer/1) | `LASTNAME` | `ADDRESS2` | `PARCEL_NO` | 2026-05 | Southern Georgia Regional Commission |
| GA | Carroll | [55,906](https://services6.arcgis.com/KqlaqVP5Rs5GgFBB/arcgis/rest/services/Carroll_County_Parcels_New/FeatureServer/0) | `LASTNAME` | `STREET_NAM` | `Parcel_no` | 2026-12 | not identified |
| GA | Hall | [87,241](https://services6.arcgis.com/4NXi6wiw68f67QoA/arcgis/rest/services/Buford_Stormwater_System_WFL1/FeatureServer/17) | `owner` | `site_locat` | `pin` | 2026-12 | not identified |
| GA | Johnson | [5,854](https://services1.arcgis.com/ue5fMdTkPeHLCobS/arcgis/rest/services/Johnson_GA_Parcels_gdb/FeatureServer/0) | `owner_name` | `situs_address` | `parcel_id` | 2026-10 | Civic Vanguard Inc |
| GA | Lee | [15,268](https://services7.arcgis.com/xWHrkwYCAX9v0Owj/arcgis/rest/services/Parcels_10_23_26/FeatureServer/9) | `LASTNAME` | `ADDRESS2` | `PARCEL_ID` | 2026-12 | not identified |
| IL | McLean | [71,490](https://services3.arcgis.com/ZntpsilxOye7y1YF/arcgis/rest/services/Parcels_12092026/FeatureServer/0) | `first_name` | `address1` | `PIN` | 2026-12 | McGIS - McLean County GIS Consortium |
| KS | Chase | [4,475](https://services7.arcgis.com/xXX4ENZCCWYAP7wG/arcgis/rest/services/Parcels_20260921/FeatureServer/0) | `OWNER1` | `PropertyAddress` | `PID` | 2026-10 | not identified |
| KS | Seward | [10,474](https://services6.arcgis.com/nRkmtZHjCBp13izw/arcgis/rest/services/Parcels_CityDec032024/FeatureServer/37) | `OwnerNm` | `Situs` | `PID` | 2026-12 | not identified |
| KY | Barren | [25,470](https://services9.arcgis.com/3EpidazL61WC8HDd/arcgis/rest/services/PARCELS/FeatureServer/0) | `NAME` | `ADDRESS1` | `PARCEL_ID` | 2026-12 | not identified |
| KY | Pulaski | [48,038](https://services9.arcgis.com/2rJXfGpU7WMGx1RV/arcgis/rest/services/Parcels_10_2025/FeatureServer/0) | `Owner1` | `StreetCond` | `PARCEL_ID` | 2026-06 | not identified |
| KY | Woodford | [12,579](https://services9.arcgis.com/eE18Y8QhAVKzp7mP/arcgis/rest/services/Parcels/FeatureServer/0) | `Name` | `Location` | `PARCEL` | 2026-12 | not identified |
| LA | Allen | [17,706](https://services2.arcgis.com/LJwIycC0yIuqCBxq/arcgis/rest/services/Allen_Parish___Adjudicated_Properties_WFL1/FeatureServer/1) | `OwnerName` | `address1` | `ParcelID` | 2023-03 | not identified |
| LA | Assumption | [14,275](https://services.arcgis.com/FqQ2BQIKVGpUWqAa/arcgis/rest/services/Assumption_Parish_Parcels_2019/FeatureServer/0) | `Taxpayer` | none | `MAP_PARCEL` | 2026-05 | not identified |
| LA | St. Martin | [44,228](https://services.arcgis.com/FqQ2BQIKVGpUWqAa/arcgis/rest/services/StMartin_Parcels_9399b/FeatureServer/0) | `Owner` | `OWN_ADDRES` | `PARCEL_NO` | 2026-05 | not identified |
| LA | St. Mary | [44,637](https://services9.arcgis.com/jGlVpYnGiHmSg9fR/arcgis/rest/services/SMP_Parcel_06032025/FeatureServer/100) | `OWNER_NAME` | `Full_SiteAddress` | `PIN` | 2026-11 | ViewPro GIS |
| MI | Benzie | [20,928](https://services5.arcgis.com/lcdRo4JSOTVu3FMR/arcgis/rest/services/Benzie_County_Parcels/FeatureServer/1) | `OWNERNAME1` | `PROPSTREET` | `` | 2026-09 | not identified |
| MI | Leelanau | [25,223](https://services.arcgis.com/F7SeTaZ2Nijdg6lG/arcgis/rest/services/Parcels/FeatureServer/0) | `OWNER_1` | none | `PARCEL` | 2026-12 | Leelanau County, Michigan |
| MI | Marquette | [46,071](https://services.arcgis.com/oOYhhFJlpjePln8M/arcgis/rest/services/Marquette_Landowner_Classification/FeatureServer/41) | `Owner_Merg` | `MAILING_CI` | `PARCEL_ID` | 2024-05 | not identified |
| MI | Presque Isle | [23,027](https://services8.arcgis.com/RUvpXNNUNSmVfBiQ/arcgis/rest/services/parcels/FeatureServer/0) | `OWNER_NAME` | `PROP_ADDRE` | `Parcel_ID` | 2026-12 | not identified |
| NM | Quay | [10,419](https://services6.arcgis.com/wGmVYwBpZBpXLfsK/arcgis/rest/services/PARCEL_MAINT_ExportFeatures10_view/FeatureServer/0) | `Owner_Name` | `Situs_Address` | `AccountNum` | 2026-12 | Quay County |
| OK | Hughes, Okfuskee, Seminole | [45,239](https://services5.arcgis.com/ep2pgCIk48QobVh6/arcgis/rest/services/Hughes_Okfuskee_Seminole_Parcel_Data_Updated/FeatureServer/0) | `OWNER` | `SITUS` | `PARCEL_ID` | 2026-04 | not identified |
| OK | Logan | [36,133](https://services7.arcgis.com/Bad3o1FeX1bReLhE/arcgis/rest/services/Parcel/FeatureServer/0) | `OWNERNAME` | none | `PARCELNUM` | 2026-07 | City of Guthrie, Oklahoma |
| OK | Woodward | [17,072](https://services9.arcgis.com/PZDYj8nlIDAHxNx4/arcgis/rest/services/New2026Parcel/FeatureServer/0) | `ownername` | `address2` | `parcelid` | 2026-04 | not identified |
| OR | Clatsop | [35,372](https://services.arcgis.com/uUvqNMGPm7axC2dD/arcgis/rest/services/Clatsop_County_Landowners/FeatureServer/0) | `OWNERLINE1` | none | `MapNumber` | 2025-11 | Oregon ArcGIS Online |
| OR | Tillamook | [31,320](https://services.arcgis.com/uUvqNMGPm7axC2dD/arcgis/rest/services/Tillamook_County_Landowners/FeatureServer/0) | `OWNERLINE1` | none | `MapNumber` | 2025-11 | Oregon ArcGIS Online |
| PA | Armstrong | [42,107](https://services5.arcgis.com/beeAx3XQCWXfcm0Q/arcgis/rest/services/Armstrong_County_Parcels/FeatureServer/2) | `OWNER` | `ADDRESS` | `PARCELNUM` | 2026-11 | LSSE |
| PA | Clarion | [26,059](https://services5.arcgis.com/beeAx3XQCWXfcm0Q/arcgis/rest/services/Clarion_County_Parcels/FeatureServer/1) | `FIRST_NAME` | `ADDRESS_CO` | `PARCEL_NUM` | 2026-11 | LSSE |
| SC | Chester | [22,851](https://services8.arcgis.com/h9JHFVWvWofKfQhH/arcgis/rest/services/Scenario_Basemap_Parcels/FeatureServer/0) | `Prev_Owner` | `Address_2` | `TAXMAP_NO` | 2026-07 | not identified |
| SD | Hughes | [12,886](https://services6.arcgis.com/15GJI8WbC3n3DIUU/arcgis/rest/services/Hughes_County_Parcels_2023/FeatureServer/13) | `OWNER_NAME` | none | `FID_PARCEL` | 2026-02 | ISG |
| SD | Lyman | [10,788](https://services6.arcgis.com/15GJI8WbC3n3DIUU/arcgis/rest/services/Lyman_County_Parcels/FeatureServer/14) | `TAX_OWNER_NAME_7` | `CAMA_MAILING_ADDRESS` | `` | 2026-02 | ISG |
| SD | Stanley | [10,801](https://services6.arcgis.com/15GJI8WbC3n3DIUU/arcgis/rest/services/Stanley_County_Parcels_2023/FeatureServer/15) | `CAMA_OWNER` | none | `PARCEL_ID` | 2026-02 | ISG |
| VA | Amelia | [10,637](https://services1.arcgis.com/KuWoGBd5phLjOeUB/arcgis/rest/services/Parcels/FeatureServer/0) | `NAME` | `ADDRESS3` | `ParcelID` | 2026-07 | County of Amelia, Virginia |
| VA | Alleghany, Covington | [24,919](https://services8.arcgis.com/5TZBxaOzD8VbV4wB/arcgis/rest/services/AHEDC_Parcel_Service_Public_view/FeatureServer/0) | `OWNER` | `Full_Address` | `CAMA_PARCEL_ID` | 2026-10 | Alleghany Highlands Economic Development Corporation |
| VA | Giles | [14,273](https://services7.arcgis.com/AgqS6cy9aldHnYa4/arcgis/rest/services/Parcels_Joiined/FeatureServer/0) | `Grantor` | `Address` | `Parcels_working_MAP` | 2026-10 | Giles County VA |
| VA | Northampton | [15,694](https://services1.arcgis.com/ue5fMdTkPeHLCobS/arcgis/rest/services/Northampton_Tax_Parcel_Edits/FeatureServer/1) | `Owner_Full_Name` | `Location` | `Total_Assessed_Parcel_Value` | 2026-09 | Civic Vanguard Inc |
| VA | Norton | [4,125](https://services5.arcgis.com/KA6aGLaYVADtRcLy/arcgis/rest/services/Parcels/FeatureServer/101) | `MapOwner` | none | `MAP_PIN` | 2026-12 | not identified |
| CA | Tuolumne | [48,447](https://services2.arcgis.com/AhxrK3F6WM8ECvDi/arcgis/rest/services/TuolumneCounty_Parcels/FeatureServer/0) | `OWNER_NAME_1` | `MAIL_ADDR_FULL` | `PARCEL_DMP_ID` | 2026-07 | California State Parks |

- A second-owner or first-name field was seen in 13 of the 37. Examples are [Carroll GA](https://services6.arcgis.com/KqlaqVP5Rs5GgFBB/arcgis/rest/services/Carroll_County_Parcels_New/FeatureServer/0) (`FIRSTNAME`) and [Pulaski KY](https://services9.arcgis.com/2rJXfGpU7WMGx1RV/arcgis/rest/services/Parcels_10_2025/FeatureServer/0) (`Owner2`, plus `SaleDate` and `Grantor`).
- The name column shown is the one the sampler scored highest. Confirm the current-owner field for Giles VA (`Grantor`) and Chester SC (`Prev_Owner`), and the parcel field for Northampton VA, before any load.
- Idaho county layers were found too, but [the project holds the statewide layer](/home/user/equity/config/counties/16065.yaml), so they add no county.

**Checked and rejected**

| Dataset | Why |
|---|---|
| [NYC historical permits](https://data.cityofnewyork.us/d/bty7-2jhb), 2,428,526 rows | The city says the held permit file now covers these years and "this historical dataset is now redundant" |
| [California water-right parties](https://data.ca.gov/dataset), about 138,700 rows | Names and county only, no street. The replacement file's [dictionary](https://publish.data.ca.gov/dataset/7ac51da7-9ef5-43bb-9865-ae8291b6244d/resource/e250ab4e-a50a-45af-ab24-c5f011b74fe9/download/participants_datadictionary.csv) lists mailing state only |
| [Sonoma fictitious names](https://data.sonomacounty.ca.gov/d/23z5-fg6m), 17,496 | Licence is Attribution-Noncommercial |
| [Missouri keg tags](https://data.mo.gov/d/7fmu-y7e8), 488,999 | Requester name, but only the seller's street |
| Kings CA, St. John the Baptist LA, Vermilion LA, Mecosta MI parcel layers | Field names or titles point to a paid vendor's parcel product (Regrid) or a project copy; not safe to reuse |
| Riley KS "parcels with data" | Posted by a software vendor; may be demonstration data |

### Inferences
- Permit owner fields give a dated name at an address, which helps test whether a debtor lived at or owned a parcel at the time of a judgment. Applicant fields often hold the contractor, so only owner fields should be used for matching.
- Older rolls (18 to 21) help find past owners and transfers after a debt date. They do not show who owns now.
- Layers posted by a regional commission, engineering firm or unidentified account can vanish or go stale. The county should be asked for its own service before loading.

### Gaps
- Most ArcGIS items state no licence. Silence is not permission, so each county's terms need reading.
- 1,216 CSV rows have no publisher name because the lookup was stopped.
- Columns named above were tested on about 200 rows from the middle of each layer, not on whole files.

## Where are personal property tax lists published with names?

### Takeaway
Very few are in catalogs. Nothing found lists boats or aircraft by owner. No usable bulk vehicle list by owner was found, and vehicle lists are the one type that runs into federal and state privacy law.

### Cited Findings

| State | What was found | Status |
|---|---|---|
| CO | Larimer's [owner file](https://storage.googleapis.com/lc-public/asr/assessor-public-owner.csv) has 5,641 mobile home accounts (91% persons) and 3,129 personal property accounts (13% persons), all with mailing address. It names the owner, not the item | OPENED, whole file counted |
| OR | Yamhill layers, row 15 above | OPENED |
| MD | Montgomery business personal property: [2024](https://data.montgomerycountymd.gov/d/emfw-zgur) 9,983, [2023](https://data.montgomerycountymd.gov/d/4jxt-88ni) 10,329, [2022](https://data.montgomerycountymd.gov/d/bd8k-sug7) 8,471. Business name and street; about one in five looks like a person | OPENED |
| ME | [Ellsworth FY27 book](https://www.ellsworthmaine.gov/wp-content/uploads/2026/07/FY27PPCommitmentBook.pdf), 70 pages, about 551 accounts with name, address, category and tax. No boats. Other towns post similar PDFs | OPENED |
| MA | [Williamstown FY26 book](https://williamstownma.gov/wp-content/uploads/2025/09/FY26-PP-Commitment-Book-by-Owner.pdf), 55 pages, about 190 accounts | OPENED |
| CT | [Hartford](https://www.hartfordct.gov/assessment) and [Manchester](https://www.manchesterct.gov/Government/Departments/Assessment/Personal-Property-Information-and-Forms) post 2025 personal property lists as PDFs; both files answered 403 | READ ABOUT |
| MT | The state report shows [owner name and owner address](https://revenuefiles.mt.gov/files/PAD/personal-property/Accessing-and-Understanding-the-Montana-Personal-Property-Data-Report.pdf), but each lookup needs an assessment code from a tax notice, so it is not a bulk list | guide OPENED |
| WA | King County's [file](https://data.kingcounty.gov/d/x48t-7chj) has account numbers and amounts, no name or address | OPENED, no |
| FL | The state's [tangible property roll](https://floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx) is already in the project | held |
| VA, MO, NC, SC, GA, KS, KY, WV, AR, AL, MS, LA, TX, RI, IN, NE, OK, AK | No new full list with owner, item and address turned up in the catalogs or seven web searches. Delinquent lists for some counties are already held | not found, not proof of absence |

**Privacy limits**

- Federal law (DPPA) lets a recipient of motor vehicle department data ["resell or redisclose the information only for a use permitted under subsection (b)"](https://www.law.cornell.edu/uscode/text/18/2721). Debt recovery appears in (b)(3), but only for correcting details the person gave the business. OPENED.
- Connecticut: ["No assessor or tax collector shall disclose any information contained in any list provided by the commissioner"](https://www.cga.ct.gov/current/pub/chap_246.htm) if it is protected under state or federal law (section 14-163(c)). That covers the motor vehicle list. OPENED.
- Virginia: tax officials ["shall not divulge any information"](https://law.lis.virginia.gov/vacode/title58.1/chapter0/section58.1-3/) gained in their duties, and the section names personal property. It exempts "matters required by law to be entered on any public assessment roll or book." OPENED.
- Kentucky's Attorney General held that the federal act did not bar a county valuation office from giving out the [make, model and assessed value](https://www.ag.ky.gov/Resources/orom/2011/11ORD008.doc) of vehicles. OPENED through a page reader.
- North Carolina counties have refused vehicle tax lists on federal privacy grounds, per a [state Justice Department page](https://ncdoj.gov/?p=8604) seen only in a search result. READ ABOUT.

### Inferences
- Mobile homes are the best part of personal property for this work: owners are mostly people, and the record gives a location.
- Any list with a vehicle make or plate beside a name should go to counsel before loading.

### Gaps
- No county assessor site was searched one by one in the named states.
- Connecticut, Maine and Massachusetts towns post many more PDF books than were opened.

## How many counties would this add, by record type?

### Takeaway
Forty counties gain a first parcel source with owner names. For other record types the sweep shows where a layer exists, which is an upper limit, not a count of usable sources.

### Cited Findings

From the [ArcGIS Online](https://www.arcgis.com/sharing/rest/search?f=json&q=parcels&num=1) layers sampled, not matched to held data, with 100 or more rows and a name field that holds people:

| Record type | Counties touched |
|---|---|
| Parcels with owner | 264, of which 40 have no stored parcels |
| Permits and applications | 138 |
| Code, lien or vacant property | 94 |
| Rentals | 68 |
| Septic | 52 |
| Delinquent tax or tax sale | 31 |
| Mobile home or personal property | 31 |
| Exemptions and farm | 26 |
| Licences | 21 |
| Foreclosure | 15 |
| Any of these or others | 519 |

### Inferences
- These counts are rough. Each layer was placed by the county centre nearest its map centre, so edge cases land one county off. Some are parcel layers sitting inside a map named for something else.

### Gaps
- With 34% of services read, the true totals are higher. Counties with no stored parcels were read first.

## Are there court, lien, foreclosure or eviction files with names that are not held?

### Takeaway
No new official court-judgment file turned up. One foreclosure list with defendant names is useful as a lead, but it is a private copy.

### Cited Findings

| Dataset | Rows | Finding |
|---|---|---|
| [Cook County IL foreclosure list titled "SWOP", 1997 to mid-2026](https://services7.arcgis.com/8kZv9DESIQ1hYuyJ/arcgis/rest/services/SWOP_Foreclosures_1997_to_2026Q2/FeatureServer/0) | 18,190 | `DEFENDANT_1_NM` 100% / 82% persons, second defendant 84%. Posted from an unofficial account with no licence. OPENED |
| [Ohio Court of Claims case index](https://data.ohiocourtofclaims.gov/d/m2gq-jbvx) | 253,692 | Party names, no address, and birth and death date columns. Not recommended. OPENED |
| [Maryland eviction cases](https://opendata.maryland.gov/d/mvqb-b4hf) | 835,075 | Case number, county and ZIP, no tenant or landlord name. OPENED |
| [Charlotte liens](https://data.charlottenc.gov/maps/107e93008cbc4430ad2a3afafa839a24_0) | not counted | Charlotte liens are already held. The catalog entry now shows a non-commercial licence (CC BY-NC-SA), which is worth checking against the held source. READ ABOUT |

### Inferences
- Judgments seldom reach open-data catalogs. Court and recorder sites remain the route for them.

### Gaps
- Search words such as "lis pendens", "trustee sale" and "notice of default" returned nothing even after retries. The search service had also returned false zeros earlier in the run, so these are weak negatives.

## Access notes

- Thirteen hosts bar Claude or Anthropic crawlers by name in robots.txt, and so does one town site, [Durham, Maine](https://durhammaine.gov/robots.txt). The first check looked only at the general rule, so field lists from twelve of them, six map layers, one Dumfries VA dataset and the Durham PDF had been read before this was noticed. The PDF was deleted.
- Five Socrata portals (Ramsey County MN, San Diego County internal, Kansas City integration, Illinois EDP, Richmond CA) disallow the data path that was sampled. Their robots.txt files were read only after sampling.
- All of these hosts are left out of the findings and the CSV, and should not be loaded without permission.
- One request went to the OpenDataSoft API before its robots.txt was read. It was not used again.
