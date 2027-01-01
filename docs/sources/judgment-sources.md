# Free bulk civil-judgment sources, all 50 states and DC

Researched 2026-11-21. These are sources of civil-case and judgment data that can be pulled
in bulk for free, with no scraping of search portals, no logins and no paywalls. PACER is
the only paid source allowed and is covered elsewhere (`judgments-liens.md`). These sources
are already loaded and are not repeated here: Hillsborough FL (civil cases, filings,
garnishment, Official Records index), NYC ACRIS, and federal courts through
PACER/CourtListener.

## How each claim was checked

| Tag | Meaning |
|---|---|
| **[LIVE]** | This session pulled the dataset's metadata and row counts from its API. The host is reachable from the session container. |
| **[SEARCH]** | Confirmed only from web-search snippets of the official page. The page was not fetched. |
| **[UNVERIFIED]** | From background knowledge, or the search did not settle it. Confirm before building. |

Several hosts refused connections from this container (proxy 403 or DNS failure):
`jpwebsite.harriscountytx.gov`, `jp.hctx.net`, `www.hcdistrictclerk.com`, `fcmcclerk.com`,
`www.broward.org`, `www.browardclerk.org`, `www.lakecountyclerkfl.gov`,
`www.miamidade.gov`, `www2.miamidadeclerk.gov`, `api.us.socrata.com` and
`catalog.data.gov`. Anything on those hosts is at best [SEARCH].

## Open-data catalogs searched (2026-12-23)

Socrata's national catalog (`api.us.socrata.com`: civil judgments, judgment liens, small claims,
court filings, foreclosures, tax warrants, lis pendens, mortgages) and ArcGIS Online (judgments,
foreclosures, lis pendens, recorded documents, tax liens; newest 50 per search). No court
judgment dataset beyond those already configured. New but only yearly or quarterly totals:
Cambridge MA `y82j-c2bw`, Colorado `chpv-m4xq` and `tn2f-pf3u`. data.gov's catalog API answered
404, so it was not searched.

## Main finding

No state publishes a free, statewide bulk file of civil court judgments. State court
systems either sell bulk data (MD, NJ, NC, WI, PA, AZ, MN, UT), require an application
under a data-dissemination rule (IN, WA, HI, AK, IL-Cook, KY), or forbid bulk download
outright (NM). County recorders that sell daily index files nearly always charge
(Miami-Dade, Lake FL, Palm Beach, Maricopa, Cook, Harris County Clerk, Tarrant).

The free bulk sources that do exist are:

1. **New York**, the richest state:
   - State tax and child-support warrants. These are filed with the Department of State and have had statewide lien effect since 2025-07-01.
   - NYC OATH/ECB docketed judgments with BBL.
   - NYC marshal evictions and HPD housing litigation.
2. **Pennsylvania (Allegheny County)** via WPRDC: 3.25M tax-lien docket records and 40.7k mortgage-foreclosure filings, both keyed to the parcel PIN, under a CC0 license.
3. **Connecticut** Secretary of the State lien filings. These include judgment liens on personal property and 222k municipal liens. The data is nightly and free.
4. **Texas (Harris County)** JP Public Data Extract: civil case extracts from all 16 justice courts, covering debt claims, evictions and small claims. Free status is [SEARCH/UNVERIFIED], and the host is blocked here.
5. **Florida (Broward)** Official Records FTP index. Free status is [UNVERIFIED], and the host is blocked here.
6. **Ohio (Franklin County Municipal Court)** eviction CSVs, built nightly. Evictions only.

### State-level judgment-lien filing systems (recorder side, part b)

| State | Statewide filing office | Free bulk? |
|---|---|---|
| **CT** | Secretary of the State: judgment lien certificate on personal property (CGS 52-355a) | **Yes [LIVE].** data.ct.gov `xfev-8smz`: 381 `JUDGMENT LIEN` filings, 453 `JUDGMENT - PERS` and 83 `JUDGMENT` descriptions. |
| **NY** | Department of State: state tax warrants and child-support warrants (Tax Law §6, from 2025-07-01). DTF says a warrant is equivalent to a civil judgment. | **Yes [LIVE].** data.ny.gov `v7ua-z23v` and `8pp4-isha`. |
| **CA** | Secretary of State: Notice of Judgment Lien JL1, personal property (CCP 697.510) | No. Search, certificates and paid bulk orders only [SEARCH; price UNVERIFIED]. |
| **FL** | Department of State Judgment Lien File, personal property (ss. 55.201–55.209) | No. Online search only. The Sunbiz daily and quarterly downloads carry federal liens, not judgment liens. Sunbiz SFTP uses published credentials, which counts as a login under the brief [SEARCH]. |
| **ME** | Secretary of State: judgment lien on personal property by financing-statement-style filing (14 MRSA §4651-A) | Not found free [UNVERIFIED]. |
| **GA** | GSCCCA statewide lien index (court judgment liens, fi.fas, lis pendens) run by the clerks, not the SOS | No. Online by subscription; free only at clerk terminals [SEARCH]. |
| **MN** | SOS central system holds tax liens, not judgment liens | Paid bulk, tax liens only [SEARCH]. |
| **CO, OR** | The SOS UCC systems hold IRS, hospital and statutory liens, not judgment liens | Free open data [LIVE], but no judgments in it. |

Every other state attaches judgments to real property by docketing or recording at the
county level: the clerk of court's judgment docket, or the recorder's abstract or
transcript of judgment. No free statewide index of those was found.

## Summary table

Verdict key:
- **FREE-BULK**: usable now.
- **PARTIAL**: free, but only part of the picture (one county, one case type, or liens close to judgments).
- **CANDIDATE**: probably free; confirm terms or reach the host first.
- **NONE**: nothing free in bulk.

