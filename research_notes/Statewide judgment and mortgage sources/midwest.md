# Statewide judgment and mortgage sources: Midwest (OH, IN, MI, IL, WI, MN, IA, MO)

Checked 2026-12-24 unless a line says otherwise. Counting only: nobody was contacted, nothing was signed up for or bought, no bulk file was downloaded. Published fee schedules, data dictionaries, agreements, annual statistics and catalog pages were read. "DERIVED" marks arithmetic done for these notes. "Estimate" marks a judgment count worked out from official filing or disposition counts, because no state in the region publishes a count of money judgments entered. Pages that could not be read are listed under "Access notes" at the end of the first section.

Builds on `research_notes/Court judgment survey/midwest.md` (2026-12-07), `research_notes/Court judgment survey/summary.md`, `research_notes/Court judgment survey/recorder_indexes.md` and the Midwest rows of `reports/Lookup portals to bulk data.md`, `reports/Recorder data records laws by state.md`, `reports/State by state gaps and risks.md` and `reports/US data coverage by item.md`. Where a line relies on those notes it says "(prior notes)".

Already left out by the owner or by earlier checks, and not re-researched: publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, bankruptcy email notices, SEC loan files.

## Which states have a statewide judgment source, and a statewide mortgage/release source? How many records each, which years?

### Takeaway
Four of the eight states sell or license a statewide state-court judgment feed: **Minnesota** (Judgments extract, $750 + $150/month, judgments from 2009, names, addresses, amounts and satisfaction dates), **Wisconsin** (WCCA REST, $12,500/year), **Indiana** (IOCS bulk data, by application, $0.01–$0.15 per case) and **Michigan** (MiCOURT API, by JIS approval, price not published). Together they could add an estimated 400,000–430,000 judgments a year, more than twice the about 180,000 state judgments the lake holds for the whole country. **Missouri, Iowa, Illinois and Ohio** have no usable statewide route: Missouri bars bulk for commercial gain, Iowa offers only a $25/month search screen, and Illinois and Ohio have no statewide case system open to the public. **No state in the region has a usable statewide mortgage or release source.** Iowa Land Records is the only statewide recorder index (more than 25 million documents, all 99 counties), but it needs a login, its terms ban robots and private commercial aggregation, and it sends bulk buyers to each of the 99 counties.

### Cited Findings

#### Wisconsin
- **Gap:** judgments (WCCA REST covers them); mortgages and releases have no statewide source.
- **Source:** WCCA REST interface. This is the Consolidated Court Automation Programs (CCAP) subscription that downloads "limited public information contained in the CCAP case management system and displayed on the Wisconsin Circuit Court Access (WCCA) website", for every Wisconsin circuit court — [WI Court Data Subscription Agreement, Rev. 08/2022](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf) (checked 2026-12-24)
- **Access:** paid subscription to a REST API.
  - The subscriber "must create its own applications to download WCCA Information".
  - CCAP may limit access to 5 p.m.–7 a.m. Central on weekdays — [REST agreement §X](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)
  - The public WCCA site itself has a CAPTCHA (prior notes).
