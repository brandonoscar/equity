# Family and life events: free data that ties two people together

Checked 2027-01-01 by plain HTTP. **OPENED** = the file or a live result was read that day. **READ ABOUT** = only a page or search result describing it. Counts marked "est." are estimates. No real names, addresses or case numbers appear here. Nothing was loaded, bought or requested. Files that carry birth dates, licence numbers or causes of death are marked; those columns would be dropped at fetch.

**How to use a marriage or divorce row.** Almost none print an address, so a row cannot confirm a debtor alone. It works as a pair test: a judgment names A and B, or a deed names A and B, and the same pair is in a marriage or divorce index for that county or a nearby one. A pair of full names is far rarer than one name. The rows also give a surname change. They should stay "review" evidence unless an address or a second record agrees.

## Ranking

| # | Source | Ties | Years | Address | Refresh | Effort | Blocker |
|---|---|---|---|---|---|---|---|
| 1 | Texas state marriage and divorce indexes | spouses, ex-spouses, maiden name (2015-16) | 1966-2024 | no (county) | yearly | small adapter | none found |
| 2 | Voter files: NC, Franklin County OH, Adams and Boulder CO | two adults, one surname, one address | current | yes, most also mailing | weekly / nightly / monthly | config or small adapter | none found |
| 3 | Maryland estate search | decedent and personal representative | at least 1999 to yesterday | yes (representative) | daily | new adapter | terms page not read |
| 4 | Reclaim The Records text indexes (WI, SD, NE, CT, NYC, NJ) | spouses; WI also ex-spouses | to 2017-2019 | SD city, WI county | none | small adapter each | archive.org terms not read |
| 5 | Hillsborough FL daily probate filings | decedent, heirs, petitioner | rolling 30 days | yes | daily | small adapter | none found |
| 6 | Harris County TX and CIS Arkansas marriage searches | spouses | to last week | no | daily | small adapter each | none found |
| 7 | Alaska monthly court reports | ex-spouses, old and new name, decedent and representative | prior month only | no | monthly | small adapter | must be saved every month |
| 8 | VA gravesite file | veteran and spouse | burials to 2022 | cemetery only | stale since 2022 | small adapter | has birth dates; people have died |
| 9 | Idaho deaths reported to elections | death with home address | 2005-2022 | yes | none | small adapter | archive.org terms |
| 10 | Hillsborough and Hernando FL traffic files | one person and address | 2003 / 2024 to now | yes | weekly / daily | small adapter | Florida statute, see below |

## Marriage: which indexes carry both names, for which years, and how are they had?

### Takeaway
Texas is the only state that posts a full, free, current statewide file itself. Wisconsin, South Dakota, Nebraska, Connecticut, New York City and New Jersey exist as text files to about 2017-2019 because Reclaim The Records won them. Two live searches (Harris County TX and 22 Arkansas county offices) return every marriage for a date range with no name typed.

### Cited Findings

**Texas, statewide. OPENED.** [Texas DSHS index page](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes). Plain download, no login.

