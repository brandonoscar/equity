# Marriage, divorce and probate sources: what is free and reachable (checked 2026-12-09)

Research notes for internal planning. Facts only; no legal conclusions.

**Why these records matter to the project.** A probate (estate) filing shows that a debtor died; claims then go to the estate, with deadlines. A divorce filing shows that property may move between spouses. A marriage record shows a spouse who may co-own property.

**Status labels**
- **free/bulk**: a file download, daily or weekly index file, open-data API, or a date-range search that returns many records at once. No login and no CAPTCHA.
- **free/search-only**: a free web form that works one name or one case at a time. No login and no CAPTCHA.
- **blocked**: free to look at, but behind a CAPTCHA, a bot challenge, a login, or a robots.txt disallow. It is named here and was not used.
- **not free**: paid, or login-only. Named here and not used.

**How the checks were done.** All checks were made on 2026-12-09 from this session. I read robots.txt before fetching pages on each host. Where robots.txt returned 404, no rules apply. I made only a few requests per site, and I opened at most one sample file from each bulk source to see its fields. No names from those files are copied here.

**Building on earlier notes**
- `Judgment equity data and tasks/identity_bankruptcy_death_contact.md` §2 and `Data source gap analysis/courts.md` §5 found no current free bulk probate index on Socrata or ArcGIS. They listed per-search county portals and newspaper notice sites as the only channels.
- This round found **several free bulk probate, divorce and marriage feeds** that those notes missed: Hillsborough daily probate and family filings, the Texas DSHS statewide index files, Harris District Clerk family cases, the Maryland Register of Wills notices, and the Florida clerk Official Records files.
- `State by state gaps and risks/free_sources_northeast.md` already lists the Maryland Register of Wills Estate Search. This file adds that the form takes a filing-date range and that the office also has a Legal Notices search.

**The repo already excludes some of these records.** Three existing recorder configs drop marriage, death-certificate and family-court rows on purpose:
- `config/recorders/fl.hillsborough.or.yaml`: `exclude_descriptions: [MARRIAGE RECORD, DEATH CERTIFICATE]`, with the comment "family-law and vital records are not loaded at all (data minimization)".
- `fl.hernando.or.yaml`: `exclude_patterns` covers MARRIAGE, DEATH CERTIFICATE and PROBATE DOCUMENTS.
- `fl.putnam.or.yaml`: excludes code `MAR` and family-court case numbers.

Loading these records would reverse that choice. That decision belongs to the owner.

---

## Florida