- **Records: about 79,000 judgments a year, published.** Wisconsin circuit courts in 2024:
  - 159,419 civil and small-claims cases opened.
  - Disposed of by "Default/Uncontested Judgment": 79,028. By court trial or judicial disposition: 3,640. By jury trial: 110.
  - Small claims: 126,831 opened, 70,131 default/uncontested judgments.
  - Large-claim "Money Judgment" cases: 11,912 opened, 5,799 default judgments.
  - "Foreclosure of Mortgage": 4,683 opened.
  - The counts include evictions (26,789 opened).
  - Source: [WI Civil/Small Claims Disposition 2024, certified 3/3/2025](https://www.wicourts.gov/publications/statistics/circuit/docs/civildispostate24.pdf) (checked 2026-12-24)
- **Years:** whatever WCCA displays.
  - Records from before a county adopted CCAP are excluded "except to the extent such records have been back loaded" — [REST agreement §IV.G](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)
  - Dismissed small-claims cases are removed from WCCA 2 years after the final order (2018 change), per a search-result summary of the [WCCA FAQ](https://wcca.wicourts.gov/faq)
- **Limit:** "WCCA Information is not the Judgment and Lien Docket under Wis. Stat. § 806.10. The Judgment and Lien Docket is available from the Clerk of Circuit Court" — [REST agreement §IV.F](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)
- **Names / addresses:** yes and yes.
  - The WCCA web app's case-party record holds `name`, `status`, `address` and `effDate`.
  - Its judgment-party table has the columns "Party type", "Name", "Dismissed", "Status", "Address" and "Attorney name".
  - Source: [WCCA app bundle](https://wcca.wicourts.gov/versionedResource/76a4bbd5/js/index.packed.js) (read 2026-12-24)
- **Price:** "a non-refundable subscription fee of $12,500 for 12 months" — [REST agreement §XIII](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf). This confirms the earlier $12,500 quote.
- **Terms** (source for all: [REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)):
  - The subscriber is the "sole user"; rights "may not be transferred, assigned, delegated, or sold"; REST access may not be shared, "including subsidiaries" (§V).
  - Redistribution is allowed on the websites listed in Exhibit A (§VII.D).
  - The subscriber must "update all of its records ... within seven (7) days after receiving WCCA Information" (§VIII.D) and show a not-official-record notice to every user (§VIII.C).
  - The subscriber may not require anyone "to pay for the removal or modification" of data (§VI.B).
  - CCAP may audit and may ask for two logins to the subscriber's system (§IX).
  - On termination the subscriber must destroy downloaded data, except data already worked into a report or analysis (§XII.F).
  - There is no FCRA or no-solicitation clause; an employer notice applies only to criminal data (§VIII.F).
- **Already held?** No.
  - WI has no state or local court judgment source in the lake ([docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md), lake refresh 2026-12-09).
  - Its statewide rows in [docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md) are only `wi.statewide.parcels` and `wi.revenue.retr` (transfers).
- **Mortgages/releases:** no statewide system; recording is with 72 county registers of deeds. Wis. Stat. 59.43 prices electronic copies at $2/$1 a page unless there is a contract (prior notes, [FindLaw 59.43](https://codes.findlaw.com/wi/municipalities-ch-59-to-68/wi-st-59-43/)).

#### Minnesota
- **Gap:** judgments (the Judgments extract covers them); mortgages and releases have no statewide source.
- **Source:** the State Court Administrator's Office (SCAO) bulk data extract "Judgments". It covers "civil and family cases that have received a judgment", mortgage foreclosures included.
  - Sources: [MN Extract Mapping, last revised 5/1/2025](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf); [Bulk Data Extracts FAQ, May 2025](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/FAQ-Bulk-Data-Extracts.pdf) (both checked 2026-12-24)
  - The mncourts.gov landing page was blocked, so these are the court's own copies on its document host (see Access notes).
- **Access:** bulk file.
  - A single pipe-delimited .txt file is "completely overwritten each week", updated every Monday — [FAQ](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/FAQ-Bulk-Data-Extracts.pdf)
  - It is delivered "via a secure delivery method as determined by the STATE (e.g. SFTP site)" — [Bulk Data Verification and Indemnification Agreement, March 2025, §2.a](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Bulk-Verif-and-Indemnification-Agreement-(on-going-subscriber).pdf)
- **Records: estimate 50,000–80,000 judgments a year; about 0.9–1.3 million judgments in the file (2009–2026).** No row count is published; the file is about 707,000 KB — [Fee Schedule](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Fee-Schedule.pdf). Basis for the estimate:
  - 663,745 consumer-debt cases were filed in district and conciliation court over 2011–2021, about 60,000 a year — [MN State Law Library CLE, 2026-02-11](https://mn.gov/law-library/assets/2026-02-11%20Debt%20Collection%20Lawsuits%20in%20MN%20-%20State%20Law%20Library%20CLEpdf_tcm1041-724709.pdf)
  - 34,133 major civil filings in 2024, 7,009 of them contract — [MN Filings by WCL Type 2018–2024](https://www.lcc.mn.gov/hcpi/background/2.%20Effect%20of%20Liability%20Laws%20on%20Insurance%20Costs%20and%20Whether%20Tort%20Reform%20Could%20Reduce%20Costs/Civil%20Case%20Statistics%20Trends%202018%20-%202024.pdf)
  - More than 70% of debt suits end in default judgment — [Pew 2020](https://www.pew.org/-/media/assets/2020/05/debt-collectors-to-consumers.pdf) (via `research_notes/US data coverage by item/judgments_liens_courts.md`)
  - The extract also holds family judgments, so the range is wide.
- **Years:** "The judgment date ranges from 1/1/2009 - current" — [Extract Mapping](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf). Records drop out when they become non-public or are destroyed under the retention schedule — [FAQ](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/FAQ-Bulk-Data-Extracts.pdf)
- **Names / addresses:** yes and yes. Source: [Extract Mapping](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf)
  - Party fields: Party Full Name, Party Address Line1–4, City, State, Zip and case type.
  - Judgment fields: Judgment Date; Judgment Award Entered, Docketed, Expiration, Satisfy and Inactive dates; inactive reason (for example Bankruptcy); Original Principal Amt.
  - Award fields: Award Party Role (Creditor/Debtor), Award Party Name, Satisfaction Type (Full).
- **Price:** Judgments costs $750.00 initial plus $150.00 a month. Source: [Fee Schedule](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Fee-Schedule.pdf)
  - Pricing is "as of July 2024; Probate and Conciliation added May 2025" (page dated 5/8/2025).
  - Eviction Judgments costs $500 + $40/month; Conciliation costs $500 + $40/month.
  - "Both the initial and monthly fees are required"; billing is monthly, by check only — [FAQ](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/FAQ-Bulk-Data-Extracts.pdf)
  - This confirms the earlier "about $750 + $150/month" quote. DERIVED: $2,550 in the first year, $1,800 a year after.
- **Terms** (source for all: [agreement, March 2025](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Bulk-Verif-and-Indemnification-Agreement-(on-going-subscriber).pdf)):
  - The user must download and install every weekly full update and "destroy prior downloaded data" (§2.a).
  - On termination the user must "purge all of the Records" and certify it (§1.c).
  - Fee-waiver users (education or news media only) promise "the Records will not be used for commercial purposes or resale" (§2.b). No resale ban for full-fee users was found in the text.
  - The data "shall not be used in place of a criminal history background check" (§4).
  - The user must pass the use limits to its "employees, agents, clients, customers, and other third party recipients" (§5).
  - The user indemnifies the State (§8); no assignment without consent (§13).
  - There is no FCRA or no-solicitation clause.
- **Already held?** No.
  - MN has no state or local court judgment source in [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md).
  - The MN statewide sources held are parcels, `mn.statewide.last_sale` and `mn.statewide.ecrv` (deeds and sales, not mortgages) ([docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md); [docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)).
- **Mortgages/releases:** no statewide recorder index. The eCRV download API is for local governments only ([docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md), prior notes).

#### Indiana
- **Gap:** judgments (bulk by application); mortgages and releases have no statewide source.
- **Source:** bulk data and compiled information from the Indiana Office of Judicial Administration (IOCS), under Admin. Rule 9(F), now the Rules on Access — [IOCS bulk data page](https://www.in.gov/courts/iocs/statistics/bulk-data/); [bulk data guide, marked "Updated 1/1/2027"](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf) (both checked 2026-12-24; the guide's printed date is later than today)
- **Coverage:**
  - Odyssey is in all 92 counties. Every trial court is on it except nine that handle juvenile cases and 13 city and town courts — [Indiana Lawyer](https://theindianalawyer.com/?p=178320); [MyCase help](https://www.in.gov/judiciary/help/mycase/)
  - For non-Odyssey courts, approval is "subject to the ability of OJA to obtain the information without undue hardship" — [guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)
- **Access:** records request plus contract. Sources: [IOCS page](https://www.in.gov/courts/iocs/statistics/bulk-data/); [guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)
  - The requester files an online form, IOCS approves non-confidential data, and the requester signs a User Agreement.
  - Delivery is by file drop or messaging (updates about every 15 minutes, prior notes).
  - Contracts expire each January 15.
  - Counties are not obliged to supply data, and "provision of data may be based on the requester paying the fair market value of the information".
- **Records: estimate about 129,000 judgments a year (2024), about 1.5 million for 2015–2024.**
  - 2024 filings, all courts: Civil Collections 140,846 (up 53.2% on 2023), Small Claims 77,278, Eviction 68,866, Mortgage Foreclosure 9,120, Civil Plenary 10,718.
  - 2024 dispositions: Civil Collections 133,710, Small Claims 95,330.
  - 2015–2024 filings: Civil Collections 839,009, Small Claims 1,575,235 (DERIVED sums of the report's table). The report prints identical 2015 and 2016 values, and before 2022 small claims include evictions.
  - Source for the counts: [2024 Indiana Judicial Service Report](https://secure.in.gov/courts/iocs/files/2024-indiana-judicial-service-report.pdf)
  - Judgment rates applied: 56% for contract cases and 65% for small claims (NCSC 2013 sample) — [NCSC Landscape 2015](https://iaals.du.edu/sites/default/files/documents/publications/landscape_civil_justice_report_2015.pdf) (via `research_notes/US data coverage by item/judgments_liens_courts.md`)
- **Years:** cases since each county's Odyssey start. Civil Collection is a reported case type for cases "filed after January 1, 2002" — [2024 report](https://secure.in.gov/courts/iocs/files/2024-indiana-judicial-service-report.pdf)
- **Names / addresses:** not stated in the bulk documents.
  - MyCase, the public view of the same Odyssey data, shows parties. Whether party addresses and judgment amounts are in the bulk file is unconfirmed.
  - For confidential records, addresses are cut to the ZIP code — [IOCS page](https://www.in.gov/courts/iocs/statistics/bulk-data/)
- **Price:** source [IOCS page](https://www.in.gov/courts/iocs/statistics/bulk-data/)
  - File drop: $0.01 per closed case; $0.10 per open case or case added since the last update; no charge for re-sent updates.
  - Messaging: $0.01 closed; $0.15 open or new.
  - One-time requests: $88.00 an hour, once a year.
  - DERIVED: about $24,000 one-time for the 2.41 million civil-collection and small-claims cases filed 2015–2024 (if closed), plus about $22,000 a year for the roughly 218,000 new ones at $0.10.
- **Terms:**
  - The requester must say whether related businesses "will participate in the use and dissemination of the data", state the purpose and how it fits Rule 9, and give "a copy of the applicant's policies or user agreement used with subscribers, customers, clients" — [guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)
  - "Currently the Court prohibits a requester from further distribution of data in bulk (meaning the whole or a substantial part of the bulk file received from the court)" — [guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)
  - The User Agreement may be waived only for compiled data "that will not be resold, used commercially, or contain financial information" — [IOCS page](https://www.in.gov/courts/iocs/statistics/bulk-data/). The full-fee contract text is not published.
  - MyCase itself bans robots and aggregation and points bulk users to this program (prior notes; [MyCase terms](https://www.in.gov/courts/policies/tou-mycase/)).
- **Already held?** No statewide source.
  - County level only: `in.hamilton.judgment_dockets` ([config/sources.yaml](/home/user/equity/config/sources.yaml)).
  - IN is listed with no state or local judgment source in [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md) (refresh 2026-12-09).
  - `in.dlgf.sales_disclosures` is held statewide, but it has only Y/N mortgage flags, with no lender or amount ([docs/sources/recorder-sources.md](/home/user/equity/docs/sources/recorder-sources.md)).
- **Mortgages/releases:** no statewide system. Recorder bulk is "by contract only", and bulk users may not pass data to third parties for commercial purposes (IC 36-2-7-10.1, prior notes, [FindLaw](https://codes.findlaw.com/in/title-36-local-government/in-code-sect-36-2-7-10-1/)).

#### Michigan
- **Gap:** judgments (API by approval); mortgages and releases have no statewide source.
- **Source:** the MiCOURT REST API (Case Search API) of Judicial Information Systems (JIS). It covers courts on the JIS case management system: "As of February 27, 2026, 260 of 302 courts are using JIS CMS", including 116 district and 70 circuit courts — [JIS Legislative Report 2026](https://www.courts.michigan.gov/493034/siteassets/reports/jis/jis-legislative-report-2026.pdf) (checked 2026-12-24)
- **Access:** API by approval.
  - Developers need a OneCourtID from JIS and start on the Starter package, which "allows you to make a limited number of calls per day". "Any package subscription request other than the Starter package requires JIS approval" — [Get Started](https://developer.micourt.courts.michigan.gov/get-started)
  - Starter developers "will only be returned the first 10 results of a search" — [Case Search API docs](https://developer.micourt.courts.michigan.gov/docs/case-search)
  - Every endpoint needs a subscription key and an OAuth2 token; the API supports file-date and civil case-type filters (prior notes).
  - The public MiCOURT case search has hCaptcha (prior notes).
- **Records: estimate about 140,000 judgment-type dispositions a year (2023).** Source: [MI 2023 Court Caseload Report, statewide](https://www.courts.michigan.gov/siteassets/reports/statistics/caseload/2023/statewide.pdf) (checked 2026-12-24; the 2024 and 2025 statewide files returned 404)
  - District court civil: 226,697 new filings; disposed of as "Uncontested/Dflt/Settled" 123,743 and by bench verdict 1,004.
  - Small claims: 29,535 new; 11,722 uncontested/default/settled; 3,940 bench verdicts.
  - Summary proceedings (mostly evictions): 181,540 new; 87,152 uncontested/default/settled; 16,777 bench verdicts.
  - Circuit court general civil: 15,348 new filings.
  - "Settled" is in the same column as defaults, and the JIS courts' share was not split out, so this is an estimate.
- **Years / names / addresses:** not published for the API. The public search is keyed on cases and unique party IDs (UPI), so names are likely; addresses are unconfirmed.
- **Price:** not published; the packages page shows no packages or prices to a signed-out reader — [MiCOURT API Packages](https://developer.micourt.courts.michigan.gov/packages)
- **Terms:** the developer portal's Terms of Use page was empty ("{coming soon}") on 2026-12-07 (prior notes).
- **Already held?** No state court source. Held: `mi.detroit.blight_judgments`, administrative, 587,954 rows ([docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md)), and `mi.wexford.recorder_index`, one county ([config/sources.yaml](/home/user/equity/config/sources.yaml)).
- **Mortgages/releases:** no statewide system (83 registers of deeds). Under *Title Office*, FOIA yields to statute-set recorder fees (prior notes in [reports/Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)).

#### Missouri
- **Gap:** judgments, mortgages and releases; no usable statewide route.
- **Source:** Case.net (statewide search). Bulk goes only through the state judicial records committee.
- **Access:** blocked.
  - robots.txt disallows `/cnet/` and `/casenet/` and quotes COR 2.02: "Access to any Missouri judicial website, including but not limited to Case.net, by a site data scraper or any similar software ... is expressly prohibited" — [courts.mo.gov/robots.txt](https://www.courts.mo.gov/robots.txt) (checked 2026-12-24)
  - The clerk handbook text of COR 2 reads "Bulk distribution of court records shall be made only upon approval of the state judicial records committee. Under no circumstances shall bulk distribution of court records be made for commercial gain" — [MO clerk handbook, COR 2](https://www.courts.mo.gov/courts/ClerkHandbooksP2RulesOnly.nsf/E2AA3309EF5C449186256BE20060C329/DC2E80286AFA4AD286256CA60051DEE2). This is from search excerpts only: the page returned 403, and the rule's current date is unverified.
- **Records (denominator only): estimate about 117,000 judgments a year.**
  - FY2024 filings: Associate Civil/Small Claims 199,830, Circuit Civil 54,203 — [MO Judicial Report Supplement FY2024, Table 1](https://www.courts.mo.gov/archive/file.jsp?id=69053)
  - The estimate applies the NCSC 46% judgment rate to 254,033 filings ([NCSC Landscape 2015](https://iaals.du.edu/sites/default/files/documents/publications/landscape_civil_justice_report_2015.pdf)).
- **Names / addresses / price:** not applicable (no route).
- **Already held?** No. MO has no judgment or recorder source; its statewide rows are licence and other lists ([docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md)).
- **Mortgages/releases:** no statewide system. Recorders' non-paper copies are capped at search plus duplication cost (prior notes, [reports/Recorder data records laws by state.md](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)).

#### Iowa
- **Gap:** judgments, mortgages and releases. The only statewide land-records system is closed to bulk use.
- **Judgment source:** Iowa Courts Online.
  - The basic docket is free. "Advanced Case Search" costs "$25/month" and "does not give you document access" — [Iowa Courts Online registration](https://www.iowacourts.state.ia.us/ESAWebApp/ESARegistration.jsp) (checked 2026-12-24)
  - It is a search screen, not a bulk file; its terms were not read.
  - Iowa Code 8B.31 deals with contracts "to purchase information or data from the Iowa court information system" — [Iowa Code 8B.31 (2016)](https://www.legis.iowa.gov/docs/code/2016/8B.31.pdf). Only the 2016 text was seen, as a search snippet; its current status was not found.
  - No published Iowa Judicial Branch bulk-data program or fee schedule was found.
- **Judgment denominator:** 2025 district court filings were Civil 58,665 and "Small Claims & Infractions" 97,339 (one combined column) — [Iowa LSA, District Court Filings 2011–2025](https://www.legis.iowa.gov/docs/publications/FCTA/1607896.pdf) (checked 2026-12-24)
  - Civil includes domestic relations, foreclosures and contract cases over $5,000.
  - The small-claims share of the combined column is not published, so no judgment estimate is given.
- **Mortgage source:** Iowa Land Records (ILR), the statewide index for all 99 counties: "Access over 25 million documents" — [ILR 2025–2026 Annual Report, July 2026](https://iowalandrecords.org/wp-content/uploads/2026/07/2025-2026-Annual-Report_published-July-2026.pdf). It is out of reach:
  - A login is required; individuals may view 10 documents a day and business users 120 — [ILR Search FAQ](https://iowalandrecords.org/resources/search-faq/)
  - Terms ([ILR Terms](https://iowalandrecords.org/terms/), checked 2026-12-24):
    - "unauthorized use of any robot, spider or other automated device on the website, will be investigated and appropriate legal action will be taken"
    - "Iowa Land Records is not intended to serve as a conduit for facilitating the aggregation of data for private commercial use or for resale"
    - "Organizations seeking bulk data are required to seek it from individual Iowa counties"
  - The share of mortgages and releases in the 25 million documents is not published.
- **Already held?** No statewide source.
  - Held: `ia.polk.sheriff_writs` (2,440 rows, Polk County; [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md)) and the county indexes `ia.cerro_gordo.recorder_index` and `ia.hamilton.recorder_index` ([config/sources.yaml](/home/user/equity/config/sources.yaml)).
  - ILR was already marked "blocked" in [reports/State by state gaps and risks.md](/home/user/equity/reports/State%20by%20state%20gaps%20and%20risks.md).

#### Illinois
- **Gap:** judgments, mortgages and releases; no statewide public case system.
- **re:SearchIL:** the Supreme Court's statewide remote-access system, under the Remote Access Policy (revised effective December 18, 2020). Source: [IL Remote Access Policy §6](https://efile.illinoiscourts.gov/wp-content/uploads/2022/10/Remote_Access_Policy.pdf) (checked 2026-12-24)
  - It is not a bulk channel: "Neither the court nor the clerk is required to grant a request for Bulk Distribution".
  - "A local rule or order is required to authorize any written request for Bulk Distribution".
  - The requester must certify the records "will not be used directly or indirectly to sell a product or services to an individual or the general public".
  - re:SearchIL requires registration (prior notes).
- **Judici** (private portal for 82 Illinois courts): its FAQ says bulk distribution is not available, its services are "person-centric", and its terms bar keeping substantial portions of data (search-result summary of [Judici FAQ](https://judici.com/faq.jsp)).
- **Denominator:** 390,887 new civil filings in Illinois circuit courts in 2024, up from 342,439 in 2023 — [Illinois Courts 2024 Annual Report, Circuit Court Case Chart](https://ilcourtsaudio.blob.core.windows.net/antilles-resources/resources/72a53c08-f828-4acc-865b-e86778a8df41/2024%20Annual%20Report.pdf). The small-claims share was not legible in the extracted text.
- **Already held?** No state court source. Held: Chicago DOAH, DOE and vacant-building administrative judgments (421,559 rows), Cook recorder 2011–2015, and `il.ptax.transfers` ([docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md); [docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md)).
- **Mortgages/releases:** no statewide system. 55 ILCS 5/3-5018 lets recorders negotiate bulk prices county by county (prior notes).

#### Ohio
- **Gap:** judgments, mortgages and releases; no statewide public case system.
- **Source:** none statewide. The Ohio Courts Network (OCN) is a closed exchange for courts and justice partners. Sup.R. 44–47 exclude OCN-sourced information from the definition of "case document" (search-result summary of [OCN introduction, 2015](https://supremecourt.ohio.gov/Boards/Sentencing/Materials/2015/Feb/OCNIntro.pdf)).
- **Route:** per court, under Sup.R. 11.15 (renumbered from Sup.R. 46 on July 1, 2026): "any person, upon request, shall receive bulk distribution of information in court records, provided that the bulk distribution does not require creation of a new compilation", at actual cost (prior notes; [Ohio Rules of Superintendence](https://www.supremecourt.ohio.gov/docs/LegalResources/rules/superintendence/Superintendence.pdf)). This is a records-request route, county by county or court by court, not one statewide file.
- **Denominator:** in 2023, municipal and county courts took in 345,889 civil cases (20.4% of 1.7 million). They hear civil cases up to $15,000, small claims included — [Ohio LSC, Ohio Court Filings, August 2024](https://lsc.ohio.gov/assets/organizations/legislative-service-commission/files/current-ohio-facts-ohio-court-filings-august-2024-10020304.pdf). Common pleas civil was not broken out there.
- **Already held?** County level only.
  - Judgment liens: `oh.allen`, `oh.auglaize`, `oh.crawford`, `oh.meigs` and `oh.washington.judgment_liens` (CourtView and CaseLook certificates of judgment).
  - Recorder indexes: `oh.crawford`, `oh.hamilton`, `oh.meigs` and `oh.noble.recorder_index`.
  - Source: [config/sources.yaml](/home/user/equity/config/sources.yaml). OH appears with no state or local judgment source in the 2026-12-09 [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md), which predates those builds.
- **Mortgages/releases:** no statewide system. Recorders may not charge for internet index access (OAG 2000-046), but bulk commercial extraction costs actual cost plus 10% (prior notes).

#### Region ranking by records gained (state-court money judgments; no mortgage or release source qualifies)

| Rank | Source | State | Est. judgments a year | Est. records, 2016–2025 | Basis | Names / addresses | Price | Access certainty |
|---|---|---|---:|---:|---|---|---|---|
| 1 | MiCOURT API (JIS courts) | MI | ~140,000 | ~1.4M | 2023 district dispositions, uncontested/default/settled + bench, civil + small claims ([MI 2023](https://www.courts.michigan.gov/siteassets/reports/statistics/caseload/2023/statewide.pdf)); includes settlements | likely / unknown | not published | lowest: JIS approval; Starter returns 10 results; no terms text |
| 2 | IOCS bulk data (Odyssey) | IN | ~129,000 | ~1.5M (2015–2024) | 2024 filings × NCSC rates ([IN 2024](https://secure.in.gov/courts/iocs/files/2024-indiana-judicial-service-report.pdf)) | likely / unconfirmed | $0.01 closed, $0.10–$0.15 new per case; DERIVED ~$24k + ~$22k a year | medium: application, annual contract, no bulk redistribution |
| 3 | WCCA REST | WI | ~79,000 (official 2024 default/uncontested; ~83,000 with trial and judicial dispositions) | ~0.8M (estimate at the 2024 level) | ([WI 2024](https://www.wicourts.gov/publications/statistics/circuit/docs/civildispostate24.pdf)) | yes / yes | $12,500 a year | high: published agreement |
| 4 | Judgments extract | MN | 50,000–80,000 | 0.5–0.8M (whole file from 2009: ~0.9–1.3M) | consumer-debt filings and default rates (estimate) | yes / yes, plus amount, docketed, expiry and satisfied dates | $750 + $150/month (~$2,550 first year) | highest: published price, fields and agreement; weekly SFTP file |
| — | Case.net | MO | ~117,000 (denominator) | — | FY2024 filings × 46% | — | — | none: commercial bulk barred; scraper ban |
| — | No statewide route | IL, OH, IA | IL 390,887 civil filings (2024); OH 345,889 municipal and county civil (2023); IA 58,665 civil + 97,339 small claims and infractions (2025) | — | — | — | — | per-court requests only (OH Sup.R. 11.15; IL local orders) |

Mortgages and releases: no qualifying statewide source in any of the eight states (Iowa Land Records is left out; see below).

#### Left out (one line each)
- **Iowa Land Records** (IA, over 25M recorded documents, all 99 counties): login; terms ban robots and "aggregation of data for private commercial use or for resale"; bulk only from each county — [ILR Terms](https://iowalandrecords.org/terms/)
- **Iowa Courts Online Advanced Case Search** ($25/month): a search screen, not bulk — [registration page](https://www.iowacourts.state.ia.us/ESAWebApp/ESARegistration.jsp)
- **Missouri Case.net and bulk:** COR 2.02 scraper ban in robots.txt; bulk "Under no circumstances ... for commercial gain" — [robots.txt](https://www.courts.mo.gov/robots.txt)
- **re:SearchIL:** registration; no statewide bulk; bulk only per circuit by local order, with a no-sales certification — [IL RAP](https://efile.illinoiscourts.gov/wp-content/uploads/2022/10/Remote_Access_Policy.pdf)
- **Judici** (IL, 82 courts): no bulk, person-centric, no keeping substantial portions — [Judici FAQ](https://judici.com/faq.jsp)
- **Ohio Courts Network:** closed to the public; Ohio has only per-court Sup.R. 11.15 requests — [OCN intro](https://supremecourt.ohio.gov/Boards/Sentencing/Materials/2015/Feb/OCNIntro.pdf)
- **Public statewide search screens** (WCCA web CAPTCHA, MCRO bot ban, MyCase robot ban, MiCOURT hCaptcha): replaced by the paid or approved channels above (prior notes)
- **Wisconsin Judgment and Lien Docket (Wis. Stat. 806.10):** kept by each county clerk; not statewide and not in WCCA — [REST agreement §IV.F](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)
- **MN SOS central lien system:** tax liens, not court judgments; paid ([docs/sources/judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md))
- **HMDA and other national mortgage files:** no party names (exclusion rule)
- **Already held, but not mortgages:** `mn.statewide.ecrv` (deeds), `in.dlgf.sales_disclosures` (Y/N mortgage flag only), `il.ptax.transfers`, `wi.revenue.retr` ([docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md))
- **Owner-excluded, not re-researched:** publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, bankruptcy email notices, SEC loan files

### Inferences
- The four buyable or approvable feeds together would add an estimated 400,000–430,000 judgments a year (DERIVED from the table). That is more than twice the about 180,000 state judgments the lake holds nationally, and about 5% of the estimated 7.8 million judgments entered nationally each year.
- Minnesota is the best first buy. It has the most fields (amount, docketed, expiry and satisfaction dates, debtor and creditor roles, addresses), a published price of about $2,550 in the first year, and an automated weekly file.
- Wisconsin comes next. It is fully documented, but $12,500 a year buys about 79,000 judgments a year.
- Indiana may give the most records per dollar, but its terms and field list can only be read after applying.
- MN and WI terms fit the lake's model, with two operating burdens: MN requires a weekly full replace and a purge on exit; WI requires 7-day updates and destruction at termination, except data already worked into reports. A lake that keeps history must record which source snapshot each fact came from, so that a purge can be honoured.
- Indiana's rule against "further distribution of data in bulk", and its demand to see customer agreements, matter if derived data is ever shared. Internal use appears consistent with them; that is a reading, not a ruling.
- For mortgages and releases this region needs county-by-county contracts or requests (Ohio Sup.R./R.C. 149.43 and Iowa IPIB routes, per prior notes). There is no statewide shortcut.

### Gaps
- **Indiana:** the bulk field list (party addresses, judgment amounts) and the full-fee User Agreement text are not published. The guide carries a future date ("Updated 1/1/2027").
- **Michigan:** not found: MiCOURT package prices, result limits above Starter, whether date-range bulk pulls are allowed, address fields, and terms of use. The 2024 statewide caseload report was not at the expected URL.
- **Minnesota:** no row count is published (only a 707,000 KB file size). The family-judgment share is unknown, so the estimate range is wide.
- **Wisconsin:** WCCA history by county (CCAP start dates, back-loading) was not found.
- **Missouri:** the current text and date of the COR 2 bulk provision were seen only in search excerpts, because the handbook page returned 403.
- **Iowa:** no Judicial Branch bulk policy was found; the current effect of Iowa Code 8B.31 is unknown; the Advanced Case Search terms were not read; the small-claims share of the 97,339 combined column is unknown.
- **Illinois:** the small-claims share of the 390,887 civil filings was not legible.
- **Ohio:** no 2024 statewide civil total was found (the report moved to dashboards).
- **Judgment rates:** the 46%, 56% and 65% rates come from a 2013 NCSC sample and may not fit any one state.

#### Access notes (pages not read, and how pages were fetched)
- **Not read (blocked):**
  - mncourts.gov bulk data page and the same PDFs under mncourts.gov: HTTP 403 (Cloudflare); robots.txt also returns 403. The court's copies on mncourtsdocs.courts.state.mn.us (the host that search results cite) were used instead.
  - Missouri clerk-handbook COR 2 page: HTTP 403 to WebFetch; search excerpts were used.
  - Missouri Case.net: robots.txt disallows `/cnet/` and `/casenet/`; not fetched.
- **Robots.txt checks (2026-12-24, default client):** none of the robots.txt files on the hosts used disallows the pages read, and none names Claude or ClaudeBot.
  - No robots.txt (404 or a 404 page): www.wicourts.gov, wcca.wicourts.gov, mncourtsdocs.courts.state.mn.us, developer.micourt.courts.michigan.gov, www.iowacourts.state.ia.us, lsc.ohio.gov and www.lcc.mn.gov.
  - Blob host: ilcourtsaudio.blob.core.windows.net returned 401.
  - www.courts.mo.gov disallows only paths not used here: `/cnet/`, `/casenet/`, `/ecf/`, and others.
  - in.gov, courts.michigan.gov, iowalandrecords.org, legis.iowa.gov, efile.illinoiscourts.gov and mn.gov disallow only admin or other unused paths.
- **User-Agent disclosure:** earlier curl calls in this session sent a browser User-Agent string (`Mozilla/5.0`), copying the prior notes' practice, before the coordinator's rule against it. That includes the first fetch of the Minnesota document-host PDFs, made after mncourts.gov returned 403. Every document relied on above was re-requested on 2026-12-24 with the default client, no header changes, and returned HTTP 200: the four MN PDFs, the WI agreement, WI statistics and WCCA bundle, the MI caseload report, JIS report and developer pages, the MO Table 1, the ILR terms, search FAQ and annual report, the Iowa LSA table and Iowa Courts Online registration page, the IL RAP and annual report, the IN report, and the MN CLE and statistics PDFs.

## Names and addresses present?

### Takeaway
Minnesota's Judgments extract and Wisconsin's WCCA data carry both party names and party addresses. Indiana and Michigan probably carry names; their addresses are unconfirmed. No source was excluded for lacking names.

### Cited Findings
- MN Judgments extract fields include Party Full Name, Party Address Line1–4, Party City, Party State, Party Zip, Award Party Role and Award Party Name — [Extract Mapping, 5/1/2025](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf)
- WCCA case-party and judgment-party records include name and address — [WCCA app bundle](https://wcca.wicourts.gov/versionedResource/76a4bbd5/js/index.packed.js)
- Indiana: for confidential records, addresses are limited to ZIP. Non-confidential field lists are not published — [IOCS bulk data](https://www.in.gov/courts/iocs/statistics/bulk-data/)
- Michigan: the public case search posts to party-keyed `CaseDetails` and `UPIDetails` (prior notes). The API field list was not read.

### Inferences
- MN and WI addresses make grade-A matching possible (same name and same address) against parcel owner mailing and situs addresses, under the repo's matcher rules.

### Gaps
- Indiana and Michigan field lists, as above.

## Price and terms (automation, resale, commercial use)? Already a free bulk download?

### Takeaway
None of the eight states publishes a free bulk file of state-court judgments or recorded mortgages. All four usable feeds are paid or approval-based and are built for automated delivery (REST, SFTP, file drop). Each has use conditions: purge on exit (MN, WI), 7-day updates (WI), no bulk redistribution (IN) and JIS approval (MI). No FCRA or no-solicitation clause appears in the text read.

### Cited Findings
- **WI:** $12,500 for 12 months; sole user; no transfer; redistribution allowed on listed websites; 7-day updates; data destroyed on termination — [REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)
- **MN:** $750 + $150/month; weekly full replace; purge on termination; downstream notice. Commercial use is not barred for full-fee users; fee-waiver users promise no commercial use or resale — [Fee Schedule](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Fee-Schedule.pdf); [Agreement](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Bulk-Verif-and-Indemnification-Agreement-(on-going-subscriber).pdf)
- **IN:** $0.01, $0.10 or $0.15 per case, or $88 an hour; no further bulk distribution; annual contracts — [IOCS](https://www.in.gov/courts/iocs/statistics/bulk-data/); [guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)
- **MI:** price and terms not published — [Packages](https://developer.micourt.courts.michigan.gov/packages)
- **MO:** no commercial bulk — [MO handbook (search excerpt)](https://www.courts.mo.gov/courts/ClerkHandbooksP2RulesOnly.nsf/E2AA3309EF5C449186256BE20060C329/DC2E80286AFA4AD286256CA60051DEE2)
- **IL:** bulk only per circuit, with a no-sales certification — [IL RAP](https://efile.illinoiscourts.gov/wp-content/uploads/2022/10/Remote_Access_Policy.pdf)
- **IA:** ILR bars private commercial aggregation and robots — [ILR Terms](https://iowalandrecords.org/terms/)

### Inferences
- Honestly disclosing commercial use as a judgment buyer fits MN, WI and probably IN. It does not fit MO, nor Illinois's certification wherever the use could be read as selling services to individuals.

### Gaps
- State debt-collection licensing was not checked against these agreements; it is outside their terms.

## Already in the repo?

### Takeaway
None of the statewide sources above is held. The lake has no state-level court judgment source and no statewide mortgage or release index for any of the eight states.

### Cited Findings
- [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md) (lake refresh 2026-12-09): IN, MN, MO, OH and WI have no state or local judgment source. IA has only `ia.polk.sheriff_writs`. IL and MI have only administrative judgments (Chicago, Detroit).
- [config/sources.yaml](/home/user/equity/config/sources.yaml) registers only county-level sources:
  - Court: `in.hamilton.judgment_dockets`; `oh.allen`, `oh.auglaize`, `oh.crawford`, `oh.meigs` and `oh.washington.judgment_liens`.
  - Recorder indexes: `ia.cerro_gordo`, `ia.hamilton`, `mi.wexford`, `mn.mille_lacs`, `oh.crawford`, `oh.hamilton`, `oh.meigs` and `oh.noble`.
  - The only `*.statewide.*` ids for these states are parcels, `mn.statewide.ecrv` and `mn.statewide.last_sale`.
- [docs/coverage_by_county.md](/home/user/equity/docs/coverage_by_county.md): each state's "(state)" rows are parcels, transfers (`il.ptax.transfers`, `in.dlgf.sales_disclosures`, `wi.revenue.retr`), registries and licence lists. None is a court or recorder index.

### Inferences
- MN and WI would be the lake's first statewide court-judgment feeds in this region.

### Gaps
- Other sessions' unmerged branches were not checked for statewide court builds in progress.
