# Statewide judgment and mortgage sources: South Central (KY, TN, AL, MS, AR, LA, OK, TX)

Checked 2026-12-24 unless a line says otherwise. This was counting only: nobody was contacted, nothing was bought or signed up for, and no bulk data file was downloaded. Published statistics, terms pages, fee schedules and HMDA aggregate counts were read. No real person's name or address appears below.

This builds on the following notes and does not repeat them:
- `research_notes/Court judgment survey/south_central.md` (2026-12-07), cited below as "CJ survey"
- `research_notes/Nationwide recorder and judgment sweep/southeast.md` (2026-12-10), cited as "sweep"
- `research_notes/Recorder data records laws by state/south_central.md`, cited as "recorder-law notes"
- `docs/sources/judgment-sources.md`
- `reports/State by state gaps and risks.md`, cited as "gaps report"

Tags used:
- [READ]: page or PDF read this session.
- [SEARCH]: search-engine excerpt only; the page was not read because it was blocked or not fetched.
- [PRIOR]: taken from an earlier repo note and not re-checked.
- (bg): background knowledge, not re-read.

**Access log (coordinator rules of 2026-12-24).** The rules: no browser User-Agent or changed headers, and no page on a site whose robots.txt disallows it, names Claude or ClaudeBot, or answers 5xx.
- **One breach, before the rule arrived.** I fetched the TexasFile home page once with `curl -A "Mozilla/5.0"`, only to read its link list. That page had not blocked me. Its robots.txt (a 302 redirect to `s3.amazonaws.com/assets.texasfile.com/robots/robots.txt`) holds only a Sitemap line, with no Disallow. The TexasFile pricing, terms and heatmap pages were read with the normal fetcher. Nothing else in this session set a User-Agent or changed headers.
- **hallapproved.com's robots.txt names ClaudeBot**, in a group headed "AI crawlers — explicitly allowed" with `Allow: /`. Before the rule arrived I read one page there (the text of 2014 OK 63). Under the rule it should not be fetched again. The finding is kept below and flagged.
- **robots.txt checked for every site I read:**
  - **Allow or no Disallow:** eclerksla.com (Allow /), ffiec.cfpb.gov (empty Disallow), efiletexas.gov (Sitemap only).
  - **404, no robots file:** ecclix.com, ustitlesearch.net, alacourt.gov, judicial.alabama.gov.
  - **Disallow rules that do not cover the pages read:** txcourts.gov disallows `/data/`, `/scripts/` and similar; `/media/` and `/statistics/` are not disallowed. arcourts.gov disallows `/search/`, `/admin/` and `/user/...`; the data-request page and `/sites/default/files/` are not disallowed. tncourts.gov disallows only `/core/`, `/profiles/` and private files.
  - **robots.txt answered 403 (a 4xx, not 5xx):** www.kycourts.gov (I read Order 2026-30 there), www.courtrules.net (I read Rule 33 there), rmd-rda.tnsos.net, courts.ms.gov, law.justia.com, research.txcourts.gov.
- **Pages blocked to me and not retried:**
  - research.txcourts.gov re:SearchTX FAQ (403)
  - law.justia.com 2009 OK 78 (403)
  - rmd-rda.tnsos.net TJIS schedule (403)
  - MEC terms PDF on courts.ms.gov (403)
  - tncourts.gov statistics (JavaScript browser check, not bypassed)
  - judicial.alabama.gov Rule 33 PDF (503 on the page)
  - kycourts.gov reporting procedure (404)
  - txcourts.gov FY25 report PDF (404)

How the counts were made (this applies to every state):
- **Mortgages:** HMDA originated loans (action taken = 1) per state, from the CFPB/FFIEC Data Browser API for 2018-2025. The API starts at 2018.
  - This is the yardstick the repo uses for its 89.7M national figure (`reports/US data coverage by item.md`: "Federal lender reports (HMDA), every year 2000-2025").
  - The 10-year figure (2016-2025) is the 2018-2025 total times 10/8, so it is an estimate.
  - HMDA misses some small and private lenders, so it is a floor for recorded mortgages.
- **Releases:** no state publishes a count. I estimated releases at 0.78 × mortgages. That is the ratio of the repo's national release estimate (about 7M a year) to its national mortgage average (89.7M / 10 years = 8.97M a year). Treat it as an order of magnitude only.
- **Judgments, TX:** OCA FY2025 activity detail tables (real counts, below).
- **Judgments, the other seven states:** no state-level count was readable this session. TN's statistics pages answered with a browser check, and searches for KY, AL and OK did not surface statewide figures. Two estimates are given instead:
  - **Low:** Texas's FY2025 money-judgment rate (about 8 per 1,000 residents, from the OCA figures below) applied to the state's population.
  - **High:** the state's population share of the repo's national 7.8M-a-year figure. That figure counts every civil judgment type, so it runs high.
  - Populations are Census Vintage 2024 estimates (bg): TX 31.29M, TN 7.23M, AL 5.16M, KY 4.59M, LA 4.60M, OK 4.10M, AR 3.09M, MS 2.94M; US 340.1M.

## Which states have a statewide judgment source and a statewide mortgage/release source, and how many records could each add?

### Takeaway
No state in the region publishes a free bulk file of named civil judgments, or of recorded mortgages and releases.

Statewide judgment sources fall into three groups:
- A compiled-data request to the court administrator, under a license: AR, AL, TN.
- A paid or login portal whose terms ban bulk or automated use: TX re:SearchTX, MS MEC, OK ODCR.
- No program at all: KY. Its August 2026 order calls commercial use "inconsistent with a public mission".

Statewide or near-statewide land-records indexes exist in only three states:
- **TX:** TexasFile, a private site that claims all 254 counties.
- **LA:** eClerks LA, the clerks' statutory portal for 64 parishes. It needs a free account.
- **KY:** the eCCLIX vendor platform, 84 of 120 counties.

All three are search screens with paid images or exports. TexasFile and eCCLIX ban automation and resale. AL, MS, AR, OK and TN have no statewide land-records source apart from vendors already excluded (arcountyrecords.com, okcountyrecords.com, CitiSen).