Marriage, divorce and probate records are court or clerk records. Florida clerks record marriage licenses in Official Records (OR).

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| Hillsborough Clerk, daily probate filings: `https://publicrec.hillsclerk.com/Probate/dailyfilings/ProbateFiling_YYYYMMDD.csv` (also under `/DailyNewCaseFilings/Probate/`) | New probate cases, one row per party. Fields: CaseCategory, CaseTypeDescription (Formal Administration, Summary Administration, Wills on Deposit, Disposition w/o Administration, guardianships...), CaseNumber, Title, FilingDate, PartyType (Decedent, Personal Representative, Beneficiary, Petitioner...), First/Middle/Last name, **DateofDeath**, **PartyAddress**, Attorney | Rolling, about 30 daily files online (2026-11-09 to 2026-12-08 seen) | CSV, open IIS directory listing, no login. robots.txt is 404 | **free/bulk** |
| Hillsborough Clerk, daily civil and family filings: `https://publicrec.hillsclerk.com/DailyNewCaseFilings/CivilandFamilyLaw/CivilFiling_YYYYMMDD.csv` | New civil and family cases. Same columns without DateofDeath. Case types include "Dissolution of Marriage" and "Dissolution of Marriage with Children", with Petitioner and Respondent names and **addresses** (36 of 766 rows in the 2026-12-08 file) | Rolling, about 30 days | CSV, no login | **free/bulk** |
| Hillsborough Clerk, OR daily index: `https://publicrec.hillsclerk.com/OfficialRecords/DailyIndexes/` (D and P files) | The D file has rows with description "MARRIAGE RECORD" (54 on 2026-12-01). The P file names both parties (FRM/TO) by instrument number, with the recording date. No address | Rolling, "at least two months" (readme.txt) | Pipe-delimited, no login. **Already fetched by `fl.hillsborough.or`, but marriage rows are excluded** | **free/bulk** |
| Citrus Clerk, Bulk Data Export: `https://apps.citrusclerk.org/BulkDataExport/` | The same export the repo uses for civil cases. The form also offers court types **CP (Probate), CPWL (wills), DR (Domestic Relations)**. Returns case, party and docket CSVs for a filing-date or disposition-date window | Dispositions back to at least 1990 (per repo config) | Livewire form → export.zip, no login, no CAPTCHA. robots.txt is 404 | **free/bulk** (CP/DR types not yet tried) |
| Hernando Clerk, civil data: `https://subscriber.hernandoclerk.com/data_files/civil_data/YYYY-MM-DD.csv` | Daily file. Includes **DR / DOM REL** rows (4 of 97 on 2026-12-08, case type "DISSOLUTION") with party name and address | Daily | Pipe-delimited, no login. Already fetched by `fl.hernando.civil` | **free/bulk** |
| Hernando Clerk, OR weekly files (`.../data_files/official_records/`) | Contains MARRIAGE, DEATH CERTIFICATE and PROBATE DOCUMENTS rows (the repo config excludes them) | Weekly | CSV, no login | **free/bulk** |
| Hernando, probate data file | Paths `probate_data/`, `family_data/` and `marriage_data/` returned 404. `hernandoclerk.com` timed out or returned 503, so the subscriptions page could not be read | n/a | n/a | Not found |
| Putnam County Open Data: `https://apps.putnam-fl.com/bocc/putsubs/main.php` → `subscriptions/coc/mar_index.zip` (help: `marriages.txt`) | Marriage index, Groom \| Bride \| Book \| Page | Oct 1930 to Oct 1991 (file dated 2021-08-02, 373 KB) | ZIP, no login. robots.txt is 404 | **free/bulk** |
| Putnam ORI (`orimaster.zip`, `oriyear.zip`, `oriweekly.zip`) | Marriages from Nov 1991 on are OR doc type **MAR** (per `marriages.txt`). Already fetched by `fl.putnam.or`, with MAR excluded | 1983 to now | Pipe-delimited, no login | **free/bulk** |
| FloridaPublicNotices.com | Statewide newspaper notices, including probate notices to creditors. Fla. Stat. 50.0211 requires it to be searchable by name and case number | Current | React search app. No robots.txt (404). Terms not read; CAPTCHA not tested | **free/search-only** |
| FL DOH Bureau of Vital Statistics marriage and divorce indexes | Statewide marriage and divorce indexes (1927 on). No free online index found. Free copies on FamilySearch need a login | n/a | n/a | **not free** (login or fee) |

