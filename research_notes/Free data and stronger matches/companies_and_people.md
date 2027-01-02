# Companies and the people behind them: free and under-$50 bulk sources by state

Checked 2027-01-01 to 2027-01-02. Marks used in every table:
- `OPENED`: the file, API, page or field list named was read directly during this check. Counts come from the live source.
- `READ ABOUT`: another page or a search result says so; not read directly.
- `SURVEY`: taken from the project's own survey of 2026-11-21/25 (`docs/sources/business-registry-sources.md`); not re-opened now.

Already held and left out: registries of CO, CT, DC, IA, NY, OR, PA, RI; TX franchise and sales tax; FL tangible roll; CA alcohol licences and Los Angeles County business names; Cook County IL, Philadelphia, Miami-Dade, New Orleans, Baton Rouge, Las Vegas and Columbia SC business licences.

"Buying states" are FL, OH, LA, NY, NJ, IN, MI, GA, AL, TX, CA, NC, SC, PA and WV.

## RANKING: which sources should be loaded first?

### Takeaway
Load Louisiana's weekly filing newsletters first. They are free, go back to January 2015, and name agents, members, managers and officers with street addresses; the earlier survey listed Louisiana as paid only. Next come two public-domain tax files (Texas farm exemptions, Pennsylvania sales-tax licences) and two county business-name files that print the owner (Clark County NV, Sacramento County CA).

### Cited Findings

