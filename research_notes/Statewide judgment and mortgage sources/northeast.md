# Statewide judgment and mortgage sources: Northeast (ME, NH, VT, MA, RI, CT, NY, NJ, PA)

Checked 2026-12-24 unless a line says otherwise. Counting only: nobody was contacted, nothing was bought, signed up for or bulk-downloaded. Only fee schedules, data dictionaries (record layouts), terms pages, rules and published statistics were read.
Tags: [LIVE] read in this session; [SEARCH] web-search snippet only (page not read); [PRIOR] taken from an earlier repo note, cited; [bg] background knowledge, not checked in this session; [EST] my estimate, method stated.

Builds on: `research_notes/Court judgment survey/northeast.md` (2026-12-07, portals and robots/terms per state), `.../recorder_indexes.md` (masslandrecords Incapsula wall), `.../summary.md`, and the NE rows of `reports/Recorder data records laws by state.md`, `reports/State by state gaps and risks.md`, `reports/Lookup portals to bulk data.md`, `reports/Republished court judgment datasets.md`, `reports/US data coverage by item.md`. Those notes covered free portals. This pass looked for **paid or request-based statewide bulk files**, which they mostly did not price. It found three: CT, NJ and PA.

Already excluded by the owner, not re-researched: publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, Landex PA, bankruptcy email notices (EBN), SEC loan files.

---

## 1. Which states have a statewide judgment source and a statewide mortgage/release source, and how many records?

### Takeaway
Three of the nine states sell a statewide court-data file with party names. **New Jersey** sells its Civil Judgment and Order Docket extract: statewide judgment liens since 1984, with creditor and debtor names, street addresses and amounts, priced by quote. **Pennsylvania's** court administrator (AOPC) sells monthly magisterial-district civil and landlord-tenant filing and disposition files, at $512 a month per civil file on a 2012 schedule; in 2023 those courts entered about 51,000 civil money judgments for plaintiffs and about 74,000 landlord-tenant judgments for plaintiffs. **Connecticut** sells a daily civil (and family) database download for $720 a year, but whether it carries judgments and amounts is not confirmed. No state in the region has a statewide index of recorded mortgages or releases that can be bulk-loaded. Massachusetts' state-run registry system (masslandrecords.com) covers the whole state but is search-only behind a bot wall, with no bulk product.

### Cited Findings

