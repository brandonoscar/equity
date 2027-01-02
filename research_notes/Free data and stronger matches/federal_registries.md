# US federal and national registries that tie names to street addresses

Checked 2027-01-01 by plain HTTP with a generic client name. **OPENED** = I read the file, API or its data dictionary myself today. **READ ABOUT** = another page says so. **BLOCKED** = the site refused a plain client; I stopped there. "Est." = file size divided by the average row length in a sample. "Filled" shares come from the first rows of a file, which are not a random sample. No real names or addresses appear here.

## Which national registries hold names with street addresses and are free in bulk today?

### Takeaway
Four large name-and-address files are open now and not held: IRS e-Postcard (about 1.59M nonprofits with a principal officer), FAA airmen (about 944,000 people), FAA aircraft (about 320,000 current and 384,000 cancelled registrations, with co-owners) and USDA farm payments (about 4M payment rows for 2025). A fifth, the FCC licence set (1.7M amateur, 647,000 GMRS, 404,000 ship), is public, but its host still refuses Python's default client, so the owner has to rule on it first.

### Cited Findings

**Ranked list: worth loading, best first**

| # | Source | Rows and date | Fields that match | Format, refresh, cost | Terms or law | Effort | Status |
|---|---|---|---|---|---|---|---|
| 1 | [IRS Form 990-N e-Postcard](https://apps.irs.gov/pub/epostcard/data-download-epostcard.zip) | Est. 1.59M rows; zip 94 MB (288 MB text); file dated 2026-12-24 | EIN, tax year, organization name, principal officer name, officer street, organization mailing street, up to 3 other names | One pipe-delimited text file with 26 fields and no header row; free. The [IRS page](https://www.irs.gov/charities-non-profits/tax-exempt-organization-search-bulk-data-downloads) calls it "the most recent e-Postcard filings on record" | No use limit found on the IRS page | Small adapter | OPENED |
| 2 | [FAA airmen](https://www.faa.gov/licenses_certificates/airmen_certification/releasable_airmen_download) | Est. 566,000 pilots and 378,000 non-pilots (mechanics and others); zip 57 MB; 2026-12-01, next 2027-01-04 | UNIQUE ID, FIRST NAME, LAST NAME, STREET 1, STREET 2, CITY, STATE, ZIP CODE, certificate types | CSV in a zip; monthly; free | [49 USC 44703(c)](https://www.law.cornell.edu/uscode/text/49/44703): name, address and ratings "shall be made available to the public"; airmen who opted out are left out | Small adapter | OPENED |
| 3 | [FAA aircraft registry](https://registry.faa.gov/database/ReleasableAircraft.zip) | Est. 320,000 registered, 384,000 deregistered, 12,500 dealers, 25,600 recent document entries; zip 73 MB; files dated 2026-12-29 | NAME, OTHER NAMES(1) to (5), STREET, CITY, STATE, ZIP CODE, TYPE REGISTRANT, CERT ISSUE DATE; cancelled file adds CANCEL-DATE and a physical address | CSV in a zip; [refreshed daily](https://www.faa.gov/licenses_certificates/aircraft_certification/aircraft_registry/releasable_aircraft_download); free | See legal limits below | **Adapter already built** (`src/equity/adapters/federal/faa_aircraft.py`); it does not read the deregistered, dealer or document files | OPENED |
| 4 | [USDA FSA farm payments](https://www.fsa.usda.gov/tools/informational/freedom-information-act-foia/electronic-reading-room/frequently-requested/payment-files) | 11 workbooks for 2025, 13 to 40 MB each. The Wisconsin to Wyoming workbook has 173,683 payment rows; by size the year is about 4M rows (est.). Listed back to 2004 | Formatted Payee Name, Address Information Line, Delivery Address Line, City, State, Zip, county FSA code, amount, payment date, program | Excel; yearly; free | robots.txt allows it; no use limit found on the page | Small adapter (Excel; many payments per payee) | OPENED |
| 5 | [FCC ULS weekly files](https://data.fcc.gov/download/pub/uls/complete/) | Exact counts in the files: amateur 1,705,824; GMRS 647,328; ship 404,036; aircraft radio 153,719; private land mobile 863,079 licences. Dated 2026-12-27 | Entity name, first, MI, last, suffix, street, PO box, city, state, ZIP, FRN, applicant type, status. Ship file adds vessel name and official number | Pipe-delimited in zips (GMRS 57 MB, ship 42 MB, amateur 193 MB); weekly; free | [robots.txt](https://data.fcc.gov/robots.txt) bars only PiplBot; the terms page on www.fcc.gov answers 403, so I could not read it | **Adapter already built** for amateur, GMRS and land mobile; ship and aircraft are short subclasses | OPENED by curl; **needs an owner ruling** (see the third question) |
| 6 | [FAA airport owners (NASR APT_CON)](https://nfdc.faa.gov/webContent/28DaySub/extra/24_Dec_2026_APT_CSV.zip) | Est. 38,400 contact rows (one OWNER and one MANAGER per site), about 19,300 sites; 8.5 MB; cycle of 2026-12-24 | TITLE, NAME, ADDRESS1, ADDRESS2, TITLE_CITY, STATE, ZIP_CODE, PHONE_NO, ARPT_ID; ownership and use codes in APT_BASE | CSV in a zip; every 28 days; free | [robots.txt](https://nfdc.faa.gov/robots.txt) allows `/webContent/` | Small adapter | OPENED |
| 7 | [TTB alcohol permits](https://www.ttb.gov/public-information/foia/list-of-permittees) | Wholesalers est. 37,600, importers est. 21,100, plus wine and spirits producers; JSON of all permits 18 MB; data as of 2026-12-28 | Permit_Number, Owner_Name ("Individual or Business holding permit"), Operating_Name, Street, City, State, Prem_Zip, Prem_County | CSV and JSON; weekly; free | The page says brewers, industrial alcohol users and tobacco permit holders are withheld under IRC 6103 | Config or small adapter | OPENED |
| 8 | [HUD multifamily properties](https://www.hud.gov/hud-partners/multifamily-assist-section8-database) | 24,311 rows, 74 columns; 11 MB; file dated 2026-12-08 | Property address; owner organization name, address, phone, email, company type; management agent name and address | Excel; free; refresh interval not stated on what I read | No use limit found | Small adapter | OPENED |
| 9 | NOAA fishing permits: [Northeast](https://apps-garfo.fisheries.noaa.gov/permits/) and [Alaska](https://www.fisheries.noaa.gov/alaska/commercial-fishing/permits-and-licenses-issued-alaska) | Northeast: est. 4,000 vessels (2026), 6,300 tuna and charter permits, 5,400 operators, 767 dealers. Alaska: 2,479 quota holders, 1,852 groundfish licences, 1,066 charter permits. Dated 2026-12-31 and 2027-01-01 (operators and dealers 2025-08-18) | Northeast: VESSEL NAME, HULL ID, OWNER NAME, TELEPHONE, ADDRESS, home port. Alaska: holder, address, vessel, and INTERESTED PARTY on two files | Plain CSV; free; Northeast vessel files go back to 2014 | robots.txt allows the Alaska files; the Northeast host has none (404) | Config or small adapter | OPENED |
| 10 | [IRS political organizations (Forms 8871 and 8872)](https://forms.irs.gov/app/pod/dataDownload/dataDownload) | Exact: 193,355 officer and director rows, 65,277 related-entity rows, 79,247 Form 8871 rows; also 10.0M contribution and 8.5M expense rows. File dated 2026-12-27 | Officers: organization, EIN, name, title, street, city, state, ZIP | Pipe-delimited zip, 367 MB; every Saturday; free | [26 USC 527](https://www.law.cornell.edu/uscode/text/26/527) requires disclosure; the word "commercial" does not appear on that page | Small adapter | OPENED |

**Check overlap first**
- [SBA COVID EIDL loans](https://data.sba.gov/dataset/covid-19-eidl): est. 3.7M loan-action rows in a 231 MB zip, with recipient name and street on every sampled row. The [data dictionary](https://data.sba.gov/sites/default/files/uploaded_resources/COVID-19%20EIDL%20Data%20Dictionary%20%28CSV%29.csv) says many recipients "are individuals or sole proprietors" and that each row is "as reported to USAspending.gov". Loans run April to November 2020. OPENED
- The stored source `us.usaspending.recipients` asks USAspending for the same loan type (code 07), so some or all of these may already be held. See `src/equity/adapters/federal/usaspending.py`.
- [SBA EIDL advances](https://data.sba.gov/dataset/covid-19-eidl-advance): a 354 MB zip of seven inner zips. I listed the contents but did not open a row.

**Smaller files, open and usable**

| Source | Size | What it links | Status |
|---|---|---|---|
| [SBA Restaurant Revitalization Fund](https://data.sba.gov/dataset/rrf-foia) | Est. 98,300 rows, 17 MB | Business name and street; no person field | OPENED |
| [SBIR awards](https://www.sbir.gov/awards) | Est. 189,000 awards, 92 MB, through 2026 | Company and street to contact person and principal investigator | OPENED |
| [USPTO patent practitioners](https://oedci.uspto.gov/OEDCI/practitionerSearchEntry) | 54,094 people, 2.7 MB, nightly | Person to firm and street | OPENED |
| [FCC tower registrations](https://data.fcc.gov/download/pub/uls/complete/r_tower.zip) | 198,394 structures, 375,004 entities, 203,629 coordinates | Tower owner to a point on the map | OPENED (same FCC ruling) |
| [FCC ownership filings (owner.zip)](https://data.fcc.gov/download/pub/uls/complete/owner.zip) | 50,748 interest-holder rows, 18,198 filings, 7 MB | Named holders with addresses; ownership percentages appear in the sibling tables | OPENED (same FCC ruling) |
| [FDA clinical investigators (BMIS)](https://www.fda.gov/drugs/drug-approvals-and-databases/bioresearch-monitoring-information-system-bmis) | Est. 1.86M rows, worldwide, repeated per study; 2026-12-03 | Doctor to study site address; mostly work addresses, and NPPES is held | OPENED |
| [FDA device establishments](https://www.fda.gov/medical-devices/device-registration-and-listing/establishment-registration-and-medical-device-listing-files-download) | Zips of 0.6 to 2.1 MB, weekly | Firm, owner-operator and official correspondent | Field list OPENED, rows not read |
| [NTSB accident database](https://data.ntsb.gov/avdata) | 98 MB Access file, rebuilt 2027-01-01 | owner_acft, owner_street, oper_name per accident | Schema OPENED, data not downloaded |
| [NHTSA vehicle manufacturers](https://vpic.nhtsa.dot.gov/api/vehicles/GetManufacturerDetails/955?format=json) | Between 20,000 and 40,000 (100 per page; page 200 is full, page 400 is empty) | Maker, address and named principal (PrincipalFirstName, PrincipalLastName, PrincipalPosition) | OPENED; one request per maker |
| [FARA short-form registrants](https://efile.fara.gov/bulk/zip/FARA_All_ShortForms.csv.zip) | Est. 46,500 rows, 0.9 MB, 2026-12-31 | Person, foreign-agent firm, address | OPENED |
| [USDA bonded livestock dealers](https://www.ams.usda.gov/rules-regulations/packers-and-stockyards-act/regulated-entities/dealer) | 3,505 rows, 2026-11-24 | Business and trade name; city and ZIP only | OPENED |
| [USDA PACA sanction notices](https://www.ams.usda.gov/node/46117) | Web pages, about six firms in the one I read | Unpaid award amount, firm, city, and its named officers or members | OPENED one |
| [DC bankruptcy court unclaimed funds](https://www.dcb.uscourts.gov/unclaimed-funds-list) | 46 pages of about 50 rows | Case (debtor) name, recipient name and address, amount | OPENED one page |

**Checked "no"**

| Source | Why |
|---|---|
| [Bankruptcy unclaimed funds, all courts](https://ucf.uscourts.gov/) | The national locator has a CAPTCHA. Single courts post their own lists (DC above), one layout each |
| BLM mining claims, leases and grazing | The [MLRS](https://reports.blm.gov/reports/MLRS) and [RAS](https://reports.blm.gov/reports/RAS) catalogues offer "Customer Info" and "Operator Information" reports, but [robots.txt](https://reports.blm.gov/robots.txt) disallows `/report/`. Map layers reportedly carry [no claimant names](https://catalog.data.gov/dataset/blm-natl-mlrs-mining-claims-not-closed) (READ ABOUT) |
| [Coast Guard vessel file](https://www.dco.uscg.mil/Our-Organization/Assistant-Commandant-for-Prevention-Policy-CG-5P/Inspections-Compliance-CG-5PC-/Office-of-Investigations-Casualty-Analysis/Merchant-Vessels-of-the-United-States/) | Owner name and address columns removed effective 2017-06-12 (READ ABOUT). NOAA's copy reportedly no longer gets ownership either |
| [NOAA Southeast permits](https://appsportal.fisheries.noaa.gov/FOIA-Southeast) | JavaScript-only portal, no plain file |
| NOAA West Coast and Pacific Islands | West Coast is catalogued as [restricted](https://catalog.data.gov/dataset/west-coast-regional-office-permits) (READ ABOUT). [Pacific Islands](https://www.fisheries.noaa.gov/pacific-islands/resources-fishing/pacific-islands-permit-holders) lists holder and vessel but no address (OPENED) |
| [ATF gun dealers](https://www.atf.gov/firearms/listing-federal-firearms-licensees) | BLOCKED, 403 |
| [USPTO trademark owners](https://www.uspto.gov/ip-policy/economic-research/research-datasets/trademark-case-files-dataset) | The page links free `owner.csv.zip` files, but the file link returns the portal's web page, not the file |
| DOL: [farm labor contractors](https://www.dol.gov/agencies/whd/agriculture/mspa/farm-labor-contractors), [foreign labor filings](https://www.dol.gov/agencies/eta/foreign-labor/performance), WHD and OSHA | www.dol.gov answers 403; the old key-free [enforcement site](https://enforcedata.dol.gov/views/data_catalogs.php) now redirects to data.dol.gov. The [contractor list](https://catalog.data.gov/dataset/registered-farm-labor-contractor-listing) reportedly holds names and physical addresses, so it is worth a recheck |
| FSIS plants, APHIS licensees, PHMSA, FMC, DEA, FCC Form 499 filers | BLOCKED, 403: [FCC 499](https://apps.fcc.gov/cgb/form499/499a.cfm), [FSIS](https://www.fsis.usda.gov/inspection/establishments/meat-poultry-and-egg-product-inspection-directory), [APHIS](https://www.aphis.usda.gov/awa/find-a-licensee-registrant), [PHMSA](https://www.phmsa.dot.gov/registration/registration-overview), [FMC](https://www2.fmc.gov/oti/), [DEA](https://www.dea.gov/robots.txt) |
| [FinCEN money services businesses](https://www.fincen.gov/resources/msb-state-selector/) | The list sits on msb.fincen.gov, which reset the connection |
| [USDA organic](https://organic.ams.usda.gov/integrity/Reports/Reports) and [PACA licensee search](https://apps.ams.usda.gov/PACASearch/) | The first is a JavaScript application; the second now redirects to the AMS home page |
| SAM exclusions without a key | A [public copy](https://catalog.data.gov/dataset/system-for-award-management-sam-public-extract-exclusions) opens, but it is from December 2021 and the individual row I read says "PII data has been masked from view". The live extract needs an [account key](https://open.gsa.gov/api/sam-entity-extracts-api) |
| [FCC broadcast ownership (LMS)](https://enterpriseefiling.fcc.gov/robots.txt) | robots.txt disallows everything |
| FINRA BrokerCheck | [Terms](https://brokercheck.finra.org/terms) bar building a database or selling the data (READ ABOUT) |
| SBA small business search | No published file; the [site](https://search.certifications.sba.gov/) runs on an undocumented internal API, which I did not query |
| [SBA disaster loans](https://data.sba.gov/dataset/disaster-loan-data) | Totals by city and ZIP, no names |
| USPS [leased buildings](https://about.usps.com/who/legal/foia/leased-facilities.htm) and contract highway routes | The first has no landlord name; the second is a list of names only |
| [VA accredited attorneys](https://www.va.gov/ogc/apps/accreditation/index.asp) | City, ZIP and phone, no street |
| Forest Service and Fish and Wildlife permits | No national holder list found in search |

Already held, so not ranked: CMS owner files, Open Payments, CMS opt-outs, HHS OIG exclusions, EPA ECHO and FRS, MSHA, FMCSA, NPPES.

### Inferences
- The e-Postcard file fits the project best: one row gives a person, an organization and up to two addresses. In the sample 98% of rows name an officer, 42% are for tax year 2025, and the officer and organization streets match on 62%. About 20% of officer addresses are PO boxes.
- Farm payments are the best pointer to reachable land, because payees are tied to a county farm office. They show a payee, not an owner.
- About 69% of the sampled airport sites are privately owned and private-use. Many are likely airstrips on the owner's own land, so the name, a location and a parcel can meet.
- For the political file, load officers and related entities only. Contributor rows reveal political giving.

### Gaps
- The FSA count of different payees is unknown; I read one header and one row total.
- The e-Postcard file has no header row. I matched its columns by their shape and by the contents the IRS lists in [Publication 5891](https://www.irs.gov/pub/irs-pdf/p5891.pdf); confirm the order before building.
- Not checked: FCC CORES and equipment authorizations, NLRB case lists (only its robots.txt), Copyright Office, FERC, NRC, BOEM (the project already turned down its lease-owner files), EEOC, CFTC and NFA terms, US Trustee, US Marshals, FEMA, National Park Service, HUD lender list, Federal Register person notices, SEC Form ADV owner schedules. For ADV, the SEC offers [bulk CSVs](https://www.sec.gov/foia-services/frequently-requested-documents/form-adv-data), but whether owners are included was not confirmed (READ ABOUT); sec.gov refused my generic client.
- GSA lease inventory: the old page is gone (404), and I could not confirm that a current file names the landlord.
- CMS clinician-to-group file: data.cms.gov answered 403 on the one address I tried.

## Which carry two linked names or an asset?

### Takeaway
Aircraft, ship and Northeast fishing files give a person, an address and a titled or numbered asset in one row. The IRS files, FCC ownership and SBIR link a person to an organization. The aircraft registry is the only large one that prints co-owners by name.

### Cited Findings

| Source | Two names? | Asset? |
|---|---|---|
| [FAA aircraft](https://registry.faa.gov/database/ReleasableAircraft.zip) | Co-owners in OTHER NAMES: 9% of sampled current rows, 6% of cancelled ones. Sampled registrants: 43% individuals, 27% LLCs, 18% corporations, 8% co-owned | Aircraft. The document index lists PARTY, COLLATERAL and DOC-TYPE, including security agreements and releases |
| [FCC ship licences](https://data.fcc.gov/download/pub/uls/complete/l_ship.zip) | One licensee; 43% of sampled rows are individuals | Boat: vessel name filled on 93% and official number on 90% of sampled rows. Field names per the [FCC definitions](https://www.fcc.gov/sites/default/files/public_access_database_definitions_v9_0.pdf) (READ ABOUT) |
| [FCC aircraft licences](https://data.fcc.gov/download/pub/uls/complete/l_aircr.zip) | One licensee | Aircraft radio station |
| [NOAA Northeast permits](https://apps-garfo.fisheries.noaa.gov/permits/) | One owner field | Boat with hull ID, length, tonnage, home port |
| [NOAA Alaska](https://www.fisheries.noaa.gov/alaska/commercial-fishing/permits-and-licenses-issued-alaska) | INTERESTED PARTY column on groundfish and charter files; I did not check what it holds | Fishing quota and licences, several marked transferable |
| [IRS e-Postcard](https://apps.irs.gov/pub/epostcard/data-download-epostcard.zip) | Officer and organization | None |
| [IRS Form 8871](https://forms.irs.gov/app/pod/dataDownload/dataDownload) | Officer and organization; related entities | None |
| [FAA airport contacts](https://nfdc.faa.gov/webContent/28DaySub/extra/24_Dec_2026_APT_CSV.zip) | Owner and manager of one site | The airfield, a real property |
| [HUD multifamily](https://www.hud.gov/hud-partners/multifamily-assist-section8-database) | Owner company and management agent | An apartment property with its address. Individual owner names were empty in all 277 sampled rows |
| [USDA PACA notices](https://www.ams.usda.gov/node/46117) | Firm and its officers | A debt: the unpaid award |

Legal limits on the aircraft data:
- A registration certificate is ["not evidence of ownership"](https://www.law.cornell.edu/uscode/text/49/44103) in a proceeding where ownership is in issue (49 USC 44103(c)).
- Private owners can ask the FAA to [withhold their name and address](https://www.law.cornell.edu/uscode/text/49/44114) (49 USC 44114(b)). About 2% of sampled current rows have no name.

### Inferences
- The ship file answers the owner's boat example, and it is the best lawful substitute found for the Coast Guard owner names removed in 2017.
- Most sampled ship, GMRS and aircraft-radio licences are expired. An expired licence still ties a name to an address, but the date must be kept with it.
- The deregistered aircraft file shows past owners and cancel dates, which could help spot aircraft moved after a debt.

### Gaps
- No national file found links spouses as such. Co-owned aircraft come closest.

## What changed since the project last looked?

### Takeaway
The FAA aircraft registry has opened, and its adapter is already built. USDA farm payments also answered. The FCC host is half open: it serves curl but refuses Python's default client. ATF, USPTO files, DOL and SAM stay closed.

### Cited Findings

| Source | Project's earlier note | Today |
|---|---|---|
| [FAA aircraft](https://registry.faa.gov/database/ReleasableAircraft.zip) | 403 on 2026-11-25 and 2026-12-15 | **Open** to curl and to Python's built-in client. [robots.txt](https://registry.faa.gov/robots.txt) bars only `/aircraftinquiry/*.asp` |
| [USDA FSA payments](https://www.fsa.usda.gov/tools/informational/freedom-information-act-foia/electronic-reading-room/frequently-requested/payment-files) | "The site drops our declared client" | **Open** to curl with a generic client name |
| [FCC ULS](https://data.fcc.gov/download/pub/uls/complete/) | 403; on 2026-11-25 it served curl but refused Python with the same client name | **Unchanged.** Curl is served. Python's built-in client got 403 twice, on robots.txt and on one zip; I then stopped |
| [ATF](https://www.atf.gov/robots.txt) | Blocked | Still 403 |
| [USPTO bulk files](https://www.uspto.gov/ip-policy/economic-research/research-datasets/trademark-case-files-dataset) | File link returns the portal page | Same |
| [DOL](https://enforcedata.dol.gov/views/data_catalogs.php) | Key needed | Same |
| [Coast Guard](https://www.dco.uscg.mil/Our-Organization/Assistant-Commandant-for-Prevention-Policy-CG-5P/Inspections-Compliance-CG-5PC-/Office-of-Investigations-Casualty-Analysis/Merchant-Vessels-of-the-United-States/) | Owner names removed | Same (READ ABOUT) |

The campaign-donor ban is specific to FEC reports: [52 USC 30111(a)(4)](https://www.law.cornell.edu/uscode/text/52/30111) bars use of names copied from them "for commercial purposes". I found no matching words in 26 USC 527 for the IRS political files. That is my reading, not legal advice.

### Inferences
- The FCC refusal looks aimed at the kind of client, not at the data: robots.txt permits the files, and curl gets them with the same client name. Switching clients to get past it may count as working around a 403, so the owner should decide. Saving the zips by hand already fits the built adapter.
- I did not send the project's own client name, so test the FAA and FSA sites with it before planning a load.

### Gaps
- Whether the FAA and FSA sites stay open is unknown. Each was checked on one day, from one network.

### How this check departed from the brief
- The IRS political file was downloaded whole (367 MB) because the server ignored my request for part of it. That is over the 50 MB per-file limit. I counted its rows and deleted it. Total downloads were roughly 430 to 450 MB, under the 500 MB limit.
- The FCC broadcast ownership page and the last 70 KB of its zip were requested before or alongside its robots.txt, which turned out to disallow everything. I made no further requests there.