| Item | Detail |
|---|---|
| Files | One text file a year for 2020-2024 ([2024 marriages](https://www.dshs.texas.gov/sites/default/files/vs/index/marriage/marr2024-index.txt)), zips by decade back to 1966, 11 to 53 MB each ([index page](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes)) |
| Rows | 179,529 lines for 2024 ([file](https://www.dshs.texas.gov/sites/default/files/vs/index/marriage/marr2024-index.txt)). All years: about 10 million (est. from that year) |
| Fields 2017-2024 | SFN, APPL1NAME, AGE1, APPL2NAME, AGE2, MARDATE, LICCOUNTYNAME, LICFP, MARCOUNTYNAME, MARFP. Names are "LAST, FIRST, MIDDLE" ([file](https://www.dshs.texas.gov/sites/default/files/vs/index/marriage/marr2024-index.txt)) |
| Older layouts | 2015-2016 are `*`-delimited and have "Wife's Name Prior to First Marriage (Maiden)"; 2012-2014 name HUSB and WIFE; 2000-2011 are fixed width with no header; the 1990s are tab-delimited ([2010-2019 and older zips on the index page](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes)) |
| Limits | The page says the indexes "cannot be considered comprehensive" and that 2019 ages are wrong; it posts no limit on use ([page](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes)) |
| Would link | Two names on one Texas judgment or deed as spouses; a 2015-16 maiden name to a married name |

**Live searches that list every marriage in a date range.**

| Source | Test result | Fields | Notes |
|---|---|---|---|
| [Harris County TX Clerk, Marriages](https://www.cclerk.hctx.net/applications/websearch/mal.aspx) **OPENED** | One issue day, no name: 133 records on one page | File number, applicant 1, applicant 2, licence status, official, dates issued / married / processed / returned | No login or CAPTCHA seen. Same site as the Harris real-property index the project already reads. Formal and informal (common-law) marriages are searched together. Closes the gap after the Texas state file's last year |
| [CIS Arkansas marriage search](https://cisarkansas.com/) **OPENED** | One working week, all counties, no name: 257 records on one page | Each spouse's name, age, birthplace; recorded date; detail page (not opened) | 22 county offices, among them Benton, Washington, Faulkner, Saline, Craighead ([form](https://cisarkansas.com/)). No CAPTCHA. robots.txt carries "content signals" about search and AI use, not a fetch ban ([robots](https://cisarkansas.com/robots.txt)). First year not checked |
| [Minnesota MOMS](https://moms.mn.gov/Search) **OPENED, test unfinished** | One week, no name: form came back with no rows | Form: county, applicant 1 or 2, names, date range | The page says "enter Last Name, a Participating County or Date Range", so a date search should work; my plain post probably missed a date-control field. All counties but Scott and Washington |
| [Indiana marriage lookup](https://public.courts.in.gov/mlpl) **OPENED form only** | Not run | Form: both names, year range, county | Needs "at least a last name". "Many, but not all" records from 1993. Good for checking one pair, not for bulk |

**Reclaim The Records (RTR) files on the Internet Archive.** Each item below is tagged Public Domain Mark by the uploader.

| State, years | Rows | Fields | Status |
|---|---|---|---|
| [Wisconsin marriages 1998-2018](https://archive.org/details/reclaim-the-records-wisconsin-marriage-index-1998-2018) | 70,826 in the 1998-99 file | Both parties: first, middle, last, suffix, **residence county**; date; county | OPENED (xlsx) |
| [South Dakota marriages 1950-Aug 2019](https://archive.org/details/reclaim-the-records-south-dakota-marriage-index-1950-2019-aug) | 525,253 | Both: first, last, age, **residence city, county, state**; date; licence county | OPENED (xlsx) |
| [Nebraska marriages 1956-2019](https://archive.org/details/reclaim-the-records-nebraska-marriage-index-1956-2019) | 68 MB text, not counted | Both: first, middle, last; date; filing county | OPENED |
| [Connecticut marriages 1897-2017](https://archive.org/details/connecticut-marriage-index-1897-to-2017) | 2,180,700 per RTR | Both: first, last, suffix; date; town. Given names cut to 5 letters in 1969-79 | OPENED |
| [New York City licences 1996-2017](https://archive.org/details/nycmarriageindex_1996-2017_data_csv) | 146 MB text, not counted | Both: first, middle, surname; date; licence borough and number | OPENED. [1950-1995](https://archive.org/details/nycmarriageindex_1950-1995_data_csv) not opened |
| [New Jersey 2017](https://archive.org/details/new-jersey-marriages-2017) | 4.7 MB | Both: first, middle, last, suffix; municipality; county; date | OPENED. 2001-2016 are PDFs, for example [2012](https://archive.org/details/NJ_Marriage_Index_2012) |

Connecticut also posts 1897-2001 itself: **3,322,380 rows**, groom and bride first and last name, date, town, refreshed 2026-11-23, with a no-liability note and no use limit ([state dataset](https://internal-data.ct.gov/d/fy7b-hj53)). **OPENED.** This avoids the archive.org question for those years.

### Inferences
- For living debtors, years from about 1985 matter most. Texas covers them without a gap to 2024. The RTR files stop in 2017-2019.
- **Cheapest county extension:** 148 recorder configs in this repo already mention marriage codes that are left out for data minimization (repo count, `config/recorders/`). Turning them on is a config change plus an owner decision. Nobody has measured how many current marriages that would add.
- In community-property states a spouse's name may bear on which property is reachable. That is a question for counsel.

### Gaps
- Hawaii 1909-2023 is out as a pair source: bride and groom are in separate files and the uploader says they cannot be matched ([item](https://archive.org/details/reclaim-the-records-hawaii-marriage-index-1909-2023)).
- Scanned images only, so out under the no-OCR rule: Maryland 1973-2013, Massachusetts to 1995, New York State to 1964, Idaho to 1972, Wyoming to 1952 ([RTR collection](https://archive.org/details/reclaimtherecords)).
- Clark County NV: the recorder's search host could not be reached (502) and the [clerk page](https://www.clarkcountynv.gov/government/elected_officials/county_clerk/) offers no bulk file. This is the largest marriage county, so it is worth one more try.
- Not opened: Florida, California, Kentucky, Ohio, Virginia, North Carolina, Colorado state indexes; Broward FL date search; WA Digital Archives marriage titles (title ids not found; robots.txt bars /Record/).
- Row counts for Nebraska, NYC and the later Wisconsin files: archive.org returned 500 or reset the connection.
- No other recent person-level marriage file was found in the Socrata catalog. Searches for marriage, divorce, death index, probate, name change and burial gave historical or total-only sets, apart from [Macoupin County IL](https://api.us.socrata.com/api/catalog/v1?q=marriage%20license), which is small.

## Divorce: what is free in bulk?

### Takeaway
Texas (1968-2024) and Wisconsin (1985-2018) are true statewide files with both names. Alaska prints every divorce granted in the prior month. `docs/sources/divorces.md` calls Hernando FL the only free current bulk source and records Alaska as 403. Both points are out of date.

### Cited Findings

| Source | Status | What it holds | Refresh and effort |
|---|---|---|---|
| [Texas DSHS divorces](https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes) | **OPENED** | 79,740 lines in [2024](https://www.dshs.texas.gov/sites/default/files/vs/index/divorce/div2024-index.txt). SFN, petitioner, age, respondent, age, number of children, marriage date, divorce date, county. All years about 4 to 5 million (est.). Before 2017 some years give the wife by first name only | Yearly. Same adapter as marriages |
| [Wisconsin divorces 1985-2018](https://archive.org/details/reclaim-the-records-wisconsin-divorce-index-1985-2018) | **OPENED** | 140,620 rows in the 2010-2018 sheet. Both parties' first, middle, last, suffix, residence county; date; county. The sheet says it "is not a legal vital record index" | One-time. Shares the Wisconsin marriage layout |
| [Alaska divorces and dissolutions granted](https://public.courts.alaska.gov/web/scheduled/docs/divgrant.pdf) | **OPENED** | 22-page text PDF for December 2026: case number, both parties, date, decree | Prior month only, overwritten. The project already reads another report from this folder |
| Hillsborough FL civil daily file | **HELD** as `fl.hillsborough.civil.filings` | Includes dissolution petitioner and respondent with addresses, 10 to 15 pairs a day ([folder](https://publicrec.hillsclerk.com/)) | Check that the pair reaches the co-party link |
| [Hernando FL civil data](https://subscriber.hernandoclerk.com/) | **HELD**, family rows dropped by choice | DR, CA, CC and SC cases with party name and address | One config line if the owner changes his mind |

### Inferences
- A divorce row with both names and the marriage date, joined to the Texas marriage row by the same pair and date, gives a clean chain: married, divorced, possible return to a former name.
- A divorce after the debt date is also a reason to look for a deed between the two.

### Gaps
- No other state portal with person-level divorces was found. Most state court portals need a name or have a bot wall.
- [Connecticut's state divorce set](https://api.us.socrata.com/api/catalog/v1?q=divorce) ends in 1953, so it is no use here.

## Death: what is open, and what may a debt buyer use?

### Takeaway
The best for matching is Idaho (home address) and the VA gravesite file (names the veteran the person is tied to). Minnesota's file is the richest and the most sensitive. The owner's rule against death certificates and stored birth dates decides most of this, not price.

### Cited Findings

| Source | Status | Rows, years | Fields that help | Drop or decide |
|---|---|---|---|---|
| [VA gravesite locator](https://www.data.va.gov/d/3u66-fxug) | **OPENED** | 8,423,164, of which 1,587,960 marked Wife and 6,178 Husband; last updated 2022-11-08 ([API](https://www.data.va.gov/resource/3u66-fxug.json)) | Decedent first, middle, last, suffix; death date; relationship; **veteran's name**; cemetery | Birth date. Not living people; useful for a widow(er) or a dead co-owner |
| [Idaho deaths reported to election register](https://archive.org/details/reclaim-the-records-idaho-deaths-reported-to-election-register-2005-2022) | **OPENED** | 260 monthly files, 64 MB, 2005-2022 | Name, **residence street, city, state, ZIP**, county, age | Nothing in the sample; the law mentions birth date |
| [Minnesota death files 2011-2020](https://archive.org/details/reclaim-the-records-minnesota-death-file-2011-2020) | **OPENED** header | 11 CSVs, 557 MB | Decedent and maiden name, residence, **spouse's name, informant's name, relationship and address** | Certificate-level: birth date, cause of death, medical. Conflicts with the current rule |
| [New York State deaths from 1957](https://data.ny.gov/d/vafa-pf2s) | READ ABOUT (catalog) | Not counted | Name, date, residence code, age | |
| [New York State deaths 1880-2017](https://archive.org/details/New_York_State_Death_Index_-_collected_data_files_-_1880-2017) | READ ABOUT | 10.5 million+ per RTR | Name, date, residence, age | |
| [Connecticut deaths](https://internal-data.ct.gov/d/psf6-3vsu) | **OPENED** count only | 2,280,965 | Name, date, town | |
| [Vermont 2008-2020](https://archive.org/details/reclaim-the-records-vermont-death-index-2008-2020), [Nebraska 1956-2019](https://archive.org/details/reclaim-the-records-nebraska-death-index-1956-2019) | **OPENED** headers | Not counted | Names, date, town or county; Nebraska gives parents and mother's maiden name | Nebraska birth date |
| [Wisconsin 1979-2016](https://archive.org/details/reclaim-the-records-wisconsin-death-index-1979-2016), New Jersey 2001-2017, Missouri 1968-2022, Kentucky to 2022, [BIRLS veterans](https://archive.org/details/BIRLS_database) | READ ABOUT ([RTR](https://archive.org/details/reclaimtherecords)) | BIRLS 2 GB | BIRLS has no address | BIRLS birth and death dates |

### Inferences
- Today's deceased flag covers only Cook County IL. Texas has no free death file here, so a blank must still read "not checked".
- Name-only death rows are weak for common names. Use them to raise a question on a lead, never to close it.

### Gaps
- No free current statewide death file for the years after 2022 was found.
- Not searched this pass: more county medical examiner sets, city cemetery data, obituary sets with open terms.

## Probate and name changes: where is there a date search and no bot wall?

### Takeaway
Maryland is the find: one free statewide search by filing date whose detail page prints the personal representative's street address. Hillsborough FL gives the same link as a daily CSV. Alaska prints name changes, old and new, each month.

### Cited Findings

| Source | Status | What it holds | Access | Would link |
|---|---|---|---|---|
| [Maryland Register of Wills estate search](https://registers.maryland.gov/RowNetWeb/Estates/frmEstateSearch2.aspx) | **OPENED, tested** | List: county, estate number, filing date, date of death, type, status, name. Detail page: decedent, aliases, **personal representative with street address**, attorney, docket. 120 records for one December 2026 day, 2,172 for June 1999; about 30,000 a year (est.) | Date range, no name needed, 20 a page. No login or CAPTCHA. robots.txt is 404. Data to the prior day. New adapter; one page per estate | Dead owner to the person who now controls the property |
| [Hillsborough FL probate filings](https://publicrec.hillsclerk.com/Probate/dailyfilings/) | **OPENED** | Case type, title, filing date, party type (petitioner, beneficiary, decedent), name, date of death, **party address**, attorney | Daily CSV, about 30 days kept. Small adapter beside the held civil file | Decedent to heirs, each with an address |
| [Alaska estates filed](https://public.courts.alaska.gov/web/scheduled/docs/estatefiled.pdf) | **OPENED** | 17 pages: decedent, file date, date of death, personal representative, attorney | Prior month only | Decedent to representative |
| [Alaska adult name changes granted](https://public.courts.alaska.gov/web/scheduled/docs/congranted.pdf) | **OPENED** | 10 pages: current name, new name, date | Prior month only | Former to new name |
| [Ramsey County MN missing heirs](https://data.ramseycountymn.gov/d/t2fe-qrnd) | **OPENED** count | 36 rows, 2005-2025: estate, heir, court file, amount | API | Tiny; also an unclaimed-funds lead list |
| [PA Legal Ads](https://www.palegalads.org/) | **OPENED**, one test empty | County legal journals with estate notices; executor and attorney addresses per a search summary | County and month search, no CAPTCHA. Free to search ([FAQ](https://www.palegalads.org/faqs)). Adams County, November 2026: 0 results | Decedent to executor in PA; PDFs, so a parser is needed |

### Inferences
- Maryland estates plus Maryland property rolls (if the owner on the roll is the decedent) would show a transfer about to happen. That helps with liens as well as identity.
- Affidavits of heirship and probate papers recorded with a county recorder are already loaded as AFFIDAVIT or OTHER with both parties (repo configs). A filter on those codes may be the cheapest heir link of all.

### Gaps
- Maryland's search FAQ and terms only redirected, so the **terms are not read**. Read them before building.
- Oklahoma's OSCN is out: even robots.txt answers with a [Cloudflare challenge](https://www.oscn.net/robots.txt).
- Massachusetts name-change indexes are on [archive.org](https://archive.org/details/ma-name-change-indexes); years not checked.
- Not tested: Ohio, Michigan, New Jersey and Georgia probate searches; state public-notice sites' terms.

## Voter files: what can be downloaded free today with no request?

### Takeaway
North Carolina statewide, **Franklin County OH** (Columbus), and **Adams** and **Boulder** counties CO all answer now. Ohio's state page is still behind a browser check. Franklin and Adams look new to the project. In one NC county file, **52% of active voters share a surname and address with another active voter** (36% with exactly one).

### Cited Findings

| File | Status | Size and date | Match fields | Use limit |
|---|---|---|---|---|
| [NC statewide](https://s3.amazonaws.com/dl.ncsbe.gov/data/ncvoter_Statewide.zip), and `ncvoter1.zip` to `ncvoter100.zip` by county | **OPENED** (one county file read in full, statewide by header) | 514 MB zip, dated 2026-12-28, weekly ([layout](https://s3.amazonaws.com/dl.ncsbe.gov/data/layout_ncvoter.txt)) | Full name, suffix, residence, **mailing address**, phone, birth year, age, status | None in [G.S. 163-82.10](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_163/GS_163-82.10.html) as read; (a1) keeps birth dates, SSN, licence and email confidential |
| [Franklin County OH](https://electionlink.franklincountyohio.gov/portals/ElectionVault/PublicRecords.aspx) | **OPENED** (smallest city file, 39 voters) | VOTERFILE.TXT 209 MB, rebuilt 2027-01-01; about 800,000 rows (est.) | State and county id, full name, suffix, status, birth year, residence. **No mailing address** | [ORC 3503.13](https://codes.ohio.gov/ohio-revised-code/section-3503.13) (effective 2026-03-20) calls the database a public record; withholds SSN, licence, phone, email; no use limit in that section |
| [Adams County CO](https://adamscountyco.gov/our-county/elected-officials/clerk-recorder/adams-county-elections/records-and-data/voter-lists/) | **OPENED** | 64 MB xlsx dated 2026-11-04, 365,067 voters, 49 columns | Full name, suffix, birth year, residence, **mailing and ballot address**, status | None on the page as read. robots.txt asks for 10 s between requests |
| [Boulder County CO](https://bouldercounty.gov/elections/maps-and-data/data-access/) | **OPENED** page and zip header | [VR-011B](https://election.boco.solutions/ElectionDataPublicFiles/CE-VR011B_EXTERNAL.zip) 16 MB, dated 2026-12-31 | Registered voter details, active and inactive | Page calls it "public under state law". Already configured as `co.boulder.voter_file` |

Measured on the NC county file ([ncvoter1.zip](https://s3.amazonaws.com/dl.ncsbe.gov/data/ncvoter1.zip), 108,923 active voters):

| Test | Result |
|---|---|
| Shares surname and address with another active voter | 51.7% |
| ... with exactly one other | 35.8% |
| Mailing line differs from residence | 17.2% |
| First and last name unique in the county | 85.5% |

Blocked or by request:

| State | Today |
|---|---|
| Ohio statewide and all-county page | 403 with a browser check, same as November 2026 ([page](https://data.ohiosos.gov/portal/voter-registration)). The [lookup.boe.ohio.gov](https://lookup.boe.ohio.gov/vtrapp/preble/vtrreport.aspx) county reports are behind it too |
| Hamilton County OH | [List page](https://votehamiltoncountyohio.gov/campaign-media/voter-lists/) is free per search, but answers 403 with a browser check |
| Cuyahoga County OH | Firewall rejected the request ([page](https://www.boe.cuyahogacounty.gov/maps-and-data/voter-registration-data)) |
| Arapahoe and Larimer CO | Free lists per search; both answer 403 ([Arapahoe](https://arapahoevotes.gov/node/31), [Larimer](https://larimer.gov/node/31954)) |
| Florida | Still by request; the page is up ([FL DOS](https://dos.fl.gov/elections/data-statistics/voter-registration-statistics/voter-extract-request/)) |

### Inferences
- **Household link:** two voters, one surname, one address. It suggests spouse, parent, child or sibling, never which. It fits "review" and becomes strong when a judgment or deed already names both people.
- Birth year, where printed, can separate a JR from a SR at one address without storing a birth date.
- The mailing address in NC and Adams is a second address per person. Residence and mailing together make an old-address to new-address link.

### Gaps
- Michigan and Arkansas: the pages I tried were 404, so nothing newer than `docs/voter_file_requests.md`. AK, DC, MS, WI not rechecked.
- The other 85 Ohio counties' own sites were not walked. Franklin shows it is worth doing.
- The use-limit check covers the sections linked above, not every Ohio or Colorado statute.
- `docs/sources/identity-sources.md` says no voter file is in storage, while `docs/voter_file_requests.md` says Boulder is loaded. The held list agrees with the first.

## Court files that print the defendant's address

### Takeaway
Florida clerks are the best. Hillsborough posts 24 years of traffic cases with street addresses. Florida law protects addresses held as driver information, so counsel should read it before any load.

### Cited Findings

| Source | Status | What it holds | Limits |
|---|---|---|---|
| [Hillsborough FL civil traffic name index](https://publicrec.hillsclerk.com/Traffic/Civil_Traffic_Name_Index_files/) | **OPENED** | Yearly CSVs 2003-2026, 1.8 GB, rewritten weekly; about 3.8 million citations (est.). Street address filled on every row of a 6,299-row sample | Birth date, race, licence number, plate: drop |
| [Hillsborough FL criminal name index](https://publicrec.hillsclerk.com/Criminal/name_index/) | **OPENED** | County and circuit files since 1988, 1.3 GB, weekly; address on 97% of a sample | Birth date, charges. Sensitive; keep name and address only, or skip |
| [Hernando FL case data](https://subscriber.hernandoclerk.com/) (misdemeanor, felony, traffic) | **OPENED** | Daily files from 2024 to 2027-01-01; 87 rows in one day, address and city on all 87 | Birth date |
| [Hernando FL traffic infractions](https://subscriber.hernandoclerk.com/) | **OPENED** layout only | Name, address, city-state-ZIP, licence number, statute, case number; daily | Licence number |
| [Harris County TX District Clerk datasets](https://www.hcdistrictclerk.com/Common/e-services/PublicDatasets.aspx) | **OPENED** page | Debt cases with addresses are already configured. The same party files carry family cases, left out by choice | No terms posted |

The Florida limit, [Fla. Stat. 316.650(11)](https://flsenate.gov/Laws/Statutes/2025/316.650): "driver information" includes the address (but not the ZIP), birth date, licence number, phone and plate. It is exempt from public records when held by an agency, and may be released for uses the federal driver privacy law allows. It "shall not be used for commercial solicitation purposes." The exemption ends 2027-10-02 unless renewed.

### Inferences
- The clerk publishes these files openly, but that does not settle whether a debt buyer may use the addresses. **Hold both counties' traffic files until counsel answers.**
- None of these should feed a decision covered by the FCRA. They would serve only to confirm an address.

### Gaps
- Bexar County TX: the old bulk-criminal page is [404](https://www.bexar.org/2988/Online-District-Clerk-Criminal-Records).
- Other Florida clerks (Pinellas, Polk, Pasco and others) were not checked.

## Joint bankruptcies

### Takeaway
Nothing new to fetch. The bankruptcy RSS feeds already held should print both spouses in the title of a joint petition.

### Inferences
- A joint petition is the strongest free spouse link, since both people signed it. Splitting the held titles on " and " needs a rule check so that business names are not split. I did not run this against stored data.

### Gaps
- No free bulk file with joint-debtor addresses was found.

## Decisions for the owner or counsel

1. **Archive.org terms.** The [terms page](https://archive.org/about/terms) is drawn by script and gave no text. Older secondary summaries describe access as for scholarship and research. The items carry a Public Domain Mark. Read the terms in a browser before loading items 4 and 9 of the ranking.
2. **Marriage and divorce rows at all.** Today they are left out for data minimization. A narrow version keeps both names, date and county, and drops ages and children.
3. **Death files.** Keep the rule, or allow name, residence, spouse and informant from Minnesota only.
4. **Florida traffic addresses.** Counsel on 316.650(11).
