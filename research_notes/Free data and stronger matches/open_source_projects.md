# Open source projects, newsrooms and volunteer archives with bulk US records

Checked 2027-01-01 and 2027-01-02 (UTC). `OPENED` = the file, service or page was read for these notes. `READ ABOUT` = another page says so. Row and name counts were asked from each server with count-only queries; no owner rows were read or saved. "Not held" means no `<state>.<county>.parcels` source in the project's source list on 2027-01-01.

*Checked again 2 January 2027: see the box at the top of `owner_name_gaps.md` for which of these counties can be loaded, which need a ruling and which are out.*

**Short answer.** The useful thing in the open source world is a list of addresses, not a data set. OpenAddresses' source list and the GIS servers it points to lead to 58 counties with live owner names that we do not hold, plus five places where we hold the parcels without names. Almost every project that hosts people data bars commercial use, hides it behind an account, or is an old copy of a file we can get at the source.

| # | Find | Size (owner cells filled) | Effort | Main doubt |
|---|---|---|---|---|
| 1 | Schneider GIS server: 30 counties not held (21 IA) | 582,661 | Config only | No terms on the server; age proven for only some counties |
| 2 | Held parcels with no names, where a names layer answers today: Washington and Clackamas OR, Tulsa OK, Boone IL, San Mateo CA | 900,270 | Config only | In OR and CA the official free copy leaves names out on purpose |
| 3 | Other county layers from OpenAddresses: GA, MO, MD, WA, PA, CO, MI and more | 475,788 in 24 counties | Config only | Terms not stated on most; ages vary |
| 4 | Four MN counties whose names are blank in the state file | 28,590 | Config only | Small counties |
| 5 | The Accountability Project's GitHub diaries | Catalogue only | None | The data itself bars commercial use |
| 6 | NETR public records directory | Links for every county | Hand use only | 10 second crawl delay; terms page sits behind a robots-blocked path |

## Which county parcel layers does OpenAddresses know that we do not hold?

### Takeaway

OpenAddresses lists 1,165 US parcel layers; 601 map an owner field. 327 of those 601 point to places with no county-level parcel source here, and most of those are in states where a statewide layer covers them already. Testing the links found 24 counties worth adding, plus four more in Minnesota. Following one of the hosts (Schneider) to its own service list found more than OpenAddresses itself does.

### Cited Findings