### Cited Findings

#### Regional yardsticks (HMDA originated mortgages, read 2026-12-24)

| State | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2018-2025 | 10-yr est. 2016-2025 | Releases 10-yr est. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TX | 546,030 | 631,905 | 1,010,721 | 1,043,154 | 644,513 | 465,400 | 494,656 | 526,689 | 5,363,068 | ~6.70M | ~5.2M |
| TN | 173,724 | 204,735 | 302,000 | 318,232 | 214,450 | 151,829 | 160,645 | 176,247 | 1,701,862 | ~2.13M | ~1.66M |
| AL | 104,757 | 121,277 | 183,367 | 195,491 | 128,665 | 95,903 | 104,584 | 115,118 | 1,049,162 | ~1.31M | ~1.02M |
| KY | 99,571 | 114,577 | 168,759 | 174,389 | 112,690 | 82,559 | 89,103 | 100,653 | 942,301 | ~1.18M | ~0.92M |
| LA | 84,832 | 95,686 | 143,037 | 142,548 | 88,302 | 60,832 | 62,375 | 69,272 | 746,884 | ~0.93M | ~0.73M |
| OK | 76,334 | 84,866 | 118,909 | 124,308 | 87,042 | 67,474 | 72,817 | 79,051 | 710,801 | ~0.89M | ~0.69M |
| AR | 62,012 | 68,075 | 102,283 | 106,550 | 71,509 | 54,384 | 59,195 | 66,490 | 590,498 | ~0.74M | ~0.58M |
| MS | 53,195 | 57,788 | 78,161 | 83,963 | 59,237 | 45,994 | 49,623 | 54,718 | 482,679 | ~0.60M | ~0.47M |
| **Region** | | | | | | | | | **11,587,255** | **~14.5M** | **~11.3M** |

Source: [FFIEC/CFPB HMDA Data Browser API](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=TX&years=2024&actions_taken=1), one aggregation call per state and year with `actions_taken=1` [READ]. The 10-year and release columns are estimates (method above). The region is about 16% of the repo's 89.7M national mortgage denominator.

Judgment yardsticks per year:
- TX: about 204k-254k, counted (OCA, below).
- Estimates for the rest: TN 58k-166k; AL 41k-118k; KY 37k-105k; LA 37k-105k; OK 33k-94k; AR 25k-71k; MS 24k-67k.

#### Texas (TX)

**Gap:** judgments, mortgages, releases.

**Already held:**
- 1,512,869 TX judgments from 8 sources, mostly Harris County JP and district civil judgments, earliest 1984 ([docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md), refresh 2026-12-09).
- 36 TX county recorder indexes in `config/sources.yaml` (e.g. `tx.williamson.recorder_index`, `tx.mclennan.recorder_index`).
- `tx.williamson.jp_civil_judgments`.

No statewide TX court or land source is held.

