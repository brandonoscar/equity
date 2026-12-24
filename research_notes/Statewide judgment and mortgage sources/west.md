# Statewide judgment and mortgage sources: West (CA, OR, WA, AK, HI)

Checked 2026-12-24 from this container unless a line says otherwise. [LIVE] = read live today; [PRIOR] = taken from an earlier note in this repo (cited by path); [SEARCH] = web-search snippet only, page not opened; [REPO] = this repository's own configs or docs. No real person's name or address appears below. Counting only: nobody was contacted, no account was made, nothing was bought or bulk-downloaded (fee schedules, statistics PDFs and terms pages were read).

Excluded before research (per brief; not re-researched): publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, bankruptcy email notices, SEC loan files.

**Access log (coordinator rule received mid-task: no browser User-Agent, no page on a host whose robots.txt disallows it or names Claude, 5xx robots counts as a bar).**
- Before the rule arrived, my curl reads sent the User-Agent string `Mozilla/5.0`. Afterwards I re-requested every page cited [LIVE] below with curl's default agent: all returned HTTP 200/206, so the header got past no block. I also read each host's robots.txt with the default agent. None names Claude, ClaudeBot or anthropic, and none disallows a cited path. Details: courts.alaska.gov, www.courts.oregon.gov, www.courts.wa.gov, dlnr.hawaii.gov, courts.ca.gov and www.law.cornell.edu (crawl-delay 10) disallow only unrelated paths. dnr.alaska.gov allows `/ssd` but disallows `/ssd/recoff/search`; only `/ssd/recoff/fees` and `/ssd/recoff/About` were read. files.hawaii.gov robots is 404, www.sos.ca.gov robots is empty, and bpd.cdn.sos.ca.gov robots returns 403 (a 4xx, which means no restriction under RFC 9309 and is not a 5xx).
- **Not read because blocked:** (1) `bocdataext.hi.wcicloud.com` (Hawaii BOC RecordEASE). Its robots.txt is `User-agent: *` / `Disallow: /`. I fetched its login page once today, before the rule arrived; that read is disregarded, and the facts below are cited from the earlier sweep note instead. (2) `www.courts.state.hi.us` (Hawaii Judiciary, including the FY2025 statistical supplement) answered 403 to the page and to robots.txt; nothing was read. Hawaii court figures come from the state Data Book instead. (3) `dnr.alaska.gov/ssd/recoff/Faqs`: the connection was reset and nothing was read.

## 1. Which states have a statewide judgment source and a statewide mortgage/release source, and how many records?

### Takeaway
Judgments: Oregon (OJCIN, all circuit courts) and Washington have real statewide court judgment sources. Washington has two: the AOC's JIS data dissemination and the free statewide Judgment Search, which the repo has already built and is holding. Alaska and Hawaii offer only court bulk data by request, at the administrative director's discretion. California has no statewide trial-court index at all, only the Secretary of State's judgment liens on business personal property. Mortgages and releases: only Alaska (DNR Recorder's Office) and Hawaii (Bureau of Conveyances) record statewide. Both are closed to automation and sell bulk data or negotiate it. CA, OR and WA record by county; Washington's State Archives hosts 20 county indexes, which the repo already holds.

### Cited Findings

