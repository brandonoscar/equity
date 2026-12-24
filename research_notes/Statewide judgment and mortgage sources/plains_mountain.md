# Statewide judgment and mortgage sources: Plains and Mountain states (ND, SD, NE, KS, MT, WY, CO, NM, ID, UT, NV, AZ)

Checked 2026-12-24 unless a line gives another date. This builds on `research_notes/Court judgment survey/plains_mountain.md` and `west.md` (live checks of 2026-12-07; cited as "2026-12-07 survey") and on the repo reports listed in the brief. It counts and reads only: no contact, no sign-up, no purchase, no bulk download, no CAPTCHA or login attempted. What I read: published fee sheets, rules, terms pages, annual statistical reports (PDF), and the HMDA Data Browser's published aggregate counts. No real person's name or address appears here.

Two estimating rules used throughout, so each figure can be re-derived:
- **Judgments a year (estimate)** = money-type civil filings (civil plus small claims, without domestic relations or probate where the report splits them out) x 46%. The 46% is the repo's own national ratio of civil cases that end in a judgment (`reports/US data coverage by item.md`: "16.9M civil cases in 2013 (NCSC) x 46% ending in a judgment"). Collection dockets usually default at higher rates, so these may run low.
- **Mortgages (estimate)** = HMDA loans originated (all purposes and lien positions) by state, read from the CFPB HMDA Data Browser aggregation API for 2018-2025 ([HMDA aggregations, e.g. ND 2024](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=ND&years=2024&actions_taken=1), checked 2026-12-24). The API has no 2016-2017 data in this format, so 2016-2025 adds two years at the 2018-2019 level. HMDA misses some small and private lenders (`research_notes/US data coverage by item/recorded_documents.md`). Releases are not counted anywhere. Each refinance or sale releases a prior loan, so releases should be of the same order as mortgages; that is an inference, not a count.

HMDA loans originated by state (published aggregate counts, checked 2026-12-24):

| State | 2018-2025 (actual) | Average a year | 2025 | 2016-2025 (estimate) |
|---|---:|---:|---:|---:|
| AZ | 2,232,321 | 279,040 | 183,878 | ~2.75M |
| CO | 2,116,988 | 264,623 | 156,418 | ~2.65M |
| UT | 1,198,532 | 149,816 | 95,957 | ~1.48M |
| NV | 865,585 | 108,198 | 69,682 | ~1.08M |
| ID | 622,265 | 77,783 | 56,607 | ~0.77M |
| KS | 571,625 | 71,453 | 60,511 | ~0.70M |
| NE | 426,702 | 53,337 | 43,920 | ~0.53M |
| NM | 382,497 | 47,812 | 39,313 | ~0.47M |
| MT | 246,694 | 30,836 | 23,001 | ~0.30M |
| SD | 184,149 | 23,018 | 17,111 | ~0.23M |
| ND | 147,903 | 18,487 | 14,333 | ~0.18M |
| WY | 132,019 | 16,502 | 13,328 | ~0.16M |
| **Region** | **9,127,280** | | | **~11.3M** |

## Which states have a statewide judgment source, and a statewide mortgage/release source? How many records, which years?

### Takeaway
Five of the 12 states have a statewide, named court-judgment data product of some kind (SD, ND, NE, UT, CO), but only SD and ND sell a true statewide bulk file, both paid ($2,500 and $4,200 a year, both re-confirmed). Utah's free weekly judgment report is already held, and Utah's court rule also offers bulk indexed data by approved subscription (fee not published). Nebraska and Colorado have large statewide case systems, but their court rules bar bulk collection. Only one state, North Dakota (NDRIN, about 50 of 53 counties, a paid login), has a statewide land-records system. No other state in the region has one. Nebraska Deeds Online (61 of 93 counties) is already held.

### Cited Findings

