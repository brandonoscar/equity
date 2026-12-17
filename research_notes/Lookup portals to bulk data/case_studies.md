# Case studies: how projects turned lookup-only US records portals into bulk datasets

Scope note for the report writer: this file covers *methods* (how each project got from a
name-or-number lookup to bulk), not tool lists; the tools in `reports/Open source tools for
records data.md` and `reports/Free deal feeds and open tools.md` are referenced only where a
method needs them. Research date 2026-12-17. GitHub repo metadata (licence, last push, stars,
archived flag) was read from the GitHub search API on 2026-12-17; per-repo API calls were
blocked in this session. Several primary pages (Eviction Lab methods and 2022 methodology PDF,
Maryland Case Search FAQ, MuckRock, Pew's data-sharing fact sheet) returned HTTP 403 to both
WebFetch and curl, so facts from them come from search-engine extracts of those pages and are
marked "(search extract)".

Method vocabulary used below: **date-range search** (query the portal by filing date, page
through results), **case-number enumeration** (generate every possible case number from the
court's numbering pattern), **query splitting** (split a capped search into narrower searches
until every bucket is under the cap), **daily feed** (RSS, docket emails, daily extract),
**records request** (public-records/FOIA or court-administrator data request), **data-sharing
agreement (DSA)**, **purchase** (vendor or court bulk sale), **crowdsourcing**.

## Which methods produced complete, ongoing data, and which were one-off? (project case studies)

### Takeaway
Ongoing, near-complete coverage came from three patterns: (1) an official feed or extract the
court already publishes (RSS, case-mail emails, date-range extract files) polled on a schedule,
(2) exhaustive scraping that is *provably* complete because it enumerates case numbers or splits
capped searches recursively, re-run daily, and (3) a data-sharing agreement delivering daily or
periodic extracts. Records requests and vendor purchases produced large but one-off or slowly
refreshed snapshots (Eviction Lab's national file, ProPublica/Texas Tribune's 1.45M justice-court
records, Debt Collection Lab's state files). Scraping-only projects run by small teams tend to go
dormant or get archived (Case Harvester archived 2026-08-23; Big Local News court-scraper last
pushed 2022-12-13), while the ones that last (CourtListener) layer official free channels,
crowdsourcing and paid purchases.

### Cited Findings

#### 1. Free Law Project: CourtListener, RECAP, Juriscraper, bulk data
- **What:** federal dockets, docket entries and documents (RECAP Archive), plus appellate opinions and, for Texas, appellate dockets. The archive holds "hundreds of millions of docket entries" and "millions of documents", and typically gains about 100,000 new docket entries, thousands of documents and hundreds of dockets a day — [CourtListener federal coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/federal-cases-and-filings)
- **Method, layered (ten channels):** (1) Supreme Court site tracked "within minutes"; (2) the RECAP browser extension, used by about 30,000 people, copies each user's PACER purchases to the archive; (3) `@recap.email` addresses receive PACER ECF notification emails ("Each time they get a notification from PACER, we get it too"); (4) special scrapers for cases with alerts or high interest; (5) PACER Fetch APIs used by organisations; (6) client work: "we purchase thousands of items from PACER, which we add to the RECAP Archive"; (7) a nightly opinion scraper ("Each night we download all documents that clerks mark" as opinions/orders in district and bankruptcy courts); (8) PACER RSS feeds, "crawled continually"; (9) a basic metadata scraper for all new district and bankruptcy cases "shortly after they are filed"; (10) social-media bots whose purchases are contributed — [CourtListener federal coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/federal-cases-and-filings)
- RECAP will not upload documents from sealed cases, and users can switch uploads off while still receiving free copies — [RECAP FAQ](https://free.law/recap/faq) (search extract)
- **State appellate (Texas) method:** "Our scraper visits the public TAMES pages for each Texas appellate court every hour", and CourtListener also parses TAMES "case-mail" update emails; TAMES itself publishes roughly once a day and rarely on weekends; coverage is 1900 to present for the Supreme Court, Court of Criminal Appeals and 15 courts of appeals — [CourtListener state coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/state-court-cases-and-filings)
- **Expansion status:** "In 2026, we are collecting content from high and appellate courts at the five most populous states: California, New York, Texas, Florida, and Pennsylvania", with Delaware Chancery and the next most populous states targeted for 2027; no state trial-court dockets are described — [CourtListener state coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/state-court-cases-and-filings)
- Juriscraper supported every state court of last resort plus dozens of intermediate appellate courts as of 2014 — [free.law 2014](https://free.law/2014/08/12/courtlistener-and-juriscraper-now-support-all-state-courts-of-last-resort/)
- **Code and licence:** Juriscraper is BSD-2-Clause, last pushed 2026-12-17, 677 stars (GitHub search API) — [freelawproject/juriscraper](https://github.com/freelawproject/juriscraper). The CourtListener server is AGPL-3.0 (already noted in the earlier report) — [CourtListener LICENSE](https://raw.githubusercontent.com/freelawproject/courtlistener/main/LICENSE.txt)
- **Problems:** in 2023 a court warned filers about sharing PACER credentials and naming a provider as a secondary notification email recipient; FLP replied that its systems hold no user credentials — [free.law 2023-07-13](https://free.law/2023/07/13/court-warnings-about-our-systems/) (search extract). Bulk files and API limits are covered in the earlier reports and not repeated here — [bulk data](https://wiki.free.law/c/courtlistener/help/api/bulk-data/bulk-legal-data)
- **Status:** active.

#### 2. Princeton Eviction Lab (national eviction database and Eviction Tracking System)
- **Records requests:** requests ran from June 2016 to January 2019; the Lab "obtained eviction records for 19 states and eight counties", including records other researchers had already collected for Washington State, Philadelphia County, and Johnson and Wyandotte Counties, Kansas — [Eviction Lab Methodology Report 2022](https://evictionlab.org/docs/Eviction_Lab_Methodology_Report_2022.pdf) (search extract; PDF returned 403)
- **Purchase:** it bought "more comprehensive datasets of public eviction records" from LexisNexis Risk Solutions, which "conducts automated and in-person bulk collection of records from local civil and housing courts in most states", and from American Information Research Services Inc. — [Methodology Report 2022](https://evictionlab.org/docs/Eviction_Lab_Methodology_Report_2022.pdf) (search extract)
- **Cleaning and validation:** records were "cleaned, stripped of duplicates and commercial eviction cases, geocoded, and validated against publicly-available data sources published by county- and state-court systems"; gaps were filled with modeled estimates — [Eviction Lab methods](https://evictionlab.org/methods/); [Help & FAQ](https://evictionlab.org/help-faq/) (search extracts)
- **Scale:** the site reports over 99.9 million eviction-related records; informal evictions are not captured — [Help & FAQ](https://evictionlab.org/help-faq/) (search extract)
- **Eviction Tracking System (ongoing):** sites were chosen because they "have the data infrastructure that allow us to track evictions" (online court records); monthly updates; addresses matched to Regrid and other parcel data — [ETS methods](https://evictionlab.org/eviction-tracking/methods/) (search extract). Coverage counts conflict: 38 city areas and 10 states in the 2025 report — [ETS report 2025](https://evictionlab.org/ets-report-2025/); "11 states and 43 cities" on a dev page — [dev.evictionlab.org](https://dev.evictionlab.org/eviction-tracking/)
- **Code:** the Lab's `addrust` address parser is MIT (covered in the earlier report) — [EvictionLab/addrust](https://github.com/EvictionLab/addrust/blob/HEAD/README.md)
- **Status:** national file is a historical snapshot (one-off, purchased); ETS is ongoing.

#### 3. LSC Civil Court Data Initiative (CCDI)
- **Primary method:** "The primary method is collecting court records from court lookup websites", searching "by date or by case number"; where a court has no date search, CCDI identifies "a pattern for assigning case numbers" and writes software to list every possible case number and fetch each record. Coverage is "from 2016 through the present", across "the full lifecycle from filing through case closure" — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- **Data-sharing agreements:** CCDI works "directly with the courts in multiple jurisdictions", "often governed by a data-sharing agreement", receiving bulk extracts updated periodically or **daily extracts of cases with prior-day activity**; it also takes records from software developers who give them to LSC "free of charge"; DSAs are "preferred" because scraped records carry more inaccuracies — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology). The FAQ adds "including purchasing records where necessary" — [CCDI FAQ](https://civilcourtdata.lsc.gov/about/faq) (search extract)
- **Validation:** yearly filing counts by county and case type are compared to court annual reports; a yearly representation rate deviating more than 10% from the multi-year average is flagged — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- **Problems disclosed:** sealing or masking after filing makes scraped counts differ from official ones; if a court "changes or inconsistently follows its numbering scheme... our software will not capture the full caseload"; case types get reclassified; judgment details often sit only in free-text docket entries, so "our data will never fully capture every judgment" — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- **Scale (conflicting):** "nearly 60 public court websites" — [LSC CCDI page](https://lsc.gov/initiatives/civil-court-data-initiative); "over 1,200 counties in more than 30 U.S. states and territories" — [About CCDI](https://civilcourtdata.lsc.gov/about) (search extracts; different dates)
- **Code:** none published that was found. No source found naming January Advisors as CCDI's scraping contractor.

#### 4. January Advisors (Houston) and the Harris County justice courts
- January Advisors assembled a twenty-year Harris County eviction dataset "using data taken directly from the Harris County Justice of the Peace Court" — [BigMarker webinar listing](https://www.bigmarker.com/conferences/2d732be4a026/reviews/new) (search extract); its Harris County Eviction Dashboard shows de-identified filings from 2020-01-01 — [New America](https://www.newamerica.org/future-land-housing/reports/eviction-event-case-studies/houston-texas-how-access-to-eviction-filing-data-helped-hold-decision-makers-accountable)
- **The official bulk channel that exists:** Harris County's "JP Public Data Extract Service" lets anyone pick Civil or Criminal, a court (all courts or each precinct/place), a From/To date range, and a format (tab-delimited, CSV or XML), with published file-layout specifications; no fee or login is shown on the form — [Harris County JP Public Extracts](https://jpwebsite.harriscountytx.gov/PublicExtracts/search.jsp)
- Media cite January Advisors for 81,468 Harris County eviction filings in 2023 — [ABC13](https://abc13.com/post/harris-county-residents-face-eviction-evictions-rice-universitys-kinder-institute-data/14261778/)
- A 2026 Rice Kinder Institute study of 320,000+ Harris County eviction cases reports gaps in court records that hinder tracking outcomes and appeals — [Rice News](https://news.rice.edu/news/2026/rice-research-reveals-gaps-harris-county-eviction-court-records)
- January Advisors' principal Jeff Reichman is a named author of Princeton's Debt Collection Tracker — [Debt Collection Lab](https://debtcollectionlab.org/get-the-data); an August 2024 paper by him links debt and eviction records to households (773 Harris County cases; 1 in 3 defendants had a household member also sued) — [Enriching court data](https://student-debt-research--debt-collection-lab.netlify.app/docs/enriching-court-data.pdf) (search extract)
- **Code:** the firm's public GitHub has a `gcad-scraper` ("Scraper for GCAD parcel data - historical ownership, assessed values, and homestead exemption", last pushed 2021-07-19, no licence shown) but no court scraper was found — [januaryadvisors on GitHub](https://github.com/januaryadvisors/gcad-scraper)

#### 5. Big Local News (Stanford): court-scraper
- `court-scraper` is "A Python library that downloads case information from U.S. county courts"; ISC licence; 91 stars; **last pushed 2022-12-13**; not archived — [biglocalnews/court-scraper](https://github.com/biglocalnews/court-scraper) (metadata via GitHub search API)
- **Methods:** search by a single case number or a file of case numbers, and `search_by_date(start_date, end_date)` "to scrape data for one or more days" where the platform supports it; some sites accept case-type filters (the Wisconsin example uses `CV`, `SC`); platforms include OSCN; Selenium scrapers run headless; no CAPTCHA solving or throttling is documented — [court-scraper usage](https://court-scraper.readthedocs.io/en/latest/usage.html)
- A Cuyahoga County project lists Big Local News's command-line tool as one way to get electronic court records — [cuyacourts about](https://nmolivo.github.io/cuyacourts/about.html) (search extract)
- Nieman Lab (2024): criminal court records sit in "archaic public access portals that can only pull files one by one", and bulk data is "hardly ever possible" from county sites — [Nieman Lab](https://www.niemanlab.org/2024/10/why-criminal-courts-are-still-a-black-box-for-data-journalists/) (search extract)

#### 6. Measures for Justice
- MFJ acquires data by approaching state and local leaders, "often traveling county by county"; staff "often have to travel in person to request public records from local agencies" — [Fortune 2017](https://fortune.com/2017/05/25/mark-zuckerberg-google-measures-for-justice/); [Route Fifty 2017](https://www.route-fifty.com/tech-data/2017/05/criminal-justice-data-systems/138138/) (search extracts)
- Its New York data landscape report drew on data-sharing agreements obtained from state agencies — [MFJ New York report](https://issuu.com/measuresforjustice/docs/new_york_data_landscape_report_) (search extract); MFJ and NCSC launched a National Court Open Data Standards Project in 2018 — [MFJ news](https://measuresforjustice.org/news/2018-06-26-ncsc-and-mfj-join-forces)
- Example of the court side: Washington court rule GR 31(g)(1) requires a JISC-approved dissemination contract for bulk JIS records from the state AOC — [WA courts data access](https://www.courts.wa.gov/wsccr/data-access-sharing-development/) (search extract)
- Method class: in-person records requests and DSAs; criminal data, not civil judgments.

#### 7. Georgetown Civil Justice Data Commons (CJDC)
- CJDC holds data "gathered from courts, legal service providers, and other civil law institutions"; its pilot with Pew "obtained seventeen court datasets"; data goes "to authorized researchers on a secure data platform"; it "is currently closed for new access applications" — [CJDC](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/)
- **Franklin County, Ohio scraper:** the court said "the most efficient method of them providing data to us was scraping their public site ourselves"; Python with Selenium and BeautifulSoup; the page says to use the code only "if you have permission from a court to scrape their site!" — [CJDC Data & Code](https://www.law.georgetown.edu/tech-institute/initiatives/georgetown-justice-lab/civil-justice-data-commons/knowledge-base/data-code/). Repo: no licence, last pushed 2023-10-12 — [franklin_county_court_scraper](https://github.com/Civil-Justice-Data-Commons/franklin_county_court_scraper)
- Pew's Philadelphia eviction-outcome analysis (2022) used Philadelphia Municipal Court data made available through CJDC — [Pew 2022](https://www.pew.org/en/research-and-analysis/articles/2022/11/02/eviction-court-outcomes-in-philadelphia-differ-by-type-of-landlord) (search extract)

#### 8. ProPublica and the Texas Tribune (debt-collection suits)
- **Texas 2020 (Oportun):** seven large counties post justice-court filings online (Collin, Denton, El Paso, Fort Bend, Harris, Tarrant, Travis) and were collected "through web scraping and public records requests"; the newsrooms "sent public records requests to more than a dozen individual courts in Bexar, Dallas and Hidalgo counties"; result: "1.45 million court records from 62 justice courts", January 2015 to June 30, 2020, covering nine of the ten largest counties — [KSAT/Texas Tribune](https://www.ksat.com/news/texas/2020/08/31/oportun-inc-has-filed-nearly-10000-lawsuits-this-year-against-lower-income-texans-this-is-how-we-found-out/)
- **Why:** the state's central system excludes justice courts, most of the 254 counties "don't post justice records online", and justice courts report only monthly totals, not case-level data, to the Office of Court Administration — [KSAT/Texas Tribune](https://www.ksat.com/news/texas/2020/08/31/oportun-inc-has-filed-nearly-10000-lawsuits-this-year-against-lower-income-texans-this-is-how-we-found-out/)
- **Problems:** Dallas County said for weeks it could not produce records before releasing them; Hidalgo "did not provide any records"; Collin and El Paso had no addresses; Bexar had one row per status change; Oportun appeared in 70+ name variants; "Obtaining the records was more time-intensive than analyzing them." — [KSAT/Texas Tribune](https://www.ksat.com/news/texas/2020/08/31/oportun-inc-has-filed-nearly-10000-lawsuits-this-year-against-lower-income-texans-this-is-how-we-found-out/)
- **2014–2015 "So Sue Them":** state court data for Essex County NJ (Special Civil Part), Cook County Circuit Court and Missouri Associate Circuit Courts; datasets sold or shared through the ProPublica Data Store — [ProPublica](https://www.propublica.org/article/so-sue-them-what-weve-learned-about-the-debt-collection-lawsuit-machine); [Data Store](https://projects.propublica.org/datastore/#debt-collection-datasets) (search extracts; acquisition method per court not confirmed)
- **Status:** one-off investigations; no ongoing feed.

#### 9. Pew Charitable Trusts (debt-collection research)
- Pew's national debt-suit figures come from court statistical reports and dashboards (2013, 2018, 2021, 2022), not case-level scraping; 2022 was dropped because few states had reported it; the 2023 analysis covered nine states — [Pew 2023](https://www.pewtrusts.org/en/research-and-analysis/articles/2023/09/18/debt-collection-cases-continued-to-dominate-civil-dockets-during-pandemic?amp=1) (search extract)
- Case-level work went through partners: the CJDC pilot (17 court datasets) — [CJDC](https://www.law.georgetown.edu/tech-institute/programs/civil-justice-data-commons/); and Pew's 2021 article on the Debt Collection Lab — [Pew 2021](https://www.pew.org/en/research-and-analysis/articles/2021/10/27/new-project-illuminates-data-about-debt-claims)
- Pew published guidance for courts on sharing civil data with third parties (2023) — [Pew fact sheet](https://www.pew.org/en/research-and-analysis/fact-sheets/2023/09/how-to-share-civil-justice-data-with-third-parties-to-improve-public-knowledge-over) (title only; page returned 403)

#### 10. Princeton Debt Collection Lab (Debt Collection Tracker)
- "We rely on data scraping and FOIA requests with courts to access and clean the data"; courts or others can contribute data by email — [Debt Collection Lab: Get the data](https://debtcollectionlab.org/get-the-data) (read 2026-12-17)
- **Coverage and freshness:** Arizona Jan '21–Mar '25; California Jan '09–Nov '23; Colorado Jan '21–Dec '24; Connecticut Jan '21–Jan '25; Indiana Jan '21–Dec '24; Minnesota Jan '21–Jan '26; Missouri Jan '21–Jan '25; North Dakota Jan '21–May '26; Ohio Jan '21–Dec '24; Texas Jan '21–Feb '25; Virginia Jan '21–Oct '24; downloads offered for seven of them — [Debt Collection Lab](https://debtcollectionlab.org/get-the-data)
- Licence: none stated (earlier report flagged "ask first").

#### 11. Maryland: Case Harvester / Case Explorer (Open Justice Baltimore)
- **Method (query splitting):** the spider "finds new case numbers by submitting search queries and iterating through results"; because "the MJCS only returns a maximum of 500 results", capped queries are split into narrower ones recursively until the search is exhaustive; the scraper stores full case HTML in S3 with version timestamps; each new S3 object triggers a parser Lambda; parsed data lands in PostgreSQL — [CaseHarvester README](https://github.com/openjusticebaltimore/CaseHarvester/blob/master/README.md)
- **Sharing instead of re-scraping:** "please do not run your own instance so that MJCS is spared unnecessary load"; data offered via mdcaseexplorer.com (REST and GraphQL), monthly table exports, and direct database clones for AWS users — [CaseHarvester README](https://github.com/openjusticebaltimore/CaseHarvester/blob/master/README.md)
- **Status and licence:** GPL-3.0; **archived 2026-08-23** (both Case Harvester and Case Explorer) — [dismantl/CaseHarvester](https://github.com/dismantl/CaseHarvester); [dismantl/CaseExplorer](https://github.com/dismantl/CaseExplorer) (GitHub search API)
- **Pushback:** Maryland Case Search added a CAPTCHA in November 2021, described as "a short-term solution while the Judiciary works to replace it with a more reliable bot detection program" — [MSBA news](https://archived.msba.org/news/maryland-judiciary-case-search-captcha) (search extract; page returned 503); Open Justice Baltimore filed a records request in September 2021 for correspondence about Case Harvester and reCAPTCHA — [MuckRock](https://www.muckrock.com/foi/maryland-154/implementation-of-recaptcha-on-md-case-search-119332/) (search extract; outcome not read). The earlier repo report already rules Case Search off-limits under the no-CAPTCHA rule — [MD Case Search FAQ](https://www.mdcourts.gov/casesearch2/faq)
- Older: BNIA's Close-Crawl scraped Maryland foreclosure cases from Case Search; MIT, archived, last pushed 2017-08-31 — [BNIA/Close-Crawl](https://github.com/BNIA/Close-Crawl)

#### 12. Oklahoma OSCN: Open Justice Oklahoma and others
- OJO collects data "through a variety of methods including webscraping and database file downloads"; OSCN is available "in near-real time"; ODCR is a second court source — [ojodb vignette](https://openjusticeok.r-universe.dev/ojodb/doc/vignette-pulling-data.Rmd) (search extract)
- `oscn_scrape()` visits one case page, recognises the tables in its HTML and uploads them; `oscn_scrape_all()` exists; some case types are refreshed by scheduled scripts, most manually — [ojo oscn_scrape_open.R](https://rdrr.io/github/openjusticeok/ojo/src/R/oscn_scrape_open.R) (search extract)
- Code for Tulsa's `oscn-query` is a separate Python scraper — [codefortulsa/oscn-query](https://github.com/codefortulsa/oscn-query); the `oscn` PyPI parser is covered in the earlier report — [PyPI oscn](https://pypi.org/project/oscn/)

#### 13. Wisconsin CCAP / WCCA
- Wisconsin sells a REST interface to circuit-court data ($5,000 a year in the 2010 agreement, per the earlier repo report) — [WCCA REST help](https://wcca.wicourts.gov/rest-help.html) (page body not retrievable this session)
- court-scraper's docs use Wisconsin case-type filters (`CV`, `SC`) as an example — [court-scraper usage](https://court-scraper.readthedocs.io/en/latest/usage.html); a 2026 unlicensed hobby scraper exists — [amclaude/wcca-court-scraper](https://github.com/amclaude/wcca-court-scraper)

#### 14. Harris County District Clerk (Texas)
- The clerk asks "commercial customers who run data scraping scripts" to ease slowdowns by using its **Public Datasets**, which provide "a large quantity of information for download", and now requires a registered login for case search — [hcdistrictclerk.com](https://www.hcdistrictclerk.com/eDocs/Public/search.aspx) (search extract; passage not re-found on fetch)
- A commercial Apify actor scrapes "today's" Harris civil filings — [Apify](https://apify.com/automation-lab/harris-county-court-records-scraper/examples/today-civil-filings)

#### 15. Tyler Odyssey portals (Texas): Open Austin indigent-defense-stats
- Scrapes "sites using Tyler Technology's Odyssey court records database software"; a CSV holds the Odyssey link and version for each Texas county (Hays is the default); it "scrapes all of the judicial officers for each day within the period" (date range x judicial officer), saves raw HTML per county, then sends cleaned JSON to CosmosDB; MIT; last pushed 2026-11-18; 31 stars — [open-austin/indigent-defense-stats](https://github.com/open-austin/indigent-defense-stats)

#### 16. Pennsylvania (Philadelphia, Allegheny, statewide)
- The Housing Alliance of Pennsylvania built its statewide eviction analysis (2019–2025) from "a public data request from the Administrative Office of Pennsylvania Courts (AOPC)", analysable at state, county, magisterial district court and ZCTA level; Philadelphia is not in the AOPC data and was filled from Eviction Lab and LSC — [Housing Alliance PA](https://housingalliancepa.org/eviction-data-report/) (search extract)
- AOPC added magisterial-district landlord-tenant cases to its online docket in 2013 — [InfoDocket](https://www.infodocket.com/?p=25441) (search extract)
- No open-source scraper of the UJS portal or of Philadelphia Municipal Court was found.

#### 17. South Carolina: NAACP v. Kohn (scraping ban turned into a data feed)
- The NAACP scraped the South Carolina Public Index to find tenants facing eviction; Court Administration imposed a "blanket ban on scraping the Public Index"; suit filed August 2022; a 2023-01-10 ruling held the ban could violate the First Amendment; settlement (2023-09-13): Court Administration provides **historical eviction records and "timely access to all new eviction filings"** — [ACLU press release](https://aclu.org/press-releases/aclu-and-naacp-secure-access-to-public-eviction-records-in-data-scraping-case); [ACLU 2023 ruling](https://aclu.org/press-releases/federal-judge-rules-ban-automated-data-collection-could-violate-first-amendment)
- Court Administration "also uses technical means to prevent scraping" — [SCETV 2022](https://scetv.org/stories/2022/state-court-administration-faces-legal-challenge-data-scraping-ban) (search extract)

#### 18. Detroit 36th District Court (journalist scraping)
- A writer scraped most of the court's cases; the court then added a CAPTCHA that appears after clicking into a case (not on search), which the administrator called part of general security updates — [Jezebel 2019](https://jezebel.com/what-doesnt-detroits-courthouse-want-you-to-know-1831847535) (search extract)

#### 19. Code for America: Clear My Record
- Data came by **bulk extract under state law, not scraping**: the tool analyses "bulk criminal history data sets provided to county District Attorneys by the California Department of Justice"; early on CfA called bulk access "the biggest risk"; the partnership "facilitated a state-level process to provide county jurisdictions with bulk access" — [OECD OPSI](https://oecd-opsi.org/innovations/clear-my-record/) (search extract)
- At CADOJ's recommendation the pilot ran on-premises for privacy and security — [AWS APN blog](https://aws.amazon.com/blogs/apn/cloud-for-a-cause-how-clear-my-record-helps-californians-reintegrate-into-their-communities/) (search extract); all 58 counties had access by 2020-07-01 under AB 1793 — [Code for America](https://codeforamerica.org/?p=1208); 144,000 convictions reduced, dismissed or sealed — [Code for America](https://www.codeforamerica.org/news/record-clearance-at-scale-how-clear-my-record-helped-reduce-or-dismiss-144-000-convictions-in-california). Code: [codeforamerica/BEAR](https://github.com/codeforamerica/BEAR) (licence not verified)

#### 20. OpenCorporates (business registries)
- Rules: "We also prioritise the use of open, bulk data (e.g. in CSV or XML format) or APIs over other approaches to obtaining data such as web scraping"; only "freely available, publicly owned sources"; persistent identifiers are a prerequisite; each source is checked for restrictive re-use terms; for Texas it chose the Comptroller's open data files over a register that charged per search; jurisdictions without a usable source are put on hold while partners push for open data — [OpenCorporates blog part 1](https://blog.opencorporates.com/2017/04/11/from-company-register-to-standardized-open-data-our-processes-explained-part-1-scouting-for-data)
- Three collection methods: data dumps, APIs and web scraping (automated searching and browsing of register sites, parsing pages or PDFs); broken scrapers raise alerts and are fixed — [OpenCorporates blog part 3](https://blog.opencorporates.com/2018/11/28/from-company-register-to-standardized-open-data-our-processes-explained-part-3-development) (search extract)
- Germany (non-US, method only): iterating through **sequentially numbered official notices** and parsing court and company number — [GIJN 2019](https://gijn.org/stories/how-they-did-it-gathering-data-on-over-5-million-german-companies/) (search extract)
- Data terms: ODbL plus "Permitted Users" (covered in earlier reports) — [OpenCorporates terms](https://opencorporates.com/terms-of-use-2/)

#### 21. Small single-court eviction scrapers on GitHub (for reference)
- Cleveland Municipal Court (Selenium, no licence, 2022) — [sdl60660/cleveland_eviction_scraper](https://github.com/sdl60660/cleveland_eviction_scraper); Colorado counties (2020) — [jonathanlamar/case-scraper](https://github.com/jonathanlamar/case-scraper); metro Atlanta counties by the AJC news apps team (2021) — [NewsappAJC/eviction_scrapers](https://github.com/NewsappAJC/eviction_scrapers); Nebraska e-Services (CC0, 2026-06) — [amsclark/NECourtsE-ServicesEvictionScraper](https://github.com/amsclark/NECourtsE-ServicesEvictionScraper); evictdb (MIT, 2021) — [evictdb/evict-scrape](https://github.com/evictdb/evict-scrape) (all metadata via GitHub search API)

#### 22. Recorder / tax-sale investigations
- WABE's Fulton County tax-auction investigation reviewed 300+ tax-auction cases by hand using Superior Court records, eviction filings and property-sale documents (not a scraper) — [WABE](https://www.wabe.org/investigation-fultons-property-tax-collection-ensnares-black-families-homes-and-wealth/) (search extract)
- A University of Texas HUD-funded report studied heirs' property among tax-foreclosed parcels in Tarrant and Dallas counties (2019–2022) — [UT report](https://law.utexas.edu/faculty/uploads/publication_files/way-final-hud-project-report-heirs-property-and-tax-foreclosures.pdf) (search extract; data acquisition method not read)

### Inferences
- **Complete-and-ongoing requires a completeness proof.** The projects that can claim completeness either enumerate (CCDI's constructed case numbers; Case Harvester's recursive splitting under the 500-result cap) or consume a feed that lists *every* new item (PACER RSS, TAMES case-mail, a daily DSA extract, Harris JP date-range extracts). Name search alone never gave completeness to anyone in this set. For equity this suggests every lookup-only adapter should state which completeness proof it uses (date-window walk, number walk, split-until-under-cap, or feed) and record per-window counts so gaps are visible.
- **One-off sources:** records requests (Eviction Lab 2016–2019, ProPublica/Tribune 2020, Housing Alliance PA AOPC request), vendor purchases (LexisNexis Risk, AIRS) and the Debt Collection Lab's files all stop at a date. Most Debt Collection Lab states end in 2024–early 2025; only Minnesota and North Dakota run into 2026.
- **Small-team scraping decays:** Case Harvester (archived 2026), court-scraper (no push since 2022), Close-Crawl (archived 2017), Franklin County scraper (2023) and the GitHub eviction scrapers are mostly dormant. The live ones (juriscraper, indigent-defense-stats) have institutional owners. A small team should expect to own maintenance, which favours official extract channels where they exist.
- **Most reusable for equity (allowed methods only):** (a) Harris JP-style date-range extract forms (plain search-form POSTs returning CSV) and clerk "Public Datasets"; (b) RSS/email notice parsing (PACER RSS, TAMES case-mail, recorder emails); (c) CCDI's case-number construction for date-less portals; (d) Case Harvester's recursive query splitting for capped result lists, plus storing raw HTML with fetch timestamps and parsing separately; (e) Open Austin's date x judicial-officer walk for Tyler Odyssey; (f) OpenCorporates' source-selection rules (bulk/API first, persistent IDs, terms check, hold the jurisdiction otherwise); (g) the "share one scrape" norm (Case Harvester exports) to avoid duplicate load. CAPTCHA-gated portals (Maryland Case Search, Detroit 36th District case pages) stay off-limits under equity's `[access]` rule.

### Gaps
- Eviction Lab's per-site ETS source list (scraped vs court-provided) could not be read: evictionlab.org returned 403 to every fetch.
- No source ties January Advisors to CCDI's scrapers; whether January Advisors uses the Harris JP extract service is an inference, not confirmed.
- Big Local News's broader "court records" or public-records programme beyond court-scraper was not found.
- No The Markup or Reveal project scraping courts or recorders for debt suits, heirs' property or tax liens was found in the searches run; recorder-scraping case studies by newsrooms remain a gap.
- No open-source scraper or documented bulk method was found for Cook County (circuit court or recorder), North Carolina eCourts, Philadelphia Municipal Court or the PA UJS portal.
- Measures for Justice's agreement terms and Code for America's statewide CADOJ mechanism were not published in the sources found.
- ProPublica Data Store prices and terms for the debt datasets, and Debt Collection Lab licensing, were not verified.

## When did projects switch from scraping to an official bulk channel or agreement, and why?

### Takeaway
Switches happened for three reasons: the court pushed back (South Carolina's ban ended in a settlement that delivers historical and new eviction filings; Harris County's district clerk steers scrapers to its Public Datasets), the project wanted accuracy (LSC CCDI calls DSAs "preferred" because scraped records carry more errors), or scraping was never possible (Texas justice courts, Pennsylvania's AOPC, California DOJ rap sheets). The reverse also happened: Franklin County, Ohio told CJDC that scraping its public site was the most efficient way to give data.

### Cited Findings
- South Carolina: ban on scraping the Public Index → First Amendment suit (Aug 2022) → ruling that the ban could violate the First Amendment (2023-01-10) → settlement giving historical eviction records and "timely access to all new eviction filings" (2023-09-13) — [ACLU](https://aclu.org/press-releases/aclu-and-naacp-secure-access-to-public-eviction-records-in-data-scraping-case)
- LSC CCDI: scraping is primary, but DSAs with daily prior-day-activity extracts are "preferred" for accuracy, and records are bought "where necessary" — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology); [CCDI FAQ](https://civilcourtdata.lsc.gov/about/faq) (search extract)
- Harris County District Clerk: asks scrapers to use Public Datasets to ease system slowdowns; case search now needs a registered login — [hcdistrictclerk.com](https://www.hcdistrictclerk.com/eDocs/Public/search.aspx) (search extract)
- Harris County JP courts publish a date-range extract service (CSV/TSV/XML) — [JP Public Extracts](https://jpwebsite.harriscountytx.gov/PublicExtracts/search.jsp)
- Franklin County, Ohio: the court itself judged scraping its public site the most efficient channel, and CJDC scraped only with that permission — [CJDC Data & Code](https://www.law.georgetown.edu/tech-institute/initiatives/georgetown-justice-lab/civil-justice-data-commons/knowledge-base/data-code/)
- Eviction Lab: records requests (2016–2019) yielded 19 states and 8 counties, then the Lab bought "more comprehensive" vendor data — [Methodology Report 2022](https://evictionlab.org/docs/Eviction_Lab_Methodology_Report_2022.pdf) (search extract)
- Pennsylvania: the Housing Alliance used an AOPC public data request rather than the portal — [Housing Alliance PA](https://housingalliancepa.org/eviction-data-report/) (search extract)
- Texas justice courts: requests were the only route where counties post nothing online; justice courts send no case-level data to the state — [KSAT/Texas Tribune](https://www.ksat.com/news/texas/2020/08/31/oportun-inc-has-filed-nearly-10000-lawsuits-this-year-against-lower-income-texans-this-is-how-we-found-out/)
- Code for America: bulk rap-sheet data from CADOJ to district attorneys; bulk access was "the biggest risk" until a state-level process was set up — [OECD OPSI](https://oecd-opsi.org/innovations/clear-my-record/) (search extract)
- OpenCorporates: bulk/API first by policy; scraping only as fallback — [OpenCorporates blog part 1](https://blog.opencorporates.com/2017/04/11/from-company-register-to-standardized-open-data-our-processes-explained-part-1-scouting-for-data)
- CourtListener added official free channels (nightly free-opinion reports, RSS, TAMES case-mail emails) alongside crowdsourced RECAP uploads — [federal coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/federal-cases-and-filings); [state coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/state-court-cases-and-filings)
- Maryland: after Case Search added a CAPTCHA (Nov 2021), Case Harvester's line ended in archive (2026-08-23); no source links the two causally — [MSBA](https://archived.msba.org/news/maryland-judiciary-case-search-captcha) (search extract); [dismantl/CaseHarvester](https://github.com/dismantl/CaseHarvester)

### Inferences
- The cheapest switch for equity is to check, per portal, whether the clerk already offers an extract or dataset page (Harris shows both a JP extract form and a district-clerk dataset page); these are often linked from the same site as the lookup and are aimed at exactly the scraper traffic the clerk wants to shed.
- Litigation produced a data feed in South Carolina, but it took a year and a civil-rights plaintiff; it is not a model a commercial debt buyer can copy, and the settlement gives the feed to the NAACP, not the public.
- Where scraping is the court's own preferred channel (Franklin County), written permission converts a grey-area scrape into an agreed one; a short email to the clerk before building an adapter is cheap insurance.

### Gaps
- No dated example was found of a project moving from scraping to a paid bulk subscription (e.g. WCCA REST) and documenting the reason.
- The outcome of Open Justice Baltimore's MuckRock request on the Maryland CAPTCHA was not read.

## What pacing, identification and coordination practices did they use with the courts/counties?

### Takeaway
Few projects publish numbers. The documented practices are: identify yourself (Juriscraper sends a `Juriscraper` User-Agent), deduplicate so pages are not refetched, scrape once and share the copy (Case Harvester asked others not to run their own instance and offered exports and database clones), ask permission (CJDC's Franklin County scraper), talk to the court when blocked (FLP: blocks usually lift on their own, otherwise a phone call fixes them), and validate counts against the court's own published statistics (CCDI). No project found documented a requests-per-second figure for a state portal.

### Cited Findings
- Juriscraper minimises impact with a "juriscraper" User-Agent, duplicate detection and free sharing of results through an API — [Lissner LVI presentation](https://free.law/pdf/LVI-Presentation-Lissner-Juriscraper.pdf) (search extract)
- FLP's PACER guide: crawling too fast can get a scraper blocked; the block usually lifts automatically; if not, a phone call to the court usually resolves it — [How to scrape PACER using Juriscraper](https://wiki.free.law/c/pacer/how-to-scrape-pacer-using-juriscraper) (search extract)
- Case Harvester: "please do not run your own instance so that MJCS is spared unnecessary load"; monthly exports, a public API and database clones instead — [CaseHarvester README](https://github.com/openjusticebaltimore/CaseHarvester/blob/master/README.md)
- CJDC: consult the court first; use the code only "if you have permission from a court to scrape their site" — [CJDC Data & Code](https://www.law.georgetown.edu/tech-institute/initiatives/georgetown-justice-lab/civil-justice-data-commons/knowledge-base/data-code/)
- CCDI validates against court annual reports and plans to consult courts and legal aid providers on anomalies — [CCDI methodology](https://civilcourtdata.lsc.gov/about/methodology)
- CourtListener's TAMES scraper polls hourly although TAMES publishes about once a day — [state coverage](https://wiki.free.law/c/courtlistener/help/data-coverage/state-court-cases-and-filings)
- Measures for Justice met county officials in person to request records — [Fortune 2017](https://fortune.com/2017/05/25/mark-zuckerberg-google-measures-for-justice/) (search extract)
- Harris County District Clerk names scraping scripts as a cause of slowdowns and points them to datasets — [hcdistrictclerk.com](https://www.hcdistrictclerk.com/eDocs/Public/search.aspx) (search extract)
- court-scraper and indigent-defense-stats document no rate limit or delay settings — [court-scraper usage](https://court-scraper.readthedocs.io/en/latest/usage.html); [indigent-defense-stats](https://github.com/open-austin/indigent-defense-stats)

### Inferences
- equity's existing rules (robots.txt, identifying User-Agent, polite pacing, no CAPTCHA) already match or exceed what the documented projects did; the gaps relative to best practice are coordination steps: a short notice or permission email to the clerk for any portal adapter that walks dates or numbers, keeping raw HTML so the court is never re-hit to re-parse, and publishing per-window counts that can be checked against the court's own annual statistics.
- Hourly polling of a source that updates daily (CourtListener/TAMES) is the most aggressive cadence documented; matching poll frequency to the portal's real publish cadence is a reasonable default.

### Gaps
- No project disclosed concrete pacing numbers (requests per second or per day) for a state or county portal.
- No source found on whether CCDI, Eviction Lab or January Advisors notify courts before scraping.
