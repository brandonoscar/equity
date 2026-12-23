# US recorded land documents: denominators by document type

Retrieved 2026-12-22. United States only. Labels used below:
**[official]** = government statistic; **[vendor]** = company figure, often marketing, unaudited; **[DERIVED]** = this researcher's arithmetic, not a published number; **[snippet]** = seen only in a search-result extract, page itself not opened. Where several pages were in one search result, the link given is the page the extract most likely came from; check before quoting.

## 1. All documents recorded: per year, and total ever

### Takeaway
No published national count of documents recorded per year was found from PRIA, ICE/Simplifile, CSC or a recorder association. The only per-year denominator available is a rough derived range of about 38-73 million a year from three counties. For "total ever", only vendor holdings exist (First American 7-8.5+ billion images; Cotality 5.5 billion records), and these count images/records, not documents.

### Cited Findings

Total-ever / holdings (all **[vendor]**, marketing):
- First American DataTree: "more than 7 billion recorded document images" on a DataTree page; "8.5+ Billion Document Images" (deeds, mortgages, easements, judgments, liens, assessments) on a lending page; another current-looking page still says 5.3 billion [snippet; pages returned 403] — [lending page](https://dna.firstam.com/lending-solutions), [land/MBA page](https://dna.firstam.com/land-mba), [our data](https://firstam.com/mortgagesolutions/solutions/data-analytics/our-data.html)
- Growth of the same collection: over 2 billion images, 330 counties in 31 states (2004) — [ALTA](https://alta.org/news-and-publications/news/20040922-IBM-and-First-American-Business-Unit-Further-Expand-Worlds-Largest-Collection-of-Imaged-Property-Documents); 5.5+ billion (2015) — [Inman](https://inman.com/2015/10/08/first-american-offers-bulk-licensing-of-property-data-suite) [snippets]
- Cotality (ex-CoreLogic): "5.5 Billion" property records over 50 years. All property record types, not just recorded documents — [Cotality](https://www.cotality.com/our-data)
- CoreLogic deed file, university catalog description: "more than 850 million historical real estate transactions from over 3,000 County Clerk/Recorder offices" (sales, mortgages, nominal transfers). Undated; best like-for-like deed+mortgage total found — [Indiana University](https://researchdatacatalog.iu.edu/concern/data_sets/29c46949-48e2-45b7-b2ed-11334622ed78?locale=en)
- ATTOM: "more than 500 million real estate and loan transactions in over 2,690 counties" — [ATTOM](https://www.attomdata.com/data/transactions-mortgage-data/recorder-data/); its data dictionary lists 550 million rows in the deed/mortgage table — [ATTOM Cloud help](https://cloud-help.attomdata.com/article/512-deeds). Start year not stated clearly; undated.
- Simplifile (ICE) has eRecorded "nearly 150 million land records and documents to date" (one vendor, cumulative, undated) [snippet] — [ICE](https://www.icemortgagetechnology.com/products/simplifile/erecording)

Local counts usable for a bottom-up estimate:
- Franklin County OH (Columbus) **[official]** — [Recorder statistics](https://franklincountyohio.gov/Agency-Directory/Recorder/About-Our-Office/Recording-Statistics)

| Year | Total | Deeds | Mortgages | Mortgage releases |
|---|---|---|---|---|
| 2016 | 179,746 | 36,208 | 45,439 | 47,400 |
| 2017 | 183,205 | 36,049 | 43,305 | 46,510 |
| 2018 | 175,864 | 36,784 | 41,980 | 45,070 |
| 2019 | 176,139 | 37,349 | 46,031 | 45,291 |
| 2020 | 209,193 | 34,866 | 63,141 | 65,983 |
| 2021 | 234,197 | 41,426 | 69,256 | 77,006 |
| 2022 | 175,132 | 37,028 | 46,364 | 45,901 |
| 2023 | 135,434 | 29,799 | 31,962 | 28,484 |
| 2024 | 137,894 | 29,772 | 34,373 | 30,169 |
| 2025 | 149,917 | 29,199 | 36,273 | 33,550 |

- Maricopa County AZ **[official]**: "approximate one million documents" every year; record year 2005 with 1,978,309; 50 million recorded since 1871 (bulletin c. 2023) — [Recorder bulletin](https://content.govdelivery.com/accounts/AZMARIC/bulletins/3661cd0)
- Norfolk County MA **[official]**: 110,561 documents and 17,652 mortgages in 2025 [snippet; page returned 403] — [Norfolk Registry of Deeds](https://www.norfolkdeeds.org/news-event/2025-annual-real-estate-activity)
- New York City ACRIS **[official]**, queried 2026-12-22: 274,192 documents recorded in 2024 across the 60 most common types (excluding rarer types): deeds of all kinds 62,872; mortgages 39,302; satisfactions incl. partial releases 38,468; mortgage assignments 31,419. Whole file: 17.15 million documents (same 60-type limit; date range not checked) — [NYC Open Data, ACRIS Real Property Master](https://data.cityofnewyork.us/resource/bnx9-e6tj.json)
- Iowa's statewide index holds over 24 million real estate records [snippet] — [Iowa Land Records](https://iowalandrecords.org/why-ilr-matters/)
- Populations used for scaling (ACS 2020-2024): US 334,922,500; Maricopa 4,559,748; Franklin 1,333,048; Norfolk 730,082 — [Census ACS B01003 via Census Reporter](https://api.censusreporter.org/1.0/data/show/latest?table_ids=B01003&geo_ids=01000US,05000US39049,05000US04013,05000US25021)

### Inferences
- **[DERIVED, low confidence] All documents per year, US: roughly 38-73 million.** County documents / county population x US population:
  - Franklin 2025: 149,917 / 1,333,048 = 0.1125 per person -> 37.7 million
  - Norfolk 2025: 110,561 / 730,082 = 0.1514 -> 50.7 million
  - Maricopa (approximate): 1,000,000 / 4,559,748 = 0.2193 -> 73.5 million
  - Pooled: 1,260,478 / 6,622,878 = 0.1903 -> 63.7 million, dominated by Maricopa
  - Three non-random counties, 2% of US population. Use as an order of magnitude only.
- **[DERIVED] Document mix.** Franklin 2016-2025 (1,756,721 documents): deeds 19.8% (348,480), mortgages 26.1% (458,124), releases 26.5% (465,364), everything else 27.6%. NYC 2024: deeds 22.9%, mortgages 14.3%, satisfactions 14.0%, assignments 11.5%.
- Vendor image counts cannot be divided by documents without a pages-per-document factor. Maricopa's own ratio is 188.4 million pages / 50 million documents = 3.8 pages per document [DERIVED from the bulletin above]. It is not known whether First American's "document images" means pages or documents.

### Gaps
- No national annual count from PRIA, Simplifile/ICE, CSC or any recorder association.
- No national total-ever count of documents. Vendor totals mix types and are undated.

## 2. Deeds and property transfers per year

### Takeaway
No current national count of all deeds recorded was found. The only true national deed count is 10.6 million for 1979. Home sales (4.7 million in 2025) are a floor: they leave out inheritance, trust, family and quitclaim deeds, and land and commercial sales.

### Cited Findings
- An estimated **10.6 million deeds were recorded in 1979**, from the Census Bureau's 1982 Survey of Real Property Transfer Records **[official, but 47 years old]** [snippet of the abstract] — [USDA ERS staff report, Majchrowicz](https://ageconsearch.umn.edu/record/277623)
- Home sales, thousands. New = Census; existing = NAR single-family plus condo/co-op:

| Year | Existing (NAR) | New (Census) | Sum [DERIVED] |
|---|---|---|---|
| 2000 | 5,174 | 877 | 6,051 |
| 2001 | 5,335 | 908 | 6,243 |
| 2002 | 5,632 | 973 | 6,605 |
| 2003 | 6,175 | 1,086 | 7,261 |
| 2004 | 6,778 | 1,203 | 7,981 |
| 2005 | 7,076 | 1,283 | 8,359 |
| 2006 | 6,478 | 1,051 | 7,529 |
| 2007 | 5,040 (rebenchmarked; first published 5,652) | 776 | 5,816 |
| 2008 | 4,110 (was 4,913) | 485 | 4,595 |
| 2009 | 4,340 (was 5,156) | 375 | 4,715 |
| 2010 | 4,190 (was 4,908) | 323 | 4,513 |
| 2011 | 4,260 | 306 | 4,566 |
| 2012 | 4,650 (preliminary) | 368 | 5,018 |
| 2013 | not found | 429 | - |
| 2014 | not found | 437 | - |
| 2015 | not found | 501 | - |
| 2016 | not found | 561 | - |
| 2017 | 5,510 | 613 | 6,123 |
| 2018 | ~5,340 ("unchanged" 2018 to 2019) | 617 | ~5,957 |
| 2019 | 5,340 | 683 | 6,023 |
| 2020 | ~5,640 [DERIVED: 6,120 / 1.085] | 822 | ~6,462 |
| 2021 | 6,120 | 771 | 6,891 |
| 2022 | 5,030 | 641 | 5,671 |
| 2023 | 4,090 | 666 | 4,756 |
| 2024 | 4,060 | 686 | 4,746 |
| 2025 | 4,060 | 678 | 4,738 |

  Sources by column and year:
  - New, all years — [Census new home sales, annual table](https://www.census.gov/construction/nrs/xls/sold_cust.xlsx)
  - Existing 2000-2010 (as first published) — [Statistical Abstract 2012, table 979](https://www2.census.gov/library/publications/2011/compendia/statab/131ed/tables/12s0979.xls)
  - Rebenchmarked 2007-2009 [snippet] — [NAR testimony, March 2012](https://oversightdemocrats.house.gov/sites/evo-subsites/democrats-oversight.house.gov/files/documents/3-6-12-Census-Yun.pdf); 2010 [snippet] — [ALTA](https://www.alta.org/news-and-publications/news/20111222-Existing-Home-Sales-Overestimated-by-143-Percent-from-2007-2010-NAR-Reports)
  - 2011-2012 [snippet] — [Pro Builder](https://www.probuilder.com/business-management/market-data-trends/article/55204004/2012-existing-home-sales-set-five-year-high-mark)
  - 2017 [snippet] — [NAR](https://www.nar.realtor/node/181202); 2018-2019 [snippet] — [Inman](https://inman.com/2020/01/22/home-sales-climb-in-december-for-a-strong-finish-to-2019)
  - 2021 total, "+8.5%" [snippet] — [Builder](https://builderonline.com/data-analysis/annual-existing-home-sales-reach-highest-level-since-2006_o); 2021-2023 — [NAR July 2024 table](https://cdn.nar.realtor/sites/default/files/documents/ehs-07-2024-breakouts-of-single-family-condo-and-co-op-2024-08-22.pdf); 2023-2025 — [NAR April 2026 table](https://www.nar.realtor/sites/default/files/2026-05/ehs-04-2026-breakouts-of-single-family-condo-and-co-op-2026-05-11.pdf?id=94187)
- Claim of "1.2 million quitclaim deeds a year" comes from a tax-advice site with no primary source. Do not use — [site](https://taxsharkinc.com/can-i-claim-capital-loss-on-quitclaim-transfer/)

### Inferences
- **[DERIVED, low confidence] All deeds per year, US: roughly 7-9 million**, one county scaled by population. Franklin 2025: 29,199 / 1,333,048 x 334.9 million = 7.3 million. Franklin 2016-2025 average: 34,848 / 1,333,048 x 334.9 million = 8.8 million. The 1979 official figure (10.6 million) suggests this may run low.
- Do not add the 2006 and 2007 rows as one consistent series: the rebenchmark starts in 2007. Years before 2007 were not rebenchmarked in the sources seen.
- New home sales count signed contracts or deposits, not deeds, so timing differs from recording [general knowledge, not checked here].

### Gaps
- Existing sales 2013-2016: NAR's historical file is paywalled and FRED was unreachable.
- No vendor publishes a yearly count of all recorded deeds, including nominal ones.

## 3. Mortgages: originations per year, and outstanding now

### Takeaway
HMDA reports 6.83 million originations in 2025 and 267.6 million over 2000-2025 [DERIVED sum]. ATTOM, which counts recorded mortgages, gives about 6.7 million for 2025 [DERIVED]. About 51.7 million owner-occupied homes carry a mortgage-type debt and 40.3% do not (2024).

### Cited Findings
- HMDA loans originated, all purposes and lien positions, all reporting lenders **[official]**:

| Year | Originations | Year | Originations |
|---|---|---|---|
| 2000 | 8,142,668 | 2013 | 8,744,000 |
| 2001 | 13,692,372 | 2014 | 6,064,000 |
| 2002 | 16,188,341 | 2015 | 7,428,000 |
| 2003 | 21,447,997 | 2016 | 8,381,000 |
| 2004 | 15,040,000 | 2017 | 7,339,000 |
| 2005 | 15,638,000 | 2018 | 7,732,289 |
| 2006 | 14,011,000 | 2019 | 9,344,813 |
| 2007 | 10,480,000 | 2020 | 14,637,334 |
| 2008 | 7,234,000 | 2021 | 15,091,528 |
| 2009 | 8,974,000 | 2022 | 8,416,071 |
| 2010 | 7,879,000 | 2023 | 5,710,399 |
| 2011 | 7,122,000 | 2024 | 6,197,085 |
| 2012 | 9,828,000 | 2025 | 6,827,891 |

  - 2000-2003 — [Federal Reserve Bulletin, 2009 HMDA data, table 2B](https://www.federalreserve.gov/pubs/bulletin/2010/articles/2009HMDA)
  - 2004-2017 — [CFPB Data Point 2017, table 1A](https://files.consumerfinance.gov/f/documents/bcfp_hmda_2017-mortgage-market-activity-trends_report.pdf)
  - 2018-2025, action taken = 1, queried 2026-12-22 — [FFIEC HMDA Data Browser API (change `years=`)](https://ffiec.cfpb.gov/v2/data-browser-api/view/nationwide/aggregations?years=2025&actions_taken=1,2,3,4,5,6,7,8)
- Closed-end vs HELOC, thousands **[official]** — [CFPB 2023 Mortgage Market Activity, table 1E](https://files.consumerfinance.gov/f/documents/cfpb_2023-mortgage-market-activity-and-trends_2024-12.pdf)

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|---|
| Closed-end, site-built 1-4 family | 6,349 | 8,023 | 13,380 | 13,696 | 6,729 | 4,425 |
| - of which junior lien | 323 | 332 | 240 | 228 | 360 | 475 |
| Manufactured homes | 165 | 173 | 197 | 228 | 189 | 170 |
| Multifamily | 50 | 53 | 52 | 61 | 58 | 32 |
| Open-end lines (HELOC) | 1,124 | 1,042 | 869 | 962 | 1,358 | 1,039 |
| Reverse | 33 | 35 | 43 | 59 | 59 | 25 |
| Total | 7,721 | 9,325 | 14,541 | 15,007 | 8,394 | 5,692 |

- HMDA undercounts the market: reporters covered about 94% of estimated originations before a 2017 rule cut small depositories — [CFPB Data Point 2017](https://files.consumerfinance.gov/f/documents/bcfp_hmda_2017-mortgage-market-activity-trends_report.pdf). The CFPB table shows an open-end (HELOC) line only from 2018 and the 2004-2017 table has none, so treat 2018+ as not like-for-like with earlier years.
- ATTOM quarterly counts, 1-4 unit, purchase + refinance + HELOC; "each recorded mortgage or deed of trust was counted as a separate loan origination" **[vendor, from recorded documents]**:
  - 2025: Q1 1,433,548 [DERIVED: 593,111 + 580,170 + 260,267] — [Q1](https://www.attomdata.com/news/market-trends/mortgage-origination/q1-2025-loan-origination-report/); Q2 1.76 million first published — [Q2](https://www.attomdata.com/news/market-trends/mortgage-origination/q2-2025-loan-origination-report/); Q3 1,826,668 (revised) and Q4 1,719,362 — [Q4](https://www.attomdata.com/news/market-trends/mortgage-origination/q4-2025-loan-origination-report/)
  - 2024: Q1 1,277,899 — [Q1](https://www.attomdata.com/news/most-recent/q1-2024-loan-origination-report/); Q3 1,695,915 and Q4 1,640,106 — [Q4](https://www.attomdata.com/news/most-recent/2024-year-end-loan-origination-report/). Q2 not retrieved.
  - Peak quarter Q1 2021: about 4.14-4.17 million, depending on revision (same reports). ATTOM revises upward: Q3 2025 was first 1,773,487, later 1,826,668.
- Outstanding now:
  - NY Fed, 2026 Q3: **87.14 million mortgage accounts + 13.35 million HELOC accounts**. Joint accounts are counted twice, so this overstates loans — [NY Fed Household Debt and Credit, page 4 data](https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/xls/hhd_c_report_2026q3.xlsx)
  - Census ACS 2024 1-year: 86,635,504 owner-occupied homes; **51,697,972 with a mortgage or similar debt; 34,937,532 (40.3%) without**; 5,553,128 with multiple mortgages; 1,382,656 with only a home equity loan. Rentals, second homes and commercial property are excluded — [ACS B25081 via Census Reporter](https://api.censusreporter.org/1.0/data/show/latest?table_ids=B25081&geo_ids=01000US)
  - ACS 5-year 2020-2024: 39.4% owned free and clear, up from 34.4% in 2010-2014 — [Census](https://www.census.gov/library/stories/2026/01/mortgage-free-homes.html)

### Inferences
- **[DERIVED] HMDA 2000-2025 sum: 267.6 million originations; 2018-2025: 74.0 million.** (Rounded table values used for 2004-2017.)
- **[DERIVED] ATTOM 2025 total: about 6.74 million** = 1,433,548 + ~1,759,000 + 1,826,668 + 1,719,362. Mixed revision vintages. Close to HMDA's 6.83 million, so about 6.7-6.8 million is a sound 2025 mortgage denominator.
- Best denominator for *recorded mortgages*: ATTOM-type counts. Best for a long back-file: HMDA. HMDA includes some loans that are never recorded against land (about 65,000 manufactured-home loans not secured by land in 2023, CFPB table 1E) and leaves out small lenders, private and seller financing.
- **Releases and assignments: no national count found.** [DERIVED, low confidence] Franklin 2016-2025 recorded 465,364 releases against 458,124 mortgages, about 1.02 releases per mortgage, so releases per year may be close to mortgages per year (about 7 million in 2025). NYC 2024 had 0.80 assignments per mortgage (31,419 / 39,302), but New York refinances often use assignments to save mortgage tax, so do not scale that nationally.

### Gaps
- FHFA/CFPB NMDB loan count: fhfa.gov was unreachable. No MBA count found.
- No ATTOM or Cotality full-year table for 2000-2023 found.
- 2025 HMDA figure is what the API returned on 2026-12-22; later resubmissions could change it.

## 4. Lis pendens and foreclosure starts per year

### Takeaway
ATTOM counted 289,441 properties with a foreclosure start in 2025, against a peak of 2,139,005 in 2009. This counts properties, not documents, and is mortgage foreclosure only; no national count of all lis pendens was found.

### Cited Findings
- ATTOM/RealtyTrac foreclosure starts, properties **[vendor, from public filings; series starts 2006 per ATTOM]**:

| Year | Starts | Source |
|---|---|---|
| 2009 | 2,139,005 (peak) | [2025 report](https://www.attomdata.com/news/market-trends/foreclosures/2025-year-end-foreclosure-market-report/) |
| 2015 | 569,835 [snippet, exact page not confirmed; matches ATTOM's "down 16%" for 2016: 478,857 / 0.84 = 570,068] | [ATTOM 2016](https://www.attomdata.com/?p=20624) |
| 2016 | 478,857 | [ATTOM 2016](https://www.attomdata.com/?p=20624) |
| 2017 | ~392,700 [DERIVED: 369,170 / 0.94] | [ATTOM 2018](https://www.attomdata.com/news/most-recent/2018-year-end-foreclosure-market-report/) |
| 2018 | 369,170 | same |
| 2019 | 335,985 [snippet] | [National Mortgage News](https://www.nationalmortgagenews.com/news/foreclosure-activity-drops-in-2020-as-backlog-builds-up-attom) |
| 2020 | 131,372 [snippet] | [ATTOM 2020](https://www.attomdata.com/news/market-trends/foreclosures/attom-data-solutions-2020-year-end-u-s-foreclosure-market-report/) |
| 2021 | ~92,000 [DERIVED: 289,441 / 3.13, "up 213%"] | [2025 report](https://www.attomdata.com/news/market-trends/foreclosures/2025-year-end-foreclosure-market-report/) |
| 2022 | 248,170 | [ATTOM 2022](https://www.attomdata.com/news/market-trends/foreclosures/attom-year-end-2022-u-s-foreclosure-market-report/) |
| 2023 | 270,222 | [ATTOM 2023](https://www.attomdata.com/news/market-trends/foreclosures/attom-2023-year-end-u-s-foreclosure-market-report/) |
| 2024 | 253,306 | [ATTOM 2024](https://www.attomdata.com/news/most-recent/2024-year-end-foreclosure-market-report/) |
| 2025 | 289,441 | [2025 report](https://www.attomdata.com/news/market-trends/foreclosures/2025-year-end-foreclosure-market-report/) |

- Properties with *any* foreclosure filing (starts, auctions, repossessions; a wider measure): 717,522 in 2006 [snippet] and 1,887,777 in 2011, 1,836,634 in 2012 [snippets] — [ATTOM 2016](https://www.attomdata.com/?p=20624), [Forexlive](https://www.forexlive.com/news/!/us-data-realtytracs-yr-end-2011-u-s-foreclosure-a-20120112), [Mortgage News Daily](https://www.mortgagenewsdaily.com/news/01162013-foreclosures-realty-trac); nearly 2.9 million in 2010; 367,460 in 2025 — [2025 report](https://www.attomdata.com/news/market-trends/foreclosures/2025-year-end-foreclosure-market-report/)
- Cross-check covering every year: people with a new foreclosure on their credit report, thousands [annual sums DERIVED from four quarters] — [NY Fed 2026 Q3, page 17 data](https://www.newyorkfed.org/medialibrary/interactives/householdcredit/data/xls/hhd_c_report_2026q3.xlsx)

| 2003 | 2004 | 2005 | 2006 | 2007 | 2008 | 2009 | 2010 | 2011 | 2012 | 2013 | 2014 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 745 | 710 | 645 | 762 | 1,186 | 1,756 | 2,038 | 1,845 | 1,206 | 998 | 708 | 496 |

| 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|
| 404 | 339 | 314 | 284 | 278 | 129 | 38 | 122 | 151 | 174 | 227 |

### Inferences
- Foreclosure starts are a poor stand-in for lis pendens. Starts include notices of default and notices of sale in non-judicial states, while lis pendens also cover divorce, title, contract and HOA suits.

### Gaps
- ATTOM starts for 2005-2008 and 2010-2014 not found.
- No national count of lis pendens recorded.

## 5. Mechanics liens and HOA liens per year

### Takeaway
HOA liens have two usable vendor counts for 2025: 250,951 (Cotality) and 284,933 (Benutech). **No credible national count of mechanics liens exists in what was found**; the one recent number (over 60,000 in 2021) is one vendor's own data.

### Cited Findings
- HOA liens, Cotality **[vendor analysis of recorded data]**: 177,260 (2022) and 250,951 (2025); HOA foreclosure filings up 46.1% over the period — [Cotality](https://www.cotality.com/insights/articles/hoa-liens-rise-as-homeownership-costs-come-due)
- HOA liens, Benutech **[vendor, "property records compiled by Benutech"]**: 262,446 (2024) and 284,933 (2025) — [HousingWire](https://www.housingwire.com/articles/hoa-lien-filings-2025/), [MBA NewsLink](https://newslink.mba.org/?p=275512); 157,512 (2021) [snippet; from coverage of the report, exact page not confirmed]
- Mechanics liens, Levelset **[vendor marketing]**: "over 60,000 mechanics liens were filed" in 2021 "according to Levelset data", by 26,000+ businesses, over $5 billion. The article does not say it covers all counties — [Levelset](https://www.levelset.com/news/construction-firms-missed-out-on-5-billion-payments-2021/)
- Another article quotes "nearly 20,000" a year from the National Lien and Bond Claim System, undated; it conflicts with Levelset [snippet, exact page not confirmed]. Do not use.

### Inferences
- The two HOA series differ by about 14% for 2025 (284,933 / 250,951 = 1.135). Use the pair as a range and do not mix years between them.

### Gaps
- No government or association count for either lien type. No national count found for judgment, tax or municipal liens recorded in land records (not searched in depth here).

## 6. Recording jurisdictions and online access

### Takeaway
There are about 3,590-3,600 recording jurisdictions. 2,432 accepted eRecording in 2022 (92% of residents). No reliable current count of how many offer online index search was found.

### Cited Findings
- 3,143 counties but **3,590 recording jurisdictions**; Connecticut, for example, records by town (169) — [DocMagic](https://blog.docmagic.com/county-recorders-erecording-and-ron). ALTA/PRIA use 3,600 [snippet] — [ALTA 2019](https://alta.org/news-and-publications/news/20190820-Number-of-E-recording-Enabled-Jurisdictions-Passes-2000)
- eRecording-enabled jurisdictions: 2,007 at 31 July 2019, over 86% of population [snippet] — [ALTA](https://alta.org/news-and-publications/news/20190820-Number-of-E-recording-Enabled-Jurisdictions-Passes-2000); **2,432 in May 2022, over 92% of residents, per PRIA** — [Inman](https://www.inman.com/2022/05/18/e-recording-now-an-option-for-more-than-9-in-10-americans/); "almost 2,500", about 90% of population, CSC's own network **[vendor]** [snippet] — [CSC 2026 webinar](https://cscglobal.com/service/webinar/state-of-erecording-2026/)
- Online access, 2008 only: GAO's survey of recorders estimated that for real property transfer records 31.2% of offices provided both bulk and remote access, 24.9% remote only, 27.0% bulk only, 11.2% neither (95% intervals of roughly +/-13 points) **[official, 18 years old]** — [GAO-08-1004SP Q10b](https://files.gao.gov/special.pubs/gao-08-1004sp/q10b.html)
- PRIA's May 2026 paper on statewide indexes describes existing ones, including Iowa (all 99 counties) and North Dakota (NDRIN, all but three of 53 counties). It gives no national count of online offices — [PRIA](https://pria.us/wp-content/uploads/State_Aggregated_Indexes_Master_STYLE_07_01_2026_FINAL.pdf)
- Vendor data coverage as a proxy for obtainable records: CoreLogic 3,000+ recorder offices — [Indiana University](https://researchdatacatalog.iu.edu/concern/data_sets/29c46949-48e2-45b7-b2ed-11334622ed78?locale=en); ATTOM 2,690+ counties — [ATTOM](https://www.attomdata.com/data/transactions-mortgage-data/recorder-data/)

### Inferences
- [DERIVED] 2,432 / 3,590 = 68% of jurisdictions accepted eRecording in 2022.
- [DERIVED] GAO 2008: 31.2% + 24.9% = 56.1% of offices offered some remote access to transfer records.
- eRecording (filing electronically) is not the same as online index search, so it cannot fill the gap.

### Gaps
- No current national count of jurisdictions with online index search. Some blog posts cite "about 2,925 counties" with no traceable source; not used.