#### North Dakota (ND)
- **Gap:** judgments (none held; only the federal IDB, 1,506 rows); mortgages and releases (no recorder source held, only `nd.cass.property_sales`). HMDA mortgages ~18,500 a year; ~0.18M for 2016-2025 (estimate, table above).
- **Source J1: ND Court System Bulk Data subscription.**
  - Access: bulk file. Weekly zipped CSVs (one criminal, one civil), by web login or SFTP. "The weekly files contain every public case (as of that date) back to the beginning of when the Court started to keep electronic records (early 1990's)." — [ND Bulk Data information + agreement](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf) (text read 2026-12-24; agreement "Form date: 09/14/2026")
  - Records: 2025 district court civil filings 34,320 (plus 6,186 reopened); small claims 2,534; "other civil" 24,079, of which "Contract/collection (71%), and forcible detainer (15%)"; total civil case filings 36,854 — [ND Court System 2025 Annual Report](https://www.ndcourts.gov/Media/Default/Court%20Administration/Annual-Report/NDSC-2025-annual-report.pdf), pp. 24-26. Estimate: (24,079 + 2,534) x 46% ≈ **12,200 money judgments a year**. History to the early 1990s, so ~120,000 for 2016-2025 and very roughly 0.3M all-time (estimate; earlier years' volumes not read).
  - Names: yes (case records). Addresses: "Access to birthdate, street address and social security number information is only allowed if the party certifies that the data will be used for legitimate purposes as permitted by law" and certifies compliance with the FCRA, GLBA, USA Patriot Act and DPPA — same source.
  - Price: "$4,200 year", calendar-year subscription, paid in advance (re-confirmed; matches the earlier quote) — same source.
  - Terms: "prohibited from reselling the data in bulk format and from using the data for commercial solicitation of individuals". The agreement says the user "may not reproduce or distribute or disseminate Records information in bulk but only in response to an individual record inquiry". The user must download each update within 48 hours, purge sealed data, and accept "control" or "salted" data and audits. It needs $1M per occurrence / $2M aggregate liability insurance with the State as additional insured. Bulk is permitted under N.D. Sup. Ct. Admin. Rule 41 §3(b) — same source.
  - Already held? No.
  - URL / date: as above, 2026-12-24. The field layouts are on [bulkdata.ndcourts.gov](https://bulkdata.ndcourts.gov/), which redirects to `Login.aspx` (checked 2026-12-24), so I could not see whether the civil CSV carries judgment amounts.
- **Source J2: NDCRI public search, which has a "Judgments Search".** It is free, but its search pages served a bot challenge (403) in the 2026-12-07 survey and to a declared bot in `reports/Lookup portals to bulk data.md`. Search screen only. Not ranked.
- **Source M1: NDRIN (North Dakota Recorders Information Network).**
  - Access: paid subscription with an account; index and images by search. "A 30 day automatically renewing subscription costs $30"; "A 1-day subscription costs $7.00". McKenzie, Mountrail and Williams counties "have chosen to discontinue publishing their index and image data on the NDRIN website". The page mentions no bulk or export product and states no terms beyond a copyright notice — [NDRIN new-user page](https://ndrinweb3.hplains.state.nd.us/recordernew/secure/web/newUser.jsp) (2026-12-24)
  - Coverage: about 50 of 53 counties (same source). Years vary by county: Cass says it is indexed "back thru 1986" (search excerpt of [Cass County recorder page](https://www.casscountynd.gov/our-county/recorder)). NDRIN is a county joint-powers network funded by access fees and county per-document contributions (search excerpts of Cass County documents).
  - Records: estimate ~150,000-180,000 mortgages for 2016-2025 (ND HMDA ~0.18M, less the three oil-patch counties, whose share I did not measure), plus releases of the same order (inference).
  - Names: grantor/grantee index (standard for a recorder index; not seen behind the login). Addresses: not confirmed.
  - Terms: none published. A 2024 NDRIN-Fidlar agreement bars Fidlar from using NDRIN data beyond its fraud-alert service without written consent (search excerpt, [Cass County agenda item](https://docs.casscountynd.gov/WebLink/0/doc/4667842/Page3.aspx)). A county recorder may charge up to $0.50 per instrument for extracted electronic data (N.D.C.C. 11-18-05, per `reports/Recorder data records laws by state.md`). That is a county-by-county request route; whether NDRIN sells an extract is unknown.
  - Already held? No.

#### South Dakota (SD)
- **Gap:** judgments (none held; federal IDB 689); mortgages (no recorder source; `sd.lincoln.property_sales` only). HMDA ~23,000 a year; ~0.23M for 2016-2025.
- **Source J1: UJS Civil Money Judgment Query (statewide judgment docket).**
  - Access: paid subscription with a login; name or date-range search statewide or by county. The subscriber tier includes "bulk downloading of civil money judgment information" (search excerpt of [UJS PublicInformation.pdf](https://ujsjudgmentquery.sd.gov/Content/PublicInformation.pdf); the 2026-12-07 survey read the PDF live). On 2026-12-24 both `ujsjudgmentquery.sd.gov/` and the PDF answered HTTP 503, so I could not re-read them live.
  - Records: all active judgments, plus inactive ones since 2004-04-19; entered "in realtime"; the docket shows "the person or company's address at the time the judgment was issued" (2026-12-07 survey). The historical extract is "twenty years of historical statewide civil money judgment data" (search excerpt of SDCL 16-2-29.6, [Justia 2011 text](https://law.justia.com/codes/south-dakota/2011/title16/chapter02/16-2-296/); Justia flags a newer version). Counts: FY2025 circuit/magistrate civil filings 17,793 and small claims 18,872 (total civil filings 63,079 including other civil types) — [UJS FY2025 Annual Report](https://ujs.sd.gov/files/fy-2025-ujs-annual-report), statewide filings table. Estimate: (17,793 + 18,872) x 46% ≈ **16,900 judgments a year**; ~170,000 for 2016-2025; the 20-year extract roughly 0.34M (estimate, not published).
  - Names: yes. Addresses: yes, the debtor's address at the time of judgment.
  - Price: $4.00 per name or date-range search plus $1.00 per docket view; "$250" a month or "$2500" a year subscription; historical XML extract "$3,000" (2026-12-07 survey; $2,500 and $250 re-confirmed in search excerpts of the PDF and the statute). Payment is by check or money order only (search excerpt).
  - Terms: "use of automated or robotic retrieval systems for retrieval of data is prohibited with this system" (search excerpt of the PDF). This sits uneasily with the "bulk downloading" the subscription offers, so the bulk download must be the system's own export, not a script. For bulk court records in general, the UJS says data "will not be sold or otherwise distributed directly or indirectly, to third parties" and may not be used "to sell a product or service to individuals or the public" — [UJS bulk court records request page](https://ujs.sd.gov/cases-and-records/bulk-court-records-request/) (2026-12-24). It is unconfirmed whether those terms also bind judgment-query subscribers.
  - Already held? No.
- **Source J2: UJS "Court Data and Statistics Request" (bulk or compiled court records).** Discretionary ("submission of this request does not guarantee that the requested information will be provided"); a "reasonable" fee with an estimate; no resale, no commercial use, no copying beyond the stated purpose; restricted data only for scholarly, journalistic or similar purposes; governed by SDCL 15-15A — same page (2026-12-24). Records request. Not ranked: count unknown, and the use limits exclude this business's use.
- **Mortgages:** no statewide register-of-deeds system found. Access is county by county, e.g. Brown County's own access agreement (search, 2026-12-24: [Brown County access agreement](https://filedirector.browncounty.sd.gov/CTWeb/docs/access_agreement_bc.pdf)). The supporting sources were mostly aggregator sites (low confidence), but they agree with the repo's custodian table ("registers of deeds", `reports/Recorder data records laws by state.md`).

#### Nebraska (NE)
- **Gap:** judgments (none held; federal 2,026); mortgages partly held (61 county indexes). HMDA ~53,000 a year; ~0.53M for 2016-2025.
- **Source J1: JUSTICE Trial Court Case Search (nebraska.gov), statewide county and district courts.**
  - Access: paid search (no bulk file). One-time search $17.00, charged even when nothing is found; terms: "You ... ARE NOT allowed to redistribute, republish, or retransmit any of the information" (2026-12-07 survey, [JUSTICE terms](https://www.nebraska.gov/justicecc/terms_and_conditions.html)). The subscriber "bulk" tier covers up to 20,000 case views a month for $1,000 a month, with $2.00 a search beyond 20,000 (it was raised from $500) — search excerpts of the [nebraska.gov subscriber page](https://www.nebraska.gov/subscriber/), the [subscriber form](https://nebraska.gov/apps-subscriber-form/main/viewForm?formId=4) and the [court fee notice](https://www.nebraska.gov/documents/court-fee-notice.pdf) (2026-12-24; the notice's date was not seen).
  - Records: FY2025 county court civil 97,373 and small claims 2,658 (statewide row) — [FY2025 County Court Caseload Report](https://supremecourt.nebraska.gov/sites/default/files/publication-report-files/FY2025-Annual-County-Court-Caseload-Report.pdf); district court civil 6,442 — [FY2025 District Court Caseload Report](https://supremecourt.nebraska.gov/sites/default/files/publication-report-files/FY2025-Annual-District-Court-Caseload-Report.pdf). Estimate: 106,473 x 46% ≈ **49,000 judgments a year** (I did not check whether county "Civil" includes non-money matters).
  - Names: yes. Addresses: not confirmed.
  - Terms: Neb. Ct. R. 1-806(B): "Bulk collection and distribution of court records and data is prohibited except as specifically authorized by this Rule". The exceptions are records preservation, government data sharing, court-approved research, and a court-authorized service provider. A violator loses access — [Rule 1-806 (courtrules.net)](https://www.courtrules.net/nebraska/nebraska-public-access-court-records/rule-1-806) (2026-12-24; last amended 2018-06-06 per that page). A $12,000-a-year plan could view every new civil case, but collecting them in bulk is what the rule bars.
  - Already held? No.
- **Source M1: Nebraska Deeds Online (MIPS, 61 of 93 counties). Already held.** Built as `ne.<county>.recorder_index`, 61 configs, `first_day: 2016-12-11` (`docs/sources/vendor-platforms.md`; `config/recorders/ne.*.recorder_index.yaml`). Not held: Douglas, Lancaster, Sarpy, Buffalo, Dodge, Lincoln and the others not on MIPS (checked against `config/recorders/`, 2026-12-24). No other statewide recorder system was found.

#### Kansas (KS)
- **Gap:** judgments (none; federal 3,710); mortgages (`ks.reno.recorder_index` only). HMDA ~71,000 a year; ~0.70M for 2016-2025.
- **Judgments: no statewide source usable.** Supreme Court Rule 22, amended by AO 2025-RL-027 (effective 2025-03-24): "A clerk will not compile information or provide bulk distribution of information under Rule 106B(e)"; Rule 106B(e) says compiled information and bulk distribution "will not be available" — [2025-RL-027](https://11jd.kscourts.gov/KSCourts/media/KsCourts/Orders/2025-RL-027.pdf), [Rule 22](https://12jd.kscourts.gov/KSCourts/media/KsCourts/Rules/Rule-22.pdf) (search excerpts, 2026-12-24). The portal needs a registered account and served a Cloudflare block (2026-12-07 survey). Caseload: not obtained (kscourts.gov answered 403 to a plain download of the 2024 annual report on 2026-12-24).
- **Mortgages:** no statewide land-records system. Each of 105 registers of deeds keeps its own records; ksrods.com is a directory, not a search (search, 2026-12-24, aggregator excerpts plus the [Kansas State Archives](https://www.kansashistory.gov/p/land-records-and-maps/11083)).

#### Montana (MT)
- **Gap:** judgments (none; federal 1,033); mortgages (5 county indexes: Gallatin, Lake, Lewis and Clark, Lincoln, Missoula). HMDA ~31,000 a year; ~0.30M for 2016-2025.
- **Judgments:** a free statewide portal (FullCourt Enterprise; district courts and courts of limited jurisdiction). "The public access portal shall allow the public to search by court, by name of the party, or by the case number". The portal shall include "(b) Listings of new case filings, including the names of the parties". Full records are at the courthouse; costs are "outlined in statute" — [MT Rules for Public Access to Court Records](https://courts.mt.gov/external/fullcourt/rules/public-access.pdf) (text read 2026-12-24). The current rules have **no bulk-distribution section** (an older 2006 version had §4.30 "Requests for bulk distribution"; search excerpt). It is a search screen only, with no amounts; the portal hosts failed TLS / answered 503 in the 2026-12-07 survey. Context: a Thomson Reuters-hosted backup of Montana court data was accessed without authorization (Judicial Branch release dated 2026-09-02, search excerpt) — [MT Judicial Branch bulletin](https://content.govdelivery.com/accounts/MTJUD/bulletins/42817e3).
- **Mortgages:** no statewide recorder system. 56 county clerk-and-recorders, many on paid subscriptions (search excerpts, 2026-12-24; the Montana Cadastral layer is parcels only and already held as `mt.statewide.parcels`).

#### Wyoming (WY)
- **Gap:** judgments (none; federal 670); mortgages (`wy.fremont.recorder_index` only). HMDA ~16,500 a year; ~0.16M for 2016-2025.
- **Judgments: no remote access exists.** HB0093 (2026) asks for a remote public access system. The RFI was issued 2026-06-03; vendors' preliminary cost range is $1.18M-$3.64M initial and $0.96M-$1.40M a year; "Several vendors also provide additional safeguards designed to reduce automated data mining" — [WJB RFI response summary](https://wyoleg.gov/InterimCommittee/2026/01-2026081012-04WJB-RequestforInformationResponseSummary.pdf) (2026-12-24). No vendor award found. The data-request route gives **aggregate counts only**, for at most the preceding three months; "Data cannot be copied or duplicated, except in the public interest" — [WJB Data Requests](https://www.wyocourts.gov/data-requests/) (2026-12-24). Caseload FY2025: circuit general civil 15,003, small claims 1,965 — [Circuit Court Annual Statistical Report FY25](https://www.wyocourts.gov/app/uploads/2025/10/circuit_annual_statistical_report_FY25.pdf). Estimate ≈ 7,800 judgments a year, unreachable.
- **Mortgages:** no statewide system; county clerks (`reports/Recorder data records laws by state.md` custodian column).

#### Colorado (CO)
- **Gap:** judgments (none; federal 3,437); mortgages (county indexes in about 7 counties plus Adams/Douglas/Denver sales files; `docs/coverage_by_county.md`). HMDA ~265,000 a year; ~2.65M for 2016-2025 (the region's second-largest mortgage gap).
- **Judgments:** "Access to court records is not available directly through the Colorado Judicial Branch website"; vendors (LexisNexis cocourts.com and others) charge per search (2026-12-07 survey, [Access Guide](https://www.coloradojudicial.gov/access-guide-public-records)). CJD 05-01 (amended effective 2026-11-09): "bulk data not be released to individuals, government agencies, or private entities"; compiled data "shall not contain any names of parties" (2026-12-07 survey). The docket-calendar CSV was robots-blocked on 2026-12-10, and the directive bars bulk release (`reports/Lookup portals to bulk data.md`). Caseload: county civil cases filed FY2025 **148,947** (excluding Denver County Court), "made up primarily of collection cases ('money')" — [FY2025 Cases and Parties without Attorney Representation](https://www.coloradojudicial.gov/sites/default/files/2025-07/FY2025-Cases-and-Parties-without-Attorney-Representation.pdf). Estimate ≈ **68,500 county-court judgments a year**, the region's largest judgment pool, but reachable only by per-search vendor access.
- **Mortgages:** no statewide recorder system. Colorado's records statute makes daily bulk copies a full-cost county product at about $500-$1,000 a month (`reports/Recorder data records laws by state.md`, CO row).

#### Utah (UT)
- **Gap:** judgments (the statewide weekly report is held, from 2026-12; federal 2,290); mortgages (7 county indexes incl. Utah County from 2014). HMDA ~150,000 a year; ~1.48M for 2016-2025.
- **Source J1: District court weekly Judgments Report. Already held** as `ut.courts.weekly_judgments`: about 4,900 rows a week; party names and codes, judgment date and code; no amount or address; only the two latest weeks are posted (`docs/sources/judgment-sources.md`, checked there 2026-12-22; `config/sources.yaml`). It adds nothing new beyond what the harvester already collects, and no back history.
- **Source J2: Bulk indexed court data by subscription (Utah Code of Judicial Administration 4-202.08(8)).** "If approved, individuals or entities may subscribe to receive indexed court data" ... in bulk; "The fee to receive bulk data may be set by the State Court Administrator"; "Requests for bulk data should be made to the Office of Judicial Data and Research". Fee waivers cover only government, the Bar, public defenders and students — [Rule 4-202.08 (courtrules.net)](https://www.courtrules.net/utah/utah-judicial-administration/rule-4-202-08) (2026-12-24; the page shows "Effective: 11/1/2025" and a banner for a version taking effect 2027-01-01). Records request / paid subscription; fee not published; contents (rule 4-202.02(2)(L) "indexed court data") not read.
- **Source J3: XChange.** A paid subscription, statewide district and justice courts, with amounts on dockets; $25 setup + $40 a month incl. 500 searches, extra searches $0.35, documents $1.00 (2026-12-07 survey; fee rise noted at [courtrules.net 2025-05-20](https://www.courtrules.net/utah/changes/2025-05-20-xchange-fees?text=new)). Search screen only.
- Records: justice court small claims FY2025 17,866 (FY24 17,275) — [Utah courts presentation to the Legislature, 2026](https://le.utah.gov/interim/2026/pdf/00001595.pdf). District "General Civil Debt Collection" chart in the same deck marks an "All time high" of 80,169 (year label not legible in the text). FY2023 statewide debt collection read as 56,604 filings (search excerpt of the [FY2023 statewide district stats](https://www.Utcourts.Gov/content/dam/stats/files/2023fy/district/0-Statewide.pdf), column reading provisional). Estimate: (56,604 + 17,866) x 46% ≈ **34,000 judgments a year** (up to ~45,000 if the 80,169 high is current).
- Names: yes in all three. Addresses: no in J1; J2 and J3 not confirmed.
- **Mortgages:** no statewide recorder system; county recorders with "paid subscriptions" (`reports/Recorder data records laws by state.md`). The Mediciland vendor (2 counties) is behind a login (`docs/sources/vendor-platforms.md`).

#### New Mexico (NM)
- **Gap:** judgments (none; federal 1,613); mortgages (Grant and Rio Arriba indexes only). HMDA ~48,000 a year; ~0.47M for 2016-2025.
- **Judgments: no usable statewide source.** The Case Lookup disclaimer bars "attempts to download multiple records per transaction". The Case Access Policy says "bulk record download is prohibited by New Mexico Supreme Court Order No. 10-8500 ... and No. 13-8500". re:SearchNM needs an account and an NDA; compiled-data requests go to the AOC (2026-12-07 survey, `research_notes/Court judgment survey/west.md`). Caseload not obtained.
- **Mortgages:** none statewide; county clerks; database sales carry royalties and use limits under NMSA 14-3-15.1 (`reports/Recorder data records laws by state.md`).

#### Idaho (ID)
- **Gap:** judgments (none; federal 1,114); mortgages (6 county indexes). HMDA ~78,000 a year; ~0.77M for 2016-2025.
- **Judgments: no usable statewide source.** The iCourt portal answers a Cloudflare challenge. Under ICAR 32, bulk is at the court's discretion for scholarly, journalistic, political or governmental purposes; "court rule does not require compiled data requests to be granted" (2026-12-07 survey). Caseload not obtained.
- **Mortgages:** none statewide; county recorders.

#### Nevada (NV)
- **Gap:** judgments (none; federal 2,792); mortgages (4 county indexes). HMDA ~108,000 a year; ~1.08M for 2016-2025.
- **Judgments: no statewide case system.** Clark County's justice and district courts run separate search-only portals; nvcourts.gov served a Cloudflare challenge (2026-12-07 survey, `west.md`). Caseload not obtained.
- **Mortgages:** none statewide. The Clark recorder index FTP is paid (`docs/sources/recorder-sources.md`); Douglas County sells bulk at $300 a month (`reports/Recorder data records laws by state.md`).

#### Arizona (AZ)
- **Gap:** judgments (none; federal 5,544); mortgages (Gila and Yuma indexes only). HMDA ~279,000 a year; ~2.75M for 2016-2025 (the region's largest mortgage gap).
- **Judgments:** Public Access to Court Information covers 177 of 184 courts but uses a CAPTCHA "to prevent excessive high-volume use"; it invites a contact "to discuss options for high-volume access" (2026-12-07 survey, `west.md`). AOC bulk under Rule 123 / ACJA 1-605 allows a "subscription service" for commercial purposes from the statewide repository — [AO 2009-131](https://www.azcourts.gov/Portals/0/22/admorder/Orders09/2009-131.pdf) (search excerpt, 2026-12-24). Recurring AOC bulk was found for traffic and criminal data only (search excerpt in `west.md`). No civil-judgment product or price was found. Caseload: FY2025 justice court filings 771,028 (up 5.1%), per a third-party copy of the FY2025 Data Report (unverified; [azcourts annual report page](https://www.azcourts.gov/annualreport)); civil subset not obtained.
- County-level, outside this brief's statewide scope: Maricopa County Justice Courts sell monthly files of all new filings and terminations at $33 a month with a DDA and insurance (2026-12-07 survey); Pima JP $3,000 a year (`reports/Lookup portals to bulk data.md`).
- **Mortgages:** none statewide; county recorders. A.R.S. 39-121.03 commercial-purpose rules and SB 1372 (2025) apply to requests (`reports/Recorder data records laws by state.md`).

### Inferences
- The region has no free statewide bulk source for either judgments or mortgages. Every statewide named judgment file is paid, use-limited, or barred by court rule.
- For mortgages and releases, statewide systems in this region are essentially limited to NDRIN in North Dakota. The rest of the ~11.3M-mortgage regional gap (2016-2025) can only be closed county by county or through county bulk purchases. Arizona, Colorado and Utah alone are ~6.9M of it.
- Utah's paid bulk-data subscription (4-202.08(8)) is the only route found that could give back history with amounts for a state whose weekly feed is already held. It is worth a fee quote once the owner allows records requests.

### Gaps
- The ND civil CSV layout (does it carry judgment amounts, satisfaction dates, creditor and debtor roles?) is behind the bulkdata.ndcourts.gov login.
- SD: the judgment-query site and PDF were down (HTTP 503) on 2026-12-24. The $3,000 extract price and the "automated or robotic retrieval" clause rest on the 2026-12-07 read and search excerpts. The current text of SDCL 16-2-29.6 was not read.
- NE: whether JUSTICE shows party addresses, and whether any authorized-provider route under Rule 1-806(A)(4) is open to private users.
- UT: the bulk-data fee, the fields in "indexed court data" (rule 4-202.02(2)(L)), and a clean FY2025 debt-collection count.
- KS, MT, NM, ID, NV and AZ civil caseloads were not obtained (KS annual report download answered 403; CSP state tables are in an interactive portal).
- NDRIN: terms of use, per-county year ranges, whether addresses are indexed, whether any extract is sold.
- Colorado vendor (cocourts.com) prices and terms were not re-read.

## Are party names and addresses present? (A source without party names is excluded.)

### Takeaway
SD's judgment docket is the only statewide source confirmed to carry both debtor names and debtor addresses. ND's bulk file has names, and addresses only with an FCRA/GLBA/DPPA certification. Utah's held weekly report has names but no address or amount. NDRIN, NE JUSTICE and Utah bulk/XChange have names; their addresses are unconfirmed.

### Cited Findings
- SD docket: "the judgment docket indicates the person or company's address at the time the judgment was issued" (2026-12-07 survey, PublicInformation.pdf).
- ND bulk: street address and DOB only after certifying "legitimate purposes as permitted by law" and FCRA/GLBA/Patriot Act/DPPA compliance — [ND Bulk Data information](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf).
- UT weekly report: "party names and codes ... no amount or address" (`docs/sources/judgment-sources.md`).
- Colorado compiled data "shall not contain any names of parties" (CJD 05-01 §3.11, 2026-12-07 survey). Wyoming's data requests are aggregate only and exclude street addresses — [WJB Data Requests](https://www.wyocourts.gov/data-requests/).
- HMDA, the only truly statewide mortgage dataset in every state, has no borrower names (it is the denominator source above; `research_notes/US data coverage by item/recorded_documents.md`).

### Inferences
- Colorado compiled data, Wyoming aggregate data and HMDA fail the names test and go in the left-out list.

### Gaps
- Address fields for NE JUSTICE, Utah bulk/XChange and NDRIN are unconfirmed.

## What do they cost, what do the terms allow, and is any already a free bulk download?

### Takeaway
None is a free bulk download. Both earlier quotes stand: ND $4,200 a year (agreement form dated 2026-09-14) and SD $2,500 a year (plus $3,000 for 20 years of history). Both ban commercial solicitation or resale. ND also bans bulk redistribution and requires $1M/$2M insurance. SD's system bans automated retrieval. NE and CO bar bulk collection by court rule. KS bars bulk by rule, and NM by Supreme Court order. ID is discretionary and purpose-limited, and MT and WY have no bulk product.

### Cited Findings
| Source | Price (as published) | Automation | Bulk / resale | Commercial / FCRA |
|---|---|---|---|---|
| ND Court bulk data | $4,200 a year, Jan-Dec, prepaid; $1M/$2M insurance | Weekly files by web or SFTP (bulk is the product) | "may not reproduce or distribute or disseminate Records information in bulk but only in response to an individual record inquiry" | No commercial solicitation; FCRA/GLBA/DPPA certification for addresses; salted data and audits |
| SD judgment query | $4 a search + $1 a docket; $250 a month; $2,500 a year; $3,000 history | "automated or robotic retrieval ... prohibited" (excerpt) | Subscription includes "bulk downloading"; UJS bulk records: no sale or distribution to third parties | No use "to sell a product or service to individuals or the public" (bulk-records page) |
| NE JUSTICE | $17 a search; $100 a year + $2 a case; $1,000 a month for 20,000 cases | Not stated | Rule 1-806(B) bans bulk collection; terms ban redistribution | — |
| UT bulk data (4-202.08(8)) | Set by the State Court Administrator (not published) | Electronic bulk delivery | "If approved" | Not read |
| UT XChange | $25 + $40 a month (500 searches), $0.35 a search, $1 a document | Not read this pass | — | — |
| CO vendors | Per search (not re-read) | — | CJD 05-01 bars bulk release | — |
| NDRIN | $30 per 30 days; $7 a day | Not stated | No export mentioned | Not stated |
| KS | — | Portal login + Cloudflare | Rule 22 / 106B(e): no compiled or bulk | — |
| NM | — | Disclaimer bans multi-record downloads | Orders 10-8500, 13-8500 bar bulk | NMSA 14-3-15.1 |
| ID | — | Cloudflare | ICAR 32 discretionary, purpose-limited | — |

Sources: the per-state findings above, with their URLs and dates.

### Inferences
- ND's "only in response to an individual record inquiry" clause fits internal matching (the lake answers one debtor at a time) better than any export. The owner would need a legal read on whether showing a judgment in a claim package counts as an "individual record inquiry". SD's bulk-records language ("sell a product or service to individuals or the public") is the stricter of the two for a judgment buyer that contacts debtors.

### Gaps
- Whether the SD judgment-query subscriber agreement carries the same no-resale and no-commercial-use terms as the UJS bulk-records page (the subscriber form host `ujs19.sd.gov` did not resolve from this session).

## Is it already in the repo?

### Takeaway
One statewide source in this region is already held: `ut.courts.weekly_judgments`. Nebraska Deeds Online (61 NE counties) is held as county sources. Nothing else statewide for judgments or mortgages is held in these 12 states.

### Cited Findings
- `docs/judgment_coverage.md` (lake refresh 2026-12-09) lists all 12 states among the "States with no state or local judgment source"; federal IDB counts per district are the only judgments held (e.g. AZ 5,544, KS 3,710, CO 3,437).
- `ut.courts.weekly_judgments` is registered as a "(state)" court source (`docs/coverage_by_county.md`; `config/sources.yaml`: "two latest weeks only; read at least every two weeks"); built after the 2026-12-09 coverage refresh (`docs/sources/judgment-sources.md`).
- Recorder sources held by state (`docs/coverage_by_county.md`; `docs/gaps.md`): NE 61 county indexes; CO ~7 county indexes plus Adams, Denver and Douglas sales files (`co.larimer.recorder_index` is held disabled pending a frequent-user agreement, `docs/sources/access-rulings.md`); UT 7 (incl. `ut.utah.recorder_index`); ID 6; MT 5; NV 4; AZ 2; NM 2; KS 1; WY 1; ND and SD none (sales files only).
- Grepping `config/` and `docs/` for `ujsjudgmentquery`, `ndcourts`, `ndrin`, `nebraska.gov/justice` and `cocourts` (2026-12-24) found no source configs.

### Inferences
- Every ranked source below would be a net addition except the Utah weekly report.

### Gaps
- None.

## Region ranking by records gained

### Takeaway
By raw size the pools are Colorado county courts (~68,500 judgments a year), Nebraska JUSTICE (~49,000) and Utah (~34,000), but none of the three can be had as a bulk file under current rules. By records actually obtainable as a statewide file, the order is: SD judgment docket (~16,900 a year, 20-year history, names + addresses), ND court bulk (~12,200 a year, history to the early 1990s), Utah bulk data on request (history with amounts, fee unknown), then NDRIN for ND mortgages and releases (~150-180k mortgages 2016-2025, login and terms unresolved).

### Cited Findings
Ranked by estimated records the source could add for 2016-2025 (all are estimates from the methods at the top, except where marked). "Obtainable" means a bulk or subscription route exists that does not break a published rule.

| Rank | State | Source | Type | Est. records 2016-2025 | Per year | Names / addresses | Price | Obtainable as a file? | Held? |
|---:|---|---|---|---:|---:|---|---|---|---|
| 1 | CO | Vendor search (cocourts.com etc.) | Judgments | ~685,000 | ~68,500 | Yes / ? | Per search | **No**: CJD 05-01 bars bulk; per-search only | No |
| 2 | NE | JUSTICE | Judgments | ~490,000 | ~49,000 | Yes / ? | $1,000 a month for 20,000 cases | **No**: Rule 1-806(B) bans bulk collection; terms ban redistribution | No |
| 3 | UT | Bulk indexed data (CJA 4-202.08(8)) + XChange | Judgments | ~340,000 | ~34,000 | Yes / ? | Fee set by State Court Administrator; XChange $40 a month | **Maybe**: "if approved"; fee and fields unknown | Weekly feed held (no history, no amounts) |
| 4 | ND | NDRIN | Mortgages + releases | ~150,000-180,000 mortgages + releases of the same order | ~17,000 mortgages | Yes / ? | $30 a month, login | **Unclear**: login and paid search; no export or terms published | No |
| 5 | SD | UJS judgment docket | Judgments | ~170,000 (20-yr extract ~340,000) | ~16,900 | **Yes / Yes** | $2,500 a year + $3,000 history | **Yes** (paid; the system's bulk download; no robots) | No |
| 6 | ND | Court bulk data | Judgments (and all civil cases) | ~122,000 (all-time ~0.3M) | ~12,200 | Yes / with FCRA certification | $4,200 a year + insurance | **Yes** (paid; no resale, no solicitation) | No |

Records sources: ND 2025 Annual Report; UJS FY2025 Annual Report; NE FY2025 county and district caseload reports; CO FY2025 pro se report; Utah 2026 legislative presentation and FY2023 stats; HMDA aggregations. All are linked in the per-state findings.

**Left out (one line each):**
- Already excluded by the owner or by site terms, not re-researched: publicsearch.us; searchiqs.com; Kofile CountyFusion; LandWeb; bankruptcy email notices (EBN); SEC loan files (ABS-EE).
- HMDA loan records (every state): no borrower names.
- Colorado CJD 05-01 compiled data: names stripped by rule.
- Colorado docket-calendar CSV: future hearings only, no judgments, robots-blocked 2026-12-10.
- Wyoming data requests: aggregate counts only, last three months.
- Wyoming remote access: does not exist yet (HB0093 RFI stage).
- SD UJS court data request: discretionary, with no resale or commercial use; count unknown.
- Kansas: Rule 22 / 106B(e) bar compiled and bulk distribution; portal behind login and Cloudflare.
- New Mexico: Supreme Court Orders 10-8500 and 13-8500 bar bulk download.
- Idaho: ICAR 32 bulk is discretionary and purpose-limited; portal behind Cloudflare.
- Montana: free name/case search only, no amounts, no bulk product in the current rules.
- Nevada: no statewide trial-court case system; AOC behind Cloudflare.
- Arizona AOC Rule 123 bulk: no civil-judgment product found; the statewide portal uses a CAPTCHA.
- ND NDCRI and Utah calendars: bot challenge and robots disallow, respectively (2026-12-07 survey).
- NE multi-court calendar: reCAPTCHA, and no judgments.
- County products (outside the statewide scope): Maricopa JC $33 a month, Pima JP $3,000 a year, Clark NV recorder FTP, Douglas NV $300 a month, and CivilView sheriff sales (Shawnee, Larimer, Canyon, Maricopa; already held, tiny).

### Inferences
- If the owner buys one thing in this region, SD's $2,500 docket gives the most usable judgment records per dollar. It is about $0.15 a judgment-year at ~16,900 a year, with debtor addresses that let the A-grade "same name, same address" rule fire. ND's file is ~$0.34 a judgment-year but includes full civil case history back three decades. Measured against the ~180,000 state judgments held nationally, the yearly flow alone adds about 9% (SD) and 7% (ND). With their history (SD's 20-year extract, ~0.34M; ND's file back to the early 1990s, ~0.3M; both estimates), each could roughly double the count.
- Neither NDRIN nor any other source moves the region's mortgage share much: the ND file would cover ~1.5% of the region's ~11.3M mortgages for 2016-2025.

### Gaps
- All per-year judgment counts are estimates (filings x 46%); no state in the region publishes a count of money judgments entered.
- Utah's rank depends on the unpublished bulk fee and on whether "indexed court data" includes judgment amounts.
- The CO and NE pool sizes count case filings under each state's own definitions of "civil", which were not checked line by line.
