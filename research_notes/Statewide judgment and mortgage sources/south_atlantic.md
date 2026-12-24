# Statewide judgment and mortgage sources: South Atlantic (DE, MD, DC, VA, WV, NC, SC, GA, FL)

Checked 2026-12-24 (UTC) unless a line says otherwise. Counting only: nobody was contacted, nothing was bought or signed up for, no bulk data file was downloaded, no form was submitted and no CAPTCHA, login or bot check was touched. Pages read were fee schedules, terms, forms, statutes, annual reports and aggregate counts (FFIEC HMDA aggregate API, Census population table). Items carried over from the 2026-12-07 survey are cited to it ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)) and were not re-fetched unless stated.

Excluded before research (owner or earlier rulings; not re-researched): publicsearch.us (this is DC's Recorder of Deeds portal), searchiqs.com, Kofile CountyFusion, LandWeb, Virginia district courts, Maryland Case Search, Florida's shared-login Sunbiz files (this covers the Department of State federal-lien and other SFTP files), bankruptcy email notices, SEC loan files.

Access log (robots.txt read with curl's default user agent on 2026-12-24; no browser user agent or changed headers were used for any request):
- **Barred, and fetched once before the check:** `www.myfloridacounty.com` robots.txt is `User-Agent: *` / `Disallow: /`. Its home page was fetched once with WebFetch before this check; nothing from that fetch is relied on below (MyFloridaCounty facts come from search excerpts only), and no further page was fetched.
- **robots.txt unreadable (bot-wall 403 to curl):** `www.courts.state.md.us` (DataDome "Please enable JS"), `www.nccourts.gov` / `nccourts.gov` (CloudFront "Request blocked"), `www.floridabar.org` (Cloudflare "Attention Required"). Pages on these hosts were read with WebFetch before the check: the DCA-107 form and the District Court FY2025 statistics PDF (MD), the RPA extract, online-access and prospective-licensee pages and the sample extract agreement PDF (NC), and the CaseAccess article (Florida Bar). These are 4xx, not 5xx, and none names Claude, but the files could not be read, so each fact from these pages is paired below with a search excerpt where one exists. The 2026-12-07 survey read nccourts.gov's robots.txt (disallows `/search/`, `/search-results`, `/judicial-directory`, `/sites/files/*.pdf`; the pages used here are outside those paths).
- **Not a bar:** `law.lis.virginia.gov` (`User-agent: *` has only `Crawl-delay: 10`; GPTBot is disallowed, Claude is not named); `msa.maryland.gov` (404, no file); `www.gsccca.org` and `account.gsccca.org` (302 to an HTML "page-not-found", i.e. no file; the HTTP 500 robots.txt is on `search.gsccca.org`, which was not fetched); `ffiec.cfpb.gov` (`Disallow:` empty); `www2.census.gov` (bars named crawlers only); `edr.state.fl.us` (404).
- **Blocked, not read:** `mdcourts.gov` pages including `/dashboard/about` (HTTP 403); `courts.state.va.us` and `www.vacourts.gov` SRA page (no response in 30 s; search excerpts used instead).

How counts are made (used in every state section):
- **Mortgages:** FFIEC HMDA originations (action taken = 1, all purposes and lien positions) per state, 2018-2025, read from the HMDA Data Browser aggregate API on 2026-12-24 ([FFIEC API, example query](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=GA&years=2025&actions_taken=1)). HMDA counts loans, not recorded instruments, and misses small and private lenders ([US data coverage notes](/home/user/equity/research_notes/US%20data%20coverage%20by%20item/recorded_documents.md)). 2016-2025 figures are **estimates**: the 2018-2025 state total times 1.212, the national ratio of the lake's 2016-2025 denominator (89.7M) to HMDA 2018-2025 (74.0M) ([US data coverage by item](/home/user/equity/reports/US%20data%20coverage%20by%20item.md); [recorded_documents.md](/home/user/equity/research_notes/US%20data%20coverage%20by%20item/recorded_documents.md)).
- **Releases:** **estimate** only: the lake's national figure of about 7M releases a year ([US data coverage by item](/home/user/equity/reports/US%20data%20coverage%20by%20item.md)) times the state's share of 2018-2025 HMDA originations.
- **Judgments:** **estimate** unless a state figure is cited: the lake's national 7.8M judgments a year (NCSC 2013 civil cases x 46% ending in judgment; weak) ([judgments_liens_courts.md](/home/user/equity/research_notes/US%20data%20coverage%20by%20item/judgments_liens_courts.md)) times the state's share of the Census Vintage 2025 population (US 341,784,857) ([Census NST-EST2025-ALLDATA](https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv)). Maryland is the one state with an official judgment count (below); the population estimate for Maryland (143k) is close to its District Court figure alone (121,775), a rough sanity check.

## Which jurisdictions have a statewide judgment source and a statewide mortgage/release source, how many records, which years?

### Takeaway
No jurisdiction in the region publishes a free statewide bulk file of named judgments or of recorded mortgages and releases. Only one statewide product is an actual **bulk file**: Maryland District Court civil judgments and satisfactions (DCA-107: $2,775 initial with 12 years of open judgments, then $500 a month; about 122,000 judgments a year, official FY2025). Every other statewide system (Georgia GSCCCA, Maryland MDLandRec, Virginia Secure Remote Access, North Carolina RPA online access, Florida's new CaseAccess and MyFloridaCounty) is a login, paid or robots-barred **search screen**, and every one whose terms could be read forbids robots, scripts, compiling or redistribution. DE, DC, WV and SC have no statewide source of either kind that carries names and allows use.

### Cited Findings

#### Population, mortgage and judgment denominators (gap context)

| State | Pop. 2025 | HMDA originations 2018-2025 (official) | 2025 | Mortgages 2016-2025 (est.) | Releases/yr (est.) | Judgments/yr (est., population share) |
|---|---:|---:|---:|---:|---:|---:|
| FL | 23,462,518 | 5,190,180 | 491,046 | 6.29M | ~491k | ~535k |
| GA | 11,302,748 | 2,469,628 | 242,931 | 2.99M | ~234k | ~258k |
| NC | 11,197,968 | 2,758,777 | 281,159 | 3.34M | ~261k | ~256k |
| VA | 8,880,107 | 2,210,554 | 203,054 | 2.68M | ~209k | ~203k |
| MD | 6,265,347 | 1,474,473 | 126,664 | 1.79M | ~139k | ~143k (official District Court alone: 121,775 in FY2025) |
| SC | 5,570,274 | 1,335,127 | 143,083 | 1.62M | ~126k | ~127k |
| WV | 1,766,147 | 273,263 | 29,629 | 331k | ~26k | ~40k |
| DE | 1,059,952 | 270,357 | 27,033 | 328k | ~26k | ~24k |
| DC | 693,645 | 139,531 | 9,300 | 169k | ~13k | ~16k |
| **Region** | 70,198,706 (20.5% of US) | **16,121,890** (21.8% of US 2018-2025) | 1,553,899 | **~19.5M** | ~1.5M | **~1.6M** |

Sources: HMDA per-state counts from the [FFIEC Data Browser API](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=GA&years=2025&actions_taken=1) (one query per state and year, 2026-12-24); population from [Census NST-EST2025-ALLDATA](https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv); Maryland judgments from the [District Court FY2025 statistics](https://www.courts.state.md.us/sites/default/files/import/district/statistics/Fiscal_2025.pdf). Year-by-year HMDA, 2018 to 2025: FL 539,628 / 626,064 / 909,821 / 1,029,543 / 651,681 / 465,946 / 476,451 / 491,046; GA 255,176 / 302,485 / 454,021 / 485,934 / 291,616 / 209,723 / 227,742 / 242,931; NC 267,927 / 323,845 / 496,208 / 546,594 / 341,846 / 244,408 / 256,790 / 281,159; VA 211,536 / 268,299 / 472,018 / 473,505 / 238,380 / 160,655 / 183,107 / 203,054; MD 144,305 / 180,768 / 314,319 / 330,508 / 157,726 / 103,198 / 116,985 / 126,664; SC 131,865 / 157,491 / 240,188 / 258,061 / 159,385 / 117,572 / 127,482 / 143,083; WV 30,608 / 32,927 / 43,954 / 49,618 / 33,815 / 25,564 / 27,148 / 29,629; DE 26,020 / 31,599 / 50,971 / 56,996 / 31,543 / 21,889 / 24,306 / 27,033; DC 15,397 / 19,286 / 32,504 / 31,729 / 14,293 / 8,616 / 8,406 / 9,300 ([FFIEC API](https://ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?states=FL&years=2021&actions_taken=1)).

What the lake already holds for these states (gap side): state or local court judgments only in FL (8 sources, 78,049 judgments as of the 2026-12-09 refresh); DC, DE, GA, MD, NC, SC, VA and WV have none ([judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md)). Recorder indexes are county-level only: FL 15 counties, NC about 10, WV 41, SC 3 (Greenwood, Horry, Pickens), DE Sussex; MD has SDAT transfers; GA has none ([docs/gaps.md](/home/user/equity/docs/gaps.md); [config/recorders/](/home/user/equity/config/recorders/)). No source id in [config/sources.yaml](/home/user/equity/config/sources.yaml) is a statewide judgment or recorded-mortgage source for any of the nine; the only `*.statewide.*` ids are parcels plus `wv.statewide.delinquent`.

#### MD: Maryland
Gap: judgments (none held), mortgages (only SDAT sale-time amounts), releases (none).

**MD-1. District Court of Maryland civil judgment and satisfaction data (form DCA-107)**
- Source: Maryland Judiciary, District Court Headquarters: "civil judgments and satisfactions recorded and indexed in the District Court of Maryland on a subscription basis" ([DCA-107 Rev. 10/2020, full text read; host robots unreadable](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)).
- Access: **bulk file**. The 12-year initial report is sent as a ShareFile link (two downloads allowed in the week it is sent); updates are "emailed each week in a text format" ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)).
- Records: the initial report "includes only open and renewed judgments (not yet satisfied)" from "the past twelve (12) years"; weekly updates carry "judgments and satisfactions, as well as deleted, stricken, vacated, and renewed judgments" ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)). Official volume, FY2025 (Jul 2024 to Jun 2025), District Court statewide: 223,137 civil cases filed; 121,775 judgments (114,585 uncontested, 7,190 after trial); 10,371 renewed judgments; 44,457 satisfied judgments; 36,084 liens to circuit court; case types counted are tort, contract, confessed judgment, replevin and detinue, and "There is a judgment for each complaint in a case" ([District Court FY2025 statistics; host robots unreadable, no other copy found](https://www.courts.state.md.us/sites/default/files/import/district/statistics/Fiscal_2025.pdf)). FY2025 contract filings: large claims 28,451; small claims 48,573; consumer debt (original creditor) 19,788 large and 20,906 small; consumer debt (assigned) 10,491 large and 78,948 small; tort 12,484 large and 2,027 small; confessed judgment 571 ([same](https://www.courts.state.md.us/sites/default/files/import/district/statistics/Fiscal_2025.pdf)). **Estimate** of the initial file: about 0.9M open or renewed judgments (12 x ~122k entered, less about a third satisfied at FY2025 rates). Years: rolling 12 years.
- Names: the form lists no fields. Not confirmed (see Gaps). Addresses: not stated. Not confirmed.
- Price: "$2,775" prepaid initial purchase (includes "the first monthly update"), then "$500 per month", paid one month ahead; initial data must be bought by "all new and lapsing customers"; the initial run is compiled quarterly (January, April, July, October), payment due by the first of the preceding month ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)). A search summary of the newer Rev. 10/2023 copy on mdcourts.gov gives the same $2,775 for "the past twelve years of District Court civil judgments and the first monthly update" and $500 a month ([mdcourts.gov DCA-107, search excerpt](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf)). First-year cost: $2,775 + 11 x $500 = **$8,275**. Re-check of the earlier quote: **unchanged**.
- Terms: "The data will not be altered to suit a subscriber's specific needs"; the Judiciary may change or end the arrangement on 30 days' notice; the arrangement "is subject to all applicable federal and State law, including the Maryland Rules of Procedure, Title 16" ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)). The form has no automation, resale, commercial-use or FCRA clause. Title 16 bulk-data rules were not read (mdcourts.gov 403).
- Already held? **No** (logged as a paid owner decision in [blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md) and [judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md)).
- URL and date: https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf, read 2026-12-24.