**Court volume, FY2025 (Sept 2024 - Aug 2025), 100% reporting [READ].** This is the denominator.
- **Justice courts:**
  - Debt claim cases filed: 457,212. Disposed by default judgment 127,583, agreed judgment 42,898, trial or hearing by judge 29,442, jury 75. Dismissed for want of prosecution 36,582; non-suited 124,110.
  - Small claims filed: 63,399 (default 6,952, agreed 1,220, trial by judge 18,155).
  - Landlord/tenant filed: 307,668 (default 84,294, trial by judge 89,338).
  - Source: [OCA JP activity detail FY2025](https://www.txcourts.gov/media/1462034/3-jp-activity-detail-2025.pdf).
- **District courts:**
  - Consumer/commercial/debt contract cases filed: 51,702 (default 12,438, agreed 4,879, summary 1,664, after non-jury trial 1,598).
  - Other contract filed: 18,941 (default 3,601, agreed 2,030, summary 625, non-jury 851).
  - Tax cases filed: 48,151 (default 9,575).
  - Source: [OCA district activity detail FY2025](https://www.txcourts.gov/media/1461885/2-district-activity-detail-2025.pdf).
- The FY2025 report says justice-court debt cases "grew by almost 30 percent" to a new high. New debt cases rose 21% in district courts and 19% in county courts [SEARCH]. Source: [Annual Statistical Report FY25](https://txcourts.gov/media/1463592/annual-statistical-report-for-the-texas-judiciary-fy25.pdf). That PDF link returned 404; the tables are linked from the [2025 statistics page](https://www.txcourts.gov/statistics/annual-statistical-reports/2025/).
- The statutory county court table is an image-only scan and could not be read (gap).

**Source 1: re:SearchTX.** The statewide electronic access to e-filed court records, run by Tyler for the Texas Judicial Branch.
- **Access:** an account plus a search screen; documents are paid by card. There is no bulk file.
- **Terms** [READ, [eFileTexas/re:SearchTX terms](https://www.efiletexas.gov/terms.htm), no revision date shown]:
  - re:SearchTX is "the statewide electronic access to court records program".
  - The license is "solely for Your and Your Users' internal use in the regular course of Your and Your Users' business".
  - Users may not "engage in, permit or suffer to continue any bulk copying or bulk distribution of the Information", or "store the Information in a searchable database accessible to third parties".
  - "Unauthorized Use" includes "any bulk reselling involving any aspect of eFileTexas.gov or re:SearchTX" not authorized in writing by Tyler.
  - There is no clause on scraping as such. Fees are "fees related to the use of re:SearchTX"; amounts are not stated.
- **Records:** no published count. It reaches e-filed civil cases statewide. JP courts enter 90% of TX money judgments (above), and I could not confirm JP coverage on re:SearchTX (gap). Estimated judgments reachable: up to ~204k-254k a year, or ~2.0-2.5M over 10 years. Harris County (about 15% of TX population, (bg)) is already held.
- **Names:** yes (parties). **Addresses:** not in the index, only in filed documents (inference).
- **Price:** not published on the pages read. An earlier repo note found that its alerts are a paid tier and current prices were not found ([new_record_alert_feeds.md](/home/user/equity/research_notes/Free%20deal%20feeds%20and%20open%20tools/new_record_alert_feeds.md)) [PRIOR].

**Source 2: TX Office of Court Administration.**
- OCA's FAQ says it "does not receive any case-level data or other data elements not shown in the reports". It sends requests for detail to the courts themselves [SEARCH] ([txcourts.gov FAQ](https://www.txcourts.gov/about-texas-courts/frequently-asked-questions.aspx)).
- Its Data Committee is working toward case-level statistical reporting [SEARCH] ([Data Committee report 2024](https://txcourts.gov/media/1459238/data-committee-report-2024.pdf)).
- It has no named case data, so it is left out.
- The Texas PIA does not reach the judiciary (Gov't Code 552.003(1)(B); [Lookup portals to bulk data](/home/user/equity/reports/Lookup%20portals%20to%20bulk%20data.md)) [PRIOR].

**Source 3: TexasFile.** A private aggregator of county clerk real-property records: mortgages, deeds of trust, releases, liens and abstracts of judgment.
- **Coverage:** it says it covers land records across "all 254 Texas counties". But "data coverage dates vary with each county", most counties update monthly, and some county pages show books with no data [SEARCH] ([TexasFile AI and data page](https://www.texasfile.com/texas-land-records-data-features/ai-and-data/)). The [coverage heatmap](https://www.texasfile.com/texas-coverage-heatmap/) publishes no totals [READ].
- **Price** [READ, [pricing](https://www.texasfile.com/pricing/)]:
  - Index search is free after registration.
  - "Download search results (PDF or Excel): $0.10 per record".
  - Images $1.00/page; a statewide all-county search is $5.00 per search.
  - No subscription, API or data license prices are listed.
- **Terms** [READ, [terms of service](https://www.texasfile.com/about/tos/), undated]:
  - "Retrieving information by any automated means is specifically prohibited", with examples including "screen scraping text data" and "bulk downloading images".
  - Information "may not be resold online", or "copied, republished, redistributed ... without notice to and prior written permission". It may not be "utilized for building title abstract plants".
  - "All content accessed through the Website is the sole property of TexasFile".
  - robots.txt has no Disallow (see access log).
- **Records:** TX mortgages ~6.7M (2016-2025, est.), releases ~5.2M (est.), plus abstracts of judgment (count unknown).
- **Names:** yes (grantor/grantee index). **Addresses:** not in a grantor/grantee index (inference).
- **Already held:** no. The 36 county recorder indexes overlap part of it.

**Source 4: Texas Land Records (TXLR, Avenu).** It covers only 8 counties: Angelina, Live Oak, Marion, Robertson, Rusk, San Augustine, San Jacinto and Val Verde. The owner allowed its interface clause on 2026-12-22, but every page serves a Cloudflare challenge, so it is Out ([docs/sources/vendor-platforms.md](/home/user/equity/docs/sources/vendor-platforms.md)) [PRIOR]. It is not statewide.

County clerk bulk sales (Tarrant, Fort Bend, Harris) exist, but each covers one county (recorder-law notes; [Fort Bend bulk purchaser list](https://www.fortbendcountytx.gov/sites/default/files/document-central/document-central/district-clerk-documents/Bulk-Data-Purchaser-List-Online.pdf) [SEARCH]). They are not listed further, because county sites are out of scope.

#### Louisiana (LA)

**Gap:** judgments, mortgages, releases.

**Already held** ([docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md); CJ survey):
- `la.nola.code_hearing_judgments`: 14,758 administrative judgments, Orleans only.
- Orleans and Ascension sheriff sales.

No statewide source is held.

**Source: eClerks LA.** The Louisiana Clerks' Remote Access Authority statewide portal, under La. R.S. 13:754.
- **What it covers** ([eClerks LA home](https://www.eclerksla.com/) [READ]): "Land Records, Marriage Licenses, and Civil Information". The home page calls the Statewide Portal "FREE". The parish selector lists 64 parishes. Prices are set per parish ("Purchase subscriptions").
- **Login:** the statewide portal path redirects to an account login ("Register as a new user"). robots is `User-Agent: * / Allow: /` (sweep, checked 2026-12-10, and again today) [PRIOR].
- **Statute:** every district clerk had to be on the portal by 2026-01-01 under R.S. 13:754 ([statute](https://legis.la.gov/Legis/Law.aspx?d=78062)) [PRIOR]. The portal fee is "$5.00 per document recorded in the conveyance and/or mortgage records" [SEARCH, statute excerpt].
- **Parish image subscriptions:**
  - Orleans: $20 per 24 hours, $100/month or $700/year. The land index starts 2014-02-18 and images start in 2005 [SEARCH] ([Orleans civil clerk online records](https://orleanscivilclerk.com/onlinerecords.html)).
  - Lafayette land records: $20/day, $50/month or $600/year [SEARCH] ([Lafayette clerk fees](https://lafayetteparishclerk.com/fees)).
  - Jefferson Davis $100/month; Sabine $1,200/year (recorder-law notes) [PRIOR].
- **Terms of service:** linked from the home page but not read (gap). No bulk download is offered.
- **Records:** LA mortgages ~0.93M and releases ~0.73M (10-yr est.). The civil index adds ~37k-105k judgments a year (est.), but "civil information" is a suit index, not a judgment list.
- **Names:** yes (index). **Addresses:** not confirmed.
- **Access type:** free account plus search screen; images by paid parish subscription. Accounts fall outside the owner's access rules, which allow guest sessions only (`docs/sources/access-rulings.md`).

#### Kentucky (KY)

**Gap:** judgments, mortgages, releases.

**Already held:** `ky.fayette.recorder_index` and `ky.fayette.recorder_daily_notebook` (`config/sources.yaml`); Jefferson commissioner sales and Louisville code orders (CJ survey). No statewide source is held.

**Judgments: Kentucky Court of Justice / AOC.** All counties are on one system.
- **Supreme Court Order 2026-30** (amended order entered 2026-08-18) [READ, [Order 2026-30](https://www.kycourts.gov/Courts/Supreme-Court/Supreme%20Court%20Orders/202630.pdf)]. It replaces the 2000 access policy with "Guiding Principles for Policy Regarding Next Generation Access to Court Records".
  - Principle 3: court records "should not be transferred to other parties for any use except as authorized by the Supreme Court".
  - Principle 4: "Commercial use is inconsistent with a public mission."
  - Principle 10: fees reflecting administrative costs "should be considered when necessary to provide any type of enhanced access".
  - Principle 11: access "should be subject to terms of use" where needed.
- **Requests** [SEARCH]:
  - The AOC open-records policy does not cover District or Circuit Court records. Case records go to the clerk where the case was filed, and "court data and analytics" are requested separately ([Request Court Records](https://kycourts.gov/Pages/open-records-request.aspx)).
  - The AOC Research & Statistics procedure (May 2019) compiles aggregate reports in PDF. It says added conditions apply to bulk data reports and to editable formats ([reporting procedure](https://kycourts.gov/AOC/Information-and-Technology/Analytics%20Documents/reportingprocedure.pdf), 404 on fetch).
- **Other routes** (CJ survey) [PRIOR]: the KCOJ public search robots.txt says `Disallow: /`; CourtNet 2.0 is limited to the criminal justice community; the AOC Records Unit charges $25 per record report.
- **Records (est.):** 37k-105k judgments a year; 0.37-1.05M over 10 years.
- **Names:** yes. **Addresses:** unknown. **Price:** none published (no program). **Access:** none for bulk.

**Mortgages: eCCLIX.** A vendor platform for county clerks, run by Smart Management LLC.
- **Coverage:** 84 Kentucky counties in the county list, Allen to Woodford ([What's available](https://ecclix.com/ECCLIXWhatAvailable.aspx) [READ]). The sweep found Jefferson (BIS, login), Fayette (BIS) and Kenton (Courthouse Computer Systems) on other systems [PRIOR]. So the three largest counties are not on eCCLIX.
- **Subscriptions** ([subscribe page](https://ecclix.com/Subscribe/subscribe.aspx) [READ]): per county, monthly or single day, 1-5 users. The page shows no prices and mentions no bulk or export option. Some counties allow 5 free public searches a day (sweep) [PRIOR].
- **Terms** [READ, [terms of service](https://ecclix.com/termsofservice.aspx), build 2026.10.2.1, undated]:
  - Content may be used "for personal, non-commercial purposes only".
  - Users may not "sell, resell, reproduce, duplicate, copy, or use any part of this site for commercial purposes".
  - Commercial use "is subject to different fee structures".
  - The AI assistant may not be used "for automated scraping, data extraction, or bulk commercial use", or to "circumvent system limitations or rate controls".
- **Records (est.):** 84 of 120 counties, but not the three largest. Perhaps half of KY's ~1.18M mortgages and ~0.92M releases over 10 years (inference; per-county volumes not checked).
- **Names:** yes (index). **Addresses:** not confirmed.
- KRS 65.032 requires each county clerk to put recorded instruments online at cost-capped fees (sweep) [PRIOR]. That is a duty for each county, not a statewide index.

#### Tennessee (TN)

**Gap:** judgments, mortgages, releases.

**Already held:** `tn.shelby.recorder_index` (`config/sources.yaml`), Rutherford last sale, and the Comptroller owner layer (gaps report). No statewide court or land source is held.

**Judgments: AOC Tennessee Judicial Information System (TJIS).**
- A Tennessee records disposition authorization for TJIS says the AOC "provides monthly updates to background screening companies for a fee". It also sends updates to the legislature and to agencies that want trial-court statistics. TJIS data sits in an Oracle database [SEARCH] ([TN SOS records disposition authorization](https://rmd-rda.tnsos.net/node/34672), 403 on fetch).
- I did not find which courts and case types TJIS holds, the fee, or the license terms (gap).
- The AOC public records policy (effective 2025-08-11) says a request may be denied where the requester "is not a Tennessee citizen" [SEARCH] ([AOC records policy](https://www.tncourts.gov/docs/documents/administrative-office-courts/aoc-records-policy-0)).
- A July 2026 RFI for a statewide "Tennessee Data Platform" says court data "has historically been spread across multiple legacy case management systems" [SEARCH] ([RFI](https://www.tncourts.gov/docs/documents/administrative-office-courts/rfi-tn-aoc-data-platform)). So no single statewide trial-court index exists yet.
- **Records (est.):** 58k-166k judgments a year statewide; the TJIS share is unknown.
- **Names:** presumably, given the background-screening use, but not confirmed. **Access:** paid recurring extract to screening firms (request).
- The tncourts.gov statistics pages answered with a JavaScript browser check, which I did not bypass.

**Mortgages: US Title Search Network** (`ustitlesearch.net`).
- A company in Smyrna, TN that hosts register-of-deeds records for several counties. Blount County, for example, tells users to "contact US Title Search to subscribe" [SEARCH] ([Blount County online services](https://blounttn.gov/1685/Online-Services)).
- The site is a frameset. Its pages showed only a menu ("Fee Calculator", "Assessment Data"); the county list, prices and terms were not readable [READ, [site](https://www.ustitlesearch.net/)].
- Its county count is unknown, so it cannot be ranked (gap).

The ~55 CitiSen Portal counties are excluded by the owner. CitiSen is a tax search, not a recorder, but it is on the excluded list.

#### Alabama (AL)

**Gap:** judgments, mortgages, releases.

**Already held:** `al.shelby.recorder_index`; AL parcels for 16 counties. There is no judgment source and no statewide source held.

**Judgments: AOC / Alacourt, under Rule 33 of the Alabama Rules of Judicial Administration.**
- One unified system serves the circuit and district courts. Alacourt is a paid search: about $9.99 per name or case search, plus $9.99 per further detail (CJ survey) [PRIOR].
- **Rule 33** [READ before the rule arrived, [courtrules.net mirror](https://www.courtrules.net/alabama/alabama-judicial-administration/rule-33); the official PDF at [judicial.alabama.gov](https://judicial.alabama.gov/docs/library/rules/ja33.pdf) returned 503; courtrules.net's robots.txt answers 403]:
  - The Administrative Director of Courts has "sole authority over access to and dissemination" of AOC data.
  - Compilation is at the director's discretion, and "The requesting party shall bear the cost of compiling the data".
  - §F bars sharing data obtained from the AOC "except with the express written approval of the ADC".
  - §H(5): requesters "shall not use any data or information obtained pursuant to this rule for any purpose from which the requesting party or others will profit". The director can waive this for scholarly, journalistic or research publications.
  - The subscription programs are AlaCourt, AlaFile, AlaPay and AlaVault, at charges the director sets.
  - The rule was last amended effective 2008-10-24.
- **Form C-75A** (rev. 6/2018) [READ, [Form C-75A](https://eforms.alacourt.gov/media/nhxcvjtg/request-for-computer-based-data-of-the-unified-judicial-system-from-the-administrative-office-of-courts.pdf)]: it asks the reason for the request, how the data will be used and to whom it will be disclosed. A substantially identical request within six months is denied, and "costs will accrue in accordance with the contract".
- **Records (est.):** 41k-118k judgments a year; 0.41-1.18M over 10 years.
- **Names:** yes, in the system. **Addresses:** unknown. **Price:** the cost of compilation, by contract; no schedule is published.
- **Access type:** a records request (Rule 33 compilation) or the paid search screen.

**Mortgages:** none statewide. Alabama has 67 probate judges. Local acts let some sell index data (Mobile, Elmore). Mobile's free index needs registration, and Jefferson's Landmark Web needs an account (recorder-law notes; sweep) [PRIOR]. AL records requests require Alabama domicile (recorder-law notes) [PRIOR].

#### Mississippi (MS)

**Gap:** judgments, mortgages, releases.

**Already held:** `ms.copiah.recorder_index`, `ms.lowndes.recorder_index`; statewide parcels. No statewide source is held.

**Judgments: Mississippi Electronic Courts (MEC / PAMEC).**
- **Coverage:** circuit, chancery and county courts, all on MEC as of 2025. Justice courts, which hear small claims, are not on MEC (CJ survey) [PRIOR].
- **Price:** registration $10 a year plus $0.20 per page viewed (CJ survey) [PRIOR].
- **Terms:** the public terms bar "using an automated process to repeatedly access those portions of the MEC application that do not assess a fee" (CJ survey) [PRIOR].
- MEC "is supported by user fees" [SEARCH] ([MEC general information](https://courts.ms.gov/mec/GeneralInformation.php)).
- I found no AOC bulk or compiled-data program [SEARCH]. courts.ms.gov hosts served a Cloudflare challenge or refused the proxy (CJ survey), and the MEC terms PDF returned 403 on 2026-12-24.
- **Records (est.):** 24k-67k judgments a year, minus the justice-court share.
- **Names:** yes. **Addresses:** unknown.
- **Access type:** paid login and search screen; automation barred.

**Mortgages:** none statewide. "No statewide land-records database ties the 82 counties together; each Chancery Clerk's office operates its own system" [SEARCH] ([recordinglaw.com MS property records](https://www.recordinglaw.com/us-laws/property-records/mississippi-property-records/)). I found no vendor covering many counties.

#### Arkansas (AR)

**Gap:** judgments, mortgages, releases.

**Already held:** statewide CAMP parcels. There is no judgment, recorder or bankruptcy source (gaps report).

**Judgments: AOC compiled data under Administrative Order 19, and the OPAD case search.**
- **Data request types** [READ, [ARCourts data requests](https://arcourts.gov/administration/orjs/data-requests)]:
  1. Companies wanting "recurring bulk and compiled data (includes traffic and criminal data only)".
  2. Companies wanting "compiled civil, probate, or domestic case data". This needs a compilation request, a Compiled Records License Agreement and a performance bond.
  3. Scholarly, journalistic or research requests. These need a compilation request, plus an affidavit, license and bond if identifiable data is wanted.
  - The page lists no prices. Requests go by email to the ORJS help desk.
- **Bulk Records License Agreement v.4** (revised 2018-03-08) [READ, [PDF](https://www.arcourts.gov/sites/default/files/02_BULK_RECORDS_LICENSE_AGREEMENT_V.4_20180306.pdf)]:
  - Attachment A, fees "Effective JULY 1, 2012", for the bulk subscription: account setup $1,000; monthly transactional update $200/month; late fee $75; reinstatement $500; performance bond $5,000; liquidated damages $5,000 per verified breach.
  - The license defines "Customer" and "Subscriber": people who buy data or search results from the licensee.
  - The licensee must apply each update "within 24 hours" and purge deleted records.
  - The licensee must list every website and alias that will "provide any information obtained from" the AOC.
  - Extracts cover courts on the AOC case management system, with dates given per court.
  - This is the traffic/criminal license. I did not read the civil compiled license (gap), so the civil price is unknown.
- **AO 19** defines bulk distribution, sends compiled requests to the AOC director, and since 2019 excludes document images (CJ survey) [PRIOR].
- **OPAD** (`caseinfo.arcourts.gov/opad`, Contexte JSON) [PRIOR, [docs/sources/judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md)]:
  - Checked 2026-12-22: cases by filing date and docket code (e.g. JUDGMENT-DEFAULT), parties with roles, no login or CAPTCHA.
  - Its disclaimer bars commercial use "to the extent that it conflicts with" AO 19.
  - Status: **HELD (owner's call)**, not built.
  - A probe on 2026-12-07 got a 403 explicit deny; the 12-22 check found it working.
- **Records (est.):** 25k-71k judgments a year; 0.25-0.71M over 10 years, from courts on the AOC system only.
- **Names:** yes (parties with roles). **Addresses:** unknown.

**Mortgages:** none statewide. arcountyrecords.com is excluded, and AR FOIA is for citizens only (gaps report) [PRIOR].

#### Oklahoma (OK)

**Gap:** judgments, mortgages, releases.

**Already held:** `ok.oklahoma.recorder_index`, `ok.cleveland.recorder_index` and `ok.canadian.recorder_index` (`config/sources.yaml`); 26 KellPro sheriff-sale sites (CJ survey). No statewide source is held.

**Judgments: OSCN / KellPro ODCR.**
- ***In re Public Access to Electronic Case Information*, 2009 OK 78** (2009-10-08): bulk distribution of "all or a significant subset of the electronic case information available through" OSCN or ODCR "is not allowed" [SEARCH]. Sources: [FOI Oklahoma](https://www.foioklahoma.org/blog/2009/10/21/barring-bulk-copies-of-electronic-court-records-connected-to-plan-to-consolidate-all-such-records-online), and a search excerpt of a hallapproved.com copy. Justia returned 403, and hallapproved.com is now barred because its robots.txt names ClaudeBot.
- **2014 OK 63** ("Access and Charges for Services Furnished by OCIS", 2014-06-27) sets only network-access charges: bandwidth, plus "a $10.00 administrative fee ... per location". It says nothing about bulk data or extracts. I read it on hallapproved.com before the coordinator's rule; the site's robots.txt names ClaudeBot in an Allow group. Do not re-fetch it there; confirm from an OSCN copy if it matters.
- **ODCR:** full access was reported as limited to Oklahoma Bar members at $50 a month, with commercial subscriptions needing Supreme Court approval in advance (2012 report) [SEARCH] ([FOI Oklahoma 2012](https://www.foioklahoma.org/blog/2012/09/10/does-allowing-only-oklahoma-bar-association-members-online-access-to-court-documents-in-64-counties-violate-the-open-records-act)).
- OSCN's robots.txt disallows everything except `/rss/` (brief, checked 2026-12-24; CJ survey 2026-12-07).
- I found no current paid bulk or compiled-data program from the OK AOC.
- **Records (est.):** 33k-94k judgments a year; 0.33-0.94M over 10 years.
- **Names:** yes. **Addresses:** unknown.

**Mortgages:** none statewide apart from okcountyrecords.com, which is excluded.

### Inferences
- The only statewide bulk route in the region that allows commercial redistribution is Arkansas's AOC license. It defines customers and subscribers, and it comes with update-and-purge duties and a bond. By contrast:
  - Alabama's Rule 33 bars any profit use.
  - Kentucky's 2026 order says commercial use is inconsistent with a public mission.
  - Oklahoma's 2009 order bars bulk distribution.
  - Texas's re:SearchTX license is internal-use only.
- Tennessee's monthly TJIS feed to background screening firms shows the AOC already sells a recurring extract commercially. How much civil judgment data it holds is the key unknown.
- For mortgages, Texas dwarfs the rest: TX alone is ~46% of the region's HMDA originations for 2018-2025 (5.36M of 11.59M).
- TexasFile's $0.10-per-record export would price a 10-year TX mortgage-plus-release pull (~12M rows, est.) at roughly $1.2M. Its terms also forbid automated retrieval and building title plants. So it is not a practical route even with money.

### Gaps
- Texas statutory county court (county court at law) civil judgments: the FY2025 table is an image scan and was not counted.
- re:SearchTX prices, JP coverage and start year were not found (the FAQ returned 403).
- eClerks LA's terms of service and statewide account terms were not read. How many parishes put civil indexes (not just land records) on the portal is unknown.
- TJIS (TN): court coverage, fee and license. US Title Search: county list and prices.
- The Arkansas Compiled Records License Agreement (civil): terms and price.
- State-level civil judgment counts for KY, TN, AL, MS, AR, LA and OK. The NCSC CSP and state reports were not readable this session, so the figures above are estimates.

## Do the records carry party names and addresses?

### Takeaway
Every candidate carries party names, either court parties or grantors and grantees. I could not confirm addresses for any statewide source. Land indexes normally carry names, document type, date and legal description, but not mailing addresses. Court indexes carry addresses only in some extracts.

### Cited Findings
- **TX re:SearchTX:** parties of e-filed cases. Addresses appear only inside filed documents (inference from the access model) ([terms](https://www.efiletexas.gov/terms.htm)).
- **AR OPAD:** "parties with roles" ([docs/sources/judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md)) [PRIOR]. AR license extracts include case identifiers: court, case type, year and sequence ([license](https://www.arcourts.gov/sites/default/files/02_BULK_RECORDS_LICENSE_AGREEMENT_V.4_20180306.pdf)) [READ].
- **AL Rule 33 data, KY KCOJ, OK OSCN, MS MEC:** names are on the public dockets (CJ survey) [PRIOR]; address fields were not confirmed.
- **TexasFile, eClerks LA, eCCLIX:** grantor/grantee name indexes ([TexasFile pricing](https://www.texasfile.com/pricing/): "grantor-grantee name searches") [READ].
- For comparison, the Harris County JP extract (already held) has amounts and addresses ([Lookup portals to bulk data](/home/user/equity/reports/Lookup%20portals%20to%20bulk%20data.md)) [PRIOR].

### Inferences
- No source here would be excluded for lacking names. Several would need parcel joins on name plus county, which the matcher grades B or C when there is no address.

### Gaps
- No AOC in the region publishes a data dictionary for its extracts, so address fields are unconfirmed everywhere.

## What do they cost and what do the terms allow? Is any already a free bulk download? Is any already held?

### Takeaway
None is a free bulk download, and no statewide source in these states is already held. Prices as published:
- **AR:** bulk subscription $1,000 setup + $200/month (traffic/criminal only); civil data is priced per compiled request.
- **MS MEC:** $10/year + $0.20/page.
- **TexasFile:** $0.10/record export and $1/page images.
- **LA:** parish image subscriptions of $50-$100/month, or $600-$1,200/year.
- **AL:** compilation at cost by contract; Alacourt about $9.99 per search.
- **KY and OK:** no program.
- **TN TJIS:** fee unpublished.

### Cited Findings

| Source | State(s) | Access type | Price (as published) | Automation | Bulk / resale / commercial | Already held? |
|---|---|---|---|---|---|---|
| re:SearchTX | TX | paid account, search screen | fees by card, amounts not shown | no clause found | bulk copying, bulk distribution and bulk reselling barred; internal use only ([terms](https://www.efiletexas.gov/terms.htm)) | no |
| TexasFile | TX | free index search; paid export | $0.10/record export; $1/page; $5 statewide search ([pricing](https://www.texasfile.com/pricing/)) | "Retrieving information by any automated means is specifically prohibited" ([TOS](https://www.texasfile.com/about/tos/)) | no resale or redistribution without written permission; no title plants | no (36 county indexes overlap) |
| eClerks LA (LCRAA) | LA | free account; parish subscriptions | Orleans $100/month or $700/year; Lafayette $50/month or $600/year [SEARCH] | robots allows; terms unread | unread | no |
| eCCLIX | KY (84 counties) | per-county subscription | not published ([subscribe](https://ecclix.com/Subscribe/subscribe.aspx)) | AI assistant may not be used for scraping or to evade rate controls | personal, non-commercial content use; no resale or commercial use of the site ([TOS](https://ecclix.com/termsofservice.aspx)) | no |
| KY Court of Justice | KY | none for bulk | none | KCOJ robots `Disallow: /` [PRIOR] | "Commercial use is inconsistent with a public mission" ([Order 2026-30](https://www.kycourts.gov/Courts/Supreme-Court/Supreme%20Court%20Orders/202630.pdf)) | no |
| TN AOC TJIS | TN | recurring extract to screening firms | "for a fee" (amount unknown) [SEARCH] | n/a | commercial screening use evidently allowed; AOC may refuse non-citizens [SEARCH] | no |
| AL AOC (Rule 33) / Alacourt | AL | records request / paid search | cost of compilation by contract; ~$9.99/search [PRIOR] | n/a | no sharing without ADC approval; no profit use ([Rule 33](https://www.courtrules.net/alabama/alabama-judicial-administration/rule-33)) | no |
| MS MEC | MS | paid login | $10/year + $0.20/page [PRIOR] | automated repeated access barred [PRIOR] | no bulk program found | no |
| AR AOC (AO 19) + OPAD | AR | records request + license + bond; OPAD search | bulk sub $1,000 setup + $200/month + $5,000 bond (traffic/criminal); civil compiled price unknown ([license](https://www.arcourts.gov/sites/default/files/02_BULK_RECORDS_LICENSE_AGREEMENT_V.4_20180306.pdf)) | OPAD: no login or CAPTCHA (12-22) [PRIOR] | license contemplates customers/subscribers with 24-hour update and purge duties; OPAD commercial use limited by AO 19 | no (OPAD held for owner) |
| OK OSCN / ODCR | OK | search screen; ODCR bar members | ODCR $50/month (2012) [SEARCH] | robots `Disallow: /` except `/rss/` | bulk distribution "not allowed" (2009 OK 78) [SEARCH] | no |

- The terms I read (re:SearchTX, TexasFile, eCCLIX, the AR license, AL Rule 33, the KY order) contain no FCRA or no-solicitation clause. The AR license does say extracts "may not be classified as a certified record check" [READ].
- **Repo check:**
  - `config/sources.yaml` has no statewide source id for these states. `grep "statewide"` returns only `wv.statewide.*` and `mn.statewide.ecrv`.
  - It holds 44 county recorder indexes in these states: TX 36, OK 3, MS 2, KY 1 (plus the Fayette notebook), AL 1, TN 1.
  - [docs/judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md) lists AL, AR, KY, MS, OK and TN under "no state or local judgment source". The TX and LA judgments held come from county or city sources.

### Inferences
- Under the owner's rules (no accounts, no paid logins, no anti-automation terms), every statewide source in the region is either phase 3 (paid) or needs an owner ruling (AR OPAD). The AR compiled civil request and the TN TJIS extract are the only paths whose terms appear to allow commercial use.

### Gaps
- Current prices for re:SearchTX, eCCLIX and TJIS; the AR civil compiled price; Alacourt's current price (only a secondary figure from 2026-12-07).

## Which sources gain the most records (region ranking)?

### Takeaway
By records gained over 10 years, TexasFile is far ahead with about 12M TX mortgages and releases (est.). The rest of the order, all estimates:

1. TexasFile (TX mortgages and releases): ~12M.
2. re:SearchTX (TX judgments): ~1.3-2.0M net of Harris.
3. eClerks LA (land): ~1.7M.
4. TN TJIS: up to ~1.7M judgments if it covers most courts (unconfirmed).
5. AL Rule 33: 0.4-1.2M.
6. eCCLIX (KY): ~1.0M.
7. KY AOC: 0.4-1.0M.
8. OK: 0.3-0.9M.
9. AR: 0.25-0.7M.
10. MS MEC: 0.2-0.7M.

Ranked by what the terms allow, the order changes: AR's licensed compiled civil data and TN's TJIS extract come first.

### Cited Findings
All counts are 10-year (2016-2025) estimates from the yardsticks above: HMDA for mortgages, the 0.78 ratio for releases, OCA FY2025 for TX judgments, and population-based ranges for other judgments.

| Rank | Source | State | Gap filled | Records gained, 10 yr (est.) | Per year (est.) | Names / addresses | Access | Price | Terms verdict |
|---|---|---|---|---:|---:|---|---|---|---|
| 1 | TexasFile | TX | mortgages + releases (+ abstracts) | ~6.7M mortgages + ~5.2M releases | ~0.67M + ~0.52M | yes / no (index) | free index search; paid export | $0.10/record | automation and resale barred |
| 2 | re:SearchTX | TX | judgments | ~2.0-2.5M statewide; ~1.3-2.0M net of Harris (held) | ~204k-254k (OCA FY2025, excl. county courts and evictions) | yes / documents only | paid account, search screen | not published | bulk copying/distribution/reselling barred |
| 3 | eClerks LA | LA | mortgages + releases (+ civil suit index) | ~0.93M + ~0.73M (+0.37-1.05M civil) | ~93k + ~73k | yes / unconfirmed | free account; parish subscriptions | $50-$100/month per parish | terms unread; account needed |
| 4 | TN AOC TJIS extract | TN | judgments | up to 0.58-1.66M (TJIS share unknown) | up to 58k-166k | presumably / unknown | recurring paid extract (request) | unpublished | commercial screening use exists; citizen rule |
| 5 | AL AOC Rule 33 compilation | AL | judgments | 0.41-1.18M | 41k-118k | yes / unknown | records request | cost of compilation | no profit use, no sharing |
| 6 | eCCLIX | KY (84 counties) | mortgages + releases | ~0.6M + ~0.5M (about half of KY, inference) | ~60k + ~45k | yes / no | per-county subscription | unpublished | non-commercial; no resale |
| 7 | KY Court of Justice | KY | judgments | 0.37-1.05M | 37k-105k | yes / unknown | none | none | commercial use disfavored |
| 8 | OSCN / ODCR | OK | judgments | 0.33-0.94M | 33k-94k | yes / unknown | search screen | ODCR $50/month (2012) | bulk barred (2009) |
| 9 | AR AOC compiled civil (AO 19) + OPAD | AR | judgments | 0.25-0.71M | 25k-71k | yes / unknown | request + license + bond; OPAD search | bulk sub $1,000 + $200/month (crim/traffic); civil unknown | license allows customers with update duties; OPAD owner's call |
| 10 | MS MEC | MS | judgments (no justice courts) | under 0.24-0.67M | under 24k-67k | yes / unknown | paid login | $10/year + $0.20/page | automation barred |

For context, region totals over 10 years: ~14.5M mortgages and ~11.3M releases (est.). Judgments run about 0.5-1.0M a year (est.).

### Inferences
- If the owner moves to phase 3 (paid) for judgments, the likely order by records per dollar and by terms is:
  1. The AR compiled civil request: licensed, resale contemplated, ~25k-71k a year.
  2. The TN TJIS extract, if it carries civil judgments.
  3. AL Rule 33, but only if the AOC waives the no-profit rule. The rule limits waivers to scholarly, journalistic or research use.
- For mortgages, no statewide source in the region is usable under the current rules. Louisiana's eClerks comes nearest: it is a government portal and its robots.txt allows access. It is blocked only by the account requirement and by terms I have not read.
- For TX judgments, the repo already holds ~1.5M, mostly from Harris County. So the statewide gain from any TX source is smaller than the raw count suggests.

### Gaps
- The real county shares for eCCLIX (which counties, how many mortgages) and for the TJIS courts would change ranks 4 and 6.

## What is left out, and what could not be confirmed?

### Takeaway
Left out by rule: the owner's excluded vendors, aggregate statistics with no names, and county-only sites. Not confirmed: several prices and terms, and every non-TX judgment count.

### Cited Findings
**Excluded by the owner or by earlier terms checks (not re-researched):**
- publicsearch.us
- searchiqs.com
- Kofile CountyFusion
- CitiSen Portal (TN)
- LandWeb
- uslandrecords.com
- arcountyrecords.com (AR)
- okcountyrecords.com (OK)
- bankruptcy email notices (EBN)
- SEC loan files (ABS-EE)

**Left out, one line each:**
- Texas OCA statistics and case-level reporting: aggregate counts, no party names ([OCA FAQ](https://www.txcourts.gov/about-texas-courts/frequently-asked-questions.aspx) [SEARCH]).
- HMDA (all eight states): no borrower names; used only as the mortgage denominator ([HMDA API](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=TX&years=2024&actions_taken=1)).
- KY AOC Research & Statistics reports: aggregate PDFs, no names [SEARCH].
- Texas Land Records (TXLR): 8 counties, not statewide; Cloudflare challenge ([vendor-platforms.md](/home/user/equity/docs/sources/vendor-platforms.md)) [PRIOR].
- KY AOC Records Unit: $25 per record report, one name at a time, not bulk (CJ survey) [PRIOR].
- KY CourtNet 2.0: login for the justice community only (CJ survey) [PRIOR].
- OK 2014 OK 63 / OCIS: network charges only, no data product (read on hallapproved.com before the rule; that site is now barred).
- US Title Search (TN): coverage unreadable, so it cannot be counted ([site](https://www.ustitlesearch.net/)).
- County sites, out of scope here: Fayette KY commissioner sales, Pulaski AR CivilView, Knox TN dockets, and parish and county clerk bulk sales in TX, LA and TN (CJ survey; recorder-law notes).

**Could not confirm:**
- re:SearchTX price list, JP coverage and start year (research.txcourts.gov FAQ returned 403; its robots.txt also answers 403).
- eClerks LA terms of service and statewide account terms, and how many parishes have civil indexes online.
- Tennessee TJIS: courts covered, fee and license. The schedule page returned 403, and tncourts.gov statistics sit behind a browser check.
- The Arkansas Compiled Records License Agreement (civil): terms and fees.
- The official text of Alabama Rule 33 (judicial.alabama.gov returned 503; read on the courtrules.net mirror, whose robots.txt answers 403), and current Alacourt prices.
- Oklahoma: any AOC data license after 2009, and whether the 2009 bulk bar was amended (Justia 403; hallapproved.com barred because its robots.txt names ClaudeBot).
- The Mississippi MEC terms PDF (403) and any AOC data program.
- Judgment counts for KY, TN, AL, MS, AR, LA and OK (estimates only), and Texas county-court-at-law judgments (image-only table).

### Inferences
- The region adds no Phase 1 (free, simple) statewide source. The realistic next steps are owner decisions:
  - the ruling on AR OPAD;
  - a phase-3 AR compiled civil request;
  - asking whether Tennessee's TJIS screening extract includes civil judgments.

### Gaps
- See "Could not confirm" above.