## Texas

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| **TX DSHS Marriage/Divorce Indexes**: `https://www.dshs.texas.gov/vital-statistics/marriage-divorce-records/marriage-divorce-indexes`. Files at `/sites/default/files/vs/index/marriage/marrYYYY-index.txt` and `/divorce/divYYYY-index.txt`. Decades before 2020 come as `.zip` | Statewide. File number, **names of both people, ages, marriage date**, place of marriage (marriage index). The divorce index adds number of children under 18, **date dissolved**, and **county name and code** of the decree. No addresses | Marriages 1966 to 2024, divorces 1968 to 2024 (1966–67 divorces unavailable). The 2024 files were last modified 2026-10-13 and 2026-10-15 | Fixed-width text or ZIP, 22 file links, no login. DSHS says the indexes are "not comprehensive" and that 2019 marriage ages contain an error. robots.txt `*` allows `/sites/default/files/` | **free/bulk** |
| Harris District Clerk, Public Datasets: `https://www.hcdistrictclerk.com/Common/e-services/PublicDatasets.aspx` | The same extracts the repo uses for civil judgments cover the **family** case system too. The cs_typ codes include DIVORCE (95000070/71 and others), ANNULMENT and DECLARE MARRIAGE VOID. The weekly "Case Index JWEB" file had 1,460 "DIVORCE WITH CHILDREN" and 1,264 "DIVORCE NO CHILDREN" rows (2026-11-28 file). JWEB carries plaintiff and defendant **addresses**; the CaseSummaryMods files carry names, filing date and judgment text | Historical files from 2000; daily, weekly and monthly updates | Tab-delimited, form postback download, no login. The overview PDF says the files are "made available at no cost". robots.txt disallows only `/edocs/public/*` search pages | **free/bulk** (the repo filters these case types out today) |
| Harris County Clerk, Marriages (Ceremonial & Informal): `https://www.cclerk.hctx.net/Applications/WebSearch/MAL.aspx` | Index fields: file number, applicant names, issued date and marriage date. The form takes an **Issued/Marriage date range** (From/To) | Ceremonial 1929-06-13 to now; informal 1970-01-02 to now | ASP.NET form, no login and no CAPTCHA for the index. Images need an account (paid copies). robots.txt disallows only `/Forms/` | **free/search-only** (a date-range search; the same pattern as the repo's `tx.harris.clerk.rp` adapter) |
| Harris County Clerk, Probate Courts: `.../WebSearch/CourtSearch.aspx?CaseType=Probate` | Case number, File Date From/To, Last/First/Middle name | Filings from 1837-11-17; images from 2008-01-01 | Same ASP.NET pattern, no CAPTCHA seen | **free/search-only** (date-range field present; not tested) |

## New York (NYC and statewide)

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| NYC Clerk marriage license index (Reclaim The Records FOIL release) on the Internet Archive: `https://archive.org/details/nycmarriageindex_1996-2017_data_csv` and `nycmarriageindex_1950-1995_data_csv` (also XLS and SQL) | Names of both parties, license date and number, borough. The data is known to be incomplete (at least 30,000 records missing, mostly 1950s and 1960s) | 1950 to 2017 | CSV ZIP (41.6 MB for 1996–2017). Marked Public Domain Mark 1.0. archive.org robots.txt disallows only `/control/` and `/report/` | **free/bulk** (stale after 2017) |
| NYC Open Data, DORIS historical vital records: `j62e-7maa` (marriage certificates) and `d8dr-nyhw` (marriage licenses) | Certificates: first/last name, soundex, county, number, date. Licenses: county, number, year only | Certificates 1866–1937; licenses 1908–1949 | Socrata API | **free/bulk** (historical only) |
| NYS DOH marriage index (outside NYC) on the Internet Archive (`New_York_State_Marriage_Index_1881` ... `_1964`, `nymarriageindex`) | Scanned index pages: names, date, place | 1881–1964 (DOH released through 1965; later years were under FOIL litigation in 2018) | Page images, no text data | **free/bulk** (images, historical) |
| NY Surrogate's Court, WebSurrogate: `websurrogates.nycourts.gov` | Probate and estate case search for all counties | n/a | Cloudflare "Just a moment" challenge, even on robots.txt | **blocked** |
| NYSCEF: `iapps.courts.state.ny.us/nyscef` | E-filed cases, including Surrogate's | n/a | Cloudflare challenge | **blocked** |
| Divorce (matrimonial) files | DRL § 235: papers may not be inspected "by any other person than a party, or the attorney or counsel of a party, except by order of the court". The limits end "one hundred years after date of filing" ([NY DRL 235](https://www.nysenate.gov/legislation/laws/DOM/235)) | n/a | n/a | **Restricted by statute** |
| NYS DOH post-1965 marriage and divorce indexes | Not public online. Reclaim's FOIL suit covered 1966–2016 marriages | n/a | n/a | Not available |

## Pennsylvania (Philadelphia, Allegheny)

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| Philadelphia Register of Wills, marriage license search: `https://www.phila.gov/departments/register-of-wills/marriage-license-search/` | Returns a license number. Needs at least one last name. Date range allowed only for 2007 and later | 1995 to now | Vue app on phila.gov (robots.txt 404). The backing host `rowlawyer.phila.gov` did not connect from here | **free/search-only** |
| Philadelphia probate (Register of Wills) | No free public online estate search found. Copies come by mail request ($20 research fee) | n/a | n/a | Not found |
| Allegheny Dept. of Court Records, Civil/Family search: `https://dcr.alleghenycounty.us/Civil/LoginSearch.aspx` | Divorce and family dockets | n/a | Public search by case number only, with a **CAPTCHA** | **blocked** |
| Allegheny Wills/Orphans' Court search: `dcr.alleghenycounty.us/wills/login.aspx` | Estates | n/a | Page says "you cannot do a case search without a login in Wills/Orphans' Court Division" | **blocked** (login) |
| Allegheny marriage records | Online search and order for licenses from 1996, with a $10 search fee charged even if nothing is found | 1885 to now | Paid | **not free** |
| WPRDC (CKAN) | Catalog searches for "probate", "divorce" and "marriage" return no relevant datasets | n/a | n/a | None |

## Connecticut

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| data.ct.gov `fy7b-hj53`, "Connecticut Vital Records — Index of Marriages, 1897-2001" | groom first and last name, bride first and last name, date, city_town. 3,322,380 rows. The date is stored as text | 1897–2001 (rows updated 2026-11-23) | Socrata SODA API. robots.txt disallows only some `/browse?` patterns. (The `internal-data.ct.gov` mirror disallows `/`; use data.ct.gov) | **free/bulk** (stale after 2001) |
| data.ct.gov `nec2-j5qx`, "Connecticut Divorce Index, 1655-1953" | Husband and wife names, town, marriage and divorce dates, court, volume/page | 1655–1953 | Socrata | **free/bulk** (historical only) |
| CT Probate Courts Case Lookup: `https://www.ctprobate.gov/case-lookup` | Decedent estates and trusts: name, case number, type, district, status. The fiduciary's contact is shown on the case | 2011-01-05 to now (incomplete before 2011) | JS form by name; no CAPTCHA seen. robots.txt allows the page. The site posted an alert about lookup accuracy | **free/search-only** |
| CT Judicial civil/family case look-up: `civilinquiry.jud.ct.gov` | Divorce (family) cases by party name | n/a | robots.txt: `Disallow: /` except `/LegalNoticeList.aspx`. Note: one page request was sent in the same command as the robots.txt check, before its result was read. No further requests were made | **blocked** (robots) |
| Marriage certificates after 2001 | Held by the 169 town clerks | n/a | Per-town request | Not free online |

## Oregon

| Source | What it holds | Status |
|---|---|---|
| OJD free case search: `https://webportal.courts.oregon.gov/portal/` (Tyler Odyssey). The portal says "registration is not required" | The search page carries a Google **reCAPTCHA** | **blocked** |
| OJCIN (full records) | Paid subscription | **not free** |
| OHA marriage and divorce records | Held by the state, with restricted access [UNVERIFIED this session]. No free online index found | Not available |

## Colorado

| Source | What it holds | Status |
|---|---|---|
| Colorado court records (probate and domestic) | The Judicial Branch access guide says online access is "not available directly through the Colorado Judicial Branch website". It is offered only through third-party vendors (LexisNexis, Tessera) ([access guide](https://www.coloradojudicial.gov/access-guide-public-records)) | **not free** |
| Statewide Marriage Index 1853–2006 and Divorce Index 1900–1939 (CDPHE cards) | On FamilySearch, which needs a login. The State Archives' own search covers marriages 1890–1939 and divorces 1880–1939 only | **not free** (login) / historical |
| publicnoticecolorado.com | Newspaper notices, including probate notices to creditors. robots.txt allows the site | **free/search-only** (terms not read) |

## Georgia (Gwinnett, DeKalb)

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| Georgia Probate Records portal: `https://www.georgiaprobaterecords.com/` (Estates/SearchEstates.aspx, Marriage/SearchMarriages.aspx, plus wills, deaths, guardianships) | Estates: county, deceased name, **deceased date range, filed date range**. Marriages: county, groom and bride names, **issued, marriage and recorded date ranges** | Varies by county | ASP.NET (Telerik) form, no login, no CAPTCHA seen. robots.txt is 404. About 110 participating counties. **Gwinnett, DeKalb, Fulton and Cobb are not in the county list** | **free/search-only** (date ranges allowed); does not cover the project's GA counties |
| Gwinnett courts portal: `portal-gagwinnett.tylertech.cloud/Portal` (Superior, including divorce, and Probate) | Case search | n/a | **CAPTCHA** on search | **blocked** |
| Gwinnett estates, via re:SearchGA | Selected estate documents | n/a | Free account login required | **blocked** (login) |
| Gwinnett Probate archived indexes and books | Digitized index books linked on `gwinnettcourts.com/probate/Records` | Historical | PDFs/images | free, historical (not reviewed) |
| DeKalb Probate Court | No official online estate or marriage search found. Third-party pages say records are viewed by appointment | n/a | n/a | Not found |

## Nevada (Washoe)

| Source | What it holds | Status |
|---|---|---|
| Washoe County Recorder self-service portal: `https://icris.washoecounty.us/ssrecorder/` (marriage certificate index) | "Only Marriage Certificate indexing data is available to view online." The disclaimer bars accessing "the system using automated tools, bots, or scraping technology" and says "Bulk downloads, systematic copying, or large-scale commercial use require prior approval and a separate licensing agreement" | **free/search-only, manual use only** (bulk needs a license) |
| Washoe District Court case inquiry: `caseinfo.washoecourts.com` (probate and family) | The connection failed from this session. The court moved to a new case system from 2026-05-01. eFlex documents need a paid subscription | Unverified / documents **not free** |

## Arizona (Mohave)

| Source | What it holds | Status |
|---|---|---|
| AZ Judicial "Public Access to Court Information": `apps.azcourts.gov/publicaccess` | Uses verification words (a CAPTCHA) before each search. Excludes "mental health and probate cases". The host did not connect from here | **blocked** |
| AZ eAccess | Account and fees | **not free** |
| Mohave Superior Court Clerk | Copies of divorce decrees, probate files and marriage abstracts by request (Kingman office) | Request only |

## Iowa (Polk, Johnson)

| Source | What it holds | Status |
|---|---|---|
| Iowa Courts Online: `https://www.iowacourts.state.ia.us/ESAWebApp/` (statewide dockets, including probate and dissolution; party role list includes "DECEASED INDIVIDUAL" and "EXECUTOR") | The site says "Registration or subscription is not required", but the TrialCourtStateWide search page carries a **reCAPTCHA** | **blocked** |
| County recorder marriage records (Polk, Johnson) | No free online index found. Iowa HHS lists a $20 fee for each record search | **not free** |
| iowanotices.org (Iowa Code 618.3A: notices must be searchable and free) | Probate notices to creditors. robots.txt is 404 | **free/search-only** (not tested) |

## West Virginia

| Source | What it holds | Range | Status |
|---|---|---|---|
| WV Archives "Vital Research Records": `https://wvculture.org/vital-records-interactive/` | Search plus scanned images of marriage certificates (groom and bride names, county, year) | Marriages to about 1973; deaths to about 1974 | **free/search-only** (historical). robots.txt has no disallow for `*` |
| Probate (fiduciary) records and later marriages | Held by the 55 county clerks; no statewide online source found | n/a | Not found |

## Maryland (Baltimore City, Prince George's)

| Source | What it holds | Range | Access / format | Status |
|---|---|---|---|---|
| **Register of Wills Legal Notices**: `https://registers.maryland.gov/LegalNotice/Notices/NoticeSearch.aspx` | Statewide (all 23 counties plus Baltimore City). Full text of published estate notices: notice type (notice of appointment, notice to creditors, unknown heirs, small estate), estate number, decedent, **date of death**, personal representative with **address**, and the claims deadline language. Filters: county, publication date range, date of death, party name | Last 30 days by default (1,550 notices listed on 2026-12-09) | ASP.NET form, no login, no CAPTCHA. robots.txt is 404 | **free/search-only, but date-range by county gives near-bulk** |
| Register of Wills Estate Search: `https://registers.maryland.gov/RowNetWeb/Estates/frmEstateSearch2.aspx` | Decedent name, estate number, status, type, date of death, date of filing, personal representative, attorney, docket history | 1998 to now, all estates | Form fields include **DateOfFilingFrom/To**, county, type and status. 500-row cap per search. No CAPTCHA | **free/search-only** (narrow date windows per county stay under the cap) |
| MD State Archives marriage index (MSA SE144) via Reclaim The Records on the Internet Archive (`reclaim-the-records-maryland-marriages-index-2005-2013-msa-se-144`) | Index pages with county codes 01–24 | All counties 1990–2011; Anne Arundel and Montgomery to 2013 | PDF and page images (OCR text is thin) | **free/bulk** (images, stale) |
| MD Judiciary Case Search (divorce and marriage-related cases) | Earlier notes: 403 to curl, plus CAPTCHA | n/a | n/a | **blocked** |

## Illinois (Cook)

| Source | What it holds | Status |
|---|---|---|
| Cook County Circuit Clerk Online Case Search: `casesearch.cookcountyclerkofcourt.org` (Domestic Relations; Probate docket; Probate will search) | robots.txt and the landing page both returned an F5 "Request Rejected" page | **blocked** |
| Cook County Clerk (vital records: marriages) | The `cookcountyclerkil.gov` robots.txt is Cloudflare-managed and disallows `ClaudeBot` and other AI crawlers (`ai-train=no`). No pages were fetched there. Genealogy copies are sold on its genealogy site [UNVERIFIED] | **not used** |
| IDPH marriage and divorce data on the IL data portal (`kwwu-fmgg`, `hzm8-4td4`, `kgqx-pp6h`) | County and state counts only, no names | Aggregate only |
| IL Statewide Marriage Index 1763–1900 (ilsos.gov) | Historical; the host did not connect from here | Not checked |

## Hawaii

| Source | What it holds | Status |
|---|---|---|
| HI DOH vital records | HRS 338-18(d) makes "index data" (name, sex, event type) public, but no online index was found on health.hawaii.gov. DOH holds divorce records only for 1951–2002; later divorces are with the circuit courts | No online index found |
| Hawaii Board of Health Marriage Record Indexes 1909–1989 | On FamilySearch (needs a login) | **not free** (login) |
| eCourt Kokua (Judiciary case search, including probate and non-confidential family) | The 2026 user manual shows a reCAPTCHA in the search form. The search host did not connect from here | **blocked** |

---

## Cross-state notes
- **Divorce is the most restricted record type.** NY seals it by statute (DRL 235). In most other states it sits in court systems that use CAPTCHAs (OR, IA, AZ, HI, PA Allegheny, GA Gwinnett). The free divorce data found comes from Florida clerk daily files (Hillsborough, Hernando, Citrus DR), the Harris District Clerk datasets, and the TX DSHS divorce index.
- **Marriage records are held by counties** in FL (clerk OR), GA (probate court), NV (recorder), AZ (superior court clerk), IA (recorder), CT (town clerk) and PA (Register of Wills / Orphans' Court). Free statewide marriage indexes found: TX (1966–2024, current to 2024) and CT (to 2001). NYC's index runs to 2017.
- **Probate**: free current feeds exist for Hillsborough (daily CSV) and Maryland (statewide notices plus estate search). Search-only sources: Harris, CT, Georgia's partner counties, Citrus (bulk export).
- Newspaper notice-to-creditor sites exist in most of these states (FL, CO, IA confirmed reachable). Their terms were not read and their CAPTCHAs were not tested, so treat them as candidates only.

## Best five to build first
1. **Hillsborough daily probate and family CSVs** (`publicrec.hillsclerk.com`). These are the only current free files found with decedent name, **date of death**, address and case number, published every day. The family file adds dissolution filings with addresses. The host is the one the repo already uses. The files roll off after about 30 days, so the adapter needs a daily pull.
2. **Florida clerk files the repo already fetches.** Turn on the excluded rows: MARRIAGE RECORD in Hillsborough OR, MARRIAGE and PROBATE DOCUMENTS in Hernando OR, MAR plus the 1930–1991 marriage index in Putnam, DR rows in Hernando civil, and CP/DR in the Citrus bulk export. This is mostly a config change, but it reverses the repo's current data-minimization exclusions, so the owner has to approve it.
3. **TX DSHS marriage and divorce index files** (1966/1968–2024). Statewide bulk text files with names, ages, dates and county. They support spouse linking and "divorced, which county" checks for every Texas debtor. One fixed-width parser covers both files.
4. **Harris District Clerk family case types**. The datasets already download; the adapter only needs to keep the divorce, annulment and void-marriage codes. The weekly JWEB file carries party addresses. A Harris County Clerk marriage and probate date-range search could follow, using the RP adapter pattern.
5. **Maryland Register of Wills Legal Notices plus Estate Search.** Statewide, so it covers Baltimore City and Prince George's. Free and without CAPTCHA; the notices carry date of death, personal-representative address and claim-deadline text. Searching in date windows per county keeps results under the 500-row cap. Use spaced requests, as with the Harris adapter.

Next tier: NYC marriage index 1950–2017 (archive.org, public domain mark), the CT marriage index (data.ct.gov), the Georgia probate portal (date-range estates; not Gwinnett or DeKalb) and the CT probate lookup (by name).

## Blocked or not checked
- **Blocked by Cloudflare or WAF:** NY WebSurrogate, NYSCEF, Cook County Circuit Clerk case search.
- **Blocked by CAPTCHA:** Oregon OJD portal, Iowa Courts Online, AZ Public Access, Gwinnett Tyler portal, Allegheny DCR, Hawaii eCourt Kokua, and the MD Judiciary (earlier notes).
- **Blocked by login:** Allegheny Wills/Orphans', re:SearchGA, FamilySearch (CO, FL, HI indexes).
- **Blocked by robots or terms:** CT Judicial civilinquiry (robots), Washoe iCRIS (terms bar bots and bulk without a license), Cook County Clerk (robots names ClaudeBot).
- **Did not connect from this session:** `hernandoclerk.com` (503 or timeout), `rowlawyer.phila.gov`, `caseinfo.washoecourts.com`, `apps.supremecourt.az.gov`, `ilsos.gov`, and `jimspss1.courts.state.hi.us:8080`.