**MD-2. MDLandRec (Maryland State Archives statewide land records, all 24 jurisdictions)**
- Gap: mortgages (deeds of trust) and releases.
- Access: login account; **search screen and page images only**; no bulk product found.
- Records: no count published. **Estimate** from HMDA: 1,474,473 originations 2018-2025, ~1.79M 2016-2025; ~139k releases a year.
- Names: grantor/grantee index (not re-verified; login). Addresses: not confirmed.
- Price: "$0.20 to view or download each land record page that is under 100 years old"; subscription tiers "starting at 7,500 credits to view/download per monthly cycle for $500" (search excerpts of MSA pages) ([MSA MDLandRec FAQ, search excerpt](https://www.msa.maryland.gov/msa/main/html/landrecinfo.html)).
- Terms (fetched): AUP s. 2.1 covers "running 'scripts' or using robots or other automated means to query, capture or download from the systems"; s. 2.5: "Users are prohibited from selling, distributing, exchanging, transferring, posting online, or sharing on third-party sites ... any images or data obtained from the Maryland State Archives website and its affiliated sites, including landrec.msa.maryland.gov" ([MSA AUP](https://msa.maryland.gov/msa/main/html/aup.html)). A search excerpt adds "the use of MdLandRec.net accounts for high volume downloads is specifically prohibited" and that researchers needing large portions "may purchase", with data-download questions to the MSA help desk ([MSA AUP, search excerpt](https://msa.maryland.gov/msa/intromsa/html/acceptable.html)).
- Already held? **No.** Partly held: `md.sdat.transfers_1..3` read SDAT `ed4q-f8tm`, giving the mortgage SDAT lists with each of the last three transfers, "a fact of the sale, not a recorded mortgage"; no releases ([md.sdat.transfers_1.yaml](/home/user/equity/config/liens/md.sdat.transfers_1.yaml)).
- URL and date: https://msa.maryland.gov/msa/main/html/aup.html, read 2026-12-24.

#### GA: Georgia
Gap: judgments (none held), mortgages (none held; 3 county last-sale files only), releases (none).

**GA-1. GSCCCA statewide indexes (Real Estate/Deed index, which holds security deeds and cancellations; Lien index, which holds fi.fa.s and other liens)**
- Access: **paid subscription, search screen only**. No bulk or data-purchase product for real estate or liens appears on the GSCCCA pages read (Premium Search, Service Descriptions, Lien Index, Terms) ([Premium Search](https://www.gsccca.org/learn/premium-search); [Service Descriptions](https://account.gsccca.org/ServiceDescriptions.asp)). The only bulk price list found is for the UCC index (third-party copy of a 2018 form) ([Justia form, search result](https://forms.justia.com/georgia/secretary-of-state/uniform-commercial-code/subscription-agreement-for-purchase-of-bulk-data-21602.html)).
- Records and years: Deed index "property transactions from all counties since January 1, 1999"; Lien index "liens filed under Code Section 44-2-2, beginning January 1, 2004" ([Service Descriptions](https://account.gsccca.org/ServiceDescriptions.asp)); lien dockets hold liens "on land or personal property (other than Uniform Commercial Code transactions)", searchable "statewide", with "names of the parties to the instrument" and property location ([Lien Index](https://gsccca.org/learn/search-systems/lien-index)). The 1989-1987 historical deed project added "more than 3.2 million deed records" ([GSCCCA 2025-2026 report](https://www.gsccca.org/docs/default-document-library/2025-2026_accomplishments.pdf?sfvrsn=b23bb51e_1)). Only page-image counts are published: FY2026 images added were deeds 16,292,205 (total 314,507,218), liens 2,574,564 (total 30,382,076), PT-61s 405,454, UCCs 392,354; "More than 1.9 million real estate documents were electronically filed in FY 2026", and all 159 counties accept eRecording ([2025-2026 report](https://www.gsccca.org/docs/default-document-library/2025-2026_accomplishments.pdf?sfvrsn=b23bb51e_1)). **Estimates**: security deeds ~2.47M 2018-2025 (HMDA), ~3.0M 2016-2025; cancellations ~234k a year; judgments entered ~258k a year (population share), of which only those recorded as liens reach the index (share unknown).
- Names: yes. Addresses: party addresses not mentioned; property location is ([Lien Index](https://gsccca.org/learn/search-systems/lien-index)).
- Price: "$29.95 monthly per user for unlimited use" (Premium) plus "$0.50 for each page printed" ([Premium Search](https://www.gsccca.org/learn/premium-search)); Regular $14.95 a month and single use $5.00 for 4 hours ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)). Monthly subscribers at 6/30/26: 22,711 (14,779 regular, 7,932 premium) ([2025-2026 report](https://www.gsccca.org/docs/default-document-library/2025-2026_accomplishments.pdf?sfvrsn=b23bb51e_1)).
- Terms (fetched): bars "unauthorized use of any robot, spider or other automated device on the site"; no materials "may be compiled, bundled, grouped, reproduced, shared, transmitted, transcribed, stored in a retrieval system"; "No user or any other party is permitted to sell, share, transfer, loan, license or market the materials"; image access "other than by printing is strictly prohibited", including "screen scraping software"; "GSCCCA is not permitted to provide these images to third parties" and image buyers are sent to the county clerk ([GSCCCA Terms of Use](https://www.gsccca.org/terms-of-use)). `search.gsccca.org/robots.txt` answered HTTP 500 on 2026-12-17 ([vendor_platforms.md](/home/user/equity/research_notes/Lookup%20portals%20to%20bulk%20data/vendor_platforms.md)); that host was not fetched here.
- Already held? **No.**
- URL and date: https://www.gsccca.org/terms-of-use and https://account.gsccca.org/ServiceDescriptions.asp, read 2026-12-24.

#### NC: North Carolina
Gap: judgments (none held), mortgages and releases (about 10 county recorder indexes held).

**NC-1. NCAOC Remote Public Access (RPA) online access (statewide civil and criminal index)**
- Access: licensed **online access, billed per screen transaction**, not a file. "NCAOC offers online remote access to both criminal and civil information from all 100 North Carolina counties" ([RPA prospective licensees; host robots unreadable](https://nccourts.gov/services/remote-public-access-program/rpa-prospective-licensees-and-access-options)); the online-access page names tax liens and judgments among examples, and "each new task (pressing Enter, PA1/PA2/PA3, F1-F12, or Clear) counts as one transaction" ([RPA online access](https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access)). A search excerpt of an NCAOC page lists "Criminal records, Infractions, Tax liens, Judgments" as examples of available data, and says NCAOC is moving from the mainframe RPA Legacy system to RPA Cloud (Enterprise Justice), so until all 100 counties move, licensees must use two databases for statewide results ([RPA extract access, search excerpt](https://www.nccourts.gov/services/rpa-extract-access)).
- Records: none published. **Estimate** ~256k judgments a year (population share). Years: not stated.
- Names / addresses: not stated on the pages read.
- Price: "$495.00 one-time" setup (two user and two admin IDs), "$70.00" per added user ID, "$0.39" per transaction, billed monthly ([RPA online access](https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access)).
- Terms: the online agreement was not read. Portal-level terms: NC Judicial Branch web material is "for the noncommercial use of the general public" ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).
- Already held? **No.**
- URL and date: https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access, read 2026-12-24.

**NC-2. NCAOC RPA extracts (bulk files): no civil judgment extract**
- Current list: Criminal Historical Demographic $1,948; Criminal Daily Demographic $312/month; Criminal Calendar Offense $478/month; Criminal New Case $457/month; **Civil Historical Tax Liens $2,355; Civil Weekly Tax Liens $365/month**; "$5,000 performance bond"; "$495 setup fee ... if a historical extract is not purchased" ([RPA extract access](https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access)). The same prices, bond and setup fee appear in search excerpts of NCAOC pages ([RPA extract access, search excerpt](https://www.nccourts.gov/services/rpa-extract-access)). The 2016 sample agreement's fee table also listed "VCAP Weekly Evictions $366/month" and "VCAP Historical Evictions $2,839", now absent from the page ([Sample extract agreement, Attachment A, "Effective October 1, 2010", last modified 9/16/16](https://www.nccourts.gov/assets/inline-files/Sample-extract-agreement.pdf)).
- Terms (sample agreement, read in full): made "pursuant to North Carolina General Statute §7A-109(d)"; licensees must apply new, updated or deleted records "within twenty-four (24) hours" of each extract, with liquidated damages for breaches; licensees may have customers but must impose the same update duties and may not bar customers from naming the licensee as source; output must carry a "current only through [date]" notice ([Sample extract agreement](https://www.nccourts.gov/assets/inline-files/Sample-extract-agreement.pdf)). It is a reseller licence with update duties.
- Records: no count published. The prior survey says the civil tax-lien extract is federal tax liens (IRSL issue code) only ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)); not re-verified.
- Already held? No. Not a judgment or mortgage source; listed for completeness.

#### FL: Florida
Gap: judgments (78,049 held from 8 county sources), mortgages and releases (15 county recorder indexes held).

**FL-1. CaseAccess (Florida Courts E-Filing Authority and Florida Court Clerks & Comptrollers, built on CCIS), launched October 2026**
- Access: **paid subscription, search screen**, behind an E-Filing Portal account. "Florida attorneys, legal professionals, and public researchers can now search case information from all 67 Florida counties"; "Daily updates to case information"; "Users are not purchasing or acquiring ownership of public court information"; it "is not the official court record" ([Florida Bar News, 2026-10-12; host robots unreadable](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/)). Search excerpts of the same article give the same price, the 67-county scope, the portal-account requirement and that CaseAccess "is a research tool and is not the official court record" ([Florida Bar News, search excerpt](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/)). CCIS is the clerks' statewide case data hub for all 67 counties, long limited to government users ([Florida Bar News, search excerpt](https://www.floridabar.org/the-florida-bar-news/court-clerks-push-for-funding-as-ccis-expansion-nears/)).
- Records: none published. **Estimate** ~535k judgments a year statewide (population share); years held not stated.
- Names / addresses: not stated.
- Price: "$20 per month or $200 per year" ([Florida Bar News](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/)).
- Terms: CaseAccess terms of use not found. Florida's court access standards allow "only authorized automated search programs, to be used solely on the indices" and require a "written notarized agreement" for commercial bulk ([AOSC24-65, via Lookup portals report](/home/user/equity/reports/Lookup%20portals%20to%20bulk%20data.md)).
- Already held? **No** (8 county court sources only).
- URL and date: https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/, read 2026-12-24.

**FL-2. MyFloridaCounty.com Official Records search (FCCC, multi-county)**
- Access: **search screen**; robots.txt `User-Agent: *` / `Disallow: /` (read 2026-12-24), so automated use is barred. Search excerpts: the Florida Court Clerks & Comptrollers jointly operate MyFloridaCounty.com Official Records Search, and "Searches may be made by specific county, judicial circuit, region or statewide" ([City of Tampa page, search excerpt](https://www.tampa.gov/service/statewide-official-records-state-florida)); an aggregator says searching is free and lists some participating counties, but it is a scraped backup with errors ([SearchSystems, search excerpt](https://www.searchsystems.net/us/fl)).
- Records: none published. **Estimate**: FL mortgages 5,190,180 (HMDA 2018-2025), ~6.29M 2016-2025; ~491k releases a year; plus recorded judgments. Participating counties not confirmed.
- Names: official-records index (not verified). Addresses: not confirmed. Price: free search per aggregator (unverified). Terms: not read.
- Already held? **No.**

**FL-3. Department of State Judgment Lien File (personal property, ss. 55.201-55.209)**
- The Department must give each judgment lien certificate a unique file number and keep the file "in a database accessible to the public via the Internet" (s. 55.203, 2018 text, search excerpt) ([Fla. Stat. 55.203](https://www.flsenate.gov/Laws/Statutes/2018/55.203)). Online search only; the free Sunbiz downloads do not include it, and Sunbiz SFTP is excluded ([judgment-sources.md](/home/user/equity/docs/sources/judgment-sources.md)). No count found. Not ranked.

#### VA: Virginia
Gap: judgments (none held), mortgages and releases (no recorder index held; county last-sale files only).

**VA-1. Secure Remote Access (SRA) to circuit court land records (statewide OES-hosted system, per-clerk subscriptions)**
- Access: **paid subscription, search screen and images**, per locality. "Access to view images is limited to subscribers authorized by individual Clerks of Court. Please contact the local individual Circuit Court Clerk's office(s) to obtain a subscription"; "Clerks' offices who have enabled free index only access will display as 'Available' and provide the ability to search land records indexes without logging in to SRA or having an active subscription" (search excerpts; the page did not answer on 2026-12-24) ([SRA home, search excerpt](https://courts.state.va.us/online/sra/home)). Some clerks use their own vendor instead, e.g. Henrico's land records are "maintained by a service provider, Logan Systems" ([Henrico, search excerpt](https://henrico.gov/services/view-circuit-court-online-records/)).
- Records: none published. **Estimate**: deeds of trust 2,210,554 (HMDA 2018-2025), ~2.68M 2016-2025; ~209k releases a year. How many of the 120 circuit clerks are on SRA, and how many offer free index access, was not confirmed.
- Names: land-records index. Addresses: not confirmed.
- Price: set by each clerk; a clerk may charge for secure remote access and must enter into an agreement with each authorized person (Va. Code 17.1-276, search excerpt) ([§ 17.1-276](https://law.lis.virginia.gov/vacode/17.1-276/)); earlier note: up to $2 a transaction plus image fees ([Recorder data records laws by state](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)).
- Terms: Va. Code § 17.1-294(D) bars data obtained by secure remote access from being "sold or posted on any other website or in any way redistributed to any third party", while allowing use in a subscriber's product for a third party if it is not made available to the general public and safeguards are kept ([§ 17.1-294, fetched](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-294/)). OES subscriber help: "Automation applications used to operate any part of the system are prohibited and violate the Terms and Conditions of Use" ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).
- Already held? **No.**
- Judgments in VA: no statewide named source. OCIS 2.0 terms ban "any form or automated scripting" and data mining; OES aggregated reports "shall not include the name" of any party (Va. Code § 16.1-69.54:1(C)); district courts are excluded ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).

#### DC: District of Columbia
Gap: judgments (none held), mortgages and releases (sales file only).
- **Judgments: DC Courts data request (Strategic Management Division)**: "Public (non-government): Use Form A", at least 2 weeks' review, and a Data Use Agreement to "Use the data only for the project you described; Keep the data private"; DC Courts are "not subject to federal or local Freedom of Information Act requests" ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)). Access: records request. Records: **estimate** ~16k judgments a year. Names: depends on the request. Price: not stated. Already held: no.
- **Mortgages: Recorder of Deeds (OTR)**: the official repository of DC land records, index and images from August 1921, served on washington.dc.publicsearch.us (excluded platform); filings include deeds, mortgages, liens and judgments (search excerpts) ([OTR ROD FAQs, search excerpt](https://otr.cfo.dc.gov/page/rod-faqs); [OTR document images, search excerpt](https://otr.cfo.dc.gov/ar/service/recorder-deeds-document-images)). No recorded-documents dataset on opendata.dc.gov turned up in search. HMDA: 139,531 originations 2018-2025. Already held: `dc.otr.property_sales` (sales only) ([docs/gaps.md](/home/user/equity/docs/gaps.md)).

#### DE: Delaware
Gap: judgments (none held), mortgages and releases (Sussex recorder index only).
- **Judgments**: CourtConnect judgment search (Superior Court, CCP, JP civil) needs a surname, and its disclaimer says "Any commercial use of data obtained through the use of this site is strictly prohibited" ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)). No Judiciary bulk-data or data-sale policy was found; access policies were consolidated by Directive 187 into the Judicial Branch Operating Procedures (search excerpt) ([Administrative Directives, search excerpt](https://courts.delaware.gov/supreme/admdir.aspx)). Records: **estimate** ~24k a year.
- **Mortgages**: three county Recorders of Deeds, no statewide system; Sussex already held (`de.sussex.recorder_index`) ([config/sources.yaml](/home/user/equity/config/sources.yaml)). DE FOIA is citizens-only ([Recorder data records laws by state](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)). HMDA: 270,357 originations 2018-2025.

#### WV: West Virginia
Gap: judgments (none held), mortgages and releases (41 county recorder indexes held).
- **Judgments**: the statewide magistrate court search has a "CaptchaEntry" gate and a 30-record cap; WVPASS (circuit courts since 1999) needs registration (free) ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)). No bulk program found. **Estimate** ~40k a year.
- **Mortgages**: no statewide land-records system; county clerks only; 41 counties held ([config/recorders/](/home/user/equity/config/recorders/)). HMDA: 273,263 originations 2018-2025.

#### SC: South Carolina
Gap: judgments (none held), mortgages and releases (3 county recorder indexes held).
- **Judgments**: the statewide Public Index answers HTTP 406, sccourts.org robots.txt is `Disallow: /`, Court Administration bans scraping, and SCACR Rule 610 says the Department "shall not provide bulk distribution of or compiled information from judicial records where those records are sought for any commercial purpose" ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)). **Estimate** ~127k a year. S.C. Code § 30-2-50 makes commercial solicitation with public-records personal information a crime ([Recorder data records laws by state](/home/user/equity/reports/Recorder%20data%20records%20laws%20by%20state.md)).
- **Mortgages**: no statewide system; county registers only. HMDA: 1,335,127 originations 2018-2025.

### Inferences
- Statewide judgment source exists, as a product or system, in **MD** (bulk, paid), **GA** (lien index, search only), **NC** (RPA online, per transaction), **FL** (CaseAccess, search only) and **DC** (request with DUA). None in DE, VA (named), WV or SC.
- Statewide mortgage/release source exists as a system in **GA** (GSCCCA), **MD** (MDLandRec), **VA** (SRA, per clerk) and **FL** (MyFloridaCounty, robots-barred, coverage unconfirmed). None in DC (excluded platform), DE, WV, NC or SC. None is a bulk file, and every one whose terms or robots could be read bars automation.
- Under the repo's own rules (adapters never log in or pay; plain HTTP only; automation bans and robots disallows are bars), only MD DCA-107 could become a source, as a paid purchase delivered as files. The rest are Out unless the owner buys or negotiates written bulk terms.
- The DCA-107 initial file is open judgments only, so judgments satisfied before the purchase are missing; the weekly updates close that gap going forward.

### Gaps
- DCA-107 field layout (names, addresses, amounts, creditor, case number) is not on the form; mdcourts.gov returns 403 to this client. A file layout would be needed before buying.
- GSCCCA document counts (not page images) and whether GSCCCA would sell or license the real-estate or lien index in bulk: no published product. A request to GSCCCA as a public authority under O.C.G.A. 50-18-71 was not tested (no contact allowed).
- CaseAccess terms, which case types and years CCIS holds, and whether party names and judgment events are shown: not found.
- How many Virginia circuit clerks are on SRA and which give free index access: the Virginia courts sites did not answer on 2026-12-24.
- MyFloridaCounty participating counties and terms: not read (robots `Disallow: /`).
- Per-state counts of mortgages and releases already in the lake (county recorder indexes in FL, NC, WV, SC, DE): not measured (the search index was not pulled).
- Official judgment counts for states other than MD were not found this session. Florida's EDR Article V packet gives only foreclosure filings (forecast 43,136 for FY2025-26) ([EDR Article V, Dec 2025](https://edr.state.fl.us/Content/conferences/articleV/archives/251215articleV.pdf)); population-share estimates stand in.
- Pages that could not be read for access reasons: mdcourts.gov (403, including the dashboard data-export notes); courts.state.va.us and vacourts.gov SRA page (no response); MyFloridaCounty.com beyond its home page (robots `Disallow: /`); robots.txt of www.courts.state.md.us, nccourts.gov and www.floridabar.org (bot-wall 403s).

## Names and addresses present?

### Takeaway
Every statewide system found indexes party names, but no page read confirms party addresses, and Maryland's bulk form lists no fields at all.

### Cited Findings
- GSCCCA lien results show "names of the parties to the instrument" and property location; addresses are not mentioned ([Lien Index](https://gsccca.org/learn/search-systems/lien-index)).
- DCA-107 describes "civil judgments and satisfactions recorded and indexed" with no field list ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf)).
- NC criminal extracts carry defendant name, race, sex and date of birth; civil extract fields are not described ([Sample extract agreement](https://www.nccourts.gov/assets/inline-files/Sample-extract-agreement.pdf)).
- Virginia OES aggregated reports must exclude names (§ 16.1-69.54:1(C)), and virginiacourtdata.org removes names ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md); [Republished court judgment datasets](/home/user/equity/reports/Republished%20court%20judgment%20datasets.md)).
- Maryland's eviction open data (`mvqb-b4hf`, 835,075 rows) has no party names ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).

### Inferences
- Judgment-index products normally carry debtor names; whether DCA-107 also carries debtor addresses decides how well it matches to parcel owners (grade A needs same name and same address).

### Gaps
- Field-level confirmation for DCA-107, CaseAccess, RPA online access and MDLandRec.

## Price and terms (automation, resale, commercial use); is anything already a free bulk download?

### Takeaway
Nothing in the region is a free bulk download of named judgments or recorded mortgages. Paid options run from $200 a year (FL CaseAccess, search only) to $8,275 in the first year (MD DCA-107, the only file product). Terms bar robots and redistribution at GSCCCA, MDLandRec and Virginia SRA; MyFloridaCounty's robots.txt disallows everything; NC's licence is a reseller licence with 24-hour update duties.

### Cited Findings
- MD DCA-107: $2,775, then $500 a month; no automation or resale clause on the form; subject to Maryland Rules Title 16 ([DCA-107](https://www.courts.state.md.us/sites/default/files/import/district/forms/acct/dca107.pdf); [mdcourts.gov copy, search excerpt](https://mdcourts.gov/sites/default/files/court-forms/district/forms/acct/dca107.pdf/dca107.pdf)).
- GSCCCA: $29.95 a month plus $0.50 a page; robots, compiling and selling or sharing banned ([Premium Search](https://www.gsccca.org/learn/premium-search); [Terms](https://www.gsccca.org/terms-of-use)).
- MDLandRec: $0.20 a page or $500 a month for 7,500 credits (search excerpt); scripts and redistribution banned ([MSA AUP](https://msa.maryland.gov/msa/main/html/aup.html); [MSA FAQ, search excerpt](https://www.msa.maryland.gov/msa/main/html/landrecinfo.html)).
- VA SRA: clerk-set fees; statute bars sale, posting or redistribution to third parties except inside non-public products; OES bars automation ([§ 17.1-294](https://law.lis.virginia.gov/vacode/title17.1/chapter2/section17.1-294/); [south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).
- NC RPA online: $495 setup, $0.39 a transaction ([RPA online access](https://www.nccourts.gov/services/remote-public-access-program/rpa-online-access)); extracts need a $5,000 bond ([RPA extract access](https://www.nccourts.gov/services/remote-public-access-program/rpa-extract-access)).
- FL CaseAccess: $20 a month or $200 a year; terms not found ([Florida Bar News](https://www.floridabar.org/the-florida-bar-news/new-service-offers-statewide-case-search-through-e-filing-portal/)).
- SC Rule 610 bars commercial bulk; DE CourtConnect bans commercial use; DC data requests need a project-limited, keep-private DUA ([south_atlantic.md, 2026-12-07](/home/user/equity/research_notes/Court%20judgment%20survey/south_atlantic.md)).
- The only free statewide file with mortgage dollars, MD SDAT `ed4q-f8tm` ("Public Domain"), is already loaded and gives sale-time mortgage amounts, not recorded mortgages or releases ([md.sdat.transfers_1.yaml](/home/user/equity/config/liens/md.sdat.transfers_1.yaml)).

### Inferences
- No FCRA or no-solicitation clause was found in the documents read, but SC § 30-2-50 (commercial solicitation) applies by statute whatever the source.
- Internal use by a judgment buyer plausibly fits Virginia § 17.1-294(D)'s non-public-product exception, but the OES automation ban still blocks ingestion.

### Gaps
- Maryland Rules Title 16 bulk-data provisions, NC online-access agreement terms and CaseAccess terms were not read.

## Is it already in the repo?

### Takeaway
None of the statewide sources is held. The repo holds county-level recorder indexes in FL, NC, WV, SC and DE, eight Florida county court sources, and Maryland SDAT sale-time mortgage amounts.

### Cited Findings
- No state or local judgment source for DC, DE, GA, MD, NC, SC, VA or WV; FL has 8 sources with 78,049 judgments ([judgment_coverage.md](/home/user/equity/docs/judgment_coverage.md)).
- Statewide ids for these states are parcels plus `wv.statewide.delinquent` ([config/sources.yaml](/home/user/equity/config/sources.yaml)); recorder configs exist for FL, NC, SC and WV counties only ([config/recorders/](/home/user/equity/config/recorders/)).
- MD SDAT transfers are held as `md.sdat.transfers_1..3` ([md.sdat.transfers_1.yaml](/home/user/equity/config/liens/md.sdat.transfers_1.yaml)); MD District Court ($2,775) and GSCCCA are logged as paid owner decisions ([blocked-alternatives.md](/home/user/equity/docs/sources/blocked-alternatives.md)).

### Inferences
- "Already held" applies only to the partial items above; every statewide product in the ranking would be new.

### Gaps
- Mortgage and release counts already in the lake for these states (not measured).

## Region ranking by records gained

### Takeaway
By raw records, Florida's statewide systems lead (mortgages and judgments each over 0.5M a year), then GSCCCA, Virginia SRA and NC RPA. By records that could actually be loaded under the repo's rules, **MD DCA-107 is the only candidate**: about 0.9M open judgments up front (estimate) plus about 122k judgments and 44k satisfactions a year (official), for $8,275 in year one.

### Cited Findings
Ranked by estimated records gained over 2016-2025 (estimates except where marked official; sources in the state sections):

| Rank | Source | State | Kind | Records gained (est.) | Per year | Years | Names / addr. | Access | Price | Automation / resale | Held? |
|---|---|---|---|---:|---:|---|---|---|---|---|---|
| 1 | MyFloridaCounty.com OR search | FL | mortgages, releases, recorded judgments | ~6.3M mortgages + releases | ~649k mortgages; ~491k releases | not stated | yes / ? | search screen | free (unverified) | robots `Disallow: /` (Out) | no (15 counties held) |
| 2 | CaseAccess (CCIS) | FL | judgments | ~5.4M if 10 years are held | ~535k | not stated | ? / ? | paid subscription, login | $200/yr | terms not found; AOSC24-65 needs authorization | no (8 county sources held) |
| 3 | GSCCCA Deed and Lien indexes | GA | security deeds, cancellations, judgment liens | ~3.0M security deeds + up to ~2.6M judgments + releases | ~309k mortgages; ~258k judgments | deeds 1999-, liens 2004- | yes / no | paid subscription, search | $29.95/mo + $0.50/page | robots, compiling, resale banned | no |
| 4 | Virginia SRA land records | VA | deeds of trust, releases | ~2.7M | ~276k mortgages; ~209k releases | not stated | yes / ? | per-clerk subscription, search | clerk-set | statute bars redistribution; automation banned | no |
| 5 | NC RPA online access | NC | judgments, tax liens | ~2.6M | ~256k | not stated | ? / ? | licensed per-transaction screen | $495 + $0.39/transaction | agreement unread; portal noncommercial | no |
| 6 | MDLandRec | MD | deeds of trust, releases | ~1.8M | ~184k mortgages; ~139k releases | not stated | yes / ? | login, search and images | $0.20/page or $500/mo | scripts and redistribution banned | no (SDAT sale-time amounts held) |
| 7 | **MD District Court DCA-107** | MD | judgments, satisfactions, renewals | ~0.9M open (est.) + ~122k/yr | **121,775 judgments, 44,457 satisfactions, 10,371 renewals (official, FY2025)** | rolling 12 years | not stated | **bulk file**, weekly text updates | $2,775 + $500/mo ($8,275 year 1) | no clause on form; Title 16 applies | no |
| 8 | DC Courts data request | DC | judgments | ~160k | ~16k | per request | per request | records request + DUA | not stated | project-only, keep private | no |

### Inferences
- Region-wide gap: about 1.6M state judgments a year and about 19.5M mortgages 2016-2025 (estimates); the lake holds no state judgments outside FL and only county recorder slices.
- Buying DCA-107 would take Maryland from 0 to roughly a million named District Court judgments, the largest addition possible in the region under current rules. It does not cover Maryland circuit court judgments.
- GSCCCA is the one contract that would cover a whole state's mortgages, releases and judgment liens, but its terms forbid the automated, compiled use the lake needs; only a negotiated bulk licence (none advertised) would change that.

### Gaps
- All "records gained" figures except Maryland's FY2025 counts are estimates; none of these systems publishes a record count.

### Left out (fewer than 10,000 records, no party names, or barred)
- Florida Department of State Judgment Lien File: search only; bulk only through excluded Sunbiz SFTP; count unknown.
- NC RPA civil tax-lien extract ($2,355 + $365/month): not judgments or mortgages (federal tax liens per prior note).
- MD eviction open data `mvqb-b4hf`: no party names.
- MD SDAT `ed4q-f8tm`: already held; sale-time mortgage amounts only.
- Virginia OES aggregated case reports and virginiacourtdata.org: names removed by statute or by the publisher.
- VA OCIS 2.0: terms ban automated scripting and data mining.
- DE CourtConnect: commercial use banned; surname required.
- WV magistrate search (CAPTCHA gate, 30-row cap) and WVPASS (login).
- SC Public Index: robots `Disallow: /`, scraping ban, Rule 610 bars commercial bulk.
- NC eCourts portal: AWS WAF CAPTCHA; noncommercial terms.
- GA re:SearchGA and PeachCourt: account required, county-level.
- HMDA: no borrower names (used only as a denominator).
- Excluded by the owner or earlier rulings: DC Recorder of Deeds on publicsearch.us, searchiqs.com, Kofile CountyFusion, LandWeb, Virginia district courts, Maryland Case Search, Florida Sunbiz shared-login files, bankruptcy email notices, SEC loan files.

### Could not confirm
- DCA-107 fields; GSCCCA document counts and any bulk licence; CaseAccess terms and contents; Virginia SRA participation; MyFloridaCounty coverage and terms; NC online-access agreement terms; Maryland Title 16 bulk rules; lake mortgage holdings by state.
