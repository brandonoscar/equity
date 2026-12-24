# Court files can fix judgments, not mortgages

**About a million state court judgments a year can be bought or licensed in bulk, but almost no recorded mortgages can.** Sixteen of the 51 jurisdictions sell, license or release named civil-judgment data in bulk, and two more (Tennessee and Arkansas) appear to. Together the sixteen enter roughly 0.9 to 1.0 million judgments a year, most of that estimated from court caseloads: about five times the 180,000 state judgments the lake holds, and about 12% of the 7.8 million entered nationally. Eight of them publish a price (Minnesota, Wisconsin, Maryland, Pennsylvania, Connecticut, Oregon, South Dakota and North Dakota). Together they would cost about $48,000 in the first year for roughly 390,000 to 450,000 judgments a year. New Jersey, Michigan and Indiana are each larger than any of the eight except Maryland, but each needs a quote or an approval first. For mortgages and releases the answer is close to no. Thirty-six states have no statewide land-records index at all, and DC's runs on a platform the owner excluded. The seven large statewide or multi-county indexes that do exist (TexasFile, MyFloridaCounty, Georgia's GSCCCA, Virginia's SRA, Maryland's MDLandRec, the Massachusetts registries and Kentucky's eCCLIX) cover about 23 million of the 89.7 million mortgages recorded in 2016–2025. Every one of them sits behind terms, a robots file or a bot wall that forbids automated or bulk use. The four that do not (Louisiana's eClerks, North Dakota's NDRIN, and the Hawaii and Alaska state recorders) add under 2 million mortgages, and each needs an account or a negotiated licence. Under the repo's own rules nothing new can be loaded today. The only free statewide judgment sources (Washington's Judgment Search, Arkansas's OPAD and Pennsylvania's UJS portal) are built or buildable but held for owner rulings. Every other route needs the paid phase, an account or a signed agreement, or is barred outright.

## Sixteen court systems sell judgment files worth about a million a year

The sixteen are New Jersey, Maryland, Michigan, Indiana, Wisconsin, Minnesota, Pennsylvania, Connecticut, Oregon, Washington, Utah, South Dakota, North Dakota, DC, Hawaii and Alaska. Only Maryland, Wisconsin, Pennsylvania, Washington and Alaska publish judgment counts or judgment-stage dispositions that can be used directly, so most figures below are caseload estimates (method in the last section). The totals are therefore order of magnitude, but the ranking between states is sturdier than the absolute numbers.

**Eight feeds publish a price, and most publish their terms.** Minnesota's is the richest file. Its weekly pipe-delimited extract covers judgments from 1 January 2009 and carries party full name, four address lines, city, state and ZIP, creditor or debtor role, judgment, docketed, expiration and satisfaction dates, and the original principal amount ([MN Extract Mapping](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf)). It costs **$750 plus $150 a month** ([MN Fee Schedule](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Fee-Schedule.pdf)). No row count is published, so 50,000–80,000 judgments a year is an estimate from the state's roughly 60,000 consumer-debt filings a year ([MN State Law Library](https://mn.gov/law-library/assets/2026-02-11%20Debt%20Collection%20Lawsuits%20in%20MN%20-%20State%20Law%20Library%20CLEpdf_tcm1041-724709.pdf)).

Wisconsin's circuit courts entered **79,028 default or uncontested judgments in 2024**, evictions included ([WI dispositions 2024](https://www.wicourts.gov/publications/statistics/circuit/docs/civildispostate24.pdf)). WCCA's judgment-party table holds names and addresses ([WCCA app bundle](https://wcca.wicourts.gov/versionedResource/76a4bbd5/js/index.packed.js)), and the REST subscription costs **$12,500 a year** ([WI REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)).

Maryland's District Court entered **121,775 judgments and recorded 44,457 satisfactions in FY2025**, counting one judgment per complaint ([MD District Court FY2025](https://www.courts.state.md.us/sites/default/files/import/district/statistics/Fiscal_2025.pdf)). Its DCA-107 subscription sends a 12-year file of open and renewed judgments, then weekly updates, for **$2,775 plus $500 a month**, or $8,275 in the first year. The form lists no fields, so names and addresses are unconfirmed ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)).

Pennsylvania's magisterial district judges entered **50,904 civil judgments and 74,101 landlord-tenant judgments for plaintiffs in 2023** ([AOPC 2023 caseload](https://www.pacourts.us/Storage/media/pdfs/20241209/161635-2023annualcaseloadreport.pdf)). The AOPC sells monthly civil and landlord-tenant disposition files at $512 and $326 a month on a fee table dated April 2012 ([AOPC recurring fees](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-850.pdf)). Under the state policy those files carry only city, state and ZIP ([UJS access policy](https://WWW.PACOURTS.US/Storage/media/pdfs/20211119/145411-amendedecrpolicyeffective1.1.22.pdf)).

The other four are smaller. Connecticut sells a daily civil database download for **$720 a year**, but it gives addresses only for self-represented parties, and whether it carries judgments and amounts is unconfirmed; these pages were read on a host whose robots.txt bars ClaudeBot (last section) ([CT public data](https://jud.ct.gov/publicdata/); [CT civil bulk notice](https://jud.ct.gov/publicdata/BulkDataCivilFamilyCases_R.pdf)). Oregon adds a $29 daily judgment-index package to an OJCIN account of about $82 a month; bulk history needs a reseller account at $2,325 a month plus $1,200 ([CJO 2025-025](https://www.courts.oregon.gov/rules/Documents/CJO_2025-025.pdf)). South Dakota's statewide docket gives the debtor's address at judgment for **$2,500 a year**, with a 20-year XML history for $3,000 ([SD UJS public information](https://ujsjudgmentquery.sd.gov/Content/PublicInformation.pdf)). North Dakota's weekly CSV runs back to the early 1990s for **$4,200 a year**, but it needs $1 million / $2 million liability insurance and releases street addresses only against a certification under the Fair Credit Reporting Act (FCRA), the Gramm-Leach-Bliley Act (GLBA) and the Driver's Privacy Protection Act (DPPA) ([ND bulk data](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf)).

Summing the first-year prices gives about **$48,000**: Minnesota $2,550, Wisconsin $12,500, Maryland $8,275, Pennsylvania about $13,400 with history, Connecticut $720, Oregon about $1,150 (the daily index, which runs forward only), South Dakota $5,500 and North Dakota $4,200 plus insurance. For that the lake would gain an estimated 390,000–450,000 judgments a year, more than double what it holds.

**Three larger files need a quote or an approval.** New Jersey's Civil Judgment and Order Docket extract holds statewide judgment liens from 1984. Its fields include creditor and debtor names, street address, city and ZIP, and judgment, cost, interest and fee amounts, and the court prices it "for an estimate" only ([NJ record layout](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf)). Special Civil contract filings ran 150,000–220,000 a year in 2018–2022 ([NJ caseload guide](https://www.NJcourts.gov/sites/default/files/fiveyear.pdf)), which supports an order-of-magnitude estimate of 100,000–150,000 docketed judgments a year and more than 2 million active.

Michigan's MiCOURT case API reaches 260 of 302 courts ([JIS report 2026](https://www.courts.michigan.gov/493034/siteassets/reports/jis/jis-legislative-report-2026.pdf)). Its free Starter tier returns only the first 10 results of a search, and higher packages need JIS approval at prices not shown ([MiCOURT API docs](https://developer.micourt.courts.michigan.gov/docs/case-search); [packages](https://developer.micourt.courts.michigan.gov/packages)). District courts disposed of about 140,000 civil and small-claims cases by default, consent, settlement or bench verdict in 2023 ([MI 2023 caseload](https://www.courts.michigan.gov/siteassets/reports/statistics/caseload/2023/statewide.pdf)).

Indiana's IOCS charges **$0.01 per closed case and $0.10 per open or new case**, under an annual contract that bars "further distribution of data in bulk" ([IOCS bulk data](https://www.in.gov/courts/iocs/statistics/bulk-data/); [IOCS guide](https://secure.in.gov/courts/iocs/files/pubs-trial-court-bulk-data.pdf)). 2024 brought 140,846 civil collection filings, up 53%, and 77,278 small claims ([IN 2024 report](https://secure.in.gov/courts/iocs/files/2024-indiana-judicial-service-report.pdf)), or about 129,000 judgments at national judgment rates. Ten years of collections and small claims would cost roughly $24,000 once plus $22,000 a year.

Washington's AOC adds district-court judgments (34,672 defaults in 2024) and Pierce superior court at $67–68 an hour, with party addresses excluded ([WA CLJ 2024](https://www.courts.wa.gov/caseload/content/archive/clj/Annual/2024.pdf); [WA fee schedule](https://www.courts.wa.gov/dataDis/?fa=datadis.feeSchedule)). The smaller request routes are Utah's approved bulk subscription, DC's data request with a use agreement, and the Hawaii and Alaska judiciaries' discretionary bulk. Tennessee's AOC sends "monthly updates to background screening companies for a fee", per a search excerpt of a records schedule whose page returned 403 ([TN records disposition authorization](https://rmd-rda.tnsos.net/node/34672)). Arkansas licenses compiled civil data under a bond, at a price that was not found ([ARCourts data requests](https://arcourts.gov/administration/orjs/data-requests)).

**A record's worth depends on its address field.** The matcher grades a match A only when the debt sits on the parcel or the debtor's address equals the owner's mailing or property address. Same name and ZIP is grade B ([CLAUDE.md](../CLAUDE.md); [resolve.py](../src/equity/matching/resolve.py)). Only Minnesota, Wisconsin, New Jersey and South Dakota confirm debtor street addresses, which together is about 250,000–330,000 judgments a year. North Dakota adds addresses only after certification. Pennsylvania's ZIP-only files support grade B at best. Washington's AOC data, Hawaii's ZIP-only bulk and Connecticut's mostly address-free download will yield mostly B and C leads unless an abstract recorded on the parcel supplies the tie.

**The terms impose operating duties more than outright bans.** Minnesota requires installing every weekly full replacement, destroying the prior copy, and purging and certifying on exit ([MN agreement](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Bulk-Verif-and-Indemnification-Agreement-%28on-going-subscriber%29.pdf)). Wisconsin requires updates within seven days and destruction on termination, except data already worked into a report, and makes the subscriber the "sole user" ([WI REST agreement](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf)). North Dakota requires downloads within 48 hours, accepts "salted" control data, bars commercial solicitation and allows disclosure "only in response to an individual record inquiry" ([ND bulk data](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf)). Oregon's ordinary subscriber must be an "End User" who uses the data "solely for their own internal purposes" ([OJCIN terms](https://www.courts.oregon.gov/forms/Documents/OJCINTermsofUse.pdf)). Washington bars using its data for "commercial solicitation of individuals named in the court records" ([WA Data Dissemination Policy](https://www.courts.wa.gov/datadis/docs/DataDisseminationPolicy.pdf)). No agreement read has an FCRA clause, and none on its face forbids a judgment buyer's internal matching. All of them mean the lake must record which source snapshot each fact came from, so that a purge can be honoured.

**The biggest judgment pools sit in courts that refuse bulk.** Texas's OCA tables show 204,000–254,000 money judgments a year in justice and district courts (derived from FY2025 dispositions). Its statewide re:SearchTX licence is "solely for ... internal use" and bars "any bulk copying or bulk distribution" ([OCA JP activity FY2025](https://www.txcourts.gov/media/1462034/3-jp-activity-detail-2025.pdf); [re:SearchTX terms](https://www.efiletexas.gov/terms.htm)). Elsewhere:

| State | Rule that closes bulk | Source |
|---|---|---|
| Missouri | COR 2: bulk "Under no circumstances" for commercial gain (search excerpt); robots.txt quotes a scraper ban | [Case.net robots.txt](https://www.courts.mo.gov/robots.txt) |
| Colorado | CJD 05-01 releases bulk data to no one | [CJD 05-01](https://www.coloradojudicial.gov/sites/default/files/2026-11/CJD%2005-01%20Amended%20Effective%20Nov.%209%202026%20A11Y%20WEB.pdf) |
| Nebraska | Rule 1-806(B) prohibits bulk collection | [Neb. Ct. R. 1-806](https://www.courtrules.net/nebraska/nebraska-public-access-court-records/rule-1-806) |
| Kentucky | Order 2026-30: commercial use is "inconsistent with a public mission" | [KY Order 2026-30](https://www.kycourts.gov/Courts/Supreme-Court/Supreme%20Court%20Orders/202630.pdf) |
| Alabama | Rule 33 bars any use "from which the requesting party or others will profit" | [AL Rule 33](https://www.courtrules.net/alabama/alabama-judicial-administration/rule-33) |
| Oklahoma | 2009 OK 78 bars bulk distribution | [FOI Oklahoma](https://www.foioklahoma.org/blog/2009/10/21/barring-bulk-copies-of-electronic-court-records-connected-to-plan-to-consolidate-all-such-records-online) |
| South Carolina | Rule 610 bars bulk for any commercial purpose | [South Atlantic survey notes](../research_notes/Court%20judgment%20survey/south_atlantic.md) |
| Massachusetts, Maine, Kansas, New Mexico | Court rules or orders close bulk entirely | Per-state rows below |

## No statewide land index is open to bulk loading

**Only Hawaii and Alaska record land statewide, and both sell bulk only by negotiation.** Hawaii's Bureau of Conveyances records "over 344,000" documents a year, calls Hawaii "one of two states in the nation with a single statewide recording system", and indexes everything by name back to 1976, releases included ([BOC home](https://dlnr.hawaii.gov/boc/); [BOC FAQ](https://dlnr.hawaii.gov/boc/faqs/)). A certified money judgment becomes a lien on land when it is recorded there, which makes the bureau the one office whose single index covers mortgages, releases and judgment liens for a whole state. Its RecordEASE search site disallows all robots. According to an earlier recorder sweep (not re-read, because of that robots file), it requires an account and forbids "scripting, scraping, crawling, bulk downloading" without prior written authorization, and its staff invite bulk enquiries ([West notes](../research_notes/Statewide%20judgment%20and%20mortgage%20sources/west.md)). Alaska's DNR records about 1,000 documents a day across 34 districts ([DNR Recorder's Office](https://dnr.alaska.gov/ssd/recoff/About)). It prices daily document images at $10–$30 per district per month and lists no index-data product ([11 AAC 05.200](https://www.law.cornell.edu/regulations/alaska/11-AAC-05.200)).

**The large multi-county systems all bar what the lake does.** TexasFile, a private aggregator, claims all 254 Texas counties. It exports search results at **$0.10 a record**, so ten years of Texas mortgages and releases (about 12 million rows, estimated) would cost about $1.2 million. Its terms state that "Retrieving information by any automated means is specifically prohibited" and forbid building title plants ([TexasFile pricing](https://www.texasfile.com/pricing/); [TexasFile terms](https://www.texasfile.com/about/tos/)). Florida clerks' MyFloridaCounty.com offers a statewide search option ([City of Tampa](https://www.tampa.gov/service/statewide-official-records-state-florida)), but its robots.txt disallows everything, and which counties take part was not confirmed.

Georgia's GSCCCA indexes deeds from all counties since 1999 and liens since 2004, and held 314.5 million deed page images at mid-2026 ([GSCCCA services](https://account.gsccca.org/ServiceDescriptions.asp); [GSCCCA 2025–26 report](https://www.gsccca.org/docs/default-document-library/2025-2026_accomplishments.pdf?sfvrsn=b23bb51e_1)). For $29.95 a month its terms ban robots and any compiling, storing or selling of the materials ([GSCCCA terms](https://www.gsccca.org/terms-of-use)). Maryland's MDLandRec bans scripts and resale, and forbids high-volume downloads by account holders ([MSA acceptable use](https://msa.maryland.gov/msa/main/html/aup.html)). Virginia's Secure Remote Access is subscribed clerk by clerk. Va. Code § 17.1-294(D) bars redistributing what it yields ([§ 17.1-294](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-294/)), and the state courts' IT office (OES) forbids automation. The Massachusetts registries' shared search sits behind an Incapsula bot wall with no bulk product. Kentucky's eCCLIX covers 84 of 120 counties, not the three largest, for "personal, non-commercial purposes only" ([eCCLIX terms](https://ecclix.com/termsofservice.aspx)). Iowa Land Records holds more than 25 million documents from all 99 counties. It needs a login, threatens legal action over robots, and sends bulk buyers back to each county ([ILR terms](https://iowalandrecords.org/terms/)).

**Two systems need only an account, but neither has been cleared.** eClerks LA, the clerks' statutory portal, lists 64 parishes and allows all robots. It needs a free account plus per-parish image subscriptions of $50–$100 a month, and its terms of service were not read ([eClerks LA](https://www.eclerksla.com/)). North Dakota's NDRIN covers about 50 of 53 counties for $30 per 30 days behind a login, with no export or terms published ([NDRIN](https://ndrinweb3.hplains.state.nd.us/recordernew/secure/web/newUser.jsp)).

**The barred indexes hold roughly a quarter of the national mortgage total; the unbarred ones hold about 2%.** The estimates use HMDA originations ([FFIEC HMDA API](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=TX&years=2024&actions_taken=1)). The seven barred systems cover about 22.5–23 million of the 89.7 million mortgages recorded in 2016–2025. Five of them (TexasFile, MyFloridaCounty, GSCCCA, Virginia SRA and MDLandRec) account for about 20.5 million, or 23%. eClerks LA, NDRIN and the Hawaii and Alaska recorders together cover about 1.7 million. Even with all four in hand, the lake's mortgage share would rise only from 4.6% to about 6.5%. The other 36 states record only by county or town, so outside a negotiated licence the mortgage gap closes one county at a time.

## The national ranking: land indexes lead, paid court files follow

The ranking orders every named statewide source the notes found by the records it could add for 2016–2025, using range midpoints, with mortgages and releases summed for land indexes. "Pub." marks a published count and "est." an estimate. Four sources with no usable count close the table. The route column applies the repo's rules, explained in the next section:

| Route | Meaning |
|---|---|
| Free, held | Free, no login, no robots or terms bar; built or buildable, waiting on an owner ruling about a use clause |
| Paid file | Published price; the owner's paid-phase decision plus a signed form |
| Quote or approval | Records request, application or negotiation with a signed agreement; price unpublished |
| Account | Login search screen, free or paid |
| Barred | Robots, automation ban, bulk ban or no-profit rule; only a negotiated written licence would change it |

| # | Source (state) | Gap filled | Records gained, 2016–2025 | Years in source | Names / addresses | Route | In the repo now |
|---|---|---|---|---|---|---|---|
| 1 | [TexasFile](https://www.texasfile.com/pricing/) (TX, private) | Mortgages, releases, abstracts of judgment | ~11.9M: ~6.7M mortgages + ~5.2M releases (est., HMDA) | Varies by county | Yes / no | Barred | No; 36 TX county indexes overlap |
| 2 | [MyFloridaCounty.com](https://www.tampa.gov/service/statewide-official-records-state-florida) official records (FL) | Mortgages, releases, recorded judgments | Ceiling ~11.2M: ~6.3M + ~4.9M (est., HMDA); counties unconfirmed | Not stated | Yes (unverified) / ? | Barred | No; 15 FL county indexes |
| 3 | [CaseAccess](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/) on the clerks' CCIS (FL, 67 counties) | Judgments | ~5.4M if ten years are held (est., population share, ~535K a year) | Not stated | ? / ? | Account (paid) | No; 8 county sources, 78,049 judgments |
| 4 | [GSCCCA](https://account.gsccca.org/ServiceDescriptions.asp) deed and lien indexes (GA) | Security deeds, cancellations, judgment liens | ~5.3M: ~3.0M deeds + ~2.3M cancellations (est., HMDA), plus liens (recorded share unknown) | Deeds 1999–, liens 2004– | Yes / property location only | Barred | No |
| 5 | [Virginia SRA](https://courts.state.va.us/online/sra/home) land records (VA, per clerk) | Deeds of trust, releases | ~4.8M: ~2.7M + ~2.1M (est., HMDA) | Not stated | Yes / ? | Barred | No |
| 6 | Massachusetts registries on masslandrecords.com (MA) | Mortgages, discharges | ~3–4M (est. from [Norfolk's 2024 volume](https://www.norfolkdeeds.org/news-event/news-announcements/2024-first-qtr-real-estate-1932) by population) | Varies | Yes / property address | Barred (bot wall; records request untested) | No |
| 7 | [MDLandRec](https://msa.maryland.gov/msa/main/html/aup.html) (MD, 24 jurisdictions) | Deeds of trust, releases | ~3.2M: ~1.8M + ~1.4M (est., HMDA) | Not stated | Yes / ? | Barred | Partly: SDAT sale-time mortgage amounts |
| 8 | [NC RPA online access](https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access) (NC, 100 counties) | Judgments, tax liens | ~2.6M (est., population share, ~256K a year) | Not stated | Not stated | Account (paid licence) | No |
| 9 | [eClerks LA](https://www.eclerksla.com/) (LA, 64 parishes) | Mortgages, releases; civil suit index | ~1.7M: ~0.93M + ~0.73M (est., HMDA), plus 0.4–1.05M suits | Varies by parish | Yes / ? | Account (free) | No |
| 10 | [re:SearchTX](https://www.efiletexas.gov/terms.htm) (TX) | Judgments | ~1.3–2.0M net of Harris County (counted: [OCA FY2025](https://www.txcourts.gov/media/1462034/3-jp-activity-detail-2025.pdf), 204–254K a year statewide) | E-filed cases; start unknown | Yes / in documents only | Barred | Partly: 1.51M TX judgments, mostly Harris |
| 11 | [Indiana IOCS bulk](https://www.in.gov/courts/iocs/statistics/bulk-data/) (IN, 92 counties) | Judgments | ~1.5M for 2015–24 (est., filings × judgment rates; ~129K in 2024) | Each county's Odyssey start | Likely / unconfirmed | Quote or approval (per-case fee) | No; Hamilton dockets only |
| 12 | [MiCOURT case API](https://developer.micourt.courts.michigan.gov/docs/case-search) (MI, 260 of 302 courts) | Judgments | ~1.4M (est., 2023 dispositions incl. settlements, ~140K a year) | Not published | Likely / unknown | Quote or approval (account) | No |
| 13 | SC Public Index (SC) | Judgments | ~1.3M (est., population share, ~127K a year) | — | Yes / ? | Barred | No |
| 14 | [NJ Civil Judgment and Order Docket extract](https://www.njcourts.gov/sites/default/files/attorneys/ecourts/judgment-report-descriptions-record-layout.pdf) (NJ) | Judgments, satisfactions | ~1.0–1.5M new (est. from filings); 2M+ active | 1984– | Yes / street, city, ZIP | Quote or approval (paid) | No |
| 15 | [Maryland District Court DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf) (MD) | Judgments, satisfactions, renewals | ~1.2M: 121,775 a year (pub., FY2025); first file ~0.9M open (est.) | Rolling 12 years, then weekly | Not stated / not stated | Paid file | No |
| 16 | Missouri Case.net (MO) | Judgments | ~1.2M (est., [FY2024 filings](https://www.courts.mo.gov/archive/file.jsp?id=69053) × 46%) | — | Yes / ? | Barred | No |
| 17 | Tennessee AOC TJIS extract (TN) | Judgments | Up to 0.6–1.7M (est.; TJIS share unknown) | Unknown | Presumably / unknown | Quote or approval (unconfirmed) | No |
| 18 | [eCCLIX](https://ecclix.com/ECCLIXWhatAvailable.aspx) (KY, 84 of 120 counties) | Mortgages, releases | ~1.1M (inference: about half of KY's HMDA total) | Varies | Yes / no | Barred | No; Fayette index |
| 19 | Alabama Rule 33 compilation and Alacourt (AL) | Judgments | 0.4–1.2M (est., population range) | — | Yes / unknown | Barred (no profit use) | No |
| 20 | [Wisconsin WCCA REST](https://www.wicourts.gov/courts/resources/docs/RESTagreementpaid.pdf) (WI) | Judgments | ~0.8M: 79,028 a year (pub., 2024, evictions included) | What WCCA shows | Yes / yes | Paid file | No |
| 21 | Kentucky Court of Justice (KY) | Judgments | 0.4–1.05M (est.) | — | Yes / unknown | Barred | No |
| 22 | Colorado court vendors (CO) | Judgments | ~0.7M (est., 148,947 county civil filings × 46%) | — | Yes / ? | Barred | No |
| 23 | [Minnesota Judgments extract](https://mncourtsdocs.courts.state.mn.us/mncourtsgov/media/Research-Evaluation/Extract-Mapping.pdf) (MN) | Judgments, satisfactions | 0.5–0.8M (est.); whole file ~0.9–1.3M | 2009– | Yes / yes, plus amounts and lien dates | Paid file | No |
| 24 | Oklahoma OSCN and ODCR (OK) | Judgments | 0.3–0.9M (est.) | — | Yes / unknown | Barred | No |
| 25 | [Pennsylvania AOPC MDJ files](https://WWW.PACOURTS.US/Storage/media/pdfs/20210508/210126-file-850.pdf) (PA) | Judgments | ~0.5M civil (pub., 50,904 in 2023) + ~0.74M landlord-tenant | Monthly; history span unstated | Yes / city, state, ZIP | Paid file; free UJS portal walk held | No; 7 county Common Pleas sources |
| 26 | Nebraska JUSTICE (NE) | Judgments | ~0.5M (est., 106,473 filings × 46%) | — | Yes / ? | Barred | No |
| 27 | Arkansas AOC compiled civil and OPAD (AR) | Judgments | 0.25–0.7M (est.) | Per court | Yes, with roles / unknown | OPAD free, held; compiled data by licence | No; OPAD held |
| 28 | [Oregon OJCIN](https://www.courts.oregon.gov/forms/Documents/OJCINFeeSchedule.pdf) (OR) | Judgments | 0.39–0.52M (est., [2025 terminations](https://www.courts.oregon.gov/about/Documents/2025_CasesTerminated.pdf) × Alaska shares) | Daily forward; bulk history unstated | Yes / unconfirmed | Paid file | No |
| 29 | [Washington AOC JIS data](https://www.courts.wa.gov/caseload/content/archive/clj/Annual/2024.pdf) (WA district courts, Pierce) | Judgments | ~0.45M (34,672 district defaults in 2024, pub., plus small claims and Pierce) | Not stated | Yes / no | Quote or approval | No |
| 30 | Mississippi MEC (MS, no justice courts) | Judgments | Under 0.24–0.67M (est.) | — | Yes / unknown | Barred | No |
| 31 | [Hawaii Bureau of Conveyances](https://dlnr.hawaii.gov/boc/) (HI) | Mortgages, releases, judgment liens | ~0.39M mortgages (est., population) within ~3.4M documents (344,000 a year, pub.) | 1976– | Yes / no | Quote or approval (negotiated) | No |
| 32 | [Utah bulk indexed data](https://www.courtrules.net/utah/utah-judicial-administration/rule-4-202-08) (UT) | Judgments | ~0.34M (est., debt and small-claims filings × 46%) | Not read | Yes / ? | Quote or approval | Weekly report held (two weeks, no amounts) |
| 33 | [NDRIN](https://ndrinweb3.hplains.state.nd.us/recordernew/secure/web/newUser.jsp) (ND, ~50 of 53 counties) | Mortgages, releases | ~0.3–0.36M (est., HMDA) | Varies (Cass from 1986) | Yes / ? | Account (paid) | No |
| 34 | [Washington Judgment Search](../config/courts_state/wa.courts.superior_judgments.yaml) (WA, 37 counties) | Judgments | ~0.32M civil (est., [2024 resolutions](https://www.courts.wa.gov/caseload/content/archive/superior/Annual/2024.pdf) × 10); site holds 2,565,002 of all types | 1980s– | Yes / no (amounts yes) | Free, held | Built, disabled |
| 35 | [Connecticut civil download](https://jud.ct.gov/publicdata/) (CT) | Judgments, if carried | 0.2–0.4M (est., [collections cases](https://jud.ct.gov/Statistics/civil/civil_casetypeAdd_2025.pdf)) | "Pending and disposed" | Yes / self-represented only | Paid file | No |
| 36 | [Alaska DNR Recorder's Office](https://dnr.alaska.gov/ssd/recoff/About) (AK) | Mortgages, releases, judgment liens | ~0.2M mortgages (est., population) within ~2.5M documents (pub. daily rate) | 1970– | Yes / no | Quote or approval (negotiated) | No |
| 37 | [South Dakota money-judgment docket](https://ujsjudgmentquery.sd.gov/Content/PublicInformation.pdf) (SD) | Judgments | ~0.17M (est., [FY2025 filings](https://ujs.sd.gov/files/fy-2025-ujs-annual-report) × 46%); 20-year file ~0.34M | Active, and inactive since 2004 | Yes / yes | Paid file | No |
| 38 | DC Courts data request (DC) | Judgments | ~0.16M (est., population share) | Per request | Per request | Quote or approval (use agreement) | No |
| 39 | [North Dakota court bulk](https://www.ndcourts.gov/Media/Default/court-administration/information-technology/bulk-data/Bulk%20Data%20-%20Information.pdf) (ND) | Judgments, all civil cases | ~0.12M (est., [2025 filings](https://www.ndcourts.gov/Media/Default/Court%20Administration/Annual-Report/NDSC-2025-annual-report.pdf) × 46%); ~0.3M since the 1990s | Early 1990s– | Yes / with certification | Paid file | No |
| 40 | Hawaii Judiciary bulk, Rule 10.17 (HI) | Judgments | ~66K (est., [FY2023 caseload](https://files.hawaii.gov/dbedt/economic/databook/2024-individual/04/041824.pdf) × Alaska shares) | Unstated | Yes / ZIP only | Quote or approval | No |
| 41 | [Alaska Court System bulk, Rule 37.8](https://courts.alaska.gov/admin/docs/fy24-statistics.pdf) (AK) | Judgments | ~40K (4,025 judgment-stage dispositions in FY24, pub., × 10) | Unstated | Yes / ? | Quote or approval | Filings list only |
| — | [California SOS UCC bulk](https://bpd.cdn.sos.ca.gov/ucc/ucc-fee-schedule.pdf), with judgment-lien notices (CA) | Personal-property judgment liens | No count published | — | Yes / yes | Account (weekly data free) | No |
| — | New York UCS bulk data application (NY) | Judgments | Unknown; eligibility unconfirmed | — | Unknown | Quote or approval (unconfirmed) | No |
| — | [Iowa Land Records](https://iowalandrecords.org/terms/) (IA, 99 counties) | Mortgages, releases | 25M+ documents of all types; mortgage share unpublished | — | Yes / ? | Barred | No |
| — | US Title Search Network (TN, some counties) | Mortgages, releases | County list unreadable | — | — | — | No |

**Read without the barred rows, the table reorders sharply.** The first source a buyer could acquire in bulk without breaking its terms is Indiana at #11. The first with a published price is Maryland at #15. The first free one is Washington's Judgment Search at #34. Prices and terms for each ranked source follow; the citations are in the per-source links above and in the sections before.

| # | Access | Price as published | What the terms allow |
|---|---|---|---|
| 1 | Free index search after registration; paid export | $0.10 a record; $1 a page; $5 a statewide search | No automated retrieval of any kind; no resale or redistribution without written permission; no title plants |
| 2 | Search screen | Free (aggregator report, unverified) | robots.txt disallows all agents; terms unread |
| 3 | Paid account on the e-filing portal | $20 a month or $200 a year | Terms not found; Florida court standards allow only authorized automated programs |
| 4 | Paid subscription, search | $29.95 a month + $0.50 a page | No robots; no compiling, storing, selling or sharing; search host robots.txt answered 500 |
| 5 | Per-clerk subscription; some clerks give free index-only search | Clerk-set | Statute bars sale or redistribution except inside non-public products; automation banned |
| 6 | Search only | Registry copy fees; no bulk product | Incapsula bot wall |
| 7 | Login, search and images | $0.20 a page or $500 a month for 7,500 credits | No scripts or robots; no selling or sharing; no high-volume downloads; large portions "may purchase" (search excerpt) |
| 8 | Licensed screen access per transaction | $495 setup + $0.39 a transaction | Agreement unread; court web material for "noncommercial use"; no civil-judgment extract sold |
| 9 | Free account; per-parish image subscriptions | $50–$100 a month per parish | robots allows all; terms of service unread |
| 10 | Account, search screen | Not shown | Internal use only; no bulk copying, distribution or reselling; no third-party database |
| 11 | Application, User Agreement, file drop | $0.01 closed, $0.10 open or new per case; $88 an hour one-off | No further bulk distribution; must show customer agreements; contract ends each January 15 |
| 12 | OneCourtID account, subscription key, OAuth | Not published | Starter returns 10 results; higher tiers need JIS approval; terms page empty |
| 13 | Search screen | — | robots.txt disallows all; Rule 610 bars commercial bulk; S.C. § 30-2-50 makes commercial solicitation from public records a crime |
| 14 | Bulk file, weekly, monthly or yearly | Quote only | Court Rule 1:38; no custom programming; no resale or commercial clause found |
| 15 | Bulk file: 12-year download, then weekly text | $2,775 + $500 a month | No automation, resale or commercial clause; Md. Rules Title 16 apply (unread) |
| 16 | Search screen | — | No bulk for commercial gain; scraper ban quoted in robots.txt |
| 17 | Recurring extract to screening firms | "For a fee" | AOC may refuse non-citizens of Tennessee; licence unread |
| 18 | Per-county subscription | Not published | Personal, non-commercial use only; no resale; commercial use at "different fee structures" |
| 19 | Compilation request or paid search | Cost by contract; ~$9.99 a search | No profit use; no sharing without the director's approval |
| 20 | REST API subscription | $12,500 a year | Sole user; 7-day updates; destroy on exit except reports; audits |
| 21 | None for bulk | — | Commercial use "inconsistent with a public mission"; public search robots disallow all |
| 22 | Per-search vendor sites | Per search | CJD 05-01 releases bulk to no one |
| 23 | Weekly SFTP full file | $750 + $150 a month | Install each file and destroy the prior one; purge and certify on exit; no resale ban found for full-fee users |
| 24 | Search screen; ODCR for bar members | ODCR $50 a month (2012) | Bulk "not allowed" (2009 OK 78); robots disallow all but RSS |
| 25 | Monthly recurring files | $512 civil, $326 landlord-tenant a month; history $2,048 and $1,304 (2012 table) | Request form unread; street addresses withheld by policy |
| 26 | Paid search; subscriber tier | $17 a search; $1,000 a month for 20,000 cases | Rule bans bulk collection; terms ban redistribution |
| 27 | Compiled request, licence and $5,000 bond; OPAD free JSON search | Civil price unknown | Licence contemplates resale to customers with 24-hour updates; OPAD limits commercial use per AO 19 |
| 28 | Subscription with daily report; reseller bulk | ~$82 a month + $170; bulk $2,325 a month + $1,200 | End users internal only; no data broker or third-party database unless a reseller |
| 29 | Request or contract; electronic file | $67–68 an hour + $62 a report | No commercial solicitation of named individuals |
| 30 | Paid login | $10 a year + $0.20 a page | Automated repeated access barred; no bulk program |
| 31 | Account search; bulk by written request | $1 a page; $1,000 a month unlimited; bulk unpublished | No automated access without prior written authorization; search site disallows robots |
| 32 | Approved subscription | Set by the State Court Administrator | "If approved"; terms unread |
| 33 | Paid login | $30 per 30 days; $7 a day | No export or terms published |
| 34 | Anonymous JSON search by day signed | Free | No site terms; GR 31 and the JIS policy forbid commercial solicitation |
| 35 | Daily download | $720 a year | Prepayment and an acknowledgement form (text unpublished) |
| 36 | Image CDs and daily image subscriptions | CDs on request; $10–$30 per district a month | Search path disallowed by robots.txt; no index product |
| 37 | Login subscription with the system's own bulk download | $2,500 a year; $3,000 history | "Automated or robotic retrieval ... prohibited" (excerpt); bulk-records page bars resale and selling to individuals |
| 38 | Data request and use agreement | Not stated | Project use only; keep the data private |
| 39 | Weekly CSV by web or SFTP | $4,200 a year + insurance | No bulk resale; no commercial solicitation; individual inquiries only; 48-hour updates; salted data |
| 40 | Written request | Programming cost | Director's discretion; anti-mining measures allowed |
| 41 | Written request | Set by the administrative director | Bulk permitted where public in electronic form |

## The repo's own rules admit nothing new today

The rules come from two places in the repo. The owner's sourcing phases put free, simple sources first; logins, records requests and harder scraping second; and paid data third ([divorces.md](../docs/sources/divorces.md)). Loaders must also stop at any login (free guest sessions excepted since 2026-12-22), CAPTCHA, bot wall, robots.txt disallow, or terms banning automated access, scraping or mass downloading ([access-rulings.md](../docs/sources/access-rulings.md)). Clauses that only limit use or forbid republishing are not bars by themselves, but the business must keep to them, and adapters stay plain HTTP. Measured against those rules, the ranked sources fall into these groups:

| Route under the repo's rules | Sources (rank) | Judgments a year | Mortgages and releases, 2016–2025 |
|---|---|---|---|
| Loadable now, free with no gate | None new. Utah's weekly report, the WA Digital Archives (20 counties) and Nebraska Deeds Online (61 counties) are already loaded | — | — |
| Free and clean, held for an owner ruling | WA Judgment Search (#34), AR OPAD (#27), PA UJS date walk (same data as #25) | ~110–150K | — |
| Paid file at a published price | MN #23, WI #20, MD #15, PA #25, CT #35, OR #28, SD #37, ND #39 | ~390–450K | — |
| Quote, approval or request with a signed agreement | NJ #14, MI #12, IN #11, WA AOC #29, UT #32, DC #38, HI #40, AK #41; TN #17 and AR #27 unconfirmed; HI BOC #31, AK DNR #36 | ~475–525K, plus 80–240K unconfirmed | ~0.6M mortgages |
| Account (login search screen) | FL CaseAccess #3, NC RPA #8, eClerks LA #9, NDRIN #33, CA SOS (unranked) | ~0.8M visible by search only | ~1.1M mortgages, plus releases |
| Barred | #1, 2, 4, 5, 6, 7, 10, 13, 16, 18, 19, 21, 22, 24, 26, 30 and Iowa Land Records | ~0.6–0.95M | ~23M mortgages, plus releases |

**Three free sources wait only on rulings, each over one use clause.** Washington's Judgment Search is already built as `wa.courts.superior_judgments` and disabled. It is free and anonymous, shows no site terms and has no CAPTCHA, but the JIS Data Dissemination Policy and GR 31 forbid "commercial solicitation of individuals named in the court records". The owner has to decide whether day-by-day reading for internal matching is allowed ([WA config](../config/courts_state/wa.courts.superior_judgments.yaml)). Arkansas's OPAD serves cases by filing date with party roles and no login or CAPTCHA. Its disclaimer bars commercial use "to the extent that it conflicts with" Administrative Order 19 ([judgment-sources.md](../docs/sources/judgment-sources.md)). Pennsylvania's UJS portal accepts a 180-day date-filed search with no CAPTCHA and a 404 robots file. Its terms had not been read, and harvesting it versus buying the AOPC files is an open owner decision ([Lookup portals report](Lookup%20portals%20to%20bulk%20data.md)). Together they would add about 110,000–150,000 judgments a year at no cost.

**Paying does not buy automation where a search screen bans it.** The account group shows the limit of money. FL CaseAccess and NC RPA are statewide judgment search screens with no published bulk right; NC's courts sell no civil-judgment extract at all ([NC RPA extracts](https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access)). A $200 subscription would not let a plain-HTTP adapter collect Florida's cases unless the unread terms allow it. The same holds for GSCCCA, MDLandRec and Virginia SRA, whose paying subscribers are still bound by the automation bans. For the paid court files the question is the reverse. Each is delivered as a file, so automation is the product. What each needs is the owner's move to the paid phase, a signed form, and a legal read on its use clause: ND's "individual record inquiry" clause, SD's bar on using records "to sell a product or service to individuals", and Indiana's ban on further bulk distribution.

## State by state: 33 jurisdictions lack a judgment route and 36 states lack a land index

**No statewide judgment source of any kind exists in Ohio, Nevada, Wyoming or California's trial courts.** Ohio's Ohio Courts Network is closed to the public, and bulk comes only court by court under Sup.R. 11.15 ([Ohio Rules of Superintendence](https://www.supremecourt.ohio.gov/docs/LegalResources/rules/superintendence/Superintendence.pdf)). Nevada has no statewide trial-court case system. Wyoming has no remote access at all, and a vendor request for information was issued in June 2026 ([WJB RFI summary](https://wyoleg.gov/InterimCommittee/2026/01-2026081012-04WJB-RequestforInformationResponseSummary.pdf)). California's superior courts each keep their own records ([courts.ca.gov](https://courts.ca.gov/policy-administration/public-records)). Twenty-nine more jurisdictions have a statewide system but no usable bulk route. Five offer only a search screen (Florida, North Carolina, Iowa, Montana, West Virginia), four offer no product or an unconfirmed one (Arizona, New Hampshire, New York, Vermont), Louisiana's court index lists suits rather than judgments, and the other nineteen bar bulk by rule, order or terms.

**No statewide mortgage or release index exists in 36 states**, which record only by county, parish or town. DC's single recorder runs on publicsearch.us, which the owner excluded. In the table, "none usable" means a statewide system exists but offers no bulk route that its own rules allow.

| State | Statewide judgment source | Statewide mortgage and release source | In the repo now |
|---|---|---|---|
| AL | None usable: Rule 33 compilation or Alacourt search, no profit use (#19) | None; 67 probate judges | Shelby recorder index |
| AK | Court bulk by request, Rule 37.8 (#41) | DNR Recorder's Office, statewide; images sold, index by negotiation (#36) | Civil filings list |
| AZ | None usable: AOC commercial subscription found only for traffic and criminal data; portal CAPTCHA | None; county recorders | Gila, Yuma indexes |
| AR | OPAD, free, held; compiled civil by licence (#27) | None (arcountyrecords.com excluded) | Parcels only |
| CA | None: no statewide trial-court index; SOS UCC bulk has personal-property judgment liens (unranked) | None; 58 county recorders | County sources only |
| CO | None usable: vendors per search; CJD 05-01 bars bulk (#22) | None; county bulk by statute | ~7 county indexes |
| CT | Civil database download (#35) | None; 169 town clerks | SOTS liens, 214 judgments |
| DE | None usable: CourtConnect bans commercial use | None; 3 county recorders | Sussex index |
| DC | Courts data request with use agreement (#38) | Recorder of Deeds covers DC, on publicsearch.us (excluded) | Sales file |
| FL | None usable: CaseAccess search screen (#3) | MyFloridaCounty, robots bar (#2) | 8 county court sources; 15 county indexes |
| GA | None usable: GSCCCA lien index, robots and compiling banned (#4) | GSCCCA deed index, same terms (#4) | None |
| HI | Judiciary bulk by request, Rule 10.17 (#40) | Bureau of Conveyances, statewide; bulk by written authorization (#31) | None |
| ID | None usable: ICAR 32 bulk discretionary and purpose-limited | None | 6 county indexes |
| IL | None usable: re:SearchIL needs registration; bulk per circuit by local order with a no-sales certification ([IL policy](https://efile.illinoiscourts.gov/wp-content/uploads/2022/10/Remote_Access_Policy.pdf)) | None | Cook recorder 2011–15; Chicago administrative judgments |
| IN | IOCS bulk by application (#11) | None; recorder bulk by county contract | Hamilton dockets |
| IA | None usable: Iowa Courts Online search, $25 a month, no bulk | Iowa Land Records, login and aggregation ban (unranked) | Polk writs; 2 county indexes |
| KS | None usable: Rule 22 and Rule 106B(e) bar compiled and bulk data ([AO 2025-RL-027](https://11jd.kscourts.gov/KSCourts/media/KsCourts/Orders/2025-RL-027.pdf)) | None; 105 registers | Reno index |
| KY | None usable: no program; Order 2026-30 (#21) | eCCLIX, 84 counties, non-commercial (#18) | Fayette index |
| LA | None usable: eClerks civil suit index (account) is not a judgment list | eClerks LA, 64 parishes, free account (#9) | Orleans code judgments; sheriff sales |
| ME | None usable: Rule 13 makes bulk data non-public ([MRECS](https://courts.maine.gov/rules/text/mrecs.pdf)) | None; 16 county registries | None |
| MD | District Court DCA-107 file (#15) | MDLandRec, scripts and resale banned (#7) | SDAT sale-time mortgage amounts |
| MA | None usable: Rule XIV Rule 4 bars bulk ([Rule 4](https://mass.gov/trial-court-rules/uniform-rules-on-public-access-to-court-records-rule-4-requests-for-bulk-data)) | Registries via masslandrecords.com, bot wall (#6) | Last-sale file |
| MI | MiCOURT API by JIS approval (#12) | None; 83 registers | Detroit administrative judgments; Wexford index |
| MN | Judgments extract (#23) | None; eCRV holds deeds only | eCRV; Mille Lacs index |
| MS | None usable: MEC paid login, automation barred (#30) | None; 82 chancery clerks | Copiah, Lowndes indexes |
| MO | None usable: Case.net, no commercial bulk (#16) | None | None |
| MT | None usable: free name search, no amounts, no bulk rule ([MT rules](https://courts.mt.gov/external/fullcourt/rules/public-access.pdf)) | None; 56 clerk-recorders | 5 county indexes |
| NE | None usable: JUSTICE, Rule 1-806(B) (#26) | Nebraska Deeds Online, 61 of 93 counties: already held | 61 county indexes |
| NV | None: no statewide trial-court case system | None | 4 county indexes |
| NH | None found; large-scale access guideline unreadable (403) | None; nhdeeds.org is a directory | Merrimack index |
| NJ | Civil Judgment and Order Docket extract (#14) | None; 21 county clerks | 3 county indexes |
| NM | None usable: Supreme Court orders bar bulk download | None | Grant, Rio Arriba indexes |
| NY | None confirmed: UCS bulk application unconfirmed; Jud. Law § 212 bars selling tenancy data ([§ 212](https://www.nysenate.gov/legislation/laws/JUD/212)) | None outside NYC | Tax warrants, NYC OATH, ACRIS, 3 county indexes |
| NC | None usable: RPA online per transaction (#8); no civil extract | None | ~10 county indexes |
| ND | Court bulk data (#39) | NDRIN, paid login (#33) | Cass sales file |
| OH | None: OCN closed; per-court Sup.R. 11.15 requests only | None; 88 recorders | 5 county judgment-lien sources; 4 county indexes |
| OK | None usable: OSCN and ODCR, bulk barred (#24) | None (okcountyrecords.com excluded) | 3 county indexes |
| OR | OJCIN (#28) | None; 36 counties | 12 county indexes |
| PA | AOPC MDJ files (#25); Common Pleas county by county | None; 67 recorders | 7 county Common Pleas sources; 6 county indexes |
| RI | None usable: subscription is a portal login, no redistribution ([RI agreement](https://courts.ri.gov/Public-Resources/Documents/Electronic%20Filing/Data_Subscription_Agreement.pdf)) | None; 39 municipal clerks | None |
| SC | None usable: Public Index, robots bar, Rule 610 (#13) | None | 3 county indexes |
| SD | Money-judgment docket (#37) | None; county registers | Lincoln sales file |
| TN | TJIS screening extract, unconfirmed (#17) | None statewide; US Title Search hosts some counties | Shelby index |
| TX | None usable: re:SearchTX internal use only (#10) | TexasFile, automation banned (#1) | 1.51M judgments; 36 county indexes |
| UT | Bulk indexed data by approval (#32) | None | Weekly judgments; 7 county indexes |
| VT | None usable: data only under a dissemination contract, no product | None; ~246 town clerks | Transfer-tax file |
| VA | None usable: OCIS bans automation; aggregated reports strip names | SRA per clerk, automation banned (#5) | County last-sale files |
| WA | Judgment Search, built and held (#34); AOC dissemination (#29) | Digital Archives, 20 counties: already held | 20 archive indexes |
| WV | None usable: magistrate search CAPTCHA and 30-row cap; WVPASS registration | None; 55 county clerks | 41 county indexes |
| WI | WCCA REST (#20) | None; 72 registers | Parcels; transfers |
| WY | None: no remote access exists | None | Fremont index |

## Left out: nameless counts and small lists

Items were left out if they lacked party names or held fewer than 10,000 records over 2016–2025. No court or recorder product was dropped for lacking names. Everything below is a statistic, a de-identified file, a small list or a record type outside the two gaps.

| Left out | Why |
|---|---|
| HMDA loan records, every state | No borrower names; used only as the mortgage yardstick |
| Court caseload statistics: California JBSIS ([CSR 2026](https://courts.ca.gov/system/files/file/csr_2026.pdf)), Texas OCA, Kentucky AOC reports, Massachusetts Rule 3 data | Counts only, no names |
| Colorado CJD 05-01 compiled data; Wyoming data requests ([WJB](https://www.wyocourts.gov/data-requests/)) | Names stripped by rule; Wyoming gives aggregate counts for three months |
| Virginia OES aggregated reports; virginiacourtdata.org | Names removed by statute (§ 16.1-69.54:1(C)) or by the publisher |
| Maryland eviction open data (835,075 rows); New York housing-court judgments republished on S3 | No party names; New York's hashed and CC BY-NC-SA |
| California AG foreclosure-sale list; Washington REET totals | Address, parcel and grantee redacted; totals only |
| Statewide deed and sales files (NJ SR-1A, VT transfer tax, NY ORPTS, CT CAMA, MN eCRV, IN sales disclosures, IL PTAX, WI RETR) | No mortgages or releases; Indiana carries only a yes/no mortgage flag |
| NC civil tax-lien extract, CT criminal bulk, NJ civil filings report, MN central lien system, FL Department of State judgment-lien file | Tax liens, criminal data or filings rather than judgments; Florida's has no count and bulk only through excluded Sunbiz files |
| Small held lists: CT SOTS liens (214 judgments), NJ labor findings (1,725), Oregon sheriff sales, Alaska's civil filings list | Under 10,000 judgments, or filings rather than judgments |

Platforms the owner excluded before this research were not re-checked: publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, Landex, uslandrecords.com, arcountyrecords.com, okcountyrecords.com, CitiSen, Florida's shared-login Sunbiz files, Virginia district courts, Maryland Case Search, bankruptcy email notices and SEC loan files.

## How the research was done, and the access slips it reported

**Six regional researchers covered all 51 jurisdictions on 2026-12-24**: the Midwest (8 states), the Northeast (9), Plains and Mountain (12), the South Atlantic (8 and DC), South Central (8) and the West (5). They only counted. Nobody was contacted, nothing was signed up for or bought, no bulk file was downloaded, and no login, CAPTCHA or bot check was attempted. They read fee schedules, agreements, record layouts, court rules, annual caseload reports, the FFIEC HMDA aggregate API and the Census population table. They built on the repo's 2026-12-07 court-judgment survey and its earlier recorder-law, gap, portal and coverage reports. This report was written from their notes alone ([regional notes](../research_notes/Statewide%20judgment%20and%20mortgage%20sources/)); the writer fetched nothing.

**Most counts are estimates, made four ways.** The usable published counts are Maryland's District Court judgments, Wisconsin's default and uncontested judgments, Pennsylvania's plaintiff judgments, Washington's district defaults and Alaska's judgment-stage dispositions. Texas's OCA tables also count judgments, but no Texas source can be loaded. Every other judgment figure is one of the following:

| Method | Used for |
|---|---|
| Filings × 46%, the national share of civil cases ending in judgment behind the repo's 7.8 million figure | Plains states, Missouri |
| Filings × NCSC's 56% contract and 65% small-claims judgment rates | Indiana |
| The state's population share of 7.8 million | South Atlantic, New York, and the high end of the South Central ranges |
| Another state's rate: Texas's ~8 judgments per 1,000 residents, or Alaska's judgment shares | South Central low ends (Texas rate); Oregon and Hawaii (Alaska shares) |

The 7.8 million is itself 2013 NCSC civil filings × 46% ([US data coverage by item](US%20data%20coverage%20by%20item.md)), so every population-share figure inherits that weakness. Mortgages are HMDA originations for 2018–2025, scaled to 2016–2025 in one of three ways: by 10/8 (Plains, South Central), by 1.212 (South Atlantic, the national ratio of 89.7 million to HMDA's 74.0 million), or by population share (Alaska, Hawaii, California). Releases are 0.78 × mortgages or the national ~7 million a year × the state's HMDA share, which is the same ratio applied two ways. HMDA misses small and private lenders, so these figures are floors for a state's recorded mortgages. They are ceilings for a multi-county index whose county coverage is incomplete, as with TexasFile and MyFloridaCounty.

**Five of the six notes report reads that broke the access rule.** The coordinator issued the rule partway through the task: no browser User-Agent or changed headers, and no page on a host whose robots.txt disallows it, names Claude or ClaudeBot, or answers 5xx. The Midwest, West and South Central notes say their slips came before the rule arrived. The South Atlantic fetch came before that researcher checked robots.txt. The Northeast note gives no timing. The Plains and Mountain note reports no slip.

| Region | What happened | Facts that rest only on it |
|---|---|---|
| Midwest | curl sent a browser User-Agent (`Mozilla/5.0`) on earlier calls. One was the first fetch of Minnesota's bulk-data PDFs from the court's document host (mncourtsdocs), made after mncourts.gov returned a Cloudflare 403; its robots.txt also returned 403 | None. Every document relied on was re-fetched with the default client and returned HTTP 200. All Minnesota facts come from the document host, not from mncourts.gov |
| Northeast | Five pages and PDFs were read on www.jud.ct.gov, whose robots.txt has `User-agent: ClaudeBot` / `Disallow: /` and the same for anthropic-ai (recorded in the 2026-12-07 survey). A browser User-Agent was also set on a few one-off fetches to pacourts.us, mass.gov, nycourts.gov and njcourts.gov; those hosts returned block pages, and no challenge was attempted | Connecticut: the download's contents (addresses only for self-represented parties, prepayment, acknowledgement form, dictionary on request), the $60-an-hour custom-report fee, the criminal-erasure clause, and every CT caseload figure (53,514 filings, 56,135 disposals, 21,254 collections cases added and 18,750 disposed in FY2024–25). The $720-a-year price and daily refresh also appear in a 2023 Pew fact sheet, seen only as a search excerpt. No cited fact came from the browser-User-Agent fetches |
| South Atlantic | The MyFloridaCounty home page was fetched once with WebFetch before its robots.txt (`User-Agent: *` / `Disallow: /`) was read. No browser User-Agent was used anywhere | None. MyFloridaCounty facts come from search excerpts; its participating counties and terms were not read |
| South Central | The TexasFile home page was fetched once with `curl -A "Mozilla/5.0"` to read its link list (its robots.txt has no Disallow). One page was read on hallapproved.com, whose robots.txt names ClaudeBot in an "AI crawlers — explicitly allowed" group with `Allow: /` | TexasFile: none; pricing, terms and coverage map were read with the normal fetcher. Oklahoma: the content of 2014 OK 63 (network-access charges and a $10 per-location fee, with no bulk or extract product) rests only on the hallapproved read |
| West | curl sent `Mozilla/5.0` before the rule. The Hawaii Bureau of Conveyances RecordEASE login page (robots `Disallow: /`) was fetched once | None from the User-Agent: every cited page was re-fetched with the default agent (HTTP 200/206). The RecordEASE read was disregarded. The bureau's account requirement, automation clause, $1-a-page and $1,000-a-month prices come from the earlier recorder sweep and were not re-read this session |

Two of those reads look different under the repo's own rules. The hallapproved page would not break them: the repo's 2026-12-17 ruling makes a robots group that names Claude a bar only where it disallows the paths used ([access-rulings.md](../docs/sources/access-rulings.md)). The Minnesota case raises a separate question that the rulings do not answer. The repo treats a Cloudflare block as a stop, and they do not say whether the same court's separate, unblocked document host may still be read.

Several other facts rest on thin ground without being slips. Some pages were read on hosts whose robots.txt answered 4xx behind a bot wall, which RFC 9309 treats as no restriction and the coordinator's rule did not bar:

| Pages read | Host | Note |
|---|---|---|
| DCA-107 form and FY2025 District Court statistics (MD) | courts.state.md.us | No other copy of the 121,775 count was found; the price is confirmed by a search excerpt of the mdcourts.gov copy |
| RPA pages and sample extract agreement (NC) | nccourts.gov | |
| CaseAccess article (FL) | floridabar.org | |
| Alabama Rule 33, Nebraska Rule 1-806 and Utah Rule 4-202.08 | courtrules.net | Mirror copies |
| Order 2026-30 (KY) | kycourts.gov | |

Other facts come only from search excerpts or older notes:

| Fact | Basis |
|---|---|
| South Dakota's subscription terms and $3,000 history price | The 2026-12-07 read and search excerpts; the site answered 503 on 2026-12-24 |
| Missouri's COR 2 bulk text; Kansas Rule 22 | Search excerpts |
| Tennessee's screening-firm extract; New York's bulk application | Search excerpts |
| MDLandRec's large-portion purchase option; Virginia SRA's free index-only access | Search excerpts |
| Oklahoma's 2009 bulk bar | A blog report plus an excerpt |

## Conclusion

The judgment gap is a procurement decision with a known price, and the mortgage gap is not. Eight published court feeds costing about $48,000 in year one would more than double the lake's state judgments. Three more feeds behind quotes would add nearly as many again, and none of it needs new engineering beyond file loaders that track snapshot lineage for purge clauses. Even buying everything for sale leaves about 85% of the nation's judgments outside reach, because Texas, Florida, Georgia, North Carolina, Ohio and Illinois offer no statewide bulk route. In those states, judgment coverage has to come from county channels: Florida clerks' rolling index feeds, Ohio's Sup.R. 11.15 requests and Texas county extracts like Harris County's. Within what can be bought, the address-bearing files of Minnesota, Wisconsin, New Jersey and South Dakota are worth more per record than larger address-free ones, because only they can produce grade-A matches without a recorded abstract.

Mortgages and releases will not move through purchase at published prices, because no statewide recorded-mortgage file is offered at a published bulk price anywhere. Five systems hold close to a quarter of the decade's mortgages under terms that forbid exactly what the lake does. Their own wording leaves room to negotiate: TexasFile bars redistribution only "without notice to and prior written permission", Hawaii bars automated access only "without our prior written authorization", and Maryland's archive says large-portion users "may purchase". A few negotiated licences, Hawaii's first because its single index carries mortgages, releases and judgment liens together, are therefore the only statewide lever left. Everywhere else, the 4.6% mortgage share rises one county recorder at a time.