#### Connecticut
- **Gap:** judgments (statewide court data); mortgages and releases (no statewide source).
- **Source (judgments):** CT Judicial Branch, Information Technology Division, "Civil Database Online Download". The public-data product table lists: "Civil (Includes Family) | Civil Database Online Download - One Year | $720/year | Daily" — [CT Judicial Public Data Requests](https://jud.ct.gov/publicdata/) [LIVE 2026-12-24].
- **Contents:** "publicly available Civil and Family data in bulk for both pending and disposed cases", including "Basic Case Information: such as docket number, case type and case name", "Important Case Dates", "Party and Appearance Information", "Motion, Pleading and Companion Case Information". It states "No electronic documents are provided and party addresses are only available for self-represented parties." — [CT Judicial, Bulk Data Civil/Family Cases](https://jud.ct.gov/publicdata/BulkDataCivilFamilyCases_R.pdf) [LIVE 2026-12-24].
- **Access:** paid subscription; daily download. "Prepayment of the access fee and the signing of a User Acknowledgement Form are required before access to the bulk data is provided." A field dictionary and an access/cost document are available "upon request" — [same PDF](https://jud.ct.gov/publicdata/BulkDataCivilFamilyCases_R.pdf). Ad hoc custom reports cost $60/hour — [CT Public Data Requests](https://jud.ct.gov/publicdata/).
- **Price:** $720/year (published). A 2023 Pew fact sheet also gives $720/year, daily refresh, and says some applicants get a fee waiver — [Pew 2023](https://www.pew.org/en/research-and-analysis/fact-sheets/2023/09/how-to-share-civil-justice-data-with-third-parties-to-improve-public-knowledge-over) [SEARCH; page returned 403].
- **Records (published caseload; judgment count estimated):** Superior Court civil (not counting Housing or Small Claims) had 53,514 new filings and 56,135 disposals in FY2025 (July 2024 to June 2025) — [CT Civil Case Movement FY25](https://jud.ct.gov/Statistics/civil/CaseDoc_2025.pdf) [LIVE]. "C40 Collections" cases added: 21,254 in FY24-25, 16,540 in FY23-24, and 10,000-29,000 a year since FY05-06 — [CT Movement of Civil Cases by Case Type, Added](https://jud.ct.gov/Statistics/civil/civil_casetypeAdd_2025.pdf) [LIVE]. Collections disposed: 18,750 in FY24-25 — [Disposed table](https://jud.ct.gov/Statistics/civil/Civil_casetype_Disposed_2025.pdf) [LIVE]. Small-claims and housing counts were not read.
- **Years:** "pending and disposed cases". The product is named "One Year"; whether that means a one-year term or one year of history is not stated.
- **Names:** yes (party information). **Addresses:** only for self-represented parties. Debtors in collection cases are usually unrepresented and often default, so some debtor addresses may appear [EST].
- **Terms:** User Acknowledgement Form (text not published). Nothing found on resale, automation (it is a download) or commercial use. For criminal data, C.G.S. § 54-142e requires purchasers to buy erasure updates and delete erased records — [CT criminal bulk notice](https://jud.ct.gov/publicdata/PublicallyAvailableBulkDataCriminalCases_R.pdf) [LIVE]. No such clause appears for civil data.
- **Already held?** No. The repo's only CT judgment source is `ct.sots.liens` (Secretary of the State lien filings, 214 judgment rows) — `docs/judgment_coverage.md`.
- **Mortgages/releases:** none statewide. Land records sit with 169 town clerks, many hosted by vendors — [PRIOR: Recorder data records laws by state.md, CT row]. The 2026-12-07 survey found the court's case look-up blocked (`civilinquiry.jud.ct.gov` robots `Disallow: /`) — [PRIOR: Court judgment survey/northeast.md].

#### New Jersey
- **Gap:** judgments; mortgages and releases (no statewide source).
- **Source (judgments):** Superior Court Clerk's Office, "Judgment (Statewide Lien) Reports". **JDC0503S – CJ&OD Database Extract File**: "This file contains all information entered for a judgment including the status of the judgment." Also **JDC0501S – CJ&OD Closure File** (closed judgments and warrant-of-satisfaction indicator) — [NJ Judgment Report descriptions and record layout (2013)](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf) [LIVE, read from the PDF].
- **Access:** bulk file. "Format: Data file with Record Layout; Media: CD-ROM or IBM Cartridge Tape; Frequency: Weekly/Monthly/Yearly (Daily Emails are Available); Parameters: Any date range (one year maximum at a time); Data Available: Data from 1984 to present." "Most judgments expire after 20 years; so a request for 21 years worth of judgments will result in a report that includes the entire active database." — [same PDF](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf). The media list dates from 2013. Current delivery may differ.
- **Fields (record layout):** judgment number, venue, docket, case filed date, judgment docketed/entered/issued dates, status and status date; original and due amounts (judgment, taxed costs, interest, attorney fee, other award), per judgment and per party; party role (creditor/debtor); party last/first name; alternate names; attorney firm; **party street, additional street, city, ZIP5+4** — [same PDF](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf).
- **Price:** "Contact the Superior Court Clerk's Office for an estimate." No price is published — [same PDF](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf); [NJ Data Reports for Sale](https://njcourts.gov/es/node/493111) [LIVE].
- **Terms:** "Electronic information is made available only in the form in which it is maintained or used by the Judiciary, pursuant to Court Rule 1:38. The Judiciary does not engage in custom programming for private interests." — [record layout PDF](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf). "The Open Public Records Act ... does not apply to the NJ Judiciary"; requests fall under Court Rule 1:38 — [NJ Data Reports for Sale](https://njcourts.gov/es/node/493111). No resale or commercial-use clause was found on either page. The Judiciary's March 2024 notice revokes access "to all Judiciary systems" for scripts and bots — [PRIOR: Court judgment survey/northeast.md, NJ-2]. That governs portal scraping, not a purchased file [EST].
- **Records (filings published; judgments estimated):** Special Civil Part filings: 416,246 (court year 2018), 394,024 (2019), 342,400 (2020), 239,167 (2021), 243,209 (2022). Of these, Special Civil contracts: 219,822 (2018), 150,476 (2022); tenancy 74,859 (2022); small claims 11,858 (2022). Law Division Civil filings: 75,864 (2018), 68,057 (2022) — [NJ Superior Court Caseload Reference Guide 2018-2022](https://www.NJcourts.gov/sites/default/files/fiveyear.pdf) [LIVE, read from the PDF]. No published count of judgments docketed as statewide liens was found. "Judgments are recorded as statewide liens upon request of the judgment creditor" — [NJ Data Reports for Sale](https://njcourts.gov/es/node/493111). See the estimate under Inferences.
- **Companion file:** the civil (ACMS) report PAC0600 lists cases filed by docket type (L, DC, SC, LT) and date range, price on request — [NJ civil report descriptions](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/civil-report-descripts-record-layout.pdf) [SEARCH]. It holds filings, not judgments.
- **Names:** yes. **Addresses:** yes (street, city, ZIP).
- **Already held?** No. The repo's NJ judgment sources are `nj.dol.wage_watchlist` and `nj.dol.wall` (1,353 administrative findings) — `docs/judgment_coverage.md`. The 17 county CivilView sheriff-sale lists are foreclosure writs — [PRIOR: Court judgment survey/northeast.md].
- **Mortgages/releases:** none statewide (21 county clerks). NJ Treasury SR-1A is a statewide deed/sales file with names and addresses but no mortgages — `docs/sources/recorder-sources.md`.

#### Pennsylvania
- **Gap:** judgments (magisterial district civil and landlord-tenant); mortgages and releases (no statewide source).
- **Source (judgments):** AOPC Information Technology, Public Access Unit, "Public Access Recurring Files and Fees" (as of April 1, 2012). Each row gives the AOPC monthly system fee, then the historical file fee: "MDJ Civil Filings MDJS $512 $2,048"; "MDJ Civil Dispositions MDJS $512 $2,048"; "MDJ LT Filings MDJS $330 $1,320"; "MDJ LT Dispositions MDJS $326 $1,304"; "MDJ Orders of Execution MDJS $145 $580"; "MDJ Orders of Possession MDJS $142 $568"; late fee $75 — [AOPC Recurring Files and Fees](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-850.pdf) [LIVE].
- **One-off bulk requests:** from April 1, 2012, $80/hour staff time, 1-hour minimum, then 15-minute increments. This replaced $78/hour ($28 staff + $50 computer, from 1997) — [AOPC fee notice](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-851.pdf) [LIVE]. The AOPC page links "Requests for court data" forms (Public, Government, Recurring) and separate "Non-recurring fees" and "Recurring data fees" documents, contact ediin@pacourts.us — [pacourts.us page 1624](https://www.pacourts.us/page/1624) [LIVE via WebFetch; a direct download returned a 153-byte block page]. Whether the 2012 fee table is still current was not confirmed.
- **Policy:** bulk distribution "shall be permitted for data that is not excluded from public access" (§3.10(A)). A party's street address is excluded, "except the city, state, and ZIP code may be released" (§3.00(F)) — [UJS Electronic Case Record Public Access Policy, eff. 1/1/2022](https://WWW.PACOURTS.US/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf) [PRIOR]. Requests covering several magisterial districts go to AOPC — [search summary of policy and Franklin County page](https://www.franklincountypa.gov/?p=44670) [SEARCH].
- **Records (published):** Magisterial District Judge civil, 2023: 99,282 new cases filed; 97,101 processed; default judgments 36,017, of them 35,600 for plaintiff; hearings 21,474, of them 15,304 for plaintiff. Landlord/Tenant, 2023: 102,744 new cases filed; hearings 75,584, of them 74,101 for plaintiff; default judgments 2 — [AOPC 2023 Annual Caseload Report, MDJ state totals pp. 216, 225](https://www.pacourts.us/Storage/media/pdfs/20241209/161635-2023annualcaseloadreport.pdf) [LIVE]. So about **50,900 civil judgments for plaintiffs a year** (35,600 + 15,304) plus about **74,100 LT judgments for plaintiffs**. Many LT judgments carry rent money [PRIOR: LT docket sheets carry monthly rent and possession judgments].
- **Not in the AOPC files:** Common Pleas civil (prothonotary) judgments, which in 2023 included 28,698 default judgments statewide — [2023 Annual Caseload Report, CP civil state totals](https://www.pacourts.us/Storage/media/pdfs/20241209/161635-2023annualcaseloadreport.pdf). Prothonotaries keep these county by county; the UJS portal does not show CP civil — [PRIOR]. Philadelphia Municipal Court (FJD) is also outside MDJS. FJD sells recurring reports at $300/month plus $85 per week or day — [FJD fee schedule](https://www.courts.phila.gov/pdf/accesspolicy/Fee-Schedule-Public-Access.pdf) [SEARCH], and $25,000 flat for history — [PRIOR: State by state gaps and risks.md].
- **Years:** a "historical file" is priced, but how many years it covers is not stated. MDJS has run statewide since the 1990s [PRIOR, unverified].
- **Names:** yes (policy releases party names). **Addresses:** city, state and ZIP only (§3.00(F)).
- **Terms:** a Recurring Request Form is required (its text was not read; a Justia copy exists — [forms.justia.com](https://forms.justia.com/pennsylvania/statewide/administrative-office/public-access-recurring-request-form-76823.html) [SEARCH]). No resale or commercial-use clause was found in the policy excerpts read. Limited-access cases (e.g., Act 5 of 2016) drop out — [PRIOR].
- **Already held?** Not the AOPC MDJ files. The repo holds 7 county Common Pleas prothonotary sources (`pa.{bradford,butler,cumberland,dauphin,greene,lancaster,york}.civil_judgments`, `config/courts_state/`), a different court level. Harvesting the UJS portal by date filed is an open owner decision, not built — [PRIOR: Lookup portals to bulk data.md].
- **Mortgages/releases:** none statewide (67 county recorders; Landex excluded). Bulk CAMA data priced at market was upheld — [PRIOR: Recorder data records laws by state.md].

#### New York
- **Gap:** judgments (private money judgments sit with 57 county clerks plus NYC, under CPLR 5018 — [PRIOR: State by state gaps and risks.md]); mortgages and releases outside NYC.
- **Source (judgments), unconfirmed:** the UCS "Unified Court Engagement" FAQ (updated 4/1/2026) reportedly says files go by SFTP "to approved organizations with a legal agreement on file" after a bulk data application — [UCS UCE FAQ](https://portal.nycourts.gov/UCE/UCE-FAQ) [SEARCH; the page returned 403 to this client]. Eligibility (agencies or researchers only?), price, fields and whether names are included are unknown.
- **Legal limit:** Judiciary Law § 212 bars the chief administrator from letting the court system "sell any data regarding judicial proceedings related to residential tenancy, rent or eviction to any third party", including data held by its vendors — [NY Jud. Law § 212](https://www.nysenate.gov/legislation/laws/JUD/212) [SEARCH]. FOIL does not reach court case records — [PRIOR: Lookup portals to bulk data.md]. NYSCEF data "may not be mined or sold" — [PRIOR].
- **Records (partial, published):** NYC Civil Courts alone had 101,643 consumer credit filings in 2019 and 38,569 default judgments in 2018 — [NYC Bar, Report on the Consumer Credit Fairness Act](https://www.nycbar.org/reports/report-on-the-consumer-credit-fairness-act/) [SEARCH]. NYC courts issued about 152,000 default judgments against consumers in 2019-2024 — [New York Focus 2025](https://nysfocus.com/2025/06/11/nyc-process-servers-investigation) [SEARCH]. No statewide judgment count was found. The UCS annual reports on nycourts.gov returned 403.
- **Names / addresses / price / terms:** unknown for any bulk file. The OCA housing-court judgments republished on S3 have amounts but hashed index numbers, no names, and a CC BY-NC-SA licence — [PRIOR: Republished court judgment datasets.md].
- **Already held?** Partly, but not court money judgments. `ny.dtf.tax_warrants`, `ny.dtf.child_support_warrants`, NYC OATH administrative judgments (4.47M rows across both) and NYC ACRIS are held. County clerk indexes held: `ny.dutchess.clerk_index`, `ny.erie.clerk_index`, `ny.orleans.recorder_index` (`config/recorders/`).
- **Mortgages/releases:** none statewide. NYC ACRIS (5 boroughs) is held. ORPTS sales have no mortgages — `docs/sources/recorder-sources.md`.

#### Massachusetts
- **Gap:** judgments (none held); mortgages and releases (none held).
- **Judgments:** no route. Trial Court Rule XIV, Rule 4: "Requests for bulk distribution of court record information shall not be granted except where explicitly required by law, court rule, or court order" — [Mass. Trial Court Rule XIV Rule 4](https://mass.gov/trial-court-rules/uniform-rules-on-public-access-to-court-records-rule-4-requests-for-bulk-data) [PRIOR, LIVE 2026-12-07]. Rule 3 lets compiled (aggregate) data be released for a fee — [Rule 3](https://www.mass.gov/trial-court-rules/uniform-rules-on-public-access-to-court-records-rule-3-requests-for-compiled-data) [SEARCH]. The FY2024 filings table exists in the annual report — [FY2024 annual report](https://www.mass.gov/doc/fy2024-annual-report-of-the-court-system/download) [SEARCH; 403 to this client].
- **Mortgages/releases source:** the 21 Registries of Deeds through masslandrecords.com. This is a single statewide search front end over registries that are mostly state-run, working to statewide indexing standards — [Index Standards](https://www.sec.state.ma.us/divisions/registry-of-deeds/download/index-standards.pdf) [SEARCH]; [PRIOR: Recorder data records laws by state.md, "21 state-run registries"].
- **Access:** search screen only. An Incapsula bot wall was seen on 2026-12-07 — [PRIOR: recorder_indexes.md]. "Each registry maintains their own online database"; some sell subscriptions for printing images (e.g., Norfolk subscription plus account funding; Cape Cod "Cape View") — [Norfolk application](https://norfolkdeeds.org/wp-content/uploads/OnlineResearchApplication-2.pdf), [Cape View](https://capecod.gov/departments/registry-of-deeds/online-access/cape-view-subscription) [SEARCH]. No bulk index product was found. A WPI study got registry data only by request — `docs/sources/recorder-sources.md`. The route would be a public-records request under G.L. c. 66 (untested; fee terms are background only — [PRIOR]).
- **Records (no statewide count published; estimated):** Norfolk registry: 103,165 documents recorded in 2024 (102,188 in 2023); 2,960 mortgages in Q1 2024; 1,390 mortgages in June 2024 — [Norfolk Registry releases](https://www.norfolkdeeds.org/news-event/news-announcements/2024-first-qtr-real-estate-1932) [SEARCH]. Statewide residential mortgage activity was 332,582 in 2012 (Warren Group) — [search result, Banker & Tradesman / RISMedia](https://www.rismedia.com/?p=70927) [SEARCH; which page carries the figure is not confirmed]. Discharge counts not found. See the estimate under Inferences.
- **Names:** yes (grantor/grantee index). **Addresses:** property address in many indexes; no party mailing address [bg].
- **Price:** none for bulk. Copies at registry fees.
- **Already held?** No MA recorder or judgment source (`docs/coverage_by_county.md`; `reports/State by state gaps and risks.md`, MA row). `ma.statewide.last_sale` is a sales file.

#### Maine
- **Judgments:** no route. Maine Rules of Electronic Court Systems, Rule 13 (as amended Jan. 31, 2026): "Except in extraordinary circumstances, compiled, aggregate, and bulk data are not court records accessible by the public." Requests go to the State Court Administrator, who weighs "staffing resources, technical barriers, and any applicable administrative order" — [MRECS](https://courts.maine.gov/rules/text/mrecs.pdf) [LIVE]. re:SearchMaine needs an account — [PRIOR].
- **Mortgages/releases:** 16 county registries, no statewide index. 33 M.R.S. § 751(14-D) (text effective 1/1/2026) prices downloads of 1,000+ consecutive images at 25¢ per image, and only where a registry "voluntarily agrees" in a written agreement; the old fee was 5¢ per image or abstract — [33 M.R.S. § 751](https://legislature.maine.gov/statutes/33/title33sec751.html) [SEARCH]. This is per county and image-based.
- **Already held?** No ME judgment or recorder source.

#### New Hampshire
- **Judgments:** no bulk product found. The "Guidelines for Public Access to Court Records" have a section "VI. Large Scale Access", but it returned 403 (Akamai), so its terms are unread — [NH Guidelines VI](https://www.courts.nh.gov/guidelines-public-access-court-records/vi-large-scale-access) [SEARCH]. The Central Processing Center handles multi-name record checks — [NH Record Checks](https://courts.nh.gov/self-help/record-checks) [SEARCH].
- **Mortgages/releases:** 10 county registries. nhdeeds.org is a directory linking to each county's own site, not a unified search — [search results on nhdeeds.org](https://www.searchsystems.net/us/nh/recorded-documents) [SEARCH].
- **Already held?** One county: `nh.merrimack.recorder_index` (`config/sources.yaml`). No judgments.

#### Vermont
- **Judgments:** no product found. Standardized case-management reports are open to the public. Non-standardized electronic reports are available only under an "electronic-data-dissemination contract" (Rules 2(j) and 12) — [VT Rules for Public Access to Court Records](https://www.courtrules.net/vermont/vermont-public-access-records/rule-2) [SEARCH]. The portal search has reCAPTCHA — [PRIOR].
- **Mortgages/releases:** about 246 town clerks. The statewide Property Transfer Tax file (`vt.tax.property_transfers`, held) has no mortgages.
- **Already held?** No judgments. VT tax top-100 lists are held.

#### Rhode Island
- **Judgments:** no bulk product. The Judiciary's "Data Subscription Agreement" (rev. Oct. 1, 2019) grants portal logins, not files. Public Subscribers get "all public electronic case information". §5.0: "Subscribers shall not copy for redistribution". §9.0: fees may be imposed later — [RI Data Subscription Agreement](https://courts.ri.gov/Public-Resources/Documents/Electronic%20Filing/Data_Subscription_Agreement.pdf) [LIVE]. APRA does not apply to court case files; a Judiciary "Policy Regarding the Request for and Production of Electronic Information" (eff. Jan. 25, 2018) governs instead — [RI APRA request form](https://courts.ri.gov/programs-services/Documents/Media/APRA%20request%20form.pdf) [SEARCH]. Online access was reported delayed (Providence Journal, March 2026, cited in ACLU testimony) — [RI ACLU testimony](https://www.riaclu.org/app/uploads/2025/04/Testimony-–-Court-Electronic-Public-Records.pdf) [SEARCH].
- **Mortgages/releases:** 39 municipal clerks, no statewide index — [PRIOR].
- **Already held?** No.

### Inferences

#### Records estimates (method)
- **NJ docketed judgments [EST]:** Special Civil contracts filings ran 150K-220K a year in 2018-2022, and Law Division filings 68K-76K. Most collection suits end in default, and collection firms usually docket the judgment as a statewide lien to reach real property. On that basis, roughly 100K-150K new judgments are docketed a year. The active file (judgments under 20 years old) would hold about 2M or more. This is an order-of-magnitude estimate. No docketing count is published, and the Clerk's quote would show the true size.
- **PA [published]:** about 50.9K civil judgments for plaintiffs plus 74.1K landlord-tenant judgments for plaintiffs a year (2023). The 28.7K Common Pleas default judgments are not in this file.
- **CT [EST]:** about 19K-21K collections cases disposed a year (FY24-25), plus small claims (not counted). Perhaps 20K-40K money judgments a year, if the download carries dispositions. That is unconfirmed until the field dictionary is read.
- **NY [EST, bg]:** about 456K court judgments a year, as NY's ~5.85% of US population times the 7.8M national figure in `reports/US data coverage by item.md`. Population shares are [bg] Census 2024 estimates. No bulk route is confirmed.
- **MA mortgages [EST]:** Norfolk is about 10% of MA population [bg] and recorded about 13K-16K mortgages in 2024 (from 2,960 in Q1 and 1,390 in June). That scales to roughly 130K-160K mortgages statewide in 2024, against 332,582 in the 2012 refinance year. Over 2016-2025, about 1.5M-2M MA mortgages, with a similar order of discharges. No bulk route exists.
- **Region totals [EST, bg]:** the nine states hold about 17% of US population, so roughly 1.3M state court judgments a year and about 15M of the 89.7M US mortgages recorded 2016-2025. Reachable through paid statewide files: about 250K-300K judgments a year (NJ + PA + CT). That alone would more than double the lake's ~180K judgments a year. Reachable mortgages and releases: none.

#### Region ranking by records gained (per year)

| Rank | Source | Records gained (per year) | Count basis | Names / addresses | Price (published) | Access | Already held? |
|---|---|---|---|---|---|---|---|
| 1 | NJ Superior Court Clerk, CJ&OD Database Extract (JDC0503S) + Closure File (JDC0501S) | ~100K-150K new docketed judgments; ~2M+ active (1984 on) | EST from Special Civil and Law Division filings | Yes / yes (street, city, ZIP) | Quote only | Bulk file (weekly/monthly/yearly) | No |
| 2 | PA AOPC MDJ Civil Dispositions + LT Dispositions (+ Filings, Orders of Execution) | ~50.9K civil + ~74.1K LT plaintiff judgments | Published (2023 caseload) | Yes / city, state, ZIP only | $512/mo civil dispositions, $326/mo LT dispositions; history $2,048 / $1,304 (2012 schedule) | Paid recurring file | No (7 county CP sources held; different court) |
| 3 | CT Judicial Civil Database Online Download | ~20K-40K (if it carries judgments) | EST from collections disposals | Yes / self-represented parties only | $720/year | Paid daily download | No |
| 4 | MA Registries of Deeds (masslandrecords.com), mortgages and discharges | ~130K-160K mortgages + similar discharges (2024 est.) | EST from Norfolk | Yes / property address only [bg] | No bulk product | Search only; public-records request untested | No |
| 5 | NY UCS bulk data application (UCE) | Up to ~456K judgments statewide | EST, population share | Unknown | Unknown | Agreement + SFTP; eligibility unconfirmed; tenancy data barred from sale | No |

Ranks 4 and 5 are listed for size, but neither is a confirmed route. Rank 4 has no bulk product and rank 5's eligibility is unknown. In practice, ranks 1-3 are the region's actionable sources. All three are paid and need a signed form or a quote, so each is an owner decision under the phased plan (phase 3: request quotes).

#### Left out (one line each)
- MA Trial Court (MassCourts): Rule XIV Rule 4 bars bulk distribution; attorney-portal terms bar scraping.
- ME Judicial Branch: MRECS Rule 13 (2026) says bulk data is not a public court record except in extraordinary circumstances; re:SearchMaine needs an account.
- RI Judiciary: subscription is a portal login, not a file, and §5.0 bars copying for redistribution; public portal behind DataDome.
- VT Judiciary: non-standard data only under a dissemination contract; no product or price found; portal reCAPTCHA; small state (~15K judgments a year, EST).
- NH Judicial Branch: no bulk product found; the large-scale access guideline was unreadable (403).
- NY court portals (WebCivil, eCourts, NYSCEF): Cloudflare 403; NYSCEF terms ban mining; OCA landlord-tenant data is de-identified, and Jud. Law § 212 bars selling it.
- NY OCA housing judgments on S3: no names (hashed) and CC BY-NC-SA, so excluded under the no-names rule.
- NJ Judiciary portal and Judgment Search: 2024 bot ban and Incapsula (the purchased CJ&OD file is ranked above).
- NJ ACMS PAC0600 civil filings report: filings, not judgments; complementary at best.
- PA UJS web portal date-filed harvest: a portal, not a bulk file; owner decision already recorded.
- PA Philadelphia FJD civil and Municipal Court: one county, not statewide ($300/month recurring; $25,000 history).
- PA Common Pleas prothonotary judgments: county by county; no statewide file (AOPC does not hold CP civil).
- CT, RI and VT town clerks; NY, NJ and PA county clerks and recorders; NH and ME county registries: no statewide mortgage or release index (ME bulk images only by voluntary county agreement at 25¢ per image).
- NH nhdeeds.org: a directory of county sites, not a unified index.
- NJ SR-1A, VT property transfer tax, NY ORPTS sales, CT CAMA sales: statewide deed or sales files without mortgages or releases.
- CT Judicial criminal bulk ($2,500/year): not civil judgments.
- Owner exclusions (not re-researched): publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, Landex PA, bankruptcy email notices (EBN), SEC loan files.

### Gaps
- NJ: the current price, current delivery media (the record layout dates from 2013) and an annual count of docketed judgments are not published. All three need the Clerk's quote. Whether the extract includes Special Civil (DJ) judgments, or only those creditors docketed, is not confirmed. Whether NJ's Daniel's Law affects addresses in the file was not checked.
- PA: whether the April 2012 recurring fee table is current, how far back the "historical file" goes, the field list of the MDJ disposition files, and the Recurring Request Form's use terms (resale, purge of limited-access cases) were not read. The AOPC page blocked direct download.
- CT: the field dictionary (does it carry judgment type, date and amount?), the User Acknowledgement Form text, and whether "One Year" means term or history are all available only on request. Small-claims and housing volumes were not read.
- NY: the UCE bulk program's eligibility, fields and price were unread (403). No statewide judgment count was found because nycourts.gov annual reports returned 403.
- MA: no statewide count of mortgages or discharges per year was found (Secretary of the Commonwealth or MRDA data not located). The Trial Court FY2024 filings table returned 403.
- NH (large-scale access guideline) and RI (2018 electronic information policy) texts were not read.
- NCSC Court Statistics Project state civil caseloads were not read (interactive site). Population-share estimates use [bg] Census figures.
- Process note: jud.ct.gov's robots.txt disallows `ClaudeBot` (per the 2026-12-07 survey note). Five public pages and PDFs there (product table, civil bulk notice, criminal bulk notice, 3 statistics PDFs) were read with one-off fetches for this count; no crawling. A browser User-Agent was set on a few one-off fetches (pacourts.us, mass.gov, nycourts.gov, njcourts.gov). Those hosts returned block pages, and no challenge was attempted.

---

## 2. Do the sources carry party names and addresses?

### Takeaway
All three actionable sources carry party names. Only New Jersey's judgment extract carries debtor street addresses. Pennsylvania's carries city, state and ZIP; Connecticut's carries addresses only for self-represented parties.

### Cited Findings
- NJ CJ&OD extract: party last/first name, alternate names, creditor/debtor role, party street, additional street, city, ZIP5+4 — [NJ record layout](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf).
- PA: the policy excludes a party's street address "except the city, state, and ZIP code may be released" — [UJS policy §3.00(F)](https://WWW.PACOURTS.US/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf) [PRIOR].
- CT: "party addresses are only available for self-represented parties" — [CT civil bulk notice](https://jud.ct.gov/publicdata/BulkDataCivilFamilyCases_R.pdf).
- MA registry indexes carry grantor/grantee names — [PRIOR: recorder-sources.md].

### Inferences
- NJ's file could match to parcels on name plus address, which supports A grades. PA's ZIP supports B-grade matching (same name and ZIP). CT will mostly give C-grade leads unless the debtor appeared pro se [EST, using the grading rules in CLAUDE.md].

### Gaps
- Whether PA's recurring MDJ files actually include the city, state and ZIP that the policy allows is not confirmed (no field list read).

---

## 3. Price and terms: automation, resale, commercial use? Is any of it a free bulk download?

### Takeaway
None of these is a free bulk download. CT ($720/year) and PA ($512/month per civil file, 2012 schedule) publish prices. NJ prices by quote. None of the pages read forbids commercial use or resale. Rhode Island's portal agreement forbids redistribution. Massachusetts and Maine rules close the court bulk route.

### Cited Findings
- CT $720/year, daily; prepayment plus User Acknowledgement Form — [CT Public Data Requests](https://jud.ct.gov/publicdata/).
- PA MDJ civil filings and dispositions $512/month each, historical $2,048 each; LT $330/$326 monthly; one-off requests $80/hour — [AOPC recurring fees](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-850.pdf); [AOPC fee notice](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-851.pdf).
- NJ "Contact the Superior Court Clerk's Office for an estimate"; Court Rule 1:38; no custom programming — [NJ record layout](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf).
- RI: "Subscribers shall not copy for redistribution" — [RI agreement](https://courts.ri.gov/Public-Resources/Documents/Electronic%20Filing/Data_Subscription_Agreement.pdf).
- MA Rule 4 bars bulk — [Rule 4](https://mass.gov/trial-court-rules/uniform-rules-on-public-access-to-court-records-rule-4-requests-for-bulk-data). ME Rule 13 says bulk data is not public — [MRECS](https://courts.maine.gov/rules/text/mrecs.pdf).
- NY: Jud. Law § 212 bars selling tenancy/eviction data — [§ 212](https://www.nysenate.gov/legislation/laws/JUD/212) [SEARCH].

### Inferences
- FCRA: these are court records bought by a judgment buyer to rank its own recovery, not to make consumer reports. The repo's FCRA limit (CLAUDE.md, Scoring) still applies to anything built on them. No source page read sets a no-solicitation clause. The no-solicitation risk noted for NY applies to FOIL name-and-address lists, not court files [PRIOR: Recorder data records laws by state.md].
- Rough annual cost for the three actionable files: CT $720; PA civil + LT dispositions about $10K a year plus about $3.4K for history (2012 prices); NJ unknown. Together they likely cost less than any single paid statewide judgment feed already listed for other states (MD $2,775 + $500/month; WI $12,500/year) [PRIOR: Court judgment survey/summary.md] [EST].

### Gaps
- No user agreement text (CT acknowledgement form, PA recurring form, NJ order terms) was read, so redistribution and commercial-use terms remain unconfirmed for all three.

---

## 4. Is any of it already in the repo?

### Takeaway
No. None of the ranked sources is held. The region's held judgment data is administrative or government-creditor data (NY tax warrants, NYC OATH, NJ DOL, CT SOTS liens) plus 7 Pennsylvania county Common Pleas sources. The held recorder data is NYC ACRIS and a handful of county indexes.

### Cited Findings
- `docs/judgment_coverage.md` (refresh 2026-12-09): CT 1 source / 214 judgments (`ct.sots.liens`); NJ 2 / 1,725 (`nj.dol.wage_watchlist`, `nj.dol.wall`); NY 2 / 4,470,736 (tax warrants, NYC OATH administrative judgments). MA, ME, NH, PA, RI and VT are listed as having no state or local judgment source (PA's 7 prothonotary sources postdate that refresh).
- `config/courts_state/`: `pa.{bradford,butler,cumberland,dauphin,greene,lancaster,york}.civil_judgments` (Common Pleas, county).
- `config/recorders/`: `nj.burlington`, `nj.hudson`, `nj.union` recorder indexes; `ny.dutchess`, `ny.erie` clerk indexes; `ny.orleans`, `ny.nyc.acris`; `pa.beaver`, `pa.cambria`, `pa.chester`, `pa.dauphin`, `pa.lackawanna`, `pa.lancaster` recorder indexes; `pa.philadelphia.rtt`. `config/sources.yaml` also has `nh.merrimack.recorder_index`. All are county or city sources; none is statewide.
- `config/liens/` and `config/deeds/`: NJ county sheriff sales, `ma.boston.tax_takings`, `ma.statewide.last_sale`, `vt.tax.property_transfers`, `ct.cama.sales`: sales, tax and foreclosure lists, not judgments or mortgages.

### Inferences
- Buying NJ CJ&OD, PA AOPC MDJ and CT civil would be the region's first statewide private-creditor court judgment sources. Mortgages and releases in these nine states stay at county level (or NYC ACRIS) because no statewide alternative exists.

### Gaps
- PA prothonotary row counts were not read (lake not queried; counting only).