| State | Best free bulk source | Coverage | Verdict |
|---|---|---|---|
| AL | None (Alacourt is a paid subscription; judgments recorded with probate) | — | NONE |
| AL | Judgments recorded with the judge of probate, checked 2026-12-23: Shelby is loaded (`al.shelby.recorder_index`). Baldwin is on PublicSearch (robots.txt, challenge page), Montgomery's site disallows us in robots.txt, Houston, Dale and Marshall use Ingenuity (terms ban automation), Mobile needs an account | — | NONE (five counties) |
| AK | None (CourtView search is closed by robots.txt, checked 2026-12-23; bulk at the administrative director's discretion, Admin R. 37.8) | — | NONE |
| AZ | None free. Maricopa Justice Courts monthly bulk is $33/month plus a dissemination agreement and insurance; Recorder bulk is $250/day | — | NONE (paid) |
| AZ | Pima County (checked 2026-12-23): the Consolidated Justice Court's case search has a reCAPTCHA; the Superior Court Clerk's public record search is closed by robots.txt | — | NONE |
| AR | Search ARCourts (`caseinfo.arcourts.gov/opad`, statewide, checked 2026-12-24): no login or CAPTCHA seen on the first page, robots.txt 404, but it searches by participant, not by date; the site bars commercial use that conflicts with Administrative Order 19, and bulk data takes a written application. No search was run | Statewide | HOLD (owner: terms) |
| AR | Washington County Circuit Clerk public records page (checked 2026-12-24): robots.txt disallows us or did not answer | — | NONE |
| AR | OPAD statewide case search (`caseinfo.arcourts.gov/opad`, Contexte JSON, checked 2026-12-22): cases by filing date and docket code (JUDGMENT-DEFAULT, CV FOREIGN JUDGMENT FILED...), parties with roles, no login or CAPTCHA. Its disclaimer bars commercial use "to the extent that it conflicts with" Administrative Order 19: owner's call | Arkansas circuit and district courts | HELD (owner) |
| CA | None. SOS JL1 judgment liens: paid bulk orders. Recorder abstracts: no open data found | — | NONE |
| CA | County court portals checked 2026-12-23: San Benito, Kings and El Dorado need a login; Lake has a CAPTCHA on case search; no case-search link found for Merced or Tuolumne | — | NONE |
| CA | San Joaquin County Superior Court (Journal Technologies eCourt portal, linked from sjcourts.org): the court's Terms of Use (effective 2026-04-09) bar "automated tools to scrape or download content in bulk without permission"; checked 2026-12-24 | — | NONE |
| CO | data.colorado.gov UCC filing data: IRS, hospital and statutory liens, no judgments | Statewide | PARTIAL (adjacent liens) |
| CO | Denver County Court (checked 2026-12-23): searches by case number or name only | — | NONE |
| CO | Denver County Court public portal (`public.denvercountycourt.org`, checked 2026-12-23): carries a CAPTCHA | — | NONE (CAPTCHA) |
| CT | data.ct.gov `xfev-8smz`: SOTS lien filings, including judgment liens on personal property and municipal liens | Statewide | FREE-BULK (small judgment slice) |
| CT | Judicial Branch civil and small-claims case look-up (`civilinquiry.jud.ct.gov`, `www.jud2.ct.gov`, checked 2026-12-23): robots.txt disallows all but the legal notice list | — | NONE (robots) |
| DE | CourtConnect (`courtconnect.courts.delaware.gov`, checked 2026-12-24): the civil cases of the Superior Court, Court of Common Pleas and Justice of the Peace Courts, with a separate search for judgments against a person or business. robots.txt 404, no login or CAPTCHA seen, but the disclaimer ends "Any commercial use of data obtained through the use of this site is strictly prohibited". No search was run | Statewide | HOLD (owner: terms) |
| DC | None (Recorder of Deeds search runs on a vendor site; Superior Court search only) | — | NONE |
| FL | **Broward County** daily Official Records index files (every recorded document's names and type, judgments included in the index if the type list has them, to be confirmed): free, on the county's file server, kept 7 to 10 days. The server takes a user name and password that the county prints on its own page; published credentials count as a login (Sunbiz ruling). The public search (`officialrecords.broward.org`) and `www.broward.org` disallow us in robots.txt; checked 2026-12-23 | Broward County | HOLD (owner) |
| GA | Augusta-Richmond County: Superior and State Court civil dockets (`cocaugustaga.com`, checked 2026-12-23): search by filing date in a guest session, no login or CAPTCHA, robots.txt 404. The disposition codes are not reliable (dismissed cases carry a judgment code); of 28 cases coded as decided in 2019 and 2024, 4 had a judgment on the docket, and no amounts or addresses are shown | Richmond County | Usable, not built: about 1,000 unpriced judgments in ten years (rough) |
| IL | judici.com (83 counties): robots.txt disallows /cases/ and /courts/cases/, where the case pages are; Will County (ipublic.il12th.org): its terms prohibit automated extraction and commercial use; Champaign, Madison, St. Clair and Sangamon counties (clericusmagnus.com, port 8443): not opened, because the cloud container reaches HTTPS on port 443 only (its proxy resets the connection; the counties did not refuse); try from another machine, reading robots.txt and terms first. St. Clair's terms are for "the private use of the public" and bar reselling or publishing the data; checked 2026-12-23, corrected 2026-12-24 | — | NOT REACHABLE FROM THE CLOUD (4 counties) |
| TX | Local Government Solutions portal (`public.lgsonlinesolutions.com`, 32 county clerks): robots.txt disallows all; checked 2026-12-23 | — | NONE (robots.txt) |
| GA | Superior and State Court clerks on "WebCaseManagement" (about 15 counties; Hall and Cherokee opened 2026-12-23): a search by filing date lists every case with its type, disposition date and code (`DEFJUD`, `JUDDEF`), but opening a case's docket answers 401 to a visitor without an account, so parties' addresses and amounts are not shown | — | NOT BUILT: no amounts |
| GA | Cobb State Court record search: its notice says the system is not for bulk downloads and that efforts to mine it are stopped; Macon-Bibb State Court search: runs on an API key; checked 2026-12-23 | — | NOT BUILT: not allowed |
| FL | Broward Official Records (checked 2026-12-23): robots.txt has 31 `Disallow: /` lines and the AcclaimWeb search answers a Cloudflare "Attention Required" challenge (HTTP 403); no free FTP index was found | Broward | OUT |
| GA | None (GSCCCA lien index is a subscription) | — | NONE |
| GA | Cobb County State Court record search (checked 2026-12-23): no login, but the site says it is not for bulk downloads | Cobb County | NONE (terms) |
| GA | Houston County superior, state and magistrate courts on Benchmark (`court.houstoncountyga.gov`, checked 2026-12-23): search by filing date, but a reCAPTCHA box on the form | — | NONE (CAPTCHA) |
| HI | None (the case search needs a login, checked 2026-12-23; bulk at the administrative director's discretion, Rule 10.17) | — | NONE |
| HI | RICO quarterly lists of unlicensed-activity judgments (`cca.hawaii.gov/rico/judgments`, checked 2026-12-23): fines and court judgments with respondent, date and amount, but the State terms the page links to bar automated access and commercial use without a written agreement | Statewide | NONE (terms) |
| ID | None (the state portal refused or did not answer automated requests, checked 2026-12-23) | — | NONE |
| IL | None. Cook County Clerk transfer data costs $400/year; Circuit Court bulk needs the Chief Judge's approval | — | NONE |
| IL | Sangamon County Circuit Clerk (Springfield; `records.sangamoncountycircuitclerk.org`): the site answered 504, robots.txt included, on 2026-12-24 (01:45 and 02:50 UTC); try again, reading the terms its first page asks to accept | Sangamon County | CANDIDATE |
| IN | **Hamilton County Clerk** weekly judgment books (`in.hamilton.judgment_dockets`): PDFs with text from July 2015 on, debtor, creditor, amount and address | Hamilton County | **FREE-BULK** (built) |
| IN | Statewide: none free. Bulk by application under Admin. Rule 9 / Access Rule 5; fees possible; no redistribution | — | NONE (application) |
| IN | Statewide judgment book index (`public.courts.in.gov/JB`, checked 2026-12-23): weekly, quarterly and annual index files for every court on Odyssey, with debtor, address, creditor and dates (no amount), free to the public. The Online Services Terms of Use (`in.gov/courts/policies/tou`) ban robots, automated collection, aggregation and any software but a web browser | Statewide | NONE (terms; bulk by application) |
| IA | None free in bulk. Iowa Courts Online (checked 2026-12-23): the statewide case search is free without an account; the search by case type, judgment/lien and lis pendens needs a paid subscription (at most 1,000 searches a day). The free search form was not read (it came back empty) | — | NONE (paid: statewide judgment/lien search) |
| KS | None. The statewide case search has a CAPTCHA and robots.txt disallows us (checked 2026-12-23) | — | NONE |
| KS | Department of Revenue tax warrant list (checked 2026-12-24): the old search pages answer 404, and the Department now sends people to the court case search above | — | NONE |
| KY | None. Supreme Court Order 2026-30 calls commercial use inconsistent with the courts' public mission | — | NONE |
| LA | None for judgments (NOLA open data has code-enforcement hearings) | — | NONE |
| LA | Shreveport City Court (Caddo Parish; civil up to $35,000): its records link is a Tyler portal on `tylertech.cloud`, not opened. Baton Rouge City Court (`brcc.brgov.com`, "Civil Case Status Filed By Attorney"): the server did not answer (503, robots.txt included); try again; checked 2026-12-24 | — | NONE |
| ME | None verified (SOS personal-property judgment liens exist) | — | NONE |
| MD | None loaded. The Judiciary's statewide Judgment and Liens Search (`jportal.mdcourts.gov/judgment`, checked 2026-12-23) searches by county and filing date with no login or CAPTCHA and has no robots.txt, but its terms page answers 403 to automated visitors, so the terms are unread and no search was run. District Court civil-judgment bulk costs $2,775 up front plus $500 per update | Statewide | HOLD (owner: terms) |
| MA | None. The Trial Court's eServices search (`masscourts.org`, statewide, checked 2026-12-23) answers with a browser challenge and asks crawlers to wait 60 seconds between requests; the Trial Court otherwise publishes only aggregate eviction reports (PDF and Tableau) | — | NONE |
| MI | None. The statewide case search (`micourt.courts.michigan.gov`, checked 2026-12-23) opens without an account, but its script asks for an hCaptcha token with every search | — | NONE (CAPTCHA) |
| MI | County circuit courts with their own systems (checked 2026-12-23): Wayne (Detroit; `cmspublic.3rdcc.org`) and Washtenaw (`tcweb.ewashtenaw.org`), both Odyssey Public Access, put a CAPTCHA on the search form once a location is chosen; the Macomb and Kent county sites refuse our reader | — | NONE (CAPTCHA; refused) |
| MN | None. Court bulk extracts and SOS lien bulk are both paid | — | NONE (paid) |
| MN | Minnesota Court Records Online judgment search (`publicaccess.courts.state.mn.us`, statewide, checked 2026-12-23): by debtor name, with amounts and satisfactions; the terms ban data mining, bots and commercial use | Statewide | NONE (terms) |
| MS | None found free (checked 2026-12-23): judgment rolls are kept by each circuit clerk. The Harrison and Jones county sites answer 403, Hinds disallows its search in robots.txt, and Tippah, Lowndes and DeSoto are described as subscriptions (third-party listings; not opened) | — | NONE |
| MS | Judgment rolls of Jones, Lafayette, Marion and Pike counties on Delta Computer Systems (searchable by enrollment date, no login): its terms of use bar automated access without written permission; checked 2026-12-23 | — | NONE (terms) |
| MO | None. Case.net's robots.txt says automated querying is prohibited, and it uses reCAPTCHA. The Department of Revenue's tax lien search also requires a CAPTCHA; checked 2026-12-23 | — | NONE |
| MT | None. The two state portals (`dcportal`, `coljportal.pubcourts.mt.gov`, checked 2026-12-23) are, by the courts' access rules, an index of case number, type, parties and court, searched by court, name or number: no filing-date search and no amounts | — | NONE |
| NE | None free. The JUSTICE one-time trial court search costs $17 and its terms bar redistribution (checked 2026-12-23) | — | NONE (paid) |
| NV | Clark County justice courts of Henderson, North Las Vegas, Boulder, Bunkerville, Goodsprings, Laughlin, Mesquite, Moapa, Moapa Valley and Searchlight (`cvpublicaccess.clarkcountynv.gov`, CourtView, checked 2026-12-23): civil cases by filing day, no login or CAPTCHA; case pages print the judgment's amount, fees, costs, balance, type, date and the parties it is for and against, and the address the summons was served at. North Las Vegas shows only the parties and the disposition ("DEFAULT JUDGMENT FOR PLAINTIFF", dated): no amount, no address. Cases back to at least March 2017. Evictions are not asked for. **Built** as `nv.clark.justice_civil_judgments` (`nv_clark_justice.py`) | Clark County outside Las Vegas township | FREE |
| NV | Las Vegas Justice Court (`lvjcpa.clarkcountynv.gov`, checked 2026-12-23): the civil search form requires a CAPTCHA | — | NONE (CAPTCHA) |
| NV | Washoe County (checked 2026-12-23): the Reno and Sparks justice courts' case search (`justicecourts.washoecounty.gov`) answers 403 to our requests; the Second Judicial District Court's (`www.washoecourts.com/Cases/Search`) carries a CAPTCHA | — | NONE (refused; CAPTCHA) |
| NH | None. The state courts' portal (`odypa.nhecourt.us`): robots.txt refused or did not answer (checked 2026-12-23) | — | NONE |
| NJ | None free. The public judgment search sits behind a bot challenge (checked 2026-12-23). Civil Judgment and Order Docket bulk reports are sold | — | NONE (paid) |
| NM | None. Bulk download is prohibited by Supreme Court Orders 10-8500 and 13-8500 | — | NONE |
| NY | data.ny.gov tax and child-support warrants; data.cityofnewyork.us OATH docketed judgments, Evictions, HPD Housing Litigations (ACRIS already loaded) | Statewide (warrants), NYC | **FREE-BULK** |
| NY | **Westchester County Clerk** judgment docket (`ny.westchester.civil_judgments`, built 2026-12-23): Westchester Records Online, Legal Records search, no account. Every civil money judgment docketed since at least 2016 and every transcript from another court, by file date, with both sides' names and addresses, amount and satisfactions; four full sample days from 2016 to 2022 kept 33, 45, 3 and 18. Criminal fines, Family Court and state tax warrants are left out | Westchester County (about 1 million people) | **FREE-BULK (built)** |
| NY | **Westchester County Clerk** notices of pendency (`ny.westchester.notices_of_pendency`, `src/equity/adapters/ny/westchester_pendency.py`, built 2026-12-23): the same search, one request per week of filings, about 26-43 notices a week on the weeks sampled, with plaintiff, defendants, town and cancellation date (no property address, no amount). Only notices filed by organizations are kept; about 8 in 100 are filed by private people (divorces, partitions) and are only counted | Westchester County | **FREE-BULK** (by week; foreclosures, not judgments) |
| NY | Rockland County Clerk (checked 2026-12-23): the site refuses automated visitors (403). Monroe County needs a registration | — | NONE |
| NY | County clerks on **SearchIQS** (Oneida, Saratoga, Chautauqua and others; checked 2026-12-23): robots.txt disallows us. Erie and Dutchess clerks are already loaded as recorder indexes (`ny.erie.clerk_index`, `ny.dutchess.clerk_index`) | — | NONE (robots) |
| NY | Wayne County Clerk (Tyler Self-Service, checked 2026-12-23): the free search takes a name only; searching by date needs the $30 a month plan. Its server leaves out its intermediate certificate, which can be fetched from the issuer. Queens County Clerk (robots.txt 403), Nassau (robots.txt), Onondaga and Cattaraugus (Cott, CAPTCHA) | — | NONE |
| NY | Department of Labor wage theft dashboard (`dol.ny.gov/wage-theft-dashboard`, checked 2026-12-23): wage judgments by employer and year, shown only through Tableau Public. No download on the page; Tableau's terms could not be read (403), so nothing was fetched from it | Statewide | HELD (terms unread) |
| NY | Westfair Business Journal weekly legal records (Westchester, Hudson Valley; checked 2026-12-23): judgments, deeds and liens, for subscribers only | — | NONE (paid) |
| NY | State court system county clerk search (`iapps.courts.state.ny.us/webccos`, checked 2026-12-24): robots.txt answers 403 | — | NONE (robots) |
| NC | None free. NCAOC extracts are paid and need a $5,000 bond | — | NONE (paid) |
| ND | Statewide public search (`publicsearch.ndcourts.gov`, Odyssey Public Access with a Judgments Search; checked 2026-12-23): no login, but the search form has a CAPTCHA, and Administrative Rule 41 sends bulk requests to the state court administrator (the paid file below). No search was run | Statewide | NONE |
| ND | Court System bulk data (checked 2026-12-23): weekly CSVs of every public case since the early 1990s. The civil file has creditor, debtor, judgment amount, current amount due, interest rate, docketed, renewed, satisfied, vacated and bankruptcy dates, and addresses. $4,200 a year, a signed agreement and a $1M/$2M insurance certificate; no bulk resale and no "commercial solicitation of individuals" ([information](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf)) | Statewide | PAID (best value seen) |
| OH | Franklin County Municipal Court eviction CSVs (nightly) | Franklin County Municipal Court | PARTIAL (evictions) |
| OH | **Twelve courts on CaseLook v3** (`oh.sandusky.judgment_liens`, `oh.{sandusky,noble}.county_civil_judgments`, `oh.{perrysburg,coshocton,rocky_river,cambridge,lebanon,gallipolis,hillsboro,portsmouth,south_euclid}.municipal_civil_judgments`; `src/equity/adapters/caselook_courts.py`, built 2026-12-23): no account, search by filing day. The two Common Pleas courts give certificates of judgment (liens on land in the county), the others civil and small-claims judgments, with both sides' names and addresses, amount, interest and satisfaction. On the days sampled: Rocky River 10-23 rows a day (two or more rows per case), Perrysburg 2-8, Sandusky certificates 0-27 rows | Sandusky, Crawford, Noble counties; Perrysburg, Coshocton, Rocky River, Cambridge, Lebanon, Gallipolis, Hillsboro, Portsmouth, South Euclid | **FREE-BULK** (by day) |
| OH | **Butler County Area Courts 1-3** on the older CaseLook (`oh.butler_area{1,2,3}.county_civil_judgments`; `src/equity/adapters/caselook_forms.py`, built 2026-12-23): no account or CAPTCHA, search by filing day. Civil and small-claims judgments with both sides' names and addresses, amount to the cent, interest and satisfaction. On the days sampled: 1-5 civil cases a day per court. The list also names criminal and traffic cases; those are never opened or kept | Butler County (part-time county courts) | **FREE-BULK** (by day) |
| OH | **Certificates of judgment at five county clerks** (`oh.{allen,auglaize,meigs,washington}.judgment_liens`, `courtview_eservices.py`; `oh.crawford.judgment_liens`, `caselook.py`; built 2026-12-22 in PR 282): details in vendor-platforms.md | Allen, Auglaize, Meigs, Washington, Crawford | **FREE-BULK** (by day) |
| OH | **Auglaize County Municipal Court on CourtView eServices** (`oh.auglaize.municipal_civil_judgments`; `src/equity/adapters/courtview_municipal.py`, built 2026-12-23): civil and small-claims judgments with amount, costs, type, who owes whom and satisfactions; no account; the portal's settings say its CAPTCHA is off, which the adapter checks in every session | Auglaize County | **FREE-BULK** (by day) |
| OH | Hardin (hCaptcha), Fayette, Monroe, Trumbull Central, Fairfield Municipal and Bryan (CAPTCHA) on CaseLook; checked 2026-12-23 | — | NONE (CAPTCHA) |
| OH | Darke, Morrow, Athens and Lawrence counties (robots.txt disallows all), Seneca County (older CaseLook with an image CAPTCHA); Williams and Jefferson counties (no court search linked from the county page); Jackson County (no answer); checked 2026-12-23 | — | NONE |
| OH | Defiance County (robots.txt disallows all), Fulton County (older CaseLook with reCAPTCHA), Portage and Lake counties (challenge page), Erie and Richland counties (robots.txt names our crawler), Ashland County (robots.txt disallows all), Ashtabula County and `waynecourts.org` (no usable answer; Wayne's cases are on Benchmark, below); checked 2026-12-23 | — | NONE |
| OH | **Hancock County Clerk of Courts on CourtView eServices** (`oh.hancock.judgment_liens`; `courtview_eservices.py`, built 2026-12-23): certificates of judgment and state tax liens by the day filed, with creditor, debtor, addresses and release date; amount, rate and rendering date only for the county's own common pleas judgments. An earlier note here said the search asks for a reCAPTCHA: the script can show one, but the portal's settings (`api/portal/PUBLIC`, `recaptchaInd`) say it is off, and the search opens without one | Hancock County | **FREE-BULK** (by day) |
| OH | Delaware County (CAPTCHA), Lorain and Mahoning counties (robots.txt disallows all), Medina and Union counties (403); checked 2026-12-23 | — | NONE |
| OH | Montgomery County (`pro.mcohio.org`) and Cuyahoga County (`cpdocket.cp.cuyahogacounty.gov`): CAPTCHA; Franklin County (`fcdcfcjs.co.franklin.oh.us`): robots.txt answers 403. All three say the site is not a source for bulk downloads; checked 2026-12-23 | — | NONE |
| OH | Shelby County (`search.shelbyco.net`: robots.txt disallows all) and Guernsey County (403), both with judgment liens; checked 2026-12-23 | — | NONE |
| OH | Hocking County (robots.txt disallows all), Adams County (CAPTCHA), Ottawa County (no answer); checked 2026-12-23 | — | NONE |
| OH | **Columbiana, Warren and Wayne counties on Benchmark** (Pioneer Technology Group; `benchmark_courts.py`, built 2026-12-23), by filing day, 10 years: certificates of judgment (`oh.columbiana.judgment_liens` with addresses, `oh.warren.judgment_liens` about 9,000 a year, no addresses; `oh.wayne.judgment_liens` with addresses, mostly state tax liens; neither prints an amount; releases dated), and municipal or county court civil judgments (`oh.columbiana.municipal_civil_judgments`, `oh.wayne.municipal_civil_judgments`, `oh.warren.county_civil_judgments`). In 240 sampled civil cases 108 had a judgment and 15 of those printed its amount (Warren none); the rest keep the amount claimed when the docket gives it. No CAPTCHA, account or fee; robots.txt 404. Wayne's common pleas civil cases are on the same site and not built: of 32 cases sampled from 2017 to 2025, 10 had a judgment granted, many of them foreclosures, and 1 stated an amount; its certificates of judgment are already loaded | 3 counties, 5 courts | **FREE-BULK** (by day) |
| OH | Hamilton County Clerk (Cincinnati, `www.courtclerk.org`, checked 2026-12-23): certified judgments (liens) can be searched by debtor name or case, but the form has a Turnstile check and robots.txt disallows `/data/`, where the results are | — | NONE (CAPTCHA; robots.txt) |
| FL | Benchmark sites checked again 2026-12-23: St. Lucie (picture CAPTCHA), Bay (now `court.bayclerk.app`, robots.txt disallows all), Martin, Charlotte, Osceola and Clay (reCAPTCHA box on the form); Okaloosa, Palm Beach, Duval, Lake and Orange clerks (reCAPTCHA), Flagler (challenge page), Leon (robots.txt answers 403), Indian River (robots.txt names our crawler) | — | NONE |
| OH | Dayton Municipal Court (`clerkofcourt.daytonohio.gov/PA`, checked 2026-12-23): civil search by date, but the terms ban data mining and automated scraping | Dayton | NONE (terms) |
| OH | Toledo Municipal (terms ban robots and data mining), Cleveland and Akron Municipal (Tyler cloud portals answer 403), Canton Municipal (CAPTCHA); checked 2026-12-23 | — | NONE |
| OH | Summit County Clerk records search (`clerk.summitoh.net/RecordsSearch`, checked 2026-12-23): the disclaimer bars commercial use without the clerk's written consent | Summit County | HOLD (owner) |
| OH | Other CaseLook v3 courts (checked 2026-12-23): Mason, Vinton County, Miamisburg, Celina, Barberton, Washington Court House and Harrison County show reCAPTCHA; Cleveland Heights a challenge page; Bellevue, Muskingum County, Wadsworth and Zanesville did not answer with a search page (try again later); Hamilton city and Lyndhurst have no date search; Lakewood and Middletown refuse in robots.txt; Sylvania lists its cases but every case page says the record cannot be found (tried three times, last on 2026-12-24); Columbiana 1503 and Crawford 1703 are probate courts (not read) | — | NONE |
| OH | Common pleas or county courts of Perry, Pike, Noble (common pleas) and Clinton counties on the older CaseLook: an image CAPTCHA on the search form. Clark and Miami counties (CourtView eServices): robots.txt disallows all; checked 2026-12-23 | — | NONE (CAPTCHA) |
| OH | Older Henschen sites (`recordSearch.php`: Brown, Clinton, Wyandot and others) show an image CAPTCHA; Fairfield County Municipal and Bryan use the same version; eServices sites in Knox (CAPTCHA), Lake (challenge page), Stow, Elyria, Geauga, Girard, Logan, Tuscarawas, Fairfield and Pickaway (robots.txt); Lorain County clerk (robots.txt disallows all); Stark and Butler county clerks (robots.txt answers 403); checked 2026-12-23 | — | NONE |
| OH | Lucas County General Division (checked 2026-12-23): moved in January 2026 to a system that needs an account | — | NONE (login) |
| OH | Checked 2026-12-23: Darke and Huron counties (picture CAPTCHA), Hocking, Jackson, Mahoning, Erie, Muskingum and Butler county clerks (robots.txt), Monroe County Court (CAPTCHA). Sylvania Municipal Court has no CAPTCHA and lists civil cases by filing date, but every case page answers that the case was not found. Zanesville Municipal Court's search button is a reCAPTCHA without a key | — | NONE (Zanesville: HOLD, owner) |
| OH | Benchmark courts checked 2026-12-23: Willoughby Municipal (picture CAPTCHA on the form), Medina Municipal (reCAPTCHA box), Mansfield Municipal (`benchmark.mansfieldcity.com` shows an empty server page) | — | NONE (CAPTCHA) |
| OH | Vandalia (`docket.vandaliaohio.org`) and Marysville (`court.marysvilleohio.org`) municipal courts, older CaseLook: an image CAPTCHA on the search form; Defiance Municipal (`www.defiancemunicipalcourt.com`): its certificate does not verify; checked 2026-12-24 | — | NONE (CAPTCHA) |
| FL | Seminole civil search (robots.txt), Polk (terms ban programmatic downloads), Sarasota (reCAPTCHA behind the anonymous access page), Lake and Alachua (CAPTCHA), Brevard court search (robots.txt), Lee (403); checked 2026-12-23. The Civitek site of 33 smaller counties has Turnstile | — | NONE |
| FL | Benchmark sites of St. Lucie, Bay and Martin (CAPTCHA) and Escambia (robots.txt), checked 2026-12-23 | — | NONE |
| FL | **Volusia County Clerk** Official Records (`fl.volusia.recorder_index`, built 2026-12-23): recorded judgments with a business as creditor, no amount; judgments load before liens and land records. The separate court case search (`ccms.clerk.org`) has a CAPTCHA. Gadsden County held for the owner: its pages carry a Cloudflare background script | `equity.adapters.fl.volusia_or` | **BUILT** |
| FL | Official Records sites (checked 2026-12-23): robots.txt bars us at Alachua, Collier, Pinellas, Levy, Union, Flagler, Lake, Charlotte, Taylor, Seminole, Leon and the shared MyFloridaCounty site (22 counties), and answers 403 at Manatee; Marion (reCAPTCHA after five searches), Miami-Dade (Turnstile), Orange (reCAPTCHA, and its disclaimer bars automated tools). Pasco is open, but its terms bar reproducing the data (`vendor-platforms.md`) | — | NONE (Pasco: HOLD, owner) |
| OK | None (OSCN is case-by-case; 2009 directive restricts bulk; ODCR has a CAPTCHA and robots.txt disallows us, checked 2026-12-23) | — | NONE |
| OR | data.oregon.gov monthly UCC list: IRS liens only | Statewide | PARTIAL (adjacent liens) |
| OR | OECI statewide case search needs a paid OJCIN login; without one only court calendars show; checked 2026-12-23 | — | NONE (paid) |
| PA | Lackawanna County (Scranton): Clerk of Judicial Records judgment index on INFOCON (`www.lpa-homes.org`, checked 2026-12-23): judgments and state and federal tax liens by entry date, with debtors, creditor, amount, and whether satisfied or vacated; no street addresses (none of 29 debtors sampled); no login or CAPTCHA, robots.txt 404 | Lackawanna County | FREE-BULK, built (`infocon_prothonotary`) |
| PA | data.wprdc.org Allegheny tax liens and mortgage foreclosures (Philadelphia RTT already loaded) | Allegheny County | FREE-BULK (lien and foreclosure dockets) |
| PA | County prothonotaries on **CountySuite** (`countysuite.py`; one county per `config/courts_state/pa.<county>.civil_judgments.yaml`): judgments, district justice transcripts, tax and municipal liens by case opening day, with parties, amounts and dispositions. Butler, Dauphin, Lancaster, York; added 2026-12-23: **Indiana**, **Lycoming** (public case search) and **Centre**, **Lebanon** (the vendor's older civil portal). Criminal costs (clerk of courts, probation) and domestic relations are left out | 8 counties | **BUILT** |
| PA | Delaware County (`delcopublicaccess.co.delaware.pa.us`, checked 2026-12-23): a public JSON API with a judgments tab. The API host answers robots.txt with HTTP 500 ("No endpoint GET /robots.txt"), which the adapter rules read as a disallow; not called | Delaware County | HOLD (owner) |
| PA | Erie County (`courtpro.eriecountypa.gov`, checked 2026-12-23): anonymous search by day, robots.txt 404; the case page names the parties, type, date and status, but no amount before 2026 (0 of 10 cases sampled from 2018-2025) | Erie County | PARKED (no amounts) |
| PA | Philadelphia Common Pleas civil dockets (`fjdefile.phila.gov`, checked 2026-12-23): CAPTCHA, and the disclaimer bars commercial use | — | NONE |
| PA | Perry County Prothonotary (`perryco.org`, checked 2026-12-23): a weekly PDF of civil judgments, linked from the county page to one Google Drive file; Drive's robots.txt disallows downloads | Perry County | HOLD (robots; the county could send the file) |
| PA | Monroe County (C-Track, `public-prod.43rdjdpacivilcms.us`, linked from the county page as a public user search with a judgment index; checked 2026-12-23 08:40 UTC): the portal answered 502, robots.txt included; try again. Tried 2026-12-24 01:09 UTC: its robots.txt still gives no permission. The terms are a notice of accuracy | Monroe County | CANDIDATE |
| PA | Bucks, Crawford and Schuylkill counties (robots.txt disallows all), Montgomery County (CAPTCHA before the search), Clearfield and Westmoreland counties, Berks, Cambria and Elk counties (no answer or a server error, robots.txt included; try again); checked 2026-12-23, Cambria again 2026-12-24 | — | NONE |
| PA | Snyder County (checked 2026-12-23): needs an account | — | NONE (login) |
| PA | County legal journals on `palegalads.org` (newest issue of 20 counties read 2026-12-23): Susquehanna prints deeds and mortgages, Pike civil suits filed, deeds and mortgages; no judgment list found in the section headings of Adams, Allegheny, Bucks, Chester, Delaware, Fayette, Franklin, Jefferson, Lawrence, Lehigh, Luzerne, Mercer, Monroe, Northumberland, Schuylkill, Somerset, Washington or Westmoreland. Crawford and Erie issues link no PDF. Montgomery and Wayne, which do print judgments, are being built separately | — | NONE (20 counties) |
| RI | None. The statewide portal answers 403 (checked 2026-12-23) | — | NONE |
| SC | None. sccourts.org robots.txt disallows the case search (checked 2026-12-23) | — | NONE |
| SC | Counties that host their own copy of the Public Index (checked 2026-12-23): Greenville (robots.txt disallows `/SCJD/PublicIndex/`), Lexington (robots.txt names our crawler), Dorchester (403), Charleston (answers robots.txt with a page that prints the visitor's address, not a robots file); Richland, Horry, York, Spartanburg, Berkeley and Florence did not answer at the addresses tried | — | NONE |
| SD | None free. The UJS Civil Judgment Query (`ujsjudgmentquery.sd.gov`, statewide, by name and date) is pay as you go behind a login (checked 2026-12-23) | — | NONE (paid) |
| TN | None (Shelby Register is search only) | — | NONE |
| TN | Shelby County (Memphis) General Sessions civil, Circuit and Chancery court searches (`gscivildata`, `circuitdata`, `chancerydata.shelbycountytn.gov`, checked 2026-12-23): robots.txt allows everyone but names our crawler among those it disallows. Not opened | Shelby County | HOLD (robots; owner may ask the clerks) |
| TN | About 65 counties on `tncrtinfo.com`: robots.txt disallows all, and the search has a Turnstile check; checked 2026-12-23 | — | NONE (robots.txt) |
| TX | Harris County JP Public Data Extract, civil (`tx.harris.jp.civil_judgments`) | Harris County justice courts | **FREE-BULK** (built) |
| TX | County-hosted **Odyssey Public Access** portals (checked 2026-12-22): anonymous civil search by filing day, then one page per case with parties, dispositions and events. **Denton** justice courts (`tx.denton.jp_civil_judgments`): amount, awarded to and against. **Denton** county courts at law (`tx.denton.county_civil_judgments`): kind and date only. **Travis** justice courts (`tx.travis.jp_civil_judgments`): the same plus mailing addresses. **Montgomery** district courts (`tx.montgomery.district_civil_judgments`): mailing addresses, judgment kind and date, an amount now and then. **Wise** justice, county and district courts (`tx.wise.civil_judgments`): kind and date only. A day is read 150 days after filing. Other hosts: `vendor-platforms.md` | Denton, Montgomery, Travis and Wise counties | BUILT |
| TX | Checked 2026-12-23: Crane, Guadalupe and Comal counties need an account; the Ellis County guest search gives property records by name only | — | NONE (login) |
| TX | **Monthly court activity reports with every case listed** (Gov't Code 71.035; `tx/oca_reports.py`, one form for every county): default, agreed, summary and final judgments with case number, parties and date, **no amount or address**. **Dallas** County Courts at Law (`tx.dallas.county_civil_judgments`, monthly PDFs from March 2025; the December 2025 file answers 403 and is not read), **Tarrant** County Courts at Law (`tx.tarrant.county_civil_judgments`, September 2026 only: later reports give totals only), **Angelina** district courts (`tx.angelina.district_civil_judgments`, seven months found published), **Calhoun** district courts (`tx.calhoun.district_civil_judgments`, 25 months from September 2024, 68 judgments; March and April 2025 and the months checked before September 2024 are scanned images). A report whose rows do not match its printed counts is refused. Not read: Montgomery (its site `mctx.org` disallows us in robots.txt; loaded from Odyssey) and every county's HB 1182 report (totals only) | Dallas, Tarrant, Angelina, Calhoun counties | **FREE-BULK** (built) |
| TX | Eastland County monthly court reports (`eastlandcounty.gov` archive, checked 2026-12-23): the one opened (September 2020) is a scanned form of totals, not a list of cases | — | NONE |
| TX | More monthly court reports (checked 2026-12-24): Cameron and Hutchinson County district courts publish the form of totals, no cases. Tom Green County (San Angelo): the clerk's report page answers 403 and the older report files are gone (404); its case search is on `tylertech.cloud`. Nacogdoches County: a news site posts the district clerk's weekly docket and new-filing PDFs, whose page names no judgments (PDF not opened) | — | NONE |
| TX | Wheeler County District Clerk monthly reports (`wheelercounty.texas.gov`, 2024-2026, two opened 2026-12-24): lists of attorney appointments and fees, no civil cases | — | NONE |
| TX | Grayson County (Sherman) judicial records search (`judicialsearch.co.grayson.tx.us:8443`, linked from the county page; the page looks like Odyssey Public Access, which `odyssey_public_access.py` reads): on port 8443, which the cloud container cannot reach, so robots.txt, terms and case pages are unread. The newer portal (`ejportal.co.grayson.tx.us`) answers 403; checked 2026-12-24 | Grayson County | NOT REACHABLE FROM THE CLOUD |
| TX | Collin County case search (`apps.collincountytx.gov/cccasesearch`): robots.txt answers 403; Brazos County: its search is on `tylertech.cloud`; Lubbock County: a registration; checked 2026-12-24 | — | NONE |
| VT | None. The statewide portal answers 403 (checked 2026-12-23) | — | NONE |
| VA | None. The General District Court search has a CAPTCHA; virginiacourtdata.org gives the public only files without names or case numbers, last updated 2025-04 (checked 2026-12-23) | — | NONE |
| WA | Nothing beyond the statewide Judgment Search. AOC data dissemination charges fees; JIS-Link is paid; King County Recorder (`recordsearch.kingcounty.gov/LandmarkWeb`, checked 2026-12-24): its disclaimer bans high-volume automated queries and mass downloading of the index | — | NONE |
| WA | Snohomish County daily Judgment Audit Report PDFs (checked 2026-12-23): text PDFs, robots.txt allows them at 10 s, back to about 2024; no amounts, and 9 of 10 cases in the sampled report are criminal sentences | Snohomish County | PARKED |
| WA | Franklin County Clerk posts the same Judgment Audit Report (`clerk.co.franklin.wa.us`, checked 2026-12-23): the folder listing answers 403 and a report from April 2025 is already gone; search results show criminal sentences, tax warrants and civil judgments, no amounts | Franklin County | PARKED |
| WA | Clark County Superior Court new case list (`www2.clark.wa.gov`, `newcase.TXT`, checked 2026-12-24): one day of new filings with parties and case type, replaced daily; no judgments or amounts, and it also names criminal, juvenile and family cases | — | NONE |
| WV | Judgments recorded with 33 county clerks (`wv.<county>.recorder_index`), 157,745 since December 2016, each labelled by its exact type (`config/judgment_classes.yaml`); 77,898 are unclear because the clerk's index does not say. No court search (see `wv-state-federal.md`) | 33 counties | **FREE** (built) |
| WI | None free. The statewide court site (`wcca.wicourts.gov`, checked 2026-12-23) has a docketed civil judgment report by county and docket date, seven days at a time, but its form requires a CAPTCHA that the site says is there against harvesting. The court sells a REST subscription for automated use | Statewide | NONE (paid) |
| WI | Department of Revenue delinquent taxpayer list (over $5,000, sec. 73.03(62), Wis. Stats.): 19,349 taxpayers with name, address, amount and tax type when checked 2026-12-23. The list loads from `ww2.revenue.wi.gov`, whose robots.txt disallows it, and the site is offered for noncommercial use | Statewide | NONE (robots; ask for the file) |
| TX | Harris County JP Public Data Extract (civil and eviction): built as `tx.harris.jp.civil_judgments` (src/equity/adapters/tx/harris_jp.py) | Harris County justice courts | BUILT |
| TX | Williamson County **Odyssey Public Access** (`judicialrecords.wilco.org`, checked 2026-12-22): anonymous civil search by filing day at JP1-JP4 (about 630 civil cases a week), then each case page: parties and roles, dispositions with "Judgment of $", "Awarded To" and "Awarded Against", and events (Release of Judgment). Built as `tx.williamson.jp_civil_judgments` (debt claims, small claims, evictions; a day is read 150 days after filing). The County Clerk, County Court at Law and District Clerk locations answer 0 cases to a civil filed-date search, so county and district court judgments are not read | Williamson County justice courts | BUILT |
| UT | District court **weekly Judgments Report** CSV (`legacy.utcourts.gov/records/weeklyreports/`, checked 2026-12-22): location, case type and number, judgment date and code, party names and codes; about 4,900 rows a week; no amount or address; only the two latest weeks are posted. Built as `ut.courts.weekly_judgments` (civil money case types only; criminal, family, probate, evictions and Workforce Services liens dropped; no debtor named because the judgment codes are unpublished). **Run it at least every two weeks.** Xchange (amounts) is a subscription | Utah district courts | BUILT |
| UT | District court **judgment documents** (`legacy.utcourts.gov/judgments/`, checked 2026-12-24): a zip per court day of the signed judgments, satisfactions and orders as PDFs, about six months posted, Second (Davis, Morgan, Weber), Third and Fourth Districts; free, no login. Built and stored as `ut.courts.judgment_documents`; the matcher reads its satisfaction and renewal papers (`claim_events.PAPER_EVENTS`): parties, amount, date (civil and debt cases; evictions, domestic and tax papers dropped). A judgment is a lien on land only once recorded with the county recorder, which the papers do not show. **The weekly poll reads the last 10 days: after a longer gap, load the missing zips by file.** Xchange is a subscription | 9 counties | BUILT |
| VT | None [UNVERIFIED] | — | NONE |
| VA | None (OES publishes aggregate caseload statistics; GDC search only) | — | NONE |
| WA | Statewide superior court **Judgment Search** (Tyler Odyssey, `prdodypub.courts.wa.gov`, checked 2026-12-22): anonymous JSON search by day signed, 2.57M judgments from 37 counties (not King or Pierce) with county, case number, type, status, total awarded and debtors; the per-judgment detail adds creditors, status date, fees with interest and a parcel number on property awards. Built as `wa.courts.superior_judgments`, held (`enabled: false`) until the owner rules on the JIS Data Dissemination Policy (bulk by contract, no commercial solicitation). Also: Snohomish daily Judgment Audit PDFs (no amount). Bulk from the AOC is by paid dissemination agreement; JIS-Link is paid | Washington superior courts | BUILT, HELD |
| WV | None (see `wv-state-federal.md`) | — | NONE |
| WI | None. WCCA REST interface is a paid subscription | — | NONE (paid) |
| WY | None [UNVERIFIED] | — | NONE |
| WY | Uinta and Hot Springs county recording searches (checked 2026-12-23): a type-the-code CAPTCHA | — | NONE (CAPTCHA) |

## Federal: full party names for the FJC IDB judgments (CourtListener dockets)

Checked 2026-12-01 [LIVE]. Built as `us.courtlistener.dockets`
(`src/equity/adapters/federal/courtlistener_dockets.py`, config
`config/courts_federal/us.courtlistener.dockets.yaml`).

- **Licence (resolved):** the Bulk Legal Data page,
  https://wiki.free.law/c/courtlistener/help/api/bulk-data/bulk-legal-data (page dated
  2026-12-01, read 2026-12-01), section "Copyright": "Our bulk data files are free of known
  copyright restrictions", with the Creative Commons Public Domain Mark 1.0
  (https://creativecommons.org/publicdomain/mark/1.0/). This settles the earlier CC BY-ND vs
  Public Domain Mark question for the bulk files (the CC BY-ND footer covers site content
  "except where" noted). www.courtlistener.com/terms/ still answers 403. wiki.free.law
  robots.txt allows /c/; the S3 bucket's robots.txt answers 404.
- **What the bulk bucket offers** (`bulk-data/` on com-courtlistener-storage, listed
  2026-12-01; the 2026-09-30 load script names every exported table): dockets (5,144,011,100
  bytes bz2, 72,998,758 rows), the FJC IDB copy (already loaded), opinions, clusters,
  citations, oral arguments, courts, judges (people-db) and judges' financial disclosures.
  **No party, attorney or judgment table is exported**: `people_db_party`,
  `people_db_attorney` and the party-type tables exist only in the schema dump. One old
  extra, `randoms/bankruptcy-dockets-2022-09-19.csv.bz2`, is not used. Judgments exist only
  as the IDB's judgment, nature-of-judgment and amount fields.
- **Dockets file:** one row per docket in every court, quarterly; `case_name` (PACER's case
  title, e.g. "Acme Co. v. Doe Holdings, LLC"; people often by surname only, as PACER
  titles them), `case_name_full` (rarely filled), `court_id`, `docket_number`
  ("5:94-cv-00102"), `docket_number_core` (the IDB's DOCKET), `nature_of_suit`,
  `date_filed`, `date_terminated`, `idb_data_id` (the IDB row CourtListener matched),
  `source` (bitmask of origins; 8 = IDB only).
- **Join, 2026-09-30 snapshots** (full streamed pass, 39 minutes here): of the 412,413 kept
  IDB money-judgment rows (408,382 distinct court + office + docket keys), **345,145 rows
  (83.7%) / 341,460 keys (83.6%) have a civil docket** in the dockets file with a non-IDB
  origin; 341,698 dockets kept (204 keys have two dockets, 915 IDB-only dockets dropped).
  Joining on `idb_data_id` instead finds about the same set (in a 1.27M-row sample, 3,872
  of 4,123 key joins also join by id; most id-only joins are criminal or magistrate
  numbers), but it cannot reach judgments only in the FJC's own file, so the key join is used.
- **Name gain:** the defendant side of the case name is longer than the IDB's cut name for
  **37,618 dockets (11.0%)**, mostly companies ("STEINER BROTHER PROPERT" ->
  "Steiner Brother Properties LLC"); the same words for 275,059; different words for 26,734
  (a different first-listed defendant, or abbreviations); 2,287 names have no " v. ".
- **Wiring:** the dockets' defendants become debtors of the FJC judgment with the same
  `court_id` and `case_number_norm` (resolve.py `DOCKET_NAME_SOURCES`, part of every run's
  `FEDERAL_COURTS`). The IDB's own cut names stay as debtors too.
- **Loaded** in full, then on 2026-12-28 the dockets of judgments only in the FJC's own file were
  added (18,044; judgments after June 2021 with a docket went from 46 to 17,781 of 17,792). A
  rebuild takes those judgments from the manual file or, without it, from the lake's copy.
  `plan-new` (module docstring) adds missing dockets without touching a stored part.

## Federal: registrations of judgments in another district (CourtListener dockets)

Checked 2026-12-15 [LIVE, sample]. Built as `us.courtlistener.judgment_registrations`
(`src/equity/adapters/federal/courtlistener_registrations.py`, config
`config/courts_federal/us.courtlistener.judgment_registrations.yaml`; definitions in
`docs/definitions.md`, "Federal judgment registrations").

- **What marks one:** the docket's `cause` column (the CM/ECF cause the clerk enters):
  "28:1963 Registration of judgment from another district", "Registration of Foreign
  Judgment", SDNY's "M 18-302 Registration of Foreign Judgment". Neither `nature_of_suit`
  (mostly 890 Other Statutory Actions, or blank) nor the case type ('mc', 'mi', some 'cv',
  D. Colo. 'rj') says it on its own.
- **Sample:** the first 200 MB (compressed) of `dockets-2026-09-30.csv.bz2`, 2,626,269 rows:
  168 registrations by cause in 19 district courts (flmd 80, gand 28, nysd 16, flsd 10, dcd 4,
  njd 4, mdd 4, ded 3, cod 3, nyed 3, ctd 3, wvsd 3, 1 each in txed, ned, ncmd, txnd, utd, alsd,
  mad). 165 captions are "A v. B" (the original case's parties); **none cites the original
  court and case number**, so the caption link (rule `registrations.caption_cites_case`) links
  none of the sample. The bulk export has no docket entries, so the docket text that names
  the original judgment is not available. `originating_court_information_id` is blank on all
  of them (it is filled for appeals).
- **County:** `judgment_lien_filing.county_fips` must be a county and the docket row names
  none; only D.D.C. (one county-equivalent) has one, so 4 of the 168 sample registrations
  would give a filing row. The others give a court_case and parties (and a clock_event when
  linked). A district's office code -> courthouse county table is an open question for
  Brandon (`court_counties` TODO in the config).
- **Not caught:** D. Colo. 'rj' dockets with a blank or generic cause (45 in the sample) and
  C.D. Cal. 'mc' dockets with the generic cause "Civil Miscellaneous Case", whose captions
  name judgment-recovery companies: no field says they are registrations.

## Per-state notes

Each free source lists:
- **Source:** name and URL
- **Contents:** what the records hold
- **Coverage:** where they apply
- **Format and frequency:** file format and how often it updates
- **Terms:** license or terms of use
- **Bulk and free:** whether it really is both

### New York (best state)

1. **NYS Tax Warrants: Beginning 7/1/2025** [LIVE]
   - **Source:** https://data.ny.gov/d/v7ua-z23v, API `https://data.ny.gov/resource/v7ua-z23v.json`
   - **Contents:**
     - Warrants filed by DTF with the Department of State, with their satisfactions, vacates and amendments.
     - Fields: `warrant_id`, `status_code`, `debtor_name_1-4`, debtor address and ZIP, `county_code`, `warrant_filed_amount`, `warrant_filed_date`, satisfaction, vacate, amend and expiration dates, and `url`.
     - 797,150 rows. Rows were last updated 2026-11-18.
   - **Coverage:** statewide.
   - **Legal effect:**
     - Since 2025-07-01 the DOS filing is the lien docket.
     - It reaches real property in every county.
     - Filings made at the county after that date are informational only.
     - DTF calls a warrant "equivalent to a civil judgment".
     - Sources: [DOS notices](https://dos.ny.gov/state-tax-warrant-notices), [Stewart bulletin](https://www.stewart.com/insights/new-york-state-tax-warrant-filing-changes), [DTF](https://www.tax.ny.gov/enforcement/collections/tax-warrants.htm).
     - Warrants filed before 2025-07-01 stay in the county records and are not in this dataset.
   - **Format and frequency:** Socrata (CSV, JSON, SODA). Updated daily or weekly.
   - **Terms:** no license is set in the metadata. Standard NY Open Data terms apply [UNVERIFIED].
   - **Bulk and free:** yes.
   - TODO(Brandon): whether a tax warrant counts as a "judgment" for the business is a legal call.
2. **NYS Child Support Warrants: Beginning 7/1/2025** [LIVE]
   - **Source:** https://data.ny.gov/d/8pp4-isha
   - **Contents:** the same structure as the tax warrants (debtor, address, amount, filed and satisfied dates). 108,541 rows, updated daily.
   - **Bulk and free:** yes.
   - Probably not a purchasable asset, but useful as a lien on the debtor.
3. **NYC OATH Hearings Division Case Status** [LIVE]
   - **Source:** https://data.cityofnewyork.us/d/jz4z-kudi
   - **Contents:**
     - ECB and OATH administrative judgments.
     - Fields: `date_judgment_docketed`, `penalty_imposed`, `paid_amount`, `balance_due`, `compliance_status`, `hearing_result`, the issuing agency, `respondent_last_name`, and the violation borough, block and lot (BBL).
     - 22.26M rows; 3,730,622 have a docketed-judgment date.
     - Since 2026-05-04 the respondent's first name and street address have been removed. Only the last name and the respondent's ZIP and borough remain.
   - **Coverage:** NYC.
   - **Format and frequency:** Socrata, updated daily.
   - **Bulk and free:** yes.
   - **Value:** docketed ECB judgments are city-held money judgments tied to a BBL, which joins straight to the parcel graph.
4. **NYC Evictions (City Marshals)** [LIVE]
   - **Source:** https://data.cityofnewyork.us/d/6z8x-wfk4
   - **Contents:** `court_index_number`, `docket_number`, `executed_date`, address, BBL and BIN. 137,618 executed evictions since 2017.
   - **Format and frequency:** daily.
   - **Bulk and free:** yes.
   - **Value:** evidence of a judgment of possession, keyed to the court index number.
5. **HPD Housing Litigations** [LIVE]
   - **Source:** https://data.cityofnewyork.us/d/59kj-x8nc
   - **Contents:** HPD housing-court cases. Fields: `casejudgement`, `penalty`, `respondent`, BBL. 242,293 rows. Updated monthly.
   - **Bulk and free:** yes.
6. **NYC Law Department, Case-Related Information About Civil Litigation** [LIVE]
   - **Source:** https://data.cityofnewyork.us/d/pjgc-h7uv
   - **Contents:** `docket_index`, `court_name`, `disposition`, `total_disposition_amt`, `total_city_received_amt`, `lead_bbl`. 547,358 rows.
   - **Value:** small for judgment buying. It covers only litigation the city is a party to.
7. **Tax Lien Sale Lists** (`9rz4-mjek`) [LIVE] are already relevant to ACRIS TLS documents.
8. **Not free:**
   - NY OCA housing-court data has no names (already noted).
   - County Clerk judgment dockets are search only. Some counties use paid vendors.

### Connecticut

- **Source:** data.ct.gov, "Uniform Commercial Code (UCC) Lien Filings", https://data.ct.gov/d/xfev-8smz [LIVE]
- **Contents:**
  - Liens filed with the Secretary of the State.
  - By description:
    - UCC financing statements (506k)
    - **municipal liens (221,969)**
    - IRS (81,563)
    - CT Department of Labor (21,909)
    - Department of Revenue Services (5,207)
    - **"JUDGMENT - PERS" (453) and "JUDGMENT" (83)**
    - attachments (907)
  - Fields: filing number, status, filing type, debtor name and address, secured party (the judgment creditor), `dt_accept`, `dt_lapse`.
  - No amount and no court docket number.
- **Coverage:** statewide, but only active liens, plus those within one year after lapse or release. There is no deep history.
- **Format and frequency:** Socrata. Nightly per the state; rows were updated 2026-11-21.
- **Terms:** free, per CT's fee page ("access online > $0") [SEARCH]. Images cost $1,000 a year.
- **Bulk and free:** yes.
- **Limits:**
  - The judgment-lien slice is tiny.
  - Real-property judgment liens are recorded in the 169 town clerks' land records. No free bulk was found for those.
- **Court side:** CT Judicial has no bulk civil data found. data.ct.gov carries only aggregate evictions by tract (`j5dt-tcp7`) and monthly foreclosures (`jfkq-xawu`, stale since 2022).

### Pennsylvania

1. **Allegheny County Tax Liens (Filings, Satisfactions, and Current Status)** [LIVE]
   - **Source:** https://data.wprdc.org/dataset/allegheny-county-tax-liens-filed-and-satisfied
   - **Contents:**
     - County, municipal, school-district and water/sewer tax liens docketed in the Department of Court Records since 1995.
     - Raw records: 3,251,891 rows with `pin`, `block_lot`, `filing_date`, `tax_year`, `dtd` (the Delinquent Tax Docket number), `lien_description`, `municipality`, `amount`, `assignee` and `last_docket_entry`.
     - There are also a satisfactions table and a current-status summary.
   - **Coverage:** Allegheny County. Not every municipality files.
   - **Format and frequency:** CKAN datastore (CSV and API). Monthly per the notes; metadata was modified 2026-11-07.
   - **Terms:** CC0.
   - **Bulk and free:** yes.
   - **Value:** these are liens on the judgment docket keyed to the parcel PIN. They are not private money judgments.
2. **Allegheny County Mortgage Foreclosure Records** [LIVE]
   - **Source:** https://data.wprdc.org/dataset/allegheny-county-mortgage-foreclosure-records
   - **Contents:** `pin`, `filing_date`, `case_id`, `docket_type`, `amount`, `plaintiff`, `last_activity`. 40,743 rows.
   - **Terms:** CC0.
   - **Bulk and free:** yes.
3. **Not free:**
   - AOPC statewide bulk is paid, at hourly or per-file fees.
   - Philadelphia FJD is paid ($85/hour plus $300 per report; $25k for historical data, per a 2012 schedule).
   - Sources: [PA courts](https://www.pacourts.us/page/1624), [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/FJD-Public-Access-Policy-with-Exhibits-and-Fee-Schedule.pdf) [SEARCH].
   - Philadelphia judgments are with the Prothonotary, not in the loaded RTT data.

### Texas

1. **Harris County JP Public Data Extract Service** [SEARCH; free UNVERIFIED]
   - **Source:** https://jpwebsite.harriscountytx.gov/PublicExtracts/search.jsp
   - **Contents:** civil extracts from all 16 justice courts. You pick the extract type: all case types or one type, such as evictions. Debt claims and small claims are JP case types.
   - **Format:** a single day or a date range, delivered as tab-delimited text, CSV or XML. A published file-layout spec exists, and the site warns that the layouts have changed.
   - **Access:** no login or price appeared in any snippet. Researchers (January Advisors, Rice/Kinder) built 20-year eviction datasets from this court data.
   - **Host:** blocked here (DNS). Add it to the allowlist, then read the spec and terms before building.
   - **Value:** possibly the best free court-side source outside NY, if judgment fields (judgment date, amount, parties) are in the layout.
2. **Harris County District Clerk "Public Datasets"** [SEARCH]
   - The clerk asks commercial scrapers to use its Public Datasets instead.
   - Its search site requires a free registered login. It is unclear whether the datasets do. If they need a login, they are excluded under the brief.
   - **Host:** blocked here. URL [UNVERIFIED]: https://www.hcdistrictclerk.com/Common/e-services/PublicDatasets.aspx
3. **Not free:**
   - Harris County Clerk real-property data is sold (datasales@cco.hctx.net).
   - Tarrant County Clerk bulk data is paid.
   - Fort Bend District Clerk bulk is paid and criminal only.
   - The Travis County civil dashboard (https://courtsdata.traviscountytx.gov/CivilAnalytics) is aggregate.
   - OCA publishes only aggregate statistics.
   - Abstracts of judgment are recorded in county real-property records. No free bulk was found.

### Florida

- **Hillsborough** is already loaded.
- **Broward Records, Taxes & Treasury Official Records FTP** [SEARCH; free UNVERIFIED]
  - **Source:** https://www.broward.org/RecordsTaxesTreasury/Records/Pages/IndexFiles-Completed.aspx
  - **Contents:** daily text-file index and images. Each file stays up 7 to 10 days. The index runs from 1978 to the present.
  - Recorded judgments are in Official Records (s. 28.222). An amount is unlikely.
  - Images are free to view on the web. Whether the FTP index is free is not stated in the snippets.
  - This is separate from the Broward Clerk's paid daily court extracts.
  - **Host:** blocked here.
- **Palm Beach Electronic Distribution Index Service**
  - A daily OR index file by FTP, kept at least 45 days. It is subscription-only, by application, with the price not shown [SEARCH].
  - Index CD-ROMs cost $40 per year.
  - Treat it as paid until confirmed.
- **Paid:**
  - Miami-Dade Clerk: $80, then $110 per folder per month, with notarized registration.
  - Lake: setup fee plus an annual subscription.
  - Pinellas and Lee.
- **Department of State Judgment Lien File:** search only, as covered above.
- **Sunbiz:** federal liens through SFTP with published credentials, which the brief excludes.

### Ohio

- **Franklin County Municipal Court eviction reports** [SEARCH]
  - **Source:** https://fcmcclerk.com/reports/evictions
  - **Contents:** CSV files built nightly for forcible entry and detainer cases filed in the current month and each of the previous 12 months.
  - Judgment fields are [UNVERIFIED]. Evictions only.
  - **Host:** blocked here.
- **Franklin Common Pleas, Cuyahoga and Hamilton:** their portals say they are not for bulk download. Data files go through public-records requests.
- Ohio judgment liens are certificates of judgment filed with each county's Common Pleas clerk. No free bulk file was found; Sandusky and Crawford counties are read day by day from CaseLook, and Allen, Auglaize, Hancock, Meigs and Washington from CourtView eServices.
- **CaseLook** [LIVE]: the notice's Continue link opens a form that takes a filing date alone; case page, then its docket. Sandusky's certificate text carries the amount, date, rate and costs; Crawford's only the filing fee, so its claim amount is used and flagged. Rocky River prints no outcome per party, so its defendants are read as the debtors and flagged. The same is done where one code covers both sides (agreed judgments). State tax liens (Ohio Department of Taxation) are in the certificate lists, with the kind of tax. **No amount:** Sandusky certificates of private creditors filed since about October 2026 and Crawford certificates since about October 2025 show the amount only in the scanned image; they load without one, flagged.

### Colorado and Oregon (adjacent lien data, no judgments)

- **Colorado** [LIVE]
  - **Source:** data.colorado.gov `wffy-3uut` (filings), `8upq-58vz` (debtors), `ap62-sav4` (secured parties)
  - **Contents:** IRS liens (184k), hospital liens (61k), other statutory liens (31k), agistor's and harvester's liens.
  - **Terms:** public domain, daily.
  - No judgment liens. Colorado real-property judgment liens are recorded with the county recorders.
- **Oregon** [LIVE]
  - **Source:** data.oregon.gov `snfi-f79b`
  - **Contents:** filings entered last month only, about 5.3k: UCC, IRS and EFS.
  - **Terms:** public domain.
  - No judgments.

### Paid or application-only states (the reason given)

| State | Reason |
|---|---|
| **MD** | District Court civil-judgment bulk: $2,775 for 12 years of history plus $500 per update; weekly updates cover judgments and satisfactions. [DCA-107](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf) [SEARCH] |
| **NJ** | Civil Judgment and Order Docket (statewide liens, 1984 to present) is sold as bulk reports; the subscriber portal is screen-only with no download. [Record layout](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf) [SEARCH] |
| **NC** | NCAOC extracts: civil tax liens $2,355 historical or $365/month, evictions $2,839, $495 setup, $5,000 bond. Judgments are available only through paid online access. [RPA extracts](https://www.nccourts.gov/services/rpa-extract-access) [SEARCH] |
| **WI** | The WCCA REST interface is an annual paid subscription (a 2010 figure was $5,000/year). [WCCA REST](https://wcca.wicourts.gov/rest-help.html) [SEARCH] |
| **AZ** | Rule 123 bulk needs a dissemination contract. Maricopa Justice Courts: $33 per monthly file plus insurance. Pima Justice Court: $3,000/year. Maricopa Recorder: previous-day bulk at $250/day. [SEARCH] |
| **MN** | Court bulk extracts follow a fee schedule. SOS lien bulk is paid and holds tax liens only. [SEARCH] |
| **UT** | Xchange is a subscription; bulk data carries a fee set by the State Court Administrator. Free remote access by statute starts 2027-01-01, but it is a portal, not bulk. [SEARCH] |
| **IN** | Bulk by application to the Office of Court Services under Admin. Rule 9(F) / Access Rule 5. Fees possible, no redistribution, MyCase scraping barred. [IN bulk data](https://www.in.gov/courts/iocs/statistics/bulk-data/) [SEARCH] |
| **WA** | The AOC Data Dissemination Policy sets fees and bars commercial solicitation; JIS-Link is paid. [SEARCH] |
| **NM** | Bulk download is prohibited by Supreme Court order. [SEARCH] |
| **KY** | Order 2026-30 disfavors commercial use; no bulk program was found. [SEARCH] |
| **IL** | Cook Circuit Court bulk needs approval under GAO 02-03. The County Clerk's transfer data license costs $400/year. Cook open data has only criminal data plus Recorder foreclosure and mortgage archives for 2011–2015. [SEARCH/LIVE] |
| **GA** | GSCCCA lien index is a subscription; UCC bulk costs $200/day. [SEARCH] |
| **CA** | SOS JL1 judgment liens and UCC bulk orders are paid [SEARCH; price UNVERIFIED]. Superior Courts have no bulk; recorders sell bulk index data. [UNVERIFIED] |
| **VA** | OES publishes only aggregate caseload statistics; GDC Online Case Information is search only. [SEARCH] |
| **OK** | OSCN is case-by-case; the 2009 directive restricts bulk distribution. [SEARCH] |
| **MA** | Trial Court publishes monthly aggregate summary-process (eviction) PDFs and Tableau; no case-level data. [SEARCH] |
| **AK, HI** | Bulk is at the administrative director's discretion (AK Admin R. 37.8, HI Rule 10.17); nothing published. [SEARCH] |
| **DC** | Recorder of Deeds search runs on a vendor site (washington.dc.publicsearch.us); no bulk. [SEARCH] |
| **TN** | Shelby Register is search only. [SEARCH] |
| **MO** | Case.net search only. [SEARCH] |

**No free bulk source was found, and none was verified this session, for:** AL, AR, DE, ID,
IA, KS, LA, ME, MI, MS, MT, NE, NV, NH, ND, RI, SC, SD, VT, WV and WY. These states offer
search portals, paid county vendors or statewide paid subscriptions. In AL, Alacourt is
paid. In LA, NOLA open data has only code-enforcement hearings and sheriff sales on lien
foreclosures (`d52w-8nva`, stale since 2018). For WV, see `wv-state-federal.md`.

## Ranked: what to load first

| Rank | Source | Why | Hostnames |
|---|---|---|---|
| 1 | NYC OATH Hearings Division Case Status (`jz4z-kudi`) | 3.7M docketed city judgments with balance due and BBL, which joins to parcels; daily | `data.cityofnewyork.us` |
| 2 | NYS Tax Warrants (`v7ua-z23v`) and Child Support Warrants (`8pp4-isha`) | Statewide liens with judgment effect, amount, debtor address and satisfaction dates; daily | `data.ny.gov` |
| 3 | Allegheny tax liens and mortgage foreclosures (WPRDC) | 3.25M liens plus 40.7k foreclosures keyed to the PIN; CC0 | `data.wprdc.org`, `tools.wprdc.org` |
| 4 | CT SOTS lien filings (`xfev-8smz`) | The only free statewide judgment-lien filings (personal property), plus 222k municipal liens; nightly | `data.ct.gov` |
| 5 | NYC Evictions (`6z8x-wfk4`) and HPD Housing Litigations (`59kj-x8nc`) | Court index numbers and BBL; possession judgments and penalties | `data.cityofnewyork.us` |
| 6 | Harris County JP Public Data Extract | Case-level civil and eviction data from 16 courts by date range; **verify it is free and has judgment fields first** | `jpwebsite.harriscountytx.gov` (blocked here; needs allowlisting) |
| 7 | Broward Official Records FTP index | Daily recorded judgments (Official Records); **verify it is free** | `www.broward.org`, plus the FTP host named on that page [UNVERIFIED] (blocked here) |
| 8 | Franklin County OH Municipal Court eviction CSVs | Nightly, 13 months of eviction cases | `fcmcclerk.com` (blocked here) |
| 9 | Harris County District Clerk Public Datasets | Large civil datasets; **excluded if a login is needed** | `www.hcdistrictclerk.com` (blocked here) |
| 10 | Colorado and Oregon SOS lien data | IRS, hospital and statutory liens for debtor enrichment, not judgments | `data.colorado.gov`, `data.oregon.gov` |

Ranks 1 to 5 can be loaded today: the hosts are reachable, and each is a Socrata or CKAN
API with no key. Ranks 6 to 9 need the hosts added to the session's network allowlist
and their terms read before building.

## Open questions for Brandon

1. Do tax warrants, child-support warrants, municipal tax liens and ECB judgments count as
   "judgments" for the business, or only as liens and enrichment? TODO(Brandon)
2. Harris JP extract and Broward FTP: may I allowlist those hosts and read their terms and
   file layouts? Nothing has been contacted.
3. The Harris District Clerk Public Datasets may require a free registered account. Is a
   free account a "login" under the brief?