- **OpenAddresses source list** · `OPENED` · [repository](https://github.com/openaddresses/openaddresses), commit dated 2026-12-26. 2,023 US source files: 1,998 address layers, 1,165 parcel layers, 393 building layers, 227 centerlines. 601 parcel layers map `owners`; 349 of them also map the owner's mailing address; 547 are county level. Only 124 of the 601 record any licence, and 13 layers in the whole US list are marked share-alike. Each county's data keeps its own terms; the list is code (BSD-3-Clause) and CC0 JSON.
- **Live test** of 826 ArcGIS layers on 277 hosts: 550 answered, 195 were not asked because robots.txt disallows them or could not be read, 61 gave service errors, 16 gave HTTP errors, 4 did not finish. 218 had a column that looks like an owner, some of them false (township names, parcel numbers).
- All the layers sampled for paging support it (1,000 to 5,000 rows a page), so the existing ArcGIS reader should do.

**1. Schneider GIS server** · `OPENED` · [service list](https://wfs.schneidercorp.com/arcgis/rest/services), 135 services, robots.txt 404. The site's root page answers 403; the service list and layers answer normally. Not mentioned anywhere in our config or docs. Counties not held, with owner cells filled:

| State | Counties (filled owner cells) | Newest date seen in the layer |
|---|---|---|
| IA, dated 2025-10 or later | [Webster](https://wfs.schneidercorp.com/arcgis/rest/services/WebsterCountyIA_WFS/MapServer/58) 32,952 m; [Clayton](https://wfs.schneidercorp.com/arcgis/rest/services/ClaytonCountyIA_WFS/MapServer/0) 30,464 m; [Jasper](https://wfs.schneidercorp.com/arcgis/rest/services/JasperCountyIA_WFS/MapServer/12) 30,040 m; [Harrison](https://wfs.schneidercorp.com/arcgis/rest/services/HarrisonCountyIA_WFS/MapServer/0) 25,268; [Hamilton](https://wfs.schneidercorp.com/arcgis/rest/services/HamiltonCountyIA_WFS/MapServer/3) 19,115 m; [Jefferson](https://wfs.schneidercorp.com/arcgis/rest/services/JeffersonCountyIA_WFS/MapServer/37) 18,391; [Butler](https://wfs.schneidercorp.com/arcgis/rest/services/ButlerCountyIA_WFS/MapServer/0) 14,019 | Clayton 2027-01-01, Webster and Harrison 2026-12-31, Butler 2026-12-28, Hamilton sales year 2026, Jasper deeds to 2025-10, Jefferson at least one sale dated 12/31/2025 |
| IA, age not proven | Wapello 30,337 m; Hardin 21,541 m; Guthrie 19,820 m; Buena Vista 19,643 m; Iowa 19,538; Wright 18,942 m, with second owner; Delaware 18,237; Madison 17,948, with second owner; Humboldt 16,670; Louisa 13,510 m; Winnebago 12,369 m; Osceola 12,029; Lyon 11,770 m | No date column, or an unreadable one |
| IA, probably old | Adair 14,651 | 2018-02 |
| KY | [Bullitt](https://wfs.schneidercorp.com/arcgis/rest/services/BullittCountyKY_WFS/MapServer/0) 37,057 m; Franklin 19,882; Meade 15,795 | Bullitt has a sale dated 12/31/2025 |
| MN | Martin 15,571; Kanabec 12,123 m; Cottonwood 10,953 (none is in the state composite) | Kanabec 2026-12-14 |
| Others | SD Meade 19,665 ("Parcels 2025"); OK Woodward 17,413; GA Franklin 16,948 m | Woodward has a sale dated 12/31/2025 |

`m` = the layer also has the owner's mailing address. IA total 417,254 in 21 counties; the seven dated ones are 170,249. Cass IA (44 names), Nobles MN (516) and Lafayette FL (0) are nearly empty. Indiana, Ohio, Florida, Nebraska and Wisconsin layers on the same server are in states where we already hold names statewide.

**2. Parcels we hold without names, where names answer today** · `OPENED`

| Place | Layer | Filled / distinct owner values | What to settle first |
|---|---|---|---|
| Washington OR, Clackamas OR | [PortlandMaps regional taxlots](https://www.portlandmaps.com/arcgis/rest/services/Public/Taxlots/MapServer/0), 607,827 rows with Multnomah. Fields OWNER1 to OWNER3, OWNERADDR, OWNERCITY, OWNERSTATE, OWNERZIP, SITEADDR, SALEDATE, SALEPRICE, TLID, COUNTY. robots.txt 404 | Washington 200,236 / 167,515; Clackamas 163,846 / 133,345, with 11,343 second owners | The regional agency sells the names and strips them from its own free layer (`docs/sources/gap-states.md`). The city's server says only "City of Portland, Oregon". OpenAddresses records a public domain licence (PDDL 1.0), but the metadata page it cites now redirects to an index, so the licence is **not confirmed** |
| Tulsa OK | [INCOG Parcels_TulsaCo](https://map11.incog.org/arcgis11wa/rest/services/Parcels_TulsaCo/FeatureServer/0), the same layer we already read | Name1 279,628 / 207,371; also Name2, Address1, Address2, City, State, ZIPCode, HomesteadExemption | Our config says these columns vanished on 2026-11-25. **They are back.** Re-map them and re-check before each run |
| Boone IL | [Ownership_Parcels](https://maps.boonecountyil.org/arcgis/rest/services/Ownership_Parcels/MapServer/0), same host as our layer | 24,234 / 18,097, with mailing | No terms on the service |
| San Mateo CA | [ACTIVE_PARCELS_APN](https://gis.smcgov.org/maps/rest/services/Common/ACTIVE_PARCELS_APN/FeatureServer/0), 235,544 rows | 232,326 / 197,753; no mailing | The county's open-data copy leaves names out. Ask before loading |

**3. Other county layers not held** · `OPENED`

| State | Counties (filled owner cells) and host | Notes |
|---|---|---|
| GA | Tift 19,181; Ben Hill 11,517; Berrien 10,658; Cook 10,364; Lanier 5,889; Atkinson 4,660: all on [sgrcmaps.com](https://www.sgrcmaps.com/alma/rest/services) (a regional commission). [Lee](https://services7.arcgis.com/xWHrkwYCAX9v0Owj/ArcGIS/rest/services/Parcels_10_23_26/FeatureServer/9) 15,058; McDuffie 12,515 with mailing | Lee edited 2026-12-29. Ages of the sgrcmaps layers not shown, except Lanier (2025-12). Alma (Bacon County) and Coffee carry owner keys only, no names |
| WA | [Stevens](https://gis.stevenscountywa.gov/server/rest/services/Externalparcels/FeatureServer/0) 42,828; [Kittitas](https://gis.co.kittitas.wa.us/kcgis/rest/services/OpenData/Tax_Parcel_OpenData/FeatureServer/0) 39,755; [Lincoln](https://services3.arcgis.com/caAn57sZq4ktyly4/ArcGIS/rest/services/Parcel/FeatureServer/0) 33,430; Garfield 4,019 | Names only. `docs/sources/sale-prices.md` says there is no owner layer for Garfield and Lincoln; there is. RCW 42.56.070(8) question is already with the owner. Ferry: 45,978 filled but 3,798 distinct names, so rows look repeated |
| MD | [Calvert](https://gis.calvertcountymd.gov/server/rest/services/Countywide/Parcels/MapServer/0) 51,974; [Garrett](https://gis.garrettcounty.org/server/rest/services/Tax_Parcel_View/FeatureServer/9) 30,586 with mailing; Talbot 21,672 with mailing | The state layer has no names. Talbot edited 2026-07 |
| MO | [St. Francois](https://maps.semogis.com/server/rest/services/StFrancois_CO/StFranCo_PublicBase/MapServer/39) 40,660; Perry 14,234; Madison 11,178, all with mailing | Same host as our Iron County source. Scott has a NAME column (23,316) that is not proven to be the owner |
| PA | [Clarion](https://services1.arcgis.com/vPnMbqTxbhNgGUqs/arcgis/rest/services/Parcels/FeatureServer/6) 25,978 with mailing | Edited 2025-12 |
| MI | [Presque Isle](https://services8.arcgis.com/RUvpXNNUNSmVfBiQ/arcgis/rest/services/parcels/FeatureServer/0) 22,995 | Edited 2026-12 |
| CO | [Delta](https://maps.deltacountyco.gov/arcgis/rest/services/PARCELSonly/FeatureServer/209) 19,129; Phillips 5,377 | Not in the state composite |
| OR | [Curry](https://gateway.maps.rlid.org/maps1/rest/services/Curry/GeneralMap/MapServer/20) 20,727 | Malheur 20,591 is a 2024-07 copy |
| AK | Skagway 1,404 with mailing | Edited 2026-12 |
| City layers in counties not held, or held without names | Auburn AL 33,787 with previous owner; Huntington Beach CA 51,895; Sunnyvale CA 33,802; Burbank CA 29,171; Carson CA 24,250; Culver City CA 17,674; Bothell WA 16,586; Lebanon OR 10,790 rows (the CA, WA and OR ones with mailing) | Small gains; check the county first |

**4. Minnesota gap fill** · `OPENED` · names on county servers where the state composite is blank or nearly so: Norman 9,150; Wilkin 8,204 (composite 735); Big Stone 7,351 (composite none); Red Lake 3,885 (composite 267). These are the `TAXPAYER` columns, with mailing address.

**Checked and not worth loading**

| Layer | Why |
|---|---|
| San Bernardino CA `OwnerName` (840,352 rows) | One distinct value: redacted. Our config already says so |
| Mariposa CA with names and mailing | Data last edited 2019-11 |
| Imperial CA (88,095) | Data last edited 2024-02; layer named October 2023 |
| Washington Parish LA (2018 data), Worth, Montgomery and Stewart GA (2022 to 2023), Newport OR (2023), Mills IA and Freeborn MN (the last two already turned down) | Old copies; the project does not load past owners as current |
| East Feliciana LA (560,226 rows, 12,007 distinct names) | A third party's 2020 copy with repeated rows |
| Fulton PA, Tulare CA, Lexington KY | 1, 5 and 3,595 distinct values: not owner names |
| Fremont CO, Blue Earth MN, Oconee GA, Yolo, Riverside and West Sacramento CA, Eureka NV `Name` | Nearly one value per parcel: it looks like the parcel number |
| Santa Maria CA (42,061) | Its licence says the data "shall not be published over the public internet" |
| Kittitas WA address points | For county staff and contractors only; 2018 |
| Paulding, Troup and Grady GA | Owner key, no names |
| About 27 SD counties on `gis.districtiii.org` | Already barred in `docs/sources/access-rulings.md` |

### Inferences

- Adding sections 1, 3 and 4 would bring 58 more counties with owner names. Each needs its own terms line, and a date check where none is shown.
- Tulsa is the quickest win: one config edit on a source already loaded.
- The Schneider server is worth a monthly look at the service list, since OpenAddresses names only some of its counties.
- Two of the biggest items (PortlandMaps and San Mateo) may show names by oversight. That is a decision for the owner, not a technical question.

### Gaps

- Schneider's [terms page](https://www.schneidergis.com/termsofservice) covers work for its customers. It says nothing about scraping or bulk use of the GIS server (words searched: scrape, robot, automated, commercial, resell, bulk). No terms for the server itself were found. Kentucky and Iowa counties may have their own rules.
- Not reachable or refused from here, so unknown: the hosts behind 8 KS counties, 4 AL counties (Bibb, Marengo, Pickens, Washington), 10 LA parishes and cities, and 47 NE links. Robots-disallowed, not asked: Hall GA, Knox IL, Lincoln LA, Contra Costa CA, several VA counties on one host, and others.
- Irwin GA is listed by OpenAddresses with an owner field; no name count was obtained.
- Some servers ignore "distinct" in count queries, so a distinct figure equal to the filled figure proves nothing.

## Which data sets with names and addresses do these projects publish?

### Takeaway

None is worth loading as data. The best ones are barred to a debt buyer or are copies of official files we should take from the source.

### Cited Findings

| Project | What it holds | Downloadable today? | Terms | Verdict |
|---|---|---|---|---|
| [The Accountability Project](https://publicaccountability.org/) · `OPENED` | "more than 2.8 billion public records": voter files 176.1M, property 92.2M in 37 sets, nonprofits 78.7M, licences 26.2M, business owners 2.4M. Updated to 2026-12-17 | Search is free; property and voter sets need a login; robots.txt disallows `/api/` | ["Data may not be used for commercial purposes"](https://publicaccountability.org/terms-of-service/) | **Out** as data. Its [cleaning repository](https://github.com/irworkshop/accountability_datacleaning) (last commit 2026-10-30) has a diary per data set naming the official source: useful as a catalogue |
| [Data Liberation Project](https://www.data-liberation-project.org/datasets/) · `OPENED` | About 24 federal FOIA sets to 2026-10 (chemical risk plans, animal inspections, hazmat, boating accidents) | Yes | Not read | Out: nothing that ties many people to addresses |
| Big Local News | Newsroom data sharing | Not asked: robots.txt bars this kind of client | n/a | Not checked |
| Internet Archive · `OPENED` ([search](https://archive.org/advancedsearch.php)) | No US voter files, no property sales sets, no state business files under those titles. One [Ohio parcels dump](https://archive.org/details/oh-parcels): `parcels.csv`, 17.1 GB, added 2026-06-16, a copy of the state's own layer | Yes | None stated | Out: we hold Ohio statewide. Could serve as a June 2026 snapshot to see who owned what before a transfer |
| Reclaim The Records on the Internet Archive · `OPENED` (item list) | 2,226 items; the largest are scans of Maryland marriage and death certificates, some as late as 2000 | Images, hundreds of GB each | Not read | Out: pictures, not rows |
| [CoRecDS on Hugging Face](https://huggingface.co/datasets/CoRecDS/tx-wilbarger-county-records) · `OPENED` (cards only) | Recorded land documents for 17 Texas counties (18 sets, two for San Augustine): page images, OCR text and the clerk's index row with parties and legal description. Wilbarger: 24,489 documents, 69.9 GB | **No**: manual approval, needs an account | "texas-public-records"; intended use must be described | Worth an owner decision. The source is `i2j.uslandrecords.com`, a platform not built because it serves a challenge. Only Angelina has any county-level source here. Counties: Angelina, Bandera, Castro, Cherokee, Cooke, Duval, Edwards, Hutchinson, Madison, Marion, McMullen, Robertson, San Augustine, San Jacinto, Upton, Val Verde, Wilbarger |
| Ohio and North Carolina voter files on Hugging Face · `OPENED` (Ohio card) | [Ohio](https://huggingface.co/datasets/trentmkelly/ohio-voter-registration): name, residence, mailing address, **full birth date**, party. Uploaded 2026-03-02 | Yes | CC BY-SA 4.0 on the copy; the state's own voter-file law still applies | Out: take it from the state if at all. Birth dates may not be stored |
| ParcelSlash on Hugging Face and Zenodo · `OPENED` (card) | Despite the title, 10 counties' tax-rate benchmarks | Yes | CC BY 4.0 | Out: no parcels, no names |
| Other Hugging Face searches · `OPENED` | 16 searches (property records, deeds, tax roll, judgments, foreclosure, landlord, unclaimed property, secretary of state, business registry and so on) | n/a | n/a | No US bulk set of names beyond those above. The judgment sets are Indian and European |
| ICIJ, LittleSis, OpenSanctions, OpenCorporates, Who Owns What, Debt Collection Lab, Eviction Lab | Covered in the earlier reports | n/a | See those reports | Not rechecked |
| Milwaukee landlord networks · `READ ABOUT` ([summary](https://jdjohn215.github.io/mkepropertynetworks-summary/)) | Owner names and tax-bill addresses joined into 19,947 networks, updated 2026-05-12 | Said to be on GitHub; not opened | Not read | Method is interesting; Wisconsin owners are held statewide |

Leads from The Accountability Project's catalogue, each to be taken from the official source and not from the project (`READ ABOUT`):

| Lead | Rows listed | Why it could help | State here |
|---|---|---|---|
| SBA COVID EIDL loans | 9,555,185 | Business or sole owner name with street address | Now covered in `federal_registries.md` (same folder), from SBA itself |
| FAA airmen | 972,675 | Person with mailing address | FAA answered 403 to us before |
| Missouri professional licences | 1,335,037 (2022) | Person, city, maybe address | Check `state_registers.md` |
| Alaska corporations, licences and agents | 173,317 agents | Officer or agent with address | Check `state_registers.md` |

### Inferences

- Volunteer archives keep images and old genealogical indexes. They will not fill modern gaps.
- The EIDL file is the one lead here that is national, free and has addresses; `federal_registries.md` has the SBA download.

### Gaps

- Not checked: Kaggle (needs an account to download), OSF (API answered 403), Harvard Dataverse (robots.txt answered 202, probably a bot check), Zenodo search (robots.txt disallows `/search` and `/api`), ICPSR, MuckRock and DocumentCloud data sets, data.world, Court Watch projects, Common Crawl. The earlier reports already ran keyword sweeps of Dataverse, Zenodo and Hugging Face for judgments and found none.
- Overture Maps and Regrid Data With Purpose were not reopened. Nothing read here suggests Overture carries owner names.

## Which scrapers could we reuse?

### Takeaway

None. 35 GitHub searches for repositories updated since mid-2025 found small, mostly unlicensed projects on platforms we have already built or ruled out.

### Cited Findings

| Repository | Covers | Licence | Verdict |
|---|---|---|---|
| [county-parcel-toolkit](https://github.com/iancbaer/county-parcel-toolkit) (2026-11-22) | Finds and exports ArcGIS parcel layers | MIT | Nothing we lack; one step uses AI mapping |
| [bridgeleads-engine](https://github.com/Abenezer1244/bridgeleads-engine) (2027-01-01) | 20 WA counties: Tyler Self-Service, Landmark Web, EagleWeb, AcclaimWeb, WebLink, iDocMarket, AVA | None | Cannot be reused; platforms known |
| [sacramento-recorder-index-scraper](https://github.com/Mechanic-max/sacramento-recorder-index-scraper) (2026-12-29) | Sacramento CA recorder | None | Platform is on hold in `vendor-platforms.md` |
| [indigent-defense-stats](https://github.com/open-austin/indigent-defense-stats) (2026-12-27) | Texas courts on Odyssey | MIT | Odyssey is known to the project; reference only |
| [JPR-Court-Case-Scraper](https://github.com/battaglir/JPR-Court-Case-Scraper) | Oregon courts | GPL-3.0 | Share-alike code; do not copy |
| [us-parcel-apn-manager](https://github.com/s3457173417-stack/us-parcel-apn-manager) (2026-12-24) | QGIS tool with a built-in list of state and county parcel servers | GPL-2.0 | Possible second list of links; not opened |
| `mcp-*-sos-business` family (2026-11) | One-name lookups in MO, ID, ND, KY, WV state registers | MIT | Lookups, not bulk |
| Six or more SearchIQS scrapers (CT); Polk, Orange and multi-county FL court scrapers; TX "motivated seller" scrapers; Canyon ID parcels; Jackson MO tax list | One county each | None | Cannot be reused without permission |
| Hosted scraping "actors" (several vendors) | Resold data | Paid | Out |

Earlier finds stay as they were: `court-scraper` is stale, Case Harvester is archived.

### Inferences

- No licence means all rights reserved. Reading such a repository to learn that a site exists is fine; copying its code is not.

### Gaps

- GitHub search matches names and descriptions, so a good scraper with a vague description would be missed. Repository code was opened for only three projects.

## Is there anything new from Free Law Project?

### Takeaway

Fresh files, no new tables we need. The quarterly bulk files dated 2026-12-31 are out. There are still no party, attorney or address tables in them.

### Cited Findings

- [Bulk file list](https://com-courtlistener-storage.s3-us-west-2.amazonaws.com/?list-type=2&prefix=bulk-data/) · `OPENED` · `dockets-2026-12-31.csv.bz2` is 5,202,556,075 bytes (we loaded the 2026-09-30 snapshot, 5,144,011,100 bytes). `fjc-integrated-database-2026-12-31.csv.bz2` is 279.6 MB. No file name contains party or attorney.
- [2026-12-14 post](https://free.law/2026/12/14/scanned-case-law-now-on-courtlistener/) · `OPENED` · 2.2 million scanned pages, 535,000+ published decisions from 2018 to 2026-10, in the site, API and bulk data. Opinions name litigants but carry no addresses or amounts in columns.
- [2026-12-09 director's letter](https://free.law/2026/12/09/directors-letter/) · `OPENED` · for 2027: "we'll continue expanding our coverage of state court dockets". No list of states or date.
- `bulk-data/randoms/bankruptcy-dockets-2022-09-19.csv.bz2` (1.35 GB) · `OPENED` (first 2 MB): 18 columns, among them case name, docket number, court, filing and closing dates; no address. The project already has a bankruptcy docket source from the main file.

### Inferences

- Point the docket adapter at the new snapshot. It picks the latest file by itself, so this is a re-run.

### Gaps

- `www.courtlistener.com` answers 403 here, so the coverage pages and state docket counts were not read.

## Which licences are traps?

### Takeaway

Non-commercial terms and missing licences rule out more than share-alike does.

### Cited Findings

| Source | Limit | Effect on a debt buyer |
|---|---|---|
| The Accountability Project | No commercial use ([terms](https://publicaccountability.org/terms-of-service/)) | Do not load |
| [MappingSupport GIS server list](https://mappingsupport.com/) | Scraping the PDF and commercial products based on the list are "prohibited"; robots.txt also disallows the folder the list sits in | Do not use |
| GitHub repositories with no licence | All rights reserved | Do not copy code |
| GPL and AGPL tools (Oregon court scraper, QGIS parcel tool, a Palm Beach property tool) | Share-alike on code | Do not merge into the project |
| CC BY-SA copies (voter files on Hugging Face; LittleSis, per the earlier report) | Share-alike on the data | Use the official source |
| OpenAddresses | 13 US layers marked share-alike; most of the 601 owner layers record no licence | Read each county's terms |
| State limits on lists of names: WA RCW 42.56.070(8), K.S.A. 45-230, IC 5-14-3-3(f) | Limits on commercial lists | Already recorded in the project; they apply to new counties too |
| CoRecDS | Approval per data set | Owner would have to apply and state the use |

### Inferences

- None of the finds in the first section comes with a clear grant of commercial use. Most simply say nothing, which is the same position as many sources already loaded.

### Gaps

- FCRA, GLBA and DPPA were not analysed again. Nothing recommended here is a consumer report or a motor vehicle file.

## Is there a directory of links for every county?

### Takeaway

Yes, NETR, for a person to click through. For machines, OpenAddresses is the best and cleanest.

### Cited Findings

| Directory | Coverage | Access | Use |
|---|---|---|---|
| [OpenAddresses](https://github.com/openaddresses/openaddresses) · `OPENED` | 2,023 US files with working layer links and field names | Free, CC0 list | Compare against our config every quarter |
| [NETR Online](https://publicrecords.netronline.com/) · `OPENED` (home and one Georgia county) | States and counties with assessor, treasurer and recorder links; a phone number where there is no site | robots.txt allows county pages with a 10 second delay; `/map`, `/parcel` and search are off limits. The terms of service link sits under `/user`, which robots.txt disallows, so it was **not read** | Hand look-ups for gap counties. About 3,100 pages at 10 seconds is some 9 hours; read the terms by hand first |
| MappingSupport list of ArcGIS servers · `OPENED` (see note) | 7,500+ server addresses, dated 2026-12-13 | Barred, as above | None |
| Regrid source list | Not reopened | n/a | Not checked |

**Note on MappingSupport.** The PDF was downloaded before its robots.txt had been read in full; only the comment lines at the top had been seen. The rules disallow that folder. The copy was deleted, and nothing in these notes comes from its server list.

### Inferences

- OpenAddresses lists 347 counties, in states with no statewide names, where we hold no county source: GA 61, IA 43, SD 35, KS 28, LA 24, CA 17, IL 17, PA 16, VA 15, AL 14, WA 14, KY 11, OR 11, MD 10, and fewer in MI, MO, SC, UT, NM, AK, NV and OK. Most have no owner field, but the county server behind each link is a good place to look for a second layer, as Boone IL shows.

### Gaps

- Kansas and Alabama links point to bare IP addresses that did not answer. Another network may reach them.
