# US real-property parcel counts (researched 2026-12-22)

## Total US parcels (50 states + DC)

### Takeaway
Use **159,517,240** parcels for the 50 states + DC (161,209,052 with PR, GU, VI, MP), from Regrid's county-by-county coverage report dated 2026-12-16. Other vendors claim 155M to 162M, and official state counts for FL and WA are 2-3% below Regrid's.

### Cited Findings
| Source | Count | What it counts | As of | Type |
|---|---|---|---|---|
| [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit) | 161,209,052 incl. 4 territories; 159,517,240 for 50 states + DC (sum of county rows) | Parcel records, one row per county parcel record; condo units are separate rows where the county records them that way | 2026-12-16 | Vendor, but itemized by county |
| [ReportAll](https://reportallusa.com/our-parcel-data) | 162 million | Parcels; "over 99% of the U.S. population" | page undated, read 2026-12-22 | Marketing claim |
| [Landstats / landrecords.us](https://landrecords.us/) | 161M+ in 3,230 counties | Parcels with boundaries | 2026 page | Marketing claim |
| [ATTOM](https://www.attomdata.com/llms.txt) | more than 160 million | "Properties", 99% population coverage | page undated, read 2026-12-22 | Marketing claim |
| [Cotality Parcel Essentials](https://cotality.com/products/parcel-data) | more than 157 million | Parcel boundaries | page undated, read 2026-12-22 | Marketing claim |
| [LightBox API docs](https://developer.lightboxre.com/apis/parcels) | more than 155 million | "Parcel records" | page undated, read 2026-12-22 | Marketing claim |
| [LightBox FAQ](https://lightbox.document360.io/valuation/docs/faq-parcel-data-coverage-and-nuances) | 145+ million | Parcel boundaries (polygons); condos sharing a parcel are "stacked" with separate tax assessor IDs | 2025-03-18 | Marketing claim |

- First American: a search summary of [its data solutions page](https://www.firstam.com/mortgagesolutions/solutions/data-solutions.html) gave 147 million properties and 99% of parcels. The page returned HTTP 403, so this is **not verified**. Marketing claim.
- Condos: Regrid says counties most often "stack" one record per owner on identical geometry, but some jurisdictions tax a condo or co-op building collectively - [Regrid stacked parcels](https://support.regrid.com/docs/stacked-parcels), [Regrid onboarding FAQ](https://support.regrid.com/docs/parcel-data-onboarding-faq)
- About 8.0 million of the 159.5 million rows (5%) sit in a same-geometry stack (computed from whole-number county percentages) - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)
- About 0.6 million rows are flagged as likely rights-of-way, not ordinary taxable parcels (computed the same way) - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)

Official counts against Regrid:

| Area | Official count | Regrid | Regrid vs official |
|---|---|---|---|
| Florida | 11,057,166 (2025 roll) - [FL Dept. of Revenue](https://floridarevenue.com/property/Documents/2025_County_Profiles.pdf) | 11,315,833 | +2.3% |
| Washington | 3,214,213 (2024) - [WA Dept. of Revenue](https://dor.wa.gov/sites/default/files/2025-06/page8_9AY2024.pdf) | 3,301,040 | +2.7% |
| New York City | 1,154,045 (2025 roll) - [NY Tax Dept.](https://www.tax.ny.gov/research/property/reports/parcels/2025/distppc.htm) | 1,149,756 (5 boroughs) | -0.4% |
| Nassau County, NY | 426,474 (2025 roll) - [NY Tax Dept.](https://www.tax.ny.gov/research/property/reports/parcels/2025/distppc.htm) | 407,611 | -4.4% |

### Inferences
- A sound national range is 155M to 162M; the spread is mostly definitional (polygons vs tax records vs "properties"), though no vendor publishes a reconciliation.
- The vendors are not fully independent: they collect from the same county sources, and Regrid's Enhanced Ownership product is keyed on an ATTOM ID ([Regrid docs](https://support.regrid.com/docs/enhanced-ownership)).
- A holdings count should use the same unit: one row per county parcel record, condo units included, duplicates across sources removed. A state can show over 100% if it holds personal-property, mineral or retired accounts.

### Gaps
- No federal count found. Searches turned up no Census of Governments parcel table and no recent FGDC total.
- The 2007 National Academies study says no nationally consistent parcel dataset exists - [report](https://www.nationalacademies.org/read/11978/chapter/2) (from search summary; page not opened).
- An official California total was not found. The BOE report opened ([LTA 2026/017](https://boe.ca.gov/proptaxes/pdf/lta26017.pdf)) gives only partial tables and says some counties did not report.

## Parcels by state

### Takeaway
All 50 states + DC are covered by one source with none missing. The CSV is `parcels_by_state.csv` in this folder (51 rows, sum 159,517,240).

### Cited Findings
- State figures are the "State Summaries - December 16, 2026" tab; each one equals the sum of its county rows - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)
- Every county and county equivalent in the [Census 2020 county list](https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt) for the 50 states + DC has a row; Connecticut uses its 9 planning regions.
- Rows with a 2026 refresh date hold 151.5 million of the 161.2 million parcels; 100 county rows (2.5 million parcels) were last refreshed before 2025, the oldest in January 2022 - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)

Owner fill = share of rows with any owner name. Enhanced match = share matched to Regrid's ATTOM-keyed ownership product. Stacked = share of rows sharing identical geometry. All three are weighted by county parcel count; owner fill and stacked come from whole-number county percentages, so treat them as +/-0.5 point.

| State | Parcels | Owner fill | Enhanced match | Stacked |
|---|---|---|---|---|
| AK | 567,705 | 91.9% | 62.9% | 3% |
| AL | 3,399,929 | 99.4% | 90.8% | 5% |
| AR | 2,145,511 | 99.2% | 97.1% | 0% |
| AZ | 3,517,038 | 99.4% | 97.8% | 2% |
| CA | 12,875,764 | 98.5% | 98.0% | 10% |
| CO | 2,965,145 | 97.4% | 89.1% | 11% |
| CT | 1,305,833 | 95.6% | 75.4% | 6% |
| DC | 207,300 | 99.0% | 99.2% | 35% |
| DE | 491,974 | 100.0% | 98.4% | 9% |
| FL | 11,315,833 | 99.3% | 96.3% | 13% |
| GA | 4,799,253 | 99.2% | 97.3% | 2% |
| HI | 586,849 | 99.7% | 98.2% | 35% |
| IA | 2,547,481 | 99.4% | 97.7% | 2% |
| ID | 1,158,573 | 96.9% | 93.0% | 1% |
| IL | 5,932,261 | 99.1% | 97.8% | 11% |
| IN | 3,682,384 | 98.4% | 96.3% | 0% |
| KS | 1,700,117 | 98.7% | 95.6% | 1% |
| KY | 2,426,072 | 92.3% | 88.4% | 1% |
| LA | 2,808,088 | 96.5% | 83.9% | 1% |
| MA | 2,564,900 | 99.1% | 74.8% | 17% |
| MD | 2,549,469 | 97.1% | 89.0% | 5% |
| ME | 758,544 | 65.9% | 34.1% | 2% |
| MI | 5,115,817 | 99.0% | 93.4% | 3% |
| MN | 3,215,931 | 98.3% | 97.3% | 4% |
| MO | 3,409,933 | 99.8% | 97.5% | 1% |
| MS | 2,040,439 | 99.0% | 97.8% | 0% |
| MT | 912,438 | 96.8% | 96.4% | 0% |
| NC | 5,939,981 | 99.6% | 96.2% | 2% |
| ND | 742,833 | 91.7% | 89.8% | 1% |
| NE | 1,193,953 | 96.8% | 95.9% | 1% |
| NH | 712,579 | 96.4% | 64.1% | 15% |
| NJ | 3,490,348 | 91.3% | 89.0% | 0% |
| NM | 1,618,317 | 97.2% | 91.8% | 1% |
| NV | 1,421,105 | 93.7% | 93.2% | 9% |
| NY | 5,785,141 | 97.5% | 98.5% | 6% |
| OH | 6,487,620 | 98.6% | 94.5% | 2% |
| OK | 2,430,099 | 97.8% | 97.4% | 1% |
| OR | 1,928,094 | 99.0% | 95.5% | 4% |
| PA | 5,964,292 | 99.2% | 97.0% | 1% |
| RI | 398,363 | 72.6% | 65.0% | 2% |
| SC | 3,008,068 | 99.1% | 96.6% | 3% |
| SD | 789,588 | 91.4% | 89.6% | 0% |
| TN | 3,550,374 | 98.6% | 96.9% | 1% |
| TX | 14,210,023 | 97.9% | 92.9% | 4% |
| UT | 1,606,553 | 97.6% | 90.8% | 2% |
| VA | 4,258,948 | 98.7% | 92.2% | 5% |
| VT | 343,045 | 94.8% | 87.8% | 10% |
| WA | 3,301,040 | 97.5% | 95.0% | 3% |
| WI | 3,567,573 | 98.7% | 98.2% | 4% |
| WV | 1,398,614 | 98.9% | 96.7% | 0% |
| WY | 370,108 | 96.7% | 84.8% | 0% |

- Territories, not in the CSV: PR 1,530,986; GU 67,109; VI 65,256; MP 28,461 - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)

### Inferences
- A county having a row does not prove every parcel in it is present. The four official comparisons above range from -4.4% to +2.7%.

### Gaps
- Cotality offers a per-county count tool that would be a second source, but it sits behind a contact form. It was not used.
- Independent official totals were checked for only FL and WA (plus NYC and Nassau County).

## Owner-name coverage and states that withhold names

### Takeaway
Regrid shows an owner name on about 98% of parcels. Weak spots are Maine (66%) and Rhode Island (73%). New Jersey is the clearest case found of a state removing names from its own statewide parcel data.

### Cited Findings
- Regrid's own header figure is 98% owner fill nationwide; for 50 states + DC it works out to about 156.2 million of 159.5 million rows - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)
- Enhanced Ownership: 149,884,027 matched records, 93% of all Regrid parcels (94.0% of the 50 states + DC; no territory records) - [Regrid Enhanced Ownership tab](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit#gid=1296551937)
- Lowest owner fill: ME 65.9%, RI 72.6%, NJ 91.3%, SD 91.4%, ND 91.7%, AK 91.9%, KY 92.3%, NV 93.7% - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)
- Lowest Enhanced match: ME 34.1%, AK 62.9%, NH 64.1%, RI 65.0%, MA 74.8%, CT 75.4%, LA 83.9%, WY 84.8% - [Regrid Enhanced Ownership tab](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit#gid=1296551937)
- Counties with 0% owner fill: Rockland NY (92,770 parcels), Henderson KY (22,664), Garrard KY (10,789), Robertson KY (1,813) - [Regrid Coverage Report](https://docs.google.com/spreadsheets/d/1rvRYv6_ppZlwbmyi2kbzemot6FOEm2EEPdHPyENTQPE/edit)
- Regrid says owner names "may not be tracked on public land or rights-of-ways" - [Regrid ownership schema](https://support.regrid.com/docs/ownership)
- ATTOM advertises owner names and 99% population coverage but gives no owner fill rate - [ATTOM](https://www.attomdata.com/llms.txt) (marketing claim)

Withholding rules found:
- **New Jersey:** the state GIS office "has redacted owner names from all hosted parcels and tax list database downloads, map services and applications" under Daniel's Law (P.L. 2020, c. 125) - [NJ Office of GIS](https://nj.gov/njgin/edata/parcels/)
- **California:** agencies may not post online an elected or appointed official's home address, or the name together with the parcel number for that home (Gov. Code 7928.205) - [BOE letter 2025/010](https://boe.ca.gov/proptaxes/pdf/lta25010.pdf). Regrid's store says state law "effectively prohibits counties from sharing owner names" in many places - [Regrid San Mateo page](https://app.regrid.com/store/us/ca/san-mateo); contradicted by the same page's 98% owner fill for San Mateo and 98.5% for the state.
- **Wisconsin:** Act 235 requires shielding judicial officers' names on request; some stewards may remove all names instead - [WI State Cartographer's Office](https://www.sco.wisc.edu/?p=28980)
- **Person-by-person redaction, not statewide:** Tennessee ([67-5-517](https://codes.findlaw.com/tn/title-67-taxes-and-licenses/tn-code-sect-67-5-517/)), Arizona ([11-484](https://codes.findlaw.com/az/title-11-counties/az-rev-st-sect-11-484/)), Florida ([OPPAGA 20-06](https://oppaga.fl.gov/Documents/Reports/20-06.pdf)) and Iowa ([Chickasaw County](https://www.chickasawcounty.iowa.gov/assessor/safe_at_home/)). These four are from search summaries; the pages were not opened.

### Inferences
- NJ and CA withhold names in public online copies, yet vendors still show 91% and 98.5%, so names are obtainable by other routes.
- Low fill in ME, RI and NH may reflect town-level assessing rather than a legal ban; no source confirming the cause was found.

### Gaps
- No authoritative 50-state list of owner-name restrictions was found, so other states may have rules not listed here.
- Fill rate counts any text in the field. Whether placeholders such as "not available" are included is not stated.