| # | Source | Rows | Fields that help a match | Newest record | Terms | Effort | Mark |
|---|---|---|---|---|---|---|---|
| 1 | LA Secretary of State weekly filings: [index page](https://coraweb.sos.la.gov/Documents/Newsletters.aspx), files such as [NewCorp_20261229.txt](https://corafiles.sos.la.gov/NewCorpNewsletters/NewCorp_20261229.txt) | About 620 weekly files, 2015 to 2026. Three files opened: 564 (January 2015), 2,119 (June 2021) and 777 (December 2026) new entities. Whole set about 760,000 entities (estimate, see Inferences) | charter number, filing date, company name and address, then `Agent:`, `Member/Manager:` and `Officer:` lines, each with a name and street address | 2026-12-29 | No fee, login or terms on the page | small text adapter | OPENED |
| 2 | [TX farm and timber exemption registrations](https://data.texas.gov/d/4uks-rvt8) | 425,462; 424,052 active; 412,855 distinct names | `taxpayer_name`, mailing street, city and ZIP, and a separate farm or land address | issued 2026-12-30 | Public Domain | config only | OPENED |
| 3 | [PA sales, use and hotel tax licences](https://data.pa.gov/d/ugeq-ckxd) | 339,399; 292,947 distinct legal names | `legal_name`, `trade_name`, `street_address`, city, ZIP, county | 2026-12-29, monthly | Public Domain | config only | OPENED |
| 4 | [Clark County NV fictitious firm names](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/ffn-data-file) (Las Vegas), CSV files 2017 to November 2026 | 181,819 | `Assumed Name`, `Owner Name`, full mailing address (filled on every row), phone on 140,279, e-mail on 80,255, `Business Type`, file and expiry dates | files to November 2026, monthly | Page asks for "a reference back to this page" | small adapter (one CSV shape, many files) | OPENED, all files |
| 5 | [Sacramento County CA fictitious business names](https://services1.arcgis.com/5NARefyPVtAeuJPU/arcgis/rest/services/Fictitious_Business_Names/FeatureServer/0) | 59,403; owner named on 25,477 (individuals, couples, partnerships); 1,715 married couples with both names | `BusinessName`, `BusinessOwner`, `OwnershipType`, business street, city, ZIP, `BusinessPhone`, filed and expiry dates | filed 2026-12-30 | CC0 | config only | OPENED |
| 6 | NY food service operators: [last inspection](https://health.data.ny.gov/d/cnih-y5dw), [all inspections](https://health.data.ny.gov/d/2hcc-shji), [closed places](https://health.data.ny.gov/d/aaxz-j6pj) | 21,637; 1,420,405; the closed file has 1,098,584 rows with an operator. Distinct places with a named operator: 26,962 and 58,663 (may overlap) | operator first and last name, `permitted_corp_name`, `permitted_d_b_a`, facility street, city, ZIP, county | 2026-12-24 | No licence tag; state portal terms not read | config only | OPENED |
| 7 | OH list of every active vendor's licence: [state report](https://analytics.das.ohio.gov/#/site/TAXPUB/views/OhioActiveCountyVendorLicenseAccounts/ActiveSalesTaxAccounts) | Not known | licence number, name, business address, all 88 counties ([state instructions](https://dam.assets.ohio.gov/image/upload/tax.ohio.gov/sales_and_use/activevendorsinstructions.pdf)) | "updated almost daily" | Publication is required by [ORC 5739.18](https://codes.ohio.gov/ohio-revised-code/section-5739.18) | new adapter (Tableau crosstab) | Page, guide and law OPENED; **rows not opened** |
| 8 | [MI liquor licence master list](https://www.michigan.gov/lara/bureau-list/lcc/licensing-list) (Excel, 3.7 MB) | 36,055 | `LARA Business ID`, `Account Name`, `DBA`, `Address`, `Phone` (31,227), county, status | file dated 2026-12-22 | None on the page | small adapter (Excel) | OPENED |
| 9 | [DC basic business licences](https://maps2.dcgis.dc.gov/dcgis/rest/services/FEEDS/DCRA/FeatureServer/0) | 283,494; 78,572 active | owner last name on 131,222, agent last name on 113,928, `BILLINGADDRESS` on 270,828, parcel id `SSL` on 170,188 | refreshed daily | Layer credits the licensing department and states no limit | config only | OPENED |
| 10 | [CT liquor permits with backers](https://data.ct.gov/d/gwv2-eswx) | 312,852; 81,865 active; 269,718 distinct backers | `backer` with its own street, city and ZIP; permittee first and last name; permit address | updated 2027-01-01 | No licence tag | config only | OPENED |
| 11 | [AK business licences](https://maps.commerce.alaska.gov/server/rest/services/Economics_Related/Business_Licenses/MapServer/2) | 85,918 | `Owners`, business name, physical and mailing address, dates | issued 2026-11-30 | "not intended for definitive public use" | config only | OPENED |
| 12 | [TX veteran-owned businesses](https://data.texas.gov/d/2vfr-72e4), from the Secretary of State | 27,195; a named agent on 21,860 | `filing_number`, entity address, agent first, middle and last name, agent street address | created to 2025-12-31 | No licence tag | config only | OPENED |

### Inferences
- **Louisiana estimate.** Twelve weekly files from 2015, 2018, 2021 and 2024 averaged about 398 KB. The two files measured hold 777 entities in 254 KB and 2,119 in 680 KB. About 620 files then give roughly 250 MB and 760,000 entities. Real counts will differ.
- **Louisiana limits.** The files show people as of the filing date. Later officer changes and companies formed before 2015 are missing. The index must be read for file names: one 2021 file is not dated on a Tuesday.
- **Farm exemptions are mostly people.** 381,868 of the 425,462 Texas names have no common business word. In Pennsylvania the same rough test gives 113,385 of 339,399. Some company names without a suffix are in both counts.
- **What each links.** Louisiana: person to company to address. Texas farms: person to mailing address to land. Pennsylvania and Ohio: sole owner's legal name to shop address. Clark and Sacramento: person to trade name to address.
- **Order.** Sources 2, 3, 5, 6, 9, 10, 11 and 12 look like config-only loads, so they could go in together while the Louisiana adapter is written.

### Gaps
- Sacramento gives the business address, not the owner's home address. Corporations and LLCs in that file have no owner name.
- Ohio's data links (`.csv`) answered HTTP 500 to every form tried. Someone has to test the page's Crosstab download in a browser.
- Louisiana's disclaimer page was not read, because robots.txt on `www.sos.la.gov` disallows all paths.

## STATES: what is the best free or nearly free route in each state, and what changed?

### Takeaway
Only Louisiana moved from "no" to "yes" for a registry that names people. Ohio has a free statewide business list by law, but not the registry. Ten buying states are still without a free company-and-people registry: FL, OH, NJ, IN, MI, GA, AL, NC, SC and WV, plus Texas and California for the Secretary of State files.

### Cited Findings
Rows marked "buy" are buying states.

| State | Best free or under-$50 route now | Names people? | Change since 2026-11 | Mark | Load |
|---|---|---|---|---|---|
| AL (buy) | No registry file on the [state site](https://www.sos.alabama.gov/business-entities). Side door: [Montgomery business licences](https://gis.montgomeryal.gov/server/rest/services/HostedDatasets/Business_License/FeatureServer/0), 129,986 rows over several years, company, DBA, mailing and physical address | No owner field | None | OPENED | later |
| AK | [Licence map layer](https://maps.commerce.alaska.gov/server/rest/services/Economics_Related/Business_Licenses/MapServer/2), a subset that leaves out about 12% of active licences | Yes, `Owners` | New side door; the main site still shows a CAPTCHA (SURVEY) | OPENED | 11 |
| AR | [State bulk download](https://portal.arkansas.gov/service/ar-corp-bulk-data-download/), account needed; list builder $0.10 a record (SURVEY) | Not known | None seen | Page OPENED | no |
| AZ | None found; records requests only | No | Not re-checked | SURVEY | no |
| CA (buy) | Registry sold in bulk and behind a bot wall. Side doors: Sacramento (rank 5), [San Bernardino list](https://arc.sbcounty.gov/fbnsubscriptions) | County files: Sacramento yes, San Bernardino no | Sacramento is new | OPENED | 5 |
| CO | Registry and UCC held. Add: [farm-product lien list](https://data.colorado.gov/d/ej2c-jkvh), 53,784 rows, 9,050 distinct debtor names, debtor address | Yes | New | OPENED | small |
| CT | Registry and UCC held. Add: liquor backers (rank 10); [filing history](https://data.ct.gov/d/ah3s-bes7), 10,162,993 rows, now with `organizer_name` on 51,088 certificates of organization | Yes | Survey said the history had no names; it now has organizer columns | OPENED | 10 |
| DE | No entity file. [Trade names](https://data.delaware.gov/d/i7m4-42sn), 7,831 rows with owner first and last name, street and phone; [well permits](https://data.delaware.gov/d/2655-qn8j), 188,284 rows with owner, address and parcel id | Yes | New | OPENED | small |
| DC | Registry and beneficial owners held. Add licences (rank 9) | Yes | New | OPENED | 9 |
| FL (buy) | Quarterly files name up to six officers, but sit behind a published SFTP login; owner said "not now" on 2026-12-15 | Yes | None | SURVEY | owner decides |
| GA (buy) | [$1,000 once, or $100 plus $500 a month](https://georgia.gov/bulk-corporations-data). Registry search shows a bot check. Only small city lists are free | Small lists only | Price confirmed | OPENED | no |
| HI | Old registry copy, stale since about 2016 | Agent only | Not re-checked | SURVEY | no |
| ID | Paid files | Not known | Not re-checked; old UCC price page is now 404 | SURVEY | no |
| IL | Contract only. Cook County names held. [Macoupin County names](https://data.macoupincountyil.gov/d/38mn-ebhr) stale since 2018 | Owner | None | SURVEY; Macoupin OPENED | no |
| IN (buy) | $8,000 once plus monthly fee. Site is personal use only | Not known | None | READ ABOUT | no |
| IA | Held | Agent | n/a | SURVEY | held |
| KS | $150 request; agent only | No officers | Not re-checked | SURVEY | no |
| KY | [$2,000 a month for commercial users; UCC $1,500](https://www.sos.ky.gov/bus/Pages/Bulk-Data-Service.aspx) | Yes | None | OPENED | no |
| LA (buy) | **Weekly newsletters, free, 2015 on** (rank 1) | **Yes: agents, members, managers, officers** | **Survey said paid only** | OPENED | **1** |
| ME | [$600 a month full, $300 weekly updates](https://www.maine.gov/sos/corporations-commissions/bulk-data) | Not known | None | OPENED | no |
| MD | Paid through a contractor (SURVEY). Side doors: [Montgomery County food inspections](https://data.montgomerycountymd.gov/d/dkrp-gr48), 4.2 million rows but only 13,206 places, with owner; Prince George's food inspections `umjn-t2iz`, 45,093 rows, with owner | Side doors yes | New side doors | OPENED | small |
| MA | None found statewide. Cambridge publishes small licence sets with owner names | Cambridge yes | New, small | SURVEY; Cambridge OPENED | small |
| MI (buy) | New [registry portal](https://mibusinessregistry.lara.state.mi.us/robots.txt) since June 2025, no bulk product found. Side door: liquor list (rank 8) | Licence holder name only | Liquor list is new | OPENED | 8 |
| MN | [Free only for non-commercial users](https://www.sos.mn.gov/business-liens/business-liens-data/business-data-available/); paid active list $30 (SURVEY), account needed | Active list: not confirmed | None | Page OPENED | no |
| MS | [Report tool](https://corp.sos.ms.gov/corpreporting/Corp/BusinessSearch3) | Not known | **Worse:** was partly free, now 403 with a bot check | OPENED (blocked) | no |
| MO | None statewide. St. Louis City: [2024 licences](https://services6.arcgis.com/HZXbCkpCSqbGd0vK/arcgis/rest/services/Business_License_2024/FeatureServer/0), 13,283 rows with owner or head-office name, contact, mailing address | St. Louis yes | New side door | OPENED | small |
| MT | Paid | Not known | Not re-checked | SURVEY | no |
| NE | $15 per 1,000 records by subscription; new system was due end of 2026 | Not known | Not re-checked | SURVEY | no |
| NV | State site has a bot wall (SURVEY). **Clark County names** (rank 4) | **Yes, with mailing address** | New | OPENED | **4** |
| NH | None found; open-data site answered 403 | No | None | SURVEY | no |
| NJ (buy) | [$0.0185 a record on request](https://www.nj.gov/treasury/revenue/fees.shtml): name, status, agent and office, addresses. That is $18.50 per 1,000 | Agent only, no officers or members | Exact price found | OPENED | owner decides |
| NM | Records requests only. Liquor layer stale since 2019 | No | Not re-checked | SURVEY | no |
| NY (buy) | Registry held. Add food operators (rank 6); [farm and food inspections](https://data.ny.gov/d/d6dy-3h7r), 170,920 rows, 21,727 distinct owner names with street | Yes | New | OPENED | 6 |
| NC (buy) | Two paid contracts with login, $750 plus $2,000 a year (SURVEY). Assumed names: [one-at-a-time state search](https://www.sosnc.gov/abn/search) | No | None | READ ABOUT | no |
| ND | [$40 per list, or $40 a month for new records](https://www.sos.nd.gov/services/data-list-requests). The [trade-name owner sample](https://www.sos.nd.gov/sites/default/files/documents/services/sample-business-owners.xlsx) has first, middle and last name and mailing address | Yes, for trade names and fictitious partnerships only | Payment system retired 2026-11-17; manual orders until about spring 2027 | OPENED | optional |
| OH (buy) | Registry site still answers 403 "Website Maintenance". Side door: statewide vendor list (rank 7); [Hamilton County vendor files](https://hcauditor.org/vendors.asp) 2002 to 2024 | Sole owners' names | Vendor list is new | OPENED except rows of the state list | 7 |
| OK | Paid, about $500 | Not known | Not re-checked | SURVEY | no |
| OR | Held, with UCC | Agents, representatives | n/a | SURVEY | held |
| PA (buy) | Registry held. Add sales-tax licences (rank 3) and [tobacco licences](https://data.pa.gov/d/ut72-sft8), 17,366 rows, daily, Public Domain | Sole owners' legal names | New | OPENED | 3 |
| RI | Held (weekly new filings) | Yes | n/a | SURVEY | held |
| SC (buy) | $12,000 a year (SURVEY). Side door: Hilton Head [short-term rental licences](https://services1.arcgis.com/t1pOARESVtLutuqb/arcgis/rest/services/Short_Term_Rental_Portal_Data/FeatureServer/1), 6,726 rows with owner and parcel | Hilton Head yes | None statewide | OPENED (Hilton Head) | small |
| SD | $750 a month | Not known | Not re-checked | SURVEY | no |
| TN | [Paid database download](https://sos.tn.gov/businesses/services/purchase-database-downloads), no price shown | Not known | None | Page OPENED | no |
| TX (buy) | Registry $1,350 (SURVEY). Free: farm exemptions (rank 2), veteran-owned list (rank 12). [Comptroller API](https://api-doc.comptroller.texas.gov/) returns officers for one taxpayer number at a time and needs a key | Yes | API is a new option | OPENED (documentation) | 2, 12; key needs the owner |
| UT | Paid list builder | Not known | Not re-checked | SURVEY | no |
| VT | Bulk list needs a login | Not known | Not re-checked | SURVEY | no |
| VA | robots.txt bars all access; some city licences held | n/a | None | SURVEY | no |
| WA | No registry file. [Bellingham licences](https://services1.arcgis.com/EYzEZbDhXZjURPbP/arcgis/rest/services/Business_Licenses_(All)/FeatureServer/3), 82,874 rows, legal entity name, DBA, mailing and physical address | Sole owners may appear as the legal name | New side door | OPENED | small |
| WV (buy) | [Custom list: $25 plus $0.05 a record](https://apps.wv.gov/SOS/BusinessEntity/), includes officers, principals, partners and agents. So 500 records cost $50. [Full file $12,000, updates $1,750 a month](https://sos.wv.gov/sites/default/files/2026-04/BED_RequestForm.pdf) | Yes | Full price now known | OPENED | owner decides |
| WI | [New companies each month, $5 a month](https://dfi.wi.gov/Pages/BusinessServices/BusinessEntities/CorpDataServices.aspx), text and Excel by e-mail: legal name, agent or office address, type, date, status | No owners, members or officers | Price is new to the project | OPENED | optional |
| WY | Signed agreement, $850 for one month | Yes | Not re-checked | SURVEY | no |

### Inferences
- **Buying states with no free way to get a company registry that names people:** AL, GA, IN, MI, NC, NJ, SC and WV. Florida's file is free but needs the published login. Ohio's monthly reports exist but the site blocks scripted access. Texas and California sell theirs.
- Cheapest paid slices in those states: WV by county or filing date at $0.05 a record with officers, and NJ at $0.0185 a record without them.

### Gaps
- States marked "not re-checked" rest on the 2026-11 survey, which itself relied mostly on search results.
- Indiana's bulk page is a script page with no readable text. The price comes from a search result.
- Alabama, Georgia, North Carolina and South Carolina alcohol licence lists: one search found lookups only. Each agency's site was not opened.

## COUNTY NAMES: which counties publish assumed-name or DBA files?

### Takeaway
Two useful free files exist outside what is held: Clark County NV and Sacramento County CA. No county in Texas, Michigan, New York, North Carolina, South Carolina, Indiana or Georgia was found publishing one.

### Cited Findings

| County | Rows | Owner? | Newest | Terms | Mark |
|---|---|---|---|---|---|
| [Clark NV](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/ffn-data-file) | 181,819 (2017 to November 2026). By type where given: 34,411 LLC, 16,131 sole owner, 10,213 corporation; 108,772 blank | Yes, with mailing address | November 2026 | Asks for a link back | OPENED |
| [Sacramento CA](https://services1.arcgis.com/5NARefyPVtAeuJPU/arcgis/rest/services/Fictitious_Business_Names/FeatureServer/0) | 59,403: 21,970 individuals, 17,111 corporations, 16,295 LLCs, 1,726 married couples | Yes, 25,477 | 2026-12-30 | CC0 | OPENED |
| [Sonoma CA](https://data.sonomacounty.ca.gov/d/23z5-fg6m) | 17,496 | Yes, with mailing address | 2026-12-28 | **Non-commercial, no derivatives (CC BY-NC-ND 3.0). Not usable without permission** | OPENED |
| [San Bernardino CA](https://arc.sbcounty.gov/wp-content/uploads/sites/70/FBN-Web-Listing.xlsx) | 39,730 since 2024-01-01 | No | 2027-01-01 | None seen | OPENED |
| [San Luis Obispo CA](https://www.slocounty.ca.gov/departments/clerk-recorder/all-services/fictitious-business-names/fictitious-business-name-data-file) | Not stated | Not known | n/a | Application and payment | READ ABOUT |
| Erie NY | Not stated | Not known | n/a | In person only | READ ABOUT |

- El Dorado County says a 2024 California law (AB 878) [removes the owner's home address requirement](https://www.eldoradocounty.ca.gov/County-Government/County-Departments/Recorder-Clerk/Fictitious-Business-Name-Statements). READ ABOUT.
- Nevada requires a filing by [every person trading under another name](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/fictitious-firm-name), in each county of business. OPENED.

### Inferences
- Sacramento gives spouse pairs directly: 1,715 of its 1,718 filled married-couple rows print two names split by a comma (counted on the live layer).
- California owner addresses in county files will thin out after 2024 because of AB 878.

### Gaps
- Searched with no data file found: Riverside, Fresno, San Diego, Orange, Ventura, Kern and Contra Costa CA; Texas counties (two searches, name lookups only); Indiana (names sit with 92 county recorders).
- Washoe County NV and Florida's statewide fictitious-name file (behind the same login as the registry) were not opened.

## UCC: does any other state give filings free or under $50 a month?

### Takeaway
No. Colorado, Connecticut and Oregon are still the only free states found, and all three are held.

### Cited Findings

| State | Price | Mark |
|---|---|---|
| CO addition | Free, Public Domain: [farm-product liens](https://data.colorado.gov/d/ej2c-jkvh), 53,784 rows, `debtorname`, `debtoraddress`, `additionaldebtors`, `securedparty` | OPENED |
| WI | [$250 per weekly file; $500 monthly refresh](https://dfi.wi.gov/Pages/BusinessServices/UCC/RequestUCCDataSales.aspx); account needed | OPENED |
| KY | [$1,500 a month](https://www.sos.ky.gov/bus/Pages/Bulk-Data-Service.aspx) | OPENED |
| ME | [$300 weekly updates; $600 a month with corporate data](https://www.maine.gov/sos/corporations-commissions/bulk-data) | OPENED |
| NJ | [Sold per debtor record](https://www.nj.gov/treasury/revenue/fees.shtml): debtor, secured party, date, type. No debtor address listed. The price was not clear on the page | OPENED |
| MN | [Sold, with tax liens](https://www.sos.mn.gov/business-liens/business-liens-data/ucc-data-available-for-purchase/); price not read | OPENED |
| LA | A Direct Access subscription at $400 a year, with an account; unclear if it allows bulk download ([form](https://www.sos.la.gov/BusinessServices/PublishedDocuments/directaccessapp.pdf)) | READ ABOUT |
| TX, MS, IL, ID, CT image feed | $1,350 master; $1,000 a month; $200 a week; $125 a file; $5,000 a year | READ ABOUT |

### Inferences
- Louisiana's subscription works out at about $33 a month, the only paid option found under the $50 line in a buying state. It needs an account, so it is the owner's decision.

### Gaps
- Colorado's `debtorid` is a ten-digit number whose origin was not confirmed. Drop that column unless it is shown not to come from a tax or Social Security number.
- Florida, Ohio, Georgia, Michigan, Indiana, Alabama, North Carolina and South Carolina: no free bulk UCC file was found, and prices were not confirmed.

## LICENCES AND TAX PERMITS: which local files name the owner?

### Takeaway
State tax and health files are far larger than city licence files. Most city files are under 20,000 rows, and several have no owner column.

### Cited Findings
All OPENED by field list and count.

| Source | Rows | Owner field | Address | Newest |
|---|---|---|---|---|
| [San Diego County food permits](https://internal-sandiegocounty.data.socrata.com/d/r2v4-ba3x) | 61,567; 17,105 active | `permit_owner_full_name` | yes, with phone and e-mail | current |
| Hamilton County OH [vendor licences](https://hcauditor.org/vendors.asp), yearly CSV or Excel 2002 to 2024 | 1,327 (2010); 1,648 (2018) | owner name; newer files use primary or legal name | business address | 2024; the 2025 links give 404 |
| [Bellingham WA](https://services1.arcgis.com/EYzEZbDhXZjURPbP/arcgis/rest/services/Business_Licenses_(All)/FeatureServer/3) | 82,874 | `LegalEntityName` | mailing and physical | edited 2026-12-27 |
| [Tacoma WA rental licences](https://services3.arcgis.com/SCwJH1pD8WSn5T5y/arcgis/rest/services/Business_Licenses_Rental_Activity/FeatureServer/0) | 8,835 | `Property_Owner_Name_1` and `_2` | mailing | 2026-05 |
| [Henderson NV](https://maps.cityofhenderson.com/arcgis/rest/services/public/OpenDataGovernment/MapServer/0) | 17,673 | `OWNER` | business address, phone | not shown |
| [St. Louis City MO 2024](https://services6.arcgis.com/HZXbCkpCSqbGd0vK/arcgis/rest/services/Business_License_2024/FeatureServer/0) | 13,283 | `Owner_Business_HQ_Name`, `Contact_Name` | mailing | 2025-05 |
| [St. Louis City excise agents](https://www.stlouis-mo.gov/data/upload/data-files/excise-data/excise-agents.csv) and [licences](https://www.stlouis-mo.gov/data/upload/data-files/excise-data/excise-permits-licenses.csv) | 3,472 and 2,522 lines | person `NAME` and `ROLE_DESC`, joined by case number | premises only | 2027-01-01 |
| [Smyrna GA short-term rental layer](https://services2.arcgis.com/hE9igMm8RoNeQRbh/arcgis/rest/services/Short_Term_Rental/FeatureServer/0) | 18,103 | `owner_name_1`, `owner_name_2` | owner address, parcel | 2024-08 |
| [South Fulton GA 2025](https://services3.arcgis.com/y2BJK2GUfoTwH7py/arcgis/rest/services/Business_License_Report_2025_Geocoded/FeatureServer/0) | 1,934 | `Owner_Name` | mailing | 2026-02 |
| [Stonecrest GA](https://services8.arcgis.com/2Oj4p0oK7rnTYNHA/arcgis/rest/services/Active_BusinessLicenses/FeatureServer/0) | 922 | owner signatory name | yes | 2026-04 |
| [Athens-Clarke GA new businesses](https://www.accgov.com/138), monthly PDFs | about 1,500 in 2025 | principal contact or agent | premises and mailing | November 2026 |
| [Fort Pierce FL](https://services1.arcgis.com/oDRzuf2MGmdEHAbQ/arcgis/rest/services/BusinessTaxReceipts/FeatureServer/0) | 5,922 | `OwnerName`, `BusinessOfficerName`, title, phone | yes, with parcel | 2025-08 |
| [Baltimore liquor licences](https://services1.arcgis.com/UWYHeuuJISiGmgXx/arcgis/rest/services/LIquor_Licenses/FeatureServer/0) | 45,071 (yearly renewals repeat) | licensee first and last name | premises street, ZIP | 2026-11 |
| [Pima County AZ liquor](https://gis.tucsonaz.gov/public/rest/services/PublicMaps/PermitsCode/MapServer/16) | 1,877 | `OWNERNAME`, licensee first and last name | premises | 2024-10 |

Opened and not worth loading for people:
- [City of Miami tax receipts](https://gis.miami.gov/gis/rest/services/SmartCities/BTR_Issued2018/MapServer/0), 42,707 rows to 2026-08-31: business name and parcel number, no owner.
- Atlanta 2026 licences (13,391 rows), Tacoma general licences (22,262) and Detroit current licences (1,371): no owner.
- New Orleans active licences `iqay-p646`: now only 101 rows.

### Inferences
- For buying states, the small Georgia files and Fort Pierce add a few thousand owners each. They are worth loading only after the ranked list.

### Gaps
- Seen but blocked or failing: Franklin County OH (403), Albany GA (403), Douglasville GA (no connection), Georgia, Savannah and Kentucky open-data sites (502).
- Geauga County OH posts monthly vendor PDFs; the files were not opened.
- Searches for Tennessee county licence lists, and for sales-tax permit lists in OK, IA, MO, KS, AR and TN, found nothing.
- Catalogue searches covered Socrata by column name, ArcGIS Online, and about a dozen CKAN city and state portals. Sites outside those three were only reached by web search.

## TERMS: what does the law or licence allow?

### Takeaway
Nothing read on the top five bars commercial use. Sonoma County is the one good file ruled out by its licence. Indiana's registry is ruled out by its site terms.

### Cited Findings

| Source | What the terms say | Mark |
|---|---|---|
| TX farm list, PA tax licences, DE wells, CO farm liens | Portal tags them Public Domain (linked in the tables above) | OPENED |
| Sacramento names | CC0 on the item page | OPENED |
| Louisiana newsletters | No terms on the page. robots.txt on `coraweb` disallows search, detail and query-string pages, not [this page](https://coraweb.sos.la.gov/Documents/Newsletters.aspx). The file host has no robots.txt | OPENED |
| Clark County NV | Asks users to [refer back to the page](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/ffn-data-file) "if utilizing these statistics" | OPENED |
| Ohio vendor list | The tax commissioner [must publish it online](https://codes.ohio.gov/ohio-revised-code/section-5739.18): name, account number, business address, status | OPENED |
| Sonoma names | [CC BY-NC-ND 3.0](https://data.sonomacounty.ca.gov/d/23z5-fg6m): no commercial use | OPENED |
| Michigan registry portal | [robots.txt](https://mibusinessregistry.lara.state.mi.us/robots.txt) allows general clients, blocks named AI crawlers, sets `ai-train=no` | OPENED |
| Kentucky, Minnesota | Free only for non-commercial users (linked in the state table) | OPENED |
| WV | Resale needs a contract ([request form](https://sos.wv.gov/sites/default/files/2026-04/BED_RequestForm.pdf)) | OPENED |
| SC, WA, KS, ID, AZ | Each has a law limiting some commercial uses of lists from public records. Quotes and links are in `state_registers.md`, read by that researcher | not read here |

### Inferences
- The Washington and South Carolina city files need that state-law check before loading.
- No birth dates or Social Security numbers were seen in any field list opened. Colorado's `debtorid` is the one column of unknown origin.
- Clark County and San Diego County files carry e-mail and phone. The project can leave those columns out.

### Gaps
- No licence tag: NY food files, CT liquor, TX veteran list, DC layer, MI liquor list, and most city layers. Portal-wide terms were not read for these.
- New York's rule on lists for commercial use was not read. It should be checked before the food files are loaded.