#### Oregon — OJCIN / Oregon eCourt Case Information (OECI) civil judgment index and bulk data
- **Gap:** judgments.
- **Source:** the Oregon Judicial Department's OJCIN subscription. Chief Justice Order (CJO) 2025-025, fees effective September 1, 2025: "An optional report package may be added on to a subscription for an additional $29 per month (standard report package includes criminal judgment index, civil judgment index, and case index)" — [CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf) [LIVE]. The fee schedule lists "$29.00 Daily Reports (Judgment Index Reports, New Case Index)" — [OJCIN fee schedule, Sept 1 2025](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf) [LIVE]. A search snippet quoting $27 comes from an older order; the live order and schedule both say $29.
- **Access:** paid subscription (daily report files). Bulk data comes only with a data-reseller account: "Monthly bulk data downloads may be added for an additional $575 per month (requires approval and an executed Bulk Data Transfer Agreement)"; "A $1,200 administrative fee will apply to the initial bulk data transfer for any approved monthly or one-time bulk data accounts" — [CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf) [LIVE]. So a one-time historical bulk transfer exists as an account type.
- **Records (estimate, no published judgment count):** Oregon circuit courts terminated 64,346 general Civil, 34,509 Small Claims and 29,088 Landlord Tenant cases in 2025 (filed: 67,936 / 33,763 / 29,544) — [OJD 2025 Cases Terminated](https://www.courts.oregon.gov/about/Documents/2025_CasesTerminated.pdf); [OJD 2025 Cases Filed](https://www.courts.oregon.gov/about/Documents/2025_CasesFiled.pdf) [LIVE]. OJD publishes no default-judgment breakdown: its 2024 manner-of-disposition table shows only bench 401, jury 132 and "Other" 59,376 for Civil — [OJD 2024 manner of disposition](https://www.courts.oregon.gov/about/Documents/2024_CasesTried_Manner%20of%20Disposition.pdf) [LIVE]. The estimate uses Alaska's FY24 judgment shares (district civil 30.4%, small claims 56.3%; see Alaska below) and an assumed 50% ceiling for general civil. It gives about **39,000–52,000 money judgments a year, about 390,000–520,000 for 2016–2025** (ESTIMATE; evictions excluded).
- **Years:** the report package is daily and runs forward only. How far back a one-time bulk transfer goes is not published.
- **Names:** yes (an index of judgments; fields not published). **Addresses:** not confirmed.
- **Price:** the cheapest end-user route is general access at $36/month + $17 per user profile + the $29 report package + a $170 one-time setup, about $82/month — [CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf). Bulk: data reseller $1,750/month (3 profiles) + $575/month for bulk, i.e. $2,325/month, + a $1,200 setup fee — [fee schedule](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf) [LIVE].
- **Terms:** OJCIN Terms of Use ¶5: unless a "Data Reseller", a subscriber "shall not access or use of OJCIN: As part of your business as a Data Broker ... For obtaining data for inclusion in a database that is accessible by third parties; or To provide all or part of the OJD data to third parties who are not the End Users". An "End User" is "the ultimate consumer of the data, who uses the data solely for their own internal purposes and who does not further redistribute the data" — [OJCIN Terms of Use](https://www.courts.oregon.gov/forms/Documents/OJCINTermsofUse.pdf) [LIVE]. The ToU text read has no automation, FCRA or no-solicitation clause. "Background company" (tenant or credit screening) is a separate paid level — [fee schedule](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf).
- **Already held?** No. On the court and lien side the repo holds only `or.ossa.sheriff_sales` (sheriff sale listings) and `or.sos.ucc` (IRS and statutory liens) — [REPO docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md). OJCIN was listed as paid in [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md).
- **URL / date:** fee order and terms above, checked 2026-12-24.

#### Oregon — mortgages/releases
- No statewide recorder or statewide file of recorded documents was found; Oregon records by county. Prior sweeps found "None found" for OR — [REPO docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md); [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md). The repo holds 12 Oregon county recorder indexes — [REPO config/sources.yaml](/home/user/equity/config/sources.yaml).

#### Washington — Superior Court Judgment Search (Tyler Odyssey, prdodypub.courts.wa.gov)
- **Gap:** judgments. **Already held: yes — built as `wa.courts.superior_judgments`, `enabled: false`** "until the owner rules on the JIS Data Dissemination Policy"; `first_day: 2016-12-11` — [REPO config/courts_state/wa.courts.superior_judgments.yaml](/home/user/equity/config/courts_state/wa.courts.superior_judgments.yaml). Not fetched today.
- **Records (published by the site, read by the repo 2026-12-22):** "2,565,002 judgments from 37 counties' superior courts back to the 1980s (King and Pierce run their own systems and are not in it); about 200 signed a weekday". That covers all categories; the adapter keeps civil only — same config.
- **Per-year civil yield (from court statistics):** in 2024, Washington superior courts outside King resolved 30,024 civil cases "when filed" (tax warrants, abstracts and transcripts of judgment, foreign judgments), 3,513 by settled or agreed judgment and 6,312 by default or summary judgment: 39,849 in all. Pierce's share was 5,067 / 1,493 / 1,485 — [WA Superior Court 2024 Annual Caseload Report](https://www.courts.wa.gov/caseload/content/archive/superior/Annual/2024.pdf) [LIVE]. So about 31,800 a year fall in the 37 counties the Judgment Search covers.
- **Names:** debtors on the hits, creditors on the detail. **Addresses:** none in the config's field list.
- **Price:** free. **Access:** anonymous JSON search by day signed. **Terms:** no site terms; GR 31 and the JIS Data Dissemination Policy apply (owner ruling pending) — same config.

#### Washington — AOC JIS data dissemination (statewide JIS data warehouse)
- **Gap:** judgments. This adds district-court civil judgments and Pierce superior court, which the Judgment Search lacks.
- **Coverage:** "Data are drawn from the Judicial Information System (JIS) ... all Washington State superior courts are represented". District and municipal courts that use JIS are represented; non-JIS courts and violations bureaus handle "about 5,000 cases per year" — [WA CLJ 2024 Annual Report, p.3](https://www.courts.wa.gov/caseload/content/archive/clj/Annual/2024.pdf) [LIVE]. But King County Superior shows 0 in every 2024 superior table — [WA Superior 2024](https://www.courts.wa.gov/caseload/content/archive/superior/Annual/2024.pdf) [LIVE] — so King superior data is not in JIS.
- **Records (published counts):**
  - District courts: 101,469 civil filings in 2024. **Default judgments: 34,672 (2024)**, 26,829 (2023), 25,612 (2022), 32,080 (2021) and 34,699 (2020), for 153,892 over 2020–2024. Other pretrial dispositions were 40,254 (agreed and summary judgments plus dismissals) and after-trial dispositions 825 — [WA CLJ 2024 Annual, "Civil Activity 2020 to 2024"](https://www.courts.wa.gov/caseload/content/archive/clj/Annual/2024.pdf) [LIVE].
  - Small claims, 2024: 1,425 default judgments, 1,111 trial judgments and 3,322 other pretrial dispositions; 2,150 cases were transferred to civil for satisfaction (same report).
  - Pierce superior: about 8,045 judgment-type resolutions in 2024 (above).
  - Total new per year: about **45,000** (34,672 + 2,536 + 8,045; the parts are published, the total is an ESTIMATE). Over 10 years that is about **450,000 (ESTIMATE)**. How many of these duplicate Judgment Search "Transcript of Judgment" rows (district judgments transcribed to superior court) is unknown.
- **Names:** yes. **Addresses:** no. Index reports exclude "party addresses and telephone numbers" (policy III.G) — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md), quoting the [Data Dissemination Policy](https://www.courts.wa.gov/datadis/docs/DataDisseminationPolicy.pdf). JIS-Link also states "Participants' Addresses and Minors' Dates of Birth are not available to public users" — [JIS-Link](https://www.courts.wa.gov/jislink/) [LIVE].
- **Price:** "Data Warehouse Evaluation/Research/Programming: $68.00/Hour; Data Reporting Evaluation/Research: $67.00/Hour; CPU Minutes: $15.00/Minute; Administrative Fee: $62.00/report; ... Electronic File: No Charge" — [WA Data Dissemination Fee Schedule](https://www.courts.wa.gov/dataDis/?fa=datadis.feeSchedule) [LIVE].
- **Terms:** policy III.C: "The use of JIS records or JIS reports for the purpose of commercial solicitation of individuals named in the court records is prohibited. Requests for JIS data for this purpose will be denied." — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md). Bulk is by request or contract.
- **Access:** records request or contract, delivered as an electronic file.
- **Already held?** No.

#### Washington — mortgages/releases
- **Washington State Archives Digital Archives.** This is the state's host for county auditor indexes, covering deeds of trust, reconveyances, assignments, judgments and liens. It is **already held** as 20 free configs `wa.<county>.archive_land_records`: Adams, Benton, Clallam, Clark, Franklin, Grays Harbor, Island, Jefferson, Klickitat, Lewis, Mason, Okanogan, Pacific, Pierce, Snohomish, Spokane, Thurston, Walla Walla, Whatcom and Whitman, with `first_day: 2016-12-11` — [REPO config/recorders/wa.adams.archive_land_records.yaml](/home/user/equity/config/recorders/wa.adams.archive_land_records.yaml); [REPO config/sources.yaml](/home/user/equity/config/sources.yaml).
- King County is not in the Digital Archives — [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md).
- No other statewide Washington land-records file was found ("WA DOR publishes only blank REET forms and distribution totals") — [REPO docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md).

#### Alaska — Court System bulk distribution (Administrative Rule 37.8)
- **Gap:** judgments.
- **Source/Access:** a records request to the court system. Rule 37.8(b)(2): "Bulk distribution of case information is permitted, unless the information is not publicly available in electronic form". Compiled information needs the administrative director's approval, and the administrative director sets fees under 37.8(d) — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md), quoting the [Admin Rules](https://courts.alaska.gov/rules/docs/adm.pdf); a [SEARCH] snippet confirms the 37.8(a)–(d) structure. No price is published.
- **Records (published dispositions, FY24 = July 2023–June 2024)** — [Alaska Court System FY24 Statistics, Tables 4.24, 5.17, 5.21, 5.23](https://courts.alaska.gov/admin/docs/fy24-statistics.pdf) [LIVE]:
  - District court general civil: 5,144 dispositions, of which 1,021 default judgments, 502 summary judgments, 26 court trials and 17 jury trials. Filings were 6,305: 3,306 debt or contract and 2,410 eviction or real property.
  - Small claims: 4,024 dispositions, of which 1,939 default judgments, 152 judgments on the pleadings and 173 trials.
  - Superior court general civil: 2,288 dispositions, of which 72 default, 106 summary, 12 court trials and 5 jury trials.
  - Judgment-stage dispositions total **4,025 a year (FY24)**, about **40,000 over 10 years (ESTIMATE)**. No FY25 report was found; the latest indexed is FY24 [SEARCH].
- **Names:** yes (CourtView is a party-name index). **Addresses:** not confirmed.
- **Price:** not published. **Terms:** bulk is permitted by rule. CourtView itself is robots `Disallow: /` — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md).
- **Already held?** Only the 7-day General Civil Cases Filed PDF (`ak.courts.general_civil_filed`), which lists filings, not judgments — [REPO config/sources.yaml](/home/user/equity/config/sources.yaml).

#### Alaska — DNR Recorder's Office (statewide; mortgages, releases and recorded judgments)
- **Gap:** mortgages and releases, plus judgment liens. Under AS 09.30.010 a certified judgment recorded in a recording district becomes a lien on real property there — [Justia AS 09.30.010](https://law.justia.com/codes/alaska/2020/title-9/chapter-30/article-1/section-09-30-010/) [SEARCH].
- **Records (published):** "The State Recorder's office oversees 34 recording districts ... Approximately 1,000 new documents are recorded and added to the record each day". Grantor/grantee and location indexes run from 1970 — [DNR Recorder's Office About](https://dnr.alaska.gov/ssd/recoff/About) [LIVE]; the 1970 start is from a [SEARCH] snippet.
- **Mortgages specifically:** about **19,800 a year, about 198,000 for 2016–2025 (ESTIMATE)**. This is Alaska's 0.221% share of the 2020 US population × the 89.7M national mortgage total in the brief; population from [Census 2020 apportionment](https://www.census.gov/data/tables/2020/dec/2020-apportionment-data.html). Releases were not estimated.
- **Names:** yes (grantor/grantee index). **Addresses:** not in an index; they are in the documents.
- **Access/Price:**
  - The fees page says only: "Images of documents on CD-ROM. Contact us for availability and current fees." — [DNR fees page](https://dnr.alaska.gov/ssd/recoff/fees) [LIVE].
  - 11 AAC 05.200(a)(9) prices daily recorded document images at $10 / $20 / $30 per district per month (up to 100 / 101–250 / 251+ documents) and monthly plat images at $25 per district, effective 7/1/2018. **No index-data product is listed** — [Cornell 11 AAC 05.200](https://www.law.cornell.edu/regulations/alaska/11-AAC-05.200) [LIVE].
  - Daily images for all 34 districts would cost at most about $1,020/month (34 × $30), but that buys images, not an index.
- **Terms:** robots `Disallow: /ssd/recoff/search` (re-confirmed today; the search was not fetched). Fees are "not waived" under 11 AAC 05.200 — [reports/Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md). No resale or commercial-use clause was found.
- **Already held?** No.

#### Hawaii — Judiciary bulk/compiled data (Court Records Rule 10.17)
- **Gap:** judgments.
- **Access:** a written request to the Administrative Director, with the requester paying programming costs. There is no direct database access, anti-mining measures are allowed, and bulk releases may include only the zip code of a home address — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md); the rule was read via a courtrules.net mirror because the judiciary host returns 403. The judiciary host returned 403 again today (not read).
- **Records (published caseload, no judgment breakdown):** FY2023 district court "Regular civil" filed 13,005, terminated 17,659; small claims filed 1,784, terminated 11,196; circuit court civil actions filed 2,692, terminated 2,875. FY2024 trial-court figures are "(NA)" — [Hawaii Data Book 2024, Tables 4.18](https://files.hawaii.gov/dbedt/economic/databook/2024-individual/04/041824.pdf) and [4.19](https://files.hawaii.gov/dbedt/economic/databook/2024-individual/04/041924.pdf) [LIVE].
- **Estimate:** Alaska's judgment shares (30.4% of regular civil terminations, 56.3% of small-claims filings, 8.5% of circuit civil) give about **6,600 money judgments a year, about 66,000 over 10 years (ESTIMATE)**.
- **Names:** yes. **Addresses:** no (zip code only). **Price:** cost of programming; not published.
- **Terms:** at the Director's discretion. Existing Hawaii Information Consortium bulk channels cover traffic abstracts and forbid combining the data with other databases [PRIOR, SEARCH].
- **Already held?** No. Hawaii has no match run and no judgment source — [reports/State by state gaps and risks.md](/home/user/equity/reports/State%20by%20state%20gaps%20and%20risks.md).

#### Hawaii — Bureau of Conveyances (statewide; mortgages, releases and recorded judgments)
- **Gap:** mortgages and releases, plus judgment liens. Under HRS 636-3 a money judgment becomes a lien on real property when a certified copy "is recorded in the bureau of conveyances" — [HRS 636-3](https://data.capitol.hawaii.gov/hrscurrent/Vol13_Ch0601-0676/HRS0636/HRS_0636-0003.htm) [SEARCH].
- **Records (published, undated):** "The Bureau examines, records, indexes, and digitizes over 344,000 Regular System and Land Court documents and maps annually ... Hawaii is one of two states in the nation with a single statewide recording system." — [BOC home](https://dlnr.hawaii.gov/boc/) [LIVE].
- **Index:** documents "recorded at the BOC since January 1, 1976" can be bought online; all documents are indexed "by last name or document number dating back to 1976"; releases are indexed under instrument code "R" — [BOC FAQ](https://dlnr.hawaii.gov/boc/faqs/) [LIVE].
- **Mortgages:** about **39,400 a year, about 394,000 for 2016–2025 (ESTIMATE**: 0.439% population share × 89.7M; [Census 2020](https://www.census.gov/data/tables/2020/dec/2020-apportionment-data.html)). Over 10 years the whole index is about 3.4M documents (344,000 × 10, from the published annual figure).
- **Names:** yes. **Addresses:** not in the index.
- **Access:** the RecordEASE search host (`bocdataext.hi.wcicloud.com`) has robots `User-agent: *` / `Disallow: /`, so it was **not read for these notes**; the facts below are from the earlier sweep. It requires an account ("All users are required to create an user account"). Its terms say: "Automated access — scripting, scraping, crawling, bulk downloading, or any systematic retrieval of records, images, or index data — is not permitted without our prior written authorization" — [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md). The site asks anyone with "a legitimate need for bulk data" to contact staff — [PRIOR Recorder data records laws by state/west.md](/home/user/equity/research_notes/Recorder%20data%20records%20laws%20by%20state/west.md).
- **Price:** "$1 per page"; subscriptions "Unlimited, $1000 per month and Public, $50 per month and $3 per document" — [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md). The price of bulk index data is not published.
- **Terms:** as quoted; the resale and commercial terms of a bulk licence are unknown.
- **Already held?** No (Hawaii recorder: none) — [reports/State by state gaps and risks.md](/home/user/equity/reports/State%20by%20state%20gaps%20and%20risks.md).

#### California — no statewide trial-court index (evidence) and the SOS judgment-lien file
- **Evidence of no statewide court index:**
  - The Judicial Council says "Each superior court is responsible for keeping its own records", and case records come from "the clerk's office of the superior court where the case is filed". Its online case search tools cover only the Supreme Court and Courts of Appeal — [courts.ca.gov public records FAQ](https://courts.ca.gov/policy-administration/public-records) [LIVE].
  - Rule 2.503(g): a court "may provide bulk distribution of only its electronic records of a calendar, register of actions, and index", so each court decides — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md), quoting [CRC 2.503](https://courts.ca.gov/cms/rules/index/two/rule2_503).
- **Size of what is unreachable statewide (published):** FY 2024–25 filings were 299,534 unlimited civil, 660,097 limited civil (531,203 non-unlawful-detainer) and 77,487 small claims. Limited civil non-UD dispositions were 280,818 (273,767 "other before trial", 3,598 after court trial); small claims had 67,157 dispositions (36,997 after trial). The Court Statistics Report does not separate judgments from dismissals — [CA Court Statistics Report 2026, Tables 5h, 5j](https://courts.ca.gov/system/files/file/csr_2026.pdf) [LIVE]. These statistics (and the underlying JBSIS data) are counts without names, so they are excluded as a source.
- **Secretary of State Notice of Judgment Lien (JL1) on personal property (CCP 697.510):**
  - **Gap:** judgments, but business personal-property liens only; real-property abstracts are recorded at county recorders.
  - **Access:** bizfile UCC bulk orders. "Bulk Order Requests: Master Unload – Data $100.00; Master Unload – Images $800.00; Master Unload – Data & Images $900.00; Weekly Data Download Free; Weekly Images Download Free" — [SOS UCC Fee Schedule (07/20)](https://bpd.cdn.sos.ca.gov/ucc/ucc-fee-schedule.pdf) [LIVE]. The portal manual says "The user must be logged in to access this functionality". Each bulk order starts with "a Privacy Warning along with the Terms and Conditions of Use" that must be accepted, and downloads stay available for six months — [bizfile Online Portal Manual §19](https://bpd.cdn.sos.ca.gov/ucc/ucc-online-help.pdf) [LIVE].
  - **Contents:** the UCC system's file types are "Financing Statement, Judgment Lien, State Tax Lien, Federal Tax Lien, and Attachment" (same manual §4.1). Whether the master unload carries all five types is not stated; likely, but unconfirmed. The JL1 filing fee is $10 (up to 2 pages) or $20 — [SOS UCC forms](https://www.sos.ca.gov/business-programs/ucc/forms) [LIVE].
  - **Names / addresses:** yes / yes. "Filings and information contained in filings you submit to the Secretary of State are public record, including names, phone numbers, email addresses, and mailing and street addresses" — [SOS UCC forms](https://www.sos.ca.gov/business-programs/ucc/forms) [LIVE]. The JL1 form asks for judgment debtor addresses (manual §12).
  - **Records:** **not published** (no JL1 count found).
  - **Terms:** the bulk Terms and Conditions sit behind the login and were not read.
  - **Already held?** No (no `ca.sos.*` source) — [REPO docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md).
- **California mortgages/releases:** there is no statewide recorder; documents are recorded by the 58 county recorders, and prior sweeps found no statewide source — [REPO docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md); [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md). The AG's 2924m foreclosure-sale list redacts address, APN and grantee [PRIOR]. For scale, California's 11.9% population share implies about 10.7M of the 89.7M mortgages recorded 2016–2025 (ESTIMATE, [Census 2020](https://www.census.gov/data/tables/2020/dec/2020-apportionment-data.html)). They sit with county recorders and can be reached only county by county.

### Inferences
- The two statewide recorders (AK, HI) are the only West sources that hit all three gaps at once: mortgages, releases and recorded judgment liens (HRS 636-3, AS 09.30.010), in one index. Both need a negotiated bulk licence, not a subscription click-through.
- Oregon is the cleanest judgment buy: one statewide circuit-court system, a published price and a civil judgment index. The open question is whether the owner's internal use fits "End User" (no redistribution), or whether history needs the $2,325/month reseller-with-bulk level.
- Washington's free Judgment Search (held) already covers about 32,000 civil superior judgments a year in 37 counties. The paid AOC route adds district courts (at least 34,672 default judgments a year) plus Pierce, but brings no addresses and a commercial-solicitation ban.
- The population-share mortgage estimates for AK and HI are crude. Alaska's 1,000 documents a day include many mining-claim filings, so mortgages are likely a smaller share of its volume than in an urban county.

### Gaps
- Oregon: the OJCIN judgment index fields (debtor address? amount?) and how far back a one-time bulk transfer goes are not published; the bulk agreement text was not found.
- Washington: whether the AOC would contract to give judgment data to a judgment buyer under III.C; the overlap between district-court judgments and superior "Transcript of Judgment" rows; why King superior shows 0 in the JIS tables (assumed to be its own system).
- Alaska: the Rule 37.8(d) fee amounts; whether CourtView data carries addresses; whether DNR sells index data (only image CDs are listed).
- Hawaii: the BOC bulk price and licence terms; the split by document type of the 344,000 annual documents (the page is undated); FY2024–25 court figures (the Data Book shows NA and the judiciary host returns 403). The RecordEASE site could not be re-read (robots disallow), so its prices and terms are as of the earlier sweep.
- California: the JL1 count per year; whether the UCC master unload includes judgment liens; the bulk Terms and Conditions (behind login).

## 2. Do the records carry party names and addresses?

### Takeaway
Every source in the ranking carries party names. Only the California SOS judgment-lien file is shown to carry debtor addresses. Washington's AOC data and Hawaii's court bulk exclude addresses by rule; Oregon, Alaska's court bulk and both recorders' indexes have no confirmed address field.

### Cited Findings
- OR OJCIN civil judgment index: names (index); addresses unconfirmed — [CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf).
- WA AOC JIS: names yes; addresses excluded (policy III.G) — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md); "Participants' Addresses ... are not available to public users" — [JIS-Link](https://www.courts.wa.gov/jislink/) [LIVE].
- WA Judgment Search (held): debtor names on the hits, creditor names on the detail, a parcel number on property awards — [REPO config](/home/user/equity/config/courts_state/wa.courts.superior_judgments.yaml).
- HI Rule 10.17 bulk: home address limited to zip code — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md).
- HI BOC and AK DNR: grantor/grantee name indexes — [BOC FAQ](https://dlnr.hawaii.gov/boc/faqs/); [DNR About](https://dnr.alaska.gov/ssd/recoff/About) [LIVE].
- CA SOS UCC/JL1: names and "mailing and street addresses" are public — [SOS UCC forms](https://www.sos.ca.gov/business-programs/ucc/forms) [LIVE].

### Inferences
- Without addresses, OR, WA, HI and AK court rows would match only under the matcher's name-plus-ZIP or name-in-county rules (grade B or C). They reach grade A only where a recorded abstract or parcel link supplies the tie.

### Gaps
- The OJCIN and Alaska CourtView field lists are not published.

## 3. Price and terms (automation, resale, commercial use); is anything already a free bulk download?

### Takeaway
None of these is a free, loginless bulk download. The cheapest are California SOS weekly UCC data (free, but behind an account login) and Oregon OJCIN end-user reports (about $82/month). Bulk history costs $2,325/month in Oregon and is billed hourly in Washington. In Alaska and Hawaii the fee is negotiated and not published.

### Cited Findings
- OR: the end-user route costs about $36 + $17 per profile + $29 for reports + $170 setup; reseller with bulk costs $1,750 + $575 a month plus a $1,200 setup fee. The ToU bars data-broker use and databases third parties can reach, unless the subscriber is a reseller — [CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf); [OJCIN ToU](https://www.courts.oregon.gov/forms/Documents/OJCINTermsofUse.pdf) [LIVE].
- WA: $68/h programming, $67/h reporting, $15 per CPU minute, $62 per report, electronic file free. Commercial solicitation of named individuals is prohibited — [fee schedule](https://www.courts.wa.gov/dataDis/?fa=datadis.feeSchedule) [LIVE]; [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md). JIS-Link (a search screen) costs $0.145 per transaction with a $13 monthly minimum — [JIS-Link](https://www.courts.wa.gov/jislink/) [LIVE].
- AK DNR: image CDs, "Contact us for availability and current fees"; daily images $10–$30 per district per month (11 AAC 05.200) — [DNR fees](https://dnr.alaska.gov/ssd/recoff/fees); [11 AAC 05.200](https://www.law.cornell.edu/regulations/alaska/11-AAC-05.200) [LIVE].
- AK courts: fees set by the administrative director; none published — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md).
- HI BOC: a $1,000/month unlimited document subscription; automation barred without prior written authorization; bulk by contacting staff — [PRIOR Nationwide sweep west.md](/home/user/equity/research_notes/Nationwide%20recorder%20and%20judgment%20sweep/west.md) (not re-read: robots disallow).
- HI courts: the requester pays programming; at the Director's discretion — [PRIOR west.md](/home/user/equity/research_notes/Court%20judgment%20survey/west.md).
- CA SOS: master unload $100, weekly data free, logged-in users only — [fee schedule](https://bpd.cdn.sos.ca.gov/ucc/ucc-fee-schedule.pdf); [manual](https://bpd.cdn.sos.ca.gov/ucc/ucc-online-help.pdf) [LIVE].
- No terms read had an FCRA clause; the repo's own rule bars FCRA uses — [REPO CLAUDE.md](/home/user/equity/CLAUDE.md).

### Inferences
- CA SOS weekly UCC data is the only free statewide file here, but it needs a bizfile account. A memory note records an owner ruling of 2026-12-22 that free guest sessions with no account are allowed. That implies an account-based route is an owner decision, not pre-approved.

### Gaps
- Not read because they are unpublished or behind a login: the OJCIN bulk agreement, the AOC dissemination contract, the BOC bulk licence and the CA bizfile bulk terms. Not read because blocked: the BOC RecordEASE site (robots `Disallow: /`) and the Hawaii Judiciary site (HTTP 403).

## 4. Is it already in the repo?

### Takeaway
Two West statewide sources are already held: the WA Judgment Search (built, disabled pending an owner ruling) and the WA Digital Archives county indexes (20 counties). Everything else in this note is new.

### Cited Findings
- `wa.courts.superior_judgments`: built, `enabled: false`; the site holds 2,565,002 judgments — [REPO config](/home/user/equity/config/courts_state/wa.courts.superior_judgments.yaml); listed as "BUILT, HELD" in [REPO docs/sources/judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md).
- `wa.*.archive_land_records` (20 counties), free, 10 years — [REPO config/sources.yaml](/home/user/equity/config/sources.yaml).
- `ak.courts.general_civil_filed` (filings, not judgments) and `or.ossa.sheriff_sales` are held — [REPO docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md).
- docs/judgment_coverage.md (generated 2026-12-09, before the WA build) lists AK, CA, HI, OR and WA among states with no state or local judgment source — [REPO docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md).
- No `ca.sos.*`, `hi.boc.*`, `ak.dnr.*` or OJCIN source exists — [REPO config/sources.yaml](/home/user/equity/config/sources.yaml); [REPO docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md).

### Inferences
- Turning on `wa.courts.superior_judgments` (owner ruling) is the largest West judgment gain available at no cost: about 318,000 civil judgments for 2016–2025, at about 31,800 a year (ESTIMATE from 2024 resolutions), with no purchase.

### Gaps
- Lake row counts for the WA Digital Archives counties were not read (search index not pulled, per CLAUDE.md).

## 5. Ranking by records gained, and what is left out

### Takeaway
By new records over 2016–2025, two judgment sources lead: Oregon OJCIN (about 390k–520k, estimated) and Washington's AOC JIS (about 450k, estimated). Next come the Hawaii BOC (about 394k mortgages estimated, plus releases and judgment liens) and the Alaska DNR (about 198k mortgages estimated). Court bulk in Hawaii (about 66k) and Alaska (about 40k) is small. California's SOS judgment liens cannot be ranked because no count is published. Once the owner rules, the free, already-built WA Judgment Search (about 318k civil judgments estimated) beats every paid option.

### Cited Findings

| Rank | Source | State | Gap | Records gained 2016–2025 | Basis | Names / addresses | Price | Access | Held? |
|---|---|---|---|---:|---|---|---|---|---|
| — | WA Superior Court Judgment Search | WA | judgments | ≈318,000 civil (site holds 2,565,002 all types) | 2024 resolutions (published) × 10, ESTIMATE | yes / no | free | anonymous JSON search | **already held** (built, disabled) |
| 1 | OJCIN civil judgment index + bulk | OR | judgments | ≈390,000–520,000 | 2025 terminations (published) × Alaska shares, ESTIMATE | yes / unconfirmed | ≈$82/mo end user; $2,325/mo + $1,200 bulk | paid subscription / bulk agreement | no |
| 2 | AOC JIS data dissemination (district courts + Pierce) | WA | judgments | ≈450,000 | 34,672 district defaults (2024, published) + small claims + Pierce, ESTIMATE | yes / no (excluded) | $67–68/h + $62/report | records request / contract | no |
| 3 | Bureau of Conveyances index | HI | mortgages, releases, recorded judgments | ≈394,000 mortgages (≈3.4M documents of all types) | population share (mortgages); 344,000 docs/yr published | yes / no | bulk unpublished; $1,000/mo document subscription | negotiated bulk; automation barred | no |
| 4 | DNR Recorder's Office | AK | mortgages, releases, recorded judgments | ≈198,000 mortgages (≈2.5M documents at ~1,000/day × ~250 workdays, ESTIMATE) | population share; 1,000 docs/day published | yes / no | image CDs: contact; images $10–30/district/mo | paid images; robots blocks search | no |
| 5 | Judiciary bulk (Rule 10.17) | HI | judgments | ≈66,000 | FY2023 caseload × Alaska shares, ESTIMATE | yes / zip only | programming cost | written request | no |
| 6 | Court System bulk (Rule 37.8) | AK | judgments | ≈40,000 | 4,025 judgment-stage dispositions FY24 (published) × 10 | yes / unconfirmed | unpublished | written request | no (filings PDF held) |
| unranked | SOS UCC bulk incl. Notice of Judgment Lien (JL1) | CA | judgments (business personal property) | not published | — | yes / yes | $100 master; weekly free | account login + click-through terms | no |

Sources for each row are in section 1.

#### Left out (fewer than 10,000 records, no party names, search-only, blocked or already settled)
- CA Court Statistics Report / JBSIS — counts only, no names — [CSR 2026](https://courts.ca.gov/system/files/file/csr_2026.pdf).
- CA AG 2924m foreclosure-sale list — redacts address, APN and grantee [PRIOR Nationwide sweep west.md].
- HMDA loan records (all states) — no borrower names.
- WA JIS-Link — search-screen subscription, no addresses, not bulk — [JIS-Link](https://www.courts.wa.gov/jislink/).
- WA dw.courts.wa.gov and the Odyssey Portal Smart Search — search only (reCAPTCHA on Smart Search) [PRIOR; REPO config].
- AK CourtView — robots `Disallow: /` [PRIOR].
- HI eCourt Kōkua — CAPTCHA; the judiciary host answers 403 [PRIOR; 403 again today].
- HI BOC RecordEASE search site — robots `Disallow: /`, login, automation ban (the bulk route is ranked above; the site itself is not usable).
- AK General Civil Cases Filed PDF — already held; filings, not judgments (about 10k filing rows a year) [REPO].
- OR OSSA sheriff sales — already held; dozens of listings [REPO].
- WA DOR REET — sales totals only [REPO docs/sources/recorder-sources.md].
- Statewide mortgage sources in CA, OR, WA — none exist (recording is by county); the WA Digital Archives is already held.
- Excluded by the brief: publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, bankruptcy email notices, SEC loan files.

### Inferences
- Order of action by value per dollar:
  1. Get the owner's ruling on the held WA Judgment Search (free).
  2. Take an OJCIN end-user subscription with the $29 report package for daily judgments going forward, then price a one-time bulk transfer for history.
  3. Send written bulk requests to the Hawaii BOC and the Alaska DNR. Each would add mortgages, releases and recorded judgment liens for a whole state in one file.
  4. Request WA AOC data only once the commercial-solicitation question is settled.

### Gaps
- All judgment counts except WA district-court defaults and AK judgment-stage dispositions are estimates. Mortgage counts for AK and HI are population-share estimates. A real count needs the agencies' own figures, and none of them publishes one.
- Alaska FY25 and Hawaii FY24–25 court statistics were not available.
