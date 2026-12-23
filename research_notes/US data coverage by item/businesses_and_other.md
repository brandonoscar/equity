# US business registrations and other national totals (denominators)

All dates are as-of dates. Live registry queries and page reads were made 2026-12-22. "Active" is each state's own definition and is not uniform. Per-state figures: `businesses_by_state.csv` (same folder).

## Total registered business entities in all US state registries

### Takeaway
Best all-time denominator: **about 118.3 million** registrations of every status (50 states + DC, OpenCorporates, mostly December 2026). No one publishes a national active count; the closest official figure is FinCEN's modelled **36.5 million existing domestic entities for 2024**, which is probably low.

### Cited Findings
- **118,329,361 (all-time, 50 states + DC).** Our sum of the "# Companies" value on each OpenCorporates state coverage page; 45 of the 51 pages were last updated in December 2026, the oldest is Hawaii (2026-04-18). The label reads "Number of registered companies per jurisdiction" and does not say that dissolved entities are included; the matches below show that they are — [OpenCorporates, Washington example](https://knowledge.opencorporates.com/knowledge-base/us_wa/); every state's URL is in the CSV
- Check against official all-status counts: Colorado 3,155,934 vs 3,156,101 — [Colorado SOS dataset](https://data.colorado.gov/d/4ykn-tg5h); DC 508,365 vs 508,648 distinct file numbers — [DC Corporate Registration](https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Business_Licensing_and_Grants_WebMercator/FeatureServer/0); Connecticut 1,317,008 vs 1,314,352 — [CT Business Master](https://data.ct.gov/d/n7gp-d28j); Michigan 3,377,999 vs 3,374,760 — [Michigan LARA](https://www.michigan.gov/lara/bureau-list/cscl/corps/other/total-business-entities-as-of-october-1-2026)
- OpenCorporates' own public register list shows lower, undated counts (our sum: 106,916,224 for the same 51). It conflicts with the coverage pages and looks older — [OpenCorporates registers](https://opencorporates.com/registers)
- VENDOR CLAIM: "nearly 100 million companies registered in the US", December 2022, status not specified — [beSpacific, quoting the OpenCorporates release](https://www.bespacific.com/opencorporates-unifies-official-company-data-from-all-50-us-states/)
- VENDOR CLAIM: Middesk says it can verify 100% of registered US businesses. It gave no entity total in what we found (search result text, page not opened) — [Middesk](https://middesk.com/why-middesk)
- **36,510,573 existing domestic entities in 2024 (FinCEN model, not a count).** 2020 year-end registered entities in 10 jurisdictions (CO, MI, NC, WI, CT, MA, LA, RI, DC, ND) from IACA's 2021 survey, 4,232,083 in all, scaled by population to 28,036,127, then grown 6.83% a year. Adding foreign companies gives 36,581,506. FinCEN says any dissolved entities that states reported to IACA are included — [FinCEN final rule, 2022-09-30](https://www.govinfo.gov/content/pkg/FR-2022-09-30/html/2022-21020.htm)
- IACA no longer runs the Annual Report of Jurisdictions; the International Business Registers Survey replaced it. The page shows no totals — [IACA](https://iaca.org/)

### Inferences
- One company registered in several states counts once per state in all of these totals, so they count registrations, not unique companies.
- In the 14 jurisdictions with an active count, active is 21,482,960 of 51,852,558 all-time (41%). Applied nationally that would be about 49 million active. This is a rough extrapolation from states with mixed definitions, not a sourced number; if used, label it an estimate.

### Gaps
- No official or independent national active total exists in anything we found. No Cobalt Intelligence total was found.
- IACA's per-state survey tables were not reachable from its pages.

## Entities by state

### Takeaway
All-time counts are in the CSV for all 51 jurisdictions; active counts for 14 (AK, CO, CT, DC, DE, FL, IA, MI, NV, NY, OR, PA, TX, WI). We found no official active count for California; Rhode Island shows one only in a dashboard we could not read.

### Cited Findings
CSV rules: active comes from the state's own publication (Nevada: a news report quoting the SOS release). All-time is the state's own count for CO, CT, DC and MI, and OpenCorporates elsewhere.

| State | Active | All-time | As of |
|---|---|---|---|
| AK | 100,617 | 227,345 | active 2026-06-30; all_time 2026-12-22 |
| AL |  | 1,253,000 | all_time 2026-12-21 |
| AR |  | 792,038 | all_time 2026-12-20 |
| AZ |  | 2,784,052 | all_time 2026-12-14 |
| CA |  | 9,473,555 | all_time 2026-12-21 |
| CO | 1,056,560 | 3,156,101 | active 2026-12-22; all_time 2026-12-22 |
| CT | 447,493 | 1,314,352 | active 2026-12-22; all_time 2026-12-22 |
| DC | 122,454 | 508,648 | active 2026-12-22; all_time 2026-12-22 |
| DE | 2,287,728 | 6,037,455 | active 2025-12-31; all_time 2026-12-16 |
| FL | 4,129,182 | 13,134,037 | active 2026-07-08; all_time 2026-12-19 |
| GA |  | 4,487,593 | all_time 2026-12-16 |
| HI |  | 545,341 | all_time 2026-04-18 |
| IA | 354,368 | 862,071 | active 2026-12-22; all_time 2026-12-22 |
| ID |  | 756,396 | all_time 2026-12-22 |
| IL |  | 3,523,760 | all_time 2026-12-21 |
| IN |  | 2,002,294 | all_time 2026-11-30 |
| KS |  | 901,065 | all_time 2026-12-21 |
| KY |  | 1,297,301 | all_time 2026-12-20 |
| LA |  | 1,799,861 | all_time 2026-12-22 |
| MA |  | 1,727,085 | all_time 2026-12-21 |
| MD |  | 2,235,458 | all_time 2026-12-04 |
| ME |  | 388,755 | all_time 2026-12-21 |
| MI | 1,249,791 | 3,374,760 | active 2026-10-01; all_time 2026-10-01 |
| MN |  | 1,815,705 | all_time 2026-12-14 |
| MO |  | 2,327,443 | all_time 2026-12-20 |
| MS |  | 1,031,035 | all_time 2026-12-22 |
| MT |  | 779,185 | all_time 2026-12-02 |
| NC |  | 2,906,218 | all_time 2026-12-19 |
| ND |  | 287,020 | all_time 2026-12-21 |
| NE |  | 502,697 | all_time 2026-11-30 |
| NH |  | 518,679 | all_time 2026-12-12 |
| NJ |  | 4,052,525 | all_time 2026-12-21 |
| NM |  | 782,891 | all_time 2026-12-22 |
| NV | 389,076 | 1,905,364 | active 2026-06-30; all_time 2026-10-20 |
| NY | 4,301,373 | 7,127,523 | active 2026-12-22; all_time 2026-12-21 |
| OH |  | 3,310,551 | all_time 2026-12-20 |
| OK |  | 1,564,733 | all_time 2026-12-22 |
| OR | 455,685 | 1,466,968 | active 2026-12-22; all_time 2026-12-16 |
| PA | 2,395,094 | 3,357,469 | active 2026-12-03; all_time 2026-12-21 |
| RI |  | 371,057 | all_time 2026-12-22 |
| SC |  | 1,648,775 | all_time 2026-12-05 |
| SD |  | 295,879 | all_time 2026-12-21 |
| TN |  | 1,454,634 | all_time 2026-12-01 |
| TX | 3,579,156 | 7,780,793 | active 2026-12-19; all_time 2026-11-11 |
| UT |  | 1,574,145 | all_time 2026-12-22 |
| VA |  | 2,763,039 | all_time 2026-12-20 |
| VT |  | 273,245 | all_time 2026-12-20 |
| WA |  | 2,051,987 | all_time 2026-12-21 |
| WI | 614,383 | 1,599,672 | active 2025-10-31; all_time 2026-12-14 |
| WV |  | 619,049 | all_time 2026-12-22 |
| WY |  | 1,573,312 | all_time 2026-11-27 |

What each active count means:
- **CO** 1,056,560 = Good Standing 1,040,898 + Exists 15,662. Excludes Noncompliant 28,532 and Delinquent 1,168,649 — [CO SOS](https://data.colorado.gov/d/4ykn-tg5h)
- **CT** 447,493 = every status starting "Active". The all-time file also holds name reservations and rejected filings — [CT SOTS](https://data.ct.gov/d/n7gp-d28j)
- **DC** 122,454 = every "Active" status, including 717 not in good standing — [DC](https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Business_Licensing_and_Grants_WebMercator/FeatureServer/0)
- **DE** 2,287,728 = "Total Number of Entities in Delaware", calendar 2025. The page does not define it as active; LLCs 1,653,329, corporations 425,765 — [DE 2025 report](https://corp.delaware.gov/stats/2025-annual-report/)
- **FL** 4,129,182 = "Total Active Business Entities", updated 2026-07-08. Excludes 760,505 fictitious names — [FL Division of Corporations](https://dos.fl.gov/sunbiz/about-us/yearly-statistics/)
- **IA** 354,368 = rows in the Active Iowa Business Entities file — [Iowa Data Hub](https://data.iowa.gov/catalog/dataset/554)
- **NY** 4,301,373 distinct DOS IDs in Active Corporations. Separately, 7,262,805 distinct IDs appear in the all-filings dataset, against 7,127,523 at OpenCorporates — [NY active](https://data.ny.gov/d/n9v6-gdp6), [NY all filings](https://data.ny.gov/d/63wc-4exh)
- **OR** 455,685 entities. The full active file has 572,895 registry numbers, including 117,176 assumed business names and 34 reserved or registered names, which we removed. **Use 572,895 if the numerator includes assumed names** — [OR SOS](https://data.oregon.gov/d/tckn-sxa6)
- **PA** 2,395,094 distinct filing numbers. The state says the file "shows a larger number of active businesses than currently exist" because it can rarely remove closed ones — [PA DOS](https://data.pa.gov/d/xvd7-5r2c)
- **TX** 3,579,156 = active franchise taxpayers at the Comptroller, a proxy and not an SOS count. 2,910,224 of them carry SOS status code A — [TX Comptroller](https://data.texas.gov/d/9cir-efmm)
- **MI** 1,249,791 = in good standing, plus limited partnerships not cancelled and LLPs registered. Another 2,124,969 are not — [MI LARA](https://www.michigan.gov/lara/bureau-list/cscl/corps/other/total-business-entities-as-of-october-1-2026)
- **AK** 100,617, including 5,926 non-compliant — [AK FY26 report](https://www.commerce.alaska.gov/web/Portals/5/pub/FY26CorpAnnualReport.pdf)
- **WI** 614,383, end of October 2025; later files were not found — [WI DFI](https://dfi.wi.gov/Documents/BusinessServices/BusinessEntities/20251031EndMonthEntityCounts.pdf)
- **NV** 389,076 corporate entities, within 451,927 active registered businesses — [Fox5, quoting the SOS](https://www.fox5vegas.com/2026/07/02/nevadas-fy26-preliminary-business-sales-revenue-hits-2266-million-secretary-state-francisco-aguilar-says/)

Third-party active counts, read only in search results and **left out of the CSV**:
- California 3,872,934 active of 9,433,270 (aggregator; the source of the active count is unverified) — [Netstate](https://netstate.co/states/us-ca)
- Virginia 868,053 (665,995 LLCs + 202,058 corporations, end 2025) — [Global Database](https://www.globaldatabase.com/virginia-scc-business-search-what-you-can-find-for-free). Conflicts with 388,974 at [State Registry Search](https://stateregistrysearch.com/states/data)
- Washington 758,956 (2025) — [Global Database](https://www.globaldatabase.com/washington-company-records-free-data-paid-documents-and-bulk-access)
- Tennessee 475,237 (June 2026) — [Global Database](https://www.globaldatabase.com/tennessee-secretary-of-state-business-search-2026-data-guide)
- Vermont 153,204 (files imported 2026-12-08; this page was opened) — [State Registry Search](https://stateregistrysearch.com/states/data)

### Inferences
- Active shares run from about 20% (NV) to 71% (PA). NY and PA are high at least partly because closed businesses stay listed, so active percentages are not comparable across states.

### Gaps
- Rhode Island's active count sits in an embedded dashboard we could not read: [RI Daily Numbers](https://datahub.sos.ri.gov/BizLandscape.aspx).
- Whether OpenCorporates counts trade names or reserved names in some states is not stated; Florida's 13.1 million may be affected.

## Context counts: Census businesses and BOI reporting companies

### Takeaway
Census counts 6.44 million employer firms and 30.43 million nonemployer businesses (2023). These are operating businesses, not registrations.

### Cited Findings
- **6,437,889 employer firms**, 8,361,342 establishments, 2023, released 2026-12-21 — [Census SUSB 2023](https://www2.census.gov/programs-surveys/susb/tables/2023/us_naicssector_large_emplsize_2023.xlsx)
- **30,427,808 nonemployer establishments**, 2023 (29,811,495 in 2022) — [Census](https://www.census.gov/library/stories/2026/05/small-business-week.html)
- **32,556,929 reporting companies** estimated to exist in 2024: 36,581,506 entities less about 4,024,577 exempt, plus about 5 million new a year — [FinCEN 2022 rule](https://www.govinfo.gov/content/pkg/FR-2022-09-30/html/2022-21020.htm)
- That estimate no longer describes who must file: a final rule effective 2026-08-14 exempts US companies, leaving about 28,000 filers — [Orrick](https://www.orrick.com/en/Insights/2026/09/FinCEN-Permanently-Lifts-Certain-Beneficial-Ownership-Reporting-Requirements)

### Inferences
- Employer plus nonemployer is about 36.9 million. Many nonemployers are sole proprietors who never register with a state, so this is not a registry denominator.

### Gaps
- None material.

## US buildings and housing units

### Takeaway
About 146.4 million structures (FEMA) and 148.3 million housing units (Census, July 2025).

### Cited Findings
- **146,381,550 structures**, live record count 2026-12-22, all states and territories — [FEMA USA Structures service](https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/USA_Structures_View/FeatureServer). Covers structures over 450 sq ft; data update dated 2025-05-13 (search result text) — [FEMA hub](https://gis-fema.hub.arcgis.com/datasets/fedmaps::usa-structures/about)
- EarthDefine, a competing vendor, puts FEMA's dataset at 135,252,581 by its own count (search result text) — [EarthDefine](https://www.earthdefine.com/evaluate/buildings-buyers-guide/)
- **129,591,852 footprints**, 50 states + DC, imagery mostly 2012 to 2020 — [Microsoft](https://github.com/microsoft/USBuildingFootprints)
- Overture publishes about 2.53 billion buildings worldwide (August 2026, search result text); no US-only total found — [Overture release notes](https://docs.overturemaps.org/blog/2026/08/19/release-notes/)
- **148,260,882 housing units**, 2025-07-01; 146,829,273 on 2024-07-01; 50 states + DC — [Census Vintage 2025](https://www2.census.gov/programs-surveys/popest/tables/2020-2025/housing/totals/NST-EST2025-HU.xlsx)

### Inferences
- Buildings and housing units are different things: an apartment block is one building and many units.

### Gaps
- No US-only Overture count.

## Local governments with zoning authority, and National Zoning Atlas coverage

### Takeaway
The National Zoning Atlas puts the total at more than 33,000 zoning jurisdictions and had published more than 11,000 by August 2026, about one third.

### Cited Findings
- **33,000+ zoning jurisdictions; 11,000+ published**, home page counters read 2026-08-24 by a third party. Both are the nonprofit's rounded figures, and no federal count corroborates them — [MMCG Analytics](https://mmcganalytics.com/articles/zoning-data-by-parcel/)
- The atlas's media page says "nearly 9,000" jurisdictions, undated and probably older (search result text) — [National Zoning Atlas](https://www.zoningatlas.org/media)
- Upper bound: **38,704 general-purpose local governments in 2025** (38,736 in 2022), of 91,438 local governments in all. Not all of them have or use zoning power — [Census of Governments summary](https://cdn.www.census.gov/content/dam/Census/library/publications/2025/econ/govtorg2225.pdf)

### Inferences
- 11,000 / 33,000 is about 33%.

### Gaps
- zoningatlas.org refused our requests (HTTP 403), so its counters were not read directly.

## US deaths per year and county count

### Takeaway
About 3.1 million deaths a year; 3,144 counties and equivalents in the 50 states + DC.

### Cited Findings
- **3,096,843 deaths in 2025; 3,072,666 in 2024**, resident deaths registered — [CDC NCHS Data Brief 581](https://www.cdc.gov/nchs/products/databriefs/db581.htm)
- The earlier provisional 2025 count was 3,094,593, data as of 2026-05-10 (search result text); use the Data Brief figure — [CDC NCHS VSRR 44](https://www.cdc.gov/nchs/data/vsrr/vsrr044.pdf)
- **3,144 counties and equivalents** (50 states + DC); 3,222 with Puerto Rico. Our row count of the 2026 Gazetteer file — [Census 2026 Gazetteer](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2026_Gazetteer/2026_Gaz_counties_national.zip)
- The 2020 list had 3,143; Connecticut's 8 counties have since been replaced by 9 planning regions — [Census 2020 codes](https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt), [2022 notice](https://www.federalregister.gov/documents/full_text/xml/2022/06/06/2022-12063.xml)

### Inferences
- A county list that still uses Connecticut's 8 old counties totals 3,143, so check which list the numerator uses.

### Gaps
- None material.
